#!/usr/bin/env python3
"""batch_runner.py — Robust batch generation runner for Blender 3D sets.

Executes generation of 3D standing sets via main.py with failure isolation,
automatic retries, per-set watchdog timeouts, and resume checkpointing.
"""

import os
import sys
import json
import time
import signal
import argparse
import subprocess
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKSPACE_DIR = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))
_SPECS_DIR = os.path.join(_HERE, "specs")
_SETS_DIR = os.path.join(_WORKSPACE_DIR, "blender", "sets")
_STATUS_PATH = os.path.join(_HERE, "batch_status.json")
_VENV_PYTHON = os.path.join(_HERE, ".venv", "bin", "python")

if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from sim_metrics import get_git_sha, resolve_overlord_models

GOLDEN_BENCHMARK_SETS = [
    "executive_office",
    "police_interrogation_room",
    "hospital_patient_room",
    "diner",
    "apartment_loft",
]


# Categorization mappings for targeted batch execution
SET_CATEGORIES = {
    "police": [
        "police_captain_office",
        "police_interrogation_room",
        "police_bullpen",
        "police_holding_cell",
        "police_viewing_room",
        "police_waiting_room",
        "police_morgue",
        "prison_cell",
        "prison_visiting",
    ],
    "hospital": [
        "hospital_patient_room",
        "hospital_double_room",
        "hospital_er_waiting",
        "hospital_nurses_station",
        "hospital_or",
        "psych_ward_observation",
    ],
    "office": [
        "executive_office",
        "judges_chambers",
        "briefing_room",
        "office_open_floor",
        "office_reception",
        "office_break_room",
        "records_room",
        "courtroom_main",
    ],
    "residential": [
        "apartment_loft",
        "house_living_room",
        "house_bedroom",
        "house_kitchen",
        "house_dining_room",
        "house_bathroom",
        "house_hallway_foyer",
        "front_porch_driveway",
        "hotel_room",
    ],
    "hospitality": [
        "coffee_shop",
        "diner",
        "restaurant_booth",
        "restaurant_main",
        "tavern",
        "convenience_store",
    ],
    "transit_industrial": [
        "airplane_cabin",
        "subway_car",
        "elevator",
        "elevator_lobby",
        "parking_garage",
        "warehouse",
        "locker_room",
    ]
}


def load_status() -> Dict[str, Any]:
    """Loads batch execution status from batch_status.json."""
    if os.path.exists(_STATUS_PATH):
        try:
            with open(_STATUS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            data["completed"] = sum(1 for s in data.get("sets", {}).values() if s.get("status") == "SUCCESS")
            data["failed"] = sum(1 for s in data.get("sets", {}).values() if s.get("status") == "FAILED")
            data["skipped"] = sum(1 for s in data.get("sets", {}).values() if "SKIPPED" in s.get("status", ""))
            return data
        except Exception:
            pass
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "total": 0,
        "completed": 0,
        "failed": 0,
        "skipped": 0,
        "sets": {}
    }


def save_status(status: Dict[str, Any]) -> None:
    """Persists batch execution status to batch_status.json."""
    status["updated_at"] = datetime.now(timezone.utc).isoformat()
    try:
        with open(_STATUS_PATH, "w", encoding="utf-8") as f:
            json.dump(status, f, indent=2)
            f.write("\n")
    except Exception as e:
        print(f"⚠️ Failed to save batch status: {e}")


