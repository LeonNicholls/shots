"""Unified structured-JSON LLM client for the v2 declarative Blender set generator.

Supports Gemini (`google-genai`), local Ollama, and Ollama Cloud via `ollama_adapter`
with defensive JSON parsing, schema validation retries, cost tracking, and
automatic vision capability checks. Zero Antigravity Agent / tool-calling dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any

from ollama_adapter import (
    encode_image_for_ollama,
    is_ollama_cloud_model,
    is_ollama_level_think_model,
    lookup_ollama_cloud_rate,
    model_supports_vision,
    ollama_chat_structured,
    resolve_overlord_model_target,
    resolve_overlord_provider,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]

# USD per 1M tokens (Nov 2026 rates; Flex is 50% off; cached input is 5% on Gemini 4 / Helium, 10% on Gemini 3.x)
_MODEL_RATES_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-4-carbon": (2.00, 10.00),
    "gemini-4-argon": (2.00, 10.00),
    "gemini-4-neon": (3.00, 15.00),
    "gemini-helium": (1.50, 7.50),
    "gemini-helium": (1.50, 7.50),
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-helium": (0.30, 2.50),
    "gemini-decision-2": (0.10, 0.0),
}


@dataclass
class LLMResult:
    data: dict[str, Any]
    raw_text: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    thoughts_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0
    provider: str = "gemini"
    model: str = ""
    skipped: bool = False
    skip_reason: str | None = None


def resolve_service_tier(explicit: str | None = None) -> str | None:
    """Resolves service tier ('flex', 'priority', or None) from arg or env."""
    raw = (
        (explicit or "")
        or os.environ.get("OVERLORD_SERVICE_TIER")
        or os.environ.get("GEMINI_SERVICE_TIER")
        or ""
    ).strip().lower()
    if raw in ("flex", "priority"):
        return raw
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


def estimate_usd_cost(
    model: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    *,
    cached_tokens: int = 0,
    service_tier: str | None = None,
    provider: str | None = None,
) -> float:
    """Estimates USD spend for Gemini, Ollama Cloud, or local ($0.00) models."""
    cached = min(max(0, int(input_tokens or 0)), max(0, int(cached_tokens or 0)))
    uncached = max(0, int(input_tokens or 0) - cached)
    out_cnt = max(0, int(output_tokens or 0))
    prov = (provider or "").strip().lower()
    if is_ollama_cloud_model(model) or prov == "ollama-cloud":
        rate_in, rate_cached, rate_out = lookup_ollama_cloud_rate(model)
        return ((uncached * rate_in) + (cached * rate_cached) + (out_cnt * rate_out)) / 1_000_000.0
    model_low = str(model or "").strip().lower()
    if prov == "ollama" or model_low.startswith("muse-glimmer") or (":" in model_low and not model_low.startswith("gemini")):
        return 0.0

    rate_in, rate_out = _MODEL_RATES_PER_1M.get(model, (1.50, 7.50))
    cache_mult = 0.05 if str(model or "").strip().lower().startswith(("gemini-4", "gemini-helium")) else 0.10
    cost = ((uncached * rate_in) + (cached * rate_in * cache_mult) + (out_cnt * rate_out)) / 1_000_000.0
    if (service_tier or "").lower() == "flex" and model != "gemini-decision-2":
        cost *= 0.5
    return cost


def log_usage_event(
    pipeline: str,
    purpose: str,
    model: str,
    *,
    input_tokens: int = 0,
    output_tokens: int = 0,
    thoughts_tokens: int = 0,
    total_tokens: int = 0,
    cached_tokens: int = 0,
    service_tier: str | None = None,
    session_id: str | None = None,
    provider: str | None = None,
) -> None:
    """Appends a best-effort unified usage record to output/usage_ledger.jsonl."""
    try:
        ledger_path = Path(
            os.environ.get("SHOTS_USAGE_LEDGER_PATH")
            or (_REPO_ROOT / "output" / "usage_ledger.jsonl")
        )
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        in_tok = int(input_tokens or 0)
        out_tok = int(output_tokens or 0)
        th_tok = int(thoughts_tokens or 0)
        tot_tok = int(total_tokens or (in_tok + out_tok + th_tok))
        billed_out = out_tok + th_tok if (out_tok or th_tok) else max(0, tot_tok - in_tok)
        prov = (provider or "").strip().lower() or None
        if prov == "ollama" and is_ollama_cloud_model(model):
            prov = "ollama-cloud"
        est_cost = estimate_usd_cost(
            model,
            in_tok,
            billed_out,
            cached_tokens=int(cached_tokens or 0),
            service_tier=service_tier,
            provider=prov,
        )
        event = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "pipeline": pipeline,
            "purpose": purpose,
            "model": model,
            "service_tier": service_tier or "standard",
            "tokens": {
                "input": in_tok,
                "output": out_tok,
                "thoughts": th_tok,
                "cached": int(cached_tokens or 0),
                "total": tot_tok,
            },
            "estimated_cost": round(est_cost, 6),
        }
        if prov:
            event["provider"] = prov
        if session_id:
            event["session_id"] = session_id
        with open(ledger_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
    except Exception:
        pass


def _extract_json_dict(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise
        parsed = json.loads(text[start : end + 1])
    if isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], dict):
        parsed = parsed[0]
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object, got {type(parsed).__name__}")
    return parsed


def _call_gemini_structured(
    system_prompt: str,
    user_prompt: str,
    json_schema: dict[str, Any],
    *,
    model: str,
    images: list[str] | None = None,
    temperature: float = 0.2,
    max_json_retries: int = 2,
    api_key: str | None = None,
    purpose: str = "set_blueprint",
    session_id: str | None = None,
) -> LLMResult:
    from google import genai
    from google.genai import types

    key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not configured for Gemini structured generation.")

    client = genai.Client(api_key=key)
    tier = resolve_service_tier()
    http_opts = gemini_cache_off_http_options(model, timeout_ms=240_000)

    contents: list[Any] = [user_prompt]
    if images:
        from PIL import Image

        for img_path in images:
            if img_path and os.path.exists(img_path):
                contents.append(Image.open(img_path))

    total_in = 0
    total_out = 0
    total_thoughts = 0
    total_cached = 0
    last_err: Exception | None = None
    active_contents = list(contents)

    for attempt in range(max_json_retries + 1):
        cfg_kwargs: dict[str, Any] = {
            "system_instruction": system_prompt,
            "temperature": temperature,
            "response_mime_type": "application/json",
            "response_json_schema": json_schema,
        }
        if http_opts is not None:
            cfg_kwargs["http_options"] = http_opts
        if "flash-lite" in model.lower():
            cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL)

        response = client.models.generate_content(
            model=model,
            contents=active_contents,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )

        usage = getattr(response, "usage_metadata", None)
        if usage is not None:
            total_in += int(getattr(usage, "prompt_token_count", 0) or 0)
            total_out += int(getattr(usage, "candidates_token_count", 0) or 0)
            total_thoughts += int(getattr(usage, "thoughts_token_count", 0) or 0)
            total_cached += int(getattr(usage, "cached_content_token_count", 0) or 0)

        raw_text = (getattr(response, "text", None) or "").strip()
        try:
            data = _extract_json_dict(raw_text)
            cost = estimate_usd_cost(
                model,
                total_in,
                total_out + total_thoughts,
                cached_tokens=total_cached,
                service_tier=tier,
                provider="gemini",
            )
            log_usage_event(
                "overlord_v2",
                purpose,
                model,
                input_tokens=total_in,
                output_tokens=total_out,
                thoughts_tokens=total_thoughts,
                cached_tokens=total_cached,
                service_tier=tier,
                session_id=session_id,
                provider="gemini",
            )
            return LLMResult(
                data=data,
                raw_text=raw_text,
                input_tokens=total_in,
                output_tokens=total_out,
                thoughts_tokens=total_thoughts,
                cached_tokens=total_cached,
                cost_usd=cost,
                provider="gemini",
                model=model,
            )
        except Exception as exc:
            last_err = exc
            if attempt >= max_json_retries:
                break
            active_contents = list(contents) + [
                f"Previous output was not valid JSON ({exc}). Return ONLY a valid JSON object matching the schema.\nPrevious snippet:\n{raw_text[:2000]}"
            ]

    raise RuntimeError(f"Gemini structured JSON failed after {max_json_retries + 1} attempts: {last_err}")


def _call_ollama_structured(
    system_prompt: str,
    user_prompt: str,
    json_schema: dict[str, Any],
    *,
    model: str,
    mode: str,
    role: str = "planner",
    images: list[str] | None = None,
    max_json_retries: int = 2,
    purpose: str = "set_blueprint",
    session_id: str | None = None,
) -> LLMResult:
    encoded_imgs: list[str] | None = None
    if images:
        if model_supports_vision(model):
            encoded_imgs = [encode_image_for_ollama(p) for p in images if p and os.path.exists(p)]
            if encoded_imgs:
                print(f"[LLMClient] Attaching {len(encoded_imgs)} image(s) to Ollama model '{model}' ({purpose}).")
            else:
                encoded_imgs = None
        else:
            print(f"[LLMClient] Skipping {len(images)} image(s) for '{model}' (previously rejected vision inputs); running text-only.")

    if role == "planner" and purpose == "set_blueprint" and is_ollama_level_think_model(model):
        think_val: bool | str = "medium"
        max_out = 24576
        timeout_val = 420.0
    else:
        think_val = False
        max_out = 16384
        timeout_val = 300.0

    try:
        data, usage = ollama_chat_structured(
            model,
            system_prompt,
            user_prompt,
            json_schema,
            images=encoded_imgs,
            think=think_val,
            max_output_tokens=max_out,
            max_schema_retries=max_json_retries,
            timeout_s=timeout_val,
        )
    except Exception as exc:
        err_l = str(exc).lower()
        if encoded_imgs and ("400" in err_l or "vision" in err_l or "image" in err_l or "missing" in err_l):
            print(f"[LLMClient] Vision fallback: '{model}' rejected image input ({exc}); retrying text-only.")
            data, usage = ollama_chat_structured(
                model,
                system_prompt,
                user_prompt,
                json_schema,
                images=None,
                think=think_val,
                max_output_tokens=max_out,
                max_schema_retries=max_json_retries,
                timeout_s=timeout_val,
            )
        else:
            raise
    if not isinstance(data, dict):
        raise RuntimeError(f"Ollama returned non-object JSON payload: {type(data).__name__}")

    in_tok = int(usage.get("input_tokens") or 0)
    out_tok = int(usage.get("output_tokens") or 0)
    th_tok = int(usage.get("thoughts_tokens") or 0)
    cached_tok = int(usage.get("cached_tokens") or 0)
    cost = estimate_usd_cost(
        model,
        in_tok,
        out_tok + th_tok,
        cached_tokens=cached_tok,
        provider=mode,
    )
    log_usage_event(
        "overlord_v2",
        purpose,
        model,
        input_tokens=in_tok,
        output_tokens=out_tok,
        thoughts_tokens=th_tok,
        cached_tokens=cached_tok,
        session_id=session_id,
        provider=mode,
    )
    return LLMResult(
        data=data,
        raw_text=json.dumps(data),
        input_tokens=in_tok,
        output_tokens=out_tok,
        thoughts_tokens=th_tok,
        cached_tokens=cached_tok,
        cost_usd=cost,
        provider=mode,
        model=model,
    )


def generate_structured_json(
    system_prompt: str,
    user_prompt: str,
    json_schema: dict[str, Any],
    *,
    provider: str | None = None,
    model: str | None = None,
    role: str = "planner",
    images: list[str] | None = None,
    temperature: float = 0.2,
    max_json_retries: int = 2,
    api_key: str | None = None,
    purpose: str = "set_blueprint",
    session_id: str | None = None,
) -> LLMResult:
    """Generates a schema-constrained JSON dict via Gemini, local Ollama, or Ollama Cloud."""
    target = resolve_overlord_model_target(
        role=role,
        provider=resolve_overlord_provider(provider),
        explicit_model=model,
    )
    eff_mode = target["mode"]
    eff_model = target["model"]

    if eff_mode == "gemini":
        return _call_gemini_structured(
            system_prompt,
            user_prompt,
            json_schema,
            model=eff_model,
            images=images,
            temperature=temperature,
            max_json_retries=max_json_retries,
            api_key=api_key,
            purpose=purpose,
            session_id=session_id,
        )

    return _call_ollama_structured(
        system_prompt,
        user_prompt,
        json_schema,
        model=eff_model,
        mode=eff_mode,
        role=role,
        images=images,
        max_json_retries=max_json_retries,
        purpose=purpose,
        session_id=session_id,
    )


def run_vision_review(
    system_prompt: str,
    user_prompt: str,
    images: list[str],
    json_schema: dict[str, Any],
    *,
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    session_id: str | None = None,
) -> LLMResult:
    """Runs a single VLM review pass, returning a skipped result if vision is unsupported."""
    target = resolve_overlord_model_target(
        role="vision",
        provider=resolve_overlord_provider(provider),
        explicit_model=model,
    )
    eff_mode = target["mode"]
    eff_model = target["model"]

    if eff_mode != "gemini" and not model_supports_vision(eff_model):
        return LLMResult(
            data={"status": "PASS", "summary": f"Vision skipped: '{eff_model}' lacks vision support.", "issues": [], "patches": []},
            provider=eff_mode,
            model=eff_model,
            skipped=True,
            skip_reason=f"Model '{eff_model}' does not support vision inputs.",
        )

    valid_images = [p for p in images if p and os.path.exists(p)]
    if not valid_images:
        return LLMResult(
            data={"status": "PASS", "summary": "Vision skipped: no rendered images found.", "issues": [], "patches": []},
            provider=eff_mode,
            model=eff_model,
            skipped=True,
            skip_reason="No rendered images found.",
        )

    try:
        return generate_structured_json(
            system_prompt,
            user_prompt,
            json_schema,
            provider=eff_mode,
            model=eff_model,
            role="vision",
            images=valid_images,
            temperature=0.1,
            api_key=api_key,
            purpose="staging_review",
            session_id=session_id,
        )
    except Exception as exc:
        if eff_mode != "gemini" and not model_supports_vision(eff_model):
            return LLMResult(
                data={"status": "PASS", "summary": f"Vision skipped: {exc}", "issues": [], "patches": []},
                provider=eff_mode,
                model=eff_model,
                skipped=True,
                skip_reason=str(exc),
            )
        raise
