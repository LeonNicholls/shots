"""License-Hygienic Slow-Loop Trajectory Exporter, POLARIS/SERGE Groups & Dynamic Penalty Buffer."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..engine.writer_agent import SOMATIC_CLICHE_PATTERNS

ALLOWED_TRAINING_LICENSES = {
    "public_domain",
    "licensed_commercial",
    "explicit_author_consent",
}

_STOPWORDS = {
    "the", "and", "that", "this", "with", "from", "have", "your", "what",
    "they", "will", "into", "about", "there", "their", "just", "then", "were",
}
_WORD_RE = re.compile(r"[a-z0-9']+")


class LicenseHygieneError(PermissionError):
    """Raised when unlicensed, non-consented, or unnotified commercial data enters RL export."""


@dataclass
class LicenseAttestation:
    license_status: str
    license_ref: str
    copyright_holder: str = ""

    def validate(self) -> None:
        status = self.license_status.strip().lower()
        if status not in ALLOWED_TRAINING_LICENSES:
            raise LicenseHygieneError(
                f"License status {self.license_status!r} is forbidden for Slow-Loop training; "
                f"allowed={sorted(ALLOWED_TRAINING_LICENSES)}"
            )
        if not self.license_ref.strip():
            raise LicenseHygieneError("LicenseAttestation.license_ref must be non-empty.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "license_status": self.license_status,
            "license_ref": self.license_ref,
            "copyright_holder": self.copyright_holder,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LicenseAttestation":
        return cls(
            license_status=str(data.get("license_status") or ""),
            license_ref=str(data.get("license_ref") or ""),
            copyright_holder=str(data.get("copyright_holder") or ""),
        )


@dataclass
class SpecialistTrajectory:
    trajectory_id: str
    specialist_role: str
    genre: str
    prompt: str
    human_reference: str
    policy_rollouts: list[str]
    license_attestation: LicenseAttestation
    human_verified: bool = True
    human_verdict: str = "High Consider"

    def to_dict(self) -> dict[str, Any]:
        return {
            "trajectory_id": self.trajectory_id,
            "specialist_role": self.specialist_role,
            "genre": self.genre,
            "prompt": self.prompt,
            "human_reference": self.human_reference,
            "policy_rollouts": list(self.policy_rollouts),
            "license_attestation": self.license_attestation.to_dict(),
            "human_verified": self.human_verified,
            "human_verdict": self.human_verdict,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SpecialistTrajectory":
        return cls(
            trajectory_id=str(data["trajectory_id"]),
            specialist_role=str(data.get("specialist_role") or "character_actor"),
            genre=str(data.get("genre") or "drama"),
            prompt=str(data.get("prompt") or ""),
            human_reference=str(data.get("human_reference") or ""),
            policy_rollouts=[str(r) for r in (data.get("policy_rollouts") or [])],
            license_attestation=LicenseAttestation.from_dict(data.get("license_attestation") or {}),
            human_verified=bool(data.get("human_verified", False)),
            human_verdict=str(data.get("human_verdict") or "High Consider"),
        )


@dataclass
class PenaltyRule:
    rule_id: str
    pattern: str
    penalty_weight: float
    triggered_at_step: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "pattern": self.pattern,
            "penalty_weight": self.penalty_weight,
            "triggered_at_step": self.triggered_at_step,
            "reason": self.reason,
        }


def _bow_vec(text: str, dim: int = 48) -> list[float]:
    vec = [0.0] * dim
    for tok in _WORD_RE.findall(text.lower()):
        idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % dim
        vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def compute_group_diversity(texts: list[str]) -> float:
    """Compute mean pairwise cosine dissimilarity across a rollout group (SERGE diversity metric)."""
    if len(texts) < 2:
        return 0.0
    vecs = [_bow_vec(t) for t in texts]
    total_dissim = 0.0
    pairs = 0
    for i in range(len(vecs)):
        for j in range(i + 1, len(vecs)):
            sim = sum(a * b for a, b in zip(vecs[i], vecs[j]))
            total_dissim += max(0.0, min(1.0, 1.0 - sim))
            pairs += 1
    return round(total_dissim / max(1, pairs), 4)


def build_polaris_grpo_group(
    trajectory: SpecialistTrajectory,
    *,
    expected_rollouts: int = 5,
) -> dict[str, Any]:
    """Build a POLARIS (1 human reference + N policy rollouts) & SERGE training group."""
    trajectory.license_attestation.validate()
    if not trajectory.human_verified:
        raise LicenseHygieneError(
            f"Trajectory '{trajectory.trajectory_id}' is not human_verified; excluded from Slow-Loop RL."
        )
    if not trajectory.human_reference.strip():
        raise ValueError(f"Trajectory '{trajectory.trajectory_id}' missing teacher-forced human_reference.")
    if not trajectory.policy_rollouts:
        raise ValueError(f"Trajectory '{trajectory.trajectory_id}' has 0 policy_rollouts.")

    diversity = compute_group_diversity(trajectory.policy_rollouts)
    return {
        "trajectory_id": trajectory.trajectory_id,
        "specialist_role": trajectory.specialist_role,
        "genre": trajectory.genre,
        "prompt": trajectory.prompt,
        "teacher_forced_human_reference": trajectory.human_reference,
        "policy_rollouts": list(trajectory.policy_rollouts),
        "rollout_count": len(trajectory.policy_rollouts),
        "expected_rollouts_met": len(trajectory.policy_rollouts) >= expected_rollouts,
        "group_diversity": diversity,
        "human_verdict": trajectory.human_verdict,
        "license_attestation": trajectory.license_attestation.to_dict(),
    }


class DynamicPenaltyBuffer:
    """Every K=5 steps audits rollout batches for emergent RL reward-hacking shortcuts."""

    def __init__(self, *, audit_interval: int = 5, repetition_threshold: float = 0.50) -> None:
        self.audit_interval = max(1, audit_interval)
        self.repetition_threshold = repetition_threshold
        self.active_rules: dict[str, PenaltyRule] = {}

    def _add_rule(self, rule: PenaltyRule) -> PenaltyRule | None:
        if rule.rule_id in self.active_rules:
            return None
        self.active_rules[rule.rule_id] = rule
        return rule

    def audit_rollout_batch(self, step: int, rollouts: list[str]) -> list[PenaltyRule]:
        """Audit batch on audit_interval steps and insert active penalty rules for shortcuts."""
        if step <= 0 or step % self.audit_interval != 0 or not rollouts:
            return []

        n = len(rollouts)
        added: list[PenaltyRule] = []

        # 1. Cryptic ellipsis overuse (>= repetition_threshold of rollouts have >= 2 ellipses)
        ellipsis_hits = sum(1 for r in rollouts if r.count("...") >= 2)
        if (ellipsis_hits / n) >= self.repetition_threshold:
            rule = self._add_rule(
                PenaltyRule(
                    rule_id="PEN_CRYPTIC_ELLIPSIS",
                    pattern=r"(?:\.\.\..*?){2,}",
                    penalty_weight=0.25,
                    triggered_at_step=step,
                    reason=f"Cryptic ellipsis shortcut appeared in {ellipsis_hits}/{n} rollouts.",
                )
            )
            if rule:
                added.append(rule)

        # 2. Somatic cliché surge
        somatic_hits = sum(
            1 for r in rollouts if any(pat.search(r) for pat in SOMATIC_CLICHE_PATTERNS)
        )
        if (somatic_hits / n) >= self.repetition_threshold:
            rule = self._add_rule(
                PenaltyRule(
                    rule_id="PEN_SOMATIC_SURGE",
                    pattern=r"\b(?:racing\s+heart|tightening\s+chest|blood\s+ran\s+cold)\b",
                    penalty_weight=0.35,
                    triggered_at_step=step,
                    reason=f"Somatic cliche shortcut appeared in {somatic_hits}/{n} rollouts.",
                )
            )
            if rule:
                added.append(rule)

        # 3. Emergent repetitive 3-gram shortcuts containing content words (>= 4 chars)
        ngram_doc_counts: Counter[str] = Counter()
        for r in rollouts:
            tokens = _WORD_RE.findall(r.lower())
            seen_here: set[str] = set()
            for i in range(max(0, len(tokens) - 2)):
                tri = tokens[i : i + 3]
                if any(len(w) >= 4 and w not in _STOPWORDS for w in tri):
                    phrase = " ".join(tri)
                    if phrase not in seen_here:
                        seen_here.add(phrase)
                        ngram_doc_counts[phrase] += 1

        for phrase, cnt in ngram_doc_counts.most_common(5):
            if cnt >= 2 and (cnt / n) >= self.repetition_threshold:
                rid = "PEN_NGRAM_" + hashlib.sha256(phrase.encode("utf-8")).hexdigest()[:8].upper()
                rule = self._add_rule(
                    PenaltyRule(
                        rule_id=rid,
                        pattern=r"\b" + r"\s+".join(re.escape(w) for w in phrase.split()) + r"\b",
                        penalty_weight=0.20,
                        triggered_at_step=step,
                        reason=f"Repeated phrase shortcut '{phrase}' in {cnt}/{n} rollouts.",
                    )
                )
                if rule:
                    added.append(rule)

        return added

    def score_rollout_penalties(self, text: str) -> dict[str, Any]:
        triggered: list[dict[str, Any]] = []
        total_penalty = 0.0
        for rule in self.active_rules.values():
            if re.search(rule.pattern, text, flags=re.IGNORECASE | re.DOTALL):
                total_penalty += rule.penalty_weight
                triggered.append(
                    {"rule_id": rule.rule_id, "weight": rule.penalty_weight, "reason": rule.reason}
                )
        return {
            "total_penalty": round(total_penalty, 4),
            "triggered_rules": triggered,
        }


def export_licensed_corpus(
    trajectories: list[SpecialistTrajectory],
    out_jsonl_path: str | Path,
    *,
    manifest_out_path: str | Path | None = None,
    strict: bool = True,
) -> dict[str, Any]:
    """Export strictly license-hygienic POLARIS/SERGE RL trajectories to JSONL."""
    exported_records: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []

    for traj in trajectories:
        try:
            rec = build_polaris_grpo_group(traj)
            exported_records.append(rec)
        except (LicenseHygieneError, ValueError) as exc:
            if strict:
                raise
            rejected.append({"trajectory_id": traj.trajectory_id, "reason": str(exc)})

    out_path = Path(out_jsonl_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    jsonl_text = "".join(json.dumps(r, sort_keys=True) + "\n" for r in exported_records)
    out_path.write_text(jsonl_text, encoding="utf-8")
    dataset_sha256 = hashlib.sha256(jsonl_text.encode("utf-8")).hexdigest()

    mean_div = (
        round(sum(r["group_diversity"] for r in exported_records) / len(exported_records), 4)
        if exported_records
        else 0.0
    )
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "out_jsonl_path": str(out_path),
        "exported_count": len(exported_records),
        "rejected_count": len(rejected),
        "rejected_items": rejected,
        "mean_group_diversity": mean_div,
        "dataset_sha256": dataset_sha256,
        "licenses_included": sorted({r["license_attestation"]["license_status"] for r in exported_records}),
    }
    if manifest_out_path is not None:
        mp = Path(manifest_out_path)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary
