# Generating consistent keyframes for multi-shot coverage in AI filmmaking

The most reliable April 2026 workflow for generating multi-angle keyframes of the same location is no longer "prompt-to-image" — it is **"ingredients-to-image"**: a master plate + 2–3 reference images + a structured scene bible, routed through Nano Banana Pro, FLUX.2, or a Blender-to-ComfyUI control pipeline. **Pixel-accurate cross-shot consistency is still not solved by any single model**, but three techniques — the _master-shot-as-reference_ pattern, the _grid generation_ trick, and _3D previs + ControlNet_ — now deliver 80–95% consistent coverage for CU/MS/WS/OTS/reverse setups when combined. This matters because the keyframe stage has become the actual "pre-production" of AI filmmaking: the image lock determines what downstream video models (Veo 3.1, Wan 2.2, Kling 2.6) can deliver. The rest of this report maps the tool landscape, the dominant practitioner workflows, the failure modes, and the emerging world-model approaches that will likely reshape this space in the next 12 months.

## The three techniques that actually work today

Three patterns dominate serious production workflows in early 2026, and most top practitioners use them in combination.

**Master-shot propagation** is the workhorse. Generate one hero establishing frame at 4K in Nano Banana Pro or FLUX.2 Pro, then feed that image itself as the primary reference — labeled as "location" or `image_1` — for every subsequent angle. The prompt pattern: _"Match the reference image exactly. Same room, same time of day, same lighting as image_1. New camera: low-angle OTS reverse at 35mm, [character] from image_2 consistent face/wardrobe."_ Nano Banana Pro (Gemini 3 Pro Image) is the consensus #1 here, accepting **up to 14 reference images with up to 5 consistent people**, with explicit camera-angle and lighting adjustment built in. Google's own launch demo literally showed _"establishing shot, medium shot, close-up, and POV shot for a film scene"_ — the user's exact use case. FLUX.2 Pro (Black Forest Labs, Nov 2025) is the credible alternative with up to 10 references, direct pose control, and hex-code color matching for strict wall/upholstery continuity. Seedream 4.5 (ByteDance) matches the 14-reference count and ships a dedicated "sequential image / linked scenes" mode built for storyboards.

**Grid generation** — popularized by PJ Ace (whose Beckham IM8 spot hit 233M views in three days) — exploits the fact that within a single image, any diffusion model enforces perfect lighting and geometry consistency. Prompt for _"a 2×2 grid of the same diner scene, same two characters, four angles: wide master, over-the-shoulder on Maya, close-up on Detective Cowley, reverse close-up on Maya, matching lighting"_ and crop the output. The coverage is pixel-perfect because it is literally one rendered scene. Practitioners then upscale each crop and use it as a keyframe into Kling, Veo, or Wan. Variants include Midjourney's Zoom-Out progressive workflow (start at extreme CU, zoom out to MS then WS, each inheriting the prior frame's environment) and Gabe Michael's "Crop Duster" method (generate one very wide master and crop CU/MS/OTS out of it, then use Flux Kontext inpainting to alter expression per crop).

**3D previs + ControlNet** is the most deterministic path and the only one that reliably solves the 180-degree problem. The pipeline: block a greybox set in Blender or Unreal 5.4 (walls, furniture primitives, mannequins), place virtual cameras for each shot, render **depth + normal + canny** passes per camera, then in ComfyUI feed the stack into multi-ControlNet on FLUX.2 or SDXL with the hero plate as IP-Adapter or Kontext reference. Geometry becomes deterministic — the model only hallucinates textures and lighting, which the hero-plate reference anchors. Jake Oleson's AIFF 2024 silver-medal _Given Again_ scanned a real physical location as a Gaussian splat and moved a virtual camera through it, intrinsically solving reverse-angle consistency because the geometry actually persists. Mickmumpitz's widely-copied Blender-to-ComfyUI tutorial adds colored per-object mask sequences so "the wall is concrete, the floor is oak, the ceiling is exposed beams" stays consistent across every shot angle.

## Tool landscape ranked for environment consistency

The table below reflects practitioner consensus — drawn from Curious Refuge's Veo 3.1 review, the BFL FLUX.2 launch benchmarks, fal.ai's head-to-heads, and community threads — for _keeping the same location coherent across shot angles_, not character identity.

| Rank | Tool                                            | Max refs               | Why it wins for scenes                                                                                                                                                     | Key limitation                                                                     |
| ---- | ----------------------------------------------- | ---------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| 1    | **Nano Banana Pro** (Gemini 3 Pro Image)        | 14 (up to 5 people)    | Native camera-angle adjustment; Gemini 3's world-knowledge preserves logical spatial relationships across reverse angles; 4K; storyboard use-case is first-party supported | Sub-100% pixel accuracy; SynthID watermark; strict safety filter                   |
| 2    | **FLUX.2 Pro** (Black Forest Labs)              | 10                     | Best material/texture preservation; hex-code color lock; direct pose control; open-weight Dev variant for ComfyUI                                                          | Dev is non-commercial; heavy VRAM (FP16 needs 90 GB)                               |
| 3    | **Seedream 4.5** (ByteDance)                    | 14                     | Native 4K; "linked scenes" storyboard mode; ~4× cheaper than Nano Banana Pro at scale                                                                                      | Character drift in dense multi-subject scenes                                      |
| 4    | **FLUX.1 Kontext Max**                          | up to 10               | Multi-turn stability (0.92 cosine similarity across 6 edits per the arXiv paper); legendary iterative editing                                                              | Softens on tight masks; superseded by FLUX.2                                       |
| 5    | **Runway Gen-4 References**                     | 3                      | Filmmaker UX; one-click-to-video; explicit "coverage" marketing                                                                                                            | Only 3 refs is the binding constraint                                              |
| 6    | **World Labs Marble** 1.1                       | —                      | Generates a persistent 3DGS scene you can position virtual cameras inside; exports .spz/.ply/mesh to Blender/Unreal/AE                                                     | Slower; best for hero sets, not rapid iteration                                    |
| 7    | **ComfyUI (FLUX.2 + PuLID + IP-Adapter stack)** | unlimited              | Ultimate control; can stack character LoRA + scene reference + depth ControlNet at custom weights                                                                          | Technical overhead; local compute                                                  |
| 8    | **Midjourney v7 Omni Reference**                | 1 (collage workaround) | Best aesthetics                                                                                                                                                            | Can't separately reference character AND environment — crippling for this use case |

