import sys
import os
import json
import argparse
import math
import re
import shutil
import struct
import zlib

try:
    import bpy
    import mathutils
    from mathutils import Vector

    _GEN_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sets", "generator")
    if _GEN_DIR not in sys.path:
        sys.path.insert(0, _GEN_DIR)

    def get_camera_backdrop(cam_obj_or_name):
        try:
            from backdrop_analyzer import analyze_camera_backdrops
            if hasattr(cam_obj_or_name, "name"):
                return analyze_camera_backdrops(cameras=[cam_obj_or_name]).get(cam_obj_or_name.name)
            cam_o = bpy.data.objects.get(str(cam_obj_or_name)) if bpy else None
            if cam_o is not None:
                return analyze_camera_backdrops(cameras=[cam_o]).get(cam_o.name)
            return analyze_camera_backdrops().get(str(cam_obj_or_name))
        except Exception:
            return None

    from bpy_extras.object_utils import world_to_camera_view
except ImportError:
    bpy = None
    Vector = None
    world_to_camera_view = None


# -- Identity color materials (ported from render_scene.py) --

IDENTITY_COLORS = {
    "red": (1.0, 0.0, 0.0, 1.0),
    "green": (0.0, 0.8, 0.1, 1.0),
    "blue": (0.0, 0.1, 0.9, 1.0),
    "yellow": (1.0, 1.0, 0.0, 1.0),
    "purple": (0.5, 0.0, 0.5, 1.0),
    "cyan": (0.0, 1.0, 1.0, 1.0),
}


def _get_mesh_children(obj):
    """Recursively collect all MESH-type descendants of obj."""
    meshes = []
    if obj.type == 'MESH' and obj.data:
        meshes.append(obj)
    for child in obj.children:
        meshes.extend(_get_mesh_children(child))
    return meshes


def _is_hierarchy_hidden(obj, original_hide_render=None):
    """Walk up the parent chain; True if any ancestor has hide_render=True."""
    curr = obj
    while curr:
        if original_hide_render is not None and curr in original_hide_render:
            if original_hide_render[curr]:
                return True
        elif curr.hide_render:
            return True
        curr = curr.parent
    return False


def _get_or_create_emission_material(color_name):
    """Create/get a pure-emission material for the ID pass render."""
    rgba = IDENTITY_COLORS.get(color_name.lower(), (0.6, 0.6, 0.6, 1.0))
    mat_name = f"CineNodeIdPass_EMISSION_{color_name.upper()}"
    if mat_name in bpy.data.materials:
        return bpy.data.materials[mat_name]
    mat = bpy.data.materials.new(mat_name)
    mat.diffuse_color = rgba
    if mat.node_tree is None and hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    output = nodes.new('ShaderNodeOutputMaterial')
    emit = nodes.new('ShaderNodeEmission')
    if 'Color' in emit.inputs:
        emit.inputs['Color'].default_value = rgba
    else:
        emit.inputs[0].default_value = rgba
    if 'Strength' in emit.inputs:
        emit.inputs['Strength'].default_value = 1.0
    else:
        emit.inputs[1].default_value = 1.0
    mat.node_tree.links.new(emit.outputs[0], output.inputs[0])
    return mat


def _get_or_create_holdout_material():
    """Create/get a holdout material so foreground set geometry occludes characters in ID passes."""
    mat_name = "CineNodeIdPass_HOLDOUT"
    if mat_name in bpy.data.materials:
        return bpy.data.materials[mat_name]
    mat = bpy.data.materials.new(mat_name)
    if mat.node_tree is None and hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    output = nodes.new('ShaderNodeOutputMaterial')
    holdout = nodes.new('ShaderNodeHoldout')
    mat.node_tree.links.new(holdout.outputs[0], output.inputs[0])
    return mat


def _get_camera_fov_tans(cam_obj):
    """Calculate horizontal and vertical FOV tangents for the camera."""
    cam_data = cam_obj.data
    focal_length = cam_data.lens
    sensor_width = cam_data.sensor_width
    rx = bpy.context.scene.render.resolution_x
    ry = bpy.context.scene.render.resolution_y
    aspect_ratio = rx / ry if rx and ry else 16.0 / 9.0
    if aspect_ratio >= 1.0:
        tan_x = (sensor_width / 2.0) / focal_length
        tan_y = tan_x / aspect_ratio
    else:
        tan_y = (sensor_width / 2.0) / focal_length
        tan_x = tan_y * aspect_ratio
    return tan_x, tan_y
def get_or_create_depth_material():
    """Create or get the standard CineNode camera depth gradient material."""
    mat_name = "CineNodeDepthMaterial"
    if mat_name in bpy.data.materials:
        return bpy.data.materials[mat_name]

    mat = bpy.data.materials.new(mat_name)
    if mat.node_tree is None and hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()

    output = nodes.new('ShaderNodeOutputMaterial')
    emit = nodes.new('ShaderNodeEmission')
    cam_data = nodes.new('ShaderNodeCameraData')

    map_range = nodes.new('ShaderNodeMapRange')
    map_range.inputs[1].default_value = 0.1
    map_range.inputs[2].default_value = 10.0
    map_range.inputs[3].default_value = 1.0
    map_range.inputs[4].default_value = 0.0

    mat.node_tree.links.new(cam_data.outputs['View Distance'], map_range.inputs[0])
    mat.node_tree.links.new(map_range.outputs[0], emit.inputs[0])
    mat.node_tree.links.new(emit.outputs[0], output.inputs[0])

    return mat


def _infer_mannequin_color_from_materials(obj):
    """Infer mannequin color from mesh material names or node colors.

    Scans all MESH descendants for materials named like 'CineNodeIdPass_RED',
    matching diffuse_color, or BSDF Principled base_color. Returns the color
    name (e.g., 'green') or None.
    """
    color_keywords = list(IDENTITY_COLORS.keys())
    meshes = [obj] if obj.type == 'MESH' else []
    meshes.extend([c for c in obj.children_recursive if c.type == 'MESH'])

    for mesh_obj in meshes:
        if not mesh_obj.data or not mesh_obj.data.materials:
            continue
        for mat in mesh_obj.data.materials:
            if not mat:
                continue
            mat_name_upper = mat.name.upper()
            # Check for CineNodeIdPass_COLOR pattern
            for color in color_keywords:
                if color.upper() in mat_name_upper and "IDPASS" in mat_name_upper.replace(" ", "").replace("_", ""):
                    return color
            # Check diffuse_color RGBA
            dc = mat.diffuse_color
            for color, rgba in IDENTITY_COLORS.items():
                if abs(dc[0] - rgba[0]) < 0.15 and abs(dc[1] - rgba[1]) < 0.15 and abs(dc[2] - rgba[2]) < 0.15:
                    return color
            # Check BSDF Principled node base_color (for manually colored mannequins)
            if mat.node_tree:
                for node in mat.node_tree.nodes:
                    if node.type == 'BSDF_PRINCIPLED':
                        bc = node.inputs[0].default_value
                        for color, rgba in IDENTITY_COLORS.items():
                            if abs(bc[0] - rgba[0]) < 0.15 and abs(bc[1] - rgba[1]) < 0.15 and abs(bc[2] - rgba[2]) < 0.15:
                                return color
    return None


def _lookup_char_map(mapping, cid, fallback_name=None):
    """Case-insensitive lookup in a character_id keyed dict."""
    if not isinstance(mapping, dict):
        return None
    if cid in mapping and mapping[cid]:
        return mapping[cid]
    if fallback_name and fallback_name in mapping and mapping[fallback_name]:
        return mapping[fallback_name]
    targets = {str(cid or "").strip().upper()}
    if fallback_name:
        targets.add(str(fallback_name).strip().upper())
    for k, v in mapping.items():
        if str(k).strip().upper() in targets and v:
            return v
    return None


