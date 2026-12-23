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

_PYTEST_OR_UNITTEST_RE = re.compile(r"\b(?:pytest|unittest)\b")
_HELP_OR_DRY_RUN_RE = re.compile(r"(?:--dry-run\b|--help\b|-h\b)")
_LOCAL_OLLAMA_PROVIDER_RE = re.compile(r"--provider(?:=|\s+)ollama(?:\s|$)")
_CLOUD_MODEL_HINT_RE = re.compile(r"(?::|-)cloud\b")

_FEATURE_WRITER_CMD_RE = re.compile(
    r"(?:scripts/feature_writer/cli\.py|scripts\.feature_writer\.cli|\bfeature_writer\b)"
)
_FEATURE_WRITER_PAID_SUB_RE = re.compile(
    r"\b(?:run|plan|draft|resume|pitch|revise|polish-dialogue|punchup|shoot-silence|audit-season|coverage-panel)\b"
)
_FEATURE_WRITER_SAFE_FLAG_RE = re.compile(r"(?:--mock\b|--dry-run\b|--help\b|-h\b)")
_FEATURE_WRITER_CINE_MAS_RE = re.compile(r"--preset(?:=|\s+)cine-mas\b")

_OVERLORD_BATCH_RE = re.compile(r"\bbatch_runner\.py\b")
_OVERLORD_MAIN_RE = re.compile(r"(?:blender/sets/generator/main\.py|generator/main\.py)\b")
_OVERLORD_FINALIZE_RE = re.compile(r"(?:blender/sets/generator/finalize\.py|finalize\.py)\b")
_SETS_DIR_FLAG_RE = re.compile(r"--sets-dir(?:=|\s+)([^\s;|&]+)")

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

    is_test_runner = bool(_PYTEST_OR_UNITTEST_RE.search(stripped))
    is_local_ollama_only = (
        bool(_LOCAL_OLLAMA_PROVIDER_RE.search(stripped))
        and not _FEATURE_WRITER_CINE_MAS_RE.search(stripped)
        and not _CLOUD_MODEL_HINT_RE.search(stripped)
    )

    if (
        not is_test_runner
        and _FEATURE_WRITER_CMD_RE.search(stripped)
        and _FEATURE_WRITER_PAID_SUB_RE.search(stripped)
        and not _FEATURE_WRITER_SAFE_FLAG_RE.search(stripped)
        and not is_local_ollama_only
    ):
        return {
            "decision": "force_ask",
            "reason": (
                "Paid scripts/feature_writer LLM run detected. "
                "Confirm before running without --mock, --dry-run, or local-only --provider ollama."
            ),
        }

    if (
        not is_test_runner
        and _OVERLORD_BATCH_RE.search(stripped)
        and not _HELP_OR_DRY_RUN_RE.search(stripped)
    ):
        is_isolated_local_eval = (
            bool(re.search(r"--eval-dir\b", stripped))
            and bool(_LOCAL_OLLAMA_PROVIDER_RE.search(stripped))
            and not re.search(r"--all\b", stripped)
        )
        if not is_isolated_local_eval:
            return {
                "decision": "force_ask",
                "reason": (
                    "Overlord batch_runner.py build detected. "
                    "Confirm before running batch set generation without --dry-run or an isolated local --eval-dir --provider ollama run."
                ),
            }

    if (
        not is_test_runner
        and _OVERLORD_MAIN_RE.search(stripped)
        and not re.search(r"(?:--help\b|-h\b|--output-dir\b)", stripped)
    ):
        return {
            "decision": "force_ask",
            "reason": (
                "Overlord generator/main.py writes to canonical blender/sets/ unless --output-dir is specified. Please confirm."
            ),
        }

    if (
        not is_test_runner
        and _OVERLORD_FINALIZE_RE.search(stripped)
        and re.search(r"--re-finalize\b", stripped)
        and not _HELP_OR_DRY_RUN_RE.search(stripped)
    ):
        sets_dir_match = _SETS_DIR_FLAG_RE.search(stripped)
        targets_non_canonical = False
        if sets_dir_match:
            sets_dir = sets_dir_match.group(1).strip("\"'").replace("\\", "/").rstrip("/")
            if not (sets_dir.endswith("blender/sets") or "blender/sets/" in sets_dir):
                targets_non_canonical = True
        if not targets_non_canonical:
            return {
                "decision": "force_ask",
                "reason": (
                    "Overlord finalize.py --re-finalize may modify canonical blender/sets/ unless --dry-run or a non-canonical --sets-dir is passed."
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
