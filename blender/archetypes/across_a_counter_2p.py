"""
Archetype: across_a_counter_2p

Transactional encounter across a service counter. ACTOR_A is the
WORKER behind the counter (reception, hotel front desk, pharmacy,
bank teller, DMV, convenience store register). ACTOR_B is the
CUSTOMER on the other side. The counter is a territorial barrier;
a half-height glass partition above the counter reinforces the
service-window read. Background dressing behind the worker
distinguishes this from kitchen_counter or bar_counter — there is
"workplace stuff" on the worker's side.

Distinct from existing counter archetypes:
  - kitchen_counter: domestic, peer, intimate
  - bar_counter: hospitality, social, often elbows-on-counter
  - office_executive_desk: power dynamic with seated authority
  - interrogation_room_2p: hostile, suspect-vs-detective

This archetype is TRANSACTIONAL — brief encounter, worker is doing
a job, customer is requesting service. Both characters STAND. Power
dynamic varies by context (hotel = customer power, DMV = worker
power) — the geometry encodes "service barrier," not "authority."

Coverage uses 7 cameras:
  - master_corner:        28mm wide from corner, full geometry
  - two_shot_profile:     28mm side profile, counter as barrier
  - ots_a_to_b:           50mm OTS over worker (symmetric recipe)
  - ots_b_to_a:           50mm OTS over customer (symmetric recipe)
  - mcu_a_clean:          50mm chest-up of worker (B hidden)
  - mcu_b_clean:          50mm chest-up of customer (A hidden)
  - low_angle_glass:      35mm low angle from customer side,
                          looking UP at worker through the glass.
                          Signature shot — emphasizes the barrier.

Geometry notes:
  - SYMMETRIC OTS RECIPE (new variant). Both actors standing,
    eyes at same z=1.79. Standard "+0.18 lift" recipe (used in
    office/interrogation) does NOT fit shoulder in frame here:
    aim direction has only -1° tilt over 2.20m, so shoulder at
    z=1.55 (0.18m below camera z=1.73) ends up 0.17m below
    aim line, outside 50mm vertical FOV (half-h 0.112m).
    Fix: lift = 0 (camera at shoulder z). Aim direction tilts
    UP slightly (target eye-0.10 above camera shoulder z),
    keeping shoulder near vertical center of frame.
  - Body line clearance pushed to 0.50m outboard (vs typical
    0.45m) for ≥0.10m margin on the tighter geometry.
  - Counter and glass partition both visible in OTS shots — the
    aim line at y=0 is at z=1.636, just above glass top z=1.55,
    so glass occupies the lower-third foreground (good barrier
    composition).
"""

import math
from mathutils import Vector

from archetype_helpers import (
    append_asset, make_proxy,
    build_room_shell, make_box, make_mat,
    make_area_light, lighting_preset_meta,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)

from ._camera_kit import USE_FOR, make_camera


