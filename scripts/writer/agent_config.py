"""Agent configuration factory for the micro-video script writer using Google Antigravity SDK."""

import asyncio
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from google.antigravity import Agent, LocalAgentConfig, policy
from google.antigravity.types import (
    AgentBehavior,
    BudgetConfig,
    CapabilitiesConfig,
    CustomSystemInstructions,
    GeminiAPIEndpoint,
    GeminiModelOptions,
    ModelTarget,
    ModelType,
    ServiceTier,
    StopReason,
    ThinkingLevel,
)

try:
    from ollama_client import (
        compact_ollama_messages,
        default_message_char_budget,
        is_ollama_cloud_model,
        lookup_ollama_cloud_rate,
        ollama_chat,
        ollama_chat_structured,
        ollama_chat_with_tools,
        resolve_writer_model_target,
    )
except ImportError:
    from scripts.writer.ollama_client import (
        compact_ollama_messages,
        default_message_char_budget,
        is_ollama_cloud_model,
        lookup_ollama_cloud_rate,
        ollama_chat,
        ollama_chat_structured,
        ollama_chat_with_tools,
        resolve_writer_model_target,
    )

# Role-calibrated session budgets (BudgetScope.LIFETIME)
SINGLE_TURN_BUDGET = BudgetConfig(max_model_calls=4, max_total_tokens=150_000)
ARCHITECT_BUDGET = BudgetConfig(max_model_calls=10, max_total_tokens=350_000)
WRITER_AUTO_BUDGET = BudgetConfig(max_model_calls=25, max_total_tokens=400_000)
WRITER_LOCAL_OLLAMA_AUTO_BUDGET = BudgetConfig(max_model_calls=35, max_total_tokens=800_000)


def resolve_writer_auto_budget(provider: str, model_name: str | None = None) -> BudgetConfig:
    """Returns the session auto-budget calibrated for the writer provider/model."""
    is_local_ollama = (provider or "").strip().lower() == "ollama" and not is_ollama_cloud_model(
        model_name or ""
    )
    env_override = (os.environ.get("WRITER_AUTO_MAX_TOKENS") or "").strip()
    if env_override:
        try:
            parsed_val = int(env_override)
            if parsed_val > 0:
                return BudgetConfig(
                    max_model_calls=35 if is_local_ollama else 25,
                    max_total_tokens=parsed_val,
                )
        except ValueError:
            pass
    return WRITER_LOCAL_OLLAMA_AUTO_BUDGET if is_local_ollama else WRITER_AUTO_BUDGET

_REPO_ROOT = Path(__file__).resolve().parents[2]
_MODEL_RATES_PER_1M = {
    "gemini-4-carbon": (2.00, 10.00),
    "gemini-4-argon": (2.00, 10.00),
    "gemini-4-neon": (3.00, 15.00),
    "gemini-helium": (1.50, 7.50),
    "gemini-helium": (1.50, 7.50),
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-helium": (0.30, 2.50),
    "gemini-decision-2": (0.10, 0.0),
}


def resolve_service_tier(explicit: ServiceTier | str | None = None) -> ServiceTier | None:
    """Resolves ServiceTier from explicit override or WRITER_SERVICE_TIER / GEMINI_SERVICE_TIER."""
    if isinstance(explicit, ServiceTier):
        return explicit
    raw = (
        (explicit if isinstance(explicit, str) else None)
        or os.environ.get("WRITER_SERVICE_TIER")
        or os.environ.get("GEMINI_SERVICE_TIER")
        or ""
    ).strip().lower()
    if raw == "flex":
        return ServiceTier.FLEX
    if raw == "priority":
        return ServiceTier.PRIORITY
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


