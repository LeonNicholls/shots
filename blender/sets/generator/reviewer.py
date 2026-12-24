"""Deterministic exposure audit & single-checkpoint VLM staging reviewer for Overlord v2."""

from __future__ import annotations

import json
import os
from typing import Any

from blueprint_schema import SetBlueprint, review_verdict_json_schema
from llm_client import LLMResult, run_vision_review

_REVIEW_SYSTEM_PROMPT = """You are the 3D Set Staging Reviewer for a film pre-visualization pipeline.
IMPORTANT CONTEXT:
These Blender renders are **spatial and lighting references** fed into a downstream generative image model (which adds photorealistic textures, clutter, and detail later).
Therefore, DO NOT ask for photorealistic textures, weathering, dust, small decorative clutter, or higher render samples.

Only return status="REVISE" for **macro 3D staging defects**:
1. Missing required architectural features from the SetSpec (doors, windows, alcoves, fireplace, bar counter, partition). NEVER return status="PASS" if a primary architectural feature explicitly listed in SetSpec.walls (such as a fireplace/hearth, bar counter, or alcove) is missing — do NOT assume the downstream image model will invent missing 3D geometry.
2. Missing required primary furniture or mismatched room orientation (e.g., desk facing a wall instead of the door/room, missing seating).
3. Blocked doorways, overlapping/clipped large furniture, or floating hero pieces.
4. Broken lighting mood or severe under/over-exposure (e.g., pitch-black interior when daylight/balanced requested, or blown-out white frame).
5. Severe prop/furniture scale anomalies (e.g., giant tabletop props or miniature furniture), obviously wrong furniture silhouettes for the room type, or unresolved critical warnings in [COMPILE REPORT] (PROP_OVERHANG_WARNING, DESK_CHAIR_FACING_WARNING, VISITOR_SEATING_WARNING, WALKABILITY_WARNING, or primary focal items missing from focal_visibility).

If layout, spatial flow, zone usability, and lighting direction match the SetSpec cleanly, return status="PASS" with an empty patches list.
When returning status="REVISE", emit minimal targeted BlueprintPatch operations in `patches` (`add`, `update`, or `remove` on `room`, `openings`, `architecture_modules`, `placements`, `action_zones`, or `lighting`)."""


def audit_render_exposure(image_paths: list[str]) -> dict[str, Any]:
    """Deterministic PIL luminance/clipping audit over rendered views (no LLM)."""
    from PIL import Image

    per_image: dict[str, dict[str, float]] = {}
    issues: list[str] = []

    for path in image_paths:
        if not path or not os.path.isfile(path):
            issues.append(f"Missing render file: {path}")
            continue
        with Image.open(path) as img:
            gray = img.convert("L")
            # Resize for fast deterministic histogram audit
            small = gray.resize((320, 180))
            pixels = list(small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata())
        total = max(1, len(pixels))
        mean_luma = sum(pixels) / (255.0 * total)
        dark_frac = sum(1 for p in pixels if p < 8) / total
        bright_frac = sum(1 for p in pixels if p > 250) / total
        per_image[os.path.basename(path)] = {
            "mean_luma": round(mean_luma, 4),
            "dark_frac": round(dark_frac, 4),
            "bright_frac": round(bright_frac, 4),
        }
        if mean_luma < 0.035 or dark_frac > 0.92:
            issues.append(f"Render '{os.path.basename(path)}' is severely underexposed (mean_luma={mean_luma:.3f}).")
        elif bright_frac > 0.45:
            issues.append(f"Render '{os.path.basename(path)}' is heavily blown out (bright_frac={bright_frac:.3f}).")

    return {
        "ok": len(issues) == 0,
        "issues": issues,
        "images": per_image,
    }


