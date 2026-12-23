"""Parallel shot-triage and repair workflow for Shots Director runs.

Invoke via `run_workflow`:
    ScriptPath: ".agents/skills/director-producer/workflows/repair_failed_shots.py"
    Args: {"movie_id": "<movie_id>", "output_dir": "./output"}
"""

import json
import subprocess

movie_id = args.get("movie_id")
if not movie_id:
    raise ValueError("Args['movie_id'] is required.")
output_dir = args.get("output_dir", "./output")

phase("Inspect Status")
status_proc = subprocess.run(
    [
        "npx",
        "tsx",
        "src/cli.ts",
        "director",
        "status",
        "--movie-id",
        movie_id,
        "-o",
        output_dir,
        "--json",
    ],
    capture_output=True,
    text=True,
)
if not status_proc.stdout.strip():
    raise RuntimeError(f"director status returned empty stdout: {status_proc.stderr}")

status_payload = json.loads(status_proc.stdout)
report = status_payload.get("data") or {}
failed_set = set(report.get("failed_shots") or [])
stale_set = set(report.get("stale_shots") or [])
target_shots = sorted(failed_set | stale_set)
shots_by_id = {s["shot_id"]: s for s in (report.get("shots") or [])}

log(f"Movie {movie_id}: {len(failed_set)} failed, {len(stale_set)} stale, {len(target_shots)} to repair")

if target_shots:
    phase("Parallel Shot Repair")
    repair_schema = {
        "type": "object",
        "properties": {
            "shot_id": {"type": "string"},
            "action_taken": {"type": "string"},
            "repaired": {"type": "boolean"},
        },
        "required": ["shot_id", "action_taken", "repaired"],
    }

    def build_repair_prompt(sid: str) -> str:
        s_info = json.dumps(shots_by_id.get(sid, {}), indent=2)
        return f"""Repair shot {sid} for movie '{movie_id}' (output dir: '{output_dir}').

Current status snapshot:
{s_info}

Rules:
1. Diagnose root cause first:
   - If setup_qa_status == 'fail' or beauty.png has framing/occlusion issues: inspect beauty.png and setup_qa_report.json, then use `director adjust-camera --movie-id {movie_id} --shot {sid} ... --re-render --json` or `director patch-shot --movie-id {movie_id} --shot {sid} ... --json`.
   - If static render has non-static camera_movement: fix via `director patch-shot --movie-id {movie_id} --shot {sid} --camera-movement static --json`.
   - If style is stale or style_qa_passed == false: run `director style --movie-id {movie_id} --shot {sid} --skip-assets --skip-location-ref --force-render --json`.
   - If video is stale: run `director video --movie-id {movie_id} --shot {sid} --json`.
   - If audio needs sync/VC: run `director audio --movie-id {movie_id} --shot {sid} --json`.
2. NEVER run `director assemble` without `--no-assemble-movie` inside this parallel worker, and NEVER edit `director_sequence.json` or `render_manifest.json` manually (always use `patch-shot` / `adjust-camera` / stage CLIs).
3. Return structured JSON via `finish`."""

    results = await parallel(
        target_shots,
        lambda sid: agent(
            build_repair_prompt(sid),
            schema=repair_schema,
            role=f"Repair {sid}",
        ),
    )
    for res in results:
        log(f"Repaired {res['shot_id']}: repaired={res['repaired']} -> {res['action_taken']}")

phase("Final Assemble & Verify")
assemble_proc = subprocess.run(
    [
        "npx",
        "tsx",
        "src/cli.ts",
        "director",
        "assemble",
        "--movie-id",
        movie_id,
        "-o",
        output_dir,
        "--json",
    ],
    capture_output=True,
    text=True,
)
log(f"Assemble exit={assemble_proc.returncode}: {assemble_proc.stdout.strip()}")

final_status = subprocess.run(
    [
        "npx",
        "tsx",
        "src/cli.ts",
        "director",
        "status",
        "--movie-id",
        movie_id,
        "-o",
        output_dir,
        "--json",
    ],
    capture_output=True,
    text=True,
)
log(final_status.stdout.strip())