def log_writer_usage_event(
    purpose: str,
    model: str,
    *,
    input_tokens: int = 0,
    output_tokens: int = 0,
    thoughts_tokens: int = 0,
    total_tokens: int = 0,
    cached_tokens: int = 0,
    service_tier: str | None = None,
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
        if in_tok == 0 and out_tok == 0 and tot_tok > 0:
            in_tok = max(0, tot_tok - th_tok)
        billed_out = out_tok + th_tok if (out_tok or th_tok) else max(0, tot_tok - in_tok)
        cached = min(max(0, in_tok), max(0, int(cached_tokens or 0)))
        uncached = max(0, in_tok - cached)

        prov = (provider or "").strip().lower()
        if not prov:
            if is_ollama_cloud_model(model):
                prov = "ollama-cloud"
            elif str(model or "").lower().startswith("gemini"):
                prov = "gemini"
            else:
                prov = "ollama"

        if prov == "ollama-cloud" or is_ollama_cloud_model(model):
            prov = "ollama-cloud"
            rate_in, rate_cached, rate_out = lookup_ollama_cloud_rate(model)
            est_cost = (
                (uncached * rate_in)
                + (cached * rate_cached)
                + (billed_out * rate_out)
            ) / 1_000_000.0
        elif prov in {"ollama", "ollama-llm"}:
            prov = "ollama"
            est_cost = 0.0
        else:
            prov = "gemini"
            rate_in, rate_out = _MODEL_RATES_PER_1M.get(model, (1.50, 7.50))
            cache_mult = 0.05 if str(model or "").strip().lower().startswith(("gemini-4", "gemini-helium")) else 0.10
            est_cost = ((uncached * rate_in) + (cached * rate_in * cache_mult) + (billed_out * rate_out)) / 1_000_000.0
            if (service_tier or "").lower() == "flex" and model != "gemini-decision-2":
                est_cost *= 0.5

        event = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "pipeline": "writer",
            "provider": prov,
            "purpose": purpose,
            "model": model,
            "service_tier": service_tier or "standard",
            "tokens": {
                "input": in_tok,
                "output": out_tok,
                "thoughts": th_tok,
                "cached": cached,
                "total": tot_tok,
            },
            "estimated_cost": round(est_cost, 6),
        }
        with open(ledger_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
    except Exception:
        pass


def resolve_thinking_level(
    explicit_level: ThinkingLevel | None = None,
    has_response_schema: bool = False,
    model_name: str | None = None,
) -> ThinkingLevel:
    """Resolves thinking level, honoring caller-pinned explicit_level first, then env override.
    
    Defaults to ThinkingLevel.LOW for structured schema responses to reserve
    sufficient output token headroom, and ThinkingLevel.MEDIUM for freeform tasks
    (or MINIMAL for Flash-Lite models).
    Note: Gemini 4 models support low, medium, high (minimal is clamped to low), while Gemini Helium supports minimal.
    """
    is_gemini4 = not model_name or model_name.lower().startswith("gemini-4")
    if explicit_level is not None:
        if explicit_level == ThinkingLevel.MINIMAL and is_gemini4:
            return ThinkingLevel.LOW
        return explicit_level
    env_level = os.environ.get("GEMINI_THINKING_LEVEL", "").strip().lower()
    if env_level:
        mapping = {
            "minimal": ThinkingLevel.LOW if is_gemini4 else ThinkingLevel.MINIMAL,
            "low": ThinkingLevel.LOW,
            "medium": ThinkingLevel.MEDIUM,
            "high": ThinkingLevel.HIGH,
            "extra_high": ThinkingLevel.HIGH,
        }
        if env_level in mapping:
            return mapping[env_level]
    if model_name and "flash-lite" in model_name.lower():
        return ThinkingLevel.MINIMAL
    return ThinkingLevel.LOW if has_response_schema else ThinkingLevel.MEDIUM


DEFAULT_MAX_OUTPUT_TOKENS = 65536


@dataclass
class _OllamaUsage:
    prompt_token_count: int = 0
    candidates_token_count: int = 0
    thoughts_token_count: int = 0
    cached_content_token_count: int = 0
    total_token_count: int = 0
    service_tier: str = "standard"


@dataclass
class _OllamaConversation:
    total_usage: _OllamaUsage = field(default_factory=_OllamaUsage)


@dataclass
class OllamaAgentConfig:
    """Configuration adapter for local 4090 / Ollama Cloud writer & critic agents."""

    model: str
    system_instructions: str = "You are a helpful creative assistant."
    tools: list = field(default_factory=list)
    response_schema: Any = None
    thinking_level: ThinkingLevel | None = None
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    budget_config: BudgetConfig | None = None
    is_cloud: bool = False
    provider: str = "ollama"


class _OllamaChatResponse:
    """Async iterable / structured response matching Google Antigravity SDK's ChatResponse."""

    def __init__(
        self,
        *,
        text: str = "",
        structured: Any = None,
        stop_reason: StopReason = StopReason.UNSPECIFIED,
    ) -> None:
        self._text = text
        self._structured = structured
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

    async def structured_output(self) -> Any:
        return self._structured


class OllamaAgent:
    """Async context-manager agent driving Ollama / Ollama Cloud via ollama_client."""

    def __init__(self, config: OllamaAgentConfig) -> None:
        self.config = config
        self._shots_config = config
        self.conversation = _OllamaConversation()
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

    async def __aenter__(self) -> "OllamaAgent":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    def _accumulate_usage(self, usage_dict: dict[str, Any] | None) -> None:
        if not usage_dict:
            return
        u = self.conversation.total_usage
        u.prompt_token_count += int(usage_dict.get("input_tokens") or 0)
        u.candidates_token_count += int(usage_dict.get("output_tokens") or 0)
        u.thoughts_token_count += int(usage_dict.get("thoughts_tokens") or 0)
        u.cached_content_token_count += int(usage_dict.get("cached_tokens") or 0)
        u.total_token_count = (
            u.prompt_token_count + u.candidates_token_count + u.thoughts_token_count
        )

    def _resolve_think_arg(self, *, has_schema: bool) -> bool | str | None:
        if has_schema:
            return False
        if os.environ.get("OLLAMA_WRITER_THINK", "").strip().lower() in {"1", "true", "yes"}:
            lvl = self.config.thinking_level
            return False if lvl == ThinkingLevel.MINIMAL else True
        return False

    async def chat(self, prompt: str) -> _OllamaChatResponse:
        cfg = self.config
        if cfg.budget_config is not None:
            max_mc = getattr(cfg.budget_config, "max_model_calls", None)
            if isinstance(max_mc, int) and self._model_calls >= max_mc:
                return _OllamaChatResponse(stop_reason=StopReason.MAX_MODEL_CALLS_EXCEEDED)
            max_tt = getattr(cfg.budget_config, "max_total_tokens", None)
            if isinstance(max_tt, int) and self.conversation.total_usage.total_token_count >= max_tt:
                return _OllamaChatResponse(stop_reason=StopReason.MAX_TOTAL_TOKENS_EXCEEDED)

        compact_ollama_messages(self._messages, max_chars=default_message_char_budget(cfg.model))

        if cfg.response_schema is not None:
            sys_text = (
                cfg.system_instructions.text
                if hasattr(cfg.system_instructions, "text")
                else str(cfg.system_instructions or "")
            )
            think_arg = self._resolve_think_arg(has_schema=True)
            parsed, usage = await asyncio.to_thread(
                ollama_chat_structured,
                cfg.model,
                sys_text,
                prompt,
                cfg.response_schema,
                messages=self._messages,
                think=think_arg,
                max_output_tokens=min(cfg.max_output_tokens, 32768),
            )
            self._model_calls += 1
            self._accumulate_usage(usage)
            self._messages.append({"role": "user", "content": prompt})
            if hasattr(parsed, "model_dump_json"):
                assistant_repr = parsed.model_dump_json()[:4000]
            else:
                assistant_repr = json.dumps(parsed)[:4000]
            self._messages.append({"role": "assistant", "content": assistant_repr})
            return _OllamaChatResponse(text="", structured=parsed, stop_reason=StopReason.UNSPECIFIED)

        self._messages.append({"role": "user", "content": prompt})
        if cfg.tools:
            think_arg = self._resolve_think_arg(has_schema=False)
            res = await asyncio.to_thread(
                ollama_chat_with_tools,
                cfg.model,
                self._messages,
                cfg.tools,
                think=think_arg,
                max_output_tokens=min(cfg.max_output_tokens, 32768),
                budget_config=cfg.budget_config,
                cumulative_calls=self._model_calls,
                cumulative_tool_calls=self._tool_calls,
                cumulative_tokens=self.conversation.total_usage.total_token_count,
            )
            self._model_calls = int(res.get("model_calls") or self._model_calls + 1)
            self._tool_calls = int(res.get("tool_calls") or self._tool_calls)
            self._accumulate_usage(res.get("usage"))
            return _OllamaChatResponse(
                text=str(res.get("text") or ""),
                stop_reason=res.get("stop_reason") or StopReason.UNSPECIFIED,
            )

        think_arg = self._resolve_think_arg(has_schema=False)
        res = await asyncio.to_thread(
            ollama_chat,
            cfg.model,
            self._messages,
            think=think_arg,
            max_output_tokens=min(cfg.max_output_tokens, 32768),
        )
        self._model_calls += 1
        self._accumulate_usage(res)
        text = str(res.get("text") or "")
        self._messages.append({"role": "assistant", "content": text})
        return _OllamaChatResponse(text=text, stop_reason=StopReason.UNSPECIFIED)


def create_agent_config(
    tools: list = None,
    api_key: str = None,
    system_instructions: str = None,
    response_schema=None,
    thinking_level: ThinkingLevel = None,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    budget_config: BudgetConfig | None = None,
    *,
    role: str = "thinking",
    model_name: str | None = None,
    service_tier: ServiceTier | str | None = None,
    provider: str | None = None,
) -> LocalAgentConfig | OllamaAgentConfig:
    """Creates a Gemini `LocalAgentConfig` or Ollama `OllamaAgentConfig` for the script writer."""
    target = resolve_writer_model_target(
        role=role,
        provider=provider,
        model_spec=model_name,
    )
    resolved_model = str(target["model"])
    resolved_level = resolve_thinking_level(
        thinking_level,
        has_response_schema=bool(response_schema),
        model_name=resolved_model,
    )
    instruction_text = (
        system_instructions
        if system_instructions is not None
        else "You are a helpful creative assistant."
    )

    if target["provider"] == "ollama":
        return OllamaAgentConfig(
            model=resolved_model,
            system_instructions=instruction_text,
            tools=tools or [],
            response_schema=response_schema,
            thinking_level=resolved_level,
            max_output_tokens=max_output_tokens,
            budget_config=budget_config,
            is_cloud=bool(target["is_cloud"]),
            provider="ollama-cloud" if target["is_cloud"] else "ollama",
        )

    capabilities = CapabilitiesConfig(
        enabled_tools=[],
        enable_subagents=False,
        agent_behavior=AgentBehavior.MINIMAL,
    )
    resolved_tier = resolve_service_tier(service_tier)
    opts_kwargs = {
        "thinking_level": resolved_level,
        "max_output_tokens": max_output_tokens,
    }
    if resolved_tier is not None:
        opts_kwargs["service_tier"] = resolved_tier

    model_target = ModelTarget(
        name=resolved_model,
        types=[ModelType.TEXT],
        endpoint=GeminiAPIEndpoint(
            api_key=api_key,
            options=GeminiModelOptions(**opts_kwargs),
        ),
    )

    custom_instructions = (
        CustomSystemInstructions(text=instruction_text)
        if isinstance(instruction_text, str)
        else instruction_text
    )

    config = LocalAgentConfig(
        model=model_target,
        system_instructions=custom_instructions,
        workspaces=[],
        tools=tools or [],
        policies=[policy.allow_all()],
        capabilities=capabilities,
        response_schema=response_schema,
        budget_config=budget_config,
        api_key=api_key
    )
    return config


def create_agent(config: LocalAgentConfig | OllamaAgentConfig) -> Agent | OllamaAgent:
    """Creates a Gemini Agent or OllamaAgent instance for the given configuration."""
    if isinstance(config, OllamaAgentConfig):
        return OllamaAgent(config=config)
    agent = Agent(config=config)
    try:
        setattr(agent, "_shots_config", config)
    except Exception:
        pass
    return agent


def get_halt_stop_reason(response) -> StopReason | None:
    """Returns the StopReason if a drained ChatResponse stopped on a budget or quota limit."""
    reason = getattr(response, "stop_reason", None)
    if isinstance(reason, StopReason) and reason != StopReason.UNSPECIFIED:
        return reason
    return None


def inspect_turn_outcome(
    label: str,
    agent,
    response,
    budget_config: BudgetConfig | None = None,
) -> StopReason | None:
    """Logs cumulative session token usage and returns any non-normal StopReason halt."""
    try:
        usage = agent.conversation.total_usage
    except (RuntimeError, AttributeError):
        usage = None

    total_tokens = getattr(usage, "total_token_count", None) if usage is not None else None
    if isinstance(total_tokens, int) and not isinstance(total_tokens, bool):
        thoughts_tokens = getattr(usage, "thoughts_token_count", None)
        max_tokens = getattr(budget_config, "max_total_tokens", None) if budget_config else None
        limit_str = f" / {max_tokens:,}" if isinstance(max_tokens, int) and not isinstance(max_tokens, bool) else ""
        thought_str = (
            f" (thoughts: {thoughts_tokens:,})"
            if isinstance(thoughts_tokens, int) and not isinstance(thoughts_tokens, bool) and thoughts_tokens > 0
            else ""
        )
        print(f"  [{label}] Session usage: {total_tokens:,}{limit_str} tokens{thought_str}")
        cfg = getattr(agent, "_shots_config", None) or getattr(agent, "config", None)
        raw_model = getattr(cfg, "model", None)
        model_id = (
            raw_model
            if isinstance(raw_model, str)
            else getattr(raw_model, "name", "unknown")
        )
        cfg_provider = getattr(cfg, "provider", None) or (
            "ollama-cloud"
            if is_ollama_cloud_model(model_id)
            else ("ollama" if isinstance(cfg, OllamaAgentConfig) else "gemini")
        )

        def _u_int(attr: str) -> int:
            val = getattr(usage, attr, None)
            return val if isinstance(val, int) and not isinstance(val, bool) else 0

        usage_tier = getattr(usage, "service_tier", None)
        tier_obj = usage_tier or getattr(getattr(getattr(cfg, "model", None), "endpoint", None), "options", None)
        if tier_obj is not None and not hasattr(tier_obj, "value") and hasattr(tier_obj, "service_tier"):
            tier_obj = tier_obj.service_tier
        tier_val = tier_obj.value if hasattr(tier_obj, "value") else (str(tier_obj) if tier_obj else "standard")
        if tier_val == "unspecified":
            tier_val = "standard"
        log_writer_usage_event(
            label,
            model_id,
            input_tokens=_u_int("prompt_token_count"),
            output_tokens=_u_int("candidates_token_count"),
            thoughts_tokens=_u_int("thoughts_token_count"),
            total_tokens=total_tokens,
            cached_tokens=_u_int("cached_content_token_count"),
            service_tier=tier_val,
            provider=cfg_provider,
        )

    halt_reason = get_halt_stop_reason(response)
    if halt_reason is not None:
        print(f"  [Budget Halt] {label} stopped early ({halt_reason.value}).")
    return halt_reason
