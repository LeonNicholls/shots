"""Command-line interface for the standalone feature-film screenplay development harness."""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
from pathlib import Path
from typing import Any

from .engine.pitch_lab import SeriesConceptCard, SeriesPitchLab, resolve_pitch_seed
from .evals.runner import run_golden_eval
from .fountain.fdx_exporter import build_episode_document, export_fdx, validate_fdx_xml
from .fountain.nss_exporter import (
    build_season_manifest,
    compute_series_recurrence,
    enrich_scene_for_nss,
    enrich_world_state_for_nss,
    export_episode_to_nss,
    export_overlord_set_specs,
    export_scene_to_nss,
)
from .fountain.set_id_sync import sync_project_set_ids
from .fountain.paginator import paginate_document
from .fountain.parser import parse_fountain, serialize_fountain
from .learning.corpus_export import SpecialistTrajectory, export_licensed_corpus
from .learning.playbooks import ACEPlaybookCurator
from .runtime.router import (
    AnthropicProvider,
    GeminiProvider,
    MockProvider,
    ModelRouter,
    ModelTier,
    OllamaProvider,
    OpenAIProvider,
    build_router_from_spec,
    estimate_feature_run,
    is_high_slop_prose_spec,
    is_ollama_cloud_model,
    load_dotenv_file,
    resolve_cinemas_role_defaults,
)
from .runtime.store import ProjectStore
from .runtime.workflow import (
    FeatureWorkflow,
    build_limited_series_coverage_packet,
    limited_series_coverage_context,
)
from .state.kg_ops import CausalPlotDAG, StoryKG
from .state.schemas import BudgetCharter, WorldState
from .verify.continuity_audit import ContinuityAuditor
from .verify.coverage_panel import VERDICT_RANK, CrossFamilyCoveragePanel, build_smart_coverage_panel
from .verify.human_coverage import HumanCoverageReport, triangulate_human_coverage
from .verify.line_producer import analyze_producibility
from .verify.next_steps import build_next_steps_summary, format_next_steps_log
from .verify.physics_linter import lint_screenplay_physics
from .verify.season_audit import run_whole_season_audit
from .verify.table_read import build_table_read_script, run_table_read_lint, synthesize_table_read_audio
from .verify.tension_probe import run_tension_probe
from .verify.voice_subtext_probe import run_subtext_and_tell_probe


def _evaluate_coverage_with_panel(
    panel: CrossFamilyCoveragePanel,
    doc: Any,
    ws: WorldState | None,
    proj_dir: Path | None,
    pag: Any = None,
) -> dict[str, Any]:
    """Run CrossFamilyCoveragePanel using compact limited-series packet when applicable."""
    if ws is not None and ws.charter.is_limited_series:
        cov_payload = build_limited_series_coverage_packet(
            doc,
            ws,
            beat_cards=_load_beat_cards(proj_dir) or None,
            sequences=_load_sequences(proj_dir) or None,
            pagination=pag,
            max_chars=120000,
        )
        return panel.evaluate_draft(
            cov_payload,
            format_context=limited_series_coverage_context(ws),
            max_excerpt_chars=120000,
        )
    return panel.evaluate_draft(
        serialize_fountain(doc),
        format_context=limited_series_coverage_context(ws) if ws is not None else "",
    )


def _summarize_verification_snapshot(
    physics_rep: Any,
    breakdown_rep: Any,
    voice_rep: Any,
    coverage_rep: dict[str, Any] | None = None,
) -> dict[str, Any]:
    snap: dict[str, Any] = {
        "physics_passed": bool(physics_rep.passed),
        "total_pages": int(physics_rep.total_pages),
        "physics_issue_codes": [str(i.get("code") or "") for i in (physics_rep.issues or [])],
        "producible": bool(breakdown_rep.producible),
        "total_shoot_days": float(breakdown_rep.total_shoot_days),
        "voice_passed": bool(voice_rep.passed),
        "voice_differentiability": round(float(voice_rep.speaker_verification.voice_differentiability), 4),
        "confused_pairs": len(voice_rep.speaker_verification.confused_pairs),
    }
    if isinstance(coverage_rep, dict):
        snap["coverage_verdict"] = coverage_rep.get("consensus_verdict")
        snap["coverage_passed"] = coverage_rep.get("passed")
    return snap


def _revise_quality_key(
    physics_rep: Any,
    breakdown_rep: Any,
    voice_rep: Any,
    coverage_rep: dict[str, Any] | None = None,
    season_audit_dict: dict[str, Any] | None = None,
) -> tuple[int, int, int, int, int, int, float]:
    """Comparable tuple ranking revision snapshots (higher is better)."""
    cov_passed = 1 if (isinstance(coverage_rep, dict) and coverage_rep.get("passed")) else 0
    cov_verdict = str((coverage_rep or {}).get("consensus_verdict") or "")
    cov_rank = int(VERDICT_RANK.get(cov_verdict, -1))
    memos = (coverage_rep or {}).get("memos") or []
    judge_rank_sum = sum(
        int(VERDICT_RANK.get(str(m.get("verdict") or ""), 0))
        for m in memos
        if isinstance(m, dict)
    )
    gate_score = int(bool(physics_rep.passed)) + int(bool(breakdown_rep.producible))
    sa_errors = sum(
        1
        for f in ((season_audit_dict or {}).get("findings") or [])
        if isinstance(f, dict) and str(f.get("severity") or "").lower() == "error"
    )
    voice_ok = int(bool(getattr(voice_rep, "passed", True)))
    voice_v = round(float(voice_rep.speaker_verification.voice_differentiability), 4)
    return (cov_passed, cov_rank, judge_rank_sum, gate_score, -sa_errors, voice_ok, voice_v)


def _build_router(
    *,
    use_mock: bool = False,
    provider_name: str = "gemini",
    max_cost_usd: float | None = None,
    batch_mode: bool = True,
) -> ModelRouter:
    if use_mock:
        return ModelRouter(provider=MockProvider(), max_cost_usd=max_cost_usd, batch_mode=batch_mode)
    providers = {
        "gemini": GeminiProvider,
        "openai": OpenAIProvider,
        "anthropic": AnthropicProvider,
        "ollama": OllamaProvider,
    }
    cls = providers.get(provider_name.lower(), GeminiProvider)
    return ModelRouter(provider=cls(), max_cost_usd=max_cost_usd, batch_mode=batch_mode)


def _load_doc_and_state(
    target: str | Path,
    genre: str | None = None,
    tier: str | None = None,
) -> tuple[Any, WorldState | None, CausalPlotDAG | None, Path | None]:
    p = Path(target).resolve()
    if p.is_dir():
        script_path = p / "script" / "full_script.fountain"
        if not script_path.exists():
            raise FileNotFoundError(f"Missing {script_path}")
        doc = parse_fountain(script_path.read_text(encoding="utf-8"), source_path=str(script_path))
        ws = WorldState.load(p)
        if genre or tier:
            ws.charter = BudgetCharter.for_preset(
                genre=genre or ws.charter.genre,
                tier=tier or ws.charter.tier,
            )
        dag_path = p / "state" / "plot_dag.json"
        dag = CausalPlotDAG.from_dict(json.loads(dag_path.read_text(encoding="utf-8"))) if dag_path.exists() else None
        return doc, ws, dag, p

    doc = parse_fountain(p.read_text(encoding="utf-8"), source_path=str(p))
    ws = WorldState(charter=BudgetCharter.for_preset(genre=genre or "drama", tier=tier or "low_indie"))
    return doc, ws, None, None


def _load_planned_loc_ids(project_dir: Path | None) -> set[str] | None:
    if not project_dir:
        return None
    wr_path = project_dir / "plan" / "02_world_rules.json"
    if not wr_path.exists():
        return None
    data = json.loads(wr_path.read_text(encoding="utf-8"))
    ids = {str(loc["loc_id"]) for loc in (data.get("locations") or []) if isinstance(loc, dict) and loc.get("loc_id")}
    return ids or None


def _load_beat_cards(project_dir: Path | None) -> list[Any]:
    if not project_dir:
        return []
    from .engine.schemas import BeatCard

    bc_path = project_dir / "plan" / "06_beat_cards.json"
    if not bc_path.exists():
        return []
    data = json.loads(bc_path.read_text(encoding="utf-8"))
    return [BeatCard.from_dict(b) for b in (data.get("beat_cards") or []) if isinstance(b, dict)]


def _load_sequences(project_dir: Path | None) -> list[dict[str, Any]]:
    if not project_dir:
        return []
    sq_path = project_dir / "plan" / "05_eight_sequence_architecture.json"
    if not sq_path.exists():
        return []
    data = json.loads(sq_path.read_text(encoding="utf-8"))
    return [dict(s) for s in (data.get("sequences") or []) if isinstance(s, dict)]


def _resolve_episode_scene_ids(project_dir: Path, episode_num: int) -> list[str]:
    cards = _load_beat_cards(project_dir)
    if not cards:
        raise FileNotFoundError(f"Missing {project_dir / 'plan' / '06_beat_cards.json'} to resolve --episode {episode_num}")
    sids = [c.scene_id for c in cards if int(c.episode_num or c.sequence_num) == int(episode_num)]
    if not sids:
        raise ValueError(f"No scenes found for episode {episode_num} in plan/06_beat_cards.json")
    return sids


def _group_scenes_by_episode(
    doc: Any,
    beat_cards: list[Any],
    charter: BudgetCharter | None,
) -> dict[int, list[int]]:
    from .fountain.parser import map_scenes_to_episodes

    ch_per_ep = max(1, int((charter.chapters_per_episode if charter else None) or 5))
    grouped: dict[int, list[int]] = {}
    for ep_num, _ch_key, sc, _card in map_scenes_to_episodes(
        doc, beat_cards=beat_cards, chapters_per_episode=ch_per_ep
    ):
        grouped.setdefault(ep_num, []).append(sc.scene_index)
    return grouped


def _resolve_tier_for_format(raw_tier: str | None, format_type: str) -> str:
    if raw_tier and raw_tier.strip():
        return raw_tier.strip()
    return "bottle_series" if format_type == "limited_series" else "low_indie"


def _load_concept_file(path: str | Path) -> dict[str, Any]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    card = SeriesConceptCard.from_dict(raw)
    premise = f"{card.equation_hook} — {card.logline}".strip(" —")
    return {
        "card": card,
        "premise": premise,
        "genre": card.genre or "thriller",
        "title": card.title,
        "slug": card.concept_id,
        "concept_brief": card.to_charter_brief(),
    }


