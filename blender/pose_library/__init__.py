"""Blender neutral pose library package (pure Python stdlib + lazy bpy imports).

Provides catalog loading, pose preset lookup, compatibility validation, and
Blender runtime helpers (`apply_pose_by_id`, `restore_baseline_pose`, etc.).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

POSE_LIBRARY_DIR = Path(__file__).resolve().parent
PRESETS_DIR = POSE_LIBRARY_DIR / "presets"
CATALOG_PATH = POSE_LIBRARY_DIR / "pose_catalog.json"

_CATALOG_CACHE: dict[str, Any] | None = None


def load_pose_catalog(force_reload: bool = False) -> dict[str, Any] | None:
    """Load `pose_catalog.json` (returns None if not built)."""
    global _CATALOG_CACHE
    if _CATALOG_CACHE is not None and not force_reload:
        return _CATALOG_CACHE
    if not CATALOG_PATH.is_file():
        return None
    _CATALOG_CACHE = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return _CATALOG_CACHE


def list_available_pose_ids(include_rejected: bool = False) -> list[str]:
    """Return sorted pose IDs present in the catalog (excluding rejected by default)."""
    catalog = load_pose_catalog()
    if not catalog:
        return []
    out = []
    for entry in catalog.get("poses", []):
        if not include_rejected and entry.get("qa_status") == "rejected":
            continue
        pid = entry.get("pose_id")
        if pid:
            out.append(str(pid))
    return sorted(out)


def resolve_pose_preset_path(pose_id: str) -> Path | None:
    """Resolve `pose_id` to its JSON preset path under `presets/` if it exists."""
    clean = str(pose_id or "").strip()
    if not clean or "/" in clean or "\\" in clean or ".." in clean:
        return None
    cand = PRESETS_DIR / f"{clean}.json"
    return cand if cand.is_file() else None


def load_pose_preset(path_or_id: str | Path) -> dict[str, Any]:
    """Load a pose preset dict given either a `pose_id` or a JSON file path."""
    if isinstance(path_or_id, Path):
        p = path_or_id
    else:
        maybe_path = Path(path_or_id)
        if maybe_path.is_file():
            p = maybe_path
        else:
            resolved = resolve_pose_preset_path(path_or_id)
            if resolved is None:
                raise FileNotFoundError(f"Pose preset not found: {path_or_id}")
            p = resolved
    return json.loads(p.read_text(encoding="utf-8"))


def is_pose_compatible(preset: dict[str, Any], rig_posture: str) -> bool:
    """Return True if `preset` can safely apply to a rig with normalized `rig_posture`."""
    layer = str(preset.get("layer") or "full_body").lower()
    base = str(preset.get("base_posture") or "standing").lower()
    posture = str(rig_posture or "standing").lower().strip()
    if posture in ("sitting", "seated", "sit", "seat", "seated_at_table"):
        norm = "sitting"
    else:
        norm = "standing"
    if layer == "upper_body":
        return True
    if base == "sitting":
        return norm == "sitting"
    return norm == "standing"


def _applier():
    from . import pose_applier

    return pose_applier


def apply_pose_preset(
    arm_obj: Any,
    preset: dict[str, Any],
    frame: int | None = None,
    layer: str = "auto",
    respect_head_aim: bool = False,
    respect_hand_hold: bool = False,
) -> None:
    _applier().apply_pose_preset(
        arm_obj,
        preset,
        frame=frame,
        layer=layer,
        respect_head_aim=respect_head_aim,
        respect_hand_hold=respect_hand_hold,
    )


def apply_pose_by_id(
    arm_obj: Any,
    pose_id: str,
    frame: int | None = None,
    layer: str = "auto",
    respect_head_aim: bool = False,
    respect_hand_hold: bool = False,
) -> dict[str, Any]:
    preset = load_pose_preset(pose_id)
    apply_pose_preset(
        arm_obj,
        preset,
        frame=frame,
        layer=layer,
        respect_head_aim=respect_head_aim,
        respect_hand_hold=respect_hand_hold,
    )
    return preset


def capture_baseline_pose(arm_obj: Any) -> dict[str, Any]:
    return _applier().capture_baseline_pose(arm_obj)


def restore_baseline_pose(
    arm_obj: Any,
    layer: str = "full_body",
    frame: int | None = None,
    respect_head_aim: bool = False,
    respect_hand_hold: bool = False,
) -> None:
    _applier().restore_baseline_pose(
        arm_obj,
        layer=layer,
        frame=frame,
        respect_head_aim=respect_head_aim,
        respect_hand_hold=respect_hand_hold,
    )


__all__ = [
    "POSE_LIBRARY_DIR",
    "PRESETS_DIR",
    "CATALOG_PATH",
    "load_pose_catalog",
    "list_available_pose_ids",
    "resolve_pose_preset_path",
    "load_pose_preset",
    "is_pose_compatible",
    "apply_pose_preset",
    "apply_pose_by_id",
    "capture_baseline_pose",
    "restore_baseline_pose",
]
