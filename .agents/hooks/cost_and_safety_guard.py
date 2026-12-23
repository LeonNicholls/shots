#!/usr/bin/env python3
"""Antigravity PreToolUse hook guarding paid cloud runs, canonical .blend sets, and destructive commands."""

from __future__ import annotations

import json
import re
import shlex
import sys

_READ_ONLY_PREFIXES = (
    "vitest",
    "npx vitest",
    "python3 -m unittest",
    "pytest",
    "git status",
    "git diff",
    "git log",
    "git grep",
    "grep ",
    "rg ",
    "echo ",
    "cat ",
)

_CHAIN_RE = re.compile(r"(?:&&|\|\||[;\n|]|>{1,2})")

_CLOUD_GEN_RE = re.compile(
    r"(?:\bdirector\s+(?:style|motion|video|assets|location-ref)\b|\bcli\.ts\s+generate\b)"
)
_CLOUD_SCOPED_RE = re.compile(
    r"(?:--shot\b|--shots\b|--estimate\b|--dry-run\b|--help\b|-h\b|--mode(?:=|\s+)storyboard\b)"
)

_BLEND_FLAGS_RE = re.compile(r"(?:--save-base|--overwrite-base)\b")
_BLEND_REDIRECT_RE = re.compile(
    r"(?:>{1,2}|\btee\b(?:\s+-a)?)\s+[^\s;|&]*(?:blender/sets/[^\s;|&]*\.blend|base_scene\.blend)\b"
)
_BLEND_MUTATE_RE = re.compile(
    r"\b(?:rm|mv|truncate|touch)\b[^;\n|&]*(?:blender/sets/[^\s;|&]*\.blend|base_scene\.blend)\b"
)
_BLEND_CP_DEST_RE = re.compile(
    r"\bcp\b[^;\n|&]*\s+[^\s;|&]*(?:blender/sets/[^\s;|&]*\.blend|base_scene\.blend)(?:\s|$|[;|&])"
)

_GIT_RESET_HARD_RE = re.compile(r"\bgit\s+reset\s+--hard\b")
_GIT_PUSH_FORCE_RE = re.compile(
    r"\bgit\s+push\b[^;\n|&]*(?:\s--force\b|\s-f\b|\s--force-with-lease\b)"
)
_GIT_CLEAN_FORCE_RE = re.compile(r"\bgit\s+clean\b[^;\n|&]*\s-[a-zA-Z]*f")
_RM_RF_CMD_RE = re.compile(r"\brm\b([^;\n|&]*)")


def _emit(payload: dict) -> int:
    sys.stdout.write(json.dumps(payload))
    return 0


def _has_non_tmp_rm_rf(cmd: str) -> bool:
    for match in _RM_RF_CMD_RE.finditer(cmd):
        tail = match.group(1)
        try:
            tokens = shlex.split(tail)
        except ValueError:
            tokens = tail.split()
        has_r = False
        has_f = False
        targets: list[str] = []
        end_flags = False
        for tok in tokens:
            if not end_flags and tok == "--":
                end_flags = True
                continue
            if not end_flags and tok.startswith("-") and len(tok) > 1:
                if tok == "--recursive":
                    has_r = True
                elif tok == "--force":
                    has_f = True
                elif not tok.startswith("--"):
                    if "r" in tok or "R" in tok:
                        has_r = True
                    if "f" in tok:
                        has_f = True
            else:
                targets.append(tok)
        if has_r and has_f and any(not t.startswith("/tmp/") for t in targets):
            return True
    return False


def evaluate_command(cmd: str, bypass_sandbox: bool = False) -> dict:
    default_decision = {"decision": "ask"} if bypass_sandbox else {"decision": "allow"}
    stripped = cmd.strip()
    if not stripped:
        return {"decision": "ask"}

    if not _CHAIN_RE.search(stripped):
        for prefix in _READ_ONLY_PREFIXES:
            if stripped == prefix.strip() or stripped.startswith(prefix):
                return default_decision

    if _CLOUD_GEN_RE.search(stripped) and not _CLOUD_SCOPED_RE.search(stripped):
        return {
            "decision": "force_ask",
            "reason": (
                "Unscoped multi-shot/full-movie generation command detected. "
                "Confirm before running paid cloud generation without --shot, --mode storyboard, --estimate, or --dry-run."
            ),
        }

    if (
        _BLEND_FLAGS_RE.search(stripped)
        or _BLEND_REDIRECT_RE.search(stripped)
        or _BLEND_MUTATE_RE.search(stripped)
        or _BLEND_CP_DEST_RE.search(stripped)
    ):
        return {
            "decision": "force_ask",
            "reason": (
                "Command may overwrite or delete a canonical standing set (blender/sets/*.blend) or base_scene.blend."
            ),
        }

    if (
        _GIT_RESET_HARD_RE.search(stripped)
        or _GIT_PUSH_FORCE_RE.search(stripped)
        or _GIT_CLEAN_FORCE_RE.search(stripped)
        or _has_non_tmp_rm_rf(stripped)
    ):
        return {
            "decision": "force_ask",
            "reason": "Destructive Git or filesystem command detected; please confirm.",
        }

    return default_decision


def main() -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        return _emit({"decision": "ask"})
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return _emit({"decision": "ask"})

    args = ((payload.get("toolCall") or {}).get("args") or {})
    cmd = args.get("CommandLine") or args.get("commandLine") or ""
    if not isinstance(cmd, str):
        return _emit({"decision": "ask"})

    bypass_sandbox = bool(args.get("BypassSandbox") or args.get("bypassSandbox"))
    return _emit(evaluate_command(cmd, bypass_sandbox=bypass_sandbox))


if __name__ == "__main__":
    raise SystemExit(main())