def configure_cli_logging(*, quiet: bool = False, verbose: bool = False) -> logging.Logger:
    """Configure live timestamped progress logging to stderr (preserving clean JSON stdout)."""
    logger = logging.getLogger("feature_writer")
    if quiet:
        level = logging.WARNING
    elif verbose:
        level = logging.DEBUG
    else:
        level = logging.INFO
    logger.setLevel(level)
    logger.propagate = False

    for existing in list(logger.handlers):
        if getattr(existing, "_feature_writer_cli", False):
            logger.removeHandler(existing)

    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s", datefmt="%H:%M:%S"))
    setattr(handler, "_feature_writer_cli", True)
    logger.addHandler(handler)
    return logger


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-q", "--quiet", action="store_true", default=argparse.SUPPRESS, help="Only log warnings and errors")
    common.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help="Enable debug logging to stderr")

    parser = argparse.ArgumentParser(
        prog="feature-writer",
        description="Feature-film screenplay harness",
        parents=[common],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", parents=[common], help="Initialize an isolated screenplay Git + SQLite project")
    p_init.add_argument("project_dir")
    p_init.add_argument("--slug", default=None)
    p_init.add_argument("--genre", default=None)
    p_init.add_argument("--tier", default=None, help="Budget tier (bottle_series|micro|low_indie|pro_indie|studio)")
    p_init.add_argument("--format", dest="format_type", choices=["feature", "limited_series"], default=None)
    p_init.add_argument("--episodes", type=int, default=None, help="Episode count for limited_series (default 6)")
    p_init.add_argument("--chapters-per-episode", type=int, default=None, help="Chapters per episode for limited_series (default 5)")
    p_init.add_argument("--max-locations", type=int, default=None, help="Override charter max_unique_locations")
    p_init.add_argument("--max-on-camera-cast", type=int, default=None, help="Cap on-camera speaking characters")
    p_init.add_argument("--prefer-catalog-sets", action=argparse.BooleanOptionalAction, default=None, help="Prefer reusing blender/standing_sets_catalog.json sets")
    p_init.add_argument("--concept-file", default=None, help="Optional Concept Card JSON emitted by `pitch`")
    p_init.add_argument("--title", default=None)

    p_status = sub.add_parser("status", parents=[common], help="Show SQLite + Git project status")
    p_status.add_argument("project_dir")

    p_branch = sub.add_parser("branch", parents=[common], help="Create a structural branch inside the project repo")
    p_branch.add_argument("project_dir")
    p_branch.add_argument("branch_name")
    p_branch.add_argument("--from-ref", default="HEAD")

    p_rb = sub.add_parser("rollback", parents=[common], help="Roll back project repo to an earlier Git commit")
    p_rb.add_argument("project_dir")
    p_rb.add_argument("commit_sha")
    p_rb.add_argument("--backup-branch", default=None)

    p_parse = sub.add_parser("parse", parents=[common], help="Parse and paginate a .fountain script")
    p_parse.add_argument("fountain_file")

    p_phys = sub.add_parser("verify-physics", parents=[common], help="Run deterministic screenplay physics linter")
    p_phys.add_argument("target", help=".fountain file or project directory")
    p_phys.add_argument("--genre", default=None)
    p_phys.add_argument("--tier", default=None)

    p_lp = sub.add_parser("breakdown", parents=[common], help="Run deterministic line-producer breakdown and schedule")
    p_lp.add_argument("target", help=".fountain file or project directory")
    p_lp.add_argument("--genre", default=None)
    p_lp.add_argument("--tier", default=None)
    p_lp.add_argument("--catalog", default="blender/standing_sets_catalog.json")

    p_fdx = sub.add_parser("export-fdx", parents=[common], help="Export lossless Final Draft XML (.fdx)")
    p_fdx.add_argument("target", help="Project directory or .fountain file")
    p_fdx.add_argument("-o", "--output", required=True)
    p_fdx.add_argument("--draft-preview", action="store_true", help="Add draft preview watermark")
    p_fdx.add_argument("--per-episode", action="store_true", help="Also write episodes/ep01.fdx..epNN.fdx beside output")

    p_nss = sub.add_parser("export-nss", parents=[common], help="Export scene(s) or episode(s) to NSS v0.2 (.nss.md)")
    p_nss.add_argument("target", help="Project directory or .fountain file")
    p_nss.add_argument("--scene", type=int, default=None, help="Scene index (1-based)")
    p_nss.add_argument("--episode", type=int, default=None, help="Episode number (1-based) to export as a multi-scene .nss.md")
    p_nss.add_argument("--all-episodes", action="store_true", help="Export all episodes as ep01.nss.md..epNN.nss.md into -o directory")
    p_nss.add_argument("--all-chapters", action="store_true", help="Export all chapters as ep01_ch01.nss.md.. into -o directory")
    p_nss.add_argument("-o", "--output", required=True)
    p_nss.add_argument("--catalog", default="blender/standing_sets_catalog.json")
    p_nss.add_argument("--enrich", action="store_true", help="Backfill missing character DNA, room zones/walls, props, and blocking via LLM")
    p_nss.add_argument("--provider", default="gemini")
    p_nss.add_argument("--mock", action="store_true")
    p_nss.add_argument("--max-cost-usd", type=float, default=5.0)

    p_sets = sub.add_parser("export-set-specs", parents=[common], help="Export Project Overlord set specs for unmatched or below-tier locations")
    p_sets.add_argument("target", help="Project directory or .fountain file")
    p_sets.add_argument("-o", "--output", required=True)
    p_sets.add_argument("--catalog", default="blender/standing_sets_catalog.json")
    p_sets.add_argument(
        "--upgrade-below-tier",
        choices=["none", "early_overlord", "modern"],
        default="early_overlord",
        help="Also emit Overlord upgrade specs for matched catalog sets below this readiness tier (default: early_overlord)",
    )
    p_sets.add_argument("--enrich", action="store_true", help="Consolidate locations and backfill missing SetSpec zones/walls/dimensions via LLM")
    p_sets.add_argument("--provider", default="gemini")
    p_sets.add_argument("--mock", action="store_true")
    p_sets.add_argument("--max-cost-usd", type=float, default=5.0)

    p_sync = sub.add_parser(
        "sync-set-ids",
        parents=[common],
        help="Sync generated Overlord set IDs into state/entities.json, exports/episodes/*.nss.md, and season_manifest.json",
    )
    p_sync.add_argument("target", help="Project directory")
    p_sync.add_argument("--set-spec", action="append", default=[], help="Path to Overlord set_spec.json (repeatable)")
    p_sync.add_argument("--nss", action="append", default=[], help="Explicit .nss.md file or directory to patch (repeatable)")
    p_sync.add_argument("--sets-dir", default="blender/sets", help="Directory containing finalized *.blend sets")
    p_sync.add_argument("--catalog", default="blender/standing_sets_catalog.json")
    p_sync.add_argument("--dry-run", action="store_true", help="Report changes without modifying files")
    p_sync.add_argument("--allow-unbuilt", action="store_true", help="Allow syncing set IDs not yet present in sets-dir or catalog")

    p_eval = sub.add_parser("eval", parents=[common], help="Run deterministic golden eval benchmark")
    p_eval.add_argument("--manifest", default="scripts/feature_writer/evals/golden_manifest.json")
    p_eval.add_argument("--out-dir", default=None)
    p_eval.add_argument("--catalog", default="blender/standing_sets_catalog.json")

    _BATCH_HELP = (
        "Use asynchronous Batch API (50%% off) for multi-request fan-out stages like fork search, "
        "tension probes, and pairwise coverage (default: enabled; pass --no-batch for sync)"
    )
    _POLISH_HELP = (
        "Run Stage-2 dialogue subtext, top/tail trimming & silent-pass rewrite per scene "
        "(default: enabled; pass --no-dialogue-polish to disable)"
    )

    p_est = sub.add_parser("estimate", parents=[common], help="Estimate bottom-up feature compute cost & token routing savings")
    p_est.add_argument("--scenes", type=int, default=None)
    p_est.add_argument("--format", dest="format_type", choices=["feature", "limited_series"], default="feature")
    p_est.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)

    p_plan = sub.add_parser("plan", parents=[common], help="Run Phase A MUSE 6-artifact Macro Architect")
    p_plan.add_argument("project_dir")
    p_plan.add_argument("--premise", default="")
    p_plan.add_argument("--concept-file", default=None, help="Optional Concept Card JSON emitted by `pitch`")
    p_plan.add_argument("--mock", action="store_true")
    p_plan.add_argument("--provider", default="gemini")
    p_plan.add_argument("--auto-approve", action="store_true")
    p_plan.add_argument("--no-forks", action="store_true")
    p_plan.add_argument("--max-cost-usd", type=float, default=None)
    p_plan.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)
    p_plan.add_argument("--catalog", default="blender/standing_sets_catalog.json")
    p_plan.add_argument("--playbooks-dir", default=None)
    p_plan.add_argument("--skip-budget-gate", action="store_true")
    p_plan.add_argument(
        "--redteam-gate",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Run Phase A Red-Team Proof & Escalation Gate before drafting (default: on)",
    )

    p_app = sub.add_parser("approve", parents=[common], help="Approve a paused human review gate")
    p_app.add_argument("project_dir")
    p_app.add_argument("--gate", required=True)
    p_app.add_argument("--notes", default="")

    p_draft = sub.add_parser("draft", parents=[common], help="Run Phase B Character-Actor Sandbox drafting")
    p_draft.add_argument("project_dir")
    p_draft.add_argument("--scene", default=None, help="Single scene ID (e.g. S001 or E01_C01)")
    p_draft.add_argument("--scenes", default="", help="Comma-separated scene IDs")
    p_draft.add_argument("--episode", type=int, default=None, help="Draft all chapters belonging to episode N (1-based)")
    p_draft.add_argument("--mock", action="store_true")
    p_draft.add_argument("--provider", default="gemini")
    p_draft.add_argument("--max-cost-usd", type=float, default=None)
    p_draft.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)
    p_draft.add_argument("--llm-audit", action="store_true")
    p_draft.add_argument("--playbooks-dir", default=None)
    p_draft.add_argument("--run-probes", action="store_true")
    p_draft.add_argument("--tension-rollouts", type=int, default=12)
    p_draft.add_argument("--coverage-judges", default="")
    p_draft.add_argument("--drafting-family", default="gemini")
    p_draft.add_argument("--dialogue-polish", action=argparse.BooleanOptionalAction, default=True, help=_POLISH_HELP)

    p_res = sub.add_parser("resume", parents=[common], help="Resume a paused or crashed feature workflow")
    p_res.add_argument("project_dir")
    p_res.add_argument("--mock", action="store_true")
    p_res.add_argument("--provider", default="gemini")
    p_res.add_argument("--auto-approve", action="store_true")
    p_res.add_argument("--max-cost-usd", type=float, default=None)
    p_res.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)
    p_res.add_argument("--playbooks-dir", default=None)
    p_res.add_argument("--run-probes", action="store_true")
    p_res.add_argument("--tension-rollouts", type=int, default=12)
    p_res.add_argument("--coverage-judges", default="")
    p_res.add_argument("--drafting-family", default="gemini")
    p_res.add_argument("--dialogue-polish", action=argparse.BooleanOptionalAction, default=True, help=_POLISH_HELP)
    p_res.add_argument(
        "--redteam-gate",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Run Phase A Red-Team Proof & Escalation Gate before drafting (default: on)",
    )

    p_run = sub.add_parser(
        "run",
        parents=[common],
        help="Run full feature development workflow (init -> plan -> draft -> verify -> export-fdx -> export-set-specs)",
    )
    p_run.add_argument("project_dir")
    p_run.add_argument("--premise", default="", help="Logline or premise (required when initializing a new project)")
    p_run.add_argument("--concept-file", default=None, help="Optional Concept Card JSON emitted by `pitch` (hydrates premise/genre/lens)")
    p_run.add_argument("--slug", default=None)
    p_run.add_argument("--genre", default=None)
    p_run.add_argument("--tier", default=None, help="Budget tier (defaults to bottle_series for limited_series, low_indie for feature)")
    p_run.add_argument("--format", dest="format_type", choices=["feature", "limited_series"], default=None)
    p_run.add_argument("--episodes", type=int, default=None, help="Episode count for limited_series (default 6)")
    p_run.add_argument("--chapters-per-episode", type=int, default=None, help="Chapters per episode for limited_series (default 5)")
    p_run.add_argument("--max-locations", type=int, default=None, help="Override charter max_unique_locations")
    p_run.add_argument("--max-on-camera-cast", type=int, default=None, help="Cap on-camera speaking characters")
    p_run.add_argument("--prefer-catalog-sets", action=argparse.BooleanOptionalAction, default=None, help="Prefer reusing blender/standing_sets_catalog.json sets")
    p_run.add_argument("--title", default=None)
    p_run.add_argument(
        "--preset",
        choices=["default", "cine-mas"],
        default="default",
        help="Model-to-role routing preset ('cine-mas' routes prose/showrunner/punchup to kimi-k3.1-pro:cloud, antagonists to glm-5.4:cloud, leads to gemma4:cloud, fast/tension to deepseek-v4.1-flash:cloud, and macro-plan/audits/ExReflect to gemini-4-neon)",
    )
    p_run.add_argument("--provider", default="gemini", help="Default provider (gemini|openai|anthropic|ollama)")
    p_run.add_argument("--plan-model", default="", help="Phase A architect spec (provider or provider:model)")
    p_run.add_argument("--draft-model", default="", help="Phase B drafting spec (provider or provider:model)")
    p_run.add_argument("--sandbox-model", default="", help="Optional Phase B Character-Actor JSON sandbox spec (defaults to --draft-model)")
    p_run.add_argument("--antagonist-model", default="", help="Optional uncensored role-play spec for egoist/antagonist actors (e.g. ollama:glm-5.4:cloud)")
    p_run.add_argument("--audit-model", default="", help="Optional spec for Whole-Season Continuity & ExReflect Subtext Audit (e.g. gemini:gemini-4-neon)")
    p_run.add_argument("--fast-model", default="", help="Optional fast extractor spec for state_diff/continuity (provider or provider:model)")
    p_run.add_argument("--tension-model", default="", help="Tension probe spec (provider or provider:model)")
    p_run.add_argument("--voice-model", default="", help="Optional LLM voice probe spec (provider or provider:model)")
    p_run.add_argument("--polish-model", default="", help="Optional Stage-2 dialogue polish spec (defaults to --voice-model or --draft-model)")
    p_run.add_argument("--coverage-judges", default="", help="Comma-separated judge specs; auto-resolved if omitted")
    p_run.add_argument("--strict-cross-family", action="store_true", help="Fail instead of same-family judge fallback")
    p_run.add_argument(
        "--auto-approve",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Automatically approve human gates (default: on; pass --no-auto-approve or --pause-gates to review manually)",
    )
    p_run.add_argument("--pause-gates", action="store_false", dest="auto_approve", help="Pause at human review gates")
    p_run.add_argument("--no-forks", action="store_true")
    p_run.add_argument("--skip-budget-gate", action="store_true")
    p_run.add_argument(
        "--redteam-gate",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Run Phase A Red-Team Proof & Escalation Gate before drafting (default: on)",
    )
    p_run.add_argument("--run-sequence-probes", action="store_true", help="Run tension/voice/coverage probes after every sequence")
    p_run.add_argument("--skip-final-probes", action="store_true", help="Skip whole-script tension and coverage-panel evals at end")
    p_run.add_argument("--tension-rollouts", type=int, default=12)
    p_run.add_argument("--dialogue-polish", action=argparse.BooleanOptionalAction, default=None, help=_POLISH_HELP + " (auto-disabled when --showrunner-model is active unless explicitly passed)")
    p_run.add_argument("--showrunner-model", default="", help="Optional frontier Showrunner spec for whole-episode polish/revise (e.g. gemini:gemini-4-neon)")
    p_run.add_argument(
        "--showrunner-polish",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Run whole-episode Showrunner polish after Phase B (auto-enabled when --showrunner-model is set)",
    )
    p_run.add_argument(
        "--season-audit",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Run 1-call Whole-Season Continuity & Arc Audit before final revise/coverage (auto-enabled with --auto-revise)",
    )
    p_run.add_argument(
        "--revise-scope",
        choices=["auto", "scene", "episode"],
        default="auto",
        help="Post-draft auto-revise granularity: auto (episode for limited_series, scene for feature) | scene | episode",
    )
    p_run.add_argument("--max-revise-episodes", type=int, default=6, help="Max flagged episodes to revise in episode scope (default 6)")
    p_run.add_argument(
        "--max-revise-rounds",
        type=int,
        default=2,
        help="Max iterative auto-revise rounds when --auto-revise is enabled (default 2; stops early once coverage & gates pass)",
    )
    p_run.add_argument(
        "--auto-revise",
        action="store_true",
        default=False,
        help="Run surgical post-draft auto-revision on scenes or episodes flagged by audit, physics, voice, clock, or coverage notes",
    )
    p_run.add_argument("--max-revise-scenes", type=int, default=6, help="Max flagged scenes to revise in scene-scope --auto-revise")
    p_run.add_argument(
        "--pilot-first",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Break, draft & polish Episode 1 before breaking Episodes 2-N (default: on for limited_series)",
    )
    p_run.add_argument(
        "--punchup",
        action="store_true",
        default=False,
        help="Run optional plot-locked Comedy/Subtext/Table-Read Punch-Up pass after structural lock",
    )
    p_run.add_argument(
        "--punchup-model",
        default="",
        help="Optional provider or provider:model spec for plot-locked Punch-Up pass (implies --punchup)",
    )
    p_run.add_argument(
        "--shoot-silence",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Run Director's Shoot-the-Silence & Timing-Trim pass before export (default: on for limited_series)",
    )
    p_run.add_argument("--enrich-set-specs", action="store_true", help="Enrich WorldState DNA/zones/walls before exporting overlord_set_specs.json")
    p_run.add_argument(
        "--enrich-nss",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enrich per-scene zones, props, and multi-beat kinetic blocking when exporting episode NSS files (default: on; pass --no-enrich-nss for fast deterministic splitter)",
    )
    p_run.add_argument(
        "--upgrade-below-tier",
        choices=["none", "early_overlord", "modern"],
        default="early_overlord",
        help="Also emit Overlord upgrade specs for matched catalog sets below this readiness tier (default: early_overlord)",
    )
    p_run.add_argument("--catalog", default="blender/standing_sets_catalog.json")
    p_run.add_argument("--playbooks-dir", default=None)
    p_run.add_argument("--max-cost-usd", type=float, default=25.0)
    p_run.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)
    p_run.add_argument("--mock", action="store_true")

    p_aud = sub.add_parser("audit-continuity", parents=[common], help="Run ConStory-Bench 5-category continuity audit")
    p_aud.add_argument("project_dir")
    p_aud.add_argument("--scene", default="S001")
    p_aud.add_argument("--llm", action="store_true")
    p_aud.add_argument("--mock", action="store_true")
    p_aud.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)

    p_pt = sub.add_parser("probe-tension", parents=[common], help="Run 100-Endings narrative tension entropy probe")
    p_pt.add_argument("target", help=".fountain file or project directory")
    p_pt.add_argument("--sequences", type=int, default=None)
    p_pt.add_argument("--rollouts", type=int, default=20)
    p_pt.add_argument("--mock", action="store_true")
    p_pt.add_argument("--provider", default="ollama")
    p_pt.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)

    p_pv = sub.add_parser("probe-voice", parents=[common], help="Run blind speaker verification, somatic & theme-tell probe")
    p_pv.add_argument("target", help=".fountain file or project directory")
    p_pv.add_argument("--min-lines", type=int, default=3)
    p_pv.add_argument("--llm", action="store_true")
    p_pv.add_argument("--mock", action="store_true")
    p_pv.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)

    p_cov = sub.add_parser("coverage-panel", parents=[common], help="Run de-biased Cross-Family Coverage Panel")
    p_cov.add_argument("target", help=".fountain file or project directory")
    p_cov.add_argument("--drafting-family", default="gemini")
    p_cov.add_argument("--judges", default="openai,anthropic", help="Comma-separated judge specs (provider or provider:model)")
    p_cov.add_argument("--allow-same-family-fallback", action="store_true", help="Allow alternate same-family model fallback on collision")
    p_cov.add_argument("--mock", action="store_true")
    p_cov.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)

    p_hc = sub.add_parser("ingest-human-coverage", parents=[common], help="Triangulate 2+ independent human coverage JSON reports")
    p_hc.add_argument("reports", nargs="+", help="Paths to HumanCoverageReport JSON files")
    p_hc.add_argument("-o", "--output", default=None)

    p_pb = sub.add_parser("playbook-retrieve", parents=[common], help="Retrieve sharded ACE playbook bullets")
    p_pb.add_argument("playbooks_dir")
    p_pb.add_argument("--genre", required=True)
    p_pb.add_argument("--tier", required=True)
    p_pb.add_argument("--stage", required=True)
    p_pb.add_argument("--query", default="")
    p_pb.add_argument("--top-k", type=int, default=8)

    p_ec = sub.add_parser("export-training-corpus", parents=[common], help="Export license-hygienic POLARIS/SERGE corpus JSONL")
    p_ec.add_argument("input_json")
    p_ec.add_argument("-o", "--output", required=True)
    p_ec.add_argument("--manifest-out", default=None)
    p_ec.add_argument("--quarantine", action="store_true", help="Quarantine non-compliant trajectories instead of aborting")

    p_pol = sub.add_parser(
        "polish-dialogue",
        parents=[common],
        help="Run Stage-2 subtext, trim & silent-pass dialogue polish on an existing project",
    )
    p_pol.add_argument("project_dir")
    p_pol.add_argument("--scenes", default="", help="Optional comma-separated scene IDs (e.g. S01,S02,S03)")
    p_pol.add_argument("--episode", type=int, default=None, help="Polish all chapters belonging to episode N (1-based)")
    p_pol.add_argument("--provider", default="gemini", help="Default provider (gemini|openai|anthropic|ollama)")
    p_pol.add_argument("--model", default="", help="Optional provider:model spec (e.g. ollama:mistral-large-4:cloud)")
    p_pol.add_argument("--dry-run", action="store_true", help="Write previews to exports/dialogue_polish_preview/ without modifying scenes")
    p_pol.add_argument("--max-cost-usd", type=float, default=10.0)
    p_pol.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)
    p_pol.add_argument("--mock", action="store_true")

    p_sa = sub.add_parser(
        "audit-season",
        parents=[common],
        help="Run 1-pass Whole-Season Continuity, Prop-Custody, Speaker & Arc Audit",
    )
    p_sa.add_argument("project_dir")
    p_sa.add_argument("--provider", default="gemini", help="Default provider (gemini|openai|anthropic|ollama)")
    p_sa.add_argument("--model", default="", help="Optional provider:model spec (e.g. gemini:gemini-4-neon)")
    p_sa.add_argument("--max-cost-usd", type=float, default=5.0)
    p_sa.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)
    p_sa.add_argument("--mock", action="store_true")

    p_rev = sub.add_parser(
        "revise",
        parents=[common],
        help="Run post-draft auto-revision on flagged scenes or episodes of an existing project",
    )
    p_rev.add_argument("project_dir")
    p_rev.add_argument("--scope", choices=["auto", "scene", "episode"], default="auto", help="Revision granularity (auto -> episode for limited_series, scene for feature)")
    p_rev.add_argument("--scenes", default="", help="Optional comma-separated scene IDs to revise explicitly (forces scene scope)")
    p_rev.add_argument("--episodes", default="", help="Optional comma-separated 1-based episode numbers to revise explicitly (forces episode scope)")
    p_rev.add_argument("--max-scenes", type=int, default=6, help="Maximum flagged scenes to revise in scene scope (default 6)")
    p_rev.add_argument("--max-episodes", type=int, default=6, help="Maximum flagged episodes to revise in episode scope (default 6)")
    p_rev.add_argument("--season-audit", action=argparse.BooleanOptionalAction, default=None, help="Run Whole-Season Continuity Audit before revising (auto-enabled in episode scope)")
    p_rev.add_argument("--provider", default="gemini", help="Default provider (gemini|openai|anthropic|ollama)")
    p_rev.add_argument("--model", default="", help="Optional provider:model spec for Scope 1 revisions")
    p_rev.add_argument("--coverage-judges", default="", help="Optional comma-separated judge specs for --run-coverage")
    p_rev.add_argument("--drafting-family", default="gemini", help="Drafting family for cross-family coverage guard")
    p_rev.add_argument("--strict-cross-family", action="store_true", help="Fail instead of same-family judge fallback")
    p_rev.add_argument("--run-coverage", action="store_true", help="Evaluate coverage after revising (and before if no saved report)")
    p_rev.add_argument(
        "--fresh-before-coverage",
        action="store_true",
        help="Re-run coverage before revising even when a saved coverage report exists",
    )
    p_rev.add_argument("--re-export", action="store_true", help="Refresh .fdx and episode .fdx/.nss.md exports after revising")
    p_rev.add_argument(
        "--enrich-nss",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enrich multi-beat kinetic blocking when re-exporting episode NSS files (default: on)",
    )
    p_rev.add_argument("--dry-run", action="store_true", help="Write previews to exports/auto_revise_preview/ without modifying scenes")
    p_rev.add_argument("--catalog", default="blender/standing_sets_catalog.json")
    p_rev.add_argument("--max-cost-usd", type=float, default=5.0)
    p_rev.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)
    p_rev.add_argument("--mock", action="store_true")

    p_pitch = sub.add_parser(
        "pitch",
        parents=[common],
        help="Generate a diverse 'Familiar Frame x Unexpected Lens' slate of limited-series concepts",
    )
    p_pitch.add_argument("out_dir", help="Directory to write slate.md, slate.json, and concepts/*.json")
    p_pitch.add_argument("--count", type=int, default=6)
    p_pitch.add_argument("--engine", default=None, help="Filter to a specific streaming engine_id")
    p_pitch.add_argument(
        "--lens-family",
        default=None,
        choices=["genre_mashup", "tonal_inversion", "structural_constraint"],
        help="Filter to a specific unexpected-lens family",
    )
    p_pitch.add_argument("--genre", default=None, help="Optional genre override across sampled pitches")
    p_pitch.add_argument("--seed", default="random", help="Integer seed or 'random' (default: random)")
    p_pitch.add_argument("--provider", default="gemini")
    p_pitch.add_argument("--plan-model", default="", help="Optional provider or provider:model for prose pitching")
    p_pitch.add_argument(
        "--plan-models",
        default="",
        help="Comma-separated provider:model specs for multi-model Pass 1 writers' room (overrides --plan-model)",
    )
    p_pitch.add_argument("--fast-model", default="", help="Optional provider or provider:model for card conversion")
    p_pitch.add_argument(
        "--critic-model",
        default="",
        help="Optional cross-family provider or provider:model for adversarial triage & slate skeleton diversity",
    )
    p_pitch.add_argument(
        "--embed-model",
        default="",
        help="Optional provider or provider:model for Pass 4 embeddings (e.g. 'ollama' for embeddinggemma-2)",
    )
    p_pitch.add_argument("--punchup", action="store_true", default=False, help="Enable Pass 5 showrunner punch-up")
    p_pitch.add_argument(
        "--punchup-model",
        default="",
        help="Optional provider or provider:model for Pass 5 showrunner punch-up (implies --punchup)",
    )
    p_pitch.add_argument(
        "--oversample",
        type=float,
        default=2.0,
        help="Candidate over-generation multiplier before triage/diversity pruning (default: 2.0)",
    )
    p_pitch.add_argument(
        "--catalog-only",
        action="store_true",
        default=False,
        help="Disable bespoke hero sets (require 100%% existing standing_sets_catalog.json sets)",
    )
    p_pitch.add_argument(
        "--min-set-tier",
        choices=["any", "early_overlord", "modern"],
        default="any",
        help="Minimum standing set readiness tier required for catalog picks (default: any)",
    )
    p_pitch.add_argument(
        "--max-overlord-builds",
        type=int,
        default=None,
        help="Optional cap on combined bespoke + legacy_procedural Overlord builds per concept",
    )
    p_pitch.add_argument("--catalog", default="blender/standing_sets_catalog.json")
    p_pitch.add_argument("--max-cost-usd", type=float, default=5.0)
    p_pitch.add_argument(
        "--batch",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Use asynchronous Batch API for pitch fan-out (default: False for low latency; pass --batch to enable)",
    )
    p_pitch.add_argument("--mock", action="store_true")

    p_sel = sub.add_parser(
        "select-concept",
        parents=[common],
        help="Record a human concept selection from a generated pitch slate",
    )
    p_sel.add_argument("slate_dir")
    p_sel.add_argument("--concept-id", required=True)
    p_sel.add_argument("--notes", default="")

    p_pu = sub.add_parser(
        "punchup",
        parents=[common],
        help="Run plot-locked Comedy / Subtext / Spoken-Rhythm Punch-Up pass on locked episodes",
    )
    p_pu.add_argument("project_dir")
    p_pu.add_argument("--episodes", default="", help="Optional comma-separated 1-based episode numbers")
    p_pu.add_argument("--provider", default="gemini")
    p_pu.add_argument("--model", default="", help="Optional provider:model spec (e.g. ollama:deepseek-v4.1-flash:cloud)")
    p_pu.add_argument("--dry-run", action="store_true", help="Write previews to exports/punchup_preview/")
    p_pu.add_argument("--max-cost-usd", type=float, default=5.0)
    p_pu.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)
    p_pu.add_argument("--mock", action="store_true")

    p_tr = sub.add_parser(
        "table-read",
        parents=[common],
        help="Lint spoken performability (breath, nested prose, rhythm clones) and optionally synthesize Higgs v3, Gemini TTS, or Kokoro audio",
    )
    p_tr.add_argument("target", help=".fountain file or project directory")
    p_tr.add_argument("--episode", type=int, default=1, help="Episode number to target for audio/cue sheet (default 1)")
    p_tr.add_argument("--tts", action="store_true", help="Synthesize table-read MP3 via local ComfyUI (higgs3/kokoro) or Gemini TTS (gemini) + ffmpeg")
    p_tr.add_argument("--engine", choices=["higgs3", "gemini", "kokoro"], default="higgs3", help="TTS engine (default: higgs3 Voice Clone)")
    p_tr.add_argument("--tts-model", default="gemini-3.8-flash-tts", help="Gemini TTS model ID when --engine gemini (default: gemini-3.8-flash-tts)")
    p_tr.add_argument("--gemini-voices-catalog", default="references/gemini_tts_voices.json", help="Cached Gemini Extended Voice Library JSON path")
    p_tr.add_argument("--refresh-gemini-voices", action="store_true", help="Refresh cached Gemini prebuilt Extended Voice Library (free GET /v1beta/voices)")
    p_tr.add_argument("--tts-concurrency", type=int, default=4, help="Max concurrent Gemini TTS requests (1-8, default: 4)")
    p_tr.add_argument("--narrate", action=argparse.BooleanOptionalAction, default=True, help="Narrate scene headings and action lines during --tts (default: enabled)")
    p_tr.add_argument("--dialogue-only", action="store_true", help="Synthesize spoken character dialogue only (alias for --no-narrate)")
    p_tr.add_argument("--narrator-voice", default="", help="Override narrator voice (voices/*.mp3 for higgs3, prebuilt voice ID/name for gemini, or Kokoro ID)")
    p_tr.add_argument("--voices-catalog", default="voices/voices.json", help="Path to cloned voice reference catalog JSON (default: voices/voices.json)")
    p_tr.add_argument("--voice-pool", choices=["auto", "common_voice", "omnivoice"], default="auto", help="Reference voice pool preference for higgs3 (default: auto)")
    p_tr.add_argument("--tags", choices=["auto", "llm", "heuristic", "none"], default="auto", help="Control-tag mode (auto -> llm for higgs3/gemini, heuristic in --mock, none for kokoro)")
    p_tr.add_argument("--provider", default="gemini", help="Default provider for LLM inline-tag annotation (gemini|ollama|openai|anthropic)")
    p_tr.add_argument("--tag-model", default="", help="Optional provider:model spec for inline-tag annotation (default: gemini:gemini-helium, or ollama:qwen4:35b-a3b-q4_K_M when --provider ollama)")
    p_tr.add_argument("--from-cue-sheet", default="", help="Load an existing/edited epXX_table_read.json and re-synthesize without re-tagging")
    p_tr.add_argument("--seed", type=int, default=1077890811, help="Base deterministic seed for Higgs v3 generation (default: 1077890811)")
    p_tr.add_argument("--no-cache", action="store_true", help="Disable content-hash clip caching in epXX_lines/")
    p_tr.add_argument("--max-cost-usd", type=float, default=2.0, help="Maximum cost cap for LLM inline-tag annotation and Gemini TTS synthesis")
    p_tr.add_argument("--comfy-url", default="", help="ComfyUI base URL (defaults to COMFY_URL / http://localhost:8188)")
    p_tr.add_argument("--workflow", default="", help="ComfyUI TTS workflow JSON path (auto-defaults by --engine)")
    p_tr.add_argument("--pause-ms", type=int, default=None, help="Override silence pause in ms between cues (default: element-aware 1000/500/450/300ms)")
    p_tr.add_argument("--out-dir", default="", help="Output directory for cue sheet & MP3 (defaults to <project>/exports/table_read)")
    p_tr.add_argument("--mock", action="store_true", help="Generate deterministic mock MP3 stub without calling ComfyUI")

    p_ss = sub.add_parser(
        "shoot-silence",
        parents=[common],
        help="Run plot-locked Director's Shoot-the-Silence & Timing-Trim pass (visual buttons over spoken buttons)",
    )
    p_ss.add_argument("project_dir")
    p_ss.add_argument("--episodes", default="", help="Optional comma-separated 1-based episode numbers")
    p_ss.add_argument("--provider", default="gemini")
    p_ss.add_argument("--model", default="", help="Optional provider:model spec")
    p_ss.add_argument("--force", action="store_true", help="Process even episodes already under target talkiness thresholds")
    p_ss.add_argument("--dry-run", action="store_true", help="Write previews to exports/shoot_silence_preview/")
    p_ss.add_argument("--max-cost-usd", type=float, default=5.0)
    p_ss.add_argument("--batch", action=argparse.BooleanOptionalAction, default=True, help=_BATCH_HELP)
    p_ss.add_argument("--mock", action="store_true")

    return parser


