"""
director_setup.py
=================

Automates manual Blender set setup for the Director Pipeline:
1. Loads director_sequence.json and target Blender set file (.blend).
2. Spawns colored neutral mannequin models for each character in the sequence (Char_{ID}),
   selecting appropriate postures (sitting in armchairs/couches vs standing) and facing angles.
3. Positions characters at semantic action zone empties in the set, with beat-aware movement tracking.
4. Robustly discovers props (luggage, coat, decanter, pillows) and computes their true 3D bounding centroids.
5. Sets up Master Wide camera (CAM_Master_Wide) with true establishing vantage framing all characters.
6. Deduplicates and spawns rigged cameras (Camera + FT + FP) from RiggedCamera.blend.
7. Positions and aligns cameras using cinematic framing rules (OTS over shoulder, CU/MCU along eyelines, Inserts).
8. Builds timeline markers with camera bindings (Frame 0: CAM_Master_Wide with hidden characters; Frame 1, 11, 21... for shots).
9. Keyframes character mesh visibility, movement across beats, and camera/FT transforms across the timeline.
10. Saves the staged .blend file and setup manifest.
"""

import sys
import os
import json
import math
import argparse
import re
import difflib

try:
    import bpy
    import mathutils
    from mathutils import Vector, Matrix, Quaternion
    from bpy_extras.object_utils import world_to_camera_view
except ImportError:
    bpy = None
    Vector = None
    Matrix = None
    Quaternion = None
    world_to_camera_view = None

# Ensure blender directory is in sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from neutral_actor_spawner import spawn_neutral_actor, load_shots_pose_library
    from archetype_helpers import spawn_rigged_camera, look_at, yaw_to_face
    from render_scene import _get_or_create_id_material_by_name
except ImportError:
    spawn_neutral_actor = None
    load_shots_pose_library = None
    spawn_rigged_camera = None
    look_at = None
    yaw_to_face = None
    _get_or_create_id_material_by_name = None

try:
    _shots_pose_lib = load_shots_pose_library() if load_shots_pose_library is not None else None
    _pose_lib_apply_by_id = _shots_pose_lib.apply_pose_by_id if _shots_pose_lib else None
    _pose_lib_load_preset = _shots_pose_lib.load_pose_preset if _shots_pose_lib else None
    _pose_lib_capture_baseline = _shots_pose_lib.capture_baseline_pose if _shots_pose_lib else None
    _pose_lib_restore_baseline = _shots_pose_lib.restore_baseline_pose if _shots_pose_lib else None
    _pose_lib_resolve_path = _shots_pose_lib.resolve_pose_preset_path if _shots_pose_lib else None
    _pose_lib_is_compatible = _shots_pose_lib.is_pose_compatible if _shots_pose_lib else None
except ImportError:
    _pose_lib_apply_by_id = None
    _pose_lib_load_preset = None
    _pose_lib_capture_baseline = None
    _pose_lib_restore_baseline = None
    _pose_lib_resolve_path = None
    _pose_lib_is_compatible = None


IDENTITY_COLORS = ["red", "green", "blue", "yellow", "purple", "cyan"]
ALWAYS_OFFSCREEN_PRESENCES = ("voice_only", "voiceover", "off_screen")
OFFSCREEN_PRESENCES = ("voice_only", "voiceover", "flashback_only", "off_screen")

PROP_ALIASES = {
    "packed_luggage": ["packed_luggage", "leathersuitcase", "suitcase", "duffelbag", "luggage", "bags", "bag"],
    "trench_coat": ["trench_coat", "coat", "coatrackbar", "coatpeg", "jacket", "overcoat"],
    "crystal_decanter": ["crystal_decanter", "wiskey_decanter", "whiskey_decanter", "decanter", "tumblerglass", "bottle", "glass"],
    "throw_pillows": ["throw_pillows", "pillowbottom", "pillowtop", "pillow", "cushion"],
    "suitcases": ["packed_luggage", "leathersuitcase", "suitcase", "duffelbag", "luggage"],
    "decanter": ["crystal_decanter", "wiskey_decanter", "whiskey_decanter", "decanter"],
    "coat": ["trench_coat", "coat", "coatrackbar", "coatpeg"],
    "speech_cards": ["speech_cards", "podium_notepad", "notecards", "index_cards", "cue_cards", "notepad"],
}


def _get_prop_aliases(clean_id):
    """Returns aliases for clean_id from standing-set JSON sidecars, Blender object custom properties, and fallback PROP_ALIASES."""
    aliases = list(PROP_ALIASES.get(clean_id, []))
    if bpy:
        for o in getattr(bpy.data, "objects", []):
            raw_pid = re.sub(r'^(prop_|hero_prop_|hero_)', '', str(o.get("prop_id") or o.name).lower().strip())
            raw_aliases = o.get("aliases")
            snap_name = str(o.get("snap_name") or "").lower().strip()
            obj_alias_list = []
            if isinstance(raw_aliases, (list, tuple)):
                obj_alias_list.extend(str(a).lower().strip() for a in raw_aliases if a)
            elif isinstance(raw_aliases, str) and raw_aliases.strip():
                obj_alias_list.extend(a.strip().lower() for a in raw_aliases.split(",") if a.strip())
            if snap_name:
                obj_alias_list.append(snap_name)
            if raw_pid == clean_id or clean_id in obj_alias_list:
                aliases.append(o.name.lower())
                aliases.extend(obj_alias_list)
    sets_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sets")
    if os.path.isdir(sets_dir):
        for fname in os.listdir(sets_dir):
            if not fname.endswith(".json"):
                continue
            try:
                with open(os.path.join(sets_dir, fname), "r") as sf:
                    sdata = json.load(sf)
                for hp in sdata.get("hero_props", []):
                    hp_id = re.sub(r'^(prop_|hero_prop_|hero_)', '', str(hp.get("id") or "").lower().strip())
                    hp_aliases = [str(a).lower().strip() for a in (hp.get("aliases") or []) if a]
                    if hp_id == clean_id or clean_id in hp_aliases:
                        if hp_id:
                            aliases.append(hp_id)
                        aliases.extend(hp_aliases)
            except Exception:
                pass
    return aliases


def normalize_posture(p):
    if not p:
        return "standing"
    p = str(p).lower().strip()
    if p in ("sitting", "seated", "sit", "seat"):
        return "sitting"
    return "standing"


_RAW_POSTURE_DEFAULT_POSES = {
    "lying": "lying_flat_and_still",
    "kneeling": "kneeling_one_knee_down",
    "kneel": "kneeling_one_knee_down",
    "crouching": "kneeling_one_knee_down",
    "crouch": "kneeling_one_knee_down",
}
_warned_invalid_pose_ids = set()
_HEAD_AIM_BONE_NAMES = frozenset({"neck01", "neck02", "neck03", "head"})


def _iter_action_fcurves(action):
    """Yield F-curves from either legacy Action.fcurves or Blender 5.x slotted Actions."""
    if action is None:
        return []
    direct = getattr(action, "fcurves", None)
    if direct:
        return list(direct)
    out = []
    for layer in getattr(action, "layers", ()) or ():
        for strip in getattr(layer, "strips", ()) or ():
            for bag in getattr(strip, "channelbags", ()) or ():
                out.extend(getattr(bag, "fcurves", ()) or ())
    return out


def _backfill_armature_baseline_before_frame(arm_obj, first_frame, baseline):
    """Keyframe untouched neutral baseline bones at frame 0 and (first_frame - 1).

    Prevents Blender from backward-extrapolating a character's first pose preset
    (e.g. sitting_typing_at_desk with root.loc.z=+0.315 at F161) onto earlier neutral shots.
    Channels that already have a keyframe strictly before first_frame (head aim, walk stride,
    hand hold) are left untouched.
    """
    ff = int(first_frame)
    if arm_obj is None or not getattr(arm_obj, "pose", None) or ff <= 1:
        return 0
    bones_state = (baseline or {}).get("bones") or {}
    if not bones_state:
        return 0

    anim = getattr(arm_obj, "animation_data", None)
    act = getattr(anim, "action", None) if anim is not None else None
    keyed_before = set()
    for fc in _iter_action_fcurves(act):
        dp = getattr(fc, "data_path", "")
        if any(kp.co.x < ff for kp in getattr(fc, "keyframe_points", ()) or ()):
            keyed_before.add(dp)

    head_rot_keyed = any(
        f'pose.bones["{hb}"].rotation_euler' in keyed_before
        or f'pose.bones["{hb}"].rotation_quaternion' in keyed_before
        for hb in _HEAD_AIM_BONE_NAMES
    )
    stamp_frames = [0] + ([ff - 1] if ff - 1 > 0 else [])
    inserted = 0
    for bn, bstate in bones_state.items():
        pb = arm_obj.pose.bones.get(bn)
        if pb is None:
            continue
        loc_dp = f'pose.bones["{bn}"].location'
        b_rot_mode = bstate.get("rot_mode", pb.rotation_mode)
        rot_prop = "rotation_quaternion" if b_rot_mode == "QUATERNION" else "rotation_euler"
        rot_dp = f'pose.bones["{bn}"].{rot_prop}'

        do_loc = loc_dp not in keyed_before
        do_rot = (
            rot_dp not in keyed_before
            and f'pose.bones["{bn}"].rotation_euler' not in keyed_before
            and f'pose.bones["{bn}"].rotation_quaternion' not in keyed_before
            and not (head_rot_keyed and bn in _HEAD_AIM_BONE_NAMES)
        )
        if not do_loc and not do_rot:
            continue

        cur_loc = tuple(pb.location)
        cur_rm = pb.rotation_mode
        cur_re = tuple(pb.rotation_euler)
        cur_rq = tuple(pb.rotation_quaternion)
        try:
            if do_loc and "loc" in bstate:
                pb.location = bstate["loc"]
                for sf in stamp_frames:
                    pb.keyframe_insert(data_path="location", frame=sf)
                    inserted += 1
            if do_rot:
                pb.rotation_mode = b_rot_mode
                if rot_prop == "rotation_quaternion" and "rot_quat" in bstate:
                    pb.rotation_quaternion = bstate["rot_quat"]
                elif rot_prop == "rotation_euler" and "rot_euler" in bstate:
                    pb.rotation_euler = bstate["rot_euler"]
                for sf in stamp_frames:
                    pb.keyframe_insert(data_path=rot_prop, frame=sf)
                    inserted += 1
        finally:
            pb.location = cur_loc
            pb.rotation_mode = cur_rm
            pb.rotation_euler = cur_re
            pb.rotation_quaternion = cur_rq
    return inserted


def resolve_actor_pose_id_for_shot(
    cid,
    beat_name,
    shot,
    active_posture,
    beat_actor_map=None,
    first_active_actors=None,
):
    """Resolve optional pose preset ID for an actor in a shot, validated for rig compatibility."""
    cid_upper = str(cid or "").strip().upper()
    pose_id = None

    shot_poses = (shot or {}).get("character_poses") or {}
    if isinstance(shot_poses, dict):
        for pk, pv in shot_poses.items():
            if str(pk).strip().upper() == cid_upper and pv:
                pose_id = str(pv).strip()
                break

    b_actor = None
    if beat_actor_map and beat_name:
        b_actor = beat_actor_map.get((cid_upper, beat_name))
    if b_actor is None and first_active_actors:
        b_actor = first_active_actors.get(cid_upper)

    if not pose_id and isinstance(b_actor, dict) and b_actor.get("pose_id"):
        pose_id = str(b_actor["pose_id"]).strip()

    if not pose_id:
        raw_p = None
        shot_postures = (shot or {}).get("character_postures") or {}
        if isinstance(shot_postures, dict):
            for pk, pv in shot_postures.items():
                if str(pk).strip().upper() == cid_upper and pv:
                    raw_p = str(pv).strip().lower()
                    break
        if not raw_p and isinstance(b_actor, dict) and b_actor.get("posture"):
            raw_p = str(b_actor["posture"]).strip().lower()
        if raw_p in _RAW_POSTURE_DEFAULT_POSES:
            pose_id = _RAW_POSTURE_DEFAULT_POSES[raw_p]

    if not pose_id or _pose_lib_resolve_path is None or _pose_lib_load_preset is None:
        return None
    preset_path = _pose_lib_resolve_path(pose_id)
    if preset_path is None:
        if pose_id not in _warned_invalid_pose_ids:
            _warned_invalid_pose_ids.add(pose_id)
            print(f"  ⚠️ Pose preset '{pose_id}' not found in blender/pose_library/presets/; ignoring.")
        return None
    try:
        preset = _pose_lib_load_preset(preset_path)
    except Exception as e:
        if pose_id not in _warned_invalid_pose_ids:
            _warned_invalid_pose_ids.add(pose_id)
            print(f"  ⚠️ Failed loading pose preset '{pose_id}': {e}")
        return None
    if _pose_lib_is_compatible is not None and not _pose_lib_is_compatible(preset, active_posture):
        warn_key = (pose_id, active_posture)
        if warn_key not in _warned_invalid_pose_ids:
            _warned_invalid_pose_ids.add(warn_key)
            print(f"  ⚠️ Pose preset '{pose_id}' (layer={preset.get('layer')}, base={preset.get('base_posture')}) is incompatible with '{active_posture}' rig for {cid}; ignoring.")
        return None
    return pose_id


def compute_vertical_head_pitch_deg(
    cid,
    self_posture,
    characters,
    voice_only_chars,
    partner_posture_lookup,
    actor_loc,
    axis_b="",
    prop_loc=None,
):
    """Pure helper computing vertical head pitch (degrees: positive = look up, negative = look down)
    toward an on-screen conversation partner or active tabletop prop."""
    cid_upper = str(cid or "").upper()
    voice_only_upper = {str(v).upper() for v in (voice_only_chars or set())}
    partner_posture = None
    for char_entry in (characters or []):
        other_cid = str(char_entry.get("id", "")).upper()
        if not other_cid or other_cid == cid_upper or other_cid in voice_only_upper:
            continue
        partner_posture = partner_posture_lookup(other_cid) if callable(partner_posture_lookup) else None
        break
    if partner_posture:
        if partner_posture == self_posture:
            return 0.0
        if self_posture == "sitting" and partner_posture == "standing":
            return 12.0
        if self_posture == "standing" and partner_posture == "sitting":
            return -16.0
        return 0.0

    # No other on-screen character in the room: aim eyeline vertically toward the beat's target prop (e.g. $SPEAKERPHONE on the desk)
    eye_z = (actor_loc.z + 1.56) if self_posture == "sitting" else 1.59
    if eye_z < 1.0:
        eye_z = 1.24 if self_posture == "sitting" else 1.59

    axis_b_str = str(axis_b or "").strip()
    if axis_b_str.startswith("$") and prop_loc is not None:
        horiz_dist = max(0.55, math.hypot(prop_loc.x - actor_loc.x, prop_loc.y - actor_loc.y))
        dz = prop_loc.z - eye_z
        raw_deg = math.degrees(math.atan2(dz, horiz_dist))
        if self_posture == "sitting":
            return max(-18.0, min(-8.0, raw_deg * 0.62))
        return max(-14.0, min(6.0, raw_deg * 0.55))

    if self_posture == "sitting":
        return -12.0
    return 0.0


def parse_argv():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Automate Blender set setup for Director sequence.")
    parser.add_argument("--sequence", help="Path to director_sequence.json")
    parser.add_argument("--blend", help="Path to input Blender set file")
    parser.add_argument("--out-dir", help="Output directory")
    parser.add_argument("--save-as", help="Path to save output .blend file (defaults to <out-dir>/<blend_stem>_staged.blend; never overwrites the input blend)")
    parser.add_argument("--set-id", help="Standing set ID to filter scenes when staging a multi-set sequence")
    parser.add_argument("--skip-preview-renders", action="store_true", help="Skip rendering per-shot EEVEE preview frames during QA")
    parser.add_argument("--preview-resolution", default="640x360", help="Resolution WxH for EEVEE QA preview renders (default: 640x360)")
    parser.add_argument("--inspect-only", help="Inspect .blend set ActionZones and props, write JSON to path, and exit")
    parser.add_argument("--render", action="store_true", help="Chain Cycles/EEVEE marker renders in the same Blender invocation after setup")
    parser.add_argument("--render-engine", default="CYCLES", choices=["EEVEE", "CYCLES"], help="Render engine when --render is used")
    parser.add_argument("--render-resolution", default="1920x1080", help="Resolution WxH when --render is used")
    parser.add_argument("--force-render", action="store_true", help="Force re-rendering even if cached when --render is used")
    return parser.parse_args(argv)


def _safe_view_layer_update():
    """Safely updates the active view layer graph across both GUI and headless Blender."""
    vl = getattr(bpy.context, "view_layer", None)
    if not vl and bpy.context.scene and hasattr(bpy.context.scene, "view_layers"):
        vl = bpy.context.scene.view_layers[0] if len(bpy.context.scene.view_layers) > 0 else None
    if vl:
        try:
            vl.update()
        except Exception as e:
            print(f"  ⚠️ view_layer.update() warning: {e}")


def _expected_seated_eye_z(char_obj, fallback_pos):
    fz = float(fallback_pos.z)
    if char_obj is not None and char_obj.get("hip_z_override") is not None:
        return fz + float(char_obj.get("hip_z_override")) + 0.74
    if fz < -0.05:
        return fz + 1.57
    if fz > 0.60:
        return fz + 0.72
    return 1.20


def get_character_eye_loc(char_obj, fallback_pos=None, posture=None):
    """Calculates character eye level position in world coordinates."""
    if fallback_pos is None:
        fallback_pos = char_obj.matrix_world.translation.copy() if char_obj else Vector((0, 0, 0))
    is_seated = (posture == "sitting") or (char_obj and char_obj.get("posture") == "sitting") or (char_obj and "seated" in char_obj.name.lower())
    is_lying = (
        (str(posture or "").strip().lower() == "lying")
        or (char_obj and str(char_obj.get("posture") or "").strip().lower() == "lying")
        or (char_obj and str(char_obj.get("active_pose_id") or "").strip().lower().startswith("lying_"))
    )
    expected_seated_eye_z = _expected_seated_eye_z(char_obj, fallback_pos) if is_seated else None
    max_seated_eye_z = max(1.45, expected_seated_eye_z + 0.25) if is_seated else None

    if not char_obj:
        if is_lying:
            return Vector((fallback_pos.x, fallback_pos.y, fallback_pos.z + 0.18))
        return Vector((fallback_pos.x, fallback_pos.y, expected_seated_eye_z if is_seated else fallback_pos.z + 1.58))

    _safe_view_layer_update()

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

    if not is_lying and armature and hasattr(armature, "pose") and armature.pose:
        _rb = armature.pose.bones.get("root") or armature.pose.bones.get("pelvis")
        _hb = armature.pose.bones.get("head") or armature.pose.bones.get("mixamorig:Head") or armature.pose.bones.get("Head")
        if _rb and _hb:
            _torso_v = (armature.matrix_world @ _hb.head) - (armature.matrix_world @ _rb.head)
            if math.hypot(_torso_v.x, _torso_v.y) > 0.35 and abs(_torso_v.z) < 0.35:
                is_lying = True
    max_eye_xy_offset = 1.15 if is_lying else 0.15

    if armature and hasattr(armature, "pose") and armature.pose and not getattr(char_obj, "hide_viewport", False):
        char_z_delta = 0.0
        if hasattr(char_obj, "matrix_world") and abs(float(char_obj.matrix_world.translation.z) - float(fallback_pos.z)) > 0.05:
            char_z_delta = float(fallback_pos.z) - float(char_obj.matrix_world.translation.z)
        eye_l = armature.pose.bones.get("eye.L") or armature.pose.bones.get("left_eye") or armature.pose.bones.get("mixamorig:LeftEye")
        eye_r = armature.pose.bones.get("eye.R") or armature.pose.bones.get("right_eye") or armature.pose.bones.get("mixamorig:RightEye")
        if eye_l and eye_r:
            loc_l = armature.matrix_world @ eye_l.head
            loc_r = armature.matrix_world @ eye_r.head
            loc = (loc_l + loc_r) / 2.0
            if (Vector((loc.x - fallback_pos.x, loc.y - fallback_pos.y, 0.0))).length > max_eye_xy_offset:
                loc.x = fallback_pos.x
                loc.y = fallback_pos.y
            loc.z += char_z_delta
            if is_seated and loc.z > max_seated_eye_z:
                loc.z = expected_seated_eye_z
            return loc

        head_b = armature.pose.bones.get("head") or armature.pose.bones.get("mixamorig:Head") or armature.pose.bones.get("Head")
        if head_b:
            head_world = armature.matrix_world @ head_b.head + Vector((0, 0, 0.05))
            if (Vector((head_world.x - fallback_pos.x, head_world.y - fallback_pos.y, 0.0))).length > max_eye_xy_offset:
                head_world.x = fallback_pos.x
                head_world.y = fallback_pos.y
            head_world.z += char_z_delta
            if is_seated and head_world.z > max_seated_eye_z:
                head_world.z = expected_seated_eye_z
            return head_world

    pos = fallback_pos.copy()
    if is_lying:
        return Vector((pos.x, pos.y, pos.z + 0.18))
    if is_seated:
        return Vector((pos.x, pos.y, expected_seated_eye_z))
    return Vector((pos.x, pos.y, pos.z + 1.58))


def _tokenize_prop_words(text):
    """Splits CamelCase and separator-delimited object/prop identifiers into lowercase word tokens."""
    camel_split = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(text or ""))
    return [tok for tok in re.split(r"[^a-z0-9]+", camel_split.lower()) if tok]


def _prop_token_matches(word, target_tokens):
    """Whole-word token match with simple trailing-'s' singular/plural folding for words of length >= 4."""
    if not word or not target_tokens:
        return False
    if word in target_tokens:
        return True
    if len(word) >= 4:
        if word.endswith("s") and word[:-1] in target_tokens:
            return True
        if (word + "s") in target_tokens:
            return True
    return False


_ARCH_WALL_CATEGORIES = frozenset({
    "doorway", "door", "window", "baffle", "outlet", "switch", "vent",
    "radiator", "molding_rail", "blinds", "wainscot", "baseboard", "exit_sign",
})
_INTERACTIVE_WALL_PROP_CATEGORIES = frozenset({"clock", "board", "art"})
_ARCH_NAME_PREFIXES = (
    "door_", "window_", "wall_", "ceiling_", "floor_", "baffle_",
    "baseboard_", "wainscot_", "molding_", "radiator_", "exitsign_", "exit_sign_",
)
_STRUCTURAL_SUBPART_TOKENS = frozenset({
    "frame", "panel", "head", "left", "right", "top", "bottom", "front", "back",
    "side", "base", "body", "leg", "legs", "trim", "slab", "rail", "cleat",
    "cap", "lid", "door", "wall", "floor", "ceiling", "model", "mesh",
    "oak", "wood", "wooden", "metal", "steel", "brass", "iron",
    "black", "white", "dark", "light", "small", "large", "heavy",
})


def _is_non_prop_helper_object(o, allow_zone=False):
    """Returns True if `o` is a camera, light, armature, character rig/mesh, camera focus/target helper, architectural fixture, ceiling/shell fixture, or (when allow_zone=False) action zone empty."""
    if o.type in ('CAMERA', 'LIGHT', 'ARMATURE'):
        return True
    name = o.name or ""
    name_low = name.lower()
    if name.startswith(("CAM_", "Char_", "Human", "Armature")) or "bone_shape" in name_low:
        return True
    if name_low.startswith(("anchor_cam_", "anchor_target_")):
        return True
    if re.search(r'_(fp|ft)(\.\d+)?$', name_low):
        return True
    if o.get("is_surface_anchor"):
        return True
    is_zone_obj = bool(o.get("is_action_zone") or name_low.startswith("zone_") or name_low.endswith("_zone"))
    if not allow_zone and is_zone_obj:
        return True
    if allow_zone and is_zone_obj:
        return False

    has_explicit_prop_tag = False
    is_arch_kind = False
    has_interactive_wall_cat = False
    has_arch_prefix = name_low.startswith(_ARCH_NAME_PREFIXES)
    curr = o
    for _ in range(6):
        if curr is None:
            break
        curr_name_low = str(getattr(curr, "name", "") or "").lower()
        if curr_name_low.startswith(_ARCH_NAME_PREFIXES):
            has_arch_prefix = True
        if hasattr(curr, "get"):
            if curr.get("is_hero_prop") or curr.get("is_movable_prop") or curr.get("prop_id"):
                has_explicit_prop_tag = True
                break
            wall_cat = str(curr.get("wall_category") or "").strip().lower()
            if wall_cat in _ARCH_WALL_CATEGORIES:
                is_arch_kind = True
            elif wall_cat in _INTERACTIVE_WALL_PROP_CATEGORIES:
                has_interactive_wall_cat = True
            ek = str(curr.get("entity_kind") or "").strip().lower()
            if ek in ("shell", "ceiling_mounted", "internal_helper"):
                is_arch_kind = True
        curr = getattr(curr, "parent", None)

    if not has_explicit_prop_tag:
        if is_arch_kind:
            return True
        if has_arch_prefix and not has_interactive_wall_cat:
            return True
        non_prop_colls = ("00_", "01_shell", "03_lighting", "05_lighting", "lighting_", "05_camera", "09_camera", "master_camera", "_prototype")
        for coll in (getattr(o, "users_collection", None) or ()):
            cname_low = str(getattr(coll, "name", "") or "").lower()
            if cname_low.startswith(non_prop_colls):
                return True
            if cname_low.startswith("02_arch") and not has_interactive_wall_cat:
                return True
    return False


def get_object_world_bounds_info(obj):
    """Calculates true 3D bounding box (center, size) in world coordinates."""
    if not obj:
        return Vector((0, 0, 0)), Vector((0.20, 0.20, 0.25))
    mesh_children = [c for c in getattr(obj, "children_recursive", []) if c.type == 'MESH' and hasattr(c, "bound_box") and c.bound_box]
    if obj.type == 'MESH' and hasattr(obj, "bound_box") and obj.bound_box:
        mesh_children = [obj] + mesh_children
    if mesh_children:
        all_corners = []
        for mc in mesh_children:
            all_corners.extend([mc.matrix_world @ Vector(c) for c in mc.bound_box])
        if all_corners:
            xs = [p.x for p in all_corners]
            ys = [p.y for p in all_corners]
            zs = [p.z for p in all_corners]
            center = Vector(((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5, (min(zs) + max(zs)) * 0.5))
            size = Vector((max(0.05, max(xs) - min(xs)), max(0.05, max(ys) - min(ys)), max(0.05, max(zs) - min(zs))))
            return center, size

    if hasattr(obj, "bound_box") and obj.bound_box and obj.type != 'EMPTY':
        corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        xs = [p.x for p in corners]
        ys = [p.y for p in corners]
        zs = [p.z for p in corners]
        center = Vector(((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5, (min(zs) + max(zs)) * 0.5))
        size = Vector((max(0.05, max(xs) - min(xs)), max(0.05, max(ys) - min(ys)), max(0.05, max(zs) - min(zs))))
        return center, size

    loc = obj.matrix_world.translation.copy()
    if obj.type == 'EMPTY' and bpy is not None:
        nearby_corners = []
        for m in getattr(bpy.data, "objects", []):
            if m.type != 'MESH' or not hasattr(m, "bound_box") or not m.bound_box:
                continue
            if _is_non_prop_helper_object(m):
                continue
            m_name_low = m.name.lower()
            if any(k in m_name_low for k in ("counter", "plank", "table", "bench_leg", "bench_apron", "backsplash", "sidesplash", "drawer", "stretcher", "floor", "wall", "sill", "plinth")):
                continue
            mc = [m.matrix_world @ Vector(c) for c in m.bound_box]
            mxs = [p.x for p in mc]
            mys = [p.y for p in mc]
            mzs = [p.z for p in mc]
            msz = Vector((max(mxs) - min(mxs), max(mys) - min(mys), max(mzs) - min(mzs)))
            if max(msz.x, msz.y, msz.z) > 0.85:
                continue
            mcenter = Vector(((min(mxs) + max(mxs)) * 0.5, (min(mys) + max(mys)) * 0.5, (min(mzs) + max(mzs)) * 0.5))
            d_xy = math.hypot(mcenter.x - loc.x, mcenter.y - loc.y)
            d_3d = (mcenter - loc).length
            if d_xy <= 0.18 and d_3d <= 0.25:
                nearby_corners.extend(mc)
        if nearby_corners:
            xs = [p.x for p in nearby_corners]
            ys = [p.y for p in nearby_corners]
            zs = [p.z for p in nearby_corners]
            center = Vector(((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5, (min(zs) + max(zs)) * 0.5))
            size = Vector((max(0.05, max(xs) - min(xs)), max(0.05, max(ys) - min(ys)), max(0.05, max(zs) - min(zs))))
            return center, size
    if obj.type == 'EMPTY' and obj.get("is_hero_prop"):
        loc.z += 0.10
    return loc, Vector((0.20, 0.20, 0.25))


def get_object_world_center(obj):
    """Calculates true 3D bounding box center in world coordinates."""
    center, _ = get_object_world_bounds_info(obj)
    return center


def discover_set_zones(objects=None):
    """Scans scene for named action zones prioritizing explicit custom properties and snap empties."""
    objs = bpy.data.objects if objects is None else objects
    zones = {}
    legacy_anchor_zones = {}
    has_explicit_action_zone = False

    for obj in objs:
        if obj.type in ('CAMERA', 'LIGHT'):
            continue
        name_lower = (getattr(obj, "name", "") or "").lower()
        snap_name = str(obj.get("snap_name", "")).lower()

        # Never treat camera anchors/targets or focus helpers as character action zones
        if obj.get("is_camera_anchor") is True:
            continue
        if name_lower.startswith(("anchor_cam_", "anchor_target_")) or snap_name.startswith(("anchor_cam_", "anchor_target_")):
            continue
        if name_lower.startswith("cam_") and re.search(r'_(fp|ft)(\.\d+)?$', name_lower):
            continue

        # 1. Highest priority: explicit custom property stamped by action_zone() helper or set spec engine
        if obj.get("is_action_zone") is True:
            has_explicit_action_zone = True
            zones[obj.name] = obj
            continue
        # 2. Objects with snap_name containing zone or actor tags
        if snap_name and ("zone" in snap_name or "actor" in snap_name):
            zones[obj.name] = obj
            continue
        # 3. Fallback for legacy scenes: strictly Empty objects with standard zone naming
        if obj.type == 'EMPTY':
            if (name_lower.startswith("zone_") or name_lower.endswith("_zone") or
                name_lower.startswith("actor_") or
                "armchair_zone" in name_lower or "sofa_zone" in name_lower):
                zones[obj.name] = obj
            elif name_lower.startswith("anchor_"):
                legacy_anchor_zones[obj.name] = obj

    if not has_explicit_action_zone and legacy_anchor_zones:
        zones.update(legacy_anchor_zones)
    return zones


_OFFSCREEN_DIALOGUE_EXT_RE = re.compile(
    r"\b(?:V\.?O\.?|O\.?S\.?|O\.?C\.?|VOICE[- ]?OVER|OFF[- ]?SCREEN)\b",
    re.IGNORECASE,
)


def _is_offscreen_dialogue(dlg):
    """Returns True if a dialogue dict marks voice-over / off-screen delivery."""
    if not isinstance(dlg, dict):
        return False
    if dlg.get("off_screen") is True or dlg.get("is_vo") is True:
        return True
    ext = str(
        dlg.get("delivery") or dlg.get("cue_extension") or dlg.get("parenthetical") or ""
    ).strip()
    return bool(ext and _OFFSCREEN_DIALOGUE_EXT_RE.search(ext))


def collect_active_characters_for_set(all_characters, shots, combined_rel_beats, combined_world_states=None):
    """Identifies the subset of characters actually participating in the active set's shots/beats."""
    structured_ids_upper = set()
    for s_shot in shots or []:
        if not isinstance(s_shot, dict):
            continue
        dlg = s_shot.get("dialogue")
        dlg_speaker = None
        if isinstance(dlg, dict) and not _is_offscreen_dialogue(dlg):
            dlg_speaker = dlg.get("speaker_id") or dlg.get("speaker")
        for f_val in (
            s_shot.get("subject"),
            s_shot.get("blocking_anchor"),
            dlg_speaker,
        ):
            if f_val:
                structured_ids_upper.add(str(f_val).strip().lstrip("@").upper())
        for pk in (s_shot.get("character_postures") or {}).keys():
            structured_ids_upper.add(str(pk).strip().lstrip("@").upper())
        vd_u = str(s_shot.get("visual_details") or "").upper()
        if vd_u:
            for c_item in all_characters or []:
                cid_u = str(c_item.get("id") or "").upper()
                if cid_u and re.search(rf"@{re.escape(cid_u)}\b", vd_u):
                    structured_ids_upper.add(cid_u)

    for b_item in combined_rel_beats or []:
        if not isinstance(b_item, dict):
            continue
        for a_item in b_item.get("actors", []):
            if not isinstance(a_item, dict):
                continue
            aid_u = str(a_item.get("id") or a_item.get("actor_id") or "").strip().lstrip("@").upper()
            if aid_u:
                structured_ids_upper.add(aid_u)

    for ws_item in combined_world_states or []:
        if not isinstance(ws_item, dict):
            continue
        actors = ws_item.get("actors")
        if isinstance(actors, dict):
            for aid in actors.keys():
                aid_u = str(aid).strip().lstrip("@").upper()
                if aid_u:
                    structured_ids_upper.add(aid_u)

    structured_chars = [
        c for c in (all_characters or [])
        if str(c.get("id") or "").upper() in structured_ids_upper
    ]
    if structured_chars:
        return structured_chars

    # Legacy fallback when shots carry no structured character metadata
    prose_ids_upper = set()
    for s_shot in shots or []:
        if not isinstance(s_shot, dict):
            continue
        vd_u = str(s_shot.get("visual_details") or "").upper()
        if not vd_u:
            continue
        for c_item in all_characters or []:
            cid_u = str(c_item.get("id") or "").upper()
            if cid_u and re.search(rf"\b{re.escape(cid_u)}\b", vd_u):
                prose_ids_upper.add(cid_u)

    prose_chars = [
        c for c in (all_characters or [])
        if str(c.get("id") or "").upper() in prose_ids_upper
    ]
    return prose_chars if prose_chars else list(all_characters or [])


def resolve_voice_only_chars(
    characters,
    continuity_beats=None,
    rel_beats=None,
    shots=None,
    is_multi_set_subset=False,
):
    """Computes upper-case character IDs that must not spawn on-camera for the active set.

    In multi-set productions with dedicated 3D flashback sets, `flashback_only` characters
    spawn normally when blocked/framed in the active set's beats or non-montage shots.
    In single-set productions (is_multi_set_subset=False), `flashback_only` remains off-screen.
    """
    active_in_set_upper = set()
    if is_multi_set_subset:
        for b in continuity_beats or []:
            if isinstance(b, dict) and isinstance(b.get("actors"), dict):
                for aid in b["actors"].keys():
                    if aid:
                        active_in_set_upper.add(str(aid).strip().lstrip("@").upper())
        for b in rel_beats or []:
            if isinstance(b, dict):
                for a in b.get("actors", []) or []:
                    if isinstance(a, dict):
                        aid = a.get("id") or a.get("actor_id") or a.get("character_id")
                        if aid:
                            active_in_set_upper.add(str(aid).strip().lstrip("@").upper())
        for s in shots or []:
            if not isinstance(s, dict) or s.get("is_montage"):
                continue
            subj = s.get("subject")
            if subj:
                active_in_set_upper.add(str(subj).strip().lstrip("@").upper())
            for pk in (s.get("character_postures") or {}).keys():
                active_in_set_upper.add(str(pk).strip().lstrip("@").upper())

    excluded = set()
    for c in characters or []:
        cid = c.get("id")
        if not cid:
            continue
        cid_u = str(cid).strip().upper()
        pres = str(c.get("presence") or "").strip().lower()
        if pres in ALWAYS_OFFSCREEN_PRESENCES:
            excluded.add(cid_u)
        elif pres == "flashback_only":
            if not is_multi_set_subset or cid_u not in active_in_set_upper:
                excluded.add(cid_u)
    return excluded


def resolve_compound_char_subject(subj, char_models):
    """Splits compound two/group shot subjects (e.g. 'TARIQ+NADIA') into matching char_models keys."""
    if not subj or not char_models:
        return []
    raw = str(subj).strip()
    if not any(sep in raw for sep in ("+", ",", "&")):
        return []
    tokens = [t.strip().lstrip("@") for t in re.split(r"[+,&]", raw) if t.strip()]
    if len(tokens) < 2:
        return []
    key_by_upper = {str(k).upper(): k for k in char_models.keys()}
    matched = []
    for tok in tokens:
        canon = key_by_upper.get(tok.upper())
        if not canon:
            return []
        if canon not in matched:
            matched.append(canon)
    return matched if len(matched) >= 2 else []


def is_actor_absent_from_beat(cid, beat_name, beat_states_by_id, shot_subj=None, shot_char_postures=None):
    """Returns True when `beat_name` has explicit actor state in continuity_state and `cid` is absent."""
    cid_u = str(cid or "").strip().upper()
    if not cid_u or not beat_name:
        return False
    if shot_subj:
        subj_tokens = [t.strip().lstrip("@").upper() for t in re.split(r"[+,&]", str(shot_subj)) if t.strip()]
        if cid_u in subj_tokens:
            return False
    b_state = (beat_states_by_id or {}).get(beat_name)
    if not isinstance(b_state, dict):
        return False
    actors_val = b_state.get("actors")
    present = set()
    if isinstance(actors_val, dict):
        present = {str(k).strip().upper() for k in actors_val.keys() if k}
    elif isinstance(actors_val, list):
        for a in actors_val:
            if isinstance(a, dict):
                aid = str(a.get("id") or a.get("actor_id") or a.get("character_id") or "").strip().upper()
                if aid:
                    present.add(aid)
    if not present:
        return False
    return cid_u not in present


def merge_setup_qa_report(prev_report, active_set_id, blend_file, qa_shot_records, qa_summary, movie_id=None):
    """Merges a per-set QA report into an aggregate multi-set setup_qa_report payload."""
    tagged_records = [
        {**r, **({"set_id": active_set_id} if active_set_id and "set_id" not in r else {})}
        for r in (qa_shot_records or [])
    ]
    merged_shots = []
    staged_sets = []

    if isinstance(prev_report, dict):
        prev_sets = prev_report.get("staged_sets") or []
        prev_default_sid = (
            prev_report.get("set_id")
            or os.path.splitext(os.path.basename(str(prev_report.get("blend_file") or "")))[0].replace("_staged", "")
            or None
        )
        if not prev_sets and prev_default_sid:
            prev_sets = [{
                "set_id": prev_default_sid,
                "blend_file": prev_report.get("blend_file"),
                "summary": prev_report.get("summary") or {},
            }]
        staged_sets = [st for st in prev_sets if isinstance(st, dict) and st.get("set_id") != active_set_id]
        for r in prev_report.get("shots") or []:
            if not isinstance(r, dict):
                continue
            r_sid = r.get("set_id") or prev_default_sid
            if r_sid == active_set_id:
                continue
            merged_shots.append({**r, **({"set_id": r_sid} if r_sid and "set_id" not in r else {})})

    merged_shots.extend(tagged_records)
    if active_set_id:
        staged_sets.append({
            "set_id": active_set_id,
            "blend_file": blend_file,
            "summary": qa_summary,
        })

    passed_count = sum(1 for r in merged_shots if r.get("status") in ("PASS", "REMEDIATED"))
    remediated_count = sum(1 for r in merged_shots if r.get("auto_remediated"))
    warn_count = sum(1 for r in merged_shots if r.get("status") == "WARN")
    total_previews = sum(
        int((st.get("summary") or {}).get("preview_renders_count") or 0)
        for st in staged_sets
    ) if staged_sets else int((qa_summary or {}).get("preview_renders_count") or 0)

    merged_summary = {
        "total_shots": len(merged_shots),
        "passed_shots": passed_count,
        "auto_remediated_shots": remediated_count,
        "warning_shots": warn_count,
        "preview_renders_count": total_previews,
        "previews_dir": (qa_summary or {}).get("previews_dir"),
    }
    return {
        "movie_id": movie_id or (prev_report.get("movie_id") if isinstance(prev_report, dict) else None),
        "blend_file": blend_file,
        **({"staged_sets": staged_sets} if staged_sets else {}),
        "summary": merged_summary,
        "shots": merged_shots,
    }


def merge_continuity_beats(
    loaded_continuity_beats,
    combined_world_states,
    matching_beat_ids=None,
    active_char_ids_upper=None,
    is_multi_set_subset=False,
):
    """Merges continuity_state.json beats with scene world_states and scopes multi-set beats."""
    merged = []
    seen_beat_ids = set()

    for b in loaded_continuity_beats or []:
        if not isinstance(b, dict):
            continue
        bid = str(b.get("beat_id") or "").strip()
        if bid:
            if bid in seen_beat_ids:
                continue
            seen_beat_ids.add(bid)
        merged.append(b)

    for ws in combined_world_states or []:
        if not isinstance(ws, dict):
            continue
        bid = str(ws.get("beat_id") or "").strip()
        if bid:
            if bid in seen_beat_ids:
                continue
            seen_beat_ids.add(bid)
        merged.append(ws)

    if not is_multi_set_subset:
        return merged

    if matching_beat_ids:
        scoped = [b for b in merged if b.get("beat_id") in matching_beat_ids]
        if scoped:
            merged = scoped

    if active_char_ids_upper:
        filtered = []
        for b in merged:
            b_copy = dict(b)
            if isinstance(b_copy.get("actors"), dict):
                b_copy["actors"] = {
                    k: v for k, v in b_copy["actors"].items()
                    if str(k).upper() in active_char_ids_upper
                }
            filtered.append(b_copy)
        return filtered

    return merged


def find_prop_or_empty_bounds(subject_id, default_loc=None, prefer_zone=False):
    """Finds 3D bounding (center, size) of prop or zone empty matching subject_id."""
    fallback_loc = default_loc
    default_size = Vector((0.20, 0.20, 0.25))
    if not subject_id or str(subject_id).strip().lower() in ("unknown", "none", "null"):
        return fallback_loc, default_size

    clean_id = str(subject_id).lower().strip().lstrip("$").strip("{}")
    clean_id = re.sub(r'^(prop_|hero_prop_|hero_)', '', clean_id)
    clean_id_no_sep = clean_id.replace('_', '').replace(' ', '')

    # If looking for a zone, check action zones first
    if prefer_zone:
        for o in bpy.data.objects:
            if _is_non_prop_helper_object(o, allow_zone=True):
                continue
            o_clean = o.name.lower().strip()
            snap_clean = str(o.get("snap_name", "")).lower().strip()
            if o_clean == clean_id or snap_clean == clean_id or o_clean.replace('_', '') == clean_id_no_sep:
                return o.matrix_world.translation.copy(), default_size

    # Pass 1: Prefer MESH or mesh-parent objects with exact stripped name (e.g. Hero_Bordeaux_Bottle -> bordeaux_bottle)
    for prefer_mesh in (True, False):
        for o in bpy.data.objects:
            if _is_non_prop_helper_object(o, allow_zone=prefer_zone):
                continue
            has_mesh = (o.type == 'MESH') or any(c.type == 'MESH' for c in getattr(o, "children_recursive", []))
            if prefer_mesh and not has_mesh:
                continue
            o_clean = o.name.lower().strip()
            o_clean = re.sub(r'^(prop_|hero_prop_|hero_)', '', o_clean)
            if o_clean == clean_id or o_clean.replace('_', '').replace(' ', '') == clean_id_no_sep:
                loc, sz = get_object_world_bounds_info(o)
                if not prefer_zone and not has_mesh and loc.z < 0.15:
                    loc = Vector((loc.x, loc.y, 0.95))
                return loc, sz

    alias_list = _get_prop_aliases(clean_id)
    for alias in alias_list:
        alias_no_sep = alias.lower().replace('_', '').replace(' ', '')
        alias_tokens = _tokenize_prop_words(alias)
        for o in bpy.data.objects:
            if _is_non_prop_helper_object(o, allow_zone=prefer_zone):
                continue
            o_clean = o.name.lower().replace('_', '').replace(' ', '')
            o_tokens = set(_tokenize_prop_words(o.name)) | set(_tokenize_prop_words(o.get("snap_name", "")))
            if (len(alias_no_sep) >= 5 and alias_no_sep in o_clean) or (
                alias_tokens and all(_prop_token_matches(t, o_tokens) for t in alias_tokens)
            ):
                return get_object_world_bounds_info(o)

    words = [w for w in _tokenize_prop_words(clean_id) if len(w) >= 3]
    best_match = None
    best_score = 0.0
    for o in bpy.data.objects:
        if _is_non_prop_helper_object(o, allow_zone=prefer_zone):
            continue
        is_tagged_prop = o.name.lower().startswith(("prop_", "hero_"))
        if not is_tagged_prop:
            curr = o
            for _ in range(4):
                if curr is None:
                    break
                if hasattr(curr, "get") and (
                    curr.get("is_hero_prop") or curr.get("is_movable_prop") or curr.get("prop_id")
                ):
                    is_tagged_prop = True
                    break
                curr = getattr(curr, "parent", None)
        o_tokens = set(_tokenize_prop_words(o.name)) | set(_tokenize_prop_words(o.get("snap_name", "")))
        matched_words = [w for w in words if _prop_token_matches(w, o_tokens)]
        if not matched_words:
            continue
        if not is_tagged_prop:
            non_struct_matched = [w for w in matched_words if w not in _STRUCTURAL_SUBPART_TOKENS]
            if len(non_struct_matched) == 0:
                continue
        score = float(len(matched_words))
        if o.name.lower().startswith("hero_"):
            score += 0.5
        has_mesh = (o.type == 'MESH') or any(c.type == 'MESH' for c in getattr(o, "children_recursive", []))
        if has_mesh:
            score += 0.25
        if score > best_score:
            best_score = score
            best_match = o

    if best_match and best_score > 0:
        loc, sz = get_object_world_bounds_info(best_match)
        has_mesh = (best_match.type == 'MESH') or any(c.type == 'MESH' for c in getattr(best_match, "children_recursive", []))
        if not prefer_zone and not has_mesh and loc.z < 0.15:
            loc = Vector((loc.x, loc.y, 0.95))
        return loc, sz

    return fallback_loc, default_size


def find_prop_or_empty_loc(subject_id, default_loc=None, prefer_zone=False):
    """Finds 3D position of prop or zone empty matching subject_id."""
    center, _ = find_prop_or_empty_bounds(subject_id, default_loc=default_loc, prefer_zone=prefer_zone)
    return center


def _find_earliest_mentioned_3d_prop(shot, props, ignore_incidental_from=False):
    """Scans `shot['visual_details']` for the earliest mentioned sequence prop that exists in the 3D set."""
    vis_low = str((shot or {}).get("visual_details") or "").lower()
    if not vis_low or not props:
        return None
    is_tabletop_shot = any(k in vis_low for k in ("tabletop", "on the table", "across the table", "desk surface"))
    best_pos_idx = None
    best_prop_match = None
    for p_entry in props:
        pid = str(p_entry.get("id") if isinstance(p_entry, dict) else p_entry).strip()
        if not pid:
            continue
        p_loc, p_sz = find_prop_or_empty_bounds(pid, default_loc=None, prefer_zone=False)
        if p_loc is None:
            continue
        if is_tabletop_shot and (float(p_loc.z) - float(p_sz.z) * 0.5) < 0.25:
            continue
        cand_needles = [
            f"${pid.lower()}",
            pid.lower(),
            pid.lower().replace("_", " "),
        ]
        p_prompt = str(p_entry.get("prompt") or "").strip().rstrip(".").lower() if isinstance(p_entry, dict) else ""
        if len(p_prompt) >= 16:
            cand_needles.append(p_prompt[:36])
        hit_indices = []
        for n in cand_needles:
            if not n:
                continue
            start_i = 0
            while True:
                idx = vis_low.find(n, start_i)
                if idx < 0:
                    break
                if ignore_incidental_from and re.search(r"\bfrom(?:\s+the)?\s+$", vis_low[:idx]):
                    start_i = idx + len(n)
                    continue
                hit_indices.append(idx)
                break
        if hit_indices:
            earliest = min(hit_indices)
            if best_pos_idx is None or earliest < best_pos_idx:
                best_pos_idx = earliest
                best_prop_match = (p_loc, p_sz, pid)
    return best_prop_match


def resolve_non_char_shot_target(subj, shot, props, available_zones, scene_center, voice_only_chars=None, char_ids=None):
    """
    Resolves (subj_pos, prop_size, effective_prop_id) for shots whose subject is not a spawned 3D character
    and not a room-wide establishing target (e.g. a 3D prop, an unmodeled held prop, or a voiceover/hands-only character).
    """
    voice_set = {str(c).upper() for c in (voice_only_chars or set())}
    spawned_char_set = {str(c).upper() for c in (char_ids or set())} - voice_set
    all_char_set = voice_set | spawned_char_set
    subj_str = str(subj or "").strip()
    is_spawned_char = bool(subj_str and subj_str.upper() in spawned_char_set)

    # 1. Direct 3D prop match when subject is not a character ID
    if subj_str and subj_str.upper() not in all_char_set:
        direct_loc, direct_sz = find_prop_or_empty_bounds(subj_str, default_loc=None, prefer_zone=False)
        if direct_loc is not None:
            return direct_loc, direct_sz, subj_str

    # 2. Scan shot visual_details for the earliest mentioned sequence prop that exists in the 3D set
    vis_prop_match = _find_earliest_mentioned_3d_prop(shot, props, ignore_incidental_from=is_spawned_char)
    if vis_prop_match is not None:
        return vis_prop_match

    # 3. Resolve from shot blocking_anchor (either a placed prop or an action zone empty)
    anchor = str((shot or {}).get("blocking_anchor") or "").strip()
    anchor_low = anchor.lower()
    if anchor and anchor_low not in ("unknown", "none", "null"):
        z_obj = (available_zones or {}).get(anchor)
        is_zone_anchor = (
            z_obj is not None
            or anchor_low.startswith("zone_")
            or anchor_low.endswith("_zone")
        )
        if not is_zone_anchor and anchor.upper() not in all_char_set:
            a_loc, a_sz = find_prop_or_empty_bounds(anchor, default_loc=None, prefer_zone=False)
            if a_loc is not None:
                return a_loc, a_sz, anchor
        z_loc = z_obj.matrix_world.translation.copy() if z_obj is not None else find_prop_or_empty_loc(anchor, default_loc=None, prefer_zone=True)
        if z_loc is not None:
            facing_deg = float(z_obj.get("facing_deg", 0.0)) if (z_obj is not None and z_obj.get("facing_deg") is not None) else 0.0
            rad = math.radians(facing_deg)
            fwd_xy = Vector((math.sin(rad), math.cos(rad), 0.0))
            probe_xy = z_loc + fwd_xy * 0.65

            surf_obj = None
            surf_name = str(z_obj.get("surface_object") or "").strip() if z_obj is not None else ""
            if surf_name and bpy and hasattr(bpy, "data") and hasattr(bpy.data, "objects"):
                objs = bpy.data.objects
                surf_obj = objs.get(surf_name) if hasattr(objs, "get") else next((o for o in objs if o.name == surf_name), None)

            def _compute_zone_surface_focus():
                if surf_obj is None:
                    return None
                surf_center, surf_size = get_object_world_bounds_info(surf_obj)
                surf_top_z = surf_center.z + surf_size.z * 0.5
                sx_min = surf_center.x - surf_size.x * 0.5
                sx_max = surf_center.x + surf_size.x * 0.5
                sy_min = surf_center.y - surf_size.y * 0.5
                sy_max = surf_center.y + surf_size.y * 0.5
                mx = min(0.18, surf_size.x * 0.25)
                my = min(0.18, surf_size.y * 0.25)

                def _clamp_surf(pt):
                    return Vector((
                        max(sx_min + mx, min(sx_max - mx, pt.x)),
                        max(sy_min + my, min(sy_max - my, pt.y)),
                        surf_top_z + 0.005,
                    ))

                base_pt = _clamp_surf(z_loc + fwd_xy * 0.55)
                if not is_spawned_char:
                    return base_pt, Vector((0.28, 0.28, 0.08)), surf_obj.name

                placed_tabletop_locs = []
                for p_entry in (props or []):
                    pid = str(p_entry.get("id") if isinstance(p_entry, dict) else p_entry).strip()
                    if not pid:
                        continue
                    p_loc, p_sz = find_prop_or_empty_bounds(pid, default_loc=None, prefer_zone=False)
                    if p_loc is not None and (float(p_loc.z) - float(p_sz.z) * 0.5) >= 0.25:
                        placed_tabletop_locs.append(p_loc)

                perp_xy = Vector((-fwd_xy.y, fwd_xy.x, 0.0))
                best_pt = base_pt
                best_clear = -1.0
                for lat in (0.0, -0.18, 0.18):
                    cand = _clamp_surf(base_pt + perp_xy * lat)
                    min_d = min((math.hypot(cand.x - pl.x, cand.y - pl.y) for pl in placed_tabletop_locs), default=99.0)
                    if min_d >= 0.28:
                        best_pt = cand
                        break
                    if min_d > best_clear:
                        best_clear = min_d
                        best_pt = cand
                return best_pt, Vector((0.28, 0.28, 0.08)), surf_obj.name

            if is_spawned_char:
                surf_res = _compute_zone_surface_focus()
                if surf_res is not None:
                    return surf_res

            # If a placed 3D prop sits near this zone's work surface, focus directly on it
            nearest_prop = None
            nearest_dist = 1.35
            for p_entry in (props or []):
                pid = str(p_entry.get("id") if isinstance(p_entry, dict) else p_entry).strip()
                if not pid:
                    continue
                p_loc, p_sz = find_prop_or_empty_bounds(pid, default_loc=None, prefer_zone=False)
                if p_loc is not None:
                    d = math.hypot(p_loc.x - probe_xy.x, p_loc.y - probe_xy.y)
                    if d < nearest_dist:
                        nearest_dist = d
                        nearest_prop = (p_loc, p_sz, pid)
            if nearest_prop is not None:
                return nearest_prop

            surf_res = _compute_zone_surface_focus()
            if surf_res is not None:
                return surf_res

            target_z = max(z_loc.z, 0.88)
            return Vector((probe_xy.x, probe_xy.y, target_z)), Vector((0.30, 0.30, 0.28)), anchor

    # 4. Fallback to first available 3D prop in the set before falling back to scene_center
    for p_entry in (props or []):
        pid = str(p_entry.get("id") if isinstance(p_entry, dict) else p_entry).strip()
        if not pid:
            continue
        p_loc, p_sz = find_prop_or_empty_bounds(pid, default_loc=None, prefer_zone=False)
        if p_loc is not None:
            return p_loc, p_sz, pid

    return scene_center + Vector((0, 0, 0.8)), Vector((0.20, 0.20, 0.25)), subj_str


def get_prop_facing_dir(subject_id, prop_loc=None):
    """
    Returns the horizontal unit forward vector Vector((fx, fy, 0.0)) representing the functional front
    face of a prop (e.g., monitor screen, speakerphone grille, mixing console faders, wall panel),
    or None if no directional metadata or marker orientation is present.
    """
    if not bpy or not subject_id:
        return None
    clean_id = str(subject_id).lower().strip().lstrip("$").strip("{}")
    clean_id = re.sub(r'^(prop_|hero_prop_|hero_)', '', clean_id)
    clean_id_no_sep = clean_id.replace('_', '').replace(' ', '')
    if not clean_id:
        return None

    axis_map = {
        "-Y": Vector((0.0, -1.0, 0.0)),
        "+Y": Vector((0.0, 1.0, 0.0)),
        "Y": Vector((0.0, 1.0, 0.0)),
        "-X": Vector((-1.0, 0.0, 0.0)),
        "+X": Vector((1.0, 0.0, 0.0)),
        "X": Vector((1.0, 0.0, 0.0)),
    }

    matched_obj = None
    marker_obj = None
    for o in getattr(bpy.data, "objects", []):
        if _is_non_prop_helper_object(o, allow_zone=False):
            continue
        base_name = re.sub(r'\.\d+$', '', o.name.lower().strip())
        base_name = re.sub(r'^(prop_|hero_prop_|hero_)', '', base_name)
        base_no_sep = base_name.replace('_', '').replace(' ', '')
        snap_clean = str(o.get("snap_name", "")).lower().strip()
        snap_clean = re.sub(r'^(prop_|hero_prop_|hero_)', '', snap_clean)
        is_match = (
            base_name == clean_id
            or base_no_sep == clean_id_no_sep
            or snap_clean == clean_id
            or snap_clean.replace('_', '') == clean_id_no_sep
        )
        if not is_match:
            continue
        if o.type == 'EMPTY' and (o.get("is_hero_prop") or o.get("facing_deg") is not None):
            marker_obj = o
        has_mesh = (o.type == 'MESH') or any(c.type == 'MESH' for c in getattr(o, "children_recursive", []))
        if has_mesh and matched_obj is None:
            matched_obj = o
        elif matched_obj is None:
            matched_obj = o

    fwd = None
    # 1. Explicit front_axis / directional metadata on prop object or its hierarchy
    if matched_obj is not None:
        check_objs = [matched_obj] + list(getattr(matched_obj, "children_recursive", []))
        if matched_obj.parent is not None:
            check_objs.append(matched_obj.parent)
        for co in check_objs:
            fa = str(co.get("front_axis") or "").strip().upper()
            if fa in axis_map:
                w_vec = co.matrix_world.to_3x3() @ axis_map[fa]
                horiz = Vector((w_vec.x, w_vec.y, 0.0))
                if horiz.length > 0.05:
                    fwd = horiz.normalized()
                    break

    # 2. Hero prop marker facing_deg (0=+Y North, 90=+X East, 180=-Y South, 270=-X West)
    if fwd is None:
        deg_val = None
        if marker_obj is not None and marker_obj.get("facing_deg") is not None:
            deg_val = float(marker_obj.get("facing_deg"))
        elif matched_obj is not None and matched_obj.get("facing_deg") is not None:
            deg_val = float(matched_obj.get("facing_deg"))
        if deg_val is not None:
            rad = math.radians(deg_val)
            marker_fwd = Vector((math.sin(rad), math.cos(rad), 0.0))
            if marker_fwd.length > 0.05:
                marker_fwd.normalize()
                fwd = marker_fwd
                if matched_obj is not None:
                    w_south = matched_obj.matrix_world.to_3x3() @ Vector((0.0, -1.0, 0.0))
                    obj_fwd = Vector((w_south.x, w_south.y, 0.0))
                    if obj_fwd.length > 0.05:
                        obj_fwd.normalize()
                        if obj_fwd.dot(marker_fwd) > 0.65:
                            fwd = obj_fwd

    if fwd is not None and prop_loc is not None:
        test_pt = prop_loc + fwd * 0.85
        if abs(test_pt.x) > 3.15 or abs(test_pt.y) > 3.55:
            to_center = Vector((-prop_loc.x, -prop_loc.y, 0.0))
            if to_center.length > 0.1:
                fwd = to_center.normalized()

    return fwd


def discover_directional_monitors():
    """Discovers directional monitors/screens in the scene so cameras never frame their rear housings."""
    monitors = []
    if not bpy:
        return monitors
    monitor_keywords = ("monitor", "spectrum", "analyzer", "screen", "display", "television", "tv")
    for o in getattr(bpy.data, "objects", []):
        if o.type in ('CAMERA', 'LIGHT'):
            continue
        name_low = o.name.lower()
        asset_low = str(o.get("asset_file") or "").lower()
        is_dir_mon = (
            bool(o.get("directional"))
            or o.get("front_axis") is not None
        ) and any(k in name_low or k in asset_low for k in monitor_keywords)
        if not is_dir_mon:
            continue
        center, size = get_object_world_bounds_info(o)
        fwd = get_prop_facing_dir(o.name, center) or Vector((0.0, -1.0, 0.0))
        corners = []
        mesh_list = [c for c in getattr(o, "children_recursive", []) if c.type == 'MESH' and getattr(c, "bound_box", None)]
        if o.type == 'MESH' and getattr(o, "bound_box", None):
            mesh_list = [o] + mesh_list
        for m in mesh_list:
            corners.extend([m.matrix_world @ Vector(c) for c in m.bound_box])
        monitors.append({
            "name": o.name,
            "center": center,
            "size": size,
            "fwd": fwd,
            "corners": corners,
        })
    return monitors


def compass_to_yaw(facing_str, default_yaw=0.0):
    """Converts compass direction string to Blender Z-rotation yaw degrees (0=+Y/North, 90=-X/West, 180=-Y/South, 270=+X/East)."""
    if facing_str is None:
        return default_yaw
    if isinstance(facing_str, (int, float)):
        return float(facing_str)
    s = str(facing_str).strip().lower()
    compass = {
        "north": 0.0,
        "west": 90.0,
        "south": 180.0,
        "east": 270.0,
        "northwest": 45.0,
        "north_west": 45.0,
        "southwest": 135.0,
        "south_west": 135.0,
        "southeast": 225.0,
        "south_east": 225.0,
        "northeast": 315.0,
        "north_east": 315.0,
    }
    return compass.get(s, default_yaw)


def facing_deg_to_actor_yaw(facing_deg):
    """Converts ActionZone compass bearing (0=+Y North, 90=+X East, 180=-Y South, 270=-X West)
    to Blender actor Z-rotation yaw degrees (0=+Y North, 90=-X West, 180=-Y South, 270=+X East)."""
    return (-float(facing_deg)) % 360.0


def zone_facing_to_actor_yaw(zone_obj, default_yaw=0.0):
    """Resolves Blender actor Z-rotation yaw from an ActionZone object.
    `facing_deg` uses clockwise compass bearing (90=+X East); `yaw_deg` is already Blender CCW."""
    if zone_obj is not None and hasattr(zone_obj, "get"):
        if zone_obj.get("facing_deg") is not None:
            return facing_deg_to_actor_yaw(zone_obj.get("facing_deg"))
        if zone_obj.get("yaw_deg") is not None:
            return float(zone_obj.get("yaw_deg")) % 360.0
    return float(default_yaw)


def resolve_zone_explicit_yaw(
    b_actor,
    zone_name,
    zone_default_yaw,
    override_zone=None,
    posture=None,
    zone_has_chair=False,
    zone_has_explicit_facing=False,
):
    """Returns explicit facing yaw for zone_name, keeping seated actors aligned to 3D chair orientation."""
    if str(posture or "").strip().lower() == "sitting" and (zone_has_chair or zone_has_explicit_facing):
        return float(zone_default_yaw)
    if isinstance(b_actor, dict):
        b_zone = str(b_actor.get("zone") or "").strip().strip("{}").lower()
        q_zone = str(zone_name or "").strip().strip("{}").lower()
        if override_zone is None or (b_zone and b_zone == q_zone):
            return compass_to_yaw(b_actor.get("facing"), zone_default_yaw)
    return float(zone_default_yaw)


def resolve_standing_floor_z(zone_z, zone_obj=None):
    """Preserves raised stage/platform floor Z while zeroing seated-chair seat_pan_z hints."""
    z = float(zone_z or 0.0)
    if z <= 0.02:
        return 0.0
    if zone_obj is not None:
        is_seated_zone = bool(zone_obj.get("chair_object")) or (zone_obj.get("seat_pan_z") is not None)
        if is_seated_zone and z < 0.65:
            seat_hint = float(zone_obj.get("seat_pan_z") or 0.48)
            if abs(z - seat_hint) < 0.14:
                return 0.0
    return z


_LYING_FURNITURE_TOKENS = frozenset((
    "bed", "mattress", "couch", "sofa", "gurney", "cot",
    "daybed", "futon", "lounger", "bench", "chaise", "stretcher",
))
_LYING_SURFACE_CHILD_TOKENS = frozenset(("mattress", "cushion", "seat", "pad", "bed_top"))
_LYING_SURFACE_EXCLUDE_TOKENS = frozenset(("headboard", "footboard", "pillow", "frame", "post", "back", "backrest"))


def resolve_lying_surface_z(zone_loc, zone_obj=None, obstacle_boxes=None, floor_z=0.0):
    """Returns mattress/cushion top Z when lying on bed/couch furniture, else floor_z."""
    zx, zy, zz = _to_xyz(zone_loc)

    def _has_lying_token(val):
        if not val:
            return False
        if isinstance(val, (list, tuple, set)):
            return any(_has_lying_token(item) for item in val)
        return bool(set(_tokenize_object_name(val)) & _LYING_FURNITURE_TOKENS)

    zone_is_lying_furniture = False
    if zone_obj is not None:
        zone_name = getattr(zone_obj, "name", "")
        if (
            _has_lying_token(zone_name)
            or _has_lying_token(zone_obj.get("chair_object"))
            or _has_lying_token(zone_obj.get("surface_object"))
            or _has_lying_token(zone_obj.get("archetype_tags"))
        ):
            zone_is_lying_furniture = True

    matched_box = None
    best_dist = float("inf")
    for box in (obstacle_boxes or []):
        if not isinstance(box, dict):
            continue
        if not _has_lying_token(box.get("name")):
            continue
        dx_d = max(float(box["x_min"]) - zx, 0.0, zx - float(box["x_max"]))
        dy_d = max(float(box["y_min"]) - zy, 0.0, zy - float(box["y_max"]))
        dist = math.hypot(dx_d, dy_d)
        if dist <= 0.65 and dist < best_dist:
            best_dist = dist
            matched_box = box

    if not zone_is_lying_furniture and matched_box is None:
        return float(floor_z)

    # 1. Explicit custom prop on zone_obj
    if zone_obj is not None:
        for prop_key in ("mattress_z", "seat_pan_z", "surface_top_z"):
            raw_v = zone_obj.get(prop_key)
            if raw_v is not None:
                val = float(raw_v)
                if 0.25 <= val <= 1.05:
                    return val

    # 2. Child mattress/cushion mesh max world Z on matched obstacle object (excluding headboards/backrests)
    box_obj = matched_box.get("obj") if matched_box is not None else None
    if box_obj is not None and Vector is not None:
        child_nodes = [box_obj] + list(getattr(box_obj, "children_recursive", []))
        mattress_z_max = -1e9
        found_mattress = False
        for node in child_nodes:
            if getattr(node, "type", None) != "MESH":
                continue
            ntoks = set(_tokenize_object_name(getattr(node, "name", "")))
            if ntoks & _LYING_SURFACE_EXCLUDE_TOKENS:
                continue
            if not (ntoks & _LYING_SURFACE_CHILD_TOKENS) and "bed_top" not in str(getattr(node, "name", "")).lower():
                continue
            bbox = getattr(node, "bound_box", None)
            if bbox:
                for corner in bbox:
                    wz = float((node.matrix_world @ Vector(corner)).z)
                    if wz > mattress_z_max:
                        mattress_z_max = wz
                    found_mattress = True
        if found_mattress and 0.25 <= mattress_z_max <= 1.00:
            return float(mattress_z_max)

    # 3. Explicit custom prop on matched box["obj"]
    if box_obj is not None:
        for prop_key in ("mattress_z", "seat_pan_z", "surface_top_z"):
            raw_v = box_obj.get(prop_key)
            if raw_v is not None:
                val = float(raw_v)
                if 0.25 <= val <= 1.05:
                    return val

    # 4. Matched obstacle box z_max only when <= 0.85m (reject tall headboards/backrests)
    if matched_box is not None:
        b_zmax = float(matched_box.get("z_max", -1.0))
        if 0.25 <= b_zmax <= 0.85:
            return b_zmax

    # 5. zone_loc.z if plausible mattress/cushion height
    if 0.25 <= zz <= 1.05:
        return float(zz)

    # 6. Blender seat-height helper or fallback 0.52m
    if bpy:
        hz = float(get_seat_height_for_zone(zone_loc, default_seat_z=0.52, zone_obj=zone_obj))
        return max(0.25, min(0.90, hz))
    return 0.52


def resolve_walk_waypoint_z(px, py, origin_z, dest_z, frac, scene_obj=None):
    """Computes floor/stage elevation at walk waypoint (px, py), raycasting downward in Blender or interpolating."""
    oz = float(origin_z or 0.0)
    dz = float(dest_z or 0.0)
    if abs(dz - oz) <= 0.03:
        return dz
    if bpy and Vector is not None and scene_obj is not None:
        try:
            depsgraph = bpy.context.evaluated_depsgraph_get()
            top_z = max(oz, dz)
            bot_z = min(oz, dz)
            ray_start = Vector((float(px), float(py), top_z + 0.12))
            hit, hit_loc, _n, _i, hit_obj, _m = scene_obj.ray_cast(
                depsgraph, ray_start, Vector((0.0, 0.0, -1.0)), distance=(top_z - bot_z) + 0.30
            )
            if (
                hit
                and hit_obj is not None
                and not hit_obj.name.startswith("Char_")
                and "Human" not in hit_obj.name
                and (bot_z - 0.03) <= hit_loc.z <= (top_z + 0.04)
            ):
                return float(hit_loc.z)
        except Exception:
            pass
    t = max(0.0, min(1.0, float(frac or 0.0)))
    return oz + (dz - oz) * t


def _to_xyz(val, default=(0.0, 0.0, 0.0)):
    if val is None:
        return default
    if hasattr(val, "x"):
        return (float(val.x), float(val.y), float(val.z))
    return (float(val[0]), float(val[1]), float(val[2]))


def _wrap_pos(xyz):
    return Vector(xyz) if Vector is not None else tuple(float(v) for v in xyz)


def compute_contextual_insert_camera(
    target_pos,
    prop_size=None,
    prop_to_room=None,
    shot_type="INSERT",
    shot_index=0,
    room_bounds=None,
):
    """Computes an elevated 3/4 contextual camera pose for prop INSERT/CU/ECU shots with breathing room."""
    tx, ty, tz = _to_xyz(target_pos)
    sx, sy, sz = _to_xyz(prop_size, default=(0.25, 0.25, 0.25))
    sx = max(0.04, abs(sx))
    sy = max(0.04, abs(sy))
    sz = max(0.04, abs(sz))

    fx, fy, _ = _to_xyz(prop_to_room, default=(0.0, -1.0, 0.0))
    f_len = math.hypot(fx, fy)
    if f_len < 1e-4:
        fx, fy = (0.0, -1.0)
    else:
        fx, fy = (fx / f_len, fy / f_len)

    # Rotate off dead-on axis by +-26 deg so flat-sided boxes/props read in 3/4 perspective with top + two faces
    ang_rad = math.radians(26.0 if (int(shot_index or 0) % 2 == 0) else -26.0)
    ca, sa = math.cos(ang_rad), math.sin(ang_rad)
    vx = fx * ca - fy * sa
    vy = fx * sa + fy * ca

    stype_u = str(shot_type or "INSERT").upper()
    max_dim = max(sx, sy, sz)
    if stype_u == "ECU":
        lens = 65.0
        target_v_cov = 0.56
        target_h_cov = 0.62
    elif stype_u == "CU":
        lens = 65.0 if max_dim < 0.14 else 50.0
        target_v_cov = 0.48
        target_h_cov = 0.54
    else:
        lens = 65.0 if max_dim < 0.14 else 50.0
        target_v_cov = 0.42
        target_h_cov = 0.48

    is_flat_surface_prop = (sz <= 0.35 and sz < max_dim * 0.65)
    is_tabletop = is_flat_surface_prop or ((tz <= 1.35) and (sz <= 0.65))
    pitch_rad = math.radians(36.0 if is_flat_surface_prop else (30.0 if is_tabletop else 12.0))
    dir_xy_scale = math.cos(pitch_rad)
    dir_z = math.sin(pitch_rad)

    app_h = sz * math.cos(pitch_rad) + max(sx, sy) * math.sin(pitch_rad) * 0.85
    app_w = max(sx, sy) * 0.92 + min(sx, sy) * 0.35
    req_dist_v = (app_h / target_v_cov) * (lens / 20.25)
    req_dist_h = (app_w / target_h_cov) * (lens / 36.0)
    min_dist = 0.58 if max_dim < 0.14 else 0.90
    cam_dist = max(min_dist, req_dist_v, req_dist_h)

    cx = tx + vx * dir_xy_scale * cam_dist
    cy = ty + vy * dir_xy_scale * cam_dist
    cz = tz + dir_z * cam_dist

    if room_bounds is not None:
        min_rx, max_rx, min_ry, max_ry = room_bounds
        cx = max(min_rx + 0.15, min(max_rx - 0.15, cx))
        cy = max(min_ry + 0.15, min(max_ry - 0.15, cy))
    cz = max(0.55, min(2.75, cz))

    return _wrap_pos((cx, cy, cz)), _wrap_pos((tx, ty, tz)), float(lens)


def generate_aisle_and_hemisphere_candidates(
    subj_eye,
    subj_fwd=None,
    stype="MS",
    dist_pref=None,
    cam_z=1.55,
    room_bounds=None,
    is_multi_target=False,
    extra_eyes=None,
):
    """Generates interior candidate camera positions along open aisles and subject front hemispheres."""
    rx_min, rx_max, ry_min, ry_max = room_bounds if room_bounds else (-3.6, 3.6, -3.6, 3.6)
    x_lo, x_hi = rx_min + 0.24, rx_max - 0.24
    y_lo, y_hi = ry_min + 0.24, ry_max - 0.24
    z_clamped = max(0.85, min(2.25, float(cam_z)))

    candidates = []
    seen = []

    def _add(cx, cy, cz, score):
        ccx = max(x_lo, min(x_hi, float(cx)))
        ccy = max(y_lo, min(y_hi, float(cy)))
        ccz = max(0.85, min(2.25, float(cz)))
        for ox, oy, _oz, _sc in seen:
            if math.hypot(ccx - ox, ccy - oy) < 0.18 and abs(ccz - _oz) < 0.25:
                return
        entry = (ccx, ccy, ccz, float(score))
        seen.append(entry)
        candidates.append(entry)

    sx, sy, _sz = _to_xyz(subj_eye)
    fx, fy, _fz = _to_xyz(subj_fwd, default=(0.0, -1.0, 0.0))
    flen = math.hypot(fx, fy)
    fx, fy = (fx / flen, fy / flen) if flen > 1e-4 else (0.0, -1.0)

    if is_multi_target:
        anchors = [_to_xyz(subj_eye)] + [_to_xyz(p) for p in (extra_eyes or [])]
        dirs = ((0.0, -1.0), (0.0, 1.0), (-1.0, 0.0), (1.0, 0.0), (-0.707, -0.707), (0.707, -0.707), (-0.707, 0.707), (0.707, 0.707))
        for ax, ay, _az in anchors:
            for d_idx, d in enumerate((2.6, 3.2, 4.0, 2.0, 4.8)):
                for dx, dy in dirs:
                    _add(ax + dx * d, ay + dy * d, z_clamped, abs(d - 3.2) + d_idx * 0.05)
        x_mid = 0.5 * (rx_min + rx_max)
        y_mid = 0.5 * (ry_min + ry_max)
        gx_vals = sorted({x_lo + 0.40, 0.5 * (x_lo + x_mid), x_mid, 0.5 * (x_mid + x_hi), x_hi - 0.40})
        gy_vals = sorted({y_lo + 0.45, 0.5 * (y_lo + y_mid), y_mid, 0.5 * (y_mid + y_hi), y_hi - 0.55})
        for gx in gx_vals:
            for gy in gy_vals:
                _add(gx, gy, z_clamped, 1.5)
        return candidates

    stype_u = str(stype or "MS").upper()
    if stype_u in ("WS", "WIDE", "EWS", "MWS"):
        dists = (2.6, 2.2, 3.1, 1.85, 3.6)
        base_d = float(dist_pref or 2.6)
    elif stype_u == "MS":
        dists = (1.9, 1.6, 2.3, 1.35, 2.7)
        base_d = float(dist_pref or 1.9)
    elif stype_u == "MCU":
        dists = (1.45, 1.25, 1.70, 1.05, 1.95)
        base_d = float(dist_pref or 1.55)
    else:
        dists = (1.05, 1.25, 0.90, 1.50, 1.75)
        base_d = float(dist_pref or 1.20)

    # First include pure cardinal aisle corridor offsets matching the actor's front hemisphere
    for ax_dx, ax_dy in ((0.0, -1.0), (0.0, 1.0), (-1.0, 0.0), (1.0, 0.0)):
        dot_f = ax_dx * fx + ax_dy * fy
        if dot_f >= 0.15:
            for d in dists:
                _add(sx + ax_dx * d, sy + ax_dy * d, z_clamped, abs(d - base_d) + abs(dot_f - 0.78) * 1.4)

    # Then sweep azimuths around subj_fwd in front hemisphere
    for deg_off in (0.0, -18.0, 18.0, -32.0, 32.0, -48.0, 48.0, -62.0, 62.0, -75.0, 75.0):
        rad = math.radians(deg_off)
        ca, sa = math.cos(rad), math.sin(rad)
        vx = fx * ca - fy * sa
        vy = fx * sa + fy * ca
        dot_f = vx * fx + vy * fy
        angle_pen = abs(dot_f - 0.78) * 1.6
        for d in dists:
            _add(sx + vx * d, sy + vy * d, z_clamped, abs(d - base_d) + angle_pen)

    return candidates


def resolve_walk_origin_beat(beat_name, prev_beat_name, orig_z, start_z, is_direct_zone_jump):
    """Returns the beat whose actor state governs the start of a walk transition."""
    if is_direct_zone_jump or not prev_beat_name:
        return beat_name
    oz = str(orig_z or "").strip().strip("{}").lower()
    sz = str(start_z or "").strip().strip("{}").lower()
    if oz and sz and oz == sz:
        return prev_beat_name
    return beat_name


def resolve_transition_start_zone(b_actor, origin_actor, end_z, is_absent_start=False):
    """Resolve origin zone for a beat-transition shot (`beat_name -> target_beat_name`).

    When NSS omits an explicit `from_zone -> to_zone` arrow, continuity_state.json stores
    `start_zone == zone` (the destination zone). For actors already present in the origin beat,
    prefer `origin_actor["zone"]` whenever `b_actor["start_zone"]` is empty or echoes `end_z`.
    For actors arriving in the target beat (`is_absent_start=True`), stay at
    `b_actor["start_zone"] or end_z` so they never inherit an unrelated zone from another scene.
    """
    raw_sz = str((b_actor or {}).get("start_zone") or "").strip()
    end_clean = str(end_z or "").strip()
    if is_absent_start:
        return raw_sz or end_clean
    orig_z = str((origin_actor or {}).get("zone") or "").strip()
    if raw_sz and (not end_clean or raw_sz.lower() != end_clean.lower()):
        return raw_sz
    return orig_z or raw_sz


def compute_safe_headroom_z_drop(
    base_z_drop,
    cam_to_eye_dist,
    lens_mm,
    sensor_width_mm=36.0,
    aspect=16.0 / 9.0,
    max_eye_ndc_offset=0.22,
):
    """Clamp vertical look-at drop below eye level so close subjects keep upper-third headroom.

    max_eye_ndc_offset=0.22 keeps eyes at or below ndc.y <= 0.72 even when a walking or rising
    character moves close to a fixed-tripod panning camera.
    """
    dist = max(0.25, float(cam_to_eye_dist))
    lens = max(12.0, float(lens_mm or 35.0))
    sensor_h = float(sensor_width_mm) / float(aspect)
    frame_h_m = 2.0 * dist * (sensor_h * 0.5 / lens)
    max_drop = max(0.02, frame_h_m * float(max_eye_ndc_offset))
    return min(float(base_z_drop), max_drop)


def resolve_actor_overlap_xy(
    mover_xy,
    other_xys,
    anchor_xy,
    furniture_obstacles,
    posture="standing",
    room_bounds=None,
    min_sep=0.55,
    max_anchor_dist=1.25,
):
    """Find nearest collision-free XY coordinate keeping mover >= min_sep from other actors.

    Tests 16 radial angles across progressive radii plus direct push-away vectors from the
    closest overlapping actor. Enforces room_bounds (0.15m margin), zero furniture collisions,
    and distance <= max_anchor_dist from anchor_xy (retrying once with 1.32m if none fit).
    """
    mx, my = float(mover_xy[0]), float(mover_xy[1])
    others = [(float(ox), float(oy)) for ox, oy in (other_xys or ())]
    if not others:
        return (mx, my)
    if all(math.hypot(mx - ox, my - oy) >= min_sep for ox, oy in others):
        return (mx, my)

    cand_pts = []
    for radius in (0.18, 0.30, 0.45, 0.58, 0.72, 0.90, 1.10):
        for k in range(16):
            ang = math.radians(k * 22.5)
            cand_pts.append((mx + radius * math.cos(ang), my + radius * math.sin(ang)))

    closest_ox, closest_oy = min(others, key=lambda p: math.hypot(mx - p[0], my - p[1]))
    dx, dy = mx - closest_ox, my - closest_oy
    d_len = math.hypot(dx, dy)
    ux, uy = (dx / d_len, dy / d_len) if d_len > 1e-4 else (1.0, 0.0)
    for radius in (0.58, 0.72, 0.90):
        cand_pts.append((closest_ox + radius * ux, closest_oy + radius * uy))

    anchor_limits = (max_anchor_dist, 1.32) if (anchor_xy is not None and max_anchor_dist < 1.32) else (max_anchor_dist,)
    margin = 0.15
    for limit_dist in anchor_limits:
        best_pt = None
        best_disp = None
        for cx, cy in cand_pts:
            if room_bounds is not None:
                rx_min, rx_max, ry_min, ry_max = room_bounds
                if not (rx_min + margin <= cx <= rx_max - margin and ry_min + margin <= cy <= ry_max - margin):
                    continue
            if anchor_xy is not None and math.hypot(cx - float(anchor_xy[0]), cy - float(anchor_xy[1])) > limit_dist:
                continue
            if any(math.hypot(cx - ox, cy - oy) < min_sep for ox, oy in others):
                continue
            if find_furniture_collisions(cx, cy, furniture_obstacles or (), posture=posture):
                continue
            disp = math.hypot(cx - mx, cy - my)
            if best_disp is None or disp < best_disp:
                best_disp = disp
                best_pt = (cx, cy)
        if best_pt is not None:
            return best_pt
    return None


def resolve_beat_axis_partner_target(cid, beat_name, beat_states_by_id, beat_order=None):
    """Resolves ('prop'|'zone', clean_name) from the beat's (or most recent prior beat's) axis_of_action."""
    if not beat_states_by_id or not beat_name:
        return None, None
    axis_info = (beat_states_by_id.get(beat_name) or {}).get("axis_of_action")
    if not axis_info and beat_order:
        try:
            idx_b = list(beat_order).index(beat_name)
        except ValueError:
            idx_b = -1
        for prev_b in reversed(list(beat_order)[:idx_b] if idx_b > 0 else []):
            cand = (beat_states_by_id.get(prev_b) or {}).get("axis_of_action")
            if cand:
                axis_info = cand
                break
    if not isinstance(axis_info, dict):
        return None, None
    cid_u = str(cid or "").strip().strip("{}").lstrip("@").upper()
    raw_a = str(axis_info.get("actor_a") or "").strip()
    raw_b = str(axis_info.get("actor_b") or "").strip()
    clean_a_u = raw_a.strip("{}").lstrip("@$").upper()
    clean_b_u = raw_b.strip("{}").lstrip("@$").upper()
    counterpart = raw_b if clean_a_u == cid_u else (raw_a if clean_b_u == cid_u else raw_b)
    counterpart = str(counterpart or "").strip()
    if not counterpart:
        return None, None
    if counterpart.startswith("$"):
        return "prop", counterpart.lstrip("$").strip()
    c_low = counterpart.strip("{}").strip().lower()
    if (counterpart.startswith("{") and counterpart.endswith("}")) or c_low.startswith("zone_") or c_low.endswith("_zone"):
        return "zone", counterpart.strip("{}").strip()
    return None, None


SEATED_TABLE_CLEARANCE_M = 0.38


def clamp_pullback_for_rear_clearance(desired_pullback, rear_hit_dist_m, chair_rear_extent_m=0.32, safety_margin_m=0.05):
    """Clamps seated chair pullback along -fwd_xy so the chair backrest never penetrates walls/shelves behind it."""
    desired = max(0.0, float(desired_pullback or 0.0))
    if rear_hit_dist_m is None:
        return desired
    max_safe = max(0.0, float(rear_hit_dist_m) - float(chair_rear_extent_m) - float(safety_margin_m))
    return min(desired, max_safe)


def compute_seated_table_pullback(seat_loc, yaw_deg, clearance_m=SEATED_TABLE_CLEARANCE_M, zone_obj=None):
    """Computes a horizontal pullback offset vector (along -fwd_xy) when a seated position is tucked
    too close to or underneath a table, counter, island, or desk surface in front of the seat."""
    if not bpy or seat_loc is None:
        return Vector((0.0, 0.0, 0.0))

    rad = math.radians(float(yaw_deg or 0.0))
    fwd_xy = Vector((-math.sin(rad), math.cos(rad), 0.0))
    right_xy = Vector((math.cos(rad), math.sin(rad), 0.0))

    explicit_surface_meshes = set()
    if zone_obj is not None:
        surf_name = zone_obj.get("surface_object")
        if surf_name and hasattr(bpy.data, "objects"):
            surf_root = bpy.data.objects.get(str(surf_name))
            if surf_root is not None:
                for node in [surf_root] + list(getattr(surf_root, "children_recursive", [])):
                    if getattr(node, "type", None) == "MESH":
                        explicit_surface_meshes.add(node)

    exclude_keywords = (
        "char_", "human", "armature", "bone_shape", "cam_", "camera", "light",
        "wall", "floor", "ceiling", "baseboard", "crown", "molding", "wainscot",
        "window", "door", "sill", "lintel", "rug", "carpet", "mat", "curtain",
        "blind", "radiator", "outlet", "switch", "vent", "stool", "chair",
        "seat", "sofa", "couch", "armchair", "recliner", "ottoman",
        "bed", "mattress", "headboard",
    )
    exclude_colls = ("01_shell", "03_lighting", "05_camera", "06_markers", "07_exterior", "_prototypes")

    max_pullback = 0.0
    for obj in getattr(bpy.data, "objects", []):
        if getattr(obj, "type", None) != "MESH" or getattr(obj, "hide_render", False):
            continue
        bbox = getattr(obj, "bound_box", None)
        if not bbox:
            continue
        is_explicit_surface = obj in explicit_surface_meshes
        if not is_explicit_surface:
            colls = [c.name.lower() for c in getattr(obj, "users_collection", [])]
            if any(any(ec in cn for ec in exclude_colls) for cn in colls):
                continue

            name_chain = [obj.name.lower(), str(obj.get("asset_file") or "").lower()]
            p_cur = getattr(obj, "parent", None)
            while p_cur is not None:
                name_chain.append(p_cur.name.lower())
                name_chain.append(str(p_cur.get("asset_file") or "").lower())
                p_cur = getattr(p_cur, "parent", None)
            if any(any(kw in nm for kw in exclude_keywords) for nm in name_chain if nm):
                continue

        w_corners = [obj.matrix_world @ Vector(c) for c in bbox]
        xs = [v.x for v in w_corners]
        ys = [v.y for v in w_corners]
        zs = [v.z for v in w_corners]
        z_max = max(zs)
        dx = max(xs) - min(xs)
        dy = max(ys) - min(ys)

        min_depth = 0.30 if is_explicit_surface else 0.40
        if not (0.62 <= z_max <= 1.15 and max(dx, dy) >= 0.60 and min(dx, dy) >= min_depth):
            continue

        along_fwd = [(v.x - seat_loc.x) * fwd_xy.x + (v.y - seat_loc.y) * fwd_xy.y for v in w_corners]
        along_lat = [(v.x - seat_loc.x) * right_xy.x + (v.y - seat_loc.y) * right_xy.y for v in w_corners]
        min_fwd, max_fwd = min(along_fwd), max(along_fwd)
        min_lat, max_lat = min(along_lat), max(along_lat)

        if min_lat <= 0.25 and max_lat >= -0.25 and max_fwd > 0.20 and -0.45 <= min_fwd < 0.25:
            needed = max(0.0, float(clearance_m) - min_fwd)
            if needed > max_pullback:
                max_pullback = needed

    if max_pullback <= 1e-4:
        return Vector((0.0, 0.0, 0.0))

    # Clamp pullback against walls, shelving, or rear furniture behind the chair
    back_dir = Vector((-fwd_xy.x, -fwd_xy.y, 0.0))
    scene_pb = getattr(getattr(bpy, "context", None), "scene", None)
    if scene_pb is not None and back_dir.length > 0.1:
        try:
            deps_pb = bpy.context.evaluated_depsgraph_get()
            chair_root = find_chair_for_zone(seat_loc, zone_obj=zone_obj)
            chair_names = set()
            chair_rear_extent = 0.32
            if chair_root is not None:
                chair_nodes = [chair_root] + list(getattr(chair_root, "children_recursive", []))
                chair_names = {n.name for n in chair_nodes}
                extents = []
                for cn in chair_nodes:
                    if getattr(cn, "type", None) != "MESH" or not getattr(cn, "bound_box", None):
                        continue
                    for c_pt in cn.bound_box:
                        wc = cn.matrix_world @ Vector(c_pt)
                        extents.append((wc.x - seat_loc.x) * back_dir.x + (wc.y - seat_loc.y) * back_dir.y)
                if extents:
                    chair_rear_extent = max(0.20, min(0.55, max(extents)))

            min_rear_hit = None
            max_cast = chair_rear_extent + max_pullback + 0.35
            for rz in (0.45, 0.85, 1.15):
                for lat in (0.0, -0.22, 0.22):
                    traveled = 0.04
                    origin = Vector((
                        seat_loc.x + right_xy.x * lat + back_dir.x * traveled,
                        seat_loc.y + right_xy.y * lat + back_dir.y * traveled,
                        rz,
                    ))
                    for _step in range(5):
                        rem = max_cast - traveled
                        if rem <= 0.05:
                            break
                        hit, hit_loc, _n, _i, hit_obj, _m = scene_pb.ray_cast(
                            deps_pb, origin, back_dir, distance=rem
                        )
                        if not hit or hit_obj is None:
                            break
                        step_d = (hit_loc - origin).length
                        traveled += step_d
                        hname = hit_obj.name
                        ignore = (
                            getattr(hit_obj, "hide_render", False)
                            or hname in chair_names
                            or hname.startswith("Char_")
                            or "Human" in hname
                            or hit_obj in explicit_surface_meshes
                            or bool(hit_obj.get("is_action_zone"))
                        )
                        if not ignore:
                            if min_rear_hit is None or traveled < min_rear_hit:
                                min_rear_hit = traveled
                            break
                        traveled += 0.02
                        origin = Vector((
                            seat_loc.x + right_xy.x * lat + back_dir.x * traveled,
                            seat_loc.y + right_xy.y * lat + back_dir.y * traveled,
                            rz,
                        ))

            if min_rear_hit is not None:
                max_pullback = clamp_pullback_for_rear_clearance(
                    max_pullback, min_rear_hit, chair_rear_extent_m=chair_rear_extent, safety_margin_m=0.05
                )
        except Exception:
            pass

    if max_pullback <= 1e-4:
        return Vector((0.0, 0.0, 0.0))
    return Vector((-fwd_xy.x * max_pullback, -fwd_xy.y * max_pullback, 0.0))


def _iter_chair_roots():
    """Yields (root, rest_x, rest_y) for every movable chair/stool root object in the scene."""
    if not bpy:
        return

    chair_keywords = ("stool", "chair", "seat")
    exclude_keywords = (
        "zone", "marker", "camera", "cam_", "light", "char_", "human", "armature",
        "wall", "floor", "ceiling", "chairrail", "molding", "cabinet",
    )
    container_names = ("04_furniture", "furniture", "scene", "collection", "master_set")

    seen_roots = set()

    for obj in getattr(bpy.data, "objects", []):
        root = obj
        while getattr(root, "parent", None) is not None and not any(
            cn in root.parent.name.lower() for cn in container_names
        ):
            root = root.parent
        if root.name in seen_roots:
            continue
        seen_roots.add(root.name)

        if any(c.name == "_Prototypes" for c in getattr(root, "users_collection", [])):
            continue
        if root.get("is_action_zone") or root.get("is_hero_prop") or root.get("is_neutral_actor"):
            continue

        all_nodes = [root] + list(getattr(root, "children_recursive", []))
        meshes = [n for n in all_nodes if getattr(n, "type", None) == "MESH"]
        if not meshes:
            continue

        texts = [root.name.lower(), str(root.get("asset_file") or "").lower()] + [n.name.lower() for n in all_nodes]
        if any(any(ek in t for ek in exclude_keywords) for t in texts if t):
            continue
        if not any(any(ck in t for ck in chair_keywords) for t in texts if t):
            continue

        rest_xyz = root.get("rest_location_xyz")
        if rest_xyz is not None and len(rest_xyz) >= 3:
            rx, ry = float(rest_xyz[0]), float(rest_xyz[1])
        else:
            r_trans = root.matrix_world.translation
            rx, ry = float(r_trans.x), float(r_trans.y)

        yield root, rx, ry


def find_chair_for_zone(zone_loc, max_dist_m=0.45, zone_obj=None):
    """Finds the movable chair or stool root object associated with a seated action zone."""
    if not bpy:
        return None

    if zone_obj is not None and hasattr(bpy.data, "objects"):
        chair_name = zone_obj.get("chair_object")
        if chair_name:
            explicit_root = bpy.data.objects.get(str(chair_name))
            if explicit_root is not None:
                if explicit_root.get("rest_location_xyz") is None:
                    r_loc = explicit_root.location
                    explicit_root["rest_location_xyz"] = [float(r_loc.x), float(r_loc.y), float(r_loc.z)]
                return explicit_root

    if zone_loc is None:
        return None

    best_root = None
    best_dist = float(max_dist_m)

    for root, rx, ry in _iter_chair_roots():
        dist = math.hypot(rx - zone_loc.x, ry - zone_loc.y)
        if dist <= best_dist:
            best_dist = dist
            best_root = root

    if best_root is not None and best_root.get("rest_location_xyz") is None:
        r_loc = best_root.location
        best_root["rest_location_xyz"] = [float(r_loc.x), float(r_loc.y), float(r_loc.z)]

    return best_root


def discover_movable_props():
    """Discovers movable set props (08_Dynamic_Props / is_movable_prop) keyed by uppercase prop_id."""
    if not bpy or not hasattr(bpy.data, "objects"):
        return {}

    discovered = {}
    for obj in getattr(bpy.data, "objects", []):
        colls = [c.name for c in getattr(obj, "users_collection", [])]
        in_dyn_coll = "08_Dynamic_Props" in colls
        is_marked = bool(obj.get("is_movable_prop"))
        if not is_marked and not in_dyn_coll:
            continue
        # Skip child meshes whose parent is also in 08_Dynamic_Props / marked movable
        parent = getattr(obj, "parent", None)
        if parent is not None and (bool(parent.get("is_movable_prop")) or "08_Dynamic_Props" in [
            c.name for c in getattr(parent, "users_collection", [])
        ]):
            continue
        raw_id = str(obj.get("prop_id") or re.sub(r"^prop_", "", obj.name, flags=re.IGNORECASE)).strip().upper()
        if not raw_id:
            continue
        discovered[raw_id] = {
            "root": obj,
            "default_hidden": bool(obj.get("default_hidden", False)),
        }
    return discovered


def is_handheld_prop_insert(shot):
    """Returns True when an INSERT shot's visual description depicts the prop held in a hand/palm."""
    vd = str((shot or {}).get("visual_details") or "").strip()
    if not vd:
        return False
    # Ignore handwriting idioms such as "written in Hassan's blocky hand"
    cleaned = re.sub(
        r"\b(?:written|scrawled|printed|penned|inked|signed|lettered|jotted|noted)\s+in\s+[a-z0-9_'’ -]{0,30}\bhand\b",
        "",
        vd,
        flags=re.IGNORECASE,
    )
    explicit_held = bool(
        re.search(
            r"\b(?:held\s+(?:in|by|up\s+by)|resting\s+in\s+[a-z0-9_'’ -]{0,25}\b(?:palm|hand))\b",
            cleaned,
            flags=re.IGNORECASE,
        )
    )
    explicit_surface = bool(
        re.search(
            r"\b(?:resting|lying|laid|spread|flat|set|placed|sitting|taped|pinned|clamped)\s+"
            r"(?:flat\s+)?(?:on|onto|across|beside|against)\s+(?:the\s+)?(?:[a-z0-9_-]+\s+){0,3}"
            r"(?:table|desk|counter|blotter|bar|shelf|surface|bench|clipboard|register|podium|lectern)\b",
            cleaned,
            flags=re.IGNORECASE,
        )
    )
    if explicit_surface and not explicit_held:
        return False
    return bool(
        re.search(
            r"\b(?:in|into|from)\s+[a-z0-9_'’ -]{0,30}\b(?:open\s+)?(?:palm|hand|hands|fingers|grip|fist)\b"
            r"|\bheld\s+(?:in|by)\b"
            r"|\bresting\s+in\s+[a-z0-9_'’ -]{0,25}\b(?:palm|hand)\b",
            cleaned,
            flags=re.IGNORECASE,
        )
    )


_NON_DOCUMENT_OBJECT_TOKENS = frozenset({
    "stamp", "reader", "scanner", "pad", "phone", "speakerphone", "radio",
    "console", "register", "drawer", "vial", "bottle", "pouch", "bag", "key",
    "keycard", "lamp", "mug", "cup", "teapot", "glass", "ring", "watch",
    "camera", "drive", "usb", "pen", "pencil", "knife", "gun", "box", "case",
    "tray", "machine", "device", "tool", "lock", "microphone", "mic",
    "monitor", "screen", "clock", "ashtray", "lighter", "coin", "badge",
})


def resolve_insert_proxy_geometry(prop_id, prop_info=None):
    """Return ((dx, dy, dz), mat_kind) for a fallback INSERT proxy prop mesh.

    Guards non-document object tokens first (so e.g. BRASS_RECEIPT_STAMP or KEYCARD_READER
    stay metallic) and falls back only to `prop_info["name"]`, never prose `prompt`.
    """
    id_tokens = set(re.findall(r"[a-z]+", str(prop_id or "").lower()))
    if id_tokens & _NON_DOCUMENT_OBJECT_TOKENS:
        return ((0.11, 0.065, 0.028), "metallic")
    categories = (
        ({"map", "blueprint", "plat", "chart", "poster", "scroll"}, (0.36, 0.26, 0.003), "paper"),
        ({"folder", "folders", "dossier", "sleeve", "envelope", "clipboard", "folio"}, (0.24, 0.31, 0.010), "manila"),
        ({"binder", "ledger", "notebook", "logbook", "log", "journal", "book", "manual"}, (0.24, 0.30, 0.032), "binder"),
        ({"stub", "slip", "card", "ticket", "photo", "photograph", "polaroid", "note", "check", "cheque", "tag"}, (0.14, 0.09, 0.002), "paper"),
        (
            {
                "sheet", "voucher", "vouchers", "stipulation", "document", "documents",
                "letter", "form", "memo", "page", "paper", "deed", "contract", "filing",
                "report", "warrant", "subpoena", "affidavit", "docket", "transcript",
                "receipt", "invoice", "manifest",
            },
            (0.216, 0.279, 0.002),
            "paper",
        ),
    )
    for kw_set, dims, mat_kind in categories:
        if id_tokens & kw_set:
            return (dims, mat_kind)
    if isinstance(prop_info, dict) and prop_info.get("name"):
        name_tokens = set(re.findall(r"[a-z]+", str(prop_info["name"]).lower()))
        if not (name_tokens & _NON_DOCUMENT_OBJECT_TOKENS):
            for kw_set, dims, mat_kind in categories:
                if name_tokens & kw_set:
                    return (dims, mat_kind)
    return ((0.11, 0.065, 0.028), "metallic")


def resolve_handheld_holder_cid(shot, char_models, insert_only_proxy_props, voice_only_chars=None):
    """Returns the canonical character ID holding an insert-only handheld proxy prop in `shot`, or None."""
    if not isinstance(shot, dict) or shot.get("is_montage"):
        return None
    stype = str(shot.get("shot_type") or "").strip().upper()
    subj_u = str(shot.get("subject") or "").strip().lstrip("$").upper()
    if stype != "INSERT" or subj_u not in (insert_only_proxy_props or {}) or not is_handheld_prop_insert(shot):
        return None
    voice_u = {str(v).strip().upper() for v in (voice_only_chars or set())}
    char_u_map = {str(k).upper(): k for k in (char_models or {}).keys()}
    cand_holders = [
        str(c).strip().upper()
        for c in (shot.get("interacting_characters") or [])
        if c
    ] + [
        str(c).strip().upper()
        for c in _extract_limb_interacting_characters(
            shot.get("visual_details"), list((char_models or {}).keys()), voice_only_chars
        )
    ]
    for h_u in cand_holders:
        if h_u in char_u_map and h_u not in voice_u:
            return char_u_map[h_u]
    return None


def _resolve_proxy_surface_placement(shot, zone_xy, zone_obj, obstacles):
    """Finds (x, y, surface_top_z) on the nearest relevant furniture surface for surface-resting proxies."""
    zx, zy = float(zone_xy[0]), float(zone_xy[1])
    if zone_obj is not None and bpy and hasattr(bpy.data, "objects"):
        sname = str(zone_obj.get("surface_object") or "").strip()
        if sname:
            sobj = bpy.data.objects.get(sname)
            if sobj is not None:
                sc, ss = get_object_world_bounds_info(sobj)
                return (float(sc.x), float(sc.y), float(sc.z + ss.z * 0.5))

    vd_low = str((shot or {}).get("visual_details") or "").lower()
    surface_hints = [k for k in ("podium", "lectern", "desk", "table", "bench", "counter", "shelf") if k in vd_low]
    best = None
    best_score = float("inf")
    for obs in obstacles or []:
        if obs.get("kind") != "surface":
            continue
        cx = 0.5 * (float(obs["x_min"]) + float(obs["x_max"]))
        cy = 0.5 * (float(obs["y_min"]) + float(obs["y_max"]))
        z_top = float(obs.get("z_max", 0.75))
        dist = math.hypot(cx - zx, cy - zy)
        oname_low = str(obs.get("name") or "").lower()
        hint_bonus = -3.0 if (surface_hints and any(h in oname_low for h in surface_hints)) else 0.0
        if dist <= 2.20 or hint_bonus < 0.0:
            score = dist + hint_bonus
            if score < best_score:
                best_score = score
                best = (cx, cy, z_top)
    if best is not None:
        return best
    return (zx, zy, 0.76)


def try_append_prop_from_sibling_sets(prop_id, current_blend_path, target_coll):
    """Appends an existing 3D Prop_<ID> mesh hierarchy from sibling sets/<id>.blend files if present.

    Re-centers bottom-center of the imported prop bounds onto a wrapper Empty's local origin (0, 0, 0)
    so positioning the wrapper at (x, y, z) seats the bottom of the prop flush on (x, y, z).
    """
    if not bpy or not prop_id:
        return None
    clean_id = re.sub(r"^(prop_|hero_prop_|hero_)", "", str(prop_id).strip().lstrip("$").lower())
    clean_no_sep = clean_id.replace("_", "").replace(" ", "")
    sets_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sets")
    if not os.path.isdir(sets_dir):
        return None
    curr_abs = os.path.abspath(current_blend_path) if current_blend_path else ""

    source_blend = None
    for fname in sorted(os.listdir(sets_dir)):
        if not fname.endswith(".json"):
            continue
        stem = fname[:-5]
        blend_cand = os.path.join(sets_dir, f"{stem}.blend")
        if not os.path.isfile(blend_cand) or (curr_abs and os.path.abspath(blend_cand) == curr_abs):
            continue
        try:
            with open(os.path.join(sets_dir, fname), "r") as jf:
                sdata = json.load(jf)
            for hp in sdata.get("hero_props") or []:
                if not isinstance(hp, dict):
                    continue
                names = [hp.get("name"), hp.get("blender_name")] + list(hp.get("aliases") or [])
                norm_names = {
                    re.sub(r"^(prop_|hero_prop_|hero_)", "", str(n).lower().strip()).replace("_", "").replace(" ", "")
                    for n in names if n
                }
                if clean_no_sep in norm_names:
                    source_blend = blend_cand
                    break
        except Exception:
            continue
        if source_blend:
            break

    if not source_blend:
        return None

    try:
        pre_existing = set(o.name for o in bpy.data.objects)
        cand_obj_names = []
        target_root_name = None
        with bpy.data.libraries.load(source_blend, link=False) as (data_from, _data_to):
            for oname in data_from.objects:
                if oname.startswith(("Char_", "Human", "CAM_")):
                    continue
                oname_clean = re.sub(r"^(prop_|hero_prop_|hero_)", "", oname.lower().strip()).replace("_", "").replace(" ", "")
                if oname_clean == clean_no_sep and (target_root_name is None or oname.lower().startswith("prop_")):
                    target_root_name = oname
                cand_obj_names.append(oname)
        if not target_root_name:
            return None

        with bpy.data.libraries.load(source_blend, link=False) as (data_from, data_to):
            data_to.objects = [n for n in cand_obj_names if n in data_from.objects]

        newly_loaded = [o for o in data_to.objects if o is not None and o.name not in pre_existing]
        imp_root = next((o for o in newly_loaded if o.name == target_root_name or o.name.startswith(target_root_name + ".")), None)
        if imp_root is None:
            for o in newly_loaded:
                try:
                    bpy.data.objects.remove(o, do_unlink=True)
                except Exception:
                    pass
            return None

        keep_set = {imp_root} | set(getattr(imp_root, "children_recursive", []))
        for o in newly_loaded:
            if o not in keep_set:
                try:
                    bpy.data.objects.remove(o, do_unlink=True)
                except Exception:
                    pass

        for ko in keep_set:
            if ko.name not in target_coll.objects:
                target_coll.objects.link(ko)
        _safe_view_layer_update()

        meshes = ([imp_root] if imp_root.type == "MESH" else []) + [c for c in getattr(imp_root, "children_recursive", []) if c.type == "MESH"]
        if not meshes:
            for ko in keep_set:
                try:
                    bpy.data.objects.remove(ko, do_unlink=True)
                except Exception:
                    pass
            return None

        corners = [m.matrix_world @ Vector(co) for m in meshes for co in m.bound_box]
        cx = 0.5 * (min(p.x for p in corners) + max(p.x for p in corners))
        cy = 0.5 * (min(p.y for p in corners) + max(p.y for p in corners))
        bz = min(p.z for p in corners)

        wrapper_name = f"Prop_{str(prop_id).strip().lstrip('$').upper()}"
        wrapper = bpy.data.objects.new(wrapper_name, None)
        wrapper.empty_display_type = "PLAIN_AXES"
        wrapper.empty_display_size = 0.1
        target_coll.objects.link(wrapper)
        wrapper.location = (0.0, 0.0, 0.0)

        imp_root.parent = wrapper
        imp_root.location = (imp_root.location.x - cx, imp_root.location.y - cy, imp_root.location.z - bz)
        wrapper["is_hero_prop"] = True
        wrapper["is_movable_prop"] = True
        wrapper["prop_id"] = str(prop_id).strip().lstrip("$")
        _safe_view_layer_update()
        print(
            f"  📦 Imported sibling 3D prop '{wrapper.name}' from '{os.path.basename(source_blend)}' "
            f"(meshes={len(meshes)})"
        )
        return wrapper
    except Exception as imp_err:
        print(f"  ⚠️ Sibling prop import failed for '{prop_id}': {imp_err}")
        return None


def resolve_movable_prop_hidden(
    prop_id,
    default_hidden,
    beat_state,
    beat_actor_map=None,
    beat_id="",
    active_sequence_prop_ids=None,
):
    """Resolves whether a movable set prop mesh should be hidden in Blender for the given beat.

    - Returns True when held by a character (`location: 'held_by:...'` or listed in `props_held`),
      preventing duplicate ghost props on tabletops when picked up.
    - Returns False when explicitly placed on a set zone/surface in `beat_state['props']`.
    - Otherwise falls back to `default_hidden`.
    """
    pid_u = str(prop_id or "").strip().upper().lstrip("$")
    if not pid_u:
        return bool(default_hidden)

    b_state = beat_state if isinstance(beat_state, dict) else {}

    # 1. Check explicit prop location in beat_state['props']
    props_dict = b_state.get("props")
    explicit_surface_placed = False
    if isinstance(props_dict, dict):
        for k, pinfo in props_dict.items():
            if str(k).strip().upper().lstrip("$") != pid_u:
                continue
            loc_str = str((pinfo or {}).get("location") if isinstance(pinfo, dict) else pinfo or "").strip().lower()
            if loc_str.startswith("held_by:") or loc_str in ("held", "pocket", "hidden", "off_screen"):
                return True
            if loc_str and loc_str not in ("unknown", "none", "null"):
                explicit_surface_placed = True

    # 2. Check actors' props_held in beat_state['actors'] and beat_actor_map
    actors_entry = b_state.get("actors")
    actor_dicts = []
    if isinstance(actors_entry, dict):
        actor_dicts.extend(v for v in actors_entry.values() if isinstance(v, dict))
    elif isinstance(actors_entry, list):
        actor_dicts.extend(v for v in actors_entry if isinstance(v, dict))

    if isinstance(beat_actor_map, dict) and beat_id:
        for (_aid, bid), ainfo in beat_actor_map.items():
            if bid == beat_id and isinstance(ainfo, dict):
                actor_dicts.append(ainfo)

    for ainfo in actor_dicts:
        held_list = ainfo.get("props_held") or []
        if any(str(hp).strip().upper().lstrip("$") == pid_u for hp in held_list):
            return True

    if explicit_surface_placed:
        return False

    if active_sequence_prop_ids is not None:
        return pid_u not in active_sequence_prop_ids

    return bool(default_hidden)


def keyframe_movable_prop_visibility(prop_entry, is_hidden, frame):
    """Sets and keyframes hide_viewport and hide_render on a movable prop root and all descendants."""
    root = (prop_entry or {}).get("root")
    if root is None:
        return
    hidden_flag = bool(is_hidden)
    for node in [root] + list(getattr(root, "children_recursive", [])):
        try:
            node.hide_viewport = hidden_flag
            node.hide_render = hidden_flag
            node.keyframe_insert(data_path="hide_viewport", frame=frame)
            node.keyframe_insert(data_path="hide_render", frame=frame)
        except Exception:
            pass


def resolve_held_prop_holder_id(
    prop_id,
    beat_state,
    beat_actor_map=None,
    beat_id="",
    char_ids=None,
    voice_only_chars=None,
):
    """Returns the spawned on-screen character ID holding `prop_id` in `beat_state`, or None."""
    pid_u = str(prop_id or "").strip().upper().lstrip("$")
    if not pid_u:
        return None
    voice_set = {str(v).strip().upper() for v in (voice_only_chars or set())}
    char_lookup = {str(c).strip().upper(): c for c in (char_ids or [])}
    b_state = beat_state if isinstance(beat_state, dict) else {}

    raw_holder = None
    props_dict = b_state.get("props")
    if isinstance(props_dict, dict):
        for k, pinfo in props_dict.items():
            if str(k).strip().upper().lstrip("$") != pid_u:
                continue
            loc_str = str((pinfo or {}).get("location") if isinstance(pinfo, dict) else pinfo or "").strip()
            if loc_str.lower().startswith("held_by:"):
                raw_holder = loc_str.split(":", 1)[1].strip()
                break

    if not raw_holder:
        actors_entry = b_state.get("actors")
        actor_items = []
        if isinstance(actors_entry, dict):
            actor_items.extend((k, v) for k, v in actors_entry.items() if isinstance(v, dict))
        elif isinstance(actors_entry, list):
            actor_items.extend((v.get("character_id") or v.get("id") or "", v) for v in actors_entry if isinstance(v, dict))
        if isinstance(beat_actor_map, dict) and beat_id:
            for (aid, bid), ainfo in beat_actor_map.items():
                if bid == beat_id and isinstance(ainfo, dict):
                    actor_items.append((aid, ainfo))
        for aid_key, ainfo in actor_items:
            held_list = ainfo.get("props_held") or []
            if any(str(hp).strip().upper().lstrip("$") == pid_u for hp in held_list):
                raw_holder = str(ainfo.get("character_id") or ainfo.get("id") or aid_key or "").strip()
                if raw_holder:
                    break

    if not raw_holder:
        return None
    holder_u = raw_holder.upper()
    if holder_u in voice_set:
        return None
    if char_lookup:
        return char_lookup.get(holder_u)
    return raw_holder


def rewrite_visual_details_for_held_prop_mcu(vd_raw, prop_id, holder_cid):
    """Rewrites INSERT visual_details for an unmodeled character-held prop upgraded to MCU on `holder_cid`."""
    prop_label = str(prop_id or "prop").strip().lstrip("$").lower().replace("_", " ")
    text = str(vd_raw or "").strip()
    if not text:
        return f"Medium close-up on {holder_cid} holding the {prop_label}."
    if re.search(r"interacts\s+with,\s+touches,\s+or\s+points\s+towards\s+it\.?$", text, flags=re.IGNORECASE):
        return f"Medium close-up on {holder_cid} holding and interacting with the {prop_label}."
    if re.match(r"^[A-Z0-9_]+\s+interacts\s+with\b", text, flags=re.IGNORECASE):
        return f"Medium close-up: {text}"
    rewritten = re.sub(
        r"^(?:(?:extreme\s+tight|extreme\s+macro|tight\s+tabletop|high-angle\s+tabletop|low\s+floor-level|macro\s+tabletop|macro|tight|overhead)\s+)?insert(?:\s+close-up)?(?:\s+shot)?\b|^(?:close-up\s+detail\s+shot)\b",
        "Medium close-up",
        text,
        count=1,
        flags=re.IGNORECASE,
    )
    if rewritten != text:
        return rewritten
    return f"Medium close-up on {holder_cid}: {text}"


def _extract_limb_interacting_characters(text, char_ids, voice_only_chars=None):
    """Returns ordered character IDs whose limbs (hands/fingers/sleeves/boots) touch or manipulate a prop in `text`."""
    if not text or not char_ids:
        return []
    voice_set = {str(v).strip().upper() for v in (voice_only_chars or set())}
    limb_re = re.compile(
        r"\b(?:hands?|palms?|fingers?|fingertips?|thumbs?|knuckles?|wrists?|forearms?|arms?|sleeves?|cuffs?|fists?|boots?|shoes?|feet|foot|heels?)\b",
        flags=re.IGNORECASE,
    )
    matches = []
    seen = set()
    for cid in char_ids:
        cid_str = str(cid or "").strip()
        cid_u = cid_str.upper()
        if not cid_u or cid_u in voice_set or cid_u in seen:
            continue
        escaped = re.escape(cid_str)
        for m in re.finditer(rf"\b{escaped}(?:'s|’s)?\b", text, flags=re.IGNORECASE):
            after_slice = text[m.start():min(len(text), m.start() + len(cid_str) + 70)]
            before_slice = text[max(0, m.start() - 45):m.start() + len(cid_str)]
            if limb_re.search(after_slice) or re.search(rf"\b(?:of|from|by)\s+{escaped}\b", before_slice, flags=re.IGNORECASE):
                matches.append((m.start(), cid_str))
                seen.add(cid_u)
                break
    matches.sort(key=lambda item: item[0])
    return [cid for _, cid in matches]


def _clean_synthetic_insert_boilerplate(raw_vd, subject):
    """Strips synthetic CoverageValidator interaction boilerplate into a pure 0-human prop cutaway."""
    text = str(raw_vd or "").strip()
    if not text:
        return None
    subj_label = str(subject or "the prop").strip().lstrip("$").lower().replace("_", " ")
    if re.search(
        r"\bas\s+(?:[A-Z0-9_]+|a\s+character|he|she|they)\s+interacts?\s+with,\s+touches?,?\s+or\s+points?\s+towards?\s+it\.?$",
        text,
        flags=re.IGNORECASE,
    ):
        return f"Close-up insert detail shot of {subj_label} resting in position."
    lead_m = re.match(
        r"^(?:[A-Z0-9_]+|a\s+character|he|she|they)\s+interacts?\s+with\s+(?:the\s+)?(.+)$",
        text,
        flags=re.IGNORECASE,
    )
    if lead_m:
        rest = lead_m.group(1).strip()
        if rest.lower().startswith(("clear ", "the ", "a ")):
            rest = rest[0].lower() + rest[1:]
        return f"Close-up insert detail shot of {rest}"
    return None


def _rewrite_insert_prefix_to_mcu(raw_vd, char_id):
    """Rewrites an INSERT prefix into a tight tabletop-inclusive MCU framing on `char_id`."""
    text = str(raw_vd or "").strip()
    if not text:
        return f"Tight tabletop-inclusive medium close-up on {char_id}."
    prefix_re = re.compile(
        r"^(?:(?:extreme\s+tight|extreme\s+macro|tight\s+tabletop|high-angle\s+tabletop|low\s+floor-level|macro\s+tabletop|macro|tight|overhead)\s+)?insert(?:\s+close-up)?(?:\s+shot)?(?=\s+on\b|\s*:|\s+)",
        flags=re.IGNORECASE,
    )
    if prefix_re.search(text):
        return prefix_re.sub("Tight tabletop-inclusive medium close-up", text, count=1)
    return f"Tight tabletop-inclusive medium close-up on {char_id}: {text}"


def _find_mentioned_placed_prop(shot, props, find_prop_bounds_fn=None, beat_state=None, movable_props=None):
    """Finds the earliest mentioned placed (non-held) prop in `shot['visual_details']` returning `(idx, prop_id)` or None."""
    raw_vd = str((shot or {}).get("visual_details") or "")
    vis_low = raw_vd.lower()
    if not vis_low or not props:
        return None
    is_tabletop_shot = any(k in vis_low for k in ("tabletop", "on the table", "across the table", "desk surface"))
    b_state = beat_state if isinstance(beat_state, dict) else {}
    b_props = b_state.get("props") if isinstance(b_state.get("props"), dict) else {}
    best_match = None
    for p_entry in props:
        pid = str(p_entry.get("id") if isinstance(p_entry, dict) else p_entry).strip()
        if not pid:
            continue
        pid_u = pid.upper().lstrip("$")
        if find_prop_bounds_fn is not None:
            p_res = find_prop_bounds_fn(pid)
            p_loc = p_res[0] if isinstance(p_res, tuple) else p_res
            if p_loc is None:
                continue
        elif bpy:
            p_loc, p_sz = find_prop_or_empty_bounds(pid, default_loc=None, prefer_zone=False)
            if p_loc is None:
                continue
            if is_tabletop_shot and (float(p_loc.z) - float(p_sz.z) * 0.5) < 0.25:
                continue
        else:
            p_info = b_props.get(pid) or b_props.get(pid_u)
            if isinstance(p_info, dict) and str(p_info.get("location") or "").lower().startswith("held_by:"):
                continue
            mov_entry = (movable_props or {}).get(pid_u)
            if isinstance(mov_entry, dict) and mov_entry.get("default_hidden"):
                continue

        cand_needles = [f"${pid.lower()}", pid.lower(), pid.lower().replace("_", " ")]
        p_prompt = str(p_entry.get("prompt") or "").strip().rstrip(".").lower() if isinstance(p_entry, dict) else ""
        if len(p_prompt) >= 16:
            cand_needles.append(p_prompt[:36])
        for n in cand_needles:
            if not n:
                continue
            idx = vis_low.find(n)
            if idx != -1 and (best_match is None or idx < best_match[0]):
                best_match = (idx, pid)
    return best_match


def _apply_mcu_upgrade(shot, target_cid, rewritten_vd):
    """Mutates `shot` in place to MCU (50mm) targeting `target_cid`."""
    shot["shot_type"] = "MCU"
    shot["subject"] = target_cid
    shot["blocking_anchor"] = target_cid
    shot["lens_mm"] = 50
    if isinstance(shot.get("camera"), dict):
        shot["camera"]["shot_type"] = "MCU"
        shot["camera"]["focal_length_mm"] = 50
    shot["visual_details"] = rewritten_vd
    shot.pop("interacting_characters", None)


def normalize_insert_and_hand_shot(
    shot,
    char_ids,
    voice_only_chars=None,
    props=None,
    movable_props=None,
    beat_state=None,
    beat_actor_map=None,
    beat_id="",
    find_prop_bounds_fn=None,
    active_sequence_prop_ids=None,
):
    """Enforces Approach 1 + light Approach 2 INSERT/hand-shot triage on `shot`. Returns True if mutated."""
    if not isinstance(shot, dict):
        return False
    stype = str(shot.get("shot_type") or "").strip().upper()
    if stype != "INSERT":
        if "interacting_characters" in shot:
            shot.pop("interacting_characters", None)
            return True
        return False

    char_lookup = {str(c).strip().upper(): str(c).strip() for c in (char_ids or []) if str(c).strip()}
    voice_set = {str(v).strip().upper() for v in (voice_only_chars or set())}
    subj_raw = str(shot.get("subject") or "").strip()
    subj_u = subj_raw.upper().lstrip("$")
    raw_vd = str(shot.get("visual_details") or "").strip()

    # Rule 1b: Strip synthetic CoverageValidator interaction boilerplate into clean 0-human prop cutaways
    cleaned_vd = _clean_synthetic_insert_boilerplate(raw_vd, subj_raw)
    if cleaned_vd is not None:
        shot["visual_details"] = cleaned_vd
        shot.pop("interacting_characters", None)
        return True

    # Rule 1a: Character-subject INSERT -> tabletop-inclusive MCU (50mm) on character
    if subj_u in char_lookup:
        target_cid = char_lookup[subj_u]
        _apply_mcu_upgrade(shot, target_cid, _rewrite_insert_prefix_to_mcu(raw_vd, target_cid))
        return True

    # Rule 1c: Unplaced / held_by:<CHAR> prop INSERT triage
    holder_cid = resolve_held_prop_holder_id(
        subj_raw,
        beat_state,
        beat_actor_map=beat_actor_map,
        beat_id=beat_id,
        char_ids=list(char_lookup.values()),
        voice_only_chars=voice_only_chars,
    )
    if holder_cid is not None:
        direct_prop_loc = None
        if find_prop_bounds_fn is not None:
            res = find_prop_bounds_fn(subj_raw)
            direct_prop_loc = res[0] if isinstance(res, tuple) else res
        elif bpy:
            direct_prop_loc, _ = find_prop_or_empty_bounds(subj_raw, default_loc=None, prefer_zone=False)
        mov_entry = (movable_props or {}).get(subj_u)
        is_held_hidden = bool(
            mov_entry
            and resolve_movable_prop_hidden(
                subj_raw,
                mov_entry.get("default_hidden", False),
                beat_state,
                beat_actor_map=beat_actor_map,
                beat_id=beat_id,
                active_sequence_prop_ids=active_sequence_prop_ids,
            )
        )
        if direct_prop_loc is None or is_held_hidden:
            interacting = _extract_limb_interacting_characters(raw_vd, list(char_lookup.values()), voice_only_chars)
            placed_match = _find_mentioned_placed_prop(
                shot,
                props or [],
                find_prop_bounds_fn=find_prop_bounds_fn,
                beat_state=beat_state,
                movable_props=movable_props,
            )
            is_incidental_beside = False
            if placed_match is not None:
                before_slice = raw_vd[max(0, placed_match[0] - 24):placed_match[0]]
                is_incidental_beside = bool(re.search(r"\b(?:beside|next\s+to|near|behind)\s+(?:the\s+)?$", before_slice, re.IGNORECASE))
            is_tabletop_manipulation = bool(
                placed_match is not None
                and (
                    len(interacting) >= 2
                    or (
                        not is_incidental_beside
                        and re.search(r"\b(?:across|onto|above|over|signature\s+(?:line|block)|signing)\b", raw_vd, re.IGNORECASE)
                    )
                )
            )
            if placed_match is not None and is_tabletop_manipulation:
                shot["subject"] = placed_match[1]
                shot["blocking_anchor"] = placed_match[1]
                if interacting:
                    shot["interacting_characters"] = interacting
                else:
                    shot.pop("interacting_characters", None)
                return True
            _apply_mcu_upgrade(shot, holder_cid, rewrite_visual_details_for_held_prop_mcu(raw_vd, subj_raw, holder_cid))
            return True

    # Rule 1d: Placed prop INSERT — normalize explicit interacting_characters or infer from limb contact
    explicit_raw = shot.get("interacting_characters")
    explicit_norm = []
    seen_exp = set()
    if isinstance(explicit_raw, list):
        for c in explicit_raw:
            cu = str(c or "").strip().upper()
            if cu in char_lookup and cu not in voice_set and cu not in seen_exp:
                explicit_norm.append(char_lookup[cu])
                seen_exp.add(cu)
    inferred = _extract_limb_interacting_characters(raw_vd, list(char_lookup.values()), voice_only_chars)
    merged = explicit_norm if explicit_norm else inferred
    if merged:
        if shot.get("interacting_characters") != merged:
            shot["interacting_characters"] = merged
            return True
    elif "interacting_characters" in shot:
        shot.pop("interacting_characters", None)
        return True
    return False


def snap_insert_focus_to_prop_surface(subj_id, cam_loc, ft_loc, prop_size=None, scene_obj=None):
    """Advances `ft_loc` along the optical axis (`cam_loc -> ft_loc`) onto the camera-facing front surface
    of a 3D prop so macro/close-up DoF focuses on the visible exterior surface rather than the interior centroid.
    """
    if cam_loc is None or ft_loc is None:
        return ft_loc
    ray_vec = ft_loc - cam_loc
    ray_len = ray_vec.length
    if ray_len < 0.15:
        return ft_loc
    ray_dir = ray_vec * (1.0 / ray_len)

    if bpy and scene_obj is not None and subj_id:
        try:
            deps = bpy.context.evaluated_depsgraph_get()
            clean_s = re.sub(r"^(prop_|hero_prop_|hero_)", "", str(subj_id).lower().strip()).replace("_", "")
            alias_tokens = {clean_s} | {
                a.lower().replace("_", "").replace(" ", "") for a in _get_prop_aliases(clean_s) if a
            }
            hit, hit_loc, _n, _i, hit_obj, _m = scene_obj.ray_cast(
                deps, cam_loc + ray_dir * 0.04, ray_dir, distance=ray_len + 0.35
            )
            if hit and hit_obj is not None:
                curr = hit_obj
                matched = False
                for _ in range(5):
                    if curr is None:
                        break
                    cname = str(getattr(curr, "name", "") or "").lower().replace("_", "").replace(" ", "")
                    cpid = str(curr.get("prop_id") or "").lower().replace("_", "").replace(" ", "") if hasattr(curr, "get") else ""
                    if any(tok and (tok in cname or tok == cpid) for tok in alias_tokens):
                        matched = True
                        break
                    curr = getattr(curr, "parent", None)
                if matched:
                    hit_proj = (hit_loc - cam_loc).dot(ray_dir)
                    if 0.08 < hit_proj < ray_len:
                        return cam_loc + ray_dir * hit_proj
        except Exception:
            pass

    if prop_size is not None:
        hx = max(0.01, float(prop_size.x) * 0.5)
        hy = max(0.01, float(prop_size.y) * 0.5)
        hz = max(0.01, float(prop_size.z) * 0.5)
        t_candidates = []
        for comp, half_e in ((abs(ray_dir.x), hx), (abs(ray_dir.y), hy), (abs(ray_dir.z), hz)):
            if comp > 1e-4:
                t_candidates.append(half_e / comp)
        if t_candidates:
            front_shift = min(min(t_candidates) * 0.88, ray_len * 0.45)
            if front_shift > 0.015:
                return ft_loc - ray_dir * front_shift

    return ft_loc


SHARED_ZONE_CHAIR_RADIUS_M = 1.5
SHARED_ZONE_SEAT_SPACING_M = 0.65
SHARED_ZONE_STAND_STEP_M = 0.45  # chair centre -> standing spot behind it (clear of the chair back)


def find_chair_xys_near_zone(zone_loc, max_dist_m=SHARED_ZONE_CHAIR_RADIUS_M):
    """Rest (x, y) of every chair within max_dist_m of a zone anchor (e.g. chairs flanking a shared table zone)."""
    if not bpy or zone_loc is None:
        return []
    return [
        (rx, ry) for _, rx, ry in _iter_chair_roots()
        if math.hypot(rx - zone_loc.x, ry - zone_loc.y) <= max_dist_m
    ]


def order_actors_by_axis(actor_ids, axis_info):
    """Orders actors sharing a zone so the axis actor_a lands on a_side (south/west = lower coordinate first)."""
    axis_info = axis_info or {}
    actor_a = (axis_info.get("actor_a") or "").upper()
    a_side = (axis_info.get("a_side") or "south").lower()

    def _sort_key(aid):
        if aid == actor_a:
            return 0 if a_side in ("south", "west") else 1
        return 1 if a_side in ("south", "west") else 0

    return sorted(actor_ids, key=lambda a: (_sort_key(a), a))


def collect_seated_zone_owners(beat_ids, beat_actor_map, beat_states_by_id):
    """Maps zone name (lowercase) -> ordered actor ids ever seated there across the movie.

    Actors first co-seated in a beat are ordered by that beat's axis_of_action; later arrivals are appended,
    so each character keeps a stable seat (continuity) for the whole timeline.
    """
    first_seen = {}       # zone -> actors in order of first seated appearance
    co_seated_order = {}  # zone -> axis-ordered actors from the first beat with >= 2 seated there
    for bid in beat_ids:
        seated_by_zone = {}
        for (aid, a_bid), info in beat_actor_map.items():
            if a_bid != bid or not isinstance(info, dict):
                continue
            zone = str(info.get("zone") or "").strip().lower()
            if not zone or zone in ("unknown", "none", "null") or normalize_posture(info.get("posture")) != "sitting":
                continue
            seated_by_zone.setdefault(zone, []).append(aid)
        axis_info = (beat_states_by_id.get(bid) or {}).get("axis_of_action") or {}
        for zone, actors in seated_by_zone.items():
            ordered = order_actors_by_axis(actors, axis_info)
            seen = first_seen.setdefault(zone, [])
            seen.extend(a for a in ordered if a not in seen)
            if len(actors) >= 2 and zone not in co_seated_order:
                co_seated_order[zone] = ordered

    owners = {}
    for zone, seen in first_seen.items():
        if zone in co_seated_order:
            lead = co_seated_order[zone]
            owners[zone] = lead + [a for a in seen if a not in lead]
        elif len(seen) == 1:
            owners[zone] = list(seen)
        # Zones where >= 2 characters sit only in separate beats (never simultaneously)
        # are omitted from multi-owner spreading so each solo occupant keeps the zone's real chair.
    return owners


def assign_shared_zone_seats(owner_ids, chair_xys, zone_xy):
    """Gives each owner its own chair: the len(owner_ids) chairs nearest the zone, ordered along their spread axis.

    owner_ids must already be ordered (index 0 -> lowest coordinate). Returns {owner: (x, y)},
    or None when there are fewer chairs than owners.
    """
    if len(chair_xys) < len(owner_ids) or not owner_ids:
        return None
    nearest = sorted(
        chair_xys, key=lambda c: (math.hypot(c[0] - zone_xy[0], c[1] - zone_xy[1]), c[0], c[1])
    )[:len(owner_ids)]
    spread_x = max(c[0] for c in nearest) - min(c[0] for c in nearest)
    spread_y = max(c[1] for c in nearest) - min(c[1] for c in nearest)
    axis = 0 if spread_x >= spread_y else 1
    ordered_chairs = sorted(nearest, key=lambda c: (c[axis], c[1 - axis]))
    return dict(zip(owner_ids, ordered_chairs))


def resolve_shared_bench_seat_xy(owner_ids, cid_upper, zone_xy, bed_seat=None):
    """Returns (x, y) of cid_upper's stable slot along a multi-occupant bench/sofa/bed zone."""
    if len(owner_ids) < 2 or cid_upper not in owner_ids:
        return None
    if bed_seat is not None:
        bx, by = float(bed_seat["xy"][0]), float(bed_seat["xy"][1])
        lx, ly = float(bed_seat["lat_axis"][0]), float(bed_seat["lat_axis"][1])
    else:
        bx, by = float(zone_xy[0]), float(zone_xy[1])
        lx, ly = (0.0, 1.0) if abs(bx) >= abs(by) else (1.0, 0.0)
    slot_i = owner_ids.index(cid_upper)
    slot_off = (slot_i - (len(owner_ids) - 1) / 2.0) * SHARED_ZONE_SEAT_SPACING_M
    px = bx + lx * slot_off
    py = by + ly * slot_off
    if bed_seat is not None:
        b_box = bed_seat["box"]
        if abs(lx) >= abs(ly):
            px = max(float(b_box["x_min"]) + 0.24, min(float(b_box["x_max"]) - 0.24, px))
        else:
            py = max(float(b_box["y_min"]) + 0.24, min(float(b_box["y_max"]) - 0.24, py))
    return (px, py)


# ----------------------------------------------------------------------------
# Generic walk planning (set-agnostic): A* on an occupancy grid built from the
# furniture obstacle boxes, then line-of-sight smoothing. Pure Python, no bpy.
# ----------------------------------------------------------------------------
WALK_BODY_RADIUS_M = 0.28
WALK_GRID_CELL_M = 0.10


def build_actor_obstacle_box(cid, xy, posture="standing", yaw_deg=0.0):
    """Builds a 2D obstacle box for a stationary actor (including forward leg reach when seated)."""
    ax, ay = float(xy[0]), float(xy[1])
    r = 0.17
    x_min, x_max = ax - r, ax + r
    y_min, y_max = ay - r, ay + r
    if str(posture or "").lower() == "sitting":
        rad = math.radians(float(yaw_deg or 0.0))
        fx, fy = -math.sin(rad), math.cos(rad)
        kx, ky = ax + fx * 0.30, ay + fy * 0.30
        x_min = min(x_min, kx - r)
        x_max = max(x_max, kx + r)
        y_min = min(y_min, ky - r)
        y_max = max(y_max, ky + r)
    return {
        "name": f"Actor_{cid}",
        "kind": "actor",
        "x_min": x_min,
        "x_max": x_max,
        "y_min": y_min,
        "y_max": y_max,
    }


def yaw_toward_xy(from_xy, to_xy):
    """Yaw in degrees (Blender actor convention: 0 = facing +Y) from one XY point toward another."""
    return math.degrees(math.atan2(-(to_xy[0] - from_xy[0]), to_xy[1] - from_xy[1]))


def compute_partner_aim_pose(actor_xy, partner_xy, base_torso_yaw_deg, posture="sitting"):
    """Computes (torso_yaw_deg, head_offset_deg, gaze_yaw_deg) for an actor facing a partner at partner_xy.

    Seated actors keep their hips aligned with the chair for across-table conversation (|delta| <= 42 deg),
    and pivot their shoulders/hips up to +/-42 deg in the seat when a partner stands beside/behind the chair,
    combining with up to +/-58 deg of chest/neck/head turn. Standing actors split turn naturally across torso
    and head so gaze lands on partner_xy.
    """
    base_yaw = float(base_torso_yaw_deg or 0.0)
    if math.hypot(float(partner_xy[0]) - float(actor_xy[0]), float(partner_xy[1]) - float(actor_xy[1])) < 1e-3:
        return base_yaw, 0.0, base_yaw
    partner_yaw = yaw_toward_xy(actor_xy, partner_xy)
    delta = (partner_yaw - base_yaw + 180.0) % 360.0 - 180.0
    if str(posture or "").lower() == "sitting":
        if abs(delta) > 42.0:
            sign = 1.0 if delta > 0.0 else -1.0
            torso_shift = sign * min(42.0, (abs(delta) - 42.0) * 0.75)
        else:
            torso_shift = 0.0
        torso_yaw = base_yaw + torso_shift
        rem = delta - torso_shift
        head_offset = max(-58.0, min(58.0, rem * (0.90 if torso_shift != 0.0 else 0.82)))
        return torso_yaw, head_offset, torso_yaw + head_offset

    head_offset = max(-20.0, min(20.0, delta * 0.40))
    torso_yaw = base_yaw + (delta - head_offset)
    return torso_yaw, head_offset, torso_yaw + head_offset


def _point_blocked(x, y, obstacle_boxes, room_bounds, radius):
    rx_min, rx_max, ry_min, ry_max = room_bounds
    if x < rx_min or x > rx_max or y < ry_min or y > ry_max:
        return True
    for box in obstacle_boxes:
        if (box["x_min"] - radius) <= x <= (box["x_max"] + radius) and (box["y_min"] - radius) <= y <= (box["y_max"] + radius):
            return True
    return False


def _segment_clear(a, b, obstacle_boxes, room_bounds, radius, step, endpoint_exempt_m=0.0, start_exempt_m=0.0, end_exempt_m=0.0):
    """True when the segment a->b stays out of every obstacle's clearance. Samples within endpoint_exempt_m
    (or directional start_exempt_m / end_exempt_m) of an endpoint are not checked."""
    dist = math.hypot(b[0] - a[0], b[1] - a[1])
    samples = max(1, int(dist / step))
    s_ex = max(float(endpoint_exempt_m), float(start_exempt_m))
    e_ex = max(float(endpoint_exempt_m), float(end_exempt_m))
    for i in range(samples + 1):
        t = i / samples
        if (s_ex > 0.0 and t * dist < s_ex) or (e_ex > 0.0 and (1.0 - t) * dist < e_ex):
            continue
        if _point_blocked(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, obstacle_boxes, room_bounds, radius):
            return False
    return True


def plan_walk_path(origin_xy, dest_xy, obstacle_boxes, room_bounds,
                   body_radius=WALK_BODY_RADIUS_M, cell=WALK_GRID_CELL_M):
    """Shortest obstacle-free walking path between two floor points.

    obstacle_boxes: dicts with x_min/x_max/y_min/y_max (e.g. get_active_obstacle_boxes output).
    room_bounds: (x_min, x_max, y_min, y_max) walkable interior.
    Returns [origin_xy, waypoints..., dest_xy]. Endpoints may sit inside an obstacle's clearance
    (e.g. standing beside a chair); the path leaves/enters them via the nearest free cell.
    Falls back to the straight segment when no path exists.
    """
    import heapq

    origin_xy = (float(origin_xy[0]), float(origin_xy[1]))
    dest_xy = (float(dest_xy[0]), float(dest_xy[1]))
    origin_blocked = _point_blocked(origin_xy[0], origin_xy[1], obstacle_boxes, room_bounds, body_radius)
    dest_blocked = _point_blocked(dest_xy[0], dest_xy[1], obstacle_boxes, room_bounds, body_radius)
    start_exempt = (body_radius + cell) if origin_blocked else 0.0
    end_exempt = (body_radius + cell) if dest_blocked else 0.0
    if math.hypot(dest_xy[0] - origin_xy[0], dest_xy[1] - origin_xy[1]) < cell or _segment_clear(
        origin_xy,
        dest_xy,
        obstacle_boxes,
        room_bounds,
        body_radius,
        cell * 0.5,
        start_exempt_m=start_exempt,
        end_exempt_m=end_exempt,
    ):
        return [origin_xy, dest_xy]

    rx_min, rx_max, ry_min, ry_max = room_bounds
    nx = max(1, int(math.ceil((rx_max - rx_min) / cell)) + 1)
    ny = max(1, int(math.ceil((ry_max - ry_min) / cell)) + 1)

    def to_cell(p):
        return (min(nx - 1, max(0, int(round((p[0] - rx_min) / cell)))),
                min(ny - 1, max(0, int(round((p[1] - ry_min) / cell)))))

    def to_xy(c):
        return (rx_min + c[0] * cell, ry_min + c[1] * cell)

    blocked_cache = {}

    def blocked(c):
        if c not in blocked_cache:
            x, y = to_xy(c)
            blocked_cache[c] = _point_blocked(x, y, obstacle_boxes, room_bounds, body_radius)
        return blocked_cache[c]

    def nearest_free(c, toward_xy=None):
        if not blocked(c):
            return c
        for ring in range(1, max(nx, ny)):
            ring_cells = [
                (c[0] + dx, c[1] + dy)
                for dx in range(-ring, ring + 1) for dy in range(-ring, ring + 1)
                if max(abs(dx), abs(dy)) == ring and 0 <= c[0] + dx < nx and 0 <= c[1] + dy < ny
            ]
            free = [rc for rc in ring_cells if not blocked(rc)]
            if free:
                def _key(rc):
                    d_cell = math.hypot(rc[0] - c[0], rc[1] - c[1])
                    if toward_xy is not None:
                        tx, ty = to_xy(rc)
                        d_cell += 0.08 * math.hypot(tx - toward_xy[0], ty - toward_xy[1])
                    return (d_cell, rc)
                return min(free, key=_key)
        return None

    start = nearest_free(to_cell(origin_xy), toward_xy=dest_xy)
    goal = nearest_free(to_cell(dest_xy), toward_xy=origin_xy)
    if start is None or goal is None:
        return [origin_xy, dest_xy]

    def heuristic(c):
        dx, dy = abs(c[0] - goal[0]), abs(c[1] - goal[1])
        return (dx + dy) + (math.sqrt(2.0) - 2.0) * min(dx, dy)

    open_heap = [(heuristic(start), 0.0, start)]
    came_from = {start: None}
    g_cost = {start: 0.0}
    while open_heap:
        _, g, cur = heapq.heappop(open_heap)
        if cur == goal:
            break
        if g > g_cost.get(cur, float("inf")):
            continue
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nxt = (cur[0] + dx, cur[1] + dy)
                if not (0 <= nxt[0] < nx and 0 <= nxt[1] < ny) or blocked(nxt):
                    continue
                if dx and dy and (blocked((cur[0] + dx, cur[1])) or blocked((cur[0], cur[1] + dy))):
                    continue  # no corner cutting
                ng = g + (math.sqrt(2.0) if dx and dy else 1.0)
                if ng < g_cost.get(nxt, float("inf")):
                    g_cost[nxt] = ng
                    came_from[nxt] = cur
                    heapq.heappush(open_heap, (ng + heuristic(nxt), ng, nxt))

    if goal not in came_from:
        return [origin_xy, dest_xy]

    cells = []
    node = goal
    while node is not None:
        cells.append(node)
        node = came_from[node]
    cells.reverse()
    grid_pts = [to_xy(c) for c in cells]

    # Line-of-sight smoothing (string pulling) over the free grid points
    smoothed = [grid_pts[0]]
    i = 0
    while i < len(grid_pts) - 1:
        j = len(grid_pts) - 1
        while j > i + 1 and not _segment_clear(grid_pts[i], grid_pts[j], obstacle_boxes, room_bounds, body_radius, cell * 0.5):
            j -= 1
        smoothed.append(grid_pts[j])
        i = j

    if len(smoothed) >= 2 and _segment_clear(
        origin_xy, smoothed[1], obstacle_boxes, room_bounds, body_radius, cell * 0.5, start_exempt_m=start_exempt
    ):
        smoothed.pop(0)
    if len(smoothed) >= 2 and _segment_clear(
        smoothed[-2], dest_xy, obstacle_boxes, room_bounds, body_radius, cell * 0.5, end_exempt_m=end_exempt
    ):
        smoothed.pop()

    path = [origin_xy] + [p for p in smoothed if math.hypot(p[0] - origin_xy[0], p[1] - origin_xy[1]) > 1e-6]
    if math.hypot(path[-1][0] - dest_xy[0], path[-1][1] - dest_xy[1]) > 1e-6:
        path.append(dest_xy)
    return path


def resolve_chair_side_stand_xy(
    seat_xy,
    seat_yaw_deg,
    approach_xy,
    obstacle_boxes,
    room_bounds,
    body_radius=WALK_BODY_RADIUS_M,
):
    """Picks the natural collision-free lateral side beside a chair for sitting down or rising up.

    Avoids routing actors behind a chair's backrest when entering or leaving a single-chair seat zone.
    Falls back to a tight lateral side, then front of chair (+fwd), then seat_xy if completely hemmed in.
    """
    sx, sy = float(seat_xy[0]), float(seat_xy[1])
    best_box = None
    best_d = 0.60
    for box in obstacle_boxes or ():
        kind = box.get("kind")
        dx_b = float(box["x_max"]) - float(box["x_min"])
        dy_b = float(box["y_max"]) - float(box["y_min"])
        is_chair = (kind == "chair") if kind is not None else (dx_b <= 0.85 and dy_b <= 0.85)
        if not is_chair:
            continue
        if not (box["x_min"] - 0.35 <= sx <= box["x_max"] + 0.35 and box["y_min"] - 0.35 <= sy <= box["y_max"] + 0.35):
            continue
        if max(dx_b, dy_b) >= 1.40:
            clamped_x = max(float(box["x_min"]), min(float(box["x_max"]), sx))
            clamped_y = max(float(box["y_min"]), min(float(box["y_max"]), sy))
            d = math.hypot(clamped_x - sx, clamped_y - sy)
        else:
            cx_b = 0.5 * (float(box["x_min"]) + float(box["x_max"]))
            cy_b = 0.5 * (float(box["y_min"]) + float(box["y_max"]))
            d = math.hypot(cx_b - sx, cy_b - sy)
        if d <= best_d:
            best_d = d
            best_box = box
    if best_box is None:
        return (sx, sy)

    cx = 0.5 * (float(best_box["x_min"]) + float(best_box["x_max"]))
    cy = 0.5 * (float(best_box["y_min"]) + float(best_box["y_max"]))
    hx = 0.5 * (float(best_box["x_max"]) - float(best_box["x_min"]))
    hy = 0.5 * (float(best_box["y_max"]) - float(best_box["y_min"]))
    rad = math.radians(float(seat_yaw_deg or 0.0))
    fwd = (-math.sin(rad), math.cos(rad))
    right = (math.cos(rad), math.sin(rad))
    half_lat = abs(right[0]) * hx + abs(right[1]) * hy
    half_fwd = abs(fwd[0]) * hx + abs(fwd[1]) * hy
    rx_min, rx_max, ry_min, ry_max = room_bounds

    # For large seating furniture (beds/sofas), stand directly in front of the seated edge (+fwd)
    if max(2.0 * hx, 2.0 * hy) >= 1.40:
        front_dist = half_fwd + max(body_radius + 0.04, 0.32)
        lat_proj = (sx - cx) * right[0] + (sy - cy) * right[1]
        px = cx + fwd[0] * front_dist + right[0] * lat_proj
        py = cy + fwd[1] * front_dist + right[1] * lat_proj
        if not _point_blocked(px, py, obstacle_boxes, room_bounds, body_radius) and not find_furniture_collisions(
            px, py, obstacle_boxes, posture="standing"
        ):
            return (px, py)

    # Tier 1a: open lateral sides (+/-right) with full walk-body radius clearance
    lat_std = half_lat + max(body_radius + 0.03, 0.31)
    cands = []
    for sign in (-1.0, 1.0):
        for fwd_shift in (0.0, 0.08, -0.08):
            px = cx + right[0] * sign * lat_std + fwd[0] * fwd_shift
            py = cy + right[1] * sign * lat_std + fwd[1] * fwd_shift
            if not _point_blocked(px, py, obstacle_boxes, room_bounds, body_radius) and not find_furniture_collisions(
                px, py, obstacle_boxes, posture="standing"
            ):
                cands.append((px, py, fwd_shift))

    # Tier 1b: tight lateral side fallback when wider side offset touches table/wall padding
    if not cands:
        lat_tight = half_lat + 0.22
        for sign in (-1.0, 1.0):
            for fwd_shift in (0.0, 0.08, -0.08):
                px = cx + right[0] * sign * lat_tight + fwd[0] * fwd_shift
                py = cy + right[1] * sign * lat_tight + fwd[1] * fwd_shift
                if (
                    rx_min + 0.15 <= px <= rx_max - 0.15
                    and ry_min + 0.15 <= py <= ry_max - 0.15
                    and not find_furniture_collisions(
                        px, py, obstacle_boxes, posture="standing", surface_pad=0.22, chair_pad=0.16
                    )
                ):
                    cands.append((px, py, fwd_shift))

    # Tier 2: front of chair (+fwd), e.g. an armchair flanked on both sides with open floor in front
    if not cands:
        front_dist = half_fwd + max(body_radius + 0.04, 0.32)
        px = cx + fwd[0] * front_dist
        py = cy + fwd[1] * front_dist
        if not _point_blocked(px, py, obstacle_boxes, room_bounds, body_radius) and not find_furniture_collisions(
            px, py, obstacle_boxes, posture="standing"
        ):
            cands.append((px, py, 0.0))

    if not cands:
        return (sx, sy)

    app_xy = (float(approach_xy[0]), float(approach_xy[1])) if approach_xy is not None else None

    def _cand_cost(item):
        px, py, fwd_shift = item
        if app_xy is None:
            return (math.hypot(px - sx, py - sy) + 0.15 * abs(fwd_shift), abs(fwd_shift))
        p = plan_walk_path(app_xy, (px, py), obstacle_boxes, room_bounds, body_radius=body_radius)
        arc = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(p, p[1:]))
        return (arc + 0.15 * abs(fwd_shift), abs(fwd_shift))

    best_px, best_py, _ = min(cands, key=_cand_cost)
    return (best_px, best_py)


def sample_path(path, fraction):
    """Point and travel-direction yaw at an arc-length fraction (0..1) along a polyline path."""
    seg_lengths = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:])]
    total = sum(seg_lengths)
    if total < 1e-6:
        return path[-1], None
    target = max(0.0, min(1.0, fraction)) * total
    walked = 0.0
    for (a, b), seg in zip(zip(path, path[1:]), seg_lengths):
        if seg < 1e-9:
            continue
        if walked + seg >= target - 1e-9:
            t = (target - walked) / seg
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), yaw_toward_xy(a, b)
        walked += seg
    a, b = next((s for s in reversed(list(zip(path, path[1:]))) if math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]) > 1e-9), (path[-2], path[-1]))
    return path[-1], yaw_toward_xy(a, b)


def sample_walk_pose_track(
    path,
    start_frame,
    end_frame,
    start_yaw,
    dest_yaw,
    start_posture="standing",
    end_posture="standing",
):
    """Samples [(frame, (px, py), yaw_deg, frac), ...] along a 2D walk path with unwrapped yaw continuity.

    Starts facing start_yaw (toward the scene partner at origin), aligns with travel direction during movement,
    and settles onto dest_yaw (toward the scene partner at destination) on arrival.
    """
    f1 = min(end_frame - 3, start_frame + 2)
    f_mid = min(end_frame - 2, start_frame + 5)
    f2 = min(end_frame - 1, start_frame + 7)
    f_arrive = max(start_frame + 1, end_frame - 1)

    total_len = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:]))
    short_sit_entry = (end_posture == "sitting" and total_len <= 1.80)
    walk_start_f = f1 if start_posture == "sitting" else start_frame
    walk_end_f = f_mid if short_sit_entry else (f2 if end_posture == "sitting" else f_arrive)

    def _fraction(frame):
        if frame <= walk_start_f:
            return 0.0
        if frame >= walk_end_f:
            return 1.0
        return (frame - walk_start_f) / float(max(1, walk_end_f - walk_start_f))

    def _step_yaw(prev_deg, target_deg):
        diff = (float(target_deg) - float(prev_deg) + 180.0) % 360.0 - 180.0
        return float(prev_deg) + diff

    first_leg_yaw = yaw_toward_xy(path[0], path[1]) if len(path) > 1 and path[0] != path[1] else float(dest_yaw)
    init_yaw = float(first_leg_yaw if start_yaw is None else start_yaw)
    prev_yaw = init_yaw
    samples = []
    for frame in sorted({start_frame, f1, f_mid, f2, f_arrive, end_frame}):
        frac = _fraction(frame)
        (px, py), travel_yaw = sample_path(path, frac)
        if short_sit_entry and frame == f_mid and f_mid < f2:
            arrive_travel = _step_yaw(prev_yaw, travel_yaw if travel_yaw is not None else dest_yaw)
            full_dest = _step_yaw(arrive_travel, dest_yaw)
            yaw = arrive_travel + 0.75 * (full_dest - arrive_travel)
            if abs(yaw - prev_yaw) > 180.0:
                yaw = _step_yaw(prev_yaw, yaw)
        elif frame == end_frame or (end_posture == "sitting" and frame >= f2):
            yaw = _step_yaw(prev_yaw, dest_yaw)
        elif frac >= 1.0 and frame < end_frame:
            full_dest = _step_yaw(prev_yaw, dest_yaw)
            yaw = prev_yaw + 0.65 * (full_dest - prev_yaw)
        elif frac <= 0.0:
            yaw = _step_yaw(prev_yaw, init_yaw)
        else:
            yaw = _step_yaw(prev_yaw, travel_yaw if travel_yaw is not None else dest_yaw)
        samples.append((frame, (px, py), yaw, frac))
        prev_yaw = yaw
    return samples


# ----------------------------------------------------------------------------
# Camera path safety (set-agnostic, pure): a camera must never pass through or
# brush against a character, and a "dolly"/"pan" may not secretly fly across the room.
# ----------------------------------------------------------------------------
CAMERA_MIN_ACTOR_DIST_M = 0.75
CAMERA_MAX_TRAVEL_BY_MOVE_M = (
    (("tracking", "track", "orbit", "arc", "crane", "steadicam", "follow", "handheld"), None),
    (("dolly", "push", "pull", "zoom", "truck"), 0.8),
    (("pan", "tilt"), 0.15),
    (("static", "none", "locked"), 0.05),
)


def max_camera_travel_for_move(camera_movement):
    """Maximum camera translation (m) a movement tag permits; None = unlimited (tracking-style moves)."""
    move = str(camera_movement or "static").strip().lower()
    for keywords, limit in CAMERA_MAX_TRAVEL_BY_MOVE_M:
        if any(k in move for k in keywords):
            return limit
    return 0.8


def _dist3(a, b):
    return math.sqrt(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)))


def stabilize_camera_path(cam_kfs, actor_eyes_by_frame, camera_movement, min_actor_dist=CAMERA_MIN_ACTOR_DIST_M):
    """Validates a keyframed camera path and, if unsafe, converts it to a fixed-position pan-follow.

    cam_kfs: [(frame, cam_xyz, target_xyz), ...] sorted by frame (first = start, last = end).
    actor_eyes_by_frame: {frame: [eye_xyz, ...]} for visible characters at the keyframe frames.
    Unsafe = any camera keyframe or segment midpoint within min_actor_dist of a character eye,
    or total travel exceeding what the movement tag permits.
    Returns (new_cam_kfs, reason) — reason is None when the path was already safe. The fixed
    position is the keyframe position with the greatest clearance to all characters; targets
    (aim) are kept, so the camera pans to follow the action.
    """
    if len(cam_kfs) < 2:
        return cam_kfs, None
    all_eyes = [e for eyes in actor_eyes_by_frame.values() for e in eyes]

    def clearance(pos, frame=None):
        eyes = actor_eyes_by_frame.get(frame, all_eyes) if frame is not None else all_eyes
        return min((_dist3(pos, e) for e in eyes), default=float("inf"))

    reason = None
    for f, cam, _ in cam_kfs:
        if clearance(cam, f) < min_actor_dist:
            reason = f"camera within {min_actor_dist:.2f}m of a character at frame {f}"
            break
    if reason is None:
        for (f0, c0, _), (f1, c1, _) in zip(cam_kfs, cam_kfs[1:]):
            mid = tuple((float(a) + float(b)) * 0.5 for a, b in zip(c0, c1))
            mid_eyes = actor_eyes_by_frame.get(int(round((f0 + f1) / 2.0)))
            mid_clear = min((_dist3(mid, e) for e in mid_eyes), default=float("inf")) if mid_eyes else clearance(mid)
            if mid_clear < min_actor_dist:
                reason = f"camera path passes within {min_actor_dist:.2f}m of a character between frames {f0}-{f1}"
                break
    if reason is None:
        travel_limit = max_camera_travel_for_move(camera_movement)
        travel = sum(_dist3(a[1], b[1]) for a, b in zip(cam_kfs, cam_kfs[1:]))
        if travel_limit is not None and travel > travel_limit:
            reason = f"camera travels {travel:.2f}m but '{camera_movement}' permits {travel_limit:.2f}m"
    if reason is None:
        return cam_kfs, None

    fixed = max((kf[1] for kf in cam_kfs), key=lambda pos: (clearance(pos), -abs(float(pos[2]) - 1.5)))
    return [(f, tuple(fixed), tgt) for f, _, tgt in cam_kfs], reason


def derive_pan_direction(cam_start, target_start, cam_end, target_end, min_deg=2.0):
    """Screen-space pan direction actually performed by a camera: 'pan_left', 'pan_right', or None (< min_deg).

    Uses the horizontal aim heading (camera -> target). A counter-clockwise turn seen from above is a pan left.
    """
    def heading(cam, tgt):
        return math.degrees(math.atan2(float(tgt[1]) - float(cam[1]), float(tgt[0]) - float(cam[0])))

    delta = (heading(cam_end, target_end) - heading(cam_start, target_start) + 180.0) % 360.0 - 180.0
    if abs(delta) < min_deg:
        return None
    return "pan_left" if delta > 0 else "pan_right"


def compute_pan_shift_m(fwd_len, lens_mm=None, sensor_width_mm=36.0):
    """Lateral (target_shift_m, cam_shift_m) for a subtle pan_left/pan_right on a stationary subject.

    Scales proportionally to the world-space horizontal half-width so long-lens close-ups (e.g. 85mm at 1.35m)
    do not pan the subject off the frame edge, while wide lenses retain the full 0.36m/0.10m sweep.
    """
    if lens_mm is None:
        return 0.36, 0.10
    half_w_m = max(0.15, float(fwd_len)) * (float(sensor_width_mm) * 0.5 / max(18.0, float(lens_mm)))
    return round(min(0.36, half_w_m * 0.42), 4), round(min(0.10, half_w_m * 0.12), 4)


def _project_pinhole_ndc(cam_xyz, target_xyz, pt_xyz, lens_mm, sensor_width_mm=36.0):
    """Pure 16:9 pinhole projection returning (ndc_x, ndc_y, depth_m) without requiring bpy."""
    fx = float(target_xyz[0]) - float(cam_xyz[0])
    fy = float(target_xyz[1]) - float(cam_xyz[1])
    fz = float(target_xyz[2]) - float(cam_xyz[2])
    fl = math.sqrt(fx * fx + fy * fy + fz * fz)
    if fl < 1e-6:
        return 0.5, 0.5, 0.0
    fx, fy, fz = fx / fl, fy / fl, fz / fl
    # right = normalize(forward x world_up(0,0,1)) = (fy, -fx, 0)
    rx, ry, rz = fy, -fx, 0.0
    rl = math.sqrt(rx * rx + ry * ry)
    if rl < 1e-6:
        rx, ry, rz = 1.0, 0.0, 0.0
    else:
        rx, ry = rx / rl, ry / rl
    # up = right x forward
    ux = ry * fz - rz * fy
    uy = rz * fx - rx * fz
    uz = rx * fy - ry * fx

    dx = float(pt_xyz[0]) - float(cam_xyz[0])
    dy = float(pt_xyz[1]) - float(cam_xyz[1])
    dz = float(pt_xyz[2]) - float(cam_xyz[2])
    zc = dx * fx + dy * fy + dz * fz
    if zc <= 0.01:
        return -1.0, -1.0, zc
    xc = dx * rx + dy * ry + dz * rz
    yc = dx * ux + dy * uy + dz * uz
    half_tan_x = (float(sensor_width_mm) * 0.5) / max(1.0, float(lens_mm))
    half_tan_y = half_tan_x * (9.0 / 16.0)
    nx = 0.5 + (xc / zc) / (2.0 * half_tan_x)
    ny = 0.5 + (yc / zc) / (2.0 * half_tan_y)
    return nx, ny, zc


def solve_close_dialogue_pair_framing(
    shot_type,
    speaker_xyz,
    partner_xyz,
    room_bounds=None,
    requested_lens=None,
    max_speaker_dist_m=2.0,
    min_lens_mm=50.0,
    vertical_angle=None,
):
    """Solves a close conversational 2S or OTS camera (cam_xyz, target_xyz, lens_mm) for on-screen spoken dialogue.

    Returns (cam_xyz, target_xyz, lens_mm) ONLY when BOTH speaker_xyz and partner_xyz fit comfortably inside the
    16:9 frame at lens_mm >= min_lens_mm (50mm) AND _dist3(cam_xyz, speaker_xyz) <= max_speaker_dist_m (2.0m).
    Returns None whenever actor separation is too wide, instructing the caller to upgrade the shot to an isolated
    50mm MCU on the speaking character so video diffusion models never hallucinate duplicate foreground speakers.
    """
    stype = str(shot_type or "").strip().upper()
    if stype not in ("2S", "OTS") or speaker_xyz is None or partner_xyz is None:
        return None

    sx, sy, sz = float(speaker_xyz[0]), float(speaker_xyz[1]), float(speaker_xyz[2])
    px, py, pz = float(partner_xyz[0]), float(partner_xyz[1]), float(partner_xyz[2])
    dx, dy = px - sx, py - sy
    horiz_sep = math.hypot(dx, dy)
    if horiz_sep < 0.05:
        return None

    lens = max(float(requested_lens or min_lens_mm), float(min_lens_mm))
    lx, ly = dx / horiz_sep, dy / horiz_sep
    perp_a = (-ly, lx)
    perp_b = (ly, -lx)

    if isinstance(room_bounds, (tuple, list)) and len(room_bounds) >= 4:
        min_rx = float(room_bounds[0]) + 0.12
        max_rx = float(room_bounds[1]) - 0.12
        min_ry = float(room_bounds[2]) + 0.12
        max_ry = float(room_bounds[3]) - 0.12
    elif isinstance(room_bounds, dict):
        min_rx = float(room_bounds.get("min_x", -100.0)) + 0.12
        max_rx = float(room_bounds.get("max_x", 100.0)) - 0.12
        min_ry = float(room_bounds.get("min_y", -100.0)) + 0.12
        max_ry = float(room_bounds.get("max_y", 100.0)) - 0.12
    else:
        min_rx, max_rx, min_ry, max_ry = -100.0, 100.0, -100.0, 100.0

    v_ang = str(vertical_angle or "").strip().lower()
    z_cam_delta = -0.16 if v_ang == "low" else (0.14 if v_ang == "high" else -0.06)

    def _in_bounds(cx, cy):
        return (min_rx <= cx <= max_rx) and (min_ry <= cy <= max_ry)

    if stype == "2S":
        mx, my, mz = (sx + px) * 0.5, (sy + py) * 0.5, (sz + pz) * 0.5
        # Prefer the perpendicular side facing toward room center (0, 0)
        to_center_a = perp_a[0] * (-mx) + perp_a[1] * (-my)
        to_center_b = perp_b[0] * (-mx) + perp_b[1] * (-my)
        perps = [perp_a, perp_b] if to_center_a >= to_center_b else [perp_b, perp_a]

        cam_z = mz + z_cam_delta
        tgt_z = mz - 0.12
        dz_spk = cam_z - sz
        max_horiz_spk = math.sqrt(max(0.0, (float(max_speaker_dist_m) - 0.015) ** 2 - dz_spk * dz_spk))
        if max_horiz_spk <= horiz_sep * 0.5 + 0.05:
            return None

        d_perp_max = math.sqrt(max(0.0, max_horiz_spk * max_horiz_spk - (horiz_sep * 0.5) ** 2))
        d_candidates = sorted(
            {round(d, 4) for d in (d_perp_max, d_perp_max - 0.12, d_perp_max - 0.25, 1.85, 1.70, 1.55) if 1.15 <= d <= d_perp_max + 1e-6},
            reverse=True,
        )
        for pvx, pvy in perps:
            for along_frac in (0.0, -0.16, 0.16):
                for d_perp in d_candidates:
                    cx = mx + pvx * d_perp + lx * (horiz_sep * along_frac)
                    cy = my + pvy * d_perp + ly * (horiz_sep * along_frac)
                    if not _in_bounds(cx, cy):
                        continue
                    cam_cand = (cx, cy, cam_z)
                    tgt_cand = (mx, my, tgt_z)
                    if _dist3(cam_cand, speaker_xyz) > float(max_speaker_dist_m) + 1e-6:
                        continue
                    if _dist3(cam_cand, partner_xyz) < 0.80 or _dist3(cam_cand, speaker_xyz) < 0.80:
                        continue
                    snx, sny, szd = _project_pinhole_ndc(cam_cand, tgt_cand, speaker_xyz, lens)
                    pnx, pny, pzd = _project_pinhole_ndc(cam_cand, tgt_cand, partner_xyz, lens)
                    if (
                        szd >= 0.80
                        and pzd >= 0.80
                        and 0.12 <= snx <= 0.88
                        and 0.12 <= pnx <= 0.88
                        and 0.14 <= sny <= 0.86
                        and 0.14 <= pny <= 0.86
                        and abs(snx - pnx) >= 0.16
                    ):
                        return cam_cand, tgt_cand, lens
        return None

    # stype == "OTS": place camera behind & slightly beside partner, looking past partner's shoulder at speaker
    to_center_a = perp_a[0] * (-px) + perp_a[1] * (-py)
    to_center_b = perp_b[0] * (-px) + perp_b[1] * (-py)
    perps = [perp_a, perp_b] if to_center_a >= to_center_b else [perp_b, perp_a]
    cam_z = pz * 0.55 + sz * 0.45 + (z_cam_delta * 0.6)
    tgt_z = (sz * 0.65 + pz * 0.35) - 0.08

    for pvx, pvy in perps:
        for back_m in (0.78, 0.70, 0.86, 0.64):
            for lat_m in (0.32, 0.38, 0.26, 0.44):
                cx = px + lx * back_m + pvx * lat_m
                cy = py + ly * back_m + pvy * lat_m
                if not _in_bounds(cx, cy):
                    continue
                cam_cand = (cx, cy, cam_z)
                if _dist3(cam_cand, speaker_xyz) > float(max_speaker_dist_m) + 1e-6:
                    continue
                if _dist3(cam_cand, partner_xyz) < 0.68:
                    continue
                tgt_cand = (sx * 0.56 + px * 0.44, sy * 0.56 + py * 0.44, tgt_z)
                snx, sny, szd = _project_pinhole_ndc(cam_cand, tgt_cand, speaker_xyz, lens)
                pnx, pny, pzd = _project_pinhole_ndc(cam_cand, tgt_cand, partner_xyz, lens)
                if (
                    szd >= 0.90
                    and pzd >= 0.68
                    and 0.12 <= snx <= 0.88
                    and 0.10 <= pnx <= 0.90
                    and 0.14 <= sny <= 0.86
                    and 0.14 <= pny <= 0.86
                    and abs(snx - pnx) >= 0.10
                ):
                    return cam_cand, tgt_cand, lens
    return None


def rewrite_visual_details_for_speaker_mcu(visual_details, speaker_id, other_char_ids=()):
    """Rewrites wide / two-shot / OTS visual_details into an isolated speaker MCU description."""
    spk_clean = str(speaker_id or "").strip()
    spk_title = spk_clean.replace("_", " ").title() if spk_clean else "Speaker"
    raw = str(visual_details or "").strip()
    if not raw:
        return f"Medium close-up of {spk_title}."

    other_tokens = [
        str(cid).strip().replace("_", " ")
        for cid in (other_char_ids or ())
        if str(cid or "").strip() and str(cid).strip().upper() != spk_clean.upper()
    ]

    wide_header_re = re.compile(
        r"^(?:(?:eye[\s-]+level|low[\s-]+angle|high[\s-]+angle)\s+)?"
        r"(?:(?:three[\s-]+quarter\s+(?:front|back)\s+|profile\s+|frontal\s+|tight\s+|wide\s+|medium\s+)*"
        r"(?:extreme\s+wide\s+shot|wide\s+(?:establishing\s+|master\s+)?shot|medium[\s-]+wide\s+shot|"
        r"medium[\s-]+long\s+shot|full\s+shot|two[\s-]*shot|over[\s-]*the[\s-]*shoulder(?:\s+shot)?))"
        r"(?:\s+(?:across|past|over|behind|toward|of)\s+[^.:;]+?)?(?:[:.]\s*|\s+as\s+)",
        flags=re.IGNORECASE,
    )

    # Split into sentences and drop pure framing header sentences or sentences exclusively about non-speaker actors
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw) if s.strip()]
    cleaned_sentences = []
    for sent in sentences:
        stripped = wide_header_re.sub("", sent).strip()
        if not stripped:
            continue
        # Drop standalone framing-only sentences (e.g. "Eye-level profile medium two-shot across the counter.")
        if re.match(
            r"^(?:(?:eye[\s-]+level|low[\s-]+angle|high[\s-]+angle)\s+)?(?:[a-z-]+\s+){0,5}(?:two[\s-]*shot|over[\s-]*the[\s-]*shoulder|wide\s+shot|medium\s+wide\s+shot)\b[^,;:]*\.?$",
            stripped,
            flags=re.IGNORECASE,
        ):
            continue
        cleaned_sentences.append(stripped)

    def _mentions(text, token):
        return bool(token and re.search(rf"\b{re.escape(token)}\b", text, flags=re.IGNORECASE))

    spk_token = spk_clean.replace("_", " ")
    speaker_sentences = [s for s in cleaned_sentences if _mentions(s, spk_token)]
    kept = []
    source_list = speaker_sentences if speaker_sentences else cleaned_sentences
    for sent in source_list:
        s_mod = sent
        if _mentions(s_mod, spk_token) and other_tokens:
            for otok in other_tokens:
                # Trim trailing ", while <OtherChar> ..." clauses when speaker is in the leading clause
                m_while = re.search(
                    rf",?\s+while\s+(?:seated\s+|standing\s+)?{re.escape(otok)}\b.*$",
                    s_mod,
                    flags=re.IGNORECASE,
                )
                if m_while and _mentions(s_mod[:m_while.start()], spk_token):
                    punct = "." if s_mod.endswith(".") else ""
                    s_mod = s_mod[:m_while.start()].rstrip(" ,;") + punct
                # Trim leading "<OtherChar> ... while <Speaker> ..." clauses
                m_lead = re.match(
                    rf"^[^,;.]*?\b{re.escape(otok)}\b[^,;.]*?\bwhile\s+(.+)$",
                    s_mod,
                    flags=re.IGNORECASE,
                )
                if m_lead and _mentions(m_lead.group(1), spk_token):
                    s_mod = m_lead.group(1).strip()
        # Scrub any residual "two-shot" or "over-the-shoulder" wording inside a single-sentence description
        s_mod = re.sub(r"\btwo[\s-]*shot\b", "close framing", s_mod, flags=re.IGNORECASE)
        s_mod = re.sub(r"\bover[\s-]*the[\s-]*shoulder(?:\s+shot)?\b", "close framing", s_mod, flags=re.IGNORECASE)
        if s_mod:
            s_mod = s_mod[0].upper() + s_mod[1:]
            kept.append(s_mod)

    body = " ".join(kept).strip()
    if not body:
        return f"Medium close-up of {spk_title}."
    if body.lower().startswith("medium close-up"):
        return body
    return f"Medium close-up of {spk_title}: {body}"


def _seg_intersects_box_2d(a_xy, b_xy, box, t_min=0.06, t_max=0.88):
    """True if the open segment a_xy -> b_xy intersects box's XY footprint within t in [t_min, t_max]."""
    dx, dy = float(b_xy[0] - a_xy[0]), float(b_xy[1] - a_xy[1])
    t0, t1 = float(t_min), float(t_max)
    for p, q in (
        (-dx, float(a_xy[0]) - float(box["x_min"])),
        (dx, float(box["x_max"]) - float(a_xy[0])),
        (-dy, float(a_xy[1]) - float(box["y_min"])),
        (dy, float(box["y_max"]) - float(a_xy[1])),
    ):
        if abs(p) < 1e-9:
            if q < 0.0:
                return False
        else:
            r = q / p
            if p < 0.0:
                t0 = max(t0, r)
            else:
                t1 = min(t1, r)
            if t0 > t1:
                return False
    return True


def fit_wide_walk_camera(
    cam_loc,
    start_pts,
    mid_pts,
    end_pts,
    lens_mm,
    room_bounds,
    obstacle_boxes=None,
    sensor_width_mm=36.0,
    extra_pts=None,
    walker_pts=None,
    preferred_cam_xy=None,
):
    """Solves a fixed-tripod wide camera (cam_xyz, start_ft, mid_ft, end_ft, lens_mm) across a walk shot.

    1. Selects an unobstructed camera position within room_bounds (avoiding foreground furniture that would hide
       the walking trajectory, maintaining comfortable actor clearance and horizontal separation, and respecting
       the scene's establishing 180-degree hemisphere when unobstructed).
    2. Centers horizontal aim on each frame's visible actors, clamping mid_ft's heading monotonically between
       start_ft and end_ft so the camera never pans one way and whips back the other.
    3. Widens lens_mm (>= 16mm) so every actor (including lower legs/floor contact for walkers) stays inside
       the 16:9 frame at start, mid, and end frames.
    """
    s_pts = [tuple(float(v) for v in p) for p in (start_pts or [])]
    m_pts = [tuple(float(v) for v in p) for p in (mid_pts or s_pts)]
    e_pts = [tuple(float(v) for v in p) for p in (end_pts or s_pts)]
    w_pts_2d = [(float(p[0]), float(p[1])) for p in (walker_pts or [])]
    all_pts = s_pts + m_pts + e_pts + [tuple(float(v) for v in p) for p in (extra_pts or [])]
    cx0, cy0, cz0 = (float(cam_loc[0]), float(cam_loc[1]), float(cam_loc[2]))
    if not all_pts:
        return (cx0, cy0, cz0), (cx0, cy0 - 2.0, cz0 - 0.2), (cx0, cy0 - 2.0, cz0 - 0.2), (cx0, cy0 - 2.0, cz0 - 0.2), float(lens_mm)

    min_rx, max_rx, min_ry, max_ry = (float(v) for v in room_bounds)
    min_x_bound = max(-2.05, min_rx)
    max_x_bound = min(2.05, max_rx)

    acx = sum(p[0] for p in all_pts) / len(all_pts)
    acy = sum(p[1] for p in all_pts) / len(all_pts)
    vdx, vdy = cx0 - acx, cy0 - acy
    vd_len = math.hypot(vdx, vdy)
    ux, uy = (vdx / vd_len, vdy / vd_len) if vd_len > 0.05 else (0.0, 1.0)

    max_span = max(
        (math.hypot(a[0] - b[0], a[1] - b[1]) for i, a in enumerate(all_pts) for b in all_pts[i + 1:]),
        default=0.0,
    )
    max_actor_proj = max((p[0] - acx) * ux + (p[1] - acy) * uy for p in all_pts)
    desired_proj = max(vd_len, max_actor_proj + 1.85, max_span * 0.72 + 1.85)
    cam_z = max(1.36, min(2.20, cz0))
    obs_list = list(obstacle_boxes or [])

    def _inside_obstacle_footprint(px, py, pad=0.20, min_z=1.21):
        for obs in obs_list:
            if float(obs.get("z_max", 1.0)) < min_z:
                continue
            if (float(obs["x_min"]) - pad <= px <= float(obs["x_max"]) + pad
                    and float(obs["y_min"]) - pad <= py <= float(obs["y_max"]) + pad):
                return True
        return False

    cam_x, cam_y = max(min_x_bound, min(max_x_bound, cx0)), max(min_ry, min(max_ry, cy0))
    extra_dist = max(0.0, desired_proj - vd_len)
    for step in range(12, -1, -1):
        proj = vd_len + extra_dist * (step / 12.0)
        cand_x = max(min_x_bound, min(max_x_bound, acx + ux * proj))
        cand_y = max(min_ry, min(max_ry, acy + uy * proj))
        if not _inside_obstacle_footprint(cand_x, cand_y, pad=0.18, min_z=cam_z - 0.15):
            cam_x, cam_y = cand_x, cand_y
            break

    if obs_list or w_pts_2d or preferred_cam_xy is not None:
        base_x, base_y = cam_x, cam_y
        check_walk_2d = w_pts_2d if w_pts_2d else [(p[0], p[1]) for p in (m_pts + [tuple(float(v) for v in q) for q in (extra_pts or [])])]
        score_pts = all_pts + [(wx, wy, 1.58) for wx, wy in w_pts_2d]
        surfaces = [b for b in obs_list if b.get("kind", "surface") == "surface" and float(b.get("z_max", 1.0)) >= 0.45]
        tall_fg = [b for b in obs_list if float(b.get("z_max", 1.0)) >= 0.50]

        cands = [(base_x, base_y)]
        if preferred_cam_xy is not None:
            px0, py0 = float(preferred_cam_xy[0]), float(preferred_cam_xy[1])
            cands.append((max(min_rx, min(max_rx, px0)), max(min_ry, min(max_ry, py0))))
        for f in (-0.80, -0.65, -0.50, -0.35, -0.20, 0.0, 0.20, 0.35, 0.50, 0.65, 0.80):
            gx = min_rx + (max_rx - min_rx) * (f * 0.5 + 0.5)
            gy = min_ry + (max_ry - min_ry) * (f * 0.5 + 0.5)
            for inset in (0.0, 0.55):
                cands.append((gx, min_ry + inset))
                cands.append((gx, max_ry - inset))
                cands.append((min_rx + inset, gy))
                cands.append((max_rx - inset, gy))

        pref_dx, pref_dy = (
            (float(preferred_cam_xy[0]) - acx, float(preferred_cam_xy[1]) - acy)
            if preferred_cam_xy is not None
            else (base_x - acx, base_y - acy)
        )
        pref_len = math.hypot(pref_dx, pref_dy) or 1.0

        best_cost = None
        for cx_c, cy_c in cands:
            if not (min_rx <= cx_c <= max_rx and min_ry <= cy_c <= max_ry):
                continue
            if _inside_obstacle_footprint(cx_c, cy_c, pad=0.22, min_z=0.35):
                continue
            min_d = min(math.hypot(cx_c - p[0], cy_c - p[1]) for p in score_pts)
            max_d = max(math.hypot(cx_c - p[0], cy_c - p[1]) for p in score_pts)
            if min_d < 1.30:
                continue

            w_occ = (
                sum(1 for wp in check_walk_2d if any(_seg_intersects_box_2d((cx_c, cy_c), wp, b, 0.06, 0.88) for b in surfaces))
                / max(1, len(check_walk_2d))
                if check_walk_2d and surfaces
                else 0.0
            )
            fg_occ = (
                sum(
                    1
                    for p in score_pts
                    if any(
                        _seg_intersects_box_2d(
                            (cx_c, cy_c),
                            (p[0], p[1]),
                            b,
                            0.03,
                            min(0.55, 1.35 / max(1.0, math.hypot(cx_c - p[0], cy_c - p[1]))),
                        )
                        for b in tall_fg
                    )
                )
                / max(1, len(score_pts))
                if tall_fg
                else 0.0
            )

            min_sin = 1.0
            for pts_frame in (s_pts, m_pts, e_pts):
                if len(pts_frame) >= 2:
                    px_d, py_d = pts_frame[1][0] - pts_frame[0][0], pts_frame[1][1] - pts_frame[0][1]
                    plen = math.hypot(px_d, py_d)
                    if plen > 0.25:
                        mx_f = 0.5 * (pts_frame[0][0] + pts_frame[1][0])
                        my_f = 0.5 * (pts_frame[0][1] + pts_frame[1][1])
                        vx_f, vy_f = mx_f - cx_c, my_f - cy_c
                        vlen_f = math.hypot(vx_f, vy_f) or 1.0
                        min_sin = min(min_sin, abs(vx_f * py_d - vy_f * px_d) / (vlen_f * plen))

            s_a = math.atan2(sum(p[1] for p in s_pts) / len(s_pts) - cy_c, sum(p[0] for p in s_pts) / len(s_pts) - cx_c)
            e_a = math.atan2(sum(p[1] for p in e_pts) / len(e_pts) - cy_c, sum(p[0] for p in e_pts) / len(e_pts) - cx_c)
            pan_rad = abs((e_a - s_a + math.pi) % (2.0 * math.pi) - math.pi)

            cdx, cdy = cx_c - acx, cy_c - acy
            clen = math.hypot(cdx, cdy) or 1.0
            axis_dot = (cdx * pref_dx + cdy * pref_dy) / (clen * pref_len)
            axis_pen = (18.0 if axis_dot < 0.0 else (3.5 * (1.0 - axis_dot))) if preferred_cam_xy is not None else (2.5 * (1.0 - axis_dot))

            dist_pen = 45.0 * max(0.0, 1.90 - min_d) ** 2 + 2.0 * max(0.0, max_d - 6.0)
            sep_pen = 32.0 * max(0.0, (0.55 - min_sin) / 0.55) ** 2
            pan_pen = 12.0 * max(0.0, pan_rad - 0.80) ** 2
            tie_pen = 0.25 * math.hypot(cx_c - base_x, cy_c - base_y)
            cost = 100.0 * w_occ + 75.0 * fg_occ + dist_pen + sep_pen + pan_pen + axis_pen + tie_pen
            if best_cost is None or cost < best_cost:
                best_cost = cost
                cam_x, cam_y = cx_c, cy_c

    tz_drop = 0.28 if w_pts_2d else 0.22

    def _aim_for_pts(pts):
        fcx = sum(p[0] for p in pts) / len(pts)
        fcy = sum(p[1] for p in pts) / len(pts)
        fcz = sum(p[2] for p in pts) / len(pts)
        dist = max(1.5, math.hypot(fcx - cam_x, fcy - cam_y))
        base_ang = math.atan2(fcy - cam_y, fcx - cam_x)
        if len(pts) >= 2:
            rels = [((math.atan2(p[1] - cam_y, p[0] - cam_x) - base_ang + math.pi) % (2.0 * math.pi) - math.pi) for p in pts]
            ang = base_ang + 0.5 * (min(rels) + max(rels))
        else:
            ang = base_ang
        return ang, fcz - tz_drop, dist

    s_ang, s_tz, s_dist = _aim_for_pts(s_pts)
    m_ang_raw, m_tz, m_dist = _aim_for_pts(m_pts)
    e_ang_raw, e_tz, e_dist = _aim_for_pts(e_pts)

    e_ang = s_ang + ((e_ang_raw - s_ang + math.pi) % (2.0 * math.pi) - math.pi)
    m_ang_unwrapped = s_ang + ((m_ang_raw - s_ang + math.pi) % (2.0 * math.pi) - math.pi)
    lo_ang, hi_ang = min(s_ang, e_ang), max(s_ang, e_ang)
    m_ang = max(lo_ang, min(hi_ang, m_ang_unwrapped))

    def _ft_from(ang, tz, dist):
        return (cam_x + math.cos(ang) * dist, cam_y + math.sin(ang) * dist, tz)

    s_ft = _ft_from(s_ang, s_tz, s_dist)
    m_ft = _ft_from(m_ang, m_tz, m_dist)
    e_ft = _ft_from(e_ang, e_tz, e_dist)

    half_w_eff = (float(sensor_width_mm) * 0.5) * 0.76
    half_h_eff = (float(sensor_width_mm) * (9.0 / 16.0) * 0.5) * 0.76
    fitted_lens = float(lens_mm)

    for pts, ft in ((s_pts, s_ft), (m_pts, m_ft), (e_pts, e_ft)):
        fx, fy, fz = ft[0] - cam_x, ft[1] - cam_y, ft[2] - cam_z
        fl = math.sqrt(fx * fx + fy * fy + fz * fz)
        if fl < 0.1:
            continue
        fx, fy, fz = fx / fl, fy / fl, fz / fl
        rx, ry = fy, -fx
        rl = math.hypot(rx, ry)
        rx, ry = (rx / rl, ry / rl) if rl > 0.01 else (1.0, 0.0)
        ux_c, uy_c, uz_c = -ry * fz, rx * fz, rx * fy - ry * fx
        ul = math.sqrt(ux_c * ux_c + uy_c * uy_c + uz_c * uz_c) or 1.0
        ux_c, uy_c, uz_c = ux_c / ul, uy_c / ul, uz_c / ul

        for ex, ey, ez in pts:
            lower_off = -1.25 if (w_pts_2d and ez >= 1.42) else -0.72
            for sz_off in (0.22, lower_off):
                dx, dy, dz = ex - cam_x, ey - cam_y, (ez + sz_off) - cam_z
                z_depth = dx * fx + dy * fy + dz * fz
                if z_depth <= 0.35:
                    continue
                x_ext = abs(dx * rx + dy * ry) + 0.44
                y_ext = abs(dx * ux_c + dy * uy_c + dz * uz_c) + 0.20
                fitted_lens = min(
                    fitted_lens,
                    (z_depth * half_w_eff) / max(x_ext, 0.10),
                    (z_depth * half_h_eff) / max(y_ext, 0.10),
                )

    fitted_lens = max(16.0, round(fitted_lens, 1))
    return (cam_x, cam_y, cam_z), s_ft, m_ft, e_ft, fitted_lens


def _is_backless_seat_object(chair_obj) -> bool:
    """Returns True for backless seats (stools, benches, ottomans, poufs) without a backrest."""
    if chair_obj is None:
        return False
    all_nodes = [chair_obj] + list(getattr(chair_obj, "children_recursive", []))
    texts = [
        str(getattr(chair_obj, "name", "") or "").lower(),
        str(chair_obj.get("asset_file") or "").lower() if hasattr(chair_obj, "get") else "",
        str(chair_obj.get("furniture_role") or "").lower() if hasattr(chair_obj, "get") else "",
    ] + [str(getattr(n, "name", "") or "").lower() for n in all_nodes]
    joined = " ".join(t for t in texts if t)
    if any(bk in joined for bk in ("backrest", "back_rest", "chairback", "chair_back", "headrest")):
        return False
    return any(kw in joined for kw in ("stool", "bench", "ottoman", "pouf"))


def measure_chair_seat_pan_z(chair_obj):
    """Measure the world-space seat cushion top Z of a backed chair from upward-facing center polygons.

    Returns None for flat proxy cubes, backless stools, or mock objects lacking mesh polygons.
    """
    if not bpy or chair_obj is None:
        return None
    ctx = getattr(bpy, "context", None)
    if ctx is None or not hasattr(ctx, "evaluated_depsgraph_get"):
        return None
    try:
        depsgraph = ctx.evaluated_depsgraph_get()
        if depsgraph is None:
            return None
        all_nodes = [chair_obj] + list(getattr(chair_obj, "children_recursive", []))
        chair_top_z = -1e9
        for node in all_nodes:
            if getattr(node, "type", None) != "MESH":
                continue
            bbox = getattr(node, "bound_box", None)
            if bbox:
                for corner in bbox:
                    wz = float((node.matrix_world @ Vector(corner)).z)
                    if wz > chair_top_z:
                        chair_top_z = wz
        if chair_top_z <= 0.45:
            return None

        cx = float(chair_obj.matrix_world.translation.x)
        cy = float(chair_obj.matrix_world.translation.y)
        max_z = min(0.65, chair_top_z - 0.15)
        if max_z < 0.25:
            return None

        up_polys = []
        for node in all_nodes:
            if getattr(node, "type", None) != "MESH":
                continue
            eval_obj = node.evaluated_get(depsgraph)
            eval_mesh = eval_obj.to_mesh()
            try:
                mw = eval_obj.matrix_world
                rot3 = mw.to_3x3()
                for poly in eval_mesh.polygons:
                    wn = (rot3 @ poly.normal).normalized()
                    if wn.z > 0.80:
                        wc = mw @ poly.center
                        if abs(wc.x - cx) < 0.18 and abs(wc.y - cy) < 0.18 and 0.25 <= wc.z <= max_z:
                            up_polys.append((float(wc.z), float(poly.area)))
            finally:
                eval_obj.to_mesh_clear()

        if len(up_polys) < 4:
            return None
        area_by_bin = {}
        for z_val, area_val in up_polys:
            z_bin = round(z_val * 100.0) / 100.0
            area_by_bin[z_bin] = area_by_bin.get(z_bin, 0.0) + area_val
        best_bin = max(area_by_bin.items(), key=lambda kv: kv[1])[0]
        return float(best_bin)
    except Exception:
        return None


def measure_evaluated_actor_z_bounds(actor_root):
    """Return evaluated world-space (z_min, z_max) across all mesh children of actor_root."""
    ctx = getattr(bpy, "context", None) if bpy else None
    if actor_root is None or ctx is None or not hasattr(ctx, "evaluated_depsgraph_get"):
        return None, None
    try:
        depsgraph = ctx.evaluated_depsgraph_get()
        if depsgraph is None:
            return None, None
        z_min = 1e9
        z_max = -1e9
        found = False
        for node in [actor_root] + list(getattr(actor_root, "children_recursive", [])):
            if getattr(node, "type", None) != "MESH":
                continue
            eval_obj = node.evaluated_get(depsgraph)
            bbox = getattr(eval_obj, "bound_box", None)
            if not bbox:
                continue
            mw = eval_obj.matrix_world
            for corner in bbox:
                wz = float((mw @ Vector(corner)).z)
                if wz < z_min:
                    z_min = wz
                if wz > z_max:
                    z_max = wz
                found = True
        return (z_min, z_max) if found else (None, None)
    except Exception:
        return None, None


def get_seat_height_for_zone(zone_loc, default_seat_z=0.48, zone_obj=None):
    """Determines the seat surface height (Z in world meters) for a seated action zone.
    Checks explicit seat_pan_z metadata, zone Z (> 0.1m), child 'seat' snap empties, or the top surface of
    backless stools/benches/ottomans matched to the zone."""
    zone_spz = None
    if zone_obj is not None and zone_obj.get("seat_pan_z") is not None:
        spz = float(zone_obj.get("seat_pan_z"))
        if 0.25 <= spz <= 0.98:
            zone_spz = spz

    chair_obj = None
    chair_spz = None
    seat_empty_z = None
    if bpy and (zone_loc is not None or zone_obj is not None):
        chair_obj = find_chair_for_zone(zone_loc, zone_obj=zone_obj)
        if chair_obj is not None:
            if chair_obj.get("seat_pan_z") is not None:
                cpz = float(chair_obj.get("seat_pan_z"))
                if 0.25 <= cpz <= 0.98:
                    chair_spz = cpz

            all_nodes = [chair_obj] + list(getattr(chair_obj, "children_recursive", []))
            for node in all_nodes:
                if getattr(node, "type", None) == "EMPTY":
                    sname = str(node.get("snap_name") or node.name or "").lower()
                    if sname == "seat" or sname.startswith("seat_"):
                        sz = float(node.matrix_world.translation.z)
                        if 0.25 <= sz <= 0.98:
                            seat_empty_z = sz
                            break

            z_max = -1e9
            found_mesh = False
            for node in all_nodes:
                if getattr(node, "type", None) == "MESH":
                    bbox = getattr(node, "bound_box", None)
                    if bbox:
                        for corner in bbox:
                            wz = float((node.matrix_world @ Vector(corner)).z)
                            if wz > z_max:
                                z_max = wz
                            found_mesh = True

            if not found_mesh and chair_obj.get("surface_top_z") is not None:
                z_max = float(chair_obj.get("surface_top_z"))
                found_mesh = True

            if (
                chair_spz is None
                and found_mesh
                and _is_backless_seat_object(chair_obj)
                and (0.32 <= z_max <= 0.98)
            ):
                if zone_spz is None or zone_spz < z_max - 0.12:
                    return float(z_max)

            if not _is_backless_seat_object(chair_obj):
                meas_pan_z = measure_chair_seat_pan_z(chair_obj)
                if meas_pan_z is not None and 0.28 <= meas_pan_z <= 0.65:
                    if zone_spz is None or abs(meas_pan_z - zone_spz) > 0.04:
                        return float(meas_pan_z)

    if zone_spz is not None:
        return zone_spz
    if zone_loc is not None and float(zone_loc.z) > 0.1:
        return float(zone_loc.z)
    if chair_spz is not None:
        return chair_spz
    if seat_empty_z is not None:
        return seat_empty_z

    return float(default_seat_z)


def measure_seated_contact_hip_z(actor_root, default_hip_z=0.83, contact_settle_m=0.020):
    """Evaluates the posed/deformed character mesh in world space to find the exact height
    of the underside of the buttocks/upper thighs relative to actor_root.location.z,
    adding contact_settle_m (2cm) so rounded buttocks sit flush inside dished/flat seats without floating."""
    if not bpy or actor_root is None:
        return float(default_hip_z)
    try:
        _safe_view_layer_update()
        depsgraph = bpy.context.evaluated_depsgraph_get() if hasattr(bpy.context, "evaluated_depsgraph_get") else None
        if depsgraph is None:
            return float(default_hip_z)

        root_loc = actor_root.matrix_world.translation
        min_rel_z = 1e9
        found = False
        all_nodes = [actor_root] + list(getattr(actor_root, "children_recursive", []))
        for node in all_nodes:
            if getattr(node, "type", None) != "MESH":
                continue
            eval_obj = node.evaluated_get(depsgraph)
            eval_mesh = eval_obj.to_mesh()
            try:
                mw = eval_obj.matrix_world
                for v in eval_mesh.vertices:
                    w_pt = mw @ v.co
                    if math.hypot(w_pt.x - root_loc.x, w_pt.y - root_loc.y) <= 0.18:
                        rel_z = float(w_pt.z - root_loc.z)
                        if 0.65 <= rel_z <= 0.96 and rel_z < min_rel_z:
                            min_rel_z = rel_z
                            found = True
            finally:
                eval_obj.to_mesh_clear()

        if found and 0.65 <= min_rel_z <= 0.96:
            return float(min_rel_z + contact_settle_m)
    except Exception as e:
        print(f"  ⚠️ measure_seated_contact_hip_z fallback ({e})")
    return float(default_hip_z)


_FURNITURE_CHAIR_KEYWORDS = (
    "stool",
    "chair",
    "armchair",
    "sofa",
    "couch",
    "bench",
    "ottoman",
    "recliner",
    "bed",
    "mattress",
)

_FURNITURE_SURFACE_KEYWORDS = (
    "table",
    "island",
    "counter",
    "desk",
    "cabinet",
    "cab",
    "cupboard",
    "sideboard",
    "credenza",
    "dresser",
    "bookshelf",
    "bookcase",
    "fridge",
    "refrigerator",
    "stove",
    "oven",
    "range",
    "dishwasher",
    "sink",
    "console",
    "podium",
    "lectern",
    "altar",
    "booth",
    "pedestal",
    "cart",
    "trolley",
    "crate",
    "trunk",
    "chest",
    "safe",
    "wastebasket",
    "trash",
    "radiator",
)

_FURNITURE_STRICT_IGNORE_TOKENS = frozenset((
    "floor",
    "ceiling",
    "wall",
    "baseboard",
    "molding",
    "wainscot",
    "window",
    "blinds",
    "sill",
    "door",
    "backdrop",
    "backsplash",
    "rug",
    "carpet",
    "mat",
))

_FURNITURE_PROP_IGNORE_TOKENS = frozenset((
    "painting",
    "picture",
    "clock",
    "switch",
    "outlet",
    "fixture",
    "pendant",
    "chandelier",
    "sconce",
    "bulb",
    "shade",
    "canopy",
    "cord",
    "hood",
    "flue",
    "shelf",
    "rack",
    "mug",
    "cup",
    "glass",
    "bottle",
    "plate",
    "bowl",
    "book",
    "folder",
    "notepad",
    "paper",
    "pencil",
    "pen",
    "kettle",
    "jar",
    "brace",
    "knife",
    "board",
    "shaker",
    "holder",
    "towel",
    "faucet",
    "handle",
    "knob",
    "burner",
    "grate",
))

_FURNITURE_CHAIR_TOKEN_SET = frozenset(_FURNITURE_CHAIR_KEYWORDS)
_FURNITURE_SURFACE_TOKEN_SET = frozenset(_FURNITURE_SURFACE_KEYWORDS)


def _tokenize_object_name(name):
    """Splits Blender object/root names on delimiters, digits, and CamelCase boundaries into lowercase word tokens."""
    if not name:
        return ()
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(name))
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", spaced)
    return tuple(tok for tok in re.split(r"[^a-zA-Z]+", spaced.lower()) if tok)


def classify_furniture_mesh_name(root_name, obj_name):
    """Classifies a scene mesh ('chair', 'surface', or None) using whole-token matching so tokens like 'mat',
    'board', or 'shelf' never accidentally reject 'DeskMaterial', 'Sideboard', or 'Bookshelf'."""
    obj_tokens = set(_tokenize_object_name(obj_name))
    root_tokens = set(_tokenize_object_name(root_name))
    all_tokens = obj_tokens | root_tokens

    if all_tokens & _FURNITURE_CHAIR_TOKEN_SET:
        return "chair"
    if obj_tokens & _FURNITURE_STRICT_IGNORE_TOKENS:
        return None
    obj_has_surface = bool(obj_tokens & _FURNITURE_SURFACE_TOKEN_SET) or ("waste" in obj_tokens and "basket" in obj_tokens)
    if (obj_tokens & _FURNITURE_PROP_IGNORE_TOKENS) and not obj_has_surface:
        return None
    if (all_tokens & _FURNITURE_SURFACE_TOKEN_SET) or ("waste" in all_tokens and "basket" in all_tokens):
        return "surface"
    return None


BED_EDGE_INSET_M = 0.13


def resolve_bed_edge_seat(zone_xy, zone_name, obstacle_boxes, room_bounds=None, chair_name="", inset_m=BED_EDGE_INSET_M):
    """Snaps a seated zone anchor onto the open outer mattress edge of a bed so calves hang clear of the frame."""
    if zone_xy is None or not obstacle_boxes:
        return None
    zx, zy = float(zone_xy[0]), float(zone_xy[1])
    chair_lower = str(chair_name or "").strip().lower()
    bed_box = None
    best_dist = float("inf")
    for box in obstacle_boxes:
        if box.get("kind") != "chair":
            continue
        dx = float(box["x_max"]) - float(box["x_min"])
        dy = float(box["y_max"]) - float(box["y_min"])
        if max(dx, dy) < 1.40 or min(dx, dy) < 0.80:
            continue
        box_name = str(box.get("name") or "")
        is_named_chair = bool(chair_lower and box_name.lower() == chair_lower)
        if not (set(_tokenize_object_name(box_name)) & {"bed", "mattress"}) and not is_named_chair:
            continue
        dx_d = max(float(box["x_min"]) - zx, 0.0, zx - float(box["x_max"]))
        dy_d = max(float(box["y_min"]) - zy, 0.0, zy - float(box["y_max"]))
        dist = math.hypot(dx_d, dy_d)
        if is_named_chair or dist <= 0.40:
            if dist < best_dist:
                best_dist = dist
                bed_box = box
    if bed_box is None:
        return None

    rx_min, rx_max, ry_min, ry_max = room_bounds if room_bounds else (-3.5, 3.5, -3.5, 3.5)
    x_min, x_max = float(bed_box["x_min"]), float(bed_box["x_max"])
    y_min, y_max = float(bed_box["y_min"]), float(bed_box["y_max"])
    dx = x_max - x_min
    dy = y_max - y_min
    clearances = {
        "south": y_min - float(ry_min),
        "north": float(ry_max) - y_max,
        "east": float(rx_max) - x_max,
        "west": x_min - float(rx_min),
    }

    z_tokens = set(_tokenize_object_name(zone_name))
    requested_edge = None
    if z_tokens & {"south", "foot"}:
        requested_edge = "south"
    elif "north" in z_tokens:
        requested_edge = "north"
    elif "east" in z_tokens:
        requested_edge = "east"
    elif "west" in z_tokens:
        requested_edge = "west"

    if requested_edge and clearances[requested_edge] >= 0.55:
        edge = requested_edge
    else:
        primary_pair = ("south", "north") if dy >= dx else ("east", "west")
        open_primary = [e for e in primary_pair if clearances[e] >= 0.55]
        if open_primary:
            edge = max(open_primary, key=lambda e: clearances[e])
        else:
            edge = max(clearances, key=lambda e: clearances[e])

    inset = float(inset_m)
    if edge == "south":
        px = max(x_min + 0.24, min(x_max - 0.24, zx))
        py = y_min + inset
        yaw_deg = 180.0
        lat_axis = (1.0, 0.0)
    elif edge == "north":
        px = max(x_min + 0.24, min(x_max - 0.24, zx))
        py = y_max - inset
        yaw_deg = 0.0
        lat_axis = (1.0, 0.0)
    elif edge == "east":
        px = x_max - inset
        py = max(y_min + 0.24, min(y_max - 0.24, zy))
        yaw_deg = 270.0
        lat_axis = (0.0, 1.0)
    else:
        px = x_min + inset
        py = max(y_min + 0.24, min(y_max - 0.24, zy))
        yaw_deg = 90.0
        lat_axis = (0.0, 1.0)

    return {
        "edge": edge,
        "xy": (px, py),
        "yaw_deg": yaw_deg,
        "lat_axis": lat_axis,
        "box": bed_box,
    }


def discover_furniture_obstacles(exclude_prefixes=("Char_", "Human", "CAM_")):
    """Scans scene meshes for solid floor-level furniture obstacles (tables, islands, counters, chairs, stools)."""
    chair_groups = {}
    surface_obstacles = []

    for obj in bpy.data.objects:
        if getattr(obj, "type", None) != "MESH":
            continue
        if obj.hide_render and obj.hide_viewport:
            continue
        if any(obj.name.startswith(p) for p in exclude_prefixes):
            continue

        root = obj
        while getattr(root, "parent", None) is not None:
            root = root.parent
        if any(root.name.startswith(p) for p in exclude_prefixes):
            continue

        f_kind = classify_furniture_mesh_name(root.name, obj.name)
        if f_kind is None:
            continue
        is_chair = f_kind == "chair"
        is_surface = f_kind == "surface"

        try:
            verts = getattr(getattr(obj, "data", None), "vertices", None) if is_chair else None
            if verts:
                corners = [obj.matrix_world @ v.co for v in verts]
            else:
                corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        except Exception:
            continue
        xs = [c.x for c in corners]
        ys = [c.y for c in corners]
        zs = [c.z for c in corners]
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        z0, z1 = min(zs), max(zs)
        dx = x1 - x0
        dy = y1 - y0

        if is_chair:
            if z1 < 0.25 or z0 > 0.85 or dx < 0.12 or dy < 0.12 or dx > 3.2 or dy > 3.2:
                continue
            grp = chair_groups.get(root.name)
            if grp is None:
                chair_groups[root.name] = {
                    "name": root.name,
                    "kind": "chair",
                    "obj": root,
                    "rest_loc": root.location.copy(),
                    "x_min": x0,
                    "x_max": x1,
                    "y_min": y0,
                    "y_max": y1,
                    "z_min": z0,
                    "z_max": z1,
                }
            else:
                grp["x_min"] = min(grp["x_min"], x0)
                grp["x_max"] = max(grp["x_max"], x1)
                grp["y_min"] = min(grp["y_min"], y0)
                grp["y_max"] = max(grp["y_max"], y1)
                grp["z_min"] = min(grp["z_min"], z0)
                grp["z_max"] = max(grp["z_max"], z1)
        elif is_surface:
            # Exclude overhead wall cabinets (z0 >= 1.15) and tiny tabletop items or whole-room shells
            if z0 >= 1.15 or z1 <= 0.30 or dx < 0.22 or dy < 0.22 or dx > 6.5 or dy > 6.5:
                continue
            surface_obstacles.append({
                "name": obj.name,
                "kind": "surface",
                "obj": obj,
                "rest_loc": obj.location.copy(),
                "x_min": x0,
                "x_max": x1,
                "y_min": y0,
                "y_max": y1,
                "z_min": z0,
                "z_max": z1,
            })

    return surface_obstacles + list(chair_groups.values())


def get_active_obstacle_boxes(obstacles):
    """Returns furniture obstacle bounding boxes updated for any per-frame object translation (e.g. chair pullback)."""
    active = []
    for obs in obstacles:
        dx = 0.0
        dy = 0.0
        obj = obs.get("obj")
        rest_loc = obs.get("rest_loc")
        if obj is not None and rest_loc is not None:
            try:
                dx = float(obj.location.x - rest_loc.x)
                dy = float(obj.location.y - rest_loc.y)
            except Exception:
                dx, dy = 0.0, 0.0
        active.append({
            "name": obs["name"],
            "kind": obs["kind"],
            "x_min": float(obs["x_min"]) + dx,
            "x_max": float(obs["x_max"]) + dx,
            "y_min": float(obs["y_min"]) + dy,
            "y_max": float(obs["y_max"]) + dy,
            "z_min": float(obs.get("z_min", 0.0)),
            "z_max": float(obs.get("z_max", 1.0)),
        })
    return active


def get_central_obstacle_bounds(obstacles):
    """Computes the union XY bounds of central interior tables/islands and their adjacent stools/chairs."""
    central_surfaces = []
    for obs in obstacles:
        if obs.get("kind") != "surface":
            continue
        cx = 0.5 * (obs["x_min"] + obs["x_max"])
        cy = 0.5 * (obs["y_min"] + obs["y_max"])
        dx = obs["x_max"] - obs["x_min"]
        dy = obs["y_max"] - obs["y_min"]
        # Central interior table/island/console (exclude small side tables or perimeter counters)
        if abs(cx) < 1.85 and abs(cy) < 1.55 and (dx >= 0.70 or dy >= 0.70):
            central_surfaces.append(obs)

    if not central_surfaces:
        return {
            "has_central": False,
            "sx_min": -0.80,
            "sx_max": 0.80,
            "sy_min": -0.55,
            "sy_max": 0.55,
            "cx_min": -0.85,
            "cx_max": 0.85,
            "cy_min": -0.65,
            "cy_max": 0.65,
        }

    sx_min = min(o["x_min"] for o in central_surfaces)
    sx_max = max(o["x_max"] for o in central_surfaces)
    sy_min = min(o["y_min"] for o in central_surfaces)
    sy_max = max(o["y_max"] for o in central_surfaces)

    cx_min, cx_max = sx_min, sx_max
    cy_min, cy_max = sy_min, sy_max
    for obs in obstacles:
        ox0, ox1 = obs["x_min"], obs["x_max"]
        oy0, oy1 = obs["y_min"], obs["y_max"]
        if (ox1 >= sx_min - 0.65 and ox0 <= sx_max + 0.65) and (oy1 >= sy_min - 0.65 and oy0 <= sy_max + 0.65):
            cx_min = min(cx_min, ox0)
            cx_max = max(cx_max, ox1)
            cy_min = min(cy_min, oy0)
            cy_max = max(cy_max, oy1)

    return {
        "has_central": True,
        "sx_min": sx_min,
        "sx_max": sx_max,
        "sy_min": sy_min,
        "sy_max": sy_max,
        "cx_min": cx_min,
        "cx_max": cx_max,
        "cy_min": cy_min,
        "cy_max": cy_max,
    }


def has_south_desk_obstacle(obstacles):
    """Returns True only if a desk/table surface obstacle actually exists in the south-center region."""
    for obs in obstacles:
        if obs.get("kind") != "surface":
            continue
        cx = 0.5 * (obs["x_min"] + obs["x_max"])
        cy = 0.5 * (obs["y_min"] + obs["y_max"])
        dx = obs["x_max"] - obs["x_min"]
        if -2.45 <= cy <= -1.15 and -0.90 <= cx <= 1.50 and 0.50 <= dx <= 2.40:
            return True
    return False


def find_furniture_collisions(x, y, obstacles, posture="standing", surface_pad=0.24, chair_pad=0.16):
    """Returns list of furniture obstacle dicts whose padded XY footprint contains (x, y)."""
    hits = []
    for obs in obstacles:
        kind = obs.get("kind", "surface")
        if posture == "sitting":
            if kind == "chair":
                continue
            pad = 0.14
        else:
            pad = chair_pad if kind == "chair" else surface_pad
        if (obs["x_min"] - pad) < x < (obs["x_max"] + pad) and (obs["y_min"] - pad) < y < (obs["y_max"] + pad):
            hits.append(obs)
    return hits


def resolve_collision_free_pos(
    pos,
    obstacles,
    posture="standing",
    room_bounds=None,
    prefer_xy=None,
    surface_pad=0.28,
    chair_pad=0.22,
):
    """If pos collides with any furniture obstacle, pushes it to the nearest collision-free floor coordinate."""
    check_s_pad = max(0.16, surface_pad - 0.03)
    check_c_pad = max(0.12, chair_pad - 0.03)
    hits = find_furniture_collisions(
        pos.x,
        pos.y,
        obstacles,
        posture=posture,
        surface_pad=check_s_pad,
        chair_pad=check_c_pad,
    )
    if not hits:
        return pos.copy()

    rx_min, rx_max, ry_min, ry_max = room_bounds if room_bounds else (-3.5, 3.5, -3.5, 3.5)
    candidates = []

    for obs in hits:
        pad = chair_pad if obs.get("kind") == "chair" else surface_pad
        candidates.extend([
            (obs["x_min"] - pad, pos.y),
            (obs["x_max"] + pad, pos.y),
            (pos.x, obs["y_min"] - pad),
            (pos.x, obs["y_max"] + pad),
            (obs["x_min"] - pad, obs["y_min"] - pad),
            (obs["x_max"] + pad, obs["y_min"] - pad),
            (obs["x_min"] - pad, obs["y_max"] + pad),
            (obs["x_max"] + pad, obs["y_max"] + pad),
        ])

    c_bounds = get_central_obstacle_bounds(obstacles)
    if c_bounds.get("has_central"):
        candidates.extend([
            (c_bounds["cx_min"] - surface_pad, pos.y),
            (c_bounds["cx_max"] + surface_pad, pos.y),
            (pos.x, c_bounds["cy_min"] - surface_pad),
            (pos.x, c_bounds["cy_max"] + surface_pad),
            (c_bounds["cx_min"] - surface_pad, c_bounds["cy_min"] - surface_pad),
            (c_bounds["cx_max"] + surface_pad, c_bounds["cy_min"] - surface_pad),
            (c_bounds["cx_min"] - surface_pad, c_bounds["cy_max"] + surface_pad),
            (c_bounds["cx_max"] + surface_pad, c_bounds["cy_max"] + surface_pad),
        ])

    for radius in (0.35, 0.55, 0.80, 1.10, 1.45, 1.85, 2.25):
        for angle_deg in range(0, 360, 30):
            rad = math.radians(angle_deg)
            candidates.append((pos.x + radius * math.cos(rad), pos.y + radius * math.sin(rad)))

    best_xy = None
    best_cost = float("inf")
    for cx, cy in candidates:
        cx_c = max(rx_min + 0.12, min(rx_max - 0.12, float(cx)))
        cy_c = max(ry_min + 0.12, min(ry_max - 0.12, float(cy)))
        if find_furniture_collisions(
            cx_c,
            cy_c,
            obstacles,
            posture=posture,
            surface_pad=check_s_pad,
            chair_pad=check_c_pad,
        ):
            continue
        cost = math.hypot(cx_c - pos.x, cy_c - pos.y)
        if prefer_xy is not None:
            cost += 0.15 * math.hypot(cx_c - prefer_xy[0], cy_c - prefer_xy[1])
        if cost < best_cost:
            best_cost = cost
            best_xy = (cx_c, cy_c)

    if best_xy is not None:
        return Vector((best_xy[0], best_xy[1], pos.z))
    return pos.copy()


def find_camera_to_target_obstruction(scene_obj, depsgraph, cam_loc, target_pts, check_chest=True):
    """Raycasts full distance from cam_loc to every target point (and chest point when requested).

    Ignores characters and zone empties so only real architectural/furniture obstacles are reported.
    Returns (hit_obj_name, distance_m) for the first obstruction or None if all rays are clear.
    """
    if not scene_obj or not depsgraph or not target_pts:
        return None
    for pt in target_pts:
        if pt is None:
            continue
        probe_targets = [pt]
        if check_chest:
            probe_targets.append(pt - Vector((0.0, 0.0, 0.30)))
        for t_pt in probe_targets:
            ray_vec = t_pt - cam_loc
            ray_len = ray_vec.length
            if ray_len <= 0.35:
                continue
            ray_dir = ray_vec * (1.0 / ray_len)
            cast_dist = max(0.10, ray_len - 0.28)
            hit, hit_loc, _n, _i, hit_obj, _m = scene_obj.ray_cast(
                depsgraph, cam_loc + ray_dir * 0.05, ray_dir, distance=cast_dist
            )
            if not hit or hit_obj is None or getattr(hit_obj, "hide_render", False):
                continue
            if hit_obj.name.startswith("Char_") or "Human" in hit_obj.name or hit_obj.get("is_action_zone"):
                continue
            return (hit_obj.name, round((hit_loc - cam_loc).length, 2))
    return None


def find_unobstructed_camera_pose(
    scene_obj,
    depsgraph,
    target_pts,
    primary_eye,
    subj_fwd,
    stype="MS",
    cam_z=1.55,
    lens_mm=50.0,
    room_bounds=None,
    active_obstacles=None,
    is_multi_target=False,
    max_talking_dist_m=None,
    frame_eye_groups=None,
):
    """Searches open-aisle and front-hemisphere candidate camera poses until LOS to target(s) is clear."""
    if not scene_obj or not depsgraph or primary_eye is None:
        return None

    extra_eyes = [p for p in target_pts if (p - primary_eye).length > 0.05] if target_pts else []
    if frame_eye_groups:
        for grp in frame_eye_groups:
            for p in grp:
                if p is not None and (p - primary_eye).length > 0.05:
                    extra_eyes.append(p)
    cands = generate_aisle_and_hemisphere_candidates(
        primary_eye,
        subj_fwd=subj_fwd,
        stype=stype,
        cam_z=cam_z,
        room_bounds=room_bounds,
        is_multi_target=is_multi_target,
        extra_eyes=extra_eyes,
    )
    if not cands:
        return None

    obs_list = active_obstacles or []
    best_pose = None
    best_rank = None

    for cx, cy, cz, base_score in cands:
        if obs_list and find_furniture_collisions(cx, cy, obs_list, posture="standing", surface_pad=0.14):
            continue
        cand_loc = Vector((cx, cy, cz))

        if is_multi_target and frame_eye_groups:
            clear_groups = 0
            clear_pts = []
            for grp in frame_eye_groups:
                if not grp:
                    continue
                if find_camera_to_target_obstruction(scene_obj, depsgraph, cand_loc, grp, check_chest=True) is None:
                    clear_groups += 1
                    clear_pts.extend(grp)
            if clear_groups == 0:
                continue
            # Prefer candidates clearing ALL motion frame groups (start + mid + end) and keeping safe distance (>=1.25m)
            end_clear = 1 if (frame_eye_groups[-1] and find_camera_to_target_obstruction(scene_obj, depsgraph, cand_loc, frame_eye_groups[-1], check_chest=False) is None) else 0
            all_grp_pts = [p for grp in frame_eye_groups for p in grp if p is not None]
            min_grp_d = min(((cand_loc - p).length for p in all_grp_pts), default=3.0)
            close_pen = 3.0 if min_grp_d < 1.25 else 0.0
            mean_d = sum((cand_loc - p).length for p in clear_pts) / max(1, len(clear_pts))
            rank = (-clear_groups, close_pen, -end_clear, abs(mean_d - 3.3) + base_score * 0.25)
        else:
            if find_camera_to_target_obstruction(scene_obj, depsgraph, cand_loc, [primary_eye], check_chest=True) is not None:
                continue
            clear_count = 1
            if is_multi_target and target_pts:
                for extra_pt in target_pts:
                    if extra_pt is None or (extra_pt - primary_eye).length <= 0.05:
                        continue
                    if find_camera_to_target_obstruction(scene_obj, depsgraph, cand_loc, [extra_pt], check_chest=True) is None:
                        clear_count += 1
            d_horiz = math.hypot(cx - primary_eye.x, cy - primary_eye.y)
            talk_pen = 5.0 if (max_talking_dist_m is not None and d_horiz > max_talking_dist_m) else 0.0
            fit_pen = 0.0
            if is_multi_target and target_pts and len(target_pts) >= 2:
                tgt_span = max(
                    ((a - b).length for i, a in enumerate(target_pts) if a is not None for b in target_pts[i + 1:] if b is not None),
                    default=0.0,
                )
                if tgt_span >= 2.2:
                    min_td = min(((cand_loc - p).length for p in target_pts if p is not None), default=3.0)
                    # Penalize standing too close to widely separated characters so 15-28mm can keep both in frame
                    desired_min = min(3.2, tgt_span * 0.55)
                    if min_td < desired_min:
                        fit_pen = (desired_min - min_td) * 3.0
            rank = (-clear_count, talk_pen, fit_pen + base_score)

        if best_rank is None or rank < best_rank:
            best_rank = rank
            best_pose = cand_loc

    if best_pose is None:
        return None

    if is_multi_target:
        vis_targets = target_pts or [primary_eye]
        mid_t = sum(vis_targets, Vector((0.0, 0.0, 0.0))) / len(vis_targets)
        ft_pt = mid_t - Vector((0.0, 0.0, 0.16))
        fitted_cam, fitted_ft, fitted_lens = fit_camera_to_targets(
            best_pose,
            ft_pt,
            vis_targets,
            min(float(lens_mm or 28.0), 28.0),
            allow_backup=True,
            room_bounds=room_bounds,
        )
        if find_camera_to_target_obstruction(scene_obj, depsgraph, fitted_cam, vis_targets, check_chest=True) is not None:
            fitted_cam, fitted_ft, fitted_lens = fit_camera_to_targets(
                best_pose,
                ft_pt,
                vis_targets,
                min(float(lens_mm or 28.0), 28.0),
                allow_backup=False,
                room_bounds=room_bounds,
            )
        return fitted_cam, fitted_ft, fitted_lens

    z_drop = 0.18 if str(stype).upper() in ("WS", "WIDE", "MWS") else (0.14 if str(stype).upper() == "MS" else 0.06)
    ft_pt = primary_eye - Vector((0.0, 0.0, z_drop))
    return best_pose, ft_pt, float(lens_mm or 50.0)




def resolve_character_zone_and_posture(char_info, sequence_scene, assigned_zones, available_zones, initial_beat_actors=None):
    """Determines the best action zone and posture (sitting vs standing) for a character."""
    char_id = char_info["id"].upper()
    dna = (char_info.get("dna_prompt") or "").lower()

    # 1. Check explicit posture/zone from character metadata, continuity_state initial beat, or relational blocking
    explicit_posture = char_info.get("posture")
    explicit_zone = char_info.get("zone")

    if initial_beat_actors and char_id in initial_beat_actors:
        actor_state = initial_beat_actors[char_id]
        if not explicit_zone:
            explicit_zone = actor_state.get("start_zone") or actor_state.get("zone")
        if not explicit_posture:
            explicit_posture = actor_state.get("posture")

    # Check relational blocking in sequence_scene if present
    if not explicit_zone and sequence_scene and isinstance(sequence_scene, dict):
        rel_blocking = sequence_scene.get("relational_blocking")
        if rel_blocking and isinstance(rel_blocking, dict):
            beats = rel_blocking.get("beats", [])
            if beats and isinstance(beats, list) and len(beats) > 0:
                first_actors = beats[0].get("actors", [])
                for actor in first_actors:
                    if actor.get("id", "").upper() == char_id or actor.get("actor_id", "").upper() == char_id:
                        if actor.get("zone"):
                            explicit_zone = actor.get("zone")
                        if actor.get("posture"):
                            explicit_posture = actor.get("posture")
                        break

    sitting_keywords = ["seated", "sitting", "armchair", "sofa", "couch", "slouching"]
    if explicit_posture:
        is_seated = normalize_posture(explicit_posture) == "sitting"
    else:
        is_seated = any(kw in dna for kw in sitting_keywords)

    chosen_zone_obj = None

    # Partition available_zones so semantic named zones are preferred over legacy ACTOR_A/B/ACTOR markers
    legacy_actor_names = {"actor_a", "actor_b", "actor_c", "actor_actor"}
    semantic_zones = {k: v for k, v in available_zones.items() if k.lower() not in legacy_actor_names}
    search_zone_pools = [semantic_zones, available_zones] if semantic_zones else [available_zones]

    # Try explicit zone lookup if specified in screenplay/blocking
    if explicit_zone:
        clean_exp_zone = explicit_zone.lower().strip("{}")
        for pool in search_zone_pools:
            for available_name, obj in pool.items():
                snap_name = str(obj.get("snap_name", "")).lower()
                obj_name = available_name.lower()
                if (clean_exp_zone == snap_name or clean_exp_zone == obj_name or
                    clean_exp_zone in obj_name or obj_name in clean_exp_zone):
                    if obj.name not in assigned_zones:
                        chosen_zone_obj = obj
                        break
            if chosen_zone_obj:
                break

    # If no explicit zone matched, match by archetype tags & posture (preferring semantic zones first)
    if not chosen_zone_obj:
        target_tag = "seated" if is_seated else "standing"
        for pool in search_zone_pools:
            for available_name, obj in pool.items():
                if obj.name in assigned_zones:
                    continue
                tags = obj.get("archetype_tags", [])
                if tags and any(target_tag in str(t).lower() or ("sit" in str(t).lower() if is_seated else "stand" in str(t).lower()) for t in tags):
                    chosen_zone_obj = obj
                    break
            if chosen_zone_obj:
                break

    # Fallback to posture-based zone name matching
    if not chosen_zone_obj:
        preferred_zone_names = (
            ["head_seat_zone", "armchair_zone", "sofa_zone", "at_sofa_zone", "foot_seat_zone", "table_seat", "ACTOR_B_zone", "seated_zone"]
            if is_seated else
            ["archway_zone", "door_zone", "entrance_zone", "sideboard_zone", "kitchen_counter_zone", "standing_zone", "ACTOR_A_zone", "ACTOR_C_zone"]
        )
        for zname in preferred_zone_names:
            for available_name, obj in available_zones.items():
                if (zname.lower() in available_name.lower()) and (obj.name not in assigned_zones):
                    chosen_zone_obj = obj
                    break
            if chosen_zone_obj:
                break

    # Final fallback: any unassigned zone
    if not chosen_zone_obj:
        for zname, obj in available_zones.items():
            if obj.name not in assigned_zones:
                chosen_zone_obj = obj
                break

    posture = "sitting" if is_seated else "standing"
    return chosen_zone_obj, posture


def discover_room_bounds(wall_margin=0.32):
    """Discovers safe interior camera XY bounds (min_x, max_x, min_y, max_y) from the scene Floor mesh."""
    default_bounds = (-3.55, 3.55, -3.55, 3.55)
    if not bpy or not getattr(bpy, "data", None):
        return default_bounds
    try:
        objs = getattr(bpy.data, "objects", None) or ()
        floor_obj = (
            objs.get("Floor") or objs.get("Floor_Main")
            if hasattr(objs, "get")
            else (
                next((o for o in objs if getattr(o, "name", None) == "Floor"), None)
                or next((o for o in objs if getattr(o, "name", None) == "Floor_Main"), None)
            )
        )
        if floor_obj is None:
            ignore_tokens = ("vestibule", "closet", "hall", "porch", "balcony", "exterior", "patio", "deck", "sub")
            best_area = 0.0
            for o in objs:
                if getattr(o, "type", None) != "MESH":
                    continue
                nl = str(getattr(o, "name", "") or "").lower()
                if "floor" not in nl or any(tok in nl for tok in ignore_tokens):
                    continue
                dims = getattr(o, "dimensions", None)
                if dims is not None:
                    area = float(dims.x) * float(dims.y)
                    if area > best_area:
                        best_area = area
                        floor_obj = o

        if floor_obj is not None:
            fx_min = fx_max = fy_min = fy_max = None
            bbox = getattr(floor_obj, "bound_box", None)
            mw = getattr(floor_obj, "matrix_world", None)
            if bbox and mw is not None:
                pts = [mw @ Vector((c[0], c[1], c[2])) for c in bbox]
                xs = [float(p.x) for p in pts]
                ys = [float(p.y) for p in pts]
                fx_min, fx_max = min(xs), max(xs)
                fy_min, fy_max = min(ys), max(ys)
            elif hasattr(floor_obj, "dimensions"):
                fx = float(floor_obj.dimensions.x)
                fy = float(floor_obj.dimensions.y)
                cx = float(floor_obj.location.x)
                cy = float(floor_obj.location.y)
                fx_min, fx_max = cx - fx * 0.5, cx + fx * 0.5
                fy_min, fy_max = cy - fy * 0.5, cy + fy * 0.5

            if (
                fx_min is not None
                and (fx_max - fx_min) > 2.0
                and (fy_max - fy_min) > 2.0
            ):
                return (
                    round(fx_min + wall_margin, 3),
                    round(fx_max - wall_margin, 3),
                    round(fy_min + wall_margin, 3),
                    round(fy_max - wall_margin, 3),
                )
    except Exception:
        pass
    return default_bounds


def fit_camera_to_targets(cam_loc, target_pos, target_eyes, lens_mm, sensor_width_mm=36.0, allow_backup=True, room_bounds=None):
    """
    Ensures all character positions in target_eyes fit comfortably inside the 16:9 camera frustum
    by backing the camera up within room bounds and widening the lens if necessary.
    """
    if not target_eyes:
        return cam_loc, target_pos, lens_mm

    min_rx, max_rx, min_ry, max_ry = room_bounds or discover_room_bounds()
    orig_cam_loc = cam_loc.copy()

    # Center look-at target on the centroid of the characters' upper bodies
    centroid_eye = sum(target_eyes, Vector((0, 0, 0))) / len(target_eyes)
    base_target_z = centroid_eye.z - 0.22
    target_pos = Vector((centroid_eye.x, centroid_eye.y, base_target_z))

    # Measure maximum horizontal spread across all target eye positions
    max_span = 0.0
    for i in range(len(target_eyes)):
        for j in range(i + 1, len(target_eyes)):
            d = Vector((target_eyes[i].x - target_eyes[j].x, target_eyes[i].y - target_eyes[j].y, 0.0)).length
            if d > max_span:
                max_span = d

    # Back the camera up along the horizontal view direction when characters are spread across the room
    view_xy = Vector((cam_loc.x - target_pos.x, cam_loc.y - target_pos.y, 0.0))
    if view_xy.length > 0.05:
        view_dir_xy = view_xy.normalized()
    else:
        view_dir_xy = Vector((0.0, -1.0, 0.0))

    # Keep cameras inside perimeter furniture / server racks (|x| <= 2.05) and room bounds
    max_x_bound = min(2.05, max_rx)
    min_x_bound = max(-2.05, min_rx)
    if allow_backup:
        desired_dist = max(view_xy.length, max_span * 0.72 + 1.85)
        backed_loc = Vector((
            max(min_x_bound, min(max_x_bound, target_pos.x + view_dir_xy.x * desired_dist)),
            max(min_ry, min(max_ry, target_pos.y + view_dir_xy.y * desired_dist)),
            max(0.85, min(2.45, cam_loc.z))
        ))
        cam_loc = backed_loc
    else:
        cam_loc = Vector((
            max(min_x_bound, min(max_x_bound, cam_loc.x)),
            max(min_ry, min(max_ry, cam_loc.y)),
            max(0.85, min(2.45, cam_loc.z))
        ))

    def _aim_and_fit(cand_cam, tgt_z, base_lens):
        cand_target = Vector((centroid_eye.x, centroid_eye.y, tgt_z))
        # Center the horizontal angular span of target_eyes from cand_cam so a near foreground
        # character and a far background character have equal horizontal screen margins.
        if len(target_eyes) >= 2:
            base_dx = cand_target.x - cand_cam.x
            base_dy = cand_target.y - cand_cam.y
            base_dist = math.hypot(base_dx, base_dy)
            if base_dist > 0.10:
                base_ang = math.atan2(base_dy, base_dx)
                rel_angs = []
                for pt in target_eyes:
                    ang = math.atan2(pt.y - cand_cam.y, pt.x - cand_cam.x)
                    diff = (ang - base_ang + math.pi) % (2.0 * math.pi) - math.pi
                    rel_angs.append(diff)
                mid_ang = base_ang + 0.5 * (min(rel_angs) + max(rel_angs))
                cand_target = Vector((
                    cand_cam.x + math.cos(mid_ang) * base_dist,
                    cand_cam.y + math.sin(mid_ang) * base_dist,
                    tgt_z,
                ))

        fwd = cand_target - cand_cam
        if fwd.length < 0.1:
            return cand_cam, cand_target, float(base_lens), False
        fwd.normalize()
        right = fwd.cross(Vector((0.0, 0.0, 1.0)))
        if right.length < 0.01:
            right = Vector((1.0, 0.0, 0.0))
        else:
            right.normalize()
        up = right.cross(fwd).normalized()

        # Keep all characters inside the central 74% of the 16:9 frame (ndc in [0.13, 0.87])
        half_w_eff = (sensor_width_mm * 0.5) * 0.74
        half_h_eff = (sensor_width_mm * (9.0 / 16.0) * 0.5) * 0.74

        fitted_lens = float(base_lens)
        for eye_pt in target_eyes:
            # Check head top and hip/torso bottom with horizontal shoulder padding (0.48m)
            for sample_pt in (eye_pt + Vector((0, 0, 0.22)), eye_pt - Vector((0, 0, 0.72))):
                rel = sample_pt - cand_cam
                z_depth = rel.dot(fwd)
                if z_depth <= 0.35:
                    continue
                x_ext = abs(rel.dot(right)) + 0.48
                y_ext = abs(rel.dot(up)) + 0.20
                max_lens_x = (z_depth * half_w_eff) / max(x_ext, 0.10)
                max_lens_y = (z_depth * half_h_eff) / max(y_ext, 0.10)
                fitted_lens = min(fitted_lens, max_lens_x, max_lens_y)

        fitted_lens = max(15.0, round(fitted_lens, 1))
        all_inside = True
        for eye_pt in target_eyes:
            nx, ny, depth = _project_pinhole_ndc(
                (cand_cam.x, cand_cam.y, cand_cam.z),
                (cand_target.x, cand_target.y, cand_target.z),
                (eye_pt.x, eye_pt.y, eye_pt.z),
                fitted_lens,
                sensor_width_mm=sensor_width_mm,
            )
            if depth <= 0.35 or nx < 0.06 or nx > 0.94 or ny < 0.06 or ny > 0.94:
                all_inside = False
                break
        return cand_cam, cand_target, fitted_lens, all_inside

    best_cam, best_target, best_lens, best_inside = _aim_and_fit(cam_loc, base_target_z, lens_mm)
    if allow_backup and not best_inside and len(target_eyes) >= 2:
        pad_x = min(0.25, max(0.05, (max_rx - min_rx) * 0.04))
        pad_y = min(0.25, max(0.05, (max_ry - min_ry) * 0.04))
        corner_cands = [
            Vector((min_rx + pad_x, min_ry + pad_y, cam_loc.z)),
            Vector((max_rx - pad_x, min_ry + pad_y, cam_loc.z)),
            Vector((min_rx + pad_x, max_ry - pad_y, cam_loc.z)),
            Vector((max_rx - pad_x, max_ry - pad_y, cam_loc.z)),
        ]
        scored = []
        for cc in corner_cands:
            c_cam, c_tgt, c_lens, c_inside = _aim_and_fit(cc, base_target_z, lens_mm)
            if c_inside:
                dist_orig = (c_cam - orig_cam_loc).length
                scored.append((c_lens, -dist_orig, c_cam, c_tgt, c_lens))
        if scored:
            scored.sort(reverse=True)
            _, _, best_cam, best_target, best_lens = scored[0]
    return best_cam, best_target, best_lens


def resolve_master_wide_frame0_pose(
    preset_loc,
    preset_target,
    room_bounds,
    default_lens=24.0,
    preset_lens=None,
):
    """Computes an interior-clamped Frame 0 (location, target, lens_mm) for CAM_Master_Wide."""
    min_rx, max_rx, min_ry, max_ry = room_bounds
    cx = (min_rx + max_rx) * 0.5
    cy_mid = (min_ry + max_ry) * 0.5

    if preset_loc is not None and preset_target is not None:
        loc = preset_loc.copy()
        tgt = preset_target.copy()
    else:
        loc = Vector((cx, min_ry + 0.15, 1.65))
        tgt = Vector((cx, cy_mid + 0.25, 1.12))

    loc = Vector((
        max(min_rx + 0.05, min(max_rx - 0.05, float(loc.x))),
        max(min_ry + 0.05, min(max_ry - 0.05, float(loc.y))),
        max(0.85, min(2.50, float(loc.z))),
    ))
    lens = (
        float(preset_lens)
        if (preset_lens is not None and 15.0 <= float(preset_lens) <= 35.0)
        else float(default_lens)
    )
    return loc, tgt, lens


def compute_cinematic_framing(
    shot_type,
    subject_pos,
    partner_pos,
    scene_center,
    lens_mm=50.0,
    subject_yaw=None,
    partner_yaw=None,
    prop_size=None,
    visual_details="",
    extra_target_eyes=None,
    subject_torso_yaw=None,
    prop_fwd=None,
    room_bounds=None,
    camera_angle=None,
    vertical_angle=None,
    shot_index=0,
    prop_shot_type=None,
):
    """Computes camera location, FT location, and fitted lens for standard cinematic shot types."""
    stype = shot_type.upper()
    target_pos = subject_pos.copy()
    min_rx, max_rx, min_ry, max_ry = room_bounds or discover_room_bounds()

    # Horizontal vector from partner to subject
    if partner_pos and (Vector((subject_pos.x - partner_pos.x, subject_pos.y - partner_pos.y, 0))).length > 0.1:
        diff = subject_pos - partner_pos
        pair_mid = (subject_pos + partner_pos) * 0.5
    else:
        diff = (subject_pos - scene_center) if (subject_pos - scene_center).length > 0.1 else Vector((0, -1, 0))
        pair_mid = subject_pos.copy()

    horiz_len = math.sqrt(diff.x**2 + diff.y**2)
    if horiz_len > 0.05:
        line_vec = Vector((diff.x / horiz_len, diff.y / horiz_len, 0.0))
    else:
        line_vec = Vector((0.0, -1.0, 0.0))

    # Choose the perpendicular camera-side normal that faces the open south-east room interior (0.5, -1.0)
    # so reverse shots never cross the 180-degree axis and cameras never wedge behind wall furniture.
    perp_vec = Vector((line_vec.y, -line_vec.x, 0.0)).normalized()
    room_origin_xy = Vector((0.5, -1.0, 0.0))
    to_interior = Vector((room_origin_xy.x - pair_mid.x, room_origin_xy.y - pair_mid.y, 0.0))
    if to_interior.length > 0.25:
        if perp_vec.dot(to_interior) < 0.0:
            perp_vec = -perp_vec
    else:
        # Canonical tie-breaker when midpoint is at room origin
        if perp_vec.y > 0.0 or (abs(perp_vec.y) < 1e-4 and perp_vec.x < 0.0):
            perp_vec = -perp_vec

    # Subject forward vector from character yaw (0=+Y/North, 90=-X/West, 180=-Y/South, 270=+X/East)
    subj_fwd = None
    if subject_yaw is not None:
        rad_s = math.radians(float(subject_yaw))
        subj_fwd = Vector((-math.sin(rad_s), math.cos(rad_s), 0.0)).normalized()

    torso_fwd = subj_fwd
    if subject_torso_yaw is not None:
        rad_t = math.radians(float(subject_torso_yaw))
        torso_fwd = Vector((-math.sin(rad_t), math.cos(rad_t), 0.0)).normalized()

    # When two characters stand very close together (e.g. side-by-side at a sideboard, < 1.6m apart),
    # single-character cameras must step toward the open room side (perp_vec) so the partner does not occlude the lens.
    close_pair = partner_pos is not None and horiz_len < 1.6

    if stype == "OTS":
        if partner_pos:
            if close_pair:
                # Intimate side-by-side OTS: step toward the open room interior and slightly behind partner
                # so the camera frames partner's foreground shoulder and subject's cheated-out face together.
                target_pos = subject_pos * 0.65 + partner_pos * 0.35 - Vector((0, 0, 0.12))
                cam_loc = partner_pos - line_vec * 0.60 + perp_vec * 0.90 + Vector((0, 0, -0.06))
                lens = min(float(lens_mm or 50.0), 40.0)
                cam_loc, target_pos, lens = fit_camera_to_targets(cam_loc, target_pos, [subject_pos, partner_pos], lens)
            else:
                target_pos = subject_pos - Vector((0, 0, 0.10))
                # Step partway along the sightline if partner is far across the room so subject isn't tiny
                back_offset = 0.45 if horiz_len <= 2.6 else -0.35
                cam_loc = partner_pos - line_vec * back_offset + perp_vec * 0.40 + Vector((0, 0, -0.06))
                lens = lens_mm or 50.0
                cam_loc, target_pos, lens = fit_camera_to_targets(cam_loc, target_pos, [subject_pos, partner_pos], lens)
        else:
            target_pos = subject_pos - Vector((0, 0, 0.10))
            cam_loc = subject_pos - line_vec * 1.6 + perp_vec * 0.40 + Vector((0, 0, -0.05))
            lens = lens_mm or 50.0

    elif stype in ("CU", "ECU", "MCU", "MS"):
        if stype in ("CU", "ECU"):
            z_drop = 0.05
            dist = 1.10 if stype == "ECU" else 1.35
            lens = lens_mm or 85.0
        elif stype == "MCU":
            z_drop = 0.12
            dist = 1.70
            lens = lens_mm or 50.0
        else:  # MS
            z_drop = 0.24
            dist = 2.30
            lens = lens_mm or 50.0

        target_pos = subject_pos - Vector((0, 0, z_drop))
        if close_pair:
            view_dir = (perp_vec * 0.80 - line_vec * 0.60).normalized()
        else:
            view_dir = (-line_vec * 0.88 + perp_vec * 0.47).normalized()

        # Front-hemisphere guarantee: never place a single-character camera behind the character's head
        if subj_fwd is not None and view_dir.dot(subj_fwd) < 0.62:
            # Place camera at a clean 3/4-frontal angle in the subject's front hemisphere on the open room side
            room_side = perp_vec if perp_vec.dot(to_interior) >= 0 else -perp_vec
            view_dir = (subj_fwd * 0.88 + room_side * 0.47).normalized()

        # 180-degree eyeline screen-direction & camera_angle-aware off-axis framing:
        # When conversing with a partner across the room, the subject's facing vector (subj_fwd) projected
        # onto the single camera's horizontal right axis (cam_right) must match the partner's horizontal
        # direction from the subject in the wide camera's frame (wide_right) while honoring camera_angle
        # (frontal ~22 deg, 3q_frontal ~25 deg, profile ~56 deg) so consecutive shots of the same character
        # have distinct camera views without crossing the 180-degree line.
        c_ang = str(camera_angle or "").strip().lower()
        if "profile" in c_ang or c_ang in ("3q_back_left", "3q_back_right"):
            target_cos, target_sin = 0.515, 0.857
            min_sin, max_sin = 0.78, 0.92
        elif c_ang == "frontal":
            target_cos, target_sin = 0.927, 0.375
            min_sin, max_sin = 0.30, 0.40
        else:
            target_cos, target_sin = 0.906, 0.423
            min_sin, max_sin = 0.34, 0.45

        if subj_fwd is not None and partner_pos is not None and horiz_len > 0.05:
            wide_right = Vector((-perp_vec.y, perp_vec.x, 0.0))
            desired_screen_sign = (-line_vec).dot(wide_right)
            cam_right = Vector((-view_dir.y, view_dir.x, 0.0))
            actual_screen_sign = subj_fwd.dot(cam_right)
            side_sign = 1.0 if desired_screen_sign > 0 else -1.0
            if abs(desired_screen_sign) > 0.08 and (
                actual_screen_sign * side_sign < min_sin
                or actual_screen_sign * side_sign > max_sin
            ):
                subj_right = Vector((subj_fwd.y, -subj_fwd.x, 0.0))
                cand_view = (subj_fwd * target_cos + subj_right * (target_sin * side_sign)).normalized()
                if torso_fwd is not None and cand_view.dot(torso_fwd) < 0.26:
                    # Subject's head is already turned strongly relative to torso on side_sign;
                    # step to the opposite 25-deg front-chest angle (~50 deg separation from standard side_sign)
                    alt_view = (subj_fwd * 0.906 - subj_right * (0.423 * side_sign)).normalized()
                    cand_view = alt_view if alt_view.dot(torso_fwd) >= 0.26 else (subj_fwd * 0.906 + subj_right * (0.423 * side_sign)).normalized()
                view_dir = cand_view
        elif subj_fwd is not None and ("profile" in c_ang or c_ang == "frontal"):
            subj_right = Vector((subj_fwd.y, -subj_fwd.x, 0.0))
            room_side_sign = 1.0 if subj_right.dot(to_interior) >= 0.0 else -1.0
            cand_view = (subj_fwd * target_cos + subj_right * (target_sin * room_side_sign)).normalized()
            if torso_fwd is None or cand_view.dot(torso_fwd) >= 0.26:
                view_dir = cand_view

        # Fourth-wall & rear-torso guard: never place a single-character camera within ~20 deg
        # of dead-on to the character's head gaze (subj_fwd) or behind their torso.
        if subj_fwd is not None and (
            view_dir.dot(subj_fwd) > 0.94
            or (torso_fwd is not None and view_dir.dot(torso_fwd) < 0.25)
        ):
            subj_right = Vector((subj_fwd.y, -subj_fwd.x, 0.0))
            cand_a = (subj_fwd * 0.906 + subj_right * 0.423).normalized()
            cand_b = (subj_fwd * 0.906 - subj_right * 0.423).normalized()
            view_dir = cand_a if cand_a.dot(to_interior) >= cand_b.dot(to_interior) else cand_b

        dz_partner = (partner_pos.z - subject_pos.z) if partner_pos is not None else 0.0
        if dz_partner > 0.20:
            # Subject is seated while partner is standing: place camera slightly higher looking subtly down,
            # matching the standing partner's downward perspective as the seated subject looks slightly up.
            cam_z_offset = 0.04
        elif dz_partner < -0.20:
            # Subject is standing while partner is seated: place camera slightly lower looking subtly up,
            # matching the seated partner's upward perspective as the standing subject looks slightly down.
            cam_z_offset = -0.08
        else:
            cam_z_offset = -0.04

        v_ang = str(vertical_angle or "").strip().lower()
        if v_ang == "high":
            cam_z_offset += 0.20
        elif v_ang == "low":
            cam_z_offset -= 0.16

        t_limits = []
        if view_dir.x > 1e-6:
            t_limits.append(((max_rx - 0.08) - subject_pos.x) / view_dir.x)
        elif view_dir.x < -1e-6:
            t_limits.append(((min_rx + 0.08) - subject_pos.x) / view_dir.x)
        if view_dir.y > 1e-6:
            t_limits.append(((max_ry - 0.08) - subject_pos.y) / view_dir.y)
        elif view_dir.y < -1e-6:
            t_limits.append(((min_ry + 0.08) - subject_pos.y) / view_dir.y)
        t_room = max(0.0, min(t_limits)) if t_limits else dist
        use_wall_corridor = t_room < min(dist, 1.45)

        cand_xy = subject_pos + view_dir * dist
        near_north_wall = (
            subj_fwd is not None
            and subj_fwd.y > 0.45
            and (max_ry - subject_pos.y) < (dist + 0.15)
        )
        near_south_wall = (
            subj_fwd is not None
            and subj_fwd.y < -0.45
            and (subject_pos.y - min_ry) < (dist + 0.15)
        )
        near_west_wall = (
            subj_fwd is not None
            and subj_fwd.x < -0.45
            and (subject_pos.x - min_rx) < (dist + 0.15)
        )
        near_east_wall = (
            subj_fwd is not None
            and subj_fwd.x > 0.45
            and (max_rx - subject_pos.x) < (dist + 0.15)
        )
        exceeds_bounds = (
            cand_xy.x < min_rx + 0.05
            or cand_xy.x > max_rx - 0.05
            or cand_xy.y < min_ry + 0.05
            or cand_xy.y > max_ry - 0.05
        )

        ns_clear = (
            (max_ry - subject_pos.y) if near_north_wall
            else ((subject_pos.y - min_ry) if near_south_wall else float("inf"))
        )
        ew_clear = (
            (max_rx - subject_pos.x) if near_east_wall
            else ((subject_pos.x - min_rx) if near_west_wall else float("inf"))
        )
        prefer_ew = (near_west_wall or near_east_wall) and (ew_clear < ns_clear)

        if not use_wall_corridor:
            cam_loc = subject_pos + view_dir * min(dist, t_room) + Vector((0, 0, cam_z_offset))
        elif (near_north_wall or near_south_wall) and not prefer_ew:
            wall_sign = 1.0 if near_north_wall else -1.0
            c_ang = str(camera_angle or "").strip().lower()
            # Vary viewing angle along the window/wall corridor so consecutive shots have distinct
            # compositions (3/4-frontal toward room vs 3/4-profile showing the window blinds behind subject)
            # while always keeping the subject's face clearly visible (0.40 <= face_to_cam_dot <= 0.85).
            if c_ang in ("frontal", "3q_back_left"):
                dy_off = 0.42 * wall_sign
            elif c_ang in ("3q_back_right",):
                dy_off = 0.30 * wall_sign
            else:
                dy_cycle = (-0.28, 0.08, -0.18, 0.24)[int(shot_index or 0) % 4]
                dy_off = dy_cycle * wall_sign
            new_y = max(min_ry + 0.08, min(max_ry - 0.08, subject_pos.y + dy_off))
            actual_dy = new_y - subject_pos.y
            lat_dist = math.sqrt(max(0.45, dist * dist - actual_dy * actual_dy))
            # Prefer the lateral side where subj_fwd points (or West side if centered)
            lat_sign = -1.0 if (subj_fwd.x <= 0.05) else 1.0
            new_x = max(min_rx + 0.10, min(max_rx - 0.10, subject_pos.x + lat_sign * lat_dist))
            cam_loc = Vector((new_x, new_y, subject_pos.z + cam_z_offset))
        elif near_west_wall or near_east_wall or exceeds_bounds:
            # Character faces West/East wall (e.g. corkboard_zone at X=-2.05 facing West):
            # place camera along the open room-interior corridor at 3/4-profile so it stays well inside
            # the wall bound and frames both the character's face and the wall prop beside them.
            inward_x_sign = 1.0 if subject_pos.x < 0.0 else -1.0
            dx_off = inward_x_sign * min(0.32, dist * 0.24)
            new_x = max(min_rx + 0.12, min(max_rx - 0.12, subject_pos.x + dx_off))
            actual_dx = new_x - subject_pos.x
            along_wall_dist = math.sqrt(max(0.45, dist * dist - actual_dx * actual_dx))
            along_y_sign = -1.0 if (subj_fwd is not None and subj_fwd.y <= 0.0) else 1.0
            new_y = max(min_ry + 0.12, min(max_ry - 0.12, subject_pos.y + along_y_sign * along_wall_dist))
            cam_loc = Vector((new_x, new_y, subject_pos.z + cam_z_offset))
        else:
            cam_loc = subject_pos + view_dir * min(dist, t_room) + Vector((0, 0, cam_z_offset))

        if use_wall_corridor and subj_fwd is not None:
            fx, fy = subj_fwd.x, subj_fwd.y
            f_len = math.hypot(fx, fy)
            if f_len > 1e-6:
                fx /= f_len
                fy /= f_len
                ox = cam_loc.x - subject_pos.x
                oy = cam_loc.y - subject_pos.y
                o_len = math.hypot(ox, oy)
                cam_dot = (ox * fx + oy * fy) / o_len if o_len > 1e-6 else 1.0
                if cam_dot < 0.20:
                    mir_ox = -ox if (ox * fx < 0.0 and abs(fx) > 1e-4) else ox
                    mir_oy = -oy if (oy * fy < 0.0 and abs(fy) > 1e-4) else oy
                    new_x = max(min_rx + 0.10, min(max_rx - 0.10, subject_pos.x + mir_ox))
                    new_y = max(min_ry + 0.10, min(max_ry - 0.10, subject_pos.y + mir_oy))
                    cam_loc = Vector((new_x, new_y, cam_loc.z))

        # Vertical eye-in-frustum guard for wall-clamped / close-distance single-subject shots
        actual_dist = (cam_loc - subject_pos).length
        if actual_dist < dist * 0.75:
            eff_z_drop = z_drop * max(0.25, actual_dist / max(0.5, dist))
            target_pos = subject_pos - Vector((0, 0, eff_z_drop))
        _, eye_ny, _ = _project_pinhole_ndc(
            (cam_loc.x, cam_loc.y, cam_loc.z),
            (target_pos.x, target_pos.y, target_pos.z),
            (subject_pos.x, subject_pos.y, subject_pos.z),
            lens,
        )
        if eye_ny > 0.84 or eye_ny < 0.16:
            target_pos = Vector((
                target_pos.x,
                target_pos.y,
                subject_pos.z - min(z_drop, max(0.02, actual_dist * 0.08)),
            ))

    elif stype in ("2S", "WS", "WIDE", "MWS"):
        mid_point = (subject_pos + (partner_pos if partner_pos else scene_center)) / 2.0
        target_pos = mid_point - Vector((0, 0, 0.22))
        base_dist = max(2.4, min(3.5, horiz_len * 0.85 + 1.55))
        cam_loc = mid_point + perp_vec * base_dist + Vector((0, 0, -0.04 if stype == "2S" else 0.06))
        default_lens = 35.0 if stype == "2S" else (28.0 if stype == "MWS" else 32.0)
        lens = lens_mm or default_lens

        fit_targets = [subject_pos]
        if partner_pos is not None:
            fit_targets.append(partner_pos)
        if extra_target_eyes:
            fit_targets.extend(extra_target_eyes)
        cam_loc, target_pos, lens = fit_camera_to_targets(cam_loc, target_pos, fit_targets, lens, room_bounds=room_bounds)

    elif stype == "INSERT":
        # Frame the prop from its functional front hemisphere when known, otherwise from the open room side
        has_prop_fwd = prop_fwd is not None and Vector((prop_fwd.x, prop_fwd.y, 0.0)).length > 0.1
        if has_prop_fwd:
            prop_to_room = Vector((prop_fwd.x, prop_fwd.y, 0.0)).normalized()
        else:
            prop_to_room = Vector((-target_pos.x, -target_pos.y, 0.0))
            if prop_to_room.length > 0.1:
                prop_to_room.normalize()
            else:
                prop_to_room = Vector((0.0, -1.0, 0.0))

        vd_lower = (visual_details or "").lower()
        eff_prop_stype = str(prop_shot_type or ("ECU" if ("extreme close-up" in vd_lower or "macro" in vd_lower) else "INSERT")).upper()
        prop_h = prop_size.z if prop_size is not None else 0.25
        if eff_prop_stype == "ECU":
            if "base" in vd_lower or "bottom punt" in vd_lower or "sediment" in vd_lower:
                target_pos = target_pos - Vector((0, 0, prop_h * 0.22))
            elif any(k in vd_lower for k in ("buckle", "clasp", "latch")):
                target_pos = target_pos - Vector((0, 0, prop_h * 0.14))
        prop_max_dim = max(prop_size.x, prop_size.y, prop_size.z) if prop_size is not None else 0.25
        is_tall_wall_panel = prop_size is not None and prop_size.z > max(prop_size.x, prop_size.y) * 1.25 and prop_h > 0.45

        if is_tall_wall_panel and has_prop_fwd:
            cam_dist = max(1.05, prop_max_dim * 2.15)
            z_lift = 0.04 if target_pos.z > 1.20 else 0.14
            cam_loc = target_pos + prop_to_room * cam_dist + Vector((0, 0, z_lift))
            lens = 42.0 if (prop_h > 0.50 or prop_max_dim > 0.50) else 50.0
        else:
            cam_loc, target_pos, lens = compute_contextual_insert_camera(
                target_pos,
                prop_size=prop_size,
                prop_to_room=prop_to_room,
                shot_type=eff_prop_stype,
                shot_index=shot_index,
                room_bounds=room_bounds,
            )

    else:
        target_pos = subject_pos - Vector((0, 0, 0.15))
        cam_loc = subject_pos - line_vec * 2.1 + perp_vec * 0.5 + Vector((0, 0, -0.05))
        lens = lens_mm or 50.0

    # Ensure camera is always safely within interior set boundaries (avoiding outside walls)
    cam_loc = Vector((
        max(min_rx, min(max_rx, cam_loc.x)),
        max(min_ry, min(max_ry, cam_loc.y)),
        max(0.55, min(2.75, cam_loc.z))
    ))

    return cam_loc, target_pos, lens


def apply_camera_movement_delta(cam_loc, ft_loc, movement, lens_mm=None):
    """Computes end-frame (cam_loc, ft_loc) for non-static camera movements."""
    move = (movement or "static").strip().lower()
    if not move or move == "static":
        return cam_loc.copy(), ft_loc.copy()

    end_cam = cam_loc.copy()
    end_ft = ft_loc.copy()
    fwd = end_ft - end_cam
    fwd_len = fwd.length
    fwd_unit = fwd.normalized() if fwd_len > 0.01 else Vector((0, 1, 0))
    fwd_horiz = Vector((fwd.x, fwd.y, 0.0))
    fwd_horiz_unit = fwd_horiz.normalized() if fwd_horiz.length > 0.01 else Vector((0, 1, 0))
    right_unit = Vector((fwd_horiz_unit.y, -fwd_horiz_unit.x, 0.0)).normalized()
    pan_ft_shift, pan_cam_shift = compute_pan_shift_m(fwd_len, lens_mm)

    if any(k in move for k in ("push_in", "dolly_in", "zoom_in")):
        push_dist = min(0.38, max(0.18, fwd_len * 0.18))
        end_cam = end_cam + fwd_unit * push_dist
    elif any(k in move for k in ("dolly_back", "dolly_out", "pull_out", "pull_back")):
        end_cam = end_cam - fwd_horiz_unit * 0.38
    elif any(k in move for k in ("pan_left", "track_left")):
        end_ft = end_ft - right_unit * pan_ft_shift
        end_cam = end_cam - right_unit * pan_cam_shift
    elif any(k in move for k in ("pan_right", "track_right")):
        end_ft = end_ft + right_unit * pan_ft_shift
        end_cam = end_cam + right_unit * pan_cam_shift
    elif any(k in move for k in ("crane_up", "pedestal_up", "boom_up")):
        end_cam.z += 0.24
        end_ft.z += 0.08
    elif any(k in move for k in ("crane_down", "pedestal_down", "boom_down")):
        end_cam.z -= 0.24
        end_ft.z -= 0.08
    elif "tilt_up" in move:
        # Start aimed lower (collarbone/chest level) at start_frame and tilt up to land centered on eye level at end_frame
        ft_loc.z -= 0.10
        end_ft.z = ft_loc.z + 0.10
    elif "tilt_down" in move:
        end_ft.z -= 0.10

    end_cam = Vector((
        max(-3.65, min(3.65, end_cam.x)),
        max(-3.65, min(3.65, end_cam.y)),
        max(0.55, min(2.75, end_cam.z))
    ))
    return end_cam, end_ft


def analyze_rendered_preview_pixels(img_path, char_colors_map):
    """
    Loads a rendered PNG into Blender temporarily and samples pixel luminance and mannequin
    identity colors (red, green, blue, yellow, purple, cyan) to confirm visual camera visibility.
    """
    if not bpy or not img_path or not os.path.exists(img_path):
        return {"mean_luma": 0.0, "mannequin_pixels": {}, "mannequin_ratios": {}, "mannequin_mean_luma": {}}

    img = None
    try:
        img = bpy.data.images.load(img_path, check_existing=False)
        raw_pixels = img.pixels[:]
        num_floats = len(raw_pixels)
        if num_floats < 4:
            return {"mean_luma": 0.0, "mannequin_pixels": {}, "mannequin_ratios": {}, "mannequin_mean_luma": {}}

        stride = 16  # Sample every 4th RGBA pixel for fast evaluation (<2ms per frame)
        sampled_count = 0
        luma_sum = 0.0
        color_counts = {cid: 0 for cid in char_colors_map}
        color_luma_sums = {cid: 0.0 for cid in char_colors_map}

        for idx in range(0, num_floats - 3, stride):
            r = raw_pixels[idx]
            g = raw_pixels[idx + 1]
            b = raw_pixels[idx + 2]
            sampled_count += 1
            pix_luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
            luma_sum += pix_luma

            for cid, cname in char_colors_map.items():
                c = cname.lower()
                matched = False
                if c == "red":
                    matched = r > 0.07 and r > g * 2.15 and r > b * 2.15 and (r - g) > 0.05
                elif c == "green":
                    matched = g > 0.04 and g > r * 1.30 and g > b * 1.45 and (g - r) > 0.025
                elif c == "blue":
                    matched = b > 0.05 and b > r * 1.55 and b > g * 1.35
                elif c == "yellow":
                    matched = r > 0.12 and g > 0.12 and b < min(r, g) * 0.45
                elif c == "purple":
                    matched = r > 0.06 and b > 0.06 and g < min(r, b) * 0.55
                elif c == "cyan":
                    matched = g > 0.06 and b > 0.06 and r < min(g, b) * 0.50
                if matched:
                    color_counts[cid] += 1
                    color_luma_sums[cid] += pix_luma

        total = max(1, sampled_count)
        return {
            "mean_luma": round(luma_sum / total, 4),
            "mannequin_pixels": color_counts,
            "mannequin_ratios": {cid: round(cnt / total, 5) for cid, cnt in color_counts.items()},
            "mannequin_mean_luma": {
                cid: round(color_luma_sums[cid] / cnt, 4) if cnt > 0 else 0.0
                for cid, cnt in color_counts.items()
            },
        }
    except Exception as e:
        print(f"  ⚠️ Failed to analyze preview image pixels for {img_path}: {e}")
        return {"mean_luma": 0.0, "mannequin_pixels": {}, "mannequin_ratios": {}, "mannequin_mean_luma": {}}
    finally:
        if img is not None:
            try:
                bpy.data.images.remove(img)
            except Exception:
                pass


def _obj_world_xyz(obj):
    mw = getattr(obj, "matrix_world", None)
    if mw is not None:
        if hasattr(mw, "to_translation"):
            tr = mw.to_translation()
            return (float(tr.x), float(tr.y), float(tr.z))
        if hasattr(mw, "translation"):
            tr = mw.translation
            return (float(tr.x), float(tr.y), float(tr.z))
    loc = getattr(obj, "location", (0.0, 0.0, 0.0))
    if hasattr(loc, "x"):
        return (float(loc.x), float(loc.y), float(loc.z))
    return (float(loc[0]), float(loc[1]), float(loc[2]))


def _light_aim_xyz(light_obj):
    mw = getattr(light_obj, "matrix_world", None)
    if mw is not None and hasattr(mw, "to_3x3") and Vector is not None:
        v = mw.to_3x3() @ Vector((0.0, 0.0, -1.0))
        ln = math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z)
        if ln > 1e-6:
            return (float(v.x / ln), float(v.y / ln), float(v.z / ln))
    rot = getattr(light_obj, "rotation_euler", None)
    if rot is not None:
        rx, ry, rz = float(rot[0]), float(rot[1]), float(rot[2])
        cx, sx = math.cos(rx), math.sin(rx)
        cy, sy = math.cos(ry), math.sin(ry)
        cz, sz = math.cos(rz), math.sin(rz)
        vx, vy, vz = 0.0, sx, -cx
        vx2 = vx * cy + vz * sy
        vz2 = -vx * sy + vz * cy
        vy2 = vy
        fx = vx2 * cz - vy2 * sz
        fy = vx2 * sz + vy2 * cz
        fz = vz2
        ln = math.sqrt(fx * fx + fy * fy + fz * fz)
        if ln > 1e-6:
            return (fx / ln, fy / ln, fz / ln)
    return (0.0, 0.0, -1.0)


def _zone_face_pose(zone_obj):
    zx, zy, zz = _obj_world_xyz(zone_obj)
    posture = str(zone_obj.get("posture") or "").strip().lower() if hasattr(zone_obj, "get") else ""
    tags = str(zone_obj.get("archetype_tags") or "").lower() if hasattr(zone_obj, "get") else ""
    spz_raw = zone_obj.get("seat_pan_z") if hasattr(zone_obj, "get") else None
    if posture in ("standing", "leaning"):
        is_seated = False
    else:
        is_seated = (spz_raw is not None) or ("seated" in posture) or ("sitting" in posture) or ("seated" in tags) or ("sitting" in tags)
    if is_seated:
        face_z = (float(spz_raw) + 0.74) if spz_raw is not None else 1.22
    else:
        face_z = zz + 1.60

    if hasattr(zone_obj, "get") and zone_obj.get("facing_deg") is not None:
        rad = math.radians(float(zone_obj.get("facing_deg")))
        fwd_x, fwd_y = math.sin(rad), math.cos(rad)
    elif hasattr(zone_obj, "get") and zone_obj.get("yaw_deg") is not None:
        rad = math.radians(float(zone_obj.get("yaw_deg")))
        fwd_x, fwd_y = -math.sin(rad), math.cos(rad)
    else:
        rot_z = float(getattr(zone_obj, "rotation_euler", (0.0, 0.0, 0.0))[2])
        fwd_x, fwd_y = -math.sin(rot_z), math.cos(rot_z)
    return zx, zy, face_z, fwd_x, fwd_y


def evaluate_zone_face_irradiance(zone_obj, lights):
    """Analytically estimates face-level irradiance and frontal ratio for an Action Zone."""
    zx, zy, face_z, fwd_x, fwd_y = _zone_face_pose(zone_obj)
    face_irradiance = 0.0
    total_irradiance = 0.0

    for light_obj in lights or ():
        data = getattr(light_obj, "data", None)
        if data is None or getattr(data, "type", None) == "SUN":
            continue
        ltype = getattr(data, "type", "POINT")
        energy = float(getattr(data, "energy", 0.0) or 0.0)
        if energy <= 0.0:
            continue

        col = getattr(data, "color", (1.0, 1.0, 1.0))
        luma = 0.2126 * float(col[0]) + 0.7152 * float(col[1]) + 0.0722 * float(col[2])
        lx, ly, lz = _obj_world_xyz(light_obj)
        vx, vy, vz = lx - zx, ly - zy, lz - face_z
        raw_dist = math.sqrt(vx * vx + vy * vy + vz * vz)
        if raw_dist < 1e-4:
            continue
        dist = max(0.25, raw_dist)
        ux, uy, uz = vx / raw_dist, vy / raw_dist, vz / raw_dist

        aim_x, aim_y, aim_z = _light_aim_xyz(light_obj)
        dot_to_face = max(-1.0, min(1.0, aim_x * (-ux) + aim_y * (-uy) + aim_z * (-uz)))

        if ltype == "SPOT":
            half_angle = max(1e-3, float(getattr(data, "spot_size", math.radians(45.0)) or math.radians(45.0)) * 0.5)
            ang = math.acos(dot_to_face)
            if ang >= half_angle:
                emit_factor = 0.0
            else:
                blend = max(0.0, min(1.0, float(getattr(data, "spot_blend", 0.15) or 0.15)))
                inner_angle = half_angle * (1.0 - blend)
                if ang <= inner_angle or half_angle - inner_angle <= 1e-6:
                    emit_factor = 1.0
                else:
                    emit_factor = max(0.0, 1.0 - (ang - inner_angle) / (half_angle - inner_angle))
        elif ltype == "AREA":
            emit_factor = max(0.0, dot_to_face)
        else:
            emit_factor = 1.0

        if emit_factor <= 0.0:
            continue

        raw_e = (energy * luma * emit_factor) / (4.0 * math.pi * dist * dist)
        total_irradiance += raw_e

        horiz_len = math.sqrt(ux * ux + uy * uy)
        horiz_cos = math.sqrt(max(0.0, 1.0 - uz * uz))
        if horiz_len > 1e-4:
            uhx, uhy = ux / horiz_len, uy / horiz_len
            front_dot = uhx * fwd_x + uhy * fwd_y
            front_w = max(0.15, 0.55 + 0.45 * front_dot)
        else:
            front_w = 0.0
        face_irradiance += raw_e * horiz_cos * front_w

    frontal_ratio = (face_irradiance / total_irradiance) if total_irradiance > 1e-6 else 0.0
    return {
        "face_irradiance": round(face_irradiance, 4),
        "total_irradiance": round(total_irradiance, 4),
        "frontal_ratio": round(frontal_ratio, 4),
        "face_z": round(face_z, 3),
    }


def _collect_active_interior_lights(objects=None):
    objs = bpy.data.objects if objects is None else objects
    active = []
    for obj in objs or ():
        if getattr(obj, "type", None) != "LIGHT":
            continue
        data = getattr(obj, "data", None)
        if data is None or getattr(data, "type", None) == "SUN":
            continue
        if getattr(obj, "hide_render", False):
            continue
        colls = getattr(obj, "users_collection", ()) or ()
        if any("exterior" in c.name.lower() or "07_" in c.name for c in colls):
            continue
        if colls and all(getattr(c, "hide_render", False) for c in colls):
            continue
        active.append(obj)
    return active


def ensure_action_zone_face_lighting(
    active_zones,
    room_bounds=None,
    min_face_irradiance=0.80,
    objects=None,
    light_factory=None,
):
    """Adds conservative invisible face-fill AREA lights only for active Action Zones below min_face_irradiance."""
    if not active_zones:
        return []

    active_lights = _collect_active_interior_lights(objects=objects)

    # Match existing set color temperature (weighted average of active interior lights)
    w_sum = 0.0
    c_r = c_g = c_b = 0.0
    for lobj in active_lights:
        data = getattr(lobj, "data", None)
        en = float(getattr(data, "energy", 0.0) or 0.0)
        if en <= 0.0:
            continue
        col = getattr(data, "color", (1.0, 1.0, 1.0))
        w_sum += en
        c_r += float(col[0]) * en
        c_g += float(col[1]) * en
        c_b += float(col[2]) * en
    if w_sum > 1e-4:
        fill_color = (
            max(0.25, min(1.0, c_r / w_sum)),
            max(0.25, min(1.0, c_g / w_sum)),
            max(0.25, min(1.0, c_b / w_sum)),
        )
    else:
        fill_color = (1.0, 0.78, 0.54)
    col_luma = 0.2126 * fill_color[0] + 0.7152 * fill_color[1] + 0.0722 * fill_color[2]

    min_rx, max_rx, min_ry, max_ry = room_bounds if room_bounds and len(room_bounds) >= 4 else (-3.55, 3.55, -3.55, 3.55)
    created = []

    def _default_factory(lname, loc, target_pt, energy, color):
        ldata = bpy.data.lights.new(name=lname, type="AREA")
        ldata.energy = energy
        ldata.color = color
        ldata.shape = "RECTANGLE"
        ldata.size = 0.75
        ldata.size_y = 0.55
        lobj = bpy.data.objects.new(name=lname, object_data=ldata)
        lobj.location = Vector(loc)
        look_at(lobj, Vector(target_pt))
        if hasattr(lobj, "visible_camera"):
            lobj.visible_camera = False
        if hasattr(lobj, "visible_glossy"):
            lobj.visible_glossy = False
        target_coll = bpy.data.collections.get("03_Lighting") or bpy.context.scene.collection
        target_coll.objects.link(lobj)
        return lobj

    factory = light_factory or _default_factory

    for zone_obj in active_zones:
        metrics = evaluate_zone_face_irradiance(zone_obj, active_lights)
        if metrics["face_irradiance"] >= min_face_irradiance:
            continue

        zname = getattr(zone_obj, "name", "zone")
        zx, zy, face_z, fwd_x, fwd_y = _zone_face_pose(zone_obj)

        # Place fill ~0.95m in front of the zone's facing direction, stepping toward room center if clamped by a wall
        lx = max(min_rx, min(max_rx, zx + fwd_x * 0.95))
        ly = max(min_ry, min(max_ry, zy + fwd_y * 0.95))
        if math.hypot(lx - zx, ly - zy) < 0.45:
            to_c_len = math.hypot(-zx, -zy)
            if to_c_len > 1e-4:
                lx = max(min_rx, min(max_rx, zx + (-zx / to_c_len) * 0.95))
                ly = max(min_ry, min(max_ry, zy + (-zy / to_c_len) * 0.95))
        lz = max(0.85, min(2.65, face_z + 0.05))

        vx, vy, vz = lx - zx, ly - zy, lz - face_z
        raw_dist = max(0.35, math.sqrt(vx * vx + vy * vy + vz * vz))
        ux, uy, uz = vx / raw_dist, vy / raw_dist, vz / raw_dist
        horiz_len = math.sqrt(ux * ux + uy * uy)
        horiz_cos = math.sqrt(max(0.0, 1.0 - uz * uz))
        if horiz_len > 1e-4:
            front_dot = (ux / horiz_len) * fwd_x + (uy / horiz_len) * fwd_y
            front_w = max(0.15, 0.55 + 0.45 * front_dot)
        else:
            front_w = 0.55

        deficit = max(0.35, 1.35 - metrics["face_irradiance"])
        denom = max(0.25, col_luma * horiz_cos * front_w)
        energy = max(24.0, min(65.0, deficit * 4.0 * math.pi * (raw_dist ** 2) / denom))

        fill_name = f"AutoZoneFaceFill_{zname}"
        created_light = factory(fill_name, (lx, ly, lz), (zx, zy, face_z), round(energy, 1), fill_color)
        if created_light is not None:
            active_lights.append(created_light)
            created.append(created_light)
            print(
                f"  💡 Added motivated face-fill '{fill_name}' ({round(energy, 1)}W) "
                f"for under-lit zone '{zname}' (face_irradiance={metrics['face_irradiance']:.2f} < {min_face_irradiance:.2f})"
            )
    return created



def main():
    if not bpy:
        print("❌ Error: This script must be run inside Blender.")
        sys.exit(1)

    args = parse_argv()

    if getattr(args, "inspect_only", None):
        zones_dict = discover_set_zones()
        discovered_props = []
        for obj in bpy.data.objects:
            if _is_non_prop_helper_object(obj, allow_zone=False):
                continue
            name_low = obj.name.lower()
            if name_low.startswith(("prop_", "hero_prop_", "hero_")) or obj.get("is_hero_prop") or obj.get("prop_id"):
                raw_pid = str(obj.get("prop_id") or obj.name)
                clean_pid = re.sub(r'^(prop_|hero_prop_|hero_)', '', raw_pid, flags=re.IGNORECASE).strip().upper()
                if clean_pid and clean_pid not in discovered_props:
                    discovered_props.append(clean_pid)
        inspect_payload = {
            "action_zones": sorted(list(zones_dict.keys())),
            "props": sorted(discovered_props),
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.inspect_only)), exist_ok=True)
        with open(args.inspect_only, "w") as f_insp:
            json.dump(inspect_payload, f_insp, indent=2)
        print(f"✅ Inspected set: {len(inspect_payload['action_zones'])} zones, {len(inspect_payload['props'])} props -> {args.inspect_only}")
        return

    if not args.sequence or not args.blend or not args.out_dir:
        raise ValueError("--sequence, --blend, and --out-dir are required unless --inspect-only is used.")

    with open(args.sequence, "r") as f:
        sequence = json.load(f)

    # Never overwrite the source set by default: stage into the output directory instead.
    source_stem = os.path.splitext(os.path.basename(args.blend))[0]
    default_save_as = os.path.join(args.out_dir, f"{source_stem.removesuffix('_staged')}_staged.blend")
    save_as_path = os.path.abspath(args.save_as) if args.save_as else os.path.abspath(default_save_as)
    os.makedirs(os.path.dirname(save_as_path), exist_ok=True)

    print(f"🎬 Director Setup: Staging Blender set for movie '{sequence.get('movie_id')}'...")

    all_scenes = sequence.get("scenes") or []
    distinct_set_ids = []
    for s_entry in all_scenes:
        sid = str(s_entry.get("standing_set_id") or "").strip()
        if sid and sid not in distinct_set_ids:
            distinct_set_ids.append(sid)

    active_set_id = str(getattr(args, "set_id", None) or "").strip()
    if not active_set_id and len(distinct_set_ids) > 1 and args.blend:
        blend_stem = os.path.splitext(os.path.basename(args.blend))[0].replace("_staged", "").strip()
        if blend_stem in distinct_set_ids:
            active_set_id = blend_stem

    if len(distinct_set_ids) > 1:
        print(f"  🏛️ Multi-set sequence detected ({len(distinct_set_ids)} sets): {', '.join(distinct_set_ids)}")
        if active_set_id:
            print(f"  🎯 Filtering scenes & shots for active set_id='{active_set_id}'")

    if active_set_id:
        matching_scenes = [
            s_entry for s_entry in all_scenes
            if str(s_entry.get("standing_set_id") or "").strip().lower() == active_set_id.lower()
            or str(s_entry.get("location_id") or "").strip().lower() == active_set_id.lower()
        ]
        if not matching_scenes:
            matching_scenes = all_scenes
    else:
        matching_scenes = all_scenes if all_scenes else [{"shots": []}]

    primary_scene = matching_scenes[0] if matching_scenes else {"shots": []}
    shots = []
    combined_rel_beats = []
    combined_world_states = []
    seen_world_state_ids = set()
    matching_beat_ids = set()
    for ms in matching_scenes:
        for s_shot in ms.get("shots", []):
            shots.append(s_shot)
            if s_shot.get("beat"):
                matching_beat_ids.add(s_shot["beat"])
            if s_shot.get("end_beat"):
                matching_beat_ids.add(s_shot["end_beat"])
        for b_item in (ms.get("beats") or []):
            if isinstance(b_item, dict) and b_item.get("beat_id"):
                matching_beat_ids.add(b_item["beat_id"])
        for ws_item in (ms.get("world_states") or []):
            if not isinstance(ws_item, dict):
                continue
            ws_bid = str(ws_item.get("beat_id") or "").strip()
            if ws_bid:
                matching_beat_ids.add(ws_bid)
                if ws_bid in seen_world_state_ids:
                    continue
                seen_world_state_ids.add(ws_bid)
            combined_world_states.append(ws_item)
        ms_rb = ms.get("relational_blocking") or {}
        if isinstance(ms_rb, dict):
            for b_item in ms_rb.get("beats", []):
                combined_rel_beats.append(b_item)
                if isinstance(b_item, dict) and b_item.get("beat_id"):
                    matching_beat_ids.add(b_item["beat_id"])

    scene = dict(primary_scene)
    scene["shots"] = shots
    if combined_world_states:
        scene["world_states"] = combined_world_states
    if combined_rel_beats:
        scene["relational_blocking"] = dict(primary_scene.get("relational_blocking") or {})
        scene["relational_blocking"]["beats"] = combined_rel_beats

    all_characters = sequence.get("characters", [])
    global_char_color_map = {
        c["id"]: IDENTITY_COLORS[i % len(IDENTITY_COLORS)]
        for i, c in enumerate(all_characters)
        if c.get("id")
    }
    if active_set_id and len(matching_scenes) < len(all_scenes):
        characters = collect_active_characters_for_set(
            all_characters, shots, combined_rel_beats, combined_world_states
        )
        print(f"  👥 Active characters in set '{active_set_id}': {[c.get('id') for c in characters]} ({len(shots)} shots across {len(matching_scenes)} scene(s))")
    else:
        characters = all_characters
    props = sequence.get("props", [])

    # ----------------------------------------------------
    # 0. Coordinated Lighting State (Slugline-driven Day vs Night)
    # ----------------------------------------------------
    loc_id = (scene.get("location_id") or "").upper()
    scene_slug = (scene.get("slug") or "").upper()
    synopsis = (scene.get("synopsis") or "").upper()
    loc_blobs = json.dumps(sequence.get("locations", [])).upper()
    first_shot_vis = (shots[0].get("visual_details") or "").upper() if shots else ""
    meta_tod = (sequence.get("metadata", {}).get("time_of_day") or "").strip().upper()
    scene_tod = (scene.get("time_of_day") or "").strip().upper()
    if scene_tod in ("NIGHT", "DUSK"):
        is_night_scene = True
    elif scene_tod in ("DAY", "DAWN"):
        is_night_scene = False
    else:
        is_night_scene = (
            "NIGHT" in scene_slug or
            "NIGHT" in loc_id or
            "NIGHT" in synopsis or
            "NIGHT" in loc_blobs or
            "AT NIGHT" in first_shot_vis or
            "NIGHT RAIN" in first_shot_vis or
            meta_tod in ("NIGHT", "DUSK")
        )
    lighting_state = "NIGHT" if is_night_scene else "DAY"
    try:
        from sets.generator.scene_lib import set_scene_lighting_state
        set_scene_lighting_state(lighting_state)
    except Exception:
        try:
            import scene_lib
            scene_lib.set_scene_lighting_state(lighting_state)
        except Exception:
            pass

    # ----------------------------------------------------
    # 1. Capture Set's Built-in Master Wide Anchor & Clean Up Stale Objects
    # ----------------------------------------------------
    preset_master_loc = None
    preset_master_target = None
    preset_master_lens = None
    anchor_cam = bpy.data.objects.get("anchor_cam_CAM_master_wide") or bpy.data.objects.get("CAM_master_wide")
    anchor_tgt = bpy.data.objects.get("anchor_target_CAM_master_wide")
    if anchor_cam:
        preset_master_loc = anchor_cam.matrix_world.translation.copy()
        if getattr(anchor_cam, "type", None) == "CAMERA" and getattr(anchor_cam, "data", None):
            preset_master_lens = float(anchor_cam.data.lens)
    if anchor_tgt:
        preset_master_target = anchor_tgt.matrix_world.translation.copy()
    elif anchor_cam:
        cam_fwd = (anchor_cam.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
        preset_master_target = preset_master_loc + cam_fwd * 4.0

    for obj in list(bpy.data.objects):
        if obj.name.startswith("Human") or obj.name.startswith("Armature") or "bone_shape" in obj.name or obj.name.startswith("Char_") or obj.name.startswith("AutoZoneFaceFill_"):
            try:
                bpy.data.objects.remove(obj, do_unlink=True)
            except Exception:
                pass
        elif obj.name.startswith("CAM_") and (obj.type == 'CAMERA' or re.search(r'_(FP|FT)(\.\d+)?$', obj.name, re.IGNORECASE)):
            try:
                bpy.data.objects.remove(obj, do_unlink=True)
            except Exception:
                pass
        elif obj.get("rest_location_xyz") is not None:
            try:
                r_xyz = obj["rest_location_xyz"]
                obj.location = Vector((float(r_xyz[0]), float(r_xyz[1]), float(r_xyz[2])))
                if getattr(obj, "animation_data", None):
                    obj.animation_data_clear()
            except Exception:
                pass
    _safe_view_layer_update()

    try:
        from render_markers import _ground_tabletop_props
        _ground_tabletop_props()
    except Exception:
        pass

    available_zones = discover_set_zones()
    print(f"  📍 Discovered {len(available_zones)} action zones/empties in set.")

    # ----------------------------------------------------
    # 2. Load Beat Continuity State & Spawn Mannequins
    # ----------------------------------------------------
    char_models = {}  # char_id -> {"sitting": obj, "standing": obj}
    char_postures = {}
    posed_armatures = set()
    shot_resolved_character_poses = {}
    char_colors = {}
    assigned_zone_names = set()
    initial_char_locs = {}
    initial_char_xy = {}
    initial_char_yaws = {}

    rel_blocking = scene.get("relational_blocking") or sequence.get("relational_blocking") or {}
    rel_beats = rel_blocking.get("beats", []) if isinstance(rel_blocking, dict) else []

    # Map (char_id, beat_id) -> actor blocking dict, and beat_id -> full beat dict
    beat_actor_map = {}
    beat_states_by_id = {}
    first_active_actors = {}

    # Load continuity_state.json if available alongside sequence or in out_dir
    seq_dir = os.path.dirname(os.path.abspath(args.sequence))
    continuity_candidates = [
        os.path.join(seq_dir, "continuity_state.json"),
        os.path.join(os.path.abspath(args.out_dir), "continuity_state.json"),
        os.path.join(os.path.abspath(args.out_dir), "director", "continuity_state.json"),
    ]
    continuity_beats = []
    for c_path in continuity_candidates:
        if os.path.exists(c_path):
            try:
                with open(c_path, "r") as cf:
                    loaded = json.load(cf)
                if isinstance(loaded, list) and loaded:
                    continuity_beats = loaded
                    print(f"  📖 Loaded {len(continuity_beats)} beats from {c_path}")
                    break
            except Exception as e:
                print(f"  ⚠️ Failed to load continuity_state.json from {c_path}: {e}")

    active_set_char_ids_upper = {str(c.get("id") or "").upper() for c in characters if c.get("id")}
    loaded_only_count = len(continuity_beats)
    continuity_beats = merge_continuity_beats(
        continuity_beats,
        combined_world_states,
        matching_beat_ids=matching_beat_ids,
        active_char_ids_upper=active_set_char_ids_upper,
        is_multi_set_subset=bool(active_set_id and len(matching_scenes) < len(all_scenes)),
    )
    if continuity_beats and not loaded_only_count and combined_world_states:
        print(f"  📖 Loaded {len(continuity_beats)} beats from scene.world_states")

    voice_only_chars = resolve_voice_only_chars(
        characters,
        continuity_beats=continuity_beats,
        rel_beats=rel_beats,
        shots=shots,
        is_multi_set_subset=bool(active_set_id and len(matching_scenes) < len(all_scenes)),
    )

    if continuity_beats:
        # Seed each actor's preamble/fallback state from where they START their first beat with a known zone
        # (start_zone, else zone), so an implicit opening beat (e.g. the scene's establishing shot) shows every
        # character in their real opening position instead of at the spawn position.
        for b in continuity_beats:
            for aid, ainfo in (b.get("actors") or {}).items():
                aid_u = aid.upper()
                if aid_u in voice_only_chars or aid_u in first_active_actors or not isinstance(ainfo, dict):
                    continue
                known_zone = next(
                    (z for z in (ainfo.get("start_zone"), ainfo.get("zone"))
                     if z and str(z).strip().lower() not in ("unknown", "none", "null")),
                    None,
                )
                if known_zone:
                    first_active_actors[aid_u] = {**ainfo, "zone": known_zone}
        for b in continuity_beats:
            bid = b.get("beat_id")
            if not bid:
                continue
            beat_states_by_id[bid] = b
            actors_dict = b.get("actors") or {}
            effective_actors = actors_dict if actors_dict else first_active_actors
            for aid, ainfo in effective_actors.items():
                if aid.upper() not in voice_only_chars:
                    zone_known = str((ainfo or {}).get("zone") or "").strip().lower() not in ("", "unknown", "none", "null")
                    beat_actor_map[(aid.upper(), bid)] = ainfo if zone_known else first_active_actors.get(aid.upper(), ainfo)

    for b in rel_beats:
        bid = b.get("beat_id")
        if bid and bid not in beat_states_by_id:
            beat_states_by_id[bid] = b
        for a in b.get("actors", []):
            aid = (a.get("id") or a.get("actor_id") or "").upper()
            if aid and bid and aid not in voice_only_chars:
                beat_actor_map[(aid, bid)] = a
                if aid not in first_active_actors:
                    first_active_actors[aid] = a

    # Pre-scan characters to check if any require both sitting and standing variants across beats/shots
    char_needs_postures = {}
    for char_info in characters:
        cid = char_info["id"].upper()
        if cid in voice_only_chars:
            continue
        postures = set()
        if char_info.get("posture"):
            postures.add(normalize_posture(char_info["posture"]))
        if cid in first_active_actors and first_active_actors[cid].get("posture"):
            postures.add(normalize_posture(first_active_actors[cid]["posture"]))
        for s in shots:
            sp = (s.get("character_postures") or {}).get(cid)
            if sp:
                postures.add(normalize_posture(sp))
        for (aid, _bid), ainfo in beat_actor_map.items():
            if aid == cid and ainfo.get("posture"):
                postures.add(normalize_posture(ainfo.get("posture")))
        char_needs_postures[cid] = postures

    room_bounds = discover_room_bounds()
    furniture_obstacles = discover_furniture_obstacles()
    initial_active_obstacles = get_active_obstacle_boxes(furniture_obstacles)
    central_obs_bounds = get_central_obstacle_bounds(initial_active_obstacles)
    seated_zone_owners = collect_seated_zone_owners(list(beat_states_by_id.keys()), beat_actor_map, beat_states_by_id)

    for idx, char_info in enumerate(characters):
        char_id = char_info["id"]
        cid_upper = char_id.upper()
        if cid_upper in voice_only_chars:
            print(f"  🎙️ Skipping 3D mannequin spawn for off-screen character '{char_id}' (presence={char_info.get('presence')})")
            continue
        color_name = global_char_color_map.get(char_id, IDENTITY_COLORS[idx % len(IDENTITY_COLORS)])
        char_colors[char_id] = color_name

        zone_obj, posture = resolve_character_zone_and_posture(
            char_info, scene, assigned_zone_names, available_zones, initial_beat_actors=first_active_actors
        )
        zone_name_lower = zone_obj.name.lower() if zone_obj else ""
        # Use sitting_neutral (arms resting naturally on upper thighs/lap) rather than sitting_neutral_table
        # so seated mannequins never hold their forearms suspended horizontally in mid-air above desks/tables.
        is_table_seat = False

        if zone_obj:
            assigned_zone_names.add(zone_obj.name)
            loc = zone_obj.matrix_world.translation.copy()
        else:
            loc = Vector((idx * 1.5 - ((len(characters) - 1) * 0.75), -2.5, 0.0))

        postures_needed = char_needs_postures.get(cid_upper, {posture})
        has_sitting = "sitting" in postures_needed or posture == "sitting"
        has_standing = "standing" in postures_needed or posture == "standing"

        bed_seat_init = None
        bench_init_xy = None
        if zone_obj and has_sitting:
            bed_seat_init = resolve_bed_edge_seat(
                (loc.x, loc.y),
                zone_obj.name,
                initial_active_obstacles,
                room_bounds,
                chair_name=str(zone_obj.get("chair_object") or ""),
            )
            init_owners = seated_zone_owners.get(zone_name_lower, [])
            if len(init_owners) >= 2 and cid_upper in init_owners:
                if assign_shared_zone_seats(init_owners, find_chair_xys_near_zone(loc), (loc.x, loc.y)) is None:
                    bench_init_xy = resolve_shared_bench_seat_xy(
                        init_owners, cid_upper, (loc.x, loc.y), bed_seat=bed_seat_init
                    )
            if bench_init_xy is not None and posture == "sitting":
                loc = Vector((bench_init_xy[0], bench_init_xy[1], loc.z))
            elif bed_seat_init is not None and posture == "sitting":
                loc = Vector((bed_seat_init["xy"][0], bed_seat_init["xy"][1], loc.z))

        initial_char_xy[char_id] = Vector((loc.x, loc.y, 0.0))

        # Determine initial facing yaw; for seated zones, 3D chair/desk orientation takes precedence over prose compass hints
        init_actor_state = first_active_actors.get(cid_upper, {})
        has_zone_yaw = bool(zone_obj and (zone_obj.get("facing_deg") is not None or zone_obj.get("yaw_deg") is not None))
        if bed_seat_init is not None and posture == "sitting":
            yaw = bed_seat_init["yaw_deg"]
        elif posture == "sitting" and has_zone_yaw:
            yaw = zone_facing_to_actor_yaw(zone_obj)
        elif init_actor_state.get("facing"):
            yaw = compass_to_yaw(init_actor_state.get("facing"), 0.0)
        elif has_zone_yaw:
            yaw = zone_facing_to_actor_yaw(zone_obj)
        else:
            yaw = 0.0

        char_postures[char_id] = posture
        initial_char_yaws[char_id] = yaw
        char_models[char_id] = {}

        if has_sitting:
            if bench_init_xy is not None:
                sit_base_loc = Vector((bench_init_xy[0], bench_init_xy[1], loc.z))
            elif bed_seat_init is not None:
                sit_base_loc = Vector((bed_seat_init["xy"][0], bed_seat_init["xy"][1], loc.z))
            else:
                sit_base_loc = loc
            sit_yaw = bed_seat_init["yaw_deg"] if bed_seat_init is not None else yaw
            sit_seat_z = get_seat_height_for_zone(sit_base_loc, zone_obj=zone_obj)
            sit_pullback = compute_seated_table_pullback(sit_base_loc, sit_yaw, zone_obj=zone_obj)
            sit_loc = sit_base_loc + sit_pullback
            inst_name_sitting = f"Char_{char_id}" if posture == "sitting" else f"Char_{char_id}_sitting"
            print(f"  🪑 Spawning sitting mannequin '{inst_name_sitting}' for {char_id} ({color_name}) at seat {[round(sit_loc.x, 2), round(sit_loc.y, 2), round(sit_seat_z, 2)]} facing {round(sit_yaw, 1)}° (at_table={is_table_seat})...")
            try:
                sitting_obj = spawn_neutral_actor(
                    instance_name=inst_name_sitting,
                    posture="sitting",
                    location=(sit_loc.x, sit_loc.y, sit_seat_z),
                    yaw_deg=sit_yaw,
                    at_table=is_table_seat,
                    description=char_info.get("dna_prompt", ""),
                    character_id=char_id,
                    mannequin_color=color_name
                )
                if sitting_obj:
                    sitting_obj["posture"] = "sitting"
                    measured_hip_z = measure_seated_contact_hip_z(
                        sitting_obj, default_hip_z=float(sitting_obj.get("hip_z_override", 0.83))
                    )
                    sitting_obj["hip_z_override"] = measured_hip_z
                    sitting_obj.location.z = sit_seat_z - measured_hip_z
                    char_models[char_id]["sitting"] = sitting_obj
                    initial_char_locs[f"{char_id}_sitting"] = sitting_obj.location.copy()
                    if posture == "sitting":
                        initial_char_locs[char_id] = sitting_obj.location.copy()

                    mat = _get_or_create_id_material_by_name(color_name)
                    for child in [sitting_obj] + list(getattr(sitting_obj, "children_recursive", [])):
                        if child.type == 'MESH':
                            if child.data.materials:
                                child.data.materials[0] = mat
                            else:
                                child.data.materials.append(mat)
            except Exception as e:
                print(f"  ⚠️ Could not spawn sitting mannequin for {char_id}: {e}")

        if has_standing or not has_sitting:
            stand_loc = Vector((loc.x, loc.y, resolve_standing_floor_z(loc.z, zone_obj)))
            inst_name_standing = f"Char_{char_id}" if (posture == "standing" or not has_sitting) else f"Char_{char_id}_standing"
            key_name = f"{char_id}_standing" if (has_sitting and posture == "sitting") else char_id

            print(f"  🧍 Spawning standing mannequin '{inst_name_standing}' for {char_id} ({color_name}) at {[round(v, 2) for v in stand_loc]} facing {round(yaw, 1)}°...")
            try:
                standing_obj = spawn_neutral_actor(
                    instance_name=inst_name_standing,
                    posture="standing",
                    location=(stand_loc.x, stand_loc.y, stand_loc.z),
                    yaw_deg=yaw,
                    description=char_info.get("dna_prompt", ""),
                    character_id=char_id,
                    mannequin_color=color_name
                )
                if standing_obj:
                    standing_obj["posture"] = "standing"
                    char_models[char_id]["standing"] = standing_obj
                    initial_char_locs[f"{char_id}_standing"] = standing_obj.location.copy()
                    initial_char_locs[key_name] = standing_obj.location.copy()
                    if posture == "standing":
                        initial_char_locs[char_id] = standing_obj.location.copy()

                    mat = _get_or_create_id_material_by_name(color_name)
                    for child in [standing_obj] + list(getattr(standing_obj, "children_recursive", [])):
                        if child.type == 'MESH':
                            if child.data.materials:
                                child.data.materials[0] = mat
                            else:
                                child.data.materials.append(mat)
            except Exception as e:
                print(f"  ⚠️ Could not spawn standing mannequin for {char_id}: {e}")

    # Sync viewport transform graph after spawning actors
    _safe_view_layer_update()

    # Ensure active Action Zones receive readable face-height illumination (safety net for dark zones on pre-built sets)
    referenced_zone_names = set(assigned_zone_names)
    for b_info in beat_actor_map.values():
        if isinstance(b_info, dict):
            for zk in ("zone", "start_zone"):
                zv = str(b_info.get(zk) or "").strip()
                if zv and zv.lower() not in ("unknown", "none", "null"):
                    referenced_zone_names.add(zv)
    active_lighting_zones = [
        z_obj for z_name, z_obj in available_zones.items()
        if not referenced_zone_names or z_name in referenced_zone_names
    ]
    ensure_action_zone_face_lighting(active_lighting_zones, room_bounds=room_bounds)

    # Calculate scene horizontal center from initial character positions
    if initial_char_xy:
        scene_center = sum(initial_char_xy.values(), Vector((0, 0, 0))) / len(initial_char_xy)
    else:
        scene_center = Vector((0, 0, 0))

    # Only refine initial yaw toward conversation centroid for standing characters without explicit facing
    for cid, variants in char_models.items():
        cid_upper = cid.upper()
        has_explicit_facing = bool(first_active_actors.get(cid_upper, {}).get("facing"))
        if has_explicit_facing or char_postures.get(cid) == "sitting":
            continue
        base_loc = initial_char_xy.get(cid, Vector((0, 0, 0)))
        other_locs = [v for k, v in initial_char_xy.items() if k != cid]
        if other_locs:
            other_centroid = sum(other_locs, Vector((0, 0, 0))) / len(other_locs)
            derived_yaw = yaw_to_face((base_loc.x, base_loc.y), (other_centroid.x, other_centroid.y))
            initial_char_yaws[cid] = derived_yaw
            for p_obj in variants.values():
                p_obj.rotation_euler = (0, 0, math.radians(derived_yaw))

    # ----------------------------------------------------
    # 3. Master Wide Camera (CAM_Master_Wide)
    # ----------------------------------------------------
    master_cam_name = "CAM_Master_Wide"
    master_loc, master_target, master_lens = resolve_master_wide_frame0_pose(
        preset_master_loc,
        preset_master_target,
        room_bounds,
        default_lens=24.0,
        preset_lens=preset_master_lens,
    )

    master_cam_obj, master_fp, master_ft = spawn_rigged_camera(
        name=master_cam_name,
        location=master_loc,
        target=master_target,
        lens_mm=master_lens,
        shot_type="WS",
        is_world_space=True
    )
    if master_cam_obj:
        master_cam_obj.data.sensor_width = 36.0
        master_cam_obj.location = master_loc
        look_at(master_cam_obj, master_target)

    # ----------------------------------------------------
    # 3b. Resolve Missing or Action-Zone Subjects Before Camera Pool Creation
    # ----------------------------------------------------
    known_char_ids = [c["id"].upper() for c in characters if c.get("id")]
    known_prop_ids = [p["id"].upper() for p in props if p.get("id")]

    def _is_zone_id(raw_val):
        if not raw_val:
            return True
        s = str(raw_val).strip().lower()
        return s.startswith("zone_") or s.endswith("_zone") or (raw_val in available_zones)

    def _infer_subject_for_shot(shot_dict):
        st = (shot_dict.get("shot_type") or "MS").upper()
        role = str(shot_dict.get("dramatic_role") or "").lower()
        vd = shot_dict.get("visual_details") or ""
        vd_norm = re.sub(r'[._\-]+', ' ', vd.lower())
        vd_norm = re.sub(r'\s+', ' ', vd_norm)

        def _earliest_match(candidates):
            best_id = None
            best_idx = 10**9
            for cid in candidates:
                c_norm = cid.lower().replace('_', ' ').strip()
                idx = vd_norm.find(c_norm)
                if idx != -1 and idx < best_idx:
                    best_idx = idx
                    best_id = cid
                    continue
                for tok in c_norm.split():
                    if len(tok) >= 4:
                        m = re.search(rf'\b{re.escape(tok)}\b', vd_norm)
                        if m and m.start() < best_idx:
                            best_idx = m.start()
                            best_id = cid
            return best_id, best_idx

        earliest_char, char_idx = _earliest_match(known_char_ids)
        earliest_prop, prop_idx = _earliest_match(known_prop_ids)

        if (
            role == "establishing" or
            (st in ("WS", "WIDE", "EWS") and (
                any(k in vd_norm for k in ("establishing", "empty room", "entire room", "formal dining room")) or
                earliest_char is None
            ))
        ):
            return "room.center"

        is_explicit_prop = (
            st == "INSERT" or
            role == "insert" or
            bool(re.search(r'\b(close\s+insert|insert\s+shot|insert\s+on|macro\s+close-up)\b', vd.lower()))
        )
        if is_explicit_prop and earliest_prop:
            return earliest_prop
        if st in ("ECU", "CU") and earliest_prop and prop_idx < char_idx:
            return earliest_prop

        if earliest_char:
            return earliest_char

        dlg_spk = ((shot_dict.get("dialogue") or {}).get("speaker_id") or (shot_dict.get("dialogue") or {}).get("speaker") or "").strip().upper()
        if dlg_spk in known_char_ids:
            return dlg_spk

        if earliest_prop:
            return earliest_prop

        beat_id = shot_dict.get("beat") or ""
        raw_zone = (shot_dict.get("blocking_anchor") or shot_dict.get("subject") or "").strip().lower()
        if raw_zone and beat_id:
            for (aid, bid), ainfo in beat_actor_map.items():
                if bid == beat_id and str(ainfo.get("zone") or "").strip().lower() == raw_zone:
                    return aid

        return "room.center"

    def _shot_has_on_screen_dialogue(shot_dict):
        dlg = shot_dict.get("dialogue") if isinstance(shot_dict, dict) else None
        if not isinstance(dlg, dict):
            return False
        if _is_offscreen_dialogue(dlg):
            return False
        txt = str(dlg.get("text") or "").strip()
        if not txt:
            return False
        spk = str(dlg.get("speaker") or dlg.get("speaker_id") or "").strip().upper()
        if not spk or spk in voice_only_chars:
            return False
        return True

    def get_actor_posture_for_beat(cid, beat_name, shot_postures=None):
        cid_upper = cid.upper()
        if shot_postures and cid_upper in shot_postures:
            return normalize_posture(shot_postures[cid_upper])
        if shot_postures and cid in shot_postures:
            return normalize_posture(shot_postures[cid])
        b_actor = beat_actor_map.get((cid_upper, beat_name)) or first_active_actors.get(cid_upper)
        if b_actor and b_actor.get("posture"):
            return normalize_posture(b_actor.get("posture"))
        return char_postures.get(cid, "standing")

    movable_props = discover_movable_props()
    raw_seq_props = sequence.get("props") if isinstance(sequence, dict) else None
    if isinstance(raw_seq_props, list) and len(raw_seq_props) > 0:
        active_sequence_prop_ids = {
            str(p.get("id") or p.get("prop_id") or "").strip().lstrip("$").upper()
            for p in raw_seq_props
            if isinstance(p, dict) and (p.get("id") or p.get("prop_id"))
        }
        for p in (props or []):
            if isinstance(p, dict) and p.get("id"):
                active_sequence_prop_ids.add(str(p["id"]).strip().lstrip("$").upper())
        for sh in (shots or []):
            if isinstance(sh, dict):
                s_sub = str(sh.get("subject") or "").strip().lstrip("$").upper()
                if s_sub in movable_props:
                    active_sequence_prop_ids.add(s_sub)
    else:
        active_sequence_prop_ids = None
    insert_only_proxy_props = {}
    if bpy and props:
        props_upper_map = {
            str(p.get("id") or "").strip().lstrip("$").upper(): p
            for p in props
            if isinstance(p, dict) and p.get("id") and not p.get("is_motif")
        }
        char_models_upper = {str(k).upper() for k in char_models.keys()}
        target_coll = bpy.data.collections.get("08_Dynamic_Props") or bpy.context.scene.collection
        for p_shot in shots:
            if p_shot.get("is_montage"):
                continue
            p_stype = str(p_shot.get("shot_type") or "").strip().upper()
            p_subj = str(p_shot.get("subject") or "").strip().lstrip("$")
            p_id_u = p_subj.upper()
            if (
                p_stype != "INSERT"
                or not p_id_u
                or p_id_u not in props_upper_map
                or p_id_u in char_models_upper
                or p_id_u == "ROOM.CENTER"
                or p_id_u in insert_only_proxy_props
                or p_id_u in movable_props
            ):
                continue
            existing_loc, _ = find_prop_or_empty_bounds(p_subj, default_loc=None, prefer_zone=False)
            if existing_loc is not None:
                continue
            p_beat = p_shot.get("beat", "")
            p_b_state = beat_states_by_id.get(p_beat)
            holder_pre = resolve_held_prop_holder_id(
                p_subj,
                p_b_state,
                beat_actor_map=beat_actor_map,
                beat_id=p_beat,
                char_ids=list(char_models.keys()),
                voice_only_chars=voice_only_chars,
            )
            if holder_pre is not None:
                continue
            # Spawn real 3D mesh imported from sibling sets when available; else ground fallback proxy on a surface or palm
            proxy_obj = try_append_prop_from_sibling_sets(p_subj, args.blend, target_coll)
            if proxy_obj is not None:
                insert_only_proxy_props[p_id_u] = proxy_obj
                continue

            spawn_xy = (scene_center.x, scene_center.y)
            inter_cids = [str(c).strip().upper() for c in (p_shot.get("interacting_characters") or []) if c]
            candidate_cids = inter_cids + [
                aid for (aid, bid) in beat_actor_map.keys() if bid == p_beat and aid not in inter_cids
            ]
            cand_zone_obj = None
            for c_cand in candidate_cids:
                c_binfo = beat_actor_map.get((c_cand, p_beat)) or {}
                cz_name = str(c_binfo.get("zone") or "").strip()
                cz_obj = available_zones.get(cz_name) if cz_name else None
                if cz_obj is not None:
                    spawn_xy = (cz_obj.matrix_world.translation.x, cz_obj.matrix_world.translation.y)
                    cand_zone_obj = cz_obj
                    break
            if is_handheld_prop_insert(p_shot):
                spawn_xyz = (spawn_xy[0], spawn_xy[1], 1.10)
            else:
                sx, sy, sz_surf = _resolve_proxy_surface_placement(
                    p_shot, spawn_xy, cand_zone_obj, initial_active_obstacles
                )
                spawn_xyz = (sx, sy, sz_surf + 0.001)
            try:
                import bmesh as _bm_proxy
                (px_dx, px_dy, px_dz), px_mat_kind = resolve_insert_proxy_geometry(
                    p_subj, props_upper_map.get(p_id_u)
                )
                mesh_data = bpy.data.meshes.new(f"Prop_{p_subj}_Mesh")
                bm = _bm_proxy.new()
                _bm_proxy.ops.create_cube(bm, size=1.0)
                for v in bm.verts:
                    v.co.x *= px_dx
                    v.co.y *= px_dy
                    v.co.z = (v.co.z + 0.5) * px_dz
                bm.to_mesh(mesh_data)
                bm.free()
                proxy_obj = bpy.data.objects.new(f"Prop_{p_subj}", mesh_data)
                target_coll.objects.link(proxy_obj)
                proxy_obj.location = spawn_xyz
                proxy_obj["is_hero_prop"] = True
                proxy_obj["is_movable_prop"] = True
                proxy_obj["prop_id"] = p_subj
                _proxy_mat_specs = {
                    "paper": ("Mat_Proxy_Paper_Prop", (0.90, 0.88, 0.83, 1.0), 0.0, 0.85),
                    "manila": ("Mat_Proxy_Manila_Prop", (0.76, 0.68, 0.52, 1.0), 0.0, 0.82),
                    "binder": ("Mat_Proxy_Binder_Prop", (0.22, 0.25, 0.30, 1.0), 0.0, 0.68),
                    "metallic": ("Mat_Proxy_Metallic_Prop", (0.48, 0.50, 0.54, 1.0), 0.65, 0.35),
                }
                pm_name, pm_rgba, pm_metal, pm_rough = _proxy_mat_specs.get(px_mat_kind, _proxy_mat_specs["metallic"])
                proxy_mat = bpy.data.materials.get(pm_name)
                if proxy_mat is None:
                    proxy_mat = bpy.data.materials.new(pm_name)
                    if proxy_mat.node_tree is None and hasattr(proxy_mat, "use_nodes"):
                        proxy_mat.use_nodes = True
                    bsdf = proxy_mat.node_tree.nodes.get("Principled BSDF")
                    if bsdf is not None:
                        bsdf.inputs["Base Color"].default_value = pm_rgba
                        if "Metallic" in bsdf.inputs:
                            bsdf.inputs["Metallic"].default_value = pm_metal
                        if "Roughness" in bsdf.inputs:
                            bsdf.inputs["Roughness"].default_value = pm_rough
                proxy_obj.data.materials.append(proxy_mat)
                insert_only_proxy_props[p_id_u] = proxy_obj
                print(
                    f"  📦 Spawned insert-only proxy prop 'Prop_{p_subj}' ({px_mat_kind} "
                    f"{px_dx:.3f}x{px_dy:.3f}x{px_dz:.3f}m) at "
                    f"[{spawn_xyz[0]:.2f}, {spawn_xyz[1]:.2f}, {spawn_xyz[2]:.2f}] for {p_shot.get('shot_id')}"
                )
            except Exception as px_err:
                print(f"  ⚠️ Failed spawning insert-only proxy prop '{p_subj}': {px_err}")

    sequence_modified = False
    pre_transitioned_beats = set()
    for idx, shot in enumerate(shots):
        if shot.get("is_montage"):
            shot["camera_movement"] = "static"
            if isinstance(shot.get("camera"), dict):
                shot["camera"]["camera_movement"] = "static"
            continue

        raw_subj = shot.get("subject")
        if _is_zone_id(raw_subj):
            inferred_subj = _infer_subject_for_shot(shot)
            print(f"  🔧 Auto-resolved shot {shot.get('shot_id')} subject '{raw_subj}' -> '{inferred_subj}'")
            shot["subject"] = inferred_subj
            if inferred_subj == "room.center" and (shot.get("shot_type") or "").upper() in ("WS", "WIDE"):
                shot["lens_mm"] = 24
                if isinstance(shot.get("camera"), dict):
                    shot["camera"]["focal_length_mm"] = 24
            sequence_modified = True

        beat_pre = shot.get("beat", "")
        b_state_pre = beat_states_by_id.get(beat_pre)
        prev_stype_pre = shot.get("shot_type")
        prev_subj_pre = shot.get("subject")
        if normalize_insert_and_hand_shot(
            shot,
            char_ids=list(char_models.keys()),
            voice_only_chars=voice_only_chars,
            props=props,
            movable_props=movable_props,
            beat_state=b_state_pre,
            beat_actor_map=beat_actor_map,
            beat_id=beat_pre,
            find_prop_bounds_fn=lambda pid: find_prop_or_empty_bounds(pid, default_loc=None, prefer_zone=False)[0],
            active_sequence_prop_ids=active_sequence_prop_ids,
        ):
            sequence_modified = True
            print(
                f"  🔧 Normalized INSERT/hand shot {shot.get('shot_id')}: "
                f"{prev_stype_pre}/{prev_subj_pre} -> {shot.get('shot_type')}/{shot.get('subject')}"
                f"{' interacting=' + str(shot.get('interacting_characters')) if shot.get('interacting_characters') else ''}"
            )

        stype_norm = (shot.get("shot_type") or "MS").upper()
        subj_norm = shot.get("subject") or "room.center"
        is_room_s = (subj_norm == "room.center" or "master" in subj_norm.lower() or subj_norm.upper() == loc_id)
        is_char_s = (subj_norm in char_models) or bool(resolve_compound_char_subject(subj_norm, char_models))
        is_prop_s = (stype_norm == "INSERT") or (not is_char_s and not is_room_s)

        # Unmodeled or currently-held-hidden prop INSERT resolution:
        # When a shot targets a prop held by a spawned on-screen character (`held_by:<CHAR>`) that has no
        # visible 3D mesh on any surface in this beat, upgrade it to an MCU (50mm) on the holder character
        # so the camera frames the holder rather than an unrelated tabletop prop on an empty surface.
        if is_prop_s and stype_norm != "2S":
            holder_cid = resolve_held_prop_holder_id(
                subj_norm,
                b_state_pre,
                beat_actor_map=beat_actor_map,
                beat_id=beat_pre,
                char_ids=list(char_models.keys()),
                voice_only_chars=voice_only_chars,
            )
            if holder_cid is not None:
                direct_prop_loc, _ = find_prop_or_empty_bounds(subj_norm, default_loc=None, prefer_zone=False)
                mentioned_3d_prop = _find_earliest_mentioned_3d_prop(shot, props) if stype_norm == "INSERT" else None
                mov_entry_pre = movable_props.get(str(subj_norm).strip().upper().lstrip("$"))
                is_held_hidden = bool(
                    mov_entry_pre
                    and resolve_movable_prop_hidden(
                        subj_norm,
                        mov_entry_pre["default_hidden"],
                        b_state_pre,
                        beat_actor_map=beat_actor_map,
                        beat_id=beat_pre,
                        active_sequence_prop_ids=active_sequence_prop_ids,
                    )
                )
                if (direct_prop_loc is None or is_held_hidden) and mentioned_3d_prop is None:
                    prev_prop_subj = subj_norm
                    shot["shot_type"] = "MCU"
                    shot["subject"] = holder_cid
                    shot["blocking_anchor"] = holder_cid
                    shot["lens_mm"] = 50
                    if isinstance(shot.get("camera"), dict):
                        shot["camera"]["shot_type"] = "MCU"
                        shot["camera"]["focal_length_mm"] = 50
                    shot["visual_details"] = rewrite_visual_details_for_held_prop_mcu(
                        shot.get("visual_details"), prev_prop_subj, holder_cid
                    )
                    stype_norm = "MCU"
                    subj_norm = holder_cid
                    is_room_s = False
                    is_prop_s = False
                    sequence_modified = True
                    print(
                        f"  🔧 Auto-resolved held-prop shot {shot.get('shot_id')} ('{prev_prop_subj}' held_by:{holder_cid}) -> MCU (50mm) on {holder_cid}"
                    )

        # Talking-character camera proximity enforcement:
        # Ensure shots where an on-screen character speaks are framed at conversational distance (MCU, 50mm)
        # rather than a distant wide shot where mouth movements are sub-latent-cell in video generation.
        if _shot_has_on_screen_dialogue(shot) and not is_prop_s:
            dlg_obj = shot.get("dialogue") or {}
            dlg_spk_upper = str(dlg_obj.get("speaker") or dlg_obj.get("speaker_id") or "").strip().upper()
            spk_cid = next((c for c in char_models.keys() if c.upper() == dlg_spk_upper), None)
            on_screen_actor_count = len([c for c in char_models.keys() if c.upper() not in voice_only_chars])
            if spk_cid is not None:
                if stype_norm in ("WS", "WIDE", "EWS", "MWS") or (stype_norm in ("OTS", "2S") and on_screen_actor_count <= 1):
                    prev_stype = stype_norm
                    shot["shot_type"] = "MCU"
                    shot["subject"] = spk_cid
                    if not shot.get("blocking_anchor") or shot.get("blocking_anchor") == "room.center":
                        shot["blocking_anchor"] = spk_cid
                    shot["lens_mm"] = 50
                    if isinstance(shot.get("camera"), dict):
                        shot["camera"]["shot_type"] = "MCU"
                        shot["camera"]["focal_length_mm"] = 50
                    vd_raw = str(shot.get("visual_details") or "")
                    if vd_raw:
                        vd_new = re.sub(
                            r"^(?:extreme\s+wide\s+shot|wide\s+(?:establishing\s+|master\s+)?shot|medium[\s-]+wide\s+shot|medium[\s-]+long\s+shot|full\s+shot)[^:]*:\s*(?:[^,;.]*?\bwhile\s+)?",
                            "Medium close-up: ",
                            vd_raw,
                            flags=re.IGNORECASE,
                        )
                        if vd_new == vd_raw:
                            vd_new = re.sub(
                                r"^(?:extreme\s+wide\s+shot|wide\s+(?:establishing\s+|master\s+)?shot|medium[\s-]+wide\s+shot|medium[\s-]+long\s+shot|full\s+shot)\b",
                                "Medium close-up",
                                vd_raw,
                                flags=re.IGNORECASE,
                            )
                        if vd_new != vd_raw:
                            shot["visual_details"] = vd_new
                    stype_norm = "MCU"
                    subj_norm = spk_cid
                    is_room_s = False
                    is_prop_s = False
                    sequence_modified = True
                    print(
                        f"  🔧 Auto-adjusted talking-character shot {shot.get('shot_id')} ({prev_stype} -> MCU, 50mm on {spk_cid}) for realistic lip-sync proximity"
                    )
                elif float(shot.get("lens_mm") or 50.0) < 50.0:
                    shot["lens_mm"] = 50
                    if isinstance(shot.get("camera"), dict):
                        shot["camera"]["focal_length_mm"] = 50
                    sequence_modified = True

        # Consecutive same-subject character shot angle contrast enforcement:
        # Ensure back-to-back single-character shots of the same subject (e.g. shot_007 -> shot_008)
        # use contrasting horizontal camera angles (3q_frontal vs profile vs frontal), vertical angles,
        # and shot scales so viewers never see two nearly identical camera views in sequence.
        if (
            idx > 0
            and not is_prop_s
            and not is_room_s
            and subj_norm in char_models
            and stype_norm in ("CU", "ECU", "MCU", "MS")
        ):
            prev_shot = shots[idx - 1]
            prev_subj = prev_shot.get("subject") or ""
            prev_stype = (prev_shot.get("shot_type") or "MS").upper()
            if prev_subj == subj_norm and prev_stype in ("CU", "ECU", "MCU", "MS"):
                prev_cam = prev_shot.get("camera") if isinstance(prev_shot.get("camera"), dict) else {}
                curr_cam = shot.get("camera") if isinstance(shot.get("camera"), dict) else {}
                prev_c_ang = str(prev_cam.get("angle") or "3q_frontal_right").strip().lower()
                curr_c_ang = str(curr_cam.get("angle") or "").strip().lower()
                prev_is_prof = "profile" in prev_c_ang
                curr_is_prof = "profile" in curr_c_ang
                if curr_c_ang == prev_c_ang or (prev_is_prof == curr_is_prof and curr_c_ang != "frontal"):
                    side_tok = "left" if "left" in prev_c_ang else "right"
                    new_c_ang = f"3q_frontal_{side_tok}" if prev_is_prof else f"profile_{side_tok}"
                    if not isinstance(shot.get("camera"), dict):
                        shot["camera"] = {}
                    shot["camera"]["angle"] = new_c_ang
                    sequence_modified = True
                prev_v_ang = str(prev_shot.get("angle") or "eye_level").strip().lower()
                curr_v_ang = str(shot.get("angle") or "eye_level").strip().lower()
                if curr_v_ang == prev_v_ang:
                    shot["angle"] = "low" if prev_v_ang == "eye_level" else ("high" if prev_v_ang == "low" else "eye_level")
                    sequence_modified = True

        beat_n = shot.get("beat", "")
        end_beat_n = (shot.get("end_beat") or "").strip()
        has_later_char_in_beat = any(
            (s.get("beat") == beat_n)
            and ((s.get("shot_type") or "MS").upper() != "INSERT")
            and (
                (s.get("subject") in char_models)
                or (s.get("subject") == "room.center")
                or ("master" in str(s.get("subject") or "").lower())
            )
            for s in shots[idx + 1:]
        )

        if end_beat_n and end_beat_n != beat_n and not is_prop_s and not has_later_char_in_beat:
            next_opens_no_dlg = (
                idx + 1 < len(shots)
                and shots[idx + 1].get("beat") == end_beat_n
                and not _shot_has_on_screen_dialogue(shots[idx + 1])
            )
            for _cid in char_models.keys():
                _is_absent_s = is_actor_absent_from_beat(
                    _cid, beat_n, beat_states_by_id, shot_subj=subj_norm, shot_char_postures=shot.get("character_postures") or {}
                )
                _is_absent_e = is_actor_absent_from_beat(
                    _cid, end_beat_n, beat_states_by_id, shot_subj=subj_norm
                )
                _ep = get_actor_posture_for_beat(_cid, end_beat_n, {})
                _sp = _ep if (_is_absent_s and not _is_absent_e) else get_actor_posture_for_beat(_cid, beat_n, shot.get("character_postures") or {})
                _ba = beat_actor_map.get((_cid.upper(), end_beat_n)) or first_active_actors.get(_cid.upper()) or {}
                _oa = (beat_actor_map.get((_cid.upper(), beat_n)) or {}) if _is_absent_s else (beat_actor_map.get((_cid.upper(), beat_n)) or first_active_actors.get(_cid.upper()) or {})
                _ez = (_ba.get("zone") or "").strip()
                _sz = resolve_transition_start_zone(_ba, _oa, _ez, is_absent_start=_is_absent_s)
                # If standing -> sitting across zones (chair is at destination _ez, not origin _sz) and the next shot
                # is a non-dialogue opening shot of end_beat_n (e.g. shot_021 -> shot_022), defer the walk+sit to next shot.
                if _sp == "standing" and _ep == "sitting" and _sz and _ez and _sz.lower() != _ez.lower() and next_opens_no_dlg:
                    break
                if _sp != _ep or (_sz and _ez and _sz.lower() != _ez.lower()):
                    if (shot.get("camera_movement") or "static").strip().lower() == "static":
                        new_move = "tilt_up" if (_sp != _ep and _ep == "standing") else ("tilt_down" if (_sp != _ep and _ep == "sitting") else "pan_left")
                        shot["camera_movement"] = new_move
                        if isinstance(shot.get("camera"), dict):
                            shot["camera"]["movement"] = new_move
                        sequence_modified = True
                    if _sp != _ep and stype_norm in ("CU", "ECU") and subj_norm == _cid:
                        shot["shot_type"] = "MS"
                        shot["lens_mm"] = 35
                        if isinstance(shot.get("camera"), dict):
                            shot["camera"]["shot_type"] = "MS"
                            shot["camera"]["focal_length_mm"] = 35
                        sequence_modified = True
                    if not next_opens_no_dlg:
                        pre_transitioned_beats.add(end_beat_n)
                    break
        elif (
            idx > 0
            and shots[idx - 1].get("beat") != beat_n
            and beat_n not in pre_transitioned_beats
            and not is_prop_s
        ):
            prev_beat_n = shots[idx - 1].get("beat", "")
            for _cid in char_models.keys():
                _ba = beat_actor_map.get((_cid.upper(), beat_n)) or first_active_actors.get(_cid.upper()) or {}
                _oa = beat_actor_map.get((_cid.upper(), prev_beat_n)) or first_active_actors.get(_cid.upper()) or {}
                _raw_sz = (_ba.get("start_zone") or "").strip()
                _orig_z = (_oa.get("zone") or "").strip()
                _sz = _raw_sz or _orig_z
                _ez = (_ba.get("zone") or "").strip()
                if _raw_sz and _ez and _raw_sz.lower() == _ez.lower() and _orig_z and _orig_z.lower() != _ez.lower():
                    continue
                _sp = get_actor_posture_for_beat(_cid, prev_beat_n, {})
                _ep = get_actor_posture_for_beat(_cid, beat_n, {} if _ba.get("posture") else (shot.get("character_postures") or {}))
                if _sp != _ep or (_sz and _ez and _sz.lower() != _ez.lower()):
                    if (shot.get("camera_movement") or "static").strip().lower() == "static":
                        new_move = "pan_right" if _ep == "sitting" else "pan_left"
                        shot["camera_movement"] = new_move
                        if isinstance(shot.get("camera"), dict):
                            shot["camera"]["movement"] = new_move
                            shot["camera"]["camera_movement"] = new_move
                        sequence_modified = True
                    if _shot_has_on_screen_dialogue(shot) and subj_norm == _cid and stype_norm in ("MCU", "CU", "ECU"):
                        shot["shot_type"] = "MS"
                        shot["lens_mm"] = 50
                        if isinstance(shot.get("camera"), dict):
                            shot["camera"]["shot_type"] = "MS"
                            shot["camera"]["focal_length_mm"] = 50
                        stype_norm = "MS"
                        sequence_modified = True
                    break

    # ----------------------------------------------------
    # 5. Beat Movement & Posture Resolver (Actor Dynamic Blocking)
    # ----------------------------------------------------

    def get_actor_posture_for_beat(cid, beat_name, shot_postures=None):
        cid_upper = cid.upper()
        if shot_postures and cid_upper in shot_postures:
            return normalize_posture(shot_postures[cid_upper])
        if shot_postures and cid in shot_postures:
            return normalize_posture(shot_postures[cid])
        b_actor = beat_actor_map.get((cid_upper, beat_name)) or first_active_actors.get(cid_upper)
        if b_actor and b_actor.get("posture"):
            return normalize_posture(b_actor.get("posture"))
        return char_postures.get(cid, "standing")

    def _unwrap_yaw(prev_yaw, next_yaw):
        diff = (float(next_yaw) - float(prev_yaw) + 180.0) % 360.0 - 180.0
        return float(prev_yaw) + diff

    # Shared seated zones (e.g. a two-person table zone whose anchor is the table centre): every character
    # seated there owns one of the surrounding chairs for the whole movie instead of sitting at the anchor.
    shared_seat_cache = {}

    def get_shared_zone_seat(zone_name, zone_loc, cid_upper):
        """Returns (x, y) of cid's own chair in a shared seated zone, or None to keep single-anchor behaviour."""
        zone_key = zone_name.strip().lower()
        owners = seated_zone_owners.get(zone_key, [])
        if cid_upper not in owners:
            if zone_key not in seated_zone_owners and find_chair_for_zone(zone_loc) is None:
                solo_cache_key = (zone_key, cid_upper)
                if solo_cache_key not in shared_seat_cache:
                    shared_seat_cache[solo_cache_key] = assign_shared_zone_seats(
                        [cid_upper], find_chair_xys_near_zone(zone_loc), (zone_loc.x, zone_loc.y)
                    )
                solo_seats = shared_seat_cache[solo_cache_key]
                return solo_seats.get(cid_upper) if solo_seats else None
            return None
        if zone_key not in shared_seat_cache:
            seats = None
            if len(owners) >= 2 or find_chair_for_zone(zone_loc) is None:
                seats = assign_shared_zone_seats(owners, find_chair_xys_near_zone(zone_loc), (zone_loc.x, zone_loc.y))
                if seats:
                    seat_desc = ", ".join(f"{o}@[{s[0]:.2f}, {s[1]:.2f}]" for o, s in seats.items())
                    print(f"  🪑 Shared seated zone '{zone_name}': assigned own chairs {seat_desc}")
                elif len(owners) >= 2:
                    print(f"  ⚠️ Shared seated zone '{zone_name}' has fewer chairs than seated characters {owners}; spreading along the seat instead.")
            shared_seat_cache[zone_key] = seats
        seats = shared_seat_cache[zone_key]
        return seats.get(cid_upper) if seats else None

    def get_shared_bench_seat(zone_name, zone_loc, cid_upper, zone_obj=None, bed_seat_override=None):
        """Returns (x, y) of cid_upper's stable slot on a shared bench/sofa/bed zone when fewer chairs than owners exist."""
        if get_shared_zone_seat(zone_name, zone_loc, cid_upper) is not None:
            return None
        zone_key = zone_name.strip().lower()
        owners = seated_zone_owners.get(zone_key, [])
        if len(owners) < 2 or cid_upper not in owners:
            return None
        b_seat = (
            bed_seat_override
            if bed_seat_override is not None
            else resolve_bed_edge_seat(
                (zone_loc.x, zone_loc.y),
                zone_name,
                initial_active_obstacles,
                room_bounds,
                chair_name=str(zone_obj.get("chair_object") or "") if zone_obj else "",
            )
        )
        return resolve_shared_bench_seat_xy(owners, cid_upper, (zone_loc.x, zone_loc.y), bed_seat=b_seat)

    def get_actor_pose_for_beat(cid, beat_name, active_posture="standing", override_zone=None):
        """Returns (loc, gaze_yaw, torso_yaw, head_offset_deg) separating root torso orientation from head/neck turn."""
        active_posture = normalize_posture(active_posture)
        base_yaw = initial_char_yaws.get(cid, 0.0)
        cid_upper = cid.upper()

        b_actor = beat_actor_map.get((cid_upper, beat_name)) or first_active_actors.get(cid_upper)
        if b_actor or override_zone:
            raw_z = override_zone or (b_actor.get("zone") if b_actor else None)
            zone_name = raw_z if (raw_z and str(raw_z).strip().lower() not in ("unknown", "none", "null")) else None
            if zone_name:
                zone_obj = available_zones.get(zone_name)
                zone_loc = zone_obj.matrix_world.translation.copy() if zone_obj else find_prop_or_empty_loc(zone_name, prefer_zone=True)
                if zone_loc is not None:
                    loc = zone_loc.copy()
                    zone_has_explicit_facing = bool(zone_obj and (zone_obj.get("facing_deg") is not None or zone_obj.get("yaw_deg") is not None))
                    zone_default_yaw = zone_facing_to_actor_yaw(zone_obj, default_yaw=base_yaw)
                    zone_has_chair = bool(zone_obj and (zone_obj.get("chair_object") or zone_obj.get("surface_object")))
                    explicit_yaw = resolve_zone_explicit_yaw(
                        b_actor,
                        zone_name,
                        zone_default_yaw,
                        override_zone=override_zone,
                        posture=active_posture,
                        zone_has_chair=zone_has_chair,
                        zone_has_explicit_facing=zone_has_explicit_facing,
                    )

                    # Check how many actors occupy this exact zone in this beat, and discover conversation partner locations
                    same_zone_actors = []
                    # Every actor whose beat zone is this zone, even when the pose is computed for an explicit
                    # override_zone (walk start/end poses), so walk endpoints get the same spread as held poses.
                    zone_mates = []
                    other_zone_locs = []
                    other_zone_names = []
                    for char_entry in characters:
                        other_cid = char_entry["id"].upper()
                        if other_cid in voice_only_chars or is_actor_absent_from_beat(other_cid, beat_name, beat_states_by_id):
                            continue
                        other_b = beat_actor_map.get((other_cid, beat_name)) or first_active_actors.get(other_cid)
                        if not other_b:
                            continue
                        other_zname = (other_b.get("zone") or "").strip()
                        if other_zname.lower() in ("", "unknown", "none", "null"):
                            continue
                        if other_zname.lower() == zone_name.strip().lower():
                            zone_mates.append(other_cid)
                            if override_zone is None:
                                same_zone_actors.append(other_cid)
                            elif other_cid != cid_upper:
                                other_start_z = (other_b.get("start_zone") or "").strip()
                                if other_start_z and other_start_z.lower() not in ("unknown", "none", "null") and other_start_z.lower() != zone_name.strip().lower():
                                    oz_obj = available_zones.get(other_start_z)
                                    oz_loc = oz_obj.matrix_world.translation.copy() if oz_obj else find_prop_or_empty_loc(other_start_z, prefer_zone=True)
                                    if oz_loc is not None:
                                        oz_seat = get_shared_zone_seat(other_start_z, oz_loc, other_cid)
                                        if oz_seat is not None:
                                            oz_loc = Vector((oz_seat[0], oz_seat[1], oz_loc.z))
                                        elif get_actor_posture_for_beat(other_cid, beat_name) == "sitting":
                                            oz_bench = get_shared_bench_seat(other_start_z, oz_loc, other_cid, zone_obj=oz_obj)
                                            if oz_bench is not None:
                                                oz_loc = Vector((oz_bench[0], oz_bench[1], oz_loc.z))
                                            else:
                                                oz_bed = resolve_bed_edge_seat(
                                                    (oz_loc.x, oz_loc.y),
                                                    other_start_z,
                                                    initial_active_obstacles,
                                                    room_bounds,
                                                    chair_name=str(oz_obj.get("chair_object") or "") if oz_obj else "",
                                                )
                                                if oz_bed is not None:
                                                    oz_loc = Vector((oz_bed["xy"][0], oz_bed["xy"][1], oz_loc.z))
                                        other_zone_locs.append(oz_loc)
                                        other_zone_names.append(other_start_z.lower())
                        elif other_zname and other_cid != cid_upper:
                            oz_obj = available_zones.get(other_zname)
                            oz_loc = oz_obj.matrix_world.translation.copy() if oz_obj else find_prop_or_empty_loc(other_zname, prefer_zone=True)
                            if oz_loc is not None:
                                oz_seat = get_shared_zone_seat(other_zname, oz_loc, other_cid)
                                if oz_seat is not None:
                                    oz_loc = Vector((oz_seat[0], oz_seat[1], oz_loc.z))
                                elif get_actor_posture_for_beat(other_cid, beat_name) == "sitting":
                                    oz_bench = get_shared_bench_seat(other_zname, oz_loc, other_cid, zone_obj=oz_obj)
                                    if oz_bench is not None:
                                        oz_loc = Vector((oz_bench[0], oz_bench[1], oz_loc.z))
                                    else:
                                        oz_bed = resolve_bed_edge_seat(
                                            (oz_loc.x, oz_loc.y),
                                            other_zname,
                                            initial_active_obstacles,
                                            room_bounds,
                                            chair_name=str(oz_obj.get("chair_object") or "") if oz_obj else "",
                                        )
                                        if oz_bed is not None:
                                            oz_loc = Vector((oz_bed["xy"][0], oz_bed["xy"][1], oz_loc.z))
                                other_zone_locs.append(oz_loc)
                                other_zone_names.append(other_zname.lower())

                    # Seated actors sharing a zone must not occupy the same spot: give each its own chair,
                    # or spread them along the seat when the zone has no chair per actor (e.g. a sofa).
                    seat_override = None
                    bed_seat = None
                    co_seated = []
                    if active_posture == "sitting":
                        bed_seat = resolve_bed_edge_seat(
                            (zone_loc.x, zone_loc.y),
                            zone_name,
                            initial_active_obstacles,
                            room_bounds,
                            chair_name=str(zone_obj.get("chair_object") or "") if zone_obj else "",
                        )
                        if bed_seat is not None:
                            zone_loc = Vector((bed_seat["xy"][0], bed_seat["xy"][1], zone_loc.z))
                            loc = zone_loc.copy()
                            explicit_yaw = bed_seat["yaw_deg"]
                        co_seated = [a for a in zone_mates if get_actor_posture_for_beat(a, beat_name) == "sitting"]
                        own_seat = get_shared_zone_seat(zone_name, zone_loc, cid_upper)
                        own_bench_seat = (
                            get_shared_bench_seat(zone_name, zone_loc, cid_upper, zone_obj=zone_obj, bed_seat_override=bed_seat)
                            if own_seat is None
                            else None
                        )
                        if own_seat is not None:
                            seat_override = Vector((own_seat[0], own_seat[1], zone_loc.z))
                            explicit_yaw = yaw_to_face(own_seat, (zone_loc.x, zone_loc.y))
                            for mate in co_seated:
                                mate_seat = get_shared_zone_seat(zone_name, zone_loc, mate) if mate != cid_upper else None
                                if mate_seat is not None:
                                    other_zone_locs.append(Vector((mate_seat[0], mate_seat[1], zone_loc.z)))
                        elif own_bench_seat is not None:
                            seat_override = Vector((own_bench_seat[0], own_bench_seat[1], zone_loc.z))
                            for mate in co_seated:
                                if mate != cid_upper:
                                    mate_bench = get_shared_bench_seat(
                                        zone_name, zone_loc, mate, zone_obj=zone_obj, bed_seat_override=bed_seat
                                    )
                                    if mate_bench is not None:
                                        other_zone_locs.append(Vector((mate_bench[0], mate_bench[1], zone_loc.z)))
                        elif len(co_seated) >= 2 and cid_upper in co_seated:
                            beat_axis = (beat_states_by_id.get(beat_name, {}) or {}).get("axis_of_action") or {}
                            ordered_seated = order_actors_by_axis(co_seated, beat_axis)
                            if bed_seat is not None:
                                seat_lat_axis = Vector((bed_seat["lat_axis"][0], bed_seat["lat_axis"][1], 0.0))
                            else:
                                seat_lat_axis = Vector((0.0, 1.0, 0.0)) if abs(zone_loc.x) >= abs(zone_loc.y) else Vector((1.0, 0.0, 0.0))

                            def _bed_or_sofa_slot_pos(slot_i):
                                slot_off = (slot_i - (len(ordered_seated) - 1) / 2.0) * SHARED_ZONE_SEAT_SPACING_M
                                pos = zone_loc + seat_lat_axis * slot_off
                                if bed_seat is not None:
                                    b_box = bed_seat["box"]
                                    if abs(seat_lat_axis.x) >= abs(seat_lat_axis.y):
                                        pos.x = max(float(b_box["x_min"]) + 0.24, min(float(b_box["x_max"]) - 0.24, pos.x))
                                    else:
                                        pos.y = max(float(b_box["y_min"]) + 0.24, min(float(b_box["y_max"]) - 0.24, pos.y))
                                return pos

                            my_idx = ordered_seated.index(cid_upper)
                            seat_override = _bed_or_sofa_slot_pos(my_idx)
                            if bed_seat is not None:
                                for mate_i, mate in enumerate(ordered_seated):
                                    if mate != cid_upper:
                                        other_zone_locs.append(_bed_or_sofa_slot_pos(mate_i))
                        if seat_override is not None:
                            loc = seat_override.copy()
                    elif active_posture == "standing":
                        # Standing at a shared seated zone (rising from / walking to one's chair): stand just behind
                        # one's own chair, facing the table, so the stand/sit swap and walks start where the chair is.
                        own_seat = get_shared_zone_seat(zone_name, zone_loc, cid_upper)
                        away_from_table = Vector((own_seat[0] - zone_loc.x, own_seat[1] - zone_loc.y, 0.0)) if own_seat is not None else None
                        if away_from_table is not None and away_from_table.length > 1e-3:
                            away_from_table.normalize()
                            seat_override = Vector((own_seat[0], own_seat[1], resolve_standing_floor_z(zone_loc.z, zone_obj))) + away_from_table * SHARED_ZONE_STAND_STEP_M
                            explicit_yaw = yaw_to_face((seat_override.x, seat_override.y), (zone_loc.x, zone_loc.y))
                            loc = seat_override.copy()
                            for mate in zone_mates:
                                mate_seat = get_shared_zone_seat(zone_name, zone_loc, mate) if mate != cid_upper else None
                                if mate_seat is not None:
                                    other_zone_locs.append(Vector((mate_seat[0], mate_seat[1], zone_loc.z)))
                    # Conversational proximity pull-in: when two standing actors are placed on opposite perimeter walls
                    # (> 3.1m apart, e.g. fridge_zone vs stove_zone) and neither is at a doorway/archway threshold,
                    # step inward toward the conversational aisle (within 1.15m of zone anchor, collision-free)
                    # so they converse at natural human distance rather than across opposite walls of the room.
                    if (
                        len(same_zone_actors) < 2
                        and len(zone_mates) < 2
                        and seat_override is None
                        and active_posture == "standing"
                        and other_zone_locs
                        and not any(tok in zone_name.lower() for tok in ("door", "arch", "entry", "exit"))
                        and not any(any(tok in ozn for tok in ("door", "arch", "entry", "exit")) for ozn in other_zone_names)
                    ):
                        partner_xy0 = other_zone_locs[0]
                        to_partner_vec = Vector((partner_xy0.x - loc.x, partner_xy0.y - loc.y, 0.0))
                        if to_partner_vec.length > 3.10 and abs(loc.x) > 1.50 and abs(partner_xy0.x) > 1.50 and (loc.x * partner_xy0.x < 0.0):
                            pull_dist = min(1.05, (to_partner_vec.length - 2.10) * 0.50)
                            cand_pull = Vector((
                                loc.x + (to_partner_vec.x / to_partner_vec.length) * pull_dist,
                                max(loc.y, partner_xy0.y - 0.15) if partner_xy0.y > 0.80 else loc.y + (to_partner_vec.y / to_partner_vec.length) * pull_dist * 0.5,
                                loc.z,
                            ))
                            safe_pull = resolve_collision_free_pos(
                                cand_pull,
                                initial_active_obstacles,
                                posture="standing",
                                room_bounds=room_bounds,
                                prefer_xy=(partner_xy0.x, partner_xy0.y),
                            )
                            delta_from_zone = Vector((safe_pull.x - zone_loc.x, safe_pull.y - zone_loc.y, 0.0))
                            if delta_from_zone.length <= 1.25:
                                loc = safe_pull

                    # De-collide multiple standing actors sharing the same zone (e.g. both at sideboard_zone)
                    if override_zone is not None and cid_upper not in zone_mates:
                        zone_mates.append(cid_upper)
                    decollide_actors = same_zone_actors if override_zone is None else zone_mates
                    if len(decollide_actors) >= 2 and active_posture == "standing" and seat_override is None:
                        beat_state = beat_states_by_id.get(beat_name, {})
                        axis_info = beat_state.get("axis_of_action") or {}

                        # Sort deterministically so actor_a is placed on a_side (south=-Y / west=-X)
                        ordered = order_actors_by_axis(decollide_actors, axis_info)
                        slot_idx = ordered.index(cid_upper) if cid_upper in ordered else 0
                        offset_m = (slot_idx - (len(ordered) - 1) / 2.0) * 1.00

                        # Lateral axis along wall/furniture and inward normal toward open room center (0, 0)
                        if abs(zone_loc.x) >= abs(zone_loc.y):
                            lat_axis = Vector((0.0, 1.0, 0.0))
                            to_room_perp = Vector((-1.0 if zone_loc.x > 0 else 1.0, 0.0, 0.0))
                        else:
                            lat_axis = Vector((1.0, 0.0, 0.0))
                            to_room_perp = Vector((0.0, -1.0 if zone_loc.y > 0 else 1.0, 0.0))

                        # Step 0.18m clear of wall furniture and spread laterally along zone
                        loc = loc + lat_axis * offset_m + to_room_perp * 0.18

                        # Turn ~70 degrees toward conversation partner with a natural ~20 degree open angle
                        # toward the room interior so characters visibly face each other while talking.
                        partner_dir = -lat_axis if offset_m > 0 else lat_axis
                        face_vec = (partner_dir * 0.94 + to_room_perp * 0.34).normalized()
                        gaze_yaw = math.degrees(math.atan2(-face_vec.x, face_vec.y))
                        torso_vec = (partner_dir * 0.72 + to_room_perp * 0.69).normalized()
                        torso_yaw = math.degrees(math.atan2(-torso_vec.x, torso_vec.y))
                        head_offset_deg = max(-35.0, min(35.0, _unwrap_yaw(0.0, gaze_yaw - torso_yaw)))
                        gaze_yaw = torso_yaw + head_offset_deg
                    else:
                        face_target = b_actor.get("face") if b_actor else None
                        is_tabletop_prop_axis = False
                        axis_zone_loc = None
                        if not face_target:
                            axis_kind, axis_target = resolve_beat_axis_partner_target(
                                cid_upper, beat_name, beat_states_by_id, beat_order=list(beat_states_by_id.keys())
                            )
                            if axis_kind == "prop":
                                face_target = axis_target
                                if active_posture == "sitting":
                                    is_tabletop_prop_axis = True
                            elif axis_kind == "zone" and not other_zone_locs:
                                az_obj = available_zones.get(axis_target)
                                az_loc = az_obj.matrix_world.translation.copy() if az_obj else find_prop_or_empty_loc(axis_target, prefer_zone=True)
                                if az_loc is not None and math.hypot(az_loc.x - loc.x, az_loc.y - loc.y) > 0.25:
                                    face_target = axis_target
                                    axis_zone_loc = az_loc
                        if other_zone_locs:
                            partner_xy = other_zone_locs[0]
                            partner_yaw = yaw_to_face((loc.x, loc.y), (partner_xy.x, partner_xy.y))
                        elif face_target:
                            target_pos = (
                                axis_zone_loc
                                if axis_zone_loc is not None
                                else (initial_char_xy.get(face_target) or find_prop_or_empty_loc(face_target) or scene_center)
                            )
                            partner_yaw = yaw_to_face((loc.x, loc.y), (target_pos.x, target_pos.y))
                        else:
                            partner_yaw = explicit_yaw

                        if active_posture == "sitting":
                            if is_tabletop_prop_axis:
                                torso_yaw = explicit_yaw
                                delta_to_partner = _unwrap_yaw(0.0, partner_yaw - torso_yaw)
                                head_offset_deg = max(-8.0, min(8.0, delta_to_partner * 0.20))
                                gaze_yaw = torso_yaw + head_offset_deg
                            elif other_zone_locs:
                                p_xy = other_zone_locs[-1]
                                torso_yaw, head_offset_deg, gaze_yaw = compute_partner_aim_pose(
                                    (loc.x, loc.y), (p_xy.x, p_xy.y), explicit_yaw, posture="sitting"
                                )
                                if (bed_seat is not None or own_bench_seat is not None) and len(co_seated) >= 2:
                                    torso_delta = max(-22.0, min(22.0, _unwrap_yaw(0.0, torso_yaw - explicit_yaw)))
                                    torso_yaw = explicit_yaw + torso_delta
                                    head_offset_deg = max(-58.0, min(58.0, _unwrap_yaw(0.0, partner_yaw - torso_yaw)))
                                    gaze_yaw = torso_yaw + head_offset_deg
                            else:
                                torso_yaw = explicit_yaw
                                delta_to_partner = _unwrap_yaw(0.0, partner_yaw - torso_yaw)
                                head_offset_deg = max(-58.0, min(58.0, delta_to_partner * 0.82))
                                gaze_yaw = torso_yaw + head_offset_deg
                        elif not other_zone_locs and not face_target:
                            rad_exp = math.radians(explicit_yaw)
                            exp_fwd = Vector((-math.sin(rad_exp), math.cos(rad_exp), 0.0))
                            to_center = Vector((-loc.x, -loc.y, 0.0))
                            if to_center.length > 0.5 and exp_fwd.dot(to_center.normalized()) < -0.35:
                                if loc.y < -2.20 and exp_fwd.y < -0.5:
                                    # Standing at south perimeter door zone: face into the room toward the central console/speakerphone
                                    partner_yaw = yaw_to_face((loc.x, loc.y), (0.0, 0.20))
                                    torso_yaw = partner_yaw
                                    head_offset_deg = 0.0
                                    gaze_yaw = torso_yaw
                                elif abs(loc.x) > 1.75 and abs(exp_fwd.x) > 0.5:
                                    # Standing at East/West wall zone (e.g. corkboard_zone): angle 3/4 toward the wall and open room
                                    turn_sign = 1.0 if loc.x < 0 else -1.0
                                    torso_yaw = _unwrap_yaw(explicit_yaw, explicit_yaw + 16.0 * turn_sign)
                                    head_offset_deg = 12.0 * turn_sign
                                    gaze_yaw = torso_yaw + head_offset_deg
                                elif loc.y > 2.20 and exp_fwd.y > 0.5:
                                    # Standing at North window zone: angle 3/4 toward the window and West room interior so cameras see the actor's face
                                    torso_yaw = _unwrap_yaw(explicit_yaw, explicit_yaw + 22.0)
                                    head_offset_deg = 16.0
                                    gaze_yaw = torso_yaw + head_offset_deg
                                else:
                                    torso_yaw = explicit_yaw
                                    head_offset_deg = 0.0
                                    gaze_yaw = explicit_yaw
                            else:
                                torso_yaw = explicit_yaw
                                head_offset_deg = 0.0
                                gaze_yaw = explicit_yaw
                        else:
                            # Standing actors split orientation naturally between architectural torso stance and head/neck turn
                            delta_to_partner = _unwrap_yaw(0.0, partner_yaw - explicit_yaw)
                            head_offset_deg = max(-20.0, min(20.0, delta_to_partner * 0.45))
                            torso_yaw = _unwrap_yaw(explicit_yaw, partner_yaw - head_offset_deg)
                            gaze_yaw = torso_yaw + head_offset_deg

                    if active_posture == "standing":
                        loc.z = resolve_standing_floor_z(loc.z, zone_obj)
                    else:
                        seat_ref = seat_override if seat_override is not None else zone_loc
                        seat_zone_obj = zone_obj if (seat_override is None or bed_seat is not None) else None
                        pullback_vec = compute_seated_table_pullback(seat_ref, explicit_yaw, zone_obj=seat_zone_obj)
                        loc = loc + pullback_vec
                        seat_z = get_seat_height_for_zone(seat_ref, zone_obj=seat_zone_obj)
                        sit_obj = char_models.get(cid, {}).get("sitting")
                        hip_z = float(sit_obj.get("hip_z_override", 0.83)) if sit_obj else 0.83
                        loc.z = seat_z - hip_z

                    return loc, gaze_yaw, torso_yaw, head_offset_deg

        if active_posture == "standing":
            loc_key = f"{cid}_standing" if f"{cid}_standing" in initial_char_locs else cid
            return initial_char_locs.get(loc_key, Vector((0, 0, 0))).copy(), base_yaw, base_yaw, 0.0
        else:
            loc_key = f"{cid}_sitting" if f"{cid}_sitting" in initial_char_locs else cid
            return initial_char_locs.get(loc_key, Vector((0, 0, 0))).copy(), base_yaw, base_yaw, 0.0

    def get_actor_loc_for_beat(cid, beat_name, active_posture="standing", override_zone=None):
        loc, gaze_yaw, _, _ = get_actor_pose_for_beat(cid, beat_name, active_posture, override_zone)
        return loc, gaze_yaw

    def get_actor_resting_zone_yaw(cid, beat_name):
        """Returns the actor's resting chair/zone stance yaw (before partner-aim turn) for beat_name."""
        cid_u = cid.upper()
        b_act = beat_actor_map.get((cid_u, beat_name)) or first_active_actors.get(cid_u)
        z_name = (b_act.get("zone") or "").strip() if b_act else ""
        if z_name and z_name.lower() not in ("unknown", "none", "null"):
            z_obj = available_zones.get(z_name)
            z_loc = z_obj.matrix_world.translation.copy() if z_obj else find_prop_or_empty_loc(z_name, prefer_zone=True)
            if z_loc is not None:
                own_s = get_shared_zone_seat(z_name, z_loc, cid_u)
                if own_s is not None:
                    return yaw_to_face(own_s, (z_loc.x, z_loc.y))
                if get_actor_posture_for_beat(cid, beat_name) == "sitting":
                    bed_seat_r = resolve_bed_edge_seat(
                        (z_loc.x, z_loc.y),
                        z_name,
                        initial_active_obstacles,
                        room_bounds,
                        chair_name=str(z_obj.get("chair_object") or "") if z_obj else "",
                    )
                    if bed_seat_r is not None:
                        return bed_seat_r["yaw_deg"]
                if z_obj is not None:
                    fwd_v = z_obj.matrix_world.to_3x3() @ Vector((0.0, 1.0, 0.0))
                    if fwd_v.length > 1e-4:
                        return math.degrees(math.atan2(-fwd_v.x, fwd_v.y))
                return yaw_to_face((z_loc.x, z_loc.y), (scene_center.x, scene_center.y))
        return initial_char_yaws.get(cid, 0.0)

    def get_zone_chair_yaw(cid_arg, zone_arg, fallback_yaw):
        """Returns chair facing yaw (degrees, 0=+Y) for an explicit zone_arg and actor."""
        z_clean = (zone_arg or "").strip()
        if z_clean and z_clean.lower() not in ("unknown", "none", "null"):
            z_obj = available_zones.get(z_clean)
            z_loc = z_obj.matrix_world.translation.copy() if z_obj else find_prop_or_empty_loc(z_clean, prefer_zone=True)
            if z_loc is not None:
                own_s = get_shared_zone_seat(z_clean, z_loc, cid_arg.upper())
                if own_s is not None:
                    return yaw_to_face(own_s, (z_loc.x, z_loc.y))
                bed_seat_c = resolve_bed_edge_seat(
                    (z_loc.x, z_loc.y),
                    z_clean,
                    initial_active_obstacles,
                    room_bounds,
                    chair_name=str(z_obj.get("chair_object") or "") if z_obj else "",
                )
                if bed_seat_c is not None:
                    return bed_seat_c["yaw_deg"]
                if z_obj is not None and (z_obj.get("facing_deg") is not None or z_obj.get("yaw_deg") is not None):
                    return zone_facing_to_actor_yaw(z_obj, default_yaw=fallback_yaw)
        return fallback_yaw

    def compute_actor_head_pitch_deg(cid, beat_name, self_posture, shot_postures=None):
        """Computes vertical head pitch (in degrees: positive = look up, negative = look down)
        toward the on-screen conversation partner or active tabletop prop."""
        beat_state = beat_states_by_id.get(beat_name, {})
        axis_b = str(((beat_state.get("axis_of_action") or {}).get("actor_b") or "")).strip()
        actor_loc, _ = get_actor_loc_for_beat(cid, beat_name, self_posture)
        prop_loc = find_prop_or_empty_loc(axis_b.lstrip("$")) if axis_b.startswith("$") else None
        return compute_vertical_head_pitch_deg(
            cid=cid,
            self_posture=self_posture,
            characters=characters,
            voice_only_chars=voice_only_chars,
            partner_posture_lookup=lambda other_cid: get_actor_posture_for_beat(other_cid, beat_name, shot_postures or {}),
            actor_loc=actor_loc,
            axis_b=axis_b,
            prop_loc=prop_loc,
        )

    def apply_actor_head_aim(cobj, head_offset_deg, frame, head_pitch_deg=0.0, has_active_pose=False):
        """Applies and keyframes upper-chest/neck/head bone yaw/pitch rotation and stores head_look_yaw_offset_deg and head_look_pitch_deg on cobj."""
        offset_clamped = max(-58.0, min(58.0, float(head_offset_deg or 0.0)))
        pitch_clamped = max(-22.0, min(22.0, float(head_pitch_deg or 0.0)))
        cobj["head_look_yaw_offset_deg"] = offset_clamped
        cobj["head_look_pitch_deg"] = pitch_clamped
        try:
            cobj.keyframe_insert(data_path='["head_look_yaw_offset_deg"]', frame=frame)
            cobj.keyframe_insert(data_path='["head_look_pitch_deg"]', frame=frame)
        except Exception:
            pass

        arm_obj = None
        for child in getattr(cobj, "children_recursive", []):
            if child.type == "ARMATURE" and getattr(child, "pose", None):
                arm_obj = child
                break
        if not arm_obj or not arm_obj.pose:
            return

        if arm_obj.pose.bones.get("neck01") is not None and arm_obj.pose.bones.get("neck02") is not None:
            if has_active_pose:
                # Keep posed torso lean/twist intact by routing yaw/pitch through neck01..neck03 + head
                bone_weights = [
                    (("neck01",), 0.30, 0.25),
                    (("neck02",), 0.30, 0.30),
                    (("neck03",), 0.10, 0.10),
                    (("head", "Head"), 0.30, 0.35),
                ]
            else:
                bone_weights = [
                    (("spine01",), 0.10, 0.10),
                    (("neck01",), 0.30, 0.25),
                    (("neck02",), 0.30, 0.30),
                    (("head", "Head"), 0.30, 0.35),
                ]
        else:
            bone_weights = [
                (("neck", "mixamorig:Neck", "Neck", "spine.005"), 0.40, 0.30),
                (("head", "mixamorig:Head", "Head", "spine.006"), 0.60, 0.70),
            ]
        for candidate_names, yaw_weight, pitch_weight in bone_weights:
            pb = None
            for bname in candidate_names:
                pb = arm_obj.pose.bones.get(bname)
                if pb is not None:
                    break
            if pb is None:
                continue
            try:
                up_sign = 1.0 if pb.bone.matrix_local.col[1].z >= 0.0 else -1.0
                # Bone local +Z points forward (-Y in armature space) and +X points to actor's left (+X),
                # so +X rotation pitches the head downward/forward and -X rotation pitches the head upward.
                pitch_sign = -1.0 if pb.bone.matrix_local.col[2].y <= 0.0 else 1.0
                local_y_rad = math.radians(offset_clamped * yaw_weight) * up_sign
                local_x_rad = math.radians(pitch_clamped * pitch_weight) * pitch_sign
                if pb.rotation_mode == "QUATERNION":
                    cy = math.cos(local_y_rad * 0.5)
                    sy = math.sin(local_y_rad * 0.5)
                    cx = math.cos(local_x_rad * 0.5)
                    sx = math.sin(local_x_rad * 0.5)
                    pb.rotation_quaternion = (
                        cy * cx,
                        cy * sx,
                        sy * cx,
                        -sy * sx,
                    )
                    pb.keyframe_insert(data_path="rotation_quaternion", frame=frame)
                else:
                    pb.rotation_euler = (local_x_rad, local_y_rad, 0.0)
                    pb.keyframe_insert(data_path="rotation_euler", frame=frame)
            except Exception:
                pass

    def apply_actor_pose_preset(cobj, pose_id, frame, respect_head_aim=True, respect_hand_hold=False):
        """Applies a pose preset on Char_*.rig (or restores its baseline when pose_id is None)."""
        if _pose_lib_apply_by_id is None or _pose_lib_restore_baseline is None:
            return None
        arm_obj = next(
            (ch for ch in getattr(cobj, "children_recursive", []) if ch.type == "ARMATURE" and getattr(ch, "pose", None)),
            None,
        )
        if arm_obj is None:
            return None
        arm_ptr = arm_obj.as_pointer()
        if pose_id:
            if arm_ptr not in posed_armatures:
                baseline = _pose_lib_capture_baseline(arm_obj) if _pose_lib_capture_baseline is not None else None
                if frame is not None and int(frame) > 1 and baseline:
                    _backfill_armature_baseline_before_frame(arm_obj, int(frame), baseline)
            preset = _pose_lib_apply_by_id(
                arm_obj,
                pose_id,
                frame=frame,
                layer="auto",
                respect_head_aim=respect_head_aim,
                respect_hand_hold=respect_hand_hold,
            )
            posed_armatures.add(arm_ptr)
            cobj["active_pose_id"] = pose_id
            return preset
        if arm_ptr in posed_armatures:
            _pose_lib_restore_baseline(
                arm_obj,
                layer="full_body",
                frame=frame,
                respect_head_aim=respect_head_aim,
                respect_hand_hold=respect_hand_hold,
            )
        cobj["active_pose_id"] = ""
        return None

    def apply_actor_walk_stride_pose(cobj, stride_phase, frame, crouch_amount=0.0):
        """Applies and keyframes a mid-stride walking or sit/stand transition silhouette on the child armature at frame.
        stride_phase in [-1.0, 1.0]: 0.0 = neutral standing pose, +1.0 = left leg forward / right leg back,
        -1.0 = right leg forward / left leg back.
        crouch_amount in [0.0, 1.0]: 0.0 = upright, >0.0 = bent knees + slight forward torso pitch for rising/sitting.
        """
        phase = max(-1.0, min(1.0, float(stride_phase or 0.0)))
        crouch = max(0.0, min(1.0, float(crouch_amount or 0.0)))
        cobj["walk_stride_phase"] = round(phase, 3)
        cobj["sit_stand_crouch"] = round(crouch, 3)
        try:
            cobj.keyframe_insert(data_path='["walk_stride_phase"]', frame=frame)
            cobj.keyframe_insert(data_path='["sit_stand_crouch"]', frame=frame)
        except Exception:
            pass

        arm_obj = None
        for child in getattr(cobj, "children_recursive", []):
            if child.type == "ARMATURE" and getattr(child, "pose", None):
                arm_obj = child
                break
        if not arm_obj or not arm_obj.pose:
            return

        abs_phase = abs(phase)
        left_thigh_deg = 26.0 * phase + 42.0 * crouch
        right_thigh_deg = -26.0 * phase + 42.0 * crouch
        left_knee_deg = -(12.0 * abs_phase if phase >= 0.0 else 22.0 * abs_phase) - 46.0 * crouch
        right_knee_deg = -(22.0 * abs_phase if phase >= 0.0 else 12.0 * abs_phase) - 46.0 * crouch
        left_arm_deg = -16.0 * phase + 14.0 * crouch
        right_arm_deg = 16.0 * phase + 14.0 * crouch

        stride_bones = [
            (("mixamorig:LeftUpLeg", "LeftUpLeg", "thigh.L", "upperleg01.L"), left_thigh_deg),
            (("mixamorig:RightUpLeg", "RightUpLeg", "thigh.R", "upperleg01.R"), right_thigh_deg),
            (("mixamorig:LeftLeg", "LeftLeg", "shin.L", "lowerleg01.L"), left_knee_deg),
            (("mixamorig:RightLeg", "RightLeg", "shin.R", "lowerleg01.R"), right_knee_deg),
            (("mixamorig:LeftArm", "LeftArm", "upper_arm.L", "upperarm01.L"), left_arm_deg),
            (("mixamorig:RightArm", "RightArm", "upper_arm.R", "upperarm01.R"), right_arm_deg),
        ]

        for candidate_names, pitch_deg in stride_bones:
            pb = None
            for bname in candidate_names:
                pb = arm_obj.pose.bones.get(bname)
                if pb is not None:
                    break
            if pb is None:
                continue
            try:
                # Determine pitch sign from bone rest orientation (legs point down, Z < 0)
                sign = -1.0 if pb.bone.matrix_local.col[1].z < 0.0 else 1.0
                rad_x = math.radians(pitch_deg) * sign
                if pb.rotation_mode == "QUATERNION":
                    pb.rotation_quaternion = (
                        math.cos(rad_x * 0.5),
                        math.sin(rad_x * 0.5),
                        0.0,
                        0.0,
                    )
                    pb.keyframe_insert(data_path="rotation_quaternion", frame=frame)
                else:
                    pb.rotation_euler = (rad_x, 0.0, 0.0)
                    pb.keyframe_insert(data_path="rotation_euler", frame=frame)
            except Exception:
                pass

        for spine_bname in ("mixamorig:Spine1", "Spine1", "spine.001", "spine02"):
            pb_spine = arm_obj.pose.bones.get(spine_bname)
            if pb_spine is not None:
                try:
                    pitch_sign = -1.0 if pb_spine.bone.matrix_local.col[2].y <= 0.0 else 1.0
                    rad_spine_x = math.radians(14.0 * crouch) * pitch_sign
                    if pb_spine.rotation_mode == "QUATERNION":
                        pb_spine.rotation_quaternion = (
                            math.cos(rad_spine_x * 0.5),
                            math.sin(rad_spine_x * 0.5),
                            0.0,
                            0.0,
                        )
                        pb_spine.keyframe_insert(data_path="rotation_quaternion", frame=frame)
                    else:
                        pb_spine.rotation_euler = (rad_spine_x, 0.0, 0.0)
                        pb_spine.keyframe_insert(data_path="rotation_euler", frame=frame)
                except Exception:
                    pass
                break

    def apply_actor_hand_hold_pose(cobj, hold_amount, frame):
        """Poses and keyframes the right hand/arm IK + finger grip for a natural palm-up cradle (`hold_amount > 0`) or reset (`0.0`)."""
        amt = max(0.0, min(1.0, float(hold_amount or 0.0)))
        arm_obj = next(
            (ch for ch in getattr(cobj, "children_recursive", []) if ch.type == "ARMATURE" and getattr(ch, "pose", None)),
            None,
        )
        if arm_obj is None or not arm_obj.pose:
            return
        hand_ik = arm_obj.pose.bones.get("right_hand_ik")
        elbow_ik = arm_obj.pose.bones.get("right_elbow_ik")
        master_grip = arm_obj.pose.bones.get("right_master_grip")
        if hand_ik is not None:
            try:
                hand_ik.rotation_mode = "XYZ"
                if amt <= 1e-4:
                    hand_ik.location = (0.0, 0.0, 0.0)
                    hand_ik.rotation_euler = (0.0, 0.0, 0.0)
                else:
                    bl_3 = hand_ik.bone.matrix_local.to_3x3()
                    # Bring wrist forward and slightly outward cleanly clear of the torso silhouette
                    loc_delta_arm = Vector((0.06 * amt, -0.44 * amt, 0.28 * amt))
                    hand_ik.location = tuple(bl_3.inverted() @ loc_delta_arm)
                    # Compute rest palm axes from bone rest matrices in armature space
                    w_rest = arm_obj.data.bones["wrist.R"].head_local
                    m2_rest = arm_obj.data.bones["metacarpal2.R"].tail_local
                    m3_rest = arm_obj.data.bones["metacarpal3.R"].tail_local
                    m4_rest = arm_obj.data.bones["metacarpal4.R"].tail_local
                    v_hand_r = (m3_rest - w_rest).normalized()
                    v_across_r = (m2_rest - m4_rest).normalized()
                    palm_up_r = v_across_r.cross(v_hand_r).normalized()
                    v_across_r = v_hand_r.cross(palm_up_r).normalized()
                    M_rest = Matrix((v_across_r, v_hand_r, palm_up_r)).transposed()

                    des_hand = Vector((0.18, -0.96, 0.14)).normalized()
                    des_palm = Vector((0.0, 0.0, 1.0))
                    des_across = des_hand.cross(des_palm).normalized()
                    des_palm = des_across.cross(des_hand).normalized()
                    M_des = Matrix((des_across, des_hand, des_palm)).transposed()

                    R_arm = M_des @ M_rest.inverted()
                    R_loc = (bl_3.inverted() @ R_arm @ bl_3).to_quaternion()
                    blended_q = Quaternion((1.0, 0.0, 0.0, 0.0)).slerp(R_loc, amt)
                    hand_ik.rotation_euler = blended_q.to_euler("XYZ")
                hand_ik.keyframe_insert(data_path="location", frame=frame)
                hand_ik.keyframe_insert(data_path="rotation_euler", frame=frame)
            except Exception:
                pass
        if elbow_ik is not None:
            try:
                if amt <= 1e-4 or hand_ik is None:
                    elbow_ik.location = (0.0, 0.0, 0.0)
                else:
                    bl_3 = hand_ik.bone.matrix_local.to_3x3()
                    elbow_ik.location = tuple(bl_3.inverted() @ Vector((-0.02 * amt, 0.04 * amt, 0.05 * amt)))
                elbow_ik.keyframe_insert(data_path="location", frame=frame)
            except Exception:
                pass
        if master_grip is not None:
            try:
                master_grip.rotation_mode = "XYZ"
                master_grip.rotation_euler = (math.radians(-28.0 * amt), 0.0, 0.0)
                master_grip.keyframe_insert(data_path="rotation_euler", frame=frame)
            except Exception:
                pass

    def get_actor_palm_world_pose(cobj):
        """Returns (palm_world_pos, palm_world_euler) resting flush on top of the upturned right palm."""
        arm_obj = next(
            (ch for ch in getattr(cobj, "children_recursive", []) if ch.type == "ARMATURE" and getattr(ch, "pose", None)),
            None,
        )
        if arm_obj is not None and arm_obj.pose:
            pb_w = arm_obj.pose.bones.get("wrist.R")
            pb_m2 = arm_obj.pose.bones.get("metacarpal2.R")
            pb_m3 = arm_obj.pose.bones.get("metacarpal3.R")
            pb_m4 = arm_obj.pose.bones.get("metacarpal4.R") or pb_m3
            if pb_w is not None and pb_m2 is not None and pb_m3 is not None and pb_m4 is not None:
                w_head = arm_obj.matrix_world @ pb_w.head
                m2_tail = arm_obj.matrix_world @ pb_m2.tail
                m3_tail = arm_obj.matrix_world @ pb_m3.tail
                m4_tail = arm_obj.matrix_world @ pb_m4.tail
                v_hand = (m3_tail - w_head).normalized()
                v_across = (m2_tail - m4_tail).normalized()
                palm_up = v_across.cross(v_hand).normalized()
                v_right = v_hand.cross(palm_up).normalized()
                v_fwd = palm_up.cross(v_right).normalized()
                p2 = arm_obj.matrix_world @ (pb_m2.head * 0.35 + pb_m2.tail * 0.65)
                p3 = arm_obj.matrix_world @ (pb_m3.head * 0.35 + pb_m3.tail * 0.65)
                p4 = arm_obj.matrix_world @ (pb_m4.head * 0.35 + pb_m4.tail * 0.65)
                palm_pos = ((p2 + p3 + p4) / 3.0) + v_hand * 0.015 + palm_up * 0.015
                basis = Matrix((v_right, v_fwd, palm_up)).transposed()
                return palm_pos, basis.to_euler("XYZ")
        rad = cobj.rotation_euler.z
        fwd = Vector((-math.sin(rad), math.cos(rad), 0.0))
        return cobj.location + fwd * 0.32 + Vector((0.0, 0.0, 1.15)), Vector((0.0, 0.0, rad + math.radians(8.0)))

    def get_actor_palm_world_pos(cobj):
        """Returns world-space coordinates at the open cup of the right palm for seating hand-held props."""
        pos, _rot = get_actor_palm_world_pose(cobj)
        return pos

    def _unwrap_euler_rad(prev_euler, curr_euler):
        """Unwraps curr_euler (in radians) relative to prev_euler so FCurve interpolation never spins across +/-pi."""
        if prev_euler is None:
            return curr_euler.copy()
        out = curr_euler.copy()
        for axis in range(3):
            diff = (out[axis] - prev_euler[axis] + math.pi) % (2.0 * math.pi) - math.pi
            out[axis] = prev_euler[axis] + diff
        return out

    def compute_walk_keyframes(
        origin_pos,
        dest_pos,
        dest_yaw,
        start_frame,
        end_frame,
        start_posture="standing",
        end_posture="standing",
        start_yaw=None,
        extra_obstacles=None,
    ):
        """Computes obstacle-avoiding walk keyframes [(frame, pos, yaw), ...] for any set.

        Routes with plan_walk_path() over the current furniture obstacle boxes (A* + line-of-sight smoothing),
        then samples the path by arc length via sample_walk_pose_track() so the actor starts facing start_yaw,
        aligns with travel direction mid-walk, and settles onto dest_yaw on arrival.
        """
        origin_z_safe = float(origin_pos.z) if float(origin_pos.z) >= -0.02 else 0.0
        dest_z_safe = float(dest_pos.z) if (end_posture == "standing" or float(dest_pos.z) >= -0.02) else origin_z_safe
        active_obstacles = get_active_obstacle_boxes(furniture_obstacles)
        obs_for_walk = active_obstacles + list(extra_obstacles) if extra_obstacles else active_obstacles

        path = plan_walk_path((origin_pos.x, origin_pos.y), (dest_pos.x, dest_pos.y), obs_for_walk, room_bounds)
        if (
            extra_obstacles
            and len(path) == 2
            and not _segment_clear(
                path[0], path[1], active_obstacles, room_bounds, WALK_BODY_RADIUS_M, 0.05, start_exempt_m=0.35, end_exempt_m=0.35
            )
        ):
            path = plan_walk_path((origin_pos.x, origin_pos.y), (dest_pos.x, dest_pos.y), active_obstacles, room_bounds)
        if len(path) > 2:
            print(f"    🚶 Routed walk around furniture via {len(path) - 2} waypoint(s): "
                  + " -> ".join(f"[{p[0]:.2f}, {p[1]:.2f}]" for p in path))

        posture_change = start_posture != end_posture
        kfs = []
        mid_f = min(end_frame - 2, start_frame + 5)
        for frame, (px, py), yaw, frac in sample_walk_pose_track(
            path,
            start_frame,
            end_frame,
            start_yaw,
            dest_yaw,
            start_posture=start_posture,
            end_posture=end_posture,
        ):
            dip = 0.0
            if posture_change and frame < end_frame:
                if start_posture == "standing" and end_posture == "sitting" and frac >= 0.90:
                    dip = 0.04 if frame <= mid_f else 0.07
                elif start_posture == "sitting" and end_posture == "standing" and frac <= 0.25:
                    dip = 0.05
            z_at_wp = resolve_walk_waypoint_z(px, py, origin_z_safe, dest_z_safe, frac, scene_obj=scene_obj)
            pos = Vector((px, py, z_at_wp - dip))
            if frac >= 1.0 and end_posture == "standing":
                pos = resolve_collision_free_pos(
                    pos, active_obstacles, posture="standing", room_bounds=room_bounds, prefer_xy=(dest_pos.x, dest_pos.y)
                )
            kfs.append((frame, pos, yaw))
        return kfs

    # ----------------------------------------------------
    # 5b. 3D Dialogue Proximity Enforcement (2S / OTS <= 2.0m & >= 50mm)
    # ----------------------------------------------------
    close_dialogue_pair_overrides = {}
    upgraded_dialogue_pairs = False
    for idx, shot in enumerate(shots):
        stype_norm = (shot.get("shot_type") or "MS").upper()
        subj_norm = shot.get("subject") or "room.center"
        is_room_s = (subj_norm == "room.center" or "master" in subj_norm.lower() or subj_norm.upper() == loc_id)
        is_char_s = (subj_norm in char_models) or bool(resolve_compound_char_subject(subj_norm, char_models))
        is_prop_s = (stype_norm == "INSERT") or (not is_char_s and not is_room_s)
        if not (_shot_has_on_screen_dialogue(shot) and not is_prop_s):
            continue

        dlg_obj = shot.get("dialogue") or {}
        dlg_spk_upper = str(dlg_obj.get("speaker") or dlg_obj.get("speaker_id") or "").strip().upper()
        spk_cid = next((c for c in char_models.keys() if c.upper() == dlg_spk_upper), None)
        if spk_cid is None:
            continue

        if stype_norm in ("2S", "OTS"):
            beat_n = shot.get("beat", "")
            shot_postures = shot.get("character_postures") or {}
            spk_posture = get_actor_posture_for_beat(spk_cid, beat_n, shot_postures)
            spk_loc, _ = get_actor_loc_for_beat(spk_cid, beat_n, spk_posture)
            spk_cobj = char_models[spk_cid].get(spk_posture) or next(iter(char_models[spk_cid].values()))
            spk_eye = get_character_eye_loc(spk_cobj, spk_loc, spk_posture)

            partner_eyes_map = {}
            for ocid, ovariants in char_models.items():
                if ocid == spk_cid or ocid.upper() in voice_only_chars:
                    continue
                ob = beat_actor_map.get((ocid.upper(), beat_n)) or first_active_actors.get(ocid.upper())
                if not ob or str(ob.get("zone") or "").strip().lower() in ("", "unknown", "none", "null"):
                    continue
                opost = get_actor_posture_for_beat(ocid, beat_n, shot_postures)
                oloc, _ = get_actor_loc_for_beat(ocid, beat_n, opost)
                ocobj = ovariants.get(opost) or next(iter(ovariants.values()))
                partner_eyes_map[ocid] = get_character_eye_loc(ocobj, oloc, opost)

            partner_eye = None
            if subj_norm != spk_cid and subj_norm in partner_eyes_map:
                partner_eye = partner_eyes_map[subj_norm]
            elif partner_eyes_map:
                partner_eye = min(partner_eyes_map.values(), key=lambda pt: (pt - spk_eye).length)

            close_pair = solve_close_dialogue_pair_framing(
                stype_norm,
                (spk_eye.x, spk_eye.y, spk_eye.z),
                (partner_eye.x, partner_eye.y, partner_eye.z) if partner_eye is not None else None,
                room_bounds=room_bounds,
                requested_lens=shot.get("lens_mm"),
                max_speaker_dist_m=2.0,
                min_lens_mm=50.0,
                vertical_angle=shot.get("angle"),
            )
            if close_pair is None:
                prev_stype = stype_norm
                shot["shot_type"] = "MCU"
                shot["subject"] = spk_cid
                shot["blocking_anchor"] = spk_cid
                shot["lens_mm"] = 50
                if isinstance(shot.get("camera"), dict):
                    shot["camera"]["shot_type"] = "MCU"
                    shot["camera"]["focal_length_mm"] = 50
                shot.pop("reuse_source_shot_id", None)
                other_cids = [c for c in char_models.keys() if c != spk_cid]
                if shot.get("visual_details"):
                    shot["visual_details"] = rewrite_visual_details_for_speaker_mcu(
                        shot["visual_details"], spk_cid, other_cids
                    )
                sequence_modified = True
                upgraded_dialogue_pairs = True
                print(
                    f"  🔧 Auto-upgraded dialogue {prev_stype} {shot.get('shot_id')} -> MCU (50mm) on {spk_cid} "
                    f"(pair cannot fit within <=2.0m & >=50mm)"
                )
            else:
                close_dialogue_pair_overrides[shot["shot_id"]] = close_pair
                solved_lens_int = max(50, int(round(close_pair[2])))
                if int(round(float(shot.get("lens_mm") or 0))) != solved_lens_int:
                    shot["lens_mm"] = solved_lens_int
                    if isinstance(shot.get("camera"), dict):
                        shot["camera"]["focal_length_mm"] = solved_lens_int
                    sequence_modified = True
                print(
                    f"  🎯 Retained close dialogue {stype_norm} {shot.get('shot_id')} at {solved_lens_int}mm "
                    f"(speaker dist={_dist3(close_pair[0], (spk_eye.x, spk_eye.y, spk_eye.z)):.2f}m <= 2.00m)"
                )

    if upgraded_dialogue_pairs:
        # Re-run consecutive same-subject angle contrast so newly converted MCUs contrast with neighbors
        for idx in range(1, len(shots)):
            shot = shots[idx]
            stype_norm = (shot.get("shot_type") or "MS").upper()
            subj_norm = shot.get("subject") or "room.center"
            if subj_norm not in char_models or stype_norm not in ("CU", "ECU", "MCU", "MS"):
                continue
            prev_shot = shots[idx - 1]
            prev_subj = prev_shot.get("subject") or ""
            prev_stype = (prev_shot.get("shot_type") or "MS").upper()
            if prev_subj == subj_norm and prev_stype in ("CU", "ECU", "MCU", "MS"):
                prev_cam = prev_shot.get("camera") if isinstance(prev_shot.get("camera"), dict) else {}
                curr_cam = shot.get("camera") if isinstance(shot.get("camera"), dict) else {}
                prev_c_ang = str(prev_cam.get("angle") or "3q_frontal_right").strip().lower()
                curr_c_ang = str(curr_cam.get("angle") or "").strip().lower()
                prev_is_prof = "profile" in prev_c_ang
                curr_is_prof = "profile" in curr_c_ang
                if curr_c_ang == prev_c_ang or (prev_is_prof == curr_is_prof and curr_c_ang != "frontal"):
                    side_tok = "left" if "left" in prev_c_ang else "right"
                    new_c_ang = f"3q_frontal_{side_tok}" if prev_is_prof else f"profile_{side_tok}"
                    if not isinstance(shot.get("camera"), dict):
                        shot["camera"] = {}
                    shot["camera"]["angle"] = new_c_ang
                    sequence_modified = True
                prev_v_ang = str(prev_shot.get("angle") or "eye_level").strip().lower()
                curr_v_ang = str(shot.get("angle") or "eye_level").strip().lower()
                if curr_v_ang == prev_v_ang:
                    shot["angle"] = "low" if prev_v_ang == "eye_level" else ("high" if prev_v_ang == "low" else "eye_level")
                    sequence_modified = True

    if sequence_modified:
        try:
            with open(args.sequence, "w") as sf:
                json.dump(sequence, sf, indent=2)
            print(f"  💾 Updated resolved shot subjects in {args.sequence}")
        except Exception as e:
            print(f"  ⚠️ Could not write updated sequence to {args.sequence}: {e}")

    # ----------------------------------------------------
    # 4. Deduplicate Camera Pool & Spawn Rigged Cameras
    # ----------------------------------------------------
    cam_pool = {}
    shot_to_cam_name = {}

    for shot in shots:
        shot_id = shot["shot_id"]
        if shot.get("is_montage"):
            if "CAM_Master_Wide" not in cam_pool:
                cam_pool["CAM_Master_Wide"] = {
                    "cam_name": "CAM_Master_Wide",
                    "shot_type": "WS",
                    "subject": "room.center",
                    "lens_mm": 24.0,
                }
            shot_to_cam_name[shot_id] = "CAM_Master_Wide"
            continue
        shot_type = shot.get("shot_type", "MS").upper()
        subj = shot.get("subject", "room.center")
        lens_mm = shot.get("lens_mm", 50.0)

        if "master" in subj.lower() or (shot_type in ("WS", "WIDE") and (subj == "room.center" or subj.upper() == loc_id)):
            cam_name = "CAM_Master_Wide"
        elif shot_type in ("WS", "WIDE", "MWS"):
            cam_name = f"CAM_{shot_type}_{subj.replace('.', '_')}"
        elif shot_type == "OTS":
            cam_name = f"CAM_OTS_{subj}"
        elif shot_type == "INSERT":
            cam_name = f"CAM_INSERT_{subj}"
        elif shot_type == "2S":
            cam_name = f"CAM_2S_{subj}"
        else:
            cam_name = f"CAM_{shot_type}_{subj}"

        cam_name = re.sub(r'[^a-zA-Z0-9_]', '_', cam_name)

        cam_pool[cam_name] = {
            "cam_name": cam_name,
            "shot_type": shot_type,
            "subject": subj,
            "lens_mm": lens_mm,
        }
        shot_to_cam_name[shot_id] = cam_name

    if "CAM_Master_Wide" not in cam_pool:
        cam_pool["CAM_Master_Wide"] = {
            "cam_name": "CAM_Master_Wide",
            "shot_type": "WS",
            "subject": "room.center",
            "lens_mm": 24.0,
        }

    print(f"  🎥 Creating {len(cam_pool)} deduplicated rigged cameras for {len(shots)} shots...")

    created_cameras = {}
    for cam_name, cam_info in cam_pool.items():
        if cam_name == "CAM_Master_Wide" and master_cam_obj:
            created_cameras[cam_name] = (master_cam_obj, master_fp, master_ft)
            continue

        cam_obj, fp_obj, ft_obj = spawn_rigged_camera(
            name=cam_name,
            location=(0, -3.5, 1.6),
            target=(0, 0, 1.3),
            lens_mm=cam_info["lens_mm"],
            shot_type=cam_info["shot_type"],
            is_world_space=True
        )
        created_cameras[cam_name] = (cam_obj, fp_obj, ft_obj)

        if cam_obj:
            cam_obj.data.sensor_width = 36.0
            target_empty = fp_obj or ft_obj or bpy.data.objects.get(f"{cam_name}_FP") or bpy.data.objects.get(f"{cam_name}_FT")
            if target_empty:
                cam_obj.data.dof.use_dof = True
                cam_obj.data.dof.focus_object = target_empty
            if cam_info["shot_type"] == "INSERT":
                cam_obj.data.dof.aperture_fstop = 8.0

    # ----------------------------------------------------
    # 6. Build Timeline & Keyframe Dynamic Camera Framing
    # ----------------------------------------------------
    scene_obj = bpy.context.scene
    scene_obj.timeline_markers.clear()

    # Frame 0: Establishing shot (CAM_Master_Wide, all character meshes hidden)
    m_zero = scene_obj.timeline_markers.new("F_00", frame=0)
    if master_cam_obj:
        m_zero.camera = master_cam_obj

    scene_obj.frame_set(0)
    if master_cam_obj:
        master_cam_obj.location = master_loc
        master_cam_obj.data.lens = master_lens
        look_at(master_cam_obj, master_target)
        master_cam_obj.keyframe_insert(data_path="location", frame=0)
        master_cam_obj.keyframe_insert(data_path="rotation_euler", frame=0)
        master_cam_obj.data.keyframe_insert(data_path="lens", frame=0)
    if master_ft:
        master_ft.location = master_target
        master_ft.keyframe_insert(data_path="location", frame=0)

    for cid, variants in char_models.items():
        for posture_type, cobj in variants.items():
            cobj.hide_viewport = True
            cobj.hide_render = True
            cobj.keyframe_insert(data_path="hide_viewport", frame=0)
            cobj.keyframe_insert(data_path="hide_render", frame=0)
            for child in getattr(cobj, "children_recursive", []):
                try:
                    child.hide_viewport = True
                    child.hide_render = True
                    child.keyframe_insert(data_path="hide_viewport", frame=0)
                    child.keyframe_insert(data_path="hide_render", frame=0)
                except Exception:
                    pass

    # Discover chairs/stools at seated zones that require table-clearance pullback when occupied
    zone_chair_bindings = {}
    for z_name, z_obj in available_zones.items():
        z_loc = z_obj.matrix_world.translation.copy()
        z_yaw = zone_facing_to_actor_yaw(z_obj, default_yaw=0.0)
        pb_vec = compute_seated_table_pullback(z_loc, z_yaw, zone_obj=z_obj)
        if pb_vec.length > 0.01:
            ch_obj = find_chair_for_zone(z_loc, zone_obj=z_obj)
            if ch_obj is not None:
                rest_xyz = ch_obj.get("rest_location_xyz")
                ch_rest = Vector((float(rest_xyz[0]), float(rest_xyz[1]), float(rest_xyz[2]))) if rest_xyz else ch_obj.location.copy()
                zone_chair_bindings[z_name.strip().lower()] = (ch_obj, ch_rest, pb_vec)
                ch_obj.location = ch_rest.copy()
                ch_obj.keyframe_insert(data_path="location", frame=0)

    # Shared seated zones: bind each owner's own chair (key "<zone>::<CID>") so it slides back with its sitter.
    for z_key, owners in seated_zone_owners.items():
        z_obj = next((zo for zn, zo in available_zones.items() if zn.strip().lower() == z_key), None)
        if z_obj is None:
            continue
        z_loc = z_obj.matrix_world.translation.copy()
        for owner in owners:
            seat_xy = get_shared_zone_seat(z_key, z_loc, owner)
            if seat_xy is None:
                continue
            seat_loc = Vector((seat_xy[0], seat_xy[1], z_loc.z))
            pb_vec = compute_seated_table_pullback(seat_loc, yaw_to_face(seat_xy, (z_loc.x, z_loc.y)))
            ch_obj = find_chair_for_zone(seat_loc)
            if ch_obj is None or pb_vec.length <= 0.01:
                continue
            rest_xyz = ch_obj.get("rest_location_xyz")
            ch_rest = Vector((float(rest_xyz[0]), float(rest_xyz[1]), float(rest_xyz[2]))) if rest_xyz else ch_obj.location.copy()
            zone_chair_bindings[f"{z_key}::{owner}"] = (ch_obj, ch_rest, pb_vec)
            ch_obj.location = ch_rest.copy()
            ch_obj.keyframe_insert(data_path="location", frame=0)

    if movable_props:
        print(f"  📦 Discovered {len(movable_props)} movable set prop(s) in 08_Dynamic_Props: {sorted(movable_props.keys())}")
        first_beat_id = shots[0].get("beat", "") if shots else ""
        for pid_u, p_entry in movable_props.items():
            init_hidden = resolve_movable_prop_hidden(
                pid_u,
                p_entry["default_hidden"],
                beat_states_by_id.get(first_beat_id),
                beat_actor_map=beat_actor_map,
                beat_id=first_beat_id,
                active_sequence_prop_ids=active_sequence_prop_ids,
            )
            keyframe_movable_prop_visibility(p_entry, init_hidden, 0)

    if insert_only_proxy_props:
        for proxy_obj in insert_only_proxy_props.values():
            for px_node in [proxy_obj] + list(getattr(proxy_obj, "children_recursive", [])):
                px_node.hide_viewport = True
                px_node.hide_render = True
                px_node.keyframe_insert(data_path="hide_viewport", frame=0)
                px_node.keyframe_insert(data_path="hide_render", frame=0)
            proxy_obj.keyframe_insert(data_path="location", frame=0)
            proxy_obj.keyframe_insert(data_path="rotation_euler", frame=0)

    frames_per_shot = 10
    total_shots = len(shots)
    last_speaker = None
    transitioned_beats = set()
    posture_risen_beats = set()
    directional_monitors = discover_directional_monitors()
    rx_min, rx_max, ry_min, ry_max = room_bounds

    def _is_offscreen_actor_in_beat(cid_check, beat_check, shot_subj_check):
        cid_u = str(cid_check or "").upper()
        subj_tokens = [t.strip().lstrip("@").upper() for t in re.split(r"[+,&]", str(shot_subj_check or "")) if t.strip()]
        if cid_u in subj_tokens:
            return False
        if cid_u in voice_only_chars:
            return True
        if is_actor_absent_from_beat(cid_u, beat_check, beat_states_by_id, shot_subj=shot_subj_check):
            return True
        b_ent = beat_actor_map.get((cid_u, beat_check)) or first_active_actors.get(cid_u) or {}
        z_raw = str(b_ent.get("zone") or "").strip().lower()
        return z_raw in ("unknown",)

    def _avoid_monitor_backface_on_char_shot(stype_arg, subj_pos_arg, cam_loc_arg, ft_loc_arg, lens_arg, subj_fwd=None):
        cam_fwd_m = (ft_loc_arg - cam_loc_arg).normalized() if (ft_loc_arg - cam_loc_arg).length > 0.05 else Vector((0.0, 1.0, 0.0))
        cam_to_subj_dist = (subj_pos_arg - cam_loc_arg).length
        for mon in directional_monitors:
            mon_c = mon["center"]
            mon_f = mon["fwd"]
            if (cam_loc_arg - mon_c).dot(mon_f) >= 0.08:
                continue
            to_mon = mon_c - cam_loc_arg
            # Only adjust if the character is actually stationed near the monitor (< 1.55m) AND the monitor is not far behind the character
            if math.hypot(subj_pos_arg.x - mon_c.x, subj_pos_arg.y - mon_c.y) >= 1.55 or to_mon.length > cam_to_subj_dist + 0.45:
                continue
            mon_right = Vector((-mon_f.y, mon_f.x, 0.0))
            subj_mon_proj = (subj_pos_arg - mon_c).dot(mon_f)
            if stype_arg in ("CU", "ECU", "MCU", "MS"):
                dist = 1.10 if stype_arg == "ECU" else (1.35 if stype_arg == "CU" else (1.70 if stype_arg == "MCU" else 2.30))
                z_drop = 0.05 if stype_arg in ("CU", "ECU") else (0.12 if stype_arg == "MCU" else 0.24)
                cand_ft = subj_pos_arg - Vector((0.0, 0.0, z_drop))
                candidates = []
                for side_sign in (-1.0, 1.0):
                    if subj_mon_proj > 0.25:
                        max_toward_mon = max(0.32, subj_mon_proj - 0.24)
                        along_toward = min(dist * 0.36, max_toward_mon)
                        lat_mag = math.sqrt(max(0.15, dist * dist - along_toward * along_toward))
                        cam_xy = Vector((subj_pos_arg.x, subj_pos_arg.y, 0.0)) - mon_f * along_toward + side_sign * mon_right * lat_mag
                    else:
                        cam_xy = Vector((mon_c.x, mon_c.y, 0.0)) + mon_f * max(0.35, dist * 0.45) + side_sign * mon_right * (dist * 0.85)
                    candidates.append(Vector((
                        max(rx_min, min(rx_max, cam_xy.x)),
                        max(ry_min, min(ry_max, cam_xy.y)),
                        subj_pos_arg.z + 0.04,
                    )))
                if subj_fwd is not None and subj_fwd.length > 0.01:
                    orig_v = Vector((cam_loc_arg.x - subj_pos_arg.x, cam_loc_arg.y - subj_pos_arg.y, 0.0))
                    orig_dot = subj_fwd.dot(orig_v.normalized()) if orig_v.length > 0.01 else 0.0
                    best_cam = None
                    best_dot = -2.0
                    for cand_cam in candidates:
                        cand_v = Vector((cand_cam.x - subj_pos_arg.x, cand_cam.y - subj_pos_arg.y, 0.0))
                        cand_dot = subj_fwd.dot(cand_v.normalized()) if cand_v.length > 0.01 else -1.0
                        if cand_dot > best_dot:
                            best_dot = cand_dot
                            best_cam = cand_cam
                    if best_dot < 0.25 and orig_dot > best_dot:
                        continue
                    cam_loc_arg = best_cam
                    ft_loc_arg = cand_ft
                else:
                    cam_loc_arg = candidates[0]
                    ft_loc_arg = cand_ft
            elif stype_arg == "OTS" and subj_mon_proj > 0.25:
                dist = 1.55
                along_toward = max(0.28, subj_mon_proj - 0.26)
                lat_mag = math.sqrt(max(0.25, dist * dist - along_toward * along_toward))
                cam_xy = Vector((subj_pos_arg.x, subj_pos_arg.y, 0.0)) - mon_f * along_toward + mon_right * lat_mag
                cam_loc_arg = Vector((
                    max(max(rx_min, -2.05), min(min(rx_max, 2.05), cam_xy.x)),
                    max(ry_min, min(ry_max, cam_xy.y)),
                    subj_pos_arg.z + 0.10,
                ))
                ft_loc_arg = subj_pos_arg * 0.75 + mon_c * 0.25
                lens_arg = 35.0
            else:
                cam_xy = Vector((mon_c.x, mon_c.y, 0.0)) + mon_f * 1.45 - mon_right * 1.15
                cam_loc_arg = Vector((
                    max(max(rx_min, -2.05), min(min(rx_max, 2.05), cam_xy.x)),
                    max(ry_min, min(ry_max, cam_xy.y)),
                    max(1.38, subj_pos_arg.z + 0.08),
                ))
                ft_loc_arg = subj_pos_arg * 0.72 + mon_c * 0.28 - Vector((0.0, 0.0, 0.14))
                lens_arg = min(float(lens_arg or 28.0), 26.0)
        return cam_loc_arg, ft_loc_arg, lens_arg

    def _ensure_prop_camera_clear_los(subj_id, cam_loc_arg, ft_loc_arg, prop_fwd_arg, bounds=room_bounds):
        if not bpy or prop_fwd_arg is None:
            return cam_loc_arg
        try:
            deps = bpy.context.evaluated_depsgraph_get()
            clean_s = re.sub(r'^(prop_|hero_prop_|hero_)', '', str(subj_id).lower().strip()).replace('_', '')
            base_vec = cam_loc_arg - ft_loc_arg
            horiz_dist = math.hypot(base_vec.x, base_vec.y)
            if horiz_dist < 0.20:
                return cam_loc_arg
            base_z = cam_loc_arg.z
            fwd_xy = Vector((prop_fwd_arg.x, prop_fwd_arg.y, 0.0)).normalized()
            base_ang = math.atan2(fwd_xy.y, fwd_xy.x)
            b_rx_min, b_rx_max, b_ry_min, b_ry_max = bounds if bounds else (-3.55, 3.55, -3.55, 3.55)

            def _is_clear(cand_loc):
                for mon in directional_monitors:
                    if clean_s not in mon["name"].lower().replace('_', ''):
                        if (cand_loc - mon["center"]).dot(mon["fwd"]) < 0.05 and math.hypot(cand_loc.x - mon["center"].x, cand_loc.y - mon["center"].y) < 1.25:
                            return False
                ray_vec = ft_loc_arg - cand_loc
                ray_len = ray_vec.length
                if ray_len < 0.20:
                    return True
                ray_dir = ray_vec.normalized()
                hit, hit_loc, _n, _i, hit_obj, _m = scene_obj.ray_cast(
                    deps, cand_loc + ray_dir * 0.04, ray_dir, distance=max(0.10, ray_len - 0.16)
                )
                if not hit or not hit_obj:
                    return True
                h_clean = hit_obj.name.lower().replace('_', '')
                p_clean = hit_obj.parent.name.lower().replace('_', '') if hit_obj.parent else ""
                if clean_s in h_clean or clean_s in p_clean:
                    return True
                return False

            if _is_clear(cam_loc_arg):
                return cam_loc_arg

            for dz_off in (0.0, 0.15):
                for scale in (1.0, 0.88):
                    r_try = horiz_dist * scale
                    for deg_off in (26.0, -26.0, 0.0, -38.0, 38.0, -52.0, 52.0, -70.0, 70.0):
                        ang = base_ang + math.radians(deg_off)
                        cand = Vector((
                            max(b_rx_min + 0.15, min(b_rx_max - 0.15, ft_loc_arg.x + math.cos(ang) * r_try)),
                            max(b_ry_min + 0.15, min(b_ry_max - 0.15, ft_loc_arg.y + math.sin(ang) * r_try)),
                            min(2.70, base_z + dz_off),
                        ))
                        if _is_clear(cand):
                            return cand
        except Exception:
            pass
        return cam_loc_arg

    pan_corrections = {}
    for idx, shot in enumerate(shots):
        shot_id = shot["shot_id"]
        start_frame = (idx * frames_per_shot) + 1
        end_frame = (idx + 1) * frames_per_shot
        beat_name = shot.get("beat", "")
        end_beat_name = (shot.get("end_beat") or "").strip()
        cam_move_norm = (shot.get("camera_movement") or "static").strip().lower()
        has_later_char_shot_in_same_beat = any(
            (s.get("beat") == beat_name)
            and ((s.get("shot_type") or "MS").upper() != "INSERT")
            and (
                (s.get("subject") in char_models)
                or (s.get("subject") == "room.center")
                or ("master" in str(s.get("subject") or "").lower())
            )
            for s in shots[idx + 1:]
        )
        is_beat_transition_shot = bool(
            end_beat_name
            and end_beat_name != beat_name
            and cam_move_norm != "static"
            and not has_later_char_shot_in_same_beat
        )
        target_beat_name = end_beat_name if is_beat_transition_shot else beat_name
        next_shot_opens_end_beat = (
            is_beat_transition_shot
            and (idx + 1 < len(shots))
            and (shots[idx + 1].get("beat") == end_beat_name)
        )
        next_shot_has_on_screen_dlg = (idx + 1 < len(shots)) and _shot_has_on_screen_dialogue(shots[idx + 1])
        has_compound_posture_zone_split = False
        if next_shot_opens_end_beat and not next_shot_has_on_screen_dlg:
            shot_cp_check = shot.get("character_postures") or {}
            for _cid in char_models.keys():
                if is_actor_absent_from_beat(_cid, beat_name, beat_states_by_id, shot_subj=shot.get("subject", "room.center"), shot_char_postures=shot_cp_check):
                    continue
                _sp = get_actor_posture_for_beat(_cid, beat_name, shot_cp_check)
                _ep = get_actor_posture_for_beat(_cid, target_beat_name, {})
                _ba = beat_actor_map.get((_cid.upper(), target_beat_name)) or first_active_actors.get(_cid.upper()) or {}
                _oa = beat_actor_map.get((_cid.upper(), beat_name)) or first_active_actors.get(_cid.upper()) or {}
                _ez = (_ba.get("zone") or "").strip()
                _sz = resolve_transition_start_zone(_ba, _oa, _ez, is_absent_start=False)
                if _sp == "sitting" and _ep == "standing" and _sz and _ez and _sz.lower() != _ez.lower():
                    has_compound_posture_zone_split = True
                    posture_risen_beats.add((_cid.upper(), end_beat_name))

        is_first_shot_of_beat = (
            ((idx == 0) or (shots[idx - 1].get("beat") != beat_name))
            and (beat_name not in transitioned_beats)
        )
        if is_beat_transition_shot and (not has_compound_posture_zone_split or next_shot_has_on_screen_dlg):
            transitioned_beats.add(end_beat_name)
        cam_name = shot_to_cam_name[shot_id]
        cam_info = cam_pool[cam_name]
        subj = shot.get("subject", "room.center")
        stype = shot.get("shot_type", "MS").upper()
        lens_mm = shot.get("lens_mm", cam_info["lens_mm"])

        cam_obj, fp_obj, ft_obj = created_cameras[cam_name]

        marker = scene_obj.timeline_markers.new(shot_id, frame=start_frame)
        if cam_obj:
            marker.camera = cam_obj

        scene_obj.frame_set(start_frame)

        # Update character positions, postures, and visibility for this shot/beat
        current_eyes = {}
        mid_eyes = {}
        end_eyes = {}
        current_yaws = {}
        current_torso_yaws = {}
        end_yaws = {}
        moving_actors_in_shot = set()
        arriving_actors_in_shot = set()
        in_place_posture_risen_actors = set()
        stationary_actors_in_shot = []
        actor_walk_keyframes = {}
        actor_crosses_south_desk = {}
        waypoint_eyes_all = []
        shot_char_postures = shot.get("character_postures") or {}
        is_montage_shot = bool(shot.get("is_montage"))
        compound_chars = resolve_compound_char_subject(subj, char_models)
        is_room_subj = (subj == "room.center" or "master" in subj.lower() or subj.upper() == loc_id)
        is_char_subj = (subj in char_models) or bool(compound_chars)
        is_prop_shot = (stype == "INSERT") or (not is_char_subj and not is_room_subj)
        handheld_holder_cid = resolve_handheld_holder_cid(
            shot, char_models, insert_only_proxy_props, voice_only_chars=voice_only_chars
        )
        shot_has_on_screen_dlg = _shot_has_on_screen_dialogue(shot)
        prev_beat_name = shots[idx - 1].get("beat", "") if idx > 0 else beat_name
        occupied_zones_start = set()
        occupied_zones_end = set()
        zone_switch_frames = {}

        for cid, variants in char_models.items():
            orig_z = ""
            is_absent_start = is_actor_absent_from_beat(
                cid, beat_name, beat_states_by_id, shot_subj=subj, shot_char_postures=shot_char_postures
            )
            is_absent_end = is_actor_absent_from_beat(
                cid,
                target_beat_name if is_beat_transition_shot else beat_name,
                beat_states_by_id,
                shot_subj=subj,
                shot_char_postures=shot_char_postures,
            )
            is_arriving_on_transition = bool(is_beat_transition_shot and is_absent_start and not is_absent_end)
            if is_beat_transition_shot:
                end_posture = get_actor_posture_for_beat(cid, target_beat_name, {})
                start_posture = end_posture if is_arriving_on_transition else get_actor_posture_for_beat(cid, beat_name, shot_char_postures)
                b_actor = beat_actor_map.get((cid.upper(), target_beat_name)) or first_active_actors.get(cid.upper()) or {}
                origin_actor = (beat_actor_map.get((cid.upper(), beat_name)) or {}) if is_absent_start else (beat_actor_map.get((cid.upper(), beat_name)) or first_active_actors.get(cid.upper()) or {})
                orig_z = (origin_actor.get("zone") or "").strip()
                end_z = (b_actor.get("zone") or "").strip()
                start_z = resolve_transition_start_zone(b_actor, origin_actor, end_z, is_absent_start=is_absent_start)
                origin_beat_for_start = target_beat_name if is_arriving_on_transition else beat_name
            elif is_first_shot_of_beat and idx > 0:
                b_actor = beat_actor_map.get((cid.upper(), beat_name)) or first_active_actors.get(cid.upper()) or {}
                origin_actor = beat_actor_map.get((cid.upper(), prev_beat_name)) or first_active_actors.get(cid.upper()) or {}
                raw_start_z = (b_actor.get("start_zone") or "").strip()
                orig_z = (origin_actor.get("zone") or "").strip()
                start_z = raw_start_z or orig_z
                end_z = (b_actor.get("zone") or "").strip()
                end_posture = get_actor_posture_for_beat(cid, beat_name, {} if b_actor.get("posture") else shot_char_postures)
                is_direct_zone_jump = bool(
                    raw_start_z and end_z and raw_start_z.lower() == end_z.lower() and orig_z and orig_z.lower() != end_z.lower()
                )
                sz_obj = available_zones.get(start_z) if start_z else None
                sz_loc = sz_obj.matrix_world.translation if sz_obj else None
                is_center_chair_walk_to_stand = bool(
                    sz_loc is not None
                    and abs(sz_loc.x) < 0.85
                    and -1.10 <= sz_loc.y <= 0.10
                    and end_posture == "standing"
                    and start_z
                    and end_z
                    and start_z.lower() != end_z.lower()
                )
                if (cid.upper(), beat_name) in posture_risen_beats or is_direct_zone_jump or is_center_chair_walk_to_stand:
                    start_posture = end_posture
                    origin_beat_for_start = resolve_walk_origin_beat(
                        beat_name, prev_beat_name, orig_z, start_z, is_direct_zone_jump
                    )
                else:
                    start_posture = get_actor_posture_for_beat(cid, prev_beat_name, {})
                    origin_beat_for_start = prev_beat_name
            else:
                start_posture = get_actor_posture_for_beat(cid, beat_name, shot_char_postures)
                end_posture = start_posture
                b_actor = beat_actor_map.get((cid.upper(), beat_name)) or first_active_actors.get(cid.upper()) or {}
                start_z = (b_actor.get("zone") or "").strip()
                end_z = start_z
                origin_beat_for_start = beat_name

            is_actor_compound_split = (
                has_compound_posture_zone_split
                and start_posture != end_posture
                and bool(start_z)
                and bool(end_z)
                and start_z.lower() != end_z.lower()
            )
            is_moving_actor = (
                not is_actor_compound_split and
                (not shot_has_on_screen_dlg or (is_first_shot_of_beat and idx > 0)) and
                (is_beat_transition_shot or (is_first_shot_of_beat and idx > 0)) and
                bool(start_z) and
                bool(end_z) and
                (start_z.lower() != end_z.lower() or start_posture != end_posture)
            )
            is_offscreen_char = (
                is_montage_shot
                or ((cid.upper() in voice_only_chars) and (subj.upper() != cid.upper()))
                or (is_absent_start and is_absent_end)
            )
            hide_chars_for_prop = is_montage_shot or (is_prop_shot and stype != "2S" and cid != handheld_holder_cid)
            if is_arriving_on_transition and not is_offscreen_char and not hide_chars_for_prop:
                arriving_actors_in_shot.add(cid)
            vis_switch_frame = (
                min(end_frame - 1, start_frame + 8)
                if (start_posture == "standing" and end_posture == "sitting")
                else min(end_frame - 1, start_frame + 2)
            )
            if not is_offscreen_char:
                if not is_absent_start and start_posture == "sitting" and start_z:
                    z_k = start_z.strip().lower()
                    occupied_zones_start.add(z_k)
                    occupied_zones_start.add(f"{z_k}::{cid.upper()}")
                    zone_switch_frames[z_k] = vis_switch_frame
                    zone_switch_frames[f"{z_k}::{cid.upper()}"] = vis_switch_frame
                if not is_absent_end and end_posture == "sitting" and end_z:
                    z_k = end_z.strip().lower()
                    occupied_zones_end.add(z_k)
                    occupied_zones_end.add(f"{z_k}::{cid.upper()}")
                    zone_switch_frames[z_k] = vis_switch_frame
                    zone_switch_frames[f"{z_k}::{cid.upper()}"] = vis_switch_frame

            for p_type, cobj in variants.items():
                is_active_start = (p_type == start_posture) or (len(variants) == 1)
                is_active_end = (p_type == end_posture) or (len(variants) == 1)
                # Hide full-body mannequins on tight prop INSERT/CU shots or beats before an actor arrives
                is_visible_start = is_active_start and not hide_chars_for_prop and not is_offscreen_char and not is_absent_start
                is_visible_end = is_active_end and not hide_chars_for_prop and not is_offscreen_char and not is_absent_end

                cobj.hide_viewport = not is_visible_start
                cobj.hide_render = not is_visible_start
                cobj.keyframe_insert(data_path="hide_viewport", frame=start_frame)
                cobj.keyframe_insert(data_path="hide_render", frame=start_frame)
                if is_visible_start != is_visible_end and vis_switch_frame < end_frame:
                    if vis_switch_frame - 1 > start_frame:
                        cobj.keyframe_insert(data_path="hide_viewport", frame=vis_switch_frame - 1)
                        cobj.keyframe_insert(data_path="hide_render", frame=vis_switch_frame - 1)
                    cobj.hide_viewport = not is_visible_end
                    cobj.hide_render = not is_visible_end
                    cobj.keyframe_insert(data_path="hide_viewport", frame=vis_switch_frame)
                    cobj.keyframe_insert(data_path="hide_render", frame=vis_switch_frame)
                cobj.hide_viewport = not is_visible_end
                cobj.hide_render = not is_visible_end
                cobj.keyframe_insert(data_path="hide_viewport", frame=end_frame)
                cobj.keyframe_insert(data_path="hide_render", frame=end_frame)

                for child in getattr(cobj, "children_recursive", []):
                    try:
                        if "bone_shape" in child.name:
                            child.hide_viewport = True
                            child.hide_render = True
                            child.keyframe_insert(data_path="hide_viewport", frame=start_frame)
                            child.keyframe_insert(data_path="hide_render", frame=start_frame)
                            child.keyframe_insert(data_path="hide_viewport", frame=end_frame)
                            child.keyframe_insert(data_path="hide_render", frame=end_frame)
                        else:
                            child.hide_viewport = not is_visible_start
                            child.hide_render = not is_visible_start
                            child.keyframe_insert(data_path="hide_viewport", frame=start_frame)
                            child.keyframe_insert(data_path="hide_render", frame=start_frame)
                            if is_visible_start != is_visible_end and vis_switch_frame < end_frame:
                                if vis_switch_frame - 1 > start_frame:
                                    child.keyframe_insert(data_path="hide_viewport", frame=vis_switch_frame - 1)
                                    child.keyframe_insert(data_path="hide_render", frame=vis_switch_frame - 1)
                                child.hide_viewport = not is_visible_end
                                child.hide_render = not is_visible_end
                                child.keyframe_insert(data_path="hide_viewport", frame=vis_switch_frame)
                                child.keyframe_insert(data_path="hide_render", frame=vis_switch_frame)
                            child.hide_viewport = not is_visible_end
                            child.hide_render = not is_visible_end
                            child.keyframe_insert(data_path="hide_viewport", frame=end_frame)
                            child.keyframe_insert(data_path="hide_render", frame=end_frame)
                    except Exception:
                        pass

                if is_actor_compound_split:
                    if is_active_start and not is_active_end:
                        origin_pos, origin_gaze_yaw, origin_torso_yaw, origin_head_offset = get_actor_pose_for_beat(
                            cid, origin_beat_for_start, start_posture, override_zone=start_z or None
                        )
                        origin_pitch_deg = compute_actor_head_pitch_deg(cid, origin_beat_for_start, start_posture, shot_char_postures)
                        cobj.location = origin_pos
                        cobj.rotation_euler = (0, 0, math.radians(origin_torso_yaw))
                        cobj.keyframe_insert(data_path="location", frame=start_frame)
                        cobj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                        cobj.keyframe_insert(data_path="location", frame=end_frame)
                        cobj.keyframe_insert(data_path="rotation_euler", frame=end_frame)
                        apply_actor_pose_preset(cobj, None, start_frame, respect_head_aim=True)
                        apply_actor_pose_preset(cobj, None, end_frame, respect_head_aim=True)
                        apply_actor_head_aim(cobj, origin_head_offset, start_frame, head_pitch_deg=origin_pitch_deg)
                        apply_actor_head_aim(cobj, origin_head_offset, end_frame, head_pitch_deg=origin_pitch_deg)
                        eye_loc = get_character_eye_loc(cobj, origin_pos, start_posture)
                        if not is_offscreen_char:
                            current_eyes[cid] = eye_loc
                            current_yaws[cid] = origin_gaze_yaw
                            current_torso_yaws[cid] = origin_torso_yaw
                    elif is_active_end:
                        # Stage 1 of 2-stage movement: stand up in place beside chair at start_z with intermediate crouch at mid_frame
                        in_place_posture_risen_actors.add(cid)
                        dest_pos, dest_gaze_yaw, dest_torso_yaw, dest_head_offset = get_actor_pose_for_beat(
                            cid, target_beat_name, end_posture
                        )
                        stand_origin_pos, stand_origin_gaze_yaw, stand_origin_torso_yaw, stand_origin_head_offset = get_actor_pose_for_beat(
                            cid, beat_name, end_posture, override_zone=start_z or None
                        )
                        in_place_pos = stand_origin_pos.copy()
                        in_place_torso_yaw = stand_origin_torso_yaw
                        in_place_gaze_yaw = stand_origin_gaze_yaw
                        in_place_head_offset = stand_origin_head_offset
                        mid_in_place_pos = Vector((stand_origin_pos.x, stand_origin_pos.y, stand_origin_pos.z - 0.10))
                        mid_torso_yaw = stand_origin_torso_yaw
                        active_obs_rise = get_active_obstacle_boxes(furniture_obstacles)
                        chair_hits_rise = [
                            h for h in find_furniture_collisions(
                                stand_origin_pos.x, stand_origin_pos.y, active_obs_rise, posture="standing"
                            )
                            if h.get("kind") == "chair"
                        ]
                        used_generic_chair_side_rise = False
                        if end_posture == "standing" and chair_hits_rise:
                            seat_pos_s1, _, seat_torso_yaw_s1, _ = get_actor_pose_for_beat(
                                cid, origin_beat_for_start, "sitting", override_zone=start_z or None
                            )
                            chair_yaw_s1 = get_zone_chair_yaw(cid, start_z, seat_torso_yaw_s1)
                            side_xy = resolve_chair_side_stand_xy(
                                (seat_pos_s1.x, seat_pos_s1.y),
                                chair_yaw_s1,
                                (dest_pos.x, dest_pos.y),
                                active_obs_rise,
                                room_bounds,
                            )
                            if math.hypot(side_xy[0] - stand_origin_pos.x, side_xy[1] - stand_origin_pos.y) > 0.05:
                                used_generic_chair_side_rise = True
                                in_place_pos = Vector((side_xy[0], side_xy[1], stand_origin_pos.z))
                                mid_in_place_pos = Vector((side_xy[0], side_xy[1], stand_origin_pos.z - 0.08))
                                partner_locs_s1 = []
                                for _oc in characters:
                                    _ocid = _oc["id"].upper()
                                    if _ocid == cid.upper() or _ocid in voice_only_chars or is_actor_absent_from_beat(_ocid, beat_name, beat_states_by_id):
                                        continue
                                    _op = get_actor_posture_for_beat(_ocid, beat_name, shot_char_postures)
                                    _opos, _, _, _ = get_actor_pose_for_beat(_ocid, beat_name, _op)
                                    partner_locs_s1.append(_opos)
                                if partner_locs_s1:
                                    in_place_torso_yaw, in_place_head_offset, in_place_gaze_yaw = compute_partner_aim_pose(
                                        side_xy, (partner_locs_s1[0].x, partner_locs_s1[0].y), chair_yaw_s1, posture="standing"
                                    )
                                else:
                                    in_place_torso_yaw = yaw_toward_xy(side_xy, (dest_pos.x, dest_pos.y))
                                    in_place_head_offset = 0.0
                                    in_place_gaze_yaw = in_place_torso_yaw
                                mid_torso_yaw = 0.5 * (seat_torso_yaw_s1 + _unwrap_yaw(seat_torso_yaw_s1, in_place_torso_yaw))
                        if not used_generic_chair_side_rise:
                            c_bounds_rise = get_central_obstacle_bounds(active_obs_rise)
                            west_x_rise = max(rx_min + 0.15, min(-1.15, c_bounds_rise["cx_min"] - 0.34))
                            east_x_rise = min(rx_max - 0.15, max(1.15, c_bounds_rise["cx_max"] + 0.38))
                            south_y_rise = max(ry_min + 0.15, min(-0.50, c_bounds_rise["cy_min"] - 0.34))
                            if end_posture == "standing" and abs(stand_origin_pos.x) < 0.85 and stand_origin_pos.y > 1.1:
                                step_x = -0.85 if dest_pos.x < stand_origin_pos.x else 0.85
                                mid_in_place_pos = Vector((stand_origin_pos.x + step_x * 0.55, stand_origin_pos.y - 0.03, stand_origin_pos.z - 0.10))
                                in_place_pos = Vector((stand_origin_pos.x + step_x, stand_origin_pos.y - 0.05, stand_origin_pos.z))
                                in_place_torso_yaw = 145.0 if dest_pos.x < stand_origin_pos.x else -145.0
                                mid_torso_yaw = 158.0 if dest_pos.x < stand_origin_pos.x else -158.0
                                in_place_gaze_yaw = in_place_torso_yaw
                                in_place_head_offset = 0.0
                            elif end_posture == "standing" and stand_origin_pos.y < -1.80 and stand_origin_pos.x > 0.10:
                                mid_in_place_pos = Vector((0.18, -1.95, stand_origin_pos.z - 0.10))
                                in_place_pos = Vector((-0.05, -1.85, stand_origin_pos.z))
                                mid_torso_yaw = 95.0
                                in_place_torso_yaw = 105.0
                                in_place_gaze_yaw = 105.0
                                in_place_head_offset = 0.0
                            elif end_posture == "standing" and abs(stand_origin_pos.x) < 0.85 and -1.20 <= stand_origin_pos.y <= 1.10:
                                target_x = west_x_rise if dest_pos.x <= stand_origin_pos.x else east_x_rise
                                mid_in_place_pos = Vector((0.5 * (stand_origin_pos.x + target_x), south_y_rise, stand_origin_pos.z - 0.10))
                                in_place_pos = Vector((target_x, south_y_rise + 0.05, stand_origin_pos.z))
                                mid_torso_yaw = 35.0 if target_x < 0 else -35.0
                                in_place_torso_yaw = 15.0 if target_x < 0 else -15.0
                                in_place_gaze_yaw = in_place_torso_yaw
                                in_place_head_offset = 0.0
                        if end_posture == "standing":
                            mid_in_place_pos = resolve_collision_free_pos(
                                mid_in_place_pos, active_obs_rise, posture="standing", room_bounds=room_bounds
                            )
                            in_place_pos = resolve_collision_free_pos(
                                in_place_pos, active_obs_rise, posture="standing", room_bounds=room_bounds
                            )
                        in_place_pitch_deg = compute_actor_head_pitch_deg(cid, beat_name, end_posture, shot_char_postures)
                        mid_f_rise = min(end_frame - 1, start_frame + 5)
                        for f_r, pos_r, yaw_r, crouch_r in (
                            (start_frame, mid_in_place_pos, mid_torso_yaw, 0.52),
                            (min(end_frame - 2, start_frame + 2), mid_in_place_pos, mid_torso_yaw, 0.52),
                            (mid_f_rise, mid_in_place_pos, mid_torso_yaw, 0.45),
                            (end_frame, in_place_pos, in_place_torso_yaw, 0.0),
                        ):
                            scene_obj.frame_set(f_r)
                            cobj.location = pos_r
                            cobj.rotation_euler = (0, 0, math.radians(yaw_r))
                            cobj.keyframe_insert(data_path="location", frame=f_r)
                            cobj.keyframe_insert(data_path="rotation_euler", frame=f_r)
                            apply_actor_pose_preset(cobj, None, f_r, respect_head_aim=True)
                            apply_actor_head_aim(cobj, in_place_head_offset, f_r, head_pitch_deg=in_place_pitch_deg)
                            apply_actor_walk_stride_pose(cobj, 0.0, f_r, crouch_amount=crouch_r)
                        scene_obj.frame_set(start_frame)
                        eye_loc = get_character_eye_loc(cobj, in_place_pos, end_posture)
                        mid_eye_loc = get_character_eye_loc(cobj, mid_in_place_pos, end_posture)
                        if not is_offscreen_char:
                            mid_eyes[cid] = mid_eye_loc
                            end_eyes[cid] = eye_loc
                            end_yaws[cid] = in_place_gaze_yaw
                elif is_moving_actor:
                    moving_actors_in_shot.add(cid)
                    if p_type == "sitting":
                        if start_posture == "sitting":
                            origin_pos, origin_gaze_yaw, origin_torso_yaw, origin_head_offset = get_actor_pose_for_beat(
                                cid, origin_beat_for_start, "sitting", override_zone=start_z or None
                            )
                            origin_pitch_deg = compute_actor_head_pitch_deg(cid, origin_beat_for_start, "sitting", {})
                            cobj.location = origin_pos
                            cobj.rotation_euler = (0, 0, math.radians(origin_torso_yaw))
                            cobj.keyframe_insert(data_path="location", frame=start_frame)
                            cobj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                            cobj.keyframe_insert(data_path="location", frame=end_frame)
                            cobj.keyframe_insert(data_path="rotation_euler", frame=end_frame)
                            apply_actor_pose_preset(cobj, None, start_frame, respect_head_aim=True)
                            apply_actor_pose_preset(cobj, None, end_frame, respect_head_aim=True)
                            apply_actor_head_aim(cobj, origin_head_offset, start_frame, head_pitch_deg=origin_pitch_deg)
                            apply_actor_head_aim(cobj, origin_head_offset, end_frame, head_pitch_deg=origin_pitch_deg)
                            eye_loc = get_character_eye_loc(cobj, origin_pos, "sitting")
                            if not is_offscreen_char:
                                current_eyes[cid] = eye_loc
                                current_yaws[cid] = origin_gaze_yaw
                                current_torso_yaws[cid] = origin_torso_yaw
                        elif end_posture == "sitting":
                            dest_pos_sit, dest_gaze_yaw_sit, dest_torso_yaw_sit, dest_head_offset_sit = get_actor_pose_for_beat(
                                cid, target_beat_name, "sitting", override_zone=end_z or None
                            )
                            dest_pitch_deg_sit = compute_actor_head_pitch_deg(cid, target_beat_name, "sitting", {})
                            cobj.location = dest_pos_sit
                            cobj.rotation_euler = (0, 0, math.radians(dest_torso_yaw_sit))
                            cobj.keyframe_insert(data_path="location", frame=start_frame)
                            cobj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                            cobj.keyframe_insert(data_path="location", frame=end_frame)
                            cobj.keyframe_insert(data_path="rotation_euler", frame=end_frame)
                            apply_actor_pose_preset(cobj, None, start_frame, respect_head_aim=True)
                            apply_actor_pose_preset(cobj, None, end_frame, respect_head_aim=True)
                            apply_actor_head_aim(cobj, dest_head_offset_sit, start_frame, head_pitch_deg=dest_pitch_deg_sit)
                            apply_actor_head_aim(cobj, dest_head_offset_sit, end_frame, head_pitch_deg=dest_pitch_deg_sit)
                            eye_loc_sit = get_character_eye_loc(cobj, dest_pos_sit, "sitting")
                            if not is_offscreen_char:
                                end_eyes[cid] = eye_loc_sit
                                end_yaws[cid] = dest_gaze_yaw_sit
                    elif p_type == "standing" or len(variants) == 1:
                        origin_pos_stand, origin_gaze_yaw_stand, origin_torso_yaw_stand, _ = get_actor_pose_for_beat(
                            cid, origin_beat_for_start, "standing", override_zone=start_z or None
                        )
                        dest_pos_stand, dest_gaze_yaw_stand, dest_torso_yaw_stand, _ = get_actor_pose_for_beat(
                            cid, target_beat_name, "standing", override_zone=end_z or None
                        )
                        active_obs_walk = get_active_obstacle_boxes(furniture_obstacles)
                        orig_chair_collides = any(
                            h.get("kind") == "chair"
                            for h in find_furniture_collisions(
                                origin_pos_stand.x, origin_pos_stand.y, active_obs_walk, posture="standing"
                            )
                        )
                        if start_posture == "sitting" or orig_chair_collides:
                            origin_pos_sit_w, origin_gaze_yaw_sit_w, origin_torso_yaw_sit_w, _ = get_actor_pose_for_beat(
                                cid, origin_beat_for_start, "sitting", override_zone=start_z or None
                            )
                            start_chair_yaw = get_zone_chair_yaw(cid, start_z, origin_torso_yaw_sit_w)
                            orig_side_xy = resolve_chair_side_stand_xy(
                                (origin_pos_sit_w.x, origin_pos_sit_w.y),
                                start_chair_yaw,
                                (dest_pos_stand.x, dest_pos_stand.y),
                                active_obs_walk,
                                room_bounds,
                            )
                            origin_pos_stand = Vector((orig_side_xy[0], orig_side_xy[1], origin_pos_stand.z))
                            was_sitting_at_start = (
                                start_posture == "sitting"
                                or (
                                    idx > 0
                                    and orig_z
                                    and start_z
                                    and orig_z.lower() == start_z.lower()
                                    and get_actor_posture_for_beat(cid, prev_beat_name, {}) == "sitting"
                                )
                            )
                            if was_sitting_at_start:
                                origin_torso_yaw_stand = origin_torso_yaw_sit_w
                                origin_gaze_yaw_stand = origin_gaze_yaw_sit_w
                        dest_chair_collides = any(
                            h.get("kind") == "chair"
                            for h in find_furniture_collisions(
                                dest_pos_stand.x, dest_pos_stand.y, active_obs_walk, posture="standing"
                            )
                        )
                        if end_posture == "sitting" or dest_chair_collides:
                            dest_pos_sit_w, dest_gaze_yaw_sit_w, dest_torso_yaw_sit_w, _ = get_actor_pose_for_beat(
                                cid, target_beat_name, "sitting", override_zone=end_z or None
                            )
                            end_chair_yaw = get_zone_chair_yaw(cid, end_z, dest_torso_yaw_sit_w)
                            dest_side_xy = resolve_chair_side_stand_xy(
                                (dest_pos_sit_w.x, dest_pos_sit_w.y),
                                end_chair_yaw,
                                (origin_pos_stand.x, origin_pos_stand.y),
                                active_obs_walk,
                                room_bounds,
                            )
                            dest_pos_stand = Vector((dest_side_xy[0], dest_side_xy[1], dest_pos_stand.z))
                            if end_posture == "sitting":
                                dest_torso_yaw_stand = dest_torso_yaw_sit_w
                                dest_gaze_yaw_stand = dest_gaze_yaw_sit_w
                        stationary_actor_boxes = []
                        if not hide_chars_for_prop and (is_beat_transition_shot or (is_first_shot_of_beat and idx > 0)):
                            _sb = beat_name if is_beat_transition_shot else prev_beat_name
                            _eb = target_beat_name if is_beat_transition_shot else beat_name
                            for _ocid in char_models.keys():
                                if _ocid.upper() == cid.upper() or _ocid.upper() in voice_only_chars:
                                    continue
                                _ob = beat_actor_map.get((_ocid.upper(), _eb)) or first_active_actors.get(_ocid.upper()) or {}
                                _oz_e = (_ob.get("zone") or "").strip()
                                if is_beat_transition_shot:
                                    _o_abs_s = is_actor_absent_from_beat(_ocid, _sb, beat_states_by_id, shot_subj=subj, shot_char_postures=shot_char_postures)
                                    _oo = (beat_actor_map.get((_ocid.upper(), _sb)) or {}) if _o_abs_s else (beat_actor_map.get((_ocid.upper(), _sb)) or first_active_actors.get(_ocid.upper()) or {})
                                    _oz_s = resolve_transition_start_zone(_ob, _oo, _oz_e, is_absent_start=_o_abs_s)
                                    _op_s = get_actor_posture_for_beat(_ocid, _sb, shot_char_postures)
                                    _op_e = get_actor_posture_for_beat(_ocid, _eb, {})
                                else:
                                    _oo = beat_actor_map.get((_ocid.upper(), _sb)) or first_active_actors.get(_ocid.upper()) or {}
                                    _oz_s = (_ob.get("start_zone") or _oo.get("zone") or "").strip()
                                    _op_s = get_actor_posture_for_beat(_ocid, _sb, {})
                                    _op_e = get_actor_posture_for_beat(_ocid, _eb, {} if _ob.get("posture") else shot_char_postures)
                                if _oz_s and _oz_e and _oz_s.lower() == _oz_e.lower() and _op_s == _op_e:
                                    _opos, _, _ot_yaw, _ = get_actor_pose_for_beat(_ocid, _eb, _op_e)
                                    if (
                                        math.hypot(_opos.x - origin_pos_stand.x, _opos.y - origin_pos_stand.y) > 0.35
                                        and math.hypot(_opos.x - dest_pos_stand.x, _opos.y - dest_pos_stand.y) > 0.35
                                    ):
                                        stationary_actor_boxes.append(
                                            build_actor_obstacle_box(_ocid, (_opos.x, _opos.y), posture=_op_e, yaw_deg=_ot_yaw)
                                        )
                        walk_kfs = compute_walk_keyframes(
                            origin_pos_stand,
                            dest_pos_stand,
                            dest_torso_yaw_stand,
                            start_frame,
                            end_frame,
                            start_posture=start_posture,
                            end_posture=end_posture,
                            start_yaw=origin_torso_yaw_stand,
                            extra_obstacles=stationary_actor_boxes,
                        )
                        actor_walk_keyframes[cid] = (cobj, "standing", walk_kfs)
                        actor_crosses_south_desk[cid] = (
                            (
                                min(origin_pos_stand.y, dest_pos_stand.y) < -1.80
                                and max(origin_pos_stand.y, dest_pos_stand.y) > -1.00
                                and max(origin_pos_stand.x, dest_pos_stand.x) > -0.45
                            )
                            or (
                                (abs(origin_pos_stand.x) < 0.85 and -0.85 <= origin_pos_stand.y <= 0.10)
                                or (abs(dest_pos_stand.x) < 0.85 and -0.85 <= dest_pos_stand.y <= 0.10)
                            )
                        )
                        depart_hold_end = min(end_frame - 3, start_frame + 2) if start_posture == "sitting" else start_frame
                        mid_frame_target = min(end_frame - 2, start_frame + 5)
                        arrive_frame_target = (
                            min(end_frame - 1, start_frame + 7)
                            if end_posture == "sitting"
                            else max(start_frame + 1, end_frame - 1)
                        )
                        origin_pitch_deg = compute_actor_head_pitch_deg(cid, origin_beat_for_start, "standing", shot_char_postures)
                        dest_pitch_deg = compute_actor_head_pitch_deg(cid, target_beat_name, "standing", {})

                        for kf_frame, kf_pos, kf_yaw in walk_kfs:
                            scene_obj.frame_set(kf_frame)
                            cobj.location = kf_pos
                            cobj.rotation_euler = (0, 0, math.radians(kf_yaw))
                            cobj.keyframe_insert(data_path="location", frame=kf_frame)
                            cobj.keyframe_insert(data_path="rotation_euler", frame=kf_frame)
                            if kf_frame >= arrive_frame_target and abs(_unwrap_yaw(0.0, dest_gaze_yaw_stand - kf_yaw)) <= 90.0:
                                kf_head_offset = max(-20.0, min(20.0, _unwrap_yaw(0.0, dest_gaze_yaw_stand - kf_yaw)))
                                kf_pitch = dest_pitch_deg
                            elif kf_frame <= depart_hold_end and abs(_unwrap_yaw(0.0, origin_gaze_yaw_stand - kf_yaw)) <= 90.0:
                                kf_head_offset = max(-20.0, min(20.0, _unwrap_yaw(0.0, origin_gaze_yaw_stand - kf_yaw)))
                                kf_pitch = origin_pitch_deg
                            else:
                                kf_head_offset = 0.0
                                kf_pitch = 0.0
                            apply_actor_pose_preset(cobj, None, kf_frame, respect_head_aim=True)
                            apply_actor_head_aim(cobj, kf_head_offset, kf_frame, head_pitch_deg=kf_pitch)
                            if start_posture == "sitting" and end_posture == "standing":
                                at_start_chair = (
                                    math.hypot(kf_pos.x - origin_pos_stand.x, kf_pos.y - origin_pos_stand.y) <= 0.15
                                    and kf_frame <= depart_hold_end
                                )
                                if at_start_chair:
                                    crouch_amt = 0.42
                                    stride_phase = 0.0
                                else:
                                    crouch_amt = 0.0
                                    stride_phase = 0.75 if kf_frame == mid_frame_target else (-0.65 if kf_frame < arrive_frame_target else 0.0)
                            elif start_posture == "standing" and end_posture == "sitting":
                                at_chair_side = math.hypot(kf_pos.x - dest_pos_stand.x, kf_pos.y - dest_pos_stand.y) <= 0.12
                                if at_chair_side:
                                    crouch_amt = 0.38 if kf_frame <= mid_frame_target else 0.58
                                    stride_phase = 0.0
                                else:
                                    crouch_amt = 0.0
                                    stride_phase = 0.65 if kf_frame == mid_frame_target else (-0.65 if kf_frame > start_frame else 0.0)
                            else:
                                crouch_amt = 0.0
                                if kf_frame == mid_frame_target:
                                    stride_phase = 1.0
                                elif kf_frame in (start_frame, arrive_frame_target, end_frame):
                                    stride_phase = 0.0
                                else:
                                    stride_phase = -0.65
                            apply_actor_walk_stride_pose(cobj, stride_phase, kf_frame, crouch_amount=crouch_amt)
                            apply_actor_hand_hold_pose(cobj, 0.0, kf_frame)
                            kf_eye = get_character_eye_loc(cobj, kf_pos, "standing")
                            if not is_offscreen_char:
                                if kf_frame == start_frame and is_active_start:
                                    current_eyes[cid] = kf_eye
                                    current_yaws[cid] = kf_yaw + kf_head_offset
                                    current_torso_yaws[cid] = kf_yaw
                                elif kf_frame == mid_frame_target:
                                    mid_eyes[cid] = kf_eye
                                    waypoint_eyes_all.append(kf_eye)
                                elif kf_frame == end_frame and is_active_end:
                                    end_eyes[cid] = kf_eye
                                    end_yaws[cid] = kf_yaw + kf_head_offset
                                else:
                                    waypoint_eyes_all.append(kf_eye)

                        scene_obj.frame_set(start_frame)
                elif is_active_start or is_active_end:
                    # If another actor is executing an in-place Stage 1 rise, non-moving actors remain at their current beat_name zone
                    hold_beat = beat_name if has_compound_posture_zone_split else target_beat_name
                    hold_pos, hold_gaze_yaw, hold_torso_yaw, hold_head_offset = get_actor_pose_for_beat(
                        cid, hold_beat, end_posture
                    )
                    hold_pitch_deg = compute_actor_head_pitch_deg(
                        cid, hold_beat, end_posture, shot_char_postures if hold_beat == beat_name else {}
                    )
                    hand_hold_amt = 1.0 if (cid == handheld_holder_cid and not hide_chars_for_prop) else 0.0
                    active_pose_id = (
                        resolve_actor_pose_id_for_shot(
                            cid, hold_beat, shot, end_posture, beat_actor_map, first_active_actors
                        )
                        if not hide_chars_for_prop
                        else None
                    )
                    if active_pose_id and _pose_lib_load_preset is not None:
                        try:
                            _pose_preview = _pose_lib_load_preset(active_pose_id)
                            if (
                                end_posture == "sitting"
                                and _pose_preview.get("layer") == "full_body"
                                and _pose_preview.get("seat_height_m") is not None
                            ):
                                hold_pos = hold_pos.copy()
                                hold_pos.z += float(cobj.get("hip_z_override", 0.83)) - float(_pose_preview["seat_height_m"])
                            elif _pose_preview.get("base_posture") == "lying":
                                _b_act_lie = beat_actor_map.get((cid.upper(), hold_beat)) or first_active_actors.get(cid.upper()) or {}
                                _z_name_lie = str(_b_act_lie.get("zone") or "").strip()
                                _z_obj_lie = available_zones.get(_z_name_lie) if _z_name_lie else None
                                _z_loc_lie = _z_obj_lie.matrix_world.translation.copy() if _z_obj_lie else hold_pos
                                _lying_z = resolve_lying_surface_z(
                                    _z_loc_lie,
                                    zone_obj=_z_obj_lie,
                                    obstacle_boxes=initial_active_obstacles,
                                    floor_z=hold_pos.z,
                                )
                                hold_pos = hold_pos.copy()
                                hold_pos.z = _lying_z
                        except Exception:
                            pass
                    cobj.location = hold_pos
                    cobj.rotation_euler = (0, 0, math.radians(hold_torso_yaw))
                    cobj.keyframe_insert(data_path="location", frame=start_frame)
                    cobj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                    cobj.keyframe_insert(data_path="location", frame=end_frame)
                    cobj.keyframe_insert(data_path="rotation_euler", frame=end_frame)
                    apply_actor_pose_preset(
                        cobj,
                        active_pose_id,
                        start_frame,
                        respect_head_aim=True,
                        respect_hand_hold=(hand_hold_amt > 1e-4),
                    )
                    apply_actor_pose_preset(
                        cobj,
                        active_pose_id,
                        end_frame,
                        respect_head_aim=True,
                        respect_hand_hold=(hand_hold_amt > 1e-4),
                    )
                    apply_actor_head_aim(
                        cobj,
                        hold_head_offset,
                        start_frame,
                        head_pitch_deg=hold_pitch_deg,
                        has_active_pose=bool(active_pose_id),
                    )
                    apply_actor_head_aim(
                        cobj,
                        hold_head_offset,
                        end_frame,
                        head_pitch_deg=hold_pitch_deg,
                        has_active_pose=bool(active_pose_id),
                    )
                    if active_pose_id:
                        shot_resolved_character_poses.setdefault(shot["shot_id"], {})[cid] = active_pose_id
                        if hand_hold_amt > 1e-4:
                            apply_actor_hand_hold_pose(cobj, hand_hold_amt, start_frame)
                            apply_actor_hand_hold_pose(cobj, hand_hold_amt, end_frame)
                    else:
                        apply_actor_walk_stride_pose(cobj, 0.0, start_frame, crouch_amount=0.0)
                        apply_actor_walk_stride_pose(cobj, 0.0, end_frame, crouch_amount=0.0)
                        apply_actor_hand_hold_pose(cobj, hand_hold_amt, start_frame)
                        apply_actor_hand_hold_pose(cobj, hand_hold_amt, end_frame)

                    eye_loc = get_character_eye_loc(cobj, hold_pos, end_posture)
                    if not is_offscreen_char:
                        if is_active_start and not is_absent_start:
                            current_eyes[cid] = eye_loc
                            current_yaws[cid] = hold_gaze_yaw
                            current_torso_yaws[cid] = hold_torso_yaw
                        if is_active_end and not is_absent_end:
                            end_eyes[cid] = eye_loc
                            end_yaws[cid] = hold_gaze_yaw
                    if not hide_chars_for_prop:
                        stationary_actors_in_shot.append((
                            cid,
                            cobj,
                            end_posture,
                            hold_pos,
                            hold_beat,
                            is_offscreen_char,
                            is_active_start,
                            is_active_end,
                        ))

        dynamic_partner_ids = moving_actors_in_shot | in_place_posture_risen_actors
        if dynamic_partner_ids and stationary_actors_in_shot:
            mid_f_track = min(end_frame - 2, start_frame + 5)
            for st_cid, st_obj, st_posture, st_pos, st_beat, st_offscreen, st_act_s, st_act_e in stationary_actors_in_shot:
                mover_candidates = [
                    m for m in dynamic_partner_ids
                    if m != st_cid and (m in current_eyes or m in end_eyes)
                ]
                if not mover_candidates:
                    continue
                mover_id = min(
                    mover_candidates,
                    key=lambda m: _dist3(
                        (st_pos.x, st_pos.y, 0.0),
                        ((current_eyes.get(m) or end_eyes.get(m)).x, (current_eyes.get(m) or end_eyes.get(m)).y, 0.0),
                    ),
                )
                p_start = current_eyes.get(mover_id) or end_eyes.get(mover_id)
                p_end = end_eyes.get(mover_id) or p_start
                p_mid = mid_eyes.get(mover_id) or ((p_start + p_end) * 0.5 if (p_start and p_end) else p_start)
                resting_yaw = get_actor_resting_zone_yaw(st_cid, st_beat)
                own_eye = get_character_eye_loc(st_obj, st_pos, st_posture)
                st_is_bed_seat = False
                if st_posture == "sitting":
                    st_b_act = beat_actor_map.get((st_cid.upper(), st_beat)) or first_active_actors.get(st_cid.upper()) or {}
                    st_zname = (st_b_act.get("zone") or "").strip()
                    if st_zname and st_zname.lower() not in ("unknown", "none", "null"):
                        st_zobj = available_zones.get(st_zname)
                        st_zloc = st_zobj.matrix_world.translation if st_zobj else find_prop_or_empty_loc(st_zname, prefer_zone=True)
                        if st_zloc is not None:
                            st_is_bed_seat = resolve_bed_edge_seat(
                                (st_zloc.x, st_zloc.y),
                                st_zname,
                                initial_active_obstacles,
                                room_bounds,
                                chair_name=str(st_zobj.get("chair_object") or "") if st_zobj else "",
                            ) is not None
                prev_st_yaw = None
                seen_track_frames = set()
                for f_t, p_loc in ((start_frame, p_start), (mid_f_track, p_mid), (end_frame, p_end)):
                    if p_loc is None or f_t in seen_track_frames:
                        continue
                    seen_track_frames.add(f_t)
                    t_yaw, h_off, _ = compute_partner_aim_pose(
                        (st_pos.x, st_pos.y), (p_loc.x, p_loc.y), resting_yaw, posture=st_posture
                    )
                    if st_is_bed_seat and math.hypot(p_loc.x - st_pos.x, p_loc.y - st_pos.y) < 0.85 and abs(p_loc.y - st_pos.y) < 0.22:
                        t_delta = max(-22.0, min(22.0, _unwrap_yaw(0.0, t_yaw - resting_yaw)))
                        t_yaw = resting_yaw + t_delta
                        p_yaw_direct = yaw_toward_xy((st_pos.x, st_pos.y), (p_loc.x, p_loc.y))
                        h_off = max(-58.0, min(58.0, _unwrap_yaw(0.0, p_yaw_direct - t_yaw)))
                    if prev_st_yaw is not None:
                        t_yaw = _unwrap_yaw(prev_st_yaw, t_yaw)
                    prev_st_yaw = t_yaw
                    g_yaw = t_yaw + h_off
                    horiz_d = max(0.75, math.hypot(p_loc.x - own_eye.x, p_loc.y - own_eye.y))
                    dz = p_loc.z - own_eye.z
                    p_deg = max(-18.0, min(18.0, math.degrees(math.atan2(dz, horiz_d)) * 0.65)) if abs(dz) > 0.12 else 0.0
                    scene_obj.frame_set(f_t)
                    st_obj.location = st_pos
                    st_obj.rotation_euler = (0, 0, math.radians(t_yaw))
                    st_obj.keyframe_insert(data_path="location", frame=f_t)
                    st_obj.keyframe_insert(data_path="rotation_euler", frame=f_t)
                    st_has_pose = bool(st_obj.get("active_pose_id"))
                    apply_actor_head_aim(st_obj, h_off, f_t, head_pitch_deg=p_deg, has_active_pose=st_has_pose)
                    if not st_has_pose:
                        apply_actor_walk_stride_pose(st_obj, 0.0, f_t, crouch_amount=0.0)
                    if not st_offscreen:
                        if f_t == start_frame and st_act_s:
                            current_yaws[st_cid] = g_yaw
                            current_torso_yaws[st_cid] = t_yaw
                        elif f_t == end_frame and st_act_e:
                            end_yaws[st_cid] = g_yaw
                scene_obj.frame_set(start_frame)

        for z_key, (ch_obj, ch_rest, pb_vec) in zone_chair_bindings.items():
            occ_s = z_key in occupied_zones_start
            occ_e = z_key in occupied_zones_end
            loc_s = (ch_rest + pb_vec) if occ_s else ch_rest.copy()
            loc_e = (ch_rest + pb_vec) if occ_e else ch_rest.copy()
            ch_obj.location = loc_s
            ch_obj.keyframe_insert(data_path="location", frame=start_frame)
            if occ_s != occ_e:
                sw_f = zone_switch_frames.get(z_key, min(end_frame - 1, start_frame + 6))
                if sw_f < end_frame:
                    if sw_f - 1 > start_frame:
                        ch_obj.keyframe_insert(data_path="location", frame=sw_f - 1)
                    ch_obj.location = loc_e
                    ch_obj.keyframe_insert(data_path="location", frame=sw_f)
            ch_obj.location = loc_e
            ch_obj.keyframe_insert(data_path="location", frame=end_frame)
            ch_obj.location = loc_s

        for pid_u, p_entry in movable_props.items():
            hid_s = resolve_movable_prop_hidden(
                pid_u,
                p_entry["default_hidden"],
                beat_states_by_id.get(beat_name),
                beat_actor_map=beat_actor_map,
                beat_id=beat_name,
                active_sequence_prop_ids=active_sequence_prop_ids,
            )
            hid_e = resolve_movable_prop_hidden(
                pid_u,
                p_entry["default_hidden"],
                beat_states_by_id.get(target_beat_name),
                beat_actor_map=beat_actor_map,
                beat_id=target_beat_name,
                active_sequence_prop_ids=active_sequence_prop_ids,
            )
            keyframe_movable_prop_visibility(p_entry, hid_s, start_frame)
            if hid_s != hid_e:
                sw_f = min(end_frame - 1, start_frame + 5)
                if sw_f - 1 > start_frame:
                    keyframe_movable_prop_visibility(p_entry, hid_s, sw_f - 1)
                keyframe_movable_prop_visibility(p_entry, hid_e, sw_f)
            keyframe_movable_prop_visibility(p_entry, hid_e, end_frame)
            # Leave current frame state matching start_frame before camera LOS / framing checks
            keyframe_movable_prop_visibility(p_entry, hid_s, start_frame)

        if insert_only_proxy_props:
            scene_obj.frame_set(start_frame)
            _safe_view_layer_update()

        for pid_u, proxy_obj in insert_only_proxy_props.items():
            is_vis_proxy = (
                (not is_montage_shot)
                and (stype == "INSERT")
                and (str(subj).strip().lstrip("$").upper() == pid_u)
            )
            if is_vis_proxy:
                holder_obj = None
                if handheld_holder_cid and handheld_holder_cid in char_models:
                    holder_obj = next(
                        (vo for vo in char_models[handheld_holder_cid].values() if not vo.hide_render),
                        None,
                    )
                if holder_obj is not None:
                    palm_pt, palm_eul = get_actor_palm_world_pose(holder_obj)
                    proxy_obj.location = (palm_pt.x, palm_pt.y, palm_pt.z)
                    proxy_obj.rotation_euler = (palm_eul.x, palm_eul.y, palm_eul.z)
                else:
                    proxy_obj.rotation_euler = (0.0, 0.0, 0.0)
                    px_xy = (proxy_obj.location.x, proxy_obj.location.y)
                    inter_cids = [str(c).strip().upper() for c in (shot.get("interacting_characters") or []) if c]
                    cand_cids = inter_cids + [
                        aid for (aid, bid) in beat_actor_map.keys() if bid == beat_name and aid not in inter_cids
                    ]
                    cand_zone_obj = None
                    for c_cand in cand_cids:
                        c_binfo = beat_actor_map.get((c_cand, beat_name)) or {}
                        cz_name = str(c_binfo.get("zone") or "").strip()
                        cz_obj = available_zones.get(cz_name) if cz_name else None
                        if cz_obj is not None:
                            px_xy = (cz_obj.matrix_world.translation.x, cz_obj.matrix_world.translation.y)
                            cand_zone_obj = cz_obj
                            break
                    if is_handheld_prop_insert(shot):
                        proxy_obj.location = (px_xy[0], px_xy[1], 1.10)
                    else:
                        sx_p, sy_p, sz_p = _resolve_proxy_surface_placement(
                            shot, px_xy, cand_zone_obj, get_active_obstacle_boxes(furniture_obstacles)
                        )
                        proxy_obj.location = (sx_p, sy_p, sz_p + 0.001)
                proxy_obj.keyframe_insert(data_path="location", frame=start_frame)
                proxy_obj.keyframe_insert(data_path="location", frame=end_frame)
                proxy_obj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                proxy_obj.keyframe_insert(data_path="rotation_euler", frame=end_frame)
            for px_node in [proxy_obj] + list(getattr(proxy_obj, "children_recursive", [])):
                px_node.hide_viewport = not is_vis_proxy
                px_node.hide_render = not is_vis_proxy
                px_node.keyframe_insert(data_path="hide_viewport", frame=start_frame)
                px_node.keyframe_insert(data_path="hide_render", frame=start_frame)
                px_node.keyframe_insert(data_path="hide_viewport", frame=end_frame)
                px_node.keyframe_insert(data_path="hide_render", frame=end_frame)
        if insert_only_proxy_props:
            _safe_view_layer_update()

        # Track active dialogue speaker for POV/perspective framing
        speaker_id = (shot.get("dialogue") or {}).get("speaker") or (shot.get("dialogue") or {}).get("speaker_id")
        if speaker_id and speaker_id in current_eyes:
            last_speaker = speaker_id

        # Resolve subject and partner positions
        prop_size = None
        effective_prop_subj = None
        subj_yaw = None
        subj_torso_yaw = None
        partner_yaw = None
        extra_fit_eyes = None
        if subj in current_eyes and stype != "INSERT":
            subj_pos = current_eyes[subj]
            subj_yaw = current_yaws.get(subj)
            subj_torso_yaw = current_torso_yaws.get(subj, subj_yaw)
            other_chars = [
                c for c in current_eyes.keys()
                if c != subj and not _is_offscreen_actor_in_beat(c, beat_name, subj)
            ]
            if other_chars:
                partner_pos = current_eyes[other_chars[0]]
                partner_yaw = current_yaws.get(other_chars[0])
            else:
                axis_b_raw = str(((beat_states_by_id.get(beat_name, {}).get("axis_of_action") or {}).get("actor_b") or "")).strip()
                axis_prop_loc = find_prop_or_empty_loc(axis_b_raw.lstrip("$")) if axis_b_raw.startswith("$") else None
                if axis_prop_loc is not None and math.hypot(axis_prop_loc.x - subj_pos.x, axis_prop_loc.y - subj_pos.y) <= 2.2:
                    partner_pos = Vector((axis_prop_loc.x, axis_prop_loc.y, subj_pos.z - 0.15))
                else:
                    rad_f = math.radians(float(subj_yaw or 0.0))
                    fwd_f = Vector((-math.sin(rad_f), math.cos(rad_f), 0.0))
                    partner_pos = subj_pos + fwd_f * 1.55
                partner_yaw = None
            last_speaker = subj
        elif compound_chars and stype != "INSERT":
            vis_compound = [
                c for c in compound_chars
                if c in current_eyes and not _is_offscreen_actor_in_beat(c, beat_name, subj)
            ] or [c for c in compound_chars if c in current_eyes]
            if vis_compound:
                subj_pos = current_eyes[vis_compound[0]]
                subj_yaw = current_yaws.get(vis_compound[0])
                subj_torso_yaw = current_torso_yaws.get(vis_compound[0], subj_yaw)
                if len(vis_compound) >= 2:
                    partner_pos = current_eyes[vis_compound[1]]
                    partner_yaw = current_yaws.get(vis_compound[1])
                    extra_fit_eyes = [current_eyes[c] for c in vis_compound[2:]] or None
                else:
                    other_chars = [
                        c for c in current_eyes.keys()
                        if c != vis_compound[0] and not _is_offscreen_actor_in_beat(c, beat_name, subj)
                    ]
                    if other_chars:
                        partner_pos = current_eyes[other_chars[0]]
                        partner_yaw = current_yaws.get(other_chars[0])
                    else:
                        rad_f = math.radians(float(subj_yaw or 0.0))
                        fwd_f = Vector((-math.sin(rad_f), math.cos(rad_f), 0.0))
                        partner_pos = subj_pos + fwd_f * 1.55
                last_speaker = vis_compound[0]
            else:
                eye_list = [
                    pt for c, pt in current_eyes.items()
                    if not _is_offscreen_actor_in_beat(c, beat_name, subj)
                ] or list(current_eyes.values())
                subj_pos = eye_list[0] if eye_list else (scene_center + Vector((0, 0, 1.2)))
                partner_pos = eye_list[1] if len(eye_list) >= 2 else (scene_center + Vector((0.0, 2.5, 1.2)))
        elif is_room_subj:
            eye_list = [
                pt for c, pt in current_eyes.items()
                if not _is_offscreen_actor_in_beat(c, beat_name, subj)
            ] or list(current_eyes.values())
            if len(eye_list) >= 2:
                subj_pos = eye_list[0]
                partner_pos = eye_list[1]
            elif len(eye_list) == 1:
                subj_pos = eye_list[0]
                partner_pos = Vector((0.0, -1.25, 1.15)) if math.hypot(subj_pos.x, subj_pos.y + 1.25) > 0.85 else Vector((0.0, 0.25, 1.15))
            else:
                subj_pos = scene_center + Vector((0, 0, 1.2))
                partner_pos = scene_center + Vector((0.0, 2.5, 1.2))
        else:
            # Prop Insert / non-spawned character shot: camera frames target prop/zone from open room side using true 3D bounds
            subj_pos, prop_size, effective_prop_subj = resolve_non_char_shot_target(
                subj,
                shot,
                props,
                available_zones,
                scene_center,
                voice_only_chars=voice_only_chars,
                char_ids=char_models.keys(),
            )
            obs_char = speaker_id or last_speaker
            if obs_char and obs_char in current_eyes:
                partner_pos = current_eyes[obs_char]
            elif current_eyes:
                partner_pos = list(current_eyes.values())[0]
            else:
                partner_pos = scene_center + Vector((0, 0, 1.4))

        vis_details = shot.get("visual_details") or ""

        shot_cam_angle = (shot.get("camera") or {}).get("angle") if isinstance(shot.get("camera"), dict) else None
        shot_vert_angle = shot.get("angle")

        # Compute shot-specific camera and FT positions
        if is_montage_shot:
            cam_loc = master_loc.copy()
            ft_loc = master_target.copy()
            lens = 24.0
        elif cam_name == "CAM_Master_Wide":
            cam_loc = master_loc.copy()
            ft_loc = master_target.copy()
            lens = lens_mm or 24.0
            fit_eyes_master = [
                pt for c, pt in current_eyes.items()
                if not _is_offscreen_actor_in_beat(c, beat_name, subj)
            ] or list(current_eyes.values())
            if fit_eyes_master:
                cam_loc, ft_loc, lens = fit_camera_to_targets(cam_loc, ft_loc, fit_eyes_master, lens, room_bounds=room_bounds)
        elif stype == "MWS" and is_room_subj:
            cam_loc, ft_loc, lens = compute_cinematic_framing(
                "MWS",
                subj_pos,
                partner_pos,
                scene_center,
                lens_mm or 28.0,
                extra_target_eyes=extra_fit_eyes,
                room_bounds=room_bounds,
                camera_angle=shot_cam_angle,
                vertical_angle=shot_vert_angle,
                shot_index=idx,
            )
            cam_loc, ft_loc, lens = _avoid_monitor_backface_on_char_shot(
                "MWS", subj_pos, cam_loc, ft_loc, lens
            )
        elif is_prop_shot:
            prop_lookup_id = effective_prop_subj or subj
            prop_fwd = get_prop_facing_dir(prop_lookup_id, subj_pos)
            if handheld_holder_cid and handheld_holder_cid in current_yaws:
                h_yaw_deg = current_torso_yaws.get(handheld_holder_cid, current_yaws.get(handheld_holder_cid, 0.0))
                h_rad = math.radians(float(h_yaw_deg))
                holder_obj_cam = next(
                    (vo for vo in char_models.get(handheld_holder_cid, {}).values() if not vo.hide_render),
                    None,
                )
                if holder_obj_cam is not None:
                    torso_pt = Vector((
                        holder_obj_cam.matrix_world.translation.x,
                        holder_obj_cam.matrix_world.translation.y,
                        subj_pos.z,
                    ))
                    outward_vec = subj_pos - torso_pt
                else:
                    outward_vec = Vector((0.0, 0.0, 0.0))
                outward_dir = (
                    outward_vec.normalized()
                    if outward_vec.length > 0.05
                    else Vector((-math.sin(h_rad), math.cos(h_rad), 0.0)).normalized()
                )
                side_dir = outward_dir.cross(Vector((0.0, 0.0, 1.0))).normalized()
                # Frame high-angle over-palm looking forward along +outward_dir (away from torso) and down
                cam_offset = (-0.18 * outward_dir + 0.06 * side_dir + Vector((0.0, 0.0, 0.48))).normalized() * 0.52
                cam_loc = Vector((
                    max(rx_min + 0.18, min(rx_max - 0.18, subj_pos.x + cam_offset.x)),
                    max(ry_min + 0.18, min(ry_max - 0.18, subj_pos.y + cam_offset.y)),
                    subj_pos.z + cam_offset.z,
                ))
                ft_loc = subj_pos.copy()
                lens = max(float(lens_mm or 62.0), 62.0)
                prop_fwd = outward_dir
            else:
                cam_loc, ft_loc, lens = compute_cinematic_framing(
                    "INSERT",
                    subj_pos,
                    partner_pos,
                    scene_center,
                    lens_mm or 50.0,
                    prop_size=prop_size,
                    visual_details=vis_details if stype != "ECU" else ("extreme close-up " + vis_details),
                    prop_fwd=prop_fwd,
                    room_bounds=room_bounds,
                    camera_angle=shot_cam_angle,
                    vertical_angle=shot_vert_angle,
                    shot_index=idx,
                    prop_shot_type=stype,
                )
                if stype == "2S":
                    ft_loc = ft_loc + Vector((0.0, 0.0, 0.24))
                    lens = min(float(lens or 35.0), 35.0)
            cam_loc = _ensure_prop_camera_clear_los(prop_lookup_id, cam_loc, ft_loc, prop_fwd)
            ft_loc = snap_insert_focus_to_prop_surface(prop_lookup_id, cam_loc, ft_loc, prop_size, scene_obj=scene_obj)
        else:
            eff_stype = stype
            eff_lens = lens_mm
            dlg_obj_6 = shot.get("dialogue") or {}
            dlg_spk_6 = str(dlg_obj_6.get("speaker") or dlg_obj_6.get("speaker_id") or "").strip().upper()
            spk_cid_6 = next((c for c in current_eyes.keys() if c.upper() == dlg_spk_6), None)
            is_talking_char_shot = _shot_has_on_screen_dialogue(shot) and ((subj in current_eyes) or (spk_cid_6 is not None))
            solved_close_pair = None
            if is_talking_char_shot and eff_stype in ("2S", "OTS"):
                spk_pt_6 = current_eyes.get(spk_cid_6) or subj_pos
                other_pt_6 = (
                    subj_pos if (spk_cid_6 and subj in current_eyes and subj != spk_cid_6) else partner_pos
                )
                solved_close_pair = solve_close_dialogue_pair_framing(
                    eff_stype,
                    (spk_pt_6.x, spk_pt_6.y, spk_pt_6.z),
                    (other_pt_6.x, other_pt_6.y, other_pt_6.z) if other_pt_6 is not None else None,
                    room_bounds=room_bounds,
                    requested_lens=eff_lens,
                    max_speaker_dist_m=2.0,
                    min_lens_mm=50.0,
                    vertical_angle=shot_vert_angle,
                )
                if solved_close_pair is None:
                    eff_stype = "MCU"
                    eff_lens = max(float(eff_lens or 50.0), 50.0)
                    if spk_cid_6 and spk_cid_6 in current_eyes:
                        subj_pos = current_eyes[spk_cid_6]
            elif is_talking_char_shot:
                if eff_stype in ("WS", "WIDE", "EWS", "MWS"):
                    eff_stype = "MCU"
                eff_lens = max(float(eff_lens or 50.0), 50.0)

            if solved_close_pair is not None:
                cam_loc = Vector(solved_close_pair[0])
                ft_loc = Vector(solved_close_pair[1])
                lens = float(solved_close_pair[2])
            else:
                cam_loc, ft_loc, lens = compute_cinematic_framing(
                    eff_stype,
                    subj_pos,
                    partner_pos,
                    scene_center,
                    eff_lens,
                    subject_yaw=subj_yaw,
                    partner_yaw=partner_yaw,
                    extra_target_eyes=extra_fit_eyes,
                    subject_torso_yaw=subj_torso_yaw,
                    room_bounds=room_bounds,
                    camera_angle=shot_cam_angle,
                    vertical_angle=shot_vert_angle,
                    shot_index=idx,
                )
            if is_talking_char_shot and eff_stype == "MS":
                to_cam_horiz = Vector((cam_loc.x - subj_pos.x, cam_loc.y - subj_pos.y, 0.0))
                if to_cam_horiz.length > 1.90:
                    cam_loc_xy = Vector((subj_pos.x, subj_pos.y, 0.0)) + to_cam_horiz.normalized() * 1.85
                    cam_loc = Vector((cam_loc_xy.x, cam_loc_xy.y, cam_loc.z))
            if subj in current_eyes or is_room_subj:
                cam_loc, ft_loc, lens = _avoid_monitor_backface_on_char_shot(
                    eff_stype, subj_pos, cam_loc, ft_loc, lens
                )

        intermediate_cam_kfs = []
        if (moving_actors_in_shot or arriving_actors_in_shot) and not is_prop_shot and not is_montage_shot:
            if stype in ("MWS", "WS", "WIDE", "EWS", "2S") or is_room_subj:
                # If all actors are in the West/North-West sector (e.g. walking from head_seat_zone to sideboard_zone),
                # position the camera in the open South-West aisle so the central dining table never sits between
                # the camera and the walking character or between the start and end frames.
                start_pts = list(current_eyes.values())
                end_pts = list(end_eyes.values())
                all_walk_pts = start_pts + end_pts
                start_span = max(
                    (Vector((a.x - b.x, a.y - b.y, 0.0)).length for i, a in enumerate(start_pts) for b in start_pts[i + 1:]),
                    default=0.0,
                )
                end_span = max(
                    (Vector((a.x - b.x, a.y - b.y, 0.0)).length for i, a in enumerate(end_pts) for b in end_pts[i + 1:]),
                    default=0.0,
                )
                start_centroid = sum(start_pts, Vector((0, 0, 0))) / max(1, len(start_pts))
                end_centroid = sum(end_pts, Vector((0, 0, 0))) / max(1, len(end_pts))
                if all_walk_pts and max(p.x for p in all_walk_pts) <= -0.50 and min(p.x for p in all_walk_pts) <= -1.80:
                    if min(p.y for p in all_walk_pts) < -1.80:
                        cam_loc = Vector((-0.15, max(ry_min, -1.45), 1.52))
                    else:
                        cam_loc = Vector((max(rx_min, -1.65), max(ry_min, -2.35), 1.52))
                elif any(actor_crosses_south_desk.values()):
                    if end_centroid.y > start_centroid.y + 1.2 and end_centroid.y > 1.5:
                        cam_loc = Vector((max(rx_min, -1.75), min(ry_max, 2.65), 1.52))
                    else:
                        cam_loc = Vector((max(rx_min, -1.35), max(ry_min, -2.65), 1.48))
                elif end_span > start_span + 1.0 and end_span > 2.8 and len(end_pts) >= 2:
                    cam_loc, _, lens = compute_cinematic_framing(
                        "MWS" if is_room_subj else stype,
                        end_pts[0],
                        end_pts[1],
                        scene_center,
                        lens_mm or 28.0,
                        extra_target_eyes=start_pts,
                        room_bounds=room_bounds,
                    )

                if end_span > 2.5 and not is_room_subj and subj in end_eyes and subj not in moving_actors_in_shot and not arriving_actors_in_shot:
                    # Non-subject partner is walking away out of frame while subject stays put:
                    # hold camera framing steady so it does not pan in the opposite direction of the walk.
                    end_ft_loc = ft_loc.copy()
                    end_cam_loc = cam_loc.copy()
                else:
                    ordered_cids = list(dict.fromkeys(list(current_eyes.keys()) + list(end_eyes.keys())))
                    mid_pts_full = [
                        mid_eyes.get(c) or current_eyes.get(c) or end_eyes.get(c)
                        for c in ordered_cids
                        if (mid_eyes.get(c) or current_eyes.get(c) or end_eyes.get(c)) is not None
                    ]
                    walk_interior_pts = []
                    for _w_cid, (_w_obj, _w_post, _w_kfs) in actor_walk_keyframes.items():
                        _w_poly = [(float(p.x), float(p.y)) for _wf, p, _wy in _w_kfs]
                        if len(_w_poly) >= 2:
                            walk_interior_pts.extend(sample_path(_w_poly, k / 8.0)[0] for k in range(1, 8))
                    cam_xyz, s_ft_xyz, m_ft_xyz, e_ft_xyz, fitted_w_lens = fit_wide_walk_camera(
                        tuple(cam_loc),
                        [tuple(p) for p in start_pts],
                        [tuple(p) for p in mid_pts_full],
                        [tuple(p) for p in end_pts],
                        min(float(lens or 28.0), float(lens_mm or 28.0)),
                        room_bounds,
                        obstacle_boxes=get_active_obstacle_boxes(furniture_obstacles),
                        extra_pts=[tuple(p) for p in waypoint_eyes_all],
                        walker_pts=walk_interior_pts,
                        preferred_cam_xy=(float(master_loc.x), float(master_loc.y)),
                    )
                    cam_loc = Vector(cam_xyz)
                    end_cam_loc = Vector(cam_xyz)
                    ft_loc = Vector(s_ft_xyz)
                    end_ft_loc = Vector(e_ft_xyz)
                    lens = fitted_w_lens
                    intermediate_cam_kfs.append((start_frame + 5, Vector(cam_xyz), Vector(m_ft_xyz)))
            elif subj in moving_actors_in_shot:
                # Single-character tracking shot (e.g. shot_007 MS MILLER pan_left)
                end_subj_pos = end_eyes[subj]
                z_drop = 0.24 if stype == "MS" else 0.12
                end_cam_loc, end_ft_loc, _ = compute_cinematic_framing(
                    stype,
                    end_subj_pos,
                    partner_pos,
                    scene_center,
                    lens,
                    subject_yaw=end_yaws.get(subj, subj_yaw),
                    partner_yaw=partner_yaw,
                    room_bounds=room_bounds,
                    camera_angle=shot_cam_angle,
                    vertical_angle=shot_vert_angle,
                    shot_index=idx,
                )
                if subj in actor_walk_keyframes:
                    cobj_m, post_m, _walk_kfs_m = actor_walk_keyframes[subj]
                    mid_f_explicit = start_frame + 5
                    scene_obj.frame_set(mid_f_explicit)
                    _safe_view_layer_update()
                    mid_eye = get_character_eye_loc(cobj_m, cobj_m.location.copy(), post_m)
                    scene_obj.frame_set(start_frame)
                    _safe_view_layer_update()
                    intermediate_cam_kfs.append((
                        mid_f_explicit,
                        (cam_loc + end_cam_loc) * 0.5,
                        mid_eye - Vector((0, 0, z_drop)),
                    ))
            else:
                end_cam_loc, end_ft_loc = apply_camera_movement_delta(cam_loc, ft_loc, shot.get("camera_movement"), lens_mm=lens)
        elif subj in in_place_posture_risen_actors and subj in end_eyes and not is_prop_shot and not is_montage_shot:
            end_subj_pos = end_eyes[subj]
            dz = end_subj_pos.z - subj_pos.z
            z_drop = 0.24 if stype == "MS" else 0.12
            base_end_cam, _ = apply_camera_movement_delta(cam_loc, ft_loc, shot.get("camera_movement"), lens_mm=lens)
            end_cam_loc = Vector((base_end_cam.x, base_end_cam.y, cam_loc.z + dz * 0.65))
            end_ft_loc = Vector((end_subj_pos.x * 0.78 + ft_loc.x * 0.22, end_subj_pos.y, end_subj_pos.z - z_drop))
            if subj in mid_eyes:
                mid_eye_rise = mid_eyes[subj]
                intermediate_cam_kfs.append((
                    start_frame + 5,
                    (cam_loc + end_cam_loc) * 0.5,
                    Vector((mid_eye_rise.x * 0.78 + ft_loc.x * 0.22, mid_eye_rise.y, mid_eye_rise.z - z_drop)),
                ))
        else:
            end_cam_loc, end_ft_loc = apply_camera_movement_delta(cam_loc, ft_loc, shot.get("camera_movement"), lens_mm=lens)

        if not intermediate_cam_kfs and ((end_cam_loc - cam_loc).length > 1e-4 or (end_ft_loc - ft_loc).length > 1e-4):
            mid_frame = start_frame + 5
            intermediate_cam_kfs.append((mid_frame, (cam_loc + end_cam_loc) * 0.5, (ft_loc + end_ft_loc) * 0.5))

        # Camera path safety for shots with walking characters: the camera must not brush past or fly through a
        # walker, and may not travel further than its movement tag permits. Unsafe paths become a fixed-position
        # camera that pans to follow (start/end endpoints were solved independently for the walker's two positions).
        walkers_in_frame = [c for c in moving_actors_in_shot if c in current_eyes or c in end_eyes or c in mid_eyes]
        if walkers_in_frame and not (is_prop_shot and stype != "2S"):
            def _walker_eyes(eye_map):
                return [tuple(eye_map[c]) for c in walkers_in_frame if c in eye_map]

            eyes_by_frame = {start_frame: _walker_eyes(current_eyes), end_frame: _walker_eyes(end_eyes)}
            for mid_f, _mid_c, _mid_ft in intermediate_cam_kfs:
                eyes_by_frame[mid_f] = _walker_eyes(mid_eyes) or _walker_eyes(current_eyes)
            path_kfs = (
                [(start_frame, tuple(cam_loc), tuple(ft_loc))]
                + [(f, tuple(c), tuple(t)) for f, c, t in intermediate_cam_kfs]
                + [(end_frame, tuple(end_cam_loc), tuple(end_ft_loc))]
            )
            safe_kfs, stabilize_reason = stabilize_camera_path(
                path_kfs, {f: e for f, e in eyes_by_frame.items() if e}, shot.get("camera_movement")
            )
            if stabilize_reason:
                print(f"    🎥 {shot_id}: camera held at fixed position and panning to follow ({stabilize_reason})")
                cam_loc = Vector(safe_kfs[0][1])
                intermediate_cam_kfs = [(f, Vector(c), Vector(t)) for f, c, t in safe_kfs[1:-1]]
                end_cam_loc = Vector(safe_kfs[-1][1])

        # Keep the declared pan direction truthful (downstream video prompts describe it): placeholder pans
        # (e.g. an injected re-establishing 'pan_left') are corrected to the direction the camera really turns.
        declared_move = (shot.get("camera_movement") or "static").strip().lower()
        if declared_move in ("pan_left", "pan_right"):
            actual_pan = derive_pan_direction(tuple(cam_loc), tuple(ft_loc), tuple(end_cam_loc), tuple(end_ft_loc))
            if actual_pan and actual_pan != declared_move:
                print(f"    ↔️ {shot_id}: camera actually turns {actual_pan.replace('_', ' ')}; correcting declared '{declared_move}'")
                shot["camera_movement"] = actual_pan
                if isinstance(shot.get("camera"), dict):
                    shot["camera"]["camera_movement"] = actual_pan
                pan_corrections[shot_id] = actual_pan

        if cam_obj:
            scene_obj.frame_set(start_frame)
            cam_obj.location = cam_loc
            cam_obj.data.lens = lens
            look_at(cam_obj, ft_loc)
            prev_cam_rot = [cam_obj.rotation_euler[0], cam_obj.rotation_euler[1], cam_obj.rotation_euler[2]]
            cam_obj.keyframe_insert(data_path="location", frame=start_frame)
            cam_obj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
            cam_obj.data.keyframe_insert(data_path="lens", frame=start_frame)

            for mid_f, mid_c, mid_ft in intermediate_cam_kfs:
                scene_obj.frame_set(mid_f)
                cam_obj.location = mid_c
                cam_obj.data.lens = lens
                look_at(cam_obj, mid_ft)
                unwrapped_mid = _unwrap_euler_rad(
                    prev_cam_rot,
                    [cam_obj.rotation_euler[0], cam_obj.rotation_euler[1], cam_obj.rotation_euler[2]],
                )
                cam_obj.rotation_euler = tuple(unwrapped_mid)
                prev_cam_rot = unwrapped_mid
                cam_obj.keyframe_insert(data_path="location", frame=mid_f)
                cam_obj.keyframe_insert(data_path="rotation_euler", frame=mid_f)
                if ft_obj:
                    ft_obj.location = mid_ft
                    ft_obj.keyframe_insert(data_path="location", frame=mid_f)

            scene_obj.frame_set(end_frame)
            cam_obj.location = end_cam_loc
            cam_obj.data.lens = lens
            look_at(cam_obj, end_ft_loc)
            unwrapped_end = _unwrap_euler_rad(
                prev_cam_rot,
                [cam_obj.rotation_euler[0], cam_obj.rotation_euler[1], cam_obj.rotation_euler[2]],
            )
            cam_obj.rotation_euler = tuple(unwrapped_end)
            cam_obj.keyframe_insert(data_path="location", frame=end_frame)
            cam_obj.keyframe_insert(data_path="rotation_euler", frame=end_frame)
            cam_obj.data.keyframe_insert(data_path="lens", frame=end_frame)

        if ft_obj:
            ft_obj.location = ft_loc
            ft_obj.keyframe_insert(data_path="location", frame=start_frame)
            ft_obj.location = end_ft_loc
            ft_obj.keyframe_insert(data_path="location", frame=end_frame)

        if fp_obj:
            for c in fp_obj.constraints:
                if c.type == 'COPY_LOCATION':
                    c.target = ft_obj
                    c.use_offset = False
            fp_obj.location = Vector((0, 0, 0))
            fp_obj.keyframe_insert(data_path="location", frame=start_frame)
            fp_obj.keyframe_insert(data_path="location", frame=end_frame)

    if pan_corrections:
        try:
            with open(args.sequence, "w") as sf:
                json.dump(sequence, sf, indent=2)
            print(f"  💾 Corrected pan direction for {len(pan_corrections)} shot(s) in {args.sequence}: {pan_corrections}")
        except Exception as e:
            print(f"  ⚠️ Could not write corrected pan directions to {args.sequence}: {e}")

    # Set all FCurve keyframe interpolations to LINEAR so rapid camera/character cuts between
    # end_frame (10, 20, ...) and next start_frame (11, 21, ...) never produce Bezier tangent overshoot.
    for action in getattr(bpy.data, "actions", []):
        for fcurve in getattr(action, "fcurves", []):
            for kp in getattr(fcurve, "keyframe_points", []):
                kp.interpolation = 'LINEAR'

    scene_obj.frame_start = 0
    scene_obj.frame_end = total_shots * frames_per_shot

    # Log beat-by-beat timeline verification summary
    seen_beats = set()
    print("  📋 Timeline Blocking Verification (First Shot per Beat):")
    for idx, shot in enumerate(shots):
        bname = shot.get("beat", "")
        if bname in seen_beats and (shot.get("camera_movement") or "static") == "static":
            continue
        seen_beats.add(bname)
        s_frame = (idx * frames_per_shot) + 1
        e_frame = (idx + 1) * frames_per_shot
        scene_obj.frame_set(s_frame)
        _safe_view_layer_update()
        cname = shot_to_cam_name[shot["shot_id"]]
        cobj_cam = created_cameras[cname][0]
        cam_start = [round(v, 2) for v in cobj_cam.location] if cobj_cam else []
        scene_obj.frame_set(e_frame)
        _safe_view_layer_update()
        cam_end = [round(v, 2) for v in cobj_cam.location] if cobj_cam else []
        actor_summaries = []
        for cid, variants in char_models.items():
            for p_type, aobj in variants.items():
                if not aobj.hide_render:
                    aloc = [round(v, 2) for v in aobj.location]
                    ayaw = round(math.degrees(aobj.rotation_euler.z), 1)
                    actor_summaries.append(f"{cid}[{p_type}:{aobj.name}]@{aloc} yaw={ayaw}°")
        move_str = shot.get("camera_movement") or "static"
        print(f"    • {shot['shot_id']} (F{s_frame}-F{e_frame}, beat={bname}, {shot['shot_type']} {shot['subject']}, move={move_str}): cam={cname} {cam_start}->{cam_end} | actors={', '.join(actor_summaries) if actor_summaries else 'HIDDEN (prop insert)'}")

    scene_obj.frame_set(1)
    _safe_view_layer_update()

    # ----------------------------------------------------
    # 6.5 Automated Shot-by-Shot Continuity & Frustum QA Pass (with Auto-Remediation)
    # ----------------------------------------------------
    print("  🔍 Running automated per-shot QA verification against director_sequence.json & continuity_state.json...")
    qa_shot_records = []
    any_remediated = False
    qa_transitioned_beats = set()
    qa_posture_risen_beats = set()

    for idx, shot in enumerate(shots):
        shot_id = shot["shot_id"]
        start_frame = (idx * frames_per_shot) + 1
        end_frame = (idx + 1) * frames_per_shot
        beat_name = shot.get("beat", "")
        end_beat_name = (shot.get("end_beat") or "").strip()
        cam_move_norm = (shot.get("camera_movement") or "static").strip().lower()
        has_later_char_shot_in_same_beat = any(
            (s.get("beat") == beat_name)
            and ((s.get("shot_type") or "MS").upper() != "INSERT")
            and (
                (s.get("subject") in char_models)
                or (s.get("subject") == "room.center")
                or ("master" in str(s.get("subject") or "").lower())
            )
            for s in shots[idx + 1:]
        )
        is_beat_transition_shot = bool(
            end_beat_name
            and end_beat_name != beat_name
            and cam_move_norm != "static"
            and not has_later_char_shot_in_same_beat
        )
        target_beat_name = end_beat_name if is_beat_transition_shot else beat_name
        qa_next_shot_opens_end_beat = (
            is_beat_transition_shot
            and (idx + 1 < len(shots))
            and (shots[idx + 1].get("beat") == end_beat_name)
        )
        qa_next_shot_has_on_screen_dlg = (idx + 1 < len(shots)) and _shot_has_on_screen_dialogue(shots[idx + 1])
        qa_has_compound_posture_zone_split = False
        if qa_next_shot_opens_end_beat and not qa_next_shot_has_on_screen_dlg:
            shot_cp_check = shot.get("character_postures") or {}
            for _cid in char_models.keys():
                if is_actor_absent_from_beat(_cid, beat_name, beat_states_by_id, shot_subj=shot.get("subject", "room.center"), shot_char_postures=shot_cp_check):
                    continue
                _sp = get_actor_posture_for_beat(_cid, beat_name, shot_cp_check)
                _ep = get_actor_posture_for_beat(_cid, target_beat_name, {})
                _ba = beat_actor_map.get((_cid.upper(), target_beat_name)) or first_active_actors.get(_cid.upper()) or {}
                _oa = beat_actor_map.get((_cid.upper(), beat_name)) or first_active_actors.get(_cid.upper()) or {}
                _ez = (_ba.get("zone") or "").strip()
                _sz = resolve_transition_start_zone(_ba, _oa, _ez, is_absent_start=False)
                if _sp == "sitting" and _ep == "standing" and _sz and _ez and _sz.lower() != _ez.lower():
                    qa_has_compound_posture_zone_split = True
                    qa_posture_risen_beats.add((_cid.upper(), end_beat_name))

        is_first_shot_of_beat = (
            ((idx == 0) or (shots[idx - 1].get("beat") != beat_name))
            and (beat_name not in qa_transitioned_beats)
        )
        if is_beat_transition_shot and (not qa_has_compound_posture_zone_split or qa_next_shot_has_on_screen_dlg):
            qa_transitioned_beats.add(end_beat_name)
        stype = shot.get("shot_type", "MS").upper()
        subj = shot.get("subject", "room.center")
        cam_name = shot_to_cam_name[shot_id]
        cam_obj, fp_obj, ft_obj = created_cameras[cam_name]
        qa_compound_chars = resolve_compound_char_subject(subj, char_models)
        is_room_subj = (subj == "room.center" or "master" in subj.lower() or subj.upper() == loc_id)
        is_char_subj = (subj in char_models) or bool(qa_compound_chars)
        is_prop_shot = (stype == "INSERT") or (not is_char_subj and not is_room_subj)
        shot_char_postures = shot.get("character_postures") or {}
        cam_move = (shot.get("camera_movement") or "static").strip().lower()

        if shot.get("is_montage"):
            qa_shot_records.append({
                "shot_id": shot_id,
                "beat": beat_name,
                "frame_start": start_frame,
                "frame_end": end_frame,
                "shot_type": stype,
                "subject": subj,
                "camera": cam_name,
                "camera_movement": "static",
                "has_actor_movement": False,
                "is_montage": True,
                "status": "PASS",
                "auto_remediated": False,
                "remediation_notes": [],
                "checks": {
                    "posture_match": True,
                    "zone_match": True,
                    "transition_match": True,
                    "obstacle_match": True,
                    "frustum_match": True,
                    "facing_match": True,
                    "los_match": True,
                },
                "actors": {},
                "prop": None,
                "issues": [],
            })
            continue
        qa_shot_has_on_screen_dlg = _shot_has_on_screen_dialogue(shot)
        qa_prev_beat_name = shots[idx - 1].get("beat", "") if idx > 0 else beat_name

        scene_obj.frame_set(start_frame)
        _safe_view_layer_update()

        issues = []
        auto_remediated = False
        remediation_notes = []

        # 1. Posture, Visibility & Seat Grounding Check
        posture_ok = True
        actor_qa = {}
        active_eyes_start = {}
        qa_arriving_actors = set()
        for cid, variants in char_models.items():
            qa_is_absent_start = is_actor_absent_from_beat(
                cid, beat_name, beat_states_by_id, shot_subj=subj, shot_char_postures=shot_char_postures
            )
            qa_is_absent_end = is_actor_absent_from_beat(
                cid, target_beat_name if is_beat_transition_shot else beat_name, beat_states_by_id, shot_subj=subj
            )
            qa_is_arriving_on_transition = bool(
                is_beat_transition_shot and qa_is_absent_start and not qa_is_absent_end
            )
            if qa_is_absent_start and not qa_is_arriving_on_transition:
                for p_type, vobj in variants.items():
                    if not vobj.hide_render:
                        posture_ok = False
                        issues.append(f"{cid} ({p_type}) is visible on beat '{beat_name}' despite absence from continuity_state")
                continue
            if qa_is_arriving_on_transition:
                qa_arriving_actors.add(cid)
                expected_posture = get_actor_posture_for_beat(cid, target_beat_name, {})
                active_obj = variants.get(expected_posture) or next(iter(variants.values()), None)
                for p_type, vobj in variants.items():
                    if not vobj.hide_render:
                        posture_ok = False
                        issues.append(f"{cid} ({p_type}) is visible at start_frame of beat '{beat_name}' before arriving in '{target_beat_name}'")
                if not is_prop_shot:
                    scene_obj.frame_set(end_frame)
                    _safe_view_layer_update()
                    if not active_obj or active_obj.hide_render:
                        posture_ok = False
                        issues.append(f"{cid} expected visible ({expected_posture}) at end_frame of arrival transition but hide_render=True")
                    elif expected_posture == "sitting":
                        hip_z = active_obj.location.z + float(active_obj.get("hip_z_override", 0.83))
                        if hip_z < 0.32 or hip_z > 0.98:
                            posture_ok = False
                            issues.append(f"{cid} sitting hip_z={round(hip_z, 2)}m outside grounded seat range [0.32, 0.98]")
                        qa_pose_arr = str((shot_resolved_character_poses.get(shot_id) or {}).get(cid) or "").strip().lower()
                        if not qa_pose_arr.startswith("lying_"):
                            eval_z_min, _eval_z_max = measure_evaluated_actor_z_bounds(active_obj)
                            if eval_z_min is not None and eval_z_min < -0.10:
                                posture_ok = False
                                issues.append(f"{cid} sitting mesh sinks below floor (mesh_z_min={round(eval_z_min, 2)}m < -0.10m)")
                    if active_obj:
                        end_loc_arr = active_obj.location.copy()
                        end_torso_yaw_arr = round(math.degrees(active_obj.rotation_euler.z), 1)
                        end_head_off_arr = float(active_obj.get("head_look_yaw_offset_deg", 0.0) or 0.0)
                        end_yaw_arr = round(end_torso_yaw_arr + end_head_off_arr, 1)
                        eye_pt_arr = get_character_eye_loc(active_obj, end_loc_arr, expected_posture)
                        ndc_arr = world_to_camera_view(scene_obj, cam_obj, eye_pt_arr) if (world_to_camera_view and cam_obj) else Vector((0.5, 0.5, 1.0))
                        actor_qa[cid] = {
                            "expected_posture": expected_posture,
                            "actual_object": active_obj.name,
                            "start_loc": [round(v, 2) for v in end_loc_arr],
                            "start_yaw_deg": end_yaw_arr,
                            "start_torso_yaw_deg": end_torso_yaw_arr,
                            "start_ndc": [round(ndc_arr.x, 3), round(ndc_arr.y, 3), round(ndc_arr.z, 3)],
                            "arriving_on_transition": True,
                        }
                    scene_obj.frame_set(start_frame)
                    _safe_view_layer_update()
                continue
            if is_beat_transition_shot:
                expected_posture = get_actor_posture_for_beat(cid, beat_name, shot_char_postures)
            elif is_first_shot_of_beat and idx > 0:
                _qa_ba = beat_actor_map.get((cid.upper(), beat_name)) or first_active_actors.get(cid.upper()) or {}
                _qa_oa = beat_actor_map.get((cid.upper(), qa_prev_beat_name)) or first_active_actors.get(cid.upper()) or {}
                _qa_raw_sz = (_qa_ba.get("start_zone") or "").strip()
                _qa_orig_z = (_qa_oa.get("zone") or "").strip()
                _qa_sz = _qa_raw_sz or _qa_orig_z
                _qa_ez = (_qa_ba.get("zone") or "").strip()
                _qa_ep = get_actor_posture_for_beat(cid, beat_name, {} if _qa_ba.get("posture") else shot_char_postures)
                _qa_direct_jump = bool(
                    _qa_raw_sz and _qa_ez and _qa_raw_sz.lower() == _qa_ez.lower() and _qa_orig_z and _qa_orig_z.lower() != _qa_ez.lower()
                )
                _qa_sz_obj = available_zones.get(_qa_sz) if _qa_sz else None
                _qa_sz_loc = _qa_sz_obj.matrix_world.translation if _qa_sz_obj else None
                _qa_center_chair_walk = bool(
                    _qa_sz_loc is not None
                    and abs(_qa_sz_loc.x) < 0.85
                    and -1.10 <= _qa_sz_loc.y <= 0.10
                    and _qa_ep == "standing"
                    and _qa_sz
                    and _qa_ez
                    and _qa_sz.lower() != _qa_ez.lower()
                )
                if (cid.upper(), beat_name) in qa_posture_risen_beats or _qa_direct_jump or _qa_center_chair_walk:
                    expected_posture = _qa_ep
                else:
                    expected_posture = get_actor_posture_for_beat(cid, qa_prev_beat_name, {})
            else:
                expected_posture = get_actor_posture_for_beat(cid, beat_name, shot_char_postures)
            active_obj = variants.get(expected_posture) or next(iter(variants.values()), None)
            qa_handheld_holder_cid = (
                resolve_handheld_holder_cid(
                    shot, char_models, insert_only_proxy_props, voice_only_chars=voice_only_chars
                )
                if is_prop_shot
                else None
            )
            if is_prop_shot:
                for p_type, vobj in variants.items():
                    if not vobj.hide_render and cid != qa_handheld_holder_cid:
                        posture_ok = False
                        issues.append(f"{cid} ({p_type}) is visible during prop shot {shot_id}")
            else:
                if not active_obj or active_obj.hide_render:
                    posture_ok = False
                    issues.append(f"{cid} expected visible ({expected_posture}) but hide_render=True")
                elif expected_posture == "sitting":
                    hip_z = active_obj.location.z + float(active_obj.get("hip_z_override", 0.83))
                    if hip_z < 0.32 or hip_z > 0.98:
                        posture_ok = False
                        issues.append(f"{cid} sitting hip_z={round(hip_z, 2)}m outside grounded seat range [0.32, 0.98]")
                    qa_pose_s1 = str((shot_resolved_character_poses.get(shot_id) or {}).get(cid) or "").strip().lower()
                    if not qa_pose_s1.startswith("lying_"):
                        eval_z_min, _eval_z_max = measure_evaluated_actor_z_bounds(active_obj)
                        if eval_z_min is not None and eval_z_min < -0.10:
                            posture_ok = False
                            issues.append(f"{cid} sitting mesh sinks below floor (mesh_z_min={round(eval_z_min, 2)}m < -0.10m)")

            if active_obj and not is_prop_shot:
                start_loc = active_obj.location.copy()
                start_torso_yaw = round(math.degrees(active_obj.rotation_euler.z), 1)
                start_head_off = float(active_obj.get("head_look_yaw_offset_deg", 0.0) or 0.0)
                start_yaw = round(start_torso_yaw + start_head_off, 1)
                eye_pt = get_character_eye_loc(active_obj, start_loc, expected_posture)
                active_eyes_start[cid] = eye_pt
                ndc = world_to_camera_view(scene_obj, cam_obj, eye_pt) if (world_to_camera_view and cam_obj) else Vector((0.5, 0.5, 1.0))
                actor_qa[cid] = {
                    "expected_posture": expected_posture,
                    "actual_object": active_obj.name,
                    "start_loc": [round(v, 2) for v in start_loc],
                    "start_yaw_deg": start_yaw,
                    "start_torso_yaw_deg": start_torso_yaw,
                    "start_ndc": [round(ndc.x, 3), round(ndc.y, 3), round(ndc.z, 3)],
                }

        # 2. Continuity Zone, Physical Furniture Collision & Beat Movement Transition Check (evaluated across start_frame..end_frame)
        zone_ok = True
        transition_ok = True
        obstacle_ok = True
        has_actor_movement = bool(qa_arriving_actors and not is_prop_shot)
        scene_obj.frame_set(end_frame)
        _safe_view_layer_update()
        active_eyes_end = {}
        zone_anchor_xy_by_actor = {}

        for cid, variants in char_models.items():
            if is_prop_shot:
                continue
            qa_is_absent_start = is_actor_absent_from_beat(cid, beat_name, beat_states_by_id, shot_subj=subj, shot_char_postures=shot_char_postures)
            qa_is_absent_end = is_actor_absent_from_beat(cid, target_beat_name, beat_states_by_id, shot_subj=subj)
            qa_is_arriving = bool(is_beat_transition_shot and qa_is_absent_start and not qa_is_absent_end)
            if qa_is_absent_start and not qa_is_arriving:
                continue
            if is_beat_transition_shot:
                expected_end_posture = get_actor_posture_for_beat(cid, target_beat_name, {})
                start_posture = expected_end_posture if qa_is_arriving else get_actor_posture_for_beat(cid, beat_name, shot_char_postures)
                b_actor = beat_actor_map.get((cid.upper(), target_beat_name)) or first_active_actors.get(cid.upper()) or {}
                origin_actor = (beat_actor_map.get((cid.upper(), beat_name)) or {}) if qa_is_arriving else (beat_actor_map.get((cid.upper(), beat_name)) or first_active_actors.get(cid.upper()) or {})
                raw_expected_zone = (b_actor.get("zone") or "").strip()
                start_zone = resolve_transition_start_zone(b_actor, origin_actor, raw_expected_zone, is_absent_start=qa_is_arriving)
            elif is_first_shot_of_beat and idx > 0:
                b_actor = beat_actor_map.get((cid.upper(), beat_name)) or first_active_actors.get(cid.upper()) or {}
                origin_actor = beat_actor_map.get((cid.upper(), qa_prev_beat_name)) or first_active_actors.get(cid.upper()) or {}
                expected_end_posture = get_actor_posture_for_beat(cid, beat_name, {} if b_actor.get("posture") else shot_char_postures)
                raw_expected_zone = (b_actor.get("zone") or "").strip()
                raw_sz = (b_actor.get("start_zone") or "").strip()
                orig_z = (origin_actor.get("zone") or "").strip()
                start_zone = raw_sz or orig_z
                is_direct_jump = bool(
                    raw_sz and raw_expected_zone and raw_sz.lower() == raw_expected_zone.lower() and orig_z and orig_z.lower() != raw_expected_zone.lower()
                )
                sz_obj = available_zones.get(start_zone) if start_zone else None
                sz_loc = sz_obj.matrix_world.translation if sz_obj else None
                is_center_chair_walk = bool(
                    sz_loc is not None
                    and abs(sz_loc.x) < 0.85
                    and -1.10 <= sz_loc.y <= 0.10
                    and expected_end_posture == "standing"
                    and start_zone
                    and raw_expected_zone
                    and start_zone.lower() != raw_expected_zone.lower()
                )
                if (cid.upper(), beat_name) in qa_posture_risen_beats or is_direct_jump or is_center_chair_walk:
                    start_posture = expected_end_posture
                else:
                    start_posture = get_actor_posture_for_beat(cid, qa_prev_beat_name, {})
            else:
                start_posture = get_actor_posture_for_beat(cid, beat_name, shot_char_postures)
                expected_end_posture = start_posture
                b_actor = beat_actor_map.get((cid.upper(), beat_name)) or first_active_actors.get(cid.upper()) or {}
                origin_actor = b_actor
                raw_expected_zone = (b_actor.get("zone") or "").strip()
                start_zone = raw_expected_zone

            # Physical Furniture Obstacle Check & Auto-Remediation across all frames (start_frame .. end_frame)
            remediated_frames = []
            unresolved_frames = []
            remediated_obs_names = set()
            shot_pose_id = str((shot_resolved_character_poses.get(shot_id) or {}).get(cid) or "").strip().lower()
            for f_sample in range(start_frame, end_frame + 1):
                scene_obj.frame_set(f_sample)
                _safe_view_layer_update()
                vis_pair = next(((p_t, vo) for p_t, vo in variants.items() if not vo.hide_render), None)
                if vis_pair is None:
                    continue
                vis_posture, vis_obj = vis_pair
                frame_obstacles = get_active_obstacle_boxes(furniture_obstacles)
                if shot_pose_id.startswith("lying_") and vis_obj.location.z >= 0.20:
                    frame_obstacles = [
                        obs for obs in frame_obstacles
                        if not (set(_tokenize_object_name(obs.get("name") or "")) & _LYING_FURNITURE_TOKENS)
                    ]
                hits = find_furniture_collisions(
                    vis_obj.location.x,
                    vis_obj.location.y,
                    frame_obstacles,
                    posture=vis_posture,
                )
                if hits:
                    for h in hits:
                        remediated_obs_names.add(h["name"])
                    safe_pos = resolve_collision_free_pos(
                        vis_obj.location,
                        frame_obstacles,
                        posture=vis_posture,
                        room_bounds=room_bounds,
                    )
                    vis_obj.location = safe_pos
                    vis_obj.keyframe_insert(data_path="location", frame=f_sample)
                    _safe_view_layer_update()
                    remaining_hits = find_furniture_collisions(
                        vis_obj.location.x,
                        vis_obj.location.y,
                        frame_obstacles,
                        posture=vis_posture,
                    )
                    if remaining_hits:
                        unresolved_frames.append(f_sample)
                    else:
                        remediated_frames.append(f_sample)

            if remediated_frames:
                auto_remediated = True
                any_remediated = True
                obs_label = ", ".join(sorted(remediated_obs_names)[:3])
                remediation_notes.append(
                    f"Pushed {cid} out of furniture obstacle ({obs_label}) on frames {remediated_frames}"
                )
                scene_obj.frame_set(start_frame)
                _safe_view_layer_update()
                s_vis_pair = next(((p_t, vo) for p_t, vo in variants.items() if not vo.hide_render), None)
                if s_vis_pair and cid in actor_qa:
                    s_obj = s_vis_pair[1]
                    actor_qa[cid]["start_loc"] = [round(v, 2) for v in s_obj.location]
                    active_eyes_start[cid] = get_character_eye_loc(s_obj, s_obj.location.copy(), s_vis_pair[0])

            if unresolved_frames:
                obstacle_ok = False
                transition_ok = False
                obs_label = ", ".join(sorted(remediated_obs_names)[:3])
                issues.append(
                    f"{cid} collides with furniture obstacle ({obs_label}) on frames {unresolved_frames}"
                )

            scene_obj.frame_set(end_frame)
            _safe_view_layer_update()

            active_obj = variants.get(expected_end_posture) or next(iter(variants.values()), None)
            if not active_obj:
                continue
            end_loc = active_obj.location.copy()
            active_eyes_end[cid] = get_character_eye_loc(active_obj, end_loc, expected_end_posture)
            is_actor_compound_split = (
                qa_has_compound_posture_zone_split
                and start_posture != expected_end_posture
                and bool(start_zone)
                and bool(raw_expected_zone)
                and start_zone.lower() != raw_expected_zone.lower()
            )
            expected_zone = (
                (origin_actor.get("zone") or start_zone).strip()
                if qa_has_compound_posture_zone_split
                else raw_expected_zone
            )

            if cid in actor_qa:
                actor_qa[cid]["end_loc"] = [round(v, 2) for v in end_loc]
                actor_qa[cid]["expected_zone"] = expected_zone
                actor_qa[cid]["expected_end_posture"] = expected_end_posture
                scene_obj.frame_set(start_frame + 5)
                _safe_view_layer_update()
                mid_vis_pair = next(((p_t, vo) for p_t, vo in variants.items() if not vo.hide_render), (expected_end_posture, active_obj))
                actor_qa[cid]["mid_posture"] = mid_vis_pair[0]
                actor_qa[cid]["mid_loc"] = [round(v, 2) for v in mid_vis_pair[1].location]
                scene_obj.frame_set(end_frame)
                _safe_view_layer_update()

            if expected_zone and expected_zone.strip().lower() not in ("unknown", "none", "null"):
                z_obj = available_zones.get(expected_zone)
                z_loc = z_obj.matrix_world.translation.copy() if z_obj else find_prop_or_empty_loc(expected_zone, prefer_zone=True)
                if z_loc is not None:
                    # In a shared seated zone the expected spot is the character's own chair, not the zone anchor
                    own_seat_qa = get_shared_zone_seat(expected_zone, z_loc, cid.upper())
                    if own_seat_qa is not None:
                        z_loc = Vector((own_seat_qa[0], own_seat_qa[1], z_loc.z))
                    elif expected_end_posture == "sitting":
                        own_bench_qa = get_shared_bench_seat(expected_zone, z_loc, cid.upper(), zone_obj=z_obj)
                        if own_bench_qa is not None:
                            z_loc = Vector((own_bench_qa[0], own_bench_qa[1], z_loc.z))
                    zone_anchor_xy_by_actor[cid] = (z_loc.x, z_loc.y)
                    dist_to_zone = Vector((end_loc.x - z_loc.x, end_loc.y - z_loc.y, 0.0)).length
                    if dist_to_zone > 1.35:
                        zone_ok = False
                        issues.append(f"{cid} end_loc XY is {round(dist_to_zone, 2)}m away from expected zone '{expected_zone}'")

            is_expected_walk = (
                not is_actor_compound_split and
                (not qa_shot_has_on_screen_dlg or (is_first_shot_of_beat and idx > 0)) and
                (is_beat_transition_shot or (is_first_shot_of_beat and idx > 0)) and
                bool(start_zone) and
                bool(raw_expected_zone) and
                (start_zone.lower() != raw_expected_zone.lower() or start_posture != expected_end_posture)
            )
            if is_actor_compound_split and cid in actor_qa:
                has_actor_movement = True
            elif is_expected_walk and cid in actor_qa:
                s_loc = actor_qa[cid]["start_loc"]
                walk_dist = math.hypot(end_loc.x - s_loc[0], end_loc.y - s_loc[1])
                actor_qa[cid]["walk_transition_m"] = round(walk_dist, 2)
                if walk_dist >= 0.20:
                    has_actor_movement = True
                else:
                    transition_ok = False
                    issues.append(f"{cid} expected walk transition {start_zone}->{raw_expected_zone} on {shot_id} but moved only {round(walk_dist, 2)}m")

        # Actor-vs-actor overlap relaxation across all frames (start_frame .. end_frame)
        if not is_prop_shot and not is_montage_shot and len(char_models) > 1:
            overlap_remediated_frames = []
            overlap_remediated_cids = set()
            base_obs_ov = get_active_obstacle_boxes(furniture_obstacles)
            for f_ov in range(start_frame, end_frame + 1):
                scene_obj.frame_set(f_ov)
                _safe_view_layer_update()
                frame_moved = False
                for _pass in range(3):
                    vis_ov = []
                    for c_ov, v_ov in char_models.items():
                        vp_ov = next(((p_t, vo) for p_t, vo in v_ov.items() if not vo.hide_render), None)
                        if vp_ov is not None:
                            vis_ov.append((c_ov, vp_ov[0], vp_ov[1]))
                    pair_fixed = False
                    for i_a in range(len(vis_ov)):
                        c_a, p_a, o_a = vis_ov[i_a]
                        for i_b in range(i_a + 1, len(vis_ov)):
                            c_b, p_b, o_b = vis_ov[i_b]
                            d_ab = math.hypot(o_a.location.x - o_b.location.x, o_a.location.y - o_b.location.y)
                            if d_ab >= 0.50:
                                continue
                            if p_a == "standing" and p_b != "standing":
                                move_order = ((c_a, p_a, o_a), (c_b, p_b, o_b))
                            elif p_b == "standing" and p_a != "standing":
                                move_order = ((c_b, p_b, o_b), (c_a, p_a, o_a))
                            else:
                                move_order = ((c_b, p_b, o_b), (c_a, p_a, o_a))
                            for m_cid, m_posture, m_obj in move_order:
                                other_xys = [(ox.location.x, ox.location.y) for oc, _, ox in vis_ov if oc != m_cid]
                                m_pose_id = str((shot_resolved_character_poses.get(shot_id) or {}).get(m_cid) or "").strip().lower()
                                m_obs = base_obs_ov
                                if m_pose_id.startswith("lying_") and m_obj.location.z >= 0.20:
                                    m_obs = [
                                        obs for obs in base_obs_ov
                                        if not (set(_tokenize_object_name(obs.get("name") or "")) & _LYING_FURNITURE_TOKENS)
                                    ]
                                m_anchor = zone_anchor_xy_by_actor.get(m_cid) if f_ov == end_frame else (m_obj.location.x, m_obj.location.y)
                                safe_xy = resolve_actor_overlap_xy(
                                    (m_obj.location.x, m_obj.location.y),
                                    other_xys,
                                    m_anchor,
                                    m_obs,
                                    posture=m_posture,
                                    room_bounds=room_bounds,
                                )
                                if safe_xy is not None and math.hypot(safe_xy[0] - m_obj.location.x, safe_xy[1] - m_obj.location.y) > 1e-4:
                                    m_obj.location.x = safe_xy[0]
                                    m_obj.location.y = safe_xy[1]
                                    m_obj.keyframe_insert(data_path="location", frame=f_ov)
                                    _safe_view_layer_update()
                                    overlap_remediated_cids.add(m_cid)
                                    frame_moved = True
                                    pair_fixed = True
                                    break
                            if pair_fixed:
                                break
                        if pair_fixed:
                            break
                    if not pair_fixed:
                        break
                if frame_moved:
                    overlap_remediated_frames.append(f_ov)
            if overlap_remediated_cids:
                auto_remediated = True
                any_remediated = True
                remediation_notes.append(
                    f"Separated overlapping actors ({sorted(overlap_remediated_cids)}) on frames {overlap_remediated_frames}"
                )
                mid_f_ov = start_frame + 5
                for sync_label, sync_f in (("start", start_frame), ("mid", mid_f_ov), ("end", end_frame)):
                    if not (start_frame <= sync_f <= end_frame):
                        continue
                    scene_obj.frame_set(sync_f)
                    _safe_view_layer_update()
                    for m_cid in overlap_remediated_cids:
                        m_vars = char_models.get(m_cid) or {}
                        m_vis = next(((p_t, vo) for p_t, vo in m_vars.items() if not vo.hide_render), None)
                        if m_vis is None:
                            continue
                        m_posture, m_obj = m_vis
                        m_loc = m_obj.location.copy()
                        if m_cid in actor_qa:
                            actor_qa[m_cid][f"{sync_label}_loc"] = [round(v, 2) for v in m_loc]
                        if sync_label == "start":
                            active_eyes_start[m_cid] = get_character_eye_loc(m_obj, m_loc, m_posture)
                        elif sync_label == "end":
                            active_eyes_end[m_cid] = get_character_eye_loc(m_obj, m_loc, m_posture)

        # Return to start_frame to evaluate camera frustum & facing
        scene_obj.frame_set(start_frame)
        _safe_view_layer_update()

        frustum_ok = True
        facing_ok = True
        los_ok = True
        prop_qa = None

        # 3.0 Foreground Camera Obstruction / Full Line-of-Sight Raycast Check (for non-prop shots)
        if cam_obj and not is_prop_shot:
            try:
                depsgraph = bpy.context.evaluated_depsgraph_get()
                ft_pt = ft_obj.location.copy() if ft_obj else scene_center
                vis_start_eyes_30 = [
                    pt for c, pt in active_eyes_start.items()
                    if not _is_offscreen_actor_in_beat(c, beat_name, subj)
                ] or list(active_eyes_start.values())
                vis_end_eyes_30 = [
                    pt for c, pt in active_eyes_end.items()
                    if not _is_offscreen_actor_in_beat(c, target_beat_name, subj)
                ] or list(active_eyes_end.values())
                vis_mid_eyes_30 = []
                if has_actor_movement and start_frame + 5 < end_frame:
                    scene_obj.frame_set(start_frame + 5)
                    _safe_view_layer_update()
                    for cid_m30, var_m30 in char_models.items():
                        if _is_offscreen_actor_in_beat(cid_m30, target_beat_name, subj):
                            continue
                        vis_m_pair = next(((p_t, vo) for p_t, vo in var_m30.items() if not vo.hide_render), None)
                        if vis_m_pair is not None:
                            vis_mid_eyes_30.append(
                                get_character_eye_loc(vis_m_pair[1], vis_m_pair[1].location.copy(), vis_m_pair[0])
                            )
                    scene_obj.frame_set(start_frame)
                    _safe_view_layer_update()
                is_multi_30 = (stype in ("WS", "WIDE", "MWS", "2S", "OTS") or is_room_subj)

                obstructed_by = find_camera_to_target_obstruction(
                    scene_obj,
                    depsgraph,
                    cam_obj.location,
                    vis_start_eyes_30,
                    check_chest=True,
                )
                if obstructed_by is None:
                    cam_fwd = (ft_pt - cam_obj.location).normalized() if (ft_pt - cam_obj.location).length > 0.05 else Vector((0, 1, 0))
                    for probe_dir in (cam_fwd, (cam_fwd - Vector((0.0, 0.0, 0.22))).normalized()):
                        ray_start = (
                            cam_obj.location - probe_dir * 0.12
                            if abs(cam_obj.location.x) > 2.15
                            else cam_obj.location + probe_dir * 0.05
                        )
                        hit, hit_loc, _norm, _idx, hit_obj, _mat = scene_obj.ray_cast(
                            depsgraph, ray_start, probe_dir, distance=0.45
                        )
                        if hit and hit_obj and not hit_obj.name.startswith("Char_") and "Human" not in hit_obj.name and not hit_obj.get("is_action_zone"):
                            obstructed_by = (hit_obj.name, round((hit_loc - cam_obj.location).length, 2))
                            break

                if obstructed_by is not None:
                    primary_cid_30 = subj if subj in active_eyes_start else next(iter(active_eyes_start.keys()), None)
                    primary_eye_30 = active_eyes_start.get(primary_cid_30) or (vis_start_eyes_30[0] if vis_start_eyes_30 else ft_pt)
                    p_yaw_30 = actor_qa.get(primary_cid_30, {}).get("start_yaw_deg", 0.0) if primary_cid_30 else 0.0
                    p_rad_30 = math.radians(p_yaw_30)
                    p_fwd_30 = Vector((-math.sin(p_rad_30), math.cos(p_rad_30), 0.0))
                    max_talk_30 = 2.0 if (_shot_has_on_screen_dialogue(shot) and not has_actor_movement) else None
                    frame_groups_30 = None
                    if is_multi_30 and has_actor_movement and vis_start_eyes_30 and vis_end_eyes_30:
                        mid_grp_30 = vis_mid_eyes_30 or [(a + b) * 0.5 for a, b in zip(vis_start_eyes_30, vis_end_eyes_30)]
                        frame_groups_30 = [vis_start_eyes_30, mid_grp_30, vis_end_eyes_30]

                    solved_30 = find_unobstructed_camera_pose(
                        scene_obj,
                        depsgraph,
                        vis_start_eyes_30,
                        primary_eye_30,
                        p_fwd_30,
                        stype=stype,
                        cam_z=cam_obj.location.z,
                        lens_mm=cam_obj.data.lens,
                        room_bounds=room_bounds,
                        active_obstacles=get_active_obstacle_boxes(furniture_obstacles),
                        is_multi_target=is_multi_30,
                        max_talking_dist_m=max_talk_30,
                        frame_eye_groups=frame_groups_30,
                    )
                    if solved_30 is not None:
                        shifted_cam, new_ft_30, new_lens_30 = solved_30
                    else:
                        shifted_cam = Vector((
                            max(max(rx_min, -1.85), min(min(rx_max, 1.85), cam_obj.location.x * 0.45)),
                            max(ry_min, min(ry_max, cam_obj.location.y)),
                            cam_obj.location.z,
                        ))
                        new_ft_30 = ft_pt
                        new_lens_30 = cam_obj.data.lens
                        if is_multi_30:
                            all_target_eyes = list(vis_start_eyes_30) + (list(vis_end_eyes_30) if has_actor_movement else [])
                            shifted_cam, new_ft_30, new_lens_30 = fit_camera_to_targets(
                                shifted_cam, new_ft_30, all_target_eyes, cam_obj.data.lens, allow_backup=False, room_bounds=room_bounds
                            )

                    cam_obj.data.lens = new_lens_30
                    cam_obj.location = shifted_cam
                    start_ft_30 = (
                        (sum(vis_start_eyes_30, Vector((0.0, 0.0, 0.0))) / len(vis_start_eyes_30) - Vector((0.0, 0.0, 0.16)))
                        if (is_multi_30 and has_actor_movement and vis_start_eyes_30)
                        else new_ft_30
                    )
                    look_at(cam_obj, start_ft_30)
                    prev_rot_30 = [cam_obj.rotation_euler[0], cam_obj.rotation_euler[1], cam_obj.rotation_euler[2]]
                    cam_obj.keyframe_insert(data_path="location", frame=start_frame)
                    cam_obj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                    cam_obj.data.keyframe_insert(data_path="lens", frame=start_frame)
                    if ft_obj:
                        ft_obj.location = start_ft_30
                        ft_obj.keyframe_insert(data_path="location", frame=start_frame)

                    mid_cent_30 = (
                        (sum(vis_mid_eyes_30, Vector((0.0, 0.0, 0.0))) / len(vis_mid_eyes_30) - Vector((0.0, 0.0, 0.16)))
                        if (is_multi_30 and has_actor_movement and vis_mid_eyes_30)
                        else None
                    )
                    end_cent_30 = (
                        (sum(vis_end_eyes_30, Vector((0.0, 0.0, 0.0))) / len(vis_end_eyes_30) - Vector((0.0, 0.0, 0.16)))
                        if (is_multi_30 and has_actor_movement and vis_end_eyes_30)
                        else start_ft_30
                    )
                    mid_subj_ft_30 = None
                    end_subj_ft_30 = None
                    if not is_multi_30 and has_actor_movement and primary_cid_30:
                        base_z_drop_30 = 0.05 if stype in ("CU", "ECU") else (0.12 if stype == "MCU" else 0.24)
                        mid_subj_eye_30 = None
                        if start_frame + 5 < end_frame:
                            scene_obj.frame_set(start_frame + 5)
                            _safe_view_layer_update()
                            mid_p_30 = next(
                                ((p_t, vo) for p_t, vo in char_models.get(primary_cid_30, {}).items() if not vo.hide_render),
                                None,
                            )
                            if mid_p_30 is not None:
                                mid_subj_eye_30 = get_character_eye_loc(
                                    mid_p_30[1], mid_p_30[1].location.copy(), mid_p_30[0]
                                )
                            scene_obj.frame_set(start_frame)
                            _safe_view_layer_update()
                        end_subj_eye_30 = active_eyes_end.get(primary_cid_30)
                        if mid_subj_eye_30 is not None:
                            mid_drop_30 = compute_safe_headroom_z_drop(
                                base_z_drop_30, (shifted_cam - mid_subj_eye_30).length, new_lens_30
                            )
                            mid_subj_ft_30 = mid_subj_eye_30 - Vector((0.0, 0.0, mid_drop_30))
                        if end_subj_eye_30 is not None:
                            end_drop_30 = compute_safe_headroom_z_drop(
                                base_z_drop_30, (shifted_cam - end_subj_eye_30).length, new_lens_30
                            )
                            end_subj_ft_30 = end_subj_eye_30 - Vector((0.0, 0.0, end_drop_30))
                    for extra_f in sorted({start_frame + 5, end_frame} if (cam_move != "static" or has_actor_movement) else {end_frame}):
                        if not (start_frame < extra_f <= end_frame):
                            continue
                        if is_multi_30 and has_actor_movement and vis_end_eyes_30:
                            if extra_f == start_frame + 5 and mid_cent_30 is not None:
                                extra_ft_30 = mid_cent_30
                            elif extra_f == end_frame:
                                extra_ft_30 = end_cent_30
                            else:
                                frac_30 = (extra_f - start_frame) / max(1, end_frame - start_frame)
                                extra_ft_30 = start_ft_30.lerp(end_cent_30, frac_30)
                        elif not is_multi_30 and has_actor_movement and end_subj_ft_30 is not None:
                            if extra_f == start_frame + 5 and mid_subj_ft_30 is not None:
                                extra_ft_30 = mid_subj_ft_30
                            elif extra_f == end_frame:
                                extra_ft_30 = end_subj_ft_30
                            else:
                                frac_30 = (extra_f - start_frame) / max(1, end_frame - start_frame)
                                extra_ft_30 = start_ft_30.lerp(end_subj_ft_30, frac_30)
                        else:
                            extra_ft_30 = start_ft_30
                        cam_obj.location = shifted_cam
                        look_at(cam_obj, extra_ft_30)
                        unw_30 = _unwrap_euler_rad(
                            prev_rot_30,
                            [cam_obj.rotation_euler[0], cam_obj.rotation_euler[1], cam_obj.rotation_euler[2]],
                        )
                        cam_obj.rotation_euler = tuple(unw_30)
                        prev_rot_30 = unw_30
                        cam_obj.keyframe_insert(data_path="location", frame=extra_f)
                        cam_obj.keyframe_insert(data_path="rotation_euler", frame=extra_f)
                        cam_obj.data.keyframe_insert(data_path="lens", frame=extra_f)
                        if ft_obj:
                            ft_obj.location = extra_ft_30
                            ft_obj.keyframe_insert(data_path="location", frame=extra_f)

                    scene_obj.frame_set(start_frame)
                    _safe_view_layer_update()
                    auto_remediated = True
                    any_remediated = True
                    remediation_notes.append(f"Shifted camera away from foreground obstruction '{obstructed_by[0]}' ({obstructed_by[1]}m)")
            except Exception as e:
                print(f"  ⚠️ Raycast LOS check warning on {shot_id}: {e}")

        if cam_obj and world_to_camera_view:
            # 3A. Multi-Character / Establishing Shots (WS, WIDE, MWS, 2S, OTS, or room.center)
            if (stype in ("WS", "WIDE", "MWS", "2S", "OTS") or is_room_subj) and not is_prop_shot:
                def _targets_inside_ndc(c_loc, f_loc, l_mm, targets, margin=0.04):
                    return all(
                        margin <= p_ndc[0] <= (1.0 - margin)
                        and margin <= p_ndc[1] <= (1.0 - margin)
                        and p_ndc[2] > 0.35
                        for pt in targets
                        for p_ndc in (_project_pinhole_ndc((c_loc.x, c_loc.y, c_loc.z), (f_loc.x, f_loc.y, f_loc.z), (pt.x, pt.y, pt.z), l_mm),)
                    )

                out_of_frame_chars = []
                for cid, eye_pt in active_eyes_start.items():
                    if _is_offscreen_actor_in_beat(cid, beat_name, subj):
                        continue
                    ndc = world_to_camera_view(scene_obj, cam_obj, eye_pt)
                    if cid in actor_qa:
                        actor_qa[cid]["start_ndc"] = [round(ndc.x, 3), round(ndc.y, 3), round(ndc.z, 3)]
                    if ndc.z <= 0.1 or ndc.x < 0.04 or ndc.x > 0.96 or ndc.y < 0.04 or ndc.y > 0.96:
                        out_of_frame_chars.append(cid)

                dlg_3a = shot.get("dialogue") or {}
                spk_3a_u = str(dlg_3a.get("speaker") or dlg_3a.get("speaker_id") or "").strip().upper()
                spk_3a_cid = next((c for c in active_eyes_start.keys() if c.upper() == spk_3a_u), None)
                talk_pair_violation = (
                    _shot_has_on_screen_dialogue(shot)
                    and spk_3a_cid is not None
                    and (
                        (cam_obj.location - active_eyes_start[spk_3a_cid]).length > 2.02
                        or cam_obj.data.lens < 50.0
                    )
                )
                if out_of_frame_chars or talk_pair_violation:
                    # Auto-remediate: for talking 2S/OTS, preserve >=50mm & <=2.0m via solve_close_dialogue_pair_framing
                    remediated_target_cids_3a = None
                    upgraded_to_mcu_3a = False
                    all_target_eyes = [
                        pt for c, pt in active_eyes_start.items()
                        if not _is_offscreen_actor_in_beat(c, beat_name, subj)
                    ] or list(active_eyes_start.values())
                    if has_actor_movement and active_eyes_end:
                        all_target_eyes.extend(
                            pt for c, pt in active_eyes_end.items()
                            if not _is_offscreen_actor_in_beat(c, target_beat_name, subj)
                        )
                    solved_3a = None
                    other_cids_3a = []
                    if _shot_has_on_screen_dialogue(shot) and stype in ("2S", "OTS") and spk_3a_cid is not None:
                        spk_pt_3a = active_eyes_start[spk_3a_cid]
                        other_cids_3a = [
                            c for c in active_eyes_start.keys()
                            if c != spk_3a_cid and not _is_offscreen_actor_in_beat(c, beat_name, subj)
                        ]
                        part_3a_cid = other_cids_3a[0] if other_cids_3a else None
                        part_pt_3a = active_eyes_start[part_3a_cid] if part_3a_cid is not None else None
                        solved_3a = solve_close_dialogue_pair_framing(
                            stype,
                            (spk_pt_3a.x, spk_pt_3a.y, spk_pt_3a.z),
                            (part_pt_3a.x, part_pt_3a.y, part_pt_3a.z) if part_pt_3a is not None else None,
                            room_bounds=room_bounds,
                            requested_lens=max(50.0, float(cam_obj.data.lens or 50.0)),
                            max_speaker_dist_m=2.0,
                            min_lens_mm=50.0,
                            vertical_angle=shot.get("angle"),
                        )
                    if solved_3a is not None:
                        new_cam_loc = Vector(solved_3a[0])
                        new_ft_loc = Vector(solved_3a[1])
                        new_lens = float(solved_3a[2])
                        part_3a_cid = other_cids_3a[0] if other_cids_3a else None
                        remediated_target_cids_3a = {spk_3a_cid, part_3a_cid} if part_3a_cid is not None else {spk_3a_cid}
                    elif _shot_has_on_screen_dialogue(shot) and spk_3a_cid is not None:
                        spk_pt_3a = active_eyes_start[spk_3a_cid]
                        other_pts_3a = [
                            pt for c, pt in active_eyes_start.items()
                            if c != spk_3a_cid and not _is_offscreen_actor_in_beat(c, beat_name, subj)
                        ]
                        new_cam_loc, new_ft_loc, new_lens = compute_cinematic_framing(
                            "MCU",
                            spk_pt_3a,
                            other_pts_3a[0] if other_pts_3a else scene_center,
                            scene_center,
                            max(50.0, float(cam_obj.data.lens or 50.0)),
                            subject_yaw=actor_qa.get(spk_3a_cid, {}).get("start_yaw_deg", 0.0),
                            subject_torso_yaw=actor_qa.get(spk_3a_cid, {}).get("start_torso_yaw_deg", 0.0),
                            room_bounds=room_bounds,
                            vertical_angle=shot.get("angle"),
                            shot_index=idx,
                        )
                        remediated_target_cids_3a = {spk_3a_cid}
                        upgraded_to_mcu_3a = True
                        out_of_frame_chars = []
                    else:
                        new_cam_loc, new_ft_loc, new_lens = fit_camera_to_targets(
                            cam_obj.location.copy(),
                            ft_obj.location.copy() if ft_obj else scene_center,
                            all_target_eyes,
                            min(cam_obj.data.lens, 28.0),
                            room_bounds=room_bounds,
                        )
                        depsgraph_3a = bpy.context.evaluated_depsgraph_get()
                        if (
                            find_camera_to_target_obstruction(scene_obj, depsgraph_3a, new_cam_loc, all_target_eyes, check_chest=True) is not None
                            or not _targets_inside_ndc(new_cam_loc, new_ft_loc, new_lens, all_target_eyes)
                        ):
                            found_clear_3a = False
                            retry_cam, retry_ft, retry_lens = fit_camera_to_targets(
                                cam_obj.location.copy(),
                                ft_obj.location.copy() if ft_obj else scene_center,
                                all_target_eyes,
                                min(cam_obj.data.lens, 28.0),
                                allow_backup=False,
                                room_bounds=room_bounds,
                            )
                            if (
                                _targets_inside_ndc(retry_cam, retry_ft, retry_lens, all_target_eyes)
                                and find_camera_to_target_obstruction(scene_obj, depsgraph_3a, retry_cam, all_target_eyes, check_chest=True) is None
                            ):
                                new_cam_loc, new_ft_loc, new_lens = retry_cam, retry_ft, retry_lens
                                found_clear_3a = True
                            if not found_clear_3a and room_bounds:
                                min_rx_3a, max_rx_3a, min_ry_3a, max_ry_3a = room_bounds
                                pad_x_3a = min(0.25, max(0.05, (max_rx_3a - min_rx_3a) * 0.04))
                                pad_y_3a = min(0.25, max(0.05, (max_ry_3a - min_ry_3a) * 0.04))
                                mid_rx_3a = 0.5 * (min_rx_3a + max_rx_3a)
                                mid_ry_3a = 0.5 * (min_ry_3a + max_ry_3a)
                                fallback_in_frustum_3a = None
                                for cc_3a in (
                                    Vector((min_rx_3a + pad_x_3a, min_ry_3a + pad_y_3a, new_cam_loc.z)),
                                    Vector((max_rx_3a - pad_x_3a, min_ry_3a + pad_y_3a, new_cam_loc.z)),
                                    Vector((min_rx_3a + pad_x_3a, max_ry_3a - pad_y_3a, new_cam_loc.z)),
                                    Vector((max_rx_3a - pad_x_3a, max_ry_3a - pad_y_3a, new_cam_loc.z)),
                                    Vector((mid_rx_3a, min_ry_3a + pad_y_3a, new_cam_loc.z)),
                                    Vector((mid_rx_3a, max_ry_3a - pad_y_3a, new_cam_loc.z)),
                                    Vector((min_rx_3a + pad_x_3a, mid_ry_3a, new_cam_loc.z)),
                                    Vector((max_rx_3a - pad_x_3a, mid_ry_3a, new_cam_loc.z)),
                                ):
                                    c_cam, c_ft, c_lens = fit_camera_to_targets(
                                        cc_3a,
                                        ft_obj.location.copy() if ft_obj else scene_center,
                                        all_target_eyes,
                                        min(cam_obj.data.lens, 28.0),
                                        allow_backup=False,
                                        room_bounds=room_bounds,
                                    )
                                    c_inside = _targets_inside_ndc(c_cam, c_ft, c_lens, all_target_eyes, margin=0.06)
                                    if c_inside:
                                        if find_camera_to_target_obstruction(scene_obj, depsgraph_3a, c_cam, all_target_eyes, check_chest=True) is None:
                                            new_cam_loc, new_ft_loc, new_lens = c_cam, c_ft, c_lens
                                            found_clear_3a = True
                                            break
                                        if fallback_in_frustum_3a is None:
                                            fallback_in_frustum_3a = (c_cam, c_ft, c_lens)
                                if not found_clear_3a and fallback_in_frustum_3a is not None:
                                    new_cam_loc, new_ft_loc, new_lens = fallback_in_frustum_3a
                                    found_clear_3a = True
                            if not found_clear_3a:
                                p_cid_3a = subj if subj in active_eyes_start else next(iter(active_eyes_start.keys()), None)
                                p_eye_3a = active_eyes_start.get(p_cid_3a) or all_target_eyes[0]
                                p_yaw_3a = actor_qa.get(p_cid_3a, {}).get("start_yaw_deg", 0.0) if p_cid_3a else 0.0
                                p_rad_3a = math.radians(p_yaw_3a)
                                p_fwd_3a = Vector((-math.sin(p_rad_3a), math.cos(p_rad_3a), 0.0))
                                solved_3a_los = find_unobstructed_camera_pose(
                                    scene_obj,
                                    depsgraph_3a,
                                    all_target_eyes,
                                    p_eye_3a,
                                    p_fwd_3a,
                                    stype=stype,
                                    cam_z=cam_obj.location.z,
                                    lens_mm=min(cam_obj.data.lens, 28.0),
                                    room_bounds=room_bounds,
                                    active_obstacles=get_active_obstacle_boxes(furniture_obstacles),
                                    is_multi_target=True,
                                )
                                if solved_3a_los is not None:
                                    new_cam_loc, new_ft_loc, new_lens = solved_3a_los
                    ref_eye_3a = active_eyes_start.get(subj) or (all_target_eyes[0] if all_target_eyes else None)
                    if ref_eye_3a is not None:
                        new_cam_loc, new_ft_loc, new_lens = _avoid_monitor_backface_on_char_shot(
                            stype, ref_eye_3a, new_cam_loc, new_ft_loc, new_lens
                        )
                    cam_obj.location = new_cam_loc
                    cam_obj.data.lens = new_lens
                    look_at(cam_obj, new_ft_loc)
                    cam_obj.keyframe_insert(data_path="location", frame=start_frame)
                    cam_obj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                    cam_obj.data.keyframe_insert(data_path="lens", frame=start_frame)
                    if ft_obj:
                        ft_obj.location = new_ft_loc
                        ft_obj.keyframe_insert(data_path="location", frame=start_frame)
                    if cam_move == "static" and not has_actor_movement:
                        cam_obj.keyframe_insert(data_path="location", frame=end_frame)
                        cam_obj.keyframe_insert(data_path="rotation_euler", frame=end_frame)
                        cam_obj.data.keyframe_insert(data_path="lens", frame=end_frame)
                        if ft_obj:
                            ft_obj.keyframe_insert(data_path="location", frame=end_frame)
                    else:
                        prev_rot_3a = [
                            cam_obj.rotation_euler[0],
                            cam_obj.rotation_euler[1],
                            cam_obj.rotation_euler[2],
                        ]
                        for extra_f in sorted({start_frame + 5, end_frame}):
                            if not (start_frame < extra_f <= end_frame):
                                continue
                            scene_obj.frame_set(extra_f)
                            _safe_view_layer_update()
                            if ft_obj:
                                extra_ft_3a = ft_obj.location.copy()
                            else:
                                active_pts_3a = []
                                for _cid_3a, _vars_3a in char_models.items():
                                    if _is_offscreen_actor_in_beat(_cid_3a, target_beat_name, subj):
                                        continue
                                    _vp_3a = next(
                                        ((p_t, vo) for p_t, vo in _vars_3a.items() if not vo.hide_render),
                                        None,
                                    )
                                    if _vp_3a is not None:
                                        active_pts_3a.append(
                                            get_character_eye_loc(_vp_3a[1], _vp_3a[1].location.copy(), _vp_3a[0])
                                        )
                                extra_ft_3a = (
                                    (sum(active_pts_3a, Vector((0.0, 0.0, 0.0))) / len(active_pts_3a))
                                    if active_pts_3a
                                    else new_ft_loc
                                )
                            cam_obj.location = new_cam_loc
                            cam_obj.data.lens = new_lens
                            look_at(cam_obj, extra_ft_3a)
                            unw_3a = _unwrap_euler_rad(
                                prev_rot_3a,
                                [cam_obj.rotation_euler[0], cam_obj.rotation_euler[1], cam_obj.rotation_euler[2]],
                            )
                            cam_obj.rotation_euler = tuple(unw_3a)
                            prev_rot_3a = unw_3a
                            cam_obj.keyframe_insert(data_path="location", frame=extra_f)
                            cam_obj.keyframe_insert(data_path="rotation_euler", frame=extra_f)
                            cam_obj.data.keyframe_insert(data_path="lens", frame=extra_f)
                        scene_obj.frame_set(start_frame)
                        _safe_view_layer_update()
                    _safe_view_layer_update()
                    auto_remediated = True
                    any_remediated = True
                    if upgraded_to_mcu_3a and not out_of_frame_chars:
                        remediation_notes.append(f"Auto-upgraded talking {stype} to MCU on {spk_3a_cid} (lens={new_lens}mm)")
                    else:
                        remediation_notes.append(f"Auto-fitted camera to include {out_of_frame_chars} (lens={new_lens}mm)")

                    # Re-verify NDC after auto-remediation
                    for cid, eye_pt in active_eyes_start.items():
                        if _is_offscreen_actor_in_beat(cid, beat_name, subj):
                            continue
                        if remediated_target_cids_3a is not None and cid not in remediated_target_cids_3a:
                            continue
                        ndc = world_to_camera_view(scene_obj, cam_obj, eye_pt)
                        if cid in actor_qa:
                            actor_qa[cid]["start_ndc"] = [round(ndc.x, 3), round(ndc.y, 3), round(ndc.z, 3)]
                        if ndc.z <= 0.1 or ndc.x < 0.02 or ndc.x > 0.98 or ndc.y < 0.02 or ndc.y > 0.98:
                            frustum_ok = False
                            issues.append(f"{cid} still outside frustum on {stype} shot after auto-fit: ndc={[round(ndc.x, 2), round(ndc.y, 2)]}")

                if has_actor_movement and (stype in ("WS", "WIDE", "EWS", "MWS") or is_room_subj):
                    def _scan_mid_end_frustum():
                        out_hits = []
                        for check_label, check_frame in (("mid", start_frame + 5), ("end", end_frame)):
                            scene_obj.frame_set(check_frame)
                            _safe_view_layer_update()
                            for cid, variants in char_models.items():
                                if _is_offscreen_actor_in_beat(cid, target_beat_name, subj):
                                    continue
                                vis_pair = next(((p_t, vo) for p_t, vo in variants.items() if not vo.hide_render), None)
                                if vis_pair is None:
                                    continue
                                c_eye = get_character_eye_loc(vis_pair[1], vis_pair[1].location.copy(), vis_pair[0])
                                c_ndc = world_to_camera_view(scene_obj, cam_obj, c_eye)
                                if cid in actor_qa:
                                    actor_qa[cid][f"{check_label}_ndc"] = [round(c_ndc.x, 3), round(c_ndc.y, 3), round(c_ndc.z, 3)]
                                if c_ndc.z <= 0.1 or c_ndc.x < 0.02 or c_ndc.x > 0.98 or c_ndc.y < 0.02 or c_ndc.y > 0.98:
                                    out_hits.append((cid, check_label, check_frame, c_ndc))
                        return out_hits

                    mid_end_out = _scan_mid_end_frustum()
                    if mid_end_out:
                        move_target_eyes = [
                            pt for c, pt in active_eyes_start.items()
                            if not _is_offscreen_actor_in_beat(c, beat_name, subj)
                        ] + [
                            pt for c, pt in active_eyes_end.items()
                            if not _is_offscreen_actor_in_beat(c, target_beat_name, subj)
                        ]
                        if cam_move != "static" and move_target_eyes:
                            # Track each frame's active eye centroid with pan rotation rather than locking onto a single static target
                            prev_pan_rot = None
                            for f_kf in sorted({start_frame, start_frame + 5, end_frame}):
                                if not (start_frame <= f_kf <= end_frame):
                                    continue
                                scene_obj.frame_set(f_kf)
                                _safe_view_layer_update()
                                f_eyes = []
                                f_beat_check = target_beat_name if f_kf > start_frame else beat_name
                                for cid_k, var_k in char_models.items():
                                    if _is_offscreen_actor_in_beat(cid_k, f_beat_check, subj):
                                        continue
                                    vp_k = next(((p_t, vo) for p_t, vo in var_k.items() if not vo.hide_render), None)
                                    if vp_k is not None:
                                        f_eyes.append(get_character_eye_loc(vp_k[1], vp_k[1].location.copy(), vp_k[0]))
                                if not f_eyes:
                                    continue
                                f_ft = sum(f_eyes, Vector((0.0, 0.0, 0.0))) / len(f_eyes) - Vector((0.0, 0.0, 0.16))
                                if len(f_eyes) > 1:
                                    _, f_ft, new_lens_k = fit_camera_to_targets(
                                        cam_obj.location.copy(), f_ft, f_eyes, min(cam_obj.data.lens, 24.0), allow_backup=False, room_bounds=room_bounds
                                    )
                                    cam_obj.data.lens = new_lens_k
                                look_at(cam_obj, f_ft)
                                cur_r = [cam_obj.rotation_euler[0], cam_obj.rotation_euler[1], cam_obj.rotation_euler[2]]
                                if prev_pan_rot is not None:
                                    cur_r = _unwrap_euler_rad(prev_pan_rot, cur_r)
                                    cam_obj.rotation_euler = tuple(cur_r)
                                prev_pan_rot = cur_r
                                cam_obj.keyframe_insert(data_path="location", frame=f_kf)
                                cam_obj.keyframe_insert(data_path="rotation_euler", frame=f_kf)
                                cam_obj.data.keyframe_insert(data_path="lens", frame=f_kf)
                                if ft_obj:
                                    ft_obj.location = f_ft
                                    ft_obj.keyframe_insert(data_path="location", frame=f_kf)
                            scene_obj.frame_set(start_frame)
                            _safe_view_layer_update()
                            auto_remediated = True
                            any_remediated = True
                            remediation_notes.append(
                                f"Panned moving {stype} camera to track {sorted({h[0] for h in mid_end_out})} across frames"
                            )
                            mid_end_out = _scan_mid_end_frustum()
                        elif move_target_eyes:
                            new_cam_loc, new_ft_loc, new_lens = fit_camera_to_targets(
                                cam_obj.location.copy(),
                                ft_obj.location.copy() if ft_obj else scene_center,
                                move_target_eyes,
                                min(cam_obj.data.lens, 28.0),
                                room_bounds=room_bounds,
                            )
                            cam_obj.location = new_cam_loc
                            cam_obj.data.lens = new_lens
                            look_at(cam_obj, new_ft_loc)
                            for f_kf in sorted({start_frame, start_frame + 5, end_frame}):
                                if start_frame <= f_kf <= end_frame:
                                    cam_obj.keyframe_insert(data_path="location", frame=f_kf)
                                    cam_obj.keyframe_insert(data_path="rotation_euler", frame=f_kf)
                                    cam_obj.data.keyframe_insert(data_path="lens", frame=f_kf)
                                    if ft_obj:
                                        ft_obj.location = new_ft_loc
                                        ft_obj.keyframe_insert(data_path="location", frame=f_kf)
                            _safe_view_layer_update()
                            auto_remediated = True
                            any_remediated = True
                            remediation_notes.append(
                                f"Auto-fitted moving {stype} camera to keep {sorted({h[0] for h in mid_end_out})} in frame (lens={new_lens}mm)"
                            )
                            mid_end_out = _scan_mid_end_frustum()
                        if mid_end_out and room_bounds:
                            min_rx_mv, max_rx_mv, min_ry_mv, max_ry_mv = room_bounds
                            pad_x_mv = min(0.25, max(0.05, (max_rx_mv - min_rx_mv) * 0.04))
                            pad_y_mv = min(0.25, max(0.05, (max_ry_mv - min_ry_mv) * 0.04))
                            mid_rx_mv = 0.5 * (min_rx_mv + max_rx_mv)
                            mid_ry_mv = 0.5 * (min_ry_mv + max_ry_mv)
                            sample_frames_mv = sorted({f for f in (start_frame, start_frame + 5, end_frame) if start_frame <= f <= end_frame})
                            f_eyes_by_frame = {}
                            for f_kf in sample_frames_mv:
                                scene_obj.frame_set(f_kf)
                                _safe_view_layer_update()
                                f_beat_mv = target_beat_name if f_kf > start_frame else beat_name
                                f_eyes_mv = []
                                for cid_k, var_k in char_models.items():
                                    if _is_offscreen_actor_in_beat(cid_k, f_beat_mv, subj):
                                        continue
                                    vp_k = next(((p_t, vo) for p_t, vo in var_k.items() if not vo.hide_render), None)
                                    if vp_k is not None:
                                        f_eyes_mv.append(get_character_eye_loc(vp_k[1], vp_k[1].location.copy(), vp_k[0]))
                                if f_eyes_mv:
                                    f_eyes_by_frame[f_kf] = f_eyes_mv
                            depsgraph_mv = bpy.context.evaluated_depsgraph_get()
                            best_clear_mv = None
                            best_fallback_mv = None
                            cam_z_mv = cam_obj.location.z
                            if f_eyes_by_frame:
                                for p_cand in (
                                    Vector((min_rx_mv + pad_x_mv, min_ry_mv + pad_y_mv, cam_z_mv)),
                                    Vector((max_rx_mv - pad_x_mv, min_ry_mv + pad_y_mv, cam_z_mv)),
                                    Vector((min_rx_mv + pad_x_mv, max_ry_mv - pad_y_mv, cam_z_mv)),
                                    Vector((max_rx_mv - pad_x_mv, max_ry_mv - pad_y_mv, cam_z_mv)),
                                    Vector((mid_rx_mv, min_ry_mv + pad_y_mv, cam_z_mv)),
                                    Vector((mid_rx_mv, max_ry_mv - pad_y_mv, cam_z_mv)),
                                    Vector((min_rx_mv + pad_x_mv, mid_ry_mv, cam_z_mv)),
                                    Vector((max_rx_mv - pad_x_mv, mid_ry_mv, cam_z_mv)),
                                ):
                                    f_fts_mv = {}
                                    frame_lenses_mv = []
                                    for f_kf, f_eyes_mv in f_eyes_by_frame.items():
                                        f_ft_init = sum(f_eyes_mv, Vector((0.0, 0.0, 0.0))) / len(f_eyes_mv) - Vector((0.0, 0.0, 0.16))
                                        _, f_ft_mv, f_lens_mv = fit_camera_to_targets(
                                            p_cand,
                                            f_ft_init,
                                            f_eyes_mv,
                                            min(cam_obj.data.lens, 24.0),
                                            allow_backup=False,
                                            room_bounds=room_bounds,
                                        )
                                        f_fts_mv[f_kf] = f_ft_mv
                                        frame_lenses_mv.append(f_lens_mv)
                                    shared_lens_mv = min(frame_lenses_mv)
                                    if all(
                                        _targets_inside_ndc(p_cand, f_fts_mv[f_kf], shared_lens_mv, f_eyes_by_frame[f_kf], margin=0.04)
                                        for f_kf in f_eyes_by_frame
                                    ):
                                        is_clear_mv = all(
                                            find_camera_to_target_obstruction(scene_obj, depsgraph_mv, p_cand, f_eyes_by_frame[f_kf], check_chest=True) is None
                                            for f_kf in f_eyes_by_frame
                                        )
                                        if is_clear_mv:
                                            best_clear_mv = (p_cand, f_fts_mv, shared_lens_mv)
                                            break
                                        if best_fallback_mv is None:
                                            best_fallback_mv = (p_cand, f_fts_mv, shared_lens_mv)
                            chosen_mv = best_clear_mv or best_fallback_mv
                            if chosen_mv is not None:
                                best_cam_mv, best_fts_mv, best_lens_mv = chosen_mv
                                cam_obj.location = best_cam_mv
                                cam_obj.data.lens = best_lens_mv
                                prev_rot_mv = None
                                for f_kf in sorted(best_fts_mv.keys()):
                                    f_ft_mv = best_fts_mv[f_kf]
                                    look_at(cam_obj, f_ft_mv)
                                    cur_r_mv = [cam_obj.rotation_euler[0], cam_obj.rotation_euler[1], cam_obj.rotation_euler[2]]
                                    if prev_rot_mv is not None:
                                        cur_r_mv = _unwrap_euler_rad(prev_rot_mv, cur_r_mv)
                                        cam_obj.rotation_euler = tuple(cur_r_mv)
                                    prev_rot_mv = cur_r_mv
                                    cam_obj.keyframe_insert(data_path="location", frame=f_kf)
                                    cam_obj.keyframe_insert(data_path="rotation_euler", frame=f_kf)
                                    cam_obj.data.keyframe_insert(data_path="lens", frame=f_kf)
                                    if ft_obj:
                                        ft_obj.location = f_ft_mv
                                        ft_obj.keyframe_insert(data_path="location", frame=f_kf)
                                scene_obj.frame_set(start_frame)
                                _safe_view_layer_update()
                                for cid_s, eye_s in active_eyes_start.items():
                                    if _is_offscreen_actor_in_beat(cid_s, beat_name, subj):
                                        continue
                                    ndc_s = world_to_camera_view(scene_obj, cam_obj, eye_s)
                                    if cid_s in actor_qa:
                                        actor_qa[cid_s]["start_ndc"] = [round(ndc_s.x, 3), round(ndc_s.y, 3), round(ndc_s.z, 3)]
                                auto_remediated = True
                                any_remediated = True
                                remediation_notes.append(
                                    f"Repositioned moving {stype} camera to perimeter point to keep {sorted({h[0] for h in mid_end_out})} in frame (lens={round(best_lens_mv, 1)}mm)"
                                )
                                mid_end_out = _scan_mid_end_frustum()
                    for cid, check_label, check_frame, c_ndc in mid_end_out:
                        frustum_ok = False
                        issues.append(
                            f"{cid} outside {stype} {check_label}_frame frustum (F{check_frame}): "
                            f"ndc={[round(c_ndc.x, 2), round(c_ndc.y, 2), round(c_ndc.z, 2)]}"
                        )
                    scene_obj.frame_set(start_frame)
                    _safe_view_layer_update()

            # 3B. Single-Character Shots (CU, ECU, MCU, MS on a character subject)
            elif subj in active_eyes_start:
                subj_eye = active_eyes_start[subj]
                ndc = world_to_camera_view(scene_obj, cam_obj, subj_eye)
                subj_yaw_deg = actor_qa.get(subj, {}).get("start_yaw_deg", 0.0)
                subj_torso_yaw_deg = actor_qa.get(subj, {}).get("start_torso_yaw_deg", subj_yaw_deg)
                subj_yaw_rad = math.radians(subj_yaw_deg)
                subj_fwd = Vector((-math.sin(subj_yaw_rad), math.cos(subj_yaw_rad), 0.0))
                to_cam_xy = Vector((cam_obj.location.x - subj_eye.x, cam_obj.location.y - subj_eye.y, 0.0))
                to_cam_unit = to_cam_xy.normalized() if to_cam_xy.length > 0.01 else Vector((0.0, -1.0, 0.0))
                face_to_cam_dot = round(subj_fwd.dot(to_cam_unit), 3)
                if subj in actor_qa:
                    actor_qa[subj]["face_to_cam_dot"] = face_to_cam_dot

                talk_dist_too_far = (
                    _shot_has_on_screen_dialogue(shot)
                    and not has_actor_movement
                    and (to_cam_xy.length > 2.00 or cam_obj.data.lens < 50.0)
                )
                needs_char_fix = (
                    ndc.z <= 0.1
                    or ndc.x < 0.12
                    or ndc.x > 0.88
                    or ndc.y < 0.10
                    or ndc.y > 0.90
                    or face_to_cam_dot < 0.15
                    or face_to_cam_dot > 0.94
                    or talk_dist_too_far
                )
                def _apply_remediated_char_keyframes(target_cam_loc, target_ft_loc, target_lens, target_stype):
                    s_cam = target_cam_loc.copy()
                    s_ft = target_ft_loc.copy()
                    if not has_actor_movement:
                        for f_int in range(start_frame + 1, end_frame):
                            for dp in ("location", "rotation_euler"):
                                try:
                                    cam_obj.keyframe_delete(data_path=dp, frame=f_int)
                                except Exception:
                                    pass
                            try:
                                cam_obj.data.keyframe_delete(data_path="lens", frame=f_int)
                            except Exception:
                                pass
                            if ft_obj:
                                try:
                                    ft_obj.keyframe_delete(data_path="location", frame=f_int)
                                except Exception:
                                    pass
                    if not has_actor_movement and cam_move != "static":
                        e_cam, e_ft = apply_camera_movement_delta(s_cam, s_ft, cam_move, lens_mm=target_lens)
                        if room_bounds:
                            r_min_x, r_max_x, r_min_y, r_max_y = room_bounds
                            e_cam = Vector((
                                max(r_min_x + 0.08, min(r_max_x - 0.08, e_cam.x)),
                                max(r_min_y + 0.08, min(r_max_y - 0.08, e_cam.y)),
                                max(0.55, min(2.75, e_cam.z)),
                            ))
                        if any(k in cam_move.lower() for k in ("push_in", "dolly_in", "zoom_in")):
                            min_dolly_dist = 0.85 if target_stype in ("CU", "ECU") else (1.10 if target_stype == "MCU" else 1.35)
                            e_horiz = Vector((e_cam.x - e_ft.x, e_cam.y - e_ft.y, 0.0))
                            if e_horiz.length < min_dolly_dist:
                                pull_v = Vector((s_cam.x - e_ft.x, s_cam.y - e_ft.y, 0.0))
                                if pull_v.length > 1e-4:
                                    pull_dir = pull_v.normalized()
                                    e_cam = Vector((
                                        e_ft.x + pull_dir.x * min_dolly_dist,
                                        e_ft.y + pull_dir.y * min_dolly_dist,
                                        e_cam.z,
                                    ))
                                    if room_bounds:
                                        r_min_x, r_max_x, r_min_y, r_max_y = room_bounds
                                        e_cam = Vector((
                                            max(r_min_x + 0.08, min(r_max_x - 0.08, e_cam.x)),
                                            max(r_min_y + 0.08, min(r_max_y - 0.08, e_cam.y)),
                                            max(0.55, min(2.75, e_cam.z)),
                                        ))
                        cam_obj.location = s_cam
                        cam_obj.data.lens = target_lens
                        look_at(cam_obj, s_ft)
                        start_rot = [cam_obj.rotation_euler[0], cam_obj.rotation_euler[1], cam_obj.rotation_euler[2]]
                        cam_obj.keyframe_insert(data_path="location", frame=start_frame)
                        cam_obj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                        cam_obj.data.keyframe_insert(data_path="lens", frame=start_frame)
                        if ft_obj:
                            ft_obj.location = s_ft
                            ft_obj.keyframe_insert(data_path="location", frame=start_frame)
                        cam_obj.location = e_cam
                        cam_obj.data.lens = target_lens
                        look_at(cam_obj, e_ft)
                        cam_obj.rotation_euler = tuple(_unwrap_euler_rad(
                            start_rot,
                            [cam_obj.rotation_euler[0], cam_obj.rotation_euler[1], cam_obj.rotation_euler[2]],
                        ))
                        cam_obj.keyframe_insert(data_path="location", frame=end_frame)
                        cam_obj.keyframe_insert(data_path="rotation_euler", frame=end_frame)
                        cam_obj.data.keyframe_insert(data_path="lens", frame=end_frame)
                        if ft_obj:
                            ft_obj.location = e_ft
                            ft_obj.keyframe_insert(data_path="location", frame=end_frame)
                        cam_obj.location = s_cam
                        cam_obj.data.lens = target_lens
                        cam_obj.rotation_euler = tuple(start_rot)
                        if ft_obj:
                            ft_obj.location = s_ft
                    else:
                        cam_obj.location = s_cam
                        cam_obj.data.lens = target_lens
                        look_at(cam_obj, s_ft)
                        cam_obj.keyframe_insert(data_path="location", frame=start_frame)
                        cam_obj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                        cam_obj.data.keyframe_insert(data_path="lens", frame=start_frame)
                        if ft_obj:
                            ft_obj.location = s_ft
                            ft_obj.keyframe_insert(data_path="location", frame=start_frame)
                        if cam_move == "static" and not has_actor_movement:
                            cam_obj.keyframe_insert(data_path="location", frame=end_frame)
                            cam_obj.keyframe_insert(data_path="rotation_euler", frame=end_frame)
                            cam_obj.data.keyframe_insert(data_path="lens", frame=end_frame)
                            if ft_obj:
                                ft_obj.keyframe_insert(data_path="location", frame=end_frame)

                if needs_char_fix:
                    other_cids = [
                        c for c in active_eyes_start
                        if c != subj and not _is_offscreen_actor_in_beat(c, beat_name, subj)
                    ]
                    p_eye = active_eyes_start[other_cids[0]] if other_cids else scene_center
                    remediate_stype = (
                        "MCU" if (talk_dist_too_far and stype in ("WS", "WIDE", "EWS", "MWS", "MS")) else stype
                    )
                    remediate_lens = (
                        max(float(cam_obj.data.lens or 50.0), 50.0)
                        if _shot_has_on_screen_dialogue(shot)
                        else cam_obj.data.lens
                    )
                    new_cam_loc, new_ft_loc, new_lens = compute_cinematic_framing(
                        remediate_stype,
                        subj_eye,
                        p_eye,
                        scene_center,
                        remediate_lens,
                        subject_yaw=subj_yaw_deg,
                        subject_torso_yaw=subj_torso_yaw_deg,
                        room_bounds=room_bounds,
                        camera_angle=(shot.get("camera") or {}).get("angle") if isinstance(shot.get("camera"), dict) else None,
                        vertical_angle=shot.get("angle"),
                        shot_index=idx,
                    )
                    if _shot_has_on_screen_dialogue(shot) and remediate_stype == "MS":
                        to_cam_h_3b = Vector((new_cam_loc.x - subj_eye.x, new_cam_loc.y - subj_eye.y, 0.0))
                        if to_cam_h_3b.length > 1.90:
                            cam_xy_3b = Vector((subj_eye.x, subj_eye.y, 0.0)) + to_cam_h_3b.normalized() * 1.85
                            new_cam_loc = Vector((cam_xy_3b.x, cam_xy_3b.y, new_cam_loc.z))
                    new_cam_loc, new_ft_loc, new_lens = _avoid_monitor_backface_on_char_shot(
                        remediate_stype, subj_eye, new_cam_loc, new_ft_loc, new_lens, subj_fwd=subj_fwd
                    )
                    post_to_cam = Vector((new_cam_loc.x - subj_eye.x, new_cam_loc.y - subj_eye.y, 0.0))
                    post_dot = subj_fwd.dot(post_to_cam.normalized()) if post_to_cam.length > 0.01 else 0.0
                    if post_dot < 0.20 and subj_fwd.length > 0.01:
                        subj_right = Vector((subj_fwd.y, -subj_fwd.x, 0.0))
                        fb_dirs = [
                            (subj_fwd * 0.88 + subj_right * 0.47).normalized(),
                            (subj_fwd * 0.88 - subj_right * 0.47).normalized(),
                            subj_fwd.normalized(),
                        ]
                        fb_dist = 1.10 if remediate_stype == "ECU" else (1.35 if remediate_stype == "CU" else (1.70 if remediate_stype == "MCU" else 2.20))
                        if _shot_has_on_screen_dialogue(shot):
                            fb_dist = min(fb_dist, 1.85)
                        fb_best = None
                        fb_best_key = (False, post_dot)
                        r_min_x, r_max_x, r_min_y, r_max_y = room_bounds or discover_room_bounds()
                        for fb_dir in fb_dirs:
                            cx = max(r_min_x + 0.08, min(r_max_x - 0.08, subj_eye.x + fb_dir.x * fb_dist))
                            cy = max(r_min_y + 0.08, min(r_max_y - 0.08, subj_eye.y + fb_dir.y * fb_dist))
                            cv = Vector((cx - subj_eye.x, cy - subj_eye.y, 0.0))
                            if cv.length <= 0.01:
                                continue
                            cdot = subj_fwd.dot(cv.normalized())
                            ckey = (cv.length >= 0.85, cdot)
                            if cdot > post_dot and ckey > fb_best_key:
                                fb_best_key = ckey
                                fb_best = Vector((cx, cy, new_cam_loc.z))
                        if fb_best is not None:
                            z_drop_fb = 0.05 if remediate_stype in ("CU", "ECU") else (0.12 if remediate_stype == "MCU" else 0.24)
                            new_cam_loc = fb_best
                            new_ft_loc = subj_eye - Vector((0.0, 0.0, z_drop_fb))
                    _apply_remediated_char_keyframes(new_cam_loc, new_ft_loc, new_lens, remediate_stype)
                    _safe_view_layer_update()
                    auto_remediated = True
                    any_remediated = True
                    remediation_notes.append(f"Auto-adjusted {stype} camera for {subj} front-hemisphere/frustum alignment")

                    ndc = world_to_camera_view(scene_obj, cam_obj, subj_eye)
                    to_cam_xy = Vector((cam_obj.location.x - subj_eye.x, cam_obj.location.y - subj_eye.y, 0.0))
                    to_cam_unit = to_cam_xy.normalized() if to_cam_xy.length > 0.01 else Vector((0.0, -1.0, 0.0))
                    face_to_cam_dot = round(subj_fwd.dot(to_cam_unit), 3)
                    if subj in actor_qa:
                        actor_qa[subj]["start_ndc"] = [round(ndc.x, 3), round(ndc.y, 3), round(ndc.z, 3)]
                        actor_qa[subj]["face_to_cam_dot"] = face_to_cam_dot

                if ndc.z <= 0.1 or ndc.x < 0.08 or ndc.x > 0.92 or ndc.y < 0.08 or ndc.y > 0.92:
                    frustum_ok = False
                    issues.append(f"Subject {subj} eye outside {stype} frustum: ndc={[round(ndc.x, 2), round(ndc.y, 2)]}")
                if face_to_cam_dot < 0.05:
                    facing_ok = False
                    issues.append(f"Camera is behind {subj}'s head (face_to_cam_dot={face_to_cam_dot})")

                # Also verify subject frustum visibility at mid_frame and end_frame on moving shots
                if has_actor_movement or cam_move != "static":
                    qa_mid_frame = start_frame + 5
                    qa_end_posture = (
                        get_actor_posture_for_beat(subj, target_beat_name, {})
                        if is_beat_transition_shot
                        else get_actor_posture_for_beat(subj, beat_name, shot_char_postures)
                    )
                    qa_subj_obj = char_models.get(subj, {}).get(qa_end_posture) or next(iter(char_models.get(subj, {}).values()), None)
                    if qa_subj_obj:
                        def _scan_subj_mid_end():
                            out_hits = []
                            for check_label, check_frame in (("mid", qa_mid_frame), ("end", end_frame)):
                                scene_obj.frame_set(check_frame)
                                _safe_view_layer_update()
                                vis_p_type, vis_s_obj = next(
                                    ((p_t, vo) for p_t, vo in char_models.get(subj, {}).items() if not vo.hide_render),
                                    (qa_end_posture, qa_subj_obj),
                                )
                                c_eye = get_character_eye_loc(vis_s_obj, vis_s_obj.location.copy(), vis_p_type)
                                c_ndc = world_to_camera_view(scene_obj, cam_obj, c_eye)
                                if subj in actor_qa:
                                    actor_qa[subj][f"{check_label}_ndc"] = [round(c_ndc.x, 3), round(c_ndc.y, 3), round(c_ndc.z, 3)]
                                if c_ndc.z <= 0.1 or c_ndc.x < 0.05 or c_ndc.x > 0.95 or c_ndc.y < 0.05 or c_ndc.y > 0.95:
                                    out_hits.append((check_label, check_frame, c_eye, c_ndc))
                            return out_hits

                        mid_end_hits_3b = _scan_subj_mid_end()
                        if mid_end_hits_3b:
                            base_z_drop_3b = 0.05 if stype in ("CU", "ECU") else (0.12 if stype == "MCU" else 0.24)
                            scene_obj.frame_set(start_frame)
                            _safe_view_layer_update()
                            prev_rot_3b = [
                                cam_obj.rotation_euler[0],
                                cam_obj.rotation_euler[1],
                                cam_obj.rotation_euler[2],
                            ]
                            for f_fix in (qa_mid_frame, end_frame):
                                scene_obj.frame_set(f_fix)
                                _safe_view_layer_update()
                                vis_p_type, vis_s_obj = next(
                                    ((p_t, vo) for p_t, vo in char_models.get(subj, {}).items() if not vo.hide_render),
                                    (qa_end_posture, qa_subj_obj),
                                )
                                c_eye = get_character_eye_loc(vis_s_obj, vis_s_obj.location.copy(), vis_p_type)
                                d_3b = (cam_obj.location - c_eye).length
                                if d_3b < 0.55:
                                    continue
                                z_drop_3b = compute_safe_headroom_z_drop(base_z_drop_3b, d_3b, cam_obj.data.lens)
                                tgt_3b = c_eye - Vector((0.0, 0.0, z_drop_3b))
                                look_at(cam_obj, tgt_3b)
                                unw_3b = _unwrap_euler_rad(
                                    prev_rot_3b,
                                    [cam_obj.rotation_euler[0], cam_obj.rotation_euler[1], cam_obj.rotation_euler[2]],
                                )
                                cam_obj.rotation_euler = tuple(unw_3b)
                                prev_rot_3b = unw_3b
                                cam_obj.keyframe_insert(data_path="rotation_euler", frame=f_fix)
                                if ft_obj:
                                    ft_obj.location = tgt_3b
                                    ft_obj.keyframe_insert(data_path="location", frame=f_fix)
                            mid_end_hits_3b = _scan_subj_mid_end()
                            auto_remediated = True
                            any_remediated = True
                            remediation_notes.append(
                                f"Adjusted {stype} mid/end aim to keep moving subject {subj} in frame"
                            )
                        for check_label, check_frame, _c_eye, c_ndc in mid_end_hits_3b:
                            frustum_ok = False
                            issues.append(
                                f"Subject {subj} eye outside {stype} {check_label}_frame frustum (F{check_frame}): "
                                f"ndc={[round(c_ndc.x, 2), round(c_ndc.y, 2), round(c_ndc.z, 2)]}"
                            )
                        scene_obj.frame_set(start_frame)
                        _safe_view_layer_update()

                # Hide off-axis non-subject characters whose heads/eyes are outside the frame on clean single-subject shots
                if stype in ("CU", "ECU", "MCU", "MS"):
                    for other_cid, other_variants in char_models.items():
                        if other_cid == subj or other_cid not in active_eyes_start:
                            continue
                        o_start_ndc = world_to_camera_view(scene_obj, cam_obj, active_eyes_start[other_cid])
                        o_start_outside = (
                            o_start_ndc.z <= 0.1
                            or o_start_ndc.x < 0.04
                            or o_start_ndc.x > 0.96
                            or o_start_ndc.y < 0.04
                            or o_start_ndc.y > 0.96
                        )
                        o_end_outside = o_start_outside
                        if o_start_outside and other_cid in active_eyes_end:
                            scene_obj.frame_set(end_frame)
                            _safe_view_layer_update()
                            o_end_ndc = world_to_camera_view(scene_obj, cam_obj, active_eyes_end[other_cid])
                            o_end_outside = (
                                o_end_ndc.z <= 0.1
                                or o_end_ndc.x < 0.04
                                or o_end_ndc.x > 0.96
                                or o_end_ndc.y < 0.04
                                or o_end_ndc.y > 0.96
                            )
                            scene_obj.frame_set(start_frame)
                            _safe_view_layer_update()
                        if o_start_outside and o_end_outside:
                            for vobj in other_variants.values():
                                for f_hide in ({start_frame, end_frame} | ({start_frame + 1} if start_frame + 1 < end_frame else set())):
                                    vobj.hide_viewport = True
                                    vobj.hide_render = True
                                    vobj.keyframe_insert(data_path="hide_viewport", frame=f_hide)
                                    vobj.keyframe_insert(data_path="hide_render", frame=f_hide)
                                    for child in getattr(vobj, "children_recursive", []):
                                        try:
                                            child.hide_viewport = True
                                            child.hide_render = True
                                            child.keyframe_insert(data_path="hide_viewport", frame=f_hide)
                                            child.keyframe_insert(data_path="hide_render", frame=f_hide)
                                        except Exception:
                                            pass
                            if other_cid in actor_qa:
                                actor_qa[other_cid]["hidden_off_axis"] = True
                            remediation_notes.append(
                                f"Hidden off-axis character {other_cid} (eye NDC={[round(o_start_ndc.x, 2), round(o_start_ndc.y, 2)]}) on single-subject {stype} shot of {subj}"
                            )

                # Post-3B LOS safety check: if 3B moved camera behind an obstruction, re-solve into open corridor
                if auto_remediated and bpy:
                    try:
                        deps_3b = bpy.context.evaluated_depsgraph_get()
                        if find_camera_to_target_obstruction(scene_obj, deps_3b, cam_obj.location, [subj_eye], check_chest=True) is not None:
                            solved_post = find_unobstructed_camera_pose(
                                scene_obj,
                                deps_3b,
                                [subj_eye],
                                subj_eye,
                                subj_fwd,
                                stype=stype,
                                cam_z=cam_obj.location.z,
                                lens_mm=cam_obj.data.lens,
                                room_bounds=room_bounds,
                                active_obstacles=get_active_obstacle_boxes(furniture_obstacles),
                                is_multi_target=False,
                                max_talking_dist_m=2.0 if (_shot_has_on_screen_dialogue(shot) and not has_actor_movement) else None,
                            )
                            if solved_post is not None:
                                p_cam, p_ft, p_lens = solved_post
                                _apply_remediated_char_keyframes(p_cam, p_ft, p_lens, stype)
                                _safe_view_layer_update()
                                remediation_notes.append(f"Re-cleared LOS after {stype} frustum adjustment")
                    except Exception:
                        pass

            # 3C. Prop Insert / Detail Shots
            elif is_prop_shot:
                p_center, p_size, qa_prop_subj = resolve_non_char_shot_target(
                    subj,
                    shot,
                    props,
                    available_zones,
                    scene_center,
                    voice_only_chars=voice_only_chars,
                    char_ids=char_models.keys(),
                )
                p_extent = p_size if p_size is not None else Vector((0.18, 0.18, 0.28))
                hx, hy, hz = p_extent.x * 0.5, p_extent.y * 0.5, p_extent.z * 0.5

                def _project_prop_bbox():
                    c_pts = [
                        world_to_camera_view(scene_obj, cam_obj, p_center + Vector((dx, dy, dz)))
                        for dx in (-hx, hx) for dy in (-hy, hy) for dz in (-hz, hz)
                    ]
                    xs = [c.x for c in c_pts]
                    ys = [c.y for c in c_pts]
                    zs = [c.z for c in c_pts]
                    return (
                        min(xs), max(xs), min(ys), max(ys), min(zs),
                        round(max(xs) - min(xs), 3),
                        round(max(ys) - min(ys), 3),
                    )

                min_x, max_x, min_y, max_y, min_z, width_frac, height_frac = _project_prop_bbox()
                max_h_frac = 0.72 if stype == "ECU" else 0.58
                max_w_frac = 0.76 if stype == "ECU" else 0.66
                margin_3c = 0.08
                has_overflow = (
                    min_z <= 0.12
                    or min_x < margin_3c or max_x > (1.0 - margin_3c)
                    or min_y < margin_3c or max_y > (1.0 - margin_3c)
                )

                if height_frac > max_h_frac or width_frac > max_w_frac or has_overflow:
                    view_vec = cam_obj.location - p_center
                    if view_vec.length > 0.05:
                        scale_factor = max(
                            1.25,
                            height_frac / (max_h_frac * 0.78),
                            width_frac / (max_w_frac * 0.78),
                        )
                        raw_cand = p_center + view_vec * scale_factor
                        cand_cam_loc = Vector((
                            max(rx_min + 0.15, min(rx_max - 0.15, raw_cand.x)),
                            max(ry_min + 0.15, min(ry_max - 0.15, raw_cand.y)),
                            max(0.55, min(2.70, raw_cand.z)),
                        ))
                        clear_cam_loc = _ensure_prop_camera_clear_los(
                            qa_prop_subj, cand_cam_loc, p_center, get_prop_facing_dir(qa_prop_subj, p_center)
                        )
                        desired_dist = (raw_cand - p_center).length
                        actual_dist = (clear_cam_loc - p_center).length
                        cam_obj.location = clear_cam_loc
                        if actual_dist < desired_dist * 0.88:
                            widen_lens = max(28.0, round(cam_obj.data.lens * (actual_dist / max(0.10, desired_dist)), 1))
                            cam_obj.data.lens = widen_lens
                            cam_obj.data.keyframe_insert(data_path="lens", frame=start_frame)
                            cam_obj.data.keyframe_insert(data_path="lens", frame=end_frame)
                        look_at(cam_obj, p_center)
                        cam_obj.keyframe_insert(data_path="location", frame=start_frame)
                        cam_obj.keyframe_insert(data_path="rotation_euler", frame=start_frame)
                        cam_obj.keyframe_insert(data_path="location", frame=end_frame)
                        cam_obj.keyframe_insert(data_path="rotation_euler", frame=end_frame)
                        if ft_obj:
                            ft_obj.location = p_center
                            ft_obj.keyframe_insert(data_path="location", frame=start_frame)
                            ft_obj.keyframe_insert(data_path="location", frame=end_frame)
                        _safe_view_layer_update()
                        auto_remediated = True
                        any_remediated = True
                        remediation_notes.append(f"Adjusted INSERT camera for contextual whole-object framing of {subj}")
                        min_x, max_x, min_y, max_y, min_z, width_frac, height_frac = _project_prop_bbox()

                aim_pt = p_center
                aim_ndc = world_to_camera_view(scene_obj, cam_obj, aim_pt)
                prop_qa = {
                    "prop_subject": subj,
                    "is_detail_macro": stype == "ECU",
                    "center_ndc": [round(aim_ndc.x, 3), round(aim_ndc.y, 3), round(aim_ndc.z, 3)],
                    "vertical_coverage_frac": height_frac,
                    "horizontal_coverage_frac": width_frac,
                }
                if aim_ndc.z <= 0.05 or aim_ndc.x < 0.08 or aim_ndc.x > 0.92 or aim_ndc.y < 0.08 or aim_ndc.y > 0.92:
                    frustum_ok = False
                    issues.append(f"Prop {subj} aim point outside frustum: ndc={[round(aim_ndc.x, 2), round(aim_ndc.y, 2)]}")

        if not is_prop_shot and not is_montage_shot:
            for f_chk in sorted({start_frame, min(end_frame, start_frame + 5), end_frame}):
                scene_obj.frame_set(f_chk)
                _safe_view_layer_update()
                vis_pairs = []
                for c_chk, v_map in char_models.items():
                    vis_o = next((vo for vo in v_map.values() if not vo.hide_render), None)
                    if vis_o is not None:
                        vis_pairs.append((c_chk, vis_o))
                for i_a in range(len(vis_pairs)):
                    c_a, o_a = vis_pairs[i_a]
                    for i_b in range(i_a + 1, len(vis_pairs)):
                        c_b, o_b = vis_pairs[i_b]
                        d_ab = math.hypot(o_a.location.x - o_b.location.x, o_a.location.y - o_b.location.y)
                        if d_ab < 0.45:
                            obstacle_ok = False
                            issues.append(
                                f"Characters {c_a} and {c_b} overlap on frame {f_chk} (XY dist={round(d_ab, 2)}m < 0.45m)"
                            )
            scene_obj.frame_set(start_frame)
            _safe_view_layer_update()

        qa_shot_records.append({
            "shot_id": shot_id,
            "beat": beat_name,
            "frame_start": start_frame,
            "frame_end": end_frame,
            "shot_type": stype,
            "subject": subj,
            "camera": cam_name,
            "camera_movement": shot.get("camera_movement") or "static",
            "has_actor_movement": has_actor_movement,
            "status": "REMEDIATED" if (auto_remediated and not issues) else ("PASS" if not issues else "WARN"),
            "auto_remediated": auto_remediated,
            "remediation_notes": remediation_notes,
            "checks": {
                "posture_match": posture_ok,
                "zone_match": zone_ok,
                "transition_match": transition_ok,
                "obstacle_match": obstacle_ok,
                "frustum_match": frustum_ok,
                "facing_match": facing_ok,
                "los_match": los_ok,
            },
            "actors": actor_qa,
            "prop": prop_qa,
            "issues": issues,
        })

    if any_remediated:
        for action in getattr(bpy.data, "actions", []):
            for fcurve in getattr(action, "fcurves", []):
                for kp in getattr(fcurve, "keyframe_points", []):
                    kp.interpolation = 'LINEAR'

    scene_obj.frame_set(1)
    _safe_view_layer_update()

    # ----------------------------------------------------
    # 7. Save Staged Blend File
    # ----------------------------------------------------
    bpy.ops.wm.save_as_mainfile(filepath=save_as_path)
    print(f"💾 Staged Blender set saved to: {save_as_path}")

    # ----------------------------------------------------
    # 8. Render Per-Shot EEVEE Previews & Write QA Report
    # ----------------------------------------------------
    previews_dir = os.path.join(args.out_dir, "setup_previews")
    preview_count = 0

    if not getattr(args, "skip_preview_renders", False):
        os.makedirs(previews_dir, exist_ok=True)
        try:
            prev_w, prev_h = [int(x) for x in str(args.preview_resolution).lower().split("x")]
        except Exception:
            prev_w, prev_h = 640, 360

        scene_obj.render.engine = 'BLENDER_EEVEE_NEXT' if hasattr(bpy.types, 'BLENDER_EEVEE_NEXT') else 'BLENDER_EEVEE'
        scene_obj.render.resolution_x = prev_w
        scene_obj.render.resolution_y = prev_h
        scene_obj.render.resolution_percentage = 100
        scene_obj.render.image_settings.file_format = 'PNG'
        scene_obj.render.image_settings.color_mode = 'RGBA'
        if hasattr(scene_obj, "eevee") and hasattr(scene_obj.eevee, "taa_render_samples"):
            scene_obj.eevee.taa_render_samples = 8

        print(f"  📸 Rendering per-shot EEVEE QA previews ({prev_w}x{prev_h}) to {previews_dir}...")

        # Render Frame 0 (Empty Location Reference)
        if master_cam_obj:
            f0_path = os.path.join(
                previews_dir,
                f"F_00_location_ref_{active_set_id}.png" if active_set_id else "F_00_location_ref.png"
            )
            scene_obj.frame_set(0)
            scene_obj.camera = master_cam_obj
            scene_obj.render.filepath = f0_path
            bpy.ops.render.render(write_still=True)
            preview_count += 1
            default_f0 = os.path.join(previews_dir, "F_00_location_ref.png")
            if active_set_id and not os.path.exists(default_f0) and os.path.exists(f0_path):
                import shutil
                shutil.copy2(f0_path, default_f0)

        for idx, rec in enumerate(qa_shot_records):
            if rec.get("is_montage"):
                continue
            shot_id = rec["shot_id"]
            s_frame = rec["frame_start"]
            e_frame = rec["frame_end"]
            cname = rec["camera"]
            c_obj = created_cameras[cname][0]
            if not c_obj:
                continue

            start_png = os.path.join(previews_dir, f"{shot_id}.png")
            scene_obj.frame_set(s_frame)
            scene_obj.camera = c_obj
            scene_obj.render.filepath = start_png
            bpy.ops.render.render(write_still=True)
            preview_count += 1

            px_stats = analyze_rendered_preview_pixels(start_png, char_colors)
            rec["preview_start"] = os.path.relpath(start_png, args.out_dir)
            rec["render_stats"] = px_stats

            if px_stats.get("mean_luma", 0.0) < 0.002:
                rec["issues"].append(f"Rendered preview {shot_id}.png is nearly black (mean_luma={px_stats.get('mean_luma')})")
                rec["status"] = "WARN"
            subj_key = str(rec.get("subject") or "").strip().upper()
            matched_cid = next((cid for cid in char_colors if cid.upper() == subj_key), None)
            if matched_cid and px_stats.get("mannequin_pixels", {}).get(matched_cid, 0) >= 50:
                m_luma = px_stats.get("mannequin_mean_luma", {}).get(matched_cid, 1.0)
                if m_luma < 0.045:
                    rec["issues"].append(
                        f"Subject {matched_cid} mannequin is under-lit for styling (mannequin_mean_luma={m_luma:.3f} < 0.045)"
                    )
                    rec["status"] = "WARN"

            is_moving_shot = rec["has_actor_movement"] or (rec["camera_movement"].strip().lower() != "static")
            if is_moving_shot:
                end_png = os.path.join(previews_dir, f"{shot_id}_end.png")
                scene_obj.frame_set(e_frame)
                scene_obj.camera = c_obj
                scene_obj.render.filepath = end_png
                bpy.ops.render.render(write_still=True)
                preview_count += 1
                end_px_stats = analyze_rendered_preview_pixels(end_png, char_colors)
                rec["preview_end"] = os.path.relpath(end_png, args.out_dir)
                rec["render_stats_end"] = end_px_stats

    passed_count = sum(1 for r in qa_shot_records if r["status"] in ("PASS", "REMEDIATED"))
    remediated_count = sum(1 for r in qa_shot_records if r["auto_remediated"])
    warn_count = sum(1 for r in qa_shot_records if r["status"] == "WARN")

    qa_summary = {
        "total_shots": len(qa_shot_records),
        "passed_shots": passed_count,
        "auto_remediated_shots": remediated_count,
        "warning_shots": warn_count,
        "preview_renders_count": preview_count,
        "previews_dir": os.path.relpath(previews_dir, args.out_dir) if preview_count > 0 else None,
    }

    if active_set_id:
        for rec in qa_shot_records:
            if isinstance(rec, dict) and "set_id" not in rec:
                rec["set_id"] = active_set_id

    qa_report_payload = {
        "movie_id": sequence.get("movie_id"),
        "blend_file": save_as_path,
        **({"set_id": active_set_id} if active_set_id else {}),
        "summary": qa_summary,
        "shots": qa_shot_records,
    }
    if active_set_id and len(distinct_set_ids) > 1:
        per_set_qa_path = os.path.join(args.out_dir, f"setup_qa_report_{active_set_id}.json")
        with open(per_set_qa_path, "w") as pqf:
            json.dump(qa_report_payload, pqf, indent=2)

    qa_report_path = os.path.join(args.out_dir, "setup_qa_report.json")
    merged_qa_payload = qa_report_payload
    if active_set_id and len(distinct_set_ids) > 1:
        prev_qa = None
        if os.path.exists(qa_report_path):
            try:
                with open(qa_report_path, "r") as pqf:
                    prev_qa = json.load(pqf)
            except Exception as e:
                print(f"  ⚠️ Could not merge previous setup_qa_report.json: {e}")
        merged_qa_payload = merge_setup_qa_report(
            prev_qa,
            active_set_id,
            save_as_path,
            qa_shot_records,
            qa_summary,
            movie_id=sequence.get("movie_id"),
        )
    with open(qa_report_path, "w") as qf:
        json.dump(merged_qa_payload, qf, indent=2)

    print(
        f"  ✅ Setup QA Complete: {passed_count}/{len(qa_shot_records)} shots passed "
        f"({remediated_count} auto-remediated, {warn_count} warnings, {preview_count} preview frames rendered)."
    )
    print(f"  📊 QA report written to: {qa_report_path}")

    setup_manifest = {
        "movie_id": sequence.get("movie_id"),
        "blend_file": save_as_path,
        **({"set_id": active_set_id} if active_set_id else {}),
        "total_shots": len(shots),
        "total_cameras": len(created_cameras),
        "qa_summary": qa_summary,
        "qa_report_path": qa_report_path,
        "characters": [
            {
                "id": cid,
                "color": char_colors.get(cid),
                "posture": char_postures.get(cid),
                "object_name": (
                    (char_models[cid].get(char_postures.get(cid)) or next(iter(char_models[cid].values()), None)).name
                    if cid in char_models and char_models[cid]
                    else f"Char_{cid}"
                )
            }
            for cid in char_models
        ],
        "cameras": list(created_cameras.keys()),
        "shots_timeline": [
            {
                "shot_id": s["shot_id"],
                "frame": (i * 10) + 1,
                "camera": shot_to_cam_name[s["shot_id"]],
                **({"set_id": active_set_id} if active_set_id else {}),
                **({"character_poses": shot_resolved_character_poses[s["shot_id"]]} if shot_resolved_character_poses.get(s["shot_id"]) else {}),
            }
            for i, s in enumerate(shots)
        ]
    }

    manifest_path = os.path.join(args.out_dir, "setup_manifest.json")
    if active_set_id and len(distinct_set_ids) > 1 and os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r") as mf:
                prev_manifest = json.load(mf)
            staged_sets = prev_manifest.get("staged_sets") or []
            if not staged_sets and prev_manifest.get("blend_file"):
                prev_sid = prev_manifest.get("set_id") or os.path.splitext(os.path.basename(prev_manifest["blend_file"]))[0].replace("_staged", "")
                staged_sets.append({
                    "set_id": prev_sid,
                    "blend_file": prev_manifest["blend_file"],
                    "total_shots": prev_manifest.get("total_shots", 0),
                    "shots_timeline": prev_manifest.get("shots_timeline", []),
                })
            staged_sets = [st for st in staged_sets if st.get("set_id") != active_set_id]
            staged_sets.append({
                "set_id": active_set_id,
                "blend_file": save_as_path,
                "total_shots": len(shots),
                "shots_timeline": setup_manifest["shots_timeline"],
            })
            merged_timeline_by_id = {
                t["shot_id"]: t for t in (prev_manifest.get("shots_timeline") or []) if isinstance(t, dict) and t.get("shot_id")
            }
            for t in setup_manifest["shots_timeline"]:
                merged_timeline_by_id[t["shot_id"]] = t
            setup_manifest["staged_sets"] = staged_sets
            setup_manifest["shots_timeline"] = list(merged_timeline_by_id.values())
            setup_manifest["total_shots"] = len(setup_manifest["shots_timeline"])
        except Exception as e:
            print(f"  ⚠️ Could not merge previous setup_manifest.json: {e}")
    elif active_set_id:
        setup_manifest["staged_sets"] = [{
            "set_id": active_set_id,
            "blend_file": save_as_path,
            "total_shots": len(shots),
            "shots_timeline": setup_manifest["shots_timeline"],
        }]

    with open(manifest_path, "w") as f:
        json.dump(setup_manifest, f, indent=2)

    print(f"✅ Director setup complete! Manifest written to: {manifest_path}")

    if getattr(args, "render", False):
        print("🎥 Chaining marker renders in-process (--render enabled, skipping second .blend load)...")
        from render_markers import render_markers_in_scene
        render_args = argparse.Namespace(
            blend=save_as_path,
            out_dir=args.out_dir,
            shot_list=args.sequence,
            set_id=active_set_id or None,
            render_engine=getattr(args, "render_engine", "CYCLES"),
            resolution=getattr(args, "render_resolution", "1920x1080"),
            shot=None,
            force_render=bool(getattr(args, "force_render", False)),
        )
        render_markers_in_scene(render_args)


if __name__ == "__main__":
    main()
