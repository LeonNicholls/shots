"""
archetypes/lecture_hall_speaker.py
===================================

One speaker addressing a seated audience — the canonical one-to-many
dramatic geometry. Speaker stands behind a podium with a whiteboard
on the wall behind them; the audience sits in rows facing the speaker.

Layout (top-down, +Y north — audience faces south toward speaker):

         ┌──────────────────────────────────┐
         │       WHITEBOARD (south wall)    │   ← y = -5
         │                                  │
         │           ▼ speaker faces +Y     │
         │           ●  SPEAKER             │   ← y ≈ -3.5
         │          ▭▭  podium              │   ← y ≈ -3.0
         │                                  │
         │       (open speaker zone)        │
         │                                  │
         │     ●     ●     ●  AUD_01..03    │   ← y = -1.0
         │                                  │
         │     ●     ●     ●  AUD_04..06    │   ← y = +1.5
         │                                  │
         │     ●     ●     ●  AUD_07..09    │   ← y = +4.0
         │                                  │
         └──────────────────────────────────┘

ACTOR_SPEAKER is required. All audience slots are optional — the
scene-realizer fills as many as the script needs (front row prominent,
back rows often empty or sparsely filled).

Coverage:
  - CAM_master: wide of full hall, establishing speaker + audience
  - CAM_speaker_single: tight on speaker at podium (clean, audience hidden)
  - CAM_speaker_cu_clean: clean Close-Up on speaker
  - CAM_speaker_low_angle: heroic upward angle on speaker
  - CAM_speaker_from_audience: OTS-style, back-of-head of front-row
    audience in foreground, speaker beyond
  - CAM_audience_from_speaker: speaker's POV out at the audience
  - CAM_audience_reaction: tight on prominent front-center audience member

Used for: lectures, briefings, congressional testimony, courtroom-
style addresses, town halls, the "delivering the news to a room of
peers" beat. Distinct one-to-many staging is core to the historical-
parallels format (parliament speeches, philosophical addresses, rally
cinema, etc.).

DESIGN NOTES (Tier 3):
  - First archetype where a single protagonist faces a populated
    audience as the dramatic counterpoint. Coverage emphasizes the
    asymmetric geometry: speaker is the dramatic subject, audience is
    the contextualizing crowd.
  - Custom lighting (key on speaker + dim house lights). The kit's
    standard presets assume a square ~5m room; an 8x10m lecture hall
    needs lights distributed along its length, with extra brightness
    on the speaker.
  - Hall is FLAT (not tiered) for v1 simplicity. A future
    `lecture_hall_tiered` variant could add raked seating with risers
    if dramatic geometry calls for it.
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
    "archetype_id": "lecture_hall_speaker",
    "version":      "1.0.0",
    "description":  "One speaker addressing a seated audience from "
                    "behind a podium. Speaker is the dramatic subject; "
                    "audience contextualizes. Suited for lectures, "
                    "briefings, hearings, philosophical addresses, "
                    "speeches (one-to-many geometry).",
    "num_actors":   10,    # 1 speaker + 9 audience max
    "min_actors":   1,     # speaker alone is a valid degenerate scene
    "lighting_preset": "cool_naturalistic",
    "room_size_m":  [8.0, 10.0, 4.0],
}




# Blocking pattern — describes actor arrangement independently of environment.
BLOCKING_PATTERN = {
    "pattern_id": "face_to_face_seated_10p",
    "num_actors": 10,
    "arrangement": "face_to_face",
    "zone_requirements": [
        {
            "slot_id": "ACTOR_ACTOR",
            "posture": "seated",
            "zone_tags": ["single_seated", "two_shot_seated", "at_podium", "face_to_face_OTS_2P"],
            "face_target": "",
        },
        {
            "slot_id": "ACTOR_SPEAKER",
            "posture": "standing",
            "zone_tags": ["single_standing", "at_podium"],
            "face_target": "",
        },
    ],
    "hero_prop_surfaces": [],
}

# --- Geometry constants ---
SPEAKER_X        =  0.0
SPEAKER_Y        = -3.5    # near south wall, with room behind for board
PODIUM_Y         = -3.0    # 0.5 m in front of speaker
WHITEBOARD_Y     = -5.0 + 0.02   # flush against south wall

# Audience grid: 3 rows of 3 seats each
AUD_ROW_FRONT_Y  = -1.0
AUD_ROW_MID_Y    = +1.5
AUD_ROW_BACK_Y   = +4.0
AUD_X_LEFT       = -1.8
AUD_X_CENTER     =  0.0
AUD_X_RIGHT      = +1.8


def build(props_lib: str, zone_assignments: dict = None) -> dict:

    # Set the environment skip flag so helpers know whether to build geometry
    set_skip_environment(zone_assignments is not None)

    rw, rd, rh = META["room_size_m"]

    # 1. Hall shell — auditorium feel: muted walls, dark floor
    build_room_shell(rw, rd, rh,
                     floor_color=(0.30, 0.28, 0.26, 1.0),    # dark wood/carpet
                     wall_color=(0.62, 0.60, 0.58, 1.0),     # warm gray
                     ceiling_color=(0.85, 0.85, 0.83, 1.0))  # near-white

    # 2. Lighting — key on speaker (warm, focused) + dim cool house
    # lights distributed along the audience zone. Standard presets
    # assume square geometry; an 8x10x4m hall with directional drama
    # (lit speaker, shadowed audience) benefits from explicit per-zone
    # placement.
    KEY_WARM   = (1.00, 0.92, 0.78)   # tungsten-ish, ~3000K
    HOUSE_COOL = (0.90, 0.94, 1.00)   # ~5000K, dim daylight feel
    light_objs = []

    # Strong key over speaker — slightly south of speaker so it
    # "rakes" the speaker's face from the audience side
    light_objs.append(make_area_light(
        "KeySpeaker",
        location=(SPEAKER_X, SPEAKER_Y - 0.5, 3.6),
        target=(SPEAKER_X, SPEAKER_Y, 1.50),
        energy=700.0, size=1.4, color=KEY_WARM))

    # Two house lights distributed over the audience zone, dimmer
    light_objs.append(make_area_light(
        "HouseLightFront",
        location=(0, 0.0, 3.8),
        target=(0, 0.0, 0),
        energy=180.0, size=2.5, color=HOUSE_COOL))
    light_objs.append(make_area_light(
        "HouseLightBack",
        location=(0, +3.0, 3.8),
        target=(0, +3.0, 0),
        energy=180.0, size=2.5, color=HOUSE_COOL))

    lighting = lighting_preset_meta(META["lighting_preset"])

    # 3. Fixed props — whiteboard on south wall, podium in speaker zone,
    # 9 dining chairs (one per audience slot)
    fixed = []

    # Whiteboard, flush against south wall (back wall behind speaker)
    wb = append_asset(props_lib, "whiteboard", "WHITEBOARD",
                      (0, WHITEBOARD_Y, 0))
    if wb is None:
        wb = make_proxy("WHITEBOARD", (1.80, 0.03, 1.20),
                        (0, WHITEBOARD_Y, 1.60))
    fixed.append({"id": "WHITEBOARD", "asset_id": "whiteboard",
                  "location": [0, WHITEBOARD_Y, 0]})

    # Podium in speaker zone, audience-facing side toward +Y
    podium = append_asset(props_lib, "podium", "PODIUM",
                          (SPEAKER_X, PODIUM_Y, 0))
    if podium is None:
        podium = make_proxy("PODIUM", (0.60, 0.40, 1.10),
                            (SPEAKER_X, PODIUM_Y, 0.55))
    fixed.append({"id": "PODIUM", "asset_id": "podium",
                  "location": [SPEAKER_X, PODIUM_Y, 0]})

    # Audience chairs — one per audience slot. Each chair faces -Y
    # (south, toward speaker) → yaw=0 puts the backrest at -Y of seat
    # by default; we want the backrest at +Y (north), so yaw=180.
    chair_specs = []
    for row_label, row_y in [("front", AUD_ROW_FRONT_Y),
                             ("mid",   AUD_ROW_MID_Y),
                             ("back",  AUD_ROW_BACK_Y)]:
        for col_label, col_x in [("L", AUD_X_LEFT),
                                 ("C", AUD_X_CENTER),
                                 ("R", AUD_X_RIGHT)]:
            chair_id = f"CHAIR_{row_label.upper()}_{col_label}"
            chair_specs.append((chair_id, (col_x, row_y, 0)))

    chairs = {}
    for chair_id, loc in chair_specs:
        c = append_asset(props_lib, "dining_chair", chair_id,
                         loc, yaw_deg=180)
        if c is None:
            c = make_proxy(chair_id, (0.45, 0.45, 0.95),
                           (loc[0], loc[1], 0.475))
        chairs[chair_id] = c
        fixed.append({"id": chair_id, "asset_id": "dining_chair",
                      "location": list(loc), "yaw_deg": 180})

    # 4. Actors
    actors      = []
    actor_data  = {}

    # --- ACTOR_SPEAKER: standing at podium, facing +Y (toward audience)
    speaker_pos = (SPEAKER_X, SPEAKER_Y, 0)
    actor_speaker = append_asset(props_lib, "character_standing",
                                 "ACTOR_SPEAKER", speaker_pos)
    if actor_speaker is None:
        actor_speaker = make_proxy("ACTOR_SPEAKER", (0.5, 0.5, 1.85),
                                   (SPEAKER_X, SPEAKER_Y, 0.93))
    audience_focus = (SPEAKER_X, SPEAKER_Y + 5.0, 0)
    speaker_data = stand_actor(actor_speaker, location=speaker_pos,
                               face_target=audience_focus,
                               posture="standing")
    actor_data["ACTOR_SPEAKER"] = speaker_data
    actors.append({"id": "ACTOR_SPEAKER", "asset_id": "character_standing",
                   "default_position": "podium", "role_hint": "speaker",
                   "required": True, "posture": "standing"})

    # --- Audience: 9 slots, all optional. Each faces the speaker.
    # The chair above this seat has yaw=180 so backrest is at +Y;
    # seat_actor places character at the chair's seat snap and turns
    # them to face the speaker.
    speaker_focus = (SPEAKER_X, SPEAKER_Y, 1.50)
    aud_slot_specs = []
    aud_idx = 0
    for row_label, row_y, role_hint in [
        ("front", AUD_ROW_FRONT_Y, "front_row"),
        ("mid",   AUD_ROW_MID_Y,   "middle_row"),
        ("back",  AUD_ROW_BACK_Y,  "back_row"),
    ]:
        for col_label, col_x in [("L", AUD_X_LEFT),
                                 ("C", AUD_X_CENTER),
                                 ("R", AUD_X_RIGHT)]:
            aud_idx += 1
            chair_id = f"CHAIR_{row_label.upper()}_{col_label}"
            aud_slot_specs.append({
                "id":          f"ACTOR_AUD_{aud_idx:02d}",
                "chair_id":    chair_id,
                "fallback_xy": (col_x, row_y),
                "default_pos": f"{row_label}_{col_label.lower()}",
                "role_hint":   role_hint,
            })

    for spec in aud_slot_specs:
        chair = chairs[spec["chair_id"]]
        seat_world = (snap_world(chair, "seat")
                      if chair and not chair.get("is_proxy") else None)
        if seat_world is not None:
            xy = (seat_world.x, seat_world.y)
        else:
            xy = spec["fallback_xy"]

        actor = append_asset(props_lib, "character_seated",
                             spec["id"], (xy[0], xy[1], 0))
        if actor is None:
            actor = make_proxy(spec["id"], (0.5, 0.5, 1.4),
                               (xy[0], xy[1], 0.7))

        a_data = seat_actor(actor, chair, face_target=speaker_focus,
                            posture="seated")
        actor_data[spec["id"]] = a_data

        actors.append({"id": spec["id"],
                       "asset_id": "character_seated",
                       "default_position": spec["default_pos"],
                       "role_hint": spec["role_hint"],
                       "required": False,
                       "posture": "seated"})

    # 5. No hero prop — the speech / addressed-content IS the focus,
    # and is conveyed by the geometry rather than a held object
    hero_props = []

    # 6. Cameras
    cameras = []

    # Speaker eye reference for framing
    speaker_eye = speaker_data["eye"]

    # --- Master: from far back of room, wide of full hall.
    # Lens 28mm at distance ~10m gives 7.2m vertical extent — captures
    # ceiling, full audience block, and speaker beyond.
    add_master("CAM_master",
               location=(0, +rd/2 - 0.5, 1.85),
               target=(SPEAKER_X, SPEAKER_Y, 1.40),
               lens_mm=28.0,
               cameras_out=cameras)

    # --- Speaker single (clean): tight on speaker at podium. All
    # audience members hidden via render+shadow so the framing isolates
    # the speaker against the whiteboard. Distance ~3.5m, 85mm gives
    # 3.5 × 20.25/85 = 0.83m vertical — head + shoulders + upper chest
    # MCU framing, comfortable headroom above crown.
    audience_hide = [f"{aid}:render+shadow" for aid in actor_data
                     if aid != "ACTOR_SPEAKER"]
    cam_speaker_single = make_camera(
        "CAM_speaker_single",
        location=(SPEAKER_X, SPEAKER_Y + 3.5, speaker_eye.z),
        target=(speaker_eye.x, speaker_eye.y, speaker_eye.z - 0.10),
        lens_mm=85.0, shot_type="MCU",
        use_for=USE_FOR["mcu_clean"] + ["speaker_isolated"],
        hide=audience_hide, clean=True,
    )
    cameras.append({"name": cam_speaker_single.name, "type": "MCU",
                    "use_for": list(USE_FOR["mcu_clean"]) +
                               ["speaker_isolated"],
                    "hide": list(audience_hide), "clean": True,
                    "lens_mm": cam_speaker_single.data.lens})

    # --- Speaker low angle (heroic): camera at floor level just past
    # the podium, looking up at speaker. The "address-of-importance"
    # angle. Audience hidden so framing is pure speaker.
    cam_speaker_low = make_camera(
        "CAM_speaker_low_angle",
        location=(SPEAKER_X, SPEAKER_Y + 1.5, 0.50),
        target=(speaker_eye.x, speaker_eye.y, speaker_eye.z),
        lens_mm=35.0, shot_type="MCU",
        use_for=["heroic", "revelation", "speech_emphasis"],
        hide=audience_hide, clean=False,
    )
    cameras.append({"name": cam_speaker_low.name, "type": "MCU",
                    "use_for": ["heroic", "revelation", "speech_emphasis"],
                    "hide": list(audience_hide), "clean": False,
                    "lens_mm": cam_speaker_low.data.lens})

    # --- Speaker from audience: OTS-style framing. Camera positioned
    # behind front-row audience (low, behind their heads), looking at
    # speaker. Foreground audience reads as silhouette/bokeh; speaker
    # is the focal subject.
    cam_speaker_from_aud = make_camera(
        "CAM_speaker_from_audience",
        location=(0, AUD_ROW_FRONT_Y - 0.30, 1.45),
        target=(speaker_eye.x, speaker_eye.y, speaker_eye.z - 0.05),
        lens_mm=70.0, shot_type="MS",
        use_for=["audience_pov", "dialogue_exchange", "address"],
        hide=[], clean=False,
    )
    cameras.append({"name": cam_speaker_from_aud.name, "type": "MS",
                    "use_for": ["audience_pov", "dialogue_exchange", "address"],
                    "hide": [], "clean": False,
                    "lens_mm": cam_speaker_from_aud.data.lens})

    # --- Audience from speaker: speaker's POV, looking out at audience.
    # Speaker NOT in frame (camera replaces them). Frames the audience
    # as a populated mass — the "delivering to the room" angle.
    cam_aud_from_speaker = make_camera(
        "CAM_audience_from_speaker",
        location=(SPEAKER_X, SPEAKER_Y + 0.15, speaker_eye.z),
        target=(0, AUD_ROW_MID_Y, 1.30),
        lens_mm=28.0, shot_type="WS",
        use_for=["speaker_pov", "audience_block", "establishing"],
        hide=["ACTOR_SPEAKER:render+shadow"], clean=False,
    )
    cameras.append({"name": cam_aud_from_speaker.name, "type": "WS",
                    "use_for": ["speaker_pov", "audience_block",
                                "establishing"],
                    "hide": ["ACTOR_SPEAKER:render+shadow"], "clean": False,
                    "lens_mm": cam_aud_from_speaker.data.lens})

    # --- Audience reaction (front center): tight on the prominent
    # front-row-center audience member. This is the slot most likely
    # to be a named "questioner" / "reactor" character. Hide other
    # audience to isolate them.
    front_center_id = "ACTOR_AUD_02"   # front row center per loop order
    if front_center_id in actor_data:
        front_eye = actor_data[front_center_id]["eye"]
        # Camera angled from speaker side (south of audience),
        # looking back at the front-center reaction face. Other
        # audience hidden.
        reaction_hide = [f"{aid}:render+shadow" for aid in actor_data
                         if aid != front_center_id]
        cam_aud_reaction = make_camera(
            "CAM_audience_reaction_front_center",
            location=(0, AUD_ROW_FRONT_Y - 1.6, front_eye.z),
            target=(front_eye.x, front_eye.y, front_eye.z - 0.10),
            lens_mm=85.0, shot_type="MCU",
            use_for=USE_FOR["mcu_clean"] + ["audience_reaction"],
            hide=reaction_hide, clean=True,
        )
        cameras.append({"name": cam_aud_reaction.name, "type": "MCU",
                        "use_for": list(USE_FOR["mcu_clean"]) +
                                   ["audience_reaction"],
                        "hide": list(reaction_hide), "clean": True,
                        "lens_mm": cam_aud_reaction.data.lens})

    # --- CAM_speaker_cu_clean: clean Close-Up on speaker.
    # Camera placed in front of speaker at 1.0m, all audience hidden.
    cam_speaker_cu = make_camera(
        "CAM_speaker_cu_clean",
        location=(SPEAKER_X, SPEAKER_Y + 1.0, speaker_eye.z),
        target=(speaker_eye.x, speaker_eye.y, speaker_eye.z - 0.08),
        lens_mm=85.0, shot_type="CU",
        use_for=USE_FOR["cu_clean"],
        hide=audience_hide, clean=True,
    )
    cameras.append({"name": cam_speaker_cu.name, "type": "CU",
                    "use_for": list(USE_FOR["cu_clean"]),
                    "hide": list(audience_hide), "clean": True,
                    "lens_mm": cam_speaker_cu.data.lens})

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
