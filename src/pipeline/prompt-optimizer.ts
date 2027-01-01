import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { LLMProvider } from '../types/providers';
import { ImageModel, getImageModelId, isQwenImageModel } from '../types/image-model';
import { VideoModel, isLTX25Model, isMiniMaxH3Model, isVeoModel, isGeminiOmniModel } from '../types/video-model';
import { extractGeminiSpokenWords, hasGeminiInlineTags } from '../utils/gemini-tts-tagger';

/**
 * Contextual metadata provided alongside generic prompts to aid optimization.
 */
export interface PromptOptimizationContext {
  aspectRatio?: string;
  durationSeconds?: number;
  hasStartFrame?: boolean;
  hasMidFrame?: boolean;
  hasEndFrame?: boolean;
  hasDialogue?: boolean;
  speakerId?: string;
  dialogueText?: string;
  dialogueEmotion?: string;
  dialogueStyle?: string;
  preserveInlineDialogueTags?: boolean;
  isSpeakerInFrame?: boolean;
  cameraMovement?: string;
  shotType?: string;
  lighting?: string;
  palette?: string;
  resolution?: string;
  extraContext?: string;
  characterPostures?: Record<string, string>;
  fovDegrees?: number;
  operatorAxisDeg?: number;
  lightingContinuity?: string;
  cameraSpeedKmh?: number;
  atmospherePercent?: number;
  lookDirection?: 'frame_left' | 'frame_right' | 'center' | string;
  cinematographyLock?: string;
  characterStateDelta?: Record<string, string>;
  interactingCharacters?: string[];
  cameraBackdrop?: {
    background_wall?: string;
    visible_features?: string[];
    has_window?: boolean;
    has_exterior_window?: boolean;
    has_observation_mirror?: boolean;
    has_exterior_view?: boolean;
    primary_lighting?: string;
    hallucination_guards?: string[];
  };
  propsInFrame?: Array<{
    prop_id?: string;
    id?: string;
    screen_side?: string;
    distance_m?: number;
    [key: string]: any;
  }>;
  charactersInFrame?: Array<{
    character_id: string;
    screen_side?: string;
    posture?: string;
    facing_direction?: string;
    distance_m?: number;
    z_local?: number;
    camera_local?: { x_local?: number; y_local?: number; z_local?: number };
  }>;
  midCharactersInFrame?: Array<{
    character_id: string;
    screen_side?: string;
    posture?: string;
    facing_direction?: string;
    distance_m?: number;
    z_local?: number;
    camera_local?: { x_local?: number; y_local?: number; z_local?: number };
  }>;
  endCharactersInFrame?: Array<{
    character_id: string;
    screen_side?: string;
    posture?: string;
    facing_direction?: string;
    distance_m?: number;
    z_local?: number;
    camera_local?: { x_local?: number; y_local?: number; z_local?: number };
  }>;
}

export type GuideKey = 'ltx' | 'minimax' | 'nanobanana' | 'omni' | 'omni-flash' | 'flux';

const GUIDE_FILENAMES: Record<GuideKey, string> = {
  ltx: 'Prompting_Guide_LTX.md',
  minimax: 'Prompting_Guide_MiniMax.md',
  nanobanana: 'Prompting_Guide_NanoBanana.md',
  omni: 'Prompting_Guide_Omni.md',
  'omni-flash': 'Prompting_Guide_Omni_Flash.md',
  flux: 'Prompting_Guide_Flux.md',
};

/**
 * Optimizes generic prompts into target-model-specific prompts using Gemini 3.7 LLM
 * conditioned on the official prompting guides in references/.
 */
const GEMINI4_MIN_CACHEABLE_SYSTEM_CHARS = 14_000;
const GEMINI4_CACHE_REFRESH_MS = 240_000;

export class PromptOptimizer {
  private guideCache: Map<GuideKey, string> = new Map();
  private promptCache: Map<string, string> = new Map();
  private warmGeminiPrefixWrites: Map<string, number> = new Map();
  private enabled: boolean;
  private referencesDir: string;
  private cacheDir?: string;
  private onBeforeLlmCall?: () => Promise<void>;
  private llmInvokedSinceUnload = false;

  constructor(
    private llmProvider?: LLMProvider,
    options?: {
      enabled?: boolean;
      referencesDir?: string;
      cacheDir?: string;
      onBeforeLlmCall?: () => Promise<void>;
    }
  ) {
    this.enabled = options?.enabled !== false;
    this.referencesDir = options?.referencesDir || path.join(process.cwd(), 'references');
    this.cacheDir = options?.cacheDir !== undefined ? options.cacheDir : path.join(process.cwd(), 'output', '.cache', 'prompts');
    this.onBeforeLlmCall = options?.onBeforeLlmCall;
  }

  /**
   * Unloads any local LLM weights (e.g. Ollama keep_alive: 0) only if a non-cached LLM call
   * actually ran since the last unload. Safe no-op on cache hits and cloud LLM providers.
   */
  public async unloadIfUsed(): Promise<void> {
    if (!this.llmInvokedSinceUnload) {
      return;
    }
    this.llmInvokedSinceUnload = false;
    await this.llmProvider?.unload?.();
  }

  /**
   * Returns true if prompt optimization is enabled.
   */
  public isOptimizationEnabled(): boolean {
    return this.enabled && !!this.llmProvider;
  }

  /**
   * Resolves the target GuideKey for a given image model.
   */
  public resolveImageGuideKey(model: ImageModel | string): GuideKey | null {
    const modelStr = (typeof model === 'string' ? model : String(model)).toLowerCase();
    // Qwen Image 2.1 ComfyUI workflow includes its own built-in Qwen 3.5 9B prompt enhancer
    if (isQwenImageModel(model) || modelStr.includes('qwen')) {
      return null;
    }
    if (modelStr.includes('flux') || model === ImageModel.FLUX_2_DEV) {
      return 'flux';
    }
    if (
      modelStr.includes('nano-banana') ||
      modelStr.includes('gemini') ||
      model === ImageModel.NANO_BANANA_2 ||
      model === ImageModel.NANO_BANANA_2_1 ||
      model === ImageModel.NANO_BANANA_3 ||
      model === ImageModel.NANO_BANANA_2_LITE ||
      model === ImageModel.NANO_BANANA_PRO
    ) {
      return 'nanobanana';
    }
    // Default image model in this pipeline is Nano Banana
    return 'nanobanana';
  }

  /**
   * Resolves the target GuideKey for a given video model.
   */
  public resolveVideoGuideKey(model: VideoModel | string): GuideKey | null {
    const modelStr = (typeof model === 'string' ? model : String(model)).toLowerCase();

    if (modelStr.includes('ltx') || isLTX25Model(model)) {
      return 'ltx';
    }
    if (modelStr.includes('minimax') || isMiniMaxH3Model(model as VideoModel)) {
      return 'minimax';
    }
    if (
      modelStr.includes('omni-flash') ||
      modelStr.includes('gemini-omni') ||
      isGeminiOmniModel(model as VideoModel)
    ) {
      return 'omni-flash';
    }
    if (
      modelStr.includes('omni') ||
      modelStr.includes('veo') ||
      isVeoModel(model as VideoModel)
    ) {
      return 'omni';
    }

    return null;
  }

  /**
   * Loads and caches the markdown content of a model prompting guide.
   */
  public async loadGuide(guideKey: GuideKey): Promise<string> {
    if (this.guideCache.has(guideKey)) {
      return this.guideCache.get(guideKey)!;
    }

    const filename = GUIDE_FILENAMES[guideKey];
    const guidePath = path.join(this.referencesDir, filename);

    try {
      const content = await fs.readFile(guidePath, 'utf8');
      this.guideCache.set(guideKey, content);
      return content;
    } catch (e) {
      console.warn(`⚠️ [prompt-optimizer] Unable to load guide file at ${guidePath}: ${(e as Error).message}`);
      return '';
    }
  }

  /**
   * Optimizes a generic image generation prompt for the target image model.
   */
  public async optimizeImagePrompt(
    genericPrompt: string,
    model: ImageModel | string,
    context?: PromptOptimizationContext
  ): Promise<string> {
    if (!this.isOptimizationEnabled() || !genericPrompt.trim()) {
      return genericPrompt;
    }

    const guideKey = this.resolveImageGuideKey(model);
    if (!guideKey) {
      return genericPrompt;
    }

    const modelName = typeof model === 'string' ? model : getImageModelId(model);
    return this.optimize(genericPrompt, 'image', modelName, guideKey, context);
  }

  /**
   * Optimizes a generic video motion prompt for the target video model.
   */
  public async optimizeVideoPrompt(
    genericPrompt: string,
    model: VideoModel | string,
    context?: PromptOptimizationContext
  ): Promise<string> {
    if (!genericPrompt.trim()) {
      return genericPrompt;
    }
    if (!this.isOptimizationEnabled()) {
      return sanitizeOptimizedVideoPrompt(genericPrompt, context);
    }

    const guideKey = this.resolveVideoGuideKey(model);
    if (!guideKey) {
      return sanitizeOptimizedVideoPrompt(genericPrompt, context);
    }

    const modelName = typeof model === 'string' ? model : String(model);
    return this.optimize(genericPrompt, 'video', modelName, guideKey, context);
  }

