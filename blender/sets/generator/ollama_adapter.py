"""Multi-provider Ollama / Ollama Cloud adapter for Project Overlord (`blender/sets/generator/`).

Reuses the stdlib-only transport in `scripts/writer/ollama_client.py` so local RTX 4090 GPU
(`OLLAMA_HOST`), Ollama Cloud (`https://ollama.com` / `:cloud`), vision image encoding,
automatic `_NO_VISION_MODELS` fallback, and VRAM eviction (`keep_alive: 0`) share one client.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import importlib.util
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from typing import Any

from google.antigravity.types import BudgetConfig, StopReason

_REPO_ROOT = Path(__file__).resolve().parents[3]
_OLLAMA_CLIENT_PATH = _REPO_ROOT / "scripts" / "writer" / "ollama_client.py"
if "ollama_client" in sys.modules:
    _ollama_client_mod = sys.modules["ollama_client"]
else:
    _spec = importlib.util.spec_from_file_location("ollama_client", _OLLAMA_CLIENT_PATH)
    if _spec is None or _spec.loader is None:
        raise ImportError(f"Could not load ollama_client from {_OLLAMA_CLIENT_PATH}")
    _ollama_client_mod = importlib.util.module_from_spec(_spec)
    sys.modules["ollama_client"] = _ollama_client_mod
    _spec.loader.exec_module(_ollama_client_mod)

from ollama_client import (  # noqa: E402
    _NO_VISION_MODELS,
    DEFAULT_OLLAMA_CONTEXT_LENGTH,
    OLLAMA_CLOUD_OFF_PEAK_MODELS,
    OLLAMA_CLOUD_RATES_PER_1M,
    compact_ollama_messages,
    default_message_char_budget,
    encode_image_for_ollama,
    ensure_ollama_cloud_tag,
    is_ollama_cloud_model,
    is_ollama_level_think_model,
    lookup_ollama_cloud_rate,
    ollama_chat,
    ollama_chat_structured,
    ollama_chat_with_tools,
    parse_model_spec,
    resolve_ollama_endpoint,
    strip_ollama_cloud_suffix,
    unload_local_ollama_model,
)

DEFAULT_LOCAL_OVERLORD_PLANNER_MODEL = "muse-glimmer-1.5"
DEFAULT_LOCAL_OVERLORD_BUILDER_MODEL = "qwen4:35b-a3b-q4_K_M"
DEFAULT_LOCAL_OVERLORD_VISION_MODEL = "qwen4:35b-a3b-q4_K_M"
DEFAULT_LOCAL_OVERLORD_FAST_MODEL = "qwen4:35b-a3b-q4_K_M"

DEFAULT_CLOUD_OVERLORD_PLANNER_MODEL = "kimi-k3.1-pro:cloud"
DEFAULT_CLOUD_OVERLORD_BUILDER_MODEL = "mistral-large-4:cloud"
DEFAULT_CLOUD_OVERLORD_VISION_MODEL = "kimi-k3.1-pro:cloud"
DEFAULT_CLOUD_OVERLORD_FAST_MODEL = "deepseek-v4.1-flash:cloud"

DEFAULT_GEMINI_PLANNER_MODEL = "gemini-4-neon"
DEFAULT_GEMINI_BUILDER_MODEL = "gemini-helium"
DEFAULT_GEMINI_VISION_MODEL = "gemini-4-neon"
DEFAULT_GEMINI_FAST_MODEL = "gemini-helium"


def model_supports_vision(model_name: str | None) -> bool:
    """Returns False if this wire model previously rejected image inputs on HTTP 400."""
    if not model_name:
        return True
    norm = str(model_name).strip()
    if norm.lower().startswith("ollama:"):
        norm = norm.split(":", 1)[1].strip()
    wire = (
        strip_ollama_cloud_suffix(norm)
        if is_ollama_cloud_model(norm) and os.environ.get("OLLAMA_API_KEY")
        else norm
    )
    return norm not in _NO_VISION_MODELS and wire not in _NO_VISION_MODELS


def resolve_overlord_provider(explicit_provider: str | None = None) -> str:
    """Resolves high-level Overlord provider mode ('gemini', 'ollama', or 'ollama-cloud')."""
    raw = (
        (explicit_provider or "").strip().lower()
        or os.environ.get("OVERLORD_PROVIDER", "").strip().lower()
        or "auto"
    )
    if raw in ("gemini", "google"):
        return "gemini"
    if raw in ("ollama-cloud", "cloud"):
        return "ollama-cloud"
    if raw in ("ollama", "local", "ollama-local"):
        return "ollama"
    # "auto": preserve Gemini default when key present, else cloud if OLLAMA_API_KEY present
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return "gemini"
    if os.environ.get("OLLAMA_API_KEY", "").strip():
        return "ollama-cloud"
    return "gemini"


def _default_overlord_model(provider: str, role: str, *, force_cloud: bool) -> str:
    r = (role or "builder").strip().lower()
    if provider == "ollama":
        if force_cloud:
            defaults = {
                "planner": os.environ.get("OLLAMA_CLOUD_THINKING_MODEL") or DEFAULT_CLOUD_OVERLORD_PLANNER_MODEL,
                "builder": os.environ.get("OLLAMA_CLOUD_MODEL") or DEFAULT_CLOUD_OVERLORD_BUILDER_MODEL,
                "vision": os.environ.get("OLLAMA_CLOUD_VISION_MODEL") or DEFAULT_CLOUD_OVERLORD_VISION_MODEL,
                "fast": os.environ.get("OLLAMA_CLOUD_FAST_MODEL") or DEFAULT_CLOUD_OVERLORD_FAST_MODEL,
            }
            return ensure_ollama_cloud_tag(defaults.get(r, DEFAULT_CLOUD_OVERLORD_BUILDER_MODEL))
        local_fallback = os.environ.get("OLLAMA_LLM_MODEL") or DEFAULT_LOCAL_OVERLORD_BUILDER_MODEL
        defaults = {
            "planner": os.environ.get("OLLAMA_THINKING_MODEL") or DEFAULT_LOCAL_OVERLORD_PLANNER_MODEL or local_fallback,
            "builder": os.environ.get("OVERLORD_BUILDER_MODEL") or local_fallback,
            "vision": os.environ.get("OVERLORD_VISION_MODEL") or os.environ.get("OLLAMA_VISION_MODEL") or DEFAULT_LOCAL_OVERLORD_VISION_MODEL,
            "fast": os.environ.get("OLLAMA_FAST_MODEL") or DEFAULT_LOCAL_OVERLORD_FAST_MODEL or local_fallback,
        }
        # Only honor OVERLORD_* env if it isn't a Gemini model ID when provider == ollama
        chosen = defaults.get(r, local_fallback)
        if chosen.lower().startswith("gemini-"):
            if r == "vision":
                return DEFAULT_LOCAL_OVERLORD_VISION_MODEL
            if r == "planner":
                return DEFAULT_LOCAL_OVERLORD_PLANNER_MODEL
            return local_fallback
        return chosen

    # Gemini defaults
    if r == "builder":
        return os.environ.get(
            "OVERLORD_BUILDER_MODEL",
            os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_BUILDER_MODEL),
        )
    if r == "vision":
        return os.environ.get(
            "OVERLORD_VISION_MODEL",
            os.environ.get("GEMINI_THINKING_MODEL", os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_VISION_MODEL)),
        )
    if r == "fast":
        return os.environ.get(
            "GEMINI_FAST_MODEL",
            os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_FAST_MODEL),
        )
    return os.environ.get(
        "OVERLORD_PLANNER_MODEL",
        os.environ.get("GEMINI_THINKING_MODEL", os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_PLANNER_MODEL)),
    )


def _role_env_spec(role: str) -> str | None:
    r = (role or "builder").strip().lower()
    env_names = {
        "planner": ("OVERLORD_PLANNER_MODEL",),
        "builder": ("OVERLORD_BUILDER_MODEL",),
        "vision": ("OVERLORD_VISION_MODEL",),
        "fast": ("OVERLORD_FAST_MODEL",),
    }.get(r, ())
    for name in env_names:
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    return None


def resolve_overlord_model_target(
    role: str = "builder",
    *,
    provider: str | None = None,
    explicit_model: str | None = None,
) -> dict[str, Any]:
    """Resolves `{provider, model, is_cloud, mode}` for an Overlord role."""
    resolved_mode = resolve_overlord_provider(provider)
    spec = (explicit_model or "").strip() or _role_env_spec(role)
    parsed_prov, parsed_model, force_cloud = parse_model_spec(spec, default_provider=resolved_mode)

    if parsed_model:
        model_id = (
            ensure_ollama_cloud_tag(parsed_model)
            if (parsed_prov == "ollama" and (force_cloud or is_ollama_cloud_model(parsed_model)))
            else parsed_model
        )
    else:
        model_id = _default_overlord_model(parsed_prov, role, force_cloud=force_cloud)

    is_cloud = parsed_prov == "ollama" and (force_cloud or is_ollama_cloud_model(model_id))
    mode = "gemini" if parsed_prov == "gemini" else ("ollama-cloud" if is_cloud else "ollama")
    return {
        "provider": parsed_prov,
        "model": model_id,
        "is_cloud": is_cloud,
        "mode": mode,
    }


def collect_local_ollama_models(targets: list[dict[str, Any]]) -> list[str]:
    """Returns deduplicated local (non-cloud) Ollama model names across resolved targets."""
    seen: set[str] = set()
    out: list[str] = []
    for t in targets:
        if not isinstance(t, dict):
            continue
        if t.get("provider") == "ollama" and not t.get("is_cloud") and t.get("model"):
            m = str(t["model"]).strip()
            if m and not is_ollama_cloud_model(m) and m not in seen:
                seen.add(m)
                out.append(m)
    return out


def _normalize_local_model_id(model: str | None) -> str:
    """Normalizes a local model identifier by stripping whitespace and optional `ollama:` prefix."""
    raw = str(model or "").strip()
    if not raw:
        return ""
    return str(parse_model_spec(raw)[1] or "").strip()


def free_comfyui_vram(*, only_if_dirty: bool = True) -> bool:
    """Best-effort ComfyUI GPU VRAM flush (/free), optionally gated on in-process dirty flag."""
    try:
        gen_dir = str(Path(__file__).resolve().parent)
        if gen_dir not in sys.path:
            sys.path.insert(0, gen_dir)
        import comfyui_client

        if only_if_dirty:
            return bool(comfyui_client.free_vram_if_dirty())
        return bool(comfyui_client.free_vram())
    except Exception:
        return False


def free_local_ollama_models(
    models: list[str] | set[str] | None,
    *,
    exclude_model: str | None = None,
) -> list[str]:
    """Evicts each unique local Ollama model in `models` except `exclude_model` (`keep_alive: 0`)."""
    if not models:
        return []
    excluded = _normalize_local_model_id(exclude_model)
    seen: set[str] = set()
    evicted: list[str] = []
    for raw_m in models:
        norm_m = _normalize_local_model_id(raw_m)
        if not norm_m or norm_m in seen or (excluded and norm_m == excluded):
            continue
        seen.add(norm_m)
        if is_ollama_cloud_model(norm_m):
            continue
        try:
            if unload_local_ollama_model(norm_m):
                evicted.append(norm_m)
        except Exception:
            pass
    return evicted


def prepare_gpu_for_comfyui(local_ollama_models: list[str] | None = None) -> list[str]:
    """Frees local Ollama VRAM before queuing ComfyUI image/texture generation."""
    return free_local_ollama_models(local_ollama_models)


def prepare_gpu_for_blender(local_ollama_models: list[str] | None = None) -> list[str]:
    """Flushes dirty ComfyUI and local Ollama VRAM before GPU Blender EEVEE/Cycles renders."""
    free_comfyui_vram(only_if_dirty=True)
    return free_local_ollama_models(local_ollama_models)


def prepare_gpu_for_ollama(
    target_model: str,
    local_ollama_models: list[str] | None = None,
) -> list[str]:
    """Flushes dirty ComfyUI and other local Ollama models before running `target_model` on GPU."""
    if not target_model or is_ollama_cloud_model(target_model):
        return []
    free_comfyui_vram(only_if_dirty=True)
    return free_local_ollama_models(local_ollama_models, exclude_model=target_model)


def extract_text_and_images(contents: Any, *, max_edge: int = 1280) -> tuple[str, list[str]]:
    """Extracts concatenated prompt text and base64-encoded images from str or multimodal list."""
    if isinstance(contents, str):
        return contents, []
    if isinstance(contents, (bytes, bytearray)) or (
        hasattr(contents, "data") and isinstance(getattr(contents, "data"), (bytes, bytearray))
    ) or (hasattr(contents, "save") and hasattr(contents, "size")):
        return "", [encode_image_for_ollama(contents, max_edge=max_edge)]
    if isinstance(contents, (list, tuple)):
        text_parts: list[str] = []
        images: list[str] = []
        for item in contents:
            if item is None:
                continue
            if isinstance(item, str):
                text_parts.append(item)
            elif (
                isinstance(item, (bytes, bytearray, os.PathLike))
                or (hasattr(item, "data") and isinstance(getattr(item, "data"), (bytes, bytearray)))
                or (hasattr(item, "save") and hasattr(item, "size"))
            ):
                try:
                    images.append(encode_image_for_ollama(item, max_edge=max_edge))
                except Exception:
                    pass
            else:
                text_parts.append(str(item))
        return "\n\n".join(p for p in text_parts if p), images
    return str(contents or ""), []


@dataclass
class _OllamaUsage:
    prompt_token_count: int = 0
    candidates_token_count: int = 0
    thoughts_token_count: int = 0
    cached_content_token_count: int = 0
    total_token_count: int = 0
    service_tier: str = "local"


@dataclass
class _OllamaConversation:
    total_usage: _OllamaUsage = field(default_factory=_OllamaUsage)


@dataclass
class OllamaOverlordAgentConfig:
    """Configuration adapter matching the attributes RobustAgent expects from LocalAgentConfig."""

    model_name: str
    system_instructions: str = ""
    tools: list = field(default_factory=list)
    budget_config: BudgetConfig | None = None
    role: str = "builder"
    max_output_tokens: int = 16384
    provider: str = "ollama"
    is_cloud: bool = False
    model: Any = field(init=False)

    def __post_init__(self) -> None:
        clean = str(self.model_name or "").strip()
        if clean.lower().startswith("ollama:"):
            clean = clean.split(":", 1)[1].strip()
        self.model_name = clean
        self.is_cloud = is_ollama_cloud_model(clean)
        self.model = SimpleNamespace(name=clean)


class _OllamaOverlordResponse:
    """Async iterable response matching Google Antigravity ChatResponse."""

    def __init__(self, text: str, stop_reason: StopReason = StopReason.UNSPECIFIED) -> None:
        self._text = text
        self.stop_reason = stop_reason
        self._yielded = False

    def __aiter__(self):
        self._yielded = False
        return self

    async def __anext__(self) -> str:
        if self._yielded or not self._text:
            raise StopAsyncIteration
        self._yielded = True
        return self._text


class OllamaOverlordAgent:
    """Async agent driving Project Overlord tool loops via local 4090 Ollama or Ollama Cloud."""

    def __init__(self, config: OllamaOverlordAgentConfig) -> None:
        self.config = config
        self.conversation = _OllamaConversation(
            total_usage=_OllamaUsage(service_tier="ollama-cloud" if config.is_cloud else "local")
        )
        sys_text = (
            config.system_instructions.text
            if hasattr(config.system_instructions, "text")
            else str(config.system_instructions or "")
        )
        self._messages: list[dict[str, Any]] = (
            [{"role": "system", "content": sys_text}] if sys_text else []
        )
        self._model_calls = 0
        self._tool_calls = 0

    async def __aenter__(self) -> "OllamaOverlordAgent":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    async def chat(self, contents: Any) -> _OllamaOverlordResponse:
        img_max_edge = 1280 if self.config.is_cloud else 768
        text_prompt, encoded_images = extract_text_and_images(contents, max_edge=img_max_edge)
        user_msg: dict[str, Any] = {"role": "user", "content": text_prompt}
        if encoded_images and model_supports_vision(self.config.model_name):
            user_msg["images"] = encoded_images
        self._messages.append(user_msg)

        think_env = (os.environ.get("OLLAMA_OVERLORD_THINK") or "").strip().lower()
        think_val: bool | str = True if think_env in ("1", "true", "yes", "on") else False

        try:
            max_rounds = max(4, int((os.environ.get("OLLAMA_OVERLORD_MAX_TOOL_ROUNDS") or "24").strip()))
        except ValueError:
            max_rounds = 24

        if not self.config.is_cloud:
            free_comfyui_vram(only_if_dirty=True)

        compact_ollama_messages(
            self._messages, max_chars=default_message_char_budget(self.config.model_name)
        )

        res = await asyncio.to_thread(
            ollama_chat_with_tools,
            self.config.model_name,
            self._messages,
            self.config.tools or [],
            max_tool_rounds=max_rounds,
            think=think_val,
            max_output_tokens=self.config.max_output_tokens,
            budget_config=self.config.budget_config,
            cumulative_calls=self._model_calls,
            cumulative_tool_calls=self._tool_calls,
            cumulative_tokens=self.conversation.total_usage.total_token_count,
            wrapup_nudge=(
                "Only 2 tool rounds remain in this turn. Stop inspecting or making single-line patches: "
                "apply any final edit now, then immediately call run_blender() and render_viewport() "
                "before this turn ends."
            ),
            no_tool_call_nudge=(
                "You called 0 tools in your last reply. Do NOT narrate fixes in plain text or emit "
                "[PHASE_COMPLETE] without running tools. Invoke patch_blender_script/write_blender_script, "
                "run_blender, and render_viewport via actual tool calls right now."
            ),
        )

        self._model_calls = int(res.get("model_calls") or self._model_calls)
        self._tool_calls = int(res.get("tool_calls") or self._tool_calls)

        usage_res = res.get("usage") or {}
        u = self.conversation.total_usage
        u.prompt_token_count += int(usage_res.get("input_tokens") or 0)
        u.candidates_token_count += int(usage_res.get("output_tokens") or 0)
        u.thoughts_token_count += int(usage_res.get("thoughts_tokens") or 0)
        u.cached_content_token_count += int(usage_res.get("cached_tokens") or 0)
        u.total_token_count = u.prompt_token_count + u.candidates_token_count + u.thoughts_token_count
        u.service_tier = "ollama-cloud" if usage_res.get("is_cloud", self.config.is_cloud) else "local"

        stop_reason = res.get("stop_reason") or StopReason.UNSPECIFIED
        return _OllamaOverlordResponse(str(res.get("text") or ""), stop_reason=stop_reason)


__all__ = [
    "DEFAULT_CLOUD_OVERLORD_BUILDER_MODEL",
    "DEFAULT_CLOUD_OVERLORD_FAST_MODEL",
    "DEFAULT_CLOUD_OVERLORD_PLANNER_MODEL",
    "DEFAULT_CLOUD_OVERLORD_VISION_MODEL",
    "DEFAULT_GEMINI_BUILDER_MODEL",
    "DEFAULT_GEMINI_FAST_MODEL",
    "DEFAULT_GEMINI_PLANNER_MODEL",
    "DEFAULT_GEMINI_VISION_MODEL",
    "DEFAULT_LOCAL_OVERLORD_BUILDER_MODEL",
    "DEFAULT_LOCAL_OVERLORD_FAST_MODEL",
    "DEFAULT_LOCAL_OVERLORD_PLANNER_MODEL",
    "DEFAULT_LOCAL_OVERLORD_VISION_MODEL",
    "DEFAULT_OLLAMA_CONTEXT_LENGTH",
    "OLLAMA_CLOUD_OFF_PEAK_MODELS",
    "OLLAMA_CLOUD_RATES_PER_1M",
    "OllamaOverlordAgent",
    "OllamaOverlordAgentConfig",
    "collect_local_ollama_models",
    "encode_image_for_ollama",
    "extract_text_and_images",
    "free_comfyui_vram",
    "free_local_ollama_models",
    "is_ollama_cloud_model",
    "is_ollama_level_think_model",
    "lookup_ollama_cloud_rate",
    "model_supports_vision",
    "ollama_chat",
    "ollama_chat_structured",
    "prepare_gpu_for_blender",
    "prepare_gpu_for_comfyui",
    "prepare_gpu_for_ollama",
    "resolve_ollama_endpoint",
    "resolve_overlord_model_target",
    "resolve_overlord_provider",
    "unload_local_ollama_model",
]
