"""
standing_sets/judges_chambers.py
================================
Standing set builder for judges_chambers.
"""

from math import radians
from mathutils import Vector
import bpy

from asset_dsl import (
    AssetCollection,
    box, cylinder, cone, sphere, torus, plane,
    origin_empty,
)
from registry import register_set
from ._common import *


@register_set("judges_chambers")
def build_judges_chambers():
    """Judge's chambers — 5.5m × 6.5m × 3.0m. The PRIVATE office
    behind the public courtroom, the natural cinematic complement
    to courtroom_main. Where:
      - The judge prepares opinions, drafts rulings, reads files
      - Attorneys are summoned for off-the-record conversations
        ("counselors, in my chambers")
      - Plea deals are negotiated in confidence
      - The judge takes off the robe and is just a person
      - Sentencing is discussed before formal pronouncement
      - Witnesses meet the judge for protective conversations
      - The judge's authority shifts from institutional (the
        elevated bench in a courtroom of strangers) to personal
        (across a desk, looking someone in the eye)

    The cinematic contract: same authority figure as courtroom,
    vastly different power dynamic. The chambers is where the
    JUDGE BECOMES A HUMAN — and that transition is the dramatic
    purpose of the set.

    Layout (origin at floor center, long axis north-south, judge's
    desk at NORTH end facing south):
      - Executive desk centered N-S, 1.80×0.80×0.75m, with slight
        top overhang
      - Judge's high-back executive chair behind desk (same chair
        construction as courtroom but at FLOOR LEVEL — no platform;
        this is a private office, not a public stage)
      - 2 visitor chairs south of desk facing north (toward
        judge), the "summoned attorneys" position
      - 2 large bookshelves on NORTH wall flanking the judge's
        chair — the iconic "wall of legal volumes behind the
        imposing figure"
      - Window on EAST wall (centered, 1.50m wide, sill 0.85m)
        with daylight backdrop — the dignified afternoon light
      - Door on SOUTH wall offset west at x=-1.50 (entry from
        corridor or directly from courtroom)
      - JUDGE'S ROBE hanging on west wall — the iconic chambers
        prop, the literal symbol of authority that COMES OFF in
        private; renders as a black panel that NB2 paints as
        the robe
      - Desk lamp on desk top for the warmer atmospheric light
        that distinguishes chambers from courtroom

    Materials — chambers vocabulary distinct from courtroom:
      - Floor: CARPET_DARK (real chambers have CARPET, often
        dark green or red — softens the space, distinguishes
        from the courtroom's wood floor)
      - Walls: WALL_PAINT_OFF_WHITE
      - Desk + bookshelves + chair frames: WOOD_DARK
      - Bookshelf books: WOOD_MEDIUM (NB2 paints book spines,
        gold lettering, varied sizes)
      - Visitor chairs: WOOD_DARK frame + FABRIC_NEUTRAL seat
        (matches courtroom counsel chairs — visual continuity
        between the two sets)
      - Robe: PLASTIC_BLACK (immediate visual reading: "this is
        the robe"; NB2 paints fabric texture, judicial cut)
      - Lighting: 2 ceiling fluorescents (energy 250 — softer
        than courtroom's 400) + table lamp on desk +
        east-window daylight shaft

    Action zones (7) — chambers cinematic vocabulary:
      judge_at_desk_zone         — judge in chair behind desk,
                                   reading file, signing order,
                                   delivering verdict-in-private
      visitor_chair_W_zone       — west visitor chair (summoned
                                   attorney, plaintiff in plea
                                   talks, witness in protective
                                   conversation)
      visitor_chair_E_zone       — east visitor chair (opposing
                                   counsel, second attorney,
                                   second party)
      door_zone                  — at south door, "Come in" /
                                   "You wanted to see me"
      window_zone                — at east window, judge
                                   contemplating, looking out at
                                   the city, the moment of
                                   moral consideration
      bookshelf_zone             — at north bookshelf, consulting
                                   precedent, "let me check Smith
                                   v. Jones", the research beat
      standing_at_desk_zone      — attorney standing in front of
                                   desk, the confrontational
                                   position, "Your Honor, with
                                   all due respect..."

    Iconic shots this set is built for:
      - The summons: medium of attorney entering through door,
        judge at desk in deep background, the long approach
      - Across the desk: shot/reverse-shot between judge and
        attorney(s), the desk dominating mid-frame
      - Behind the bookshelf: low angle from behind judge's
        chair looking south, books visible on either side of
        judge's silhouette, attorneys small in foreground —
        the imposing-figure-of-authority composition
      - Window contemplation: profile shot, judge by window
        with afternoon light raking across face, decision
        weighing
      - Robe reveal: tight on the hanging robe on west wall,
        rack focus to judge in chair beyond — the iconic
        "judge as person, robe as institution" shot
      - The standing-at-desk plea: medium of attorney standing
        firm before desk, judge listening, high stakes
        compressed into the still composition
    """
    with AssetCollection("judges_chambers") as ac:
        ac.root = origin_empty()

        # === DIMENSIONS ===
        W = 5.5
        D = 6.5
        H = 3.0
        WALL_T = 0.10
        WALL_S = -D / 2     # -3.25
        WALL_N = +D / 2     # +3.25
        WALL_E = +W / 2     # +2.75
        WALL_W = -W / 2     # -2.75

        # Executive desk
        DESK_W_DIM       = 1.80
        DESK_D_DIM       = 0.80
        DESK_H_DIM       = 0.75
        DESK_TOP_T       = 0.04
        DESK_X           = 0.0
        DESK_Y           = +2.00    # north portion (desk back at y=+2.40,
                                     # leaving 0.85m for chair + clearance
                                     # before north wall at y=+3.25)
        DESK_TOP_Z       = DESK_H_DIM + DESK_TOP_T / 2

        # Judge's high-back chair (behind desk, no platform)
        JCHAIR_X         = 0.0
        JCHAIR_Y         = +2.90    # chair north edge at +3.15, 0.10m
                                     # clearance from north wall
        JCHAIR_W         = 0.55
        JCHAIR_D         = 0.50
        JCHAIR_BACK_H    = 0.80
        JCHAIR_SEAT_T    = 0.06
        JCHAIR_SEAT_TOP_Z = 0.45

        # Visitor chairs (south of desk, facing north)
        VCHAIR_W_X       = -0.55
        VCHAIR_E_X       = +0.55
        VCHAIR_Y         = +0.70    # leaves 0.475m gap to desk south face
                                     # for "standing at desk" position

        # Bookshelves on north wall (flanking judge's chair)
        BSHELF_W_X       = -1.85
        BSHELF_E_X       = +1.85
        BSHELF_Y         = WALL_N - 0.20    # 0.20m south of N wall

        # Door (south wall, offset west)
        DOOR_X           = -1.50
        DOOR_W           = 0.90
        DOOR_H           = 2.10

        # Window (east wall, centered)
        WIN_Y            = 0.0
        WIN_W            = 1.50
        WIN_SILL         = 0.85
        WIN_HEAD         = 2.30

        # Judge's robe (hanging on west wall)
        ROBE_X           = WALL_W + 0.07
        ROBE_Y           = +0.50
        ROBE_W_DIM       = 0.06
        ROBE_D_DIM       = 0.60    # in y direction (along wall)
        ROBE_H_DIM       = 1.40
        ROBE_Z_CENTER    = 0.95    # hangs from ~1.65 down to 0.25

        # Desk lamp position
        LAMP_X           = +0.65
        LAMP_Y           = +2.15    # 0.15m north of new desk center
        LAMP_BASE_Z      = DESK_H_DIM + DESK_TOP_T    # on desk top

        # === MATERIALS ===
        MAT_FLOOR        = "CARPET_DARK"
        MAT_WALL         = "WALL_PAINT_OFF_WHITE"
        MAT_CEILING      = "WALL_PAINT_OFF_WHITE"
        MAT_TRIM         = "STEEL_GREY_DARK"
        MAT_DOOR         = "WOOD_DARK"
        MAT_HANDLE       = "METAL_BRUSHED_STEEL"
        MAT_DESK         = "WOOD_DARK"
        MAT_BSHELF_FRAME = "WOOD_DARK"
        MAT_BOOKS        = "WOOD_MEDIUM"
        MAT_VCHAIR_F     = "WOOD_DARK"
        MAT_VCHAIR_S     = "FABRIC_NEUTRAL"
        MAT_JCHAIR       = "WOOD_DARK"
        MAT_JCHAIR_SEAT  = "FABRIC_NEUTRAL"
        MAT_ROBE         = "PLASTIC_BLACK"
        MAT_LAMP_BASE    = "METAL_BRUSHED_STEEL"
        MAT_LAMP_SHADE   = "EMISSIVE_WARM_PRACTICAL"

        # === FLOOR & CEILING ===
        plane("floor", (W, D), (0, 0, 0.001), material=MAT_FLOOR)
        plane("ceiling", (W, D), (0, 0, H), material=MAT_CEILING)

        # === SOUTH WALL (with door) ===
        d_half = DOOR_W / 2
        for label, (x0, x1) in [
            ('W', (WALL_W, DOOR_X - d_half)),
            ('E', (DOOR_X + d_half, WALL_E)),
        ]:
            seg_w = x1 - x0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_S_{label}", (seg_w, WALL_T, H),
                      ((x0 + x1) / 2, WALL_S - WALL_T / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="south", wall_normal=(0, +1, 0))
        # Lintel above door
        s_lintel_h = H - DOOR_H
        _wall_box("wall_S_door_lintel",
                  (DOOR_W, WALL_T, s_lintel_h),
                  (DOOR_X, WALL_S - WALL_T / 2,
                   DOOR_H + s_lintel_h / 2),
                  material=MAT_WALL,
                  wall_id="south", wall_normal=(0, +1, 0))

        # === NORTH WALL (solid; bookshelves stand against it) ===
        _wall_box("wall_N",
                  (W, WALL_T, H),
                  (0, WALL_N + WALL_T / 2, H / 2),
                  material=MAT_WALL,
                  wall_id="north", wall_normal=(0, -1, 0))

        # === WEST WALL (solid; robe hangs against it) ===
        _wall_box("wall_W",
                  (WALL_T, D, H),
                  (WALL_W - WALL_T / 2, 0, H / 2),
                  material=MAT_WALL,
                  wall_id="west", wall_normal=(+1, 0, 0))

        # === EAST WALL (with window) ===
        wh_half = WIN_W / 2
        for label, (y0, y1) in [
            ('S', (WALL_S, WIN_Y - wh_half)),
            ('N', (WIN_Y + wh_half, WALL_N)),
        ]:
            seg_w = y1 - y0
            if seg_w <= 0.001: continue
            _wall_box(f"wall_E_{label}", (WALL_T, seg_w, H),
                      (WALL_E + WALL_T / 2, (y0 + y1) / 2, H / 2),
                      material=MAT_WALL,
                      wall_id="east", wall_normal=(-1, 0, 0))
        # Below window (sill section)
        _wall_box("wall_E_below_win",
                  (WALL_T, WIN_W, WIN_SILL),
                  (WALL_E + WALL_T / 2, WIN_Y, WIN_SILL / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # Above window
        e_above_h = H - WIN_HEAD
        _wall_box("wall_E_above_win",
                  (WALL_T, WIN_W, e_above_h),
                  (WALL_E + WALL_T / 2, WIN_Y,
                   WIN_HEAD + e_above_h / 2),
                  material=MAT_WALL,
                  wall_id="east", wall_normal=(-1, 0, 0))
        # Daylight backdrop beyond window
        backdrop_x = WALL_E + WALL_T + 0.5
        box("win_E_backdrop",
            (0.02, WIN_W + 0.4, WIN_HEAD - WIN_SILL + 0.4),
            (backdrop_x, WIN_Y, (WIN_SILL + WIN_HEAD) / 2),
            material="EMISSIVE_DAYLIGHT_SKY")
        # Window sill (small ledge for displaying photos, books)
        box("win_E_sill",
            (0.08, WIN_W + 0.10, 0.04),
            (WALL_E - 0.04, WIN_Y, WIN_SILL - 0.02),
            material=MAT_TRIM)

        # === DOOR (closed, south wall) ===
        _interior_door_closed(
            "chambers_door",
            location=(DOOR_X, WALL_S, DOOR_H / 2),
            size_wh=(DOOR_W, DOOR_H),
            facing_deg=0,    # faces north (into room)
            mat_door=MAT_DOOR,
            mat_trim=MAT_TRIM,
            mat_knob=MAT_HANDLE,
            knob_side='R',
        )

        # === EXECUTIVE DESK ===
        # Desk body
        box("desk_body",
            (DESK_W_DIM, DESK_D_DIM, DESK_H_DIM),
            (DESK_X, DESK_Y, DESK_H_DIM / 2),
            material=MAT_DESK)
        # Desk top (slight overhang)
        box("desk_top",
            (DESK_W_DIM + 0.06, DESK_D_DIM + 0.06, DESK_TOP_T),
            (DESK_X, DESK_Y, DESK_H_DIM + DESK_TOP_T / 2),
            material=MAT_DESK)

        # === JUDGE'S HIGH-BACK CHAIR (behind desk) ===
        # Seat
        box("judge_chair_seat",
            (JCHAIR_W, JCHAIR_D, JCHAIR_SEAT_T),
            (JCHAIR_X, JCHAIR_Y, JCHAIR_SEAT_TOP_Z - JCHAIR_SEAT_T / 2),
            material=MAT_JCHAIR_SEAT)
        # Backrest (high back, north of seat — judge faces south)
        back_y_center = JCHAIR_Y + JCHAIR_D / 2 + 0.03
        box("judge_chair_back",
            (JCHAIR_W, 0.06, JCHAIR_BACK_H),
            (JCHAIR_X, back_y_center,
             JCHAIR_SEAT_TOP_Z + JCHAIR_BACK_H / 2),
            material=MAT_JCHAIR)
        # Backrest top frame (wood band)
        box("judge_chair_back_frame",
            (JCHAIR_W + 0.04, 0.08, 0.08),
            (JCHAIR_X, back_y_center,
             JCHAIR_SEAT_TOP_Z + JCHAIR_BACK_H + 0.04),
            material=MAT_JCHAIR)
        # Pedestal
        cylinder("judge_chair_pedestal",
                 0.05, 0.40,
                 (JCHAIR_X, JCHAIR_Y, 0.20),
                 segments=12,
                 material=MAT_TRIM)
        # Base
        cylinder("judge_chair_base",
                 0.30, 0.04,
                 (JCHAIR_X, JCHAIR_Y, 0.02),
                 segments=16,
                 material=MAT_TRIM)

        # === VISITOR CHAIRS (south of desk, facing north) ===
        for tag, vx in [('W', VCHAIR_W_X), ('E', VCHAIR_E_X)]:
            _dining_chair(
                f"visitor_chair_{tag}",
                seat_center_xy=(vx, VCHAIR_Y),
                facing_deg=0,    # facing north toward judge
                mat_frame=MAT_VCHAIR_F,
                mat_seat=MAT_VCHAIR_S,
            )

        # === BOOKSHELVES (north wall, flanking judge's chair) ===
        for tag, bx in [('W', BSHELF_W_X), ('E', BSHELF_E_X)]:
            _bookshelf(
                f"bookshelf_{tag}",
                location_xy=(bx, BSHELF_Y),
                facing_deg=180,    # faces south (open front into room)
                mat_frame=MAT_BSHELF_FRAME,
                mat_books=MAT_BOOKS,
                width=1.20,
                depth=0.40,
                height=1.80,
                n_shelves=4,
            )

        # === JUDGE'S ROBE (hanging on west wall) ===
        box("judge_robe",
            (ROBE_W_DIM, ROBE_D_DIM, ROBE_H_DIM),
            (ROBE_X, ROBE_Y, ROBE_Z_CENTER),
            material=MAT_ROBE)

        # === DESK LAMP ===
        _table_lamp(
            "desk_lamp",
            location=(LAMP_X, LAMP_Y, LAMP_BASE_Z),
            base_mat=MAT_LAMP_BASE,
            shade_mat=MAT_LAMP_SHADE,
        )

        # === CEILING LIGHTING (2 fluorescents, soft for chambers) ===
        for i, (fx, fy) in enumerate([
            (0, +2.50),    # over desk
            (0, -0.50),    # over visitor area / center room
        ]):
            _ceiling_fluorescent(
                f"fluor_{i}",
                location_xy=(fx, fy),
                ceiling_z=H,
                size_xy=(1.20, 0.30),
                light_energy=250,
            )

        # === DAYLIGHT SHAFT (from east window) ===
        spot_light(
            "win_E_shaft",
            energy=350,
            color=(1.0, 0.95, 0.85),
            location=(WALL_E + 1.5, WIN_Y, 1.8),
            target_location=(0, 0, 0.8),
            cone_deg=55.0, blend=0.5,
        )

        # === ACTION ZONES ===

        # judge_at_desk_zone — judge in chair behind desk
        action_zone(
            ac, "judge_at_desk_zone",
            (JCHAIR_X, JCHAIR_Y, JCHAIR_SEAT_TOP_Z),
            facing_deg=180,    # facing south (toward visitors)
            archetype_tags=[
                "single_seated", "judge_position",
                "behind_desk", "presiding_in_chambers",
                "reading_file", "signing_order",
                "delivering_private_ruling", "high_back_chair",
                "the_authority_in_private",
            ],
            valid_yaw_arc=[120, 240],
            footprint_radius=0.5,
        )

        # visitor_chair_W_zone — west visitor chair
        action_zone(
            ac, "visitor_chair_W_zone",
            (VCHAIR_W_X, VCHAIR_Y, 0.45),
            facing_deg=0,    # facing north (toward judge)
            archetype_tags=[
                "single_seated", "summoned_attorney",
                "across_desk_from_judge", "in_visitor_chair",
                "anxious_attorney", "stoic_lawyer",
                "in_plea_negotiation", "across_from_authority",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # visitor_chair_E_zone — east visitor chair
        action_zone(
            ac, "visitor_chair_E_zone",
            (VCHAIR_E_X, VCHAIR_Y, 0.45),
            facing_deg=0,
            archetype_tags=[
                "single_seated", "summoned_attorney",
                "across_desk_from_judge", "in_visitor_chair",
                "opposing_counsel", "co_counsel",
                "second_party_in_negotiation",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # door_zone — at south door
        action_zone(
            ac, "door_zone",
            (DOOR_X, WALL_S + 0.50, 0),
            facing_deg=0,    # facing north (into chambers)
            archetype_tags=[
                "doorway_threshold", "single_entry",
                "entering_chambers", "leaving_chambers",
                "summoned_attorney_arriving",
                "judge_clerk_announcing",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # window_zone — at east window, judge contemplating
        action_zone(
            ac, "window_zone",
            (+2.20, WIN_Y, 0),
            facing_deg=90,    # facing east (looking out)
            archetype_tags=[
                "single_close", "at_window",
                "looking_out_window", "contemplating",
                "judge_alone_thinking", "decision_weighing",
                "back_to_room",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # bookshelf_zone — at north bookshelves, consulting precedent
        # (positioned in front of east bookshelf, accessible to anyone
        # in the room)
        action_zone(
            ac, "bookshelf_zone",
            (BSHELF_E_X, BSHELF_Y - 0.50, 0),
            facing_deg=0,    # facing north (toward shelf)
            archetype_tags=[
                "single_close", "at_bookshelf",
                "consulting_law_book", "researching_precedent",
                "pulling_volume_from_shelf", "reading_standing",
                "reaching_for_book",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.4,
        )

        # standing_at_desk_zone — attorney standing in front of desk
        # (the confrontational position)
        action_zone(
            ac, "standing_at_desk_zone",
            (DESK_X, DESK_Y - DESK_D_DIM / 2 - 0.30, 0),
            facing_deg=0,    # facing north (toward judge)
            archetype_tags=[
                "single_close", "in_front_of_desk",
                "standing_before_judge", "the_confrontational_position",
                "Your_Honor_with_all_due_respect",
                "delivering_argument_in_chambers",
                "attorney_pleading_case",
            ],
            valid_yaw_arc=[0, 360],
            footprint_radius=0.30,
        )

        # === PROP ATTACHMENT SNAPS ===
        ac.snap("desk_top_C", (DESK_X, DESK_Y, DESK_TOP_Z + DESK_TOP_T / 2))
        ac.snap("desk_top_W", (DESK_X - 0.60, DESK_Y, DESK_TOP_Z + DESK_TOP_T / 2))
        ac.snap("desk_top_E", (DESK_X + 0.60, DESK_Y, DESK_TOP_Z + DESK_TOP_T / 2))
        ac.snap("desk_lamp_top", (LAMP_X, LAMP_Y, LAMP_BASE_Z + 0.55))
        ac.snap("judge_chair_seat", (JCHAIR_X, JCHAIR_Y, JCHAIR_SEAT_TOP_Z))
        ac.snap("visitor_W_seat", (VCHAIR_W_X, VCHAIR_Y, 0.45))
        ac.snap("visitor_E_seat", (VCHAIR_E_X, VCHAIR_Y, 0.45))
        ac.snap("bookshelf_W_face", (BSHELF_W_X, BSHELF_Y - 0.20, 1.00))
        ac.snap("bookshelf_E_face", (BSHELF_E_X, BSHELF_Y - 0.20, 1.00))
        ac.snap("robe_hook", (ROBE_X, ROBE_Y, 1.65))
        ac.snap("window_sill_C", (WALL_E - 0.04, WIN_Y, WIN_SILL))

        # === BACKGROUND ANCHOR CAMERAS ===
        ac.snap("anchor_cam_establishing", (0, -1.75, 1.6))
        ac.snap("anchor_target_establishing", (0, 2.0, 1.4) if 6.50 > 4.0 else (0, 0, 1.4))

        ac.snap("anchor_cam_wall_north", (0, -1.75, 1.5))
        ac.snap("anchor_target_wall_north", (0, 3.25, 1.5))

        ac.snap("anchor_cam_wall_south", (0, 1.75, 1.5))
        ac.snap("anchor_target_wall_south", (0, -3.25, 1.5))

        ac.snap("anchor_cam_wall_east", (-1.25, 0, 1.5))
        ac.snap("anchor_target_wall_east", (2.75, 0, 1.5))

        ac.snap("anchor_cam_wall_west", (1.25, 0, 1.5))
        ac.snap("anchor_target_wall_west", (-2.75, 0, 1.5))
