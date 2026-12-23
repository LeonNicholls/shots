import asyncio
import json
import os
import random
from datetime import datetime, timezone
from pathlib import Path
from google.antigravity import Agent, LocalAgentConfig, policy
from google.antigravity.types import (
    BudgetConfig,
    CapabilitiesConfig,
    CompactionConfig,
    ServiceTier,
    StopReason,
)
from ollama_adapter import (
    OllamaOverlordAgent,
    OllamaOverlordAgentConfig,
    is_ollama_cloud_model,
    lookup_ollama_cloud_rate,
)
from system_prompt import COMPACT_SYSTEM_PROMPT, SYSTEM_PROMPT
from tools import reset_session_turn_state

OVERLORD_AUTO_BUDGET = BudgetConfig(max_model_calls=150, max_total_tokens=12_000_000)
OVERLORD_OLLAMA_CLOUD_AUTO_BUDGET = BudgetConfig(
    max_model_calls=450, max_total_tokens=18_000_000
)
OVERLORD_LOCAL_OLLAMA_AUTO_BUDGET = BudgetConfig(
    max_model_calls=500, max_total_tokens=24_000_000
)


def resolve_overlord_auto_budget(provider: str, model_name: str | None = None) -> BudgetConfig:
    """Returns the auto-complete BudgetConfig calibrated for the active provider/model."""
    prov = (provider or "").strip().lower()
    is_cloud = prov == "ollama-cloud" or is_ollama_cloud_model(model_name or "")
    is_local_ollama = prov == "ollama" and not is_cloud
    if is_local_ollama:
        base = OVERLORD_LOCAL_OLLAMA_AUTO_BUDGET
    elif is_cloud:
        base = OVERLORD_OLLAMA_CLOUD_AUTO_BUDGET
    else:
        base = OVERLORD_AUTO_BUDGET
    max_calls = int(base.max_model_calls or 150)
    max_tokens = int(base.max_total_tokens or 12_000_000)
    raw_calls = (os.environ.get("OVERLORD_AUTO_MAX_CALLS") or "").strip()
    raw_tokens = (os.environ.get("OVERLORD_AUTO_MAX_TOKENS") or "").strip()
    if raw_calls:
        try:
            parsed = int(raw_calls)
            if parsed > 0:
                max_calls = parsed
        except ValueError:
            pass
    if raw_tokens:
        try:
            parsed = int(raw_tokens)
            if parsed > 0:
                max_tokens = parsed
        except ValueError:
            pass
    return BudgetConfig(max_model_calls=max_calls, max_total_tokens=max_tokens)
OVERLORD_COMPACTION_CONFIG = CompactionConfig(
    token_threshold=int(os.environ.get("OVERLORD_COMPACTION_THRESHOLD", "80000"))
)

_REPO_ROOT = Path(__file__).resolve().parents[3]

# USD per 1M tokens (Nov 2026 rates; Flex is 50% off; cached input is 5% on Gemini 4, 10% on Gemini 3.x)
_MODEL_RATES_PER_1M = {
    "gemini-4-carbon": (2.00, 10.00),
    "gemini-4-argon": (2.00, 10.00),
    "gemini-4-neon": (3.00, 15.00),
    "gemini-helium": (1.50, 7.50),
    "gemini-helium": (0.75, 3.75),
    "gemini-helium": (0.30, 2.50),
    "gemini-decision-2": (0.10, 0.0),
}


def resolve_service_tier(explicit: ServiceTier | str | None = None) -> ServiceTier | None:
    """Resolves ServiceTier from explicit override or OVERLORD_SERVICE_TIER / GEMINI_SERVICE_TIER."""
    if isinstance(explicit, ServiceTier):
        return explicit
    raw = (
        (explicit if isinstance(explicit, str) else None)
        or os.environ.get("OVERLORD_SERVICE_TIER")
        or os.environ.get("GEMINI_SERVICE_TIER")
        or ""
    ).strip().lower()
    if raw == "flex":
        return ServiceTier.FLEX
    if raw == "priority":
        return ServiceTier.PRIORITY
    return None


