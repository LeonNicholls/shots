"""
asset_builders.py
=================

Library of asset-builder functions. Each function:
  - Takes no arguments (parametric assets are exposed via wrappers).
  - Builds geometry inside an `AssetCollection(asset_id)` block.
  - Defines snap points using `ac.snap(name, local_position)`.

Conventions per category:

  Furniture: origin at floor center. Snap points include `seat` (chairs),
  `surface` (tables, desks, counters), `pillow`/`foot` (beds), `back_rest`
  for shoulder anchors.

  Hand props: origin at bottom-center. Snap points: `grip` for one-handed
  grip; `top`/`bottom` for stackable items.

  Architectural: origin at the wall-side anchor. Snap points: `threshold`
  (doorway), `sill` (window), `top_step`/`bottom_step` (stairs).

  Vehicles: origin at ground center. Snap points: `door_driver`,
  `door_passenger`, `seat_driver`, `seat_passenger`, etc.

  Lighting: standing lamps/lights have floor origins like furniture;
  ceiling fixtures (pendant_anchor) use the ceiling-attachment point as
  origin and hang in negative z; wall-mounted fixtures use a floor-level
  wall-anchor origin like windows.

To add a new asset:
  1. Write `build_my_thing()` here.
  2. Add it to BUILDERS at the bottom.
  3. Run `props_library_builder.py`.
"""

import math
from math import radians, degrees
from mathutils import Vector
from asset_dsl import (
    AssetCollection,
    box, cylinder, cone, sphere, torus, plane, wedge,
    four_legs, five_spoke_base,
    origin_empty,
)
from registry import register_asset


# ===========================================================================
# FURNITURE
# ===========================================================================

@register_asset("dining_table")
def build_dining_table():
    """Rectangular dining table, seats 4–6. Snap points along all edges."""
    with AssetCollection("dining_table") as ac:
        ac.root = origin_empty()
        W, D, H = 1.6, 0.9, 0.75
        top_t = 0.05
        top = box("top", (W, D, top_t), (0, 0, H - top_t/2))
        four_legs("table", W, D, H - top_t, leg_section=0.06, inset=0.10)

        # Center of usable surface
        ac.snap("surface", (0, 0, H))
        # Seat-anchor points (where a chair would face inward) along each long edge
        ac.snap("seat_N1", (-0.4, +D/2 + 0.05, 0))
        ac.snap("seat_N2", (+0.4, +D/2 + 0.05, 0))
        ac.snap("seat_S1", (-0.4, -D/2 - 0.05, 0))
        ac.snap("seat_S2", (+0.4, -D/2 - 0.05, 0))
        # Heads of the table (short edges)
        ac.snap("seat_E", (+W/2 + 0.05, 0, 0))
        ac.snap("seat_W", (-W/2 - 0.05, 0, 0))
        # Corners (for "place napkin at corner" type props)
        for sx, sy, name in [(+1,+1,"NE"), (+1,-1,"SE"), (-1,+1,"NW"), (-1,-1,"SW")]:
            ac.snap(f"corner_{name}", (sx*(W/2-0.10), sy*(D/2-0.10), H))


@register_asset("square_table")
def build_square_table():
    """Square dining table, 1.2 x 1.2 m. Optimized for 4 characters."""
    with AssetCollection("square_table") as ac:
        W, D, H = 1.20, 1.20, 0.75
        top_t = 0.04
        ac.root = origin_empty()
        
        # Tabletop
        box("top", (W, D, top_t), (0, 0, H - top_t / 2))
        four_legs("table", W, D, H - top_t, leg_section=0.06, inset=0.10)

        # Snap points
        ac.snap("surface", (0, 0, H))
        ac.snap("seat_N1", (0,  D/2 + 0.10, 0))
        ac.snap("seat_S1", (0, -D/2 - 0.10, 0))
        ac.snap("seat_E",  ( W/2 + 0.10, 0, 0))
        ac.snap("seat_W",  (-W/2 - 0.10, 0, 0))
        
        ac.snap("corner_NE", ( W/2,  D/2, 0))
        ac.snap("corner_NW", (-W/2,  D/2, 0))
        ac.snap("corner_SE", ( W/2, -D/2, 0))
        ac.snap("corner_SW", (-W/2, -D/2, 0))

@register_asset("round_cafe_table")
def build_round_cafe_table():
    with AssetCollection("round_cafe_table") as ac:
        ac.root = origin_empty()
        R, H = 0.35, 0.75
        cylinder("top", R, 0.04, (0, 0, H - 0.02))
        cylinder("pedestal", 0.05, H - 0.04, (0, 0, (H - 0.04)/2))
        cylinder("base", 0.20, 0.03, (0, 0, 0.015))
        ac.snap("surface", (0, 0, H))
        # Two natural seat positions for an intimate two-shot.
        ac.snap("seat_A", (0, +R + 0.20, 0))
        ac.snap("seat_B", (0, -R - 0.20, 0))


@register_asset("desk")
def build_desk():
    with AssetCollection("desk") as ac:
        ac.root = origin_empty()
        W, D, H = 1.4, 0.7, 0.75
        top_t = 0.04
        box("top", (W, D, top_t), (0, 0, H - top_t/2))
        # Two pedestals (drawer columns) at one end, leaving a kneehole.
        ped_w, ped_d, ped_h = 0.42, D - 0.05, H - top_t
        box("pedestal_R", (ped_w, ped_d, ped_h),
            (W/2 - ped_w/2 - 0.02, 0, ped_h/2))
        # Single back panel at the other end (thin)
        box("back_panel", (0.03, ped_d, ped_h),
            (-W/2 + 0.015, 0, ped_h/2))
        ac.snap("surface", (0, 0, H))
        ac.snap("surface_left", (-W/3, 0, H))
        ac.snap("surface_right", (+W/3, 0, H))
        # User chair faces the desk from the long open side.
        ac.snap("seat_user", (0, -D/2 - 0.45, 0))
        # Visitor seat on the opposite side.
        ac.snap("seat_visitor", (0, +D/2 + 0.45, 0))


@register_asset("desk_executive")
def build_desk_executive():
    """Large prestige desk for an executive private office.
    1.80W × 0.90D × 0.78H. Dual full-depth pedestals (drawer
    columns) at sides, modesty panel on the visitor side blocking
    sight of the executive's legs. Open kneehole between pedestals
    on the executive side.

    Convention: executive sits at +Y of desk center (snap
    "seat_executive"), visitor stands at -Y (snap "seat_visitor").
    Modesty panel is on the -Y face. With this convention the desk
    can be placed in world without rotation: executive on +Y world
    side, visitor on -Y world side.
    """
    with AssetCollection("desk_executive") as ac:
        ac.root = origin_empty()
        W, D, H = 1.80, 0.90, 0.78
        top_t = 0.05
        # Top surface — slight overhang versus pedestals.
        box("top", (W, D, top_t), (0, 0, H - top_t/2))
        # Two pedestals, full depth, at sides. Leaves a kneehole
        # of width W - 2*ped_w - 2*0.04 = 0.82m between them.
        ped_w, ped_d, ped_h = 0.45, D - 0.05, H - top_t
        for sx in (-1, +1):
            box(f"pedestal_{'L' if sx<0 else 'R'}",
                (ped_w, ped_d, ped_h),
                (sx * (W/2 - ped_w/2 - 0.04), 0, ped_h/2))
        # Modesty panel on visitor side (-Y face). Inset 0.02m
        # from the front face so it isn't flush with the top edge.
        kneehole_w = W - 2 * ped_w - 2 * 0.04   # = 0.82
        panel_h = ped_h - 0.10                  # leave 5cm gap top/bot
        box("modesty_panel",
            (kneehole_w, 0.04, panel_h),
            (0, -D/2 + 0.04, 0.05 + panel_h/2))
        # Drawer outlines (visual only) on each pedestal's
        # executive-facing side (+Y). Two grooves per pedestal.
        for sx in (-1, +1):
            for i, z_frac in enumerate([0.30, 0.65]):
                box(f"drawer_line_{'L' if sx<0 else 'R'}_{i}",
                    (ped_w - 0.06, 0.012, 0.006),
                    (sx * (W/2 - ped_w/2 - 0.04),
                     +D/2 - 0.025,
                     ped_h * z_frac))
        ac.snap("surface_center", (0, 0, H))
        ac.snap("surface_front",  (0, -D/2, H))
        ac.snap("surface_back",   (0, +D/2, H))
        ac.snap("surface_left",   (-W/3, 0, H))
        ac.snap("surface_right",  (+W/3, 0, H))
        # Executive chair pivot (behind desk on +Y side).
        ac.snap("seat_executive", (0, +D/2 + 0.50, 0))
        # Visitor stand position (in front of desk on -Y side).
        ac.snap("seat_visitor",   (0, -D/2 - 0.55, 0))


@register_asset("dining_chair")
def build_dining_chair():
    with AssetCollection("dining_chair") as ac:
        ac.root = origin_empty()
        seat_z = 0.45
        box("seat", (0.45, 0.45, 0.05), (0, 0, seat_z - 0.025))
        box("backrest", (0.45, 0.04, 0.55),
            (0, -0.45/2 + 0.02, seat_z + 0.55/2))
        # Four legs
        for sx in (-1, +1):
            for sy in (-1, +1):
                box(f"leg_{'p' if sx>0 else 'n'}{'p' if sy>0 else 'n'}",
                    (0.04, 0.04, seat_z - 0.05),
                    (sx * 0.18, sy * 0.18, (seat_z - 0.05)/2))
        # Hip-pivot point for a seated character (a bit forward of geometric center).
        ac.snap("seat", (0, 0.05, seat_z))
        # Shoulder-anchor / "back rest" location.
        ac.snap("back_rest", (0, -0.20, seat_z + 0.40))


@register_asset("office_chair")
def build_office_chair():
    with AssetCollection("office_chair") as ac:
        ac.root = origin_empty()
        seat_z = 0.50  # height-adjustable; pick mid-range
        cylinder("seat_pad", 0.24, 0.06, (0, 0, seat_z - 0.03))
        five_spoke_base("base")
        # Backrest (taller than dining chair)
        box("backrest", (0.42, 0.05, 0.55),
            (0, -0.20, seat_z + 0.30))
        # Armrests
        for sx in (-1, +1):
            box(f"arm_{'L' if sx>0 else 'R'}",
                (0.05, 0.30, 0.04),
                (sx * 0.25, 0, seat_z + 0.18))
        ac.snap("seat", (0, 0.02, seat_z))
        ac.snap("back_rest", (0, -0.18, seat_z + 0.25))


@register_asset("armchair")
def build_armchair():
    with AssetCollection("armchair") as ac:
        ac.root = origin_empty()
        W, D = 0.85, 0.85
        seat_z = 0.42
        # Cushioned seat
        box("seat", (W - 0.20, D - 0.20, 0.20),
                   (0, 0, seat_z - 0.10))
        # Back
        box("backrest", (W, 0.18, 0.65),
            (0, -D/2 + 0.09, seat_z + 0.30))
        # Two armrests (left/right)
        for sx in (-1, +1):
            box(f"arm_{'L' if sx>0 else 'R'}",
                (0.18, D, 0.30),
                (sx * (W/2 - 0.09), 0, seat_z + 0.05))
        # Plinth / base
        box("base", (W, D, 0.10), (0, 0, 0.05))
        ac.snap("seat", (0, 0.05, seat_z))
        ac.snap("back_rest", (0, -D/2 + 0.20, seat_z + 0.35))


@register_asset("sofa_3seat")
def build_sofa_3seat():
    with AssetCollection("sofa_3seat") as ac:
        ac.root = origin_empty()
        W, D = 2.00, 0.90
        seat_z = 0.42
        # Seat slab
        box("seat", (W - 0.20, D - 0.20, 0.20),
                   (0, 0, seat_z - 0.10))
        # Back
        box("backrest", (W, 0.18, 0.55),
            (0, -D/2 + 0.09, seat_z + 0.25))
        # Arms
        for sx in (-1, +1):
            box(f"arm_{'L' if sx>0 else 'R'}",
                (0.18, D, 0.30),
                (sx * (W/2 - 0.09), 0, seat_z + 0.05))
        box("base", (W, D, 0.10), (0, 0, 0.05))
        # Three discrete seat anchors: left, center, right
        for x, label in [(-W/3, "L"), (0, "C"), (+W/3, "R")]:
            ac.snap(f"seat_{label}", (x, 0.05, seat_z))
            ac.snap(f"back_rest_{label}", (x, -D/2 + 0.20, seat_z + 0.30))


@register_asset("loveseat")
def build_loveseat():
    with AssetCollection("loveseat") as ac:
        ac.root = origin_empty()
        W, D = 1.50, 0.90
        seat_z = 0.42
        box("seat", (W - 0.20, D - 0.20, 0.20),
                   (0, 0, seat_z - 0.10))
        box("backrest", (W, 0.18, 0.55),
            (0, -D/2 + 0.09, seat_z + 0.25))
        for sx in (-1, +1):
            box(f"arm_{'L' if sx>0 else 'R'}",
                (0.18, D, 0.30),
                (sx * (W/2 - 0.09), 0, seat_z + 0.05))
        box("base", (W, D, 0.10), (0, 0, 0.05))
        ac.snap("seat_L", (-W/4, 0.05, seat_z))
        ac.snap("seat_R", (+W/4, 0.05, seat_z))


@register_asset("bar_stool")
def build_bar_stool():
    with AssetCollection("bar_stool") as ac:
        ac.root = origin_empty()
        seat_z = 0.75
        cylinder("seat", 0.18, 0.04, (0, 0, seat_z - 0.02))
        # Single central post
        cylinder("post", 0.04, seat_z - 0.04, (0, 0, (seat_z - 0.04)/2))
        # Foot ring
        torus("foot_ring", major=0.18, minor=0.015, location=(0, 0, 0.30))
        # Floor disk
        cylinder("base", 0.22, 0.03, (0, 0, 0.015))
        ac.snap("seat", (0, 0, seat_z))


@register_asset("bus_seat")
def build_bus_seat():
    """Single-occupant bus/train/coach seat. Cushion + tall backrest +
    pedestal base. Origin at floor level on the front edge of the
    cushion footprint; faces +Y by default (rider faces +Y when
    seated). Backrest is intentionally tall (top at z=1.30) — that's
    the visual signature of public-transport row seating, where
    seat backs constantly frame the foreground of every shot.

    Snaps:
        seat — hip-pivot point where a seated character's hip lands
        back_rest — shoulder-anchor (top of backrest)
    """
    with AssetCollection("bus_seat") as ac:
        ac.root = origin_empty()
        seat_z = 0.45
        # Cushion (the seat surface)
        box("cushion", (0.45, 0.50, 0.10),
            (0, 0, seat_z - 0.05))
        # Backrest — tall, at the back of the cushion
        box("backrest", (0.45, 0.05, 0.85),
            (0, -0.275, seat_z + 0.85/2))
        # Pedestal base (single block instead of separate legs)
        box("pedestal", (0.40, 0.40, seat_z - 0.10),
            (0, -0.05, (seat_z - 0.10) / 2))
        # Hip-pivot — slightly forward of geometric center, like
        # a real seated person's hip.
        ac.snap("seat", (0, 0.05, seat_z))
        # Backrest-top anchor
        ac.snap("back_rest", (0, -0.25, seat_z + 0.65))


@register_asset("bench")
def build_bench():
    with AssetCollection("bench") as ac:
        ac.root = origin_empty()
        W, D, H = 1.5, 0.40, 0.45
        box("seat", (W, D, 0.05), (0, 0, H - 0.025))
        for sx in (-1, +1):
            box(f"leg_{'p' if sx>0 else 'n'}",
                (0.05, D, H - 0.05),
                (sx * (W/2 - 0.10), 0, (H - 0.05)/2))
        # Three discrete seat positions
        for i, x in enumerate([-W/3, 0, +W/3]):
            ac.snap(f"seat_{i+1}", (x, 0, H))