def _build_characters_in_frame(cam_obj, shot_character_postures=None, shot_character_poses=None):
    """Detect which character mannequins are visible in the camera frustum.

    Iterates all Blender objects that have a 'mannequin_color' custom property
    (set by director_setup.py). For each, projects its bounding box into camera
    space to determine visibility, screen side, facing direction, and depth.

    Returns a list of dicts compatible with MannequinEditor's expected format.
    """
    cam_mat_inv = cam_obj.matrix_world.inverted()
    tan_x, tan_y = _get_camera_fov_tans(cam_obj)
    # Pad by 15% to avoid clipping characters partially visible at edges
    half_fov_tan = tan_x * 1.15
    half_fov_tan_y = tan_y * 1.15

    characters = []

    # Collect all root character objects.
    # Primary: objects with mannequin_color custom property (set by neutral_actor_spawner).
    # Fallback: objects named Char_* that may have been manually placed without the property.
    char_roots = []
    seen_names = set()
    for obj in bpy.data.objects:
        color = obj.get("mannequin_color", "")
        if color:
            char_roots.append(obj)
            seen_names.add(obj.name)

    # Fallback: detect Char_* named objects without mannequin_color and infer color from materials
    child_suffixes = ('.rig', '.mesh', '.bone_shape')
    for obj in bpy.data.objects:
        if obj.name in seen_names:
            continue
        if not obj.name.startswith("Char_"):
            continue
        # Skip objects that are clearly sub-objects (e.g., Char_X.rig, Char_X.mesh)
        if any(sfx in obj.name for sfx in child_suffixes):
            continue
        # Skip objects whose parent chain includes an already-detected root
        is_child = False
        curr = obj.parent
        while curr:
            if curr.name in seen_names:
                is_child = True
                break
            curr = curr.parent
        if is_child:
            continue
        # Infer mannequin_color from mesh material names (CineNodeIdPass_RED, etc.)
        inferred_color = _infer_mannequin_color_from_materials(obj)
        if inferred_color:
            obj["mannequin_color"] = inferred_color
            # Also set character_id from name if missing
            if not obj.get("character_id"):
                obj["character_id"] = obj.name.replace("Char_", "")
            char_roots.append(obj)
            seen_names.add(obj.name)
            print(f"  [CharDetect] Inferred mannequin_color={inferred_color!r} for {obj.name} from materials")

    print(f"  [CharDetect] Found {len(char_roots)} character root(s): {[(o.name, o.get('mannequin_color',''), o.get('character_id','')) for o in char_roots]}")

    active_char_positions = {}
    active_char_eye_positions = {}
    active_char_postures = {}
    for o in char_roots:
        if _is_hierarchy_hidden(o):
            continue
        cid_o = o.get("character_id", o.name)
        arm_o = next((c for c in o.children_recursive if c.type == 'ARMATURE' and not _is_hierarchy_hidden(c)), None)
        mesh_o = next((c for c in o.children_recursive if c.type == 'MESH' and not _is_hierarchy_hidden(c)), None)
        t_o = arm_o or mesh_o or o
        pos_o = t_o.matrix_world.translation.copy()
        active_char_positions[cid_o] = pos_o
        p_o = o.get("posture")
        if not p_o:
            for child in o.children_recursive:
                if "posture" in child and child["posture"]:
                    p_o = child["posture"]
                    break
        if not p_o and shot_character_postures:
            p_o = shot_character_postures.get(cid_o) or shot_character_postures.get(o.name.replace("Char_", ""))
        p_o = str(p_o or "standing").lower()
        active_char_postures[cid_o] = p_o
        fallback_cid_o = o.name.replace("Char_", "")
        if shot_character_poses is not None:
            pose_o = _lookup_char_map(shot_character_poses, cid_o, fallback_cid_o)
        else:
            pose_o = o.get("active_pose_id") or None
        is_lying_o = (p_o == "lying") or (bool(pose_o) and str(pose_o).lower().startswith("lying_"))
        if is_lying_o:
            eye_pos_o = None
            if arm_o is not None and getattr(arm_o, "pose", None) is not None:
                eye_l_o = arm_o.pose.bones.get("eye.L") or arm_o.pose.bones.get("left_eye") or arm_o.pose.bones.get("mixamorig:LeftEye")
                eye_r_o = arm_o.pose.bones.get("eye.R") or arm_o.pose.bones.get("right_eye") or arm_o.pose.bones.get("mixamorig:RightEye")
                if eye_l_o and eye_r_o:
                    eye_pos_o = ((arm_o.matrix_world @ eye_l_o.head) + (arm_o.matrix_world @ eye_r_o.head)) / 2.0
                else:
                    head_b_o = arm_o.pose.bones.get("head") or arm_o.pose.bones.get("mixamorig:Head") or arm_o.pose.bones.get("Head")
                    if head_b_o:
                        eye_pos_o = (arm_o.matrix_world @ head_b_o.head) + Vector((0.0, 0.0, 0.05))
            active_char_eye_positions[cid_o] = eye_pos_o if eye_pos_o is not None else (pos_o + Vector((0.0, 0.0, 0.18)))
        else:
            if p_o in ("sitting", "seated"):
                if o.get("hip_z_override") is not None:
                    eye_z_off = float(o.get("hip_z_override")) + 0.74
                elif pos_o.z < -0.05:
                    eye_z_off = 1.57
                else:
                    eye_z_off = 1.24
            else:
                eye_z_off = 1.68
            active_char_eye_positions[cid_o] = pos_o + Vector((0.0, 0.0, eye_z_off))

    for actor_obj in char_roots:
        char_id_dbg = actor_obj.get("character_id", actor_obj.name)
        color_dbg = actor_obj.get("mannequin_color", "")

        if _is_hierarchy_hidden(actor_obj):
            print(f"  [CharDetect] SKIP {char_id_dbg} ({color_dbg}): hierarchy hidden")
            continue

        mannequin_color = actor_obj.get("mannequin_color", "")
        character_id = actor_obj.get("character_id", actor_obj.name)

        # Collect mesh bounding box corners
        mesh_objs = [c for c in actor_obj.children_recursive if c.type == 'MESH' and not _is_hierarchy_hidden(c)]
        if not mesh_objs and actor_obj.type == 'MESH':
            mesh_objs = [actor_obj]
        if not mesh_objs:
            print(f"  [CharDetect] SKIP {char_id_dbg} ({color_dbg}): no mesh children (type={actor_obj.type}, children_recursive={len(list(actor_obj.children_recursive))})")
            continue

        world_corners = []
        for m in mesh_objs:
            for corner in m.bound_box:
                world_corners.append(m.matrix_world @ Vector(corner))

        local_corners = [cam_mat_inv @ corner for corner in world_corners]

        # Must have some corners in front of camera
        in_front = [c for c in local_corners if c.z < -0.05]
        if not in_front:
            print(f"  [CharDetect] SKIP {char_id_dbg} ({color_dbg}): no corners in front of camera")
            continue

        # Project to screen coordinates
        exact_tan_x, exact_tan_y = _get_camera_fov_tans(cam_obj)
        # Project to screen coordinates using official world_to_camera_view (accurate across all aspect ratios including 9:16)
        screen_xs = []
        screen_ys = []
        for c in local_corners:
            if c.z >= 0:
                continue
            z_abs = abs(c.z)
            sx = 0.5 + (c.x / (z_abs * exact_tan_x)) * 0.5
            sy = 0.5 + (c.y / (z_abs * exact_tan_y)) * 0.5
            screen_xs.append(sx)
            screen_ys.append(sy)
        scene = bpy.context.scene
        for corner in world_corners:
            proj = world_to_camera_view(scene, cam_obj, corner)
            if proj.z > 0.05:
                screen_xs.append(proj.x)
                screen_ys.append(proj.y)

        if not screen_xs or not screen_ys:
            continue

        x_min = max(0.0, min(1.0, min(screen_xs)))
        x_max = max(0.0, min(1.0, max(screen_xs)))
        y_min_proj = min(screen_ys)
        y_max_proj = max(screen_ys)
        box_ymin = max(0.0, min(1.0, 1.0 - y_max_proj))
        box_ymax = max(0.0, min(1.0, 1.0 - y_min_proj))

        visible_width = x_max - x_min
        visible_height = box_ymax - box_ymin
        if visible_width < 0.015 or visible_height < 0.015:
            print(f"  [CharDetect] SKIP {char_id_dbg} ({color_dbg}): too small (w={visible_width:.4f}, h={visible_height:.4f})")
            continue

        box_2d = [round(x_min, 4), round(box_ymin, 4), round(x_max, 4), round(box_ymax, 4)]

        # Screen side
        actor_local_center = sum(local_corners, Vector((0, 0, 0))) / float(len(local_corners))
        screen_center_x = 0.5 * (x_min + x_max)
        if abs(actor_local_center.x) < 0.15 or (0.38 <= screen_center_x <= 0.62):
            screen_side = "center"
        elif actor_local_center.x > 0:
            screen_side = "right"
        else:
            screen_side = "left"

        # Resolve true transform object (prefer child Armature or Mesh if actor_obj is an Empty)
        armature_obj = next((c for c in actor_obj.children_recursive if c.type == 'ARMATURE' and not _is_hierarchy_hidden(c)), None)
        mesh_primary = next((c for c in actor_obj.children_recursive if c.type == 'MESH' and not _is_hierarchy_hidden(c)), None)
        trans_obj = armature_obj or mesh_primary or actor_obj

        # Skip off-axis actors whose head/spine axis is outside the frame and only an inflated bound_box corner clips the border
        head_world = trans_obj.matrix_world.translation + Vector((0.0, 0.0, 1.35))
        head_proj = world_to_camera_view(scene, cam_obj, head_world)
        is_border_clipped_box = (x_min <= 0.005 or x_max >= 0.995) and visible_width < 0.16
        if is_border_clipped_box and (head_proj.z <= 0.05 or head_proj.x < -0.01 or head_proj.x > 1.01):
            print(
                f"  [CharDetect] SKIP {char_id_dbg} ({color_dbg}): off-screen head/spine (proj_x={head_proj.x:.3f}) "
                f"with border-clipped bound_box (w={visible_width:.4f})"
            )
            continue

        # Facing camera — actor mesh/armature faces -Y in local space
        actor_fwd = (trans_obj.matrix_world.to_3x3() @ Vector((0, -1, 0))).normalized()
        head_yaw_offset_deg = float(
            trans_obj.get("head_look_yaw_offset_deg", actor_obj.get("head_look_yaw_offset_deg", 0.0)) or 0.0
        )
        head_pitch_deg = float(
            trans_obj.get("head_look_pitch_deg", actor_obj.get("head_look_pitch_deg", 0.0)) or 0.0
        )
        if abs(head_yaw_offset_deg) < 0.01 and armature_obj and getattr(armature_obj, "pose", None):
            summed_yaw_rad = 0.0
            for candidate_group in (
                ("spine01",),
                ("neck01",),
                ("neck02", "neck", "mixamorig:Neck", "Neck"),
                ("head", "mixamorig:Head", "Head"),
            ):
                for bname in candidate_group:
                    pb = armature_obj.pose.bones.get(bname)
                    if pb is not None:
                        eul = pb.matrix_basis.to_euler()
                        bone_yaw_rad = eul.y if abs(eul.y) >= abs(eul.z) else eul.z
                        summed_yaw_rad += bone_yaw_rad
                        break
            if abs(summed_yaw_rad) > 0.01:
                head_yaw_offset_deg = math.degrees(summed_yaw_rad)
        if abs(head_yaw_offset_deg) > 0.01:
            rad_off = math.radians(head_yaw_offset_deg)
            cos_o, sin_o = math.cos(rad_off), math.sin(rad_off)
            actor_fwd = Vector((
                actor_fwd.x * cos_o - actor_fwd.y * sin_o,
                actor_fwd.x * sin_o + actor_fwd.y * cos_o,
                actor_fwd.z,
            )).normalized()

        cam_dir = (cam_obj.matrix_world.translation - trans_obj.matrix_world.translation).normalized()
        cam_dir_xy = Vector((cam_dir.x, cam_dir.y, 0))
        actor_fwd_xy = Vector((actor_fwd.x, actor_fwd.y, 0))
        ray_dot = 1.0
        if cam_dir_xy.length > 0.001 and actor_fwd_xy.length > 0.001:
            cam_dir_xy.normalize()
            actor_fwd_xy.normalize()
            ray_dot = actor_fwd_xy.dot(cam_dir_xy)
            facing_camera = ray_dot > 0.0
        else:
            facing_camera = True

        # Facing direction in camera space (use 15.0 deg threshold so ~20-25 deg conversational head turns retain left/right direction)
        fwd_cam = cam_mat_inv.to_3x3() @ actor_fwd
        yaw_deg = math.degrees(math.atan2(fwd_cam.x, fwd_cam.z))
        if -15.0 <= yaw_deg <= 15.0:
            facing_direction = "frontal torso view (chest angled forward, eyes directed off-axis — NOT looking into the camera lens)"
        elif -67.5 <= yaw_deg < -15.0:
            facing_direction = "three-quarter front-left (angled 3/4 toward the left edge of the frame / to the character's own right, front chest and 3/4 face visible, looking off-camera left)"
        elif 15.0 < yaw_deg <= 67.5:
            facing_direction = "three-quarter front-right (angled 3/4 toward the right edge of the frame / to the character's own left, front chest and 3/4 face visible, looking off-camera right)"
        elif -112.5 <= yaw_deg < -67.5:
            facing_direction = (
                "three-quarter back-left (facing back-left away from camera, rear 3/4 view)"
                if ray_dot < -0.25
                else "facing left (side profile)"
            )
        elif 67.5 < yaw_deg <= 112.5:
            facing_direction = (
                "three-quarter back-right (facing back-right away from camera, rear 3/4 view)"
                if ray_dot < -0.25
                else "facing right (side profile)"
            )
        elif -157.5 <= yaw_deg < -112.5:
            facing_direction = "three-quarter back-left (facing back-left away from camera, rear 3/4 view)"
        elif 112.5 < yaw_deg <= 157.5:
            facing_direction = "three-quarter back-right (facing back-right away from camera, rear 3/4 view)"
        else:
            facing_direction = "facing backward (away from camera, back to camera)"

        # Compute 3D ground-truth partner_screen_direction in active camera space
        actor_world_pos = trans_obj.matrix_world.translation
        other_positions = [pos for cid_other, pos in active_char_positions.items() if cid_other != character_id]
        if other_positions:
            nearest_partner_pos = min(other_positions, key=lambda p: (p - actor_world_pos).length)
            to_partner_cam = cam_mat_inv.to_3x3() @ (nearest_partner_pos - actor_world_pos)
            if to_partner_cam.x < -0.05:
                partner_screen_direction = "frame_left"
            elif to_partner_cam.x > 0.05:
                partner_screen_direction = "frame_right"
            else:
                partner_screen_direction = "frame_left" if fwd_cam.x < -0.05 else ("frame_right" if fwd_cam.x > 0.05 else "center")
        else:
            partner_screen_direction = "frame_left" if fwd_cam.x < -0.10 else ("frame_right" if fwd_cam.x > 0.10 else "center")

        # Depth (z_local)
        z_local = round(actor_local_center.z, 3)

        # Posture Priority:
        # 1. Explicit custom property on Blender object (or any child in its hierarchy)
        posture = actor_obj.get("posture")
        if not posture:
            for child in actor_obj.children_recursive:
                if "posture" in child and child["posture"]:
                    posture = child["posture"]
                    break

        # 2. Script-derived posture from director_sequence.json
        if not posture and shot_character_postures:
            posture = shot_character_postures.get(character_id) or shot_character_postures.get(actor_obj.name.replace("Char_", ""))

        # 3. Fallback
        if not posture:
            posture = "standing"

        # Compute vertical eyeline pitch toward conversation partner (seated vs standing height delta)
        self_eye_pos = active_char_eye_positions.get(character_id)
        other_eye_entries = [(cid_other, epos) for cid_other, epos in active_char_eye_positions.items() if cid_other != character_id]
        gaze_pitch_deg = head_pitch_deg
        partner_vertical_direction = "level"
        if self_eye_pos is not None and other_eye_entries:
            nearest_cid, nearest_eye_pos = min(other_eye_entries, key=lambda item: (item[1] - self_eye_pos).length)
            delta_eye = nearest_eye_pos - self_eye_pos
            horiz_dist = max(0.35, math.hypot(delta_eye.x, delta_eye.y))
            if abs(gaze_pitch_deg) < 0.1 and abs(delta_eye.z) > 0.18:
                gaze_pitch_deg = max(-16.0, min(16.0, math.degrees(math.atan2(delta_eye.z, horiz_dist))))
            if delta_eye.z > 0.18 or gaze_pitch_deg > 3.5:
                partner_vertical_direction = "upward"
            elif delta_eye.z < -0.18 or gaze_pitch_deg < -3.5:
                partner_vertical_direction = "downward"
        elif shot_character_postures:
            self_posture_norm = "sitting" if str(posture).lower() in ("sitting", "seated") else "standing"
            for cid_other, p_other in shot_character_postures.items():
                if str(cid_other).upper() == str(character_id).upper():
                    continue
                other_posture_norm = "sitting" if str(p_other).lower() in ("sitting", "seated") else "standing"
                if self_posture_norm == "sitting" and other_posture_norm == "standing":
                    partner_vertical_direction = "upward"
                    if abs(gaze_pitch_deg) < 0.1:
                        gaze_pitch_deg = 10.0
                elif self_posture_norm == "standing" and other_posture_norm == "sitting":
                    partner_vertical_direction = "downward"
                    if abs(gaze_pitch_deg) < 0.1:
                        gaze_pitch_deg = -10.0
                break

        if shot_character_poses is not None:
            pose_id = _lookup_char_map(shot_character_poses, character_id, actor_obj.name.replace("Char_", ""))
        else:
            pose_id = actor_obj.get("active_pose_id") or None
        if pose_id is not None:
            pose_id = str(pose_id).strip() or None

        characters.append({
            "character_id": character_id,
            "actor_role": actor_obj.get("actor_role", ""),
            "role_in_shot": "subject",
            "screen_side": screen_side,
            "facing_camera": facing_camera,
            "facing_direction": facing_direction,
            "yaw_deg": round(yaw_deg, 1),
            "gaze_pitch_deg": round(gaze_pitch_deg, 1),
            "partner_screen_direction": partner_screen_direction,
            "partner_vertical_direction": partner_vertical_direction,
            "mannequin_color": mannequin_color,
            "posture": posture,
            **({"pose_id": pose_id} if pose_id else {}),
            "z_local": z_local,
            "box_2d": box_2d,
        })

    # Sort left-to-right for stable ordering
    side_order = {"left": 0, "center": 1, "right": 2}
    characters.sort(key=lambda c: side_order.get(c["screen_side"], 1))
    return characters


def classify_screen_edge_from_cam_delta(vx, vy):
    """Maps a camera-space XY offset vector (+x=right, +y=top) into an 8-sector screen edge label."""
    mag = math.hypot(float(vx), float(vy))
    if mag < 1e-4:
        return "bottom"
    nx = float(vx) / mag
    ny = float(vy) / mag
    # cos(67.5 deg) = sin(22.5 deg) ~= 0.38268 divides the circle into 8 equal 45-deg sectors
    horiz = "right" if nx >= 0.3827 else ("left" if nx <= -0.3827 else "")
    vert = "top" if ny >= 0.3827 else ("bottom" if ny <= -0.3827 else "")
    if vert and horiz:
        return f"{vert}_{horiz}"
    return vert or horiz or "bottom"


def compute_offscreen_screen_edge(char_cam, focus_cam):
    """Computes the camera-projected 2D screen entry edge from camera-local coordinates."""
    cx, cy, cz = float(char_cam[0]), float(char_cam[1]), float(char_cam[2])
    fx, fy, fz = float(focus_cam[0]), float(focus_cam[1]), float(focus_cam[2])
    if cz < -0.05 and fz < -0.05:
        du = (cx / -cz) - (fx / -fz)
        dv = (cy / -cz) - (fy / -fz)
        return classify_screen_edge_from_cam_delta(du, dv)
    return classify_screen_edge_from_cam_delta(cx - fx, cy - fy)


