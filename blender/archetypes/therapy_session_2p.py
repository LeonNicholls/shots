"""
Archetype: therapy_session_2p

Therapist in an armchair, patient on a couch, blocked at 90° to each
other rather than face-to-face. The angular blocking is the defining
geometric feature: patient's body axis runs N-S (faces south, into
the room), therapist's body axis runs E-W (faces east, toward the
patient's side of the room). They make eye contact through HEAD
turns, not by direct body alignment.

Used in: contemporary therapy dramas (The Sopranos / Dr. Melfi,
In Treatment, Shrinking, Couples Therapy parodies, Good Will Hunting,
A Beautiful Mind, Analyze This/That). The 90° relationship reads as
"professional, deliberate distance" — distinct from the warm
peer-symmetry of living_room_2p_seated_facing.

Distinct from existing seated archetypes:
  - living_room_2p_seated_facing: peer / family, direct face-to-face
    across coffee table; warm, reciprocal, symmetric
  - interview_table_2p: institutional barrier between actors;
    transactional; same-axis facing across table
  - bench_park_2p: side-by-side public seating, both face same
    direction; intimate or contemplative
  - office_executive_desk: power dynamic with seated authority
    behind desk, visitor standing — vertical asymmetry, not 90°

Layout (top-down, +Y north):

    ┌───────────── Wall_N ─────────────┐
    │                                  │
    │           ┌───────────┐          │
    │           │   COUCH   │          │  patient: faces south
    │           │  patient  │          │
    │           └─────┬─────┘          │
    │                 ▼                │
    │     ┌──┐                         │
    │     │  │ →    therapist:         │
    │     │CH│      faces east         │
    │     └──┘                         │
    │                                  │
    │                                  │
    │            (door)                │
    └────────── Wall_S ────────────────┘

Coverage uses 9 cameras:
  - master_wide_se:        28mm corner master, both actors,
                           encodes 90° L-shape blocking
  - master_profile_south:  28mm from south wall, side view of
                           the perpendicular spatial relationship
  - ots_a_to_b:            50mm OTS over patient's right shoulder
                           (90° recipe — see geometry notes)
  - ots_b_to_a:            50mm OTS over therapist's right shoulder
  - mcu_a_clean:           50mm chest-up of patient (B outside frame)
  - mcu_b_clean:           50mm chest-up of therapist (A outside frame)
  - voyeur_high:           28mm high-angle from SW, encodes the
                           90° angular relationship from above —
                           "observer's POV" of the spatial dynamic
  - CAM_cu_a_clean:        Close-Up of patient
  - CAM_cu_b_clean:        Close-Up of therapist

Geometry notes (NEW: 90° OTS recipe — lesson #12):

The standard OTS recipe used in face-to-face archetypes
(office, interrogation, counter, etc.) places the camera in the
ACTOR'S BODY-RIGHT direction from the shoulder. That works because
in face-to-face blocking, body-right is roughly perpendicular to
the camera-to-target aim line, so the camera's LATERAL OFFSET from
the aim ends up correct.

In 90° blocking, the actor's body-right direction is NOT
perpendicular to aim — it's nearly aligned with aim (or worse,
opposite). Applying body-right offset puts the shoulder OPPOSITE
the aim direction, throwing it outside the frame entirely.

The fix is to compute the offset relative to the AIM, not the body:

  1. Compute aim_unit = (target - shoulder).normalize()
  2. Place camera at shoulder + (-0.50) * aim_unit
     (behind shoulder along the negative aim direction)
  3. Offset 0.20m perpendicular to aim, in the horizontal plane.
     The perpendicular direction is found by rotating the
     horizontal aim 90° (CCW puts shoulder on camera-LEFT in
     frame, matching the convention from face-to-face OTS).

For OTS A→B (patient seated facing -Y, looking at therapist
seated facing +X):
  shoulder_A = (-0.20, +1.04, 1.08)
  target     = (-1.50, +0.10, 1.38)   # therapist eye
  aim        = (-1.30, -0.94, 0.30)   # length 1.625
  aim_unit   = (-0.800, -0.578, 0.185)
  behind     = shoulder - 0.50 * aim_unit
             = (+0.20, +1.329, 0.987)
  perp_horiz = (-0.586, 0.811, 0)     # rotate aim 90° CCW
  camera     = behind + 0.20 * perp_horiz
             = (+0.083, +1.491, 0.987)

  Verified at 50mm: shoulder right=-0.152 (vs half-w 0.187),
  shoulder up=-0.003 (vs half-h 0.107). Both inside frame.
  Body line clearance: camera-to-target line at patient body
  depth (y=+1.10) is at x=-0.362, clearing patient body x range
  ±0.20 by 0.162m margin. ✓

For OTS B→A (therapist OTS):
  shoulder_B = (-1.44, -0.10, 1.08)
  target     = (0, +1.10, 1.38)        # patient eye
  aim_unit   = (+0.757, +0.631, 0.158)
  behind     = (-1.819, -0.416, 1.001)
  perp_horiz = (+0.640, -0.768, 0)     # 90° CW chosen to put
                                       # shoulder on camera-LEFT
  camera     = (-1.704, -0.554, 1.001) (lateral 0.18m, not 0.20m,
                                       for safer horizontal margin
                                       given armchair geometry)

  Body / armchair line clearance: at therapist body depth
  (x=-1.40), camera-to-target line is at y=-0.226, z=1.069.
  Therapist body y range -0.10 to +0.30 — line clears by 0.126m.
  Armchair backrest top at z=1.045 — line clears by 0.024m
  (tight but valid). Armrest_L and Armrest_R do not intersect
  the line (armrest_L at y -0.325 to -0.145, line z=1.05 at
  this y range, armrest top z=0.62 — line clears by 0.43m).

Why 0.50m back along aim, not the standard 0.45m? Because at
90°, the lateral offset is in a direction that contains body
extent (perpendicular to aim has both X and Y world components,
each contributing to body clearance). 0.50m back gives the
shoulder an aim-projection depth of ~0.52m, enough for a 50mm
lens to fit shoulder near the frame edge with margin.
"""

