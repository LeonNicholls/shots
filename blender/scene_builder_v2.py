"""
scene_builder_v2.py
===================

Deterministic Blender scene builder using relational blocking schema.
Supports hierarchical anchors, cinematographic camera shots, and 
topological dependency resolution.
"""

from __future__ import annotations
import bpy
import json
import os
import sys
import math
from mathutils import Vector, Euler
from typing import List, Dict, Any, Optional, Tuple

# Local modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from asset_loader import AssetLibrary
except ImportError:
    AssetLibrary = None

# Cardinal mapping: North is +Y, East is +X (Clockwise)
CARDINAL_TO_DEG = {"north": 0.0, "east": 90.0, "south": 180.0, "west": 270.0}

def resolve_anchor(anchor_str: str, room: Dict[str, Any], entity_world_data: Dict[str, Any], lib: Optional[AssetLibrary] = None) -> Vector:
    """Resolve a semantic anchor string to a world Vector."""
    if not anchor_str:
        return Vector((0, 0, 0))

    # Strip any template parameter braces or whitespace (e.g., "{at_sofa_zone}" -> "at_sofa_zone")
    clean_anchor = anchor_str.strip("{} \t\r\n")

    parts = clean_anchor.split('.')
    entity_id = parts[0]
    snap_name = parts[1] if len(parts) > 1 else "center"
    
    if entity_id == "room" or entity_id == "hospital_room":
        rw, rd, rh = room.get("size_m", [5, 5, 2.7]) if room and "size_m" in room else [5, 5, 2.7]
        # Center-relative coordinate system (0,0,0 is center of floor)
        if snap_name == "center": return Vector((0, 0, 0))
        if snap_name == "wall_N": return Vector((0, rd/2, 0))
        if snap_name == "wall_S": return Vector((0, -rd/2, 0))
        if snap_name == "wall_E": return Vector((rw/2, 0, 0))
        if snap_name == "wall_W": return Vector((-rw/2, 0, 0))
        if snap_name == "corner_NE": return Vector((rw/2, rd/2, 0))
        if snap_name == "corner_NW": return Vector((-rw/2, rd/2, 0))
        if snap_name == "corner_SE": return Vector((rw/2, -rd/2, 0))
        if snap_name == "corner_SW": return Vector((-rw/2, -rd/2, 0))
        if snap_name == "ceiling_center": return Vector((0, 0, rh))

        if lib and hasattr(lib, 'asset_data') and "standing_sets" in lib.asset_data:
            for set_id, set_data in lib.asset_data.get("standing_sets", {}).items():
                zones = set_data.get("action_zones", {})
                if snap_name in zones:
                    return Vector(zones[snap_name].get("position", [0, 0, 0]))
                import difflib
                matches = difflib.get_close_matches(snap_name, list(zones.keys()), n=1, cutoff=0.3)
                if matches:
                    print(f"  💡 [fuzzy-room-zone] Matched '{snap_name}' -> '{matches[0]}'")
                    return Vector(zones[matches[0]].get("position", [0, 0, 0]))

        print(f"  ⚠️ [resolve-anchor] Unknown room snap '{snap_name}', defaulting to room center (0,0,0)")
        return Vector((0, 0, 0))
    
    # Check if entity_id is already resolved in entity_world_data
    if entity_id in entity_world_data:
        # Common Sense Rule: If a prop is anchored to a parent center/origin, 
        # it should probably be on the surface.
        if snap_name == "center" or snap_name == "":
             parent_asset = entity_world_data[entity_id].get("asset", "").lower()
             if any(x in parent_asset for x in ["table", "desk", "counter", "bar", "nightstand"]):
                  print(f"  💡 [common-sense] Re-routing anchor '{anchor_str}' to '.surface'")
                  snap_name = "surface"

        obj = entity_world_data[entity_id].get("object")
        if obj and AssetLibrary:
             sw = AssetLibrary.snap_world(obj, snap_name)
             if sw: return sw
        
        # Fallback: Resolve using manifest data and parent transform
        asset_id = entity_world_data[entity_id].get("asset")
        if lib and hasattr(lib, 'asset_data') and asset_id in lib.asset_data:
             snaps = lib.asset_data[asset_id].get("snap_points", {})
             if snap_name in snaps:
                  offset = Vector(snaps[snap_name])
                  parent_yaw = entity_world_data[entity_id].get("yaw", 0)
                  # Rotate offset by parent yaw (CW to Blender CCW)
                  rot = Euler((0, 0, math.radians(-parent_yaw)), 'XYZ')
                  offset.rotate(rot)
                  return entity_world_data[entity_id]["position"] + offset
             import difflib
             matches = difflib.get_close_matches(snap_name, list(snaps.keys()), n=1, cutoff=0.3)
             if matches:
                  matched_key = matches[0]
                  print(f"  💡 [fuzzy-anchor] Matched '{snap_name}' -> '{matched_key}'")
                  offset = Vector(snaps[matched_key])
                  parent_yaw = entity_world_data[entity_id].get("yaw", 0)
                  rot = Euler((0, 0, math.radians(-parent_yaw)), 'XYZ')
                  offset.rotate(rot)
                  return entity_world_data[entity_id]["position"] + offset

        return entity_world_data[entity_id]["position"]

    # Fallback 1: Direct Blender Object lookup (e.g. Empty markers like "at_sofa_zone" in active scene)
    if 'bpy' in globals() or 'bpy' in sys.modules:
        obj = bpy.data.objects.get(clean_anchor) or bpy.data.objects.get(entity_id)
        if obj:
            pos = Vector(obj.matrix_world.translation) if hasattr(obj, 'matrix_world') else Vector((0, 0, 0))
            if pos.length < 0.001 and hasattr(obj, 'location') and Vector(obj.location).length > 0.001:
                pos = Vector(obj.location)
            if snap_name in ("eye", "head"):
                pos.z += 1.45
            return pos

    # Fallback 2: Action Zone lookup from standing sets when 'room.' prefix was omitted
    if lib and hasattr(lib, 'asset_data') and "standing_sets" in lib.asset_data:
        for set_id, set_data in lib.asset_data.get("standing_sets", {}).items():
            zones = set_data.get("action_zones", {})
            target_zone = entity_id if entity_id in zones else snap_name
            if target_zone in zones:
                pos = Vector(zones[target_zone].get("position", [0, 0, 0]))
                if snap_name in ("eye", "head"):
                    pos.z += 1.45
                return pos
            import difflib
            matches = difflib.get_close_matches(target_zone, list(zones.keys()), n=1, cutoff=0.3)
            if matches:
                print(f"  💡 [fuzzy-room-zone] Matched '{target_zone}' -> '{matches[0]}'")
                pos = Vector(zones[matches[0]].get("position", [0, 0, 0]))
                if snap_name in ("eye", "head"):
                    pos.z += 1.45
                return pos

    print(f"  ⚠️ [resolve-anchor] Unknown entity '{entity_id}' in anchor '{anchor_str}', defaulting to room center (0,0,0)")
    return Vector((0, 0, 0))

