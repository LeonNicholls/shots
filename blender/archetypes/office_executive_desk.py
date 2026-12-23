"""
Archetype: office_executive_desk

An executive private office. Authority figure (ACTOR_A) seated behind
a large prestige desk, visitor (ACTOR_B) standing in front of it.
Door (visual) on south wall, daylight window on west wall.

Signature feature: SEATED-power-dynamic. A's seated eye z=1.38 is
0.41m below B's standing eye z=1.79 (~13° angle). The OTS pair
encodes this directly — ots_a_to_b looks UP at B from A's seated
POV (B appears imposing), ots_b_to_a looks DOWN at A from B's
standing POV (A appears small). Director picks which side to push.

Coverage uses 9 cameras:
  - master_from_door:     28mm, POV from doorway entering room
  - master_side_profile:  28mm, both in profile from west side
  - ots_a_to_b:           50mm, A's POV looking UP at B
  - ots_b_to_a:           50mm, B's POV looking DOWN at A
  - mcu_a_clean:          50mm, A chest-up (B hidden)
  - mcu_b_clean:          50mm, B chest-up (A + chair hidden)
  - door_threshold_2shot: 35mm, 2-shot from off-axis at door
  - CAM_cu_a_clean:        Close-Up of A
  - CAM_cu_b_clean:        Close-Up of B

Geometry note on OTS asymmetry: the standard OTS recipe (camera at
shoulder + 0.18 lift) breaks here because A is seated and B stands.
Camera at A's seated shoulder + 0.18 lift sees its aim line tilt
sharply up toward B — A's shoulder ends up below frame entirely.

Two adjustments applied:
  - OTS A→B: lift = -0.12 (camera BELOW A's shoulder), so the
    upward aim-tilt rotates A's shoulder back to vertical center.
  - OTS B→A: target A's CHEST (z=1.10) instead of A's eye, so
    the camera tilts down more steeply, pulling B's shoulder up
    into the frame.
50mm lens for both (70mm has insufficient vertical FOV margin
given the asymmetric tilt).
"""

import math
from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy,
    build_room_shell, make_box, make_mat,
    make_area_light, lighting_preset_meta,
    snap_world,
    seat_actor, stand_actor,
    set_skip_environment, is_environment_skipped,
)

from ._camera_kit import USE_FOR, make_camera, add_insert_smart, add_cu_pair_smart


META = {
    "archetype_id": "office_executive_desk",
    "version":      "2.0.0",
    "description":  "Executive private office. Authority figure "
                    "seated behind a prestige desk, visitor standing "
                    "in front. Encodes seated-power dynamic in OTS "
                    "asymmetry. Suited for boss/employee, lawyer/"
                    "client, principal/student, exit interviews, "
                    "performance reviews, and any 'summoned to the "
                    "office' scene.",
    "num_actors":   2,
    "min_actors":   2,
    "lighting_preset": "warm_practical",
    "room_size_m":  [5.0, 6.0, 3.0],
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
            "zone_tags": ['single_seated', 'two_shot_seated', 'at_desk'],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ['single_standing', 'at_desk'],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": ["desk_surface"],
}

# Actor world positions.
ACTOR_A_POS = Vector((0.0, +2.20, 0.0))   # seated executive, faces -Y
ACTOR_B_POS = Vector((0.0, +0.40, 0.0))   # standing visitor, faces +Y

# Desk world center.
DESK_POS = Vector((0.0, +1.50, 0.0))

