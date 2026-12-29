#!/usr/bin/env python3
"""
diagnose_movie_run.py
=====================

Deterministic, zero-cost diagnostic inspector for a Shots movie production directory
(`output/<movie_id>`). Checks structured JSON manifests and per-shot artifacts to
pinpoint which pipeline boundary broke before proposing any code fixes.

Usage:
    python3 .agents/skills/shots-debugging/scripts/diagnose_movie_run.py <movie_id_or_dir> [--shot <shot_id>]
"""

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional


def _normalize_shot_id(raw: str) -> str:
    """Normalize '34', 'shot_34', 'shot_034' -> 'shot_034'."""
    m = re.match(r"^(?:shot_?)?(\d+)$", str(raw).strip(), re.IGNORECASE)
    if m:
        return f"shot_{int(m.group(1)):03d}"
    return str(raw).strip()


def _load_json(path: Path) -> Optional[Any]:
    if not path.is_file():
        return None
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        print(f"  [ERROR] Failed to parse JSON {path}: {exc}")
        return None


def _file_sha256(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_movie_dir(target: str) -> Path:
    cand = Path(target)
    if cand.is_dir():
        if cand.name == "director" and (cand / "director_sequence.json").exists():
            return cand.parent
        return cand
    out_cand = Path("output") / target
    if out_cand.is_dir():
        return out_cand
    raise FileNotFoundError(f"Could not resolve movie directory from '{target}' (checked '{cand}' and '{out_cand}')")


def diagnose(movie_dir: Path, target_shot: Optional[str] = None) -> int:
    findings: list[str] = []
    warnings: list[str] = []

    director_dir = movie_dir / "director"
    active_dir = director_dir if director_dir.is_dir() else movie_dir

    print(f"=== Shots Run Diagnostic: {movie_dir} ===")
    print(f"Active pipeline dir: {active_dir}\n")

    # 1. Check Director Sequence & Continuity State
    seq_path = active_dir / "director_sequence.json"
    seq = _load_json(seq_path)
    cont_path = active_dir / "continuity_state.json"
    cont = _load_json(cont_path)

    seq_shots: list[dict[str, Any]] = []
    if seq is None:
        warnings.append(f"Missing {seq_path.relative_to(movie_dir)} (Phase 1 'shotlist' may not have run)")
    else:
        for scene in seq.get("scenes", []):
            seq_shots.extend(scene.get("shots", []))
        if not seq_shots and isinstance(seq.get("shots"), list):
            seq_shots = seq["shots"]
        print(f"[Phase 1: Shotlist] Found {len(seq_shots)} shots in director_sequence.json")
        if cont is not None:
            beats = cont if isinstance(cont, list) else cont.get("beats", [])
            print(f"[Phase 1: Continuity] Found {len(beats)} beats in continuity_state.json")

    # 2. Check Setup QA Report (Phase 2)
    setup_qa_path = active_dir / "setup_qa_report.json"
    setup_qa = _load_json(setup_qa_path)
    if setup_qa is not None:
        qa_shots = setup_qa.get("shots", [])
        failed_setup = [
            s for s in qa_shots
            if str(s.get("status") or "PASS").upper() not in ("PASS", "REMEDIATED")
            or not all((s.get("checks") or {}).values())
            or s.get("errors")
            or s.get("issues")
        ]
        print(f"[Phase 2: Blender Setup QA] {len(qa_shots)} shots inspected, {len(failed_setup)} flagged")
        for s in failed_setup:
            sid = s.get("shot_id", "?")
            if target_shot and _normalize_shot_id(sid) != _normalize_shot_id(target_shot):
                continue
            failed_checks = [k for k, v in (s.get("checks") or {}).items() if not v]
            notes = list(s.get("issues") or []) + list(s.get("errors") or []) + list(s.get("remediation_notes") or []) + list(s.get("warnings") or [])
            warnings.append(f"[Setup QA: {sid}] status={s.get('status')} failed_checks={failed_checks} notes={notes}")

    # 3. Check 1-to-1 Synchronization between director_sequence.json and render_manifest.json
    manifest_path = active_dir / "render_manifest.json"
    manifest = _load_json(manifest_path)
    manifest_shots: list[dict[str, Any]] = []
    if manifest is not None:
        manifest_shots = manifest.get("shots", [])
        print(f"[Phase 3: Render Manifest] Found {len(manifest_shots)} shots in render_manifest.json")

        if seq_shots and manifest_shots:
            seq_ids = [s.get("shot_id") for s in seq_shots]
            man_ids = [s.get("shot_id") for s in manifest_shots]
            if seq_ids != man_ids:
                findings.append(
                    f"1-TO-1 MANIFEST DESYNC: director_sequence.json ({len(seq_ids)} shots) != "
                    f"render_manifest.json ({len(man_ids)} shots). "
                    f"First mismatch: seq={seq_ids[:5]} vs manifest={man_ids[:5]}"
                )

            man_by_id = {s.get("shot_id"): s for s in manifest_shots}
            for s in seq_shots:
                sid = s.get("shot_id", "")
                if target_shot and _normalize_shot_id(sid) != _normalize_shot_id(target_shot):
                    continue
                m = man_by_id.get(sid)
                if not m:
                    findings.append(f"[{sid}] Present in director_sequence.json but missing from render_manifest.json")
                    continue

                # Rule: Single-frame static shots (end_frame is None/null) MUST have camera_movement == 'static'
                end_frame = m.get("end_frame") or m.get("beauty_end_path")
                cam_move = s.get("camera_movement") or (s.get("camera") or {}).get("motion")
                if not end_frame and cam_move and str(cam_move).lower() not in ("static", "none", "locked"):
                    findings.append(
                        f"[{sid}] STATIC CAMERA MISMATCH: Render has no end_frame (static), "
                        f"but director_sequence camera_movement='{cam_move}'. "
                        f"Diffusion models will synthesize artificial camera push/warp."
                    )

    # 4. Inspect Per-Shot Directory Artifacts (Phases 3, 5, 6)
    shots_dir = active_dir / "shots"
    if shots_dir.is_dir():
        shot_dirs = sorted([d for d in shots_dir.iterdir() if d.is_dir()])
        seq_by_id = {s.get("shot_id"): s for s in seq_shots}

        for sdir in shot_dirs:
            sid = sdir.name
            if target_shot and _normalize_shot_id(sid) != _normalize_shot_id(target_shot):
                continue

            s_spec = seq_by_id.get(sid, {})
            shot_type = str(s_spec.get("shot_type", "")).upper()

            beauty = sdir / "beauty.png"
            depth = sdir / "depth.png"
            id_pass = sdir / "id_pass.png"
            meta_path = sdir / "metadata.json"
            styled = sdir / "styled_base.png"
            qa_path = sdir / "turns" / "qa_report.json"

            if not beauty.is_file():
                findings.append(f"[{sid}] Missing beauty.png in {sdir}")
            if not depth.is_file():
                warnings.append(f"[{sid}] Missing depth.png in {sdir}")
            if not id_pass.is_file() and shot_type != "INSERT":
                warnings.append(f"[{sid}] Missing id_pass.png in {sdir}")

            meta = _load_json(meta_path)
            if meta is not None:
                chars_in_frame = meta.get("characters_in_frame", [])
                if shot_type == "INSERT" and chars_in_frame and not s_spec.get("interacting_character"):
                    warnings.append(
                        f"[{sid}] Pure INSERT shot has characters_in_frame={chars_in_frame}. "
                        f"Verify background mannequins were culled if no limb interaction is intended."
                    )

            if styled.is_file() and beauty.is_file():
                if styled.stat().st_size == beauty.stat().st_size and _file_sha256(styled) == _file_sha256(beauty):
                    findings.append(
                        f"[{sid}] UNSTYLED MANNEQUIN SHOT: styled_base.png is byte-identical to raw beauty.png!"
                    )

            qa = _load_json(qa_path)
            if qa is not None:
                if qa.get("passed") is False or qa.get("overallPassed") is False:
                    reason = qa.get("defects") or qa.get("summary") or qa.get("reasons") or qa.get("repairPromptDelta")
                    findings.append(f"[{sid}] Visual QA Gate failed in turns/qa_report.json: {reason}")

    # 5. Check Greenlight Governance Gates (if present)
    gates_path = movie_dir / "gates.json"
    gates = _load_json(gates_path)
    if isinstance(gates, list):
        failed_gates = [g for g in gates if g.get("status") in ("failed", "blocked", "error")]
        for fg in failed_gates:
            findings.append(f"[Governance Gate] {fg.get('gate') or fg.get('phase')}: {fg.get('message') or fg}")

    print("\n=== Diagnostic Summary ===")
    if warnings:
        print(f"\nWarnings ({len(warnings)}):")
        for w in warnings:
            print(f"  ⚠️  {w}")

    if findings:
        print(f"\nCritical Findings ({len(findings)}):")
        for f in findings:
            print(f"  ❌ {f}")
        return 1

    print("\n✅ No critical cross-phase manifest or artifact corruption detected.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnose a Shots movie run directory.")
    parser.add_argument("target", help="Movie UUID or path to output/<movie_id>")
    parser.add_argument("--shot", default=None, help="Optional shot ID filter (e.g. shot_001 or 1)")
    args = parser.parse_args()

    try:
        movie_dir = _resolve_movie_dir(args.target)
    except FileNotFoundError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        sys.exit(2)

    sys.exit(diagnose(movie_dir, args.shot))


if __name__ == "__main__":
    main()
