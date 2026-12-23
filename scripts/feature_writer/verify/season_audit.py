"""Whole-Season Continuity & Arc Auditor: 1-pass full-script audit before final coverage or episode revise."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..fountain.ast_types import FountainDocument
from ..fountain.parser import serialize_fountain
from ..runtime.router import ModelRouter, ModelTier, PromptPacket
from ..state.schemas import WorldState

logger = logging.getLogger("feature_writer.season_audit")

_EP_FROM_SID_RE = re.compile(r"^E0*(\d+)_C\d+$", re.IGNORECASE)
_NUM_FROM_SID_RE = re.compile(r"^S0*(\d+)$", re.IGNORECASE)
_HIGH_SIGNAL_WARN_CATS = frozenset({"action_replay", "prop_custody", "speaker_or_room", "arc_reset"})


def _as_json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, list):
        return {"findings": raw}
    return {}


@dataclass
class SeasonAuditFinding:
    category: str
    severity: str
    episode_nums: list[int] = field(default_factory=list)
    scene_ids: list[str] = field(default_factory=list)
    diagnosis: str = ""
    fix_directive: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "severity": self.severity,
            "episode_nums": list(self.episode_nums),
            "scene_ids": list(self.scene_ids),
            "diagnosis": self.diagnosis,
            "fix_directive": self.fix_directive,
        }


@dataclass
class SeasonAuditReport:
    passed: bool
    episodes_flagged: list[int] = field(default_factory=list)
    findings: list[SeasonAuditFinding] = field(default_factory=list)
    episode_directives: dict[int, list[str]] = field(default_factory=dict)
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "episodes_flagged": list(self.episodes_flagged),
            "findings": [f.to_dict() for f in self.findings],
            "episode_directives": {str(k): list(v) for k, v in sorted(self.episode_directives.items())},
            "summary": self.summary,
        }


def _infer_episode_from_sid(
    sid: str,
    beat_ep_by_sid: dict[str, int],
    *,
    is_limited_series: bool,
) -> int | None:
    clean = sid.strip()
    if not clean:
        return None
    if clean in beat_ep_by_sid:
        return beat_ep_by_sid[clean]
    upper = clean.upper()
    if upper in beat_ep_by_sid:
        return beat_ep_by_sid[upper]
    m_ep = _EP_FROM_SID_RE.match(clean)
    if m_ep:
        return int(m_ep.group(1))
    m_num = _NUM_FROM_SID_RE.match(clean)
    if m_num:
        idx = int(m_num.group(1))
        return ((idx - 1) // 5) + 1 if is_limited_series else idx
    return None


def _build_labeled_season_script(
    doc: FountainDocument,
    *,
    project_dir: Path | None = None,
    beat_cards: list[Any] | None = None,
    is_limited_series: bool = False,
) -> tuple[str, dict[str, int]]:
    beat_ep_by_sid: dict[str, int] = {}
    for card in beat_cards or []:
        sid = str(getattr(card, "scene_id", "") or "").strip()
        if not sid:
            continue
        ep_n = int(getattr(card, "episode_num", None) or getattr(card, "sequence_num", 1) or 1)
        beat_ep_by_sid[sid] = ep_n
        beat_ep_by_sid[sid.upper()] = ep_n

    scenes_dir = (project_dir / "script" / "scenes") if project_dir is not None else None
    if scenes_dir is not None and scenes_dir.exists():
        files = sorted(scenes_dir.glob("*.fountain"))
        if files:
            chunks: list[str] = []
            for p in files:
                sid = p.stem
                ep_n = _infer_episode_from_sid(sid, beat_ep_by_sid, is_limited_series=is_limited_series)
                header = f"### SCENE {sid}" + (f" (Episode {ep_n})" if ep_n is not None else "")
                chunks.append(f"{header}\n{p.read_text(encoding='utf-8').strip()}")
            return "\n\n".join(chunks), beat_ep_by_sid

    parts: list[str] = []
    for idx, sc in enumerate(doc.scenes, start=1):
        sid = sc.scene_id or f"S{idx:03d}"
        ep_n = _infer_episode_from_sid(sid, beat_ep_by_sid, is_limited_series=is_limited_series)
        header = f"### SCENE {sid}" + (f" (Episode {ep_n})" if ep_n is not None else "")
        sc_txt = serialize_fountain(FountainDocument(scenes=[sc])).strip()
        parts.append(f"{header}\n{sc_txt}")
    return "\n\n".join(parts), beat_ep_by_sid


def run_whole_season_audit(
    doc: FountainDocument,
    world_state: WorldState,
    router: ModelRouter,
    *,
    project_dir: Path | None = None,
    plan_dir: Path | None = None,
    beat_cards: list[Any] | None = None,
) -> SeasonAuditReport:
    """Run a single full-script frontier continuity, prop-custody, speaker, and arc audit."""
    from ..engine.architect import format_spine_proof_ledger

    is_ls = bool(world_state.charter.is_limited_series)
    labeled_script, beat_ep_by_sid = _build_labeled_season_script(
        doc,
        project_dir=project_dir,
        beat_cards=beat_cards,
        is_limited_series=is_ls,
    )

    proof_and_rules = ""
    eff_plan_dir = plan_dir or ((project_dir / "plan") if project_dir is not None else None)
    if eff_plan_dir is not None and (eff_plan_dir / "04_plot_spine_and_subplots.json").exists():
        try:
            spine_data = json.loads((eff_plan_dir / "04_plot_spine_and_subplots.json").read_text(encoding="utf-8"))
            proof_and_rules = format_spine_proof_ledger(spine_data)
        except Exception:
            proof_and_rules = ""

    cast_lines = []
    for cid in sorted(world_state.entities.characters):
        rec = world_state.entities.characters[cid]
        cast_lines.append(f"- {rec.name.upper()} (id={cid}, presence={rec.presence}, status={rec.status})")
    cast_block = "\n".join(cast_lines) if cast_lines else "(none)"

    logger.info(
        "[SeasonAudit] Auditing full script (%d chars, limited_series=%s)...",
        len(labeled_script),
        is_ls,
    )
    resp = router.call(
        PromptPacket(
            stable_prefix=(
                "WHOLE-SEASON SCRIPT CONTINUITY & ARC AUDITOR: Inspect the complete script from first scene to final scene. "
                "Report ONLY concrete cross-scene or cross-episode defects across 6 categories:\n"
                "1. `prop_custody`: forms, ledgers, box numbers, keys, or signed slips changing state, count, or room without explanation, OR inventing/renumbering IDs or proper nouns outside the SCRIPT COORDINATOR'S CANONICAL EXHIBIT & PROPER-NOUN SHEET.\n"
                "2. `speaker_or_room`: wrong character speaking on a line/intercom, a `voice_only` speaker entering physically, or a character teleporting past a locked door.\n"
                "3. `action_replay`: adjacent chapters replaying the same closing action, prop destruction, reveal, or transmission twice.\n"
                "4. `clock_or_rule`: timestamp/duration arithmetic contradictions or unplanted/conflicting statutory rules.\n"
                "5. `arc_reset`: a character regressing to a pre-turn stance after an irreversible decision without a new dramatic trigger.\n"
                "6. `verbal_tic`: repetitive pet catchphrases or jargon crutches flattening distinct characters."
            ),
            dynamic_suffix=(
                f"FORMAT: {'limited_series' if is_ls else 'feature'} | UNIT={'Episode' if is_ls else 'Sequence'}\n"
                f"CAST & PRESENCE:\n{cast_block}\n\n"
                f"{(proof_and_rules + chr(10) + chr(10)) if proof_and_rules else ''}"
                f"FULL LABELED SCRIPT:\n{labeled_script}\n\n"
                "Return JSON: {passed: bool, summary: str, findings: [{category, severity ('error'|'warn'), "
                "episode_nums: [int], scene_ids: [str], diagnosis: str, fix_directive: str}]}."
            ),
            purpose="season_continuity_audit",
            tier=ModelTier.FRONTIER.value,
            response_json=True,
            temperature=0.2,
            max_output_tokens=6144,
            thinking_budget=2048,
            metadata={"format_type": world_state.charter.format_type},
        )
    )
    data = _as_json_dict(resp.raw_json)
    summary = str(data.get("summary") or "").strip()
    findings: list[SeasonAuditFinding] = []
    episode_directives: dict[int, list[str]] = {}

    for item in data.get("findings") or []:
        if not isinstance(item, dict):
            continue
        cat = str(item.get("category") or "continuity").strip().lower()
        sev = str(item.get("severity") or "error").strip().lower()
        if sev not in {"error", "warn"}:
            sev = "warn"
        sids = [str(s).strip() for s in (item.get("scene_ids") or []) if str(s).strip()]
        ep_nums: list[int] = []
        seen_eps: set[int] = set()
        for raw_ep in item.get("episode_nums") or []:
            try:
                ep_val = int(raw_ep)
            except (TypeError, ValueError):
                continue
            if ep_val > 0 and ep_val not in seen_eps:
                seen_eps.add(ep_val)
                ep_nums.append(ep_val)
        for sid in sids:
            inferred = _infer_episode_from_sid(sid, beat_ep_by_sid, is_limited_series=is_ls)
            if inferred is not None and inferred > 0 and inferred not in seen_eps:
                seen_eps.add(inferred)
                ep_nums.append(inferred)
        diagnosis = str(item.get("diagnosis") or "").strip()
        fix = str(item.get("fix_directive") or diagnosis).strip()
        if not (diagnosis or fix):
            continue
        finding = SeasonAuditFinding(
            category=cat,
            severity=sev,
            episode_nums=ep_nums,
            scene_ids=sids,
            diagnosis=diagnosis,
            fix_directive=fix,
        )
        findings.append(finding)
        if sev == "error" or cat in _HIGH_SIGNAL_WARN_CATS:
            sid_tag = f" ({', '.join(sids)})" if sids else ""
            bullet = f"[{cat}]{sid_tag} {fix}"
            for ep_val in ep_nums:
                bucket = episode_directives.setdefault(ep_val, [])
                if bullet not in bucket:
                    bucket.append(bullet)

    episodes_flagged = sorted(episode_directives.keys())
    has_errors = any(f.severity == "error" for f in findings)
    passed = not has_errors
    logger.info(
        "[SeasonAudit] Complete: passed=%s findings=%d episodes_flagged=%s",
        passed,
        len(findings),
        episodes_flagged,
    )
    return SeasonAuditReport(
        passed=passed,
        episodes_flagged=episodes_flagged,
        findings=findings,
        episode_directives=episode_directives,
        summary=summary,
    )
