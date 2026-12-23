# Low-Poly Character Builder

A parametric, modular low-poly humanoid generator for Blender (`bpy`). One shared
body base carries interchangeable uniforms, headwear, and accessories, so a single
JSON spec or preset instantiates any role — medic, cop, firefighter, office worker,
and so on. Built for stylized crowd and background figures that feed a downstream
render or photorealism pipeline.

Tested on **Blender 5.2.0**.

---

## Quick start

```bash
# Build the 8 built-in presets, save characters_out.blend
blender --background --python character_builder.py

# Build from a JSON spec file
blender --background --python character_builder.py -- --spec characters.json

# Also write a framed preview PNG
blender --background --python character_builder.py -- --spec characters.json --render

# Custom output name
blender --background --python character_builder.py -- --spec characters.json --out crew.blend --render

# Export each character as its own .glb (into ./glb next to the blend)
blender --background --python character_builder.py -- --spec characters.json --glb

# Export to a specific folder
blender --background --python character_builder.py -- --spec characters.json --glb exports/glb
```

To work interactively instead of headless, drop `--background` and Blender stays
open with the lineup built at the origin.

### CLI flags

| Flag                 | Effect                                                                         |
| -------------------- | ------------------------------------------------------------------------------ |
| `--spec <file.json>` | Build characters from a JSON spec instead of the presets                       |
| `--out <name.blend>` | Output blend filename (default `characters_out.blend`)                         |
| `--render`           | Also render a framed preview PNG next to the blend                             |
| `--glb [dir]`        | Export each character to its own `.glb` (default dir `glb/` next to the blend) |

---

## How it works

Each character is assembled from simple primitives — boxes and tapered boxes for
the torso and structured parts, low-poly **cylinders** (8-sided tubes) for the
arms, legs, and neck, and faceted spheres for the head and headwear — positioned
against an 8-head proportion model, then joined into a single mesh. The build
pipeline per character:

1. **`build_body(spec)`** — constructs all parts (legs, torso, arms, head, hair,
   headwear, accessories) from the spec. Limbs are cylinders so they read as round.
2. **Bevel + shade-smooth** — a light bevel modifier chamfers the sharp box corners
   (controlled by `bevel`/`bevel_width`/`bevel_segments`), then angle-based shade
   smoothing (`smooth`/`smooth_angle`) softens the surfaces while keeping hard edges
   crisp. Together these give the rounded stylized-low-poly look without heavy geometry.
3. **Snap to floor** — the origin is moved to the feet so the soles sit exactly at
   `location.z` (the xy-plane by default). Placement is predictable: set Z to a
   curb height and the feet land there.
4. **`add_armature`** — a simple deform rig (root, spine, neck, head, arms, thighs)
   is bound with **envelope weights** (proximity-volume based; no heat solver, so
   no binding warnings on the box-built mesh).
5. **Collection** — the mesh + rig are moved into a collection named
   `CHAR_<name>` so a scene assembler can instance them cleanly.

Proportions are fractions of total `height`, so changing `height` scales the whole
figure; `build` widens limbs and torso.

---

## The character spec

A spec is a flat object of fields. In JSON:

```json
{
  "characters": [
    {
      "name": "officer_rivera",
      "height": 1.78,
      "build": 1.05,
      "skin": "skin_tan",
      "hair": "hair_brown",
      "hair_style": "short",
      "headwear": "cop_cap",
      "top": "cop_blue",
      "top_style": "shirt",
      "tie": "tie_dark",
      "badge": true,
      "bottom": "cop_navy",
      "bottom_style": "pants",
      "shoes": "shoe_black"
    }
  ]
}
```

### Fields

| Field            | Type  | Default       | Notes                                                                |
| ---------------- | ----- | ------------- | -------------------------------------------------------------------- |
| `name`           | str   | `"character"` | Used for the object and `CHAR_<name>` collection                     |
| `height`         | float | `1.80`        | Total height in meters; scales the whole figure                      |
| `build`          | float | `1.0`         | Limb/torso width multiplier (0.85 slim … 1.25 heavy)                 |
| `head_scale`     | float | `1.0`         | Head size multiplier                                                 |
| `skin`           | color | `skin_medium` | Skin tone palette key                                                |
| `hair`           | color | `hair_brown`  | Hair color, or `"none"`                                              |
| `hair_style`     | enum  | `short`       | `short` \| `bun` \| `long` \| `bald`                                 |
| `headwear`       | enum  | `none`        | see Headwear below                                                   |
| `top`            | color | `medic_blue`  | Shirt/jacket color                                                   |
| `top_style`      | enum  | `shirt`       | `shirt` \| `tee` \| `suit` \| `jumpsuit`                             |
| `vest`           | color | `none`        | Hi-vis style vest worn over the top                                  |
| `apron`          | color | `none`        | Front apron panel (bib + skirt) over the top                         |
| `bottom`         | color | `denim`       | Trouser/skirt color                                                  |
| `bottom_style`   | enum  | `pants`       | `pants` \| `skirt` \| `shorts` \| `dress`                            |
| `shoes`          | color | `shoe_black`  | Shoe color                                                           |
| `glasses`        | bool  | `false`       | Dark glasses bar across the eyes                                     |
| `tie`            | color | `none`        | Necktie color                                                        |
| `badge`          | bool  | `false`       | Gold chest badge                                                     |
| `location`       | tuple | `(0,0,0)`     | World placement; feet land on this point                             |
| `rotation_z`     | float | `0.0`         | Facing rotation in degrees                                           |
| `smooth`         | bool  | `true`        | Angle-based shade smoothing (curved parts smooth, sharp edges crisp) |
| `smooth_angle`   | float | `60.0`        | Edges sharper than this (degrees) stay flat-shaded                   |
| `bevel`          | bool  | `true`        | Chamfer box corners so the silhouette reads rounded                  |
| `bevel_width`    | float | `0.012`       | Bevel size in meters (small = subtle rounding)                       |
| `bevel_segments` | int   | `2`           | Chamfer segments (1–2 keeps it low-poly)                             |