def _compact_anchor(anchor: Any) -> dict[str, Any]:
    if not isinstance(anchor, dict):
        return {}
    mode = str(anchor.get("mode") or "floor").lower()
    out: dict[str, Any] = {"mode": mode}
    if mode == "wall":
        out["wall"] = anchor.get("wall")
        out["offset_along_m"] = anchor.get("offset_along_m", 0.0)
        gap = anchor.get("gap_from_wall_m", 0.03)
        if isinstance(gap, (int, float)) and abs(float(gap) - 0.03) > 1e-4:
            out["gap_from_wall_m"] = gap
        zf = anchor.get("z_from_floor_m", 0.0)
        if isinstance(zf, (int, float)) and abs(float(zf)) > 1e-4:
            out["z_from_floor_m"] = zf
    elif mode == "floor":
        out["x_m"] = anchor.get("x_m", 0.0)
        out["y_m"] = anchor.get("y_m", 0.0)
        if anchor.get("facing"):
            out["facing"] = anchor.get("facing")
    elif mode == "on_surface":
        out["parent_id"] = anchor.get("parent_id", "")
        out["region"] = anchor.get("region", "center")
        oxy = anchor.get("offset_xy")
        if isinstance(oxy, list) and any(isinstance(v, (int, float)) and abs(float(v)) > 1e-4 for v in oxy):
            out["offset_xy"] = oxy
    elif mode == "relative_to":
        out["target_id"] = anchor.get("target_id", "")
        out["relation"] = anchor.get("relation", "in_front_of")
        out["distance_m"] = anchor.get("distance_m", 0.5)
        lat = anchor.get("lateral_offset_m", 0.0)
        if isinstance(lat, (int, float)) and abs(float(lat)) > 1e-4:
            out["lateral_offset_m"] = lat
    elif mode == "ceiling":
        out["x_m"] = anchor.get("x_m", 0.0)
        out["y_m"] = anchor.get("y_m", 0.0)
        zf = anchor.get("z_from_floor_m", 0.0)
        if isinstance(zf, (int, float)) and abs(float(zf)) > 1e-4:
            out["z_from_floor_m"] = zf
    return out


def _compact_blueprint_for_review(bp_dict: dict[str, Any]) -> dict[str, Any]:
    """Strips redundant AnchorSpec defaults and summarizes clutter for large sets to fit VLM context."""
    room = bp_dict.get("room") or {}
    compact_room: dict[str, Any] = {
        "dimensions_m": room.get("dimensions_m"),
        "ceiling_type": room.get("ceiling_type"),
    }
    if room.get("alcoves"):
        compact_room["alcoves"] = room["alcoves"]
    if room.get("open_walls"):
        compact_room["open_walls"] = room["open_walls"]
    if room.get("wings"):
        compact_room["wings"] = room["wings"]

    openings = []
    for op in bp_dict.get("openings") or []:
        if not isinstance(op, dict):
            continue
        c_op = {
            k: op[k]
            for k in ("id", "kind", "wall", "offset_along_m", "width_m", "height_m")
            if k in op
        }
        if op.get("sill_z_m"):
            c_op["sill_z_m"] = op["sill_z_m"]
        openings.append(c_op)

    arch_mods = []
    for mod in bp_dict.get("architecture_modules") or []:
        if not isinstance(mod, dict):
            continue
        c_mod = {
            k: mod[k]
            for k in ("id", "kind", "wall", "offset_along_m", "x_m", "y_m", "width_m", "depth_m", "height_m", "facing")
            if mod.get(k) is not None and not (k in ("offset_along_m", "x_m", "y_m") and mod.get(k) == 0.0)
        }
        arch_mods.append(c_mod)

    raw_placements = [p for p in (bp_dict.get("placements") or []) if isinstance(p, dict)]
    summarize_surface_clutter = len(raw_placements) > 25
    compact_placements: list[dict[str, Any]] = []
    for p in raw_placements:
        anchor = p.get("anchor") or {}
        role = str(p.get("role") or "")
        if summarize_surface_clutter and anchor.get("mode") == "on_surface" and role in ("hero_prop", "dynamic_prop", "decor"):
            compact_placements.append(
                {
                    "id": p.get("id"),
                    "label": p.get("label"),
                    "on": anchor.get("parent_id", ""),
                }
            )
            continue
        cp: dict[str, Any] = {
            "id": p.get("id"),
            "label": p.get("label"),
            "role": role,
            "anchor": _compact_anchor(anchor),
        }
        if p.get("asset_id"):
            cp["asset_id"] = p["asset_id"]
        if p.get("target_dims_m"):
            cp["target_dims_m"] = p["target_dims_m"]
        elif p.get("proxy_dims_m"):
            cp["proxy_dims_m"] = p["proxy_dims_m"]
        compact_placements.append(cp)

    compact_zones: list[dict[str, Any]] = []
    for z in bp_dict.get("action_zones") or []:
        if not isinstance(z, dict):
            continue
        cz: dict[str, Any] = {
            "id": z.get("id"),
            "posture": z.get("posture"),
            "facing": z.get("facing"),
            "anchor": _compact_anchor(z.get("anchor") or {}),
        }
        if z.get("chair_id"):
            cz["chair_id"] = z["chair_id"]
        if z.get("surface_id"):
            cz["surface_id"] = z["surface_id"]
        compact_zones.append(cz)

    lighting = bp_dict.get("lighting") or {}
    compact_lighting = {
        k: lighting[k]
        for k in ("preset", "time_of_day", "contrast_ratio", "key_direction")
        if k in lighting
    }
    if lighting.get("practicals"):
        compact_lighting["practicals_count"] = len(lighting["practicals"])

    out: dict[str, Any] = {
        "set_id": bp_dict.get("set_id"),
        "room": compact_room,
        "openings": openings,
        "placements": compact_placements,
        "action_zones": compact_zones,
        "lighting": compact_lighting,
    }
    if arch_mods:
        out["architecture_modules"] = arch_mods
    return out