META = {
    "archetype_id": "across_a_counter_2p",
    "version":      "1.0.0",
    "description":  "Across-a-counter transactional encounter. Worker "
                    "behind counter, customer in front. Half-height "
                    "glass partition. Suited for reception desks, "
                    "hotel check-in, bank teller windows, pharmacy "
                    "counters, DMV, convenience-store registers — "
                    "any brief service interaction.",
    "num_actors":   2,
    "min_actors":   2,
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [4.5, 4.0, 3.0],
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
            "zone_tags": ["single_standing", "seated_at_bar", "behind_counter"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "standing",
            "zone_tags": ["single_standing", "seated_at_bar", "at_counter"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": ["table_surface"],
}

# Actor world positions.
ACTOR_A_POS = Vector((0.0, +0.85, 0.0))   # worker, faces -Y
ACTOR_B_POS = Vector((0.0, -0.85, 0.0))   # customer, faces +Y

# Eye-level world targets for camera math.
A_EYE = Vector((0.0, +0.85, 1.79))
B_EYE = Vector((0.0, -0.85, 1.79))

# Counter geometry.
COUNTER_W   = 2.50
COUNTER_D   = 0.55
COUNTER_H   = 1.10
GLASS_BOT_Z = 1.10
GLASS_TOP_Z = 1.55


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    cameras = []

    W, D, H = META["room_size_m"]
    half_w, half_d = W / 2, D / 2

    # -----------------------------------------------------------------
    # 1. Room shell — neutral institutional palette.
    # -----------------------------------------------------------------
    build_room_shell(
        width=W, depth=D, height=H,
        floor_color=(0.55, 0.52, 0.48, 1.0),     # tile/lino grey
        wall_color=(0.80, 0.78, 0.74, 1.0),      # warm institutional
        ceiling_color=(0.92, 0.92, 0.90, 1.0),
    )

    # -----------------------------------------------------------------
    # 2. Door (visual) on south wall — customer entrance, offset.
    # -----------------------------------------------------------------
    if not is_environment_skipped():
        door_W = 0.95
        door_H = 2.10
        door_t = 0.025
        door_y = -half_d + door_t / 2 + 0.001
        door_cx = -1.20
        make_box(
            "Door_Panel",
            size=(door_W, door_t, door_H),
            location=(door_cx, door_y, door_H / 2),
            material=make_mat("mat_door", (0.22, 0.18, 0.14, 1.0),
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
                material=make_mat("mat_door_frame", (0.32, 0.28, 0.24, 1.0),
                                  roughness=0.65),
            )
        make_box(
            "Door_Frame_Header",
            size=(door_W + 2 * frame_t, frame_d, frame_t),
            location=(door_cx,
                      door_y + door_t / 2 + frame_d / 2,
                      door_H + frame_t / 2),
            material=make_mat("mat_door_frame", (0.32, 0.28, 0.24, 1.0),
                              roughness=0.65),
        )
        make_box(
            "Door_Knob",
            size=(0.04, 0.04, 0.04),
            location=(door_cx + door_W / 2 - 0.10,
                      door_y + door_t / 2 + 0.02,
                      1.05),
            material=make_mat("mat_knob", (0.55, 0.45, 0.20, 1.0),
                              roughness=0.30),
        )

        # -----------------------------------------------------------------
        # 3. Front counter — the territorial barrier.
        #    2.50W × 0.55D × 1.10H at room center.
        # -----------------------------------------------------------------
        cnt_top_t = 0.04
        make_box(
            "Front_Counter_Top",
            size=(COUNTER_W, COUNTER_D, cnt_top_t),
            location=(0.0, 0.0, COUNTER_H - cnt_top_t / 2),
            material=make_mat("mat_counter_top", (0.50, 0.46, 0.40, 1.0),
                              roughness=0.45),
        )
        # Front and back face panels (and side caps) — boxy plinth.
        plinth_h = COUNTER_H - cnt_top_t
        make_box(
            "Front_Counter_Front",
            size=(COUNTER_W, 0.04, plinth_h),
            location=(0.0, -COUNTER_D / 2 + 0.02, plinth_h / 2),
            material=make_mat("mat_counter_face", (0.40, 0.36, 0.32, 1.0),
                              roughness=0.60),
        )
        make_box(
            "Front_Counter_Back",
            size=(COUNTER_W, 0.04, plinth_h),
            location=(0.0, +COUNTER_D / 2 - 0.02, plinth_h / 2),
            material=make_mat("mat_counter_face", (0.40, 0.36, 0.32, 1.0),
                              roughness=0.60),
        )
        for sx in (-1, +1):
            make_box(
                f"Front_Counter_Side_{'L' if sx<0 else 'R'}",
                size=(0.04, COUNTER_D, plinth_h),
                location=(sx * (COUNTER_W / 2 - 0.02), 0.0, plinth_h / 2),
                material=make_mat("mat_counter_face",
                                  (0.40, 0.36, 0.32, 1.0),
                                  roughness=0.60),
            )

        # -----------------------------------------------------------------
        # 4. Glass partition above counter — half-height tempered glass.
        #    From z=1.10 (counter top) to z=1.55 (chest height). Faces
        #    visible above; documents pass under the glass on the
        #    counter top. Iconic bank-teller / DMV look.
        # -----------------------------------------------------------------
        glass_W = COUNTER_W - 0.20  # slight inset from counter ends
        glass_H = GLASS_TOP_Z - GLASS_BOT_Z  # 0.45m
        glass_t = 0.025
        make_box(
            "Glass_Partition",
            size=(glass_W, glass_t, glass_H),
            location=(0.0, 0.0, (GLASS_BOT_Z + GLASS_TOP_Z) / 2),
            material=make_mat("mat_glass",
                              (0.85, 0.92, 0.96, 1.0),
                              roughness=0.05),
        )
        # Glass frame — top rail and side stiles. (Bottom is the
        # counter itself.)
        gf_t = 0.025
        make_box(
            "Glass_Top_Rail",
            size=(glass_W + 2 * gf_t, glass_t + 0.02, gf_t),
            location=(0.0, 0.0, GLASS_TOP_Z + gf_t / 2),
            material=make_mat("mat_glass_frame", (0.55, 0.55, 0.55, 1.0),
                              roughness=0.40),
        )
        for sx in (-1, +1):
            make_box(
                f"Glass_Stile_{'L' if sx<0 else 'R'}",
                size=(gf_t, glass_t + 0.02, glass_H),
                location=(sx * (glass_W / 2 + gf_t / 2), 0.0,
                          (GLASS_BOT_Z + GLASS_TOP_Z) / 2),
                material=make_mat("mat_glass_frame",
                                  (0.55, 0.55, 0.55, 1.0),
                                  roughness=0.40),
            )

        # -----------------------------------------------------------------
        # 5. Back counter — worker's workspace, at y=+1.60.
        #    2.50 × 0.30 × 0.90H. Closer to north wall (y=+2.0); leaves
        #    room for worker (y=+0.85) and clean MCU camera (y=+1.30).
        # -----------------------------------------------------------------
        bc_W, bc_D, bc_H = 2.50, 0.30, 0.90
        bc_top_t = 0.04
        bc_y = +1.60
        make_box(
            "Back_Counter_Top",
            size=(bc_W, bc_D, bc_top_t),
            location=(0.0, bc_y, bc_H - bc_top_t / 2),
            material=make_mat("mat_counter_top",
                              (0.50, 0.46, 0.40, 1.0), roughness=0.45),
        )
        bc_plinth_h = bc_H - bc_top_t
        make_box(
            "Back_Counter_Plinth",
            size=(bc_W, bc_D - 0.02, bc_plinth_h),
            location=(0.0, bc_y, bc_plinth_h / 2),
            material=make_mat("mat_counter_face",
                              (0.40, 0.36, 0.32, 1.0), roughness=0.60),
        )

        # -----------------------------------------------------------------
        # 6. Wall shelves above back counter — abstract "merchandise /
        #    files" dressing. Three thin shelves at z=1.20, 1.60, 2.00.
        # -----------------------------------------------------------------
        shelf_W = 2.20
        shelf_D = 0.25
        shelf_t = 0.025
        shelf_y = +half_d - shelf_D / 2 - 0.025  # mounted to north wall
        for i, shelf_z in enumerate([1.20, 1.60, 2.00]):
            make_box(
                f"Shelf_{i}",
                size=(shelf_W, shelf_D, shelf_t),
                location=(0.0, shelf_y, shelf_z),
                material=make_mat("mat_shelf", (0.60, 0.55, 0.48, 1.0),
                                  roughness=0.55),
            )
            # Abstract "items" on each shelf — short box rows.
            # Five items, varying widths, colors per shelf for visual
            # variety. Items sit on the shelf surface.
            item_colors = [
                (0.55, 0.40, 0.30, 1.0),   # warm brown
                (0.40, 0.45, 0.55, 1.0),   # cool grey
                (0.65, 0.60, 0.40, 1.0),   # pale yellow
            ]
            item_color = item_colors[i % len(item_colors)]
            for j in range(5):
                item_w = 0.30 + (j % 3) * 0.05
                item_h = 0.18 + (j % 2) * 0.05
                item_x = -0.85 + j * 0.45
                make_box(
                    f"Shelf_{i}_Item_{j}",
                    size=(item_w, shelf_D - 0.06, item_h),
                    location=(item_x, shelf_y, shelf_z + shelf_t / 2 + item_h / 2),
                    material=make_mat(f"mat_item_{i}_{j}", item_color,
                                      roughness=0.70),
                )

        # -----------------------------------------------------------------
        # 7. Worker's terminal (laptop) on back counter.
        #    Default laptop hinge at -Y → screen faces -Y. Worker faces
        #    -Y world, so unrotated laptop has screen facing toward
        #    worker. ✓ Position to the left side of back counter so
        #    it doesn't dominate frame center.
        # -----------------------------------------------------------------
        laptop = append_asset(props_lib, "laptop", "Worker_Terminal",
                              (-0.50, bc_y - 0.05, bc_H), yaw_deg=0)
        if laptop is None:
            laptop = make_proxy("Worker_Terminal", (0.32, 0.22, 0.20),
                                (-0.50, bc_y - 0.05, bc_H + 0.10))

    # -----------------------------------------------------------------
    # 8. Service bell on front counter (Moved to dynamic HERO_PROP_1)
    # -----------------------------------------------------------------

    # -----------------------------------------------------------------
    # 9. Lighting — cool overhead fluorescent, warm workspace
    #    lamp at the back, soft front fill.
    # -----------------------------------------------------------------
    make_area_light(
        "Overhead_Fluorescent",
        location=(0.0, 0.0, H - 0.05),
        target=(0.0, 0.0, 0.0),
        energy=200.0, size=1.50,
        color=(0.95, 0.97, 1.00))
    make_area_light(
        "Worker_Workspace",
        location=(0.0, +1.50, 2.50),
        target=(0.0, +1.20, 0.90),
        energy=80.0, size=0.80,
        color=(1.00, 0.96, 0.88))
    make_area_light(
        "Customer_Front_Fill",
        location=(0.0, -1.20, 2.70),
        target=(0.0, -0.50, 1.20),
        energy=70.0, size=0.80,
        color=(0.97, 0.97, 0.97))

    lighting = lighting_preset_meta(META["lighting_preset"])

    # -----------------------------------------------------------------
    # 10. Actors
    # -----------------------------------------------------------------
    actors     = []
    actor_data = {}

    # ACTOR_A — worker behind counter, faces -Y (toward customer).
    actor_a = append_asset(
        props_lib, "character_standing", "ACTOR_A",
        (ACTOR_A_POS.x, ACTOR_A_POS.y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.85),
                             (ACTOR_A_POS.x, ACTOR_A_POS.y, 0.95))

    # ACTOR_B — customer in front of counter, faces +Y.
    actor_b = append_asset(
        props_lib, "character_standing", "ACTOR_B",
        (ACTOR_B_POS.x, ACTOR_B_POS.y, 0))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.85),
                             (ACTOR_B_POS.x, ACTOR_B_POS.y, 0.95))

    if zone_assignments:
        a_data = stand_actor(actor_a, zone_assignments.get("ACTOR_A"),
                             face_target=actor_b, posture="standing")
        b_data = stand_actor(actor_b, zone_assignments.get("ACTOR_B"),
                             face_target=actor_a, posture="standing")
    else:
        a_data = stand_actor(actor_a,
                             location=(ACTOR_A_POS.x, ACTOR_A_POS.y, 0),
                             face_target=(ACTOR_B_POS.x, ACTOR_B_POS.y),
                             posture="standing")
        b_data = stand_actor(actor_b,
                             location=(ACTOR_B_POS.x, ACTOR_B_POS.y, 0),
                             face_target=(ACTOR_A_POS.x, ACTOR_A_POS.y),
                             posture="standing")
    actor_data["ACTOR_A"] = a_data
    actor_data["ACTOR_B"] = b_data

    actors.append({
        "id": "ACTOR_A", "asset_id": "character_standing",
        "default_position": "behind_counter",
        "role_hint": "service_worker_clerk_teller_receptionist",
        "required": True, "posture": "standing",
    })
    actors.append({
        "id": "ACTOR_B", "asset_id": "character_standing",
        "default_position": "in_front_of_counter",
        "role_hint": "customer_petitioner_patron",
        "required": True, "posture": "standing",
    })

    # Determine counter surface Z
    prop_z = COUNTER_H + 0.005
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("counter_") or sn.startswith("bar_") or sn.startswith("table_") or sn.startswith("crate_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                dist = ((wt.x - 0.0)**2 + (wt.y - 0.0)**2) ** 0.5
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
                print(f"  📏 Counter surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    # Extract eye locations and calculate local basis dynamically
    eye_a = Vector(a_data["eye"])
    eye_b = Vector(b_data["eye"])
    mid = (eye_a + eye_b) / 2.0

    vec = (eye_a - eye_b).copy()
    vec.z = 0
    separation = vec.length
    if separation > 0.01:
        axis = vec.normalized()
    else:
        axis = Vector((0, 1, 0))
    perp = Vector((axis.y, -axis.x, 0))

    # -----------------------------------------------------------------
    # 11. Cameras (7 total)
    # -----------------------------------------------------------------

    # --- CAM_master_corner: 28mm wide from SW corner.
    cam_master_loc = mid + perp * (-1.95) + axis * (-1.80)
    cam_master_loc.z = 1.85
    cam_master_tgt = mid + perp * (+0.30) + axis * (+0.30)
    cam_master_tgt.z = 1.30

    cam = make_camera(
        "CAM_master_corner",
        location=cam_master_loc,
        target=cam_master_tgt,
        lens_mm=28.0, shot_type="WIDE",
        use_for=USE_FOR["master"] + ["establishing",
                                     "counter_visible",
                                     "background_dressing"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "WIDE",
                    "use_for": list(USE_FOR["master"]) +
                               ["establishing", "counter_visible",
                                "background_dressing"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_two_shot_profile: 28mm side profile.
    cam_profile_loc = mid + perp * (-2.05)
    cam_profile_loc.z = 1.55
    cam_profile_tgt = mid.copy()
    cam_profile_tgt.z = 1.55

    cam = make_camera(
        "CAM_two_shot_profile",
        location=cam_profile_loc,
        target=cam_profile_tgt,
        lens_mm=28.0, shot_type="WIDE",
        use_for=USE_FOR["two_shot"] + ["profile",
                                       "barrier_visible",
                                       "glass_visible"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "WIDE",
                    "use_for": list(USE_FOR["two_shot"]) +
                               ["profile", "barrier_visible",
                                "glass_visible"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_ots_a_to_b: OTS over worker's right shoulder, looking at customer.
    cam_ots_a_loc = eye_a + perp * (-0.50) + axis * (0.50)
    cam_ots_a_loc.z = 1.55
    cam_ots_a_tgt = eye_b.copy()
    cam_ots_a_tgt.z = eye_b.z - 0.10

    cam = make_camera(
        "CAM_ots_a_to_b",
        location=cam_ots_a_loc,
        target=cam_ots_a_tgt,
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["worker_pov",
                                  "glass_visible"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["worker_pov", "glass_visible"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_ots_b_to_a: OTS over customer's right shoulder, looking at worker.
    cam_ots_b_loc = eye_b + perp * (-0.50) - axis * (0.50)
    cam_ots_b_loc.z = 1.55
    cam_ots_b_tgt = eye_a.copy()
    cam_ots_b_tgt.z = eye_a.z - 0.10

    cam = make_camera(
        "CAM_ots_b_to_a",
        location=cam_ots_b_loc,
        target=cam_ots_b_tgt,
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["ots"] + ["customer_pov",
                                  "glass_visible"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["ots"]) +
                               ["customer_pov", "glass_visible"],
                    "hide": [], "clean": False,
                    "lens_mm": cam.data.lens})

    # --- CAM_mcu_a_clean: chest-up of worker.
    cam_mcu_a_loc = eye_a - axis * (2.10)
    cam_mcu_a_loc.z = eye_a.z

    cam = make_camera(
        "CAM_mcu_a_clean",
        location=cam_mcu_a_loc,
        target=eye_a,
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["worker"],
        hide=["ACTOR_B:render+shadow",
              "Glass_Partition:render+shadow"], clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) + ["worker"],
                    "hide": ["ACTOR_B:render+shadow",
                             "Glass_Partition:render+shadow"],
                    "clean": True,
                    "lens_mm": cam.data.lens})

    # --- CAM_mcu_b_clean: chest-up of customer.
    cam_mcu_b_loc = eye_b + axis * (2.15)
    cam_mcu_b_loc.z = eye_b.z

    cam = make_camera(
        "CAM_mcu_b_clean",
        location=cam_mcu_b_loc,
        target=eye_b,
        lens_mm=50.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["customer"],
        hide=["ACTOR_A:render+shadow",
              "Glass_Partition:render+shadow",
              "Worker_Terminal:render+shadow"], clean=True,
    )
    cameras.append({"name": cam.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) + ["customer"],
                    "hide": ["ACTOR_A:render+shadow",
                             "Glass_Partition:render+shadow",
                             "Worker_Terminal:render+shadow"],
                    "clean": True,
                    "lens_mm": cam.data.lens})

    # --- CAM_low_angle_glass: signature shot.
    cam_low_loc = eye_a - axis * (2.35)
    cam_low_loc.z = 1.65

    cam = make_camera(
        "CAM_low_angle_glass",
        location=cam_low_loc,
        target=eye_a,
        lens_mm=35.0, shot_type="MS",
        use_for=USE_FOR["mcu_dirty"] + ["low_angle",
                                        "signature_angle",
                                        "glass_foreground"],
        hide=["ACTOR_B:render+shadow"], clean=False,
    )
    cameras.append({"name": cam.name, "type": "MS",
                    "use_for": list(USE_FOR["mcu_dirty"]) +
                               ["low_angle", "signature_angle",
                                "glass_foreground"],
                    "hide": ["ACTOR_B:render+shadow"],
                    "clean": False,
                    "lens_mm": cam.data.lens})

    # --- HERO PROP INSERT CAMERAS ---
    cam_h1_loc = mid + perp * (-0.30) + axis * (-0.30)
    cam_h1_loc.z = prop_z + 0.45
    cam_h1_tgt = mid + perp * (0.00) + axis * (0.10)
    cam_h1_tgt.z = prop_z

    cam_h1 = make_camera(
        "CAM_insert_hero_1",
        location=cam_h1_loc,
        target=cam_h1_tgt,
        lens_mm=85.0, shot_type="CU",
        use_for=["insert", "hero_prop_1"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_h1.name, "type": "CU",
                    "use_for": ["insert", "hero_prop_1"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_h1.data.lens})

    cam_h2_loc = mid + perp * (0.00) + axis * (-0.40)
    cam_h2_loc.z = prop_z + 0.45
    cam_h2_tgt = mid + perp * (0.30) + axis * (-0.10)
    cam_h2_tgt.z = prop_z

    cam_h2 = make_camera(
        "CAM_insert_hero_2",
        location=cam_h2_loc,
        target=cam_h2_tgt,
        lens_mm=85.0, shot_type="CU",
        use_for=["insert", "hero_prop_2"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_h2.name, "type": "CU",
                    "use_for": ["insert", "hero_prop_2"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_h2.data.lens})

    # -----------------------------------------------------------------
    # 12. Hero / fixed prop registration
    # -----------------------------------------------------------------
    hero_props = []

    # Determine counter surface Z (Already calculated above)


    _PROP_OFFSETS = [
        (0.0,  +0.10),  # HERO_PROP_1 (service bell/vessel)
        (0.30, -0.10),  # HERO_PROP_2 (clipboard/flat object)
    ]
    _PROP_DEFAULTS = [
        ("coffee_mug", "vessel"),
        ("book",       "flat_object"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        px = mid.x + perp.x * dx + axis.x * dy
        py = mid.y + perp.y * dx + axis.y * dy
        hero = append_asset(props_lib, default_asset, slot_id,
                             (px, py, prop_z))
        if hero is None:
            if category == "flat_object":
                hero = make_proxy(slot_id, (0.20, 0.28, 0.04),
                                   (px, py, prop_z + 0.02))
            else:
                hero = make_proxy(slot_id, (0.07, 0.07, 0.18),
                                   (px, py, prop_z + 0.09))
        hero_props.append({"id": slot_id,
                           "asset_id": default_asset,
                           "default_asset": default_asset,
                           "surface": "FRONT_COUNTER.surface",
                           "category": category,
                           "required": False})

    fixed_props = []
    if not is_environment_skipped():
        fixed_props = [
            {"id": "FRONT_COUNTER", "name": "Front_Counter_Top",
             "asset_id": "_inline_counter",
             "world_position": [0.0, 0.0, 0.0],
             "rotation_euler_deg": [0, 0, 0]},
            {"id": "GLASS_PARTITION", "name": "Glass_Partition",
             "asset_id": "_inline_glass",
             "world_position": [0.0, 0.0, (GLASS_BOT_Z + GLASS_TOP_Z) / 2],
             "rotation_euler_deg": [0, 0, 0]},
            {"id": "BACK_COUNTER", "name": "Back_Counter_Top",
             "asset_id": "_inline_counter",
             "world_position": [0.0, bc_y, 0.0],
             "rotation_euler_deg": [0, 0, 0]},
            {"id": "WORKER_TERMINAL", "name": "Worker_Terminal",
             "asset_id": "laptop",
             "world_position": [-0.50, bc_y - 0.05, bc_H],
             "rotation_euler_deg": [0, 0, 0]},
        ]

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
