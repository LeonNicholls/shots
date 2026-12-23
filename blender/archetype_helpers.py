"""
archetype_helpers.py
====================

Shared Blender utilities used by every archetype seed builder.

This module is the single source of truth for runtime use. When generating
a `source.py` snapshot for an archetype, `archetype_generator.py` inlines
the contents of this file into the snapshot so it remains self-contained
and runnable inside Blender's text editor.
"""

import os
import bpy
import math
from mathutils import Vector, Euler
from typing import Optional, Tuple, List, Dict, Any


# ---------------------------------------------------------------------------
# Environment skip flag — set by the pipeline when a standing set provides
# the environment geometry, so archetype builders can skip room shell and
# fixed-prop spawning.
# ---------------------------------------------------------------------------

_SKIP_ENVIRONMENT = False
_ZONE_ASSIGNMENTS = {}  # {slot_id: zone_empty_object}
_CURRENT_BINDING = None


def get_posture_description(actor_id: str, posture: str) -> str:
    """Search _CURRENT_BINDING for shots or beats where actor_id has the given posture,
    and return a combined description string.
    """
    global _CURRENT_BINDING
    if not _CURRENT_BINDING:
        return ""

    descriptions = []
    actor_id_upper = actor_id.upper()

    # 1. Map slot_id to character_id from binding["slots"]
    character_id = None
    slots = _CURRENT_BINDING.get("slots", {})
    if slots:
        slot_data = slots.get(actor_id_upper)
        if slot_data and isinstance(slot_data, dict):
            character_id = slot_data.get("character_id")

    # Helper to check if name matches (either slot ID or character name)
    def name_matches(name):
        if not name:
            return False
        nu = name.upper()
        return nu == actor_id_upper or (character_id and nu == character_id.upper())

    # 2. Check beats first
    beats = _CURRENT_BINDING.get("beats", [])
    for beat in beats:
        beat_desc = beat.get("description", "")
        for actor_state in beat.get("actors", []):
            act_id = actor_state.get("id") or actor_state.get("actor_id")
            act_posture = actor_state.get("posture", "")
            if name_matches(act_id) and act_posture.lower() == posture.lower():
                if beat_desc and beat_desc not in descriptions:
                    descriptions.append(beat_desc)

    # 3. Check shots
    shots = _CURRENT_BINDING.get("shots", [])
    for shot in shots:
        shot_desc = shot.get("visual_details", "")
        # Check shot_blocking overrides
        for sb in shot.get("shot_blocking", []):
            act_id = sb.get("id")
            act_posture = sb.get("posture", "")
            if name_matches(act_id) and act_posture.lower() == posture.lower():
                if shot_desc and shot_desc not in descriptions:
                    descriptions.append(shot_desc)
                dialogue = shot.get("dialogue")
                if dialogue and name_matches(dialogue.get("speaker_id")):
                    dlg_text = dialogue.get("text", "")
                    if dlg_text and dlg_text not in descriptions:
                        descriptions.append(dlg_text)

    return " ".join(descriptions)


def set_skip_environment(skip: bool, zone_assignments: dict = None):
    """Set the global flag that tells helpers to skip environment geometry.

    When True, build_room_shell() and spawn_fixed_props() become no-ops,
    because a standing set is providing the room geometry and furniture.
    Additionally, append_asset() will skip non-actor, non-hero-prop assets.

    When ``zone_assignments`` is provided (a dict mapping slot_id →
    zone Empty object), seat_actor/stand_actor will automatically place
    actors at zone positions when the archetype's furniture is skipped.
    This makes all archetypes set-aware without individual code changes.
    """
    global _SKIP_ENVIRONMENT, _ZONE_ASSIGNMENTS
    _SKIP_ENVIRONMENT = skip
    if zone_assignments is not None:
        _ZONE_ASSIGNMENTS = zone_assignments if skip else {}
    elif not skip:
        _ZONE_ASSIGNMENTS = {}


def is_environment_skipped() -> bool:
    """Query whether environment spawning is currently skipped."""
    return _SKIP_ENVIRONMENT


def get_zone_assignments() -> dict:
    """Return the active zone assignments, or empty dict."""
    return _ZONE_ASSIGNMENTS


_TEMPLATE_POS_A = None
_TEMPLATE_POS_B = None


def _transform_coordinate(coords, actor_name=None):
    """If _SKIP_ENVIRONMENT is active and ACTOR_ACTOR is in _ZONE_ASSIGNMENTS,
    transform the local coords (Vector, list, or tuple) by the ACTOR_ACTOR zone's world matrix,
    taking into account the zone's custom facing_deg property if its Blender rotation differs.
    Otherwise, return the coords as a Vector.
    """
    if coords is None:
        return None
    if isinstance(coords, (list, tuple, Vector)):
        if _SKIP_ENVIRONMENT and "ACTOR_ACTOR" in _ZONE_ASSIGNMENTS:
            zone_obj = _ZONE_ASSIGNMENTS["ACTOR_ACTOR"]
            if zone_obj is not None:
                z_val = coords[2] if len(coords) > 2 else 0.0

                # 1. Check if we can perform decoupled Z-placement for a specific actor zone
                if actor_name in _ZONE_ASSIGNMENTS and _ZONE_ASSIGNMENTS[actor_name] is not None:
                    specific_zone = _ZONE_ASSIGNMENTS[actor_name]
                    # Subtract default template base Z coordinate
                    t_z = 0.0
                    if actor_name == "ACTOR_A" and _TEMPLATE_POS_A is not None:
                        t_z = _TEMPLATE_POS_A.z
                    elif actor_name == "ACTOR_B" and _TEMPLATE_POS_B is not None:
                        t_z = _TEMPLATE_POS_B.z

                    # Transform horizontally only (XY)
                    c_vec = Vector((coords[0], coords[1], 0.0))
                    default_mid = zone_obj.get("default_mid")
                    if default_mid is not None:
                        c_vec.x -= default_mid[0]
                        c_vec.y -= default_mid[1]

                    zone_yaw = zone_obj.get("facing_deg")
                    if zone_yaw is not None:
                        target_rot_z = -math.radians(zone_yaw)
                        current_rot_z = zone_obj.rotation_euler.z
                        delta_rot_z = target_rot_z - current_rot_z
                        if abs(delta_rot_z) > 0.001:
                            rot = Euler((0, 0, delta_rot_z), 'XYZ')
                            c_vec.rotate(rot)

                    world_xy = zone_obj.matrix_world @ c_vec
                    world_z = specific_zone.matrix_world.translation.z + (z_val - t_z)
                    return Vector((world_xy.x, world_xy.y, world_z))

                # Fallback to standard midpoint alignment including Z
                c_vec = Vector((coords[0], coords[1], z_val))
                default_mid = zone_obj.get("default_mid")
                if default_mid is not None:
                    c_vec -= Vector(default_mid)

                zone_yaw = zone_obj.get("facing_deg")
                if zone_yaw is not None:
                    target_rot_z = -math.radians(zone_yaw)
                    current_rot_z = zone_obj.rotation_euler.z
                    delta_rot_z = target_rot_z - current_rot_z
                    if abs(delta_rot_z) > 0.001:
                        rot = Euler((0, 0, delta_rot_z), 'XYZ')
                        c_vec.rotate(rot)
                
                return zone_obj.matrix_world @ c_vec
        return Vector(coords)
    return coords


