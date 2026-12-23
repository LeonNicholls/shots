# Specification: Improve Location Consistency with Wide-Shot References

## Overview
The current approach of using hero master plates for locations is insufficient for maintaining visual consistency across a scene. This track implements a new generation strategy where a wide/establishing shot of the location with characters in place is generated first. Subsequent supporting shots (OTS, close-ups, etc.) are then generated within the same session/context using the initial wide shot as a reference.

## Functional Requirements
1. **Replace Hero Master Plates:** Remove the existing logic that generates and relies on standalone hero master plates for locations.
2. **Wide-Shot Generation:** Implement a new step at the beginning of scene assembly to generate a wide/establishing shot of the scene featuring the characters.
3. **Session Context Management:** Establish a shared context/session using the Nano Banana 2 image model to ensure that subsequent image generations inherit traits from the wide shot.
4. **Context Prioritization:** Ensure that prompts for supporting shots prioritize Lighting/Atmosphere, Character Blocking, and Background Details derived from the initial wide shot.
5. **Auto-Retry Fallback:** Implement an automatic retry mechanism (up to a configured limit) if the initial wide shot generation fails to meet quality standards.

## Non-Functional Requirements
- Maintain compatibility with the Gemini API (Nano Banana 2).
- Ensure the new logic integrates smoothly with the "Shot-by-Shot Execution" phase.

## Out of Scope
- Modifying the video generation or audio pipeline.
- Changes to the Character DNA extraction logic.