@register_asset("bed_queen")
def build_bed_queen():
    with AssetCollection("bed_queen") as ac:
        ac.root = origin_empty()
        W, D = 1.60, 2.00
        frame_h = 0.30
        mattress_h = 0.25
        # Frame (open box)
        box("frame", (W + 0.10, D + 0.10, frame_h),
            (0, 0, frame_h/2))
        # Mattress
        box("mattress", (W, D, mattress_h),
                       (0, 0, frame_h + mattress_h/2))
        # Headboard
        box("headboard", (W + 0.10, 0.05, 0.80),
            (0, -D/2 - 0.05, 0.40))
        # Pillow placeholder (north end)
        box("pillow", (W * 0.8, 0.40, 0.10),
            (0, -D/2 + 0.30, frame_h + mattress_h + 0.05))
        ac.snap("pillow",       (0, -D/2 + 0.30, frame_h + mattress_h + 0.10))
        ac.snap("foot",         (0, +D/2 - 0.25, frame_h + mattress_h))
        ac.snap("center",       (0, 0, frame_h + mattress_h))
        # Bedside positions (where a person could sit on the edge)
        ac.snap("bedside_L", (-W/2 - 0.20, 0, 0.55))
        ac.snap("bedside_R", (+W/2 + 0.20, 0, 0.55))


@register_asset("coffee_table")
def build_coffee_table():
    with AssetCollection("coffee_table") as ac:
        ac.root = origin_empty()
        W, D, H = 1.0, 0.5, 0.45
        top_t = 0.04
        box("top", (W, D, top_t), (0, 0, H - top_t/2))
        four_legs("ct", W, D, H - top_t, leg_section=0.04, inset=0.06)
        ac.snap("surface", (0, 0, H))


@register_asset("nightstand")
def build_nightstand():
    with AssetCollection("nightstand") as ac:
        ac.root = origin_empty()
        W, D, H = 0.40, 0.40, 0.60
        box("body", (W, D, H), (0, 0, H/2))
        ac.snap("surface", (0, 0, H))


@register_asset("bookshelf")
def build_bookshelf():
    with AssetCollection("bookshelf") as ac:
        ac.root = origin_empty()
        W, D, H = 0.80, 0.30, 1.80
        shelf_t = 0.025
        side_t = 0.025
        # Sides
        for sx in (-1, +1):
            box(f"side_{'L' if sx<0 else 'R'}",
                (side_t, D, H),
                (sx * (W/2 - side_t/2), 0, H/2))
        # Back
        box("back", (W, 0.01, H), (0, -D/2 + 0.005, H/2))
        # Shelves: bottom, top, and 4 internal
        n_shelves = 6
        for i in range(n_shelves):
            z = (i / (n_shelves - 1)) * (H - shelf_t) + shelf_t/2
            box(f"shelf_{i}", (W - 2*side_t, D, shelf_t), (0, 0, z))
        for i in range(1, n_shelves - 1):
            z = (i / (n_shelves - 1)) * (H - shelf_t)
            ac.snap(f"shelf_{i}", (0, 0, z))


@register_asset("wardrobe")
def build_wardrobe():
    """Tall storage cabinet with two suggested doors. Distinct silhouette
    from a filing cabinet (wider, shallower, taller doors)."""
    with AssetCollection("wardrobe") as ac:
        ac.root = origin_empty()
        W, D, H = 1.0, 0.5, 1.7
        box("body", (W, D, H), (0, 0, H/2))
        # Two doors (visual suggestion, slightly proud of front face)
        door_t = 0.02
        for sx, label in [(-1, "L"), (+1, "R")]:
            box(f"door_{label}",
                (W/2 - 0.02, door_t, H - 0.10),
                (sx * (W/4 + 0.005), D/2 + door_t/2, H/2))
            # Knob suggestion
            sphere(f"knob_{label}", 0.015,
                   (sx * 0.04, D/2 + door_t + 0.015, H/2))
        ac.snap("top",   (0, 0, H))
        ac.snap("front", (0, +D/2 + 0.30, 0))


@register_asset("filing_cabinet")
def build_filing_cabinet():
    """Office filing cabinet — narrow, deep, with horizontal drawer faces."""
    with AssetCollection("filing_cabinet") as ac:
        ac.root = origin_empty()
        W, D, H = 0.4, 0.6, 1.3
        box("body", (W, D, H), (0, 0, H/2))
        # Drawer faces (4 horizontal divisions)
        n_drawers = 4
        drawer_h = (H - 0.04) / n_drawers
        for i in range(n_drawers):
            z = 0.02 + (i + 0.5) * drawer_h
            box(f"drawer_{i}", (W - 0.04, 0.02, drawer_h - 0.02),
                (0, D/2 + 0.01, z))
            # Pull-handle
            box(f"handle_{i}", (0.10, 0.02, 0.015),
                (0, D/2 + 0.025, z))
        ac.snap("top",   (0, 0, H))
        ac.snap("front", (0, +D/2 + 0.50, 0))


@register_asset("kitchen_counter")
def build_kitchen_counter():
    with AssetCollection("kitchen_counter") as ac:
        ac.root = origin_empty()
        W, D, H = 1.20, 0.65, 0.90
        box("body", (W, D, H), (0, 0, H/2))
        # Slight overhang on top
        box("top", (W + 0.04, D + 0.04, 0.04),
            (0, 0, H + 0.02))
        ac.snap("surface", (0, 0, H + 0.04))
        # Two stool positions on the working/eating side
        ac.snap("stool_L", (-W/4, +D/2 + 0.30, 0))
        ac.snap("stool_R", (+W/4, +D/2 + 0.30, 0))


# ===========================================================================
# ARCHITECTURAL
# ===========================================================================

@register_asset("doorway")
def build_doorway():
    with AssetCollection("doorway") as ac:
        ac.root = origin_empty()
        W, H = 0.90, 2.05
        frame_t = 0.04
        wall_t = 0.10
        # Jambs
        for sx in (-1, +1):
            box(f"jamb_{'L' if sx<0 else 'R'}",
                (frame_t, wall_t, H),
                (sx * (W/2 + frame_t/2), 0, H/2))
        # Header
        box("header", (W + 2*frame_t, wall_t, 0.20),
            (0, 0, H + 0.10))
        # Wall stub
        for sx in (-1, +1):
            box(f"wall_stub_{'L' if sx<0 else 'R'}",
                (0.30, wall_t, H + 0.20),
                (sx * (W/2 + frame_t + 0.15), 0, (H + 0.20)/2))
        ac.snap("threshold", (0, 0, 0))
        ac.snap("hinge_L",   (-W/2, 0, 0))
        ac.snap("hinge_R",   (+W/2, 0, 0))


@register_asset("door_leaf")
def build_door_leaf():
    with AssetCollection("door_leaf") as ac:
        ac.root = origin_empty()
        W, H, T = 0.86, 2.00, 0.04
        box("leaf", (W, T, H), (W/2, 0, H/2))
        sphere("knob", 0.025, (W - 0.08, T/2 + 0.025, H/2))
        ac.snap("hinge", (0, 0, 0))
        ac.snap("knob",  (W - 0.08, T/2, H/2))


@register_asset("window")
def build_window():
    with AssetCollection("window") as ac:
        ac.root = origin_empty()
        W, H = 1.20, 1.40
        sill_z = 1.00
        wall_t = 0.10
        box("header", (W, wall_t, 0.06), (0, 0, sill_z + H + 0.03))
        box("sill", (W + 0.10, wall_t + 0.04, 0.06), (0, 0, sill_z - 0.03))
        for sx in (-1, +1):
            box(f"stile_{'L' if sx<0 else 'R'}",
                (0.06, wall_t, H),
                (sx * (W/2 - 0.03), 0, sill_z + H/2))
        box("glass", (W - 0.12, 0.005, H - 0.12),
            (0, 0, sill_z + H/2))
        ac.snap("sill",   (0, 0, sill_z))
        ac.snap("center", (0, 0, sill_z + H/2))


@register_asset("staircase")
def build_staircase():
    with AssetCollection("staircase") as ac:
        ac.root = origin_empty()
        n_steps = 12
        rise = 0.18
        run = 0.28
        width = 1.10
        for i in range(n_steps):
            box(f"step_{i:02d}",
                (width, run, rise),
                (0, run/2 + i * run, rise/2 + i * rise))
        for sx in (-1, +1):
            box(f"stringer_{'L' if sx<0 else 'R'}",
                (0.04, n_steps * run, n_steps * rise),
                (sx * (width/2 - 0.02), n_steps * run / 2, n_steps * rise / 2))
        ac.snap("bottom_step", (0, 0, 0))
        ac.snap("top_step",    (0, n_steps * run, n_steps * rise))
        ac.snap("midpoint",    (0, n_steps * run / 2, n_steps * rise / 2))


@register_asset("railing")
def build_railing():
    """1-meter banister segment. Tile end-to-end via `start`/`end` snaps to
    build longer runs (along stairs, balconies, mezzanines)."""
    with AssetCollection("railing") as ac:
        ac.root = origin_empty()
        L, H = 1.0, 0.95
        # Top rail
        box("top_rail", (L, 0.05, 0.04), (0, 0, H - 0.02))
        # Bottom rail
        box("bottom_rail", (L, 0.05, 0.03), (0, 0, 0.10))
        # End posts (slightly thicker than balusters)
        for sx in (-1, +1):
            box(f"post_{'L' if sx<0 else 'R'}",
                (0.06, 0.06, H + 0.05),
                (sx * (L/2 - 0.03), 0, (H + 0.05)/2))
        # Three balusters between the posts (evenly spaced)
        for i, x in enumerate([-L/4, 0, +L/4]):
            box(f"baluster_{i}",
                (0.025, 0.025, H - 0.13),
                (x, 0, (H - 0.13)/2 + 0.13))
        ac.snap("start", (-L/2, 0, 0))
        ac.snap("end",   (+L/2, 0, 0))


@register_asset("wall_partial")
def build_wall_partial():
    """A 1-meter half-height interior wall segment. For kitchen pass-throughs,
    hospital partitions, half-walls. Tile end-to-end via `start`/`end`."""
    with AssetCollection("wall_partial") as ac:
        ac.root = origin_empty()
        L, T, H = 1.0, 0.10, 1.10  # half-height; full-height walls are scene shells
        box("body", (L, T, H), (0, 0, H/2))
        # Cap on top
        box("cap", (L + 0.02, T + 0.02, 0.03), (0, 0, H + 0.015))
        ac.snap("start", (-L/2, 0, 0))
        ac.snap("end",   (+L/2, 0, 0))
        ac.snap("top",   (0, 0, H + 0.03))


@register_asset("pillar")
def build_pillar():
    with AssetCollection("pillar") as ac:
        ac.root = origin_empty()
        H = 3.0
        cylinder("shaft", 0.15, H - 0.10, (0, 0, H/2))
        box("plinth",  (0.40, 0.40, 0.05), (0, 0, 0.025))
        box("capital", (0.40, 0.40, 0.05), (0, 0, H - 0.025))
        ac.snap("base", (0, 0, 0))


@register_asset("fireplace")
def build_fireplace():
    with AssetCollection("fireplace") as ac:
        ac.root = origin_empty()
        W, D, H = 1.40, 0.40, 1.20
        box("body", (W, D, H), (0, 0, H/2))
        box("firebox", (W * 0.6, D - 0.05, H * 0.6),
            (0, +D/2 - (D - 0.05)/2, H * 0.4))
        box("mantel", (W + 0.10, D + 0.10, 0.05),
            (0, 0, H + 0.025))
        ac.snap("mantel",  (0, 0, H + 0.05))
        ac.snap("hearth",  (0, D/2 + 0.10, 0))
        ac.snap("mantel_center", (0, 0, H + 0.05))


# ===========================================================================
# HAND PROPS
# ===========================================================================

def _grip_at(ac, location):
    ac.snap("grip", location)


@register_asset("drinking_glass")
def build_drinking_glass():
    with AssetCollection("drinking_glass") as ac:
        ac.root = origin_empty()
        R, H = 0.035, 0.10
        cylinder("body", R, H, (0, 0, H/2), material="GLASS_FROSTED_PROP")
        ac.snap("top",    (0, 0, H))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, H * 0.5))


@register_asset("wine_glass")
def build_wine_glass():
    with AssetCollection("wine_glass") as ac:
        ac.root = origin_empty()
        cylinder("foot", 0.040, 0.005, (0, 0, 0.0025), material="GLASS_FROSTED_PROP")
        cylinder("stem", 0.005, 0.10, (0, 0, 0.05), material="GLASS_FROSTED_PROP")
        cone("bowl", radius_bottom=0.005, radius_top=0.035, height=0.08,
             location=(0, 0, 0.14), material="GLASS_FROSTED_PROP")
        ac.snap("top",    (0, 0, 0.18))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.07))


@register_asset("coffee_mug")
def build_coffee_mug():
    with AssetCollection("coffee_mug") as ac:
        ac.root = origin_empty()
        R, H = 0.04, 0.10
        cylinder("body", R, H, (0, 0, H/2), material="CERAMIC_WHITE")
        torus("handle", major=0.035, minor=0.005,
              location=(R + 0.025, 0, H/2),
              rotation=(0, 90, 0), material="CERAMIC_WHITE")
        ac.snap("top",    (0, 0, H))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (R + 0.025, 0, H/2))


@register_asset("bottle")
def build_bottle():
    with AssetCollection("bottle") as ac:
        ac.root = origin_empty()
        cylinder("body",     0.0375, 0.20, (0, 0, 0.10), material="BOTTLE_DARK_GREEN")
        cone("shoulder", radius_bottom=0.0375, radius_top=0.012, height=0.05,
             location=(0, 0, 0.225), material="BOTTLE_DARK_GREEN")
        cylinder("neck",     0.012, 0.06, (0, 0, 0.28), material="BOTTLE_DARK_GREEN")
        cylinder("cap",      0.014, 0.02, (0, 0, 0.32), material="METAL_SILVER")
        ac.snap("top",    (0, 0, 0.33))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.10))


@register_asset("plate")
def build_plate():
    with AssetCollection("plate") as ac:
        ac.root = origin_empty()
        cylinder("body", 0.125, 0.012, (0, 0, 0.006), material="CERAMIC_WHITE")
        ac.snap("top", (0, 0, 0.012))


@register_asset("cake")
def build_cake():
    with AssetCollection("cake") as ac:
        ac.root = origin_empty()
        cylinder("body", 0.08, 0.05, (0, 0, 0.025), material="CAKE_RED_VELVET")
        ac.snap("top",    (0, 0, 0.05))
        ac.snap("bottom", (0, 0, 0))

@register_asset("red_velvet_cake")
def build_red_velvet_cake():
    """Slice of red velvet cake without plate (to avoid duplicate plate overlapping).
    Origin at bottom-center of the cake slice."""
    with AssetCollection("red_velvet_cake") as ac:
        ac.root = origin_empty()
        # Cake slice — triangular wedge
        # We want the back of the cake to face out (+y) and the point towards the center (-y).
        # We'll rotate it 180 degrees so it faces inward like in the picture.
        wedge("sponge", 0.08, 0.10, 0.06, 
              (0, 0, 0.03), 
              rotation=(0, 0, 180), material="CAKE_RED_VELVET")
        # Frosting layer on top
        wedge("frosting", 0.082, 0.102, 0.008, 
              (0, 0, 0.06 + 0.004), 
              rotation=(0, 0, 180), material="FROSTING_WHITE")
        # Optional: back frosting (a thin box on the back face of the wedge)
        box("back_frosting", (0.082, 0.008, 0.068), 
            (0, 0.05 + 0.004, 0.034), material="FROSTING_WHITE")
        
        ac.snap("top",    (0, 0, 0.068))
        ac.snap("bottom", (0, 0, 0))

@register_asset("book")
def build_book():
    with AssetCollection("book") as ac:
        ac.root = origin_empty()
        box("body", (0.15, 0.22, 0.03), (0, 0, 0.015), material="LEATHER_BROWN")
        ac.snap("top",    (0, 0, 0.03))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.015))