def gemini_cache_off_http_options(model_name: str, *, timeout_ms: int | None = None):
    """Returns types.HttpOptions disabling Gemini 4 cache writes for single-turn calls."""
    from google.genai import types

    env_mode = (os.environ.get("GEMINI_CACHE_CONTROL") or "").strip().lower()
    is_gemini4 = str(model_name or "").strip().lower().startswith("gemini-4")
    disable = is_gemini4 and env_mode != "auto"
    kwargs: dict = {}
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
    cached = min(max(0, input_tokens), max(0, cached_tokens))
    uncached = max(0, input_tokens - cached)
    out_cnt = max(0, output_tokens)
    prov = (provider or "").strip().lower()
    if is_ollama_cloud_model(model) or prov == "ollama-cloud":
        rate_in, rate_cached, rate_out = lookup_ollama_cloud_rate(model)
        return ((uncached * rate_in) + (cached * rate_cached) + (out_cnt * rate_out)) / 1_000_000.0
    if prov == "ollama" or (":" in str(model or "") and not str(model or "").lower().startswith("gemini")):
        return 0.0

    rate_in, rate_out = _MODEL_RATES_PER_1M.get(model, (1.50, 7.50))
    cache_mult = 0.05 if model.startswith("gemini-4") else 0.10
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
        if in_tok == 0 and out_tok == 0 and tot_tok > 0:
            # Antigravity total_usage may only expose total_token_count + thoughts_token_count
            in_tok = max(0, tot_tok - th_tok)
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


def get_halt_stop_reason(response) -> StopReason | None:
    """Returns the StopReason if a drained response halted on a budget or quota limit."""
    reason = getattr(response, "stop_reason", None)
    if isinstance(reason, StopReason) and reason != StopReason.UNSPECIFIED:
        return reason
    return None


def _resolve_role_thinking_level(role: str, explicit_level=None):
    from google.antigravity.types import ThinkingLevel

    if explicit_level is not None:
        return explicit_level
    env_key = "OVERLORD_BUILDER_THINKING_LEVEL" if role == "builder" else "OVERLORD_PLANNER_THINKING_LEVEL"
    raw = os.environ.get(env_key, "").strip().lower()
    mapping = {
        "low": ThinkingLevel.LOW,
        "medium": ThinkingLevel.MEDIUM,
        "high": ThinkingLevel.HIGH,
        "extra_high": ThinkingLevel.HIGH,
    }
    if raw in mapping:
        return mapping[raw]
    return ThinkingLevel.MEDIUM if role == "builder" else ThinkingLevel.HIGH