def get_world_position(entity: Dict[str, Any], room: Dict[str, Any], entity_world_data: Dict[str, Any], lib: Optional[AssetLibrary] = None) -> Vector:
    """Calculate world position from anchor and local offset."""
    base_pos = resolve_anchor(entity["anchor"], room, entity_world_data, lib)
    
    offset = Vector(entity.get("offset_local", [0, 0, 0]))
    
    # Auto-pullback for chairs to prevent knee collision with table
    # 0.30m provides a natural seating distance.
    if "chair" in entity.get("asset", "") and "seat_" in entity.get("anchor", ""):
        if offset.length < 0.001:
            offset = Vector((0, -0.30, 0))
            
    if offset.length > 0.001:
        # Rotate offset by entity's yaw (Clockwise from North)
        yaw = entity.get("yaw_deg", 0)
        rot = Euler((0, 0, math.radians(-yaw)), 'XYZ')
        offset.rotate(rot)
    
    return base_pos + offset

def get_entity_fallback_pos(entity_id: str, room: Dict[str, Any], entity_world_data: Dict[str, Any], all_entities: List[Dict[str, Any]], lib: Optional[AssetLibrary] = None) -> Optional[Vector]:
    """Try to estimate position of an entity not yet resolved."""
    if entity_id == "room": return Vector((0,0,0))
    if entity_id in entity_world_data: return entity_world_data[entity_id]["position"]
    
    data = next((e for e in all_entities if e.get("id") == entity_id), None)
    if not data: return None
    
    try:
        if "anchor" in data:
            return resolve_anchor(data["anchor"], room, entity_world_data, lib)
        if "seated_on" in data:
            return resolve_anchor(f"{data['seated_on']}.seat", room, entity_world_data, lib)
        if "lying_on" in data:
            return resolve_anchor(f"{data['lying_on']}.center", room, entity_world_data, lib)
    except:
        pass
    return None

