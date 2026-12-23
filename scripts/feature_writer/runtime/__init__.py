"""Durable runtime orchestration (SQLite + Git state machine & tiered model router)."""

from .router import (
    AnthropicProvider,
    BaseProvider,
    BudgetExceededError,
    DecisionResponse,
    GeminiProvider,
    LLMResponse,
    MockProvider,
    ModelRouter,
    ModelTier,
    OllamaProvider,
    OpenAIProvider,
    PrefixCacheTracker,
    PromptPacket,
    default_tier_models_for_provider,
    estimate_feature_run,
    is_ollama_decision_model,
    load_dotenv_file,
    validate_prefix_stability,
)
from .store import ProjectStore, StoreError


def __getattr__(name: str):
    if name == "FeatureWorkflow":
        from .workflow import FeatureWorkflow
        return FeatureWorkflow
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "AnthropicProvider",
    "BaseProvider",
    "BudgetExceededError",
    "DecisionResponse",
    "FeatureWorkflow",
    "GeminiProvider",
    "LLMResponse",
    "MockProvider",
    "ModelRouter",
    "ModelTier",
    "OllamaProvider",
    "OpenAIProvider",
    "PrefixCacheTracker",
    "ProjectStore",
    "PromptPacket",
    "StoreError",
    "default_tier_models_for_provider",
    "estimate_feature_run",
    "is_ollama_decision_model",
    "load_dotenv_file",
    "validate_prefix_stability",
]
