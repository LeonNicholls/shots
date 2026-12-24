"""
generate_set_catalog.py
========================

Extract metadata from standing_set_builders.py into a JSON catalog.

This script parses the Python source using AST and regex to pull:
  - set_id (from STANDING_SET_BUILDERS registry)
  - description (from builder function docstrings)
  - dimensions (W, D, H from function body)
  - action_zones (from action_zone() calls with archetype_tags)
  - wall_features (extracted from docstring and geometry comments)
  - keywords (derived from set_id + docstring tokens)

No Blender dependency — pure Python stdlib.

Usage:
    python3 blender/generate_set_catalog.py --out blender/standing_sets_catalog.json
"""

import ast
import json
import os
import re
import sys
import textwrap
from datetime import datetime, timezone


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKSPACE_DIR = os.path.dirname(_HERE)
_STANDING_SETS_DIR = os.path.join(_HERE, "standing_sets")
_SETS_DIR = os.path.join(_HERE, "sets")
_DEFAULT_SOURCE = _STANDING_SETS_DIR if os.path.isdir(_STANDING_SETS_DIR) else os.path.join(_HERE, "standing_set_builders.py")
_DEFAULT_OUT = os.path.join(_HERE, "standing_sets_catalog.json")

# Dressing-only entries in STANDING_SET_BUILDERS that are not real sets.
_DRESSING_IDS = {"steel_barrel", "wooden_pallet", "tire_stack"}

READINESS_TIERS = ("legacy_procedural", "early_overlord", "modern")

SUPERSEDES_MAP: dict[str, list[str]] = {
    "suburban_primary_bedroom": ["house_bedroom"],
    "the_precinct_tap_tavern": ["tavern"],
    "municipal_records_archive": ["records_room"],
    "authority_hq_audit_floor": ["office_open_floor"],
    "korean_bbq_booth": ["restaurant_booth"],
    "customs_holding_room": ["police_holding_cell"],
    "municipal_police_briefing_room": ["briefing_room"],
    "subterranean_archival_media_lab": ["vhs_media_lab"],
    "orbital_command_capsule": ["orbital_space_capsule"],
    "vintage_brass_and_cherrywood_elevator_cabin": ["elevator"],
}

_EXTERIOR_SET_IDS = {"front_porch_driveway", "bankrupt_gym_rooftop", "hillside_park_overlook"}
_ABSTRACT_SET_IDS = {"twilight_limbo_void"}


def _is_backup_filename(fname: str) -> bool:
    """Return True for stray backup or copy filenames in blender/sets/."""
    stem, _ = os.path.splitext(fname)
    return "Copy" in fname or stem.endswith("_prev") or stem.endswith("_old")


def classify_set_readiness(entry: dict, workspace_dir: str | None = None) -> dict:
    """Classify a standing set's readiness tier, capabilities, environment_type, and supersedes."""
    set_id = str(entry.get("set_id") or "")
    blend_path = entry.get("blend_path")
    has_blend = bool(blend_path)
    if has_blend and workspace_dir is not None:
        resolved_blend = blend_path if os.path.isabs(str(blend_path)) else os.path.join(workspace_dir, str(blend_path))
        has_blend = os.path.exists(resolved_blend)

    cameras = entry.get("cameras") or []
    has_cameras = isinstance(cameras, list) and len(cameras) > 0
    camera_backdrops = entry.get("camera_backdrops")
    has_camera_backdrops = isinstance(camera_backdrops, dict) and len(camera_backdrops) > 0

    az = entry.get("action_zones") or []
    has_zone_coords = (
        isinstance(az, list)
        and len(az) > 0
        and all(isinstance(z, dict) and "location" in z and "facing_deg" in z for z in az)
    )
    has_chair_binding = isinstance(az, list) and any(
        isinstance(z, dict) and ("chair_object" in z or "seat_pan_z" in z) for z in az
    )
    dyn_props = entry.get("dynamic_props")
    has_dynamic_props = isinstance(dyn_props, list) and len(dyn_props) > 0
    has_lighting_states = bool(entry.get("lighting_states"))
    has_layout_blueprint = bool(entry.get("layout_blueprint"))
    refinalized_from_legacy = bool(entry.get("refinalized_from_legacy", False))

    if not has_blend:
        tier = "legacy_procedural"
    elif (
        has_cameras
        and has_camera_backdrops
        and has_zone_coords
        and not refinalized_from_legacy
        and (has_dynamic_props or has_lighting_states or has_chair_binding or bool(entry.get("explicit_dimensions")))
    ):
        tier = "modern"
    else:
        tier = "early_overlord"

    raw_env = str(entry.get("environment_type") or "").strip().lower()
    if raw_env in {"interior", "exterior", "abstract"}:
        env_type = raw_env
    elif set_id in _EXTERIOR_SET_IDS:
        env_type = "exterior"
    elif set_id in _ABSTRACT_SET_IDS:
        env_type = "abstract"
    else:
        env_type = "interior"

    raw_sup = entry.get("supersedes")
    if isinstance(raw_sup, list) and raw_sup:
        supersedes = [str(s) for s in raw_sup if str(s).strip()]
    else:
        supersedes = list(SUPERSEDES_MAP.get(set_id, []))

    result = {
        "readiness_tier": tier,
        "capabilities": {
            "has_blend": has_blend,
            "has_cameras": has_cameras,
            "has_camera_backdrops": has_camera_backdrops,
            "has_zone_coords": has_zone_coords,
            "has_chair_binding": has_chair_binding,
            "has_dynamic_props": has_dynamic_props,
            "has_lighting_states": has_lighting_states,
            "has_layout_blueprint": has_layout_blueprint,
        },
        "environment_type": env_type,
    }
    if supersedes:
        result["supersedes"] = supersedes
    return result


