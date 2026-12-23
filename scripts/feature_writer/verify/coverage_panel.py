"""De-Biased Cross-Family Coverage Panel (CoT quote-first, A/B+B/A swap, discrete verdicts)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from ..runtime.router import (
    ModelRouter,
    ModelTier,
    PromptPacket,
    alternate_same_family_model,
    build_router_from_spec,
    default_tier_models_for_provider,
    detect_available_judge_specs,
    infer_model_family,
    parse_model_spec,
)

logger = logging.getLogger("feature_writer.coverage_panel")

STUDIO_VERDICTS = ("Pass", "Low Consider", "High Consider", "Recommend")
VERDICT_RANK: dict[str, int] = {v: i for i, v in enumerate(STUDIO_VERDICTS)}


class CrossFamilyViolationError(ValueError):
    """Raised when a coverage judge belongs to the same model family as the drafter."""


@dataclass
class CoverageMemo:
    judge_family: str
    model: str
    verdict: str
    cot_diagnostics: str
    quoted_evidence: list[str] = field(default_factory=list)
    scene_notes: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "judge_family": self.judge_family,
            "model": self.model,
            "verdict": self.verdict,
            "cot_diagnostics": self.cot_diagnostics,
            "quoted_evidence": list(self.quoted_evidence),
        }
        if self.scene_notes:
            out["scene_notes"] = [
                {k: (list(v) if isinstance(v, list) else v) for k, v in n.items()}
                for n in self.scene_notes
            ]
        return out


@dataclass
class PairwiseComparisonResult:
    winner: str
    position_bias_detected: bool
    judge_votes: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "winner": self.winner,
            "position_bias_detected": self.position_bias_detected,
            "judge_votes": list(self.judge_votes),
        }


def _normalize_family(family: str) -> str:
    return family.strip().lower()


class CrossFamilyCoveragePanel:
    """Routes draft evaluation and pairwise comparisons to non-drafter model families."""

    def __init__(
        self,
        drafting_family: str,
        judge_routers: dict[str, ModelRouter],
        *,
        allow_same_family_fallback: bool = False,
    ) -> None:
        self.drafting_family = _normalize_family(drafting_family)
        if not judge_routers:
            raise ValueError("CrossFamilyCoveragePanel requires at least one cross-family judge router.")
        self.judge_routers: dict[str, ModelRouter] = {}
        self.same_family_fallback = False
        for fam, router in judge_routers.items():
            norm = _normalize_family(fam)
            if norm == self.drafting_family:
                if not allow_same_family_fallback:
                    raise CrossFamilyViolationError(
                        f"Intra-family judging forbidden: judge family '{fam}' matches drafting_family '{drafting_family}'."
                    )
                self.same_family_fallback = True
                logger.warning(
                    "[CoveragePanel] Same-family judge fallback enabled: judge '%s' (%s) matches drafting family '%s'.",
                    fam,
                    router.tier_models.get(ModelTier.WORKHORSE.value),
                    drafting_family,
                )
            self.judge_routers[norm] = router

    def evaluate_draft(
        self,
        script_text: str,
        *,
        scene_id: str = "FULL",
        format_context: str = "",
        max_excerpt_chars: int = 8000,
    ) -> dict[str, Any]:
        """Collect discrete CoT studio coverage memos from every cross-family judge."""
        logger.info(
            "[CoveragePanel] Evaluating %s across judge families %s (drafter=%s)...",
            scene_id,
            sorted(self.judge_routers.keys()),
            self.drafting_family,
        )
        fmt_block = f"Format Context: {format_context}\n" if format_context else ""
        excerpt = script_text[-max_excerpt_chars:] if max_excerpt_chars > 0 else script_text
        memos: list[CoverageMemo] = []
        for fam, router in sorted(self.judge_routers.items()):
            logger.info("[CoveragePanel] Requesting memo from judge '%s'...", fam)
            resp = router.call(
                PromptPacket(
                    stable_prefix=(
                        "SKEPTICAL STUDIO READER COVERAGE: Quote exact scene lines BEFORE assigning a verdict. "
                        "Use ONLY one of these 4 Hollywood studio coverage verdicts (from worst to best): "
                        "Pass (REJECT / do not develop — NOT 'passed') | "
                        "Low Consider (promising premise, needs major rewrite) | "
                        "High Consider (strong draft, near production-ready with minor notes) | "
                        "Recommend (exceptional, greenlight). "
                        "Output ONLY the exact label ('Pass', 'Low Consider', 'High Consider', or 'Recommend') in `verdict`. "
                        "Do NOT output numeric 1-10 scores."
                    ),
                    dynamic_suffix=(
                        f"Target: {scene_id}\n"
                        f"{fmt_block}"
                        f"Script Excerpt:\n{excerpt}\n\n"
                        "Return JSON: {quoted_evidence: [str], cot_diagnostics: str, verdict: str, "
                        "scene_notes?: [{scene_id: str, related_scene_ids?: [str], category: 'proof_gap'|'clock_math'|'collateral_stakes'|'wheel_spinning'|'voice'|'pacing', directive: str}]} "
                        "(up to 6 concrete scene_notes citing exact scene IDs like E06_C05 or S012 when applicable; "
                        "when a note spans two scenes—such as an unplanted setup/payoff or an adjacent-chapter handoff or rule contradiction—"
                        "include the partner scene ID(s) in `related_scene_ids`, e.g. [\"E04_C04\"] when E06_C05 needs a setup planted earlier)."
                    ),
                    purpose="coverage_eval",
                    tier=ModelTier.WORKHORSE.value,
                    response_json=True,
                    temperature=0.2,
                    max_output_tokens=8192,
                    thinking_budget=2048,
                    metadata={"judge_family": fam, "scene_id": scene_id},
                )
            )
            data = dict(resp.raw_json or {})
            raw_verdict = str(data.get("verdict") or "").strip()
            verdict = raw_verdict
            if verdict not in VERDICT_RANK:
                low_v = raw_verdict.lower()
                for cand_v in STUDIO_VERDICTS:
                    if low_v.startswith(cand_v.lower()) and (
                        len(low_v) == len(cand_v) or low_v[len(cand_v)] in " (:-–—"
                    ):
                        verdict = cand_v
                        break
            if verdict not in VERDICT_RANK:
                raise ValueError(f"Judge '{fam}' returned non-discrete verdict {verdict!r}; expected {STUDIO_VERDICTS}")
            quotes = [str(q).strip() for q in (data.get("quoted_evidence") or []) if str(q).strip()]
            if not quotes:
                raise ValueError(f"Judge '{fam}' omitted mandatory quoted_evidence.")
            cot = str(data.get("cot_diagnostics") or "").strip()
            if not cot:
                raise ValueError(f"Judge '{fam}' omitted mandatory cot_diagnostics.")
            raw_notes = data.get("scene_notes") or []
            scene_notes: list[dict[str, Any]] = []
            if isinstance(raw_notes, list):
                for item in raw_notes[:6]:
                    if not isinstance(item, dict):
                        continue
                    sid = str(item.get("scene_id") or "").strip()
                    directive = str(item.get("directive") or item.get("note") or "").strip()
                    cat = str(item.get("category") or "general").strip().lower()
                    if sid and directive:
                        note_obj: dict[str, Any] = {"scene_id": sid, "category": cat, "directive": directive}
                        raw_rel = item.get("related_scene_ids")
                        if raw_rel is None:
                            raw_rel = item.get("partner_scene_ids")
                        if raw_rel is None:
                            raw_rel = item.get("related_scene_id")
                        rel_candidates: list[str] = []
                        if isinstance(raw_rel, str):
                            rel_candidates = [raw_rel]
                        elif isinstance(raw_rel, (list, tuple)):
                            rel_candidates = [str(r) for r in raw_rel]
                        rel_ids: list[str] = []
                        seen_rel = {sid.upper()}
                        for r in rel_candidates:
                            rc = str(r or "").strip()
                            if rc and rc.upper() not in seen_rel:
                                seen_rel.add(rc.upper())
                                rel_ids.append(rc)
                        if rel_ids:
                            note_obj["related_scene_ids"] = rel_ids
                        scene_notes.append(note_obj)
            logger.info("[CoveragePanel] Judge '%s' verdict=%s", fam, verdict)
            memos.append(
                CoverageMemo(
                    judge_family=fam,
                    model=resp.model,
                    verdict=verdict,
                    cot_diagnostics=cot,
                    quoted_evidence=quotes,
                    scene_notes=scene_notes,
                )
            )

        ranks = sorted(VERDICT_RANK[m.verdict] for m in memos)
        # Conservative consensus: lower-middle rank so one lenient judge cannot override a Pass
        consensus_rank = ranks[(len(ranks) - 1) // 2]
        consensus_verdict = STUDIO_VERDICTS[consensus_rank]
        passed = consensus_rank >= VERDICT_RANK["High Consider"]
        logger.info("[CoveragePanel] Consensus verdict=%s passed=%s", consensus_verdict, passed)
        return {
            "passed": passed,
            "consensus_verdict": consensus_verdict,
            "drafting_family": self.drafting_family,
            "same_family_fallback": self.same_family_fallback,
            "memos": [m.to_dict() for m in memos],
        }

    def compare_drafts_pairwise(self, draft_a: str, draft_b: str) -> PairwiseComparisonResult:
        """Compare Draft A vs Draft B in both (A, B) and (B, A) orderings to cancel position bias."""
        votes: list[dict[str, Any]] = []
        score_a = 0
        score_b = 0
        bias_detected = False

        for fam, router in sorted(self.judge_routers.items()):
            logger.info("[CoveragePanel] Running pairwise AB+BA comparison with judge '%s'...", fam)
            ab_resp, ba_resp = router.call_batch(
                [
                    PromptPacket(
                        stable_prefix="PAIRWISE STUDIO COMPARISON: Compare FIRST vs SECOND draft.",
                        dynamic_suffix=f"FIRST:\n{draft_a[-4000:]}\n\nSECOND:\n{draft_b[-4000:]}\nReturn JSON: {{winner: 'FIRST'|'SECOND'|'TIE', rationale: str}}.",
                        purpose="coverage_pairwise",
                        tier=ModelTier.WORKHORSE.value,
                        response_json=True,
                        temperature=0.0,
                        metadata={"judge_family": fam, "ordering": "AB"},
                    ),
                    PromptPacket(
                        stable_prefix="PAIRWISE STUDIO COMPARISON: Compare FIRST vs SECOND draft.",
                        dynamic_suffix=f"FIRST:\n{draft_b[-4000:]}\n\nSECOND:\n{draft_a[-4000:]}\nReturn JSON: {{winner: 'FIRST'|'SECOND'|'TIE', rationale: str}}.",
                        purpose="coverage_pairwise",
                        tier=ModelTier.WORKHORSE.value,
                        response_json=True,
                        temperature=0.0,
                        metadata={"judge_family": fam, "ordering": "BA"},
                    ),
                ]
            )

            ab_raw = str((ab_resp.raw_json or {}).get("winner") or "TIE").upper()
            ba_raw = str((ba_resp.raw_json or {}).get("winner") or "TIE").upper()

            ab_mapped = "A" if ab_raw == "FIRST" else ("B" if ab_raw == "SECOND" else "tie")
            ba_mapped = "B" if ba_raw == "FIRST" else ("A" if ba_raw == "SECOND" else "tie")

            if ab_mapped == ba_mapped:
                judge_winner = ab_mapped
                pos_biased = False
            else:
                judge_winner = "tie"
                pos_biased = True
                bias_detected = True

            if judge_winner == "A":
                score_a += 1
            elif judge_winner == "B":
                score_b += 1

            votes.append(
                {
                    "judge_family": fam,
                    "ab_choice": ab_mapped,
                    "ba_choice": ba_mapped,
                    "position_biased": pos_biased,
                    "resolved_vote": judge_winner,
                }
            )

        if score_a > score_b:
            winner = "A"
        elif score_b > score_a:
            winner = "B"
        else:
            winner = "tie"

        return PairwiseComparisonResult(
            winner=winner,
            position_bias_detected=bias_detected,
            judge_votes=votes,
        )


def build_smart_coverage_panel(
    drafting_spec: str,
    *,
    explicit_judges: list[str] | None = None,
    default_provider: str = "gemini",
    use_mock: bool = False,
    batch_mode: bool = True,
    max_cost_usd: float | None = None,
    allow_same_family_fallback: bool = True,
    probe_ollama: bool = True,
    ollama_models: list[str] | None = None,
) -> tuple[CrossFamilyCoveragePanel, dict[str, Any]]:
    """Construct a CrossFamilyCoveragePanel with automatic cross-family resolution and fallback."""
    d_prov, d_model = parse_model_spec(drafting_spec, default_provider=default_provider)
    if d_prov == "ollama" and not d_model:
        d_model = default_tier_models_for_provider("ollama")[ModelTier.WORKHORSE.value]
    drafting_family = infer_model_family(d_prov, d_model)

    cleaned_explicit = [str(s).strip() for s in (explicit_judges or []) if str(s).strip()]
    selected_specs: list[tuple[str, str, bool]] = []
    colliding_specs: list[tuple[str, str, str | None]] = []

    for spec in cleaned_explicit:
        j_prov, j_model = parse_model_spec(spec, default_provider=default_provider)
        eff_model = j_model
        if j_prov == "ollama" and not eff_model:
            eff_model = default_tier_models_for_provider("ollama")[ModelTier.WORKHORSE.value]
        j_fam = infer_model_family(j_prov, eff_model)
        if j_fam == drafting_family:
            colliding_specs.append((spec, j_fam, eff_model))
        else:
            selected_specs.append((spec, j_fam, False))

    if cleaned_explicit and not selected_specs:
        if not allow_same_family_fallback:
            bad_spec, bad_fam, _ = colliding_specs[0]
            raise CrossFamilyViolationError(
                f"Intra-family judging forbidden: judge '{bad_spec}' resolves to drafting family '{drafting_family}'."
            )
        detected = detect_available_judge_specs(
            d_prov,
            d_model,
            use_mock=use_mock,
            probe_ollama=probe_ollama,
            ollama_models=ollama_models,
        )
        if detected and not detected[0][2]:
            logger.warning(
                "[CoveragePanel] Explicit judge(s) %s collided with drafting family '%s'; auto-selected cross-family judge '%s' (%s).",
                [s[0] for s in colliding_specs],
                drafting_family,
                detected[0][0],
                detected[0][1],
            )
            selected_specs = detected
        else:
            first_spec, first_fam, first_model = colliding_specs[0]
            if first_model and first_model != d_model:
                selected_specs = [(first_spec, first_fam, True)]
            else:
                selected_specs = detected
    elif not cleaned_explicit:
        detected = detect_available_judge_specs(
            d_prov,
            d_model,
            use_mock=use_mock,
            probe_ollama=probe_ollama,
            ollama_models=ollama_models,
        )
        if detected and detected[0][2] and not allow_same_family_fallback:
            raise CrossFamilyViolationError(
                f"No cross-family coverage judge available for drafting family '{drafting_family}'."
            )
        selected_specs = detected

    judge_routers: dict[str, ModelRouter] = {}
    judge_meta: list[dict[str, Any]] = []
    for spec, fam, is_fb in selected_specs:
        router = build_router_from_spec(
            spec,
            default_provider=default_provider,
            use_mock=use_mock,
            max_cost_usd=max_cost_usd,
            batch_mode=batch_mode,
        )
        key = fam
        if key in judge_routers:
            key = f"{fam}:{getattr(router, 'configured_model', spec)}"
        judge_routers[key] = router
        judge_meta.append(
            {
                "key": key,
                "spec": spec,
                "family": fam,
                "model": getattr(router, "configured_model", ""),
                "same_family_fallback": is_fb,
            }
        )

    panel = CrossFamilyCoveragePanel(
        drafting_family,
        judge_routers,
        allow_same_family_fallback=allow_same_family_fallback,
    )
    return panel, {
        "drafting_family": drafting_family,
        "drafting_model": d_model or "",
        "judges": judge_meta,
        "same_family_fallback": panel.same_family_fallback,
    }
