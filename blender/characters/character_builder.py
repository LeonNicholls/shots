"""
character_builder.py
====================
Parametric, modular low-poly humanoid builder for Blender (bpy).

Design goals (mirrors the standing_set_builders registry pattern):
  - A shared parametric BODY base mesh driven by proportions.
  - Swappable MODULES (head, hair, headwear, top, bottom, shoes, accessories).
  - A flat MATERIAL PALETTE shared across all characters.
  - A CHARACTER_BUILDERS registry so a single spec/string instantiates a role.
  - Consumes a character JSON spec (parallels scene_builder consuming movie_sequence.json).
  - A simple deform armature + automatic envelope weights.

Reference look: blocky modular crew (medic / cop / office / hi-vis / etc.)
where one body base carries interchangeable uniforms and headwear.

Usage inside Blender:
    blender --background --python character_builder.py -- --spec characters.json
or from the Blender Python console:
    import character_builder as cb
    cb.build_character(cb.SPEC_EXAMPLES["police_officer"])
    cb.build_from_json("characters.json")

CRITICAL (same lesson as the set builders): every builder must be entered in
CHARACTER_BUILDERS or it silently never runs. Register at bottom of file.
"""

import bpy
import bmesh
import json
import sys
import math
from dataclasses import dataclass, field, asdict
from mathutils import Vector


# ----------------------------------------------------------------------------
# MATERIAL PALETTE
# ----------------------------------------------------------------------------
# Flat, unlit-ish low-poly colors. Keyed by name so modules reference by string.
# RGBA, linear-ish sRGB values (Blender expects linear; these are close enough
# for stylized flat shading and read correctly under EEVEE).

PALETTE = {
    # skin tones
    "skin_light":     (0.92, 0.76, 0.62, 1.0),
    "skin_medium":    (0.74, 0.55, 0.40, 1.0),
    "skin_tan":       (0.80, 0.62, 0.46, 1.0),
    "skin_dark":      (0.45, 0.30, 0.20, 1.0),
    # hair
    "hair_black":     (0.06, 0.06, 0.07, 1.0),
    "hair_brown":     (0.25, 0.16, 0.09, 1.0),
    "hair_blond":     (0.78, 0.64, 0.35, 1.0),
    "hair_gray":      (0.62, 0.62, 0.64, 1.0),
    # uniforms / clothing
    "medic_blue":     (0.20, 0.55, 0.85, 1.0),
    "cop_blue":       (0.18, 0.42, 0.72, 1.0),
    "cop_navy":       (0.10, 0.13, 0.20, 1.0),
    "ranger_green":   (0.22, 0.42, 0.30, 1.0),
    "suit_navy":      (0.10, 0.12, 0.18, 1.0),
    "shirt_white":    (0.92, 0.92, 0.93, 1.0),
    "skirt_black":    (0.10, 0.10, 0.11, 1.0),
    "hivis_orange":   (0.95, 0.45, 0.10, 1.0),
    "hivis_silver":   (0.80, 0.82, 0.85, 1.0),
    "pink_tee":       (0.90, 0.35, 0.55, 1.0),
    "denim":          (0.22, 0.30, 0.42, 1.0),
    "prisoner_orange":(0.92, 0.52, 0.12, 1.0),
    "apron_red":      (0.62, 0.16, 0.16, 1.0),
    "olive_shirt":    (0.40, 0.45, 0.25, 1.0),
    "khaki":          (0.78, 0.68, 0.48, 1.0),
    # accents
    "tie_dark":       (0.12, 0.14, 0.22, 1.0),
    "badge_gold":     (0.85, 0.68, 0.20, 1.0),
    "belt_black":     (0.07, 0.07, 0.08, 1.0),
    "shoe_black":     (0.08, 0.08, 0.09, 1.0),
    "shoe_brown":     (0.30, 0.18, 0.10, 1.0),
    "cap_white":      (0.90, 0.90, 0.92, 1.0),
    "helmet_white":   (0.92, 0.92, 0.92, 1.0),
    "helmet_yellow":  (0.92, 0.78, 0.12, 1.0),
    "fire_red":       (0.62, 0.10, 0.10, 1.0),
    # added role colors (from reference packs)
    "scrubs_teal":    (0.10, 0.62, 0.58, 1.0),
    "dress_mauve":    (0.45, 0.32, 0.34, 1.0),
    "leather_black":  (0.13, 0.13, 0.15, 1.0),
    "hoodie_olive":   (0.36, 0.40, 0.24, 1.0),
    "polo_blue":      (0.18, 0.40, 0.75, 1.0),
    "cardigan_gray":  (0.42, 0.43, 0.46, 1.0),
    "shorts_purple":  (0.55, 0.20, 0.60, 1.0),
    "tank_white":     (0.93, 0.93, 0.94, 1.0),
    "turnout_tan":    (0.74, 0.66, 0.48, 1.0),
    "tshirt_gray":    (0.55, 0.56, 0.58, 1.0),
    "skirt_gray":     (0.55, 0.56, 0.58, 1.0),
    "jeans_blue":     (0.26, 0.34, 0.48, 1.0),
    # extra variety colors
    "burgundy":       (0.42, 0.14, 0.18, 1.0),
    "mustard":        (0.78, 0.60, 0.18, 1.0),
    "teal_shirt":     (0.16, 0.45, 0.48, 1.0),
    "navy_dress":     (0.16, 0.18, 0.30, 1.0),
    "lavender":       (0.62, 0.55, 0.72, 1.0),
    "forest_green":   (0.16, 0.34, 0.22, 1.0),
    "rust_orange":    (0.72, 0.36, 0.16, 1.0),
    "charcoal":       (0.18, 0.19, 0.21, 1.0),
    "cream_shirt":    (0.88, 0.84, 0.72, 1.0),
    "slate_blue":     (0.34, 0.42, 0.55, 1.0),
    "plum_skirt":     (0.34, 0.20, 0.32, 1.0),
    "glasses_dark":   (0.05, 0.05, 0.06, 1.0),
    "eye_dark":       (0.14, 0.12, 0.11, 1.0),
}

