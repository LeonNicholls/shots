"""Provider-agnostic tiered ModelRouter, prefix caching tracker, and cost estimator."""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import math
import os
import random
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable


class ModelTier(str, Enum):
    FRONTIER = "frontier"
    WORKHORSE = "workhorse"
    FAST = "fast"
    DECISION = "decision"


class BudgetExceededError(RuntimeError):
    """Raised before executing an LLM call that would breach max_cost_usd."""


@dataclass
class PromptPacket:
    stable_prefix: str
    dynamic_suffix: str
    purpose: str
    tier: str = ModelTier.WORKHORSE.value
    response_json: bool = False
    temperature: float = 0.7
    min_p: float | None = None
    max_output_tokens: int = 4096
    thinking_budget: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    cache_control: str | None = None


@dataclass
class LLMResponse:
    text: str
    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    thoughts_tokens: int
    estimated_cost_usd: float
    prefix_hash: str
    raw_json: Any = None
    finish_reason: str = ""


@dataclass
class DecisionResponse:
    answers: dict[str, Any]
    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float


_OLLAMA_SYSTEMONE_MODELS = frozenset({"nimble", "tev1", "clef", "clef-flash"})
_OLLAMA_CLOUD_SUFFIX_RE = re.compile(r"[:\-]cloud$", re.IGNORECASE)
_OLLAMA_CLOUD_OFF_PEAK_MODELS = frozenset({"deepseek-v4.1-flash", "deepseek-v4-pro"})
_THINK_LEVEL_HINT_RE = re.compile(r"\b(low|medium|high|xhigh|level|effort|must be|one of)\b", re.IGNORECASE)
DEFAULT_OLLAMA_CONTEXT_LENGTH = 32768
# Pay-as-you-go rates (USD per 1M tokens: input, cached_input, output)
_OLLAMA_CLOUD_RATES_PER_1M: dict[str, tuple[float, float, float]] = {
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
}


def is_ollama_decision_model(model: str) -> bool:
    """Return True when the model is an Ollama System One decision model."""
    return model.strip().lower().split(":", 1)[0] in _OLLAMA_SYSTEMONE_MODELS


def is_ollama_cloud_model(model: str) -> bool:
    """Return True when a model tag selects Ollama Cloud (:cloud or -cloud suffix)."""
    clean = model.strip().lower()
    return clean.endswith(":cloud") or clean.endswith("-cloud")


def is_ollama_level_think_model(model: str | None) -> bool:
    """Return True for models requiring effort-level `think` strings instead of boolean `False`."""
    clean = str(model or "").strip().lower()
    return "gpt-oss" in clean or "muse-glimmer" in clean


def _is_think_level_required_error(err_low: str, wire_model: str) -> bool:
    if is_ollama_level_think_model(wire_model):
        return True
    if "does not support" in err_low or "unsupported" in err_low:
        return False
    return bool(_THINK_LEVEL_HINT_RE.search(err_low))


def _local_ollama_num_ctx() -> int:
    raw = os.environ.get("OLLAMA_CONTEXT_LENGTH", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return DEFAULT_OLLAMA_CONTEXT_LENGTH


def strip_ollama_cloud_suffix(model: str) -> str:
    """Strip trailing :cloud or -cloud tag for Ollama direct cloud API calls."""
    return _OLLAMA_CLOUD_SUFFIX_RE.sub("", model.strip())


def is_ollama_cloud_off_peak(now_utc: datetime | None = None) -> bool:
    """Off-peak rates apply outside 12:00-18:00 UTC on weekdays and all day on weekends."""
    dt = now_utc or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    if dt.weekday() >= 5:
        return True
    return not (12 <= dt.hour < 18)


def lookup_ollama_cloud_rate(model: str, *, now_utc: datetime | None = None) -> tuple[float, float, float]:
    """Return Pay-As-You-Go (input, cached_input, output) USD per 1M tokens for an Ollama Cloud model."""
    base = strip_ollama_cloud_suffix(model).lower()
    matched_key = ""
    if base in _OLLAMA_CLOUD_RATES_PER_1M:
        matched_key = base
    else:
        stem = base.split(":", 1)[0]
        if stem in _OLLAMA_CLOUD_RATES_PER_1M:
            matched_key = stem
    rates = _OLLAMA_CLOUD_RATES_PER_1M.get(matched_key, (0.50, 0.05, 2.00))
    if matched_key in _OLLAMA_CLOUD_OFF_PEAK_MODELS and is_ollama_cloud_off_peak(now_utc):
        return (rates[0] * 0.5, rates[1] * 0.5, rates[2] * 0.5)
    return rates


_DYNAMIC_PREFIX_PATTERNS = [
    ("iso_timestamp", re.compile(r"\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}")),
    ("step_id", re.compile(r"\bstep_id\s*[=:]")),
    ("run_id", re.compile(r"\brun_id\s*[=:]")),
    ("timestamp_kv", re.compile(r"\btimestamp\s*[=:]")),
]


def load_dotenv_file(env_path: str | Path | None = None) -> dict[str, str]:
    """Load KEY=VALUE pairs from a .env file into os.environ without overwriting existing vars."""
    target = Path(env_path) if env_path is not None else (Path(__file__).resolve().parents[3] / ".env")
    loaded: dict[str, str] = {}
    if not target.exists():
        return loaded

    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, raw_val = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        val = raw_val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        elif "#" in val:
            val = val.split("#", 1)[0].strip()
        loaded[key] = val
        os.environ.setdefault(key, val)
    return loaded


def validate_prefix_stability(stable_prefix: str) -> list[str]:
    """Return warning codes if dynamic identifiers leaked into stable_prefix."""
    warnings: list[str] = []
    for name, pat in _DYNAMIC_PREFIX_PATTERNS:
        if pat.search(stable_prefix):
            warnings.append(f"PREFIX_UNSTABLE:{name}")
    return warnings


_CONTROL_TOKEN_RE = re.compile(r"<\|[^|>\n]{1,80}\|>")
_THOUGHT_END_MARKER_RE = re.compile(
    r"(?:</(?:think|thought|reasoning)>|<\|(?:/think|end_of_thought|thought_end|response|final|channel:final)\|>)",
    re.IGNORECASE,
)
_BARE_THINKRESPONSE_RE = re.compile(
    r"thinkresponse(?=\s*(?:INT\.|EXT\.|INT\./EXT\.|EXT\./INT\.|I/E\.|EST\.|[\[{]|```))",
    re.IGNORECASE,
)


def _strip_control_tokens(raw: str) -> str:
    for marker_re in (_THOUGHT_END_MARKER_RE, _BARE_THINKRESPONSE_RE):
        matches = list(marker_re.finditer(raw))
        if matches and raw[matches[-1].end() :].strip():
            raw = raw[matches[-1].end() :]
    return _CONTROL_TOKEN_RE.sub("", raw)


_FENCED_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


def _strip_json_fences(raw: str) -> str:
    txt = _strip_control_tokens(raw).strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    return txt


def _extract_embedded_json(candidate: str) -> Any | None:
    """Extract the largest valid JSON object/list from fenced blocks or mixed prose output."""
    for raw_block in reversed(_FENCED_JSON_BLOCK_RE.findall(candidate)):
        blk = raw_block.strip()
        if not blk:
            continue
        for attempt in (blk, re.sub(r",\s*([}\]])", r"\1", blk)):
            try:
                obj = json.loads(attempt)
                if isinstance(obj, (dict, list)):
                    return obj
            except json.JSONDecodeError:
                continue

    decoder = json.JSONDecoder()
    stripped = candidate.lstrip()
    if stripped.startswith(("{", "[")):
        try:
            obj, _ = decoder.raw_decode(stripped, 0)
            if isinstance(obj, (dict, list)):
                return obj
        except json.JSONDecodeError:
            return None
        return None

    brace_count = 0
    bracket_count = 0
    max_end = 0
    matches: list[tuple[int, bool, Any]] = []
    for m in re.finditer(r"[\[{]", candidate):
        if m.start() < max_end:
            continue
        ch = m.group(0)
        if ch == "{":
            if brace_count >= 64:
                continue
            brace_count += 1
        else:
            if bracket_count >= 64:
                continue
            bracket_count += 1
        if brace_count >= 64 and bracket_count >= 64:
            break
        try:
            obj, end = decoder.raw_decode(candidate, m.start())
        except json.JSONDecodeError:
            continue
        if isinstance(obj, (dict, list)):
            max_end = max(max_end, end)
            matches.append((end - m.start(), isinstance(obj, dict), obj))
    if not matches:
        return None
    return max(matches, key=lambda item: (item[0], item[1]))[2]


def _approx_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4) if text else 0


def is_gemini_4_model(model: str) -> bool:
    """Return True when the model identifier targets Gemini 4 or Gemini Helium."""
    return str(model or "").strip().lower().startswith(("gemini-4", "gemini-helium"))


def _uses_gemini_thinking_level(model: str) -> bool:
    """Return True for Gemini 4 models controlled via thinkingLevel rather than numeric thinkingBudget."""
    return str(model or "").strip().lower().startswith("gemini-4")


_GEMINI4_MIN_CACHEABLE_PREFIX_TOKENS = 3500
_GEMINI4_CACHE_REFRESH_S = 240.0
_GEMINI_ONE_OFF_PURPOSES = frozenset(
    {
        "architect_01_charter",
        "architect_redteam_critic",
        "coverage_eval",
        "season_continuity_audit",
        "pitch_diversity",
        "enrich_world_nss",
        "anchor_replay",
        "decision",
    }
)


# Default November 2026 rates (USD per 1M tokens: input, output, cache_multiplier)
_DEFAULT_RATES_PER_1M: dict[str, tuple[float, float, float]] = {
    "claude-fable-5.2": (8.00, 40.00, 0.025),
    "gpt-6.2-astra": (8.00, 40.00, 0.05),
    "gemini-4-argon": (4.00, 20.00, 0.05),
    "gemini-4-neon": (3.00, 15.00, 0.05),
    "gemini-4-hydrogen": (1.50, 7.50, 0.05),
    "gemini-helium": (1.50, 7.50, 0.05),
    "claude-sonnet-5.5": (2.00, 10.00, 0.05),
    "gpt-6.2-sol": (2.00, 10.00, 0.05),
    "gemini-3.8-flash": (0.75, 3.75, 0.10),
    "gemini-3.5-flash-lite": (0.30, 2.50, 0.10),
    "claude-haiku-5.5": (0.10, 0.50, 0.10),
    "gpt-6-luna": (0.10, 0.50, 0.10),
    "gemini-decision-2": (0.10, 0.0, 0.10),
}


def load_pricing_rates(pricing_path: Path | None = None) -> dict[str, tuple[float, float, float]]:
    rates = dict(_DEFAULT_RATES_PER_1M)
    candidate = pricing_path or (Path(__file__).resolve().parents[3] / "pricing.json")
    if candidate.exists():
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
            gem = (data.get("providers") or {}).get("gemini-llm") or {}
            for k, entry in gem.items():
                if k.endswith("-out"):
                    continue
                in_rate = float(entry.get("unit_price", 0.0)) * 1000.0
                out_entry = gem.get(f"{k}-out") or {}
                out_rate = float(out_entry.get("unit_price", 0.0)) * 1000.0
                cache_mult = 0.05 if is_gemini_4_model(k) else 0.10
                rates[k] = (in_rate, out_rate, cache_mult)
        except Exception:
            pass
    return rates


class PrefixCacheTracker:
    """Tracks seen (provider, model, prefix_hash) tuples to model KV-cache hits."""

    def __init__(self) -> None:
        self._seen: set[tuple[str, str, str]] = set()
        self._last_write_ts: dict[tuple[str, str, str], float] = {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def hash_prefix(stable_prefix: str) -> str:
        return hashlib.sha256(stable_prefix.encode("utf-8")).hexdigest()[:16]

    def check_and_record(self, provider: str, model: str, stable_prefix: str) -> tuple[str, bool]:
        h = self.hash_prefix(stable_prefix)
        key = (provider, model, h)
        if stable_prefix and key in self._seen:
            self.hits += 1
            return h, True
        if stable_prefix:
            self._seen.add(key)
        self.misses += 1
        return h, False

    def is_warm(
        self,
        provider: str,
        model: str,
        prefix_hash: str,
        *,
        ttl_s: float = _GEMINI4_CACHE_REFRESH_S,
        now: float | None = None,
    ) -> bool:
        if not prefix_hash:
            return False
        ts = self._last_write_ts.get((provider, model, prefix_hash))
        if ts is None:
            return False
        cur = time.monotonic() if now is None else now
        return (cur - ts) < ttl_s

    def mark_written(
        self,
        provider: str,
        model: str,
        prefix_hash: str,
        *,
        now: float | None = None,
    ) -> None:
        if not prefix_hash:
            return
        self._last_write_ts[(provider, model, prefix_hash)] = (
            time.monotonic() if now is None else now
        )

    def invalidate_write(self, provider: str, model: str, prefix_hash: str) -> None:
        self._last_write_ts.pop((provider, model, prefix_hash), None)


_TRANSIENT_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})
_URL_SECRET_RE = re.compile(r"([?&](?:key|api_key|token|access_token)=)[^&\s]+", re.IGNORECASE)
logger = logging.getLogger("feature_writer.router")


def _redact_url_secrets(url: str | None) -> str:
    """Scrub secret query parameters (key, api_key, token, access_token) from URLs."""
    return _URL_SECRET_RE.sub(r"\1REDACTED", str(url or ""))