import math
from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy,
    build_room_shell, make_box, make_mat,
    make_area_light, lighting_preset_meta,
    seat_actor,
    set_skip_environment, is_environment_skipped,
)

from ._camera_kit import USE_FOR, make_camera, add_cu_pair_smart


META = {
    "archetype_id": "therapy_session_2p",
    "version":      "1.0.0",
    "description":  "Therapy session with therapist in armchair and "
                    "patient on couch, blocked at 90° to each other "
                    "(perpendicular body axes) rather than face-to-face. "
                    "Encodes professional, deliberate spatial distance. "
                    "Suited for therapy / counseling scenes, lawyer-client "
                    "in chambers, doctor-patient consultations, mentor-"
                    "protégé private conversation, intervention scenes. "
                    "The 90° relationship distinguishes this from "
                    "living_room (peer face-to-face) and interview "
                    "(transactional across-table).",
    "num_actors":   2,
    "min_actors":   2,
    "lighting_preset": "warm_practical",
    "room_size_m":  [5.0, 5.0, 3.0],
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
            "zone_tags": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P", "face_to_face_OTS_2P"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "face_to_face_OTS_2P", "face_to_face_OTS_2P"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": ["table_surface"],
}

# Actor world positions and key seat geometry.
PATIENT_POS    = Vector((0.0, +1.10, 0.0))    # patient on couch
THERAPIST_POS  = Vector((-1.50, +0.10, 0.0))  # therapist in armchair
HIP_Z          = 0.52                         # natural seated hip-z

A_EYE      = Vector((0.0, +1.10, 1.38))       # patient eye world
B_EYE      = Vector((-1.50, +0.10, 1.38))     # therapist eye world

