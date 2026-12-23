"""Stdlib-only Ollama / Ollama Cloud HTTP client and multi-provider routing for scripts/writer.

Mirrors ``scripts/feature_writer/runtime/router.py`` and ``scripts/director_agent/agent_config.py``:
- Local RTX 4090 GPU: ``OLLAMA_HOST`` (default ``http://127.0.0.1:11434``) with ``num_ctx`` pinning.
- Ollama Cloud (``:cloud`` / ``-cloud``): routes directly to ``OLLAMA_CLOUD_HOST``
  (``https://ollama.com``) with ``Bearer $OLLAMA_API_KEY`` and suffix stripped when ``OLLAMA_API_KEY``
  is set, or through signed-in local ``OLLAMA_HOST`` (``ollama signin``) otherwise.
- Local embeddings (``/api/embed``): stays local on ``OLLAMA_HOST`` (default ``embeddinggemma-2``)
  with deterministic hash n-gram fallback if local daemon/model is unavailable.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import inspect
import io
import json
import math
import os
import random
import re
import sys
import time
import typing
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_CLOUD_HOST = "https://ollama.com"
DEFAULT_OLLAMA_CONTEXT_LENGTH = 32768
DEFAULT_OLLAMA_EMBEDDING_MODEL = "embeddinggemma-2"

_TRANSIENT_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}
_OLLAMA_CLOUD_SUFFIX_RE = re.compile(r"(?::cloud|-cloud)$", flags=re.IGNORECASE)
_CONTROL_TOKEN_RE = re.compile(r"<\|[^|>]+?\|>")
_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)
_THINK_LEVEL_HINT_RE = re.compile(r"\b(low|medium|high|xhigh|level|effort|must be|one of)\b", flags=re.IGNORECASE)

# USD per 1M tokens: (input, cached_input, output)
OLLAMA_CLOUD_RATES_PER_1M: dict[str, tuple[float, float, float]] = {
    "beam": (0.125, 0.015, 0.40),
    "clef": (0.24, 0.24, 0.0),
    "deepseek-v4.1-flash": (0.30, 0.006, 1.20),
    "deepseek-v4-pro": (1.32, 0.044, 3.96),
    "ergo": (1.10, 0.033, 3.30),
    "gemma4": (0.14, 0.05, 0.40),
    "glm-5.4": (1.40, 0.26, 4.40),
    "glm-5.3": (1.40, 0.26, 4.40),
    "glm-5.3-flash": (0.15, 0.03, 0.50),
    "glm-5.2": (1.40, 0.26, 4.40),
    "gpt-oss:120b": (0.15, 0.014, 0.60),
    "gpt-oss:20b": (0.07, 0.035, 0.30),
    "hy4": (0.834, 0.042, 2.501),
    "inkling-2-small": (0.30, 0.03, 1.00),
    "kimi-k3.1-pro": (2.00, 0.20, 10.00),
    "kimi-k3": (3.00, 0.30, 15.00),
    "kimi-k2.7-code": (0.95, 0.19, 4.00),
    "kimi-k2.6": (0.95, 0.16, 4.00),
    "mimo-v2.6-flash": (0.14, 0.0028, 0.28),
    "mimo-v2.6-pro": (0.435, 0.0036, 0.87),
    "minimax-m3.1-flash": (0.15, 0.015, 0.60),
    "minimax-m3": (0.60, 0.12, 2.40),
    "mistral-large-4": (0.70, 0.07, 2.10),
    "muse-spark-open": (1.25, 0.15, 4.25),
    "nemotron-3-super": (0.015, 0.015, 0.60),
    "nemotron-3-ultra": (0.10, 0.10, 3.00),
    # Legacy aliases retained for historical runs
    "cogito-2.1:671b": (1.00, 0.25, 3.00),
    "deepseek-v4": (0.30, 0.03, 1.20),
    "glm-4.7": (0.435, 0.0029, 1.75),
    "glm-5": (1.00, 0.20, 3.20),
    "qwen3.5:397b": (0.435, 0.029, 1.75),
    "qwen3-coder-next": (0.50, 0.10, 2.00),
}
OLLAMA_CLOUD_OFF_PEAK_MODELS = {
    "deepseek-v4.1-flash",
    "deepseek-v4-pro",
}

# Module-level capability caches learned from HTTP 400 responses
_NO_THINK_MODELS: set[str] = set()
_LEVEL_THINK_MODELS: set[str] = set()
_NO_SCHEMA_FORMAT_MODELS: set[str] = set()
_NO_VISION_MODELS: set[str] = set()
_EMBED_FALLBACK_WARNED = False


def is_ollama_cloud_model(model: str | None) -> bool:
    """Returns True when model selects Ollama Cloud (:cloud or -cloud suffix)."""
    clean = str(model or "").strip().lower()
    return clean.endswith(":cloud") or clean.endswith("-cloud")


def is_ollama_level_think_model(model: str | None) -> bool:
    """Returns True for models requiring effort-level `think` strings instead of boolean `False`."""
    clean = str(model or "").strip().lower()
    return "gpt-oss" in clean or "muse-glimmer" in clean


def is_known_bare_ollama_model(model: str | None) -> bool:
    """Returns True for known bare local Ollama model IDs that omit a `:tag` separator."""
    return str(model or "").strip().lower().startswith("muse-glimmer")


def _is_think_level_required_error(err_low: str, wire_model: str) -> bool:
    if is_ollama_level_think_model(wire_model):
        return True
    if "does not support" in err_low or "unsupported" in err_low:
        return False
    return bool(_THINK_LEVEL_HINT_RE.search(err_low))


def strip_ollama_cloud_suffix(model: str) -> str:
    """Strips trailing :cloud or -cloud tag for direct https://ollama.com calls."""
    return _OLLAMA_CLOUD_SUFFIX_RE.sub("", str(model or "").strip())


def ensure_ollama_cloud_tag(model: str) -> str:
    clean = str(model or "").strip()
    if not clean:
        return clean
    return clean if is_ollama_cloud_model(clean) else f"{clean}:cloud"


def is_ollama_cloud_off_peak(now_utc: datetime | None = None) -> bool:
    """True outside Mon-Fri 12:00-18:00 UTC (50% off-peak discount window)."""
    dt = now_utc or datetime.now(timezone.utc)
    dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    if dt.weekday() >= 5:
        return True
    return not (12 <= dt.hour < 18)


def lookup_ollama_cloud_rate(model: str) -> tuple[float, float, float]:
    """Returns USD/1M (input, cached_input, output) with off-peak adjustment."""
    base = strip_ollama_cloud_suffix(model).lower()
    matched = base if base in OLLAMA_CLOUD_RATES_PER_1M else ""
    if not matched:
        stem = base.split(":", 1)[0]
        if stem in OLLAMA_CLOUD_RATES_PER_1M:
            matched = stem
    rates = OLLAMA_CLOUD_RATES_PER_1M.get(matched, (0.50, 0.05, 2.00))
    if matched in OLLAMA_CLOUD_OFF_PEAK_MODELS and is_ollama_cloud_off_peak():
        return (rates[0] * 0.5, rates[1] * 0.5, rates[2] * 0.5)
    return rates


