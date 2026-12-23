"""Structured session metrics and warning extraction for Project Overlord SIM evaluations."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_CODE_RE = re.compile(r"\b([A-Z][A-Z0-9_]{2,}_(?:WARNING|ERROR|OK|FAIL))\b")


def get_git_sha(workspace_dir: str) -> str:
    """Return short HEAD SHA for provenance, or 'unknown'."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=workspace_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5,
        )
        return res.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def resolve_overlord_models(
    provider: str | None = None,
    *,
    planner_model: str | None = None,
    builder_model: str | None = None,
    vision_model: str | None = None,
    fast_model: str | None = None,
) -> dict[str, str]:
    """Return resolved planner, builder, verifier, fast, and decision model IDs."""
    try:
        from ollama_adapter import resolve_overlord_model_target

        p_target = resolve_overlord_model_target("planner", provider=provider, explicit_model=planner_model)
        b_target = resolve_overlord_model_target("builder", provider=provider, explicit_model=builder_model)
        v_target = resolve_overlord_model_target("vision", provider=provider, explicit_model=vision_model)
        f_target = resolve_overlord_model_target("fast", provider=provider, explicit_model=fast_model)
        is_gemini = p_target["provider"] == "gemini" and v_target["provider"] == "gemini"
        decision = os.environ.get("GEMINI_DECISION_MODEL", "gemini-decision-2") if is_gemini else "skipped"
        return {
            "planner": p_target["model"],
            "builder": b_target["model"],
            "verifier": v_target["model"],
            "fast": f_target["model"],
            "decision": decision,
            "provider": p_target["mode"],
        }
    except Exception:
        thinking = planner_model or os.environ.get("GEMINI_THINKING_MODEL", os.environ.get("GEMINI_MODEL", "gemini-4-neon"))
        builder = builder_model or os.environ.get("OVERLORD_BUILDER_MODEL", os.environ.get("GEMINI_MODEL", "gemini-helium"))
        verifier = vision_model or thinking
        fast = fast_model or os.environ.get("GEMINI_FAST_MODEL", builder)
        decision = os.environ.get("GEMINI_DECISION_MODEL", "gemini-decision-2")
        return {
            "planner": thinking,
            "builder": builder,
            "verifier": verifier,
            "fast": fast,
            "decision": decision,
        }


def extract_warning_codes_from_vr(vr: Any) -> tuple[list[str], list[str]]:
    """Extract (warning_codes, failed_check_names) deterministically from a VerificationResult."""
    if vr is None:
        return [], []
    warnings_seen: set[str] = set()
    warning_codes: list[str] = []
    failed_checks: list[str] = []

    for blob in (getattr(vr, "issues_for_agent", "") or "", getattr(vr, "summary", "") or ""):
        for m in _CODE_RE.finditer(blob):
            code = m.group(1)
            if code not in warnings_seen:
                warnings_seen.add(code)
                warning_codes.append(code)

    for chk in getattr(vr, "checks", []) or []:
        if not isinstance(chk, dict):
            continue
        status = str(chk.get("status") or "").upper()
        name = str(chk.get("category") or chk.get("name") or chk.get("check") or "").strip()
        if status == "FAIL" and name:
            if name not in failed_checks:
                failed_checks.append(name)
        for field_val in (name, str(chk.get("notes") or chk.get("details") or "")):
            for m in _CODE_RE.finditer(field_val):
                code = m.group(1)
                if code not in warnings_seen:
                    warnings_seen.add(code)
                    warning_codes.append(code)

    return warning_codes, failed_checks