def get_target_yaw(entity: Dict[str, Any], room: Dict[str, Any], entity_world_data: Dict[str, Any], all_entities: List[Dict[str, Any]], lib: Optional[AssetLibrary] = None) -> float:
    """Calculate yaw required to face a target entity."""
    
    # 1. Furniture common-sense rules
    anchor = entity.get("anchor", "")
    if "seat_" in anchor:
        if ".seat_N" in anchor: return 180.0
        if ".seat_S" in anchor: return 0.0
        if ".seat_E" in anchor: return 270.0
        if ".seat_W" in anchor: return 90.0

    target_id = entity.get("face")
    if not target_id:
        return entity.get("yaw_deg", 0.0)
    
    # 2. Geometric facing
    own_pos = None
    if "anchor" in entity:
        own_pos = resolve_anchor(entity["anchor"], room, entity_world_data, lib)
    elif "seated_on" in entity:
        # Default to chair's yaw if seated and no face target
        chair_id = entity["seated_on"]
        if not target_id and chair_id in entity_world_data:
            return entity_world_data[chair_id].get("yaw", 0.0)
        try: own_pos = resolve_anchor(f"{chair_id}.seat", room, entity_world_data, lib)
        except: pass
    elif "lying_on" in entity:
        try: own_pos = resolve_anchor(f"{entity['lying_on']}.center", room, entity_world_data, lib)
        except: pass
        
    if own_pos is None: return entity.get("yaw_deg", 0.0)
    
    target_pos = get_entity_fallback_pos(target_id, room, entity_world_data, all_entities, lib)
    if target_pos is None: return entity.get("yaw_deg", 0.0)
    
    diff = target_pos - own_pos
    angle_rad = math.atan2(diff.x, diff.y)
    angle_deg = math.degrees(angle_rad)
    return (angle_deg + 360) % 360

STANDING_HIP_Z = 0.95

def get_actor_world_position(actor: Dict[str, Any], room: Dict[str, Any], entity_world_data: Dict[str, Any], lib: Optional[AssetLibrary] = None) -> Vector:
    """Calculate actor world position from posture and bindings."""
    posture = actor.get("posture", "standing")

    if posture in ("seated", "seated_at_table") and "seated_on" in actor:
        target_id = actor["seated_on"]
        if target_id in entity_world_data:
            pos = resolve_anchor(f"{target_id}.seat", room, entity_world_data, lib)
            # Center of mass (hips) is slightly above the seat surface
            pos.z += 0.07
            return pos

    if posture == "lying" and "lying_on" in actor:
        target_id = actor["lying_on"]
        if target_id in entity_world_data:
            return resolve_anchor(f"{target_id}.center", room, entity_world_data, lib)

    if "anchor" in actor:
        pos = get_world_position(actor, room, entity_world_data, lib)
        if posture == "standing":
            pos.z += STANDING_HIP_Z
        return pos

    if posture == "standing":
        return Vector((0, 0, STANDING_HIP_Z))

    return Vector((0, 0, 0))
def get_prop_world_position(prop: Dict[str, Any], room: Dict[str, Any], entity_world_data: Dict[str, Any], lib: Optional[AssetLibrary] = None) -> Vector:
    """Calculate hand-prop world position from bindings."""
    # Robust resolution: accept 'anchor' as alias for 'on'
    on_anchor = prop.get("on") or prop.get("anchor")
    if on_anchor:
        return resolve_anchor(on_anchor, room, entity_world_data, lib)
        
    if "held_by" in prop:
        actor_id = prop["held_by"]
        hand = prop.get("hand", "right")
        snap_name = "hand_l" if hand == "left" else "hand_r"
        if actor_id in entity_world_data:
            return resolve_anchor(f"{actor_id}.{snap_name}", room, entity_world_data, lib)
            
    return Vector((0, 0, 0))

SHOT_DEFAULTS = {
    "ECU": {"distance": 0.5, "lens": 85},
    "CU":  {"distance": 1.0, "lens": 50},
    "MCU": {"distance": 1.8, "lens": 50},
    "MS":  {"distance": 3.0, "lens": 35},
    "MWS": {"distance": 4.5, "lens": 28},
    "WS":  {"distance": 7.0, "lens": 24},
    "EWS": {"distance": 12.0, "lens": 18},
    "INSERT": {"distance": 0.4, "lens": 85}, # macro on a prop
    "OTS": {"distance": 1.5, "lens": 50},    # over-the-shoulder
    "POV": {"distance": 0.0, "lens": 35},    # eye of subject
}

ANGLE_OFFSETS = {
    "frontal": 0,
    "3q_frontal_left": -45,
    "3q_frontal_right": 45,
    "profile_left": -90,
    "profile_right": 90,
    "3q_back_left": -135,
    "3q_back_right": 135,
    "back": 180
}

HEIGHT_OFFSETS = {
    "low": -0.5,
    "eye_level": 0,
    "high": 0.5,
    "overhead": 2.0
}