def parse_model_spec(
    spec: str | None,
    default_provider: str = "gemini",
) -> tuple[str, str | None, bool]:
    """Parses ``provider`` or ``provider:model`` into ``(provider, model, force_cloud)``.

    Preserves multi-colon Ollama tags (``ollama:gemma4:26b``, ``ollama:kimi-k3.1-pro:cloud``).
    """
    fallback = (default_provider or "gemini").strip().lower()
    fallback_force_cloud = fallback in {"ollama-cloud", "ollama_cloud"}
    if fallback_force_cloud:
        fallback = "ollama"
    elif fallback not in {"gemini", "ollama"}:
        fallback = "gemini"

    raw = str(spec or "").strip()
    if not raw:
        return fallback, None, fallback_force_cloud

    low = raw.lower()
    if low == "gemini":
        return "gemini", None, False
    if low == "ollama":
        return "ollama", None, False
    if low in {"ollama-cloud", "ollama_cloud"}:
        return "ollama", None, True

    if ":" in raw:
        prefix, rest = raw.split(":", 1)
        p_low = prefix.strip().lower()
        rest_clean = rest.strip()
        if p_low in {"ollama-cloud", "ollama_cloud"}:
            if not rest_clean:
                return "ollama", None, True
            return "ollama", ensure_ollama_cloud_tag(rest_clean), True
        if p_low == "ollama":
            return (
                "ollama",
                rest_clean or None,
                is_ollama_cloud_model(rest_clean),
            )
        if p_low == "gemini":
            return "gemini", rest_clean or None, False

    if is_ollama_cloud_model(raw):
        return "ollama", raw, True
    if is_known_bare_ollama_model(raw):
        return "ollama", raw, False
    if ":" in raw:
        return "ollama", raw, False
    if low.startswith("gemini"):
        return "gemini", raw, False
    return fallback, raw, fallback_force_cloud


def _default_model_for_role(provider: str, role: str, *, force_cloud: bool) -> str:
    norm_role = (role or "workhorse").strip().lower()
    if provider == "ollama":
        if norm_role == "embedding":
            return (
                os.environ.get("OLLAMA_EMBEDDING_MODEL")
                or os.environ.get("IDEATION_EMBEDDING_MODEL")
                or DEFAULT_OLLAMA_EMBEDDING_MODEL
            ).strip()
        if force_cloud:
            base_cloud = os.environ.get("OLLAMA_CLOUD_MODEL") or "mistral-large-4:cloud"
            if norm_role == "thinking":
                return ensure_ollama_cloud_tag(
                    os.environ.get("OLLAMA_CLOUD_THINKING_MODEL") or "kimi-k3.1-pro:cloud"
                )
            if norm_role == "fast":
                return ensure_ollama_cloud_tag(
                    os.environ.get("OLLAMA_CLOUD_FAST_MODEL") or "deepseek-v4.1-flash:cloud"
                )
            return ensure_ollama_cloud_tag(base_cloud)
        local_base = os.environ.get("OLLAMA_LLM_MODEL") or "qwen4:35b-a3b-q4_K_M"
        if norm_role == "thinking":
            return (
                os.environ.get("OLLAMA_THINKING_MODEL")
                or os.environ.get("OLLAMA_LLM_MODEL")
                or "muse-glimmer-1.5"
            )
        if norm_role == "fast":
            return os.environ.get("OLLAMA_FAST_MODEL") or local_base
        return local_base

    # Gemini defaults
    if norm_role == "embedding":
        return os.environ.get("IDEATION_EMBEDDING_MODEL", "gemini-embedding-001")
    if norm_role == "fast":
        return os.environ.get("GEMINI_FAST_MODEL", "gemini-helium")
    if norm_role == "thinking":
        return os.environ.get(
            "GEMINI_THINKING_MODEL",
            os.environ.get("GEMINI_MODEL", "gemini-4-neon"),
        )
    return os.environ.get("GEMINI_MODEL", "gemini-helium")


def resolve_writer_model_target(
    role: str = "workhorse",
    *,
    provider: str | None = None,
    model_spec: str | None = None,
    fallback_workhorse_spec: str | None = None,
) -> dict[str, Any]:
    """Resolves ``{provider, model, is_cloud}`` uniformly from provider, CLI spec, and env vars."""
    base_provider = (
        provider
        or os.environ.get("WRITER_LLM_PROVIDER")
        or os.environ.get("DIRECTOR_LLM_PROVIDER")
        or "gemini"
    ).strip()

    # Local embeddings never run on Ollama Cloud; stay on local OLLAMA_HOST unless explicit Gemini.
    effective_spec = model_spec or (fallback_workhorse_spec if model_spec is None else None)
    parsed_prov, parsed_model, force_cloud = parse_model_spec(
        effective_spec, default_provider=base_provider
    )

    if role == "embedding" and parsed_prov == "ollama":
        if parsed_model and not is_ollama_cloud_model(parsed_model):
            return {"provider": "ollama", "model": parsed_model, "is_cloud": False}
        emb_model = _default_model_for_role("ollama", "embedding", force_cloud=False)
        return {"provider": "ollama", "model": emb_model, "is_cloud": False}

    if parsed_model:
        resolved_model = (
            ensure_ollama_cloud_tag(parsed_model)
            if (parsed_prov == "ollama" and force_cloud)
            else parsed_model
        )
    else:
        resolved_model = _default_model_for_role(
            parsed_prov, role, force_cloud=force_cloud
        )

    is_cloud = parsed_prov == "ollama" and (
        force_cloud or is_ollama_cloud_model(resolved_model)
    )
    return {
        "provider": parsed_prov,
        "model": resolved_model,
        "is_cloud": is_cloud,
    }


def resolve_ollama_endpoint(
    model: str,
    *,
    ollama_host: str | None = None,
    ollama_cloud_host: str | None = None,
    ollama_api_key: str | None = None,
) -> dict[str, Any]:
    """Determines target base URL, wire model, and headers for local RTX 4090 vs Ollama Cloud."""
    host = (
        ollama_host or os.environ.get("OLLAMA_HOST") or DEFAULT_OLLAMA_HOST
    ).strip().rstrip("/")
    cloud_host = (
        ollama_cloud_host
        or os.environ.get("OLLAMA_CLOUD_HOST")
        or DEFAULT_OLLAMA_CLOUD_HOST
    ).strip().rstrip("/")
    api_key = (
        os.environ.get("OLLAMA_API_KEY", "")
        if ollama_api_key is None
        else ollama_api_key
    ).strip()

    is_cloud_host = "ollama.com" in host.lower()
    model_is_cloud = is_ollama_cloud_model(model)
    use_direct_cloud = (model_is_cloud and bool(api_key)) or is_cloud_host

    headers: dict[str, str] = {"Content-Type": "application/json"}
    if use_direct_cloud:
        base_url = host if is_cloud_host else cloud_host
        wire_model = strip_ollama_cloud_suffix(model)
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return {
            "base_url": base_url,
            "wire_model": wire_model,
            "headers": headers,
            "is_cloud": True,
            "is_direct_cloud": True,
        }

    return {
        "base_url": host,
        "wire_model": str(model or "").strip(),
        "headers": headers,
        "is_cloud": model_is_cloud,
        "is_direct_cloud": False,
    }


def strip_control_tokens(text: str) -> str:
    """Removes leaked special/control tokens (e.g. <|endoftext|>) and <think> tags."""
    if not text:
        return ""
    cleaned = _THINK_BLOCK_RE.sub("", text)
    cleaned = _CONTROL_TOKEN_RE.sub("", cleaned)
    return cleaned.strip()


def extract_json_payload(text: str) -> str:
    """Extracts a clean JSON object or array string from raw or fenced model output."""
    cleaned = strip_control_tokens(text)
    if not cleaned:
        return ""

    fence_match = re.search(
        r"```(?:json)?\s*\n?([\s\S]*?)\n?\s*```", cleaned, flags=re.IGNORECASE
    )
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        json.loads(cleaned)
        return cleaned
    except Exception:
        pass

    obj_idx = cleaned.find("{")
    arr_idx = cleaned.find("[")
    starts = [i for i in (obj_idx, arr_idx) if i >= 0]
    if not starts:
        return cleaned
    start = min(starts)
    open_ch = cleaned[start]
    close_ch = "}" if open_ch == "{" else "]"
    depth = 0
    in_str = False
    escaped = False
    for idx in range(start, len(cleaned)):
        ch = cleaned[idx]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return cleaned[start : idx + 1]
    return cleaned[start:]