def _transform_yaw(yaw: float) -> float:
    """If _SKIP_ENVIRONMENT is active and ACTOR_ACTOR is in _ZONE_ASSIGNMENTS,
    rotate the local yaw by the Z-rotation (yaw) of the ACTOR_ACTOR zone.
    """
    if yaw is None:
        return None
    if _SKIP_ENVIRONMENT and "ACTOR_ACTOR" in _ZONE_ASSIGNMENTS:
        zone_obj = _ZONE_ASSIGNMENTS["ACTOR_ACTOR"]
        if zone_obj is not None:
            zone_yaw = zone_obj.get("facing_deg")
            if zone_yaw is None:
                zone_yaw = math.degrees(zone_obj.rotation_euler.z)
            return (yaw + zone_yaw) % 360.0
    return yaw


# ---------------------------------------------------------------------------
# Reset / scene setup
# ---------------------------------------------------------------------------

def reset_scene():
    """Wipe the current scene of all objects, materials, lights, cameras."""
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    # Robustly delete all objects from the database to prevent orphaned/unlinked object clashing and .001 suffixes
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)
    for m in list(bpy.data.meshes):
        if m.users == 0: bpy.data.meshes.remove(m)
    for m in list(bpy.data.materials):
        if m.users == 0: bpy.data.materials.remove(m)
    for l in list(bpy.data.lights):
        if l.users == 0: bpy.data.lights.remove(l)
    for c in list(bpy.data.cameras):
        if c.users == 0: bpy.data.cameras.remove(c)


# ---------------------------------------------------------------------------
# Materials & primitives
# ---------------------------------------------------------------------------

def make_mat(name: str, color: Tuple[float, float, float, float],
             roughness: float = 0.65, backface_culling: bool = False):
    """Create or retrieve a Principled BSDF material. backface_culling
    enables transparent backfaces — useful for room walls so cameras
    can see into the room from outside without removing geometry."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = roughness
    if backface_culling:
        m.blend_method = 'BLEND'
        m.use_backface_culling = True
        nodes = m.node_tree.nodes
        links = m.node_tree.links
        mix = nodes.new("ShaderNodeMixShader")
        transp = nodes.new("ShaderNodeBsdfTransparent")
        geom = nodes.new("ShaderNodeNewGeometry")
        output = nodes.get("Material Output")
        links.new(geom.outputs["Backfacing"], mix.inputs[0])
        links.new(bsdf.outputs[0], mix.inputs[1])
        links.new(transp.outputs[0], mix.inputs[2])
        links.new(mix.outputs[0], output.inputs[0])
    return m


def make_box(name: str, size: Tuple[float, float, float],
             location: Tuple[float, float, float], material=None):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = name
    obj.dimensions = size
    obj.location = Vector(location)
    if material:
        obj.data.materials.append(material)
    return obj


def make_plane(name: str, size: Tuple[float, float],
               location: Tuple[float, float, float],
               rotation: Tuple[float, float, float], material=None):
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = name
    obj.dimensions = (size[0], size[1], 0)
    obj.location = Vector(location)
    obj.rotation_euler = rotation
    if material:
        obj.data.materials.append(material)
    return obj


def make_cylinder(name: str, radius: float, depth: float,
                  location: Tuple[float, float, float],
                  material=None, vertices: int = 32):
    """Create a cylinder primitive. `depth` is height along Z.
    The cylinder is centered at `location`."""
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices, radius=radius, depth=depth,
        location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = name
    obj.location = Vector(location)
    if material:
        obj.data.materials.append(material)
    return obj


def make_sphere(name: str, radius: float,
                location: Tuple[float, float, float], material=None):
    """Create a UV sphere primitive.
    The sphere is centered at `location`."""
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = name
    obj.location = Vector(location)
    if material:
        obj.data.materials.append(material)
    return obj


# ---------------------------------------------------------------------------
# Asset library spawning
# ---------------------------------------------------------------------------

def append_asset(blend_path: str, asset_id: str, instance_name: str,
                 location: Tuple[float, float, float] = (0, 0, 0),
                 yaw_deg: float = 0.0) -> Optional[bpy.types.Object]:
    """Append a collection from `blend_path`, position and rotate it,
    return its root. Returns None if the asset isn't found.

    When ``_SKIP_ENVIRONMENT`` is True (a standing set provides geometry),
    fixed-prop assets (tables, chairs, room shells) are automatically
    skipped. Only actors (``ACTOR_*``), hero props (``HERO_*``), and
    archetype dressing (``VOTIVE_*``, ``DRESSING_*``) are spawned — the
    standing set supplies all furniture.
    """
    # Skip furniture when a standing set provides the environment.
    # Actors, hero props, and archetype-specific dressing always spawn.
    if _SKIP_ENVIRONMENT:
        if not (instance_name.startswith("ACTOR_")
                or instance_name.startswith("HERO_")
                or instance_name.startswith("VOTIVE_")
                or instance_name.startswith("DRESSING_")):
            return None
        # Only transform coordinates for actors; props/dressing are calculated in world space
        if instance_name.startswith("ACTOR_"):
            base_name = instance_name.split("__")[0]
            location = _transform_coordinate(location, actor_name=base_name)
            yaw_deg = _transform_yaw(yaw_deg)
    else:
        if instance_name.startswith("ACTOR_"):
            base_name = instance_name.split("__")[0]
            location = _transform_coordinate(location, actor_name=base_name)
        else:
            location = _transform_coordinate(location)
        yaw_deg = _transform_yaw(yaw_deg)

    import os
    if asset_id.startswith("character_"):
        # Resolve posture
        p_lower = asset_id.lower()
        if "standing" in p_lower or "stride" in p_lower or "aiming" in p_lower:
            posture = "standing"
        elif "lying_propped" in p_lower:
            posture = "lying_propped"
        elif "lying" in p_lower:
            posture = "lying"
        else:
            posture = "seated"
        at_table = "_at_table" in p_lower
        
        # Look up description from active binding for this actor slot and posture
        desc = get_posture_description(instance_name.split("__")[0], posture)

        humans_dir = os.path.join(os.path.dirname(os.path.abspath(blend_path)), "humans")
        if not os.path.exists(humans_dir) or not os.path.exists(os.path.join(humans_dir, "human_models.json")):
            blender_dir = os.path.dirname(os.path.abspath(__file__))
            humans_dir = os.path.join(blender_dir, "humans")
        from neutral_actor_spawner import spawn_neutral_actor
        try:
            return spawn_neutral_actor(
                instance_name=instance_name,
                posture=posture,
                location=location,
                yaw_deg=yaw_deg,
                humans_dir=humans_dir,
                at_table=at_table,
                description=desc
            )
        except Exception as e:
            print(f"  ⚠️ [append_asset] Failed to spawn neutral actor '{instance_name}': {e}. Falling back to blocky mannequin.")

    if not os.path.exists(blend_path):
        print(f"  ❌ props library not found: {blend_path}")
        return None

    before_objs = set(bpy.data.objects)
    try:
        with bpy.data.libraries.load(blend_path, link=False) as (src, dst):
            if asset_id in src.collections:
                dst.collections = [asset_id]
            else:
                print(f"  ⚠️  asset '{asset_id}' not in library; skipping")
                return None
    except Exception as e:
        print(f"  ❌ library load failed: {e}")
        return None

    new_objs = set(bpy.data.objects) - before_objs
    for obj in new_objs:
        if not any(c in obj.users_collection
                   for c in [bpy.context.scene.collection]):
            bpy.context.scene.collection.objects.link(obj)

    # Find root: the only top-level non-snap object. If multiple exist,
    # parent them under a fresh empty.
    non_snap_roots = [o for o in new_objs
                      if o.parent is None and not o.get("snap_name")]
    if len(non_snap_roots) == 1:
        root = non_snap_roots[0]
    else:
        root = bpy.data.objects.new(instance_name, None)
        bpy.context.scene.collection.objects.link(root)
        for o in non_snap_roots:
            o.parent = root

    # Re-parent any orphan snap empties to the root.
    for o in new_objs:
        if o.get("snap_name") is not None and o.parent is None:
            o.parent = root

    root.name = instance_name
    root.location = Vector(location)
    root.rotation_euler = (0, 0, math.radians(yaw_deg))
    bpy.context.view_layer.update()
    return root


def snap_world(instance_root: bpy.types.Object, name: str) -> Optional[Vector]:
    """Return the world position of a named snap point on a spawned asset."""
    if not instance_root:
        return None
    for child in getattr(instance_root, "children_recursive", getattr(instance_root, "children", [])):
        if child.get("snap_name") == name or child.name == name or child.name.startswith(f"{name}."):
            return child.matrix_world.translation.copy()
    return None


def make_proxy(name: str, size: Tuple[float, float, float],
               location: Tuple[float, float, float],
               color: Tuple[float, float, float, float] = (1, 0, 0, 1),
               shape: Optional[str] = None,
               yaw_deg: float = 0.0):
    """Fallback shape proxy when an asset is missing from the library.
    Tinted color (defaults to red) so it's visible in the viewport."""
    if _SKIP_ENVIRONMENT:
        if not (name.startswith("ACTOR_")
                or name.startswith("HERO_")
                or name.startswith("VOTIVE_")
                or name.startswith("DRESSING_")):
            return None
        # Only transform coordinates for actors
        if name.startswith("ACTOR_"):
            base_name = name.split("__")[0]
            transformed_location = _transform_coordinate(location, actor_name=base_name)
        else:
            transformed_location = location
    else:
        transformed_location = _transform_coordinate(location)
        
    mat = make_mat(f"mat_proxy_{name}", color)
    
    # Resolve shape type and use corresponding primitive generator
    generator = "box"
    if shape:
        try:
            from prop_shape_classifier import SHAPES
            if shape in SHAPES:
                generator = SHAPES[shape]["generator"]
        except ImportError:
            # Fallback if prop_shape_classifier is not importable
            if shape in ["cylinder", "disk", "vessel"]:
                generator = "cylinder"
            elif shape == "sphere":
                generator = "uv_sphere"
                
    if generator == "cylinder":
        # First element is radius, third is depth/height
        obj = make_cylinder(name, radius=size[0], depth=size[2], location=transformed_location, material=mat)
    elif generator == "uv_sphere":
        # First element is radius
        obj = make_sphere(name, radius=size[0], location=transformed_location, material=mat)
    else:
        obj = make_box(name, size, transformed_location, mat)
        
    obj["is_proxy"] = True
    
    if yaw_deg != 0.0:
        obj.rotation_euler[2] = math.radians(yaw_deg)
        
    # Rotate proxy if skip environment is active, ACTOR_ACTOR is present, and it's an actor
    if _SKIP_ENVIRONMENT and "ACTOR_ACTOR" in _ZONE_ASSIGNMENTS and name.startswith("ACTOR_"):
        zone_obj = _ZONE_ASSIGNMENTS["ACTOR_ACTOR"]
        if zone_obj is not None:
            zone_yaw = zone_obj.get("facing_deg")
            if zone_yaw is None:
                zone_yaw = math.degrees(zone_obj.rotation_euler.z)
            obj.rotation_euler[2] = math.radians(zone_yaw)
            
    return obj


