"""
archetypes/bar_counter_2p.py
============================

Two characters seated on bar stools at a bar counter, side-by-side, both
facing forward (toward the bar/bartender). Less formal than restaurant;
the public-but-intimate setting allows revealing conversations between
people who wouldn't have them at home.

Layout (top-down, +Y forward, toward the bar):
                ┌─────────────────────┐
                │   BACK BAR (wall)   │  <- bottles, depth
                │═════════════════════│
                │     BAR_COUNTER      │  <- bar surface
                │  ┌────┐  ┌────┐     │
                │  │ A  │  │ B  │     │  <- bar stools
                │  └────┘  └────┘     │
                │                     │
                │     (room)          │
                │                     │
                │   Wall_S            │
                └─────────────────────┘
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, make_box, make_mat,
    seat_actor,
    set_skip_environment, is_environment_skipped,
)
from archetypes._camera_kit import (
    add_master_smart, add_two_shot_smart, add_master, add_two_shot, add_mcu_pair, add_cu_pair,
    add_ots_pair, add_insert_smart, add_insert, USE_FOR, make_camera,
    add_monologue_camera,
    add_cu_pair_smart, add_mcu_pair_smart, add_ots_pair_smart,
)


META = {
    "archetype_id": "bar_counter_2p",
    "version":      "1.0.0",
    "description":  "Two characters seated on bar stools side-by-side at "
                    "a bar counter, both facing the bar. Confessional, "
                    "casual, post-work decompression, romantic-tentative, "
                    "encounter-with-stranger. Strong noir / character "
                    "introspection / meet-cute tradition.",
    "num_actors":   2,
    "lighting_preset": "noir_bar",
    "room_size_m":  [9.0, 6.0, 3.2],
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
            "zone_tags": ["single_seated", "two_shot_seated", "seated_at_bar", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_B",
        },
        {
            "slot_id": "ACTOR_B",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "seated_at_bar", "face_to_face_OTS_2P"],
            "face_target": "ACTOR_A",
        },
    ],
    "hero_prop_surfaces": [],
}

# Bar counter at +Y (north), stools to the south of it
BAR_COUNTER_Y     =  1.20    # north of room center
BAR_SURFACE_Z     =  1.10
STOOL_A_X         = -0.45
STOOL_B_X         =  0.45
STOOL_Y           =  BAR_COUNTER_Y - 0.55
STOOL_SEAT_Z      =  0.75    # world Z of the bar stool's seat surface

# NOTE on actor placement: do NOT pre-lift the actor before calling
# seat_actor(). place_seated_on_furniture's lift math expects the actor
# to be at z=0 — it computes the new z from the seat snap and the hips
# world position, and that arithmetic is only correct if the actor's
# origin was at the floor. A previous version of this archetype lifted
# actors by (STOOL_SEAT_Z - 0.45) before seating them, which made
# place_seated_on_furniture place them BELOW the floor (origin at
# z=-0.07), and the stool seat ended up cutting through the torso.
# Just place actors at z=0 — seat_actor handles the lift correctly.
HERO_PROP_Z       =  BAR_SURFACE_Z + 0.005


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — dim, warm bar palette
    build_room_shell(rw, rd, rh,
                     floor_color=(0.18, 0.14, 0.12, 1.0),  # dark wood
                     wall_color=(0.32, 0.22, 0.18, 1.0),   # deep amber
                     ceiling_color=(0.10, 0.08, 0.07, 1.0))

    # 2. Lighting — noir bar (low pendants, warm back-bar wash)
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props
    fixed = []

    # Bar counter
    bar = append_asset(props_lib, "bar_counter", "BAR_01",
                       (0, BAR_COUNTER_Y, 0))
    if bar is None:
        bar = make_proxy("BAR_01", (3.5, 0.6, BAR_SURFACE_Z),
                         (0, BAR_COUNTER_Y, BAR_SURFACE_Z/2))
    fixed.append({"id": "BAR_01", "asset_id": "bar_counter",
                  "location": [0, BAR_COUNTER_Y, 0]})

    # Two bar stools
    stool_a = append_asset(props_lib, "bar_stool", "STOOL_A",
                           (STOOL_A_X, STOOL_Y, 0), yaw_deg=0)
    if stool_a is None:
        stool_a = make_proxy("STOOL_A", (0.40, 0.40, STOOL_SEAT_Z),
                             (STOOL_A_X, STOOL_Y, STOOL_SEAT_Z/2))
    fixed.append({"id": "STOOL_A", "asset_id": "bar_stool",
                  "location": [STOOL_A_X, STOOL_Y, 0]})

    stool_b = append_asset(props_lib, "bar_stool", "STOOL_B",
                           (STOOL_B_X, STOOL_Y, 0), yaw_deg=0)
    if stool_b is None:
        stool_b = make_proxy("STOOL_B", (0.40, 0.40, STOOL_SEAT_Z),
                             (STOOL_B_X, STOOL_Y, STOOL_SEAT_Z/2))
    fixed.append({"id": "STOOL_B", "asset_id": "bar_stool",
                  "location": [STOOL_B_X, STOOL_Y, 0]})

    # Back bar — bottles wall behind the counter, AGAINST the north wall.
    # Room half-depth = rd/2 = 3.0 → north wall at world y=+3.0. Shelf
    # depth 0.30, so center at y = 3.0 - 0.15 = 2.85 puts the shelf's
    # back face flush against the wall and frees the bartender's
    # working space (y≈1.6–2.7) between the counter and the shelf.
    BACKBAR_Y = rd/2 - 0.15
    backbar_mat = make_mat("mat_backbar", (0.18, 0.12, 0.08, 1.0),
                           roughness=0.30)
    make_box("BACK_BAR_SHELF",
             (3.5, 0.30, 1.6),
             (0, BACKBAR_Y, BAR_SURFACE_Z + 0.80),
             backbar_mat)
    fixed.append({"id": "BACK_BAR_SHELF", "asset_id": "_proxy_backbar_shelf",
                  "location": [0, BACKBAR_Y, BAR_SURFACE_Z + 0.80]})

    # A few bottles on the back bar for silhouette interest. Anchored to
    # BACKBAR_Y so they move along with the shelf — previously at a
    # fixed y=1.60 which decoupled them from the shelf when it moved.
    for i, x in enumerate([-1.2, -0.5, 0.4, 1.0, 1.4]):
        bottle = append_asset(props_lib, "bottle", f"BOTTLE_{i}",
                              (x, BACKBAR_Y - 0.10,
                               BAR_SURFACE_Z + 0.10))
        if bottle is None:
            break  # asset library lacks bottle; that's fine

    # Pendant light over the bar — atmospheric signature.
    # The pendant_anchor asset is authored to hang from a ceiling: it has
    # a 'ceiling_anchor' snap point at the top and a 'light_source' snap
    # point at the bottom. Placing the asset origin at z=2.4 (as before)
    # left the pendant floating 80cm below the ceiling with no visible
    # cord reaching up. We place it at the ceiling height instead so the
    # asset's full body — cord + shade — is in frame, with the shade
    # hanging at its authored height above the bar.
    PENDANT_CEILING_Z = rh - 0.05  # just under the ceiling surface
    pendant = append_asset(props_lib, "pendant_anchor", "PENDANT_01",
                           (0, BAR_COUNTER_Y - 0.30, PENDANT_CEILING_Z))
    if pendant is not None:
        fixed.append({"id": "PENDANT_01", "asset_id": "pendant_anchor",
                      "location": [0, BAR_COUNTER_Y - 0.30,
                                   PENDANT_CEILING_Z]})

    # 4. Actors — both seated facing forward (north toward bar).
    # Use character_seated_at_bar so hands rest on the counter at z=1.10
    # (rather than character_seated, which puts hands in the lap).
    # Place at z=0; seat_actor handles the lift onto the stool's seat
    # snap. (See note at top of file about why pre-lifting is wrong.)
    actors = []
    actor_a = append_asset(props_lib, "character_seated_at_bar", "ACTOR_A",
                           (STOOL_A_X, STOOL_Y, 0))
    actor_b = append_asset(props_lib, "character_seated_at_bar", "ACTOR_B",
                           (STOOL_B_X, STOOL_Y, 0))
    if actor_a is None:
        actor_a = make_proxy("ACTOR_A", (0.5, 0.5, 1.3),
                             (STOOL_A_X, STOOL_Y, STOOL_SEAT_Z + 0.65))
    if actor_b is None:
        actor_b = make_proxy("ACTOR_B", (0.5, 0.5, 1.3),
                             (STOOL_B_X, STOOL_Y, STOOL_SEAT_Z + 0.65))

    # Both face toward the bar (north of their position). Pass a point
    # 1m north of each actor as the face target. Posture "seated_at_table"
    # is correct for the at-bar variant since body shape is the same as
    # the table version (only hand height differs).
    a_data = seat_actor(actor_a, stool_a,
                        face_target=(STOOL_A_X, STOOL_Y + 1.0),
                        posture="seated_at_table")
    b_data = seat_actor(actor_b, stool_b,
                        face_target=(STOOL_B_X, STOOL_Y + 1.0),
                        posture="seated_at_table")

    actors.append({"id": "ACTOR_A", "asset_id": "character_seated_at_bar",
                   "default_position": "stool_left", "required": True,
                   "posture": "seated_at_table"})
    actors.append({"id": "ACTOR_B", "asset_id": "character_seated_at_bar",
                   "default_position": "stool_right", "required": True,
                   "posture": "seated_at_table"})

    # 5. Hero props — up to 3 distinct prop slots on bar counter.
    hero_props = []
    mid_x = (actor_a.location.x + actor_b.location.x) / 2
    mid_y = BAR_COUNTER_Y

    # Determine counter surface Z
    prop_z = HERO_PROP_Z
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("counter_") or sn.startswith("bar_") or sn.startswith("table_") or sn.startswith("crate_")) and sn.endswith("_C"):
                wt = obj.matrix_world.translation
                dist = ((wt.x - mid_x)**2 + (wt.y - mid_y)**2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_snap = obj
        if best_snap is not None:
            # Find the counter top mesh sibling to get its actual surface Z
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

    _PROP_OFFSETS = [
        (-0.35, -0.10),   # HERO_PROP_1 — Actor A drink
        (0.55,  -0.10),   # HERO_PROP_2 — Actor B drink
        (0.10,  -0.15),   # HERO_PROP_3 — snack/plate or menu
    ]
    _PROP_DEFAULTS = [
        ("drinking_glass", "vessel"),
        ("drinking_glass", "vessel"),
        ("dining_plate",   "small_object"),
    ]

    for idx, ((dx, dy), (default_asset, category)) in enumerate(
            zip(_PROP_OFFSETS, _PROP_DEFAULTS), start=1):
        slot_id = f"HERO_PROP_{idx}"
        px = dx
        py = BAR_COUNTER_Y + dy
        prop_obj = append_asset(props_lib, default_asset, slot_id,
                                (px, py, prop_z))
        if prop_obj is None:
            dim = (0.07, 0.07, 0.12) if default_asset == "drinking_glass" else (0.25, 0.25, 0.02)
            prop_obj = make_proxy(slot_id, dim, (px, py, prop_z))
        hero_props.append({
            "id": slot_id,
            "asset_id": default_asset,
            "default_asset": default_asset,
            "surface": "BAR_01.surface",
            "category": category,
            "required": False,
            "default_location": [dx, dy]
        })

    # 6. Cameras
    cameras = []
    # Query actual eye world positions from each actor (more accurate
    # than computing from constants — the actor's actual eye Z depends
    # on the asset's hip-to-eye offset, the stool's seat height, and
    # how seat_actor lifted them; we shouldn't reproduce that math
    # by hand).
    EYE_Z_A = a_data["eye"].z
    EYE_Z_B = b_data["eye"].z
    EYE_HEIGHT = (EYE_Z_A + EYE_Z_B) / 2.0   # average for two-shot framings
    eye_a = (STOOL_A_X, STOOL_Y, EYE_Z_A)
    eye_b = (STOOL_B_X, STOOL_Y, EYE_Z_B)
    midpoint = ((STOOL_A_X + STOOL_B_X)/2, STOOL_Y, EYE_HEIGHT)

    # Master — from across the bar, deep and wide
    add_master_smart(a_data, b_data, offset_x=3.0, offset_y=STOOL_Y - 3.5, z=2.2, target_x=0, target_y=STOOL_Y, target_z=1.4, name="CAM_master",
               lens_mm=28.0, arrangement="side_by_side",
               cameras_out=cameras)

    # Two-shot from one side — both characters in three-quarter
    add_two_shot_smart(a_data, b_data, offset_x=STOOL_B_X + 2.0, offset_y=STOOL_Y - 0.10, z=EYE_HEIGHT, target_x=midpoint[0], target_y=midpoint[1], target_z=midpoint[2], name="CAM_2shot_side",
                 lens_mm=50.0, arrangement="side_by_side",
                 cameras_out=cameras)

    # Two-shot from behind the bar (bartender's POV) — signature shot.
    # Camera is north of the bar counter (which spans y=0.875–1.575) so
    # it isn't embedded INSIDE the bar geometry. y=2.30 puts it in the
    # bartender's working space (between the counter and the now-against-
    # the-wall back bar shelf at y=2.70). Lens 35mm at this distance
    # (~1.65m) gives ~2.0m horizontal frame at 16:9, comfortably fitting
    # both heads (~1.10m needed) with margin.
    cam_bartender = make_camera(
        "CAM_2shot_bartender_pov",
        location=(0, 2.30, EYE_HEIGHT + 0.05),
        target=(midpoint[0], midpoint[1], midpoint[2] - 0.10),
        lens_mm=35.0,
        shot_type="MS",
        use_for=["dialogue_exchange", "establishing", "surveillance"],
        hide=[],
        clean=False,
    )
    cameras.append({"name": cam_bartender.name, "type": "MS",
                    "use_for": ["dialogue_exchange", "establishing", "surveillance"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_bartender.data.lens})

    # MCU pair — both cameras are NORTH of the actors (over the bar
    # counter, looking south at the actors' faces). Previously placed
    # SOUTH of the actors, which captured the BACK of their heads — the
    # actors face north toward the bar, so "front" is north.
    #
    # Camera y=2.0 sits past the bar counter's north face (y=1.575) and
    # south of the back-bar shelf (y=2.70), in the bartender's working
    # space. Targets dropped 0.15m below eye for upper-third eye placement.
    MCU_AIM_DROP = 0.15
    MCU_FRONT_Y = 2.00
    mcu_target_a = (eye_a[0], eye_a[1], eye_a[2] - MCU_AIM_DROP)
    mcu_target_b = (eye_b[0], eye_b[1], eye_b[2] - MCU_AIM_DROP)
    add_mcu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        # MCU of A: dirty has slight angle from B's side (east of A).
        a_dirty_pos=(STOOL_A_X + 0.20, MCU_FRONT_Y, EYE_HEIGHT),
        a_dirty_target=mcu_target_a,
        a_clean_pos=(STOOL_A_X, MCU_FRONT_Y, EYE_HEIGHT),
        a_clean_target=mcu_target_a,
        # MCU of B: mirror — dirty has angle from A's side (west of B).
        b_dirty_pos=(STOOL_B_X - 0.20, MCU_FRONT_Y, EYE_HEIGHT),
        b_dirty_target=mcu_target_b,
        b_clean_pos=(STOOL_B_X, MCU_FRONT_Y, EYE_HEIGHT),
        b_clean_target=mcu_target_b,
        lens_mm=50.0,
        cameras_out=cameras,
    )

    # CU pair — closer than MCU but still NORTH of the actors. Distance
    # constrained by the bar counter (must be y ≥ ~1.65 to clear the
    # bar's north overhang); at this minimum the actor is ~1.0m away,
    # which suits 50mm (gives 0.48m vertical extent — wide-CU but the
    # whole face fits with 0.08m aim_drop pushing eyes to upper third).
    CU_AIM_DROP = 0.08
    CU_FRONT_Y = 1.65
    cu_target_a = (eye_a[0], eye_a[1], eye_a[2] - CU_AIM_DROP)
    cu_target_b = (eye_b[0], eye_b[1], eye_b[2] - CU_AIM_DROP)
    add_cu_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        a_pos=(STOOL_A_X, CU_FRONT_Y, EYE_HEIGHT),
        a_target=cu_target_a,
        b_pos=(STOOL_B_X, CU_FRONT_Y, EYE_HEIGHT),
        b_target=cu_target_b,
        lens_mm=50.0,
        cameras_out=cameras,
    )

    # Profile pair — pure side from the south (audience POV)
    add_monologue_camera(
        "CAM_profile_a",
        location=(STOOL_A_X - 1.6, STOOL_Y, EYE_HEIGHT - 0.02),
        target=eye_a,
        shot_type="MCU", kind="profile", lens_mm=85.0,
        hide=["ACTOR_B:render+shadow"],
        cameras_out=cameras,
    )
    add_monologue_camera(
        "CAM_profile_b",
        location=(STOOL_B_X + 1.6, STOOL_Y, EYE_HEIGHT - 0.02),
        target=eye_b,
        shot_type="MCU", kind="profile", lens_mm=85.0,
        hide=["ACTOR_A:render+shadow"],
        cameras_out=cameras,
    )

    # OTS pair — special case for side-by-side seating. Both actors face
    # north (toward bar), so "behind" them is south. The camera sits south
    # of both actors and laterally offset to put one actor's profile/back-
    # of-head silhouette on one side of frame, the other actor as subject
    # past them. Camera at shoulder height (1.27m for bar-stool seated).
    SHOULDER_DROP = 0.18
    add_ots_pair(
        actor_a_id="ACTOR_A", actor_b_id="ACTOR_B",
        # Over B (right stool)'s shoulder, looking at A (left stool).
        # Camera east of B and south of both, looking northwest at A.
        a_over_b_pos=(STOOL_B_X + 0.30, STOOL_Y - 0.45,
                      EYE_HEIGHT - SHOULDER_DROP),
        a_over_b_target=(STOOL_A_X, STOOL_Y, EYE_HEIGHT - 0.05),
        # Over A (left stool)'s shoulder, looking at B (right stool).
        # Camera west of A and south of both, looking northeast at B.
        b_over_a_pos=(STOOL_A_X - 0.30, STOOL_Y - 0.45,
                      EYE_HEIGHT - SHOULDER_DROP),
        b_over_a_target=(STOOL_B_X, STOOL_Y, EYE_HEIGHT - 0.05),
        lens_mm=50.0,
        cameras_out=cameras,
    )

    # INSERT — dynamic cameras for each hero prop slot
    for idx, (dx, dy) in enumerate(_PROP_OFFSETS, start=1):
        px = dx
        py = BAR_COUNTER_Y + dy
        add_insert_smart(a_data, b_data,
                   offset_x=px, offset_y=py, z=prop_z + 0.40,
                   target_x=px, target_y=py, target_z=prop_z,
                   name=f"CAM_insert_hero_{idx}",
                   lens_mm=85.0, arrangement="side_by_side",
                   cameras_out=cameras)


    set_skip_environment(False)
    # Clean up the environment flag

    return {
        "archetype_id": META["archetype_id"],
        "version":      META["version"],
        "description":  META["description"],
        "room":         {"size_m": META["room_size_m"]},
        "slots": {
            "actors":      actors,
            "hero_props":  hero_props,
            "fixed_props": fixed,
        },
        "cameras":  cameras,
        "lighting": lighting,
        "blocking_pattern": BLOCKING_PATTERN,
    }
