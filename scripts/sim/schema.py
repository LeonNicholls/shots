"""SIM schema, serialization, validation, prompt rendering, and prune detection."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SIM_SCHEMA_VERSION = 1
VALID_STATUSES = ("active", "revised", "superseded", "pruned", "failed_attempt")
VALID_VERDICTS = ("improved", "regressed", "neutral", "inconclusive", "historical")
SOFT_RENDER_BUDGET_BYTES = 24_576

_BRACKET_CODE_RE = re.compile(r"\[([A-Z][A-Z0-9_]{2,})\]")
_TOKEN_CODE_RE = re.compile(r"\b([A-Z][A-Z0-9_]{2,}_(?:WARNING|ERROR|OK|FAIL))\b")


def extract_diagnostic_codes(items: list[str] | None) -> list[str]:
    """Extract structured diagnostic codes from diagnostic messages without prose scraping."""
    if not items:
        return []
    seen: set[str] = set()
    codes: list[str] = []
    for raw in items:
        text = str(raw or "")
        for m in _BRACKET_CODE_RE.finditer(text):
            code = f"[{m.group(1)}]"
            if code not in seen:
                seen.add(code)
                codes.append(code)
        for m in _TOKEN_CODE_RE.finditer(text):
            code = m.group(1)
            if code not in seen:
                seen.add(code)
                codes.append(code)
    return codes


@dataclass
class Provenance:
    """Evaluation context and model provenance for a SIM entry."""

    timestamp: str
    models: dict[str, str]
    benchmark: str
    thinking_levels: dict[str, str] = field(default_factory=dict)
    paired_runs: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "models": dict(self.models),
            "benchmark": self.benchmark,
            "thinking_levels": dict(self.thinking_levels),
            "paired_runs": int(self.paired_runs),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Provenance":
        return cls(
            timestamp=str(data.get("timestamp") or ""),
            models=dict(data.get("models") or {}),
            benchmark=str(data.get("benchmark") or ""),
            thinking_levels=dict(data.get("thinking_levels") or {}),
            paired_runs=int(data.get("paired_runs") or 1),
        )


@dataclass
class ObservedOutcome:
    """Measured outcome and regression details for a SIM edit."""

    verdict: str
    baseline_eval: str | None = None
    candidate_eval: str | None = None
    metric_deltas: dict[str, str | int | float] = field(default_factory=dict)
    regressions: list[str] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "baseline_eval": self.baseline_eval,
            "candidate_eval": self.candidate_eval,
            "metric_deltas": dict(self.metric_deltas),
            "regressions": list(self.regressions),
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ObservedOutcome":
        return cls(
            verdict=str(data.get("verdict") or "inconclusive"),
            baseline_eval=data.get("baseline_eval"),
            candidate_eval=data.get("candidate_eval"),
            metric_deltas=dict(data.get("metric_deltas") or {}),
            regressions=[str(r) for r in (data.get("regressions") or [])],
            notes=str(data.get("notes") or ""),
        )


@dataclass
class SimEntry:
    """Single recorded harness modification and its predicted vs. observed outcome."""

    entry_id: str
    status: str
    target_files: list[str]
    modification: str
    rationale: str
    predicted_outcome: str
    observed_outcome: ObservedOutcome
    provenance: Provenance
    git_commit: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "status": self.status,
            "target_files": list(self.target_files),
            "git_commit": self.git_commit,
            "modification": self.modification,
            "rationale": self.rationale,
            "predicted_outcome": self.predicted_outcome,
            "observed_outcome": self.observed_outcome.to_dict(),
            "provenance": self.provenance.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SimEntry":
        return cls(
            entry_id=str(data.get("entry_id") or ""),
            status=str(data.get("status") or "active"),
            target_files=[str(f) for f in (data.get("target_files") or [])],
            git_commit=str(data.get("git_commit") or ""),
            modification=str(data.get("modification") or ""),
            rationale=str(data.get("rationale") or ""),
            predicted_outcome=str(data.get("predicted_outcome") or ""),
            observed_outcome=ObservedOutcome.from_dict(data.get("observed_outcome") or {}),
            provenance=Provenance.from_dict(data.get("provenance") or {}),
        )


@dataclass
class ProblemGroup:
    """Root-cause group aggregating related harness edit history."""

    problem_id: str
    diagnostic_codes: list[str]
    symptom: str
    entries: list[SimEntry] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "problem_id": self.problem_id,
            "diagnostic_codes": list(self.diagnostic_codes),
            "symptom": self.symptom,
            "entries": [e.to_dict() for e in self.entries],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProblemGroup":
        return cls(
            problem_id=str(data.get("problem_id") or ""),
            diagnostic_codes=[str(c) for c in (data.get("diagnostic_codes") or [])],
            symptom=str(data.get("symptom") or ""),
            entries=[SimEntry.from_dict(e) for e in (data.get("entries") or [])],
        )


@dataclass
class SimMemory:
    """Root Self-Improvement Memory document for a harness."""

    schema_version: int
    harness: str
    harness_files: list[str]
    problems: list[ProblemGroup] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": int(self.schema_version),
            "harness": self.harness,
            "harness_files": list(self.harness_files),
            "problems": [p.to_dict() for p in self.problems],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SimMemory":
        return cls(
            schema_version=int(data.get("schema_version") or 0),
            harness=str(data.get("harness") or ""),
            harness_files=[str(f) for f in (data.get("harness_files") or [])],
            problems=[ProblemGroup.from_dict(p) for p in (data.get("problems") or [])],
        )


def load_sim(path: str | Path) -> SimMemory:
    """Load a SimMemory JSON file from disk."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return SimMemory.from_dict(data)


