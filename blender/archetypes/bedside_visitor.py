"""
archetypes/bedside_visitor.py
=============================

One character (PATIENT) in a bed; one character (VISITOR) seated in a
chair beside the bed. Distinct from `bedside_intimate` (Tier 2) where
both share the bed. Asymmetric: the bed-bound character has constrained
agency, the visitor has all the movement.

Layout (top-down, +Y forward):
                ┌─────────────────┐
                │ Wall_N (head)   │
                │     ┌────┐      │
                │     │PILL│      │  PATIENT
                │     │    │      │  (head propped, facing south)
                │     │BED │      │
                │     │    │      │
                │     │    │      │  CHAIR + VISITOR
                │     │    │   👤  │  (east of bed, facing west)
                │     └────┘      │
                │ NIGHTSTAND      │
                │ (with framed    │
                │  photo, lamp)   │
                │ Wall_S          │
                └─────────────────┘

We don't have a true "lying" pose, so we use character_seated_at_table
for the patient — head and shoulders propped above the bed line, which
is dramatically common (illness, vigil) anyway.
"""

import math
import bpy

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world,
    seat_actor, stand_actor,
    set_skip_environment, is_environment_skipped,
    register_posture_variants,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert_smart, add_insert, add_pov, USE_FOR, make_camera,
)