def _urlopen_json_with_retry(
    req_factory: Callable[[], urllib.request.Request],
    *,
    timeout: int = 180,
    max_retries: int = 4,
    base_delay_s: float = 2.0,
    retry_statuses: frozenset[int] = _TRANSIENT_HTTP_STATUSES,
) -> dict[str, Any]:
    """Execute an HTTP JSON request with exponential backoff + jitter on transient errors."""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        req = req_factory()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="ignore") if hasattr(exc, "read") else str(exc)
            if exc.code in retry_statuses and attempt < max_retries:
                delay: float | None = None
                if exc.headers is not None:
                    raw_retry_after = exc.headers.get("Retry-After")
                    if raw_retry_after is not None:
                        try:
                            delay = max(0.0, float(raw_retry_after))
                        except ValueError:
                            delay = None
                if delay is None:
                    delay = (
                        0.0
                        if base_delay_s <= 0.0
                        else base_delay_s * (2**attempt) + random.uniform(0.0, 0.5)
                    )
                logger.warning(
                    "[http] Transient HTTP %d (%s) — retrying in %.1fs (attempt %d/%d)",
                    exc.code,
                    exc.reason,
                    delay,
                    attempt + 1,
                    max_retries,
                )
                if delay > 0.0:
                    time.sleep(delay)
                last_exc = exc
                continue
            detail = err_body.strip()[:1000]
            raise RuntimeError(f"HTTP {exc.code} {exc.reason} from {_redact_url_secrets(exc.url)}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, http.client.HTTPException, ConnectionError) as exc:
            if attempt < max_retries:
                delay = (
                    0.0
                    if base_delay_s <= 0.0
                    else base_delay_s * (2**attempt) + random.uniform(0.0, 0.5)
                )
                logger.warning(
                    "[http] Transient network/timeout error (%s) — retrying in %.1fs (attempt %d/%d)",
                    exc,
                    delay,
                    attempt + 1,
                    max_retries,
                )
                if delay > 0.0:
                    time.sleep(delay)
                last_exc = exc
                continue
            raise
    assert last_exc is not None
    raise last_exc


class BaseProvider:
    name: str = "base"

    def supports_native_decision_model(self, model: str) -> bool:
        return False

    def supports_batch_api(self, model: str) -> bool:
        del model
        return False

    def generate(self, model: str, packet: PromptPacket) -> dict[str, Any]:
        raise NotImplementedError

    def generate_batch(self, model: str, packets: list[PromptPacket]) -> list[dict[str, Any]]:
        return [self.generate(model, p) for p in packets]

    def decide(
        self,
        model: str,
        state: str | dict[str, Any],
        questions: dict[str, Any],
        *,
        images: list[str] | None = None,
    ) -> dict[str, Any]:
        del images  # Unused by generic text-JSON fallback
        packet = PromptPacket(
            stable_prefix='DECISION CLASSIFIER: Answer each question in JSON under {"answers": {...}}.',
            dynamic_suffix=json.dumps({"state": state, "questions": questions}, ensure_ascii=False),
            purpose="decision",
            tier=ModelTier.DECISION.value,
            response_json=True,
            temperature=0.0,
        )
        raw = self.generate(model, packet)
        text = str(raw.get("text") or "{}")
        parsed = json.loads(_strip_json_fences(text))
        answers = parsed.get("answers") if isinstance(parsed, dict) and "answers" in parsed else parsed
        return {
            "answers": dict(answers) if isinstance(answers, dict) else {},
            "input_tokens": int(raw.get("input_tokens") or 0),
            "output_tokens": int(raw.get("output_tokens") or 0),
        }

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


def _hash_ngram_embedding(text: str, dim: int = 32) -> list[float]:
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    for tok in tokens:
        idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % dim
        vec[idx] += 1.0
        for i in range(max(0, len(tok) - 2)):
            tri = tok[i : i + 3]
            t_idx = int(hashlib.md5(tri.encode("utf-8")).hexdigest(), 16) % dim
            vec[t_idx] += 0.5
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class MockProvider(BaseProvider):
    """Deterministic offline provider for tests and --mock workflow dry runs."""

    name = "mock"

    def __init__(self, handlers: dict[str, Callable[..., dict[str, Any]]] | None = None) -> None:
        self.handlers = dict(handlers or {})
        self.calls: list[dict[str, Any]] = []

    def generate(self, model: str, packet: PromptPacket) -> dict[str, Any]:
        self.calls.append(
            {
                "model": model,
                "purpose": packet.purpose,
                "tier": packet.tier,
                "stable_prefix": packet.stable_prefix,
                "dynamic_suffix": packet.dynamic_suffix,
                "thinking_budget": packet.thinking_budget,
                "min_p": packet.min_p,
                "metadata": dict(packet.metadata),
            }
        )
        if packet.purpose in self.handlers:
            return self.handlers[packet.purpose](model, packet)

        text = self._default_response(packet)
        return {
            "text": text,
            "input_tokens": _approx_tokens(packet.stable_prefix) + _approx_tokens(packet.dynamic_suffix),
            "output_tokens": _approx_tokens(text),
            "thoughts_tokens": 0,
            "cached_tokens": 0,
        }

    def decide(
        self,
        model: str,
        state: str | dict[str, Any],
        questions: dict[str, Any],
        *,
        images: list[str] | None = None,
    ) -> dict[str, Any]:
        del images
        self.calls.append(
            {
                "model": model,
                "purpose": "decide",
                "state": state,
                "questions": questions,
            }
        )
        if "decide" in self.handlers:
            return self.handlers["decide"](model, state, questions)
        answers: dict[str, Any] = {}
        for q_name, spec in questions.items():
            q_type = str(spec.get("type") or "noul")
            if q_type == "choice":
                crit = dict(spec.get("criteria") or {"a": "Option A"})
                keys = list(crit.keys())
                first_key = keys[0]
                tail_prob = round(0.15 / max(1, len(keys) - 1), 4)
                probs = {k: (0.85 if k == first_key else tail_prob) for k in keys}
                answers[q_name] = {
                    "type": "choice",
                    "choice": first_key,
                    "probabilities": probs,
                    "confidence": 0.85,
                }
            elif q_type == "score":
                answers[q_name] = {"type": "score", "score": 1.0, "confidence": 0.75}
            else:
                answers[q_name] = {"type": "noul", "noul": 0.25}
        return {
            "answers": answers,
            "input_tokens": _approx_tokens(json.dumps({"state": state, "questions": questions}, ensure_ascii=False)),
            "output_tokens": 1,
        }

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [_hash_ngram_embedding(t) for t in texts]

    def _default_response(self, packet: PromptPacket) -> str:
        p = packet.purpose
        meta = packet.metadata
        if p == "architect_01_charter":
            return json.dumps(
                {
                    "controlling_idea": "Truth survives only when someone pays the personal cost of speaking it.",
                    "central_dramatic_tension": "A compromise made to protect an ally forces a public reckoning.",
                    "market_comps": ["Michael Clayton", "Margin Call"],
                }
            )
        if p == "architect_02_world":
            if meta.get("format_type") == "limited_series":
                return json.dumps(
                    {
                        "immutable_facts": [
                            "All wiretap buffers auto-purge unflagged audio at 04:00 daily.",
                            "Signal routing between Sub-Level 3 and the Executive Suite requires dual keycards.",
                        ],
                        "locations": [
                            {
                                "loc_id": "FBI_LISTENING_POST",
                                "canonical_name": "FBI LISTENING POST",
                                "int_ext": "INT.",
                                "description": "Sub-basement wiretap post with glowing FFT waterfall monitors and reel decks.",
                                "aliases": ["LISTENING POST", "WIRETAP BUNKER"],
                                "nss_set_id": "fbi_listening_post",
                                "nss_size_m": [7.0, 6.0, 3.0],
                                "nss_walls": {
                                    "north": "bank of oscilloscope and waterfall spectrum monitors",
                                    "south": "steel acoustic-baffled entry door",
                                    "east": "pegboard patch cables and tape storage shelves",
                                    "west": "soundproof glass partition with Venetian blinds",
                                },
                                "nss_zones": ["console_desk_zone", "tape_rack_zone", "entry_door_zone"],
                                "nss_lighting_preset": "wiretap_amber_crt_night",
                                "nss_cinematic_trope": "techno_paranoid_surveillance",
                            },
                            {
                                "loc_id": "EXECUTIVE_OFFICE",
                                "canonical_name": "EXECUTIVE OFFICE",
                                "int_ext": "INT.",
                                "description": "Corner executive suite with Venetian blinds casting noir shadows over a mahogany desk.",
                                "aliases": ["DIRECTOR OFFICE", "MERCER OFFICE"],
                                "nss_set_id": "executive_office",
                                "nss_size_m": [8.0, 7.0, 3.2],
                                "nss_walls": {
                                    "north": "floor-to-ceiling blinds overlooking dark city grid",
                                    "south": "double walnut doors",
                                    "east": "built-in credenza with encrypted intercom",
                                    "west": "framed organizational charts and acoustic paneling",
                                },
                                "nss_zones": ["executive_desk_zone", "visitor_chair_zone", "credenza_zone"],
                                "nss_lighting_preset": "venetian_noir_night",
                                "nss_cinematic_trope": "corporate_conspiracy",
                            },
                            {
                                "loc_id": "INTERROGATION_ROOM",
                                "canonical_name": "INTERROGATION ROOM",
                                "int_ext": "INT.",
                                "description": "Windowless acoustic-tile box with bolted steel table and overhead harsh tube.",
                                "aliases": ["INTERROGATION BOX", "INTERVIEW ROOM"],
                                "nss_set_id": "police_interrogation_room",
                                "nss_size_m": [5.0, 5.0, 2.8],
                                "nss_walls": {
                                    "north": "one-way mirrored glass panel",
                                    "south": "heavy steel door with keycard lock",
                                    "east": "bare acoustic tile wall with recorder jack",
                                    "west": "bare concrete wall with floor conduit",
                                },
                                "nss_zones": ["table_subject_zone", "table_interrogator_zone", "doorway_zone"],
                                "nss_lighting_preset": "overhead_interrogation_fluorescent",
                                "nss_cinematic_trope": "inverted_interrogation",
                            },
                        ],
                    }
                )
            return json.dumps(
                {
                    "immutable_facts": [
                        "All archive terminals log badge swipes offline every midnight.",
                        "Storm flooding cut road access to the east annex.",
                    ],
                    "locations": [
                        {
                            "loc_id": "COURTROOM",
                            "canonical_name": "COURTROOM",
                            "int_ext": "INT.",
                            "description": "Wood-paneled hearing room with brass rails and fluorescent buzz.",
                            "aliases": ["MAIN COURTROOM", "HEARING ROOM"],
                            "nss_size_m": [10.0, 12.0, 4.0],
                            "nss_walls": {
                                "north": "wood-paneled judicial bench wall with state seal",
                                "south": "double oak gallery entrance doors",
                                "east": "tall frosted courtroom windows",
                                "west": "wooden jury box along plaster wall",
                            },
                            "nss_zones": ["judge_bench_zone", "counsel_table_zone", "witness_stand_zone"],
                            "nss_lighting_preset": "courtroom_fluorescent_day",
                            "nss_cinematic_trope": "institutional_thriller",
                        },
                        {
                            "loc_id": "ARCHIVE_VAULT",
                            "canonical_name": "ARCHIVE VAULT",
                            "int_ext": "INT.",
                            "description": "Sub-basement records vault lined with steel filing cabinets.",
                            "aliases": ["BASEMENT VAULT", "RECORDS VAULT"],
                            "nss_size_m": [8.0, 9.0, 3.0],
                            "nss_walls": {
                                "north": "row of locked steel filing cabinets",
                                "south": "heavy steel keycard security door",
                                "east": "concrete wall with conduit pipes",
                                "west": "air-gapped server rack wall",
                            },
                            "nss_zones": ["terminal_desk_zone", "filing_aisle_zone", "vault_door_zone"],
                            "nss_lighting_preset": "subbasement_fluorescent_cool",
                            "nss_cinematic_trope": "clandestine_archive",
                        },
                    ],
                }
            )
        if p == "architect_03_dossiers":
            if meta.get("format_type") == "limited_series":
                return json.dumps(
                    {
                        "facts": [
                            {"fact_id": "FACT_SCRUBBED_TAP", "summary": "Line 4B carried an unauthorized mirror tap.", "established_scene": "E01_C01"},
                            {"fact_id": "FACT_ANALOG_BACKUP", "summary": "Mara hid the unedited reel inside a mislabeled dossier.", "established_scene": "E01_C02"},
                        ],
                        "characters": [
                            {
                                "char_id": "MARA",
                                "name": "Mara Vance",
                                "aliases": ["MARA", "Mara Vance"],
                                "status": "alive",
                                "presence": "on_camera",
                                "current_location_id": "FBI_LISTENING_POST",
                                "known_fact_ids": ["FACT_SCRUBBED_TAP", "FACT_ANALOG_BACKUP"],
                                "age": "40s",
                                "sex": "female",
                                "nss_dna": "40s female forensic audio analyst, sharp bob haircut, wire-rim glasses, charcoal blazer over white shirt, neutral observant expression",
                                "wardrobe_default": "charcoal blazer, white collared shirt, dark slacks",
                                "voice_profile": "Clipped crisp alto, measured cadence, controlled breath",
                                "syntactic_rhythm": "Clipped fragments; deflects with technical timestamps.",
                                "voice_fingerprint": {
                                    "target_words_per_sentence": "short (4-7 words)",
                                    "contraction_policy": "high",
                                    "question_habit": "frequent",
                                    "punctuation_rhythm": "dashes and short questions",
                                    "domain_lexicon": ["carrier", "splice", "spectrum", "floor"],
                                    "forbidden_vocabulary": ["protocol", "pursuant", "oversight"],
                                },
                                "lexical_exemplars": ["Look at the spectrum.", "That splice wasn't mine."],
                                "hidden_wound": "Signed off on a compromised wire five years ago.",
                                "conscious_objective": "Pinpoint who ordered the mirror tap before the 04:00 purge.",
                                "moral_ambivalence": "Willing to falsify a chain-of-custody log to buy time.",
                                "hard_prohibitions": ["Never explain her theory aloud when alone.", "Never surrender the analog reel in Act I."],
                            },
                            {
                                "char_id": "COLE",
                                "name": "Cole Mercer",
                                "aliases": ["COLE", "Cole Mercer"],
                                "status": "alive",
                                "presence": "on_camera",
                                "current_location_id": "EXECUTIVE_OFFICE",
                                "known_fact_ids": ["FACT_SCRUBBED_TAP"],
                                "age": "50s",
                                "sex": "male",
                                "nss_dna": "50s male deputy director, silver-templed short hair, charcoal suit and dark tie, neutral steady expression",
                                "wardrobe_default": "charcoal suit, crisp pale shirt, dark tie",
                                "voice_profile": "Dry baritone, unhurried phrasing, quiet authority",
                                "syntactic_rhythm": "Polite, unhurried clauses that corner subordinates.",
                                "voice_fingerprint": {
                                    "target_words_per_sentence": "long compound (14-20 words)",
                                    "contraction_policy": "low",
                                    "question_habit": "rhetorical",
                                    "punctuation_rhythm": "measured commas and formal periods",
                                    "domain_lexicon": ["custody", "warrant", "oversight", "seal"],
                                    "forbidden_vocabulary": ["blip", "spectrum", "rushed"],
                                },
                                "lexical_exemplars": ["Walk me through the shift.", "You checked the seal?"],
                                "hidden_wound": "Lost oversight clearance after a leaked warrant.",
                                "conscious_objective": "Contain the mirror-tap audit inside the bunker.",
                                "moral_ambivalence": "Protects institutional cover over innocent analysts.",
                                "hard_prohibitions": ["Never raise his voice.", "Never admit knowledge of the mirror tap."],
                            },
                            {
                                "char_id": "WARD",
                                "name": "Devon Ward",
                                "aliases": ["WARD", "Devon Ward"],
                                "status": "alive",
                                "presence": "on_camera",
                                "current_location_id": "INTERROGATION_ROOM",
                                "known_fact_ids": ["FACT_SCRUBBED_TAP"],
                                "age": "30s",
                                "sex": "male",
                                "nss_dna": "30s male signal technician, tired eyes, olive utility jacket over grey henley, neutral guarded expression",
                                "wardrobe_default": "olive utility jacket, grey henley, dark jeans",
                                "voice_profile": "Tight tenor, quick defensive cadence",
                                "syntactic_rhythm": "Short defensive bursts; answers questions with technical caveats.",
                                "voice_fingerprint": {
                                    "target_words_per_sentence": "mixed (6-11 words)",
                                    "contraction_policy": "high",
                                    "question_habit": "rare",
                                    "punctuation_rhythm": "ellipses and self-interruptions",
                                    "domain_lexicon": ["rack", "drift", "patch", "fuse"],
                                    "forbidden_vocabulary": ["warrant", "oversight", "dossier"],
                                },
                                "lexical_exemplars": ["The clock drifted.", "I only patched rack four."],
                                "hidden_wound": "Took a quiet payout to skip maintenance logs.",
                                "conscious_objective": "Avoid becoming the sole scapegoat for Line 4B.",
                                "moral_ambivalence": "Trades partial truths for immunity.",
                                "hard_prohibitions": ["Never volunteer the handler's callsign directly."],
                            },
                            {
                                "char_id": "HANDLER",
                                "name": "Control Seven",
                                "aliases": ["HANDLER", "CONTROL SEVEN"],
                                "status": "alive",
                                "presence": "voice_only",
                                "current_location_id": "FBI_LISTENING_POST",
                                "known_fact_ids": ["FACT_SCRUBBED_TAP", "FACT_ANALOG_BACKUP"],
                                "age": "40s",
                                "sex": "female",
                                "nss_dna": "",
                                "wardrobe_default": "",
                                "voice_profile": "Filtered low contralto over encrypted speakerphone, clinical and unhurried",
                                "syntactic_rhythm": "Economical imperatives over crackling open lines.",
                                "voice_fingerprint": {
                                    "target_words_per_sentence": "very short imperatives (3-6 words)",
                                    "contraction_policy": "low",
                                    "question_habit": "rare",
                                    "punctuation_rhythm": "flat imperatives and periods",
                                    "domain_lexicon": ["channel", "burn", "purge", "line"],
                                    "forbidden_vocabulary": ["sorry", "maybe", "guess"],
                                },
                                "lexical_exemplars": ["Check reel two.", "Time is up, Mara."],
                                "hidden_wound": "Burned an informant during a botched sting.",
                                "conscious_objective": "Force Mara to burn the analog backup before dawn.",
                                "moral_ambivalence": "Treats field analysts as expendable assets.",
                                "hard_prohibitions": ["Never appear on camera.", "Never give a direct location."],
                            },
                        ],
                    }
                )
            return json.dumps(
                {
                    "facts": [
                        {"fact_id": "FACT_PUBLIC_AUDIT", "summary": "The ledger shows a missing signature.", "established_scene": "S001"},
                        {"fact_id": "FACT_SECRET_BACKUP", "summary": "Vance kept an encrypted tape in her coat.", "established_scene": "S001"},
                    ],
                    "characters": [
                        {
                            "char_id": "MARA",
                            "name": "Mara Vance",
                            "aliases": ["MARA", "Mara Vance"],
                            "status": "alive",
                            "current_location_id": "ARCHIVE_VAULT",
                            "known_fact_ids": ["FACT_PUBLIC_AUDIT", "FACT_SECRET_BACKUP"],
                            "age": "40s",
                            "sex": "female",
                            "nss_dna": "40s female municipal auditor, sharp bob haircut, wire-rim glasses, charcoal blazer over white shirt, neutral observant expression",
                            "wardrobe_default": "charcoal blazer, white collared shirt, dark slacks",
                            "voice_profile": "Clipped crisp alto, measured cadence, controlled breath",
                            "syntactic_rhythm": "Clipped fragments; deflects with procedural questions.",
                            "voice_fingerprint": {
                                "target_words_per_sentence": "short (4-7 words)",
                                "contraction_policy": "high",
                                "question_habit": "frequent",
                                "punctuation_rhythm": "dashes and short questions",
                                "domain_lexicon": ["ledger", "stamp", "receipt"],
                                "forbidden_vocabulary": ["pursuant", "subordinate"],
                            },
                            "lexical_exemplars": ["Look at the timestamp.", "That wasn't my signature."],
                            "hidden_wound": "Took the fall for her mentor five years ago.",
                            "conscious_objective": "Clear the audit before dawn without implicating her sister.",
                            "moral_ambivalence": "Willing to bury minor evidence to protect family.",
                            "hard_prohibitions": ["Never explain her moral philosophy directly.", "Never confess guilt in Act I."],
                        },
                        {
                            "char_id": "COLE",
                            "name": "Cole Mercer",
                            "aliases": ["COLE", "Cole Mercer"],
                            "status": "alive",
                            "current_location_id": "COURTROOM",
                            "known_fact_ids": ["FACT_PUBLIC_AUDIT"],
                            "age": "50s",
                            "sex": "male",
                            "nss_dna": "50s male investigator, silver-templed short hair, rumpled wool trench coat over dark tie, neutral steady expression",
                            "wardrobe_default": "rumpled tan trench coat, charcoal suit, loosened dark tie",
                            "voice_profile": "Dry baritone, unhurried phrasing, quiet authority",
                            "syntactic_rhythm": "Calm, measured clauses that corner witnesses politely.",
                            "voice_fingerprint": {
                                "target_words_per_sentence": "long compound (14-20 words)",
                                "contraction_policy": "low",
                                "question_habit": "rhetorical",
                                "punctuation_rhythm": "measured commas and formal periods",
                                "domain_lexicon": ["record", "hearing", "counsel"],
                                "forbidden_vocabulary": ["oops", "yeah", "stuff"],
                            },
                            "lexical_exemplars": ["Walk me through Tuesday.", "You're certain of that?"],
                            "hidden_wound": "Lost a previous case to falsified records.",
                            "conscious_objective": "Extract an admission on the record before the hearing adjourns.",
                            "moral_ambivalence": "Uses personal leverage he claims to despise.",
                            "hard_prohibitions": ["Never shout when angry; lower volume instead.", "Never reveal his source prematurely."],
                        },
                    ],
                }
            )
        if p in {"architect_04_spine", "architect_04_spine_repair"}:
            return json.dumps(
                {
                    "catalyst": "S001: Mara discovers the midnight archive wipe.",
                    "midpoint": "S004: Mara flips from hiding the tape to subpoenaing Cole's witness.",
                    "all_is_lost": "S006: The backup tape appears corrupted during cross-examination.",
                    "climax": "S008: Mara presents the analog paper receipt forcing Cole's coalition to fracture.",
                    "planned_flashbacks": 2,
                    "subplots": [
                        {"id": "SUB_SISTER", "summary": "Mara's younger sister faces disbarment over the same ledger."},
                        {"id": "SUB_CLERK", "summary": "The vault clerk decides whether to burn or hand over the visitor log."},
                    ],
                    "withholding_plan": "Cole conceals his prior connection to the vault clerk until Sequence 5.",
                    "forensic_timeline": [
                        {"time_mark": "23:52", "event": "Badge swipe at Sub-Level 3 door", "artifact_or_witness": "Door Log", "verified_delta_min": 0},
                        {"time_mark": "00:15", "event": "Mirror tap carrier cut on Line 4B", "artifact_or_witness": "Reel Two", "verified_delta_min": 23},
                        {"time_mark": "00:29", "event": "Manual override entered at Executive Terminal", "artifact_or_witness": "Auth Audit", "verified_delta_min": 14},
                    ],
                    "decisive_proof_chain": "Only Cole's physical keycard cleared Sub-Level 3 at 23:52 while Ward was logged at the street gate, and the 00:29 override matches Cole's biometric pin.",
                    "human_stakes": "Mara's sister faces immediate disbarment and the field unit's pension audit collapses unless the forged sign-off is exposed publicly.",
                    "rule_ledger": [
                        {
                            "rule_id": "R1",
                            "name": "Dual-Custody Seal",
                            "trigger_and_effect": "Releasing an archived wiretap reel requires two counter-signed custody receipts logged before the 04:00 purge.",
                            "loophole_or_cost": "Wait until 04:00 and auto-wipe erases the mirror partition permanently.",
                            "planted_in": "E01_C01",
                        },
                        {
                            "rule_id": "R2",
                            "name": "Personal Exposure Clause",
                            "trigger_and_effect": "Signing an external subpoena strips the signer's internal immunity waiver.",
                            "loophole_or_cost": "Signer becomes personally indictable for prior sign-offs.",
                            "planted_in": "E02_C01",
                        },
                        {
                            "rule_id": "R3",
                            "name": "Diagnostic Direct-Send Port",
                            "trigger_and_effect": "The maintenance keycard enables direct transmission to Inspector General intake when inserted during an active lock.",
                            "loophole_or_cost": "Requires inserting Cole's stolen credential plus Mara's badge simultaneously.",
                            "planted_in": "E04_C02",
                        },
                    ],
                    "canonical_exhibits": [
                        {
                            "exhibit_id": "EX_BOX_19",
                            "label": "Box 19",
                            "ref_code": "19",
                            "description": "Walter's 2019 wiretap sentencing file.",
                            "owner_or_subject": "MARA",
                            "introduced_in": "E01_C01",
                        },
                        {
                            "exhibit_id": "EX_BOX_20",
                            "label": "Box 20",
                            "ref_code": "20",
                            "description": "Line 4B dual-custody sign-off ledger.",
                            "owner_or_subject": "COLE",
                            "introduced_in": "E01_C02",
                        },
                        {
                            "exhibit_id": "EX_REEL_2",
                            "label": "Reel 2",
                            "ref_code": "2",
                            "description": "Analog mirror-tap backup reel.",
                            "owner_or_subject": "MARA",
                            "introduced_in": "E01_C01",
                        },
                    ],
                    "canonical_proper_nouns": [
                        {"name": "Sub-Level Three", "role_or_type": "location", "notes": "Wiretap bunker floor"},
                        {"name": "Inspector General", "role_or_type": "oversight_body", "notes": "External intake office"},
                        {"name": "Line 4B", "role_or_type": "circuit", "notes": "Compromised surveillance line"},
                    ],
                }
            )
        if p == "architect_05_sequences":
            if meta.get("format_type") == "limited_series":
                exp_n = int(meta.get("expected_sequences") or 6)
                ch_per_ep = int(meta.get("chapters_per_episode") or 5)
                ep_pages = int(meta.get("episode_pages_min") or 10) + 1
                seqs = []
                for idx in range(1, exp_n + 1):
                    act = 1 if idx == 1 else (3 if idx == exp_n else 2)
                    seqs.append(
                        {
                            "sequence_num": idx,
                            "episode_num": idx,
                            "title": f"Episode {idx}: Signal Fracture {idx}",
                            "act_num": act,
                            "dramatic_question": f"Can Mara verify the Line 4B splice in Episode {idx}?",
                            "target_pages": ep_pages,
                            "cliffhanger_hook": f"Intercepted carrier tone reveals Cole's keycard triggered splice {idx}.",
                            "a_plot_goal": f"Beat the 04:00 purge clock on Line 4B splice {idx}.",
                            "b_plot_arc": f"Mara and Cole trade silent custody threats in Episode {idx}.",
                            "c_plot_runner": "Mara's chipped ceramic mug and Ward's missing custard creams on the night trolley.",
                            "active_choice_count": ch_per_ep,
                            "total_scene_count": ch_per_ep,
                        }
                    )
                return json.dumps({"sequences": seqs})
            seqs = []
            for idx in range(1, 9):
                act = 1 if idx <= 2 else (2 if idx <= 6 else 3)
                seqs.append(
                    {
                        "sequence_num": idx,
                        "title": f"Sequence {idx}",
                        "act_num": act,
                        "dramatic_question": f"Can Mara survive escalation {idx}?",
                        "target_pages": 13,
                        "active_choice_count": 1,
                        "total_scene_count": 1,
                    }
                )
            return json.dumps({"sequences": seqs})
        if p == "architect_06_beats":
            if meta.get("format_type") == "limited_series":
                seq_nums = [int(n) for n in (meta.get("sequence_nums") or range(1, 7)) if int(n) > 0]
                ch_per_ep = int(meta.get("chapters_per_episode") or 5)
                locs = ["FBI LISTENING POST", "EXECUTIVE OFFICE", "INTERROGATION ROOM"]
                props = ["tape_reel", "audit_dossier", "keycard", "spectrogram_printout", "burner_phone"]
                beats = []
                for ep_n in seq_nums:
                    for ch_n in range(1, ch_per_ep + 1):
                        sid = f"E{ep_n:02d}_C{ch_n:02d}"
                        loc = locs[(ep_n + ch_n) % len(locs)]
                        prop = props[(ep_n + ch_n) % len(props)]
                        if ch_n % 2 == 1:
                            p_chars = ["MARA", "HANDLER"]
                            priv = {
                                "MARA": f"Trace the carrier blip in {sid} without tipping off Handler.",
                                "HANDLER": f"Pressure Mara to wipe the {prop} evidence in {sid}.",
                            }
                        else:
                            other = "COLE" if loc == "EXECUTIVE OFFICE" else "WARD"
                            p_chars = ["MARA", other]
                            priv = {
                                "MARA": f"Test {other}'s alibi against the {prop} timestamp in {sid}.",
                                other: f"Deflect Mara away from the Line 4B authorization in {sid}.",
                            }
                        beats.append(
                            {
                                "scene_id": sid,
                                "sequence_num": ep_n,
                                "episode_num": ep_n,
                                "chapter_num": ch_n,
                                "slugline": f"INT. {loc} - NIGHT",
                                "entering_value": "Control" if ch_n % 2 == 1 else "Suspicion",
                                "exiting_value": "Exposure" if ch_n == ch_per_ep else "Doubt",
                                "is_high_stakes": ch_n == ch_per_ep or ep_n in {1, 6},
                                "protagonist_active_choice": True,
                                "participating_chars": p_chars,
                                "private_objectives": priv,
                                "expected_state_mutations": [f"Update epistemic state for {sid}"],
                                "obligations_to_plant": ["OB_TAPE"] if sid == "E01_C01" else [],
                                "obligations_to_payoff": ["OB_TAPE"] if sid == "E06_C05" else [],
                                "target_eighths": 16,
                                "summary": f"Episode {ep_n} Chapter {ch_n}: forensic pressure around {prop}.",
                                "third_thing": f"rewinding the {prop.replace('_', ' ')} under a desk lamp",
                                "epistemic_reversal": (
                                    f"Chapter {ep_n}.{ch_n} shifts custody of {prop} away from {p_chars[-1]} "
                                    f"via {loc.lower()} verification step {ep_n * 10 + ch_n}."
                                ),
                                "actor_losing_leverage": p_chars[-1],
                                "closed_escape_route": f"Denying {prop} access in {loc.lower()} ({sid})",
                                "new_constraint_gained": f"Must account for {prop} chain before Ep {ep_n} purge gate {ch_n}",
                                "hero_prop_focus": prop,
                                "plot_strand": "A+B+C" if ch_n in {2, 5} else ("A+C" if ch_n == 4 else "A+B"),
                                "c_plot_beat": (
                                    f"Ward guards the last custard cream beside {prop} while Cole eyes Mara's chipped mug."
                                    if ch_n in {2, 4, 5}
                                    else ""
                                ),
                            }
                        )
                obs = (
                    [
                        {
                            "obligation_id": "OB_TAPE",
                            "kind": "chekhov",
                            "description": "Unedited analog mirror-tap reel hidden in Mara's dossier.",
                            "planted_scene": "E01_C01",
                            "expected_payoff_seq": 6,
                            "involved_entities": ["MARA"],
                        }
                    ]
                    if 1 in seq_nums
                    else []
                )
                return json.dumps({"beat_cards": beats, "obligations": obs})
            seq_nums = [int(n) for n in (meta.get("sequence_nums") or range(1, 9)) if int(n) > 0]
            if not seq_nums:
                seq_nums = list(range(1, 9))
            beats = []
            for idx in seq_nums:
                sid = f"S{idx:03d}"
                loc = "ARCHIVE VAULT" if idx % 2 == 1 else "COURTROOM"
                beats.append(
                    {
                        "scene_id": sid,
                        "sequence_num": idx,
                        "slugline": f"INT. {loc} - NIGHT" if idx % 2 == 1 else f"INT. {loc} - DAY",
                        "entering_value": "Control" if idx % 2 == 1 else "Suspicion",
                        "exiting_value": "Vulnerability" if idx % 2 == 1 else "Exposure",
                        "is_high_stakes": idx in {1, 4, 8},
                        "protagonist_active_choice": True,
                        "participating_chars": ["MARA", "COLE"],
                        "private_objectives": {
                            "MARA": f"Hide the tape leverage in {sid} while testing what Cole knows.",
                            "COLE": f"Trap Mara into naming the vault technician in {sid}.",
                        },
                        "expected_state_mutations": [f"Update tension in {sid}"],
                        "obligations_to_plant": ["OB_TAPE"] if idx == 1 else [],
                        "obligations_to_payoff": ["OB_TAPE"] if idx == 8 else [],
                        "target_eighths": 12,
                        "summary": f"Confrontation beat {idx} between Mara and Cole.",
                    }
                )
            obs = (
                [
                    {
                        "obligation_id": "OB_TAPE",
                        "kind": "chekhov",
                        "description": "Encrypted backup tape in Mara's coat pocket.",
                        "planted_scene": "S001",
                        "expected_payoff_seq": 8,
                        "involved_entities": ["MARA"],
                    }
                ]
                if 1 in seq_nums
                else []
            )
            return json.dumps({"beat_cards": beats, "obligations": obs})
        if p == "fork_rollout":
            prior = meta.get("prior", "ironic_tragedian")
            idx = int(meta.get("rollout_idx", 0))
            distinct_hooks = [
                ("The Burned Ledger", "Mara destroys the original tape to force Cole to testify from memory.", "mutual_destruction_trap"),
                ("The Clerk's Gambit", "The night clerk secretly recorded both lawyers making opposite deals.", "third_party_blackmail"),
                ("Clockwork Alibi", "A missing 40-second elevator outage proves the signature was forged remotely.", "forensic_time_gap"),
                ("Blood Oath", "Mara's sister signed the transfer voluntarily to save Mara's license.", "self_sacrificial_complicity"),
                ("Satire of Protocol", "An automatic compliance bot leaks the sealed settlement during a fire drill.", "bureaucratic_absurdity"),
            ]
            title, logline, mech = distinct_hooks[idx % len(distinct_hooks)]
            return json.dumps(
                {
                    "candidate_id": f"cand_{idx}_{prior}",
                    "authorial_prior": prior,
                    "title": f"{title} ({prior})",
                    "logline": logline,
                    "twist_mechanism": mech,
                    "quality_score": 0.85 - (idx * 0.03),
                }
            )
        if p == "fork_predictability":
            return json.dumps({"predictable": False, "reason": "Subverts expected binary confession."})
        if p == "director_turn":
            chars = meta.get("chars") or ["MARA", "COLE"]
            beat_num = int(meta.get("beat_num", 1))
            speaker = chars[(beat_num - 1) % len(chars)]
            return json.dumps(
                {
                    "speaker": speaker,
                    "blocking_cue": f"{speaker} shifts across the desk, testing the other's line of sight.",
                    "value_shifted": beat_num >= 2,
                }
            )
        if p == "actor_turn":
            char_id = meta.get("char_id", "MARA")
            beat_num = int(meta.get("beat_num", 1))
            if meta.get("is_solo"):
                return json.dumps(
                    {
                        "subtext_thought": f"{char_id} dreads finding a matching sign-off code on line four.",
                        "action": f"{char_id} scans the printed log line four and tucks the receipt into a coat pocket.",
                        "utterance": "",
                        "internal_tactic": f"physical_beat_silence_{beat_num}",
                        "value_charge": "guarded" if beat_num % 2 else "pressured",
                    }
                )
            return json.dumps(
                {
                    "subtext_thought": f"{char_id} tests whether the partner recognizes the forged clearance code without naming it.",
                    "action": f"{char_id} slides a folded receipt an inch across the wood.",
                    "utterance": f"Check line four again—beat {beat_num} wasn't on the docket.",
                    "internal_tactic": f"probe_lever_{beat_num}",
                    "value_charge": "guarded" if beat_num % 2 else "pressured",
                }
            )
        if p == "writer_scene":
            slug = meta.get("slugline", "INT. COURTROOM - DAY")
            chars = meta.get("chars") or ["MARA", "COLE"]
            c1 = chars[0]
            if len(chars) == 1:
                return (
                    f"{slug}\n\n"
                    f"Fluorescent tubes hum overhead. {c1} scans the ledger, freezes on line four, "
                    "and slips the receipt into a coat pocket.\n"
                )
            c2 = chars[1]
            return (
                f"{slug}\n\n"
                "Fluorescent tubes hum overhead. Paperwork lines the oak table.\n\n"
                f"{c1}\n"
                "You signed the vault log before midnight.\n\n"
                f"{c2}\n"
                "(calm)\n"
                "Check the ink on page four.\n"
            )
        if p == "architect_redteam_critic":
            return json.dumps(
                {
                    "passed": True,
                    "findings": [],
                    "spine_patch_needed": False,
                    "spine_fix_directive": "",
                }
            )
        if p == "architect_patch_beats":
            return json.dumps({"beat_cards": list(meta.get("target_cards") or [])})
        if p in {"dialogue_polish", "writer_length_adjust", "dialogue_length_adjust"}:
            return str(meta.get("original_scene") or packet.dynamic_suffix)
        if p == "state_diff":
            scene_id = meta.get("scene_id", "S001")
            return json.dumps(
                {
                    "characters": {},
                    "locations": {},
                    "props": {},
                    "facts": {
                        f"FACT_{scene_id}_LOG": {
                            "summary": f"Scene {scene_id} confirmed timestamp discrepancy.",
                            "truth_value": True,
                            "established_scene": scene_id,
                        }
                    },
                }
            )
        if p == "continuity_audit":
            return json.dumps({"defects": []})
        if p == "line_polish":
            return str(meta.get("original_scene") or packet.dynamic_suffix)
        if p == "season_continuity_audit":
            return json.dumps(
                {
                    "passed": True,
                    "summary": "Season continuity and prop custody verified across all episodes.",
                    "findings": [],
                }
            )
        if p == "architect_pilot_discovery":
            return json.dumps(
                {
                    "sparked_dynamics": [
                        "Mara deflects Cole's formal custody reminders with clipped splice timestamps.",
                    ],
                    "proven_voice_signatures": {
                        "MARA": "Short technical fragments; never begs.",
                        "COLE": "Unhurried formal periods without contractions.",
                    },
                    "emerging_c_plot_runners": [
                        "Ward hoarding custard creams on the night trolley while dodging custody forms.",
                    ],
                    "visual_motifs": [
                        "Overhead fluorescent hum over analog tape reels.",
                    ],
                    "ep2_6_adjustments": [
                        {"episode_num": 2, "adjustment": "Heighten the night-trolley C-plot friction with Cole."},
                    ],
                    "new_canonical_exhibits": [],
                    "new_proper_nouns": [],
                }
            )
        if p == "architect_season_rebreak":
            exp_n = int(meta.get("expected_sequences") or 6)
            ch_per_ep = int(meta.get("chapters_per_episode") or 5)
            ep_pages = int(meta.get("episode_pages_min") or 10) + 1
            seqs = []
            for idx in range(2, exp_n + 1):
                act = 3 if idx == exp_n else 2
                seqs.append(
                    {
                        "sequence_num": idx,
                        "episode_num": idx,
                        "title": f"Episode {idx}: Signal Fracture {idx} (Pilot-Refined)",
                        "act_num": act,
                        "dramatic_question": f"Can Mara verify the Line 4B splice in Episode {idx}?",
                        "target_pages": ep_pages,
                        "cliffhanger_hook": f"Intercepted carrier tone reveals Cole's keycard triggered splice {idx}.",
                        "a_plot_goal": f"Beat the 04:00 purge clock on Line 4B splice {idx}.",
                        "b_plot_arc": f"Mara and Cole trade silent custody threats in Episode {idx}.",
                        "c_plot_runner": "Ward's custard-cream tin collides with the custody seal in Episode 6.",
                        "active_choice_count": ch_per_ep,
                        "total_scene_count": ch_per_ep,
                    }
                )
            return json.dumps({"sequences": seqs})
        if p == "showrunner_episode_polish":
            ep_scenes = meta.get("episode_scenes") or []
            ep_num = int(meta.get("episode_num") or 1)
            return json.dumps(
                {
                    "episode_summary": f"Episode {ep_num} unified episode beat progression.",
                    "scenes": [
                        {"scene_id": str(item.get("scene_id") or ""), "fountain": str(item.get("fountain") or "")}
                        for item in ep_scenes
                        if isinstance(item, dict) and item.get("scene_id")
                    ],
                }
            )
        if p == "episode_punchup":
            ep_scenes = meta.get("episode_scenes") or []
            ep_num = int(meta.get("episode_num") or 1)
            return json.dumps(
                {
                    "episode_summary": f"Episode {ep_num} sharpened subtext and spoken rhythm.",
                    "scenes": [
                        {"scene_id": str(item.get("scene_id") or ""), "fountain": str(item.get("fountain") or "")}
                        for item in ep_scenes
                        if isinstance(item, dict) and item.get("scene_id")
                    ],
                }
            )
        if p == "director_silence_pass":
            ep_scenes = meta.get("episode_scenes") or []
            ep_num = int(meta.get("episode_num") or 1)
            out_scenes = []
            for item in ep_scenes:
                if not isinstance(item, dict) or not item.get("scene_id"):
                    continue
                txt = str(item.get("fountain") or "").rstrip()
                if txt and "The mag-lock clicks shut." not in txt:
                    txt = f"{txt}\n\nSilence holds. The mag-lock clicks shut.\n"
                out_scenes.append({"scene_id": str(item["scene_id"]), "fountain": txt})
            return json.dumps(
                {
                    "episode_summary": f"Episode {ep_num} visual silence pass complete.",
                    "scenes": out_scenes,
                }
            )
        if p == "tension_forecast":
            idx = int(meta.get("rollout_idx", 0))
            outcomes = [
                "The protagonist destroys the archive ledger and flees across the border.",
                "The opposing counsel defects and exposes the judge's offshore wire.",
                "The vault clerk leaks the tape to the press before morning.",
                "A silent plea deal seals the record while the sister takes the blame.",
                "The building power grid fails and the analog receipt burns in the stairwell.",
                "An unexpected witness testifies that the midnight entry was authorized.",
            ]
            return outcomes[idx % len(outcomes)]
        if p == "subtext_probe":
            return json.dumps(
                {
                    "implicature_gap_score": 0.78,
                    "subtext_notes": "Speakers pursue hidden leverage behind procedural phrasing.",
                }
            )
        if p == "exreflect_subtext_probe":
            return json.dumps(
                {
                    "passed": True,
                    "implicature_gap_score": 0.81,
                    "subtext_clarity_score": 0.84,
                    "on_the_nose_hits": [],
                    "unreadable_turns": [],
                    "subtext_notes": "Cold reader infers withheld motives from physical tactics without literal thesis statements.",
                }
            )
        if p == "coverage_eval":
            return json.dumps(
                {
                    "cot_diagnostics": "Strong dramatic escalation in Act II with sharp subtext across key confrontations.",
                    "quoted_evidence": ["\"Check line four again.\"", "\"You signed the vault log before midnight.\""],
                    "verdict": "High Consider",
                    "scene_notes": [],
                }
            )
        if p == "coverage_pairwise":
            return json.dumps(
                {
                    "winner": "FIRST",
                    "rationale": "Stronger visual compression and asymmetric subtext.",
                }
            )
        if p == "pitch_prose":
            eng = meta.get("engine_label", "Contained Thriller")
            lens = meta.get("lens_label", "Unexpected Lens")
            arena = meta.get("arena_label") or ", ".join(meta.get("suggested_catalog_sets") or ["fbi_listening_post"])
            mode = meta.get("dramatic_mode", "epistemic_mystery")
            sets = ", ".join(meta.get("suggested_catalog_sets") or ["fbi_listening_post"])
            names = ", ".join(meta.get("suggested_character_names") or ["Nora Alvarez", "Caleb Bauer"])
            prior = meta.get("authorial_prior", "thriller_clockmaker")
            return (
                f"Using the {prior} prior ({mode}), {eng} collides with {lens} inside {arena} ({sets}). "
                f"Leads ({names}) enter Episode 1 with conflicting leverage; an irreversible escalation flips "
                "power at midpoint before an unseen voice_only adversary forces a devastating Episode 6 cost."
            )
        if p == "pitch_convert":
            eng_id = str(meta.get("engine_id") or "puzzle_box_dystopia")
            lens_id = str(meta.get("lens_id") or "asymmetric_audio_antagonist")
            eng_label = str(meta.get("engine_label") or eng_id)
            lens_label = str(meta.get("lens_label") or lens_id)
            dramatic_mode = str(meta.get("dramatic_mode") or "epistemic_mystery")
            frame = str(meta.get("three_second_frame") or eng_label)
            twist = str(meta.get("twist_rule") or lens_label)
            sets = list(meta.get("suggested_catalog_sets") or ["fbi_listening_post", "executive_office", "records_room"])[:3]
            vo = list(meta.get("suggested_voice_only_roles") or ["remote oversight handler"])[:2]
            props = list(meta.get("suggested_props") or ["magnetic tape reel", "redacted dossier"])[:3]
            names = list(meta.get("suggested_character_names") or ["Nora Alvarez", "Caleb Bauer", "Iris Callahan"])
            cast_roles = ["lead specialist", "reluctant supervisor", "junior tech", "outside auditor"]
            on_cam_cast = [f"{n.upper()} - {cast_roles[i % len(cast_roles)]}" for i, n in enumerate(names[:3])]
            title_slug = f"{eng_id.replace('_', ' ').title().split()[0]}: {lens_id.replace('_', ' ').title()}"
            bespoke_obj = None
            if meta.get("force_mock_bespoke"):
                ideas = list(meta.get("bespoke_hero_set_ideas") or ["custom_vault_room"])
                bespoke_id = str(ideas[0])
                sets = sets[:2] + [f"new:{bespoke_id}"]
                bespoke_obj = {"set_id": bespoke_id, "description": "Bespoke contained hero interior room."}
            return json.dumps(
                {
                    "why_not_generic": f"[{lens_id}] {twist}",
                    "equation_hook": f"{eng_label} + {lens_label} = {title_slug}",
                    "title": title_slug,
                    "dramatic_mode": dramatic_mode,
                    "logline": f"Inside {', '.join(sets)}, {frame} Collides with {vo[0]} over {props[0]}.",
                    "standing_sets": sets,
                    "bespoke_hero_set": bespoke_obj,
                    "on_camera_cast": on_cam_cast,
                    "voice_only_cast": [f"{r.upper()} - encrypted line" for r in vo],
                    "signature_props": props,
                    "episode_1_hook": f"A clash involving {props[0]} inside {sets[0]} detonates the alliance.",
                    "escalation_ladder": {
                        "ep1_detonation": f"Opening trap inside {sets[0]} exposes the initial leverage.",
                        "ep3_power_flip": f"Midpoint reversal inside {sets[min(1, len(sets) - 1)]} shifts control.",
                        "ep6_cost": f"Final reckoning forces an irreversible sacrifice against {vo[0]}.",
                    },
                    "season_finale_payoff": f"The {vo[0]}'s live ultimatum seals the fate of {sets[0]}.",
                    "vertical_shorts_angle": "2-minute chapter endings snap cleanly on center-cropped reaction + prop inserts.",
                }
            )
        if p == "pitch_triage":
            return json.dumps(
                {
                    "critique_summary": "Coherent arena, plausible roles, and distinct escalation.",
                    "legible_in_3s": True,
                    "non_generic_lens": True,
                    "sustainable_30_chapters": True,
                    "bottle_pipeline_fit": True,
                    "spatial_and_cast_plausibility": True,
                    "cliche_twist_free": True,
                    "notes": "Passes 3-second legibility, non-generic lens, spatial plausibility, and bottle containment.",
                }
            )
        if p == "pitch_diversity":
            return json.dumps(
                {
                    "clone_groups": [],
                    "ranked_ids": [],
                    "notes": "Distinct dramatic skeletons across slate.",
                }
            )
        if p == "pitch_punchup":
            return json.dumps(
                {
                    "title": meta.get("title", "Sharpened Concept"),
                    "equation_hook": meta.get("equation_hook", ""),
                    "logline": meta.get("logline", ""),
                    "why_not_generic": meta.get("why_not_generic", ""),
                    "episode_1_hook": meta.get("episode_1_hook", ""),
                    "season_finale_payoff": meta.get("season_finale_payoff", ""),
                    "escalation_ladder": meta.get("escalation_ladder", {}),
                }
            )
        if p == "anchor_replay":
            return json.dumps(
                {
                    "p_baseline": 0.25,
                    "p_with_hint": 0.52,
                    "reason": "Counterfactual hint increases concrete evasion tactic probability.",
                }
            )
        if p == "enrich_world_nss":
            char_ids = list(meta.get("char_ids") or [])
            loc_ids = list(meta.get("loc_ids") or [])
            return json.dumps(
                {
                    "characters": {
                        cid: {
                            "age": "40s",
                            "sex": "female" if idx % 2 == 0 else "male",
                            "nss_dna": f"40s {'female' if idx % 2 == 0 else 'male'} feature lead ({cid}), crisp tailored dark coat over neutral shirt, sharp observant posture, neutral calm expression",
                            "wardrobe_default": "charcoal wool coat, crisp button-down shirt, dark slacks",
                            "voice_profile": "Measured grounded conversational tone, clean articulation",
                            "aliases": [cid.replace("CHAR_", "")],
                        }
                        for idx, cid in enumerate(char_ids)
                    },
                    "locations": {
                        lid: {
                            "nss_size_m": [8.5, 6.5, 3.2],
                            "nss_walls": {
                                "north": "architectural practical wall with glass partition",
                                "south": "heavy interior corridor doorway",
                                "east": "tall windows with venetian blinds",
                                "west": "metal storage cabinets and paneled wall",
                            },
                            "nss_zones": ["desk_zone", "doorway_zone", "window_zone"],
                            "nss_lighting_preset": "cinematic_natural_day",
                            "nss_cinematic_trope": "grounded_feature_realism",
                            "aliases": [],
                        }
                        for lid in loc_ids
                    },
                }
            )
        if p == "enrich_scene_nss":
            char_ids = list(meta.get("char_ids") or ["MARA", "ARTHUR"])
            zones = list(meta.get("zones") or ["desk_zone", "doorway_zone"])
            z0 = zones[0] if zones else "desk_zone"
            z1 = zones[1] if len(zones) > 1 else z0
            c0 = char_ids[0] if char_ids else "ENSEMBLE_LEAD"
            c1 = char_ids[1] if len(char_ids) > 1 else c0
            return json.dumps(
                {
                    "zones": [
                        {
                            "zone_id": z0,
                            "posture": "seated",
                            "furniture": f"primary desk or table setup at {z0.replace('_', ' ')}",
                            "facing": "east",
                            "wall": "west",
                        },
                        *(
                            [
                                {
                                    "id": z1,
                                    "posture": "standing",
                                    "furniture": f"entry or standing threshold at {z1.replace('_', ' ')}",
                                    "facing": "west",
                                    "wall": "center",
                                }
                            ]
                            if z1 != z0
                            else []
                        ),
                    ],
                    "props": [
                        {
                            "prop_id": "KEYCARD",
                            "text_match": "keycard",
                            "prompt": "plastic municipal security keycard with faded magnetic stripe",
                            "placement": f"surface({z0})",
                            "role": "solving_clue",
                        },
                        {
                            "prop_id": "LEDGER_PACKET",
                            "prompt": "thick printed bond schedule folder with tabbed pages",
                            "placement": f"surface({z0})",
                            "role": "solving_clue",
                        },
                    ],
                    "beats": [
                        {
                            "beat_id": "beat_1",
                            "start_element_index": 0,
                            "blocking": [
                                {"character": c0, "zone": z0, "posture": "seated"},
                                {"character": c1, "zone": z1, "posture": "standing"},
                            ],
                        },
                        {
                            "beat_id": "beat_2",
                            "start_element_index": 1,
                            "blocking": [
                                {"character": c0, "zone": z0, "posture": "standing"},
                                {"character": c1, "zone": z0, "posture": "standing"},
                            ],
                        },
                        {
                            "beat_id": "beat_3",
                            "start_element_index": 2,
                            "blocking": [
                                {"character": c0, "zone": z1, "posture": "standing"},
                                {"character": c1, "zone": z0, "posture": "seated"},
                            ],
                        },
                    ],
                }
            )
        return json.dumps({"ok": True})


class GeminiProvider(BaseProvider):
    name = "gemini"

    def __init__(
        self,
        api_key: str | None = None,
        embedding_model: str | None = None,
        embedding_dim: int | None = None,
        batch_mode: bool = True,
        batch_poll_interval_s: float | None = None,
        batch_timeout_s: float | None = None,
        max_retries: int = 4,
        retry_base_delay_s: float = 2.0,
    ) -> None:
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY", "")
        self.embedding_model = embedding_model or os.environ.get("GEMINI_EMBEDDING_MODEL") or "gemini-embedding-001"
        self.embedding_dim = int(embedding_dim or os.environ.get("GEMINI_EMBEDDING_DIM") or 256)
        self.batch_mode = batch_mode
        self.batch_poll_interval_s = float(
            os.environ.get("FEATURE_WRITER_BATCH_POLL_S", "5.0")
            if batch_poll_interval_s is None
            else batch_poll_interval_s
        )
        self.batch_timeout_s = float(
            os.environ.get("FEATURE_WRITER_BATCH_TIMEOUT_S", "3600.0")
            if batch_timeout_s is None
            else batch_timeout_s
        )
        self.max_retries = max_retries
        self.retry_base_delay_s = retry_base_delay_s
        self._no_cache_control_models: set[str] = set()
        self._no_thinking_level_models: set[str] = set()

    def supports_batch_api(self, model: str) -> bool:
        return model != "gemini-decision-2"

    def should_disable_cache_writes(
        self,
        model: str,
        packet: PromptPacket,
        *,
        is_batch: bool = False,
        prefix_warm: bool = False,
    ) -> bool:
        if is_batch or not is_gemini_4_model(model) or model in self._no_cache_control_models:
            return False
        env_mode = os.environ.get("GEMINI_CACHE_CONTROL", "").strip().lower()
        if env_mode == "off":
            return True
        if env_mode == "auto":
            return False
        explicit = (packet.cache_control or "").strip().lower()
        if explicit == "off":
            return True
        if explicit == "auto":
            return False
        if packet.purpose in _GEMINI_ONE_OFF_PURPOSES:
            return True
        if _approx_tokens(packet.stable_prefix) < _GEMINI4_MIN_CACHEABLE_PREFIX_TOKENS:
            return True
        if prefix_warm:
            return True
        return False

    def _build_generate_payload(
        self,
        packet: PromptPacket,
        *,
        model: str = "",
        disable_cache_writes: bool | None = None,
    ) -> dict[str, Any]:
        effective_max_tokens = int(packet.max_output_tokens)
        force_no_think = bool(packet.metadata.get("force_no_think"))
        eff_thinking_budget: int | None = packet.thinking_budget
        if force_no_think:
            min_cap = (
                1024
                if (_uses_gemini_thinking_level(model) or any(t in model.lower() for t in ("neon", "argon", "pro")))
                else 0
            )
            eff_thinking_budget = min(int(eff_thinking_budget), min_cap) if eff_thinking_budget is not None else min_cap
        thinking_level: str | None = None
        if _uses_gemini_thinking_level(model) and model not in self._no_thinking_level_models:
            raw_level = packet.metadata.get("thinking_level")
            if force_no_think:
                thinking_level = "LOW"
            elif raw_level:
                thinking_level = str(raw_level).strip().upper()
                if thinking_level == "MINIMAL":
                    thinking_level = "LOW"
            elif eff_thinking_budget is not None:
                budget_i = int(eff_thinking_budget)
                if budget_i <= 1024:
                    thinking_level = "LOW"
                elif budget_i <= 4096:
                    thinking_level = "MEDIUM"
                else:
                    thinking_level = "HIGH"
        if thinking_level is not None:
            level_headroom = (
                4096
                if thinking_level == "LOW"
                else (12288 if thinking_level == "MEDIUM" else 16384)
            )
            effective_max_tokens = min(
                65536,
                effective_max_tokens + max(int(eff_thinking_budget or 0), level_headroom),
            )
        elif eff_thinking_budget is not None and int(eff_thinking_budget) > 0:
            effective_max_tokens = min(65536, effective_max_tokens + int(eff_thinking_budget))
        elif eff_thinking_budget is None and is_gemini_4_model(model):
            effective_max_tokens = min(65536, effective_max_tokens + 4096)
        gen_cfg: dict[str, Any] = {
            "temperature": packet.temperature,
            "maxOutputTokens": effective_max_tokens,
        }
        if packet.response_json:
            gen_cfg["responseMimeType"] = "application/json"
        if thinking_level is not None:
            gen_cfg["thinkingConfig"] = {"thinkingLevel": thinking_level}
        elif eff_thinking_budget is not None:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": int(eff_thinking_budget)}

        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": packet.dynamic_suffix}]}],
            "generationConfig": gen_cfg,
        }
        if packet.stable_prefix:
            payload["systemInstruction"] = {"parts": [{"text": packet.stable_prefix}]}
        should_disable = (
            self.should_disable_cache_writes(model, packet, is_batch=False)
            if disable_cache_writes is None
            else disable_cache_writes
        )
        if should_disable:
            payload["cacheControl"] = {"mode": "OFF"}
        return payload

    def _parse_generate_response(self, data: dict[str, Any]) -> dict[str, Any]:
        candidates = data.get("candidates") or []
        first_cand = candidates[0] if candidates else {}
        parts = ((first_cand.get("content") or {}).get("parts")) or []
        text = "".join(str(pt.get("text") or "") for pt in parts)
        usage = data.get("usageMetadata") or {}
        return {
            "text": text,
            "finish_reason": str(first_cand.get("finishReason") or ""),
            "input_tokens": int(usage.get("promptTokenCount") or 0),
            "output_tokens": int(usage.get("candidatesTokenCount") or 0),
            "thoughts_tokens": int(usage.get("thoughtsTokenCount") or 0),
            "cached_tokens": int(usage.get("cachedContentTokenCount") or 0),
        }

    def generate(self, model: str, packet: PromptPacket) -> dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not set.")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={self.api_key}"
        prefix_warm = bool(packet.metadata.get("_gemini_prefix_warm"))
        disable_writes = self.should_disable_cache_writes(
            model,
            packet,
            is_batch=False,
            prefix_warm=prefix_warm,
        )
        data: dict[str, Any] | None = None
        for _fallback_attempt in range(3):
            payload = self._build_generate_payload(packet, model=model, disable_cache_writes=disable_writes)
            body = json.dumps(payload).encode("utf-8")
            sent_thinking_level = "thinkingLevel" in (
                (payload.get("generationConfig") or {}).get("thinkingConfig") or {}
            )
            try:
                data = _urlopen_json_with_retry(
                    lambda b=body: urllib.request.Request(
                        url, data=b, headers={"Content-Type": "application/json"}, method="POST"
                    ),
                    timeout=180,
                    max_retries=self.max_retries,
                    base_delay_s=self.retry_base_delay_s,
                )
                break
            except RuntimeError as exc:
                err_low = str(exc).lower()
                if (
                    disable_writes
                    and "http 400" in err_low
                    and ("cachecontrol" in err_low or "cache_control" in err_low)
                ):
                    self._no_cache_control_models.add(model)
                    disable_writes = False
                    continue
                if (
                    sent_thinking_level
                    and "http 400" in err_low
                    and ("thinkinglevel" in err_low or "thinking_level" in err_low)
                ):
                    self._no_thinking_level_models.add(model)
                    continue
                raise
        assert data is not None
        return self._parse_generate_response(data)

    def _extract_inlined_batch_responses(self, op: dict[str, Any]) -> list[dict[str, Any]]:
        resp_obj = op.get("response") or {}
        meta_obj = op.get("metadata") or {}
        for container in (
            (resp_obj.get("inlinedResponses") or {}),
            ((resp_obj.get("output") or {}).get("inlinedResponses") or {}),
            ((meta_obj.get("output") or {}).get("inlinedResponses") or {}),
        ):
            items = container.get("inlinedResponses")
            if isinstance(items, list):
                return items
        raise RuntimeError(f"Gemini batch response missing inlinedResponses: {json.dumps(op)[:500]}")

    def generate_batch(self, model: str, packets: list[PromptPacket]) -> list[dict[str, Any]]:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not set.")
        if not packets:
            return []

        submit_url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchGenerateContent?key={self.api_key}"
        )
        batch_payload = {
            "batch": {
                "displayName": f"feature_writer_{packets[0].purpose}_{len(packets)}",
                "inputConfig": {
                    "requests": {
                        "requests": [
                            {
                                "request": self._build_generate_payload(
                                    pkt, model=model, disable_cache_writes=False
                                ),
                                "metadata": {"index": i, "purpose": pkt.purpose},
                            }
                            for i, pkt in enumerate(packets)
                        ]
                    }
                },
            }
        }
        submit_body = json.dumps(batch_payload).encode("utf-8")
        op = _urlopen_json_with_retry(
            lambda: urllib.request.Request(
                submit_url,
                data=submit_body,
                headers={"Content-Type": "application/json"},
                method="POST",
            ),
            timeout=180,
            max_retries=self.max_retries,
            base_delay_s=self.retry_base_delay_s,
        )

        op_name = str(op.get("name") or "").strip()
        if not op_name:
            raise RuntimeError(f"Gemini batch submission missing operation name: {json.dumps(op)[:500]}")
        logger.info("[batch] Submitted Gemini batch %s (%d requests, model=%s)", op_name, len(packets), model)
        poll_url = f"https://generativelanguage.googleapis.com/v1beta/{op_name.lstrip('/')}?key={self.api_key}"
        started = time.monotonic()
        poll_idx = 0
        while not bool(op.get("done")):
            elapsed = time.monotonic() - started
            if elapsed > self.batch_timeout_s:
                raise TimeoutError(f"Gemini batch job '{op_name}' timed out after {self.batch_timeout_s:.1f}s.")
            delay = min(30.0, self.batch_poll_interval_s * (1.25**poll_idx)) if self.batch_poll_interval_s > 0.0 else 0.0
            meta_obj = op.get("metadata") or {}
            b_state = str(meta_obj.get("state") or "PENDING")
            stats = meta_obj.get("batchStats") or {}
            succ = stats.get("successfulRequestCount", "0")
            total = stats.get("requestCount", str(len(packets)))
            logger.info(
                "[batch] Polling %s: state=%s progress=%s/%s elapsed=%.0fs (next poll in %.0fs)",
                op_name,
                b_state,
                succ,
                total,
                elapsed,
                delay,
            )
            if delay > 0.0:
                time.sleep(delay)
            poll_idx += 1
            op = _urlopen_json_with_retry(
                lambda: urllib.request.Request(poll_url, method="GET"),
                timeout=60,
                max_retries=self.max_retries,
                base_delay_s=self.retry_base_delay_s,
            )

        state = str(((op.get("metadata") or {}).get("state")) or "")
        if op.get("error") or state in {"BATCH_STATE_FAILED", "BATCH_STATE_CANCELLED", "BATCH_STATE_EXPIRED"}:
            raise RuntimeError(f"Gemini batch job '{op_name}' failed (state={state}): {json.dumps(op)[:800]}")

        items = self._extract_inlined_batch_responses(op)
        logger.info(
            "[batch] Finished %s: state=%s (%d responses, elapsed=%.1fs)",
            op_name,
            state or "BATCH_STATE_SUCCEEDED",
            len(items),
            time.monotonic() - started,
        )
        if len(items) != len(packets):
            raise RuntimeError(
                f"Gemini batch job '{op_name}' returned {len(items)} responses for {len(packets)} requests."
            )

        results: list[dict[str, Any]] = []
        for idx, item in enumerate(items):
            if isinstance(item, dict) and item.get("error"):
                raise RuntimeError(f"Gemini batch item {idx} failed in '{op_name}': {json.dumps(item['error'])[:500]}")
            parsed = self._parse_generate_response((item.get("response") if isinstance(item, dict) else {}) or {})
            parsed["batch_api"] = True
            results.append(parsed)
        return results

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not set.")
        out: list[list[float]] = []
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.embedding_model}:embedContent?key={self.api_key}"
        )
        for t in texts:
            if not str(t or "").strip():
                out.append([0.0] * self.embedding_dim)
                continue
            body = json.dumps(
                {"content": {"parts": [{"text": t}]}, "outputDimensionality": self.embedding_dim}
            ).encode("utf-8")
            data = _urlopen_json_with_retry(
                lambda b=body: urllib.request.Request(url, data=b, headers={"Content-Type": "application/json"}, method="POST"),
                timeout=60,
                max_retries=self.max_retries,
                base_delay_s=self.retry_base_delay_s,
            )
            out.append([float(x) for x in ((data.get("embedding") or {}).get("values") or [])])
        return out


