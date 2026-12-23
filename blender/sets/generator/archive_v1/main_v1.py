import argparse
import asyncio
import os
import re
import shutil
import sys
import time
import json
from dotenv import load_dotenv
from pathlib import Path

# Ensure we can import from the current directory
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(line_buffering=True)
        sys.stderr.reconfigure(line_buffering=True)
    except Exception:
        pass

from google.antigravity import policy
from google.antigravity.types import Image
from agent_config import (
    OVERLORD_AUTO_BUDGET,
    create_agent_config,
    gemini_cache_off_http_options,
    resolve_overlord_auto_budget,
    RobustAgent,
)
from ollama_adapter import (
    _normalize_local_model_id,
    collect_local_ollama_models,
    encode_image_for_ollama,
    is_ollama_cloud_model,
    ollama_chat,
    prepare_gpu_for_ollama,
    resolve_overlord_model_target,
    unload_local_ollama_model,
)
from tools import create_tools, reset_session_turn_state, search_asset_catalog, set_session_phase
from finalize import finalize_set, get_blender_path
from verify_scene import verify_scene, apply_deterministic_findings
from sim_metrics import SessionMetricsTracker, extract_warning_codes_from_vr
from hero_prop_slots import build_slot_expectations, evaluate_slot_expectations
from system_prompt import get_system_prompt_with_archetypes
from location_layouts import (
    resolve_location_layout,
    format_layout_instructions_for_prompt,
    audit_and_normalize_set_spec
)
import subprocess