# ---------------------------------------------------------------------------
# AST extraction helpers
# ---------------------------------------------------------------------------

def _extract_registry(tree: ast.Module) -> dict[str, str]:
    """Extract {set_id: builder_func_name} from the STANDING_SET_BUILDERS dict."""
    registry = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "STANDING_SET_BUILDERS":
                    if isinstance(node.value, ast.Dict):
                        for k, v in zip(node.value.keys, node.value.values):
                            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                                if isinstance(v, ast.Name):
                                    registry[k.value] = v.id
    return registry


def _find_function(tree: ast.Module, func_name: str) -> ast.FunctionDef | None:
    """Find a top-level function definition by name."""
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            return node
    return None


def _extract_docstring(func_node: ast.FunctionDef) -> str:
    """Return the docstring of a function, or empty string."""
    return ast.get_docstring(func_node) or ""


# ---------------------------------------------------------------------------
# Dimension extraction
# ---------------------------------------------------------------------------

def _extract_dimensions(source_lines: list[str], func_node: ast.FunctionDef) -> list[float]:
    """Extract W, D, H dimension assignments from the function body.

    Looks for patterns like:
        W = 18.0
        D = 13.0
        H = 5.0
    within the function's line range.
    """
    start = func_node.lineno - 1  # 0-indexed
    end = func_node.end_lineno if hasattr(func_node, "end_lineno") and func_node.end_lineno else start + 200

    dims = {}
    dim_pattern = re.compile(r"^\s+(W|D|H|D_TOTAL)\s*=\s*([\d.]+)")
    for line in source_lines[start:end]:
        m = dim_pattern.match(line)
        if m:
            dims[m.group(1)] = float(m.group(2))
        # Stop once we have all three W, H, and (D or D_TOTAL)
        has_d = "D" in dims or "D_TOTAL" in dims
        if "W" in dims and "H" in dims and has_d:
            break

    w = dims.get("W", 0.0)
    d = dims.get("D", dims.get("D_TOTAL", 0.0))
    h = dims.get("H", 0.0)
    return [w, d, h]


# ---------------------------------------------------------------------------
# Action zone extraction
# ---------------------------------------------------------------------------

_AZ_NAME_PATTERN = re.compile(r'"([^"]+)"')

_AZ_TAGS_PATTERN = re.compile(
    r'archetype_tags\s*=\s*\[([^\]]*)\]',
    re.DOTALL,
)


def _find_action_zone_blocks(func_source: str) -> list[str]:
    """Find each complete action_zone(...) call by tracking paren depth.

    Returns the full text of each call, correctly handling multi-line
    argument lists and nested function calls.
    """
    blocks = []
    marker = "action_zone("
    idx = 0
    while True:
        pos = func_source.find(marker, idx)
        if pos == -1:
            break
        # Start from the opening paren
        paren_start = pos + len(marker) - 1  # index of '('
        depth = 1
        i = paren_start + 1
        while i < len(func_source) and depth > 0:
            ch = func_source[i]
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            i += 1
        blocks.append(func_source[pos:i])
        idx = i
    return blocks


