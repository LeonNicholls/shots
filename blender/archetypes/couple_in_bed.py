"""
archetypes/couple_in_bed.py
============================

Two characters lying side-by-side in a bed, facing up. The
distinguishing feature is horizontal staging — almost every other
archetype is built around standing or seated bodies, this one is
built around supine bodies with all the dramatic register that
implies. Faces are framed against pillows; the comforter creates
a uniform foreground; eye contact between the actors requires a
head turn rather than a body turn.

Suited for: sleeping, waking, post-coital aftermath, pre-fight
silence, the morning conversation, the night-before-the-funeral,
illness vigil at bedside, or any beat where the dramatic content
is two people lying still while something between them is
unresolved.

Layout (top-down view, +Y axis is foot-of-bed direction):

       HEAD OF BED (-Y)
   ┌─────────────────────────────────┐
   │       ╔════════════════════╗     │   ← headboard (z up to 0.80)
   │       ║      pillow         ║     │
   │       ║  ┌─────┐  ┌─────┐  ║     │   ← heads on pillow (y=-0.78)
   │       ║  │  A  │  │  B  │  ║     │
   │       ╚══│     │══│     │══╝     │   ← shoulders (y=-0.55)
   │          │ A   │  │ B   │        │
   │          │ body│  │ body│        │
   │          ▽▽▽▽▽▽▽▽▽▽▽▽▽▽▽▽▽▽       │   ← comforter coverage starts
   │       (covered under comforter)  │
   │                                  │
   │           feet zone              │   ← feet (y=+0.85)
   │                                  │
   └─────────────────────────────────┘
       FOOT OF BED (+Y)

Both actors lie supine with bodies extending in -Y (head) to +Y
(feet) direction. ACTOR_A is on the LEFT side of the bed (x=-0.40),
ACTOR_B on the RIGHT (x=+0.40). Heads land on the pillow at the
head end of the bed; the comforter drapes over both bodies from
shoulders down.

Distinct from `bedside_intimate`:
    - Both characters in the bed (vs one in bed, one beside)
    - Both supine (vs one upright at bedside)
    - The dramatic geometry is shoulder-to-shoulder symmetry,
      not the asymmetric tending/visiting register

Coverage philosophy:
    - WIDE master from foot of bed — the iconic "looking down the
      bed at the couple" shot. Comforter as foreground horizontal
      band, both faces visible at the head end past the comforter
    - OVERHEAD — top-down on the bed. Both bodies in symmetric
      composition; the geometric stillness of the archetype is
      strongest here
    - SIDE master from the left bedside — both faces in profile
      against pillow, comforter line in foreground
    - 2-SHOT on heads — tight on both heads at pillow level. The
      conversation framing
    - MCU clean A and MCU clean B — individual face coverage from
      adjacent angles. Slight off-axis to avoid camera-on-eye-line
      perpendicular framing
    - CAM_cu_a_clean: Close-Up of A
    - CAM_cu_b_clean: Close-Up of B
    - PROFILE A — A's face in profile from across the bed (B side).
      The "watching them sleep" framing for B's POV equivalent

DESIGN NOTES:
    - Uses bed_queen (existing asset) for bed geometry. Mattress
      surface at z=0.55, pillow at y=-0.70.
    - Uses character_lying_supine (NEW asset) — supine body with
      head extending in -Y, eye gaze direction +Z.
    - Comforter is an inline thin box draped over both bodies from
      shoulders down. Veo will render fabric folds and texture at
      video time; the static reference establishes coverage area
      and silhouette.
    - Lighting preset: soft_intimate. Bedroom lighting is typically
      one practical motivated source (window, bedside lamp, dawn
      through curtains) plus low ambient. Scripts wanting harsher
      morning sun or darker night override at scene-realization.
    - Both actors face yaw=0 (head pointing -Y). face_target is
      irrelevant for supine pose — bodies don't rotate. Head turns
      to look at partner are a render-time concern handled by
      script-driven per-shot pose variants.
"""

import math

from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy,
    build_room_shell, make_box, make_mat,
    apply_lighting_preset,
    snap_world,
    seat_actor,
    set_skip_environment, is_environment_skipped,
)
from ._camera_kit import (
    add_master, USE_FOR, make_camera, add_cu_pair,
)