def extract_object_inventory(
    blend_path: str,
    blender_path: str,
    set_spec: dict | None = None,
    *,
    audit_candidates_out: list[dict] | None = None,
) -> tuple[list[str], list[str]]:
    """Runs a quick headless Blender command to list all object names and run deterministic scene audits.

    Audits: light bounds, door grounding, wall overlaps, floating props, light-proximity blowouts, and
    (when `set_spec` is given) hero-prop surface slots against the spec (HERO_PROP_SLOT_WARNING).
    """
    if not os.path.exists(blend_path):
        return [], []

    slot_expectations = build_slot_expectations(set_spec) if set_spec else []
    hero_prop_names = sorted({e.blender_name for e in slot_expectations})
    spec_hero_names = []
    if isinstance(set_spec, dict):
        for hp in (set_spec.get("hero_props") or []):
            if not isinstance(hp, dict):
                continue
            pl = hp.get("placement") if isinstance(hp.get("placement"), dict) else {}
            if str(pl.get("type", "")).strip().lower() == "held":
                continue
            hname = hp.get("blender_name") or hp.get("id")
            if hname:
                spec_hero_names.append(str(hname))
    all_hero_prop_names = sorted({*hero_prop_names, *spec_hero_names})

    script_content = (
        "import bpy\n"
        "import json\n"
        "import os\n"
        "import mathutils\n"
        f"HERO_PROP_NAMES = {json.dumps(hero_prop_names)}\n"
        f"ALL_HERO_PROP_NAMES = {json.dumps(all_hero_prop_names)}\n"
        "\n"
        "print('OBJECTS_START')\n"
        "for obj in bpy.data.objects:\n"
        "    print(obj.name)\n"
        "print('OBJECTS_END')\n"
        "\n"
        "def _surf_xy_area(obj):\n"
        "    bb = getattr(obj, 'bound_box', None) or []\n"
        "    if not bb:\n"
        "        return 0.0\n"
        "    xs, ys = [], []\n"
        "    for v in bb:\n"
        "        wv = obj.matrix_world @ mathutils.Vector(v)\n"
        "        xs.append(wv.x)\n"
        "        ys.append(wv.y)\n"
        "    return max(0.0, max(xs) - min(xs)) * max(0.0, max(ys) - min(ys))\n"
        "\n"
        "def _pick_primary_surface(keyword):\n"
        "    non_ext = [\n"
        "        obj for obj in bpy.data.objects\n"
        "        if obj.type == 'MESH' and keyword in obj.name.lower()\n"
        "        and not any('exterior' in c.name.lower() or '07_' in c.name for c in obj.users_collection)\n"
        "    ]\n"
        "    cands = non_ext or [\n"
        "        obj for obj in bpy.data.objects\n"
        "        if obj.type == 'MESH' and keyword in obj.name.lower()\n"
        "    ]\n"
        "    if not cands:\n"
        "        return None\n"
        "    for tier in (\n"
        "        [o for o in cands if o.name.lower() == keyword],\n"
        "        [o for o in cands if any('01_shell' in c.name.lower() for c in o.users_collection)],\n"
        "        cands,\n"
        "    ):\n"
        "        if tier:\n"
        "            tier.sort(key=_surf_xy_area, reverse=True)\n"
        "            return tier[0]\n"
        "    return None\n"
        "\n"
        "def validate_scene_lighting():\n"
        "    primary_floor = _pick_primary_surface('floor')\n"
        "    min_x = min_y = float('inf')\n"
        "    max_x = max_y = float('-inf')\n"
        "    floor_top_z = 0.0\n"
        "    if primary_floor is not None:\n"
        "        fz_vals = []\n"
        "        for vertex in primary_floor.bound_box:\n"
        "            w_vert = primary_floor.matrix_world @ mathutils.Vector(vertex)\n"
        "            min_x = min(min_x, w_vert.x)\n"
        "            min_y = min(min_y, w_vert.y)\n"
        "            max_x = max(max_x, w_vert.x)\n"
        "            max_y = max(max_y, w_vert.y)\n"
        "            fz_vals.append(w_vert.z)\n"
        "        if fz_vals:\n"
        "            floor_top_z = max(fz_vals)\n"
        "            if floor_top_z > 0.5:\n"
        "                print(f\"FLOOR_DATUM_WARNING: Primary playable floor '{primary_floor.name}' has its top surface at Z={floor_top_z:.2f}m instead of Z=0.00m! Shift the entire playable deck, doors, props, and action zones down so the walking surface sits at Z=0.00m (for rooftops/upper floors, place lower building facades/street in 07_Exterior at negative Z).\")\n"
        "    else:\n"
        "        shell_objs = [obj for obj in bpy.data.objects if obj.type == 'MESH' and not ('exterior' in obj.name.lower() or 'ground' in obj.name.lower())]\n"
        "        if not shell_objs: return\n"
        "        for obj in shell_objs:\n"
        "            for vertex in obj.bound_box:\n"
        "                w_vert = obj.matrix_world @ mathutils.Vector(vertex)\n"
        "                min_x = min(min_x, w_vert.x)\n"
        "                min_y = min(min_y, w_vert.y)\n"
        "                max_x = max(max_x, w_vert.x)\n"
        "                max_y = max(max_y, w_vert.y)\n"
        "    \n"
        "    primary_ceiling = _pick_primary_surface('ceiling')\n"
        "    min_z = 0.0\n"
        "    max_z = 3.0\n"
        "    if primary_ceiling is not None:\n"
        "        max_z = float('-inf')\n"
        "        for vertex in primary_ceiling.bound_box:\n"
        "            w_vert = primary_ceiling.matrix_world @ mathutils.Vector(vertex)\n"
        "            max_z = max(max_z, w_vert.z)\n"
        "    else:\n"
        "        _spec_cands = []\n"
        "        _bfp = getattr(bpy.data, 'filepath', '') or ''\n"
        "        if _bfp: _spec_cands.append(os.path.join(os.path.dirname(os.path.abspath(_bfp)), 'set_spec.json'))\n"
        "        _spec_cands.append(os.path.join(os.getcwd(), 'set_spec.json'))\n"
        "        for _sp in _spec_cands:\n"
        "            if os.path.exists(_sp):\n"
        "                try:\n"
        "                    with open(_sp, 'r', encoding='utf-8') as _sf:\n"
        "                        _sd = json.load(_sf)\n"
        "                    _dims = _sd.get('dimensions_m') if isinstance(_sd, dict) else None\n"
        "                    if isinstance(_dims, (list, tuple)) and len(_dims) >= 3 and float(_dims[2]) > max_z:\n"
        "                        max_z = float(_dims[2])\n"
        "                    break\n"
        "                except Exception:\n"
        "                    pass\n"
        "    \n"
        "    epsilon = 0.05\n"
        "    print('LIGHTING_VALIDATION_START')\n"
        "    for obj in bpy.data.objects:\n"
        "        if obj.type == 'LIGHT' and obj.data.type != 'SUN':\n"
        "            is_ext = any('exterior' in c.name.lower() or '07_' in c.name for c in obj.users_collection)\n"
        "            if is_ext: continue\n"
        "            loc = obj.matrix_world.to_translation()\n"
        "            out_x = loc.x < (min_x - epsilon) or loc.x > (max_x + epsilon)\n"
        "            out_y = loc.y < (min_y - epsilon) or loc.y > (max_y + epsilon)\n"
        "            out_z = loc.z < (min_z - epsilon) or loc.z > (max_z + epsilon)\n"
        "            if out_x or out_y or out_z:\n"
        "                print(f\"LIGHTING_VALIDATION_WARNING: Light '{obj.name}' is placed at ({loc.x:.2f}, {loc.y:.2f}, {loc.z:.2f}), outside room interior boundaries (X: {min_x:.2f}..{max_x:.2f}, Y: {min_y:.2f}..{max_y:.2f}, Z: {min_z:.2f}..{max_z:.2f}). Move it inside the room!\")\n"
        "    print('LIGHTING_VALIDATION_END')\n"
        "    return min_x, max_x, min_y, max_y, min_z, max_z\n"
        "\n"
        "VALID_ENTITY_KINDS = {'shell', 'wall_mounted', 'ceiling_mounted', 'floor_standing', 'surface_resting', 'action_zone', 'hero_prop', 'internal_helper'}\n"
        "def _resolve_entity_kind(obj):\n"
        "    curr = obj\n"
        "    root = obj\n"
        "    while curr is not None:\n"
        "        ek = curr.get('entity_kind') if hasattr(curr, 'get') else None\n"
        "        if isinstance(ek, str) and ek in VALID_ENTITY_KINDS:\n"
        "            return ek\n"
        "        root = curr\n"
        "        curr = getattr(curr, 'parent', None)\n"
        "    if bool(root.get('is_action_zone')): return 'action_zone'\n"
        "    if bool(root.get('is_hero_prop')) or bool(root.get('is_movable_prop')): return 'hero_prop'\n"
        "    cnames = [c.name.lower() for c in getattr(obj, 'users_collection', []) or []]\n"
        "    if any('07_exterior' in cn for cn in cnames): return 'internal_helper'\n"
        "    if any('01_shell' in cn for cn in cnames) and root.parent is None: return 'shell'\n"
        "    return None\n"
        "\n"
        "def _box_of_meshes(meshes):\n"
        "    xs, ys, zs = [], [], []\n"
        "    for m in meshes:\n"
        "        for v in m.bound_box:\n"
        "            wv = m.matrix_world @ mathutils.Vector(v)\n"
        "            xs.append(wv.x); ys.append(wv.y); zs.append(wv.z)\n"
        "    if not xs:\n"
        "        return None\n"
        "    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))\n"
        "\n"
        "def _boxes_touch(a, b, tol=0.10, z_tol=None):\n"
        "    zt = tol if z_tol is None else z_tol\n"
        "    return (\n"
        "        a[0] <= b[1] + tol and a[1] >= b[0] - tol and\n"
        "        a[2] <= b[3] + tol and a[3] >= b[2] - tol and\n"
        "        a[4] <= b[5] + zt and a[5] >= b[4] - zt\n"
        "    )\n"
        "\n"
        "CORE_DOOR_SKIP = ('zone', 'marker', 'camera', 'switch', 'outlet', 'vent', 'threshold', 'sill')\n"
        "def validate_scene_doors(min_z_floor=0.0, room_bounds=None, audit_candidates=None):\n"
        "    door_objs = [obj for obj in bpy.data.objects if 'door' in obj.name.lower() and not any(ign in obj.name.lower() for ign in CORE_DOOR_SKIP)]\n"
        "    checked_doors = set()\n"
        "    assemblies = []\n"
        "    grounded_door_boxes = []\n"
        "    for d in door_objs:\n"
        "        root_obj = d\n"
        "        while root_obj.parent:\n"
        "            root_obj = root_obj.parent\n"
        "        root_name = root_obj.name\n"
        "        if root_name in checked_doors: continue\n"
        "        checked_doors.add(root_name)\n"
        "        ek = _resolve_entity_kind(root_obj) or _resolve_entity_kind(d)\n"
        "        if ek in ('wall_mounted', 'ceiling_mounted', 'action_zone', 'internal_helper', 'surface_resting', 'hero_prop'):\n"
        "            continue\n"
        "        if any(ign in root_name.lower() for ign in CORE_DOOR_SKIP): continue\n"
        "        meshes = [o for o in ([root_obj] + list(root_obj.children_recursive)) if o.type == 'MESH']\n"
        "        if not meshes: continue\n"
        "        box = _box_of_meshes(meshes)\n"
        "        if box is None: continue\n"
        "        colls = [c.name for c in (getattr(root_obj, 'users_collection', None) or [])]\n"
        "        assemblies.append((root_name, box, ek, colls))\n"
        "        if box[4] <= min_z_floor + 0.10:\n"
        "            grounded_door_boxes.append(box)\n"
        "    max_z = room_bounds[5] if room_bounds and len(room_bounds) >= 6 else None\n"
        "    for root_name, box, ek, colls in assemblies:\n"
        "        d_min_z = box[4]\n"
        "        if d_min_z <= min_z_floor + 0.10: continue\n"
        "        if any(_boxes_touch(box, gd_box, tol=0.15) for gd_box in grounded_door_boxes):\n"
        "            continue\n"
        "        if max_z is not None and box[5] >= max_z - 0.15:\n"
        "            continue\n"
        "        msg = f\"DOOR_ELEVATION_WARNING: Door assembly '{root_name}' is floating at Z={d_min_z:.2f}m above floor level {min_z_floor:.2f}m! Doorways MUST rest flush on the floor (Z=0.0m); if this is wall-mounted door hardware/trim, parent it to the grounded door root or set obj['entity_kind'] = 'wall_mounted'.\"\n"
        "        print(msg)\n"
        "        if audit_candidates is not None:\n"
        "            audit_candidates.append({\n"
        "                'code': 'DOOR_ELEVATION_WARNING',\n"
        "                'warning': msg,\n"
        "                'name': root_name,\n"
        "                'collections': colls,\n"
        "                'size_m': [round(box[1] - box[0], 3), round(box[3] - box[2], 3), round(box[5] - box[4], 3)],\n"
        "                'z_min': round(d_min_z, 3),\n"
        "                'dist_to_wall_m': 0.0 if room_bounds else None,\n"
        "                'dist_to_ceiling_m': round(max(0.0, max_z - box[5]), 3) if max_z is not None else None,\n"
        "                'entity_kind': ek,\n"
        "            })\n"
        "\n"
        "def _is_container_parent(obj):\n"
        "    if obj is None:\n"
        "        return True\n"
        "    nl = str(getattr(obj, 'name', '') or '').lower().strip()\n"
        "    if 'gltf' in nl or 'sketchfab' in nl:\n"
        "        return False\n"
        "    return (\n"
        "        nl in ('scene', 'scene collection', 'master collection')\n"
        "        or nl.startswith(('01_shell', '02_architecture', '04_furniture', '05_props', '06_lighting', '07_cameras', '08_dynamic_props', 'collection'))\n"
        "    )\n"
        "\n"
        "def _shares_hierarchy(a, b):\n"
        "    if a is None or b is None:\n"
        "        return False\n"
        "    if a is b:\n"
        "        return True\n"
        "    for start, target in ((a, b), (b, a)):\n"
        "        seen = set()\n"
        "        cur = getattr(start, 'parent', None)\n"
        "        while cur is not None and id(cur) not in seen:\n"
        "            if cur is target:\n"
        "                return True\n"
        "            seen.add(id(cur))\n"
        "            cur = getattr(cur, 'parent', None)\n"
        "    return False\n"
        "\n"
        "def validate_wall_overlaps(min_x, max_x, min_y, max_y):\n"
        "    wall_keywords = ['baffle', 'foam', 'cork', 'evidence', 'plaque', 'art', 'shelf', 'bookshelf', 'cabinet', 'clock']\n"
        "    ignore_keywords = ['baseboard', 'crown', 'rail', 'wall_', 'sill', 'lintel', 'conduit', 'beam', 'floor', 'ceiling']\n"
        "    exempt_cats = {'outlet', 'switch', 'vent', 'molding_rail', 'doorway', 'blinds'}\n"
        "    wall_items = []\n"
        "    seen_groups = set()\n"
        "    for obj in bpy.data.objects:\n"
        "        if any('prototype' in c.name.lower() or c.name.startswith('_') for c in obj.users_collection): continue\n"
        "        root = obj\n"
        "        while root.parent and not _is_container_parent(root.parent):\n"
        "            root = root.parent\n"
        "        if root.name in seen_groups: continue\n"
        "        ek = _resolve_entity_kind(root) or _resolve_entity_kind(obj)\n"
        "        w_cat = str(root.get('wall_category', '')).lower()\n"
        "        name_lower = obj.name.lower()\n"
        "        root_lower = root.name.lower()\n"
        "        if w_cat in exempt_cats: continue\n"
        "        if ek is not None:\n"
        "            if not (ek == 'wall_mounted' or w_cat == 'radiator' or (ek == 'floor_standing' and any(k in root_lower or k in name_lower for k in ('shelf', 'bookshelf', 'bookcase', 'cabinet')))): continue\n"
        "        else:\n"
        "            if any(ign in name_lower or ign in root_lower for ign in ignore_keywords): continue\n"
        "            if not any(kw in name_lower or kw in root_lower for kw in wall_keywords): continue\n"
        "        seen_groups.add(root.name)\n"
        "        meshes = [o for o in ([root] + list(root.children_recursive)) if o.type == 'MESH']\n"
        "        if not meshes: continue\n"
        "        coords_x, coords_y, coords_z = [], [], []\n"
        "        for m in meshes:\n"
        "            for v in m.bound_box:\n"
        "                wv = m.matrix_world @ mathutils.Vector(v)\n"
        "                coords_x.append(wv.x)\n"
        "                coords_y.append(wv.y)\n"
        "                coords_z.append(wv.z)\n"
        "        ox_min, ox_max = min(coords_x), max(coords_x)\n"
        "        oy_min, oy_max = min(coords_y), max(coords_y)\n"
        "        oz_min, oz_max = min(coords_z), max(coords_z)\n"
        "        dist_north = abs(max_y - oy_max)\n"
        "        dist_south = abs(oy_min - min_y)\n"
        "        dist_east = abs(max_x - ox_max)\n"
        "        dist_west = abs(ox_min - min_x)\n"
        "        min_dist = min(dist_north, dist_south, dist_east, dist_west)\n"
        "        if min_dist > 0.45: continue\n"
        "        if min_dist == dist_east:\n"
        "            wall_items.append((root.name, 'East', (oy_min, oy_max), (oz_min, oz_max), root))\n"
        "        elif min_dist == dist_west:\n"
        "            wall_items.append((root.name, 'West', (oy_min, oy_max), (oz_min, oz_max), root))\n"
        "        elif min_dist == dist_north:\n"
        "            wall_items.append((root.name, 'North', (ox_min, ox_max), (oz_min, oz_max), root))\n"
        "        else:\n"
        "            wall_items.append((root.name, 'South', (ox_min, ox_max), (oz_min, oz_max), root))\n"
        "    for i in range(len(wall_items)):\n"
        "        for j in range(i + 1, len(wall_items)):\n"
        "            a, b = wall_items[i], wall_items[j]\n"
        "            if a[1] != b[1]: continue\n"
        "            if _shares_hierarchy(a[4], b[4]): continue\n"
        "            axis_overlap = min(a[2][1], b[2][1]) - max(a[2][0], b[2][0])\n"
        "            z_overlap = min(a[3][1], b[3][1]) - max(a[3][0], b[3][0])\n"
        "            if axis_overlap > 0.05 and z_overlap > 0.05:\n"
        "                axis_name = 'Y' if a[1] in ['East', 'West'] else 'X'\n"
        "                print(f\"WALL_COLLISION_WARNING: '{a[0]}' and '{b[0]}' on {a[1]} wall overlap in {axis_name}: [{max(a[2][0], b[2][0]):.2f}..{min(a[2][1], b[2][1]):.2f}] ({axis_overlap:.2f}m) and Z: [{max(a[3][0], b[3][0]):.2f}..{min(a[3][1], b[3][1]):.2f}] ({z_overlap:.2f}m)! Move them apart!\")\n"
        "\n"
        "def validate_fallback_proxies():\n"
        "    for obj in bpy.data.objects:\n"
        "        if obj.type != 'MESH': continue\n"
        "        mats = getattr(getattr(obj, 'data', None), 'materials', None) or ()\n"
        "        has_proxy_mat = any(getattr(m, 'name', '') == 'ProxyMat' for m in mats if m is not None)\n"
        "        if obj.name.startswith('Proxy_') or has_proxy_mat:\n"
        "            asset_file = obj.get('asset_file', 'unknown.glb')\n"
        "            print(f\"ASSET_FALLBACK_PROXY_WARNING: Object '{obj.name}' is a 1m cyan fallback proxy cube because '{asset_file}' does not exist in blender/assets/! Replace it with a real catalog filename from query_asset_catalog() or custom procedural geometry.\")\n"
        "\n"
        "def _wall_and_ceiling_dists(p_box, room_bounds):\n"
        "    if not room_bounds or len(room_bounds) < 6:\n"
        "        return None, None\n"
        "    rmin_x, rmax_x, rmin_y, rmax_y, rmin_z, rmax_z = room_bounds\n"
        "    d_west = abs(p_box[0] - rmin_x) if (rmin_x - 0.25 <= p_box[0] <= rmin_x + 0.10) else max(0.0, p_box[0] - rmin_x)\n"
        "    d_east = abs(rmax_x - p_box[1]) if (rmax_x - 0.10 <= p_box[1] <= rmax_x + 0.25) else max(0.0, rmax_x - p_box[1])\n"
        "    d_south = abs(p_box[2] - rmin_y) if (rmin_y - 0.25 <= p_box[2] <= rmin_y + 0.10) else max(0.0, p_box[2] - rmin_y)\n"
        "    d_north = abs(rmax_y - p_box[3]) if (rmax_y - 0.10 <= p_box[3] <= rmax_y + 0.25) else max(0.0, rmax_y - p_box[3])\n"
        "    dist_wall = min(d_west, d_east, d_south, d_north)\n"
        "    dist_ceil = 0.0 if (rmax_z - 0.08 <= p_box[5] <= rmax_z + 0.25) else max(0.0, rmax_z - p_box[5])\n"
        "    return dist_wall, dist_ceil\n"
        "\n"
        "def _is_attached_to_structure(pname, p_box, room_bounds, arch_boxes, tol=0.08):\n"
        "    if room_bounds and len(room_bounds) >= 6:\n"
        "        rmin_x, rmax_x, rmin_y, rmax_y, rmin_z, rmax_z = room_bounds\n"
        "        in_vspan = (p_box[4] <= rmax_z + 0.15 and p_box[5] >= rmin_z - 0.15)\n"
        "        on_wall_plane = in_vspan and (\n"
        "            (rmin_x - 0.25 <= p_box[0] <= rmin_x + 0.10) or\n"
        "            (rmax_x - 0.10 <= p_box[1] <= rmax_x + 0.25) or\n"
        "            (rmin_y - 0.25 <= p_box[2] <= rmin_y + 0.10) or\n"
        "            (rmax_y - 0.10 <= p_box[3] <= rmax_y + 0.25)\n"
        "        )\n"
        "        if on_wall_plane:\n"
        "            return True\n"
        "        on_ceiling_plane = (rmax_z - tol <= p_box[5] <= rmax_z + 0.25)\n"
        "        if on_ceiling_plane:\n"
        "            return True\n"
        "    for aname, ab in arch_boxes:\n"
        "        if aname == pname:\n"
        "            continue\n"
        "        # Require lateral/embedded overlap with structure, never hovering purely above ab[5]\n"
        "        if p_box[4] >= ab[5] - 0.01:\n"
        "            continue\n"
        "        if _boxes_touch(p_box, ab, tol=tol, z_tol=0.02):\n"
        "            return True\n"
        "    return False\n"
        "\n"
        "CORE_NON_PROP_KW = ('floor', 'ceiling', 'wall', 'door', 'window', 'win_', 'camera', 'marker', 'zone', 'proxy', 'backdrop', 'sky')\n"
        "def validate_floating_props(min_z_floor=0.0, room_bounds=None, audit_candidates=None):\n"
        "    prop_kw = ['folder', 'document', 'paper', 'mug', 'cup', 'notebook', 'pencil', 'pen', 'headphone', 'headset', 'lamp', 'monitor', 'clipboard', 'speakerphone', 'book', 'laptop', 'bottle', 'glass', 'dish', 'tray', 'plate', 'phone', 'mic', 'microphone']\n"
        "    skip_colls = ('03_lighting', '05_camera', '06_markers', '07_exterior', 'prototype')\n"
        "    props, surfaces, arch_boxes, seen = [], [], [], set()\n"
        "    all_boxes, prop_sup, root_meta = {}, {}, {}\n"
        "    for obj in bpy.data.objects:\n"
        "        cnames = [c.name.lower() for c in (getattr(obj, 'users_collection', None) or [])]\n"
        "        if any(any(sc in cn for sc in skip_colls) or cn.startswith('_') for cn in cnames): continue\n"
        "        root = obj\n"
        "        while root.parent:\n"
        "            root = root.parent\n"
        "        if root.name in seen: continue\n"
        "        ek = _resolve_entity_kind(root) or _resolve_entity_kind(obj)\n"
        "        nl = obj.name.lower()\n"
        "        r_cnames = [c.name.lower() for c in (getattr(root, 'users_collection', None) or [])]\n"
        "        if any(any(sc in cn for sc in skip_colls) or cn.startswith('_') for cn in r_cnames): continue\n"
        "        in_shell_coll = any('01_shell' in cn for cn in r_cnames)\n"
        "        in_arch_coll = any('02_architecture' in cn for cn in r_cnames)\n"
        "        if ek == 'shell' or (ek is None and in_shell_coll):\n"
        "            seen.add(root.name)\n"
        "            for sm in [o for o in ([root] + list(root.children_recursive)) if o.type == 'MESH']:\n"
        "                sml = sm.name.lower()\n"
        "                sbox = _box_of_meshes([sm])\n"
        "                if sbox is None: continue\n"
        "                if sml not in ('floor', 'ground') and not any(k in sml for k in ('floor_', 'ground_')):\n"
        "                    arch_boxes.append((sm.name, sbox))\n"
        "                if sml in ('floor', 'ceiling', 'north', 'south', 'east', 'west') or any(k in sml for k in ('ceiling', 'wall', 'backdrop', 'sky')):\n"
        "                    continue\n"
        "                if sbox[5] > min_z_floor + 0.05:\n"
        "                    all_boxes[sm.name] = sbox\n"
        "                    surfaces.append((sm.name, sbox))\n"
        "            continue\n"
        "        if ek in ('wall_mounted', 'ceiling_mounted', 'action_zone', 'internal_helper'):\n"
        "            seen.add(root.name)\n"
        "            continue\n"
        "        if ek is None and any(ign in nl or ign in root.name.lower() for ign in CORE_NON_PROP_KW):\n"
        "            if in_arch_coll:\n"
        "                meshes_a = [o for o in ([root] + list(root.children_recursive)) if o.type == 'MESH']\n"
        "                abox = _box_of_meshes(meshes_a)\n"
        "                if abox is not None and not ('floor' in nl or 'ground' in nl) and (abox[4] <= min_z_floor + 0.10 or in_shell_coll):\n"
        "                    arch_boxes.append((root.name, abox))\n"
        "            seen.add(root.name)\n"
        "            continue\n"
        "        seen.add(root.name)\n"
        "        meshes = [o for o in ([root] + list(root.children_recursive)) if o.type == 'MESH']\n"
        "        if not meshes: continue\n"
        "        box = _box_of_meshes(meshes)\n"
        "        if box is None: continue\n"
        "        all_boxes[root.name] = box\n"
        "        if in_arch_coll and box[4] <= min_z_floor + 0.10:\n"
        "            arch_boxes.append((root.name, box))\n"
        "        sup_name = str(root.get('support_object', '') if hasattr(root, 'get') else '')\n"
        "        root_meta[root.name] = (ek, sup_name, [c.name for c in (getattr(root, 'users_collection', None) or [])])\n"
        "        if ek == 'floor_standing':\n"
        "            surfaces.append((root.name, box))\n"
        "        elif ek in ('surface_resting', 'hero_prop'):\n"
        "            if sup_name in ('North', 'South', 'East', 'West'): continue\n"
        "            if sup_name: prop_sup[root.name] = sup_name\n"
        "            props.append((root.name, box))\n"
        "        else:\n"
        "            if (any(pk in nl for pk in prop_kw) or (box[1]-box[0] < 0.8 and box[3]-box[2] < 0.8 and box[5]-box[4] < 0.6)) and not any(ck in nl for ck in ['crate', 'pallet', 'trunk', 'chest', 'stand', 'pedestal', 'unit']):\n"
        "                props.append((root.name, box))\n"
        "            else:\n"
        "                surfaces.append((root.name, box))\n"
        "    for pname, p_box in props:\n"
        "        if p_box[4] <= min_z_floor + 0.05: continue\n"
        "        cx, cy = (p_box[0] + p_box[1]) / 2.0, (p_box[2] + p_box[3]) / 2.0\n"
        "        highest_z, supporter = min_z_floor, 'Floor'\n"
        "        supporters = surfaces + [(n, b) for n, b in props if n != pname]\n"
        "        if pname in prop_sup:\n"
        "            _sname = prop_sup[pname]\n"
        "            if _sname not in all_boxes:\n"
        "                _sobj = bpy.data.objects.get(_sname)\n"
        "                if _sobj is not None:\n"
        "                    _sms = [o for o in ([_sobj] + list(_sobj.children_recursive)) if o.type == 'MESH']\n"
        "                    _sbox = _box_of_meshes(_sms) if _sms else None\n"
        "                    if _sbox is not None:\n"
        "                        all_boxes[_sname] = _sbox\n"
        "            if _sname in all_boxes:\n"
        "                supporters.insert(0, (_sname, all_boxes[_sname]))\n"
        "        for sname, s_box in supporters:\n"
        "            if (s_box[0] - 0.05) <= cx <= (s_box[1] + 0.05) and (s_box[2] - 0.05) <= cy <= (s_box[3] + 0.05):\n"
        "                if s_box[5] <= p_box[4] + 0.05 and s_box[5] > highest_z:\n"
        "                    highest_z, supporter = s_box[5], sname\n"
        "        gap = p_box[4] - highest_z\n"
        "        if gap > 0.06:\n"
        "            ek_p, sup_p, colls_p = root_meta.get(pname, (None, '', []))\n"
        "            requires_horizontal_sup = (ek_p == 'surface_resting' and bool(sup_p) and sup_p not in ('North', 'South', 'East', 'West'))\n"
        "            if not requires_horizontal_sup and _is_attached_to_structure(pname, p_box, room_bounds, arch_boxes):\n"
        "                continue\n"
        "            msg = f\"FLOATING_PROP_WARNING: Prop '{pname}' is floating in mid-air at Z={p_box[4]:.2f}m (gap of {gap:.2f}m above '{supporter}' at Z={highest_z:.2f}m)! Ground it using place_on_surface() or set Z={highest_z:.2f}m (or if intentionally wall/ceiling-mounted, set obj['entity_kind'] = 'wall_mounted' or 'ceiling_mounted').\"\n"
        "            print(msg)\n"
        "            if audit_candidates is not None:\n"
        "                d_wall, d_ceil = _wall_and_ceiling_dists(p_box, room_bounds)\n"
        "                audit_candidates.append({\n"
        "                    'code': 'FLOATING_PROP_WARNING',\n"
        "                    'warning': msg,\n"
        "                    'name': pname,\n"
        "                    'collections': colls_p,\n"
        "                    'size_m': [round(p_box[1] - p_box[0], 3), round(p_box[3] - p_box[2], 3), round(p_box[5] - p_box[4], 3)],\n"
        "                    'z_min': round(p_box[4], 3),\n"
        "                    'dist_to_wall_m': round(d_wall, 3) if d_wall is not None else None,\n"
        "                    'dist_to_ceiling_m': round(d_ceil, 3) if d_ceil is not None else None,\n"
        "                    'entity_kind': ek_p,\n"
        "                })\n"
        "\n"
        "def validate_hero_prop_bounds(room_bounds, hero_names):\n"
        "    if not room_bounds or len(room_bounds) < 4:\n"
        "        return\n"
        "    min_x, max_x, min_y, max_y = room_bounds[0], room_bounds[1], room_bounds[2], room_bounds[3]\n"
        "    if min_x >= max_x or min_y >= max_y:\n"
        "        return\n"
        "    hero_name_set = {str(n).lower() for n in (hero_names or ()) if n}\n"
        "    shell_walls = []\n"
        "    for o in bpy.data.objects:\n"
        "        if o.type != 'MESH':\n"
        "            continue\n"
        "        cols_w = [c.name.lower() for c in getattr(o, 'users_collection', [])]\n"
        "        if not any('01_shell' in c for c in cols_w) or 'wall' not in o.name.lower():\n"
        "            continue\n"
        "        w_box = _box_of_meshes([o])\n"
        "        if w_box is not None and w_box[4] <= 0.50:\n"
        "            shell_walls.append((o.name, w_box))\n"
        "    checked_roots = set()\n"
        "    warned_roots = set()\n"
        "    skip_ek = {'wall_mounted', 'ceiling_mounted', 'exterior', 'action_zone', 'internal_helper', 'shell'}\n"
        "    for obj in bpy.data.objects:\n"
        "        cols_o = [c.name.lower() for c in getattr(obj, 'users_collection', [])]\n"
        "        if any('prototype' in c or c.startswith('_') or '07_' in c or 'exterior' in c for c in cols_o):\n"
        "            continue\n"
        "        root = obj\n"
        "        while root.parent and not _is_container_parent(root.parent):\n"
        "            root = root.parent\n"
        "        cols_r = [c.name.lower() for c in getattr(root, 'users_collection', [])]\n"
        "        if any('prototype' in c or c.startswith('_') or '07_' in c or 'exterior' in c for c in cols_r):\n"
        "            continue\n"
        "        if root.get('is_action_zone'):\n"
        "            continue\n"
        "        is_hero = (\n"
        "            obj.name.lower() in hero_name_set\n"
        "            or root.name.lower() in hero_name_set\n"
        "            or bool(root.get('is_hero_prop'))\n"
        "            or bool(obj.get('is_hero_prop'))\n"
        "            or _resolve_entity_kind(root) == 'hero_prop'\n"
        "            or _resolve_entity_kind(obj) == 'hero_prop'\n"
        "            or any('08_dynamic_props' in c for c in cols_o + cols_r)\n"
        "        )\n"
        "        if not is_hero or root.name in checked_roots:\n"
        "            continue\n"
        "        ek_r = _resolve_entity_kind(root) or _resolve_entity_kind(obj)\n"
        "        if ek_r in skip_ek:\n"
        "            continue\n"
        "        checked_roots.add(root.name)\n"
        "        meshes = [o for o in ([root] + list(getattr(root, 'children_recursive', []))) if o.type == 'MESH']\n"
        "        if meshes:\n"
        "            p_box = _box_of_meshes(meshes)\n"
        "            if p_box is None:\n"
        "                continue\n"
        "            px0, px1, py0, py1, pz0, pz1 = p_box\n"
        "        else:\n"
        "            t = root.matrix_world.to_translation()\n"
        "            px0 = px1 = float(t.x)\n"
        "            py0 = py1 = float(t.y)\n"
        "            pz0 = pz1 = float(t.z)\n"
        "        tol = 0.03\n"
        "        if px0 < min_x - tol or px1 > max_x + tol or py0 < min_y - tol or py1 > max_y + tol:\n"
        "            print(\n"
        "                f\"HERO_PROP_BOUNDS_WARNING: Hero prop '{root.name}' (XY=[{px0:.2f}..{px1:.2f}] x [{py0:.2f}..{py1:.2f}]) \"\n"
        "                f\"extends outside playable room shell bounds (X=[{min_x:.2f}..{max_x:.2f}], Y=[{min_y:.2f}..{max_y:.2f}]) \"\n"
        "                f\"or sits in an inaccessible annex! Move it inside the interior room bounds.\"\n"
        "            )\n"
        "            warned_roots.add(root.name)\n"
        "            continue\n"
        "        if meshes and root.name not in warned_roots:\n"
        "            for wname, wbox in shell_walls:\n"
        "                if (\n"
        "                    min(px1, wbox[1]) - max(px0, wbox[0]) > 0.03\n"
        "                    and min(py1, wbox[3]) - max(py0, wbox[2]) > 0.03\n"
        "                    and min(pz1, wbox[5]) - max(pz0, wbox[4]) > 0.03\n"
        "                ):\n"
        "                    print(\n"
        "                        f\"HERO_PROP_BOUNDS_WARNING: Hero prop '{root.name}' (XY=[{px0:.2f}..{px1:.2f}] x [{py0:.2f}..{py1:.2f}]) \"\n"
        "                        f\"clips into perimeter shell wall '{wname}'! Reposition or rotate it clear of the wall.\"\n"
        "                    )\n"
        "                    warned_roots.add(root.name)\n"
        "                    break\n"
        "\n"
        "def report_light_proximity_payload():\n"
        "    boxes = []\n"
        "    for o in bpy.data.objects:\n"
        "        if o.type != 'MESH' or o.hide_render: continue\n"
        "        colls = [c.name for c in o.users_collection]\n"
        "        if any('exterior' in c.lower() or '07_' in c for c in colls): continue\n"
        "        ws = [o.matrix_world @ mathutils.Vector(v) for v in o.bound_box]\n"
        "        boxes.append({\n"
        "            'name': o.name,\n"
        "            'bounds': [min(w.x for w in ws), max(w.x for w in ws), min(w.y for w in ws), max(w.y for w in ws), min(w.z for w in ws), max(w.z for w in ws)],\n"
        "            'collections': colls,\n"
        "            'visible_shadow': bool(getattr(o, 'visible_shadow', True)),\n"
        "        })\n"
        "    lights = []\n"
        "    for light in bpy.data.objects:\n"
        "        if light.type != 'LIGHT' or light.data.type not in ('POINT', 'SPOT') or light.hide_render: continue\n"
        "        p = light.matrix_world.to_translation()\n"
        "        fwd = (light.matrix_world.to_3x3() @ mathutils.Vector((0.0, 0.0, -1.0))).normalized()\n"
        "        lights.append({\n"
        "            'name': light.name,\n"
        "            'type': light.data.type,\n"
        "            'energy': float(light.data.energy),\n"
        "            'loc': [p.x, p.y, p.z],\n"
        "            'forward': [fwd.x, fwd.y, fwd.z],\n"
        "            'spot_size_rad': float(getattr(light.data, 'spot_size', 3.14159265)),\n"
        "        })\n"
        "    print('LIGHT_PROXIMITY_PAYLOAD_JSON: ' + json.dumps({'lights': lights, 'boxes': boxes}))\n"
        "\n"
        "def report_hero_prop_positions(names):\n"
        "    positions = {}\n"
        "    for name in names:\n"
        "        obj = bpy.data.objects.get(name)\n"
        "        if obj is None: continue\n"
        "        meshes = [o for o in ([obj] + list(obj.children_recursive)) if o.type == 'MESH']\n"
        "        if meshes:\n"
        "            ws = [m.matrix_world @ mathutils.Vector(v) for m in meshes for v in m.bound_box]\n"
        "            positions[name] = [(min(w.x for w in ws) + max(w.x for w in ws)) / 2.0, (min(w.y for w in ws) + max(w.y for w in ws)) / 2.0]\n"
        "        else:\n"
        "            t = obj.matrix_world.to_translation()\n"
        "            positions[name] = [t.x, t.y]\n"
        "    print('HERO_PROP_POSITIONS_JSON: ' + json.dumps(positions))\n"
        "\n"
        "try:\n"
        "    report_hero_prop_positions(HERO_PROP_NAMES)\n"
        "except Exception as e_pos:\n"
        "    print(f'HERO_PROP_POSITIONS_FAILED: {e_pos}')\n"
        "try:\n"
        "    report_light_proximity_payload()\n"
        "except Exception as e_prox:\n"
        "    print(f'LIGHT_PROXIMITY_VALIDATION_FAILED: {e_prox}')\n"
        "\n"
        "try:\n"
        "    audit_candidates = []\n"
        "    validate_fallback_proxies()\n"
        "    bounds = validate_scene_lighting()\n"
        "    if bounds:\n"
        "        validate_scene_doors(bounds[4], room_bounds=bounds, audit_candidates=audit_candidates)\n"
        "        validate_wall_overlaps(bounds[0], bounds[1], bounds[2], bounds[3])\n"
        "        validate_floating_props(bounds[4], room_bounds=bounds, audit_candidates=audit_candidates)\n"
        "        validate_hero_prop_bounds(bounds, ALL_HERO_PROP_NAMES)\n"
        "        if audit_candidates:\n"
        "            print('AUDIT_CANDIDATES_JSON: ' + json.dumps(audit_candidates))\n"
        "        try:\n"
        "            from scene_lib import validate_interactive_prop_facing\n"
        "            validate_interactive_prop_facing(auto_correct=False)\n"
        "        except Exception as e_facing:\n"
        "            pass\n"
        "except Exception as e:\n"
        "    print(f'LIGHTING_VALIDATION_FAILED: {e}')\n"
        "    print(f'SCENE_VALIDATION_FAILED: {e}')\n"
        "print('LIGHTING_VALIDATION_END')\n"
        "print('SCENE_VALIDATION_END')\n"
    )
    
    session_dir = os.path.dirname(blend_path)
    temp_script = os.path.join(session_dir, "extract_objects_temp.py")
    objects = []
    warnings = []
    try:
        with open(temp_script, "w", encoding="utf-8") as f:
            f.write(script_content)
        
        result = subprocess.run(
            [blender_path, "-b", blend_path, "-P", temp_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=15,
        )
        
        if os.path.exists(temp_script):
            os.remove(temp_script)
            
        stdout = result.stdout
        if "OBJECTS_START" in stdout and "OBJECTS_END" in stdout:
            start_idx = stdout.find("OBJECTS_START") + len("OBJECTS_START")
            end_idx = stdout.find("OBJECTS_END")
            lines = stdout[start_idx:end_idx].strip().split("\n")
            objects = [line.strip() for line in lines if line.strip()]
            
        payload_prefixes = (
            HERO_PROP_POSITIONS_PREFIX,
            LIGHT_PROXIMITY_PAYLOAD_PREFIX,
            AUDIT_CANDIDATES_PREFIX,
        )
        if "LIGHTING_VALIDATION_START" in stdout and "LIGHTING_VALIDATION_END" in stdout:
            start_idx = stdout.find("LIGHTING_VALIDATION_START") + len("LIGHTING_VALIDATION_START")
            end_idx = stdout.find("LIGHTING_VALIDATION_END")
            lines = stdout[start_idx:end_idx].strip().split("\n")
            for line in lines:
                line_str = line.strip()
                if (
                    line_str
                    and "WARNING" in line_str
                    and not line_str.startswith("===")
                    and not line_str.startswith(payload_prefixes)
                    and line_str not in warnings
                ):
                    warnings.append(line_str)
        for line in stdout.splitlines():
            line_str = line.strip()
            if line_str.startswith(HERO_PROP_POSITIONS_PREFIX) and slot_expectations:
                positions = json.loads(line_str[len(HERO_PROP_POSITIONS_PREFIX):])
                warnings.extend(evaluate_slot_expectations(
                    slot_expectations, {name: (xy[0], xy[1]) for name, xy in positions.items()}
                ))
            elif line_str.startswith(LIGHT_PROXIMITY_PAYLOAD_PREFIX):
                prox_payload = json.loads(line_str[len(LIGHT_PROXIMITY_PAYLOAD_PREFIX):])
                warnings.extend(evaluate_light_proximity_warnings(
                    prox_payload.get("lights", []),
                    prox_payload.get("boxes", []),
                ))
            elif line_str.startswith(AUDIT_CANDIDATES_PREFIX):
                if audit_candidates_out is not None:
                    cands = json.loads(line_str[len(AUDIT_CANDIDATES_PREFIX):])
                    if isinstance(cands, list):
                        audit_candidates_out.extend(cands)
            elif "WARNING" in line_str and not line_str.startswith("==="):
                if line_str not in warnings:
                    warnings.append(line_str)
    except Exception as e:
        print(f"[Warning] Failed to extract object inventory: {e}")
        if os.path.exists(temp_script):
            try:
                os.remove(temp_script)
            except Exception:
                pass
    return objects, warnings


HERO_PROP_POSITIONS_PREFIX = "HERO_PROP_POSITIONS_JSON: "
LIGHT_PROXIMITY_PAYLOAD_PREFIX = "LIGHT_PROXIMITY_PAYLOAD_JSON: "
AUDIT_CANDIDATES_PREFIX = "AUDIT_CANDIDATES_JSON: "


def evaluate_light_proximity_warnings(lights: list[dict], boxes: list[dict]) -> list[str]:
    """Flags unshielded POINT/SPOT lights placed close enough to non-luminaire surfaces to blow them out."""
    import math

    housing_kw = (
        "lamp", "sconce", "troffer", "fixture", "bulb", "tube", "shade",
        "pendant", "chandelier", "lantern", "cage", "reflector", "diffuser",
        "canopy", "droprod",
    )
    filtered_boxes = []
    for box in boxes:
        bname = str(box.get("name", ""))
        bname_l = bname.lower()
        colls = [str(c) for c in box.get("collections", [])]
        if any("exterior" in c.lower() or "07_" in c or "03_lighting" in c.lower() or c.lower().startswith("lighting_") for c in colls):
            continue
        if box.get("visible_shadow") is False:
            continue
        if any(k in bname_l for k in housing_kw):
            continue
        bounds = box.get("bounds")
        if not bounds or len(bounds) < 6:
            continue
        filtered_boxes.append((bname, tuple(float(v) for v in bounds[:6])))

    warnings: list[str] = []
    for light in lights:
        lname = str(light.get("name", ""))
        ltype = str(light.get("type", "")).upper()
        if ltype not in ("POINT", "SPOT") or any(k in lname.lower() for k in housing_kw):
            continue
        energy = float(light.get("energy", 0.0))
        px, py, pz = (float(v) for v in light.get("loc", (0.0, 0.0, 0.0)))
        fwd = light.get("forward", (0.0, 0.0, -1.0))
        fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2])
        f_norm = math.sqrt(fx * fx + fy * fy + fz * fz) or 1.0
        fx, fy, fz = fx / f_norm, fy / f_norm, fz / f_norm
        spot_half_rad = min(math.pi * 0.5, float(light.get("spot_size_rad", math.pi)) * 0.5 + 0.20)
        cos_limit = math.cos(spot_half_rad)

        nearest_name, nearest_d = None, float("inf")
        for bname, (x0, x1, y0, y1, z0, z1) in filtered_boxes:
            if x0 <= px <= x1 and y0 <= py <= y1 and z0 <= pz <= z1:
                continue  # light housed inside this mesh
            cx = min(max(px, x0), x1)
            cy = min(max(py, y0), y1)
            cz = min(max(pz, z0), z1)
            vx, vy, vz = cx - px, cy - py, cz - pz
            d = math.sqrt(vx * vx + vy * vy + vz * vz)
            if ltype == "SPOT" and d > 1e-5:
                cos_ang = (vx * fx + vy * fy + vz * fz) / d
                if cos_ang < cos_limit:
                    continue  # outside or behind spotlight cone
            if d < nearest_d:
                nearest_name, nearest_d = bname, d

        if nearest_name is None:
            continue
        irradiance = energy / (4.0 * math.pi * max(nearest_d, 0.01) ** 2)
        if irradiance > 100.0:
            warnings.append(
                f"LIGHT_PROXIMITY_BLOWOUT_WARNING: Light '{lname}' ({energy:.1f}W) is {nearest_d:.3f}m from "
                f"'{nearest_name}' (~{irradiance:.0f} W/m2), which blows it out to solid white. Replace it with an "
                f"emissive material on the prop, or move the light at least 0.15m away / lower its energy."
            )
    return warnings


