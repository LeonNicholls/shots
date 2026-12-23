"""
asset_builders_added.py
=======================

Builders for the 19 assets that the archetype library asks for but the
existing props library doesn't provide. These were identified by diffing
`grep 'append_asset.*"<id>"' archetypes/*.py` against the manifest of
`props_library.blend`.

Conventions follow `asset_builders.py`:
  - origin at floor-contact point (or wall-anchor for architectural)
  - snap points named for runtime queries the archetypes actually do
  - geometry built from primitives in `asset_dsl`

Two snap-name contracts are non-negotiable, because they're queried by
archetype code:
  - `couch` and `park_bench` must expose `seat_left` and `seat_right`
    (the archetypes call `snap_world(furniture, "seat_left")`)
  - `bed` must expose `seat` for the bed-edge sitting pose
    (intercut_phone uses `seat_actor(actor, bed, ...)` which queries `seat`)

Everything else just needs a plausible snap surface.
"""

from asset_dsl import (
    AssetCollection,
    box, cylinder, cone, sphere, torus, plane,
    four_legs, five_spoke_base,
    origin_empty,
)
from registry import register_asset


# ===========================================================================
# FURNITURE — seating
# ===========================================================================

@register_asset("couch")
def build_couch():
    """3-seater couch with NAMED LEFT/RIGHT seat anchors. Distinct from
    `sofa_3seat` (which uses seat_L/seat_C/seat_R) because the couch-
    adjacent archetype needs a 2-person seating anchored at the
    cushion-pair scale (left half of couch, right half of couch),
    not three discrete spots."""
    with AssetCollection("couch") as ac:
        ac.root = origin_empty()
        W, D = 2.10, 0.95
        seat_z = 0.42
        # Base / under-cushion frame
        box("base", (W, D, 0.10), (0, 0, 0.05))
        # Seat slab (slightly inset)
        box("seat", (W - 0.20, D - 0.20, 0.20),
            (0, 0, seat_z - 0.10))
        # Backrest (along south edge — same convention as sofa_3seat)
        box("backrest", (W, 0.20, 0.55),
            (0, -D/2 + 0.10, seat_z + 0.25))
        # Arms
        for sx in (-1, +1):
            box(f"arm_{'L' if sx<0 else 'R'}",
                (0.20, D, 0.32),
                (sx * (W/2 - 0.10), 0, seat_z + 0.06))
        # NAMED seat anchors — left half of couch, right half of couch
        # (each anchor is at the center of its half, slightly forward of
        # the back to put the actor's hips where a person would actually
        # sit, not pressed against the backrest).
        ac.snap("seat_left",  (-W/4, 0.05, seat_z))
        ac.snap("seat_right", (+W/4, 0.05, seat_z))


@register_asset("park_bench")
def build_park_bench():
    """Outdoor 2-person bench with NAMED LEFT/RIGHT seat anchors.
    Distinct from `bench` (3-seater with seat_1/seat_2/seat_3): the park
    bench archetype is two people side-by-side and queries
    `seat_left`/`seat_right` directly."""
    with AssetCollection("park_bench") as ac:
        ac.root = origin_empty()
        W, D, seat_h = 1.50, 0.45, 0.45
        # Seat slats — three thin slats span the width
        for i, y in enumerate([-D/2 + 0.05, 0, D/2 - 0.05]):
            box(f"slat_{i}", (W, 0.10, 0.04),
                (0, y, seat_h - 0.02))
        # Back slats (lean slightly back, but flat is fine for our
        # block-out fidelity)
        for i, z in enumerate([seat_h + 0.10, seat_h + 0.30]):
            box(f"backslat_{i}", (W, 0.06, 0.08),
                (0, -D/2 + 0.03, z))
        # Cast-iron-style end frames
        for sx in (-1, +1):
            box(f"end_frame_{'L' if sx<0 else 'R'}",
                (0.05, D, seat_h + 0.45),
                (sx * (W/2 - 0.025), 0, (seat_h + 0.45)/2))
        # NAMED 2-person seat anchors
        ac.snap("seat_left",  (-W/4, 0.05, seat_h))
        ac.snap("seat_right", (+W/4, 0.05, seat_h))


