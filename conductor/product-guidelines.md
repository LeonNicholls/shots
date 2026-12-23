# Product Guidelines: Shots

## Narrative Style
- **Tone:** Cinematic and immersive, with a focus on world-building.
- **Storytelling:** Strong emphasis on character arcs and consistent environmental logic.
- **Pacing:** Defined by dialogue length and cinematic pacing (e.g., slow dolly shots for emotional moments).

## Visual Identity
- **Cinematic Precision:** Adhere to real-world camera properties (e.g., 50mm lens for portraits, f/4 aperture for clarity).
- **Consistent Aesthetics:** Strict use of Character DNA, Environmental Bibles, and 4K Hero Master Plates to maintain continuity.
- **Spatial Continuity:** Utilize the 'Ingredients-to-Image' pattern with structured [SET_FIXED] and [CAST_FIXED] prompt blocks, enriched location tags, and scene-level lighting bibles to enforce consistent actor placement.
- **Grammar Enforcement:** Mandatory 180-degree rule validation and geometry-derived eyeline checks to prevent jarring screen-direction errors.
- **Frontal Angle Rule:** For any shot where the subject is in a face-to-face conversation across furniture, never use `angle: 'frontal'`. Instead, use `3q_frontal_left` or `3q_frontal_right` to avoid "shooting through" the other actor. Frontal is reserved for shots where the subject faces an empty space.
- **Visual Clarity:** Every shot must be validated via Vision QA (Moondream) to ensure key narrative elements (e.g., "Anchor Elements") are present.

## Motion and Transitions
- **Dynamic Camera Control:** Prefer intentional camera movements (e.g., Dolly In, Orbit, Crane) over static shots.
- **Extension Logic:** Seamless concatenation of LTX-Video clips through recursive frame chaining to maintain take length.

## Audio and Sound Design
- **Dialogue-First Pacing:** Timing of shots is determined by the duration of the generated dialogue.
- **Zero-Shot Voice Cloning:** Use reference audio to ensure vocal consistency across characters.
- **Layered Audio Assembly:** Integrated SFX (e.g., foley, hits) and emotion-mapped music with professional ducking during dialogue.

## Hardware Optimization
- **Sequential VRAM Management:** Strict sequencing of LLM reasoning, visual generation, and QA to fit within 24GB VRAM.
- **Hybrid Cloud Support:** Maintain a local-first philosophy while allowing optional high-quality cloud generation via Gemini API.
