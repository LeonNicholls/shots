"""CLI for validating, rendering, comparing, recording, and pruning SIM files."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.sim.compare import diff_eval_reports  # noqa: E402
from scripts.sim.schema import (  # noqa: E402
    ObservedOutcome,
    ProblemGroup,
    Provenance,
    SimEntry,
    find_prune_candidates,
    load_sim,
    render_for_prompt,
    save_sim,
    validate_sim,
)


def _parse_kv_list(items: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in items or []:
        for part in raw.split(","):
            part = part.strip()
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def _next_entry_id(sim, now: datetime) -> str:
    date_tag = now.strftime("%Y%m%d")
    existing = {e.entry_id for p in sim.problems for e in p.entries}
    seq = 1
    while f"sim_{date_tag}_{seq:02d}" in existing:
        seq += 1
    return f"sim_{date_tag}_{seq:02d}"


def cmd_validate(args: argparse.Namespace) -> int:
    sim = load_sim(args.sim_path)
    errors, warnings = validate_sim(sim)
    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    for e in errors:
        print(f"ERROR: {e}", file=sys.stderr)
    if errors:
        return 1
    total_entries = sum(len(p.entries) for p in sim.problems)
    print(f"OK: {args.sim_path} valid ({len(sim.problems)} problem group(s), {total_entries} entry/entries).")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    sim = load_sim(args.sim_path)
    rendered = render_for_prompt(sim, include_failed=not args.exclude_failed)
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8")
        print(f"Wrote rendered SIM prompt ({len(rendered)} chars) to {args.out}")
    else:
        sys.stdout.write(rendered)
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    target_codes = [c.strip() for c in (args.target_codes or "").split(",") if c.strip()]
    diff = diff_eval_reports(args.baseline, args.candidate, target_codes=target_codes or None)
    if args.json:
        print(json.dumps(diff, indent=2))
    else:
        print(f"Verdict: {diff['verdict'].upper()}")
        for k, v in diff["metric_deltas"].items():
            print(f"  {k}: {v}")
        print(f"Regressions: {', '.join(diff['regressions']) or 'none'}")
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    sim = load_sim(args.sim_path)
    now = datetime.now(timezone.utc)
    diag_codes = [c.strip() for c in (args.diagnostic_codes or "").split(",") if c.strip()]
    target_files = [f.strip() for f in (args.target_files or "").split(",") if f.strip()]

    group = next((p for p in sim.problems if p.problem_id == args.problem), None)
    if group is None:
        group = ProblemGroup(
            problem_id=args.problem,
            diagnostic_codes=diag_codes,
            symptom=args.symptom or f"Recurring issue for {args.problem}",
            entries=[],
        )
        sim.problems.append(group)
    elif diag_codes:
        for c in diag_codes:
            if c not in group.diagnostic_codes:
                group.diagnostic_codes.append(c)

    if args.supersedes:
        for p in sim.problems:
            for e in p.entries:
                if e.entry_id == args.supersedes:
                    e.status = "pruned" if args.status == "pruned" else "superseded"

    models = _parse_kv_list(args.models)
    benchmark = args.benchmark or "manual"
    paired_runs = 1
    if args.baseline and args.candidate:
        diff = diff_eval_reports(args.baseline, args.candidate, target_codes=group.diagnostic_codes or None)
        verdict = args.verdict or diff["verdict"]
        outcome = ObservedOutcome(
            verdict=verdict,
            baseline_eval=args.baseline,
            candidate_eval=args.candidate,
            metric_deltas=diff["metric_deltas"],
            regressions=diff["regressions"],
            notes=args.notes or "",
        )
        if not models:
            models = diff["provenance"].get("models") or {}
        if args.benchmark is None:
            benchmark = diff["provenance"].get("benchmark") or benchmark
        paired_runs = int(diff["provenance"].get("paired_runs") or 1)
    else:
        outcome = ObservedOutcome(
            verdict=args.verdict or "historical",
            baseline_eval=args.baseline,
            candidate_eval=args.candidate,
            metric_deltas={},
            regressions=[],
            notes=args.notes or "",
        )

    entry = SimEntry(
        entry_id=args.entry_id or _next_entry_id(sim, now),
        status=args.status,
        target_files=target_files,
        git_commit=args.git_commit or "",
        modification=args.modification,
        rationale=args.rationale,
        predicted_outcome=args.predicted,
        observed_outcome=outcome,
        provenance=Provenance(
            timestamp=now.isoformat(),
            models=models,
            benchmark=benchmark,
            paired_runs=paired_runs,
        ),
    )
    group.entries.append(entry)

    errors, warnings = validate_sim(sim)
    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1

    save_sim(sim, args.sim_path)
    print(f"Recorded {entry.entry_id} under '{group.problem_id}' ({outcome.verdict}) -> {args.sim_path}")
    return 0


def cmd_prune_candidates(args: argparse.Namespace) -> int:
    sim = load_sim(args.sim_path)
    current_models = _parse_kv_list(args.model)
    candidates = find_prune_candidates(sim, current_models)
    if args.json:
        print(json.dumps(candidates, indent=2))
        return 0
    if not candidates:
        print("No active entries differ from the specified model(s).")
        return 0
    print(f"Found {len(candidates)} prune/re-verify candidate(s):")
    for c in candidates:
        print(f"- [{c['problem_id']}] {c['entry_id']} ({', '.join(c['mismatches'])})")
        print(f"  Targets: {', '.join(c['target_files']) or 'unspecified'}")
        print(f"  Mod:     {c['modification']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Self-Improvement Memory (SIM) CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate SIM JSON schema and prompt size budget")
    p_val.add_argument("sim_path", help="Path to sim_memory.json")
    p_val.set_defaults(func=cmd_validate)

    p_ren = sub.add_parser("render", help="Render full untruncated SIM Markdown for prompts")
    p_ren.add_argument("sim_path", help="Path to sim_memory.json")
    p_ren.add_argument("--out", help="Optional path to write rendered Markdown")
    p_ren.add_argument("--exclude-failed", action="store_true", help="Exclude failed_attempt entries")
    p_ren.set_defaults(func=cmd_render)

    p_cmp = sub.add_parser("compare", help="Compare baseline and candidate eval_report.json files")
    p_cmp.add_argument("--baseline", required=True, help="Baseline eval_report.json")
    p_cmp.add_argument("--candidate", required=True, help="Candidate eval_report.json")
    p_cmp.add_argument("--target-codes", help="Comma-separated target diagnostic codes")
    p_cmp.add_argument("--json", action="store_true", help="Emit JSON output")
    p_cmp.set_defaults(func=cmd_compare)

    p_rec = sub.add_parser("record", help="Append a new SIM entry with optional eval diffing")
    p_rec.add_argument("sim_path", help="Path to sim_memory.json")
    p_rec.add_argument("--problem", required=True, help="Problem ID")
    p_rec.add_argument("--modification", required=True, help="What was changed")
    p_rec.add_argument("--rationale", required=True, help="Why the edit was made")
    p_rec.add_argument("--predicted", required=True, help="Predicted outcome")
    p_rec.add_argument("--target-files", help="Comma-separated target files")
    p_rec.add_argument("--diagnostic-codes", help="Comma-separated diagnostic codes")
    p_rec.add_argument("--symptom", help="Problem symptom if creating a new group")
    p_rec.add_argument("--baseline", help="Baseline eval_report.json")
    p_rec.add_argument("--candidate", help="Candidate eval_report.json")
    p_rec.add_argument("--status", default="active", help="Entry status")
    p_rec.add_argument("--verdict", help="Override verdict")
    p_rec.add_argument("--git-commit", help="Git commit SHA")
    p_rec.add_argument("--notes", help="Additional notes")
    p_rec.add_argument("--supersedes", help="Existing entry_id superseded/pruned by this entry")
    p_rec.add_argument("--models", action="append", help="Model kv pairs (role=name,...)")
    p_rec.add_argument("--benchmark", help="Benchmark identifier")
    p_rec.add_argument("--entry-id", help="Explicit entry_id")
    p_rec.set_defaults(func=cmd_record)

    p_prn = sub.add_parser("prune-candidates", help="List active SIM entries tied to older models")
    p_prn.add_argument("sim_path", help="Path to sim_memory.json")
    p_prn.add_argument("--model", action="append", required=True, help="Current model pair role=name")
    p_prn.add_argument("--json", action="store_true", help="Emit JSON output")
    p_prn.set_defaults(func=cmd_prune_candidates)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