def place_seated_on_furniture(actor: Optional[bpy.types.Object],
                              seat_world: Optional[Vector],
                              fallback_lift_z: float = 0.0) -> Optional[Vector]:
    """Lift a seated character so the actor's `hips` snap lands on
    `seat_world` (the world position of a furniture seat snap).

    Robust against varying asset proportions and varying seat heights:
    the character's natural hip-above-origin is queried from the actor's
    own `hips` snap rather than assumed.

    The actor must have already been spawned (typically at z=0). On
    success, returns the actor's world `eye` position so the caller can
    use it as the camera-target reference. On failure (proxy, missing
    snap, missing seat), the actor's Z is set to `fallback_lift_z` and
    None is returned.
    """
    if actor is None or seat_world is None:
        if actor is not None:
            loc = actor.location
            actor.location = (loc[0], loc[1], fallback_lift_z)
            bpy.context.view_layer.update()
        return None

    if actor.get("is_proxy"):
        # Proxies are simple boxes — just place at seat height.
        actor.location = (seat_world.x, seat_world.y, seat_world.z)
        return None

    # Use explicit hip_z override from model registry when available.
    # Neutral actors store this from human_models.json so the JSON hip_z
    # is the authoritative value, not the bone-derived snap position.
    override_hip_z = actor.get("hip_z_override")
    if override_hip_z is not None:
        actor.location = (seat_world.x, seat_world.y,
                          seat_world.z - override_hip_z)
        bpy.context.view_layer.update()
        eye = snap_world(actor, "eye")
        return eye

    hip = snap_world(actor, "hips")
    if hip is None:
        loc = actor.location
        actor.location = (loc[0], loc[1], fallback_lift_z)
        bpy.context.view_layer.update()
        return None

    # Lift so hip snap lands on seat_world.z (relative to actor's current Z position)
    actor.location = (seat_world.x, seat_world.y,
                      seat_world.z - (hip.z - actor.location.z))
    bpy.context.view_layer.update()

    eye = snap_world(actor, "eye")
    return eye


# ---------------------------------------------------------------------------
# Smart actor introspection — query state instead of reasoning about it.
#
# These helpers are the foundation of the Tier-2 kit redesign. They make
# the archetype code's job to *describe what's where*; the helpers do
# the geometry. They prevent recurring bugs:
#   - hardcoded EYE_HEIGHT instead of querying actor.eye snap
#   - SHOULDER_DROP=0.18 used for seated actors (should be 0.05)
#   - actor yaw flipped 180° because the comment was wrong (table_3_to_6p)
#   - 85mm lens used at 0.6m subject distance (face won't fit)
# ---------------------------------------------------------------------------

# Posture-keyed fallback constants. Asset snaps are queried first; these
# are used only when snap points are missing (proxies, asset-load failures).
SHOULDER_DROP = {
    "standing":         0.18,   # head-to-shoulder for upright actor
    "seated":           0.05,   # compressed for seated actor
    "seated_at_table":  0.05,
    "lying_propped":    0.04,
    "lying":            0.0,
}

EYE_FALLBACK_Z = {
    "standing":         1.65,
    "seated":           1.10,   # generic seated (couch, bench)
    "seated_at_table":  1.30,   # seated higher (chair at table)
    "lying_propped":    0.75,   # head on pillow
    "lying":            0.10,   # flat on back
}


def yaw_to_forward(yaw_deg: float) -> Vector:
    """Convert yaw degrees to a unit forward vector.

    Convention: yaw=0 → +Y, yaw=90 → -X, yaw=180 → -Y, yaw=270 → +X.
    Rotates counter-clockwise around +Z when viewed from above. This
    matches Blender's Z-rotation when Y is "north" in the scene.
    """
    rad = math.radians(yaw_deg)
    return Vector((-math.sin(rad), math.cos(rad), 0))


