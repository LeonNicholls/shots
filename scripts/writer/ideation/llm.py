"""Thin LLM client wrapper for the ideation pipeline.

- Creative prose (pitches) runs directly via google-genai async `generate_content`
  on `GEMINI_THINKING_MODEL` (with automatic failover to `GEMINI_MODEL` on sustained
  503/429 capacity spikes) — avoiding coding-agent harness subprocess overhead.
- Structured conversion / triage / tagging uses google-genai with a response
  schema on the workhorse `GEMINI_MODEL`.
- Embeddings use google-genai `embed_content`.

All network calls retry transient failures with exponential backoff + jitter.
Tests replace this module's functions with fakes; nothing else calls the network.
"""

import asyncio
import hashlib
import os
import random
import sys
import threading
import time
from typing import Any, Callable, TypeVar

from pydantic import BaseModel

from storage import WRITER_DIR

if WRITER_DIR not in sys.path:
    sys.path.append(WRITER_DIR)

from ollama_client import (
    ollama_chat,
    ollama_chat_structured,
    ollama_embed,
    parse_model_spec,
    resolve_writer_model_target,
)

EMBEDDING_MODEL = os.environ.get("IDEATION_EMBEDDING_MODEL", "gemini-embedding-001")
EMBEDDING_DIM = 256
MAX_PROSE_OUTPUT_TOKENS = 65536
PROSE_HTTP_TIMEOUT_MS = 180_000
TRANSIENT_HTTP_CODES = {408, 429, 500, 502, 503, 504}
_NO_THINKING_LEVEL_MODELS: set[str] = set()

T = TypeVar("T")
ModelT = TypeVar("ModelT", bound=BaseModel)

_client = None
_client_lock = threading.Lock()
_models_built = False

_runtime_config: dict[str, str | None] = {
    "provider": None,
    "thinking_model": None,
    "workhorse_model": None,
    "fast_model": None,
    "embedding_model": None,
}


