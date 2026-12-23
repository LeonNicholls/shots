"""
shot_scene_builder.py
======================

Implements the Scene-Per-Shot strategy in Blender:
1. Builds a master base scene (standing set + character mannequins + cameras) and saves `base_scene.blend`.
2. For each shot, creates an isolated `shot_{shot_id}.blend` by linking collections from `base_scene.blend`
   and initializing Library Overrides on armatures, cameras, and set elements.
3. Applies shot-specific beat positioning, posture, and camera alignment in each isolated shot file.
4. Renders beauty pass, depth pass, ID pass, and writes metadata.json for each shot into output/shots/{shot_id}/.
"""

import bpy
import json
import os
import sys
import math
import hashlib
from mathutils import Vector
from typing import Tuple, Dict, Any, List

# Ensure blender directory is in Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from render_scene import (
    _build_with_standing_set,
    _load_set_catalog_entry,
    _composite_standing_set,
    _ensure_scene_materials,
    get_or_create_depth_material,
    _render_id_pass,
    _build_characters_in_frame,
    _compute_shot_hash,
    _check_render_cache,
    _get_or_create_id_material_by_name,
)
from beat_resolver import resolve_beat, apply_beat
from neutral_actor_spawner import spawn_neutral_actor
from previs_scene_builder import _previs_set_vis, _cleanup_set_mannequins, _synthesize_zone_empties, _align_smart_cameras_for_frame

try:
    from asset_loader import AssetLibrary
except ImportError:
    AssetLibrary = None


def _is_camera_or_cam_empty_name(name: str) -> bool:
    if not name:
        return False
    if name.startswith("CAM_") or name.endswith("_FP") or name.endswith("_FT"):
        return True
    return False


def _is_camera_or_cam_empty(o):
    if not o:
        return False
    if getattr(o, "type", None) == 'CAMERA':
        return True
    if getattr(o, "type", None) == 'EMPTY' and (o.name.endswith("_FP") or o.name.endswith("_FT")):
        cam_name = o.name[:-3]
        if cam_name in bpy.data.objects and bpy.data.objects[cam_name].type == 'CAMERA':
            return True
    return False