# Load environment variables
workspace_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
load_dotenv(os.path.join(workspace_dir, ".env"))

async def describe_screenshot(
    image_path: str,
    api_key: str,
    *,
    provider: str = "gemini",
    model_name: str | None = None,
    local_ollama_models: list[str] | None = None,
) -> str:
    print("[Project Overlord] Generating description for the custom screenshot...")
    prompt = (
        "You are a 3D scene design critic. Look at this screenshot of the Blender 3D viewport. "
        "Describe the scene layout, composition, lighting, materials, and any spatial relationships "
        "or issues (such as misalignment, gaps, incorrect scaling, or camera framing issues) "
        "that need attention. Be concise and technical, focusing on details that will help a 3D developer "
        "or agent correct the scene."
    )
    eff_provider = (provider or "gemini").strip().lower()
    if eff_provider in ("ollama", "ollama-cloud"):
        try:
            v_model = model_name or resolve_overlord_model_target("vision", provider=eff_provider)["model"]
            b64 = encode_image_for_ollama(image_path, max_edge=1280)
            norm_v = _normalize_local_model_id(v_model)
            should_swap_vram = not is_ollama_cloud_model(v_model)
            has_other_local_model = any(
                not is_ollama_cloud_model(m) and _normalize_local_model_id(m) not in ("", norm_v)
                for m in (local_ollama_models or [])
            )
            if should_swap_vram:
                prepare_gpu_for_ollama(v_model, local_ollama_models=local_ollama_models)
            try:
                res = await asyncio.to_thread(
                    ollama_chat,
                    v_model,
                    [{"role": "user", "content": prompt, "images": [b64]}],
                    think=False,
                )
            finally:
                if should_swap_vram and has_other_local_model:
                    unload_local_ollama_model(v_model)
            description = str(res.get("text") or "").strip()
            print(f"\n[Screenshot Analysis]:\n{description}\n")
            return description
        except Exception as e:
            print(f"Warning: Failed to generate screenshot description via Ollama ({e})")
            return None
    try:
        from google import genai
        from PIL import Image as PILImage
        
        client = genai.Client(api_key=api_key, http_options={"timeout": 120_000})
        pil_img = PILImage.open(image_path)
        
        loop = asyncio.get_event_loop()
        def call_gemini():
            from google.genai import types
            desc_model = model_name or os.environ.get('GEMINI_MODEL', 'gemini-helium')
            cfg_kwargs = {
                "thinking_config": types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
            }
            cache_http = gemini_cache_off_http_options(desc_model)
            if cache_http is not None:
                cfg_kwargs["http_options"] = cache_http
            response = client.models.generate_content(
                model=desc_model,
                contents=[pil_img, prompt],
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
            return response.text.strip()
            
        description = await asyncio.wait_for(
            loop.run_in_executor(None, call_gemini),
            timeout=125.0,
        )
        print(f"\n[Screenshot Analysis]:\n{description}\n")
        return description
    except Exception as e:
        print(f"Warning: Failed to generate screenshot description ({e})")
        return None

def check_btw_trigger(user_input: str) -> tuple[bool, str]:
    triggers = [
        "/btw",
        "btw",
        "by the way",
        "side question",
        "quick question",
        "unrelated but",
        "off-topic but",
        "while I have you"
    ]
    lower_input = user_input.lower()
    for trigger in triggers:
        if lower_input.startswith(trigger):
            remainder = user_input[len(trigger):]
            if not remainder or remainder[0].isspace() or remainder[0] in [",", ":", "-", "?", "!"]:
                question = remainder.strip()
                while question and (question[0] in [",", ":", "-", "?", "!"] or question[0].isspace()):
                    question = question[1:].strip()
                return True, question
    return False, ""

async def handle_btw_command(
    question: str,
    api_key: str,
    *,
    provider: str = "gemini",
    model_name: str | None = None,
):
    print("[Project Overlord] Answering side question...")
    system_instruction = (
        "You are a helpful AI assistant. The user is asking a quick side question in the middle of a 3D set design task.\n\n"
        "Follow these rules strictly:\n"
        "1. Answer the side question directly and concisely. Lead with the answer. Match the depth to the question.\n"
        "2. Keep it focused and brief. Avoid fluff, filler, or over-explaining.\n"
        "3. Do not mention or summarize the main 3D design task."
    )
    eff_provider = (provider or "gemini").strip().lower()
    if eff_provider in ("ollama", "ollama-cloud"):
        try:
            f_model = model_name or resolve_overlord_model_target("fast", provider=eff_provider)["model"]
            res = await asyncio.to_thread(
                ollama_chat,
                f_model,
                [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": question},
                ],
                think=False,
            )
            answer = str(res.get("text") or "").strip()
            print("\n" + "-" * 80)
            print(answer)
            print("-" * 80)
            print("Back to the scene design — let me know what you'd like to adjust next!")
        except Exception as e:
            print(f"Error answering side question via Ollama: {e}")
        return
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=api_key, http_options={"timeout": 90_000})
        
        loop = asyncio.get_event_loop()
        def call_gemini():
            btw_model = model_name or os.environ.get('GEMINI_FAST_MODEL', os.environ.get('GEMINI_MODEL', 'gemini-helium'))
            btw_level = types.ThinkingLevel.MINIMAL if 'flash-lite' in btw_model.lower() else types.ThinkingLevel.LOW
            cfg_kwargs = {
                "system_instruction": system_instruction,
                "thinking_config": types.ThinkingConfig(thinking_level=btw_level),
            }
            cache_http = gemini_cache_off_http_options(btw_model)
            if cache_http is not None:
                cfg_kwargs["http_options"] = cache_http
            response = client.models.generate_content(
                model=btw_model,
                contents=question,
                config=types.GenerateContentConfig(**cfg_kwargs)
            )
            return response.text.strip()
            
        answer = await asyncio.wait_for(
            loop.run_in_executor(None, call_gemini),
            timeout=95.0,
        )
        
        print("\n" + "-"*80)
        print(answer)
        print("-"*80)
        print("Back to the scene design — let me know what you'd like to adjust next!")
    except Exception as e:
        print(f"Error answering side question: {e}")

# Ordered phase definitions: id -> (display_name, description)
PHASES = [
    ("1a", "Shell & Major Assets", "Room boundaries + major furniture/appliances from GLB catalog"),
    ("1b", "Dressing Props", "All remaining decorative items from GLB catalog (bowls, plants, books, etc.)"),
    ("2", "Secondary Architecture", "Windows, arches, alcoves, architectural panels"),
    ("3", "Fine Detailing & Lighting", "Decorative molding, trims, fixture details, localized lights"),
    ("3b", "Set Realism & Environmental Stratification", "Architectural micro-infrastructure, active clutter, perimeter background depth, asymmetric styling, ephemera"),
    ("4", "Texture Synthesis & PBR", "High-res PBR textures for custom primitive surfaces"),
    ("5", "Finalization & Export", "Pipeline metadata, snap anchors, final export"),
]

def parse_phase_marker(response_text: str) -> str | None:
    """Extract a [PHASE_COMPLETE: <id>] marker from the agent's response.
    Returns the phase id string (e.g. '1a') or None if no marker found.
    """
    match = re.search(r'\[PHASE_COMPLETE:\s*(\w+)\]', response_text)
    return match.group(1) if match else None

SESSION_STATE_FILENAME = "session_state.json"


def save_session_state(session_dir: str, completed_phase_id: str | None) -> None:
    """Atomically persists completed_phase_id into `<session_dir>/session_state.json`."""
    if not session_dir:
        return
    try:
        os.makedirs(session_dir, exist_ok=True)
        path = os.path.join(session_dir, SESSION_STATE_FILENAME)
        tmp_path = f"{path}.tmp"
        payload = {"completed_phase_id": completed_phase_id}
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp_path, path)
    except Exception:
        pass


def load_session_state(session_dir: str) -> dict:
    """Loads `<session_dir>/session_state.json`, normalizing unknown phase IDs to None."""
    if not session_dir:
        return {}
    path = os.path.join(session_dir, SESSION_STATE_FILENAME)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        phase_id = data.get("completed_phase_id")
        if phase_id is not None and (not isinstance(phase_id, str) or get_phase_index(phase_id) < 0):
            data["completed_phase_id"] = None
        return data
    except Exception:
        return {}


def get_phase_index(phase_id: str) -> int:
    """Return the index of a phase_id in PHASES, or -1 if not found."""
    for i, (pid, _, _) in enumerate(PHASES):
        if pid == phase_id:
            return i
    return -1


def clamp_phase_marker(
    marker: str | None,
    current_phase_id: str | None,
    expected_next_id: str | None = None,
) -> str | None:
    """Prevents the agent from skipping phases via premature or stale [PHASE_COMPLETE: <id>] markers."""
    if not marker:
        return None
    marker_idx = get_phase_index(marker)
    if marker_idx < 0:
        return None
    if expected_next_id:
        expected_idx = get_phase_index(expected_next_id)
        if expected_idx >= 0 and marker_idx < expected_idx:
            print(
                f"[Phase Guard] Agent emitted stale [PHASE_COMPLETE: {marker}] while advancing to "
                f"Phase {expected_next_id}; ignoring stale marker."
            )
            return None
        max_allowed_idx = expected_idx
    else:
        cur_idx = get_phase_index(current_phase_id) if current_phase_id else -1
        max_allowed_idx = min(cur_idx + 1, len(PHASES) - 1)
    if max_allowed_idx >= 0 and marker_idx > max_allowed_idx:
        clamped = PHASES[max_allowed_idx][0]
        print(
            f"[Phase Guard] Agent emitted premature [PHASE_COMPLETE: {marker}] while on Phase {clamped}; "
            f"clamping to '{clamped}'."
        )
        return clamped
    return marker

def print_phase_banner(current_phase_id: str | None, has_initial_run: bool):
    """Print a phase-aware feedback banner."""
    print("\n" + "═" * 80)

    if current_phase_id and has_initial_run:
        idx = get_phase_index(current_phase_id)
        if idx >= 0:
            _, name, _ = PHASES[idx]
            print(f"  ✅ Completed: Phase {current_phase_id} — {name}")
            if idx + 1 < len(PHASES):
                next_id, next_name, next_desc = PHASES[idx + 1]
                print(f"  ⏭  Next:      Phase {next_id} — {next_name}")
                print(f"               ({next_desc})")
            else:
                print("  🏁 All phases complete — type 'approve' to export.")
        print("═" * 80)

    print("Options:")
    if not has_initial_run:
        print("  - Enter your prompt/requirements to start building the scene")
    else:
        print("  - Enter feedback to refine the current phase")
        print("  - Type 'continue' to advance to the next phase")
    print("  - Type '/screenshot <path> [feedback]' to attach a custom screenshot")
    print("  - Type '/btw <question>' to ask a quick side question")
    print("  - Type 'approve' to finalize and export the 3D set to the pipeline")
    print("  - Type 'exit' to quit without saving")
    print("═" * 80)


def find_latest_renders(
    session_dir: str, *, min_mtime: float | None = None
) -> tuple[str | None, str | None, str | None]:
    """Find the most recently modified master/establishing render files in the session directory.

    The agent may render multiple camera angles per phase (e.g. CAM_master_wide, CAM_master_reverse).
    This prioritizes the primary wide establishing camera render over auxiliary reverse/diagonal angles
    so verification inspectors evaluate the full room composition.

    Args:
        session_dir: Active Overlord session directory.
        min_mtime: Optional floor timestamp; when provided, only renders modified at or after
            ``min_mtime - 0.05`` are considered before applying camera tier priority.

    Returns:
        (render_path, overview_path, topdown_path) - any may be None if not found.
    """
    import glob
    png_files = glob.glob(os.path.join(session_dir, "*.png"))
    png_set = set(png_files)

    def _is_companion_png(path: str) -> bool:
        for suffix in ("_overview.png", "_topdown.png", "_verify.png"):
            if path.endswith(suffix):
                base = path[: -len(suffix)] + ".png"
                if base in png_set:
                    return True
                own_overview = path.replace(".png", "_overview.png")
                if own_overview not in png_set:
                    return True
        return False

    # Filter to main renders only (exclude overview/topdown companions and test files)
    main_renders = [
        f for f in png_files
        if not _is_companion_png(f)
        and not os.path.basename(f).startswith("test_")
    ]
    if min_mtime is not None:
        main_renders = [f for f in main_renders if os.path.getmtime(f) >= (min_mtime - 0.05)]
    if not main_renders:
        return None, None, None

    # Focus on the most recent batch of renders (within 180s of the newest file)
    t_max = max(os.path.getmtime(f) for f in main_renders)
    recent_renders = [f for f in main_renders if os.path.getmtime(f) >= (t_max - 180.0)]
    if not recent_renders:
        recent_renders = main_renders

    def render_priority(filepath: str) -> tuple[int, float]:
        name = os.path.basename(filepath).lower()
        is_secondary = any(neg in name for neg in [
            "reverse", "_rev", "diagonal", "_diag", "overhead", "detail", "closeup", "_cu", "door", "close_up"
        ])
        is_wide = any(pos in name for pos in ["wide", "master_wide", "establishing"])
        is_master = "master" in name and not is_secondary

        # Priority tiers (higher is better):
        # Tier 3: Explicitly wide or master establishing (e.g. phase1b_wide.png, cam_master_wide.png, final_master_render.png)
        # Tier 2: Neutral main render (e.g. render.png, render_phase1b.png) - not flagged as secondary
        # Tier 1: Secondary/auxiliary render (e.g. phase1b_reverse.png, cam_master_diagonal.png)
        if is_wide or is_master:
            tier = 3
        elif not is_secondary:
            tier = 2
        else:
            tier = 1

        return (tier, os.path.getmtime(filepath))

    # Pick the highest priority render from the recent batch
    latest = max(recent_renders, key=render_priority)

    # Derive companion overview and top-down paths (fallback to latest available companion if specific one missing)
    overview = latest.replace(".png", "_overview.png")
    if not os.path.exists(overview):
        overviews = [f for f in png_files if f.endswith("_overview.png")]
        overview = max(overviews, key=os.path.getmtime) if overviews else None

    topdown = latest.replace(".png", "_topdown.png")
    if not os.path.exists(topdown):
        topdowns = [f for f in png_files if f.endswith("_topdown.png")]
        topdown = max(topdowns, key=os.path.getmtime) if topdowns else None

    return (
        latest if os.path.exists(latest) else None,
        overview if overview and os.path.exists(overview) else None,
        topdown if topdown and os.path.exists(topdown) else None,
    )

def extract_json_from_text(text: str) -> dict | None:
    """Robustly extracts a JSON object from text (handling markdown code blocks or surrounding text)."""
    if not text:
        return None
    # 1. Try finding ```json ... ``` code blocks first
    json_blocks = re.findall(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text, re.IGNORECASE)
    for block in json_blocks:
        try:
            data = json.loads(block)
            if isinstance(data, dict) and ("zones" in data or "set_id" in data):
                return data
        except Exception:
            pass

    # 2. Try outer-most '{' and '}'
    first = text.find("{")
    last = text.rfind("}")
    if first != -1 and last > first:
        candidate = text[first:last + 1]
        try:
            data = json.loads(candidate)
            if isinstance(data, dict) and ("zones" in data or "set_id" in data):
                return data
        except Exception:
            pass

    return None

def extract_declared_zones(prompt: str, set_spec_dict: dict | None = None) -> list[dict]:
    """Extracts a list of declared zone dictionaries from either a SetSpec dict or text prompt."""
    zones = []
    if set_spec_dict and "zones" in set_spec_dict:
        for z in set_spec_dict["zones"]:
            if isinstance(z, dict) and ("id" in z or "name" in z):
                zones.append(z)
            elif isinstance(z, str):
                zones.append({"id": z})
        if zones:
            return zones

    # Text format parsing: {sofa_zone} \n posture: seated \n facing: north ...
    zone_blocks = re.findall(r"\{([a-zA-Z0-9_]+)\}\s*\n((?:\s+[a-zA-Z0-9_]+:.*?\n)+)", prompt)
    for zid, body in zone_blocks:
        zdict = {"id": zid}
        for line in body.strip().split("\n"):
            if ":" in line:
                k, v = line.split(":", 1)
                zdict[k.strip()] = v.strip()
        zones.append(zdict)
    
    return zones

def extract_declared_hero_props(prompt: str, set_spec_dict: dict | None = None) -> list[dict]:
    """Extracts hero prop definitions from SetSpec dict or text prompt, filtering out held props."""
    hero_props = []
    if set_spec_dict and "hero_props" in set_spec_dict:
        for hp in set_spec_dict["hero_props"]:
            if isinstance(hp, dict):
                placement = hp.get("placement", {})
                p_type = placement.get("type", "").lower() if isinstance(placement, dict) else str(placement).lower()
                if p_type == "held":
                    continue  # Character-held props do not require a static set empty
                hero_props.append({
                    "id": hp.get("id"),
                    "placement_type": p_type or "surface",
                    "zone": placement.get("zone", "") if isinstance(placement, dict) else "",
                    "character": placement.get("character", "") if isinstance(placement, dict) else "",
                    "prompt": hp.get("prompt", ""),
                    "role": hp.get("role", "")
                })
        if hero_props:
            return hero_props

    # Text prompt regex parsing fallback if structured JSON was not provided
    # e.g., hero_props: PACKED_LUGGAGE (floor at door_zone)
    hp_matches = re.findall(r"hero_prop[s]?:\s*([A-Z0-9_]+)\s*\((floor|surface|wall)\s+at\s+([a-zA-Z0-9_]+)\)", prompt, re.IGNORECASE)
    for pid, ptype, pzone in hp_matches:
        hero_props.append({
            "id": pid,
            "placement_type": ptype.lower(),
            "zone": pzone,
            "character": "",
            "prompt": "",
            "role": ""
        })

    return hero_props

WALL_FIXTURE_WORDS = ("wall", "switch", "outlet", "socket", "breaker", "thermostat")


def _spec_has_exterior_window(spec: dict) -> bool:
    """Returns True when the SetSpec describes genuine exterior windows (excluding interior observation/two-way glass)."""
    parts = [str(spec.get("description") or ""), str(spec.get("slug") or "")]
    walls = spec.get("walls")
    if isinstance(walls, dict):
        parts.extend(str(v) for v in walls.values())
    for z in spec.get("zones") or []:
        if isinstance(z, dict):
            parts.append(str(z.get("furniture") or ""))
            parts.append(str(z.get("role") or ""))
    joined = " ".join(parts).lower()
    if "windowless" in joined or "no windows" in joined or "no exterior window" in joined:
        return False
    # Strip interior observation / two-way window phrases before checking for exterior windows
    scrubbed = re.sub(r"(?:two[- ]way|one[- ]way|observation|viewing|vision[- ]lite)\s+(?:mirror|window|glass)", "", joined)
    return any(tok in scrubbed for tok in ("window", "skylight", "porthole", "glass_curtain"))


def is_wall_mounted_asset(asset: dict) -> bool:
    """True for wall fixtures (switch plates, outlets, breaker boxes, wall signs) that should not sit on a desk.

    Uses the catalog's own tags (e.g. light_switch.glb is tagged ['light', 'prop', 'switch'];
    on_air_sign.glb and electrical_breaker_box.glb are tagged 'wall').
    """
    tags = {str(t).lower() for t in asset.get("tags", [])}
    return any(word in tags for word in WALL_FIXTURE_WORDS)


def format_lighting_states_for_prompt(lighting_states) -> str:
    """Prompt section asking the agent to build one switchable window-light rig per time-of-day state."""
    if not lighting_states:
        return ""
    lines = [
        f"\n🌇 TIME-OF-DAY LIGHTING STATES ({len(lighting_states)}, in story order):",
    ]
    for s in lighting_states:
        lines.append(f"- {s.get('id')}: {s.get('window_kelvin')}K window light, {s.get('exterior')} exterior")
    states_literal = json.dumps(lighting_states)
    lines.append(
        "MANDATE: After building the window, call "
        f"setup_time_of_day_lighting({states_literal}, window_loc=<window centre>, window_size=(<width>, <height>), "
        "normal=<unit vector from the window into the room>, target_loc=<main action zone>) from scene_lib. "
        "It creates one switchable Lighting_State_<id> collection per state; do NOT bake several times of day into one rig."
    )
    lines.append(
        "MANDATE: Build window backdrops for the states' exteriors (is_night=True for 'night'/'dusk', False for 'day') "
        "so every state has a plausible view outside."
    )
    return "\n".join(lines)