_MAT_CACHE = {}

# specs captured at build time so GLB export can rebuild each character at the
# world origin (avoids moving already-placed objects, which desyncs mesh/rig).
_BUILT_SPECS = []


def get_material(name):
    """Return a cached flat material for a palette key (creates on demand)."""
    if name in _MAT_CACHE:
        return _MAT_CACHE[name]
    color = PALETTE.get(name, (0.8, 0.0, 0.8, 1.0))  # magenta = missing key
    mat = bpy.data.materials.new(name=f"M_{name}")
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = 0.85
        if "Specular IOR Level" in bsdf.inputs:        # Blender 4.x
            bsdf.inputs["Specular IOR Level"].default_value = 0.1
        elif "Specular" in bsdf.inputs:                # Blender 3.x
            bsdf.inputs["Specular"].default_value = 0.1
    mat.diffuse_color = color
    _MAT_CACHE[name] = mat
    return mat


def assign_material(obj, mat_name, slot_face_map=None):
    """Assign material(s) to obj. slot_face_map: {mat_name: [face_indices]}."""
    if slot_face_map:
        names = list(slot_face_map.keys())
        for n in names:
            obj.data.materials.append(get_material(n))
        idx = {n: i for i, n in enumerate(names)}
        for n, faces in slot_face_map.items():
            for f in faces:
                obj.data.polygons[f].material_index = idx[n]
    else:
        obj.data.materials.clear()
        obj.data.materials.append(get_material(mat_name))


# ----------------------------------------------------------------------------
# CHARACTER SPEC
# ----------------------------------------------------------------------------

@dataclass
class CharacterSpec:
    name: str = "character"
    # proportions (meters)
    height: float = 1.80
    build: float = 1.0          # 0.85 slim ... 1.25 heavy (limb/torso width mult)
    head_scale: float = 1.0
    # modules (palette keys or module identifiers)
    skin: str = "skin_medium"
    hair: str = "hair_brown"        # or "none"
    hair_style: str = "short"       # short | bun | long | bald
    headwear: str = "none"          # none|cop_cap|ranger_cap|hardhat|hardhat_yellow|ballcap|fire_helmet|beret
    top: str = "medic_blue"
    top_style: str = "shirt"        # shirt | suit | tee | jumpsuit | vest_over
    vest: str = "none"              # none | hivis_orange (worn over top)
    apron: str = "none"             # none | apron_red (front panel over top)
    bottom: str = "denim"
    bottom_style: str = "pants"     # pants | skirt | shorts | dress
    shoes: str = "shoe_black"
    glasses: bool = False
    tie: str = "none"               # none | tie_dark
    badge: bool = False
    location: tuple = (0.0, 0.0, 0.0)
    rotation_z: float = 0.0
    smooth: bool = True             # angle-based shade smoothing (curves smooth, edges crisp)
    smooth_angle: float = 60.0      # edges sharper than this (deg) stay flat-shaded
    bevel: bool = True              # chamfer box corners so the silhouette reads rounded
    bevel_width: float = 0.012      # bevel size in meters (small = subtle rounding)
    bevel_segments: int = 2         # chamfer segments (1-2 keeps it low-poly)

    def to_json(self):
        return asdict(self)


# ----------------------------------------------------------------------------
# LOW-LEVEL GEOMETRY HELPERS
# ----------------------------------------------------------------------------

def _new_mesh_obj(name):
    me = bpy.data.meshes.new(name)
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


