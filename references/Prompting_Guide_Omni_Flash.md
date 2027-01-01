## Gemini Omni Flash prompt guide

This section contains tips, structural rules, and examples on how to prompt Gemini Omni Flash (`gemini-omni-1.2-flash`, `gemini-omni-1.2-flash`) effectively for cinematic single-shot generation.

### Distributed Style & Discrete Optics (Higgsfield / LTX Parity Architecture)

1. **Distributed Style Structure**:
   - Do **not** prepend generic, top-heavy style headers (`"4k photorealistic cinematic masterpiece..."`) at the opening of the prompt. Opening headers compete with `@tag` character and location references.
   - **TOP**: `SCENE CONTEXT` (with exact character inventory count), `ACTIVE REFERENCES` (`[CAST_FIXED]`, `@char`, `@loc`), `LOCATION MAP`, and `FIRST FRAME AND SPATIAL BLOCKING`.
   - **BODY**: Embed optical, physical, lighting, and acting styles inside the functional sections they govern (`FORMAT MODE`, `OPTICS`, `CAMERA`, `ACTION TIMING`, `PHYSICS`, `LIGHTING`, `AUDIO`, `CHARACTER ACTING & EYE LIFE`).
   - **SUFFIX STACK**: Place continuity locks (`[HELD PROP & SET CONTINUITY LOCK]`, `[POSTURE & STANCE PROTECTION]`) and technical format/grain/resolution constraints (`POSITIVE CONSTRAINTS`) at the end.
2. **Discrete Field-of-View (FOV) Optics in Degrees**:
   - Express optical framing using discrete Field-of-View degrees rather than raw focal length millimeters or camera brand names:
     - `107° FOV`: Architectural ultra-wide / Establishing master (14–16mm equiv)
     - `84° FOV`: Wide / Group blocking (20–24mm equiv)
     - `63° FOV`: Observational wide (28–35mm equiv)
     - `47° FOV`: Neutral human perspective / Standard medium or MCU framing (40–50mm equiv)
     - `29° FOV`: Portrait compression / Tight MCU or close-up (65–85mm equiv)
     - `18° FOV`: Natural close portrait / Identity-preserving close-up (100–135mm equiv)
     - `12° FOV` / `8° FOV`: Tele-detail / Prop insert / Macro / Extreme compression
3. **Physical Kinematics & Quantified Atmosphere**:
   - Express camera and subject speeds in **km/h** (`Static camera locked at 0 km/h`, `camera pans left at 4 km/h`, `actor walks at 2.5 km/h`) rather than vague adverbs like "slowly" or "fast".
   - Quantify volumetric haze or atmosphere in **percentage and distance** (`haze density 20% visible at 10 meters`).
4. **Observable Muscle Performance (Action vs. Mood)**:
   - Translate abstract emotional labels into observable physical muscle actions and ocular behavior:
     - ❌ _"He looks arrogant and defensive"_
     - ✅ _"Chin elevates 5 degrees, jaw sets firmly, nostrils flare slightly, eyes hold steady with sharp specular catch-lights"_
   - For close-ups (`CU`, `MCU`), always specify living eye catch-lights, micro-saccades, phased blinking, and epidermal skin realism. For wide/distant shots (`WS`, `MWS`, `2S`, or `>= 3.0m` from camera), omit macro facial pore/pupil terms to prevent split-screen close-up overlays and describe room-scale head orientation and posture instead.
