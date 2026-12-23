"""Layer 4 Continual Learning & Scoped Revision (lazy exports avoid package import cycles)."""

from __future__ import annotations

import importlib

_EXPORTS = {
    "ACEPlaybookCurator": (".playbooks", "ACEPlaybookCurator"),
    "PlaybookBullet": (".playbooks", "PlaybookBullet"),
    "ALLOWED_TRAINING_LICENSES": (".corpus_export", "ALLOWED_TRAINING_LICENSES"),
    "DynamicPenaltyBuffer": (".corpus_export", "DynamicPenaltyBuffer"),
    "LicenseAttestation": (".corpus_export", "LicenseAttestation"),
    "LicenseHygieneError": (".corpus_export", "LicenseHygieneError"),
    "PenaltyRule": (".corpus_export", "PenaltyRule"),
    "SpecialistTrajectory": (".corpus_export", "SpecialistTrajectory"),
    "build_polaris_grpo_group": (".corpus_export", "build_polaris_grpo_group"),
    "compute_group_diversity": (".corpus_export", "compute_group_diversity"),
    "export_licensed_corpus": (".corpus_export", "export_licensed_corpus"),
    "FAILURE_CORRECTION_MIN_BITS": (".anchor_gate", "FAILURE_CORRECTION_MIN_BITS"),
    "SUCCESS_REINFORCEMENT_MIN_BITS": (".anchor_gate", "SUCCESS_REINFORCEMENT_MIN_BITS"),
    "AdmissionResult": (".anchor_gate", "AdmissionResult"),
    "CandidateLesson": (".anchor_gate", "CandidateLesson"),
    "compute_bit_shift": (".anchor_gate", "compute_bit_shift"),
    "evaluate_counterfactual_admission": (".anchor_gate", "evaluate_counterfactual_admission"),
    "is_generic_platitude": (".anchor_gate", "is_generic_platitude"),
    "localize_failure_steps": (".anchor_gate", "localize_failure_steps"),
    "MUTABLE_PREFIXES": (".evolver", "MUTABLE_PREFIXES"),
    "READ_ONLY_PREFIXES": (".evolver", "READ_ONLY_PREFIXES"),
    "EvidenceManifesto": (".evolver", "EvidenceManifesto"),
    "HarnessEvolver": (".evolver", "HarnessEvolver"),
    "VerifierFirewall": (".evolver", "VerifierFirewall"),
    "VerifierFirewallError": (".evolver", "VerifierFirewallError"),
    "FastRevisionEngine": (".fast_revision", "FastRevisionEngine"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name in _EXPORTS:
        mod_rel, attr = _EXPORTS[name]
        mod = importlib.import_module(mod_rel, __name__)
        return getattr(mod, attr)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
