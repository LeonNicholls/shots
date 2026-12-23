"""
set_engine.py
=============

Interprets a SetSpec JSON dict and builds a standing set by calling the
existing asset_dsl primitives. This is the declarative alternative to
writing a Python builder function — for simple rectangular-room sets
where the geometry is walls, floor, ceiling, furniture, lights, and zones.

Usage (inside Blender):

    from set_engine import build_set_from_spec, build_set_from_json
    build_set_from_json("standing_sets/specs/hotel_room.json")

The engine validates the spec before building and raises ValueError if
the spec is invalid.
"""

import json
import os
import sys

# Ensure blender directory is in sys.path
_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from set_spec_schema import validate_set_spec
from registry import STANDING_SET_BUILDERS


def build_set_from_spec(spec: dict) -> None:
    """Validate and build a standing set from a SetSpec dict.

    Calls asset_dsl primitives (box, plane, cylinder, etc.) and _common
    helpers (action_zone, point_light, etc.) to construct the set.

    Raises ValueError if the spec fails validation.
    """
    errors = validate_set_spec(spec)
    if errors:
        raise ValueError(
            f"Invalid set spec '{spec.get('set_id', '?')}':\n"
            + "\n".join(f"  - {e}" for e in errors)
        )

    # Lazy imports — these require Blender
    from asset_dsl import (
        AssetCollection, box, cylinder, cone, sphere, torus, plane,
        origin_empty,
    )
    from standing_sets._common import (
        action_zone, point_light, spot_light, area_light,
    )

    set_id = spec["set_id"]
    dims = spec["dimensions"]
    W = dims["width"]
    D = dims["depth"]
    H = dims["height"]

    with AssetCollection(set_id) as ac:
        ac.root = origin_empty()

        # ---- Floor ----
        floor_spec = spec["floor"]
        plane("floor", (W, D), (0, 0, 0.001), material=floor_spec["material"])

        # ---- Ceiling (optional) ----
        ceiling_spec = spec.get("ceiling")
        if ceiling_spec:
            plane("ceiling", (W, D), (0, 0, H), material=ceiling_spec["material"])

        # ---- Walls ----
        _SIDE_MAP = {
            "N": {"pos": (0, +D / 2, H / 2), "size": (W, 0.04, H), "normal_y": -1},
            "S": {"pos": (0, -D / 2, H / 2), "size": (W, 0.04, H), "normal_y": +1},
            "E": {"pos": (+W / 2, 0, H / 2), "size": (0.04, D, H), "normal_x": -1},
            "W": {"pos": (-W / 2, 0, H / 2), "size": (0.04, D, H), "normal_x": +1},
        }

        for wall_spec in spec.get("walls", []):
            side = wall_spec["side"]
            side_info = _SIDE_MAP[side]
            mat = wall_spec["material"]
            openings = wall_spec.get("openings", [])

            if not openings:
                # Solid wall
                box(f"wall_{side.lower()}", side_info["size"],
                    side_info["pos"], material=mat)
            else:
                # Wall with openings — split into segments
                _build_wall_with_openings(
                    side, side_info, openings, H, W, D, mat
                )

        # ---- Furniture ----
        _PRIM_MAP = {
            "box": box,
            "cylinder": cylinder,
            "cone": cone,
            "sphere": sphere,
            "torus": torus,
            "plane": plane,
        }
        for item in spec.get("furniture", []):
            prim_fn = _PRIM_MAP[item["type"]]
            kwargs = {
                "material": item.get("material"),
            }
            if item.get("rotation"):
                kwargs["rotation"] = tuple(item["rotation"])

            if item["type"] == "plane":
                prim_fn(item["name"], tuple(item["size"][:2]),
                        tuple(item["location"]), **kwargs)
            elif item["type"] == "cylinder":
                # cylinder(name, radius, height, location, ...)
                prim_fn(item["name"], item["size"][0], item["size"][2],
                        tuple(item["location"]), **kwargs)
            else:
                prim_fn(item["name"], tuple(item["size"]),
                        tuple(item["location"]), **kwargs)

        # ---- Lights ----
        for light_spec in spec.get("lights", []):
            ltype = light_spec["type"]
            name = light_spec["name"]
            energy = light_spec["energy"]
            color = tuple(light_spec.get("color", [1.0, 1.0, 1.0]))
            location = tuple(light_spec["location"])

            if ltype == "point":
                point_light(name, energy, color, location,
                            radius=light_spec.get("radius", 0.1))
            elif ltype == "spot":
                target = tuple(light_spec.get("target", [0, 0, 0]))
                spot_light(name, energy, color, location, target,
                           cone_deg=light_spec.get("cone_deg", 30))
            elif ltype == "area":
                size = tuple(light_spec.get("size", [1.0, 1.0]))
                rot = tuple(light_spec.get("rotation_deg", [0, 0, 0]))
                area_light(name, energy, color, location, size=size,
                           rotation_deg=rot)

        # ---- Action Zones ----
        for zone_spec in spec.get("action_zones", []):
            action_zone(
                ac,
                zone_spec["name"],
                tuple(zone_spec["location"]),
                facing_deg=zone_spec.get("facing_deg", 0),
                archetype_tags=zone_spec.get("archetype_tags", []),
            )

        # ---- Anchor Cameras ----
        for cam_spec in spec.get("anchor_cameras", []):
            cam_name = cam_spec["name"]
            loc = tuple(cam_spec["location"])
            target = tuple(cam_spec["target"])
            snap = ac.snap(f"anchor_cam_{cam_name}", loc)
            if "focal_length" in cam_spec:
                snap["focal_length"] = cam_spec["focal_length"]
            ac.snap(f"anchor_target_{cam_name}", target)

        # ---- Snaps ----
        for snap_spec in spec.get("snaps", []):
            ac.snap(snap_spec["name"], tuple(snap_spec["location"]))