@register_asset("newspaper")
def build_newspaper():
    """Folded newspaper, lies flat. The fold is suggested by a slim ridge
    along one short edge, not as a separate piece."""
    with AssetCollection("newspaper") as ac:
        ac.root = origin_empty()
        box("body", (0.30, 0.40, 0.012), (0, 0, 0.006), material="PAPER_WHITE")
        # Subtle fold ridge along the spine (short edge)
        box("fold", (0.30, 0.02, 0.018),
            (0, -0.20 + 0.01, 0.009), material="PAPER_WHITE")
        ac.snap("top",    (0, 0, 0.018))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.012))


@register_asset("letter_envelope")
def build_letter_envelope():
    with AssetCollection("letter_envelope") as ac:
        ac.root = origin_empty()
        box("body", (0.16, 0.11, 0.005), (0, 0, 0.0025), material="PAPER_WHITE")
        ac.snap("top",    (0, 0, 0.005))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.0025))


@register_asset("document_stack")
def build_document_stack():
    """Loose stack of A4 papers — 0.21 × 0.297 m, ~20 sheets thick."""
    with AssetCollection("document_stack") as ac:
        ac.root = origin_empty()
        box("body", (0.21, 0.297, 0.02), (0, 0, 0.01), material="PAPER_WHITE")
        ac.snap("top",    (0, 0, 0.02))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.01))


@register_asset("phone_mobile")
def build_phone_mobile():
    with AssetCollection("phone_mobile") as ac:
        ac.root = origin_empty()
        box("body", (0.07, 0.15, 0.01), (0, 0, 0.005), material="PLASTIC_BLACK")
        ac.snap("top",    (0, 0, 0.01))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.005))


@register_asset("phone_landline")
def build_phone_landline():
    """Period-drama desk phone: rectangular base, handset resting flat on top.
    Origin at floor-base of the unit (the desk surface it sits on)."""
    with AssetCollection("phone_landline") as ac:
        ac.root = origin_empty()
        # Base
        box("base", (0.20, 0.22, 0.06), (0, 0, 0.03), material="PLASTIC_BLACK")
        # Cradle dish (slight indent suggested by a smaller box on top)
        box("cradle", (0.18, 0.20, 0.015), (0, 0, 0.06 + 0.0075), material="PLASTIC_BLACK")
        # Handset (lies horizontally across the cradle, ear- and mouth-pieces
        # suggested by slight bulges at each end)
        box("handset_body", (0.20, 0.05, 0.04),
            (0, 0, 0.06 + 0.015 + 0.02), material="PLASTIC_BLACK")
        for sx in (-1, +1):
            box(f"handset_end_{'L' if sx<0 else 'R'}",
                (0.05, 0.06, 0.05),
                (sx * 0.085, 0, 0.06 + 0.015 + 0.025), material="PLASTIC_BLACK")
        # Dial / keypad face on the angled front of the base
        box("dial", (0.10, 0.02, 0.04),
            (0, +0.10, 0.04), material="PLASTIC_BLACK")
        ac.snap("top",    (0, 0, 0.12))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.10))


@register_asset("laptop")
def build_laptop():
    with AssetCollection("laptop") as ac:
        ac.root = origin_empty()
        base = box("base", (0.32, 0.22, 0.015),
                   (0, -0.11, 0.0075), material="METAL_BRUSHED_STEEL")
        box("lid", (0.32, 0.22, 0.010),
            (0, -0.11, 0.005),
            rotation=(70, 0, 0), material="METAL_BRUSHED_STEEL")
        ac.snap("hinge",   (0, 0, 0.015))
        ac.snap("keyboard", (0, -0.11, 0.020))
        ac.snap("screen_center", (0, -0.07, 0.20))


@register_asset("camera_slr")
def build_camera_slr():
    """SLR camera: rectangular body, cylindrical lens sticking out front,
    pentaprism bump on top. Sits on its base."""
    with AssetCollection("camera_slr") as ac:
        ac.root = origin_empty()
        body_w, body_d, body_h = 0.14, 0.05, 0.10
        box("body", (body_w, body_d, body_h), (0, 0, body_h/2), material="PLASTIC_BLACK")
        # Lens — cylinder pointing in +y (rotation around x lays the cylinder
        # so its axis runs forward).
        cylinder("lens", 0.04, 0.10,
                 (0, body_d/2 + 0.05, body_h/2),
                 rotation=(90, 0, 0), material="PLASTIC_BLACK")
        # Pentaprism viewfinder bump
        box("prism", (0.04, 0.04, 0.025),
            (0, -0.005, body_h + 0.0125), material="PLASTIC_BLACK")
        # Shutter button (small bump top-right)
        cylinder("shutter", 0.008, 0.005,
                 (body_w/2 - 0.02, 0, body_h + 0.0025), material="METAL_SILVER")
        ac.snap("top",    (0, 0, body_h + 0.025))
        ac.snap("bottom", (0, 0, 0))
        # Two-handed grip points: right hand on body grip, left supports lens.
        _grip_at(ac, (body_w/2 - 0.015, 0, body_h/2))
        ac.snap("grip_lens", (0, body_d/2 + 0.05, body_h/2))


@register_asset("handgun")
def build_handgun():
    with AssetCollection("handgun") as ac:
        ac.root = origin_empty()
        box("slide",  (0.18, 0.03, 0.04), (0, 0, 0.03), material="STEEL_GREY_DARK")
        box("grip",   (0.04, 0.03, 0.12),
            (-0.06, 0, -0.045), rotation=(0, -10, 0), material="PLASTIC_BLACK")
        box("guard",  (0.04, 0.025, 0.025),
            (-0.03, 0, -0.005), material="STEEL_GREY_DARK")
        _grip_at(ac, (-0.06, 0, 0.0))
        ac.snap("muzzle", (0.09, 0, 0.03))


@register_asset("knife_kitchen")
def build_knife_kitchen():
    """Lays flat on the cutting board: handle along -x, blade along +x.
    Origin at the bolster (where handle meets blade)."""
    with AssetCollection("knife_kitchen") as ac:
        ac.root = origin_empty()
        # Handle (handle length along -x)
        box("handle", (0.11, 0.025, 0.025), (-0.055, 0, 0.0125), material="LEATHER_BROWN")
        # Bolster
        box("bolster", (0.015, 0.030, 0.030), (-0.0075, 0, 0.015), material="METAL_SILVER")
        # Blade — flat tapered rectangle (we use a plain box for the silhouette)
        box("blade", (0.18, 0.04, 0.003), (0.09, 0, 0.013), material="STEEL_BLADE")
        # Tip suggestion (tiny triangular bias not modeled; box is enough)
        ac.snap("tip",    (0.18, 0, 0.013))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (-0.05, 0, 0.0125))


@register_asset("briefcase")
def build_briefcase():
    """Closed leather briefcase, standing flat. Handle on top."""
    with AssetCollection("briefcase") as ac:
        ac.root = origin_empty()
        W, D, H = 0.45, 0.10, 0.32
        box("body", (W, D, H), (0, 0, H/2), material="LEATHER_BLACK")
        # Handle: rounded loop suggested by a flat box arched over the top
        box("handle_top",  (0.18, 0.015, 0.015), (0, 0, H + 0.06), material="LEATHER_BLACK")
        for sx in (-1, +1):
            box(f"handle_post_{'L' if sx<0 else 'R'}",
                (0.015, 0.015, 0.07),
                (sx * 0.085, 0, H + 0.025), material="LEATHER_BLACK")
        # Latches (suggest with two small bumps near the top edge front)
        for sx in (-1, +1):
            box(f"latch_{'L' if sx<0 else 'R'}",
                (0.04, 0.015, 0.02),
                (sx * 0.15, D/2 + 0.0075, H - 0.04), material="METAL_GOLD")
        ac.snap("top",    (0, 0, H + 0.07))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, H + 0.06))


@register_asset("handbag")
def build_handbag():
    """Smaller closed handbag for handheld scenes. Strap suggested as a
    thin torus rising over the body."""
    with AssetCollection("handbag") as ac:
        ac.root = origin_empty()
        W, D, H = 0.30, 0.12, 0.22
        box("body", (W, D, H), (0, 0, H/2), material="LEATHER_BLACK")
        # Strap arc (vertical loop above body)
        torus("strap", major=0.10, minor=0.008,
              location=(0, 0, H + 0.10),
              rotation=(0, 90, 0), material="LEATHER_BLACK")
        # Clasp / buckle on front
        box("clasp", (0.04, 0.02, 0.03), (0, D/2 + 0.01, H - 0.04), material="METAL_GOLD")
        ac.snap("top",    (0, 0, H + 0.20))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, H + 0.10))


@register_asset("backpack")
def build_backpack():
    """Standing backpack, slightly rounded suggestion. Two shoulder straps
    visible on the back side."""
    with AssetCollection("backpack") as ac:
        ac.root = origin_empty()
        W, D, H = 0.32, 0.18, 0.45
        box("body", (W, D, H), (0, 0, H/2), material="CANVAS_TAN")
        # Top loop handle
        torus("top_loop", major=0.04, minor=0.005,
              location=(0, 0, H + 0.02),
              rotation=(90, 0, 0), material="CANVAS_TAN")
        # Two shoulder straps on the back (-y side)
        for sx in (-1, +1):
            box(f"strap_{'L' if sx<0 else 'R'}",
                (0.04, 0.02, H * 0.7),
                (sx * 0.10, -D/2 - 0.01, H/2 + 0.02), material="CANVAS_TAN")
        # Front pocket
        box("pocket", (W - 0.08, 0.04, 0.18),
            (0, +D/2 + 0.02, 0.15), material="CANVAS_TAN")
        ac.snap("top",    (0, 0, H + 0.04))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, H + 0.02))


@register_asset("cigarette")
def build_cigarette():
    """Cigarette laying flat (length along x). Filter end suggested at -x."""
    with AssetCollection("cigarette") as ac:
        ac.root = origin_empty()
        cylinder("body", 0.004, 0.07, (0.005, 0, 0.004),
                 rotation=(0, 90, 0), material="PAPER_WHITE")
        # Filter (slightly thicker, on -x side)
        cylinder("filter", 0.0045, 0.020, (-0.035, 0, 0.0045),
                 rotation=(0, 90, 0), material="PAPER_MANILA")
        ac.snap("tip",    (+0.040, 0, 0.004))
        ac.snap("filter_end", (-0.045, 0, 0.0045))
        _grip_at(ac, (-0.025, 0, 0.0045))


@register_asset("lighter")
def build_lighter():
    """Disposable lighter, standing upright. Hood at top hides the wheel."""
    with AssetCollection("lighter") as ac:
        ac.root = origin_empty()
        body_h = 0.07
        box("body", (0.025, 0.015, body_h), (0, 0, body_h/2), material="PLASTIC_BLACK")
        # Hood (smaller, sits on top)
        box("hood", (0.020, 0.012, 0.012), (0, 0, body_h + 0.006), material="PLASTIC_BLACK")
        # Striker wheel suggestion
        cylinder("wheel", 0.005, 0.012,
                 (0, 0, body_h + 0.006),
                 rotation=(0, 90, 0), material="METAL_SILVER")
        ac.snap("top",    (0, 0, body_h + 0.012))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, body_h/2))


@register_asset("pen")
def build_pen():
    """Pen lying flat, length along x."""
    with AssetCollection("pen") as ac:
        ac.root = origin_empty()
        cylinder("barrel", 0.005, 0.13, (0, 0, 0.005),
                 rotation=(0, 90, 0), material="PLASTIC_BLACK")
        # Cap (slightly thicker, on +x end)
        cylinder("cap", 0.006, 0.04, (+0.055, 0, 0.005),
                 rotation=(0, 90, 0), material="PLASTIC_BLACK")
        # Clip on cap
        box("clip", (0.025, 0.003, 0.012),
            (+0.060, 0, 0.012), material="METAL_GOLD")
        ac.snap("tip",    (-0.065, 0, 0.005))
        ac.snap("top",    (+0.075, 0, 0.005))
        _grip_at(ac, (-0.04, 0, 0.005))


@register_asset("notepad")
def build_notepad():
    """Spiral-bound notepad, lies flat. Spiral coil suggested as a thin
    cylindrical bar along the top edge."""
    with AssetCollection("notepad") as ac:
        ac.root = origin_empty()
        box("body", (0.13, 0.20, 0.012), (0, 0, 0.006), material="PAPER_WHITE")
        # Spiral binding along the top short edge
        cylinder("spiral", 0.008, 0.13,
                 (0, +0.10 - 0.005, 0.014),
                 rotation=(0, 90, 0), material="METAL_SILVER")
        ac.snap("top",    (0, 0, 0.020))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.012))


@register_asset("keys_on_ring")
def build_keys_on_ring():
    with AssetCollection("keys_on_ring") as ac:
        ac.root = origin_empty()
        torus("ring", major=0.020, minor=0.002, location=(0, 0, 0.002), material="METAL_SILVER")
        box("key_1", (0.005, 0.025, 0.045), (0.012, 0, -0.020), material="METAL_SILVER")
        box("key_2", (0.005, 0.025, 0.040), (-0.012, 0.005, -0.018), material="METAL_SILVER")
        _grip_at(ac, (0, 0, 0.0))
        ac.snap("top", (0, 0, 0.005))


@register_asset("framed_photo")
def build_framed_photo():
    with AssetCollection("framed_photo") as ac:
        ac.root = origin_empty()
        W, H, T = 0.18, 0.13, 0.02
        box("body", (W, T, H), (0, 0, H/2), material="WOOD_MEDIUM")
        box("stand", (0.04, 0.04, 0.08),
            (0, T/2 + 0.02, 0.04), rotation=(15, 0, 0), material="WOOD_MEDIUM")
        ac.snap("bottom", (0, 0, 0))
        ac.snap("center", (0, 0, H/2))


@register_asset("suitcase_wheeled")
def build_suitcase_wheeled():
    """Wheeled travel suitcase with the telescoping handle extended.
    Wheels at base, handle reaches grip-height for a standing character."""
    with AssetCollection("suitcase_wheeled") as ac:
        ac.root = origin_empty()
        W, D, H = 0.45, 0.25, 0.65
        wheel_R = 0.04
        body_z0 = 2 * wheel_R
        # Body
        box("body", (W, D, H), (0, 0, body_z0 + H/2), material="PLASTIC_BLACK")
        # Two wheels on the bottom (long axis along x — laid down, like a roller bag)
        for sx in (-1, +1):
            cylinder(f"wheel_{'L' if sx<0 else 'R'}", wheel_R, 0.03,
                     (sx * (W/2 - 0.04), 0, wheel_R),
                     rotation=(90, 0, 0), material="RUBBER_BLACK")
        # Telescoping handle (extended)
        handle_top = body_z0 + H + 0.45
        for sx in (-1, +1):
            box(f"handle_post_{'L' if sx<0 else 'R'}",
                (0.02, 0.02, 0.45),
                (sx * 0.15, 0, body_z0 + H + 0.225), material="METAL_BRUSHED_STEEL")
        box("handle_grip", (0.34, 0.03, 0.025),
            (0, 0, handle_top + 0.0125), material="RUBBER_BLACK")
        # Carry handle on top of body (for lifting)
        box("carry_handle", (0.12, 0.03, 0.02),
            (0, +D/2 + 0.015, body_z0 + H - 0.05), material="RUBBER_BLACK")
        ac.snap("top",    (0, 0, handle_top + 0.025))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, handle_top + 0.0125))


# ===========================================================================
# VEHICLES
# ===========================================================================

@register_asset("sedan")
def build_sedan():
    with AssetCollection("sedan") as ac:
        ac.root = origin_empty()
        L, W, H_low, H_high = 4.7, 1.8, 1.0, 0.45
        box("chassis", (L, W, H_low), (0, 0, H_low/2 + 0.2))
        for sx in (-1, +1):
            for sy_label, sy in [("front", +1), ("rear", -1)]:
                cylinder(f"wheel_{sy_label}_{'L' if sx>0 else 'R'}",
                         0.32, 0.20,
                         (sy * (L/2 - 0.85), sx * (W/2 - 0.05), 0.32),
                         rotation=(0, 90, 0))
        box("cabin", (L * 0.55, W - 0.15, H_high),
            (0, 0, H_low + 0.2 + H_high/2))
        ac.snap("door_driver",     (-W/2, +0.4, 0.5))
        ac.snap("door_passenger",  (+W/2, +0.4, 0.5))
        ac.snap("seat_driver",     (-0.4, +0.4, 0.5))
        ac.snap("seat_passenger",  (+0.4, +0.4, 0.5))


