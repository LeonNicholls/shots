"""
archetypes/monologue_solo_outdoor.py
=====================================

Outdoor variant of monologue_solo. Single character speaking with
environmental context behind them — fields, ocean, mountain, urban
skyline. Significantly different lighting (full natural daylight,
golden hour, blue hour) and camera options (longer lenses for
landscape compression).

Layout (top-down, +Y forward — character faces south or 3/4 toward
camera; environment dominates the frame north of subject):

    [environment dressing — distant trees, pole, etc.]
                       │
                  ACTOR_A (solo)
                       │
                  [ground plane]

Critical for the historical-parallels format where outdoor narration
over landscape is a recurring beat.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy,
    apply_lighting_preset, snap_world,
    make_mat, make_plane,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_monologue_camera, USE_FOR, make_camera,
)


META = {
    "archetype_id": "monologue_solo_outdoor",
    "version":      "1.0.0",
    "description":  "Single character speaking outdoors with environmental "
                    "context. Natural daylight or golden-hour lighting. "
                    "Long lenses available for landscape compression. "
                    "Heavily relevant for narrator-driven historical-"
                    "parallels formats.",
    "num_actors":   1,
    "lighting_preset": "natural_daylight",
    "room_size_m":  [16.0, 16.0, 8.0],   # large open envelope, no walls
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_standing_1p",
    "num_actors": 1,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "standing",
            "zone_tags": ["single_standing", "doorway_threshold", "single_dramatic"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
SUBJECT_X      =  0.00
SUBJECT_Y      =  0.00
EYE_HEIGHT     =  1.65   # standing — FALLBACK


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Outdoor "room" — ground plane only, no walls. Sky/horizon is
    # implied by lighting. Far props (trees, fence) provide environmental
    # depth cues for medium and long-lens compositions.
    ground_mat = make_mat("mat_ground", (0.42, 0.40, 0.32, 1.0))
    make_plane("Ground", (rw * 1.5, rd * 1.5), (0, 0, 0), (0, 0, 0), ground_mat)

    # 2. Lighting — natural daylight (sun + sky)
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props — environmental dressing only (parallax, depth).
    fixed = []

    # Distant tree line behind subject (north — visible in frontal MCUs/CUs)
    tree_a = append_asset(props_lib, "tree", "TREE_BG_01",
                          (-3.0, 5.5, 0))
    if tree_a is not None:
        fixed.append({"id": "TREE_BG_01", "asset_id": "tree",
                      "location": [-3.0, 5.5, 0]})
    tree_b = append_asset(props_lib, "tree", "TREE_BG_02",
                          (3.5, 6.5, 0))
    if tree_b is not None:
        fixed.append({"id": "TREE_BG_02", "asset_id": "tree",
                      "location": [3.5, 6.5, 0]})
    tree_c = append_asset(props_lib, "tree", "TREE_BG_03",
                          (-5.5, 7.0, 0))
    if tree_c is not None:
        fixed.append({"id": "TREE_BG_03", "asset_id": "tree",
                      "location": [-5.5, 7.0, 0]})

    # Distant fence post / lamp post — anchors the eye in profile shots
    post = append_asset(props_lib, "lamp_post", "POST_01",
                        (4.0, -1.5, 0))
    if post is not None:
        fixed.append({"id": "POST_01", "asset_id": "lamp_post",
                      "location": [4.0, -1.5, 0]})

    # 4. Actor — standing, facing south (toward camera) by default.
    # yaw=180 means actor's forward direction is -Y; works well with
    # cameras placed to the south (+Y_camera < 0) facing north.
    # yaw is set by stand_actor: face_target south of subject = audience.
    actors = []
    actor_a = append_asset(props_lib, "character_standing", "ACTOR_A",
                           (SUBJECT_X, SUBJECT_Y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.8),
                             (SUBJECT_X, SUBJECT_Y, 0.9))
    a_data = stand_actor(actor_a, location=(SUBJECT_X, SUBJECT_Y, 0),
                          face_target=(SUBJECT_X, SUBJECT_Y - 5.0),
                          posture="standing")
    actors.append({"id": "ACTOR_A", "asset_id": "character_standing",
                   "default_position": "subject",
                   "required": True, "posture": "standing"})

    # 5. No hero props — subject is the entire focus.
    hero_props = []

    # 6. Cameras
    cameras = []

    eye_world = snap_world(actor_a, "eye") if not actor_a.get("is_proxy") else None
    EYE_Z = eye_world.z if eye_world else EYE_HEIGHT
    eye = (SUBJECT_X, SUBJECT_Y, EYE_Z)

    # WIDE establishing — long lens compresses subject against landscape
    # for the signature historical-parallels shot. 135mm at 8m flattens
    # background trees against the figure.
    cam_wide = make_camera(
        "CAM_environmental_wide",
        location=(SUBJECT_X, SUBJECT_Y - 8.0, EYE_Z + 0.10),
        target=eye,
        lens_mm=135.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["transition"],
        hide=[], clean=True,
    )
    cameras.append({"name": cam_wide.name, "type": "WS",
                    "use_for": list(USE_FOR["master"] + ["transition"]),
                    "hide": [], "clean": True,
                    "lens_mm": cam_wide.data.lens})

    # WS short — 35mm wide showing more environment around figure
    cam_ws_wide = make_camera(
        "CAM_environmental_short",
        location=(SUBJECT_X - 1.5, SUBJECT_Y - 3.5, EYE_Z + 0.20),
        target=eye,
        lens_mm=35.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["establishing"],
        hide=[], clean=True,
    )
    cameras.append({"name": cam_ws_wide.name, "type": "WS",
                    "use_for": list(USE_FOR["master"] + ["establishing"]),
                    "hide": [], "clean": True,
                    "lens_mm": cam_ws_wide.data.lens})

    # MS — medium shot, 50mm at ~3m
    add_monologue_camera("CAM_ms_centered",
                         location=(SUBJECT_X, SUBJECT_Y - 3.0, EYE_Z),
                         target=eye,
                         shot_type="MS", kind="monologue_frontal",
                         lens_mm=50.0,
                         cameras_out=cameras)

    # MCU centered — 85mm at ~2m. Background trees softly compressed.
    add_monologue_camera("CAM_mcu_centered",
                         location=(SUBJECT_X, SUBJECT_Y - 2.0, EYE_Z),
                         target=eye,
                         shot_type="MCU", kind="monologue_frontal",
                         lens_mm=85.0,
                         cameras_out=cameras)

    # MCU 3/4 left — camera off to subject's right, capturing left
    # side of face. 85mm at ~2.2m.
    add_monologue_camera("CAM_mcu_3q_left",
                         location=(SUBJECT_X - 1.0, SUBJECT_Y - 1.8, EYE_Z),
                         target=eye,
                         shot_type="MCU", kind="monologue_3q",
                         lens_mm=85.0,
                         cameras_out=cameras)

    # MCU 3/4 right — mirror.
    add_monologue_camera("CAM_mcu_3q_right",
                         location=(SUBJECT_X + 1.0, SUBJECT_Y - 1.8, EYE_Z),
                         target=eye,
                         shot_type="MCU", kind="monologue_3q",
                         lens_mm=85.0,
                         cameras_out=cameras)

    # CU centered — 85mm at ~1.3m. Tight emotional beat.
    add_monologue_camera("CAM_cu_centered",
                         location=(SUBJECT_X, SUBJECT_Y - 1.3, EYE_Z),
                         target=eye,
                         shot_type="CU", kind="monologue_eyes",
                         lens_mm=85.0,
                         cameras_out=cameras)

    # Profile L — pure side, subject as silhouette against landscape.
    # 85mm at 1.8m east of subject.
    cam_pl = make_camera(
        "CAM_profile_left",
        location=(SUBJECT_X + 1.8, SUBJECT_Y, EYE_Z),
        target=eye,
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["profile"],
        hide=[], clean=True,
    )
    cameras.append({"name": cam_pl.name, "type": "MCU",
                    "use_for": list(USE_FOR["profile"]),
                    "hide": [], "clean": True,
                    "lens_mm": cam_pl.data.lens})

    # Profile R — mirror.
    cam_pr = make_camera(
        "CAM_profile_right",
        location=(SUBJECT_X - 1.8, SUBJECT_Y, EYE_Z),
        target=eye,
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["profile"],
        hide=[], clean=True,
    )
    cameras.append({"name": cam_pr.name, "type": "MCU",
                    "use_for": list(USE_FOR["profile"]),
                    "hide": [], "clean": True,
                    "lens_mm": cam_pr.data.lens})

    # Low-angle heroic — camera below subject's chest, looking up.
    # The "hero of the narrative" framing for monumental moments.
    cam_low = make_camera(
        "CAM_low_heroic",
        location=(SUBJECT_X, SUBJECT_Y - 1.8, 0.45),
        target=(SUBJECT_X, SUBJECT_Y, EYE_Z + 0.10),
        lens_mm=35.0, shot_type="MS",
        use_for=["heroic", "monologue", "establishing"],
        hide=[], clean=True,
    )
    cameras.append({"name": cam_low.name, "type": "MS",
                    "use_for": ["heroic", "monologue", "establishing"],
                    "hide": [], "clean": True,
                    "lens_mm": cam_low.data.lens})

    # High-angle reflective — looking down on subject. Subject diminished
    # against the landscape, used for contemplative or reflective beats.
    cam_high = make_camera(
        "CAM_high_reflective",
        location=(SUBJECT_X + 0.50, SUBJECT_Y - 2.5, EYE_Z + 1.50),
        target=eye,
        lens_mm=50.0, shot_type="MS",
        use_for=["vulnerable", "internal_moment", "transition"],
        hide=[], clean=True,
    )
    cameras.append({"name": cam_high.name, "type": "MS",
                    "use_for": ["vulnerable", "internal_moment", "transition"],
                    "hide": [], "clean": True,
                    "lens_mm": cam_high.data.lens})

    # Behind-subject "looking out at landscape" — subject in lower frame
    # (back of head/shoulders), the environment is the subject. Used for
    # voice-over framing and mythic-narrative beats.
    cam_pov_landscape = make_camera(
        "CAM_subject_back_to_landscape",
        location=(SUBJECT_X + 0.50, SUBJECT_Y - 1.2, EYE_Z + 0.20),
        target=(SUBJECT_X, SUBJECT_Y + 5.0, EYE_Z - 0.10),
        lens_mm=35.0, shot_type="WS",
        use_for=["transition", "establishing", "internal_moment"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_pov_landscape.name, "type": "WS",
                    "use_for": ["transition", "establishing", "internal_moment"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_pov_landscape.data.lens})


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
