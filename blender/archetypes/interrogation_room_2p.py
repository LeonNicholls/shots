"""
Archetype: interrogation_room_2p

A police interrogation room. SUSPECT (ACTOR_A) seated at a small
steel table; DETECTIVE (ACTOR_B) standing across the table. Bare
walls, harsh fluorescent overhead, one-way mirror on the east wall.

Power-dynamic INVERSION vs office_executive_desk: in the office
archetype the seated character is the authority figure. Here the
seated character is the SUSPECT — the visually dominant standing
character is the aggressor. The same asymmetric vertical OTS math
applies, but the dramatic effect is opposite:
  - ots_a_to_b (over suspect's shoulder, looking up at detective):
    detective looms, suspect's POV is vulnerable
  - ots_b_to_a (over detective's shoulder, looking down at suspect):
    suspect appears small, pinned to chair

Coverage uses 9 cameras:
  - master_corner:         28mm wide from corner, room geometry
  - master_from_mirror:    35mm signature surveillance angle from
                           inside-the-room near east wall
  - ots_a_to_b:            50mm OTS over suspect, looking up
  - ots_b_to_a:            50mm OTS over detective, looking down
  - mcu_a_clean:           50mm chest-up of suspect (B hidden)
  - mcu_b_clean:           50mm chest-up of detective (A + chair hidden)
  - high_angle:            24mm high-angle from corner above, both
                           actors visible, table central, encodes
                           "trapped" feel
  - CAM_cu_a_clean:        Close-Up of suspect
  - CAM_cu_b_clean:        Close-Up of detective

Geometry notes:
  - Same asymmetric-OTS adjustments as office_executive_desk:
    OTS A→B uses lift = -0.12 (camera below shoulder) and 50mm
    lens. OTS B→A targets suspect's chest (z=1.10) instead of
    eye to force steeper down-tilt.
  - Camera x for OTS pushed slightly more outboard (±0.50 vs
    ±0.45) to keep body-line clearance ≥0.10m given the smaller
    actor-to-actor distance (1.70m vs 1.80m).
  - Suspect's hands land at world (±0.18, +0.27, 0.78) — table
    is 0.80m deep so back edge at +0.40, leaving 0.13m of hand
    clearance. The dressing on the table (case file folder) is
    placed near the front-edge / detective side to avoid hands.
"""

import math
from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy,
    build_room_shell, make_box, make_mat,
    make_area_light, lighting_preset_meta,
    seat_actor, stand_actor,
    set_skip_environment, is_environment_skipped,
)

from ._camera_kit import USE_FOR, make_camera, add_insert_smart, add_cu_pair_smart


META = {
    "archetype_id": "interrogation_room_2p",
    "version":      "2.0.0",
    "description":  "Police interrogation room. Suspect seated at "
                    "small steel table, detective standing across. "
                    "Bare walls, harsh fluorescent, one-way mirror. "
                    "Inverts the seated-power-dynamic of office_"
                    "executive_desk: seated = vulnerable, standing "
                    "= aggressor. Suited for procedural questionings, "
                    "internal affairs, crime drama interrogations, "
                    "any 'tell us what happened' beat.",
    "num_actors":   2,
    "min_actors":   2,
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [3.0, 3.5, 2.7],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_standing_2p",
    "num_actors": 2,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_A",
            "posture": "seated",
            "zone_tags": ['single_seated', 'two_shot_seated', 'face_to_face_OTS_2P'],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ['single_standing', 'face_to_face_OTS_2P'],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": ["table_surface"],
}

# Actor world positions.
ACTOR_A_POS = Vector((0.0, +0.85, 0.0))   # suspect, faces -Y
ACTOR_B_POS = Vector((0.0, -0.85, 0.0))   # detective, faces +Y

