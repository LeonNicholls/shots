"""
archetypes/hospital_room_3p.py
===============================

Three-character medical scene: patient (in bed), visitor (seated bedside),
clinician (standing). Specific medical staging — bed positioned for
clinician access, visitor at bedside-on-non-clinical-side, IV stand,
medical equipment.

Layout (top-down, +Y north):

    ┌─────────────────────────┐
    │  Wall_N (north — head)  │
    │                         │
    │  IV   ┌─PATIENT─┐  VIS  │     <- patient propped up at head of bed
    │       │   bed   │       │
    │       │         │       │
    │       └─────────┘       │
    │      CLINICIAN           │     <- clinician at foot of bed,
    │   (standing, foot)       │        often facing patient/family
    │                         │
    └─────────────────────────┘

Suited for: diagnosis scenes, end-of-life consultations, recovery
moments, family-receives-news beats, ethical dilemmas, the "doctor
explains" framing where the camera favors the patient/family reaction.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world, place_seated_on_furniture,
    seat_actor, stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert_smart, add_insert, USE_FOR, make_camera,
)


META = {
    "archetype_id": "hospital_room_3p",
    "version":      "1.0.0",
    "description":  "Three characters in a hospital room: patient (bed), "
                    "visitor (bedside chair), clinician (standing, foot of "
                    "bed). Suited for diagnosis, end-of-life consultations, "
                    "delivery-of-news scenes.",
    "num_actors":   3,
    "lighting_preset": "clinical_cool",
    "room_size_m":  [4.5, 5.5, 2.7],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_seated_3p",
    "num_actors": 3,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "at_bedside", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
        {
            "slot_id": "ACTOR_A",
            "posture": "standing",
            "zone_tags": ["single_standing", "at_bedside"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_C",
            "posture": "standing",
            "zone_tags": ["single_standing", "at_bedside"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": ["table_surface"],
}

# --- Geometry constants ---
BED_CENTER_Y     =  0.50
BED_HEAD_Y       =  1.65
BED_FOOT_Y       = -0.65
PATIENT_HEAD_Y   =  1.40
HOSPITAL_BED_MATTRESS_Z = 0.55
CHAR_SEATED_HIP_OFFSET  = 0.45
PATIENT_LIFT_Z   = HOSPITAL_BED_MATTRESS_Z - CHAR_SEATED_HIP_OFFSET
PATIENT_EYE_Z    = PATIENT_LIFT_Z + 1.38   # propped sitting

VISITOR_X        =  1.05
VISITOR_Y        =  0.40
VISITOR_EYE_Z    =  1.30   # FALLBACK; queried

CLINICIAN_X      =  0.10
CLINICIAN_Y      = -0.95
CLINICIAN_EYE_Z  =  1.65   # FALLBACK; standing


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — clinical pale palette
    build_room_shell(rw, rd, rh,
                     floor_color=(0.55, 0.50, 0.45, 1.0),
                     wall_color=(0.85, 0.86, 0.84, 1.0),
                     ceiling_color=(0.92, 0.92, 0.92, 1.0))

    # 2. Lighting — cool clinical
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Hospital bed at center, head against north wall.
    # Asset convention: headboard at local -Y. yaw_deg=180 rotates the
    # bed so the headboard ends up at world +Y (north), matching this
    # archetype's BED_HEAD_Y / PATIENT_HEAD_Y constants. With yaw=0 the
    # patient was being placed at the FOOT end of the bed (no headboard
    # behind them).
    bed = append_asset(props_lib, "hospital_bed", "BED_01",
                       (0, BED_CENTER_Y, 0), yaw_deg=180)
    if bed is None:
        bed = make_proxy("BED_01", (1.0, 2.3, 0.55),
                         (0, BED_CENTER_Y, 0.275))
    fixed.append({"id": "BED_01", "asset_id": "hospital_bed",
                  "location": [0, BED_CENTER_Y, 0], "yaw_deg": 180})

    # IV stand on west side near the head of bed (drip line reaches
    # the patient's arm). Pulled tight to the bed-edge.
    iv = append_asset(props_lib, "iv_stand", "IV_STAND",
                      (-0.75, BED_HEAD_Y - 0.30, 0))
    if iv is not None:
        fixed.append({"id": "IV_STAND", "asset_id": "iv_stand",
                      "location": [-0.75, BED_HEAD_Y - 0.30, 0]})

    # Heart monitor / equipment cart — pushed against the west wall
    # (rw=4.5, west wall at x=-2.25) and parked north next to the IV
    # stand. The two pieces of clinical hardware now read as a coherent
    # equipment cluster on the patient's right side.
    monitor_cart = append_asset(props_lib, "medical_monitor", "MONITOR_01",
                                 (-1.85, BED_HEAD_Y - 0.10, 0))
    if monitor_cart is not None:
        fixed.append({"id": "MONITOR_01", "asset_id": "medical_monitor",
                      "location": [-1.85, BED_HEAD_Y - 0.10, 0]})

    # Visitor chair beside bed (east side). Faces west toward bed (yaw=90).
    chair = append_asset(props_lib, "dining_chair", "CHAIR_VIS",
                         (VISITOR_X + 0.10, VISITOR_Y, 0), yaw_deg=90)
    if chair is None:
        chair = make_proxy("CHAIR_VIS", (0.45, 0.45, 0.95),
                           (VISITOR_X + 0.10, VISITOR_Y, 0.475))
    fixed.append({"id": "CHAIR_VIS", "asset_id": "dining_chair",
                  "location": [VISITOR_X + 0.10, VISITOR_Y, 0],
                  "yaw_deg": 90})

    # Overbed table — placed at the FOOT of the bed, just in front of
    # actor C (the clinician). Reads as a chart-writing surface for the
    # clinician's use. Asset convention: tray extends in local +Y from
    # the post. yaw=0 keeps that orientation, so the post sits south of
    # the bed (just outside the foot edge) and the tray reaches NORTH
    # over the foot-section of the mattress.
    #
    # Position (0, -0.65, 0): bed frame south edge is at world y=-0.55,
    # so the post sits 10cm south of the bed. Foot-base wheels end at
    # y=-0.90, leaving a 5cm gap before the clinician's footprint at
    # y=-0.95.
    overbed_table = append_asset(props_lib, "overbed_table", "OVERBED",
                                  (0, -0.65, 0),
                                  yaw_deg=0)
    if overbed_table is not None:
        fixed.append({"id": "OVERBED", "asset_id": "overbed_table",
                      "location": [0, -0.65, 0],
                      "yaw_deg": 0})

    # 4. Actors
    actors = []

    # ACTOR_A — patient, propped up at bed head, facing south toward foot.
    actor_a = append_asset(props_lib, "character_seated_at_table",
                           "ACTOR_A",
                           (0, PATIENT_HEAD_Y - 0.10, PATIENT_LIFT_Z))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.8, 0.7),
                             (0, PATIENT_HEAD_Y - 0.10,
                              PATIENT_LIFT_Z + 0.45))
    # Patient placement is custom (lying propped on bed). Use stand_actor
    # with location=None to preserve the explicit Z while just setting
    # yaw to face the foot of bed (where clinician is).
    a_data = stand_actor(actor_a, location=None,
                         face_target=(CLINICIAN_X, CLINICIAN_Y),
                         posture="lying_propped")
    actors.append({"id": "ACTOR_A", "asset_id": "character_seated_at_table",
                   "default_position": "in_bed", "role_hint": "patient",
                   "required": True, "posture": "lying_propped"})

    # ACTOR_B — visitor, seated in chair, facing patient.
    actor_b = append_asset(props_lib, "character_seated", "ACTOR_B",
                           (VISITOR_X, VISITOR_Y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.4),
                             (VISITOR_X, VISITOR_Y, 0.7))
    b_data = seat_actor(actor_b, chair, face_target=actor_a,
                        posture="seated")
    actors.append({"id": "ACTOR_B", "asset_id": "character_seated",
                   "default_position": "bedside_chair",
                   "role_hint": "visitor",
                   "required": True, "posture": "seated"})

    # ACTOR_C — clinician, standing at foot of bed, facing the patient.
    actor_c = append_asset(props_lib, "character_standing", "ACTOR_C",
                           (CLINICIAN_X, CLINICIAN_Y, 0))
    if actor_c is None:
        actor_c = make_proxy("ACTOR_C", (0.5, 0.5, 1.8),
                             (CLINICIAN_X, CLINICIAN_Y, 0.9))
    c_data = stand_actor(actor_c,
                         location=(CLINICIAN_X, CLINICIAN_Y, 0),
                         face_target=actor_a, posture="standing")
    actors.append({"id": "ACTOR_C", "asset_id": "character_standing",
                   "default_position": "foot_of_bed",
                   "role_hint": "clinician",
                   "required": True, "posture": "standing"})

    # 5. Hero props — clinician's clipboard (held) + overbed table props (set-aware Z)
    hero_props = []

    # Determine overbed table surface Z
    prop_z = 0.80  # fallback overbed table surface height
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("cabinet_") or sn.startswith("tray_") or sn.startswith("table_") or sn.startswith("desk_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                dist = ((wt.x - 0.0)**2 + (wt.y - (-0.65))**2) ** 0.5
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
                print(f"  📏 Overbed table surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    # HERO_PROP_1 is held by clinician (height 1.05)
    chart = append_asset(props_lib, "clipboard", "HERO_PROP_1",
                         (CLINICIAN_X - 0.10, CLINICIAN_Y + 0.25, 1.05))
    if chart is None:
        chart = make_proxy("HERO_PROP_1", (0.25, 0.30, 0.02),
                           (CLINICIAN_X - 0.10, CLINICIAN_Y + 0.25, 1.05))
    hero_props.append({"id": "HERO_PROP_1",
                       "asset_id": "clipboard",
                       "default_asset": "clipboard",
                       "surface": None,
                       "category": "small_held_object",
                       "required": False})

    # HERO_PROP_2 on overbed table (vessel)
    mug = append_asset(props_lib, "coffee_mug", "HERO_PROP_2",
                       (-0.20, -0.60, prop_z))
    if mug is None:
        mug = make_proxy("HERO_PROP_2", (0.07, 0.07, 0.18),
                         (-0.20, -0.60, prop_z + 0.09))
    hero_props.append({"id": "HERO_PROP_2",
                       "asset_id": "coffee_mug",
                       "default_asset": "coffee_mug",
                       "surface": "OVERBED.surface",
                       "category": "vessel",
                       "required": False})

    # HERO_PROP_3 on overbed table (flat object)
    book = append_asset(props_lib, "book", "HERO_PROP_3",
                        (0.20, -0.60, prop_z))
    if book is None:
        book = make_proxy("HERO_PROP_3", (0.20, 0.28, 0.04),
                          (0.20, -0.60, prop_z + 0.02))
    hero_props.append({"id": "HERO_PROP_3",
                       "asset_id": "book",
                       "default_asset": "book",
                       "surface": "OVERBED.surface",
                       "category": "flat_object",
                       "required": False})

    # 6. Cameras
    cameras = []

    eye_b_z = b_data["eye"].z
    eye_c_z = c_data["eye"].z

    patient_eye  = (a_data["eye"].x, a_data["eye"].y, a_data["eye"].z)
    visitor_eye  = (b_data["eye"].x, b_data["eye"].y, eye_b_z)
    clinician_eye = (c_data["eye"].x, c_data["eye"].y, eye_c_z)
    EYE_Z_AVG = 1.55

    # Master — high corner, all three actors visible
    add_master_smart(a_data, b_data, offset_x=2.0, offset_y=BED_FOOT_Y - 1.5, z=EYE_Z_AVG, target_x=0, target_y=BED_CENTER_Y, target_z=1.10, name="CAM_master",
               lens_mm=24.0,
               cameras_out=cameras)

    # 2-shot patient + visitor (intimate — without clinician).
    # Camera south, looking north past visitor toward patient.
    cam_pv = make_camera(
        "CAM_2shot_pv",
        location=(VISITOR_X + 0.50, BED_FOOT_Y, 1.35),
        target=(0, BED_CENTER_Y + 0.5, 1.30),
        lens_mm=50.0, shot_type="MS",
        use_for=["dialogue_exchange", "intimate"],
        hide=["ACTOR_C:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_pv.name, "type": "MS",
                    "use_for": ["dialogue_exchange", "intimate"],
                    "hide": ["ACTOR_C:render+shadow"], "clean": True,
                    "lens_mm": cam_pv.data.lens})

    # 2-shot patient + clinician (clinical — without visitor).
    # Camera east, looking west past clinician toward patient.
    cam_pc = make_camera(
        "CAM_2shot_pc",
        location=(1.5, BED_CENTER_Y - 0.5, 1.55),
        target=(0, BED_CENTER_Y + 0.3, 1.30),
        lens_mm=50.0, shot_type="MS",
        use_for=["dialogue_exchange", "confrontation"],
        hide=["ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_pc.name, "type": "MS",
                    "use_for": ["dialogue_exchange", "confrontation"],
                    "hide": ["ACTOR_B:render+shadow"], "clean": True,
                    "lens_mm": cam_pc.data.lens})

    # 2-shot visitor + clinician (the consultation pair, patient unconscious
    # or asleep in background).
    cam_vc = make_camera(
        "CAM_2shot_vc",
        location=(-1.2, BED_FOOT_Y + 0.20, 1.65),
        target=(0.5, -0.10, 1.45),
        lens_mm=50.0, shot_type="MS",
        use_for=["dialogue_exchange", "confrontation"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_vc.name, "type": "MS",
                    "use_for": ["dialogue_exchange", "confrontation"],
                    "hide": ["ACTOR_A:render+shadow"], "clean": True,
                    "lens_mm": cam_vc.data.lens})

    # Individual MCUs — one per actor, the other two hidden.
    # Patient MCU — camera south of bed, looking north at patient.
    cam_mcu_p = make_camera(
        "CAM_mcu_patient",
        location=(0, BED_CENTER_Y - 0.20, PATIENT_EYE_Z),
        target=patient_eye,
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"],
        hide=["ACTOR_B:render+shadow", "ACTOR_C:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_mcu_p.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]),
                    "hide": ["ACTOR_B:render+shadow", "ACTOR_C:render+shadow"],
                    "clean": True, "lens_mm": cam_mcu_p.data.lens})

    # Visitor MCU — camera west of visitor (so visitor faces camera).
    cam_mcu_v = make_camera(
        "CAM_mcu_visitor",
        location=(VISITOR_X - 1.2, VISITOR_Y, eye_b_z),
        target=visitor_eye,
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"],
        hide=["ACTOR_A:render+shadow", "ACTOR_C:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_mcu_v.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]),
                    "hide": ["ACTOR_A:render+shadow", "ACTOR_C:render+shadow"],
                    "clean": True, "lens_mm": cam_mcu_v.data.lens})

    # Clinician MCU — camera north of clinician (looking south past bed).
    cam_mcu_c = make_camera(
        "CAM_mcu_clinician",
        location=(CLINICIAN_X, CLINICIAN_Y + 1.4, eye_c_z),
        target=clinician_eye,
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"],
        hide=["ACTOR_A:render+shadow", "ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_mcu_c.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]),
                    "hide": ["ACTOR_A:render+shadow", "ACTOR_B:render+shadow"],
                    "clean": True, "lens_mm": cam_mcu_c.data.lens})

    # CU pair — patient and visitor (both seated, eyes more or less level).
    # The clinician CU is less common; included as a separate camera below.
    add_cu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        a_pos=(0, BED_CENTER_Y - 0.05, PATIENT_EYE_Z),
        a_target=patient_eye,
        b_pos=(VISITOR_X - 0.7, VISITOR_Y - 0.10, eye_b_z),
        b_target=visitor_eye,
        lens_mm=85.0,
        cameras_out=cameras,
    )

    # CU clinician — separate, since 3-actor archetypes don't fit the
    # "pair" idiom.
    cam_cu_c = make_camera(
        "CAM_cu_clinician",
        location=(CLINICIAN_X, CLINICIAN_Y + 0.7, eye_c_z),
        target=clinician_eye,
        lens_mm=85.0, shot_type="CU",
        use_for=USE_FOR["cu_clean"],
        hide=["ACTOR_A:render+shadow", "ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_cu_c.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]),
                    "hide": ["ACTOR_A:render+shadow", "ACTOR_B:render+shadow"],
                    "clean": True, "lens_mm": cam_cu_c.data.lens})

    # SIGNATURE shot: "clinician delivering news" — camera over clinician's
    # shoulder, looking at the patient and visitor reaction. Camera at
    # clinician's position, angled slightly down at the patient/visitor.
    # Both reactions visible — clinician is the messenger, the audience
    # is meant to watch the recipients absorb.
    cam_news = make_camera(
        "CAM_news_delivery",
        location=(CLINICIAN_X - 0.35, CLINICIAN_Y + 0.25,
                  eye_c_z - 0.18),    # over clinician's shoulder
        target=(VISITOR_X * 0.5, BED_CENTER_Y + 0.30, 1.30),
        lens_mm=50.0, shot_type="MS",
        use_for=["revelation", "emotional_climax", "dialogue_exchange"],
        hide=[],   # clinician's shoulder visible as foreground silhouette
        clean=False,
    )
    cameras.append({"name": cam_news.name, "type": "MS",
                    "use_for": ["revelation", "emotional_climax", "dialogue_exchange"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_news.data.lens})

    # INSERT — clipboard / chart (clinician's hand)
    add_insert_smart(a_data, b_data, offset_x=CLINICIAN_X + 0.20, offset_y=CLINICIAN_Y + 0.30, z=1.40, target_x=CLINICIAN_X - 0.10, target_y=CLINICIAN_Y + 0.25, target_z=1.05, name="CAM_insert_hero_1",
               lens_mm=85.0,
               cameras_out=cameras)

    # INSERT — vessel on overbed table
    add_insert_smart(a_data, b_data, offset_x=-0.20, offset_y=-0.60 + 0.30, z=prop_z + 0.35, target_x=-0.20, target_y=-0.60, target_z=prop_z, name="CAM_insert_hero_2",
               lens_mm=85.0,
               cameras_out=cameras)

    # INSERT — flat object on overbed table
    add_insert_smart(a_data, b_data, offset_x=0.20, offset_y=-0.60 + 0.30, z=prop_z + 0.35, target_x=0.20, target_y=-0.60, target_z=prop_z, name="CAM_insert_hero_3",
               lens_mm=85.0,
               cameras_out=cameras)


    set_skip_environment(False)
    # Clean up the environment flag

    return {
        "archetype_id": META["archetype_id"],
        "version":      META["version"],
        "description":  META["description"],
        "room": {"size_m": META["room_size_m"]},
        "slots": {
            "actors":      actors,
            "hero_props":  hero_props,
            "fixed_props": fixed,
        },
        "cameras":  cameras,
        "lighting": lighting,
        "blocking_pattern": BLOCKING_PATTERN,
    }
