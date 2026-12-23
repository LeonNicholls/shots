"""Agent configuration and skill-loading helpers for scripts/director_agent."""

from __future__ import annotations

import http.server
import json
import os
import re
import socketserver
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from google.antigravity import Agent, LocalAgentConfig, LocalOpenAIAgentConfig, policy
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

DIRECTOR_TRIAGE_BUDGET = BudgetConfig(max_model_calls=20, max_total_tokens=450_000)
DIRECTOR_PRODUCER_BUDGET = BudgetConfig(max_model_calls=40, max_total_tokens=900_000)

DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_CLOUD_HOST = "https://ollama.com"

_REPO_ROOT = Path(__file__).resolve().parents[2]
_MODEL_RATES_PER_1M = {
    "gemini-4-carbon": (2.00, 10.00),
    "gemini-4-argon": (2.00, 10.00),
    "gemini-4-neon": (3.00, 15.00),
    "gemini-helium": (1.50, 7.50),
    "gemini-helium": (1.50, 7.50),
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-helium": (0.30, 2.50),
}

# USD per 1M tokens: (input, cached_input, output)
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
    # Legacy aliases retained for historical runs
    "cogito-2.1:671b": (1.00, 0.25, 3.00),
    "deepseek-v4": (0.30, 0.03, 1.20),
    "glm-4.7": (0.435, 0.0029, 1.75),
    "glm-5": (1.00, 0.20, 3.20),
    "qwen3.5:397b": (0.435, 0.029, 1.75),
    "qwen3-coder-next": (0.50, 0.10, 2.00),
}
_OLLAMA_CLOUD_OFF_PEAK_MODELS = {
    "deepseek-v4.1-flash",
    "deepseek-v4-pro",
}

_OLLAMA_CLOUD_SUFFIX_RE = re.compile(r"(?::cloud|-cloud)$", flags=re.IGNORECASE)
_FRONTMATTER_RE = re.compile(r"^---\s*\n.*?\n---\s*\n", flags=re.DOTALL)

_MODE_TO_SKILLS = {
    "producer": (
        "director-producer",
        "director-stage-and-coverage",
        "director-lookdev-and-repair",
    ),
    "triage": (
        "director-producer",
        "director-stage-and-coverage",
        "director-lookdev-and-repair",
    ),
    "stage": ("director-stage-and-coverage",),
    "lookdev": ("director-lookdev-and-repair",),
}


def strip_yaml_frontmatter(markdown_text: str) -> str:
    """Removes leading YAML frontmatter block from a SKILL.md document."""
    return _FRONTMATTER_RE.sub("", markdown_text, count=1).strip()


def is_ollama_cloud_model(model: str | None) -> bool:
    """Returns True when model selects Ollama Cloud (:cloud or -cloud suffix)."""
    clean = str(model or "").strip().lower()
    return clean.endswith(":cloud") or clean.endswith("-cloud")


def strip_ollama_cloud_suffix(model: str) -> str:
    """Strips trailing :cloud or -cloud tag for direct https://ollama.com calls."""
    return _OLLAMA_CLOUD_SUFFIX_RE.sub("", str(model or "").strip())


def ensure_ollama_cloud_tag(model: str) -> str:
    clean = str(model or "").strip()
    if not clean:
        return clean
    return clean if is_ollama_cloud_model(clean) else f"{clean}:cloud"


