# Archived Project Overlord v1 (Imperative 7-Phase Generator)

This directory contains the retired v1 Blender set generator, archived when replaced by the **v2 declarative JSON blueprint → constraint solver → Blender compiler** pipeline in `blender/sets/generator/`.

## Why v1 Was Archived
v1 relied on an LLM agent iteratively writing and exact-string-patching a 300–500 line imperative Python script (`scene_builder.py`) against `scene_lib.py` across 7 serially vision-gated phases (`1a → 1b → 2 → 3 → 3b → 4 → 5`). That authoring surface was fragile across model families (Gemini vs. local Ollama vs. Ollama Cloud) and non-institutional set specs.

## Contents
- `main_v1.py`: v1 7-phase orchestration CLI
- `tools.py`: v1 file-patching, Blender execution, and catalog query agent tools
- `system_prompt.py`: v1 938-line imperative Python coding prompt
- `verify_scene.py`: v1 7-phase VLM + decision pre-gate verifier
- `agent_config.py`: v1 Antigravity `Agent` / `OllamaOverlordAgent` loop harness
- `test_*.py`: v1-specific unit tests coupled to the 7-phase loop and `tools.py`

## Shared Runtime Kept Active in `blender/sets/generator/`
`scene_lib.py`, `finalize.py`, `_finalize_single_pass_worker.py`, `extract_metadata.py`, `camera_rigs.py`, `backdrop_analyzer.py`, `render_viewport.py`, `previs.py`, `location_layouts.py`, `hero_prop_slots.py`, `ollama_adapter.py`, `comfyui_client.py`, `catalog_lint.py` (used by `blender/doctor.py` Check 10), `sim_metrics.py`, and `batch_runner.py` remain active in the parent directory.
