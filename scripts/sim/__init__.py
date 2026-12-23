"""Shared Self-Improvement Memory (SIM) package (Python stdlib only)."""

from .schema import (
    SIM_SCHEMA_VERSION,
    VALID_STATUSES,
    VALID_VERDICTS,
    SOFT_RENDER_BUDGET_BYTES,
    Provenance,
    ObservedOutcome,
    SimEntry,
    ProblemGroup,
    SimMemory,
    load_sim,
    save_sim,
    validate_sim,
    render_for_prompt,
    find_prune_candidates,
    extract_diagnostic_codes,
)
from .compare import (
    load_eval_report,
    normalize_eval_summary,
    diff_eval_reports,
)

__all__ = [
    "SIM_SCHEMA_VERSION",
    "VALID_STATUSES",
    "VALID_VERDICTS",
    "SOFT_RENDER_BUDGET_BYTES",
    "Provenance",
    "ObservedOutcome",
    "SimEntry",
    "ProblemGroup",
    "SimMemory",
    "load_sim",
    "save_sim",
    "validate_sim",
    "render_for_prompt",
    "find_prune_candidates",
    "extract_diagnostic_codes",
    "load_eval_report",
    "normalize_eval_summary",
    "diff_eval_reports",
]
