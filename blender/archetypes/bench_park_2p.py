"""
archetypes/bench_park_2p.py
============================

Two characters seated outdoors on a park bench, side-by-side. The
outdoor setting gives natural justification for not facing each other
directly — they can look forward at the view while talking.

Layout (top-down, +Y north — bench facing north toward an implied view):

           [trees / horizon / pond — what they look at]

                 ACTOR_A   ACTOR_B
                    ▲         ▲
                    │         │
               ━━━━━━━━━━━━━━━━━━━     <- park bench
                  (faces north)

Suited for: friendship moments, news delivered gently, beats between
major scenes, contemplative dialogue, the "I have something to tell
you" pause, post-funeral reflection, the meet-cute aftermath.

Lighting is heavily situational — golden_hour for emotional warmth,
natural_daylight for clear-eyed honesty, golden_hour for endings.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy,
    apply_lighting_preset, snap_world, place_seated_on_furniture,
    make_mat, make_plane,
    seat_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert_smart, add_insert, USE_FOR, make_camera,
)


META = {
    "archetype_id": "bench_park_2p",
    "version":      "2.0.0",
    "description":  "Two characters seated on a park bench, outdoors, "
                    "side-by-side facing forward toward an implied view. "
                    "Natural justification for not facing each other "
                    "directly. Suited for friendship beats, gentle news, "
                    "reflective conversation.",
    "num_actors":   2,
    "lighting_preset": "golden_hour",
    "room_size_m":  [12.0, 12.0, 6.0],   # large open envelope, no walls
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
            "zone_tags": ["single_seated", "two_shot_seated", "outdoor_seated", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "outdoor_seated", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": ["bench_surface"],
}

# --- Geometry constants ---
BENCH_Y         = 0.05        # bench centerline
BENCH_SEAT_X_A  = -0.45
BENCH_SEAT_X_B  =  0.45
EYE_HEIGHT      =  1.10        # seated; FALLBACK


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Outdoor "room" — just a ground plane, no walls. Sky/horizon is
    # implied by the lighting + camera angles.
    ground_mat = make_mat("mat_grass", (0.30, 0.45, 0.20, 1.0))
    make_plane("Ground", (rw * 1.5, rd * 1.5), (0, 0, 0), (0, 0, 0), ground_mat)

    # 2. Lighting — golden hour by default; alternates available
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props — bench + scenic dressing
    fixed = []

    # Park bench — yaw=0 means cushion-faces-forward direction is +Y (north).
    # We want bench facing north so seated actors look at "the view".
    bench = append_asset(props_lib, "park_bench", "BENCH_01",
                         (0, BENCH_Y, 0), yaw_deg=0)
    if bench is None and not is_environment_skipped():
        bench = make_proxy("BENCH_01", (1.6, 0.5, 0.85),
                           (0, BENCH_Y, 0.425),
                           color=(0.40, 0.30, 0.18, 1.0))
    fixed.append({"id": "BENCH_01", "asset_id": "park_bench",
                  "location": [0, BENCH_Y, 0], "yaw_deg": 0})

    # Trees in background (north of bench, the "view") — anchors gaze
    # direction visually and creates parallax in master.
    tree_a = append_asset(props_lib, "tree", "TREE_01",
                          (-2.5, 4.0, 0))
    if tree_a is not None:
        fixed.append({"id": "TREE_01", "asset_id": "tree",
                      "location": [-2.5, 4.0, 0]})
    tree_b = append_asset(props_lib, "tree", "TREE_02",
                          (3.0, 5.0, 0))
    if tree_b is not None:
        fixed.append({"id": "TREE_02", "asset_id": "tree",
                      "location": [3.0, 5.0, 0]})
    tree_c = append_asset(props_lib, "tree", "TREE_03",
                          (4.5, -0.5, 0))
    if tree_c is not None:
        fixed.append({"id": "TREE_03", "asset_id": "tree",
                      "location": [4.5, -0.5, 0]})

    # Lamp post (for blue_hour/night variants)
    lamp_post = append_asset(props_lib, "lamp_post", "LAMP_POST",
                             (-3.0, -1.5, 0))
    if lamp_post is not None:
        fixed.append({"id": "LAMP_POST", "asset_id": "lamp_post",
                      "location": [-3.0, -1.5, 0]})

    # 4. Actors — both seated, facing north (toward view). They look at
    # the implied landscape, not at each other.
    actors = []

    seat_a_world = snap_world(bench, "seat_left") if bench and not bench.get("is_proxy") else None
    seat_b_world = snap_world(bench, "seat_right") if bench and not bench.get("is_proxy") else None
    seat_a_xy = (seat_a_world.x, seat_a_world.y) if seat_a_world else (BENCH_SEAT_X_A, BENCH_Y)
    seat_b_xy = (seat_b_world.x, seat_b_world.y) if seat_b_world else (BENCH_SEAT_X_B, BENCH_Y)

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

    a_data = seat_actor(actor_a, seat_a_world,
                        face_target=(seat_a_xy[0], seat_a_xy[1] + 5.0),
                        posture="seated")
    b_data = seat_actor(actor_b, seat_b_world,
                        face_target=(seat_b_xy[0], seat_b_xy[1] + 5.0),
                        posture="seated")

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated",
                   "default_position": "bench_left",
                   "required": True, "posture": "seated"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_seated",
                   "default_position": "bench_right",
                   "required": True, "posture": "seated"})

    # 5. Hero props — none needed for this simple setup.
    hero_props = []

    # 6. Cameras
    cameras = []

    EYE_Z_A = a_data["eye"].z
    EYE_Z_B = b_data["eye"].z
    EYE_Z_AVG = (EYE_Z_A + EYE_Z_B) / 2

    eye_a = (seat_a_xy[0], seat_a_xy[1], EYE_Z_A)
    eye_b = (seat_b_xy[0], seat_b_xy[1], EYE_Z_B)

    # Master — wide outdoor with environment as context.
    add_master_smart(a_data, b_data, offset_x=4.5, offset_y=-3.5, z=1.8, target_x=0, target_y=BENCH_Y, target_z=EYE_Z_AVG - 0.10, name="CAM_master",
               lens_mm=28.0,
               cameras_out=cameras, arrangement="side_by_side")

    # Profile 2-shot from west — both in profile, classic "outdoor bench
    # conversation" framing. The sky/landscape forms the background.
    add_two_shot_smart(a_data, b_data, offset_x=-3.5, offset_y=BENCH_Y, z=EYE_Z_AVG, target_x=0.5, target_y=BENCH_Y, target_z=EYE_Z_AVG, name="CAM_2shot_profile",
                 lens_mm=85.0,
                 cameras_out=cameras, arrangement="side_by_side")

    # Frontal 2-shot — camera in front of bench, both faces visible.
    # This is the "what they look at sees" reverse — i.e., POV of the
    # person walking up to the bench.
    add_two_shot_smart(a_data, b_data, offset_x=0, offset_y=BENCH_Y + 2.5, z=EYE_Z_AVG + 0.05, target_x=0, target_y=BENCH_Y, target_z=EYE_Z_AVG, name="CAM_2shot_frontal",
                 lens_mm=50.0,
                 cameras_out=cameras, arrangement="side_by_side")

    # MCU pair — frontal, individual coverage.
    # Camera in front of bench, slightly to one side per actor.
    # Distance ~1.5m, lens 85mm comfortable.
    add_mcu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        a_dirty_pos=(seat_a_xy[0] + 0.15, BENCH_Y + 1.4, EYE_Z_A),
        a_dirty_target=eye_a,
        a_clean_pos=(seat_a_xy[0], BENCH_Y + 1.5, EYE_Z_A),
        a_clean_target=eye_a,
        b_dirty_pos=(seat_b_xy[0] - 0.15, BENCH_Y + 1.4, EYE_Z_B),
        b_dirty_target=eye_b,
        b_clean_pos=(seat_b_xy[0], BENCH_Y + 1.5, EYE_Z_B),
        b_clean_target=eye_b,
        lens_mm=85.0,
        cameras_out=cameras,
    )

    # CU pair — clean, frontal. Distance ~0.8m, 50mm.
    add_cu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        a_pos=(seat_a_xy[0], BENCH_Y + 0.8, EYE_Z_A),
        a_target=eye_a,
        b_pos=(seat_b_xy[0], BENCH_Y + 0.8, EYE_Z_B),
        b_target=eye_b,
        lens_mm=85.0,
        cameras_out=cameras,
    )

    # Profile pair — pure side, captured from the far ends of the bench.
    # Useful for "looking forward, thinking" beats.
    cam_pa = make_camera(
        "CAM_profile_a",
        location=(seat_a_xy[0] - 1.8, BENCH_Y, EYE_Z_A),
        target=eye_a,
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["profile"],
        hide=["ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_pa.name, "type": "MCU",
                    "use_for": list(USE_FOR["profile"]),
                    "hide": ["ACTOR_B:render+shadow"], "clean": True,
                    "lens_mm": cam_pa.data.lens})

    cam_pb = make_camera(
        "CAM_profile_b",
        location=(seat_b_xy[0] + 1.8, BENCH_Y, EYE_Z_B),
        target=eye_b,
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["profile"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam_pb.name, "type": "MCU",
                    "use_for": list(USE_FOR["profile"]),
                    "hide": ["ACTOR_A:render+shadow"], "clean": True,
                    "lens_mm": cam_pb.data.lens})

    # Reverse shot — "what they're looking at". Camera behind the bench,
    # looking north past the actors into the landscape. Both actors as
    # silhouettes/back-of-heads in lower frame; environment dominates.
    cam_pov_view = make_camera(
        "CAM_pov_view",
        location=(0, BENCH_Y - 1.8, EYE_Z_AVG),
        target=(0, BENCH_Y + 5.0, EYE_Z_AVG),
        lens_mm=50.0, shot_type="WS",
        use_for=["transition", "establishing"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_pov_view.name, "type": "WS",
                    "use_for": ["transition", "establishing"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_pov_view.data.lens})

    # Wide environmental — long lens compresses bench against landscape.
    # Used for emotional finale beats.
    cam_env = make_camera(
        "CAM_environmental",
        location=(7.0, BENCH_Y - 1.5, EYE_Z_AVG),
        target=(0, BENCH_Y, EYE_Z_AVG),
        lens_mm=135.0, shot_type="WS",
        use_for=["establishing", "transition"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_env.name, "type": "WS",
                    "use_for": ["establishing", "transition"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_env.data.lens})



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