@register_asset("suv_van")
def build_suv_van():
    """Larger and taller than the sedan — distinct silhouette for family
    scenes. Same wheel-rotation convention as the sedan."""
    with AssetCollection("suv_van") as ac:
        ac.root = origin_empty()
        L, W, H_low, H_high = 5.0, 2.0, 1.30, 0.55
        # Slightly higher ground clearance: chassis sits at 0.25 above ground.
        box("chassis", (L, W, H_low), (0, 0, 0.25 + H_low/2))
        for sx in (-1, +1):
            for sy_label, sy in [("front", +1), ("rear", -1)]:
                cylinder(f"wheel_{sy_label}_{'L' if sx>0 else 'R'}",
                         0.36, 0.22,
                         (sy * (L/2 - 0.95), sx * (W/2 - 0.05), 0.36),
                         rotation=(0, 90, 0))
        # Boxier, taller cabin runs more of the length
        box("cabin", (L * 0.62, W - 0.15, H_high),
            (0, 0, 0.25 + H_low + H_high/2))
        ac.snap("door_driver",     (-W/2, +0.5, 0.6))
        ac.snap("door_passenger",  (+W/2, +0.5, 0.6))
        ac.snap("door_rear_L",     (-W/2, -1.0, 0.6))
        ac.snap("door_rear_R",     (+W/2, -1.0, 0.6))
        ac.snap("seat_driver",     (-0.45, +0.5, 0.7))
        ac.snap("seat_passenger",  (+0.45, +0.5, 0.7))


@register_asset("bicycle")
def build_bicycle():
    """Low-poly bicycle silhouette. Length along x, wheels at front (+x)
    and rear (-x). Following the sedan wheel-rotation convention."""
    with AssetCollection("bicycle") as ac:
        ac.root = origin_empty()
        wheel_R = 0.34
        wheelbase = 1.05
        # Wheels
        cylinder("wheel_front", wheel_R, 0.04,
                 (+wheelbase/2, 0, wheel_R),
                 rotation=(0, 90, 0))
        cylinder("wheel_rear",  wheel_R, 0.04,
                 (-wheelbase/2, 0, wheel_R),
                 rotation=(0, 90, 0))
        # Frame: top tube, seat tube, down tube, fork (all simple boxes)
        box("frame_top",  (0.55, 0.04, 0.04), (0, 0, 0.85))
        box("frame_seat", (0.04, 0.04, 0.55), (-0.20, 0, 0.55))
        # Down tube angles from headtube down to bottom-bracket area
        box("frame_down", (0.65, 0.04, 0.04),
            (0.10, 0, 0.55), rotation=(0, 30, 0))
        # Front fork (vertical from headtube down to front wheel)
        box("fork", (0.04, 0.04, 0.55),
            (+wheelbase/2, 0, 0.55))
        # Handlebars (cylinder lying along y across the headtube)
        cylinder("handlebar", 0.012, 0.50,
                 (+wheelbase/2, 0, 0.95),
                 rotation=(90, 0, 0))
        # Seat (saddle)
        box("seat", (0.20, 0.10, 0.04), (-0.20, 0, 1.00))
        # Pedals (simplified as a box; one each side)
        for sx in (-1, +1):
            box(f"pedal_{'L' if sx<0 else 'R'}",
                (0.08, 0.04, 0.02),
                (0, sx * 0.10, 0.15))
        ac.snap("seat",       (-0.20, 0, 1.04))
        ac.snap("handlebars", (+wheelbase/2, 0, 0.95))
        ac.snap("base",       (0, 0, 0))


@register_asset("car_interior_front")
def build_car_interior_front():
    with AssetCollection("car_interior_front") as ac:
        ac.root = origin_empty()
        floor = box("floor", (1.6, 1.2, 0.02), (0, 0, 0.01))
        box("dashboard", (1.6, 0.30, 0.20),
            (0, +0.6, 0.55))
        for sx, label in [(-0.40, "driver"), (+0.40, "passenger")]:
            box(f"seat_{label}_base", (0.50, 0.50, 0.08),
                (sx, -0.10, 0.45))
            box(f"seat_{label}_back", (0.50, 0.10, 0.65),
                (sx, -0.30, 0.78))
        torus("steering_wheel", major=0.18, minor=0.012,
              location=(-0.40, +0.42, 0.70),
              rotation=(70, 0, 0))
        box("windshield_frame", (1.6, 0.02, 0.65),
            (0, +0.78, 1.05), rotation=(60, 0, 0))
        ac.snap("seat_driver",    (-0.40, -0.10, 0.55))
        ac.snap("seat_passenger", (+0.40, -0.10, 0.55))


# ===========================================================================
# OUTDOOR
# ===========================================================================

@register_asset("streetlamp")
def build_streetlamp():
    with AssetCollection("streetlamp") as ac:
        ac.root = origin_empty()
        H = 4.5
        cylinder("base",  0.15, 0.10, (0, 0, 0.05))
        cylinder("post", 0.05, H, (0, 0, H/2))
        box("head", (0.30, 0.20, 0.20), (0, 0, H + 0.10))
        ac.snap("light_source", (0, 0, H + 0.10))


@register_asset("trash_can")
def build_trash_can():
    """Public street-corner trash can — tall cylinder with a rim/lid."""
    with AssetCollection("trash_can") as ac:
        ac.root = origin_empty()
        R, H = 0.25, 1.00
        cylinder("body", R, H, (0, 0, H/2))
        # Lid disk overhanging the rim slightly
        cylinder("lid", R + 0.02, 0.04, (0, 0, H + 0.02))
        ac.snap("top",  (0, 0, H + 0.04))
        ac.snap("base", (0, 0, 0))


@register_asset("tree_deciduous")
def build_tree_deciduous():
    with AssetCollection("tree_deciduous") as ac:
        ac.root = origin_empty()
        H_trunk = 1.5
        cylinder("trunk", 0.15, H_trunk, (0, 0, H_trunk/2))
        sphere("canopy", 1.4, (0, 0, H_trunk + 1.0))
        ac.snap("base", (0, 0, 0))


@register_asset("tree_evergreen")
def build_tree_evergreen():
    """Conifer silhouette — short trunk with a tall conical canopy."""
    with AssetCollection("tree_evergreen") as ac:
        ac.root = origin_empty()
        H_trunk = 0.6
        cylinder("trunk", 0.12, H_trunk, (0, 0, H_trunk/2))
        cone("canopy", radius_bottom=1.0, radius_top=0.05, height=4.0,
             location=(0, 0, H_trunk + 2.0))
        ac.snap("base", (0, 0, 0))


@register_asset("bush")
def build_bush():
    """A 1m round shrub — a sphere flattened to floor contact."""
    with AssetCollection("bush") as ac:
        ac.root = origin_empty()
        sphere("body", 0.5, (0, 0, 0.5))
        ac.snap("top",  (0, 0, 1.0))
        ac.snap("base", (0, 0, 0))


@register_asset("mailbox")
def build_mailbox():
    """US-style mailbox on a post — rectangular hood, side flag."""
    with AssetCollection("mailbox") as ac:
        ac.root = origin_empty()
        post_h = 1.00
        # Post
        box("post", (0.06, 0.06, post_h), (0, 0, post_h/2))
        # Mounting plate
        box("plate", (0.30, 0.16, 0.02), (0, 0, post_h + 0.01))
        # Mailbox body
        box("body", (0.50, 0.18, 0.16),
            (0, 0, post_h + 0.10))
        # Front door (suggest with thin face)
        box("door", (0.02, 0.16, 0.14), (0.25, 0, post_h + 0.10))
        # Flag (raised position)
        box("flag", (0.04, 0.005, 0.10),
            (-0.22, 0.10, post_h + 0.13))
        ac.snap("top",  (0, 0, post_h + 0.18))
        ac.snap("base", (0, 0, 0))


@register_asset("fire_hydrant")
def build_fire_hydrant():
    """Standard fire hydrant silhouette."""
    with AssetCollection("fire_hydrant") as ac:
        ac.root = origin_empty()
        # Base flange
        cylinder("flange", 0.18, 0.05, (0, 0, 0.025))
        # Main barrel
        cylinder("body", 0.10, 0.55, (0, 0, 0.05 + 0.275))
        # Cap (rounded — using a wider short cylinder)
        cylinder("cap", 0.13, 0.06, (0, 0, 0.62))
        # Bonnet bolt (small bump on top center)
        cylinder("bolt", 0.03, 0.02, (0, 0, 0.66))
        # Side outlets (one each side)
        for sx in (-1, +1):
            cylinder(f"outlet_{'L' if sx<0 else 'R'}",
                     0.05, 0.05,
                     (sx * 0.13, 0, 0.40),
                     rotation=(0, 90, 0))
        ac.snap("top",  (0, 0, 0.67))
        ac.snap("base", (0, 0, 0))


@register_asset("bus_stop_shelter")
def build_bus_stop_shelter():
    """Three-sided bus shelter: roof, back wall, two side panels, interior
    bench. Open on the +y face (street side)."""
    with AssetCollection("bus_stop_shelter") as ac:
        ac.root = origin_empty()
        W, D, H = 2.50, 1.20, 2.30
        # Roof
        box("roof", (W, D, 0.05), (0, 0, H - 0.025))
        # Back wall
        box("back", (W, 0.02, H - 0.05),
            (0, -D/2, (H - 0.05)/2))
        # Side walls
        for sx in (-1, +1):
            box(f"side_{'L' if sx<0 else 'R'}",
                (0.02, D, H - 0.05),
                (sx * W/2, 0, (H - 0.05)/2))
        # Interior bench against the back wall
        bench_h = 0.45
        box("bench", (W - 0.30, 0.30, 0.05),
            (0, -D/2 + 0.20, bench_h - 0.025))
        for sx in (-1, +1):
            box(f"bench_leg_{'L' if sx<0 else 'R'}",
                (0.04, 0.30, bench_h - 0.05),
                (sx * (W/2 - 0.20), -D/2 + 0.20, (bench_h - 0.05)/2))
        # Three discrete seat positions
        for x, label in [(-W/4, "L"), (0, "C"), (+W/4, "R")]:
            ac.snap(f"seat_{label}", (x, -D/2 + 0.20, bench_h))
        ac.snap("entrance", (0, +D/2, 0))


@register_asset("phone_booth")
def build_phone_booth():
    """Classic enclosed phone booth: 4 corner posts, roof, base, phone box
    on the back wall. Open on +y."""
    with AssetCollection("phone_booth") as ac:
        ac.root = origin_empty()
        W, D, H = 0.90, 0.90, 2.20
        # Base
        box("base", (W, D, 0.10), (0, 0, 0.05))
        # Four corner posts
        for sx in (-1, +1):
            for sy in (-1, +1):
                box(f"post_{'L' if sx<0 else 'R'}{'B' if sy<0 else 'F'}",
                    (0.06, 0.06, H - 0.20),
                    (sx * (W/2 - 0.03), sy * (D/2 - 0.03),
                     0.10 + (H - 0.20)/2))
        # Back wall (full height)
        box("back_wall", (W - 0.06, 0.04, H - 0.20),
            (0, -D/2 + 0.02, 0.10 + (H - 0.20)/2))
        # Side walls (lower half = solid, upper half = "glass")
        for sx in (-1, +1):
            box(f"glass_{'L' if sx<0 else 'R'}",
                (0.005, D - 0.06, H - 0.20),
                (sx * (W/2 - 0.005), 0, 0.10 + (H - 0.20)/2))
        # Roof
        box("roof", (W, D, 0.10), (0, 0, H - 0.05))
        # Phone box on the back wall
        box("phone_box", (0.30, 0.10, 0.40),
            (0, -D/2 + 0.10, 1.10))
        # Receiver hangs to the side
        box("receiver", (0.04, 0.05, 0.20),
            (0.18, -D/2 + 0.10, 1.05))
        ac.snap("entrance", (0, +D/2, 0))
        ac.snap("center",   (0, 0, 0.10))
        ac.snap("phone",    (0, -D/2 + 0.20, 1.30))


@register_asset("picnic_table")
def build_picnic_table():
    """Park picnic table — top with two attached benches running parallel."""
    with AssetCollection("picnic_table") as ac:
        ac.root = origin_empty()
        W, D, H = 1.80, 0.75, 0.75
        seat_h = 0.45
        seat_w = 0.30
        seat_offset = 0.55  # benches sit beyond the table edge (typical)
        top_t = 0.04
        # Tabletop
        box("top", (W, D, top_t), (0, 0, H - top_t/2))
        # Two benches
        for sy in (-1, +1):
            box(f"seat_{'N' if sy>0 else 'S'}",
                (W, seat_w, top_t),
                (0, sy * seat_offset, seat_h - top_t/2))
        # Posts: one near each bench corner
        for sx in (-1, +1):
            for sy in (-1, +1):
                box(f"post_{'L' if sx<0 else 'R'}{'N' if sy>0 else 'S'}",
                    (0.05, 0.05, seat_h - top_t),
                    (sx * (W/2 - 0.20), sy * seat_offset,
                     (seat_h - top_t)/2))
        # Cross-rails between top and seat (one each end)
        for sx in (-1, +1):
            box(f"rail_{'L' if sx<0 else 'R'}",
                (0.05, 2 * seat_offset, 0.05),
                (sx * (W/2 - 0.20), 0, seat_h + 0.05))
        ac.snap("surface", (0, 0, H))
        # Three seat anchors per bench (left, center, right)
        for x, label in [(-W/3, "L"), (0, "C"), (+W/3, "R")]:
            ac.snap(f"seat_N_{label}", (x, +seat_offset, seat_h))
            ac.snap(f"seat_S_{label}", (x, -seat_offset, seat_h))


# ===========================================================================
# LIGHTING / AMBIENT
# ===========================================================================

@register_asset("floor_lamp")
def build_floor_lamp():
    """Floor-standing lamp: disk base, thin pole, conical shade."""
    with AssetCollection("floor_lamp") as ac:
        ac.root = origin_empty()
        H = 1.6
        cylinder("base", 0.20, 0.03, (0, 0, 0.015))
        cylinder("pole", 0.015, H - 0.03,
                 (0, 0, 0.03 + (H - 0.03)/2))
        # Shade (truncated cone, narrower at top)
        cone("shade", radius_bottom=0.20, radius_top=0.15, height=0.30,
             location=(0, 0, H - 0.15))
        ac.snap("light_source", (0, 0, H - 0.15))
        ac.snap("base",         (0, 0, 0))


@register_asset("table_lamp")
def build_table_lamp():
    """Smaller version of the floor lamp for nightstands and desks."""
    with AssetCollection("table_lamp") as ac:
        ac.root = origin_empty()
        H = 0.45
        cylinder("base", 0.10, 0.02, (0, 0, 0.01))
        cylinder("pole", 0.012, 0.25, (0, 0, 0.02 + 0.125))
        cone("shade", radius_bottom=0.15, radius_top=0.10, height=0.18,
             location=(0, 0, H - 0.09))
        ac.snap("light_source", (0, 0, H - 0.09))
        ac.snap("base",         (0, 0, 0))


@register_asset("pendant_anchor")
def build_pendant_anchor():
    """Ceiling-hung pendant. ORIGIN IS THE CEILING ATTACHMENT POINT, not
    the floor — the cable and shade hang in negative z. Place by attaching
    the asset's root (origin) to the ceiling at the desired x,y location."""
    with AssetCollection("pendant_anchor") as ac:
        ac.root = origin_empty()
        # Ceiling cap (just below z=0)
        cylinder("ceiling_cap", 0.05, 0.02, (0, 0, -0.01))
        # Cable hangs down ~0.80 m
        cylinder("cable", 0.005, 0.80, (0, 0, -0.42))
        # Shade — wider at the bottom (typical drum/cone pendant)
        cone("shade", radius_bottom=0.20, radius_top=0.05, height=0.25,
             location=(0, 0, -0.95))
        ac.snap("light_source",   (0, 0, -0.95))
        ac.snap("ceiling_anchor", (0, 0, 0))