META = {
    "archetype_id": "couple_in_bed",
    "version":      "1.0.0",
    "description":  "Two characters lying side-by-side in a bed, "
                    "supine, faces against pillows, comforter draped "
                    "over both. Suited for sleeping, waking, post-"
                    "coital aftermath, pre-fight silence, vigil — any "
                    "beat where the dramatic content is two people "
                    "lying still with something unresolved.",
    "num_actors":   2,
    "min_actors":   1,    # solo-in-bed is also a valid configuration
    "lighting_preset": "soft_intimate",
    "room_size_m":  [4.0, 4.0, 2.6],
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
            "zone_tags": ["single_seated", "two_shot_seated", "at_bedside", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "at_bedside", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Bed and bedroom geometry ---
ROOM_W = 4.0
ROOM_D = 4.0
ROOM_H = 2.6

BED_W = 1.60        # matches bed_queen
BED_D = 2.00        # matches bed_queen
MATTRESS_TOP_Z = 0.55    # frame_h (0.30) + mattress_h (0.25)
PILLOW_TOP_Z   = 0.65
PILLOW_Y       = -0.70   # bed_queen pillow center y
HEAD_OF_BED_Y  = -1.0    # bed mattress north edge
FOOT_OF_BED_Y  = +1.0    # bed mattress south edge

# Actor positions — hip pivot world coords. Lying side-by-side,
# heads on pillow.
ACTOR_A_HIP = Vector((-0.40, 0.0, MATTRESS_TOP_Z))
ACTOR_B_HIP = Vector((+0.40, 0.0, MATTRESS_TOP_Z))


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Bedroom shell
    build_room_shell(rw, rd, rh,
                     floor_color=(0.45, 0.40, 0.35, 1.0),    # warm wood
                     wall_color=(0.62, 0.58, 0.54, 1.0),     # warm taupe
                     ceiling_color=(0.85, 0.83, 0.80, 1.0))

    # 2. Bed
    bed = append_asset(props_lib, "bed_queen", "Bed", (0, 0, 0))
    if bed is None:
        bed = make_proxy("Bed", (BED_W, BED_D, MATTRESS_TOP_Z),
                         (0, 0, MATTRESS_TOP_Z / 2))

    # 3. Comforter — thick block draping over both bodies from
    # shoulders to past feet. Coverage: y_top (shoulders, y≈-0.55)
    # to y_bot (foot of bed, y=+1.0). Length 1.55. Width matches
    # mattress. Z range: from mattress surface (z=0.55) up past
    # body silhouette top (z=0.77) to z=0.83 — fully covers the
    # body bump rather than barely topping it.
    comforter_mat = make_mat("mat_comforter",
                             (0.65, 0.45, 0.40, 1.0),
                             roughness=0.85)
    COMFORTER_Y_TOP = -0.55
    COMFORTER_Y_BOT = +1.00
    COMFORTER_Y_LEN = COMFORTER_Y_BOT - COMFORTER_Y_TOP    # 1.55
    COMFORTER_Y_CTR = (COMFORTER_Y_TOP + COMFORTER_Y_BOT) / 2    # +0.225
    COMFORTER_THICK = 0.28
    make_box("Comforter",
             (BED_W * 0.98, COMFORTER_Y_LEN, COMFORTER_THICK),
             (0, COMFORTER_Y_CTR,
              MATTRESS_TOP_Z + COMFORTER_THICK / 2),
             comforter_mat)

    fixed = [
        {"id": "Bed", "asset_id": "bed_queen",
         "location": [0, 0, 0]},
        {"id": "Comforter", "asset_id": "_inline_box",
         "location": [0, COMFORTER_Y_CTR,
                      MATTRESS_TOP_Z + COMFORTER_THICK / 2]},
    ]

    # 4. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 5. Actors — both lying supine, heads on pillow
    actors     = []
    actor_data = {}

    actor_specs = [
        ("ACTOR_A", ACTOR_A_HIP, True,  "bed_left"),
        ("ACTOR_B", ACTOR_B_HIP, False, "bed_right"),
    ]

    for actor_id, hip_world, required, position_label in actor_specs:
        actor = append_asset(props_lib, "character_lying_supine",
                             actor_id,
                             (hip_world.x, hip_world.y, 0))
        if actor is None:
            actor = make_proxy(actor_id, (0.5, 1.8, 0.4),
                               (hip_world.x, hip_world.y, 0.65))
        # No face_target — supine actors don't rotate. The eye
        # gaze direction is +Z (up), independent of body yaw.
        adata = seat_actor(actor, hip_world,
                           face_target=None,
                           posture="lying_propped")
        actor_data[actor_id] = adata
        actors.append({
            "id": actor_id, "asset_id": "character_lying_supine",
            "default_position": position_label,
            "role_hint": "bedmate",
            "required": required, "posture": "lying_supine",
        })

    # 6. No hero prop
    hero_props = []

    # 7. Cameras
    cameras = []

    a_eye = actor_data["ACTOR_A"]["eye"]
    b_eye = actor_data["ACTOR_B"]["eye"]

    # --- CAM_master_foot_of_bed: from foot of bed, slightly elevated,
    # looking up the length of the bed at the couple. The iconic
    # "couple in bed" composition. Comforter in foreground, both
    # heads visible at far end past the comforter line.
    #
    # Camera at (0, +1.80, 1.10). Target (0, -0.50, 0.65). Distance
    # ≈2.51m. Aim direction (0, -2.30, -0.45). 35mm vertical 1.45m
    # — captures bed from comforter (z=0.65 + 0.05 = 0.73 top) at
    # bottom of frame to heads (z=0.85 head top) above. Headboard
    # (z=0.80 top) provides natural backdrop.
    cam_master = make_camera(
        "CAM_master_foot_of_bed",
        location=(0, +1.80, 1.10),
        target=(0, -0.50, 0.65),
        lens_mm=35.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["bed_geometry",
                                     "horizontal_staging"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_master.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]) +
                               ["bed_geometry", "horizontal_staging"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_master.data.lens})

    # --- CAM_overhead: top-down view of bed. Both bodies in
    # symmetric composition. The "all the world is the bed" register.
    #
    # Camera at (0, -0.20, 2.40). Aim straight down. Distance 1.85m
    # to target. 18mm vertical at body depth (z=0.65, distance
    # 1.75m): 1.97m. Captures full body length (1.87m head-to-toe).
    #
    # The lens choice matters because the heads sit elevated on
    # pillow (z=0.79) — closer to the camera than the bodies at
    # z=0.65 — so the projected frame is NARROWER at head depth
    # than at body depth. An earlier 24mm lens clipped the heads
    # because at head depth (distance 1.51m) the half-extent
    # (0.64m) couldn't reach the head top at y=-0.92 from camera
    # y=-0.20. 18mm gives 0.91m half-extent at head depth, fitting
    # heads with 0.19m margin.
    cam_overhead = make_camera(
        "CAM_overhead",
        location=(0, -0.20, 2.40),
        target=(0, -0.20, 0.55),
        lens_mm=18.0, shot_type="WS",
        use_for=USE_FOR["master"] + ["overhead",
                                     "symmetric_composition"],
        hide=[], clean=False,
    )
    # Roll 180° around the camera's forward axis (= world Z for a
    # top-down camera) so the bed's head end (-Y world) appears at
    # the TOP of the frame rather than the bottom. Without this
    # roll, look_at()'s default "+Y world = up in frame" convention
    # places the headboard at frame bottom — backwards from how
    # this archetype reads visually (the heads are the dramatic
    # subject and belong at the top).
    _e = cam_overhead.rotation_euler
    cam_overhead.rotation_euler = (_e[0], _e[1], _e[2] + math.pi)
    cameras.append({"name": cam_overhead.name, "type": "WS",
                    "use_for": list(USE_FOR["master"]) +
                               ["overhead", "symmetric_composition"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_overhead.data.lens})

    # --- CAM_side_master: from west bedside, both faces visible
    # in profile against pillow. Camera at standing eye-level for
    # someone watching the sleeping couple from beside the bed.
    #
    # Camera at (-1.80, -0.55, 1.20). Target (0, -0.55, 0.75).
    # Distance ≈1.92m. 35mm vertical 1.11m. Captures both faces
    # (both at z=0.75, 0.80m apart in X) in profile.
    cam_side = make_camera(
        "CAM_side_master",
        location=(-1.80, -0.55, 1.20),
        target=(+0.20, -0.55, 0.75),
        lens_mm=35.0, shot_type="MS",
        use_for=USE_FOR["two_shot"] + ["bedside_pov",
                                       "profile_pair"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_side.name, "type": "MS",
                    "use_for": list(USE_FOR["two_shot"]) +
                               ["bedside_pov", "profile_pair"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_side.data.lens})

    # --- CAM_2shot_heads: tight on both heads at pillow level.
    # Camera positioned BEYOND the headboard, looking south at
    # the heads. Headboard top at z=0.80; camera lifted above it.
    #
    # Camera at (0, -1.50, 1.05). Target (0, -0.78, 0.78). Distance
    # ≈0.83m. 35mm vertical 0.48m, horizontal 0.85m. Heads (x=±0.40)
    # both fit horizontally; heads (z=0.79 center) fit vertically.
    cam_heads = make_camera(
        "CAM_2shot_heads",
        location=(0, -1.50, 1.05),
        target=(0, -0.78, 0.78),
        lens_mm=35.0, shot_type="MCU",
        use_for=USE_FOR["two_shot"] + ["pillow_level",
                                       "head_pair"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_heads.name, "type": "MCU",
                    "use_for": list(USE_FOR["two_shot"]) +
                               ["pillow_level", "head_pair"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_heads.data.lens})

    # --- CAM_mcu_a: clean MCU on A from above-and-east. Camera
    # offset toward B's side and lifted, looking down at A's face.
    # B hidden so A reads cleanly.
    #
    # Camera at (+0.10, -0.78, 1.20). Target A's eye. Distance
    # ≈0.69m. 50mm vertical 0.28m. Tight CU on face — appropriate
    # for the intimate register of the archetype.
    a_hide = ["ACTOR_B:render+shadow"]
    cam_mcu_a = make_camera(
        "CAM_mcu_a",
        location=(+0.10, -0.78, 1.20),
        target=(a_eye.x, a_eye.y, a_eye.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["above_pillow",
                                        "intimate"],
        hide=a_hide, clean=True,
    )
    cameras.append({"name": cam_mcu_a.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["above_pillow", "intimate"],
                    "hide": list(a_hide), "clean": True,
                    "lens_mm": cam_mcu_a.data.lens})

    # --- CAM_mcu_b: mirror of mcu_a, clean MCU on B from above-
    # and-west.
    b_hide = ["ACTOR_A:render+shadow"]
    cam_mcu_b = make_camera(
        "CAM_mcu_b",
        location=(-0.10, -0.78, 1.20),
        target=(b_eye.x, b_eye.y, b_eye.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["above_pillow",
                                        "intimate"],
        hide=b_hide, clean=True,
    )
    cameras.append({"name": cam_mcu_b.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["above_pillow", "intimate"],
                    "hide": list(b_hide), "clean": True,
                    "lens_mm": cam_mcu_b.data.lens})

    # --- CAM_profile_a_from_b: A's face in profile from across
    # the bed (B's side). The "B watches A sleep" angle — camera
    # at B's hip level, looking laterally at A's face.
    #
    # Camera at (+0.45, -0.78, 0.85). Target A's face position.
    # Distance ≈0.85m. 50mm vertical 0.34m. Captures A's profile
    # at near-pillow level.
    cam_profile_a = make_camera(
        "CAM_profile_a_from_b",
        location=(+0.45, -0.78, 0.85),
        target=(a_eye.x + 0.10, a_eye.y, a_eye.z - 0.05),
        lens_mm=50.0, shot_type="MCU",
        use_for=["profile", "across_bed",
                 "watching_partner"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_profile_a.name, "type": "MCU",
                    "use_for": ["profile", "across_bed",
                                "watching_partner"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_profile_a.data.lens})


    # --- Close-Ups (Clean CUs)
    a_cu_pos = a_eye + (Vector((0.10, -0.78, 1.20)) - a_eye) * 0.60
    b_cu_pos = b_eye + (Vector((-0.10, -0.78, 1.20)) - b_eye) * 0.60
    add_cu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        a_pos=a_cu_pos, a_target=a_eye,
        b_pos=b_cu_pos, b_target=b_eye,
        lens_mm=35.0, cameras_out=cameras
    )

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
