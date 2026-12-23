"""
asset_materials.py
==================

Shared material library for the props library and standing sets.

All materials are flat Principled BSDF — no node trees, no textures,
no UV unwraps. The structural conditioning pass that NB2 reads from
(depth + normal + mask + low-sample beauty) doesn't benefit from
texture detail; what matters is value distribution and lighting
direction. Flat materials provide that with zero render cost and
zero authoring overhead.

How it's used
-------------
1. props_library_builder.py calls build_all_materials() once at startup,
   creating bpy.data.materials entries for every name in MATERIAL_SPECS.

2. Asset builders assign by name via the DSL kwarg:
       box("wall", (W, t, H), location, material="RUSTED_METAL_WARM")
   or directly:
       assign_material(obj, "RUSTED_METAL_WARM")

3. asset_loader.spawn() calls deduplicate_materials() after appending,
   so multiple spawned assets share material data-blocks rather than
   accumulating .001/.002 copies.

Naming
------
Materials use UPPER_SNAKE_CASE so they're visually distinct from asset
ids (snake_case) and snap names (snake_case) at the call site.

Adding a material
-----------------
Append an entry to MATERIAL_SPECS. The spec is a flat dict; only
`base_color` is required. Defaults match Blender's Principled BSDF
defaults (metallic=0, roughness=0.5).
"""

import bpy
import os
from enum import Enum



# ---------------------------------------------------------------------------
# Specifications
# ---------------------------------------------------------------------------

