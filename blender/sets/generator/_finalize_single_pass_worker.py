"""Single-pass headless Blender worker for `finalize.py`.

Consolidates texture relinking/packing, 06_Markers zone & hero-prop Empty injection,
camera-ray backface passthrough ("breakaway walls"), action-zone coverage camera kit
generation, Cycles GPU configuration, a single `bpy.ops.wm.save_mainfile()`, optional
6-panel coverage contact-sheet panel renders, and `extract_metadata.main()` into one
atomic headless Blender invocation.
"""

import json
import os
import sys

import bpy
import mathutils

GENERATOR_DIR = os.path.dirname(os.path.abspath(__file__))
if GENERATOR_DIR not in sys.path:
    sys.path.insert(0, GENERATOR_DIR)

import camera_rigs
import extract_metadata
import scene_lib


def _relink_and_pack_textures() -> int:
    blend_dir = os.path.dirname(bpy.data.filepath) if bpy.data.filepath else os.getcwd()
    textures_dir = os.path.join(blend_dir, "textures")
    relinked = 0
    for img in bpy.data.images:
        if not img.filepath:
            continue
        fname = os.path.basename(bpy.path.abspath(img.filepath) or img.filepath)
        target_path = os.path.join(textures_dir, fname)
        if os.path.exists(target_path):
            img.filepath = f"//textures/{fname}"
            try:
                img.reload()
                if not img.packed_file:
                    img.pack()
                relinked += 1
                print(f"[FinalizeSinglePass] Relinked and packed {img.name} -> //textures/{fname}")
            except Exception as e:
                print(f"[FinalizeSinglePass] Warning packing {img.name}: {e}")
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass
    return relinked