@register_asset("bed")
def build_bed():
    """Standard double bed. Same silhouette as `bed_queen` but exposes a
    `seat` snap on the EDGE of the mattress (for sitting on the side of
    the bed — the intercut_phone archetype does exactly this).

    Origin at floor-center; head of bed at -Y by convention so yaw=180
    rotates head to world +Y if needed."""
    with AssetCollection("bed") as ac:
        ac.root = origin_empty()
        W, D = 1.60, 2.00
        frame_h = 0.30
        mattress_h = 0.25
        # Frame
        box("frame", (W + 0.10, D + 0.10, frame_h),
            (0, 0, frame_h/2))
        # Mattress
        box("mattress", (W, D, mattress_h),
            (0, 0, frame_h + mattress_h/2))
        # Headboard (south end)
        box("headboard", (W + 0.10, 0.05, 0.80),
            (0, -D/2 - 0.05, 0.40))
        # Pillows at north head end... wait, headboard at -Y; head is at -Y.
        # Pillow goes near headboard.
        box("pillow_block", (W * 0.85, 0.40, 0.10),
            (0, -D/2 + 0.30, frame_h + mattress_h + 0.05))
        # Snap conventions
        mattress_top_z = frame_h + mattress_h
        ac.snap("pillow",     (0, -D/2 + 0.30, mattress_top_z + 0.10))
        ac.snap("foot",       (0, +D/2 - 0.25, mattress_top_z))
        ac.snap("center",     (0, 0, mattress_top_z))
        # `seat` — the edge of the bed where someone would naturally sit
        # while talking on a phone (intercut_phone use case). East edge
        # by default; the archetype can yaw the bed if the other edge is
        # needed.
        ac.snap("seat",       (+W/2 - 0.10, 0, mattress_top_z))
        ac.snap("bedside_L",  (-W/2 - 0.20, 0, 0.55))
        ac.snap("bedside_R",  (+W/2 + 0.20, 0, 0.55))


# ===========================================================================
# FURNITURE — tables
# ===========================================================================

@register_asset("dining_table_long")
def build_dining_table_long():
    """Rectangular table seating up to 6 (3 per long side). Distinct from
    `dining_table` (which is 4-seat, head-and-foot oriented).

    Convention: long axis runs along Y (north–south). Six numbered side
    seats: 3 on the +X (east) side, 3 on the -X (west) side. Optional
    end seats (head/foot) at +Y and -Y."""
    with AssetCollection("dining_table_long") as ac:
        ac.root = origin_empty()
        W, D, H = 1.00, 2.40, 0.74
        top_t = 0.04
        # Top
        box("top", (W, D, top_t), (0, 0, H - top_t/2))
        # Four legs near the corners
        four_legs("dtl", W, D, H - top_t, leg_section=0.06, inset=0.10)
        # Surface anchor (center of table, on the surface)
        ac.snap("surface", (0, 0, H))
        # Side seat anchors — east side (+X)
        for i, y in enumerate([-D/3, 0, +D/3]):
            ac.snap(f"seat_E{i+1}", (+W/2 + 0.30, y, 0))
            ac.snap(f"seat_W{i+1}", (-W/2 - 0.30, y, 0))
        # End seats
        ac.snap("seat_N", (0, +D/2 + 0.30, 0))
        ac.snap("seat_S", (0, -D/2 - 0.30, 0))


@register_asset("small_table")
def build_small_table():
    """Small two-person side / interview table. Smaller than dining_table
    (1.2×0.8 m vs 1.4×0.9 m). Used for the interview_table archetype
    where the recorder/notepad sit between subject and interviewer."""
    with AssetCollection("small_table") as ac:
        ac.root = origin_empty()
        W, D, H = 1.10, 0.70, 0.74
        top_t = 0.03
        box("top", (W, D, top_t), (0, 0, H - top_t/2))
        four_legs("st", W, D, H - top_t, leg_section=0.04, inset=0.06)
        ac.snap("surface", (0, 0, H))


@register_asset("overbed_table")
def build_overbed_table():
    """The wheeled tray that rolls over a hospital bed. C-shaped base
    (offset post + foot) so it can swing IN over the mattress. Tray sits
    at 0.95 m, clearing the hospital_bed mattress (which tops out at
    z=0.85) by 10 cm.

    Origin at the foot-base center. The tray surface is offset in +Y
    (away from the post) so when the asset is placed beside a bed, the
    surface extends over the mattress."""
    with AssetCollection("overbed_table") as ac:
        ac.root = origin_empty()
        tray_h = 0.95   # 10cm above hospital_bed mattress (z=0.85)
        tray_w, tray_d = 0.80, 0.45
        # Foot base — narrow rectangle parallel to the bed's long axis
        box("foot_base", (0.06, 0.50, 0.03), (0, 0, 0.015))
        # Vertical post (offset to one side, leaving the +Y direction
        # clear for the tray to extend over the bed)
        post_x_offset = 0.0
        cylinder("post", 0.025, tray_h - 0.03,
                 (post_x_offset, 0, (tray_h - 0.03)/2 + 0.03))
        # Horizontal arm projects in +Y (toward the bed)
        box("arm", (0.04, tray_d, 0.04),
            (post_x_offset, tray_d/2, tray_h - 0.04))
        # Tray top — extends over the bed
        box("tray", (tray_w, tray_d, 0.02),
            (post_x_offset, tray_d/2, tray_h - 0.01))
        ac.snap("surface", (post_x_offset, tray_d/2, tray_h))
        ac.snap("base",    (0, 0, 0))