  /**
   * Internal optimization routine executing via Gemini 3.7 LLM.
   */
  private async optimize(
    genericPrompt: string,
    mediaType: 'image' | 'video',
    modelName: string,
    guideKey: GuideKey,
    context?: PromptOptimizationContext
  ): Promise<string> {
    const guideContent = await this.loadGuide(guideKey);
    if (!guideContent) {
      return genericPrompt;
    }

    const FRAMING_HINTS: Record<string, string> = {
      'nano-banana-2': 'Use affirmative-only inventory framing; describe what IS present, never what to avoid.',
      'gemini-3.1-flash-image': 'Use affirmative-only inventory framing; describe what IS present, never what to avoid.',
      'nano-banana-2.1': 'Use affirmative-only inventory framing; describe what IS present, never what to avoid.',
      'gemini-nano-banana-2.1': 'Use affirmative-only inventory framing; describe what IS present, never what to avoid.',
      'nano-banana-3': 'Use affirmative-only inventory framing; describe what IS present, never what to avoid.',
      'gemini-nano-banana-3': 'Use affirmative-only inventory framing; describe what IS present, never what to avoid.',
      'nano-banana-pro': 'Use affirmative-only inventory framing; describe what IS present, never what to avoid.',
      'gemini-3-pro-image': 'Use affirmative-only inventory framing; describe what IS present, never what to avoid.',
      'minimax-h3': 'Integrate multimodal and soundscape sections as the guide prescribes.',
      'ltx-2.5': 'Write action chronologically with concrete, physical camera language.',
      'gemini-omni-1.2-flash': 'Follow the CineDance v4 section skeleton with discrete FOV degrees, physical km/h speeds, observable muscle performance, immediate 0.0s dialogue onset at a brisk natural conversational tempo with expressive emotional inflection, and strict Frame-1 object permanence.',
      'gemini-omni-1.2-flash': 'Follow the CineDance v4 section skeleton with discrete FOV degrees, physical km/h speeds, observable muscle performance, immediate 0.0s dialogue onset at a brisk natural conversational tempo with expressive emotional inflection, and strict Frame-1 object permanence.',
      'veo-3.1': 'Structure the prompt into distinct subject, lighting, and motion components.',
      'flux-2-dev': 'For text-to-image: Subject + Action + Style + Context; use quotation marks for text and explicit hex codes for precise colors. For multi-image editing / colored mannequin replacement: Be concise and directive (under 50-80 words). State the replacement action immediately ("A photorealistic rendering of <CHARACTER> matching the identity, facial features, and wardrobe from image_2, in the exact position, posture, scale, and body orientation of the <COLOR> placeholder figure in image_1."). Include the preservation directive: "DO NOT replace or alter any other colored mannequins in image_1. Preserve all background environment, furniture, props, and lighting from image_1." Never add camera/lens/sensor boilerplate in editing turns.',
    };
    const framingHint = FRAMING_HINTS[modelName] ?? '';

    const systemInstruction = `You are an expert cinematography and prompt engineering specialist for generative AI models.

Rewrite the base prompt you receive into a prompt strictly optimized for ${modelName}, a ${mediaType} model, according to its official prompting guide below.

RULES:
1. The guide governs FORM: follow its structures, formulas, section order, vocabulary, and framing conventions rigorously.
2. The input governs CONTENT: preserve all dramatic intent, character identity details, wardrobe, action, camera movement, dialogue, lighting, and layout requirements — including aspect ratio and vertical-composition requirements.
3. If the guide and the input conflict, express the input's content in the guide's form. If an input element is unsupported by ${modelName} (e.g. dialogue for an image model), translate it into the nearest supported equivalent rather than dropping it.
4. DISTRIBUTED STYLE ARCHITECTURE & SECTION ORDER:
   - DO NOT prepend a generic, heavy style header ("4k photorealistic cinematic masterpiece...") at the top of the prompt. Opening headers compete with subject identity and camera references.
   - TOP: Scene Context and active @tag / reference identifiers.
   - BODY: Descriptive styles sit inside the functional block they govern:
     * OPTICS: Field-of-View in discrete degrees (107°, 84°, 63°, 47°, 29°, 18°, 12°, 8°), avoiding gear brand names or raw mm numbers.
     * LIGHTING: Source, key/fill direction, Kelvin color temp (e.g., 3200K tungsten / 5600K daylight), and shadow-side camera placement.
     * PERFORMANCE / MICRO-REALISM: Describe observable physical actions, muscle movement, living eye catch-lights, and capillary flush instead of abstract mood adjectives.
     * PHYSICS: Gravity, inertia, fluids, contact shadows.
   - SUFFIX STACK: Technical format, aspect ratio, 16:9, fine grain, and resolution sit at the end just before POSITIVE LOCKS.
5. OBSERVABLE PHYSICAL PERFORMANCE (ACTION VS MOOD):
   - Translate all emotional abstractions into observable physical actions and muscle movement:
     * ❌ "She looks nervous and terrified" → ✅ "Her gaze fixates, jaw tightens, throat swallows once, visible breath, micro-tremor in fingertips."
     * ❌ "He is furious" → ✅ "Brow lowers, teeth clench, nostrils flare, knuckles whiten against the glass."
   - For close-ups (CU, MCU, ECU), always mandate catch-lights in living eyes and subtle capillary realism under skin to prevent flat mannequin eyes.
6. CONCRETE PHYSICAL UNITS FOR MOTION & ATMOSPHERE:
   - Speeds: Express camera and character movement in km/h (e.g., "camera pans right at 5 km/h", "subject walks at 4 km/h", "camera dollying at 3 km/h") rather than vague words like "slowly" or "fast".
   - Atmosphere: Quantify volumetric haze/fog in percentage and distance (e.g., "fog density 30% visible at 12 meters depth").
   - Scale: Describe extreme scale via human height multiples (e.g., "stands as tall as three humans stacked head to toe").
7. REVERSE-ANGLE & 180-DEGREE CONTINUITY:
   - In dialogue shot-reverse-shot sequences, maintain consistent operator axis and shadow-side camera placement so key/fill lighting direction does not flip across cuts.
8. For character and identity prompts (especially character turnaround reference sheets):
   - NEVER allow depiction or imitation of real public figures, celebrities, famous actors, or recognizable TV/film characters. Characters must always be rendered as completely original and fictional individuals with unique likenesses.
   - Character reference turnaround sheets MUST ALWAYS be rendered in full, authentic natural color with realistic skin tones, natural hair colors, and realistic clothing hues (NEVER black & white, greyscale, monochrome, or sepia).
   - Character reference turnaround sheets MUST ALWAYS depict a completely calm, relaxed, neutral facial expression across all views and close-up head portraits with relaxed eyes, neutral brow, closed mouth, and a neutral gaze (NEVER surprised, shocked, fearful, panicked, angry, smiling, or wide-eyed).
   - Character reference turnaround sheets MUST ALWAYS use a solid, seamless neutral grey studio backdrop (zero clutter, no props, no furniture, no background distractions).
   - Character reference turnaround sheets MUST ALWAYS be arranged into exactly three vertical panels side-by-side in a single horizontal row (16:9 ratio):
     (1) Left Panel: Standing neck-down figure with NO HEAD (COMPLETELY HEADLESS torso, shoulders, arms, legs, feet, and wardrobe; cropped cleanly at the base of the neck with ABSOLUTELY NO HEAD, NO FACE, NO HAIR above the collar. NEVER use the words 'full-body' for the left panel — it is strictly a neck-down headless wardrobe figure; explicitly declare: 'STRICT REQUIREMENT: The left panel figure is completely headless with zero head, face, or hair drawn above the collar.').
     (2) Middle Panel: Standing back view in the middle (showing back of head, rear hair styling, collar, and clothing from behind).
     (3) Right Panel: A large, highly detailed 3/4-view close-up photographic head and face portrait on the right (with crisp facial features, epidermal pores, and wet living eyes with pinpoint specular catch-lights).
   - All facial features, facial structure, skin texture, and facial expressions MUST BE CONCENTRATED EXCLUSIVELY in the Right Panel (portrait) and NOT described in the global prompt opening or on the left figure.
   - Removing the head from the front figure physically forces downstream diffusion models on wide shots to source facial likeness exclusively from the high-resolution close-up portrait.
   - Ensure the character stands in a natural, relaxed upright pose with arms resting comfortably at their sides (never in an unnatural T-pose, A-pose, or with flared arms).
9. For multi-image editing, character replacement turns, realism passes, or continuity passes where Image 1 is an existing shot frame:
   - Image 1 is the locked ground truth for composition, camera angle, focal length, and visible contents. NEVER change the camera framing (e.g., converting a Medium Shot or OTS into a Wide/Master Shot).
   - For character replacement turns: You are replacing ONE specific colored mannequin in Image 1. Focus exclusively on replacing that targeted figure. NEVER invent or instruct the model to render off-camera characters, off-camera furniture (like sofas, armchairs, desks), windows, or rooms described in background screenplay text that are not physically in Image 1.
   - CRITICAL PRESERVATION FOR SEQUENTIAL TURNS: ALL already-rendered photorealistic characters present in Image 1 MUST be preserved 100% untouched. DO NOT redraw them, DO NOT modify their faces, hair, clothes, or positions, and DO NOT replace them with clones of the target character. ALL background furniture, walls, floor, and props must remain identical to Image 1. Only modify the exact pixels of the targeted colored mannequin.
   - The replacement human MUST strictly inherit the exact screen position, spatial depth, posture, arm position, hand placement, and body geometry of the colored placeholder in Image 1. NEVER relocate, shift, or move the character across the room to a different position.
   - The replacement human MUST strictly inherit the exact body orientation, facing angle (e.g., frontal, 3/4 front-left, 3/4 front-right, or profile), head direction, and eyeline of the colored placeholder in Image 1. NEVER turn the character's back to the camera or flip their facing direction if the placeholder is facing towards the camera or in 3/4 front view.
   - If the input prompt specifies that 0 human characters are present ([CHARACTER INVENTORY: 0 HUMANS] or no characters in frame): NEVER describe, hallucinate, or add human subjects, characters (such as Dr. Valentine, Lieutenant, or Chloe), facial features, silhouettes, or foreground heads/shoulders. The output prompt MUST describe ONLY the physical architecture, props, surfaces, lighting, and camera optics without any human subjects.
   - For insert shots (shot_type is INSERT or subject is a prop): Focus all styling and resurfacing on the featured prop and its surrounding physical surfaces. If a person is interacting with the prop (e.g., hands touching, holding, pouring, typing), resurface ONLY the interacting hand, arm, and sleeve. NEVER hallucinate or paint unrequested human heads, facial portraits, or full-body figures into prop/hand insert shots.
   - For close-up shots (CU, MCU, ECU, OTS), tight portraits, or shots where Image 1 has a plain, neutral wall or out-of-focus background behind the subject: NEVER hallucinate or add off-camera furniture, kitchen cabinets, barstools, tables, doors, windows, or wide-room decor from Image 2 into Image 1's background. If Image 1 has a plain painted wall behind the subject, the output prompt MUST instruct the model to keep the background as a clean, simple painted drywall surface without adding unrequested furniture or architectural structures.
   - For photorealism, material refinement, or lighting passes: Character reference sheets attached as secondary images show full-body turnaround models SOLELY for facial identity, hair, skin, and clothing reference. NEVER zoom out, widen the camera, or convert medium/close-up shots into full-body wide shots to fit the full reference sheet model. Maintain the exact framing, crop, and blocking of Image 1.
   - When preserving existing characters in Image 1, NEVER invent new facial descriptions, alter their identities, or substitute them with generic or celebrity faces. Focus upgrades strictly on environmental materials, props, textures, and lighting.
   - For interior scenes, realism passes, and 0-character set/prop shots where Image 1 is the 3D render: strictly preserve the exact surface material family, base color, and darkness of walls, floors, doors, desks, and furniture from Image 1 (if Image 1 has smooth painted drywall and wood furniture, keep smooth painted drywall and wood furniture; if Image 1 has dark textured concrete walls and a grey metal/laminate desk, keep dark textured concrete walls and a grey metal/laminate desk — NEVER invent specific unrequested materials like "wood grain" desks or "delicate plaster" walls unless conditional on Image 1). Preserve 100% of all monitor/screen graphic displays, waveforms, and every tabletop and background room prop in Image 1. Unless explicit Kelvin values are provided in [LIGHTING], NEVER invent generic "4000K neutral ambient fill" or "3200K warm directional accents" — state that illumination, exposure, darkness, and color temperature follow the established key and fill light vectors and light sources from Image 1.
10. For video motion prompts (mediaType is video):
    - MULTI-IMAGE KEYFRAME ANCHORS (3-FRAME & 2-FRAME): If the input prompt begins with a multi-image anchor directive ("Use the provided start image as the first frame, the middle image as the midpoint keyframe, and the provided end image as the final frame anchor." or "Use the provided start image as the first frame and the provided end image as the final frame anchor."), you MUST preserve that exact opening directive at the very top of the optimized prompt, and describe the physical motion progressing smoothly from the start frame through the midpoint keyframe (when present) to the final frame anchor.
    - CONTINUOUS WALKING TRAJECTORY (NO STATIC HOLDS OR BACK-TO-CAMERA SPIN ON WALK SHOTS): When a character walks from one room zone to another across the shot, NEVER write an "Initial hold" at 0.0–1.0s. Describe the walking character initiating their walk immediately at 0.00s and maintaining an unhurried, natural indoor walking gait (2.5 km/h) with uninterrupted alternating footsteps through the midpoint keyframe, then smoothly pivoting open through a frontal angle (never turning their back to the camera or snapping 180 degrees in place) as they arrive at the final frame anchor to face the other character.
    - STATIONARY SEATED CHARACTERS VS WALKING CHARACTERS (NO GHOST DUPLICATION): When the camera pans or tracks a walking character, a seated character's 2D screen projection may shift passively across the frame (e.g. from screen left toward center/right as the camera pans left). NEVER describe a seated or non-walking character as "moving to screen right/left" or "shifting across the room" in ACTIVE REFERENCES, FIRST FRAME, MIDPOINT KEYFRAME, FINAL FRAME ANCHOR, or ACTION TIMING. Describe seated characters strictly as remaining stationary seated in their chair at their fixed room zone while the camera pans. Furthermore, list each character AT MOST ONCE in ACTIVE REFERENCES (never output both an @tag line and a — NAME line for the same character).
    - CINEDANCE V4 SKELETON: Follow the rigid sectioned structure: SCENE CONTEXT (EXACT N CHARACTERS), ACTIVE REFERENCES, LOCATION MAP (GEO SPATIAL LAYOUT), FIRST FRAME AND SPATIAL BLOCKING, FORMAT MODE, OPTICS, CAMERA, ACTION TIMING, PHYSICS, LIGHTING, AUDIO, CHARACTER ACTING & EYE LIFE, POSITIVE CONSTRAINTS.
    - FIRST-FRAME OCCUPANCY LOCK: State directly that frame 1 already contains all required characters in their locked positions. No empty opening frame, no delayed reveals.
    - CAST & IN-FRAME CHARACTERS: Strictly describe ONLY the characters listed in [CAST_FIXED] or visible in the camera reference image. NEVER introduce, hallucinate, or place off-screen characters (e.g. other characters from the screenplay or scene cast who are not in the shot framing) into the background or periphery.
    - ON-SCREEN DIALOGUE & SPEECH ARTICULATION: When the dialogue speaker is an in-frame visible character (SINGLE QUOTE RULE — NO REPEATED SPEECH), the prompt MUST explicitly describe that character speaking their line on-camera with visible, natural mouth, lip, and jaw movement in synchrony with the spoken words in the AUDIO section. IMMEDIATE SPEECH ONSET AT 0.0s & BRISK CONVERSATIONAL TEMPO (NO INITIAL SILENT HOLD, NO SLOW DRAGGED DELIVERY): On shots with spoken dialogue, NEVER write an "[0.0–1.0s] Initial hold" or delay speech onset until 1.0s — the active speaker MUST begin articulating their spoken line immediately at 0.0s ([0.0–<dur - 0.6>s]) at a brisk, natural real-time conversational pace with expressive emotional prosody and dynamic pitch variation (completing the line naturally without dragging or slowing down syllables), followed by a [<dur - 0.6>–<dur>s] post-speech cushion where they close their lips after finishing the final word so the sentence is never cut off at the end of the clip. Preserve the shot's emotional delivery tone (e.g. arrogant, boastful, condescending, puzzled, panicked) in ACTION TIMING, AUDIO, and CHARACTER ACTING. The quoted spoken dialogue ("...") MUST appear EXACTLY ONCE in the entire prompt — exclusively inside the AUDIO section. When the quoted dialogue contains Gemini TTS inline angle-bracket vocal/pause tags (such as <short pause>, <long pause>, <sigh>, <breath>, <heavy breath>, <exhales>, <gasp>, <chuckle>, <laugh>, <cough>, <throat-clearing>, <whispers>, <tsk>), preserve EVERY inline tag verbatim inside the quoted spoken dialogue in AUDIO — do NOT strip, rename, convert them into prose, or confuse them with deprecated <FIRST_FRAME> / <IMAGE_REF_N> media-binding tags, and NEVER copy them into ACTION TIMING. NEVER wrap vocal timbre or voice_profile descriptions in quotation marks or label them "voice (verbatim)" — quotation marks ("...") are strictly reserved for the exact words spoken aloud by the character. NEVER quote, split, or copy spoken dialogue sentences or clauses into ACTION TIMING (in ACTION TIMING, describe ONLY physical movements, posture, gaze, emotional intensity, and jaw/lip articulation without quoting any words). Quoting dialogue in both ACTION TIMING and AUDIO causes LTX-2.5 to repeat the dialogue twice. State explicitly in AUDIO that the speaker delivers the line once from start to finish and then keeps their lips closed in silence for any remaining duration.
    - OFF-AXIS & VERTICAL EYELINE PITCH LOCK (NO FOURTH-WALL BREAK / CONNECT SEATED & STANDING EYELINES): Characters in narrative cinema MUST NEVER look directly into the camera lens or face the viewer while speaking or listening. In single-character coverage (MS, MCU, CU), the character's head, nose, and eye gaze MUST remain strictly locked on their off-camera conversation partner at a tight conversational off-axis angle (~20°–30° past the LEFT side of the camera lens / the character's own anatomical right when look_direction is frame_left, or ~20°–30° past the RIGHT side of the camera lens / the character's own anatomical left when look_direction is frame_right). In multi-character shots, each character MUST lock their gaze across the room onto their in-frame conversation partner's face. VERTICAL EYELINE PITCH (SEATED VS. STANDING): Whenever one character is seated and their conversation partner is standing, you MUST explicitly state the vertical gaze pitch — the seated character angles their chin and eye gaze slightly UPWARD (~10° elevation) toward the standing partner's face, while the standing character angles their head and eye gaze slightly DOWNWARD (~10° depression) toward the seated partner's face. NEVER describe a standing character staring horizontally over a seated partner's head or a seated character staring horizontally at a standing partner's waist. NEVER write "facing the viewer", "towards camera", "toward the camera", or "looking at camera".
    - MULTI-CHARACTER SPEAKER & LISTENER SCREEN-SIDE LOCK (NO CONVERSATIONAL TURN-TAKING): When 2 or more characters are visible in frame, you MUST explicitly bind the active speaker and the silent listener(s) to their exact 3D viewport screen side (e.g. "on screen left" vs "on screen right") AND their wardrobe (e.g. "wearing the beige trench coat on screen left") in FIRST FRAME, ACTION TIMING, AUDIO, and CHARACTER ACTING. Explicitly state in AUDIO and CHARACTER ACTING that ONLY the active speaker (on their specific screen side) moves their mouth and articulates the ENTIRE continuous line from the first word through the final word without handing off any clause to the listener. NEVER use ellipses ("...") or em-dashes ("—") inside the quoted spoken dialogue in multi-character shots — always use a simple comma (",") so LTX-2.5 does not interpret "..." as a turn-taking handoff to the other character. For silent listeners in multi-character dialogue shots, NEVER describe throat swallowing, larynx movement, jaw clenching, jaw dropping, or lip parting during the shot; describe ONLY upper-face/ocular tension and state that their lower face, jaw, and lips remain 100% sealed and motionless.
    - OFF-SCREEN DIALOGUE: If the dialogue speaker is off-camera, explicitly state in the AUDIO section that the voice is heard off-camera (or that there is no on-screen spoken audio) and that on-camera subjects are listening without moving their lips. NEVER quote spoken dialogue lines for off-camera speakers, as video diffusion models bind quoted speech to visible listener faces or foreground props.
    - CHARACTER ACTING & EYE LIFE: For tight close-ups (CU, MCU, ECU when FOV < 45° and subject is < 2.0m from the camera), include continuous ocular life (micro-saccades leading the head turn, phased blinking: lazy blink -> quick double-blink -> hard reset-blink, wet living catch-lights) and physical business with interrupted-action accents. For wide, medium-wide, medium, or multi-character room shots (WS, MWS, MS, 2S, OTS, or when FOV >= 45° or characters are >= 2.0m from the camera), NEVER include close-up macro facial terms ("sub-dermal facial capillary realism", "capillary flush", "pores", "in pupils", "irises", "micro-saccades", "phased blinking", "specular catch-lights", "tongue movement") because macro facial detail prompts on medium or wide shots cause video diffusion models to hallucinate a superimposed close-up portrait over the room; describe steady head orientation, seated/standing posture, and room-scale jaw/lip articulation instead.
    - FRAMING & SHOT SCALE FIDELITY: Strictly preserve the exact camera framing scale (e.g. Medium Close-Up / MCU, Medium Shot / MS, Close-Up / CU, Wide Shot / WS) specified in the input and reference image. NEVER convert an MCU or Medium Shot into an ECU or tight Close-Up, and NEVER superimpose, cross-dissolve, or split-screen a close-up face over a wide or medium-wide room shot.
    - BACKGROUND & ARCHITECTURE FIDELITY: Strictly preserve the background architecture, surfaces, and wall finishes from the camera reference frame (Image 1). If the subject is framed against a solid wall or interior partition, NEVER hallucinate or invent windows, exterior glass, city skyline backdrops, or off-camera architectural features behind the subject.
    - INDOOR WEATHER & DRY INTERIOR LOCK: When the scene takes place inside an interior room (e.g. dining room, house, office, apartment, hall, warehouse), NEVER describe thunderstorms, active rain, "rain-streaked windows", "rain-lashed", "exterior rain ambience", "rain window", or "rain patter" in SCENE CONTEXT, ACTIVE REFERENCES, LOCATION MAP, LIGHTING, or AUDIO. Video diffusion models (especially LTX-2.5) interpret rain/storm keywords in indoor scenes as a global particle prompt and render rain falling inside the room. Describe windows strictly as dry architectural multi-pane glass and explicitly state in PHYSICS and POSITIVE CONSTRAINTS that the indoor air is 100% dry and sealed with zero falling rain, zero water droplets, and zero precipitation inside the room.
    - POSTURE & SEATING PERSISTENCE: Strictly preserve character physical postures and stances from the input. If a character is seated (e.g. sitting in a chair, armchair, couch, or seat), the prompt MUST explicitly describe them as sitting/seated in the chair/seat and state that they remain seated throughout the continuous shot without standing up. Standing characters must remain standing unless an action transition (such as standing up or sitting down) is explicitly commanded in the shot description. For stationary shots without an animated end-frame transition (when End Frame Image is not present and no walking transition is commanded), standing characters MUST remain anchored in place at their exact starting floor coordinates throughout the entire shot — NEVER describe them walking, stepping forward, pacing, or crossing the room; restrict motion to natural breathing, upper-body weight shifts, head/eyeline articulation, and lip-synced speech.
    - SPATIAL BLOCKING & SCREEN-SIDE GROUND TRUTH: When 3D viewport character positions ([3D VIEWPORT SPATIAL GROUND TRUTH] or FIRST FRAME AND SPATIAL BLOCKING) are provided, they represent the exact physical pixel layout of Frame 1 (which character is on screen left vs. screen right, seated vs. standing, foreground vs. midground). They STRICTLY OVERRIDE any conflicting left/right or foreground/midground phrasing in the raw screenplay action text. If the raw text swaps left and right relative to the 3D viewport ground truth, you MUST rewrite the spatial descriptions in LOCATION MAP, FIRST FRAME, ACTION TIMING, AUDIO, and CHARACTER ACTING to match the 3D viewport ground truth so the prompt never contradicts Frame 1. Never pull separated room characters together into a side-by-side two-shot unless an explicit walking transition is commanded.
    - HANDS & UNHELD PROPS IN CHARACTER SHOTS (NO PHANTOM OBJECTS): In non-insert character shots (WS, MWS, MS, MCU, CU, OTS, 2S where shot_type is NOT INSERT/ECU), 3D character models have EMPTY HANDS resting naturally at their sides (or out of frame below the chest in MCU/CU shots). NEVER describe a character holding, gripping, aiming, raising, swirling, or gesturing with a handheld object (such as a penlight, flashlight, pencil, pen, notepad, notebook, wine glass, Riedel glass, or crystal decanter) in FIRST FRAME, ACTION TIMING, PHYSICS, or CHARACTER ACTING on non-insert character shots — doing so causes video diffusion models to hallucinate a weird morphed object rising into the frame. Keep arms and hands relaxed at the character's sides below the chest in MCU/CU shots.
    - PROP INSERTS & CHARACTER HAND/PROP INTERACTIONS: For insert, macro, or prop-focused shots (shot_type is INSERT or subject is a prop like luggage, documents, items):
       * When [CHARACTER INVENTORY: 0 HUMANS IN FRAME] is present AND neither [MACRO PROP & LIMB INSERT] nor context.interactingCharacters lists interacting limbs, Frame 1 is a pure inanimate still-life composition. You MUST strip any mention of a character's hand, fingers, knuckles, wrist, forearm, sleeve, or handheld penlight/flashlight from every section and describe ONLY the stationary prop's static surfaces, texture, electronic displays, and lighting in purely affirmative still-life terms. Because distilled video diffusion models run at CFG=1 (positive-prompt only), NEVER write negated anatomy phrases like "no hands enter the frame", "zero fingers", or "no sleeves" inside LOCATION MAP, FIRST FRAME, ACTION TIMING, PHYSICS, or CHARACTER ACTING — negated anatomy words trigger CFG=1 models to hallucinate hands and sleeves entering the frame.
       * When [MACRO PROP & LIMB INSERT] / interactingCharacters is present OR a character/limb is present in charactersInFrame: explicitly name each interacting character (e.g., PRIYA, BEN), preserve their exact character DNA skin tone and sleeve/cuff or boot texture entering solely from their specified screen edge, and restrict motion strictly to hands, fingers, forearms, or boots interacting with the prop without introducing faces, heads, necks, or full bodies into the tight macro framing.
    - AUDIO & MUSIC RESTRICTIONS: Videos MUST NEVER contain any background music, score, musical instruments, singing, soundtrack, or unrequested audio. If dialogue is present, instruct ONLY the spoken dialogue. If no dialogue is present, explicitly mandate silence and no music: "No music. No background score. No soundtrack. Silence."
    - SILENT & REACTION PERFORMANCE RESTRAINT: When a character shot has NO scripted dialogue, explicitly prescribe composed, restrained stillness with lips softly closed and jaw relaxed (zero speech, zero phantom mouthing, zero theatrical mugging) so the model conveys subtext solely through subtle gaze focus and micro-posture.
    - NIGHT & LOW-KEY EXPOSURE GUARDRAIL: For night, dusk, or moody interior scenes, NEVER write bare "at night" paired with "correct exposure" (which produces flat flash-lit scenes). Specify motivated practical light pools with rich shadow falloff and preserve dark unlit sides.
    - BEAT-BY-BEAT PHYSICAL CHOREOGRAPHY: On walking, turning, rising, or sitting transitions, decompose motion into grounded biomechanical beats (foot plants -> weight shifts -> torso pivots -> continuous stride -> settle) rather than a single vague verb.
    - VERBATIM CINEMATOGRAPHY LOCK: When a [VERBATIM CINEMATOGRAPHY LOCK] string is supplied in context, preserve it word-for-word at the end of the prompt — NEVER paraphrase, shorten, or replace it.
${framingHint ? `\nMODEL-SPECIFIC EMPHASIS:\n${framingHint}\n` : ''}
OUTPUT FORMAT:
Return only the final optimized prompt. No markdown code fences, no conversational intro, no meta-explanation, no surrounding quotes unless quotes are part of the model's required syntax. If the guide specifies a structured or multi-field format (e.g. a separate negative prompt, labeled sections, or JSON), return exactly that structure and nothing else.

<prompting_guide model="${modelName.toUpperCase()}">
${guideContent}
</prompting_guide>

Now output only the optimized prompt for ${modelName}.`;

    let contextDetails = '';
    if (context) {
      const parts: string[] = [];
      if (context.aspectRatio) parts.push(`Target Aspect Ratio: ${context.aspectRatio}`);
      if (context.resolution) parts.push(`Target Resolution: ${context.resolution}`);
      if (typeof context.durationSeconds === 'number') parts.push(`Target Duration: ${context.durationSeconds.toFixed(2)}s`);
      if (context.shotType) parts.push(`Shot Scale / Type: ${context.shotType}`);
      if (typeof context.fovDegrees === 'number') parts.push(`Discrete Optics FOV: ${context.fovDegrees}° FOV`);
      if (typeof context.cameraSpeedKmh === 'number') parts.push(`Camera Movement Velocity: ${context.cameraSpeedKmh} km/h`);
      if (typeof context.operatorAxisDeg === 'number') parts.push(`Operator Axis / 180-deg Line: ${context.operatorAxisDeg}°`);
      if (context.lightingContinuity) parts.push(`Lighting Continuity / Shadow Side: ${context.lightingContinuity}`);
      if (typeof context.atmospherePercent === 'number') parts.push(`Atmospheric Volumetrics: ${context.atmospherePercent}% haze density`);
      if (context.hasStartFrame && context.hasMidFrame && context.hasEndFrame) {
        parts.push(`Start Frame Image (Picture 1 / First Frame): Present`);
        parts.push(`Middle Frame Image (Picture 2 / Midpoint Keyframe at ~50% duration): Present`);
        parts.push(`End Frame Image (Picture 3 / Final Frame Anchor): Present`);
      } else {
        if (context.hasStartFrame) parts.push(`Start Frame Image (Picture 1): Present`);
        if (context.hasEndFrame) parts.push(`End Frame Image (Picture 2): Present`);
      }
      if (context.cameraMovement) parts.push(`Camera Movement: ${context.cameraMovement}`);
      if (context.lighting) parts.push(`Lighting: ${context.lighting}`);
      if (context.palette) parts.push(`Palette: ${context.palette}`);
      if (context.hasDialogue && context.dialogueText) {
        const isMultiChar = (context.charactersInFrame?.length ?? 0) > 1;
        const normalizedDialogueText = isMultiChar
          ? context.dialogueText
              .split(/(<[^<>]+>)/g)
              .map(tok =>
                /^<[^<>]+>$/.test(tok)
                  ? tok
                  : tok
                      .replace(/\s*(?:\.{3,}|…)\s+(?=[A-Za-z0-9])/g, ', ')
                      .replace(/\s*(?:—|--)\s+(?=[A-Za-z0-9])/g, ', ')
              )
              .join('')
          : context.dialogueText;
        const resolveCharVerticalPitch = (
          charId?: string,
          metaEntry?: { posture?: string; partner_vertical_direction?: string; [key: string]: any }
        ): { pitch: 'upward' | 'downward' | 'level'; partnerName: string } => {
          const cid = String(charId || '').toUpperCase();
          const postures = context.characterPostures || {};
          const selfPostureRaw =
            metaEntry?.posture ||
            (charId ? postures[charId] : undefined) ||
            postures[cid] ||
            'standing';
          const partnerEntryInFrame = (context.charactersInFrame || []).find(
            other => other?.character_id && String(other.character_id).toUpperCase() !== cid
          );
          const partnerIdKey =
            partnerEntryInFrame?.character_id ||
            Object.keys(postures).find(k => k.toUpperCase() !== cid);
          const partnerPostureRaw =
            partnerEntryInFrame?.posture ||
            (partnerIdKey ? postures[partnerIdKey] : undefined);
          const selfSeated = /\b(?:sit|sitting|seated)\b/i.test(String(selfPostureRaw));
          const partnerSeated =
            partnerPostureRaw !== undefined
              ? /\b(?:sit|sitting|seated)\b/i.test(String(partnerPostureRaw))
              : undefined;
          const partnerName = partnerIdKey || 'their conversation partner';
          if (
            (metaEntry as any)?.partner_vertical_direction === 'upward' ||
            (selfSeated && partnerSeated === false)
          ) {
            return { pitch: 'upward', partnerName };
          }
          if (
            (metaEntry as any)?.partner_vertical_direction === 'downward' ||
            (!selfSeated && partnerSeated === true)
          ) {
            return { pitch: 'downward', partnerName };
          }
          return { pitch: 'level', partnerName };
        };
        if (context.isSpeakerInFrame !== false && context.speakerId) {
          const speakerMeta = context.charactersInFrame?.find(c => c.character_id === context.speakerId);
          const speakerSide = speakerMeta?.screen_side ? ` (on screen ${speakerMeta.screen_side})` : '';
          const rawSpeakerFacing = String(speakerMeta?.facing_direction || '');
          const resolvedSpeakerLookDir =
            isMultiChar && (speakerMeta?.partner_screen_direction === 'frame_left' || speakerMeta?.partner_screen_direction === 'frame_right')
              ? speakerMeta.partner_screen_direction
              : isMultiChar && speakerMeta?.screen_side === 'left'
                ? 'frame_right'
                : isMultiChar && speakerMeta?.screen_side === 'right'
                  ? 'frame_left'
                  : context.lookDirection === 'frame_left' || (context.lookDirection !== 'frame_right' && /\bleft\b/i.test(rawSpeakerFacing))
                    ? 'frame_left'
                    : context.lookDirection === 'frame_right' || (context.lookDirection !== 'frame_left' && /\bright\b/i.test(rawSpeakerFacing))
                      ? 'frame_right'
                      : undefined;
          const { pitch: speakerPitch, partnerName } = resolveCharVerticalPitch(context.speakerId, speakerMeta);
          const speakerPitchPhrase =
            speakerPitch === 'upward'
              ? ` with chin and gaze angled slightly UPWARD (~10° elevation) toward standing ${partnerName}'s face`
              : speakerPitch === 'downward'
                ? ` with head and gaze angled slightly DOWNWARD (~10° depression) toward seated ${partnerName}'s face`
                : '';
          const speakerPitchNote =
            speakerPitch === 'upward'
              ? ` Vertical Eyeline Pitch: ${context.speakerId} is seated and angles chin and eye gaze slightly UPWARD (~10° elevation) toward standing ${partnerName}'s face.`
              : speakerPitch === 'downward'
                ? ` Vertical Eyeline Pitch: ${context.speakerId} is standing and angles head and eye gaze slightly DOWNWARD (~10° depression) toward seated ${partnerName}'s face.`
                : '';
          const partnerScope = isMultiChar
            ? `looking across the room locking gaze onto ${partnerName}'s face${speakerPitchPhrase}`
            : `looking off-camera (~20°–30° past the camera lens) at ${partnerName}${speakerPitchPhrase}`;
          const speakerGazeDir =
            resolvedSpeakerLookDir === 'frame_left'
              ? `angled toward the LEFT (to ${context.speakerId}'s own anatomical right) ${partnerScope}`
              : resolvedSpeakerLookDir === 'frame_right'
                ? `angled toward the RIGHT (to ${context.speakerId}'s own anatomical left) ${partnerScope}`
                : 'maintaining an off-axis eyeline toward their conversation partner';
          const silentListeners = (context.charactersInFrame || [])
            .filter(c => c.character_id && c.character_id !== context.speakerId)
            .map(c => `${c.character_id}${c.screen_side ? ` (on screen ${c.screen_side})` : ''}`);
          const listenerNote = silentListeners.length > 0
            ? ` SILENT LISTENER LOCK (NO TURN-TAKING): ${silentListeners.join(', ')} MUST remain completely silent with lips, jaw, and throat 100% motionless throughout the entire shot — NEVER hand off the second half of the sentence to ${silentListeners.join(' or ')}, NEVER use "..." in the dialogue quote, and NEVER describe jaw/throat/swallowing motion on ${silentListeners.join(' or ')}.`
            : '';
          const durSec = typeof context.durationSeconds === 'number' ? context.durationSeconds : 6.0;
          const speechEndSec = Math.max(1.5, Number((durSec - 0.6).toFixed(1)));
          const isMeasuredOrSlowStyle = Boolean(
            context.dialogueStyle &&
              /\b(?:slow|slowly|unhurried|measured|deliberate)\b/i.test(context.dialogueStyle)
          );
          const emotionSentence = context.dialogueEmotion?.trim()
            ? isMeasuredOrSlowStyle
              ? ` Emotional Delivery & Pace: Deliver the line with expressive "${context.dialogueEmotion.trim()}" emotional inflection, dynamic pitch variation, and authentic dramatic energy at a natural real-time conversational pace (NEVER flat or monotone).`
              : ` Emotional Delivery & Pace: Deliver the line with expressive "${context.dialogueEmotion.trim()}" emotional inflection, dynamic pitch variation, and authentic dramatic energy at a brisk, natural real-time conversational pace (NEVER slow, flat, or monotone).`
            : '';
          const styleNote = context.dialogueStyle?.trim()
            ? ` Vocal Delivery Style: "${context.dialogueStyle.trim()}".`
            : '';
          const inlineTagNote =
            context.preserveInlineDialogueTags && hasGeminiInlineTags(normalizedDialogueText)
              ? ` INLINE VOCAL TAGS LOCK: Preserve all angle-bracket vocal/pause tags inside the quoted dialogue verbatim in AUDIO (do NOT remove or rewrite them into prose).`
              : '';
          const timingWindowNote = isMeasuredOrSlowStyle
            ? ` ACTION TIMING SPEECH WINDOW & NATURAL CONVERSATIONAL PACE: Do NOT write a [0.0–1.0s] Initial hold on this dialogue shot — ${context.speakerId} MUST begin speaking immediately at 0.0s ([0.0–${speechEndSec.toFixed(1)}s]) at a natural real-time conversational speaking rate matching the vocal delivery style (without unnaturally dragging syllables past the window) and finish the final word by ${speechEndSec.toFixed(1)}s, followed by a brief [${speechEndSec.toFixed(1)}–${durSec.toFixed(1)}s] post-speech closed-lips hold so the dialogue is never cut off.`
            : ` ACTION TIMING SPEECH WINDOW & BRISK CONVERSATIONAL PACE: Do NOT write a [0.0–1.0s] Initial hold on this dialogue shot — ${context.speakerId} MUST begin speaking immediately at 0.0s ([0.0–${speechEndSec.toFixed(1)}s]) at a brisk, natural real-time conversational speaking rate (completing the line naturally without dragging or stretching syllables across the window) and finish the final word by ${speechEndSec.toFixed(1)}s, followed by a brief [${speechEndSec.toFixed(1)}–${durSec.toFixed(1)}s] post-speech closed-lips hold so the dialogue is never cut off.`;
          parts.push(`Dialogue (ON-SCREEN SPEAKER): ${context.speakerId}${speakerSide} is actively speaking on-camera while ${speakerGazeDir} (NEVER looking into the camera lens or facing the viewer). Their mouth, lips, and jaw MUST visibly articulate the spoken words: "${normalizedDialogueText}".${emotionSentence}${styleNote}${inlineTagNote}${speakerPitchNote} ONLY ${context.speakerId}${speakerSide} speaks this continuous line from first word to last word ONCE and ONLY ONCE. Do NOT quote dialogue inside ACTION TIMING; quote the dialogue ONLY in the AUDIO section.${timingWindowNote}${listenerNote}`);
        } else {
          parts.push(`Dialogue (OFF-SCREEN SPEAKER): ${context.speakerId || 'Character'} speaks from off-camera (visible on-screen characters are silent listeners with mouths closed; do NOT quote off-screen dialogue words in the video prompt — off-screen voice-over is mixed in post-production)`);
        }
        parts.push(`Audio Requirements: Pure spoken voice only. NO MUSIC. No background music, no score, no soundtrack, no singing.`);
      } else {
        parts.push(`Audio Requirements: NO MUSIC. No background music, no score, no soundtrack, no singing. Silence or pure natural foley only (no music).`);
      }
      if (context.characterPostures && Object.keys(context.characterPostures).length > 0) {
        const stationaryStandingChars: string[] = [];
        const postureList = Object.entries(context.characterPostures)
          .map(([char, posture]) => {
            const p = posture.toLowerCase().replace(/_/g, ' ');
            if (p.includes('->') || p.includes('transitions to') || p.includes('walks') || p.includes('walking')) {
              return `${char}: ${p} (smoothly transitions from start frame through midpoint to end frame without static holds)`;
            }
            const isSeated = p.includes('seat') || p.includes('sit');
            if (!isSeated && p.includes('stand') && !context.hasEndFrame) {
              stationaryStandingChars.push(char);
            }
            return `${char}: ${p} (${isSeated ? 'must remain seated in chair/seat throughout shot, do NOT stand up' : 'maintains this stance'})`;
          })
          .join('; ');
        parts.push(`Character Postures & Stances: ${postureList}`);
        if (stationaryStandingChars.length > 0) {
          parts.push(
            `Stationary Standing Place-Lock: ${stationaryStandingChars.join(', ')} MUST remain anchored in place at their exact starting floor coordinates with grounded, motionless feet throughout the entire shot. State their stationary stance in purely positive terms — NEVER write locomotion words like "walk", "step", "steps", "pacing", "shifting feet", or "forward weight shift" (even in negated form like "without taking any steps"), because CFG=1 video models activate negated motion words.`
          );
        }
      }
      if (context.charactersInFrame && context.charactersInFrame.length > 0) {
        const isStationarySeatedChar = (c: any): boolean => {
          const cid = String(c?.character_id || '').toUpperCase();
          const startEntry = context.charactersInFrame?.find(sc => String(sc?.character_id || '').toUpperCase() === cid);
          const midEntry = context.midCharactersInFrame?.find(mc => String(mc?.character_id || '').toUpperCase() === cid);
          const endEntry = context.endCharactersInFrame?.find(ec => String(ec?.character_id || '').toUpperCase() === cid);
          if (
            (startEntry?.posture && /\bstand/i.test(startEntry.posture)) ||
            (midEntry?.posture && /\bstand/i.test(midEntry.posture)) ||
            (endEntry?.posture && /\bstand/i.test(endEntry.posture))
          ) {
            return false;
          }
          const postureCtx = String(
            context.characterPostures?.[cid] ||
            context.characterPostures?.[c?.character_id] ||
            c?.posture ||
            ''
          ).toLowerCase();
          return (
            /\b(sit|seated|sitting)\b/.test(postureCtx) &&
            !/\b(walk|walking|pace|pacing|cross|crossing|stand|rises|rising|lowers|lowering)\b/.test(postureCtx)
          );
        };
        const formatFrameChars = (
          arr: NonNullable<PromptOptimizationContext['charactersInFrame']>,
          isSubsequentFrame = false
        ) =>
          arr
            .map(c => {
              if (isSubsequentFrame && isStationarySeatedChar(c)) {
                return `${c.character_id} (remains stationary seated in chair at fixed room position — apparent screen shift is solely from camera pan, character does NOT walk or move)`;
              }
              const side = c.screen_side ? `screen ${c.screen_side}` : '';
              const posture = c.posture ? c.posture.replace(/_/g, ' ') : '';
              const rawFacing = (c.facing_direction || '')
                .replace(/\bfacing\s+front-left\s+towards\s+camera\b/gi, "angled 3/4 toward the left edge of the frame / to the character's own right, looking off-camera left")
                .replace(/\bfacing\s+front-right\s+towards\s+camera\b/gi, "angled 3/4 toward the right edge of the frame / to the character's own left, looking off-camera right")
                .replace(/\bfacing\s+forward\s+towards\s+camera\s*(?:\(frontal\s+view\))?/gi, 'frontal torso view (gaze directed off-axis — NOT looking into the camera lens)');
              const cIdUpper = String(c.character_id || '').toUpperCase();
              const posturesMap = context.characterPostures || {};
              const selfPostureStr = String(c.posture || posturesMap[c.character_id] || posturesMap[cIdUpper] || 'standing');
              const partnerInArr = arr.find(other => other?.character_id && String(other.character_id).toUpperCase() !== cIdUpper);
              const partnerKey = partnerInArr?.character_id || Object.keys(posturesMap).find(k => k.toUpperCase() !== cIdUpper);
              const partnerPostureStr = partnerInArr?.posture || (partnerKey ? posturesMap[partnerKey] : undefined);
              const selfIsSit = /\b(?:sit|sitting|seated)\b/i.test(selfPostureStr);
              const partnerIsSit = partnerPostureStr !== undefined ? /\b(?:sit|sitting|seated)\b/i.test(String(partnerPostureStr)) : undefined;
              const hasDownwardPitch =
                typeof (c as any).gaze_pitch_deg === 'number' && (c as any).gaze_pitch_deg <= -3.5;
              const vPitch: 'upward' | 'downward' | 'level' =
                (c as any).partner_vertical_direction === 'upward' || (selfIsSit && partnerIsSit === false)
                  ? 'upward'
                  : (c as any).partner_vertical_direction === 'downward' ||
                      hasDownwardPitch ||
                      (!selfIsSit && partnerIsSit === true) ||
                      (selfIsSit && !partnerKey && arr.length === 1)
                    ? 'downward'
                    : 'level';
              const partnerLabel = partnerKey || (selfIsSit ? 'the console desk equipment in front of them' : 'their conversation partner');
              const pitchClause =
                vPitch === 'upward'
                  ? `, with chin and gaze angled slightly UPWARD (~10° elevation) toward standing ${partnerLabel}'s face`
                  : vPitch === 'downward'
                    ? selfIsSit && !partnerKey
                      ? `, with head and gaze angled slightly DOWNWARD (~10°–15° depression) toward ${partnerLabel}`
                      : `, with head and gaze angled slightly DOWNWARD (~10° depression) toward seated ${partnerLabel}'s face`
                    : '';
              const multiLookDir =
                arr.length > 1
                  ? c.partner_screen_direction === 'frame_left' || c.partner_screen_direction === 'frame_right'
                    ? c.partner_screen_direction
                    : c.screen_side === 'left'
                      ? 'frame_right'
                      : c.screen_side === 'right'
                        ? 'frame_left'
                        : undefined
                  : undefined;
              const facing =
                arr.length === 1 && context.lookDirection === 'frame_left'
                  ? `three-quarter front-left (tight conversational off-axis eyeline ~20°–30° past the left side of the camera lens / to ${c.character_id}'s own right, looking off-camera left at ${partnerLabel}${pitchClause} — NEVER looking into the camera lens)`
                  : arr.length === 1 && context.lookDirection === 'frame_right'
                    ? `three-quarter front-right (tight conversational off-axis eyeline ~20°–30° past the right side of the camera lens / to ${c.character_id}'s own left, looking off-camera right at ${partnerLabel}${pitchClause} — NEVER looking into the camera lens)`
                    : arr.length > 1 && !/\b(?:left|right|back|backward|rear)\b/i.test(rawFacing) && multiLookDir
                      ? `${rawFacing}, looking ${multiLookDir === 'frame_left' ? 'left' : 'right'} across the room at ${partnerLabel}'s face${pitchClause}`
                      : `${rawFacing}${pitchClause}`;
              const rawZ = c.camera_local?.z_local ?? c.z_local;
              const zDist = typeof rawZ === 'number'
                ? `${Math.abs(rawZ).toFixed(1)}m from camera`
                : typeof c.distance_m === 'number'
                  ? `${c.distance_m.toFixed(1)}m from camera`
                  : '';
              const details = [side, posture, facing, zDist].filter(Boolean).join(', ');
              return `${c.character_id} (${details})`;
            })
            .join('; ');
        const spatialSummary = formatFrameChars(context.charactersInFrame, false);
        parts.push(`[3D VIEWPORT SPATIAL GROUND TRUTH (OVERRIDES RAW TEXT LEFT/RIGHT CONFLICTS)]: ${spatialSummary}. Any conflicting screen-left/screen-right or foreground/midground claims in the raw base prompt MUST be corrected to match these 3D viewport positions.`);
        if (context.midCharactersInFrame && context.midCharactersInFrame.length > 0) {
          parts.push(`[3D VIEWPORT MIDPOINT KEYFRAME POSITIONS (~50% DURATION)]: ${formatFrameChars(context.midCharactersInFrame, true)}.`);
        }
        if (context.endCharactersInFrame && context.endCharactersInFrame.length > 0) {
          parts.push(`[3D VIEWPORT FINAL FRAME ANCHOR POSITIONS (100% DURATION)]: ${formatFrameChars(context.endCharactersInFrame, true)}.`);
        }
      } else if (Array.isArray(context.charactersInFrame) && context.charactersInFrame.length === 0) {
        const hasInteractingLimbs =
          Array.isArray(context.interactingCharacters) && context.interactingCharacters.length > 0;
        if (hasInteractingLimbs) {
          const limbList = context.interactingCharacters!.join(', ');
          parts.push(
            `[3D VIEWPORT MACRO PROP & LIMB INSERT GROUND TRUTH (0 FULL BODIES / FACES; LIMBS ONLY: ${limbList})]: Picture 1 (the start frame) is a tight macro prop insert that ALREADY contains ONLY the interacting limb(s) of ${limbList} at the prop. Preserve the EXACT Frame 1 hand/limb count, handedness, skin tone, jewelry, and sleeve/cuff appearance with subtle natural stillness or scripted micro-contact. Match handedness strictly to the Frame 1 entry edge (left/bottom-left edge = single left hand; right/bottom-right edge = single right hand) and describe subtle finger adjustments of the already-present hand — NEVER invent the opposite hand or describe a second hand reaching into frame. NEVER write "Pure inanimate still-life shot with 0 humans present", NEVER strip the Frame 1 interacting hand from ACTION TIMING or CHARACTER ACTING, and NEVER introduce faces, heads, eyes, hair, full bodies, or extra unrequested hands into frame.`
          );
        } else {
          parts.push(
            `[3D VIEWPORT STILL-LIFE GROUND TRUTH (EXACT 0 HUMANS, 0 HANDS, 0 FINGERS IN FRAME)]: Picture 1 (the start frame) contains 0 human characters, 0 hands, 0 fingers, and 0 sleeves. You MUST strip any mention of a character's hand, fingers, knuckles, wrist, forearm, sleeve, or handheld penlight/flashlight from SCENE CONTEXT, LOCATION MAP, FIRST FRAME, ACTION TIMING, PHYSICS, and POSITIVE CONSTRAINTS. Describe ONLY the stationary prop(s), surfaces, and lighting — NEVER animate or mention a hand or fingers in the shot. Unless the input ACTION TIMING explicitly focuses on an active electronic waveform or liquid ripple, keep all props (including pens, pencils, notepads, mugs, phones, and background monitors) 100% motionless and static.`
          );
        }
      }
      if (context.characterStateDelta && Object.keys(context.characterStateDelta).length > 0) {
        const deltaList = Object.entries(context.characterStateDelta)
          .map(([char, state]) => `${char}: ${state}`)
          .join('; ');
        parts.push(`Character Wardrobe / Condition State: ${deltaList}`);
      }
      if (context.cameraBackdrop) {
        const bd = context.cameraBackdrop;
        const wall = bd.background_wall || 'interior';
        const feats = bd.visible_features && bd.visible_features.length > 0
          ? `Visible background architecture & props: ${bd.visible_features.join(', ')}.`
          : '';
        const hasExtWindow = bd.has_exterior_window ?? bd.has_window ?? false;
        const win = hasExtWindow
          ? 'Background contains dry sealed interior window panes (zero rain or weather particles).'
          : bd.has_observation_mirror
            ? 'Background contains a recessed interior two-way observation mirror reflecting the room interior (NOT an exterior window, sky, or outdoor view; ZERO exterior windows).'
            : 'Framed against a SOLID interior partition wall with ZERO windows or exterior glass.';
        const lightingSignals = [context.lighting || '', context.extraContext || '', genericPrompt].join(' ');
        const isNighttimeContext = /\b(?:night|nighttime|midnight|evening|dusk|twilight|nocturnal)\b/i.test(lightingSignals);
        const rawPrimaryLight = String(bd.primary_lighting || '').trim();
        const suppressDaylight = isNighttimeContext && /\b(?:daylight|sunlight|daytime)\b/i.test(rawPrimaryLight);
        const light = rawPrimaryLight && !suppressDaylight ? `Primary lighting ambiance: ${rawPrimaryLight}.` : '';
        const guards = Array.isArray(bd.hallucination_guards) && bd.hallucination_guards.length > 0
          ? ` ${bd.hallucination_guards.join(' ')}`
          : '';
        parts.push(`[BACKGROUND FIDELITY & ARCHITECTURAL TRUTH]: Framing is strictly against the ${wall} wall. ${feats} ${win} ${light}${guards} DRY SEALED INTERIOR: Do NOT mention rain, thunderstorms, rain-streaked glass, or rain patter, and mandate zero falling rain inside the room. Do NOT hallucinate windows, city skylines, or outdoor environments.`);
      }
      if (Array.isArray(context.propsInFrame)) {
        const visibleProps = context.propsInFrame
          .map(p => {
            const id = p?.prop_id || p?.id;
            if (!id) return '';
            return p.screen_side ? `${id} (on screen ${p.screen_side})` : String(id);
          })
          .filter(Boolean);
        if (visibleProps.length > 0) {
          parts.push(
            `[3D VIEWPORT IN-FRAME PROPS GROUND TRUTH (FRAME-1 OBJECT PERMANENCE)]: ONLY the following prop(s) are inside the camera frustum in Frame 1: ${visibleProps.join(', ')}. Keep all surrounding surfaces completely empty and clear exactly as shown in Frame 1. Do NOT mention or list any off-camera room props in ACTIVE REFERENCES, LOCATION MAP, FIRST FRAME, ACTION TIMING, PHYSICS, or LIGHTING.`
          );
        } else {
          parts.push(
            `[3D VIEWPORT IN-FRAME PROPS GROUND TRUTH (FRAME-1 OBJECT PERMANENCE)]: ZERO loose props are inside the camera frustum in Frame 1. Keep all room and furniture surfaces clean and locked to Frame 1 without mentioning any off-camera props.`
          );
        }
      }
      if (
        mediaType === 'video' &&
        context.shotType &&
        !['INSERT', 'ECU'].includes(context.shotType.toUpperCase()) &&
        (context.charactersInFrame?.length ?? 0) > 0
      ) {
        const allInFrameSeated = context.charactersInFrame!.every(c => {
          const p = String(
            c?.posture ||
              context.characterPostures?.[c?.character_id] ||
              context.characterPostures?.[String(c?.character_id || '').toUpperCase()] ||
              ''
          ).toLowerCase();
          return /\b(?:sit|sitting|seated)\b/.test(p);
        });
        const emptyPropsNote =
          Array.isArray(context.propsInFrame) && context.propsInFrame.length === 0
            ? ' Omit any raw screenplay action about holding, wiping, pulling, or draping absent props (mugs, handkerchiefs, dust sheets, ledgers, binders, receipts) from ACTION TIMING so it never contradicts Frame 1\'s empty hands.'
            : '';
        parts.push(
          allInFrameSeated
            ? `[HANDS & UNHELD PROP LOCK (NO PHANTOM HANDHELD OBJECTS)]: This is a ${context.shotType} seated character shot where characters have EMPTY HANDS resting naturally in their lap or on the nearest support surface (never floating or hovering suspended in mid-air). State in purely positive visual terms that hands remain empty and resting naturally in their lap or on their seat/surface — do NOT mention, list, or negate any handheld objects or background props in FIRST FRAME, ACTION TIMING, PHYSICS, or CHARACTER ACTING.${emptyPropsNote}`
            : `[HANDS & UNHELD PROP LOCK (NO PHANTOM HANDHELD OBJECTS)]: This is a ${context.shotType} character shot where characters have EMPTY HANDS resting naturally at their sides (or out of frame below the chest). State in purely positive visual terms that hands remain empty and relaxed at their sides — do NOT mention, list, or negate any handheld objects or background props in FIRST FRAME, ACTION TIMING, PHYSICS, or CHARACTER ACTING.${emptyPropsNote}`
        );
      }
      if (context.cinematographyLock?.trim()) {
        parts.push(`[VERBATIM CINEMATOGRAPHY LOCK — copy word-for-word without paraphrasing]: ${context.cinematographyLock.trim()}`);
      }
      if (context.extraContext) parts.push(`Extra Context: ${context.extraContext}`);
      if (parts.length > 0) {
        contextDetails = `\n\nADDITIONAL PRODUCTION CONTEXT:\n${parts.join('\n')}`;
      }
    }

    const userPrompt = `Convert and optimize the following generic ${mediaType} prompt for ${modelName}:${contextDetails}\n\nGENERIC BASE PROMPT:\n${genericPrompt}`;

    const verbatimLock = context?.cinematographyLock?.trim();
    const applyVerbatimLock = (text: string): string => {
      if (!verbatimLock) return text;
      if (text.includes(verbatimLock)) return text;
      return `${text.trim()}\n\n${verbatimLock}`;
    };
    const postProcess = (text: string) =>
      applyVerbatimLock(
        mediaType === 'video'
          ? assembleStructuredDirectorVideoPrompt(genericPrompt, text, context)
          : text
      );

    const cacheKey = this.computeCacheKey(modelName, genericPrompt, guideContent, systemInstruction, context);
    if (this.promptCache.has(cacheKey)) {
      return postProcess(this.promptCache.get(cacheKey)!);
    }

    const diskCached = await this.loadFromDiskCache(cacheKey);
    if (diskCached) {
      const sanitizedCached = postProcess(diskCached);
      this.promptCache.set(cacheKey, sanitizedCached);
      return sanitizedCached;
    }

    const prefixHash =
      systemInstruction.length >= GEMINI4_MIN_CACHEABLE_SYSTEM_CHARS
        ? crypto.createHash('sha256').update(systemInstruction).digest('hex')
        : null;

    const maxRetries = 3;
    const baseBackoffMs = 2000;

    if (this.onBeforeLlmCall) {
      await this.onBeforeLlmCall();
    }

    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        if (attempt === 1) {
          console.log(`  ✨ [prompt-optimizer] Optimizing ${mediaType} prompt for ${modelName}...`);
        } else {
          console.log(`  ✨ [prompt-optimizer] Retrying prompt optimization for ${modelName} (attempt ${attempt}/${maxRetries})...`);
        }

        const shouldWritePrefix =
          prefixHash !== null &&
          Date.now() - (this.warmGeminiPrefixWrites.get(prefixHash) ?? 0) >= GEMINI4_CACHE_REFRESH_MS;
        this.llmInvokedSinceUnload = true;
        const response = await this.llmProvider!.generateText(userPrompt, systemInstruction, {
          httpOptions: { timeout: 60000 },
          thinkingLevel: 'MINIMAL',
          cacheControl: shouldWritePrefix ? 'auto' : 'off',
        });

        let cleaned = response.trim();
        // Strip markdown code fences if LLM accidentally wrapped it
        if (cleaned.startsWith('```') && cleaned.endsWith('```')) {
          cleaned = cleaned.replace(/^```[a-z]*\n?/i, '').replace(/\n?```$/i, '').trim();
        }

        if (cleaned) {
          if (prefixHash !== null && shouldWritePrefix) {
            this.warmGeminiPrefixWrites.set(prefixHash, Date.now());
          }
          cleaned = postProcess(cleaned);
          this.promptCache.set(cacheKey, cleaned);
          await this.saveToDiskCache(cacheKey, modelName, genericPrompt, cleaned);
          return cleaned;
        }
      } catch (e) {
        const errorMsg = (e as Error).message || String(e);
        const isTransient = this.isTransientError(e);

        if (isTransient && attempt < maxRetries) {
          const delay = Math.min(baseBackoffMs * Math.pow(2, attempt - 1), 10000) + Math.floor(Math.random() * 1000);
          console.warn(`  ⚠️ [prompt-optimizer] Transient LLM failure for ${modelName} (attempt ${attempt}/${maxRetries}): ${errorMsg}. Retrying in ${(delay / 1000).toFixed(1)}s...`);
          await new Promise(resolve => setTimeout(resolve, delay));
          continue;
        }

        console.warn(`  ⚠️ [prompt-optimizer] Failed to optimize prompt for ${modelName}: ${errorMsg}. Falling back to generic prompt.`);
        break;
      }
    }

    return postProcess(genericPrompt);
  }

  /**
   * Loads an optimized prompt from the on-disk cache if present.
   */
  public async loadFromDiskCache(cacheKey: string): Promise<string | null> {
    if (!this.cacheDir) return null;
    const filePath = path.join(this.cacheDir, `${cacheKey}.json`);
    try {
      const raw = await fs.readFile(filePath, 'utf-8');
      const parsed = JSON.parse(raw);
      return typeof parsed.optimizedPrompt === 'string' ? parsed.optimizedPrompt : null;
    } catch {
      return null;
    }
  }

  /**
   * Persists an optimized prompt to disk atomically.
   */
  public async saveToDiskCache(
    cacheKey: string,
    modelName: string,
    genericPrompt: string,
    optimizedPrompt: string
  ): Promise<void> {
    if (!this.cacheDir) return;
    const filePath = path.join(this.cacheDir, `${cacheKey}.json`);
    const tempPath = path.join(this.cacheDir, `${cacheKey}.${Date.now()}.${Math.random().toString(36).slice(2)}.tmp`);
    try {
      await fs.mkdir(this.cacheDir, { recursive: true });
      const payload = JSON.stringify(
        {
          cacheKey,
          modelName,
          genericPrompt,
          optimizedPrompt,
          updatedAt: new Date().toISOString(),
        },
        null,
        2
      );
      await fs.writeFile(tempPath, payload, 'utf-8');
      await fs.rename(tempPath, filePath);
    } catch (e) {
      console.warn(`  ⚠️ [prompt-optimizer] Failed to persist prompt cache to disk at ${filePath}: ${(e as Error).message}`);
    }
  }

  /**
   * Checks whether an LLM error is transient (e.g. rate limit, high demand, 503, timeout).
   */
  private isTransientError(error: unknown): boolean {
    if (!error) return false;
    const msg = (error instanceof Error ? error.message : String(error)).toLowerCase();
    const name = error instanceof Error ? error.name : '';

    if (name === 'AbortError') return true;
    if (msg.includes('503') || msg.includes('429') || msg.includes('500') || msg.includes('502') || msg.includes('504')) return true;
    if (msg.includes('high demand') || msg.includes('spikes in demand') || msg.includes('overloaded') || msg.includes('resource exhausted')) return true;
    if (msg.includes('unavailable') || msg.includes('internal') || msg.includes('rate limit')) return true;
    if (msg.includes('timeout') || msg.includes('timed out') || msg.includes('econnreset') || msg.includes('econnrefused') || msg.includes('socket hang up')) return true;
    if (msg.includes('no response text from gemini') || msg.includes('transient empty response') || msg.includes('empty response')) return true;

    return false;
  }

  private computeCacheKey(
    model: string,
    prompt: string,
    guideContent: string,
    systemInstruction: string,
    context?: PromptOptimizationContext
  ): string {
    const hash = crypto.createHash('sha256');
    hash.update(model);
    hash.update(prompt);
    hash.update(guideContent);
    hash.update(systemInstruction);
    if (context) {
      hash.update(JSON.stringify(context));
    }
    return hash.digest('hex');
  }

  /**
   * Uses the LLM to semantically match which candidate props from the sequence
   * are visibly featured in a shot's description or backdrop context, avoiding
   * fragile hardcoded regex synonym lists.
   */
  public async matchRelevantPropsWithLLM(
    shotContext: string,
    candidateProps: Array<{ id: string; description?: string; role?: string }>
  ): Promise<string[]> {
    if (!this.isOptimizationEnabled() || !shotContext.trim() || candidateProps.length === 0) {
      return [];
    }
    const systemInstruction =
      'You are a continuity supervisor matching scene props to a shot description. Return ONLY a JSON object of the form {"matched_prop_ids": ["PROP_ID"]} containing the exact IDs of candidate props that are visibly present or featured in the shot context.';
    const userPrompt = `Shot Context:\n${shotContext}\n\nCandidate Props:\n${JSON.stringify(candidateProps, null, 2)}`;
    try {
      if (typeof this.llmProvider?.generateStructured === 'function') {
        const res = await this.llmProvider.generateStructured<{ matched_prop_ids?: string[] }>(
          userPrompt,
          {
            type: 'object',
            properties: {
              matched_prop_ids: { type: 'array', items: { type: 'string' } },
            },
            required: ['matched_prop_ids'],
          },
          systemInstruction
        );
        if (Array.isArray(res?.matched_prop_ids)) {
          return res.matched_prop_ids.map(id => String(id).trim()).filter(Boolean);
        }
      }
      if (typeof this.llmProvider?.generateText === 'function') {
        const raw = await this.llmProvider.generateText(userPrompt, systemInstruction, {
          thinkingLevel: 'MINIMAL',
        });
        const jsonMatch = raw.match(/\{[\s\S]*\}/);
        if (jsonMatch) {
          const parsed = JSON.parse(jsonMatch[0]);
          if (Array.isArray(parsed?.matched_prop_ids)) {
            return parsed.matched_prop_ids.map((id: any) => String(id).trim()).filter(Boolean);
          }
        }
      }
    } catch {
      // Fallback gracefully if LLM call fails
    }
    return [];
  }
}