def _extract_action_zones(source_lines: list[str], func_node: ast.FunctionDef) -> list[dict]:
    """Extract action_zone() calls and their archetype_tags."""
    start = func_node.lineno - 1
    end = func_node.end_lineno if hasattr(func_node, "end_lineno") and func_node.end_lineno else start + 500

    func_source = "\n".join(source_lines[start:end])
    zones = []

    for block in _find_action_zone_blocks(func_source):
        # Extract zone name — first quoted string after "action_zone(ac,"
        name_match = _AZ_NAME_PATTERN.search(block)
        if not name_match:
            continue
        name = name_match.group(1)

        # Extract archetype_tags from within this block
        tags = []
        tags_match = _AZ_TAGS_PATTERN.search(block)
        if tags_match:
            tags_raw = tags_match.group(1)
            tags = [t.strip().strip('"').strip("'")
                    for t in tags_raw.split(",") if t.strip()]

        zones.append({"name": name, "archetype_tags": tags})

    return zones


# ---------------------------------------------------------------------------
# Master camera extraction
# ---------------------------------------------------------------------------

_MASTER_CAM_SNAP_PATTERN = re.compile(
    r'ac\.snap\(\s*"(anchor_cam_master(?:_[^"]+)?)"',
)

_FOCAL_LENGTH_PATTERN = re.compile(
    r'\["focal_length"\]\s*=\s*([\d.]+)',
)


def _extract_master_cameras(source_lines: list[str], func_node: ast.FunctionDef) -> list[dict]:
    """Extract master camera snap definitions from the builder function.

    Finds ac.snap("anchor_cam_master_<id>", ...) calls and the optional
    focal_length custom property assignment on the next few lines.
    Returns a list of camera descriptors with promoted Blender names.
    """
    start = func_node.lineno - 1
    end = func_node.end_lineno if hasattr(func_node, "end_lineno") and func_node.end_lineno else start + 500

    cameras = []
    lines = source_lines[start:end]

    for i, line in enumerate(lines):
        m = _MASTER_CAM_SNAP_PATTERN.search(line)
        if not m:
            continue

        snap_name = m.group(1)  # e.g. "anchor_cam_master_ne_counter"
        # Promoted Blender name strips the "anchor_cam_" prefix
        cam_name = "CAM_" + snap_name[len("anchor_cam_"):]

        # Look ahead up to 3 lines for a focal_length assignment
        focal_length = None
        for j in range(i + 1, min(i + 4, len(lines))):
            fl_match = _FOCAL_LENGTH_PATTERN.search(lines[j])
            if fl_match:
                focal_length = float(fl_match.group(1))
                break

        cameras.append({
            "name": cam_name,
            "type": "WIDE",
            "use_for": ["establishing", "scene_master"],
            "lens_mm": focal_length or 35.0,
        })

    return cameras


# ---------------------------------------------------------------------------
# Wall features extraction (from docstring and code comments)
# ---------------------------------------------------------------------------

def _clean_and_validate_wall_feature(desc: str) -> str | None:
    """Validate and clean extracted wall feature descriptions to avoid garbage fragments."""
    desc = desc.strip()
    # Strip trailing punctuation/em-dashes often left by bad parsing/comments
    desc = desc.rstrip('.,;— ')
    
    if len(desc) < 5:
        return None
        
    if desc.startswith(('=', '-', '*', '(')):
        return None
        
    if ':;' in desc:
        return None
        
    # Exclude coordinate assignments or syntax (e.g. x=, y=, z=, width=, height=, or coords)
    if re.search(r'\b[xyz]\b\s*=', desc, re.IGNORECASE) or re.search(r'\b(width|height|depth)\b\s*=', desc, re.IGNORECASE):
        return None
        
    if any(coord in desc.lower() for coord in ["x=", "y=", "z="]):
        return None
        
    return desc


def _extract_wall_features_from_docstring(docstring: str) -> dict[str, str]:
    """Attempt to extract wall descriptions from structured docstrings.

    Many standing set docstrings describe layout with directional markers like:
        - SOUTH wall: roll-up door
        - EAST wall: two windows
    """
    features = {}

    # Pattern 1: structured "NORTH/SOUTH/EAST/WEST wall" lines
    # Matches: "- North wall (back): floor-to-ceiling windows."
    wall_pattern = re.compile(
        r'^\s*[-*]?\s*(NORTH|SOUTH|EAST|WEST)\s+wall\b[^:]*:\s*(.+?)\s*$',
        re.IGNORECASE | re.MULTILINE
    )
    for m in wall_pattern.finditer(docstring):
        direction = m.group(1).lower()
        raw_desc = m.group(2)
        desc = _clean_and_validate_wall_feature(raw_desc)
        if desc:
            if direction not in features:
                features[direction] = desc
            else:
                features[direction] += f"; {desc}"

    return features