The universal consensus from working filmmakers: **nobody relies on one model.** The dominant 2026 stack is Nano Banana Pro for the hero plate and reference-driven coverage, FLUX.2 Pro for any shot where background texture matters most, ComfyUI fallback for shots requiring strict character LoRA identity lock, and Veo 3.1 or Wan 2.2 VACE for the final image-to-video step. Google Cloud's official Veo 3.1 prompting guide explicitly recommends the Nano Banana → Veo pipeline with first/last frame blocking.

## How practitioners build a scene bible

The most-copied structured approach — documented across PJ Ace's newsletter, Curious Refuge tutorials, and Secret Level Academy's February 2026 curriculum — is a JSON-or-spreadsheet scene bible passed to an LLM that emits per-shot image prompts. A minimal template that actually ships to production:

```json
{
  "location": {
    "tag": "1970s chrome diner, red vinyl booths, amber pendant lights, rain on windows, neon 'EATS' sign camera-left",
    "time_of_day": "2am",
    "lighting": "warm tungsten key camera-right, cool neon fill camera-left, soft rain GI",
    "palette": "teal-orange, Kodak Vision3 500T, fine grain"
  },
  "characters": {
    "MAYA": {
      "desc": "early 30s, black bob, red wool scarf, denim jacket",
      "refs": ["maya_front.png", "maya_3q.png", "maya_profile.png"]
    },
    "COWLEY": {
      "desc": "50s, grey stubble, rumpled trench",
      "refs": ["cowley_front.png", "cowley_3q.png"]
    }
  },
  "camera": {
    "stock": "35mm anamorphic",
    "lens": "40mm hero / 85mm CU",
    "movement": "locked tripod"
  },
  "screen_direction": {
    "MAYA": "facing screen-right",
    "COWLEY": "facing screen-left"
  },
  "shots": [
    {
      "id": "1A",
      "type": "WS",
      "prompt": "[LOC tag]. Maya booth-left, Cowley booth-right. 40mm wide master."
    },
    {
      "id": "1B",
      "type": "OTS-Maya",
      "prompt": "[LOC tag]. Over Maya's left shoulder onto Cowley; Maya scarf in fg; Cowley facing screen-left (180° respected)."
    },
    {
      "id": "1C",
      "type": "CU-Cowley",
      "prompt": "[LOC tag]. 85mm CU Cowley, eyes screen-left toward off-screen Maya."
    },
    {
      "id": "1D",
      "type": "Reverse-CU-Maya",
      "prompt": "[LOC tag]. 85mm CU Maya, eyes screen-right toward off-screen Cowley."
    }
  ]
}
```

The LLM instruction pattern: _"For each shot emit a Nano Banana Pro image prompt and a Veo 3.1 video prompt. Keep the `[LOC tag]` block verbatim in every prompt. Vary only camera, framing, and subject action."_ **The verbatim-location-block rule is the single most important prompting discipline** — small wording drift on the location description is the most common source of background inconsistency.

Does 180-degree and eyeline prompting actually work? **Partially and only with reference images.** Explicit `"facing screen-left"` / `"eyes looking screen-right"` tokens are respected roughly 70–80% of the time in Nano Banana Pro, FLUX.2, Kling 2.6, and Higgsfield Cinema Studio 3.5 when the prompt is paired with a master reference. Without a reference image, the model re-blocks the scene on every generation. The mitigation is ironclad: **always generate the wide master first, then derive every other angle from it**, with explicit screen-direction tokens and the location-tag block pinned.

## Studio-level approaches and named practitioner workflows

A handful of practitioners have published enough detail to reverse-engineer their pipelines:

**PJ Ace (Genre.ai)** runs a five-role pipeline — writer, director, cinematographer, animator, editor — and leans heavily on grid generation in Nano Banana Pro or Ideogram, then Kling 2.6 motion-control driving a reference performance video onto the AI character. His explicit take: _"going straight text-to-video feels janky"_ — everything must first pass through a locked image.

**Dave Clark and Henry Daubrez (Promise Studios / Google Flow)** are the most visible users of Flow's **Scenebuilder** and **Ingredients** features. Daubrez's method for _Electric Pink_ and _The Enchanted Door_: three reference images per shot (identity, wardrobe, location) plus frame conditioning — generate shot N's last frame clean, use it as shot N+1's first frame to preserve motion vectors and lighting. Clark's IndieWire interviews stress bit-depth fidelity so AI frames match the color space of live-action plates for Netflix/Amazon QC.

**Asteria (Bryn Mooser / Natasha Lyonne / Paul Trillo)** shipped its **Continuum Suite** in March 2026 with a persistent "Atlas" knowledge graph — a scene bible as a database, where script revisions automatically propagate to character, prop, and location assets. Their proprietary **Marey** model (from Moonvalley acquisition) is trained on licensed data.

**Eyeline Studios (Netflix, post-Scanline merger, Oct 2025)** integrates gen-AI with volumetric Light Dome capture; used on _The Eternaut_. Netflix's March 2026 acquisition of InterPositive (from ex-Stability's Joe Penna) will plug directly into the Eyeline stack.

