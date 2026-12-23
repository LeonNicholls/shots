"""
archetypes/group_around_object.py
==================================

3–6 characters clustered around a shared focal point on a central
surface. The OBJECT is the subject; the characters are reaction.

Layout (top-down, +Y north — round work table at origin):

                ACTOR_N (lead)
                    ▼
             ┌──────────┐
             │          │
   ACTOR_W ▶ │  TABLE   │ ◀ ACTOR_E
             │ + OBJECT │
             │          │
             └──────────┘
                    ▲
                ACTOR_S

ACTOR_N is required (the lead — points at evidence, leads briefing,
delivers the reveal). ACTOR_S, E, W are optional. All face the table
center; their face_targets are the focal object on the table surface.

Coverage emphasizes:
  - high-angle wide showing the whole cluster + object spatially
  - low-angle insert isolating the focal object
  - reaction MCU per filled actor, other actors hidden render+shadow
  - reaction CU per filled actor, other actors hidden render+shadow
  - across-object MCU (N looking at S past the evidence)
  - lead-emphasis low-angle hero on ACTOR_N

Used for: investigation, autopsy, military planning, war-room moments,
evidence review, scientific reveal, "we found something" briefings.

DESIGN NOTES (Tier 3):
  - First multi-actor archetype where the dramatic subject is NOT one
    of the actors. Coverage is structured around the OBJECT, with
    actors as reaction. Every reaction camera is aimed across the
    object, not across an empty floor.
  - Characters stand (vs sit) — the standing huddle is the canonical
    pattern for this scene type.
  - Round table chosen over rectangular: huddle vs assembly. A round
    table reads "ad-hoc gathering around the thing"; a rectangular
    table reads "formal meeting with hierarchy." A future variant
    `group_around_slab` (rectangular, autopsy/morgue) can extend this
    pattern when needed.
"""

import math

from archetype_helpers import (
    append_asset, make_proxy, build_room_shell,
    apply_lighting_preset, snap_world,
    stand_actor,
    set_skip_environment, is_environment_skipped,
)
from ._camera_kit import (
    add_master, add_insert, USE_FOR, make_camera,
)