def yaw_to_face(from_xy, to_xy) -> float:
    """Return yaw (degrees) for an actor at `from_xy` to face `to_xy`.

    This eliminates an entire class of bug: instead of mentally deriving
    yaw=270 because the actor is on the west side and the table center
    is to their east, just say `yaw_to_face(actor_pos, table_center)`.
    """
    dx = to_xy[0] - from_xy[0]
    dy = to_xy[1] - from_xy[1]
    return math.degrees(math.atan2(-dx, dy))


def actor_yaw_deg(actor) -> float:
    """Read an actor's current yaw in degrees (Z-rotation only)."""
    if actor is None:
        return 0.0
    rot = actor.rotation_euler
    rot_z = rot[2] if not hasattr(rot, "z") else rot.z
    return math.degrees(rot_z)


def actor_forward(actor) -> Vector:
    """Unit vector for the direction `actor` is currently facing."""
    return yaw_to_forward(actor_yaw_deg(actor))


def actor_right(actor) -> Vector:
    """Unit vector for the actor's right-hand side."""
    rad = math.radians(actor_yaw_deg(actor))
    return Vector((math.cos(rad), math.sin(rad), 0))


def actor_eye(actor, posture: str = "standing") -> Vector:
    """World position of the actor's eye snap, with posture-appropriate
    fallback. Falls back to actor.location.xy + EYE_FALLBACK_Z[posture]
    when the asset is a proxy or has no `eye` snap."""
    if actor is None:
        return Vector((0, 0, EYE_FALLBACK_Z.get(posture, 1.65)))
    if not actor.get("is_proxy"):
        eye = snap_world(actor, "eye")
        if eye is not None:
            return eye
    return Vector((actor.location[0], actor.location[1],
                   EYE_FALLBACK_Z.get(posture, 1.65)))


def actor_shoulder(actor, posture: str = "standing") -> Vector:
    """World position of the actor's shoulder. Queries `shoulder` snap;
    falls back to eye - SHOULDER_DROP[posture]."""
    if actor is not None and not actor.get("is_proxy"):
        shoulder = snap_world(actor, "shoulder")
        if shoulder is not None:
            return shoulder
    eye = actor_eye(actor, posture)
    return Vector((eye.x, eye.y,
                   eye.z - SHOULDER_DROP.get(posture, 0.18)))


def lens_for_distance(distance_m: float, shot_type: str = "CU") -> float:
    """Recommended lens (mm) for the given camera-to-subject distance.

    Cheat sheet derived from Tier-1 lessons. Use this anywhere you'd
    otherwise hardcode a lens — and in particular, never hardcode 85mm
    for a CU without verifying distance > 1.0m first.

        CU:  <0.7m → 35mm  |  0.7-1.0m → 50mm  |  ≥1.0m → 85mm
        MCU: <0.7m → 28mm  |  0.7-1.0m → 35mm  |  1.0-1.5m → 50mm  |  ≥1.5m → 85mm
        OTS: <0.7m → 35mm  |  0.7-1.0m → 50mm  |  ≥1.0m → 85mm
    """
    if shot_type == "CU":
        if distance_m < 0.7: return 35.0
        if distance_m < 1.0: return 50.0
        return 85.0
    if shot_type == "MCU":
        if distance_m < 0.7: return 28.0
        if distance_m < 1.0: return 35.0
        if distance_m < 1.5: return 50.0
        return 85.0
    if shot_type == "OTS":
        if distance_m < 0.7: return 35.0
        if distance_m < 1.0: return 50.0
        return 85.0
    return 50.0


def _resolve_face_target(face_target):
    """Convert a face_target (Vector, tuple, actor, actor_data dict) into
    an (x, y) tuple."""
    if face_target is None:
        return None
    if isinstance(face_target, dict) and "actor" in face_target:
        face_target = face_target["actor"]
    if face_target is not None and hasattr(face_target, "location"):
        return (face_target.location[0], face_target.location[1])
    if hasattr(face_target, "x") and hasattr(face_target, "y"):
        return (face_target.x, face_target.y)
    if isinstance(face_target, (tuple, list)) and len(face_target) >= 2:
        return (face_target[0], face_target[1])
    raise TypeError(f"can't resolve face_target: {face_target!r}")


def _make_actor_data(actor, posture: str) -> Dict[str, Any]:
    """Build the rich actor-data dict returned from seat_actor / stand_actor.

    Cached values (eye, shoulder, facing) are valid as long as the actor
    hasn't been re-located or re-rotated. Re-call seat_actor/stand_actor
    if the actor moves.
    """
    eye = actor_eye(actor, posture)
    shoulder = actor_shoulder(actor, posture)
    facing = actor_forward(actor)
    return {
        "actor":    actor,
        "id":       actor.name if actor is not None else None,
        "posture":  posture,
        "eye":      eye,
        "shoulder": shoulder,
        "facing":   facing,
        "yaw_deg":  actor_yaw_deg(actor),
    }


def seat_actor(actor, chair, face_target=None,
               posture: str = "seated") -> Dict[str, Any]:
    """Smart seated-actor placement.

    Replaces the manual sequence:
        1. snap_world(chair, "seat") → seat_world
        2. compute actor yaw mentally (← bug-prone)
        3. set actor.rotation_euler
        4. place_seated_on_furniture(actor, seat_world)
        5. snap_world(actor, "eye") → eye_world
        6. cache (eye_world, EYE_Z, ...) for camera helpers

    With this helper:
        a_data = seat_actor(actor_a, chair_a, face_target=actor_b,
                            posture="seated_at_table")

    Args:
        actor: spawned actor object.
        chair: chair / couch / bench / stool object (with a "seat" snap),
            OR a Vector representing the seat world position directly
            (for cases like car seats where the seating is a snap on a
            larger asset like the car body itself),
            OR an action zone Empty from a standing set (has
            "is_action_zone" custom property — uses zone's world
            position and facing_deg for placement).
        face_target: what the actor should face. Vector, tuple, another
            actor object, or another seat_actor()-returned data dict.
            None leaves rotation alone.
        posture: one of "seated", "seated_at_table", "lying_propped".
            Determines fallback eye Z and shoulder drop.

    Returns:
        Actor-data dict consumable by camera helpers (add_*_pair_smart).
    """
    # --- Auto-resolve from global zone assignments when furniture was skipped ---
    if _SKIP_ENVIRONMENT and actor is not None:
        actor_name = actor.name
        zone = _ZONE_ASSIGNMENTS.get(actor_name)
        if zone is not None:
            chair = zone

    # --- Action zone path: zone Empty provides position + default facing ---
    if (chair is not None
            and hasattr(chair, "get")
            and chair.get("is_action_zone")):
        zone_pos = chair.matrix_world.translation.copy()
        zone_yaw = chair.get("facing_deg", 0)
        # Place actor at the zone's XY, on the floor
        place_seated_on_furniture(actor, zone_pos, fallback_lift_z=0.0)
        # Orient: prefer explicit face_target, fall back to zone's facing_deg
        if face_target is not None and actor is not None:
            face_target = _transform_coordinate(face_target)
            target_xy = _resolve_face_target(face_target)
            yaw_deg = yaw_to_face(
                (actor.location[0], actor.location[1]), target_xy)
        else:
            yaw_deg = zone_yaw
        if actor is not None:
            actor.rotation_euler = (0, 0, math.radians(yaw_deg))
            try:
                bpy.context.view_layer.update()
            except (RuntimeError, AttributeError):
                pass
        return _make_actor_data(actor, posture)

    # --- Standard path: furniture object or raw position ---
    seat_world = None
    if chair is None:
        seat_world = None
    elif hasattr(chair, "x") and hasattr(chair, "y") and not hasattr(chair, "location"):
        # It's a Vector / tuple-like seat position, not an asset object
        seat_world = _transform_coordinate(chair)
    elif hasattr(chair, "get") and not chair.get("is_proxy"):
        seat_world = snap_world(chair, "seat")

    place_seated_on_furniture(actor, seat_world, fallback_lift_z=0.0)

    if face_target is not None and actor is not None:
        face_target = _transform_coordinate(face_target)
        target_xy = _resolve_face_target(face_target)
        yaw_deg = yaw_to_face(
            (actor.location[0], actor.location[1]), target_xy)
        actor.rotation_euler = (0, 0, math.radians(yaw_deg))
        try:
            bpy.context.view_layer.update()
        except (RuntimeError, AttributeError):
            pass

    return _make_actor_data(actor, posture)