def box(name, center, size, mat):
    """Create a low-poly box (8 verts) centered at `center` with (x,y,z) size."""
    cx, cy, cz = center
    sx, sy, sz = (s / 2.0 for s in size)
    ob = _new_mesh_obj(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bm.to_mesh(ob.data)
    bm.free()
    ob.scale = (size[0], size[1], size[2])
    ob.location = (cx, cy, cz)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.transform_apply(location=True, scale=True, rotation=True)
    assign_material(ob, mat)
    return ob


def tapered_box(name, center, size_bottom, size_top, mat, segments=1):
    """A box whose top face is scaled relative to bottom — for tapered limbs/torso."""
    cx, cy, cz = center
    h = size_bottom[2]
    ob = _new_mesh_obj(name)
    bm = bmesh.new()
    bw, bd = size_bottom[0] / 2, size_bottom[1] / 2
    tw, td = size_top[0] / 2, size_top[1] / 2
    z0, z1 = -h / 2, h / 2
    v = [
        bm.verts.new((-bw, -bd, z0)), bm.verts.new((bw, -bd, z0)),
        bm.verts.new((bw, bd, z0)),   bm.verts.new((-bw, bd, z0)),
        bm.verts.new((-tw, -td, z1)), bm.verts.new((tw, -td, z1)),
        bm.verts.new((tw, td, z1)),   bm.verts.new((-tw, td, z1)),
    ]
    bm.faces.new((v[0], v[1], v[2], v[3]))
    bm.faces.new((v[7], v[6], v[5], v[4]))
    bm.faces.new((v[0], v[4], v[5], v[1]))
    bm.faces.new((v[1], v[5], v[6], v[2]))
    bm.faces.new((v[2], v[6], v[7], v[3]))
    bm.faces.new((v[3], v[7], v[4], v[0]))
    bm.normal_update()
    bm.to_mesh(ob.data)
    bm.free()
    ob.location = (cx, cy, cz)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.transform_apply(location=True)
    assign_material(ob, mat)
    return ob


def tapered_cylinder(name, center, size_bottom, size_top, mat, sides=8):
    """A low-poly cylinder/tube with bottom and top elliptical caps that can
    differ in size (for tapered limbs). Same signature as tapered_box so it's a
    drop-in swap: size_* = (x_diameter, y_diameter, height). `sides` controls the
    cross-section polygon — 6-8 reads as round while staying low-poly.
    """
    import math as _m
    cx, cy, cz = center
    h = size_bottom[2]
    brx, bry = size_bottom[0] / 2.0, size_bottom[1] / 2.0   # bottom radii
    trx, try_ = size_top[0] / 2.0, size_top[1] / 2.0        # top radii
    z0, z1 = -h / 2.0, h / 2.0
    ob = _new_mesh_obj(name)
    bm = bmesh.new()

    bottom_ring, top_ring = [], []
    for i in range(sides):
        a = 2.0 * _m.pi * i / sides
        ca, sa = _m.cos(a), _m.sin(a)
        bottom_ring.append(bm.verts.new((ca * brx, sa * bry, z0)))
        top_ring.append(bm.verts.new((ca * trx, sa * try_, z1)))

    # side quads
    for i in range(sides):
        j = (i + 1) % sides
        bm.faces.new((bottom_ring[i], bottom_ring[j], top_ring[j], top_ring[i]))
    # caps (n-gons)
    bm.faces.new(list(reversed(bottom_ring)))
    bm.faces.new(top_ring)

    bm.normal_update()
    bm.to_mesh(ob.data)
    bm.free()
    ob.location = (cx, cy, cz)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.transform_apply(location=True)
    assign_material(ob, mat)
    return ob


def low_sphere(name, center, radius, mat, segments=6, rings=4):
    """A faceted low-poly sphere for heads."""
    ob = _new_mesh_obj(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=rings,
                              radius=radius)
    bm.to_mesh(ob.data)
    bm.free()
    ob.location = center
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.transform_apply(location=True)
    # flat-ish low-poly read
    for p in ob.data.polygons:
        p.use_smooth = False
    assign_material(ob, mat)
    return ob


def join(objs, name):
    """Join a list of mesh objects into one, preserving material slots."""
    objs = [o for o in objs if o is not None]
    if not objs:
        return None
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    joined = bpy.context.view_layer.objects.active
    joined.name = name
    return joined


# ----------------------------------------------------------------------------
# BODY + MODULE BUILDERS
# ----------------------------------------------------------------------------
# All proportions are expressed as fractions of total `height` so a single
# `height` param scales the whole figure. `build` widens limbs/torso.

def build_body(spec: CharacterSpec):
    """Construct the full character as a list of parts, return joined object.

    Proportion model (8-head figure, fractions of total height H):
        ground .. ankle   0.00 - 0.05
        ankle  .. knee    0.05 - 0.27
        knee   .. crotch  0.27 - 0.47
        crotch .. waist   0.47 - 0.58   (pelvis, widens up)
        waist  .. chest   0.58 - 0.72   (ribcage, widens up to shoulders)
        chest  .. shoulder0.72 - 0.78
        neck             0.78 - 0.84
        head             0.84 - 0.95
    Arms HANG DOWN at the sides (long axis = Z), not out sideways.
    """
    H = spec.height
    b = spec.build
    parts = []

    # vertical anatomy stations
    z_ankle    = 0.05 * H
    z_knee     = 0.27 * H
    z_crotch   = 0.47 * H
    z_waist    = 0.58 * H
    z_chest    = 0.72 * H
    z_shoulder = 0.78 * H
    z_neck_top = 0.84 * H
    z_head_c   = 0.895 * H

    # widths (half-extents handled inside box(); these are full sizes)
    hip_w      = 0.20 * H * b
    waist_w    = 0.17 * H * b
    chest_w    = 0.21 * H * b
    shoulder_w = 0.27 * H * b
    depth      = 0.13 * H
    leg_gap    = 0.055 * H          # legs close together, small gap
    skin = spec.skin

    # jumpsuit: one garment covers torso AND legs -> legs take the top color.
    # apron: a front panel over the normal top; legs keep spec.bottom.
    if spec.top_style == "jumpsuit":
        leg_color = spec.top
        pelvis_color = spec.top
    else:
        leg_color = spec.bottom
        pelvis_color = spec.bottom

    # ---- PELVIS (bridges the legs so there's no gap at the crotch) ----
    parts.append(tapered_box("pelvis", (0, 0, (z_crotch + z_waist) / 2),
                 (hip_w, depth, (z_waist - z_crotch)),
                 (waist_w, depth * 0.95, (z_waist - z_crotch)),
                 pelvis_color))

    # ---- LEGS / BOTTOM ----
    if spec.bottom_style in ("skirt", "dress"):
        # A-line skirt/dress: narrow at the waist (top), wide at the hem (bottom).
        # dress hangs lower (to mid-shin); skirt to upper thigh.
        skirt_top = z_waist + 0.01 * H
        skirt_bot = (z_ankle + z_knee) / 2 + 0.04 * H if spec.bottom_style == "dress" \
                    else z_crotch - 0.10 * H
        skirt_h = skirt_top - skirt_bot
        hem_w = hip_w * (1.30 if spec.bottom_style == "dress" else 1.45)
        parts.append(tapered_box(spec.bottom_style, (0, 0, (skirt_top + skirt_bot) / 2),
                                  (hem_w, depth * 1.15, skirt_h),            # bottom = wide hem
                                  (waist_w * 1.05, depth * 0.98, skirt_h),   # top = narrow waist
                                  spec.bottom))
        # bare lower legs (skin) from hem down to ankle
        for side in (-1, 1):
            cx = side * leg_gap
            parts.append(tapered_cylinder(f"leg_{side}",
                         (cx, 0, (z_ankle + skirt_bot) / 2),
                         (0.085 * H * b, 0.10 * H, (skirt_bot - z_ankle)),
                         (0.065 * H * b, 0.075 * H, (skirt_bot - z_ankle)), skin))
    else:
        # pants (full leg) or shorts (cloth to mid-thigh, bare shin below)
        shorts = spec.bottom_style == "shorts"
        thigh_bot = (z_knee + z_crotch) / 2 if shorts else z_knee
        for side in (-1, 1):
            cx = side * leg_gap
            # thigh: trouser/shorts cloth color
            parts.append(tapered_cylinder(f"thigh_{side}",
                         (cx, 0, (thigh_bot + z_crotch) / 2),
                         (0.105 * H * b, 0.12 * H, (z_crotch - thigh_bot)),
                         (0.095 * H * b, 0.11 * H, (z_crotch - thigh_bot)),
                         leg_color))
            # shin: trouser color for pants, bare skin for shorts
            parts.append(tapered_cylinder(f"shin_{side}",
                         (cx, 0, (z_ankle + thigh_bot) / 2),
                         (0.085 * H * b, 0.10 * H, (thigh_bot - z_ankle)),
                         (0.075 * H * b, 0.09 * H, (thigh_bot - z_ankle)),
                         skin if shorts else leg_color))

    # ---- SHOES ---- (toes point -Y, the front, same direction as the nose)
    for side in (-1, 1):
        cx = side * leg_gap
        parts.append(box(f"shoe_{side}", (cx, -0.04 * H, z_ankle * 0.5),
                         (0.095 * H * b, 0.20 * H, z_ankle), spec.shoes))

    # ---- TORSO: two stacked tapers giving a real waist ----
    torso_top = spec.top
    # lower torso: waist (narrow) -> chest (wide)
    parts.append(tapered_box("torso_lower", (0, 0, (z_waist + z_chest) / 2),
                 (waist_w, depth * 0.95, (z_chest - z_waist)),
                 (chest_w, depth, (z_chest - z_waist)),
                 torso_top))
    # upper torso / shoulders: chest -> shoulder (widest)
    parts.append(tapered_box("torso_upper", (0, 0, (z_chest + z_shoulder) / 2),
                 (chest_w, depth, (z_shoulder - z_chest)),
                 (shoulder_w, depth * 1.02, (z_shoulder - z_chest)),
                 torso_top))

    # suit / shirt collar accents
    if spec.top_style == "suit":
        parts.append(box("collar", (0, -depth * 0.55, z_shoulder - 0.01 * H),
                         (0.13 * H, 0.04 * H, 0.05 * H), "shirt_white"))
    if spec.tie != "none":
        parts.append(box("tie", (0, -depth * 0.52, (z_waist + z_chest) / 2 + 0.04 * H),
                         (0.035 * H, 0.02 * H, 0.20 * H), spec.tie))
    if spec.badge:
        parts.append(box("badge", (0.08 * H, -depth * 0.5, z_chest + 0.03 * H),
                         (0.035 * H, 0.01 * H, 0.045 * H), "badge_gold"))

    # ---- HI-VIS VEST (worn over) ----
    if spec.vest != "none":
        parts.append(tapered_box("vest", (0, 0, (z_waist + z_chest) / 2 + 0.02 * H),
                     (waist_w * 1.1, depth * 1.15, (z_chest - z_waist) + 0.06 * H),
                     (chest_w * 1.08, depth * 1.1, (z_chest - z_waist) + 0.06 * H),
                     spec.vest))
        parts.append(box("vest_stripe", (0, -depth * 0.62, z_chest - 0.02 * H),
                         (chest_w * 0.9, 0.005 * H, 0.035 * H), "hivis_silver"))

    # ---- APRON (front panel: bib over chest + skirt past the waist) ----
    if spec.apron != "none":
        # bib (chest)
        parts.append(box("apron_bib", (0, -depth * 0.56, (z_waist + z_chest) / 2 + 0.02 * H),
                         (0.16 * H, 0.01 * H, (z_chest - z_waist) + 0.04 * H), spec.apron))
        # lower panel hanging past the waist toward the thighs
        apron_lo_top = z_waist
        apron_lo_bot = z_crotch - 0.06 * H
        parts.append(box("apron_skirt", (0, -depth * 0.58, (apron_lo_top + apron_lo_bot) / 2),
                         (0.20 * H, 0.01 * H, (apron_lo_top - apron_lo_bot)), spec.apron))
        # waist tie stripe
        parts.append(box("apron_tie", (0, -depth * 0.58, z_waist + 0.005 * H),
                         (0.30 * H, 0.008 * H, 0.02 * H), spec.apron))

    # ---- BELT ----
    parts.append(box("belt", (0, 0, z_waist - 0.005 * H),
                     (waist_w * 1.05, depth * 1.02, 0.025 * H), "belt_black"))

    # ---- ARMS: hang DOWN at the sides (long axis = Z) ----
    # Tuck the arm so its inner edge sits just at the shoulder corner instead
    # of jutting out. No sphere cap; the sleeve's wider top reads as the shoulder.
    sleeve = spec.top
    arm_w     = 0.07 * H * b                 # arm thickness (X)
    arm_x     = shoulder_w / 2 - arm_w * 0.15  # inner edge meets torso corner
    arm_top_z = z_shoulder - 0.005 * H
    arm_bot_z = z_crotch + 0.04 * H          # hands end ~upper thigh
    arm_len   = arm_top_z - arm_bot_z
    arm_cz    = (arm_top_z + arm_bot_z) / 2
    for side in (-1, 1):
        sx = side * arm_x
        # sleeve: slightly wider at the shoulder, tapering to the wrist
        parts.append(tapered_cylinder(f"arm_{side}", (sx, 0, arm_cz),
                     (arm_w * 0.85, 0.075 * H, arm_len),     # wrist (bottom)
                     (arm_w, 0.09 * H, arm_len),             # shoulder (top, wider)
                     sleeve))
        # small deltoid wedge to soften the shoulder corner (not a ball)
        parts.append(box(f"deltoid_{side}",
                     (sx - side * arm_w * 0.15, 0, arm_top_z - 0.02 * H),
                     (arm_w * 1.1, 0.10 * H, 0.06 * H), sleeve))
        # hand at the bottom of the arm
        parts.append(box(f"hand_{side}", (sx, 0, arm_bot_z - 0.02 * H),
                         (0.055 * H, 0.05 * H, 0.07 * H), skin))

    # ---- NECK (narrow) ----
    nh = z_neck_top - z_shoulder
    parts.append(tapered_cylinder("neck", (0, 0, (z_shoulder + z_neck_top) / 2),
                     (0.06 * H, 0.06 * H, nh),
                     (0.055 * H, 0.055 * H, nh), skin, sides=8))

    # ---- HEAD (smaller, slightly egg-shaped) ----
    head_r = 0.072 * H * spec.head_scale
    head = low_sphere("head", (0, 0, z_head_c), head_r, skin,
                      segments=8, rings=6)
    head.scale = (1.0, 1.05, 1.18)   # taller than wide -> less bobblehead
    bpy.context.view_layer.objects.active = head
    bpy.ops.object.transform_apply(scale=True)
    parts.append(head)
    # jaw/chin block to flatten the face front
    parts.append(box("jaw", (0, -head_r * 0.5, z_head_c - head_r * 0.55),
                     (head_r * 1.1, head_r * 0.9, head_r * 0.7), skin))
    # simple nose nub
    parts.append(box("nose", (0, -head_r * 1.0, z_head_c - head_r * 0.1),
                     (0.018 * H, 0.025 * H, 0.022 * H), skin))
    # eyes: small dark boxes set just proud of the face, flanking the nose
    eye_z = z_head_c + head_r * 0.12
    eye_x = head_r * 0.42
    eye_y = -head_r * 0.96
    for side in (-1, 1):
        parts.append(box(f"eye_{side}", (side * eye_x, eye_y, eye_z),
                         (head_r * 0.34, 0.012 * H, head_r * 0.22), "eye_dark"))

    # ---- HAIR ----
    if spec.hair_style != "bald" and spec.hair != "none":
        if spec.hair_style == "bun":
            parts.append(low_sphere("hair_cap", (0, 0.01 * H, z_head_c + head_r * 0.35),
                         head_r * 1.08, spec.hair, segments=7, rings=4))
            parts.append(low_sphere("bun", (0, head_r * 0.9, z_head_c + head_r * 0.5),
                         head_r * 0.45, spec.hair, segments=5, rings=3))
        elif spec.hair_style == "long":
            parts.append(low_sphere("hair_cap", (0, 0, z_head_c + head_r * 0.3),
                         head_r * 1.1, spec.hair, segments=7, rings=4))
            parts.append(box("hair_back", (0, head_r * 0.65, z_head_c - head_r * 0.7),
                         (head_r * 1.7, head_r * 0.6, head_r * 2.0), spec.hair))
        else:  # short
            parts.append(low_sphere("hair_cap", (0, 0, z_head_c + head_r * 0.33),
                         head_r * 1.08, spec.hair, segments=7, rings=4))

    # ---- GLASSES ----
    if spec.glasses:
        parts.append(box("glasses", (0, -head_r * 1.0, z_head_c + head_r * 0.1),
                         (head_r * 1.7, 0.01 * H, head_r * 0.45), "glasses_dark"))

    # ---- HEADWEAR ----
    hw = spec.headwear
    if hw in ("cop_cap", "ranger_cap"):
        cap_col = "cop_navy" if hw == "cop_cap" else "ranger_green"
        parts.append(low_sphere("cap_crown", (0, 0, z_head_c + head_r * 0.65),
                     head_r * 1.12, cap_col, segments=7, rings=3))
        parts.append(box("cap_brim", (0, -head_r * 1.15, z_head_c + head_r * 0.4),
                     (head_r * 1.9, head_r * 1.2, head_r * 0.15), cap_col))
        parts.append(box("cap_badge", (0, -head_r * 0.65, z_head_c + head_r * 0.95),
                     (head_r * 0.5, 0.01 * H, head_r * 0.4), "badge_gold"))
    elif hw in ("hardhat", "hardhat_yellow"):
        hat_col = "helmet_yellow" if hw == "hardhat_yellow" else "helmet_white"
        parts.append(low_sphere("hardhat", (0, 0, z_head_c + head_r * 0.55),
                     head_r * 1.18, hat_col, segments=8, rings=4))
        parts.append(box("hat_brim", (0, -head_r * 0.95, z_head_c + head_r * 0.35),
                     (head_r * 2.1, head_r * 1.4, head_r * 0.12), hat_col))
    elif hw == "fire_helmet":
        # rounded red dome + long flared rear brim (classic fire helmet read)
        parts.append(low_sphere("fire_dome", (0, 0.02 * H, z_head_c + head_r * 0.5),
                     head_r * 1.22, "fire_red", segments=8, rings=4))
        parts.append(box("fire_brim", (0, head_r * 0.55, z_head_c + head_r * 0.25),
                     (head_r * 2.0, head_r * 1.8, head_r * 0.14), "fire_red"))
        parts.append(box("fire_crest", (0, 0, z_head_c + head_r * 1.2),
                     (head_r * 0.25, head_r * 1.4, head_r * 0.3), "fire_red"))
    elif hw == "beret":
        parts.append(low_sphere("beret", (0, head_r * 0.15, z_head_c + head_r * 0.55),
                     head_r * 1.12, "ranger_green", segments=7, rings=3))
    elif hw == "ballcap":
        parts.append(low_sphere("cap_crown", (0, 0, z_head_c + head_r * 0.6),
                     head_r * 1.1, "cap_white", segments=7, rings=3))
        parts.append(box("cap_brim", (0, -head_r * 1.15, z_head_c + head_r * 0.35),
                     (head_r * 1.7, head_r * 1.1, head_r * 0.12), "cap_white"))

    char = join(parts, spec.name)

    # --- Bevel: chamfer sharp box corners into small angled faces so the
    #     silhouette reads rounded instead of blocky. Applied as a modifier and
    #     baked here. Light width + 1-2 segments keeps it low-poly. This is what
    #     actually softens the shape; shade-smoothing alone can't (box faces meet
    #     at 90 and have no curvature to interpolate). Toggle with spec.bevel.
    if spec.bevel:
        bpy.context.view_layer.objects.active = char
        bpy.ops.object.select_all(action='DESELECT')
        char.select_set(True)
        mod = char.modifiers.new(name="Bevel", type='BEVEL')
        mod.width = spec.bevel_width
        mod.segments = spec.bevel_segments
        mod.limit_method = 'ANGLE'
        mod.angle_limit = math.radians(30)   # only bevel real corners, not flush seams
        mod.harden_normals = True
        bpy.ops.object.modifier_apply(modifier=mod.name)

    # --- Shade smoothing: interpolate lighting across faces so curved parts and
    #     the new bevel chamfers read smooth, while edges sharper than the angle
    #     threshold stay crisp. No silhouette change; works on the beveled mesh.
    if spec.smooth:
        bpy.context.view_layer.objects.active = char
        bpy.ops.object.select_all(action='DESELECT')
        char.select_set(True)
        bpy.ops.object.shade_smooth()
        # Blender 4.1+/5.x: angle-based sharpness via the operator (replaces the
        # removed mesh.use_auto_smooth flag). Edges sharper than the angle stay flat.
        try:
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(spec.smooth_angle))
        except (AttributeError, RuntimeError):
            # fallback for builds without the operator: mark sharp edges by angle
            for poly in char.data.polygons:
                poly.use_smooth = True

    # --- Snap to floor: move origin to the feet so the soles sit exactly at
    #     spec.location.z (the xy-plane by default), and placement is predictable.
    bpy.context.view_layer.objects.active = char
    bpy.ops.object.select_all(action='DESELECT')
    char.select_set(True)
    # lowest vertex in local space, centered in x/y -> that's the "feet" point
    min_z = min((char.matrix_world @ v.co).z for v in char.data.vertices)
    bpy.context.scene.cursor.location = (0.0, 0.0, min_z)
    bpy.ops.object.origin_set(type='ORIGIN_CURSOR')
    bpy.context.scene.cursor.location = (0.0, 0.0, 0.0)

    char.location = spec.location              # origin (feet) -> target location
    char.rotation_euler = (0, 0, math.radians(spec.rotation_z))
    bpy.context.view_layer.update()
    return char