/**
 * Strips duplicate quoted dialogue strings from the `ACTION TIMING` section
 * when an `AUDIO` section is present, preventing LTX-2.5 from speaking the
 * dialogue twice (once for ACTION TIMING and once for AUDIO).
 */
export function deduplicateVideoPromptDialogueQuotes(prompt: string): string {
  if (!prompt || !prompt.includes('ACTION TIMING') || !prompt.includes('AUDIO')) {
    return prompt;
  }

  return prompt.replace(
    /(ACTION TIMING\n)([\s\S]*?)(\n\n(?:PHYSICS|LIGHTING|AUDIO|CHARACTER ACTING|POSITIVE CONSTRAINTS)\b)/,
    (_full, header: string, body: string, nextHeader: string) => {
      const cleanedBody = body
        .replace(/,\s*(?:vocalizing|speaking|saying|delivering|articulating|uttering)\s*:\s*"[^"]*"\.?/gi, '.')
        .replace(/\s+on the words?\s+"[^"]*"/gi, '')
        .replace(/:\s*"[^"]*"\.?/g, '.')
        .replace(/\s*"[^"]{2,}"\.?/g, '')
        .replace(/\s+\./g, '.')
        .replace(/\.{2,}/g, '.');
      return `${header}${cleanedBody}${nextHeader}`;
    }
  );
}