@register_asset("wall_sconce")
def build_wall_sconce():
    """Wall-mounted sconce. Origin at the wall surface, mounted at typical
    eye-level (~1.6 m). Sconce projects in +y from the wall (y=0)."""
    with AssetCollection("wall_sconce") as ac:
        ac.root = origin_empty()
        mount_z = 1.60
        # Backplate flush against the wall
        box("backplate", (0.10, 0.02, 0.15),
            (0, 0.01, mount_z))
        # Shade projects forward (+y)
        box("shade", (0.18, 0.10, 0.20),
            (0, 0.10, mount_z + 0.05))
        ac.snap("light_source", (0, 0.10, mount_z + 0.10))
        ac.snap("wall_anchor",  (0, 0, mount_z))


@register_asset("candle")
def build_candle():
    """Pillar candle. Wick centered, flame snap above the wick."""
    with AssetCollection("candle") as ac:
        ac.root = origin_empty()
        H = 0.18
        cylinder("body", 0.025, H, (0, 0, H/2))
        # Wick (small box on top)
        box("wick", (0.002, 0.002, 0.012), (0, 0, H + 0.006))
        ac.snap("flame", (0, 0, H + 0.025))
        ac.snap("base",  (0, 0, 0))


@register_asset("votive")
def build_votive():
    """Small votive candle — short and squat in a glass cup silhouette."""
    with AssetCollection("votive") as ac:
        ac.root = origin_empty()
        cylinder("body", 0.030, 0.05, (0, 0, 0.025))
        # Wax disk inside (slightly inset)
        cylinder("wax",  0.025, 0.03, (0, 0, 0.015))
        ac.snap("flame", (0, 0, 0.07))
        ac.snap("base",  (0, 0, 0))


@register_asset("tv_flatscreen")
def build_tv_flatscreen():
    """Flatscreen TV on a small stand. Screen is the visible front face;
    `screen_center` is the snap a camera would frame against."""
    with AssetCollection("tv_flatscreen") as ac:
        ac.root = origin_empty()
        # Stand base
        box("stand_base", (0.60, 0.20, 0.03), (0, 0, 0.015))
        # Stand neck
        box("stand_neck", (0.10, 0.05, 0.20), (0, 0, 0.13))
        # Screen panel — wide and shallow
        screen_z = 0.23 + 0.35
        box("screen", (1.20, 0.05, 0.70), (0, 0, screen_z))
        ac.snap("screen_center", (0, 0, screen_z))
        ac.snap("base",          (0, 0, 0))


@register_asset("computer_monitor")
def build_computer_monitor():
    """Desktop monitor on a small stand. Sits on a desk (z=0 here is the
    desk surface — i.e. the asset's floor-contact origin is the bottom of
    the stand base)."""
    with AssetCollection("computer_monitor") as ac:
        ac.root = origin_empty()
        box("stand_base", (0.30, 0.20, 0.02), (0, 0, 0.01))
        box("stand_neck", (0.04, 0.04, 0.18), (0, 0, 0.11))
        screen_z = 0.20 + 0.18
        box("screen", (0.60, 0.04, 0.36), (0, 0, screen_z))
        ac.snap("screen_center", (0, 0, screen_z))
        ac.snap("base",          (0, 0, 0))


# ===========================================================================
# BATHROOM / KITCHEN
# ===========================================================================

@register_asset("toilet")
def build_toilet():
    """Toilet silhouette: bowl in front, tank behind, lid closed."""
    with AssetCollection("toilet") as ac:
        ac.root = origin_empty()
        # Bowl (forward, +y)
        box("bowl", (0.40, 0.55, 0.40), (0, +0.05, 0.20))
        # Tank (behind, -y)
        box("tank", (0.40, 0.18, 0.45), (0, -0.18, 0.42))
        # Seat / lid
        box("lid", (0.40, 0.50, 0.04), (0, +0.05, 0.42))
        # Tank top
        box("tank_top", (0.42, 0.20, 0.03), (0, -0.18, 0.66))
        ac.snap("seat",   (0, +0.05, 0.42))
        ac.snap("base",   (0, 0, 0))
        ac.snap("front",  (0, +0.40, 0))


@register_asset("sink_pedestal")
def build_sink_pedestal():
    """Pedestal sink for bathrooms — narrow column with a wide basin."""
    with AssetCollection("sink_pedestal") as ac:
        ac.root = origin_empty()
        # Pedestal column
        box("pedestal", (0.20, 0.20, 0.60), (0, 0, 0.30))
        # Basin (wider than pedestal)
        box("basin", (0.55, 0.45, 0.20), (0, 0, 0.70))
        # Faucet
        cylinder("faucet", 0.015, 0.20,
                 (0, -0.18, 0.85))
        # Spout (horizontal arm at top)
        cylinder("spout", 0.015, 0.12,
                 (0, -0.12, 0.95),
                 rotation=(90, 0, 0))
        ac.snap("basin_top", (0, 0, 0.80))
        ac.snap("base",      (0, 0, 0))
        ac.snap("front",     (0, +0.45, 0))


@register_asset("sink_kitchen")
def build_sink_kitchen():
    """Kitchen sink integrated into a counter. Larger than pedestal sink,
    with a deeper basin."""
    with AssetCollection("sink_kitchen") as ac:
        ac.root = origin_empty()
        W, D, H = 1.20, 0.65, 0.90
        # Base cabinet
        box("body", (W, D, H), (0, 0, H/2))
        # Counter top with overhang
        box("top", (W + 0.02, D + 0.02, 0.04),
            (0, 0, H + 0.02))
        # Inset basin (sits below counter level)
        box("basin", (0.50, 0.40, 0.18),
            (0, 0, H - 0.05))
        # Faucet stem
        cylinder("faucet", 0.015, 0.25,
                 (0, -0.20, H + 0.15))
        # Faucet arc / spout
        cylinder("spout", 0.015, 0.18,
                 (0, -0.10, H + 0.30),
                 rotation=(90, 0, 0))
        ac.snap("surface", (0, 0, H + 0.04))
        ac.snap("basin",   (0, 0, H + 0.04))
        ac.snap("front",   (0, +D/2 + 0.30, 0))


@register_asset("bathtub")
def build_bathtub():
    """Built-in bathtub silhouette. Faucet at one short end."""
    with AssetCollection("bathtub") as ac:
        ac.root = origin_empty()
        W, D, H = 0.75, 1.70, 0.55
        # Outer body
        box("body", (W, D, H), (0, 0, H/2))
        # Inset basin (suggest hollow)
        box("basin", (W - 0.12, D - 0.20, 0.40),
            (0, 0, H - 0.20))
        # Faucet at one end (-y end)
        cylinder("faucet", 0.015, 0.15,
                 (0, -D/2 + 0.10, H + 0.07))
        # Shower head suggestion at same end
        cylinder("shower_head", 0.04, 0.02,
                 (0, -D/2 + 0.10, H + 0.20))
        ac.snap("rim",   (0, 0, H))
        ac.snap("base",  (0, 0, 0))
        ac.snap("entry", (0, +D/2 + 0.20, 0))


@register_asset("refrigerator")
def build_refrigerator():
    """Standard fridge silhouette. Top freezer / bottom fridge two-door
    suggestion."""
    with AssetCollection("refrigerator") as ac:
        ac.root = origin_empty()
        W, D, H = 0.70, 0.70, 1.80
        box("body", (W, D, H), (0, 0, H/2))
        # Door split: freezer on top (1/3), fridge on bottom (2/3)
        box("door_freezer", (W - 0.04, 0.02, 0.50),
            (0, D/2 + 0.01, H - 0.30))
        box("door_fridge",  (W - 0.04, 0.02, 1.20),
            (0, D/2 + 0.01, 0.65))
        # Vertical pull handles
        box("handle_top", (0.04, 0.04, 0.20),
            (W/2 - 0.10, D/2 + 0.04, H - 0.30))
        box("handle_bot", (0.04, 0.04, 0.30),
            (W/2 - 0.10, D/2 + 0.04, 0.65))
        ac.snap("top",   (0, 0, H))
        ac.snap("door",  (0, +D/2 + 0.40, 0))
        ac.snap("front", (0, +D/2 + 0.50, 0))


@register_asset("stove")
def build_stove():
    """Range/stove silhouette. Cooktop on top with four burner indicators,
    oven door on the front face."""
    with AssetCollection("stove") as ac:
        ac.root = origin_empty()
        W, D, H = 0.75, 0.60, 0.90
        # Body
        box("body", (W, D, H), (0, 0, H/2))
        # Cooktop (slightly raised)
        box("cooktop", (W, D, 0.02), (0, 0, H + 0.01))
        # Four burners (top-down disks)
        for sx in (-1, +1):
            for sy in (-1, +1):
                cylinder(f"burner_{'L' if sx<0 else 'R'}{'B' if sy<0 else 'F'}",
                         0.08, 0.005,
                         (sx * 0.18, sy * 0.15, H + 0.025))
        # Oven door
        box("oven_door", (W - 0.06, 0.02, 0.50),
            (0, D/2 + 0.01, 0.30))
        # Oven door handle (horizontal grip)
        box("handle", (W - 0.20, 0.04, 0.04),
            (0, D/2 + 0.04, 0.55))
        # Control panel (back of cooktop)
        box("controls", (W, 0.10, 0.10),
            (0, -D/2 + 0.05, H + 0.07))
        ac.snap("cooktop", (0, 0, H + 0.03))
        ac.snap("front",   (0, +D/2 + 0.40, 0))


# ===========================================================================
# HOSPITAL / CLINICAL
# ===========================================================================

@register_asset("hospital_bed")
def build_hospital_bed():
    """Adjustable hospital bed. Head section is modeled raised (~20°) to
    distinguish silhouette from a regular bed. Side rails up."""
    with AssetCollection("hospital_bed") as ac:
        ac.root = origin_empty()
        W, D = 0.95, 2.10
        frame_h = 0.65  # taller than residential bed
        # Frame
        box("frame", (W, D, 0.10), (0, 0, frame_h))
        # Mattress: foot section flat, head section tilted up.
        # Foot covers the +y half of the mattress (head is at -y in
        # asset-local; archetypes that want head at world +Y rotate
        # the bed yaw=180).
        box("mattress_foot", (W, D * 0.55, 0.15),
            (0, +D * 0.225, frame_h + 0.05 + 0.075))
        # Head section pivots upward around the HIP-BREAK edge (the +Y
        # edge of this box, which abuts the -Y edge of mattress_foot at
        # world y=0, world z=mattress_top_z). This keeps the two
        # mattress sections meeting seamlessly at mattress level and
        # the headboard end angles up.
        #
        # Rotation is -20° around X (negative = -Y end goes UP, which
        # is the headboard side in asset-local). A naive rotation
        # around the box's own CENTER would produce a 16cm step at the
        # boundary; the math below offsets the box's translation so
        # that after rotation, the +Y edge stays at the hip-break point.
        _head_tilt_deg = -20.0
        _t = math.radians(_head_tilt_deg)
        _head_d = D * 0.45
        _head_thk = 0.15
        _pivot_z = frame_h + 0.05 + _head_thk   # mattress top
        # Box's un-rotated center offset from the +Y top-edge pivot:
        # (-_head_d/2 in y, -_head_thk/2 in z).
        _off_y = math.cos(_t) * (-_head_d/2) - math.sin(_t) * (-_head_thk/2)
        _off_z = math.sin(_t) * (-_head_d/2) + math.cos(_t) * (-_head_thk/2)
        box("mattress_head", (W, _head_d, _head_thk),
            (0, _off_y, _pivot_z + _off_z),
            rotation=(_head_tilt_deg, 0, 0))
        # Headboard panel (small, at -y)
        box("headboard", (W, 0.05, 0.30),
            (0, -D/2 - 0.025, frame_h + 0.20))
        # Side safety rails
        for sx in (-1, +1):
            box(f"rail_{'L' if sx<0 else 'R'}",
                (0.04, D - 0.30, 0.20),
                (sx * (W/2 + 0.02), -0.10, frame_h + 0.30))
        # Casters
        for sx in (-1, +1):
            for sy in (-1, +1):
                cylinder(f"wheel_{'L' if sx<0 else 'R'}{'F' if sy>0 else 'B'}",
                         0.06, 0.04,
                         (sx * (W/2 - 0.10), sy * (D/2 - 0.20), 0.06),
                         rotation=(90, 0, 0))
        ac.snap("pillow",    (0, -D/2 + 0.30, frame_h + 0.30))
        ac.snap("foot",      (0, +D/2 - 0.20, frame_h + 0.20))
        ac.snap("center",    (0, 0, frame_h + 0.20))
        ac.snap("bedside_L", (-W/2 - 0.20, 0, 0.55))
        ac.snap("bedside_R", (+W/2 + 0.20, 0, 0.55))


@register_asset("iv_stand")
def build_iv_stand():
    """IV pole on a wheeled 5-spoke base, with a horizontal hook crossbar
    near the top. Reuses `five_spoke_base` (which provides its own short
    central post — we extend with a tall pole on top)."""
    with AssetCollection("iv_stand") as ac:
        ac.root = origin_empty()
        # five_spoke_base creates a 0.50m post + 5 spokes; we'll add the
        # tall pole continuing upward from where that ends.
        five_spoke_base("iv")
        # Tall pole continues from z=0.50 up to z=1.70
        cylinder("pole", 0.012, 1.20, (0, 0, 0.50 + 0.60))
        # Crossbar (hook arm) at the top
        box("crossbar", (0.30, 0.015, 0.015), (0, 0, 1.68))
        # Hook hangers (two small downward-facing hooks)
        for sx in (-1, +1):
            box(f"hook_{'L' if sx<0 else 'R'}",
                (0.005, 0.015, 0.04),
                (sx * 0.13, 0, 1.66))
        ac.snap("hook_L", (-0.13, 0, 1.62))
        ac.snap("hook_R", (+0.13, 0, 1.62))
        ac.snap("base",   (0, 0, 0))


@register_asset("wheelchair")
def build_wheelchair():
    """Manual wheelchair: large rear wheels, small front casters, footrests."""
    with AssetCollection("wheelchair") as ac:
        ac.root = origin_empty()
        seat_z = 0.50
        # Seat cushion
        box("seat_pad", (0.45, 0.45, 0.06),
            (0, 0, seat_z - 0.03))
        # Backrest
        box("backrest", (0.45, 0.04, 0.50),
            (0, -0.22, seat_z + 0.25))
        # Push handles (extend above backrest)
        for sx in (-1, +1):
            box(f"push_handle_{'L' if sx<0 else 'R'}",
                (0.04, 0.04, 0.18),
                (sx * 0.20, -0.22, seat_z + 0.50 + 0.09))
        # Armrests
        for sx in (-1, +1):
            box(f"arm_{'L' if sx<0 else 'R'}",
                (0.04, 0.35, 0.04),
                (sx * 0.25, -0.05, seat_z + 0.18))
        # Large rear drive wheels
        for sx in (-1, +1):
            cylinder(f"wheel_rear_{'L' if sx<0 else 'R'}",
                     0.30, 0.04,
                     (sx * 0.30, 0, 0.30),
                     rotation=(90, 0, 0))
        # Small front casters
        for sx in (-1, +1):
            cylinder(f"wheel_front_{'L' if sx<0 else 'R'}",
                     0.08, 0.04,
                     (sx * 0.20, +0.30, 0.08),
                     rotation=(90, 0, 0))
        # Footrests
        for sx in (-1, +1):
            box(f"footrest_{'L' if sx<0 else 'R'}",
                (0.10, 0.15, 0.02),
                (sx * 0.15, +0.35, 0.10))
        ac.snap("seat",      (0, 0, seat_z))
        ac.snap("back_rest", (0, -0.18, seat_z + 0.30))
        ac.snap("handles",   (0, -0.22, seat_z + 0.65))