# ----------------------------------------------------------------------------
# ARMATURE (simple deform rig + automatic envelope weights)
# ----------------------------------------------------------------------------

def add_armature(char_obj, spec: CharacterSpec):
    H = spec.height
    bpy.ops.object.armature_add(enter_editmode=True, location=spec.location)
    arm = bpy.context.object
    arm.name = f"{spec.name}_rig"
    eb = arm.data.edit_bones
    eb.remove(eb[0])  # remove default bone

    def bone(name, head, tail, parent=None, radius=None):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if radius is not None:
            # envelope radii control which verts each bone captures
            b.head_radius = radius
            b.tail_radius = radius
            b.envelope_distance = radius * 1.2
        if parent:
            b.parent = parent
            b.use_connect = False
        return b

    root  = bone("root",  (0, 0, 0.47 * H), (0, 0, 0.58 * H), radius=0.16 * H)
    spine = bone("spine", (0, 0, 0.58 * H), (0, 0, 0.78 * H), root, radius=0.16 * H)
    neck  = bone("neck",  (0, 0, 0.78 * H), (0, 0, 0.84 * H), spine, radius=0.07 * H)
    head  = bone("head",  (0, 0, 0.84 * H), (0, 0, 0.95 * H), neck, radius=0.10 * H)
    for side, s in (("L", -1), ("R", 1)):
        bone(f"upper_arm_{side}", (s * 0.17 * H, 0, 0.77 * H),
             (s * 0.17 * H, 0, 0.50 * H), spine, radius=0.08 * H)
        bone(f"thigh_{side}", (s * 0.055 * H, 0, 0.47 * H),
             (s * 0.055 * H, 0, 0.05 * H), root, radius=0.10 * H)

    bpy.ops.object.mode_set(mode='OBJECT')

    # Parent with ENVELOPE weights: proximity-volume based, no heat solver.
    # Better suited to disconnected box-built low-poly meshes, and avoids the
    # "Bone Heat Weighting: failed to find solution" warning that ARMATURE_AUTO
    # throws on non-manifold joined geometry.
    bpy.ops.object.select_all(action='DESELECT')
    char_obj.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.parent_set(type='ARMATURE_ENVELOPE')
    return arm