**Secret Level (Jason Zada, Eric Shamlin)** launched Secret Level Academy in February 2026, with an entire module on "video continuity and consistent characters" structured as Foundations → Ideation → AI-native Pre-Production → Production → Post — the clearest public curriculum on the topic.

**Caleb Ward / Curious Refuge** champions a LoRA-based character bible — train a fal.ai Flux LoRA on 10+ varied images with a trigger word, disable face recovery on upscales — and their Veo 3.1 Labs review scored temporal consistency at 6.8/10, flagging reverse-angle drift as _the_ #1 remaining failure.

Community-level: the **"Character Block / Scene Block ledger"** pattern (Google Sheet with columns for shot ID, immutable character block, variable scene block, and seed) is ubiquitous on r/StableDiffusion. On r/comfyui the dominant hybrid workflow is **Wan 2.2 VACE + ControlNet depth** from a Blender blockout — considered the only robust open-source answer.

## Failure modes and their fixes

The field's collective bug list, with the field-tested mitigations:

- **Background drift on reverse angles**, the most common failure, stems from the model having no 3D memory of the location. Fix: generate the wide shot first, use its frame as a reference image for every subsequent angle; or go full Blender blockout + depth ControlNet.
- **Lighting mismatch between CU and MS** occurs because independent generations randomize key direction. Fix: lock Kelvin temperature and key-light direction tokens; grid-generate all angles in one image; reuse the seed across shots that share a lighting setup.
- **Geometry break** (a scarf migrates; a door moves) is stochastic diffusion noise. Fix: multi-reference image approach (three character angles plus one location), or use Higgsfield Elements / LTX Studio Elements / Flow Ingredients which persist the asset.
- **Identity drift mid-clip** — Veo and Kling often re-interpret faces during motion. Fix: character LoRA (Curious Refuge's method); CrePal's field notes show two clean refs outperform six (-60% drift); keep on-screen expressions subtle.
- **Broken 180-degree rule**: explicit screen-direction tokens plus a reference frame; motivated entry/exit at edits.
- **"AI look" undermining live-action realism**: film-emulation tokens ("Kodak Vision3 500T", "cinestill", "grain +1"); a texture pass in DaVinci; Topaz Gigapixel with face-recovery disabled.
- **Wardrobe hallucination** (logos and buttons drift): negative prompts like "no wardrobe changes, no added accessories" plus IP-Adapter stacking for the specific garment.

## Purpose-built scene platforms worth using now

Beyond raw models, four platforms have genuine productized scene-consistency features. **Higgsfield Cinema Studio 3.5** accepts up to 9 reference images as reusable "Elements" (characters + locations + props) tagged with `@mentions`, plus up to 6 shots in one 12-second generation and an AI director ("Mr. Higgs") that breaks scripts into shots — the best multi-shot UX shipping today. **LTX Studio** (Lightricks) has the same Elements system and pipes to Veo and Wan backends with a Retake feature for single-shot tweaks. **Google Flow** (Veo 3.1 front end) is the Clark/Daubrez-designed environment and the de-facto professional tool. **Cuebric** (Seyhan Lee) generates 4K/8K layered 2.5D plates segmented for parallax, exports to Unreal for virtual-production LED volumes, and is the current industry standard for VP backgrounds — less "multi-angle keyframe" than "persistent plate with parallax" but it solves an adjacent problem well.

## World models: the watch-list that will reshape this in 2026

The frontier technique most likely to replace today's patchwork is world models that generate a persistent 3D scene from which any angle can be rendered. **World Labs Marble** (Fei-Fei Li's startup) is already best-in-class: commercial since November 2025, API since January 2026, version 1.1 in April 2026. Generates a persistent 3D Gaussian splat from text, image, multi-image, panorama, or video input and exports .spz/.ply/mesh to Unreal, Blender, Maya, and After Effects — exactly the virtual-camera keyframe workflow, but driven by AI. The Pixomondo × World Labs case study is the reference production validation.

**Tencent HunyuanWorld 1.0 / 1.5 / Voyager** is the open-source equivalent. HunyuanWorld 1.0-Lite runs on a 4090 with under 17 GB VRAM and generates a 360° panorama plus a layered 3D mesh with disentangled foreground and background. Voyager (September 2025) adds RGBD video with 3D-consistent camera control. This is the best open alternative to Marble.

**Google Genie 3** went public on January 29, 2026 to AI Ultra subscribers in the US: 720p, 24 fps, ~1 minute of coherent memory, auto-regressive, producing real-time interactive walkthroughs. You _can_ extract multi-angle keyframes by moving and screen-grabbing — but the resolution is currently below the live-action bar. **Runway General World Models (GWM-Worlds, December 2025)** and **Odyssey Explorer** sit in the same bucket — promising but currently resolution-limited for photoreal production.

Multi-view diffusion papers (CAT3D, CAT4D, MVDream, Zero123++, SV3D, Wonder3D) remain mostly research-stage and object-centric, trained on Objaverse rather than room-scale environments. They produce hero-object turntables, not coherent interiors. Scene-level papers (DreamScene360, RealmDreamer, WonderWorld, LucidDreamer) have largely been absorbed into Marble and HunyuanWorld as commercial products. Direct paper-code usage is rarely worth it for production in April 2026.

**The frontier left unsolved**: photoreal, multi-minute, 4K-native, fully-3D-exportable world models with precise lens/camera metadata. Marble 1.1 is closest but still best for hero-set workflows, not rapid iteration across many locations.

## Recommended pipeline for the user's exact use case

For a live-action-style scene with multi-angle coverage in the same location, the optimal April 2026 pipeline is:

1. **Write the scene bible as JSON** with a pinned `[LOC tag]` block, character references, camera metadata, and screen-direction annotations. Use Claude or Gemini to expand the bible into per-shot prompts that preserve the LOC tag verbatim.
2. **Generate the hero wide shot** at 4K in Nano Banana Pro with full lighting, prop, and location description — this becomes the anchor.
3. **Generate character reference sheets** separately: simplified 3-panel layout (full-body front, full-body back, head close-up) on a solid neutral grey studio background.
4. **For each coverage shot (WS, MS, CU, OTS, reverse)** feed Nano Banana Pro three references: hero plate as `image_1` ("location"), character sheet as `image_2` ("character"), and optionally a lighting reference as `image_3`. The prompt specifies camera angle, shot size, eyeline direction, and states explicitly: _"same room, same time of day, same lighting as image_1."_
5. **Cross-verify tricky reverse angles** in FLUX.2 Pro — hex-code the dominant wall color if the wardrobe or trim is drifting.
6. **For hero shots where geometry absolutely must hold** (critical inserts, complex blocking), block the set in Blender, render depth + canny + normal passes, and run multi-ControlNet on FLUX.2 Dev in ComfyUI with the hero plate as IP-Adapter reference. Mickmumpitz's Blender-to-ComfyUI workflow is the reference implementation.
7. **When performer identity must lock tight** (real actor likeness), train a FLUX.2 LoRA on 20 photos and run it in ComfyUI stacked with IP-Adapter-Flux on the location plate.
8. **Feed final keyframes to Veo 3.1** (best prompt adherence, first/last frame control) or **Wan 2.2 VACE** (best open-source depth control). Use frame-chaining — shot N's last frame becomes shot N+1's first frame — to preserve motion vectors and lighting across cuts.

## Closing observations

The most important conceptual shift is that the keyframe is no longer a _plan_ for the shot — it is the shot, rendered backward from the video model's constraints. What once lived in pre-production storyboards now lives in a JSON scene bible plus a library of locked reference images, and the "director's" craft is increasingly about reference curation rather than prompt-writing. The tools that will win the next 12 months are the ones that persist 3D geometry (Marble, HunyuanWorld, possibly Genie 4) rather than the ones that generate prettier pixels, because geometry persistence is the bottleneck that still forces practitioners back to Blender. For a developer building tooling in this space, the clearest opportunity is _not_ another image model but a **scene-bible-to-multi-reference orchestrator** that manages LOC tags, character LoRAs, reference image versioning, seed locking, and per-shot prompt expansion as a single state machine — exactly the gap that Asteria's Continuum and Higgsfield's Elements are racing to fill and that no open-source tool has yet claimed.

# Spatially Consistent Multi-Shot Scene Generation with LLMs

## Executive Summary

The highest-confidence conclusion from filmmaking sources, image-model documentation, and controllable-generation research is that multi-shot scene generation works best when treated as a **continuity-constrained scene compilation problem**, not as a series of independent prompts. In classical continuity editing, the goal is to keep space, time, screen direction, and eyelines legible across cuts. In an LLM workflow, the equivalent is to freeze a **canonical scene model**—room geometry, wall-by-wall anchors, actor blocking, props, axis of action, and camera rules—and let the model vary only shot-specific deltas such as focal length, camera pose, framing, and action state.

The most useful working rule is simple: **what should stay spatially stable should not live only in prose memory**. It should live in structured fields. Official guidance for structured LLM outputs explicitly supports schema-constrained generation, and current official image-prompting guidance recommends maintainable labeled or JSON-like prompt formats, written in a stable order such as background/scene → subject → key details → constraints. That combination is especially well suited to shot planning, because it sharply reduces paraphrase drift between shots.

In practice, robustness rises in tiers. Repeating anchor phrases across prompts is helpful but brittle. Using an approved master frame plus image edits and masks is much stronger. Adding explicit structure controls—depth, segmentation, edge maps, pose, or guide renders—is stronger again. The most stable results come from a 3D proxy, camera-solved scene, or reconstructed scene representation such as SfM, NeRF, or 3D Gaussian Splatting, because those methods preserve geometry and allow controlled viewpoint changes rather than hoping the model will infer them from text alone.

Verification should be explicit and automated wherever possible. Current official image-eval guidance already treats **locality**, **preservation**, and **spatial control** as first-class criteria. For spatial continuity, that means checking not only whether a shot is attractive, but whether background regions stay unchanged when they should, whether depth ordering is preserved, whether screen direction is legal for the chosen axis, and whether geometric solves or re-projection remain within tolerance.

On the filmmaking side, the foundations here are the same ones taught in , , and , all of which explicitly center continuity, shot relations, editing, and camera technique.

## Continuity Principles as Hard Constraints

Continuity editing is a system for keeping narrative action spatially and temporally clear. The most relevant lesson for LLM shot generation is that the “rules” should be encoded as machine-readable constraints before rendering begins. Establishing shots orient the viewer to place and geography; continuity editing relies on matching screen direction, position, and temporal relations; eyeline matches create the illusion that characters inhabit a shared space; and the 180° rule preserves left-right consistency by keeping the camera on one side of the axis of action.

| Continuity principle                    | What it means in film language                                                                       | What the LLM should encode                                                                        | Evidence |
| --------------------------------------- | ---------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- | -------- |
| Set geography and establishing coverage | Orient the viewer to the room, location, and the relationships within it                             | `room_bounds`, `wall_anchors`, `master_shot_id`, `allowed_camera_arc`, `required_visible_anchors` |          |
| 180° rule and axis of action            | Keep the camera on one side of the axis so character positions and gazes do not reverse unexpectedly | `axis_points`, `axis_side`, `cross_axis_allowed`, `reset_shot_required`                           |          |
| Eyeline match                           | Make Reciprocal looking directions feel spatially connected                                          | `gaze_target_id`, `head_yaw`, `head_pitch`, `eye_line_height`, `shot_reverse_link`                |          |
| Screen direction                        | Preserve motion direction and left-right relations across cuts                                       | `world_motion_vector`, `camera_side`, derived `projected_motion_sign`                             |          |
| Match-on-action and match cuts          | Align movement, posture, and visual relationships across the cut                                     | `pose_start`, `pose_end`, `prop_state`, `hand_assignment`, `table_state`                          |          |
| Shot size and camera angle              | Change emphasis without changing the room’s identity                                                 | `shot_type`, `subject_coverage`, `camera_height`, `tilt`, `focal_length`, `distance`              |          |

