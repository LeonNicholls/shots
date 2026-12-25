"""
previs_scene_builder.py
=======================

Builds an interactive Blender previs scene (.blend) for manual blocking & staging.

1. Composites standing set and archetype structure
2. Spawns neutral mannequin actors for character slots
3. Sets up timeline markers and 10-frame shot ranges
4. Keyframes initial actor/camera positions from script beats
5. Stamps custom properties on character roots for Blender UI/exporter
6. Saves previs_scene.blend and previs_manifest.json
"""

import bpy
import json
import os
import sys
import math
import re
from mathutils import Vector

# Ensure blender directory is in Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from render_scene import (
    _build_with_standing_set,
    _load_set_catalog_entry,
)
from beat_resolver import resolve_beat, apply_beat
from beat_schema import Beat
from neutral_actor_spawner import spawn_neutral_actor, load_shots_pose_library

try:
    _shots_pose_lib = load_shots_pose_library()
    _pose_lib_apply_by_id = _shots_pose_lib.apply_pose_by_id if _shots_pose_lib else None
    _pose_lib_capture_baseline = _shots_pose_lib.capture_baseline_pose if _shots_pose_lib else None
    _pose_lib_restore_baseline = _shots_pose_lib.restore_baseline_pose if _shots_pose_lib else None
    _pose_lib_resolve_path = _shots_pose_lib.resolve_pose_preset_path if _shots_pose_lib else None
    _pose_lib_load_preset = _shots_pose_lib.load_pose_preset if _shots_pose_lib else None
    _pose_lib_is_compatible = _shots_pose_lib.is_pose_compatible if _shots_pose_lib else None
except Exception:
    _pose_lib_apply_by_id = None
    _pose_lib_capture_baseline = None
    _pose_lib_restore_baseline = None
    _pose_lib_resolve_path = None
    _pose_lib_load_preset = None
    _pose_lib_is_compatible = None

_RAW_POSTURE_DEFAULT_POSES = {
    "lying": "lying_flat_and_still",
    "kneeling": "kneeling_one_knee_down",
    "kneel": "kneeling_one_knee_down",
    "crouching": "kneeling_one_knee_down",
    "crouch": "kneeling_one_knee_down",
}
_warned_previs_pose_ids = set()


def _resolve_previs_pose_id(char_id, slot_id, shot, beat_actors_map, active_posture):
    """Resolve and validate a pose preset ID for a previs actor in a shot."""
    targets = {str(char_id or "").strip().upper(), str(slot_id or "").strip().upper()}
    pose_id = None

    shot_poses = (shot or {}).get("character_poses") or {}
    if isinstance(shot_poses, dict):
        for pk, pv in shot_poses.items():
            if str(pk).strip().upper() in targets and pv:
                pose_id = str(pv).strip()
                break

    b_actor = None
    if isinstance(beat_actors_map, dict):
        for t in targets:
            if t in beat_actors_map:
                b_actor = beat_actors_map[t]
                break
    if not pose_id and isinstance(b_actor, dict) and b_actor.get("pose_id"):
        pose_id = str(b_actor["pose_id"]).strip()

    if not pose_id:
        raw_p = str((b_actor or {}).get("posture") or active_posture or "").strip().lower()
        if raw_p in _RAW_POSTURE_DEFAULT_POSES:
            pose_id = _RAW_POSTURE_DEFAULT_POSES[raw_p]

    if not pose_id or _pose_lib_resolve_path is None or _pose_lib_load_preset is None:
        return None
    preset_path = _pose_lib_resolve_path(pose_id)
    if preset_path is None:
        if pose_id not in _warned_previs_pose_ids:
            _warned_previs_pose_ids.add(pose_id)
            print(f"  ⚠️ Previs pose preset '{pose_id}' not found; ignoring.")
        return None
    try:
        preset = _pose_lib_load_preset(preset_path)
    except Exception as e:
        if pose_id not in _warned_previs_pose_ids:
            _warned_previs_pose_ids.add(pose_id)
            print(f"  ⚠️ Previs failed loading pose preset '{pose_id}': {e}")
        return None
    norm_posture = "sitting" if str(active_posture or "").lower() in ("sitting", "seated", "seated_at_table", "sit", "seat") else "standing"
    if _pose_lib_is_compatible is not None and not _pose_lib_is_compatible(preset, norm_posture):
        warn_key = (pose_id, norm_posture)
        if warn_key not in _warned_previs_pose_ids:
            _warned_previs_pose_ids.add(warn_key)
            print(f"  ⚠️ Previs pose preset '{pose_id}' incompatible with '{norm_posture}' rig for {char_id}; ignoring.")
        return None
    return pose_id


def _apply_previs_actor_pose(actor_obj, pose_id, frame, posed_armatures):
    """Apply pose_id (or restore baseline) on a previs actor's armature at frame."""
    if not actor_obj or _pose_lib_apply_by_id is None or _pose_lib_restore_baseline is None:
        return None
    arm_obj = (
        actor_obj
        if getattr(actor_obj, "type", None) == "ARMATURE"
        else next(
            (ch for ch in getattr(actor_obj, "children_recursive", []) if ch.type == "ARMATURE" and getattr(ch, "pose", None)),
            None,
        )
    )
    if arm_obj is None:
        return None
    arm_ptr = arm_obj.as_pointer()
    if _pose_lib_capture_baseline is not None and arm_ptr not in posed_armatures:
        try:
            _pose_lib_capture_baseline(arm_obj)
        except Exception:
            pass
    if pose_id:
        preset = _pose_lib_apply_by_id(arm_obj, pose_id, frame=frame, layer="auto")
        posed_armatures.add(arm_ptr)
        actor_obj["active_pose_id"] = pose_id
        return preset
    if arm_ptr in posed_armatures:
        _pose_lib_restore_baseline(arm_obj, layer="full_body", frame=frame)
    actor_obj["active_pose_id"] = ""
    return None