def parse_model_spec(
    spec: str | None,
    default_provider: str = "gemini",
) -> tuple[str, str | None, bool]:
    """Parses ``provider`` or ``provider:model`` into ``(provider, model, force_cloud)``.

    Mirrors ``scripts/feature_writer/runtime/router.py`` so multi-colon Ollama tags
    like ``ollama:qwen4:35b-a3b-q4_K_M`` and cloud tags like ``ollama:kimi-k3.1-pro:cloud``
    are preserved cleanly.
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
    if low.startswith("muse-glimmer"):
        return "ollama", raw, False
    if ":" in raw:
        return "ollama", raw, False
    if low.startswith("gemini"):
        return "gemini", raw, False
    return fallback, raw, fallback_force_cloud


def resolve_ollama_endpoint(
    model: str,
    *,
    ollama_host: str | None = None,
    ollama_cloud_host: str | None = None,
    ollama_api_key: str | None = None,
) -> dict[str, str | bool]:
    """Determines target base URL and wire model for local 4090 vs Ollama Cloud."""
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
    is_cloud = is_ollama_cloud_model(model) or is_cloud_host
    use_direct_cloud = (is_ollama_cloud_model(model) and bool(api_key)) or is_cloud_host

    if use_direct_cloud:
        base = host if is_cloud_host else cloud_host
        wire_model = strip_ollama_cloud_suffix(model)
        return {
            "base_url": base,
            "wire_model": wire_model,
            "api_key": api_key,
            "is_cloud": True,
            "is_direct_cloud": True,
        }

    return {
        "base_url": host,
        "wire_model": str(model).strip(),
        "api_key": "",
        "is_cloud": is_cloud,
        "is_direct_cloud": False,
    }


def _is_ollama_cloud_off_peak(now_utc: datetime | None = None) -> bool:
    dt = now_utc or datetime.now(timezone.utc)
    dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    if dt.weekday() >= 5:
        return True
    return not (12 <= dt.hour < 18)


def _lookup_ollama_cloud_rate(model: str) -> tuple[float, float, float]:
    base = strip_ollama_cloud_suffix(model).lower()
    matched = base if base in _OLLAMA_CLOUD_RATES_PER_1M else ""
    if not matched:
        stem = base.split(":", 1)[0]
        if stem in _OLLAMA_CLOUD_RATES_PER_1M:
            matched = stem
    rates = _OLLAMA_CLOUD_RATES_PER_1M.get(matched, (0.50, 0.05, 2.00))
    if matched in _OLLAMA_CLOUD_OFF_PEAK_MODELS and _is_ollama_cloud_off_peak():
        return (rates[0] * 0.5, rates[1] * 0.5, rates[2] * 0.5)
    return rates


class _ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


class OllamaCloudAuthProxy:
    """Loopback HTTP proxy that injects Bearer auth and strips :cloud for LocalOpenAIAgentConfig."""

    def __init__(
        self,
        *,
        cloud_host: str = DEFAULT_OLLAMA_CLOUD_HOST,
        api_key: str,
        timeout_s: float = 600.0,
    ) -> None:
        self.cloud_host = cloud_host.rstrip("/")
        self.api_key = api_key.strip()
        self.timeout_s = timeout_s
        self._server: _ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url_v1(self) -> str:
        if self._server is None:
            raise RuntimeError("OllamaCloudAuthProxy is not started")
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/v1"

    def start(self) -> str:
        if self._server is not None:
            return self.base_url_v1

        upstream_root = self.cloud_host
        api_key = self.api_key
        timeout_s = self.timeout_s

        class _ProxyHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return

            def _forward(self) -> None:
                path_part = (
                    self.path[3:]
                    if upstream_root.endswith("/v1") and self.path.startswith("/v1/")
                    else self.path
                )
                target_url = f"{upstream_root}{path_part}"
                length = int(self.headers.get("Content-Length") or "0")
                raw_body = self.rfile.read(length) if length > 0 else b""
                if raw_body and "application/json" in (
                    self.headers.get("Content-Type") or "application/json"
                ).lower():
                    try:
                        parsed = json.loads(raw_body.decode("utf-8"))
                        if isinstance(parsed, dict) and isinstance(parsed.get("model"), str):
                            parsed["model"] = strip_ollama_cloud_suffix(parsed["model"])
                            raw_body = json.dumps(parsed).encode("utf-8")
                    except Exception:
                        pass

                fwd_headers: dict[str, str] = {}
                for k, v in self.headers.items():
                    low = k.lower()
                    if low in {
                        "host",
                        "content-length",
                        "connection",
                        "transfer-encoding",
                        "accept-encoding",
                        "authorization",
                    }:
                        continue
                    fwd_headers[k] = v
                if api_key:
                    fwd_headers["Authorization"] = f"Bearer {api_key}"

                req = urllib.request.Request(
                    target_url,
                    data=raw_body if self.command in {"POST", "PUT", "PATCH"} else None,
                    headers=fwd_headers,
                    method=self.command,
                )
                try:
                    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                        self.send_response(resp.status)
                        for k, v in resp.getheaders():
                            if k.lower() in {"transfer-encoding", "connection", "content-encoding"}:
                                continue
                            self.send_header(k, v)
                        self.end_headers()
                        while True:
                            chunk = resp.read(8192)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            self.wfile.flush()
                except urllib.error.HTTPError as exc:
                    err_bytes = exc.read() if hasattr(exc, "read") else str(exc).encode("utf-8")
                    self.send_response(exc.code)
                    self.send_header("Content-Type", exc.headers.get("Content-Type", "application/json") if exc.headers else "application/json")
                    self.send_header("Content-Length", str(len(err_bytes)))
                    self.end_headers()
                    self.wfile.write(err_bytes)
                except Exception as exc:
                    err_bytes = json.dumps({"error": str(exc)}).encode("utf-8")
                    self.send_response(502)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(err_bytes)))
                    self.end_headers()
                    self.wfile.write(err_bytes)

            def do_GET(self) -> None:
                self._forward()

            def do_POST(self) -> None:
                self._forward()

            def do_OPTIONS(self) -> None:
                self._forward()

        self._server = _ThreadingHTTPServer(("127.0.0.1", 0), _ProxyHandler)
        self._thread = threading.Thread(
            target=self._server.serve_forever, daemon=True
        )
        self._thread.start()
        return self.base_url_v1

    def close(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> str:
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def load_director_skill_instructions(
    mode: str = "triage",
    workspace_dir: Path | str | None = None,
) -> str:
    """Loads director role instructions directly from .agents/skills/director-*/SKILL.md."""
    root = Path(workspace_dir) if workspace_dir else _REPO_ROOT
    skills_dir = root / ".agents" / "skills"
    if not skills_dir.is_dir():
        skills_dir = root / ".agent" / "skills"
    skill_names = _MODE_TO_SKILLS.get(mode, _MODE_TO_SKILLS["triage"])

    sections: list[str] = [
        "You are an autonomous Shots Director Pipeline Agent controlling deterministic CLI tools.",
        "Always inspect `director_status` first, diagnose root cause across 3D staging vs lookdev vs motion/audio, and mutate only via the provided tools.",
    ]
    for name in skill_names:
        skill_path = skills_dir / name / "SKILL.md"
        if skill_path.is_file():
            raw = skill_path.read_text(encoding="utf-8")
            sections.append(strip_yaml_frontmatter(raw))
    return "\n\n---\n\n".join(sections)


def resolve_service_tier(explicit: ServiceTier | str | None = None) -> ServiceTier | None:
    if isinstance(explicit, ServiceTier):
        return explicit
    raw = (
        (explicit if isinstance(explicit, str) else None)
        or os.environ.get("GEMINI_SERVICE_TIER")
        or ""
    ).strip().lower()
    if raw == "flex":
        return ServiceTier.FLEX
    if raw == "priority":
        return ServiceTier.PRIORITY
    return None


def log_director_agent_usage(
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
    """Appends a best-effort usage event to output/usage_ledger.jsonl."""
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
        cached = min(max(0, in_tok), max(0, int(cached_tokens or 0)))
        uncached = max(0, in_tok - cached)

        prov = (provider or "").strip().lower()
        if not prov:
            if is_ollama_cloud_model(model):
                prov = "ollama-cloud"
            elif model.startswith("gemini"):
                prov = "gemini"
            else:
                prov = "ollama"

        if prov in {"ollama", "ollama-llm"} and not is_ollama_cloud_model(model):
            est_cost = 0.0
        elif prov in {"ollama-cloud", "ollama_cloud"} or is_ollama_cloud_model(model):
            rate_in, rate_cached, rate_out = _lookup_ollama_cloud_rate(model)
            est_cost = (
                (uncached * rate_in)
                + (cached * rate_cached)
                + (billed_out * rate_out)
            ) / 1_000_000.0
        else:
            rate_in, rate_out = _MODEL_RATES_PER_1M.get(model, (1.50, 7.50))
            cache_mult = 0.05 if str(model or "").strip().lower().startswith(("gemini-4", "gemini-helium")) else 0.10
            est_cost = (
                (uncached * rate_in)
                + (cached * rate_in * cache_mult)
                + (billed_out * rate_out)
            ) / 1_000_000.0
            if (service_tier or "").lower() == "flex":
                est_cost *= 0.5

        event = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "pipeline": "director_agent",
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


def resolve_director_agent_target(
    *,
    provider: str | None = None,
    role: str = "thinking",
    model_name: str | None = None,
    ollama_host: str | None = None,
    ollama_cloud_host: str | None = None,
    ollama_api_key: str | None = None,
) -> dict[str, object]:
    """Resolves provider (`gemini` | `ollama`), cloud mode, and model ID."""
    base_provider = provider or os.environ.get("DIRECTOR_LLM_PROVIDER") or "gemini"
    parsed_prov, parsed_model, force_cloud = parse_model_spec(
        model_name, default_provider=base_provider
    )

    if parsed_model:
        resolved_model = parsed_model
    elif parsed_prov == "ollama":
        if force_cloud:
            if role == "workhorse":
                default_m = os.environ.get("OLLAMA_CLOUD_MODEL") or "mistral-large-4:cloud"
            else:
                default_m = (
                    os.environ.get("OLLAMA_CLOUD_THINKING_MODEL")
                    or os.environ.get("OLLAMA_CLOUD_MODEL")
                    or "kimi-k3.1-pro:cloud"
                )
            resolved_model = ensure_ollama_cloud_tag(default_m)
        else:
            if role == "workhorse":
                resolved_model = os.environ.get("OLLAMA_LLM_MODEL") or "qwen4:35b-a3b-q4_K_M"
            else:
                resolved_model = (
                    os.environ.get("OLLAMA_THINKING_MODEL")
                    or os.environ.get("OLLAMA_LLM_MODEL")
                    or "muse-glimmer-1.5"
                )
    else:
        if role == "workhorse":
            resolved_model = os.environ.get("GEMINI_MODEL", "gemini-helium")
        else:
            resolved_model = os.environ.get(
                "GEMINI_THINKING_MODEL",
                os.environ.get("GEMINI_MODEL", "gemini-4-neon"),
            )

    if parsed_prov == "ollama":
        endpoint = resolve_ollama_endpoint(
            resolved_model,
            ollama_host=ollama_host,
            ollama_cloud_host=ollama_cloud_host,
            ollama_api_key=ollama_api_key,
        )
        return {
            "provider": "ollama",
            "model": resolved_model,
            "wire_model": endpoint["wire_model"],
            "base_url": f"{endpoint['base_url']}/v1",
            "cloud_host": str(endpoint["base_url"]),
            "api_key": str(endpoint["api_key"]),
            "is_cloud": bool(endpoint["is_cloud"]),
            "is_direct_cloud": bool(endpoint["is_direct_cloud"]),
        }

    return {
        "provider": "gemini",
        "model": resolved_model,
        "wire_model": resolved_model,
        "base_url": "",
        "cloud_host": "",
        "api_key": "",
        "is_cloud": False,
        "is_direct_cloud": False,
    }


def create_director_agent_config(
    *,
    tools: list,
    api_key: str = "",
    provider: str | None = None,
    mode: str = "triage",
    role: str = "thinking",
    model_name: str | None = None,
    service_tier: ServiceTier | str | None = None,
    budget_config: BudgetConfig | None = None,
    thinking_level: ThinkingLevel = ThinkingLevel.MEDIUM,
    workspace_dir: Path | str | None = None,
    ollama_host: str | None = None,
    ollama_cloud_host: str | None = None,
    ollama_api_key: str | None = None,
    base_url_override: str | None = None,
) -> LocalAgentConfig | LocalOpenAIAgentConfig:
    """Creates a Gemini `LocalAgentConfig` or Ollama `LocalOpenAIAgentConfig`."""
    target = resolve_director_agent_target(
        provider=provider,
        role=role,
        model_name=model_name,
        ollama_host=ollama_host,
        ollama_cloud_host=ollama_cloud_host,
        ollama_api_key=ollama_api_key,
    )
    instructions = load_director_skill_instructions(
        mode=mode, workspace_dir=workspace_dir
    )
    common_capabilities = CapabilitiesConfig(
        enabled_tools=[],
        enable_subagents=False,
        agent_behavior=AgentBehavior.MINIMAL,
    )

    if target["provider"] == "ollama":
        effective_base_url = base_url_override or str(target["base_url"])
        effective_model = (
            str(target["wire_model"]) if base_url_override else str(target["model"])
        )
        return LocalOpenAIAgentConfig(
            model=effective_model,
            base_url=effective_base_url,
            system_instructions=CustomSystemInstructions(text=instructions),
            workspaces=[],
            tools=tools,
            policies=[policy.allow_all()],
            capabilities=common_capabilities,
            budget_config=budget_config,
        )

    resolved_model = str(target["model"])
    resolved_tier = resolve_service_tier(service_tier)
    opts_kwargs: dict = {
        "thinking_level": thinking_level,
        "max_output_tokens": 32768,
    }
    if resolved_tier is not None:
        opts_kwargs["service_tier"] = resolved_tier

    return LocalAgentConfig(
        model=ModelTarget(
            name=resolved_model,
            types=[ModelType.TEXT],
            endpoint=GeminiAPIEndpoint(
                api_key=api_key,
                options=GeminiModelOptions(**opts_kwargs),
            ),
        ),
        system_instructions=CustomSystemInstructions(text=instructions),
        workspaces=[],
        tools=tools,
        policies=[policy.allow_all()],
        capabilities=common_capabilities,
        budget_config=budget_config,
        api_key=api_key,
    )


def create_agent(config: LocalAgentConfig | LocalOpenAIAgentConfig) -> Agent:
    agent = Agent(config=config)
    try:
        setattr(agent, "_shots_config", config)
    except Exception:
        pass
    return agent


def inspect_turn_outcome(
    label: str,
    agent: Agent,
    response,
    budget_config: BudgetConfig | None = None,
) -> StopReason | None:
    try:
        usage = agent.conversation.total_usage
    except (RuntimeError, AttributeError):
        usage = None

    total_tokens = getattr(usage, "total_token_count", None) if usage is not None else None
    if isinstance(total_tokens, int) and not isinstance(total_tokens, bool):
        cfg = getattr(agent, "_shots_config", None) or getattr(agent, "config", None)
        raw_model = getattr(cfg, "model", None)
        model_id = (
            raw_model
            if isinstance(raw_model, str)
            else getattr(raw_model, "name", "unknown")
        )
        inferred_provider = (
            "ollama-cloud"
            if is_ollama_cloud_model(model_id)
            else (
                "ollama"
                if isinstance(cfg, LocalOpenAIAgentConfig)
                else "gemini"
            )
        )

        def _u_int(attr: str) -> int:
            val = getattr(usage, attr, None)
            return val if isinstance(val, int) and not isinstance(val, bool) else 0

        log_director_agent_usage(
            label,
            model_id,
            provider=inferred_provider,
            input_tokens=_u_int("prompt_token_count"),
            output_tokens=_u_int("candidates_token_count"),
            thoughts_tokens=_u_int("thoughts_token_count"),
            total_tokens=total_tokens,
            cached_tokens=_u_int("cached_content_token_count"),
        )
        max_tok = getattr(budget_config, "max_total_tokens", None) if budget_config else None
        limit_str = f" / {max_tok:,}" if isinstance(max_tok, int) else ""
        print(f"\n  [{label}] Session usage: {total_tokens:,}{limit_str} tokens")

    reason = getattr(response, "stop_reason", None)
    if isinstance(reason, StopReason) and reason != StopReason.UNSPECIFIED:
        print(f"  [Budget Halt] {label} stopped early ({reason.value}).")
        return reason
    return None