# ----------------------------------------------------------------------------
# TOP-LEVEL BUILD ENTRY
# ----------------------------------------------------------------------------

def clear_scene(keep_camera=False, keep_light=False):
    """Remove Blender's default cube/camera/light (and anything else) so the
    build starts from an empty scene. Also purges orphaned data-blocks."""
    # delete all objects
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for obj in list(bpy.data.objects):
        if keep_camera and obj.type == 'CAMERA':
            continue
        if keep_light and obj.type == 'LIGHT':
            continue
        bpy.data.objects.remove(obj, do_unlink=True)
    # purge orphaned meshes / materials / armatures left behind
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.armatures,
                 bpy.data.curves, bpy.data.images):
        for block in list(coll):
            if block.users == 0:
                coll.remove(block)
    _MAT_CACHE.clear()


def _move_to_collection(objs, coll_name):
    """Create (or reuse) a named collection and move objs into it exclusively.

    scene_builder.py can then link/instance a character by collection name
    from movie_sequence.json without dragging in the whole scene.
    """
    objs = [o for o in objs if o is not None]
    coll = bpy.data.collections.get(coll_name)
    if coll is None:
        coll = bpy.data.collections.new(coll_name)
        bpy.context.scene.collection.children.link(coll)
    for o in objs:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        coll.objects.link(o)
    return coll