A practical synthesis follows from those sources: **store the room in world coordinates, not frame coordinates**. “Window on the east wall” remains true across every shot. “Window on frame right” may change with camera position. That single design choice eliminates one of the most common continuity bugs in free-form prompting: silently confusing scene-left with screen-left.

The following scene map shows the kind of canonical layout that should be approved once and then reused across the whole sequence. It deliberately mirrors the same kind of set geography that continuity editing depends on, but in a form an LLM and image pipeline can both consume.

```mermaid
flowchart TB
    N["North wall<br/>3 red booths<br/>3 chrome pendant lights"]
    W["West wall<br/>stainless counter<br/>coffee machine<br/>jukebox"]
    E["East wall<br/>rain-streaked window<br/>blue neon OPEN sign"]
    S["South wall<br/>glass entrance<br/>pie case<br/>legal camera arc"]

    A["Maya<br/>west side of table<br/>faces east"]
    T["Center table"]
    B["Eli<br/>east side of table<br/>faces west"]

    N --- T
    W --- A
    A --- T
    T --- B
    B --- E
    T --- S
```

For intentional rule-breaking, the same sources imply a second principle: do **not** cross the line casually. If a line-cross is desired, treat it as a named event in the shot plan and insert a reset shot—neutral, re-establishing, or axis-reset coverage—rather than letting the renderer “discover” a new side of the room on its own.

## Encoding Scene Geometry, Camera, and Blocking

The most reliable scene representation has two layers: an **immutable scene bible** and a **shot delta**. The scene bible contains the persistent world model: room dimensions, wall identities, anchor objects, actor IDs, costumes, props, time of day, weather, and the axis of action. The shot delta contains only what changes for a single frame or cut: camera pose, focal length, shot type, actor pose, gaze target, and the specific anchors that must remain visible. This split is the textual analogue of continuity coverage: keep the set fixed, vary the camera and the moment.

For camera representation, it is useful to borrow directly from standard camera models. Official camera-calibration documentation distinguishes **intrinsics**—focal length, optical center, distortion—from **extrinsics**—rotation and translation relative to the world coordinate system. Camera-tracking documentation likewise stresses that focal length and distortion strength matter for accurate solves, and Blender’s tracking docs note that inaccurate focal length or distortion settings often show up as high tracking or re-projection error.

That leads to a practical recommendation: a shot card should not merely say “close-up” or “low-angle.” It should encode at least these fields:

| Field                       | Example                                             | Why it matters                                         | Evidence |
| --------------------------- | --------------------------------------------------- | ------------------------------------------------------ | -------- |
| World axes                  | `x=east, y=north, z=up`                             | Prevents left/right ambiguity between shots            |          |
| Room bounds                 | `8m x 5m x 3.2m`                                    | Makes anchor placement and camera distance testable    |          |
| Anchor objects              | `east_window_neon`, `west_counter`, `north_booth_2` | Gives the model immutable background landmarks         |          |
| Actor blocking              | `Maya=(3.2,2.5), faces east`                        | Makes eyelines and screen direction derivable          |          |
| Shot type                   | `MS`, `CU`, `OTS`, `WS`                             | Encodes intended subject coverage                      |          |
| Camera pose                 | `pos=(4.0,0.8,1.6), look_at=(4.0,2.5,1.5)`          | Locks viewpoint to the approved side of the axis       |          |
| Focal length and sensor/FOV | `50mm, full-frame`                                  | Controls perspective and subject coverage              |          |
| Camera height and angle     | `0.9m low-angle`, `2.8m high-angle`                 | Distinguishes angle from shot size                     |          |
| Lens distortion             | `rectilinear`, or `k1/k2`                           | Prevents geometry mismatch in wide or composited shots |          |
| Continuity deltas           | `prop_state`, `pose_start/end`, `gaze_target`       | Makes match cuts and shot-reverse coverage tractable   |          |

A useful operational rule is to **derive screen-side from camera pose instead of describing it directly**. If the world point of a chair, mug, or doorway is known, then after applying the camera transform, its projected horizontal sign gives screen-left or screen-right, while depth ordering determines whether it should sit in front of or behind the actor. This is exactly the kind of operation that standard camera models are designed to support.

The following schema is a practical baseline for an LLM-generated continuity pack. It is intentionally redundant in the background fields, because redundancy is cheap while spatial drift is expensive.

```yaml
scene_bible:
  set_id: diner_night_int_v1
  axes: { x: east, y: north, z: up }
  room_size_m: [8.0, 5.0, 3.2]
  axis_of_action:
    actor_a: Maya
    actor_b: Eli
    side_for_coverage: south
  wall_anchors:
    north:
      - red_vinyl_booths
      - chrome_pendant_lights
    east:
      - rain_streaked_window
      - blue_neon_open_sign
    south:
      - glass_entrance_door
      - pie_case
    west:
      - stainless_counter
      - coffee_machine
      - jukebox
  cast:
    Maya:
      position_m: [3.2, 2.5, 0.0]
      facing: east
      wardrobe: charcoal_coat
      prop: white_mug_right_hand
    Eli:
      position_m: [4.8, 2.5, 0.0]
      facing: west
      wardrobe: tan_jacket
      prop: notebook_on_table

shot_card:
  shot_id: sh04_ots_eli_to_maya
  continuity_from: sh03_cu_maya
  shot_type: OTS
  camera:
    position_m: [5.5, 0.9, 1.6]
    look_at_m: [3.3, 2.5, 1.5]
    focal_length_mm: 50
    angle: eye_level
    distortion: rectilinear
  visible_anchors:
    required: [west_counter, jukebox]
    optional: [north_booth_2]
  blocking:
    foreground_occluder: Eli_right_shoulder
    subject: Maya
    gaze_target: Eli
  continuity_state:
    mug_visible: true
    notebook_visible: false
    axis_side: south
```