MATERIAL_SPECS = {

    # --- Industrial / weathered ---

    "RUSTED_METAL_WARM": {
        # Corrugated walls, rusted siding, weathered industrial surfaces.
        # Slight metallic component reads as oxidized iron rather than
        # painted steel.
        "base_color":  (0.42, 0.30, 0.22, 1.0),
        "metallic":    0.30,
        "roughness":   0.85,
    },
    "FORKLIFT_YELLOW": {
        # Industrial yellow for machinery/forklifts
        "base_color":  (0.8, 0.65, 0.15, 1.0),
        "metallic":    0.20,
        "roughness":   0.60,
    },
    "STEEL_GREY_DARK": {
        # I-beams, trusses, structural columns. Dark, matte-ish steel.
        "base_color":  (0.18, 0.19, 0.20, 1.0),
        "metallic":    0.90,
        "roughness":   0.45,
    },
    "STEEL_BLUE_DRUM": {
        # 55-gallon drums, cargo containers, oil-industry blue.
        "base_color":  (0.04, 0.08, 0.15, 1.0),
        "metallic":    0.70,
        "roughness":   0.85,
    },
    "METAL_BRUSHED_STEEL": {
        # Appliances, kitchen surfaces, fixture bodies.
        "base_color":  (0.65, 0.65, 0.66, 1.0),
        "metallic":    1.0,
        "roughness":   0.45,
    },
    "CONCRETE_FLOOR": {
        # Warehouse, garage, basement, industrial flooring.
        "base_color":  (0.42, 0.42, 0.43, 1.0),
        "metallic":    0.0,
        "roughness":   0.95,
    },
    "RUBBER_BLACK": {
        # Tires, hoses, mats. Near-black, slight sheen.
        "base_color":  (0.04, 0.04, 0.04, 1.0),
        "metallic":    0.0,
        "roughness":   0.75,
    },

    # --- Wood ---

    "WOOD_PALE": {
        # Pallets, pine furniture, light flooring.
        "base_color":  (0.62, 0.48, 0.32, 1.0),
        "metallic":    0.0,
        "roughness":   0.85,
    },
    "WOOD_MEDIUM": {
        # Generic furniture, doors, mid-range desks.
        "base_color":  (0.42, 0.28, 0.18, 1.0),
        "metallic":    0.0,
        "roughness":   0.75,
    },
    "WOOD_DARK": {
        # Judge's bench, executive desks, formal furniture.
        "base_color":  (0.18, 0.10, 0.06, 1.0),
        "metallic":    0.0,
        "roughness":   0.65,
    },
    "WOOD_MAHOGANY": {
        # Deep rich reddish-brown wood for courtroom panels/furniture.
        "base_color":  (0.25, 0.09, 0.06, 1.0),
        "metallic":    0.0,
        "roughness":   0.55,
    },
    "WOOD_WALNUT": {
        # Dark chocolate brown wood with warm yellow-brown undertones.
        "base_color":  (0.16, 0.11, 0.08, 1.0),
        "metallic":    0.0,
        "roughness":   0.60,
    },
    "WOOD_OAK": {
        # Medium-light warm golden oak wood.
        "base_color":  (0.52, 0.40, 0.28, 1.0),
        "metallic":    0.0,
        "roughness":   0.70,
    },
    "WOOD_CHERRY": {
        # Warm reddish-brown cherry wood for upscale table tops.
        # Distinctly redder than mahogany, with a slight polish.
        "base_color":  (0.35, 0.14, 0.08, 1.0),
        "metallic":    0.0,
        "roughness":   0.55,
    },

    # --- Paint / wall surfaces ---

    "WALL_PAINT_OFF_WHITE": {
        # Default residential / generic interior wall.
        "base_color":  (0.85, 0.83, 0.80, 1.0),
        "metallic":    0.0,
        "roughness":   0.90,
    },
    "WALL_PAINT_INSTITUTIONAL_GREEN": {
        # Hospital, psych ward, prison, old-school precinct.
        "base_color":  (0.65, 0.72, 0.60, 1.0),
        "metallic":    0.0,
        "roughness":   0.90,
    },
    "WALL_PAINT_WARM_CHARCOAL": {
        # Upscale restaurant, moody bar, gallery. Warm dark grey
        # with brown undertones — reads as intentional design, not
        # dingy. High roughness to avoid sheen on walls.
        "base_color":  (0.28, 0.25, 0.22, 1.0),
        "metallic":    0.0,
        "roughness":   0.90,
    },

    # --- Floor surfaces (non-concrete) ---

    "LINOLEUM_PALE": {
        # Hospital, school, mid-century institutional flooring.
        "base_color":  (0.78, 0.75, 0.68, 1.0),
        "metallic":    0.0,
        "roughness":   0.55,
    },
    "CARPET_DARK": {
        # Courtroom, executive office, hotel corridor.
        "base_color":  (0.20, 0.18, 0.15, 1.0),
        "metallic":    0.0,
        "roughness":   1.0,
    },
    "CARPET_COURTROOM": {
        # Deep burgundy/red courtroom carpeting.
        "base_color":  (0.15, 0.04, 0.05, 1.0),
        "metallic":    0.0,
        "roughness":   1.0,
    },
    "CARPET_RESTAURANT": {
        # Deep burgundy-brown restaurant carpet. Darker and warmer
        # than courtroom carpet — reads as plush, formal dining.
        "base_color":  (0.12, 0.06, 0.05, 1.0),
        "metallic":    0.0,
        "roughness":   1.0,
    },

    # --- Stone surfaces ---

    "STONE_COUNTER_LIGHT": {
        # Light quartz / engineered stone — kitchen counters, bathroom
        # vanities, bar tops. Slightly warm-grey to read clearly
        # against off-white walls; very low roughness so it picks up
        # specular highlights from overhead pendants and recessed
        # cans (this is what tells NB2 "polished stone, not painted
        # MDF").
        "base_color":  (0.78, 0.76, 0.72, 1.0),
        "metallic":    0.0,
        "roughness":   0.30,
    },
    "MARBLE_BAR_TOP": {
        # Polished marble/granite bar counter top. Light warm stone
        # with very low roughness for specular highlights.
        "base_color":  (0.82, 0.78, 0.72, 1.0),
        "metallic":    0.0,
        "roughness":   0.25,
    },

    # --- Soft surfaces ---

    "FABRIC_NEUTRAL": {
        # Couches, upholstered chairs, generic upholstery.
        "base_color":  (0.55, 0.50, 0.45, 1.0),
        "metallic":    0.0,
        "roughness":   0.95,
    },
    "LEATHER_DARK_BROWN": {
        # Upholstered dining chairs, booth seats. Rich dark brown
        # with a slight sheen to read as leather, not fabric.
        "base_color":  (0.15, 0.08, 0.05, 1.0),
        "metallic":    0.0,
        "roughness":   0.70,
    },
    "FABRIC_NAPKIN": {
        # Crisp white linen napkins. Slightly warm off-white,
        # very matte to read as folded cloth.
        "base_color":  (0.90, 0.88, 0.85, 1.0),
        "metallic":    0.0,
        "roughness":   0.95,
    },

    # --- Hard surfaces ---

    "GLASS_CLEAR": {
        # Transparent BSDF with a light cool grey color. Rays pass
        # through the surface (with no refraction), and the throughput
        # is multiplied by the color — so anything behind the glass
        # is rendered darkened/desaturated by the grey tint, creating
        # a clearly visible distinction between glass and the walls
        # behind it.
        #
        # Why not Principled BSDF (the previous setup)? An opaque pale
        # surface at (0.85, 0.90, 0.92) was visually indistinguishable
        # from WALL_PAINT_OFF_WHITE at (0.85, 0.83, 0.80) in flat-
        # shading, leaving NB2 no signal that the glass area was
        # different from the wall. With Transparent BSDF, the glass
        # has a fundamentally different appearance from any opaque
        # surface — even when nothing dramatic is behind it, the
        # tinted attenuation reads as glass, not as wall paint.
        #
        # NB2 still paints the styling details (fingerprints, scratches,
        # speak-through hardware visibility, slight green/blue cast of
        # bulletproof glass) on top of the rendered tint.
        "shader":  "transparent",
        "color":   (0.78, 0.80, 0.85, 1.0),
    },
    "BOTTLE_DARK_GREEN": {
        # Dark green wine bottle glass. Opaque Principled BSDF so the
        # bottle is clearly visible on back-bar shelves (GLASS_CLEAR's
        # Transparent BSDF makes bottles invisible in render).
        "base_color":  (0.04, 0.12, 0.05, 1.0),
        "metallic":    0.0,
        "roughness":   0.20,
    },
    "BOTTLE_AMBER": {
        # Amber/brown whiskey or bourbon bottle glass.
        "base_color":  (0.28, 0.14, 0.04, 1.0),
        "metallic":    0.0,
        "roughness":   0.18,
    },
    "BOTTLE_FROSTED": {
        # Frosted clear glass for vodka, gin, or clear spirits.
        # Light grey with moderate roughness for frosted appearance.
        "base_color":  (0.70, 0.72, 0.74, 1.0),
        "metallic":    0.0,
        "roughness":   0.35,
    },
    "PLASTIC_BLACK": {
        # Phone bodies, electronics, monitor bezels.
        "base_color":  (0.06, 0.06, 0.07, 1.0),
        "metallic":    0.0,
        "roughness":   0.40,
    },
    "CERAMIC_WHITE": {
        # Dinner plates, saucers, coffee cups. Glossy white ceramic
        # with low roughness for clear specular highlights.
        "base_color":  (0.92, 0.90, 0.88, 1.0),
        "metallic":    0.0,
        "roughness":   0.25,
    },
    "STEEL_CUTLERY": {
        # Forks, knives, spoons. Bright polished stainless steel.
        "base_color":  (0.72, 0.72, 0.73, 1.0),
        "metallic":    1.0,
        "roughness":   0.30,
    },
    "PAPER_WHITE": {
        # Documents, books, newspaper, notepads.
        "base_color":  (0.88, 0.85, 0.80, 1.0),
        "metallic":    0.0,
        "roughness":   0.95,
    },
    "PAPER_MANILA": {
        # Folders, aged documents, cigarette filters.
        "base_color":  (0.85, 0.78, 0.62, 1.0),
        "metallic":    0.0,
        "roughness":   0.90,
    },

    # --- Prop-specific materials ---

    "CAKE_RED_VELVET": {
        # Red velvet cake sponge — deep red-brown.
        "base_color":  (0.55, 0.08, 0.08, 1.0),
        "metallic":    0.0,
        "roughness":   0.85,
        "scale":       (10.0, 10.0, 10.0),
        "location":    (0.05, 0.05, 0.05),
    },
    "FROSTING_WHITE": {
        # Cream cheese frosting on cake — off-white, slightly glossy.
        "base_color":  (0.95, 0.93, 0.90, 1.0),
        "metallic":    0.0,
        "roughness":   0.60,
        "scale":       (10.0, 10.0, 10.0),
        "location":    (0.05, 0.05, 0.05),
    },
    "LEATHER_BLACK": {
        # Briefcases, bags, formal accessories.
        "base_color":  (0.05, 0.05, 0.06, 1.0),
        "metallic":    0.0,
        "roughness":   0.65,
    },
    "LEATHER_BROWN": {
        # Book covers, leather accessories, knife handles.
        "base_color":  (0.25, 0.15, 0.08, 1.0),
        "metallic":    0.0,
        "roughness":   0.65,
    },
    "CANVAS_TAN": {
        # Backpacks, duffel bags, canvas straps.
        "base_color":  (0.68, 0.62, 0.50, 1.0),
        "metallic":    0.0,
        "roughness":   0.85,
    },
    "METAL_SILVER": {
        # Pen clips, lighter wheel, key rings, buckles.
        "base_color":  (0.75, 0.75, 0.76, 1.0),
        "metallic":    0.90,
        "roughness":   0.30,
    },
    "METAL_GOLD": {
        # Briefcase latches, pen accents, jewelry clasps.
        "base_color":  (0.83, 0.69, 0.22, 1.0),
        "metallic":    0.90,
        "roughness":   0.30,
    },
    "STEEL_BLADE": {
        # Kitchen knife blades, sharp metal surfaces.
        "base_color":  (0.70, 0.72, 0.73, 1.0),
        "metallic":    1.0,
        "roughness":   0.15,
    },
    "GLASS_FROSTED_PROP": {
        # Drinking glasses, wine glasses — opaque frosted to be visible
        # in renders (true transparency renders as invisible).
        "base_color":  (0.85, 0.87, 0.88, 1.0),
        "metallic":    0.0,
        "roughness":   0.10,
    },

    # --- Self-illuminating ---

    "EMISSIVE_FLUORESCENT": {
        # Fluorescent fixture undersides, light tubes. Gives the
        # beauty pass a strong "this is a light source" cue without
        # requiring volume scattering for visibility.
        "base_color":         (1.0, 1.0, 1.0, 1.0),
        "metallic":           0.0,
        "roughness":          0.50,
        "emission":           (0.92, 0.95, 1.0, 1.0),
        "emission_strength":  3.0,
    },
    "EMISSIVE_SCREEN": {
        # TV / monitor / phone screens. Cool-blue cast.
        # Strength 4.0 keeps the screen reading as a bright element
        # even when it's competing with daylight through windows —
        # critical because the screen anchors a lot of conditioning
        # signal for "TV is on" beats.
        "base_color":         (0.05, 0.05, 0.05, 1.0),
        "metallic":           0.0,
        "roughness":          0.50,
        "emission":           (0.55, 0.70, 0.95, 1.0),
        "emission_strength":  4.0,
    },
    "EMISSIVE_WARM_PRACTICAL": {
        # Table lamps, sconces, candles, fireplace embers — the warm
        # tungsten / incandescent practicals that anchor most domestic
        # interiors. Strength 10.0 makes the shade itself a strong
        # element in beauty pass; it acts as a bright area light when
        # combined with the bulb point light positioned outside the
        # shade geometry (see _table_lamp).
        #
        # Strength tuning history:
        #   2.0 — original, lamp shade barely glowed
        #   6.0 — visible glow, but lamps got drowned out by NB2 when
        #         the window backdrop produced strong warm ambient
        #         (e.g. golden-hour styling overwhelmed the practicals)
        #  10.0 — current. Reliably reads as a clear glowing source
        #         even against bright warm-tinted exterior ambient.
        #         Practicals are SUPPOSED to dominate as point light
        #         sources in domestic interiors, so erring high here.
        "base_color":         (1.0, 0.92, 0.80, 1.0),
        "metallic":           0.0,
        "roughness":          0.60,
        "emission":           (1.0, 0.85, 0.65, 1.0),
        "emission_strength":  10.0,
    },
    "EMISSIVE_DAYLIGHT_SKY": {
        # Bright exterior daylight visible through windows and open
        # doorways. Used as backdrop planes positioned beyond the
        # exterior face of the wall — the beauty pass shows blown-out
        # sky-bright openings, the depth pass shows the opening as a
        # legitimate hole through the wall (since the geometry
        # actually IS a hole; the backdrop is a separate surface
        # past the opening).
        #
        # Why this exists: domestic glass treated opaquely turns
        # windows into framed paintings rather than openings to the
        # outside. Removing the glass and adding a bright backdrop
        # gives NB2 the structural cue "this is an opening to a
        # bright exterior" — and the styling prompt fills in clouds,
        # buildings, foliage, whatever fits the scene.
        #
        # Strength tuning: 3.0 is enough to read as a "blown-out
        # bright window" through the camera's tone mapping (the
        # backdrop is bright relative to the rest of the room) but
        # low enough that the backdrop doesn't double as a strong
        # ambient room light. Higher values (we tried 20) wash out
        # the room's value contrast, drown the spot-light shafts,
        # and turn dark furniture cream-coloured via indirect bounce.
        # Tune up if the windows aren't reading bright enough; tune
        # down if the room is over-lit on the window side.
        "base_color":         (1.0, 1.0, 1.0, 1.0),
        "metallic":           0.0,
        "roughness":          1.0,
        "emission":           (1.0, 1.0, 0.95, 1.0),
        "emission_strength":  3.0,
    },
    "EMISSIVE_WARM_AMBIENT": {
        # Backdrop emissive for openings that lead to "more interior
        # space" rather than bright outdoors — e.g., the rest of a
        # restaurant visible through an arched opening, a hallway
        # visible through a bedroom door, the kitchen visible through
        # a pass-through. Strength is intentionally low so the backdrop
        # suggests "this opening leads somewhere dimly lit and warm"
        # rather than acting as a primary light source.
        #
        # The warm color cast (orange-tungsten) cues NB2 to paint
        # warm-lit interior space beyond the opening: candlelight,
        # incandescent fixtures, fireplaces — the visual vocabulary
        # of "evening interior" rather than "midday outdoor."
        "base_color":         (1.0, 0.85, 0.65, 1.0),
        "metallic":           0.0,
        "roughness":          1.0,
        "emission":           (1.0, 0.78, 0.55, 1.0),
        "emission_strength":  2.0,
    },

    # --- Character body ---

    "SKIN_LIGHT": {
        # Light skin tone for character mannequin heads, necks, arms,
        # hands, and legs. Warm peach with high roughness to read as
        # matte skin rather than plastic.
        "base_color":  (0.87, 0.72, 0.60, 1.0),
        "metallic":    0.0,
        "roughness":   0.85,
    },
    "CLOTHING_DARK": {
        # Muted charcoal for character torso and pelvis, reads as
        # generic dark clothing. Slightly warm to avoid looking like
        # bare concrete.
        "base_color":  (0.22, 0.20, 0.19, 1.0),
        "metallic":    0.0,
        "roughness":   0.90,
    },
    "LIP_PINK": {
        # Natural lip color for character mouth feature. Warm dusty
        # rose, matte.
        "base_color":  (0.65, 0.35, 0.32, 1.0),
        "metallic":    0.0,
        "roughness":   0.80,
    },
    "EYE_BLUE": {
        # Saturated blue iris for character eyeballs. Slight sheen
        # (low roughness) to catch specular highlights and read as a
        # wet, reflective eye surface.
        "base_color":  (0.18, 0.38, 0.72, 1.0),
        "metallic":    0.0,
        "roughness":   0.30,
    },
}