def build_base_scene(
    binding_path: str,
    templates_dir: str,
    props_lib_path: str,
    out_dir: str,
    standing_set_id: str = None,
    standing_set_catalog_path: str = None,
    force_build: bool = False,
) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
    """Builds master base scene containing full standing set, preloaded mannequins, and cameras."""
    out_dir = os.path.abspath(out_dir)
    binding_path = os.path.abspath(binding_path)
    os.makedirs(out_dir, exist_ok=True)
    
    base_blend_path = os.path.join(out_dir, "base_scene.blend")
    if os.path.exists(base_blend_path) and not force_build:
        print(f"💾 [shot-builder] Preserving existing Master Base Scene (user edits protected): {base_blend_path}")
        with open(binding_path, "r") as f:
            binding = json.load(f)
        return base_blend_path, binding, {}

    print(f"🏗️  [shot-builder] Building Master Base Scene from: {binding_path}")

    with open(binding_path, "r") as f:
        binding = json.load(f)

    archetype_id = binding.get("archetype_id", "")

    lib = None
    if props_lib_path and os.path.exists(props_lib_path) and AssetLibrary:
        manifest_path = props_lib_path.replace(".blend", ".manifest.json")
        lib = AssetLibrary(props_lib_path, manifest_path=manifest_path if os.path.exists(manifest_path) else None)

    standing_set_meta = None
    template = {}

    if standing_set_id and lib:
        result = _build_with_standing_set(
            archetype_id, standing_set_id, lib,
            standing_set_catalog_path, props_lib_path, binding
        )
        if result is not None:
            template, standing_set_meta = result
            print(f"  ✅ Built standing set: {standing_set_id}")

    if not template and archetype_id:
        template_dir = os.path.join(templates_dir, archetype_id)
        blend_path = os.path.join(template_dir, "scene.blend")
        if os.path.exists(blend_path):
            bpy.ops.wm.open_mainfile(filepath=blend_path)
            print(f"  ✅ Loaded archetype blend: {blend_path}")
        template_json_path = os.path.join(template_dir, "template.json")
        if os.path.exists(template_json_path):
            with open(template_json_path, "r") as f:
                template = json.load(f)

    _cleanup_set_mannequins()

    # Hide default archetype hero prop placeholders if present
    for obj in list(bpy.data.objects):
        if obj.name.startswith("HERO_PROP_") or any(k in obj.name.lower() for k in ["coffee_mug", "book__"]):
            obj.hide_render = True
            obj.hide_viewport = True
            for child in getattr(obj, "children_recursive", []):
                child.hide_render = True
                child.hide_viewport = True

    set_root_obj = None
    if standing_set_id:
        set_root_obj = bpy.data.objects.get(f"SET_{standing_set_id}")

    if set_root_obj:
        _synthesize_zone_empties(set_root_obj, binding.get("beats", []))

    slot_to_character = {}
    slot_to_color = {}
    slots_config = binding.get("slots", {})
    identity_colors = ["red", "green", "blue", "yellow", "purple", "cyan"]

    color_idx = 0
    for slot_id, slot_data in slots_config.items():
        if not slot_id.startswith("ACTOR_"):
            continue
        char_id = slot_data.get("character_id", slot_id)
        slot_to_character[slot_id] = char_id
        c_name = slot_data.get("mannequin_color") or identity_colors[color_idx % len(identity_colors)]
        slot_to_color[slot_id] = c_name
        color_idx += 1

    char_postures = {}
    beats = binding.get("beats", [])
    for b in beats:
        for act in b.get("actors", []):
            cid = act.get("id")
            post = act.get("posture", "standing")
            desc = b.get("description", "")
            if cid:
                if cid not in char_postures:
                    char_postures[cid] = set()
                char_postures[cid].add((post, desc))

    preloaded_actors = {}
    for slot_id, char_id in slot_to_character.items():
        req_postures = char_postures.get(char_id, {("standing", "")})
        postures_by_name = {}
        for post, beat_desc in req_postures:
            if post not in postures_by_name:
                postures_by_name[post] = beat_desc

        for post, beat_desc in postures_by_name.items():
            inst_name = char_id if len(postures_by_name) == 1 or post == "standing" else f"{char_id}_{post}"
            actor_obj = bpy.data.objects.get(inst_name)
            if not actor_obj:
                print(f"  🧍 Spawning neutral actor for {slot_id} ({inst_name}, posture={post})...")
                try:
                    actor_obj = spawn_neutral_actor(
                        instance_name=inst_name,
                        posture=post,
                        location=(0, 0, 0),
                        yaw_deg=0.0,
                        description=beat_desc,
                        character_id=char_id,
                        mannequin_color=slot_to_color.get(slot_id, "red")
                    )
                except Exception as e:
                    print(f"  ⚠️ Could not spawn neutral mannequin for {inst_name}: {e}")

            if actor_obj:
                actor_obj["actor_role"] = slot_id
                actor_obj["character_id"] = char_id
                c_color = slot_to_color.get(slot_id, "red")
                actor_obj["mannequin_color"] = c_color
                actor_obj["is_neutral_actor"] = True

                mat = _get_or_create_id_material_by_name(c_color)
                for child in [actor_obj] + list(getattr(actor_obj, "children_recursive", [])):
                    if child.type == 'MESH':
                        if child.data.materials:
                            child.data.materials[0] = mat
                        else:
                            child.data.materials.append(mat)

                preloaded_actors[inst_name] = actor_obj

    # Top-level collections: Master_Set, Master_Cameras, and Char_* collections are direct siblings under Scene Collection
    coll_set = bpy.data.collections.get("Master_Set")
    if not coll_set:
        coll_set = bpy.data.collections.new("Master_Set")
        bpy.context.scene.collection.children.link(coll_set)

    coll_cams = bpy.data.collections.get("Master_Cameras")
    if not coll_cams:
        coll_cams = bpy.data.collections.new("Master_Cameras")
        bpy.context.scene.collection.children.link(coll_cams)

    char_collections = {}
    for slot_id, char_id in slot_to_character.items():
        c_coll_name = f"Char_{char_id}"
        c_coll = bpy.data.collections.get(c_coll_name)
        if not c_coll:
            c_coll = bpy.data.collections.new(c_coll_name)
            bpy.context.scene.collection.children.link(c_coll)
        char_collections[char_id] = c_coll

    # Preserve movable dynamic props (08_Dynamic_Props / is_movable_prop) in a top-level Dynamic_Props
    # collection so shot_files can create Library Overrides and keyframe per-shot visibility/transforms.
    dyn_source_coll = bpy.data.collections.get("08_Dynamic_Props")
    if dyn_source_coll:
        for o in list(dyn_source_coll.objects):
            if o.parent is None or o.parent.name not in dyn_source_coll.objects:
                o["is_movable_prop"] = True

    def _is_movable_prop_member(o):
        if not o:
            return False
        if o.get("is_movable_prop"):
            return True
        curr = o.parent
        visited = set()
        while curr and id(curr) not in visited:
            visited.add(id(curr))
            if curr.get("is_movable_prop"):
                return True
            curr = curr.parent
        return False

    has_dynamic_props = any(_is_movable_prop_member(o) for o in bpy.data.objects)
    coll_dyn_props = None
    if has_dynamic_props:
        coll_dyn_props = bpy.data.collections.get("Dynamic_Props")
        if not coll_dyn_props:
            coll_dyn_props = bpy.data.collections.new("Dynamic_Props")
            bpy.context.scene.collection.children.link(coll_dyn_props)

    # Clean pre-existing subcollections in base_scene so objects belong ONLY to Master_Set, Master_Cameras, Dynamic_Props, or Char_*
    for c in list(bpy.data.collections):
        if c.name not in ["Master_Set", "Master_Cameras", "Dynamic_Props"] and not c.name.startswith("Char_"):
            for o in list(c.objects):
                c.objects.unlink(o)
            if c.name in bpy.context.scene.collection.children:
                bpy.context.scene.collection.children.unlink(c)

    # Build set of known character root names from char_collections keys
    char_root_names = set()
    for cid in char_collections.keys():
        char_root_names.add(cid)

    def _find_char_owner(o):
        """Walk the parent chain to find which character root this object belongs to.
        Returns the character_id string or None if orphan."""
        # 1. Check character_id custom property on this object
        cid = o.get("character_id")
        if cid and cid in char_collections:
            return cid
        # 2. Check if this object IS a character root or starts with one
        for cr in char_root_names:
            if o.name == cr or o.name.startswith(cr + ".") or o.name.startswith(cr + "_"):
                # But only if this is a known character, not a substring match
                # e.g. "DR_VALENTINE_seated" should match "DR_VALENTINE"
                return cr
        # 3. Walk the parent chain
        curr = o.parent
        visited = set()
        while curr and id(curr) not in visited:
            visited.add(id(curr))
            cid = curr.get("character_id")
            if cid and cid in char_collections:
                return cid
            for cr in char_root_names:
                if curr.name == cr or curr.name.startswith(cr + ".") or curr.name.startswith(cr + "_"):
                    return cr
            curr = curr.parent
        return None

    for obj in list(bpy.data.objects):
        if _is_camera_or_cam_empty(obj):
            if obj.name not in coll_cams.objects:
                coll_cams.objects.link(obj)
        else:
            owner = _find_char_owner(obj)
            if owner and owner in char_collections:
                c_coll = char_collections[owner]
                if obj.name not in c_coll.objects:
                    c_coll.objects.link(obj)
            elif coll_dyn_props is not None and _is_movable_prop_member(obj):
                if obj.name not in coll_dyn_props.objects:
                    coll_dyn_props.objects.link(obj)
            elif obj.name not in coll_cams.objects:
                if obj.name not in coll_set.objects:
                    coll_set.objects.link(obj)

    # Ensure character and dynamic prop objects belong ONLY to their overrideable collections and NOT to Master_Set or Scene Root
    char_objs_set = set()
    for c_coll in char_collections.values():
        for o in c_coll.objects:
            char_objs_set.add(o)
    if coll_dyn_props is not None:
        for o in coll_dyn_props.objects:
            char_objs_set.add(o)

    for o in char_objs_set:
        if o.name in coll_set.objects:
            coll_set.objects.unlink(o)
        if o.name in bpy.context.scene.collection.objects:
            try:
                bpy.context.scene.collection.objects.unlink(o)
            except Exception:
                pass

    base_blend_path = os.path.join(out_dir, "base_scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=base_blend_path)
    print(f"💾 Saved Master Base Scene: {base_blend_path}")

    return base_blend_path, binding, standing_set_meta


FRAMES_PER_SHOT = 10  # Timeline length per shot file (frame 1 = start, frame 10 = end)


def _keyframe_obj(obj, frame):
    """Insert location/rotation keyframes on an object at the given frame."""
    if not obj:
        return
    obj.keyframe_insert(data_path="location", frame=frame)
    if obj.rotation_mode == "QUATERNION":
        obj.keyframe_insert(data_path="rotation_quaternion", frame=frame)
    else:
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)
    obj.keyframe_insert(data_path="scale", frame=frame)
    try:
        obj.keyframe_insert(data_path="hide_viewport", frame=frame)
        obj.keyframe_insert(data_path="hide_render", frame=frame)
    except Exception:
        pass
    for child in getattr(obj, "children_recursive", []):
        try:
            child.keyframe_insert(data_path="hide_viewport", frame=frame)
            child.keyframe_insert(data_path="hide_render", frame=frame)
        except Exception:
            pass