def _openai_omits_temperature(model: str) -> bool:
    """Return True for fixed-temperature OpenAI reasoning/GPT-5/6 models."""
    m = str(model or "").strip().lower()
    return m.startswith(("o1", "o3", "o4", "gpt-5", "gpt-6"))


class OpenAIProvider(BaseProvider):
    name = "openai"

    def __init__(
        self,
        api_key: str | None = None,
        batch_mode: bool = True,
        max_retries: int = 4,
        retry_base_delay_s: float = 2.0,
    ) -> None:
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.batch_mode = batch_mode
        self.max_retries = max_retries
        self.retry_base_delay_s = retry_base_delay_s
        self._no_temp_models: set[str] = set()

    def generate(self, model: str, packet: PromptPacket) -> dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY is not set.")
        messages = []
        if packet.stable_prefix:
            messages.append({"role": "system", "content": packet.stable_prefix})
        messages.append({"role": "user", "content": packet.dynamic_suffix})
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_completion_tokens": packet.max_output_tokens,
        }
        if not (_openai_omits_temperature(model) or model in self._no_temp_models):
            payload["temperature"] = packet.temperature
        if packet.response_json:
            payload["response_format"] = {"type": "json_object"}

        def _post(p: dict[str, Any]) -> dict[str, Any]:
            body = json.dumps(p).encode("utf-8")
            return _urlopen_json_with_retry(
                lambda: urllib.request.Request(
                    "https://api.openai.com/v1/chat/completions",
                    data=body,
                    headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
                    method="POST",
                ),
                timeout=180,
                max_retries=self.max_retries,
                base_delay_s=self.retry_base_delay_s,
            )

        try:
            data = _post(payload)
        except RuntimeError as exc:
            err_lower = str(exc).lower()
            if "http 400" in err_lower and "temperature" in err_lower and "temperature" in payload:
                logger.warning("[http] OpenAI model '%s' rejected temperature=%s; retrying without temperature", model, packet.temperature)
                self._no_temp_models.add(model)
                retry_payload = {k: v for k, v in payload.items() if k != "temperature"}
                data = _post(retry_payload)
            else:
                raise
        choice = (data.get("choices") or [{}])[0]
        text = str(((choice.get("message") or {}).get("content")) or "")
        usage = data.get("usage") or {}
        details = usage.get("prompt_tokens_details") or {}
        return {
            "text": text,
            "finish_reason": str(choice.get("finish_reason") or ""),
            "input_tokens": int(usage.get("prompt_tokens") or 0),
            "output_tokens": int(usage.get("completion_tokens") or 0),
            "thoughts_tokens": 0,
            "cached_tokens": int(details.get("cached_tokens") or 0),
        }

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY is not set.")
        body = json.dumps({"model": "text-embedding-3-small", "input": texts}).encode("utf-8")
        data = _urlopen_json_with_retry(
            lambda: urllib.request.Request(
                "https://api.openai.com/v1/embeddings",
                data=body,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
                method="POST",
            ),
            timeout=60,
            max_retries=self.max_retries,
            base_delay_s=self.retry_base_delay_s,
        )
        return [[float(x) for x in item["embedding"]] for item in (data.get("data") or [])]