@register_asset("gurney")
def build_gurney():
    """Hospital gurney/stretcher — narrower than a hospital bed, taller
    frame, no head incline (flat for transport)."""
    with AssetCollection("gurney") as ac:
        ac.root = origin_empty()
        W, D = 0.65, 2.00
        frame_h = 0.80  # higher than a regular bed for transport
        # Frame
        box("frame", (W, D, 0.05), (0, 0, frame_h))
        # Mattress
        box("mattress", (W, D, 0.10),
            (0, 0, frame_h + 0.05 + 0.05))
        # Pillow at -y end
        box("pillow", (W * 0.85, 0.30, 0.08),
            (0, -D/2 + 0.20, frame_h + 0.10 + 0.10 + 0.04))
        # Side rails
        for sx in (-1, +1):
            box(f"rail_{'L' if sx<0 else 'R'}",
                (0.03, D - 0.20, 0.15),
                (sx * (W/2 + 0.015), 0, frame_h + 0.25))
        # Wheels at corners
        for sx in (-1, +1):
            for sy in (-1, +1):
                cylinder(f"wheel_{'L' if sx<0 else 'R'}{'F' if sy>0 else 'B'}",
                         0.08, 0.05,
                         (sx * (W/2 - 0.05), sy * (D/2 - 0.10), 0.08),
                         rotation=(90, 0, 0))
        ac.snap("pillow",  (0, -D/2 + 0.20, frame_h + 0.25))
        ac.snap("foot",    (0, +D/2 - 0.20, frame_h + 0.15))
        ac.snap("center",  (0, 0, frame_h + 0.15))


@register_asset("exam_stool")
def build_exam_stool():
    """Small wheeled clinician's stool. Lower than office_chair, no back."""
    with AssetCollection("exam_stool") as ac:
        ac.root = origin_empty()
        seat_z = 0.55
        cylinder("seat_pad", 0.18, 0.05,
                 (0, 0, seat_z - 0.025))
        cylinder("post", 0.025, seat_z - 0.10,
                 (0, 0, 0.05 + (seat_z - 0.10)/2))
        # Custom small 5-spoke base (not five_spoke_base, which builds a
        # taller standalone post — we already have our own).
        for i in range(5):
            angle_deg = i * 72.0
            box(f"spoke_{i}", (0.22, 0.025, 0.025),
                (0.11, 0, 0.025), rotation=(0, 0, angle_deg))
        ac.snap("seat", (0, 0, seat_z))
        ac.snap("base", (0, 0, 0))


# ===========================================================================
# BAR / RESTAURANT
# ===========================================================================

@register_asset("bar_counter")
def build_bar_counter():
    """Long bar counter — taller than a kitchen counter (bar height ~1.10m).
    Three stool positions on the patron side."""
    with AssetCollection("bar_counter") as ac:
        ac.root = origin_empty()
        W, D, H = 3.00, 0.65, 1.10
        # Body
        box("body", (W, D, H), (0, 0, H/2))
        # Top with overhang on the patron (+y) side
        box("top", (W + 0.04, D + 0.10, 0.05),
            (0, +0.05, H + 0.025))
        # Foot rail on the patron side (low, for resting feet)
        cylinder("foot_rail", 0.02, W,
                 (0, +D/2 + 0.10, 0.20),
                 rotation=(0, 90, 0))
        ac.snap("surface", (0, 0, H + 0.05))
        for x, label in [(-W/3, "L"), (0, "C"), (+W/3, "R")]:
            ac.snap(f"stool_{label}", (x, +D/2 + 0.30, 0))


@register_asset("booth_seat")
def build_booth_seat():
    """Restaurant booth seat — high vinyl back, deep cushioned bench.
    Pair two facing each other across a table for the dinner-scene staple."""
    with AssetCollection("booth_seat") as ac:
        ac.root = origin_empty()
        W, D = 1.50, 0.55
        seat_z = 0.45
        back_h = 1.10  # tall, restaurant-booth-style
        # Cushion
        box("seat", (W, D, 0.10), (0, 0, seat_z - 0.05))
        # Backrest (tall, against -y)
        box("backrest", (W, 0.10, back_h),
            (0, -D/2 + 0.05, back_h/2))
        # Solid base under cushion (booths typically have enclosed bases)
        box("base", (W, D, seat_z - 0.10),
            (0, 0, (seat_z - 0.10)/2))
        for x, label in [(-W/3, "L"), (0, "C"), (+W/3, "R")]:
            ac.snap(f"seat_{label}",      (x, 0, seat_z))
            ac.snap(f"back_rest_{label}", (x, -D/2 + 0.15, seat_z + 0.40))


# ===========================================================================
# OFFICE / WORK
# ===========================================================================

@register_asset("conference_table")
def build_conference_table():
    """Long conference room table. Two pedestal supports, seats around the
    perimeter (heads of table + 4 each side)."""
    with AssetCollection("conference_table") as ac:
        ac.root = origin_empty()
        W, D, H = 3.0, 1.2, 0.75
        top_t = 0.05
        box("top", (W, D, top_t), (0, 0, H - top_t/2))
        # Two pedestal-style supports under the table
        for sx in (-1, +1):
            box(f"pedestal_{'L' if sx<0 else 'R'}",
                (0.10, D - 0.20, H - top_t),
                (sx * (W/2 - 0.40), 0, (H - top_t)/2))
        ac.snap("surface", (0, 0, H))
        # Heads of the table (short edges)
        ac.snap("seat_E", (+W/2 + 0.50, 0, 0))
        ac.snap("seat_W", (-W/2 - 0.50, 0, 0))
        # Four positions along each long side
        for i, x in enumerate([-1.05, -0.35, +0.35, +1.05]):
            ac.snap(f"seat_N{i+1}", (x, +D/2 + 0.50, 0))
            ac.snap(f"seat_S{i+1}", (x, -D/2 - 0.50, 0))


@register_asset("whiteboard")
def build_whiteboard():
    """Wall-mounted whiteboard. Origin at floor below, board hung at typical
    eye level (bottom of board ~1.0 m). Camera frames against `center`."""
    with AssetCollection("whiteboard") as ac:
        ac.root = origin_empty()
        W, H, T = 1.80, 1.20, 0.03
        z0 = 1.00  # bottom of board above floor
        # Main panel
        box("body", (W, T, H), (0, 0, z0 + H/2))
        # Marker tray along the bottom edge
        box("tray", (W - 0.10, 0.08, 0.02),
            (0, T/2 + 0.04, z0 + 0.01))
        ac.snap("center",      (0, 0, z0 + H/2))
        ac.snap("wall_anchor", (0, 0, z0))
        ac.snap("tray",        (0, T/2 + 0.04, z0 + 0.02))


@register_asset("cubicle_partition")
def build_cubicle_partition():
    """1.2 m cubicle wall segment. Tile end-to-end via `start`/`end`."""
    with AssetCollection("cubicle_partition") as ac:
        ac.root = origin_empty()
        W, D, H = 1.20, 0.05, 1.60
        # Main panel
        box("body", (W, D, H), (0, 0, H/2))
        # Foot stabilizers (two at the ends)
        for sx in (-1, +1):
            box(f"foot_{'L' if sx<0 else 'R'}",
                (0.05, 0.30, 0.04),
                (sx * (W/2 - 0.05), 0, 0.02))
        ac.snap("start", (-W/2, 0, 0))
        ac.snap("end",   (+W/2, 0, 0))
        ac.snap("top",   (0, 0, H))


# ===========================================================================
# CHARACTERS / PEOPLE
# ===========================================================================
#
# Low-poly humanoid figures (cubes, cylinders, spheres) for blocking and
# shot-framing previews. Not for hero rendering — the AI video pipeline
# replaces them downstream. The job here is to give cameras something with
# the right silhouette, eye-line, and hand position to compose against.
#
# Conventions:
#
#   - Character faces +Y (their forward). Arms hang to the sides:
#     L = -X, R = +X. This matches the convention in scene_builder.py.
#   - Origin is the floor-projection of the character's anchor point.
#     For STANDING, that's between the feet. For SEATED, it's the floor
#     under the seat — the legs extend forward in +Y from there.
#   - Standard snap points on every pose:
#         eye        — camera target for OTS / CU framing (~SEATED_EYE_Z
#                      or matching standing eye height)
#         head       — top-of-head, for hat / halo / lighting attachment
#         mouth      — slightly forward of face, for dialogue-cam aim
#         hips       — pelvis center, for MS framing
#         hand_l     — left hand grip point
#         hand_r     — right hand grip point
#     Standing pose adds:
#         foot_l, foot_r — floor-contact points
#
# Dimensions target a 1.75 m adult (average mixed-gender height) with
# a realistic head sphere (r=0.11, 22 cm diameter). This ensures mannequin
# scale closely matches MakeHuman FBX models placed in the same scene.


def _limb_cylinder(name, p1, p2, radius, segments=12, material=None):
    """Cylinder oriented from local point p1 to p2.

    Re-implements scene_builder's `cylinder_between_local` against the
    asset DSL. The DSL's `cylinder()` defaults along +Z and takes rotation
    in DEGREES, so we extract the track-quat as euler radians and convert.
    """
    v1 = Vector(p1)
    v2 = Vector(p2)
    direction = v2 - v1
    length = max(direction.length, 0.001)
    midpoint = (v1 + v2) * 0.5
    eul = direction.to_track_quat("Z", "Y").to_euler()
    rot_deg = (degrees(eul.x), degrees(eul.y), degrees(eul.z))
    return cylinder(name, radius, length, tuple(midpoint),
                    segments=segments, rotation=rot_deg, smooth=True,
                    material=material)


# Shared body-segment constants. Kept outside the builders so a future
# `character_*` variant can override single dimensions cleanly.
_HEAD_R = 0.11
_NECK_R = 0.055
_NECK_H = 0.08
_TORSO  = (0.38, 0.22, 0.53)
_PELVIS = (0.32, 0.22, 0.13)
_BODY_BEVEL = (0.03, 3)   # (width, segments) — subtle corner rounding
_UPPER_ARM_R = 0.045
_FOREARM_R   = 0.038
_HAND_R      = 0.050
_THIGH_R     = 0.060
_SHIN_R      = 0.050

# Face-feature constants. Features sit on the front hemisphere (+Y
# forward) and are scaled relative to _HEAD_R so proportions hold
# if the head radius is ever tweaked.
#
# Previous placement was computed as simple fractions of _HEAD_R, which
# put the mouth (and nearly the eyes) *inside* the sphere. The fix
# below computes the sphere-surface Y (or Z for supine) at each
# feature's off-axis offset, ensuring features are flush with or
# protruding from the surface.
_EYE_R       = 0.025          # each eyeball sphere
_EYE_SPREAD  = 0.055          # ±X offset from center
_NOSE_BASE_R = 0.020          # radius of the cone base (at face)
_NOSE_LENGTH = 0.035          # protrusion depth (tip distance from face)
_MOUTH_SIZE  = (0.07, 0.02, 0.018)    # (W, D, H) wider slab


def _add_face_features(head_center, forward_axis="Y"):
    """Attach simple eye, nose, and mouth geometry relative to a head sphere.

    `head_center` is (x, y, z) of the head sphere's center.
    `forward_axis` is 'Y' (standing/seated, face looks +Y) or 'Z'
    (supine, face looks +Z).

    All features are placed on or protruding from the sphere surface so
    they are always visible regardless of camera angle.
    """
    hx, hy, hz = head_center
    r = _HEAD_R

    if forward_axis == "Y":
        # Eyes — centers partially embedded in the head sphere so only
        # the front cap protrudes. r*0.78 places the eyeball center
        # well inside the sphere while still leaving the front visible.
        eye_fwd  = hy + r * 0.78
        eye_z    = hz + r * 0.20
        sphere("eye_l", _EYE_R, (hx - _EYE_SPREAD, eye_fwd, eye_z),
               material="EYE_BLUE")
        sphere("eye_r", _EYE_R, (hx + _EYE_SPREAD, eye_fwd, eye_z),
               material="EYE_BLUE")

        # Nose — cone tapering from a circular base at the face to a
        # point at the tip. Rotated -90° around X so the cone's +Z
        # (tip) points along +Y (forward).
        nose_fwd = hy + r + _NOSE_LENGTH * 0.5
        nose_z   = hz - r * 0.08
        cone("nose", _NOSE_BASE_R, 0.0, _NOSE_LENGTH,
             (hx, nose_fwd, nose_z), rotation=(-90, 0, 0),
             smooth=True, material="SKIN_LIGHT")

        # Mouth — compute the sphere surface Y at the mouth's Z-offset
        # so it sits flush rather than buried inside.
        mouth_dz = r * 0.45
        y_at_z   = (r * r - mouth_dz * mouth_dz) ** 0.5
        mouth_fwd = hy + y_at_z
        mouth_z   = hz - mouth_dz
        box("mouth", _MOUTH_SIZE, (hx, mouth_fwd, mouth_z),
            material="LIP_PINK")

    elif forward_axis == "Z":
        # Supine: face looks +Z, crown extends in -Y, chin in +Y.
        eye_up = hz + r * 0.78
        eye_y  = hy - r * 0.20
        sphere("eye_l", _EYE_R, (hx - _EYE_SPREAD, eye_y, eye_up),
               material="EYE_BLUE")
        sphere("eye_r", _EYE_R, (hx + _EYE_SPREAD, eye_y, eye_up),
               material="EYE_BLUE")

        # Nose — cone pointing +Z (default orientation, no rotation needed).
        nose_up = hz + r + _NOSE_LENGTH * 0.5
        nose_y  = hy + r * 0.08
        cone("nose", _NOSE_BASE_R, 0.0, _NOSE_LENGTH,
             (hx, nose_y, nose_up), smooth=True, material="SKIN_LIGHT")

        mouth_dy = r * 0.45
        z_at_y   = (r * r - mouth_dy * mouth_dy) ** 0.5
        mouth_up = hz + z_at_y
        mouth_y  = hy + mouth_dy
        box("mouth", _MOUTH_SIZE, (hx, mouth_y, mouth_up),
            rotation=(90, 0, 0), material="LIP_PINK")



def _torso_head_seated():
    """Build seated torso/neck/head. Returns dict of key z values."""
    pelvis_z = 0.50
    torso_z  = 0.82
    neck_z   = 1.13
    head_z   = 1.25   # eye level ≈ 1.27

    box("pelvis", _PELVIS, (0, 0, pelvis_z), material="CLOTHING_DARK",
        bevel=_BODY_BEVEL)
    # Slight forward lean (-5° about X) gives the figure a relaxed,
    # non-rigid silhouette without changing the shoulder snap math.
    box("torso", _TORSO, (0, 0.06, torso_z), rotation=(-5, 0, 0),
        material="CLOTHING_DARK", bevel=_BODY_BEVEL)
    cylinder("neck", _NECK_R, _NECK_H, (0, 0.06, neck_z), segments=12,
             smooth=True, material="SKIN_LIGHT")
    sphere("head", _HEAD_R, (0, 0.07, head_z), material="SKIN_LIGHT")
    _add_face_features((0, 0.07, head_z))

    return {
        "pelvis_z":   pelvis_z,
        "head_y":     0.07,
        "head_z":     head_z,
        "head_top_z": head_z + _HEAD_R,
        "torso_y":    0.06,
    }


def _torso_head_standing():
    """Build standing torso/neck/head. Returns dict of key z values."""
    pelvis_z = 0.87
    torso_z  = 1.19
    neck_z   = 1.50
    head_z   = 1.62   # eye level ≈ 1.64, head top ≈ 1.73

    box("pelvis", _PELVIS, (0, 0, pelvis_z), material="CLOTHING_DARK",
        bevel=_BODY_BEVEL)
    box("torso", _TORSO, (0, 0, torso_z), material="CLOTHING_DARK",
        bevel=_BODY_BEVEL)
    cylinder("neck", _NECK_R, _NECK_H, (0, 0, neck_z), segments=12,
             smooth=True, material="SKIN_LIGHT")
    sphere("head", _HEAD_R, (0, 0, head_z), material="SKIN_LIGHT")
    _add_face_features((0, 0, head_z))

    return {
        "pelvis_z":   pelvis_z,
        "head_y":     0.0,
        "head_z":     head_z,
        "head_top_z": head_z + _HEAD_R,
        "torso_y":    0.0,
    }