def _extract_wall_features_from_code(source_lines: list[str], func_node: ast.FunctionDef) -> dict[str, str]:
    """Extract wall features from structured code comment banners like:
    # === SOUTH WALL (solid, evidence board mounted on interior face) ===
    """
    start = func_node.lineno - 1
    end = func_node.end_lineno if hasattr(func_node, "end_lineno") and func_node.end_lineno else start + 500

    features = {}
    
    # Matches: # === SOUTH WALL (solid, evidence board mounted on interior face) ===
    banner_pattern = re.compile(
        r'===\s*(NORTH|SOUTH|EAST|WEST)\s+WALL\s*\(([^)]+)\)\s*===',
        re.IGNORECASE
    )

    for line in source_lines[start:end]:
        stripped = line.strip()
        if stripped.startswith("#") and "===" in stripped:
            m = banner_pattern.search(stripped)
            if m:
                direction = m.group(1).lower()
                raw_desc = m.group(2)
                desc = _clean_and_validate_wall_feature(raw_desc)
                if desc and direction not in features:
                    features[direction] = desc

    return features


# ---------------------------------------------------------------------------
# Keyword extraction
# ---------------------------------------------------------------------------

# Common stopwords to exclude from keywords
_STOPWORDS = {
    "the", "a", "an", "is", "are", "at", "in", "on", "of", "for", "to",
    "and", "or", "with", "from", "by", "as", "it", "its", "this", "that",
    "be", "was", "has", "have", "had", "not", "but", "all", "each", "two",
    "one", "per", "set", "action", "zone", "zones", "snap", "points", "point",
    "wall", "floor", "ceiling", "door", "window", "layout", "origin",
    "facing", "north", "south", "east", "west", "center", "see",
    "which", "where", "what", "how", "use", "used", "uses", "using",
    "can", "will", "should", "may", "might", "would", "could",
}


# Default visual wall features for all 45 standing sets (Option A Fallback)
_DEFAULT_WALL_DESCRIPTIONS = {
    "airplane_cabin": "interior passenger cabin paneling",
    "apartment_loft": "exposed brick wall and large loft window frames",
    "briefing_room": "solid painted drywall, clean modern office appearance",
    "coffee_shop": "warm wood paneling with atmospheric cafe lighting",
    "convenience_store": "commercial metal shelving and grocery products",
    "courtroom_main": "stately dark wood paneling",
    "diner": "retro diner wall paneling with chrome accents",
    "elevator": "polished stainless steel elevator cabin paneling",
    "elevator_lobby": "modern corporate lobby stone wall",
    "executive_office": "premium painted drywall with elegant wood trim",
    "front_porch_driveway": "outdoor vinyl siding house facade",
    "hospital_double_room": "clean light green plaster clinical wall",
    "hospital_er_waiting": "solid painted drywall with institutional signage",
    "hospital_nurses_station": "clean plaster wall with hospital counter trim",
    "hospital_or": "sterile white tiled medical wall",
    "hospital_patient_room": "clean, solid plaster clinical wall",
    "hotel_room": "neatly painted residential wallpaper wall",
    "house_bathroom": "white ceramic tile wall",
    "house_bedroom": "cozy painted bedroom drywall",
    "house_dining_room": "warm painted dining room wall",
    "house_hallway_foyer": "neatly painted hallway drywall",
    "house_kitchen": "painted kitchen wall with tiled backsplash",
    "house_living_room": "solid painted living room wall",
    "judges_chambers": "stately dark wood paneling with book-filled shelves",
    "locker_room": "industrial wall with metal locker rows",
    "office_break_room": "solid painted wall with kitchen cabinet trim",
    "office_open_floor": "clean corporate painted drywall",
    "office_reception": "modern corporate painted wall with reception desk trim",
    "parking_garage": "solid, unfinished poured concrete wall",
    "police_bullpen": "solid painted wall with precinct notice boards",
    "police_captain_office": "premium painted drywall with glass window frames",
    "police_holding_cell": "reinforced concrete wall with iron bars",
    "police_interrogation_room": "solid, soundproofed painted concrete wall",
    "police_morgue": "sterile, cold tile wall with stainless drawer fronts",
    "police_viewing_room": "solid, dark painted wall with a large one-way mirror pane",
    "police_waiting_room": "solid painted precinct lobby wall",
    "prison_cell": "solid steel-reinforced concrete cell wall",
    "prison_visiting": "solid painted concrete wall with glass partition panels",
    "psych_ward_observation": "clean clinical plaster wall with safety glass pane",
    "records_room": "solid painted wall with metal records shelving",
    "restaurant_booth": "cozy wood paneling with booth seating trim",
    "restaurant_main": "elegant restaurant wall with decorative trim",
    "subway_car": "brushed stainless steel subway cabin interior",
    "tavern": "rustic dark wood pub paneling",
    "warehouse": "weathered corrugated metal wall",
}