def review_rendered_set(
    set_spec: dict[str, Any],
    blueprint: SetBlueprint,
    render_paths: list[str],
    compile_report: dict[str, Any],
    *,
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    session_id: str | None = None,
) -> tuple[dict[str, Any], LLMResult | None]:
    """Runs the single VLM staging review checkpoint over master + plan renders."""
    valid_imgs = [p for p in render_paths if p and os.path.isfile(p)]
    if not valid_imgs:
        return {
            "status": "PASS",
            "summary": "No rendered images available for VLM review.",
            "issues": [],
            "patches": [],
        }, None

    spec_summary = {
        "set_id": set_spec.get("set_id") or blueprint.set_id,
        "slug": set_spec.get("slug", ""),
        "dimensions_m": blueprint.room.dimensions_m,
        "walls": set_spec.get("walls", {}),
        "zones": [
            {"id": z.get("id"), "posture": z.get("posture"), "facing": z.get("facing"), "wall": z.get("wall")}
            for z in (set_spec.get("zones") or [])
            if isinstance(z, dict)
        ],
        "hero_props": set_spec.get("hero_props", []),
    }
    zone_vis = compile_report.get("zone_visibility") or {}
    low_vis_zones = {
        zid: cams
        for zid, cams in zone_vis.items()
        if not isinstance(cams, list) or len(cams) < 2
    }
    compile_summary: dict[str, Any] = {
        "warnings": compile_report.get("warnings", []),
        "visible_zones": len(zone_vis) - len(low_vis_zones),
    }
    if low_vis_zones:
        compile_summary["partial_or_hidden_zones"] = low_vis_zones
    focal_vis = compile_report.get("focal_visibility") or {}
    hidden_focals = [
        fid for fid, cams in focal_vis.items()
        if not isinstance(cams, list) or len(cams) == 0
    ]
    if hidden_focals:
        compile_summary["hidden_focals"] = hidden_focals
    compact_bp = _compact_blueprint_for_review(blueprint.to_dict())
    user_prompt = (
        "Review the attached renders (CAM_master_wide, CAM_master_reverse, and CAM_plan_topdown) "
        "against the SetSpec and current SetBlueprint.\n\n"
        f"[SETSPEC SUMMARY]\n{json.dumps(spec_summary, separators=(',', ':'))}\n\n"
        f"[COMPILE REPORT]\n{json.dumps(compile_summary, separators=(',', ':'))}\n\n"
        f"[CURRENT BLUEPRINT]\n{json.dumps(compact_bp, separators=(',', ':'))}"
    )

    res = run_vision_review(
        _REVIEW_SYSTEM_PROMPT,
        user_prompt,
        valid_imgs,
        review_verdict_json_schema(),
        provider=provider,
        model=model,
        api_key=api_key,
        session_id=session_id,
    )
    verdict = dict(res.data)
    verdict.setdefault("status", "PASS")
    verdict.setdefault("summary", "")
    verdict.setdefault("issues", [])
    verdict.setdefault("patches", [])
    return verdict, res
