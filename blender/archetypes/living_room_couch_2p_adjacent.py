"""
archetypes/living_room_couch_2p_adjacent.py
============================================

Two characters seated on the SAME couch, side-by-side. Distinct from
`living_room_2p_seated_facing` because of shared furniture — the
geometric closeness encodes familiarity, comfort, intimacy.

Suitable for: comfortable familiarity, sleepy intimate conversation,
watching-something-together-while-talking, hand-holding moments,
post-conflict reconciliation, news delivered gently.

Layout (top-down, +Y north — characters face north toward TV/fireplace):

    ┌─────────────────────────┐
    │     TV (north wall)     │
    │                         │
    │     [coffee table]      │
    │                         │
    │   A_left  ┃  A_right    │   <- couch backrest at south wall
    │   ━━━━━━━━━━━━━━━━━━━   │
    └─────────────────────────┘

Both actors face roughly forward (+Y). For "talking-while-watching" beats
they remain frontal; for "turn-to-each-other" beats the matcher selects
profile or angled cameras.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world, place_seated_on_furniture,
    seat_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert_smart, add_insert, USE_FOR, make_camera,
)


META = {
    "archetype_id": "living_room_couch_2p_adjacent",
    "version":      "1.0.0",
    "description":  "Two characters seated together on the same couch, "
                    "side-by-side, facing forward (toward TV/fireplace) "
                    "or angled inward. Familiar/intimate register; suited "
                    "for sleepy conversation, watching-together beats, "
                    "hand-holding, post-conflict reconciliation.",
    "num_actors":   2,
    "lighting_preset": "warm_practical",
    "room_size_m":  [5.5, 6.5, 2.7],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "side_by_side_seated_2p",
    "num_actors": 2,
    "arrangement": "side_by_side",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "in_seating_area", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "in_seating_area", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": ["table_surface"],
}

# --- Geometry constants ---
COUCH_Y          = -1.20    # couch centerline (backrest near south wall)
COUCH_SEAT_X_A   = -0.55    # left seat position (actor A)
COUCH_SEAT_X_B   =  0.55    # right seat position (actor B)
COFFEE_TABLE_Y   =  0.00
HERO_PROP_Z      =  0.45    # coffee table top
EYE_HEIGHT       =  1.10    # FALLBACK; queried per-actor at runtime


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — warm domestic palette
    build_room_shell(rw, rd, rh,
                     floor_color=(0.40, 0.30, 0.22, 1.0),
                     wall_color=(0.85, 0.78, 0.68, 1.0),
                     ceiling_color=(0.92, 0.88, 0.82, 1.0))

    # 2. Lighting — warm practical (table lamp + window + ambient)
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Couch — runs east-west along south wall.
    # yaw=0 means couch's forward (cushions face direction) is +Y (north),
    # which is what we want — characters sit facing the TV.
    couch = append_asset(props_lib, "couch", "COUCH_01",
                         (0, COUCH_Y, 0), yaw_deg=0)
    if couch is None:
        couch = make_proxy("COUCH_01", (2.0, 0.9, 0.85),
                           (0, COUCH_Y, 0.425))
    fixed.append({"id": "COUCH_01", "asset_id": "couch",
                  "location": [0, COUCH_Y, 0], "yaw_deg": 0})

    # Coffee table in front of couch
    coffee_table = append_asset(props_lib, "coffee_table", "COFFEE_TABLE_01",
                                (0, COFFEE_TABLE_Y, 0))
    if coffee_table is None:
        coffee_table = make_proxy("COFFEE_TABLE_01", (1.1, 0.6, 0.45),
                                  (0, COFFEE_TABLE_Y, 0.225))
    fixed.append({"id": "COFFEE_TABLE_01", "asset_id": "coffee_table",
                  "location": [0, COFFEE_TABLE_Y, 0]})

    # TV on north wall — implied off-screen anchor for character gaze
    tv = append_asset(props_lib, "tv_screen", "TV_01",
                      (0, rd/2 - 0.05, 1.30), yaw_deg=180)
    if tv is not None:
        fixed.append({"id": "TV_01", "asset_id": "tv_screen",
                      "location": [0, rd/2 - 0.05, 1.30], "yaw_deg": 180})

    # Floor lamp east of couch — practical warm light source
    lamp = append_asset(props_lib, "floor_lamp", "FLOOR_LAMP",
                        (rw/2 - 0.55, COUCH_Y - 0.20, 0))
    if lamp is not None:
        fixed.append({"id": "FLOOR_LAMP", "asset_id": "floor_lamp",
                      "location": [rw/2 - 0.55, COUCH_Y - 0.20, 0]})

    # (No throw pillow — the throw_pillow asset placed at the couch's
    # right armrest hangs off the side of this particular couch geometry.
    # Removing it keeps the silhouette clean. If a softener is wanted
    # later, a blanket on the couch back or a coffee-table magazine
    # would be safer choices.)

    # 4. Actors — both seated facing north (toward TV/fireplace). Couch
    # has two seat snaps: seat_left (ACTOR_A) and seat_right (ACTOR_B).
    # We query those Vectors and pass them to seat_actor directly.
    actors = []

    seat_a_world = snap_world(couch, "seat_left") if couch and not couch.get("is_proxy") else None
    seat_b_world = snap_world(couch, "seat_right") if couch and not couch.get("is_proxy") else None

    seat_a_xy = (seat_a_world.x, seat_a_world.y) if seat_a_world else (COUCH_SEAT_X_A, COUCH_Y)
    seat_b_xy = (seat_b_world.x, seat_b_world.y) if seat_b_world else (COUCH_SEAT_X_B, COUCH_Y)

    actor_a = append_asset(props_lib, "character_seated", "ACTOR_A",
                           (seat_a_xy[0], seat_a_xy[1], 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.4),
                             (seat_a_xy[0], seat_a_xy[1], 0.7))

    actor_b = append_asset(props_lib, "character_seated", "ACTOR_B",
                           (seat_b_xy[0], seat_b_xy[1], 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.4),
                             (seat_b_xy[0], seat_b_xy[1], 0.7))

    # Both face north toward TV — face_target is a point well north of
    # each actor's position.
    a_data = seat_actor(actor_a, seat_a_world,
                        face_target=(seat_a_xy[0], seat_a_xy[1] + 5.0),
                        posture="seated")
    b_data = seat_actor(actor_b, seat_b_world,
                        face_target=(seat_b_xy[0], seat_b_xy[1] + 5.0),
                        posture="seated")

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated",
                   "default_position": "couch_left",
                   "required": True, "posture": "seated"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_seated",
                   "default_position": "couch_right",
                   "required": True, "posture": "seated"})

    # 5. Hero prop — wine glass / book / shared object on coffee table
    hero_props = []

    # Determine table surface Z
    prop_z = HERO_PROP_Z
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("table_") or sn.startswith("coffee_table_") or sn.startswith("desk_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                dist = ((wt.x - 0.0)**2 + (wt.y - COFFEE_TABLE_Y)**2) ** 0.5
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
                print(f"  📏 Coffee table surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    _PROP_OFFSETS = [
        (-0.20, COFFEE_TABLE_Y - 0.10),  # HERO_PROP_1
        (0.20,  COFFEE_TABLE_Y - 0.10),  # HERO_PROP_2
    ]
    _PROP_DEFAULTS = [
        ("wine_glass", "vessel"),
        ("wine_glass", "vessel"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        hero = append_asset(props_lib, default_asset, slot_id,
                            (dx, dy, prop_z))
        if hero is None:
            hero = make_proxy(slot_id, (0.07, 0.07, 0.18),
                              (dx, dy, prop_z + 0.09))
        hero_props.append({"id": slot_id,
                           "asset_id": default_asset,
                           "default_asset": default_asset,
                           "surface": "COFFEE_TABLE_01.surface",
                           "category": category,
                           "required": False})

    # 6. Cameras
    cameras = []

    # Use queried eye positions for tight framing; constant for wide.
    EYE_Z_A = a_data["eye"].z
    EYE_Z_B = b_data["eye"].z
    EYE_Z_AVG = (EYE_Z_A + EYE_Z_B) / 2

    eye_a = (seat_a_xy[0], seat_a_xy[1], EYE_Z_A)
    eye_b = (seat_b_xy[0], seat_b_xy[1], EYE_Z_B)

    # Master — wide off-axis, showing room context + couch + coffee table
    add_master_smart(a_data, b_data, offset_x=2.8, offset_y=-3.0, z=2.0, target_x=0, target_y=COUCH_Y + 0.5, target_z=1.0, name="CAM_master",
               lens_mm=28.0,
               cameras_out=cameras, arrangement="side_by_side")

    # Frontal 2-shot — camera in TV's position (the "thing they're watching"
    # POV reverse). Both faces visible, classic shared-couch composition.
    add_two_shot_smart(a_data, b_data, offset_x=0, offset_y=1.30, z=EYE_Z_AVG + 0.05, target_x=0, target_y=COUCH_Y + 0.30, target_z=EYE_Z_AVG, name="CAM_2shot_frontal",
                 lens_mm=50.0,
                 cameras_out=cameras, arrangement="side_by_side")

    # Profile 2-shot from west end — both characters in profile,
    # showing the literal closeness on couch
    add_two_shot_smart(a_data, b_data, offset_x=-2.5, offset_y=COUCH_Y - 0.10, z=EYE_Z_AVG, target_x=0.5, target_y=COUCH_Y, target_z=EYE_Z_AVG, name="CAM_2shot_profile_west",
                 lens_mm=50.0,
                 cameras_out=cameras, arrangement="side_by_side")

    # MCU pair — frontal, individual coverage. A is on left (negative X)
    # so A's MCU camera has slight angle from the right; B's mirror.
    # Targets dropped 0.15m below eye → eyes land at upper third of
    # frame, head-and-shoulders composition (eye-centered targeting
    # would clip the top of the head).
    MCU_AIM_DROP = 0.15
    mcu_target_a = (eye_a[0], eye_a[1], eye_a[2] - MCU_AIM_DROP)
    mcu_target_b = (eye_b[0], eye_b[1], eye_b[2] - MCU_AIM_DROP)
    add_mcu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        # MCU of A: camera in front, slight angle from B's side (dirty)
        a_dirty_pos=(0.10, 0.20, EYE_Z_A),
        a_dirty_target=mcu_target_a,
        a_clean_pos=(seat_a_xy[0], 0.20, EYE_Z_A),
        a_clean_target=mcu_target_a,
        # MCU of B: mirror
        b_dirty_pos=(-0.10, 0.20, EYE_Z_B),
        b_dirty_target=mcu_target_b,
        b_clean_pos=(seat_b_xy[0], 0.20, EYE_Z_B),
        b_clean_target=mcu_target_b,
        lens_mm=50.0,
        cameras_out=cameras,
    )

    # CU pair — clean, frontal. Lens 35mm at 0.55m — the previous 85mm
    # at this distance gave only 0.155m vertical extent (tighter than a
    # head, so the framing showed eyes-only with the forehead/chin
    # cropped). 35mm gives 0.38m vertical, which fits the whole head
    # plus some shoulder. Targets drop 0.08m below the eye so the eyes
    # sit at the upper third of frame.
    CU_DISTANCE = 0.55
    CU_AIM_DROP = 0.08
    cu_target_a = (eye_a[0], eye_a[1], eye_a[2] - CU_AIM_DROP)
    cu_target_b = (eye_b[0], eye_b[1], eye_b[2] - CU_AIM_DROP)
    add_cu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        a_pos=(seat_a_xy[0], COUCH_Y + CU_DISTANCE, EYE_Z_A),
        a_target=cu_target_a,
        b_pos=(seat_b_xy[0], COUCH_Y + CU_DISTANCE, EYE_Z_B),
        b_target=cu_target_b,
        lens_mm=35.0,
        cameras_out=cameras,
    )

    # Profile pair — pure side from each end of couch. Useful for
    # "thinking" beats when one character is contemplative while the
    # other watches/listens.
    cam_pl = make_camera(
        "CAM_profile_a",
        location=(seat_a_xy[0] - 1.5, COUCH_Y, EYE_Z_A),
        target=eye_a,
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["profile"],
        hide=["ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_pl.name, "type": "MCU",
                    "use_for": list(USE_FOR["profile"]),
                    "hide": ["ACTOR_B:render+shadow"], "clean": True,
                    "lens_mm": cam_pl.data.lens})

    cam_pr = make_camera(
        "CAM_profile_b",
        location=(seat_b_xy[0] + 1.5, COUCH_Y, EYE_Z_B),
        target=eye_b,
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["profile"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_pr.name, "type": "MCU",
                    "use_for": list(USE_FOR["profile"]),
                    "hide": ["ACTOR_A:render+shadow"], "clean": True,
                    "lens_mm": cam_pr.data.lens})

    # 2-shot from above — "looking at the ceiling together" / shared
    # vulnerability framing. Used for honesty-in-the-dark beats.
    cam_overhead = make_camera(
        "CAM_2shot_overhead",
        location=(0, COUCH_Y + 0.10, rh - 0.4),
        target=(0, COUCH_Y + 0.10, EYE_Z_AVG),
        lens_mm=24.0, shot_type="MS",
        use_for=["dialogue_exchange", "intimate", "vulnerable"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_overhead.name, "type": "MS",
                    "use_for": ["dialogue_exchange", "intimate", "vulnerable"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_overhead.data.lens})

    # INSERT — hero prop on coffee table
    add_insert_smart(a_data, b_data, offset_x=-0.20, offset_y=COFFEE_TABLE_Y - 0.10, z=prop_z + 0.45, target_x=-0.20, target_y=COFFEE_TABLE_Y - 0.10, target_z=prop_z + 0.05, name="CAM_insert_hero_1",
               lens_mm=85.0, cameras_out=cameras, arrangement="side_by_side")
    add_insert_smart(a_data, b_data, offset_x=0.20, offset_y=COFFEE_TABLE_Y - 0.10, z=prop_z + 0.45, target_x=0.20, target_y=COFFEE_TABLE_Y - 0.10, target_z=prop_z + 0.05, name="CAM_insert_hero_2",
               lens_mm=85.0, cameras_out=cameras, arrangement="side_by_side")

    # INSERT — clasped hands between actors (signature intimate detail)
    add_insert_smart(a_data, b_data, offset_x=0, offset_y=COUCH_Y + 0.30, z=0.95, target_x=0, target_y=COUCH_Y + 0.10, target_z=0.55, name="CAM_insert_hands",
               lens_mm=85.0, cameras_out=cameras, arrangement="side_by_side")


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