# ===========================================================================
# FURNITURE — storage / accessories
# ===========================================================================

@register_asset("coat_rack")
def build_coat_rack():
    """Standing coat rack — central post, splayed feet, hooks at top.
    Used in threshold_2p as a domestic foyer marker (someone hangs their
    coat as they enter / takes it back as they leave)."""
    with AssetCollection("coat_rack") as ac:
        ac.root = origin_empty()
        H = 1.80
        # Post
        cylinder("post", 0.025, H, (0, 0, H/2))
        # Three splayed feet (Y-shaped base in plan view)
        for i in range(3):
            angle_rad = i * (2 * 3.14159 / 3)
            from math import sin, cos
            x = 0.18 * cos(angle_rad)
            y = 0.18 * sin(angle_rad)
            box(f"foot_{i}", (0.04, 0.36, 0.03),
                (x/2, y/2, 0.015),
                rotation=(0, 0, i * 120))
        # Hook cluster at top — four short arms radiating
        for i in range(4):
            angle_deg = i * 90
            cylinder(f"hook_{i}", 0.012, 0.12,
                     (0, 0, H - 0.05),
                     rotation=(0, 90, angle_deg))
        # Knob cap
        sphere("knob", 0.04, (0, 0, H + 0.02))
        ac.snap("base", (0, 0, 0))
        ac.snap("top",  (0, 0, H))


@register_asset("throw_pillow")
def build_throw_pillow():
    """Decorative cushion. Small soft block. Sits on couches / beds as
    dressing — not a hero prop, just adds visual texture.

    Origin at floor-contact (bottom-center); typical placement is to set
    location.z = surface_z (couch seat or bed mattress)."""
    with AssetCollection("throw_pillow") as ac:
        ac.root = origin_empty()
        W, D, T = 0.45, 0.45, 0.15
        box("body", (W, D, T), (0, 0, T/2))
        ac.snap("top",    (0, 0, T))
        ac.snap("bottom", (0, 0, 0))


@register_asset("centerpiece_platter")
def build_centerpiece_platter():
    """Decorative low platter for the center of a long dining table —
    flowers, fruit, candles. Just a wide flat disk shape with a low
    rim. No snap needed beyond the surface anchor."""
    with AssetCollection("centerpiece_platter") as ac:
        ac.root = origin_empty()
        # Wide, low oval-ish platter
        cylinder("dish", 0.30, 0.04, (0, 0, 0.02))
        # Inner well (visual rim)
        cylinder("well", 0.27, 0.02, (0, 0, 0.04))
        # A small cluster of "stuff" on top to imply contents
        sphere("contents", 0.08, (0, 0, 0.10))
        ac.snap("top",    (0, 0, 0.10))
        ac.snap("bottom", (0, 0, 0))


# ===========================================================================
# ARCHITECTURAL — door system
# ===========================================================================

@register_asset("door_frame")
def build_door_frame():
    """Door frame opening — jambs + header, no leaf. Same role as
    `doorway` but exposed under the name the threshold archetype asks
    for. Header at the top creates the silhouette of an opening in a
    wall.

    Origin at the threshold (floor center of opening)."""
    with AssetCollection("door_frame") as ac:
        ac.root = origin_empty()
        W, H = 0.92, 2.05
        frame_t = 0.05
        wall_t = 0.10
        # Jambs (sides)
        for sx in (-1, +1):
            box(f"jamb_{'L' if sx<0 else 'R'}",
                (frame_t, wall_t, H),
                (sx * (W/2 + frame_t/2), 0, H/2))
        # Header
        box("header", (W + 2*frame_t, wall_t, frame_t),
            (0, 0, H + frame_t/2))
        # Threshold strip on the floor
        box("threshold_strip", (W, wall_t, 0.02),
            (0, 0, 0.01))
        # Wall stubs flanking the frame so the opening reads as cut
        # into a wall, not floating
        for sx in (-1, +1):
            box(f"wall_stub_{'L' if sx<0 else 'R'}",
                (0.40, wall_t, H + frame_t),
                (sx * (W/2 + frame_t + 0.20), 0, (H + frame_t)/2))
        ac.snap("threshold", (0, 0, 0))
        ac.snap("center",    (0, 0, H/2))
        ac.snap("hinge_L",   (-W/2, 0, 0))
        ac.snap("hinge_R",   (+W/2, 0, 0))


