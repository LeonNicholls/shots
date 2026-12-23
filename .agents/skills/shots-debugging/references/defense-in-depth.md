# Defense-in-Depth Validation in the Shots Pipeline

## Overview

Fixing a bug at a single point leaves the pipeline vulnerable to regressions when new standing sets, LLM prompt paths, or test mocks bypass that check.

**Core principle:** Validate at every layer data passes through so the invalid state becomes structurally unrepresentable.

## The Four Defense Layers in Shots

### Layer 1: Schema & Entry-Point Contracts (TypeScript / Zod & NSS Linter)
Reject invalid screenplay declarations or sequence schemas immediately before invoking Blender or AI providers:
- Validate `.nss.md` scripts with `npx tsx scripts/generator/cli.ts lint <script.nss.md> --registry blender/standing_sets_catalog.json`.
- Enforce strict Zod contracts in `DirectorSequenceSchema` (`src/schemas/`) and `ShotValidator` (`src/pipeline/shot-validator.ts`) — e.g. coercing `camera_movement` to `"static"` whenever `end_frame` is absent, and normalizing shot IDs via `matchShotId`.

### Layer 2: AST & Build-Time Static Gates (`blender/doctor.py` & `catalog_lint.py`)
Catch silent 3D failure modes at build time without needing a GPU render:
- Register builders with `@register_set`, `@register_asset`, `@register_dressing`.
- Enforce catalog-first asset usage via `catalog_lint.py` (`CATALOG_DUPLICATE_ERROR`) so primitive cubes/cylinders cannot masquerade as catalog props.
- Run `npm run doctor` and `npm run test:smoke` to verify action-zone vocabulary, snap anchors, and set specs.

### Layer 3: Runtime 3D Scene & Geometry Validators (`scene_lib.py` & `director_setup.py`)
Enforce physical and spatial invariants inside Blender before saving `.blend` files or rendering:
- `validate_scene_integrity()` in `scene_lib.py`:
  - Checks 1D wall interval exclusivity (`WallRegistry`, `≥ 0.15m` spacing).
  - Runs two-phase orientation validation: first `validate_desk_chair_facing` with `cardinal=True` (`0°, 90°, 180°, 270°`), updates the view layer, and then runs `validate_interactive_prop_facing`.
- `director_setup.py` Per-Shot QA (`setup_qa_report.json`):
  - Verifies chair-seat grounding, 16:9 NDC frustum visibility, front-hemisphere facing dot products, and 3D raycast line-of-sight obstructions.

### Layer 4: Post-Render & Multimodal QA Gates (`VisualQAGate` & Greenlight `gates.json`)
Verify generated media before downstream assembly:
- Deterministic ID-pass pixel counting (`id_pass.png`) to confirm exact actor visibility without lighting color false positives.
- `VisualQAGate` (`turns/qa_report.json`) to verify `compositionPreserved`, character count, and wardrobe fidelity across sequential inpainting turns.
- `RoughCutEditor` spine quarantine: automatically drops unstyled 3D mannequin pre-vis shots (`styled_base.png` missing or byte-identical to `beauty.png`).

