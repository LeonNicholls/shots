# Higgsfield CINEDANCE V4 & Acting System Reference

This document serves as the master engineering and cinematography reference for prompt architecture, character performance, and asset discipline in generative AI filmmaking, derived from Higgsfield's 95-minute AI feature film production (*HELL GRIND*, Cannes 2026).

---

## 1. Core Principles

1. **Assets First**: Lock character sheets, location sheets, and prop sheets in pre-production before generating shots.
2. **Headless Front-Body Rule**: On 3-panel character reference sheets (Front, Back, 3/4 Close-up), the front full-body figure has **NO HEAD / neck-down only**. This forces downstream diffusion and video models to source facial identity exclusively from the high-resolution 3/4 close-up portrait rather than the tiny, blurry full-body face.
3. **State Segregation**: Every physical state of a character (`@char_base`, `@char_wet`, `@char_wounded`, `@char_blood`) is a distinct asset. Never mix multiple states in one prompt.
4. **GEO Spatial Layout Map**: Locked spatial floor-plan (landmarks, distances in meters, 180° camera axis, lighting direction) pasted identically across all shot prompts in a scene to eliminate character teleportation.
5. **Acting is Behavior Under Pressure**: Never write emotional adjectives ("angry", "sad", "shocked"). Write observable muscle tension, breath rate, jaw set/release, pupil catch-lights, and physical business.
6. **Strict Dialogue Isolation**: Spoken lines exist **ONLY** in the `AUDIO` block with verbatim Voice profiles; zero dialogue in action timing; lips remain still for listening characters.
7. **First-Frame Occupancy Lock**: Every shot begins with required subjects already in position on frame 1 (no empty establishing beat or delayed reveals).

---

## 2. CINEDANCE V4 Video Prompt Architecture

Every video prompt follows this rigid 12-section skeleton:

```text
SCENE CONTEXT
EXACT [N] CHARACTERS — NO DUPLICATES: [CHARACTER LIST]. [Short 1-2 sentence context of this shot]. Single continuous [D]-second shot, real time, no cuts.

ACTIVE REFERENCES
@[char_tag] for character reference — [concise anchors: role, state, unique marks]. 100% matches the reference.
@[loc_tag] for location reference — take only space and texture: [materials, lighting]. Do not inherit camera angle, framing, or composition.
@[prop_tag] for prop reference — [material, scale, hand contact].

LOCATION MAP
[Locked GEO Spatial Layout: primary landmark, secondary landmark, 180° axis, lighting direction, distances in meters, camera side relative to light].

FIRST FRAME AND SPATIAL BLOCKING
First visible frame already contains all required characters in their correct positions. No empty establishing frame. No delayed character reveal. [Position, body facing direction, and gaze lines for each subject].

FORMAT MODE
Single continuous take, [D] seconds, real time, no cuts, no speed ramps.

OPTICS
[Discrete FOV in degrees: 84° / 47° / 29° / 18° / 8°], camera [X] meters from subject, [DOF behavior and spatial readability].

CAMERA
[Physical camera operator behavior, camera height, movement speed in km/h, shadow side placement].

ACTION TIMING
0.0–1.0s — [Spatial fixing beat: positions held, room readable].
1.0–[X]s — [Concrete action beat with physical business].
[X]–[D]s — [Reaction beat with interrupted-action accent].

PHYSICS
[Gravity, mass, inertia, ground pressure, cloth delay, contact shadows, liquid viscosity].

LIGHTING
[Single source logic, key/backlight direction, camera on shadow side, no flat front beauty fill].

AUDIO
Diegetic environmental SFX only. [CHARACTER] voice (verbatim): "[Voice prompt]". Spoken line: "[Quoted Line]".
STRICT REQUIREMENT: Active speaker articulates words on-camera with natural mouth and jaw movement. Silent characters keep lips closed. No music.

CHARACTER ACTING & EYE LIFE
[Adapted behavior profile, objective, muscle tension, breath rhythm, micro-saccades leading the head turn, phased blinking (lazy blink -> double-blink -> hard reset-blink), wet living catch-lights].

POSITIVE CONSTRAINTS
Exactly [N] people in frame, and no one else. Exactly [P] props, never multiplied. Photoreal. NON-IP. 16:9. [D]s. SFX only. NO CGI. Cinematic.
```

---

## 3. The 16-Section Acting Rubric

### 3.1 The 5 Pillars of Every Scene
1. **Objective**: Verb directed at the partner ("make him confess", "convince her I'm fine").
2. **Obstacle & Stakes**: What prevents getting it, and the cost of failure.
3. **Tactics**: Concrete action verbs (to press, to charm, to shame, to bargain). Change tactic when one fails.
4. **Beats**: Unit of action; every beat change is visible in posture, tempo, or gaze.
5. **Subtext**: What the character actually thinks and hides.

### 3.2 Eye Life Protocol (Mandatory in Every Shot)
- **Micro-saccades**: Continuous gaze targeting; eyes flick to target a beat before the head moves.
- **Phased Blinking**: `one lazy blink -> quick double-blink -> hard reset-blink`.
- **Wet Catch-Lights**: Natural reflection in pupils; prevents flat mannequin look.

### 3.3 Physical Business & Interrupted Action
- Characters perform tasks (wiping glass, checking tablet, rolling a coin).
- **Interrupted Action Accent**: Freezing or stopping the task mid-motion is the strongest dramatic punctuation for hearing key news.

---

## 4. Atlas of Bad Acting & Prompt Fixes

| # | Symptom | How It Looks in AI Video | Prompt-Level Fix |
|---|---|---|---|
| 1 | Indication / Mugging | Eyebrow gymnastics, exaggerated grimaces | Remove emotion adjectives; specify physical business and objective |
| 2 | Waiting for Cue | Empty frozen face until partner stops speaking | Reaction starts mid-line of partner; continuous listening |
| 3 | Monotactics | One tone throughout shot | Break into timed beats (0-2s, 2-5s) with changing physical tactics |
| 4 | Dead Eyes | Glassy unblinking stare | Mandate micro-saccades, phased blinking, and live catch-lights |
| 5 | Emotional Reset | Instantly recovers after intense event | Enforce state inertia: uneven breath and tremor carry across cuts |
| 6 | Synchronized Ensemble | All background characters react at once | Stagger reactions in a wave; strong characters remain still, weak fidget |

---

## 5. Surgical Editing Hierarchy (Lira Rules)

1. **Nano Banana Pro (NBP)**: First choice for all image edits. Minimal CHANGE, exhaustive PRESERVE EXACTLY.
2. **Seedream 4.5**: Texture-slop cleanup only (skin pores, fabric weave). Never point edits.
3. **GPT Image 2**: Last resort for finest local surgery and reverse angles.
4. **Soul Models**: Rebuilding or new generation only. An image never runs through a model twice in full.