## Prompt Chaining and Reusable Prompt Patterns

The strongest prompting pattern is **frozen context plus shot delta**. The LLM should first compile a scene bible, then a master shot, then per-shot cards, and only then emit renderer-facing prompts. Official structured-output guidance makes JSON schemas a natural fit for this, while current image-prompting guidance explicitly endorses stable labeled formats and short structured segments over clever, shifting prompt syntax.

A robust chain looks like this: narrative beat → scene bible → approved master shot → shot cards → renderer prompt plus guide assets → eval → local repair or replan. Importantly, current image APIs can accept images as inputs and support iterative, multi-turn editing, which makes them suitable not only for one-shot generation but also for continuity-preserving repair loops.

```mermaid
flowchart LR
    Story["Narrative beat"] --> Bible["LLM scene bible<br/>set map + cast + continuity rules"]
    Bible --> Master["Generate and approve master shot"]
    Master --> Cards["LLM shot cards<br/>camera + blocking + visible anchors"]
    Cards --> Guides["Reference pack<br/>master plate + depth/seg/structure"]
    Guides --> Render["Image generation / edit"]
    Render --> Eval["Continuity evaluation"]
    Eval -->|pass| Final["Approved shot"]
    Eval -->|local drift| Repair["Mask edit / inpaint"]
    Eval -->|geometry drift| Replan["Update camera / proxy / guide and rerender"]
    Repair --> Eval
    Replan --> Guides
```

The second major prompting pattern is **layered description**, ordered from least variable to most variable. A maintainable ordering is:

1. immutable set block
2. immutable cast/wardrobe/prop block
3. camera block
4. blocking and gaze block
5. visible background anchors
6. protected elements / negative continuity clauses
7. edit mode and acceptance criteria

That ordering aligns closely with official prompting advice to keep prompts skimmable, stable, and specific, and it also mirrors the logic of continuity coverage.

A reusable planner prompt should therefore ask the LLM to emit **three things at once**: a schema-valid shot card, a model-facing prompt, and a small set of acceptance tests. Acceptance tests are important because official image-eval guidance emphasizes that good workflows score preservation and spatial correctness, not merely beauty.

```text
LLM shot-compiler pattern

Task:
Compile a single shot from SCENE_BIBLE + PREVIOUS_SHOT + SHOT_DELTA.
Keep all SCENE_BIBLE fields immutable unless SHOT_DELTA explicitly overrides them.
Never rewrite wall identities or cardinal directions.
Derive screen-left / screen-right from camera pose.
If axis_side changes, emit continuity_warning unless reset_shot=true.

Output JSON:
{
  "shot_id": "",
  "axis_side": "",
  "camera": {...},
  "blocking": {...},
  "visible_anchors": [...],
  "protected_elements": [...],
  "render_mode": "generate|edit|inpaint|outpaint",
  "renderer_prompt": "",
  "acceptance_tests": [...]
}
```

A reusable renderer prompt should make the stable background impossible to “forget.” It should say what is fixed, what is visible, and what is not allowed to drift. That is especially important because official diffusion-control research exists precisely because text prompts alone are not enough for reliable structural control.

```text
Renderer prompt pattern

[SET_FIXED]
night interior diner, rectangular room 8m x 5m.
north wall: 3 red booths under chrome pendant lights.
east wall: rain-streaked window with blue neon OPEN sign.
south wall: glass entrance door and pie case.
west wall: stainless counter, coffee machine, jukebox.

[CAST_FIXED]
Maya west side of table facing east, charcoal coat, white mug in right hand.
Eli east side of table facing west, tan jacket, notebook on table.

[SHOT_DELTA]
shot type, focal length, camera position, height, angle, subject, pose, gaze.

[VISIBLE_ANCHORS]
List 2–4 background anchors that must remain readable in this shot.

[PROTECTION]
Do not move any wall assignment, prop ownership, wardrobe, or table position.
Do not mirror the set.
Preserve all unspecified background regions from the reference image.
```

## Background Continuity Across Shot Types and Angles

The central technical problem is that different shot sizes and viewing angles ask the model to preserve two things that are often in tension: **layout** and **variety**. Official docs and controllable-generation papers strongly suggest separating those concerns. Style references preserve look, palette, mood, and artistic treatment. Structure references preserve outlines and depth. Image-prompt adapters preserve local identity cues. Masks preserve protected regions. Taken together, those tools imply a practical stack: **style for look, structure for geometry, image prompts for anchor identity, masks for protection**.

The comparison below summarizes the most useful continuity strategies.

| Technique                                  | Required inputs                                             |    Complexity |                Robustness | Typical tooling pattern                                                    | Best use                                          | Evidence |
| ------------------------------------------ | ----------------------------------------------------------- | ------------: | ------------------------: | -------------------------------------------------------------------------- | ------------------------------------------------- | -------- |
| Immutable text scene bible                 | Stable scene description, shot list                         |           Low |              Low–moderate | LLM structured outputs + any image model                                   | Rough boards, ideation                            |          |
| Approved master frame plus edits and masks | Wide/master shot, masks, edit prompt                        |  Low–moderate |             Moderate–high | Image edit API, inpaint, outpaint, protected regions                       | Coverage from the same side of the axis           |          |
| Structure/depth/segmentation conditioning  | Rendered guides, depth map, edge map, pose, or segmentation |      Moderate |                      High | ControlNet / T2I-Adapter / structure reference / structure-control service | Big shot-size changes and angle variation         |          |
| Layered background/foreground generation   | Locked background plate, alpha or masks for characters      |      Moderate |      High for static sets | Transparent outputs + layered compositing                                  | Dialogue scenes in one stable location            |          |
| 3D greybox or proxy scene                  | Floor plan or rough 3D model, exact camera metadata         |          High |                 Very high | DCC/VFX tool renders guides, image model follows them                      | Strong parallax and repeated locations            |          |
| SfM / NeRF / 3D Gaussian Splatting         | Multi-view photos or footage, recoverable camera poses      |          High | Very high for backgrounds | COLMAP + radiance-field or Gaussian-splat renderer                         | Real recurring locations and novel views          |          |
| Dedicated multi-view diffusion prior       | Text prompt and/or single or multi-view reference           | Moderate–high |               Medium–high | Multi-view diffusion family                                                | Props, bounded environments, reference generation |          |