def _build_arms(arm_specs):
    """arm_specs: [(shoulder_L, elbow_L, hand_L), (shoulder_R, elbow_R, hand_R)].

    Returns (hand_L_pos, hand_R_pos).
    """
    hands = []
    for side, (shoulder, elbow, hand) in zip(("l", "r"), arm_specs):
        _limb_cylinder(f"upper_arm_{side}", shoulder, elbow, _UPPER_ARM_R,
                       material="SKIN_LIGHT")
        _limb_cylinder(f"forearm_{side}",   elbow,    hand,  _FOREARM_R,
                       material="SKIN_LIGHT")
        sphere(f"hand_{side}", _HAND_R, hand, material="SKIN_LIGHT")
        hands.append(hand)
    return hands


def _build_seated_legs():
    """Thighs forward at hip-level, shins drop to ankles, feet point +Y."""
    leg_specs = [
        ((-0.11, 0.04, 0.46), (-0.13, 0.48, 0.46), (-0.13, 0.62, 0.08)),
        (( 0.11, 0.04, 0.46), ( 0.13, 0.48, 0.46), ( 0.13, 0.62, 0.08)),
    ]
    for side, (hip, knee, ankle) in zip(("l", "r"), leg_specs):
        _limb_cylinder(f"thigh_{side}", hip, knee, _THIGH_R,
                       material="SKIN_LIGHT")
        _limb_cylinder(f"shin_{side}",  knee, ankle, _SHIN_R,
                       material="SKIN_LIGHT")
        # Shoe centered ahead of the ankle by 0.05 m, sitting on the floor.
        box(f"shoe_{side}", (0.10, 0.22, 0.06),
            (ankle[0], ankle[1] + 0.05, 0.035))


def _build_standing_legs():
    """Vertical thighs and shins; feet flat on the floor pointing +Y."""
    leg_specs = [
        ((-0.11, 0.0, 0.87), (-0.11, 0.02, 0.44), (-0.11, 0.0, 0.07)),
        (( 0.11, 0.0, 0.87), ( 0.11, 0.02, 0.44), ( 0.11, 0.0, 0.07)),
    ]
    for side, (hip, knee, ankle) in zip(("l", "r"), leg_specs):
        _limb_cylinder(f"thigh_{side}", hip, knee, _THIGH_R,
                       material="SKIN_LIGHT")
        _limb_cylinder(f"shin_{side}",  knee, ankle, _SHIN_R,
                       material="SKIN_LIGHT")
        # Slightly larger foot box for visual stability when standing.
        box(f"shoe_{side}", (0.10, 0.27, 0.06),
            (ankle[0], ankle[1] + 0.06, 0.03))


def _add_face_snaps(ac, info):
    """Add the head-region snap points common to every character pose."""
    ac.snap("hips",   (0, 0,                 info["pelvis_z"]))
    ac.snap("eye",    (0, info["head_y"] + 0.08, info["head_z"] + 0.02))
    ac.snap("head",   (0, info["head_y"],   info["head_top_z"]))
    ac.snap("mouth",  (0, info["head_y"] + 0.13, info["head_z"] - 0.04))


@register_asset("character_seated_at_table")
def build_character_seated_at_table():
    """Seated humanoid with hands resting on a ~0.75 m table surface.

    Hands snap at z = 0.78 (table surface + 0.03 contact). Use this in
    dining/conference scenes where the character is composed against a
    table edge. Matches the procedural fallback pose in scene_builder.py
    so library-spawned and fallback figures are visually swappable.
    """
    with AssetCollection("character_seated_at_table") as ac:
        ac.root = origin_empty()
        info = _torso_head_seated()

        TABLE_CONTACT_Z = 0.78
        arm_specs = [
            ((-0.20, 0.06, 1.01), (-0.25, 0.32, 0.85), (-0.18, 0.58, TABLE_CONTACT_Z)),
            (( 0.20, 0.06, 1.01), ( 0.25, 0.32, 0.85), ( 0.18, 0.58, TABLE_CONTACT_Z)),
        ]
        hand_l, hand_r = _build_arms(arm_specs)
        _build_seated_legs()

        _add_face_snaps(ac, info)
        ac.snap("hand_l", hand_l)
        ac.snap("hand_r", hand_r)


@register_asset("character_seated")
def build_character_seated():
    """Seated humanoid, hands folded in lap. Pose-neutral seated figure.

    Use when there is no table — couch, bench, waiting room, depositions.
    Hands rest near (±0.07, 0.20, 0.62) — central-low, easy for the
    spawn site to clear of furniture geometry.
    """
    with AssetCollection("character_seated") as ac:
        ac.root = origin_empty()
        info = _torso_head_seated()

        arm_specs = [
            ((-0.20, 0.06, 1.01), (-0.20, 0.20, 0.80), (-0.07, 0.20, 0.59)),
            (( 0.20, 0.06, 1.01), ( 0.20, 0.20, 0.80), ( 0.07, 0.20, 0.59)),
        ]
        hand_l, hand_r = _build_arms(arm_specs)
        _build_seated_legs()

        _add_face_snaps(ac, info)
        ac.snap("hand_l", hand_l)
        ac.snap("hand_r", hand_r)


@register_asset("character_standing")
def build_character_standing():
    """Standing humanoid, arms relaxed at sides. ~1.75 m total.

    Origin between the feet at floor level; character faces +Y. Hands at
    ~hip height, slightly forward, suitable as default contact points
    for held props (use `hand_l` / `hand_r` snap to attach grips).
    """
    with AssetCollection("character_standing") as ac:
        ac.root = origin_empty()
        info = _torso_head_standing()

        arm_specs = [
            ((-0.21, 0.0, 1.40), (-0.23, 0.02, 1.13), (-0.23, 0.05, 0.85)),
            (( 0.21, 0.0, 1.40), ( 0.23, 0.02, 1.13), ( 0.23, 0.05, 0.85)),
        ]
        hand_l, hand_r = _build_arms(arm_specs)
        _build_standing_legs()

        _add_face_snaps(ac, info)
        ac.snap("hand_l", hand_l)
        ac.snap("hand_r", hand_r)
        ac.snap("foot_l", (-0.11, 0.06, 0))
        ac.snap("foot_r", ( 0.11, 0.06, 0))


@register_asset("central_work_table")
def build_central_work_table():
    """Round, standing-height work table for the group_around_object
    archetype. 1 m diameter, surface at 0.85 m — hip/waist for a
    standing adult, the natural height for leaning over to examine an
    object on the table (maps, evidence, models, plans, body on slab).

    Snaps:
      surface — top center, where focal hero prop sits
      stand_n / stand_s / stand_e / stand_w — natural standing positions
        for actors, ~0.30 m clear of the table edge
    """
    with AssetCollection("central_work_table") as ac:
        ac.root = origin_empty()
        R       = 0.50          # 1 m diameter
        H       = 0.85
        TOP_T   = 0.04
        cylinder("top",       R,    TOP_T, (0, 0, H - TOP_T/2))
        cylinder("pedestal",  0.06, H - TOP_T - 0.03,
                 (0, 0, (H - TOP_T - 0.03)/2 + 0.015))
        cylinder("base",      0.30, 0.03, (0, 0, 0.015))
        ac.snap("surface", (0, 0, H))
        # Standing positions — far enough from the table edge that an
        # adult's chest doesn't intersect the tabletop, close enough
        # that hands rest near the surface in a "leaning in" pose.
        SP = R + 0.30
        ac.snap("stand_n", (0,   +SP, 0))
        ac.snap("stand_s", (0,   -SP, 0))
        ac.snap("stand_e", (+SP,  0,  0))
        ac.snap("stand_w", (-SP,  0,  0))


@register_asset("judge_bench")
def build_judge_bench():
    """Elevated judge's bench. Origin at floor level, audience-facing
    front of bench (the side gallery sees). Asset extends in +Y away
    from origin, so the platform and judge's chair go BEHIND the
    bench front.

    Layout (side view, looking from +X):
        z↑                  ┌─ bench top ─┐ ← z=1.20
                            │             │
                            │   bench     │
                            │             │
                            │             │   ← platform top z=0.40
                            │  ┌─platform─┴───┐
                            │  │              │
        z=0 ───────────────────┴──────────────┴─── floor
            origin (front of bench at audience side, y=0)
            bench body: y=0 to y=+0.50
            platform: y=0 to y=+1.50

    Snaps:
        judge_position — where judge's chair sits (on platform, behind bench)
        top_surface    — bench top center (judge places papers)
        front_face     — center of audience-facing front panel
    """
    with AssetCollection("judge_bench") as ac:
        ac.root = origin_empty()
        BENCH_W       = 3.0
        BENCH_D       = 0.50    # bench body depth
        BENCH_H       = 0.80    # bench body height above platform
        PLATFORM_D    = 1.50    # full platform depth (incl. under bench)
        PLATFORM_H    = 0.40

        # Platform — full depth, supports bench AND judge's chair
        box("platform", (BENCH_W, PLATFORM_D, PLATFORM_H),
            (0, +PLATFORM_D/2, PLATFORM_H/2))

        # Bench body — sits on FRONT of platform (facing audience)
        box("bench_body", (BENCH_W, BENCH_D, BENCH_H),
            (0, +BENCH_D/2, PLATFORM_H + BENCH_H/2))

        # Bench top (slight overhang as visual lip)
        box("bench_top", (BENCH_W + 0.04, BENCH_D + 0.04, 0.04),
            (0, +BENCH_D/2, PLATFORM_H + BENCH_H + 0.02))

        # Judge sits behind bench, on platform. seat_judge gives the
        # ground point where the chair goes (z = platform top, so the
        # chair's base sits on the platform surface).
        ac.snap("judge_position",
                (0, +BENCH_D + 0.45, PLATFORM_H))
        ac.snap("top_surface",
                (0, +BENCH_D/2, PLATFORM_H + BENCH_H))
        ac.snap("front_face",
                (0, 0, PLATFORM_H + BENCH_H/2))


@register_asset("witness_stand")
def build_witness_stand():
    """Elevated witness stand with front and side panels. Origin at
    floor level, audience-facing side (-Y of room when placed in
    courtroom). Witness sits on a chair placed at the witness_seat
    snap.

    Snaps:
        witness_seat — where the witness's chair goes (on platform, behind front panel)
        front_face   — center of audience-facing front panel
    """
    with AssetCollection("witness_stand") as ac:
        ac.root = origin_empty()
        STAND_W       = 0.85
        STAND_D       = 0.85
        STAND_H       = 0.20    # platform riser
        PANEL_H       = 0.80    # front/side panels above platform
        PANEL_T       = 0.04

        # Platform
        box("platform", (STAND_W, STAND_D, STAND_H),
            (0, +STAND_D/2, STAND_H/2))

        # Front panel — audience-facing wall, hides witness's lap
        box("front_panel", (STAND_W, PANEL_T, PANEL_H),
            (0, +PANEL_T/2, STAND_H + PANEL_H/2))

        # Side panels (visual frame, half-depth)
        box("side_panel_l", (PANEL_T, STAND_D/2, PANEL_H),
            (-STAND_W/2 + PANEL_T/2, +STAND_D/4, STAND_H + PANEL_H/2))
        box("side_panel_r", (PANEL_T, STAND_D/2, PANEL_H),
            (+STAND_W/2 - PANEL_T/2, +STAND_D/4, STAND_H + PANEL_H/2))

        # Witness's chair goes on the platform behind the front panel
        ac.snap("witness_seat",
                (0, +STAND_D/2 + 0.10, STAND_H))
        ac.snap("front_face",
                (0, 0, STAND_H + PANEL_H/2))


@register_asset("jury_box")
def build_jury_box():
    """Long railing-bordered box with 6 seats inside (2 rows of 3).
    Origin at floor level on the room-facing side. Asset extends in
    +Y away from origin (the box's interior is at +Y). Jurors face
    -Y (out toward the courtroom).

    Snaps:
        seat_01..06 — where each juror's chair goes (on the floor inside the box)
                       Front row: 01, 02, 03 from left to right (closest to room)
                       Back row:  04, 05, 06 from left to right
    """
    with AssetCollection("jury_box") as ac:
        ac.root = origin_empty()
        BOX_W    = 2.40
        # Depth must accommodate seated jurors with feet INSIDE the box
        # — character_seated has feet 0.62m forward of the seat origin,
        # so the front row needs to sit at least 0.62m inside the front
        # panel for feet to clear it. Row spacing is 0.55m, plus 0.20m
        # back-of-chair clearance from the back panel.
        BOX_D    = 1.70
        RAIL_H   = 0.95
        PANEL_T  = 0.04

        # Front railing (room-facing — what cameras from the well see)
        box("front_panel", (BOX_W, PANEL_T, RAIL_H),
            (0, +PANEL_T/2, RAIL_H/2))
        # Side panels
        box("side_panel_l", (PANEL_T, BOX_D, RAIL_H),
            (-BOX_W/2 + PANEL_T/2, +BOX_D/2, RAIL_H/2))
        box("side_panel_r", (PANEL_T, BOX_D, RAIL_H),
            (+BOX_W/2 - PANEL_T/2, +BOX_D/2, RAIL_H/2))
        # Back panel
        box("back_panel", (BOX_W, PANEL_T, RAIL_H),
            (0, +BOX_D - PANEL_T/2, RAIL_H/2))

        # Seat positions inside the box. 3 across × 2 rows.
        # Front row 0.75m back from front panel (gives ~13cm feet
        # clearance to panel after the 0.62m forward extension).
        SEAT_Y_FRONT = +0.75
        SEAT_Y_BACK  = +1.30
        SEAT_X_L     = -BOX_W/2 + 0.45
        SEAT_X_C     =  0.0
        SEAT_X_R     = +BOX_W/2 - 0.45
        ac.snap("seat_01", (SEAT_X_L, SEAT_Y_FRONT, 0))
        ac.snap("seat_02", (SEAT_X_C, SEAT_Y_FRONT, 0))
        ac.snap("seat_03", (SEAT_X_R, SEAT_Y_FRONT, 0))
        ac.snap("seat_04", (SEAT_X_L, SEAT_Y_BACK,  0))
        ac.snap("seat_05", (SEAT_X_C, SEAT_Y_BACK,  0))
        ac.snap("seat_06", (SEAT_X_R, SEAT_Y_BACK,  0))


@register_asset("counsel_table")
def build_counsel_table():
    """Simple rectangular legal-counsel table — flat top with four
    legs, no pedestals. Origin at floor center.

    Snaps:
        surface         — top center
        seat_facing_pos — where a chair facing +Y sits (north side of table)
        seat_facing_neg — where a chair facing -Y sits (south side of table)
    """
    with AssetCollection("counsel_table") as ac:
        ac.root = origin_empty()
        W, D, H = 1.40, 0.70, 0.75
        TOP_T   = 0.04
        LEG_W   = 0.05

        box("top", (W, D, TOP_T), (0, 0, H - TOP_T/2))
        for sx in (-1, +1):
            for sy in (-1, +1):
                box(f"leg_{'p' if sx>0 else 'n'}{'p' if sy>0 else 'n'}",
                    (LEG_W, LEG_W, H - TOP_T),
                    (sx * (W/2 - LEG_W/2 - 0.01),
                     sy * (D/2 - LEG_W/2 - 0.01),
                     (H - TOP_T)/2))

        ac.snap("surface", (0, 0, H))
        ac.snap("seat_facing_pos", (0, -D/2 - 0.40, 0))   # chair south of table, faces +Y (north)
        ac.snap("seat_facing_neg", (0, +D/2 + 0.40, 0))   # chair north of table, faces -Y (south)


