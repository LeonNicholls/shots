"""
archetypes/car_2p_front_seats.py
================================

Two characters in the front seats of a car, side by side, both facing
forward. The forward-facing geometry means dialogue happens without
sustained eye contact — confessions land harder when the listener can't
see the speaker's face. Common for road trips, post-event debriefs,
surveillance, deeply personal admissions.

Layout (top-down, +Y forward through windshield):
                   (windshield, +Y forward)
                          ▲
                          │
           DRIVER         │      PASSENGER
        (-X side)         │       (+X side)
        ACTOR_A           │       ACTOR_B
                  ┌───────┴───────┐
                  │   CAR_INTERIOR │
                  └───────────────┘
                       (rear)

Note: We use a small "garage" room to provide context, but the focus is
the car interior. Day or night lighting variants supported.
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
    add_insert_smart, add_insert, add_monologue_camera, USE_FOR,
    make_camera,
)


META = {
    "archetype_id": "car_2p_front_seats",
    "version":      "2.0.0",
    "description":  "Two characters in the front seats of a car, side by "
                    "side, both facing forward through the windshield. "
                    "Confessional, surveillance, road-trip intimacy, "
                    "post-event debrief. The lack of eye contact is the "
                    "dramatic point.",
    "num_actors":   2,
    "lighting_preset": "car_night",  # default; daylight variant possible
    "room_size_m":  [10.0, 12.0, 4.0],  # large room, car is the volume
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
            "zone_tags": ['single_seated', 'two_shot_seated', 'in_vehicle'],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ['single_seated', 'two_shot_seated', 'in_vehicle'],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": ["console_surface"],
}

# Car interior geometry — these are FALLBACK estimates, used only if
# the car_interior_front asset doesn't expose snap_driver / seat_passenger
# snaps. At runtime we query the actual seat positions from the spawned
# asset and align the actors to those, so any car asset with proper
# snap points works correctly regardless of its internal coordinates.
DRIVER_X    = -0.40    # fallback only
PASSENGER_X =  0.40    # fallback only
SEAT_Y      = -0.50    # fallback only
SEAT_Z      =  0.45    # fallback only
EYE_HEIGHT  =  1.10    # fallback only
WINDSHIELD_Y =  0.80   # forward of seats — used for frontal MCU/CU placement


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Outer environment — large dark space (implied night exterior).
    # The car interior is the actual scene.
    build_room_shell(rw, rd, rh,
                     floor_color=(0.08, 0.08, 0.10, 1.0),  # asphalt-dark
                     wall_color=(0.04, 0.04, 0.06, 1.0),   # near-black
                     ceiling_color=(0.02, 0.02, 0.04, 1.0))

    # 2. Lighting — night-driving signature (street pass + dash glow)
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Car interior — has seat_driver and seat_passenger snaps
    car = append_asset(props_lib, "car_interior_front", "CAR_01",
                       (0, 0, 0))
    if car is None:
        car = make_proxy("CAR_01", (1.6, 2.5, 1.5), (0, 0, 0.75))
    fixed.append({"id": "CAR_01", "asset_id": "car_interior_front",
                  "location": [0, 0, 0]})

    # Query actual seat positions from the car asset. Falls back to
    # constants if the asset doesn't have these snaps (or is a proxy).
    driver_seat_world = (
        snap_world(car, "seat_driver")
        if car and not car.get("is_proxy") else None
    )
    passenger_seat_world = (
        snap_world(car, "seat_passenger")
        if car and not car.get("is_proxy") else None
    )
    if driver_seat_world is None:
        from mathutils import Vector as _V
        driver_seat_world = _V((DRIVER_X, SEAT_Y, SEAT_Z))
    if passenger_seat_world is None:
        from mathutils import Vector as _V
        passenger_seat_world = _V((PASSENGER_X, SEAT_Y, SEAT_Z))

    # 4. Actors — use seat_actor with the queried seat Vector. Both face
    # forward (north +Y, through the windshield) — face_target points to
    # the windshield direction. Cars are a side-by-side geometry: actors
    # don't face each other, so face_target is the same forward point
    # for both.
    actors = []
    actor_a = append_asset(props_lib, "character_seated", "ACTOR_A",
                           (driver_seat_world.x, driver_seat_world.y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.2),
                             (driver_seat_world.x, driver_seat_world.y,
                              driver_seat_world.z + 0.6))

    actor_b = append_asset(props_lib, "character_seated", "ACTOR_B",
                           (passenger_seat_world.x,
                            passenger_seat_world.y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.2),
                             (passenger_seat_world.x,
                              passenger_seat_world.y,
                              passenger_seat_world.z + 0.6))

    # Both face forward through the windshield (+Y is forward in our
    # car convention). Face target is a point well ahead of both actors.
    forward_point = (driver_seat_world.x,
                      driver_seat_world.y + 5.0)
    a_data = seat_actor(actor_a, driver_seat_world,
                        face_target=forward_point, posture="seated")
    b_data = seat_actor(actor_b, passenger_seat_world,
                        face_target=(passenger_seat_world.x,
                                     passenger_seat_world.y + 5.0),
                        posture="seated")

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated",
                   "default_position": "driver", "role_hint": "driver",
                   "required": True, "posture": "seated"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_seated",
                   "default_position": "passenger", "role_hint": "passenger",
                   "required": True, "posture": "seated"})

    # 5. Hero props — up to 2 distinct prop slots on the center console.
    seat_y_avg = (driver_seat_world.y + passenger_seat_world.y) / 2
    seat_z_avg = (driver_seat_world.z + passenger_seat_world.z) / 2
    hero_props = []

    # Determine console surface Z height dynamically
    prop_z = seat_z_avg + 0.10
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("console_") or sn.startswith("dashboard_") or sn.startswith("holder_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                # Distance to center console area
                dist = ((wt.x - 0.0)**2 + (wt.y - (seat_y_avg + 0.40))**2) ** 0.5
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
                print(f"  📏 Console surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    _PROP_OFFSETS = [
        (-0.04, 0.35),   # HERO_PROP_1 — forward-left on console (X is negative, Y is positive forward)
        (0.04,  0.45),   # HERO_PROP_2 — forward-right on console (X is positive, Y is positive forward)
    ]
    _PROP_DEFAULTS = [
        ("phone_mobile", "small_held_object"),
        ("coffee_mug",   "vessel"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        px = dx
        py = seat_y_avg + dy
        prop_obj = append_asset(props_lib, default_asset, slot_id, (px, py, prop_z))
        if prop_obj is None:
            if category == "vessel":
                prop_obj = make_proxy(slot_id, (0.07, 0.07, 0.18), (px, py, prop_z + 0.09))
            else:
                prop_obj = make_proxy(slot_id, (0.07, 0.14, 0.01), (px, py, prop_z))
        hero_props.append({
            "id": slot_id,
            "asset_id": default_asset,
            "default_asset": default_asset,
            "surface": "CAR_01.center_console",
            "category": category,
            "required": False,
            "default_location": [dx, dy]
        })

    # 6. Cameras — geometry derived from queried seat positions, so the
    # cameras automatically realign if the asset's seat snaps differ
    # from the fallback constants.
    cameras = []

    # Eye targets: use queried eye world positions from the data dicts
    # (already computed by seat_actor).
    eye_a = (a_data["eye"].x, a_data["eye"].y, a_data["eye"].z)
    eye_b = (b_data["eye"].x, b_data["eye"].y, b_data["eye"].z)
    EYE_Z = eye_a[2]   # eye world Z used in camera placement

    # Master — exterior wide, looking at the car
    add_master_smart(a_data, b_data, offset_x=2.5, offset_y=-3.0, z=2.0, target_x=0, target_y=seat_y_avg, target_z=EYE_Z - 0.10, name="CAM_master",
               lens_mm=35.0,
               cameras_out=cameras, arrangement="side_by_side")

    # Through-windshield 2-shot — signature for this archetype.
    # Camera positioned forward and centered, looking back at both faces.
    cam_through = make_camera(
        "CAM_through_windshield",
        location=(0, WINDSHIELD_Y + 1.2, EYE_Z + 0.10),
        target=(0, seat_y_avg, EYE_Z),
        lens_mm=35.0,
        shot_type="MS",
        use_for=["dialogue_exchange", "establishing", "intimate"],
        hide=[],   # nothing hidden — both faces are the point
        clean=False,
    )
    cameras.append({"name": cam_through.name, "type": "MS",
                    "use_for": ["dialogue_exchange", "establishing", "intimate"],
                    "hide": [], "clean": False, "lens_mm": cam_through.data.lens})

    # 2-shot from dashboard / behind rearview mirror, low and centered
    cam_dash = make_camera(
        "CAM_2shot_dashboard",
        location=(0, WINDSHIELD_Y, EYE_Z - 0.05),
        target=(0, seat_y_avg, EYE_Z - 0.05),
        lens_mm=24.0,
        shot_type="MS",
        use_for=["dialogue_exchange"],
        hide=[],
        clean=False,
    )
    cameras.append({"name": cam_dash.name, "type": "MS",
                    "use_for": ["dialogue_exchange"], "hide": [],
                    "clean": False, "lens_mm": cam_dash.data.lens})

    # MCU pair — WINDSHIELD-MOUNTED FRONTAL (standard car cinematography).
    # Both actors face forward (toward the windshield), so a frontal MCU
    # places the camera ahead of the actor looking BACK toward them.
    #
    # Camera distance choice: the dashboard sits ~0.35m ahead of the
    # seat, which is too close for a 50mm lens — at that distance, 50mm
    # gives only ~17cm vertical frame extent and shows just the eye
    # band of the face (head 25cm tall = hair and chin cropped). Real
    # dashboard-mounted car cameras work around this with much wider
    # lenses (21–28mm), but those distort the face at close range.
    #
    # We instead pull the camera back to the windshield (~0.90m
    # distance), where a 50mm lens gives ~43cm vertical extent — head
    # plus shoulders and upper chest, the textbook MCU. In real
    # production this is a hood-mount or windshield-suction-cup rig.
    #
    # For the "dirty" variant we shift the camera laterally toward the
    # OTHER actor's seat so a sliver of their shoulder/profile lands as
    # foreground bokeh on one edge of frame. For the "clean" variant
    # the camera sits directly in front of the subject and the other
    # actor is hidden via render+shadow (the kit's default).
    # Aim drop: 0.10 (smaller than the kit-default 0.15) because at 50mm
    # / 0.90m the vertical frame extent is 0.43m. With 0.15 drop the
    # frame top sits only 6.5cm above eye level, but the crown is ~9cm
    # above eye — so a 0.15 drop clips the top of the head. 0.10 puts
    # the frame top 11.5cm above eye, leaving 2.5cm headroom above crown.
    MCU_AIM_DROP = 0.10
    add_mcu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        # MCU of driver (A): camera at windshield, slightly toward
        # passenger so passenger's edge is foreground (dirty)
        a_dirty_pos=(driver_seat_world.x + 0.30,
                     WINDSHIELD_Y, EYE_Z),
        a_dirty_target=(eye_a[0], eye_a[1], eye_a[2] - MCU_AIM_DROP),
        a_clean_pos=(driver_seat_world.x,
                     WINDSHIELD_Y, EYE_Z),
        a_clean_target=(eye_a[0], eye_a[1], eye_a[2] - MCU_AIM_DROP),
        # MCU of passenger (B): mirror — camera slightly toward driver
        b_dirty_pos=(passenger_seat_world.x - 0.30,
                     WINDSHIELD_Y, EYE_Z),
        b_dirty_target=(eye_b[0], eye_b[1], eye_b[2] - MCU_AIM_DROP),
        b_clean_pos=(passenger_seat_world.x,
                     WINDSHIELD_Y, EYE_Z),
        b_clean_target=(eye_b[0], eye_b[1], eye_b[2] - MCU_AIM_DROP),
        lens_mm=50.0,
        cameras_out=cameras,
    )

    # CU pair — frontal, tighter framing than MCU. The camera sits a
    # fixed distance forward of each actor (NOT relative to the
    # dashboard, which depends on cabin depth — that math can put the
    # camera inside the actor's head when seats are forward in the
    # cabin).
    #
    # Lens choice: 50mm rather than the conventional 85mm cinema CU
    # lens. 85mm needs ~1.0m of distance to frame a whole face, and
    # cars don't have that — at 0.60m an 85mm lens shows only the
    # eye band. 50mm at 0.60m gives ~30cm of vertical frame extent,
    # which contains a head with comfortable headroom (the standard
    # car-interior CU lens choice in real cinematography).
    CU_DISTANCE = 0.60
    cu_y_a = min(driver_seat_world.y + CU_DISTANCE, WINDSHIELD_Y - 0.05)
    cu_y_b = min(passenger_seat_world.y + CU_DISTANCE, WINDSHIELD_Y - 0.05)
    add_cu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        a_pos=(driver_seat_world.x, cu_y_a, EYE_Z),
        a_target=eye_a,
        b_pos=(passenger_seat_world.x, cu_y_b, EYE_Z),
        b_target=eye_b,
        lens_mm=50.0,
        cameras_out=cameras,
    )

    # Profile pair — pure side from the windows. Useful for thinking beats.
    add_monologue_camera(
        "CAM_profile_a",
        location=(driver_seat_world.x - 1.8,
                  driver_seat_world.y, EYE_Z - 0.02),
        target=eye_a,
        shot_type="MCU", kind="profile", lens_mm=85.0,
        hide=["ACTOR_B:render+shadow"],
        cameras_out=cameras,
    )
    add_monologue_camera(
        "CAM_profile_b",
        location=(passenger_seat_world.x + 1.8,
                  passenger_seat_world.y, EYE_Z - 0.02),
        target=eye_b,
        shot_type="MCU", kind="profile", lens_mm=85.0,
        hide=["ACTOR_A:render+shadow"],
        cameras_out=cameras,
    )

    # Rear back-seat — both characters in 3/4 from behind. Useful for
    # surveillance / observed-from-outside framing.
    cam_rear = make_camera(
        "CAM_rear_back_seat",
        location=(0, seat_y_avg - 1.2, EYE_Z - 0.10),
        target=(0, WINDSHIELD_Y, EYE_Z - 0.10),
        lens_mm=35.0,
        shot_type="MS",
        use_for=["surveillance", "transition"],
        hide=[],
        clean=False,
    )
    cameras.append({"name": cam_rear.name, "type": "MS",
                    "use_for": ["surveillance", "transition"], "hide": [],
                    "clean": False, "lens_mm": cam_rear.data.lens})

    # INSERT — one camera per hero prop slot, each aimed at the specific prop.
    for idx, (dx, dy) in enumerate(_PROP_OFFSETS, start=1):
        add_insert_smart(a_data, b_data,
                   offset_x=dx, offset_y=dy, z=prop_z + 0.50,
                   target_x=dx, target_y=dy, target_z=prop_z,
                   name=f"CAM_insert_hero_{idx}",
                   lens_mm=85.0,
                   cameras_out=cameras, arrangement="side_by_side")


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