def stand_actor(actor, location=None, face_target=None,
                posture: str = "standing") -> Dict[str, Any]:
    """Smart standing-actor placement. Same return shape as seat_actor.

    Args:
        actor: spawned actor object.
        location: (x, y, z) world position, an action zone Empty
            (has "is_action_zone" custom property), or None to leave
            location alone.
        face_target: what to face. None leaves rotation alone.
        posture: usually "standing".
    """
    # --- Auto-resolve from global zone assignments when furniture was skipped ---
    if _SKIP_ENVIRONMENT and actor is not None:
        actor_name = actor.name
        zone = _ZONE_ASSIGNMENTS.get(actor_name)
        if zone is not None:
            location = zone

    # --- Action zone path ---
    if (location is not None
            and hasattr(location, "get")
            and location.get("is_action_zone")):
        zone_pos = location.matrix_world.translation.copy()
        zone_yaw = location.get("facing_deg", 0)
        if actor is not None:
            actor.location = (zone_pos.x, zone_pos.y, zone_pos.z)
        if face_target is not None and actor is not None:
            face_target = _transform_coordinate(face_target)
            target_xy = _resolve_face_target(face_target)
            yaw_deg = yaw_to_face(
                (actor.location[0], actor.location[1]), target_xy)
        else:
            yaw_deg = zone_yaw
        if actor is not None:
            actor.rotation_euler = (0, 0, math.radians(yaw_deg))
            try:
                bpy.context.view_layer.update()
            except (RuntimeError, AttributeError):
                pass
        return _make_actor_data(actor, posture)

    # --- Standard path ---
    if actor is not None and location is not None:
        location = _transform_coordinate(location)
        z = location[2] if len(location) > 2 else 0
        if z < -0.1:
            z = 0.0
        actor.location = (location[0], location[1], z)

    if face_target is not None and actor is not None:
        face_target = _transform_coordinate(face_target)
        target_xy = _resolve_face_target(face_target)
        yaw_deg = yaw_to_face(
            (actor.location[0], actor.location[1]), target_xy)
        actor.rotation_euler = (0, 0, math.radians(yaw_deg))
        try:
            bpy.context.view_layer.update()
        except (RuntimeError, AttributeError):
            pass

    return _make_actor_data(actor, posture)


# ---------------------------------------------------------------------------
# Camera placement
# ---------------------------------------------------------------------------

RIGGED_CAMERA_BLEND_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "cameras", "RiggedCamera.blend"
)

# Shot type to f-stop mapping — Spielberg deep-focus style.
# High f-stops keep foreground and background actors simultaneously sharp.
SHOT_TYPE_FSTOPS = {
    "ECU": 4.0,
    "CU": 5.6,
    "MCU": 5.6,
    "MS": 8.0,
    "MLS": 8.0,
    "LS": 8.0,
    "WS": 11.0,
    "WIDE": 11.0,
    "EXTREME_WIDE": 11.0,
    "INSERT": 5.6,
}

# Super 35 Standard sensor width (mm) — matches 35mm motion picture film gate.
SENSOR_WIDTH_MM = 24.89

# Hyperfocal distance (meters) for deep-focus staging.
# With a 21mm lens at f/8 on Super 35, the hyperfocal distance is ~3m,
# keeping everything from ~1.5m to infinity acceptably sharp.
HYPERFOCAL_DISTANCE_M = 3.0


def look_at(obj: bpy.types.Object, target: Vector) -> None:
    """Orient a camera (or any -Z-forward object) to point at `target`."""
    ft_obj = bpy.data.objects.get(f"{obj.name}_FT")
    if ft_obj:
        ft_obj.location = Vector(target)
        fp_obj = bpy.data.objects.get(f"{obj.name}_FP")
        if fp_obj and not fp_obj.constraints:
            fp_obj.location = Vector(target)
    else:
        direction = Vector(target) - obj.location
        if direction.length < 0.001:
            return
        quat = direction.to_track_quat("-Z", "Y")
        obj.rotation_euler = quat.to_euler()


def spawn_rigged_camera(name: str, location: Tuple[float, float, float],
                         target: Tuple[float, float, float], lens_mm: float = 50.0,
                         shot_type: str = "MS",
                         use_for: Optional[List[str]] = None,
                         hide: Optional[List[str]] = None,
                         clean: bool = False,
                         is_world_space: bool = False,
                         fstop: Optional[float] = None) -> Tuple[bpy.types.Object, bpy.types.Object, bpy.types.Object]:
    """Spawn an instance of the rigged camera rig (Camera + FP + FT) from RiggedCamera.blend.

    Returns (cam_obj, fp_obj, ft_obj).
    """
    if not is_world_space:
        location = _transform_coordinate(location)
        target = _transform_coordinate(target)

    fp_name = f"{name}_FP"
    ft_name = f"{name}_FT"

    existing_cam = bpy.data.objects.get(name)
    existing_fp = bpy.data.objects.get(fp_name)
    existing_ft = bpy.data.objects.get(ft_name)
    if existing_cam and existing_fp and existing_ft:
        existing_cam.location = Vector(location)
        existing_ft.location = Vector(target)
        existing_fp.location = Vector(target)
        if lens_mm is not None and existing_cam.type == 'CAMERA':
            existing_cam.data.lens = lens_mm
        return existing_cam, existing_fp, existing_ft

    rig_path = RIGGED_CAMERA_BLEND_PATH
    if not os.path.exists(rig_path):
        rig_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "cameras", "RiggedCamera.blend"))

    with bpy.data.libraries.load(rig_path, link=False) as (data_from, data_to):
        data_to.objects = [n for n in data_from.objects if n in ["Camera", "FP", "FT"]]

    cam_obj = None
    fp_obj = None
    ft_obj = None

    for obj in data_to.objects:
        if obj.name == "Camera":
            cam_obj = obj
            cam_obj.name = name
        elif obj.name == "FP":
            fp_obj = obj
            fp_obj.name = fp_name
        elif obj.name == "FT":
            ft_obj = obj
            ft_obj.name = ft_name

    for obj in [cam_obj, fp_obj, ft_obj]:
        if obj and obj.name not in bpy.context.scene.collection.objects:
            bpy.context.scene.collection.objects.link(obj)

    if cam_obj:
        for c in list(cam_obj.constraints):
            if c.type == 'DAMPED_TRACK':
                cam_obj.constraints.remove(c)
        track_c = next((c for c in cam_obj.constraints if c.type == 'TRACK_TO'), None)
        if not track_c:
            track_c = cam_obj.constraints.new(type='TRACK_TO')
        track_c.target = ft_obj
        track_c.track_axis = 'TRACK_NEGATIVE_Z'
        track_c.up_axis = 'UP_Y'
        track_c.use_target_z = False
        if cam_obj.type == 'CAMERA':
            cam_data = cam_obj.data
            if lens_mm is not None:
                cam_data.lens = lens_mm
            # Super 35 sensor for cinematic field of view
            cam_data.sensor_width = SENSOR_WIDTH_MM
            cam_data.sensor_fit = 'AUTO'
            # Depth of Field: focus object tracking on FP/FT empty
            cam_data.dof.use_dof = True
            cam_data.dof.focus_object = fp_obj if fp_obj else ft_obj
            cam_data.dof.focus_distance = HYPERFOCAL_DISTANCE_M
            if fstop is None:
                fstop = SHOT_TYPE_FSTOPS.get(shot_type.upper(), 8.0)
            cam_data.dof.aperture_fstop = fstop
            cam_data.passepartout_alpha = 1.0
            cam_data.show_limits = True

    if fp_obj:
        for c in fp_obj.constraints:
            if c.type == 'COPY_LOCATION':
                c.target = ft_obj
                c.use_offset = False

    if cam_obj:
        cam_obj.location = Vector(location)
    if ft_obj:
        ft_obj.location = Vector(target)
    if fp_obj:
        fp_obj.location = Vector((0, 0, 0))

    if cam_obj:
        cam_obj["target"] = list(target)
        cam_obj["shot_type"] = shot_type
        cam_obj["use_for"] = ",".join(use_for or [])
        cam_obj["hide_for_render"] = ",".join(hide or [])
        cam_obj["clean"] = bool(clean)

    return cam_obj, fp_obj, ft_obj