def export_glb_per_character(out_dir="glb", overwrite=True, specs=None):
    """Export each character to its own .glb in out_dir, built AT THE ORIGIN.

    Rather than fighting the lineup offset and Blender's dependency graph by
    moving already-built objects (parent-inverse and export_apply bake the
    world transform into the vertices, which caused repeated desyncs), we simply
    REBUILD each character fresh at location (0,0,0) in an empty scene, export,
    and clear. A character born at the origin needs no shifting.

    specs: optional list of CharacterSpec/dicts to export. If None, uses the
    specs captured during the most recent build (see _BUILT_SPECS).
    Returns the list of written file paths.
    """
    import os
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)

    if specs is None:
        specs = _BUILT_SPECS

    written = []
    for spec in specs:
        s = CharacterSpec(**spec) if isinstance(spec, dict) else spec
        name = s.name
        path = os.path.join(out_dir, f"{name}.glb")
        if os.path.exists(path) and not overwrite:
            continue

        # fresh empty scene, build this one character at the origin
        clear_scene()
        s.location = (0.0, 0.0, 0.0)
        s.rotation_z = 0.0
        char = build_character(s, collection=False)
        arm = next((o for o in bpy.data.objects if o.type == 'ARMATURE'), None)

        bpy.ops.object.select_all(action='SELECT')
        bpy.context.view_layer.objects.active = char

        bpy.ops.export_scene.gltf(
            filepath=path,
            export_format='GLB',
            use_selection=True,
            export_apply=True,
            export_yup=True,
            export_animations=False,
        )
        written.append(path)
        print("Exported GLB:", path)

    return written