def read_session_cost(workspace_dir: str, session_id: str) -> float:
    """Sum estimated_cost for a session_id from output/usage_ledger.jsonl."""
    ledger_path = os.environ.get("SHOTS_USAGE_LEDGER_PATH") or os.path.join(
        workspace_dir, "output", "usage_ledger.jsonl"
    )
    if not os.path.exists(ledger_path):
        return 0.0
    total = 0.0
    try:
        with open(ledger_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    if rec.get("pipeline") in ("overlord", "overlord_v2") and rec.get("session_id") == session_id:
                        total += float(rec.get("estimated_cost") or 0.0)
                except Exception:
                    pass
    except Exception:
        return 0.0
    return round(total, 6)


class SessionMetricsTracker:
    """Tracks per-phase verification outcomes, retries, warnings, compliance, and cost."""

    def __init__(
        self,
        set_id: str,
        workspace_dir: str,
        *,
        session_id: str | None = None,
        models: dict[str, str] | None = None,
        thinking_levels: dict[str, str] | None = None,
    ):
        self.set_id = set_id
        self.workspace_dir = workspace_dir
        self.session_id = session_id or f"{set_id}_session"
        self.started_at = datetime.now(timezone.utc).isoformat()
        self._start_ts = time.time()
        self.git_sha = get_git_sha(workspace_dir)
        self.models = models or resolve_overlord_models()
        self.thinking_levels = thinking_levels or {
            "planner": os.environ.get("OVERLORD_PLANNER_THINKING_LEVEL", "high"),
            "builder": os.environ.get("OVERLORD_BUILDER_THINKING_LEVEL", "medium"),
        }
        self.phases: list[dict[str, Any]] = []
        self.warning_counts: dict[str, int] = {}
        self.failed_check_counts: dict[str, int] = {}
        self.compliance_attempts: int = 0
        self.compliance_passed: bool | None = None
        self.budget_halted: bool = False
        self.passed: bool = False

    def record_phase(
        self,
        phase: str,
        *,
        first_pass: bool,
        retries: int,
        passed: bool,
        skipped: bool = False,
        warning_codes: list[str] | None = None,
        failed_checks: list[str] | None = None,
    ) -> None:
        w_codes = list(warning_codes or [])
        f_checks = list(failed_checks or [])
        for w in w_codes:
            self.warning_counts[w] = self.warning_counts.get(w, 0) + 1
        for c in f_checks:
            self.failed_check_counts[c] = self.failed_check_counts.get(c, 0) + 1
        self.phases.append(
            {
                "phase": phase,
                "first_pass": bool(first_pass),
                "retries": int(retries),
                "passed": bool(passed),
                "skipped": bool(skipped),
                "warning_codes": w_codes,
                "failed_checks": f_checks,
            }
        )

    def to_dict(self) -> dict[str, Any]:
        total_retries = sum(int(p.get("retries") or 0) for p in self.phases)
        first_pass_succeeded = bool(self.passed) and all(bool(p.get("first_pass")) for p in self.phases)
        return {
            "set_id": self.set_id,
            "session_id": self.session_id,
            "started_at": self.started_at,
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "duration_s": round(time.time() - self._start_ts, 2),
            "passed": bool(self.passed),
            "first_pass_succeeded": first_pass_succeeded,
            "total_retries": total_retries,
            "budget_halted": bool(self.budget_halted),
            "git_sha": self.git_sha,
            "models": dict(self.models),
            "thinking_levels": dict(self.thinking_levels),
            "phases": list(self.phases),
            "warning_counts": dict(self.warning_counts),
            "failed_check_counts": dict(self.failed_check_counts),
            "compliance_attempts": int(self.compliance_attempts),
            "compliance_passed": self.compliance_passed,
            "est_cost_usd": read_session_cost(self.workspace_dir, self.session_id),
        }

    def save(self, session_dir: str | Path) -> Path:
        out_path = Path(session_dir) / "session_metrics.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)
            f.write("\n")
        return out_path


def load_overlord_sim_guidance(
    sim_path: str | None = None,
    *,
    max_chars: int = 2200,
) -> str:
    """Renders compact, prompt-ready lessons from active entries in sim_memory.json."""
    target = sim_path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim_memory.json")
    if not os.path.isfile(target):
        return ""
    try:
        with open(target, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return ""

    problems = data.get("problems") or []
    ranked: list[tuple[str, str, str, str]] = []
    for grp in problems:
        if not isinstance(grp, dict):
            continue
        pid = str(grp.get("problem_id") or "SIM_RULE").strip()
        symptom = " ".join(str(grp.get("symptom") or "").split())
        active_entries = [
            e for e in (grp.get("entries") or [])
            if isinstance(e, dict) and str(e.get("status") or "").lower() == "active"
        ]
        if not active_entries:
            continue
        latest = active_entries[-1]
        ts = str((latest.get("provenance") or {}).get("timestamp") or "")
        mod = " ".join(str(latest.get("modification") or "").split())
        ranked.append((ts, pid, symptom, mod))

    ranked.sort(key=lambda item: item[0], reverse=True)
    lines: list[str] = []
    used_chars = 0
    for _ts, pid, symptom, mod in ranked:
        line = f"- [{pid}] Avoid: {symptom[:95]} Rule: {mod[:135]}"
        if used_chars + len(line) + 1 > max_chars:
            break
        lines.append(line)
        used_chars += len(line) + 1

    return "\n".join(lines)
