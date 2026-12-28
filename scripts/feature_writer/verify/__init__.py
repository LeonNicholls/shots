"""Layer 3 Adversarial Verification Stack (Physics, Line-Producer, Continuity, Probes & Coverage)."""

from .audio_controls import (
    annotate_cue_sheet_delivery,
    format_gemini_tts_turn,
    sanitize_higgs_tagged_text,
    strip_audio_control_tags,
)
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
from .next_steps import build_next_steps_summary, format_next_steps_log
from .physics_linter import PhysicsLintReport, lint_screenplay_physics
from .season_audit import SeasonAuditFinding, SeasonAuditReport, run_whole_season_audit
from .gemini_tts import (
    assign_gemini_voices,
    build_gemini_tts_request,
    fetch_gemini_voice_library,
    load_gemini_voice_catalog,
    synthesize_line_gemini_tts,
)
from .table_read import assign_cloned_voices, load_voices_catalog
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
    "annotate_cue_sheet_delivery",
    "assign_cloned_voices",
    "assign_gemini_voices",
    "build_gemini_tts_request",
    "build_next_steps_summary",
    "fetch_gemini_voice_library",
    "format_gemini_tts_turn",
    "format_next_steps_log",
    "lint_screenplay_physics",
    "load_gemini_voice_catalog",
    "load_voices_catalog",
    "run_blind_speaker_verification",
    "run_subtext_and_tell_probe",
    "run_tension_probe",
    "run_whole_season_audit",
    "sanitize_higgs_tagged_text",
    "strip_audio_control_tags",
    "synthesize_line_gemini_tts",
    "triangulate_human_coverage",
]