# ---------------------------------------------------------------------------
# Material enum (auto-generated from MATERIAL_SPECS keys)
# ---------------------------------------------------------------------------

MaterialId = Enum('MaterialId', {name: name for name in MATERIAL_SPECS}, type=str)
"""Enum of all valid material identifiers. Auto-generated from MATERIAL_SPECS.

Usage:
    from asset_materials import MaterialId
    MaterialId.RUSTED_METAL_WARM  # validates at definition site
    MaterialId('RUSTED_METAL_WARM')  # validates at runtime
"""

# Frozen set for O(1) lookup in hot paths
_VALID_MATERIAL_NAMES: frozenset[str] = frozenset(MATERIAL_SPECS.keys())


def validate_material_name(name: str) -> bool:
    """Return True if `name` is a known material in MATERIAL_SPECS."""
    return name in _VALID_MATERIAL_NAMES


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def build_material(name, spec):
    """Create or update a material from a spec dict. Idempotent — if
    the material already exists, its values are updated in place
    rather than creating a duplicate.

    Most materials use Principled BSDF (the default). Specs may
    optionally include `"shader": "transparent"` to use a Transparent
    BSDF instead, which is appropriate for glass and other surfaces
    where the throughput tint matters more than the surface color.

    Handles Blender 3.x / 4.x emission-input naming differences.
    """
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
    mat.use_nodes = True

    shader_type = spec.get("shader", "principled")

    if shader_type == "transparent":
        return _build_transparent_material(mat, spec)

    # Default: Principled BSDF
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is None:
        bsdf = mat.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
        out = mat.node_tree.nodes.get("Material Output")
        if out is None:
            out = mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
        mat.node_tree.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    inputs = bsdf.inputs
    inputs["Base Color"].default_value = spec["base_color"]
    if "metallic" in spec:
        inputs["Metallic"].default_value = spec["metallic"]
    if "roughness" in spec:
        inputs["Roughness"].default_value = spec["roughness"]

    # Emission: Blender 4.x renamed "Emission" → "Emission Color" and
    # added a separate "Emission Strength" input. 3.x has a single
    # "Emission" color. Handle either.
    if "emission" in spec:
        emit_input = inputs.get("Emission Color") or inputs.get("Emission")
        if emit_input is not None:
            emit_input.default_value = spec["emission"]
        if ("emission_strength" in spec
                and "Emission Strength" in inputs):
            inputs["Emission Strength"].default_value = (
                spec["emission_strength"])

    return mat