def derive_shot_files(
    base_blend_path: str,
    binding: Dict[str, Any],
    out_dir: str,
    standing_set_meta: Dict[str, Any] = None,
    target_shot: str = None,
) -> List[str]:
    """Derives individual shot_{shot_id}.blend files by linking base_scene.blend and creating Library Overrides."""
    shots_dir = os.path.join(out_dir, "shot_files")
    os.makedirs(shots_dir, exist_ok=True)

    shots = binding.get("shots", [])
    slot_to_character = {
        slot_id: slot_data.get("character_id", slot_id)
        for slot_id, slot_data in binding.get("slots", {}).items()
        if slot_id.startswith("ACTOR_")
    }

    derived_files = []
    last_known_state = {}

    # Seed initial character positions (first_positions) for implicit opening beats (e.g. beat_1)
    bpy.ops.wm.open_mainfile(filepath=base_blend_path)
    set_root_obj_init = None
    standing_set_id_init = binding.get("standing_set_id")
    if standing_set_id_init:
        set_root_obj_init = bpy.data.objects.get(f"SET_{standing_set_id_init}")

    first_positions = []
    if binding.get("beats"):
        for beat in binding["beats"]:
            res = resolve_beat({"beat": beat.get("beat_id")}, binding["beats"], set_root_obj_init, binding=binding)
            if res:
                first_positions = res
                break

    for ra in first_positions:
        if abs(ra.position.x) >= 0.01 or abs(ra.position.y) >= 0.01 or abs(ra.position.z) >= 0.01:
            last_known_state[ra.actor_id] = ra

    for idx, shot in enumerate(shots):
        shot_id = shot.get("shot_id", f"shot_{idx+1:02d}")
        if target_shot and shot_id != target_shot:
            continue

        fn_name = shot_id if shot_id.startswith("shot_") else f"shot_{shot_id}"
        shot_blend_path = os.path.join(shots_dir, f"{fn_name}.blend")
        print(f"🎬 [derive-shot] Deriving isolated blend for shot: {shot_id} -> {shot_blend_path}")

        # Clean factory scene & link base_scene.blend collections
        bpy.ops.wm.read_factory_settings(use_empty=True)
        abs_base_path = os.path.abspath(base_blend_path)

        top_cols = {"Master_Set", "Dynamic_Props"} | {f"Char_{cid}" for cid in slot_to_character.values()}
        with bpy.data.libraries.load(abs_base_path, link=True) as (data_from, data_to):
            data_to.collections = [c for c in data_from.collections if c in top_cols]

        # Link Master_Set directly into scene collection (un-overridden live sync — read-only set geometry)
        for col in data_to.collections:
            if col.name == "Master_Set":
                bpy.context.scene.collection.children.link(col)

        # Add Collection Instances for Char_* and Dynamic_Props and make override libraries (so apply_beat can position/toggle per shot)
        override_empties = []
        for col in data_to.collections:
            if col.name.startswith("Char_") or col.name == "Dynamic_Props":
                bpy.ops.object.collection_instance_add(collection=col.name)
                emp = bpy.context.active_object
                override_empties.append(emp)

        bpy.ops.object.select_all(action='DESELECT')
        for emp in override_empties:
            emp.select_set(True)
            bpy.context.view_layer.objects.active = emp
            try:
                bpy.ops.object.make_override_library()
            except Exception as e:
                print(f"  ⚠️ Could not make override for collection {emp.name}: {e}")

        # Append only the camera assigned to this shot (and its FP/FT empties)
        # as 100% LOCAL objects so all camera properties are fully editable in Blender GUI
        shot_camera = shot.get("camera", "")
        shot_cam_names = {shot_camera, f"{shot_camera}_FP", f"{shot_camera}_FT"} if shot_camera else set()
        with bpy.data.libraries.load(abs_base_path, link=False) as (data_from, data_to):
            matching_objs = [n for n in data_from.objects if n in shot_cam_names] if shot_cam_names else []
            if matching_objs:
                data_to.objects = matching_objs
            else:
                if shot_camera:
                    print(f"  ⚠️ Camera '{shot_camera}' not found in base scene for {shot_id}. Falling back to master / available cameras.")
                master_names = {"CAM_master", "CAM_master_FP", "CAM_master_FT"}
                fallback_objs = [n for n in data_from.objects if n in master_names]
                if not fallback_objs:
                    fallback_objs = [n for n in data_from.objects if _is_camera_or_cam_empty_name(n)]
                data_to.objects = fallback_objs

        for obj in data_to.objects:
            if obj and obj.name not in bpy.context.scene.collection.objects:
                bpy.context.scene.collection.objects.link(obj)
            if obj and obj.type == 'CAMERA':
                cam_data = obj.data
                # Spielberg deep-focus camera configuration
                cam_data.sensor_width = 24.89        # Super 35 Standard
                cam_data.sensor_fit = 'AUTO'
                cam_data.dof.use_dof = True
                cam_data.dof.focus_object = None      # No focus-object tracking
                cam_data.dof.focus_distance = 3.0     # Hyperfocal distance
                cam_data.passepartout_alpha = 1.0
                cam_data.show_limits = True
        print(f"  📷 Appended {len(data_to.objects)} camera objects for {shot_camera} (fully editable in GUI)")

        # Remove temporary collection instance empties
        for o in list(bpy.data.objects):
            if o.type == 'EMPTY' and o.instance_type == 'COLLECTION':
                bpy.data.objects.remove(o, do_unlink=True)

        set_root_obj = None
        standing_set_id = binding.get("standing_set_id")
        if standing_set_id:
            set_name = f"SET_{standing_set_id}"
            # bpy.data.objects.get() may return a partial LOCAL copy (from camera
            # appending with link=False) instead of the full linked version from
            # Master_Set. Find the version with the most children — that's the
            # real set root with zone empties attached.
            candidates = [o for o in bpy.data.objects if o.name == set_name]
            if candidates:
                set_root_obj = max(candidates, key=lambda o: len(list(o.children_recursive)))

        # Resolve start beat positions
        start_beat_id = shot.get("beat")
        resolved_start = []
        if start_beat_id and binding.get("beats"):
            resolved_start = resolve_beat(shot, binding["beats"], set_root_obj, binding=binding) or []

        # Inject sticky positions for characters absent from this beat or for implicit opening beats
        resolved_ids = {ra.actor_id for ra in resolved_start} if resolved_start else set()
        for char_id, prev_state in last_known_state.items():
            if char_id not in resolved_ids:
                if abs(prev_state.position.x) >= 0.01 or abs(prev_state.position.y) >= 0.01 or abs(prev_state.position.z) >= 0.01:
                    resolved_start.append(prev_state)

        # Fallback to first_positions if resolved_start is still empty
        if not resolved_start and first_positions:
            resolved_start = list(first_positions)

        # Sort deterministically
        resolved_start.sort(key=lambda ra: ra.actor_id)

        # Update last known state
        for ra in resolved_start:
            if abs(ra.position.x) >= 0.01 or abs(ra.position.y) >= 0.01 or abs(ra.position.z) >= 0.01:
                last_known_state[ra.actor_id] = ra

        if resolved_start:
            preloaded_actors = {}
            for o in bpy.data.objects:
                if o.get("is_neutral_actor") or o.get("character_id") or o.name.startswith("ACTOR_") or any(k in o.name for k in ["LIEUTENANT", "VALENTINE", "CHLOE"]):
                    base_name = o.name.split(".")[0]
                    is_override = not o.library or o.override_library is not None
                    if base_name not in preloaded_actors or is_override:
                        preloaded_actors[base_name] = o
                    preloaded_actors[o.name] = o
                    cid = o.get("character_id")
                    if cid and (cid not in preloaded_actors or is_override):
                        preloaded_actors[cid] = o

            apply_beat(
                resolved_start,
                {},
                {s: c for s, c in slot_to_character.items()},
                slot_to_character,
                set_root_obj,
                hidden_states=[],
                transform_states=[],
                set_visibility_fn=_previs_set_vis,
                binding=binding,
                preloaded_actors=preloaded_actors
            )
            bpy.context.view_layer.update()

        # --- Timeline setup: frame 1 = start, FRAMES_PER_SHOT = end ---
        bpy.context.scene.frame_start = 1
        bpy.context.scene.frame_end = FRAMES_PER_SHOT
        bpy.context.scene.frame_set(1)

        # Re-align smart cameras for start frame
        _align_smart_cameras_for_frame(slot_to_character, 1, mode="CONSTANT", standing_set_meta=standing_set_meta)

        # Set active camera
        cam_name = shot.get("camera", "CAM_master")
        cam_obj = bpy.data.objects.get(cam_name)
        if not cam_obj:
            cam_obj = next((o for o in bpy.data.objects if o.type == 'CAMERA'), None)

        if cam_obj:
            bpy.context.scene.camera = cam_obj

        # Keyframe all characters, dynamic props, and cameras at frame 1 (start positions)
        # Only keyframe local/override objects — linked library objects silently lose keyframes on save
        for o in bpy.data.objects:
            if o.library is not None:
                continue
            if o.get("is_neutral_actor") or o.get("character_id") or o.get("is_movable_prop") or _is_camera_or_cam_empty(o):
                _keyframe_obj(o, 1)

        # --- End frame: resolve next shot's beat for end positions ---
        next_beat_id = None
        if idx + 1 < len(shots):
            next_beat_id = shots[idx + 1].get("beat")

        end_beat_differs = next_beat_id and next_beat_id != start_beat_id

        if end_beat_differs and binding.get("beats"):
            # Resolve end beat positions
            shot_end = shot.copy()
            shot_end["beat"] = next_beat_id
            resolved_end = resolve_beat(shot_end, binding["beats"], set_root_obj, binding=binding) or []

            # Inject sticky positions for characters absent from end beat
            resolved_end_ids = {ra.actor_id for ra in resolved_end}
            for char_id, prev_state in last_known_state.items():
                if char_id not in resolved_end_ids:
                    if abs(prev_state.position.x) >= 0.01 or abs(prev_state.position.y) >= 0.01 or abs(prev_state.position.z) >= 0.01:
                        resolved_end.append(prev_state)

            resolved_end.sort(key=lambda ra: ra.actor_id)

            if resolved_end:
                bpy.context.scene.frame_set(FRAMES_PER_SHOT)
                apply_beat(
                    resolved_end,
                    {},
                    {s: c for s, c in slot_to_character.items()},
                    slot_to_character,
                    set_root_obj,
                    hidden_states=[],
                    transform_states=[],
                    set_visibility_fn=_previs_set_vis,
                    binding=binding,
                    preloaded_actors=preloaded_actors
                )
                bpy.context.view_layer.update()
                _align_smart_cameras_for_frame(slot_to_character, FRAMES_PER_SHOT, mode="CONSTANT", standing_set_meta=standing_set_meta)
                print(f"  🎞️  End frame: beat transition {start_beat_id} → {next_beat_id}")

        # Keyframe all characters, dynamic props, and cameras at end frame (same or different positions)
        bpy.context.scene.frame_set(FRAMES_PER_SHOT)
        for o in bpy.data.objects:
            if o.library is not None:
                continue
            if o.get("is_neutral_actor") or o.get("character_id") or o.get("is_movable_prop") or _is_camera_or_cam_empty(o):
                _keyframe_obj(o, FRAMES_PER_SHOT)

        # Reset to frame 1 for save
        bpy.context.scene.frame_set(1)

        # Save derived shot file
        bpy.ops.wm.save_as_mainfile(filepath=shot_blend_path)
        derived_files.append(shot_blend_path)
        print(f"  ✅ Saved shot file: {shot_blend_path}")

    return derived_files