5. **Expressive Emotional Dialogue & Brisk Conversational Pacing**:
   - **Immediate Speech Onset (`0.0s`)**: On speaking shots, start dialogue delivery immediately at `0.0s` (`[0.0–<end>s]`). Never insert a `[0.0–1.0s]` silent hold before speech begins.
   - **Brisk, Natural Conversational Tempo**: Instruct the speaker to deliver their line at a **brisk, natural real-time conversational speaking pace** (completing the sentence naturally without dragging or stretching syllables across the time window), then seal their lips cleanly for the post-speech reaction cushion (`[<end>–<duration>s]`).
   - **Explicit Emotional Inflection**: Always bind the shot's emotional tone (e.g., _arrogant, boastful_, _condescending, lecturing_, _apologetic, folksy_, _panicked, cornered_) directly into `ACTION TIMING`, `AUDIO`, and `CHARACTER ACTING & EYE LIFE` so the voice and facial muscles carry authentic dramatic prosody and pitch variation rather than a flat or monotone read.
   - **Single Quote Rule**: The verbatim spoken dialogue (`"..."`) must appear **exactly once** in the entire prompt—exclusively inside the `AUDIO` section. Never quote dialogue inside `ACTION TIMING`.
   - **Gemini TTS Inline Vocal & Pause Tags**: When quoted dialogue in `AUDIO` contains official Gemini TTS angle-bracket tags (`<short pause>`, `<long pause>`, `<sigh>`, `<breath>`, `<heavy breath>`, `<exhales>`, `<gasp>`, `<chuckle>`, `<laugh>`, `<cough>`, `<throat-clearing>`, `<whispers>`, `<tsk>`, etc.), preserve every tag verbatim inside the quoted line. Do not strip or rewrite them into prose, and do not confuse them with deprecated `<FIRST_FRAME>` / `<IMAGE_REF_N>` media-binding tags.
6. **Frame-1 Object & Set Permanence**:
   - When `Picture 1` (`styled_base.png`) is provided as the starting frame, strictly lock all background walls, artwork, furniture, trays, and tabletop surfaces to `Frame 1`. Only props explicitly present in `Frame 1` (`props_in_frame`) may be mentioned; never list or materialize off-camera room props or off-camera architectural features.

### Single scene

By default Omni Flash will try to create a video with a few different shots.
It'll attempt to craft an interesting narrative based on the prompt.

If you need the output video to contain a single scene, you must prompt for that:

- In a single unbroken scene
- In a single continuous shot
- No scene cuts

For example:

    Continuous, unbroken handheld shot of a fluffy tabby cat sitting on a sunny windowsill, looking out into a leafy garden. The cat's tail twitches slowly, and its ears rotate slightly toward ambient noises. Sunbeams illuminate dust motes in the air. Sound design: Gentle breeze, distant bird chirps. No dialogue.

### Removing unwanted elements

If the generated video contains things you don't want, include simple negative prompts to avoid them:

- No dialogue
- No embellishments
- No extra sound effects

### Prompts for editing

Simple prompts work best for video editing. Overly descriptive prompts can lead to unintended changes.

The following are more examples of simple editing prompts:

- Make this video anime
- Put a fashionable hat on this person
- Change the lighting to be more dramatic
- Change the text on the sign to say "Omni Flash"

When editing a specific aspect of the video, include `"Keep everything else the same"` to maintain visual consistency.

The following are some examples to show how to apply this technique:

- **Avoid:** `In the video of the man sitting on the sofa, please add a small
black cat that runs from the right side of the screen, jumps onto his lap,
and then he starts to stroke its head while looking down.`
  - **Simplify:** `Add a cat that jumps onto his lap, he begins to pet it.
Keep everything else the same.`
- **Avoid:** `Please remove the cell phone that the person is holding in
their hand and fill in the background so it looks like they are just holding
their hand empty.`
  - **Simplify:** `Make the phone invisible. Keep everything else the
same.`

### Prompting the audio

By default the model will try to generate an appropriate audio track for a
video. This might not always be what you want. You can use your prompt to
describe the type of audio you want.

If you do NOT want music (e.g. for cinematic scenes, dialogue, or silent video):

- No music. No soundtrack. No background score.
- Pure spoken voice only, no background music.
- Silence. No music or background sounds.

If you want specific audio or music:

- Include calm background music
- The video has a high energy techno beat
- The audio is a low tinny radio broadcast in the background, playing a song

### Timing events

You can prompt for things to happen at specific times in the video, there is no
precise syntax needed and you can use natural language. This is especially
useful in creating your own scene cuts, rhythm or rapid fire sequences.
See the following for examples:

- After 3 seconds, a woman enters the scene.
- At 5s the chorus starts in the background audio.
- Every 2s cut to a new frame.
- In a rapid fire sequence, every half a second (12 frames at 24fps) change the scene to a new location.