def is_set_complete(
    set_id: str,
    status: Optional[Dict[str, Any]] = None,
    sets_dir: Optional[str] = None,
) -> bool:
    """Verifies whether a set has already been generated and finalized with valid files.
    If status is provided, only sets marked as SUCCESS in status (or fbi_listening_post)
    are treated as complete to prevent skipping legacy pre-existing files.
    """
    target_dir = sets_dir or _SETS_DIR
    blend_file = os.path.join(target_dir, f"{set_id}.blend")
    json_file = os.path.join(target_dir, f"{set_id}.json")
    if not os.path.exists(blend_file) or not os.path.exists(json_file):
        return False
    try:
        # Check that blend is non-empty (>50KB) and json is valid
        if os.path.getsize(blend_file) < 50000:
            return False
        with open(json_file, "r", encoding="utf-8") as f:
            meta = json.load(f)
        if not meta.get("action_zones") or not meta.get("dimensions_m"):
            return False
        if status is not None:
            set_status = status.get("sets", {}).get(set_id, {}).get("status")
            if set_status != "SUCCESS" and set_id != "fbi_listening_post":
                return False
        return True
    except Exception:
        return False


def run_set_generation(
    set_id: str,
    spec_path: str,
    python_bin: str,
    timeout_seconds: int = 1200,
    output_dir: Optional[str] = None,
    session_dir: Optional[str] = None,
    *,
    provider: Optional[str] = None,
    thinking_model: Optional[str] = None,
    model: Optional[str] = None,
    vision_model: Optional[str] = None,
    fast_model: Optional[str] = None,
    image_provider: Optional[str] = None,
    no_vision_review: bool = False,
    no_textures: bool = False,
    no_bespoke_codegen: bool = False,
    no_sim_memory: bool = False,
    cycles: bool = False,
) -> tuple[bool, float, str]:
    """Runs generation for a single set using main.py with timeout and error logging."""
    start_time = time.time()
    main_py = os.path.join(_HERE, "main.py")

    cmd = [
        python_bin,
        "-u",
        main_py,
        "--set-spec", spec_path,
        "--generate-reference",
        "--auto-complete",
        "--clean-session"
    ]
    if no_vision_review:
        cmd.append("--no-vision-review")
    if no_textures:
        cmd.append("--no-textures")
    if no_bespoke_codegen:
        cmd.append("--no-bespoke-codegen")
    if no_sim_memory:
        cmd.append("--no-sim-memory")
    if cycles:
        cmd.append("--cycles")
    if provider:
        cmd.extend(["--provider", provider])
    if thinking_model:
        cmd.extend(["--thinking-model", thinking_model])
    if model:
        cmd.extend(["--model", model])
    if vision_model:
        cmd.extend(["--vision-model", vision_model])
    if fast_model:
        cmd.extend(["--fast-model", fast_model])
    if image_provider:
        cmd.extend(["--image-provider", image_provider])
    if output_dir:
        cmd.extend(["--output-dir", output_dir])
    if session_dir:
        cmd.extend(["--session-dir", session_dir])

    if session_dir:
        logs_root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(session_dir))), "logs")
        os.makedirs(logs_root, exist_ok=True)
        log_file_path = os.path.join(logs_root, f"{set_id}.log")
    else:
        sessions_root = os.path.join(_HERE, "sessions")
        os.makedirs(sessions_root, exist_ok=True)
        log_file_path = os.path.join(sessions_root, f"{set_id}_batch.log")

    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] 🚀 Launching generation: {set_id}")
    print(f"  Spec: {os.path.relpath(spec_path, _WORKSPACE_DIR)}")
    print(f"  Log:  {os.path.relpath(log_file_path, _WORKSPACE_DIR)}")

    run_env = os.environ.copy()
    run_env["PYTHONUNBUFFERED"] = "1"

    with open(log_file_path, "w", encoding="utf-8") as log_file:
        log_file.write(f"=== BATCH RUN START: {set_id} at {datetime.now().isoformat()} ===\n")
        log_file.write(f"Command: {' '.join(cmd)}\n\n")
        log_file.flush()

        proc = subprocess.Popen(
            cmd,
            cwd=_WORKSPACE_DIR,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            preexec_fn=os.setsid,
            env=run_env
        )

        try:
            # Poll with timeout and periodic progress heartbeats
            last_heartbeat = start_time
            while proc.poll() is None:
                elapsed = time.time() - start_time
                if elapsed > timeout_seconds:
                    print(f"  ⏱️ Timeout of {timeout_seconds}s exceeded for '{set_id}'. Terminating...")
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    proc.wait()
                    return False, elapsed, f"Execution timed out after {timeout_seconds}s"
                if time.time() - last_heartbeat >= 30.0:
                    last_heartbeat = time.time()
                    print(f"  ⏳ [{set_id}] In progress ({int(elapsed)}s elapsed / {timeout_seconds}s limit)...", flush=True)
                time.sleep(2.0)

            return_code = proc.returncode
            elapsed = time.time() - start_time

            done = is_set_complete(set_id, sets_dir=output_dir)
            if return_code == 0 and done:
                return True, elapsed, "SUCCESS"
            else:
                return False, elapsed, f"Process exited with code {return_code} (complete={done})"

        except Exception as e:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                pass
            return False, time.time() - start_time, str(e)