def _build_transparent_material(mat, spec):
    """Build a material using Transparent BSDF instead of Principled
    BSDF. The Transparent BSDF passes light through (no refraction),
    multiplied by the Color input. Used for glass where the visual
    effect of "tinted transmission" is what we want NB2 to read as
    glass rather than an opaque colored surface.

    Idempotent: if the material already has a Principled BSDF from a
    previous build, we remove it and replace with Transparent BSDF.
    """
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links

    # Remove any existing Principled BSDF (from a previous build cycle
    # or from the default node setup)
    prin = nodes.get("Principled BSDF")
    if prin is not None:
        nodes.remove(prin)

    # Get or create Transparent BSDF
    tbsdf = nodes.get("Transparent BSDF")
    if tbsdf is None:
        tbsdf = nodes.new("ShaderNodeBsdfTransparent")

    # Get or create Material Output
    out = nodes.get("Material Output")
    if out is None:
        out = nodes.new("ShaderNodeOutputMaterial")

    # Disconnect anything currently connected to Surface input,
    # then connect Transparent BSDF
    for link in list(links):
        if link.to_socket == out.inputs["Surface"]:
            links.remove(link)
    links.new(tbsdf.outputs["BSDF"], out.inputs["Surface"])

    # Set color (defaults to white if not specified)
    color = spec.get("color", (1.0, 1.0, 1.0, 1.0))
    tbsdf.inputs["Color"].default_value = color

    # Ensure blend mode is transparent for EEVEE rendering
    mat.blend_method = 'BLEND'

    return mat