def save_sim(sim: SimMemory, path: str | Path) -> None:
    """Persist a SimMemory document as formatted JSON with trailing newline."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        json.dump(sim.to_dict(), f, indent=2)
        f.write("\n")


def render_for_prompt(sim: SimMemory, *, include_failed: bool = True) -> str:
    """Render the complete, untruncated SIM record as Markdown for system/proposer prompts."""
    lines: list[str] = [
        f"# Self-Improvement Memory (SIM) — Harness: `{sim.harness}`",
        "",
    ]
    if sim.harness_files:
        lines.append("**Harness Files:** " + ", ".join(f"`{f}`" for f in sim.harness_files))
        lines.append("")

    if not sim.problems:
        lines.append("_No problem groups recorded yet._")
        return "\n".join(lines).strip() + "\n"

    for group in sim.problems:
        codes = ", ".join(f"`{c}`" for c in group.diagnostic_codes) or "_none_"
        lines.append(f"## Problem: `{group.problem_id}`")
        lines.append(f"- **Diagnostic Codes:** {codes}")
        lines.append(f"- **Symptom:** {group.symptom}")
        lines.append("")
        entries = group.entries if include_failed else [e for e in group.entries if e.status != "failed_attempt"]
        if not entries:
            lines.append("_No matching entries._")
            lines.append("")
            continue
        for entry in entries:
            targets = ", ".join(f"`{t}`" for t in entry.target_files) or "_unspecified_"
            commit_note = f" | **Commit:** `{entry.git_commit}`" if entry.git_commit else ""
            lines.append(f"### `{entry.entry_id}` [{entry.status.upper()}]{commit_note}")
            lines.append(f"- **Targets:** {targets}")
            lines.append(f"- **Modification:** {entry.modification}")
            lines.append(f"- **Rationale:** {entry.rationale}")
            lines.append(f"- **Predicted Outcome:** {entry.predicted_outcome}")
            obs = entry.observed_outcome
            deltas_str = ", ".join(f"{k}={v}" for k, v in obs.metric_deltas.items()) or "none"
            regs_str = ", ".join(obs.regressions) if obs.regressions else "none"
            lines.append(f"- **Observed Outcome ({obs.verdict}):** deltas=[{deltas_str}] | regressions=[{regs_str}]")
            if obs.baseline_eval or obs.candidate_eval:
                lines.append(f"  - Evals: baseline=`{obs.baseline_eval}` -> candidate=`{obs.candidate_eval}`")
            if obs.notes:
                lines.append(f"  - Notes: {obs.notes}")
            prov = entry.provenance
            models_str = ", ".join(f"{k}={v}" for k, v in prov.models.items()) or "unspecified"
            lines.append(
                f"- **Provenance:** benchmark=`{prov.benchmark}` | models=[{models_str}]"
                f" | paired_runs={prov.paired_runs} | ts={prov.timestamp}"
            )
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def validate_sim(sim: SimMemory) -> tuple[list[str], list[str]]:
    """Validate SimMemory integrity and prompt size budget, returning (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []

    if sim.schema_version != SIM_SCHEMA_VERSION:
        errors.append(f"Unsupported schema_version: {sim.schema_version} (expected {SIM_SCHEMA_VERSION})")
    if not sim.harness.strip():
        errors.append("Missing required top-level 'harness' identifier")

    seen_problems: set[str] = set()
    seen_entries: set[str] = set()

    for p in sim.problems:
        if not p.problem_id.strip():
            errors.append("Encountered ProblemGroup with empty problem_id")
        elif p.problem_id in seen_problems:
            errors.append(f"Duplicate problem_id: '{p.problem_id}'")
        seen_problems.add(p.problem_id)

        for e in p.entries:
            if not e.entry_id.strip():
                errors.append(f"Problem '{p.problem_id}' contains entry with empty entry_id")
            elif e.entry_id in seen_entries:
                errors.append(f"Duplicate entry_id: '{e.entry_id}'")
            seen_entries.add(e.entry_id)

            if e.status not in VALID_STATUSES:
                errors.append(f"Entry '{e.entry_id}' has invalid status '{e.status}' (valid: {VALID_STATUSES})")
            if e.observed_outcome.verdict not in VALID_VERDICTS:
                errors.append(
                    f"Entry '{e.entry_id}' has invalid verdict '{e.observed_outcome.verdict}' (valid: {VALID_VERDICTS})"
                )
            if not e.modification.strip():
                errors.append(f"Entry '{e.entry_id}' has empty modification")
            if not e.rationale.strip():
                errors.append(f"Entry '{e.entry_id}' has empty rationale")
            if not e.predicted_outcome.strip():
                errors.append(f"Entry '{e.entry_id}' has empty predicted_outcome")

    rendered_bytes = len(render_for_prompt(sim).encode("utf-8"))
    if rendered_bytes > SOFT_RENDER_BUDGET_BYTES:
        warnings.append(
            f"Rendered SIM size ({rendered_bytes} bytes) exceeds soft prompt budget "
            f"({SOFT_RENDER_BUDGET_BYTES} bytes); consider compacting superseded/pruned entries."
        )

    return errors, warnings


def find_prune_candidates(sim: SimMemory, current_models: dict[str, str]) -> list[dict[str, Any]]:
    """Return active entries whose provenance models differ from current_models (cross-model prune candidates)."""
    candidates: list[dict[str, Any]] = []
    if not current_models:
        return candidates

    for group in sim.problems:
        for entry in group.entries:
            if entry.status != "active":
                continue
            recorded = entry.provenance.models or {}
            if not recorded:
                continue
            mismatches: list[str] = []
            for role, cur_model in current_models.items():
                rec_model = recorded.get(role)
                if rec_model and cur_model and rec_model != cur_model:
                    mismatches.append(f"{role}: {rec_model} -> {cur_model}")
            if mismatches:
                candidates.append(
                    {
                        "problem_id": group.problem_id,
                        "entry_id": entry.entry_id,
                        "target_files": list(entry.target_files),
                        "recorded_models": dict(recorded),
                        "current_models": dict(current_models),
                        "mismatches": mismatches,
                        "modification": entry.modification,
                        "rationale": entry.rationale,
                    }
                )
    return candidates