def _summarize_args(args: argparse.Namespace) -> str:
    keys = (
        "project_dir",
        "target",
        "fountain_file",
        "provider",
        "batch",
        "mock",
        "max_cost_usd",
        "scenes",
        "scene",
        "gate",
        "branch_name",
    )
    parts: list[str] = []
    for k in keys:
        if hasattr(args, k):
            val = getattr(args, k)
            if val not in (None, "", False):
                parts.append(f"{k}={val!r}")
    return ", ".join(parts)


def main(argv: list[str] | None = None) -> int:
    load_dotenv_file()
    parser = build_parser()
    args = parser.parse_args(argv)
    logger = configure_cli_logging(
        quiet=bool(getattr(args, "quiet", False)),
        verbose=bool(getattr(args, "verbose", False)),
    )
    started = time.monotonic()
    summary = _summarize_args(args)
    logger.info("[cli] Starting '%s'%s", args.command, f" ({summary})" if summary else "")
    rc = 1
    try:
        rc = _dispatch(args, logger)
    finally:
        logger.info("[cli] Completed '%s' (exit=%s, elapsed=%.2fs)", args.command, rc, time.monotonic() - started)
    return rc


def _dispatch(args: argparse.Namespace, logger: logging.Logger) -> int:
    if args.command == "init":
        concept = _load_concept_file(args.concept_file) if args.concept_file else None
        eff_format = args.format_type or ("limited_series" if concept else "feature")
        eff_genre = args.genre or (concept["genre"] if concept else "thriller")
        eff_slug = args.slug or (concept["slug"] if concept else None)
        if not eff_slug:
            raise ValueError("--slug is required unless --concept-file is provided.")
        eff_title = args.title or (concept["title"] if concept else None)
        eff_tier = _resolve_tier_for_format(args.tier, eff_format)
        logger.info(
            "[init] Initializing project at %s (slug=%s, format=%s, genre=%s, tier=%s)",
            args.project_dir,
            eff_slug,
            eff_format,
            eff_genre,
            eff_tier,
        )
        store = ProjectStore.init_project(
            args.project_dir,
            slug=eff_slug,
            genre=eff_genre,
            budget_tier=eff_tier,
            title=eff_title,
            format_type=eff_format,
            episode_count=args.episodes,
            chapters_per_episode=args.chapters_per_episode,
            max_unique_locations=args.max_locations,
            max_on_camera_characters=args.max_on_camera_cast,
            prefer_catalog_sets=args.prefer_catalog_sets,
            concept_brief=concept["concept_brief"] if concept else None,
        )
        print(json.dumps(store.get_status(), indent=2))
        return 0

    if args.command == "status":
        logger.info("[status] Reading project state from %s", args.project_dir)
        print(json.dumps(ProjectStore(args.project_dir).get_status(), indent=2))
        return 0

    if args.command == "branch":
        logger.info("[branch] Creating branch '%s' from %s in %s", args.branch_name, args.from_ref, args.project_dir)
        sha = ProjectStore(args.project_dir).create_branch(args.branch_name, from_ref=args.from_ref)
        print(json.dumps({"branch": args.branch_name, "head_commit": sha}, indent=2))
        return 0

    if args.command == "rollback":
        logger.info("[rollback] Rolling back %s to %s", args.project_dir, args.commit_sha)
        res = ProjectStore(args.project_dir).rollback_to_commit(args.commit_sha, backup_branch=args.backup_branch)
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "parse":
        logger.info("[parse] Parsing & paginating %s", args.fountain_file)
        doc = parse_fountain(Path(args.fountain_file).read_text(encoding="utf-8"), source_path=args.fountain_file)
        pag = paginate_document(doc)
        logger.info("[parse] %d scenes, %d pages (%d eighths)", len(doc.scenes), pag.total_pages, pag.total_eighths)
        print(
            json.dumps(
                {
                    "title": doc.title_page.get_first("Title"),
                    "scenes": len(doc.scenes),
                    "characters": doc.all_characters(),
                    "pagination": {
                        "total_pages": pag.total_pages,
                        "total_eighths": pag.total_eighths,
                        "dialogue_words": pag.total_dialogue_words,
                        "dense_action_count": pag.dense_action_count,
                    },
                },
                indent=2,
            )
        )
        return 0

    if args.command == "verify-physics":
        logger.info("[verify-physics] Loading %s", args.target)
        doc, ws, dag, proj_dir = _load_doc_and_state(args.target, genre=args.genre, tier=args.tier)
        pag = paginate_document(doc)
        beat_cards = _load_beat_cards(proj_dir)
        report = lint_screenplay_physics(
            doc,
            pagination=pag,
            charter=ws.charter if ws else None,
            plot_dag=dag,
            beat_cards=beat_cards or None,
        )
        logger.info("[verify-physics] passed=%s (%d pages, %.1f runtime min)", report.passed, report.total_pages, report.empirical_runtime_min)
        print(json.dumps(report.to_dict(), indent=2))
        return 0 if report.passed else 1

    if args.command == "breakdown":
        logger.info("[breakdown] Analyzing producibility for %s", args.target)
        doc, ws, _, _ = _load_doc_and_state(args.target, genre=args.genre, tier=args.tier)
        pag = paginate_document(doc)
        report = analyze_producibility(
            doc,
            pagination=pag,
            charter=ws.charter if ws else None,
            standing_sets_catalog_path=args.catalog,
            world_state=ws,
        )
        logger.info("[breakdown] producible=%s, unique_locations=%d, shoot_days=%s", report.producible, report.unique_locations, report.total_shoot_days)
        print(json.dumps(report.to_dict(), indent=2))
        return 0 if report.producible else 1

    if args.command == "export-fdx":
        logger.info("[export-fdx] Exporting %s -> %s", args.target, args.output)
        doc, ws, _, proj_dir = _load_doc_and_state(args.target)
        watermark = "DRAFT PREVIEW - NOT FOR PRODUCTION" if args.draft_preview else None

        pag = paginate_document(doc)
        xml_str = export_fdx(doc, pagination=pag, watermark=watermark)
        errs = validate_fdx_xml(xml_str)
        if errs:
            print(json.dumps({"error": "Invalid FDX XML generated", "details": errs}, indent=2))
            return 1
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(xml_str, encoding="utf-8")
        result: dict[str, Any] = {"exported": str(out_path), "pages": pag.total_pages}
        if args.per_episode:
            beat_cards = _load_beat_cards(proj_dir)
            seqs = {int(s.get("episode_num") or s.get("sequence_num") or 0): s for s in _load_sequences(proj_dir)}
            grouped = _group_scenes_by_episode(doc, beat_cards, ws.charter if ws else None)
            ep_dir = out_path.parent / "episodes"
            ep_dir.mkdir(parents=True, exist_ok=True)
            ep_files: list[str] = []
            for ep_num in sorted(grouped.keys()):
                ep_title = str((seqs.get(ep_num) or {}).get("title") or "")
                ep_doc = build_episode_document(doc, grouped[ep_num], episode_num=ep_num, episode_title=ep_title)
                ep_pag = paginate_document(ep_doc)
                ep_xml = export_fdx(ep_doc, pagination=ep_pag, watermark=watermark)
                ep_errs = validate_fdx_xml(ep_xml)
                if ep_errs:
                    raise ValueError(f"Episode {ep_num} FDX failed validation: {ep_errs}")
                ep_file = ep_dir / f"ep{ep_num:02d}.fdx"
                ep_file.write_text(ep_xml, encoding="utf-8")
                ep_files.append(str(ep_file))
            result["episode_fdx_files"] = ep_files
        logger.info("[export-fdx] Wrote %s (%d pages)", out_path, pag.total_pages)
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "export-nss":
        modes = sum(
            [
                args.scene is not None,
                args.episode is not None,
                bool(args.all_episodes),
                bool(args.all_chapters),
            ]
        )
        if modes != 1:
            raise ValueError("export-nss requires exactly one of --scene, --episode, --all-episodes, or --all-chapters")
        doc, ws, _, proj_dir = _load_doc_and_state(args.target)
        planned_loc_ids = _load_planned_loc_ids(proj_dir)
        beat_cards = _load_beat_cards(proj_dir)
        seqs = {int(s.get("episode_num") or s.get("sequence_num") or 0): s for s in _load_sequences(proj_dir)}

        router = None
        if args.enrich:
            router = _build_router(
                use_mock=args.mock,
                provider_name=args.provider,
                max_cost_usd=args.max_cost_usd,
                batch_mode=False,
            )
            enrich_summary = enrich_world_state_for_nss(
                ws or WorldState(),
                doc,
                router,
                plan_dir=(proj_dir / "plan") if proj_dir else None,
                project_dir=proj_dir,
                planned_loc_ids=planned_loc_ids,
            )
            logger.info("[export-nss] Enriched world state (%s)", enrich_summary)

        if args.scene is not None:
            logger.info("[export-nss] Exporting scene #%d from %s -> %s", args.scene, args.target, args.output)
            scene_enrichment = None
            if router is not None:
                matching_scene = [s for s in doc.scenes if s.scene_index == args.scene]
                if not matching_scene:
                    raise ValueError(f"Scene index {args.scene} not found in document")
                scene_enrichment = enrich_scene_for_nss(
                    matching_scene[0], ws or WorldState(), router, catalog_path=args.catalog
                )
            matched_card = next(
                (c for c in beat_cards if 0 <= args.scene - 1 < len(doc.scenes) and c.scene_id == doc.scenes[args.scene - 1].scene_id),
                beat_cards[args.scene - 1] if 0 <= args.scene - 1 < len(beat_cards) else None,
            )
            nss_text = export_scene_to_nss(
                doc,
                scene_index=args.scene,
                world_state=ws,
                catalog_path=args.catalog,
                scene_enrichment=scene_enrichment,
                planned_loc_ids=planned_loc_ids,
                hero_prop_focus=str(getattr(matched_card, "hero_prop_focus", "") or "") if matched_card else "",
            )
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(nss_text, encoding="utf-8")
            print(json.dumps({"exported_nss": str(out_path), "scene_index": args.scene, "enriched": bool(args.enrich)}, indent=2))
            return 0

        grouped = _group_scenes_by_episode(doc, beat_cards, ws.charter if ws else None)
        scene_by_idx = {s.scene_index: s for s in doc.scenes}
        series_prop_ids, recurring_cast_ids = compute_series_recurrence(
            doc, grouped, ws, planned_loc_ids=planned_loc_ids
        )

        if args.episode is not None:
            if args.episode not in grouped:
                raise ValueError(f"Episode {args.episode} not found (available: {sorted(grouped.keys())})")
            ep_indices = grouped[args.episode]
            ep_enrichments: dict[int, dict[str, Any]] = {}
            if router is not None:
                for si in ep_indices:
                    ep_enrichments[si] = enrich_scene_for_nss(
                    scene_by_idx[si], ws or WorldState(), router, catalog_path=args.catalog
                )
            ep_title = str((seqs.get(args.episode) or {}).get("title") or "")
            nss_text = export_episode_to_nss(
                doc,
                ep_indices,
                world_state=ws,
                catalog_path=args.catalog,
                episode_num=args.episode,
                episode_title=ep_title,
                planned_loc_ids=planned_loc_ids,
                scene_enrichments=ep_enrichments or None,
                series_prop_ids=series_prop_ids,
                recurring_cast_ids=recurring_cast_ids,
            )
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(nss_text, encoding="utf-8")
            print(
                json.dumps(
                    {
                        "exported_nss": str(out_path),
                        "episode": args.episode,
                        "scene_indices": ep_indices,
                        "enriched": bool(args.enrich),
                    },
                    indent=2,
                )
            )
            return 0

        out_dir = Path(args.output)
        out_dir.mkdir(parents=True, exist_ok=True)
        exported_files: list[str] = []
        if args.all_episodes:
            for ep_num in sorted(grouped.keys()):
                ep_indices = grouped[ep_num]
                ep_enrichments = {}
                if router is not None:
                    for si in ep_indices:
                        ep_enrichments[si] = enrich_scene_for_nss(
                    scene_by_idx[si], ws or WorldState(), router, catalog_path=args.catalog
                )
                ep_title = str((seqs.get(ep_num) or {}).get("title") or "")
                nss_text = export_episode_to_nss(
                    doc,
                    ep_indices,
                    world_state=ws,
                    catalog_path=args.catalog,
                    episode_num=ep_num,
                    episode_title=ep_title,
                    planned_loc_ids=planned_loc_ids,
                    scene_enrichments=ep_enrichments or None,
                    beat_cards=beat_cards or None,
                    series_prop_ids=series_prop_ids,
                    recurring_cast_ids=recurring_cast_ids,
                )
                ep_file = out_dir / f"ep{ep_num:02d}.nss.md"
                ep_file.write_text(nss_text, encoding="utf-8")
                exported_files.append(str(ep_file))
        else:
            for ep_num in sorted(grouped.keys()):
                for ch_pos, si in enumerate(grouped[ep_num], start=1):
                    sc_enrich = (
                        enrich_scene_for_nss(
                            scene_by_idx[si], ws or WorldState(), router, catalog_path=args.catalog
                        )
                        if router
                        else None
                    )
                    nss_text = export_scene_to_nss(
                        doc,
                        scene_index=si,
                        world_state=ws,
                        catalog_path=args.catalog,
                        scene_enrichment=sc_enrich,
                        planned_loc_ids=planned_loc_ids,
                    )
                    ch_file = out_dir / f"ep{ep_num:02d}_ch{ch_pos:02d}.nss.md"
                    ch_file.write_text(nss_text, encoding="utf-8")
                    exported_files.append(str(ch_file))
        print(json.dumps({"exported_files": exported_files, "count": len(exported_files), "enriched": bool(args.enrich)}, indent=2))
        return 0

    if args.command == "export-set-specs":
        logger.info("[export-set-specs] Exporting Overlord SetSpecs for %s -> %s", args.target, args.output)
        doc, ws, _, proj_dir = _load_doc_and_state(args.target)
        planned_loc_ids = _load_planned_loc_ids(proj_dir)
        ws = ws or WorldState()
        if args.enrich:
            router = _build_router(
                use_mock=args.mock,
                provider_name=args.provider,
                max_cost_usd=args.max_cost_usd,
                batch_mode=False,
            )
            enrich_summary = enrich_world_state_for_nss(
                ws,
                doc,
                router,
                plan_dir=(proj_dir / "plan") if proj_dir else None,
                project_dir=proj_dir,
                planned_loc_ids=planned_loc_ids,
            )
            logger.info("[export-set-specs] Enriched world state (%s)", enrich_summary)
        specs = export_overlord_set_specs(
            ws,
            doc=doc,
            catalog_path=args.catalog,
            planned_loc_ids=planned_loc_ids,
            upgrade_below_tier=args.upgrade_below_tier,
        )
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps({"sets": specs}, indent=2) + "\n", encoding="utf-8")
        logger.info("[export-set-specs] Exported %d SetSpec(s)", len(specs))
        print(json.dumps({"exported_set_specs": str(out_path), "count": len(specs), "enriched": bool(args.enrich)}, indent=2))
        return 0

    if args.command == "sync-set-ids":
        result = sync_project_set_ids(
            args.target,
            set_spec_paths=args.set_spec or None,
            nss_paths=args.nss or None,
            sets_dir=args.sets_dir,
            catalog_path=args.catalog,
            dry_run=args.dry_run,
            allow_unbuilt=args.allow_unbuilt,
        )
        logger.info(
            "[sync-set-ids] %s entities=%d nss_files=%d nss_replacements=%d manifest=%d skipped=%d warnings=%d",
            "DRY-RUN" if args.dry_run else "APPLIED",
            len(result["entities_updated"]),
            len(result["nss_files_updated"]),
            result["nss_replacements"],
            len(result["manifest_updated"]),
            len(result["skipped_unbuilt"]),
            len(result["warnings"]),
        )
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "eval":
        logger.info("[eval] Running golden benchmark from %s", args.manifest)
        report = run_golden_eval(args.manifest, out_dir=args.out_dir, catalog_path=args.catalog)
        print(json.dumps(report, indent=2))
        return 0

    if args.command == "estimate":
        eff_scenes = args.scenes if args.scenes is not None else (30 if args.format_type == "limited_series" else 55)
        logger.info("[estimate] Computing cost breakdown for %d scenes (format=%s, batch=%s)", eff_scenes, args.format_type, args.batch)
        print(json.dumps(estimate_feature_run(num_scenes=eff_scenes, batch_mode=args.batch, format_type=args.format_type), indent=2))
        return 0

    if args.command == "plan":
        concept = _load_concept_file(args.concept_file) if args.concept_file else None
        eff_premise = args.premise.strip() or (concept["premise"] if concept else "")
        if not eff_premise:
            raise ValueError("--premise or --concept-file is required for `plan`.")
        if concept:
            ws_pre = WorldState.load(args.project_dir)
            ws_pre.charter.concept_brief = concept["concept_brief"]
            ws_pre.save(args.project_dir)
        logger.info("[plan] Initializing Phase A architect on provider=%s (mock=%s, batch=%s)", args.provider, args.mock, args.batch)
        router = _build_router(
            use_mock=args.mock,
            provider_name=args.provider,
            max_cost_usd=args.max_cost_usd,
            batch_mode=args.batch,
        )
        wf = FeatureWorkflow(
            args.project_dir, router, catalog_path=args.catalog, playbooks_dir=args.playbooks_dir
        )
        res = wf.run_phase_a(
            eff_premise,
            auto_approve=args.auto_approve,
            use_fork_search=not args.no_forks,
            enforce_budget_gate=not args.skip_budget_gate,
            enforce_redteam_gate=args.redteam_gate,
        )
        logger.info("[plan] Result status=%s, cost=$%.4f", res.get("status"), res.get("total_cost_usd", 0.0))
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") != "blocked_by_line_producer" else 1

    if args.command == "approve":
        logger.info("[approve] Approving gate '%s' in %s", args.gate, args.project_dir)
        res = ProjectStore(args.project_dir).approve_gate(args.gate, notes=args.notes)
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "draft":
        logger.info("[draft] Running Phase B drafting on provider=%s (mock=%s, batch=%s, probes=%s)", args.provider, args.mock, args.batch, args.run_probes)
        router = _build_router(
            use_mock=args.mock,
            provider_name=args.provider,
            max_cost_usd=args.max_cost_usd,
            batch_mode=args.batch,
        )
        panel = None
        if args.coverage_judges.strip():
            fams = [f.strip() for f in args.coverage_judges.split(",") if f.strip()]
            panel = CrossFamilyCoveragePanel(
                args.drafting_family,
                {fam: _build_router(use_mock=args.mock, provider_name=fam, batch_mode=args.batch) for fam in fams},
            )
        wf = FeatureWorkflow(
            args.project_dir, router, playbooks_dir=args.playbooks_dir, coverage_panel=panel
        )
        if args.episode is not None:
            sids = _resolve_episode_scene_ids(Path(args.project_dir), args.episode)
        else:
            sids = [args.scene] if args.scene else ([s.strip() for s in args.scenes.split(",") if s.strip()] or None)
        res = wf.run_phase_b(
            scene_ids=sids,
            use_llm_audit=args.llm_audit,
            run_sequence_probes=args.run_probes,
            tension_rollouts=args.tension_rollouts,
            dialogue_polish=args.dialogue_polish,
        )
        logger.info("[draft] Result status=%s, drafted=%d, cost=$%.4f", res.get("status"), len(res.get("drafted_scenes") or []), res.get("total_cost_usd", 0.0))
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") in {"phase_b_complete", "paused_for_human"} else 1

    if args.command == "resume":
        logger.info("[resume] Resuming workflow in %s on provider=%s (mock=%s, batch=%s)", args.project_dir, args.provider, args.mock, args.batch)
        router = _build_router(
            use_mock=args.mock,
            provider_name=args.provider,
            max_cost_usd=args.max_cost_usd,
            batch_mode=args.batch,
        )
        panel = None
        if args.coverage_judges.strip():
            fams = [f.strip() for f in args.coverage_judges.split(",") if f.strip()]
            panel = CrossFamilyCoveragePanel(
                args.drafting_family,
                {fam: _build_router(use_mock=args.mock, provider_name=fam, batch_mode=args.batch) for fam in fams},
            )
        wf = FeatureWorkflow(
            args.project_dir, router, playbooks_dir=args.playbooks_dir, coverage_panel=panel
        )
        res = wf.resume(
            auto_approve=args.auto_approve,
            enforce_redteam_gate=args.redteam_gate,
            run_sequence_probes=args.run_probes,
            tension_rollouts=args.tension_rollouts,
            dialogue_polish=args.dialogue_polish,
        )
        logger.info("[resume] Result status=%s, cost=$%.4f", res.get("status"), res.get("total_cost_usd", 0.0))
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") in {"phase_b_complete", "paused_for_human", "phase_a_complete"} else 1

    if args.command == "run":
        proj_dir = Path(args.project_dir).resolve()
        concept = _load_concept_file(args.concept_file) if args.concept_file else None
        eff_premise = args.premise.strip() or (concept["premise"] if concept else "")
        eff_format = args.format_type or ("limited_series" if concept else "feature")
        eff_genre = args.genre or (concept["genre"] if concept else "thriller")
        eff_title = args.title or (concept["title"] if concept else None)
        if not (proj_dir / "runtime" / "state.db").exists():
            slug = args.slug or (concept["slug"] if concept else None) or re.sub(r"[^a-z0-9_]+", "_", proj_dir.name.lower()).strip("_") or "feature_project"
            if not eff_premise:
                raise ValueError("--premise (or --concept-file) is required when initializing a new project.")
            eff_tier = _resolve_tier_for_format(args.tier, eff_format)
            logger.info(
                "[run] Initializing project at %s (slug=%s, format=%s, genre=%s, tier=%s)",
                proj_dir,
                slug,
                eff_format,
                eff_genre,
                eff_tier,
            )
            ProjectStore.init_project(
                proj_dir,
                slug=slug,
                genre=eff_genre,
                budget_tier=eff_tier,
                title=eff_title,
                format_type=eff_format,
                episode_count=args.episodes,
                chapters_per_episode=args.chapters_per_episode,
                max_unique_locations=args.max_locations,
                max_on_camera_characters=args.max_on_camera_cast,
                prefer_catalog_sets=args.prefer_catalog_sets,
                concept_brief=concept["concept_brief"] if concept else None,
            )
        elif not eff_premise and not (proj_dir / "plan" / "01_charter.json").exists():
            raise ValueError("--premise (or --concept-file) is required when plan/01_charter.json does not exist yet.")

        preset_defaults = (
            resolve_cinemas_role_defaults(args.provider)
            if (not args.mock and args.preset == "cine-mas")
            else {}
        )
        plan_spec = args.plan_model.strip() or preset_defaults.get("plan") or args.provider
        draft_spec = args.draft_model.strip() or preset_defaults.get("draft") or args.provider
        sandbox_spec = args.sandbox_model.strip() or preset_defaults.get("sandbox") or draft_spec
        antagonist_spec = args.antagonist_model.strip() or preset_defaults.get("antagonist") or (
            "ollama:glm-5.4:cloud" if (not args.mock and is_ollama_cloud_model(sandbox_spec)) else ""
        )
        fast_spec = args.fast_model.strip() or preset_defaults.get("fast") or draft_spec
        tension_spec = args.tension_model.strip() or preset_defaults.get("tension") or draft_spec
        voice_spec = args.voice_model.strip() or preset_defaults.get("voice") or ""
        polish_spec = args.polish_model.strip() or preset_defaults.get("polish") or voice_spec or draft_spec
        showrunner_spec = args.showrunner_model.strip() or preset_defaults.get("showrunner") or ""
        audit_spec = args.audit_model.strip() or preset_defaults.get("audit") or ""
        enable_showrunner_polish = (
            bool(args.showrunner_polish)
            if args.showrunner_polish is not None
            else bool(showrunner_spec)
        )
        eff_showrunner_spec = showrunner_spec or plan_spec
        eff_dialogue_polish = (
            bool(args.dialogue_polish)
            if args.dialogue_polish is not None
            else (not enable_showrunner_polish)
        )
        enable_season_audit = (
            bool(args.season_audit)
            if args.season_audit is not None
            else bool(args.auto_revise)
        )
        eff_is_ls = eff_format == "limited_series"
        if (proj_dir / "plan" / "01_charter.json").exists():
            try:
                ch_raw = json.loads((proj_dir / "plan" / "01_charter.json").read_text(encoding="utf-8"))
                eff_is_ls = str(ch_raw.get("format_type") or eff_format).strip().lower() == "limited_series"
            except Exception:
                pass
        eff_pilot_first = bool(args.pilot_first) if args.pilot_first is not None else eff_is_ls
        eff_shoot_silence = bool(args.shoot_silence) if args.shoot_silence is not None else eff_is_ls
        punchup_spec = args.punchup_model.strip() or preset_defaults.get("punchup") or ""
        eff_punchup = bool(args.punchup or args.punchup_model.strip() or args.preset == "cine-mas")

        if not args.mock:
            if is_high_slop_prose_spec(draft_spec, default_provider=args.provider):
                logger.warning(
                    "[run] CINE-MAS Warning: --draft-model '%s' is a structural/fast model with elevated prose slop; "
                    "recommend '--draft-model ollama:kimi-k3.1-pro:cloud' (or '--preset cine-mas') for final Fountain pages.",
                    draft_spec,
                )
            if enable_showrunner_polish and is_high_slop_prose_spec(eff_showrunner_spec, default_provider=args.provider):
                logger.warning(
                    "[run] CINE-MAS Warning: --showrunner-model '%s' exhibits elevated prose slop and may flatten character voices; "
                    "recommend '--showrunner-model ollama:kimi-k3.1-pro:cloud' and '--audit-model gemini:gemini-4-neon'.",
                    eff_showrunner_spec,
                )

        plan_router = build_router_from_spec(
            plan_spec,
            default_provider=args.provider,
            use_mock=args.mock,
            max_cost_usd=args.max_cost_usd,
            batch_mode=args.batch,
        )
        draft_router = (
            plan_router
            if draft_spec == plan_spec
            else build_router_from_spec(
                draft_spec,
                default_provider=args.provider,
                use_mock=args.mock,
                max_cost_usd=args.max_cost_usd,
                batch_mode=args.batch,
            )
        )
        fast_router = (
            draft_router
            if fast_spec == draft_spec
            else build_router_from_spec(
                fast_spec,
                default_provider=args.provider,
                use_mock=args.mock,
                max_cost_usd=args.max_cost_usd,
                batch_mode=args.batch,
            )
        )
        if sandbox_spec == draft_spec:
            sandbox_router = draft_router
        elif sandbox_spec == fast_spec:
            sandbox_router = fast_router
        elif sandbox_spec == plan_spec:
            sandbox_router = plan_router
        else:
            sandbox_router = build_router_from_spec(
                sandbox_spec,
                default_provider=args.provider,
                use_mock=args.mock,
                max_cost_usd=args.max_cost_usd,
                batch_mode=args.batch,
            )
        antagonist_router: ModelRouter | None = None
        if antagonist_spec and antagonist_spec != sandbox_spec:
            if antagonist_spec == draft_spec:
                antagonist_router = draft_router
            elif antagonist_spec == plan_spec:
                antagonist_router = plan_router
            else:
                antagonist_router = build_router_from_spec(
                    antagonist_spec,
                    default_provider=args.provider,
                    use_mock=args.mock,
                    max_cost_usd=args.max_cost_usd,
                    batch_mode=args.batch,
                )
        audit_router: ModelRouter | None = None
        if audit_spec:
            if audit_spec == plan_spec:
                audit_router = plan_router
            elif audit_spec == draft_spec:
                audit_router = draft_router
            else:
                audit_router = build_router_from_spec(
                    audit_spec,
                    default_provider=args.provider,
                    use_mock=args.mock,
                    max_cost_usd=args.max_cost_usd,
                    batch_mode=args.batch,
                )
        tension_router = (
            draft_router
            if tension_spec == draft_spec
            else build_router_from_spec(
                tension_spec,
                default_provider=args.provider,
                use_mock=args.mock,
                max_cost_usd=args.max_cost_usd,
                batch_mode=args.batch,
            )
        )
        voice_router = (
            build_router_from_spec(
                voice_spec,
                default_provider=args.provider,
                use_mock=args.mock,
                max_cost_usd=args.max_cost_usd,
                batch_mode=args.batch,
            )
            if voice_spec
            else None
        )
        if polish_spec == voice_spec and voice_router is not None:
            polish_router = voice_router
        elif polish_spec == draft_spec:
            polish_router = draft_router
        else:
            polish_router = build_router_from_spec(
                polish_spec,
                default_provider=args.provider,
                use_mock=args.mock,
                max_cost_usd=args.max_cost_usd,
                batch_mode=args.batch,
            )
        showrunner_router = None
        if enable_showrunner_polish or enable_season_audit or eff_shoot_silence:
            if eff_showrunner_spec == plan_spec:
                showrunner_router = plan_router
            elif eff_showrunner_spec == polish_spec:
                showrunner_router = polish_router
            elif eff_showrunner_spec == draft_spec:
                showrunner_router = draft_router
            else:
                showrunner_router = build_router_from_spec(
                    eff_showrunner_spec,
                    default_provider=args.provider,
                    use_mock=args.mock,
                    max_cost_usd=args.max_cost_usd,
                    batch_mode=args.batch,
                )
        punchup_router = None
        if eff_punchup:
            eff_punchup_spec = punchup_spec or eff_showrunner_spec or polish_spec
            if eff_punchup_spec == showrunner_spec and showrunner_router is not None:
                punchup_router = showrunner_router
            elif eff_punchup_spec == polish_spec:
                punchup_router = polish_router
            elif eff_punchup_spec == draft_spec:
                punchup_router = draft_router
            elif eff_punchup_spec == plan_spec:
                punchup_router = plan_router
            else:
                punchup_router = build_router_from_spec(
                    eff_punchup_spec,
                    default_provider=args.provider,
                    use_mock=args.mock,
                    max_cost_usd=args.max_cost_usd,
                    batch_mode=args.batch,
                )

        need_panel = bool(args.run_sequence_probes or not args.skip_final_probes)
        panel: CrossFamilyCoveragePanel | None = None
        judge_info: dict[str, Any] | None = None
        if need_panel:
            cov_judges_str = args.coverage_judges.strip() or preset_defaults.get("coverage_judges", "")
            explicit_judges = [s.strip() for s in cov_judges_str.split(",") if s.strip()] or None
            coverage_prose_spec = eff_showrunner_spec if enable_showrunner_polish else draft_spec
            panel, judge_info = build_smart_coverage_panel(
                coverage_prose_spec,
                explicit_judges=explicit_judges,
                default_provider=args.provider,
                use_mock=args.mock,
                batch_mode=args.batch,
                max_cost_usd=args.max_cost_usd,
                allow_same_family_fallback=not args.strict_cross_family,
            )

        def _role_model(r: ModelRouter | None, tier: ModelTier) -> str:
            if r is None:
                return ""
            return str(r.tier_models.get(tier.value) or getattr(r, "configured_model", "") or "")

        routing_info = {
            "plan": {"spec": plan_spec, "provider": plan_router.provider.name, "model": _role_model(plan_router, ModelTier.FRONTIER)},
            "draft": {
                "spec": draft_spec,
                "provider": draft_router.provider.name,
                "model": _role_model(draft_router, ModelTier.WORKHORSE),
                "frontier_model": _role_model(draft_router, ModelTier.FRONTIER),
            },
            "sandbox": {
                "spec": sandbox_spec,
                "provider": sandbox_router.provider.name,
                "model": _role_model(sandbox_router, ModelTier.WORKHORSE),
                "frontier_model": _role_model(sandbox_router, ModelTier.FRONTIER),
                **(
                    {
                        "antagonist_spec": antagonist_spec,
                        "antagonist_model": _role_model(antagonist_router, ModelTier.WORKHORSE),
                    }
                    if antagonist_router is not None
                    else {}
                ),
            },
            "fast": {"spec": fast_spec, "provider": fast_router.provider.name, "model": _role_model(fast_router, ModelTier.FAST)},
            "tension": {"spec": tension_spec, "provider": tension_router.provider.name, "model": _role_model(tension_router, ModelTier.FAST)},
            "voice": {
                "spec": voice_spec or "(deterministic)",
                "provider": voice_router.provider.name if voice_router else "deterministic",
                "model": _role_model(voice_router, ModelTier.WORKHORSE),
            },
            "polish": {
                "enabled": bool(eff_dialogue_polish),
                "spec": polish_spec if eff_dialogue_polish else "(disabled)",
                "provider": polish_router.provider.name,
                "model": _role_model(polish_router, ModelTier.WORKHORSE),
            },
            "showrunner": {
                "enabled": bool(enable_showrunner_polish),
                "spec": eff_showrunner_spec if enable_showrunner_polish else "(disabled)",
                "provider": showrunner_router.provider.name if showrunner_router else "",
                "model": _role_model(showrunner_router, ModelTier.FRONTIER) if showrunner_router else "",
            },
            "coverage": judge_info,
        }
        logger.info(
            "[run] Routing configured: plan=%s sandbox=%s draft=%s fast=%s tension=%s polish=%s showrunner=%s",
            plan_spec,
            sandbox_spec,
            draft_spec,
            fast_spec,
            tension_spec,
            polish_spec if eff_dialogue_polish else "off",
            eff_showrunner_spec if enable_showrunner_polish else "off",
        )

        wf = FeatureWorkflow(
            proj_dir,
            draft_router,
            catalog_path=args.catalog,
            playbooks_dir=args.playbooks_dir,
            coverage_panel=panel,
            tension_router=tension_router,
            plan_router=plan_router,
            voice_router=voice_router,
            fast_router=fast_router,
            polish_router=polish_router,
            sandbox_router=sandbox_router,
            antagonist_router=antagonist_router,
            showrunner_router=showrunner_router,
        )
        wf_res = wf.resume(
            premise=eff_premise,
            auto_approve=args.auto_approve,
            use_fork_search=not args.no_forks,
            enforce_budget_gate=not args.skip_budget_gate,
            enforce_redteam_gate=args.redteam_gate,
            run_sequence_probes=args.run_sequence_probes,
            tension_rollouts=args.tension_rollouts,
            dialogue_polish=eff_dialogue_polish,
            pilot_first=eff_pilot_first,
            enable_showrunner_pilot_polish=enable_showrunner_polish,
        )
        if wf_res.get("status") != "phase_b_complete":
            out_early = {
                "status": wf_res.get("status"),
                "project_dir": str(proj_dir),
                "workflow": wf_res,
                "routing": routing_info,
                "total_cost_usd": wf._combined_cost_usd(),
            }
            print(json.dumps(out_early, indent=2))
            return 0 if wf_res.get("status") == "paused_for_human" else 1

        logger.info("[run] Phase B complete; running whole-script verification & exports...")
        from .engine.writer_agent import normalize_project_fountain

        pre_ws = WorldState.load(proj_dir)
        norm_count = normalize_project_fountain(proj_dir, pre_ws)
        if norm_count:
            logger.info("[run] Normalized Fountain IDs/sluglines in %d scene file(s).", norm_count)
        doc, ws, dag, _ = _load_doc_and_state(proj_dir)
        ws = ws or WorldState()
        beat_cards = _load_beat_cards(proj_dir)
        pag = paginate_document(doc)
        showrunner_res: dict[str, Any] | None = None
        if enable_showrunner_polish:
            done_steps = wf.store.completed_steps()
            done_sr_eps = wf.store.completed_polished_episodes()
            sr_episodes: list[int] | None = None
            if ws.charter.is_limited_series:
                ep_count = max(1, int(ws.charter.episode_count or 6))
                sr_episodes = [e for e in range(1, ep_count + 1) if e not in done_sr_eps]
            elif any(s.startswith("showrunner_episode_polish") for s in done_steps):
                sr_episodes = []
            if sr_episodes is None or sr_episodes:
                showrunner_res = wf.run_showrunner_episode_polish(episodes=sr_episodes)
                doc, ws, dag, _ = _load_doc_and_state(proj_dir)
                ws = ws or WorldState()
                pag = paginate_document(doc)
            else:
                logger.info(
                    "[run] Showrunner episode polish already checkpointed for episodes %s; skipping",
                    sorted(done_sr_eps),
                )

        season_audit_dict: dict[str, Any] | None = None
        if enable_season_audit:
            cached_sa_path = proj_dir / "exports" / "season_audit_report.json"
            full_script_path = proj_dir / "script" / "full_script.fountain"
            if (
                showrunner_res is None
                and cached_sa_path.exists()
                and full_script_path.exists()
                and cached_sa_path.stat().st_mtime >= full_script_path.stat().st_mtime
            ):
                try:
                    season_audit_dict = json.loads(cached_sa_path.read_text(encoding="utf-8"))
                    logger.info(
                        "[SeasonAudit] Reusing up-to-date season_audit_report.json (passed=%s, findings=%d)",
                        season_audit_dict.get("passed"),
                        len(season_audit_dict.get("findings") or []),
                    )
                except Exception:
                    season_audit_dict = None
            if season_audit_dict is None:
                sa_rep = run_whole_season_audit(
                    doc,
                    ws,
                    audit_router or showrunner_router or plan_router,
                    project_dir=proj_dir,
                    plan_dir=proj_dir / "plan",
                    beat_cards=beat_cards or None,
                )
                season_audit_dict = sa_rep.to_dict()
                exports_dir_pre = proj_dir / "exports"
                exports_dir_pre.mkdir(parents=True, exist_ok=True)
                cached_sa_path.write_text(
                    json.dumps(season_audit_dict, indent=2) + "\n", encoding="utf-8"
                )

        physics_rep = lint_screenplay_physics(
            doc,
            pagination=pag,
            charter=ws.charter,
            plot_dag=dag,
            beat_cards=beat_cards or None,
        )
        breakdown_rep = analyze_producibility(
            doc,
            pagination=pag,
            charter=ws.charter,
            standing_sets_catalog_path=args.catalog,
            world_state=ws,
        )
        voice_rep = run_subtext_and_tell_probe(
            doc, voice_router, use_llm=bool(voice_router), world_state=ws
        )

        tension_rep_dict: dict[str, Any] | None = None
        coverage_rep_dict: dict[str, Any] | None = None
        if not args.skip_final_probes:
            if not args.auto_revise:
                t_rep = run_tension_probe(
                    doc,
                    tension_router,
                    num_sequences=ws.charter.expected_sequence_count,
                    num_rollouts=args.tension_rollouts,
                )
                tension_rep_dict = t_rep.to_dict()
            if panel is not None:
                coverage_rep_dict = _evaluate_coverage_with_panel(panel, doc, ws, proj_dir, pag=pag)

        auto_revise_res: dict[str, Any] | None = None
        if args.auto_revise:
            before_snap = _summarize_verification_snapshot(
                physics_rep, breakdown_rep, voice_rep, coverage_rep_dict
            )
            eff_revise_scope = (
                ("episode" if ws.charter.is_limited_series else "scene")
                if args.revise_scope == "auto"
                else args.revise_scope
            )
            max_rounds = max(1, int(args.max_revise_rounds))
            store_run = ProjectStore(proj_dir)
            best_commit_sha = store_run.head_commit()
            best_key = _revise_quality_key(
                physics_rep, breakdown_rep, voice_rep, coverage_rep_dict, season_audit_dict
            )
            best_state = (physics_rep, breakdown_rep, voice_rep, coverage_rep_dict, season_audit_dict)
            rounds_log: list[dict[str, Any]] = []
            last_kept_res: dict[str, Any] | None = None
            stop_reason = "max_rounds_reached"
            rolled_back = False

            def _all_gates_passed() -> bool:
                cov_ok = panel is None or (
                    isinstance(coverage_rep_dict, dict) and bool(coverage_rep_dict.get("passed"))
                )
                sa_ok = season_audit_dict is None or bool(season_audit_dict.get("passed"))
                return bool(cov_ok and physics_rep.passed and breakdown_rep.producible and sa_ok)

            for round_idx in range(1, max_rounds + 1):
                if round_idx > 1 and _all_gates_passed():
                    stop_reason = "gates_passed"
                    break

                logger.info(
                    "[run] Auto-revise round %d/%d (scope=%s)...",
                    round_idx,
                    max_rounds,
                    eff_revise_scope,
                )
                if eff_revise_scope == "episode":
                    round_res = wf.run_episode_level_revise(
                        season_audit=season_audit_dict,
                        coverage_report=coverage_rep_dict,
                        physics_report=physics_rep.to_dict(),
                        voice_report=voice_rep.to_dict(),
                        max_episodes=args.max_revise_episodes,
                    )
                else:
                    round_res = wf.run_post_draft_auto_revise(
                        physics_report=physics_rep.to_dict(),
                        voice_report=voice_rep.to_dict(),
                        coverage_report=coverage_rep_dict,
                        max_scenes=args.max_revise_scenes,
                    )
                round_entry: dict[str, Any] = {**round_res, "round": round_idx}
                if not round_res.get("revised_scenes"):
                    rounds_log.append(round_entry)
                    if last_kept_res is None:
                        last_kept_res = round_res
                    stop_reason = "no_targets"
                    break

                doc, ws, dag, _ = _load_doc_and_state(proj_dir)
                ws = ws or WorldState()
                pag = paginate_document(doc)
                physics_rep = lint_screenplay_physics(
                    doc,
                    pagination=pag,
                    charter=ws.charter,
                    plot_dag=dag,
                    beat_cards=beat_cards or None,
                )
                breakdown_rep = analyze_producibility(
                    doc,
                    pagination=pag,
                    charter=ws.charter,
                    standing_sets_catalog_path=args.catalog,
                    world_state=ws,
                )
                voice_rep = run_subtext_and_tell_probe(
            doc, voice_router, use_llm=bool(voice_router), world_state=ws
        )
                if not args.skip_final_probes and panel is not None:
                    coverage_rep_dict = _evaluate_coverage_with_panel(panel, doc, ws, proj_dir, pag=pag)
                if enable_season_audit:
                    sa_rep = run_whole_season_audit(
                        doc,
                        ws,
                        audit_router or showrunner_router or plan_router,
                        project_dir=proj_dir,
                        plan_dir=proj_dir / "plan",
                        beat_cards=beat_cards or None,
                    )
                    season_audit_dict = sa_rep.to_dict()
                    exports_dir_r = proj_dir / "exports"
                    exports_dir_r.mkdir(parents=True, exist_ok=True)
                    (exports_dir_r / "season_audit_report.json").write_text(
                        json.dumps(season_audit_dict, indent=2) + "\n", encoding="utf-8"
                    )

                round_key = _revise_quality_key(
                    physics_rep, breakdown_rep, voice_rep, coverage_rep_dict, season_audit_dict
                )
                regressed = (round_key[:3] < best_key[:3]) or (
                    round_key[:3] == best_key[:3] and round_key[3] < best_key[3]
                )
                if regressed:
                    logger.warning(
                        "[run] Auto-revise round %d regressed quality key %s < %s; rolling back to %s.",
                        round_idx,
                        round_key,
                        best_key,
                        best_commit_sha[:8],
                    )
                    store_run.rollback_to_commit(
                        best_commit_sha,
                        backup_branch=f"auto-revise-r{round_idx}-regressed",
                    )
                    doc, ws, dag, _ = _load_doc_and_state(proj_dir)
                    ws = ws or WorldState()
                    pag = paginate_document(doc)
                    physics_rep, breakdown_rep, voice_rep, coverage_rep_dict, season_audit_dict = best_state
                    if season_audit_dict is not None:
                        (proj_dir / "exports" / "season_audit_report.json").write_text(
                            json.dumps(season_audit_dict, indent=2) + "\n", encoding="utf-8"
                        )
                    round_entry["rolled_back"] = True
                    round_entry["after"] = _summarize_verification_snapshot(
                        physics_rep, breakdown_rep, voice_rep, coverage_rep_dict
                    )
                    rounds_log.append(round_entry)
                    rolled_back = True
                    stop_reason = "regression_rolled_back"
                    break

                best_commit_sha = str(round_res.get("commit_sha") or store_run.head_commit())
                best_key = round_key
                best_state = (physics_rep, breakdown_rep, voice_rep, coverage_rep_dict, season_audit_dict)
                round_entry["after"] = _summarize_verification_snapshot(
                    physics_rep, breakdown_rep, voice_rep, coverage_rep_dict
                )
                rounds_log.append(round_entry)
                last_kept_res = round_res

            if stop_reason == "max_rounds_reached" and _all_gates_passed():
                stop_reason = "gates_passed"

            if not args.skip_final_probes:
                t_rep = run_tension_probe(
                    doc,
                    tension_router,
                    num_sequences=ws.charter.expected_sequence_count,
                    num_rollouts=args.tension_rollouts,
                )
                tension_rep_dict = t_rep.to_dict()

            auto_revise_res = dict(last_kept_res or {"status": "revise_complete", "scope": eff_revise_scope, "revised_scenes": []})
            auto_revise_res["before"] = before_snap
            auto_revise_res["after"] = _summarize_verification_snapshot(
                physics_rep, breakdown_rep, voice_rep, coverage_rep_dict
            )
            auto_revise_res["rounds_run"] = len(rounds_log)
            auto_revise_res["max_rounds"] = max_rounds
            auto_revise_res["stop_reason"] = stop_reason
            auto_revise_res["rolled_back"] = rolled_back
            auto_revise_res["rounds"] = rounds_log

        punchup_res: dict[str, Any] | None = None
        if eff_punchup:
            punchup_res = wf.run_episode_punchup(
                table_read_report=voice_rep.table_read,
                punchup_router=punchup_router,
            )
            if punchup_res.get("changed_scenes"):
                doc, ws, dag, _ = _load_doc_and_state(proj_dir)
                ws = ws or WorldState()
                pag = paginate_document(doc)
                physics_rep = lint_screenplay_physics(
                    doc, pagination=pag, charter=ws.charter, plot_dag=dag, beat_cards=beat_cards or None
                )
                voice_rep = run_subtext_and_tell_probe(
            doc, voice_router, use_llm=bool(voice_router), world_state=ws
        )

        shoot_silence_res: dict[str, Any] | None = None
        if eff_shoot_silence:
            shoot_silence_res = wf.run_director_silence_pass(
                director_router=showrunner_router or polish_router,
            )
            if shoot_silence_res.get("changed_scenes"):
                doc, ws, dag, _ = _load_doc_and_state(proj_dir)
                ws = ws or WorldState()
                pag = paginate_document(doc)
                physics_rep = lint_screenplay_physics(
                    doc, pagination=pag, charter=ws.charter, plot_dag=dag, beat_cards=beat_cards or None
                )
                voice_rep = run_subtext_and_tell_probe(
            doc, voice_router, use_llm=bool(voice_router), world_state=ws
        )

        exports_dir = proj_dir / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)
        proj_slug = (
            args.slug
            or str((ProjectStore(proj_dir).get_status().get("project") or {}).get("slug") or "")
            or re.sub(r"[^a-z0-9_]+", "_", proj_dir.name.lower()).strip("_")
            or proj_dir.name
        )
        fdx_path = exports_dir / f"{proj_slug}.fdx"
        fdx_xml = export_fdx(doc, pagination=pag)
        fdx_errs = validate_fdx_xml(fdx_xml)
        if fdx_errs:
            raise ValueError(f"Generated .fdx failed XML validation: {fdx_errs}")
        fdx_path.write_text(fdx_xml, encoding="utf-8")

        planned_loc_ids = _load_planned_loc_ids(proj_dir)
        enrich_summary = None
        if args.enrich_set_specs:
            enrich_summary = enrich_world_state_for_nss(
                ws,
                doc,
                draft_router,
                plan_dir=proj_dir / "plan",
                project_dir=proj_dir,
                planned_loc_ids=planned_loc_ids,
            )
        specs = export_overlord_set_specs(
            ws,
            doc=doc,
            catalog_path=args.catalog,
            planned_loc_ids=planned_loc_ids,
            upgrade_below_tier=args.upgrade_below_tier,
        )
        specs_path = exports_dir / "overlord_set_specs.json"
        specs_path.write_text(json.dumps({"sets": specs}, indent=2) + "\n", encoding="utf-8")

        ls_exports: dict[str, Any] = {}
        if ws.charter.is_limited_series:
            seqs_list = _load_sequences(proj_dir)
            seqs_by_ep = {int(s.get("episode_num") or s.get("sequence_num") or 0): s for s in seqs_list}
            grouped = _group_scenes_by_episode(doc, beat_cards, ws.charter)
            series_prop_ids, recurring_cast_ids = compute_series_recurrence(
                doc, grouped, ws, planned_loc_ids=planned_loc_ids
            )
            ep_dir = exports_dir / "episodes"
            ep_dir.mkdir(parents=True, exist_ok=True)
            ep_fdx_files: list[str] = []
            ep_nss_files: list[str] = []
            scene_by_idx = {s.scene_index: s for s in doc.scenes}
            for ep_num in sorted(grouped.keys()):
                ep_indices = grouped[ep_num]
                ep_title = str((seqs_by_ep.get(ep_num) or {}).get("title") or "")
                ep_doc = build_episode_document(doc, ep_indices, episode_num=ep_num, episode_title=ep_title)
                ep_xml = export_fdx(ep_doc, pagination=paginate_document(ep_doc))
                ep_errs = validate_fdx_xml(ep_xml)
                if ep_errs:
                    raise ValueError(f"Episode {ep_num} .fdx failed XML validation: {ep_errs}")
                ep_fdx = ep_dir / f"ep{ep_num:02d}.fdx"
                ep_fdx.write_text(ep_xml, encoding="utf-8")
                ep_fdx_files.append(str(ep_fdx))

                ep_enrichments: dict[int, dict[str, Any]] | None = None
                if getattr(args, "enrich_nss", True):
                    nss_enrich_router = fast_router or draft_router
                    ep_enrichments = {
                        si: enrich_scene_for_nss(
                            scene_by_idx[si], ws, nss_enrich_router, catalog_path=args.catalog
                        )
                        for si in ep_indices
                        if si in scene_by_idx
                    }

                ep_nss = ep_dir / f"ep{ep_num:02d}.nss.md"
                ep_nss.write_text(
                    export_episode_to_nss(
                        doc,
                        ep_indices,
                        world_state=ws,
                        catalog_path=args.catalog,
                        episode_num=ep_num,
                        episode_title=ep_title,
                        planned_loc_ids=planned_loc_ids,
                        scene_enrichments=ep_enrichments,
                        beat_cards=beat_cards or None,
                        series_prop_ids=series_prop_ids,
                        recurring_cast_ids=recurring_cast_ids,
                    ),
                    encoding="utf-8",
                )
                ep_nss_files.append(str(ep_nss))

            manifest = build_season_manifest(
                doc,
                ws,
                beat_cards=beat_cards or None,
                sequences=seqs_list or None,
                pagination=pag,
                catalog_path=args.catalog,
            )
            manifest_path = exports_dir / "season_manifest.json"
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            ls_exports = {
                "season_manifest": str(manifest_path),
                "episode_fdx": ep_fdx_files,
                "episode_nss": ep_nss_files,
            }

        report_payload = {
            "status": "complete",
            "project_dir": str(proj_dir),
            "routing": routing_info,
            "workflow": wf_res,
            "verification": {
                "physics": physics_rep.to_dict(),
                "breakdown": breakdown_rep.to_dict(),
                "voice_probe": voice_rep.to_dict(),
                "tension_probe": tension_rep_dict,
                "coverage_panel": coverage_rep_dict,
                "season_audit": season_audit_dict,
            },
            "exports": {
                "full_script": str(proj_dir / "script" / "full_script.fountain"),
                "fdx": str(fdx_path),
                "fdx_pages": physics_rep.total_pages,
                "overlord_set_specs": str(specs_path),
                "set_spec_count": len(specs),
                "enriched_set_specs": enrich_summary,
                **ls_exports,
            },
            "total_cost_usd": wf._combined_cost_usd(),
        }
        if showrunner_res is not None:
            report_payload["showrunner_polish"] = showrunner_res
        if auto_revise_res is not None:
            report_payload["auto_revise"] = auto_revise_res
        if punchup_res is not None:
            report_payload["punchup"] = punchup_res
        if shoot_silence_res is not None:
            report_payload["shoot_silence"] = shoot_silence_res
        next_steps = build_next_steps_summary(
            project_dir=proj_dir,
            physics=physics_rep.to_dict(),
            breakdown=breakdown_rep.to_dict(),
            voice_probe=voice_rep.to_dict(),
            season_audit=season_audit_dict,
            coverage_panel=coverage_rep_dict,
            set_specs=specs,
            is_limited_series=ws.charter.is_limited_series,
            routing=routing_info,
            exports=report_payload["exports"],
            project_slug=proj_slug,
            catalog_path=args.catalog,
        )
        report_payload["next_steps"] = next_steps
        report_path = exports_dir / "run_report.json"
        report_path.write_text(json.dumps(report_payload, indent=2) + "\n", encoding="utf-8")
        logger.info(
            "[run] Complete: fdx=%s (%d pages), set_specs=%s (%d sets), cost=$%.4f",
            fdx_path,
            physics_rep.total_pages,
            specs_path,
            len(specs),
            wf._combined_cost_usd(),
        )
        logger.info("\n%s", format_next_steps_log(next_steps))
        print(json.dumps(report_payload, indent=2))
        return 0

    if args.command == "audit-continuity":
        logger.info("[audit-continuity] Auditing scene %s in %s (llm=%s)", args.scene, args.project_dir, args.llm)
        proj_dir = Path(args.project_dir)
        ws = WorldState.load(proj_dir)
        kg_path = proj_dir / "state" / "story_kg.json"
        kg = StoryKG.from_dict(json.loads(kg_path.read_text(encoding="utf-8"))) if kg_path.exists() else StoryKG()
        spine_path = proj_dir / "plan" / "04_plot_spine_and_subplots.json"
        spine_data = json.loads(spine_path.read_text(encoding="utf-8")) if spine_path.exists() else None
        scene_path = proj_dir / "script" / "scenes" / f"{args.scene}.fountain"
        scene_txt = scene_path.read_text(encoding="utf-8")
        router = _build_router(use_mock=args.mock, batch_mode=args.batch) if args.llm else None
        auditor = ContinuityAuditor(router)
        report = auditor.audit_scene(args.scene, scene_txt, ws, kg, use_llm=args.llm, spine=spine_data)
        logger.info("[audit-continuity] passed=%s (%d defect(s))", report.passed, len(report.defects))
        print(json.dumps(report.to_dict(), indent=2))
        return 0 if report.passed else 1

    if args.command == "probe-tension":
        logger.info("[probe-tension] Running tension probe on %s (provider=%s, batch=%s)", args.target, args.provider, args.batch)
        doc, ws, _, _ = _load_doc_and_state(args.target)
        eff_seqs = args.sequences if args.sequences is not None else (ws.charter.expected_sequence_count if ws else 8)
        router = _build_router(use_mock=args.mock, provider_name=args.provider, batch_mode=args.batch)
        report = run_tension_probe(doc, router, num_sequences=eff_seqs, num_rollouts=args.rollouts)
        print(json.dumps(report.to_dict(), indent=2))
        return 0 if report.passed else 1

    if args.command == "probe-voice":
        logger.info("[probe-voice] Running voice/subtext probe on %s (llm=%s)", args.target, args.llm)
        doc, _, _, _ = _load_doc_and_state(args.target)
        router = _build_router(use_mock=args.mock, batch_mode=args.batch) if args.llm else None
        report = run_subtext_and_tell_probe(doc, router, min_lines=args.min_lines, use_llm=args.llm)
        logger.info("[probe-voice] passed=%s, somatic_density=%.2f/1k", report.passed, report.somatic_density_per_1k)
        print(json.dumps(report.to_dict(), indent=2))
        return 0

    if args.command == "coverage-panel":
        logger.info("[coverage-panel] Evaluating %s across judges=%s", args.target, args.judges)
        doc, ws, _, proj_dir = _load_doc_and_state(args.target)
        explicit = [f.strip() for f in args.judges.split(",") if f.strip()]
        panel, _ = build_smart_coverage_panel(
            args.drafting_family,
            explicit_judges=explicit,
            use_mock=args.mock,
            batch_mode=args.batch,
            allow_same_family_fallback=args.allow_same_family_fallback,
        )
        if ws and ws.charter.is_limited_series:
            cov_payload = build_limited_series_coverage_packet(
                doc,
                ws,
                beat_cards=_load_beat_cards(proj_dir) or None,
                sequences=_load_sequences(proj_dir) or None,
                max_chars=120000,
            )
            res = panel.evaluate_draft(
                cov_payload,
                format_context=limited_series_coverage_context(ws),
                max_excerpt_chars=120000,
            )
        else:
            res = panel.evaluate_draft(serialize_fountain(doc))
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1

    if args.command == "ingest-human-coverage":
        logger.info("[ingest-human-coverage] Triangulating %d human coverage report(s)", len(args.reports))
        reports = [HumanCoverageReport.load(p) for p in args.reports]
        tri = triangulate_human_coverage(reports)
        if args.output:
            out_p = Path(args.output)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(json.dumps(tri, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(tri, indent=2))
        return 0

    if args.command == "playbook-retrieve":
        logger.info("[playbook-retrieve] Querying %s (%s/%s/%s)", args.playbooks_dir, args.genre, args.tier, args.stage)
        curator = ACEPlaybookCurator(args.playbooks_dir)
        bullets = curator.retrieve(args.genre, args.tier, args.stage, query=args.query, top_k=args.top_k)
        logger.info("[playbook-retrieve] Retrieved %d bullet(s)", len(bullets))
        print(json.dumps({"bullets": [b.to_dict() for b in bullets]}, indent=2))
        return 0

    if args.command == "export-training-corpus":
        logger.info("[export-training-corpus] Filtering trajectories from %s -> %s (strict=%s)", args.input_json, args.output, not args.quarantine)
        raw_items = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
        items = raw_items.get("trajectories") if isinstance(raw_items, dict) else raw_items
        trajs = [SpecialistTrajectory.from_dict(x) for x in (items or [])]
        summary = export_licensed_corpus(
            trajs,
            args.output,
            manifest_out_path=args.manifest_out,
            strict=not args.quarantine,
        )
        print(json.dumps(summary, indent=2))
        return 0

    if args.command == "polish-dialogue":
        spec = args.model.strip() or args.provider
        if args.episode is not None:
            sids: list[str] | None = _resolve_episode_scene_ids(Path(args.project_dir), args.episode)
        else:
            sids = [s.strip() for s in args.scenes.split(",") if s.strip()] or None
        logger.info(
            "[polish-dialogue] Polishing %s (spec=%s, scenes=%s, dry_run=%s)",
            args.project_dir,
            spec,
            sids or "all",
            args.dry_run,
        )
        router = build_router_from_spec(
            spec,
            default_provider=args.provider,
            use_mock=args.mock,
            max_cost_usd=args.max_cost_usd,
            batch_mode=args.batch,
        )
        wf = FeatureWorkflow(args.project_dir, router, polish_router=router)
        res = wf.polish_existing_scenes(scene_ids=sids, dry_run=args.dry_run)
        logger.info(
            "[polish-dialogue] Complete (%d scene(s), words %d->%d, issues %d->%d, cost=$%.4f)",
            len(res.get("polished_scenes") or []),
            res.get("before_words", 0),
            res.get("after_words", 0),
            res.get("before_lint_issues", 0),
            res.get("after_lint_issues", 0),
            res.get("total_cost_usd", 0.0),
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "audit-season":
        proj_dir = Path(args.project_dir).resolve()
        spec = args.model.strip() or args.provider
        logger.info("[audit-season] Auditing full script at %s (spec=%s)", proj_dir, spec)
        router = build_router_from_spec(
            spec,
            default_provider=args.provider,
            use_mock=args.mock,
            max_cost_usd=args.max_cost_usd,
            batch_mode=args.batch,
        )
        doc, ws, _, _ = _load_doc_and_state(proj_dir)
        ws = ws or WorldState()
        beat_cards = _load_beat_cards(proj_dir)
        sa_rep = run_whole_season_audit(
            doc,
            ws,
            router,
            project_dir=proj_dir,
            plan_dir=proj_dir / "plan",
            beat_cards=beat_cards or None,
        )
        sa_dict = sa_rep.to_dict()
        sa_dict["total_cost_usd"] = round(float(getattr(router, "total_cost_usd", 0.0) or 0.0), 6)
        out_path = proj_dir / "exports" / "season_audit_report.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sa_dict["season_audit_report"] = str(out_path)
        out_path.write_text(json.dumps(sa_dict, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(sa_dict, indent=2))
        return 0

    if args.command == "revise":
        proj_dir = Path(args.project_dir).resolve()
        spec = args.model.strip() or args.provider
        router = build_router_from_spec(
            spec,
            default_provider=args.provider,
            use_mock=args.mock,
            max_cost_usd=args.max_cost_usd,
            batch_mode=args.batch,
        )
        panel: CrossFamilyCoveragePanel | None = None
        explicit_judges: list[str] | None = None
        if args.run_coverage or args.coverage_judges.strip():
            explicit_judges = [s.strip() for s in args.coverage_judges.split(",") if s.strip()] or None
            panel, _ = build_smart_coverage_panel(
                args.drafting_family,
                explicit_judges=explicit_judges,
                default_provider=args.provider,
                use_mock=args.mock,
                batch_mode=args.batch,
                max_cost_usd=args.max_cost_usd,
                allow_same_family_fallback=not args.strict_cross_family,
            )

        doc, ws, dag, _ = _load_doc_and_state(proj_dir)
        ws = ws or WorldState()
        beat_cards = _load_beat_cards(proj_dir)
        pag = paginate_document(doc)
        physics_before = lint_screenplay_physics(
            doc, pagination=pag, charter=ws.charter, plot_dag=dag, beat_cards=beat_cards or None
        )
        breakdown_before = analyze_producibility(
            doc, pagination=pag, charter=ws.charter, standing_sets_catalog_path=args.catalog, world_state=ws
        )
        voice_before = run_subtext_and_tell_probe(doc, use_llm=False)

        coverage_before: dict[str, Any] | None = None
        if not args.fresh_before_coverage:
            for cand_path, key_path in (
                (proj_dir / "exports" / "revise_report.json", ("coverage_after",)),
                (proj_dir / "exports" / "run_report.json", ("verification", "coverage_panel")),
            ):
                if not cand_path.exists():
                    continue
                try:
                    node: Any = json.loads(cand_path.read_text(encoding="utf-8"))
                    for kp in key_path:
                        node = node.get(kp) if isinstance(node, dict) else None
                    if isinstance(node, dict):
                        coverage_before = node
                        break
                except Exception:
                    continue
        if panel is not None and args.run_coverage and (args.fresh_before_coverage or coverage_before is None):
            coverage_before = _evaluate_coverage_with_panel(panel, doc, ws, proj_dir, pag=pag)

        before_snap = _summarize_verification_snapshot(
            physics_before, breakdown_before, voice_before, coverage_before
        )
        sids = [s.strip() for s in args.scenes.split(",") if s.strip()] or None
        ep_nums = [int(e.strip()) for e in args.episodes.split(",") if e.strip().isdigit()] or None
        if sids:
            eff_scope = "scene"
        elif ep_nums:
            eff_scope = "episode"
        elif args.scope == "auto":
            eff_scope = "episode" if ws.charter.is_limited_series else "scene"
        else:
            eff_scope = args.scope

        eff_season_audit = args.season_audit if args.season_audit is not None else (eff_scope == "episode")
        season_audit_dict: dict[str, Any] | None = None
        if eff_season_audit:
            sa_rep = run_whole_season_audit(
                doc,
                ws,
                router,
                project_dir=proj_dir,
                plan_dir=proj_dir / "plan",
                beat_cards=beat_cards or None,
            )
            season_audit_dict = sa_rep.to_dict()
            if not args.dry_run:
                sa_path = proj_dir / "exports" / "season_audit_report.json"
                sa_path.parent.mkdir(parents=True, exist_ok=True)
                sa_path.write_text(json.dumps(season_audit_dict, indent=2) + "\n", encoding="utf-8")

        wf = FeatureWorkflow(
            proj_dir,
            router,
            showrunner_router=router,
            catalog_path=args.catalog,
            coverage_panel=panel,
        )
        if eff_scope == "episode":
            rev_res = wf.run_episode_level_revise(
                season_audit=season_audit_dict,
                coverage_report=coverage_before,
                physics_report=physics_before.to_dict(),
                voice_report=voice_before.to_dict(),
                max_episodes=args.max_episodes,
                episodes=ep_nums,
                dry_run=args.dry_run,
            )
        else:
            rev_res = wf.run_post_draft_auto_revise(
                physics_report=physics_before.to_dict(),
                voice_report=voice_before.to_dict(),
                coverage_report=coverage_before,
                max_scenes=args.max_scenes,
                scene_ids=sids,
                dry_run=args.dry_run,
            )

        after_snap = dict(before_snap)
        physics_final = physics_before
        breakdown_final = breakdown_before
        voice_final = voice_before
        ws_final = ws
        coverage_after: dict[str, Any] | None = None
        exports_updated: dict[str, Any] = {}
        if not args.dry_run and rev_res.get("revised_scenes"):
            doc_after, ws_after, dag_after, _ = _load_doc_and_state(proj_dir)
            ws_after = ws_after or WorldState()
            pag_after = paginate_document(doc_after)
            physics_after = lint_screenplay_physics(
                doc_after, pagination=pag_after, charter=ws_after.charter, plot_dag=dag_after, beat_cards=beat_cards or None
            )
            breakdown_after = analyze_producibility(
                doc_after, pagination=pag_after, charter=ws_after.charter, standing_sets_catalog_path=args.catalog, world_state=ws_after
            )
            voice_after = run_subtext_and_tell_probe(doc_after, use_llm=False)
            physics_final = physics_after
            breakdown_final = breakdown_after
            voice_final = voice_after
            ws_final = ws_after
            if panel is not None and args.run_coverage:
                coverage_after = _evaluate_coverage_with_panel(panel, doc_after, ws_after, proj_dir, pag=pag_after)
            after_snap = _summarize_verification_snapshot(
                physics_after, breakdown_after, voice_after, coverage_after
            )

            if args.re_export:
                exports_dir = proj_dir / "exports"
                exports_dir.mkdir(parents=True, exist_ok=True)
                proj_slug = (
                    str((ProjectStore(proj_dir).get_status().get("project") or {}).get("slug") or "")
                    or re.sub(r"[^a-z0-9_]+", "_", proj_dir.name.lower()).strip("_")
                    or proj_dir.name
                )
                fdx_path = exports_dir / f"{proj_slug}.fdx"
                fdx_xml = export_fdx(doc_after, pagination=pag_after)
                fdx_errs = validate_fdx_xml(fdx_xml)
                if fdx_errs:
                    raise ValueError(f"Re-exported .fdx failed XML validation: {fdx_errs}")
                fdx_path.write_text(fdx_xml, encoding="utf-8")
                exports_updated["fdx"] = str(fdx_path)
                if ws_after.charter.is_limited_series:
                    planned_loc_ids_rev = _load_planned_loc_ids(proj_dir)
                    seqs_list = _load_sequences(proj_dir)
                    seqs_by_ep = {int(s.get("episode_num") or s.get("sequence_num") or 0): s for s in seqs_list}
                    grouped = _group_scenes_by_episode(doc_after, beat_cards, ws_after.charter)
                    series_prop_ids_rev, recurring_cast_ids_rev = compute_series_recurrence(
                        doc_after, grouped, ws_after, planned_loc_ids=planned_loc_ids_rev
                    )
                    scene_by_idx_rev = {s.scene_index: s for s in doc_after.scenes}
                    ep_dir = exports_dir / "episodes"
                    ep_dir.mkdir(parents=True, exist_ok=True)
                    ep_fdx_files: list[str] = []
                    ep_nss_files_rev: list[str] = []
                    for ep_num in sorted(grouped.keys()):
                        ep_indices = grouped[ep_num]
                        ep_title = str((seqs_by_ep.get(ep_num) or {}).get("title") or "")
                        ep_doc = build_episode_document(doc_after, ep_indices, episode_num=ep_num, episode_title=ep_title)
                        ep_xml = export_fdx(ep_doc, pagination=paginate_document(ep_doc))
                        ep_fdx = ep_dir / f"ep{ep_num:02d}.fdx"
                        ep_fdx.write_text(ep_xml, encoding="utf-8")
                        ep_fdx_files.append(str(ep_fdx))

                        ep_enrich_rev = (
                            {
                                si: enrich_scene_for_nss(
                                    scene_by_idx_rev[si], ws_after, router, catalog_path=args.catalog
                                )
                                for si in ep_indices
                                if si in scene_by_idx_rev
                            }
                            if getattr(args, "enrich_nss", True)
                            else None
                        )
                        ep_nss_rev = ep_dir / f"ep{ep_num:02d}.nss.md"
                        ep_nss_rev.write_text(
                            export_episode_to_nss(
                                doc_after,
                                ep_indices,
                                world_state=ws_after,
                                catalog_path=args.catalog,
                                episode_num=ep_num,
                                episode_title=ep_title,
                                planned_loc_ids=planned_loc_ids_rev,
                                scene_enrichments=ep_enrich_rev,
                                beat_cards=beat_cards or None,
                                series_prop_ids=series_prop_ids_rev,
                                recurring_cast_ids=recurring_cast_ids_rev,
                            ),
                            encoding="utf-8",
                        )
                        ep_nss_files_rev.append(str(ep_nss_rev))
                    exports_updated["episode_fdx"] = ep_fdx_files
                    exports_updated["episode_nss"] = ep_nss_files_rev

        payload: dict[str, Any] = {
            **rev_res,
            "before": before_snap,
            "after": after_snap,
            "total_cost_usd": wf._combined_cost_usd(),
        }
        if coverage_before is not None:
            payload["coverage_before"] = coverage_before
        if coverage_after is not None:
            payload["coverage_after"] = coverage_after
        if season_audit_dict is not None:
            payload["season_audit"] = season_audit_dict
        if exports_updated:
            payload["exports"] = exports_updated
        coverage_final = coverage_after if coverage_after is not None else coverage_before
        existing_specs: list[dict[str, Any]] | None = None
        specs_file = proj_dir / "exports" / "overlord_set_specs.json"
        if specs_file.exists():
            try:
                loaded_specs = json.loads(specs_file.read_text(encoding="utf-8")).get("sets")
                if isinstance(loaded_specs, list):
                    existing_specs = loaded_specs
            except Exception:
                existing_specs = None
        rev_proj_slug = (
            str((ProjectStore(proj_dir).get_status().get("project") or {}).get("slug") or "")
            or re.sub(r"[^a-z0-9_]+", "_", proj_dir.name.lower()).strip("_")
            or proj_dir.name
        )
        rev_drafting_family = (
            (args.drafting_family or "").strip()
            or (str(coverage_final.get("drafting_family") or "").strip() if isinstance(coverage_final, dict) else "")
            or None
        )
        rev_next_steps = build_next_steps_summary(
            project_dir=proj_dir,
            physics=physics_final.to_dict(),
            breakdown=breakdown_final.to_dict(),
            voice_probe=voice_final.to_dict(),
            season_audit=season_audit_dict,
            coverage_panel=coverage_final,
            set_specs=existing_specs,
            is_limited_series=ws_final.charter.is_limited_series,
            drafting_family=rev_drafting_family,
            coverage_judges=explicit_judges or None,
            revise_model=args.model or None,
            exports=exports_updated or None,
            project_slug=rev_proj_slug,
            catalog_path=args.catalog,
        )
        payload["next_steps"] = rev_next_steps
        rev_rep_path = (
            proj_dir / "exports" / "auto_revise_preview" / "revise_report.json"
            if args.dry_run
            else proj_dir / "exports" / "revise_report.json"
        )
        rev_rep_path.parent.mkdir(parents=True, exist_ok=True)
        payload["revise_report"] = str(rev_rep_path)
        rev_rep_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        logger.info(
            "[revise] Complete: revised=%d targeted=%d cost=$%.4f",
            len(rev_res.get("revised_scenes") or []),
            len(rev_res.get("targeted_scenes") or []),
            payload["total_cost_usd"],
        )
        logger.info("\n%s", format_next_steps_log(rev_next_steps))
        print(json.dumps(payload, indent=2))
        return 0

    if args.command == "pitch":
        seed_val = resolve_pitch_seed(args.seed)
        raw_plan_specs = [s.strip() for s in args.plan_models.split(",") if s.strip()] if args.plan_models.strip() else []
        if not raw_plan_specs:
            raw_plan_specs = [args.plan_model.strip() or args.provider]
        fast_spec = args.fast_model.strip() or raw_plan_specs[0]
        explicit_critic_spec = args.critic_model.strip()
        embed_spec = args.embed_model.strip() or raw_plan_specs[0]
        punchup_spec = args.punchup_model.strip()
        enable_punchup = bool(args.punchup or punchup_spec)

        router_cache: dict[str, Any] = {}

        def _get_pitch_router(spec: str) -> Any:
            if spec not in router_cache:
                router_cache[spec] = build_router_from_spec(
                    spec,
                    default_provider=args.provider,
                    use_mock=args.mock,
                    max_cost_usd=args.max_cost_usd,
                    batch_mode=args.batch,
                )
            return router_cache[spec]

        plan_routers = [_get_pitch_router(sp) for sp in raw_plan_specs]
        fast_router = _get_pitch_router(fast_spec)
        critic_router = _get_pitch_router(explicit_critic_spec) if explicit_critic_spec else None
        embed_router = _get_pitch_router(embed_spec)
        punchup_router = _get_pitch_router(punchup_spec) if punchup_spec else None

        lab = SeriesPitchLab(
            plan_routers,
            fast_router,
            critic_router=critic_router,
            punchup_router=punchup_router,
            embed_router=embed_router,
            catalog_path=args.catalog,
        )
        slate = lab.generate_slate(
            count=args.count,
            engine=args.engine,
            lens_family=args.lens_family,
            genre=args.genre,
            seed=seed_val,
            oversample=args.oversample,
            max_bespoke_sets=0 if args.catalog_only else 1,
            enable_punchup=enable_punchup,
            min_set_tier=args.min_set_tier,
            max_overlord_builds=args.max_overlord_builds,
        )
        paths = lab.write_slate_artifacts(slate, args.out_dir)
        unique_routers = {id(r): r for r in router_cache.values()}
        cost = sum(float(getattr(r, "total_cost_usd", 0.0) or 0.0) for r in unique_routers.values())
        payload = {
            **slate,
            **paths,
            "total_cost_usd": round(cost, 6),
        }
        logger.info("[pitch] Wrote %d concept(s) -> %s (cost=$%.4f)", slate["passed_count"], paths["slate_md"], cost)
        print(json.dumps(payload, indent=2))
        return 0

    if args.command == "select-concept":
        res = SeriesPitchLab.record_selection(args.slate_dir, args.concept_id, notes=args.notes)
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "punchup":
        proj_dir = Path(args.project_dir).resolve()
        spec = args.model.strip() or args.provider
        router = build_router_from_spec(
            spec,
            default_provider=args.provider,
            use_mock=args.mock,
            max_cost_usd=args.max_cost_usd,
            batch_mode=args.batch,
        )
        wf = FeatureWorkflow(proj_dir, router, polish_router=router)
        eps = [int(e.strip()) for e in args.episodes.split(",") if e.strip()] or None
        res = wf.run_episode_punchup(episodes=eps, dry_run=args.dry_run, punchup_router=router)
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "table-read":
        doc, ws, _, proj_dir = _load_doc_and_state(args.target)
        beat_cards = _load_beat_cards(proj_dir)
        ep_num = int(args.episode or 1)
        grouped = _group_scenes_by_episode(doc, beat_cards, ws.charter if ws else None)
        if ep_num in grouped:
            ep_idx_set = set(grouped[ep_num])
            ep_doc = build_episode_document(doc, grouped[ep_num], episode_num=ep_num)
            ep_cards = [
                c for c in beat_cards
                if int(getattr(c, "episode_num", None) or getattr(c, "sequence_num", 0) or 0) == ep_num
            ]
        else:
            ep_doc = doc
            ep_cards = beat_cards
        tr_rep = run_table_read_lint(
            ep_doc,
            beat_cards=ep_cards or None,
            charter=ws.charter if ws else None,
            episode_num=ep_num,
        )
        out_dir = Path(args.out_dir).resolve() if args.out_dir.strip() else (
            (proj_dir / "exports" / "table_read") if proj_dir else Path(args.target).resolve().parent / "table_read"
        )
        payload: dict[str, Any] = tr_rep.to_dict()
        if args.tts:
            include_narration = bool(args.narrate and not args.dialogue_only)
            eff_engine = str(args.engine or "higgs3").strip().lower()
            raw_tag_mode = str(args.tags or "auto").strip().lower()
            precast_voices: dict[str, str] | None = None
            precast_details: dict[str, dict[str, Any]] | None = None

            if args.from_cue_sheet.strip():
                cs_path = Path(args.from_cue_sheet).resolve()
                cs_data = json.loads(cs_path.read_text(encoding="utf-8"))
                tts_segments = list(cs_data.get("cue_sheet") or [])
                cs_engine = str(cs_data.get("engine") or "").strip().lower()
                if cs_engine == eff_engine:
                    if isinstance(cs_data.get("voice_casting"), dict):
                        precast_voices = {str(k): str(v) for k, v in cs_data["voice_casting"].items()}
                    if isinstance(cs_data.get("voice_casting_details"), dict):
                        precast_details = dict(cs_data["voice_casting_details"])
                eff_tag_mode = "none"
            else:
                tts_segments = build_table_read_script(
                    ep_doc,
                    beat_cards=ep_cards or None,
                    episode_num=ep_num,
                    include_narration=include_narration,
                    include_parentheticals=(eff_engine == "kokoro"),
                    pause_ms_override=args.pause_ms,
                )
                if raw_tag_mode == "auto":
                    if eff_engine in {"higgs3", "gemini"}:
                        eff_tag_mode = "heuristic" if args.mock else "llm"
                    else:
                        eff_tag_mode = "none"
                else:
                    eff_tag_mode = raw_tag_mode

            tag_router = None
            if eff_tag_mode == "llm":
                eff_tag_spec = args.tag_model.strip() or (
                    "ollama:qwen4:35b-a3b-q4_K_M"
                    if str(args.provider or "").strip().lower() == "ollama"
                    else "gemini:gemini-helium"
                )
                tag_router = build_router_from_spec(
                    eff_tag_spec,
                    default_provider=args.provider,
                    use_mock=args.mock,
                    max_cost_usd=args.max_cost_usd,
                    batch_mode=False,
                )

            dossiers_data: Any = None
            if proj_dir is not None:
                dossiers_path = proj_dir / "plan" / "03_character_dossiers.json"
                if dossiers_path.exists():
                    dossiers_data = json.loads(dossiers_path.read_text(encoding="utf-8"))

            sb_nss = ""
            if proj_dir is not None:
                cand_nss = proj_dir / "exports" / "episodes" / f"ep{ep_num:02d}.nss.md"
                try:
                    sb_nss = cand_nss.resolve().relative_to(Path.cwd().resolve()).as_posix()
                except ValueError:
                    sb_nss = cand_nss.as_posix()

            audio_res = synthesize_table_read_audio(
                tts_segments,
                out_dir,
                episode_num=ep_num,
                world_state=ws,
                comfy_url=args.comfy_url.strip() or None,
                engine=eff_engine,
                workflow_path=args.workflow.strip() or None,
                voices_catalog_path=args.voices_catalog,
                voice_pool=args.voice_pool,
                tag_mode=eff_tag_mode,
                tag_router=tag_router,
                seed=int(args.seed),
                use_cache=not args.no_cache,
                pause_ms=args.pause_ms,
                mock=args.mock,
                storyboard_nss_path=sb_nss,
                narrator_voice=args.narrator_voice.strip() or None,
                dossiers=dossiers_data,
                precast_voices=precast_voices,
                precast_details=precast_details,
                gemini_tts_model=str(args.tts_model or "gemini-3.8-flash-tts"),
                gemini_voices_catalog=args.gemini_voices_catalog,
                refresh_gemini_voices=bool(args.refresh_gemini_voices),
                tts_concurrency=int(args.tts_concurrency),
                max_tts_cost_usd=max(0.0, float(args.max_cost_usd)),
            )
            payload["audio"] = audio_res.to_dict()
        print(json.dumps(payload, indent=2))
        return 0

    if args.command == "shoot-silence":
        proj_dir = Path(args.project_dir).resolve()
        spec = args.model.strip() or args.provider
        router = build_router_from_spec(
            spec,
            default_provider=args.provider,
            use_mock=args.mock,
            max_cost_usd=args.max_cost_usd,
            batch_mode=args.batch,
        )
        wf = FeatureWorkflow(proj_dir, router, polish_router=router, showrunner_router=router)
        eps = [int(e.strip()) for e in args.episodes.split(",") if e.strip()] or None
        res = wf.run_director_silence_pass(
            episodes=eps,
            dry_run=args.dry_run,
            force=args.force,
            director_router=router,
        )
        print(json.dumps(res, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
