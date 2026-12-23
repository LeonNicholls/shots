"""
_common.py
==========
Shared lighting primitives, action_zone helpers, and geometric macros for standing sets.
"""

import bpy
from math import radians
from mathutils import Vector

from asset_dsl import (
    AssetCollection,
    box, cylinder, cone, sphere, torus, plane,
    origin_empty,
)
import asset_dsl
from registry import register_set

# TEMPORARY: light primitive helpers
# ===========================================================================
# These mirror _new_mesh_obj's bookkeeping (asset-id namespacing, custom
# property, collection linking, _created tracking) so lights survive the
# AssetCollection __exit__ parenting compensation just like meshes do.
# Move to asset_dsl.py once stable.

def _link_light(name: str, light_data) -> bpy.types.Object:
    """Create an Object wrapping a Light data-block and link it into the
    active asset's collection. Mirrors asset_dsl._new_mesh_obj."""
    ac = asset_dsl._active_asset
    if ac is not None:
        full_name = f"{ac.asset_id}__{name}"
        light_data.name = f"{ac.asset_id}__{light_data.name}"
    else:
        full_name = name
    obj = bpy.data.objects.new(full_name, light_data)
    obj["asset_obj_name"] = name
    if ac is not None:
        ac.collection.objects.link(obj)
        ac._created.append(obj)
    else:
        bpy.context.scene.collection.objects.link(obj)
    return obj


def point_light(name, energy, color, location, radius=0.10):
    """Omnidirectional point light. `energy` in watts; `color` as
    (r, g, b) in 0..1."""
    data = bpy.data.lights.new(name + "_data", type="POINT")
    data.energy = energy
    data.color = color
    data.shadow_soft_size = radius
    obj = _link_light(name, data)
    obj.location = Vector(location)
    return obj


def spot_light(name, energy, color, location, target_location,
               cone_deg=30.0, blend=0.15, radius=0.05):
    """Spot light at `location`, aimed at `target_location`.
    `cone_deg` is the full cone angle; `blend` softens the edge.

    Spot lights emit along their local -Z axis; we compute rotation
    via to_track_quat so the local -Z points at the target."""
    data = bpy.data.lights.new(name + "_data", type="SPOT")
    data.energy = energy
    data.color = color
    data.spot_size = radians(cone_deg)
    data.spot_blend = blend
    data.shadow_soft_size = radius
    obj = _link_light(name, data)
    obj.location = Vector(location)
    direction = Vector(target_location) - Vector(location)
    if direction.length > 1e-6:
        obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return obj


def area_light(name, energy, color, location, size=(1.0, 1.0),
               rotation_deg=(0.0, 0.0, 0.0)):
    """Rectangular area light. Emits along local -Z, so default rotation
    (0,0,0) shines straight down — appropriate for a ceiling fixture.
    `size` = (x_extent, y_extent) in meters."""
    data = bpy.data.lights.new(name + "_data", type="AREA")
    data.energy = energy
    data.color = color
    data.shape = "RECTANGLE"
    data.size = size[0]
    data.size_y = size[1]
    obj = _link_light(name, data)
    obj.location = Vector(location)
    obj.rotation_euler = (radians(rotation_deg[0]),
                          radians(rotation_deg[1]),
                          radians(rotation_deg[2]))
    return obj


# ===========================================================================
# Action-zone snap helper
# ===========================================================================

def action_zone(ac, name, location,
                facing_deg=0.0,
                archetype_tags=None,
                valid_yaw_arc=None,
                footprint_radius=1.0):
    """Declare an action zone — a snap point with archetype-attachment
    metadata. Same as ac.snap(...) but stamps additional custom
    properties onto the empty for runtime queries.

    The empty itself works as a regular snap point (queryable via
    AssetLibrary.snap_world). The `is_action_zone` flag distinguishes
    zones from plain prop-attachment snaps when iterating.
    """
    emp = ac.snap(name, location)
    emp["facing_deg"] = float(facing_deg)
    emp["archetype_tags"] = list(archetype_tags or [])
    if valid_yaw_arc is not None:
        emp["valid_yaw_arc"] = list(valid_yaw_arc)
    emp["footprint_radius"] = float(footprint_radius)
    emp["is_action_zone"] = True
    return emp


# ===========================================================================
# Geometric helpers
# ===========================================================================

def _corrugated_wall_x(name_prefix, x_extent, z_extent, position,
                       rib_inward_y, rib_period=0.50,
                       back_t=0.04, rib_w=0.06, rib_d=0.04,
                       material=None):
    """A wall running along the X axis (a north or south wall in the
    warehouse convention). `position` is the wall's center. The ribs
    protrude in the `rib_inward_y` direction (+1 or -1) — pass the
    direction toward the building interior so cameras inside the
    building see the corrugation in the depth pass."""
    cx, cy, cz = position
    box(f"{name_prefix}_back", (x_extent, back_t, z_extent), position,
        material=material)
    n_ribs = max(2, int(x_extent / rib_period))
    for i in range(n_ribs):
        u = -x_extent / 2 + (i + 0.5) * (x_extent / n_ribs)
        rib_y = cy + rib_inward_y * (back_t / 2 + rib_d / 2)
        box(f"{name_prefix}_rib_{i:02d}",
            (rib_w, rib_d, z_extent),
            (cx + u, rib_y, cz),
            material=material)


def _corrugated_wall_y(name_prefix, y_extent, z_extent, position,
                       rib_inward_x, rib_period=0.50,
                       back_t=0.04, rib_w=0.06, rib_d=0.04,
                       material=None):
    """A wall running along the Y axis (an east or west wall).
    `rib_inward_x` is +1 or -1, indicating which X direction the ribs
    protrude toward (the building interior)."""
    cx, cy, cz = position
    box(f"{name_prefix}_back", (back_t, y_extent, z_extent), position,
        material=material)
    n_ribs = max(2, int(y_extent / rib_period))
    for i in range(n_ribs):
        u = -y_extent / 2 + (i + 0.5) * (y_extent / n_ribs)
        rib_x = cx + rib_inward_x * (back_t / 2 + rib_d / 2)
        box(f"{name_prefix}_rib_{i:02d}",
            (rib_d, rib_w, z_extent),
            (rib_x, cy + u, cz),
            material=material)


def _truss_beam(name, length, location, axis="X", section=(0.10, 0.20),
                material=None):
    """Simple I-beam approximation as a single horizontal box. Origin
    at the beam's center. `axis`='X' lays the beam along world X;
    `axis`='Y' lays it along Y. `section` = (width, height) of the
    beam's cross-section."""
    sw, sh = section
    if axis == "X":
        size = (length, sw, sh)
    elif axis == "Y":
        size = (sw, length, sh)
    else:
        raise ValueError(f"axis must be 'X' or 'Y', got {axis!r}")
    box(name, size, location, material=material)


# ===========================================================================
# FLAT WALL HELPERS
# ===========================================================================
# For interior sets with painted-drywall construction, as opposed to the
# warehouse's corrugated metal. These are simple boxes; the value-add
# over plain `box()` is the wall_id / wall_normal tagging, which the
# scene_builder will use later for camera-aware wall culling.

def _wall_box(name, size, location, material, wall_id, wall_normal):
    """Wall segment with culling metadata.

    `wall_id` (str): which wall this segment belongs to ('north',
        'south', 'east', 'west', or a custom id for partition walls).
        All segments of the same wall — including portions above and
        below window/door openings — share the same wall_id, so the
        scene_builder hides them together.

    `wall_normal` (3-tuple): unit vector pointing from the wall surface
        INTO the room. Used by the future scene_builder to test which
        walls are behind the active camera (dot(camera_to_wall,
        wall_normal) > 0 means the wall is between camera and subject
        and should be culled).
    """
    obj = box(name, size, location, material=material)
    obj["wall_id"] = wall_id
    obj["wall_normal"] = list(wall_normal)
    return obj