def build_character(spec, rig=True, collection=True):
    """Build one character. Returns the mesh object.

    If collection=True, the mesh (+rig) are placed in their own collection
    named "CHAR_<spec.name>" so scene_builder.py can instance it cleanly.
    """
    if isinstance(spec, dict):
        spec = CharacterSpec(**spec)
    char = build_body(spec)
    members = [char]
    if rig:
        members.append(add_armature(char, spec))
    if collection:
        _move_to_collection(members, f"CHAR_{spec.name}")
    return char


def build_from_json(path, rig=True, spacing=0.9, collection=True, clear=True):
    """Consume a characters.json file: {"characters": [ {spec...}, ... ]}."""
    if clear:
        clear_scene()
    with open(path) as f:
        data = json.load(f)
    # capture specs (deep copies) so GLB export can rebuild each at the origin
    global _BUILT_SPECS
    _BUILT_SPECS = [dict(sp) for sp in data.get("characters", [])]
    objs = []
    for i, sp in enumerate(data.get("characters", [])):
        # auto-line-up if no explicit location
        if "location" not in sp:
            sp["location"] = (i * spacing, 0, 0)
        objs.append(build_character(sp, rig=rig, collection=collection))
    return objs


# ----------------------------------------------------------------------------
# ROLE PRESETS  (these mirror the reference image crew)
# ----------------------------------------------------------------------------

