"""Eval report normalization and deterministic baseline-vs-candidate comparison."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .schema import extract_diagnostic_codes


def load_eval_report(path: str | Path) -> dict[str, Any]:
    """Load an evaluation report JSON file from disk."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _extract_writer_item_codes(ev: dict[str, Any]) -> list[str]:
    codes: list[str] = list(ev.get("diagnostic_codes") or [])
    if codes:
        return codes
    if not ev.get("linter_passed", True) and ev.get("linter_output"):
        codes.extend(extract_diagnostic_codes([str(ev["linter_output"])]))
    if ev.get("invariant_issues"):
        codes.append("GENRE_INVARIANT_FAIL")
    if not ev.get("logic_passed", True):
        codes.append("LOGIC_CRITIC_FAIL")
    if not ev.get("continuity_passed", True):
        codes.append("CONTINUITY_CRITIC_FAIL")
    if not ev.get("format_passed", True):
        codes.append("FORMAT_CRITIC_FAIL")
    if ev.get("error"):
        codes.append("PIPELINE_ERROR")
    return codes


def _normalize_writer_report(report: dict[str, Any]) -> dict[str, Any]:
    evaluations = list(report.get("evaluations") or [])
    provenance = dict(report.get("provenance") or {})
    total = len(evaluations)
    passed = sum(1 for ev in evaluations if ev.get("overall_passed"))
    failed = total - passed

    first_pass_count = sum(
        1 for ev in evaluations
        if ev.get("first_pass_succeeded", ev.get("overall_passed") and int(ev.get("stage3_retries") or 0) == 0)
    )
    retries_sum = sum(int(ev.get("stage3_retries") or 0) for ev in evaluations)
    cost_sum = sum(float(ev.get("est_cost_usd") or 0.0) for ev in evaluations)

    diag_counts: dict[str, int] = {}
    per_item: dict[str, dict[str, Any]] = {}
    for ev in evaluations:
        base_id = str(ev.get("genre_id") or ev.get("story_title") or "unknown")
        trial = ev.get("trial")
        item_key = f"{base_id}#run{trial}" if trial is not None and int(provenance.get("paired_runs") or 1) > 1 else base_id
        codes = _extract_writer_item_codes(ev)
        for c in codes:
            diag_counts[c] = diag_counts.get(c, 0) + 1
        per_item[item_key] = {
            "passed": bool(ev.get("overall_passed")),
            "first_pass": bool(ev.get("first_pass_succeeded", False)),
            "retries": int(ev.get("stage3_retries") or 0),
            "codes": codes,
        }

    return {
        "harness": report.get("harness") or "scripts/writer",
        "total": total,
        "passed": passed,
        "failed": failed,
        "overall_pass_rate": round(passed / total, 4) if total else 0.0,
        "first_pass_count": first_pass_count,
        "first_pass_rate": round(first_pass_count / total, 4) if total else 0.0,
        "avg_retries": round(retries_sum / total, 4) if total else 0.0,
        "diagnostic_counts": diag_counts,
        "total_defects": sum(diag_counts.values()),
        "est_cost_usd": round(cost_sum, 6),
        "models": dict(provenance.get("models") or {}),
        "benchmark": f"test_battery:{provenance.get('tier', 'custom')} ({total} items)",
        "paired_runs": int(provenance.get("paired_runs") or 1),
        "per_item": per_item,
    }


def _normalize_overlord_report(report: dict[str, Any]) -> dict[str, Any]:
    raw_sets = report.get("sets")
    if isinstance(raw_sets, dict):
        items = [{"set_id": k, **v} for k, v in raw_sets.items()]
    else:
        items = list(raw_sets or [])

    provenance = dict(report.get("provenance") or {})
    total = len(items)
    passed = sum(1 for s in items if s.get("passed") or s.get("status") == "SUCCESS")
    failed = total - passed
    first_pass_count = sum(1 for s in items if s.get("first_pass_succeeded", False))
    retries_sum = sum(int(s.get("total_retries") or 0) for s in items)
    cost_sum = sum(float(s.get("est_cost_usd") or 0.0) for s in items)

    diag_counts: dict[str, int] = {}
    per_item: dict[str, dict[str, Any]] = {}
    for s in items:
        set_id = str(s.get("set_id") or "unknown")
        codes: list[str] = []
        warning_counts = s.get("warning_counts") or {}
        if isinstance(warning_counts, dict) and warning_counts:
            for code, cnt in warning_counts.items():
                n = int(cnt or 0)
                if n > 0:
                    diag_counts[code] = diag_counts.get(code, 0) + n
                    codes.extend([code] * n)
        else:
            codes = list(s.get("diagnostic_codes") or [])
            for c in codes:
                diag_counts[c] = diag_counts.get(c, 0) + 1
        for chk, cnt in (s.get("failed_check_counts") or {}).items():
            n = int(cnt or 0)
            if n > 0:
                diag_counts[chk] = diag_counts.get(chk, 0) + n
                codes.extend([chk] * n)

        per_item[set_id] = {
            "passed": bool(s.get("passed") or s.get("status") == "SUCCESS"),
            "first_pass": bool(s.get("first_pass_succeeded", False)),
            "retries": int(s.get("total_retries") or 0),
            "codes": codes,
        }

    return {
        "harness": report.get("harness") or "blender/sets/generator",
        "total": total,
        "passed": passed,
        "failed": failed,
        "overall_pass_rate": round(passed / total, 4) if total else 0.0,
        "first_pass_count": first_pass_count,
        "first_pass_rate": round(first_pass_count / total, 4) if total else 0.0,
        "avg_retries": round(retries_sum / total, 4) if total else 0.0,
        "diagnostic_counts": diag_counts,
        "total_defects": sum(diag_counts.values()),
        "est_cost_usd": round(cost_sum, 6),
        "models": dict(provenance.get("models") or {}),
        "benchmark": f"overlord:{provenance.get('tier', 'custom')} ({total} sets)",
        "paired_runs": int(provenance.get("paired_runs") or 1),
        "per_item": per_item,
    }