def configure_models(
    *,
    provider: str | None = None,
    thinking_model: str | None = None,
    workhorse_model: str | None = None,
    fast_model: str | None = None,
    embedding_model: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Configures process-wide ideation provider/model overrides."""
    _runtime_config["provider"] = provider.strip() if isinstance(provider, str) and provider.strip() else None
    _runtime_config["thinking_model"] = (
        thinking_model.strip() if isinstance(thinking_model, str) and thinking_model.strip() else None
    )
    _runtime_config["workhorse_model"] = (
        workhorse_model.strip() if isinstance(workhorse_model, str) and workhorse_model.strip() else None
    )
    _runtime_config["fast_model"] = (
        fast_model.strip()
        if isinstance(fast_model, str) and fast_model.strip()
        else _runtime_config["workhorse_model"]
    )
    _runtime_config["embedding_model"] = (
        embedding_model.strip() if isinstance(embedding_model, str) and embedding_model.strip() else None
    )
    return {
        "thinking": resolve_thinking_target(),
        "workhorse": resolve_workhorse_target(),
        "fast": resolve_fast_target(),
        "embedding": resolve_embedding_target(),
    }


def reset_runtime_models() -> None:
    """Resets ideation model overrides back to env/default resolution (used in tests)."""
    for k in _runtime_config:
        _runtime_config[k] = None


def _active_provider_default() -> str | None:
    return _runtime_config["provider"] or os.environ.get("WRITER_LLM_PROVIDER") or os.environ.get("DIRECTOR_LLM_PROVIDER")


def resolve_fast_target(explicit_spec: str | None = None) -> dict[str, Any]:
    return resolve_writer_model_target(
        "fast",
        provider=_active_provider_default(),
        model_spec=explicit_spec or _runtime_config["fast_model"],
    )


def resolve_workhorse_target(explicit_spec: str | None = None) -> dict[str, Any]:
    return resolve_writer_model_target(
        "workhorse",
        provider=_active_provider_default(),
        model_spec=explicit_spec or _runtime_config["workhorse_model"],
    )


def resolve_thinking_target(explicit_spec: str | None = None) -> dict[str, Any]:
    return resolve_writer_model_target(
        "thinking",
        provider=_active_provider_default(),
        model_spec=explicit_spec or _runtime_config["thinking_model"],
    )


def resolve_embedding_target(explicit_spec: str | None = None) -> dict[str, Any]:
    return resolve_writer_model_target(
        "embedding",
        provider=_active_provider_default(),
        model_spec=explicit_spec or _runtime_config["embedding_model"],
    )


def is_local_ollama_active() -> bool:
    """True when either thinking or workhorse runs on local GPU Ollama (serialize to avoid VRAM contention)."""
    t = resolve_thinking_target()
    w = resolve_workhorse_target()
    return (t["provider"] == "ollama" and not t["is_cloud"]) or (
        w["provider"] == "ollama" and not w["is_cloud"]
    )


def requires_gemini_key(use_embeddings: bool = True) -> bool:
    targets = [resolve_thinking_target(), resolve_workhorse_target(), resolve_fast_target()]
    if use_embeddings:
        targets.append(resolve_embedding_target())
    return any(t["provider"] == "gemini" for t in targets)


def active_embedding_cache_id() -> str:
    """Unique cache namespace for EmbeddingCache so Gemini & Ollama vectors never collide."""
    t = resolve_embedding_target()
    if t["provider"] == "gemini":
        model_name = t["model"] if _runtime_config["embedding_model"] else EMBEDDING_MODEL
        return f"{model_name}|{EMBEDDING_DIM}"
    return f"ollama:{t['model']}"


def _ensure_genai_models_built() -> None:
    """Compile google-genai's deferred Pydantic schemas once under lock before worker threads race on them."""
    global _models_built
    if _models_built:
        return
    with _client_lock:
        if _models_built:
            return
        from google.genai import types

        for model_cls in (
            types.Schema,
            types.ThinkingConfig,
            types.GenerateContentConfig,
            types.GenerateContentResponse,
        ):
            if not getattr(model_cls, "__pydantic_complete__", True):
                model_cls.model_rebuild()
        _models_built = True


def _api_key() -> str:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set (expected in the workspace .env).")
    return api_key


def fast_model() -> str:
    if _runtime_config["provider"] or _runtime_config["fast_model"]:
        return str(resolve_fast_target()["model"])
    return os.environ.get("GEMINI_FAST_MODEL", "gemini-helium")


def workhorse_model() -> str:
    if _runtime_config["provider"] or _runtime_config["workhorse_model"]:
        return str(resolve_workhorse_target()["model"])
    return os.environ.get("GEMINI_MODEL", "gemini-helium")


def thinking_model() -> str:
    if _runtime_config["provider"] or _runtime_config["thinking_model"]:
        return str(resolve_thinking_target()["model"])
    return os.environ.get("GEMINI_THINKING_MODEL", workhorse_model())


def resolve_service_tier():
    from google.genai import types
    raw = (
        os.environ.get("WRITER_SERVICE_TIER")
        or os.environ.get("GEMINI_SERVICE_TIER")
        or ""
    ).strip().lower()
    if raw == "flex":
        return types.ServiceTier.FLEX
    if raw == "priority":
        return types.ServiceTier.PRIORITY
    return None


def gemini_cache_off_http_options(model_name: str, *, timeout_ms: int | None = None):
    """Returns types.HttpOptions disabling Gemini 4 / Helium cache writes for single-turn calls."""
    from google.genai import types

    env_mode = (os.environ.get("GEMINI_CACHE_CONTROL") or "").strip().lower()
    is_gemini4 = str(model_name or "").strip().lower().startswith(("gemini-4", "gemini-helium"))
    disable = is_gemini4 and env_mode != "auto"
    kwargs: dict[str, Any] = {}
    if timeout_ms is not None and timeout_ms > 0:
        kwargs["timeout"] = int(timeout_ms)
    if disable:
        kwargs["extra_body"] = {"cacheControl": {"mode": "OFF"}}
    return types.HttpOptions(**kwargs) if kwargs else None


def _log_ideation_usage(purpose: str, model: str, response: object, tier_val: str = "standard") -> None:
    try:
        from agent_config import log_writer_usage_event
        um = getattr(response, "usage_metadata", None)
        if um is None:
            return
        log_writer_usage_event(
            purpose,
            model,
            input_tokens=getattr(um, "prompt_token_count", 0) or 0,
            output_tokens=getattr(um, "candidates_token_count", 0) or 0,
            thoughts_tokens=getattr(um, "thoughts_token_count", 0) or 0,
            total_tokens=getattr(um, "total_token_count", 0) or 0,
            cached_tokens=getattr(um, "cached_content_token_count", 0) or 0,
            service_tier=tier_val,
        )
    except Exception:
        pass


def _is_sync_client_closed(client: object) -> bool:
    httpx_client = getattr(getattr(client, "_api_client", None), "_httpx_client", None)
    return bool(getattr(httpx_client, "is_closed", False))


def _genai_client():
    global _client
    _ensure_genai_models_built()
    with _client_lock:
        if _client is None or _is_sync_client_closed(_client):
            from google import genai
            _client = genai.Client(api_key=_api_key())
        return _client


def is_interrupt_error(error: BaseException) -> bool:
    """True for Ctrl-C / task cancellation or child harness SIGINT (-2 / 130) wrappers."""
    if isinstance(error, (KeyboardInterrupt, asyncio.CancelledError)):
        return True
    msg = str(error)
    return "exited with code -2" in msg or "exited with code 130" in msg


def _is_transient(error: Exception) -> bool:
    from google.genai import errors as genai_errors
    if isinstance(error, genai_errors.APIError):
        return getattr(error, "code", None) in TRANSIENT_HTTP_CODES
    if isinstance(error, (TimeoutError, ConnectionError)):
        return True
    cls_name = type(error).__name__.lower()
    return any(tok in cls_name for tok in ("timeout", "connecterror", "networkerror", "protocolerror"))


def with_backoff(call: Callable[[], T], attempts: int = 6, base_delay_s: float = 2.0) -> T:
    """Retry `call` on transient errors with exponential backoff and full jitter."""
    for attempt in range(1, attempts + 1):
        try:
            return call()
        except Exception as error:  # re-raised below unless transient
            if attempt == attempts or not _is_transient(error):
                raise
            delay = random.uniform(0, base_delay_s * (2 ** (attempt - 1)))
            print(f"    ↻ transient LLM error ({error}); retry {attempt}/{attempts - 1} in {delay:.1f}s", file=sys.stderr)
            time.sleep(delay)
    raise AssertionError("unreachable")


def _log_ollama_ideation_usage(purpose: str, res: dict[str, Any]) -> None:
    try:
        from agent_config import log_writer_usage_event
        model_id = str(res.get("model") or "")
        prov = "ollama-cloud" if res.get("is_cloud") else "ollama"
        log_writer_usage_event(
            purpose,
            model_id,
            input_tokens=int(res.get("input_tokens") or 0),
            output_tokens=int(res.get("output_tokens") or 0),
            thoughts_tokens=int(res.get("thoughts_tokens") or 0),
            total_tokens=int(res.get("total_tokens") or 0),
            cached_tokens=int(res.get("cached_tokens") or 0),
            provider=prov,
        )
    except Exception:
        pass


def generate_structured(
    system_instruction: str,
    prompt: str,
    schema: type[ModelT],
    *,
    model: str | None = None,
) -> ModelT:
    """Schema-constrained call on the fast/workhorse model; returns a validated pydantic instance."""
    target = (
        resolve_writer_model_target(
            "fast",
            provider=_active_provider_default(),
            model_spec=model,
        )
        if model
        else resolve_fast_target()
    )
    if target["provider"] == "ollama":
        parsed, usage = ollama_chat_structured(
            str(target["model"]),
            system_instruction,
            prompt,
            schema,
            think=False,
        )
        _log_ollama_ideation_usage("ideation_structured", usage)
        return parsed

    from google.genai import types

    _ensure_genai_models_built()
    active_model = str(target["model"]) if (_runtime_config["provider"] or _runtime_config["fast_model"] or model) else (model or fast_model())
    tier = resolve_service_tier()
    t_level = (
        types.ThinkingLevel.MINIMAL
        if "flash-lite" in active_model.lower()
        else types.ThinkingLevel.LOW
    )

    attempt_state = {"n": 0}

    def call() -> ModelT:
        attempt_state["n"] += 1
        client = _genai_client()
        cfg_kwargs: dict = {
            "system_instruction": system_instruction,
            "response_mime_type": "application/json",
            "response_schema": schema,
            "thinking_config": types.ThinkingConfig(thinking_level=t_level),
        }
        active_tier = "standard"
        timeout_ms = None
        if tier is not None and not (
            tier == types.ServiceTier.FLEX and attempt_state["n"] >= 5
        ):
            cfg_kwargs["service_tier"] = tier
            active_tier = tier.value
            if tier == types.ServiceTier.FLEX:
                timeout_ms = 600_000
        http_opts = gemini_cache_off_http_options(active_model, timeout_ms=timeout_ms)
        if http_opts is not None:
            cfg_kwargs["http_options"] = http_opts
        response = client.models.generate_content(
            model=active_model,
            contents=prompt,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )
        _log_ideation_usage("ideation_structured", active_model, response, active_tier)
        if isinstance(response.parsed, schema):
            return response.parsed
        return schema.model_validate_json(response.text)

    return with_backoff(call)


async def generate_prose(
    system_instruction: str,
    prompt: str,
    *,
    thinking_level: str | None = "low",
    model: str | None = None,
) -> str:
    """Freeform creative prose via google-genai async client or Ollama streaming /api/chat."""
    if model is None or model == thinking_model():
        primary_target = resolve_thinking_target()
    elif model == workhorse_model():
        primary_target = resolve_workhorse_target()
    else:
        primary_target = resolve_writer_model_target(
            "thinking",
            provider=_active_provider_default(),
            model_spec=model,
        )
    fallback_target = resolve_workhorse_target()
    candidate_targets = [primary_target]
    if (
        (model is None or primary_target["model"] == resolve_thinking_target()["model"])
        and fallback_target
        and (fallback_target["provider"], fallback_target["model"]) != (primary_target["provider"], primary_target["model"])
    ):
        candidate_targets.append(fallback_target)

    if all(t["provider"] == "ollama" for t in candidate_targets):
        last_err: Exception | None = None
        think_arg: bool | str = (thinking_level or "low").strip().lower() != "minimal"
        for idx, tgt in enumerate(candidate_targets):
            if idx > 0:
                print(
                    f"    ↻ {primary_target['model']} unavailable; falling back to {tgt['model']} for this pitch",
                    file=sys.stderr,
                )
            try:
                res = await asyncio.to_thread(
                    ollama_chat,
                    str(tgt["model"]),
                    [
                        {"role": "system", "content": system_instruction},
                        {"role": "user", "content": prompt},
                    ],
                    think=think_arg,
                    max_output_tokens=16384,
                )
                _log_ollama_ideation_usage("ideation_prose", res)
                txt = str(res.get("text") or "").strip()
                if not txt:
                    raise RuntimeError(f"Empty prose response from {tgt['model']}")
                return txt
            except BaseException as error:
                if is_interrupt_error(error):
                    raise asyncio.CancelledError(str(error)) from error
                if not isinstance(error, Exception):
                    raise
                last_err = error
        if last_err is not None:
            raise last_err

    if primary_target["provider"] == "ollama":
        think_arg = (thinking_level or "low").strip().lower() != "minimal"
        try:
            res = await asyncio.to_thread(
                ollama_chat,
                str(primary_target["model"]),
                [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": prompt},
                ],
                think=think_arg,
                max_output_tokens=16384,
            )
            _log_ollama_ideation_usage("ideation_prose", res)
            txt = str(res.get("text") or "").strip()
            if txt:
                return txt
            raise RuntimeError(f"Empty prose response from {primary_target['model']}")
        except BaseException as error:
            if is_interrupt_error(error):
                raise asyncio.CancelledError(str(error)) from error
            if not isinstance(error, Exception) or len(candidate_targets) < 2 or candidate_targets[1]["provider"] != "gemini":
                raise
            print(
                f"    ↻ {primary_target['model']} unavailable; falling back to {candidate_targets[1]['model']} for this pitch",
                file=sys.stderr,
            )
            candidate_targets = [candidate_targets[1]]

    from google import genai
    from google.genai import errors as genai_errors, types

    gemini_targets = [t for t in candidate_targets if t["provider"] == "gemini"]
    candidate_models = [str(t["model"]) for t in gemini_targets]
    primary_model = candidate_models[0] if candidate_models else thinking_model()
    tier = resolve_service_tier()

    client = genai.Client(api_key=_api_key())
    try:
        async with client.aio as aclient:
            last_error: Exception | None = None
            for model_idx, active_model in enumerate(candidate_models):
                if model_idx > 0:
                    print(
                        f"    ↻ {primary_model} unavailable after retries; falling back to {active_model} for this pitch",
                        file=sys.stderr,
                    )
                is_gemini4 = active_model.lower().startswith("gemini-4")
                level_map = {
                    "minimal": types.ThinkingLevel.LOW if is_gemini4 else types.ThinkingLevel.MINIMAL,
                    "low": types.ThinkingLevel.LOW,
                    "medium": types.ThinkingLevel.MEDIUM,
                    "high": types.ThinkingLevel.HIGH,
                }
                cur_level = level_map.get((thinking_level or "low").strip().lower(), types.ThinkingLevel.LOW)
                cur_prompt = prompt

                for attempt in range(1, 4):
                    use_thinking = active_model not in _NO_THINKING_LEVEL_MODELS
                    allow_flex_fallback = os.environ.get("WRITER_FLEX_FALLBACK_STANDARD", "1") != "0"
                    dropped_flex = tier == types.ServiceTier.FLEX and allow_flex_fallback and attempt == 3
                    use_flex = tier == types.ServiceTier.FLEX and not dropped_flex
                    if dropped_flex:
                        print(
                            f"    ↻ Flex tier busy on {active_model}; falling back to standard tier for final attempt",
                            file=sys.stderr,
                        )
                    timeout_ms = 600_000 if use_flex else PROSE_HTTP_TIMEOUT_MS
                    http_opts = gemini_cache_off_http_options(active_model, timeout_ms=timeout_ms)
                    cfg_kwargs: dict = {
                        "system_instruction": system_instruction,
                        "max_output_tokens": MAX_PROSE_OUTPUT_TOKENS,
                        "http_options": http_opts,
                    }
                    active_tier = "standard"
                    if use_flex:
                        cfg_kwargs["service_tier"] = types.ServiceTier.FLEX
                        active_tier = "flex"
                    elif tier is not None and tier != types.ServiceTier.FLEX:
                        cfg_kwargs["service_tier"] = tier
                        active_tier = tier.value
                    if use_thinking:
                        cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=cur_level)

                    try:
                        response = await aclient.models.generate_content(
                            model=active_model,
                            contents=cur_prompt,
                            config=types.GenerateContentConfig(**cfg_kwargs),
                        )
                    except BaseException as error:
                        if is_interrupt_error(error):
                            raise asyncio.CancelledError(str(error)) from error
                        if not isinstance(error, Exception):
                            raise
                        # If a model does not accept thinking_level, disable thinking_config for it and retry immediately.
                        if (
                            use_thinking
                            and isinstance(error, genai_errors.APIError)
                            and getattr(error, "code", None) == 400
                            and "thinking" in str(error).lower()
                        ):
                            _NO_THINKING_LEVEL_MODELS.add(active_model)
                            fallback_cfg = {
                                "system_instruction": system_instruction,
                                "max_output_tokens": MAX_PROSE_OUTPUT_TOKENS,
                                "http_options": http_opts,
                            }
                            if "service_tier" in cfg_kwargs:
                                fallback_cfg["service_tier"] = cfg_kwargs["service_tier"]
                            response = await aclient.models.generate_content(
                                model=active_model,
                                contents=cur_prompt,
                                config=types.GenerateContentConfig(**fallback_cfg),
                            )
                        else:
                            last_error = error
                            if not _is_transient(error):
                                raise
                            if attempt == 3:
                                break
                            delay = random.uniform(0.5, 2.0 * (2 ** (attempt - 1)))
                            print(
                                f"    ↻ transient pitch error on {active_model} ({error}); retry {attempt}/2 in {delay:.1f}s",
                                file=sys.stderr,
                            )
                            await asyncio.sleep(delay)
                            continue

                    _log_ideation_usage("ideation_prose", active_model, response, active_tier)
                    candidates = getattr(response, "candidates", None) or []
                    finish_reason = getattr(candidates[0], "finish_reason", None) if candidates else None
                    text = (getattr(response, "text", None) or "").strip()
                    if finish_reason == types.FinishReason.MAX_TOKENS or not text:
                        last_error = RuntimeError(f"Model output truncated or empty (finish_reason={finish_reason})")
                        if attempt == 3:
                            break
                        cur_level = types.ThinkingLevel.LOW
                        if "Keep internal reasoning brief" not in cur_prompt:
                            cur_prompt = (
                                f"{prompt}\n\n"
                                "CRITICAL: Keep internal reasoning brief and output the finished ~220-word prose pitch directly."
                            )
                        print(
                            f"    ↻ {active_model} hit {finish_reason}; retrying ({attempt}/2) with concise thinking...",
                            file=sys.stderr,
                        )
                        continue
                    return text

            if last_error is not None:
                raise last_error
    finally:
        close_fn = getattr(client, "close", None)
        if callable(close_fn):
            close_fn()
    raise AssertionError("unreachable")


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed up to 100 texts; routes to Gemini or local Ollama /api/embed with hash fallback."""
    target = resolve_embedding_target()
    if target["provider"] == "ollama":
        return ollama_embed(texts, model=str(target["model"]))

    from google.genai import types
    emb_model = str(target["model"]) if (_runtime_config["provider"] or _runtime_config["embedding_model"]) else EMBEDDING_MODEL

    def call() -> list[list[float]]:
        client = _genai_client()
        response = client.models.embed_content(
            model=emb_model,
            contents=texts,
            config=types.EmbedContentConfig(task_type="SEMANTIC_SIMILARITY", output_dimensionality=EMBEDDING_DIM),
        )
        return [normalize(list(e.values)) for e in response.embeddings]

    return with_backoff(call)


def normalize(vector: list[float]) -> list[float]:
    norm = sum(v * v for v in vector) ** 0.5
    return [v / norm for v in vector] if norm else vector


def cosine(a: list[float], b: list[float]) -> float:
    """Inputs are pre-normalized, so cosine is the dot product."""
    return sum(x * y for x, y in zip(a, b))