def aggregate_overlord_eval_report(
    eval_dir: str,
    set_results: List[Dict[str, Any]],
    provenance: Dict[str, Any],
) -> Dict[str, Any]:
    """Aggregate per-set session_metrics.json files into an eval_report.json/.md compatible with scripts/sim."""
    os.makedirs(eval_dir, exist_ok=True)
    sets_map: Dict[str, Any] = {}
    warning_totals: Dict[str, int] = {}
    first_pass_n = 0
    passed_n = 0
    retries_sum = 0
    cost_sum = 0.0

    for item in set_results:
        set_id = str(item["set_id"])
        metrics_path = item.get("session_metrics_path") or os.path.join(
            eval_dir, "sessions", set_id, "session_metrics.json"
        )
        metrics_data: Dict[str, Any] = {}
        if os.path.exists(metrics_path):
            try:
                with open(metrics_path, "r", encoding="utf-8") as f:
                    metrics_data = json.load(f)
            except Exception:
                metrics_data = {}

        passed = bool(item.get("passed", metrics_data.get("passed", False)))
        first_pass = bool(metrics_data.get("first_pass_succeeded", passed and int(metrics_data.get("total_retries") or 0) == 0))
        total_retries = int(metrics_data.get("total_retries") or 0)
        warning_counts = dict(metrics_data.get("warning_counts") or {})
        failed_check_counts = dict(metrics_data.get("failed_check_counts") or {})
        est_cost = float(metrics_data.get("est_cost_usd") or 0.0)
        duration_s = float(item.get("duration_s", metrics_data.get("duration_s") or 0.0))

        if passed:
            passed_n += 1
        if first_pass:
            first_pass_n += 1
        retries_sum += total_retries
        cost_sum += est_cost
        for code, cnt in warning_counts.items():
            warning_totals[code] = warning_totals.get(code, 0) + int(cnt or 0)

        sets_map[set_id] = {
            "status": "SUCCESS" if passed else "FAILED",
            "passed": passed,
            "first_pass_succeeded": first_pass,
            "total_retries": total_retries,
            "duration_s": round(duration_s, 2),
            "warning_counts": warning_counts,
            "failed_check_counts": failed_check_counts,
            "est_cost_usd": round(est_cost, 6),
            "error": item.get("error"),
        }

    total_n = len(set_results)
    report = {
        "eval_type": "overlord",
        "harness": "blender/sets/generator",
        "run_id": os.path.basename(os.path.abspath(eval_dir)),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "provenance": dict(provenance),
        "metrics": {
            "total": total_n,
            "passed": passed_n,
            "failed": total_n - passed_n,
            "overall_pass_rate": round(passed_n / total_n, 4) if total_n else 0.0,
            "first_pass_rate": round(first_pass_n / total_n, 4) if total_n else 0.0,
            "avg_retries": round(retries_sum / total_n, 4) if total_n else 0.0,
            "warning_counts": warning_totals,
            "total_defects": sum(warning_totals.values()),
            "est_cost_usd": round(cost_sum, 6),
        },
        "sets": sets_map,
    }

    json_path = os.path.join(eval_dir, "eval_report.json")
    with open(json_path, "w", encoding="utf-8") as jf:
        json.dump(report, jf, indent=2)
        jf.write("\n")

    md_lines = [
        f"# Overlord Evaluation Scorecard — Run `{report['run_id']}`",
        f"\n**Generated**: {report['timestamp']} | **Total**: {total_n} | **Passed**: {passed_n} | **Failed**: {total_n - passed_n} | **Est Cost**: ${report['metrics']['est_cost_usd']:.4f}\n",
        "| Set ID | Status | First-Pass | Retries | Warnings | Duration (s) | Est Cost |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for sid, sdata in sets_map.items():
        w_sum = sum(int(v or 0) for v in (sdata.get("warning_counts") or {}).values())
        fp = "✓" if sdata.get("first_pass_succeeded") else "✗"
        md_lines.append(
            f"| `{sid}` | **{sdata['status']}** | {fp} | {sdata['total_retries']} | {w_sum} | {sdata['duration_s']} | ${sdata['est_cost_usd']:.4f} |"
        )
    md_path = os.path.join(eval_dir, "eval_report.md")
    with open(md_path, "w", encoding="utf-8") as mf:
        mf.write("\n".join(md_lines) + "\n")

    return report


def main():
    parser = argparse.ArgumentParser(description="Batch generation runner for 3D standing sets")
    parser.add_argument("--all", action="store_true", help="Queue all 45 standing sets")
    parser.add_argument("--sets", help="Comma-separated list of set IDs to run")
    parser.add_argument("--category", choices=list(SET_CATEGORIES.keys()), help="Target a specific genre category")
    parser.add_argument("--tier", choices=["golden"], help="Run curated benchmark tier (e.g. 'golden')")
    parser.add_argument("--eval-dir", help="Isolated output directory for SIM eval runs (never writes to blender/sets/)")
    parser.add_argument("--resume", action="store_true", default=True, help="Skip sets that already have valid .blend and .json")
    parser.add_argument("--no-resume", "--force", dest="resume", action="store_false", help="Force overwrite existing sets")
    parser.add_argument("--dry-run", action="store_true", help="Validate specs and queue without running Blender")
    parser.add_argument("--timeout-mins", type=int, default=20, help="Timeout in minutes per set (default: 20)")
    parser.add_argument("--max-retries", type=int, default=1, help="Number of retries on transient error (default: 1)")
    parser.add_argument("--no-vision-review", action="store_true", help="Skip VLM staging review checkpoint")
    parser.add_argument("--no-textures", action="store_true", help="Disable default AI PBR texture synthesis")
    parser.add_argument("--no-bespoke-codegen", action="store_true", help="Disable sandboxed Python hero-prop codegen")
    parser.add_argument("--no-sim-memory", action="store_true", help="Skip injecting active sim_memory.json rules")
    parser.add_argument("--cycles", action="store_true", help="Use Cycles GPU renderer instead of EEVEE-Next")
    parser.add_argument("--python-bin", default=_VENV_PYTHON, help="Path to virtualenv Python binary")
    parser.add_argument(
        "--provider",
        choices=["auto", "gemini", "ollama", "ollama-cloud"],
        default=None,
        help="Model provider (auto, gemini, ollama, ollama-cloud)",
    )
    parser.add_argument("--thinking-model", "--planner-model", dest="thinking_model", default=None, help="Planner model override")
    parser.add_argument("--model", "--builder-model", dest="model", default=None, help="Builder model override")
    parser.add_argument("--vision-model", default=None, help="Vision verification model override")
    parser.add_argument("--fast-model", default=None, help="Fast utility model override")
    parser.add_argument("--image-provider", choices=["auto", "gemini", "comfyui"], default=None, help="Previs image provider")

    args = parser.parse_args()

    python_bin = args.python_bin
    if not os.path.exists(python_bin):
        python_bin = sys.executable

    # 1. Resolve Target Sets
    target_sets = []
    if args.sets:
        target_sets = [s.strip() for s in args.sets.split(",") if s.strip()]
    elif args.tier == "golden":
        target_sets = list(GOLDEN_BENCHMARK_SETS)
    elif args.category:
        target_sets = SET_CATEGORIES.get(args.category, [])
    elif args.all:
        if os.path.exists(_SPECS_DIR):
            for f in sorted(os.listdir(_SPECS_DIR)):
                if f.endswith("_spec.json"):
                    target_sets.append(f[:-10])
    else:
        print("Please specify --all, --tier golden, --category, or --sets <id1,id2,...>")
        sys.exit(1)

    if not target_sets:
        print("No target sets found to run.")
        sys.exit(1)

    print(f"════════════════════════════════════════════════════════════════════════════════")
    print(f"  🎬 3D SET GENERATOR BATCH RUNNER")
    print(f"  Queued Sets:  {len(target_sets)} sets")
    print(f"  Resume Mode:  {args.resume}")
    print(f"  Timeout:      {args.timeout_mins} minutes/set")
    print(f"  Python Bin:   {python_bin}")
    print(f"════════════════════════════════════════════════════════════════════════════════")

    # 2. Dry-Run / Pre-Flight Validation
    valid_queue = []
    for set_id in target_sets:
        spec_path = os.path.join(_SPECS_DIR, f"{set_id}_spec.json")
        if not os.path.exists(spec_path):
            print(f"  ⚠️ Warning: Spec not found for '{set_id}' at {spec_path}. Skipping.")
            continue
        valid_queue.append(set_id)

    eval_dir = os.path.abspath(args.eval_dir) if args.eval_dir else None
    eval_sets_out = os.path.join(eval_dir, "sets") if eval_dir else None

    if args.dry_run:
        status = load_status()
        print("\n🔍 DRY RUN QUEUE AUDIT:")
        for idx, s in enumerate(valid_queue, 1):
            if eval_dir:
                status_tag = "READY FOR ISOLATED EVAL"
            else:
                already_done = is_set_complete(s, status=status)
                if already_done and not args.resume:
                    status_tag = "WILL REBUILD (FORCE OVERWRITE)"
                elif already_done:
                    status_tag = "ALREADY COMPLETE (WILL SKIP)"
                else:
                    status_tag = "READY TO BUILD"
            print(f"  [{idx:02d}/{len(valid_queue):02d}] {s:32s} -> {status_tag}")
        print(f"\nDry run complete. {len(valid_queue)} sets validated.")
        return

    # 3. Load & Initialize Status
    status = load_status()
    if not eval_dir:
        status["total"] = len(valid_queue)
        save_status(status)

    timeout_secs = args.timeout_mins * 60
    total_start = time.time()
    eval_results: List[Dict[str, Any]] = []

    for idx, set_id in enumerate(valid_queue, 1):
        spec_path = os.path.join(_SPECS_DIR, f"{set_id}_spec.json")
        eval_session_dir = os.path.join(eval_dir, "sessions", set_id) if eval_dir else None

        if not eval_dir and args.resume and is_set_complete(set_id, status=status):
            print(f"\n[{idx:02d}/{len(valid_queue):02d}] ⏭️ Skipping '{set_id}' — already finalized.")
            status["sets"][set_id] = {
                "status": "SKIPPED_EXISTING",
                "completed_at": datetime.now(timezone.utc).isoformat()
            }
            status["skipped"] = sum(1 for s in status["sets"].values() if "SKIPPED" in s.get("status", ""))
            save_status(status)
            continue

        if not eval_dir:
            status["in_progress"] = set_id
            save_status(status)

        success = False
        attempt = 0
        max_attempts = 1 + args.max_retries
        last_msg = ""
        last_elapsed = 0.0

        while attempt < max_attempts and not success:
            attempt += 1
            if attempt > 1:
                print(f"  🔄 Retrying '{set_id}' (attempt {attempt}/{max_attempts})...")

            success, last_elapsed, last_msg = run_set_generation(
                set_id=set_id,
                spec_path=spec_path,
                python_bin=python_bin,
                timeout_seconds=timeout_secs,
                output_dir=eval_sets_out,
                session_dir=eval_session_dir,
                provider=args.provider,
                thinking_model=args.thinking_model,
                model=args.model,
                vision_model=args.vision_model,
                fast_model=args.fast_model,
                image_provider=args.image_provider,
                no_vision_review=args.no_vision_review,
                no_textures=args.no_textures,
                no_bespoke_codegen=args.no_bespoke_codegen,
                no_sim_memory=args.no_sim_memory,
                cycles=args.cycles,
            )

            if success:
                print(f"  ✅ Finished '{set_id}' in {last_elapsed:.1f}s ({last_elapsed/60:.1f}m)")
                if not eval_dir:
                    status["sets"][set_id] = {
                        "status": "SUCCESS",
                        "duration_s": round(last_elapsed, 1),
                        "completed_at": datetime.now(timezone.utc).isoformat()
                    }
                    status["completed"] = sum(1 for s in status["sets"].values() if s.get("status") == "SUCCESS")
                break
            else:
                print(f"  ❌ Failed '{set_id}' on attempt {attempt}: {last_msg}")
                if attempt == max_attempts and not eval_dir:
                    status["sets"][set_id] = {
                        "status": "FAILED",
                        "error": last_msg,
                        "duration_s": round(last_elapsed, 1),
                        "failed_at": datetime.now(timezone.utc).isoformat()
                    }
                    status["failed"] = sum(1 for s in status["sets"].values() if s.get("status") == "FAILED")

        if eval_dir:
            eval_results.append({
                "set_id": set_id,
                "passed": success,
                "duration_s": last_elapsed,
                "error": None if success else last_msg,
                "session_metrics_path": os.path.join(eval_session_dir, "session_metrics.json"),
            })
        else:
            status["in_progress"] = None
            save_status(status)

    if eval_dir:
        provenance = {
            "git_sha": get_git_sha(_WORKSPACE_DIR),
            "models": resolve_overlord_models(
                provider=args.provider,
                planner_model=args.thinking_model,
                builder_model=args.model,
                vision_model=args.vision_model,
                fast_model=args.fast_model,
            ),
            "tier": args.tier or args.category or "custom",
            "paired_runs": 1,
        }
        report = aggregate_overlord_eval_report(eval_dir, eval_results, provenance)
        print(f"\n📊 Eval Report JSON: {os.path.join(eval_dir, 'eval_report.json')}")
        print(f"📊 Eval Report MD:   {os.path.join(eval_dir, 'eval_report.md')} (Passed: {report['metrics']['passed']}/{report['metrics']['total']})")

    total_elapsed = time.time() - total_start
    print("\n════════════════════════════════════════════════════════════════════════════════")
    print(f"  🎉 BATCH RUN COMPLETED in {total_elapsed/60:.1f} minutes")
    print(f"  Total Sets: {len(valid_queue)}")
    if eval_dir:
        metrics = report["metrics"]
        print(f"  Passed:     {metrics['passed']}")
        print(f"  Failed:     {metrics['failed']}")
        print(f"  Scorecard:  {os.path.join(eval_dir, 'eval_report.md')}")
    else:
        print(f"  Completed:  {status.get('completed', 0)}")
        print(f"  Skipped:    {status.get('skipped', 0)}")
        print(f"  Failed:     {status.get('failed', 0)}")
        print(f"  Status log: {_STATUS_PATH}")
    print("════════════════════════════════════════════════════════════════════════════════")


if __name__ == "__main__":
    main()