def _make_crate_3d(name_prefix, location, size=(1.0, 1.0, 1.0), open_crate=False):
    """Model a 3D crate by constructing a core box and placing textured facade panels on each face."""
    cx, cy, cz = location
    sx, sy, sz = size
    t = 0.01  # panel thickness
    
    # Core box: slightly smaller to avoid Z-fighting
    box(f"{name_prefix}_core", (sx - 2*t, sy - 2*t, sz - 2*t), (cx, cy, cz), material="WOOD_DARK")
    
    # Facades on the 5 closed faces (left, right, front, back, bottom)
    # Left (-X)
    facade_l = box(f"{name_prefix}_facade_L", (t, sy - 2*t, sz - 2*t), (cx - sx/2 + t/2, cy, cz), material="PAPER_WHITE")
    facade_l["wants_texture"] = True
    facade_l["texture_id"] = "warehouse_crate_closed"
    facade_l["fallback_color"] = (0.5, 0.4, 0.3, 1.0)
    
    # Right (+X)
    facade_r = box(f"{name_prefix}_facade_R", (t, sy - 2*t, sz - 2*t), (cx + sx/2 - t/2, cy, cz), material="PAPER_WHITE")
    facade_r["wants_texture"] = True
    facade_r["texture_id"] = "warehouse_crate_closed"
    facade_r["fallback_color"] = (0.5, 0.4, 0.3, 1.0)
    
    # Front (+Y)
    facade_f = box(f"{name_prefix}_facade_F", (sx - 2*t, t, sz - 2*t), (cx, cy + sy/2 - t/2, cz), material="PAPER_WHITE")
    facade_f["wants_texture"] = True
    facade_f["texture_id"] = "warehouse_crate_closed"
    facade_f["fallback_color"] = (0.5, 0.4, 0.3, 1.0)
    
    # Back (-Y)
    facade_b = box(f"{name_prefix}_facade_B", (sx - 2*t, t, sz - 2*t), (cx, cy - sy/2 + t/2, cz), material="PAPER_WHITE")
    facade_b["wants_texture"] = True
    facade_b["texture_id"] = "warehouse_crate_closed"
    facade_b["fallback_color"] = (0.5, 0.4, 0.3, 1.0)
    
    # Bottom (-Z)
    facade_bot = box(f"{name_prefix}_facade_Bot", (sx, sy, t), (cx, cy, cz - sz/2 + t/2), material="PAPER_WHITE")
    facade_bot["wants_texture"] = True
    facade_bot["texture_id"] = "warehouse_crate_closed"
    facade_bot["fallback_color"] = (0.5, 0.4, 0.3, 1.0)
    
    # Top (+Z)
    facade_t = box(f"{name_prefix}_facade_T", (sx, sy, t), (cx, cy, cz + sz/2 - t/2), material="PAPER_WHITE")
    facade_t["wants_texture"] = True
    facade_t["texture_id"] = "warehouse_crate_open" if open_crate else "warehouse_crate_closed"
    facade_t["fallback_color"] = (0.5, 0.4, 0.3, 1.0)



# ===========================================================================
# ROTATION HELPER
# ===========================================================================
# Furniture builders take a `facing_deg` parameter in the scene_builder
# convention (0=+Y, 90=+X CW). Internally they construct parts in a
# local frame where the "front" of the piece is +Y, then transform
# every part's position into world coordinates and rotate the part
# itself. This helper does that local→world transform.

def _rotate_xy(lx, ly, facing_deg):
    """Rotate a local 2D offset (lx, ly) by `facing_deg` (scene_builder
    convention: 0°=+Y, 90°=+X, CW from north). Returns (wx, wy) world
    offset relative to the pivot.

    Convention check: when facing_deg=0, the local +Y axis aligns with
    world +Y, so a point at local (0,1) maps to world offset (0,1).
    When facing_deg=90, the chair has rotated CW, so its local +Y now
    points to world +X — and a local (0,1) maps to world (+1,0).
    """
    import math as _math
    f = _math.radians(facing_deg)
    cos_f = _math.cos(f)
    sin_f = _math.sin(f)
    return (lx * cos_f + ly * sin_f, -lx * sin_f + ly * cos_f)


# ===========================================================================
# FURNITURE HELPERS
# ===========================================================================
# These are reusable across multiple residential / commercial standing
# sets. Each helper builds composite furniture from DSL primitives in a
# local frame, then transforms parts into world space using
# _rotate_xy. The `facing_deg` parameter follows the scene_builder
# convention so it can be passed through directly from action-zone
# metadata.
#
# Furniture is intentionally low-detail. NB2 paints upholstery seams,
# wood grain, cushion compression, and material wear from the prompt;
# what we provide is shape, position, and value distribution.

def _sofa_3seat(name_prefix, pivot_xy, facing_deg, material):
    """Three-seat sofa. Pivot is at the BACK CENTER of the sofa on the
    floor (touching the wall). Local +Y is the direction the sofa
    faces (out, away from the wall, toward the seating area).

    Dimensions: 2.0m wide × 0.95m deep × 0.85m tall.
    """
    px, py = pivot_xy
    blender_yaw = -facing_deg  # convert scene_builder CW to Blender CCW

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    # Base — runs from local y=0 (back) to y=0.95 (front)
    box(f"{name_prefix}_base", (2.0, 0.95, 0.20),
        at(0, 0.475, 0.10), rotation=(0, 0, blender_yaw),
        material=material)
    # Back panel — thin vertical slab at the back
    box(f"{name_prefix}_back_panel", (2.0, 0.10, 0.65),
        at(0, 0.05, 0.525), rotation=(0, 0, blender_yaw),
        material=material)
    # Arms — full-depth columns at left and right ends
    box(f"{name_prefix}_arm_L", (0.15, 0.95, 0.45),
        at(-0.925, 0.475, 0.425), rotation=(0, 0, blender_yaw),
        material=material)
    box(f"{name_prefix}_arm_R", (0.15, 0.95, 0.45),
        at(+0.925, 0.475, 0.425), rotation=(0, 0, blender_yaw),
        material=material)
    # Seat cushions — three across, sitting on the base
    for i, lx in enumerate([-0.60, 0.0, +0.60]):
        box(f"{name_prefix}_seat_{i}", (0.55, 0.75, 0.10),
            at(lx, 0.475, 0.275), rotation=(0, 0, blender_yaw),
            material=material)
    # Back cushions — three across, against the back panel
    for i, lx in enumerate([-0.60, 0.0, +0.60]):
        box(f"{name_prefix}_back_cushion_{i}", (0.55, 0.18, 0.40),
            at(lx, 0.18, 0.55), rotation=(0, 0, blender_yaw),
            material=material)


def _armchair(name_prefix, pivot_xy, facing_deg, material):
    """Single armchair. Pivot is at the chair's CENTER on the floor
    (not back — armchairs typically aren't pushed against walls).
    Local +Y is the direction the chair faces.

    Dimensions: 0.85m wide × 0.85m deep × 0.85m tall.
    """
    px, py = pivot_xy
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    box(f"{name_prefix}_base", (0.85, 0.85, 0.20),
        at(0, 0, 0.10), rotation=(0, 0, blender_yaw),
        material=material)
    box(f"{name_prefix}_back_panel", (0.85, 0.10, 0.55),
        at(0, -0.375, 0.475), rotation=(0, 0, blender_yaw),
        material=material)
    box(f"{name_prefix}_arm_L", (0.12, 0.85, 0.40),
        at(-0.365, 0, 0.40), rotation=(0, 0, blender_yaw),
        material=material)
    box(f"{name_prefix}_arm_R", (0.12, 0.85, 0.40),
        at(+0.365, 0, 0.40), rotation=(0, 0, blender_yaw),
        material=material)
    box(f"{name_prefix}_seat", (0.55, 0.65, 0.10),
        at(0, 0, 0.275), rotation=(0, 0, blender_yaw),
        material=material)
    box(f"{name_prefix}_back_cushion", (0.55, 0.18, 0.30),
        at(0, -0.27, 0.50), rotation=(0, 0, blender_yaw),
        material=material)


