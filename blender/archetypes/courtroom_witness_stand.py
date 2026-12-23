"""
archetypes/courtroom_witness_stand.py
======================================

Courtroom scene with witness, lawyer, judge, jury — the most
conventionalized one-of-many dramatic geometry. The "witness on the
stand being questioned" beat is universal across legal drama.

Layout (top-down, +Y north — judge at +Y end, gallery at -Y end):

         ┌──────────────────────────────────────────┐
         │            JUDGE'S BENCH                 │   ← y = +4
         │            ▲ ACTOR_JUDGE                 │
         │                                          │
         │                                          │
         │  ┌────────┐                ┌─────────┐   │   ← y ≈ +2
         │  │WITNESS │                │  JURY   │   │
         │  │ STAND  │                │  BOX    │   │
         │  │  ▲W    │                │ J1 J2 J3│   │
         │  └────────┘                │ J4 J5 J6│   │
         │   (judge's right;          └─────────┘   │     (judge's left)
         │    camera-left from                      │
         │    gallery POV)                          │
         │                                          │
         │                ▲                         │   ← y ≈ +0.5
         │              LAWYER                      │     (standing in well,
         │             (active)                     │      questioning witness)
         │                                          │
         │  ┌─────────┐         ┌─────────┐         │   ← y = -1
         │  │ COUNSEL │         │ COUNSEL │         │
         │  │ TABLE L │         │ TABLE R │         │
         │  │   ▲     │         │   ▲OPP  │         │
         │  │         │         │         │         │
         │  └─────────┘         └─────────┘         │
         │                                          │
         │           — gallery zone —               │   ← y = -3 to -5
         │                                          │
         └──────────────────────────────────────────┘

ACTOR_JUDGE, ACTOR_WITNESS, ACTOR_LAWYER are required (the dramatic
core: the questioned, the questioner, the arbiter).
ACTOR_OPPOSING_COUNSEL and ACTOR_JUROR_01..06 are optional.

The "witness triangle" — witness, questioning lawyer, jury form a
triangle of eyelines. The witness faces the lawyer (and somewhat
toward the jury); the lawyer can pace between counsel tables and the
witness; the jury watches both. Coverage emphasizes:

  - Wide of the geometry (all eyelines visible at once)
  - Tight on witness (the dramatic focal point during testimony)
  - Tight on lawyer (the questioner's stance)
  - Tight on judge (authority, low angle from below)
  - Jury panel reactions
  - OTS lawyer→witness (questioning angle)
  - OTS witness→lawyer (witness's POV of questioner)

DESIGN NOTES (Tier 3):
  - Most prop-heavy archetype to date — four new assets (judge_bench,
    witness_stand, jury_box, counsel_table). The investment is
    justified by how universal courtroom drama is.
  - Asymmetric lateral layout: witness stand on judge's right,
    jury box on judge's left. This is the dominant US/UK/anglophone
    convention. (In some jurisdictions they're reversed; the layout
    is mirrored at scene-realization time for those scripts.)
  - Lawyer is STANDING in the well (mid-question) rather than seated.
    This is the staging for the canonical "interrogation" beat. A
    future variant `courtroom_opening_statements` could have the
    lawyer at the lectern instead.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, lighting_preset_meta, make_area_light,
    snap_world,
    stand_actor, seat_actor,
    set_skip_environment, is_environment_skipped,
)
from ._camera_kit import (
    add_master, USE_FOR, make_camera,
)


META = {
    "archetype_id": "courtroom_witness_stand",
    "version":      "1.0.0",
    "description":  "Courtroom — witness, questioning lawyer, judge, "
                    "jury. The 'witness being interrogated' beat. "
                    "Suited for legal drama, hearings, war tribunals, "
                    "treason trials, parliamentary inquiry — any "
                    "formal-adversarial questioning scene.",
    "num_actors":   12,    # 1 judge + 1 witness + 1 lawyer + 1 opposing + 1 defendant + 6 jurors + 1 lectern
    "min_actors":   3,     # judge, witness, lawyer
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [9.0, 11.0, 4.0],
    "posture_variants": {
        "ACTOR_LAWYER": {
            "seated_at_table": {
                "asset_id": "character_seated_at_table",
                "object_name": "ACTOR_LAWYER",
                "default_posture": "seated_at_table"
            },
            "standing": {
                "asset_id": "character_standing",
                "object_name": "ACTOR_LAWYER__standing",
                "default_posture": "standing"
            }
        },
        "ACTOR_OPPOSING_COUNSEL": {
            "seated_at_table": {
                "asset_id": "character_seated_at_table",
                "object_name": "ACTOR_OPPOSING_COUNSEL",
                "default_posture": "seated_at_table"
            },
            "standing": {
                "asset_id": "character_standing",
                "object_name": "ACTOR_OPPOSING_COUNSEL__standing",
                "default_posture": "standing"
            }
        },
        "ACTOR_DEFENDANT": {
            "seated_at_table": {
                "asset_id": "character_seated_at_table",
                "object_name": "ACTOR_DEFENDANT",
                "default_posture": "seated_at_table"
            },
            "standing": {
                "asset_id": "character_standing",
                "object_name": "ACTOR_DEFENDANT__standing",
                "default_posture": "standing"
            }
        }
    }
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_seated_12p",
    "num_actors": 12,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_JUDGE",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "in_courtroom", "face_to_face_OTS_2P", "judge_position"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_WITNESS",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "in_courtroom", "face_to_face_OTS_2P", "witness_position"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_OPPOSING_COUNSEL",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "in_courtroom", "face_to_face_OTS_2P", "at_counsel_table", "prosecution_position"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_DEFENDANT",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "in_courtroom", "at_counsel_table", "defense_position", "defendant_seated"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_LAWYER",
            "posture": "seated_at_table",
            "zone_tags": ["single_seated", "two_shot_seated", "in_courtroom", "at_counsel_table", "defense_position", "lawyer_seated"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_LECTERN",
            "posture": "standing",
            "zone_tags": ["single_close", "at_lectern", "behind_podium"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": ["table_surface"],
}

# --- Geometry constants ---
# Furniture placement (asset origins — most assets extend +Y from origin)
JUDGE_BENCH_X     =  0.0
JUDGE_BENCH_Y     =  4.0     # asset front face, audience-facing

WITNESS_STAND_X   = -2.30     # judge's right (camera-left from gallery)
WITNESS_STAND_Y   =  3.50     # asset front face

JURY_BOX_X        =  2.5     # judge's left
JURY_BOX_Y        =  2.90     # asset front face (room-facing)

COUNSEL_TABLE_L_X = -1.5
COUNSEL_TABLE_R_X =  1.5
COUNSEL_TABLE_Y   =  1.55

LAWYER_X          =  0.0     # active questioner stands in middle of well
LAWYER_Y          =  0.5

LECT_X            =  0.0
LECT_Y            =  2.70
LECT_D_DIM        =  0.40

# Eye-level reference targets (queried per-actor at runtime)
WELL_CENTER       = (0.0, 0.0, 1.40)
GALLERY_DIRECTION = (0.0, -5.0, 0.0)


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room shell — formal courtroom palette: dark wood floor, warm
    # wood-paneled walls, off-white ceiling
    build_room_shell(rw, rd, rh,
                     floor_color=(0.30, 0.22, 0.16, 1.0),    # dark wood
                     wall_color=(0.60, 0.48, 0.35, 1.0),     # wood paneling
                     ceiling_color=(0.88, 0.86, 0.82, 1.0))  # near-white

    # 2. Lighting — even cool-neutral institutional light. Multiple
    # ceiling lights since 9x11m is too large for the kit's default
    # square-room presets. No dramatic key-on-anyone like the lecture
    # hall — courtroom drama relies on geometry and performance, not
    # lighting separation.
    NEUTRAL_COOL = (0.94, 0.96, 1.00)
    light_objs = []
    for label, lx, ly in [
        ("Light_NW",   -2.5, +2.5),
        ("Light_NE",   +2.5, +2.5),
        ("Light_C",     0.0,  0.0),
        ("Light_SW",   -2.5, -2.5),
        ("Light_SE",   +2.5, -2.5),
    ]:
        light_objs.append(make_area_light(
            label,
            location=(lx, ly, rh - 0.15),
            target=(lx, ly, 0),
            energy=350.0, size=2.0, color=NEUTRAL_COOL))

    lighting = lighting_preset_meta(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Judge's bench — asset extends +Y from origin; placed flush so
    # the platform's BACK edge is near the room's north wall.
    # Total asset depth = 1.50m, so origin at JUDGE_BENCH_Y=4.0 puts
    # the back of the platform at y=5.5 — past room half-depth (5.5).
    # Pull origin south slightly to fit (y=3.5 → back at 5.0). 
    judge_bench = append_asset(props_lib, "judge_bench", "JUDGE_BENCH",
                               (JUDGE_BENCH_X, JUDGE_BENCH_Y, 0))
    if judge_bench is None:
        judge_bench = make_proxy("JUDGE_BENCH", (3.0, 1.5, 1.20),
                                 (JUDGE_BENCH_X,
                                  JUDGE_BENCH_Y + 0.75, 0.60))
    fixed.append({"id": "JUDGE_BENCH", "asset_id": "judge_bench",
                  "location": [JUDGE_BENCH_X, JUDGE_BENCH_Y, 0]})

    # Witness stand — to judge's right (camera-left from gallery).
    # Yaw -90° so the stand's open side (local +Y direction) faces
    # world +X (toward the jury). The audience-facing front panel
    # (local -Y) ends up on the world -X side, hiding the witness's
    # lap from cameras placed in the well.
    witness_stand = append_asset(props_lib, "witness_stand",
                                 "WITNESS_STAND",
                                 (WITNESS_STAND_X, WITNESS_STAND_Y, 0),
                                 yaw_deg=-90)
    if witness_stand is None:
        witness_stand = make_proxy("WITNESS_STAND", (0.85, 0.85, 1.00),
                                   (WITNESS_STAND_X, WITNESS_STAND_Y, 0.50))
    fixed.append({"id": "WITNESS_STAND", "asset_id": "witness_stand",
                  "location": [WITNESS_STAND_X, WITNESS_STAND_Y, 0],
                  "yaw_deg": -90})

    # Jury box — on judge's left side (positive X). Asset extends in
    # +Y from origin (interior of box); we want the front railing
    # facing -X (toward the room). Yaw 90° rotates the asset's +Y
    # into world +X, so the box opens toward +X (interior) — wrong.
    # We need front to face -X, so yaw=-90° (or 270°).
    jury_box = append_asset(props_lib, "jury_box", "JURY_BOX",
                            (JURY_BOX_X, JURY_BOX_Y, 0),
                            yaw_deg=-90)
    if jury_box is None:
        jury_box = make_proxy("JURY_BOX", (1.40, 2.40, 0.95),
                              (JURY_BOX_X + 0.60, JURY_BOX_Y, 0.475))
    fixed.append({"id": "JURY_BOX", "asset_id": "jury_box",
                  "location": [JURY_BOX_X, JURY_BOX_Y, 0],
                  "yaw_deg": -90})

    # Two counsel tables in the well, facing the judge (+Y direction).
    counsel_l = append_asset(props_lib, "counsel_table",
                             "COUNSEL_TABLE_L",
                             (COUNSEL_TABLE_L_X, COUNSEL_TABLE_Y, 0))
    if counsel_l is None:
        counsel_l = make_proxy("COUNSEL_TABLE_L", (1.40, 0.70, 0.75),
                               (COUNSEL_TABLE_L_X,
                                COUNSEL_TABLE_Y, 0.375))
    fixed.append({"id": "COUNSEL_TABLE_L", "asset_id": "counsel_table",
                  "location": [COUNSEL_TABLE_L_X, COUNSEL_TABLE_Y, 0]})

    counsel_r = append_asset(props_lib, "counsel_table",
                             "COUNSEL_TABLE_R",
                             (COUNSEL_TABLE_R_X, COUNSEL_TABLE_Y, 0))
    if counsel_r is None:
        counsel_r = make_proxy("COUNSEL_TABLE_R", (1.40, 0.70, 0.75),
                               (COUNSEL_TABLE_R_X,
                                COUNSEL_TABLE_Y, 0.375))
    fixed.append({"id": "COUNSEL_TABLE_R", "asset_id": "counsel_table",
                  "location": [COUNSEL_TABLE_R_X, COUNSEL_TABLE_Y, 0]})

    # Chairs — judge's chair (on platform), witness's chair (on
    # platform), opposing-counsel chair (behind right counsel table),
    # and 6 juror chairs (in jury box).
    chairs = {}

    # Judge's chair — on the platform, at the judge_position snap.
    # Yaw=180 so backrest is at +Y (against back wall) and chair faces
    # -Y (toward audience).
    judge_seat_world = (snap_world(judge_bench, "judge_position")
                        if (judge_bench is not None and not judge_bench.get("is_proxy")) else None)
    if is_environment_skipped():
        import bpy as _bpy
        judge_chair_obj = _bpy.data.objects.get("courtroom_main__judge_chair_seat")
        if judge_chair_obj:
            judge_seat_world = judge_chair_obj.matrix_world.translation.copy()

    if judge_seat_world is not None:
        jc_xyz = (judge_seat_world.x, judge_seat_world.y,
                  judge_seat_world.z)
    else:
        jc_xyz = (JUDGE_BENCH_X, JUDGE_BENCH_Y + 0.95, 0.40)
    judge_chair = append_asset(props_lib, "dining_chair", "CHAIR_JUDGE",
                               jc_xyz, yaw_deg=180)
    if judge_chair is None:
        judge_chair = make_proxy("CHAIR_JUDGE", (0.45, 0.45, 0.95),
                                 (jc_xyz[0], jc_xyz[1],
                                  jc_xyz[2] + 0.475))
    chairs["CHAIR_JUDGE"] = judge_chair
    fixed.append({"id": "CHAIR_JUDGE", "asset_id": "dining_chair",
                  "location": list(jc_xyz), "yaw_deg": 180})

    # Witness's chair — on the witness-stand platform. After the
    # stand's yaw=-90, the witness_seat snap is at world position
    # (WITNESS_STAND_X + 0.525, WITNESS_STAND_Y, STAND_H).
    # Chair yaw=-90 puts backrest at world -X (behind witness who
    # is now facing +X toward the jury).
    witness_seat_world = (snap_world(witness_stand, "witness_seat")
                          if (witness_stand is not None and not witness_stand.get("is_proxy")) else None)
    if is_environment_skipped():
        import bpy as _bpy
        wit_chair_obj = _bpy.data.objects.get("courtroom_main__witness_chair_seat")
        if wit_chair_obj:
            witness_seat_world = wit_chair_obj.matrix_world.translation.copy()

    if witness_seat_world is not None:
        wc_xyz = (witness_seat_world.x, witness_seat_world.y,
                  witness_seat_world.z)
    else:
        wc_xyz = (WITNESS_STAND_X + 0.525, WITNESS_STAND_Y, 0.20)
    witness_chair = append_asset(props_lib, "dining_chair",
                                 "CHAIR_WITNESS",
                                 wc_xyz, yaw_deg=-90)
    if witness_chair is None:
        witness_chair = make_proxy("CHAIR_WITNESS", (0.45, 0.45, 0.95),
                                   (wc_xyz[0], wc_xyz[1],
                                    wc_xyz[2] + 0.475))
    chairs["CHAIR_WITNESS"] = witness_chair
    fixed.append({"id": "CHAIR_WITNESS", "asset_id": "dining_chair",
                  "location": list(wc_xyz), "yaw_deg": -90})

    # Opposing counsel's chair — behind right counsel table, facing
    # judge. We want two chairs south of right counsel table.
    opp_seat_world = (snap_world(counsel_r, "seat_facing_pos")
                      if (counsel_r is not None and not counsel_r.get("is_proxy")) else None)
    if is_environment_skipped():
        import bpy as _bpy
        opp_chair_obj = _bpy.data.objects.get("courtroom_main__prosecution_chair_0_seat")
        if opp_chair_obj:
            opp_seat_world = opp_chair_obj.matrix_world.translation.copy()
    if opp_seat_world is not None:
        oc_xyz_base = (opp_seat_world.x, opp_seat_world.y, 0)
    else:
        oc_xyz_base = (COUNSEL_TABLE_R_X, COUNSEL_TABLE_Y - 0.75, 0)

    # Prosecutor sits closest to center line (X = 1.5 - 0.4 = 1.1)
    oc_xyz = (oc_xyz_base[0] - 0.4, oc_xyz_base[1], oc_xyz_base[2])
    opp_chair = append_asset(props_lib, "dining_chair",
                             "CHAIR_OPPOSING_COUNSEL",
                             oc_xyz, yaw_deg=0)
    if opp_chair is None:
        opp_chair = make_proxy("CHAIR_OPPOSING_COUNSEL",
                               (0.45, 0.45, 0.95),
                               (oc_xyz[0], oc_xyz[1], oc_xyz[2] + 0.475))
    chairs["CHAIR_OPPOSING_COUNSEL"] = opp_chair
    fixed.append({"id": "CHAIR_OPPOSING_COUNSEL",
                  "asset_id": "dining_chair",
                  "location": list(oc_xyz), "yaw_deg": 0})

    # Co-counsel (X = 1.5 + 0.4 = 1.9)
    oc2_xyz = (oc_xyz_base[0] + 0.4, oc_xyz_base[1], oc_xyz_base[2])
    opp_chair2 = append_asset(props_lib, "dining_chair",
                              "CHAIR_OPPOSING_COUNSEL_2",
                              oc2_xyz, yaw_deg=0)
    if opp_chair2 is None:
        opp_chair2 = make_proxy("CHAIR_OPPOSING_COUNSEL_2",
                                (0.45, 0.45, 0.95),
                                (oc2_xyz[0], oc2_xyz[1], oc2_xyz[2] + 0.475))
    chairs["CHAIR_OPPOSING_COUNSEL_2"] = opp_chair2
    fixed.append({"id": "CHAIR_OPPOSING_COUNSEL_2",
                  "asset_id": "dining_chair",
                  "location": list(oc2_xyz), "yaw_deg": 0})

    # Defendant's chair & Defense Lawyer's chair — behind left counsel table, facing judge.
    def_seat_world = (snap_world(counsel_l, "seat_facing_pos")
                      if (counsel_l is not None and not counsel_l.get("is_proxy")) else None)
    if is_environment_skipped():
        import bpy as _bpy
        def_chair_obj = _bpy.data.objects.get("courtroom_main__defense_chair_0_seat")
        if def_chair_obj:
            def_seat_world = def_chair_obj.matrix_world.translation.copy()
    if def_seat_world is not None:
        dc_xyz_base = (def_seat_world.x, def_seat_world.y, 0)
    else:
        dc_xyz_base = (COUNSEL_TABLE_L_X, COUNSEL_TABLE_Y - 0.75, 0)

    # Defendant sits on the outer side (X = -1.5 - 0.4 = -1.9)
    dc_xyz = (dc_xyz_base[0] - 0.4, dc_xyz_base[1], dc_xyz_base[2])
    def_chair = append_asset(props_lib, "dining_chair",
                             "CHAIR_DEFENDANT",
                             dc_xyz, yaw_deg=0)
    if def_chair is None:
        def_chair = make_proxy("CHAIR_DEFENDANT",
                               (0.45, 0.45, 0.95),
                               (dc_xyz[0], dc_xyz[1], dc_xyz[2] + 0.475))
    chairs["CHAIR_DEFENDANT"] = def_chair
    fixed.append({"id": "CHAIR_DEFENDANT",
                  "asset_id": "dining_chair",
                  "location": list(dc_xyz), "yaw_deg": 0})

    # Defense lawyer sits on the inner side (X = -1.5 + 0.4 = -1.1)
    lc_xyz = (dc_xyz_base[0] + 0.4, dc_xyz_base[1], dc_xyz_base[2])
    lawyer_chair = append_asset(props_lib, "dining_chair",
                                "CHAIR_LAWYER",
                                lc_xyz, yaw_deg=0)
    if lawyer_chair is None:
        lawyer_chair = make_proxy("CHAIR_LAWYER",
                                 (0.45, 0.45, 0.95),
                                 (lc_xyz[0], lc_xyz[1], lc_xyz[2] + 0.475))
    chairs["CHAIR_LAWYER"] = lawyer_chair
    fixed.append({"id": "CHAIR_LAWYER",
                  "asset_id": "dining_chair",
                  "location": list(lc_xyz), "yaw_deg": 0})

    # Juror chairs — 6 chairs at jury_box's seat_01..06 snaps.
    # After jury_box yaw=-90, the box's interior faces +X (toward
    # north wall) — wait, that's wrong. Let me re-trace: the asset
    # is built with front railing at -Y (origin face). With yaw=-90
    # (rotation around Z by -90°), the front faces -X. So in world,
    # jurors are at world x > JURY_BOX_X, facing -X (toward room).
    # After yaw=-90, front railing of jury_box at world x=JURY_BOX_X.
    # Seats spread in world +X direction beyond the railing.
    juror_chairs = []
    for n in range(1, 7):
        seat_snap = f"seat_{n:02d}"
        seat_world = (snap_world(jury_box, seat_snap)
                      if (jury_box is not None and not jury_box.get("is_proxy")) else None)
        chair_obj = None
        if is_environment_skipped():
            row_name = "front" if n <= 3 else "back"
            col_idx = (n - 1) % 3
            standing_set_chair_name = f"courtroom_main__jury_chair_{row_name}_{col_idx}"
            import bpy as _bpy
            chair_obj = _bpy.data.objects.get(standing_set_chair_name)
            if chair_obj:
                seat_world = snap_world(chair_obj, "seat")
        if seat_world is not None:
            jcx, jcy, jcz = seat_world.x, seat_world.y, seat_world.z
        else:
            # Fallback: 3 across × 2 rows around jury_box_x/jury_box_y
            row = (n - 1) // 3
            col = (n - 1) % 3
            jcx = JURY_BOX_X + 0.40 + row * 0.55
            jcy = JURY_BOX_Y + (-0.6 + col * 0.6)
            jcz = 0
        chair_id = f"CHAIR_JUROR_{n:02d}"
        # Jurors face -X (toward the room), so chair yaw = ... in
        # local-asset terms, the chair's backrest is at -Y by default.
        # We want backrest at +X, so yaw = 90°.
        chair = append_asset(props_lib, "dining_chair", chair_id,
                             (jcx, jcy, jcz), yaw_deg=90)
        if chair is None:
            chair = make_proxy(chair_id, (0.45, 0.45, 0.95),
                               (jcx, jcy, jcz + 0.475))
        chairs[chair_id] = chair
        juror_chairs.append((chair_id, chair_obj if (is_environment_skipped() and chair_obj) else chair, n))
        fixed.append({"id": chair_id, "asset_id": "dining_chair",
                      "location": [jcx, jcy, jcz], "yaw_deg": 90})

    # 4. Actors
    actors     = []
    actor_data = {}

    # --- ACTOR_JUDGE: seated, behind bench, facing audience (-Y).
    # Use character_seated_at_bar (NOT character_seated) so the judge's
    # hands rest on the bench top instead of in the lap. Math: chair
    # seat z=0.85 (chair on 0.40m platform), actor lift z=0.85-0.52=0.33,
    # hand local z=0.87 → world hand z=0.33+0.87=1.20 = bench top. ✓
    judge_pos_xy = (jc_xyz[0], jc_xyz[1])
    actor_judge = append_asset(props_lib, "character_seated_at_bar",
                               "ACTOR_JUDGE",
                               (judge_pos_xy[0], judge_pos_xy[1], 0))
    if actor_judge is None:
        actor_judge = make_proxy("ACTOR_JUDGE", (0.5, 0.5, 1.4),
                                 (judge_pos_xy[0], judge_pos_xy[1], 0.7))
    judge_face_target = (0, -3.0, 0)  # looking out over the courtroom
    if zone_assignments:
        judge_data = seat_actor(actor_judge, zone_assignments.get("ACTOR_JUDGE"),
                                face_target=judge_face_target,
                                posture="seated_at_table")
    else:
        judge_data = seat_actor(actor_judge, judge_chair or judge_seat_world,
                                face_target=judge_face_target,
                                posture="seated_at_table")
    actor_data["ACTOR_JUDGE"] = judge_data
    actors.append({"id": "ACTOR_JUDGE", "asset_id": "character_seated_at_bar",
                   "default_position": "judge_bench",
                   "role_hint": "judge",
                   "required": True, "posture": "seated_at_table"})

    # --- ACTOR_WITNESS: seated in stand, facing the JURY (the user's
    # convention — gives jurors a clear view of the witness's face).
    # Jury panel center ≈ (3.5, 1.4); witness can angle their head
    # toward the lawyer when needed but their body is jury-oriented.
    witness_pos_xy = (wc_xyz[0], wc_xyz[1])
    actor_witness = append_asset(props_lib, "character_seated",
                                 "ACTOR_WITNESS",
                                 (witness_pos_xy[0],
                                  witness_pos_xy[1], 0))
    if actor_witness is None:
        actor_witness = make_proxy("ACTOR_WITNESS", (0.5, 0.5, 1.4),
                                   (witness_pos_xy[0],
                                    witness_pos_xy[1], 0.7))
    witness_face_target = (0.0, -3.0, 1.50)  # face south toward well/active lawyer
    if zone_assignments:
        witness_data = seat_actor(actor_witness, zone_assignments.get("ACTOR_WITNESS"),
                                  face_target=witness_face_target,
                                  posture="seated")
    else:
        witness_data = seat_actor(actor_witness, witness_chair or witness_seat_world,
                                  face_target=witness_face_target,
                                  posture="seated")
    actor_data["ACTOR_WITNESS"] = witness_data
    actors.append({"id": "ACTOR_WITNESS", "asset_id": "character_seated",
                   "default_position": "witness_stand",
                   "role_hint": "witness",
                   "required": True, "posture": "seated"})

    def hide_object_recursive(obj):
        if obj is None:
            return
        if not isinstance(obj, dict):
            if hasattr(obj, "hide_render"):
                obj.hide_render = True
                obj.hide_viewport = True
                if hasattr(obj, "children_recursive"):
                    for child in obj.children_recursive:
                        child.hide_render = True
                        child.hide_viewport = True

    # --- ACTOR_LAWYER: seated at the defense table (default)
    actor_lawyer = append_asset(props_lib, "character_seated_at_table",
                                "ACTOR_LAWYER",
                                (lc_xyz[0], lc_xyz[1], 0))
    if actor_lawyer is None:
        actor_lawyer = make_proxy("ACTOR_LAWYER", (0.5, 0.5, 1.4),
                                  (lc_xyz[0], lc_xyz[1], 0.7))
    lawyer_seated_face_target = (0, JUDGE_BENCH_Y, 1.50)  # face judge
    if zone_assignments:
        lawyer_data = seat_actor(actor_lawyer, zone_assignments.get("ACTOR_LAWYER"),
                                 face_target=lawyer_seated_face_target,
                                 posture="seated_at_table")
    else:
        lawyer_data = seat_actor(actor_lawyer, lawyer_chair,
                                 face_target=lawyer_seated_face_target,
                                 posture="seated_at_table")
    actor_data["ACTOR_LAWYER"] = lawyer_data
    actors.append({"id": "ACTOR_LAWYER", "asset_id": "character_seated_at_table",
                   "default_position": "counsel_table_left",
                   "role_hint": "defense_lawyer",
                   "required": True, "posture": "seated_at_table"})

    # --- ACTOR_LAWYER__standing: standing in the well, facing the witness (alternate)
    actor_lawyer_standing = append_asset(props_lib, "character_standing",
                                         "ACTOR_LAWYER__standing",
                                         (LAWYER_X, LAWYER_Y, 0))
    if actor_lawyer_standing is None:
        actor_lawyer_standing = make_proxy("ACTOR_LAWYER__standing",
                                           (0.5, 0.5, 1.85),
                                           (LAWYER_X, LAWYER_Y, 0.93))
    lawyer_standing_data = stand_actor(actor_lawyer_standing,
                                       location=(LAWYER_X, LAWYER_Y, 0),
                                       face_target=actor_witness,
                                       posture="standing")
    hide_object_recursive(actor_lawyer_standing)

    # --- ACTOR_OPPOSING_COUNSEL: seated at right counsel table,
    # facing judge. Optional. (default)
    opp_pos_xy = (oc_xyz[0], oc_xyz[1])
    actor_opp = append_asset(props_lib, "character_seated_at_table",
                             "ACTOR_OPPOSING_COUNSEL",
                             (opp_pos_xy[0], opp_pos_xy[1], 0))
    if actor_opp is None:
        actor_opp = make_proxy("ACTOR_OPPOSING_COUNSEL",
                               (0.5, 0.5, 1.4),
                               (opp_pos_xy[0], opp_pos_xy[1], 0.7))
    opp_face_target = (0, JUDGE_BENCH_Y, 1.50)  # face judge
    if zone_assignments:
        opp_data = seat_actor(actor_opp, zone_assignments.get("ACTOR_OPPOSING_COUNSEL"),
                              face_target=opp_face_target,
                              posture="seated_at_table")
    else:
        opp_data = seat_actor(actor_opp, opp_chair or opp_seat_world,
                              face_target=opp_face_target,
                              posture="seated_at_table")
    actor_data["ACTOR_OPPOSING_COUNSEL"] = opp_data
    actors.append({"id": "ACTOR_OPPOSING_COUNSEL",
                   "asset_id": "character_seated_at_table",
                   "default_position": "counsel_table_right",
                   "role_hint": "opposing_counsel",
                   "required": False, "posture": "seated_at_table"})

    # --- ACTOR_OPPOSING_COUNSEL__standing: standing at the right table (alternate)
    actor_opp_standing = append_asset(props_lib, "character_standing",
                                      "ACTOR_OPPOSING_COUNSEL__standing",
                                      (opp_pos_xy[0], opp_pos_xy[1], 0))
    if actor_opp_standing is None:
        actor_opp_standing = make_proxy("ACTOR_OPPOSING_COUNSEL__standing",
                                        (0.5, 0.5, 1.85),
                                        (opp_pos_xy[0], opp_pos_xy[1], 0.93))
    opp_standing_data = stand_actor(actor_opp_standing,
                                    location=(opp_pos_xy[0], opp_pos_xy[1], 0),
                                    face_target=actor_witness,
                                    posture="standing")
    hide_object_recursive(actor_opp_standing)

    # --- ACTOR_DEFENDANT: seated at left counsel table,
    # facing judge. Optional. (default)
    def_pos_xy = (dc_xyz[0], dc_xyz[1])
    actor_def = append_asset(props_lib, "character_seated_at_table",
                             "ACTOR_DEFENDANT",
                             (def_pos_xy[0], def_pos_xy[1], 0))
    if actor_def is None:
        actor_def = make_proxy("ACTOR_DEFENDANT",
                               (0.5, 0.5, 1.4),
                               (def_pos_xy[0], def_pos_xy[1], 0.7))
    def_face_target = (0, JUDGE_BENCH_Y, 1.50)  # face judge
    if zone_assignments:
        def_data = seat_actor(actor_def, zone_assignments.get("ACTOR_DEFENDANT"),
                              face_target=def_face_target,
                              posture="seated_at_table")
    else:
        def_data = seat_actor(actor_def, def_chair or def_seat_world,
                              face_target=def_face_target,
                              posture="seated_at_table")
    actor_data["ACTOR_DEFENDANT"] = def_data
    actors.append({"id": "ACTOR_DEFENDANT",
                   "asset_id": "character_seated_at_table",
                   "default_position": "counsel_table_left",
                   "role_hint": "defendant",
                   "required": False, "posture": "seated_at_table"})

    # --- ACTOR_DEFENDANT__standing: standing at left table (alternate)
    actor_def_standing = append_asset(props_lib, "character_standing",
                                      "ACTOR_DEFENDANT__standing",
                                      (def_pos_xy[0], def_pos_xy[1], 0))
    if actor_def_standing is None:
        actor_def_standing = make_proxy("ACTOR_DEFENDANT__standing",
                                        (0.5, 0.5, 1.85),
                                        (def_pos_xy[0], def_pos_xy[1], 0.93))
    def_standing_data = stand_actor(actor_def_standing,
                                    location=(def_pos_xy[0], def_pos_xy[1], 0),
                                    face_target=actor_witness,
                                    posture="standing")
    hide_object_recursive(actor_def_standing)

    # --- ACTOR_LECTERN: standing at lectern, facing judge (north) (default/active posture is standing)
    lectern_stand_x = LECT_X
    lectern_stand_y = LECT_Y - LECT_D_DIM / 2 - 0.30  # behind lectern
    actor_lectern = append_asset(props_lib, "character_standing",
                                 "ACTOR_LECTERN",
                                 (lectern_stand_x, lectern_stand_y, 0))
    if actor_lectern is None:
        actor_lectern = make_proxy("ACTOR_LECTERN",
                                   (0.5, 0.5, 1.85),
                                   (lectern_stand_x, lectern_stand_y, 0.93))
    lectern_face_target = (0, JUDGE_BENCH_Y, 1.50)  # face judge
    if zone_assignments:
        lectern_data = stand_actor(actor_lectern,
                                   zone_assignments.get("ACTOR_LECTERN"),
                                   face_target=lectern_face_target,
                                   posture="standing")
    else:
        lectern_data = stand_actor(actor_lectern,
                                   location=(lectern_stand_x, lectern_stand_y, 0),
                                   face_target=lectern_face_target,
                                   posture="standing")
    actor_data["ACTOR_LECTERN"] = lectern_data
    actors.append({"id": "ACTOR_LECTERN", "asset_id": "character_standing",
                   "default_position": "lectern_zone",
                   "role_hint": "lectern_speaker",
                   "required": False, "posture": "standing"})

    # --- ACTOR_JUROR_01..06: seated in jury box, facing the room
    # (toward witness/lawyer). Optional.
    for chair_id, chair, n in juror_chairs:
        actor_id = f"ACTOR_JUROR_{n:02d}"
        seat_world_raw = None
        if is_environment_skipped():
            row_name = "front" if n <= 3 else "back"
            col_idx = (n - 1) % 3
            standing_set_seat_name = f"courtroom_main__jury_chair_{row_name}_{col_idx}_seat"
            import bpy as _bpy
            seat_obj = _bpy.data.objects.get(standing_set_seat_name)
            if seat_obj:
                seat_world_raw = seat_obj.matrix_world.translation.copy()

        if seat_world_raw is None:
            seat_world_raw = (snap_world(chair, "seat")
                              if (chair is not None and not chair.get("is_proxy")) else None)

        if seat_world_raw is not None:
            jxy = (seat_world_raw.x, seat_world_raw.y)
            jcz = seat_world_raw.z
        else:
            row = (n - 1) // 3
            col = (n - 1) % 3
            jxy = (JURY_BOX_X + 0.40 + row * 0.55,
                   JURY_BOX_Y + (-0.6 + col * 0.6))
            jcz = 0

        actor = append_asset(props_lib, "character_seated", actor_id,
                             (jxy[0], jxy[1], 0))
        if actor is None:
            actor = make_proxy(actor_id, (0.5, 0.5, 1.4),
                               (jxy[0], jxy[1], 0.7))

        juror_face_target = (WITNESS_STAND_X, WITNESS_STAND_Y - 0.30, 1.50)
        if seat_world_raw is not None:
            jdata = seat_actor(actor, seat_world_raw,
                               face_target=juror_face_target,
                               posture="seated")
        else:
            jdata = seat_actor(actor, chair,
                               face_target=juror_face_target,
                               posture="seated")
        actor_data[actor_id] = jdata

        # default_position rows: 1-3 are front, 4-6 are back
        row_label = "front" if n <= 3 else "back"
        col_idx   = ((n - 1) % 3)
        col_label = ["L", "C", "R"][col_idx]
        actors.append({"id": actor_id, "asset_id": "character_seated",
                       "default_position": f"jury_{row_label}_{col_label}",
                       "role_hint": "juror",
                       "required": False, "posture": "seated"})

    # 5. No hero prop (procedural geometry IS the dramatic content)
    hero_props = []

    # 6. Cameras
    cameras = []

    # Eye references
    judge_eye   = judge_data["eye"]
    witness_eye = witness_data["eye"]
    lawyer_eye  = lawyer_standing_data["eye"]

    # --- Master: from gallery POV, eye level, wide of full courtroom.
    # 28mm at distance ~9m from witness covers the whole geometry.
    add_master("CAM_master",
               location=(0, -rd/2 + 0.5, 1.85),
               target=(0, 1.5, 1.40),
               lens_mm=28.0,
               cameras_out=cameras)

    # --- Master South-East (alternate corner master)
    add_master("CAM_master_se",
               location=(3.8, -4.8, 2.0),
               target=(-0.5, 2.0, 1.40),
               lens_mm=24.0,
               cameras_out=cameras)

    # --- Master South-West (alternate corner master)
    add_master("CAM_master_sw",
               location=(-3.8, -4.8, 2.0),
               target=(0.5, 2.0, 1.40),
               lens_mm=24.0,
               cameras_out=cameras)

    # --- Well Center Master (looking north down center aisle)
    add_master("CAM_master_well_north",
               location=(0.0, -0.80, 1.80),
               target=(0.0, 3.00, 1.20),
               lens_mm=24.0,
               cameras_out=cameras)

    # --- Witness single (clean): camera in well, around lawyer's
    # position, looking at witness. All other actors hidden so the
    # framing isolates witness against the back wall / judge bench.
    #
    # Distance from (0, +0.5) to witness_eye ≈ 3.2m. At 85mm:
    # vertical extent = 3.2 × 20.25/85 = 0.76m. Aim drop 0.10 puts
    # eye in upper third; head + shoulders + upper chest fits, with
    # the witness-stand front panel visible at frame bottom.
    witness_hide = [f"{aid}:render+shadow" for aid in actor_data
                    if aid != "ACTOR_WITNESS"]
    cam_witness = make_camera(
        "CAM_witness_single",
        location=(LAWYER_X, LAWYER_Y, lawyer_eye.z),
        target=(witness_eye.x, witness_eye.y, witness_eye.z - 0.10),
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["interrogation_subject"],
        hide=witness_hide, clean=True,
    )
    cameras.append({"name": cam_witness.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["interrogation_subject"],
                    "hide": list(witness_hide), "clean": True,
                    "lens_mm": cam_witness.data.lens})

    # --- Witness tight CU (clean)
    cam_witness_cu = make_camera(
        "CAM_witness_cu",
        location=(LAWYER_X, LAWYER_Y, lawyer_eye.z),
        target=(witness_eye.x, witness_eye.y, witness_eye.z - 0.10),
        lens_mm=135.0, shot_type="CU",
        use_for=USE_FOR["cu_clean"] + ["interrogation_subject"],
        hide=witness_hide, clean=True,
    )
    cameras.append({"name": cam_witness_cu.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]) +
                               ["interrogation_subject"],
                    "hide": list(witness_hide), "clean": True,
                    "lens_mm": cam_witness_cu.data.lens})

    # --- Lawyer single (clean): from witness POV (their general
    # direction), looking at lawyer. Camera at witness eye height —
    # creates a slight low-angle on standing lawyer (witness eye
    # ~1.51m, lawyer eye ~1.79m), which reads as the witness "looked
    # up at" by the lawyer.
    lawyer_hide = [f"{aid}:render+shadow" for aid in actor_data
                   if aid != "ACTOR_LAWYER"]
    # Camera between witness stand and lawyer, witness-side, at
    # witness eye height
    cam_lawyer_pos_x = (WITNESS_STAND_X + LAWYER_X) / 2
    cam_lawyer_pos_y = (witness_eye.y + LAWYER_Y) / 2
    cam_lawyer = make_camera(
        "CAM_lawyer_single",
        location=(cam_lawyer_pos_x, cam_lawyer_pos_y, witness_eye.z),
        target=(lawyer_eye.x, lawyer_eye.y, lawyer_eye.z - 0.05),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["questioner"],
        hide=lawyer_hide, clean=True,
    )
    cameras.append({"name": cam_lawyer.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["questioner"],
                    "hide": list(lawyer_hide), "clean": True,
                    "lens_mm": cam_lawyer.data.lens})

    # --- Lawyer tight CU (clean)
    cam_lawyer_cu = make_camera(
        "CAM_lawyer_cu",
        location=(cam_lawyer_pos_x, cam_lawyer_pos_y, witness_eye.z),
        target=(lawyer_eye.x, lawyer_eye.y, lawyer_eye.z - 0.05),
        lens_mm=85.0, shot_type="CU",
        use_for=USE_FOR["cu_clean"] + ["questioner"],
        hide=lawyer_hide, clean=True,
    )
    cameras.append({"name": cam_lawyer_cu.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]) +
                               ["questioner"],
                    "hide": list(lawyer_hide), "clean": True,
                    "lens_mm": cam_lawyer_cu.data.lens})

    # --- Judge MCU (clean): low angle from well, looking up at judge
    # Distance from (0, +1.0, 1.20) to judge_eye ≈ 3.7m.
    # 65mm → vertical extent ≈ 1.15m (head, shoulders, upper bench, authority framing).
    judge_hide = [f"{aid}:render+shadow" for aid in actor_data
                  if aid != "ACTOR_JUDGE"]
    cam_judge_mcu = make_camera(
        "CAM_judge_mcu",
        location=(0.0, +1.0, 1.20),
        target=(judge_eye.x, judge_eye.y, judge_eye.z),
        lens_mm=65.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["authority", "ruling", "dialogue_exchange", "reaction"],
        hide=judge_hide, clean=True,
    )
    cameras.append({"name": cam_judge_mcu.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["authority", "ruling", "dialogue_exchange", "reaction"],
                    "hide": list(judge_hide), "clean": True,
                    "lens_mm": cam_judge_mcu.data.lens})

    # --- Judge CU (clean): tighter on judge's face
    cam_judge_cu = make_camera(
        "CAM_judge_cu",
        location=(0.0, +1.0, 1.20),
        target=(judge_eye.x, judge_eye.y, judge_eye.z),
        lens_mm=100.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["authority", "ruling", "emotional_climax", "revelation"],
        hide=judge_hide, clean=True,
    )
    cameras.append({"name": cam_judge_cu.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]) +
                               ["authority", "ruling", "emotional_climax", "revelation"],
                    "hide": list(judge_hide), "clean": True,
                    "lens_mm": cam_judge_cu.data.lens})

    # --- Jury panel: reaction shot from the well, slight 3/4 angle.
    # After jury_box yaw=-90, the box extends in world +X (not +Y),
    # so juror block CENTER is at world (JURY_BOX_X + 0.75,
    # JURY_BOX_Y, ~1.45) ≈ (3.25, 1.4, 1.45) — the front row at
    # x=3.25 spanning y=0.65..2.15 (1.5m wide).
    #
    # Camera at (0.5, 0.5) — just off the lawyer's standing position,
    # slightly off-axis from the jury for a 3/4 view rather than
    # dead-on. Distance ~2.9m. At 50mm: horizontal extent 2.08m
    # (fits the 1.5m juror spread with margin), vertical 1.17m
    # (heads + shoulders + box railing). Frame center z=1.45 puts
    # juror eyes (z≈1.51) just above center.
    jury_target_x = 3.70 if is_environment_skipped() else (JURY_BOX_X + 0.75)
    jury_target_y = 2.90 if is_environment_skipped() else JURY_BOX_Y
    cam_jury = make_camera(
        "CAM_jury_panel",
        location=(0.5, 0.5, 1.55),
        target=(jury_target_x, jury_target_y, 1.45),
        lens_mm=50.0, shot_type="MS",
        use_for=["jury_reaction", "audience_block",
                 "establishing", "judgment"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_jury.name, "type": "MS",
                    "use_for": ["jury_reaction", "audience_block",
                                "establishing", "judgment"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_jury.data.lens})

    # --- OTS lawyer-to-witness: behind lawyer's near shoulder,
    # looking at witness. Lawyer's shoulder forms foreground frame.
    # Lawyer faces witness; behind lawyer is +Y direction roughly,
    # opposite to facing. Lawyer at (0, +0.5), witness at (-2.5, +2.2).
    # Lawyer facing direction: (-2.5, +1.7). Behind lawyer: (+2.5, -1.7) normalized.
    lawyer_to_witness = (WITNESS_STAND_X - LAWYER_X,
                          witness_eye.y - LAWYER_Y)
    d = math.sqrt(lawyer_to_witness[0]**2 + lawyer_to_witness[1]**2)
    fwd_x, fwd_y = lawyer_to_witness[0]/d, lawyer_to_witness[1]/d
    # Behind lawyer (opposite of facing)
    behind_x = LAWYER_X - fwd_x * 0.85
    behind_y = LAWYER_Y - fwd_y * 0.85
    # Lateral offset so lawyer's shoulder is on one side of frame.
    # Perpendicular to facing direction (rotate 90° CCW): (-fwd_y, fwd_x)
    lat_x = -fwd_y * 0.45
    lat_y = +fwd_x * 0.45
    cam_ots_lw = make_camera(
        "CAM_ots_lawyer_to_witness",
        location=(behind_x + lat_x, behind_y + lat_y,
                  lawyer_eye.z - 0.05),
        target=(witness_eye.x, witness_eye.y, witness_eye.z - 0.05),
        lens_mm=60.0, shot_type="MS",
        use_for=["ots", "interrogation", "dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_ots_lw.name, "type": "MS",
                    "use_for": ["ots", "interrogation",
                                "dialogue_exchange"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_ots_lw.data.lens})

    # --- OTS witness-to-lawyer: behind witness's near shoulder,
    # looking at lawyer. Reverse of the above.
    witness_to_lawyer = (LAWYER_X - witness_eye.x,
                         LAWYER_Y - witness_eye.y)
    d = math.sqrt(witness_to_lawyer[0]**2 + witness_to_lawyer[1]**2)
    fwd_x, fwd_y = witness_to_lawyer[0]/d, witness_to_lawyer[1]/d
    behind_x = witness_eye.x - fwd_x * 0.85
    behind_y = witness_eye.y - fwd_y * 0.85
    lat_x = -fwd_y * 0.45
    lat_y = +fwd_x * 0.45
    cam_ots_wl = make_camera(
        "CAM_ots_witness_to_lawyer",
        location=(behind_x + lat_x, behind_y + lat_y,
                  witness_eye.z - 0.05),
        target=(lawyer_eye.x, lawyer_eye.y, lawyer_eye.z - 0.10),
        lens_mm=60.0, shot_type="MS",
        use_for=["ots", "interrogation", "dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_ots_wl.name, "type": "MS",
                    "use_for": ["ots", "interrogation",
                                "dialogue_exchange"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_ots_wl.data.lens})

    # --- Desk MCU/CU for Prosecutor (Right desk, X = 1.1)
    cam_pros_mcu = make_camera(
        "CAM_prosecutor_desk_mcu",
        location=(0.9, 2.00, 1.25),
        target=(1.1, 0.80, 1.20),
        lens_mm=50.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_pros_mcu.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"],
                    "hide": [], "clean": False, "lens_mm": 50.0})

    cam_pros_cu = make_camera(
        "CAM_prosecutor_desk_cu",
        location=(0.9, 2.00, 1.25),
        target=(1.1, 0.80, 1.20),
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_pros_cu.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]) + ["dialogue_exchange"],
                    "hide": [], "clean": False, "lens_mm": 85.0})

    # --- Desk MCU/CU for Defense Table Two-Shot (showing both defense lawyer and defendant)
    cam_def_lawyer_mcu = make_camera(
        "CAM_defense_desk_mcu",
        location=(-1.5, 2.70, 1.25),
        target=(-1.5, 0.80, 1.20),
        lens_mm=35.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_def_lawyer_mcu.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"],
                    "hide": [], "clean": False, "lens_mm": 35.0})

    cam_def_lawyer_cu = make_camera(
        "CAM_defense_desk_cu",
        location=(-1.5, 2.70, 1.25),
        target=(-1.5, 0.80, 1.20),
        lens_mm=50.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_def_lawyer_cu.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]) + ["dialogue_exchange"],
                    "hide": [], "clean": False, "lens_mm": 50.0})

    # --- Desk MCU/CU for Defendant (Left desk, X = -1.9)
    cam_defendant_mcu = make_camera(
        "CAM_defendant_desk_mcu",
        location=(-1.7, 2.00, 1.25),
        target=(-1.9, 0.80, 1.20),
        lens_mm=50.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_defendant_mcu.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) + ["dialogue_exchange"],
                    "hide": [], "clean": False, "lens_mm": 50.0})

    cam_defendant_cu = make_camera(
        "CAM_defendant_desk_cu",
        location=(-1.7, 2.00, 1.25),
        target=(-1.9, 0.80, 1.20),
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["dialogue_exchange"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_defendant_cu.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]) + ["dialogue_exchange"],
                    "hide": [], "clean": False, "lens_mm": 85.0})

    # --- Lectern MCU (clean): from witness/jury area, looking at
    # the attorney at the lectern. Camera positioned at slight
    # angle to catch lectern profile and bench in background.
    lectern_eye = lectern_data["eye"]
    lectern_hide = [f"{aid}:render+shadow" for aid in actor_data
                    if aid != "ACTOR_LECTERN"]
    cam_lectern_mcu = make_camera(
        "CAM_lectern_mcu",
        location=(-1.5, 3.50, lectern_eye.z),  # slightly left of center
        target=(lectern_eye.x, lectern_eye.y, lectern_eye.z - 0.05),
        lens_mm=65.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["opening_statement", "closing_argument", "dialogue_exchange", "reaction"],
        hide=lectern_hide, clean=True,
    )
    cameras.append({"name": cam_lectern_mcu.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["opening_statement", "closing_argument", "dialogue_exchange", "reaction"],
                    "hide": list(lectern_hide), "clean": True,
                    "lens_mm": cam_lectern_mcu.data.lens})

    # --- Lectern CU (clean)
    cam_lectern_cu = make_camera(
        "CAM_lectern_cu",
        location=(-1.5, 3.50, lectern_eye.z),
        target=(lectern_eye.x, lectern_eye.y, lectern_eye.z - 0.05),
        lens_mm=100.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["emotional_climax", "revelation", "opening_statement"],
        hide=lectern_hide, clean=True,
    )
    cameras.append({"name": cam_lectern_cu.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]) +
                               ["emotional_climax", "revelation", "opening_statement"],
                    "hide": list(lectern_hide), "clean": True,
                    "lens_mm": cam_lectern_cu.data.lens})

    # --- Prosecutor standing MCU (clean)
    opp_standing_eye = opp_standing_data["eye"]
    opp_standing_hide = [f"{aid}:render+shadow" for aid in actor_data
                         if aid != "ACTOR_OPPOSING_COUNSEL"]
    cam_pros_standing_mcu = make_camera(
        "CAM_prosecutor_standing_mcu",
        location=(0.9, 2.00, opp_standing_eye.z),
        target=(opp_standing_eye.x, opp_standing_eye.y, opp_standing_eye.z - 0.05),
        lens_mm=50.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["objection", "dialogue_exchange", "reaction"],
        hide=opp_standing_hide, clean=True,
    )
    cameras.append({"name": cam_pros_standing_mcu.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) + ["objection", "dialogue_exchange", "reaction"],
                    "hide": list(opp_standing_hide), "clean": True, "lens_mm": 50.0})

    # --- Prosecutor standing CU (clean)
    cam_pros_standing_cu = make_camera(
        "CAM_prosecutor_standing_cu",
        location=(0.9, 2.00, opp_standing_eye.z),
        target=(opp_standing_eye.x, opp_standing_eye.y, opp_standing_eye.z - 0.05),
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["objection", "emotional_climax"],
        hide=opp_standing_hide, clean=True,
    )
    cameras.append({"name": cam_pros_standing_cu.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]) + ["objection", "emotional_climax"],
                    "hide": list(opp_standing_hide), "clean": True, "lens_mm": 85.0})

    # --- Defendant standing MCU (clean)
    def_standing_eye = def_standing_data["eye"]
    def_standing_hide = [f"{aid}:render+shadow" for aid in actor_data
                         if aid != "ACTOR_DEFENDANT"]
    cam_def_standing_mcu = make_camera(
        "CAM_defendant_standing_mcu",
        location=(-1.7, 2.00, def_standing_eye.z),
        target=(def_standing_eye.x, def_standing_eye.y, def_standing_eye.z - 0.05),
        lens_mm=50.0, shot_type="MCU",
        use_for=list(USE_FOR["mcu_clean"]) + ["dialogue_exchange", "reaction"],
        hide=def_standing_hide, clean=True,
    )
    cameras.append({"name": cam_def_standing_mcu.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) + ["dialogue_exchange", "reaction"],
                    "hide": list(def_standing_hide), "clean": True, "lens_mm": 50.0})

    # --- Defendant standing CU (clean)
    cam_def_standing_cu = make_camera(
        "CAM_defendant_standing_cu",
        location=(-1.7, 2.00, def_standing_eye.z),
        target=(def_standing_eye.x, def_standing_eye.y, def_standing_eye.z - 0.05),
        lens_mm=85.0, shot_type="CU",
        use_for=list(USE_FOR["cu_clean"]) + ["emotional_climax", "revelation"],
        hide=def_standing_hide, clean=True,
    )
    cameras.append({"name": cam_def_standing_cu.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]) + ["emotional_climax", "revelation"],
                    "hide": list(def_standing_hide), "clean": True, "lens_mm": 85.0})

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
        "posture_variants": META.get("posture_variants", {}),
    }