def _extract_keywords(set_id: str, docstring: str) -> list[str]:
    """Derive matching keywords from set_id and docstring."""
    # Start with set_id parts
    parts = set_id.replace("_", " ").split()

    # Add significant words from the first two sentences of the docstring
    first_para = docstring.split("\n\n")[0] if docstring else ""
    words = re.findall(r'[a-z]+', first_para.lower())
    significant = [w for w in words if w not in _STOPWORDS and len(w) > 2]

    # Deduplicate while preserving order
    seen = set()
    keywords = []
    for w in parts + significant:
        w_lower = w.lower()
        if w_lower not in seen and w_lower not in _STOPWORDS:
            seen.add(w_lower)
            keywords.append(w_lower)

    return keywords[:20]  # Cap at 20 keywords


# ---------------------------------------------------------------------------
# Lighting style extraction
# ---------------------------------------------------------------------------

def _extract_lighting_style(docstring: str, source_lines: list[str],
                            func_node: ast.FunctionDef) -> str:
    """Infer the lighting style from docstring or code patterns."""
    start = func_node.lineno - 1
    end = func_node.end_lineno if hasattr(func_node, "end_lineno") and func_node.end_lineno else start + 500
    func_source = "\n".join(source_lines[start:end]).lower()

    if "fluorescent" in func_source:
        if "warm" in func_source:
            return "warm fluorescent"
        return "cool fluorescent"
    if "pendant" in func_source:
        return "pendant warm practical"
    if "emissive_warm" in func_source:
        return "warm practical"
    if "area_light" in func_source and "sun" in docstring.lower():
        return "natural daylight"
    if "emissive_daylight" in func_source:
        return "daylight emissive"
    if "point_light" in func_source:
        return "mixed practical"

    return "standard"


# ---------------------------------------------------------------------------
# Summary extraction
# ---------------------------------------------------------------------------

def _extract_summary(docstring: str) -> str:
    """Extract the first paragraph as a one-line summary."""
    if not docstring:
        return ""
    # First line or first paragraph
    lines = docstring.strip().split("\n")
    summary_lines = []
    for line in lines:
        stripped = line.strip()
        if not stripped and summary_lines:
            break  # Empty line ends first paragraph
        if stripped:
            summary_lines.append(stripped)
    return " ".join(summary_lines)


# ---------------------------------------------------------------------------
# Compatible archetype inference
# ---------------------------------------------------------------------------

# Mapping from set keywords/names to likely compatible archetypes.
# This is a heuristic seed; the LLM matcher refines at runtime.
_SET_TO_ARCHETYPE_HINTS = {
    "house_living_room": ["living_room_2p_seated_facing", "living_room_couch_2p_adjacent", "monologue_solo", "threshold_2p"],
    "house_kitchen": ["kitchen_counter_2p", "table_seated_3_to_6p"],
    "house_bedroom": ["bedside_visitor", "bedside_intimate", "couple_in_bed", "monologue_solo"],
    "house_bathroom": ["bathroom_mirror_psychological", "monologue_solo"],
    "house_hallway_foyer": ["threshold_2p", "walking_corridor_2p"],
    "house_dining_room": ["restaurant_2p_table", "table_seated_3_to_6p"],
    "police_bullpen": ["office_desk_2p", "crowd_protagonist", "walking_corridor_2p"],
    "police_interrogation_room": ["interrogation_room_2p", "interview_table_2p"],
    "police_viewing_room": ["monologue_solo", "group_around_object"],
    "police_captain_office": ["office_desk_2p", "office_executive_desk"],
    "police_holding_cell": ["monologue_solo", "vertical_separation_2p"],
    "police_waiting_room": ["waiting_room_2p", "bench_park_2p"],
    "hospital_patient_room": ["bedside_visitor", "hospital_room_3p"],
    "hospital_double_room": ["hospital_room_3p", "bedside_visitor"],
    "hospital_er_waiting": ["waiting_room_2p", "crowd_protagonist"],
    "hospital_or": ["group_around_object"],
    "hospital_nurses_station": ["across_a_counter_2p", "walking_corridor_2p"],
    "courtroom_main": ["courtroom_witness_stand", "lecture_hall_speaker"],
    "judges_chambers": ["office_executive_desk", "interview_table_2p"],
    "office_open_floor": ["office_desk_2p", "crowd_protagonist"],
    "executive_office": ["office_executive_desk", "office_desk_2p"],
    "office_break_room": ["kitchen_counter_2p", "table_seated_3_to_6p"],
    "office_reception": ["across_a_counter_2p", "waiting_room_2p"],
    "tavern": ["bar_counter_2p", "restaurant_2p_table"],
    "diner": ["bar_counter_2p", "restaurant_2p_table", "across_a_counter_2p"],
    "elevator": ["elevator_confined_tension"],
    "parking_garage": ["exterior_parking_lot_2p", "walking_corridor_2p"],
    "apartment_loft": ["living_room_2p_seated_facing", "living_room_couch_2p_adjacent", "kitchen_counter_2p"],
    "prison_cell": ["monologue_solo", "vertical_separation_2p"],
    "records_room": ["walking_corridor_2p", "monologue_solo"],
    "briefing_room": ["table_seated_3_to_6p", "lecture_hall_speaker"],
    "prison_visiting": ["across_a_counter_2p", "intercut_phone_2p"],
    "locker_room": ["walking_corridor_2p", "crowd_protagonist"],
    "psych_ward_observation": ["monologue_solo", "therapy_session_2p"],
    "police_morgue": ["group_around_object", "monologue_solo"],
    "convenience_store": ["across_a_counter_2p", "crowd_protagonist"],
    "coffee_shop": ["bar_counter_2p", "restaurant_2p_table", "across_a_counter_2p"],
    "elevator_lobby": ["walking_corridor_2p", "threshold_2p"],
    "airplane_cabin": ["public_transport_row_seating", "backseat_passengers"],
    "subway_car": ["public_transport_row_seating", "bench_park_2p"],
    "front_porch_driveway": ["threshold_2p", "alley_or_back_door_2p"],
    "hotel_room": ["bedside_visitor", "bedside_intimate", "couple_in_bed", "monologue_solo"],
    "restaurant_booth": ["restaurant_2p_table", "living_room_couch_2p_adjacent"],
    "restaurant_main": ["restaurant_2p_table", "table_seated_3_to_6p", "bar_counter_2p"],
}