def make_camera(name: str, location: Tuple[float, float, float],
                target: Tuple[float, float, float], lens_mm: float = 50.0,
                shot_type: str = "MS",
                use_for: Optional[List[str]] = None,
                hide: Optional[List[str]] = None,
                clean: bool = False,
                is_world_space: bool = False,
                fstop: Optional[float] = None) -> bpy.types.Object:
    """Create a camera with full PRD-compliant metadata baked in as
    custom properties. Uses rigged camera rig (Camera + FP + FT).
    """
    cam_obj, _, _ = spawn_rigged_camera(
        name=name, location=location, target=target, lens_mm=lens_mm,
        shot_type=shot_type, use_for=use_for, hide=hide, clean=clean,
        is_world_space=is_world_space, fstop=fstop
    )
    return cam_obj



# ---------------------------------------------------------------------------
# Lighting presets
# ---------------------------------------------------------------------------

# Each preset is a list of light specs:
#   (name, type, energy, size_or_radius, location, target, color_kelvin_hint)
# where `target` is the point the light should aim at (None for omnidirectional).

LIGHTING_PRESETS = {
    "warm_practical": {
        "key_kelvin": 2200, "fill_kelvin": 2800, "palette": "warm_amber",
        "lights": [
            ("KeyLight",  "AREA",  600, 1.5, (0, 0, 2.7), (0, 0, 1),
             (1.00, 0.85, 0.65)),
            ("FillLight", "AREA",  150, 2.5, (-2, 2, 2.4), (0, 0, 1),
             (1.00, 0.92, 0.78)),
        ],
    },
    "cool_naturalistic": {
        "key_kelvin": 5500, "fill_kelvin": 4200, "palette": "neutral_cool",
        "lights": [
            ("KeyLight",  "AREA",  900, 2.0, (-1.5, 0, 2.7), (0, 0, 1),
             (0.85, 0.92, 1.00)),
            ("FillLight", "AREA",  300, 3.0, (2.5, 2, 2.5), (0, 0, 1),
             (0.95, 0.97, 1.00)),
        ],
    },
    "cool_office": {
        "key_kelvin": 4200, "fill_kelvin": 4500, "palette": "office_fluorescent",
        "lights": [
            ("KeyLight",  "AREA",  800, 3.0, (0, 0, 2.8), (0, 0, 1),
             (0.92, 0.95, 1.00)),
            ("WindowLight", "AREA", 400, 2.0, (3, 0, 1.8), (0, 0, 1.4),
             (0.88, 0.92, 1.00)),
        ],
    },
    "soft_intimate": {
        "key_kelvin": 2700, "fill_kelvin": 3000, "palette": "soft_warm",
        "lights": [
            ("BedsideLamp", "AREA", 400, 0.6, (1.0, 0.5, 1.2), (0, 0, 0.8),
             (1.00, 0.82, 0.62)),
            ("AmbientFill", "AREA", 80,  3.0, (-1, -1, 2.5), (0, 0, 1),
             (1.00, 0.92, 0.82)),
        ],
    },
    "noir_bar": {
        "key_kelvin": 2200, "fill_kelvin": 2600, "palette": "low_amber",
        "lights": [
            ("Pendant1",   "AREA", 350, 0.4, (0, 0, 2.4), (0, 0, 1.1),
             (1.00, 0.78, 0.55)),
            ("BackBar",    "AREA", 200, 1.0, (0, -1.2, 1.4), (0, -0.6, 1),
             (1.00, 0.85, 0.65)),
        ],
    },
    "car_night": {
        "key_kelvin": 2200, "fill_kelvin": 4000, "palette": "night_driving",
        "lights": [
            ("StreetPass", "AREA", 200, 1.5, (-2, 1, 1.8), (0, 0, 1.1),
             (1.00, 0.85, 0.62)),
            ("DashGlow",   "AREA",  50, 0.8, (0, -0.4, 0.95), (0, -0.2, 1.1),
             (0.78, 0.92, 1.00)),
        ],
    },
    "documentary": {
        "key_kelvin": 5500, "fill_kelvin": 5000, "palette": "neutral_daylight",
        "lights": [
            ("Window",     "AREA", 800, 2.5, (2, 0, 2.0), (0, 0, 1.5),
             (0.92, 0.95, 1.00)),
            ("Bounce",     "AREA", 250, 3.0, (-2, -1, 2.0), (0, 0, 1.5),
             (1.00, 0.97, 0.92)),
        ],
    },
    "natural_daylight": {
        # Strong directional sun + soft sky fill. For outdoor scenes.
        "key_kelvin": 5600, "fill_kelvin": 9000, "palette": "natural_outdoor",
        "lights": [
            ("Sun",        "SUN",  4.0, 0.5, (0, -2, 5), (0, 0, 0),
             (1.00, 0.97, 0.92)),
            ("Sky",        "AREA", 600, 8.0, (0, 0, 6), (0, 0, 0),
             (0.85, 0.92, 1.00)),
            ("Bounce",     "AREA", 200, 4.0, (0, 3, 0.5), (0, 0, 1.5),
             (1.00, 0.95, 0.85)),
        ],
    },
    "golden_hour": {
        # Low warm sun + cool sky shadow. For sunrise/sunset outdoor.
        "key_kelvin": 3000, "fill_kelvin": 8500, "palette": "warm_outdoor",
        "lights": [
            ("Sun",        "SUN",  3.5, 0.8, (-3, -1, 1.5), (0, 0, 1),
             (1.00, 0.78, 0.55)),
            ("Sky",        "AREA", 400, 8.0, (2, 1, 5), (0, 0, 1),
             (0.75, 0.85, 1.00)),
        ],
    },
    "clinical_cool": {
        # Hospital/medical lighting. Diffuse fluorescent overhead, cold.
        "key_kelvin": 4500, "fill_kelvin": 5000, "palette": "clinical",
        "lights": [
            ("Overhead1", "AREA", 700, 2.0, (-1, 1, 2.7), (-1, 1, 1),
             (0.92, 0.95, 1.00)),
            ("Overhead2", "AREA", 700, 2.0, (1, -1, 2.7), (1, -1, 1),
             (0.92, 0.95, 1.00)),
            ("Window",    "AREA", 250, 1.8, (0, 2.5, 1.6), (0, 0, 1),
             (0.85, 0.92, 1.00)),
        ],
    },
    "office_fluorescent": {
        "key_kelvin": 4200, "fill_kelvin": 4500, "palette": "office_fluorescent",
        "lights": [
            ("KeyLight",  "AREA",  800, 3.0, (0, 0, 2.8), (0, 0, 1),
             (0.92, 0.95, 1.00)),
            ("WindowLight", "AREA", 400, 2.0, (3, 0, 1.8), (0, 0, 1.4),
             (0.88, 0.92, 1.00)),
        ],
    },
}