class AnthropicProvider(BaseProvider):
    name = "anthropic"

    def __init__(
        self,
        api_key: str | None = None,
        max_retries: int = 4,
        retry_base_delay_s: float = 2.0,
    ) -> None:
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self.max_retries = max_retries
        self.retry_base_delay_s = retry_base_delay_s

    def generate(self, model: str, packet: PromptPacket) -> dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set.")
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": packet.max_output_tokens,
            "temperature": packet.temperature,
            "messages": [{"role": "user", "content": packet.dynamic_suffix}],
        }
        if packet.stable_prefix:
            payload["system"] = [
                {"type": "text", "text": packet.stable_prefix, "cache_control": {"type": "ephemeral"}}
            ]
        body = json.dumps(payload).encode("utf-8")
        data = _urlopen_json_with_retry(
            lambda: urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                },
                method="POST",
            ),
            timeout=180,
            max_retries=self.max_retries,
            base_delay_s=self.retry_base_delay_s,
        )
        blocks = data.get("content") or []
        text = "".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text")
        usage = data.get("usage") or {}
        return {
            "text": text,
            "finish_reason": str(data.get("stop_reason") or ""),
            "input_tokens": int(usage.get("input_tokens") or 0),
            "output_tokens": int(usage.get("output_tokens") or 0),
            "thoughts_tokens": 0,
            "cached_tokens": int(usage.get("cache_read_input_tokens") or 0),
        }

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [_hash_ngram_embedding(t) for t in texts]


