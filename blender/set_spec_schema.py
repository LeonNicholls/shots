"""
set_spec_schema.py
==================

Declarative JSON schema for standing set specifications. A SetSpec describes
the geometry, materials, lighting, action zones, and cameras of a standing
set in a purely data-driven format that the set engine can interpret.

Validation
----------
    from set_spec_schema import validate_set_spec
    errors = validate_set_spec(spec_dict)
    if errors:
        for e in errors:
            print(f"  ERROR: {e}")

Schema shape (TypedDict-style, all values are plain dicts/lists for JSON compat):

    {
        "set_id": "hotel_room",
        "dimensions": {"width": 5.0, "depth": 4.0, "height": 2.8},
        "floor": {"material": "CARPET_DARK"},
        "ceiling": {"material": "WALL_PAINT_OFF_WHITE"},
        "walls": [
            {"side": "N", "material": "WALL_PAINT_OFF_WHITE"},
            {"side": "S", "material": "WALL_PAINT_OFF_WHITE", "openings": [
                {"type": "door", "width": 0.9, "height": 2.1, "offset_x": -1.0}
            ]}
        ],
        "furniture": [
            {"name": "bed_frame", "type": "box", "size": [2.0, 1.5, 0.45],
             "location": [0, 0.5, 0.225], "material": "WOOD_DARK"}
        ],
        "lights": [
            {"name": "overhead", "type": "area", "energy": 200,
             "color": [1.0, 0.95, 0.9], "location": [0, 0, 2.7],
             "size": [1.0, 1.0]}
        ],
        "action_zones": [
            {"name": "bed_zone", "location": [0, 0.5, 0],
             "facing_deg": 180, "archetype_tags": ["single_seated", "lying_down"]}
        ],
        "anchor_cameras": [
            {"name": "master", "location": [3.0, -2.0, 1.8],
             "target": [0, 0.5, 1.0], "focal_length": 35}
        ]
    }
"""

import re

# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

_SET_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_VALID_SIDES = {"N", "S", "E", "W"}
_VALID_OPENING_TYPES = {"door", "window"}
_VALID_PRIM_TYPES = {"box", "cylinder", "cone", "sphere", "torus", "plane"}
_VALID_LIGHT_TYPES = {"point", "spot", "area"}


