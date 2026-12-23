"""Opt-in CRSI Proposer/Selector loop for scripts/writer using Self-Improvement Memory (SIM)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_WRITER_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _WRITER_DIR.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.sim.compare import diff_eval_reports, load_eval_report, normalize_eval_summary  # noqa: E402
from scripts.sim.schema import (  # noqa: E402
    ObservedOutcome,
    ProblemGroup,
    Provenance,
    SimEntry,
    load_sim,
    render_for_prompt,
    save_sim,
    validate_sim,
)


@dataclass
class SimProposal:
    """Structured edit proposal returned by the Proposer model."""

    problem_id: str
    diagnostic_codes: list[str]
    symptom: str
    target_file: str
    search_block: str
    replace_block: str
    rationale: str
    predicted_outcome: str
    supersedes_entry_id: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SimProposal":
        return cls(
            problem_id=str(data.get("problem_id") or "").strip(),
            diagnostic_codes=[str(c) for c in (data.get("diagnostic_codes") or [])],
            symptom=str(data.get("symptom") or "").strip(),
            target_file=str(data.get("target_file") or "").strip(),
            search_block=str(data.get("search_block") or ""),
            replace_block=str(data.get("replace_block") or ""),
            rationale=str(data.get("rationale") or "").strip(),
            predicted_outcome=str(data.get("predicted_outcome") or "").strip(),
            supersedes_entry_id=data.get("supersedes_entry_id") or None,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "problem_id": self.problem_id,
            "diagnostic_codes": list(self.diagnostic_codes),
            "symptom": self.symptom,
            "target_file": self.target_file,
            "search_block": self.search_block,
            "replace_block": self.replace_block,
            "rationale": self.rationale,
            "predicted_outcome": self.predicted_outcome,
            "supersedes_entry_id": self.supersedes_entry_id,
        }


PROPOSAL_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "problem_id": {"type": "string"},
        "diagnostic_codes": {"type": "array", "items": {"type": "string"}},
        "symptom": {"type": "string"},
        "target_file": {"type": "string"},
        "search_block": {"type": "string"},
        "replace_block": {"type": "string"},
        "rationale": {"type": "string"},
        "predicted_outcome": {"type": "string"},
        "supersedes_entry_id": {"type": ["string", "null"]},
    },
    "required": [
        "problem_id",
        "diagnostic_codes",
        "symptom",
        "target_file",
        "search_block",
        "replace_block",
        "rationale",
        "predicted_outcome",
    ],
}


def build_proposer_prompt(
    sim_md: str,
    baseline_summary: dict[str, Any],
    target_file: str,
    target_source: str,
    mode: str = "fix",
    problem_id: str | None = None,
) -> str:
    """Construct the full-context SIM Proposer prompt without truncating SIM history."""
    mode_directive = (
        "MODE: PRUNE — Identify an active model-specific crutch or redundant rule in the target file "
        "(prefer entries whose provenance models differ from the current stack) and simplify or remove it "
        "without hurting pass rate or introducing regressions."
        if mode == "prune"
        else "MODE: FIX — Diagnose the highest-impact failing diagnostic code(s) in the baseline evaluation "
        "and propose one targeted, minimal harness edit that avoids repeating failed attempts from SIM."
    )
    focus_line = f"\nFOCUS PROBLEM ID: {problem_id}\n" if problem_id else ""
    summary_payload = {
        "harness": baseline_summary.get("harness"),
        "benchmark": baseline_summary.get("benchmark"),
        "models": baseline_summary.get("models"),
        "overall_pass_rate": baseline_summary.get("overall_pass_rate"),
        "first_pass_rate": baseline_summary.get("first_pass_rate"),
        "avg_retries": baseline_summary.get("avg_retries"),
        "diagnostic_counts": baseline_summary.get("diagnostic_counts"),
        "per_item": baseline_summary.get("per_item"),
    }
    return (
        "You are a Continual Recursive Self-Improvement (CRSI) Harness Proposer.\n"
        f"{mode_directive}{focus_line}\n"
        "Read the ENTIRE Self-Improvement Memory below before proposing any edit. "
        "Your `search_block` MUST match an exact, unique substring of the target file.\n\n"
        "=== FULL SELF-IMPROVEMENT MEMORY (SIM) ===\n"
        f"{sim_md}\n\n"
        "=== BASELINE EVALUATION SUMMARY ===\n"
        f"{json.dumps(summary_payload, indent=2)}\n\n"
        f"=== TARGET FILE: {target_file} ===\n"
        f"```python\n{target_source}\n```\n"
    )


def apply_search_replace(source: str, search_block: str, replace_block: str) -> str:
    """Apply an exact, unambiguous search-and-replace patch to source text."""
    if not search_block:
        raise ValueError("search_block must not be empty")
    count = source.count(search_block)
    if count == 0:
        raise ValueError("search_block not found in target file")
    if count > 1:
        raise ValueError(f"search_block matched {count} times; must be unique")
    return source.replace(search_block, replace_block, 1)


def select_candidate(diff: dict[str, Any], mode: str, bytes_delta: int) -> tuple[bool, str]:
    """Deterministic SIM Selector deciding whether to accept the candidate edit."""
    verdict = diff.get("verdict")
    regressions = diff.get("regressions") or []
    if regressions:
        return False, f"Rejected due to regressions: {', '.join(regressions)}"
    if mode == "prune":
        if verdict in ("improved", "neutral") and bytes_delta < 0:
            return True, f"Accepted prune edit (verdict={verdict}, bytes_delta={bytes_delta})"
        return False, f"Rejected prune edit (verdict={verdict}, bytes_delta={bytes_delta})"
    if verdict == "improved":
        return True, "Accepted fix edit (verdict=improved, regressions=none)"
    return False, f"Rejected fix edit (verdict={verdict})"


def propose_edit(
    proposer_prompt: str,
    *,
    model_name: str | None = None,
    api_key: str | None = None,
    provider: str | None = None,
) -> SimProposal:
    """Invoke Gemini or Ollama / Ollama Cloud Thinking Model to generate a structured SimProposal."""
    try:
        from ollama_client import ollama_chat_structured, resolve_writer_model_target
    except ImportError:
        from scripts.writer.ollama_client import ollama_chat_structured, resolve_writer_model_target

    target = resolve_writer_model_target(
        "thinking", provider=provider, model_spec=model_name
    )
    if target["provider"] == "ollama":
        payload, _ = ollama_chat_structured(
            str(target["model"]),
            "You are a Continual Recursive Self-Improvement (CRSI) Harness Proposer.",
            proposer_prompt,
            PROPOSAL_RESPONSE_SCHEMA,
            think=True,
            max_output_tokens=16384,
        )
        return SimProposal.from_dict(payload)

    key = api_key or os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is required to run live Gemini proposer calls (or pass --provider ollama / ollama-cloud).")
    from google import genai
    from google.genai import types

    resolved_model = str(target["model"])
    client = genai.Client(api_key=key, http_options={"timeout": 180_000})
    cfg_kwargs: dict[str, Any] = {
        "response_mime_type": "application/json",
        "response_json_schema": PROPOSAL_RESPONSE_SCHEMA,
    }
    try:
        from agent_config import gemini_cache_off_http_options
        cache_http = gemini_cache_off_http_options(resolved_model)
    except ImportError:
        env_mode = (os.environ.get("GEMINI_CACHE_CONTROL") or "").strip().lower()
        cache_http = (
            types.HttpOptions(extra_body={"cacheControl": {"mode": "OFF"}})
            if str(resolved_model or "").strip().lower().startswith(("gemini-4", "gemini-helium")) and env_mode != "auto"
            else None
        )
    if cache_http is not None:
        cfg_kwargs["http_options"] = cache_http
    resp = client.models.generate_content(
        model=resolved_model,
        contents=proposer_prompt,
        config=types.GenerateContentConfig(**cfg_kwargs),
    )
    payload = json.loads(resp.text)
    return SimProposal.from_dict(payload)


def evaluate_in_worktree(
    repo_root: Path,
    target_rel_path: str,
    patched_source: str,
    *,
    tier: str = "core",
    genre: str | None = None,
    repeat: int = 1,
    candidate_eval_dir: Path,
) -> tuple[bool, Path | None]:
    """Apply patched_source inside a temporary detached git worktree, run smoke gate, then eval."""
    python_bin = str(repo_root / "scripts" / "writer" / ".venv" / "bin" / "python")
    if not os.path.exists(python_bin):
        python_bin = sys.executable

    candidate_eval_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sim_wt_") as tmp_dir:
        wt_path = Path(tmp_dir) / "worktree"
        subprocess.run(
            ["git", "worktree", "add", "--detach", str(wt_path), "HEAD"],
            cwd=str(repo_root),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            target_in_wt = wt_path / target_rel_path
            target_in_wt.write_text(patched_source, encoding="utf-8")

            smoke_cmd = [python_bin, "scripts/writer/test_battery.py", "--tier", "smoke"]
            smoke_res = subprocess.run(smoke_cmd, cwd=str(wt_path), capture_output=True, text=True)
            if smoke_res.returncode != 0:
                return False, None

            eval_cmd = [
                python_bin,
                "scripts/writer/test_battery.py",
                "--tier",
                tier,
                "--output-dir",
                str(candidate_eval_dir),
                "--repeat",
                str(max(1, repeat)),
            ]
            if genre:
                eval_cmd.extend(["--genre", genre])
            subprocess.run(eval_cmd, cwd=str(wt_path), check=False)
            report_path = candidate_eval_dir / "eval_report.json"
            return True, (report_path if report_path.exists() else None)
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(wt_path)],
                cwd=str(repo_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )


def _next_entry_id(sim, now: datetime) -> str:
    date_tag = now.strftime("%Y%m%d")
    existing = {e.entry_id for p in sim.problems for e in p.entries}
    seq = 1
    while f"sim_{date_tag}_{seq:02d}" in existing:
        seq += 1
    return f"sim_{date_tag}_{seq:02d}"


def _record_sim_result(
    sim_path: Path,
    proposal: SimProposal,
    outcome: ObservedOutcome,
    provenance: Provenance,
    *,
    status: str,
    supersedes_status: str = "superseded",
) -> str:
    sim = load_sim(sim_path)
    now = datetime.now(timezone.utc)
    entry_id = _next_entry_id(sim, now)

    group = next((p for p in sim.problems if p.problem_id == proposal.problem_id), None)
    if group is None:
        group = ProblemGroup(
            problem_id=proposal.problem_id,
            diagnostic_codes=list(proposal.diagnostic_codes),
            symptom=proposal.symptom or proposal.problem_id,
            entries=[],
        )
        sim.problems.append(group)

    if proposal.supersedes_entry_id and status != "failed_attempt":
        for p in sim.problems:
            for e in p.entries:
                if e.entry_id == proposal.supersedes_entry_id:
                    e.status = supersedes_status

    group.entries.append(
        SimEntry(
            entry_id=entry_id,
            status=status,
            target_files=[proposal.target_file],
            modification=f"Replaced {len(proposal.search_block)} chars with {len(proposal.replace_block)} chars in {proposal.target_file}.",
            rationale=proposal.rationale,
            predicted_outcome=proposal.predicted_outcome,
            observed_outcome=outcome,
            provenance=provenance,
        )
    )
    errors, _ = validate_sim(sim)
    if errors:
        raise ValueError(f"Updated SIM invalid: {errors}")
    save_sim(sim, sim_path)
    return entry_id


def run_optimization(args: argparse.Namespace) -> int:
    repo_root = _REPO_ROOT
    sim_path = Path(args.sim).resolve()
    baseline_path = Path(args.baseline_eval).resolve()
    target_rel = args.target_file
    target_abs = (repo_root / target_rel).resolve()

    sim = load_sim(sim_path)
    sim_md = render_for_prompt(sim)
    baseline_report = load_eval_report(baseline_path)
    baseline_summary = normalize_eval_summary(baseline_report)
    target_source = target_abs.read_text(encoding="utf-8")

    prompt = build_proposer_prompt(
        sim_md=sim_md,
        baseline_summary=baseline_summary,
        target_file=target_rel,
        target_source=target_source,
        mode=args.mode,
        problem_id=args.problem,
    )
    proposal = propose_edit(
        prompt,
        model_name=getattr(args, "model", None),
        provider=getattr(args, "provider", None),
    )
    patched_rel = proposal.target_file or target_rel
    patched_abs = (repo_root / patched_rel).resolve()
    orig_source = patched_abs.read_text(encoding="utf-8")
    patched_source = apply_search_replace(orig_source, proposal.search_block, proposal.replace_block)
    bytes_delta = len(patched_source.encode("utf-8")) - len(orig_source.encode("utf-8"))

    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    proposals_dir = repo_root / "scripts" / "writer" / "evals" / "sim_proposals"
    proposals_dir.mkdir(parents=True, exist_ok=True)
    proposal_file = proposals_dir / f"proposal_{ts_tag}.json"
    proposal_file.write_text(json.dumps(proposal.to_dict(), indent=2) + "\n", encoding="utf-8")

    if args.dry_run:
        print(json.dumps(proposal.to_dict(), indent=2))
        print(f"[DRY RUN] Saved proposal artifact to {proposal_file}")
        return 0

    cand_eval_dir = repo_root / "scripts" / "writer" / "evals" / f"sim_cand_{ts_tag}"
    smoke_ok, cand_report_path = evaluate_in_worktree(
        repo_root,
        patched_rel,
        patched_source,
        tier=args.tier,
        genre=args.genre,
        repeat=args.repeat,
        candidate_eval_dir=cand_eval_dir,
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    if not smoke_ok or cand_report_path is None:
        reason = "Failed zero-token smoke gate" if not smoke_ok else "Candidate eval produced no eval_report.json"
        print(f"[Selector] REJECTED: {reason}")
        if args.record_failures:
            _record_sim_result(
                sim_path,
                proposal,
                ObservedOutcome(
                    verdict="regressed" if not smoke_ok else "inconclusive",
                    baseline_eval=str(baseline_path),
                    candidate_eval=None,
                    metric_deltas={"bytes_delta": bytes_delta},
                    regressions=["SMOKE_GATE_FAIL"] if not smoke_ok else ["NO_EVAL_REPORT"],
                    notes=reason,
                ),
                Provenance(
                    timestamp=now_iso,
                    models=baseline_summary.get("models") or {},
                    benchmark=baseline_summary.get("benchmark") or f"test_battery:{args.tier}",
                    paired_runs=max(1, args.repeat),
                ),
                status="failed_attempt",
            )
        return 1

    diff = diff_eval_reports(baseline_path, cand_report_path, target_codes=proposal.diagnostic_codes or None)
    accepted, sel_msg = select_candidate(diff, args.mode, bytes_delta)
    print(f"[Selector] {sel_msg}")

    if accepted:
        new_status = "pruned" if args.mode == "prune" and bytes_delta < 0 else "active"
        sup_status = "pruned" if args.mode == "prune" else "superseded"
        entry_id = _record_sim_result(
            sim_path,
            proposal,
            ObservedOutcome(
                verdict=diff["verdict"],
                baseline_eval=str(baseline_path),
                candidate_eval=str(cand_report_path),
                metric_deltas={**diff["metric_deltas"], "bytes_delta": bytes_delta},
                regressions=diff["regressions"],
                notes=sel_msg,
            ),
            Provenance(
                timestamp=now_iso,
                models=diff["provenance"].get("models") or {},
                benchmark=diff["provenance"].get("benchmark") or f"test_battery:{args.tier}",
                paired_runs=int(diff["provenance"].get("paired_runs") or args.repeat),
            ),
            status=new_status,
            supersedes_status=sup_status,
        )
        print(f"[SIM] Recorded accepted entry '{entry_id}' into {sim_path}")
        if args.apply:
            patched_abs.write_text(patched_source, encoding="utf-8")
            print(f"[Apply] Wrote accepted patch to {patched_abs}")
        return 0

    if args.record_failures:
        _record_sim_result(
            sim_path,
            proposal,
            ObservedOutcome(
                verdict=diff["verdict"],
                baseline_eval=str(baseline_path),
                candidate_eval=str(cand_report_path),
                metric_deltas={**diff["metric_deltas"], "bytes_delta": bytes_delta},
                regressions=diff["regressions"],
                notes=sel_msg,
            ),
            Provenance(
                timestamp=now_iso,
                models=diff["provenance"].get("models") or {},
                benchmark=diff["provenance"].get("benchmark") or f"test_battery:{args.tier}",
                paired_runs=int(diff["provenance"].get("paired_runs") or args.repeat),
            ),
            status="failed_attempt",
        )
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Opt-in CRSI Proposer/Selector loop for scripts/writer")
    parser.add_argument("--sim", default=str(_WRITER_DIR / "sim_memory.json"), help="Path to sim_memory.json")
    parser.add_argument("--baseline-eval", required=True, help="Path to baseline eval_report.json")
    parser.add_argument("--mode", choices=["fix", "prune"], default="fix", help="Optimization mode")
    parser.add_argument("--problem", default=None, help="Optional problem_id to focus on")
    parser.add_argument("--target-file", default="scripts/writer/system_prompts.py", help="Target harness file (repo-relative)")
    parser.add_argument("--tier", choices=["smoke", "core", "broad"], default="core", help="Evaluation battery tier")
    parser.add_argument("--genre", default=None, help="Optional single genre filter")
    parser.add_argument("--repeat", type=int, default=1, help="Number of paired runs")
    parser.add_argument("--provider", default=None, help="Proposer LLM provider: gemini (default), ollama, or ollama-cloud")
    parser.add_argument("--model", default=None, help="Proposer model or provider:model spec")
    parser.add_argument("--dry-run", action="store_true", help="Propose edit and save JSON artifact without running evals")
    parser.add_argument("--apply", action="store_true", help="Apply accepted edit to working tree")
    parser.add_argument("--record-failures", action="store_true", help="Record rejected candidates as failed_attempt")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return run_optimization(args)


if __name__ == "__main__":
    raise SystemExit(main())