def _coffee_table_rect(name_prefix, location, size_xy, height, material):
    """Rectangular coffee table — top + 4 legs. Location is the table's
    CENTER on the floor."""
    cx, cy, cz = location
    sx, sy = size_xy
    box(f"{name_prefix}_top", (sx, sy, 0.04),
        (cx, cy, cz + height - 0.02),
        material=material)
    leg_section = 0.05
    inset = 0.05
    for sgn_x in (-1, +1):
        for sgn_y in (-1, +1):
            tag = f"{'p' if sgn_x > 0 else 'n'}{'p' if sgn_y > 0 else 'n'}"
            box(f"{name_prefix}_leg_{tag}",
                (leg_section, leg_section, height - 0.04),
                (cx + sgn_x * (sx / 2 - inset),
                 cy + sgn_y * (sy / 2 - inset),
                 cz + (height - 0.04) / 2),
                material=material)


def _side_table_square(name_prefix, location, size, height, material):
    """Square side table — top + 4 legs. Location is the table's
    CENTER on the floor."""
    cx, cy, cz = location
    box(f"{name_prefix}_top", (size, size, 0.03),
        (cx, cy, cz + height - 0.015),
        material=material)
    leg_section = 0.04
    inset = 0.04
    for sgn_x in (-1, +1):
        for sgn_y in (-1, +1):
            tag = f"{'p' if sgn_x > 0 else 'n'}{'p' if sgn_y > 0 else 'n'}"
            box(f"{name_prefix}_leg_{tag}",
                (leg_section, leg_section, height - 0.03),
                (cx + sgn_x * (size / 2 - inset),
                 cy + sgn_y * (size / 2 - inset),
                 cz + (height - 0.03) / 2),
                material=material)


def _table_lamp(name_prefix, location, base_mat, shade_mat,
                base_height=0.30, shade_height=0.25,
                shade_radius_top=0.18):
    """Table lamp: thin column base + truncated-cone shade + a bulb
    point light positioned for actual room illumination. Location is
    on the table's surface (lamp bottom sits at this z).

    Bulb position rationale
    -----------------------
    The natural-looking position for the bulb point light is INSIDE
    the cone shade — that's where real bulbs sit. But our cone
    primitive is closed at both ends (cap_ends=True), so a point
    light enclosed in it has all direct paths blocked by opaque
    cone-cap geometry and contributes ZERO illumination to the room.
    The shade-emissive material handles the visible "shade is glowing"
    appearance, but you still need an unenclosed light to actually
    cast warm light on furniture.

    The cleanest position that's outside both the base column and the
    shade is below the table top. We place the bulb 10cm below the
    surface the lamp sits on, oriented as an omni point. Its upward
    emission is blocked by the (opaque) table top above, and its
    sideways/downward emission illuminates the floor and adjacent
    furniture. A camera at typical seated/standing height never
    sees the light source itself; only its effect on the surroundings.

    The slight physical inaccuracy (light coming from below the table
    rather than from the shade) is invisible to NB2 styling — the
    beauty pass shows a glowing shade and warm illumination near the
    lamp, which is exactly what a real lamp produces.
    """
    cx, cy, cz = location
    base_radius = 0.04
    cylinder(f"{name_prefix}_base", base_radius, base_height,
             (cx, cy, cz + base_height / 2), segments=12,
             material=base_mat)
    # Shade — slightly narrower at bottom
    cone(f"{name_prefix}_shade",
         radius_bottom=shade_radius_top - 0.04,
         radius_top=shade_radius_top,
         height=shade_height,
         location=(cx, cy, cz + base_height + shade_height / 2),
         segments=16,
         material=shade_mat)
    # Bulb — positioned BELOW the table surface (in open space below
    # the side table) so it can actually radiate. See docstring.
    point_light(f"{name_prefix}_bulb",
                energy=80, color=(1.0, 0.85, 0.65),
                location=(cx, cy, cz - 0.10))


def _tv_with_stand(name_prefix, stand_center_xy, screen_size_xy,
                   facing_deg, mat_stand, mat_frame, mat_screen,
                   stand_size=(1.6, 0.45, 0.50)):
    """TV mounted above a low credenza. The TV faces direction
    `facing_deg` (scene_builder convention). The stand is centered at
    `stand_center_xy` on the floor.

    Convention: in the local frame, +Y is the direction the TV faces
    (i.e., toward the seating area, away from the wall). The wall is
    at local -Y.
    """
    cx, cy = stand_center_xy
    sw, sd, sh = stand_size
    tw, th = screen_size_xy
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (cx + wx_off, cy + wy_off, z)

    # Stand body — centered at pivot
    box(f"{name_prefix}_stand", (sw, sd, sh),
        at(0, 0, sh / 2), rotation=(0, 0, blender_yaw),
        material=mat_stand)
    # TV mounted on the wall side of the stand. Wall is at local -Y,
    # so the TV is positioned slightly forward of the back face of
    # the stand to clear it.
    tv_z = sh + 0.05 + th / 2
    tv_local_y = -sd / 2 + 0.04  # near back of stand (near wall)
    # Frame
    box(f"{name_prefix}_frame", (tw + 0.04, 0.06, th + 0.04),
        at(0, tv_local_y, tv_z), rotation=(0, 0, blender_yaw),
        material=mat_frame)
    # Screen — mounted on the FRONT face of the frame (local +Y side
    # of frame, since the TV faces local +Y)
    box(f"{name_prefix}_screen", (tw, 0.02, th),
        at(0, tv_local_y + 0.04, tv_z), rotation=(0, 0, blender_yaw),
        material=mat_screen)


def _rug_rect(name_prefix, location, size_xy, material):
    """Flat rectangular area rug, sitting just above the floor to
    avoid z-fighting with the floor plane below."""
    cx, cy, cz = location
    sx, sy = size_xy
    box(f"{name_prefix}_rug", (sx, sy, 0.005),
        (cx, cy, cz + 0.005),
        material=material)


# ===========================================================================
# KITCHEN HELPERS
# ===========================================================================
# Specialized fixtures introduced for House Kitchen but reusable across
# any kitchen / bar / café / restaurant set.

def _pendant_light(name_prefix, ceiling_xy, ceiling_z, drop_to_z,
                   base_mat, shade_mat,
                   shade_radius=0.12, shade_height=0.18):
    """Pendant light hanging from ceiling. The shade BOTTOM is at
    `drop_to_z`. A thin cord runs from `ceiling_z` down to the top
    of the shade.

    Like _table_lamp, the cone shade is closed at top and bottom (the
    cone primitive caps both ends), so the bulb point light is placed
    in open space BELOW the shade where it can actually radiate
    downward onto the surface beneath the pendant. The shade is
    emissive at high strength (EMISSIVE_WARM_PRACTICAL = 6.0) so it
    visually reads as a glowing fixture independent of where the
    actual point-light source is.
    """
    cx, cy = ceiling_xy
    # Cord/cable from ceiling to top of shade
    shade_top_z = drop_to_z + shade_height
    cord_len = ceiling_z - shade_top_z
    if cord_len > 0.001:
        cylinder(f"{name_prefix}_cord", 0.005, cord_len,
                 (cx, cy, (ceiling_z + shade_top_z) / 2), segments=8,
                 material=base_mat)
    # Shade — cone wider at the bottom (drum-pendant style)
    cone(f"{name_prefix}_shade",
         radius_bottom=shade_radius,
         radius_top=shade_radius * 0.45,
         height=shade_height,
         location=(cx, cy, drop_to_z + shade_height / 2),
         segments=16,
         material=shade_mat)
    # Bulb — just below the closed shade so light radiates into
    # the room. The shade above blocks upward light naturally.
    point_light(f"{name_prefix}_bulb",
                energy=80, color=(1.0, 0.85, 0.65),
                location=(cx, cy, drop_to_z - 0.03))


def _recessed_can(name_prefix, location_xy, ceiling_z,
                  diameter=0.13,
                  housing_mat="PLASTIC_BLACK",
                  emissive_mat="EMISSIVE_FLUORESCENT",
                  light_color=(0.96, 0.97, 1.0),
                  light_energy=70):
    """Recessed ceiling downlight. Visible as a small dark housing
    ring with a bright emissive disc inside, plus a downward-pointing
    area light just below the ceiling. The visible geometry gives NB2
    a clear "this is a ceiling fixture" cue in beauty/normal passes.

    `light_color` and `light_energy` default to a cool-white kitchen
    spec; pass warm-tinted color and lower energy for residential or
    restaurant settings where cans should match the ambient warm
    practical lighting rather than fight it.
    """
    cx, cy = location_xy
    # Outer housing ring — very thin disc at ceiling
    cylinder(f"{name_prefix}_housing", diameter / 2, 0.025,
             (cx, cy, ceiling_z - 0.0125), segments=16,
             material=housing_mat)
    # Inner emissive disc (slightly recessed, slightly smaller)
    cylinder(f"{name_prefix}_emit", diameter * 0.85 / 2, 0.01,
             (cx, cy, ceiling_z - 0.020), segments=16,
             material=emissive_mat)
    # Area light pointing straight down (default rotation)
    area_light(f"{name_prefix}_light",
               energy=light_energy, color=light_color,
               location=(cx, cy, ceiling_z - 0.04),
               size=(diameter * 0.7, diameter * 0.7))


