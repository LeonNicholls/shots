"""Durable Phase A -> Line-Producer Gate -> Phase B -> Sequence Probe & Coverage Runner."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from ..engine.actor_sandbox import CharacterActorSandbox
from ..engine.architect import ShowrunnerArchitect
from ..engine.schemas import BeatCard, canonicalize_beat_card_characters
from ..engine.state_updater import StateUpdaterAgent
from ..engine.writer_agent import (
    ScreenplayWriterAgent,
    _band_distance,
    _measure_scene_pages,
    _scene_length_band,
    extract_repeated_dialogue_phrases,
    normalize_fountain_slugline,
    normalize_scene_fountain,
)
from ..fountain.ast_types import ActionBlock, DialogueBlock, DialogueLine, FountainDocument, SceneNode
from ..fountain.paginator import paginate_document
from ..fountain.parser import _parse_slugline, parse_fountain
from ..learning.fast_revision import FastRevisionEngine
from ..state.kg_ops import CausalPlotDAG, StoryKG
from ..state.schemas import WorldState, format_voice_fingerprint
from ..verify.continuity_audit import ContinuityAuditor, ContinuityDefect
from ..verify.coverage_panel import CrossFamilyCoveragePanel
from ..verify.exhibit_ledger import audit_honorific_address_consistency, audit_text_exhibit_claims
from ..verify.forensic_clock import audit_text_clock_claims
from ..verify.line_producer import analyze_producibility
from ..verify.physics_linter import lint_screenplay_physics
from ..verify.table_read import run_table_read_lint
from ..verify.tension_probe import run_tension_probe
from ..verify.voice_subtext_probe import (
    lint_scene_dialogue_craft,
    run_blind_speaker_verification,
    run_subtext_and_tell_probe,
)
from .router import ModelRouter
from .store import ProjectStore

logger = logging.getLogger("feature_writer.workflow")
_SIMPLE_SCENE_NUM_RE = re.compile(r"^(?:S|SCENE)?_?0*(\d+)$", re.IGNORECASE)
_EP_SCENE_ID_RE = re.compile(r"^E0*(\d+)_C\d+$", re.IGNORECASE)
_SCENE_REF_RE = re.compile(r"\b(?:E\d{1,2}_C\d{1,2}|S\d{2,4})\b", re.IGNORECASE)


def _clip_scene_excerpt(text: str, max_chars: int, *, keep_tail: bool = False) -> str:
    clean = str(text or "").strip()
    if len(clean) <= max_chars:
        return clean
    if keep_tail:
        return "[...]\n" + clean[-max_chars:]
    return clean[:max_chars] + "\n[...]"


def _scene_id_match_keys(raw: str) -> set[str]:
    """Return canonical match keys (exact upper + zero-padding-insensitive NUM:<n>) for a scene ID."""
    clean = raw.strip()
    if not clean:
        return set()
    keys = {clean.upper()}
    m = _SIMPLE_SCENE_NUM_RE.fullmatch(clean)
    if m:
        keys.add(f"NUM:{int(m.group(1))}")
    return keys


def _beat_cards_to_synthetic_doc(
    cards: list[BeatCard],
    world_state: WorldState | None = None,
) -> FountainDocument:
    """Build a synthetic Fountain AST from BeatCards for pre-draft Line-Producer validation."""
    scenes: list[SceneNode] = []
    for idx, card in enumerate(cards, start=1):
        slug = _parse_slugline(card.slugline, notes=[])
        elements: list[Any] = []
        # Approximate target_eighths (~7 lines per eighth; ~2 lines per action/dialogue block)
        action_repeats = max(1, card.target_eighths // 4)
        summary = card.summary or f"Dramatic action shifting {card.entering_value} to {card.exiting_value}."
        for _ in range(action_repeats):
            elements.append(ActionBlock(text=summary))
        for ch in card.participating_chars:
            ext = None
            canon_ch = ch
            if world_state is not None:
                resolved = world_state.entities.resolve_alias(ch)
                if resolved in world_state.entities.characters:
                    canon_ch = resolved
                rec = world_state.entities.characters.get(canon_ch)
                if rec is not None and rec.presence == "voiceover":
                    ext = "V.O."
                elif rec is not None and rec.presence == "voice_only":
                    ext = "O.S."
            elements.append(
                DialogueBlock(
                    character=canon_ch,
                    character_raw=f"{canon_ch} ({ext})" if ext else canon_ch,
                    extension=ext,
                    lines=[DialogueLine(text="Beat dialogue placeholder.")],
                )
            )
        scenes.append(SceneNode(scene_index=idx, scene_id=card.scene_id, slugline=slug, elements=elements))
    return FountainDocument(scenes=scenes)


def limited_series_coverage_context(world_state: WorldState) -> str:
    """Return evaluation framing for serialized limited-series coverage calls."""
    if not world_state.charter.is_limited_series:
        return ""
    ep_count = int(world_state.charter.episode_count or 6)
    ch_per_ep = int(world_state.charter.chapters_per_episode or 5)
    ep_min = int(world_state.charter.episode_pages_min or 10)
    ep_max = int(world_state.charter.episode_pages_max or 12)
    base = (
        f"Contained {ep_count}-episode limited series ({ep_min}-{ep_max} min/ep, {ch_per_ep} x 2-min "
        f"epistemic-reversal chapters/ep, {world_state.charter.target_pages_min}-{world_state.charter.target_pages_max} "
        "total pages). Judge serialized episode cliffhangers, chapter reversals, and contained tension — "
        "do NOT penalize for 60-72 page length vs a 110-page studio feature. "
        "This script feeds a visual Blender + AI video production pipeline: reward lean visual storytelling, "
        "prop close-ups, behavioral C-plot texture, and silent visual/sound buttons over talky spoken explanations; "
        "flag scenes that over-explain at the end instead of cutting on a visual or prop beat."
    )
    if world_state.charter.concept_brief:
        cb = world_state.charter.concept_brief
        base += (
            f" Verify the script genuinely delivers on its promised white-space hook "
            f"({cb.get('equation_hook', '')}) and tone ({cb.get('tone_register', '')}) "
            "rather than drifting into a generic procedural."
        )
    return base


def build_limited_series_coverage_packet(
    doc: FountainDocument,
    world_state: WorldState,
    *,
    beat_cards: list[BeatCard] | None = None,
    sequences: list[dict[str, Any]] | None = None,
    pagination: Any | None = None,
    max_chars: int = 24000,
) -> str:
    """Build a compact season overview + representative Episode 1/Midpoint/Finale excerpt packet."""
    from ..fountain.paginator import paginate_document
    from ..fountain.parser import map_scenes_to_episodes, serialize_scene

    pag = pagination or paginate_document(doc)
    stats_by_scene = {s.scene_id: s for s in pag.scene_stats}
    stats_list = list(pag.scene_stats)
    card_by_sid = {getattr(c, "scene_id", ""): c for c in (beat_cards or [])}
    seq_by_ep = {
        int(s.get("episode_num") or s.get("sequence_num") or 0): s
        for s in (sequences or [])
        if isinstance(s, dict)
    }

    ch_per_ep = max(1, int(world_state.charter.chapters_per_episode or 5))
    ep_buckets: dict[int, list[tuple[int, str, SceneNode, Any | None]]] = {}
    for pos, (ep_num, ch_key, scene, card) in enumerate(
        map_scenes_to_episodes(doc, beat_cards=beat_cards, chapters_per_episode=ch_per_ep)
    ):
        ep_buckets.setdefault(ep_num, []).append((pos, ch_key, scene, card))

    ep_meta: dict[int, tuple[str, str, float, list[tuple[str, str, str, str]]]] = {}
    ep_texts: dict[int, list[str]] = {}
    for ep_num in sorted(ep_buckets.keys()):
        items = ep_buckets[ep_num]
        seq_meta = seq_by_ep.get(ep_num) or {}
        ep_title = str(seq_meta.get("title") or "").strip()
        cliff = str(seq_meta.get("cliffhanger_hook") or "").strip()
        ep_eighths = 0
        ch_tuples: list[tuple[str, str, str, str]] = []
        ep_scene_blocks: list[str] = []
        for ch_idx, (pos, ch_key, scene, card) in enumerate(items, start=1):
            st = stats_by_scene.get(scene.scene_id) or (stats_list[pos] if pos < len(stats_list) else None)
            ep_eighths += st.eighths if st else 0
            if card is None:
                card = card_by_sid.get(scene.scene_id)
                if card is None and beat_cards and pos < len(beat_cards):
                    card = beat_cards[pos]
            rev = str(getattr(card, "epistemic_reversal", "") or "").strip()
            prop = str(getattr(card, "hero_prop_focus", "") or "").strip()
            sid_label = getattr(card, "scene_id", "") or ch_key or f"E{ep_num:02d}_C{ch_idx:02d}"
            slug_txt = scene.slugline.raw if scene.slugline else ""
            ch_tuples.append((sid_label, slug_txt, rev, prop))
            ep_scene_blocks.append(serialize_scene(scene).rstrip())
        ep_pages = round(ep_eighths / 8.0, 2)
        ep_meta[ep_num] = (ep_title, cliff, ep_pages, ch_tuples)
        ep_texts[ep_num] = ep_scene_blocks

    sorted_eps = sorted(ep_texts.keys())

    def _format_header(rev_limit: int, *, include_prop: bool) -> str:
        map_lines: list[str] = ["SEASON EPISODE & CHAPTER MAP:"]
        for ep_num in sorted_eps:
            ep_title, cliff, ep_pages, ch_tuples = ep_meta[ep_num]
            ep_head = f"Episode {ep_num}" + (f": {ep_title}" if ep_title else "") + f" (~{ep_pages:.2f} pages)"
            map_lines.append(ep_head)
            for sid_label, slug_txt, rev, prop in ch_tuples:
                rev_txt = rev or "(n/a)"
                if rev_limit > 0 and len(rev_txt) > rev_limit:
                    rev_txt = rev_txt[: rev_limit - 3].rstrip() + "..."
                line = f"  - {sid_label} ({slug_txt}): reversal={rev_txt}"
                if include_prop and prop:
                    line += f" | hero_prop={prop}"
                map_lines.append(line)
            if cliff:
                cliff_txt = cliff[: rev_limit - 3].rstrip() + "..." if (rev_limit > 0 and len(cliff) > rev_limit) else cliff
                map_lines.append(f"  Cliffhanger: {cliff_txt}")
        return "\n".join(map_lines).strip()

    header_block = _format_header(220, include_prop=True)
    if max_chars > 0 and len(header_block) > int(max_chars * 0.35):
        header_block = _format_header(110, include_prop=False)

    all_ep_parts = [f"=== EPISODE {ep_num} ===\n" + "\n\n".join(ep_texts[ep_num]) for ep_num in sorted_eps]
    full_packet = header_block + "\n\nCOMPLETE SEASON SCRIPT:\n" + "\n\n".join(all_ep_parts)
    if max_chars <= 0 or len(full_packet) <= max_chars:
        return full_packet

    remaining = max(1200, max_chars - len(header_block) - 260)
    excerpt_parts: list[str] = []
    if len(sorted_eps) == 1:
        ep1 = sorted_eps[0]
        ep1_txt = "\n\n".join(ep_texts[ep1])
        excerpt_parts.append(f"=== EPISODE {ep1} EXCERPT (OPENING) ===\n{ep1_txt[:remaining]}")
    elif len(sorted_eps) == 2:
        ep1, fin_ep = sorted_eps[0], sorted_eps[-1]
        ep1_budget = int(remaining * 0.45)
        fin_budget = max(400, remaining - ep1_budget)
        ep1_txt = "\n\n".join(ep_texts[ep1])[:ep1_budget]
        fin_raw = "\n\n".join(ep_texts[fin_ep])
        omitted_prefix = "[...opening of finale omitted...]\n"
        fin_txt = (
            omitted_prefix + fin_raw[-max(100, fin_budget - len(omitted_prefix)) :]
            if len(fin_raw) > fin_budget
            else fin_raw
        )
        excerpt_parts.append(f"=== EPISODE {ep1} EXCERPT (OPENING) ===\n{ep1_txt}")
        excerpt_parts.append(f"=== EPISODE {fin_ep} EXCERPT (FINALE) ===\n{fin_txt}")
    elif len(sorted_eps) >= 3:
        ep1 = sorted_eps[0]
        mid_ep = sorted_eps[(len(sorted_eps) - 1) // 2]
        fin_ep = sorted_eps[-1]
        ep1_budget = int(remaining * 0.35)
        mid_budget = int(remaining * 0.20)
        fin_budget = max(400, remaining - ep1_budget - mid_budget)
        ep1_txt = "\n\n".join(ep_texts[ep1])[:ep1_budget]
        mid_blocks = ep_texts[mid_ep]
        mid_raw = "\n\n".join(mid_blocks[-2:]) if len(mid_blocks) >= 2 else "\n\n".join(mid_blocks)
        mid_prefix = "[...earlier midpoint lines omitted...]\n"
        mid_txt = (
            mid_prefix + mid_raw[-max(100, mid_budget - len(mid_prefix)) :]
            if len(mid_raw) > mid_budget
            else mid_raw
        )
        fin_raw = "\n\n".join(ep_texts[fin_ep])
        fin_prefix = "[...opening of finale omitted...]\n"
        fin_txt = (
            fin_prefix + fin_raw[-max(100, fin_budget - len(fin_prefix)) :]
            if len(fin_raw) > fin_budget
            else fin_raw
        )
        excerpt_parts.append(f"=== EPISODE {ep1} EXCERPT (OPENING) ===\n{ep1_txt}")
        excerpt_parts.append(f"=== EPISODE {mid_ep} EXCERPT (MIDPOINT TURN) ===\n{mid_txt}")
        excerpt_parts.append(f"=== EPISODE {fin_ep} EXCERPT (FINALE) ===\n{fin_txt}")

    packet = header_block + "\n\nREPRESENTATIVE SEASON SCRIPT EXCERPTS:\n" + "\n\n".join(excerpt_parts)
    return packet[:max_chars]


class FeatureWorkflow:
    """Crash-resilient workflow orchestrator backed by ProjectStore (SQLite + Git)."""

    def __init__(
        self,
        project_dir: str | Path,
        router: ModelRouter,
        *,
        catalog_path: str | Path | None = None,
        playbooks_dir: str | Path | None = None,
        coverage_panel: CrossFamilyCoveragePanel | None = None,
        tension_router: ModelRouter | None = None,
        plan_router: ModelRouter | None = None,
        voice_router: ModelRouter | None = None,
        fast_router: ModelRouter | None = None,
        polish_router: ModelRouter | None = None,
        sandbox_router: ModelRouter | None = None,
        antagonist_router: ModelRouter | None = None,
        showrunner_router: ModelRouter | None = None,
    ) -> None:
        self.project_dir = Path(project_dir).resolve()
        self.router = router
        self.plan_router = plan_router or router
        self.fast_router = fast_router or router
        self.sandbox_router = sandbox_router or router
        self.antagonist_router = antagonist_router
        self.catalog_path = Path(catalog_path).resolve() if catalog_path else None
        self.playbooks_dir = Path(playbooks_dir).resolve() if playbooks_dir else None
        self.coverage_panel = coverage_panel
        self.tension_router = tension_router
        self.voice_router = voice_router
        self.polish_router = polish_router or voice_router or router
        self.showrunner_router = showrunner_router or self.polish_router
        self.store = ProjectStore(self.project_dir)
        self.architect = ShowrunnerArchitect(
            self.plan_router,
            self.project_dir,
            catalog_path=self.catalog_path,
            playbooks_dir=self.playbooks_dir,
        )
        sandbox_fallback = (
            self.fast_router
            if self.fast_router is not self.sandbox_router
            else (self.plan_router if self.plan_router is not self.sandbox_router else None)
        )
        self.sandbox = CharacterActorSandbox(
            self.sandbox_router,
            fallback_router=sandbox_fallback,
            antagonist_router=self.antagonist_router,
        )
        self.writer = ScreenplayWriterAgent(router)
        self.updater = StateUpdaterAgent(self.fast_router, fallback_router=router)
        self.auditor = ContinuityAuditor(self.fast_router)
        self.reviser = FastRevisionEngine(self.polish_router, self.store, self.sandbox, self.writer)

    def _combined_cost_usd(self) -> float:
        seen: set[int] = set()
        total = 0.0
        candidates: list[ModelRouter | None] = [
            self.plan_router,
            self.sandbox_router,
            self.antagonist_router,
            self.router,
            self.fast_router,
            self.tension_router,
            self.voice_router,
            self.polish_router,
            self.showrunner_router,
        ]
        if self.coverage_panel is not None:
            candidates.extend(self.coverage_panel.judge_routers.values())
        for r in candidates:
            if r is not None and id(r) not in seen:
                seen.add(id(r))
                total += float(getattr(r, "total_cost_usd", 0.0) or 0.0)
        return round(total, 6)

    def _load_plan(self, filename: str) -> Any:
        return json.loads((self.project_dir / "plan" / filename).read_text(encoding="utf-8"))

    def _run_phase_a_foundation(
        self,
        premise: str,
        *,
        auto_approve: bool = False,
        use_fork_search: bool = True,
    ) -> dict[str, Any]:
        """Run Phase A steps 1-5 (`01_charter` through `05_eight_sequences`) with human gates."""
        status = self.store.get_status()
        if status["pending_gates"]:
            logger.info("[Phase A] Paused on existing pending human gate(s): %s", [g["gate_id"] for g in status["pending_gates"]])
            return {
                "status": "paused_for_human",
                "pending_gates": status["pending_gates"],
                "total_cost_usd": self._combined_cost_usd(),
            }

        run_id = self.store.default_run_id()
        done = self.store.completed_steps(run_id)
        logger.info("[Phase A] Starting/resuming MUSE architecture (completed=%d steps)", len(done))

        if "arch_01_charter" not in done:
            logger.info("[Phase A 1/6] Generating 01_charter...")
            charter = self.architect.generate_charter(premise)
            self.store.commit_step(run_id, "arch_01_charter", "phase_a_plan", "Generate 01_charter")
            if not auto_approve and self.store.gate_status("gate_01_charter") != "approved":
                self.store.pause_for_human(
                    run_id, "gate_01_charter", "plan/01_charter.json", "Review charter & budget tier"
                )
                logger.info(
                    "[Phase A] Paused at human gate 'gate_01_charter' — review plan/01_charter.json then run `approve --gate gate_01_charter`"
                )
                return {
                    "status": "paused_for_human",
                    "pending_gates": self.store.get_status()["pending_gates"],
                    "total_cost_usd": self._combined_cost_usd(),
                }
        else:
            logger.info("[Phase A 1/6] Skipping arch_01_charter (already committed)")
            charter = self._load_plan("01_charter.json")

        if "arch_02_world" not in done:
            logger.info("[Phase A 2/6] Generating 02_world_rules...")
            world_rules = self.architect.generate_world_rules(charter)
            self.store.commit_step(run_id, "arch_02_world", "phase_a_plan", "Generate 02_world_rules")
        else:
            logger.info("[Phase A 2/6] Skipping arch_02_world (already committed)")
            world_rules = self._load_plan("02_world_rules.json")

        if "arch_03_dossiers" not in done:
            logger.info("[Phase A 3/6] Generating 03_character_dossiers...")
            dossiers = self.architect.generate_character_dossiers(charter, world_rules)
            self.store.commit_step(run_id, "arch_03_dossiers", "phase_a_plan", "Generate 03_character_dossiers")
        else:
            logger.info("[Phase A 3/6] Skipping arch_03_dossiers (already committed)")
            dossiers = self._load_plan("03_character_dossiers.json")

        if "arch_04_spine" not in done:
            logger.info("[Phase A 4/6] Generating 04_plot_spine_and_subplots (use_fork_search=%s)...", use_fork_search)
            spine = self.architect.generate_plot_spine(
                charter, world_rules, dossiers, use_fork_search=use_fork_search
            )
            self.store.commit_step(run_id, "arch_04_spine", "phase_a_plan", "Generate 04_plot_spine")
            if not auto_approve and self.store.gate_status("gate_04_spine") != "approved":
                self.store.pause_for_human(
                    run_id,
                    "gate_04_spine",
                    "plan/04_plot_spine_and_subplots.json",
                    "Review plot spine, subplots, and midpoint fork",
                )
                logger.info(
                    "[Phase A] Paused at human gate 'gate_04_spine' — review plan/04_plot_spine_and_subplots.json then run `approve --gate gate_04_spine`"
                )
                return {
                    "status": "paused_for_human",
                    "pending_gates": self.store.get_status()["pending_gates"],
                    "total_cost_usd": self._combined_cost_usd(),
                }
        else:
            logger.info("[Phase A 4/6] Skipping arch_04_spine (already committed)")
            spine = self._load_plan("04_plot_spine_and_subplots.json")

        if "arch_05_sequences" not in done:
            logger.info("[Phase A 5/6] Generating 05_eight_sequence_architecture...")
            sequences = self.architect.generate_eight_sequences(charter, spine)
            self.store.commit_step(run_id, "arch_05_sequences", "phase_a_plan", "Generate 05_eight_sequences")
        else:
            logger.info("[Phase A 5/6] Skipping arch_05_sequences (already committed)")
            sequences = self._load_plan("05_eight_sequence_architecture.json")

        return {
            "status": "foundation_ready",
            "run_id": run_id,
            "done": done,
            "charter": charter,
            "world_rules": world_rules,
            "dossiers": dossiers,
            "spine": spine,
            "sequences": sequences,
        }

    def run_phase_a(
        self,
        premise: str,
        *,
        auto_approve: bool = False,
        use_fork_search: bool = True,
        enforce_budget_gate: bool = True,
        enforce_redteam_gate: bool = True,
    ) -> dict[str, Any]:
        """Execute or resume Phase A (6 MUSE artifacts + Red-Team gate + Line-Producer gate)."""
        found = self._run_phase_a_foundation(
            premise, auto_approve=auto_approve, use_fork_search=use_fork_search
        )
        if found["status"] != "foundation_ready":
            return found

        run_id = found["run_id"]
        done = found["done"]
        charter = found["charter"]
        world_rules = found["world_rules"]
        dossiers = found["dossiers"]
        spine = found["spine"]
        sequences = found["sequences"]

        redteam_report: dict[str, Any] | None = None
        if "arch_06_beats" not in done:
            logger.info("[Phase A 6/6] Generating 06_beat_cards...")
            cards = self.architect.generate_beat_cards(charter, world_rules, dossiers, sequences)
            self.store.commit_step(run_id, "arch_06_beats", "phase_a_plan", "Generate 06_beat_cards")
            if enforce_redteam_gate and "arch_06b_redteam" not in done:
                critic_router = (
                    next(iter(self.coverage_panel.judge_routers.values()))
                    if (self.coverage_panel is not None and self.coverage_panel.judge_routers)
                    else self.plan_router
                )
                spine, cards, redteam_report = self.architect.run_redteam_blueprint_gate(
                    charter, world_rules, dossiers, spine, sequences, cards, critic_router=critic_router
                )
                self.store.commit_step(
                    run_id,
                    "arch_06b_redteam",
                    "phase_a_plan",
                    f"Red-Team Gate (patched={len(redteam_report.get('patched_scene_ids') or [])})",
                )
            if not auto_approve and self.store.gate_status("gate_06_beats") != "approved":
                self.store.pause_for_human(
                    run_id, "gate_06_beats", "plan/06_beat_cards.json", "Approve scene beat cards before drafting"
                )
                logger.info(
                    "[Phase A] Paused at human gate 'gate_06_beats' — review plan/06_beat_cards.json then run `approve --gate gate_06_beats`"
                )
                return {
                    "status": "paused_for_human",
                    "pending_gates": self.store.get_status()["pending_gates"],
                    "redteam_report": redteam_report,
                    "total_cost_usd": self._combined_cost_usd(),
                }
        else:
            logger.info("[Phase A 6/6] Skipping arch_06_beats (already committed)")
            cards = [BeatCard.from_dict(b) for b in (self._load_plan("06_beat_cards.json").get("beat_cards") or [])]
            if enforce_redteam_gate and "arch_06b_redteam" not in done:
                critic_router = (
                    next(iter(self.coverage_panel.judge_routers.values()))
                    if (self.coverage_panel is not None and self.coverage_panel.judge_routers)
                    else self.plan_router
                )
                spine, cards, redteam_report = self.architect.run_redteam_blueprint_gate(
                    charter, world_rules, dossiers, spine, sequences, cards, critic_router=critic_router
                )
                self.store.commit_step(
                    run_id,
                    "arch_06b_redteam",
                    "phase_a_plan",
                    f"Red-Team Gate (patched={len(redteam_report.get('patched_scene_ids') or [])})",
                )
            elif (self.project_dir / "plan" / "06b_redteam_report.json").exists():
                redteam_report = self._load_plan("06b_redteam_report.json")

        logger.info("[Phase A] Running Line-Producer pre-draft budget & location gate (%d beat cards)...", len(cards))
        ws = WorldState.load(self.project_dir)
        cards = [canonicalize_beat_card_characters(c, ws.entities) for c in cards]
        synth_doc = _beat_cards_to_synthetic_doc(cards, world_state=ws)
        lp_report = analyze_producibility(
            synth_doc,
            charter=ws.charter,
            standing_sets_catalog_path=self.catalog_path,
            world_state=ws,
        )
        (self.project_dir / "plan" / "07_pre_draft_breakdown.json").write_text(
            json.dumps(lp_report.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        logger.info(
            "[Phase A] Line-Producer gate: producible=%s locations=%d shoot_days=%s",
            lp_report.producible,
            lp_report.unique_locations,
            lp_report.total_shoot_days,
        )
        if enforce_budget_gate and not lp_report.producible:
            logger.warning("[Phase A] Blocked by Line-Producer gate: %s", lp_report.recommendations)
            return {
                "status": "blocked_by_line_producer",
                "line_producer": lp_report.to_dict(),
                "recommendations": lp_report.recommendations,
                "total_cost_usd": self._combined_cost_usd(),
            }

        logger.info("[Phase A] Complete (%d beat cards, total=$%.4f)", len(cards), self._combined_cost_usd())

        out_a: dict[str, Any] = {
            "status": "phase_a_complete",
            "beat_count": len(cards),
            "line_producer_producible": lp_report.producible,
            "total_cost_usd": self._combined_cost_usd(),
        }
        if redteam_report is not None:
            out_a["redteam_report"] = redteam_report
        return out_a

    def run_phase_b(
        self,
        *,
        scene_ids: list[str] | None = None,
        max_revision_attempts: int = 2,
        use_llm_audit: bool = False,
        force: bool = False,
        run_sequence_probes: bool = False,
        tension_rollouts: int = 12,
        enforce_sequence_gates: bool = True,
        voice_min_lines: int = 3,
        dialogue_polish: bool = True,
    ) -> dict[str, Any]:
        """Draft scenes via CharacterActorSandbox -> ScreenplayWriter -> StateUpdater & sequence probes."""
        status = self.store.get_status()
        if status["pending_gates"]:
            return {
                "status": "paused_for_human",
                "pending_gates": status["pending_gates"],
                "total_cost_usd": self._combined_cost_usd(),
            }

        beats_path = self.project_dir / "plan" / "06_beat_cards.json"
        if not beats_path.exists():
            raise FileNotFoundError("Phase A incomplete: missing plan/06_beat_cards.json")

        run_id = self.store.default_run_id()
        done = self.store.completed_steps(run_id)
        all_cards = [BeatCard.from_dict(b) for b in (self._load_plan("06_beat_cards.json").get("beat_cards") or [])]
        if scene_ids:
            wanted_keys: set[str] = set()
            for sid in scene_ids:
                wanted_keys.update(_scene_id_match_keys(sid))
            cards = [c for c in all_cards if _scene_id_match_keys(c.scene_id) & wanted_keys]
        else:
            cards = list(all_cards)

        # Last scene_id belonging to each sequence within this run's target cards
        last_scene_for_seq: dict[int, str] = {}
        first_scene_for_seq: dict[int, str] = {}
        for c in cards:
            first_scene_for_seq.setdefault(c.sequence_num, c.scene_id)
            last_scene_for_seq[c.sequence_num] = c.scene_id

        ws = WorldState.load(self.project_dir)
        cards = [canonicalize_beat_card_characters(c, ws.entities) for c in cards]
        kg_path = self.project_dir / "state" / "story_kg.json"
        kg = StoryKG.from_dict(json.loads(kg_path.read_text(encoding="utf-8"))) if kg_path.exists() else StoryKG()
        dag_path = self.project_dir / "state" / "plot_dag.json"
        dag = CausalPlotDAG.from_dict(json.loads(dag_path.read_text(encoding="utf-8"))) if dag_path.exists() else CausalPlotDAG()
        spine_path = self.project_dir / "plan" / "04_plot_spine_and_subplots.json"
        spine_data = json.loads(spine_path.read_text(encoding="utf-8")) if spine_path.exists() else None

        stable_prefix = self.writer.build_frozen_bible_prefix(
            ws, self.project_dir / "plan", playbooks_dir=self.playbooks_dir
        )
        drafted: list[str] = []
        skipped: list[str] = []
        revisions_triggered: list[dict[str, Any]] = []
        sequence_reports: list[dict[str, Any]] = []
        seq_start_commits: dict[int, str] = {}
        seen_sequences: list[int] = []
        recent_scene_texts: list[str] = []
        sequence_voice_constraints: list[str] = []
        prior_tail = ""
        prior_sid = ""

        logger.info("[Phase B] Targeting %d scene(s) (%d total completed steps)", len(cards), len(done))
        for scene_idx, card in enumerate(cards, start=1):
            if card.sequence_num not in seq_start_commits:
                seq_start_commits[card.sequence_num] = self.store.head_commit()
                seen_sequences.append(card.sequence_num)

            step_key = f"scene_{card.scene_id}"
            if not force and step_key in done:
                logger.info("[Phase B %d/%d] Skipping %s (already committed)", scene_idx, len(cards), card.scene_id)
                skipped.append(card.scene_id)
                s_file = self.project_dir / "script" / "scenes" / f"{card.scene_id}.fountain"
                if s_file.exists():
                    s_txt = s_file.read_text(encoding="utf-8")
                    recent_scene_texts.append(s_txt)
                    prior_tail = "\n".join(s_txt.splitlines()[-22:])
                    prior_sid = card.scene_id
                continue

            parent_sha = self.store.head_commit()
            logger.info(
                "[Phase B %d/%d] %s (Seq %d): improvising in Character-Actor sandbox...",
                scene_idx,
                len(cards),
                card.scene_id,
                card.sequence_num,
            )
            banned_repeats = extract_repeated_dialogue_phrases(
                recent_scene_texts, min_words=4, min_count=2
            )
            draft_constraints: list[str] = list(sequence_voice_constraints)
            if banned_repeats:
                draft_constraints.append(
                    f"BANNED OVERUSED PHRASES (do NOT repeat verbatim): {'; '.join(banned_repeats)}"
                )
            transcript = self.sandbox.improvise_scene(
                card,
                ws,
                extra_constraints=sequence_voice_constraints or None,
            )
            next_card = cards[scene_idx] if scene_idx < len(cards) else None
            logger.info("[Phase B %d/%d] %s: drafting Fountain scene...", scene_idx, len(cards), card.scene_id)
            scene_fountain = self.writer.draft_scene(
                card,
                transcript,
                ws,
                stable_prefix,
                prior_scene_tail=prior_tail,
                prior_scene_id=prior_sid,
                next_beat_card=next_card,
                extra_constraints=draft_constraints or None,
                project_dir=self.project_dir,
                commit_sha=parent_sha,
            )
            if dialogue_polish:
                logger.info(
                    "[Phase B %d/%d] %s: polishing dialogue subtext (banned_repeats=%d)...",
                    scene_idx,
                    len(cards),
                    card.scene_id,
                    len(banned_repeats),
                )
                scene_fountain = self.writer.polish_scene_dialogue(
                    card.scene_id,
                    scene_fountain,
                    card,
                    ws,
                    stable_prefix,
                    banned_repeats=banned_repeats,
                    extra_constraints=sequence_voice_constraints or None,
                    polish_router=self.polish_router,
                    project_dir=self.project_dir,
                    prior_scene_tail=prior_tail,
                    prior_scene_id=prior_sid,
                    next_beat_card=next_card,
                )

            committed = False
            for attempt in range(max_revision_attempts + 1):
                logger.info(
                    "[Phase B %d/%d] %s: extracting StateDiff & continuity audit (attempt %d/%d)...",
                    scene_idx,
                    len(cards),
                    card.scene_id,
                    attempt + 1,
                    max_revision_attempts + 1,
                )
                diff = self.updater.extract_state_diff(card.scene_id, scene_fountain, card, ws)
                ok, audit, commit_sha = self.updater.commit_transactional_diff(
                    self.project_dir,
                    self.store,
                    run_id,
                    card.scene_id,
                    scene_fountain,
                    diff,
                    ws,
                    kg,
                    self.auditor,
                    use_llm_audit=use_llm_audit,
                    beat_card=card,
                    spine=spine_data,
                )
                if ok:
                    committed = True
                    logger.info(
                        "[Phase B %d/%d] %s: committed (%s, total=$%.4f)",
                        scene_idx,
                        len(cards),
                        card.scene_id,
                        (commit_sha or "")[:8],
                        self._combined_cost_usd(),
                    )
                    break

                if attempt >= max_revision_attempts:
                    break

                scope = self.reviser.select_scope(audit.defects)
                codes = [d.code for d in audit.defects]
                logger.warning(
                    "[Phase B %d/%d] %s: audit failed (%s) -> Scope %d revision",
                    scene_idx,
                    len(cards),
                    card.scene_id,
                    codes,
                    scope,
                )
                revisions_triggered.append(
                    {
                        "scene_id": card.scene_id,
                        "attempt": attempt + 1,
                        "scope": scope,
                        "codes": codes,
                    }
                )
                if scope == 1:
                    scene_fountain = normalize_scene_fountain(
                        self.reviser.revise_scope_1_line_polish(
                            card.scene_id, scene_fountain, audit.defects, stable_prefix
                        ),
                        ws,
                    )
                    (self.project_dir / "script" / "scenes" / f"{card.scene_id}.fountain").write_text(
                        scene_fountain, encoding="utf-8"
                    )
                    self.writer.assemble_full_script(self.project_dir)
                elif scope == 2:
                    _, scene_fountain = self.reviser.revise_scope_2_sandbox_reblock(
                        card, audit.defects, ws, stable_prefix, project_dir=self.project_dir
                    )
                    if dialogue_polish:
                        banned_repeats = extract_repeated_dialogue_phrases(
                            recent_scene_texts, min_words=5, min_count=3
                        )
                        scene_fountain = self.writer.polish_scene_dialogue(
                            card.scene_id,
                            scene_fountain,
                            card,
                            ws,
                            stable_prefix,
                            banned_repeats=banned_repeats,
                            extra_constraints=sequence_voice_constraints or None,
                            polish_router=self.polish_router,
                            project_dir=self.project_dir,
                            prior_scene_tail=prior_tail,
                            prior_scene_id=prior_sid,
                            next_beat_card=next_card,
                        )
                else:
                    ev_id = f"EV_{card.scene_id}"
                    if ev_id in dag.nodes:
                        bt = self.reviser.revise_scope_3_git_dag_backtrack(
                            run_id,
                            parent_sha,
                            ev_id,
                            f"Revised after Scope 3 escalation on {card.scene_id}",
                            dag,
                        )
                        return {
                            "status": "escalated_scope_3",
                            "scene_id": card.scene_id,
                            "backtrack": bt,
                            "defects": [d.to_dict() for d in audit.defects],
                            "total_cost_usd": self.router.total_cost_usd,
                        }

            if not committed:
                return {
                    "status": "revision_exhausted",
                    "scene_id": card.scene_id,
                    "revisions_triggered": revisions_triggered,
                    "total_cost_usd": self.router.total_cost_usd,
                }

            drafted.append(card.scene_id)
            recent_scene_texts.append(scene_fountain)
            prior_tail = "\n".join(scene_fountain.splitlines()[-22:])
            prior_sid = card.scene_id

            if card.scene_id == last_scene_for_seq.get(card.sequence_num):
                full_path = self.project_dir / "script" / "full_script.fountain"
                if full_path.exists():
                    drift_doc = parse_fountain(full_path.read_text(encoding="utf-8"), source_path=str(full_path))
                    drift_sv = run_blind_speaker_verification(drift_doc, min_lines=3)
                    rep_dir = self.project_dir / "verify_reports"
                    rep_dir.mkdir(parents=True, exist_ok=True)
                    (rep_dir / f"seq_{card.sequence_num:02d}_voice_drift.json").write_text(
                        json.dumps(drift_sv.to_dict(), indent=2) + "\n", encoding="utf-8"
                    )
                    next_voice_alerts: list[str] = []
                    for pair in drift_sv.confused_pairs[:3]:
                        sp_a = str(pair.get("speaker") or "")
                        sp_b = str(pair.get("confused_with") or "")
                        cid_a = ws.entities.resolve_alias(sp_a)
                        cid_b = ws.entities.resolve_alias(sp_b)
                        dos_a = ws.personas.get(cid_a) or ws.personas.get(sp_a)
                        dos_b = ws.personas.get(cid_b) or ws.personas.get(sp_b)
                        fp_a = format_voice_fingerprint(dos_a.voice_fingerprint) if dos_a else ""
                        fp_b = format_voice_fingerprint(dos_b.voice_fingerprint) if dos_b else ""
                        next_voice_alerts.append(
                            f"VOICE SEPARATION ALERT: {sp_a} and {sp_b} sounded too similar "
                            f"(confusion={pair.get('rate')}); widen contrast: "
                            f"{sp_a}=[{fp_a or (dos_a.syntactic_rhythm if dos_a else '')}] vs "
                            f"{sp_b}=[{fp_b or (dos_b.syntactic_rhythm if dos_b else '')}]."
                        )
                    sequence_voice_constraints = next_voice_alerts

            if run_sequence_probes and card.scene_id == last_scene_for_seq.get(card.sequence_num):
                logger.info(
                    "[Sequence %d] Running voice, tension (%d rollouts), and coverage probes...",
                    card.sequence_num,
                    tension_rollouts,
                )
                full_path = self.project_dir / "script" / "full_script.fountain"
                full_text = full_path.read_text(encoding="utf-8")
                full_doc = parse_fountain(full_text, source_path=str(full_path))

                voice_rep = run_subtext_and_tell_probe(
                    full_doc,
                    self.voice_router,
                    min_lines=voice_min_lines,
                    use_llm=self.voice_router is not None,
                )
                tension_rep = run_tension_probe(
                    full_doc,
                    self.tension_router or self.router,
                    num_sequences=max(1, min(len(seen_sequences), ws.charter.expected_sequence_count)),
                    num_rollouts=tension_rollouts,
                )
                cov_res = (
                    self.coverage_panel.evaluate_draft(
                        full_text,
                        scene_id=f"SEQ_{card.sequence_num:02d}",
                        format_context=limited_series_coverage_context(ws),
                    )
                    if self.coverage_panel is not None
                    else None
                )

                seq_report = {
                    "sequence_num": card.sequence_num,
                    "up_to_scene_id": card.scene_id,
                    "voice": voice_rep.to_dict(),
                    "tension": tension_rep.to_dict(),
                    "coverage": cov_res,
                }
                rep_dir = self.project_dir / "verify_reports"
                rep_dir.mkdir(parents=True, exist_ok=True)
                (rep_dir / f"seq_{card.sequence_num:02d}_report.json").write_text(
                    json.dumps(seq_report, indent=2) + "\n", encoding="utf-8"
                )
                sequence_reports.append(seq_report)
                logger.info(
                    "[Sequence %d] Probes complete: voice=%s tension=%s coverage=%s",
                    card.sequence_num,
                    voice_rep.passed,
                    tension_rep.passed,
                    cov_res["verdict"] if isinstance(cov_res, dict) and "verdict" in cov_res else (cov_res["passed"] if cov_res else "skipped"),
                )

                if enforce_sequence_gates:
                    if not tension_rep.passed:
                        first_sid = first_scene_for_seq[card.sequence_num]
                        culprit_ev = f"EV_{first_sid}"
                        bt = (
                            self.reviser.revise_scope_3_git_dag_backtrack(
                                run_id,
                                seq_start_commits[card.sequence_num],
                                culprit_ev,
                                f"Sequence {card.sequence_num} rolled back after premature tension collapse",
                                dag,
                            )
                            if culprit_ev in dag.nodes
                            else self.store.rollback_to_commit(seq_start_commits[card.sequence_num], run_id=run_id)
                        )
                        return {
                            "status": "escalated_sequence_tension",
                            "sequence_num": card.sequence_num,
                            "tension": tension_rep.to_dict(),
                            "backtrack": bt,
                            "sequence_reports": sequence_reports,
                            "total_cost_usd": self.router.total_cost_usd,
                        }
                    if cov_res is not None and not cov_res["passed"]:
                        return {
                            "status": "rejected_by_coverage_panel",
                            "sequence_num": card.sequence_num,
                            "coverage": cov_res,
                            "sequence_reports": sequence_reports,
                            "total_cost_usd": self.router.total_cost_usd,
                        }
                    if not voice_rep.passed:
                        return {
                            "status": "failed_voice_probe",
                            "sequence_num": card.sequence_num,
                            "voice": voice_rep.to_dict(),
                            "sequence_reports": sequence_reports,
                            "total_cost_usd": self.router.total_cost_usd,
                        }

        self.writer.assemble_full_script(self.project_dir)
        return {
            "status": "phase_b_complete",
            "drafted_scenes": drafted,
            "skipped_scenes": skipped,
            "revisions_triggered": revisions_triggered,
            "sequence_reports": sequence_reports,
            "total_cost_usd": self._combined_cost_usd(),
        }

    def polish_existing_scenes(
        self,
        *,
        scene_ids: list[str] | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Run Pass 2 dialogue subtext & silent-pass polish over existing committed scene files."""
        scenes_dir = self.project_dir / "script" / "scenes"
        if not scenes_dir.exists():
            raise FileNotFoundError(f"Missing scenes directory: {scenes_dir}")
        all_files = sorted(scenes_dir.glob("*.fountain"))
        if not all_files:
            raise FileNotFoundError(f"No scene .fountain files found in {scenes_dir}")

        ws = WorldState.load(self.project_dir)
        beats_path = self.project_dir / "plan" / "06_beat_cards.json"
        beat_map: dict[str, BeatCard] = {}
        if beats_path.exists():
            for raw_b in self._load_plan("06_beat_cards.json").get("beat_cards") or []:
                bc = canonicalize_beat_card_characters(BeatCard.from_dict(raw_b), ws.entities)
                beat_map[bc.scene_id] = bc

        stable_prefix = self.writer.build_frozen_bible_prefix(
            ws, self.project_dir / "plan", playbooks_dir=self.playbooks_dir
        )

        wanted = [s.strip() for s in (scene_ids or []) if s.strip()]
        if wanted:
            wanted_keys: set[str] = set()
            for sid in wanted:
                wanted_keys.update(_scene_id_match_keys(sid))
            target_files = [p for p in all_files if _scene_id_match_keys(p.stem) & wanted_keys]
            if not target_files:
                raise ValueError(
                    f"No matching scene files found for {wanted}. "
                    f"Available: {[p.stem for p in all_files]}"
                )
        else:
            target_files = list(all_files)
        target_set = {p.stem for p in target_files}

        preview_dir = self.project_dir / "exports" / "dialogue_polish_preview"
        if dry_run:
            preview_dir.mkdir(parents=True, exist_ok=True)

        all_texts = [p.read_text(encoding="utf-8") for p in all_files]
        global_banned = extract_repeated_dialogue_phrases(all_texts, min_words=5, min_count=3)
        recent_texts: list[str] = []
        polished_ids: list[str] = []
        per_scene: list[dict[str, Any]] = []
        before_words_total = 0
        after_words_total = 0
        before_issues_total = 0
        after_issues_total = 0

        for idx, (s_file, orig_txt) in enumerate(zip(all_files, all_texts), start=1):
            sid = s_file.stem
            if sid not in target_set:
                recent_texts.append(orig_txt)
                continue

            card = beat_map.get(sid)
            p_chars = list(card.participating_chars) if card is not None and card.participating_chars else None
            before_issues = lint_scene_dialogue_craft(
                parse_fountain(orig_txt), scene_id=sid, participating_chars=p_chars
            )
            before_words = len(orig_txt.split())

            recent_banned = extract_repeated_dialogue_phrases(recent_texts, min_words=5, min_count=3)
            seen_b: set[str] = set()
            banned_repeats: list[str] = []
            for phrase in [*global_banned, *recent_banned]:
                if phrase not in seen_b:
                    seen_b.add(phrase)
                    banned_repeats.append(phrase)
                if len(banned_repeats) >= 15:
                    break
            logger.info(
                "[polish-dialogue %d/%d] %s (dry_run=%s, banned_repeats=%d)...",
                idx,
                len(all_files),
                sid,
                dry_run,
                len(banned_repeats),
            )
            new_txt = self.writer.polish_scene_dialogue(
                sid,
                orig_txt,
                card,
                ws,
                stable_prefix,
                banned_repeats=banned_repeats,
                polish_router=self.polish_router,
                project_dir=None if dry_run else self.project_dir,
            )
            if dry_run:
                (preview_dir / f"{sid}.fountain").write_text(new_txt, encoding="utf-8")

            after_issues = lint_scene_dialogue_craft(
                parse_fountain(new_txt), scene_id=sid, participating_chars=p_chars
            )
            after_words = len(new_txt.split())

            recent_texts.append(new_txt)
            polished_ids.append(sid)
            before_words_total += before_words
            after_words_total += after_words
            before_issues_total += len(before_issues)
            after_issues_total += len(after_issues)
            per_scene.append(
                {
                    "scene_id": sid,
                    "before_words": before_words,
                    "after_words": after_words,
                    "before_lint_issues": len(before_issues),
                    "after_lint_issues": len(after_issues),
                }
            )

        commit_sha: str | None = None
        if not dry_run and polished_ids:
            self.writer.assemble_full_script(self.project_dir)
            commit_sha = self.store.commit_step(
                run_id=self.store.default_run_id(),
                step_id=f"dialogue_polish_{len(polished_ids)}",
                phase="dialogue_polish",
                message=f"Dialogue polish: {len(polished_ids)} scene(s)",
                payload={"scenes": polished_ids},
            )

        out: dict[str, Any] = {
            "status": "dry_run_complete" if dry_run else "polish_complete",
            "dry_run": dry_run,
            "polished_scenes": polished_ids,
            "before_words": before_words_total,
            "after_words": after_words_total,
            "before_lint_issues": before_issues_total,
            "after_lint_issues": after_issues_total,
            "per_scene": per_scene,
            "total_cost_usd": self._combined_cost_usd(),
        }
        if dry_run:
            out["preview_dir"] = str(preview_dir)
        elif commit_sha:
            out["commit_sha"] = commit_sha
        return out

    def run_pilot_first_phase(
        self,
        premise: str,
        *,
        auto_approve: bool = False,
        use_fork_search: bool = True,
        enforce_budget_gate: bool = True,
        enforce_redteam_gate: bool = True,
        max_revision_attempts: int = 2,
        run_sequence_probes: bool = False,
        tension_rollouts: int = 12,
        enforce_sequence_gates: bool = True,
        dialogue_polish: bool = True,
        enable_showrunner_pilot_polish: bool = False,
    ) -> dict[str, Any]:
        """Pilot-First Season Break: break, draft & polish Episode 1 before breaking Episodes 2..N."""
        found = self._run_phase_a_foundation(
            premise, auto_approve=auto_approve, use_fork_search=use_fork_search
        )
        if found["status"] != "foundation_ready":
            return found

        run_id = found["run_id"]
        done = found["done"]
        charter = found["charter"]
        world_rules = found["world_rules"]
        dossiers = found["dossiers"]
        spine = found["spine"]
        sequences = found["sequences"]

        if str(charter.get("format_type") or "feature").strip().lower() != "limited_series":
            return self.run_phase_a(
                premise,
                auto_approve=auto_approve,
                use_fork_search=use_fork_search,
                enforce_budget_gate=enforce_budget_gate,
                enforce_redteam_gate=enforce_redteam_gate,
            )

        ep_count = max(1, int(charter.get("episode_count") or 6))
        critic_router = (
            next(iter(self.coverage_panel.judge_routers.values()))
            if (self.coverage_panel is not None and self.coverage_panel.judge_routers)
            else self.plan_router
        )

        # Step 1: Break Episode 1 beat cards ONLY
        if "arch_06_pilot_beats" not in done:
            logger.info("[Pilot-First 1/5] Generating Episode 1 beat cards before breaking Episodes 2-%d...", ep_count)
            ep1_cards = self.architect.generate_beat_cards(
                charter,
                world_rules,
                dossiers,
                sequences,
                target_sequence_nums=[1],
            )
            self.store.commit_step(run_id, "arch_06_pilot_beats", "phase_a_pilot", "Generate Episode 1 pilot beat cards")
            if enforce_redteam_gate and "arch_06b_pilot_redteam" not in done:
                spine, ep1_cards, _ = self.architect.run_redteam_blueprint_gate(
                    charter,
                    world_rules,
                    dossiers,
                    spine,
                    {"sequences": (sequences.get("sequences") or [])[:1]},
                    ep1_cards,
                    critic_router=critic_router,
                )
                self.store.commit_step(run_id, "arch_06b_pilot_redteam", "phase_a_pilot", "Red-Team Episode 1 pilot beats")
        else:
            all_loaded = [
                BeatCard.from_dict(b) for b in (self._load_plan("06_beat_cards.json").get("beat_cards") or [])
            ]
            ep1_cards = [c for c in all_loaded if int(c.episode_num or c.sequence_num or 1) == 1]

        ep1_sids = [c.scene_id for c in ep1_cards]
        if enforce_budget_gate:
            ws_ep1 = WorldState.load(self.project_dir)
            synth_ep1 = _beat_cards_to_synthetic_doc(
                [canonicalize_beat_card_characters(c, ws_ep1.entities) for c in ep1_cards],
                world_state=ws_ep1,
            )
            lp_ep1 = analyze_producibility(
                synth_ep1,
                charter=ws_ep1.charter,
                standing_sets_catalog_path=self.catalog_path,
                world_state=ws_ep1,
            )
            if not lp_ep1.producible:
                return {
                    "status": "blocked_by_line_producer",
                    "line_producer": lp_ep1.to_dict(),
                    "recommendations": lp_ep1.recommendations,
                    "total_cost_usd": self._combined_cost_usd(),
                }

        # Step 2: Draft Episode 1 (and optionally Showrunner-polish Episode 1)
        logger.info("[Pilot-First 2/5] Drafting Pilot Episode 1 (%d chapter(s))...", len(ep1_sids))
        ep1_phase_b = self.run_phase_b(
            scene_ids=ep1_sids,
            max_revision_attempts=max_revision_attempts,
            run_sequence_probes=run_sequence_probes,
            tension_rollouts=tension_rollouts,
            enforce_sequence_gates=enforce_sequence_gates,
            dialogue_polish=dialogue_polish,
        )
        if ep1_phase_b.get("status") != "phase_b_complete":
            return ep1_phase_b

        done = self.store.completed_steps(run_id)
        if enable_showrunner_pilot_polish and "pilot_showrunner_polish" not in done:
            logger.info("[Pilot-First 2b/5] Showrunner-polishing Pilot Episode 1 before breaking Episodes 2-%d...", ep_count)
            self.run_showrunner_episode_polish(episodes=[1])
            self.store.commit_step(
                run_id,
                "pilot_showrunner_polish",
                "phase_b_pilot",
                "Showrunner polish Pilot Episode 1",
                payload={"episodes": [1]},
            )
            done = self.store.completed_steps(run_id)

        if not auto_approve and self.store.gate_status("gate_pilot_review") != "approved":
            self.store.pause_for_human(
                run_id,
                "gate_pilot_review",
                "script/full_script.fountain",
                "Review Pilot Episode 1 before breaking Episodes 2-6",
            )
            logger.info("[Pilot-First] Paused at human gate 'gate_pilot_review' — run `approve --gate gate_pilot_review`")
            return {
                "status": "paused_for_human",
                "pending_gates": self.store.get_status()["pending_gates"],
                "total_cost_usd": self._combined_cost_usd(),
            }

        # Step 3: Extract Pilot discoveries & merge new Episode 1 exhibits/proper nouns into Spine
        if "arch_06c_pilot_discovery" not in done:
            logger.info("[Pilot-First 3/5] Extracting Pilot discoveries from Episode 1...")
            ep1_scene_texts: list[tuple[str, str]] = []
            for sid in ep1_sids:
                sf = self.project_dir / "script" / "scenes" / f"{sid}.fountain"
                if sf.exists():
                    ep1_scene_texts.append((sid, sf.read_text(encoding="utf-8")))
            discoveries = self.architect.extract_pilot_discoveries(
                ep1_scene_texts, charter, dossiers, spine, sequences
            )
            spine = self._load_plan("04_plot_spine_and_subplots.json")
            self.store.commit_step(
                run_id,
                "arch_06c_pilot_discovery",
                "phase_a_season_break",
                "Extract Episode 1 pilot discoveries & update canonical exhibits",
            )
        else:
            discoveries = self._load_plan("06c_pilot_discoveries.json")
            spine = self._load_plan("04_plot_spine_and_subplots.json")

        # Step 4: Re-break Episodes 2..N sequences & generate remaining beat cards with Ep 1 locked
        if ep_count >= 2 and "arch_05b_season_rebreak" not in done:
            logger.info("[Pilot-First 4/5] Re-breaking Episodes 2-%d sequences from Pilot discoveries...", ep_count)
            sequences = self.architect.refine_sequences_from_pilot(charter, spine, sequences, discoveries)
            self.store.commit_step(
                run_id,
                "arch_05b_season_rebreak",
                "phase_a_season_break",
                f"Re-break Episodes 2-{ep_count} sequences from Pilot discoveries",
            )
        elif (self.project_dir / "plan" / "05_eight_sequence_architecture.json").exists():
            sequences = self._load_plan("05_eight_sequence_architecture.json")

        redteam_report: dict[str, Any] | None = None
        if "arch_06_beats" not in done:
            logger.info("[Pilot-First 5/5] Generating beat cards for Episodes 2-%d (Episode 1 locked)...", ep_count)
            tail_seq_nums = list(range(2, ep_count + 1))
            cards = self.architect.generate_beat_cards(
                charter,
                world_rules,
                dossiers,
                sequences,
                target_sequence_nums=tail_seq_nums,
                locked_prior_cards=ep1_cards,
                pilot_discoveries=discoveries,
            )
            self.store.commit_step(run_id, "arch_06_beats", "phase_a_plan", f"Generate Episodes 2-{ep_count} beat cards")
        else:
            cards = [BeatCard.from_dict(b) for b in (self._load_plan("06_beat_cards.json").get("beat_cards") or [])]

        if enforce_redteam_gate and "arch_06b_redteam" not in done:
            spine, cards, redteam_report = self.architect.run_redteam_blueprint_gate(
                charter,
                world_rules,
                dossiers,
                spine,
                sequences,
                cards,
                critic_router=critic_router,
                locked_scene_ids=set(ep1_sids),
            )
            self.store.commit_step(
                run_id,
                "arch_06b_redteam",
                "phase_a_plan",
                f"Red-Team Season Gate (patched={len(redteam_report.get('patched_scene_ids') or [])})",
            )
        elif (self.project_dir / "plan" / "06b_redteam_report.json").exists():
            redteam_report = self._load_plan("06b_redteam_report.json")

        ws = WorldState.load(self.project_dir)
        cards = [canonicalize_beat_card_characters(c, ws.entities) for c in cards]
        synth_doc = _beat_cards_to_synthetic_doc(cards, world_state=ws)
        lp_report = analyze_producibility(
            synth_doc,
            charter=ws.charter,
            standing_sets_catalog_path=self.catalog_path,
            world_state=ws,
        )
        (self.project_dir / "plan" / "07_pre_draft_breakdown.json").write_text(
            json.dumps(lp_report.to_dict(), indent=2) + "\n", encoding="utf-8"
        )
        if enforce_budget_gate and not lp_report.producible:
            return {
                "status": "blocked_by_line_producer",
                "line_producer": lp_report.to_dict(),
                "recommendations": lp_report.recommendations,
                "total_cost_usd": self._combined_cost_usd(),
            }

        out_pf: dict[str, Any] = {
            "status": "phase_a_complete",
            "pilot_first": True,
            "pilot_discoveries": discoveries,
            "beat_count": len(cards),
            "line_producer_producible": lp_report.producible,
            "total_cost_usd": self._combined_cost_usd(),
        }
        if redteam_report is not None:
            out_pf["redteam_report"] = redteam_report
        return out_pf

    def resume(
        self,
        *,
        premise: str = "",
        auto_approve: bool = False,
        use_fork_search: bool = True,
        enforce_budget_gate: bool = True,
        enforce_redteam_gate: bool = True,
        max_revision_attempts: int = 2,
        run_sequence_probes: bool = False,
        tension_rollouts: int = 12,
        enforce_sequence_gates: bool = True,
        dialogue_polish: bool = True,
        pilot_first: bool = False,
        enable_showrunner_pilot_polish: bool = False,
    ) -> dict[str, Any]:
        """Resume a crashed or human-paused workflow from SQLite + Git checkpoints."""
        status = self.store.get_status()
        if status["pending_gates"]:
            logger.info("[resume] Project %s paused on pending gate(s): %s", self.project_dir, [g["gate_id"] for g in status["pending_gates"]])
            return {
                "status": "paused_for_human",
                "pending_gates": status["pending_gates"],
                "total_cost_usd": self._combined_cost_usd(),
            }

        if not premise and (self.project_dir / "plan" / "01_charter.json").exists():
            premise = str(self._load_plan("01_charter.json").get("premise") or "")

        done = self.store.completed_steps()
        needs_phase_a = ("arch_06_beats" not in done) or (
            enforce_redteam_gate
            and "arch_06b_redteam" not in done
            and (self.project_dir / "plan" / "05_eight_sequence_architecture.json").exists()
        )
        logger.info(
            "[resume] Project %s: %d completed step(s); %s",
            self.project_dir,
            len(done),
            "continuing Phase A" if needs_phase_a else "continuing Phase B",
        )
        if needs_phase_a:
            is_ls = False
            if (self.project_dir / "plan" / "01_charter.json").exists():
                is_ls = str(self._load_plan("01_charter.json").get("format_type") or "").lower() == "limited_series"
            if pilot_first and is_ls:
                phase_a_res = self.run_pilot_first_phase(
                    premise=premise or "Untitled dramatic premise",
                    auto_approve=auto_approve,
                    use_fork_search=use_fork_search,
                    enforce_budget_gate=enforce_budget_gate,
                    enforce_redteam_gate=enforce_redteam_gate,
                    max_revision_attempts=max_revision_attempts,
                    run_sequence_probes=run_sequence_probes,
                    tension_rollouts=tension_rollouts,
                    enforce_sequence_gates=enforce_sequence_gates,
                    dialogue_polish=dialogue_polish,
                    enable_showrunner_pilot_polish=enable_showrunner_pilot_polish,
                )
            else:
                phase_a_res = self.run_phase_a(
                    premise=premise or "Untitled dramatic premise",
                    auto_approve=auto_approve,
                    use_fork_search=use_fork_search,
                    enforce_budget_gate=enforce_budget_gate,
                    enforce_redteam_gate=enforce_redteam_gate,
                )
            if phase_a_res["status"] != "phase_a_complete":
                return phase_a_res

        return self.run_phase_b(
            max_revision_attempts=max_revision_attempts,
            run_sequence_probes=run_sequence_probes,
            tension_rollouts=tension_rollouts,
            enforce_sequence_gates=enforce_sequence_gates,
            dialogue_polish=dialogue_polish,
        )

    def run_post_draft_auto_revise(
        self,
        *,
        physics_report: dict[str, Any] | None = None,
        voice_report: dict[str, Any] | None = None,
        coverage_report: dict[str, Any] | None = None,
        max_scenes: int = 6,
        scene_ids: list[str] | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Surgically revise only scenes flagged by coverage notes, clock checks, voice drift, or physics length."""
        scenes_dir = self.project_dir / "script" / "scenes"
        if not scenes_dir.exists():
            raise FileNotFoundError(f"Missing scenes directory: {scenes_dir}")
        all_files = sorted(scenes_dir.glob("*.fountain"))
        if not all_files:
            raise FileNotFoundError(f"No scene .fountain files found in {scenes_dir}")

        ws = WorldState.load(self.project_dir)
        kg_path = self.project_dir / "state" / "story_kg.json"
        kg = StoryKG.from_dict(json.loads(kg_path.read_text(encoding="utf-8"))) if kg_path.exists() else StoryKG()

        beats_path = self.project_dir / "plan" / "06_beat_cards.json"
        beat_map: dict[str, BeatCard] = {}
        if beats_path.exists():
            for raw_b in self._load_plan("06_beat_cards.json").get("beat_cards") or []:
                bc = canonicalize_beat_card_characters(BeatCard.from_dict(raw_b), ws.entities)
                beat_map[bc.scene_id] = bc

        spine_path = self.project_dir / "plan" / "04_plot_spine_and_subplots.json"
        spine_data = json.loads(spine_path.read_text(encoding="utf-8")) if spine_path.exists() else {}

        stable_prefix = self.writer.build_frozen_bible_prefix(
            ws, self.project_dir / "plan", playbooks_dir=self.playbooks_dir
        )

        # Build canonical lookup from scene match keys -> file stem
        key_to_sid: dict[str, str] = {}
        file_by_sid: dict[str, Path] = {}
        text_by_sid: dict[str, str] = {}
        ordered_all_sids: list[str] = []
        for p in all_files:
            sid = p.stem
            ordered_all_sids.append(sid)
            file_by_sid[sid] = p
            text_by_sid[sid] = p.read_text(encoding="utf-8")
            for k in _scene_id_match_keys(sid):
                key_to_sid.setdefault(k, sid)
        chron_idx = {sid: idx for idx, sid in enumerate(ordered_all_sids)}
        live_text_by_sid: dict[str, str] = dict(text_by_sid)

        def _resolve_sid(raw_sid: str) -> str | None:
            for k in _scene_id_match_keys(raw_sid):
                if k in key_to_sid:
                    return key_to_sid[k]
            return None

        defects_by_sid: dict[str, list[ContinuityDefect]] = {}
        priority_by_sid: dict[str, int] = {}
        partner_sids_by_sid: dict[str, list[str]] = {}
        primary_partners_by_sid: dict[str, list[str]] = {}

        def _add_defect(sid: str, defect: ContinuityDefect, prio: int) -> None:
            defects_by_sid.setdefault(sid, []).append(defect)
            priority_by_sid[sid] = max(priority_by_sid.get(sid, 0), prio)

        def _link_partner(a_sid: str, b_sid: str) -> None:
            if a_sid == b_sid:
                return
            if b_sid not in partner_sids_by_sid.get(a_sid, []):
                partner_sids_by_sid.setdefault(a_sid, []).append(b_sid)
            if a_sid not in partner_sids_by_sid.get(b_sid, []):
                partner_sids_by_sid.setdefault(b_sid, []).append(a_sid)

        # 1. Coverage memo structured scene_notes (highest priority, plus explicit/cited cross-scene partners)
        if isinstance(coverage_report, dict):
            for memo in coverage_report.get("memos") or []:
                if not isinstance(memo, dict):
                    continue
                for note in memo.get("scene_notes") or []:
                    if not isinstance(note, dict):
                        continue
                    sid = _resolve_sid(str(note.get("scene_id") or ""))
                    directive = str(note.get("directive") or "").strip()
                    cat_raw = str(note.get("category") or "general").strip().lower()
                    if sid and directive:
                        cont_cat = (
                            "timeline"
                            if cat_raw == "clock_math"
                            else ("factual" if cat_raw in {"proof_gap", "continuity"} else "style")
                        )
                        prim_prio = (
                            105 if cat_raw in {"proof_gap", "clock_math", "collateral_stakes", "continuity"} else 100
                        )
                        _add_defect(
                            sid,
                            ContinuityDefect(
                                scene_id=sid,
                                category=cont_cat,
                                code=f"COV_{cat_raw.upper()}",
                                severity="error",
                                recommended_scope=1,
                                message=directive,
                            ),
                            prim_prio,
                        )

                        raw_rel = (
                            note.get("related_scene_ids")
                            if note.get("related_scene_ids") is not None
                            else (note.get("partner_scene_ids") or note.get("related_scene_id"))
                        )
                        rel_tokens: list[str] = []
                        if isinstance(raw_rel, str):
                            rel_tokens.append(raw_rel)
                        elif isinstance(raw_rel, (list, tuple)):
                            rel_tokens.extend(str(r) for r in raw_rel)
                        rel_tokens.extend(_SCENE_REF_RE.findall(directive))

                        seen_rel = {sid}
                        for tok in rel_tokens:
                            rel_sid = _resolve_sid(tok)
                            if not rel_sid or rel_sid in seen_rel:
                                continue
                            seen_rel.add(rel_sid)
                            _link_partner(sid, rel_sid)
                            if rel_sid not in primary_partners_by_sid.get(sid, []):
                                primary_partners_by_sid.setdefault(sid, []).append(rel_sid)
                            pair_msg = (
                                f"Paired cross-scene continuity note from {sid}: {directive} "
                                f"Ensure {rel_sid} and {sid} agree on all setups, timestamps, vote tallies, props, and rules."
                            )
                            existing_msgs = {d.message for d in defects_by_sid.get(rel_sid, [])}
                            if pair_msg not in existing_msgs:
                                _add_defect(
                                    rel_sid,
                                    ContinuityDefect(
                                        scene_id=rel_sid,
                                        category=cont_cat,
                                        code=f"COV_PAIR_{cat_raw.upper()}",
                                        severity="error",
                                        recommended_scope=1,
                                        message=pair_msg,
                                    ),
                                    92,
                                )

        # 2. Scene-level forensic clock arithmetic & canonical exhibit errors
        for sid, s_txt in text_by_sid.items():
            for iss in audit_text_clock_claims(s_txt, spine_data, scene_id=sid):
                _add_defect(
                    sid,
                    ContinuityDefect(
                        scene_id=sid,
                        category="timeline",
                        code=iss.code,
                        severity="error",
                        recommended_scope=1,
                        message=iss.message,
                    ),
                    95,
                )
            for ex_iss in audit_text_exhibit_claims(s_txt, spine_data, scene_id=sid):
                _add_defect(
                    sid,
                    ContinuityDefect(
                        scene_id=sid,
                        category="factual",
                        code=ex_iss.code,
                        severity=ex_iss.severity,
                        recommended_scope=1,
                        message=ex_iss.message,
                        quoted_text=ex_iss.quoted_text,
                    ),
                    95 if ex_iss.severity == "error" else 70,
                )
        for h_iss in audit_honorific_address_consistency(
            text_by_sid, self._load_cast_records_for_audit(ws)
        ):
            if h_iss.scene_id in text_by_sid:
                _add_defect(
                    h_iss.scene_id,
                    ContinuityDefect(
                        scene_id=h_iss.scene_id,
                        category="character",
                        code=h_iss.code,
                        severity="warn",
                        recommended_scope=1,
                        message=h_iss.message,
                        quoted_text=h_iss.quoted_text,
                    ),
                    70,
                )

        # 3. Voice probe confused speaker pairs & error-level dialogue craft issues
        if isinstance(voice_report, dict):
            for iss in voice_report.get("dialogue_craft_issues") or []:
                if not isinstance(iss, dict) or str(iss.get("severity") or "") != "error":
                    continue
                sid = _resolve_sid(str(iss.get("scene_id") or ""))
                if sid:
                    _add_defect(
                        sid,
                        ContinuityDefect(
                            scene_id=sid,
                            category="style",
                            code=str(iss.get("code") or "DIAG_CRAFT"),
                            severity="error",
                            recommended_scope=1,
                            message=str(iss.get("message") or ""),
                            quoted_text=str(iss.get("quoted_text") or ""),
                        ),
                        80,
                    )

            sv = voice_report.get("speaker_verification") or {}
            confused_pairs = sv.get("confused_pairs") or []
            if confused_pairs:
                speaker_counts_by_sid: dict[str, dict[str, int]] = {}
                for sid, s_txt in text_by_sid.items():
                    sc_doc = parse_fountain(s_txt)
                    counts: dict[str, int] = {}
                    for sc in sc_doc.scenes:
                        for el in sc.elements:
                            if isinstance(el, DialogueBlock) and el.character and el.spoken_text.strip():
                                counts[el.character.upper()] = counts.get(el.character.upper(), 0) + 1
                    speaker_counts_by_sid[sid] = counts

                for pair in confused_pairs[:3]:
                    if not isinstance(pair, dict):
                        continue
                    sp_a = str(pair.get("speaker") or "").upper()
                    sp_b = str(pair.get("confused_with") or "").upper()
                    if not (sp_a and sp_b):
                        continue
                    scored_sids = []
                    for sid, cnts in speaker_counts_by_sid.items():
                        ca, cb = cnts.get(sp_a, 0), cnts.get(sp_b, 0)
                        if ca > 0 and cb > 0:
                            scored_sids.append((ca + cb, min(ca, cb), sid))
                    scored_sids.sort(reverse=True)
                    cid_a = ws.entities.resolve_alias(sp_a)
                    cid_b = ws.entities.resolve_alias(sp_b)
                    dos_a = ws.personas.get(cid_a) or ws.personas.get(sp_a)
                    dos_b = ws.personas.get(cid_b) or ws.personas.get(sp_b)
                    fp_a = format_voice_fingerprint(dos_a.voice_fingerprint) if dos_a else ""
                    fp_b = format_voice_fingerprint(dos_b.voice_fingerprint) if dos_b else ""
                    for _, _, target_sid in scored_sids[:2]:
                        _add_defect(
                            target_sid,
                            ContinuityDefect(
                                scene_id=target_sid,
                                category="style",
                                code="PROBE_VOICE_HOMOGENIZATION",
                                severity="error",
                                recommended_scope=1,
                                message=(
                                    f"Speakers {sp_a} and {sp_b} sounded indistinguishable; rewrite their lines to obey "
                                    f"distinct voice fingerprints: {sp_a}=[{fp_a or (dos_a.syntactic_rhythm if dos_a else 'distinct')}] "
                                    f"vs {sp_b}=[{fp_b or (dos_b.syntactic_rhythm if dos_b else 'distinct')}]."
                                ),
                            ),
                            75,
                        )

        # 4. Physics length drift (PHYS_CHAPTER_LENGTH / PHYS_BLOATED_SCENE)
        if isinstance(physics_report, dict):
            for iss in physics_report.get("issues") or []:
                if not isinstance(iss, dict):
                    continue
                code = str(iss.get("code") or "")
                if code not in {"PHYS_CHAPTER_LENGTH", "PHYS_BLOATED_SCENE"}:
                    continue
                sid = _resolve_sid(str(iss.get("scene_id") or ""))
                if sid:
                    _add_defect(
                        sid,
                        ContinuityDefect(
                            scene_id=sid,
                            category="style",
                            code=code,
                            severity="warn",
                            recommended_scope=1,
                            message=str(iss.get("message") or ""),
                        ),
                        60,
                    )

        # Optional explicit scene_ids filter vs pair-aware prioritized chronological target selection
        cap = max(1, int(max_scenes))
        if scene_ids:
            wanted: list[str] = []
            for raw_sid in scene_ids:
                resolved = _resolve_sid(raw_sid)
                if resolved and resolved not in wanted:
                    wanted.append(resolved)
                    if resolved not in defects_by_sid:
                        _add_defect(
                            resolved,
                            ContinuityDefect(
                                scene_id=resolved,
                                category="style",
                                code="MANUAL_POLISH",
                                severity="warn",
                                recommended_scope=1,
                                message="Sharpen subtext, speaker voice contrast, and target page pacing.",
                            ),
                            50,
                        )
            target_sids = wanted[:cap]
        else:
            ordered_candidates = sorted(
                defects_by_sid.keys(),
                key=lambda s: (-priority_by_sid.get(s, 0), -len(defects_by_sid[s]), chron_idx.get(s, 0)),
            )
            selected: list[str] = []
            for sid in ordered_candidates:
                if len(selected) >= cap:
                    break
                if sid not in selected:
                    selected.append(sid)
                if len(selected) >= cap:
                    break
                # Promote at most one explicit unscheduled partner (preferring earliest setup scene)
                partners = sorted(
                    (p for p in primary_partners_by_sid.get(sid, []) if p not in selected),
                    key=lambda p: chron_idx.get(p, 0),
                )
                if partners and len(selected) < cap:
                    selected.append(partners[0])
            target_sids = sorted(selected, key=lambda s: chron_idx.get(s, 0))

        preview_dir = self.project_dir / "exports" / "auto_revise_preview"
        if dry_run and target_sids:
            preview_dir.mkdir(parents=True, exist_ok=True)

        max_total_pages = float(ws.charter.target_pages_max or 0)
        running_total_pages = max(
            sum(_measure_scene_pages(txt) for txt in live_text_by_sid.values()),
            float((physics_report or {}).get("total_pages") or 0),
        )

        revised_scenes: list[str] = []
        revised_set: set[str] = set()
        skipped_scenes: list[dict[str, Any]] = []
        per_scene: list[dict[str, Any]] = []

        for sid in target_sids:
            orig_txt = live_text_by_sid[sid]
            card = beat_map.get(sid)
            defects = defects_by_sid[sid]
            min_p, max_p = _scene_length_band(card, ws.charter.is_limited_series)
            orig_pages = _measure_scene_pages(orig_txt)
            if max_total_pages > 0 and running_total_pages >= max_total_pages - 2.0:
                eff_max_p = min(max_p, max(min_p, round(orig_pages, 2)))
                page_pressure = (
                    f"TOTAL SCRIPT PAGE CAP: Script is currently {running_total_pages:.1f}/{max_total_pages:.0f} pages. "
                    f"Keep this scene <= {eff_max_p:.2f} pages; tighten redundant exchanges instead of expanding."
                )
            else:
                eff_max_p = max_p
                page_pressure = ""

            parsed_orig = parse_fountain(orig_txt)
            orig_slug = ""
            for sc in parsed_orig.scenes:
                if sc.slugline is not None:
                    orig_slug = normalize_fountain_slugline(sc.slugline.raw)
                    break
            if not orig_slug and card is not None:
                orig_slug = normalize_fountain_slugline(card.slugline)

            before_audit = self.auditor.audit_scene(sid, orig_txt, ws, kg, beat_card=card)
            before_err_codes = {d.code for d in before_audit.defects if d.severity == "error"}

            ctx_entries: list[tuple[str, str]] = []
            ctx_sids: list[str] = []
            seen_ctx = {sid}
            for psid in partner_sids_by_sid.get(sid, []):
                if psid in seen_ctx or psid not in live_text_by_sid or len(ctx_entries) >= 3:
                    continue
                seen_ctx.add(psid)
                ctx_sids.append(psid)
                label = (
                    f"PARTNER SCENE {psid} (UPDATED THIS PASS)"
                    if psid in revised_set
                    else f"PARTNER SCENE {psid}"
                )
                ctx_entries.append((label, _clip_scene_excerpt(live_text_by_sid[psid], 4500, keep_tail=False)))
            cur_idx = chron_idx.get(sid, -1)
            if cur_idx > 0 and len(ctx_entries) < 3:
                prev_sid = ordered_all_sids[cur_idx - 1]
                if prev_sid not in seen_ctx and prev_sid in live_text_by_sid:
                    seen_ctx.add(prev_sid)
                    ctx_sids.append(prev_sid)
                    label = (
                        f"PREVIOUS SCENE {prev_sid} (UPDATED THIS PASS)"
                        if prev_sid in revised_set
                        else f"PREVIOUS SCENE {prev_sid}"
                    )
                    ctx_entries.append((label, _clip_scene_excerpt(live_text_by_sid[prev_sid], 2500, keep_tail=True)))
            if 0 <= cur_idx + 1 < len(ordered_all_sids) and len(ctx_entries) < 3:
                next_sid = ordered_all_sids[cur_idx + 1]
                if next_sid not in seen_ctx and next_sid in live_text_by_sid:
                    seen_ctx.add(next_sid)
                    ctx_sids.append(next_sid)
                    ctx_entries.append(
                        (f"NEXT SCENE {next_sid}", _clip_scene_excerpt(live_text_by_sid[next_sid], 2500, keep_tail=False))
                    )

            logger.info(
                "[auto-revise] Revising %s (orig=%.2fp, band=%.2f-%.2f, defects=%s, ctx=%s)...",
                sid,
                orig_pages,
                min_p,
                eff_max_p,
                [d.code for d in defects],
                ctx_sids,
            )
            candidate = self.reviser.revise_scope_1_line_polish(
                sid,
                orig_txt,
                defects,
                stable_prefix,
                target_band=(min_p, eff_max_p),
                preserve_slugline=orig_slug,
                world_state=ws,
                continuity_context=ctx_entries,
                total_page_pressure=page_pressure,
            )
            parsed_pre = parse_fountain(candidate)
            has_pre_content = any(el for sc in parsed_pre.scenes for el in sc.elements)
            if not parsed_pre.scenes or not has_pre_content:
                logger.warning("[auto-revise] %s line_polish returned empty/invalid Fountain; keeping original scene", sid)
                skipped_scenes.append({"scene_id": sid, "reason": "empty_or_invalid_fountain"})
                continue

            cand_pages = _measure_scene_pages(candidate)
            if _band_distance(cand_pages, min_p, eff_max_p) > 0.0:
                adj = self.writer._adjust_scene_length(
                    scene_id=sid,
                    scene_fountain=candidate,
                    world_state=ws,
                    stable_prefix=stable_prefix,
                    min_p=min_p,
                    max_p=eff_max_p,
                    current_pages=cand_pages,
                    orig_slug=orig_slug,
                    active_router=self.polish_router,
                    purpose="dialogue_length_adjust",
                )
                adj_pages = _measure_scene_pages(adj)
                if _band_distance(adj_pages, min_p, eff_max_p) < _band_distance(cand_pages, min_p, eff_max_p):
                    candidate, cand_pages = adj, adj_pages

            parsed_cand = parse_fountain(candidate)
            has_content = any(el for sc in parsed_cand.scenes for el in sc.elements)
            if not parsed_cand.scenes or not has_content:
                skipped_scenes.append({"scene_id": sid, "reason": "empty_or_invalid_fountain"})
                continue

            if cand_pages > eff_max_p + 0.50 and cand_pages > orig_pages + 0.25:
                logger.warning(
                    "[auto-revise] %s bloated %.2fp -> %.2fp (> %.2fp ceiling + 0.50); keeping original scene",
                    sid,
                    orig_pages,
                    cand_pages,
                    eff_max_p,
                )
                skipped_scenes.append({"scene_id": sid, "reason": "length_bloat_rejected"})
                continue

            after_audit = self.auditor.audit_scene(sid, candidate, ws, kg, beat_card=card)
            new_err_codes = {d.code for d in after_audit.defects if d.severity == "error"} - before_err_codes
            if new_err_codes:
                skipped_scenes.append(
                    {"scene_id": sid, "reason": f"new_continuity_errors:{sorted(new_err_codes)}"}
                )
                continue

            only_length_defects = all(
                d.code in {"PHYS_CHAPTER_LENGTH", "PHYS_BLOATED_SCENE"} for d in defects
            )
            if only_length_defects and _band_distance(cand_pages, min_p, eff_max_p) > _band_distance(orig_pages, min_p, eff_max_p) + 0.25:
                skipped_scenes.append({"scene_id": sid, "reason": "length_regressed"})
                continue

            if dry_run:
                (preview_dir / f"{sid}.fountain").write_text(candidate, encoding="utf-8")
            else:
                file_by_sid[sid].write_text(candidate, encoding="utf-8")

            live_text_by_sid[sid] = candidate
            running_total_pages += cand_pages - orig_pages
            revised_set.add(sid)
            revised_scenes.append(sid)
            per_scene.append(
                {
                    "scene_id": sid,
                    "defects_targeted": [d.code for d in defects],
                    "context_scenes": ctx_sids,
                    "before_pages": orig_pages,
                    "after_pages": cand_pages,
                    "target_band": [min_p, eff_max_p],
                }
            )

        commit_sha: str | None = None
        if not dry_run and revised_scenes:
            self.writer.assemble_full_script(self.project_dir)
            commit_sha = self.store.commit_step(
                run_id=self.store.default_run_id(),
                step_id=f"post_draft_auto_revise_{len(revised_scenes)}",
                phase="post_draft_auto_revise",
                message=f"Post-draft auto-revise: {len(revised_scenes)} scene(s)",
                payload={"scenes": revised_scenes},
            )

        out: dict[str, Any] = {
            "status": "dry_run_complete" if dry_run else "revise_complete",
            "scope": "scene",
            "dry_run": dry_run,
            "targeted_scenes": target_sids,
            "revised_scenes": revised_scenes,
            "skipped_scenes": skipped_scenes,
            "per_scene": per_scene,
            "total_cost_usd": self._combined_cost_usd(),
        }
        if dry_run and target_sids:
            out["preview_dir"] = str(preview_dir)
        elif commit_sha:
            out["commit_sha"] = commit_sha
        return out

    def _load_cast_records_for_audit(self, ws: WorldState) -> list[dict[str, Any]]:
        """Collect cast name/sex records from live WorldState plus 03_character_dossiers.json."""
        by_name: dict[str, dict[str, Any]] = {}
        for char in ws.entities.characters.values():
            nm = str(char.name or "").strip()
            if nm:
                by_name[nm.lower()] = {"name": nm, "sex": str(char.sex or "").strip()}
        dossiers_path = self.project_dir / "plan" / "03_character_dossiers.json"
        if dossiers_path.exists():
            raw = json.loads(dossiers_path.read_text(encoding="utf-8"))
            raw_chars = raw.get("characters", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
            for item in raw_chars:
                if not isinstance(item, dict):
                    continue
                nm = str(item.get("name") or "").strip()
                sx = str(item.get("sex") or "").strip()
                if not nm:
                    continue
                key = nm.lower()
                if key not in by_name:
                    by_name[key] = {"name": nm, "sex": sx}
                elif sx and not by_name[key]["sex"]:
                    by_name[key]["sex"] = sx
        return list(by_name.values())

    @staticmethod
    def _group_scene_files_by_episode(
        all_files: list[Path],
        beat_map: dict[str, BeatCard],
        ws: WorldState,
    ) -> tuple[dict[int, list[str]], dict[str, int]]:
        is_ls = bool(ws.charter.is_limited_series)
        ch_per_ep = int(ws.charter.chapters_per_episode or 5)
        ep_to_sids: dict[int, list[str]] = {}
        sid_to_ep: dict[str, int] = {}
        for idx, p in enumerate(all_files):
            sid = p.stem
            card = beat_map.get(sid)
            ep_num: int | None = None
            if card is not None:
                raw_ep = card.episode_num or card.sequence_num
                if raw_ep and int(raw_ep) > 0:
                    ep_num = int(raw_ep)
            if ep_num is None:
                m_ep = _EP_SCENE_ID_RE.match(sid)
                if m_ep:
                    ep_num = int(m_ep.group(1))
            if ep_num is None:
                ep_num = (idx // max(1, ch_per_ep)) + 1 if is_ls else (idx // 7) + 1
            ep_to_sids.setdefault(ep_num, []).append(sid)
            sid_to_ep[sid] = ep_num
        return ep_to_sids, sid_to_ep

    def _compute_episode_page_target(
        self,
        ep_sids: list[str],
        beat_map: dict[str, BeatCard],
        ws: WorldState,
    ) -> tuple[float, float]:
        is_ls = bool(ws.charter.is_limited_series)
        ch_per_ep = int(ws.charter.chapters_per_episode or 5)
        if is_ls and len(ep_sids) == ch_per_ep:
            return (
                float(ws.charter.episode_pages_min or 10),
                float(ws.charter.episode_pages_max or 12),
            )
        min_sum = 0.0
        max_sum = 0.0
        for sid in ep_sids:
            s_min, s_max = _scene_length_band(beat_map.get(sid), is_ls)
            min_sum += s_min
            max_sum += s_max
        return (round(min_sum, 2), round(max_sum, 2))

    def run_showrunner_episode_polish(
        self,
        *,
        episodes: list[int] | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Holistically polish full episodes via a frontier showrunner pass."""
        scenes_dir = self.project_dir / "script" / "scenes"
        if not scenes_dir.exists():
            raise FileNotFoundError(f"Missing scenes directory: {scenes_dir}")
        all_files = sorted(scenes_dir.glob("*.fountain"))
        if not all_files:
            raise FileNotFoundError(f"No scene .fountain files found in {scenes_dir}")

        ws = WorldState.load(self.project_dir)
        beat_map: dict[str, BeatCard] = {}
        beats_path = self.project_dir / "plan" / "06_beat_cards.json"
        if beats_path.exists():
            for raw_b in self._load_plan("06_beat_cards.json").get("beat_cards") or []:
                bc = canonicalize_beat_card_characters(BeatCard.from_dict(raw_b), ws.entities)
                beat_map[bc.scene_id] = bc

        stable_prefix = self.writer.build_frozen_bible_prefix(
            ws, self.project_dir / "plan", playbooks_dir=self.playbooks_dir
        )
        file_by_sid = {p.stem: p for p in all_files}
        live_text_by_sid = {p.stem: p.read_text(encoding="utf-8") for p in all_files}
        ep_to_sids, _ = self._group_scene_files_by_episode(all_files, beat_map, ws)
        sorted_eps = sorted(ep_to_sids.keys())
        target_eps = (
            [e for e in sorted_eps if e in set(int(x) for x in episodes)]
            if episodes
            else sorted_eps
        )

        preview_dir = self.project_dir / "exports" / "showrunner_polish_preview"
        if dry_run and target_eps:
            preview_dir.mkdir(parents=True, exist_ok=True)

        summary_by_ep: dict[int, str] = {}
        polished_episodes: list[int] = []
        changed_scenes: list[str] = []
        fallback_scenes: list[dict[str, str]] = []
        per_episode: list[dict[str, Any]] = []

        for ep_num in target_eps:
            ep_sids = ep_to_sids[ep_num]
            ep_inputs = [(sid, live_text_by_sid[sid], beat_map.get(sid)) for sid in ep_sids]
            prior_summary = summary_by_ep.get(ep_num - 1, "")
            prior_tail = ""
            if (ep_num - 1) in ep_to_sids and ep_to_sids[ep_num - 1]:
                last_prev_sid = ep_to_sids[ep_num - 1][-1]
                prior_tail = "\n".join(live_text_by_sid[last_prev_sid].splitlines()[-22:])
            next_preview = ""
            if (ep_num + 1) in ep_to_sids and ep_to_sids[ep_num + 1]:
                first_next_sid = ep_to_sids[ep_num + 1][0]
                ncard = beat_map.get(first_next_sid)
                next_preview = (
                    f"{first_next_sid} ({ncard.slugline}): {ncard.summary}"
                    if ncard is not None
                    else first_next_sid
                )
            ep_target = self._compute_episode_page_target(ep_sids, beat_map, ws)
            logger.info(
                "[showrunner] Polishing Episode %d (%d chapter(s), target=%.1f-%.1fp)...",
                ep_num,
                len(ep_sids),
                ep_target[0],
                ep_target[1],
            )
            ep_res = self.writer.polish_episode_showrunner(
                ep_num,
                ep_inputs,
                ws,
                stable_prefix,
                showrunner_router=self.showrunner_router,
                prior_episode_summary=prior_summary,
                prior_episode_tail=prior_tail,
                next_episode_preview=next_preview,
                target_episode_pages=ep_target,
            )
            for sid, new_txt in ep_res["scenes"].items():
                live_text_by_sid[sid] = new_txt
                if sid in ep_res["changed_scenes"]:
                    if dry_run:
                        (preview_dir / f"{sid}.fountain").write_text(new_txt, encoding="utf-8")
                    else:
                        file_by_sid[sid].write_text(new_txt, encoding="utf-8")
                    changed_scenes.append(sid)
            if ep_res["episode_summary"]:
                summary_by_ep[ep_num] = ep_res["episode_summary"]
            polished_episodes.append(ep_num)
            fallback_scenes.extend(ep_res["fallback_scenes"])
            per_episode.append(
                {
                    "episode_num": ep_num,
                    "scenes": ep_sids,
                    "changed_scenes": ep_res["changed_scenes"],
                    "before_pages": ep_res["before_pages"],
                    "after_pages": ep_res["after_pages"],
                    "episode_summary": ep_res["episode_summary"],
                }
            )

        commit_sha: str | None = None
        if not dry_run and changed_scenes:
            self.writer.assemble_full_script(self.project_dir)
            commit_sha = self.store.commit_step(
                run_id=self.store.default_run_id(),
                step_id=f"showrunner_episode_polish_{len(polished_episodes)}",
                phase="showrunner_episode_polish",
                message=f"Showrunner episode polish across {len(polished_episodes)} episode(s)",
                payload={"episodes": polished_episodes, "changed_scenes": changed_scenes},
            )

        out: dict[str, Any] = {
            "status": "dry_run_complete" if dry_run else "showrunner_polish_complete",
            "dry_run": dry_run,
            "polished_episodes": polished_episodes,
            "changed_scenes": changed_scenes,
            "fallback_scenes": fallback_scenes,
            "per_episode": per_episode,
            "total_cost_usd": self._combined_cost_usd(),
        }
        if dry_run and target_eps:
            out["preview_dir"] = str(preview_dir)
        elif commit_sha:
            out["commit_sha"] = commit_sha
        return out


    def run_episode_level_revise(
        self,
        *,
        season_audit: dict[str, Any] | None = None,
        coverage_report: dict[str, Any] | None = None,
        physics_report: dict[str, Any] | None = None,
        voice_report: dict[str, Any] | None = None,
        max_episodes: int = 6,
        max_directives_per_episode: int = 6,
        episodes: list[int] | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Revise whole episodes using season-audit findings, coverage notes, clock checks, and length/voice signals."""
        scenes_dir = self.project_dir / "script" / "scenes"
        if not scenes_dir.exists():
            raise FileNotFoundError(f"Missing scenes directory: {scenes_dir}")
        all_files = sorted(scenes_dir.glob("*.fountain"))
        if not all_files:
            raise FileNotFoundError(f"No scene .fountain files found in {scenes_dir}")

        ws = WorldState.load(self.project_dir)
        beat_map: dict[str, BeatCard] = {}
        beats_path = self.project_dir / "plan" / "06_beat_cards.json"
        if beats_path.exists():
            for raw_b in self._load_plan("06_beat_cards.json").get("beat_cards") or []:
                bc = canonicalize_beat_card_characters(BeatCard.from_dict(raw_b), ws.entities)
                beat_map[bc.scene_id] = bc

        spine_path = self.project_dir / "plan" / "04_plot_spine_and_subplots.json"
        spine_data = json.loads(spine_path.read_text(encoding="utf-8")) if spine_path.exists() else {}
        stable_prefix = self.writer.build_frozen_bible_prefix(
            ws, self.project_dir / "plan", playbooks_dir=self.playbooks_dir
        )

        key_to_sid: dict[str, str] = {}
        file_by_sid: dict[str, Path] = {}
        live_text_by_sid: dict[str, str] = {}
        for p in all_files:
            sid = p.stem
            file_by_sid[sid] = p
            live_text_by_sid[sid] = p.read_text(encoding="utf-8")
            for k in _scene_id_match_keys(sid):
                key_to_sid.setdefault(k, sid)

        def _resolve_sid(raw_sid: str) -> str | None:
            for k in _scene_id_match_keys(raw_sid):
                if k in key_to_sid:
                    return key_to_sid[k]
            return None

        ep_to_sids, sid_to_ep = self._group_scene_files_by_episode(all_files, beat_map, ws)
        raw_entries_by_ep: dict[int, list[tuple[int, int, tuple[str, ...], str, str]]] = {}
        priority_by_ep: dict[int, int] = {}
        entry_counter = 0

        def _add_ep_dir(
            ep_n: int,
            msg: str,
            prio: int,
            *,
            dedup_sids: list[str] | tuple[str, ...] | None = None,
            cat: str = "",
        ) -> None:
            nonlocal entry_counter
            if ep_n not in ep_to_sids:
                return
            entry_counter += 1
            norm_sids = tuple(sorted({str(s).strip() for s in (dedup_sids or ()) if str(s).strip()}))
            raw_entries_by_ep.setdefault(ep_n, []).append((prio, entry_counter, norm_sids, cat.strip().lower(), msg))
            priority_by_ep[ep_n] = max(priority_by_ep.get(ep_n, 0), prio)

        # 1. Coverage scene_notes (+ collapsed related_scene_ids partner episodes)
        if isinstance(coverage_report, dict):
            for memo in coverage_report.get("memos") or []:
                if not isinstance(memo, dict):
                    continue
                for note in memo.get("scene_notes") or []:
                    if not isinstance(note, dict):
                        continue
                    sid = _resolve_sid(str(note.get("scene_id") or ""))
                    directive = str(note.get("directive") or "").strip()
                    cat_raw = str(note.get("category") or "general").strip().lower()
                    if not (sid and directive):
                        continue
                    ep_n = sid_to_ep.get(sid)
                    prim_prio = (
                        105 if cat_raw in {"proof_gap", "clock_math", "collateral_stakes", "continuity"} else 100
                    )
                    if ep_n is not None:
                        _add_ep_dir(
                            ep_n,
                            f"[coverage/{cat_raw}] ({sid}): {directive}",
                            prim_prio,
                            dedup_sids=[sid],
                            cat=cat_raw,
                        )

                    raw_rel = (
                        note.get("related_scene_ids")
                        if note.get("related_scene_ids") is not None
                        else (note.get("partner_scene_ids") or note.get("related_scene_id"))
                    )
                    rel_tokens: list[str] = []
                    if isinstance(raw_rel, str):
                        rel_tokens.append(raw_rel)
                    elif isinstance(raw_rel, (list, tuple)):
                        rel_tokens.extend(str(r) for r in raw_rel)
                    rel_tokens.extend(_SCENE_REF_RE.findall(directive))
                    rel_sids_by_ep: dict[int, list[str]] = {}
                    for tok in rel_tokens:
                        rel_sid = _resolve_sid(tok)
                        if not rel_sid or rel_sid == sid:
                            continue
                        rel_ep = sid_to_ep.get(rel_sid)
                        if rel_ep is not None and rel_ep != ep_n:
                            bucket_rel = rel_sids_by_ep.setdefault(rel_ep, [])
                            if rel_sid not in bucket_rel:
                                bucket_rel.append(rel_sid)
                    for rel_ep, rel_sids in sorted(rel_sids_by_ep.items()):
                        _add_ep_dir(
                            rel_ep,
                            f"[paired_setup/{cat_raw}] ({', '.join(rel_sids)}, linked from {sid}): {directive}",
                            90,
                            dedup_sids=rel_sids,
                            cat=cat_raw,
                        )

        # 2. Whole-season continuity audit findings & directives
        if isinstance(season_audit, dict):
            raw_findings = season_audit.get("findings") or []
            if raw_findings:
                for finding in raw_findings:
                    if not isinstance(finding, dict):
                        continue
                    sev = str(finding.get("severity") or "error").lower()
                    cat = str(finding.get("category") or "continuity").lower()
                    fix = str(finding.get("fix_directive") or finding.get("diagnosis") or "").strip()
                    sids = [str(s).strip() for s in (finding.get("scene_ids") or []) if str(s).strip()]
                    if not fix:
                        continue
                    prio = 108 if sev == "error" else 85
                    ep_set: set[int] = set()
                    for raw_ep in finding.get("episode_nums") or []:
                        try:
                            ep_set.add(int(raw_ep))
                        except (TypeError, ValueError):
                            pass
                    for s in sids:
                        rs = _resolve_sid(s)
                        if rs and rs in sid_to_ep:
                            ep_set.add(sid_to_ep[rs])
                    for ep_n in sorted(ep_set):
                        local_sids = [
                            s for s in sids
                            if (lambda rs: bool(rs and sid_to_ep.get(rs) == ep_n))(_resolve_sid(s))
                        ]
                        if local_sids and len(local_sids) < len(sids):
                            sid_tag = f" (this episode: {', '.join(local_sids)}; across: {', '.join(sids)})"
                        elif sids:
                            sid_tag = f" ({', '.join(sids)})"
                        else:
                            sid_tag = ""
                        _add_ep_dir(
                            ep_n,
                            f"[season_audit/{cat}]{sid_tag}: {fix}",
                            prio,
                            dedup_sids=local_sids or sids,
                            cat=cat,
                        )
            else:
                raw_ep_dirs = season_audit.get("episode_directives") or {}
                if isinstance(raw_ep_dirs, dict):
                    for ep_key, msgs in raw_ep_dirs.items():
                        try:
                            ep_n = int(ep_key)
                        except (TypeError, ValueError):
                            continue
                        for msg in msgs or []:
                            if str(msg).strip():
                                _add_ep_dir(ep_n, f"[season_audit] {str(msg).strip()}", 108)

        # 3. Deterministic forensic clock arithmetic & canonical exhibit checks
        for sid, s_txt in live_text_by_sid.items():
            for iss in audit_text_clock_claims(s_txt, spine_data, scene_id=sid):
                ep_n = sid_to_ep.get(sid)
                if ep_n is not None:
                    _add_ep_dir(ep_n, f"[{iss.code}] ({sid}): {iss.message}", 95)
            for ex_iss in audit_text_exhibit_claims(s_txt, spine_data, scene_id=sid):
                ep_n = sid_to_ep.get(sid)
                if ep_n is not None:
                    _add_ep_dir(
                        ep_n,
                        f"[{ex_iss.code}] ({sid}): {ex_iss.message}",
                        95 if ex_iss.severity == "error" else 70,
                    )
        for h_iss in audit_honorific_address_consistency(
            live_text_by_sid, self._load_cast_records_for_audit(ws)
        ):
            ep_n = sid_to_ep.get(h_iss.scene_id)
            if ep_n is not None:
                _add_ep_dir(
                    ep_n,
                    f"[{h_iss.code}] ({h_iss.scene_id}): {h_iss.message}",
                    70,
                    dedup_sids=[h_iss.scene_id],
                    cat="honorific",
                )

        # 4. Voice probe confused speaker pairs & low-priority Table-Read performability notes
        if isinstance(voice_report, dict):
            ep_counts_cache: dict[int, dict[str, int]] | None = None

            def _get_ep_speaker_counts() -> dict[int, dict[str, int]]:
                nonlocal ep_counts_cache
                if ep_counts_cache is not None:
                    return ep_counts_cache
                counts_map: dict[int, dict[str, int]] = {}
                for s_sid, s_txt in live_text_by_sid.items():
                    ep_n = sid_to_ep.get(s_sid)
                    if ep_n is None:
                        continue
                    sc_doc = parse_fountain(s_txt)
                    cnts = counts_map.setdefault(ep_n, {})
                    for sc in sc_doc.scenes:
                        for el in sc.elements:
                            if isinstance(el, DialogueBlock) and el.character and el.spoken_text.strip():
                                cnts[el.character.upper()] = cnts.get(el.character.upper(), 0) + 1
                ep_counts_cache = counts_map
                return counts_map

            sv = voice_report.get("speaker_verification") or {}
            confused_pairs = list(sv.get("confused_pairs") or [])
            if not confused_pairs and sv.get("passed") is False:
                cm = sv.get("confusion_matrix") or {}
                derived_pairs: list[tuple[int, str, str]] = []
                for sp_true, row in cm.items():
                    if not isinstance(row, dict):
                        continue
                    for sp_pred, cnt in row.items():
                        if sp_pred != sp_true and int(cnt or 0) >= 8:
                            derived_pairs.append((int(cnt), str(sp_true), str(sp_pred)))
                derived_pairs.sort(reverse=True)
                for _cnt, sp_t, sp_p in derived_pairs[:2]:
                    confused_pairs.append({"speaker": sp_t, "confused_with": sp_p})
            if confused_pairs:
                ep_counts = _get_ep_speaker_counts()
                for pair in confused_pairs[:2]:
                    if not isinstance(pair, dict):
                        continue
                    sp_a = str(pair.get("speaker") or "").upper()
                    sp_b = str(pair.get("confused_with") or "").upper()
                    if not (sp_a and sp_b):
                        continue
                    best_eps = sorted(
                        (
                            (cnts.get(sp_a, 0) + cnts.get(sp_b, 0), min(cnts.get(sp_a, 0), cnts.get(sp_b, 0)), ep_n)
                            for ep_n, cnts in ep_counts.items()
                            if cnts.get(sp_a, 0) > 0 and cnts.get(sp_b, 0) > 0
                        ),
                        reverse=True,
                    )
                    if best_eps:
                        _add_ep_dir(
                            best_eps[0][2],
                            f"[voice_contrast] Sharpen speech contrast between {sp_a} and {sp_b} using sentence length, contraction policy, and worldview subtext (zero buzzword crutches).",
                            80,
                            cat="voice_contrast",
                        )

            raw_tr_issues: list[dict[str, Any]] = []
            for bucket in (
                voice_report.get("issues") or [],
                voice_report.get("dialogue_craft_issues") or [],
                (voice_report.get("table_read") or {}).get("issues") or [],
            ):
                if isinstance(bucket, list):
                    for item in bucket:
                        if isinstance(item, dict):
                            raw_tr_issues.append(item)
            seen_tr: set[tuple[str, str, str]] = set()
            for tr_iss in raw_tr_issues:
                code = str(tr_iss.get("code") or "").strip()
                is_subtext_or_lex = code in {
                    "PROBE_EXREFLECT_ON_THE_NOSE",
                    "PROBE_EXREFLECT_OPAQUE",
                    "DIAG_LEXICON_FLANDERIZATION",
                }
                if not (code.startswith("TABLEREAD_") or is_subtext_or_lex):
                    continue
                raw_sid = str(tr_iss.get("scene_id") or "").strip()
                msg = str(tr_iss.get("message") or "").strip()
                if not msg:
                    continue
                dedup_tr = (code, raw_sid, msg)
                if dedup_tr in seen_tr:
                    continue
                seen_tr.add(dedup_tr)
                if is_subtext_or_lex:
                    if raw_sid.upper() == "SEASON" or not raw_sid:
                        sp_only = str(tr_iss.get("speaker") or "").strip().upper()
                        ep_counts = _get_ep_speaker_counts()
                        target_ep_for_lex = max(
                            ep_counts.keys(),
                            key=lambda e: ep_counts[e].get(sp_only, 0) if sp_only else sum(ep_counts[e].values()),
                            default=None,
                        )
                        if target_ep_for_lex is not None:
                            _add_ep_dir(target_ep_for_lex, f"[{code}] {msg}", 82, cat=code.lower())
                    else:
                        rs_sub = _resolve_sid(raw_sid)
                        if rs_sub and rs_sub in sid_to_ep:
                            _add_ep_dir(
                                sid_to_ep[rs_sub],
                                f"[{code}] ({rs_sub}): {msg}",
                                85,
                                dedup_sids=[rs_sub],
                                cat=code.lower(),
                            )
                    continue
                if raw_sid.upper() == "SEASON":
                    sp_pair = str(tr_iss.get("speaker") or "").strip()
                    sp_a, sp_b = "", ""
                    if "," in sp_pair:
                        parts = [p.strip().upper() for p in sp_pair.split(",", 1)]
                        if len(parts) == 2 and all(parts):
                            sp_a, sp_b = parts[0], parts[1]
                    if not (sp_a and sp_b):
                        m_clone = re.search(
                            r"Aloud cadence of ([A-Z][A-Z0-9 .'\-]+?) and ([A-Z][A-Z0-9 .'\-]+?) is nearly identical",
                            msg,
                        )
                        if m_clone:
                            sp_a, sp_b = m_clone.group(1).strip().upper(), m_clone.group(2).strip().upper()
                    if sp_a and sp_b:
                        ep_counts = _get_ep_speaker_counts()
                        best_eps = sorted(
                            (
                                (cnts.get(sp_a, 0) + cnts.get(sp_b, 0), min(cnts.get(sp_a, 0), cnts.get(sp_b, 0)), ep_n)
                                for ep_n, cnts in ep_counts.items()
                                if cnts.get(sp_a, 0) > 0 and cnts.get(sp_b, 0) > 0
                            ),
                            reverse=True,
                        )
                        if best_eps:
                            _add_ep_dir(
                                best_eps[0][2],
                                f"[{code}] {msg}",
                                80 if code == "TABLEREAD_RHYTHM_CLONE" else 40,
                                cat="table_read",
                            )
                    continue
                rs = _resolve_sid(raw_sid)
                if rs and rs in sid_to_ep:
                    if code == "TABLEREAD_BREATH_OVERLOAD":
                        tr_dir = f"[{code}] ({rs}): {msg} Split or trim to a speakable single-breath line without changing plot facts."
                    elif code == "TABLEREAD_SPOKEN_CROWDING":
                        tr_dir = f"[{code}] ({rs}): {msg} Trim spoken padding or convert exposition into silent visual action."
                    else:
                        tr_dir = f"[{code}] ({rs}): {msg}"
                    _add_ep_dir(sid_to_ep[rs], tr_dir, 40, dedup_sids=[rs], cat="table_read")

        # 5. Physics length issues
        if isinstance(physics_report, dict):
            for iss in physics_report.get("issues") or []:
                if not isinstance(iss, dict):
                    continue
                code = str(iss.get("code") or "")
                if code not in {"PHYS_CHAPTER_LENGTH", "PHYS_BLOATED_SCENE", "PHYS_EPISODE_LENGTH"}:
                    continue
                rs = _resolve_sid(str(iss.get("scene_id") or ""))
                if rs and rs in sid_to_ep:
                    _add_ep_dir(sid_to_ep[rs], f"[{code}] ({rs}): {iss.get('message', '')}", 60)

        def _directive_body_words(text: str) -> set[str]:
            body = re.sub(r"^(?:\[[^\]]+\]\s*)+(?:\([^)]*\)\s*:?\s*)?", "", text).strip()
            return {w for w in re.findall(r"[a-z0-9]{4,}", body.lower())}

        dir_cap = max(1, int(max_directives_per_episode))
        directives_by_ep: dict[int, list[str]] = {}
        for ep_n, entries in raw_entries_by_ep.items():
            ordered = sorted(entries, key=lambda item: (-item[0], item[1]))
            accepted: list[str] = []
            seen_scene_cat: set[tuple[str, str]] = set()
            seen_word_sets: list[set[str]] = []
            for _prio, _ord, dedup_sids, cat_key, msg in ordered:
                if msg in accepted:
                    continue
                if dedup_sids and cat_key and all((s, cat_key) in seen_scene_cat for s in dedup_sids):
                    continue
                wset = _directive_body_words(msg)
                if wset and any(
                    len(wset & prev) / len(wset | prev) >= 0.55 for prev in seen_word_sets
                ):
                    continue
                accepted.append(msg)
                if dedup_sids and cat_key:
                    for s in dedup_sids:
                        seen_scene_cat.add((s, cat_key))
                if wset:
                    seen_word_sets.append(wset)
                if len(accepted) >= dir_cap:
                    break
            if accepted:
                directives_by_ep[ep_n] = accepted

        ep_cap = max(1, int(max_episodes))
        if episodes:
            wanted_eps = [int(e) for e in episodes if int(e) in ep_to_sids]
            for ep_n in wanted_eps:
                if ep_n not in directives_by_ep:
                    _add_ep_dir(ep_n, "Polish subtext, eliminate any intra-episode repetition, and enforce prop/voice continuity.", 50)
            target_eps = sorted(set(wanted_eps))[: max(ep_cap, len(wanted_eps))]
        else:
            ordered_eps = sorted(
                directives_by_ep.keys(),
                key=lambda e: (-priority_by_ep.get(e, 0), -len(directives_by_ep[e]), e),
            )
            target_eps = sorted(ordered_eps[:ep_cap])

        preview_dir = self.project_dir / "exports" / "auto_revise_preview"
        if dry_run and target_eps:
            preview_dir.mkdir(parents=True, exist_ok=True)

        max_total_pages = float(ws.charter.target_pages_max or 0)
        running_total_pages = max(
            sum(_measure_scene_pages(txt) for txt in live_text_by_sid.values()),
            float((physics_report or {}).get("total_pages") or 0),
        )

        revised_episodes: list[int] = []
        revised_scenes: list[str] = []
        skipped_scenes: list[dict[str, Any]] = []
        per_episode: list[dict[str, Any]] = []
        summary_by_ep: dict[int, str] = {}
        targeted_scenes = [sid for ep_n in target_eps for sid in ep_to_sids[ep_n]]

        for ep_n in target_eps:
            ep_sids = ep_to_sids[ep_n]
            ep_inputs = [(sid, live_text_by_sid[sid], beat_map.get(sid)) for sid in ep_sids]
            orig_ep_pages = round(sum(_measure_scene_pages(t) for _, t, _ in ep_inputs), 3)
            ep_min_p, ep_max_p = self._compute_episode_page_target(ep_sids, beat_map, ws)
            if max_total_pages > 0 and running_total_pages >= max_total_pages - 2.0:
                eff_ep_max = min(ep_max_p, max(ep_min_p, round(orig_ep_pages, 2)))
                page_pressure = (
                    f"TOTAL SCRIPT PAGE CAP: Full script is {running_total_pages:.1f}/{max_total_pages:.0f} pages. "
                    f"Keep Episode {ep_n} <= {eff_ep_max:.2f} pages; tighten redundant beats rather than expanding."
                )
            else:
                eff_ep_max = ep_max_p
                page_pressure = ""

            prior_summary = summary_by_ep.get(ep_n - 1, "")
            prior_tail = ""
            if (ep_n - 1) in ep_to_sids and ep_to_sids[ep_n - 1]:
                prev_sid = ep_to_sids[ep_n - 1][-1]
                prior_tail = "\n".join(live_text_by_sid[prev_sid].splitlines()[-22:])
            next_preview = ""
            if (ep_n + 1) in ep_to_sids and ep_to_sids[ep_n + 1]:
                nxt_sid = ep_to_sids[ep_n + 1][0]
                ncard = beat_map.get(nxt_sid)
                next_preview = (
                    f"{nxt_sid} ({ncard.slugline}): {ncard.summary}"
                    if ncard is not None
                    else nxt_sid
                )

            ep_dirs = directives_by_ep.get(ep_n, [])
            logger.info(
                "[episode-revise] Revising Episode %d (orig=%.2fp, band=%.2f-%.2f, directives=%d)...",
                ep_n,
                orig_ep_pages,
                ep_min_p,
                eff_ep_max,
                len(ep_dirs),
            )
            ep_res = self.writer.polish_episode_showrunner(
                ep_n,
                ep_inputs,
                ws,
                stable_prefix,
                showrunner_router=self.showrunner_router,
                prior_episode_summary=prior_summary,
                prior_episode_tail=prior_tail,
                next_episode_preview=next_preview,
                episode_directives=ep_dirs,
                target_episode_pages=(ep_min_p, eff_ep_max),
                total_page_pressure=page_pressure,
            )

            for fb in ep_res["fallback_scenes"]:
                skipped_scenes.append(fb)
            ep_accepted: list[str] = []
            for sid, new_txt in ep_res["scenes"].items():
                if sid in {f["scene_id"] for f in ep_res["fallback_scenes"]}:
                    continue
                if dry_run:
                    (preview_dir / f"{sid}.fountain").write_text(new_txt, encoding="utf-8")
                else:
                    file_by_sid[sid].write_text(new_txt, encoding="utf-8")
                live_text_by_sid[sid] = new_txt
                revised_scenes.append(sid)
                ep_accepted.append(sid)

            after_ep_pages = ep_res["after_pages"]
            running_total_pages += after_ep_pages - orig_ep_pages
            if ep_res["episode_summary"]:
                summary_by_ep[ep_n] = ep_res["episode_summary"]
            if ep_accepted:
                revised_episodes.append(ep_n)
            per_episode.append(
                {
                    "episode_num": ep_n,
                    "scenes": ep_sids,
                    "revised_scenes": ep_accepted,
                    "directives_targeted": ep_dirs,
                    "before_pages": orig_ep_pages,
                    "after_pages": after_ep_pages,
                    "target_band": [ep_min_p, eff_ep_max],
                }
            )

        commit_sha: str | None = None
        if not dry_run and revised_scenes:
            self.writer.assemble_full_script(self.project_dir)
            commit_sha = self.store.commit_step(
                run_id=self.store.default_run_id(),
                step_id=f"post_draft_episode_revise_{len(revised_episodes)}",
                phase="post_draft_auto_revise",
                message=f"Episode-level revise: {len(revised_episodes)} episode(s), {len(revised_scenes)} scene(s)",
                payload={"episodes": revised_episodes, "scenes": revised_scenes},
            )

        out: dict[str, Any] = {
            "status": "dry_run_complete" if dry_run else "revise_complete",
            "scope": "episode",
            "dry_run": dry_run,
            "targeted_episodes": target_eps,
            "revised_episodes": revised_episodes,
            "targeted_scenes": targeted_scenes,
            "revised_scenes": revised_scenes,
            "skipped_scenes": skipped_scenes,
            "per_episode": per_episode,
            "total_cost_usd": self._combined_cost_usd(),
        }
        if dry_run and target_eps:
            out["preview_dir"] = str(preview_dir)
        elif commit_sha:
            out["commit_sha"] = commit_sha
        return out

    def _verify_plot_locked_chapter(
        self,
        sid: str,
        orig_txt: str,
        cand_txt: str,
        card: BeatCard | None,
        ws: WorldState,
        kg: StoryKG,
        spine_data: dict[str, Any],
    ) -> tuple[bool, str]:
        """Verify a creative/visual pass preserved plot facts, speakers, clocks, exhibits, and length."""
        orig_doc = parse_fountain(orig_txt)
        cand_doc = parse_fountain(cand_txt)
        if not cand_doc.scenes or not any(el for sc in cand_doc.scenes for el in sc.elements):
            return False, "empty_or_invalid_fountain"

        orig_speakers = {sp.upper() for sp in orig_doc.all_characters()}
        cand_speakers = {sp.upper() for sp in cand_doc.all_characters()}
        if orig_speakers:
            on_cam_orig = set()
            for sp in orig_speakers:
                res = ws.entities.resolve_alias(sp)
                rec = ws.entities.characters.get(res) or ws.entities.characters.get(sp)
                if rec is None or rec.presence not in {"voice_only", "voiceover"}:
                    on_cam_orig.add(sp)
            # Only fail if every speaking voice vanished when original had >1 speaker, or if >1 on-camera speaker dropped
            if not cand_speakers or (len(on_cam_orig) >= 2 and not (on_cam_orig & cand_speakers)):
                return False, "speakers_dropped"

        orig_clock_errs = {i.message for i in audit_text_clock_claims(orig_txt, spine_data, scene_id=sid)}
        cand_clock_errs = {i.message for i in audit_text_clock_claims(cand_txt, spine_data, scene_id=sid)}
        if cand_clock_errs - orig_clock_errs:
            return False, "new_clock_math_error"

        orig_ex_errs = {
            i.quoted_text for i in audit_text_exhibit_claims(orig_txt, spine_data, scene_id=sid) if i.severity == "error"
        }
        cand_ex_errs = {
            i.quoted_text for i in audit_text_exhibit_claims(cand_txt, spine_data, scene_id=sid) if i.severity == "error"
        }
        if cand_ex_errs - orig_ex_errs:
            return False, f"new_exhibit_drift:{sorted(cand_ex_errs - orig_ex_errs)}"

        before_audit = self.auditor.audit_scene(sid, orig_txt, ws, kg, beat_card=card, spine=spine_data)
        after_audit = self.auditor.audit_scene(sid, cand_txt, ws, kg, beat_card=card, spine=spine_data)
        before_errs = {d.code for d in before_audit.defects if d.severity == "error"}
        after_errs = {d.code for d in after_audit.defects if d.severity == "error"}
        if after_errs - before_errs:
            return False, f"new_continuity_errors:{sorted(after_errs - before_errs)}"

        _, max_p = _scene_length_band(card, ws.charter.is_limited_series)
        orig_pages = _measure_scene_pages(orig_txt)
        cand_pages = _measure_scene_pages(cand_txt)
        if cand_pages > max(max_p + 0.50, orig_pages + 0.35):
            return False, "page_ceiling_exceeded"

        return True, ""

    def run_episode_punchup(
        self,
        *,
        episodes: list[int] | None = None,
        dry_run: bool = False,
        table_read_report: dict[str, Any] | None = None,
        punchup_router: ModelRouter | None = None,
    ) -> dict[str, Any]:
        """Run plot-locked Comedy / Subtext / Spoken-Rhythm Punch-Up on locked episode drafts."""
        scenes_dir = self.project_dir / "script" / "scenes"
        if not scenes_dir.exists():
            raise FileNotFoundError(f"Missing scenes directory: {scenes_dir}")
        all_files = sorted(scenes_dir.glob("*.fountain"))
        if not all_files:
            raise FileNotFoundError(f"No scene .fountain files found in {scenes_dir}")

        ws = WorldState.load(self.project_dir)
        kg_path = self.project_dir / "state" / "story_kg.json"
        kg = StoryKG.from_dict(json.loads(kg_path.read_text(encoding="utf-8"))) if kg_path.exists() else StoryKG()
        spine_path = self.project_dir / "plan" / "04_plot_spine_and_subplots.json"
        spine_data = json.loads(spine_path.read_text(encoding="utf-8")) if spine_path.exists() else {}

        beat_map: dict[str, BeatCard] = {}
        beats_path = self.project_dir / "plan" / "06_beat_cards.json"
        if beats_path.exists():
            for raw_b in self._load_plan("06_beat_cards.json").get("beat_cards") or []:
                bc = canonicalize_beat_card_characters(BeatCard.from_dict(raw_b), ws.entities)
                beat_map[bc.scene_id] = bc

        stable_prefix = self.writer.build_frozen_bible_prefix(
            ws, self.project_dir / "plan", playbooks_dir=self.playbooks_dir
        )
        file_by_sid = {p.stem: p for p in all_files}
        live_text_by_sid = {p.stem: p.read_text(encoding="utf-8") for p in all_files}
        ep_to_sids, sid_to_ep = self._group_scene_files_by_episode(all_files, beat_map, ws)
        sorted_eps = sorted(ep_to_sids.keys())
        target_eps = [e for e in sorted_eps if e in set(int(x) for x in episodes)] if episodes else sorted_eps

        if table_read_report is None:
            full_doc = parse_fountain("\n\n".join(live_text_by_sid[p.stem] for p in all_files))
            tr_obj = run_table_read_lint(full_doc, beat_cards=list(beat_map.values()), charter=ws.charter)
            table_read_report = tr_obj.to_dict()

        tr_notes_by_ep: dict[int, list[str]] = {}
        for iss in (table_read_report or {}).get("issues") or []:
            if not isinstance(iss, dict):
                continue
            sid = str(iss.get("scene_id") or "").strip()
            msg = str(iss.get("message") or "").strip()
            if not msg:
                continue
            ep_n = sid_to_ep.get(sid)
            if ep_n is not None:
                tr_notes_by_ep.setdefault(ep_n, []).append(f"[{iss.get('code', 'TABLEREAD')}] {msg}")
            elif sid == "SEASON":
                for e in target_eps:
                    tr_notes_by_ep.setdefault(e, []).append(f"[{iss.get('code', 'TABLEREAD')}] {msg}")

        preview_dir = self.project_dir / "exports" / "punchup_preview"
        if dry_run and target_eps:
            preview_dir.mkdir(parents=True, exist_ok=True)

        active_router = punchup_router or self.polish_router
        punched_episodes: list[int] = []
        changed_scenes: list[str] = []
        rejected_chapters: list[dict[str, str]] = []
        per_episode: list[dict[str, Any]] = []

        for ep_n in target_eps:
            ep_sids = ep_to_sids[ep_n]
            ep_inputs = [(sid, live_text_by_sid[sid], beat_map.get(sid)) for sid in ep_sids]
            ep_target = self._compute_episode_page_target(ep_sids, beat_map, ws)
            logger.info("[punchup] Punching up Episode %d (%d chapters)...", ep_n, len(ep_sids))
            ep_res = self.writer.punchup_episode_dialogue(
                ep_n,
                ep_inputs,
                ws,
                stable_prefix,
                punchup_router=active_router,
                table_read_notes=tr_notes_by_ep.get(ep_n, [])[:6],
                target_episode_pages=ep_target,
            )
            ep_changed: list[str] = []
            for sid, orig_txt, card in ep_inputs:
                cand_txt = ep_res["scenes"].get(sid, orig_txt)
                if cand_txt == orig_txt:
                    continue
                ok, reason = self._verify_plot_locked_chapter(sid, orig_txt, cand_txt, card, ws, kg, spine_data)
                if not ok:
                    logger.warning("[punchup] Plot-Lock rejected %s (%s); keeping prior locked draft.", sid, reason)
                    rejected_chapters.append({"scene_id": sid, "reason": reason})
                    continue
                if dry_run:
                    (preview_dir / f"{sid}.fountain").write_text(cand_txt, encoding="utf-8")
                else:
                    file_by_sid[sid].write_text(cand_txt, encoding="utf-8")
                live_text_by_sid[sid] = cand_txt
                changed_scenes.append(sid)
                ep_changed.append(sid)
            if ep_changed:
                punched_episodes.append(ep_n)
            per_episode.append(
                {
                    "episode_num": ep_n,
                    "changed_scenes": ep_changed,
                    "before_pages": ep_res["before_pages"],
                    "after_pages": round(sum(_measure_scene_pages(live_text_by_sid[s]) for s in ep_sids), 3),
                }
            )

        commit_sha: str | None = None
        if not dry_run and changed_scenes:
            self.writer.assemble_full_script(self.project_dir)
            commit_sha = self.store.commit_step(
                run_id=self.store.default_run_id(),
                step_id=f"episode_punchup_{len(punched_episodes)}",
                phase="episode_punchup",
                message=f"Plot-locked punch-up across {len(punched_episodes)} episode(s)",
                payload={"episodes": punched_episodes, "scenes": changed_scenes},
            )

        out: dict[str, Any] = {
            "status": "dry_run_complete" if dry_run else "punchup_complete",
            "dry_run": dry_run,
            "punched_episodes": punched_episodes,
            "changed_scenes": changed_scenes,
            "rejected_chapters": rejected_chapters,
            "per_episode": per_episode,
            "total_cost_usd": self._combined_cost_usd(),
        }
        if dry_run and target_eps:
            out["preview_dir"] = str(preview_dir)
        elif commit_sha:
            out["commit_sha"] = commit_sha
        return out

    def run_director_silence_pass(
        self,
        *,
        episodes: list[int] | None = None,
        dry_run: bool = False,
        force: bool = False,
        director_router: ModelRouter | None = None,
    ) -> dict[str, Any]:
        """Run Director's 'Shoot the Silence' & Timing-Trim pass converting talky exits into visual/prop buttons."""
        scenes_dir = self.project_dir / "script" / "scenes"
        if not scenes_dir.exists():
            raise FileNotFoundError(f"Missing scenes directory: {scenes_dir}")
        all_files = sorted(scenes_dir.glob("*.fountain"))
        if not all_files:
            raise FileNotFoundError(f"No scene .fountain files found in {scenes_dir}")

        ws = WorldState.load(self.project_dir)
        kg_path = self.project_dir / "state" / "story_kg.json"
        kg = StoryKG.from_dict(json.loads(kg_path.read_text(encoding="utf-8"))) if kg_path.exists() else StoryKG()
        spine_path = self.project_dir / "plan" / "04_plot_spine_and_subplots.json"
        spine_data = json.loads(spine_path.read_text(encoding="utf-8")) if spine_path.exists() else {}

        beat_map: dict[str, BeatCard] = {}
        beats_path = self.project_dir / "plan" / "06_beat_cards.json"
        if beats_path.exists():
            for raw_b in self._load_plan("06_beat_cards.json").get("beat_cards") or []:
                bc = canonicalize_beat_card_characters(BeatCard.from_dict(raw_b), ws.entities)
                beat_map[bc.scene_id] = bc

        stable_prefix = self.writer.build_frozen_bible_prefix(
            ws, self.project_dir / "plan", playbooks_dir=self.playbooks_dir
        )
        file_by_sid = {p.stem: p for p in all_files}
        live_text_by_sid = {p.stem: p.read_text(encoding="utf-8") for p in all_files}
        ep_to_sids, _ = self._group_scene_files_by_episode(all_files, beat_map, ws)
        sorted_eps = sorted(ep_to_sids.keys())
        target_eps = [e for e in sorted_eps if e in set(int(x) for x in episodes)] if episodes else sorted_eps

        full_before_doc = parse_fountain("\n\n".join(live_text_by_sid[p.stem] for p in all_files))
        before_phys = lint_screenplay_physics(full_before_doc, charter=ws.charter, beat_cards=list(beat_map.values()))

        preview_dir = self.project_dir / "exports" / "shoot_silence_preview"
        if dry_run and target_eps:
            preview_dir.mkdir(parents=True, exist_ok=True)

        active_router = director_router or self.showrunner_router or self.polish_router
        processed_episodes: list[int] = []
        skipped_episodes: list[int] = []
        changed_scenes: list[str] = []
        rejected_chapters: list[dict[str, str]] = []
        per_episode: list[dict[str, Any]] = []

        for ep_n in target_eps:
            ep_sids = ep_to_sids[ep_n]
            ep_doc = parse_fountain("\n\n".join(live_text_by_sid[s] for s in ep_sids))
            ep_phys = lint_screenplay_physics(
                ep_doc,
                charter=ws.charter,
                beat_cards=[beat_map[s] for s in ep_sids if s in beat_map],
            )
            if (
                not force
                and not episodes
                and ep_phys.dialogue_to_action_ratio <= 1.45
                and ep_phys.spoken_button_ratio <= 0.50
            ):
                skipped_episodes.append(ep_n)
                continue

            ep_inputs = [(sid, live_text_by_sid[sid], beat_map.get(sid)) for sid in ep_sids]
            ep_target = self._compute_episode_page_target(ep_sids, beat_map, ws)
            # Map scene indices back to ep_sids in order
            ep_btn_sids = [
                ep_sids[i]
                for i, sc in enumerate(ep_doc.scenes)
                if i < len(ep_sids) and (sc.scene_id in ep_phys.spoken_button_scenes)
            ]
            ep_talky_sids = [
                ep_sids[i]
                for i, sc in enumerate(ep_doc.scenes)
                if i < len(ep_sids) and (sc.scene_id in ep_phys.talky_scenes)
            ]
            logger.info(
                "[shoot-silence] Trimming Episode %d (d_to_a=%.2f, spoken_btn=%.0f%%)...",
                ep_n,
                ep_phys.dialogue_to_action_ratio,
                ep_phys.spoken_button_ratio * 100,
            )
            ep_res = self.writer.shoot_the_silence_episode(
                ep_n,
                ep_inputs,
                ws,
                stable_prefix,
                director_router=active_router,
                spoken_button_sids=ep_btn_sids or ep_sids,
                talky_sids=ep_talky_sids,
                target_episode_pages=ep_target,
            )
            ep_changed: list[str] = []
            for sid, orig_txt, card in ep_inputs:
                cand_txt = ep_res["scenes"].get(sid, orig_txt)
                if cand_txt == orig_txt:
                    continue
                ok, reason = self._verify_plot_locked_chapter(sid, orig_txt, cand_txt, card, ws, kg, spine_data)
                if not ok:
                    logger.warning("[shoot-silence] Plot-Lock rejected %s (%s); keeping prior draft.", sid, reason)
                    rejected_chapters.append({"scene_id": sid, "reason": reason})
                    continue
                if dry_run:
                    (preview_dir / f"{sid}.fountain").write_text(cand_txt, encoding="utf-8")
                else:
                    file_by_sid[sid].write_text(cand_txt, encoding="utf-8")
                live_text_by_sid[sid] = cand_txt
                changed_scenes.append(sid)
                ep_changed.append(sid)

            after_ep_doc = parse_fountain("\n\n".join(live_text_by_sid[s] for s in ep_sids))
            after_ep_phys = lint_screenplay_physics(
                after_ep_doc,
                charter=ws.charter,
                beat_cards=[beat_map[s] for s in ep_sids if s in beat_map],
            )
            if ep_changed:
                processed_episodes.append(ep_n)
            per_episode.append(
                {
                    "episode_num": ep_n,
                    "changed_scenes": ep_changed,
                    "before_dialogue_to_action_ratio": round(ep_phys.dialogue_to_action_ratio, 3),
                    "after_dialogue_to_action_ratio": round(after_ep_phys.dialogue_to_action_ratio, 3),
                    "before_spoken_button_ratio": round(ep_phys.spoken_button_ratio, 3),
                    "after_spoken_button_ratio": round(after_ep_phys.spoken_button_ratio, 3),
                }
            )

        full_after_doc = parse_fountain("\n\n".join(live_text_by_sid[p.stem] for p in all_files))
        after_phys = lint_screenplay_physics(full_after_doc, charter=ws.charter, beat_cards=list(beat_map.values()))

        commit_sha: str | None = None
        if not dry_run and changed_scenes:
            self.writer.assemble_full_script(self.project_dir)
            commit_sha = self.store.commit_step(
                run_id=self.store.default_run_id(),
                step_id=f"director_silence_pass_{len(processed_episodes)}",
                phase="director_silence_pass",
                message=f"Director Shoot-the-Silence pass across {len(processed_episodes)} episode(s)",
                payload={"episodes": processed_episodes, "scenes": changed_scenes},
            )

        out: dict[str, Any] = {
            "status": "dry_run_complete" if dry_run else "shoot_silence_complete",
            "dry_run": dry_run,
            "processed_episodes": processed_episodes,
            "skipped_episodes": skipped_episodes,
            "changed_scenes": changed_scenes,
            "rejected_chapters": rejected_chapters,
            "before_dialogue_to_action_ratio": round(before_phys.dialogue_to_action_ratio, 3),
            "after_dialogue_to_action_ratio": round(after_phys.dialogue_to_action_ratio, 3),
            "before_spoken_button_ratio": round(before_phys.spoken_button_ratio, 3),
            "after_spoken_button_ratio": round(after_phys.spoken_button_ratio, 3),
            "per_episode": per_episode,
            "total_cost_usd": self._combined_cost_usd(),
        }
        if dry_run and target_eps:
            out["preview_dir"] = str(preview_dir)
        elif commit_sha:
            out["commit_sha"] = commit_sha
        return out