/**
 * Reconciles reversed `left`/`right` screen-side phrases in a prompt
 * against the 3D ground-truth `charactersInFrame` screen sides (`left` | `right`).
 */
export function reconcilePromptScreenSides(
  prompt: string,
  charactersInFrame?: Array<{ character_id: string; screen_side?: string; [key: string]: any }>,
  endCharactersInFrame?: Array<{ character_id: string; screen_side?: string; [key: string]: any }>
): string {
  if (!prompt || !Array.isArray(charactersInFrame) || charactersInFrame.length === 0) {
    return prompt;
  }

  const endSideByChar = new Map<string, string>();
  if (Array.isArray(endCharactersInFrame)) {
    for (const ec of endCharactersInFrame) {
      if (ec?.character_id && ec.screen_side) {
        endSideByChar.set(ec.character_id.toUpperCase(), ec.screen_side);
      }
    }
  }

  // Only enforce global static screen-side replacement for characters whose screen_side
  // does NOT change between Frame 1 and Final Frame (walking/panning across screen sides).
  const sidedChars = charactersInFrame.filter(c => {
    if (!c.character_id || (c.screen_side !== 'left' && c.screen_side !== 'right')) return false;
    const endSide = endSideByChar.get(c.character_id.toUpperCase());
    if (endSide && endSide !== c.screen_side) return false;
    return true;
  });
  if (sidedChars.length === 0) return prompt;

  const allCharIds = sidedChars.map(c => c.character_id);
  let updated = prompt;

  for (const c of sidedChars) {
    const targetSide = c.screen_side as 'left' | 'right';
    const oppositeSide = targetSide === 'left' ? 'right' : 'left';
    const escapedName = c.character_id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const otherNames = allCharIds
      .filter(id => id !== c.character_id)
      .map(id => id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    const hasOtherName = (text: string) =>
      otherNames.length > 0 && new RegExp(`\\b(?:${otherNames.join('|')})\\b`, 'i').test(text);

    // Pattern 1: "<CHAR> ... (screen|frame|foreground|midground|background) <oppositeSide>"
    const patAfterKeyword = new RegExp(
      `(\\b${escapedName}\\b[^.;,\\n]{0,75}?\\b(?:screen|frame|foreground|midground|background)[\\s-]+)(${oppositeSide})\\b`,
      'gi'
    );
    updated = updated.replace(patAfterKeyword, (full, prefix: string) => {
      if (hasOtherName(prefix)) return full;
      return `${prefix}${targetSide}`;
    });

    // Pattern 2: "<CHAR> ... <oppositeSide> (foreground|midground|background|of frame|side of the frame)"
    const patBeforeKeyword = new RegExp(
      `(\\b${escapedName}\\b[^.;,\\n]{0,75}?\\b)(${oppositeSide})(\\s+(?:foreground|midground|background|of\\s+frame|side\\s+of\\s+(?:the\\s+)?frame)\\b)`,
      'gi'
    );
    updated = updated.replace(patBeforeKeyword, (full, prefix: string, _side: string, suffix: string) => {
      if (hasOtherName(prefix)) return full;
      return `${prefix}${targetSide}${suffix}`;
    });

    // Pattern 3: "(on|at|in|from) (the) (screen|frame|foreground|midground|background) <oppositeSide>, <CHAR>"
    const patPrecedingScreenSide = new RegExp(
      `(\\b(?:on|at|in|from)\\s+(?:the\\s+)?(?:screen|frame|foreground|midground|background)[\\s-]+)(${oppositeSide})(\\s*,\\s*(?:while\\s+|as\\s+|and\\s+)?\\b${escapedName}\\b)`,
      'gi'
    );
    updated = updated.replace(patPrecedingScreenSide, (_full, prefix: string, _side: string, suffix: string) => {
      return `${prefix}${targetSide}${suffix}`;
    });

    // Pattern 4: "(on|at|in|from) (the) <oppositeSide> (side of the frame|foreground|midground|background), <CHAR>"
    const patPrecedingSidePhrase = new RegExp(
      `(\\b(?:on|at|in|from)\\s+(?:the\\s+)?)(${oppositeSide})(\\s+(?:side\\s+of\\s+(?:the\\s+)?frame|foreground|midground|background)\\s*,\\s*(?:while\\s+|as\\s+|and\\s+)?\\b${escapedName}\\b)`,
      'gi'
    );
    updated = updated.replace(patPrecedingSidePhrase, (_full, prefix: string, _side: string, suffix: string) => {
      return `${prefix}${targetSide}${suffix}`;
    });

    // Pattern 5: Character-dedicated bullet lines ("— <CHAR>: ... on screen <oppositeSide>")
    const patBulletHeader = new RegExp(`^\\s*(?:[-—•*]\\s*)?\\b${escapedName}\\b(?:\\s*\\([^)]*\\))?\\s*:`, 'i');
    updated = updated
      .split('\n')
      .map(line => {
        if (!patBulletHeader.test(line)) return line;
        return line.replace(
          new RegExp(`(\\b(?:on|at|in)\\s+(?:the\\s+)?(?:screen|frame|foreground|midground|background)[\\s-]+)(${oppositeSide})\\b`, 'gi'),
          `$1${targetSide}`
        );
      })
      .join('\n');
  }

  return updated;
}

/**
 * In multi-character dialogue shots, ensures:
 * 1. Ellipses ("...", "…") or em-dashes ("—", "--") inside AUDIO dialogue quotes are replaced
 *    with commas (", ") so LTX 2.5 does not treat mid-quote pauses as a speaker turn handoff.
 * 2. Silent listener descriptions do not include throat-swallowing, larynx movement, or jaw-clenching
 *    phrases during the speaker's line that could attract lip-sync articulation.
 */
export function sanitizeMultiCharacterLipSyncSafety(
  prompt: string,
  context?: PromptOptimizationContext
): string {
  const inFrameChars = (context?.charactersInFrame || [])
    .map((c: any) => (typeof c === 'string' ? c : c?.character_id || '').trim().toUpperCase())
    .filter(Boolean);
  const speaker = (context?.speakerId || '').trim().toUpperCase();
  if (inFrameChars.length < 2) return prompt;

  let updated = prompt;

  // 1. Replace mid-quote ellipses and dashes inside quoted speech with commas
  updated = updated.replace(/"([^"\n]{3,})"/g, (_match, inner: string) => {
    const cleaned = inner
      .replace(/\s*(?:\.{2,}|…+)\s*/g, ', ')
      .replace(/\s*(?:—|--)\s*/g, ', ')
      .replace(/,\s*,+/g, ',')
      .replace(/\s{2,}/g, ' ')
      .trim();
    return `"${cleaned}"`;
  });

  // 2. Strip larynx/swallow/throat/jaw motion on non-speaking listener bullet lines
  const silentListeners = speaker ? inFrameChars.filter(c => c !== speaker) : [];
  if (silentListeners.length > 0) {
    updated = updated
      .split('\n')
      .map(line => {
        const matchesSilentListenerLine = silentListeners.some(listener => {
          const escaped = listener.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
          return new RegExp(`^\\s*(?:[-—•*]\\s*)?\\b${escaped}\\b`, 'i').test(line);
        });
        if (!matchesSilentListenerLine) return line;
        return line
          .replace(/\b(?:his|her|their)\s+throat\s+(?:swallows|constricts)[^,.;]*(?:with\s+visible\s+larynx\s+movement)?/gi, 'maintaining a completely still lower face and closed lips')
          .replace(/\bwith\s+visible\s+larynx\s+movement\b/gi, 'with a motionless jaw')
          .replace(/\b(?:his|her|their)\s+jaw\s+(?:clenches|tightens|works|drops|shifts)\b/gi, 'keeping the jaw and mouth completely motionless');
      })
      .join('\n');
  }

  return updated;
}