def build_all_materials():
    """Build every material in MATERIAL_SPECS. Safe to call repeatedly;
    each material is updated in place if it already exists."""
    for name, spec in MATERIAL_SPECS.items():
        build_material(name, spec)


# ---------------------------------------------------------------------------
# Assign
# ---------------------------------------------------------------------------

def assign_material(obj, name):
    """Assign a named material to a mesh object's first material slot.
    No-op for non-mesh objects (lights, empties).

    If the named material doesn't exist yet, builds it on demand from
    MATERIAL_SPECS — so standalone test scripts work without an
    explicit build_all_materials() call first.
    """
    if obj is None or obj.data is None:
        return
    if not hasattr(obj.data, "materials"):
        return

    mat = bpy.data.materials.get(name)
    if mat is None:
        spec = MATERIAL_SPECS.get(name)
        if spec is None:
            raise ValueError(
                f"Unknown material '{name}'. "
                f"Valid materials: {', '.join(sorted(_VALID_MATERIAL_NAMES))}"
            )
        mat = build_material(name, spec)

    mesh = obj.data
    if len(mesh.materials) > 0:
        mesh.materials[0] = mat
    else:
        mesh.materials.append(mat)


def assign_image_material(obj, image_path, fallback_color=None):
    """Assign an image texture material to a mesh object, using Box projection mapping.
    If the image path doesn't exist, create a fallback solid color material.
    """
    if obj is None or obj.data is None:
        return
    if not hasattr(obj.data, "materials"):
        return

    # Derive unique material name from image path or fallback color
    if image_path:
        base_name = os.path.splitext(os.path.basename(image_path))[0]
        mat_name = f"DRESS_MAT_{base_name}_{obj.name}"
    else:
        color = fallback_color if fallback_color is not None else (0.5, 0.5, 0.5, 1.0)
        color_str = "_".join(f"{int(c*255)}" for c in color[:3])
        mat_name = f"DRESS_MAT_COLOR_{color_str}"
    
    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    
    # 1. Output & Principled BSDF
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    
    # Check if image exists
    image_loaded = False
    if image_path and os.path.exists(image_path):
        try:
            # Check if image is already loaded in Blender to avoid duplicates
            img = bpy.data.images.get(os.path.basename(image_path))
            if img is None:
                img = bpy.data.images.load(image_path)
            img.colorspace_settings.name = 'sRGB'
            
            # Texture Coord & Mapping
            tex_coord = nodes.new("ShaderNodeTexCoord")
            mapping = nodes.new("ShaderNodeMapping")
            links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
            
            # Prevent stretching/squishing of textured facades.
            # Facade meshes are thin planes — detect orientation from the
            # thinnest local axis and correct UV scale so the texture's
            # aspect ratio is preserved regardless of mesh dimensions.
            #
            # The texture's own aspect ratio is factored in so that
            # non-square textures whose proportions already match the
            # facade display without cropping (scale_x = 1.0), while
            # square textures on non-square facades still get the
            # center-strip crop as before.
            local_extents = [
                max(pt[i] for pt in obj.bound_box) - min(pt[i] for pt in obj.bound_box)
                for i in range(3)
            ]
            thin_axis = local_extents.index(min(local_extents))
            tex_aspect = img.size[0] / img.size[1] if img.size[1] > 0 else 1.0

            if thin_axis == 1:
                # Vertical facade (X-Z plane, Y is thinnest)
                w_mesh = local_extents[0] * obj.scale.x
                h_mesh = local_extents[2] * obj.scale.z
                if h_mesh > 0:
                    scale_x = (w_mesh / h_mesh) / tex_aspect
                    mapping.inputs["Scale"].default_value[0] = scale_x
                    mapping.inputs["Scale"].default_value[2] = 1.0
                    mapping.inputs["Location"].default_value[0] = 0.5 * (1.0 - scale_x)
            elif thin_axis == 2:
                # Horizontal tray (X-Y plane, Z is thinnest)
                w_mesh = local_extents[0] * obj.scale.x
                d_mesh = local_extents[1] * obj.scale.y
                if d_mesh > 0:
                    scale_x = (w_mesh / d_mesh) / tex_aspect
                    mapping.inputs["Scale"].default_value[0] = scale_x
                    mapping.inputs["Scale"].default_value[1] = 1.0
                    mapping.inputs["Location"].default_value[0] = 0.5 * (1.0 - scale_x)
            
            
            # Texture Image
            tex_img = nodes.new("ShaderNodeTexImage")
            tex_img.image = img
            tex_img.projection = 'BOX'
            tex_img.projection_blend = 0.0
            links.new(mapping.outputs["Vector"], tex_img.inputs["Vector"])
            links.new(tex_img.outputs["Color"], bsdf.inputs["Base Color"])
            image_loaded = True
        except Exception as e:
            print(f"[warn] assign_image_material: failed to load image {image_path}: {e}")
            
    if not image_loaded:
        # Fallback to solid color
        color = fallback_color if fallback_color is not None else (0.5, 0.5, 0.5, 1.0)
        bsdf.inputs["Base Color"].default_value = color
        
    mesh = obj.data
    if len(mesh.materials) > 0:
        mesh.materials[0] = mat
    else:
        mesh.materials.append(mat)