class OllamaProvider(BaseProvider):
    name = "ollama"

    def __init__(
        self,
        host: str | None = None,
        embedding_model: str | None = None,
        timeout_s: float | None = None,
        *,
        api_key: str | None = None,
        cloud_host: str | None = None,
        max_retries: int = 4,
        retry_base_delay_s: float = 2.0,
    ) -> None:
        self.host = (host or os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
        self.cloud_host = (cloud_host or os.environ.get("OLLAMA_CLOUD_HOST") or "https://ollama.com").rstrip("/")
        self.api_key = (os.environ.get("OLLAMA_API_KEY", "") if api_key is None else api_key).strip()
        self.embedding_model = (
            embedding_model if embedding_model is not None else os.environ.get("OLLAMA_EMBEDDING_MODEL", "")
        ).strip()
        self.timeout_s = float(os.environ.get("OLLAMA_TIMEOUT_S", "600") if timeout_s is None else timeout_s)
        self.max_retries = max(0, int(max_retries))
        self.retry_base_delay_s = max(0.0, float(retry_base_delay_s))
        self._no_think_models: set[str] = set()
        self._level_think_models: set[str] = set()
        self._always_think_models: set[str] = set()
        self._embed_use_cpu: bool = False

    @property
    def is_cloud_host(self) -> bool:
        return "ollama.com" in self.host.lower()

    def _resolve_endpoint(self, model: str, path: str) -> tuple[str, str, dict[str, str]]:
        """Route :cloud/-cloud models to https://ollama.com when OLLAMA_API_KEY is set, else local daemon."""
        use_cloud_api = (is_ollama_cloud_model(model) and bool(self.api_key)) or self.is_cloud_host
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if use_cloud_api:
            base = self.host if self.is_cloud_host else self.cloud_host
            wire_model = strip_ollama_cloud_suffix(model)
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            return f"{base}{path}", wire_model, headers
        return f"{self.host}{path}", model, headers

    def supports_native_decision_model(self, model: str) -> bool:
        return is_ollama_decision_model(model)

    def generate(self, model: str, packet: PromptPacket) -> dict[str, Any]:
        if is_ollama_decision_model(model):
            raise ValueError(
                f"Ollama decision model '{model}' only supports /v1/systemone via router.decide(), not /api/chat."
            )
        url, wire_model, headers = self._resolve_endpoint(model, "/api/chat")
        messages = []
        if packet.stable_prefix:
            messages.append({"role": "system", "content": packet.stable_prefix})
        messages.append({"role": "user", "content": packet.dynamic_suffix})
        num_predict = int(packet.max_output_tokens)
        if wire_model in self._always_think_models or is_ollama_level_think_model(wire_model):
            if packet.purpose in {"writer_scene", "dialogue_polish"}:
                num_predict = max(num_predict, 12288)
            else:
                num_predict = max(num_predict, 4096)
        options: dict[str, Any] = {
            "temperature": packet.temperature,
            "num_predict": num_predict,
        }
        if not is_ollama_cloud_model(model) and not self.is_cloud_host:
            options["num_ctx"] = _local_ollama_num_ctx()
        eff_min_p = packet.min_p if packet.min_p is not None else packet.metadata.get("min_p")
        if eff_min_p is not None:
            options["min_p"] = float(eff_min_p)
        if packet.metadata.get("top_p") is not None:
            options["top_p"] = float(packet.metadata["top_p"])
        if packet.metadata.get("repeat_penalty") is not None:
            options["repeat_penalty"] = float(packet.metadata["repeat_penalty"])
        elif "kimi" in wire_model.lower() and packet.purpose in {
            "showrunner_episode_polish",
            "episode_revise",
            "episode_punchup",
            "director_silence_pass",
            "writer_scene",
            "dialogue_polish",
            "writer_length_adjust",
            "dialogue_length_adjust",
        }:
            options["repeat_penalty"] = 1.08
        payload: dict[str, Any] = {
            "model": wire_model,
            "messages": messages,
            "stream": True,
            "options": options,
        }
        if packet.response_json and not packet.metadata.get("disable_ollama_json_format"):
            payload["format"] = "json"
        want_no_think = packet.metadata.get("force_no_think") or (
            not packet.metadata.get("allow_think")
            and (
                packet.thinking_budget == 0
                or packet.tier == ModelTier.FAST.value
                or packet.purpose in {
                    "state_diff",
                    "continuity_audit",
                    "director_turn",
                    "actor_turn",
                    "dialogue_polish",
                    "showrunner_episode_polish",
                    "episode_revise",
                    "episode_punchup",
                    "writer_length_adjust",
                    "dialogue_length_adjust",
                    "director_silence_pass",
                    "fast_revision",
                    "enrich_scene_nss",
                    "coverage_eval",
                    "coverage_pairwise",
                    "pitch_prose",
                    "pitch_convert",
                    "pitch_triage",
                    "pitch_diversity",
                    "pitch_punchup",
                }
            )
        )
        if want_no_think and wire_model not in self._no_think_models:
            if (
                is_ollama_level_think_model(wire_model)
                or wire_model in self._level_think_models
                or wire_model in self._always_think_models
            ):
                payload["think"] = "low"
            else:
                payload["think"] = False
        elif (
            not want_no_think
            and wire_model not in self._no_think_models
            and "muse-glimmer" in wire_model.lower()
        ):
            payload["think"] = str(
                packet.metadata.get("ollama_think")
                or ("high" if packet.tier == ModelTier.FRONTIER.value else "medium")
            )
        sent_think_false = payload.get("think") is False

        text_parts: list[str] = []
        thinking_parts: list[str] = []
        in_tok = 0
        out_tok = 0
        cached_tok = 0
        done_reason = ""
        chunk_count = 0
        started = time.monotonic()
        last_heartbeat = started

        attempt = 0
        think_adjusted = 0
        while True:
            text_parts.clear()
            thinking_parts.clear()
            in_tok = 0
            out_tok = 0
            cached_tok = 0
            done_reason = ""
            chunk_count = 0
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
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
                            text_parts.append(str(msg["content"]))
                        if msg.get("thinking"):
                            thinking_parts.append(str(msg["thinking"]))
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
                            logger.info("[ollama] %s streaming (%d chunks, %.0fs elapsed)...", model, chunk_count, now - started)
                            last_heartbeat = now
                dr_low = done_reason.strip().lower()
                if dr_low in {"error", "tool_calls"}:
                    if attempt < self.max_retries:
                        delay = (
                            0.0
                            if self.retry_base_delay_s <= 0.0
                            else self.retry_base_delay_s * (2**attempt) + random.uniform(0.0, 0.5)
                        )
                        logger.warning(
                            "[ollama] Model %s returned done_reason=%r on %s — retrying in %.1fs (attempt %d/%d)",
                            wire_model,
                            done_reason,
                            packet.purpose,
                            delay,
                            attempt + 1,
                            self.max_retries,
                        )
                        if delay > 0.0:
                            time.sleep(delay)
                        attempt += 1
                        continue
                    raise RuntimeError(
                        f"Ollama model '{wire_model}' returned done_reason={done_reason!r} on purpose={packet.purpose} after {attempt + 1} attempt(s)"
                    )
                if (
                    not packet.response_json
                    and not "".join(text_parts).strip()
                    and "".join(thinking_parts).strip()
                    and dr_low == "length"
                    and think_adjusted < 2
                ):
                    think_adjusted += 1
                    old_np = int(options.get("num_predict") or 1024)
                    if wire_model not in self._no_think_models and payload.get("think") is not False:
                        if (
                            is_ollama_level_think_model(wire_model)
                            or wire_model in self._level_think_models
                            or wire_model in self._always_think_models
                        ):
                            payload["think"] = "low"
                            options["num_predict"] = max(old_np * 2, 6144)
                        else:
                            payload["think"] = False
                            options["num_predict"] = max(old_np, 4096)
                    else:
                        if sent_think_false:
                            self._always_think_models.add(wire_model)
                        options["num_predict"] = max(old_np * 2, 6144)
                    logger.warning(
                        "[ollama] Model %s exhausted num_predict=%d in thinking with empty content on %s — "
                        "retrying (think=%r, num_predict=%d)",
                        wire_model,
                        old_np,
                        packet.purpose,
                        payload.get("think"),
                        options["num_predict"],
                    )
                    continue
                break
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="ignore") if hasattr(exc, "read") else str(exc)
                if exc.code == 400 and "think" in payload and "think" in err_body.lower() and think_adjusted < 2:
                    think_adjusted += 1
                    if payload.get("think") is False and _is_think_level_required_error(err_body.lower(), wire_model):
                        payload["think"] = "low"
                        self._level_think_models.add(wire_model)
                    else:
                        payload.pop("think", None)
                        self._no_think_models.add(wire_model)
                    logger.warning(
                        "[ollama] Model %s rejected think parameter (HTTP 400); retrying with think=%r",
                        wire_model,
                        payload.get("think"),
                    )
                    continue
                if exc.code in _TRANSIENT_HTTP_STATUSES and attempt < self.max_retries:
                    delay: float | None = None
                    if exc.headers is not None:
                        raw_retry_after = exc.headers.get("Retry-After")
                        if raw_retry_after is not None:
                            try:
                                delay = max(0.0, float(raw_retry_after))
                            except ValueError:
                                delay = None
                    if delay is None:
                        delay = (
                            0.0
                            if self.retry_base_delay_s <= 0.0
                            else self.retry_base_delay_s * (2**attempt) + random.uniform(0.0, 0.5)
                        )
                    logger.warning(
                        "[ollama] Transient HTTP %d (%s) on %s — retrying in %.1fs (attempt %d/%d)",
                        exc.code,
                        exc.reason,
                        wire_model,
                        delay,
                        attempt + 1,
                        self.max_retries,
                    )
                    if delay > 0.0:
                        time.sleep(delay)
                    attempt += 1
                    continue
                detail = err_body.strip()[:1000]
                raise RuntimeError(f"HTTP {exc.code} {exc.reason} from {_redact_url_secrets(exc.url)}: {detail}") from exc
            except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.IncompleteRead) as exc:
                if attempt < self.max_retries:
                    delay = (
                        0.0
                        if self.retry_base_delay_s <= 0.0
                        else self.retry_base_delay_s * (2**attempt) + random.uniform(0.0, 0.5)
                    )
                    logger.warning(
                        "[ollama] Transient network/stream error on %s (%s) — retrying in %.1fs (attempt %d/%d)",
                        wire_model,
                        exc,
                        delay,
                        attempt + 1,
                        self.max_retries,
                    )
                    if delay > 0.0:
                        time.sleep(delay)
                    attempt += 1
                    continue
                raise

        text = "".join(text_parts)
        thinking_text = "".join(thinking_parts)
        th_tok = _approx_tokens(thinking_text) if thinking_text else 0
        dr_low = done_reason.strip().lower()
        if (
            sent_think_false
            and wire_model not in self._always_think_models
            and ((dr_low == "length" and th_tok >= 64) or th_tok >= 512)
        ):
            self._always_think_models.add(wire_model)
            logger.info(
                "[ollama] Model %s ignored think=False (emitted %d thought tokens, done_reason=%r); "
                "marking always-thinking (using think='low' + higher num_predict headroom).",
                wire_model,
                th_tok,
                done_reason or "stop",
            )
        return {
            "text": text,
            "finish_reason": done_reason,
            "input_tokens": int(in_tok or _approx_tokens(packet.stable_prefix + packet.dynamic_suffix)),
            "output_tokens": int(out_tok or _approx_tokens(text)),
            "thoughts_tokens": th_tok,
            "cached_tokens": int(cached_tok),
        }

    def decide(
        self,
        model: str,
        state: str | dict[str, Any],
        questions: dict[str, Any],
        *,
        images: list[str] | None = None,
    ) -> dict[str, Any]:
        url, wire_model, headers = self._resolve_endpoint(model, "/v1/systemone")
        payload: dict[str, Any] = {
            "model": wire_model,
            "state": state,
            "questions": questions,
        }
        if images:
            payload["images"] = list(images)
        body = json.dumps(payload).encode("utf-8")
        data = _urlopen_json_with_retry(
            lambda: urllib.request.Request(url, data=body, headers=headers, method="POST"),
            timeout=120,
            max_retries=self.max_retries,
            base_delay_s=self.retry_base_delay_s,
        )
        usage = data.get("usage") or {}
        return {
            "answers": dict(data.get("answers") or {}),
            "input_tokens": int(usage.get("input_tokens") or _approx_tokens(json.dumps(payload, ensure_ascii=False))),
            "output_tokens": int(usage.get("output_tokens") or 0),
        }

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self.embedding_model:
            return [_hash_ngram_embedding(t) for t in texts]
        url, wire_model, headers = self._resolve_endpoint(self.embedding_model, "/api/embed")
        fallback_reason: Exception | None = None
        if not self._embed_use_cpu:
            body = json.dumps({"model": wire_model, "input": texts}).encode("utf-8")
            try:
                data = _urlopen_json_with_retry(
                    lambda: urllib.request.Request(url, data=body, headers=headers, method="POST"),
                    timeout=60,
                    max_retries=self.max_retries,
                    base_delay_s=self.retry_base_delay_s,
                )
                vecs = [[float(x) for x in vec] for vec in (data.get("embeddings") or [])]
                if len(vecs) == len(texts):
                    return vecs
                fallback_reason = ValueError(
                    f"expected {len(texts)} embedding vector(s), got {len(vecs)}"
                )
            except (RuntimeError, urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
                fallback_reason = exc
            logger.warning(
                "[ollama] Batch /api/embed failed for %s (%s); retrying per-item on CPU (num_gpu=0).",
                wire_model,
                fallback_reason,
            )

        cpu_retries = min(1, self.max_retries)
        cpu_vecs: list[list[float]] = []
        try:
            for item in texts:
                item_text = item if str(item or "").strip() else " "
                item_body = json.dumps(
                    {
                        "model": wire_model,
                        "input": item_text,
                        "truncate": True,
                        "options": {"num_gpu": 0},
                    }
                ).encode("utf-8")
                data = _urlopen_json_with_retry(
                    lambda b=item_body: urllib.request.Request(url, data=b, headers=headers, method="POST"),
                    timeout=60,
                    max_retries=cpu_retries,
                    base_delay_s=self.retry_base_delay_s,
                )
                raw_vecs = data.get("embeddings") or []
                if not raw_vecs:
                    raise ValueError(f"empty embedding vector returned for {wire_model}")
                cpu_vecs.append([float(x) for x in raw_vecs[0]])
            self._embed_use_cpu = True
            return cpu_vecs
        except (RuntimeError, ValueError, urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            logger.warning(
                "[ollama] /api/embed failed for %s (%s); falling back to local hash embeddings.",
                wire_model,
                exc,
            )
            return [_hash_ngram_embedding(t) for t in texts]


def default_tier_models_for_provider(provider_name: str) -> dict[str, str]:
    """Return tier -> model mapping appropriate for the active provider."""
    p = provider_name.strip().lower()
    if p == "ollama":
        env_llm = os.environ.get("OLLAMA_LLM_MODEL")
        base = env_llm or "qwen4:35b-a3b-q4_K_M"
        fast = os.environ.get("OLLAMA_FAST_MODEL") or base
        return {
            ModelTier.FRONTIER.value: os.environ.get("OLLAMA_THINKING_MODEL") or env_llm or "muse-glimmer-1.5",
            ModelTier.WORKHORSE.value: base,
            ModelTier.FAST.value: fast,
            ModelTier.DECISION.value: os.environ.get("OLLAMA_DECISION_MODEL") or fast,
        }
    if p == "openai":
        return {
            ModelTier.FRONTIER.value: os.environ.get("OPENAI_THINKING_MODEL") or "gpt-6.2-astra",
            ModelTier.WORKHORSE.value: os.environ.get("OPENAI_MODEL") or "gpt-6.2-sol",
            ModelTier.FAST.value: os.environ.get("OPENAI_FAST_MODEL") or "gpt-6-luna",
            ModelTier.DECISION.value: os.environ.get("OPENAI_DECISION_MODEL") or "gpt-6-luna",
        }
    if p == "anthropic":
        return {
            ModelTier.FRONTIER.value: os.environ.get("ANTHROPIC_THINKING_MODEL") or "claude-fable-5.2",
            ModelTier.WORKHORSE.value: os.environ.get("ANTHROPIC_MODEL") or "claude-sonnet-5.5",
            ModelTier.FAST.value: os.environ.get("ANTHROPIC_FAST_MODEL") or "claude-haiku-5.5",
            ModelTier.DECISION.value: os.environ.get("ANTHROPIC_DECISION_MODEL") or "claude-haiku-5.5",
        }
    return {
        ModelTier.FRONTIER.value: os.environ.get("GEMINI_THINKING_MODEL") or "gemini-4-neon",
        ModelTier.WORKHORSE.value: os.environ.get("GEMINI_MODEL") or "gemini-helium",
        ModelTier.FAST.value: os.environ.get("GEMINI_FAST_MODEL") or "gemini-helium",
        ModelTier.DECISION.value: os.environ.get("GEMINI_DECISION_MODEL") or "gemini-decision-2",
    }


class ModelRouter:
    """Routes tiered screenplay harness prompts with prefix caching, budget caps, and usage logging."""

    def __init__(
        self,
        *,
        provider: BaseProvider | None = None,
        tier_models: dict[str, str] | None = None,
        max_cost_usd: float | None = None,
        batch_mode: bool = True,
        usage_ledger_path: str | Path | None = None,
        pricing_path: Path | None = None,
        strict_prefix_stability: bool = False,
    ) -> None:
        self.provider: BaseProvider = provider or GeminiProvider(batch_mode=batch_mode)
        if hasattr(self.provider, "batch_mode"):
            setattr(self.provider, "batch_mode", batch_mode)
        self.tier_models = default_tier_models_for_provider(self.provider.name)
        if tier_models:
            self.tier_models.update(tier_models)
        self.max_cost_usd = max_cost_usd
        self.batch_mode = batch_mode
        self.strict_prefix_stability = strict_prefix_stability
        self.rates = load_pricing_rates(pricing_path)
        self.cache_tracker = PrefixCacheTracker()
        self.total_cost_usd = 0.0
        self.call_count = 0
        self.prefix_warnings: list[str] = []
        self._skip_allow_think_models: set[str] = set()
        self._force_no_think_purposes: dict[tuple[str, str], int] = {}

        if usage_ledger_path is not None:
            self.usage_ledger_path: Path | None = Path(usage_ledger_path)
        elif os.environ.get("SHOTS_USAGE_LEDGER_PATH"):
            self.usage_ledger_path = Path(os.environ["SHOTS_USAGE_LEDGER_PATH"])
        else:
            self.usage_ledger_path = Path(__file__).resolve().parents[3] / "output" / "usage_ledger.jsonl"

    def _compute_cost(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        thoughts_tokens: int,
        cached_tokens: int,
        *,
        used_batch_api: bool = False,
    ) -> float:
        if self.provider.name == "ollama":
            is_cloud = is_ollama_cloud_model(model) or bool(getattr(self.provider, "is_cloud_host", False))
            if not is_cloud and not getattr(self.provider, "bill_tokens", False):
                return 0.0
            if is_cloud:
                rate_in, rate_cached_in, rate_out = lookup_ollama_cloud_rate(model)
                cached = min(max(0, input_tokens), max(0, cached_tokens))
                uncached = max(0, input_tokens - cached)
                billed_out = max(0, output_tokens)
                cost = ((uncached * rate_in) + (cached * rate_cached_in) + (billed_out * rate_out)) / 1_000_000.0
                return round(cost, 6)
        rate_in, rate_out, cache_mult = self.rates.get(model, (1.50, 7.50, 0.05))
        cached = min(max(0, input_tokens), max(0, cached_tokens))
        uncached = max(0, input_tokens - cached)
        billed_out = max(0, output_tokens) + max(0, thoughts_tokens)
        cost = ((uncached * rate_in) + (cached * rate_in * cache_mult) + (billed_out * rate_out)) / 1_000_000.0
        if used_batch_api:
            cost *= 0.5
        return round(cost, 6)

    def _estimate_worst_case_cost(
        self,
        model: str,
        packet: PromptPacket,
        prefix_hit: bool,
        *,
        used_batch_api: bool = False,
    ) -> float:
        in_prefix = _approx_tokens(packet.stable_prefix)
        in_dyn = _approx_tokens(packet.dynamic_suffix)
        cached = in_prefix if (prefix_hit and self.provider.name == "mock") else 0
        expected_out = min(packet.max_output_tokens, 1024)
        return self._compute_cost(model, in_prefix + in_dyn, expected_out, 0, cached, used_batch_api=used_batch_api)

    def _log_usage(self, resp: LLMResponse, purpose: str, *, service_tier: str = "standard") -> None:
        if self.provider.name == "mock" and not getattr(self.provider, "log_usage", False):
            return
        if self.usage_ledger_path is None:
            return
        try:
            self.usage_ledger_path.parent.mkdir(parents=True, exist_ok=True)
            event = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "pipeline": "feature_writer",
                "purpose": purpose,
                "provider": resp.provider,
                "model": resp.model,
                "service_tier": service_tier,
                "prefix_hash": resp.prefix_hash,
                "tokens": {
                    "input": resp.input_tokens,
                    "output": resp.output_tokens,
                    "thoughts": resp.thoughts_tokens,
                    "cached": resp.cached_tokens,
                },
                "estimated_cost": resp.estimated_cost_usd,
            }
            with open(self.usage_ledger_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(event) + "\n")
        except Exception:
            pass

    def _prepare_packet(self, packet: PromptPacket) -> tuple[PromptPacket, str]:
        warnings = validate_prefix_stability(packet.stable_prefix)
        if warnings:
            self.prefix_warnings.extend(warnings)
            if self.strict_prefix_stability:
                raise ValueError(f"Unstable prompt prefix detected: {warnings}")

        model = self.tier_models.get(packet.tier, self.tier_models[ModelTier.WORKHORSE.value])
        if packet.tier == ModelTier.FRONTIER.value and packet.thinking_budget is None:
            packet = PromptPacket(
                stable_prefix=packet.stable_prefix,
                dynamic_suffix=packet.dynamic_suffix,
                purpose=packet.purpose,
                tier=packet.tier,
                response_json=packet.response_json,
                temperature=packet.temperature,
                max_output_tokens=packet.max_output_tokens,
                thinking_budget=4096,
                metadata=packet.metadata,
                cache_control=packet.cache_control,
            )
        cached_max = self._force_no_think_purposes.get((model, packet.purpose))
        if (
            self.provider.name == "ollama"
            and cached_max
            and not packet.metadata.get("allow_think")
            and not self._is_always_thinking_model(model)
        ):
            packet = PromptPacket(
                stable_prefix=packet.stable_prefix,
                dynamic_suffix=packet.dynamic_suffix,
                purpose=packet.purpose,
                tier=packet.tier,
                response_json=packet.response_json,
                temperature=packet.temperature,
                max_output_tokens=max(int(packet.max_output_tokens), cached_max),
                thinking_budget=packet.thinking_budget,
                metadata={**packet.metadata, "force_no_think": True},
                cache_control=packet.cache_control,
            )
        return packet, model

    def _prepare_gemini_sync_packet(
        self,
        model: str,
        packet: PromptPacket,
        prefix_hash: str,
    ) -> tuple[PromptPacket, bool, bool]:
        if self.provider.name != "gemini" or not is_gemini_4_model(model):
            return packet, False, False
        prefix_warm = (
            self.cache_tracker.is_warm(self.provider.name, model, prefix_hash)
            if packet.stable_prefix
            else False
        )
        disable_writes = (
            self.provider.should_disable_cache_writes(
                model, packet, is_batch=False, prefix_warm=prefix_warm
            )
            if hasattr(self.provider, "should_disable_cache_writes")
            else False
        )
        if prefix_warm:
            dispatch_pkt = PromptPacket(
                stable_prefix=packet.stable_prefix,
                dynamic_suffix=packet.dynamic_suffix,
                purpose=packet.purpose,
                tier=packet.tier,
                response_json=packet.response_json,
                temperature=packet.temperature,
                max_output_tokens=packet.max_output_tokens,
                thinking_budget=packet.thinking_budget,
                metadata={**packet.metadata, "_gemini_prefix_warm": True},
                cache_control=packet.cache_control,
            )
        else:
            dispatch_pkt = packet
        return dispatch_pkt, prefix_warm, not disable_writes

    def _record_gemini_cache_outcome(
        self,
        model: str,
        packet: PromptPacket,
        prefix_hash: str,
        resp: LLMResponse,
        *,
        prefix_warm: bool,
        writes_enabled: bool,
    ) -> None:
        if self.provider.name != "gemini" or not is_gemini_4_model(model):
            return
        if writes_enabled and _approx_tokens(packet.stable_prefix) >= _GEMINI4_MIN_CACHEABLE_PREFIX_TOKENS:
            self.cache_tracker.mark_written(self.provider.name, model, prefix_hash)
        elif prefix_warm and resp.cached_tokens == 0 and resp.input_tokens >= 4096:
            self.cache_tracker.invalidate_write(self.provider.name, model, prefix_hash)

    def _finalize_response(
        self,
        model: str,
        packet: PromptPacket,
        raw: dict[str, Any],
        prefix_hash: str,
        prefix_hit: bool,
        *,
        used_batch_api: bool,
    ) -> LLMResponse:
        text = _strip_control_tokens(str(raw.get("text") or ""))
        in_tok = int(raw.get("input_tokens") or (_approx_tokens(packet.stable_prefix) + _approx_tokens(packet.dynamic_suffix)))
        out_tok = int(raw.get("output_tokens") or _approx_tokens(text))
        th_tok = int(raw.get("thoughts_tokens") or 0)
        cached_tok = int(raw.get("cached_tokens") or 0)
        if self.provider.name == "mock" and cached_tok == 0 and prefix_hit and packet.stable_prefix:
            cached_tok = min(in_tok, _approx_tokens(packet.stable_prefix))

        batch_discount = bool(raw.get("batch_api")) or used_batch_api
        cost = self._compute_cost(model, in_tok, out_tok, th_tok, cached_tok, used_batch_api=batch_discount)
        self.total_cost_usd = round(self.total_cost_usd + cost, 6)
        self.call_count += 1

        resp = LLMResponse(
            text=text,
            model=model,
            provider=self.provider.name,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cached_tokens=cached_tok,
            thoughts_tokens=th_tok,
            estimated_cost_usd=cost,
            prefix_hash=prefix_hash,
            raw_json=None,
            finish_reason=str(raw.get("finish_reason") or ""),
        )
        self._log_usage(resp, packet.purpose, service_tier="batch" if batch_discount else "standard")

        if packet.response_json:
            cleaned = _strip_json_fences(text)
            finish_reason = str(raw.get("finish_reason") or "")
            try:
                resp.raw_json = json.loads(cleaned)
            except json.JSONDecodeError as exc:
                recovered = None
                decommaed = re.sub(r",\s*([}\]])", r"\1", cleaned)
                if decommaed != cleaned:
                    try:
                        obj = json.loads(decommaed)
                        if isinstance(obj, (dict, list)):
                            recovered = obj
                    except json.JSONDecodeError:
                        recovered = None
                if recovered is None and finish_reason.lower() not in {"length", "max_tokens"}:
                    for candidate in (cleaned, decommaed):
                        recovered = _extract_embedded_json(candidate)
                        if recovered is not None:
                            break
                if recovered is not None:
                    resp.raw_json = recovered
                else:
                    raise ValueError(
                        f"Invalid JSON response for purpose={packet.purpose} model={model} "
                        f"finish_reason={finish_reason!r} output_tokens={out_tok} "
                        f"thoughts_tokens={th_tok}: {exc}; tail={cleaned[-200:]!r}"
                    ) from exc
        return resp

    def _is_always_thinking_model(self, model: str) -> bool:
        if self.provider.name != "ollama":
            return False
        if is_ollama_level_think_model(model):
            return True
        always = getattr(self.provider, "_always_think_models", ())
        if not always:
            return False
        return model in always or strip_ollama_cloud_suffix(model) in always

    def _thoughts_starved_budget(self, *, text: str, thoughts_tokens: int, output_tokens: int) -> bool:
        if self.provider.name not in {"ollama", "gemini"} or thoughts_tokens <= 0:
            return False
        if not text.strip():
            return True
        return thoughts_tokens >= max(2048, int(max(output_tokens, thoughts_tokens) * 0.5))

    def call(self, packet: PromptPacket) -> LLMResponse:
        packet, model = self._prepare_packet(packet)
        prefix_hash, prefix_hit = self.cache_tracker.check_and_record(self.provider.name, model, packet.stable_prefix)

        if self.max_cost_usd is not None:
            projected = self.total_cost_usd + self._estimate_worst_case_cost(
                model, packet, prefix_hit=prefix_hit, used_batch_api=False
            )
            if projected > self.max_cost_usd:
                raise BudgetExceededError(
                    f"Projected spend ${projected:.4f} exceeds max_cost_usd=${self.max_cost_usd:.4f} at purpose={packet.purpose}"
                )

        logger.info(
            "[llm] Calling %s/%s (tier=%s, purpose=%s, max_tokens=%d, spent=$%.4f)",
            self.provider.name,
            model,
            packet.tier,
            packet.purpose,
            packet.max_output_tokens,
            self.total_cost_usd,
        )
        t0 = time.monotonic()
        dispatch_pkt, prefix_warm, writes_enabled = self._prepare_gemini_sync_packet(
            model, packet, prefix_hash
        )
        raw = self.provider.generate(model, dispatch_pkt)
        truncated_json = False
        retry_suffix = packet.dynamic_suffix
        retry_temp = packet.temperature
        retry_metadata = dict(packet.metadata)
        try:
            resp = self._finalize_response(
                model,
                packet,
                raw,
                prefix_hash,
                prefix_hit,
                used_batch_api=False,
            )
            self._record_gemini_cache_outcome(
                model,
                packet,
                prefix_hash,
                resp,
                prefix_warm=prefix_warm,
                writes_enabled=writes_enabled,
            )
            finish_reason = str(raw.get("finish_reason") or "OK")
            logger.info(
                "[llm] Done %s (%s) in %.1fs | tokens in=%d out=%d thoughts=%d cached=%d | cost=$%.4f (total=$%.4f) finish=%s",
                packet.purpose,
                model,
                time.monotonic() - t0,
                resp.input_tokens,
                resp.output_tokens,
                resp.thoughts_tokens,
                resp.cached_tokens,
                resp.estimated_cost_usd,
                self.total_cost_usd,
                finish_reason,
            )
            if finish_reason not in {"MAX_TOKENS", "length", "max_tokens"}:
                return resp
            retry_packet = self._build_truncated_output_retry_packet(packet, raw, resp, model=model)
            if retry_packet is None:
                return resp
        except ValueError:
            if not packet.response_json:
                raise
            retry_packet = self._build_json_retry_packet(packet, raw, model=model)
            if retry_packet is None:
                raise
            return self._execute_retry_packet(model, retry_packet, strict_budget=True)

        retry_resp = self._execute_retry_packet(model, retry_packet, strict_budget=False, fallback_resp=resp)
        return retry_resp

    def _build_truncated_output_retry_packet(
        self,
        packet: PromptPacket,
        raw: dict[str, Any],
        resp: LLMResponse,
        *,
        model: str,
    ) -> PromptPacket | None:
        """Build a retry PromptPacket when a response stops at MAX_TOKENS/length, or None if not retryable."""
        finish_reason = str(raw.get("finish_reason") or "")
        if finish_reason not in {"MAX_TOKENS", "length", "max_tokens"}:
            return None
        thought_exhausted = self._thoughts_starved_budget(
            text=resp.text,
            thoughts_tokens=resp.thoughts_tokens,
            output_tokens=resp.output_tokens,
        )
        if thought_exhausted and (
            int(packet.max_output_tokens) <= 2048 or packet.purpose in {"actor_turn", "director_turn"}
        ):
            if self._is_always_thinking_model(model):
                bumped_max = min(32768, max(int(packet.max_output_tokens) * 2, 4096))
            else:
                bumped_max = max(int(packet.max_output_tokens), 2048)
        else:
            bumped_max = min(32768, max(int(packet.max_output_tokens) * 2, 8192))
        if bumped_max <= int(packet.max_output_tokens) and not thought_exhausted:
            return None
        retry_metadata = dict(packet.metadata)
        if thought_exhausted:
            retry_metadata["force_no_think"] = True
            retry_metadata["repeat_penalty"] = 1.15
            if self.provider.name == "ollama" and not self._is_always_thinking_model(model):
                self._force_no_think_purposes[(model, packet.purpose)] = max(
                    self._force_no_think_purposes.get((model, packet.purpose), 0),
                    bumped_max,
                )
        logger.warning(
            "[llm] Truncated output on %s (finish=%s%s); retrying with max_output_tokens=%d",
            packet.purpose,
            finish_reason,
            ", thoughts exhausted budget; disabling think" if thought_exhausted else "",
            bumped_max,
        )
        return PromptPacket(
            stable_prefix=packet.stable_prefix,
            dynamic_suffix=packet.dynamic_suffix,
            purpose=packet.purpose,
            tier=packet.tier,
            response_json=packet.response_json,
            temperature=packet.temperature,
            min_p=packet.min_p,
            max_output_tokens=bumped_max,
            thinking_budget=packet.thinking_budget,
            metadata=retry_metadata,
            cache_control=packet.cache_control,
        )

    def _build_json_retry_packet(
        self,
        packet: PromptPacket,
        raw: dict[str, Any],
        *,
        model: str = "",
    ) -> PromptPacket | None:
        """Build a retry PromptPacket after a JSON parse/truncation ValueError, or None if not retryable."""
        finish_reason = str(raw.get("finish_reason") or "")
        retry_suffix = packet.dynamic_suffix
        retry_temp = packet.temperature
        retry_metadata = dict(packet.metadata)
        retry_metadata["repeat_penalty"] = 1.15
        if finish_reason in {"MAX_TOKENS", "length", "max_tokens"}:
            thought_exhausted = self._thoughts_starved_budget(
                text=str(raw.get("text") or ""),
                thoughts_tokens=int(raw.get("thoughts_tokens") or 0),
                output_tokens=int(raw.get("output_tokens") or 0),
            )
            raw_text_stripped = _strip_json_fences(str(raw.get("text") or ""))
            leaked_prose = bool(raw_text_stripped) and not raw_text_stripped.startswith(("{", "["))
            if thought_exhausted:
                retry_metadata["force_no_think"] = True
                if int(packet.max_output_tokens) <= 2048 or packet.purpose in {"actor_turn", "director_turn"}:
                    if model and self._is_always_thinking_model(model):
                        bumped_max = min(32768, max(int(packet.max_output_tokens) * 2, 4096))
                    else:
                        bumped_max = max(int(packet.max_output_tokens), 2048)
                else:
                    bumped_max = min(32768, max(int(packet.max_output_tokens) * 2, 12288))
                if self.provider.name == "ollama" and model and not self._is_always_thinking_model(model):
                    self._force_no_think_purposes[(model, packet.purpose)] = max(
                        self._force_no_think_purposes.get((model, packet.purpose), 0),
                        bumped_max,
                    )
                retry_suffix = (
                    packet.dynamic_suffix
                    + "\n\nIMPORTANT: Output ONLY a single complete, strictly valid JSON object starting with '{' and ending with '}'. Do not include any preamble, planning text, or commentary."
                )
            elif leaked_prose:
                retry_metadata["force_no_think"] = True
                retry_temp = min(float(packet.temperature), 0.2)
                bumped_max = max(int(packet.max_output_tokens), 8192)
                retry_suffix = (
                    packet.dynamic_suffix
                    + "\n\nIMPORTANT: Output ONLY a single complete, strictly valid JSON object starting with '{' and ending with '}'. Do not include any preamble, planning text, or commentary."
                )
            else:
                bumped_max = min(32768, max(int(packet.max_output_tokens) * 2, 8192))
            if bumped_max <= int(packet.max_output_tokens) and not (thought_exhausted or leaked_prose):
                return None
            reason_note = (
                ", thoughts exhausted budget; disabling think"
                if thought_exhausted
                else (", leaked non-JSON prose; tightening JSON constraints" if leaked_prose else "")
            )
            logger.warning(
                "[llm] Truncated JSON on %s (finish=%s%s); retrying with max_output_tokens=%d",
                packet.purpose,
                finish_reason,
                reason_note,
                bumped_max,
            )
        else:
            bumped_max = max(int(packet.max_output_tokens), 2048)
            retry_temp = min(float(packet.temperature), 0.2)
            if self.provider.name == "ollama":
                if float(packet.temperature) <= 0.0:
                    retry_temp = 0.2
                retry_metadata["disable_ollama_json_format"] = True
            if model in self._skip_allow_think_models:
                retry_metadata.pop("allow_think", None)
                retry_metadata["force_no_think"] = True
            elif (
                int(raw.get("thoughts_tokens") or 0) == 0
                and packet.tier != ModelTier.FAST.value
                and packet.purpose not in {"state_diff", "continuity_audit"}
            ):
                retry_metadata["allow_think"] = True
            elif self.provider.name == "ollama" and int(raw.get("thoughts_tokens") or 0) > 0:
                retry_metadata.pop("allow_think", None)
                retry_metadata["force_no_think"] = True
            if (
                self.provider.name == "ollama"
                and packet.purpose in {"director_turn", "actor_turn"}
                and retry_metadata.get("force_no_think")
                and not (model and self._is_always_thinking_model(model))
            ):
                bumped_max = min(int(packet.max_output_tokens), 512 if packet.purpose == "director_turn" else 768)
            retry_suffix = (
                packet.dynamic_suffix
                + "\n\nIMPORTANT: Return ONLY a single complete, strictly valid JSON object with properly closed strings and braces."
            )
            logger.warning(
                "[llm] Malformed JSON on %s (finish=%s); retrying once with strict-JSON instruction",
                packet.purpose,
                finish_reason or "stop",
            )
        return PromptPacket(
            stable_prefix=packet.stable_prefix,
            dynamic_suffix=retry_suffix,
            purpose=packet.purpose,
            tier=packet.tier,
            response_json=packet.response_json,
            temperature=retry_temp,
            min_p=packet.min_p,
            max_output_tokens=bumped_max,
            thinking_budget=packet.thinking_budget,
            metadata=retry_metadata,
            cache_control=packet.cache_control,
        )

    def _execute_retry_packet(
        self,
        model: str,
        retry_packet: PromptPacket,
        *,
        strict_budget: bool,
        fallback_resp: LLMResponse | None = None,
    ) -> LLMResponse:
        retry_hash, retry_hit = self.cache_tracker.check_and_record(
            self.provider.name, model, retry_packet.stable_prefix
        )
        if self.max_cost_usd is not None:
            retry_projected = self.total_cost_usd + self._estimate_worst_case_cost(
                model, retry_packet, prefix_hit=retry_hit, used_batch_api=False
            )
            if retry_projected > self.max_cost_usd:
                if not strict_budget and fallback_resp is not None:
                    logger.warning(
                        "[llm] Skipping truncated-output retry for %s (projected $%.4f > max_cost_usd=$%.4f)",
                        retry_packet.purpose,
                        retry_projected,
                        self.max_cost_usd,
                    )
                    return fallback_resp
                raise BudgetExceededError(
                    f"Projected spend ${retry_projected:.4f} exceeds max_cost_usd=${self.max_cost_usd:.4f} at purpose={retry_packet.purpose}"
                )
        t1 = time.monotonic()
        dispatch_retry, retry_warm, retry_writes_enabled = self._prepare_gemini_sync_packet(
            model, retry_packet, retry_hash
        )
        retry_raw = self.provider.generate(model, dispatch_retry)
        try:
            retry_resp = self._finalize_response(
                model,
                retry_packet,
                retry_raw,
                retry_hash,
                retry_hit,
                used_batch_api=False,
            )
            self._record_gemini_cache_outcome(
                model,
                retry_packet,
                retry_hash,
                retry_resp,
                prefix_warm=retry_warm,
                writes_enabled=retry_writes_enabled,
            )
        except ValueError:
            retry_finish = str(retry_raw.get("finish_reason") or "").lower()
            retry_thoughts = int(retry_raw.get("thoughts_tokens") or 0)
            retry_text = str(retry_raw.get("text") or "")
            retry_thought_exhausted = (
                (self.provider.name == "ollama" and retry_thoughts > 0 and not retry_text.strip())
                or (
                    retry_finish in {"max_tokens", "length"}
                    and self._thoughts_starved_budget(
                        text=retry_text,
                        thoughts_tokens=retry_thoughts,
                        output_tokens=int(retry_raw.get("output_tokens") or 0),
                    )
                )
            )
            retry_cleaned = _strip_json_fences(retry_text)
            retry_non_json_prose = bool(retry_cleaned) and not retry_cleaned.startswith(("{", "["))
            leaked_prose_at_length = (
                retry_finish in {"max_tokens", "length"}
                and retry_non_json_prose
                and (
                    bool(retry_packet.metadata.get("force_no_think"))
                    or self.provider.name == "ollama"
                )
            )
            can_final_recover = retry_packet.response_json and (
                retry_thought_exhausted
                or leaked_prose_at_length
                or (
                    retry_finish not in {"max_tokens", "length"}
                    and (
                        bool(retry_packet.metadata.get("force_no_think"))
                        or retry_non_json_prose
                    )
                )
            )
            if not can_final_recover:
                raise
            if retry_thought_exhausted:
                if retry_packet.metadata.get("allow_think"):
                    self._skip_allow_think_models.add(model)
                logger.warning(
                    "[llm] Retry thoughts exhausted budget on %s (finish=%s); disabling think at temperature=0.0",
                    retry_packet.purpose,
                    retry_finish or "length",
                )
            else:
                logger.warning(
                    "[llm] Non-JSON output after think-disabled retry on %s (finish=%s); retrying once at temperature=0.0",
                    retry_packet.purpose,
                    retry_finish or "stop",
                )
            final_meta = dict(retry_packet.metadata)
            final_meta.pop("allow_think", None)
            final_meta["force_no_think"] = True
            final_meta["repeat_penalty"] = 1.15
            if retry_thought_exhausted and self._is_always_thinking_model(model):
                final_max_tokens = min(32768, max(int(retry_packet.max_output_tokens) * 2, 4096))
            elif leaked_prose_at_length:
                final_max_tokens = min(32768, max(int(retry_packet.max_output_tokens), 4096))
            else:
                final_max_tokens = retry_packet.max_output_tokens
            final_pkt = PromptPacket(
                stable_prefix=retry_packet.stable_prefix,
                dynamic_suffix=(
                    retry_packet.dynamic_suffix
                    + "\n\nCRITICAL: Return ONLY raw JSON starting with '{' and nothing else."
                ),
                purpose=retry_packet.purpose,
                tier=retry_packet.tier,
                response_json=True,
                temperature=0.0,
                max_output_tokens=final_max_tokens,
                thinking_budget=retry_packet.thinking_budget,
                metadata=final_meta,
                cache_control=retry_packet.cache_control,
            )
            f_hash, f_hit = self.cache_tracker.check_and_record(
                self.provider.name, model, final_pkt.stable_prefix
            )
            if self.max_cost_usd is not None:
                f_proj = self.total_cost_usd + self._estimate_worst_case_cost(
                    model, final_pkt, prefix_hit=f_hit, used_batch_api=False
                )
                if f_proj > self.max_cost_usd:
                    raise BudgetExceededError(
                        f"Projected spend ${f_proj:.4f} exceeds max_cost_usd=${self.max_cost_usd:.4f} at purpose={final_pkt.purpose}"
                    )
            t1 = time.monotonic()
            dispatch_final, final_warm, final_writes_enabled = self._prepare_gemini_sync_packet(
                model, final_pkt, f_hash
            )
            retry_raw = self.provider.generate(model, dispatch_final)
            retry_resp = self._finalize_response(
                model,
                final_pkt,
                retry_raw,
                f_hash,
                f_hit,
                used_batch_api=False,
            )
            self._record_gemini_cache_outcome(
                model,
                final_pkt,
                f_hash,
                retry_resp,
                prefix_warm=final_warm,
                writes_enabled=final_writes_enabled,
            )
            retry_packet = final_pkt
        logger.info(
            "[llm] Done retry %s (%s) in %.1fs | tokens in=%d out=%d thoughts=%d cached=%d | cost=$%.4f (total=$%.4f) finish=%s",
            retry_packet.purpose,
            model,
            time.monotonic() - t1,
            retry_resp.input_tokens,
            retry_resp.output_tokens,
            retry_resp.thoughts_tokens,
            retry_resp.cached_tokens,
            retry_resp.estimated_cost_usd,
            self.total_cost_usd,
            str(retry_raw.get("finish_reason") or "OK"),
        )
        return retry_resp

    def call_batch(
        self,
        packets: list[PromptPacket],
        *,
        max_sync_workers: int = 1,
    ) -> list[LLMResponse]:
        """Execute a homogeneous/heterogeneous list of packets, using the Batch API when eligible."""
        if not packets:
            return []

        prepared: list[tuple[int, PromptPacket, str]] = []
        grouped: dict[str, list[tuple[int, PromptPacket]]] = {}
        for idx, pkt in enumerate(packets):
            prep_pkt, model = self._prepare_packet(pkt)
            prepared.append((idx, prep_pkt, model))
            grouped.setdefault(model, []).append((idx, prep_pkt))

        group_use_batch: dict[str, bool] = {
            model: bool(self.batch_mode and len(items) >= 2 and self.provider.supports_batch_api(model))
            for model, items in grouped.items()
        }

        if self.max_cost_usd is not None:
            projected = self.total_cost_usd
            seen_prefixes: set[tuple[str, str, str]] = set()
            for _, prep_pkt, model in prepared:
                p_hash = self.cache_tracker.hash_prefix(prep_pkt.stable_prefix)
                key = (self.provider.name, model, p_hash)
                prior_hit = bool(prep_pkt.stable_prefix) and (
                    (key in self.cache_tracker._seen) or (key in seen_prefixes)
                )
                if prep_pkt.stable_prefix:
                    seen_prefixes.add(key)
                projected += self._estimate_worst_case_cost(
                    model,
                    prep_pkt,
                    prefix_hit=prior_hit,
                    used_batch_api=group_use_batch[model],
                )
                if projected > self.max_cost_usd:
                    raise BudgetExceededError(
                        f"Projected spend ${projected:.4f} exceeds max_cost_usd=${self.max_cost_usd:.4f} at purpose={prep_pkt.purpose}"
                    )

        results: list[LLMResponse | None] = [None] * len(packets)
        for model, items in grouped.items():
            use_batch = group_use_batch[model]
            group_packets = [pkt for _, pkt in items]
            purposes = sorted({p.purpose for p in group_packets})
            logger.info(
                "[llm] Dispatching %d requests to %s/%s via %s (purposes=%s)",
                len(group_packets),
                self.provider.name,
                model,
                "batch_api" if use_batch else "sync",
                purposes,
            )
            t0 = time.monotonic()
            if use_batch:
                raw_list = self.provider.generate_batch(model, group_packets)
                for (orig_idx, pkt), raw in zip(items, raw_list):
                    p_hash, prefix_hit = self.cache_tracker.check_and_record(self.provider.name, model, pkt.stable_prefix)
                    try:
                        resp = self._finalize_response(
                            model,
                            pkt,
                            raw,
                            p_hash,
                            prefix_hit,
                            used_batch_api=True,
                        )
                    except ValueError:
                        if not pkt.response_json:
                            raise
                        retry_packet = self._build_json_retry_packet(pkt, raw, model=model)
                        if retry_packet is None:
                            raise
                        results[orig_idx] = self._execute_retry_packet(model, retry_packet, strict_budget=True)
                        continue
                    retry_packet = self._build_truncated_output_retry_packet(pkt, raw, resp, model=model)
                    if retry_packet is not None:
                        resp = self._execute_retry_packet(model, retry_packet, strict_budget=False, fallback_resp=resp)
                    results[orig_idx] = resp
            else:
                dispatched: list[tuple[int, PromptPacket, str, bool, dict[str, Any], bool, bool]] = []
                can_parallel_sync = (
                    max_sync_workers > 1
                    and len(items) > 1
                    and self.provider.name != "mock"
                    and not (self.provider.name == "ollama" and not is_ollama_cloud_model(model))
                )
                if can_parallel_sync:
                    prep_entries: list[tuple[int, PromptPacket, str, bool, PromptPacket, bool, bool]] = []
                    for pos, (orig_idx, pkt) in enumerate(items):
                        p_hash, prefix_hit = self.cache_tracker.check_and_record(
                            self.provider.name, model, pkt.stable_prefix
                        )
                        dispatch_pkt, prefix_warm, writes_enabled = self._prepare_gemini_sync_packet(
                            model, pkt, p_hash
                        )
                        if (
                            pos == 0
                            and self.provider.name == "gemini"
                            and is_gemini_4_model(model)
                            and writes_enabled
                            and _approx_tokens(pkt.stable_prefix) >= _GEMINI4_MIN_CACHEABLE_PREFIX_TOKENS
                        ):
                            raw0 = self.provider.generate(model, dispatch_pkt)
                            self.cache_tracker.mark_written(self.provider.name, model, p_hash)
                            dispatched.append((orig_idx, pkt, p_hash, prefix_hit, raw0, prefix_warm, writes_enabled))
                            continue
                        prep_entries.append((orig_idx, pkt, p_hash, prefix_hit, dispatch_pkt, prefix_warm, writes_enabled))
                    if prep_entries:
                        workers = min(int(max_sync_workers), len(prep_entries))
                        with ThreadPoolExecutor(max_workers=workers) as pool:
                            futs = [
                                pool.submit(self.provider.generate, model, d_pkt)
                                for _oi, _pkt, _ph, _phit, d_pkt, _pw, _we in prep_entries
                            ]
                            for (orig_idx, pkt, p_hash, prefix_hit, _d_pkt, prefix_warm, writes_enabled), fut in zip(
                                prep_entries, futs
                            ):
                                dispatched.append(
                                    (orig_idx, pkt, p_hash, prefix_hit, fut.result(), prefix_warm, writes_enabled)
                                )
                else:
                    for orig_idx, pkt in items:
                        p_hash, prefix_hit = self.cache_tracker.check_and_record(
                            self.provider.name, model, pkt.stable_prefix
                        )
                        dispatch_pkt, prefix_warm, writes_enabled = self._prepare_gemini_sync_packet(
                            model, pkt, p_hash
                        )
                        raw = self.provider.generate(model, dispatch_pkt)
                        if (
                            self.provider.name == "gemini"
                            and is_gemini_4_model(model)
                            and writes_enabled
                            and _approx_tokens(pkt.stable_prefix) >= _GEMINI4_MIN_CACHEABLE_PREFIX_TOKENS
                        ):
                            self.cache_tracker.mark_written(self.provider.name, model, p_hash)
                        dispatched.append((orig_idx, pkt, p_hash, prefix_hit, raw, prefix_warm, writes_enabled))
                for orig_idx, pkt, p_hash, prefix_hit, raw, prefix_warm, writes_enabled in dispatched:
                    try:
                        resp = self._finalize_response(
                            model,
                            pkt,
                            raw,
                            p_hash,
                            prefix_hit,
                            used_batch_api=False,
                        )
                        self._record_gemini_cache_outcome(
                            model,
                            pkt,
                            p_hash,
                            resp,
                            prefix_warm=prefix_warm,
                            writes_enabled=writes_enabled,
                        )
                    except ValueError:
                        if not pkt.response_json:
                            raise
                        retry_packet = self._build_json_retry_packet(pkt, raw, model=model)
                        if retry_packet is None:
                            raise
                        results[orig_idx] = self._execute_retry_packet(model, retry_packet, strict_budget=True)
                        continue
                    retry_packet = self._build_truncated_output_retry_packet(pkt, raw, resp, model=model)
                    if retry_packet is not None:
                        resp = self._execute_retry_packet(model, retry_packet, strict_budget=False, fallback_resp=resp)
                    results[orig_idx] = resp
            logger.info(
                "[llm] Completed %d requests on %s in %.1fs (total=$%.4f)",
                len(group_packets),
                model,
                time.monotonic() - t0,
                self.total_cost_usd,
            )

        return [r for r in results if r is not None]

    def supports_native_decision(self, tier: str = ModelTier.DECISION.value) -> bool:
        model = self.tier_models.get(tier, self.tier_models[ModelTier.DECISION.value])
        return self.provider.supports_native_decision_model(model)

    def decide(
        self,
        state: str | dict[str, Any],
        questions: dict[str, Any],
        *,
        purpose: str = "decision",
        tier: str = ModelTier.DECISION.value,
        images: list[str] | None = None,
    ) -> DecisionResponse:
        model = self.tier_models.get(tier, self.tier_models[ModelTier.DECISION.value])
        approx_in = _approx_tokens(json.dumps({"state": state, "questions": questions}, ensure_ascii=False))
        if self.max_cost_usd is not None:
            projected = self.total_cost_usd + self._compute_cost(model, approx_in, 1, 0, 0)
            if projected > self.max_cost_usd:
                raise BudgetExceededError(
                    f"Projected spend ${projected:.4f} exceeds max_cost_usd=${self.max_cost_usd:.4f} at purpose={purpose}"
                )

        logger.info("[llm] Deciding via %s/%s (purpose=%s)", self.provider.name, model, purpose)
        t0 = time.monotonic()
        raw = self.provider.decide(model, state, questions, images=images)
        answers = dict(raw.get("answers") or {})
        in_tok = int(raw.get("input_tokens") or approx_in)
        out_tok = int(raw.get("output_tokens") or 0)
        cost = self._compute_cost(model, in_tok, out_tok, 0, 0)
        self.total_cost_usd = round(self.total_cost_usd + cost, 6)
        self.call_count += 1
        logger.info(
            "[llm] Decision %s (%s) in %.1fs (cost=$%.4f total=$%.4f)",
            purpose,
            model,
            time.monotonic() - t0,
            cost,
            self.total_cost_usd,
        )

        self._log_usage(
            LLMResponse(
                text=json.dumps(answers, ensure_ascii=False),
                model=model,
                provider=self.provider.name,
                input_tokens=in_tok,
                output_tokens=out_tok,
                cached_tokens=0,
                thoughts_tokens=0,
                estimated_cost_usd=cost,
                prefix_hash="",
                raw_json=answers,
            ),
            purpose,
        )
        return DecisionResponse(
            answers=answers,
            model=model,
            provider=self.provider.name,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=cost,
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        logger.info("[embed] Embedding %d item(s) via %s", len(texts), self.provider.name)
        t0 = time.monotonic()
        vecs = self.provider.embed(texts)
        logger.info("[embed] Embedded %d item(s) in %.1fs", len(vecs), time.monotonic() - t0)
        return vecs


KNOWN_PROVIDERS: tuple[str, ...] = ("gemini", "openai", "anthropic", "ollama", "mock")


def parse_model_spec(spec: str, default_provider: str = "gemini") -> tuple[str, str | None]:
    """Parse ``provider`` or ``provider:model`` (including ``ollama:tag:size``) into ``(provider, model)``."""
    fallback = default_provider.strip().lower() or "gemini"
    raw = str(spec or "").strip()
    if not raw:
        return fallback, None
    low = raw.lower()
    if low in {"ollama-cloud", "ollama_cloud"}:
        return "ollama", None
    if low in KNOWN_PROVIDERS:
        return low, None
    if ":" in raw:
        prefix, rest = raw.split(":", 1)
        p_low = prefix.strip().lower()
        if p_low in {"ollama-cloud", "ollama_cloud"}:
            model_part = rest.strip()
            if not model_part:
                return "ollama", None
            return "ollama", model_part if is_ollama_cloud_model(model_part) else f"{model_part}:cloud"
        if p_low in KNOWN_PROVIDERS:
            model_part = rest.strip() or None
            return p_low, model_part
    # Bare model name without explicit provider prefix
    if is_ollama_cloud_model(raw):
        return "ollama", raw
    if low.startswith("muse-glimmer"):
        return "ollama", raw
    if low.startswith(("gemini", "gemma")):
        return "gemini", raw
    if low.startswith(("gpt-", "gpt_", "o1", "o3", "o4")):
        return "openai", raw
    if low.startswith("claude"):
        return "anthropic", raw
    return fallback, raw


def infer_model_family(provider_name: str, model_name: str | None = None) -> str:
    """Return canonical model-family identifier for cross-family judge isolation."""
    p = provider_name.strip().lower()
    if p in {"gemini", "openai", "anthropic"}:
        return p
    if p == "ollama":
        if model_name:
            m_clean = model_name.strip().lower()
            m_match = re.match(r"^[a-z]+", m_clean)
            stem = m_match.group(0) if m_match else ""
            if stem == "gemma":
                return "gemini"
            if stem:
                return f"ollama:{stem}"
        return "ollama"
    return p


def alternate_same_family_model(provider_name: str, current_model: str | None) -> str:
    """Pick an alternate model within the same provider family for last-resort judge fallback."""
    p = provider_name.strip().lower()
    cur = (current_model or "").strip()
    if p == "gemini":
        return "gemini-4-argon" if cur != "gemini-4-argon" else "gemini-4-neon"
    if p == "openai":
        return "gpt-6.2-astra" if cur != "gpt-6.2-astra" else "gpt-6.2-sol"
    if p == "anthropic":
        return "claude-fable-5.2" if cur != "claude-fable-5.2" else "claude-sonnet-5.5"
    if p == "ollama":
        return cur or default_tier_models_for_provider("ollama")[ModelTier.WORKHORSE.value]
    return cur or default_tier_models_for_provider(p)[ModelTier.WORKHORSE.value]


def list_ollama_chat_models(host: str | None = None, timeout_s: float = 1.5) -> list[str]:
    """Query local Ollama ``/api/tags`` for installed chat models, returning ``[]`` on failure."""
    base = (host or os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
    req = urllib.request.Request(f"{base}/api/tags", method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []
    out: list[str] = []
    for entry in data.get("models") or []:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or entry.get("model") or "").strip()
        if not name:
            continue
        low = name.lower()
        if "embed" in low or is_ollama_decision_model(name):
            continue
        out.append(name)
    return out


def is_high_slop_prose_spec(spec: str, default_provider: str = "gemini") -> bool:
    """Return True when a model spec targets a high-slop or structural-only model unsuited for final Fountain prose."""
    prov, model = parse_model_spec(spec, default_provider=default_provider)
    m_low = (model or "").strip().lower()
    if prov == "gemini" and (not m_low or m_low.startswith(("gemini-4", "gemini-helium", "gemini-3"))):
        return True
    if "deepseek-v4.1-flash" in m_low or "deepseek-v4-pro" in m_low:
        return True
    return False


def resolve_cinemas_role_defaults(
    default_provider: str = "ollama",
    *,
    has_gemini: bool | None = None,
    has_openai: bool | None = None,
    has_ollama_cloud: bool | None = None,
) -> dict[str, str]:
    """Return CINE-MAS role-aligned model specs given available credentials (no Anthropic key required)."""
    gem_ok = bool(os.environ.get("GEMINI_API_KEY", "").strip()) if has_gemini is None else bool(has_gemini)
    oa_ok = bool(os.environ.get("OPENAI_API_KEY", "").strip()) if has_openai is None else bool(has_openai)
    cloud_ok = (
        (bool(os.environ.get("OLLAMA_API_KEY", "").strip()) or default_provider.strip().lower() == "ollama")
        if has_ollama_cloud is None
        else bool(has_ollama_cloud)
    )

    local_plan_override = ""
    if cloud_ok:
        prose_spec = "ollama:kimi-k3.1-pro:cloud"
        lead_sandbox = "ollama:gemma4:cloud"
        antagonist_sandbox = "ollama:glm-5.4:cloud"
        fast_spec = "ollama:deepseek-v4.1-flash:cloud"
    elif oa_ok:
        prose_spec = "openai:gpt-6.2-sol"
        lead_sandbox = "openai:gpt-6.2-sol"
        antagonist_sandbox = "openai:gpt-6.2-sol"
        fast_spec = "openai:gpt-6-luna"
    else:
        local_base = os.environ.get("OLLAMA_LLM_MODEL") or "qwen4:35b-a3b-q4_K_M"
        local_plan = os.environ.get("OLLAMA_THINKING_MODEL") or os.environ.get("OLLAMA_LLM_MODEL") or "muse-glimmer-1.5"
        prose_spec = f"ollama:{local_base}"
        lead_sandbox = f"ollama:{local_base}"
        antagonist_sandbox = f"ollama:{local_base}"
        fast_spec = f"ollama:{os.environ.get('OLLAMA_FAST_MODEL') or local_base}"
        local_plan_override = f"ollama:{local_plan}"

    plan_spec = "gemini:gemini-4-neon" if gem_ok else (local_plan_override or prose_spec)
    audit_spec = "gemini:gemini-4-neon" if gem_ok else ("ollama:glm-5.4:cloud" if cloud_ok else plan_spec)

    judges: list[str] = []
    if oa_ok:
        judges.append("openai:gpt-6.2-sol")
    if gem_ok:
        judges.append("gemini:gemini-4-neon")
    if not judges and cloud_ok:
        judges.append("ollama:glm-5.4:cloud")

    return {
        "plan": plan_spec,
        "draft": prose_spec,
        "sandbox": lead_sandbox,
        "antagonist": antagonist_sandbox,
        "fast": fast_spec,
        "tension": fast_spec,
        "voice": audit_spec,
        "polish": prose_spec,
        "showrunner": prose_spec,
        "punchup": prose_spec,
        "audit": audit_spec,
        "coverage_judges": ",".join(judges),
    }


def build_router_from_spec(
    spec: str,
    *,
    default_provider: str = "gemini",
    use_mock: bool = False,
    max_cost_usd: float | None = None,
    batch_mode: bool = True,
) -> "ModelRouter":
    """Instantiate a ``ModelRouter`` from a ``provider`` or ``provider:model`` specification."""
    provider_name, explicit_model = parse_model_spec(spec, default_provider=default_provider)
    providers: dict[str, type[BaseProvider]] = {
        "gemini": GeminiProvider,
        "openai": OpenAIProvider,
        "anthropic": AnthropicProvider,
        "ollama": OllamaProvider,
    }
    if use_mock or provider_name == "mock":
        provider_obj: BaseProvider = MockProvider()
    else:
        cls = providers.get(provider_name, GeminiProvider)
        provider_obj = cls()

    tier_models = default_tier_models_for_provider(provider_name)
    if explicit_model:
        tier_models[ModelTier.FRONTIER.value] = explicit_model
        tier_models[ModelTier.WORKHORSE.value] = explicit_model
        tier_models[ModelTier.FAST.value] = explicit_model
        if is_ollama_decision_model(explicit_model) or "decision" in explicit_model.lower():
            tier_models[ModelTier.DECISION.value] = explicit_model

    router = ModelRouter(
        provider=provider_obj,
        tier_models=tier_models,
        max_cost_usd=max_cost_usd,
        batch_mode=batch_mode,
    )
    setattr(router, "configured_provider", provider_name)
    setattr(router, "configured_model", explicit_model or tier_models[ModelTier.WORKHORSE.value])
    return router


def detect_available_judge_specs(
    drafting_provider: str,
    drafting_model: str | None = None,
    *,
    use_mock: bool = False,
    probe_ollama: bool = True,
    ollama_models: list[str] | None = None,
) -> list[tuple[str, str, bool]]:
    """Return candidate ``(spec, family, is_fallback)`` tuples for cross-family coverage judging."""
    d_prov = drafting_provider.strip().lower() or "gemini"
    d_model = drafting_model
    if d_prov == "ollama" and not d_model:
        d_model = default_tier_models_for_provider("ollama")[ModelTier.WORKHORSE.value]
    drafting_family = infer_model_family(d_prov, d_model)

    if use_mock:
        if drafting_family != "openai":
            return [("openai", "openai", False)]
        return [("anthropic", "anthropic", False)]

    env_checks = (
        ("openai", "OPENAI_API_KEY"),
        ("anthropic", "ANTHROPIC_API_KEY"),
        ("gemini", "GEMINI_API_KEY"),
    )
    for cand_prov, env_key in env_checks:
        if os.environ.get(env_key, "").strip():
            cand_fam = infer_model_family(cand_prov)
            if cand_fam != drafting_family:
                return [(cand_prov, cand_fam, False)]

    local_models = list(ollama_models) if ollama_models is not None else (list_ollama_chat_models() if probe_ollama else [])
    if local_models:
        pref = os.environ.get("OLLAMA_LLM_MODEL", "").strip()
        ordered = ([pref] if pref and pref in local_models else []) + [m for m in local_models if m != pref]
        for m in ordered:
            cand_fam = infer_model_family("ollama", m)
            if cand_fam != drafting_family:
                return [(f"ollama:{m}", cand_fam, False)]

    alt_model = alternate_same_family_model(d_prov, d_model)
    return [(f"{d_prov}:{alt_model}", drafting_family, True)]


def estimate_feature_run(
    num_scenes: int = 55,
    batch_mode: bool = True,
    format_type: str = "feature",
) -> dict[str, Any]:
    """Bottom-up token & cost model calibrated to a 110-page / 55-scene feature run (or 30-chapter limited series)."""
    scale = max(1, num_scenes) / 55.0
    stages = [
        {"stage": "1. Architecture & Story Bible (T1)", "tier": "T1", "uncached_usd": 7.50 * scale, "cached_usd": 5.54 * scale, "batchable": False},
        {"stage": "2a. Key Scene Drafting (T1)", "tier": "T1", "uncached_usd": 12.60 * scale, "cached_usd": 7.20 * scale, "batchable": False},
        {"stage": "2b. Standard Drafting & Improv (T2)", "tier": "T2", "uncached_usd": 10.08 * scale, "cached_usd": 4.59 * scale, "batchable": False},
        {"stage": "3. State & Continuity Audit (T3)", "tier": "T3", "uncached_usd": 0.57 * scale, "cached_usd": 0.25 * scale, "batchable": False},
        {"stage": "4a. Scene Critic Panel (T2)", "tier": "T2", "uncached_usd": 14.44 * scale, "cached_usd": 4.94 * scale, "batchable": True},
        {"stage": "4b. Whole-Script Coverage & Tension (T2/T3)", "tier": "T2/T3", "uncached_usd": 5.70 * scale, "cached_usd": 2.27 * scale, "batchable": True},
        {"stage": "5a. Structural Backtracking (T1)", "tier": "T1", "uncached_usd": 13.32 * scale, "cached_usd": 7.37 * scale, "batchable": False},
        {"stage": "5b. Voice, Punch-Up & Shoot-Silence Polish (T2)", "tier": "T2", "uncached_usd": 4.67 * scale, "cached_usd": 2.02 * scale, "batchable": False},
    ]
    tiered_uncached = round(sum(s["uncached_usd"] for s in stages), 2)
    tiered_cached_sync = round(sum(s["cached_usd"] for s in stages), 2)
    tiered_cached_batch = round(
        sum(s["cached_usd"] * (0.5 if s["batchable"] else 1.0) for s in stages),
        2,
    )
    uncached_all_frontier = round(207.20 * scale, 2)
    effective = tiered_cached_batch if batch_mode else tiered_cached_sync

    return {
        "format_type": format_type,
        "num_scenes": num_scenes,
        "batch_mode": batch_mode,
        "modeled_calls": round(710 * scale),
        "modeled_input_tokens": round(20_670_000 * scale),
        "modeled_output_tokens": round(1_050_000 * scale),
        "uncached_all_frontier_usd": uncached_all_frontier,
        "tiered_uncached_usd": tiered_uncached,
        "tiered_cached_sync_usd": tiered_cached_sync,
        "tiered_cached_batch_usd": tiered_cached_batch,
        "selected_estimate_usd": effective,
        "reduction_vs_all_frontier": round(uncached_all_frontier / max(0.01, effective), 2),
        "stages": [
            {
                **s,
                "uncached_usd": round(s["uncached_usd"], 2),
                "cached_usd": round(s["cached_usd"], 2),
                "batch_usd": round(s["cached_usd"] * (0.5 if s["batchable"] else 1.0), 2),
            }
            for s in stages
        ],
    }