def render_shot_files(
    binding_path: str,
    out_dir: str,
    render_engine: str = "EEVEE",
    video_type: str = "movie",
    force_render: bool = False,
    target_shot: str = None,
):
    """Renders beauty, depth, and ID passes for each shot file in shot_files/."""
    with open(binding_path, "r") as f:
        binding = json.load(f)

    scene_id = binding.get("scene_id", "scene_01")
    shots_dir = os.path.join(out_dir, "shot_files")
    template_hash = hashlib.sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()[:16]

    slot_to_character = {
        slot_id: slot_data.get("character_id", slot_id)
        for slot_id, slot_data in binding.get("slots", {}).items()
        if slot_id.startswith("ACTOR_")
    }
    slot_to_obj_name = {
        slot_id: slot_data.get("character_id", slot_id)
        for slot_id, slot_data in binding.get("slots", {}).items()
    }

    for shot in binding.get("shots", []):
        shot_id = shot.get("shot_id")
        if target_shot and shot_id != target_shot:
            continue

        fn_name = shot_id if shot_id.startswith("shot_") else f"shot_{shot_id}"
        shot_blend_path = os.path.join(shots_dir, f"{fn_name}.blend")
        if not os.path.exists(shot_blend_path):
            print(f"  ⚠️ Shot file not found: {shot_blend_path}. Skipping.")
            continue

        shot_output_dir = os.path.join(out_dir, "shots", shot_id)
        os.makedirs(shot_output_dir, exist_ok=True)

        shot_hash = _compute_shot_hash(shot, binding.get("standing_set_id", ""), template_hash, render_engine, video_type)
        if not force_render and _check_render_cache(shot_output_dir, shot_hash):
            print(f"  ⏭️  Skipping {shot_id} (unchanged — hash {shot_hash})")
            continue

        bpy.ops.wm.open_mainfile(filepath=shot_blend_path)
        _ensure_scene_materials()
        depth_mat = get_or_create_depth_material()

        # 1.85:1 theatrical aspect ratio (Spielberg standard)
        bpy.context.scene.render.resolution_x = 1920
        bpy.context.scene.render.resolution_y = 1038

        cam_name = shot.get("camera", "CAM_master")
        # Prefer the LOCAL (non-library) camera object so manual edits to
        # camera position in the shot .blend file are respected.
        # bpy.data.objects.get() may return the linked original instead.
        cam_candidates = [o for o in bpy.data.objects if o.name == cam_name]
        cam_obj = next((o for o in cam_candidates if not o.library), None) \
                  or next(iter(cam_candidates), None) \
                  or next((o for o in bpy.data.objects if o.type == 'CAMERA'), None) \
                  or bpy.context.scene.camera

        if not cam_obj:
            print(f"  ❌ No active camera for shot {shot_id}. Skipping.")
            continue

        bpy.context.scene.camera = cam_obj

        # Render both start (frame 1) and end (last frame) frames
        # Structure: beauty+depth for ALL frames first, then ID passes.
        # This prevents the ID pass's destructive material swap from contaminating beauty renders.
        last_frame = bpy.context.scene.frame_end or FRAMES_PER_SHOT
        frames_to_render = [("start", 1), ("end", last_frame)]

        # --- Pass 1: Beauty + Depth for both frames ---
        for frame_type, frame_num in frames_to_render:
            is_end = frame_type == "end"
            beauty_fn = "beauty_end.png" if is_end else "beauty.png"
            depth_fn = "depth_end.png" if is_end else "depth.png"

            bpy.context.scene.frame_set(frame_num)

            # Render Beauty Pass
            beauty_path = os.path.join(shot_output_dir, beauty_fn)
            bpy.context.scene.render.filepath = beauty_path
            bpy.context.scene.view_layers[0].material_override = None

            print(f"  📸 [beauty] Rendering {shot_id} ({frame_type} frame {frame_num}) -> {beauty_path}")
            try:
                bpy.ops.render.render(write_still=True)
            except Exception as e:
                print(f"  ❌ Error rendering beauty pass for {shot_id} ({frame_type}): {e}")

            # Render Depth Pass
            depth_path = os.path.join(shot_output_dir, depth_fn)
            bpy.context.scene.render.filepath = depth_path
            bpy.context.scene.view_layers[0].material_override = depth_mat

            print(f"  📸 [depth] Rendering {shot_id} ({frame_type} frame {frame_num}) -> {depth_path}")
            try:
                bpy.ops.render.render(write_still=True)
            except Exception as e:
                print(f"  ❌ Error rendering depth pass for {shot_id} ({frame_type}): {e}")

            bpy.context.scene.view_layers[0].material_override = None

        # --- Pass 2: ID passes (destructive material swap — done AFTER all beauty renders) ---
        for frame_type, frame_num in frames_to_render:
            is_end = frame_type == "end"
            id_fn = "id_pass_end.png" if is_end else "id_pass.png"

            bpy.context.scene.frame_set(frame_num)

            id_path = os.path.join(shot_output_dir, id_fn)
            try:
                _render_id_pass(shot_output_dir, id_fn, binding, slot_to_obj_name)
            except Exception as e:
                print(f"  ⚠️ Error rendering ID pass for {shot_id} ({frame_type}): {e}")

            # Automated Mannequin Validation (start frame only)
            if not is_end and os.path.exists(id_path):
                try:
                    from PIL import Image
                    img = Image.open(id_path).convert("RGB")
                    colors = img.getcolors(maxcolors=100000) or []
                    detected = set()
                    for count, (r, g, b) in colors:
                        if count > 50:
                            if r > 150 and g < 100 and b < 100:
                                detected.add("RED")
                            elif g > 150 and r < 100 and b < 100:
                                detected.add("GREEN")
                            elif b > 150 and r < 100 and g < 100:
                                detected.add("BLUE")

                    req_colors = ["RED", "GREEN", "BLUE"]
                    missing = [c for c in req_colors if c not in detected]
                    if missing:
                        print(f"  ⚠️ [AUTOMATED VALIDATION WARNING] {shot_id}: Missing expected mannequin colors {missing} in render. Detected: {list(detected)}")
                    else:
                        print(f"  ✅ [AUTOMATED VALIDATION SUCCESS] {shot_id}: All mannequins {list(detected)} verified in render!")
                except Exception as ve:
                    print(f"  ⚠️ Could not run mannequin validation on {id_path}: {ve}")

        # --- Pass 3: Metadata for both frames ---
        for frame_type, frame_num in frames_to_render:
            is_end = frame_type == "end"
            beauty_fn = "beauty_end.png" if is_end else "beauty.png"
            depth_fn = "depth_end.png" if is_end else "depth.png"
            id_fn = "id_pass_end.png" if is_end else "id_pass.png"
            meta_fn = "metadata_end.json" if is_end else "metadata.json"

            bpy.context.scene.frame_set(frame_num)

            cam_entry = {"name": cam_obj.name, "type": "shot_file"}
            chars_in_frame = _build_characters_in_frame(
                binding, cam_obj, cam_entry,
                hidden_slot_ids=set(),
                slot_to_character=slot_to_character,
                slot_to_obj_name=slot_to_obj_name
            )

            metadata = {
                "scene_id": scene_id,
                "shot_id": shot_id,
                "camera": cam_obj.name,
                "camera_type": shot.get("shot_type", "WS"),
                "archetype_id": binding.get("archetype_id", ""),
                "slots": binding.get("slots", {}),
                "characters_in_frame": chars_in_frame,
                "beauty_render_path": beauty_fn,
                "depth_render_path": depth_fn,
                "id_pass_path": id_fn,
                "frame_number": frame_num,
                "frame_type": frame_type,
            }

            meta_path = os.path.join(shot_output_dir, meta_fn)
            with open(meta_path, "w") as f:
                json.dump(metadata, f, indent=2)

        # Save final bound shot blend
        bound_blend_path = os.path.join(shots_dir, f"{fn_name}_bound.blend")
        bpy.ops.wm.save_as_mainfile(filepath=bound_blend_path)
        print(f"  ✅ Saved bound shot blend: {bound_blend_path}")