# ---------------------------------------------------------------------------
# Deduplicate
# ---------------------------------------------------------------------------

def deduplicate_materials():
    """Collapse name-suffixed duplicate materials onto their canonical
    counterparts. For example, 'RUSTED_METAL_WARM.001' is reassigned
    to 'RUSTED_METAL_WARM' (if the latter exists) and then removed.

    Called by asset_loader.spawn() after appending a collection from
    the library — Blender pulls in material data-blocks alongside
    geometry, and would otherwise accumulate .001/.002 copies as
    multiple instances spawn into the same scene.

    Returns the number of duplicates collapsed.
    """
    collapsed = 0
    for mat in list(bpy.data.materials):
        if "." not in mat.name:
            continue
        base, sep, suffix = mat.name.rpartition(".")
        if not (sep and suffix.isdigit()):
            continue
        canonical = bpy.data.materials.get(base)
        if canonical is None or canonical is mat:
            continue
        # user_remap reassigns every reference to `mat` over to `canonical`
        # in a single transaction. After this, `mat` has zero users and
        # is safe to remove.
        mat.user_remap(canonical)
        bpy.data.materials.remove(mat)
        collapsed += 1
    return collapsed


def build_pbr_material(name, spec, textures_dir):
    """Create or update a material using PBR textures (albedo, roughness, normal)
    and Generated Box mapping coordinates.
    """
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    
    # 1. Create Output & Principled BSDF
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    
    # 2. Coordinates & Mapping (Box Mapping works best with Object coordinates to prevent stretching)
    tex_coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])
    
    if "location" in spec:
        mapping.inputs["Location"].default_value = spec["location"]
    if "scale" in spec:
        mapping.inputs["Scale"].default_value = spec["scale"]
    
    # 3. Defaults from spec
    if "metallic" in spec:
        bsdf.inputs["Metallic"].default_value = spec["metallic"]
    if "roughness" in spec:
        bsdf.inputs["Roughness"].default_value = spec["roughness"]
        
    # 4. Albedo Texture
    albedo_path = os.path.join(textures_dir, "albedo.jpg")
    if os.path.exists(albedo_path):
        img_albedo = bpy.data.images.load(albedo_path)
        img_albedo.colorspace_settings.name = 'sRGB'
        tex_albedo = nodes.new("ShaderNodeTexImage")
        tex_albedo.image = img_albedo
        tex_albedo.projection = 'BOX'
        tex_albedo.projection_blend = 0.2
        links.new(mapping.outputs["Vector"], tex_albedo.inputs["Vector"])
        
        # Multiply by spec color (tinting) for wall paint, and custom wood/carpet fallback materials
        is_fallback = (os.path.basename(textures_dir).lower() != name.lower())
        is_tintable = name.startswith("WALL_PAINT_") or name.startswith("CAKE_") or name.startswith("FROSTING_") or name == "STEEL_BLUE_DRUM" or name == "LEATHER_DARK_BROWN" or (is_fallback and (name.startswith("WOOD_") or name.startswith("CARPET_")))
        if is_tintable and "base_color" in spec:
            try:
                mix = nodes.new("ShaderNodeMix")
                mix.data_type = 'RGBA'
                mix.blend_type = 'MULTIPLY'
                mix.inputs["Factor"].default_value = 1.0
                mix.inputs["A"].default_value = spec["base_color"]
                links.new(tex_albedo.outputs["Color"], mix.inputs["B"])
                links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
            except Exception:
                mix = nodes.new("ShaderNodeMixRGB")
                mix.blend_type = 'MULTIPLY'
                mix.inputs["Fac"].default_value = 1.0
                mix.inputs["Color1"].default_value = spec["base_color"]
                links.new(tex_albedo.outputs["Color"], mix.inputs["Color2"])
                links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])
        else:
            links.new(tex_albedo.outputs["Color"], bsdf.inputs["Base Color"])
            
    # 5. Roughness Texture
    roughness_path = os.path.join(textures_dir, "roughness.jpg")
    if os.path.exists(roughness_path):
        img_roughness = bpy.data.images.load(roughness_path)
        img_roughness.colorspace_settings.name = 'Non-Color'
        tex_roughness = nodes.new("ShaderNodeTexImage")
        tex_roughness.image = img_roughness
        tex_roughness.projection = 'BOX'
        tex_roughness.projection_blend = 0.2
        links.new(mapping.outputs["Vector"], tex_roughness.inputs["Vector"])
        if name == "STEEL_BLUE_DRUM" and "roughness" in spec:
            math_node = nodes.new("ShaderNodeMath")
            math_node.operation = 'MAXIMUM'
            math_node.inputs[1].default_value = spec["roughness"]
            links.new(tex_roughness.outputs["Color"], math_node.inputs[0])
            links.new(math_node.outputs["Value"], bsdf.inputs["Roughness"])
        else:
            links.new(tex_roughness.outputs["Color"], bsdf.inputs["Roughness"])
        
    # 6. Normal Map Texture
    normal_path = os.path.join(textures_dir, "normal.jpg")
    if os.path.exists(normal_path):
        img_normal = bpy.data.images.load(normal_path)
        img_normal.colorspace_settings.name = 'Non-Color'
        tex_normal = nodes.new("ShaderNodeTexImage")
        tex_normal.image = img_normal
        tex_normal.projection = 'BOX'
        tex_normal.projection_blend = 0.2
        links.new(mapping.outputs["Vector"], tex_normal.inputs["Vector"])
        
        nmap = nodes.new("ShaderNodeNormalMap")
        links.new(tex_normal.outputs["Color"], nmap.inputs["Color"])
        links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
        
    # 7. Transparent Shader fallback/override for transparent shaders (like clear glass)
    shader_type = spec.get("shader", "principled")
    if shader_type == "transparent":
        nodes.remove(bsdf)
        tbsdf = nodes.new("ShaderNodeBsdfTransparent")
        color = spec.get("color", (1.0, 1.0, 1.0, 1.0))
        tbsdf.inputs["Color"].default_value = color
        links.new(tbsdf.outputs["BSDF"], out.inputs["Surface"])
        
    return mat