def _resolve_actor_upper_torso_world_pos(root_obj, trans_obj, posture):
    """Returns evaluated world-space upper-torso/shoulder position for offscreen edge projection."""
    # Blender skips updating matrix_world on viewport-hidden actors during INSERT shots, leaving
    # matrix_world stale at spawn origin while root_obj.location holds the keyframed beat position.
    if getattr(root_obj, "hide_viewport", False) or (
        trans_obj.matrix_world.translation.length < 0.01 and root_obj.location.length > 0.01
    ):
        origin = root_obj.location.copy()
        if posture == "sitting":
            z_off = 1.38 if origin.z < -0.1 else 0.95
        else:
            z_off = 1.25
        return Vector((origin.x, origin.y, origin.z + z_off))
    meshes = [c for c in getattr(root_obj, "children_recursive", []) if getattr(c, "type", None) == 'MESH']
    if getattr(root_obj, "type", None) == 'MESH':
        meshes = [root_obj] + meshes
    zs = []
    xs = []
    ys = []
    for m in meshes:
        if not getattr(m, "bound_box", None):
            continue
        mw = m.matrix_world
        for co in m.bound_box:
            wp = mw @ Vector(co)
            xs.append(wp.x)
            ys.append(wp.y)
            zs.append(wp.z)
    origin = trans_obj.matrix_world.translation
    if zs:
        cx = 0.5 * (min(xs) + max(xs))
        cy = 0.5 * (min(ys) + max(ys))
        shoulder_z = max(zs) - 0.34
        return Vector((cx, cy, shoulder_z))
    if posture == "sitting":
        z_off = 1.38 if origin.z < -0.1 else 0.95
    else:
        z_off = 1.25
    return origin + Vector((0.0, 0.0, z_off))


def _build_offscreen_character_directions(
    cam_obj,
    chars_in_frame=None,
    props_in_frame=None,
    shot_character_postures=None,
    beat_postures=None,
):
    """Computes camera-relative screen entry edges for characters not detected in `chars_in_frame`."""
    if not bpy or cam_obj is None or Vector is None:
        return {}

    visible_ids = {
        str(c.get("character_id") or "").strip().upper()
        for c in (chars_in_frame or [])
        if str(c.get("character_id") or "").strip()
    }

    char_roots = []
    seen_names = set()
    for obj in bpy.data.objects:
        if obj.get("mannequin_color", ""):
            char_roots.append(obj)
            seen_names.add(obj.name)

    child_suffixes = ('.rig', '.mesh', '.bone_shape')
    for obj in bpy.data.objects:
        if obj.name in seen_names or not obj.name.startswith("Char_"):
            continue
        if any(sfx in obj.name for sfx in child_suffixes):
            continue
        is_child = False
        curr = obj.parent
        while curr:
            if curr.name in seen_names:
                is_child = True
                break
            curr = curr.parent
        if not is_child:
            char_roots.append(obj)
            seen_names.add(obj.name)

    grouped = {}
    for root in char_roots:
        explicit_cid = root.get("character_id")
        if explicit_cid:
            cid = str(explicit_cid).strip().upper()
        else:
            name_base = root.name[5:] if root.name.startswith("Char_") else root.name
            cid = re.sub(r"_(?:sitting|seated|standing)(?:\.\d+)?$", "", name_base, flags=re.IGNORECASE).strip().upper()
        if not cid or cid in visible_ids:
            continue
        grouped.setdefault(cid, []).append(root)

    if not grouped:
        return {}

    shot_p_norm = {
        str(k).strip().upper(): ("sitting" if str(v).strip().lower() in ("sitting", "seated") else "standing")
        for k, v in (shot_character_postures or {}).items()
        if str(k).strip()
    }
    beat_p_norm = {
        str(k).strip().upper(): ("sitting" if str(v).strip().lower() in ("sitting", "seated") else "standing")
        for k, v in (beat_postures or {}).items()
        if str(k).strip()
    }

    def _root_posture(r_obj):
        raw_p = r_obj.get("posture")
        if not raw_p:
            for ch in r_obj.children_recursive:
                if ch.get("posture"):
                    raw_p = ch.get("posture")
                    break
        if not raw_p and ("_sitting" in r_obj.name.lower() or "_seated" in r_obj.name.lower()):
            raw_p = "sitting"
        return "sitting" if str(raw_p or "standing").strip().lower() in ("sitting", "seated") else "standing"

    def _resolve_trans_obj(r_obj):
        arm = next((c for c in r_obj.children_recursive if c.type == 'ARMATURE'), None)
        mesh = next((c for c in r_obj.children_recursive if c.type == 'MESH'), None)
        return arm or mesh or r_obj

    focus_world = None
    dof_cfg = getattr(getattr(cam_obj, "data", None), "dof", None)
    focus_obj = getattr(dof_cfg, "focus_object", None) if dof_cfg else None
    if focus_obj is not None:
        focus_world = focus_obj.matrix_world.translation.copy()
    elif props_in_frame:
        pobj = _find_prop_object(props_in_frame[0].get("prop_id"))
        if pobj is not None:
            pmeshes = [c for c in getattr(pobj, "children_recursive", []) if c.type == 'MESH']
            if pobj.type == 'MESH':
                pmeshes = [pobj] + pmeshes
            if pmeshes:
                corners = [m.matrix_world @ Vector(co) for m in pmeshes for co in m.bound_box]
                focus_world = sum(corners, Vector((0.0, 0.0, 0.0))) / float(len(corners))
            else:
                focus_world = pobj.matrix_world.translation.copy()
    if focus_world is None:
        focus_dist = max(0.5, float(getattr(dof_cfg, "focus_distance", 1.0) or 1.0))
        focus_world = cam_obj.matrix_world.translation + (cam_obj.matrix_world.to_3x3() @ Vector((0.0, 0.0, -focus_dist)))

    cam_mat_inv = cam_obj.matrix_world.inverted()
    focus_cam = cam_mat_inv @ focus_world
    directions = {}
    for cid, candidates in sorted(grouped.items()):
        desired_p = shot_p_norm.get(cid) or beat_p_norm.get(cid) or "standing"
        chosen = next((c for c in candidates if _root_posture(c) == desired_p), None)
        if chosen is None:
            chosen = max(
                candidates,
                key=lambda c: math.hypot(
                    _resolve_trans_obj(c).matrix_world.translation.x,
                    _resolve_trans_obj(c).matrix_world.translation.y,
                ),
            )
        actual_p = desired_p if _root_posture(chosen) == desired_p else _root_posture(chosen)
        trans_obj = _resolve_trans_obj(chosen)
        char_world = _resolve_actor_upper_torso_world_pos(chosen, trans_obj, actual_p)
        char_cam = cam_mat_inv @ char_world
        directions[cid] = {
            "screen_edge": compute_offscreen_screen_edge(char_cam, focus_cam),
            "posture": actual_p,
        }
    return directions


PROP_ALIASES = {
    "packed_luggage": ["packed_luggage", "leathersuitcase", "suitcase", "duffelbag", "luggage", "bags", "bag"],
    "trench_coat": ["trench_coat", "coat", "coatrackbar", "coatpeg", "jacket", "overcoat"],
    "crystal_decanter": ["crystal_decanter", "wiskey_decanter", "whiskey_decanter", "decanter", "delkarafelglas", "tumblerglass", "bottle", "glass"],
    "throw_pillows": ["throw_pillows", "pillowbottom", "pillowtop", "pillow", "cushion"],
    "suitcases": ["packed_luggage", "leathersuitcase", "suitcase", "duffelbag", "luggage"],
    "decanter": ["crystal_decanter", "wiskey_decanter", "whiskey_decanter", "decanter", "delkarafelglas"],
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
_GENERIC_PROP_MODIFIER_TOKENS = frozenset({
    "leather", "silver", "gold", "box", "case", "monitor", "table", "desk",
    "bench", "chair", "lamp", "press", "paper", "plastic", "glass", "notebook", "folder",
})


def _is_non_prop_helper_object(o):
    """Returns True if `o` is a camera, light, armature, character rig/mesh, camera focus/target empty, action zone, architectural fixture, or non-prop ceiling/shell fixture."""
    if o.type in ('CAMERA', 'LIGHT', 'ARMATURE'):
        return True
    name = o.name or ""
    name_low = name.lower()
    if name.startswith(("CAM_", "Char_", "Human", "Armature")) or "bone_shape" in name_low:
        return True
    if name_low.startswith(("anchor_cam_", "anchor_target_", "zone_")) or name_low.endswith("_zone"):
        return True
    if re.search(r'_(fp|ft)(\.\d+)?$', name_low):
        return True
    if o.get("is_action_zone") or o.get("is_surface_anchor"):
        return True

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


def _find_prop_object(prop_id):
    """Locate the Blender object corresponding to a sequence prop ID."""
    if not prop_id or not bpy:
        return None
    clean_id = re.sub(r'^(prop_|hero_prop_|hero_)', '', prop_id.lower().strip())
    clean_id_no_sep = clean_id.replace('_', '').replace(' ', '')

    # Pass 1: exact stripped name match (preferring objects with mesh geometry)
    for prefer_mesh in (True, False):
        for o in bpy.data.objects:
            if _is_non_prop_helper_object(o):
                continue
            has_mesh = (o.type == 'MESH') or any(c.type == 'MESH' for c in getattr(o, "children_recursive", []))
            if prefer_mesh and not has_mesh:
                continue
            o_clean = re.sub(r'^(prop_|hero_prop_|hero_)', '', o.name.lower().strip())
            if o_clean == clean_id or o_clean.replace('_', '').replace(' ', '') == clean_id_no_sep:
                return o

    # Pass 2: alias table match (standing-set sidecar + custom properties + fallback)
    alias_list = _get_prop_aliases(clean_id)
    for alias in alias_list:
        alias_no_sep = alias.lower().replace('_', '').replace(' ', '')
        alias_tokens = _tokenize_prop_words(alias)
        for o in bpy.data.objects:
            if _is_non_prop_helper_object(o):
                continue
            o_clean = o.name.lower().replace('_', '').replace(' ', '')
            o_tokens = set(_tokenize_prop_words(o.name)) | set(_tokenize_prop_words(o.get("snap_name", "")))
            if (len(alias_no_sep) >= 5 and alias_no_sep in o_clean) or (
                alias_tokens and all(_prop_token_matches(t, o_tokens) for t in alias_tokens)
            ):
                return o

    # Pass 3: whole-word token overlap scoring (preferring Hero_* and mesh objects)
    words = [w for w in _tokenize_prop_words(clean_id) if len(w) >= 3]
    best_match = None
    best_score = 0.0
    for o in bpy.data.objects:
        if _is_non_prop_helper_object(o):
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
            if len(words) >= 2 and len(matched_words) < 2:
                distinctive = [
                    w for w in matched_words
                    if w not in _STRUCTURAL_SUBPART_TOKENS and w not in _GENERIC_PROP_MODIFIER_TOKENS
                ]
                if not distinctive:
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

    return best_match if best_score > 0 else None


def _enhance_glass_prop_materials(sequence_props=None):
    """Upgrades ultra-low-alpha transparent glassware prop materials in the scene with a grazing-angle
    Fresnel silhouette ramp so crystal decanters and wine glasses render with a visible contour in EEVEE.
    """
    if not bpy:
        return
    prop_objs = []
    if sequence_props:
        for prop_entry in sequence_props:
            if isinstance(prop_entry, dict) and prop_entry.get("is_motif"):
                continue
            prop_id = prop_entry.get("id") if isinstance(prop_entry, dict) else str(prop_entry)
            obj = _find_prop_object(prop_id)
            if obj is not None:
                prop_objs.append(obj)
    for o in bpy.data.objects:
        if any(k in o.name.lower() for k in ("decanter", "carafe", "wine_glass", "wineglass", "goblet", "tumbler")):
            if o not in prop_objs:
                prop_objs.append(o)

    for prop_obj in prop_objs:
        mesh_objs = [c for c in getattr(prop_obj, "children_recursive", []) if c.type == 'MESH']
        if prop_obj.type == 'MESH':
            mesh_objs = [prop_obj] + mesh_objs
        for m in mesh_objs:
            if any(k in m.name.lower() for k in ("wine_fill", "liquid", "ruby")):
                continue
            for mat in getattr(m.data, "materials", []):
                if not mat or not mat.node_tree:
                    continue
                mat_lower = mat.name.lower()
                if any(w in mat_lower for w in ("window", "pane", "curtain", "porthole", "transom", "partition", "door", "wine", "ruby")):
                    continue
                nt = mat.node_tree
                if "GlassProp_SilhouetteRamp" in nt.nodes:
                    continue
                bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
                if not bsdf or "Alpha" not in bsdf.inputs:
                    continue
                cur_alpha = float(bsdf.inputs["Alpha"].default_value)
                if cur_alpha > 0.38:
                    continue
                base_alpha = max(0.24, min(cur_alpha if cur_alpha > 0 else 0.24, 0.35))
                bsdf.inputs["Alpha"].default_value = base_alpha
                if "IOR" in bsdf.inputs:
                    bsdf.inputs["IOR"].default_value = 1.52
                layer_wt = nt.nodes.new("ShaderNodeLayerWeight")
                layer_wt.name = "GlassProp_LayerWeight"
                layer_wt.inputs["Blend"].default_value = 0.35
                alpha_ramp = nt.nodes.new("ShaderNodeValToRGB")
                alpha_ramp.name = "GlassProp_SilhouetteRamp"
                alpha_ramp.color_ramp.elements[0].position = 0.08
                alpha_ramp.color_ramp.elements[0].color = (base_alpha, base_alpha, base_alpha, 1.0)
                alpha_ramp.color_ramp.elements[1].position = 0.82
                alpha_ramp.color_ramp.elements[1].color = (0.82, 0.82, 0.82, 1.0)
                nt.links.new(layer_wt.outputs["Fresnel"], alpha_ramp.inputs["Fac"])
                nt.links.new(alpha_ramp.outputs["Color"], bsdf.inputs["Alpha"])


def _load_sidecar_prop_ids(active_set_id):
    """Loads declared prop IDs (upper-case) from blender/sets/<active_set_id>.json if available."""
    ids = set()
    if not active_set_id:
        return ids
    sidecar_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "sets",
        f"{active_set_id}.json",
    )
    if not os.path.exists(sidecar_path):
        return ids
    try:
        with open(sidecar_path, "r", encoding="utf-8") as sf:
            sdata = json.load(sf)
        for key in ("props", "hero_props", "dynamic_props"):
            entries = sdata.get(key)
            if isinstance(entries, list):
                for item in entries:
                    if isinstance(item, str) and item.strip():
                        ids.add(item.strip().lstrip("$").upper())
                    elif isinstance(item, dict):
                        pid = item.get("prop_id") or item.get("id") or item.get("name")
                        if pid:
                            ids.add(str(pid).strip().lstrip("$").upper())
            elif isinstance(entries, dict):
                for k, v in entries.items():
                    if k:
                        ids.add(str(k).strip().lstrip("$").upper())
                    if isinstance(v, dict):
                        pid = v.get("prop_id") or v.get("id")
                        if pid:
                            ids.add(str(pid).strip().lstrip("$").upper())
    except Exception:
        pass
    return ids