def format_set_spec_prompt(spec: dict) -> str:
    """Formats a structured set_spec JSON dictionary into a comprehensive 3D set design prompt."""
    lines = []
    desc = spec.get("description") or spec.get("desc") or ""
    set_id = spec.get("set_id", "scene")
    lines.append(f"3D Standing Set Design Specification for '{set_id}':")
    if desc:
        lines.append(f"Scene Description: {desc}")
    if "slug" in spec:
        lines.append(f"Scene Heading: {spec['slug']}")

    trope = spec.get("cinematic_trope")
    if trope:
        lines.append(f"Cinematic Trope: {trope}")

    primary_wall = spec.get("primary_wall_material")
    ceiling_type = spec.get("ceiling_type")
    trope_dec = spec.get("trope_deconstruction")
    if isinstance(trope_dec, dict):
        arch_style = trope_dec.get("architectural_style", "")
        lighting_style = trope_dec.get("lighting_logic", "")
        if not primary_wall and arch_style:
            arch_lower = arch_style.lower()
            if "wood" in arch_lower or "walnut" in arch_lower or "mahogany" in arch_lower or "panel" in arch_lower:
                primary_wall = "wood_paneling"
            elif "brick" in arch_lower:
                primary_wall = "brick"
            elif "concrete" in arch_lower:
                primary_wall = "concrete"
            elif "plaster" in arch_lower:
                primary_wall = "plaster"
        if not ceiling_type and arch_style:
            arch_lower = arch_style.lower()
            if "drop-tile" in arch_lower or "acoustic" in arch_lower or "troffer" in arch_lower:
                ceiling_type = "drop_tile"
            elif "beam" in arch_lower:
                ceiling_type = "beams"
            elif "exposed" in arch_lower:
                ceiling_type = "exposed"

        lines.append("\nCinematic Style Blueprint:")
        if arch_style:
            lines.append(f"- Architectural Style: {arch_style}")
        if lighting_style:
            lines.append(f"- Motivated Lighting: {lighting_style}")

    if primary_wall or ceiling_type:
        lines.append("\nArchitectural Finishes & Materials Grounding:")
        if primary_wall:
            lines.append(f"- Primary Wall Material: {primary_wall} (Ensure walls use authentic PBR textures matching this finish; e.g. dark walnut wood paneling rather than flat plaster)")
        if ceiling_type:
            lines.append(f"- Ceiling Construction: {ceiling_type} (If drop_tile, construct via add_drop_tile_ceiling; NEVER use a monolithic solid-color cube)")

    dims = spec.get("dimensions_m")
    if dims and len(dims) == 3:
        lines.append(f"Room Dimensions: {dims[0]}m wide (X) x {dims[1]}m long (Y) x {dims[2]}m high (Z)")
    elif isinstance(spec.get("dimensions"), dict):
        d = spec["dimensions"]
        lines.append(f"Room Dimensions: {d.get('width', 0)}m wide (X) x {d.get('depth', 0)}m long (Y) x {d.get('height', 0)}m high (Z)")

    walls = spec.get("walls")
    if isinstance(walls, dict) and walls:
        lines.append("\nWall Architectural Features:")
        for side in ["north", "south", "east", "west"]:
            if side in walls:
                lines.append(f"- {side.capitalize()} wall: {walls[side]}")
    elif isinstance(walls, list):
        lines.append("\nWall Architectural Features:")
        for w in walls:
            lines.append(f"- Wall: {w}")

    zones = spec.get("zones", [])
    if zones:
        lines.append("\nAction Zones & Spatial Anchors:")
        for z in zones:
            if isinstance(z, dict):
                zid = z.get("id") or z.get("name", "zone")
                posture = z.get("posture", "standing")
                furn = z.get("furniture", "")
                facing = z.get("facing", "")
                wall = z.get("wall", "")
                role = z.get("role", "")
                details = [f"posture: {posture}"]
                if furn:
                    details.append(f"furniture: {furn}")
                if facing:
                    details.append(f"facing: {facing}")
                if wall:
                    details.append(f"wall: {wall}")
                if role:
                    details.append(f"role: {role}")
                lines.append(f"- {{{zid}}}: {', '.join(details)}")
            elif isinstance(z, str):
                lines.append(f"- {{{z}}}")

    hero_props = spec.get("hero_props", [])
    if hero_props:
        from previs import partition_base_set_hero_props

        is_multi = int(spec.get("merged_episode_count") or 1) > 1 or any(
            isinstance(p, dict) and int(p.get("episode_appearances") or 1) >= 2
            for p in hero_props
        )
        base_props, held_props, ephemeral_omitted = partition_base_set_hero_props(
            hero_props,
            is_multi_episode=is_multi,
        )
        rendered_props = base_props + held_props

        lines.append("\nHero Props & Physical Evidence:")
        hero_catalog_map = {
            "audio_console": ("audio_mixer.glb", 0.8, "import_glb_asset('audio_mixer.glb', name, loc, rotation_z=rot, scale=0.8)"),
            "audio_mixer": ("audio_mixer.glb", 0.8, "import_glb_asset('audio_mixer.glb', name, loc, rotation_z=rot, scale=0.8)"),
            "mixer": ("audio_mixer.glb", 0.8, "import_glb_asset('audio_mixer.glb', name, loc, rotation_z=rot, scale=0.8)"),
            "spectral_monitor": ("desktop_monitor.glb", 1.0, "import_glb_asset('desktop_monitor.glb', name, loc, rotation_z=rot) followed by apply_screen_texture(name, '//textures/monitor_spectral_fft.png', emit_strength=3.2)"),
            "monitor": ("desktop_monitor.glb", 1.0, "import_glb_asset('desktop_monitor.glb', name, loc, rotation_z=rot) followed by apply_screen_texture(name, '//textures/monitor_spectral_fft.png', emit_strength=3.2)"),
            "speakerphone": ("office_phone.glb", 1.0, "import_glb_asset('office_phone.glb', name, loc, rotation_z=rot)"),
            "phone": ("office_phone.glb", 1.0, "import_glb_asset('office_phone.glb', name, loc, rotation_z=rot)"),
            "headset": ("headphones.glb", 1.0, "import_glb_asset('headphones.glb', name, loc, rotation_z=rot)"),
            "headphones": ("headphones.glb", 1.0, "import_glb_asset('headphones.glb', name, loc, rotation_z=rot)"),
            "coffee_mug": ("ceramic_mug.glb", 0.75, "import_glb_asset('ceramic_mug.glb', name, loc, scale=0.75)"),
            "mug": ("ceramic_mug.glb", 0.75, "import_glb_asset('ceramic_mug.glb', name, loc, scale=0.75)"),
            "desk_lamp": ("black_desk_lamp.glb", 1.0, "import_glb_asset('black_desk_lamp.glb', name, loc, rotation_z=rot)"),
            "task_lamp": ("black_desk_lamp.glb", 1.0, "import_glb_asset('black_desk_lamp.glb', name, loc, rotation_z=rot)"),
            "forensic_log": ("leather_notebook.glb", 1.0, "import_glb_asset('leather_notebook.glb', name, loc) or import_glb_asset('document_file_folder.glb', name, loc)"),
            "clipboard": ("leather_notebook.glb", 1.0, "import_glb_asset('leather_notebook.glb', name, loc) or import_glb_asset('document_file_folder.glb', name, loc)"),
            "confession_sheet": ("legal_pad.glb", 1.0, "import_glb_asset('legal_pad.glb', name, loc) or import_glb_asset('document_file_folder.glb', name, loc)"),
            "statement": ("legal_pad.glb", 1.0, "import_glb_asset('legal_pad.glb', name, loc) or import_glb_asset('document_file_folder.glb', name, loc)"),
            "waiver": ("legal_pad.glb", 1.0, "import_glb_asset('legal_pad.glb', name, loc) or import_glb_asset('document_file_folder.glb', name, loc)"),
            "legal_pad": ("legal_pad.glb", 1.0, "import_glb_asset('legal_pad.glb', name, loc) or import_glb_asset('document_file_folder.glb', name, loc)"),
            "fountain_pen": ("fountain_pen.glb", 1.0, "import_glb_asset('fountain_pen.glb', name, loc)"),
            "pencil": ("pencil.glb", 1.0, "import_glb_asset('pencil.glb', name, loc)"),
            "pen": ("ballpoint_pen.glb", 1.0, "import_glb_asset('ballpoint_pen.glb', name, loc)"),
            "serving_tray": ("serving_tray.glb", 1.0, "import_glb_asset('serving_tray.glb', name, loc, rotation_z=rot)"),
            "salver": ("serving_tray.glb", 1.0, "import_glb_asset('serving_tray.glb', name, loc, rotation_z=rot)"),
            "tray": ("serving_tray.glb", 1.0, "import_glb_asset('serving_tray.glb', name, loc, rotation_z=rot)"),
            "wine_glass": ("wine_glass.glb", 1.0, "import_glb_asset('wine_glass.glb', name, loc)"),
            "champagne": ("wine_glass.glb", 1.0, "import_glb_asset('wine_glass.glb', name, loc)"),
            "flute": ("wine_glass.glb", 1.0, "import_glb_asset('wine_glass.glb', name, loc)"),
            "wine_bottle": ("wine_bottle.glb", 1.0, "import_glb_asset('wine_bottle.glb', name, loc)"),
            "decanter": ("whiskey_decanter.glb", 1.0, "import_glb_asset('whiskey_decanter.glb', name, loc)"),
            "carafe": ("carafe.glb", 1.0, "import_glb_asset('carafe.glb', name, loc)"),
            "ledger": ("ledger.glb", 1.0, "import_glb_asset('ledger.glb', name, loc, rotation_z=rot)"),
            "briefcase": ("briefcase.glb", 1.0, "import_glb_asset('briefcase.glb', name, loc, rotation_z=rot)"),
            "magnifying_glass": ("magnifying_glass.glb", 1.0, "import_glb_asset('magnifying_glass.glb', name, loc, rotation_z=rot)"),
            "loupe": ("magnifying_glass.glb", 1.0, "import_glb_asset('magnifying_glass.glb', name, loc, rotation_z=rot)"),
            "photograph": ("picture_frame.glb", 1.0, "import_glb_asset('picture_frame.glb', name, loc, rotation_z=rot)"),
            "photo": ("picture_frame.glb", 1.0, "import_glb_asset('picture_frame.glb', name, loc, rotation_z=rot)"),
            "keys": ("keys.glb", 1.0, "import_glb_asset('keys.glb', name, loc, rotation_z=rot)"),
            "key": ("keys.glb", 1.0, "import_glb_asset('keys.glb', name, loc, rotation_z=rot)"),
            "saucer": ("cup_saucer.glb", 1.0, "import_glb_asset('cup_saucer.glb', name, loc)"),
            "teacup": ("cup_saucer.glb", 1.0, "import_glb_asset('cup_saucer.glb', name, loc)"),
            "teaspoon": ("tea_spoon.glb", 1.0, "import_glb_asset('tea_spoon.glb', name, loc)"),
            "linen_cloth": ("cloth_napkins.glb", 1.0, "import_glb_asset('cloth_napkins.glb', name, loc)"),
            "napkin": ("cloth_napkins.glb", 1.0, "import_glb_asset('cloth_napkins.glb', name, loc)"),
            "butter_knife": ("knife.glb", 1.0, "import_glb_asset('knife.glb', name, loc)"),
            "knife": ("knife.glb", 1.0, "import_glb_asset('knife.glb', name, loc)"),
            "candlestick": ("candlestick.glb", 1.0, "import_glb_asset('candlestick.glb', name, loc)"),
            "candle": ("candlestick.glb", 1.0, "import_glb_asset('candlestick.glb', name, loc)"),
            "folio": ("document_file_folder.glb", 1.0, "import_glb_asset('document_file_folder.glb', name, loc, rotation_z=rot)"),
            "escrow": ("document_file_folder.glb", 1.0, "import_glb_asset('document_file_folder.glb', name, loc, rotation_z=rot)"),
            "receipt": ("document_file_folder.glb", 1.0, "import_glb_asset('document_file_folder.glb', name, loc, rotation_z=rot)"),
            "filing_cabinet": ("filing_cabinet.glb", 1.0, "import_glb_asset('filing_cabinet.glb', name, loc, scale=1.0)"),
            "waste_basket": ("waste_basket.glb", 1.0, "import_glb_asset('waste_basket.glb', name, loc)"),
        }
        for hp in rendered_props:
            if isinstance(hp, dict):
                hpid = str(hp.get("id", "PROP"))
                prompt_str = hp.get("prompt", "")
                placement = hp.get("placement", {})
                p_desc = ""
                ptype = str(hp.get("placement_type") or "surface").lower()
                if isinstance(placement, dict):
                    ptype = str(placement.get("type", ptype)).lower()
                    pzone = placement.get("zone", "")
                    psurf = placement.get("surface", "")
                    pchar = placement.get("character", "")
                    if ptype == "held":
                        p_desc = f"placement: held by {pchar}" if pchar else "placement: held"
                    else:
                        p_desc = f"placement: {ptype} at {pzone}" + (f" ({psurf})" if psurf else "")
                elif isinstance(placement, str):
                    p_desc = f"placement: {placement}"
                    if placement.strip().lower().startswith("held"):
                        ptype = "held"
                role_val = str(hp.get("role") or "").lower()
                role_str = f" [role: {hp.get('role')}]" if hp.get("role") else ""
                prompt_part = f" — {prompt_str}" if prompt_str else ""
                lines.append(f"- ${hpid.lstrip('$')}{role_str}{prompt_part} ({p_desc})")

                if ptype == "held":
                    lines.append(
                        "  🚫 HELD BY CHARACTER — DO NOT MODEL IN SET: The director pipeline attaches held personal props "
                        "directly to characters per shot; do NOT place a duplicate on tables or floors."
                    )
                    continue

                # Check for direct catalog recommendation (match whole tokens so 'phone' != 'microphone' and 'pen' != 'open')
                hpid_lower = hpid.lower().strip("$")
                prompt_lower = prompt_str.lower()
                matched_rec = None
                for k, v in hero_catalog_map.items():
                    tok_pat = rf"(?:^|[^a-z0-9]){re.escape(k)}(?:$|[^a-z0-9])"
                    if re.search(tok_pat, hpid_lower) or re.search(tok_pat, prompt_lower):
                        matched_rec = v
                        break
                if matched_rec:
                    lines.append(f"  👉 MANDATORY CATALOG ASSET: {matched_rec[2]}")
                else:
                    # Dynamic query against asset catalog
                    hpid_clean = hpid.lower().replace("_", " ").strip("$")
                    search_query = f"{hpid_clean} {prompt_str}".strip()
                    matches = search_asset_catalog(query=search_query, max_results=1)
                    is_surface_prop = ptype == "surface"
                    if matches and is_surface_prop and is_wall_mounted_asset(matches[0]):
                        # e.g. "$MUTE_SWITCH_BOX" matched light_switch.glb, a wall plate that reads as a blob on a desk
                        lines.append(
                            f"  ⚠️ NO TABLETOP CATALOG ASSET: the closest match '{matches[0]['filename']}' is a wall-mounted plate. "
                            f"Model this prop as a compact primitive enclosure resting on the surface, with any indicator lamp "
                            f"as a small emissive material (not a POINT light)."
                        )
                    elif matches:
                        top_asset = matches[0]
                        fn = top_asset["filename"]
                        dims = top_asset.get("dimensions_m", [0.0, 0.0, 0.0])
                        rec_scale = top_asset.get("recommended_scale")
                        eff = [round(float(d) * float(rec_scale), 3) for d in dims] if rec_scale else [float(d) for d in dims]
                        fn_stem = os.path.splitext(fn)[0].lower().replace("_", " ")
                        is_floor_furniture_mismatch = (
                            is_surface_prop
                            and (top_asset.get("category") == "furniture" or (eff and max(eff) > 0.95))
                            and fn_stem not in hpid_clean
                        )
                        if not is_floor_furniture_mismatch:
                            if rec_scale:
                                dim_str = f"effective dims: {eff[0]}x{eff[1]}x{eff[2]}m via auto recommended_scale={rec_scale}"
                            else:
                                dim_str = f"dims: {dims[0]}x{dims[1]}x{dims[2]}m"
                            is_screen = any(s in fn.lower() for s in ("monitor", "tv", "display", "mac_computer"))
                            if is_screen:
                                lines.append(
                                    f"  👉 MANDATORY CATALOG ASSET: import_glb_asset('{fn}', name, loc, rotation_z=rot) "
                                    f"followed by apply_screen_texture(name, texture_path) ({dim_str})"
                                )
                            else:
                                lines.append(
                                    f"  👉 MANDATORY CATALOG ASSET: import_glb_asset('{fn}', name, loc, rotation_z=rot) ({dim_str})"
                                )

                if any(doc_kw in hpid_lower or doc_kw in prompt_str.lower() for doc_kw in ("sheet", "form", "waiver", "statement", "document", "manifest", "tag", "notice", "confession")):
                    lines.append(
                        "  📄 LEGIBLE PRINTED EPHEMERA: Generate a real printed PNG via "
                        "generate_document_texture(os.path.join('textures', '<name>.png'), title=..., lines=[...], doc_type='form'|'tag'|'notice'|'plaque', footer=...) "
                        "(ALWAYS pass explicit scene-specific lines=[...]) and assign printed_paper_mat(..., '//textures/<name>.png') so close-ups show legible text."
                    )

                is_fixed_equipment = any(
                    eq_kw in hpid_lower or eq_kw in prompt_str.lower()
                    for eq_kw in ("monitor", "console", "mixer", "cabinet", "rack", "corkboard", "television")
                )
                is_movable_story_prop = not is_fixed_equipment and ptype in ("surface", "floor")
                if is_movable_story_prop:
                    lines.append(
                        f"  🔄 DYNAMIC PROP REGISTRATION: Register via register_dynamic_prop('{hpid.lstrip('$').upper()}', root_obj) "
                        f"so it resides in '08_Dynamic_Props' and director_setup.py can keyframe visibility/position across beats."
                    )
        if ephemeral_omitted:
            omitted_ids = ", ".join(
                f"${str(p.get('id') or 'PROP').strip().lstrip('$').upper()}"
                for p in ephemeral_omitted
            )
            lines.append(
                f"  ⏭️ OMITTED {len(ephemeral_omitted)} EPISODE-EPHEMERAL PROP(S) FROM BASE SET: "
                f"{omitted_ids} — DO NOT model these in the base set (Director spawns per-episode insert proxies and 2D prop references)."
            )

    has_ext_window = _spec_has_exterior_window(spec)
    desc_lower = (
        (spec.get("description") or "").lower()
        + " "
        + (spec.get("slug") or "").lower()
        + " "
        + (spec.get("cinematic_trope") or "").lower()
        + " "
        + (spec.get("layout_blueprint") or "").lower()
        + " "
        + (spec.get("set_id") or "").lower()
    )
    if any(kw in desc_lower for kw in ["office", "comms", "listening_post", "command", "captain", "wiretap", "desk"]):
        lines.append("\n📁 MANDATORY OFFICE EPHEMERA & DRESSING CLUTTER:")
        lines.append("To ensure the set looks authentic and operational, populate desks and shelves with:")
        lines.append("- File folders: import_glb_asset('document_file_folder.glb', ...) and import_glb_asset('file_folder.glb', ...)")
        lines.append("- Binders: import_glb_asset('ring_binder.glb', ...)")
        lines.append("- Books: import_glb_asset('book_row.glb', ...) and import_glb_asset('book_stack.glb', ...)")
        lines.append("- Desk accessories: import_glb_asset('paperweight.glb', ...), import_glb_asset('pencil.glb', ...)")
        lines.append("- Floor waste basket: import_glb_asset('waste_basket.glb', ...)")
        lines.append("- Snaking cables: add_cable() or add_snaking_floor_bundle()")
        if has_ext_window:
            lines.append("- Exterior window backdrop: add_window_backdrop(..., is_night=True) (automatically uses rainy_city_backdrop.png)")
    genre_dressing = []

    if any(kw in desc_lower for kw in ["interrogation", "holding_room", "customs_holding", "detention", "interview_room", "precinct_box", "custody"]):
        genre_dressing.append({
            "title": "🚔 MANDATORY INSTITUTIONAL INTERROGATION / HOLDING ROOM ARCHITECTURE & DRESSING",
            "items": [
                "Heavy bolted institutional table: add_interrogation_table('Interrogation_Table', (0, 0, 0)) (1.50x0.85x0.75m laminate + brushed steel frame; NEVER use domestic wooden dining tables)",
                "Tubular-steel institutional chairs: add_institutional_metal_chair(...) for each seated zone (seat pan at Z=0.46m; NEVER use ikea_chair.glb or residential wood spindle chairs)",
                "Zone-to-furniture binding: call bind_zone_furniture(zone_empty, chair_obj=chair, surface_obj=table) on every seated marker so director seats actors cleanly",
                "Commercial steel security door: add_door(..., door_style='commercial_steel') (hollow-metal frame, wire-glass vision lite, closer, kickplate; NO classical pediment or wooden_door.glb)",
                "Two-way observation mirror: use two_way_mirror_mat('Mat_TwoWayMirror') on interior observation glass (silvered reflective coat; NEVER opaque black void or exterior window)",
                "Institutional surfaces & wear: grouted_tile_mat(...) for floor/dado tiles and apply_architectural_weathering(wall_mat, floor_z=0.0, ceiling_z=ROOM_H) on concrete/drywall",
                "Legible institutional notices & forms: generate_document_texture(..., title=..., lines=[...], doc_type='notice'|'form'|'tag', footer=...) + printed_paper_mat(...) for wall rights placards and tabletop waivers",
                "Infrastructure: add_fluorescent_fixture(), add_air_vent(), add_electrical_outlet(), add_light_switch(), add_wall_clock()",
            ]
        })
    elif any(kw in desc_lower for kw in ["hospital", "clinic", "ward", "morgue", "doctor", "surgery", "operating", "patient", "nurse", "er_waiting", "medical"]):
        genre_dressing.append({
            "title": "🏥 RECOMMENDED MEDICAL / CLINICAL DRESSING & EPHEMERA",
            "items": [
                "Diagnostic & Vital Monitors: import_glb_asset('desktop_monitor.glb', ...) and call apply_screen_texture()",
                "Mobile utility carts & stands: import_glb_asset('utility_cart.glb', ...)",
                "Sanitary waste bins: import_glb_asset('trash_bin.glb', ...) or import_glb_asset('waste_basket.glb', ...)",
                "Medical records & charts: import_glb_asset('document_file_folder.glb', ...)",
                "Infrastructure: add_air_vent(), add_radiator(), add_fluorescent_fixture()",
            ]
        })
    elif any(kw in desc_lower for kw in ["dining", "restaurant", "kitchen", "cafe", "bar", "tavern", "diner", "food", "dinner", "breakfast"]):
        genre_dressing.append({
            "title": "🍽️ RECOMMENDED DINING & HOSPITALITY DRESSING",
            "items": [
                "Table place settings: import_glb_asset('dinner_plate.glb', ...), import_glb_asset('soup_bowl.glb', ...)",
                "Glassware & beverages: import_glb_asset('wine_glass.glb', ...), import_glb_asset('wine_bottle.glb', ...), import_glb_asset('water_glass.glb', ...)",
                "Cutlery & silverware: import_glb_asset('dinner_fork.glb', ...), import_glb_asset('dinner_knife.glb', ...), import_glb_asset('soup_spoon.glb', ...)",
                "Serving & prep: import_glb_asset('serving_tray.glb', ...), import_glb_asset('cooking_pot.glb', ...)",
                "Condiments & tableware: salt/pepper shakers, folded napkins",
                "Atmosphere: warm practicals, floor lamps, wall clocks",
            ]
        })
    elif any(kw in desc_lower for kw in ["courtroom", "judge", "chambers", "jury", "witness", "legal", "law", "hearing", "trial"]):
        genre_dressing.append({
            "title": "⚖️ RECOMMENDED LEGAL / COURTROOM DRESSING",
            "items": [
                "Legal briefs & case files: import_glb_asset('document_file_folder.glb', ...), import_glb_asset('ring_binder.glb', ...)",
                "Law volumes & codices: import_glb_asset('book_row.glb', ...), import_glb_asset('book_stack.glb', ...)",
                "Chamber furnishings: import_glb_asset('dark_wood_chair.glb', ...), import_glb_asset('dark_bookshelf.glb', ...)",
                "Desk accessories: import_glb_asset('paperweight.glb', ...), import_glb_asset('ballpoint_pen.glb', ...)",
                "Official fixtures: import_glb_asset('black_clock.glb', ...), add_radiator(), add_air_vent()",
            ]
        })
    elif any(kw in desc_lower for kw in ["wiretap", "listening_post", "surveillance", "dispatch", "bunker", "cyber", "radar", "telemetry"]):
        genre_dressing.append({
            "title": "📡 RECOMMENDED SURVEILLANCE / BUNKER DRESSING & EPHEMERA",
            "items": [
                "Telemetry displays: import_glb_asset('desktop_monitor.glb', ...) with apply_screen_texture()",
                "Audio mixing & receivers: import_glb_asset('audio_mixer.glb', ...), import_glb_asset('headphones.glb', ...)",
                "Comms & landlines: import_glb_asset('office_phone.glb', ...), import_glb_asset('conference_phone.glb', ...)",
                "Surveillance corkboards & case files: add_surveillance_corkboard(), import_glb_asset('document_file_folder.glb', ...)",
                "Industrial cabling & racks: add_cable_run_bundle(), add_snaking_floor_bundle(), add_server_rack_bank()",
                "Window shading: add_venetian_blinds() for high-contrast noir shadows",
            ]
        })
    elif any(kw in desc_lower for kw in ["living_room", "bedroom", "apartment", "house", "home", "loft", "lounge"]):
        genre_dressing.append({
            "title": "🛋️ RECOMMENDED RESIDENTIAL & DOMESTIC DRESSING",
            "items": [
                "Lounge seating: import_glb_asset('leather_armchair.glb', ...), import_glb_asset('sofa.glb', ...)",
                "Reading & media: import_glb_asset('book_row.glb', ...), import_glb_asset('book_stack.glb', ...), import_glb_asset('coffee_table.glb', ...)",
                "Lighting & decor: import_glb_asset('floor_lamp.glb', ...), import_glb_asset('black_clock.glb', ...), framed wall art",
                "Surface lived-in clutter: ceramic mugs, notebooks, lived-in desk/table ephemera",
                "Architectural detailing: baseboards, window trim, electrical switchplates and outlets",
            ]
        })
    elif any(kw in desc_lower for kw in ["warehouse", "garage", "storage", "dock", "hangar", "industrial", "factory"]):
        genre_dressing.append({
            "title": "🏭 RECOMMENDED INDUSTRIAL & WAREHOUSE DRESSING",
            "items": [
                "Heavy storage: import_glb_asset('wooden_crate.glb', ...), import_glb_asset('cardboard_box.glb', ...)",
                "Industrial conduits & runs: add_cable(), add_snaking_floor_bundle()",
                "High-bay fixtures: add_fluorescent_fixture()",
                "Environmental detailing: wall vents, electrical switchgear, safety clearances",
            ]
        })
    elif any(kw in desc_lower for kw in ["office", "bullpen", "reception", "break_room", "cubicle", "records", "captain", "workplace", "desk"]):
        genre_dressing.append({
            "title": "📁 RECOMMENDED WORKPLACE / OFFICE EPHEMERA & DRESSING",
            "items": [
                "File folders & binders: import_glb_asset('document_file_folder.glb', ...), import_glb_asset('ring_binder.glb', ...)",
                "Reference books: import_glb_asset('book_row.glb', ...), import_glb_asset('book_stack.glb', ...)",
                "Desk accessories: import_glb_asset('black_desk_lamp.glb', ...), import_glb_asset('ceramic_mug.glb', ...), import_glb_asset('paperweight.glb', ...), import_glb_asset('ballpoint_pen.glb', ...)",
                "Storage & waste: import_glb_asset('filing_cabinet.glb', ...), import_glb_asset('waste_basket.glb', ...)",
                "Infrastructure: add_air_vent(), add_radiator(), add_door(), add_light_switch()",
            ]
        })
    else:
        _confined_or_period_kw = (
            "elevator", "lift", "vehicle", "car", "cabin", "subway", "train", "airplane",
            "capsule", "bathysphere", "vault", "porch", "rooftop", "exterior",
            "vintage", "victorian", "medieval", "1800", "1920", "1930", "1940",
        )
        _omit_outlets = any(kw in desc_lower for kw in _confined_or_period_kw)
        _infra_line = (
            "Micro-infrastructure: add_light_switch(), add_air_vent() (omit modern wall outlets in confined/period/transit/outdoor sets)"
            if _omit_outlets
            else "Micro-infrastructure: add_electrical_outlet(), add_light_switch(), add_air_vent(), add_radiator()"
        )
        genre_dressing.append({
            "title": "📦 RECOMMENDED ARCHITECTURAL DRESSING & REALISM",
            "items": [
                _infra_line,
                "Timekeeping & wall decor: import_glb_asset('black_clock.glb', ...), framed artwork clusters",
                "Surface & floor clutter: import_glb_asset('waste_basket.glb', ...), lived-in task props",
            ]
        })

    for gd in genre_dressing:
        lines.append(f"\n{gd['title']}:")
        lines.append("To ensure the set looks authentic and operational, dress surfaces and perimeters with:")
        for item in gd["items"]:
            lines.append(f"- {item}")
        if has_ext_window:
            lines.append("- Exterior window backdrop: call add_window_backdrop(...) matching the scene's exterior location (city, nature, suburban, etc.)")
        else:
            lines.append(
                "- 🚫 WINDOWLESS INTERIOR ROOM: Do NOT build exterior windows and do NOT call add_window_backdrop()! "
                "Any two-way or observation window is an interior wall mirror using two_way_mirror_mat()."
            )

    lighting = spec.get("lighting")
    if isinstance(lighting, dict) and lighting:
        lines.append("\nLighting Setup:")
        for k, v in lighting.items():
            lines.append(f"- {k.capitalize()}: {v}")

    cinematic_trope = spec.get("cinematic_trope")
    if cinematic_trope:
        lines.append(f"\n🎬 CINEMATIC MOVIE TROPE: {cinematic_trope.upper()}")
        lines.append("MANDATE: Design this set to embody this exact cinematic film trope. Do NOT default to generic office, corporate, or domestic room layouts. Emphasize authentic structural features, atmospheric lighting, and high-density technical dressing.")

    lighting_preset = spec.get("lighting_preset")
    if lighting_preset:
        lines.append(f"\n💡 CINEMATIC LIGHTING PRESET: {lighting_preset}")
        lines.append(f"MANDATE: Call setup_cinematic_lighting('{lighting_preset}', ...) from scene_lib to establish moody motivated lighting and shadows, avoiding flat ambient white illumination.")

    dressing_kits = spec.get("dressing_kits")
    if dressing_kits:
        lines.append(f"\n📦 RECOMMENDED COMPOUND DRESSING KITS: {', '.join(dressing_kits)}")
        lines.append("MANDATE: Leverage scene_lib compound kits (e.g. add_listening_post_suite, add_venetian_blinds, add_server_rack_bank, add_cable_run_bundle, add_surveillance_corkboard) to ensure realistic environmental clutter.")
        lines.append("MANDATE: Leverage scene_lib compound kits matching this set's requirements to ensure realistic environmental clutter.")

    layout_bp = resolve_location_layout(
        spec.get("layout_blueprint") or spec.get("set_id") or spec.get("cinematic_trope", ""),
        spec.get("slug", ""),
    )
    if layout_bp:
        layout_text = format_layout_instructions_for_prompt(layout_bp, spec_zones=spec.get("zones"))
        if layout_text:
            lines.append(layout_text)

    lighting_states_text = format_lighting_states_for_prompt(spec.get("lighting_states"))
    if lighting_states_text:
        lines.append(lighting_states_text)

    lines.append("\nMachine-Readable Specification:")
    lines.append("```json")
    lines.append(json.dumps(spec, indent=2))
    lines.append("```")

    return "\n".join(lines)