SPEC_EXAMPLES = {
    "medic": CharacterSpec(
        name="medic", skin="skin_dark", hair="hair_brown", hair_style="short",
        top="medic_blue", top_style="shirt", bottom="medic_blue",
        shoes="shoe_black"),
    "police_officer": CharacterSpec(
        name="police_officer", skin="skin_tan", hair="hair_brown",
        headwear="cop_cap", top="cop_blue", top_style="shirt", tie="tie_dark",
        badge=True, bottom="skirt_black", shoes="shoe_black"),
    "office_worker": CharacterSpec(
        name="office_worker", skin="skin_light", hair="hair_blond",
        glasses=True, top="suit_navy", top_style="suit", tie="tie_dark",
        bottom="suit_navy", shoes="shoe_black"),
    "businesswoman": CharacterSpec(
        name="businesswoman", skin="skin_light", hair="hair_blond",
        hair_style="long", top="shirt_white", top_style="shirt",
        bottom="skirt_black", bottom_style="skirt", shoes="shoe_brown"),
    "ranger": CharacterSpec(
        name="ranger", skin="skin_dark", hair="hair_black",
        headwear="ranger_cap", top="ranger_green", top_style="shirt",
        tie="tie_dark", badge=True, bottom="ranger_green", shoes="shoe_black"),
    "hivis_worker": CharacterSpec(
        name="hivis_worker", skin="skin_tan", hair="hair_brown",
        headwear="ballcap", top="cop_navy", vest="hivis_orange",
        bottom="denim", shoes="shoe_brown"),
    "casual_woman": CharacterSpec(
        name="casual_woman", skin="skin_medium", hair="hair_black",
        hair_style="long", glasses=True, top="pink_tee", top_style="tee",
        bottom="denim", bottom_style="skirt", shoes="shoe_brown"),
    "construction": CharacterSpec(
        name="construction", skin="skin_tan", hair="none", hair_style="bald",
        headwear="hardhat", glasses=True, top="cop_navy",
        bottom="khaki", shoes="shoe_brown"),
    "prisoner": CharacterSpec(
        name="prisoner", skin="skin_light", hair="hair_brown", hair_style="short",
        top="prisoner_orange", top_style="jumpsuit", bottom="prisoner_orange",
        shoes="shoe_black"),
    "shopkeeper": CharacterSpec(
        name="shopkeeper", skin="skin_medium", hair="hair_gray", hair_style="short",
        top="olive_shirt", top_style="shirt", tie="tie_dark",
        apron="apron_red", bottom="khaki", shoes="shoe_brown"),
}


# ----------------------------------------------------------------------------
# REGISTRY  (must list every builder or it silently never runs)
# ----------------------------------------------------------------------------

CHARACTER_BUILDERS = {
    name: (lambda s=spec: build_character(s))
    for name, spec in SPEC_EXAMPLES.items()
}


def build_all_presets(spacing=0.9, clear=True):
    """Instantiate the whole preset crew in a row (sanity-check render)."""
    if clear:
        clear_scene()
    global _BUILT_SPECS
    _BUILT_SPECS = [dict(SPEC_EXAMPLES[name].to_json())
                    for name in CHARACTER_BUILDERS]
    objs = []
    for i, (name, builder) in enumerate(CHARACTER_BUILDERS.items()):
        spec = SPEC_EXAMPLES[name]
        spec.location = (i * spacing, 0, 0)
        objs.append(build_character(spec))
    return objs


# ----------------------------------------------------------------------------
# CLI ENTRY
# ----------------------------------------------------------------------------

def _cli():
    import os
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    spec_path = None
    out_blend = "characters_out.blend"
    do_render = "--render" in args
    do_glb = "--glb" in args
    glb_dir = "glb"
    if do_glb:
        gi = args.index("--glb")
        # optional directory argument right after --glb (if not another flag)
        if gi + 1 < len(args) and not args[gi + 1].startswith("--"):
            glb_dir = args[gi + 1]
    if "--spec" in args:
        spec_path = args[args.index("--spec") + 1]
    if "--out" in args:
        out_blend = args[args.index("--out") + 1]

    if spec_path:
        objs = build_from_json(spec_path)
    else:
        objs = build_all_presets()

    # save the .blend
    out_blend = os.path.abspath(out_blend)
    bpy.ops.wm.save_as_mainfile(filepath=out_blend)
    print("Saved blend:", out_blend)

    # optional preview PNG (uses the lineup, so render BEFORE the GLB export
    # which rebuilds characters one-at-a-time and clears the scene)
    if do_render:
        scene = bpy.context.scene
        try:
            scene.render.engine = 'BLENDER_EEVEE_NEXT'   # Blender 5.x
        except TypeError:
            scene.render.engine = 'BLENDER_EEVEE'        # fallback
        # frame the whole lineup: center on X centroid, pull back with count
        n = max(1, len(objs))
        cx = sum(o.location.x for o in objs) / n
        span = (n - 1) * 0.9 + 2.0
        dist = max(6.0, span * 0.9)
        bpy.ops.object.camera_add(
            location=(cx, -dist, 1.4),
            rotation=(math.radians(88), 0, 0))
        cam = bpy.context.object
        cam.data.lens = 50 if n <= 8 else 35   # wider lens for long rows
        scene.camera = cam
        bpy.ops.object.light_add(type='SUN', location=(cx + 4, -6, 10))
        bpy.context.object.data.energy = 3.0
        out_png = os.path.splitext(out_blend)[0] + "_preview.png"
        scene.render.filepath = out_png
        scene.render.resolution_x = 1920
        scene.render.resolution_y = 1080
        bpy.ops.render.render(write_still=True)
        print("Saved preview:", out_png)

    # optional per-character GLB export — each character is rebuilt at the
    # world origin in a clean scene, so this runs LAST (it clears the lineup).
    if do_glb:
        if not os.path.isabs(glb_dir):
            glb_dir = os.path.join(os.path.dirname(out_blend), glb_dir)
        export_glb_per_character(glb_dir)


if __name__ == "__main__":
    _cli()
