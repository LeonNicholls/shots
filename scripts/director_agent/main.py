"""Standalone Python CLI runner for the Shots Director Agent (Google Antigravity SDK)."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from google.antigravity.types import BudgetConfig  # noqa: E402
from agent_config import (  # noqa: E402
    DIRECTOR_PRODUCER_BUDGET,
    DIRECTOR_TRIAGE_BUDGET,
    OllamaCloudAuthProxy,
    create_agent,
    create_director_agent_config,
    inspect_turn_outcome,
    resolve_director_agent_target,
)
from tools import create_director_tools  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_REPO_ROOT / ".env")


def build_default_prompt(mode: str, movie_id: str, shot: str | None = None) -> str:
    shot_clause = f" Focus specifically on shot '{shot}'." if shot else ""
    if mode == "producer":
        return (
            f"Check `director_status` for movie '{movie_id}'.{shot_clause} "
            "Advance the production cleanly through any incomplete stages using the atomic director tools, "
            "verifying setup/style QA before moving downstream, and summarize the resulting state."
        )
    if mode == "stage":
        return (
            f"Inspect `director_status` and `setup_qa_report.json` for movie '{movie_id}'.{shot_clause} "
            "Fix any 3D framing, occlusion, eyeline, or static-shot metadata mismatches via `director_adjust_camera` "
            "or `director_patch_shot`, and verify `in_frame` and `obstructed`."
        )
    if mode == "lookdev":
        return (
            f"Inspect `director_status` and any failing `turns/qa_report.json` for movie '{movie_id}'.{shot_clause} "
            "Refresh any missing or broken vault assets/location refs, re-style failed shots, and repair video/audio sync."
        )
    return (
        f"Run `director_status` for movie '{movie_id}'.{shot_clause} "
        "Diagnose all failed or stale shots by reading their QA reports and metadata, apply the minimal cross-stage repair "
        "(3D camera adjust / shot patch / style / video / audio), and finish with `director_run_stage('assemble')` only if shots changed."
    )


async def _run_agent_session(config, prompt: str, args: argparse.Namespace, budget: BudgetConfig) -> None:
    async with create_agent(config) as agent:
        resp = await agent.chat(prompt)
        async for chunk in resp:
            print(chunk, end="", flush=True)
        print()
        inspect_turn_outcome(f"DirectorAgent ({args.mode})", agent, resp, budget)

        if args.interactive:
            while True:
                try:
                    user_msg = input("\ndirector-agent> ").strip()
                except (EOFError, KeyboardInterrupt):
                    print()
                    break
                if not user_msg or user_msg.lower() in {"exit", "quit", "q"}:
                    break
                follow = await agent.chat(user_msg)
                async for chunk in follow:
                    print(chunk, end="", flush=True)
                print()
                inspect_turn_outcome(f"DirectorAgent ({args.mode})", agent, follow, budget)


async def run_director_agent(args: argparse.Namespace) -> int:
    target = resolve_director_agent_target(
        provider=args.provider,
        role=args.role,
        model_name=args.model,
    )
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if target["provider"] == "gemini" and not api_key:
        print(
            "Error: GEMINI_API_KEY environment variable is required for Gemini. "
            "Or pass `--provider ollama` / `--provider ollama-cloud`.",
            file=sys.stderr,
        )
        return 1

    cli_provider = (
        "ollama-cloud"
        if target["provider"] == "ollama" and target["is_cloud"]
        else str(target["provider"])
    )
    tools = create_director_tools(
        movie_id=args.movie_id,
        output_dir=args.output,
        workspace_dir=_REPO_ROOT,
        dry_run=args.dry_run,
        provider=cli_provider,
    )

    budget = DIRECTOR_PRODUCER_BUDGET if args.mode == "producer" else DIRECTOR_TRIAGE_BUDGET
    if args.max_calls is not None:
        budget = BudgetConfig(
            max_model_calls=args.max_calls,
            max_total_tokens=budget.max_total_tokens,
        )

    prompt = args.goal or build_default_prompt(args.mode, args.movie_id, args.shot)

    if target["provider"] == "ollama" and target["is_direct_cloud"] and target["api_key"]:
        with OllamaCloudAuthProxy(
            cloud_host=str(target["cloud_host"]),
            api_key=str(target["api_key"]),
        ) as proxy_base_url:
            config = create_director_agent_config(
                tools=tools,
                api_key=api_key,
                provider=args.provider,
                mode=args.mode,
                role=args.role,
                model_name=args.model,
                service_tier=args.service_tier,
                budget_config=budget,
                workspace_dir=_REPO_ROOT,
                base_url_override=proxy_base_url,
            )
            await _run_agent_session(config, prompt, args, budget)
    else:
        config = create_director_agent_config(
            tools=tools,
            api_key=api_key,
            provider=args.provider,
            mode=args.mode,
            role=args.role,
            model_name=args.model,
            service_tier=args.service_tier,
            budget_config=budget,
            workspace_dir=_REPO_ROOT,
        )
        await _run_agent_session(config, prompt, args, budget)

    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Standalone Google Antigravity SDK runner for the Shots Director pipeline."
    )
    parser.add_argument("--movie-id", required=True, help="Movie production ID")
    parser.add_argument("--output", "-o", default="./output", help="Output root directory")
    parser.add_argument(
        "--mode",
        choices=["producer", "triage", "stage", "lookdev"],
        default="triage",
        help="Agent skill profile (default: triage)",
    )
    parser.add_argument("--goal", default=None, help="One-shot goal prompt")
    parser.add_argument("--shot", default=None, help="Optional single shot ID scope")
    parser.add_argument("--interactive", action="store_true", help="Continue in interactive REPL after initial turn")
    parser.add_argument(
        "--provider",
        choices=["gemini", "ollama", "ollama-cloud"],
        default=None,
        help="Default LLM provider (gemini, local RTX 4090 ollama, or ollama-cloud)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Explicit model or provider:model spec (e.g. ollama:qwen4:35b-a3b-q4_K_M, ollama:kimi-k3.1-pro:cloud)",
    )
    parser.add_argument(
        "--role",
        choices=["thinking", "workhorse"],
        default="thinking",
        help="Model tier when --model is omitted (default: thinking)",
    )
    parser.add_argument(
        "--service-tier",
        choices=["flex", "standard", "priority"],
        default=None,
        help="Optional Gemini service tier",
    )
    parser.add_argument("--max-calls", type=int, default=None, help="Override max model calls budget")
    parser.add_argument("--dry-run", action="store_true", help="Return CLI commands without executing mutating tools")
    return parser.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_director_agent(parse_args())))