If `location` is omitted in a JSON list, characters are auto-lined-up along X.

### Style behavior notes

- **jumpsuit**: the top color extends down the legs (one continuous garment).
- **apron**: a front panel over the normal top; legs keep their `bottom` color.
  The `apron` field takes any palette color, not just red.
- **skirt / dress**: A-line shape (narrow waist, wide hem). `dress` hangs to
  mid-shin; `skirt` to upper thigh. Bare legs render below the hem.
- **shorts**: cloth to mid-thigh, bare shin below.

### Headwear

`none`, `cop_cap`, `ranger_cap`, `hardhat`, `hardhat_yellow`, `ballcap`,
`fire_helmet`, `beret`.

---

## Color palette

Colors are referenced by string key. A missing/unknown key renders **magenta** so
mistakes are obvious. Current keys:

- **Skin**: `skin_light`, `skin_medium`, `skin_tan`, `skin_dark`
- **Hair**: `hair_black`, `hair_brown`, `hair_blond`, `hair_gray`
- **Shoes**: `shoe_black`, `shoe_brown`
- **Helmets/caps**: `cap_white`, `helmet_white`, `helmet_yellow`, `fire_red`
- **Clothing & accents**: `medic_blue`, `cop_blue`, `cop_navy`, `ranger_green`,
  `suit_navy`, `shirt_white`, `skirt_black`, `hivis_orange`, `hivis_silver`,
  `pink_tee`, `denim`, `prisoner_orange`, `apron_red`, `olive_shirt`, `khaki`,
  `tie_dark`, `badge_gold`, `belt_black`, `scrubs_teal`, `dress_mauve`,
  `leather_black`, `hoodie_olive`, `polo_blue`, `cardigan_gray`, `shorts_purple`,
  `tank_white`, `turnout_tan`, `tshirt_gray`, `skirt_gray`, `jeans_blue`,
  `burgundy`, `mustard`, `teal_shirt`, `navy_dress`, `lavender`, `forest_green`,
  `rust_orange`, `charcoal`, `cream_shirt`, `slate_blue`, `plum_skirt`
- **Face**: `glasses_dark`, `eye_dark`

Add a new color by inserting a key into the `PALETTE` dict in `character_builder.py`.

---

## Using from Python

```python
import character_builder as cb

# one preset
cb.build_character(cb.SPEC_EXAMPLES["police_officer"])

# a custom spec dict
cb.build_character({"name": "guard", "top": "cop_navy", "headwear": "cop_cap"})

# the whole preset crew
cb.build_all_presets()

# from a JSON file
cb.build_from_json("characters.json")
```

`build_character`, `build_all_presets`, and `build_from_json` all clear the default
scene first (the startup cube, camera, and light). Pass `clear=False` to add into an
existing scene instead.

---

## Built-in presets

`medic`, `police_officer`, `office_worker`, `businesswoman`, `ranger`,
`hivis_worker`, `casual_woman`, `construction`, `prisoner`, `shopkeeper`.

Defined in `SPEC_EXAMPLES` and registered in `CHARACTER_BUILDERS`. **Every builder
must be in `CHARACTER_BUILDERS` or it silently never runs.**

---

## Integrating with a scene assembler

Each character lives in a `CHAR_<name>` collection. To instance one (cheap for
crowds — all instances share one mesh datablock):

```python
src = bpy.data.collections["CHAR_police_officer"]
inst = bpy.data.objects.new("officer_inst", None)
inst.instance_type = 'COLLECTION'
inst.instance_collection = src
inst.location = (x, y, 0)
bpy.context.scene.collection.objects.link(inst)
```

---

## GLB export

`--glb [dir]` (or `cb.export_glb_per_character(dir)`) writes one `.glb` per
character. Each is **rebuilt fresh at the world origin** in a clean scene, so it
imports centered with feet on the xy-plane — ready to drop onto a ground plane or
instance at any position. Files are GLB (single binary, Y-up), with modifiers
applied and the rig included but no animation clips.

Because the GLB export rebuilds and clears the scene, in the CLI it runs **after**
`--render` (which needs the lineup intact). The export uses the specs captured at
build time (`_BUILT_SPECS`).

---

## Known limits

Geometry-only by design — no beards, no shirt graphics, no reflective trim stripes.
Those are texture-map territory, intended to be added by a downstream diffusion /
photorealism pass rather than baked into the mesh.

### Notes from the build (worth keeping)

- **GLB recentering:** moving an already-built, rigged character to the origin
  before export does not work reliably — the mesh is parented to the armature, and
  `export_apply` bakes world transforms into the vertices, so shifting object
  transforms either gets undone by the dependency graph or desyncs the mesh from the
  rig. The robust approach (used here) is to **rebuild each character at the origin**
  rather than move it after the fact.
- **Verifying exports:** check the actual `POSITION` accessor bounds in the GLB, not
  just node translations — a position offset can hide inside the vertex data while
  the node transform reads zero.
- **Rig binding:** envelope weights (not heat/auto weights) are used because the mesh
  is many separate boxes joined together; the heat solver fails on that non-manifold
  geometry. glTF caps skinning at 4 bones per vertex, which prints a harmless warning.

## Files

- `character_builder.py` — the builder, palette, presets, and CLI
- `characters.json` — example spec with 29 characters
- `README.md` — this file
