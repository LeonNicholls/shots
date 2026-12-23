"""HiMeco K=5 Failure Localizer & Anchor Counterfactual Admission Gate."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from ..runtime.router import ModelRouter, ModelTier, PromptPacket

SUCCESS_REINFORCEMENT_MIN_BITS = 0.05
FAILURE_CORRECTION_MIN_BITS = 0.12

VALID_LESSON_TYPES = {"success_reinforcement", "failure_correction"}

_PLATITUDE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*(?:add|use|include)\s+more\s+subtext\s*\.?\s*$", re.IGNORECASE),
    re.compile(r"^\s*(?:make|write)\s+(?:the\s+)?dialogue\s+better\s*\.?\s*$", re.IGNORECASE),
    re.compile(r"^\s*improve\s+(?:the\s+)?pacing\s*\.?\s*$", re.IGNORECASE),
    re.compile(r"^\s*show[,]?\s+don['’]?t\s+tell\s*\.?\s*$", re.IGNORECASE),
    re.compile(r"^\s*(?:be|get)\s+more\s+creative\s*\.?\s*$", re.IGNORECASE),
    re.compile(r"^\s*raise\s+the\s+stakes\s*\.?\s*$", re.IGNORECASE),
)


def is_generic_platitude(rule_text: str) -> bool:
    txt = rule_text.strip()
    if len(txt) < 16:
        return True
    return any(pat.match(txt) for pat in _PLATITUDE_PATTERNS)


@dataclass
class CandidateLesson:
    lesson_id: str
    genre: str
    budget_tier: str
    narrative_stage: str
    lesson_type: str
    rule_text: str
    source_step_id: str
    source_context: str
    expected_action: str
    evidence_ids: list[str] = field(default_factory=list)

    def validate(self) -> None:
        if self.lesson_type not in VALID_LESSON_TYPES:
            raise ValueError(f"Invalid lesson_type {self.lesson_type!r}; expected {sorted(VALID_LESSON_TYPES)}")


@dataclass
class AdmissionResult:
    admitted: bool
    bit_shift: float
    threshold_bits: float
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "admitted": self.admitted,
            "bit_shift": round(self.bit_shift, 4),
            "threshold_bits": self.threshold_bits,
            "reason": self.reason,
        }


def localize_failure_steps(failure_traces: list[dict[str, Any]], *, max_k: int = 5) -> list[dict[str, Any]]:
    """HiMeco K=5 localizer: rank traces by corroboration/severity and cap at max_k."""
    sev_weight = {"critical": 3, "major": 2, "error": 2, "minor": 1, "warn": 1}

    def _score(trace: dict[str, Any]) -> tuple[int, int, str]:
        corr = int(trace.get("corroboration_count") or 1)
        sev = sev_weight.get(str(trace.get("severity") or "major").lower(), 1)
        return (-(corr * 10 + sev), -int(trace.get("impact_score") or 0), str(trace.get("step_id") or ""))

    ranked = sorted(failure_traces, key=_score)
    return ranked[: max(1, max_k)]


def compute_bit_shift(p_baseline: float, p_with_hint: float) -> float:
    """Compute |log2(p_with_hint / p_baseline)| clamped safely away from 0 and 1."""
    pb = min(1.0 - 1e-6, max(1e-6, float(p_baseline)))
    ph = min(1.0 - 1e-6, max(1e-6, float(p_with_hint)))
    return abs(math.log2(ph / pb))


def evaluate_counterfactual_admission(
    lesson: CandidateLesson,
    router: ModelRouter | None = None,
    *,
    p_baseline: float | None = None,
    p_with_hint: float | None = None,
) -> AdmissionResult:
    """Anchor counterfactual replay gate: admit only hints that measurably shift action distribution."""
    lesson.validate()
    threshold = (
        SUCCESS_REINFORCEMENT_MIN_BITS
        if lesson.lesson_type == "success_reinforcement"
        else FAILURE_CORRECTION_MIN_BITS
    )

    if is_generic_platitude(lesson.rule_text):
        return AdmissionResult(
            admitted=False,
            bit_shift=0.0,
            threshold_bits=threshold,
            reason="Rejected generic platitude before replay.",
        )

    pb = p_baseline
    ph = p_with_hint
    if pb is None or ph is None:
        if router is None:
            raise ValueError("Either explicit probabilities (p_baseline, p_with_hint) or a ModelRouter is required.")
        if router.supports_native_decision(ModelTier.DECISION.value):
            questions = {
                "takes_expected_action": {
                    "type": "noul",
                    "instructions": (
                        "Given `source_context` (and `candidate_hint` if provided), "
                        "will the agent take `expected_action`?"
                    ),
                    "criteria": {
                        "false": "The agent does not take the expected action",
                        "true": "The agent takes the expected action",
                    },
                }
            }
            base_resp = router.decide(
                state={
                    "source_step_id": lesson.source_step_id,
                    "source_context": lesson.source_context,
                    "expected_action": lesson.expected_action,
                },
                questions=questions,
                purpose="anchor_replay_baseline",
                tier=ModelTier.DECISION.value,
            )
            hint_resp = router.decide(
                state={
                    "source_step_id": lesson.source_step_id,
                    "source_context": lesson.source_context,
                    "candidate_hint": lesson.rule_text,
                    "expected_action": lesson.expected_action,
                },
                questions=questions,
                purpose="anchor_replay_hint",
                tier=ModelTier.DECISION.value,
            )
            pb = float((base_resp.answers.get("takes_expected_action") or {}).get("noul", 0.2))
            ph = float((hint_resp.answers.get("takes_expected_action") or {}).get("noul", 0.2))
        else:
            resp = router.call(
                PromptPacket(
                    stable_prefix=(
                        "COUNTERFACTUAL REPLAY GATE: Estimate probability of expected_action at source_context "
                        "without vs. with the candidate hint."
                    ),
                    dynamic_suffix=(
                        f"Source Step: {lesson.source_step_id}\n"
                        f"Source Context: {lesson.source_context}\n"
                        f"Expected Action: {lesson.expected_action}\n"
                        f"Candidate Hint: {lesson.rule_text}\n"
                        "Return JSON: {p_baseline: float, p_with_hint: float, reason: str}."
                    ),
                    purpose="anchor_replay",
                    tier=ModelTier.DECISION.value,
                    response_json=True,
                    temperature=0.0,
                    metadata={"lesson_id": lesson.lesson_id},
                )
            )
            data = dict(resp.raw_json or {})
            pb = float(data.get("p_baseline") or 0.2)
            ph = float(data.get("p_with_hint") or 0.2)

    shift = compute_bit_shift(pb, ph)
    if shift >= threshold:
        return AdmissionResult(
            admitted=True,
            bit_shift=shift,
            threshold_bits=threshold,
            reason=f"Admitted: counterfactual shift {shift:.3f} bits >= {threshold:.2f} bits.",
        )
    return AdmissionResult(
        admitted=False,
        bit_shift=shift,
        threshold_bits=threshold,
        reason=f"Rejected: counterfactual shift {shift:.3f} bits < {threshold:.2f} bits.",
    )