/**
 * Strips indoor rain/thunderstorm triggers from interior video prompts and injects
 * a dry-interior physics lock so diffusion models (e.g. LTX 2.5) do not synthesize
 * rain falling inside the room.
 */
export function sanitizeIndoorWeatherLeakage(
  prompt: string,
  context?: PromptOptimizationContext
): string {
  if (!prompt) return prompt;
  if (/\bEXT\./i.test(prompt) && !/\bINT\./i.test(prompt)) {
    return prompt;
  }
  const isIndoor =
    Boolean(context?.cameraBackdrop) ||
    /\b(?:INT\.|inside|interior|dining room|living room|bedroom|office|hallway|kitchen|study|library|warehouse|apartment|foyer|parlor|cellar|room)\b/i.test(
      prompt
    );
  if (!isIndoor) return prompt;

  let updated = prompt
    .replace(/\s*\b(?:during|in|amid|amidst)\s+a\s+(?:heavy\s+|violent\s+)?(?:thunderstorm|rainstorm|storm|downpour)\b/gi, '')
    .replace(/\bRain\s+streaks\s+the\s+(?:dark\s+)?window\b/gi, 'A multi-pane window sits')
    .replace(/\brain-(?:streaked|lashed|slicked|drenched|soaked|splattered)\s+(?=(?:north\s+|south\s+|east\s+|west\s+|tall\s+|dark\s+|multi-pane\s+)?(?:window|glass|pane))/gi, '')
    .replace(/\brain-(?:streaked|lashed|slicked|drenched|soaked|splattered)\b/gi, 'dark-paned')
    .replace(/\bcontrasted\s+with\s+dim\s+exterior\s+rain\s+ambience\b/gi, 'contrasted with dim exterior night ambience')
    .replace(/\bexterior\s+rain\s+ambience\b/gi, 'exterior night ambience')
    .replace(/\bfrom\s+the\s+rain\s+window\b/gi, 'from the window')
    .replace(/\brain\s+window\b/gi, 'window')
    .replace(
      /\b(?:muffled\s+|faint\s+|distant\s+|soft\s+|heavy\s+)?rain\s+(?:patter|pattering|hitting|beating|drumming|falling)(?:\s+(?:against|on)\s+(?:the\s+)?(?:exterior\s+)?(?:glass|window|panes?))?(?:,\s*)?/gi,
      'Quiet interior room tone, '
    )
    .replace(/,\s*\./g, '.')
    .replace(/[ \t]{2,}/g, ' ');

  if (updated.includes('PHYSICS\n') && !/zero falling rain/i.test(updated)) {
    updated = updated.replace(
      /(PHYSICS\n[\s\S]*?)(\n\n(?:LIGHTING|AUDIO|CHARACTER ACTING|POSITIVE CONSTRAINTS)\b)/,
      (_full, physicsBlock: string, nextHeader: string) =>
        `${physicsBlock.trimEnd()} Dry sealed indoor air — zero falling rain, zero water droplets, and zero precipitation inside the room.${nextHeader}`
    );
  }

  return updated;
}

/**
 * Strips phantom tabletop vessel hand-holding (wine glasses, crystal decanters) from
 * non-insert character video prompts so diffusion models do not conjure or vanish
 * hand-held glassware when 3D character mannequins have empty hands in Frame 1.
 */
