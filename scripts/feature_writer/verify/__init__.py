"""Layer 3 Adversarial Verification Stack (Physics, Line-Producer, Continuity, Probes & Coverage)."""

from .continuity_audit import CONSTORY_CATEGORIES, ContinuityAuditReport, ContinuityAuditor, ContinuityDefect
from .coverage_panel import (
    STUDIO_VERDICTS,
    VERDICT_RANK,
    CoverageMemo,
    CrossFamilyCoveragePanel,
    CrossFamilyViolationError,
    PairwiseComparisonResult,
)
from .human_coverage import HumanCoverageReport, HumanDefect, triangulate_human_coverage
from .line_producer import LineProducerReport, SceneBreakdown, analyze_producibility
from .physics_linter import PhysicsLintReport, lint_screenplay_physics
from .season_audit import SeasonAuditFinding, SeasonAuditReport, run_whole_season_audit
from .tension_probe import SequenceEntropyPoint, TensionCurveReport, run_tension_probe
from .voice_subtext_probe import (
    SpeakerVerificationResult,
    VoiceSubtextReport,
    run_blind_speaker_verification,
    run_subtext_and_tell_probe,
)

__all__ = [
    "CONSTORY_CATEGORIES",
    "ContinuityAuditReport",
    "ContinuityAuditor",
    "ContinuityDefect",
    "CoverageMemo",
    "CrossFamilyCoveragePanel",
    "CrossFamilyViolationError",
    "HumanCoverageReport",
    "HumanDefect",
    "LineProducerReport",
    "PairwiseComparisonResult",
    "PhysicsLintReport",
    "STUDIO_VERDICTS",
    "SceneBreakdown",
    "SeasonAuditFinding",
    "SeasonAuditReport",
    "SequenceEntropyPoint",
    "SpeakerVerificationResult",
    "TensionCurveReport",
    "VERDICT_RANK",
    "VoiceSubtextReport",
    "analyze_producibility",
    "lint_screenplay_physics",
    "run_blind_speaker_verification",
    "run_subtext_and_tell_probe",
    "run_tension_probe",
    "run_whole_season_audit",
    "triangulate_human_coverage",
]