def build_all_pbr_materials():
    """Build all materials, upgrading them to node-based PBR materials
    if PBR texture maps are available in the textures/pbr directory.
    """
    base_dir = os.path.dirname(os.path.abspath(__file__))
    textures_dir = os.path.join(base_dir, "textures", "pbr")
    
    for name, spec in MATERIAL_SPECS.items():
        # Avoid overriding character materials as PBR
        if name in ("SKIN_LIGHT", "CLOTHING_DARK", "LIP_PINK", "EYE_BLUE"):
            build_material(name, spec)
            continue
            
        mat_textures_dir = os.path.join(textures_dir, name.lower())
        
        # If it's a custom wood or carpet, map to the nearest template PBR folder
        if not os.path.exists(mat_textures_dir):
            if name.startswith("WOOD_"):
                # fallback to wood_medium or wood_dark folder depending on name
                if "DARK" in name or "MAHOGANY" in name or "WALNUT" in name:
                    mat_textures_dir = os.path.join(textures_dir, "wood_dark")
                elif "PALE" in name or "OAK" in name or "PINE" in name or "LIGHT" in name:
                    mat_textures_dir = os.path.join(textures_dir, "wood_pale")
                else:
                    mat_textures_dir = os.path.join(textures_dir, "wood_medium")
            elif name.startswith("CARPET_"):
                mat_textures_dir = os.path.join(textures_dir, "carpet_dark")
                
        albedo_path = os.path.join(mat_textures_dir, "albedo.jpg")
        
        if os.path.exists(albedo_path):
            try:
                build_pbr_material(name, spec, mat_textures_dir)
                continue
            except Exception as e:
                print(f"[warn] build_all_pbr_materials: failed to build PBR for {name}: {e}")
                
        # Fallback to standard flat material
        build_material(name, spec)