async def expand_prompt_if_needed(
    prompt: str,
    api_key: str,
    reference_image_path: str = None,
    *,
    provider: str = "gemini",
    model_name: str | None = None,
) -> str:
    eff_provider = (provider or "gemini").strip().lower()
    expand_model = model_name or (
        resolve_overlord_model_target("planner", provider=eff_provider)["model"]
        if eff_provider in ("ollama", "ollama-cloud")
        else os.environ.get('GEMINI_THINKING_MODEL', os.environ.get('GEMINI_MODEL', 'gemini-4-neon'))
    )
    print(f"\n[Project Overlord] Expanding design prompt '{prompt[:100]}...' using {expand_model}...")
    if reference_image_path:
        expansion_prompt = (
            "You are a professional 3D set decorator and architectural visualizer.\n"
            "You have been given a reference image of a real or rendered room/scene, along with "
            "a short user prompt. Your task is to analyze the reference image and the prompt, "
            "then produce a highly detailed, explicit design specification that faithfully "
            "captures what is shown in the image.\n\n"
            "In your specification, you must:\n"
            "1. Describe the architectural layout visible in the image (room style, wall features, windows, doors, estimated dimensions, materials).\n"
            "2. Itemize every piece of furniture, appliance, and prop visible in the image with their approximate positions and orientations.\n"
            "3. Describe the color palette, materials, and textures observed in the image.\n"
            "4. Describe the lighting setup (light source positions, color temperature, mood, shadows).\n"
            "5. Incorporate any additional requirements from the user prompt that go beyond what is visible in the image.\n\n"
            f"User Prompt: '{prompt}'\n\n"
            "Return only the detailed specification as a concise paragraph or bulleted list. Do not write introductory or concluding conversational text."
        )
    else:
        expansion_prompt = (
            "You are a professional 3D set decorator and architectural visualizer.\n"
            "Your task is to take a short, high-level user prompt describing a 3D room/scene "
            "and expand it into a highly detailed, explicit design specification.\n\n"
            "In your specification, you must:\n"
            "1. Flesh out the architectural layout (room style, wall features, windows, doors, dimensions, materials).\n"
            "2. Be explicit about the specific furniture, appliances, and dressing props that should be placed in the room.\n"
            "3. Consider the architectural language and design directions typical for this room type (e.g. cozy residential, sleek industrial, modern office).\n"
            "4. List the recommended color palette and lighting setup (light source placements, mood).\n\n"
            f"Original User Prompt: '{prompt}'\n\n"
            "Return only the detailed specification as a concise paragraph or bulleted list. Do not write introductory or concluding conversational text."
        )

    if eff_provider in ("ollama", "ollama-cloud"):
        try:
            user_msg: dict = {"role": "user", "content": expansion_prompt}
            if reference_image_path and os.path.exists(reference_image_path):
                user_msg["images"] = [encode_image_for_ollama(reference_image_path, max_edge=1280)]
                print(f"[Project Overlord] Including reference image '{reference_image_path}' in expansion context.")
            res = await asyncio.to_thread(ollama_chat, expand_model, [user_msg], think=False)
            expanded = str(res.get("text") or "").strip() or prompt
            if "zones" in prompt.lower() or "set_spec" in prompt.lower() or "{" in prompt:
                expanded += "\n\n=== EXPLICIT SET SPECIFICATION & ZONES (CRITICAL: You MUST create Empty markers for ALL declared zones below!) ===\n" + prompt
            print(f"\n[Project Overlord] Expanded Design Specification:\n{expanded}\n")
            return expanded
        except Exception as e:
            print(f"[Warning] Failed to expand prompt via Ollama: {e}. Using raw prompt.")
            return prompt

    try:
        from google import genai
        from google.genai import types
        from PIL import Image as PILImage
        raw_tier = (os.environ.get("OVERLORD_SERVICE_TIER") or os.environ.get("GEMINI_SERVICE_TIER") or "").strip().lower()
        timeout_ms = 600_000 if raw_tier == "flex" else 180_000
        client = genai.Client(api_key=api_key, http_options={"timeout": timeout_ms})
        
        # Build multimodal contents when a reference image is available
        if reference_image_path:
            pil_img = PILImage.open(reference_image_path)
            contents = [pil_img, expansion_prompt]
            print(f"[Project Overlord] Including reference image '{reference_image_path}' in expansion context.")
        else:
            contents = expansion_prompt

        loop = asyncio.get_event_loop()
        def call_gemini():
            cfg_kwargs = {
                "thinking_config": types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
            }
            cache_http = gemini_cache_off_http_options(expand_model)
            if cache_http is not None:
                cfg_kwargs["http_options"] = cache_http
            if raw_tier == "flex":
                cfg_kwargs["service_tier"] = types.ServiceTier.FLEX
            elif raw_tier == "priority":
                cfg_kwargs["service_tier"] = types.ServiceTier.PRIORITY
            response = client.models.generate_content(
                model=expand_model,
                contents=contents,
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
            return response.text.strip()
            
        expanded = await asyncio.wait_for(
            loop.run_in_executor(None, call_gemini),
            timeout=(timeout_ms / 1000.0) + 5.0,
        )
        
        # If the original prompt contained structured zone info or JSON, preserve it in the expanded prompt
        if "zones" in prompt.lower() or "set_spec" in prompt.lower() or "{" in prompt:
            expanded += "\n\n=== EXPLICIT SET SPECIFICATION & ZONES (CRITICAL: You MUST create Empty markers for ALL declared zones below!) ===\n" + prompt

        print(f"\n[Project Overlord] Expanded Design Specification:\n{expanded}\n")
        return expanded
    except Exception as e:
        print(f"[Warning] Failed to expand prompt via Gemini: {e}. Using raw prompt.")
        return prompt

MAX_VERIFICATION_RETRIES = 2

async def run_scene_verification(
    session_dir: str,
    blender_path: str,
    design_spec: str,
    api_key: str,
    reference_image_path: str | None,
    current_phase: str | None,
    set_spec: dict | None = None,
    *,
    vision_provider: str = "gemini",
    vision_model: str | None = None,
    fast_provider: str | None = None,
    fast_model: str | None = None,
    min_render_mtime: float | None = None,
    require_fresh_render: bool = False,
    local_ollama_models: list[str] | None = None,
):
    """Runs the deterministic Blender scene audit plus the image verifier on the latest render.

    Returns the merged VerificationResult (blocking audit warnings fail it), or None when there is no render.
    """
    blend_path = os.path.join(session_dir, "session_scene.blend")
    script_path = os.path.join(session_dir, "scene_builder.py")
    render_path, overview_path, topdown_path = find_latest_renders(
        session_dir, min_mtime=min_render_mtime
    )
    blend_is_fresh = (
        min_render_mtime is not None
        and os.path.exists(blend_path)
        and os.path.getmtime(blend_path) >= (min_render_mtime - 0.05)
    )
    script_is_fresh = (
        min_render_mtime is not None
        and os.path.exists(script_path)
        and os.path.getmtime(script_path) >= (min_render_mtime - 0.05)
    )
    script_needs_run = script_is_fresh and (
        not blend_is_fresh or os.path.getmtime(script_path) > (os.path.getmtime(blend_path) + 0.05)
    )

    fb_tools = None
    auto_blender_error: str | None = None

    if not render_path and require_fresh_render and min_render_mtime is not None and script_needs_run:
        print(
            "[Verification] scene_builder.py was freshly updated without a matching "
            "session_scene.blend; auto-running run_blender() before verification..."
        )
        try:
            fb_tools = create_tools(
                session_dir, blender_path, local_ollama_models=local_ollama_models
            )
            run_fn = next((t for t in fb_tools if getattr(t, "__name__", "") == "run_blender"), None)
            if run_fn is not None:
                run_out = str(await asyncio.to_thread(run_fn) or "")
                blend_is_fresh = (
                    os.path.exists(blend_path)
                    and os.path.getmtime(blend_path) >= (min_render_mtime - 0.05)
                )
                if (
                    "Traceback (most recent call last):" in run_out
                    or "AUTOMATIC_SAVE_FAILED" in run_out
                    or run_out.startswith("Error:")
                    or not blend_is_fresh
                ):
                    tail_lines = [ln for ln in run_out.splitlines() if ln.strip()][-25:]
                    tail_text = "\n".join(tail_lines).strip()
                    if len(tail_text) > 2000:
                        tail_text = tail_text[-2000:]
                    auto_blender_error = (
                        tail_text
                        or "run_blender() failed to update session_scene.blend during auto-run."
                    )
        except Exception as _ab_exc:
            auto_blender_error = f"Auto-run of run_blender() raised exception: {_ab_exc}"

    if (
        not render_path
        and require_fresh_render
        and min_render_mtime is not None
        and blend_is_fresh
        and not auto_blender_error
    ):
        auto_name = f"phase{current_phase or 'auto'}_auto_render.png"
        print(
            f"[Verification] session_scene.blend was freshly updated but no viewport render ran; "
            f"auto-rendering '{auto_name}' before verification..."
        )
        try:
            reset_session_turn_state(session_dir)
            if fb_tools is None:
                fb_tools = create_tools(
                    session_dir, blender_path, local_ollama_models=local_ollama_models
                )
            render_fn = next(
                (t for t in fb_tools if getattr(t, "__name__", "") == "render_viewport"), None
            )
            if render_fn is not None:
                await asyncio.to_thread(render_fn, "", auto_name)
                render_path, overview_path, topdown_path = find_latest_renders(
                    session_dir, min_mtime=min_render_mtime
                )
        except Exception as _ar_exc:
            print(f"[Verification] Auto-render fallback failed: {_ar_exc}")
    if not render_path:
        if require_fresh_render:
            from verify_scene import (
                VerificationResult,
                _format_issues_for_agent,
                _format_report_for_console,
            )

            if auto_blender_error:
                checks = [
                    {
                        "category": "BLENDER_SCRIPT_ERROR",
                        "status": "FAIL",
                        "details": (
                            f"Phase {current_phase or 'unknown'} auto-run of scene_builder.py failed:\n"
                            f"{auto_blender_error}\n"
                            "Fix the script error in one patch_blender_script() batch, then call run_blender() and render_viewport()."
                        ),
                    }
                ]
                summary = (
                    f"Phase {current_phase or 'unknown'} failed: scene_builder.py crashed during auto-run."
                )
            else:
                checks = [
                    {
                        "category": "FRESH_RENDER_MISSING",
                        "status": "FAIL",
                        "details": (
                            f"No fresh viewport render was produced during Phase {current_phase or 'unknown'} "
                            "(latest file on disk is missing or stale from an earlier turn). "
                            "Call run_blender() and render_viewport() before emitting [PHASE_COMPLETE]."
                        ),
                    }
                ]
                summary = f"Phase {current_phase or 'unknown'} failed: no fresh render produced in this turn."
            vr = VerificationResult(
                passed=False,
                checks=checks,
                summary=summary,
            )
            vr.issues_for_agent = _format_issues_for_agent(vr)
            print(_format_report_for_console(vr))
            return vr
        return None
    audit_candidates: list[dict] = []
    inv, scene_warnings = extract_object_inventory(
        blend_path, blender_path, set_spec=set_spec, audit_candidates_out=audit_candidates
    )
    if audit_candidates:
        from verify_scene import classify_ambiguous_audit_warnings

        cls_provider = fast_provider or vision_provider
        cls_model = fast_model or vision_model
        if (
            vision_provider == "ollama"
            and cls_provider == "ollama"
            and not is_ollama_cloud_model(cls_model or "")
        ):
            cls_model = vision_model
        scene_warnings = await classify_ambiguous_audit_warnings(
            scene_warnings,
            audit_candidates,
            session_dir=session_dir,
            api_key=api_key,
            provider=cls_provider,
            model_name=cls_model,
            local_ollama_models=local_ollama_models,
        )
    v_path = render_path.replace(".png", "_verify.png")
    spec_with_warnings = design_spec
    if scene_warnings:
        spec_with_warnings += "\n\n=== LIGHTING VALIDATION WARNINGS (CRITICAL: Fix these out-of-bounds lights!) ===\n" + "\n".join(scene_warnings)
    vr = await verify_scene(
        spec_with_warnings, render_path, overview_path or '', topdown_path or '',
        api_key, reference_image_path=reference_image_path,
        current_phase=current_phase,
        object_inventory=inv,
        verify_path=v_path if os.path.exists(v_path) else None,
        provider=vision_provider,
        vision_model=vision_model,
        local_ollama_models=local_ollama_models,
    )
    return apply_deterministic_findings(vr, scene_warnings)


def _is_procedural_only_failure(vr) -> bool:
    """Return True when every FAIL check on `vr` is a procedural crash or missing render."""
    if vr is None or getattr(vr, "passed", True):
        return False
    checks = getattr(vr, "checks", None) or []
    fail_cats = [
        str((c or {}).get("category", "")).strip().upper()
        for c in checks
        if str((c or {}).get("status", "")).strip().upper() == "FAIL"
    ]
    return bool(fail_cats) and all(
        cat in {"FRESH_RENDER_MISSING", "BLENDER_SCRIPT_ERROR"} for cat in fail_cats
    )


def _merge_unresolved_issues(vr_new, last_substantive_issues: str) -> str:
    """Preserve prior visual/audit issues when a retry only fails procedurally (crash / missing render)."""
    if vr_new is None:
        return last_substantive_issues
    if _is_procedural_only_failure(vr_new):
        if last_substantive_issues:
            existing = str(getattr(vr_new, "issues_for_agent", "") or "")
            if last_substantive_issues not in existing:
                sep = "\n\n" if existing else ""
                vr_new.issues_for_agent = (
                    f"{existing}{sep}"
                    f"=== STILL UNRESOLVED FROM PREVIOUS VERIFICATION (MUST ALSO BE FIXED) ===\n"
                    f"{last_substantive_issues}"
                )
        return last_substantive_issues
    if getattr(vr_new, "passed", False):
        return ""
    return str(getattr(vr_new, "issues_for_agent", "") or "")


async def auto_correct_from_verification(
    agent,
    verification_result,
    design_spec: str,
    session_dir: str,
    api_key: str,
    reference_image_path: str | None,
    current_phase: str | None = None,
    set_spec: dict | None = None,
    *,
    vision_provider: str = "gemini",
    vision_model: str | None = None,
    fast_provider: str | None = None,
    fast_model: str | None = None,
    local_ollama_models: list[str] | None = None,
) -> tuple[str, str | None, int, bool, list[str], list[str]]:
    """Auto-send verification failures to the agent for self-correction.

    When verification finds FAIL items, this function automatically sends
    the issues to the agent as a new chat turn, waits for it to fix and
    re-render, then re-verifies. Repeats up to MAX_VERIFICATION_RETRIES.

    Args:
        agent: The active Agent instance.
        verification_result: The initial VerificationResult with failures.
        design_spec: The expanded design specification.
        session_dir: Path to the session directory.
        api_key: Gemini API key.
        reference_image_path: Optional reference image path.

    Returns:
        (last_agent_response_text, issues_for_agent, retries_used, passed, warning_codes, failed_checks)
    """
    vr = verification_result
    last_text = ""
    retries_used = 0
    last_warnings, last_failed_checks = extract_warning_codes_from_vr(vr)
    last_substantive_issues = "" if _is_procedural_only_failure(vr) else str(getattr(vr, "issues_for_agent", "") or "")

    for attempt in range(1, MAX_VERIFICATION_RETRIES + 1):
        if vr.passed or not vr.issues_for_agent:
            return last_text, "", retries_used, True, last_warnings, last_failed_checks
        if getattr(agent, "budget_halted", False):
            print(
                f"\n[Verification] Skipping further auto-correction: agent reached budget/quota limit "
                f"({getattr(agent, 'last_stop_reason', 'UNKNOWN')})."
            )
            return last_text, vr.issues_for_agent, retries_used, False, last_warnings, last_failed_checks

        retries_used = attempt
        print(f"\n[Verification] Auto-correction attempt {attempt}/{MAX_VERIFICATION_RETRIES}...")
        warnings_before = list(last_warnings)

        # Build correction message with latest renders attached
        correction_contents = [vr.issues_for_agent]
        render_path, overview_path, topdown_path = find_latest_renders(session_dir)
        if render_path:
            try:
                correction_contents.append(Image.from_file(render_path))
            except Exception:
                pass
        if overview_path:
            try:
                correction_contents.append(Image.from_file(overview_path))
            except Exception:
                pass
        if topdown_path:
            try:
                correction_contents.append(Image.from_file(topdown_path))
            except Exception:
                pass

        # Send to agent
        attempt_start_ts = time.time()
        print("\n[AI Agent] Addressing verification issues...")
        try:
            last_text = await agent.chat_and_stream(correction_contents)
        except Exception as e:
            print(f"\nError during auto-correction: {e}")
            return last_text, vr.issues_for_agent, retries_used, False, last_warnings, last_failed_checks

        if getattr(agent, "budget_halted", False):
            print(
                f"\n[Verification] Halting auto-correction: agent reached budget/quota limit "
                f"({getattr(agent, 'last_stop_reason', 'UNKNOWN')})."
            )
            return last_text, vr.issues_for_agent, retries_used, False, last_warnings, last_failed_checks

        # Re-verify with fresh renders
        vr_new = await run_scene_verification(
            session_dir, get_blender_path(), design_spec, api_key, reference_image_path, current_phase,
            set_spec=set_spec, vision_provider=vision_provider, vision_model=vision_model,
            fast_provider=fast_provider, fast_model=fast_model,
            min_render_mtime=attempt_start_ts, require_fresh_render=True,
            local_ollama_models=local_ollama_models,
        )
        if vr_new is not None:
            last_substantive_issues = _merge_unresolved_issues(vr_new, last_substantive_issues)
            vr = vr_new
            last_warnings, last_failed_checks = extract_warning_codes_from_vr(vr)
            if hasattr(agent, "record_sim_event"):
                agent.record_sim_event(
                    phase=current_phase or "unknown",
                    event_type=f"auto_correct_attempt_{attempt}",
                    summary=(getattr(vr, "summary", "") or f"Auto-correction attempt {attempt}").splitlines()[0],
                    warnings_before=warnings_before,
                    warnings_after=last_warnings,
                    failed_checks=last_failed_checks,
                    passed=bool(vr.passed),
                )
        else:
            # Agent didn't produce a new render — can't re-verify
            return last_text, vr.issues_for_agent, retries_used, False, last_warnings, last_failed_checks

    # Return whatever state we ended up in
    if vr.passed or not vr.issues_for_agent:
        return last_text, "", retries_used, True, last_warnings, last_failed_checks
    else:
        print(f"\n[Verification] Issues remain after {MAX_VERIFICATION_RETRIES} auto-correction attempts.")
        print("[Verification] Handing control back to you — provide feedback to guide the agent.")
        return last_text, vr.issues_for_agent, retries_used, False, last_warnings, last_failed_checks


async def interactive_loop(
    set_id: str,
    reference_image: str,
    prompt: str,
    existing_script: str = None,
    auto_complete: bool = False,
    target_archetypes: list[str] = None,
    set_spec: dict = None,
    clean_session: bool = False,
    inflate_to_archetypes: bool = False,
    render_coverage_sheet: bool = False,
    output_dir: str | None = None,
    session_dir_override: str | None = None,
    *,
    planner_target: dict | None = None,
    builder_target: dict | None = None,
    vision_target: dict | None = None,
    fast_target: dict | None = None,
    local_ollama_models: list[str] | None = None,
):
    planner_t = planner_target or resolve_overlord_model_target("planner", provider="gemini")
    builder_t = builder_target or resolve_overlord_model_target("builder", provider="gemini")
    vision_t = vision_target or resolve_overlord_model_target("vision", provider="gemini")
    fast_t = fast_target or resolve_overlord_model_target("fast", provider="gemini")
    local_models = (
        list(local_ollama_models)
        if local_ollama_models is not None
        else collect_local_ollama_models([planner_t, builder_t, vision_t, fast_t])
    )

    api_key = os.getenv("GEMINI_API_KEY")
    needs_gemini = any(t["provider"] == "gemini" for t in (planner_t, builder_t, vision_t, fast_t))
    if needs_gemini and not api_key:
        print("Error: GEMINI_API_KEY not found in environment or .env file.")
        print("Please set your GEMINI_API_KEY in the .env file at the project root, or use --provider ollama / --provider ollama-cloud.")
        sys.exit(1)

    blender_path = get_blender_path()
    print(f"[Project Overlord] Using Blender executable: {blender_path}")
    print(
        f"[Project Overlord] Models: Planner={planner_t['provider']}:{planner_t['model']} | "
        f"Builder={builder_t['provider']}:{builder_t['model']} | "
        f"Vision={vision_t['provider']}:{vision_t['model']} | "
        f"Fast={fast_t['provider']}:{fast_t['model']}"
    )
    
    # Workspace and session directory
    workspace_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    session_dir = (
        os.path.abspath(session_dir_override)
        if session_dir_override
        else os.path.abspath(os.path.join(os.path.dirname(__file__), "sessions", f"{set_id}_session"))
    )
    os.makedirs(session_dir, exist_ok=True)
    print(f"[Project Overlord] Session directory: {session_dir}")

    if clean_session:
        import glob
        print(f"[Project Overlord] Cleaning stale files from session directory: {session_dir}")
        for pattern in ["*.png", "scene_builder.py", "scene_builder_*.py", "session_scene.blend*", "session_sim_log.json", "session_metrics.json", "audit_classifications.json", SESSION_STATE_FILENAME]:
            for f in glob.glob(os.path.join(session_dir, pattern)):
                try:
                    os.remove(f)
                except Exception:
                    pass

    is_gemini_pipeline = planner_t["provider"] == "gemini" and vision_t["provider"] == "gemini"
    metrics = SessionMetricsTracker(
        set_id,
        workspace_dir,
        session_id=os.path.basename(session_dir),
        models={
            "planner": planner_t["model"],
            "builder": builder_t["model"],
            "verifier": vision_t["model"],
            "decision": os.environ.get("GEMINI_DECISION_MODEL", "gemini-decision-2") if is_gemini_pipeline else "skipped",
            "provider": planner_t["mode"],
        },
    )

    # Load archetype manifest and generate custom system instructions
    manifest_path = os.path.abspath(os.path.join(workspace_dir, "blender", "archetype_manifest.json"))
    manifest = {}
    if os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
        except Exception as e:
            print(f"[Warning] Failed to load archetype manifest: {e}")

    # If prompt contains a valid JSON SetSpec or set_spec dict was provided, persist set_spec.json into session_dir
    parsed_spec = set_spec or extract_json_from_text(prompt)
    if parsed_spec:
        # Pre-flight canonical layout normalization
        parsed_spec, audit_warnings = audit_and_normalize_set_spec(parsed_spec, strict=False)
        if audit_warnings:
            print("\n[Project Overlord] Canonical Location Layout Audit:")
            for w in audit_warnings:
                print(f"  {w}")
        # Pre-flight normalize dimensions if needed
        parsed_spec = normalize_set_spec_dimensions(
            parsed_spec, target_archetypes, manifest, inflate_to_archetypes=inflate_to_archetypes
        )
        try:
            set_spec_path = os.path.join(session_dir, "set_spec.json")
            with open(set_spec_path, "w", encoding="utf-8") as f:
                json.dump(parsed_spec, f, indent=2)
            print(f"[Project Overlord] Persisted set_spec.json ({len(parsed_spec.get('zones', []))} zones) into {session_dir}")
        except Exception as e:
            print(f"[Warning] Failed to write set_spec.json: {e}")

    # Create bound tools
    tools = create_tools(
        session_dir,
        blender_path,
        fast_provider=fast_t["provider"],
        fast_model=fast_t["model"],
        local_ollama_models=local_models,
    )
    tools_by_name = {getattr(t, "__name__", str(t)): t for t in tools}
    write_tool = tools_by_name["write_blender_script"]
    run_tool = tools_by_name["run_blender"]
    render_tool = tools_by_name["render_viewport"]

    auth_dims = None
    if parsed_spec and not inflate_to_archetypes and isinstance(parsed_spec.get("dimensions_m"), list):
        auth_dims = parsed_spec["dimensions_m"]
    planner_compact = planner_t["provider"] == "ollama" and not planner_t["is_cloud"]
    builder_compact = builder_t["provider"] == "ollama" and not builder_t["is_cloud"]
    planner_instructions = get_system_prompt_with_archetypes(
        target_archetypes, manifest, authoritative_dims=auth_dims, compact=planner_compact
    )
    builder_instructions = (
        planner_instructions
        if builder_compact == planner_compact
        else get_system_prompt_with_archetypes(
            target_archetypes, manifest, authoritative_dims=auth_dims, compact=builder_compact
        )
    )

    # Create planner (Phase 1a) and builder (Phase 1b-5) agent configurations
    config = create_agent_config(
        tools,
        api_key,
        system_instructions=planner_instructions,
        budget_config=(
            resolve_overlord_auto_budget(planner_t["provider"], planner_t["model"])
            if auto_complete
            else None
        ),
        role="planner",
        provider=planner_t["provider"],
        model_name=planner_t["model"],
    )
    builder_config = create_agent_config(
        tools,
        api_key,
        system_instructions=builder_instructions,
        budget_config=(
            resolve_overlord_auto_budget(builder_t["provider"], builder_t["model"])
            if auto_complete
            else None
        ),
        role="builder",
        provider=builder_t["provider"],
        model_name=builder_t["model"],
    )
    switched_to_builder = False

    # Render paths — dynamically resolved from session directory
    # The agent may render to any filename (e.g. phase1a_wide.png), so we
    # always use find_latest_renders() to locate the most recent output.
    render_path, overview_path, topdown_path = find_latest_renders(session_dir)

    existing_script_content = None
    if existing_script:
        if not os.path.exists(existing_script):
            print(f"Error: Existing script not found at {existing_script}")
            sys.exit(1)
        print(f"[Project Overlord] Staging existing script: {existing_script}")
        try:
            with open(existing_script, "r", encoding="utf-8") as f:
                existing_script_content = f.read()
            # Stage script to session directory using tool to ensure autosave block is present
            write_tool(existing_script_content)
            # Pre-run existing script to generate blend and renders
            print("[Project Overlord] Running existing script in Blender to generate base scene...")
            run_tool()
            print("[Project Overlord] Rendering viewport and overview of existing scene...")
            render_tool()
        except Exception as e:
            print(f"Error staging existing script: {e}")
            sys.exit(1)

    # Expand prompt (with reference image context when available)
    expanded_prompt = prompt
    if not set_spec and not existing_script and prompt and not check_btw_trigger(prompt)[0]:
        expanded_prompt = await expand_prompt_if_needed(
            prompt, api_key, reference_image_path=reference_image,
            provider=planner_t["provider"], model_name=planner_t["model"],
        )

    print(f"\n[Project Overlord] Initializing AI 3D Scene Designer for set '{set_id}'...")
    
    try:
      async with RobustAgent(config=config, session_dir=session_dir) as agent:
        # Load reference image if provided
        img = None
        if reference_image:
            if not os.path.exists(reference_image):
                print(f"Error: Reference image not found at {reference_image}")
                sys.exit(1)
            print(f"[Project Overlord] Loading reference image: {reference_image}")
            try:
                img = Image.from_file(reference_image)
            except Exception as e:
                print(f"Error loading image: {e}")
                sys.exit(1)

        has_initial_run = False
        current_phase_id = None  # Tracks the last completed phase
        resumed_phase_id = None
        resumed_needs_context = False
        if not clean_session and not existing_script:
            st = load_session_state(session_dir)
            cand_phase = st.get("completed_phase_id")
            if (
                cand_phase
                and get_phase_index(cand_phase) >= 0
                and os.path.exists(os.path.join(session_dir, "scene_builder.py"))
            ):
                resumed_phase_id = cand_phase

        if resumed_phase_id:
            current_phase_id = resumed_phase_id
            has_initial_run = True
            resumed_needs_context = True
            next_idx = get_phase_index(resumed_phase_id) + 1
            set_session_phase(session_dir, PHASES[next_idx][0] if next_idx < len(PHASES) else resumed_phase_id)
            print(f"[Project Overlord] Resuming session from completed Phase {resumed_phase_id} (preserving existing scene_builder.py)...")
        else:
            set_session_phase(session_dir, "1a")

        last_agent_response_text = ""  # Buffer to parse phase markers
        last_verification_issues = ""  # Verification issues to inject into next turn
        is_btw, btw_question = check_btw_trigger(prompt)
        if is_btw:
            if btw_question:
                await handle_btw_command(btw_question, api_key, provider=fast_t["provider"], model_name=fast_t["model"])
            else:
                print("Please specify a question after the trigger.")
        elif resumed_phase_id:
            pass
        else:
            # 1. Prepare initial message
            contents = []
            
            # Build initial prompt text
            if existing_script_content:
                if img:
                    initial_prompt = (
                        "At the very start of your response, you MUST first write a detailed, structural description "
                        "of the provided reference image (detailing the room scale, architectural layout, light source positions, "
                        "and the exact quantity of major assets like seating, pillars, or tables).\n\n"
                        "You are starting with an existing design. Below is the current Python script for the scene. "
                        "Inspect the attached EEVEE render and wireframe overview of the current scene, perform a "
                        "visual gap analysis comparing it with the reference image, and modify the script to improve it. "
                        "Do not start from scratch. Maintain the existing structure and build upon it.\n\n"
                        "Existing Script:\n"
                        "```python\n"
                        f"{existing_script_content}\n"
                        "```\n\n"
                        f"User's refinement instructions: '{expanded_prompt}'"
                    )
                    contents.append(initial_prompt)
                    contents.append(img)
                else:
                    initial_prompt = (
                        "You are starting with an existing design. Below is the current Python script for the scene. "
                        "Inspect the attached EEVEE render and wireframe overview of the current scene, and modify the script "
                        "to satisfy the user's instructions. Do not start from scratch. Maintain the existing structure and build upon it.\n\n"
                        "Existing Script:\n"
                        "```python\n"
                        f"{existing_script_content}\n"
                        "```\n\n"
                        f"User's refinement instructions: '{expanded_prompt}'"
                    )
                    contents.append(initial_prompt)
                
                # Attach initial renders of the existing scene
                if os.path.exists(render_path):
                    contents.append(Image.from_file(render_path))
                if os.path.exists(overview_path):
                    contents.append(Image.from_file(overview_path))
                if os.path.exists(topdown_path):
                    contents.append(Image.from_file(topdown_path))
            else:
                if img:
                    initial_prompt = (
                        "At the very start of your response, write a concise structural summary (at most 6–8 brief bullet points) "
                        "of the provided reference image covering room scale, architectural layout, key light source positions, "
                        "and the exact quantity of major assets (seating, pillars, tables) so you conserve output tokens for tool calls.\n\n"
                        "Then, in this first turn, ONLY call the `query_asset_catalog` tool "
                        "for the major furniture pieces and appliances in the scene (e.g. stools, refrigerators, ovens, sinks, tables) "
                        "to check if a high-fidelity GLB asset exists. Keep your queries batched to a "
                        "maximum of 4-5 items in this turn. CRITICAL: DO NOT call `write_blender_script` or output any Python code "
                        "in this first turn! Wait until you receive the `query_asset_catalog` tool outputs in Turn 2 before writing `scene_builder.py`.\n\n"
                        f"User's prompt: '{expanded_prompt}'"
                    )
                    contents.append(initial_prompt)
                    contents.append(img)
                else:
                    initial_prompt = (
                        "You are beginning a new 3D standing set project (Phase 1a: Shell & Major Assets). "
                        "In this first turn, ONLY call the `query_asset_catalog` tool for the major furniture pieces and appliances "
                        "in the design specification (e.g. stools, refrigerators, ovens, sinks, tables) to discover if matching "
                        "high-fidelity GLB assets are available. Keep your queries batched to a "
                        "maximum of 4-5 items in this turn. CRITICAL: DO NOT call `write_blender_script` or output any Python code "
                        "in this first turn! Wait until you receive the `query_asset_catalog` tool outputs in Turn 2 before writing `scene_builder.py`.\n\n"
                        f"Design Specification: {expanded_prompt}"
                    )
                    
                    # Extract declared zones and append explicit directive
                    declared_zones = extract_declared_zones(prompt, parsed_spec)
                    if declared_zones:
                        zone_ids = [z.get("id") or z.get("name") for z in declared_zones if z.get("id") or z.get("name")]
                        zone_directives = (
                            f"\n\n=== CRITICAL ZONE MARKER DIRECTIVE ===\n"
                            f"The input specification explicitly defines {len(zone_ids)} action zone(s): {', '.join(zone_ids)}.\n"
                            "You MUST create a Plain Axis Empty marker object in collection '06_Markers' for EVERY declared zone ID with custom properties:\n"
                        )
                        for z in declared_zones:
                            zid = z.get("id") or z.get("name")
                            posture = z.get("posture", "standing")
                            facing = z.get("facing", "north")
                            wall = z.get("wall", "center")
                            role = z.get("role", "")
                            role_str = f", role='{role}'" if role else ""
                            zone_directives += f"- Zone '{zid}': posture='{posture}', facing='{facing}', wall='{wall}'{role_str}\n"
                        zone_directives += (
                            "\nRequired Empty Properties per Zone:\n"
                            "1. snap_name = zone ID (e.g. 'sofa_zone') and e.name = snap_name\n"
                            "2. is_action_zone = True\n"
                            "3. footprint_radius = 0.6 (seated), 0.5 (standing), or 0.8 (lying)\n"
                            "4. facing_deg = 0.0 (north), 90.0 (east), 180.0 (south), 270.0 (west)\n"
                            "5. archetype_tags = JSON string array based on posture\n"
                            "6. role = string value if specified (e.g. 'entrance')\n"
                            "7. For seated zones, call bind_zone_furniture(e, chair_obj=chair, surface_obj=table_or_desk) so chair_object, surface_object, and seat_pan_z are stamped for director_setup.py.\n"
                            "Call e.id_properties_ui('footprint_radius').update(min=-1e39, max=1e39, step=1) and "
                            "e.id_properties_ui('facing_deg').update(min=0, max=360, step=1).\n"
                            "Position each zone Empty (X, Y, Z) to match its physical furniture piece or wall location!\n"
                            "Do NOT replace these declared zone IDs with generic ACTOR_A/B/C names!\n"
                        )
                        initial_prompt += zone_directives

                    # Extract declared hero props and append explicit directive
                    declared_hero_props = extract_declared_hero_props(prompt, parsed_spec)
                    if declared_hero_props:
                        hp_ids = [hp["id"] for hp in declared_hero_props if hp.get("id")]
                        hp_directives = (
                            f"\n\n=== CRITICAL HERO PROP MARKER DIRECTIVE ===\n"
                            f"The input specification explicitly defines {len(hp_ids)} set hero prop(s): {', '.join(hp_ids)}.\n"
                            "You MUST create a Plain Axis Empty marker object in collection '06_Markers' for EVERY declared set hero prop with custom properties:\n"
                        )
                        for hp in declared_hero_props:
                            hpid = hp["id"]
                            ptype = hp["placement_type"]
                            pzone = hp["zone"]
                            prompt_str = hp.get("prompt", "")
                            role_str = f", role='{hp.get('role')}'" if hp.get("role") else ""
                            desc_part = f" — {prompt_str}" if prompt_str else ""
                            hp_directives += f"- Hero Prop '{hpid}': placement_type='{ptype}', zone='{pzone}'{role_str}{desc_part}\n"
                        hp_directives += (
                            "\nRequired Empty Properties per Hero Prop:\n"
                            "1. snap_name = prop ID converted to lowercase (e.g. 'packed_luggage') and e.name = prop ID (e.g. 'PACKED_LUGGAGE')\n"
                            "2. is_hero_prop = True\n"
                            "3. aliases = comma-separated string of alternative names for matching (e.g. 'luggage, bags')\n"
                            "4. facing_deg = 0.0 (or matching associated zone's facing_deg)\n"
                            "Call e.id_properties_ui('facing_deg').update(min=0, max=360, step=1).\n"
                            "Position each Hero Prop Empty (X, Y, Z) based on its placement type relative to its zone:\n"
                            "  - floor: Z = 0.0 at zone location\n"
                            "  - surface: Z = zone furniture surface height + 0.01 at zone location\n"
                            "  - wall: Z = 1.5 (wall hook/hanging height) at zone wall location\n"
                            "Note: Held props (type 'held') are character-anchored at runtime and do NOT get a set Empty.\n"
                        )
                        initial_prompt += hp_directives

                    contents.append(initial_prompt)

            # 2. Run initial turn
            turn_start_ts = time.time()
            print("\n[AI Agent] Analyzing requirements and building the scene...")
            try:
                last_agent_response_text = await agent.chat_and_stream(contents)
                has_initial_run = True
                marker = clamp_phase_marker(
                    parse_phase_marker(last_agent_response_text),
                    current_phase_id,
                    expected_next_id="1a",
                )
                verify_phase = marker or current_phase_id or "1a"
                # Refresh render paths and run verification after initial turn
                vr = await run_scene_verification(
                    session_dir, blender_path, expanded_prompt, api_key, reference_image, verify_phase,
                    set_spec=set_spec, vision_provider=vision_t["provider"], vision_model=vision_t["model"],
                    fast_provider=fast_t["provider"], fast_model=fast_t["model"],
                    min_render_mtime=turn_start_ts, require_fresh_render=bool(marker),
                    local_ollama_models=local_models,
                )
                if vr is not None:
                    init_w, init_fc = extract_warning_codes_from_vr(vr)
                    agent.record_sim_event(
                        phase=verify_phase,
                        event_type="phase_verify",
                        summary=(getattr(vr, "summary", "") or "Initial verification").splitlines()[0],
                        warnings_before=[],
                        warnings_after=init_w,
                        failed_checks=init_fc,
                        passed=bool(vr.passed),
                    )
                    if not vr.passed:
                        correction_text, last_verification_issues, corr_retries, corr_passed, end_w, end_fc = await auto_correct_from_verification(
                            agent, vr, expanded_prompt, session_dir, api_key, reference_image,
                            current_phase=verify_phase, set_spec=set_spec,
                            vision_provider=vision_t["provider"], vision_model=vision_t["model"],
                            fast_provider=fast_t["provider"], fast_model=fast_t["model"],
                            local_ollama_models=local_models,
                        )
                        metrics.record_phase(
                            verify_phase,
                            first_pass=False,
                            retries=corr_retries,
                            passed=corr_passed,
                            skipped=bool(getattr(vr, "skipped", False)),
                            warning_codes=sorted(set(init_w) | set(end_w)),
                            failed_checks=sorted(set(init_fc) | set(end_fc)),
                        )
                        if correction_text:
                            last_agent_response_text = correction_text
                            # Only accept phase marker if issues resolved
                            if corr_passed and not last_verification_issues:
                                resolved_marker = clamp_phase_marker(
                                    parse_phase_marker(correction_text),
                                    current_phase_id,
                                    expected_next_id="1a",
                                ) or marker
                                current_phase_id = resolved_marker or verify_phase
                                save_session_state(session_dir, current_phase_id)
                    else:
                        if not getattr(vr, "skipped", False):
                            current_phase_id = marker or verify_phase
                        elif marker:
                            current_phase_id = marker
                        if current_phase_id:
                            save_session_state(session_dir, current_phase_id)
                        metrics.record_phase(
                            verify_phase,
                            first_pass=True,
                            retries=0,
                            passed=True,
                            skipped=bool(getattr(vr, "skipped", False)),
                            warning_codes=init_w,
                            failed_checks=init_fc,
                        )
                        last_verification_issues = vr.issues_for_agent or ""
            except Exception as e:
                print(f"\nError during agent execution: {e}")
                sys.exit(1)

        # 3. Interactive feedback loop
        attempts_by_phase = {}
        compliance_attempts = 0
        while True:
            render_path, overview_path, topdown_path = find_latest_renders(session_dir)
            has_render = render_path is not None
            has_overview = overview_path is not None
            has_topdown = topdown_path is not None
            
            if has_render:
                print(f"\n>>> Viewport render updated: {render_path}")
            if has_overview:
                print(f">>> Wireframe overview updated: {overview_path}")
            if has_topdown:
                print(f">>> Top-down plan updated: {topdown_path}")
            print_phase_banner(current_phase_id, has_initial_run)
            
            if auto_complete:
                if getattr(agent, "budget_halted", False):
                    print(
                        f"\n[Error] Auto-complete halted: agent reached budget/quota limit "
                        f"({getattr(agent, 'last_stop_reason', 'UNKNOWN')}). Scene script preserved on disk."
                    )
                    break
                if not has_initial_run:
                    print("\n[Error] Cannot auto-complete: no scene has been initialized. Aborting.")
                    break
                idx = get_phase_index(current_phase_id) if current_phase_id else -1
                if idx + 1 < len(PHASES):
                    user_input = "continue"
                    next_id = PHASES[idx + 1][0]
                    if attempts_by_phase.get(next_id, 0) >= 3:
                        print(f"\n[Error] Agent failed to complete Phase {next_id} after 3 attempts. Aborting to prevent infinite loop.")
                        break
                    print(f"\nAuto-complete > continue")
                else:
                    user_input = "approve"
                    print(f"\nAuto-complete > approve")
            else:
                try:
                    user_input = input("\nFeedback > ").strip()
                except KeyboardInterrupt:
                    print("\nExiting.")
                    break

                if not user_input:
                    continue

                if user_input.lower() == 'exit':
                    print("Exiting without saving.")
                    break

            is_btw, btw_question = check_btw_trigger(user_input)
            if is_btw:
                if not btw_question:
                    print("Please specify a question after the trigger (e.g., '/btw what is the difference between EEVEE and Cycles?').")
                    continue
                await handle_btw_command(btw_question, api_key, provider=fast_t["provider"], model_name=fast_t["model"])
                continue

            # Handle 'continue' to advance to the next phase
            if user_input.lower() == 'continue':
                if not has_initial_run:
                    print("Error: No scene has been built yet. Please provide design requirements first.")
                    continue
                idx = get_phase_index(current_phase_id) if current_phase_id else -1
                if idx + 1 >= len(PHASES):
                    print("All phases are complete. Type 'approve' to finalize and export.")
                    continue
                next_id, next_name, next_desc = PHASES[idx + 1]
                advance_msg = (
                    f"The user has approved the current phase. "
                    f"Proceed to Phase {next_id} ({next_name}): {next_desc}. "
                )
                attach_ref_on_resume = False
                if resumed_needs_context:
                    advance_msg = (
                        f"=== RESUMED SESSION CONTEXT ===\n"
                        f"You are resuming an existing Overlord session that ALREADY completed and verified "
                        f"Phase {current_phase_id}. Do NOT rewrite scene_builder.py from scratch and do NOT "
                        f"re-build or duplicate existing walls, furniture, or dressing GLBs! First call "
                        f"read_blender_script(), then apply ONLY surgical patch_blender_script() changes for "
                        f"Phase {next_id}.\n\n"
                        f"Design Specification:\n{expanded_prompt}\n\n"
                        f"=== CURRENT TASK ===\n{advance_msg}"
                    )
                    resumed_needs_context = False
                    attach_ref_on_resume = True
                if next_id == "1b":
                    advance_msg += (
                        "You MUST now query the asset catalog for ALL remaining dressing props and decorative items "
                        "from the design specification (e.g. espresso machine, pot plant, bowl, cutting board, cookbook, "
                        "mug, vase, spice rack, food items). Query every single item. Import every matching GLB asset. "
                        "Only create primitives for items with NO catalog match."
                        "You MUST now query the asset catalog for ALL remaining dressing props, hero items, and decorative items "
                        "from the design specification. Query every single item and import matching GLB assets directly.\n"
                        "MANDATORY CATALOG DRESSING RULES:\n"
                        "- Hero Electronics & Screens: Import desktop_monitor.glb and call apply_screen_texture() with glowing FFT telemetry. Import audio_mixer.glb (faders/meters) and office_phone.glb. Never use procedural boxes.\n"
                        "- Mugs & Task Lamps: Always import ceramic_mug.glb (or black_mug.glb, scale=0.75) and black_desk_lamp.glb. Never create procedural cylinders for mugs or domestic fabric lamps.\n"
                        "- Office Ephemera: Densely dress desks and shelves with document_file_folder.glb, file_folder.glb, ring_binder.glb, paperweight.glb, book_row.glb, book_stack.glb, waste_basket.glb, and snaking cables.\n"
                        "- Surface Placement: Always use place_on_surface() or get_object_top_z() to place props on desks and shelves. Never hardcode static Z heights."
                    )
                elif next_id == "3":
                    script_path = os.path.join(session_dir, "scene_builder.py")
                    if os.path.exists(script_path):
                        try:
                            from catalog_lint import lint_script_file, CatalogLinter
                            lint_errors, lint_warnings = lint_script_file(script_path)
                            if lint_errors or lint_warnings:
                                linter = CatalogLinter()
                                report = linter.format_report(lint_errors, lint_warnings)
                                advance_msg += (
                                    f"\n\n=== CATALOG ASSET AUDIT (Phase 2 -> Phase 3) ===\n"
                                    f"{report}\n"
                                    f"Ensure all duplicate procedural primitives are removed before staging fine detailing and lighting."
                                )
                        except Exception as e:
                            print(f"[Main] Catalog audit check warning: {e}")
                    advance_msg += (
                        "\n\nACTION-ZONE FACE ILLUMINATION (CRITICAL FOR PHASE 3): Every Action Zone in 06_Markers "
                        "(including doorways, barstools, and corner zones) MUST have motivated lighting reaching face height "
                        "(Z=1.20-1.65m) from a 25-55 deg angled practical or soft surface bounce (add_motivated_zone_fill), "
                        "never solely straight-down spots or switched-off nearby lamps. Preserve moody 3:1-5:1 contrast in background "
                        "walls/corners while avoiding ACTION_ZONE_DARK_FACE_WARNING and ACTION_ZONE_TOPDOWN_SHADOW_WARNING.\n"
                        "CEILING FIXTURES & BLOWOUT CLEARANCE: Tag every custom suspended light housing, track stem, or hanger rod "
                        "with obj[\"entity_kind\"] = \"ceiling_mounted\" so it never triggers FLOATING_PROP_WARNING, and place ceiling "
                        "fluorescent/area lights at least 0.20m below ceiling slabs and conduits (or reduce wattage / rely on emissive tubes) "
                        "to avoid LIGHT_PROXIMITY_BLOWOUT_WARNING."
                    )
                elif next_id == "3b":
                    advance_msg += (
                        "You are now executing the dedicated Realism & Environmental Stratification Pass (Phase 3b). "
                        "You MUST apply the 7 core realism principles to make the set look authentic, liveable, and film-ready:\n"
                        "1. ARCHITECTURAL MICRO-INFRASTRUCTURE: For contemporary habitable rooms (offices, apartments, hotels, clinics), "
                        "add duplex electrical outlet plates along baseboards (0.30m above floor every 2.5-3.5m) using add_electrical_outlet(), "
                        "plus snaking lamp cords (add_cable()). OMIT modern white duplex outlets inside elevators, vehicles, transit cabins, "
                        "spacecraft/submersibles, vaults, outdoor porches/rooftops, and pre-modern/vintage period sets. Add light switch plates "
                        "(1.15-1.20m height, ~0.15m from door/archway trim) using add_light_switch(), and HVAC vents (add_air_vent()) or "
                        "heating radiators under windows (add_radiator()).\n"
                        "2. CAMERA BACKGROUND DEPTH LAYERING: Inspect your camera viewport render. A plain, solid-color wall is "
                        "an unacceptable failure mode! Query the GLB catalog for secondary perimeter furniture (e.g. bookshelves, "
                        "dressers, credenzas, corner plant stands, standing lamps, trash bins) and place them along empty walls so every "
                        "camera view has mid-ground and background depth.\n"
                        "3. ACTIVE CLUTTER & MID-TASK ARTIFACTS: Stage items capturing human routine (open notebooks, uncapped pens, "
                        "stacks of mail, unwashed mugs on coasters, loosely crumpled napkins, book stacks) on tables and sideboards.\n"
                        "4. BESPOKE GRAPHIC EPHEMERA: Add wall art clusters or framed prints using add_framed_art() on bare walls. Leave art_mat=None for paintings/photos (it generates varied procedural art automatically); NEVER pass a flat solid-color material like mats['brass'] as art_mat, and NEVER use generate_document_texture(..., doc_type='notice') as a stand-in for photographs. Use generate_document_texture(..., title=..., lines=[...], doc_type='notice'|'form'|'plaque') + printed_paper_mat(...) ONLY for actual readable text signage, licenses, or engraved plaques with explicit scene-appropriate lines=[...].\n"
                        "5. SUBVERT SYMMETRY & ALIGNMENT: Subvert showroom symmetry by calling perturb_rotation() on chairs and tabletop props "
                        "(rotate chairs by +/-2-4 deg, pull one chair slightly back by 0.1m, group items in uneven clusters of 3 or 5).\n"
                        "6. MULTI-DECADE ACCRETION: Mix materials and eras to avoid a mono-catalog showroom look.\n"
                        "7. PROP DENSITY & ACCRETION: Desks and shelves must have multiple overlapping file folders (document_file_folder.glb, file_folder.glb), ring binders (ring_binder.glb), paperweight (paperweight.glb), waste basket under desk (waste_basket.glb), and cables (add_cable, add_snaking_floor_bundle).\n"
                        "Use patch_blender_script to add these elements, run_blender to execute, and render_viewport to inspect."
                    )
                if last_verification_issues:
                    advance_msg += f"\n\n{last_verification_issues}"
                    last_verification_issues = ""
                advance_contents = [advance_msg]
                if attach_ref_on_resume and img is not None:
                    advance_contents.append(img)
                if has_render:
                    try:
                        advance_contents.append(Image.from_file(render_path))
                    except Exception:
                        pass
                if has_overview:
                    try:
                        advance_contents.append(Image.from_file(overview_path))
                    except Exception:
                        pass
                if has_topdown:
                    try:
                        advance_contents.append(Image.from_file(topdown_path))
                    except Exception:
                        pass
                print(f"\n[AI Agent] Advancing to Phase {next_id} — {next_name}...")
                set_session_phase(session_dir, next_id)
                try:
                    if (
                        not switched_to_builder
                        and next_id != "1a"
                        and os.environ.get("OVERLORD_SPLIT_PLANNER_BUILDER", "1") != "0"
                    ):
                        await agent.switch_config(builder_config, label="builder")
                        switched_to_builder = True
                    turn_start_ts = time.time()
                    last_agent_response_text = await agent.chat_and_stream(advance_contents)
                    marker = clamp_phase_marker(
                        parse_phase_marker(last_agent_response_text),
                        current_phase_id,
                        expected_next_id=next_id,
                    )
                    verify_phase_id = marker or next_id
                    if marker:
                        current_phase_id = marker
                    # Verification at phase boundaries
                    vr = await run_scene_verification(
                        session_dir, blender_path, expanded_prompt, api_key, reference_image, verify_phase_id,
                        set_spec=set_spec, vision_provider=vision_t["provider"], vision_model=vision_t["model"],
                        fast_provider=fast_t["provider"], fast_model=fast_t["model"],
                        min_render_mtime=turn_start_ts, require_fresh_render=True,
                        local_ollama_models=local_models,
                    )
                    if vr is not None:
                        ph_w, ph_fc = extract_warning_codes_from_vr(vr)
                        agent.record_sim_event(
                            phase=verify_phase_id,
                            event_type="phase_verify",
                            summary=(getattr(vr, "summary", "") or f"Phase {next_id} verification").splitlines()[0],
                            warnings_before=[],
                            warnings_after=ph_w,
                            failed_checks=ph_fc,
                            passed=bool(vr.passed),
                        )
                        if not vr.passed:
                            # Revert phase completion — agent must fix first, while re-verifying against verify_phase_id
                            if marker:
                                prev_idx = get_phase_index(marker) - 1
                                current_phase_id = PHASES[prev_idx][0] if prev_idx >= 0 else None
                            correction_text, last_verification_issues, corr_retries, corr_passed, end_w, end_fc = await auto_correct_from_verification(
                                agent, vr, expanded_prompt, session_dir, api_key, reference_image,
                                current_phase=verify_phase_id, set_spec=set_spec,
                                vision_provider=vision_t["provider"], vision_model=vision_t["model"],
                                fast_provider=fast_t["provider"], fast_model=fast_t["model"],
                                local_ollama_models=local_models,
                            )
                            metrics.record_phase(
                                next_id,
                                first_pass=False,
                                retries=corr_retries,
                                passed=corr_passed,
                                skipped=bool(getattr(vr, "skipped", False)),
                                warning_codes=sorted(set(ph_w) | set(end_w)),
                                failed_checks=sorted(set(ph_fc) | set(end_fc)),
                            )
                            if correction_text:
                                last_agent_response_text = correction_text
                            # Only re-accept phase marker if issues resolved
                            if corr_passed and not last_verification_issues:
                                new_marker = (
                                    clamp_phase_marker(
                                        parse_phase_marker(correction_text),
                                        current_phase_id,
                                        expected_next_id=next_id,
                                    )
                                    if correction_text
                                    else None
                                )
                                current_phase_id = new_marker or verify_phase_id
                                save_session_state(session_dir, current_phase_id)
                        else:
                            if not getattr(vr, "skipped", False):
                                current_phase_id = verify_phase_id
                            if current_phase_id:
                                save_session_state(session_dir, current_phase_id)
                            metrics.record_phase(
                                next_id,
                                first_pass=True,
                                retries=0,
                                passed=True,
                                skipped=bool(getattr(vr, "skipped", False)),
                                warning_codes=ph_w,
                                failed_checks=ph_fc,
                            )
                            last_verification_issues = vr.issues_for_agent or ""

                    if current_phase_id != next_id:
                        attempts_by_phase[next_id] = attempts_by_phase.get(next_id, 0) + 1
                    else:
                        attempts_by_phase[next_id] = 0
                except Exception as e:
                    print(f"\nError during agent execution: {e}")
                continue

            if user_input.lower() == 'approve':
                if not has_initial_run:
                    print("Error: No 3D scene has been built yet. Please provide design requirements first.")
                    continue
                print("\n[Project Overlord] Finalizing the set...")
                
                # Ask the agent to describe the final scene for the metadata
                print("[Project Overlord] Asking agent for final scene description...")
                try:
                    scene_description = await agent.chat_and_stream(
                        "Please write a short, 2-sentence description of the final 3D set you built, detailing its layout, style, and key elements. Do not include any other text.",
                        print_output=False
                    )
                    scene_description = scene_description.strip()
                except Exception as e:
                    print(f"Warning: Failed to get description from agent ({e}). Using prompt as fallback.")
                    scene_description = expanded_prompt
 
                try:
                    json_path = finalize_set(
                        set_id,
                        session_dir,
                        scene_description,
                        api_key,
                        target_archetypes=target_archetypes,
                        render_coverage_sheet=render_coverage_sheet,
                        output_dir=output_dir,
                        provider=fast_t["provider"],
                        model_name=fast_t["model"],
                        local_ollama_models=local_models,
                    )
                    
                    # Run compliance validation
                    from validate_archetype_compliance import validate_compliance
                    manifest_path = os.path.abspath(os.path.join(workspace_dir, "blender", "archetype_manifest.json"))
                    has_explicit_dims = bool(
                        parsed_spec
                        and not inflate_to_archetypes
                        and (parsed_spec.get("explicit_dimensions") or parsed_spec.get("dimensions_m"))
                    )
                    compliance_res = validate_compliance(
                        json_path, manifest_path, target_archetypes, explicit_dimensions=has_explicit_dims
                    )
                    metrics.compliance_passed = bool(compliance_res["passed"])
                    
                    if not compliance_res["passed"]:
                        print("\n[Compliance] ❌ Set did not pass compliance validation!")
                        print(compliance_res["report"])

                        if getattr(agent, "budget_halted", False):
                            metrics.budget_halted = True
                            print(
                                f"\n[Error] Cannot run compliance correction: agent reached budget/quota limit "
                                f"({getattr(agent, 'last_stop_reason', 'UNKNOWN')}). Scene script preserved on disk."
                            )
                            break

                        compliance_attempts += 1
                        metrics.compliance_attempts = compliance_attempts
                        if compliance_attempts > 3:
                            print("\n[Error] Agent failed to satisfy compliance requirements after 3 attempts. Aborting.")
                            sys.exit(1)
                            
                        print("\n[Project Overlord] Sending compliance report to agent for correction...")
                        
                        # Build message for agent
                        correction_msg = (
                            f"=== ARCHETYPE COMPLIANCE FAILURE (CRITICAL: Fix these issues to finalize set) ===\n"
                            f"The generated standing set metadata/scene does not satisfy the requirements of target archetype(s): "
                            f"{', '.join(target_archetypes)}.\n\n"
                            f"{compliance_res['report']}\n\n"
                            f"Please modify the python script to fix these errors (e.g. adjust room sizes, add/rename Empties with correct snap_name and archetype_tags). "
                            f"Remember to call run_blender() and render_viewport() after your script changes to update the scene."
                        )
                        
                        # Send correction contents
                        correction_contents = [correction_msg]
                        render_path, overview_path, topdown_path = find_latest_renders(session_dir)
                        if render_path:
                            try:
                                correction_contents.append(Image.from_file(render_path))
                            except Exception:
                                pass
                                
                        last_agent_response_text = await agent.chat_and_stream(correction_contents)
                        has_initial_run = True
                        if auto_complete and getattr(agent, "budget_halted", False):
                            print(
                                f"\n[Error] Auto-complete halted after compliance correction: agent reached budget/quota limit "
                                f"({getattr(agent, 'last_stop_reason', 'UNKNOWN')}). Scene script preserved on disk."
                            )
                            break
                        continue
                    
                    metrics.passed = True
                    exported_dir = os.path.dirname(json_path)
                    print(f"\n[Success] Set '{set_id}' has been exported successfully and passed all compliance checks!")
                    print(f"  Blend file: {os.path.join(exported_dir, f'{set_id}.blend')}")
                    print(f"  Metadata:   {json_path}")
                    break
                except Exception as e:
                    print(f"\nError finalising set: {e}")
                    # Allow user to try again or edit
                    continue

            # Send feedback to the agent
            feedback_contents = []
            feedback_text = user_input
            attached_img = None
            screenshot_desc = None

            # Support screenshot attachment via command: /screenshot <path> [feedback]
            if user_input.startswith("/screenshot "):
                cmd_content = user_input[len("/screenshot "):].strip()
                if cmd_content.startswith('"'):
                    end_idx = cmd_content.find('"', 1)
                    if end_idx != -1:
                        screenshot_path = cmd_content[1:end_idx]
                        feedback_text = cmd_content[end_idx+1:].strip() or "Attached screenshot of the viewport."
                    else:
                        screenshot_path = cmd_content.replace('"', '')
                        feedback_text = "Attached screenshot of the viewport."
                elif cmd_content.startswith("'"):
                    end_idx = cmd_content.find("'", 1)
                    if end_idx != -1:
                        screenshot_path = cmd_content[1:end_idx]
                        feedback_text = cmd_content[end_idx+1:].strip() or "Attached screenshot of the viewport."
                    else:
                        screenshot_path = cmd_content.replace("'", "")
                        feedback_text = "Attached screenshot of the viewport."
                else:
                    parts = cmd_content.split(" ", 1)
                    screenshot_path = parts[0]
                    feedback_text = parts[1].strip() if len(parts) > 1 else "Attached screenshot of the viewport."

                # Resolve relative path from workspace root if not absolute
                if not os.path.isabs(screenshot_path):
                    resolved_path = os.path.abspath(os.path.join(workspace_dir, screenshot_path))
                else:
                    resolved_path = screenshot_path

                if os.path.exists(resolved_path):
                    print(f"[Project Overlord] Attaching custom screenshot: {resolved_path}")
                    try:
                        attached_img = Image.from_file(resolved_path)
                        screenshot_desc = await describe_screenshot(
                            resolved_path,
                            api_key,
                            provider=vision_t["provider"],
                            model_name=vision_t["model"],
                            local_ollama_models=local_models,
                        )
                    except Exception as e:
                        print(f"Warning: Could not load screenshot ({e})")
                else:
                    print(f"Error: Screenshot file not found at {resolved_path}")
                    feedback_text = user_input

            # Inject description into feedback context
            if screenshot_desc:
                feedback_prompt = (
                    f"Here is the latest status of the scene.\n\n"
                    f"User feedback: {feedback_text}\n\n"
                    f"[Screenshot Analysis of attached image {os.path.basename(resolved_path)}]:\n"
                    f"{screenshot_desc}"
                )
            else:
                phase_ctx = ""
                if current_phase_id:
                    idx = get_phase_index(current_phase_id)
                    if idx >= 0:
                        _, name, _ = PHASES[idx]
                        phase_ctx = f" You are currently in Phase {current_phase_id} ({name})."
                # Inject verification issues into feedback context if present
                verification_ctx = ""
                if last_verification_issues:
                    verification_ctx = f"\n\n{last_verification_issues}\n\n"
                feedback_prompt = f"Here is the latest status of the scene.{phase_ctx}{verification_ctx} User feedback: {feedback_text}"

            # Build multimodal content list
            feedback_contents.append(feedback_prompt)
            
            if attached_img:
                feedback_contents.append(attached_img)
            
            if has_render:
                try:
                    print("[Project Overlord] Loading latest camera viewport render...")
                    feedback_contents.append(Image.from_file(render_path))
                except Exception as e:
                    print(f"Warning: Could not load render image ({e})")
                    
            if has_overview:
                try:
                    print("[Project Overlord] Loading latest wireframe layout overview...")
                    feedback_contents.append(Image.from_file(overview_path))
                except Exception as e:
                    print(f"Warning: Could not load wireframe overview ({e})")

            if has_topdown:
                try:
                    print("[Project Overlord] Loading latest top-down floor plan overview...")
                    feedback_contents.append(Image.from_file(topdown_path))
                except Exception as e:
                    print(f"Warning: Could not load top-down overview ({e})")

            if len(feedback_contents) == 1:
                # Fallback to text-only if no images could be attached
                if screenshot_desc:
                    feedback_contents = [
                        f"User feedback: {feedback_text}\n\n"
                        f"[Screenshot Analysis of attached image]:\n"
                        f"{screenshot_desc}"
                    ]
                else:
                    feedback_contents = [feedback_text]

            if not has_initial_run:
                # Treat this input as the initial prompt
                init_prompt = feedback_text
                if not existing_script and not screenshot_desc:
                    init_prompt = await expand_prompt_if_needed(
                        feedback_text, api_key, reference_image_path=reference_image,
                        provider=planner_t["provider"], model_name=planner_t["model"],
                    )
                if screenshot_desc:
                    init_prompt = (
                        f"{init_prompt}\n\n"
                        f"[Screenshot Analysis of attached image {os.path.basename(resolved_path)}]:\n"
                        f"{screenshot_desc}"
                    )
                
                contents = []
                if existing_script_content:
                    if img:
                        initial_prompt = (
                            "At the very start of your response, you MUST first write a detailed, structural description "
                            "of the provided reference image (detailing the room scale, architectural layout, light source positions, "
                            "and the exact quantity of major assets like seating, pillars, or tables).\n\n"
                            "You are starting with an existing design. Below is the current Python script for the scene. "
                            "Inspect the attached EEVEE render and wireframe overview of the current scene, perform a "
                            "visual gap analysis comparing it with the reference image, and modify the script to improve it. "
                            "Do not start from scratch. Maintain the existing structure and build upon it.\n\n"
                            "Existing Script:\n"
                            "```python\n"
                            f"{existing_script_content}\n"
                            "```\n\n"
                            f"User's refinement instructions: '{init_prompt}'"
                        )
                        contents.append(initial_prompt)
                        contents.append(img)
                    else:
                        initial_prompt = (
                            "You are starting with an existing design. Below is the current Python script for the scene. "
                            "Inspect the attached EEVEE render and wireframe overview of the current scene, and modify the script "
                            "to satisfy the user's instructions. Do not start from scratch. Maintain the existing structure and build upon it.\n\n"
                            "Existing Script:\n"
                            "```python\n"
                            f"{existing_script_content}\n"
                            "```\n\n"
                            f"User's refinement instructions: '{init_prompt}'"
                        )
                        contents.append(initial_prompt)
                    
                    if os.path.exists(render_path):
                        contents.append(Image.from_file(render_path))
                    if os.path.exists(overview_path):
                        contents.append(Image.from_file(overview_path))
                    if os.path.exists(topdown_path):
                        contents.append(Image.from_file(topdown_path))
                else:
                    if img:
                        initial_prompt = (
                            "At the very start of your response, you MUST first write a detailed, structural description "
                            "of the provided reference image (detailing the room scale, architectural layout, light source positions, "
                            "and the exact quantity of major assets like seating, pillars, or tables).\n\n"
                            "Then, before writing any Python script or code blocks, you MUST first call the `query_asset_catalog` tool "
                            "for the major furniture pieces and appliances in the scene (e.g. stools, refrigerators, ovens, sinks, tables) "
                            "to check if a high-fidelity GLB asset exists. Keep your queries batched to a "
                            "maximum of 4-5 items in this turn. After Phase 1a is approved, you will query for all remaining "
                            "dressing props in Phase 1b. Once you receive the tool outputs in the next turn, you can write the Python "
                            "script designed around those assets' actual dimensions.\n\n"
                            f"User's prompt: '{init_prompt}'"
                        )
                        contents.append(initial_prompt)
                        contents.append(img)
                    else:
                        initial_prompt = (
                            "You are beginning a new 3D standing set project (Phase 1a: Shell & Major Assets). "
                            "Before planning the layout or writing any Python script/code blocks, "
                            "you MUST first call the `query_asset_catalog` tool for the major furniture pieces and appliances "
                            "in the design specification (e.g. stools, refrigerators, ovens, sinks, tables) to discover if matching "
                            "high-fidelity GLB assets are available. Keep your queries batched to a "
                            "maximum of 4-5 items in this turn. After Phase 1a is approved, you will query for all remaining "
                            "dressing props in Phase 1b. Once you receive the tool outputs in the next turn, you can write the Python "
                            "script designed around those assets' actual dimensions.\n\n"
                            f"Design Specification: {init_prompt}"
                        )
                        contents.append(initial_prompt)

                if attached_img:
                    contents.append(attached_img)

                turn_start_ts = time.time()
                print("\n[AI Agent] Analyzing requirements and building the scene...")
                try:
                    last_agent_response_text = await agent.chat_and_stream(contents)
                    has_initial_run = True
                    marker = clamp_phase_marker(
                        parse_phase_marker(last_agent_response_text),
                        current_phase_id,
                        expected_next_id="1a",
                    )
                    verify_phase = marker or current_phase_id or "1a"
                    # Run verification after deferred initial turn
                    vr = await run_scene_verification(
                        session_dir, blender_path, expanded_prompt, api_key, reference_image, verify_phase,
                        set_spec=set_spec, vision_provider=vision_t["provider"], vision_model=vision_t["model"],
                        fast_provider=fast_t["provider"], fast_model=fast_t["model"],
                        min_render_mtime=turn_start_ts, require_fresh_render=bool(marker),
                        local_ollama_models=local_models,
                    )
                    if vr is not None:
                        fb1_w, fb1_fc = extract_warning_codes_from_vr(vr)
                        if not vr.passed:
                            correction_text, last_verification_issues, corr_retries, corr_passed, end_w, end_fc = await auto_correct_from_verification(
                                agent, vr, expanded_prompt, session_dir, api_key, reference_image,
                                current_phase=verify_phase, set_spec=set_spec,
                                vision_provider=vision_t["provider"], vision_model=vision_t["model"],
                                fast_provider=fast_t["provider"], fast_model=fast_t["model"],
                                local_ollama_models=local_models,
                            )
                            metrics.record_phase(
                                verify_phase,
                                first_pass=False,
                                retries=corr_retries,
                                passed=corr_passed,
                                skipped=bool(getattr(vr, "skipped", False)),
                                warning_codes=sorted(set(fb1_w) | set(end_w)),
                                failed_checks=sorted(set(fb1_fc) | set(end_fc)),
                            )
                            if correction_text:
                                last_agent_response_text = correction_text
                                # Only accept phase marker if issues resolved
                                if corr_passed and not last_verification_issues:
                                    resolved_marker = clamp_phase_marker(
                                        parse_phase_marker(correction_text),
                                        current_phase_id,
                                        expected_next_id="1a",
                                    ) or marker
                                    current_phase_id = resolved_marker or verify_phase
                                    save_session_state(session_dir, current_phase_id)
                        else:
                            if not getattr(vr, "skipped", False):
                                current_phase_id = marker or verify_phase
                            elif marker:
                                current_phase_id = marker
                            if current_phase_id:
                                save_session_state(session_dir, current_phase_id)
                            metrics.record_phase(
                                verify_phase,
                                first_pass=True,
                                retries=0,
                                passed=True,
                                skipped=bool(getattr(vr, "skipped", False)),
                                warning_codes=fb1_w,
                                failed_checks=fb1_fc,
                            )
                            last_verification_issues = vr.issues_for_agent or ""
                except Exception as e:
                    print(f"\nError during agent execution: {e}")
                continue

            turn_start_ts = time.time()
            print("\n[AI Agent] Refining the scene...")
            try:
                last_agent_response_text = await agent.chat_and_stream(feedback_contents)
                marker = clamp_phase_marker(
                    parse_phase_marker(last_agent_response_text),
                    current_phase_id,
                )
                if marker:
                    current_phase_id = marker
                # Run verification: every turn in Phase 1a, phase boundaries otherwise
                should_verify = (
                    current_phase_id is None  # Not yet in any phase
                    or current_phase_id == "1a"  # Always verify during Phase 1a
                    or marker is not None  # Phase just completed
                )
                if should_verify:
                    vr = await run_scene_verification(
                        session_dir, blender_path, expanded_prompt, api_key, reference_image, current_phase_id,
                        set_spec=set_spec, vision_provider=vision_t["provider"], vision_model=vision_t["model"],
                        fast_provider=fast_t["provider"], fast_model=fast_t["model"],
                        min_render_mtime=turn_start_ts, require_fresh_render=bool(marker is not None),
                        local_ollama_models=local_models,
                    )
                    if vr is not None:
                        fb2_w, fb2_fc = extract_warning_codes_from_vr(vr)
                        if not vr.passed:
                            correction_text, last_verification_issues, corr_retries, corr_passed, end_w, end_fc = await auto_correct_from_verification(
                                agent, vr, expanded_prompt, session_dir, api_key, reference_image,
                                current_phase=current_phase_id or "1a", set_spec=set_spec,
                                vision_provider=vision_t["provider"], vision_model=vision_t["model"],
                                fast_provider=fast_t["provider"], fast_model=fast_t["model"],
                                local_ollama_models=local_models,
                            )
                            metrics.record_phase(
                                current_phase_id or "unknown",
                                first_pass=False,
                                retries=corr_retries,
                                passed=corr_passed,
                                skipped=bool(getattr(vr, "skipped", False)),
                                warning_codes=sorted(set(fb2_w) | set(end_w)),
                                failed_checks=sorted(set(fb2_fc) | set(end_fc)),
                            )
                            if correction_text:
                                last_agent_response_text = correction_text
                                # Only accept phase marker if issues resolved
                                if not last_verification_issues:
                                    new_marker = clamp_phase_marker(
                                        parse_phase_marker(correction_text),
                                        current_phase_id,
                                    )
                                    if new_marker:
                                        current_phase_id = new_marker
                                    if current_phase_id:
                                        save_session_state(session_dir, current_phase_id)
                        else:
                            if current_phase_id:
                                save_session_state(session_dir, current_phase_id)
                            metrics.record_phase(
                                current_phase_id or "unknown",
                                first_pass=True,
                                retries=0,
                                passed=True,
                                skipped=bool(getattr(vr, "skipped", False)),
                                warning_codes=fb2_w,
                                failed_checks=fb2_fc,
                            )
                            last_verification_issues = vr.issues_for_agent or ""
                else:
                    last_verification_issues = ""  # Clear stale issues
            except Exception as e:
                print(f"\nError during agent execution: {e}")
    finally:
        if "agent" in locals() and getattr(agent, "budget_halted", False):
            metrics.budget_halted = True
        metrics.save(session_dir)

def normalize_set_spec_dimensions(
    set_spec: dict,
    target_archetypes: list,
    manifest: dict,
    inflate_to_archetypes: bool = False,
) -> dict:
    """Pre-flight archetype dimension normalization.

    By default, explicit dimensions_m supplied in set_spec are authoritative (preventing
    intimate 3.5m-6m rooms from inflating to 8x8m archetype defaults), while clamping any
    zone position_hint inside the room walls. Pass inflate_to_archetypes=True (or omit
    explicit dimensions) to auto-expand to the maximum target archetype room_size_m.
    """
    if not set_spec:
        return set_spec

    explicit_list_dims = isinstance(set_spec.get("dimensions_m"), list) and len(set_spec["dimensions_m"]) == 3
    explicit_flag = bool(set_spec.get("explicit_dimensions"))
    dims = set_spec.get("dimensions_m")
    if not dims or len(dims) != 3:
        if isinstance(set_spec.get("dimensions"), dict):
            d = set_spec["dimensions"]
            dims = [float(d.get("width", 0.0)), float(d.get("depth", 0.0)), float(d.get("height", 0.0))]
        else:
            return set_spec

    curr_w, curr_l, curr_h = float(dims[0]), float(dims[1]), float(dims[2])
    if (explicit_flag or explicit_list_dims) and not inflate_to_archetypes and curr_w > 0 and curr_l > 0 and curr_h > 0:
        set_spec["explicit_dimensions"] = True
        half_w_limit = max(0.2, curr_w / 2.0 - 0.35)
        half_l_limit = max(0.2, curr_l / 2.0 - 0.35)
        for z in set_spec.get("zones", []) or []:
            if isinstance(z, dict) and isinstance(z.get("position_hint"), list) and len(z["position_hint"]) >= 2:
                px = max(-half_w_limit, min(half_w_limit, float(z["position_hint"][0])))
                py = max(-half_l_limit, min(half_l_limit, float(z["position_hint"][1])))
                z["position_hint"][0] = round(px, 2)
                z["position_hint"][1] = round(py, 2)
        if target_archetypes and manifest:
            larger = [
                aid for aid in target_archetypes
                if aid in manifest and any(
                    curr < float(req) * 0.95
                    for curr, req in zip((curr_w, curr_l, curr_h), manifest[aid].get("room_size_m", [0, 0, 0]))
                )
            ]
            if larger:
                print(
                    f"\n[Pre-Flight Archetype Normalization] ℹ️ Preserving explicit SetSpec dimensions "
                    f"[{curr_w}m, {curr_l}m, {curr_h}m] over larger archetype standard(s) {larger} "
                    f"(pass --inflate-to-archetypes to auto-expand)."
                )
        return set_spec

    if not target_archetypes or not manifest:
        return set_spec

    max_arch_w = curr_w
    max_arch_l = curr_l
    max_arch_h = curr_h
    limiting_arch = None

    for arch_id in target_archetypes:
        arch = manifest.get(arch_id)
        if not arch:
            continue
        arch_dims = arch.get("room_size_m", [0.0, 0.0, 0.0])
        req_w = float(arch_dims[0]) if len(arch_dims) > 0 else 0.0
        req_l = float(arch_dims[1]) if len(arch_dims) > 1 else 0.0
        req_h = float(arch_dims[2]) if len(arch_dims) > 2 else 0.0

        needs_bump = False
        if req_w > 0 and curr_w < req_w * 0.95:
            max_arch_w = max(max_arch_w, req_w)
            needs_bump = True
        if req_l > 0 and curr_l < req_l * 0.95:
            max_arch_l = max(max_arch_l, req_l)
            needs_bump = True
        if req_h > 0 and curr_h < req_h * 0.95:
            max_arch_h = max(max_arch_h, req_h)
            needs_bump = True

        if needs_bump:
            limiting_arch = arch_id

    if max_arch_w > curr_w or max_arch_l > curr_l or max_arch_h > curr_h:
        new_dims = [round(max_arch_w, 2), round(max_arch_l, 2), round(max_arch_h, 2)]
        print(
            f"\n[Pre-Flight Archetype Normalization] ⚠️ Input room dimensions [{curr_w}m, {curr_l}m, {curr_h}m] "
            f"are smaller than standard requirements for target archetype '{limiting_arch}'."
        )
        print(
            f"[Pre-Flight Archetype Normalization] ✅ Upgraded room dimensions upfront to: "
            f"{new_dims[0]}m (W) x {new_dims[1]}m (L) x {new_dims[2]}m (H).\n"
        )
        set_spec["dimensions_m"] = new_dims
        if "dimensions" in set_spec and isinstance(set_spec["dimensions"], dict):
            set_spec["dimensions"]["width"] = new_dims[0]
            set_spec["dimensions"]["depth"] = new_dims[1]
            set_spec["dimensions"]["height"] = new_dims[2]

    return set_spec


def main():
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(line_buffering=True)
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Project Overlord: AI-Powered 3D Scene Designer")
    parser.add_argument("--set-id", help="Unique identifier for the set (e.g. ballroom, office_lobby)")
    parser.add_argument("--reference-image", help="Path to initial reference image to replicate in 3D")
    parser.add_argument("--generate-reference", action="store_true", help="Automatically generate reference image before 3D generation (Nano Banana or ComfyUI)")
    parser.add_argument("--archetype", help="Comma-separated archetype IDs to target (e.g. bedside_visitor,hospital_room_3p)")
    
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prompt", help="Initial description of what the 3D scene should contain")
    group.add_argument("--prompt-file", help="Path to a text file containing the initial description")
    group.add_argument("--set-spec", help="Path to a JSON set-spec file to define the set design")
    
    parser.add_argument("--existing-script", help="Path to an existing scene_builder.py script to start from")
    parser.add_argument("--auto-complete", "--auto", action="store_true", help="Automatically complete all phases and approve")
    parser.add_argument("--strict-spec", action="store_true", help="Bypass auto-normalization of set_spec against canonical location layout blueprints")
    parser.add_argument("--inflate-to-archetypes", action="store_true", help="Expand explicit SetSpec dimensions_m up to target archetype room_size_m minimums")
    parser.add_argument("--clean-session", action="store_true", help="Purge stale renders and scripts from the session directory before starting")
    parser.add_argument("--render-coverage-sheet", action="store_true", help="Render a 6-panel 3x2 coverage contact sheet during finalization")
    parser.add_argument("--output-dir", help="Optional directory to export finalized .blend/.json (defaults to blender/sets/)")
    parser.add_argument("--session-dir", help="Optional override for the session working directory")
    parser.add_argument(
        "--provider",
        choices=["auto", "gemini", "ollama", "ollama-cloud"],
        default="auto",
        help="Model provider: 'gemini', 'ollama' (local 4090), 'ollama-cloud', or 'auto' (default)",
    )
    parser.add_argument("--thinking-model", "--planner-model", dest="planner_model", default=None, help="Phase 1a planner model override (supports ollama:<model>)")
    parser.add_argument("--model", "--builder-model", dest="builder_model", default=None, help="Phase 1b-5 builder model override (supports ollama:<model>)")
    parser.add_argument("--vision-model", default=None, help="Vision verification model override (supports ollama:<model>)")
    parser.add_argument("--fast-model", default=None, help="Fast utility model override (catalog filter, finalize metadata)")
    parser.add_argument(
        "--image-provider",
        choices=["auto", "gemini", "comfyui"],
        default="auto",
        help="Reference image generator for --generate-reference ('auto', 'gemini', or 'comfyui')",
    )

    args = parser.parse_args()

    planner_target = resolve_overlord_model_target("planner", provider=args.provider, explicit_model=args.planner_model)
    builder_target = resolve_overlord_model_target("builder", provider=args.provider, explicit_model=args.builder_model)
    vision_target = resolve_overlord_model_target("vision", provider=args.provider, explicit_model=args.vision_model)
    fast_target = resolve_overlord_model_target("fast", provider=args.provider, explicit_model=args.fast_model)
    local_ollama_models = collect_local_ollama_models([planner_target, builder_target, vision_target, fast_target])

    # Load manifest upfront so all paths can validate archetypes and normalize dimensions
    workspace_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    manifest_path = os.path.abspath(os.path.join(workspace_dir, "blender", "archetype_manifest.json"))
    if not os.path.exists(manifest_path):
        print(f"[Project Overlord] Archetype manifest not found. Generating it at {manifest_path}...")
        try:
            import subprocess
            subprocess.run([sys.executable, os.path.abspath(os.path.join(workspace_dir, "blender", "generate_archetype_manifest.py"))], check=True)
        except Exception as e:
            print(f"Error generating manifest: {e}")
            sys.exit(1)
            
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    set_spec_dict = None
    target_archetypes = []

    if args.set_spec:
        if not os.path.exists(args.set_spec):
            print(f"Error: Set spec file not found at {args.set_spec}")
            sys.exit(1)
        try:
            with open(args.set_spec, "r", encoding="utf-8") as f:
                raw_set_spec = json.load(f)
        except Exception as e:
            print(f"Error reading set spec file: {e}")
            sys.exit(1)

        multi_sets = raw_set_spec.get("sets") if isinstance(raw_set_spec, dict) else None
        specs_to_build = []
        if isinstance(multi_sets, list) and len(multi_sets) > 1:
            all_ids = [s.get("set_id") for s in multi_sets if isinstance(s, dict) and s.get("set_id")]
            print(f"\n[Project Overlord] 📦 Multiple sets detected in {args.set_spec} ({len(all_ids)} sets): {', '.join(all_ids)}")
            if args.set_id:
                matched = [s for s in multi_sets if isinstance(s, dict) and s.get("set_id") == args.set_id]
                if not matched:
                    print(f"Error: Set ID '{args.set_id}' not found in {args.set_spec}. Available set IDs: {', '.join(all_ids)}")
                    sys.exit(1)
                specs_to_build = [matched[0]]
            elif args.auto_complete:
                print(f"[Project Overlord] Building all {len(multi_sets)} sets sequentially (--auto-complete)...")
                specs_to_build = [s for s in multi_sets if isinstance(s, dict)]
            else:
                print(f"[Project Overlord] Building primary set '{all_ids[0]}'. Pass --set-id <id> to build another set ({', '.join(all_ids[1:])}) or --auto-complete to build all.")
                specs_to_build = [multi_sets[0]]
        else:
            specs_to_build = [raw_set_spec]

        built_set_ids = []
        for idx, current_spec in enumerate(specs_to_build):
            set_spec_dict = dict(current_spec)
            set_id = (args.set_id if len(specs_to_build) == 1 and args.set_id else None) or set_spec_dict.get("set_id")
            if not set_id:
                print("Error: --set-id is required when set_id is not present in set-spec JSON.")
                sys.exit(1)

            if len(specs_to_build) > 1:
                print("\n" + "=" * 72)
                print(f"[Project Overlord] Building Set {idx + 1}/{len(specs_to_build)}: {set_id}")
                print("=" * 72)

            archetype_input = args.archetype
            if not archetype_input and "compatible_archetypes" in set_spec_dict:
                archetype_input = ",".join(set_spec_dict["compatible_archetypes"])
            if not archetype_input:
                print(f"Error: --archetype is required when compatible_archetypes is not present in set-spec JSON (set: {set_id}).")
                sys.exit(1)

            target_archetypes = [a.strip() for a in archetype_input.split(",") if a.strip()]
            for arch_id in target_archetypes:
                if arch_id not in manifest:
                    print(f"Error: Archetype '{arch_id}' is not valid.")
                    print(f"Available archetypes: {', '.join(sorted(manifest.keys()))}")
                    sys.exit(1)

            # Pre-flight canonical location layout audit & normalization
            strict_spec = getattr(args, "strict_spec", False)
            set_spec_dict, audit_warnings = audit_and_normalize_set_spec(set_spec_dict, strict=strict_spec)
            if audit_warnings:
                print("\n[Project Overlord] Canonical Location Layout Audit:")
                for w in audit_warnings:
                    print(f"  {w}")

            # Pre-flight normalization: preserve explicit SetSpec dimensions unless --inflate-to-archetypes is set
            set_spec_dict = normalize_set_spec_dimensions(
                set_spec_dict, target_archetypes, manifest, inflate_to_archetypes=args.inflate_to_archetypes
            )
            prompt = format_set_spec_prompt(set_spec_dict)
            ref_image = args.reference_image if len(specs_to_build) == 1 else None
            if args.generate_reference and not ref_image:
                from previs import generate_set_previs
                try:
                    ref_img_path, p_meta = generate_set_previs(
                        set_spec_dict,
                        provider=planner_target["provider"],
                        model_name=planner_target["model"],
                        image_provider=args.image_provider,
                    )
                    ref_image = ref_img_path
                    print(f"[Project Overlord] Set reference image generated: {ref_image}")
                    if isinstance(p_meta, dict):
                        for k in ["primary_wall_material", "ceiling_type", "cinematic_trope", "trope_deconstruction"]:
                            if k in p_meta and k not in set_spec_dict:
                                set_spec_dict[k] = p_meta[k]
                        prompt = format_set_spec_prompt(set_spec_dict)
                except Exception as e:
                    print(f"[Project Overlord] Warning: Failed to generate reference image: {e}")
            elif not ref_image:
                candidate_ref = os.path.join(workspace_dir, "output", f"reference_{set_id}.png")
                if os.path.exists(candidate_ref):
                    ref_image = candidate_ref
                    print(f"[Project Overlord] Auto-discovered existing set reference image: {ref_image}")

            if ref_image:
                sidecar_json = os.path.splitext(ref_image)[0] + ".json"
                if os.path.exists(sidecar_json):
                    try:
                        with open(sidecar_json, "r", encoding="utf-8") as f:
                            p_meta = json.load(f)
                        if isinstance(p_meta, dict):
                            for k in ["primary_wall_material", "ceiling_type", "cinematic_trope", "trope_deconstruction"]:
                                if k in p_meta and k not in set_spec_dict:
                                    set_spec_dict[k] = p_meta[k]
                            prompt = format_set_spec_prompt(set_spec_dict)
                    except Exception as e:
                        print(f"[Project Overlord] Note: Could not load reference image sidecar metadata: {e}")

            asyncio.run(
                interactive_loop(
                    set_id,
                    ref_image,
                    prompt,
                    args.existing_script,
                    args.auto_complete,
                    target_archetypes,
                    set_spec=set_spec_dict,
                    clean_session=args.clean_session,
                    inflate_to_archetypes=args.inflate_to_archetypes,
                    render_coverage_sheet=args.render_coverage_sheet,
                    output_dir=args.output_dir,
                    session_dir_override=(
                        os.path.join(args.session_dir, set_id)
                        if args.session_dir and len(specs_to_build) > 1
                        else args.session_dir
                    ),
                    planner_target=planner_target,
                    builder_target=builder_target,
                    vision_target=vision_target,
                    fast_target=fast_target,
                    local_ollama_models=local_ollama_models,
                )
            )
            built_set_ids.append(set_id)

        if len(built_set_ids) > 1:
            print("\n" + "🎉 " * 36)
            print(f"[Project Overlord] Completed all {len(built_set_ids)} sets:")
            for sid in built_set_ids:
                print(f"  • {sid} -> blender/sets/{sid}.blend")
            print(f"👉 Next step Set IDs: {', '.join(built_set_ids)}")
            print("🎉 " * 36 + "\n")
        return
    elif args.prompt_file:
        if not args.set_id:
            print("Error: the following argument is required: --set-id")
            sys.exit(1)
        if not args.archetype:
            print("Error: the following argument is required: --archetype")
            sys.exit(1)
        set_id = args.set_id
        archetype_input = args.archetype

        if not os.path.exists(args.prompt_file):
            print(f"Error: Prompt file not found at {args.prompt_file}")
            sys.exit(1)
        try:
            with open(args.prompt_file, "r", encoding="utf-8") as f:
                prompt = f.read().strip()
        except Exception as e:
            print(f"Error reading prompt file: {e}")
            sys.exit(1)

        target_archetypes = [a.strip() for a in archetype_input.split(",") if a.strip()]
        for arch_id in target_archetypes:
            if arch_id not in manifest:
                print(f"Error: Archetype '{arch_id}' is not valid.")
                print(f"Available archetypes: {', '.join(sorted(manifest.keys()))}")
                sys.exit(1)
    else:
        if not args.set_id:
            print("Error: the following argument is required: --set-id")
            sys.exit(1)
        if not args.archetype:
            print("Error: the following argument is required: --archetype")
            sys.exit(1)
        set_id = args.set_id
        archetype_input = args.archetype
        prompt = args.prompt

        target_archetypes = [a.strip() for a in archetype_input.split(",") if a.strip()]
        for arch_id in target_archetypes:
            if arch_id not in manifest:
                print(f"Error: Archetype '{arch_id}' is not valid.")
                print(f"Available archetypes: {', '.join(sorted(manifest.keys()))}")
                sys.exit(1)

    # Run the async loop
    asyncio.run(
        interactive_loop(
            set_id,
            args.reference_image,
            prompt,
            args.existing_script,
            args.auto_complete,
            target_archetypes,
            set_spec=set_spec_dict,
            clean_session=args.clean_session,
            inflate_to_archetypes=args.inflate_to_archetypes,
            render_coverage_sheet=args.render_coverage_sheet,
            output_dir=args.output_dir,
            session_dir_override=args.session_dir,
            planner_target=planner_target,
            builder_target=builder_target,
            vision_target=vision_target,
            fast_target=fast_target,
            local_ollama_models=local_ollama_models,
        )
    )

if __name__ == "__main__":
    main()