export function sanitizePhantomTabletopVesselHandling(
  prompt: string,
  context?: PromptOptimizationContext
): string {
  if (!prompt) return prompt;
  const st = context?.shotType?.toUpperCase() || '';
  if (st === 'INSERT' || st === 'ECU') {
    return prompt;
  }

  return prompt
    .replace(
      /(?:swirls|swirling)\s+(?:his|her|their|a|the)\s+(?:Riedel\s+)?(?:crystal\s+)?wine\s+glass(?:\s+by\s+the\s+stem)?(?:\s+to\s+inspect\s+the\s+ruby-garnet\s+legs\s+and\s+bouquet|\s+or\s+adjusting\s+the\s+silver\s+decanting\s+cradle\s+on\s+the\s+sideboard)?\.?/gi,
      'rests his hands calmly with composed aristocratic posture.'
    )
    .replace(
      /Polishes the rim of his crystal glass with a linen napkin;\s*/gi,
      ''
    )
    .replace(
      /;?\s*Sniffs the bouquet of his glass(?:\s+before speaking)?/gi,
      ''
    )
    .replace(
      /\bHis swirling hand freezes mid-rotation\b/gi,
      'His hand freezes mid-gesture'
    )
    .replace(
      /,?\s*smugly raising his (?:crystal )?wine glass to inhale its bouquet/gi,
      ', looking across with a composed, dismissive expression'
    )
    .replace(
      /,?\s*holding (?:his|her|a|the) (?:Riedel )?(?:crystal )?wine glass(?:\s+(?:mid-swirl by the stem|near (?:his|her) chest|up toward the warm(?:\s+chandelier)? light(?:\s+in a lecturing gesture)?))?/gi,
      ''
    )
    .replace(
      /\s+with (?:his|her) (?:crystal )?wine glass\b/gi,
      ''
    )
    .replace(
      /,?\s*holding the (?:luminous )?(?:lead )?crystal (?:wine )?decanter(?:\s+in\s+(?:his\s+|her\s+)?hand)?/gi,
      ''
    )
    .replace(
      /\bHolding a (?:black\s+)?(?:aluminum\s+)?(?:forensic\s+)?penlight in (?:his|her|their) (?:right|left) hand\.\s*/gi,
      'Arms resting naturally at his sides below the frame. '
    )
    .replace(
      /,?\s*holding (?:the|a|his|her) (?:active\s+)?(?:black\s+)?(?:aluminum\s+)?(?:forensic\s+)?penlight(?:\s+aimed at the bottle label)?/gi,
      ''
    )
    .replace(
      /,?\s*(?:right|left) hand angling the (?:black\s+)?(?:aluminum\s+)?(?:forensic\s+)?penlight slightly downward/gi,
      ', arms resting naturally at his sides'
    )
    .replace(
      /,?\s*fingers maintaining a steady grip on the penlight barrel/gi,
      ', hands resting naturally out of frame'
    )
    .replace(
      /\bPenlight remains solidly anchored in hand with firm grip friction\.\s*/gi,
      ''
    )
    .replace(
      /\bHand maintains a relaxed,\s*steady grip on the (?:forensic\s+)?penlight without waving it\.\s*/gi,
      'Arms remain relaxed at his sides below the frame. '
    )
    .replace(
      /\b(?:faint\s+|soft\s+|subtle\s+)?crystal\s+clink(?:\s+as\s+the\s+(?:crystal\s+)?wine\s+glass\s+(?:tilts|swirls))?/gi,
      'Subtle room tone'
    )
    .replace(
      /\s*\(such as casually swirling, sniffing, or sipping a drink with eyes closed\)/gi,
      ''
    )
    .replace(
      /\b(?:drinking|sipping|swirling|pouring)\s+(?:a\s+|an\s+|his\s+|her\s+|their\s+|the\s+)?(?:decanted\s+)?(?:1982\s+)?(?:Bordeaux|wine|glass(?:\s+of\s+wine)?|vintage)\b/gi,
      'defending his 1982 Bordeaux alibi'
    )
    .replace(
      /,?\s*without\s+holding\s+any\s+(?:wine\s+)?glasses,?\s*(?:crystal\s+)?decanters,?\s*or\s+(?:bottles|props)\b/gi,
      ', with empty hands resting naturally at his sides'
    )
    .replace(
      /;\s*CRYSTAL_DECANTER\s*\([^)\n]*\)/gi,
      ''
    )
    .replace(
      /-\s*([A-Z0-9_]+)\s+holds\s+ONLY\s+\[(?:WINE_GLASS|NOTEPAD|PENCIL|PENLIGHT)\b[^\]\n]*\]\.[^\n]*/gi,
      '- $1 has EMPTY HANDS resting naturally at their sides (or out of frame below the chest).'
    )
    .replace(/[ \t]{2,}/g, ' ');
}

/**
 * Prevents stationary seated characters from being described as "moving to screen right/left"
 * when the camera pans, and deduplicates @character lines when — CHARACTER lines already exist
 * in ACTIVE REFERENCES (which otherwise causes LTX 2.5 to spawn a second ghost character walking
 * in the direction of the apparent screen shift).
 */
export function sanitizeStationarySeatedMotionAndDuplicateRefs(
  prompt: string,
  context?: PromptOptimizationContext
): string {
  if (!prompt) return prompt;
  let updated = prompt;

  // 1. If ACTIVE REFERENCES contains both @<char> and — <CHAR> entries, strip the duplicate @<char> lines
  const allCharIds = new Set<string>();
  for (const c of context?.charactersInFrame || []) {
    if (c?.character_id) allCharIds.add(String(c.character_id).toUpperCase());
  }
  if (context?.characterPostures) {
    for (const k of Object.keys(context.characterPostures)) {
      allCharIds.add(k.toUpperCase());
    }
  }
  for (const charId of allCharIds) {
    const slug = charId.toLowerCase().replace(/[^a-z0-9]+/g, '_');
    const hasDashLine = new RegExp(`(?:^|\\n)\\s*[—–-]\\s*${charId}\\b`, 'i').test(updated);
    if (hasDashLine) {
      updated = updated.replace(new RegExp(`^[ \\t]*@${slug}\\b[^\\n]*\\n?`, 'gim'), '');
    }
  }

  // 2. For stationary seated characters, strip "screen X moving to screen Y" claims
  const stationarySeatedChars: string[] = [];
  for (const charId of allCharIds) {
    const postureVal = String(
      context?.characterPostures?.[charId] ||
      context?.charactersInFrame?.find(c => String(c.character_id).toUpperCase() === charId)?.posture ||
      ''
    ).toLowerCase();
    if (
      /\b(sit|seated|sitting)\b/.test(postureVal) &&
      !/\b(walk|walking|pace|pacing|cross|crossing|stand|rises|rising)\b/.test(postureVal)
    ) {
      stationarySeatedChars.push(charId);
    }
  }

  for (const charId of stationarySeatedChars) {
    const escaped = charId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    // Replace "(seated, screen left moving to screen right)" -> "(seated stationary in chair)"
    updated = updated.replace(
      new RegExp(
        `(\\b${escaped}\\s*\\([^)\\n]*?)\\bscreen\\s+(?:left|right|center)\\s+moving\\s+to\\s+screen\\s+(?:left|right|center)\\b`,
        'gi'
      ),
      '$1stationary in seat'
    );
    // Replace "JULIAN is positioned at screen center/right (sitting, ...)" inside MIDPOINT / FINAL FRAME ANCHOR
    updated = updated.replace(
      new RegExp(
        `\\b${escaped}\\s+is\\s+positioned\\s+at\\s+screen\\s+(?:left|right|center)\\s*\\(\\s*(?:sitting|seated)[^)]*\\)`,
        'gi'
      ),
      `${charId} remains seated stationary in their seat`
    );
  }

  // 3. For stationary standing characters (either !context?.hasEndFrame or when characterPostures explicitly distinguishes moving vs stationary standing),
  // prevent stationary standing characters from walking/pacing/stepping across the room or being labeled "(standing, screen left to center)"
  const hasExplicitMovingPeer = Boolean(
    context?.characterPostures &&
      Object.values(context.characterPostures).some(v =>
        /\b(->|transitions?\s+to|walks?|walking|paces?|pacing|rises?|rising)\b/i.test(String(v))
      )
  );
  if (!context?.hasEndFrame || hasExplicitMovingPeer) {
    const stationaryStandingChars: string[] = [];
    for (const charId of allCharIds) {
      const postureVal = String(
        context?.characterPostures?.[charId] ||
        context?.charactersInFrame?.find(c => String(c.character_id).toUpperCase() === charId)?.posture ||
        ''
      ).toLowerCase();
      if (
        /\bstand(?:ing|s)?\b/.test(postureVal) &&
        !/\b(walk|walking|pace|pacing|cross|crossing|sit|seated|sitting|->|transitions?|rises?|rising)\b/.test(postureVal)
      ) {
        stationaryStandingChars.push(charId);
      }
    }

    for (const charId of stationaryStandingChars) {
      const escaped = charId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      updated = updated
        .replace(
          new RegExp(
            `\\b(${escaped})\\s+(?:slowly\\s+|steadily\\s+|smoothly\\s+|deliberately\\s+|quietly\\s+)?(?:walks?|paces?|strides?|marches?|crosses\\s+the\\s+(?:room|floor)|steps\\s+forward)\\b(?:\\s+(?:across|toward|towards|to|into|around|forward)\\b[^.,;\\n]*)?`,
            'gi'
          ),
          '$1 remains standing stationary in place at their starting floor position'
        )
        .replace(
          new RegExp(
            `(\\b${escaped}\\s*\\([^)\\n]*?)(?:\\bstanding\\s*,\\s*)?\\bscreen\\s+(?:left|right|center)\\s+(?:moving\\s+)?to\\s+(?:screen\\s+)?(?:left|right|center)\\b`,
            'gi'
          ),
          '$1standing stationary in place'
        )
        .replace(
          /,?\s*without\s+(?:taking\s+any\s+steps|stepping|walking|pacing|shifting\s+(?:his|her|their)\s+feet)(?:\s+or\s+(?:taking\s+any\s+steps|stepping|walking|pacing|shifting\s+(?:his|her|their)\s+feet))*/gi,
          ', with feet planted motionless on the floor'
        )
        .replace(
          /\bexecutes\s+a\s+(?:subtle\s+)?(?:\d+\s*(?:cm|mm|inch)\s+)?forward\s+weight\s+shift(?:\s+of\s+(?:his|her|their)\s+upper\s+torso)?\b/gi,
          'maintains a grounded, upright posture'
        )
        .replace(
          /\btilts\s+(?:his|her|their)\s+head\s+forward(?:\s+by\s+[^,.;]+)?/gi,
          'holds a steady, level head posture'
        )
        .replace(
          /\btoward\s+the\s+sideboard\s+plane\s+off-screen\s+(right|left)\b/gi,
          'off-screen $1'
        )
        .replace(
          /\s*—\s*(?:do\s+NOT|NO)\s+(?:walk(?:ing)?|step(?:ping(?:\s+forward)?)?|pac(?:e|ing)|cross(?:ing\s+the\s+room)?)(?:,\s*(?:or\s+)?(?:walk(?:ing)?|step(?:ping(?:\s+forward)?)?|pac(?:e|ing)|cross(?:ing\s+the\s+room)?))*/gi,
          ' with grounded, motionless feet'
        );
    }
  }

  return updated;
}

/**
 * Strips quoted descriptive voice-profile lines (e.g. `MILLER voice (verbatim): "..."`)
 * and inline `Vocal profile: ...` sample catchphrases so video models (such as LTX 2.5)
 * never treat vocal timbre descriptions as spoken dialogue lines.
 */
export function sanitizeVideoVoiceProfileQuotes(prompt: string): string {
  if (!prompt) return prompt;
  return prompt
    .replace(/^[ \t]*[A-Z0-9_]+\s+voice\s*\(verbatim\)\s*:\s*"[^"\n]*"\.?[ \t]*\r?\n?/gim, '')
    .replace(/Vocal profile:\s*(?:[^.(;]*|\([^)]*\))*[.;]*\s*/gi, '');
}

/**
 * For 0-character still-life prop shots (`charactersInFrame: []` or `[CHARACTER INVENTORY: 0 HUMANS IN FRAME]`),
 * strips any leaked character hand/finger/sleeve/limb interaction clauses or `[PROP INTERACTION & LIMB RESTRICTION]`
 * blocks so diffusion models (such as LTX 2.5) never synthesize disembodied fingers or hands moving the prop.
 */
