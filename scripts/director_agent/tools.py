"""Typed Python tool wrappers around the atomic Shots Director CLI primitives."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Optional

ALLOWED_DIRECTOR_STAGES = (
    "shotlist",
    "setup",
    "render",
    "prune",
    "storyboard",
    "assets",
    "location-ref",
    "style",
    "video",
    "audio",
    "assemble",
    "motion",
    "edit",
    "edl",
)

LLM_PROVIDER_STAGES = {
    "shotlist",
    "style",
    "assets",
    "location-ref",
    "motion",
    "video",
    "audio",
}

_UNSAFE_ARG_RE = re.compile(r"[;&|`$\n\r><]")


def validate_stage_name(stage: str) -> str:
    clean = str(stage or "").strip().lower()
    if clean not in ALLOWED_DIRECTOR_STAGES:
        raise ValueError(
            f"Unsupported director stage '{stage}'. Allowed stages: {', '.join(ALLOWED_DIRECTOR_STAGES)}"
        )
    return clean


def validate_extra_flags(extra_flags: list[str] | None) -> list[str]:
    if not extra_flags:
        return []
    cleaned: list[str] = []
    for flag in extra_flags:
        s = str(flag)
        if _UNSAFE_ARG_RE.search(s):
            raise ValueError(f"Rejected unsafe flag containing shell metacharacters: {s!r}")
        cleaned.append(s)
    return cleaned


def create_director_tools(
    movie_id: str,
    output_dir: str = "./output",
    workspace_dir: str | Path | None = None,
    dry_run: bool = False,
    provider: Optional[str] = None,
):
    """Factory returning typed tool functions bound to a movie production."""
    root = Path(workspace_dir).resolve() if workspace_dir else Path(__file__).resolve().parents[2]
    out_path = Path(output_dir)
    if not out_path.is_absolute():
        out_path = (root / out_path).resolve()
    director_dir = (out_path / movie_id / "director").resolve()

    def _run_cli(cmd: list[str], *, mutating: bool = True, timeout: int = 1800) -> str:
        if dry_run and mutating:
            return json.dumps({"dry_run": True, "command": cmd}, indent=2)
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return json.dumps(
                {"ok": False, "error": f"Command timed out after {timeout}s", "command": cmd}
            )
        stdout = (proc.stdout or "").strip()
        if stdout:
            try:
                parsed = json.loads(stdout)
                return json.dumps(parsed, indent=2)
            except json.JSONDecodeError:
                pass
        return json.dumps(
            {
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
                "stdout": stdout,
                "stderr": (proc.stderr or "").strip(),
            },
            indent=2,
        )

    def director_status(shot_id: Optional[str] = None) -> str:
        """Inspects director production status, 1-to-1 sync, QA reports, and artifact freshness.

        Args:
            shot_id: Optional shot ID filter (e.g. 'shot_003').
        """
        cmd = [
            "npx", "tsx", "src/cli.ts", "director", "status",
            "--movie-id", movie_id, "-o", str(output_dir), "--json",
        ]
        if shot_id:
            cmd.extend(["--shot", shot_id])
        return _run_cli(cmd, mutating=False, timeout=60)

    def director_patch_shot(
        shot_id: str,
        shot_type: Optional[str] = None,
        camera: Optional[str] = None,
        camera_movement: Optional[str] = None,
        lens_mm: Optional[float] = None,
        angle: Optional[str] = None,
        priority: Optional[str] = None,
        duration: Optional[float] = None,
        dialogue_off_screen: Optional[bool] = None,
        invalidate_downstream: bool = True,
    ) -> str:
        """Safely mutates a single shot's metadata across director_sequence.json and render_manifest.json.

        Args:
            shot_id: Target shot ID (e.g. 'shot_003').
            shot_type: New shot type (WS, MCU, CU, OTS, INSERT).
            camera: Rebind camera_name in render_manifest.json.
            camera_movement: New camera movement (e.g. 'static').
            lens_mm: Focal length in mm.
            angle: Camera angle ('low', 'eye_level', 'high', 'overhead', 'dutch').
            priority: Director priority ('must', 'should', 'could').
            duration: Target duration in seconds.
            dialogue_off_screen: True for off-screen V.O./O.S., False for on-screen.
            invalidate_downstream: Clear stale styled/video/assembled pointers on framing changes.
        """
        cmd = [
            "npx", "tsx", "src/cli.ts", "director", "patch-shot",
            "--movie-id", movie_id, "--shot", shot_id, "-o", str(output_dir), "--json",
        ]
        if shot_type is not None:
            cmd.extend(["--shot-type", shot_type])
        if camera is not None:
            cmd.extend(["--camera", camera])
        if camera_movement is not None:
            cmd.extend(["--camera-movement", camera_movement])
        if lens_mm is not None:
            cmd.extend(["--lens-mm", str(lens_mm)])
        if angle is not None:
            cmd.extend(["--angle", angle])
        if priority is not None:
            cmd.extend(["--priority", priority])
        if duration is not None:
            cmd.extend(["--duration", str(duration)])
        if dialogue_off_screen is not None:
            cmd.extend(["--dialogue-off-screen", "true" if dialogue_off_screen else "false"])
        if not invalidate_downstream:
            cmd.append("--no-invalidate")
        return _run_cli(cmd, mutating=True, timeout=60)

    def director_adjust_camera(
        shot_id: str,
        offset_local: Optional[str] = None,
        offset_world: Optional[str] = None,
        set_location: Optional[str] = None,
        lens_mm: Optional[float] = None,
        aim_actor: Optional[str] = None,
        aim_point: Optional[str] = None,
        aim_offset: Optional[str] = None,
        bind_camera: Optional[str] = None,
        scope: str = "shot",
        re_render: bool = True,
    ) -> str:
        """Atomically nudges, re-aims, re-lenses, or rebinds a shot camera in the staged .blend file.

        Args:
            shot_id: Target shot ID (e.g. 'shot_003').
            offset_local: Camera-local meters 'right,up,forward' (+forward moves closer).
            offset_world: World-space delta 'dx,dy,dz' in meters.
            set_location: Absolute world location 'x,y,z'.
            lens_mm: Focal length in mm.
            aim_actor: Aim camera at character ID's evaluated eye height.
            aim_point: Aim camera at world point 'x,y,z'.
            aim_offset: Shift look-at target by world 'dx,dy,dz'.
            bind_camera: Rebind marker to an existing camera in the .blend.
            scope: 'shot' (clone shared camera, default) or 'camera' (mutate shared).
            re_render: Immediately re-render beauty/depth/id_pass with --force-render.
        """
        cmd = [
            "npx", "tsx", "src/cli.ts", "director", "adjust-camera",
            "--movie-id", movie_id, "--shot", shot_id, "-o", str(output_dir),
            "--scope", scope, "--json",
        ]
        if offset_local is not None:
            cmd.extend(["--offset-local", offset_local])
        if offset_world is not None:
            cmd.extend(["--offset-world", offset_world])
        if set_location is not None:
            cmd.extend(["--set-location", set_location])
        if lens_mm is not None:
            cmd.extend(["--lens-mm", str(lens_mm)])
        if aim_actor is not None:
            cmd.extend(["--aim-actor", aim_actor])
        if aim_point is not None:
            cmd.extend(["--aim-point", aim_point])
        if aim_offset is not None:
            cmd.extend(["--aim-offset", aim_offset])
        if bind_camera is not None:
            cmd.extend(["--bind-camera", bind_camera])
        if re_render:
            cmd.append("--re-render")
        return _run_cli(cmd, mutating=True, timeout=600)

    def director_run_stage(
        stage: str,
        shot_ids: Optional[str] = None,
        extra_flags: Optional[list[str]] = None,
    ) -> str:
        """Runs an allowlisted atomic director CLI stage with --json output.

        Args:
            stage: One of shotlist, setup, render, prune, storyboard, assets, location-ref, style, video, audio, assemble, motion, edit, edl.
            shot_ids: Optional comma-separated shot ID(s) when stage supports --shot.
            extra_flags: Optional list of safe CLI flags (e.g. ['--skip-assets', '--force-render']).
        """
        clean_stage = validate_stage_name(stage)
        flags = validate_extra_flags(extra_flags)
        cmd = [
            "npx", "tsx", "src/cli.ts", "director", clean_stage,
            "--movie-id", movie_id, "-o", str(output_dir), "--json",
        ]
        if shot_ids:
            cmd.extend(["--shot", shot_ids])
        if (
            provider
            and clean_stage in LLM_PROVIDER_STAGES
            and "--provider" not in flags
        ):
            cmd.extend(["--provider", provider])
        cmd.extend(flags)
        return _run_cli(cmd, mutating=True, timeout=1800)

    def read_shot_artifact_json(relative_path: str) -> str:
        """Safely reads a JSON artifact strictly inside output/<movie_id>/director/.

        Args:
            relative_path: Relative path under director/ (e.g. 'shots/shot_001/turns/qa_report.json' or 'setup_qa_report.json').
        """
        rel = Path(relative_path)
        if rel.is_absolute():
            raise ValueError(f"Absolute paths are not allowed: {relative_path}")
        candidate = (director_dir / rel).resolve()
        if not candidate.is_relative_to(director_dir):
            raise ValueError(
                f"Path traversal blocked: '{relative_path}' escapes '{director_dir}'"
            )
        if not candidate.is_file():
            return json.dumps({"ok": False, "error": f"File not found: {candidate}"})
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
            return json.dumps(data, indent=2)
        except Exception as exc:
            return json.dumps({"ok": False, "error": f"Failed to parse JSON: {exc}"})

    return [
        director_status,
        director_patch_shot,
        director_adjust_camera,
        director_run_stage,
        read_shot_artifact_json,
    ]