def _previs_set_vis(obj, hide_viewport, hide_render, hidden_states=None):
    if not obj:
        return
    obj.hide_viewport = hide_viewport
    obj.hide_render = hide_render
    for child in getattr(obj, "children_recursive", []):
        try:
            child.hide_viewport = hide_viewport
            child.hide_render = hide_render
        except Exception:
            pass

def build_previs_scene(
    binding_path: str,
    templates_dir: str,
    props_lib_path: str,
    out_dir: str,
    standing_set_id: str = None,
    standing_set_catalog_path: str = None,
    frames_per_shot: int = 10,
    interpolation_mode: str = "BEZIER",
):
    out_dir = os.path.abspath(out_dir)
    binding_path = os.path.abspath(binding_path)
    print(f"🎬 Building Previs Scene from binding: {binding_path}")
    os.makedirs(out_dir, exist_ok=True)

    with open(binding_path, "r") as f:
        binding = json.load(f)

    scene_id = binding.get("scene_id", "scene_01")
    archetype_id = binding.get("archetype_id", "")
    shots = binding.get("shots", [])

    # Load Asset Library if available
    lib = None
    if props_lib_path and os.path.exists(props_lib_path):
        from asset_loader import AssetLibrary
        manifest_path = props_lib_path.replace(".blend", ".manifest.json")
        lib = AssetLibrary(props_lib_path, manifest_path=manifest_path if os.path.exists(manifest_path) else None)

    # 1. Build Scene (Standing Set or Template)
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

    # Clean up pre-existing mannequin objects embedded by the set generator
    # (Human.rig*, Armature*, ACTOR_*.001 duplicates)
    _cleanup_set_mannequins()

    # Hide default archetype hero prop placeholders (book, coffee_mug) if they exist near origin
    for obj in list(bpy.data.objects):
        if obj.name.startswith("HERO_PROP_") or any(k in obj.name.lower() for k in ["coffee_mug", "book__"]):
            obj.hide_render = True
            obj.hide_viewport = True
            for child in getattr(obj, "children_recursive", []):
                child.hide_render = True
                child.hide_viewport = True

    # Set root object reference
    set_root_obj = None
    if standing_set_id:
        set_root_obj = bpy.data.objects.get(f"SET_{standing_set_id}")

    # Synthesize zone empties for screenplay zones not present in the set
    # (e.g., sofa_zone, door_zone → matched to furniture positions)
    if set_root_obj:
        _synthesize_zone_empties(set_root_obj, binding.get("beats", []))

    # Build slot mappings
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

    # Collect required postures per character from screenplay beats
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

    # Ensure neutral mannequins exist for all required postures and are stamped with custom properties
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

                try:
                    from render_scene import _get_or_create_id_material_by_name
                    mat = _get_or_create_id_material_by_name(c_color)
                    for child in [actor_obj] + list(getattr(actor_obj, "children_recursive", [])):
                        if child.type == 'MESH':
                            if child.data.materials:
                                child.data.materials[0] = mat
                            else:
                                child.data.materials.append(mat)
                except Exception as e:
                    print(f"  ⚠️ Could not apply mannequin color material in previs: {e}")
                
                # Register in preloaded_actors lookup
                preloaded_actors[inst_name] = actor_obj
                preloaded_actors[f"{slot_id}_{post}"] = actor_obj
                if post == "standing" or char_id not in preloaded_actors:
                    preloaded_actors[char_id] = actor_obj
                    preloaded_actors[slot_id] = actor_obj

    # 2. Configure Timeline
    total_shots = max(1, len(shots))
    total_frames = total_shots * frames_per_shot

    bpy.context.scene.frame_start = 1
    bpy.context.scene.frame_end = total_frames
    bpy.context.scene.timeline_markers.clear()

    previs_manifest_shots = []

    # Helper: set interpolation mode on keyframes at a given frame
    def _set_keyframe_interpolation(obj, frame, mode=interpolation_mode):
        if not obj or not obj.animation_data or not obj.animation_data.action:
            return
        act = obj.animation_data.action
        for layer in act.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    for fc in cb.fcurves:
                        for kp in fc.keyframe_points:
                            if abs(kp.co.x - frame) < 0.5:
                                if "hide_" in fc.data_path:
                                    kp.interpolation = 'CONSTANT'
                                else:
                                    kp.interpolation = mode

    # Helper function to insert keyframe on transform and visibility
    def _keyframe_obj(obj, frame, mode=interpolation_mode):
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
        # Blender's hide_viewport doesn't cascade to children, so keyframe them too
        for child in getattr(obj, "children_recursive", []):
            try:
                child.keyframe_insert(data_path="hide_viewport", frame=frame)
                child.keyframe_insert(data_path="hide_render", frame=frame)
            except Exception:
                pass
        _set_keyframe_interpolation(obj, frame, mode=mode)

    # Helper function to keyframe all preloaded actor objects
    def _keyframe_all_actors(frame, mode=interpolation_mode):
        for o in set(preloaded_actors.values()):
            _keyframe_obj(o, frame, mode=mode)

    # 2b. Pre-position actors at their first resolved beat positions so they
    #     don't start clustered at the origin on frame 1 (establishing shot).
    first_positions = {}  # actor_id -> ResolvedBeatActor (first non-origin)
    if set_root_obj and binding.get("beats"):
        for shot in shots:
            beat_id = shot.get("beat")
            if not beat_id:
                continue
            resolved = resolve_beat(shot, binding["beats"], set_root_obj, binding=binding)
            if not resolved:
                continue
            for ra in resolved:
                if ra.actor_id in first_positions:
                    continue
                # Skip if position is the (0,0,0) origin fallback
                if abs(ra.position.x) < 0.01 and abs(ra.position.y) < 0.01 and abs(ra.position.z) < 0.01:
                    continue
                first_positions[ra.actor_id] = ra

        # For actors still unresolved (stuck at origin), assign them to
        # their slot's zone empty (ACTOR_A/B/C) from the standing set.
        for slot_id, char_id in slot_to_character.items():
            if char_id in first_positions:
                continue
            # Search for zone empty (e.g. ACTOR_A, ACTOR_A_zone, etc.)
            zone_candidates = [slot_id, f"{slot_id}_zone"]
            zone_obj = None
            for child in set_root_obj.children_recursive:
                sn = child.get("snap_name")
                if sn in zone_candidates or child.name in zone_candidates:
                    zone_obj = child
                    break
            if zone_obj:
                from mathutils import Vector
                pos = zone_obj.matrix_world.translation.copy()
                if pos.z > 0.15:
                    pos.z = 0.0
                from beat_schema import ResolvedBeatActor
                first_positions[char_id] = ResolvedBeatActor(
                    actor_id=char_id, posture="standing",
                    position=pos, yaw_deg=zone_obj.get("facing_deg", 0.0),
                    face="", beat_id="preposition", zone=slot_id
                )
                print(f"  📍 [pre-position] Assigned {char_id} to slot zone '{zone_obj.name}' at ({pos.x:.2f}, {pos.y:.2f}, {pos.z:.2f})")

        # Collision sweep: offset actors sharing the same XY position
        if first_positions:
            pos_to_actors = {}
            for ra in first_positions.values():
                key = (round(ra.position.x, 1), round(ra.position.y, 1))
                pos_to_actors.setdefault(key, []).append(ra)
            for key, group in pos_to_actors.items():
                if len(group) > 1:
                    print(f"  📍 [pre-position] Collision at ({key[0]}, {key[1]}): offsetting {[ra.actor_id for ra in group]}")
                    yaw_rad = math.radians(group[0].yaw_deg)
                    rx, ry = math.cos(yaw_rad), -math.sin(yaw_rad)
                    n = len(group)
                    spacing = 0.8
                    for i, ra in enumerate(group):
                        offset = (i - (n - 1) / 2) * spacing
                        ra.position.x += rx * offset
                        ra.position.y += ry * offset

        if first_positions:
            bpy.context.scene.frame_set(1)
            posture_variants = template.get("posture_variants", {})
            apply_beat(
                list(first_positions.values()),
                posture_variants,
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

    # 3. Process Each Shot & Keyframe Timeline
    # Track last-known state per character for "sticky positions" — characters
    # not listed in a beat keep their previous position instead of being hidden.
    # Seed with first_positions so implicit/empty beats (e.g. beat_1) inherit initial positions.
    last_known_state = dict(first_positions)  # character_id -> ResolvedBeatActor

    # Build per-beat actor metadata lookup (for beat-level pose_id & posture hints)
    beat_actors_by_beat = {}
    for b_entry in binding.get("beats", []):
        bid = b_entry.get("beat_id")
        if not bid:
            continue
        amap = {}
        for act in b_entry.get("actors", []):
            aid = str(act.get("id") or act.get("character_id") or "").strip().upper()
            if aid:
                amap[aid] = act
        beat_actors_by_beat[bid] = amap
    posed_armatures = set()

    for idx, shot in enumerate(shots):
        shot_id = shot.get("shot_id", f"shot_{idx+1:02d}")
        start_frame = (idx * frames_per_shot) + 1
        end_frame = (idx + 1) * frames_per_shot

        # Add timeline marker
        marker = bpy.context.scene.timeline_markers.new(shot_id, frame=start_frame)

        # Select camera for shot
        cam_name = shot.get("camera", "CAM_master")
        cam_obj = bpy.data.objects.get(cam_name)
        if not cam_obj:
            # Fall back to active camera or any camera
            cam_obj = bpy.context.scene.camera or next((o for o in bpy.data.objects if o.type == 'CAMERA'), None)

        # Resolve start beat positions
        start_beat_id = shot.get("beat")
        resolved_start = []
        if start_beat_id and binding.get("beats"):
            resolved_start = resolve_beat(shot, binding["beats"], set_root_obj, binding=binding) or []

        # Inject sticky positions for characters absent from this beat
        resolved_ids = {ra.actor_id for ra in resolved_start} if resolved_start else set()
        for char_id, prev_state in last_known_state.items():
            if char_id not in resolved_ids:
                # Skip origin fallback states
                if abs(prev_state.position.x) < 0.01 and abs(prev_state.position.y) < 0.01 and abs(prev_state.position.z) < 0.01:
                    continue
                resolved_start.append(prev_state)

        # Sort deterministically by actor_id so character side ordering never flips across shots/beats
        resolved_start.sort(key=lambda ra: ra.actor_id)

        # If shot specifies a secondary_subject (dialogue recipient), ensure speaker faces recipient
        sec_subj = shot.get("secondary_subject")
        dialogue_speaker = (shot.get("dialogue") or {}).get("speaker_id") or shot.get("subject")
        if sec_subj and dialogue_speaker:
            for ra in resolved_start:
                if ra.actor_id == dialogue_speaker:
                    ra.face = sec_subj

        # Pairwise collision check to ensure all actors (new & sticky) maintain 1.0m clearance
        for i in range(len(resolved_start)):
            for j in range(i + 1, len(resolved_start)):
                a = resolved_start[i]
                b = resolved_start[j]
                dx = b.position.x - a.position.x
                dy = b.position.y - a.position.y
                dist = math.hypot(dx, dy)
                if dist < 1.0:
                    needed = 1.0 - dist
                    # Avoid pushing actors leftward into luggage/casing bounds (X <= 1.9m)
                    if a.position.x <= 1.9:
                        b.position.x += needed
                    elif b.position.x <= 1.9:
                        a.position.x += needed
                    elif dist < 0.01:
                        a.position.x -= 0.5
                        b.position.x += 0.5
                    else:
                        nx = dx / dist
                        ny = dy / dist
                        a.position.x -= nx * (needed / 2)
                        a.position.y -= ny * (needed / 2)
                        b.position.x += nx * (needed / 2)
                        b.position.y += ny * (needed / 2)

        # Update last-known state for all resolved actors
        for ra in resolved_start:
            # Only store non-origin positions
            if abs(ra.position.x) >= 0.01 or abs(ra.position.y) >= 0.01 or abs(ra.position.z) >= 0.01:
                last_known_state[ra.actor_id] = ra

        if resolved_start:
            bpy.context.scene.frame_set(start_frame)
            posture_variants = template.get("posture_variants", {})
            apply_beat(
                resolved_start,
                posture_variants,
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

        # Resolve and apply optional per-shot / per-beat pose presets at start_frame
        start_beat_actors = beat_actors_by_beat.get(start_beat_id, {}) if start_beat_id else {}
        resolved_start_poses = {}
        for slot_id, char_id in slot_to_character.items():
            ra = next((r for r in (resolved_start or []) if r.actor_id in (char_id, slot_id)), None)
            active_posture = getattr(ra, "posture", "standing") if ra else "standing"
            actor_obj = (
                preloaded_actors.get(f"{slot_id}_{active_posture}")
                or preloaded_actors.get(f"{char_id}_{active_posture}")
                or preloaded_actors.get(char_id)
                or preloaded_actors.get(slot_id)
            )
            if actor_obj and not getattr(actor_obj, "hide_render", False):
                pid = _resolve_previs_pose_id(char_id, slot_id, shot, start_beat_actors, active_posture)
                _apply_previs_actor_pose(actor_obj, pid, start_frame, posed_armatures)
                if pid:
                    resolved_start_poses[char_id] = pid
            elif actor_obj:
                _apply_previs_actor_pose(actor_obj, None, start_frame, posed_armatures)

        # Re-align smart cameras to actual actor positions for this beat
        _align_smart_cameras_for_frame(slot_to_character, start_frame, mode=interpolation_mode, standing_set_meta=standing_set_meta)

        # Keyframe all character root objects at start frame
        _keyframe_all_actors(start_frame, mode=interpolation_mode)

        # Keyframe cameras at start frame
        for o in bpy.data.objects:
            if _is_camera_or_cam_empty(o):
                _keyframe_obj(o, start_frame, mode=interpolation_mode)

        # Keyframe hold frame (holds position for 40% of shot duration, then transitions into next beat)
        hold_duration = max(1, int(frames_per_shot * 0.4))
        hold_frame = start_frame + hold_duration
        if hold_frame < end_frame:
            bpy.context.scene.frame_set(hold_frame)
            for slot_id, char_id in slot_to_character.items():
                ra = next((r for r in (resolved_start or []) if r.actor_id in (char_id, slot_id)), None)
                active_posture = getattr(ra, "posture", "standing") if ra else "standing"
                actor_obj = (
                    preloaded_actors.get(f"{slot_id}_{active_posture}")
                    or preloaded_actors.get(f"{char_id}_{active_posture}")
                    or preloaded_actors.get(char_id)
                    or preloaded_actors.get(slot_id)
                )
                if actor_obj:
                    _apply_previs_actor_pose(actor_obj, resolved_start_poses.get(char_id), hold_frame, posed_armatures)
            _keyframe_all_actors(hold_frame, mode=interpolation_mode)
            _align_smart_cameras_for_frame(slot_to_character, hold_frame, mode=interpolation_mode, standing_set_meta=standing_set_meta)
            for o in bpy.data.objects:
                if _is_camera_or_cam_empty(o):
                    _keyframe_obj(o, hold_frame, mode=interpolation_mode)

        # Handle End Beat / Movement within shot
        end_beat_id = shot.get("end_beat")
        if end_beat_id and binding.get("beats"):
            shot_end = shot.copy()
            shot_end["beat"] = end_beat_id
            resolved_end = resolve_beat(shot_end, binding["beats"], set_root_obj, binding=binding)
            if resolved_end:
                bpy.context.scene.frame_set(end_frame)
                posture_variants = template.get("posture_variants", {})
                apply_beat(
                    resolved_end,
                    posture_variants,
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
                end_beat_actors = beat_actors_by_beat.get(end_beat_id, {})
                for slot_id, char_id in slot_to_character.items():
                    ra = next((r for r in resolved_end if r.actor_id in (char_id, slot_id)), None)
                    active_posture = getattr(ra, "posture", "standing") if ra else "standing"
                    actor_obj = (
                        preloaded_actors.get(f"{slot_id}_{active_posture}")
                        or preloaded_actors.get(f"{char_id}_{active_posture}")
                        or preloaded_actors.get(char_id)
                        or preloaded_actors.get(slot_id)
                    )
                    if actor_obj:
                        pid_end = _resolve_previs_pose_id(char_id, slot_id, shot, end_beat_actors, active_posture)
                        _apply_previs_actor_pose(actor_obj, pid_end, end_frame, posed_armatures)
                _keyframe_all_actors(end_frame, mode=interpolation_mode)
                _align_smart_cameras_for_frame(slot_to_character, end_frame, mode=interpolation_mode, standing_set_meta=standing_set_meta)
        elif idx == len(shots) - 1:
            # Keyframe final end_frame of the sequence
            bpy.context.scene.frame_set(end_frame)
            for slot_id, char_id in slot_to_character.items():
                ra = next((r for r in (resolved_start or []) if r.actor_id in (char_id, slot_id)), None)
                active_posture = getattr(ra, "posture", "standing") if ra else "standing"
                actor_obj = (
                    preloaded_actors.get(f"{slot_id}_{active_posture}")
                    or preloaded_actors.get(f"{char_id}_{active_posture}")
                    or preloaded_actors.get(char_id)
                    or preloaded_actors.get(slot_id)
                )
                if actor_obj:
                    _apply_previs_actor_pose(actor_obj, resolved_start_poses.get(char_id), end_frame, posed_armatures)
            _keyframe_all_actors(end_frame, mode=interpolation_mode)
            _align_smart_cameras_for_frame(slot_to_character, end_frame, mode=interpolation_mode, standing_set_meta=standing_set_meta)

        for o in bpy.data.objects:
            if _is_camera_or_cam_empty(o):
                _keyframe_obj(o, end_frame, mode=interpolation_mode)

        # Collect actor blocking state for manifest
        actor_blocking = []
        for slot_id, char_id in slot_to_character.items():
            char_obj = bpy.data.objects.get(char_id) or bpy.data.objects.get(slot_id)
            if char_obj:
                loc = [round(float(char_obj.location.x), 3), round(float(char_obj.location.y), 3), round(float(char_obj.location.z), 3)]
                yaw_deg = round(math.degrees(float(char_obj.rotation_euler.z)), 1)
                z_name = "origin"
                posture = "standing"
                face_target = None
                if resolved_start:
                    ra = next((r for r in resolved_start if r.actor_id in (char_id, slot_id)), None)
                    if ra:
                        z_name = getattr(ra, "zone", "") or "origin"
                        posture = getattr(ra, "posture", "standing")
                        face_target = getattr(ra, "face", None)
                
                actor_blocking.append({
                    "slot": slot_id,
                    "character_id": char_id,
                    "zone": z_name,
                    "posture": posture,
                    **({"pose_id": resolved_start_poses[char_id]} if resolved_start_poses.get(char_id) else {}),
                    "facing": face_target,
                    "location_xyz": loc,
                    "yaw_deg": yaw_deg
                })

        # Record shot in manifest
        previs_manifest_shots.append({
            "shot_id": shot_id,
            "start_frame": start_frame,
            "end_frame": end_frame,
            "camera": cam_obj.name if cam_obj else "CAM_master",
            "anchor_subject": shot.get("subject", ""),
            "actors": list(slot_to_character.keys()),
            "actor_blocking": actor_blocking,
            "beat": start_beat_id,
            "end_beat": end_beat_id,
        })

    # Reset frame to 1
    bpy.context.scene.frame_set(1)

    # Group all cameras into 05_Camera collection
    cam_coll = bpy.data.collections.get("05_Camera") or bpy.data.collections.get("Cameras")
    if not cam_coll:
        cam_coll = bpy.data.collections.new("05_Camera")
        if "05_Camera" not in bpy.context.scene.collection.children:
            try:
                bpy.context.scene.collection.children.link(cam_coll)
            except Exception:
                pass

    for o in bpy.data.objects:
        if _is_camera_or_cam_empty(o):
            if not any(c in o.users_collection for c in [cam_coll]):
                cam_coll.objects.link(o)

    # 4. Save .blend File
    blend_out_path = os.path.join(out_dir, "previs_scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_out_path)
    print(f"💾 Saved previs blend file to: {blend_out_path}")

    # 5. Write Manifest JSON
    manifest_data = {
        "scene_id": scene_id,
        "blend_file": "previs_scene.blend",
        "frames_per_shot": frames_per_shot,
        "total_frames": total_frames,
        "shots": previs_manifest_shots,
        "actors": {
            slot_id: {
                "character_id": char_id,
                "mannequin_color": slot_to_color.get(slot_id, "red"),
                "blend_object": char_id
            }
            for slot_id, char_id in slot_to_character.items()
        }
    }

    manifest_out_path = os.path.join(out_dir, "previs_manifest.json")
    with open(manifest_out_path, "w") as f:
        json.dump(manifest_data, f, indent=2)
    print(f"📄 Saved previs manifest to: {manifest_out_path}")

    return blend_out_path, manifest_out_path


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


def _align_smart_cameras_for_frame(slot_to_character, frame_num, mode="BEZIER", standing_set_meta=None):
    """Aligns smart cameras (CAM_master, CAM_2shot, CAM_cu, CAM_mcu, CAM_ots, CAM_insert_hero_*) to the
    actual 3D positions, eyelines, and posture heights of active scene characters at a given frame_num.
    Enforces set boundary clamping to keep cameras inside room walls."""
    from mathutils import Vector, Euler

    # Unparent cameras and camera empties if needed so world space coordinates take effect
    for obj in bpy.data.objects:
        if _is_camera_or_cam_empty(obj):
            if obj.parent and obj.parent.name.startswith("TEMP_ALIGN_"):
                obj.parent = None

    # Determine set room bounds (default [-3.7, 3.7], [-4.2, 4.2] with 0.5m margin)
    x_min, x_max = -3.7, 3.7
    y_min, y_max = -4.2, 4.2
    if standing_set_meta:
        dims = standing_set_meta.get("dimensions_m")
        if dims and len(dims) >= 2:
            w, d = dims[0], dims[1]
            x_min, x_max = -w / 2.0 + 0.5, w / 2.0 - 0.5
            y_min, y_max = -d / 2.0 + 0.5, d / 2.0 - 0.5

    def _clamp_loc(loc, z_min=0.8, z_max=2.5):
        cx = max(x_min, min(x_max, loc.x))
        cy = max(y_min, min(y_max, loc.y))
        cz = max(z_min, min(z_max, loc.z))
        return Vector((cx, cy, cz))

    # Collect active character root objects (checking posture variants for non-hidden instance)
    char_objs = {}
    for slot_id, char_id in slot_to_character.items():
        candidates = [
            bpy.data.objects.get(char_id),
            bpy.data.objects.get(f"{char_id}_seated"),
            bpy.data.objects.get(f"{char_id}_crouching"),
            bpy.data.objects.get(f"{char_id}_standing"),
            bpy.data.objects.get(slot_id),
        ]
        for cand in candidates:
            if cand and not cand.hide_viewport:
                char_objs[slot_id] = cand
                break

    obj_a = char_objs.get("ACTOR_A")
    obj_b = char_objs.get("ACTOR_B")
    obj_c = char_objs.get("ACTOR_C")

    pos_a = obj_a.matrix_world.translation.copy() if obj_a else Vector((0, -1.4, 0))
    pos_b = obj_b.matrix_world.translation.copy() if obj_b else Vector((2.2, -2.5, 0))

    def _get_actor_head_eye_loc(char_obj, fallback_eye):
        if not char_obj:
            return fallback_eye
        armature = None
        if char_obj.type == 'ARMATURE':
            armature = char_obj
        else:
            for child in getattr(char_obj, "children_recursive", []):
                if child.type == 'ARMATURE':
                    armature = child
                    break
            if not armature and char_obj.parent and char_obj.parent.type == 'ARMATURE':
                armature = char_obj.parent

        if armature and hasattr(armature, "pose") and armature.pose:
            eye_l = armature.pose.bones.get("eye.L") or armature.pose.bones.get("left_eye") or armature.pose.bones.get("mixamorig:LeftEye")
            eye_r = armature.pose.bones.get("eye.R") or armature.pose.bones.get("right_eye") or armature.pose.bones.get("mixamorig:RightEye")
            if eye_l and eye_r:
                loc_l = armature.matrix_world @ eye_l.head
                loc_r = armature.matrix_world @ eye_r.head
                return (loc_l + loc_r) / 2.0

            head_b = armature.pose.bones.get("head") or armature.pose.bones.get("mixamorig:Head") or armature.pose.bones.get("Head")
            if head_b:
                head_world = armature.matrix_world @ head_b.head
                return head_world + Vector((0, 0, 0.05))

        pos = char_obj.matrix_world.translation.copy()
        is_seated = pos.z > 0.25
        return pos + Vector((0, 0, 0.87 if is_seated else 1.58))

    eye_a = _get_actor_head_eye_loc(obj_a, pos_a + Vector((0, 0, 0.87 if pos_a.z > 0.25 else 1.58)))
    eye_b = _get_actor_head_eye_loc(obj_b, pos_b + Vector((0, 0, 0.87 if pos_b.z > 0.25 else 1.58)))

    # Target points for cameras: CU/MCU aim at eye level (eye_z - 0.02m), Master/2shot at chin/chest (eye_z - 0.08m)
    target_a_eye = eye_a - Vector((0, 0, 0.02))
    target_b_eye = eye_b - Vector((0, 0, 0.02))
    target_a = eye_a - Vector((0, 0, 0.08))
    target_b = eye_b - Vector((0, 0, 0.08))

    # Vector A to B
    ab_vec = (pos_b - pos_a)
    ab_vec.z = 0.0
    ab_dir = ab_vec.normalized() if ab_vec.length > 0.01 else Vector((1, 0, 0))
    perp = Vector((-ab_dir.y, ab_dir.x, 0.0))

    def _set_cam_target(cam, target_pos):
        ft = bpy.data.objects.get(f"{cam.name}_FT")
        if ft:
            ft.location = Vector(target_pos)
            fp = bpy.data.objects.get(f"{cam.name}_FP")
            if fp and not fp.constraints:
                fp.location = Vector(target_pos)
            elif fp:
                fp.location = Vector((0, 0, 0))
        else:
            cam.rotation_euler = (Vector(target_pos) - cam.location).to_track_quat("-Z", "Y").to_euler()

    def _keyframe_cam(cam, frame):
        if not cam:
            return
        cam.keyframe_insert(data_path="location", frame=frame)
        if cam.rotation_mode == "QUATERNION":
            cam.keyframe_insert(data_path="rotation_quaternion", frame=frame)
        else:
            cam.keyframe_insert(data_path="rotation_euler", frame=frame)
        ft = bpy.data.objects.get(f"{cam.name}_FT")
        if ft:
            ft.keyframe_insert(data_path="location", frame=frame)
        fp = bpy.data.objects.get(f"{cam.name}_FP")
        if fp:
            fp.keyframe_insert(data_path="location", frame=frame)

    # Determine primary 180-degree axis side (wall-safe side for CAM_2shot)
    mid_eye = (eye_a + eye_b) / 2.0
    loc_plus = mid_eye + perp * 2.8 + Vector((0, 0, 0.10))
    loc_minus = mid_eye - perp * 2.8 + Vector((0, 0, 0.10))

    in_plus = (x_min <= loc_plus.x <= x_max) and (y_min <= loc_plus.y <= y_max)
    in_minus = (x_min <= loc_minus.x <= x_max) and (y_min <= loc_minus.y <= y_max)

    if in_plus and not in_minus:
        axis_sign = 1.0
    elif in_minus and not in_plus:
        axis_sign = -1.0
    else:
        dist_p = (Vector((loc_plus.x, loc_plus.y, 0)) - Vector((0, -1.0, 0))).length
        dist_m = (Vector((loc_minus.x, loc_minus.y, 0)) - Vector((0, -1.0, 0))).length
        axis_sign = 1.0 if dist_p <= dist_m else -1.0

    primary_perp = perp * axis_sign

    # 1. CAM_2shot — perpendicular to line connecting A and B on primary 180-deg side
    cam_2shot = bpy.data.objects.get("CAM_2shot")
    if cam_2shot:
        target_2s = mid_eye - Vector((0, 0, 0.20))
        best_loc = mid_eye + primary_perp * 2.8 + Vector((0, 0, 0.10))
        cam_2shot.location = _clamp_loc(best_loc, z_min=1.0, z_max=2.2)
        _set_cam_target(cam_2shot, target_2s)
        _keyframe_cam(cam_2shot, frame_num)

    # 2. Shots focusing on ACTOR_A (CAM_cu_a_clean, CAM_mcu_a_clean, CAM_mcu_a_dirty)
    for cam_name, dist, lateral in [("CAM_cu_a_clean", 1.2, 0.0), ("CAM_mcu_a_clean", 1.7, 0.0), ("CAM_mcu_a_dirty", 1.7, 0.30)]:
        cam = bpy.data.objects.get(cam_name)
        if cam:
            raw_loc = eye_a + ab_dir * dist + primary_perp * lateral
            cam.location = _clamp_loc(raw_loc, z_min=eye_a.z - 0.05, z_max=eye_a.z + 0.15)
            t_a = target_a_eye if "cu_" in cam_name or "mcu_" in cam_name else target_a
            _set_cam_target(cam, t_a)
            _keyframe_cam(cam, frame_num)

    # 3. Shots focusing on ACTOR_B (CAM_cu_b_clean, CAM_mcu_b_clean, CAM_mcu_b_dirty)
    for cam_name, dist, lateral in [("CAM_cu_b_clean", 1.2, 0.0), ("CAM_mcu_b_clean", 1.7, 0.0), ("CAM_mcu_b_dirty", 1.7, 0.30)]:
        cam = bpy.data.objects.get(cam_name)
        if cam:
            raw_loc = eye_b - ab_dir * dist + primary_perp * lateral
            cam.location = _clamp_loc(raw_loc, z_min=eye_b.z - 0.05, z_max=eye_b.z + 0.15)
            t_b = target_b_eye if "cu_" in cam_name or "mcu_" in cam_name else target_b
            _set_cam_target(cam, t_b)
            _keyframe_cam(cam, frame_num)

    # 4. CAM_ots_a_over_b — looking AT Actor A over B's shoulder on primary 180-deg side
    cam_ots_a = bpy.data.objects.get("CAM_ots_a_over_b")
    if cam_ots_a:
        raw_loc = eye_b - ab_dir * 0.55 + primary_perp * 0.40 + Vector((0, 0, 0.05))
        cam_ots_a.location = _clamp_loc(raw_loc, z_min=eye_b.z - 0.1, z_max=eye_b.z + 0.2)
        _set_cam_target(cam_ots_a, target_a)
        _keyframe_cam(cam_ots_a, frame_num)

    # 5. CAM_ots_b_over_a — looking AT Actor B over A's shoulder on primary 180-deg side
    cam_ots_b = bpy.data.objects.get("CAM_ots_b_over_a")
    if cam_ots_b:
        raw_loc = eye_a + ab_dir * 0.55 + primary_perp * 0.40 + Vector((0, 0, 0.05))
        cam_ots_b.location = _clamp_loc(raw_loc, z_min=eye_a.z - 0.1, z_max=eye_a.z + 0.2)
        _set_cam_target(cam_ots_b, target_b)
        _keyframe_cam(cam_ots_b, frame_num)

    # 6. CAM_master — interior wide establishing corner angle looking into the room
    cam_master = bpy.data.objects.get("CAM_master")
    if cam_master:
        cam_master.location = Vector((-2.5, -3.2, 2.2))
        _set_cam_target(cam_master, target_a_eye)
        _keyframe_cam(cam_master, frame_num)

    # 7. CAM_insert_hero_* — align insert cameras to hero props or holding actors if present
    for i in range(1, 6):
        cam_ins = bpy.data.objects.get(f"CAM_insert_hero_{i}")
        if not cam_ins:
            continue
        
        # Check spawned prop object, set empty placeholder, or named mesh
        prop_obj = bpy.data.objects.get(f"PROP_HERO_PROP_{i}") or bpy.data.objects.get(f"HERO_PROP_{i}")
        p_loc = None
        
        if prop_obj and prop_obj.matrix_world.translation.length > 0.01:
            p_loc = prop_obj.matrix_world.translation.copy()
        else:
            # Search scene for prop empty marker by keyword (e.g. statement, decanter, coat, luggage, pillows)
            keywords = ["statement", "decanter", "coat", "luggage", "pillow", "paper"]
            matched = next((o for o in bpy.data.objects if o.type != 'CAMERA' and any(k in o.name.lower() or k in str(o.get("snap_name","")).lower() for k in keywords)), None)
            if matched:
                p_loc = matched.matrix_world.translation.copy()

        # Fallback for character-held items (like rehearsed_statement held by Chloe/ACTOR_C)
        if not p_loc or p_loc.length < 0.01:
            holder = obj_c or obj_a or obj_b
            if holder:
                p_loc = holder.matrix_world.translation + Vector((0.2, 0.1, 1.1))

        if p_loc and p_loc.length > 0.01:
            cam_ins.location = _clamp_loc(p_loc + Vector((0.4, -0.5, 0.35)), z_min=0.4, z_max=2.5)
            _set_cam_target(cam_ins, p_loc)
            _keyframe_cam(cam_ins, frame_num)


# ── Zone keyword synonyms for fuzzy furniture matching ──────────────────────
_ZONE_KEYWORD_SYNONYMS = {
    "door": ["door", "entry", "entrance", "suitcase", "console", "front"],
    "doorway": ["door", "entry", "entrance", "console", "front"],
    "threshold": ["door", "entry", "entrance", "front"],
    "sofa": ["sofa", "couch", "settee"],
    "armchair": ["armchair", "chair", "accent"],
    "kitchen": ["kitchen", "counter", "island", "bar", "stool", "coffee"],
    "counter": ["counter", "island", "bar", "kitchen", "coffee"],
    "window": ["window", "glass", "curtain", "lamp"],
    "bed": ["bed", "platform", "mattress"],
    "fire": ["fire", "escape", "balcony"],
    "escape": ["fire", "escape", "balcony"],
}


def _cleanup_set_mannequins():
    """Remove pre-existing Human/Armature mannequin objects from a generated set.

    Generated sets may embed placeholder Human.rig armatures and mesh objects
    from MakeHuman. These conflict with freshly spawned neutral actors, so we
    remove them along with any floating ACTOR_*.001 duplicate empties.
    The set's original ACTOR_A/B/C zone-marker empties (no dot suffix) are kept.
    """
    removed = []
    for obj in list(bpy.data.objects):
        name = obj.name
        if (name.startswith("Human") or
                name.startswith("Armature") or
                "bone_shape" in name or
                (name.startswith("ACTOR_") and "." in name)):
            removed.append(name)
            try:
                bpy.data.objects.remove(obj, do_unlink=True)
            except (ReferenceError, RuntimeError):
                pass

    if removed:
        print(f"  \U0001f9f9 Cleaned up {len(removed)} pre-existing mannequin objects")


def _zone_exists_in_set(set_root, zone_name):
    """Check if a zone name is already resolvable in the set's hierarchy."""
    normalized = zone_name
    if normalized.endswith("_zone"):
        normalized = normalized[:-5]

    for child in set_root.children_recursive:
        sn = child.get("snap_name", "")
        if sn == zone_name or sn == normalized:
            return True
        if child.name == zone_name or child.name == normalized:
            return True
        aliases_str = child.get("aliases", "")
        if aliases_str:
            aliases = [a.strip().lower() for a in str(aliases_str).split(",")]
            if zone_name.lower() in aliases or normalized.lower() in aliases:
                return True
    return False


def _synthesize_zone_empties(set_root, beats):
    """Create zone empties for screenplay zones not resolvable in the set.

    Generated sets have generic ACTOR_A/B/C zone markers but lack semantic
    zones like sofa_zone, door_zone, etc. This function fuzzy-matches beat
    zone names against furniture empties in the set and creates zone empties
    with proper snap_name properties at their positions.
    """
    if not set_root or not beats:
        return

    # Collect all unique zone names from beats
    zone_names = set()
    for beat in beats:
        for actor in beat.get("actors", []):
            zone = actor.get("zone", "")
            if zone:
                zone_names.add(zone)

    if not zone_names:
        return

    synthesized = 0
    for zone_name in sorted(zone_names):
        if _zone_exists_in_set(set_root, zone_name):
            continue

        # Extract base keywords from zone name
        base_name = zone_name
        # Handle dot notation (doorway_1.threshold → doorway_1)
        if "." in base_name:
            base_name = base_name.split(".")[0]
        # Strip trailing digits (doorway_1 → doorway)
        base_name = re.sub(r'_?\d+$', '', base_name)
        # Strip _zone suffix
        if base_name.endswith("_zone"):
            base_name = base_name[:-5]

        keywords = [w.lower() for w in base_name.split("_") if w and len(w) > 1]

        # Expand keywords with synonyms
        expanded = set(keywords)
        for kw in keywords:
            if kw in _ZONE_KEYWORD_SYNONYMS:
                expanded.update(_ZONE_KEYWORD_SYNONYMS[kw])

        # Search set children for keyword match (including MESH objects if no empty marker exists)
        # Helper to split both underscore and CamelCase names into words
        def _extract_words(name):
            parts = re.sub(r'([a-z])([A-Z])', r'\1_\2', name)
            return set(w.lower() for w in re.split(r'[_.\s]+', parts) if w and len(w) > 1)

        best_match = None
        best_score = 0
        for child in set_root.children_recursive:
            if child.get("snap_name"):
                continue
            child_words = _extract_words(child.name)
            score = len(expanded & child_words)
            if score > best_score:
                best_score = score
                best_match = child

        # Fallback: search ALL scene objects
        if best_score == 0:
            for obj in bpy.data.objects:
                if obj.type == 'CAMERA' or obj.type == 'LIGHT':
                    continue
                if obj.get("snap_name"):
                    continue
                obj_words = _extract_words(obj.name)
                score = len(expanded & obj_words)
                if score > best_score:
                    best_score = score
                    best_match = obj

        is_seated_zone = any(w in base_name.lower() for w in ["sofa", "armchair", "chair", "couch", "seat", "bench"])
        if best_match and best_score > 0:
            pos = best_match.matrix_world.translation.copy()
            if is_seated_zone:
                pos.z = 0.45  # Standard seat height so character sits directly ON seat
            else:
                pos.z = 0.0  # Floor level for standing characters
                # Offset 0.7m toward room center for standing zones
                all_child_positions = [c.matrix_world.translation for c in set_root.children_recursive]
                if all_child_positions:
                    center_x = sum(p.x for p in all_child_positions) / len(all_child_positions)
                    center_y = sum(p.y for p in all_child_positions) / len(all_child_positions)
                    dx = center_x - pos.x
                    dy = center_y - pos.y
                    dist = (dx**2 + dy**2)**0.5
                    if dist > 0.01:
                        standoff = 0.7
                        pos.x += (dx / dist) * standoff
                        pos.y += (dy / dist) * standoff

            label = f"'{best_match.name}'"
        else:
            # Fallback: compute room center from set children positions
            positions = [c.matrix_world.translation for c in set_root.children_recursive
                         if c.type != 'MESH' and not c.get("snap_name")]
            if positions:
                cx = sum(p.x for p in positions) / len(positions)
                cy = sum(p.y for p in positions) / len(positions)
            else:
                cx = cy = 0.0
            pos = Vector((cx, cy, 0.0))
            label = "room center (no match)"

        empty = bpy.data.objects.new(f"synth_{zone_name}", None)
        empty.empty_display_type = 'PLAIN_AXES'
        empty.empty_display_size = 0.3
        empty.location = pos
        empty["snap_name"] = zone_name
        empty.parent = set_root
        bpy.context.scene.collection.objects.link(empty)
        synthesized += 1
        print(f"  \U0001f4cd Synthesized zone '{zone_name}' \u2192 {label} at {[round(v, 2) for v in pos]}")

    if synthesized:
        bpy.context.view_layer.update()
        print(f"  \u2705 Synthesized {synthesized} zone empties for beat resolution")


def _parse_argv():
    import argparse
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser()
    parser.add_argument("--binding", required=True, help="Path to binding.json")
    parser.add_argument("--templates-dir", default="templates")
    parser.add_argument("--props-library", default="blender/props_library.blend")
    parser.add_argument("--out-dir", required=True, help="Output directory")
    parser.add_argument("--standing-set", default=None)
    parser.add_argument("--standing-set-catalog", default=None)
    parser.add_argument("--frames-per-shot", type=int, default=10)

    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_argv()
    build_previs_scene(
        binding_path=args.binding,
        templates_dir=args.templates_dir,
        props_lib_path=args.props_library,
        out_dir=args.out_dir,
        standing_set_id=args.standing_set,
        standing_set_catalog_path=args.standing_set_catalog,
        frames_per_shot=args.frames_per_shot,
    )