META = {
    "archetype_id": "bedside_visitor",
    "version":      "1.0.0",
    "description":  "Patient propped up in bed; visitor seated in chair "
                    "at bedside. Vigil, illness, dying, comfort, "
                    "confession, last words. Asymmetric agency: patient "
                    "is geometrically constrained, visitor has all the "
                    "movement.",
    "num_actors":   2,
    "lighting_preset": "soft_intimate",
    "room_size_m":  [5.5, 6.5, 2.8],
    "posture_variants": {
        "ACTOR_A": {
            "lying_propped": {
                "asset_id": "character_seated_at_table",
                "object_name": "ACTOR_A",
                "default_posture": "lying_propped"
            },
            "standing": {
                "asset_id": "character_standing",
                "object_name": "ACTOR_A__standing",
                "default_posture": "standing"
            }
        },
        "ACTOR_B": {
            "seated": {
                "asset_id": "character_seated",
                "object_name": "ACTOR_B",
                "default_posture": "seated"
            },
            "standing": {
                "asset_id": "character_standing",
                "object_name": "ACTOR_B__standing",
                "default_posture": "standing"
            }
        }
    }
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "bedside_vigil_2p",
    "num_actors": 2,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "lying_propped",
            "zone_tags": ["single_lying", "lying_propped", "at_bedside", "in_bed"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "single_standing", "at_bedside"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": ["table_surface", "nightstand_surface"],
}

# Bed positioned with head against north wall
BED_CENTER_Y     =  0.50
BED_HEAD_Y       =  1.65    # north end (pillow)
BED_FOOT_Y       = -0.65    # south end
PATIENT_HEAD_Y   =  1.40    # patient's head/eye, slightly south of pillow

# Hospital bed mattress surface estimated at ~0.55m above the floor.
# character_seated_at_table has hips ~0.45m above its origin, so to put
# the patient's hips ON the mattress we lift the actor by:
#   PATIENT_LIFT_Z = HOSPITAL_BED_MATTRESS_Z - 0.45 = 0.10
# (Original code placed patient at z=0.50 — origin at the bed surface,
# leaving hips floating ~45cm above the mattress; same bug as bar/car.)
HOSPITAL_BED_MATTRESS_Z = 0.55       # estimated mattress surface Z
CHAR_SEATED_HIP_OFFSET  = 0.45
PATIENT_LIFT_Z = HOSPITAL_BED_MATTRESS_Z - CHAR_SEATED_HIP_OFFSET    # = 0.10
PATIENT_EYE_Z  = PATIENT_LIFT_Z + 1.38  # world eye Z when propped (= 1.48)
VISITOR_X        =  1.05    # east of bed
VISITOR_Y        =  0.30
VISITOR_EYE_Z    =  1.30    # seated visitor


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — soft palette
    build_room_shell(rw, rd, rh,
                     floor_color=(0.55, 0.50, 0.45, 1.0),
                     wall_color=(0.85, 0.82, 0.78, 1.0),
                     ceiling_color=(0.92, 0.91, 0.89, 1.0))

    # 2. Lighting — single-source soft (bedside lamp + ambient)
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Hospital bed (or domestic bed_queen — choose hospital for medical
    # variant; can be swapped at template-tune time)
    bed = append_asset(props_lib, "hospital_bed", "BED_01",
                       (0, BED_CENTER_Y, 0), yaw_deg=0)
    if bed is None:
        bed = make_proxy("BED_01", (1.0, 2.1, 0.50),
                         (0, BED_CENTER_Y, 0.25))
    fixed.append({"id": "BED_01", "asset_id": "hospital_bed",
                  "location": [0, BED_CENTER_Y, 0]})

    # Visitor chair beside bed — faces west toward the bed (yaw=90).
    # Asset's +Y forward at yaw=0; rotating 90° CCW orients forward to
    # -X (west), which is the bed direction from VISITOR_X=1.05.
    chair = append_asset(props_lib, "dining_chair", "CHAIR_VIS",
                         (VISITOR_X + 0.10, VISITOR_Y, 0), yaw_deg=90)
    if chair is None:
        chair = make_proxy("CHAIR_VIS", (0.45, 0.45, 0.95),
                           (VISITOR_X + 0.10, VISITOR_Y, 0.475))
    fixed.append({"id": "CHAIR_VIS", "asset_id": "dining_chair",
                  "location": [VISITOR_X + 0.10, VISITOR_Y, 0],
                  "yaw_deg": 90})

    # Nightstand near bedside on visitor's side
    nightstand = append_asset(props_lib, "nightstand", "NIGHTSTAND_01",
                              (VISITOR_X + 0.30, BED_HEAD_Y - 0.10, 0))
    if nightstand is not None:
        fixed.append({"id": "NIGHTSTAND_01", "asset_id": "nightstand",
                      "location": [VISITOR_X + 0.30, BED_HEAD_Y - 0.10, 0]})

    # Bedside lamp on nightstand — practical light source
    lamp = append_asset(props_lib, "table_lamp", "BEDSIDE_LAMP",
                        (VISITOR_X + 0.30, BED_HEAD_Y - 0.10, 0.55))
    if lamp is not None:
        fixed.append({"id": "BEDSIDE_LAMP", "asset_id": "table_lamp",
                      "location": [VISITOR_X + 0.30, BED_HEAD_Y - 0.10, 0.55]})

    # IV stand for medical setting (skip for domestic variant)
    iv = append_asset(props_lib, "iv_stand", "IV_STAND",
                      (-0.85, BED_HEAD_Y - 0.30, 0))
    if iv is not None:
        fixed.append({"id": "IV_STAND", "asset_id": "iv_stand",
                      "location": [-0.85, BED_HEAD_Y - 0.30, 0]})

    # 4. Actors
    actors = []

    # Patient — propped up at bed head. character_seated_at_table has
    # the right propped angle. Patient faces south (toward foot, where
    # the visitor is).
    a_variants = register_posture_variants(
        "ACTOR_A", props_lib,
        ["lying_propped", "standing"],
        "lying_propped",
        (0, PATIENT_HEAD_Y - 0.10, PATIENT_LIFT_Z),
        180.0
    )
    actor_a = bpy.data.objects.get("ACTOR_A")
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.8, 0.7),
                             (0, PATIENT_HEAD_Y - 0.10,
                              PATIENT_LIFT_Z + 0.45))
    actor_a_standing = bpy.data.objects.get("ACTOR_A__standing")
    if actor_a_standing is None:
        actor_a_standing = make_proxy("ACTOR_A__standing", (0.5, 0.5, 1.8),
                                      (0, PATIENT_HEAD_Y - 0.10, PATIENT_LIFT_Z + 0.9))
        actor_a_standing.hide_render = True
        actor_a_standing.hide_viewport = True

    # Patient placement is custom (lying propped on bed, not on a chair).
    # Use stand_actor with location=None (preserves the current Z) just
    # to set yaw to face visitor and build the data dict.
    a_data = stand_actor(actor_a, location=None,
                         face_target=None,
                         posture="lying_propped")
    
    a_standing_data = stand_actor(actor_a_standing, location=(0, PATIENT_HEAD_Y - 0.10, PATIENT_LIFT_Z),
                                  face_target=(VISITOR_X, VISITOR_Y),
                                  posture="standing")

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated_at_table",
                   "default_position": "in_bed", "role_hint": "patient",
                   "required": True, "posture": "lying_propped"})

    # Visitor — seated next to the bed, standing variant available.
    b_variants = register_posture_variants(
        "ACTOR_B", props_lib,
        ["seated", "standing"],
        "seated",
        (VISITOR_X, VISITOR_Y, 0),
        90.0
    )
    actor_b = bpy.data.objects.get("ACTOR_B")
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.5),
                             (VISITOR_X, VISITOR_Y, 0.75))
    actor_b_standing = bpy.data.objects.get("ACTOR_B__standing")
    if actor_b_standing is None:
        actor_b_standing = make_proxy("ACTOR_B__standing", (0.5, 0.5, 1.8),
                                      (VISITOR_X, VISITOR_Y, 0.9))
        actor_b_standing.hide_render = True
        actor_b_standing.hide_viewport = True

    b_seated_data = seat_actor(actor_b, chair,
                               face_target=actor_a, posture="seated")
    b_data = stand_actor(actor_b_standing, location=(VISITOR_X, VISITOR_Y, 0),
                         face_target=actor_a, posture="standing")

    actors.append({"id": "ACTOR_B", "asset_id": "character_standing",
                   "default_position": "bedside_chair",
                   "role_hint": "visitor", "required": True,
                   "posture": "standing"})

    # 5. Hero prop — framed photo on nightstand (memory, family, the past)
    hero_props = []

    # Determine nightstand surface Z
    prop_z = 0.78
    align_obj = None
    if zone_assignments:
        import bpy as _bpy
        from mathutils import Vector
        align_obj = _bpy.data.objects.get("TEMP_ALIGN_bedside_visitor")
        
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("cabinet_") or sn.startswith("nightstand_") or sn.startswith("table_") or sn.startswith("desk_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                if align_obj:
                    # Transform local coordinate (VISITOR_X + 0.30, BED_HEAD_Y - 0.10, 0.0) relative to default midpoint (0.525, 0.8, 0.05)
                    local_vec = Vector(((VISITOR_X + 0.30) - 0.525, (BED_HEAD_Y - 0.10) - 0.8, -0.05))
                    world_target = align_obj.matrix_world @ local_vec
                    dist = ((wt.x - world_target.x)**2 + (wt.y - world_target.y)**2) ** 0.5
                else:
                    dist = ((wt.x - (VISITOR_X + 0.30))**2 + (wt.y - (BED_HEAD_Y - 0.10))**2) ** 0.5
                
                if dist < best_dist:
                    best_dist = dist
                    best_snap = obj
        if best_snap is not None:
            snap_base = best_snap.name.rsplit("_C", 1)[0]
            snap_base = snap_base.replace("__snap_", "__")
            top_name = snap_base + "_top"
            top_obj = _bpy.data.objects.get(top_name)
            if top_obj is not None and top_obj.type == 'MESH':
                surface_z = top_obj.matrix_world.translation.z + top_obj.dimensions.z / 2
                prop_z = surface_z + 0.005
                print(f"  📏 Nightstand surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    _PROP_OFFSETS = [
        (VISITOR_X + 0.30, BED_HEAD_Y - 0.10),  # HERO_PROP_1
        (VISITOR_X + 0.20, BED_HEAD_Y - 0.25),  # HERO_PROP_2
    ]
    _PROP_DEFAULTS = [
        ("framed_photo", "small_upright_object"),
        ("coffee_mug",   "vessel"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        
        # Transform local coordinates to world space if align_obj is present
        if align_obj:
            from mathutils import Vector
            # Subtract default midpoint
            local_vec = Vector((dx - 0.525, dy - 0.8, prop_z - 0.05))
            world_pos = align_obj.matrix_world @ local_vec
            px, py, pz = world_pos.x, world_pos.y, world_pos.z
            yaw_deg = math.degrees(align_obj.rotation_euler.z)
        else:
            px, py, pz = dx, dy, prop_z
            yaw_deg = 0.0

        hero = append_asset(props_lib, default_asset, slot_id,
                             (px, py, pz), yaw_deg=yaw_deg)
        if hero is None:
            if category == "small_upright_object":
                hero = make_proxy(slot_id, (0.20, 0.04, 0.25),
                                   (px, py, pz + 0.125), yaw_deg=yaw_deg)
            else:
                hero = make_proxy(slot_id, (0.07, 0.07, 0.18),
                                   (px, py, pz + 0.09), yaw_deg=yaw_deg)
        hero_props.append({"id": slot_id,
                           "asset_id": default_asset,
                           "default_asset": default_asset,
                           "surface": "NIGHTSTAND_01.surface",
                           "category": category,
                           "required": False})

    # 6. Cameras
    cameras = []
    patient_eye  = (0, PATIENT_HEAD_Y - 0.10, PATIENT_EYE_Z)
    visitor_eye  = (VISITOR_X, VISITOR_Y, VISITOR_EYE_Z)

    # POV cameras need to sit at the actor's ACTUAL eye position, not
    # the constants used for camera targeting (which only need to be
    # roughly right — a target's height tolerates a few cm of error).
    # The visitor was placed at z=0 with character_seated, so the actual
    # eye is somewhere around z=1.10 — using VISITOR_EYE_Z=1.30 puts the
    # POV camera 20cm above the head, which combined with a 35mm lens
    # contributes to the "wide / distorted" feel.
    pov_visitor_loc = visitor_eye
    pov_patient_loc = patient_eye
    if not actor_b.get("is_proxy"):
        eye_b_world = snap_world(actor_b, "eye")
        if eye_b_world is not None:
            pov_visitor_loc = (eye_b_world.x, eye_b_world.y, eye_b_world.z)
    if not actor_a.get("is_proxy"):
        eye_a_world = snap_world(actor_a, "eye")
        if eye_a_world is not None:
            pov_patient_loc = (eye_a_world.x, eye_a_world.y, eye_a_world.z)

    # Master — from foot of bed corner, wide
    add_master_smart(a_data, b_data, offset_x=2.2, offset_y=BED_FOOT_Y - 0.5, z=1.9, target_x=0.3, target_y=BED_CENTER_Y, target_z=1.0, name="CAM_master",
               lens_mm=28.0,
               cameras_out=cameras)

    # Two-shot from foot of bed — both characters visible
    add_two_shot_smart(a_data, b_data, offset_x=0.4, offset_y=BED_FOOT_Y - 1.0, z=VISITOR_EYE_Z + 0.10, target_x=0.3, target_y=BED_CENTER_Y, target_z=VISITOR_EYE_Z - 0.10, name="CAM_2shot_over_bed",
                 lens_mm=35.0,
                 cameras_out=cameras)

    # MCU pair
    add_mcu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        # MCU of patient (A): camera near visitor side, looking back at patient
        a_dirty_pos=(VISITOR_X + 0.20, VISITOR_Y - 0.30, VISITOR_EYE_Z),
        a_dirty_target=patient_eye,
        a_clean_pos=(VISITOR_X + 0.50, VISITOR_Y - 0.30, VISITOR_EYE_Z),
        a_clean_target=patient_eye,
        # MCU of visitor (B): from west (over bed), looking east
        # Slightly low — visitor is taller than patient
        b_dirty_pos=(-0.60, VISITOR_Y, VISITOR_EYE_Z - 0.10),
        b_dirty_target=visitor_eye,
        b_clean_pos=(-0.85, VISITOR_Y, VISITOR_EYE_Z - 0.05),
        b_clean_target=visitor_eye,
        lens_mm=50.0,
        cameras_out=cameras,
    )

    # CU pair
    add_cu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        a_pos=(VISITOR_X - 0.10, VISITOR_Y - 0.30, PATIENT_EYE_Z),
        a_target=patient_eye,
        b_pos=(0, VISITOR_Y, VISITOR_EYE_Z),
        b_target=visitor_eye,
        lens_mm=85.0,
        cameras_out=cameras,
    )

    # OTS pair — bedside geometry is asymmetric: visitor faces WEST
    # toward patient (so visitor's "behind" is east); patient faces
    # SOUTH propped up against bed-head (so patient's "behind" is north,
    # but the bed is there, so we approach from the east side of the
    # bed instead). Each side uses its own SHOULDER_DROP-adjusted height
    # because patient and visitor sit at different heights.
    SHOULDER_DROP = 0.18
    add_ots_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        # Over visitor (B)'s shoulder, looking at patient (A).
        # Camera east of visitor (behind), slightly north (toward
        # patient), at visitor's shoulder height.
        a_over_b_pos=(VISITOR_X + 0.45, VISITOR_Y + 0.20,
                      VISITOR_EYE_Z - SHOULDER_DROP),
        a_over_b_target=(0, PATIENT_HEAD_Y - 0.10,
                         PATIENT_EYE_Z - 0.05),
        # Over patient (A)'s left shoulder, looking at visitor (B).
        # Camera at east side of bed near patient's head, at patient's
        # shoulder height, looking south-east toward visitor.
        b_over_a_pos=(0.40, PATIENT_HEAD_Y + 0.10,
                      PATIENT_EYE_Z - SHOULDER_DROP),
        b_over_a_target=(VISITOR_X, VISITOR_Y, VISITOR_EYE_Z - 0.05),
        lens_mm=50.0,
        cameras_out=cameras,
    )

    # POV cameras — encode the asymmetric geometry into cinematography.
    # Lens is 50mm, not 35mm: 50mm gives natural-vision perspective,
    # while 35mm has 55° horizontal FOV (wider than the human eye) and
    # creates a perceptible "wide-angle / fisheye-feeling" look that
    # reads as distortion. 50mm is the standard POV lens choice.
    # Patient's POV: looking up at visitor (visitor seems large, looming care)
    add_pov(
        "CAM_pov_patient",
        subject_id="ACTOR_A",
        location=pov_patient_loc,
        target=pov_visitor_loc,
        lens_mm=50.0,
        cameras_out=cameras,
    )
    # Visitor's POV: looking down at patient (vulnerability, smallness)
    add_pov(
        "CAM_pov_visitor",
        subject_id="ACTOR_B",
        location=pov_visitor_loc,
        target=pov_patient_loc,
        lens_mm=50.0,
        cameras_out=cameras,
    )

    # INSERT — hands held (or framed photo)
    add_insert_smart(a_data, b_data, offset_x=0.45, offset_y=PATIENT_HEAD_Y - 0.45, z=1.05, target_x=0.45, target_y=PATIENT_HEAD_Y - 0.55, target_z=0.85, name="CAM_insert_hands",
               lens_mm=85.0,
               cameras_out=cameras)
    add_insert_smart(a_data, b_data, offset_x=VISITOR_X + 0.30, offset_y=BED_HEAD_Y + 0.20, z=prop_z + 0.35, target_x=VISITOR_X + 0.30, target_y=BED_HEAD_Y - 0.10, target_z=prop_z, name="CAM_insert_hero_1",
               lens_mm=85.0,
               cameras_out=cameras)
    add_insert_smart(a_data, b_data, offset_x=VISITOR_X + 0.20, offset_y=BED_HEAD_Y + 0.20, z=prop_z + 0.35, target_x=VISITOR_X + 0.20, target_y=BED_HEAD_Y - 0.25, target_z=prop_z, name="CAM_insert_hero_2",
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
            "hero_props":  hero_props,
            "fixed_props": fixed,
        },
        "cameras":  cameras,
        "lighting": lighting,
        "blocking_pattern": BLOCKING_PATTERN,
    }