A particularly effective practical method is to generate a **clean background plate first**, without actors, then add actors as separate elements using transparency, masks, or local edits. This reduces the number of variables the model must solve simultaneously and makes continuity checks far easier, because the static set can be compared independently of pose or expression changes. Official image-generation docs and editing docs explicitly support image edits, image inputs, masks, and transparent backgrounds, which makes this approach operationally straightforward on current APIs.

For larger angle changes, prompt-only methods usually stop being trustworthy. At that point, a **3D proxy** becomes the most efficient bridge between film continuity and image generation. The proxy can be extremely simple: walls, windows, tables, counters, and actor stand-ins. Render depth, segmentation, or edge maps from the exact shot camera, then feed those renders into a structure-control pipeline. That gives the image model a legal shot geometry instead of asking it to invent one from adjectives.

The same logic scales up to reconstructed scenes. COLMAP recovers sparse scene structure and camera poses; NeRF synthesizes novel views from images with known poses; and 3D Gaussian Splatting begins from sparse calibrated points while enabling real-time rendering. For a location that appears repeatedly, that means you can move from “generate a similar background” to “render the same background from a controlled new camera.”

The following data-flow chart shows how the planner, spatial guides, and renderer should interact in a continuity-first pipeline.

```mermaid
flowchart LR
    Ref["Set photos / approved master / previous shot"] --> Recon["Scene proxy / depth / camera solve"]
    Recon --> Guides["Depth<br/>segmentation<br/>edge/structure<br/>camera metadata"]
    Style["Style reference"] --> Render["Image model"]
    Guides --> Render
    Shot["LLM shot JSON"] --> Render
    Render --> Layers["Background plate + foreground element + alpha"]
    Layers --> Comp["Composite / reprojection / grade"]
```

## Verification, Correction, and VFX Integration

A continuity pipeline should assume that even good generations will fail in ways that look plausible at first glance. The right verification target is therefore not “Does the frame look good?” but “Does the frame preserve the intended geometry, protected regions, and cut logic?” Official image-eval guidance explicitly frames evaluation in terms of instruction following, locality, preservation, and spatial control, which maps directly onto continuity checks.

| Check                                   | What it detects                                                 | Data needed                               | Recommended rule                                           | Evidence |
| --------------------------------------- | --------------------------------------------------------------- | ----------------------------------------- | ---------------------------------------------------------- | -------- |
| Schema and metadata validator           | Missing or illegal camera side, anchors, props, or gaze targets | Shot JSON only                            | Reject before render if required fields or invariants fail |          |
| Background-mask perceptual diff         | Static set drift after an edit or coverage shot                 | Background mask + reference frame         | Compare only protected/static regions, not the full image  |          |
| Semantic embedding diff on background   | Identity drift of the location despite small pixel changes      | Background crops                          | Pair a perceptual metric with a semantic metric            |          |
| Anchor segmentation consistency         | Missing or relocated key background objects                     | Segmentation masks or grounded detections | Track named anchors such as window, booths, counter        |          |
| Depth-order continuity                  | Wrong front/back relations, impossible occlusion                | Depth estimation on generated shot        | Check stable ordinal relations, not only absolute depth    |          |
| Camera solve / re-projection inspection | Geometry mismatch and lens inconsistency                        | Overlapping frames or guide renders       | Inspect reprojection-error spikes and solve error          |          |
| Human rubric at cut points              | Eyeline, emphasis, dramatic continuity                          | Approved frame pairs                      | Human review on master, reverses, and line-crosses         |          |

Correction should be **local before global**. If only a mug changes hands or a booth color drifts, use a masked edit that preserves the rest of the frame. If the room flips or the angle crosses the line, do not patch it with more prose. Regenerate with a stronger structure guide, corrected camera side, or proxy render. If the disagreement is about geography rather than texture, it is usually a planning error, not a sampling error.

At the API layer, current official tooling is already capable of supporting this split. supports schema-constrained LLM outputs plus image generations, image edits, image inputs, multi-turn editing, and transparent backgrounds; documents style references, structure references, masking, layered image operations, and 3D object compositing; and documents image generation, editing, structure-control services, and model behavior where prompt specificity materially affects output stability.

That makes a practical VFX bridge straightforward. Carry camera intrinsics and distortion alongside the shot card. Render depth and segmentation from the proxy or reconstructed scene. Generate either a background plate or foreground element. Composite in layers. If the project includes large camera moves through the same location, use re-projection or novel-view rendering from the solved or reconstructed scene instead of asking the image model to recreate the set from scratch for every shot.

## Trade-offs and Failure Modes

The cheapest method—prompt-only repetition of scene details—is often good enough for loose storyboards, but controllable-generation papers make clear why it breaks under pressure: text prompts alone do not provide the kind of accurate structural control needed for reliable geometry, layout, or subject positioning. In practice, that failure appears as wall swapping, object migration, left-right reversals, prop teleportation, or background simplification in close-ups.