def filter_sequence_props_for_set(
    sequence_props,
    active_set_id,
    all_scenes,
    scene_objects=None,
    sidecar_prop_ids=None,
):
    """Scopes sequence_props to props belonging to `active_set_id` on multi-set sequences.

    Prevents cross-set false matches where another set's sequence prop ID matches unrelated
    background dressing in the active set (e.g. `D1_Monitor` matching `MONITOR_HEADPHONES`).
    """
    non_motif = [
        p for p in (sequence_props or [])
        if not (isinstance(p, dict) and p.get("is_motif"))
    ]
    if not active_set_id or not non_motif:
        return non_motif

    distinct_sets = {
        str(sc.get("standing_set_id") or "").strip().lower()
        for sc in (all_scenes or [])
        if isinstance(sc, dict) and str(sc.get("standing_set_id") or "").strip()
    }
    if len(distinct_sets) <= 1:
        return non_motif

    active_low = str(active_set_id).strip().lower()
    allowed_upper = set()

    for pid in (sidecar_prop_ids if sidecar_prop_ids is not None else _load_sidecar_prop_ids(active_set_id)):
        if pid:
            allowed_upper.add(str(pid).strip().lstrip("$").upper())

    for obj in (scene_objects or ()):
        oname = str(getattr(obj, "name", "") or "")
        pid_attr = obj.get("prop_id") if hasattr(obj, "get") else None
        if pid_attr:
            allowed_upper.add(str(pid_attr).strip().lstrip("$").upper())
        oname_low = oname.lower()
        if oname_low.startswith(("prop_", "hero_prop_", "hero_")):
            stripped = re.sub(r"^(?:hero_prop_|prop_|hero_)", "", oname, flags=re.IGNORECASE).strip()
            if stripped:
                allowed_upper.add(stripped.upper())

    for sc in (all_scenes or []):
        if not isinstance(sc, dict):
            continue
        sc_sid = str(sc.get("standing_set_id") or sc.get("location_id") or "").strip().lower()
        if sc_sid != active_low:
            continue
        for sh in sc.get("shots") or []:
            if not isinstance(sh, dict):
                continue
            subj = str(sh.get("subject") or "").strip().lstrip("$")
            if subj:
                allowed_upper.add(subj.upper())
            for k in ("props", "target_props"):
                for p_ref in (sh.get(k) or []):
                    if p_ref:
                        allowed_upper.add(str(p_ref).strip().lstrip("$").upper())
            vd = str(sh.get("visual_details") or "")
            for m in re.findall(r"\$([A-Z][A-Z0-9_]*)", vd):
                allowed_upper.add(m.upper())
        for b in sc.get("beats") or []:
            if isinstance(b, dict):
                for p_ref in (b.get("props") or []):
                    if p_ref:
                        allowed_upper.add(str(p_ref).strip().lstrip("$").upper())
        for ws in sc.get("world_states") or []:
            if isinstance(ws, dict) and isinstance(ws.get("actors"), dict):
                for actor_info in ws["actors"].values():
                    if isinstance(actor_info, dict):
                        for p_ref in (actor_info.get("props_held") or []):
                            if p_ref:
                                allowed_upper.add(str(p_ref).strip().lstrip("$").upper())

    return [
        p for p in non_motif
        if (str(p.get("id") if isinstance(p, dict) else p).strip().lstrip("$").upper()) in allowed_upper
    ]


def _build_props_in_frame(cam_obj, sequence_props=None, characters_in_frame=None):
    """Detect which sequence props are visible in the camera frustum.

    Projects each prop's 3D bounding box into camera/screen space to determine
    visibility, screen side, depth, and 2D bounding box, excluding props occluded behind characters.
    """
    if not sequence_props or not bpy or not cam_obj:
        return []

    cam_mat_inv = cam_obj.matrix_world.inverted()
    exact_tan_x, exact_tan_y = _get_camera_fov_tans(cam_obj)
    scene = bpy.context.scene
    props_in_frame = []
    seen_prop_ids = set()

    for prop_entry in sequence_props:
        if isinstance(prop_entry, dict) and prop_entry.get("is_motif"):
            continue
        prop_id = prop_entry.get("id") if isinstance(prop_entry, dict) else str(prop_entry)
        if not prop_id or prop_id in seen_prop_ids:
            continue

        prop_obj = _find_prop_object(prop_id)
        if not prop_obj or _is_hierarchy_hidden(prop_obj):
            continue

        mesh_objs = [c for c in getattr(prop_obj, "children_recursive", []) if c.type == 'MESH' and not _is_hierarchy_hidden(c)]
        if prop_obj.type == 'MESH' and not _is_hierarchy_hidden(prop_obj):
            mesh_objs = [prop_obj] + mesh_objs

        world_corners = []
        for m in mesh_objs:
            if hasattr(m, "bound_box") and m.bound_box:
                for corner in m.bound_box:
                    world_corners.append(m.matrix_world @ Vector(corner))

        if not world_corners:
            loc = prop_obj.matrix_world.translation.copy()
            for dx in (-0.075, 0.075):
                for dy in (-0.075, 0.075):
                    for dz in (0.0, 0.21):
                        world_corners.append(loc + Vector((dx, dy, dz)))

        local_corners = [cam_mat_inv @ corner for corner in world_corners]
        in_front = [c for c in local_corners if c.z < -0.05]
        if not in_front:
            continue

        screen_xs = []
        screen_ys = []
        for c in local_corners:
            if c.z >= 0:
                continue
            z_abs = abs(c.z)
            sx = 0.5 + (c.x / (z_abs * exact_tan_x)) * 0.5
            sy = 0.5 + (c.y / (z_abs * exact_tan_y)) * 0.5
            screen_xs.append(sx)
            screen_ys.append(sy)
        if world_to_camera_view:
            for corner in world_corners:
                proj = world_to_camera_view(scene, cam_obj, corner)
                if proj.z > 0.05:
                    screen_xs.append(proj.x)
                    screen_ys.append(proj.y)

        if not screen_xs or not screen_ys:
            continue

        # Must intersect normalized screen bounds [0, 1] x [0, 1]
        if max(screen_xs) <= 0.0 or min(screen_xs) >= 1.0 or max(screen_ys) <= 0.0 or min(screen_ys) >= 1.0:
            continue

        x_min = max(0.0, min(1.0, min(screen_xs)))
        x_max = max(0.0, min(1.0, max(screen_xs)))
        y_min_proj = min(screen_ys)
        y_max_proj = max(screen_ys)
        box_ymin = max(0.0, min(1.0, 1.0 - y_max_proj))
        box_ymax = max(0.0, min(1.0, 1.0 - y_min_proj))
        bottom_crop_fraction = round(
            max(0.0, (0.0 - y_min_proj) / max(1e-6, y_max_proj - y_min_proj)),
            3,
        )

        visible_width = x_max - x_min
        visible_height = box_ymax - box_ymin
        if visible_width < 0.008 or visible_height < 0.008:
            continue

        prop_local_center = sum(local_corners, Vector((0, 0, 0))) / float(len(local_corners))
        prop_z_abs = abs(prop_local_center.z)

        # Check occlusion against closer characters in frame
        is_occluded = False
        if characters_in_frame:
            prop_cx = 0.5 * (x_min + x_max)
            prop_area = max(1e-6, visible_width * visible_height)
            for ch in characters_in_frame:
                ch_z = ch.get("z_local")
                ch_box = ch.get("box_2d")
                if ch_z is None or not ch_box or len(ch_box) < 4:
                    continue
                if abs(ch_z) < prop_z_abs - 0.10:
                    c_xmin, c_ymin, c_xmax, c_ymax = ch_box
                    # Narrow the character's full-body 3D bound_box by 28% on each side (inner 44% core spine),
                    # matching MannequinEditor.isPropOccludedByCharacter so outstretched arms or rotated 3D bound_box
                    # corners do not falsely cull visible background props beside a character's waist/chest (e.g. shot_017).
                    torso_margin = (c_xmax - c_xmin) * 0.28
                    t_xmin = c_xmin + torso_margin
                    t_xmax = c_xmax - torso_margin
                    ix_min = max(x_min, t_xmin)
                    ix_max = min(x_max, t_xmax)
                    iy_min = max(box_ymin, c_ymin)
                    iy_max = min(box_ymax, c_ymax)
                    if ix_max > ix_min and iy_max > iy_min:
                        overlap_ratio = ((ix_max - ix_min) * (iy_max - iy_min)) / prop_area
                        if overlap_ratio >= 0.55 or (t_xmin <= prop_cx <= t_xmax and (iy_max - iy_min) / max(1e-6, visible_height) >= 0.65):
                            is_occluded = True
                            break
        if is_occluded:
            continue

        box_2d = [round(x_min, 4), round(box_ymin, 4), round(x_max, 4), round(box_ymax, 4)]
        prop_world_center = sum(world_corners, Vector((0, 0, 0))) / float(len(world_corners))
        if abs(prop_local_center.x) < 0.15:
            screen_side = "center"
        elif prop_local_center.x > 0:
            screen_side = "right"
        else:
            screen_side = "left"

        seen_prop_ids.add(prop_id)
        prop_record = {
            "prop_id": prop_id,
            "object_name": prop_obj.name,
            "screen_side": screen_side,
            "z_local": round(prop_local_center.z, 3),
            "box_2d": box_2d,
            "bottom_crop_fraction": bottom_crop_fraction,
            "world_location": [round(prop_world_center.x, 4), round(prop_world_center.y, 4), round(prop_world_center.z, 4)],
        }
        liquid_meshes = [
            m for m in mesh_objs
            if any(k in m.name.lower() for k in ("wine_fill", "liquid", "fill"))
        ]
        if liquid_meshes and len(liquid_meshes) < len(mesh_objs):
            liq_xs = []
            liq_ys = []
            for m in liquid_meshes:
                for corner in getattr(m, "bound_box", []):
                    wc = m.matrix_world @ Vector(corner)
                    lc = cam_mat_inv @ wc
                    if lc.z < -0.05:
                        z_a = abs(lc.z)
                        liq_xs.append(0.5 + (lc.x / (z_a * exact_tan_x)) * 0.5)
                        liq_ys.append(0.5 + (lc.y / (z_a * exact_tan_y)) * 0.5)
                    if world_to_camera_view:
                        proj = world_to_camera_view(scene, cam_obj, wc)
                        if proj.z > 0.05:
                            liq_xs.append(proj.x)
                            liq_ys.append(proj.y)
            if liq_xs and liq_ys:
                prop_record["liquid_box_2d"] = [
                    round(max(0.0, min(1.0, min(liq_xs))), 4),
                    round(max(0.0, min(1.0, 1.0 - max(liq_ys))), 4),
                    round(max(0.0, min(1.0, max(liq_xs))), 4),
                    round(max(0.0, min(1.0, 1.0 - min(liq_ys))), 4),
                ]
        props_in_frame.append(prop_record)

    side_order = {"left": 0, "center": 1, "right": 2}
    props_in_frame.sort(key=lambda p: side_order.get(p["screen_side"], 1))
    return props_in_frame


def _render_id_pass(shot_folder, id_pass_filename):
    """Render a flat-emission ID pass with mannequin colors and foreground holdout occlusion.

    Overrides character meshes with pure emission materials based on mannequin_color and
    renders visible non-character meshes with a transparent Holdout shader so foreground
    furniture/architecture cleanly occludes obscured characters.
    """
    id_pass_path = os.path.join(shot_folder, id_pass_filename)

    # Save render state
    original_engine = bpy.context.scene.render.engine
    original_film_transparent = bpy.context.scene.render.film_transparent
    original_color_mode = bpy.context.scene.render.image_settings.color_mode
    original_color_depth = bpy.context.scene.render.image_settings.color_depth
    original_filepath = bpy.context.scene.render.filepath
    original_view_transform = bpy.context.scene.view_settings.view_transform

    original_hide_render = {}
    for obj in bpy.data.objects:
        original_hide_render[obj] = obj.hide_render

    # Find character meshes and override materials cleanly (preserving shared mesh data & slot links)
    hero_mesh_objects = set()
    mesh_target_mat = {}
    original_data_materials = {}
    original_slot_links = {}

    for obj in bpy.data.objects:
        color = obj.get("mannequin_color", "")
        if not color:
            continue
        meshes = _get_mesh_children(obj)
        id_mat = _get_or_create_emission_material(color)
        for m in meshes:
            hero_mesh_objects.add(m)
            mesh_target_mat[m] = id_mat

    holdout_mat = _get_or_create_holdout_material()
    active_cam = bpy.context.scene.camera
    for obj in bpy.data.objects:
        if obj == active_cam:
            obj.hide_render = False
        elif obj in hero_mesh_objects:
            obj.hide_render = _is_hierarchy_hidden(obj, original_hide_render)
        elif (
            obj.type == 'MESH'
            and obj.data
            and hasattr(obj.data, "materials")
            and not obj.get("is_action_zone")
            and not _is_hierarchy_hidden(obj, original_hide_render)
        ):
            obj.hide_render = False
            mesh_target_mat[obj] = holdout_mat
        else:
            obj.hide_render = True

    for m_obj, override_mat in mesh_target_mat.items():
        if not m_obj.data or not hasattr(m_obj.data, "materials"):
            continue
        try:
            if m_obj not in original_slot_links:
                original_slot_links[m_obj] = [
                    (i, slot.link, slot.material) for i, slot in enumerate(m_obj.material_slots)
                ]
            for slot in m_obj.material_slots:
                if slot.link == 'OBJECT':
                    slot.link = 'DATA'
            if m_obj.data not in original_data_materials:
                original_data_materials[m_obj.data] = list(m_obj.data.materials)
            m_obj.data.materials.clear()
            m_obj.data.materials.append(override_mat)
        except Exception:
            pass

    # Configure render settings for ID pass
    bpy.context.scene.render.engine = 'BLENDER_EEVEE_NEXT' if hasattr(bpy.types, 'BLENDER_EEVEE_NEXT') else 'BLENDER_EEVEE'
    bpy.context.scene.render.film_transparent = True
    bpy.context.scene.render.image_settings.color_mode = 'RGBA'
    bpy.context.scene.render.image_settings.color_depth = '8'
    bpy.context.scene.render.filepath = id_pass_path
    bpy.context.scene.view_settings.view_transform = 'Standard'

    print(f"  📸 Rendering ID Pass to {id_pass_path}...")
    try:
        bpy.ops.render.render(write_still=True)
    except Exception as e:
        print(f"  ❌ Error rendering ID pass: {e}")

    # Restore mesh data materials first, then per-object slot links
    for mesh_data, mats in original_data_materials.items():
        try:
            mesh_data.materials.clear()
            for mat in mats:
                mesh_data.materials.append(mat)
        except Exception:
            pass
    for m_obj, slot_info in original_slot_links.items():
        try:
            for idx, link_mode, slot_mat in slot_info:
                if idx < len(m_obj.material_slots):
                    m_obj.material_slots[idx].link = link_mode
                    if link_mode == 'OBJECT':
                        m_obj.material_slots[idx].material = slot_mat
        except Exception:
            pass

    # Restore visibility
    for obj, hide in original_hide_render.items():
        try:
            obj.hide_render = hide
        except Exception:
            pass

    # Restore render settings
    bpy.context.scene.render.engine = original_engine
    bpy.context.scene.render.film_transparent = original_film_transparent
    bpy.context.scene.render.image_settings.color_mode = original_color_mode
    bpy.context.scene.render.image_settings.color_depth = original_color_depth
    bpy.context.scene.render.filepath = original_filepath
    bpy.context.scene.view_settings.view_transform = original_view_transform

    return id_pass_path


