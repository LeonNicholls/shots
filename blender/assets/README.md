# 3D Asset Library

This directory acts as the local static asset repository for **Project Overlord** and the movie generation pipeline. It contains high-fidelity, pre-textured `.glb` assets (furniture, vehicles, dinnerware, appliances, props) designed to be imported dynamically into Blender scenes.

---

## Directory Contents

- **`*.glb`**: The 3D model files in GLTF/GLB format.
- **[assets.txt](file:///home/leon/Downloads/shots/blender/assets/assets.txt)**: A flat plain-text file registry listing each file name and its primary text description (e.g. `car1.glb: light green pickup car`).
- **[asset_catalog.json](file:///home/leon/Downloads/shots/blender/assets/asset_catalog.json)**: The auto-generated, structured metadata catalog. It lists every verified asset with its category, tags, and scale-preserving unrotated dimensions in meters.
- **[generate_catalog.py](file:///home/leon/Downloads/shots/blender/assets/generate_catalog.py)**: The Python build tool that processes `assets.txt`, inspects GLB shapes in Blender headlessly, extracts native dimensions, and updates `asset_catalog.json`.
- **[assets.txt](file:///media/leon/oldlarge1/Downloads/shots/blender/assets/assets.txt)**: A flat plain-text file registry listing each file name and its primary text description (e.g. `car1.glb: light green pickup car`).
- **[asset_catalog.json](file:///media/leon/oldlarge1/Downloads/shots/blender/assets/asset_catalog.json)**: The auto-generated, structured metadata catalog. It lists every verified asset with its category, tags, and scale-preserving unrotated dimensions in meters.
- **[recommended_assets.json](file:///media/leon/oldlarge1/Downloads/shots/blender/assets/recommended_assets.json)**: The curated target specification declaring 58 missing reusable assets across 3 priority tiers derived from screenplay audits.
- **[audit_script_props.py](file:///media/leon/oldlarge1/Downloads/shots/blender/assets/audit_script_props.py)**: CLI audit tool that inspects all screenplay (`*.nss.md`) files, extracts declared `$PROP` definitions and zone furniture, and tracks catalog coverage metrics.
- **[generate_catalog.py](file:///media/leon/oldlarge1/Downloads/shots/blender/assets/generate_catalog.py)**: The Python build tool that processes `assets.txt`, inspects GLB shapes in Blender headlessly, extracts native dimensions, and updates `asset_catalog.json`.

---

## Asset Metadata Schema (`asset_catalog.json`)

Each asset in the JSON catalog is registered using this schema:

```json
{
  "filename": "range_gas_cooktop.glb",
  "description": "range gas cooktop",
  "category": "prop",
  "tags": ["cooktop", "gas", "prop", "range"],
  "dimensions_m": [1.493, 0.786, 1.214]
}
```

- **`category`**: Grouping identifier used by downstream tools and generators (`vehicle`, `seating`, `table`, `storage`, `lighting`, `bed`, `dinnerware`, `cutlery`, `food`, `kitchenware`, `electronics`, `decor`, `prop`).
- **`dimensions_m`**: True local bounding box dimensions of the asset at scale `1.0` (width, depth, height in meters), independent of any orientation rotation embedded in the file.

---

## Model Origins & Staging Placement

Assets must be authored with their coordinate origins positioned at their **intended alignment or staging surface**:

1.  **Floor-Standing Furniture** (e.g., chairs, tables, beds, cabinets, standing lamps):
    - Origin must be located at the **bottom-center** (feet level).
    - Placing the asset at `Z = 0.0` puts it flat on the floor.
2.  **Surface-Inset / Nested Props** (e.g., kitchen sinks, cooktops):
    - Origin must be located at the **mounting rim/border plane**.
    - Placing the asset at the counter surface height (e.g., `Z = 0.9`) aligns the rim flush with the counter, allowing basins/underparts to drop naturally inside the cabinet volume.
3.  **Ceiling-Mounted Fixtures** (e.g., pendant lights, chandeliers, ceiling fans):
    - Origin must be located at the **canopy/ceiling mounting cap**.
    - Placing the asset at ceiling height (e.g., `Z = 2.8`) aligns the cap flush against the ceiling while the cord or rod hangs downward.
4.  **Wall-Mounted Props** (e.g., wall sconces, mirrors, paintings):
    - Origin must be located at the **mounting plate back-surface**.

This native-origin design simplifies the staging pipeline, eliminating the need for automated bounding box bounding-box shift corrections.

---

## How to Regenerate the Catalog

If you add new assets to `assets.txt` or modify existing GLBs, you should rebuild `asset_catalog.json` to keep dimensions and tags synchronized.
If you add new assets to `assets.txt` or modify existing GLBs, you can rebuild `asset_catalog.json` to extract native dimensions and register new items.

Run the build script headlessly from the project workspace root directory:

```bash
# Execute using the local Blender environment
/home/leon/blender-5.2.0-linux-x64/blender -b -P blender/assets/generate_catalog.py
```

### Preservation of Manual Edits (Non-Destructive Update)

`generate_catalog.py` merges with existing catalog data non-destructively:

- **Manual Edits Preserved**: Any manual edits you make to `asset_catalog.json`—including `category`, `tags`, `description`, or custom attributes—are strictly preserved across regenerations.
- **Dimensions Always Derived from GLB**: The `dimensions_m` property is always calculated directly from the imported 3D mesh geometry in the `.glb` file, ensuring dimensional accuracy even if model meshes are updated or scaled.
- **New Assets Auto-Classified**: Newly introduced assets (not previously in `asset_catalog.json`) automatically have baseline `category` and `tags` derived from keywords and descriptions, which can then be customized manually in the JSON file.

### How Bounding Box Measurement Works

To prevent rotated models (e.g., assets imported with non-zero quaternions) from returning inflated axis-aligned bounds, [generate_catalog.py](file:///home/leon/Downloads/shots/blender/assets/generate_catalog.py) projects all imported mesh vertices back into the scale-preserving local coordinate system of the asset's root node before finding bounds:
$$\text{local\_vert} = \mathbf{M_{\text{rot\_trans}}^{-1}} \cdot \mathbf{M_{\text{obj\_world}}} \cdot \text{vertex}$$
This ensures the dimensions in `asset_catalog.json` perfectly match the local Dimensions properties shown in the Blender Transform sidebar.
glTF files adhere to the $+Y\text{ Up}$ convention, which Blender's glTF importer automatically converts to Blender's native $+Z\text{ Up}$ world space. [generate_catalog.py](file:///media/leon/oldlarge1/Downloads/shots/blender/assets/generate_catalog.py) measures dimensions directly in this upright coordinate space:

- **Height (Z)**: Evaluated directly along the upright vertical axis ($Z_{\max} - Z_{\min}$).
- **Width (X) & Depth (Y)**: The horizontal coordinates in the ground plane ($XY$) are un-rotated by the root object's yaw angle ($\psi$) around $Z$ before finding extents:
  $$\mathbf{p} = \mathbf{R_Z}(-\psi) \cdot \mathbf{M_{\text{obj\_world}}} \cdot \text{vertex}$$
  This ensures `dimensions_m` `[width, depth, height]` correctly preserves the true vertical height (preventing depth/height inversion from $+Y\text{ Up}$ models) while preventing models with horizontal yaw rotation from producing inflated axis-aligned bounds.

---

## Screenplay Prop Audit & Recommended Expansion Catalog

To populate AI-generated sets with high-fidelity props relevant to narrative screenplays, the asset catalog is audited against scripts generated across `scripts/writer/evals` and `scripts/writer/output` (covering 23 distinct genres).

### Running the Audit Tool

Run `audit_script_props.py` to re-audit screenplay props, check catalog coverage, and report missing assets:

```bash
# Terminal report
python3 blender/assets/audit_script_props.py

# Export full metrics to JSON
python3 blender/assets/audit_script_props.py --json audit_results.json
```

### Prioritized Target Assets (`recommended_assets.json`)

The target specification in `recommended_assets.json` defines 58 missing reusable assets across three priority tiers:

#### Tier 1: Core Essentials (P0 - 21 Assets)

Ubiquitous across nearly all genres (courtroom, interrogation, office, mystery, broadcast):

- **Writing**: `leather_notebook.glb`, `ballpoint_pen.glb`, `fountain_pen.glb`, `pencil.glb`, `legal_pad.glb`, `spiral_notepad.glb`, `clipboard.glb`, `file_folder.glb`, `documents.glb`
- **Drinkware**: `carafe.glb`, `glass_tumbler.glb`, `ceramic_mug.glb`
- **Electronics**: `boom_microphone.glb`, `headphones.glb`, `office_phone.glb`, `desktop_monitor.glb`, `desk_clock.glb`
- **Security & Lighting**: `padlock.glb`, `keys.glb`, `flashlight.glb`, `candlestick.glb`

#### Tier 2: Secondary Standard Dressing (P1 - 19 Assets)

Standard dressing for technical, investigative, corporate, and law enforcement environments:

- **Documentation**: `ledger.glb`, `ring_binder.glb`, `evidence_bag.glb`
- **Communications & Security**: `audio_mixer.glb`, `office_phone2.glb`, `walkie_talkie.glb`, `handcuffs.glb`, `lockbox.glb`, `lanyard.glb`
- **Bags & Accessories**: `briefcase.glb`, `satchel.glb`, `stopwatch.glb`, `wristwatch.glb`, `thermos_flask.glb`
- **Desk Fixtures**: `stapler.glb`, `tape_dispenser.glb`, `metal_ruler.glb`, `votive_candle.glb`, `drink_coasters.glb`

#### Tier 3: Atmospheric & Genre Dressing (P2 - 18 Assets)

Specialized dressing for noir, fine dining, horror, period, medical, and scientific settings:

- **Noir & Smoking**: `glass_ashtray.glb`, `lighter.glb`, `matchbox.glb`, `tactical_pen.glb`
- **Personal & Investigation**: `reading_glasses.glb`, `magnifying_glass.glb`, `service_call_bell.glb`, `whistle.glb`
- **Tableware & Dining**: `serving_tray.glb`, `cloth_napkins.glb`
- **Scientific & Industrial**: `pressure_gauge.glb`, `microscope.glb`, `pill_bottle.glb`, `specimen_jar.glb`, `rotary_timer.glb`
- **Atmospheric Lighting & Desk**: `oil_lantern.glb`, `paperweight.glb`, `document_tray.glb`

### Reusable vs. Niche Exclusion Protocol

- **Reusable Assets**: Common physical objects serving staging or business functions across 2+ genres/settings. When a script references a specific document or prop (e.g. `$EXHIBIT_01_STIPULATION`), it maps to an archetypal reusable model (`documents.glb` or `file_folder.glb`).
- **Niche Exclusions**: Story-specific MacGuffins, fantasy items, or hyper-specific biological artifacts (e.g. `$CHIMERA_SKELETON_KEY`, `$STRATOSPHERIC_PLANKTON_CLOUD`, `$CHIPPED_PRIMARY_FEATHER`) are excluded from the generic asset catalog and should be handled via bespoke procedural generation or downstream AI inpainting.

## Blender asset preparation

- Use wireframe mode to join meshes
- Move object so it is on the 3D origin
- View object dimensions (N)
- Resize to be realistic
- Ctrl+A, Apply, All Transformations
- Right-click, Set Origin, Origin to 3D Cursor
- File/External Data/Automatically Pack Resources
- File/Export/gLFT 2.0 (.glb/.gltf): Limit to selected objects; Mesh/Apply Modifiers; Animation off
