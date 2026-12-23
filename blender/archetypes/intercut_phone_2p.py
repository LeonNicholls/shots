"""
archetypes/intercut_phone_2p.py
================================

Two characters on a phone call, intercut. Structurally a PAIR of
mini-scenes that bind together — `phone_caller_a` (location A) and
`phone_caller_b` (location B). Each has independent coverage.

Rather than emit two separate templates, this archetype builds a
single Blender scene with both locations spatially separated and
visually isolated (each in its own room shell, hidden from cameras
of the other side via render+shadow hides).

Layout (top-down, +Y north):

    ┌────────────┐         ┌────────────┐
    │            │         │            │
    │  ROOM_A    │   GAP   │  ROOM_B    │
    │            │         │            │
    │ ACTOR_A    │         │ ACTOR_B    │
    │ (phone)    │         │ (phone)    │
    │            │         │            │
    └────────────┘         └────────────┘

ACTOR_A center at x=-6, ACTOR_B center at x=+6. Cameras for A's side
hide ACTOR_B (and B-side props), and vice versa, so each rendered shot
contains only one actor's environment.

Suited for: any scene with significant phone dialogue. Used heavily in
thrillers, family drama, geographic-separation narratives.

Note: the matcher is expected to bind both halves simultaneously —
calling this archetype implies "I have a phone-call beat with two
participants in different locations". Each side's coverage is
referenced via cameras prefixed CAM_a_* and CAM_b_*.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, lighting_preset_meta, make_area_light,
    snap_world,
    make_box, make_mat,
    seat_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_insert_smart, add_insert, USE_FOR, make_camera,
)


META = {
    "archetype_id": "intercut_phone_2p",
    "version":      "1.0.0",
    "description":  "Two characters on a phone call, intercut between two "
                    "locations. Each location has independent master/MCU/"
                    "CU/phone-detail coverage. Both binding contracts must "
                    "be filled simultaneously — phone_caller_a + "
                    "phone_caller_b.",
    "num_actors":   2,
    "lighting_preset": "warm_practical",
    "room_size_m":  [16.0, 5.0, 2.7],   # wide envelope to fit both rooms
    "intercut": True,    # marks this template as needing dual-binding
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_seated_2p",
    "num_actors": 2,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
# Each "room" is 5x4. Centers at x=-5 and x=+5 (10m apart).
SIDE_A_X         = -5.0
SIDE_B_X         =  5.0
ROOM_HALF_W      =  2.0     # each side's room half-width in X
ROOM_HALF_D      =  2.0
EYE_HEIGHT       =  1.10    # FALLBACK; queried per-actor


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Two separated rooms.
    # Build the floor as one large plane, then add INTERIOR walls only
    # for each side to spatially separate them. We DON'T use the standard
    # build_room_shell here because we want two distinct spaces.
    floor_mat = make_mat("mat_floor", (0.40, 0.32, 0.25, 1.0))
    wall_mat_a = make_mat("mat_wall_a", (0.85, 0.78, 0.68, 1.0))   # warm, A's home
    wall_mat_b = make_mat("mat_wall_b", (0.65, 0.70, 0.78, 1.0))   # cool, B's office

    # Big floor under both
    make_box("Floor", (rw, rd, 0.05), (0, 0, -0.025), floor_mat)

    # Side A walls (warm interior — bedroom or apartment)
    # West wall, east wall, north wall, south wall — small bounded room.
    # Skip ceiling for camera access from above.
    make_box("WallA_W", (0.1, ROOM_HALF_D*2, rh),
             (SIDE_A_X - ROOM_HALF_W, 0, rh/2), wall_mat_a)
    make_box("WallA_E", (0.1, ROOM_HALF_D*2, rh),
             (SIDE_A_X + ROOM_HALF_W, 0, rh/2), wall_mat_a)
    make_box("WallA_N", (ROOM_HALF_W*2, 0.1, rh),
             (SIDE_A_X, ROOM_HALF_D, rh/2), wall_mat_a)
    make_box("WallA_S", (ROOM_HALF_W*2, 0.1, rh),
             (SIDE_A_X, -ROOM_HALF_D, rh/2), wall_mat_a)

    # Side B walls (cool — office or hotel room)
    make_box("WallB_W", (0.1, ROOM_HALF_D*2, rh),
             (SIDE_B_X - ROOM_HALF_W, 0, rh/2), wall_mat_b)
    make_box("WallB_E", (0.1, ROOM_HALF_D*2, rh),
             (SIDE_B_X + ROOM_HALF_W, 0, rh/2), wall_mat_b)
    make_box("WallB_N", (ROOM_HALF_W*2, 0.1, rh),
             (SIDE_B_X, ROOM_HALF_D, rh/2), wall_mat_b)
    make_box("WallB_S", (ROOM_HALF_W*2, 0.1, rh),
             (SIDE_B_X, -ROOM_HALF_D, rh/2), wall_mat_b)

    # 2. Lighting — TWO sets of key+fill, one PER ROOM, placed INSIDE
    # each walled enclosure. The standard apply_lighting_preset puts
    # lights at world origin (between the rooms), where they can't
    # illuminate anyone — both rooms are 4-walled boxes, and a light
    # 5m from either room and at wall-top height has no path to the
    # actor that doesn't cross a wall.
    light_meta = lighting_preset_meta(META["lighting_preset"])
    key_color = light_meta["key_color"]
    fill_color = light_meta["fill_color"]

    for side_x, side_label, target_y in [
        (SIDE_A_X, "A", -0.50),  # Room A: actor at y≈-0.50, facing east
        (SIDE_B_X, "B", -0.30),  # Room B: actor's lap area at y≈-0.30, facing north
    ]:
        # Key — top-front of actor, warm. Inside the room, near ceiling.
        make_area_light(
            f"KeyLight_{side_label}",
            location=(side_x, target_y + 1.0, 2.4),
            target=(side_x, target_y, 1.0),
            energy=250.0, size=1.2, color=key_color,
        )
        # Fill — opposite side, dimmer, slightly cooler.
        make_area_light(
            f"FillLight_{side_label}",
            location=(side_x - 1.0, target_y - 0.5, 2.2),
            target=(side_x, target_y, 1.0),
            energy=80.0, size=1.6, color=fill_color,
        )
    lighting = light_meta

    # 3. Fixed props
    fixed = []

    # SIDE A: bedroom-ish — bed and nightstand. Actor sits on the EAST
    # edge of the bed (the asset's `seat` snap), legs hanging off east,
    # body facing east toward the cameras.
    bed = append_asset(props_lib, "bed", "BED_A",
                       (SIDE_A_X - 0.30, -0.50, 0), yaw_deg=0)
    if bed is None:
        bed = make_proxy("BED_A", (1.4, 2.0, 0.55),
                         (SIDE_A_X - 0.30, -0.50, 0.275))
    fixed.append({"id": "BED_A", "asset_id": "bed",
                  "location": [SIDE_A_X - 0.30, -0.50, 0]})

    # Nightstand against the WEST wall, at the pillow_block Y level.
    # Bed's pillow_block is at the south end of the bed (head end), at
    # world y = bed_y + (-D/2 + 0.30) = -0.50 + (-1.0 + 0.30) = -1.20.
    # West wall (interior face) at x = SIDE_A_X - ROOM_HALF_W = -7.0;
    # nightstand W=0.40, so x=-6.80 puts its west face flush against
    # the wall.
    NS_X = SIDE_A_X - 1.80   # -6.80, west-wall-flush
    NS_Y = -1.20             # at pillow_block Y
    nightstand_a = append_asset(props_lib, "nightstand", "NIGHTSTAND_A",
                                 (NS_X, NS_Y, 0))
    if nightstand_a is not None:
        fixed.append({"id": "NIGHTSTAND_A", "asset_id": "nightstand",
                      "location": [NS_X, NS_Y, 0]})

    # Lamp on top of nightstand. Nightstand H=0.60 → surface at z=0.60.
    lamp_a = append_asset(props_lib, "table_lamp", "LAMP_A",
                          (NS_X, NS_Y, 0.60))
    if lamp_a is not None:
        fixed.append({"id": "LAMP_A", "asset_id": "table_lamp",
                      "location": [NS_X, NS_Y, 0.60]})

    # SIDE B: office-ish — desk and chair. Actor sits at desk.
    desk_b = append_asset(props_lib, "desk", "DESK_B",
                          (SIDE_B_X, -0.20, 0))
    if desk_b is None:
        desk_b = make_proxy("DESK_B", (1.4, 0.7, 0.75),
                            (SIDE_B_X, -0.20, 0.375))
    fixed.append({"id": "DESK_B", "asset_id": "desk",
                  "location": [SIDE_B_X, -0.20, 0]})

    office_chair_b = append_asset(props_lib, "office_chair", "CHAIR_B",
                                   (SIDE_B_X, -0.85, 0), yaw_deg=0)
    if office_chair_b is None:
        office_chair_b = make_proxy("CHAIR_B", (0.5, 0.5, 1.1),
                                     (SIDE_B_X, -0.85, 0.55))
    fixed.append({"id": "CHAIR_B", "asset_id": "office_chair",
                  "location": [SIDE_B_X, -0.85, 0]})

    monitor_b = append_asset(props_lib, "computer_monitor", "MONITOR_B",
                              (SIDE_B_X, 0.0, 0.76), yaw_deg=180)
    if monitor_b is not None:
        fixed.append({"id": "MONITOR_B", "asset_id": "computer_monitor",
                      "location": [SIDE_B_X, 0.0, 0.76], "yaw_deg": 180})

    # 4. Actors. Both phone-holding pose. Each side is independent —
    # cameras for side A hide ACTOR_B, and vice versa. Each actor faces
    # in their own scene's natural direction (not toward the other actor,
    # since they're spatially separated).
    actors = []

    actor_a = append_asset(props_lib, "character_seated_phone_call_r",
                           "ACTOR_A",
                           (SIDE_A_X + 0.30, -0.50, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.4),
                             (SIDE_A_X + 0.30, -0.50, 0.7))

    actor_b = append_asset(props_lib, "character_seated_at_table_phone_call_r",
                           "ACTOR_B",
                           (SIDE_B_X, -0.65, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.4),
                             (SIDE_B_X, -0.65, 0.7))

    # ACTOR_A on bed: sits on east edge (bed's `seat` snap) and faces
    # EAST — out off the bed, toward the cameras. Previously face_target
    # was WEST (into the bed), which meant the actor's legs ended up
    # tucked along the bed and the cameras on the east side captured
    # the actor's BACK. Facing east puts legs hanging off the east side
    # and the actor's face toward the cameras.
    a_data = seat_actor(actor_a, bed,
                        face_target=(SIDE_A_X + 1.0, -0.50),
                        posture="seated")
    b_data = seat_actor(actor_b, office_chair_b,
                        face_target=(SIDE_B_X, 0.5),
                        posture="seated_at_table")

    actors.append({"id": "ACTOR_A",
                   "asset_id": "character_seated_phone_call_r",
                   "default_position": "side_a_seated",
                   "role_hint": "phone_caller_a",
                   "binding_contract": "phone_caller_a",
                   "required": True, "posture": "seated"})
    actors.append({"id": "ACTOR_B",
                   "asset_id": "character_seated_at_table_phone_call_r",
                   "default_position": "side_b_seated",
                   "role_hint": "phone_caller_b",
                   "binding_contract": "phone_caller_b",
                   "required": True, "posture": "seated_at_table"})

    # 5. Hero props — phones in each actor's RIGHT hand. Both required
    # because the phones are the dramatic anchor for the entire archetype.
    # Phones placed at the actor's `hand_r` snap, rotated to a VERTICAL
    # (portrait) orientation with the screen facing the actor's face.
    #
    # Phone asset (`phone_mobile`) is modeled lying flat: long axis along
    # local +Y, screen along local +Z. To stand it up:
    #   • +90° around X turns the long axis vertical (local +Y → world +Z)
    #     and rotates the screen normal to local -Y (after rotation).
    #   • An additional Z rotation aligns the screen normal with the
    #     direction TOWARDS the actor's face.
    #
    # Per-actor screen direction:
    #   ACTOR_A faces east (+X). Right hand is east-front of the body.
    #     Phone is east of the actor; screen must face WEST (-X), which
    #     means the post-X-rotation screen at -Y rotates an additional
    #     -90° around Z. Total: (90, 0, -90).
    #   ACTOR_B faces north (+Y). Right hand is north-front of the body.
    #     Phone is north of the actor; screen must face SOUTH (-Y), which
    #     is what the +X rotation alone produces. Total: (90, 0, 0).
    hero_props = []

    PHONE_ROT_A = (math.radians(90), 0, math.radians(-90))
    PHONE_ROT_B = (math.radians(90), 0, 0)

    hand_r_a = snap_world(actor_a, "hand_r") if not actor_a.get("is_proxy") else None
    if hand_r_a is None:
        hand_r_a = (SIDE_A_X + 0.30, -0.40, 1.30)  # fallback
    phone_a = append_asset(props_lib, "phone_mobile", "PHONE_A",
                           tuple(hand_r_a))
    if phone_a is None:
        phone_a = make_proxy("PHONE_A", (0.07, 0.14, 0.01), tuple(hand_r_a))
    if phone_a is not None and not phone_a.get("is_proxy"):
        phone_a.rotation_euler = PHONE_ROT_A
    hero_props.append({"id": "PHONE_A",
                       "asset_id": "phone_mobile",
                       "default_asset": "phone_mobile",
                       "surface": None,
                       "category": "small_held_object",
                       "required": True})

    hand_r_b = snap_world(actor_b, "hand_r") if not actor_b.get("is_proxy") else None
    if hand_r_b is None:
        hand_r_b = (SIDE_B_X, -0.40, 1.30)  # fallback
    phone_b = append_asset(props_lib, "phone_mobile", "PHONE_B",
                           tuple(hand_r_b))
    if phone_b is None:
        phone_b = make_proxy("PHONE_B", (0.07, 0.14, 0.01), tuple(hand_r_b))
    if phone_b is not None and not phone_b.get("is_proxy"):
        phone_b.rotation_euler = PHONE_ROT_B
    hero_props.append({"id": "PHONE_B",
                       "asset_id": "phone_mobile",
                       "default_asset": "phone_mobile",
                       "surface": None,
                       "category": "small_held_object",
                       "required": True})

    # 6. Cameras — TWO sets, prefixed CAM_a_* and CAM_b_*.
    # Cameras in the A-set hide ACTOR_B and all B-side fixed props.
    # Cameras in the B-set hide ACTOR_A and all A-side fixed props.
    cameras = []

    eye_a_world = snap_world(actor_a, "eye") if not actor_a.get("is_proxy") else None
    eye_b_world = snap_world(actor_b, "eye") if not actor_b.get("is_proxy") else None
    EYE_Z_A = eye_a_world.z if eye_a_world else EYE_HEIGHT
    EYE_Z_B = eye_b_world.z if eye_b_world else EYE_HEIGHT

    eye_a = (SIDE_A_X + 0.30, -0.50, EYE_Z_A)
    eye_b = (SIDE_B_X, -0.65, EYE_Z_B)

    # Hide-lists for cross-side isolation
    HIDE_FOR_A = ["ACTOR_B:render+shadow",
                  "DESK_B:render+shadow", "CHAIR_B:render+shadow",
                  "MONITOR_B:render+shadow", "PHONE_B:render+shadow",
                  "WallB_W:render", "WallB_E:render",
                  "WallB_N:render", "WallB_S:render"]
    HIDE_FOR_B = ["ACTOR_A:render+shadow",
                  "BED_A:render+shadow", "NIGHTSTAND_A:render+shadow",
                  "LAMP_A:render+shadow", "PHONE_A:render+shadow",
                  "WallA_W:render", "WallA_E:render",
                  "WallA_N:render", "WallA_S:render"]

    # === SIDE A coverage ===

    # Master A
    cam = make_camera(
        "CAM_a_master",
        location=(SIDE_A_X + 1.6, -2.0, 1.85),
        target=(SIDE_A_X, -0.30, EYE_Z_A - 0.10),
        lens_mm=28.0, shot_type="WS",
        use_for=USE_FOR["master"],
        hide=HIDE_FOR_A, clean=True,
    )
    cameras.append({"name": cam.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]),
                    "hide": list(HIDE_FOR_A), "clean": True,
                    "lens_mm": cam.data.lens})

    # MCU A — frontal, slightly favoring phone-holding side (3/4 angle)
    cam = make_camera(
        "CAM_a_mcu",
        location=(SIDE_A_X + 1.4, -1.5, EYE_Z_A),
        target=eye_a,
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"],
        hide=HIDE_FOR_A, clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]),
                    "hide": list(HIDE_FOR_A), "clean": True,
                    "lens_mm": cam.data.lens})

    # CU A — tight on face, eyes-and-emotion. 50mm at 0.7m for safety
    # in case bedroom geometry constrains distance.
    cam = make_camera(
        "CAM_a_cu",
        location=(SIDE_A_X + 0.95, -0.50, EYE_Z_A),
        target=eye_a,
        lens_mm=50.0, shot_type="CU",
        use_for=USE_FOR["cu_clean"],
        hide=HIDE_FOR_A, clean=True,
    )
    cameras.append({"name": cam.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]),
                    "hide": list(HIDE_FOR_A), "clean": True,
                    "lens_mm": cam.data.lens})

    # Profile A — pure side, sometimes used for "they don't see me"
    # framing in phone calls.
    cam = make_camera(
        "CAM_a_profile",
        location=(SIDE_A_X + 0.30, 0.5, EYE_Z_A),
        target=eye_a,
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["profile"],
        hide=HIDE_FOR_A, clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["profile"]),
                    "hide": list(HIDE_FOR_A), "clean": True,
                    "lens_mm": cam.data.lens})

    # INSERT A — phone in hand at ear-level. With the phone now at face
    # height (z≈1.48) instead of chest height, the original 85mm/0.4m
    # framing was too tight. 35mm gives the phone room and lets the
    # actor's hand and a slice of head sit naturally in frame.
    insert_a_target = tuple(hand_r_a)
    cam = make_camera(
        "CAM_a_insert_phone",
        location=(insert_a_target[0],
                  insert_a_target[1] - 0.45,
                  insert_a_target[2] + 0.02),
        target=insert_a_target,
        lens_mm=35.0, shot_type="INSERT",
        use_for=USE_FOR["insert"],
        hide=HIDE_FOR_A, clean=True,
    )
    cameras.append({"name": cam.name, "type": "INSERT",
                    "use_for": list(USE_FOR["insert"]),
                    "hide": list(HIDE_FOR_A), "clean": True,
                    "lens_mm": cam.data.lens})

    # === SIDE B coverage ===

    # Master B
    cam = make_camera(
        "CAM_b_master",
        location=(SIDE_B_X - 1.6, -2.0, 1.85),
        target=(SIDE_B_X, -0.40, EYE_Z_B - 0.10),
        lens_mm=28.0, shot_type="WS",
        use_for=USE_FOR["master"],
        hide=HIDE_FOR_B, clean=True,
    )
    cameras.append({"name": cam.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]),
                    "hide": list(HIDE_FOR_B), "clean": True,
                    "lens_mm": cam.data.lens})

    # MCU B
    cam = make_camera(
        "CAM_b_mcu",
        location=(SIDE_B_X + 1.4, -1.5, EYE_Z_B),
        target=eye_b,
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"],
        hide=HIDE_FOR_B, clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]),
                    "hide": list(HIDE_FOR_B), "clean": True,
                    "lens_mm": cam.data.lens})

    # CU B — mirror MCU side. 50mm.
    cam = make_camera(
        "CAM_b_cu",
        location=(SIDE_B_X, 0.05, EYE_Z_B),
        target=eye_b,
        lens_mm=50.0, shot_type="CU",
        use_for=USE_FOR["cu_clean"],
        hide=HIDE_FOR_B, clean=True,
    )
    cameras.append({"name": cam.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]),
                    "hide": list(HIDE_FOR_B), "clean": True,
                    "lens_mm": cam.data.lens})

    # Profile B
    cam = make_camera(
        "CAM_b_profile",
        location=(SIDE_B_X - 1.5, -0.65, EYE_Z_B),
        target=eye_b,
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["profile"],
        hide=HIDE_FOR_B, clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["profile"]),
                    "hide": list(HIDE_FOR_B), "clean": True,
                    "lens_mm": cam.data.lens})

    # INSERT B — phone in hand at ear-level. Camera at the actor's right
    # (east, +X), looking west at the phone. Mirrors the framing logic
    # of CAM_a_insert_phone but for B's facing direction.
    insert_b_target = tuple(hand_r_b)
    cam = make_camera(
        "CAM_b_insert_phone",
        location=(insert_b_target[0] + 0.45,
                  insert_b_target[1],
                  insert_b_target[2] + 0.02),
        target=insert_b_target,
        lens_mm=35.0, shot_type="INSERT",
        use_for=USE_FOR["insert"],
        hide=HIDE_FOR_B, clean=True,
    )
    cameras.append({"name": cam.name, "type": "INSERT",
                    "use_for": list(USE_FOR["insert"]),
                    "hide": list(HIDE_FOR_B), "clean": True,
                    "lens_mm": cam.data.lens})


    set_skip_environment(False)
    # Clean up the environment flag

    return {
        "archetype_id": META["archetype_id"],
        "version":      META["version"],
        "description":  META["description"],
        "intercut":     True,
        "binding_contracts": ["phone_caller_a", "phone_caller_b"],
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
