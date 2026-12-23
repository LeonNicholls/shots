# Specification: Improved Shot Blocking Diagrams

## Overview
The current image-based blocking diagram generation is prone to hallucinations (multiple cameras, incorrect positions) and unnecessary visual clutter. This track implements a programmatic, data-driven approach to generating minimalist, accurate, and technical blocking diagrams that serve as a reliable source of truth for shot generation.

## Goals
- Transition from image-generated diagrams to programmatic rendering (SVG/Canvas).
- Implement a detailed spatial JSON schema for scene and shot blocking.
- Use Chain-of-Thought (CoT) reasoning in the LLM to calculate precise spatial coordinates.
- Ensure diagrams are minimalist, technical, and accurately represent the shot type and camera angle.

## Functional Requirements

### 1. Spatial Data Extraction (DSR Phase 1)
- The `ContentParser` (Qwen 27B) must be updated to output a `blocking_data` object for each scene and shot.
- **Scene Blocking Data:**
    - Room dimensions (bounding box).
    - Coordinates of permanent fixtures (doors, windows, wild walls).
    - Initial coordinates of all characters and props.
- **Shot Blocking Data:**
    - Updated coordinates of actors/props involved in the shot.
    - Exactly one camera position (X, Y) and orientation (Yaw).
    - Camera FOV (field of view) angle based on shot type.

### 2. Programmatic Rendering (DSR Phase 2)
- A new `BlockingRenderer` utility will be created using D3.js or a Node.js Canvas library.
- The renderer will take the `blocking_data` JSON and produce a minimalist, monochrome SVG or PNG.
- **Symbology:**
    - **Characters:** Labeled circles with a small "nose" or arrow indicating facing direction.
    - **Camera:** Standard camera icon or triangle at the specified coordinates, oriented correctly.
    - **FOV:** Dashed lines emanating from the camera icon representing the frustum.
    - **Environment:** Clean, thin lines for walls and rectangles for props.
- **Shot Context:** The diagram should focus on the area relevant to the shot, including only a minimalist layout of the room.

### 3. Pipeline Integration
- Update `Orchestrator` to call the `BlockingRenderer` instead of the image provider for blocking diagrams.
- Use the generated diagram as a visual reference for the final frame generation (as it currently does, but with higher accuracy).

## Non-Functional Requirements
- **Consistency:** The spatial coordinates must remain consistent across all shots in a scene.
- **Performance:** Programmatic rendering should be faster and more reliable than image generation.
- **Maintainability:** The rendering logic should be decoupled from the LLM prompt.

## Acceptance Criteria
- [ ] `MovieDocumentSchema` updated with `blocking_data` field.
- [ ] `ContentParser` updated with CoT prompts for spatial reasoning.
- [ ] `BlockingRenderer` utility implemented and tested.
- [ ] `Orchestrator` successfully generates and saves programmatic blocking diagrams.
- [ ] Generated diagrams contain exactly one camera and correct actor positions.
- [ ] Final shot images accurately reflect the framing and positioning in the blocking diagram.

## Out of Scope
- 3D procedural set generation (staying with 2D overheads for now).
- Real-time animation of diagrams (static assets only).
- Multi-camera "live" switching support.
