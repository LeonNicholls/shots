"""
archetypes/graveyard_funeral_2p.py
==================================

Two characters standing graveside, headstone or grave as the focus point.
A specific subset of outdoor monologue but with the stone as a hero prop
and specific blocking conventions (looking down at grave, then at each other).

Layout (top-down):
      (Headstone faces +Y)
      ┌──────────┐
      │HEADSTONE │  (origin 0,0)
      └──────────┘
      [ GRAVE ]
      [ MOUND ]
      [       ]
                        
   ACTOR_A        ACTOR_B
  (-X side)      (+X side)
  looking at     looking at
  grave          grave
"""

import math
from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world,
    seat_actor, stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair_smart, add_cu_pair_smart,
    add_ots_pair_smart, add_monologue_camera, add_insert_smart, add_insert, USE_FOR,
    make_camera,
)

META = {
    "archetype_id": "graveyard_funeral_2p",
    "version":      "1.0.0",
    "description":  "Two characters standing graveside looking down at a grave, "
                    "then occasionally at each other.",
    "num_actors":   2,
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [20.0, 20.0, 10.0],
}



# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_standing_2p",
    "num_actors": 2,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "standing",
            "zone_tags": ["single_standing"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Outer environment
    build_room_shell(rw, rd, rh,
                     floor_color=(0.15, 0.20, 0.15, 1.0), # grassy/muddy green
                     wall_color=(0.5, 0.5, 0.55, 1.0))

    # 2. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []
    # Headstone at origin, facing +Y
    headstone = append_asset(props_lib, "headstone", "HERO_PROP_01", (0, 0, 0))
    if headstone is None:
        headstone = make_proxy("HERO_PROP_01", (0.7, 0.15, 0.9), (0, 0, 0.45))
    fixed.append({"id": "HERO_PROP_01", "asset_id": "headstone", "location": [0, 0, 0]})

    # Add a tree for background dressing
    tree = append_asset(props_lib, "tree", "TREE_01", (-4.0, -2.0, 0))
    if tree is None:
        tree = make_proxy("TREE_01", (1.0, 1.0, 3.0), (-4.0, -2.0, 1.5))
    fixed.append({"id": "TREE_01", "asset_id": "tree", "location": [-4.0, -2.0, 0]})

    # Query snaps
    grave_center = snap_world(headstone, "grave_center") or Vector((0, 1.1, 0))
    inscription = snap_world(headstone, "inscription") or Vector((0, 0.075, 0.6))

    # 4. Actors
    actors = []
    
    # Stand actors at the foot of the grave, angled slightly towards it.
    # Actor A on the left (-X)
    pos_a = Vector((-0.8, grave_center.y + 1.2, 0))
    actor_a = append_asset(props_lib, "character_standing", "ACTOR_A", (pos_a.x, pos_a.y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.7), (pos_a.x, pos_a.y, 0.85))
    
    # Actor B on the right (+X)
    pos_b = Vector((0.8, grave_center.y + 1.2, 0))
    actor_b = append_asset(props_lib, "character_standing", "ACTOR_B", (pos_b.x, pos_b.y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.7), (pos_b.x, pos_b.y, 0.85))

    # Actors face the grave center
    a_data = stand_actor(actor_a, (pos_a.x, pos_a.y), face_target=grave_center)
    b_data = stand_actor(actor_b, (pos_b.x, pos_b.y), face_target=grave_center)

    # Custom pose: look down at the grave
    for act, data in [(actor_a, a_data), (actor_b, b_data)]:
        arm = next((o for o in act.children_recursive if o.type == 'ARMATURE'), None)
        if arm:
            neck = arm.pose.bones.get("mixamorig:Neck")
            if neck:
                neck.rotation_mode = 'XYZ'
                neck.rotation_euler.x = math.radians(20) # Look down
            
    # Force a world update so the eye snap position is correct for camera targeting
    try:
        import bpy
        bpy.context.view_layer.update()
        from archetype_helpers import snap_world as _sw
        a_data["eye"] = _sw(actor_a, "eye") or a_data["eye"]
        a_data["shoulder"] = _sw(actor_a, "shoulder") or a_data["shoulder"]
        b_data["eye"] = _sw(actor_b, "eye") or b_data["eye"]
        b_data["shoulder"] = _sw(actor_b, "shoulder") or b_data["shoulder"]
    except (RuntimeError, AttributeError):
        pass

    actors.append({"id": "ACTOR_A", "asset_id": "character_standing",
                   "default_position": "graveside_left", "role_hint": "mourner",
                   "required": True, "posture": "standing"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_standing",
                   "default_position": "graveside_right", "role_hint": "mourner",
                   "required": True, "posture": "standing"})

    # 5. Cameras
    cameras = []
    eye_a = a_data["eye"]
    eye_b = b_data["eye"]
    
    # 5a. Master & 2-Shot
    # Wide Master from behind the headstone, looking over it at the mourners
    add_master_smart(a_data, b_data, offset_x=0, offset_y=-2.5, z=1.2, target_x=0, target_y=pos_a.y, target_z=1.0, name="CAM_master", lens_mm=24.0, cameras_out=cameras)
    
    # Low angle 2-shot from the foot of the grave, looking back at the headstone and actors
    add_two_shot_smart(a_data, b_data, offset_x=0, offset_y=pos_a.y + 2.0, z=0.8, target_x=0, target_y=0, target_z=0.5, name="CAM_2shot_low", # Look at headstone base
                 lens_mm=35.0, cameras_out=cameras)

    # 5b. Smart Pairs (MCU, CU, OTS)
    # The smart helper places MCUs and CUs directly in front of the actors based on their facing direction.
    # Since they face the grave, cameras will be positioned over the grave looking back.
    # Because they are looking down (neck bent), their eyes are physically lower relative to the top
    # of their heads. We must reduce the aim_drop (aim higher) so we don't chop off their heads.
    add_mcu_pair_smart(a_data, b_data, distance_m=1.8, aim_drop=0.05, cameras_out=cameras)
    add_cu_pair_smart(a_data, b_data, distance_m=1.0, aim_drop=0.0, cameras_out=cameras)

    # OTS pair
    # When they talk to each other, they would turn their heads. The smart helper relies on the eyeline
    # between their default standing positions. Because they are angled inward, the eyeline works fine.
    add_ots_pair_smart(a_data, b_data, behind_m=0.5, lateral_m=0.40, cameras_out=cameras)

    # 5c. Specialty Insert Shot
    # Close up on the headstone inscription from the perspective of an actor
    add_insert("CAM_insert_headstone", 
               location=(0, grave_center.y, 1.5), 
               target=inscription, 
               lens_mm=85.0, 
               cameras_out=cameras)


    set_skip_environment(False)
    # Clean up the environment flag

    return {
        "archetype_id": META["archetype_id"],
        "version":      META["version"],
        "description":  META["description"],
        "room":         {"size_m": META["room_size_m"]},
        "slots": {
            "actors":      actors,
            "hero_props":  [],
            "fixed_props": fixed,
        },
        "cameras":  cameras,
        "lighting": lighting,
        "blocking_pattern": BLOCKING_PATTERN,
    }