def main():
    import argparse
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Scene-per-shot Blender builder")
    parser.add_argument("--binding", required=True)
    parser.add_argument("--templates-dir", default="templates")
    parser.add_argument("--props-library", default="blender/props_library.blend")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--standing-set", default=None)
    parser.add_argument("--standing-set-catalog", default=None)
    parser.add_argument("--render-engine", default="EEVEE", choices=["EEVEE", "CYCLES"])
    parser.add_argument("--video-type", default="movie", choices=["movie", "micro-drama"])
    parser.add_argument("--shot", default=None)
    parser.add_argument("--force-render", action="store_true")
    parser.add_argument("--base-only", action="store_true")
    parser.add_argument("--skip-render", action="store_true")
    parser.add_argument("--render-only", action="store_true",
                        help="Skip base building and shot derivation; render existing shot files as-is (preserves manual edits)")

    args = parser.parse_args(argv)

    if not args.render_only:
        base_blend, binding, set_meta = build_base_scene(
            args.binding,
            args.templates_dir,
            args.props_library,
            args.out_dir,
            standing_set_id=args.standing_set,
            standing_set_catalog_path=args.standing_set_catalog,
        )

        if args.base_only:
            print("  ⏹ Base scene complete (--base-only specified). Exiting.")
            return

        derived_files = derive_shot_files(
            base_blend,
            binding,
            args.out_dir,
            standing_set_meta=set_meta,
            target_shot=args.shot,
        )
    else:
        print("  ⏩ --render-only: skipping base build and shot derivation (using existing shot files)")

    if not args.skip_render:
        render_shot_files(
            args.binding,
            args.out_dir,
            render_engine=args.render_engine,
            video_type=args.video_type,
            force_render=args.force_render,
            target_shot=args.shot,
        )


if __name__ == "__main__":
    main()