You can also use a timecode syntax:

    [0-3s] A person is walking
    [3-6s] They stop and turn around
    [6-10s] They start running

### Meta prompting

You can ask Gemini Omni Flash to pay attention to general qualities or
principles of video generation:

- Consider micro-detail, expression and timing to create a very rich, detailed but entirely natural scene.
- Be extremely detailed in your descriptions of characters and environments. Apply costume design principles to characters. Be very specific about the people, items and objects in the scene.
- Include plenty of appropriate detail in the background elements to make the scene feel realistic and natural.
- Make a rapid fire video that shows a different rare `[thing]` every 1s, upbeat music, include text to label the thing.

### Text in videos

You can prompt to include text in your video and Gemini Omni will render in a
way that is correct and readable. If there will be naturally occurring text in
your video, even in background elements, it can help to define what it should
say.

- One word on the screen at a time: "did, you, know, that, Omni, can, do, awesome, text?" Each word appears for 1s with a different animated style. No dialogue.
- There is a street sign that says: "This is an AI generation by Omni", there is a storefront that says: "All you need AI", there's a car with the number plate: "OMN111"

### Video editing (`photo + video → video`)

When editing an uploaded 3D previz or live-action reference video (`<= 10s`) alongside styled reference frame(s):

- Open with the explicit edit anchor: `"Edit this video. This is the same footage, not a new generation."`
- Explicitly separate reference roles: bind the uploaded video for **camera movement, blocking trajectories, and timing**, and bind the styled reference image(s) for **photorealistic identity, wardrobe, materials, and lighting**.
- Keep edit prompts focused and direct; when making a targeted change, end with `"Keep everything else the same."`

### Night & low-key exposure guardrail

- Avoid bare `"at night"` paired with `"correct exposure"` — models tend to brighten low-key scenes into flat flash-lit interiors.
- Instead, specify **motivated practical light sources** (warm tungsten table lamps, cool hallway spill, streetlight through blinds) and preserve deep shadow falloff on the unlit side.

### Beat-by-beat physical choreography

- For walking, turning, rising, or sitting transitions, decompose locomotion into observable biomechanical beats rather than single verbs:
  - Example: `"Left foot plants firmly, weight shifts forward through the hips, torso pivots smoothly open through a frontal angle, continuous stride settles cleanly into the final stance."`

### Silent & reaction shot performance restraint

- On solo character shots with **no dialogue**, add explicit restraint descriptors so Omni does not over-act or hallucinate phantom talking:
  - Example: `"Quiet, restrained stillness; lips softly closed, jaw relaxed, zero speech, zero mouthing. Subtext conveyed strictly through micro-gaze focus and breath."`

### Binding uploaded images and videos with natural language

Gemini Omni 1.2 Flash binds uploaded images and videos to their roles using **natural language** based on their order in `input` — do **not** use deprecated `<FIRST_FRAME>`, `<LAST_FRAME>`, `<IMAGE_REF_N>`, `<VIDEO_REF_N>`, or `[# Sources ...]` tags.

- **Starting frame (1 image)**: `"Use the provided image as the starting frame. The camera slowly pushes in as dust drifts through the lamp beam."`
- **Starting and ending keyframes (2 images, up to `10s`)**: `"Use the first image as the starting frame and the second image as the final frame anchor, smoothly tracking the subject across the room."`
- **Start, midpoint, and ending keyframes (3 images, up to `10s`)**: `"Use the first image as the starting frame, the second image as the midpoint keyframe, and the third image as the final frame anchor."`
- **Multiple reference images (up to 6)**: Refer to each asset clearly by order or visual content (e.g., `"Use only the second image's place, materials, color palette, and light; ignore its camera angle and composition."`).
- **Uploaded video + reference image(s) (video editing)**: Upload the source video first, followed by the styled reference image(s), and open with `"Edit this video. This is the same footage, not a new generation. Restyle every frame of the uploaded video using the characters, wardrobe, materials, and lighting from the reference image(s)."`
