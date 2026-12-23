"""
archetypes/table_seated_3_to_6p.py
===================================

Generalization of dining_table_4p. Family/group dinner with flexible
slot count (3-6 actors). Long rectangular table; the head-of-table
position carries dramatic weight (matriarch/patriarch).

Layout (top-down, +Y north — long axis along Y):

           ACTOR_A (HEAD, north end)
                ▲
                │
         ┌──────┴──────┐
    ┌────┤  TABLE      ├────┐
    │ C  │             │ D  │   <- north pair
    │    │             │    │
    │ E  │             │ F  │   <- south pair
    └────┤             ├────┘
         └──────┬──────┘
                │
                ▼
           ACTOR_B (FOOT, south end)

Slot model: ACTOR_A is required (head of table); ACTOR_B fills foot.
ACTOR_C through ACTOR_F are optional (long-side seats). Camera
coverage is generated for all 6 positions; the matcher selects only
those targeting filled slots.

Suited for: family drama, ensemble dinner scenes, holiday confrontations,
the "everyone has something to say" beat, the "head of the table calls
the meeting to order" beat.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world, place_seated_on_furniture,
    seat_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert, add_insert_smart, USE_FOR, make_camera,
    add_cu_pair_smart, add_mcu_pair_smart, add_ots_pair_smart,
)


META = {
    "archetype_id": "table_seated_3_to_6p",
    "version":      "1.0.0",
    "description":  "Long rectangular dining table seating 3-6 characters. "
                    "Head-of-table position (ACTOR_A) carries dramatic "
                    "weight. Suited for family drama, ensemble scenes, "
                    "holiday confrontations.",
    "num_actors":   6,    # max; 3-6 are valid actual fills
    "min_actors":   3,
    "lighting_preset": "warm_practical",
    "room_size_m":  [7.0, 8.0, 3.0],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_seated_6p",
    "num_actors": 6,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_ACTOR",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": ["table_surface"],
}

# --- Geometry constants ---
TABLE_LEN_Y      = 2.40   # long axis (north-south)
TABLE_WIDTH_X    = 1.00   # short axis (east-west)
TABLE_HEIGHT     = 0.75
HERO_PROP_Z      = TABLE_HEIGHT + 0.01

# Actor positions (chair offsets from table edges — chair seat in front
# of where actor's hips sit). All actor Y/X are FALLBACKS; if the table
# asset has named seat snaps (seat_head, seat_foot, seat_nw, seat_ne,
# seat_sw, seat_se), those are queried at runtime.
ACTOR_HEAD_Y     =  TABLE_LEN_Y/2 + 0.45    # +1.65: head, north end
ACTOR_FOOT_Y     = -TABLE_LEN_Y/2 - 0.45    # -1.65: foot, south end
ACTOR_LONG_X     =  TABLE_WIDTH_X/2 + 0.40  # +0.90: side seat X offset
ACTOR_NORTH_Y    =  0.55                     # north pair Y position
ACTOR_SOUTH_Y    = -0.55                     # south pair Y position
EYE_HEIGHT       =  1.30   # FALLBACK; queried per-actor


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — warm dining
    build_room_shell(rw, rd, rh,
                     floor_color=(0.40, 0.30, 0.22, 1.0),
                     wall_color=(0.78, 0.70, 0.58, 1.0),
                     ceiling_color=(0.92, 0.88, 0.82, 1.0))

    # 2. Lighting — warm overhead pendant + practicals
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Long dining table at center
    table = append_asset(props_lib, "dining_table_long", "TABLE_01",
                         (0, 0, 0))
    if table is None and not is_environment_skipped():
        table = make_proxy("TABLE_01",
                           (TABLE_WIDTH_X, TABLE_LEN_Y, TABLE_HEIGHT),
                           (0, 0, TABLE_HEIGHT/2))
    if table is not None:
        fixed.append({"id": "TABLE_01", "asset_id": "dining_table_long",
                      "location": [0, 0, 0]})

    # 6 chairs — head, foot, NW, NE, SW, SE.
    # Chairs face the table (yaw based on which side they're on).
    # head chair: north end, faces -Y (south, toward table) → yaw=180
    # foot chair: south end, faces +Y → yaw=0
    # west-side chairs: face +X → yaw=270
    # east-side chairs: face -X → yaw=90
    chair_specs = [
        # (id, position, yaw, slot_role)
        ("CHAIR_HEAD",  (0, ACTOR_HEAD_Y, 0),                          180, "head"),
        ("CHAIR_FOOT",  (0, ACTOR_FOOT_Y, 0),                            0, "foot"),
        ("CHAIR_NW",    (-ACTOR_LONG_X, ACTOR_NORTH_Y, 0),             270, "nw"),
        ("CHAIR_NE",    ( ACTOR_LONG_X, ACTOR_NORTH_Y, 0),              90, "ne"),
        ("CHAIR_SW",    (-ACTOR_LONG_X, ACTOR_SOUTH_Y, 0),             270, "sw"),
        ("CHAIR_SE",    ( ACTOR_LONG_X, ACTOR_SOUTH_Y, 0),              90, "se"),
    ]
    chairs = {}
    for chair_id, loc, yaw, role in chair_specs:
        c = append_asset(props_lib, "dining_chair", chair_id,
                         loc, yaw_deg=yaw)
        if c is None and not is_environment_skipped():
            c = make_proxy(chair_id, (0.45, 0.45, 0.95),
                           (loc[0], loc[1], 0.475))
        chairs[chair_id] = c
        if c is not None:
            fixed.append({"id": chair_id, "asset_id": "dining_chair",
                          "location": list(loc), "yaw_deg": yaw})

    # Pendant light over center of table — atmospheric anchor
    pendant = append_asset(props_lib, "pendant_anchor", "PENDANT",
                           (0, 0, rh - 0.05))
    if pendant is not None:
        fixed.append({"id": "PENDANT", "asset_id": "pendant_anchor",
                      "location": [0, 0, rh - 0.05]})

    # 4. Actors — use smart placement: each actor faces the table center,
    # which auto-derives the correct yaw via `seat_actor`. This eliminates
    # the manual yaw-mirroring logic that was the source of the original
    # 180° flip bug.
    actors = []
    actor_specs = [
        # (id, role_hint, default_position, chair_id, fallback_xy, required)
        ("ACTOR_A", "head_of_table", "head", "CHAIR_HEAD",
         (0, ACTOR_HEAD_Y), True),
        ("ACTOR_B", "foot_of_table", "foot", "CHAIR_FOOT",
         (0, ACTOR_FOOT_Y), True),
        ("ACTOR_C", "guest", "nw", "CHAIR_NW",
         (-ACTOR_LONG_X, ACTOR_NORTH_Y), True),
        ("ACTOR_D", "guest", "ne", "CHAIR_NE",
         (ACTOR_LONG_X, ACTOR_NORTH_Y), False),
        ("ACTOR_E", "guest", "sw", "CHAIR_SW",
         (-ACTOR_LONG_X, ACTOR_SOUTH_Y), False),
        ("ACTOR_F", "guest", "se", "CHAIR_SE",
         (ACTOR_LONG_X, ACTOR_SOUTH_Y), False),
    ]

    # The point everybody looks toward — table center, lifted to roughly
    # eye height of the others across the table.
    TABLE_CENTER = (0.0, 0.0, EYE_HEIGHT)

    actor_data = {}   # id → seat_actor()-returned data dict
    for actor_id, role_hint, default_pos, chair_id, fallback_xy, required in actor_specs:
        chair = chairs[chair_id]
        seat_world = snap_world(chair, "seat") if chair and not chair.get("is_proxy") else None
        xy = (seat_world.x, seat_world.y) if seat_world else fallback_xy

        actor = append_asset(props_lib, "character_seated_at_table",
                             actor_id, (xy[0], xy[1], 0))
        if actor is None:
            actor = make_proxy(actor_id, (0.5, 0.5, 1.4),
                               (xy[0], xy[1], 0.7))

        # seat_actor lifts the actor onto the seat AND sets yaw to face
        # the table center. No more manual yaw derivation.
        a_data = seat_actor(actor, chair,
                            face_target=TABLE_CENTER,
                            posture="seated_at_table")
        actor_data[actor_id] = a_data

        actors.append({"id": actor_id,
                       "asset_id": "character_seated_at_table",
                       "default_position": default_pos,
                       "role_hint": role_hint,
                       "required": required,
                       "posture": "seated_at_table"})

    # 5. Hero props — up to 7 distinct prop slots on table surface.
    hero_props = []

    # Determine table surface Z
    prop_z = HERO_PROP_Z
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("table_") or sn.startswith("desk_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                dist = (wt.x**2 + wt.y**2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_snap = obj
        if best_snap is not None:
            # Find the table top mesh sibling to get its actual surface Z
            snap_base = best_snap.name.rsplit("_C", 1)[0]
            snap_base = snap_base.replace("__snap_", "__")
            top_name = snap_base + "_top"
            top_obj = _bpy.data.objects.get(top_name)
            if top_obj is not None and top_obj.type == 'MESH':
                surface_z = top_obj.matrix_world.translation.z + top_obj.dimensions.z / 2
                prop_z = surface_z + 0.005
                print(f"  📏 Table surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    _PROP_OFFSETS = [
        # (id, (dx, dy), default_asset, category)
        ("HERO_PROP_centerpiece", (0.0,   0.0),   "centerpiece_platter", "vessel"),
        ("HERO_PROP_1",           (0.0,   0.85),  "dining_plate",        "small_object"),
        ("HERO_PROP_2",           (0.0,  -0.85),  "dining_plate",        "small_object"),
        ("HERO_PROP_3",           (-0.35, 0.55),  "dining_plate",        "small_object"),
        ("HERO_PROP_4",           (0.35,  0.55),  "dining_plate",        "small_object"),
        ("HERO_PROP_5",           (-0.35, -0.55), "dining_plate",        "small_object"),
        ("HERO_PROP_6",           (0.35,  -0.55), "dining_plate",        "small_object"),
    ]

    for slot_id, (dx, dy), default_asset, category in _PROP_OFFSETS:
        px = dx
        py = dy
        prop_obj = append_asset(props_lib, default_asset, slot_id,
                                (px, py, prop_z))
        if prop_obj is None:
            dim = (0.40, 0.40, 0.15) if slot_id == "HERO_PROP_centerpiece" else (0.25, 0.25, 0.02)
            prop_obj = make_proxy(slot_id, dim, (px, py, prop_z))
        hero_props.append({
            "id": slot_id,
            "asset_id": default_asset,
            "default_asset": default_asset,
            "surface": "TABLE_01.surface",
            "category": category,
            "required": False,
            "default_location": [dx, dy]
        })

    # 6. Cameras
    cameras = []

    # Average eye Z for wide cameras (computed from actor data)
    eye_zs = [d["eye"].z for d in actor_data.values()]
    EYE_Z_AVG = sum(eye_zs) / len(eye_zs)

    # Master — high corner, capturing entire table
    add_master("CAM_master",
               location=(3.5, -3.8, 2.6),
               target=(0, 0, EYE_Z_AVG - 0.10),
               lens_mm=24.0,
               cameras_out=cameras)

    # End-of-table 2-shot from foot end (looking north toward head).
    eye_a = actor_data["ACTOR_A"]["eye"]
    eye_b = actor_data["ACTOR_B"]["eye"]
    cam_from_foot = make_camera(
        "CAM_from_foot",
        location=(0, ACTOR_FOOT_Y - 1.2, EYE_Z_AVG + 0.05),
        target=(eye_a.x, eye_a.y, eye_a.z),
        lens_mm=35.0, shot_type="MS",
        use_for=["establishing", "dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_from_foot.name, "type": "MS",
                    "use_for": ["establishing", "dialogue_exchange"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_from_foot.data.lens})

    # End-of-table from head end (looking south toward foot).
    cam_from_head = make_camera(
        "CAM_from_head",
        location=(0, ACTOR_HEAD_Y + 1.2, EYE_Z_AVG + 0.05),
        target=(eye_b.x, eye_b.y, eye_b.z),
        lens_mm=35.0, shot_type="MS",
        use_for=["establishing", "dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_from_head.name, "type": "MS",
                    "use_for": ["establishing", "dialogue_exchange"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_from_head.data.lens})

    # Side 2-shot — east side looking west, captures west pair (C, E)
    cam_side_east = make_camera(
        "CAM_2shot_east",
        location=(rw/2 - 1.0, 0, EYE_Z_AVG),
        target=(-ACTOR_LONG_X, 0, EYE_Z_AVG - 0.05),
        lens_mm=35.0, shot_type="MS",
        use_for=["dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_side_east.name, "type": "MS",
                    "use_for": ["dialogue_exchange"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_side_east.data.lens})

    # MCU for each filled slot — clean (other actors hidden by render+shadow).
    # Camera computed from actor's facing direction: eye + facing * 1.4.
    # No more case-by-case "head faces south so subtract 1.4 from y" — the
    # smart actor_data dict carries the facing vector.
    MCU_DISTANCE = 1.4
    for actor_id, a_data in actor_data.items():
        eye = a_data["eye"]
        facing = a_data["facing"]
        cam_pos = (eye.x + facing.x * MCU_DISTANCE,
                   eye.y + facing.y * MCU_DISTANCE,
                   eye.z)
        # Hide all other filled actors so the MCU is clean
        hide = [f"{aid}:render+shadow" for aid in actor_data if aid != actor_id]

        cam = make_camera(
            f"CAM_mcu_{actor_id.lower()}_clean",
            location=cam_pos, target=(eye.x, eye.y, eye.z),
            lens_mm=85.0, shot_type="MCU",
            use_for=USE_FOR["mcu_clean"],
            hide=hide, clean=True,
        )
        cameras.append({"name": cam.name, "type": "MCU",
                        "use_for": list(USE_FOR["mcu_clean"]),
                        "hide": list(hide), "clean": True,
                        "lens_mm": cam.data.lens})

    # OTS adjacent-across pairs — the dramatically interesting cross-table
    # confrontations. Three useful pairings on this geometry:
    #   A across B (head vs foot — long view down length, ~3m apart → 85mm)
    #   C across D (NW vs NE — across narrow axis, ~0.6m apart → 35mm)
    #   E across F (SW vs SE — across narrow axis, ~0.6m apart → 35mm)
    #
    # Lens is auto-selected by add_ots_pair_smart based on subject distance.
    # SHOULDER_DROP is automatic from each actor's posture in the data dict
    # ("seated_at_table" → 0.05). This replaces the old SHOULDER_DROP_SEATED
    # constant which had to be remembered manually.
    add_ots_pair_smart(actor_data["ACTOR_A"], actor_data["ACTOR_B"],
                       cameras_out=cameras)
    add_ots_pair_smart(actor_data["ACTOR_C"], actor_data["ACTOR_D"],
                       cameras_out=cameras)
    add_ots_pair_smart(actor_data["ACTOR_E"], actor_data["ACTOR_F"],
                       cameras_out=cameras)

    # Head-of-table emphasis — low-angle looking up at A. Used for
    # "patriarch raises a glass" / "matriarch makes a pronouncement"
    # moments. Camera at chest-of-foot-actor height, looking up at A.
    cam_head_emphasis = make_camera(
        "CAM_head_emphasis",
        location=(0, ACTOR_HEAD_Y - 1.5, 0.85),
        target=(eye_a.x, eye_a.y, eye_a.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=["heroic", "revelation", "confrontation"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_head_emphasis.name, "type": "MCU",
                    "use_for": ["heroic", "revelation", "confrontation"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_head_emphasis.data.lens})

    # INSERT — dynamic cameras for centerpiece and each individual plate
    for slot_id, (dx, dy), _, _ in _PROP_OFFSETS:
        suffix = slot_id.replace("HERO_PROP_", "hero_")
        name = f"CAM_insert_{suffix}"
        add_insert_smart(actor_data["ACTOR_A"], actor_data["ACTOR_B"],
                   offset_x=dx, offset_y=dy, z=prop_z + 0.45,
                   target_x=dx, target_y=dy, target_z=prop_z,
                   name=name,
                   lens_mm=65.0,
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