def _inject_missing_markers(set_spec_path: str) -> int:
    if not set_spec_path or not os.path.isfile(set_spec_path):
        return 0
    try:
        with open(set_spec_path, "r", encoding="utf-8") as f:
            spec_data = json.load(f)
        spec_zones = spec_data.get("zones", [])
        spec_hero_props = spec_data.get("hero_props", [])
    except Exception as e:
        print(f"[FinalizeSinglePass] Warning reading set_spec '{set_spec_path}': {e}")
        return 0

    if not spec_zones and not spec_hero_props:
        return 0

    markers_coll = bpy.data.collections.get("06_Markers") or bpy.data.collections.get("Markers")
    if not markers_coll:
        markers_coll = bpy.data.collections.new("06_Markers")
        bpy.context.scene.collection.children.link(markers_coll)

    existing_markers = set()
    for obj in bpy.data.objects:
        if obj.type == "EMPTY":
            sn = obj.get("snap_name") or obj.name
            existing_markers.add(str(sn).lower())
            existing_markers.add(obj.name.lower())

    facing_map = {"north": 0.0, "east": 90.0, "south": 180.0, "west": 270.0}
    radius_map = {"seated": 0.6, "standing": 0.5, "lying": 0.8}
    tags_map = {
        "seated": '["single_seated", "two_shot_seated", "face_to_face_OTS_2P", "interior_standing"]',
        "seated_at_bar": '["single_seated", "two_shot_seated", "seated_at_bar", "face_to_face_OTS_2P", "interior_standing"]',
        "standing": '["single_standing", "interior_standing"]',
        "leaning": '["single_standing", "interior_standing"]',
        "lying": '["single_seated", "at_bedside", "single_lying", "lying_propped", "in_bed", "interior_standing"]',
    }

    dims = spec_data.get("dimensions_m", [6.0, 7.0, 3.0])
    half_w = max(0.5, (float(dims[0]) / 2.0) - 0.5) if len(dims) > 0 else 2.5
    half_l = max(0.5, (float(dims[1]) / 2.0) - 0.5) if len(dims) > 1 else 3.0

    added_count = 0
    zone_locs = {}
    zone_surface_objs = {}

    for sz in spec_zones:
        zid = sz.get("id") or sz.get("name")
        if not zid:
            continue
        posture = str(sz.get("posture", "standing")).lower()
        archetype_tags = tags_map.get(posture, '["single_standing", "interior_standing"]')

        if str(zid).lower() in existing_markers:
            for obj in bpy.data.objects:
                sn = obj.get("snap_name") or obj.name
                if str(sn).lower() == str(zid).lower() or obj.name.lower() == str(zid).lower():
                    try:
                        curr_raw = obj.get("archetype_tags", "[]")
                        curr_tags = json.loads(curr_raw) if isinstance(curr_raw, str) else list(curr_raw)
                        new_tags = json.loads(archetype_tags) if isinstance(archetype_tags, str) else list(archetype_tags)
                        merged = list(dict.fromkeys(curr_tags + new_tags))
                        obj["archetype_tags"] = json.dumps(merged)
                    except Exception:
                        obj["archetype_tags"] = archetype_tags
                    if sz.get("role"):
                        obj["role"] = sz.get("role")
                    obj["entity_kind"] = "action_zone"
                    zone_locs[str(zid).lower()] = obj.matrix_world.translation.copy()
                    surf_name = obj.get("surface_object")
                    if surf_name:
                        surf_obj = bpy.data.objects.get(str(surf_name))
                        if surf_obj is not None:
                            zone_surface_objs[str(zid).lower()] = surf_obj
                    added_count += 1
            continue

        furniture_keyword = str(sz.get("furniture", "")).lower()
        wall_dir = str(sz.get("wall", "")).lower()
        facing_dir = sz.get("facing", "north")
        role = sz.get("role", "")

        target_obj = None
        if furniture_keyword:
            words = [w for w in furniture_keyword.replace("_", " ").split() if len(w) > 2]
            best_score = 0
            for obj in bpy.data.objects:
                if obj.type in ("CAMERA", "LIGHT") or (
                    obj.users_collection and any(c.name == "06_Markers" for c in obj.users_collection)
                ):
                    continue
                oname = obj.name.lower()
                score = sum(1 for w in words if w in oname)
                if score > best_score:
                    best_score = score
                    target_obj = obj

        if target_obj:
            loc = target_obj.matrix_world.translation.copy()
            if posture in ("seated", "seated_at_bar"):
                loc.z = 0.45 if "bar" not in furniture_keyword else 0.75
            elif posture == "lying":
                loc.z = 0.55
            elif posture == "standing":
                loc.z = 0.0
        else:
            z_val = 0.45 if posture == "seated" else (0.55 if posture == "lying" else 0.0)
            if wall_dir == "north":
                loc = mathutils.Vector((0.0, half_l, z_val))
            elif wall_dir == "south":
                loc = mathutils.Vector((0.0, -half_l, z_val))
            elif wall_dir == "east":
                loc = mathutils.Vector((half_w, 0.0, z_val))
            elif wall_dir == "west":
                loc = mathutils.Vector((-half_w, 0.0, z_val))
            else:
                loc = mathutils.Vector((0.0, 0.0, z_val))

        zone_locs[str(zid).lower()] = loc
        facing_deg = (
            facing_map.get(facing_dir.lower(), 0.0)
            if isinstance(facing_dir, str)
            else float(facing_dir)
        )
        footprint_radius = radius_map.get(posture, 0.5)

        e = bpy.data.objects.new(zid, None)
        e.empty_display_type = "PLAIN_AXES"
        e.location = loc
        e["snap_name"] = zid
        e["is_action_zone"] = True
        e["entity_kind"] = "action_zone"
        e["footprint_radius"] = footprint_radius
        e["facing_deg"] = facing_deg
        e["archetype_tags"] = archetype_tags
        if role:
            e["role"] = role
        try:
            e.id_properties_ui("footprint_radius").update(min=-1e39, max=1e39, step=1)
            e.id_properties_ui("facing_deg").update(min=0, max=360, step=1)
        except Exception:
            pass
        markers_coll.objects.link(e)
        added_count += 1
        print(f"[FinalizeSinglePass] Added missing zone Empty '{zid}' at {list(loc)}")

    for hp in spec_hero_props:
        if not isinstance(hp, dict):
            continue
        hpid = hp.get("id")
        if not hpid:
            continue
        placement = hp.get("placement", {})
        ptype = str(placement.get("type", "surface")).lower()
        if ptype == "held":
            continue

        snap_name = str(hpid).lower()
        if snap_name in existing_markers:
            continue

        pzone = str(placement.get("zone", "")).lower()
        base_loc = zone_locs.get(pzone, mathutils.Vector((0.0, 0.0, 0.0)))
        loc = base_loc.copy()
        if ptype == "floor":
            loc.z = 0.0
        elif ptype == "surface":
            surf_obj = zone_surface_objs.get(pzone)
            if surf_obj is not None:
                s_xy = scene_lib.get_object_xy_bounds(surf_obj)
                if s_xy is not None:
                    loc.x = (s_xy[0] + s_xy[1]) * 0.5
                    loc.y = (s_xy[2] + s_xy[3]) * 0.5
                surf_top = surf_obj.get("surface_top_z")
                top_z = float(surf_top) if isinstance(surf_top, (int, float)) else scene_lib.get_object_top_z(surf_obj)
                loc.z = top_z + 0.002
            else:
                loc.z = loc.z + 0.01 if loc.z > 0 else 0.46
        elif ptype == "wall":
            loc.z = 1.5

        e = bpy.data.objects.new(str(hpid), None)
        e.empty_display_type = "PLAIN_AXES"
        e.location = loc
        e["snap_name"] = snap_name
        e["is_hero_prop"] = True
        e["entity_kind"] = "hero_prop"
        e["facing_deg"] = 0.0
        try:
            e.id_properties_ui("facing_deg").update(min=0, max=360, step=1)
        except Exception:
            pass
        markers_coll.objects.link(e)
        added_count += 1
        print(f"[FinalizeSinglePass] Added missing hero prop Empty '{hpid}' at {list(loc)}")

    return added_count


