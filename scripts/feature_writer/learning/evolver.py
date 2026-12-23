"""Offline Harness Evolver guarded by a strict Read-Only Verifier Firewall & SIM ledger."""

from __future__ import annotations

import posixpath
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.sim.schema import (  # noqa: E402
    SIM_SCHEMA_VERSION,
    ObservedOutcome,
    ProblemGroup,
    Provenance,
    SimEntry,
    SimMemory,
    load_sim,
    save_sim,
    validate_sim,
)


class VerifierFirewallError(PermissionError):
    """Raised when an autonomous harness edit attempts to touch read-only verifiers or evals."""


READ_ONLY_PREFIXES: tuple[str, ...] = (
    "verify/",
    "evals/",
    "tests/",
    "learning/evolver.py",
    "learning/anchor_gate.py",
    "learning/corpus_export.py",
)

MUTABLE_PREFIXES: tuple[str, ...] = (
    "engine/",
    "learning/playbooks/",
)


class VerifierFirewall:
    """Enforces read-only protection on verifiers, eval suites, and firewall code itself."""

    @staticmethod
    def normalize_rel_path(raw_path: str) -> str:
        p = raw_path.strip().replace("\\", "/")
        if not p or p.startswith("/") or (len(p) > 1 and p[1] == ":"):
            raise VerifierFirewallError(f"Absolute paths forbidden across VerifierFirewall: {raw_path!r}")
        norm = posixpath.normpath(p)
        if norm in {".", ".."} or norm.startswith("../"):
            raise VerifierFirewallError(f"Path traversal forbidden across VerifierFirewall: {raw_path!r}")
        return norm

    @classmethod
    def assert_patch_allowed(cls, target_files: list[str]) -> list[str]:
        if not target_files:
            raise VerifierFirewallError("target_files cannot be empty.")
        normalized: list[str] = []
        for raw in target_files:
            norm = cls.normalize_rel_path(raw)
            for ro in READ_ONLY_PREFIXES:
                if norm == ro.rstrip("/") or norm.startswith(ro):
                    raise VerifierFirewallError(
                        f"Read-Only Verifier Firewall blocked modification of '{norm}' (protected prefix '{ro}')."
                    )
            if not any(norm.startswith(m) for m in MUTABLE_PREFIXES):
                raise VerifierFirewallError(
                    f"Target '{norm}' is outside mutable harness workspace {MUTABLE_PREFIXES}."
                )
            normalized.append(norm)
        return normalized


@dataclass
class EvidenceManifesto:
    manifesto_id: str
    problem_id: str
    diagnostic_codes: list[str]
    failure_trace_ids: list[str]
    inferred_root_cause: str
    target_files: list[str]
    proposed_modification: str
    predicted_outcome: str
    predicted_regression_risks: str

    def validate(self) -> None:
        if not self.failure_trace_ids:
            raise ValueError("EvidenceManifesto requires at least one failure_trace_id.")
        if not self.inferred_root_cause.strip():
            raise ValueError("EvidenceManifesto requires inferred_root_cause.")
        if not self.proposed_modification.strip():
            raise ValueError("EvidenceManifesto requires proposed_modification.")
        if not self.predicted_outcome.strip():
            raise ValueError("EvidenceManifesto requires predicted_outcome.")
        if not self.predicted_regression_risks.strip():
            raise ValueError("EvidenceManifesto requires falsifiable predicted_regression_risks.")
        if not self.diagnostic_codes:
            raise ValueError("EvidenceManifesto requires at least one diagnostic code.")


class HarnessEvolver:
    """Evaluates evidence-backed harness edits against held-out guard metrics and records to SIM."""

    def __init__(self, sim_memory_path: str | Path) -> None:
        self.sim_path = Path(sim_memory_path)

    def _load_or_init_sim(self) -> SimMemory:
        if self.sim_path.exists():
            return load_sim(self.sim_path)
        return SimMemory(
            schema_version=SIM_SCHEMA_VERSION,
            harness="feature_writer",
            harness_files=["engine/architect.py", "engine/actor_sandbox.py", "engine/writer_agent.py"],
            problems=[],
        )

    def evaluate_and_record_proposal(
        self,
        manifesto: EvidenceManifesto,
        baseline_metrics: dict[str, float],
        candidate_metrics: dict[str, float],
        *,
        primary_metric: str,
        guard_metrics: tuple[str, ...] = (
            "tension_entropy",
            "voice_differentiability",
            "producibility_pass_rate",
        ),
        regression_tolerance: float = 0.01,
        models: dict[str, str] | None = None,
        benchmark: str = "golden_held_out",
    ) -> dict[str, Any]:
        """Validate manifesto + firewall, check Pareto non-regression, and persist SIM entry."""
        manifesto.validate()
        normalized_targets = VerifierFirewall.assert_patch_allowed(manifesto.target_files)

        base_primary = float(baseline_metrics.get(primary_metric, 0.0))
        cand_primary = float(candidate_metrics.get(primary_metric, 0.0))
        primary_improved = cand_primary > base_primary

        regressions: list[str] = []
        deltas: dict[str, str | int | float] = {
            primary_metric: round(cand_primary - base_primary, 4),
        }
        for gm in guard_metrics:
            if gm in baseline_metrics or gm in candidate_metrics:
                bv = float(baseline_metrics.get(gm, 0.0))
                cv = float(candidate_metrics.get(gm, 0.0))
                deltas[gm] = round(cv - bv, 4)
                if cv < (bv - regression_tolerance):
                    regressions.append(f"{gm}: {bv:.3f} -> {cv:.3f}")

        accepted = primary_improved and not regressions
        if regressions:
            verdict = "regressed"
        elif primary_improved:
            verdict = "improved"
        else:
            verdict = "neutral"

        sim = self._load_or_init_sim()
        group = next((p for p in sim.problems if p.problem_id == manifesto.problem_id), None)
        if group is None:
            group = ProblemGroup(
                problem_id=manifesto.problem_id,
                diagnostic_codes=list(manifesto.diagnostic_codes),
                symptom=manifesto.inferred_root_cause,
                entries=[],
            )
            sim.problems.append(group)

        existing_ids = {e.entry_id for p in sim.problems for e in p.entries}
        entry_id = manifesto.manifesto_id
        suffix = 1
        while entry_id in existing_ids:
            suffix += 1
            entry_id = f"{manifesto.manifesto_id}_{suffix}"

        entry = SimEntry(
            entry_id=entry_id,
            status="active" if accepted else "failed_attempt",
            target_files=normalized_targets,
            modification=manifesto.proposed_modification,
            rationale=f"Root cause ({', '.join(manifesto.failure_trace_ids)}): {manifesto.inferred_root_cause}",
            predicted_outcome=f"{manifesto.predicted_outcome} | Risks: {manifesto.predicted_regression_risks}",
            observed_outcome=ObservedOutcome(
                verdict=verdict,
                metric_deltas=deltas,
                regressions=regressions,
                notes=f"primary={primary_metric}; accepted={accepted}",
            ),
            provenance=Provenance(
                timestamp=datetime.now(timezone.utc).isoformat(),
                models=dict(models or {"evolver": "offline_pareto"}),
                benchmark=benchmark,
            ),
        )
        group.entries.append(entry)
        errors, _ = validate_sim(sim)
        if errors:
            raise ValueError(f"Generated invalid SIM record: {errors}")
        save_sim(sim, self.sim_path)

        return {
            "accepted": accepted,
            "verdict": verdict,
            "entry_id": entry_id,
            "metric_deltas": deltas,
            "regressions": regressions,
            "sim_path": str(self.sim_path),
        }