def make_area_light(name: str, location, target=None,
                    energy: float = 200.0,
                    size: float = 1.5,
                    color=(1.0, 1.0, 1.0)):
    """Create a single AREA light. Useful for archetypes whose layout
    needs lighting that doesn't fit the world-origin assumption baked
    into the standard lighting presets — e.g. intercut_phone_2p, which
    has two walled rooms separated by 10m and needs lights INSIDE each.

    Returns the light object.
    """
    location = _transform_coordinate(location)
    target = _transform_coordinate(target)
    light_data = bpy.data.lights.new(name=name, type="AREA")
    light_data.energy = energy
    if hasattr(light_data, "size"):
        light_data.size = size
    if hasattr(light_data, "color"):
        light_data.color = tuple(color)
    obj = bpy.data.objects.new(name=name, object_data=light_data)
    obj.location = Vector(location)
    bpy.context.scene.collection.objects.link(obj)
    if target is not None:
        look_at(obj, Vector(target))
    return obj


def apply_lighting_preset(preset_name: str):
    """Build the lights for the named preset. Returns the preset dict
    so it can be embedded in template.json."""
    preset = LIGHTING_PRESETS.get(preset_name)
    if preset is None:
        print(f"  ⚠️  unknown lighting preset '{preset_name}'; using cool_naturalistic")
        preset = LIGHTING_PRESETS["cool_naturalistic"]

    for spec in preset["lights"]:
        name, type_, energy, size, loc, target, color = spec
        # AREA lights are the only type currently in any preset; use the
        # helper. If a future preset uses a different type, this branch
        # can be widened.
        if type_ == "AREA":
            make_area_light(name, loc, target=target,
                            energy=energy, size=size, color=color)
        else:
            light_data = bpy.data.lights.new(name=name, type=type_)
            light_data.energy = energy
            if hasattr(light_data, "size"):
                light_data.size = size
            if hasattr(light_data, "color"):
                light_data.color = color
            light_obj = bpy.data.objects.new(name=name, object_data=light_data)
            light_obj.location = Vector(loc)
            bpy.context.scene.collection.objects.link(light_obj)
            if target is not None:
                look_at(light_obj, Vector(target))

    return {
        "preset": preset_name,
        "key_kelvin": preset["key_kelvin"],
        "fill_kelvin": preset["fill_kelvin"],
        "palette": preset["palette"],
    }


def lighting_preset_meta(preset_name: str):
    """Return the preset's metadata dict (for embedding in template.json)
    WITHOUT building any lights. Used by archetypes that need to manage
    their own light placement but still want to record the preset's
    color/kelvin info."""
    preset = LIGHTING_PRESETS.get(preset_name) or LIGHTING_PRESETS["cool_naturalistic"]
    # Pull canonical key/fill colors from the preset's first two lights
    # (which are conventionally the key and fill).
    light_specs = preset["lights"]
    key_color = light_specs[0][6] if light_specs else (1, 1, 1)
    fill_color = (light_specs[1][6] if len(light_specs) > 1 else key_color)
    return {
        "preset": preset_name,
        "key_kelvin": preset["key_kelvin"],
        "fill_kelvin": preset["fill_kelvin"],
        "palette": preset["palette"],
        "key_color": tuple(key_color),
        "fill_color": tuple(fill_color),
    }


# ---------------------------------------------------------------------------
# Room shells
# ---------------------------------------------------------------------------

def build_room_shell(width: float, depth: float, height: float,
                     floor_color: Tuple[float, float, float, float] = (0.42, 0.40, 0.36, 1.0),
                     wall_color: Tuple[float, float, float, float] = (0.70, 0.70, 0.70, 1.0),
                     ceiling_color: Tuple[float, float, float, float] = (0.80, 0.80, 0.80, 1.0)):
    """Standard 4-wall + floor + ceiling room. Walls use backface culling
    so cameras can see in from outside. Origin at floor center.

    When ``_SKIP_ENVIRONMENT`` is True (a standing set provides geometry),
    this function becomes a no-op.
    """
    if _SKIP_ENVIRONMENT:
        print("  ⏭  Skipping room shell (standing set provides geometry)")
        return

    floor_mat   = make_mat("mat_floor",   floor_color, roughness=0.85)
    ceiling_mat = make_mat("mat_ceiling", ceiling_color, roughness=0.95)
    wall_mat    = make_mat("mat_wall",    wall_color, roughness=0.85,
                           backface_culling=True)

    make_box("Floor",   (width, depth, 0.04), (0, 0, -0.02), floor_mat)
    make_box("Ceiling", (width, depth, 0.04), (0, 0, height + 0.02), ceiling_mat)
    make_plane("Wall_North", (width, height),
               (0,  depth/2, height/2),
               (math.radians(90), 0, math.radians(180)), wall_mat)
    make_plane("Wall_South", (width, height),
               (0, -depth/2, height/2),
               (math.radians(90), 0, 0), wall_mat)
    make_plane("Wall_East",  (depth, height),
               ( width/2, 0, height/2),
               (math.radians(90), 0, math.radians(90)), wall_mat)
    make_plane("Wall_West",  (depth, height),
               (-width/2, 0, height/2),
               (math.radians(90), 0, math.radians(-90)), wall_mat)


def get_mesh_children(obj):
    meshes = []
    if obj.type == 'MESH' and obj.data:
        meshes.append(obj)
    for child in obj.children:
        meshes.extend(get_mesh_children(child))
    return meshes