def build_set_from_json(json_path: str) -> None:
    """Load a JSON set spec file and build the set."""
    with open(json_path, "r") as f:
        spec = json.load(f)
    build_set_from_spec(spec)


def register_set_from_spec(spec: dict) -> None:
    """Validate, build, and register a set from a spec dict in one call."""
    errors = validate_set_spec(spec)
    if errors:
        raise ValueError(
            f"Invalid set spec '{spec.get('set_id', '?')}':\n"
            + "\n".join(f"  - {e}" for e in errors)
        )

    set_id = spec["set_id"]

    def builder():
        build_set_from_spec(spec)

    builder.__name__ = f"build_{set_id}"
    builder.__doc__ = f"JSON-spec-driven builder for '{set_id}'"
    STANDING_SET_BUILDERS[set_id] = builder


def register_all_json_specs(specs_dir: str = None) -> list[str]:
    """Discover all .json spec files in a directory and register them.
    Returns the list of registered set IDs."""
    if specs_dir is None:
        specs_dir = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "standing_sets", "specs"
        )
    if not os.path.isdir(specs_dir):
        return []

    registered = []
    for fname in sorted(os.listdir(specs_dir)):
        if not fname.endswith(".json"):
            continue
        fpath = os.path.join(specs_dir, fname)
        with open(fpath, "r") as f:
            spec = json.load(f)
        register_set_from_spec(spec)
        registered.append(spec["set_id"])
    return registered


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _build_wall_with_openings(side, side_info, openings, H, W, D, material):
    """Build a wall with door/window openings by splitting into segments."""
    from asset_dsl import box

    # Determine which axis the wall spans
    is_horizontal = side in ("N", "S")  # spans X axis
    wall_span = W if is_horizontal else D

    # Sort openings by offset
    sorted_openings = sorted(openings, key=lambda o: o.get("offset_x", 0))

    # Build segments between openings
    segments = []
    cursor = -wall_span / 2

    for i, opening in enumerate(sorted_openings):
        offset = opening.get("offset_x", 0)
        ow = opening["width"]
        oh = opening["height"]

        # Left of opening
        left_edge = offset - ow / 2
        if left_edge > cursor:
            seg_w = left_edge - cursor
            seg_center = cursor + seg_w / 2
            segments.append(("full", seg_center, seg_w, H))
            cursor = left_edge

        # Lintel above opening (wall segment from top of opening to ceiling)
        if oh < H:
            lintel_h = H - oh
            segments.append(("lintel", offset, ow, lintel_h, oh))

        cursor = offset + ow / 2

    # Right of last opening
    right_edge = wall_span / 2
    if right_edge > cursor:
        seg_w = right_edge - cursor
        seg_center = cursor + seg_w / 2
        segments.append(("full", seg_center, seg_w, H))

    # Place segments
    for seg_idx, seg in enumerate(segments):
        if seg[0] == "full":
            _, center_offset, seg_w, seg_h = seg
            if is_horizontal:
                pos = (center_offset, side_info["pos"][1], seg_h / 2)
                size = (seg_w, 0.04, seg_h)
            else:
                pos = (side_info["pos"][0], center_offset, seg_h / 2)
                size = (0.04, seg_w, seg_h)
            box(f"wall_{side.lower()}_seg{seg_idx}", size, pos, material=material)
        elif seg[0] == "lintel":
            _, center_offset, ow, lintel_h, oh = seg
            if is_horizontal:
                pos = (center_offset, side_info["pos"][1], oh + lintel_h / 2)
                size = (ow, 0.04, lintel_h)
            else:
                pos = (side_info["pos"][0], center_offset, oh + lintel_h / 2)
                size = (0.04, ow, lintel_h)
            box(f"wall_{side.lower()}_lintel{seg_idx}", size, pos, material=material)


if __name__ == "__main__":
    import argparse
    import sys
    import bpy

    # Split args after '--'
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Build standing set from JSON spec")
    parser.add_argument("--spec", required=True, help="Path to SetSpec JSON file")
    parser.add_argument("--out", required=False, help="Path to save output .blend file")

    args = parser.parse_args(argv)
    build_set_from_json(args.spec)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=args.out)
        print(f"✅ Saved standing set to {args.out}")