# Eye-level world targets for camera math.
A_EYE = Vector((0.0, +2.20, 1.38))
B_EYE = Vector((0.0, +0.40, 1.79))


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    cameras = []

    # -----------------------------------------------------------------
    # 1. Room shell — 5W × 6D × 3H. Floor, ceiling, four walls with
    #    backface culling so cameras outside-the-room can see inside.
    # -----------------------------------------------------------------
    build_room_shell(
        width=META["room_size_m"][0],
        depth=META["room_size_m"][1],
        height=META["room_size_m"][2],
        floor_color=(0.32, 0.24, 0.18, 1.0),     # dark hardwood
        wall_color=(0.85, 0.78, 0.66, 1.0),      # warm cream
        ceiling_color=(0.92, 0.90, 0.85, 1.0),   # off-white
    )

    # -----------------------------------------------------------------
    # 2. Visual door panel on south wall (y = -3.0).
    #    No actual cutout — the door is a visual rectangle on the
    #    wall surface. Cameras at the door threshold (CAM_master_
    #    from_door, CAM_door_threshold_2shot) are already inside the
    #    room volume, so a cutout is unnecessary.
    # -----------------------------------------------------------------
    door_W = 1.20
    door_H = 2.10
    door_t = 0.025
    door_y = -3.0 + door_t / 2 + 0.001
    make_box(
        "Door_Panel",
        size=(door_W, door_t, door_H),
        location=(0.0, door_y, door_H / 2),
        material=make_mat("mat_door", (0.18, 0.12, 0.08, 1.0),
                          roughness=0.55),
    )
    # Door frame trim (jambs + header).
    frame_t = 0.04
    frame_d = 0.03
    for sx in (-1, +1):
        make_box(
            f"Door_Frame_{'L' if sx<0 else 'R'}",
            size=(frame_t, frame_d, door_H + frame_t),
            location=(sx * (door_W / 2 + frame_t / 2),
                      door_y + door_t / 2 + frame_d / 2,
                      (door_H + frame_t) / 2),
            material=make_mat("mat_door_frame", (0.30, 0.22, 0.16, 1.0),
                              roughness=0.65),
        )
    make_box(
        "Door_Frame_Header",
        size=(door_W + 2 * frame_t, frame_d, frame_t),
        location=(0.0,
                  door_y + door_t / 2 + frame_d / 2,
                  door_H + frame_t / 2),
        material=make_mat("mat_door_frame", (0.30, 0.22, 0.16, 1.0),
                          roughness=0.65),
    )
    # Door knob (small box; cheap stand-in).
    make_box(
        "Door_Knob",
        size=(0.04, 0.04, 0.04),
        location=(door_W / 2 - 0.10,
                  door_y + door_t / 2 + 0.02,
                  1.05),
        material=make_mat("mat_knob", (0.55, 0.45, 0.20, 1.0),
                          roughness=0.35),
    )

    # -----------------------------------------------------------------
    # 3. Visual window on west wall (x = -2.5). Light source is
    #    placed just inside the wall — the lesson from the prior
    #    batch: lights outside walls don't reach the room interior.
    # -----------------------------------------------------------------
    window_W = 2.00
    window_H = 1.40
    window_sill_z = 1.00
    window_t = 0.025
    window_x = -2.5 + window_t / 2 + 0.001
    make_box(
        "Window_Glass",
        size=(window_t, window_W, window_H),
        location=(window_x, 0.0, window_sill_z + window_H / 2),
        material=make_mat("mat_window_glass", (0.85, 0.92, 1.00, 1.0),
                          roughness=0.05),
    )
    # Window frame: stiles + sill + header.
    win_frame_t = 0.05
    for sy in (-1, +1):
        make_box(
            f"Window_Stile_{'L' if sy<0 else 'R'}",
            size=(0.04, win_frame_t,
                  window_H + 2 * win_frame_t),
            location=(window_x + 0.03,
                      sy * (window_W / 2 + win_frame_t / 2),
                      window_sill_z + window_H / 2),
            material=make_mat("mat_window_frame",
                              (0.85, 0.83, 0.78, 1.0),
                              roughness=0.50),
        )
    make_box(
        "Window_Sill",
        size=(0.05, window_W + 2 * win_frame_t, win_frame_t),
        location=(window_x + 0.03, 0.0,
                  window_sill_z - win_frame_t / 2),
        material=make_mat("mat_window_frame",
                          (0.85, 0.83, 0.78, 1.0),
                          roughness=0.50),
    )
    make_box(
        "Window_Header",
        size=(0.05, window_W + 2 * win_frame_t, win_frame_t),
        location=(window_x + 0.03, 0.0,
                  window_sill_z + window_H + win_frame_t / 2),
        material=make_mat("mat_window_frame",
                          (0.85, 0.83, 0.78, 1.0),
                          roughness=0.50),
    )

    # -----------------------------------------------------------------
    # 4. Desk — large executive desk centered between actors.
    #    Following desk_executive convention: executive at +Y,
    #    visitor at -Y. Placed at world (0, +1.50, 0) without
    #    rotation: visitor face at world y=+1.05, executive face
    #    at world y=+1.95.
    # -----------------------------------------------------------------
    desk = append_asset(props_lib, "desk_executive", "Desk_Executive",
                        (DESK_POS.x, DESK_POS.y, DESK_POS.z))
    if desk is None and not is_environment_skipped():
        desk = make_proxy("Desk_Executive", (1.80, 0.90, 0.78),
                          (DESK_POS.x, DESK_POS.y, 0.39))

    # -----------------------------------------------------------------
    # 5. Office chair for ACTOR_A. Default office_chair has backrest
    #    at -Y of chair center (user faces +Y by default). Rotate
    #    180° around Z so backrest is at +Y (behind A) and the
    #    seated user faces -Y, matching A's intended facing.
    # -----------------------------------------------------------------
    chair_a = append_asset(props_lib, "office_chair", "Chair_Executive",
                           (0.0, +2.30, 0.0), yaw_deg=180)
    if chair_a is None and not is_environment_skipped():
        chair_a = make_proxy("Chair_Executive", (0.55, 0.55, 1.10),
                             (0.0, +2.30, 0.55))

    # -----------------------------------------------------------------
    # 7. Lighting — daylight from window + warm interior fill.
    # -----------------------------------------------------------------
    # Window key light: just inside west wall (x=-2.40 vs wall at
    # -2.50), large area, daylight color. Critical: light must be
    # inside the room volume so the wall doesn't block it.
    make_area_light(
        "Window_Key_Light",
        location=(-2.40, 0.0, window_sill_z + window_H / 2),
        target=(0.5, 0.0, 1.40),
        energy=280.0, size=1.40,
        color=(0.95, 0.97, 1.00))
    # Top-down ambient fill — soft, warm.
    make_area_light(
        "Top_Fill",
        location=(0.0, +0.50, 2.85),
        target=(0.0, +1.30, 0.0),
        energy=80.0, size=1.50,
        color=(1.00, 0.96, 0.88))
    # East-side bounce — softens shadows on east-facing surfaces.
    make_area_light(
        "East_Bounce",
        location=(+2.30, +0.50, 2.20),
        target=(0.0, +1.00, 1.20),
        energy=60.0, size=1.20,
        color=(0.98, 0.95, 0.90))

    lighting = lighting_preset_meta(META["lighting_preset"])

    # -----------------------------------------------------------------
    # 8. Actors
    # -----------------------------------------------------------------
    actors     = []
    actor_data = {}

    # ACTOR_A — seated at desk, faces -Y (toward visitor / door).
    # IMPORTANT: seat_actor's seat_world Vector must specify the
    # HIP-pivot world position (not the feet position). The helper
    # lifts the actor so its hip-snap lands on seat_world.z. For
    # character_seated_at_table the natural hip-z is 0.52, so we
    # pass Vector(x, y, 0.52). This puts feet on floor (z=0) and
    # hip at chair-seat level.
    actor_a = append_asset(
        props_lib, "character_seated_at_table", "ACTOR_A",
        (ACTOR_A_POS.x, ACTOR_A_POS.y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.4),
                             (ACTOR_A_POS.x, ACTOR_A_POS.y, 0.7))

    # ACTOR_B — standing in front of desk, faces +Y (toward A).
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
        "default_position": "behind_desk",
        "role_hint": "executive_authority_figure",
        "required": True, "posture": "seated_at_table",
    })
    actors.append({
        "id": "ACTOR_B", "asset_id": "character_standing",
        "default_position": "in_front_of_desk",
        "role_hint": "visitor_subordinate_or_petitioner",
        "required": True, "posture": "standing",
    })

    # -----------------------------------------------------------------
    # 9. Cameras (7 total)
    # -----------------------------------------------------------------

    # --- CAM_master_from_door: 28mm WIDE from doorway threshold.
    # Captures full room geometry as a visitor enters. Camera
    # just inside south wall, eye-height of an entering person.
    cam = make_camera(
        "CAM_master_from_door",
        location=(0.0, -2.85, 1.65),
        target=(0.0, +1.30, 1.30),
        lens_mm=28.0, shot_type="WIDE",
        use_for=USE_FOR["master"] + ["entry_pov", "establishing"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "WIDE",
                    "use_for": list(USE_FOR["master"]) +
                               ["entry_pov", "establishing"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_master_side_profile: 28mm WIDE from west side. Both
    # actors in profile facing each other across the desk. Camera
    # just inside west wall (x=-2.30 vs wall at -2.50).
    cam = make_camera(
        "CAM_master_side_profile",
        location=(-2.30, +1.30, 1.15),
        target=(0.0, +1.30, 1.15),
        lens_mm=28.0, shot_type="WIDE",
        use_for=USE_FOR["two_shot"] + ["profile",
                                       "power_dynamic",
                                       "desk_visible"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "WIDE",
                    "use_for": list(USE_FOR["two_shot"]) +
                               ["profile", "power_dynamic",
                                "desk_visible"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_ots_a_to_b: OTS over A's right shoulder, looking UP at B.
    #
    # ASYMMETRIC OTS NOTE: A is seated (shoulder z=1.17), B stands
    # (eye z=1.79). Standard OTS recipe (lift +0.18) breaks here
    # because aim line tilts up sharply toward B, putting A's
    # shoulder below frame.
    #
    # Adjustment: lift = -0.12 (camera BELOW A's shoulder).
    # Camera at z=1.05; aim direction tilts up to B; A's shoulder
    # ends up at vertical frame-center instead of below it.
    # 50mm lens (70mm has insufficient vertical FOV margin given
    # the tilt — verified analytically before placement).
    #
    # A faces -Y (yaw=180), so right shoulder at world x=-0.21.
    # "Behind" A = +Y world. Camera 0.50m back, 0.24m outboard.
    #
    # Geometry verified:
    # - Body line clearance at A's depth y=+2.20: line at x=-0.352,
    #   A's body+arm extent at -0.255 → margin 0.097m.
    # - Shoulder lateral offset from aim line: 0.140m vs frame
    #   half-width 0.196m → 71% (good edge framing).
    # - Shoulder vertical offset: 0.025m below center vs half-height
    #   0.110m → essentially centered.
    # - Target z=1.69 (B's eye - 0.10) puts B's eye at upper third.
    cam = make_camera(
        "CAM_ots_a_to_b",
        location=(-0.45, ACTOR_A_POS.y + 0.50, 1.17 - 0.12),
        target=(B_EYE.x, B_EYE.y, B_EYE.z - 0.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["looking_up", "power_dynamic"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["looking_up", "power_dynamic"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_ots_b_to_a: OTS over B's right shoulder, looking DOWN
    # at A.
    #
    # B faces +Y (yaw=0), right shoulder world x=+0.21, z=1.55.
    # "Behind" B = -Y world. Camera 0.50m back, 0.18m up,
    # 0.24m outboard.
    #
    # Aim target is A's CHEST (z=1.10) instead of A's eye (z=1.38).
    # This forces a steeper down-tilt, which rotates B's shoulder
    # up into the frame. Without this, B's shoulder sits below
    # frame edge at 50mm.
    #
    # Geometry verified:
    # - Body line clearance at B's depth: line at x=+0.352,
    #   B's body+arm at +0.255 → margin 0.097m.
    # - Shoulder offset right: -0.140 vs half-width 0.203m → 69%.
    # - Shoulder offset up: -0.035 vs half-height 0.114m → 31%.
    # - Frame at A's depth (2.43m): vertical 0.98m, range
    #   z=0.61 to 1.59. A's seated head top z=1.50 inside.
    cam = make_camera(
        "CAM_ots_b_to_a",
        location=(+0.45, ACTOR_B_POS.y - 0.50, 1.55 + 0.18),
        target=(A_EYE.x, A_EYE.y, 1.10),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["looking_down", "power_dynamic"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["looking_down", "power_dynamic"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_mcu_a_clean: chest-up of A. Camera in front of A at
    # A's seated eye level. Distance 2.10m at 50mm gives 0.85m
    # vertical frame — chest-up MCU.
    #
    # Frame at A's depth z range 0.96-1.81. Desk top z=0.78 below
    # frame at all depths. Frame width 1.51m, A's body x ±0.20,
    # well within. ACTOR_B hidden (B is between camera and A).
    cam = make_camera(
        "CAM_mcu_a_clean",
        location=(0.0, +0.10, A_EYE.z),
        target=(A_EYE.x, A_EYE.y, A_EYE.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["seated"],
        hide=["ACTOR_B:render+shadow"], clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) + ["seated"],
                    "hide": ["ACTOR_B:render+shadow"],
                    "clean": True,
                    "lens_mm": cam.data.lens})

    # --- CAM_mcu_b_clean: chest-up of B. Camera behind A's position
    # (y=+2.50) at B's standing eye level looking south at B.
    #
    # Camera-to-target line is horizontal at z=1.79; A's seated
    # head top z=1.50 well below; desk top z=0.78 well below.
    # ACTOR_A and Chair_Executive both hidden for clean shot.
    cam = make_camera(
        "CAM_mcu_b_clean",
        location=(0.0, +2.50, B_EYE.z),
        target=(B_EYE.x, B_EYE.y, B_EYE.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["standing"],
        hide=["ACTOR_A:render+shadow",
              "Chair_Executive:render+shadow"],
        clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["standing"],
                    "hide": ["ACTOR_A:render+shadow",
                             "Chair_Executive:render+shadow"],
                    "clean": True,
                    "lens_mm": cam.data.lens})

    # --- CAM_door_threshold_2shot: 35mm 2-shot from off-axis at the
    # door. Slightly tighter on the action than master_from_door,
    # off-center for a more dynamic angle. Both A and B in frame
    # with desk visible between them.
    #
    # Geometry verified: B's head top z=1.91 inside frame at B's
    # depth, A's seated head top z=1.50 inside at A's depth.
    cam = make_camera(
        "CAM_door_threshold_2shot",
        location=(-0.80, -2.50, 1.65),
        target=(0.0, +1.30, 1.30),
        lens_mm=35.0, shot_type="MS",
        use_for=USE_FOR["two_shot"] + ["entry_pov", "desk_visible"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "MS",
                    "use_for": list(USE_FOR["two_shot"]) +
                               ["entry_pov", "desk_visible"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # -----------------------------------------------------------------
    # 10. Hero / fixed prop registration
    # -----------------------------------------------------------------
    hero_props = []
    mid_x = (actor_a.location.x + actor_b.location.x) / 2
    mid_y = (actor_a.location.y + actor_b.location.y) / 2

    # Determine desk surface Z
    prop_z = 0.78  # default surface height for executive desk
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
            # Find the desk top mesh sibling to get its actual surface Z
            snap_base = best_snap.name.rsplit("_C", 1)[0]
            snap_base = snap_base.replace("__snap_", "__")
            top_name = snap_base + "_top"
            top_obj = _bpy.data.objects.get(top_name)
            if top_obj is not None and top_obj.type == 'MESH':
                surface_z = top_obj.matrix_world.translation.z + top_obj.dimensions.z / 2
                prop_z = surface_z + 0.005
                print(f"  📏 Desk surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    _PROP_OFFSETS = [
        (-0.45, -0.25),  # HERO_PROP_1 — laptop (in front of executive)
        (0.45,  -0.25),  # HERO_PROP_2 — document stack (right of executive)
        (0.20,   0.35),  # HERO_PROP_3 — glass/mug (in front of visitor)
        (-0.20,  0.15),  # HERO_PROP_4 — folder/evidence (near center)
    ]
    _PROP_DEFAULTS = [
        ("laptop",         "electronic_device"),
        ("document_stack", "flat_paper_object"),
        ("mug",            "drinkware"),
        ("letter_envelope", "flat_paper_object"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        px = mid_x + dx
        py = mid_y + dy
        prop_obj = append_asset(props_lib, default_asset, slot_id,
                                (px, py, prop_z))
        if prop_obj is None:
            prop_obj = make_proxy(slot_id, (0.25, 0.20, 0.01),
                                  (px, py, prop_z))
        hero_props.append({
            "id": slot_id,
            "asset_id": default_asset,
            "default_asset": default_asset,
            "surface": "Desk_Executive.surface",
            "category": category,
            "required": False,
            "default_location": [dx, dy]
        })

    fixed_props = [
        {"id": "DESK", "name": "Desk_Executive",
         "asset_id": "desk_executive",
         "world_position": [DESK_POS.x, DESK_POS.y, DESK_POS.z],
         "rotation_euler_deg": [0, 0, 0]},
        {"id": "CHAIR_A", "name": "Chair_Executive",
         "asset_id": "office_chair",
         "world_position": [0.0, +2.30, 0.0],
         "rotation_euler_deg": [0, 0, 180]},
    ]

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