def get_camera_transform(shot: Dict[str, Any], room: Dict[str, Any], entity_world_data: Dict[str, Any], lib: Optional[AssetLibrary] = None) -> Tuple[Vector, Vector]:
    """Calculate camera position and target from cinematographic parameters."""
    # 1. Where the camera looks
    if shot.get("target_anchor"):
        target_pos = resolve_anchor(shot["target_anchor"], room, entity_world_data, lib)
    else:
        subject_id = shot["subject"]
        try:
            target_pos = resolve_anchor(f"{subject_id}.eye", room, entity_world_data, lib)
            # Detect the silent-fallback case: resolve_anchor returns floor position
            # when the snap doesn't exist
            if subject_id in entity_world_data and \
               (target_pos - entity_world_data[subject_id]["position"]).length < 0.01:
                # No real eye snap — try prop top
                try:
                    target_pos = resolve_anchor(f"{subject_id}.top", room, entity_world_data, lib)
                except Exception:
                    pass
                
                # If still at the floor (either resolve_anchor returned floor or failed), use manual head fallback
                if (target_pos - entity_world_data[subject_id]["position"]).length < 0.01:
                    target_pos = entity_world_data[subject_id]["position"].copy()
                    target_pos.z += 1.45
        except Exception:
            if subject_id in entity_world_data:
                target_pos = entity_world_data[subject_id]["position"].copy()
                target_pos.z += 1.45
            else:
                target_pos = Vector((0, 0, 1.45))
    
    shot_type = shot.get("shot_type", "MS")
    defaults = SHOT_DEFAULTS.get(shot_type, SHOT_DEFAULTS["MS"])
    distance = shot.get("distance_m_override") or defaults["distance"]
    
    # 2. Camera Orientation
    if shot_type == "INSERT":
        # Anchor INSERT direction to whichever actor "owns" the moment.
        # Prefer dialogue speaker, fall back to first actor in the scene.
        speaker = shot.get("dialogue", {}).get("speaker_id")
        ref_id = speaker if speaker in entity_world_data else None
        if ref_id is None:
            ref_id = next((aid for aid in entity_world_data if entity_world_data[aid]["asset"].startswith("character_")), None)
        subject_yaw = entity_world_data[ref_id]["yaw"] if ref_id else 0.0
    elif shot_type == "POV":
        # POV camera IS the subject's eye, looking where the subject looks
        subject_id = shot["subject"]
        cam_pos = resolve_anchor(f"{subject_id}.eye", room, entity_world_data, lib)
        subject_yaw = entity_world_data[subject_id]["yaw"]
        # Look forward along the subject's facing direction
        # In our world: North is +Y (yaw 0). 
        # sin(0)=0, cos(0)=1 -> (0, 1, 0)
        forward = Vector((math.sin(math.radians(subject_yaw)), math.cos(math.radians(subject_yaw)), 0))
        return cam_pos, cam_pos + forward * 2.0
    else:
        subject_id = shot["subject"]
        subject_yaw = entity_world_data.get(subject_id, {}).get("yaw", 0.0)
    
    angle_name = shot.get("angle", "frontal")
    angle_offset = ANGLE_OFFSETS.get(angle_name, 0)
    cam_yaw = (subject_yaw + angle_offset)
    
    # Vector from target to camera
    offset_vec = Vector((0, distance, 0))
    rot = Euler((0, 0, math.radians(-cam_yaw)), 'XYZ')
    offset_vec.rotate(rot)
    
    height_name = shot.get("height", "eye_level")
    h_offset = HEIGHT_OFFSETS.get(height_name, 0)
    offset_vec.z += h_offset
    
    cam_pos = target_pos + offset_vec
    return cam_pos, target_pos

