# Specification: Relational Blocking Schema for Scene Generation

## Overview
Replace the current coordinate-based blocking approach (`movie_sequence.json`) with a relational schema to prevent AI hallucinations, floating props, and geometry collisions. Gemini will describe the staging using relationships (e.g., `actor.seated_on = chair_S`), and a new deterministic resolver in `scene_builder.py` will handle 3D arithmetic and placement.

## Functional Requirements

### 1. Relational Schema JSON Structure
*   **Entities:** Top-level lists for `furniture`, `actors`, `hand_props`, `wall_decor`, `lighting`, and `shots`.
*   **Anchors:** Entities are placed using semantic references (e.g., `<entity_id>.<snap_name>`, `room.center`, `room.wall_N`).
*   **Poses & Bindings:** Actor entries utilize a closed enum of postures (`standing`, `seated`, `seated_at_table`, `leaning`, `lying`, `crouching`) mapped to explicit asset snaps.
*   **Hand Props:** Strictly bound to defined `surface` snaps or an actor's `hand` snaps.
*   **Cinematographic Shots:** Cameras defined via descriptive enums (`shot_type`, `framing`, `angle`, `height`, `lens_mm`) and automatically track `subject` snaps (e.g., `eye`), replacing manual X/Y/Z coordinate placements.

### 2. Scene Resolution Engine
*   **Dependency Graph:** Construct an acyclic graph of anchor dependencies, topologically sorted before spawning assets.
*   **Offset Frame:** Local offsets (`offset_local`) apply relative to the *anchored entity's* local frame.
*   **Multi-actor Groupings:** Validation allows multiple actors on the same piece of furniture provided they reference *distinct full snap paths* (e.g., `bench.seat_1` and `bench.seat_2`).

### 3. Validation Layer
*   Strict validation against the existing 92-asset `props_library_manifest.json`.
*   Loud failure on cycles, invalid snaps, or unauthorized enums. Returns structured errors intended for LLM fix-it turns.

### 4. Migration & Tooling
*   **Converter:** Implement `legacy_to_relational.py` with heuristics to translate older `movie_sequence.json` coordinate data into the new relational format.
*   **Prompt Update:** Revise the Gemini orchestrator prompt to enforce the relational format and feed the asset manifest. 

## Non-Functional Requirements
*   **Deterministic:** The resolver must yield identical Blender scenes for identical JSON payloads.
*   **Token Efficiency:** The generated JSON payload should average ≤ 50% of the token count of the legacy approach.

## Acceptance Criteria
*   **Reliability:** ≥ 95% of generated scenes build without resolver errors.
*   **Visual Correctness:** 100% of seated actors sit in a real chair; 100% of hand props rest on a real surface.
*   **Camera Tracking:** ≥ 90% of cameras properly frame their intended subjects at the specified size.
*   **Retries:** Gemini LLM retries average ≤ 1 per scene.

## Out of Scope
*   New Blender assets or asset categories.
*   Dynamic physics simulation or collision detection.
*   Multi-room scene orchestration.
*   Wire-level backward compatibility in the resolver (bridged by the converter script).
*   Algorithmic enforcement of the 180° rule/camera continuity.