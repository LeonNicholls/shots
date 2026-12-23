"""Phase 2 dual-mode multi-agent writing engine (Phase A Architect + Phase B Sandbox)."""

from .actor_sandbox import CharacterActorSandbox, StallCounter, build_actor_context
from .architect import ArchitectureValidationError, ShowrunnerArchitect
from .fork_search import AUTHORIAL_PRIORS, ForkSearchEngine
from .schemas import BeatCard, ForkCandidate, ImprovBeat, ImprovTranscript, SequencePlan
from .state_updater import StateUpdaterAgent
from .writer_agent import SOMATIC_CLICHE_PATTERNS, ScreenplayWriterAgent

__all__ = [
    "AUTHORIAL_PRIORS",
    "ArchitectureValidationError",
    "BeatCard",
    "CharacterActorSandbox",
    "ForkCandidate",
    "ForkSearchEngine",
    "ImprovBeat",
    "ImprovTranscript",
    "SOMATIC_CLICHE_PATTERNS",
    "ScreenplayWriterAgent",
    "SequencePlan",
    "ShowrunnerArchitect",
    "StallCounter",
    "StateUpdaterAgent",
    "build_actor_context",
]