def _configure_eevee_next() -> None:
    scene = bpy.context.scene
    for engine_id in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            scene.render.engine = engine_id
            break
        except Exception:
            continue
    try:
        scene.eevee.use_raytracing = False
    except Exception:
        pass
    try:
        scene.view_settings.view_transform = "AgX"
    except Exception:
        pass


def _configure_cycles_gpu() -> None:
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.samples = 128
    scene.cycles.preview_samples = 32
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPTIX"
    except Exception:
        pass
    if hasattr(scene.cycles, "transparent_max_bounces"):
        scene.cycles.transparent_max_bounces = max(int(scene.cycles.transparent_max_bounces), 12)


def _activate_gpu_compute() -> None:
    try:
        cprefs = bpy.context.preferences.addons["cycles"].preferences
        for dev_type in ("OPTIX", "CUDA"):
            try:
                cprefs.compute_device_type = dev_type
                cprefs.get_devices()
                gpu_devs = [d for d in cprefs.devices if d.type != "CPU"]
                if gpu_devs:
                    for d in cprefs.devices:
                        d.use = d.type != "CPU"
                    return
            except Exception:
                continue
    except Exception:
        pass


def _select_coverage_sheet_cameras(max_panels: int = 6) -> list:
    all_cams = [o for o in bpy.data.objects if o.type == "CAMERA"]
    if not all_cams:
        return []

    def _zone_priority(c) -> tuple[int, str]:
        nl = c.name.lower()
        tz = str(c.get("target_zone", "") or "").lower()
        key = f"{nl} {tz}"
        seat_hits = sum(key.count(k) for k in ("seat", "chair", "desk", "table", "sofa", "couch", "booth", "bed"))
        periph_hits = sum(key.count(k) for k in ("corner", "door", "entry", "exit"))
        return (-seat_hits * 2 + periph_hits * 3, c.name)

    ranked_cams = sorted(all_cams, key=_zone_priority)
    by_name = {c.name: c for c in all_cams}
    selected = []
    used_zones = set()

    def _cam_zone_key(c) -> str:
        tz = str(c.get("target_zone", "") or "").strip().lower()
        if tz:
            return tz
        parts = c.name.lower().split("_")
        return "_".join(parts[1:3]) if len(parts) >= 3 else c.name.lower()

    def _pick(pred, distinct_zone: bool = True):
        for pass_distinct in ([True, False] if distinct_zone else [False]):
            for c in ranked_cams:
                if c in selected:
                    continue
                if pass_distinct and _cam_zone_key(c) in used_zones:
                    continue
                if pred(c):
                    selected.append(c)
                    used_zones.add(_cam_zone_key(c))
                    return True
        return False

    for fixed in ("CAM_master_wide", "CAM_master_reverse"):
        if fixed in by_name and by_name[fixed] not in selected:
            selected.append(by_name[fixed])

    if len(selected) < 2:
        _pick(lambda c: "wide" in c.name.lower() or "master" in c.name.lower(), distinct_zone=False)

    is_ots = lambda c: str(c.get("shot_type", "")).upper() == "OTS" or c.name.lower().endswith("_ots") or "_ots_" in c.name.lower()
    is_two_shot = lambda c: "TWO" in str(c.get("shot_type", "")).upper() or "_two_shot" in c.name.lower() or "_2s_" in c.name.lower()
    is_mcu = lambda c: str(c.get("shot_type", "")).upper() == "MCU" or c.name.lower().endswith("_mcu")

    # 3 & 4: Forward + reverse OTS on distinct zones (prioritizing seated conversational axes)
    _pick(is_ots, distinct_zone=True)
    _pick(is_ots, distinct_zone=True)
    # 5: Primary seated/table Two-Shot
    _pick(is_two_shot, distinct_zone=False)
    # 6: Primary seated/table MCU
    _pick(is_mcu, distinct_zone=False)

    for c in ranked_cams:
        if len(selected) >= max_panels:
            break
        if c not in selected:
            selected.append(c)

    return selected[:max_panels]