def parse_args():
    # Filter out blender args (everything before '--')
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Render Blender scene based on timeline markers bound to cameras.")
    parser.add_argument("--blend", type=str, help="Path to Blender file (if not loaded directly)")
    parser.add_argument("--out-dir", type=str, required=True, help="Output directory for renders and manifest")
    parser.add_argument("--shot-list", type=str, help="Path to director_sequence.json")
    parser.add_argument("--set-id", type=str, default=None, help="Standing set ID when rendering a multi-set sequence")
    parser.add_argument("--render-engine", type=str, default="CYCLES", choices=["EEVEE", "CYCLES"])
    parser.add_argument("--resolution", type=str, default="1920x1080", help="Resolution WxH")
    parser.add_argument("--shot", type=str, default=None, help="Render only a specific shot_id (e.g. shot_001)")
    parser.add_argument("--force-render", action="store_true", help="Force re-rendering even if cached")
    parser.add_argument("--export-previz-video", action="store_true", help="Export 720p EEVEE previz.mp4 (<=10s, no audio) for animated shots")
    return parser.parse_args(argv)


def _has_camera_movement(cam_pos_start, cam_fwd_start, cam_pos_end, cam_fwd_end, pos_thresh=0.25, angle_thresh_deg=8.0):
    """Returns True when camera translates or rotates materially between start and end frames."""
    try:
        dist = (cam_pos_end - cam_pos_start).length
        ang_deg = math.degrees(cam_fwd_start.angle(cam_fwd_end, 0.0))
        return dist > pos_thresh or ang_deg > angle_thresh_deg
    except Exception:
        return False