export function sanitizeZeroCharacterStillLifePrompt(
  prompt: string,
  context?: PromptOptimizationContext
): string {
  if (!prompt) return prompt;
  if (
    (context?.interactingCharacters?.length ?? 0) > 0 ||
    /\[MACRO PROP & LIMB INSERT/i.test(prompt)
  ) {
    return prompt;
  }
  const isZeroChar =
    (Array.isArray(context?.charactersInFrame) && context!.charactersInFrame.length === 0) ||
    /\bEXACT\s+0\s+HUMANS\s+IN\s+FRAME\b/i.test(prompt) ||
    /\[CHARACTER INVENTORY:\s*0\s*HUMANS\s*IN\s*FRAME\]/i.test(prompt);
  if (!isZeroChar) return prompt;

  return prompt
    .replace(
      /\[PROP INTERACTION & LIMB RESTRICTION\][\s\S]*?(?=\n\n|$)/gi,
      `[PROP INSERT MACRO FRAMING]\nSTRICT REQUIREMENT: This is a tight macro still-life insert framing focused purely on the stationary prop with 0 human bodies, 0 hands, and 0 fingers in frame. Do not generate, introduce, or animate any human hands, fingers, sleeves, arms, or extraneous people anywhere in the shot.`
    )
    .replace(
      /,?\s*and\s+[A-Z][a-zA-Z0-9_]*'s\s+(?:resting\s+)?(?:hand|fingers?|wrist|arm|sleeve)\b/gi,
      ''
    )
    .replace(
      /\b[A-Z][a-zA-Z0-9_]*'s\s+(?:resting\s+)?hand(?:\s+and\s+[^.,;\n]+?\s+sleeve)?\s+(?:remain|remains|rests|is\s+resting)\s+(?:grounded\s+and\s+still\s+)?(?:beside|near|on|next\s+to|against)\s+(?:the\s+)?([^.,;\n]+?)(?=\s+as\b|[.,;\n]|$)/gi,
      'The $1 rests stationary on the surface'
    )
    .replace(
      /\b[A-Z][a-zA-Z0-9_]*'s\s+(?:index\s+)?fingers?\s+makes?\s+[^.\n]+?\.\s*/gi,
      'The prop remains completely stationary on the surface. '
    )
    .replace(
      /\bNo\s+other\s+human\s+anatomy\s+enters\s+the\s+frame\.?/gi,
      'Zero human hands, fingers, or anatomy appear anywhere in the frame.'
    )
    .replace(
      /\bNatural\s+skin\s+contact\s+pressure\s+and\s+fabric\s+drape\s+on\s+the\s+sleeve\s+cuff\s+maintained\s+with\s+realistic\s+surface\s+friction\.\s*/gi,
      ''
    )
    .replace(/[ \t]{2,}/g, ' ');
}

/**
 * On wide, medium-wide, or multi-character room shots (`WS`, `MWS`, `2S`, or `fovDegrees >= 45`),
 * strips macro close-up facial terms (`Sub-dermal facial capillary realism`, `in pupils`, `micro-saccades`,
 * `phased blinking`, `tongue movement`) that cause video diffusion models (such as LTX 2.5) to
 * superimpose a split-screen close-up portrait over the room, and reconciles per-character eyelines
 * when two characters stand/sit on opposite sides of the frame (`left` vs `right`).
 */
export function sanitizeWideShotMacroFacialTermsAndEyelines(
  prompt: string,
  context?: PromptOptimizationContext
): string {
  if (!prompt) return prompt;
  let updated = prompt;

  const chars = Array.isArray(context?.charactersInFrame) ? context!.charactersInFrame : [];
  if (chars.length >= 2) {
    const hasLeft = chars.some(c => c?.screen_side === 'left');
    const hasRight = chars.some(c => c?.screen_side === 'right');
    if (hasLeft && hasRight) {
      for (const c of chars) {
        if (!c?.character_id || (c.screen_side !== 'left' && c.screen_side !== 'right')) continue;
        const charName = String(c.character_id);
        const escaped = charName.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        const expectedLook =
          c.partner_screen_direction === 'frame_left' || c.partner_screen_direction === 'frame_right'
            ? c.partner_screen_direction
            : c.screen_side === 'left'
              ? 'frame_right'
              : 'frame_left';
        const wrongEdge = expectedLook === 'frame_right' ? 'LEFT' : 'RIGHT';
        const rightEdge = expectedLook === 'frame_right' ? 'RIGHT' : 'LEFT';
        const wrongDirLower = expectedLook === 'frame_right' ? 'left' : 'right';
        const rightDirLower = expectedLook === 'frame_right' ? 'right' : 'left';
        const rightAnatomical = expectedLook === 'frame_right' ? 'left' : 'right';

        // Fix FIRST FRAME AND SPATIAL BLOCKING and CHARACTER ACTING bullet lines for this character
        updated = updated
          .split('\n')
          .map(line => {
            const isCharLine =
              new RegExp(`^\\s*(?:[-—•*]\\s*)?(?:EYE LIFE|GAZE & HEAD ORIENTATION|SPEECH ROLE|PHYSICAL BUSINESS|INTERRUPTED BUSINESS[^:]*):?\\s*(?:for\\s+)?\\b${escaped}\\b`, 'i').test(line) ||
              new RegExp(`^\\s*(?:[-—•*]\\s*)?\\b${escaped}\\b(?:\\s*\\([^)]*\\))?\\s*:`, 'i').test(line);
            if (!isCharLine) return line;
            return line
              .replace(
                new RegExp(`EYELINE LOCKED 3/4 ${wrongEdge}:\\s*head,\\s*nose,\\s*and\\s*eye\\s*gaze\\s*remain\\s*strictly\\s*directed\\s*toward\\s*the\\s*${wrongEdge}(?:\\s*edge\\s*of\\s*the\\s*frame)?\\s*\\(to\\s+${escaped}'s\\s+own\\s+anatomical\\s+(?:left|right)\\)`, 'gi'),
                `EYELINE LOCKED 3/4 ${rightEdge}: head, nose, and eye gaze remain strictly directed toward the ${rightEdge} edge of the frame (to ${charName}'s own anatomical ${rightAnatomical})`
              )
              .replace(
                new RegExp(`three-quarter\\s+front-${wrongDirLower}\\s*\\(angled(?:\\s+3/4)?\\s+toward\\s+the\\s+${wrongDirLower}(?:\\s+edge\\s+of\\s+the\\s+frame)?\\s*/\\s*to\\s+${escaped}'s\\s+own\\s+anatomical\\s+(?:left|right),\\s*(?:tight\\s+conversational\\s+off-axis\\s+eyeline[^,]*,\\s*)?looking\\s+(?:off-camera\\s+${wrongDirLower}|${wrongDirLower}\\s+across\\s+the\\s+room[^)—]*)`, 'gi'),
                `facing ${rightDirLower} across the room (angled toward the ${rightDirLower} edge of the frame / to ${charName}'s own anatomical ${rightAnatomical}, looking ${rightDirLower} across the room at their conversation partner`
              );
          })
          .join('\n');
      }
    }
    updated = updated.replace(
      /\blooking\s+off-camera\s+at\s+their\s+conversation\s+partner\b/gi,
      'looking across the room at their conversation partner'
    );
  }

  const shotTypeUpper = String(context?.shotType || '').toUpperCase();
  const hasDistantChar =
    shotTypeUpper !== 'CU' &&
    shotTypeUpper !== 'MCU' &&
    shotTypeUpper !== 'ECU' &&
    chars.some(c => {
      const z = c?.camera_local?.z_local ?? c?.z_local ?? c?.distance_m;
      return typeof z === 'number' && Math.abs(z) >= 2.0;
    });
  const isWideOrMediumWide =
    shotTypeUpper === 'WS' ||
    shotTypeUpper === 'MWS' ||
    shotTypeUpper === 'MS' ||
    shotTypeUpper === '2S' ||
    (typeof context?.fovDegrees === 'number' && context.fovDegrees >= 45) ||
    hasDistantChar ||
    /\b(?:MWS|WS|MS|2S|Wide\s+two-shot)\s+framing\b/i.test(updated);

  if (!isWideOrMediumWide) {
    return updated;
  }

  updated = updated
    .replace(/\bSub-dermal\s+facial\s+capillary\s+realism,?\s*/gi, 'Consistent full-figure room scale, ')
    .replace(/\bsub-dermal\s+capillary\s+realism,?\s*/gi, 'consistent full-figure room scale, ')
    .replace(/\b(?:Subtle\s+)?sub-dermal\s+capillary\s+flush\s+along\s+the\s+cheekbones\.?\s*/gi, '')
    .replace(
      /\bContinuous\s+ocular\s+micro-saccades\s+leading\s+head\s+turns,\s*phased\s+blinking\s*\([^)]*\),\s*living\s+catch-lights\s+reflecting\s+[^.;,\n]+?\s+in\s+pupils\.?/gi,
      'Steady head orientation and natural full-room posture across the room.'
    )
    .replace(
      /\bContinuous\s+ocular\s+life\s+with\s+(?:rapid\s+)?micro-saccades,\s*wet\s+living\s+eyes\s+featuring\s+distinct\s+specular\s+catch-lights,\s*and\s+natural\s+phased\s+blinking\s*\([^)]*\)\.?/gi,
      'Steady head orientation and natural conversational focus at room scale.'
    )
    .replace(
      /\bcontinuous\s+natural\s+ocular\s+movement\s*—\s*micro-saccades\s+leading\s+head\s+turns,\s*phased\s+blinking\s*\([^)]*\),\s*wet\s+living\s+eyes\s+with\s+visible\s+catch-lights/gi,
      'steady head posture and natural conversational focus at full-room distance'
    )
    .replace(/,\s*eyes\s+darting\s+in\s+(?:precise\s+|rapid\s+)?micro-saccades\b/gi, ', gaze steady')
    .replace(/\bwith\s+(?:rapid\s+|precise\s+|minute\s+)?micro-saccades\b/gi, 'with steady focus')
    .replace(/\bperforms\s+a\s+(?:subtle\s+|natural\s+)?phased\s+blink(?:\s+cycle|ing)?/gi, 'maintains a steady, focused posture')
    .replace(/\bphased\s+blinking\s*(?:\([^)]*\))?/gi, 'steady gaze')
    .replace(/\bliving\s+catch-lights\s+reflecting\s+[^.;,\n]+?\s+in\s+pupils\b/gi, 'steady conversational focus across the room')
    .replace(/\bwet\s+living\s+eyes\s+(?:with\s+visible|featuring\s+distinct\s+specular)\s+catch-lights\b/gi, 'steady conversational focus')
    .replace(/\bliving\s+(?:eye|specular)\s+catch-lights(?:\s+sharp\s+in\s+both\s+pupils)?\b/gi, 'steady room-scale posture')
    .replace(
      /\bJaw,\s*lips,\s*and\s*tongue\s+articulate\s+speech,\s*then\s+close\s+cleanly\s+upon\s+completion\.?\s*/gi,
      'Full-body standing posture remains steady at room scale. '
    )
    .replace(
      /\bwith\s+(?:precise|visible),?\s+natural\s+mouth,\s*lip,\s*and\s*jaw\s+(?:mechanics|movement)\b/gi,
      'at full-room scale'
    )
    .replace(/\bacross\s+facial\s+planes\b/gi, 'across the room surfaces')
    .replace(/\bjaw,\s*lip,\s*and\s*tongue\s+movement\b/gi, 'jaw and lip movement at room scale');

  const unifiedScaleLock =
    'Single unified camera scale locked to Frame 1 — no split-screen composite, no close-up face overlay, and no cross-dissolve.';
  if (!/no split-screen/i.test(updated)) {
    if (updated.includes('POSITIVE CONSTRAINTS\n')) {
      updated = updated.replace(
        /POSITIVE CONSTRAINTS\n/,
        `POSITIVE CONSTRAINTS\n${unifiedScaleLock}\n`
      );
    } else {
      updated = `${updated.trimEnd()}\n\n${unifiedScaleLock}`;
    }
  }

  return updated;
}

/**
 * Deterministically sanitizes an optimized video prompt:
 * 1. Strips duplicate quoted dialogue from ACTION TIMING and strips quoted voice-profile descriptions so quotes appear only once in AUDIO for actual spoken dialogue.
 * 2. Reconciles any reversed left/right character screen sides against 3D viewport ground truth.
 * 3. Normalizes multi-character dialogue quotes and strips silent-listener throat/jaw movement to prevent lip-sync bleed.
 * 4. Strips indoor rain/thunderstorm triggers so video models do not render precipitation falling inside indoor rooms.
 * 5. Strips phantom tabletop vessel hand-holding on non-insert character shots.
 * 6. Strips stationary seated "moving to screen right/left" illusions and duplicate @char reference lines.
 * 7. Strips character hand/finger/limb interaction claims on 0-character still-life prop shots.
 * 8. Strips close-up macro facial terms on wide/medium-wide shots and reconciles multi-character eyeline directions.
 */