def make_organic_head_turn(actor_obj, rng, min_yaw_deg=-25, max_yaw_deg=25):
    """Finds the head mesh in the actor, parents eyes/nose/mouth to it if needed,
    and applies a random deterministic local rotation to make look direction organic.

    Supports two actor types:
      - FBX models with armatures: rotates the 'head' pose bone.
      - Procedural mannequins: rotates the 'head' mesh object and reparents
        facial features to it.
    """
    if not actor_obj:
        return

    # --- Armature path (for FBX human models) ---
    for child in actor_obj.children_recursive:
        if child.type == 'ARMATURE' and child.data and child.pose:
            head_bone = child.pose.bones.get("head") or child.pose.bones.get("Head")
            if head_bone:
                # Keep MakeHuman heads in default position/tilt
                return

    # --- Mesh path (for procedural mannequins) ---
    head_obj = None
    face_features = []
    
    # 1. Traverse all children recursively to find the head and facial meshes
    for child in actor_obj.children_recursive:
        cname = child.name.lower()
        if "head" in cname and "head_top" not in cname and child.type == 'MESH':
            head_obj = child
        elif any(k in cname for k in ["eye_l", "eye_r", "nose", "mouth"]) and child.type == 'MESH':
            face_features.append(child)
            
    # 2. If head mesh is found, parent facial meshes to it so they turn with it
    if head_obj:
        for feat in face_features:
            if feat.parent != head_obj:
                old_mat = feat.matrix_world.copy()
                feat.parent = head_obj
                feat.matrix_parent_inverse = head_obj.matrix_world.inverted()
                feat.matrix_world = old_mat
                
        # 3. Apply a natural head turn yaw, pitch, and roll relative to the body
        yaw_deg = rng.uniform(min_yaw_deg, max_yaw_deg)
        pitch_deg = rng.uniform(-6.0, 4.0)   # look slightly up or down
        roll_deg = rng.uniform(-3.0, 3.0)     # head tilt side-to-side
        
        head_obj.rotation_euler[0] = math.radians(pitch_deg)
        head_obj.rotation_euler[1] = math.radians(roll_deg)
        head_obj.rotation_euler[2] = math.radians(yaw_deg)

def apply_posture_lean(actor_obj, rng, max_tilt_deg=2.5):
    """Applies a tiny random deterministic roll and pitch to break up stiff lineups."""
    if not actor_obj:
        return
    body_pitch = rng.uniform(-max_tilt_deg, max_tilt_deg)
    body_roll = rng.uniform(-max_tilt_deg, max_tilt_deg)
    actor_obj.rotation_euler[0] = math.radians(body_pitch)
    actor_obj.rotation_euler[1] = math.radians(body_roll)

def apply_identity_color(actor_obj, color_index):
    """Applies a deterministic vivid solid identity color to all body parts of the actor.
    Returns (color_name, color_rgba) tuple."""
    if not actor_obj:
        return None, None
        
    identity_colors = [
        ("red", (1.0, 0.0, 0.0, 1.0)),
        ("green", (0.0, 0.8, 0.1, 1.0)),
        ("blue", (0.0, 0.1, 0.9, 1.0)),
        ("yellow", (1.0, 1.0, 0.0, 1.0)),
        ("purple", (0.5, 0.0, 0.5, 1.0)),
        ("cyan", (0.0, 1.0, 1.0, 1.0))
    ]
    
    idx = color_index % len(identity_colors)
    color_name, base_col = identity_colors[idx]
    
    mat_name = f"IDENTITY_{color_name.upper()}"
    mat = bpy.data.materials.get(mat_name)
    if not mat:
        mat = bpy.data.materials.new(mat_name)
        mat.use_nodes = True
    mat.diffuse_color = base_col
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = base_col
        bsdf.inputs["Roughness"].default_value = 0.90
        # Subtle emission keeps identity colors readable in dim areas
        # without washing them out under warm scene lighting.
        emit_input = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
        if emit_input:
            emit_input.default_value = base_col
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = 0.3
        
    colored_any = False
    for child in get_mesh_children(actor_obj):
        cname = child.name.lower()
        if any(k in cname for k in ["eye", "mouth", "nose"]):
            continue
            
        if any(k in cname for k in ["torso", "pelvis", "head", "neck", "arm", "hand", "thigh", "shin", "foot", "shoe", "leg"]):
            if len(child.data.materials) > 0:
                child.data.materials[0] = mat
            else:
                child.data.materials.append(mat)
            colored_any = True
            
    if not colored_any:
        for child in get_mesh_children(actor_obj):
            if len(child.data.materials) > 0:
                child.data.materials[0] = mat
            else:
                child.data.materials.append(mat)
                
    return color_name, base_col

def apply_viewport_materials(actor_obj, rng, slot_index=None):
    """Dynamically applies skin and clothing materials to the actor,
    ensuring they also show up in Solid Viewport shading."""
    if slot_index is not None:
        return apply_identity_color(actor_obj, slot_index)

    # For background extras (slot_index is None), apply neutral gray
    mat_name = "IDENTITY_NEUTRAL"
    mat = bpy.data.materials.get(mat_name)
    if not mat:
        mat = bpy.data.materials.new(mat_name)
        mat.use_nodes = True
    base_col = (0.6, 0.6, 0.6, 1.0)
    mat.diffuse_color = base_col
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = base_col
        bsdf.inputs["Roughness"].default_value = 0.90

    colored_any = False
    for child in get_mesh_children(actor_obj):
        cname = child.name.lower()
        if any(k in cname for k in ["eye", "mouth", "nose"]):
            continue
        if any(k in cname for k in ["torso", "pelvis", "head", "neck", "arm", "hand", "thigh", "shin", "foot", "shoe", "leg"]):
            if len(child.data.materials) > 0:
                child.data.materials[0] = mat
            else:
                child.data.materials.append(mat)
            colored_any = True

    if not colored_any:
        for child in get_mesh_children(actor_obj):
            if len(child.data.materials) > 0:
                child.data.materials[0] = mat
            else:
                child.data.materials.append(mat)
                
    return "neutral", base_col


def register_posture_variants(actor_id: str, props_lib: str,
                              postures: list[str],
                              default_posture: str,
                              default_location: tuple,
                              default_yaw_deg: float = 0.0) -> dict:
    """Spawn one rig per posture for the given actor.

    Returns a posture_variants dict compatible with the template.json format:
    {
        "standing": {"object_name": "ACTOR_A", ...},
        "seated_at_table": {"object_name": "ACTOR_A__seated_at_table", ...}
    }

    All non-default variants are hidden at spawn time.
    """
    POSTURE_TO_ASSET_ID = {
        "standing": "character_standing",
        "seated": "character_seated",
        "seated_at_table": "character_seated_at_table",
        "seated_at_bar": "character_seated_at_bar",
        "lying": "character_lying",
        "lying_propped": "character_lying_propped"
    }

    variants = {}

    # Ensure default_posture is in postures list to be processed
    if default_posture not in postures:
        postures = [default_posture] + list(postures)

    def _is_under_standing_set(o):
        curr = o.parent
        while curr:
            if curr.name.startswith("SET_"):
                return True
            curr = curr.parent
        return False

    for posture in postures:
        asset_id = POSTURE_TO_ASSET_ID.get(posture, "character_standing")

        # Decide object name based on default posture convention
        if posture == default_posture:
            object_name = actor_id
        else:
            object_name = f"{actor_id}__{posture}"

        # Spawn rig using append_asset
        # Check if object already exists to avoid duplicate spawns in case of re-runs
        actor_obj = bpy.data.objects.get(object_name)
        if actor_obj and _is_under_standing_set(actor_obj):
            actor_obj = None

        if not actor_obj:
            actor_obj = append_asset(
                props_lib,
                asset_id,
                object_name,
                location=default_location,
                yaw_deg=default_yaw_deg
            )

        if actor_obj:
            # Stamp actor role custom property if not set
            if "actor_role" not in actor_obj:
                actor_obj["actor_role"] = actor_id

            # Initially hide all non-default variants
            is_default = (posture == default_posture)
            actor_obj.hide_render = not is_default
            actor_obj.hide_viewport = not is_default
            for child in actor_obj.children_recursive:
                child.hide_render = not is_default
                child.hide_viewport = not is_default

            variants[posture] = {
                "asset_id": asset_id,
                "object_name": object_name,
                "default_posture": default_posture
            }

    return variants