def normalize_eval_summary(report: dict[str, Any]) -> dict[str, Any]:
    """Normalize either a Script Writer or Overlord eval_report.json into a common summary."""
    if report.get("eval_type") == "overlord" or report.get("harness") == "blender/sets/generator":
        return _normalize_overlord_report(report)
    if "evaluations" in report:
        return _normalize_writer_report(report)
    if "sets" in report:
        return _normalize_overlord_report(report)
    return _normalize_writer_report(report)


def _format_rate_delta(base_rate: float, cand_rate: float, base_num: int, base_den: int, cand_num: int, cand_den: int) -> str:
    diff = cand_rate - base_rate
    sign = "+" if diff >= 0 else ""
    return f"{sign}{diff:.2f} ({base_num}/{base_den} -> {cand_num}/{cand_den})"


def diff_eval_reports(
    baseline_path: str | Path,
    candidate_path: str | Path,
    target_codes: list[str] | None = None,
) -> dict[str, Any]:
    """Compare baseline vs. candidate eval reports and determine verdict, deltas, and regressions."""
    base_raw = load_eval_report(baseline_path)
    cand_raw = load_eval_report(candidate_path)
    base = normalize_eval_summary(base_raw)
    cand = normalize_eval_summary(cand_raw)

    target_set = set(target_codes or [])
    regressions: list[str] = []

    for item_id, b_info in base["per_item"].items():
        c_info = cand["per_item"].get(item_id)
        if c_info is not None and b_info["passed"] and not c_info["passed"]:
            regressions.append(f"ITEM_REGRESSION:{item_id}")

    all_codes = sorted(set(base["diagnostic_counts"]) | set(cand["diagnostic_counts"]))
    for code in all_codes:
        if code in target_set:
            continue
        b_cnt = base["diagnostic_counts"].get(code, 0)
        c_cnt = cand["diagnostic_counts"].get(code, 0)
        if c_cnt > b_cnt:
            regressions.append(f"CODE_INCREASE:{code}:{b_cnt}->{c_cnt}")

    metric_deltas: dict[str, str | int | float] = {
        "overall_pass_rate": _format_rate_delta(
            base["overall_pass_rate"],
            cand["overall_pass_rate"],
            base["passed"],
            base["total"],
            cand["passed"],
            cand["total"],
        ),
        "first_pass_rate": _format_rate_delta(
            base["first_pass_rate"],
            cand["first_pass_rate"],
            base["first_pass_count"],
            base["total"],
            cand["first_pass_count"],
            cand["total"],
        ),
        "total_defects": f"{base['total_defects']} -> {cand['total_defects']}",
        "avg_retries": f"{base['avg_retries']:.2f} -> {cand['avg_retries']:.2f}",
        "est_cost_usd_delta": round(cand["est_cost_usd"] - base["est_cost_usd"], 6),
    }

    target_decreased = False
    if target_set:
        b_target = sum(base["diagnostic_counts"].get(c, 0) for c in target_set)
        c_target = sum(cand["diagnostic_counts"].get(c, 0) for c in target_set)
        metric_deltas["target_code_count"] = f"{b_target} -> {c_target}"
        target_decreased = c_target < b_target

    pass_delta = cand["overall_pass_rate"] - base["overall_pass_rate"]
    has_item_reg = any(r.startswith("ITEM_REGRESSION:") for r in regressions)

    if pass_delta < 0 or has_item_reg:
        verdict = "regressed"
    elif pass_delta > 0 and not regressions:
        verdict = "improved"
    elif pass_delta == 0 and not regressions and (
        target_decreased
        or cand["first_pass_rate"] > base["first_pass_rate"]
        or cand["total_defects"] < base["total_defects"]
        or cand["avg_retries"] < base["avg_retries"]
    ):
        verdict = "improved"
    elif regressions:
        verdict = "regressed"
    else:
        verdict = "neutral"

    return {
        "verdict": verdict,
        "metric_deltas": metric_deltas,
        "regressions": regressions,
        "baseline_summary": base,
        "candidate_summary": cand,
        "provenance": {
            "models": cand["models"] or base["models"],
            "benchmark": cand["benchmark"],
            "paired_runs": cand["paired_runs"],
        },
    }