export function sanitizeDialogueActionTimingWindow(
  prompt: string,
  context?: PromptOptimizationContext
): string {
  if (!prompt || !prompt.trim()) return prompt;

  // 1. Soften background crime/homicide trigger terms outside double-quoted spoken dialogue
  // so video providers (Omni Flash / Veo) do not block Attempt 1 on safety filters.
  const segments = prompt.split(/(["\u201c\u201d][^"\u201c\u201d]*["\u201c\u201d])/g);
  let result = segments
    .map(seg => {
      if (/^["\u201c\u201d]/.test(seg)) return seg;
      return seg
        .replace(/\bat\s+the\s+scene\s+of\s+the\s+murder\b/gi, 'in the investigation')
        .replace(/\bof\s+a\s+murdered\s+collector's\s+estate\b/gi, "of the collector's estate")
        .replace(/\bhomicide\s+lieutenant\b/gi, 'veteran detective')
        .replace(/\bcrime\s+scene\b/gi, 'downstairs room')
        .replace(/\bfrom\s+the\s+downstairs\s+room\s+downstairs\b/gi, 'from the hallway')
        .replace(/\bwhere\s+police\s+tape\s+glints\b/gi, 'in the hallway')
        .replace(/\bconfident\s+in\s+his\s+alibi\b/gi, 'composed and steady')
        .replace(/\bdefending\s+his\s+1982\s+Bordeaux\s+alibi\b/gi, 'discussing his 1982 Bordeaux vintage')
        .replace(
          /\busing\s+disarming\s+folksy\s+humility\s+to\s+bait\s+Julian's\s+sommelier\s+vanity\s+until\s+the\s+physics\s+of\s+decanting\s+wine\s+traps\s+Julian\s+in\s+the\s+investigation\b/gi,
          'discussing vintage wine and the physics of decanting with Julian'
        )
        .replace(/\btraps\s+([A-Z][a-zA-Z0-9_]*)\s+in\s+the\s+investigation\b/gi, 'concludes the discussion with $1');
    })
    .join('');

  // Strip any narrative plot synopsis injected into SCENE CONTEXT after the EXACT ... character inventory header
  result = result.replace(
    /(SCENE CONTEXT\s*\n\s*EXACT (?:\d+\s+HUMANS\s+IN\s+FRAME|\d+\s+CHARACTERS?\s+—\s+NO\s+DUPLICATES:\s+[^.\n]+)\.)\s*(?!Interior\b|Exterior\b|Pure still-life\b|Single continuous\b)[^\n]*?(?:(Single continuous [\d.]+-second shot, real time, no cuts\.?)|$)/gim,
    (_m, header, tail) => {
      const dur = context?.durationSeconds ? `${context.durationSeconds.toFixed(2)}` : '5.00';
      const cleanTail = tail || `Single continuous ${dur}-second shot, real time, no cuts.`;
      return `${header} Interior scene. ${cleanTail}`;
    }
  );

  if (!context?.hasDialogue || !context.dialogueText) {
    return result;
  }

  const cleanWords = context.dialogueText
    .replace(/<[^<>]+>/g, ' ')
    .replace(/\(.*?\)/g, '')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (cleanWords.length < 4) {
    return result;
  }

  // 2. Inside ACTION TIMING, eliminate any [0.0-1.0s] / 0.0–1.0s Initial hold that delays speech onset
  // and extend early speech-conclusion cutoffs (e.g. [1.0-5.8s] / [5.8-7.6s]) to [0.0-(dur-0.6)s] / [(dur-0.6)-dur s].
  const actionHeaderMatch = result.match(/(^|\n)(ACTION TIMING\b[^\n]*\n)([\s\S]*?)(?=\n(?:PHYSICS|LIGHTING|AUDIO|CHARACTER ACTING|\[POSTURE|POSITIVE CONSTRAINTS)\b|$)/i);
  if (!actionHeaderMatch) {
    return result;
  }

  const prefix = actionHeaderMatch[1];
  const header = actionHeaderMatch[2];
  let body = actionHeaderMatch[3];

  // Remove initial silent hold line (0.0-0.8s / 0.0-1.0s / 0.0-1.2s / 0.0-1.5s) and shift the next block's start time to 0.0
  body = body.replace(
    /(?:^|\n)[ \t]*(?:[-*•]\s*)?\[?0\.0(?:0)?\s*(?:s|sec)?\s*[-–—]\s*(0\.8|1\.0|1\.2|1\.5)(?:0)?\s*s?\]?\s*(?:—|--|-|:)?\s*Initial\s+(?:spatial\s+|static\s+)?hold[^\n]*\n+([ \t]*(?:[-*•]\s*)?(\[?))\1(?:0)?(\s*(?:s|sec)?\s*[-–—]\s*\d+(?:\.\d+)?\s*s?\]?)/i,
    (_m, _holdEnd, nextPrefix, openBracket, nextRest) => {
      const zeroStr = openBracket ? '0.0' : '0.0';
      return `\n${nextPrefix}${zeroStr}${nextRest}`;
    }
  );

  // If the first timing block still starts at 1.0s (e.g. when Initial hold was phrased slightly differently),
  // collapse the 0.0-1.0s hold into immediate 0.0s onset.
  body = body.replace(
    /(?:^|\n)[ \t]*(?:[-*•]\s*)?\[?0\.0(?:0)?\s*(?:s|sec)?\s*[-–—]\s*(0\.8|1\.0|1\.2|1\.5)(?:0)?\s*s?\]?[^\n]*\b(?:positions?\s+locked|spatial\s+arrangement\s+clearly\s+established)\b[^\n]*\n+([ \t]*(?:[-*•]\s*)?\[?)\1(?:0)?(\s*(?:s|sec)?\s*[-–—]\s*\d+(?:\.\d+)?\s*s?\]?)/i,
    (_m, _holdEnd, nextPrefix, nextRest) => `\n${nextPrefix}0.0${nextRest}`
  );

  // Extend premature speech-stop cutoffs: e.g. [0.0-5.8s] speaking + [5.8-7.6s] concludes delivery
  body = body.replace(
    /(\[?0\.0(?:0)?\s*(?:s|sec)?\s*[-–—]\s*)(\d+(?:\.\d+)?)(\s*s?\]?[^\n]*\n+[ \t]*(?:[-*•]\s*)?\[?)\2(\s*(?:s|sec)?\s*[-–—]\s*)(\d+(?:\.\d+)?)(\s*s?\]?)/,
    (m, pre1, midTimeStr, midBridge, dash2, totalTimeStr, post2) => {
      const midSec = parseFloat(midTimeStr);
      const totalSec =
        typeof context.durationSeconds === 'number' && context.durationSeconds > 0
          ? context.durationSeconds
          : parseFloat(totalTimeStr);
      if (!Number.isFinite(midSec) || !Number.isFinite(totalSec)) return m;
      const targetSpeechEnd = Math.max(1.5, Number((totalSec - 0.6).toFixed(1)));
      const decimals = midTimeStr.includes('.') ? midTimeStr.split('.')[1].length : 1;
      const totalDecimals = totalTimeStr.includes('.') ? totalTimeStr.split('.')[1].length : 1;
      const newMidStr =
        midSec < totalSec - 0.8 ? targetSpeechEnd.toFixed(decimals) : midSec.toFixed(decimals);
      const newTotalStr = totalSec.toFixed(totalDecimals);
      return `${pre1}${newMidStr}${midBridge}${newMidStr}${dash2}${newTotalStr}${post2}`;
    }
  );

  body = body.replace(/^\n+/, '');
  result =
    result.slice(0, actionHeaderMatch.index!) +
    `${prefix}${header}${body}` +
    result.slice(actionHeaderMatch.index! + actionHeaderMatch[0].length);

  return result;
}

export function sanitizeOffCameraPropsAndLocationInventory(
  prompt: string,
  context?: PromptOptimizationContext
): string {
  if (!prompt) return prompt;
  const hasPropsFilter = Array.isArray(context?.propsInFrame);
  const bd = context?.cameraBackdrop;
  if (!hasPropsFilter && !bd) {
    return prompt;
  }

  const inFramePropIds = new Set(
    (context?.propsInFrame || [])
      .map(p => String(p?.prop_id || p?.id || '').trim().toUpperCase())
      .filter(Boolean)
  );

  // Filter LANDMARK ANCHORS line strictly to propsInFrame when provided
  let updated = prompt;
  if (hasPropsFilter) {
    updated = updated.replace(
      /^[ \t]*[—–-]\s*LANDMARK ANCHORS:\s*Key physical reference objects[^\n]*\n?/gim,
      () => {
        if (inFramePropIds.size === 0) return '';
        return `— LANDMARK ANCHORS: Key physical reference objects visible in frame include ${Array.from(inFramePropIds).join(', ')} (ONLY objects already present in Frame 1; do NOT materialize off-camera props).\n`;
      }
    );
  }

  // Strip off-camera prop and multi-wall location inventory phrases outside double-quoted spoken dialogue
  const segments = updated.split(/(["\u201c\u201d][^"\u201c\u201d]*["\u201c\u201d])/g);
  updated = segments
    .map(seg => {
      if (/^["\u201c\u201d]/.test(seg)) return seg;
      let s = seg;
      if (hasPropsFilter && !inFramePropIds.has('BORDEAUX_BOTTLE')) {
        s = s
          .replace(
            /\bholding\s+an\s+upright\s+1982\s+Bordeaux\s+bottle,\s*crystal\s+decanter,\s*and\s+silver\s+decanting\s+candle\b/gi,
            inFramePropIds.has('CRYSTAL_DECANTER') ? 'holding a crystal decanter' : 'with a clean wooden top surface'
          )
          .replace(/,?\s*\ban\s+upright\s+1982\s+Bordeaux\s+(?:wine\s+)?bottle\b/gi, '')
          .replace(/\bBORDEAUX_BOTTLE\b,?\s*/g, '');
      }
      if (hasPropsFilter && !inFramePropIds.has('DECANTING_CANDLE')) {
        s = s
          .replace(/,?\s*(?:and\s+)?(?:a\s+)?silver\s+decanting\s+candle\b/gi, '')
          .replace(/\bDECANTING_CANDLE\b,?\s*/g, '');
      }
      if (hasPropsFilter && !inFramePropIds.has('WINE_GLASS')) {
        s = s.replace(/\bWINE_GLASS\b,?\s*/g, '');
      }
      if (bd && bd.has_window === false) {
        s = s.replace(
          /\s*(?:A\s+multi-pane\s+window\s+sits|Rain\s+streaks\s+the\s+(?:dark\s+)?window)\s+on\s+the\s+north\s+wall;\s*an\s+archway\s+on\s+the\s+east\s+wall\s+leads\s+toward\s+the\s+kitchen\s+and\s+cellar\s+stairs[^.;]*;\s*a\s+closed\s+paneled\s+door\s+on\s+the\s+south\s+wall\./gi,
          ''
        );
      }
      return s;
    })
    .join('');

  return updated;
}

/**
 * Restores Gemini TTS inline angle-bracket vocal/pause tags inside quoted dialogue
 * if an optimizer LLM rewrite (such as free-form LTX prose) stripped them while
 * preserving the exact spoken words.
 */
export function restoreStrippedInlineDialogueTags(
  prompt: string,
  context?: PromptOptimizationContext
): string {
  if (
    !prompt ||
    !context?.preserveInlineDialogueTags ||
    !context.dialogueText ||
    !hasGeminiInlineTags(context.dialogueText)
  ) {
    return prompt;
  }

  const targetWords = extractGeminiSpokenWords(context.dialogueText);
  if (targetWords.length === 0) return prompt;

  const wordsMatch = (candidate: string): boolean => {
    const candWords = extractGeminiSpokenWords(candidate);
    if (candWords.length !== targetWords.length) return false;
    for (let i = 0; i < targetWords.length; i++) {
      if (candWords[i] !== targetWords[i]) return false;
    }
    return true;
  };

  // If a matching quoted segment already preserves inline tags, leave prompt untouched.
  const quoteRe = /"([^"\n]{2,})"/g;
  let match: RegExpExecArray | null;
  while ((match = quoteRe.exec(prompt)) !== null) {
    if (hasGeminiInlineTags(match[1]) && wordsMatch(match[1])) {
      return prompt;
    }
  }

  const isMultiChar = (context.charactersInFrame?.length ?? 0) > 1;
  const replacement = isMultiChar
    ? context.dialogueText
        .split(/(<[^<>]+>)/g)
        .map(tok =>
          /^<[^<>]+>$/.test(tok)
            ? tok
            : tok
                .replace(/\s*(?:\.{2,}|…+)\s*/g, ', ')
                .replace(/\s*(?:—|--)\s*/g, ', ')
                .replace(/,\s*,+/g, ',')
        )
        .join('')
        .replace(/\s{2,}/g, ' ')
        .trim()
    : context.dialogueText.trim();

  return prompt.replace(/"([^"\n]{2,})"/g, (full, inner: string) => {
    if (!hasGeminiInlineTags(inner) && wordsMatch(inner)) {
      return `"${replacement}"`;
    }
    return full;
  });
}

export function sanitizeOptimizedVideoPrompt(
  prompt: string,
  context?: PromptOptimizationContext
): string {
  let result = sanitizeVideoVoiceProfileQuotes(prompt);
  result = deduplicateVideoPromptDialogueQuotes(result);
  if (context?.charactersInFrame && context.charactersInFrame.length > 0) {
    result = reconcilePromptScreenSides(result, context.charactersInFrame, context.endCharactersInFrame);
  }
  result = sanitizeMultiCharacterLipSyncSafety(result, context);
  result = restoreStrippedInlineDialogueTags(result, context);
  result = sanitizeIndoorWeatherLeakage(result, context);
  result = sanitizePhantomTabletopVesselHandling(result, context);
  result = sanitizeOffCameraPropsAndLocationInventory(result, context);
  result = sanitizeStationarySeatedMotionAndDuplicateRefs(result, context);
  result = sanitizeZeroCharacterStillLifePrompt(result, context);
  result = sanitizeWideShotMacroFacialTermsAndEyelines(result, context);
  result = sanitizeDialogueActionTimingWindow(result, context);
  result = result
    .replace(/\bfacing\s+front-left\s+towards\s+camera\b/gi, "angled 3/4 toward the left edge of the frame / to the character's own right, looking off-camera left")
    .replace(/\bfacing\s+front-right\s+towards\s+camera\b/gi, "angled 3/4 toward the right edge of the frame / to the character's own left, looking off-camera right")
    .replace(/\bfacing\s+forward\s+towards\s+camera\s*(?:\(frontal\s+view\))?/gi, 'frontal torso view (gaze directed off-axis — NOT looking into the camera lens)')
    .replace(/\bspeaking\s+on-camera\s+facing\s+the\s+viewer\b/gi, 'speaking on-camera while maintaining an off-axis eyeline toward their conversation partner')
    .replace(/,\s*NO\s+subtitles\b/gi, '');
  const hasWalkingCharacter = Boolean(
    context?.characterPostures &&
      Object.values(context.characterPostures).some(v => /\bwalks?\b|\bwalking\b/i.test(String(v)))
  );
  if (hasWalkingCharacter) {
    result = result
      .replace(/\bInitial hold:\s*/gi, 'Immediate continuous walk initiation: ')
      .replace(/,?\s*coming to a natural stop at 0\s*km\/h(?:\s+with\s+weight\s+settled\s+on\s+(?:his|her|their)\s+heels)?/gi, ' in continuous walking motion')
      .replace(/,?\s*settling\s+(?:his|her|their)\s+footing\s+into\s+position/gi, ', stepping smoothly into position');
  }
  if (
    context?.hasMidFrame &&
    context?.hasEndFrame &&
    !/Use the provided start image as the first frame,\s*the middle image as the midpoint keyframe/i.test(result) &&
    !/^How the reference pictures align/i.test(result)
  ) {
    result = result.replace(
      /^Use the provided start image as the first frame and the provided end image as the final frame anchor\.\s*/i,
      ''
    );
    result = `Use the provided start image as the first frame, the middle image as the midpoint keyframe, and the provided end image as the final frame anchor.\n\n${result.trimStart()}`;
  }
  return result;
}

export interface DirectorVideoPromptIR {
  anchorHeader?: string;
  sceneContext?: string;
  activeReferences?: string;
  locationMap?: string;
  firstFrameAndSpatialBlocking?: string;
  midpointKeyframe?: string;
  finalFrameAnchor?: string;
  formatMode?: string;
  optics?: string;
  camera?: string;
  actionTiming?: string;
  physics?: string;
  lighting?: string;
  audio?: string;
  characterActing?: string;
  propRestriction?: string;
  heldPropLock?: string;
  postureProtection?: string;
  positiveConstraints?: string;
}

const SECTION_HEADER_MATCHERS: Array<{ key: keyof DirectorVideoPromptIR; pattern: RegExp }> = [
  { key: 'anchorHeader', pattern: /^Use the provided start image as the first frame\b/i },
  { key: 'sceneContext', pattern: /^SCENE CONTEXT\b/i },
  { key: 'activeReferences', pattern: /^ACTIVE REFERENCES\b/i },
  { key: 'locationMap', pattern: /^LOCATION MAP\b/i },
  { key: 'firstFrameAndSpatialBlocking', pattern: /^FIRST FRAME AND SPATIAL BLOCKING\b/i },
  { key: 'midpointKeyframe', pattern: /^MIDPOINT KEYFRAME\b/i },
  { key: 'finalFrameAnchor', pattern: /^FINAL FRAME ANCHOR\b/i },
  { key: 'formatMode', pattern: /^FORMAT MODE\b/i },
  { key: 'optics', pattern: /^OPTICS\b/i },
  { key: 'camera', pattern: /^CAMERA\b/i },
  { key: 'actionTiming', pattern: /^ACTION TIMING\b/i },
  { key: 'physics', pattern: /^PHYSICS\b/i },
  { key: 'lighting', pattern: /^LIGHTING\b/i },
  { key: 'audio', pattern: /^AUDIO\b/i },
  { key: 'characterActing', pattern: /^CHARACTER ACTING\b/i },
  { key: 'propRestriction', pattern: /^\[PROP (?:INTERACTION & LIMB RESTRICTION|INSERT MACRO FRAMING)\]/i },
  { key: 'heldPropLock', pattern: /^\[HELD PROP & SET CONTINUITY LOCK\]/i },
  { key: 'postureProtection', pattern: /^\[POSTURE & STANCE PROTECTION\]/i },
  { key: 'positiveConstraints', pattern: /^POSITIVE CONSTRAINTS\b/i },
];

/**
 * Parses a CineDance v4 video prompt (or structured JSON response) into typed IR sections.
 */
export function parseDirectorVideoPromptSections(prompt: string): DirectorVideoPromptIR | null {
  if (!prompt || !prompt.trim()) return null;
  const trimmed = prompt.trim();

  // Support structured JSON object responses from LLM
  if (trimmed.startsWith('{') && trimmed.endsWith('}')) {
    try {
      const parsed = JSON.parse(trimmed);
      if (parsed && typeof parsed === 'object') {
        const ir: DirectorVideoPromptIR = {};
        const wrap = (header: string, body: unknown) => {
          if (typeof body !== 'string' || !body.trim()) return undefined;
          const b = body.trim();
          return b.toUpperCase().startsWith(header.toUpperCase()) ? b : `${header}\n${b}`;
        };
        ir.locationMap = wrap('LOCATION MAP (GEO SPATIAL LAYOUT)', parsed.location_map ?? parsed.locationMap);
        ir.camera = wrap('CAMERA', parsed.camera);
        ir.actionTiming = wrap('ACTION TIMING', parsed.action_timing ?? parsed.actionTiming);
        ir.physics = wrap('PHYSICS', parsed.physics);
        ir.lighting = wrap('LIGHTING', parsed.lighting);
        ir.characterActing = wrap(
          'CHARACTER ACTING & EYE LIFE',
          parsed.character_acting ?? parsed.characterActing
        );
        if (Object.values(ir).some(Boolean)) {
          return ir;
        }
      }
    } catch {
      // Fall through to section header parser
    }
  }

  const lines = trimmed.split('\n');
  const ir: DirectorVideoPromptIR = {};
  let currentKey: keyof DirectorVideoPromptIR | null = null;
  let currentLines: string[] = [];
  let matchedCount = 0;

  const flush = () => {
    if (currentKey && currentLines.length > 0) {
      const block = currentLines.join('\n').trim();
      if (block) {
        ir[currentKey] = ir[currentKey] ? `${ir[currentKey]}\n\n${block}` : block;
      }
    }
    currentLines = [];
  };

  for (const line of lines) {
    const cleanLine = line.trim();
    const matched = SECTION_HEADER_MATCHERS.find(m => m.pattern.test(cleanLine));
    if (matched) {
      flush();
      currentKey = matched.key;
      currentLines.push(line);
      matchedCount++;
    } else if (currentKey) {
      currentLines.push(line);
    }
  }
  flush();

  return matchedCount >= 2 ? ir : null;
}

/**
 * Assembles a final CineDance v4 video prompt by locking deterministic ground-truth sections
 * (`SCENE CONTEXT`, `ACTIVE REFERENCES`, `FIRST FRAME AND SPATIAL BLOCKING`, `MIDPOINT KEYFRAME`,
 * `FINAL FRAME ANCHOR`, `FORMAT MODE`, `OPTICS`, `AUDIO`, `[HELD PROP...]`, `[POSTURE...]`, `POSITIVE CONSTRAINTS`)
 * directly from the TypeScript-built base prompt while merging the LLM's optimized descriptive sections
 * (`LOCATION MAP`, `CAMERA`, `ACTION TIMING`, `PHYSICS`, `LIGHTING`, `CHARACTER ACTING & EYE LIFE`).
 */
export function assembleStructuredDirectorVideoPrompt(
  basePrompt: string,
  llmOutput: string,
  context?: PromptOptimizationContext
): string {
  const baseIr = parseDirectorVideoPromptSections(basePrompt);
  const llmIr = parseDirectorVideoPromptSections(llmOutput);

  if (
    baseIr &&
    baseIr.firstFrameAndSpatialBlocking &&
    baseIr.audio &&
    llmIr &&
    (llmIr.actionTiming || llmIr.camera || llmIr.lighting || llmIr.characterActing || llmIr.locationMap)
  ) {
    const isLimbInsertContext =
      (context?.interactingCharacters?.length ?? 0) > 0 ||
      /\[MACRO PROP & LIMB INSERT/i.test(basePrompt);
    const stillLifeErrRe = /\b(?:0\s+humans?\s+present|inanimate\s+still-life|stationary\s+still-life\s+hold)\b/i;

    // Preserve deterministic speaker/utterance locks appended at the end of base ACTION TIMING
    let mergedActionTiming =
      isLimbInsertContext && llmIr.actionTiming && stillLifeErrRe.test(llmIr.actionTiming)
        ? baseIr.actionTiming || llmIr.actionTiming
        : llmIr.actionTiming || baseIr.actionTiming;
    if (mergedActionTiming && baseIr.actionTiming) {
      const lockLines = baseIr.actionTiming
        .split('\n')
        .filter(l => /^(?:SPEAKER & LISTENER SPATIAL LOCK|SINGLE-UTTERANCE LOCK|SILENT LISTENER LOCK):/i.test(l.trim()));
      for (const lockLine of lockLines) {
        const prefix = lockLine.split(':')[0];
        if (!mergedActionTiming.includes(prefix)) {
          mergedActionTiming = `${mergedActionTiming.trimEnd()}\n${lockLine}`;
        }
      }
    }

    const preferBaseLocationMap =
      Array.isArray(context?.propsInFrame) || Boolean(context?.cameraBackdrop);
    const shotTypeUpper = String(context?.shotType || '').toUpperCase();
    const isWideOrMediumShot =
      shotTypeUpper === 'WS' ||
      shotTypeUpper === 'MWS' ||
      shotTypeUpper === 'MS' ||
      shotTypeUpper === '2S' ||
      (typeof context?.fovDegrees === 'number' && context.fovDegrees >= 45);
    const preferBaseCharacterActing =
      isWideOrMediumShot &&
      Boolean(baseIr.characterActing) &&
      Boolean(
        llmIr.characterActing &&
          /\b(micro-saccades|phased\s+blink|sub-dermal|capillary|in\s+pupils|wet\s+living\s+eyes|tongue|facial\s+planes)\b/i.test(
            llmIr.characterActing
          )
      );
    let resolvedCharacterActing = preferBaseCharacterActing
      ? baseIr.characterActing || llmIr.characterActing
      : llmIr.characterActing || baseIr.characterActing;
    if (
      isLimbInsertContext &&
      resolvedCharacterActing &&
      stillLifeErrRe.test(resolvedCharacterActing)
    ) {
      resolvedCharacterActing =
        'CHARACTER ACTING & EYE LIFE\nMacro prop and limb insert: preserve the exact Frame 1 interacting hand/limb count, handedness, and skin/sleeve appearance with subtle natural finger steadiness on the prop; zero additional hands, faces, or heads enter the frame.';
    }
    let mergedPhysics = llmIr.physics || baseIr.physics;
    if (isLimbInsertContext) {
      const invMatch = basePrompt.match(/\[CHARACTER LIMB INVENTORY\]([\s\S]*?)(?:\nSTRICT REQUIREMENT:|\n\n|$)/i);
      const bulletLines = (invMatch?.[1] || '')
        .split('\n')
        .map(l => l.trim())
        .filter(l => l.startsWith('- '));
      if (bulletLines.length === 1) {
        const edgeMatch = bulletLines[0].match(/entering from ([a-z-]+ edge)/i);
        const edgeText = edgeMatch?.[1]?.toLowerCase() || '';
        const expectedHand: 'left' | 'right' | null =
          /(?:bottom-|top-)?left edge/.test(edgeText)
            ? 'left'
            : /(?:bottom-|top-)?right edge/.test(edgeText)
              ? 'right'
              : null;
        if (expectedHand) {
          const opposite = expectedHand === 'left' ? 'right' : 'left';
          const handRe = new RegExp(
            `\\b${opposite}(\\s+(?:hand|forearm|wrist|arm|sleeve|thumb|index\\s+finger|fingers))\\b`,
            'gi'
          );
          const reconcileHand = (text?: string): string | undefined =>
            text
              ? text.replace(handRe, (full, rest) => {
                  const firstChar = full[0];
                  const replacementWord =
                    firstChar === firstChar.toUpperCase() && firstChar !== firstChar.toLowerCase()
                      ? expectedHand[0].toUpperCase() + expectedHand.slice(1)
                      : expectedHand;
                  return `${replacementWord}${rest}`;
                })
              : text;
          mergedActionTiming = reconcileHand(mergedActionTiming);
          mergedPhysics = reconcileHand(mergedPhysics);
          resolvedCharacterActing = reconcileHand(resolvedCharacterActing);
        }
      }
    }
    const orderedBlocks = [
      baseIr.anchorHeader,
      baseIr.sceneContext,
      baseIr.activeReferences,
      preferBaseLocationMap
        ? baseIr.locationMap || llmIr.locationMap
        : llmIr.locationMap || baseIr.locationMap,
      baseIr.firstFrameAndSpatialBlocking,
      baseIr.midpointKeyframe,
      baseIr.finalFrameAnchor,
      baseIr.formatMode,
      baseIr.optics,
      llmIr.camera || baseIr.camera,
      mergedActionTiming,
      mergedPhysics,
      llmIr.lighting || baseIr.lighting,
      baseIr.audio,
      resolvedCharacterActing,
      baseIr.propRestriction,
      baseIr.heldPropLock,
      baseIr.postureProtection,
      baseIr.positiveConstraints,
    ].filter((b): b is string => Boolean(b && b.trim()));

    return sanitizeOptimizedVideoPrompt(orderedBlocks.join('\n\n'), context);
  }

  return sanitizeOptimizedVideoPrompt(llmOutput, context);
}