META = {
    "archetype_id": "group_around_object",
    "version":      "1.0.0",
    "description":  "3-6 characters clustered around a focal object on "
                    "a central work table. The object is the dramatic "
                    "subject; characters are reaction. Suited for "
                    "investigation, autopsy, war-room planning, "
                    "evidence review, scientific reveal.",
    "num_actors":   4,    # max for v1; ACTOR_N required, others optional
    "min_actors":   3,
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [5.0, 5.0, 3.0],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "circular_standing_4p",
    "num_actors": 4,
    "arrangement": "circular",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_ACTOR",
            "posture": "standing",
            "zone_tags": ["single_standing"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": ["table_surface"],
}

# --- Geometry constants ---
TABLE_R          = 0.50    # central_work_table radius (1 m diameter)
TABLE_H          = 0.85    # surface Z
HERO_PROP_Z      = TABLE_H + 0.005

# Actor standing positions — fall back if table asset has no stand_*
# snaps. SP = TABLE_R + 0.30 = 0.80m from origin.
SP               = TABLE_R + 0.30
EYE_Z_FALLBACK   = 1.65    # standing adult eye height (queried per-actor)


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Room — neutral, procedural feel
    build_room_shell(rw, rd, rh,
                     floor_color=(0.32, 0.32, 0.34, 1.0),
                     wall_color=(0.65, 0.66, 0.68, 1.0),
                     ceiling_color=(0.85, 0.86, 0.88, 1.0))

    # 2. Lighting
    lighting = apply_lighting_preset(META["lighting_preset"])

    # 3. Fixed props — the central work table
    fixed = []
    table = append_asset(props_lib, "central_work_table", "TABLE_01",
                         (0, 0, 0))
    if table is None:
        table = make_proxy("TABLE_01", (1.0, 1.0, TABLE_H),
                           (0, 0, TABLE_H/2))
    fixed.append({"id": "TABLE_01", "asset_id": "central_work_table",
                  "location": [0, 0, 0]})

    # 4. Actors — standing around the table, all facing the focal
    # object on the table center.
    actors      = []
    actor_data  = {}
    actor_specs = [
        # (id, snap_name, fallback_xy, role_hint, default_position, required)
        ("ACTOR_N", "stand_n", (0,   +SP), "lead",        "north", True),
        ("ACTOR_S", "stand_s", (0,   -SP), "second",      "south", False),
        ("ACTOR_E", "stand_e", (+SP,  0),  "third",       "east",  False),
        ("ACTOR_W", "stand_w", (-SP,  0),  "fourth",      "west",  False),
    ]

    # The focal point — table center at the surface plane. Everybody
    # looks down/inward at this.
    OBJECT_CENTER = (0.0, 0.0, TABLE_H)

    for actor_id, snap_name, fallback_xy, role_hint, default_pos, required in actor_specs:
        # Query the table's stand_* snap if present, otherwise fall back.
        stand_world = (snap_world(table, snap_name)
                       if table and not table.get("is_proxy") else None)
        if stand_world is not None:
            xy = (stand_world.x, stand_world.y)
        else:
            xy = fallback_xy

        actor = append_asset(props_lib, "character_standing",
                             actor_id, (xy[0], xy[1], 0))
        if actor is None:
            actor = make_proxy(actor_id, (0.5, 0.5, 1.85),
                               (xy[0], xy[1], 0.93))

        # stand_actor sets yaw to face the object center. Place at
        # ground (z=0), let the asset's own geometry put eyes at the
        # right height.
        a_data = stand_actor(actor,
                             location=(xy[0], xy[1], 0),
                             face_target=OBJECT_CENTER,
                             posture="standing")
        actor_data[actor_id] = a_data

        actors.append({"id": actor_id,
                       "asset_id": "character_standing",
                       "default_position": default_pos,
                       "role_hint": role_hint,
                       "required": required,
                       "posture": "standing"})

    # 5. Hero props — focal objects on the table.
    # Determine table surface Z height
    prop_z = HERO_PROP_Z
    if zone_assignments:
        import bpy as _bpy
        best_dist = float('inf')
        best_snap = None
        for obj in _bpy.data.objects:
            sn = obj.get("snap_name", "")
            if (sn.startswith("table_") or sn.startswith("desk_") or sn.startswith("crate_")) and sn.endswith("_C"):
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
                print(f"  📏 Table surface at z={surface_z:.3f}, placing props at z={prop_z:.3f}")
            else:
                prop_z = best_snap.matrix_world.translation.z + 0.01

    hero_props = []
    _PROP_CONFIGS = [
        ("HERO_PROP_1", (0.0, 0.0), "document_stack", "evidence", True),
        ("HERO_PROP_2", (-0.25, 0.10), "document_stack", "evidence", False),
        ("HERO_PROP_3", (0.25, -0.10), "coffee_mug", "vessel", False),
    ]

    for slot_id, (dx, dy), default_asset, category, required in _PROP_CONFIGS:
        obj = append_asset(props_lib, default_asset, slot_id,
                           (dx, dy, prop_z))
        if obj is None:
            if category == "vessel":
                obj = make_proxy(slot_id, (0.07, 0.07, 0.18),
                                 (dx, dy, prop_z + 0.09))
            else:
                obj = make_proxy(slot_id, (0.21, 0.297, 0.02),
                                 (dx, dy, prop_z + 0.01))
        hero_props.append({"id": slot_id,
                           "asset_id": default_asset,
                           "default_asset": default_asset,
                           "surface": "TABLE_01.surface",
                           "category": category,
                           "required": required})

    # 6. Cameras
    cameras = []

    # Average eye Z across filled actors (for wides). Standing eye
    # comes from the actor data dict — typically ~1.65 m.
    eye_zs = [d["eye"].z for d in actor_data.values()]
    EYE_Z_AVG = sum(eye_zs) / len(eye_zs) if eye_zs else EYE_Z_FALLBACK

    # --- Master: corner-of-room high wide. Captures whole cluster
    # plus the table at once. Useful for spatial orientation.
    add_master("CAM_master",
               location=(2.0, -2.4, 2.4),
               target=(0, 0, TABLE_H + 0.10),
               lens_mm=24.0,
               cameras_out=cameras)

    # --- High-angle wide: directly overhead and slightly south,
    # angled down at the table. The "god's-eye-view of the huddle"
    # composition. All actors visible; object is the geometric center.
    cam_high = make_camera(
        "CAM_high_angle_wide",
        location=(0, -1.2, 2.6),
        target=(0, 0, TABLE_H),
        lens_mm=28.0, shot_type="WS",
        use_for=["establishing", "spatial_orientation", "group_assembled"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_high.name, "type": "WS",
                    "use_for": ["establishing", "spatial_orientation",
                                "group_assembled"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_high.data.lens})

    # --- HERO PROP INSERT CAMERAS ---
    cam_h1 = make_camera(
        "CAM_insert_hero_1",
        location=(0, -(TABLE_R + 0.05), prop_z + 0.08),
        target=(0.0, 0.0, prop_z),
        lens_mm=50.0, shot_type="INSERT",
        use_for=["insert", "hero_prop_1"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_h1.name, "type": "INSERT",
                    "use_for": ["insert", "hero_prop_1"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_h1.data.lens})

    cam_h2 = make_camera(
        "CAM_insert_hero_2",
        location=(-0.25, -(TABLE_R + 0.05) + 0.10, prop_z + 0.08),
        target=(-0.25, 0.10, prop_z),
        lens_mm=50.0, shot_type="INSERT",
        use_for=["insert", "hero_prop_2"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_h2.name, "type": "INSERT",
                    "use_for": ["insert", "hero_prop_2"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_h2.data.lens})

    cam_h3 = make_camera(
        "CAM_insert_hero_3",
        location=(0.25, -(TABLE_R + 0.05) - 0.10, prop_z + 0.08),
        target=(0.25, -0.10, prop_z),
        lens_mm=50.0, shot_type="INSERT",
        use_for=["insert", "hero_prop_3"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_h3.name, "type": "INSERT",
                    "use_for": ["insert", "hero_prop_3"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_h3.data.lens})

    # --- Reaction MCU per filled actor: camera at the OPPOSITE side
    # of the table, looking back across the object at the actor's
    # face. This is the canonical "reaction across evidence" frame.
    #
    # Geometry: each actor stands at radius SP=0.80 from origin. The
    # camera goes on the opposite side at radius CAM_R looking at the
    # actor's eye. CAM_R chosen so camera-to-actor distance gives an
    # 85mm lens proper MCU framing (~0.55m vertical extent).
    #
    # Framing math — Blender default camera is 36mm sensor width,
    # auto-fit, so on a 16:9 render the vertical sensor is 20.25mm.
    # Vertical extent at distance d (mm) for lens L (mm):
    #     extent = d × 20.25 / L
    # Standing actor (character_standing): eye at z=1.79, crown at
    # z=1.93, chin at z=1.65, shoulder at z=1.53. Head spans 28cm.
    # For MCU = head + shoulders + upper chest, want extent ~ 0.55m.
    # 85mm: 0.55 = d × 20.25/85 → d = 2.31m → CAM_R = 1.51m.
    #
    # Aim drop 0.10 (not the kit-default 0.15) — at 0.55m extent,
    # 0.10 puts the eye at 32% from top (upper third) and gives the
    # crown 3.4cm headroom. The 0.15 kit default would clip the crown.
    CAM_R         = 1.50
    MCU_AIM_DROP  = 0.10
    for actor_id, a_data in actor_data.items():
        eye      = a_data["eye"]
        # Camera goes on the diametrically opposite side. The actor's
        # XY position relative to origin tells us the direction; the
        # camera is at -1 * (that direction) at radius CAM_R.
        actor_x  = a_data["actor"].location[0] if a_data["actor"] else 0
        actor_y  = a_data["actor"].location[1] if a_data["actor"] else 0
        # Unit vector from origin to actor:
        d        = math.sqrt(actor_x*actor_x + actor_y*actor_y) or 1.0
        ux, uy   = actor_x/d, actor_y/d
        # Camera on opposite side at CAM_R from origin:
        cam_pos  = (-ux * CAM_R, -uy * CAM_R, eye.z)
        # Hide the other filled actors so the MCU is clean
        hide     = [f"{aid}:render+shadow"
                    for aid in actor_data if aid != actor_id]

        cam = make_camera(
            f"CAM_reaction_{actor_id.lower()}",
            location=cam_pos,
            target=(eye.x, eye.y, eye.z - MCU_AIM_DROP),
            lens_mm=85.0, shot_type="MCU",
            use_for=USE_FOR["mcu_clean"],
            hide=hide, clean=True,
        )
        cameras.append({"name": cam.name, "type": "MCU",
                        "use_for": list(USE_FOR["mcu_clean"]),
                        "hide": list(hide), "clean": True,
                        "lens_mm": cam.data.lens})

        # CU Camera: same direction but closer (0.70m distance)
        cam_pos_cu = (actor_x - ux * 0.70, actor_y - uy * 0.70, eye.z)
        cam_cu = make_camera(
            f"CAM_cu_{actor_id.lower()}_clean",
            location=cam_pos_cu,
            target=(eye.x, eye.y, eye.z - 0.08),
            lens_mm=50.0, shot_type="CU",
            use_for=USE_FOR["cu_clean"],
            hide=hide, clean=True,
        )
        cameras.append({"name": cam_cu.name, "type": "CU",
                        "use_for": list(USE_FOR["cu_clean"]),
                        "hide": list(hide), "clean": True,
                        "lens_mm": cam_cu.data.lens})

    # --- Across-object MCU: looking from ACTOR_N's position past the
    # focal object to ACTOR_S. Captures both heads in the same frame
    # with the object dominant in foreground — "speak past the
    # evidence to your colleague" beat.
    #
    # Camera just behind ACTOR_N at slight offset (so we see N's
    # near-shoulder in foreground, the object on the table in
    # mid-ground, and S's face beyond). 50mm — natural perspective.
    eye_n = actor_data["ACTOR_N"]["eye"]
    eye_s = actor_data["ACTOR_S"]["eye"]
    cam_across = make_camera(
        "CAM_across_object_n_to_s",
        # Behind N, slightly offset to her left so N's right shoulder
        # is foreground. Camera at N's eye height.
        location=(0.20, +SP + 0.25, eye_n.z),
        target=(eye_s.x, eye_s.y, eye_s.z - 0.05),
        lens_mm=50.0, shot_type="MS",
        use_for=["dialogue_exchange", "across_object_eyeline",
                 "evidence_discussion"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_across.name, "type": "MS",
                    "use_for": ["dialogue_exchange", "across_object_eyeline",
                                "evidence_discussion"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_across.data.lens})

    # --- Lead emphasis: low angle on ACTOR_N, looking up. The "I
    # have a theory / here's what we know" beat. Camera at ~chest
    # height of an opposite-side actor, tilted up to N. Frames N
    # against the ceiling, table below frame.
    cam_lead = make_camera(
        "CAM_lead_emphasis",
        location=(0, -(SP + 0.30), 1.20),
        target=(eye_n.x, eye_n.y, eye_n.z),
        lens_mm=50.0, shot_type="MCU",
        use_for=["heroic", "revelation", "leadership_beat"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_lead.name, "type": "MCU",
                    "use_for": ["heroic", "revelation", "leadership_beat"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_lead.data.lens})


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