@register_asset("door")
def build_door():
    """Door leaf — a simple slab with a knob. Same shape as `door_leaf`
    but exposed under the name the threshold archetype asks for.

    Origin at the hinge edge (so rotating around z swings the door
    open). Place at a door_frame's hinge_L or hinge_R snap."""
    with AssetCollection("door") as ac:
        ac.root = origin_empty()
        W, H, T = 0.86, 2.00, 0.04
        # Leaf — extends in +X from hinge at origin
        box("leaf", (W, T, H), (W/2, 0, H/2))
        # Knob
        sphere("knob", 0.03, (W - 0.10, T/2 + 0.03, H/2 - 0.05))
        # Knob backplate
        cylinder("knob_plate", 0.05, 0.005,
                 (W - 0.10, T/2 + 0.005, H/2 - 0.05),
                 rotation=(90, 0, 0))
        ac.snap("hinge", (0, 0, 0))
        ac.snap("knob",  (W - 0.10, T/2, H/2 - 0.05))


# ===========================================================================
# OUTDOOR / URBAN
# ===========================================================================

@register_asset("car_proxy")
def build_car_proxy():
    """Simple box-based vehicle for archetype blocking.
    Length: 4.5m, Width: 1.8m, Height: 1.55m.
    Standard orientation: +Y is front (windshield), -X is driver side."""
    with AssetCollection("car_proxy") as ac:
        ac.root = origin_empty()
        L, W, H_total = 4.5, 1.8, 1.55
        wheel_r = 0.35
        chassis_h = 0.40
        cabin_h = H_total - chassis_h # 1.15m
        cabin_l = 2.6
        
        # Main body (chassis): Width=X, Length=Y
        box("chassis", (W, L, chassis_h), (0, 0, chassis_h/2))
        
        # Cabin (upper part): shifted slightly toward rear (-Y)
        # Height is increased to 1.15m to ensure heads don't clip.
        box("cabin", (W * 0.95, cabin_l, cabin_h), (0, -0.2, chassis_h + cabin_h/2))

        # Hood (front part) - gives it a car silhouette
        hood_l = 1.2
        box("hood", (W * 0.9, hood_l, 0.25), (0, L/2 - hood_l/2, chassis_h + 0.125))
        
        # Trunk (rear part)
        trunk_l = 0.8
        box("trunk", (W * 0.9, trunk_l, 0.20), (0, -L/2 + trunk_l/2, chassis_h + 0.10))
        
        # Wheels
        wheelbase_y = 1.5
        track_x = W/2 - 0.1
        for sy in (-wheelbase_y, wheelbase_y):
            for sx in (-track_x, track_x):
                cylinder(f"wheel_{'p' if sx>0 else 'n'}{'p' if sy>0 else 'n'}",
                         wheel_r, 0.25, (sx, sy, wheel_r),
                         rotation=(0, 90, 0)) # Axle along X
        
        # Driver seat (interior) - approx position (LHD: -X side, +Y half)
        # Sitting on the chassis top
        seat_x, seat_y = -0.45, 0.4
        ac.snap("seat_driver", (seat_x, seat_y, chassis_h)) 
        
        # Window (driver side) - for Actor B to lean toward
        ac.snap("window_driver", (-W/2, seat_y, chassis_h + 0.7))


@register_asset("headstone")
def build_headstone():
    """Graveyard headstone proxy.
    Origin at floor-center of the base.
    Convention: faces +Y (the inscription is on the +Y face, grave mound extends +Y)."""
    with AssetCollection("headstone") as ac:
        ac.root = origin_empty()
        W, D, H = 0.7, 0.15, 0.9
        base_w, base_d, base_h = 0.9, 0.25, 0.15
        
        # Base
        box("base", (base_w, base_d, base_h), (0, 0, base_h/2))
        
        # Main slab
        box("slab", (W, D, H - base_h), (0, 0, base_h + (H - base_h)/2))
        
        # Curved arch top
        cylinder("arch", W/2, D, (0, 0, H), rotation=(90, 0, 0))
        
        # Dirt mound (the grave itself) extending in +Y
        grave_l = 2.0
        grave_w = 1.0
        # Mound is low, placed in front (+Y)
        box("grave_mound", (grave_w, grave_l, 0.1), (0, base_d/2 + grave_l/2, 0.05))
        
        # Snaps
        ac.snap("inscription", (0, D/2, H * 0.7))
        ac.snap("grave_center", (0, base_d/2 + grave_l/2, 0))
        ac.snap("top", (0, 0, H + W/2))

