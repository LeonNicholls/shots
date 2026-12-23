#!/usr/bin/env python3
"""Antigravity PostToolUse hook running py_compile + blender/doctor.py after edits to blender/**/*.py."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def _emit(payload: dict) -> int:
    sys.stdout.write(json.dumps(payload))
    return 0


def main() -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        return _emit({})
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return _emit({})

    if payload.get("error"):
        return _emit({})

    args = ((payload.get("toolCall") or {}).get("args") or {})
    raw_path = args.get("Path") or args.get("path") or ""
    if not isinstance(raw_path, str) or not raw_path.endswith(".py"):
        return _emit({})

    repo_root = Path(__file__).resolve().parents[2]
    blender_dir = (repo_root / "blender").resolve()
    target = Path(raw_path)
    if not target.is_absolute():
        target = repo_root / target
    try:
        resolved = target.resolve()
        resolved.relative_to(blender_dir)
    except ValueError:
        return _emit({})

    if not resolved.is_file():
        return _emit({})

    failures: list[str] = []

    compile_proc = subprocess.run(
        [sys.executable, "-m", "py_compile", str(resolved)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
    )
    if compile_proc.returncode != 0:
        msg = (compile_proc.stderr or compile_proc.stdout).strip()
        failures.append(f"py_compile failed ({resolved.relative_to(repo_root)}):\n{msg}")

    doctor_script = blender_dir / "doctor.py"
    if doctor_script.is_file():
        doctor_proc = subprocess.run(
            [sys.executable, str(doctor_script)],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
        if doctor_proc.returncode != 0:
            msg = (doctor_proc.stderr or doctor_proc.stdout).strip()
            failures.append(f"blender/doctor.py failed:\n{msg}")

    if not failures:
        return _emit({})

    combined = "\n\n".join(failures)
    return _emit(
        {
            "overwriteResult": (
                "File edit succeeded, but Blender validation failed:\n" + combined[:2000]
            )
        }
    )


if __name__ == "__main__":
    raise SystemExit(main())