def _load_valid_materials() -> frozenset:
    """Load valid material names via AST — no Blender dependency."""
    import ast
    import os
    mat_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "asset_materials.py")
    if not os.path.exists(mat_file):
        return frozenset()
    with open(mat_file, "r") as f:
        tree = ast.parse(f.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "MATERIAL_SPECS":
                    if isinstance(node.value, ast.Dict):
                        return frozenset(
                            k.value for k in node.value.keys
                            if isinstance(k, ast.Constant) and isinstance(k.value, str)
                        )
    return frozenset()


_VALID_MATERIALS = _load_valid_materials()


def _check_material(name: str, path: str, errors: list[str]):
    """Validate a material name and append to errors if invalid."""
    if _VALID_MATERIALS and name not in _VALID_MATERIALS:
        errors.append(f"{path}: unknown material '{name}'")


def _check_vec3(value, path: str, errors: list[str]):
    """Validate a 3-element numeric list."""
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        errors.append(f"{path}: expected [x, y, z] array, got {type(value).__name__}")
        return False
    for i, v in enumerate(value):
        if not isinstance(v, (int, float)):
            errors.append(f"{path}[{i}]: expected number, got {type(v).__name__}")
            return False
    return True


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def validate_set_spec(spec: dict) -> list[str]:
    """Validate a set specification dict. Returns a list of error strings
    (empty = valid)."""
    errors: list[str] = []

    if not isinstance(spec, dict):
        return ["spec must be a dict"]

    # --- set_id ---
    set_id = spec.get("set_id")
    if not isinstance(set_id, str) or not _SET_ID_RE.match(set_id):
        errors.append(f"set_id: must be lowercase snake_case, got {set_id!r}")

    # --- dimensions ---
    dims = spec.get("dimensions")
    if not isinstance(dims, dict):
        errors.append("dimensions: required dict with width, depth, height")
    else:
        for key in ("width", "depth", "height"):
            val = dims.get(key)
            if not isinstance(val, (int, float)) or val <= 0:
                errors.append(f"dimensions.{key}: must be a positive number, got {val!r}")

    # --- floor ---
    floor = spec.get("floor")
    if isinstance(floor, dict):
        mat = floor.get("material")
        if isinstance(mat, str):
            _check_material(mat, "floor.material", errors)
        else:
            errors.append("floor.material: required string")
    else:
        errors.append("floor: required dict with material")

    # --- ceiling (optional) ---
    ceiling = spec.get("ceiling")
    if ceiling is not None:
        if isinstance(ceiling, dict):
            mat = ceiling.get("material")
            if isinstance(mat, str):
                _check_material(mat, "ceiling.material", errors)
        else:
            errors.append("ceiling: must be a dict with material")

    # --- walls ---
    walls = spec.get("walls", [])
    if not isinstance(walls, list):
        errors.append("walls: must be a list")
    else:
        for i, wall in enumerate(walls):
            prefix = f"walls[{i}]"
            if not isinstance(wall, dict):
                errors.append(f"{prefix}: must be a dict")
                continue
            side = wall.get("side")
            if side not in _VALID_SIDES:
                errors.append(f"{prefix}.side: must be one of {_VALID_SIDES}, got {side!r}")
            mat = wall.get("material")
            if isinstance(mat, str):
                _check_material(mat, f"{prefix}.material", errors)
            else:
                errors.append(f"{prefix}.material: required string")

            for j, opening in enumerate(wall.get("openings", [])):
                op = f"{prefix}.openings[{j}]"
                if not isinstance(opening, dict):
                    errors.append(f"{op}: must be a dict")
                    continue
                if opening.get("type") not in _VALID_OPENING_TYPES:
                    errors.append(f"{op}.type: must be one of {_VALID_OPENING_TYPES}")
                for dim in ("width", "height"):
                    v = opening.get(dim)
                    if not isinstance(v, (int, float)) or v <= 0:
                        errors.append(f"{op}.{dim}: must be a positive number")

    # --- furniture (optional) ---
    for i, item in enumerate(spec.get("furniture", [])):
        prefix = f"furniture[{i}]"
        if not isinstance(item, dict):
            errors.append(f"{prefix}: must be a dict")
            continue
        if not isinstance(item.get("name"), str):
            errors.append(f"{prefix}.name: required string")
        ptype = item.get("type")
        if ptype not in _VALID_PRIM_TYPES:
            errors.append(f"{prefix}.type: must be one of {_VALID_PRIM_TYPES}, got {ptype!r}")
        _check_vec3(item.get("size", [0, 0, 0]), f"{prefix}.size", errors)
        _check_vec3(item.get("location", [0, 0, 0]), f"{prefix}.location", errors)
        mat = item.get("material")
        if isinstance(mat, str):
            _check_material(mat, f"{prefix}.material", errors)

    # --- lights (optional) ---
    for i, light in enumerate(spec.get("lights", [])):
        prefix = f"lights[{i}]"
        if not isinstance(light, dict):
            errors.append(f"{prefix}: must be a dict")
            continue
        if not isinstance(light.get("name"), str):
            errors.append(f"{prefix}.name: required string")
        ltype = light.get("type")
        if ltype not in _VALID_LIGHT_TYPES:
            errors.append(f"{prefix}.type: must be one of {_VALID_LIGHT_TYPES}")
        if not isinstance(light.get("energy"), (int, float)):
            errors.append(f"{prefix}.energy: required number")
        _check_vec3(light.get("location", [0, 0, 0]), f"{prefix}.location", errors)

    # --- action_zones (mandatory ≥1) ---
    zones = spec.get("action_zones", [])
    if not isinstance(zones, list) or len(zones) < 1:
        errors.append("action_zones: must have at least 1 zone")
    else:
        for i, zone in enumerate(zones):
            prefix = f"action_zones[{i}]"
            if not isinstance(zone, dict):
                errors.append(f"{prefix}: must be a dict")
                continue
            if not isinstance(zone.get("name"), str):
                errors.append(f"{prefix}.name: required string")
            _check_vec3(zone.get("location", [0, 0, 0]), f"{prefix}.location", errors)
            tags = zone.get("archetype_tags", [])
            if not isinstance(tags, list):
                errors.append(f"{prefix}.archetype_tags: must be a list")

    # --- anchor_cameras (mandatory ≥1) ---
    cams = spec.get("anchor_cameras", [])
    if not isinstance(cams, list) or len(cams) < 1:
        errors.append("anchor_cameras: must have at least 1 camera")
    else:
        for i, cam in enumerate(cams):
            prefix = f"anchor_cameras[{i}]"
            if not isinstance(cam, dict):
                errors.append(f"{prefix}: must be a dict")
                continue
            if not isinstance(cam.get("name"), str):
                errors.append(f"{prefix}.name: required string")
            _check_vec3(cam.get("location", [0, 0, 0]), f"{prefix}.location", errors)
            _check_vec3(cam.get("target", [0, 0, 0]), f"{prefix}.target", errors)

    # --- snaps (optional) ---
    for i, snap in enumerate(spec.get("snaps", [])):
        prefix = f"snaps[{i}]"
        if not isinstance(snap, dict):
            errors.append(f"{prefix}: must be a dict")
            continue
        if not isinstance(snap.get("name"), str):
            errors.append(f"{prefix}.name: required string")
        _check_vec3(snap.get("location", [0, 0, 0]), f"{prefix}.location", errors)

    return errors