@register_asset("dumpster")
def build_dumpster():
    """Industrial dumpster for alleyways.
    Origin at floor-center. Convention: faces +Y (the side you open the lid from)."""
    with AssetCollection("dumpster") as ac:
        ac.root = origin_empty()
        W, D, H = 2.0, 1.2, 1.4
        
        # Base/body
        box("body", (W, D, H), (0, 0, H/2))
        
        # Angled lids (simplified as a slightly tilted box on top, or just flat for proxy)
        box("lid", (W + 0.1, D + 0.1, 0.05), (0, 0, H + 0.025), rotation=(5, 0, 0))
        
        # Wheels
        wheel_r = 0.1
        for sx in (-1, 1):
            for sy in (-1, 1):
                cylinder(f"wheel_{'p' if sx>0 else 'n'}{'p' if sy>0 else 'n'}",
                         wheel_r, 0.1, 
                         (sx * (W/2 - 0.2), sy * (D/2 - 0.2), wheel_r),
                         rotation=(0, 90, 0))
                         
        ac.snap("front", (0, D/2, H/2))
        ac.snap("top", (0, 0, H + 0.1))

@register_asset("tree")
def build_tree():
    """Generic tree — round canopy on a trunk. Identical silhouette to
    `tree_deciduous` but exposed under the name the bench_park archetype
    asks for."""
    with AssetCollection("tree") as ac:
        ac.root = origin_empty()
        H_trunk = 1.6
        cylinder("trunk", 0.16, H_trunk, (0, 0, H_trunk/2))
        sphere("canopy", 1.5, (0, 0, H_trunk + 1.1))
        ac.snap("base", (0, 0, 0))
        ac.snap("top",  (0, 0, H_trunk + 2.6))


@register_asset("lamp_post")
def build_lamp_post():
    """Outdoor lamp post — taller than a streetlamp, more residential
    silhouette (single globe head rather than rectangular shoebox).

    Used by bench_park as ambient background dressing during golden
    hour scenes."""
    with AssetCollection("lamp_post") as ac:
        ac.root = origin_empty()
        H = 3.6
        # Decorative base
        cylinder("base_socket", 0.15, 0.05, (0, 0, 0.025))
        cylinder("base_collar", 0.12, 0.10, (0, 0, 0.10))
        # Post
        cylinder("post", 0.05, H - 0.20, (0, 0, 0.20 + (H - 0.20)/2))
        # Globe head
        sphere("globe", 0.18, (0, 0, H + 0.10))
        # Top finial
        cone("finial", radius_bottom=0.04, radius_top=0.0, height=0.10,
             location=(0, 0, H + 0.33))
        ac.snap("light_source", (0, 0, H + 0.10))
        ac.snap("base",         (0, 0, 0))


# ===========================================================================
# HAND PROPS
# ===========================================================================

@register_asset("small_envelope")
def build_small_envelope():
    """Smaller envelope than letter_envelope (e.g. card-sized). Used by
    bench_park as the held hero prop. Origin at floor-contact (bottom
    of the envelope when laid flat)."""
    with AssetCollection("small_envelope") as ac:
        ac.root = origin_empty()
        box("body", (0.13, 0.09, 0.005), (0, 0, 0.0025), material="PAPER_WHITE")
        ac.snap("top",    (0, 0, 0.005))
        ac.snap("bottom", (0, 0, 0))
        ac.snap("grip",   (0, 0, 0.0025))


@register_asset("small_package")
def build_small_package():
    """Handheld parcel / wrapped box. Cube-ish, slightly taller than a
    book. Used by threshold archetype as the "what B brought to the
    door" object."""
    with AssetCollection("small_package") as ac:
        ac.root = origin_empty()
        W, D, H = 0.20, 0.20, 0.15
        box("body", (W, D, H), (0, 0, H/2))
        # Ribbon (two crossing strips, slightly proud of surface)
        box("ribbon_x", (W * 1.02, 0.025, H * 1.02), (0, 0, H/2))
        box("ribbon_y", (0.025, D * 1.02, H * 1.02), (0, 0, H/2))
        # Bow on top
        sphere("bow", 0.04, (0, 0, H + 0.02))
        ac.snap("top",    (0, 0, H))
        ac.snap("bottom", (0, 0, 0))
        ac.snap("grip",   (0, 0, H/2))


