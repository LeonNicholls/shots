"""Idempotent headless-Blender metadata audit for blender/assets/asset_catalog.json.

Imports each GLB asset into an empty Blender scene (read-only on .glb files) and
backfills exact world-space AABB `dimensions_m`, `bottom_z_offset`, `top_surface_z`,
`pivot_xy_offset`, `front_axis`, and `directional` in `asset_catalog.json`.

Usage:
    blender -b --factory-startup -P normalize_catalog_metadata.py -- blender/assets/asset_catalog.json
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

import bpy
import mathutils

_DIRECTIONAL_CATEGORIES = {
    "seating",
    "table",
    "storage",
    "bed",
    "electronics",
    "vehicle",
    "lighting",
}
_DIRECTIONAL_TAG_HINTS = {
    "chair",
    "sofa",
    "couch",
    "bench",
    "stool",
    "desk",
    "cabinet",
    "bookshelf",
    "shelf",
    "credenza",
    "monitor",
    "tv",
    "computer",
    "mirror",
    "door",
    "window",
    "fridge",
    "refrigerator",
    "stove",
    "sink",
    "bed",
    "toilet",
    "piano",
    "trolley",
    "cart",
}


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _measure_glb(glb_path: str) -> dict | None:
    _clear_scene()
    try:
        bpy.ops.import_scene.gltf(filepath=glb_path)
    except Exception as exc:
        print(f"[CatalogNorm] WARN: failed to import {os.path.basename(glb_path)}: {exc}")
        return None

    bpy.context.view_layer.update()
    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH"]
    if not mesh_objs:
        return None

    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")
    for obj in mesh_objs:
        for corner in obj.bound_box:
            pt = obj.matrix_world @ mathutils.Vector(corner)
            min_x = min(min_x, pt.x)
            min_y = min(min_y, pt.y)
            min_z = min(min_z, pt.z)
            max_x = max(max_x, pt.x)
            max_y = max(max_y, pt.y)
            max_z = max(max_z, pt.z)

    if min_x == float("inf"):
        return None

    w = round(float(max_x - min_x), 4)
    d = round(float(max_y - min_y), 4)
    h = round(float(max_z - min_z), 4)
    cx = round(float((min_x + max_x) * 0.5), 4)
    cy = round(float((min_y + max_y) * 0.5), 4)
    return {
        "dimensions_m": [w, d, h],
        "bottom_z_offset": round(float(min_z), 4),
        "top_surface_z": round(float(max_z), 4),
        "pivot_xy_offset": [cx, cy],
    }


def _is_directional(entry: dict) -> bool:
    if "directional" in entry:
        return bool(entry["directional"])
    cat = str(entry.get("category") or "").strip().lower()
    if cat in _DIRECTIONAL_CATEGORIES:
        return True
    tags = {str(t).strip().lower() for t in (entry.get("tags") or [])}
    fn = str(entry.get("filename") or "").lower()
    return bool(tags & _DIRECTIONAL_TAG_HINTS) or any(h in fn for h in _DIRECTIONAL_TAG_HINTS)


def enrich_catalog(catalog_path: str) -> dict:
    abs_catalog = os.path.abspath(catalog_path)
    assets_dir = os.path.dirname(abs_catalog)
    with open(abs_catalog, "r", encoding="utf-8") as f:
        data = json.load(f)

    assets = data.get("assets", [])
    measured = 0
    missing = 0
    failed = 0

    for entry in assets:
        fn = entry.get("filename")
        if not fn:
            continue
        glb_path = os.path.join(assets_dir, fn)
        if os.path.isfile(glb_path):
            stats = _measure_glb(glb_path)
            if stats is not None:
                entry["dimensions_m"] = stats["dimensions_m"]
                entry["bottom_z_offset"] = stats["bottom_z_offset"]
                entry["top_surface_z"] = stats["top_surface_z"]
                entry["pivot_xy_offset"] = stats["pivot_xy_offset"]
                measured += 1
            else:
                failed += 1
                entry.setdefault("bottom_z_offset", 0.0)
                dims = entry.get("dimensions_m") or [0.5, 0.5, 0.5]
                entry.setdefault("top_surface_z", round(float(dims[2]), 4) if len(dims) >= 3 else 0.5)
                entry.setdefault("pivot_xy_offset", [0.0, 0.0])
        else:
            missing += 1
            entry.setdefault("bottom_z_offset", 0.0)
            dims = entry.get("dimensions_m") or [0.5, 0.5, 0.5]
            entry.setdefault("top_surface_z", round(float(dims[2]), 4) if len(dims) >= 3 else 0.5)
            entry.setdefault("pivot_xy_offset", [0.0, 0.0])

        directional = _is_directional(entry)
        entry["directional"] = directional
        if not entry.get("front_axis"):
            entry["front_axis"] = "-Y"

    fd, tmp_path = tempfile.mkstemp(prefix=".asset_catalog_", suffix=".json", dir=assets_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tf:
            json.dump(data, tf, indent=2)
            tf.write("\n")
        os.replace(tmp_path, abs_catalog)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise

    summary = {"total": len(assets), "measured": measured, "missing": missing, "failed": failed}
    print(f"[CatalogNorm] Complete: {json.dumps(summary)}")
    return summary


def main() -> None:
    argv = sys.argv
    extra = argv[argv.index("--") + 1 :] if "--" in argv else []
    catalog_path = extra[0] if extra else os.path.abspath("blender/assets/asset_catalog.json")
    enrich_catalog(catalog_path)


if __name__ == "__main__":
    main()
