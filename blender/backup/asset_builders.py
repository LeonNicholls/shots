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

To add a new asset:
  1. Write `build_my_thing()` here.
  2. Add it to BUILDERS at the bottom.
  3. Run `props_library_builder.py`.
"""

from math import radians
from mathutils import Vector
from asset_dsl import (
    AssetCollection,
    box, cylinder, cone, sphere, torus, plane,
    four_legs, five_spoke_base,
    origin_empty,
)


# ===========================================================================
# FURNITURE
# ===========================================================================

def build_dining_table():
    """Rectangular dining table, seats 4–6. Snap points along all edges."""
    with AssetCollection("dining_table") as ac:
        W, D, H = 1.6, 0.9, 0.75
        top_t = 0.05
        top = box("top", (W, D, top_t), (0, 0, H - top_t/2))
        four_legs("table", W, D, H - top_t, leg_section=0.06, inset=0.10)

        ac.root = top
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


def build_round_cafe_table():
    with AssetCollection("round_cafe_table") as ac:
        R, H = 0.35, 0.75
        top = cylinder("top", R, 0.04, (0, 0, H - 0.02))
        cylinder("pedestal", 0.05, H - 0.04, (0, 0, (H - 0.04)/2))
        cylinder("base", 0.20, 0.03, (0, 0, 0.015))
        ac.root = top
        ac.snap("surface", (0, 0, H))
        # Two natural seat positions for an intimate two-shot.
        ac.snap("seat_A", (0, +R + 0.20, 0))
        ac.snap("seat_B", (0, -R - 0.20, 0))


def build_desk():
    with AssetCollection("desk") as ac:
        W, D, H = 1.4, 0.7, 0.75
        top_t = 0.04
        top = box("top", (W, D, top_t), (0, 0, H - top_t/2))
        # Two pedestals (drawer columns) at one end, leaving a kneehole.
        ped_w, ped_d, ped_h = 0.42, D - 0.05, H - top_t
        box("pedestal_R", (ped_w, ped_d, ped_h),
            (W/2 - ped_w/2 - 0.02, 0, ped_h/2))
        # Single back panel at the other end (thin)
        box("back_panel", (0.03, ped_d, ped_h),
            (-W/2 + 0.015, 0, ped_h/2))
        ac.root = top
        ac.snap("surface", (0, 0, H))
        ac.snap("surface_left", (-W/3, 0, H))
        ac.snap("surface_right", (+W/3, 0, H))
        # User chair faces the desk from the long open side.
        ac.snap("seat_user", (0, -D/2 - 0.45, 0))
        # Visitor seat on the opposite side.
        ac.snap("seat_visitor", (0, +D/2 + 0.45, 0))


def build_dining_chair():
    with AssetCollection("dining_chair") as ac:
        seat_z = 0.45
        seat = box("seat", (0.45, 0.45, 0.05), (0, 0, seat_z))
        box("backrest", (0.45, 0.04, 0.55),
            (0, -0.45/2 + 0.02, seat_z + 0.05/2 + 0.55/2))
        # Four legs
        for sx in (-1, +1):
            for sy in (-1, +1):
                box(f"leg_{'p' if sx>0 else 'n'}{'p' if sy>0 else 'n'}",
                    (0.04, 0.04, seat_z),
                    (sx * 0.18, sy * 0.18, seat_z/2))
        ac.root = seat
        # Hip-pivot point for a seated character (a bit forward of geometric center).
        ac.snap("seat", (0, 0.05, seat_z))
        # Shoulder-anchor / "back rest" location.
        ac.snap("back_rest", (0, -0.20, seat_z + 0.40))


def build_office_chair():
    with AssetCollection("office_chair") as ac:
        seat_z = 0.50  # height-adjustable; pick mid-range
        seat = cylinder("seat_pad", 0.24, 0.06, (0, 0, seat_z))
        five_spoke_base("base")
        # Backrest (taller than dining chair)
        box("backrest", (0.42, 0.05, 0.55),
            (0, -0.20, seat_z + 0.30))
        # Armrests
        for sx in (-1, +1):
            box(f"arm_{'L' if sx>0 else 'R'}",
                (0.05, 0.30, 0.04),
                (sx * 0.25, 0, seat_z + 0.18))
        ac.root = seat
        ac.snap("seat", (0, 0.02, seat_z))
        ac.snap("back_rest", (0, -0.18, seat_z + 0.25))


def build_armchair():
    with AssetCollection("armchair") as ac:
        W, D = 0.85, 0.85
        seat_z = 0.42
        # Cushioned seat
        seat = box("seat", (W - 0.20, D - 0.20, 0.20),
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
        ac.root = seat
        ac.snap("seat", (0, 0.05, seat_z))
        ac.snap("back_rest", (0, -D/2 + 0.20, seat_z + 0.35))


def build_sofa_3seat():
    with AssetCollection("sofa_3seat") as ac:
        W, D = 2.00, 0.90
        seat_z = 0.42
        # Seat slab
        seat = box("seat", (W - 0.20, D - 0.20, 0.20),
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
        ac.root = seat
        # Three discrete seat anchors: left, center, right
        for x, label in [(-W/3, "L"), (0, "C"), (+W/3, "R")]:
            ac.snap(f"seat_{label}", (x, 0.05, seat_z))
            ac.snap(f"back_rest_{label}", (x, -D/2 + 0.20, seat_z + 0.30))


def build_loveseat():
    with AssetCollection("loveseat") as ac:
        W, D = 1.50, 0.90
        seat_z = 0.42
        seat = box("seat", (W - 0.20, D - 0.20, 0.20),
                   (0, 0, seat_z - 0.10))
        box("backrest", (W, 0.18, 0.55),
            (0, -D/2 + 0.09, seat_z + 0.25))
        for sx in (-1, +1):
            box(f"arm_{'L' if sx>0 else 'R'}",
                (0.18, D, 0.30),
                (sx * (W/2 - 0.09), 0, seat_z + 0.05))
        box("base", (W, D, 0.10), (0, 0, 0.05))
        ac.root = seat
        ac.snap("seat_L", (-W/4, 0.05, seat_z))
        ac.snap("seat_R", (+W/4, 0.05, seat_z))


def build_bar_stool():
    with AssetCollection("bar_stool") as ac:
        seat_z = 0.75
        seat = cylinder("seat", 0.18, 0.04, (0, 0, seat_z))
        # Single central post
        cylinder("post", 0.04, seat_z, (0, 0, seat_z/2))
        # Foot ring
        torus("foot_ring", major=0.18, minor=0.015, location=(0, 0, 0.30))
        # Floor disk
        cylinder("base", 0.22, 0.03, (0, 0, 0.015))
        ac.root = seat
        ac.snap("seat", (0, 0, seat_z))


def build_bench():
    with AssetCollection("bench") as ac:
        W, D, H = 1.5, 0.40, 0.45
        seat = box("seat", (W, D, 0.05), (0, 0, H - 0.025))
        for sx in (-1, +1):
            box(f"leg_{'p' if sx>0 else 'n'}",
                (0.05, D, H),
                (sx * (W/2 - 0.10), 0, H/2))
        ac.root = seat
        # Three discrete seat positions
        for i, x in enumerate([-W/3, 0, +W/3]):
            ac.snap(f"seat_{i+1}", (x, 0, H))


def build_bed_queen():
    with AssetCollection("bed_queen") as ac:
        W, D = 1.60, 2.00
        frame_h = 0.30
        mattress_h = 0.25
        # Frame (open box)
        box("frame", (W + 0.10, D + 0.10, frame_h),
            (0, 0, frame_h/2))
        # Mattress
        mattress = box("mattress", (W, D, mattress_h),
                       (0, 0, frame_h + mattress_h/2))
        # Headboard
        box("headboard", (W + 0.10, 0.05, 0.80),
            (0, -D/2 - 0.05, 0.40))
        # Pillow placeholder (north end)
        box("pillow", (W * 0.8, 0.40, 0.10),
            (0, -D/2 + 0.30, frame_h + mattress_h + 0.05))
        ac.root = mattress
        ac.snap("pillow",       (0, -D/2 + 0.30, frame_h + mattress_h + 0.10))
        ac.snap("foot",         (0, +D/2 - 0.25, frame_h + mattress_h))
        ac.snap("center",       (0, 0, frame_h + mattress_h))
        # Bedside positions (where a person could sit on the edge)
        ac.snap("bedside_L", (-W/2 - 0.20, 0, 0.55))
        ac.snap("bedside_R", (+W/2 + 0.20, 0, 0.55))


def build_coffee_table():
    with AssetCollection("coffee_table") as ac:
        W, D, H = 1.0, 0.5, 0.45
        top_t = 0.04
        top = box("top", (W, D, top_t), (0, 0, H - top_t/2))
        four_legs("ct", W, D, H - top_t, leg_section=0.04, inset=0.06)
        ac.root = top
        ac.snap("surface", (0, 0, H))


def build_nightstand():
    with AssetCollection("nightstand") as ac:
        W, D, H = 0.40, 0.40, 0.60
        body = box("body", (W, D, H), (0, 0, H/2))
        ac.root = body
        ac.snap("surface", (0, 0, H))


def build_bookshelf():
    with AssetCollection("bookshelf") as ac:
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
        # Anchor at floor-center so spawn(location=(x, y, 0)) places the
        # bookshelf's bottom-center there, not its left wall.
        ac.root = origin_empty()
        for i in range(1, n_shelves - 1):
            z = (i / (n_shelves - 1)) * (H - shelf_t)
            ac.snap(f"shelf_{i}", (0, 0, z))


def build_kitchen_counter():
    """Generic 0.9m-tall counter — also reads as kitchen island, bar back-counter,
    reception desk, or check-in counter depending on context."""
    with AssetCollection("kitchen_counter") as ac:
        W, D, H = 1.20, 0.65, 0.90
        body = box("body", (W, D, H), (0, 0, H/2))
        # Slight overhang on top
        box("top", (W + 0.04, D + 0.04, 0.04),
            (0, 0, H + 0.02))
        ac.root = body
        ac.snap("surface", (0, 0, H + 0.04))
        # Two stool positions on the working/eating side
        ac.snap("stool_L", (-W/4, +D/2 + 0.30, 0))
        ac.snap("stool_R", (+W/4, +D/2 + 0.30, 0))


# ===========================================================================
# ARCHITECTURAL
# ===========================================================================

def build_doorway():
    """Free-standing doorway frame (no door leaf). The asset's origin is the
    threshold center on the floor."""
    with AssetCollection("doorway") as ac:
        W, H = 0.90, 2.05
        frame_t = 0.04
        wall_t = 0.10
        # Two side jambs and a header — built as a thick "U" so it reads as
        # a piece of wall with a hole rather than a free-floating frame.
        # Side jambs
        for sx in (-1, +1):
            box(f"jamb_{'L' if sx<0 else 'R'}",
                (frame_t, wall_t, H),
                (sx * (W/2 + frame_t/2), 0, H/2))
        # Header
        header = box("header", (W + 2*frame_t, wall_t, 0.20),
            (0, 0, H + 0.10))
        # Wall stub on each side (so it composites into a wall cleanly)
        for sx in (-1, +1):
            box(f"wall_stub_{'L' if sx<0 else 'R'}",
                (0.30, wall_t, H + 0.20),
                (sx * (W/2 + frame_t + 0.15), 0, (H + 0.20)/2))
        ac.root = header
        ac.snap("threshold", (0, 0, 0))     # walk-through point
        ac.snap("hinge_L",   (-W/2, 0, 0))  # for attaching a door leaf
        ac.snap("hinge_R",   (+W/2, 0, 0))


def build_door_leaf():
    """A single door panel, hinged at its left edge. Pair with `doorway`'s
    `hinge_L` snap point and parent."""
    with AssetCollection("door_leaf") as ac:
        W, H, T = 0.86, 2.00, 0.04
        # Panel — origin at the hinge edge so rotating around its local Z opens it.
        leaf = box("leaf", (W, T, H), (W/2, 0, H/2))
        # Knob
        sphere("knob", 0.025, (W - 0.08, T/2 + 0.025, H/2))
        ac.root = leaf
        ac.snap("hinge", (0, 0, 0))
        ac.snap("knob",  (W - 0.08, T/2, H/2))
        ac.snap("open_a_jar", (0, 0, 0))   # rotate root by ~30° around z


def build_window():
    """Wall-mounted window. Origin sits at the wall surface (interior side)
    at floor level."""
    with AssetCollection("window") as ac:
        W, H = 1.20, 1.40
        sill_z = 1.00
        wall_t = 0.10
        box("header", (W, wall_t, 0.06), (0, 0, sill_z + H + 0.03))
        sill = box("sill", (W + 0.10, wall_t + 0.04, 0.06), (0, 0, sill_z - 0.03))
        for sx in (-1, +1):
            box(f"stile_{'L' if sx<0 else 'R'}",
                (0.06, wall_t, H),
                (sx * (W/2 - 0.03), 0, sill_z + H/2))
        # Glass plane
        box("glass", (W - 0.12, 0.005, H - 0.12),
            (0, 0, sill_z + H/2))
        ac.root = sill
        ac.snap("sill",   (0, 0, sill_z))
        ac.snap("center", (0, 0, sill_z + H/2))


def build_staircase():
    """A straight run of stairs with a fixed step count. Origin at the bottom-front."""
    with AssetCollection("staircase") as ac:
        n_steps = 12
        rise = 0.18
        run = 0.28
        width = 1.10
        for i in range(n_steps):
            box(f"step_{i:02d}",
                (width, run, rise),
                (0, run/2 + i * run, rise/2 + i * rise))
        # Side stringers
        for sx in (-1, +1):
            box(f"stringer_{'L' if sx<0 else 'R'}",
                (0.04, n_steps * run, n_steps * rise),
                (sx * (width/2 - 0.02), n_steps * run / 2, n_steps * rise / 2))
        # Anchor at bottom-front-center (in front of the first step) so the
        # staircase places naturally with its base at the spawn position.
        ac.root = origin_empty()
        ac.snap("bottom_step", (0, 0, 0))
        ac.snap("top_step",    (0, n_steps * run, n_steps * rise))
        ac.snap("midpoint",    (0, n_steps * run / 2, n_steps * rise / 2))


def build_pillar():
    with AssetCollection("pillar") as ac:
        H = 3.0
        shaft = cylinder("shaft", 0.15, H - 0.10, (0, 0, H/2))
        # Square plinth and capital
        box("plinth",  (0.40, 0.40, 0.05), (0, 0, 0.025))
        box("capital", (0.40, 0.40, 0.05), (0, 0, H - 0.025))
        ac.root = shaft
        ac.snap("base", (0, 0, 0))


def build_fireplace():
    with AssetCollection("fireplace") as ac:
        W, D, H = 1.40, 0.40, 1.20
        # Outer block
        body = box("body", (W, D, H), (0, 0, H/2))
        # Firebox cavity (visible as a darker recessed box; the geometry is
        # just a smaller box pushed in — readable from the front).
        box("firebox", (W * 0.6, D - 0.05, H * 0.6),
            (0, +D/2 - (D - 0.05)/2, H * 0.4))
        # Mantel
        box("mantel", (W + 0.10, D + 0.10, 0.05),
            (0, 0, H + 0.025))
        ac.root = body
        ac.snap("mantel",  (0, 0, H + 0.05))
        ac.snap("hearth",  (0, D/2 + 0.10, 0))   # standing-in-front-of point
        # A framed-photo position on the mantel
        ac.snap("mantel_center", (0, 0, H + 0.05))


# ===========================================================================
# HAND PROPS
# ===========================================================================

def _grip_at(ac, location):
    """Standard hand-grip snap point."""
    ac.snap("grip", location)


def build_drinking_glass():
    with AssetCollection("drinking_glass") as ac:
        R, H = 0.035, 0.10
        body = cylinder("body", R, H, (0, 0, H/2))
        ac.root = body
        ac.snap("top",    (0, 0, H))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, H * 0.5))


def build_wine_glass():
    with AssetCollection("wine_glass") as ac:
        # Foot, stem, bowl
        cylinder("foot", 0.040, 0.005, (0, 0, 0.0025))
        cylinder("stem", 0.005, 0.10, (0, 0, 0.05))
        bowl = cone("bowl", radius_bottom=0.005, radius_top=0.035, height=0.08,
             location=(0, 0, 0.14))
        ac.root = bowl
        ac.snap("top",    (0, 0, 0.18))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.07))   # stem grip


def build_coffee_mug():
    with AssetCollection("coffee_mug") as ac:
        R, H = 0.04, 0.10
        body = cylinder("body", R, H, (0, 0, H/2))
        # Handle: a torus on the side, oriented vertically
        torus("handle", major=0.035, minor=0.005,
              location=(R + 0.025, 0, H/2),
              rotation=(0, 90, 0))
        ac.root = body
        ac.snap("top",    (0, 0, H))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (R + 0.025, 0, H/2))


def build_bottle():
    with AssetCollection("bottle") as ac:
        # Main body, shoulder, neck, cap
        body = cylinder("body",     0.0375, 0.20, (0, 0, 0.10))
        cone("shoulder", radius_bottom=0.0375, radius_top=0.012, height=0.05,
             location=(0, 0, 0.225))
        cylinder("neck",     0.012, 0.06, (0, 0, 0.28))
        cylinder("cap",      0.014, 0.02, (0, 0, 0.32))
        ac.root = body
        ac.snap("top",    (0, 0, 0.33))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.10))


def build_plate():
    with AssetCollection("plate") as ac:
        body = cylinder("body", 0.125, 0.012, (0, 0, 0.006))
        ac.root = body
        ac.snap("top", (0, 0, 0.012))


def build_cake():
    with AssetCollection("cake") as ac:
        body = cylinder("body", 0.08, 0.05, (0, 0, 0.025))
        ac.root = body
        ac.snap("top",    (0, 0, 0.05))
        ac.snap("bottom", (0, 0, 0))


def build_book():
    with AssetCollection("book") as ac:
        body = box("body", (0.15, 0.22, 0.03), (0, 0, 0.015))
        ac.root = body
        ac.snap("top",    (0, 0, 0.03))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.015))


def build_letter_envelope():
    with AssetCollection("letter_envelope") as ac:
        body = box("body", (0.16, 0.11, 0.005), (0, 0, 0.0025))
        ac.root = body
        ac.snap("top",    (0, 0, 0.005))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.0025))


def build_phone_mobile():
    with AssetCollection("phone_mobile") as ac:
        body = box("body", (0.07, 0.15, 0.01), (0, 0, 0.005))
        ac.root = body
        ac.snap("top",    (0, 0, 0.01))
        ac.snap("bottom", (0, 0, 0))
        _grip_at(ac, (0, 0, 0.005))


def build_laptop():
    """Laptop, open at ~110°. Origin at the back-edge hinge on the surface."""
    with AssetCollection("laptop") as ac:
        # Base (closed-end of the hinge faces +Y)
        base = box("base", (0.32, 0.22, 0.015),
                   (0, -0.11, 0.0075))
        # Lid — built as a flat panel, then rotated around the hinge.
        # We pre-rotate by 70° backward (110° from closed) around X.
        box("lid", (0.32, 0.22, 0.010),
            (0, -0.11, 0.005),
            rotation=(70, 0, 0))
        # Move lid up so its hinge edge sits at origin Y=0, Z=0.015
        # (Easier: leave geometry as-is; the snap points encode the right anchor.)
        ac.root = base
        ac.snap("hinge",   (0, 0, 0.015))
        ac.snap("keyboard", (0, -0.11, 0.020))
        ac.snap("screen_center", (0, -0.07, 0.20))


def build_handgun():
    """Generic pistol silhouette. No mechanical accuracy intended — this is
    a blocking placeholder for hand pose registration."""
    with AssetCollection("handgun") as ac:
        # Slide
        slide = box("slide",  (0.18, 0.03, 0.04), (0, 0, 0.03))
        # Grip (rotated wedge)
        box("grip",   (0.04, 0.03, 0.12),
            (-0.06, 0, -0.045), rotation=(0, -10, 0))
        # Trigger guard
        box("guard",  (0.04, 0.025, 0.025),
            (-0.03, 0, -0.005))
        ac.root = slide
        _grip_at(ac, (-0.06, 0, 0.0))    # where the hand wraps the grip
        ac.snap("muzzle", (0.09, 0, 0.03))


def build_keys_on_ring():
    with AssetCollection("keys_on_ring") as ac:
        ring = torus("ring", major=0.020, minor=0.002, location=(0, 0, 0.002))
        # Two keys hanging off
        box("key_1", (0.005, 0.025, 0.045), (0.012, 0, -0.020))
        box("key_2", (0.005, 0.025, 0.040), (-0.012, 0.005, -0.018))
        ac.root = ring
        _grip_at(ac, (0, 0, 0.0))
        ac.snap("top", (0, 0, 0.005))


def build_framed_photo():
    """Standing 5×7 framed photo for mantels and desks."""
    with AssetCollection("framed_photo") as ac:
        W, H, T = 0.18, 0.13, 0.02
        body = box("body", (W, T, H), (0, 0, H/2))
        # Stand (a small triangular leg behind)
        box("stand", (0.04, 0.04, 0.08),
            (0, T/2 + 0.02, 0.04), rotation=(15, 0, 0))
        ac.root = body
        ac.snap("bottom", (0, 0, 0))
        ac.snap("center", (0, 0, H/2))


# ===========================================================================
# VEHICLES (lean inventory)
# ===========================================================================

def build_sedan():
    """Generic 4-door sedan silhouette. Origin at ground center."""
    with AssetCollection("sedan") as ac:
        L, W, H_low, H_high = 4.7, 1.8, 1.2, 0.5
        # Body lower (boxy chassis)
        chassis = box("chassis", (L, W, H_low - 0.3), (0, 0, 0.35))
        # Wheels (visual placeholders — not geometric circles, just stubs)
        for sx in (-1, +1):
            for sy_label, sy in [("front", +1), ("rear", -1)]:
                cylinder(f"wheel_{sy_label}_{'L' if sx>0 else 'R'}",
                         0.32, 0.20,
                         (sy * (L/2 - 0.85), sx * (W/2 - 0.05), 0.32),
                         rotation=(0, 90, 0))
        # Greenhouse (cabin) — a smaller box on top
        box("cabin", (L * 0.55, W - 0.15, H_high),
            (0, 0, H_low + H_high/2 - 0.15))
        ac.root = chassis
        # Doors
        ac.snap("door_driver",     (-W/2, +0.4, 0.5))
        ac.snap("door_passenger",  (+W/2, +0.4, 0.5))
        ac.snap("door_rear_L",     (-W/2, -0.4, 0.5))
        ac.snap("door_rear_R",     (+W/2, -0.4, 0.5))
        # In-cabin seat positions (used to anchor characters when paired
        # with the `car_interior_front` asset — see below).
        ac.snap("seat_driver",     (-0.4, +0.4, 0.5))
        ac.snap("seat_passenger",  (+0.4, +0.4, 0.5))
        ac.snap("hood_center",     (0, +L/2 - 0.5, H_low - 0.2))


def build_car_interior_front():
    """Just the front-cabin geometry: dashboard + 2 seats + steering wheel +
    windshield frame. Useful for in-car dialogue scenes — much higher value
    than the exterior."""
    with AssetCollection("car_interior_front") as ac:
        # Floor pan
        floor = box("floor", (1.6, 1.2, 0.02), (0, 0, 0.01))
        # Dashboard
        box("dashboard", (1.6, 0.30, 0.20),
            (0, +0.6, 0.55))
        # Two seats (driver-left)
        for sx, label in [(-0.40, "driver"), (+0.40, "passenger")]:
            # Seat base
            box(f"seat_{label}_base", (0.50, 0.50, 0.08),
                (sx, -0.10, 0.45))
            # Seat back
            box(f"seat_{label}_back", (0.50, 0.10, 0.65),
                (sx, -0.30, 0.78))
        # Steering wheel (driver side)
        torus("steering_wheel", major=0.18, minor=0.012,
              location=(-0.40, +0.42, 0.70),
              rotation=(70, 0, 0))
        # Windshield frame (a thin trapezoid suggested by a tilted plane)
        box("windshield_frame", (1.6, 0.02, 0.65),
            (0, +0.78, 1.05), rotation=(60, 0, 0))
        ac.root = floor
        ac.snap("seat_driver",    (-0.40, -0.10, 0.55))
        ac.snap("seat_passenger", (+0.40, -0.10, 0.55))
        ac.snap("steering_grip",  (-0.40, +0.42, 0.70))


# ===========================================================================
# OUTDOOR
# ===========================================================================

def build_streetlamp():
    with AssetCollection("streetlamp") as ac:
        H = 4.5
        cylinder("base",  0.15, 0.10, (0, 0, 0.05))
        post = cylinder("post", 0.05, H, (0, 0, H/2))
        # Lamp head: a small box at the top
        box("head", (0.30, 0.20, 0.20), (0, 0, H + 0.10))
        ac.root = post
        ac.snap("light_source", (0, 0, H + 0.10))


def build_tree_deciduous():
    with AssetCollection("tree_deciduous") as ac:
        H_trunk = 1.5
        trunk = cylinder("trunk", 0.15, H_trunk, (0, 0, H_trunk/2))
        sphere("canopy", 1.4, (0, 0, H_trunk + 1.0))
        ac.root = trunk
        ac.snap("base", (0, 0, 0))


# ===========================================================================
# REGISTRY
# ===========================================================================

# Order matters only for diagnostic print — assets are independent.
BUILDERS = {
    # Furniture
    "dining_table":     build_dining_table,
    "round_cafe_table": build_round_cafe_table,
    "desk":             build_desk,
    "dining_chair":     build_dining_chair,
    "office_chair":     build_office_chair,
    "armchair":         build_armchair,
    "sofa_3seat":       build_sofa_3seat,
    "loveseat":         build_loveseat,
    "bar_stool":        build_bar_stool,
    "bench":            build_bench,
    "bed_queen":        build_bed_queen,
    "coffee_table":     build_coffee_table,
    "nightstand":       build_nightstand,
    "bookshelf":        build_bookshelf,
    "kitchen_counter":  build_kitchen_counter,

    # Architectural
    "doorway":          build_doorway,
    "door_leaf":        build_door_leaf,
    "window":           build_window,
    "staircase":        build_staircase,
    "pillar":           build_pillar,
    "fireplace":        build_fireplace,

    # Hand props
    "drinking_glass":   build_drinking_glass,
    "wine_glass":       build_wine_glass,
    "coffee_mug":       build_coffee_mug,
    "bottle":           build_bottle,
    "plate":            build_plate,
    "cake":             build_cake,
    "book":             build_book,
    "letter_envelope":  build_letter_envelope,
    "phone_mobile":     build_phone_mobile,
    "laptop":           build_laptop,
    "handgun":          build_handgun,
    "keys_on_ring":     build_keys_on_ring,
    "framed_photo":     build_framed_photo,

    # Vehicles
    "sedan":               build_sedan,
    "car_interior_front":  build_car_interior_front,

    # Outdoor
    "streetlamp":       build_streetlamp,
    "tree_deciduous":   build_tree_deciduous,
}


# Late import so `bpy` is available when the module loads inside Blender.
import bpy  # noqa: E402
