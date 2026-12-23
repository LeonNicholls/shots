"""
archetypes/mexican_standoff_triangular.py
==========================================

Three armed characters at the vertices of a triangle, each pointing a
weapon at the next, forming a closed loop of mutually assured
destruction (A → B → C → A). Peak narrative deadlock — physical
action halts and the conflict moves entirely into eyelines, micro-
expressions, and trigger-finger twitches.

Layout (top-down, +Y north):

                       [A]
                      (0, +1.73)
                       │
                       │ aims at B (SW)
                       ▼
              ←────────┘
              │
              │  ↗ aims at A (NE)
              │
            [B]            [C]
        (-1.50, -0.87) ──→ (+1.50, -0.87)
                  aims at C (E)

The triangle is equilateral with 3.0 m sides — within lethal range
but distant enough that no one can disarm another by lunging. Each
character has the right arm extended forward gripping a pistol; the
gun barrel points at the next character's torso along the loop:

    A → B  (A's gun aims SW)
    B → C  (B's gun aims E)
    C → A  (C's gun aims NE)

Distinct from `crowd_protagonist`:
    - 3 actors in deliberate triangular geometry, not "1 + N"
    - All three are equally weighted dramatic subjects
    - Triangular eyeline pattern (each looks at one specific
      opponent) breaks the standard 180° rule of cinematography

Coverage philosophy:
    - WIDE master — establishes the triangular geography. Mandatory
      because the eyeline pattern only reads if the audience knows
      who's pointing at whom
    - LOW-ANGLE TRIO — from below the action axis, all three actors
      towering over the lens. The mythic / inevitable register
    - OTS A→B / B→C / C→A — over each shooter's shoulder, looking
      down their gun barrel at the target. The "from the threatener's
      POV" coverage. Three of these for the three legs of the loop
    - MCU clean on each — captured from the AIM LINE of their
      threatener (camera 60% along threatener-to-target line, looking
      back at threatener). The threatener faces camera with gun
      pointed roughly toward viewer — iconic "down the barrel" frontal
    - CAM_cu_a_clean, CAM_cu_b_clean, CAM_cu_c_clean: Close-Up of each
      actor, 80% along the aim line, 50mm lens

DESIGN NOTES:
    - Uses `character_standing_aiming` (NEW asset) — right arm
      extended forward, pistol in hand. Arm is in fixed pose; the
      direction of aim follows the actor's yaw (set by face_target).
    - Gun barrel is a simple slide+grip silhouette. Veo will render
      a recognizable firearm at video-generation time. The static
      reference frame just needs the unambiguous gun-shape.
    - Triangle is equilateral with 3 m sides. Game-theory analysis
      in legitimate Mexican-standoff scenarios cares about WHO
      shoots first, but the geometry is the same regardless.
    - Lighting preset: `golden_hour` (warm low sun + cool sky shadow).
      Matches the Western-cinema register the archetype most often
      lives in. Scripts wanting noir/night/industrial override at
      scene-realization time.
    - Outdoor open ground — like rooftop_edge_confrontation and
      crowd_protagonist, no walls. The dramatic content IS the
      triangle geometry; environmental context (graveyard, alley,
      warehouse) is downstream interpretation.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy,
    make_plane, make_mat,
    apply_lighting_preset,
    snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from ._camera_kit import (
    add_master, USE_FOR, make_camera,
)


META = {
    "archetype_id": "mexican_standoff_triangular",
    "version":      "1.0.0",
    "description":  "Three armed characters at the vertices of a "
                    "triangle, each aiming at the next. Closed loop "
                    "of mutually assured destruction. Peak narrative "
                    "deadlock — eye contact and micro-expressions "
                    "carry the entire scene.",
    "num_actors":   3,
    "min_actors":   3,    # the geometry collapses without all three
    "lighting_preset": "golden_hour",
    "room_size_m":  [10.0, 10.0, 4.0],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "triangular_standing_3p",
    "num_actors": 3,
    "arrangement": "triangular",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "standing",
            "zone_tags": ['single_standing', 'face_to_face_OTS_2P'],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ['single_standing', 'face_to_face_OTS_2P'],
            "face_target": "ACTOR_A",
        },
        {
            "slot_id": "ACTOR_C",
            "posture": "standing",
            "zone_tags": ['single_standing', 'face_to_face_OTS_2P'],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Triangle geometry (equilateral, 3.0m sides, centered on origin) ---
# Vertex angles: A at top (90°), B at lower-left (210°), C at lower-right (330°)
TRIANGLE_R = 1.732    # circumradius for 3.0m sides (= side / √3)

ACTOR_A_POS = (0.0,                        +TRIANGLE_R,            0)
ACTOR_B_POS = (-TRIANGLE_R * math.cos(math.radians(30)),
               -TRIANGLE_R * math.sin(math.radians(30)), 0)    # ≈ (-1.50, -0.87, 0)
ACTOR_C_POS = (+TRIANGLE_R * math.cos(math.radians(30)),
               -TRIANGLE_R * math.sin(math.radians(30)), 0)    # ≈ (+1.50, -0.87, 0)

# Aim-loop: A → B, B → C, C → A
LOOP = [
    ("ACTOR_A", ACTOR_A_POS, "ACTOR_B", ACTOR_B_POS),
    ("ACTOR_B", ACTOR_B_POS, "ACTOR_C", ACTOR_C_POS),
    ("ACTOR_C", ACTOR_C_POS, "ACTOR_A", ACTOR_A_POS),
]


def _ots_camera_for(actor_pos, target_pos,
                    lateral=0.21, behind=0.30, lift_z=0.12,
                    shoulder_z=1.53):
    """Camera position behind the actor's RIGHT shoulder, in line
    with the actor's aim direction. The actor's right shoulder
    appears as foreground occlusion; the gun extends into the
    middle ground; the target is centered downrange."""
    dx = target_pos[0] - actor_pos[0]
    dy = target_pos[1] - actor_pos[1]
    fwd_len = math.hypot(dx, dy)
    fx, fy = dx / fwd_len, dy / fwd_len
    # Right of forward (CW from above): (fy, -fx)
    rx, ry = fy, -fx
    # Right shoulder world position
    sx = actor_pos[0] + lateral * rx
    sy = actor_pos[1] + lateral * ry
    # Camera: shoulder + behind_offset * (-forward) + lift
    cx = sx - behind * fx
    cy = sy - behind * fy
    cz = shoulder_z + lift_z
    return (cx, cy, cz)


def _mcu_from_aim_line(threatener_pos, target_pos,
                       fraction=0.6, height=1.65):
    """Camera positioned along the threatener-to-target line at
    `fraction` from threatener toward target. The threatener appears
    facing the camera (their aim direction is roughly toward viewer)
    — the iconic 'looking down the barrel' frontal MCU."""
    cx = threatener_pos[0] + fraction * (target_pos[0] - threatener_pos[0])
    cy = threatener_pos[1] + fraction * (target_pos[1] - threatener_pos[1])
    cz = height
    return (cx, cy, cz)


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Outdoor "room" — ground plane only, no walls
    ground_mat = make_mat("mat_ground", (0.45, 0.42, 0.36, 1.0),
                          roughness=0.85)
    make_plane("Ground",
               (rw * 1.5, rd * 1.5),
               (0, 0, 0), (0, 0, 0),
               ground_mat)

    # 2. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. No fixed props — the triangle is the dramatic content
    fixed = []

    # 4. Actors — each aims at the next in the loop
    actors     = []
    actor_data = {}

    actor_specs = [
        ("ACTOR_A", ACTOR_A_POS, ACTOR_B_POS, "north_vertex"),
        ("ACTOR_B", ACTOR_B_POS, ACTOR_C_POS, "southwest_vertex"),
        ("ACTOR_C", ACTOR_C_POS, ACTOR_A_POS, "southeast_vertex"),
    ]

    for actor_id, actor_pos, target_pos, position_label in actor_specs:
        actor = append_asset(props_lib, "character_standing_aiming",
                             actor_id, actor_pos)
        if actor is None:
            actor = make_proxy(actor_id, (0.6, 0.7, 1.85),
                               (actor_pos[0], actor_pos[1], 0.93))
        # face_target = target's CHEST (center mass) at z=1.40 — the
        # natural gun-aim point. The actor's body rotates to face
        # this; the gun (locally extended in +Y) thus points at
        # target chest.
        a_data = stand_actor(
            actor,
            location=actor_pos,
            face_target=(target_pos[0], target_pos[1], 1.40),
            posture="standing")
        actor_data[actor_id] = a_data
        actors.append({
            "id": actor_id,
            "asset_id": "character_standing_aiming",
            "default_position": position_label,
            "role_hint": "armed_combatant",
            "required": True,
            "posture": "standing_aiming",
        })

    # 5. No hero props
    hero_props = []

    # 6. Cameras
    cameras = []

    # --- CAM_master_wide: from south, eye level, shows full
    # triangle. B and C in foreground (closer to camera), A in
    # background. Triangular composition.
    #
    # Distance from (0, -3.5, 1.65) to (0, 0, 1.50): ≈3.85m.
    # 35mm vertical: 2.23m, horizontal 3.96m. Triangle base
    # (B to C, 3.0m wide) fits with 0.48m margin each side.
    cam_master = make_camera(
        "CAM_master_wide",
        location=(0, -3.5, 1.65),
        target=(0, 0, 1.50),
        lens_mm=35.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["triangular_geometry",
                                     "eyeline_loop"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_master.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]) +
                               ["triangular_geometry",
                                "eyeline_loop"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_master.data.lens})

    # --- CAM_low_angle_trio: south of triangle, very low (knee
    # height), wide angle. All three actors towering above the lens.
    # The mythic / inevitable register — Sergio Leone's graveyard.
    #
    # Camera at (0, -2.5, 0.30). Target (0, 0, 1.50). Distance
    # ≈2.85m. 24mm vertical: 2.40m. Captures B and C in foreground
    # at frame edges with A as far background figure.
    cam_low = make_camera(
        "CAM_low_angle_trio",
        location=(0, -2.5, 0.30),
        target=(0, 0, 1.50),
        lens_mm=24.0, shot_type="WS",
        use_for=USE_FOR["low"] + ["mythic", "triangular_geometry",
                                  "epic_scale"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_low.name, "type": "WS",
                    "use_for": list(USE_FOR["low"]) +
                               ["mythic", "triangular_geometry",
                                "epic_scale"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_low.data.lens})

    # --- OTS triplet: one for each leg of the aim loop. Each
    # camera is behind the shooter's right shoulder, looking past
    # the gun at the target. 70mm at ~3.30m gives 0.95m vertical
    # — MCU on target's chest+head with shooter's arm and gun
    # extending into the foreground.
    ots_specs = [
        ("CAM_ots_a_to_b", ACTOR_A_POS, ACTOR_B_POS, "ACTOR_B"),
        ("CAM_ots_b_to_c", ACTOR_B_POS, ACTOR_C_POS, "ACTOR_C"),
        ("CAM_ots_c_to_a", ACTOR_C_POS, ACTOR_A_POS, "ACTOR_A"),
    ]
    for cam_name, shooter_pos, target_pos, target_id in ots_specs:
        cam_xyz = _ots_camera_for(shooter_pos, target_pos)
        target_eye = actor_data[target_id]["eye"]
        cam = make_camera(
            cam_name,
            location=cam_xyz,
            target=(target_eye.x, target_eye.y, target_eye.z - 0.10),
            lens_mm=70.0, shot_type="MCU",
            use_for=USE_FOR["ots"] + ["aim_loop", "triangular_geometry"],
            hide=[], clean=False,
        )
        cameras.append({"name": cam.name, "type": "MCU",
                        "use_for": list(USE_FOR["ots"]) +
                                   ["aim_loop", "triangular_geometry"],
                        "hide": [], "clean": False,
                        "lens_mm": cam.data.lens})

    # --- MCU triplet: clean on each character from the perspective
    # of the OPPONENT pointing at them. Camera 60% along the
    # shooter-to-target aim line, looking back at the shooter.
    # The shooter faces the camera and their gun points roughly
    # toward viewer — the iconic "down the barrel" frontal.
    #
    # Distance ~1.80m from camera to shooter's chest. 70mm vertical
    # 0.52m. MCU framing — head + upper torso. Other two actors
    # are hidden so the frame isolates the threatener cleanly.
    mcu_specs = [
        ("CAM_mcu_a", "ACTOR_A", ACTOR_A_POS, ACTOR_B_POS),
        ("CAM_mcu_b", "ACTOR_B", ACTOR_B_POS, ACTOR_C_POS),
        ("CAM_mcu_c", "ACTOR_C", ACTOR_C_POS, ACTOR_A_POS),
    ]
    for cam_name, shooter_id, shooter_pos, target_pos in mcu_specs:
        cam_xyz = _mcu_from_aim_line(shooter_pos, target_pos)
        shooter_eye = actor_data[shooter_id]["eye"]
        # Hide everyone EXCEPT the shooter for a clean MCU
        hide = [f"{aid}:render+shadow" for aid in actor_data
                if aid != shooter_id]
        cam = make_camera(
            cam_name,
            location=cam_xyz,
            target=(shooter_eye.x, shooter_eye.y, shooter_eye.z - 0.10),
            lens_mm=70.0, shot_type="MCU",
            use_for=USE_FOR["mcu_clean"] + ["from_aim_line",
                                            "down_the_barrel"],
            hide=hide, clean=True,
        )
        cameras.append({"name": cam.name, "type": "MCU",
                        "use_for": list(USE_FOR["mcu_clean"]) +
                                   ["from_aim_line",
                                    "down_the_barrel"],
                        "hide": list(hide), "clean": True,
                        "lens_mm": cam.data.lens})

    # --- CU triplet: clean Close-Up on each character from the perspective
    # of the OPPONENT pointing at them. Camera 80% along the
    # shooter-to-target aim line, looking back at the shooter.
    cu_specs = [
        ("CAM_cu_a_clean", "ACTOR_A", ACTOR_A_POS, ACTOR_B_POS),
        ("CAM_cu_b_clean", "ACTOR_B", ACTOR_B_POS, ACTOR_C_POS),
        ("CAM_cu_c_clean", "ACTOR_C", ACTOR_C_POS, ACTOR_A_POS),
    ]
    for cam_name, shooter_id, shooter_pos, target_pos in cu_specs:
        shooter_eye = actor_data[shooter_id]["eye"]
        cam_xyz = _mcu_from_aim_line(shooter_pos, target_pos, fraction=0.8, height=shooter_eye.z)
        # Hide everyone EXCEPT the shooter for a clean CU
        hide = [f"{aid}:render+shadow" for aid in actor_data
                if aid != shooter_id]
        cam = make_camera(
            cam_name,
            location=cam_xyz,
            target=(shooter_eye.x, shooter_eye.y, shooter_eye.z - 0.08),
            lens_mm=50.0, shot_type="CU",
            use_for=USE_FOR["cu_clean"],
            hide=hide, clean=True,
        )
        cameras.append({"name": cam.name, "type": "CU",
                        "use_for": list(USE_FOR["cu_clean"]),
                        "hide": list(hide), "clean": True,
                        "lens_mm": cam.data.lens})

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