@register_asset("podium")
def build_podium():
    """Speaker's lectern. Origin at center of base, on the floor.
    Audience-facing side is +Y (front panel); speaker stands at -Y of
    the lectern.

    Snaps:
        speaker_position — ground point where the speaker stands
                           (~10 cm behind the lectern)
        front_face       — center of the audience-facing front panel
        top_surface      — center of the sloped reading surface
    """
    with AssetCollection("podium") as ac:
        ac.root = origin_empty()
        W, D, H   = 0.60, 0.40, 1.10
        SLOPE_DEG = 8     # reading surface tilts toward the speaker

        # Closed-cabinet lectern body
        box("body", (W, D, H), (0, 0, H/2))
        # Sloped reading surface, slightly oversized so the edges read
        # as a lip rather than aligned-with-body
        box("reading_surface", (W + 0.04, D + 0.04, 0.03),
            (0, 0, H + 0.015), rotation=(SLOPE_DEG, 0, 0))

        ac.snap("speaker_position", (0, -D/2 - 0.10, 0))
        ac.snap("front_face",       (0, +D/2, H/2))
        ac.snap("top_surface",      (0, 0, H))


@register_asset("character_mid_stride")
def build_character_mid_stride():
    """Standing humanoid frozen mid-stride. Used as a single-frame
    reference for walk-and-talk shots — Veo animates the walk from
    this static pose.

    Convention: walks +Y. RIGHT leg in swing phase (foot lifted and
    ahead of hip). LEFT leg planted (slightly behind hip). LEFT arm
    swung forward, RIGHT arm swung back — natural opposite-side gait.
    """
    with AssetCollection("character_mid_stride") as ac:
        ac.root = origin_empty()
        info = _torso_head_standing()

        # Asymmetric arms — opposite-side gait pattern.
        arm_specs = [
            # LEFT — swung forward (matches right leg lead)
            ((-0.21,  0.00, 1.40),
             (-0.21,  0.18, 1.19),
             (-0.18,  0.35, 1.01)),
            # RIGHT — swung back
            (( 0.21,  0.00, 1.40),
             ( 0.22, -0.10, 1.15),
             ( 0.21, -0.20, 0.96)),
        ]
        hand_l, hand_r = _build_arms(arm_specs)

        # Asymmetric legs — RIGHT leg in swing phase (lifted, ahead),
        # LEFT leg planted (just behind hip).
        leg_specs = [
            # LEFT — planted, ankle on floor, slightly behind hip
            ((-0.11, -0.05, 0.87),
             (-0.11, -0.07, 0.44),
             (-0.11, -0.18, 0.07)),
            # RIGHT — swing, knee bent forward, foot lifted off floor
            (( 0.11,  0.05, 0.87),
             ( 0.11,  0.20, 0.48),
             ( 0.11,  0.40, 0.18)),
        ]
        for side, (hip, knee, ankle) in zip(("l", "r"), leg_specs):
            _limb_cylinder(f"thigh_{side}", hip, knee, _THIGH_R,
                           material="SKIN_LIGHT")
            _limb_cylinder(f"shin_{side}",  knee, ankle, _SHIN_R,
                           material="SKIN_LIGHT")
            # Shoe ahead of ankle. For the swing foot, the shoe sits
            # in the air at ankle.z minus a small drop; for the
            # planted foot, the shoe is on the floor.
            shoe_z = max(0.03, ankle[2] - 0.04)
            box(f"shoe_{side}", (0.10, 0.27, 0.06),
                (ankle[0], ankle[1] + 0.06, shoe_z))

        _add_face_snaps(ac, info)
        ac.snap("hand_l", hand_l)
        ac.snap("hand_r", hand_r)
        # Foot snaps reflect actual stride positions.
        ac.snap("foot_l", (-0.11, -0.12, 0.0))
        ac.snap("foot_r", ( 0.11,  0.46, 0.18))


@register_asset("character_standing_aiming")
def build_character_standing_aiming():
    """Standing humanoid with the RIGHT arm extended forward in an
    aiming pose, gripping a pistol. Gun barrel points along the
    actor's facing direction (+Y by default). The hand is at
    chest-shoulder height (z≈1.62) — slightly above shoulder
    (1.53) for a natural sighted-aim posture, slightly below eye
    level (1.79).

    Used by mexican_standoff_triangular and any archetype where
    a character is actively pointing a firearm. The pistol is
    modeled as a simple grip + slide silhouette — Veo fills in
    the firearm details at render time, but the static shape
    is unmistakably gun-shaped.
    """
    with AssetCollection("character_standing_aiming") as ac:
        ac.root = origin_empty()
        info = _torso_head_standing()

        # Asymmetric arms — left at rest, right extended forward.
        arm_specs = [
            # LEFT — default rest position
            ((-0.21, 0.00, 1.40),
             (-0.23, 0.02, 1.13),
             (-0.23, 0.05, 0.85)),
            # RIGHT — extended forward, hand at sighted-aim height
            (( 0.21, 0.00, 1.40),
             ( 0.20, 0.25, 1.45),
             ( 0.18, 0.50, 1.49)),
        ]
        hand_l, hand_r = _build_arms(arm_specs)
        _build_standing_legs()

        # Pistol — grip below hand, slide forward of hand.
        # Grip is the vertical handle the hand grasps; slide is the
        # horizontal upper section extending the barrel forward.
        hx, hy, hz = hand_r
        # Grip (vertical, below the hand)
        box("pistol_grip", (0.05, 0.04, 0.12),
            (hx - 0.02, hy - 0.01, hz - 0.05))
        # Slide / barrel (horizontal, forward of the hand)
        box("pistol_slide", (0.05, 0.18, 0.04),
            (hx - 0.02, hy + 0.08, hz + 0.02))

        _add_face_snaps(ac, info)
        ac.snap("hand_l", hand_l)
        ac.snap("hand_r", hand_r)
        ac.snap("foot_l", (-0.11, 0.06, 0))
        ac.snap("foot_r", ( 0.11, 0.06, 0))
        # Aim direction snap — barrel-tip extended into the world
        ac.snap("aim", (hx, hy + 0.20, hz + 0.02))


@register_asset("character_lying_supine")
def build_character_lying_supine():
    """Standing-equivalent humanoid lying flat on back. Origin is at
    the hip pivot, designed to land on a mattress / surface (use
    seat_actor with seat_world=mattress-surface position to place).

    Convention: head extends in -Y, feet extend in +Y. Eye gaze
    direction is +Z (face up at ceiling). The bed_queen asset has
    its pillow at -Y end, so a lying actor placed at the bed's
    `center` snap with no rotation has its head land on the pillow.

    Used for sleeping, post-coital, sunbathing, massage table,
    examination couch, lying-in-state — any beat where a character
    is supine on a flat horizontal surface.

    Snaps:
        hips  — hip pivot (origin); place on surface via seat_actor
        eye   — eye position above head center (cameras target this)
        head  — head crown
        chest — top of torso (for OTS / chest framing)
        mouth — mouth position (for kiss / dialogue / breathing CU)
        foot_l, foot_r — feet (for under-covers framing)
    """
    with AssetCollection("character_lying_supine") as ac:
        ac.root = origin_empty()

        # Body laid flat. Standing dimensions are remapped:
        #   X = body width (unchanged)
        #   Y = body length head-to-toe (was standing height)
        #   Z = body thickness front-to-back (was standing depth)
        BODY_TOP_Z   = 0.22       # top of torso/pelvis (above mattress)
        HEAD_LIFT_Z  = 0.10       # pillow elevation under head
        HEAD_CTR_Z   = HEAD_LIFT_Z + _HEAD_R    # 0.24

        # Pelvis at origin (hip)
        # _PELVIS = (0.32, 0.22, 0.14): X=0.32, lying Y=0.14, Z=0.22
        box("pelvis", (0.32, 0.18, BODY_TOP_Z),
            (0, 0, BODY_TOP_Z / 2), material="CLOTHING_DARK",
            bevel=_BODY_BEVEL)

        # Torso extends in -Y (toward head) from pelvis edge
        # _TORSO = (0.38, 0.22, 0.58): X=0.38, lying Y=0.55, Z=0.22
        TORSO_Y_LEN = 0.55
        TORSO_Y_END = -0.09 - TORSO_Y_LEN    # -0.64
        box("torso", (0.38, TORSO_Y_LEN, BODY_TOP_Z),
            (0, -0.09 - TORSO_Y_LEN / 2, BODY_TOP_Z / 2),
            material="CLOTHING_DARK", bevel=_BODY_BEVEL)

        # Neck — short cylinder connecting torso end to head, with
        # slight upward angle (head is lifted by pillow)
        _limb_cylinder("neck",
                       (0, TORSO_Y_END, BODY_TOP_Z - 0.05),
                       (0, -0.74, HEAD_CTR_Z),
                       _NECK_R, material="SKIN_LIGHT")

        # Head — sphere on pillow
        HEAD_CTR_Y = -0.78
        sphere("head", _HEAD_R, (0, HEAD_CTR_Y, HEAD_CTR_Z),
               material="SKIN_LIGHT")
        _add_face_features((0, HEAD_CTR_Y, HEAD_CTR_Z), forward_axis="Z")

        # Arms relaxed at sides, lying on mattress
        for side, sx in [("l", -1), ("r", +1)]:
            _limb_cylinder(f"upper_arm_{side}",
                           (sx * 0.20, -0.55, 0.13),    # shoulder
                           (sx * 0.23, -0.20, 0.10),    # elbow
                           _UPPER_ARM_R, material="SKIN_LIGHT")
            _limb_cylinder(f"forearm_{side}",
                           (sx * 0.23, -0.20, 0.10),    # elbow
                           (sx * 0.25, +0.15, 0.08),    # hand
                           _FOREARM_R, material="SKIN_LIGHT")
            sphere(f"hand_{side}", _HAND_R,
                   (sx * 0.25, +0.15, 0.08), material="SKIN_LIGHT")

        # Legs extended along +Y (toward foot of bed)
        for side, sx in [("l", -1), ("r", +1)]:
            _limb_cylinder(f"thigh_{side}",
                           (sx * 0.10, +0.07, 0.11),    # hip
                           (sx * 0.10, +0.45, 0.10),    # knee
                           _THIGH_R, material="SKIN_LIGHT")
            _limb_cylinder(f"shin_{side}",
                           (sx * 0.10, +0.45, 0.10),    # knee
                           (sx * 0.10, +0.82, 0.07),    # ankle
                           _SHIN_R, material="SKIN_LIGHT")
            box(f"foot_{side}", (0.10, 0.18, 0.06),
                (sx * 0.10, +0.93, 0.05))

        # Snaps — eye and mouth are on the FACE (top of head when supine)
        ac.snap("hips",   (0, 0, 0))
        ac.snap("eye",    (0, HEAD_CTR_Y + 0.04, HEAD_CTR_Z + 0.10))
        ac.snap("head",   (0, HEAD_CTR_Y, HEAD_CTR_Z + _HEAD_R))
        ac.snap("chest",  (0, -0.30, BODY_TOP_Z))
        ac.snap("mouth",  (0, HEAD_CTR_Y + 0.06, HEAD_CTR_Z + 0.06))
        ac.snap("foot_l", (-0.10, +0.93, 0.08))
        ac.snap("foot_r", ( 0.10, +0.93, 0.08))


@register_asset("character_seated_at_bar")
def build_character_seated_at_bar():
    """Seated humanoid with hands resting on a ~1.10 m bar counter.

    Same silhouette as character_seated_at_table, but the hand contact
    Z is calibrated for a bar counter (1.10 m) on top of a bar stool
    (seat 0.75 m) — vs the table variant which assumes a 0.75 m dining
    table on top of a 0.45 m chair. Both arrangements have the hand
    ~0.35 m above the seat, so the local-coord hand position differs
    between the two only in the contact Z.

    Used by bar_counter_2p so actors look like they're ACTUALLY at
    the bar rather than sitting with hands in lap.
    """
    with AssetCollection("character_seated_at_bar") as ac:
        ac.root = origin_empty()
        info = _torso_head_seated()

        # Hand contact at 0.87 m above actor origin → with actor lifted
        # so hips sit on stool seat (origin at world z=0.23), the hands
        # land at world z=1.10, flush with the bar surface.
        BAR_CONTACT_Z = 0.87
        arm_specs = [
            ((-0.20, 0.06, 1.01), (-0.25, 0.32, 0.93), (-0.18, 0.58, BAR_CONTACT_Z)),
            (( 0.20, 0.06, 1.01), ( 0.25, 0.32, 0.93), ( 0.18, 0.58, BAR_CONTACT_Z)),
        ]
        hand_l, hand_r = _build_arms(arm_specs)
        _build_seated_legs()

        _add_face_snaps(ac, info)
        ac.snap("hand_l", hand_l)
        ac.snap("hand_r", hand_r)


@register_asset("character_seated_phone_call_r")
def build_character_seated_phone_call_r():
    """Seated humanoid with the RIGHT arm raised, hand near the right
    ear — phone-call posture.

    Used by intercut_phone_2p (and any other archetype that wants a
    "talking on the phone" silhouette for a seated, untabled actor).
    The left arm rests in the lap as in the standard seated pose; only
    the right arm is repositioned. The `hand_r` snap is at ear-side, so
    a phone placed on it with vertical orientation reads as held to the
    ear.
    """
    with AssetCollection("character_seated_phone_call_r") as ac:
        ac.root = origin_empty()
        info = _torso_head_seated()

        # Default left arm (lap), right arm raised to ear. Right elbow
        # bent OUT (+x) and forward (+y) to give a natural "phone-to-ear"
        # silhouette; right hand at the right side of the head, slightly
        # forward of the ear so a vertically-held phone clears the head
        # sphere (head_r=0.11, hand_r=0.05).
        arm_specs = [
            ((-0.20, 0.06, 1.01), (-0.20, 0.20, 0.80), (-0.07, 0.20, 0.59)),
            (( 0.20, 0.06, 1.01), ( 0.30, 0.10, 1.11), ( 0.21, 0.05, 1.29)),
        ]
        hand_l, hand_r = _build_arms(arm_specs)
        _build_seated_legs()

        _add_face_snaps(ac, info)
        ac.snap("hand_l", hand_l)
        ac.snap("hand_r", hand_r)


@register_asset("character_seated_at_table_phone_call_r")
def build_character_seated_at_table_phone_call_r():
    """Seated-at-table humanoid with the RIGHT arm raised to the ear.

    Left arm stays on the table (as in the default seated_at_table pose);
    right arm lifts so the right hand is at ear-side for a phone call.
    """
    with AssetCollection("character_seated_at_table_phone_call_r") as ac:
        ac.root = origin_empty()
        info = _torso_head_seated()

        TABLE_CONTACT_Z = 0.78
        arm_specs = [
            ((-0.20, 0.06, 1.01), (-0.25, 0.32, 0.85), (-0.18, 0.58, TABLE_CONTACT_Z)),
            (( 0.20, 0.06, 1.01), ( 0.30, 0.10, 1.11), ( 0.21, 0.05, 1.29)),
        ]
        hand_l, hand_r = _build_arms(arm_specs)
        _build_seated_legs()

        _add_face_snaps(ac, info)
        ac.snap("hand_l", hand_l)
        ac.snap("hand_r", hand_r)


# ===========================================================================
# REGISTRY — decorator-based registration replaced the manual dict.
# The unified BUILDERS dict is assembled here for backward compatibility.
# ===========================================================================

import bpy  # noqa: E402

# Build the unified BUILDERS dict from all registries.
# Downstream code (props_library_builder.py) imports BUILDERS from here.
from registry import ASSET_BUILDERS as BUILDERS  # noqa: E402, F811

# Trigger registration in sibling modules by importing them.
# The act of importing executes the @register_asset decorators.
try:
    import asset_builders_added  # noqa: E402, F401
except ImportError:
    pass

# Standing sets register into STANDING_SET_BUILDERS (separate registry).
# Merge them into BUILDERS so props_library_builder.py gets everything.
try:
    import standing_set_builders  # noqa: E402, F401
    from registry import STANDING_SET_BUILDERS  # noqa: E402
    BUILDERS.update(STANDING_SET_BUILDERS)
except ImportError:
    pass