@register_asset("clipboard")
def build_clipboard():
    """Clipboard — flat backboard with a clip at the top. Held by
    clinicians, inspectors, parents-at-recital. Origin at bottom-center
    when held vertically (or surface origin when set down flat)."""
    with AssetCollection("clipboard") as ac:
        ac.root = origin_empty()
        W, D, T = 0.23, 0.32, 0.005
        # Backboard
        box("backboard", (W, D, T), (0, 0, T/2), material="LEATHER_BROWN")
        # Paper sheet (slightly inset)
        box("paper", (W - 0.02, D - 0.04, 0.001),
            (0, 0, T + 0.0005), material="PAPER_WHITE")
        # Spring clip at the top edge
        box("clip", (W * 0.5, 0.03, 0.015),
            (0, D/2 - 0.025, T + 0.008), material="METAL_SILVER")
        ac.snap("top",    (0, D/2, T + 0.015))
        ac.snap("bottom", (0, -D/2, 0))
        ac.snap("grip",   (0, -D/2 + 0.05, T))


@register_asset("audio_recorder")
def build_audio_recorder():
    """Handheld digital audio recorder (Zoom H4n / Tascam silhouette).
    Vertical body with a microphone array on top.

    Used in the interview_table archetype as the signature "this is
    being recorded" object on the table between subject and
    interviewer."""
    with AssetCollection("audio_recorder") as ac:
        ac.root = origin_empty()
        W, D, H = 0.07, 0.04, 0.16
        # Body
        box("body", (W, D, H), (0, 0, H/2), material="PLASTIC_BLACK")
        # Stereo mic capsules at top — two cylinders angled outward
        for sx in (-1, +1):
            cylinder(f"mic_{'L' if sx<0 else 'R'}",
                     0.012, 0.05,
                     (sx * 0.022, 0, H + 0.025),
                     rotation=(45 * sx, 0, 0))
        # Display panel (just a slightly inset face on +Y)
        box("display", (W * 0.7, 0.005, H * 0.4),
            (0, D/2 + 0.0025, H * 0.6), material="PLASTIC_BLACK")
        ac.snap("top",    (0, 0, H + 0.05))
        ac.snap("bottom", (0, 0, 0))
        ac.snap("grip",   (0, 0, H/2))


# ===========================================================================
# LIGHTING / DISPLAY
# ===========================================================================

@register_asset("tv_screen")
def build_tv_screen():
    """Wall-mounted TV / monitor for the couch_adjacent archetype's
    implied focal point. Distinct from `tv_flatscreen` (which sits on a
    stand) — this one is wall-mounted, so the origin is the wall-anchor
    point at typical mounting height (~1.30 m), and the screen extends
    in +y from the wall.

    The couch_adjacent archetype places it via location and yaw_deg
    rather than querying snaps, so the snap names just need to be
    sensible for camera targeting."""
    with AssetCollection("tv_screen") as ac:
        ac.root = origin_empty()
        screen_w, screen_h = 1.30, 0.75
        # Wall plate (slightly behind the screen)
        box("wall_plate", (0.20, 0.02, 0.20),
            (0, 0.01, 0))
        # Bracket arm
        box("bracket", (0.05, 0.06, 0.05),
            (0, 0.05, 0))
        # Screen panel — projects +y from wall
        screen_y = 0.10
        box("screen_panel", (screen_w, 0.05, screen_h),
            (0, screen_y, 0))
        # Inner glass (slightly inset on +Y face, gives the screen
        # surface a distinct silhouette)
        box("screen_glass", (screen_w - 0.06, 0.005, screen_h - 0.06),
            (0, screen_y + 0.028, 0))
        ac.snap("screen_center", (0, screen_y, 0))
        ac.snap("base",          (0, 0, 0))
        ac.snap("wall_anchor",   (0, 0, 0))


# ===========================================================================
# HOSPITAL / CLINICAL
# ===========================================================================

@register_asset("medical_monitor")
def build_medical_monitor():
    """Bedside medical monitor on a wheeled cart — vital-signs display.
    Used in hospital_room_3p as the dressing that signals "ICU" /
    "cardiac care".

    Origin at floor-center of the cart base."""
    with AssetCollection("medical_monitor") as ac:
        ac.root = origin_empty()
        # Cart base — small wheeled platform
        box("base", (0.45, 0.45, 0.05), (0, 0, 0.025))
        # Four casters (small spheres at corners)
        for sx in (-1, +1):
            for sy in (-1, +1):
                sphere(f"caster_{('p' if sx>0 else 'n')}{('p' if sy>0 else 'n')}",
                       0.03,
                       (sx * 0.20, sy * 0.20, 0.03))
        # Vertical post
        cylinder("post", 0.04, 1.20, (0, 0, 0.05 + 0.60))
        # Monitor body — boxy unit at the top of the post
        monitor_z = 1.30
        box("monitor_body", (0.40, 0.28, 0.30),
            (0, 0, monitor_z))
        # Screen face (slightly inset on -Y, the front)
        box("screen", (0.36, 0.005, 0.24),
            (0, -0.14, monitor_z))
        # Cable tracking off the back (small dressing detail)
        cylinder("cable", 0.008, 0.30,
                 (0, 0.16, monitor_z - 0.30),
                 rotation=(45, 0, 0))
        ac.snap("screen_center", (0, -0.14, monitor_z))
        ac.snap("base",          (0, 0, 0))