# Eye-level world targets for camera math.
A_EYE = Vector((0.0, +0.85, 1.38))   # seated
B_EYE = Vector((0.0, -0.85, 1.79))   # standing


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    cameras = []

    W, D, H = META["room_size_m"]
    half_w, half_d = W / 2, D / 2  # = 1.5, 1.75

    # -----------------------------------------------------------------
    # 1. Room shell — small, confining, institutional palette.
    # -----------------------------------------------------------------
    build_room_shell(
        width=W, depth=D, height=H,
        floor_color=(0.42, 0.42, 0.40, 1.0),     # concrete grey
        wall_color=(0.78, 0.76, 0.70, 1.0),      # institutional cream
        ceiling_color=(0.88, 0.88, 0.85, 1.0),   # off-white acoustic
    )

    # -----------------------------------------------------------------
    # 2. Door (visual) on south wall, behind the detective.
    #    Offset slightly off-center so the master_from_mirror angle
    #    doesn't have the door dead-center behind the detective.
    # -----------------------------------------------------------------
    door_W = 0.85
    door_H = 2.05
    door_t = 0.025
    door_y = -half_d + door_t / 2 + 0.001
    door_cx = +0.50  # offset to +X side of south wall
    if not is_environment_skipped():
        make_box(
            "Door_Panel",
            size=(door_W, door_t, door_H),
            location=(door_cx, door_y, door_H / 2),
            material=make_mat("mat_door", (0.20, 0.18, 0.16, 1.0),
                              roughness=0.65),
        )
        # Door frame trim (jambs + header).
        frame_t = 0.04
        frame_d = 0.025
        for sx in (-1, +1):
            make_box(
                f"Door_Frame_{'L' if sx<0 else 'R'}",
                size=(frame_t, frame_d, door_H + frame_t),
                location=(door_cx + sx * (door_W / 2 + frame_t / 2),
                          door_y + door_t / 2 + frame_d / 2,
                          (door_H + frame_t) / 2),
                material=make_mat("mat_door_frame", (0.30, 0.28, 0.26, 1.0),
                                  roughness=0.70),
            )
        make_box(
            "Door_Frame_Header",
            size=(door_W + 2 * frame_t, frame_d, frame_t),
            location=(door_cx,
                      door_y + door_t / 2 + frame_d / 2,
                      door_H + frame_t / 2),
            material=make_mat("mat_door_frame", (0.30, 0.28, 0.26, 1.0),
                              roughness=0.70),
        )
        # Knob.
        make_box(
            "Door_Knob",
            size=(0.04, 0.04, 0.04),
            location=(door_cx + door_W / 2 - 0.10,
                      door_y + door_t / 2 + 0.02,
                      1.05),
            material=make_mat("mat_knob", (0.55, 0.55, 0.55, 1.0),
                              roughness=0.30),
        )

    # -----------------------------------------------------------------
    # 3. One-way mirror (visual) on east wall. From inside the
    #    interrogation room it reads as a large dark glass panel.
    #    No actual reflection — just the iconic visual element.
    # -----------------------------------------------------------------
    mirror_Y = 1.60   # extends along world Y
    mirror_Z = 1.20   # extends along world Z
    mirror_t = 0.025
    mirror_x = +half_w - mirror_t / 2 - 0.001
    mirror_cz = 1.20  # center height
    if not is_environment_skipped():
        make_box(
            "OneWay_Mirror",
            size=(mirror_t, mirror_Y, mirror_Z),
            location=(mirror_x, 0.0, mirror_cz),
            # Dark, slightly reflective look. Low roughness to read
            # as glass; dark color so it doesn't compete with subjects.
            material=make_mat("mat_mirror", (0.10, 0.12, 0.16, 1.0),
                              roughness=0.10),
        )
        # Mirror frame (4 trim pieces around perimeter).
        mf_t = 0.04
        # left + right stiles (extend along Z, narrow in Y)
        for sy in (-1, +1):
            make_box(
                f"Mirror_Stile_{'L' if sy<0 else 'R'}",
                size=(0.03, mf_t, mirror_Z + 2 * mf_t),
                location=(mirror_x - 0.02,
                          sy * (mirror_Y / 2 + mf_t / 2),
                          mirror_cz),
                material=make_mat("mat_mirror_frame",
                                  (0.25, 0.25, 0.25, 1.0),
                                  roughness=0.55),
            )
        # top + bottom rails (extend along Y, narrow in Z)
        for sz in (-1, +1):
            make_box(
                f"Mirror_Rail_{'B' if sz<0 else 'T'}",
                size=(0.03, mirror_Y + 2 * mf_t, mf_t),
                location=(mirror_x - 0.02,
                          0.0,
                          mirror_cz + sz * (mirror_Z / 2 + mf_t / 2)),
                material=make_mat("mat_mirror_frame",
                                  (0.25, 0.25, 0.25, 1.0),
                                  roughness=0.55),
            )

    # -----------------------------------------------------------------
    # 4. Steel interrogation table — 0.90 × 0.80 × 0.75m, inline
    #    geometry. Simple slab on four legs. No drawer, no
    #    pedestal, no decoration.
    # -----------------------------------------------------------------
    tbl_W, tbl_D, tbl_H = 0.90, 0.80, 0.75
    tbl_top_t = 0.04
    if not is_environment_skipped():
        make_box(
            "Table_Top",
            size=(tbl_W, tbl_D, tbl_top_t),
            location=(0.0, 0.0, tbl_H - tbl_top_t / 2),
            material=make_mat("mat_table_steel", (0.55, 0.55, 0.55, 1.0),
                              roughness=0.45),
        )
        # Four legs.
        leg_section = 0.04
        leg_h = tbl_H - tbl_top_t
        leg_inset = 0.06
        for sx in (-1, +1):
            for sy in (-1, +1):
                make_box(
                    f"Table_Leg_{'p' if sx>0 else 'n'}{'p' if sy>0 else 'n'}",
                    size=(leg_section, leg_section, leg_h),
                    location=(sx * (tbl_W / 2 - leg_inset),
                              sy * (tbl_D / 2 - leg_inset),
                              leg_h / 2),
                    material=make_mat("mat_table_leg", (0.45, 0.45, 0.45, 1.0),
                                      roughness=0.55),
                )

    # -----------------------------------------------------------------
    # 5. Suspect's chair (dining_chair, simple institutional).
    #    Detective stands — no chair on detective's side. The
    #    asymmetry "one chair, one stander" reinforces the power
    #    dynamic visually.
    #
    #    Chair seat snap is at local (0, +0.05, 0.45). For the chair
    #    to land suspect at world y=+0.85, chair center must be at
    #    y = +0.85 + 0.15 = +1.00 (after 180° yaw the +0.05 snap
    #    maps to -0.05 in world).
    # -----------------------------------------------------------------
    chair_a = append_asset(props_lib, "dining_chair", "Chair_Suspect",
                           (0.0, +1.00, 0.0), yaw_deg=180)
    if chair_a is None and not is_environment_skipped():
        chair_a = make_proxy("Chair_Suspect", (0.45, 0.45, 1.00),
                             (0.0, +1.00, 0.50))

    # -----------------------------------------------------------------
    # 6. Case file (folder + papers) on table — visual prop the
    #    detective references. Placed on the DETECTIVE side of the
    #    table (y < 0) and slightly off-center so it doesn't
    #    intersect either of the suspect's hand positions. Suspect's
    #    hands at world (±0.18, +0.27, 0.78) — file at y=-0.20 is
    #    well clear (0.47m gap).
    # -----------------------------------------------------------------
    docs = append_asset(props_lib, "document_stack", "Case_File",
                        (-0.20, -0.20, 0.75))
    if docs is None:
        docs = make_proxy("Case_File", (0.22, 0.30, 0.04),
                          (-0.20, -0.20, 0.77))

    # -----------------------------------------------------------------
    # 7. Lighting — single harsh fluorescent overhead. Cool color,
    #    high energy, large area for the rectangular fixture look.
    #    A tiny side fill from the mirror direction prevents
    #    pure-black shadows on faces (procedural look but still
    #    readable).
    # -----------------------------------------------------------------
    # Overhead fluorescent — centered at ceiling, pointed straight
    # down. Size shaped like a long fixture (1.20m elongated).
    # Energy tuned high for the "harsh" look.
    make_area_light(
        "Overhead_Fluorescent",
        location=(0.0, 0.0, H - 0.05),
        target=(0.0, 0.0, 0.0),
        energy=240.0, size=1.20,
        color=(0.92, 0.95, 1.00))
    # Minimal side fill from the mirror side. Very low energy —
    # just enough to keep faces from being pure black on the
    # side away from the overhead.
    make_area_light(
        "Mirror_Side_Fill",
        location=(+1.35, 0.0, 1.60),
        target=(0.0, 0.0, 1.20),
        energy=25.0, size=0.50,
        color=(0.95, 0.94, 0.92))

    lighting = lighting_preset_meta(META["lighting_preset"])

    # -----------------------------------------------------------------
    # 8. Actors
    # -----------------------------------------------------------------
    actors     = []
    actor_data = {}

    # ACTOR_A — suspect, seated at the table, faces -Y (toward
    # detective). Hip-target z=0.52 (matches character_seated_at_
    # table's natural hip height) so feet land on floor (z=0).
    actor_a = append_asset(
        props_lib, "character_seated_at_table", "ACTOR_A",
        (ACTOR_A_POS.x, ACTOR_A_POS.y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.4),
                             (ACTOR_A_POS.x, ACTOR_A_POS.y, 0.7))

    # ACTOR_B — detective, standing across table, faces +Y (toward
    # suspect).
    actor_b = append_asset(
        props_lib, "character_standing", "ACTOR_B",
        (ACTOR_B_POS.x, ACTOR_B_POS.y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.85),
                             (ACTOR_B_POS.x, ACTOR_B_POS.y, 0.95))

    if zone_assignments and "ACTOR_A" in zone_assignments:
        a_data = seat_actor(actor_a, zone_assignments["ACTOR_A"],
                            face_target=actor_b, posture="seated_at_table")
        b_data = stand_actor(actor_b, zone_assignments["ACTOR_B"],
                             face_target=actor_a, posture="standing")
    else:
        a_seat_world = Vector((ACTOR_A_POS.x, ACTOR_A_POS.y, 0.52))
        a_data = seat_actor(actor_a, a_seat_world,
                            face_target=(ACTOR_B_POS.x, ACTOR_B_POS.y),
                            posture="seated_at_table")
        b_data = stand_actor(actor_b,
                             location=(ACTOR_B_POS.x, ACTOR_B_POS.y, 0),
                             face_target=(ACTOR_A_POS.x, ACTOR_A_POS.y),
                             posture="standing")
    actor_data["ACTOR_A"] = a_data
    actor_data["ACTOR_B"] = b_data
    actors.append({
        "id": "ACTOR_A", "asset_id": "character_seated_at_table",
        "default_position": "behind_table",
        "role_hint": "suspect_or_witness_under_questioning",
        "required": True, "posture": "seated_at_table",
    })
    actors.append({
        "id": "ACTOR_B", "asset_id": "character_standing",
        "default_position": "in_front_of_table",
        "role_hint": "detective_interrogator",
        "required": True, "posture": "standing",
    })

    # -----------------------------------------------------------------
    # 9. Cameras (7 total)
    # -----------------------------------------------------------------

    # --- CAM_master_corner: 28mm wide from SW corner near door,
    # capturing room geometry, mirror, both actors, table.
    # Verified analytically: suspect head and detective head both
    # fit comfortably with margins ≥0.10m on both axes.
    cam = make_camera(
        "CAM_master_corner",
        location=(-1.30, -1.55, 1.90),
        target=(+0.30, +0.50, 1.20),
        lens_mm=28.0, shot_type="WIDE",
        use_for=USE_FOR["master"] + ["establishing",
                                     "mirror_visible"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "WIDE",
                    "use_for": list(USE_FOR["master"]) +
                               ["establishing", "mirror_visible"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_master_from_mirror: 20mm signature interrogation
    # surveillance shot. Camera INSIDE the room near the east
    # wall (x=+1.30, just inside wall at +1.50). Reads as "viewed
    # through the one-way glass" — the iconic procedural angle.
    #
    # Camera elevated to z=1.80 with target z=1.20 — a slight
    # downward tilt that mimics how real surveillance cameras
    # are mounted (high on the wall, looking down at the action).
    # Lens widened from 35mm to 20mm because at this proximity
    # (1.30m to actor centerline) the actors at world Y=±0.85
    # subtend a wide angle. An earlier 35mm + horizontal-target
    # framing clipped both heads; 24mm with horizontal target
    # fit heads but cut table; 20mm with the elevated tilt fits
    # heads, hands, and the table top.
    #
    # Verified analytically (see lesson #2 — foreground depth):
    # - Suspect head top: depth 1.33m, right 0.85 vs half-w 1.20m
    #   (margin 0.35m), up 0.13 vs half-h 0.67m.
    # - Detective head top: depth 1.20m, right -0.85 vs half-w
    #   1.08m (margin 0.23m), up 0.515 vs half-h 0.607m
    #   (margin 0.09m).
    # - Suspect hand on table: depth 1.39m, up -0.61 vs half-h
    #   0.70m (margin 0.09m).
    # - Table top center: depth 1.57m, up -0.59 vs half-h 0.79m.
    #
    # Camera not placed outside the wall to avoid the render-
    # time wall-hiding issue (lesson #3 from prior batch).
    cam = make_camera(
        "CAM_master_from_mirror",
        location=(+1.30, 0.0, 1.80),
        target=(-0.50, 0.0, 1.20),
        lens_mm=20.0, shot_type="WIDE",
        use_for=USE_FOR["two_shot"] + ["surveillance",
                                       "signature_angle",
                                       "profile"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "WIDE",
                    "use_for": list(USE_FOR["two_shot"]) +
                               ["surveillance", "signature_angle",
                                "profile"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_ots_a_to_b: OTS over suspect's right shoulder,
    # looking UP at standing detective.
    #
    # Asymmetric vertical OTS (suspect seated, detective standing):
    # uses lift = -0.12 (camera BELOW suspect's shoulder) so the
    # upward aim-tilt rotates the shoulder back to vertical center.
    # 50mm lens (70mm has insufficient vertical FOV margin).
    #
    # Camera x at -0.50 (pushed 0.05m more outboard than the
    # office archetype's recipe) to maintain body-line clearance
    # ≥0.10m given the slightly tighter actor-to-actor distance
    # in this smaller room.
    #
    # Verified:
    # - Body line clearance at suspect depth: x=-0.39, body+arm
    #   at -0.255 → margin 0.131m.
    # - Shoulder lateral 0.172m vs frame half-width 0.202m → 85%.
    # - Shoulder vertical -0.035m vs half-height 0.114m → 31% below.
    cam = make_camera(
        "CAM_ots_a_to_b",
        location=(-0.50, ACTOR_A_POS.y + 0.50, 1.17 - 0.12),
        target=(B_EYE.x, B_EYE.y, B_EYE.z - 0.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["looking_up",
                                  "power_dynamic",
                                  "suspect_pov"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["looking_up", "power_dynamic",
                                "suspect_pov"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_ots_b_to_a: OTS over detective's right shoulder,
    # looking DOWN at seated suspect.
    #
    # B faces +Y, right shoulder world (+0.21, -0.85, 1.55).
    # "Behind" B = -Y world. Camera 0.50m back, 0.18m up,
    # 0.24m outboard.
    #
    # Aim target is suspect's CHEST (z=1.10) instead of eye —
    # forces steeper down-tilt that pulls B's shoulder into
    # frame.
    cam = make_camera(
        "CAM_ots_b_to_a",
        location=(+0.50, ACTOR_B_POS.y - 0.50, 1.55 + 0.18),
        target=(A_EYE.x, A_EYE.y, 1.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["looking_down",
                                  "power_dynamic",
                                  "detective_pov"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["looking_down", "power_dynamic",
                                "detective_pov"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_mcu_a_clean: chest-up of suspect at A's seated
    # eye level. Camera at y=-1.25 (0.50m from south wall),
    # detective hidden so suspect is alone in frame. Distance
    # 2.10m, 50mm → vertical 0.85m (chest-up MCU).
    cam = make_camera(
        "CAM_mcu_a_clean",
        location=(0.0, -1.25, A_EYE.z),
        target=(A_EYE.x, A_EYE.y, A_EYE.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["seated", "vulnerable"],
        hide=["ACTOR_B:render+shadow"], clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["seated", "vulnerable"],
                    "hide": ["ACTOR_B:render+shadow"],
                    "clean": True,
                    "lens_mm": cam.data.lens})

    # --- CAM_mcu_b_clean: chest-up of detective at B's standing
    # eye level. Camera at y=+1.25 (0.50m from north wall),
    # suspect and chair hidden. Camera-to-target line at z=1.79
    # passes well above table top (z=0.79) and suspect's seated
    # head top (z=1.50).
    cam = make_camera(
        "CAM_mcu_b_clean",
        location=(0.0, +1.25, B_EYE.z),
        target=(B_EYE.x, B_EYE.y, B_EYE.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["standing", "aggressor"],
        hide=["ACTOR_A:render+shadow",
              "Chair_Suspect:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["standing", "aggressor"],
                    "hide": ["ACTOR_A:render+shadow",
                             "Chair_Suspect:render+shadow"],
                    "clean": True,
                    "lens_mm": cam.data.lens})

    # --- CAM_high_angle: 24mm high-angle from west side near
    # ceiling. Both actors visible, table central. Encodes
    # "trapped/cornered" feel with downward perspective.
    #
    # Verified analytically:
    # - Suspect head off-axis: right -0.85m vs half-w 1.018m,
    #   up +0.077m vs half-h 0.573m → comfortable.
    # - Detective head off-axis: right +0.85m vs half-w 0.969m,
    #   up +0.420m vs half-h 0.545m → margins 0.119/0.125m.
    cam = make_camera(
        "CAM_high_angle",
        location=(-1.30, 0.0, 2.30),
        target=(0.0, 0.0, 1.40),
        lens_mm=24.0, shot_type="WIDE",
        use_for=USE_FOR["master"] + ["high_angle",
                                     "trapped",
                                     "table_visible"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "WIDE",
                    "use_for": list(USE_FOR["master"]) +
                               ["high_angle", "trapped",
                                "table_visible"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # -----------------------------------------------------------------
    # 10. Hero / fixed prop registration
    # -----------------------------------------------------------------
    hero_props = []
    mid_x = (actor_a.location.x + actor_b.location.x) / 2
    mid_y = (actor_a.location.y + actor_b.location.y) / 2

    # Determine table surface Z
    prop_z = 0.75  # default surface height
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("desk_") or sn.startswith("table_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                dist = ((wt.x - mid_x)**2 + (wt.y - mid_y)**2) ** 0.5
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
        (-0.20,  0.05),  # HERO_PROP_1 — case file/folder (center-left)
        (0.20,  -0.05),  # HERO_PROP_2 — audio recorder/mic (center-right)
        (0.25,   0.20),  # HERO_PROP_3 — coffee/water mug (suspect's side)
    ]
    _PROP_DEFAULTS = [
        ("document_stack", "flat_paper_object"),
        ("laptop",         "electronic_device"),
        ("mug",            "drinkware"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        px = mid_x + dx
        py = mid_y + dy
        prop_obj = append_asset(props_lib, default_asset, slot_id,
                                (px, py, prop_z))
        if prop_obj is None:
            prop_obj = make_proxy(slot_id, (0.22, 0.15, 0.01),
                                  (px, py, prop_z))
        hero_props.append({
            "id": slot_id,
            "asset_id": default_asset,
            "default_asset": default_asset,
            "surface": "TABLE.surface",
            "category": category,
            "required": False,
            "default_location": [dx, dy]
        })

    fixed_props = []
    if not is_environment_skipped():
        fixed_props.append(
            {"id": "TABLE", "name": "Table_Top",
             "asset_id": "_inline_table",
             "world_position": [0.0, 0.0, 0.0],
             "rotation_euler_deg": [0, 0, 0]}
        )
        fixed_props.append(
            {"id": "CHAIR_A", "name": "Chair_Suspect",
             "asset_id": "dining_chair",
             "world_position": [0.0, +1.00, 0.0],
             "rotation_euler_deg": [0, 0, 180]}
        )
        fixed_props.append(
            {"id": "MIRROR", "name": "OneWay_Mirror",
             "asset_id": "_inline_mirror",
             "world_position": [mirror_x, 0.0, mirror_cz],
             "rotation_euler_deg": [0, 0, 0]}
        )

    # --- Dynamic INSERT cameras for each hero prop slot
    for idx, (dx, dy) in enumerate(_PROP_OFFSETS, start=1):
        add_insert_smart(a_data, b_data,
                   offset_x=dx, offset_y=dy, z=prop_z + 0.45,
                   target_x=dx, target_y=dy, target_z=prop_z,
                   name=f"CAM_insert_hero_{idx}",
                   lens_mm=65.0,
                   cameras_out=cameras)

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
            "hero_props":  hero_props,
            "fixed_props": fixed_props,
        },
        "cameras":  cameras,
        "lighting": lighting,
        "blocking_pattern": BLOCKING_PATTERN,
    }