def _prune_schema_node(node: Any, *, strip_descriptions: bool = False) -> Any:
    if isinstance(node, list):
        return [_prune_schema_node(item, strip_descriptions=strip_descriptions) for item in node]
    if not isinstance(node, dict):
        return node
    drop_keys = {"$schema", "additionalProperties"}
    if strip_descriptions:
        drop_keys |= {"description", "title", "default"}
        any_of = node.get("anyOf")
        if isinstance(any_of, list) and len(any_of) == 2 and {"type": "null"} in any_of:
            non_null = [x for x in any_of if x != {"type": "null"}]
            if len(non_null) == 1 and isinstance(non_null[0], dict):
                other_pruned = _prune_schema_node(non_null[0], strip_descriptions=True)
                out_opt = dict(other_pruned)
                if isinstance(out_opt.get("type"), str):
                    out_opt["type"] = [out_opt["type"], "null"]
                for ek, ev in node.items():
                    if ek not in drop_keys and ek != "anyOf" and ek not in out_opt:
                        out_opt[ek] = _prune_schema_node(ev, strip_descriptions=True)
                return out_opt
    out: dict[str, Any] = {}
    for k, v in node.items():
        if k in drop_keys:
            continue
        if k == "properties" and isinstance(v, dict):
            out[k] = {
                prop_name: _prune_schema_node(prop_schema, strip_descriptions=strip_descriptions)
                for prop_name, prop_schema in v.items()
            }
            continue
        out[k] = _prune_schema_node(v, strip_descriptions=strip_descriptions)
    return out


def compact_json_schema_for_prompt(
    schema_dict: dict[str, Any], max_chars: int = 24_000
) -> str:
    """Returns a compact JSON schema representation safe to embed in prompts."""
    pruned = _prune_schema_node(schema_dict, strip_descriptions=False)
    raw = json.dumps(pruned, separators=(",", ":"), ensure_ascii=False)
    if len(raw) <= max_chars:
        return raw
    stripped = _prune_schema_node(schema_dict, strip_descriptions=True)
    raw = json.dumps(stripped, separators=(",", ":"), ensure_ascii=False)
    if len(raw) <= max_chars:
        return raw
    return raw[: max_chars - 3] + "..."


_JSON_SCHEMA_TYPE_MAP = {
    "OBJECT": "object",
    "STRING": "string",
    "ARRAY": "array",
    "INTEGER": "integer",
    "NUMBER": "number",
    "BOOLEAN": "boolean",
    "NULL": "null",
}


def normalize_json_schema_for_ollama(schema: Any) -> Any:
    """Recursively normalizes Gemini-style uppercase schema types to standard JSON Schema."""
    if isinstance(schema, list):
        return [normalize_json_schema_for_ollama(item) for item in schema]
    if not isinstance(schema, dict):
        return schema

    out: dict[str, Any] = {}
    nullable = isinstance(schema.get("nullable"), bool) and bool(schema.get("nullable"))
    for k, v in schema.items():
        if k == "nullable" and isinstance(v, bool):
            continue
        if k == "properties" and isinstance(v, dict):
            out[k] = {
                prop_k: normalize_json_schema_for_ollama(prop_v)
                for prop_k, prop_v in v.items()
            }
        elif k == "type" and isinstance(v, str):
            norm_t = _JSON_SCHEMA_TYPE_MAP.get(v.strip().upper(), v.strip().lower())
            out[k] = [norm_t, "null"] if nullable and norm_t != "null" else norm_t
        elif k == "type" and isinstance(v, list):
            norm_list = [
                _JSON_SCHEMA_TYPE_MAP.get(x.strip().upper(), x.strip().lower())
                if isinstance(x, str)
                else x
                for x in v
            ]
            if nullable and "null" not in norm_list:
                norm_list.append("null")
            out[k] = norm_list
        else:
            out[k] = normalize_json_schema_for_ollama(v)
    return out


def format_pydantic_errors_for_retry(
    exc: ValidationError, max_issues: int = 12
) -> str:
    """Collapses repeated array-index validation errors into concise field diagnostics."""
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for err in exc.errors():
        loc_parts = ["*" if isinstance(p, int) else str(p) for p in err.get("loc", ())]
        loc_key = ".".join(loc_parts) or "<root>"
        msg = str(err.get("msg") or "invalid value")
        key = (loc_key, msg)
        if key not in grouped:
            grouped[key] = {"loc": loc_key, "msg": msg, "count": 0}
        grouped[key]["count"] += 1

    lines: list[str] = []
    for item in list(grouped.values())[:max_issues]:
        suffix = f" (x{item['count']})" if item["count"] > 1 else ""
        lines.append(f"- {item['loc']}{suffix}: {item['msg']}")
    if len(grouped) > max_issues:
        lines.append(f"- ... (+{len(grouped) - max_issues} more field issues)")
    return "\n".join(lines)


def _approx_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4) if text else 0