def create_agent_config(
    tools: list,
    api_key: str = None,
    system_instructions: str = None,
    budget_config: BudgetConfig | None = None,
    compaction_config: CompactionConfig | None = OVERLORD_COMPACTION_CONFIG,
    *,
    role: str = "planner",
    provider: str = "gemini",
    model_name: str | None = None,
    thinking_level=None,
    service_tier: ServiceTier | str | None = None,
) -> LocalAgentConfig | OllamaOverlordAgentConfig:
    """Creates a LocalAgentConfig (Gemini) or OllamaOverlordAgentConfig (local/cloud Ollama)."""
    eff_provider = (provider or "gemini").strip().lower()
    if eff_provider in ("ollama", "ollama-cloud") or (
        model_name and str(model_name).strip().lower().startswith("ollama:")
    ):
        clean_model = str(model_name or "").strip()
        if not clean_model:
            from ollama_adapter import resolve_overlord_model_target

            clean_model = resolve_overlord_model_target(
                role, provider="ollama-cloud" if eff_provider == "ollama-cloud" else "ollama"
            )["model"]
        default_sys = (
            SYSTEM_PROMPT
            if is_ollama_cloud_model(clean_model)
            else COMPACT_SYSTEM_PROMPT
        )
        return OllamaOverlordAgentConfig(
            model_name=clean_model,
            tools=tools,
            system_instructions=system_instructions if system_instructions is not None else default_sys,
            budget_config=budget_config,
            role=role,
        )

    from google.antigravity.types import ModelTarget, ModelType, GeminiAPIEndpoint, GeminiModelOptions

    capabilities = CapabilitiesConfig()

    if model_name:
        resolved_model = model_name
    elif role == "builder":
        resolved_model = os.environ.get(
            "OVERLORD_BUILDER_MODEL",
            os.environ.get("GEMINI_MODEL", "gemini-helium"),
        )
    else:
        resolved_model = os.environ.get(
            "GEMINI_THINKING_MODEL",
            os.environ.get("GEMINI_MODEL", "gemini-4-neon"),
        )

    resolved_level = _resolve_role_thinking_level(role, thinking_level)
    resolved_tier = resolve_service_tier(service_tier)

    opts_kwargs = {
        "thinking_level": resolved_level,
        "max_output_tokens": 65536,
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

    config = LocalAgentConfig(
        model=model_target,
        system_instructions=system_instructions if system_instructions is not None else SYSTEM_PROMPT,
        tools=tools,
        policies=[policy.allow_all()],
        capabilities=capabilities,
        budget_config=budget_config,
        compaction_config=compaction_config,
        api_key=api_key,
    )
    return config


def create_agent(config: LocalAgentConfig | OllamaOverlordAgentConfig) -> Agent | OllamaOverlordAgent:
    """Creates an Agent instance with the given configuration."""
    if isinstance(config, OllamaOverlordAgentConfig):
        return OllamaOverlordAgent(config)
    return Agent(config=config)


MAX_SESSION_SIM_ENTRIES = 20


class RobustAgent:
    """Wraps google.antigravity.Agent with automatic retry, cache-preserving reconnection,
    planner-to-builder config handoff, and scene context restoration on transient API failures."""

    def __init__(self, config: LocalAgentConfig, session_dir: str):
        self.config = config
        self.session_dir = session_dir
        self.agent: Agent | None = None
        self.last_stop_reason: StopReason = StopReason.UNSPECIFIED
        self.budget_halted: bool = False
        self._seed_script_once: bool = False
        self._logged_input_tokens: int = 0
        self._logged_output_tokens: int = 0
        self._logged_cached_tokens: int = 0
        self._logged_total_tokens: int = 0
        self._logged_thoughts_tokens: int = 0
        self.session_sim_log: list[dict] = self._load_session_sim_log()

    def _sim_log_path(self) -> str:
        return os.path.join(self.session_dir, "session_sim_log.json")

    def _load_session_sim_log(self) -> list[dict]:
        path = self._sim_log_path()
        if not os.path.exists(path):
            return []
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_session_sim_log(self) -> None:
        try:
            os.makedirs(self.session_dir, exist_ok=True)
            with open(self._sim_log_path(), "w", encoding="utf-8") as f:
                json.dump(self.session_sim_log, f, indent=2)
                f.write("\n")
        except Exception:
            pass

    def record_sim_event(
        self,
        phase: str,
        event_type: str,
        summary: str,
        *,
        warnings_before: list[str] | None = None,
        warnings_after: list[str] | None = None,
        failed_checks: list[str] | None = None,
        passed: bool = True,
    ) -> dict:
        """Record an intra-session verification/repair event for planner->builder & reconnect handoffs."""
        before = list(warnings_before or [])
        after = list(warnings_after or [])
        after_set = set(after)
        resolved = [w for w in before if w not in after_set]
        model_id = getattr(getattr(self.config, "model", None), "name", "unknown")
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "phase": str(phase or "unknown"),
            "event_type": str(event_type),
            "model": str(model_id),
            "summary": str(summary or "").strip(),
            "warnings_before": before,
            "warnings_after": after,
            "resolved_warnings": resolved,
            "remaining_warnings": after,
            "failed_checks": list(failed_checks or []),
            "passed": bool(passed),
        }
        self.session_sim_log.append(entry)
        if len(self.session_sim_log) > MAX_SESSION_SIM_ENTRIES:
            self.session_sim_log = self.session_sim_log[-MAX_SESSION_SIM_ENTRIES:]
        self._save_session_sim_log()
        return entry

    def format_session_sim_handoff(self) -> str:
        """Format recorded intra-session verification memory for handoff/reconnect prompts."""
        if not self.session_sim_log:
            return ""
        lines = ["=== PRIOR PHASE EDIT & VERIFICATION MEMORY (PRESERVE RESOLVED FIXES) ==="]
        for ev in self.session_sim_log:
            status_tag = "PASS" if ev.get("passed") else "FAIL"
            resolved = ", ".join(ev.get("resolved_warnings") or []) or "none"
            remaining = ", ".join(ev.get("remaining_warnings") or []) or "none"
            failed_chk = ", ".join(ev.get("failed_checks") or []) or "none"
            lines.append(
                f"- [Phase {ev.get('phase')} | {status_tag} | {ev.get('model')}]: "
                f"{ev.get('summary')} | resolved: [{resolved}] | remaining: [{remaining}] | failed_checks: [{failed_chk}]"
            )
        lines.append(
            "Rule: Do NOT undo resolved fixes or repeat approaches that failed in earlier phases."
        )
        return "\n".join(lines)

    async def start(self) -> "RobustAgent":
        if self.agent is not None:
            await self.stop()
        self._logged_input_tokens = 0
        self._logged_output_tokens = 0
        self._logged_cached_tokens = 0
        self._logged_total_tokens = 0
        self._logged_thoughts_tokens = 0
        self.agent = create_agent(self.config)
        await self.agent.__aenter__()
        return self

    async def stop(self):
        if self.agent is not None:
            try:
                await self.agent.__aexit__(None, None, None)
            except Exception:
                pass
            self.agent = None

    async def switch_config(
        self,
        new_config: LocalAgentConfig | OllamaOverlordAgentConfig,
        label: str = "builder",
    ) -> None:
        """Hands off to a fresh Agent when model/thinking settings differ; keeps session intact when identical."""
        prev_model = getattr(getattr(self.config, "model", None), "name", "unknown")
        next_model = getattr(getattr(new_config, "model", None), "name", "unknown")
        if (
            isinstance(self.config, OllamaOverlordAgentConfig)
            and isinstance(new_config, OllamaOverlordAgentConfig)
            and self.config.model_name == new_config.model_name
            and self.config.provider == new_config.provider
            and self.config.is_cloud == new_config.is_cloud
        ):
            self.config.role = new_config.role
            print(f"[AI Agent] Keeping active session for {label} phase (same model: {next_model}).")
            return
        if (
            not isinstance(self.config, OllamaOverlordAgentConfig)
            and not isinstance(new_config, OllamaOverlordAgentConfig)
            and prev_model == next_model
            and getattr(self.config, "thinking_config", None) == getattr(new_config, "thinking_config", None)
            and getattr(self.config, "system_instructions", None) == getattr(new_config, "system_instructions", None)
        ):
            print(f"[AI Agent] Keeping active session for {label} phase (same model: {next_model}).")
            return
        print(f"[AI Agent] Switching to {label} model ({prev_model} -> {next_model})...")
        await self.stop()
        self.config = new_config
        self._seed_script_once = True
        await self.start()

    def _clone_config_without_flex(self) -> LocalAgentConfig | None:
        if isinstance(self.config, OllamaOverlordAgentConfig):
            return None
        try:
            opts = self.config.model.endpoint.options
            if getattr(opts, "service_tier", None) != ServiceTier.FLEX:
                return None
            new_opts = opts.model_copy(update={"service_tier": None})
            new_endpoint = self.config.model.endpoint.model_copy(update={"options": new_opts})
            new_target = self.config.model.model_copy(update={"endpoint": new_endpoint})
            return self.config.model_copy(update={"model": new_target})
        except Exception:
            return None

    async def __aenter__(self) -> "RobustAgent":
        return await self.start()

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.stop()

    def _prepare_contents(self, contents, is_retry: bool):
        if not is_retry and not self._seed_script_once:
            return contents

        script_path = os.path.join(self.session_dir, "scene_builder.py")
        code = ""
        if os.path.exists(script_path):
            try:
                with open(script_path, "r", encoding="utf-8") as f:
                    code = f.read()
            except Exception:
                pass

        handoff_log = self.format_session_sim_handoff()
        if not code.strip() and not handoff_log:
            return contents

        header = (
            "=== CURRENT SCENE SCRIPT HANDOFF ==="
            if self._seed_script_once and not is_retry
            else "=== RECONNECTION NOTICE ==="
        )
        intro = (
            "Continuing in a fresh builder context. Here is the latest current state of scene_builder.py on disk:"
            if self._seed_script_once and not is_retry
            else "The network connection was briefly interrupted and has now reconnected. Here is the latest current state of scene_builder.py on disk:"
        )
        handoff_block = f"\n\n{handoff_log}\n" if handoff_log else "\n\n"
        code_block = f"```python\n{code}\n```\n\n" if code.strip() else ""
        resume_note = (
            f"\n\n{header}\n"
            f"{intro}"
            f"{handoff_block}"
            f"{code_block}"
            "Please continue executing your instructions using patch_blender_script, "
            "run_blender, and render_viewport.\n"
        )

        if isinstance(contents, list):
            new_contents = list(contents)
            for i, item in enumerate(new_contents):
                if isinstance(item, str):
                    new_contents[i] = item + resume_note
                    return new_contents
            new_contents.append(resume_note)
            return new_contents
        elif isinstance(contents, str):
            return contents + resume_note
        return contents

    async def chat_and_stream(self, contents, print_output: bool = True, max_retries: int = 5) -> str:
        last_exception = None
        for attempt in range(max_retries):
            accumulated_text = ""
            try:
                if self.agent is None:
                    await self.start()

                reset_session_turn_state(self.session_dir)
                curr_contents = self._prepare_contents(contents, is_retry=(attempt > 0))
                self._seed_script_once = False
                response = await self.agent.chat(curr_contents)
                async for chunk in response:
                    if print_output:
                        print(chunk, end="", flush=True)
                    accumulated_text += chunk
                if print_output:
                    print()

                halt_reason = get_halt_stop_reason(response)
                self.last_stop_reason = halt_reason or StopReason.UNSPECIFIED
                try:
                    usage = self.agent.conversation.total_usage
                except (RuntimeError, AttributeError):
                    usage = None
                total_tokens = getattr(usage, "total_token_count", None) if usage is not None else None
                if isinstance(total_tokens, int) and not isinstance(total_tokens, bool):
                    budget_cfg = getattr(self.config, "budget_config", None)
                    max_tokens = getattr(budget_cfg, "max_total_tokens", None) if budget_cfg else None
                    thoughts_tokens = getattr(usage, "thoughts_token_count", None)
                    limit_str = f" / {max_tokens:,}" if isinstance(max_tokens, int) and not isinstance(max_tokens, bool) else ""
                    thought_str = (
                        f" (thoughts: {thoughts_tokens:,})"
                        if isinstance(thoughts_tokens, int) and not isinstance(thoughts_tokens, bool) and thoughts_tokens > 0
                        else ""
                    )
                    print(f"[AI Agent] Session usage: {total_tokens:,}{limit_str} tokens{thought_str}")

                    def _u_int(attr: str) -> int:
                        val = getattr(usage, attr, None)
                        return val if isinstance(val, int) and not isinstance(val, bool) else 0

                    in_int = _u_int("prompt_token_count")
                    out_int = _u_int("candidates_token_count")
                    cached_int = _u_int("cached_content_token_count")
                    th_int = _u_int("thoughts_token_count")

                    delta_in = max(0, in_int - self._logged_input_tokens)
                    delta_out = max(0, out_int - self._logged_output_tokens)
                    delta_cached = max(0, cached_int - self._logged_cached_tokens)
                    delta_thoughts = max(0, th_int - self._logged_thoughts_tokens)
                    delta_total = max(0, total_tokens - self._logged_total_tokens)

                    self._logged_input_tokens = in_int
                    self._logged_output_tokens = out_int
                    self._logged_cached_tokens = cached_int
                    self._logged_thoughts_tokens = th_int
                    self._logged_total_tokens = total_tokens

                    if delta_total > 0 or delta_in > 0 or delta_out > 0:
                        model_id = getattr(getattr(self.config, "model", None), "name", "unknown")
                        usage_tier = getattr(usage, "service_tier", None)
                        tier_obj = usage_tier or getattr(getattr(getattr(getattr(self.config, "model", None), "endpoint", None), "options", None), "service_tier", None)
                        tier_val = tier_obj.value if hasattr(tier_obj, "value") else (str(tier_obj) if tier_obj else "standard")
                        if tier_val == "unspecified":
                            tier_val = "standard"
                        log_usage_event(
                            "overlord",
                            "agent_turn",
                            model_id,
                            input_tokens=delta_in,
                            output_tokens=delta_out,
                            thoughts_tokens=delta_thoughts,
                            total_tokens=delta_total,
                            cached_tokens=delta_cached,
                            service_tier=tier_val,
                            session_id=os.path.basename(self.session_dir),
                            provider="ollama" if isinstance(self.config, OllamaOverlordAgentConfig) else "gemini",
                        )
                if halt_reason is not None:
                    self.budget_halted = True
                    print(f"\n[AI Agent] Turn halted by SDK ({halt_reason.value}).")
                    return accumulated_text
                return accumulated_text
            except Exception as e:
                last_exception = e
                err_msg = str(e)
                low_msg = err_msg.lower()
                is_transport_error = any(k in low_msg for k in [
                    "connection closed", "connection reset", "broken pipe", "network issue",
                    "received 1000", "sent 1000", "cancelled", "transport",
                    "connection error", "system error", "handshake", "remoteprotocolerror",
                    "eof", "reset by peer",
                ]) or isinstance(e, (ConnectionError, OSError))
                is_transient = is_transport_error or any(k in low_msg for k in [
                    "503", "unavailable", "high demand", "resource_exhausted", "429", "timeout"
                ]) or isinstance(e, asyncio.TimeoutError)

                if attempt < max_retries - 1 and is_transient:
                    delay = min(60.0, (2 ** attempt) * 4.0 + random.uniform(1.0, 3.0))
                    # Fallback from Flex to Standard on penultimate retry if Flex is saturated
                    if (
                        attempt >= max(1, max_retries - 2)
                        and os.environ.get("OVERLORD_FLEX_FALLBACK_STANDARD", "1") != "0"
                    ):
                        std_cfg = self._clone_config_without_flex()
                        if std_cfg is not None:
                            print(
                                f"\n[AI Agent] Flex tier busy ({e}). Falling back to standard tier in {delay:.1f}s (attempt {attempt + 1}/{max_retries})..."
                            )
                            self.config = std_cfg
                            await self.stop()
                            await asyncio.sleep(delay)
                            await self.start()
                            continue

                    if not is_transport_error and attempt < 2 and self.agent is not None:
                        print(
                            f"\n[AI Agent] Transient capacity error ({e}). Retrying in-place in {delay:.1f}s to preserve implicit cache (attempt {attempt + 1}/{max_retries})..."
                        )
                        await asyncio.sleep(delay)
                    else:
                        print(f"\n[AI Agent] Transient error ({e}). Reconnecting and retrying in {delay:.1f}s (attempt {attempt + 1}/{max_retries})...")
                        await self.stop()
                        await asyncio.sleep(delay)
                        await self.start()
                else:
                    print(f"\n[AI Agent] Fatal error or exhausted retries: {e}")
                    raise
        raise last_exception or RuntimeError("chat_and_stream failed after retries")

    async def chat(self, prompt):
        text = await self.chat_and_stream(prompt, print_output=False)
        class _SimpleResponse:
            def __init__(self, t):
                self._t = t
            async def text(self):
                return self._t
            def __aiter__(self):
                async def gen():
                    yield self._t
                return gen()
        return _SimpleResponse(text)