def _extract_module_set(source: str, source_lines: list[str], tree: ast.Module, filename: str) -> tuple[str, dict] | None:
    """Extract a single standing set entry from a modular AST tree."""
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        set_id = None
        for decorator in node.decorator_list:
            if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Name) and decorator.func.id == "register_set":
                if decorator.args and isinstance(decorator.args[0], ast.Constant) and isinstance(decorator.args[0].value, str):
                    set_id = decorator.args[0].value
                    break
        if not set_id:
            continue
        if set_id in _DRESSING_IDS:
            return None

        docstring = _extract_docstring(node)
        summary = _extract_summary(docstring)
        dimensions = _extract_dimensions(source_lines, node)
        action_zones = _extract_action_zones(source_lines, node)
        keywords = _extract_keywords(set_id, docstring)
        lighting = _extract_lighting_style(docstring, source_lines, node)

        wall_features = _extract_wall_features_from_docstring(docstring)
        code_features = _extract_wall_features_from_code(source_lines, node)
        for d, desc in code_features.items():
            if d not in wall_features:
                wall_features[d] = desc

        default_desc = _DEFAULT_WALL_DESCRIPTIONS.get(set_id, "solid painted wall")
        for d in ["north", "south", "east", "west"]:
            if d not in wall_features:
                wall_features[d] = default_desc

        compatible = _SET_TO_ARCHETYPE_HINTS.get(set_id, [])
        master_cameras = _extract_master_cameras(source_lines, node)

        entry: dict = {
            "set_id": set_id,
            "summary": summary,
            "description": docstring,
            "dimensions_m": dimensions,
            "action_zones": action_zones,
            "wall_features": wall_features,
            "keywords": keywords,
            "lighting_style": lighting,
            "compatible_archetypes": compatible,
        }
        if master_cameras:
            entry["master_cameras"] = master_cameras

        return set_id, entry
    return None