def get_resolution_order(furniture: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Sort furniture by anchor dependencies (topological sort)."""
    adj = {f["id"]: f["anchor"].split('.')[0] for f in furniture if "anchor" in f}
    resolved = []
    seen = set()
    
    def resolve(fid: str):
        if fid in seen:
            raise ValueError(f"Circular dependency detected in furniture anchors starting at '{fid}'")
        
        anchor_id = adj.get(fid)
        if anchor_id and anchor_id != 'room':
            if anchor_id not in [f["id"] for f in resolved]:
                seen.add(fid)
                resolve(anchor_id)
                seen.remove(fid)
        
        if fid not in [f["id"] for f in resolved]:
            for f in furniture:
                if f["id"] == fid:
                    resolved.append(f)
                    break

    for f in furniture:
        resolve(f["id"])
    
    return resolved

# -----------------------------------------------------------------------------
# Blender Helpers
# -----------------------------------------------------------------------------

def _make_mat(name, color, roughness=0.65, backface_culling=False):
    if name in bpy.data.materials: return bpy.data.materials[name]
    m = bpy.data.materials.new(name); m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = roughness
    
    if backface_culling:
        m.blend_method = 'BLEND'
        m.use_backface_culling = True
        # To actually make it transparent from the back in renders without just culling
        # we can use the Geometry node in the shader.
        nodes = m.node_tree.nodes
        links = m.node_tree.links
        
        # Add Mix Shader and Transparent BSDF
        mix = nodes.new("ShaderNodeMixShader")
        transp = nodes.new("ShaderNodeBsdfTransparent")
        geom = nodes.new("ShaderNodeNewGeometry")
        
        output = nodes.get("Material Output")
        
        # Re-link: Principled -> Mix(1), Transparent -> Mix(2), Geometry(Backface) -> Mix(Factor)
        links.new(geom.outputs["Backfacing"], mix.inputs[0])
        links.new(bsdf.outputs[0], mix.inputs[1])
        links.new(transp.outputs[0], mix.inputs[2])
        links.new(mix.outputs[0], output.inputs[0])
        
    return m

def _make_box(name, size, location, material=None):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0,0,0))
    obj = bpy.context.object; obj.name = name; obj.dimensions = size
    obj.location = Vector(location)
    if material: obj.data.materials.append(material)
    return obj

def _make_plane(name, size, location, rotation, material=None):
    """Create a plane for walls, facing 'inward' relative to its rotation."""
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0,0,0))
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = (size[0], size[1], 0)
    obj.location = Vector(location)
    obj.rotation_euler = rotation
    if material: obj.data.materials.append(material)
    return obj

def look_at(obj: bpy.types.Object, target: Vector) -> None:
    direction = target - obj.location
    if direction.length < 0.001:
        return
        
    # Check for gimbal lock on nearly vertical lines (looking straight up or down).
    if abs(direction.normalized().z) > 0.99:
        # For vertical shots, we explicitly set the orientation.
        # Downward facing (-Z) is (0, 0, 0) - its Up (+Y) is North (+Y).
        # Upward facing (+Z) is (pi, 0, 0).
        if direction.z < 0:
            obj.rotation_euler = Euler((0, 0, 0), 'XYZ')
        else:
            obj.rotation_euler = Euler((math.pi, 0, 0), 'XYZ')
        return
        
    # Standard look-at for all other angles:
    # Camera local -Z is forward, local Y is up.
    # to_track_quat("-Z", "Y") aligns -Z with direction and Y with world UP (Z).
    quat = direction.to_track_quat("-Z", "Y")
    obj.rotation_euler = quat.to_euler()

def hide_room_shell(hide=True):
    """Hide/Show the room shell objects."""
    names = ["Floor", "Ceiling", "Wall_North", "Wall_South", "Wall_East", "Wall_West"]
    for name in names:
        obj = bpy.data.objects.get(name)
        if obj:
            obj.hide_render = hide
            obj.hide_viewport = hide

def create_debug_cameras(room_size):
    rw, rd, rh = room_size
    dist = max(rw, rd) * 1.5
    
    cams = [
        ("DEBUG_Top",   (0, 0, dist), (0, 0, 0)),
        ("DEBUG_Front", (0, -dist, rh/2), (0, 0, 0)),
        ("DEBUG_Right", (dist, 0, rh/2), (0, 0, 0)),
        ("DEBUG_Left",  (-dist, 0, rh/2), (0, 0, 0)),
    ]
    
    for name, pos, target in cams:
        if name in bpy.data.objects:
             bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)
             
        cam_data = bpy.data.cameras.new(name)
        cam_data.type = 'ORTHO'
        cam_data.ortho_scale = max(rw, rd) * 2.0
        cam_obj = bpy.data.objects.new(name, cam_data)
        cam_obj.location = Vector(pos)
        bpy.context.scene.collection.objects.link(cam_obj)
        look_at(cam_obj, Vector(target))

def check_camera_occlusion(shot: Dict[str, Any], cam_pos: Vector, target_pos: Vector, entity_world_data: Dict[str, Any]) -> Optional[str]:
    """Check if the camera ray passes through any actor other than the subject."""
    subject_id = shot.get("subject")
    secondary = shot.get("secondary_subject")

    # OTS (Over-The-Shoulder) explicitly allows/requires passing through an actor
    if shot.get("shot_type") == "OTS":
        return None

    for aid, data in entity_world_data.items():
        if aid in (subject_id, secondary):
            continue
        if not data["asset"].startswith("character_"):
            continue

        # Distance from actor's center to the camera ray
        # We check at roughly shoulder/neck height
        actor_pos = data["position"].copy()
        actor_pos.z += 1.3 

        # 1. Check if camera is physically inside or too close to the actor's head/chest
        dist_to_cam = (cam_pos - actor_pos).length
        if dist_to_cam < 0.6: # 0.6m radius is enough to be 'too close' to a non-subject actor
            return f"Camera for {shot['shot_id']} is too close ({dist_to_cam:.2f}m) to {aid}'s body. Use a different angle."

        # 2. Check if the actor is blocking the line of sight
        ray = (target_pos - cam_pos).normalized()
        to_actor = actor_pos - cam_pos
        proj = to_actor.dot(ray)

        # If the actor is between the camera and the target
        if 0 < proj < (target_pos - cam_pos).length:
            perp_dist = (to_actor - ray * proj).length
            if perp_dist < 0.35: # 0.35m radius for actor body occlusion
                return f"Camera for {shot['shot_id']} passes through {aid}. Use angle='3q_frontal_left' or '3q_frontal_right' instead of 'frontal'."

    return None

def validate_staging(entity_world_data: Dict[str, Any], actors: List[Dict[str, Any]], furniture: List[Dict[str, Any]], hand_props: List[Dict[str, Any]], shots: List[Dict[str, Any]] = [], room: Dict[str, Any] = {}, lib: Optional[AssetLibrary] = None) -> List[str]:
    """Programmatic 'Common Sense' validation of actor and prop placement."""
    print("⚖️ [validation] Performing geometric staging checks...")
    errors = []

    # 0. Camera Occlusion Validation
    for shot in shots:
        # Re-calculate camera transform for validation
        try:
            cam_pos, target_pos = get_camera_transform(shot, room, entity_world_data, lib)
            occ_warning = check_camera_occlusion(shot, cam_pos, target_pos, entity_world_data)
            if occ_warning:
                errors.append(f"WARNING: {occ_warning}")
        except Exception as e:
            errors.append(f"ERROR: Failed to validate camera for {shot.get('shot_id')}: {e}")

    # 1. Furniture Anchor Validation (Seating)
    for f in furniture:
        if "chair" in f["asset"]:
            anchor_str = f.get("anchor", "")
            anchor_id = anchor_str.split('.')[0]
            if "table" in anchor_id:
                if ".seat_" not in anchor_str:
                    msg = f"CRITICAL: chair '{f['id']}' is anchored to the center/surface of '{anchor_id}', putting it INSIDE the table."
                    if lib:
                         parent_entry = next((e for e in furniture if e["id"] == anchor_id), None)
                         if parent_entry:
                              asset_id = parent_entry["asset"]
                              if asset_id in lib.asset_data:
                                   snaps = [s for s in lib.asset_data[asset_id].get("snap_points", {}).keys() if s.startswith("seat_")]
                                   msg += f" You MUST anchor it to one of these valid seat snaps: {snaps}"
                    errors.append(msg)

    # 2. Duplicate Anchor Detection (Furniture and Actors only)
    anchor_usage = {} # anchor_str -> list of ids
    for e in furniture + actors:
        a = e.get("anchor") or e.get("seated_on")
        if a:
            if a not in anchor_usage: anchor_usage[a] = []
            anchor_usage[a].append(e["id"])
            
    for a, ids in anchor_usage.items():
        if len(ids) > 1:
            errors.append(f"CRITICAL: Multiple entities {ids} share the same anchor '{a}'. They must be placed at unique snap points.")

    # 3. Collision Check (Actors)
    for i in range(len(actors)):
        for j in range(i + 1, len(actors)):
            id1, id2 = actors[i]["id"], actors[j]["id"]
            dist = (entity_world_data[id1]["position"] - entity_world_data[id2]["position"]).length
            if dist < 0.2:
                errors.append(f"CRITICAL: {id1} and {id2} are overlapping exactly (dist {dist:.2f}m). They must be placed at different anchors.")
            elif dist < 1.0:
                # If they face each other, 1.0m is the minimum for legroom
                a1_target = actors[i].get("face")
                a2_target = actors[j].get("face")
                if a1_target == id2 and a2_target == id1:
                     errors.append(f"CRITICAL: {id1} and {id2} are facing each other but are too close ({dist:.2f}m). Increase the distance between their chairs (e.g. use opposite table sides like 'seat_N1' and 'seat_S1').")

    # 4. Table Intersection Check
    for a in actors:
        if a["posture"] == "seated_at_table" and "table" in a:
             tid = a["table"]
             if tid in entity_world_data:
                  dist = (entity_world_data[a["id"]]["position"] - entity_world_data[tid]["position"]).length
                  if dist < 0.4:
                       errors.append(f"CRITICAL: Seated actor '{a['id']}' is inside the table '{tid}' (dist {dist:.2f}m). Use a 'seat_' snap point for the chair.")

    # 5. Prop Placement Validation (Surface Only)
    for p in hand_props:
        if "held_by" in p:
            continue
        on_anchor = p.get("on") or p.get("anchor")
        if not on_anchor or ".center" in on_anchor or "." not in on_anchor:
             errors.append(f"CRITICAL: hand_prop '{p['id']}' is missing a specific surface anchor. It MUST be anchored to '.surface' or '.top' (e.g., 'table_1.surface') to avoid being placed on the floor.")
             
        if p["id"] in entity_world_data:
            pos = entity_world_data[p["id"]]["position"]
            if pos.length < 0.001 and p.get("on") != "room.center" and p.get("anchor") != "room.center":
                 errors.append(f"CRITICAL: hand_prop '{p['id']}' is at the origin (0,0,0). It MUST have a valid 'on' property (e.g. 'table_1.surface').")

    return errors

def build_scene(json_path: str, props_lib: Optional[str], out_path: str):
    bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete()
    for c in list(bpy.data.collections): bpy.data.collections.remove(c)
    
    with open(json_path, "r") as f: data = json.load(f)
    
    if "scenes" in data and isinstance(data["scenes"], list):
        if not data["scenes"]: return
        scene_data = data["scenes"][0]
    else:
        scene_data = data
        
    room = scene_data.get("room")
    if not room:
        rb = scene_data.get("relational_blocking")
        if rb:
            scene_data = rb
            room = scene_data.get("room")
            
    if not room: raise ValueError(f"No 'room' in scene data: {json_path}")
    
    entity_world_data = {}
    all_furniture = scene_data.get("furniture", [])
    all_actors = scene_data.get("actors", [])
    all_entities = all_furniture + all_actors
    
    lib = None
    if props_lib and os.path.exists(props_lib) and AssetLibrary:
        manifest_path = props_lib.replace(".blend", ".manifest.json")
        lib = AssetLibrary(props_lib, manifest_path=manifest_path if os.path.exists(manifest_path) else None)

    # 0. Forced Square Room & Camera Occlusion Check
    rw, rd, rh = room["size_m"]
    side = max(rw, rd)
    rw = rd = side
    
    # Calculate all camera positions first to see if we need to expand the room
    for shot in scene_data.get("shots", []):
        try:
            # Estimate camera distance to center
            shot_type = shot.get("shot_type", "MS")
            distance = shot.get("distance_m_override") or SHOT_DEFAULTS.get(shot_type, SHOT_DEFAULTS["MS"])["distance"]
            # If distance + margin is > side/2, camera is likely outside.
            if distance + 1.0 > side/2:
                side = (distance + 1.0) * 2
                rw = rd = side
        except: pass

    room["size_m"] = [rw, rd, rh] # Update for resolution logic

    # 1. Room Shell
    _make_box("Floor", (rw, rd, 0.04), (0, 0, -0.02), _make_mat("mat_floor", (0.42, 0.40, 0.36, 1.0)))
    _make_box("Ceiling", (rw, rd, 0.04), (0, 0, rh + 0.02), _make_mat("mat_ceiling", (0.8, 0.8, 0.8, 1.0)))
    
    # Wall material with backface transparency to never obscure cameras
    wall_mat = _make_mat("mat_wall", (0.7, 0.7, 0.7, 1.0), backface_culling=True)
    
    # Use Planes for walls so backface culling works correctly from outside looking in
    _make_plane("Wall_North", (rw, rh), (0, rd/2, rh/2), (math.radians(90), 0, math.radians(180)), wall_mat)
    _make_plane("Wall_South", (rw, rh), (0, -rd/2, rh/2), (math.radians(90), 0, 0), wall_mat)
    _make_plane("Wall_East",  (rd, rh), (rw/2, 0, rh/2), (math.radians(90), 0, math.radians(90)), wall_mat)
    _make_plane("Wall_West",  (rd, rh), (-rw/2, 0, rh/2), (math.radians(90), 0, math.radians(-90)), wall_mat)

    # 2. Furniture
    ordered_furniture = get_resolution_order(all_furniture)
    for f in ordered_furniture:
        yaw = get_target_yaw(f, room, entity_world_data, all_entities, lib)
        f["yaw_deg"] = yaw
        pos = get_world_position(f, room, entity_world_data, lib)
        
        # Enforce floor rooting for furniture
        pos.z = 0.0
        
        obj = None
        if lib and f["asset"] in lib.available:
            # Formula for assets that face North (+Y) by default: -yaw (CW to CCW)
            blender_yaw = -yaw
            obj = lib.spawn(f["asset"], f"PROP_{f['id']}", (pos.x, pos.y, pos.z), blender_yaw)
            bpy.context.view_layer.update()
        
        entity_world_data[f["id"]] = {"position": pos, "yaw": yaw, "object": obj, "asset": f["asset"]}

    # 3. Actors
    for a in all_actors:
        yaw = get_target_yaw(a, room, entity_world_data, all_entities, lib)
        a["yaw_deg"] = yaw
        pos = get_actor_world_position(a, room, entity_world_data, lib)
        
        posture = a.get("posture", "standing")
        pose_key = "character_standing"
        if posture == "seated_at_table": pose_key = "character_seated_at_table"
        elif posture == "seated": pose_key = "character_seated"
        
        spawn_pos = pos.copy()
        if lib and pose_key in lib.asset_data:
             hips_z = lib.asset_data[pose_key].get("snap_points", {}).get("hips", [0,0,0.52])[2]
             spawn_pos.z -= hips_z
        
        obj = None
        if lib and pose_key in lib.available:
            blender_yaw = -yaw
            obj = lib.spawn(pose_key, f"CHAR_{a['id']}", (spawn_pos.x, spawn_pos.y, spawn_pos.z), blender_yaw)
            bpy.context.view_layer.update()
        
        entity_world_data[a["id"]] = {"position": pos, "yaw": yaw, "object": obj, "asset": pose_key}

    # 4. Hand Props (with distribution)
    hand_props = scene_data.get("hand_props", [])
    surface_occupancy = {} # anchor -> count
    for p in hand_props:
        pos = get_prop_world_position(p, room, entity_world_data, lib)
        
        # Enforce table-height rooting for unanchored hand props
        if pos.z < 0.001:
            pos.z = 0.75
            
        anchor = p.get("on") or p.get("anchor")
        
        # Determine ownership for dynamic placement
        owner_actor = None
        for a in all_actors:
            if a["id"].lower() in p["id"].lower():
                owner_actor = a
                break
                
        if owner_actor and owner_actor["id"] in entity_world_data and anchor:
            actor_pos = entity_world_data[owner_actor["id"]]["position"]
            direction = (actor_pos - pos).copy()
            direction.z = 0
            if direction.length > 0.01:
                direction.normalize()
                pos += direction * 0.35 # Shift 35cm towards the owner
            anchor = f"{anchor}_owner_{owner_actor['id']}"

        if anchor:
            count = surface_occupancy.get(anchor, 0)
            if count > 0:
                angle = count * 2.4 
                dist = 0.15 * (count**0.5) # Tighter cluster distance (15cm base)
                pos.x += math.cos(angle) * dist
                pos.y += math.sin(angle) * dist
            surface_occupancy[anchor] = count + 1
            
        obj = None
        if lib and p["asset"] in lib.available:
            obj = lib.spawn(p["asset"], f"PROP_{p['id']}", (pos.x, pos.y, pos.z), 0)
            bpy.context.view_layer.update()
        entity_world_data[p["id"]] = {"position": pos, "yaw": 0, "object": obj, "asset": p["asset"]}

    # 5. Shots
    for shot in scene_data.get("shots", []):
        cam_pos, cam_target = get_camera_transform(shot, room, entity_world_data, lib)
        cam_data = bpy.data.cameras.new(f"CAM_{shot['shot_id']}")
        cam_data.lens = shot.get("lens_mm", 35)
        cam = bpy.data.objects.new(f"CAM_{shot['shot_id']}", cam_data)
        cam.location = cam_pos
        bpy.context.scene.collection.objects.link(cam)
        look_at(cam, cam_target)

    # 6. Validation
    val_errors = validate_staging(entity_world_data, all_actors, all_furniture, hand_props, scene_data.get("shots", []), room, lib)
    for err in val_errors:
        print(err)

    # Final
    world = bpy.context.scene.world
    if world and world.use_nodes:
        for node in world.node_tree.nodes:
            if node.bl_idname == 'ShaderNodeTexEnvironment' and node.image:
                try:
                    node.image.pack()
                    print(f"  📦 Automatically packed environment texture '{node.image.name}' to ensure self-contained scene.")
                except Exception as e:
                    print(f"  ⚠️ Failed to pack environment texture: {e}")
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out_path))
    print(f"[ok] Saved {out_path}")

def _parse_argv():
    import argparse
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", required=True)
    parser.add_argument("--props-library", default=None)
    parser.add_argument("--out", default="output/scene_preview.blend")
    args = parser.parse_args(argv)
    return args.json, args.props_library, args.out

if __name__ == "__main__":
    j, l, o = _parse_argv()
    if j: build_scene(j, l, o)