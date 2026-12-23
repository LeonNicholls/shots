"""
archetypes/threshold_2p.py
==========================

Two characters at a doorway/threshold. One inside, one in/at the
threshold. The dramatic point is whether someone crosses a line —
refusals, departures, returns, intrusions, "you can't come in",
"please come in", "I'm not going with you".

Layout (top-down, +Y north — interior is +Y, exterior is -Y):

       ┌─────────────────┐     <- north wall (interior)
       │                 │
       │     ACTOR_A     │     <- inside, faces -Y (toward door)
       │       ▼         │
       │                 │
    ┌──┤ ╱     DOOR     ╲├──┐
    │  │═══════════════════│ │  <- threshold/wall break
    │  │                 │ │ │
    │  │     ACTOR_B     │ │ │  <- in threshold or just outside,
    │  │       ▲         │ │ │     faces +Y (toward A)
    │  │                 │ │ │
    └──┴─────────────────┴─┘
                                <- exterior is -Y

Suited for: refusals, departures, returns, the "leaving for good" beat,
unwanted intrusions, the "let me in / no" exchange.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert_smart, add_insert, USE_FOR, make_camera,
    add_cu_pair_smart, add_mcu_pair_smart, add_ots_pair_smart,
)


META = {
    "archetype_id": "threshold_2p",
    "version":      "2.0.0",
    "description":  "Two characters at a doorway: one inside, one at the "
                    "threshold or outside. The dramatic point is whether "
                    "someone crosses the line. Suited for refusals, "
                    "departures, returns, intrusions, 'you can't come in'.",
    "num_actors":   2,
    "lighting_preset": "warm_practical",
    "room_size_m":  [5.0, 7.0, 3.0],   # depth includes both interior and a strip of exterior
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
            "zone_tags": ["single_standing", "doorway_threshold"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "doorway_threshold"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": ["ground_surface"],
}

# --- Geometry constants ---
# Threshold (doorway) at y=0. Interior is +Y, exterior is -Y.
DOOR_Y           =  0.00
DOOR_WIDTH       =  0.95
WALL_THICKNESS   =  0.20
INTERIOR_ACTOR_Y =  1.20    # ACTOR_A inside, north of door
EXTERIOR_ACTOR_Y = -0.40    # ACTOR_B at threshold (just outside)
EYE_HEIGHT       =  1.65    # standing — FALLBACK


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — but only build the INTERIOR walls (north half).
    # The exterior side has no full room shell; just floor extends out.
    # This is a simplified threshold — the wall containing the door is
    # the south wall of the interior room.
    build_room_shell(rw, rd, rh,
                     floor_color=(0.42, 0.32, 0.24, 1.0),
                     wall_color=(0.78, 0.72, 0.62, 1.0),
                     ceiling_color=(0.92, 0.88, 0.82, 1.0))

    # 2. Lighting — warm interior + slight cool spill from "outside"
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Door frame at y=0 — the threshold itself
    door_frame = append_asset(props_lib, "door_frame", "DOOR_FRAME",
                              (0, DOOR_Y, 0), yaw_deg=0)
    if door_frame is None:
        # Proxy: a flat panel with door-shaped opening implied by its
        # absence at the actual placement.
        door_frame = make_proxy("DOOR_FRAME",
                                (DOOR_WIDTH + 0.4, WALL_THICKNESS, 2.10),
                                (0, DOOR_Y, 1.05),
                                color=(0.6, 0.5, 0.4, 1.0))
    fixed.append({"id": "DOOR_FRAME", "asset_id": "door_frame",
                  "location": [0, DOOR_Y, 0]})

    # Door (open, swung inward — visual cue that A let B approach but
    # hasn't decided whether to invite in yet). yaw=95 swings the door
    # just past perpendicular to the wall, which both reads as "fully
    # open" and keeps the line of sight between actor A (y=+1.20) and
    # actor B (y=-0.40) at x=0 clear. yaw=45 (the previous value) put
    # the door tip at world (0.13, 0.61), exactly where that line of
    # sight passes — so the two characters couldn't see each other.
    door = append_asset(props_lib, "door", "DOOR_01",
                        (-DOOR_WIDTH/2, DOOR_Y, 0), yaw_deg=95)
    if door is not None:
        fixed.append({"id": "DOOR_01", "asset_id": "door",
                      "location": [-DOOR_WIDTH/2, DOOR_Y, 0],
                      "yaw_deg": 95})

    # Hallway dressing visible behind A — anchors the interior.
    # Coat rack or hallway_table on the interior side.
    coat_rack = append_asset(props_lib, "coat_rack", "COAT_RACK",
                             (-rw/2 + 0.4, rd/2 - 0.4, 0))
    if coat_rack is not None:
        fixed.append({"id": "COAT_RACK", "asset_id": "coat_rack",
                      "location": [-rw/2 + 0.4, rd/2 - 0.4, 0]})

    # Porch light (or interior practical near door) — single warm source
    porch_lamp = append_asset(props_lib, "wall_sconce", "PORCH_LAMP",
                              (rw/2 - 0.30, DOOR_Y + 0.10, 1.95),
                              yaw_deg=270)
    if porch_lamp is not None:
        fixed.append({"id": "PORCH_LAMP", "asset_id": "wall_sconce",
                      "location": [rw/2 - 0.30, DOOR_Y + 0.10, 1.95],
                      "yaw_deg": 270})

    # 4. Actors — both standing, facing each other across the threshold.
    actors = []

    actor_a = append_asset(props_lib, "character_standing", "ACTOR_A",
                           (0, INTERIOR_ACTOR_Y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.8),
                             (0, INTERIOR_ACTOR_Y, 0.9))

    actor_b = append_asset(props_lib, "character_standing", "ACTOR_B",
                           (0, EXTERIOR_ACTOR_Y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.8),
                             (0, EXTERIOR_ACTOR_Y, 0.9))

    a_data = stand_actor(actor_a, location=(0, INTERIOR_ACTOR_Y, 0),
                          face_target=actor_b, posture="standing")
    b_data = stand_actor(actor_b, location=(0, EXTERIOR_ACTOR_Y, 0),
                          face_target=actor_a, posture="standing")

    actors.append({"id": "ACTOR_A", "asset_id": "character_standing",
                   "default_position": "interior",
                   "role_hint": "inside",
                   "required": True, "posture": "standing"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_standing",
                   "default_position": "threshold",
                   "role_hint": "outside",
                   "required": True, "posture": "standing"})

    # 5. Hero props — up to 2 distinct prop slots.
    # HERO_PROP_1: in B's hand (surface None)
    # HERO_PROP_2: placed on the ground near B's feet
    hero_props = []

    # Determine doorstep/ground Z surface height dynamically for HERO_PROP_2
    prop_z = 0.0
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("ground_") or sn.startswith("floor_") or sn.startswith("step_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                # Distance to B's position
                dist = ((wt.x - 0.0)**2 + (wt.y - EXTERIOR_ACTOR_Y)**2) ** 0.5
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
                print(f"  📏 Threshold ground surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    hand_r_b = snap_world(actor_b, "hand_r") if not actor_b.get("is_proxy") else None
    if hand_r_b is None:
        hand_r_b = (0.23, EXTERIOR_ACTOR_Y + 0.20, 0.93)
    h1_xyz = tuple(hand_r_b)
    h2_xyz = (0.15, EXTERIOR_ACTOR_Y + 0.15, prop_z)

    _PROP_CONFIGS = [
        ("HERO_PROP_1", h1_xyz, "small_package", "small_held_object", None, [0.20, 0.20]),
        ("HERO_PROP_2", h2_xyz, "small_package", "small_held_object", "DOOR_FRAME.surface", [0.15, 0.15]),
    ]

    for slot_id, xyz, default_asset, category, surface, def_loc in _PROP_CONFIGS:
        prop_obj = append_asset(props_lib, default_asset, slot_id, xyz)
        if prop_obj is None:
            prop_obj = make_proxy(slot_id, (0.20, 0.20, 0.15), xyz)
        hero_props.append({
            "id": slot_id,
            "asset_id": default_asset,
            "default_asset": default_asset,
            "surface": surface,
            "category": category,
            "required": False,
            "default_location": def_loc
        })

    # 6. Cameras
    cameras = []

    EYE_Z_A = a_data["eye"].z
    EYE_Z_B = b_data["eye"].z

    eye_a = (a_data["eye"].x, a_data["eye"].y, EYE_Z_A)
    eye_b = (b_data["eye"].x, b_data["eye"].y, EYE_Z_B)

    # Master from EXTERIOR — the "knock on the door" composition.
    # Camera south of door, low-ish, both in frame with door visible.
    add_master_smart(a_data, b_data, offset_x=2.0, offset_y=EXTERIOR_ACTOR_Y - 1.8, z=1.55, target_x=0, target_y=DOOR_Y + 0.4, target_z=EYE_Z_A - 0.10, name="CAM_master_exterior",
               lens_mm=35.0,
               cameras_out=cameras)

    # Master from INTERIOR — the "what A sees from inside" composition.
    # Camera north of A, looking south past A toward the threshold.
    cam_master_int = make_camera(
        "CAM_master_interior",
        location=(-1.5, INTERIOR_ACTOR_Y + 1.5, 1.85),
        target=(0, DOOR_Y, EYE_Z_B),
        lens_mm=35.0, shot_type="WS",
        use_for=USE_FOR["master"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_master_int.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]),
                    "hide": [], "clean": False,
                    "lens_mm": cam_master_int.data.lens})

    # MCU pair — distance ~1.2m, 50mm.
    add_mcu_pair_smart(a_data, b_data,
                      distance_m=1.2, dirty_lateral=0.25,
                      lens_mm=50.0, cameras_out=cameras)

    # CU pair — distance ~0.7m, 50mm (tight-space rule).
    add_cu_pair_smart(a_data, b_data,
                     distance_m=0.7, lens_mm=50.0,
                     cameras_out=cameras)

    # OTS pair — eyeline-based. Lens auto-selects from separation
    # (1.6m → 50mm), SHOULDER_DROP automatic from "standing" (0.18).
    add_ots_pair_smart(a_data, b_data, cameras_out=cameras)

    # Threshold-frames-both — signature shot for this archetype.
    # Camera positioned to the side, both actors framed within the
    # doorway aperture. Captures the "boundary between them" visually.
    cam_threshold = make_camera(
        "CAM_threshold_frame",
        location=(rw/2 - 0.50, DOOR_Y, EYE_Z_A - 0.05),
        target=(-rw/2 + 0.50, DOOR_Y, EYE_Z_A - 0.05),
        lens_mm=50.0, shot_type="MS",
        use_for=["establishing", "intimate", "confrontation"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_threshold.name, "type": "MS",
                    "use_for": ["establishing", "intimate", "confrontation"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_threshold.data.lens})

    # Low-angle on B — supplicant/intruder framing
    cam_low_b = make_camera(
        "CAM_low_b",
        location=(0, EXTERIOR_ACTOR_Y - 0.6, 0.50),
        target=eye_b,
        lens_mm=35.0, shot_type="MCU",
        use_for=["confrontation", "vulnerable"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_low_b.name, "type": "MCU",
                    "use_for": ["confrontation", "vulnerable"],
                    "hide": ["ACTOR_A:render+shadow"], "clean": True,
                    "lens_mm": cam_low_b.data.lens})

    # High-angle on B — gatekeeper's POV (over A's perspective looking down)
    cam_high_b = make_camera(
        "CAM_high_b",
        location=(0.30, EXTERIOR_ACTOR_Y + 0.30, EYE_Z_A + 0.15),
        target=(eye_b[0], eye_b[1], eye_b[2] - 0.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=["heroic", "confrontation"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_high_b.name, "type": "MCU",
                    "use_for": ["heroic", "confrontation"],
                    "hide": ["ACTOR_A:render+shadow"], "clean": True,
                    "lens_mm": cam_high_b.data.lens})

    # INSERT — one camera per hero prop slot, each aimed at the specific prop.
    mid_y = (a_data["eye"].y + b_data["eye"].y) / 2
    h1_offset_y = h1_xyz[1] - mid_y
    h2_offset_y = h2_xyz[1] - mid_y

    add_insert_smart(a_data, b_data,
                     offset_x=h1_xyz[0], offset_y=h1_offset_y, z=h1_xyz[2] + 0.35,
                     target_x=h1_xyz[0], target_y=h1_offset_y, target_z=h1_xyz[2],
                     name="CAM_insert_hero_1",
                     lens_mm=85.0,
                     cameras_out=cameras)

    add_insert_smart(a_data, b_data,
                     offset_x=h2_xyz[0], offset_y=h2_offset_y, z=h2_xyz[2] + 0.45,
                     target_x=h2_xyz[0], target_y=h2_offset_y, target_z=h2_xyz[2],
                     name="CAM_insert_hero_2",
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