def _render_coverage_panels(panel_dir: str, render_engine: str = "EEVEE") -> None:
    os.makedirs(panel_dir, exist_ok=True)
    cams = _select_coverage_sheet_cameras(6)
    if not cams:
        return

    use_cycles = str(render_engine or "EEVEE").strip().upper() == "CYCLES"
    if use_cycles:
        _activate_gpu_compute()
    scene = bpy.context.scene
    orig_cam = scene.camera
    orig_rx = scene.render.resolution_x
    orig_ry = scene.render.resolution_y
    orig_pct = scene.render.resolution_percentage
    orig_samples = getattr(scene.cycles, "samples", 32) if hasattr(scene, "cycles") else 32
    orig_filepath = scene.render.filepath

    panels_meta = []
    try:
        scene.render.resolution_x = 640
        scene.render.resolution_y = 360
        scene.render.resolution_percentage = 100
        if use_cycles and hasattr(scene, "cycles"):
            scene.cycles.samples = 32
        for idx, cam in enumerate(cams):
            out_png = os.path.join(panel_dir, f"panel_{idx}.png")
            scene.camera = cam
            scene.render.filepath = out_png
            bpy.ops.render.render(write_still=True)
            panels_meta.append(
                {
                    "index": idx,
                    "camera": cam.name,
                    "lens_mm": round(float(getattr(cam.data, "lens", 35.0)), 1),
                    "shot_type": str(cam.get("shot_type", "") or ""),
                    "path": out_png,
                }
            )
            print(f"[FinalizeSinglePass] Rendered coverage panel {idx + 1}/{len(cams)}: {cam.name}")
        with open(os.path.join(panel_dir, "panels.json"), "w", encoding="utf-8") as pf:
            json.dump(panels_meta, pf, indent=2)
    finally:
        scene.camera = orig_cam
        scene.render.resolution_x = orig_rx
        scene.render.resolution_y = orig_ry
        scene.render.resolution_percentage = orig_pct
        if use_cycles and hasattr(scene, "cycles"):
            scene.cycles.samples = orig_samples
        scene.render.filepath = orig_filepath


def main() -> None:
    argv = sys.argv
    extra_args = argv[argv.index("--") + 1 :] if "--" in argv else []
    set_spec_path = extra_args[0] if len(extra_args) >= 1 else ""
    coverage_panel_dir = extra_args[1] if len(extra_args) >= 2 else ""
    render_engine = (extra_args[2] if len(extra_args) >= 3 and extra_args[2] else "EEVEE").strip().upper()

    if set_spec_path and os.path.isfile(set_spec_path):
        os.environ["OVERLORD_SET_SPEC_PATH"] = set_spec_path

    _relink_and_pack_textures()
    _inject_missing_markers(set_spec_path)
    # Strip internal plan/helper cameras before generating coverage kits & extracting metadata
    for obj in list(bpy.data.objects):
        if obj.type == "CAMERA" and (
            obj.name == "CAM_plan_topdown"
            or str(obj.get("shot_type", "")).upper() == "PLAN"
            or str(obj.get("entity_kind", "")).lower() == "internal_helper"
        ):
            bpy.data.objects.remove(obj, do_unlink=True)
    configured_shell = scene_lib.enable_camera_backface_passthrough()
    if configured_shell:
        print(f"[FinalizeSinglePass] Enabled camera-ray backface passthrough on {len(configured_shell)} shell mesh(es).")
    camera_rigs.generate_action_zone_camera_kits()
    if render_engine == "CYCLES":
        _configure_cycles_gpu()
    else:
        _configure_eevee_next()

    if bpy.data.filepath:
        bpy.ops.wm.save_mainfile()
        print(f"[FinalizeSinglePass] Saved finalized blend in single atomic pass: {bpy.data.filepath}")

    if coverage_panel_dir:
        _render_coverage_panels(coverage_panel_dir, render_engine=render_engine)

    extract_metadata.main()


if __name__ == "__main__":
    main()