def _bar_stool(name_prefix, location, seat_mat, legs_mat,
               seat_height=0.65, seat_diameter=0.36):
    """Simple bar stool: round seat on 4 vertical legs. Location is
    the stool's center on the floor (where the legs meet the ground).
    Used at kitchen islands, bars, café counters."""
    cx, cy, cz = location
    # Round seat
    cylinder(f"{name_prefix}_seat", seat_diameter / 2, 0.04,
             (cx, cy, cz + seat_height - 0.02), segments=16,
             material=seat_mat)
    # 4 vertical legs slightly inset from the seat edge
    leg_inset = seat_diameter * 0.40
    leg_section = 0.025
    for sgn_x in (-1, +1):
        for sgn_y in (-1, +1):
            tag = f"{'p' if sgn_x > 0 else 'n'}{'p' if sgn_y > 0 else 'n'}"
            box(f"{name_prefix}_leg_{tag}",
                (leg_section, leg_section, seat_height - 0.04),
                (cx + sgn_x * leg_inset,
                 cy + sgn_y * leg_inset,
                 cz + (seat_height - 0.04) / 2),
                material=legs_mat)


def _kitchen_sink_basin(name_prefix, location_xy, size_xy, depth, top_z,
                        material):
    """Recessed sink basin: 4 walls + bottom, opening upward at top_z.
    Used to drop a basin into a kitchen / bathroom counter that has
    the corresponding hole cut in its top.

    `location_xy`: (x, y) center of the basin opening.
    `size_xy`: (width, depth) of the basin opening at top_z.
    `depth`: how far the basin recesses below top_z.
    """
    cx, cy = location_xy
    sw, sd = size_xy
    wall_t = 0.02
    bottom_z = top_z - depth
    # Bottom panel
    box(f"{name_prefix}_bottom", (sw, sd, wall_t),
        (cx, cy, bottom_z + wall_t / 2),
        material=material)
    # Four walls (one per side)
    box(f"{name_prefix}_W", (wall_t, sd, depth),
        (cx - sw / 2 + wall_t / 2, cy, top_z - depth / 2),
        material=material)
    box(f"{name_prefix}_E", (wall_t, sd, depth),
        (cx + sw / 2 - wall_t / 2, cy, top_z - depth / 2),
        material=material)
    box(f"{name_prefix}_S", (sw, wall_t, depth),
        (cx, cy - sd / 2 + wall_t / 2, top_z - depth / 2),
        material=material)
    box(f"{name_prefix}_N", (sw, wall_t, depth),
        (cx, cy + sd / 2 - wall_t / 2, top_z - depth / 2),
        material=material)


# ===========================================================================
# BEDROOM HELPERS
# ===========================================================================
# Furniture helpers introduced for House Bedroom but reusable across
# any bedroom / hotel / dormitory set.