@register_asset("waiting_room_chairs")
def build_waiting_room_chairs():
    """A row of 3 institutional waiting-room chairs linked together.
    Convention: chairs face +Y. Origin at floor-center of the row.
    Snaps: seat_L, seat_C, seat_R (from left to right in world X)."""
    with AssetCollection("waiting_room_chairs") as ac:
        ac.root = origin_empty()
        W_row = 1.8  # 0.6 per chair
        D = 0.55
        seat_z = 0.45
        # Main rail (connecting the chairs)
        box("rail", (W_row, 0.05, 0.05), (0, 0, seat_z - 0.15))
        # Four legs for the whole row
        for sx in (-1, +1):
            for sy in (-1, +1):
                box(f"leg_{'p' if sx>0 else 'n'}{'p' if sy>0 else 'n'}",
                    (0.04, 0.04, seat_z - 0.10),
                    (sx * (W_row/2 - 0.10), sy * (D/2 - 0.10), (seat_z - 0.10)/2))
        
        # Individual chairs
        chair_w = 0.50
        for i, sx in enumerate([-0.6, 0, 0.6]):
            label = ["L", "C", "R"][i]
            # Seat pad
            box(f"seat_{label}_pad", (chair_w, D, 0.04), (sx, 0, seat_z - 0.02))
            # Backrest
            box(f"back_{label}", (chair_w, 0.04, 0.45), (sx, -D/2 + 0.02, seat_z + 0.20))
            # Snap point for each seat
            ac.snap(f"seat_{label}", (sx, 0.05, seat_z))

# ===========================================================================
# EXECUTIVE DESK
# ===========================================================================

@register_asset("executive_desk")
def build_executive_desk():
    """Prestige executive desk with dual pedestals, modesty panel, and
    visible drawer-line detail on the visitor-facing pedestal sides.
 
    Sized for archetypes where the desk reads as a territorial barrier
    in foreground (e.g. office_executive_2p). Convention matches `desk`:
    user at -Y, visitor at +Y, kneehole opens to -Y.
 
    Snap points:
      surface, surface_left, surface_right — desk top reference
      seat_user      — owner's chair position (-Y side, 0.45m gap)
      seat_visitor   — visitor's-chair position (+Y side, 0.45m gap)
      stand_visitor  — visitor's STANDING position (+Y side, 0.30m gap;
                       closer than the chair version since no legroom
                       needed)
      modesty_front  — center of modesty panel front face, useful as
                       OTS framing reference
    """
    with AssetCollection("executive_desk") as ac:
        ac.root = origin_empty()
 
        # --- Dimensions ---
        W, D, H = 1.80, 0.90, 0.76        # prestige size
        top_t   = 0.04
        ped_w   = 0.42                     # pedestal width along X
        ped_d   = D - 0.06                 # pedestals run nearly full Y depth
        ped_h   = H - top_t - 0.02         # leave a hair of clearance
 
        # --- Top with slight overhang on visitor (+Y) side ---
        # Overhang gives a defined edge line that reads as foreground
        # silhouette in side-profile and OTS shots.
        top_overhang = 0.04
        box("top",
            (W, D + top_overhang, top_t),
            (0, top_overhang / 2, H - top_t / 2))
 
        # --- Two pedestals, flush with desk's X edges ---
        # Pedestal Y center pushed slightly toward -Y (user side) so
        # the kneehole opens entirely on the user side and the
        # modesty panel can sit on the visitor side without colliding.
        ped_x = W / 2 - ped_w / 2
        ped_y = -0.025                     # 2.5cm toward user side
        for sx, label in [(-1, "L"), (+1, "R")]:
            box(f"pedestal_{label}",
                (ped_w, ped_d, ped_h),
                (sx * ped_x, ped_y, ped_h / 2))
 
        # --- Modesty panel — between pedestals, +Y face ---
        # Spans the kneehole width, slightly shorter than pedestal
        # height so the user can still slide their legs under from
        # the -Y side without the panel meeting the floor.
        kneehole_w  = W - 2 * ped_w        # ≈ 0.96m kneehole
        modesty_t   = 0.025
        modesty_y   = +D / 2 - modesty_t / 2 - 0.02
        modesty_h   = ped_h - 0.05
        box("modesty_panel",
            (kneehole_w, modesty_t, modesty_h),
            (0, modesty_y, modesty_h / 2 + 0.025))
 
        # --- Drawer-line grooves — three per pedestal, on +Y faces ---
        # Thin horizontal slats sitting just proud of each pedestal's
        # visitor-facing side. They read as drawer divisions in OTS
        # framing without adding modeling complexity. Position fractions
        # span the pedestal height with even spacing.
        ped_front_y = ped_y + ped_d / 2
        groove_t    = 0.005                # slat thickness in Y
        groove_h    = 0.008                # slat height in Z
        for sx, label in [(-1, "L"), (+1, "R")]:
            for i, frac in enumerate([0.30, 0.55, 0.80]):
                box(f"drawer_groove_{label}_{i}",
                    (ped_w * 0.85, groove_t, groove_h),
                    (sx * ped_x,
                     ped_front_y + groove_t / 2,
                     ped_h * frac))
 
        # --- Snaps ---
        ac.snap("surface",       (0, 0, H))
        ac.snap("surface_left",  (-W / 3, 0, H))
        ac.snap("surface_right", (+W / 3, 0, H))
        # User (owner) chair: -Y side, 0.45m gap (matches `desk`).
        ac.snap("seat_user",     (0, -D / 2 - 0.45, 0))
        # Visitor seated chair: +Y side, 0.45m gap (matches `desk`).
        ac.snap("seat_visitor",  (0, +D / 2 + 0.45, 0))
        # Visitor STANDING position: closer (0.30m) — no legroom needed.
        ac.snap("stand_visitor", (0, +D / 2 + 0.30, 0))
        # Modesty panel front face — useful as OTS framing reference.
        ac.snap("modesty_front", (0, +D / 2 - 0.02, modesty_h / 2 + 0.025))