# Right-shoulder world positions (for OTS math).
# Patient: yaw=180 (faces -Y). Local right shoulder (+0.20, 0.06, 1.08)
#   rotates to world offset (-0.20, -0.06, +1.08).
# Therapist: yaw=-90 (faces +X). Local (+0.20, 0.06, 1.08) rotates to
#   world offset (+0.06, -0.20, +1.08).
A_SHOULDER_R = Vector((-0.20, +1.04, 1.08))
B_SHOULDER_R = Vector((-1.44, -0.10, 1.08))


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    cameras = []

    W, D, H = META["room_size_m"]
    half_w, half_d = W / 2, D / 2

    # -----------------------------------------------------------------
    # 1. Room shell — warm, professional palette. Therapist offices
    #    typically use earth tones, soft warm woods. The warmth
    #    counterbalances the clinical purpose.
    # -----------------------------------------------------------------
    build_room_shell(
        width=W, depth=D, height=H,
        floor_color=(0.42, 0.32, 0.22, 1.0),     # warm wood floor
        wall_color=(0.78, 0.72, 0.62, 1.0),      # soft beige
        ceiling_color=(0.94, 0.92, 0.88, 1.0),
    )

    # -----------------------------------------------------------------
    # 2. Door (visual) on south wall — patient enters / exits here.
    #    Offset to one side so it's not centered on the action.
    # -----------------------------------------------------------------
    door_W = 0.90
    door_H = 2.10
    door_t = 0.025
    door_y = -half_d + door_t / 2 + 0.001
    door_cx = +1.50
    make_box(
        "Door_Panel",
        size=(door_W, door_t, door_H),
        location=(door_cx, door_y, door_H / 2),
        material=make_mat("mat_door", (0.30, 0.22, 0.16, 1.0),
                          roughness=0.55),
    )
    frame_t = 0.04
    frame_d = 0.025
    for sx in (-1, +1):
        make_box(
            f"Door_Frame_{'L' if sx<0 else 'R'}",
            size=(frame_t, frame_d, door_H + frame_t),
            location=(door_cx + sx * (door_W / 2 + frame_t / 2),
                      door_y + door_t / 2 + frame_d / 2,
                      (door_H + frame_t) / 2),
            material=make_mat("mat_door_frame", (0.40, 0.32, 0.24, 1.0),
                              roughness=0.65),
        )
    make_box(
        "Door_Frame_Header",
        size=(door_W + 2 * frame_t, frame_d, frame_t),
        location=(door_cx,
                  door_y + door_t / 2 + frame_d / 2,
                  door_H + frame_t / 2),
        material=make_mat("mat_door_frame", (0.40, 0.32, 0.24, 1.0),
                          roughness=0.65),
    )

    # -----------------------------------------------------------------
    # 3. Window on east wall — natural light source. Therapy rooms
    #    typically have a window for warmth and the patient to look
    #    out of when avoiding eye contact.
    # -----------------------------------------------------------------
    win_W = 1.40
    win_H = 1.20
    win_t = 0.02
    win_x = +half_w - win_t / 2 - 0.001
    win_cz = 1.50
    make_box(
        "Window_Pane",
        size=(win_t, win_W, win_H),
        location=(win_x, +0.50, win_cz),
        material=make_mat("mat_window_glass",
                          (0.85, 0.92, 1.00, 1.0), roughness=0.05),
    )
    win_frame_t = 0.05
    for sy in (-1, +1):
        make_box(
            f"Window_Frame_S{('S' if sy<0 else 'N')}",
            size=(win_frame_t, win_frame_t, win_H + win_frame_t),
            location=(win_x - win_t,
                      +0.50 + sy * (win_W / 2 + win_frame_t / 2),
                      win_cz),
            material=make_mat("mat_window_frame",
                              (0.92, 0.88, 0.82, 1.0), roughness=0.55),
        )
    for sz in (-1, +1):
        make_box(
            f"Window_Frame_{'B' if sz<0 else 'T'}",
            size=(win_frame_t, win_W + 2 * win_frame_t, win_frame_t),
            location=(win_x - win_t, +0.50,
                      win_cz + sz * (win_H / 2 + win_frame_t / 2)),
            material=make_mat("mat_window_frame",
                              (0.92, 0.88, 0.82, 1.0), roughness=0.55),
        )

    # -----------------------------------------------------------------
    # 4. Couch (sofa_3seat) — patient seating. Long axis runs E-W
    #    (along world X). Default sofa faces +Y; rotate yaw=180 so
    #    backrest is at the +Y edge and patient sits facing -Y.
    # -----------------------------------------------------------------
    sofa = append_asset(props_lib, "sofa_3seat", "Couch",
                        (PATIENT_POS.x, PATIENT_POS.y, 0),
                        yaw_deg=180)
    if sofa is None:
        sofa = make_proxy("Couch", (2.00, 0.90, 0.85),
                          (PATIENT_POS.x, PATIENT_POS.y, 0.425))

    # -----------------------------------------------------------------
    # 5. Armchair — therapist seating. Default armchair faces +Y;
    #    rotate yaw=-90 (CW 90°) so it faces +X (toward patient's
    #    side of room). This is the geometric heart of the archetype:
    #    armchair perpendicular to couch.
    # -----------------------------------------------------------------
    armchair = append_asset(props_lib, "armchair", "Therapist_Chair",
                            (THERAPIST_POS.x, THERAPIST_POS.y, 0),
                            yaw_deg=-90)
    if armchair is None:
        armchair = make_proxy("Therapist_Chair", (0.85, 0.85, 0.95),
                              (THERAPIST_POS.x, THERAPIST_POS.y, 0.475))

    # -----------------------------------------------------------------
    # 6. Side table next to therapist's chair — small accent table
    #    on therapist's RIGHT side (world -Y from therapist) for
    #    clipboard / tissue box / lamp. Distinctively positioned: NOT
    #    between therapist and patient (that would create a barrier
    #    and undo the 90° blocking).
    # -----------------------------------------------------------------
    side_t_W = 0.45
    side_t_D = 0.45
    side_t_H = 0.55
    side_t_x = -1.50
    side_t_y = -0.55
    make_box(
        "Side_Table_Top",
        size=(side_t_W, side_t_D, 0.04),
        location=(side_t_x, side_t_y, side_t_H - 0.02),
        material=make_mat("mat_side_table",
                          (0.38, 0.28, 0.20, 1.0), roughness=0.45),
    )
    for sx in (-1, +1):
        for sy in (-1, +1):
            make_box(
                f"Side_Table_Leg_{sx}_{sy}",
                size=(0.04, 0.04, side_t_H - 0.04),
                location=(side_t_x + sx * (side_t_W / 2 - 0.04),
                          side_t_y + sy * (side_t_D / 2 - 0.04),
                          (side_t_H - 0.04) / 2),
                material=make_mat("mat_side_table_leg",
                                  (0.32, 0.22, 0.16, 1.0),
                                  roughness=0.55),
            )
    # Tissue box on side table — iconic therapy prop.
    make_box(
        "Tissue_Box",
        size=(0.22, 0.12, 0.10),
        location=(side_t_x - 0.05, side_t_y, side_t_H + 0.05),
        material=make_mat("mat_tissue_box", (0.92, 0.88, 0.84, 1.0),
                          roughness=0.70),
    )

    # -----------------------------------------------------------------
    # 7. Floor lamp behind therapist's chair — warm practical light
    #    source. Reads "lived-in office" rather than clinical.
    # -----------------------------------------------------------------
    lamp_x = -2.10
    lamp_y = +0.10
    # Lamp pole.
    make_box(
        "Lamp_Pole",
        size=(0.04, 0.04, 1.65),
        location=(lamp_x, lamp_y, 0.825),
        material=make_mat("mat_lamp_pole", (0.18, 0.16, 0.14, 1.0),
                          roughness=0.40),
    )
    # Lamp base.
    make_box(
        "Lamp_Base",
        size=(0.32, 0.32, 0.04),
        location=(lamp_x, lamp_y, 0.02),
        material=make_mat("mat_lamp_base", (0.18, 0.16, 0.14, 1.0),
                          roughness=0.55),
    )
    # Lamp shade.
    make_box(
        "Lamp_Shade",
        size=(0.36, 0.36, 0.30),
        location=(lamp_x, lamp_y, 1.80),
        material=make_mat("mat_lamp_shade", (0.86, 0.78, 0.62, 1.0),
                          roughness=0.85),
    )

    # -----------------------------------------------------------------
    # 8. Area rug between actors — anchors the seating arrangement.
    #    Centered between couch and armchair, large enough to span
    #    both. The rug is the "shared space" between them.
    # -----------------------------------------------------------------
    make_box(
        "Area_Rug",
        size=(3.20, 2.40, 0.015),
        location=(-0.60, +0.60, 0.0075),
        material=make_mat("mat_rug", (0.55, 0.42, 0.32, 1.0),
                          roughness=0.85),
    )

    # -----------------------------------------------------------------
    # 9. Lighting — warm practical. Window key from east, soft
    #    overhead fill, warm lamp accent on therapist's side.
    # -----------------------------------------------------------------
    make_area_light(
        "Window_Key",
        location=(+2.40, +0.50, 1.80),
        target=(-0.50, +0.40, 1.20),
        energy=140.0, size=1.40,
        color=(0.96, 0.94, 0.88))
    make_area_light(
        "Soft_Ceiling_Fill",
        location=(0.0, 0.0, H - 0.05),
        target=(-0.30, +0.30, 0.50),
        energy=80.0, size=2.00,
        color=(0.98, 0.94, 0.86))
    make_area_light(
        "Lamp_Accent",
        location=(-2.10, +0.10, 1.80),
        target=(-1.50, +0.10, 1.20),
        energy=50.0, size=0.40,
        color=(1.00, 0.86, 0.66))

    lighting = lighting_preset_meta(META["lighting_preset"])

    # -----------------------------------------------------------------
    # 10. Actors — both seated. Patient faces -Y, therapist faces +X.
    #     Pass explicit Vector seat_world (HIP-Z, not chair seat-z)
    #     to avoid relying on sofa "seat" snap (sofa has seat_L/C/R,
    #     not seat) and to land actor exactly at intended position.
    # -----------------------------------------------------------------
    actors     = []
    actor_data = {}

    # ACTOR_A — patient on couch, faces -Y (south, into the room).
    # face_target is a point south of patient, forcing yaw=180.
    actor_a = append_asset(
        props_lib, "character_seated", "ACTOR_A",
        (PATIENT_POS.x, PATIENT_POS.y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.5),
                             (PATIENT_POS.x, PATIENT_POS.y, 0.75))
    a_seat = Vector((PATIENT_POS.x, PATIENT_POS.y, HIP_Z))
    a_data = seat_actor(actor_a, a_seat,
                        face_target=Vector((PATIENT_POS.x,
                                            PATIENT_POS.y - 1.0, 0)),
                        posture="seated")
    actor_data["ACTOR_A"] = a_data
    actors.append({
        "id": "ACTOR_A", "asset_id": "character_seated",
        "default_position": "on_couch_facing_south",
        "role_hint": "patient_client_subject_in_therapy",
        "required": True, "posture": "seated",
    })

    # ACTOR_B — therapist in armchair, faces +X (east).
    # face_target is a point east of therapist, forcing yaw=-90.
    actor_b = append_asset(
        props_lib, "character_seated", "ACTOR_B",
        (THERAPIST_POS.x, THERAPIST_POS.y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.5),
                             (THERAPIST_POS.x, THERAPIST_POS.y, 0.75))
    b_seat = Vector((THERAPIST_POS.x, THERAPIST_POS.y, HIP_Z))
    b_data = seat_actor(actor_b, b_seat,
                        face_target=Vector((THERAPIST_POS.x + 1.0,
                                            THERAPIST_POS.y, 0)),
                        posture="seated")
    actor_data["ACTOR_B"] = b_data
    actors.append({
        "id": "ACTOR_B", "asset_id": "character_seated",
        "default_position": "in_armchair_facing_east",
        "role_hint": "therapist_counselor_authority_listener",
        "required": True, "posture": "seated",
    })

    # -----------------------------------------------------------------
    # 11. Cameras (7 total)
    # -----------------------------------------------------------------

    # --- CAM_master_wide_se: 28mm corner master from SE.
    # Encodes the full 90° L-shape blocking. Both actors visible
    # with comfortable margins.
    #
    # Verified at 28mm:
    #   Patient eye: depth 2.92m, frame half-w 1.879, half-h 1.057.
    #     right=+0.78, up=+0.19. Inside frame, left of center.
    #   Therapist eye: depth 3.27m, frame half-w 2.099, half-h 1.181.
    #     right=-0.99, up=+0.27. Inside frame, right of center.
    #   Both actors visible; angular relationship between their
    #   body axes is the dominant compositional feature.
    cam = make_camera(
        "CAM_master_wide_se",
        location=(+1.50, -1.50, 1.85),
        target=(-0.50, +0.50, 1.20),
        lens_mm=28.0, shot_type="MS",
        use_for=USE_FOR["master"] + ["wide_two_shot",
                                     "establishes_90_blocking"],
        clean=True,
    )
    cameras.append({"name": cam.name, "type": "MS",
                    "use_for": list(USE_FOR["master"]) +
                               ["wide_two_shot",
                                "establishes_90_blocking"],
                    "hide": [],
                    "clean": True,
                    "lens_mm": cam.data.lens})

    # --- CAM_master_profile_south: 28mm from south wall, looking
    # north. Captures the spatial relationship from the audience's
    # "fourth wall" perspective. Patient on right of frame, therapist
    # on left, with the area between them (the rug, the deliberate
    # gap) emphasized.
    #
    # Camera at (0, -1.80, 1.55), target (-0.50, +0.50, 1.30). 28mm
    # chosen over 35mm because at 35mm therapist horizontal margin
    # was only 0.06m (TIGHT). 28mm gives 0.34m margin.
    cam = make_camera(
        "CAM_master_profile_south",
        location=(0.0, -1.80, 1.55),
        target=(-0.50, +0.50, 1.30),
        lens_mm=28.0, shot_type="MS",
        use_for=USE_FOR["master"] + ["profile_two_shot",
                                     "fourth_wall_view"],
        clean=True,
    )
    cameras.append({"name": cam.name, "type": "MS",
                    "use_for": list(USE_FOR["master"]) +
                               ["profile_two_shot",
                                "fourth_wall_view"],
                    "hide": [],
                    "clean": True,
                    "lens_mm": cam.data.lens})

    # --- CAM_ots_a_to_b: 50mm OTS over patient's right shoulder,
    # looking at therapist. Uses NEW 90° OTS recipe (camera placed
    # behind shoulder along negative aim direction, lateral offset
    # perpendicular to aim in horizontal plane). See module docstring
    # for full geometric derivation.
    cam = make_camera(
        "CAM_ots_a_to_b",
        location=(+0.083, +1.491, 0.987),
        target=(B_EYE.x, B_EYE.y, B_EYE.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["over_shoulder_a_to_b",
                                  "favors_therapist"],
        clean=False,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["over_shoulder_a_to_b",
                                "favors_therapist"],
                    "hide": [],
                    "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_ots_b_to_a: 50mm OTS over therapist's right shoulder,
    # looking at patient. Same 90° recipe applied to therapist.
    # Lateral offset 0.18m (instead of standard 0.20m) for safer
    # horizontal margin given armchair backrest is just 0.024m
    # below the camera-to-target line at therapist body depth.
    cam = make_camera(
        "CAM_ots_b_to_a",
        location=(-1.704, -0.554, 1.001),
        target=(A_EYE.x, A_EYE.y, A_EYE.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["over_shoulder_b_to_a",
                                  "favors_patient"],
        clean=False,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["over_shoulder_b_to_a",
                                "favors_patient"],
                    "hide": [],
                    "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_mcu_a_clean: 50mm clean MCU of patient. Camera due
    # south of patient at eye level, looking north.
    #
    # Frame at patient depth (2.10m, 50mm): half-w 0.756, half-h 0.425.
    # Therapist at world (-1.50, +0.10, 1.38) — at therapist depth
    # (1.10m from camera), half-w 0.396. Therapist x=-1.50 OUTSIDE
    # frame x range ±0.396. ✓ Therapist not in frame.
    # Couch backrest top z=0.945 at couch y=+1.46, depth 2.46m
    # from camera. Frame bottom at this depth: 1.38 - 0.498 = 0.882.
    # Backrest top 0.945 IS in frame, occupying lower portion. Reads
    # as "patient framed against couch back" — correct composition.
    cam = make_camera(
        "CAM_mcu_a_clean",
        location=(0.0, -1.00, 1.38),
        target=(A_EYE.x, A_EYE.y, A_EYE.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["clean_single_a"],
        hide=["ACTOR_B:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["clean_single_a"],
                    "hide": ["ACTOR_B:render+shadow"],
                    "clean": True,
                    "lens_mm": cam.data.lens})

    # --- CAM_mcu_b_clean: 50mm clean MCU of therapist. Camera due
    # east of therapist at eye level, looking west.
    #
    # Frame at therapist depth (2.10m, 50mm): half-w 0.756, half-h 0.425.
    # Patient at (0, +1.10, 1.38) — at patient depth (1.166m from
    # camera in horizontal aim), frame y range +0.10 ± 0.420 = -0.32
    # to +0.52. Patient y=+1.10 OUTSIDE this range by 0.58m. ✓
    # Patient not in frame.
    cam = make_camera(
        "CAM_mcu_b_clean",
        location=(+0.60, +0.10, 1.38),
        target=(B_EYE.x, B_EYE.y, B_EYE.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["clean_single_b"],
        hide=["ACTOR_A:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["clean_single_b"],
                    "hide": ["ACTOR_A:render+shadow"],
                    "clean": True,
                    "lens_mm": cam.data.lens})

    # --- CAM_voyeur_high: 28mm high-angle from SW corner, looking
    # NE-down at the seating arrangement. Encodes the 90° spatial
    # relationship from above — the L-shape of couch and chair, the
    # area rug between them, the deliberate gap. "Observer's POV"
    # of the dynamic between therapist and patient.
    #
    # Camera at (-2.10, -1.60, 2.50), target (-0.40, +0.40, 0.60).
    # Verified: patient eye at depth 3.50m, frame half-h 1.265,
    # half-w 2.249. Patient and therapist both in frame; couch and
    # armchair both visible from above; angular relationship clear.
    cam = make_camera(
        "CAM_voyeur_high",
        location=(-2.10, -1.60, 2.50),
        target=(-0.40, +0.40, 0.60),
        lens_mm=28.0, shot_type="MS",
        use_for=USE_FOR["master"] + ["high_angle",
                                     "voyeur_perspective",
                                     "encodes_90_blocking_aerial"],
        clean=True,
    )
    cameras.append({"name": cam.name, "type": "MS",
                    "use_for": list(USE_FOR["master"]) +
                               ["high_angle",
                                "voyeur_perspective",
                                "encodes_90_blocking_aerial"],
                    "hide": [],
                    "clean": True,
                    "lens_mm": cam.data.lens})


    # --- Close-Ups (Clean CUs)
    add_cu_pair_smart(a_data, b_data, distance_m=0.7, cameras_out=cameras)

    set_skip_environment(False)
    # Clean up the environment flag

    return {
        "archetype_id": META["archetype_id"],
        "version":      META["version"],
        "description":  META["description"],
        "room": {"size_m": META["room_size_m"]},
        "slots": {
            "actors":      actors,
            "hero_props":  [],
            "fixed_props": [
                {"id": "COUCH", "name": "Couch",
                 "asset_id": "sofa_3seat",
                 "world_position": [PATIENT_POS.x, PATIENT_POS.y, 0.0],
                 "rotation_euler_deg": [0, 0, 180]},
                {"id": "THERAPIST_CHAIR", "name": "Therapist_Chair",
                 "asset_id": "armchair",
                 "world_position": [THERAPIST_POS.x, THERAPIST_POS.y, 0.0],
                 "rotation_euler_deg": [0, 0, -90]},
                {"id": "SIDE_TABLE", "name": "Side_Table_Top",
                 "asset_id": "_inline_side_table",
                 "world_position": [side_t_x, side_t_y, side_t_H / 2],
                 "rotation_euler_deg": [0, 0, 0]},
                {"id": "TISSUE_BOX", "name": "Tissue_Box",
                 "asset_id": "_inline_tissue",
                 "world_position": [side_t_x - 0.05, side_t_y,
                                    side_t_H + 0.05],
                 "rotation_euler_deg": [0, 0, 0]},
                {"id": "FLOOR_LAMP", "name": "Lamp_Pole",
                 "asset_id": "_inline_lamp",
                 "world_position": [lamp_x, lamp_y, 0.825],
                 "rotation_euler_deg": [0, 0, 0]},
                {"id": "AREA_RUG", "name": "Area_Rug",
                 "asset_id": "_inline_rug",
                 "world_position": [-0.60, +0.60, 0.0075],
                 "rotation_euler_deg": [0, 0, 0]},
            ],
        },
        "cameras":  cameras,
        "lighting": lighting,
        "blocking_pattern": BLOCKING_PATTERN,
    }