def generate_catalog(source_path: str, emit_json_descriptors: bool = True) -> dict:
    """Parse standing_sets/ directory (or standing_set_builders.py) and return the catalog dict."""
    sets = {}

    if os.path.isdir(source_path):
        for fname in sorted(os.listdir(source_path)):
            if fname.endswith(".py") and not fname.startswith("_"):
                fpath = os.path.join(source_path, fname)
                with open(fpath, "r", encoding="utf-8") as f:
                    source = f.read()
                source_lines = source.split("\n")
                tree = ast.parse(source)
                res = _extract_module_set(source, source_lines, tree, fname)
                if res:
                    set_id, entry = res
                    sets[set_id] = entry
    else:
        with open(source_path, "r", encoding="utf-8") as f:
            source = f.read()

        source_lines = source.split("\n")
        tree = ast.parse(source)

        registry = _extract_registry(tree)
        if registry:
            for set_id, func_name in sorted(registry.items()):
                if set_id in _DRESSING_IDS:
                    continue

                func_node = _find_function(tree, func_name)
                if func_node is None:
                    continue

                docstring = _extract_docstring(func_node)
                summary = _extract_summary(docstring)
                dimensions = _extract_dimensions(source_lines, func_node)
                action_zones = _extract_action_zones(source_lines, func_node)
                keywords = _extract_keywords(set_id, docstring)
                lighting = _extract_lighting_style(docstring, source_lines, func_node)

                wall_features = _extract_wall_features_from_docstring(docstring)
                code_features = _extract_wall_features_from_code(source_lines, func_node)
                for d, desc in code_features.items():
                    if d not in wall_features:
                        wall_features[d] = desc

                default_desc = _DEFAULT_WALL_DESCRIPTIONS.get(set_id, "solid painted wall")
                for d in ["north", "south", "east", "west"]:
                    if d not in wall_features:
                        wall_features[d] = default_desc

                compatible = _SET_TO_ARCHETYPE_HINTS.get(set_id, [])
                master_cameras = _extract_master_cameras(source_lines, func_node)

                entry = {
                    "set_id": set_id,
                    "summary": summary,
                    "description": docstring,
                    "dimensions_m": dimensions,
                    "action_zones": action_zones,
                    "wall_features": wall_features,
                    "keywords": keywords,
                    "lighting_style": lighting,
                    "compatible_archetypes": compatible,
                }
                if master_cameras:
                    entry["master_cameras"] = master_cameras

                sets[set_id] = entry

    # Merge modern finalized sets from blender/sets/*.json
    if os.path.isdir(_SETS_DIR):
        for fname in sorted(os.listdir(_SETS_DIR)):
            if fname.endswith(".json") and fname != "sets_registry.json" and not _is_backup_filename(fname):
                fpath = os.path.join(_SETS_DIR, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        meta = json.load(f)
                    set_id = meta.get("set_id")
                    if set_id and "blend_path" in meta:
                        # Preserve rich metadata and blend_path from 3D set generator
                        sets[set_id] = meta
                except Exception:
                    pass

    # Emit declarative JSON descriptors to blender/sets/ (only for legacy sets without a .blend)
    if emit_json_descriptors and os.path.isdir(_SETS_DIR):
        for set_id, entry in sets.items():
            set_json_path = os.path.join(_SETS_DIR, f"{set_id}.json")
            blend_file = os.path.join(_SETS_DIR, f"{set_id}.blend")
            if os.path.exists(blend_file) and os.path.exists(set_json_path):
                # Never overwrite a finalized modern set descriptor
                continue

            descriptor = {
                "set_id": set_id,
                "summary": entry.get("summary", ""),
                "description": entry.get("description", ""),
                "dimensions_m": entry.get("dimensions_m", [10, 10, 3]),
                "lighting_style": entry.get("lighting_style", "interior natural daylight"),
                "lighting_preset": "warm_indoors",
                "keywords": entry.get("keywords", [set_id]),
                "compatible_archetypes": entry.get("compatible_archetypes", []),
                "action_zones": entry.get("action_zones", []),
                "wall_features": entry.get("wall_features", {}),
            }
            if "master_cameras" in entry:
                descriptor["master_cameras"] = entry["master_cameras"]

            with open(set_json_path, "w", encoding="utf-8") as f:
                json.dump(descriptor, f, indent=2)
                f.write("\n")

    tier_counts = {t: 0 for t in READINESS_TIERS}
    for set_id, entry in sets.items():
        if "set_id" not in entry:
            entry["set_id"] = set_id
        readiness = classify_set_readiness(entry, workspace_dir=_WORKSPACE_DIR)
        entry["readiness_tier"] = readiness["readiness_tier"]
        entry["capabilities"] = readiness["capabilities"]
        entry["environment_type"] = readiness["environment_type"]
        if "supersedes" in readiness:
            entry["supersedes"] = readiness["supersedes"]
        else:
            entry.pop("supersedes", None)
        tier_counts[readiness["readiness_tier"]] = tier_counts.get(readiness["readiness_tier"], 0) + 1

    return {
        "version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "set_count": len(sets),
        "tier_counts": tier_counts,
        "sets": sets,
    }


def audit_catalog(catalog_path: str = _DEFAULT_OUT, sets_dir: str = _SETS_DIR) -> dict:
    """Compare on-disk blender/sets/*.json & *.blend against standing_sets_catalog.json."""
    catalog: dict = {}
    if os.path.exists(catalog_path):
        with open(catalog_path, "r", encoding="utf-8") as f:
            catalog = json.load(f)
    cat_sets = catalog.get("sets") or {}

    tier_counts = {t: 0 for t in READINESS_TIERS}
    for sid, entry in cat_sets.items():
        info = classify_set_readiness({"set_id": sid, **entry}, workspace_dir=_WORKSPACE_DIR)
        tier_counts[info["readiness_tier"]] = tier_counts.get(info["readiness_tier"], 0) + 1

    uncataloged: list[str] = []
    stale: list[str] = []
    stray_backups: list[str] = []

    if os.path.isdir(sets_dir):
        for fname in sorted(os.listdir(sets_dir)):
            if _is_backup_filename(fname):
                if fname.endswith((".blend", ".json")):
                    stray_backups.append(fname)
                continue
            if fname.endswith(".blend"):
                sid = os.path.splitext(fname)[0]
                if sid not in cat_sets:
                    uncataloged.append(sid)
            elif fname.endswith(".json") and fname != "sets_registry.json":
                sid = os.path.splitext(fname)[0]
                fpath = os.path.join(sets_dir, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        sidecar = json.load(f)
                except Exception:
                    continue
                blend_rel = sidecar.get("blend_path")
                blend_exists = bool(blend_rel) and os.path.exists(
                    blend_rel if os.path.isabs(str(blend_rel)) else os.path.join(_WORKSPACE_DIR, str(blend_rel))
                )
                if blend_exists:
                    if sid not in cat_sets:
                        if sid not in uncataloged:
                            uncataloged.append(sid)
                    else:
                        cat_entry = cat_sets[sid]
                        side_info = classify_set_readiness(sidecar, workspace_dir=_WORKSPACE_DIR)
                        cat_info = classify_set_readiness(cat_entry, workspace_dir=_WORKSPACE_DIR)
                        if (
                            cat_entry.get("blend_path") != sidecar.get("blend_path")
                            or cat_info["readiness_tier"] != side_info["readiness_tier"]
                            or bool(cat_entry.get("camera_backdrops")) != bool(sidecar.get("camera_backdrops"))
                            or len(cat_entry.get("cameras") or []) != len(sidecar.get("cameras") or [])
                            or cat_entry.get("readiness_tier") != side_info["readiness_tier"]
                        ):
                            stale.append(sid)

    return {
        "catalog_path": catalog_path,
        "set_count": len(cat_sets),
        "tier_counts": tier_counts,
        "uncataloged": sorted(uncataloged),
        "stale": sorted(stale),
        "stray_backups": sorted(stray_backups),
        "clean": not (uncataloged or stale or stray_backups),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Generate standing_sets_catalog.json from standing_set_builders.py"
    )
    parser.add_argument("--source", default=_DEFAULT_SOURCE,
                        help="Path to standing_set_builders.py")
    parser.add_argument("--out", default=_DEFAULT_OUT,
                        help="Output JSON path")
    parser.add_argument("--audit", action="store_true",
                        help="Audit standing_sets_catalog.json against blender/sets/ without writing")
    parser.add_argument("--strict", action="store_true",
                        help="Exit non-zero when --audit detects drift, uncataloged sets, or stray backups")
    args = parser.parse_args()

    if args.audit:
        report = audit_catalog(catalog_path=args.out, sets_dir=_SETS_DIR)
        print(f"🔍 Catalog Audit: {report['catalog_path']}")
        print(f"   Total sets: {report['set_count']} | Tiers: {report['tier_counts']}")
        print(f"   Uncataloged .blend/.json: {report['uncataloged']}")
        print(f"   Stale entries: {report['stale']}")
        print(f"   Stray backups: {report['stray_backups']}")
        if args.strict and not report["clean"]:
            sys.exit(1)
        sys.exit(0)

    print(f"📋 Parsing {args.source}...")
    catalog = generate_catalog(args.source)

    with open(args.out, "w") as f:
        json.dump(catalog, f, indent=2)

    print(f"✅ Wrote {args.out}")
    print(f"   {catalog['set_count']} standing sets cataloged | tiers={catalog['tier_counts']}")

    # Quick summary
    for set_id, entry in sorted(catalog["sets"].items()):
        dims = entry.get("dimensions_m", [0.0, 0.0, 0.0])
        n_az = len(entry.get("action_zones", []))
        n_kw = len(entry.get("keywords", []))
        tier = entry.get("readiness_tier", "unknown")
        print(f"   {set_id:30s}  [{tier:17s}]  {dims[0]:5.1f}×{dims[1]:5.1f}×{dims[2]:4.1f}m  "
              f"{n_az:2d} zones  {n_kw:2d} keywords")


if __name__ == "__main__":
    main()