@register_asset("dining_plate")
def build_dining_plate():
    """Ceramic dinner plate proxy (diameter 0.26m, height 0.015m) with a top surface snap."""
    with AssetCollection("dining_plate") as ac:
        ac.root = origin_empty()
        cylinder("body", 0.13, 0.015, (0, 0, 0.0075), material="CERAMIC_WHITE")
        ac.snap("top", (0, 0, 0.015))


@register_asset("dessert_plate")
def build_dessert_plate():
    """Smaller dessert plate proxy (diameter 0.18m, height 0.01m) with a top surface snap."""
    with AssetCollection("dessert_plate") as ac:
        ac.root = origin_empty()
        cylinder("body", 0.09, 0.01, (0, 0, 0.005), material="CERAMIC_WHITE")
        ac.snap("top", (0, 0, 0.01))


@register_asset("coffee_cup")
def build_coffee_cup():
    """Medium beverage cup with a handle (radius 0.038m, height 0.08m) with top, bottom, and grip snaps."""
    with AssetCollection("coffee_cup") as ac:
        ac.root = origin_empty()
        R, H = 0.038, 0.08
        cylinder("body", R, H, (0, 0, H/2), material="CERAMIC_WHITE")
        torus("handle", major=0.03, minor=0.004,
              location=(R - 0.013, 0, H/2),
              rotation=(90, 0, 0), material="CERAMIC_WHITE")
        ac.snap("top",    (0, 0, H))
        ac.snap("bottom", (0, 0, 0))
        ac.snap("grip",   (R + 0.02, 0, H/2))


@register_asset("mug")
def build_mug():
    """Sturdy coffee/tea mug with a handle (radius 0.042m, height 0.095m) with top, bottom, and grip snaps."""
    with AssetCollection("mug") as ac:
        ac.root = origin_empty()
        R, H = 0.042, 0.095
        cylinder("body", R, H, (0, 0, H/2), material="CERAMIC_WHITE")
        torus("handle", major=0.032, minor=0.005,
              location=(R - 0.014, 0, H/2),
              rotation=(90, 0, 0), material="CERAMIC_WHITE")
        ac.snap("top",    (0, 0, H))
        ac.snap("bottom", (0, 0, 0))
        ac.snap("grip",   (R + 0.022, 0, H/2))


@register_asset("cutting_board")
def build_cutting_board():
    """Rectangular wooden board proxy (0.35m x 0.25m x 0.02m) with a top surface snap."""
    with AssetCollection("cutting_board") as ac:
        ac.root = origin_empty()
        W, D, H = 0.35, 0.25, 0.02
        box("board", (W, D, H), (0, 0, H/2), material="WOOD_PALE")
        ac.snap("top", (0, 0, H))

# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