def _render_previz_video(scene, camera_obj, start_frame, end_frame, previz_path):
    """
    Renders a fast 1280x720 24fps EEVEE previz MP4 (no audio, capped at 240 frames / 10s)
    for Omni video-edit mode, restoring all scene render settings in finally.
    Falls back to PNG sequence + ffmpeg if Blender's direct FFMPEG writer fails.
    """
    import shutil
    import subprocess
    import tempfile

    clamped_end = min(int(end_frame), int(start_frame) + 239)
    if clamped_end <= int(start_frame):
        return False

    orig = {
        "engine": scene.render.engine,
        "res_x": scene.render.resolution_x,
        "res_y": scene.render.resolution_y,
        "res_pct": scene.render.resolution_percentage,
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "frame_current": scene.frame_current,
        "filepath": scene.render.filepath,
        "file_format": scene.render.image_settings.file_format,
        "color_mode": scene.render.image_settings.color_mode,
        "color_depth": scene.render.image_settings.color_depth,
        "media_type": getattr(scene.render.image_settings, "media_type", None),
        "material_override": scene.view_layers[0].material_override,
        "camera": scene.camera,
        "fps": scene.render.fps,
    }
    eevee_props = getattr(scene, "eevee", None)
    orig_taa_samples = getattr(eevee_props, "taa_render_samples", None) if eevee_props else None
    orig_ffmpeg = {}
    if hasattr(scene.render, "ffmpeg"):
        ff = scene.render.ffmpeg
        orig_ffmpeg = {
            "format": getattr(ff, "format", None),
            "codec": getattr(ff, "codec", None),
            "audio_codec": getattr(ff, "audio_codec", None),
        }

    try:
        scene.camera = camera_obj
        scene.view_layers[0].material_override = None
        for candidate_engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
            try:
                scene.render.engine = candidate_engine
                break
            except Exception:
                continue
        if eevee_props is not None and hasattr(eevee_props, "taa_render_samples"):
            try:
                eevee_props.taa_render_samples = 8
            except Exception:
                pass
        scene.render.resolution_x = 1280
        scene.render.resolution_y = 720
        scene.render.resolution_percentage = 100
        scene.render.fps = 24
        scene.frame_start = int(start_frame)
        scene.frame_end = clamped_end

        os.makedirs(os.path.dirname(previz_path), exist_ok=True)
        try:
            if hasattr(scene.render.image_settings, "media_type"):
                scene.render.image_settings.media_type = "VIDEO"
            scene.render.image_settings.file_format = "FFMPEG"
            scene.render.ffmpeg.format = "MPEG4"
            scene.render.ffmpeg.codec = "H264"
            scene.render.ffmpeg.audio_codec = "NONE"
            scene.render.filepath = previz_path
            bpy.ops.render.render(animation=True)
            if os.path.exists(previz_path) and os.path.getsize(previz_path) > 0:
                return True
        except Exception as direct_err:
            print(f"  ⚠️ Direct Blender FFMPEG previz failed ({direct_err}); falling back to PNG sequence + ffmpeg...")

        # Fallback: PNG sequence -> ffmpeg libx264 (no audio)
        tmp_dir = tempfile.mkdtemp(prefix="previz_frames_")
        try:
            if hasattr(scene.render.image_settings, "media_type"):
                scene.render.image_settings.media_type = "IMAGE"
            scene.render.image_settings.file_format = "PNG"
            scene.render.image_settings.color_mode = "RGB"
            scene.render.image_settings.color_depth = "8"
            scene.render.filepath = os.path.join(tmp_dir, "frame_")
            bpy.ops.render.render(animation=True)
            cmd = [
                "ffmpeg", "-y", "-hide_banner",
                "-framerate", "24",
                "-start_number", str(int(start_frame)),
                "-i", os.path.join(tmp_dir, "frame_%04d.png"),
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-an",
                previz_path,
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            return res.returncode == 0 and os.path.exists(previz_path) and os.path.getsize(previz_path) > 0
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
    finally:
        scene.render.engine = orig["engine"]
        scene.render.resolution_x = orig["res_x"]
        scene.render.resolution_y = orig["res_y"]
        scene.render.resolution_percentage = orig["res_pct"]
        scene.render.fps = orig["fps"]
        scene.frame_start = orig["frame_start"]
        scene.frame_end = orig["frame_end"]
        scene.frame_set(orig["frame_current"])
        scene.render.filepath = orig["filepath"]
        if orig["media_type"] is not None and hasattr(scene.render.image_settings, "media_type"):
            try:
                scene.render.image_settings.media_type = orig["media_type"]
            except Exception:
                pass
        try:
            scene.render.image_settings.file_format = orig["file_format"]
        except Exception:
            pass
        scene.render.image_settings.color_mode = orig["color_mode"]
        scene.render.image_settings.color_depth = orig["color_depth"]
        if hasattr(scene.render, "ffmpeg"):
            ff = scene.render.ffmpeg
            for k, v in orig_ffmpeg.items():
                if v is not None:
                    try:
                        setattr(ff, k, v)
                    except Exception:
                        pass
        if eevee_props is not None and orig_taa_samples is not None:
            try:
                eevee_props.taa_render_samples = orig_taa_samples
            except Exception:
                pass
        scene.view_layers[0].material_override = orig["material_override"]
        scene.camera = orig["camera"]
        bpy.context.view_layer.update()


def get_camera_matrix_data(cam_obj):
    cam = cam_obj.data
    loc = list(cam_obj.matrix_world.translation)
    rot = list(cam_obj.matrix_world.to_euler('XYZ'))
    
    return {
        "name": cam_obj.name,
        "focal_length_mm": cam.lens,
        "sensor_width_mm": cam.sensor_width,
        "sensor_height_mm": cam.sensor_height,
        "location": loc,
        "rotation_euler_rad": rot,
    }


def find_master_camera():
    for obj in bpy.data.objects:
        if obj.type == 'CAMERA':
            name_lower = obj.name.lower()
            if "cam_master" in name_lower or "master" in name_lower:
                return obj
    return None


def configure_cycles_optix(scene, samples=128):
    """Configures Cycles rendering with GPU OptiX acceleration and denoising."""
    scene.render.engine = 'CYCLES'
    cycles = scene.cycles
    cycles.device = 'GPU'
    cycles.samples = samples
    cycles.preview_samples = min(32, samples)
    cycles.use_denoising = True

    try:
        prefs = bpy.context.preferences
        cprefs = prefs.addons['cycles'].preferences
        for compute_type in ('OPTIX', 'CUDA'):
            try:
                cprefs.compute_device_type = compute_type
                devices = cprefs.get_devices_for_type(compute_type)
                found_gpu = False
                for device in devices:
                    if device.type == compute_type:
                        device.use = True
                        found_gpu = True
                    else:
                        device.use = False
                if found_gpu:
                    print(f"  ⚙️ Configured Cycles rendering on GPU ({compute_type})")
                    break
            except Exception:
                continue
    except Exception as e:
        print(f"  ⚠️ Could not configure GPU compute devices for Cycles: {e}")

    try:
        cycles.denoiser = 'OPTIX'
    except Exception:
        try:
            cycles.denoiser = 'OPENIMAGEDENOISE'
        except Exception:
            pass

    try:
        scene.view_settings.view_transform = 'AgX'
    except Exception:
        try:
            scene.view_settings.view_transform = 'Filmic'
        except Exception:
            pass


def setup_render_settings(engine_name, width, height):
    scene = bpy.context.scene
    if engine_name == "CYCLES":
        configure_cycles_optix(scene, samples=128)
    else:
        scene.render.engine = 'BLENDER_EEVEE_NEXT' if hasattr(bpy.types, 'BLENDER_EEVEE_NEXT') else 'BLENDER_EEVEE'

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'

    # Enable mist/depth pass
    view_layer = bpy.context.view_layer
    view_layer.use_pass_z = True
    view_layer.use_pass_mist = True


def _ground_tabletop_props():
    """Ensure small desktop props (NOTEPAD, PENCIL, Console_Metal_Ruler) rest flush on their
    supporting surface without floating in mid-air or clipping into adjacent paper pads.
    """
    if not bpy:
        return
    try:
        bpy.context.view_layer.update()
    except Exception:
        pass

    desk_obj = bpy.data.objects.get("Primary_Console_Desk") or bpy.data.objects.get("Workstation_Desk_A")
    desk_top_z = None
    if desk_obj is not None:
        desk_meshes = [o for o in ([desk_obj] + list(desk_obj.children_recursive)) if o.type == 'MESH']
        if desk_meshes:
            desk_top_z = max(
                (m.matrix_world @ Vector(c)).z
                for m in desk_meshes
                for c in m.bound_box
            )

    modified = False
    notepad_obj = bpy.data.objects.get("NOTEPAD")
    if notepad_obj is not None and desk_top_z is not None:
        # In spiral_notepad.glb, paper sheets span local Z=[-0.00652, -0.00005] while wire spiral is [-0.01078, +0.00644].
        # Placing NOTEPAD at desk_top_z + 0.0070 grounds the paper bottom at desk_top_z + 0.0005 and paper top at desk_top_z + 0.0070.
        target_np_z = desk_top_z + 0.0070
        if abs(notepad_obj.location.z - target_np_z) > 0.001:
            notepad_obj.location.z = target_np_z
            modified = True
            for aux_name in ("NOTEPAD.001", "hero_prop_NOTEPAD"):
                aux = bpy.data.objects.get(aux_name)
                if aux is not None and aux.type == 'EMPTY':
                    aux.location.z = target_np_z

    try:
        bpy.context.view_layer.update()
    except Exception:
        pass

    pencil_obj = bpy.data.objects.get("PENCIL")
    if pencil_obj is not None:
        pencil_meshes = [o for o in ([pencil_obj] + list(pencil_obj.children_recursive)) if o.type == 'MESH']
        if pencil_meshes:
            p_min_z = min(
                (m.matrix_world @ Vector(c)).z
                for m in pencil_meshes
                for c in m.bound_box
            )
            bottom_offset = pencil_obj.location.z - p_min_z
            # Determine paper surface top Z of NOTEPAD (or desk_top_z fallback)
            paper_top_z = None
            if notepad_obj is not None:
                # Paper sheet top in spiral_notepad.glb is at local Z = -0.00005 (~notepad_obj.location.z)
                paper_top_z = notepad_obj.location.z - 0.00005
            elif desk_top_z is not None:
                paper_top_z = desk_top_z
            if paper_top_z is not None:
                target_pencil_z = paper_top_z + bottom_offset + 0.0001
                if abs(pencil_obj.location.z - target_pencil_z) > 0.0005:
                    old_pz = pencil_obj.location.z
                    pencil_obj.location.z = target_pencil_z
                    modified = True
                    print(f"  📐 Grounded PENCIL flush onto NOTEPAD paper surface: Z {old_pz:.4f}m -> {target_pencil_z:.4f}m")
                    for aux_name in ("PENCIL.001", "hero_prop_PENCIL"):
                        aux = bpy.data.objects.get(aux_name)
                        if aux is not None and aux.type == 'EMPTY':
                            aux.location.z = target_pencil_z

    ruler_obj = bpy.data.objects.get("Console_Metal_Ruler")
    if ruler_obj is not None and desk_top_z is not None:
        target_ruler_z = desk_top_z + 0.0005
        # Rotate ruler lengthwise along Y (82 deg) at X=0.52 so it sits cleanly beside NOTEPAD without slicing into its right edge
        if abs(ruler_obj.location.x - 0.52) > 0.005 or abs(math.degrees(ruler_obj.rotation_euler.z) - 82.0) > 5.0:
            ruler_obj.location.x = 0.52
            if notepad_obj is not None:
                ruler_obj.location.y = notepad_obj.location.y
            ruler_obj.location.z = target_ruler_z
            ruler_obj.rotation_euler = (0.0, 0.0, math.radians(82.0))
            modified = True
            print("  📐 Repositioned Console_Metal_Ruler parallel to NOTEPAD (eliminated notepad edge clipping)")

    if modified:
        try:
            bpy.context.view_layer.update()
            if bpy.data.filepath and os.path.exists(bpy.data.filepath) and os.access(bpy.data.filepath, os.W_OK):
                bpy.ops.wm.save_mainfile()
        except Exception:
            pass


def render_markers_in_scene(args):
    if not bpy:
        print("❌ Error: This script must be run inside Blender.")
        sys.exit(1)

    os.makedirs(args.out_dir, exist_ok=True)

    try:
        res_w, res_h = [int(x) for x in args.resolution.split("x")]
    except Exception:
        res_w, res_h = 1920, 1080

    setup_render_settings(args.render_engine, res_w, res_h)

    # Load shot list if provided
    shot_list_shots = []
    beat_postures_by_beat = {}
    beat_poses_by_beat = {}
    setup_poses_by_shot = {}
    all_sequence_shots = []
    sequence_props = []
    movie_id = "director_prod"
    scene_id = "scene_01"
    active_set_id = str(getattr(args, "set_id", None) or "").strip()

    if args.shot_list and os.path.exists(args.shot_list):
        with open(args.shot_list, "r") as f:
            data = json.load(f)
            movie_id = data.get("movie_id", movie_id)
            sequence_props = data.get("props", [])
            all_scenes = data.get("scenes") or []
            for sc in all_scenes:
                all_sequence_shots.extend(sc.get("shots", []))
            distinct_set_ids = []
            for sc in all_scenes:
                sid = str(sc.get("standing_set_id") or "").strip()
                if sid and sid not in distinct_set_ids:
                    distinct_set_ids.append(sid)
            if not active_set_id and len(distinct_set_ids) > 1 and bpy and getattr(bpy.data, "filepath", None):
                blend_stem = os.path.splitext(os.path.basename(bpy.data.filepath))[0].replace("_staged", "").strip()
                if blend_stem in distinct_set_ids:
                    active_set_id = blend_stem
            if all_scenes:
                if active_set_id:
                    matching_scenes = [
                        sc for sc in all_scenes
                        if str(sc.get("standing_set_id") or "").strip().lower() == active_set_id.lower()
                        or str(sc.get("location_id") or "").strip().lower() == active_set_id.lower()
                    ]
                    if not matching_scenes:
                        matching_scenes = all_scenes
                else:
                    matching_scenes = all_scenes
                scene_id = matching_scenes[0].get("scene_id", scene_id)
                shot_list_shots = [s for sc in matching_scenes for s in sc.get("shots", [])]
                for sc in matching_scenes:
                    if not isinstance(sc, dict):
                        continue
                    beat_containers = []
                    for key in ("world_states", "beat_world_states", "beats"):
                        val = sc.get(key)
                        if isinstance(val, list):
                            beat_containers.extend(val)
                    rel_bl = sc.get("relational_blocking")
                    if isinstance(rel_bl, dict) and isinstance(rel_bl.get("beats"), list):
                        beat_containers.extend(rel_bl.get("beats"))
                    for b_entry in beat_containers:
                        if not isinstance(b_entry, dict):
                            continue
                        bid = str(b_entry.get("beat_id") or b_entry.get("id") or "").strip()
                        if not bid:
                            continue
                        pmap = beat_postures_by_beat.setdefault(bid, {})
                        posemap = beat_poses_by_beat.setdefault(bid, {})
                        actors_val = b_entry.get("actors")
                        if isinstance(actors_val, dict):
                            for ak, av in actors_val.items():
                                if isinstance(av, dict):
                                    cid_a = str(av.get("character_id") or ak).strip().upper()
                                    if cid_a and av.get("posture"):
                                        pmap[cid_a] = str(av["posture"]).strip().lower()
                                    if cid_a and av.get("pose_id"):
                                        posemap[cid_a] = str(av["pose_id"]).strip()
                        elif isinstance(actors_val, list):
                            for av in actors_val:
                                if isinstance(av, dict):
                                    cid_a = str(av.get("character_id") or av.get("id") or "").strip().upper()
                                    if cid_a and av.get("posture"):
                                        pmap[cid_a] = str(av["posture"]).strip().lower()
                                    if cid_a and av.get("pose_id"):
                                        posemap[cid_a] = str(av["pose_id"]).strip()
                        chars_val = b_entry.get("characters")
                        if isinstance(chars_val, list):
                            for cv in chars_val:
                                if isinstance(cv, dict):
                                    cid_c = str(cv.get("id") or cv.get("character_id") or "").strip().upper()
                                    if cid_c and cv.get("posture"):
                                        pmap[cid_c] = str(cv["posture"]).strip().lower()
                                    if cid_c and cv.get("pose_id"):
                                        posemap[cid_c] = str(cv["pose_id"]).strip()
                loc_id = (matching_scenes[0].get("location_id") or "").upper()
                scene_slug = (matching_scenes[0].get("slug") or "").upper()
                syn = (matching_scenes[0].get("synopsis") or "").upper()
                loc_prompts = " ".join(
                    f"{l.get('slug') or ''} {l.get('location_prompt') or ''}"
                    for l in data.get("locations", [])
                ).upper()
                meta_tod = (data.get("metadata", {}).get("time_of_day") or "").strip().upper()
                scene_tod = (matching_scenes[0].get("time_of_day") or "").strip().upper()
                if scene_tod in ("NIGHT", "DUSK"):
                    is_night_scene = True
                elif scene_tod in ("DAY", "DAWN"):
                    is_night_scene = False
                else:
                    is_night_scene = (
                        "NIGHT" in scene_slug
                        or "NIGHT" in loc_id
                        or "NIGHT" in syn
                        or "NIGHT" in loc_prompts
                        or meta_tod in ("NIGHT", "DUSK")
                    )
                target_state = "NIGHT" if is_night_scene else "DAY"
                try:
                    from scene_lib import set_scene_lighting_state
                    set_scene_lighting_state(target_state)
                except Exception:
                    pass
            sequence_props = filter_sequence_props_for_set(
                sequence_props,
                active_set_id,
                all_scenes,
                scene_objects=getattr(bpy.data, "objects", None) if bpy else None,
            )

    scene = bpy.context.scene
    _enhance_glass_prop_materials(sequence_props)
    _ground_tabletop_props()

    setup_manifest_path = os.path.join(args.out_dir, "setup_manifest.json")
    if os.path.exists(setup_manifest_path):
        try:
            with open(setup_manifest_path, "r") as smf:
                setup_manifest_data = json.load(smf)
            for t_entry in (setup_manifest_data.get("shots_timeline") or []):
                if (
                    isinstance(t_entry, dict)
                    and t_entry.get("shot_id")
                    and isinstance(t_entry.get("character_poses"), dict)
                ):
                    setup_poses_by_shot[str(t_entry["shot_id"])] = dict(t_entry["character_poses"])
        except Exception as e:
            print(f"  ⚠️ Could not load character_poses from setup_manifest.json: {e}")

    # Find master camera for location reference at frame 0
    master_cam = find_master_camera()
    location_ref_path = None

    if master_cam:
        loc_ref_filename = f"location_ref_{active_set_id}.png" if active_set_id else "location_ref.png"
        loc_ref_file = os.path.join(args.out_dir, loc_ref_filename)
        scene.frame_set(0)
        scene.camera = master_cam
        scene.render.filepath = loc_ref_file
        
        if (args.force_render and not args.shot) or not os.path.exists(loc_ref_file):
            print(f"📸 Rendering location reference (CAM_Master) at Frame 0: {loc_ref_file}")
            # Temporarily hide character mannequins so location_ref.png is a clean room plate
            char_hide_backup = {}
            for obj in bpy.data.objects:
                if obj.get("mannequin_color") or obj.name.startswith("Char_"):
                    char_hide_backup[obj] = obj.hide_render
                    obj.hide_render = True
                    for child in obj.children_recursive:
                        char_hide_backup[child] = child.hide_render
                        child.hide_render = True
            try:
                bpy.ops.render.render(write_still=True)
            finally:
                for obj, orig_hide in char_hide_backup.items():
                    obj.hide_render = orig_hide
        else:
            print(f"⏩ Location reference cached: {loc_ref_file}")
        default_loc_ref = os.path.join(args.out_dir, "location_ref.png")
        if active_set_id and not os.path.exists(default_loc_ref) and os.path.exists(loc_ref_file):
            shutil.copy2(loc_ref_file, default_loc_ref)
        location_ref_path = loc_ref_file

    blend_mtime = os.path.getmtime(bpy.data.filepath) if (bpy.data.filepath and os.path.exists(bpy.data.filepath)) else 0

    # Collect markers sorted by frame (exclude frame 0 or markers with no bound camera)
    markers = sorted(scene.timeline_markers, key=lambda m: m.frame)
    shot_markers = [m for m in markers if m.frame > 0 and m.camera is not None]

    print(f"📋 Found {len(shot_markers)} valid shot timeline markers.")

    manifest_shots = []
    shots_dir = os.path.join(args.out_dir, "shots")
    os.makedirs(shots_dir, exist_ok=True)

    requested_shots = {s.strip() for s in args.shot.split(",") if s.strip()} if args.shot else None

    for idx, marker in enumerate(shot_markers):
        # Determine shot_id from marker name or shot list
        if marker.name.startswith("shot_"):
            shot_id = marker.name
        elif idx < len(shot_list_shots):
            shot_id = shot_list_shots[idx]["shot_id"]
        else:
            shot_id = f"shot_{idx + 1:03d}"

        if requested_shots and shot_id not in requested_shots:
            continue

        shot_folder = os.path.join(shots_dir, shot_id)
        os.makedirs(shot_folder, exist_ok=True)

        start_frame = marker.frame
        mid_frame = start_frame + 5
        end_frame = start_frame + 9

        # Look up shot in shot_list to determine if camera movement is static and get character postures
        shot_entry = next((s for s in shot_list_shots if s.get("shot_id") == shot_id), None)
        if not shot_entry and idx < len(shot_list_shots):
            shot_entry = shot_list_shots[idx]
        is_static = (shot_entry.get("camera_movement") or "").strip().lower() == "static" if shot_entry else False
        shot_character_postures = shot_entry.get("character_postures") if shot_entry else None
        shot_beat = shot_entry.get("beat") if shot_entry else None
        beat_postures = beat_postures_by_beat.get(shot_beat or "", {})
        merged_poses = {}
        for pose_src in (
            beat_poses_by_beat.get(shot_beat or "", {}),
            (shot_entry.get("character_poses") if shot_entry else None) or {},
            setup_poses_by_shot.get(shot_id) or {},
        ):
            if isinstance(pose_src, dict):
                for pk, pv in pose_src.items():
                    if pv:
                        merged_poses[str(pk)] = str(pv).strip()
        shot_character_poses = merged_poses if merged_poses else None

        beauty_path = os.path.join(shot_folder, "beauty.png")
        depth_path = os.path.join(shot_folder, "depth.png")
        metadata_path = os.path.join(shot_folder, "metadata.json")

        if shot_entry and shot_entry.get("is_montage"):
            for stale_name in (
                "id_pass.png",
                "beauty_mid.png",
                "depth_mid.png",
                "id_pass_mid.png",
                "metadata_mid.json",
                "styled_mid.png",
                "styled_base_mid.png",
                "beauty_end.png",
                "depth_end.png",
                "id_pass_end.png",
                "metadata_end.json",
                "styled_end.png",
                "styled_base_end.png",
            ):
                stale_p = os.path.join(shot_folder, stale_name)
                if os.path.exists(stale_p):
                    try:
                        os.remove(stale_p)
                    except OSError:
                        pass

            stale_turns = os.path.join(shot_folder, "turns")
            if os.path.isdir(stale_turns):
                shutil.rmtree(stale_turns, ignore_errors=True)

            prior_was_montage = False
            if os.path.exists(metadata_path):
                try:
                    with open(metadata_path, "r", encoding="utf-8") as pmf:
                        prior_was_montage = bool(json.load(pmf).get("is_montage"))
                except Exception:
                    prior_was_montage = False

            if not prior_was_montage:
                stale_styled = os.path.join(shot_folder, "styled_base.png")
                if os.path.exists(stale_styled):
                    try:
                        os.remove(stale_styled)
                        print(f"  🧹 Removed stale standing-set styled_base.png for montage shot {shot_id}")
                    except OSError:
                        pass

            should_write_slate = (
                args.force_render
                or not os.path.exists(beauty_path)
                or not os.path.exists(depth_path)
                or not prior_was_montage
            )
            print(f"🎞 Writing set-free montage slate for {shot_id} (cached={not should_write_slate})")
            write_montage_slate_artifacts(
                shot_id=shot_id,
                marker_name=marker.name,
                start_frame=start_frame,
                res_w=res_w,
                res_h=res_h,
                shot_entry=shot_entry,
                beauty_path=beauty_path,
                depth_path=depth_path,
                metadata_path=metadata_path,
                write_images=should_write_slate,
            )
            manifest_shots.append({
                "shot_id": shot_id,
                "_did_render": bool(should_write_slate),
                "marker_name": marker.name,
                "marker_frame": start_frame,
                "mid_frame": None,
                "end_frame": None,
                "camera_name": "MONTAGE_SET_FREE",
                "beauty_path": os.path.relpath(beauty_path, args.out_dir),
                "depth_path": os.path.relpath(depth_path, args.out_dir),
                "metadata_path": os.path.relpath(metadata_path, args.out_dir),
                "beauty_mid_path": None,
                "depth_mid_path": None,
                "metadata_mid_path": None,
                "beauty_end_path": None,
                "depth_end_path": None,
                "metadata_end_path": None,
                "id_pass_path": None,
                "id_pass_mid_path": None,
                "id_pass_end_path": None,
            })
            continue

        camera_obj = marker.camera
        if shot_entry and shot_entry.get("shot_type") and shot_entry.get("subject"):
            desired_stype = str(shot_entry.get("shot_type")).strip().upper()
            desired_subj = str(shot_entry.get("subject")).strip().replace(".", "_")
            desired_cam_name = f"CAM_{desired_stype}_{desired_subj}"
            if (
                camera_obj.name != desired_cam_name
                and not camera_obj.name.upper().startswith(f"CAM_{desired_stype}_")
                and desired_cam_name in bpy.data.objects
                and bpy.data.objects[desired_cam_name].type == 'CAMERA'
            ):
                new_cam = bpy.data.objects[desired_cam_name]
                print(f"  🔄 Rebinding {shot_id} marker camera from {camera_obj.name} -> {new_cam.name} (matching director_sequence.json)")
                # Find a reference marker frame that uses new_cam where the subject character is at the same 3D position
                scene.frame_set(start_frame)
                bpy.context.view_layer.update()
                subj_candidates = [
                    o for o in bpy.data.objects
                    if o.name.upper().startswith(f"CHAR_{desired_subj.upper()}")
                    and not any(sfx in o.name for sfx in (".rig", ".mesh", ".bone_shape"))
                ]
                subj_obj = next((o for o in subj_candidates if not o.hide_render), subj_candidates[0] if subj_candidates else None)
                if subj_obj is not None:
                    target_subj_loc = subj_obj.matrix_world.translation.copy()
                    ref_frame = None
                    for other_m in shot_markers:
                        if other_m.frame != start_frame and other_m.camera == new_cam:
                            scene.frame_set(other_m.frame)
                            bpy.context.view_layer.update()
                            other_subj = next((o for o in subj_candidates if not o.hide_render), subj_obj)
                            if (other_subj.matrix_world.translation - target_subj_loc).length < 0.35:
                                ref_frame = other_m.frame
                                break
                    if ref_frame is not None:
                        scene.frame_set(ref_frame)
                        bpy.context.view_layer.update()
                        ref_loc = new_cam.location.copy()
                        ref_rot = new_cam.rotation_euler.copy()
                        ref_lens = new_cam.data.lens
                        rig_targets = set()
                        for c in getattr(new_cam, "constraints", []):
                            t_obj = getattr(c, "target", None)
                            if t_obj is not None:
                                rig_targets.add(t_obj)
                                for sub_c in getattr(t_obj, "constraints", []):
                                    sub_t = getattr(sub_c, "target", None)
                                    if sub_t is not None:
                                        rig_targets.add(sub_t)
                        for sfx in ("_FT", "_FP"):
                            aux_obj = bpy.data.objects.get(f"{new_cam.name}{sfx}")
                            if aux_obj is not None:
                                rig_targets.add(aux_obj)
                        if getattr(new_cam.data, "dof", None) and new_cam.data.dof.focus_object:
                            rig_targets.add(new_cam.data.dof.focus_object)
                        ref_target_locs = {t_obj: t_obj.location.copy() for t_obj in rig_targets}
                        for kf_f in (start_frame, end_frame):
                            scene.frame_set(kf_f)
                            for t_obj, t_loc in ref_target_locs.items():
                                t_obj.location = t_loc
                                t_obj.keyframe_insert(data_path="location", frame=kf_f)
                            new_cam.location = ref_loc
                            new_cam.rotation_euler = ref_rot
                            new_cam.data.lens = ref_lens
                            new_cam.keyframe_insert(data_path="location", frame=kf_f)
                            new_cam.keyframe_insert(data_path="rotation_euler", frame=kf_f)
                            new_cam.data.keyframe_insert(data_path="lens", frame=kf_f)
                        scene.frame_set(start_frame)
                        bpy.context.view_layer.update()
                marker.camera = new_cam
                camera_obj = new_cam

        # Determine whether characters move across the shot (3 frames: start, mid, end)
        # vs camera-only movement on stationary characters (2 frames: start, end) vs static (1 frame: start)
        char_roots = [
            o for o in bpy.data.objects
            if (o.get("mannequin_color") or o.name.upper().startswith("CHAR_"))
            and not any(sfx in o.name for sfx in (".rig", ".mesh", ".bone_shape"))
        ]

        def _snapshot_frame_state(frame_no):
            scene.frame_set(frame_no)
            bpy.context.view_layer.update()
            actors = {}
            for obj in char_roots:
                if obj.hide_render:
                    continue
                trans_obj = next(
                    (c for c in obj.children_recursive if c.type == 'ARMATURE' or '.rig' in c.name),
                    obj,
                )
                mw = trans_obj.matrix_world.copy()
                fwd = (mw.to_quaternion() @ Vector((0.0, 1.0, 0.0))).normalized()
                actors[obj.name] = (mw.to_translation(), fwd)
            cam_mw = camera_obj.matrix_world.copy()
            cam_pos = cam_mw.to_translation()
            cam_fwd = (cam_mw.to_quaternion() @ Vector((0.0, 0.0, -1.0))).normalized()
            return actors, cam_pos, cam_fwd

        actors_start, cam_pos_start, cam_fwd_start = _snapshot_frame_state(start_frame)
        actors_mid, _, _ = _snapshot_frame_state(mid_frame)
        actors_end, cam_pos_end, cam_fwd_end = _snapshot_frame_state(end_frame)
        scene.frame_set(start_frame)
        bpy.context.view_layer.update()

        def _actor_moved(a0, a1):
            if a1 is None:
                return True
            p0, f0 = a0
            p1, f1 = a1
            return (p1 - p0).length > 0.15 or math.degrees(f0.angle(f1, 0.0)) > 15.0

        has_actor_movement = (
            set(actors_start.keys()) != set(actors_end.keys())
            or set(actors_start.keys()) != set(actors_mid.keys())
            or any(
                _actor_moved(a0, actors_end.get(k)) or _actor_moved(a0, actors_mid.get(k))
                for k, a0 in actors_start.items()
            )
        )

        needs_mid_frame = has_actor_movement
        needs_end_frame = has_actor_movement

        beauty_mid_path = os.path.join(shot_folder, "beauty_mid.png") if needs_mid_frame else None
        depth_mid_path = os.path.join(shot_folder, "depth_mid.png") if needs_mid_frame else None
        metadata_mid_path = os.path.join(shot_folder, "metadata_mid.json") if needs_mid_frame else None

        beauty_end_path = os.path.join(shot_folder, "beauty_end.png") if needs_end_frame else None
        depth_end_path = os.path.join(shot_folder, "depth_end.png") if needs_end_frame else None
        metadata_end_path = os.path.join(shot_folder, "metadata_end.json") if needs_end_frame else None

        if not needs_mid_frame:
            for stale_mid in (
                "beauty_mid.png",
                "depth_mid.png",
                "id_pass_mid.png",
                "metadata_mid.json",
                "styled_mid.png",
                "styled_base_mid.png",
            ):
                stale_p = os.path.join(shot_folder, stale_mid)
                if os.path.exists(stale_p):
                    try:
                        os.remove(stale_p)
                    except OSError:
                        pass
        if not needs_end_frame:
            for stale_end in (
                "beauty_end.png",
                "depth_end.png",
                "id_pass_end.png",
                "metadata_end.json",
                "styled_end.png",
                "styled_base_end.png",
            ):
                stale_p = os.path.join(shot_folder, stale_end)
                if os.path.exists(stale_p):
                    try:
                        os.remove(stale_p)
                    except OSError:
                        pass

        # Check modification time to invalidate stale cached renders when .blend file is updated
        beauty_mtime = os.path.getmtime(beauty_path) if os.path.exists(beauty_path) else 0
        should_render = args.force_render or not os.path.exists(beauty_path) or (blend_mtime > beauty_mtime)
        if needs_mid_frame:
            beauty_mid_mtime = os.path.getmtime(beauty_mid_path) if (beauty_mid_path and os.path.exists(beauty_mid_path)) else 0
            should_render = should_render or not os.path.exists(beauty_mid_path) or (blend_mtime > beauty_mid_mtime)
        if needs_end_frame:
            beauty_end_mtime = os.path.getmtime(beauty_end_path) if (beauty_end_path and os.path.exists(beauty_end_path)) else 0
            should_render = should_render or not os.path.exists(beauty_end_path) or (blend_mtime > beauty_end_mtime)

        # ----------------------------------------------------
        # 1. Render Start Frame (Frame start_frame)
        # ----------------------------------------------------
        scene.frame_set(start_frame)
        scene.camera = camera_obj

        if should_render:
            print(f"🎬 Rendering Shot {shot_id} Start Frame (Marker: {marker.name}, Frame: {start_frame}, Camera: {camera_obj.name}) -> {beauty_path}")
            scene.view_layers[0].material_override = None
            orig_color_mode = scene.render.image_settings.color_mode
            orig_color_depth = scene.render.image_settings.color_depth

            scene.render.filepath = beauty_path
            bpy.ops.render.render(write_still=True)

            depth_mat = get_or_create_depth_material()
            scene.view_layers[0].material_override = depth_mat
            scene.render.image_settings.color_mode = 'BW'
            scene.render.image_settings.color_depth = '16'
            scene.render.filepath = depth_path
            bpy.ops.render.render(write_still=True)

            scene.view_layers[0].material_override = None
            scene.render.image_settings.color_mode = orig_color_mode
            scene.render.image_settings.color_depth = orig_color_depth
        else:
            print(f"⏩ Cached start frame render for {shot_id}")

        # Detect characters and props in frame (start)
        chars_in_frame_start = _build_characters_in_frame(camera_obj, shot_character_postures, shot_character_poses=shot_character_poses)
        if chars_in_frame_start:
            print(f"  👥 Start frame: {len(chars_in_frame_start)} character(s) in frame: {[c['character_id'] for c in chars_in_frame_start]}")
        props_in_frame_start = _build_props_in_frame(camera_obj, sequence_props, chars_in_frame_start)
        if props_in_frame_start:
            print(f"  🏺 Start frame: {len(props_in_frame_start)} prop(s) in frame: {[p['prop_id'] for p in props_in_frame_start]}")
        offscreen_dirs_start = _build_offscreen_character_directions(
            camera_obj,
            chars_in_frame=chars_in_frame_start,
            props_in_frame=props_in_frame_start,
            shot_character_postures=shot_character_postures,
            beat_postures=beat_postures,
        )

        # Render ID pass (start) — must be after beauty+depth to avoid material contamination
        id_pass_start_path = None
        if should_render and chars_in_frame_start:
            scene.frame_set(start_frame)
            scene.camera = camera_obj
            abs_id_path = _render_id_pass(shot_folder, "id_pass.png")
            id_pass_start_path = os.path.abspath(abs_id_path)
        elif not should_render and os.path.exists(os.path.join(shot_folder, "id_pass.png")):
            id_pass_start_path = os.path.abspath(os.path.join(shot_folder, "id_pass.png"))

        cam_meta_start = get_camera_matrix_data(camera_obj)
        cam_backdrop = get_camera_backdrop(camera_obj) if get_camera_backdrop else None
        shot_meta_start = {
            "shot_id": shot_id,
            "marker_name": marker.name,
            "frame": start_frame,
            "camera": cam_meta_start,
            "camera_backdrop": cam_backdrop,
            "resolution": [res_w, res_h],
            "characters_in_frame": chars_in_frame_start,
            "props_in_frame": props_in_frame_start,
            "offscreen_character_directions": offscreen_dirs_start,
            "id_pass_path": id_pass_start_path,
        }
        with open(metadata_path, "w") as f:
            json.dump(shot_meta_start, f, indent=2)

        # ----------------------------------------------------
        # 2. Render Midpoint & End Frames — Only when needed
        # ----------------------------------------------------
        id_pass_mid_path = None
        id_pass_end_path = None
        if needs_mid_frame:
            # 2a. Midpoint Frame (Frame mid_frame)
            scene.frame_set(mid_frame)
            scene.camera = camera_obj

            if should_render:
                print(f"🎬 Rendering Shot {shot_id} Mid Frame (Frame: {mid_frame}, Camera: {camera_obj.name}) -> {beauty_mid_path}")
                scene.view_layers[0].material_override = None
                orig_color_mode = scene.render.image_settings.color_mode
                orig_color_depth = scene.render.image_settings.color_depth

                scene.render.filepath = beauty_mid_path
                bpy.ops.render.render(write_still=True)

                depth_mat = get_or_create_depth_material()
                scene.view_layers[0].material_override = depth_mat
                scene.render.image_settings.color_mode = 'BW'
                scene.render.image_settings.color_depth = '16'
                scene.render.filepath = depth_mid_path
                bpy.ops.render.render(write_still=True)

                scene.view_layers[0].material_override = None
                scene.render.image_settings.color_mode = orig_color_mode
                scene.render.image_settings.color_depth = orig_color_depth
            else:
                print(f"⏩ Cached mid frame render for {shot_id}")

            chars_in_frame_mid = _build_characters_in_frame(camera_obj, shot_character_postures, shot_character_poses=shot_character_poses)
            if chars_in_frame_mid:
                print(f"  👥 Mid frame: {len(chars_in_frame_mid)} character(s) in frame: {[c['character_id'] for c in chars_in_frame_mid]}")
            props_in_frame_mid = _build_props_in_frame(camera_obj, sequence_props, chars_in_frame_mid)
            if props_in_frame_mid:
                print(f"  🏺 Mid frame: {len(props_in_frame_mid)} prop(s) in frame: {[p['prop_id'] for p in props_in_frame_mid]}")
            offscreen_dirs_mid = _build_offscreen_character_directions(
                camera_obj,
                chars_in_frame=chars_in_frame_mid,
                props_in_frame=props_in_frame_mid,
                shot_character_postures=shot_character_postures,
                beat_postures=beat_postures,
            )

            if should_render and chars_in_frame_mid:
                scene.frame_set(mid_frame)
                scene.camera = camera_obj
                abs_id_mid_path = _render_id_pass(shot_folder, "id_pass_mid.png")
                id_pass_mid_path = os.path.abspath(abs_id_mid_path)
            elif not should_render and os.path.exists(os.path.join(shot_folder, "id_pass_mid.png")):
                id_pass_mid_path = os.path.abspath(os.path.join(shot_folder, "id_pass_mid.png"))

            cam_meta_mid = get_camera_matrix_data(camera_obj)
            cam_backdrop_mid = get_camera_backdrop(camera_obj) if get_camera_backdrop else cam_backdrop
            shot_meta_mid = {
                "shot_id": shot_id,
                "marker_name": marker.name,
                "frame": mid_frame,
                "camera": cam_meta_mid,
                "camera_backdrop": cam_backdrop_mid,
                "resolution": [res_w, res_h],
                "characters_in_frame": chars_in_frame_mid,
                "props_in_frame": props_in_frame_mid,
                "offscreen_character_directions": offscreen_dirs_mid,
                "id_pass_path": id_pass_mid_path,
            }
            with open(metadata_mid_path, "w") as f:
                json.dump(shot_meta_mid, f, indent=2)

        if needs_end_frame:
            # 2b. End Frame (Frame end_frame)
            scene.frame_set(end_frame)
            scene.camera = camera_obj

            if should_render:
                print(f"🎬 Rendering Shot {shot_id} End Frame (Frame: {end_frame}, Camera: {camera_obj.name}) -> {beauty_end_path}")
                scene.view_layers[0].material_override = None
                orig_color_mode = scene.render.image_settings.color_mode
                orig_color_depth = scene.render.image_settings.color_depth

                scene.render.filepath = beauty_end_path
                bpy.ops.render.render(write_still=True)

                depth_mat = get_or_create_depth_material()
                scene.view_layers[0].material_override = depth_mat
                scene.render.image_settings.color_mode = 'BW'
                scene.render.image_settings.color_depth = '16'
                scene.render.filepath = depth_end_path
                bpy.ops.render.render(write_still=True)

                scene.view_layers[0].material_override = None
                scene.render.image_settings.color_mode = orig_color_mode
                scene.render.image_settings.color_depth = orig_color_depth
            else:
                print(f"⏩ Cached end frame render for {shot_id}")

            # Detect characters and props in frame (end)
            chars_in_frame_end = _build_characters_in_frame(camera_obj, shot_character_postures, shot_character_poses=shot_character_poses)
            if chars_in_frame_end:
                print(f"  👥 End frame: {len(chars_in_frame_end)} character(s) in frame: {[c['character_id'] for c in chars_in_frame_end]}")
            props_in_frame_end = _build_props_in_frame(camera_obj, sequence_props, chars_in_frame_end)
            if props_in_frame_end:
                print(f"  🏺 End frame: {len(props_in_frame_end)} prop(s) in frame: {[p['prop_id'] for p in props_in_frame_end]}")
            offscreen_dirs_end = _build_offscreen_character_directions(
                camera_obj,
                chars_in_frame=chars_in_frame_end,
                props_in_frame=props_in_frame_end,
                shot_character_postures=shot_character_postures,
                beat_postures=beat_postures,
            )

            # Render ID pass (end) — must be after beauty+depth to avoid material contamination
            if should_render and chars_in_frame_end:
                scene.frame_set(end_frame)
                scene.camera = camera_obj
                abs_id_end_path = _render_id_pass(shot_folder, "id_pass_end.png")
                id_pass_end_path = os.path.abspath(abs_id_end_path)
            elif not should_render and os.path.exists(os.path.join(shot_folder, "id_pass_end.png")):
                id_pass_end_path = os.path.abspath(os.path.join(shot_folder, "id_pass_end.png"))

            cam_meta_end = get_camera_matrix_data(camera_obj)
            cam_backdrop_end = get_camera_backdrop(camera_obj) if get_camera_backdrop else cam_backdrop
            shot_meta_end = {
                "shot_id": shot_id,
                "marker_name": marker.name,
                "frame": end_frame,
                "camera": cam_meta_end,
                "camera_backdrop": cam_backdrop_end,
                "resolution": [res_w, res_h],
                "characters_in_frame": chars_in_frame_end,
                "props_in_frame": props_in_frame_end,
                "offscreen_character_directions": offscreen_dirs_end,
                "id_pass_path": id_pass_end_path,
            }
            with open(metadata_end_path, "w") as f:
                json.dump(shot_meta_end, f, indent=2)
        else:
            print(f"⏩ Skipping mid and end frames for static shot {shot_id}")

        # Optional 3D EEVEE previz video export for animated shots (actor or camera movement)
        previz_video_rel = None
        has_cam_motion = _has_camera_movement(cam_pos_start, cam_fwd_start, cam_pos_end, cam_fwd_end)
        if args.export_previz_video and (has_actor_movement or has_cam_motion) and end_frame > start_frame:
            previz_path = os.path.join(shot_folder, "previz.mp4")
            previz_mtime = os.path.getmtime(previz_path) if os.path.exists(previz_path) else 0
            should_render_previz = args.force_render or not os.path.exists(previz_path) or (blend_mtime > previz_mtime)
            if should_render_previz:
                print(f"🎞️ Rendering EEVEE previz video for animated shot {shot_id} ({start_frame}..{min(end_frame, start_frame + 239)}) -> {previz_path}")
                ok_previz = _render_previz_video(scene, camera_obj, start_frame, end_frame, previz_path)
                if ok_previz:
                    previz_video_rel = os.path.relpath(previz_path, args.out_dir)
                else:
                    print(f"  ⚠️ Previz video export failed for {shot_id}; continuing without previz.mp4")
            else:
                print(f"⏩ Cached previz video for {shot_id}")
                previz_video_rel = os.path.relpath(previz_path, args.out_dir)

        manifest_shots.append({
            "shot_id": shot_id,
            "_did_render": bool(should_render),
            "marker_name": marker.name,
            "marker_frame": start_frame,
            "mid_frame": mid_frame if needs_mid_frame else None,
            "end_frame": end_frame if needs_end_frame else None,
            "camera_name": camera_obj.name,
            "beauty_path": os.path.relpath(beauty_path, args.out_dir),
            "depth_path": os.path.relpath(depth_path, args.out_dir),
            "metadata_path": os.path.relpath(metadata_path, args.out_dir),
            "beauty_mid_path": os.path.relpath(beauty_mid_path, args.out_dir) if beauty_mid_path else None,
            "depth_mid_path": os.path.relpath(depth_mid_path, args.out_dir) if depth_mid_path else None,
            "metadata_mid_path": os.path.relpath(metadata_mid_path, args.out_dir) if metadata_mid_path else None,
            "beauty_end_path": os.path.relpath(beauty_end_path, args.out_dir) if beauty_end_path else None,
            "depth_end_path": os.path.relpath(depth_end_path, args.out_dir) if depth_end_path else None,
            "metadata_end_path": os.path.relpath(metadata_end_path, args.out_dir) if metadata_end_path else None,
            "id_pass_path": os.path.relpath(os.path.join(shot_folder, "id_pass.png"), args.out_dir) if id_pass_start_path else None,
            "id_pass_mid_path": (os.path.relpath(os.path.join(shot_folder, "id_pass_mid.png"), args.out_dir) if id_pass_mid_path else None) if needs_mid_frame else None,
            "id_pass_end_path": (os.path.relpath(os.path.join(shot_folder, "id_pass_end.png"), args.out_dir) if id_pass_end_path else None) if needs_end_frame else None,
            "previz_video_path": previz_video_rel,
        })

    # Write render_manifest.json (merging with existing manifest if present to preserve all shots when rendering single shots or multi-set sequences)
    manifest_path = os.path.join(args.out_dir, "render_manifest.json")
    existing_shots = []
    old_loc_ref_realistic = None
    old_loc_ref_paths = {}
    old_loc_ref_realistic_paths = {}
    old_blend_files = {}
    if os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r") as f:
                old_data = json.load(f)
                existing_shots = old_data.get("shots", [])
                old_loc_ref_realistic = old_data.get("location_ref_realistic_path")
                if isinstance(old_data.get("location_ref_paths"), dict):
                    old_loc_ref_paths = dict(old_data["location_ref_paths"])
                if isinstance(old_data.get("location_ref_realistic_paths"), dict):
                    old_loc_ref_realistic_paths = dict(old_data["location_ref_realistic_paths"])
                if isinstance(old_data.get("blend_files"), dict):
                    old_blend_files = dict(old_data["blend_files"])
        except Exception as e:
            print(f"⚠️ Warning: Could not read existing render_manifest.json: {e}")

    old_shots_by_id = {s["shot_id"]: s for s in existing_shots if "shot_id" in s}
    is_partial_or_multiset = bool(
        getattr(args, "shot", None)
        or getattr(args, "shot_id", None)
        or active_set_id
    )
    merged_shots_map = dict(old_shots_by_id) if is_partial_or_multiset else {}
    for s in manifest_shots:
        if "shot_id" in s:
            did_render = bool(s.pop("_did_render", False))
            if active_set_id:
                s["set_id"] = active_set_id
            old_s = old_shots_by_id.get(s["shot_id"], {})
            beauty_abs = os.path.join(args.out_dir, s["beauty_path"]) if s.get("beauty_path") else None
            beauty_mt = os.path.getmtime(beauty_abs) if (beauty_abs and os.path.exists(beauty_abs)) else 0.0
            for field in ["styled_path", "styled_mid_path", "styled_end_path", "video_path", "voice_audio_path", "assembled_path"]:
                if field != "voice_audio_path" and did_render:
                    continue
                if field == "styled_mid_path" and not s.get("beauty_mid_path"):
                    continue
                if field == "styled_end_path" and not s.get("beauty_end_path"):
                    continue
                if field in old_s and old_s[field] is not None and field not in s:
                    if field != "voice_audio_path" and beauty_mt > 0.0:
                        cand_abs = os.path.join(args.out_dir, str(old_s[field]))
                        if not os.path.exists(cand_abs) or os.path.getmtime(cand_abs) + 1.0 < beauty_mt:
                            continue
                    s[field] = old_s[field]
            merged_shots_map[s["shot_id"]] = s

    final_shots = list(merged_shots_map.values())
    canonical_idx_map = {
        s.get("shot_id"): idx for idx, s in enumerate(all_sequence_shots) if s.get("shot_id")
    }
    def _shot_sort_key(s):
        sid = s.get("shot_id", "")
        if sid in canonical_idx_map:
            return (0, canonical_idx_map[sid], 0)
        m = re.search(r"(\d+)", str(sid))
        num = int(m.group(1)) if m else 999999
        return (1, num, s.get("marker_frame", 0) or 0)

    final_shots.sort(key=_shot_sort_key)

    if active_set_id:
        if location_ref_path:
            old_loc_ref_paths[active_set_id] = os.path.relpath(location_ref_path, args.out_dir)
        if bpy and getattr(bpy.data, "filepath", None):
            old_blend_files[active_set_id] = bpy.data.filepath

    default_loc_ref_rel = "location_ref.png" if os.path.exists(os.path.join(args.out_dir, "location_ref.png")) else (
        os.path.relpath(location_ref_path, args.out_dir) if location_ref_path else None
    )

    manifest_data = {
        "movie_id": movie_id,
        "scene_id": scene_id,
        "blend_file": bpy.data.filepath,
        **({"blend_files": old_blend_files} if old_blend_files else {}),
        "render_engine": args.render_engine,
        "resolution": [res_w, res_h],
        "location_ref_path": default_loc_ref_rel,
        **({"location_ref_paths": old_loc_ref_paths} if old_loc_ref_paths else {}),
        "shots": final_shots
    }
    if old_loc_ref_realistic:
        manifest_data["location_ref_realistic_path"] = old_loc_ref_realistic
    if old_loc_ref_realistic_paths:
        manifest_data["location_ref_realistic_paths"] = old_loc_ref_realistic_paths

    with open(manifest_path, "w") as f:
        json.dump(manifest_data, f, indent=2)

    print(f"✅ Marker rendering complete. Manifest written to: {manifest_path} ({len(final_shots)} total shot(s))")


def _png_chunk(tag, data):
    chunk = tag + data
    return struct.pack(">I", len(data)) + chunk + struct.pack(">I", zlib.crc32(chunk) & 0xFFFFFFFF)


def write_solid_png(filepath, width, height, rgb=(18, 20, 24), grayscale=False):
    """Writes a minimal valid PNG without external imaging dependencies."""
    w = max(1, int(width))
    h = max(1, int(height))
    if grayscale:
        color_type = 0
        row = b"\x00" + bytes([rgb if isinstance(rgb, int) else rgb[0]]) * w
    else:
        color_type = 2
        r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
        row = b"\x00" + bytes((r, g, b)) * w
    raw = row * h
    ihdr = struct.pack(">IIBBBBB", w, h, 8, color_type, 0, 0, 0)
    idat = zlib.compress(raw, level=1)
    with open(filepath, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(_png_chunk(b"IHDR", ihdr))
        f.write(_png_chunk(b"IDAT", idat))
        f.write(_png_chunk(b"IEND", b""))


def write_montage_slate_artifacts(
    shot_id,
    marker_name,
    start_frame,
    res_w,
    res_h,
    shot_entry,
    beauty_path,
    depth_path,
    metadata_path,
    write_images=True,
):
    """Writes set-free montage slate PNGs and metadata JSON without standing-set room geometry."""
    if write_images:
        write_solid_png(beauty_path, res_w, res_h, rgb=(18, 20, 24), grayscale=False)
        write_solid_png(depth_path, res_w, res_h, rgb=128, grayscale=True)

    chars_in_frame = [
        {
            "character_id": str(cid).strip(),
            "screen_side": "center",
        }
        for cid in (shot_entry.get("montage_characters") or [])
        if str(cid).strip()
    ]
    motif_ids = list(shot_entry.get("motifs") or [])
    if not motif_ids and str(shot_entry.get("shot_type") or "").upper() == "INSERT":
        subj_m = str(shot_entry.get("subject") or "").strip()
        if subj_m:
            motif_ids.append(subj_m)

    props_in_frame = [
        {
            "prop_id": str(mid).strip(),
            "object_name": f"Motif_{str(mid).strip()}",
            "screen_side": "center",
        }
        for mid in motif_ids
        if str(mid).strip()
    ]

    meta_payload = {
        "shot_id": shot_id,
        "marker_name": marker_name,
        "frame": start_frame,
        "is_montage": True,
        "montage_veracity": shot_entry.get("montage_veracity"),
        "camera": {
            "name": "MONTAGE_SET_FREE",
            "focal_length_mm": float(
                shot_entry.get("lens_mm")
                or (shot_entry.get("camera") or {}).get("focal_length_mm")
                or 50.0
            ),
            "sensor_width_mm": 36.0,
            "sensor_height_mm": 24.0,
        },
        "camera_backdrop": None,
        "resolution": [int(res_w), int(res_h)],
        "characters_in_frame": chars_in_frame,
        "props_in_frame": props_in_frame,
        "offscreen_character_directions": {},
        "id_pass_path": None,
    }
    with open(metadata_path, "w", encoding="utf-8") as mf:
        json.dump(meta_payload, mf, indent=2)


def main():
    args = parse_args()
    render_markers_in_scene(args)


if __name__ == "__main__":
    main()