def _bed_queen(name_prefix, pivot_xy, facing_deg,
               mat_frame, mat_soft):
    """Queen bed with headboard, frame, mattress, two pillows, and
    comforter. Pivot is at the headboard-wall junction on the floor —
    so passing pivot_xy=(0, +2.20) with facing_deg=180 puts the bed
    against a north wall at y=+2.25, with the foot extending toward
    the south.

    Local frame: +Y is the direction from head to foot of the bed
    (the direction the bed's occupant looks when lying on their back).

    `mat_frame` covers headboard and bed frame (typically WOOD_DARK).
    `mat_soft` covers mattress, pillows, comforter (typically
    FABRIC_NEUTRAL — NB2 paints sheets/comforter pattern variety
    from the prompt).

    Dimensions: queen mattress 1.52m × 2.03m × 0.25m on a 0.30m frame.
    Headboard rises 0.55m above the mattress top.
    """
    px, py = pivot_xy
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    BED_W       = 1.65   # frame width (east-west)
    MAT_W       = 1.52   # queen mattress width
    BED_L       = 2.10   # frame length (head-foot)
    MAT_L       = 2.03   # queen mattress length
    FRAME_H     = 0.30   # box-spring + frame
    MAT_T       = 0.25   # mattress thickness
    HEAD_BOOST  = 0.55   # how far headboard rises above mattress top

    # Headboard — at local y=0 (back, against wall), extending up the
    # full bed-and-headboard height. Slightly wider than the bed for
    # the small "wing" that real headboards typically have.
    headboard_h = FRAME_H + MAT_T + HEAD_BOOST
    box(f"{name_prefix}_headboard",
        (BED_W + 0.10, 0.06, headboard_h),
        at(0, 0.03, headboard_h / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_frame)

    # Bed frame — extends from y=0.06 (just past headboard) to y=2.16
    frame_y_c = 0.06 + BED_L / 2
    box(f"{name_prefix}_frame", (BED_W, BED_L, FRAME_H),
        at(0, frame_y_c, FRAME_H / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_frame)

    # Mattress — slightly inset from frame edges (mattress sits on the
    # frame's top surface)
    mat_y_c = 0.10 + MAT_L / 2
    box(f"{name_prefix}_mattress", (MAT_W, MAT_L, MAT_T),
        at(0, mat_y_c, FRAME_H + MAT_T / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_soft)

    # Pillows — two at the head end, side by side
    pillow_z = FRAME_H + MAT_T + 0.05
    for i, lx in enumerate([-0.35, +0.35]):
        side = 'W' if lx < 0 else 'E'
        box(f"{name_prefix}_pillow_{side}",
            (0.55, 0.35, 0.12),
            at(lx, 0.30, pillow_z),
            rotation=(0, 0, blender_yaw),
            material=mat_soft)

    # Comforter — covers the mattress from below the pillows to the
    # foot of the bed. Slightly thicker than a sheet so it reads as a
    # distinct layer.
    blanket_y_start = 0.55       # just south of pillows
    blanket_y_end   = 0.10 + MAT_L
    blanket_y_c     = (blanket_y_start + blanket_y_end) / 2
    blanket_l       = blanket_y_end - blanket_y_start
    box(f"{name_prefix}_comforter",
        (MAT_W + 0.04, blanket_l, 0.04),
        at(0, blanket_y_c, FRAME_H + MAT_T + 0.02),
        rotation=(0, 0, blender_yaw),
        material=mat_soft)


def _dresser_6drawer(name_prefix, pivot_xy, facing_deg,
                     mat_body, mat_handle):
    """Six-drawer dresser. Pivot is at the back center on the floor
    (touching the wall). Local +Y is the direction the dresser faces
    (away from the wall, into the room).

    The drawer faces protrude 2cm forward of the dresser body so they
    read as raised drawer fronts in normal/depth passes — without that
    relief, NB2 would have to infer drawers from the prompt alone.
    Each drawer has a horizontal pull handle.

    Dimensions: 1.50m wide × 0.50m deep × 0.85m tall.
    """
    px, py = pivot_xy
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    W, D, H = 1.50, 0.50, 0.85

    # Body — full box from y=0 (wall) to y=D (front)
    box(f"{name_prefix}_body", (W, D, H),
        at(0, D / 2, H / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_body)

    # 6 drawer faces, 2 columns × 3 rows
    # Layout: 5cm side padding, 10cm center divider, 65cm-wide drawers.
    drawer_w = 0.65
    drawer_xs = [-(0.05 + drawer_w / 2), +(0.05 + drawer_w / 2)]
    # Vertical: skirting at z=0..0.05, three 0.25m row slots, top at 0.80..0.85
    drawer_h = 0.22
    drawer_z_centers = [0.10 + drawer_h / 2,
                        0.35 + drawer_h / 2,
                        0.60 + drawer_h / 2]
    face_t = 0.02
    face_y = D + face_t / 2   # protrudes 2cm forward of body

    for row_i, dz in enumerate(drawer_z_centers):
        for col_i, dx in enumerate(drawer_xs):
            side = 'W' if col_i == 0 else 'E'
            tag = f"{row_i}_{side}"
            box(f"{name_prefix}_drawer_{tag}",
                (drawer_w, face_t, drawer_h),
                at(dx, face_y, dz),
                rotation=(0, 0, blender_yaw),
                material=mat_body)
            # Horizontal pull handle, centered on each drawer.
            # The cylinder's default axis is Z; rotating by -90° around
            # local Y lays it along local X. Then -facing_deg around Z
            # aligns it with the dresser's orientation.
            cylinder(f"{name_prefix}_handle_{tag}",
                     0.012, 0.12,
                     at(dx, face_y + face_t / 2 + 0.012, dz),
                     segments=8,
                     rotation=(0, -90, -facing_deg),
                     material=mat_handle)


def _closet_doors_double(name_prefix, location, size_wh, facing_deg,
                          mat_door, mat_knob):
    """Two hinged closet doors mounted in a wall opening. Doors are
    closed (flush with the wall) — NB2 paints "closet" from the prompt
    + the visible door geometry. Each door has a knob on its inner
    edge (where it meets the other door).

    `location`: (x, y, z) center of the closet opening on the wall.
    `size_wh`: (total width, height) of the closet opening.
    `facing_deg`: direction the doors face (away from the wall, into
        the room).
    """
    cx, cy, cz = location
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (cx + wx_off, cy + wy_off, z)

    total_w, height = size_wh
    door_w = total_w / 2 - 0.005      # tiny gap between door pair
    door_t = 0.04
    # Door panels — each centered at ±total_w/4 in local X
    for i, lx in enumerate([-(total_w / 4), +(total_w / 4)]):
        side = 'W' if i == 0 else 'E'
        box(f"{name_prefix}_door_{side}",
            (door_w, door_t, height),
            at(lx, door_t / 2, cz),
            rotation=(0, 0, blender_yaw),
            material=mat_door)
        # Knob on the INNER edge of each door (toward the center
        # where the two doors meet). Slightly forward of the door
        # face so it reads as a 3D knob rather than a painted decal.
        if i == 0:
            knob_lx = lx + door_w / 2 - 0.05
        else:
            knob_lx = lx - door_w / 2 + 0.05
        sphere(f"{name_prefix}_knob_{side}",
               0.025,
               at(knob_lx, door_t + 0.025, cz),
               material=mat_knob)


def _interior_door_closed(name_prefix, location, size_wh, facing_deg,
                           mat_door, mat_trim, mat_knob,
                           knob_side='R'):
    """Single closed interior door mounted in a wall opening: door
    panel + knob + 3-sided trim around the opening (top + left jamb +
    right jamb; no bottom trim since the door extends to the floor).

    Used for bathroom doors, hallway entry doors, office doors,
    bedroom doors, hotel room doors, etc. The door is rendered CLOSED
    by default — NB2 paints "open door" interpretations from the
    prompt where needed.

    `location`: (x, y, z) center of the door panel. The pivot is at
        the wall's interior face; the panel itself sits 2 cm in front
        of that face (its back face flush with the wall surface).
    `size_wh`: (width, height) of the door.
    `facing_deg`: direction the door faces (away from the wall, into
        the room).
    `knob_side`: 'L' or 'R' — which side of the door the knob is on,
        in the door's local frame ('R' = +X local). The caller may
        need to try both to find the cinematically correct side
        (typically: opposite the hinge side, on the side closer to
        the room's main action area).
    """
    cx, cy, cz = location
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (cx + wx_off, cy + wy_off, z)

    width, height = size_wh
    door_t = 0.04

    # Door panel — back face flush with the wall's interior surface
    box(f"{name_prefix}_door", (width, door_t, height),
        at(0, door_t / 2, cz),
        rotation=(0, 0, blender_yaw),
        material=mat_door)

    # Knob — sphere protruding from the door's interior face, at
    # standard knob height (1.0 m above floor). knob_side='R' places
    # it at +X local, 'L' at -X local.
    knob_lx_sign = +1 if knob_side == 'R' else -1
    knob_lx = knob_lx_sign * (width / 2 - 0.06)
    knob_z = cz - height / 2 + 1.0   # absolute z = 1.0 m above floor
    sphere(f"{name_prefix}_knob", 0.025,
           at(knob_lx, door_t + 0.025, knob_z),
           material=mat_knob)

    # Trim — top + two side jambs (3 sides; floor side has no trim
    # since door reaches the floor)
    trim_t = 0.03
    box(f"{name_prefix}_trim_top",
        (width + 2 * trim_t, trim_t, trim_t),
        at(0, trim_t / 2, cz + height / 2 + trim_t / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_trim)
    box(f"{name_prefix}_trim_L",
        (trim_t, trim_t, height),
        at(-(width / 2 + trim_t / 2), trim_t / 2, cz),
        rotation=(0, 0, blender_yaw),
        material=mat_trim)
    box(f"{name_prefix}_trim_R",
        (trim_t, trim_t, height),
        at(+(width / 2 + trim_t / 2), trim_t / 2, cz),
        rotation=(0, 0, blender_yaw),
        material=mat_trim)


# ===========================================================================
# RESTAURANT / HOSPITALITY HELPERS
# ===========================================================================
# Furniture and fixtures introduced for Restaurant Booth but reusable
# across diners, cafés, bars, hotel lobbies, and waiting areas.

def _restaurant_booth_bench(name_prefix, pivot_xy, facing_deg, length,
                             mat_frame, mat_cushion):
    """High-back upholstered booth bench. Pivot is at the back-bottom-
    center of the bench — i.e., the point on the floor where the back
    panel's exterior face touches the booth divider or wall behind.
    Local +Y is the direction the bench seat faces (across the table
    toward the partner on the opposite bench).

    Five parts: wooden back panel (vertical from floor to back top),
    seat structure box (wood frame supporting the seat cushion),
    upholstered seat cushion on top of the structure, upholstered
    back cushion in front of the back panel from seat level up, and
    the back cushion's slight gap-at-top so the wood frame is visible
    above the upholstery (a real-booth detail that NB2 reads as
    "professional restaurant bench" rather than "homemade box bench").

    Dimensions:
      seat depth: 0.42m (back panel front to seat front edge)
      seat height: 0.45m
      back height: 1.20m (high-back booth standard)
      back panel thickness: 0.08m
      back cushion thickness: 0.10m
      seat cushion thickness: 0.10m
    """
    px, py = pivot_xy
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    SEAT_DEPTH       = 0.42
    SEAT_H           = 0.45
    BACK_H           = 1.20
    BACK_T           = 0.08
    BACK_CUSHION_T   = 0.10
    SEAT_CUSHION_T   = 0.10
    BACK_CUSHION_GAP = 0.05    # gap at top of back where wood frame shows

    # Wooden back panel — full height, against the divider/wall behind
    box(f"{name_prefix}_back_panel",
        (length, BACK_T, BACK_H),
        at(0, BACK_T / 2, BACK_H / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_frame)

    # Seat structure — solid box from floor to under-cushion height
    seat_struct_y_start = BACK_T
    seat_struct_y_end   = SEAT_DEPTH
    seat_struct_d       = seat_struct_y_end - seat_struct_y_start
    seat_struct_y_c     = (seat_struct_y_start + seat_struct_y_end) / 2
    seat_struct_h       = SEAT_H - SEAT_CUSHION_T
    box(f"{name_prefix}_seat_structure",
        (length, seat_struct_d, seat_struct_h),
        at(0, seat_struct_y_c, seat_struct_h / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_frame)

    # Seat cushion (upholstered) on top of the structure
    box(f"{name_prefix}_seat_cushion",
        (length, seat_struct_d, SEAT_CUSHION_T),
        at(0, seat_struct_y_c, seat_struct_h + SEAT_CUSHION_T / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_cushion)

    # Back cushion (upholstered) — in front of the wooden back panel,
    # extending from seat top up to near the back panel top
    bc_y_c = BACK_T + BACK_CUSHION_T / 2
    bc_z_start = SEAT_H
    bc_z_end   = BACK_H - BACK_CUSHION_GAP
    bc_h       = bc_z_end - bc_z_start
    bc_z_c     = (bc_z_start + bc_z_end) / 2
    box(f"{name_prefix}_back_cushion",
        (length, BACK_CUSHION_T, bc_h),
        at(0, bc_y_c, bc_z_c),
        rotation=(0, 0, blender_yaw),
        material=mat_cushion)


def _wall_sconce(name_prefix, location, facing_deg,
                 mat_body, mat_emit,
                 body_size=(0.10, 0.04, 0.20),
                 shade_radius_top=0.07,
                 shade_height=0.10,
                 bulb_energy=20):
    """Wall-mounted sconce: flat backplate against a wall plus an
    upward-pointing emissive cone shade. A small warm point light is
    placed forward of the sconce body (in the room, outside any
    geometry) so it can radiate freely — same lesson as _table_lamp,
    where lights enclosed inside opaque cone shades contribute
    nothing to direct illumination.

    `location`: (x, y, z) center of the sconce's body on the wall.
    `facing_deg`: direction the sconce faces (away from the wall,
        into the room).
    """
    cx, cy, cz = location
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (cx + wx_off, cy + wy_off, z)

    body_w, body_d, body_h = body_size

    # Backplate body against wall — sits in front of the wall surface
    # by half its depth so its back face touches the wall.
    box(f"{name_prefix}_body", (body_w, body_d, body_h),
        at(0, body_d / 2, cz),
        rotation=(0, 0, blender_yaw),
        material=mat_body)

    # Emissive cone shade — vertical (axis along Z), narrower at bottom
    # wider at top, positioned just forward of the body so the cone
    # body protrudes into the room. The cone primitive has cap_ends=True
    # so light is enclosed; the bulb point light below handles actual
    # illumination.
    cone(f"{name_prefix}_shade",
         radius_bottom=shade_radius_top - 0.03,
         radius_top=shade_radius_top,
         height=shade_height,
         location=at(0, body_d + 0.03, cz + 0.05),
         segments=12,
         material=mat_emit)

    # Bulb — forward of the sconce body in open space
    point_light(f"{name_prefix}_bulb",
                energy=bulb_energy, color=(1.0, 0.85, 0.65),
                location=at(0, body_d + 0.10, cz))


# ===========================================================================
# TABLE + CHAIR HELPERS
# ===========================================================================
# General-purpose table and seating primitives. These will be reused
# heavily across Wave 2 and Wave 3: dining tables, conference tables,
# interrogation tables, courtroom counsel tables, hotel desks, office
# chairs, courtroom chairs, restaurant tables, hospital waiting room
# chairs, etc.

def _rect_table(name_prefix, location_xy, size_xyz,
                  mat_top, mat_legs, leg_inset=0.10):
    """Rectangular table — top slab + 4 corner legs.

    location_xy is the world (x, y) of the table footprint center on
    the floor. size_xyz = (width along X, length along Y, height Z).
    Top surface ends up at z = size_xyz[2].

    Legs are square cross-section, inset from the corners by
    `leg_inset` so they're visually distinct from the slab edges.
    """
    cx, cy = location_xy
    sx, sy, sz = size_xyz
    TOP_T = 0.04
    LEG_T = 0.05

    # Top slab
    box(f"{name_prefix}_top",
        (sx, sy, TOP_T),
        (cx, cy, sz - TOP_T / 2),
        material=mat_top)

    # 4 legs at corners (with inset from edge)
    leg_h = sz - TOP_T
    for ix, sign_x in enumerate([-1, +1]):
        for iy, sign_y in enumerate([-1, +1]):
            leg_x = cx + sign_x * (sx / 2 - leg_inset - LEG_T / 2)
            leg_y = cy + sign_y * (sy / 2 - leg_inset - LEG_T / 2)
            box(f"{name_prefix}_leg_{ix}{iy}",
                (LEG_T, LEG_T, leg_h),
                (leg_x, leg_y, leg_h / 2),
                material=mat_legs)


def _dining_chair(name_prefix, seat_center_xy, facing_deg,
                    mat_frame, mat_seat,
                    seat_size_xy=(0.45, 0.45),
                    seat_height=0.45,
                    back_height=0.50):
    """Dining/work chair — 4 legs + seat slab + vertical back panel.

    seat_center_xy is the world (x, y) of the seat top center;
    seat_height is the z of the seat top. The chair "faces" facing_deg
    — that's the direction the seated person looks. Local +Y in the
    chair's frame is FORWARD (the facing direction); local -Y is
    BACKWARD (where the backrest sits).

    The backrest is a single vertical panel at the back of the seat
    (local -Y side). NB2 paints chair-style details (slats, curves,
    upholstery cushioning) from prompt context.
    """
    px, py = seat_center_xy
    blender_yaw = -facing_deg
    sx, sy = seat_size_xy

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    SEAT_T = 0.04
    LEG_T  = 0.04
    BACK_T = 0.04

    # Seat slab
    box(f"{name_prefix}_seat",
        (sx, sy, SEAT_T),
        at(0, 0, seat_height - SEAT_T / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_seat)

    # 4 legs (square cross-section, slightly inset from seat corners)
    leg_h = seat_height - SEAT_T
    for ix, sign_x in enumerate([-1, +1]):
        for iy, sign_y in enumerate([-1, +1]):
            leg_lx = sign_x * (sx / 2 - LEG_T / 2 - 0.02)
            leg_ly = sign_y * (sy / 2 - LEG_T / 2 - 0.02)
            box(f"{name_prefix}_leg_{ix}{iy}",
                (LEG_T, LEG_T, leg_h),
                at(leg_lx, leg_ly, leg_h / 2),
                rotation=(0, 0, blender_yaw),
                material=mat_frame)

    # Backrest — vertical panel at local -Y side of seat
    back_y_local = -sy / 2 + BACK_T / 2
    back_z = seat_height + back_height / 2
    box(f"{name_prefix}_back",
        (sx, BACK_T, back_height),
        at(0, back_y_local, back_z),
        rotation=(0, 0, blender_yaw),
        material=mat_frame)


def _office_chair(name_prefix, seat_center_xy, facing_deg,
                    mat_frame, mat_seat,
                    seat_size_xy=(0.50, 0.50),
                    seat_height=0.45,
                    back_height=0.65,
                    base_radius=0.25):
    """Office/work chair — central pedestal + flat star base disc +
    seat slab + tall vertical back. Different footprint from
    _dining_chair: single central support post (not 4 corner legs)
    and a wider/taller back. NB2 paints 5 individual legs with
    casters, lumbar curve, and armrests from prompt context.

    seat_center_xy is the world (x, y) of the seat top center.
    Local +Y is FORWARD (the facing direction); local -Y is BACKWARD
    (where the backrest is).
    """
    px, py = seat_center_xy
    blender_yaw = -facing_deg
    sx, sy = seat_size_xy

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    SEAT_T = 0.06    # thicker than dining chair (cushion)
    BACK_T = 0.05

    # Seat slab (cushion)
    box(f"{name_prefix}_seat",
        (sx, sy, SEAT_T),
        at(0, 0, seat_height - SEAT_T / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_seat)

    # Pedestal post (vertical cylinder from base disc to seat bottom)
    pedestal_h = seat_height - SEAT_T - 0.04
    cylinder(f"{name_prefix}_pedestal",
             0.04, pedestal_h,
             at(0, 0, 0.04 + pedestal_h / 2),
             segments=12,
             material=mat_frame)

    # Star base — flat disc at floor level (NB2 paints individual
    # legs with casters from prompt; the disc is a sufficient
    # structural cue for "office chair with rolling base")
    cylinder(f"{name_prefix}_base",
             base_radius, 0.04,
             at(0, 0, 0.02),
             segments=24,
             material=mat_frame)

    # Backrest (vertical panel, slightly narrower than seat)
    back_y_local = -sy / 2 + BACK_T / 2
    back_z = seat_height + back_height / 2
    box(f"{name_prefix}_back",
        (sx * 0.85, BACK_T, back_height),
        at(0, back_y_local, back_z),
        rotation=(0, 0, blender_yaw),
        material=mat_frame)


# ===========================================================================
# BATHROOM HELPERS
# ===========================================================================

def _bathtub_alcove(name_prefix, pivot_xy, facing_deg,
                     length, width, height,
                     mat_porcelain, mat_faucet,
                     wall_thickness=0.05):
    """Alcove bathtub mounted against a wall on its long side. Five
    boxes form a hollow rectangular shell (4 walls + 1 floor) with a
    small vertical faucet body and handle on the back rim near one
    end. NB2 reads the hollow shell + faucet position as "alcove tub
    with surround" and paints tile, shower curtain or door, water,
    and dressing as the prompt directs.

    Pivot is at the back-bottom-center of the long side that's against
    the wall — i.e., the point on the floor where the back exterior
    face touches the wall the tub leans against. Local +X is along
    the length of the tub (parallel to the wall); local +Y is
    forward into the room (perpendicular to the wall).

    Faucet sits at the local -X end of the tub (the "head"); seater
    enters from the local +X end (the "foot"). Caller can flip by
    passing facing_deg ± 180.

    `length` is along local X (parallel to wall).
    `width` is along local Y (depth from wall into room).
    `height` is the rim height (Z direction).
    """
    px, py = pivot_xy
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    WT = wall_thickness

    # Bottom — basin floor, full footprint
    box(f"{name_prefix}_bottom",
        (length, width, WT),
        at(0, width / 2, WT / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_porcelain)

    # Back wall (against the room wall) — full length
    box(f"{name_prefix}_back",
        (length, WT, height),
        at(0, WT / 2, height / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_porcelain)

    # Front apron — full length, visible from the room
    box(f"{name_prefix}_apron",
        (length, WT, height),
        at(0, width - WT / 2, height / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_porcelain)

    # Two end walls (short sides) — slightly shorter so they fit
    # between the back and front
    for side, x_pos in [('L', -length / 2 + WT / 2),
                         ('R', +length / 2 - WT / 2)]:
        box(f"{name_prefix}_end_{side}",
            (WT, width - 2 * WT, height),
            at(x_pos, width / 2, height / 2),
            rotation=(0, 0, blender_yaw),
            material=mat_porcelain)

    # Faucet body — vertical cylinder rising from back rim, near
    # the local -X end ("head" of tub). Cylinders are Z-axis only,
    # so a vertical faucet column with a handle sphere on top is the
    # cleanest visual cue. NB2 paints spout details from the prompt.
    faucet_lx = -length / 2 + 0.15
    cylinder(f"{name_prefix}_faucet_body", 0.025, 0.15,
             at(faucet_lx, WT + 0.05, height + 0.075),
             segments=12,
             material=mat_faucet)
    sphere(f"{name_prefix}_faucet_handle", 0.03,
           at(faucet_lx, WT + 0.05, height + 0.18),
           material=mat_faucet)


def _toilet_floor_mount(name_prefix, pivot_xy, facing_deg,
                          mat_porcelain):
    """Floor-mount toilet against a wall. Three boxes: tank (back,
    full height to about 0.80m), bowl (front, half height), and seat
    lid (thin slab on top of bowl with slight inset).

    Pivot is at the back-bottom-center where the tank meets the floor
    and the wall behind. Local +Y is forward into the room (the seat
    opens forward, away from the wall).

    Bowl seat top is at z=0.45 — that's the action_zone z for
    "seated on toilet" beats.
    """
    px, py = pivot_xy
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    BASE_W   = 0.45    # width along local X
    TANK_D   = 0.20    # tank depth from wall (along local Y)
    TANK_H   = 0.80    # tank top from floor
    BOWL_D   = 0.30    # bowl depth (extends forward from tank front)
    BOWL_H   = 0.40    # bowl rim height from floor
    SEAT_T   = 0.05    # seat lid thickness

    # Tank — against the wall, tall
    box(f"{name_prefix}_tank",
        (BASE_W, TANK_D, TANK_H),
        at(0, TANK_D / 2, TANK_H / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_porcelain)

    # Bowl — forward of tank, low
    box(f"{name_prefix}_bowl",
        (BASE_W, BOWL_D, BOWL_H),
        at(0, TANK_D + BOWL_D / 2, BOWL_H / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_porcelain)

    # Seat lid — thin slab on top of bowl with slight inset so the
    # bowl rim is visible underneath
    box(f"{name_prefix}_seat",
        (BASE_W - 0.02, BOWL_D - 0.02, SEAT_T),
        at(0, TANK_D + BOWL_D / 2, BOWL_H + SEAT_T / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_porcelain)


# ===========================================================================
# STAIR HELPERS
# ===========================================================================
# Open-riser stair flight construction. Each step is two boxes (riser
# + tread); the diagonal underside of the flight is implied by the
# stepped silhouette. Reusable across any set with stairs — house
# foyers, apartment lofts, prison walkways, hotel grand staircases,
# courtroom stair-tiered seating (with adjusted dimensions).

def _stair_flight(name_prefix, pivot_xy, facing_deg,
                   width, num_steps, tread_depth, riser_height,
                   mat_tread, mat_riser):
    """Open-riser stair flight ascending in local +Y direction.

    Pivot is at the bottom of the flight, on the floor, where the
    front face of the first riser meets the floor (centered along
    the width). Local +Y is the climbing direction; local +X is
    along the width.

    For step i (1-indexed, i=1..num_steps):
      - Riser i: vertical face at local y=(i-1)*tread_depth,
                 z range from (i-1)*riser_height to i*riser_height.
      - Tread i: horizontal surface at z=i*riser_height, extending
                 from local y=(i-1)*tread_depth - NOSING (front, with
                 nosing overhang) to local y=i*tread_depth (back).

    Total run  = num_steps * tread_depth (plus NOSING overhang at base)
    Total rise = num_steps * riser_height
    """
    px, py = pivot_xy
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    TREAD_T = 0.04
    RISER_T = 0.04
    NOSING  = 0.025

    for i in range(1, num_steps + 1):
        z_top = i * riser_height
        z_bot = (i - 1) * riser_height
        y_riser = (i - 1) * tread_depth   # local y of riser front face

        # Riser — vertical face at the back of step i
        box(f"{name_prefix}_riser_{i:02d}",
            (width, RISER_T, riser_height),
            at(0, y_riser + RISER_T / 2, (z_top + z_bot) / 2),
            rotation=(0, 0, blender_yaw),
            material=mat_riser)

        # Tread — horizontal surface, with nosing overhang at front
        tread_y_min = y_riser - NOSING
        tread_y_max = y_riser + tread_depth
        tread_y_center = (tread_y_min + tread_y_max) / 2
        tread_y_length = tread_y_max - tread_y_min
        box(f"{name_prefix}_tread_{i:02d}",
            (width, tread_y_length, TREAD_T),
            at(0, tread_y_center, z_top - TREAD_T / 2),
            rotation=(0, 0, blender_yaw),
            material=mat_tread)


# ===========================================================================
# OFFICE / INSTITUTIONAL HELPERS
# ===========================================================================
# Furniture and fixtures common to commercial/government office
# environments — police bullpens, hospital nurses' stations, court
# clerks, prison administration, etc.

def _filing_cabinet(name_prefix, location_xy, facing_deg,
                      mat_body, mat_handle,
                      width=0.45, depth=0.50, height=1.30,
                      n_drawers=4):
    """Tall metal filing cabinet with N drawer-pull handles.

    location_xy is the world (x, y) of the cabinet's footprint
    center on the floor. Local +Y is the direction the drawers
    face (the side they pull out from).

    Body is a single solid box; handles are small horizontal bars
    on the front face for drawer cues. NB2 paints actual drawer
    divisions, labels, dents, and patina from prompt context.
    """
    px, py = location_xy
    blender_yaw = -facing_deg

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    # Body
    box(f"{name_prefix}_body",
        (width, depth, height),
        at(0, 0, height / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_body)

    # Drawer handles on front face (local +Y direction)
    drawer_h = height / n_drawers
    for i in range(n_drawers):
        drawer_z_center = i * drawer_h + drawer_h / 2
        box(f"{name_prefix}_handle_{i}",
            (width * 0.4, 0.03, 0.03),
            at(0, depth / 2 + 0.015, drawer_z_center),
            rotation=(0, 0, blender_yaw),
            material=mat_handle)


def _bookshelf(name_prefix, location_xy, facing_deg,
                 mat_frame, mat_books,
                 width=1.20, depth=0.40, height=1.80,
                 n_shelves=4):
    """Tall bookshelf cabinet with horizontal shelves and a
    "books block" on each shelf representing the books (NB2 paints
    book spines / titles / colors from prompt context).

    location_xy is the world (x, y) of the bookshelf's footprint
    center on the floor. Local +Y is the open front (where books
    face out).

    Composition: a hollow-feeling outer frame (sides + top + bottom +
    back panel), N horizontal shelf dividers, and a thinner "books
    block" sitting on each shelf level. The books block is recessed
    slightly inside the frame so the side walls of the shelf are
    visible, giving depth.

    Reusable for: captain's office, judge's chambers, lawyer's
    office, library, study, courtroom, professor's office, doctor's
    private office.
    """
    px, py = location_xy
    blender_yaw = -facing_deg
    side_t = 0.025                  # frame side thickness
    shelf_t = 0.025                 # horizontal shelf thickness
    back_t = 0.02                   # back panel thickness
    book_inset = 0.04               # books recessed from front
    book_height_frac = 0.85         # books take 85% of shelf compartment

    def at(lx, ly, z):
        wx_off, wy_off = _rotate_xy(lx, ly, facing_deg)
        return (px + wx_off, py + wy_off, z)

    # Frame: left side, right side, top, bottom — a hollow outer box
    # Left side panel
    box(f"{name_prefix}_side_L",
        (side_t, depth, height),
        at(-(width - side_t) / 2, 0, height / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_frame)
    # Right side panel
    box(f"{name_prefix}_side_R",
        (side_t, depth, height),
        at((width - side_t) / 2, 0, height / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_frame)
    # Top (lid)
    box(f"{name_prefix}_top",
        (width, depth, shelf_t),
        at(0, 0, height - shelf_t / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_frame)
    # Bottom
    box(f"{name_prefix}_bottom",
        (width, depth, shelf_t),
        at(0, 0, shelf_t / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_frame)
    # Back panel (at local -Y, the wall side)
    box(f"{name_prefix}_back",
        (width, back_t, height),
        at(0, -(depth - back_t) / 2, height / 2),
        rotation=(0, 0, blender_yaw),
        material=mat_frame)

    # Compute compartment heights (n_shelves dividers create n_shelves+1
    # compartments, but the bottom and top are the frame, so we add
    # n_shelves-1 internal dividers and have n_shelves compartments)
    interior_h = height - 2 * shelf_t
    compartment_h = interior_h / n_shelves

    # Internal shelf dividers (n_shelves - 1 of them)
    for i in range(1, n_shelves):
        z = shelf_t + i * compartment_h
        box(f"{name_prefix}_shelf_{i}",
            (width - 2 * side_t, depth - back_t, shelf_t),
            at(0, back_t / 2, z + shelf_t / 2),
            rotation=(0, 0, blender_yaw),
            material=mat_frame)

    # Books block on each shelf (one per compartment)
    book_w = width - 2 * side_t - 0.02
    book_d = depth - back_t - book_inset
    book_h = compartment_h * book_height_frac
    for i in range(n_shelves):
        compartment_bottom = shelf_t + i * compartment_h + (
            shelf_t if i > 0 else 0)
        z_center = compartment_bottom + book_h / 2
        # Books block sits recessed from front, against back panel
        book_y = back_t / 2 - book_inset / 2
        box(f"{name_prefix}_books_{i}",
            (book_w, book_d, book_h),
            at(0, book_y, z_center),
            rotation=(0, 0, blender_yaw),
            material=mat_books)


def _vertical_bars_wall(name_prefix, location_xy_center, axis,
                          wall_length, height, mat_bars,
                          bar_radius=0.020, bar_spacing=0.20,
                          rail_thickness=0.10, rail_width=0.06,
                          z_floor=0):
    """Vertical-bars wall: top rail + bottom rail + N vertical bars
    between. The institutional confinement vocabulary of jail cells,
    cages, security gates, kennels, and zoo enclosures.

    location_xy_center: (x, y) world position of the center of the
                        wall on the floor
    axis:               'x' or 'y' — direction the wall runs (the
                        long axis of the rails)
    wall_length:        length along the long axis
    height:             total height including top + bottom rails
    mat_bars:           material for both rails and bars
    bar_radius:         vertical bar radius (default 0.020 = 4cm bars)
    bar_spacing:        spacing between adjacent bars (default 0.20m)
    rail_thickness:     vertical thickness of top/bottom rails
    rail_width:         horizontal thickness of the rails (and the
                        bars-wall plane)

    Geometry is continuous (no door cutout). For cells with visible
    door cues, NB2 paints the hinged-gate frame, lock, and hinges
    from prompt context — the bars-wall reads as a uniform field
    of vertical bars and NB2 stylizes a section as the door.

    Reusable for: police holding cells, prison cells, jail cell
    blocks, animal cages, kennel runs, security gates, parking
    gates, wine cellar gates, military brig cells, psych ward
    observation room (alternative to glass).
    """
    cx, cy = location_xy_center
    bar_height = height - 2 * rail_thickness
    bar_z_center = z_floor + rail_thickness + bar_height / 2
    n_bars = int(wall_length / bar_spacing) + 1
    actual_span = (n_bars - 1) * bar_spacing

    if axis == 'y':    # wall runs in Y direction
        # Top rail
        box(f"{name_prefix}_top_rail",
            (rail_width, wall_length, rail_thickness),
            (cx, cy, z_floor + height - rail_thickness / 2),
            material=mat_bars)
        # Bottom rail
        box(f"{name_prefix}_bot_rail",
            (rail_width, wall_length, rail_thickness),
            (cx, cy, z_floor + rail_thickness / 2),
            material=mat_bars)
        # Vertical bars
        y_start = cy - actual_span / 2
        for i in range(n_bars):
            cylinder(f"{name_prefix}_bar_{i}",
                     bar_radius, bar_height,
                     (cx, y_start + i * bar_spacing, bar_z_center),
                     segments=8,
                     material=mat_bars)
    else:    # axis == 'x', wall runs in X direction
        box(f"{name_prefix}_top_rail",
            (wall_length, rail_width, rail_thickness),
            (cx, cy, z_floor + height - rail_thickness / 2),
            material=mat_bars)
        box(f"{name_prefix}_bot_rail",
            (wall_length, rail_width, rail_thickness),
            (cx, cy, z_floor + rail_thickness / 2),
            material=mat_bars)
        x_start = cx - actual_span / 2
        for i in range(n_bars):
            cylinder(f"{name_prefix}_bar_{i}",
                     bar_radius, bar_height,
                     (x_start + i * bar_spacing, cy, bar_z_center),
                     segments=8,
                     material=mat_bars)


def _ceiling_fluorescent(name, location_xy, ceiling_z,
                           size_xy=(1.20, 0.30),
                           panel_mat="EMISSIVE_FLUORESCENT",
                           light_energy=300,
                           light_color=(0.92, 0.97, 1.0)):
    """Ceiling-recessed rectangular fluorescent fixture. Flat
    emissive panel flush with the ceiling, with a point light
    just below for actual illumination.

    Default size (1.20m × 0.30m) matches a standard 2x4 commercial
    troffer. NB2 paints louvers/diffusers/yellowing from prompt
    context.

    Default light color is slightly cool-white (the institutional
    fluorescent feel); override for daylight (5000K-6500K) or
    warm white (3000K) variants.
    """
    cx, cy = location_xy
    sx, sy = size_xy

    # Emissive panel flush with ceiling
    box(f"{name}_panel",
        (sx, sy, 0.04),
        (cx, cy, ceiling_z - 0.02),
        material=panel_mat)

    # Point light just below the panel
    point_light(f"{name}_light",
                energy=light_energy,
                color=light_color,
                location=(cx, cy, ceiling_z - 0.30))


# ===========================================================================
# WAREHOUSE
# ===========================================================================