def _local_num_ctx() -> int:
    raw = os.environ.get("OLLAMA_CONTEXT_LENGTH", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return DEFAULT_OLLAMA_CONTEXT_LENGTH


def encode_image_for_ollama(image_or_path: Any, *, max_edge: int = 1280) -> str:
    """Encodes a file path, bytes, PIL Image, or antigravity Image to base64 for Ollama vision."""
    raw_bytes: bytes | None = None
    pil_obj: Any = None

    if isinstance(image_or_path, (bytes, bytearray)):
        raw_bytes = bytes(image_or_path)
    elif isinstance(image_or_path, (str, os.PathLike)):
        with open(image_or_path, "rb") as f:
            raw_bytes = f.read()
    elif hasattr(image_or_path, "data") and isinstance(getattr(image_or_path, "data"), (bytes, bytearray)):
        raw_bytes = bytes(image_or_path.data)
    elif hasattr(image_or_path, "save") and hasattr(image_or_path, "size"):
        pil_obj = image_or_path
    else:
        raise TypeError(f"Unsupported image input type for Ollama: {type(image_or_path).__name__}")

    try:
        from PIL import Image as PILImage

        if pil_obj is None:
            pil_obj = PILImage.open(io.BytesIO(raw_bytes))
        w, h = pil_obj.size
        if max_edge > 0 and max(w, h) > max_edge:
            scale = max_edge / float(max(w, h))
            new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
            resample = getattr(getattr(PILImage, "Resampling", PILImage), "LANCZOS", PILImage.LANCZOS)
            pil_obj = pil_obj.resize(new_size, resample)
        buf = io.BytesIO()
        if pil_obj.mode in ("RGBA", "LA", "P"):
            pil_obj.save(buf, format="PNG")
        else:
            if pil_obj.mode not in ("RGB", "L"):
                pil_obj = pil_obj.convert("RGB")
            pil_obj.save(buf, format="JPEG", quality=88)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except ImportError:
        if raw_bytes is None:
            raise
        return base64.b64encode(raw_bytes).decode("ascii")


def unload_local_ollama_model(model: str, *, ollama_host: str | None = None) -> bool:
    """Evicts a local Ollama model from GPU VRAM (`keep_alive: 0`). No-op for cloud models."""
    if not model or is_ollama_cloud_model(model):
        return False
    if (
        os.environ.get("OVERLORD_OLLAMA_FREE_VRAM", "1").strip() == "0"
        or os.environ.get("OVERLORD_FREE_VRAM", "1").strip() == "0"
    ):
        return False

    try:
        endpoint = resolve_ollama_endpoint(model, ollama_host=ollama_host)
        if endpoint.get("is_cloud"):
            return False
        url = f"{endpoint['base_url']}/api/chat"
        wire_model = str(endpoint["wire_model"])
        body = json.dumps(
            {"model": wire_model, "messages": [], "keep_alive": 0, "stream": False}
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers=dict(endpoint["headers"]),
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except Exception:
        return False


def _has_repetition_loop(text: str) -> bool:
    """Detects degenerate token/phrase repetition loops in a trailing stream tail."""
    if not text or len(text) < 400:
        return False
    tail = text[-600:]
    max_period = min(120, len(tail) // 6)
    for period in range(8, max_period + 1):
        unit = tail[-period:]
        stripped = unit.strip()
        if len(stripped) < 6 or len(set(stripped)) <= 2:
            continue
        needed = 8 if period <= 20 else 6
        if len(tail) >= period * needed and tail.endswith(unit * needed):
            return True
    return False


def ollama_chat(
    model: str,
    messages: list[dict[str, Any]],
    *,
    format_schema: dict[str, Any] | str | None = None,
    tools: list[dict[str, Any]] | None = None,
    think: bool | str | None = None,
    temperature: float | None = None,
    max_output_tokens: int | None = None,
    repeat_penalty: float | None = None,
    timeout_s: float | None = None,
    max_retries: int = 4,
    retry_base_delay_s: float = 2.0,
    ollama_host: str | None = None,
    ollama_cloud_host: str | None = None,
    ollama_api_key: str | None = None,
    on_chunk: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Streaming ``/api/chat`` call supporting local 4090 and Ollama Cloud with automatic retries/fallbacks."""
    endpoint = resolve_ollama_endpoint(
        model,
        ollama_host=ollama_host,
        ollama_cloud_host=ollama_cloud_host,
        ollama_api_key=ollama_api_key,
    )
    url = f"{endpoint['base_url']}/api/chat"
    wire_model = str(endpoint["wire_model"])
    headers = dict(endpoint["headers"])
    is_cloud = bool(endpoint["is_cloud"])
    eff_timeout = float(
        timeout_s if timeout_s is not None else os.environ.get("OLLAMA_TIMEOUT_S", "600")
    )

    options: dict[str, Any] = {}
    if not is_cloud:
        options["num_ctx"] = _local_num_ctx()
    if temperature is not None:
        options["temperature"] = float(temperature)
    if max_output_tokens is not None and int(max_output_tokens) > 0:
        options["num_predict"] = int(max_output_tokens)
    if repeat_penalty is not None:
        options["repeat_penalty"] = float(repeat_penalty)

    sanitized_messages: list[dict[str, Any]] = []
    strip_images = wire_model in _NO_VISION_MODELS
    for m in messages:
        if (
            isinstance(m, dict)
            and m.get("role") == "assistant"
            and not str(m.get("content") or "").strip()
            and not m.get("tool_calls")
        ):
            continue
        if strip_images and isinstance(m, dict) and "images" in m:
            m = {k: v for k, v in m.items() if k != "images"}
        sanitized_messages.append(m)

    payload: dict[str, Any] = {
        "model": wire_model,
        "messages": sanitized_messages,
        "stream": True,
    }
    if options:
        payload["options"] = options
    if tools:
        payload["tools"] = tools

    if isinstance(format_schema, dict):
        payload["format"] = (
            "json"
            if wire_model in _NO_SCHEMA_FORMAT_MODELS
            else normalize_json_schema_for_ollama(format_schema)
        )
    elif format_schema == "json":
        payload["format"] = "json"

    if think is not None and wire_model not in _NO_THINK_MODELS:
        if is_ollama_level_think_model(wire_model) or wire_model in _LEVEL_THINK_MODELS:
            if think is False:
                payload["think"] = "low"
            elif think is True:
                payload["think"] = "medium"
            else:
                payload["think"] = think
        else:
            payload["think"] = think

    attempt = 0
    think_adjusted = 0
    format_adjusted = 0
    vision_adjusted = 0
    while True:
        text_parts: list[str] = []
        thinking_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        in_tok = 0
        out_tok = 0
        cached_tok = 0
        done_reason = ""
        chunk_count = 0
        text_char_len = 0
        started = time.monotonic()
        last_heartbeat = started

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=eff_timeout) as resp:
                line_iter = resp if hasattr(resp, "__iter__") else resp.read().splitlines()
                for raw_line in line_iter:
                    if isinstance(raw_line, bytes):
                        raw_line = raw_line.decode("utf-8", errors="ignore")
                    line = raw_line.strip()
                    if not line:
                        continue
                    chunk = json.loads(line)
                    chunk_count += 1
                    msg = chunk.get("message") or {}
                    if msg.get("content"):
                        delta = str(msg["content"])
                        text_parts.append(delta)
                        text_char_len += len(delta)
                        if on_chunk is not None:
                            on_chunk(delta)
                        if text_char_len >= 400 and (chunk_count % 16 == 0):
                            recent_tail = "".join(text_parts)[-600:]
                            if _has_repetition_loop(recent_tail):
                                done_reason = "repetition_loop"
                                print(
                                    f"  ⚠️ [ollama] Repetition loop detected on {model} after {chunk_count} chunks; aborting degenerate stream.",
                                    file=sys.stderr,
                                )
                                break
                    if msg.get("thinking"):
                        thinking_parts.append(str(msg["thinking"]))
                    if msg.get("tool_calls"):
                        tool_calls.extend(list(msg["tool_calls"]))
                    if chunk.get("prompt_eval_count") is not None:
                        in_tok = int(chunk["prompt_eval_count"])
                    if chunk.get("eval_count") is not None:
                        out_tok = int(chunk["eval_count"])
                    if chunk.get("cached_tokens") is not None:
                        cached_tok = int(chunk["cached_tokens"])
                    elif chunk.get("prompt_cache_read_tokens") is not None:
                        cached_tok = int(chunk["prompt_cache_read_tokens"])
                    if chunk.get("done_reason"):
                        done_reason = str(chunk["done_reason"])
                    now = time.monotonic()
                    if (now - last_heartbeat) >= 30.0:
                        print(
                            f"  [ollama] {model} streaming ({chunk_count} chunks, {now - started:.0f}s elapsed)...",
                            file=sys.stderr,
                        )
                        last_heartbeat = now
            break
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="ignore") if hasattr(exc, "read") else str(exc)
            err_low = err_body.lower()
            if exc.code == 400 and "think" in payload and "think" in err_low and think_adjusted < 2:
                think_adjusted += 1
                if payload.get("think") is False and _is_think_level_required_error(err_low, wire_model):
                    payload["think"] = "low"
                    _LEVEL_THINK_MODELS.add(wire_model)
                else:
                    payload.pop("think", None)
                    _NO_THINK_MODELS.add(wire_model)
                print(
                    f"  ⚠️ [ollama] Model {wire_model} rejected think parameter; retrying with think={payload.get('think')!r}",
                    file=sys.stderr,
                )
                continue
            if (
                exc.code == 400
                and isinstance(payload.get("format"), dict)
                and format_adjusted < 1
                and any(tok in err_low for tok in ("format", "schema", "json"))
            ):
                format_adjusted += 1
                _NO_SCHEMA_FORMAT_MODELS.add(wire_model)
                payload["format"] = "json"
                print(
                    f"  ⚠️ [ollama] Model {wire_model} rejected schema format object; falling back to format='json'",
                    file=sys.stderr,
                )
                continue
            if (
                exc.code == 400
                and vision_adjusted < 1
                and any(isinstance(m, dict) and m.get("images") for m in payload["messages"])
                and any(tok in err_low for tok in ("vision", "image", "multimodal"))
            ):
                vision_adjusted += 1
                _NO_VISION_MODELS.add(wire_model)
                payload["messages"] = [
                    {k: v for k, v in m.items() if k != "images"} if isinstance(m, dict) else m
                    for m in payload["messages"]
                ]
                print(
                    f"  ⚠️ [ollama] Model {wire_model} rejected vision images; retrying text-only",
                    file=sys.stderr,
                )
                continue
            if exc.code in _TRANSIENT_HTTP_STATUSES and attempt < max_retries:
                delay: float | None = None
                if exc.headers is not None:
                    raw_ra = exc.headers.get("Retry-After")
                    if raw_ra is not None:
                        try:
                            delay = max(0.0, float(raw_ra))
                        except ValueError:
                            delay = None
                if delay is None:
                    delay = (
                        0.0
                        if retry_base_delay_s <= 0.0
                        else retry_base_delay_s * (2**attempt) + random.uniform(0.0, 0.5)
                    )
                print(
                    f"  ↻ [ollama] Transient HTTP {exc.code} on {model} — retrying in {delay:.1f}s (attempt {attempt + 1}/{max_retries})",
                    file=sys.stderr,
                )
                if delay > 0.0:
                    time.sleep(delay)
                attempt += 1
                continue
            raise RuntimeError(f"HTTP {exc.code} {exc.reason} from {url}: {err_body.strip()[:800]}") from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.IncompleteRead) as exc:
            if attempt < max_retries:
                delay = (
                    0.0
                    if retry_base_delay_s <= 0.0
                    else retry_base_delay_s * (2**attempt) + random.uniform(0.0, 0.5)
                )
                print(
                    f"  ↻ [ollama] Transient network error on {model} ({exc}) — retrying in {delay:.1f}s (attempt {attempt + 1}/{max_retries})",
                    file=sys.stderr,
                )
                if delay > 0.0:
                    time.sleep(delay)
                attempt += 1
                continue
            raise

    raw_text = "".join(text_parts)
    text = strip_control_tokens(raw_text)
    thinking_text = "".join(thinking_parts)
    approx_in = _approx_tokens("".join(str(m.get("content") or "") for m in messages))
    resolved_in = int(in_tok or approx_in)
    resolved_out = int(out_tok or _approx_tokens(text))
    thoughts_tok = _approx_tokens(thinking_text) if thinking_text else 0
    return {
        "text": text,
        "thinking": thinking_text,
        "tool_calls": tool_calls,
        "input_tokens": resolved_in,
        "output_tokens": resolved_out,
        "thoughts_tokens": thoughts_tok,
        "cached_tokens": int(cached_tok),
        "total_tokens": resolved_in + resolved_out + thoughts_tok,
        "done_reason": done_reason,
        "model": model,
        "is_cloud": is_cloud,
    }


def ollama_chat_structured(
    model: str,
    system_instruction: str,
    user_prompt: str,
    schema: type[BaseModel] | dict[str, Any],
    *,
    messages: list[dict[str, Any]] | None = None,
    images: list[str] | None = None,
    think: bool | str | None = False,
    max_output_tokens: int = 16384,
    max_schema_retries: int = 3,
    timeout_s: float | None = None,
) -> tuple[Any, dict[str, Any]]:
    """Structured JSON / Pydantic generation via Ollama ``/api/chat`` with schema & repair retries."""
    is_pydantic = isinstance(schema, type) and issubclass(schema, BaseModel)
    schema_dict = (
        schema.model_json_schema()
        if is_pydantic
        else normalize_json_schema_for_ollama(schema)
    )
    expects_object = is_pydantic or schema_dict.get("type") == "object" or "properties" in schema_dict
    compact_schema = compact_json_schema_for_prompt(schema_dict)

    sys_text = (
        f"{system_instruction}\n\n"
        "[REQUIRED JSON OUTPUT SCHEMA]\n"
        "Respond strictly with a single valid JSON document conforming to this JSON Schema. "
        "Do not wrap output in markdown fences or commentary.\n"
        f"{compact_schema}"
    ).strip()

    conv: list[dict[str, Any]] = []
    if messages:
        for msg in messages:
            if msg.get("role") != "system":
                conv.append(dict(msg))
    conv.insert(0, {"role": "system", "content": sys_text})
    user_msg: dict[str, Any] = {"role": "user", "content": user_prompt}
    if images:
        user_msg["images"] = list(images)
    conv.append(user_msg)

    is_cloud_model = is_ollama_cloud_model(model)
    effective_max_output_tokens = (
        max(int(max_output_tokens), 32768) if is_cloud_model else int(max_output_tokens)
    )
    agg_usage = {
        "input_tokens": 0,
        "output_tokens": 0,
        "thoughts_tokens": 0,
        "cached_tokens": 0,
        "total_tokens": 0,
        "model": model,
        "is_cloud": is_cloud_model,
    }

    last_error: Exception | None = None
    repeat_penalty: float | None = None
    active_think = think
    base_conv = [dict(m) for m in conv]
    for attempt in range(max_schema_retries + 1):
        res = ollama_chat(
            model,
            conv,
            format_schema=schema_dict,
            think=active_think,
            max_output_tokens=effective_max_output_tokens,
            repeat_penalty=repeat_penalty,
            timeout_s=timeout_s,
        )
        for k in ("input_tokens", "output_tokens", "thoughts_tokens", "cached_tokens", "total_tokens"):
            agg_usage[k] += int(res.get(k) or 0)
        agg_usage["is_cloud"] = bool(res.get("is_cloud"))

        raw_text = str(res.get("text") or "").strip()
        is_level_model = is_ollama_level_think_model(model)
        if res.get("done_reason") == "length":
            print(
                f"  ⚠️ [ollama:{model}] Response hit token limit (done_reason=length) during structured output.",
                file=sys.stderr,
            )
            if is_level_model:
                active_think = "low"
                effective_max_output_tokens = min(32768, max(effective_max_output_tokens * 2, 16384))
            elif active_think is not False:
                active_think = False
        elif not raw_text and int(res.get("thoughts_tokens") or 0) > 0:
            if is_level_model:
                active_think = "low"
                effective_max_output_tokens = min(32768, max(effective_max_output_tokens * 2, 16384))
            elif active_think is not False:
                active_think = False

        json_str = extract_json_payload(raw_text)
        try:
            parsed = json.loads(json_str)
            if expects_object and isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], dict):
                parsed = parsed[0]
            validated = schema.model_validate(parsed) if is_pydantic else parsed
            return validated, agg_usage
        except ValidationError as exc:
            last_error = exc
            if attempt >= max_schema_retries:
                break
            issues = format_pydantic_errors_for_retry(exc, max_issues=24)
            print(
                f"  ⚠️ [ollama:{model}] Schema validation failed (attempt {attempt + 1}/{max_schema_retries + 1}); retrying with field fixes:\n{issues}",
                file=sys.stderr,
            )
            repeat_penalty = None
            conv = [dict(m) for m in base_conv]
            conv.append({"role": "assistant", "content": raw_text[:16000]})
            conv.append(
                {
                    "role": "user",
                    "content": (
                        "Your JSON failed schema validation. Fix ONLY these fields and output the complete valid JSON object:\n"
                        f"{issues}"
                    ),
                }
            )
        except Exception as exc:
            last_error = exc
            if attempt >= max_schema_retries:
                break
            print(
                f"  ⚠️ [ollama:{model}] Invalid JSON output ({exc}); retrying with strict JSON + repeat_penalty=1.15...",
                file=sys.stderr,
            )
            repeat_penalty = 1.15
            conv = [dict(m) for m in base_conv]
            conv.append({"role": "assistant", "content": raw_text[:8000]})
            conv.append(
                {
                    "role": "user",
                    "content": "Output MUST be a single valid JSON object strictly matching the required schema. No prose, no markdown fences, no trailing commas.",
                }
            )

    raise RuntimeError(f"Ollama structured output failed for {model}: {last_error}")


def _python_type_to_json_schema(ann: Any) -> dict[str, Any]:
    origin = typing.get_origin(ann)
    if origin is typing.Union or str(type(ann)) == "<class 'types.UnionType'>":
        args = [a for a in typing.get_args(ann) if a is not type(None)]
        if len(args) == 1:
            return _python_type_to_json_schema(args[0])
        return {"type": "string"}
    if origin in (list, tuple, set):
        args = typing.get_args(ann)
        item_schema = _python_type_to_json_schema(args[0]) if args else {"type": "string"}
        return {"type": "array", "items": item_schema}
    if origin is dict:
        return {"type": "object"}
    if ann is int:
        return {"type": "integer"}
    if ann is float:
        return {"type": "number"}
    if ann is bool:
        return {"type": "boolean"}
    return {"type": "string"}


def _extract_arg_docs(doc: str) -> dict[str, str]:
    descriptions: dict[str, str] = {}
    if not doc:
        return descriptions
    in_args = False
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("args:"):
            in_args = True
            continue
        if in_args:
            if not stripped or stripped.lower().startswith(("returns:", "raises:")):
                in_args = False
                continue
            if ":" in stripped:
                param_name, param_desc = stripped.split(":", 1)
                descriptions[param_name.strip()] = param_desc.strip()
    return descriptions


def callable_to_ollama_tool_schema(fn: Callable[..., Any]) -> dict[str, Any]:
    """Converts a Python tool function into an Ollama ``/api/chat`` tool definition."""
    doc = inspect.getdoc(fn) or ""
    summary = doc.split("Args:")[0].strip() or fn.__name__
    arg_docs = _extract_arg_docs(doc)
    sig = inspect.signature(fn)
    try:
        hints = typing.get_type_hints(fn)
    except Exception:
        hints = {}

    properties: dict[str, Any] = {}
    required: list[str] = []
    for name, param in sig.parameters.items():
        prop = _python_type_to_json_schema(hints.get(name, str))
        if name in arg_docs:
            prop["description"] = arg_docs[name]
        properties[name] = prop
        if param.default is inspect.Parameter.empty:
            required.append(name)

    return {
        "type": "function",
        "function": {
            "name": fn.__name__,
            "description": summary,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        },
    }


def _check_budget_stop_reason(
    budget_config: Any,
    *,
    model_calls: int,
    tool_calls: int,
    total_tokens: int,
) -> Any:
    from google.antigravity.types import StopReason

    if budget_config is None:
        return StopReason.UNSPECIFIED
    max_mc = getattr(budget_config, "max_model_calls", None)
    if isinstance(max_mc, int) and model_calls >= max_mc:
        return StopReason.MAX_MODEL_CALLS_EXCEEDED
    max_tc = getattr(budget_config, "max_tool_calls", None)
    if isinstance(max_tc, int) and tool_calls >= max_tc:
        return StopReason.MAX_TOOL_CALLS_EXCEEDED
    max_tt = getattr(budget_config, "max_total_tokens", None)
    if isinstance(max_tt, int) and total_tokens >= max_tt:
        return StopReason.MAX_TOTAL_TOKENS_EXCEEDED
    return StopReason.UNSPECIFIED


def default_message_char_budget(model: str | None = None) -> int:
    """Safe serialized character ceiling for conversation history inside active context window."""
    if model and is_ollama_cloud_model(model):
        return 120_000
    return min(int(_local_num_ctx() * 1.75), 56_000)


def _compact_tool_call_args(
    tc: dict[str, Any],
    fn_obj: dict[str, Any],
    *,
    target_keys: tuple[str, ...],
    min_chars: int,
    placeholder: str,
) -> dict[str, Any]:
    raw_args = fn_obj.get("arguments")
    if isinstance(raw_args, dict):
        tc_args = dict(raw_args)
        changed = False
        for key in target_keys:
            val = tc_args.get(key)
            if isinstance(val, str) and len(val) > min_chars:
                tc_args[key] = placeholder
                changed = True
        if not changed:
            return tc
        tc_out = dict(tc)
        tc_fn = dict(fn_obj)
        tc_fn["arguments"] = tc_args
        tc_out["function"] = tc_fn
        return tc_out
    if isinstance(raw_args, str) and len(raw_args) > min_chars:
        try:
            parsed_args = json.loads(raw_args)
        except Exception:
            return tc
        if not isinstance(parsed_args, dict):
            return tc
        changed = False
        for key in target_keys:
            val = parsed_args.get(key)
            if isinstance(val, str) and len(val) > min_chars:
                parsed_args[key] = placeholder
                changed = True
        if not changed:
            return tc
        tc_out = dict(tc)
        tc_fn = dict(fn_obj)
        tc_fn["arguments"] = parsed_args
        tc_out["function"] = tc_fn
        return tc_out
    return tc


def compact_ollama_messages(
    messages: list[dict[str, Any]],
    *,
    max_chars: int = 64_000,
    min_keep_tail: int = 4,
) -> list[dict[str, Any]]:
    """Compacts older Ollama conversation turns in-place while preserving messages[0] and recent turns.

    1. Replaces superseded script payloads (`write_screenplay`, `write_blender_script`,
       `patch_blender_script`), oversized prior draft snapshots, and superseded `images` strictly
       before the latest 2 messages.
    2. If total serialized characters still exceed ``max_chars``, drops oldest non-system turn
       groups cleanly (never splitting assistant ``tool_calls`` from their ``role='tool'`` results).
    """
    if len(messages) <= 2:
        return messages

    cutoff = len(messages) - 2
    last_user_idx = max(
        (i for i, m in enumerate(messages) if isinstance(m, dict) and m.get("role") == "user"),
        default=-1,
    )
    # Never wipe read_screenplay / read_blender_script chunks fetched during the
    # current active user turn (idx > last_user_idx); only compact reads from
    # strictly prior turns so multi-chunk reads don't thrash within a tool loop.
    read_cutoff = min(cutoff, last_user_idx) if last_user_idx > 0 else cutoff

    for idx in range(1, cutoff):
        msg = messages[idx]
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        if role == "assistant" and isinstance(msg.get("tool_calls"), list):
            new_calls = []
            for tc in msg["tool_calls"]:
                if not isinstance(tc, dict):
                    new_calls.append(tc)
                    continue
                fn_obj = tc.get("function")
                fn_name = fn_obj.get("name") if isinstance(fn_obj, dict) else ""
                if fn_name == "write_screenplay":
                    tc = _compact_tool_call_args(
                        tc,
                        fn_obj,
                        target_keys=("nss_content",),
                        min_chars=400,
                        placeholder="[previous screenplay draft compacted; latest version is saved on disk]",
                    )
                elif fn_name in ("write_blender_script", "patch_blender_script"):
                    tc = _compact_tool_call_args(
                        tc,
                        fn_obj,
                        target_keys=("code", "new_code", "replacement", "replacement_code", "target_code"),
                        min_chars=600,
                        placeholder="[compacted — call read_blender_script() before patching]",
                    )
                new_calls.append(tc)
            msg["tool_calls"] = new_calls
        elif role == "tool":
            tname = msg.get("tool_name") or msg.get("name")
            if idx < read_cutoff:
                if tname == "read_screenplay":
                    content = msg.get("content")
                    if isinstance(content, str) and len(content) > 4000:
                        msg["content"] = "[previous read_screenplay snapshot compacted; call read_screenplay() again if needed]"
                elif tname == "read_blender_script":
                    content = msg.get("content")
                    if isinstance(content, str) and len(content) > 6000:
                        msg["content"] = "[previous read_blender_script snapshot compacted; call read_blender_script() again if needed]"
        elif role == "user":
            if "images" in msg:
                msg.pop("images", None)
            content = msg.get("content")
            if isinstance(content, str) and len(content) > 6000:
                upper_c = content.upper()
                if (
                    "CURRENT SCREENPLAY" in upper_c
                    or "CURRENT ON-DISK SCREENPLAY" in upper_c
                    or "draft.nss.md" in content
                ):
                    msg["content"] = (
                        content[:1800]
                        + "\n...[previous screenplay body compacted; refer to latest draft]...\n"
                        + content[-800:]
                    )

    def _total_chars() -> int:
        return sum(len(json.dumps(m, ensure_ascii=False)) for m in messages)

    tail_keep = max(2, int(min_keep_tail))
    start_idx = 1 if (isinstance(messages[0], dict) and messages[0].get("role") == "system") else 0
    while _total_chars() > max_chars and (len(messages) - start_idx) > tail_keep:
        next_user_idx = next(
            (i for i in range(start_idx + 1, len(messages)) if messages[i].get("role") == "user"),
            None,
        )
        if next_user_idx is not None and (len(messages) - next_user_idx) >= min(tail_keep, 2):
            del messages[start_idx:next_user_idx]
            continue

        # Inside a single long tool-calling turn: keep messages[start_idx] (user) and drop the
        # oldest complete (assistant + subsequent tool*) group without breaking tool pairs.
        pair_start = start_idx + 1 if messages[start_idx].get("role") == "user" else start_idx
        if pair_start < len(messages) and messages[pair_start].get("role") == "assistant":
            pair_end = pair_start + 1
            while pair_end < len(messages) and messages[pair_end].get("role") == "tool":
                pair_end += 1
            if pair_end < len(messages) and (len(messages) - (pair_end - pair_start)) >= start_idx + 2:
                del messages[pair_start:pair_end]
                continue
        break

    # Strict role-order sanitizer: never leave an orphaned 'tool' right after 'system'.
    while len(messages) > start_idx and messages[start_idx].get("role") == "tool":
        del messages[start_idx]

    return messages


_PHANTOM_TOOL_ACTION_RE = re.compile(
    r"\b(i will|i'll|let me|now let me|applying|executing|patching|running|rewriting)\b"
    r".{0,80}\b(patch|script|blender|render|fix|build|write|query|update)\b",
    re.IGNORECASE | re.DOTALL,
)


def _looks_like_phantom_tool_turn(text: str) -> bool:
    """True when a 0-tool-call reply claims phase completion or narrates tool actions in prose."""
    if not text:
        return False
    if "[PHASE_COMPLETE:" in text:
        return True
    return bool(_PHANTOM_TOOL_ACTION_RE.search(text))


def ollama_chat_with_tools(
    model: str,
    messages: list[dict[str, Any]],
    tools: list[Callable[..., Any]],
    *,
    max_tool_rounds: int = 12,
    think: bool | str | None = None,
    max_output_tokens: int | None = None,
    budget_config: Any = None,
    cumulative_calls: int = 0,
    cumulative_tool_calls: int = 0,
    cumulative_tokens: int = 0,
    on_chunk: Callable[[str], None] | None = None,
    wrapup_nudge: str | None = None,
    no_tool_call_nudge: str | None = None,
) -> dict[str, Any]:
    """Multi-turn Ollama ``/api/chat`` tool-calling loop executing local Python callables."""
    from google.antigravity.types import StopReason

    tool_schemas = [callable_to_ollama_tool_schema(fn) for fn in tools]
    tool_map = {fn.__name__: fn for fn in tools}

    agg = {
        "input_tokens": 0,
        "output_tokens": 0,
        "thoughts_tokens": 0,
        "cached_tokens": 0,
        "total_tokens": 0,
        "model": model,
        "is_cloud": is_ollama_cloud_model(model),
    }
    model_calls = int(cumulative_calls)
    tool_call_count = int(cumulative_tool_calls)
    running_tokens = int(cumulative_tokens)
    final_texts: list[str] = []
    stop_reason = StopReason.UNSPECIFIED
    active_think = think
    active_max_output_tokens = max_output_tokens
    active_repeat_penalty: float | None = None
    empty_turn_retries = 0
    rep_loop_retries = 0
    no_tool_nudge_retries = 0
    turn_tool_calls = 0
    hit_round_cap = False
    msg_char_budget = default_message_char_budget(model)

    for _round_idx in range(max_tool_rounds):
        compact_ollama_messages(messages, max_chars=msg_char_budget)
        pre_stop = _check_budget_stop_reason(
            budget_config,
            model_calls=model_calls,
            tool_calls=tool_call_count,
            total_tokens=running_tokens,
        )
        if pre_stop != StopReason.UNSPECIFIED:
            stop_reason = pre_stop
            break

        overflow_retried = False
        while True:
            try:
                res = ollama_chat(
                    model,
                    messages,
                    tools=tool_schemas if tool_schemas else None,
                    think=active_think,
                    max_output_tokens=active_max_output_tokens,
                    repeat_penalty=active_repeat_penalty,
                    on_chunk=on_chunk,
                )
                break
            except RuntimeError as exc:
                err_low = str(exc).lower()
                is_ctx_overflow = (
                    "exceeds the available context size" in err_low
                    or "context length" in err_low
                    or "context size" in err_low
                )
                if not is_ctx_overflow or overflow_retried:
                    raise
                overflow_retried = True
                # Emergency history compaction + image strip before retrying once
                has_older_history = len(messages) > 2
                for idx in range(0, max(0, len(messages) - 1)):
                    if isinstance(messages[idx], dict) and "images" in messages[idx]:
                        messages[idx].pop("images", None)
                if not has_older_history and messages and isinstance(messages[-1], dict):
                    messages[-1].pop("images", None)
                msg_char_budget = max(16_000, int(msg_char_budget * 0.65))
                compact_ollama_messages(
                    messages,
                    max_chars=max(16_000, int(msg_char_budget * 0.85)),
                    min_keep_tail=2,
                )
                print(
                    f"  ⚠️ [ollama:{model}] Context window overflow; compacted history to {msg_char_budget:,} chars and retrying...",
                    file=sys.stderr,
                )
        model_calls += 1
        for k in ("input_tokens", "output_tokens", "thoughts_tokens", "cached_tokens", "total_tokens"):
            agg[k] += int(res.get(k) or 0)
        running_tokens += int(res.get("total_tokens") or 0)
        agg["is_cloud"] = bool(res.get("is_cloud"))

        raw_text = str(res.get("text") or "")
        calls = res.get("tool_calls") or []
        if res.get("done_reason") == "repetition_loop" and not calls:
            if rep_loop_retries < 1:
                rep_loop_retries += 1
                active_repeat_penalty = 1.18
                active_think = False
                compact_ollama_messages(
                    messages,
                    max_chars=max(16_000, int(msg_char_budget * 0.7)),
                    min_keep_tail=2,
                )
                print(
                    f"  ⚠️ [ollama:{model}] Retrying after repetition loop with repeat_penalty={active_repeat_penalty}...",
                    file=sys.stderr,
                )
                continue
            post_stop = _check_budget_stop_reason(
                budget_config,
                model_calls=model_calls,
                tool_calls=tool_call_count,
                total_tokens=running_tokens,
            )
            if post_stop != StopReason.UNSPECIFIED:
                stop_reason = post_stop
            break
        if not calls and not raw_text.strip():
            is_level_model = is_ollama_level_think_model(model)
            min_think = "low" if is_level_model else False
            if active_think != min_think and (
                res.get("done_reason") == "length" or int(res.get("thoughts_tokens") or 0) > 0
            ):
                print(
                    f"  ⚠️ [ollama:{model}] Empty tool/text output after thinking (done_reason={res.get('done_reason')}); retrying with think={min_think!r}...",
                    file=sys.stderr,
                )
                active_think = min_think
                if is_level_model and active_max_output_tokens is not None and int(active_max_output_tokens) < 16384:
                    active_max_output_tokens = min(32768, max(int(active_max_output_tokens) * 2, 16384))
                continue
            if empty_turn_retries < 1:
                empty_turn_retries += 1
                print(
                    f"  ⚠️ [ollama:{model}] Empty assistant turn (no content or tool_calls; thoughts={res.get('thoughts_tokens')}); retrying once...",
                    file=sys.stderr,
                )
                active_think = min_think
                if is_level_model and active_max_output_tokens is not None and int(active_max_output_tokens) < 16384:
                    active_max_output_tokens = min(32768, max(int(active_max_output_tokens) * 2, 16384))
                continue
            post_stop = _check_budget_stop_reason(
                budget_config,
                model_calls=model_calls,
                tool_calls=tool_call_count,
                total_tokens=running_tokens,
            )
            if post_stop != StopReason.UNSPECIFIED:
                stop_reason = post_stop
            break

        assistant_msg: dict[str, Any] = {
            "role": "assistant",
            "content": raw_text,
        }
        if calls:
            assistant_msg["tool_calls"] = calls
        messages.append(assistant_msg)
        if raw_text:
            final_texts.append(raw_text)

        if not calls:
            post_stop = _check_budget_stop_reason(
                budget_config,
                model_calls=model_calls,
                tool_calls=tool_call_count,
                total_tokens=running_tokens,
            )
            if post_stop != StopReason.UNSPECIFIED:
                stop_reason = post_stop
                break
            if (
                no_tool_call_nudge
                and tools
                and turn_tool_calls == 0
                and no_tool_nudge_retries < 1
                and _looks_like_phantom_tool_turn(raw_text)
            ):
                no_tool_nudge_retries += 1
                if raw_text and final_texts and final_texts[-1] == raw_text:
                    final_texts.pop()
                messages.append({"role": "user", "content": no_tool_call_nudge})
                print(
                    f"  ⚠️ [ollama:{model}] Phantom completion with 0 tool calls; nudging model to invoke tools...",
                    file=sys.stderr,
                )
                continue
            break

        for tc in calls:
            fn_obj = tc.get("function") if isinstance(tc, dict) else {}
            fn_name = str((fn_obj or {}).get("name") or "")
            raw_args = (fn_obj or {}).get("arguments")
            if isinstance(raw_args, str):
                try:
                    parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                except Exception:
                    parsed_args = {}
            elif isinstance(raw_args, dict):
                parsed_args = raw_args
            else:
                parsed_args = {}

            tool_fn = tool_map.get(fn_name)
            if tool_fn is None:
                tool_output = f"Error: Unknown tool '{fn_name}'."
            else:
                try:
                    tool_output = str(tool_fn(**parsed_args))
                except Exception as exc:
                    tool_output = f"Error executing {fn_name}: {exc}"
            tool_call_count += 1
            turn_tool_calls += 1
            messages.append(
                {
                    "role": "tool",
                    "tool_name": fn_name,
                    "name": fn_name,
                    "content": tool_output,
                }
            )

        if wrapup_nudge and max_tool_rounds >= 4 and _round_idx == max_tool_rounds - 3 and messages:
            messages[-1]["content"] = (
                f"{messages[-1].get('content') or ''}\n\n[SYSTEM NOTICE: {wrapup_nudge}]"
            )

        mid_stop = _check_budget_stop_reason(
            budget_config,
            model_calls=model_calls,
            tool_calls=tool_call_count,
            total_tokens=running_tokens,
        )
        if mid_stop != StopReason.UNSPECIFIED:
            stop_reason = mid_stop
            break

        if _round_idx == max_tool_rounds - 1:
            hit_round_cap = True
            print(
                f"  ⚠️ [ollama:{model}] Reached max_tool_rounds={max_tool_rounds} while tool calls were still active.",
                file=sys.stderr,
            )

    return {
        "text": "\n".join(t for t in final_texts if t).strip(),
        "usage": agg,
        "model_calls": model_calls,
        "tool_calls": tool_call_count,
        "stop_reason": stop_reason,
        "hit_round_cap": hit_round_cap,
    }


def hash_ngram_embedding(text: str, dim: int = 256) -> list[float]:
    """Deterministic local n-gram hash fallback embedding when no local Ollama daemon is available."""
    vec = [0.0] * dim
    norm_txt = re.sub(r"\s+", " ", (text or "").lower()).strip()
    if not norm_txt:
        return vec
    padded = f"^{norm_txt}$"
    for i in range(max(1, len(padded) - 2)):
        gram = padded[i : i + 3]
        digest = hashlib.sha1(gram.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm > 0 else vec


def ollama_embed(
    texts: list[str],
    *,
    model: str | None = None,
    host: str | None = None,
    timeout_s: float = 60.0,
    max_retries: int = 2,
) -> list[list[float]]:
    """Batch embeddings via local ``OLLAMA_HOST/api/embed`` with deterministic hash fallback."""
    global _EMBED_FALLBACK_WARNED
    if not texts:
        return []
    emb_model = (
        model
        if model is not None
        else (
            os.environ.get("OLLAMA_EMBEDDING_MODEL")
            or DEFAULT_OLLAMA_EMBEDDING_MODEL
        )
    ).strip()
    if not emb_model:
        return [hash_ngram_embedding(t) for t in texts]

    base_host = (host or os.environ.get("OLLAMA_HOST") or DEFAULT_OLLAMA_HOST).strip().rstrip("/")
    url = f"{base_host}/api/embed"
    all_vecs: list[list[float]] = []

    for start in range(0, len(texts), 100):
        chunk = texts[start : start + 100]
        payload = json.dumps({"model": emb_model, "input": chunk}).encode("utf-8")
        attempt = 0
        while True:
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                raw_vecs = data.get("embeddings") or []
                for vec in raw_vecs:
                    floats = [float(x) for x in vec]
                    norm = math.sqrt(sum(v * v for v in floats))
                    all_vecs.append([v / norm for v in floats] if norm > 0 else floats)
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    if not _EMBED_FALLBACK_WARNED:
                        _EMBED_FALLBACK_WARNED = True
                        print(
                            f"  ⚠️ Local embedding model '{emb_model}' not found at {url}; falling back to local hash embeddings.",
                            file=sys.stderr,
                        )
                    return [hash_ngram_embedding(t) for t in texts]
                if exc.code in _TRANSIENT_HTTP_STATUSES and attempt < max_retries:
                    attempt += 1
                    time.sleep(0.5 * attempt)
                    continue
                raise RuntimeError(f"HTTP {exc.code} from {url}") from exc
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                if attempt < max_retries:
                    attempt += 1
                    time.sleep(0.5 * attempt)
                    continue
                if not _EMBED_FALLBACK_WARNED:
                    _EMBED_FALLBACK_WARNED = True
                    print(
                        f"  ⚠️ Local Ollama embed unreachable at {url} ({exc}); falling back to local hash embeddings.",
                        file=sys.stderr,
                    )
                return [hash_ngram_embedding(t) for t in texts]

    return all_vecs