Reference images, masks, and structure controls solve much of that, but they create a different trade-off: **the more closely you bind the shot to a reference structure, the less compositional freedom you retain**. That trade-off is visible by design in structure-reference tooling, which exposes an explicit strength parameter for resemblance, and in open image-model release notes that note stronger prompt specificity and different seeds can materially change output behavior.

3D proxies, camera solves, NeRF, and Gaussian Splatting offer the strongest background continuity, but the cost moves from prompting to asset preparation. NeRF requires images with known camera poses, Gaussian Splatting begins from sparse points produced during calibration, and reconstruction pipelines require enough view coverage to recover geometry in the first place. They are excellent when a location recurs; they are overkill for a one-off concept frame.

Dedicated multi-view diffusion methods improve geometric consistency, but the strongest published results are still concentrated around **bounded object or single-view 3D reconstruction settings** rather than full dramatic scenes with complex actor blocking, line-of-action logic, and repeated foreground-background interaction. That means they are best treated as geometry priors, view generators, or prop-consistency tools, not as standalone replacements for continuity planning. This last judgment is an inference from the scope of the cited papers, not a direct benchmark claim.

Finally, automated checks are necessary but not sufficient. A shot can pass perceptual similarity and still fail cinematically—for example, by holding approximate background layout while breaking the eyeline, emphasis, or narrative logic of the cut. A continuity system therefore needs both machine checks and human approval at the master shot, the reverses, and any major axis or angle change.

## Recommended Workflows, Checklists, and Prompt Examples

For **fast storyboards or pitch decks**, the best workflow is lightweight: build the scene bible, generate one approved master shot, compile the rest of the sequence as schema-valid shot cards, and create coverage with edits or strong repeated anchors rather than fresh zero-context prompts. This is fast and usually sufficient when the goal is scene legibility rather than final-pixel VFX reliability.

For **controlled concept sequences or previs**, add a coarse floor plan or greybox proxy and render guide images for each camera. Feed those guides into structure/depth conditioning, keep background protection masks, and run automated continuity checks at every accepted frame. This is usually the best cost-to-robustness point for multi-shot work in the same location.

For **VFX-grade repeated environments**, solve or reconstruct the set. Carry camera metadata, distortion, depth, segmentation, and alpha through the pipeline. Use the renderer or reconstruction to define the room and the image model to supply style-rich surfaces, atmosphere, or foreground variations. This is the most expensive setup, but also the most reliable for large viewpoint changes and recurring locations.

A reusable continuity checklist for any of those workflows is short:

1. Approve a master or establishing shot before generating coverage.
2. Freeze a scene bible with world coordinates and named anchors.
3. Emit shot cards as schema-validated structured outputs.
4. Include at least two immutable visible anchors per shot.
5. Protect unchanged regions with masks or edit-based workflows when continuity matters.
6. Derive screen direction from camera side and world layout, not prose memory.
7. Run background-preservation, depth-order, and solve/reprojection checks.
8. If you cross the axis, insert a reset shot intentionally.

The examples below are model-agnostic. They assume you keep the **fixed continuity block** verbatim and only change the shot delta. That pattern follows both continuity logic and official guidance for stable, structured prompt formatting. If your image system supports reference images, use the approved master frame as a structure or background reference and pass the fixed block unchanged to every shot.

```text
Fixed continuity block for all six prompts

night interior diner, rectangular room 8m x 5m, black-and-white checker floor.
north wall: three red vinyl booths under chrome pendant lights.
east wall: rain-streaked window with blue neon OPEN sign.
south wall: glass entrance door and lit pie case.
west wall: stainless counter, coffee machine, jukebox near northwest corner.
center table at room center.
Maya sits west side of table facing east, charcoal coat, white mug in right hand.
Eli sits east side of table facing west, tan jacket, notebook on table.
keep every wall assignment, prop placement, wardrobe item, and table position unchanged.
axis of action runs east-west through the table; camera stays on the south side.
```

```text
Wide shot example

35mm lens, eye-level camera 1.6m high, centered on the south side, wide master shot of the full table and both actors, show the north booths, east neon window, west counter, and a sliver of the south pie case, realistic diner night lighting, natural parallax only, no geography changes.
```

```text
Medium shot example

50mm lens, eye-level camera 1.6m high at south-center, medium two-shot from waist up, Maya frame left and Eli frame right, keep the north booths softly visible behind them and the blue neon from the east window as edge light, unchanged mug, notebook, wardrobe, and table layout.
```

```text
Close-up example

85mm lens, camera south-west at 1.55m high, close-up of Maya from shoulders up, Maya looks camera-right toward Eli, blurred hint of the east neon window and one chrome pendant light in the background, white mug enters lower frame, preserve exact room layout and blocking continuity.
```

```text
Over-the-shoulder example

50mm lens, camera south-east just behind Eli's right shoulder, over-the-shoulder shot on Maya, Eli's shoulder blurred in the foreground right, Maya sharp, west counter and jukebox behind Maya, do not move any wall features or props, same axis side as previous shots.
```

```text
Low-angle example

32mm lens, camera south-east at 0.9m high, low-angle medium close-up of Eli, Eli looks camera-left toward Maya, upper background shows chrome pendant lights and the top edge of the north booths, subtle perspective exaggeration but rectilinear lens, no fisheye distortion, same notebook and table continuity.
```

```text
High-angle example

28mm lens, camera above south-center at 2.8m high, high-angle medium-wide looking down on both actors and the center table, checker floor visible, east neon window remains on frame right, west counter remains on frame left, unchanged props, unchanged axis, preserve the same room geometry.
```

If these still drift, the correct escalation path is predictable: first strengthen the structure or mask guidance; then move to a proxy-rendered guide; then, for heavily reused locations or large viewpoint changes, move to a solved or reconstructed scene representation. That hierarchy is the clearest synthesis of the film-language sources, controllable-generation papers, and current official image-model tooling.
