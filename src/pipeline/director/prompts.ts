import {
  DirectorSequence,
  DirectorShot,
  DirectorScene,
  DirectorDialogue,
  DirectorCharacter,
} from "../../schemas/director-sequence";
import { RenderManifest } from "../../schemas/render-manifest";
import { filterActiveLimbInteractingCharacters } from "../shot-validator";
import {
  resolveCharacterPoseId,
  resolvePosePromptMetadata,
} from "../pose-selector";
import {
  resolveShotFovDeg,
  formatOpticsPrompt,
  cameraMovementToPhysicalSpeed,
} from "../../utils/optics";
import {
  VideoModel,
  isMiniMaxH3Model,
  isGeminiOmniModel,
  isLTX25Model,
  supportsGeminiInlineDialogueTags,
} from "../../types/video-model";
import type { VoiceFilterMode } from "../../utils/shot-assembler";
import {
  GEMINI_TTS_INLINE_TAGS,
  resolveGeminiDialogueDelivery,
  stripGeminiInlineTags,
} from "../../utils/gemini-tts-tagger";

/**
 * Reconciles reversed `left`/`right` screen-side phrases in `visual_details`
 * against the 3D ground-truth `characters_in_frame` screen sides (`left` | `right`).
 */
export function reconcileVisualDetailsScreenSides(
  visualDetails: string,
  charactersInFrame: Array<{
    character_id: string;
    screen_side?: string;
    [key: string]: any;
  }>,
): string {
  if (
    !visualDetails ||
    !Array.isArray(charactersInFrame) ||
    charactersInFrame.length === 0
  ) {
    return visualDetails;
  }

  const sidedChars = charactersInFrame.filter(
    (c) =>
      c.character_id && (c.screen_side === "left" || c.screen_side === "right"),
  );
  if (sidedChars.length === 0) return visualDetails;

  const allCharIds = sidedChars.map((c) => c.character_id);
  let updated = visualDetails;

  for (const c of sidedChars) {
    const targetSide = c.screen_side as "left" | "right";
    const oppositeSide = targetSide === "left" ? "right" : "left";
    const escapedName = c.character_id.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const otherNames = allCharIds
      .filter((id) => id !== c.character_id)
      .map((id) => id.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const hasOtherName = (text: string) =>
      otherNames.length > 0 &&
      new RegExp(`\\b(?:${otherNames.join("|")})\\b`, "i").test(text);

    // Pattern 1: "<CHAR> ... (screen|frame|foreground|midground|background) <oppositeSide>"
    const patAfterKeyword = new RegExp(
      `(\\b${escapedName}\\b[^.;,\\n]{0,75}?\\b(?:screen|frame|foreground|midground|background)[\\s-]+)(${oppositeSide})\\b`,
      "gi",
    );
    updated = updated.replace(patAfterKeyword, (full, prefix: string) => {
      if (hasOtherName(prefix)) return full;
      return `${prefix}${targetSide}`;
    });

    // Pattern 2: "<CHAR> ... <oppositeSide> (foreground|midground|background|of frame|side of the frame)"
    const patBeforeKeyword = new RegExp(
      `(\\b${escapedName}\\b[^.;,\\n]{0,75}?\\b)(${oppositeSide})(\\s+(?:foreground|midground|background|of\\s+frame|side\\s+of\\s+(?:the\\s+)?frame)\\b)`,
      "gi",
    );
    updated = updated.replace(
      patBeforeKeyword,
      (full, prefix: string, _side: string, suffix: string) => {
        if (hasOtherName(prefix)) return full;
        return `${prefix}${targetSide}${suffix}`;
      },
    );

    // Pattern 3: "(on|at|in|from) (the) (screen|frame|foreground|midground|background) <oppositeSide>, <CHAR>"
    const patPrecedingScreenSide = new RegExp(
      `(\\b(?:on|at|in|from)\\s+(?:the\\s+)?(?:screen|frame|foreground|midground|background)[\\s-]+)(${oppositeSide})(\\s*,\\s*(?:while\\s+|as\\s+|and\\s+)?\\b${escapedName}\\b)`,
      "gi",
    );
    updated = updated.replace(
      patPrecedingScreenSide,
      (_full, prefix: string, _side: string, suffix: string) => {
        return `${prefix}${targetSide}${suffix}`;
      },
    );

    // Pattern 4: "(on|at|in|from) (the) <oppositeSide> (side of the frame|foreground|midground|background), <CHAR>"
    const patPrecedingSidePhrase = new RegExp(
      `(\\b(?:on|at|in|from)\\s+(?:the\\s+)?)(${oppositeSide})(\\s+(?:side\\s+of\\s+(?:the\\s+)?frame|foreground|midground|background)\\s*,\\s*(?:while\\s+|as\\s+|and\\s+)?\\b${escapedName}\\b)`,
      "gi",
    );
    updated = updated.replace(
      patPrecedingSidePhrase,
      (_full, prefix: string, _side: string, suffix: string) => {
        return `${prefix}${targetSide}${suffix}`;
      },
    );

    // Pattern 5: Character-dedicated bullet lines ("— <CHAR>: ... on screen <oppositeSide>")
    const patBulletHeader = new RegExp(
      `^\\s*(?:[-—•*]\\s*)?\\b${escapedName}\\b(?:\\s*\\([^)]*\\))?\\s*:`,
      "i",
    );
    updated = updated
      .split("\n")
      .map((line) => {
        if (!patBulletHeader.test(line)) return line;
        return line.replace(
          new RegExp(
            `(\\b(?:on|at|in)\\s+(?:the\\s+)?(?:screen|frame|foreground|midground|background)[\\s-]+)(${oppositeSide})\\b`,
            "gi",
          ),
          `$1${targetSide}`,
        );
      })
      .join("\n");
  }

  return updated;
}

export function formatCharacterSpatialIdentity(
  char: DirectorCharacter | undefined,
  metaEntry?: { screen_side?: string; posture?: string; [key: string]: any },
): string {
  const parts: string[] = [];
  if (metaEntry?.screen_side) {
    parts.push(`on screen ${metaEntry.screen_side}`);
  }
  if (metaEntry?.posture) {
    parts.push(String(metaEntry.posture).replace(/_/g, " "));
  }
  if (char?.dna_prompt) {
    const normalizedDna = char.dna_prompt.replace(
      /\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck\s*\/\s*ears?\b/gi,
      "worn on head over ears",
    );
    const dotCommaParts = normalizedDna.split(/\.\s*,\s*/);
    if (dotCommaParts.length > 1) {
      const trailingWardrobe = dotCommaParts
        .slice(1)
        .join(", ")
        .trim()
        .replace(/\.$/, "");
      if (trailingWardrobe) {
        parts.push(`wearing ${trailingWardrobe}`);
      }
    } else {
      const wearingMatch = normalizedDna.match(/\bwearing\s+([^.;]+)/i);
      if (wearingMatch && wearingMatch[1]) {
        const wardrobe = wearingMatch[1]
          .trim()
          .replace(/,\s*wearing\b.*$/i, "");
        parts.push(`wearing ${wardrobe}`);
      }
    }
  }
  return parts.join(", ");
}

export function matchShotId(
  target: string | undefined,
  actual: string,
): boolean {
  if (!target) return true;
  if (target.includes(",")) {
    return target
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean)
      .some((part) => matchShotId(part, actual));
  }
  if (target === actual) return true;
  const targetNum = target.replace(/^(?:shot_?)?/i, "");
  const actualNum = actual.replace(/^(?:shot_?)?/i, "");
  if (
    targetNum &&
    actualNum &&
    !isNaN(Number(targetNum)) &&
    !isNaN(Number(actualNum))
  ) {
    return parseInt(targetNum, 10) === parseInt(actualNum, 10);
  }
  return false;
}

/**
 * Resolves caching and standing-set scoping for master location references during `generateStyle()`.
 * On targeted `--shot`/`--shots` runs, cached realistic refs are reused even with `--force-render`
 * (preventing lighting/palette drift and wasted passes) and only sets needed by matched shots are built.
 */
export function resolveLocationRefStylePolicy(
  sequence: Pick<DirectorSequence, "scenes">,
  manifest: Pick<RenderManifest, "shots">,
  shotIdFilter?: string,
  forceRender?: boolean,
): { forceRegenerateLocationRefs: boolean; requiredSetIds: Set<string> | null } {
  const trimmedFilter = shotIdFilter ? String(shotIdFilter).trim() : "";
  const isTargetedShotRun = trimmedFilter.length > 0;
  const forceRegenerateLocationRefs = Boolean(forceRender && !isTargetedShotRun);
  if (!isTargetedShotRun) {
    return { forceRegenerateLocationRefs, requiredSetIds: null };
  }

  const collected = new Set<string>();
  for (const sc of sequence.scenes || []) {
    const setId = sc?.standing_set_id ? String(sc.standing_set_id).trim() : "";
    if (!setId) continue;
    const hasMatch = (sc.shots || []).some((s) =>
      matchShotId(trimmedFilter, s.shot_id),
    );
    if (hasMatch) {
      collected.add(setId);
    }
  }
  for (const ms of manifest.shots || []) {
    const setId = ms?.set_id ? String(ms.set_id).trim() : "";
    if (!setId) continue;
    if (matchShotId(trimmedFilter, ms.shot_id)) {
      collected.add(setId);
    }
  }

  return {
    forceRegenerateLocationRefs,
    requiredSetIds: collected.size > 0 ? collected : null,
  };
}

export function hasDirectorSpeakableDialogue(
  dialogue?: DirectorDialogue,
): boolean {
  if (!dialogue?.text) return false;
  const stripped = stripGeminiInlineTags(dialogue.text)
    .replace(/\(.*?\)/g, "")
    .replace(/[^\p{L}\p{N}]/gu, "")
    .trim();
  return stripped.length > 0;
}

/**
 * Determines whether the dialogue speaker for a shot is physically visible on-screen.
 * Returns false when:
 * - The shot has no speakable dialogue or no speaker_id
 * - The speaker character is marked with `presence: 'voice_only'` or `'off_screen'`
 * - 3D viewport `charactersInFrame` metadata is provided and the speaker is not among the visible characters in frame
 */
export function isDialogueSpeakerVisibleInShot(
  shot: DirectorShot,
  sequence?: DirectorSequence,
  charactersInFrame?: Array<{ character_id: string; [key: string]: any }>,
): boolean {
  if (
    !hasDirectorSpeakableDialogue(shot.dialogue) ||
    !shot.dialogue?.speaker_id
  ) {
    return false;
  }
  const speakerUpper = String(shot.dialogue.speaker_id).trim().toUpperCase();
  const speakerChar = (sequence?.characters || []).find(
    (c) =>
      String(c?.id || "")
        .trim()
        .toUpperCase() === speakerUpper,
  );
  if (
    speakerChar?.presence === "voice_only" ||
    speakerChar?.presence === "off_screen"
  ) {
    return false;
  }
  if (Array.isArray(charactersInFrame)) {
    const visible = filterVisibleCharactersInFrame(
      charactersInFrame,
      shot.shot_type,
    );
    return visible.some(
      (c) =>
        String(c?.character_id || "")
          .trim()
          .toUpperCase() === speakerUpper,
    );
  }
  return true;
}

/**
 * Determines which diegetic acoustic filter (if any) should be applied to an
 * off-screen voice-over track so remote speakers sound grounded in a radio,
 * telephone handset, speakerphone/intercom, or adjacent room instead of a
 * disembodied studio narrator.
 */
export function resolveOffScreenVoiceFilter(
  shot: DirectorShot,
  scene?: DirectorScene,
  sequence?: DirectorSequence,
  speakerChar?: DirectorCharacter,
): Exclude<VoiceFilterMode, "none"> | undefined {
  const speakerId = shot.dialogue?.speaker_id;
  const isVoiceOnlyOrOffScreen =
    speakerChar?.presence === "voice_only" ||
    speakerChar?.presence === "off_screen";
  const shotOwnCommsText = [
    shot.dialogue?.emotion || "",
    shot.subject || "",
    shot.visual_details || "",
    shot.dialogue?.text || "",
  ]
    .filter(Boolean)
    .join(" ");
  const hasExplicitShotDevice =
    /\b(?:speakerphone|telephone|landline|desk\s+phone|phone|receiver|over\s+the\s+line|on\s+the\s+line|radio|scanner|dispatch|walkie|handset|shoulder\s+radio|radio\s+console|intercom|comms)\b/i.test(
      shotOwnCommsText,
    );

  // In-room speakers talking over a prop insert or reaction shot stay dry unless a device is explicitly cited
  if (
    !isVoiceOnlyOrOffScreen &&
    speakerId &&
    Array.isArray(scene?.world_states) &&
    scene.world_states.length > 0 &&
    !hasExplicitShotDevice
  ) {
    const speakerInAnyWorldState = scene.world_states.some((ws) =>
      Boolean(findWorldStateActor(ws, speakerId)),
    );
    if (speakerInAnyWorldState) {
      return undefined;
    }
  }

  const classifyText = (
    text: string,
  ): Exclude<VoiceFilterMode, "none"> | undefined => {
    if (!text) return undefined;
    const mentionsCommsDevice =
      /\b(?:speakerphone|telephone|landline|desk\s+phone|phone|receiver|over\s+the\s+line|on\s+the\s+line|radio|scanner|dispatch|walkie|shoulder\s+radio|radio\s+console|intercom|comms)\b/i.test(
        text,
      );
    if (
      /\b(?:alcove|next\s+room|other\s+room|adjacent\s+room|hallway|behind\s+the\s+door|through\s+the\s+door(?:way)?|pass-through\s+sill)\b/i.test(
        text,
      ) &&
      !mentionsCommsDevice
    ) {
      return "off_room";
    }
    const isPhoneSpecific =
      /\b(?:phone\s+handset|landline|desk\s+phone|telephone)\b/i.test(text);
    if (
      /\b(?:radio|scanner|dispatch|walkie|shoulder\s+radio|radio\s+console|static|crackl(?:es?|ing)|squelch|comms)\b/i.test(
        text,
      ) ||
      (/\bhandset\b/i.test(text) && !isPhoneSpecific)
    ) {
      return "radio";
    }
    if (/\b(?:speakerphone|intercom)\b/i.test(text)) {
      return "speakerphone";
    }
    if (
      /\b(?:telephone|landline|desk\s+phone|phone|receiver|over\s+the\s+line|on\s+the\s+line|call)\b/i.test(
        text,
      )
    ) {
      return "telephone";
    }
    return undefined;
  };

  // 1. Direct descriptors on the shot itself
  const directShotText = [
    shot.dialogue?.emotion || "",
    shot.subject || "",
    shot.visual_details || "",
    shot.dialogue?.text || "",
  ]
    .filter(Boolean)
    .join(" ");
  const directMatch = classifyText(directShotText);
  if (directMatch) return directMatch;

  // 2. Same-speaker shots in the same scene (keeps multi-shot radio/phone exchanges consistent)
  if (speakerId && Array.isArray(scene?.shots)) {
    const sameSpeakerUpper = speakerId.trim().toUpperCase();
    const sameSpeakerText = scene.shots
      .filter(
        (s) =>
          s.shot_id !== shot.shot_id &&
          String(s.dialogue?.speaker_id || "")
            .trim()
            .toUpperCase() === sameSpeakerUpper,
      )
      .map((s) => `${s.visual_details || ""} ${s.dialogue?.text || ""}`)
      .join(" ");
    const sameSpeakerMatch = classifyText(sameSpeakerText);
    if (sameSpeakerMatch) return sameSpeakerMatch;
  }

  // 2b. Speaker's default voice profile (e.g. "over speakerphone") when scene shots don't name a specific device
  const profileMatch = classifyText(speakerChar?.voice_profile || "");
  if (profileMatch) return profileMatch;

  // 3. Scene-referenced comms props (unanchored IDs match BOARDROOM_LANDLINE, RADIO_CONSOLE, etc.)
  const sceneVisualCorpus = (scene?.shots || [])
    .map((s) => `${s.subject || ""} ${s.visual_details || ""}`)
    .join(" ");
  const classifyPropId = (
    propId: string,
  ): Exclude<VoiceFilterMode, "none"> | undefined => {
    if (/(?:RADIO|SCANNER|DISPATCH|COMMS)/i.test(propId)) return "radio";
    if (/(?:SPEAKERPHONE|INTERCOM)/i.test(propId)) return "speakerphone";
    if (/(?:LANDLINE|TELEPHONE|PHONE)/i.test(propId)) return "telephone";
    return undefined;
  };
  for (const prop of sequence?.props || []) {
    const pid = String(prop.id || "").trim();
    if (!pid) continue;
    const propKind = classifyPropId(pid);
    if (!propKind) continue;
    const readable = pid.replace(/_/g, " ");
    if (
      new RegExp(`\\b(?:${pid}|${readable})\\b`, "i").test(sceneVisualCorpus)
    ) {
      return propKind;
    }
  }

  // 4. Fallback for speakers absent from scene world_states when sequence defines a comms prop
  if (
    speakerId &&
    Array.isArray(scene?.world_states) &&
    scene.world_states.length > 0 &&
    !scene.world_states.some((ws) => Boolean(findWorldStateActor(ws, speakerId)))
  ) {
    const sceneMatch = classifyText(sceneVisualCorpus);
    if (sceneMatch) return sceneMatch;
    for (const prop of sequence?.props || []) {
      const propKind = classifyPropId(String(prop.id || "").trim());
      if (propKind) return propKind;
    }
  }

  // 5. Default for bare voice_only characters with no device cues
  if (speakerChar?.presence === "voice_only") {
    return "speakerphone";
  }
  return undefined;
}

/**
 * Determines whether an off-screen voice-over track should have any diegetic
 * acoustic filter applied during shot assembly.
 */
export function shouldApplySpeakerphoneFilter(
  shot: DirectorShot,
  scene?: DirectorScene,
  sequence?: DirectorSequence,
  speakerChar?: DirectorCharacter,
): boolean {
  return Boolean(
    resolveOffScreenVoiceFilter(shot, scene, sequence, speakerChar),
  );
}

function isMeasuredOrSlowDeliveryStyle(style?: string): boolean {
  return Boolean(
    style &&
      /\b(?:slow|slowly|unhurried|measured|deliberate)\b/i.test(style),
  );
}

/**
 * Builds a dedicated single-speaker close-up video prompt for the "Vocal Booth" pass
 * on off-screen dialogue shots. This enables multimodal video models (such as LTX 2.5)
 * to synthesize emotionally expressive, natural human dialogue audio from a portrait of
 * the off-screen speaker without contaminating the actual visual shot.
 */
export function buildVocalPerformanceVideoPrompt(
  shot: DirectorShot,
  speakerChar: DirectorCharacter | undefined,
  durationSeconds: number,
  options?: {
    videoModel?: VideoModel | string;
    useInlineDialogueTags?: boolean;
  },
): string {
  const speakerId = shot.dialogue?.speaker_id || speakerChar?.id || "SPEAKER";
  const duration = Math.max(2.0, durationSeconds || 5.0);
  const durationStr = duration.toFixed(2);
  const speechEndStr = Math.max(1.5, duration - 0.6).toFixed(1);
  const useInlineTags =
    options?.useInlineDialogueTags ??
    supportsGeminiInlineDialogueTags(options?.videoModel);
  const delivery = resolveGeminiDialogueDelivery(shot.dialogue, {
    useInlineTags,
    videoModel: options?.videoModel,
  });
  const spokenLineText = normalizeMultiCharDialogueText(delivery.text, false);
  const voiceProfile = sanitizeVoiceProfileDescription(
    speakerChar?.voice_profile,
  );
  const emotionText = shot.dialogue?.emotion?.trim();
  const deliveryStyle = delivery.style.trim();
  const isMeasuredOrSlowStyle = isMeasuredOrSlowDeliveryStyle(deliveryStyle);
  const paceSpec = isMeasuredOrSlowStyle
    ? "pace: natural real-time conversational tempo"
    : "pace: brisk, natural conversational tempo";
  const actionPacePhrase = isMeasuredOrSlowStyle
    ? "at a natural real-time conversational tempo, visibly articulating the spoken line from the first word through the final word (completing the line at natural real-time speaking speed)"
    : "at a brisk, natural conversational tempo, visibly articulating the spoken line from the first word through the final word (completing the line at natural real-time speaking speed without dragging or slowing down syllables)";
  const styleIncludesEmotion = Boolean(
    emotionText &&
      deliveryStyle &&
      deliveryStyle.toLowerCase().includes(emotionText.toLowerCase()),
  );
  const vocalParts = [`vocal timbre: ${voiceProfile}`];
  if (emotionText && !styleIncludesEmotion) {
    vocalParts.push(`emotional tone: ${emotionText}`);
  }
  if (deliveryStyle) {
    vocalParts.push(`delivery style: ${deliveryStyle}`);
  }
  vocalParts.push(paceSpec);
  const vocalSpec = `(${vocalParts.join("; ")})`;
  const rawDna = String(speakerChar?.dna_prompt || "").trim();
  const isGenericDna =
    !rawDna ||
    /^off[- ]?screen\s+character/i.test(rawDna) ||
    /^voice\s+only$/i.test(rawDna);
  const charDetails = [
    speakerChar?.sex ? `Sex: ${speakerChar.sex}` : "",
    speakerChar?.age ? `Age: ${speakerChar.age}` : "",
    !isGenericDna
      ? sanitizeSafetyTriggerSynopsisText(rawDna)
      : "Close-up portrait of speaker in dimly lit interior",
  ]
    .filter(Boolean)
    .join(", ");

  const emotionClause = emotionText
    ? ` with expressive ${emotionText} emotional intensity, dynamic pitch variation, and authentic dramatic energy`
    : " with expressive dramatic energy and dynamic pitch variation";
  const actingEngine = speakerChar?.engine
    ? ` Acting motivation: ${stripVocalProfileFromActingText(speakerChar.engine)}.`
    : "";
  const actingTics = speakerChar?.tics
    ? ` Vocal/physical habits: ${stripVocalProfileFromActingText(speakerChar.tics)}.`
    : "";

  return [
    `SCENE CONTEXT\nEXACT 1 CHARACTER — NO DUPLICATES: ${speakerId}. Interior close-up scene. Single continuous ${durationStr}-second shot, real time, no cuts.`,
    `ACTIVE REFERENCES\n[CAST_FIXED]\n- ${speakerId}: ${charDetails}.\nSTRICT REQUIREMENT: Maintain character identity and facial features.`,
    `FIRST FRAME AND SPATIAL BLOCKING\nThe first visible frame already contains ${speakerId} in a close-up portrait framing.\n— ${speakerId}: on screen center, close-up portrait, angled 3/4 off-axis (~20° past the camera lens — NEVER looking into the camera lens), [ACTIVE ON-SCREEN SPEAKER].`,
    `FORMAT MODE\nSingle continuous take, ${durationStr} seconds, 16x9 widescreen, real time, no cuts, no speed ramps.`,
    `OPTICS\n27° diagonal field of view, MCU framing. MCU — 27° FOV (Intimate portrait).`,
    `CAMERA\nStatic shot, camera movement velocity 0 km/h. Zero digital camera shake, zero optical drift.`,
    `ACTION TIMING\n0.0–${speechEndStr}s — Immediate dialogue delivery from Frame 1 (NO initial silent hold): Starting immediately at 0.0s, ${speakerId} speaks directly${emotionClause} ${actionPacePhrase}.${actingEngine}${actingTics}\n${speechEndStr}–${durationStr}s — Post-speech cushion: ${speakerId} finishes the final word by ${speechEndStr}s, closes their lips completely, and holds a composed silent expression through ${durationStr}s so the dialogue is never cut off.\nSINGLE-UTTERANCE LOCK: Do NOT quote or split dialogue words inside ACTION TIMING. The spoken line is delivered ONCE and ONLY ONCE as specified in the AUDIO section, after which the speaker keeps their lips closed.`,
    `PHYSICS\nGravity, mass, and inertia respected throughout. Realistic weight transfer and natural facial muscle articulation.`,
    `LIGHTING\nSingle motivated lighting logic: directional key light creating soft chiaroscuro.`,
    `AUDIO\nDiegetic environmental SFX only.\n[AUDIO & ON-SCREEN SPEECH]\nThe on-screen character ${speakerId} is the SOLE active speaker on-camera ${vocalSpec}, speaking directly with visible, natural mouth, lip, and jaw movement synchronized to their continuous spoken line: "${spokenLineText}".\nSINGLE-UTTERANCE LOCK: ${speakerId} speaks this exact line ONCE and ONLY ONCE from start to finish, then closes their lips and holds silence for any remaining duration. Do NOT repeat any sentence, clause, or phrase.\nSTRICT REQUIREMENT: ${speakerId} must visibly articulate the words on-camera with natural mouth movement${emotionClause}. Maintain natural pacing. No singing, and no closed-mouth speech. No music.\nSTRICT REQUIREMENT: Environmental SFX only. NO background score, NO music.`,
    `CHARACTER ACTING & EYE LIFE\n— ${speakerId}: Expressive dramatic vocal performance.${actingEngine}${actingTics}\n— SPEECH ROLE for ${speakerId}: ACTIVE ON-SCREEN SPEAKER. Visibly articulates the entire spoken dialogue from first word to last word with natural jaw, lip, and tongue movement once${emotionClause}, then closes lips.`,
    `POSITIVE CONSTRAINTS\nExactly 1 person in the frame, and no one else. Never duplicate characters.\nPhotoreal. NON-IP. 16:9. ${durationStr}s. SFX only. NO CGI. Cinematic.`,
  ].join("\n\n");
}

const ONES_SPOKEN_WORDS = [
  "zero",
  "one",
  "two",
  "three",
  "four",
  "five",
  "six",
  "seven",
  "eight",
  "nine",
  "ten",
  "eleven",
  "twelve",
  "thirteen",
  "fourteen",
  "fifteen",
  "sixteen",
  "seventeen",
  "eighteen",
  "nineteen",
];
const TENS_SPOKEN_WORDS = [
  "",
  "",
  "twenty",
  "thirty",
  "forty",
  "fifty",
  "sixty",
  "seventy",
  "eighty",
  "ninety",
];

function twoDigitToSpokenWords(n: number): string {
  if (n < 20) return ONES_SPOKEN_WORDS[n] || String(n);
  const tens = Math.floor(n / 10);
  const ones = n % 10;
  return ones === 0
    ? TENS_SPOKEN_WORDS[tens]
    : `${TENS_SPOKEN_WORDS[tens]}-${ONES_SPOKEN_WORDS[ones]}`;
}

function yearToSpokenWords(yearStr: string): string {
  const yr = parseInt(yearStr, 10);
  if (isNaN(yr) || yr < 1800 || yr > 2099) return yearStr;
  const hi = Math.floor(yr / 100);
  const lo = yr % 100;
  const hiWords = twoDigitToSpokenWords(hi);
  if (lo === 0) return `${hiWords} hundred`;
  if (lo < 10) return `${hiWords} oh-${ONES_SPOKEN_WORDS[lo]}`;
  return `${hiWords} ${twoDigitToSpokenWords(lo)}`;
}

/**
 * Normalizes spoken dialogue for video diffusion prompts:
 * 1. Strips leading closed-caption hyphens (`-`), normalizes Latin diacritics (`Château` -> `Chateau`),
 *    converts 4-digit years (`1982` -> `nineteen eighty-two`) into phonetic words, and replaces trailing
 *    split-clause commas/semicolons (`trunk,`) with a clean period (`trunk.`) so LTX 2.5 does not
 *    interpret the quoted string as an SRT/broadcast closed-caption subtitle cue.
 * 2. When 2+ characters are visible in frame (`isMultiChar`), normalizes mid-sentence ellipses (`...`, `…`)
 *    and dashes (`—`, `--`) into commas so LTX 2.5 does not interpret a pause as a turn-taking handoff.
 */
export function normalizeMultiCharDialogueText(
  text: string,
  isMultiChar: boolean,
): string {
  if (!text) return text;
  const tokens = text.trim().split(/(<[^<>]+>)/g);
  const isTag = (tok: string) => /^<[^<>]+>$/.test(tok);

  // Strip leading closed-caption hyphens even before a leading inline tag (e.g. "- <sigh> well")
  let strippedLeadingHyphen = false;
  for (let i = 0; i < tokens.length; i++) {
    if (!tokens[i] || isTag(tokens[i])) continue;
    if (/^\s*$/.test(tokens[i])) continue;
    if (!strippedLeadingHyphen) {
      tokens[i] = tokens[i].replace(/^\s*[-–—]+\s*(?=[A-Za-z0-9]|$)/, "");
      strippedLeadingHyphen = true;
    }
    break;
  }
  if (!strippedLeadingHyphen) {
    // Handles strings like "- <sigh> well" where token[0] is "- "
    for (let i = 0; i < tokens.length; i++) {
      if (isTag(tokens[i])) break;
      if (/^\s*[-–—]+\s*$/.test(tokens[i])) {
        tokens[i] = "";
        break;
      }
    }
  }

  let firstSpokenIdx = -1;
  let lastSpokenIdx = -1;
  for (let i = 0; i < tokens.length; i++) {
    if (!tokens[i] || isTag(tokens[i])) continue;
    if (tokens[i].trim().length > 0) {
      if (firstSpokenIdx === -1) firstSpokenIdx = i;
      lastSpokenIdx = i;
    }
  }

  for (let i = 0; i < tokens.length; i++) {
    const tok = tokens[i];
    if (!tok || isTag(tok)) continue;
    let seg = tok;
    if (i === firstSpokenIdx) {
      seg = seg.replace(/^\s*[a-z]/, (ch) => ch.toUpperCase());
    }
    seg = seg
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/\b(1[89]\d{2}|20\d{2})\b/g, (m) => yearToSpokenWords(m));
    if (i === lastSpokenIdx) {
      seg = seg.replace(/[,;:]+(\s*)$/, ".$1");
    }
    if (isMultiChar) {
      const hasMoreSpoken = i < lastSpokenIdx;
      const lookahead = hasMoreSpoken ? "(?=[A-Za-z0-9]|$)" : "(?=[A-Za-z0-9])";
      seg = seg
        .replace(new RegExp(`\\s*(?:\\.{3,}|…)\\s*${lookahead}`, "g"), ", ")
        .replace(new RegExp(`\\s*(?:—|--)\\s*${lookahead}`, "g"), ", ")
        .replace(/,\s*,+/g, ", ");
    }
    tokens[i] = seg;
  }

  return tokens
    .join("")
    .replace(/\s{2,}/g, " ")
    .replace(/,\s*,+/g, ", ")
    .trim();
}

function stripVocalProfileFromActingText(text: string): string {
  if (!text) return "";
  return text
    .replace(/Vocal profile:\s*(?:[^.(]*|\([^)]*\))*\.?\s*/gi, "")
    .replace(/\.\s*\./g, ".")
    .replace(/\s{2,}/g, " ")
    .trim();
}

export function sanitizeVoiceProfileDescription(rawProfile?: string): string {
  if (!rawProfile || typeof rawProfile !== "string") {
    return "natural human voice with authentic timbre";
  }
  const cleaned = rawProfile
    // Strip parenthetical sample catchphrases or stage directions e.g. ('Oh, gee, Sir...')
    .replace(/\s*\([^)]*\)/g, "")
    // Strip any quoted sample dialogue strings
    .replace(/\s*"[^"]*"/g, "")
    .replace(/\s*'[^']*'/g, "")
    // Strip verbose narrative/emotional commentary clauses after the core vocal timbre
    .replace(
      /\s+\b(?:with\s+hesitant\s+rhythms|dripping\s+with|that\s+sharpens\s+into)\b[\s\S]*$/i,
      "",
    )
    .replace(/[.;,!?\s]+$/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();
  return cleaned || "natural human voice with authentic timbre";
}

function sanitizeSilentListenerActingText(text: unknown): string {
  if (!text) return "";
  const str =
    typeof text === "string"
      ? text
      : typeof text === "object"
        ? Object.values(text as Record<string, unknown>)
            .filter(Boolean)
            .join(". ")
        : String(text);
  return stripVocalProfileFromActingText(str)
    .replace(/[^.;]*\bbefore speaking\b[^.;]*[.;]?/gi, "")
    .replace(
      /[^.!?]*\b(?:speaks?|speaking|vocal\s+profile|raises?\s+(?:his|her|their)\s+volume)\b[^.!?]*[.!?]?/gi,
      "",
    )
    .replace(
      /\bas his throat constricts\b/gi,
      "while his lower face, jaw, and sealed lips remain completely motionless",
    )
    .replace(
      /\bas her throat constricts\b/gi,
      "while her lower face, jaw, and sealed lips remain completely motionless",
    )
    .replace(
      /\bthroat constricts\b/gi,
      "eyes lock in tense stillness with sealed lips",
    )
    .replace(
      /\bthroat swallows(?:\s+once)?\b/gi,
      "eyes hold in tense stillness",
    )
    .replace(
      /\bJaw clenches\b/gi,
      "Upper eyelids tighten with a motionless jaw",
    )
    .replace(/\bchewing on a stubby pencil\b/gi, "holding a stubby pencil")
    .replace(/\.\s*\./g, ".")
    .replace(/\s{2,}/g, " ")
    .trim();
}

export function findWorldStateActor(
  ws: any,
  charId: string,
):
  | {
      zone?: string;
      start_zone?: string;
      posture?: string;
      props_held?: string[];
    }
  | undefined {
  if (!ws || !charId) return undefined;
  const upper = charId.toUpperCase();
  if (ws.actors && typeof ws.actors === "object" && !Array.isArray(ws.actors)) {
    if (ws.actors[charId]) return ws.actors[charId];
    if (ws.actors[upper]) return ws.actors[upper];
    for (const [k, v] of Object.entries(ws.actors)) {
      if (k.toUpperCase() === upper) return v as any;
    }
  }
  if (Array.isArray(ws.characters)) {
    const found = ws.characters.find(
      (c: any) =>
        String(c?.id || c?.character_id || "").toUpperCase() === upper,
    );
    if (found) return found;
  }
  const actorZones = ws.actor_Zones || ws.actor_zones;
  if (
    actorZones &&
    typeof actorZones === "object" &&
    !Array.isArray(actorZones)
  ) {
    let zoneVal: string | undefined;
    for (const [k, v] of Object.entries(actorZones)) {
      if (k.toUpperCase() === upper && typeof v === "string") {
        zoneVal = v;
        break;
      }
    }
    let heldVal: string[] | undefined;
    if (
      ws.props_held &&
      typeof ws.props_held === "object" &&
      !Array.isArray(ws.props_held)
    ) {
      for (const [k, v] of Object.entries(ws.props_held)) {
        if (k.toUpperCase() === upper && Array.isArray(v)) {
          heldVal = v as string[];
          break;
        }
      }
    }
    if (zoneVal !== undefined || heldVal !== undefined) {
      return { zone: zoneVal, props_held: heldVal };
    }
  }
  return undefined;
}

export function findBeatBlockingActor(
  beatObj: any,
  charId: string,
): { zone?: string; start_zone?: string; posture?: string } | undefined {
  if (!beatObj || !Array.isArray(beatObj.actors) || !charId) return undefined;
  const upper = charId.toUpperCase();
  const raw = beatObj.actors.find(
    (a: any) =>
      String(a?.id || a?.character || a?.character_id || "").toUpperCase() ===
      upper,
  );
  if (!raw) return undefined;
  const rawPosture =
    raw.posture ||
    (["seated", "sitting", "standing", "crouching"].includes(
      String(raw.action || "").toLowerCase(),
    )
      ? raw.action
      : undefined);
  return {
    zone: raw.zone || raw.end_zone,
    start_zone: raw.start_zone,
    posture: rawPosture,
  };
}

/**
 * Determines whether a non-static shot has a genuine 3D actor blocking or screen-space transition
 * across start, midpoint, and end keyframes.
 *
 * When all characters in frame remain in the same zone, posture, and screen position (`|dx| < 0.12`)
 * and only the 3D camera creeps slightly (e.g. a minor 35cm `dolly_in` or 5° `pan_left`), styling
 * a separate `styled_end.png` with `intraShotStyleReference` snaps the background/character framing
 * back to `styled_base.png` while clipping or exposing props right at the frustum edges. Feeding two
 * stationary frames with different frustum-edge props into First-Last-Frame video generation (`flf2v`)
 * forces the video model to hallucinate phantom hands adding or removing those props.
 */
export function hasSignificantShotTransition(
  shot: DirectorShot,
  scene?: DirectorScene,
  startMeta?: any,
  midMeta?: any,
  endMeta?: any,
): boolean {
  const camMov = (shot.camera_movement || "").trim().toLowerCase();
  if (!camMov || camMov === "static") {
    return false;
  }

  const startChars: any[] | undefined = Array.isArray(
    startMeta?.characters_in_frame,
  )
    ? startMeta.characters_in_frame
    : undefined;
  const midChars: any[] | undefined = Array.isArray(
    midMeta?.characters_in_frame,
  )
    ? midMeta.characters_in_frame
    : undefined;
  const endChars: any[] | undefined = Array.isArray(
    endMeta?.characters_in_frame,
  )
    ? endMeta.characters_in_frame
    : undefined;

  if (!startChars || (!midChars && !endChars)) {
    return true;
  }

  const beatWs = shot.beat
    ? scene?.world_states?.find((ws) => ws.beat_id === shot.beat)
    : undefined;
  const endBeatWs =
    shot.end_beat && shot.end_beat !== shot.beat
      ? scene?.world_states?.find((ws) => ws.beat_id === shot.end_beat)
      : undefined;
  const endBeatBlocking =
    shot.end_beat && shot.end_beat !== shot.beat
      ? scene?.relational_blocking?.beats?.find(
          (b) => b.beat_id === shot.end_beat,
        )
      : undefined;
  const shotIdx = (scene?.shots || []).findIndex(
    (s) => s.shot_id === shot.shot_id,
  );
  const hasCrossBeatTransition = Boolean(
    shot.end_beat && shot.end_beat !== shot.beat,
  );
  const firstBeatIdx = shot.beat
    ? (scene?.shots || []).findIndex(
        (s) => s.beat === shot.beat || s.end_beat === shot.beat,
      )
    : -1;
  const isOpeningShotOfBeat =
    !hasCrossBeatTransition && (shotIdx <= 0 || firstBeatIdx === shotIdx);

  for (const sc of startChars) {
    const cid = String(sc?.character_id || "")
      .trim()
      .toUpperCase();
    if (!cid) continue;
    const startActor = findWorldStateActor(beatWs, cid);
    const endActor =
      findWorldStateActor(endBeatWs, cid) ||
      findBeatBlockingActor(endBeatBlocking, cid);
    if (hasCrossBeatTransition && startActor && endActor) {
      const z1 = String(startActor.zone || endActor.start_zone || "")
        .trim()
        .toLowerCase();
      const z2 = String(endActor.zone || "")
        .trim()
        .toLowerCase();
      if (z1 && z2 && z1 !== z2) return true;
      const p1 = String(startActor.posture || "")
        .trim()
        .toLowerCase();
      const p2 = String(endActor.posture || "")
        .trim()
        .toLowerCase();
      if (p1 && p2 && p1 !== p2) return true;
    }
    if (isOpeningShotOfBeat && startActor?.start_zone && startActor?.zone) {
      if (
        startActor.start_zone.trim().toLowerCase() !==
        startActor.zone.trim().toLowerCase()
      ) {
        return true;
      }
    }
  }

  const compareFrames = [midChars, endChars].filter((arr): arr is any[] =>
    Array.isArray(arr),
  );
  const startIdMap = new Map<string, any>();
  for (const sc of startChars) {
    if (sc?.character_id)
      startIdMap.set(String(sc.character_id).toUpperCase(), sc);
  }

  for (const targetChars of compareFrames) {
    if (targetChars.length !== startChars.length) return true;
    for (const tc of targetChars) {
      const cid = String(tc?.character_id || "").toUpperCase();
      const sc = startIdMap.get(cid);
      if (!sc) return true;
      const pStart = String(sc.posture || "")
        .trim()
        .toLowerCase();
      const pTarget = String(tc.posture || "")
        .trim()
        .toLowerCase();
      if (pStart && pTarget && pStart !== pTarget) return true;
      const sideStart = String(sc.screen_side || "")
        .trim()
        .toLowerCase();
      const sideTarget = String(tc.screen_side || "")
        .trim()
        .toLowerCase();
      if (sideStart && sideTarget && sideStart !== sideTarget) return true;

      if (
        Array.isArray(sc.box_2d) &&
        sc.box_2d.length === 4 &&
        Array.isArray(tc.box_2d) &&
        tc.box_2d.length === 4
      ) {
        const cxStart = (Number(sc.box_2d[0]) + Number(sc.box_2d[2])) * 0.5;
        const cxTarget = (Number(tc.box_2d[0]) + Number(tc.box_2d[2])) * 0.5;
        if (Math.abs(cxTarget - cxStart) >= 0.12) {
          return true;
        }
      }
    }
  }

  return false;
}

export function filterVisibleCharactersInFrame(
  charactersInFrame:
    | Array<{ character_id: string; [key: string]: any }>
    | undefined,
  shotType?: string,
): Array<{ character_id: string; [key: string]: any }> {
  if (!Array.isArray(charactersInFrame)) return [];
  return charactersInFrame.filter((c) => {
    const box = c.box_2d;
    if (box && Array.isArray(box) && box.length === 4) {
      const [x1, y1, x2, y2] = box;
      const width = Math.abs(x2 - x1);
      const height = Math.abs(y2 - y1);
      // Filter out slivers at frame boundaries (< 5% width or height)
      const isLeftSliver = x1 <= 0.01 && x2 < 0.05;
      const isRightSliver = x2 >= 0.99 && x1 > 0.95;
      const isTopSliver = y1 <= 0.01 && y2 < 0.05;
      const isBottomSliver = y2 >= 0.99 && y1 > 0.95;
      if (isLeftSliver || isRightSliver || isTopSliver || isBottomSliver) {
        return false;
      }
      if (shotType === "INSERT" && (width < 0.06 || height < 0.06)) {
        return false;
      }
    }
    return true;
  });
}

export function isInteriorSceneOrLocation(
  scene?: DirectorScene,
  sequence?: DirectorSequence,
): boolean {
  const locId = scene?.location_id || "";
  const locObj = (sequence?.locations || []).find((l) => l.id === locId);
  const combined = `${locId} ${locObj?.location_prompt || ""} ${scene?.synopsis || ""}`;
  if (/\bEXT\./i.test(combined) && !/\bINT\./i.test(combined)) {
    return false;
  }
  return /\b(?:INT\.|interior|room|dining|kitchen|office|hall|hallway|study|library|bedroom|bathroom|parlor|foyer|cellar|basement|attic|apartment|loft|house|mansion|cabin|warehouse|hospital|laboratory|lab|ward|corridor|elevator|bar|pub|restaurant|cafe|diner|courtroom|interrogation|bunker|vault)\b/i.test(
    combined,
  );
}

export function sanitizeInteriorWeatherText(text: string): string {
  if (!text) return text;
  return text
    .replace(
      /\s*\b(?:during|in|amid|amidst)\s+a\s+(?:heavy\s+|violent\s+)?(?:thunderstorm|rainstorm|storm|downpour)\b/gi,
      "",
    )
    .replace(
      /\bRain\s+streaks\s+the\s+(?:dark\s+)?window\b/gi,
      "A multi-pane window sits",
    )
    .replace(
      /\brain-(?:streaked|lashed|slicked|drenched|soaked|splattered)\s+(?=(?:north\s+|south\s+|east\s+|west\s+|tall\s+|dark\s+|multi-pane\s+)?(?:window|glass|pane))/gi,
      "",
    )
    .replace(
      /\brain-(?:streaked|lashed|slicked|drenched|soaked|splattered)\b/gi,
      "dark-paned",
    )
    .replace(/\s+,/g, ",")
    .replace(/\s{2,}/g, " ")
    .trim();
}

export function buildFrustumScopedLocationDescription(
  rawLocDesc: string,
  isInterior: boolean,
  options?: {
    propsInFrame?: Array<{
      prop_id?: string;
      id?: string;
      screen_side?: string;
      [key: string]: any;
    }>;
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
    [key: string]: any;
  },
): string {
  const baseSanitized = sanitizeSafetyTriggerSynopsisText(
    isInterior ? sanitizeInteriorWeatherText(rawLocDesc) : rawLocDesc,
  );
  const hasPropsFilter = Array.isArray(options?.propsInFrame);
  const bd = options?.cameraBackdrop;
  if (!hasPropsFilter && !bd) {
    return baseSanitized;
  }

  const sentences = baseSanitized
    .split(/(?<=\.)\s+/)
    .map((s) => s.trim().replace(/\.$/, ""))
    .filter(Boolean);
  const openingHeader =
    sentences[0] &&
    !/\b(?:north|south|east|west)\s+wall\b|\bholding\s+an?\b|\bsits\s+centered\b/i.test(
      sentences[0],
    )
      ? sentences[0]
      : isInterior
        ? "Residential formal interior room"
        : "Exterior environment";
  const lastSentence =
    sentences.length > 1 ? sentences[sentences.length - 1] : "";
  const tailStyle =
    lastSentence &&
    lastSentence !== openingHeader &&
    !/\b(?:north|south|east|west)\s+wall\b|\bholding\s+an?\b|\bsits\s+centered\b|\bwindow\b|\barchway\b|\bdoor\b/i.test(
      lastSentence,
    )
      ? lastSentence
      : "";

  const parts: string[] = [openingHeader];
  if (bd?.background_wall) {
    const hasExtWindow = bd.has_exterior_window ?? bd.has_window ?? false;
    const wallClause = hasExtWindow
      ? `Framed against the ${bd.background_wall} wall with dry sealed interior window panes`
      : bd.has_observation_mirror
        ? `Framed against the interior ${bd.background_wall} wall with a recessed two-way observation mirror reflecting the room interior (zero exterior windows or outdoor views)`
        : `Framed against the solid interior ${bd.background_wall} wall (solid wall surface with zero windows or archways)`;
    parts.push(wallClause);
  }
  if (hasPropsFilter) {
    const visibleProps = (options!.propsInFrame || [])
      .map((p) => {
        const id = p?.prop_id || p?.id;
        if (!id) return "";
        return p.screen_side
          ? `${id} (on screen ${p.screen_side})`
          : String(id);
      })
      .filter(Boolean);
    if (visibleProps.length > 0) {
      parts.push(
        `Visible in-frame set prop(s): ${visibleProps.join(", ")} (strictly locked to the exact objects already visible in Frame 1; all surrounding tray and tabletop areas remain empty and clear)`,
      );
    } else {
      parts.push(
        "All tabletop and furniture surfaces remain clean and strictly locked to Frame 1",
      );
    }
  }
  if (tailStyle) {
    parts.push(tailStyle);
  }
  parts.push(
    "Preserve exact Frame 1 background and visible surfaces without adding off-camera objects",
  );
  return `${parts.join(". ")}.`;
}

export function generateGeoSpatialLayout(
  scene: DirectorScene,
  sequence: DirectorSequence,
  options?: any,
): string {
  const charsInFrame = Array.isArray(options?.charactersInFrame)
    ? options.charactersInFrame
    : [];
  const isInterior = isInteriorSceneOrLocation(scene, sequence);
  if (scene.geo_spatial_layout && scene.geo_spatial_layout.trim().length > 0) {
    const rawLayout = reconcileVisualDetailsScreenSides(
      scene.geo_spatial_layout.trim(),
      charsInFrame,
    );
    return sanitizeSafetyTriggerSynopsisText(
      isInterior ? sanitizeInteriorWeatherText(rawLayout) : rawLayout,
    );
  }

  const locId = scene.location_id || "main_location";
  const locObj = (sequence.locations || []).find((l) => l.id === locId);
  const rawLocDesc =
    locObj?.location_prompt ||
    scene.synopsis ||
    "cinematic interior environment";
  const locDesc = buildFrustumScopedLocationDescription(
    rawLocDesc,
    isInterior,
    options,
  );

  const lines: string[] = [
    `— LOCATION: ${locId} (${locDesc}).`,
    `— 180° AXIS: Camera ALWAYS stays on the primary viewing side — NEVER crosses the line.`,
    `— LIGHTING AXIS: Directional motivated key light, camera positioned on shadow side for strong chiaroscuro.`,
    `— SPATIAL DEPTH: Grounded spatial staging with clear foreground, midground, and background separation.`,
  ];

  if (Array.isArray(options?.propsInFrame)) {
    const visiblePropIds = options.propsInFrame
      .map((p: any) => String(p?.prop_id || p?.id || "").trim())
      .filter(Boolean);
    if (visiblePropIds.length > 0) {
      lines.push(
        `— LANDMARK ANCHORS: Key physical reference objects visible in frame include ${visiblePropIds.join(", ")} (ONLY objects already present in Frame 1; do NOT materialize off-camera props).`,
      );
    }
  } else if (sequence.props && sequence.props.length > 0) {
    const propLandmarks = sequence.props
      .slice(0, 3)
      .map((p) => p.id)
      .join(", ");
    lines.push(
      `— LANDMARK ANCHORS: Key physical reference objects include ${propLandmarks}.`,
    );
  }

  return lines.join("\n");
}

export function sanitizeUnheldTabletopVesselText(text: string): string {
  if (!text) return text;
  return text
    .replace(
      /Swirling his (?:Riedel )?crystal wine glass by the stem(?:\s+to inspect the ruby-garnet legs and bouquet|\s+or adjusting the silver decanting cradle on the sideboard)?\.?/gi,
      "Resting his hands calmly with composed aristocratic posture.",
    )
    .replace(
      /Polishes the rim of his crystal glass with a linen napkin;\s*/gi,
      "",
    )
    .replace(/;\s*Sniffs the bouquet of his glass(?:\s+before speaking)?/gi, "")
    .replace(
      /\bHis swirling hand freezes mid-rotation\b/gi,
      "His hand freezes mid-gesture",
    )
    .replace(
      /,?\s*smugly raising his (?:crystal )?wine glass to inhale its bouquet/gi,
      ", looking across with a composed, dismissive expression",
    )
    .replace(
      /,?\s*(?:while\s+)?holding (?:his|her|a|the) (?:Riedel )?(?:crystal )?wine glass(?:\s+(?:mid-swirl by the stem|near (?:his|her) chest|up toward the warm(?:\s+chandelier)? light(?:\s+in a lecturing gesture)?))?/gi,
      "",
    )
    .replace(
      /,?\s*mid-swirl with (?:his|her) (?:Riedel )?(?:crystal )?wine glass\b/gi,
      "",
    )
    .replace(/\s+with (?:his|her) (?:crystal )?wine glass\b/gi, "")
    .replace(
      /,?\s*fingers steady on the stem of (?:his|her) (?:Riedel |crystal )?glass(?: of ruby-clear wine)?/gi,
      "",
    )
    .replace(
      /,?\s*hand poised on (?:his|her) (?:Riedel )?(?:crystal )?wine glass on the polished mahogany surface/gi,
      "",
    )
    .replace(
      /\s+while the other holds (?:his|her) (?:crystal )?wine glass by the stem/gi,
      "",
    )
    .replace(
      /,?\s*(?:one hand\s+)?gesturing (?:proudly|with open palm) toward the (?:luminous )?(?:crystal )?decanter(?:\s+while\s+holding\s+(?:his|her|a|the)\s+(?:Riedel\s+)?(?:crystal\s+)?wine\s+glass)?/gi,
      ", looking across with composed patrician pride",
    )
    .replace(
      /\s+sniffing the bouquet of (?:his|her) (?:crystal )?(?:wine )?glass/gi,
      "",
    )
    .replace(
      /\bhis swirling hand is frozen mid-rotation on the stem of his (?:crystal )?wine glass,\s*/gi,
      "his posture stiffens motionless, ",
    )
    .replace(
      /\bhis fingers hang slack on the stem of his lowered (?:crystal )?wine glass,\s*/gi,
      "his arms hang motionless at his sides, ",
    )
    .replace(
      /,?\s*holding the (?:luminous )?(?:lead )?crystal (?:wine )?decanter(?:\s+in\s+(?:his\s+|her\s+)?hand)?/gi,
      "",
    )
    .replace(
      /\s+with (?:his|her) hand resting on the neck of the (?:crystal )?decanter/gi,
      "",
    )
    .replace(
      /\s+with\s+(?:his|her)\s+[^;]*?\bnotepad\b[^;]*?\btucked\s+into\s+(?:his|her)\s+[^;]*?\bpocket\s+and\s+holds\s+(?:his|her)\s+[^;]*?\bpenlight\b[^;]*?\baimed\s+in\s+a\s+tight\s+LED\s+beam\s+across\b/gi,
      " examining",
    )
    .replace(
      /\s+holding the (?:active\s+)?(?:black\s+)?(?:aluminum\s+)?(?:forensic\s+)?penlight(?:\s+aimed at the bottle label)?/gi,
      "",
    )
    .replace(
      /\s+with the penlight beam still illuminating the bottle base below frame/gi,
      "",
    )
    .replace(
      /,?\s*clutching (?:his|her) (?:battered|dog-eared) notepad,?\s*(?:and\s+)?chewed (?:yellow\s+)?pencil(?:,?\s*and sleek penlight)?/gi,
      "",
    )
    .replace(
      /Scratches behind his ear with a stubby pencil;\s*Pats coat pockets looking for his notepad;\s*/gi,
      "",
    )
    .replace(
      /Fumbling with a battered pocket notepad and chewing on a stubby pencil;\s*/gi,
      "Maintaining an unassuming, observant posture; ",
    )
    .replace(
      /,?\s*scratching behind his ear with the eraser end of his stubby (?:yellow\s+)?pencil while/gi,
      ",",
    )
    .replace(/\s+with his hands tucked politely around his notepad/gi, "")
    .replace(
      /\bdown at his open notepad while looking\b/gi,
      "thoughtfully while looking",
    )
    .replace(
      /\s*\(such as casually swirling, sniffing, or sipping a drink with eyes closed\)/gi,
      "",
    )
    .replace(/,\s*with\s+cold/gi, " with cold")
    .replace(/\s+,/g, ",")
    .replace(/\s{2,}/g, " ")
    .trim();
}

/**
 * Strips raw screenplay prop-handling sentences or participial clauses when a shot's
 * 3D viewport has `props_in_frame: []` (so Frame 1 has empty hands and empty tabletops).
 */
export function sanitizeUnrenderedPropBusinessText(text: string): string {
  if (!text) return text;
  const propObjectPattern =
    "(?:mug|cup|handkerchief|cloth|dust\\s+sheet|sheet|tarp|cover|binder|folder|ledger|overlays?|roll\\s+\\d+|receipt|document|papers?|files?|vial|pills?|capsules?)";
  const actionVerbSentenceRe = new RegExp(
    `^(?:He|She|They|[A-Z][a-z]+)\\s+(?:holds?|wipes?|pulls?|draws?|drapes?|folds?|unfolds?|flips?|stacks?|aligns?|sets?\\s+down|picks?\\s+up|lifts?|opens?|closes?)\\b[^.]*\\b${propObjectPattern}\\b[^.]*\\.?$`,
    "i",
  );
  const participialClauseRe = new RegExp(
    `,?\\s*(?:and\\s+)?(?:holding|wiping|pulling|drawing|draping|folding|blotting|sliding|aligning)\\b[^.;]*\\b${propObjectPattern}\\b[^.;]*`,
    "gi",
  );
  const sentences = text
    .split(/(?<=[.!?])\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const kept: string[] = [];
  for (const s of sentences) {
    if (actionVerbSentenceRe.test(s)) continue;
    const stripped = s
      .replace(participialClauseRe, "")
      .replace(/\s+,/g, ",")
      .replace(/\s+([.!?])/g, "$1")
      .replace(/,\s*([.!?])/g, "$1")
      .replace(/\s{2,}/g, " ")
      .trim();
    if (stripped.length >= 6) kept.push(stripped);
  }
  if (kept.length > 0) {
    return kept.join(" ");
  }
  // Fallback gracefully if stripping removed everything: keep text before first prop-handling clause
  const fallback = text
    .replace(participialClauseRe, "")
    .replace(/\s{2,}/g, " ")
    .trim();
  return fallback && !actionVerbSentenceRe.test(fallback) ? fallback : "";
}

/**
 * When a shot has 0 characters visible in the 3D viewport (`characters_in_frame: []`),
 * Frame 1 (`styled_base.png`) is a pure still-life composition containing 0 human bodies,
 * 0 hands, 0 fingers, and 0 sleeves. This sanitizer strips character hand/finger/limb/penlight
 * interaction clauses from `visual_details` and `dramatic_intent` so video diffusion models
 * (e.g. LTX 2.5) never synthesize disembodied hands or fingers moving props.
 */
export function sanitizeZeroCharacterPropActionText(
  text: string,
  characterIds: string[] = [],
): string {
  if (!text) return text;
  let cleaned = text
    // 1. CoverageValidator trailing interaction clause ("... as MILLER interacts with, touches, or points towards it.")
    .replace(
      /\s+as\s+(?:[A-Z0-9_]+|a\s+character|he|she|they)\s+(?:interacts?\s+with|touches?|points?\s+(?:to|at|towards?)|examines?|holds?|reaches?\s+for|picks?\s+up|handles?)\b[^.]*\.?/gi,
      ".",
    )
    .replace(
      /\bfor\s+story-critical\s+physical\s+interaction\.?/gi,
      "as a pure still-life close-up.",
    )
    .replace(
      /^(?:[A-Z0-9_]+|a\s+character|he|she|they)\s+interacts?\s+with\s+(?:the\s+)?(.+?)\.?$/i,
      "Close-up insert shot of the stationary $1.",
    )
    .replace(
      /\bAction\s+line\s+coverage\s+for\s+beat\s+[^:]+:\s*[A-Z0-9_]+\s+with\s+([^.]+)\.?/gi,
      "Clean still-life insert coverage of $1.",
    )
    // 1b. Strip seated/standing character clauses on 0-human prop close-ups (e.g. shot_007, shot_011, shot_014, shot_016, shot_027, shot_032)
    .replace(
      /\s+where\s+(?:[A-Z0-9_]+|he|she|they)\s+(?:remains\s+seated|is\s+seated|sits|stands|is\s+standing)(?=\s*[:;,])/gi,
      "",
    )
    .replace(
      /,?\s*(?:with|while)\s+[A-Z0-9_]+\s+(?:remains\s+)?(?:seated|sitting|standing)\b[^.]*/gi,
      "",
    )
    .replace(
      /\bClose-up\s+of\s+[A-Z0-9_]+\s+(?:seated|sitting|standing)\s+at\s+(?:the\s+)?([^,.;:]+),\s*(?:[A-Z0-9_]+'s|his|her|their)\s+(?:left\s+|right\s+)?hand\s+(?:already\s+)?(?:riding|pushing|sliding)\s+([^,.;]+?)\s+(?:upward|downward|forward)?\s*while\s+(?:[A-Z0-9_]+'s|his|her|their)\s+(?:left\s+|right\s+)?hand\s+holds?\s+([^,.;]+)/gi,
      "Close-up of the $1: $2 and $3 sit stationary on the console surface",
    )
    .replace(
      /\bacross\s+(?:[A-Z0-9_]+'s|his|her|their)\s+(?:knuckles|fingers|hand|wrist|skin)\b/gi,
      "across the console surface",
    )
    .replace(
      /\b(?:[A-Z0-9_]+'s|his|her|their)\s+(?:left\s+|right\s+)?hand\s+holds?\s+(?:the\s+)?([^,.;]+?)\s+halted\s+firmly\s+on\s+/gi,
      "the $1 rests stationary on ",
    )
    .replace(
      /\b(?:[A-Z0-9_]+'s|his|her|their)\s+(?:left\s+|right\s+)?hand\s+hovers?\s+(?:poised\s+)?(?:[a-z0-9-]+\s+){0,3}?(?:above|over)\s+(?:the\s+)?([^,.;]+?)(?=\s+(?:in|while|as)\b|[.,;]|$)/gi,
      "the $1 sits stationary on the surface",
    )
    .replace(
      /\b(?:[A-Z0-9_]+'s|his|her|their)\s+(?:(?:left|right|index)\s+)?(?:thumb|fingers?|hand)\s+presses?\s+(?:the\s+)?([^,.;]+?)(?:\s+all\s+the\s+way\s+in)?(?=\s*,|\s+and\b|[.;]|$)/gi,
      "the $1 sits depressed",
    )
    .replace(
      /\bthe\s+sudden\s+stop\s+of\s+[A-Z0-9_]+'s\s+pencil\s+business\b/gi,
      "the stationary pencil on the notepad",
    )
    .replace(
      /\bstaging\s+[A-Z0-9_]+'s\s+hand\s+hovering\s+over\s+/gi,
      "isolating ",
    )
    // 2. "<CHAR>'s hand/fingers/sleeve rests beside/near/on <prop> as ..." -> "The <prop> rests stationary on the surface as ..."
    .replace(
      /\b(?:[A-Z0-9_]+'s|his|her|their)\s+(?:(?:resting|left|right|index)\s+)*(?:hand|fingers?|thumb|palm|knuckles?|wrist|forearm|arm|sleeve)(?:\s+and\s+[^.,;]+?\s+sleeve)?\s+(?:rests?\s+(?:beside|near|on|next\s+to|against)\s+|is\s+resting\s+(?:beside|near|on|next\s+to|against)\s+|touches?\s+|points?\s+(?:to|at|towards?)\s+|reaches?\s+(?:into\s+the\s+frame\s+)?(?:to\s+touch|toward|towards|for)\s+|holds?\s+|grips?\s+)(?:the\s+)?([^.,;]+?)(?=\s+(?:as|while|where|beneath|under)\b|[.,;]|$)/gi,
      "the $1 sits stationary on the surface",
    )
    // 3. Handheld penlight / flashlight clauses on 0-character still-life shots
    .replace(
      /\bthe\s+tight,\s+bright\s+LED\s+beam\s+of\s+[A-Z0-9_]+'s\s+(?:[a-z0-9-]+\s+){0,4}?(?:penlight|flashlight)\s+illuminates\s+/gi,
      "warm directional light illuminates ",
    )
    .replace(
      /\b[A-Z0-9_]+'s\s+(?:active\s+)?(?:[a-z0-9-]+\s+){0,4}?(?:penlight|flashlight)\s+presses\s+directly\s+against\s+([^,.;]+),\s+its\s+(?:tight\s+)?(?:LED\s+)?beam\s+illuminating\s+/gi,
      "warm directional light illuminates $1, revealing ",
    )
    .replace(
      /\billuminated\s+by\s+(?:the\s+|his\s+|her\s+|[A-Z0-9_]+'s\s+)?(?:penlight|flashlight)\b/gi,
      "illuminated by warm directional light",
    )
    // 4. Trailing "before <CHAR> asks..." or "that shatters <CHAR>'s alibi" in dramatic_intent
    .replace(/\s+before\s+[A-Z0-9_]+\s+asks\s+[^.]*/gi, "");

  for (const rawId of characterIds) {
    if (!rawId) continue;
    const escaped = rawId.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const spaced = rawId.replace(/_/g, "\\s+");
    cleaned = cleaned
      .replace(
        new RegExp(
          `\\b(?:${escaped}|${spaced})'s\\s+(?:hand|fingers?|wrist|arm|sleeve|alibi)\\b`,
          "gi",
        ),
        "the",
      )
      .replace(new RegExp(`\\b(?:${escaped}|${spaced})'s\\b`, "gi"), "the")
      .replace(new RegExp(`\\b(?:${escaped}|${spaced})\\b`, "gi"), "");
  }

  return cleaned
    .replace(/\.\s*\./g, ".")
    .replace(/\s+,/g, ",")
    .replace(/\s+\./g, ".")
    .replace(/\s{2,}/g, " ")
    .trim();
}

export function resolveCharacterLookDirection(
  charId: string,
  shot: DirectorShot,
  metaEntry?: {
    screen_side?: string;
    partner_screen_direction?: string;
    facing_direction?: string;
    facing_camera?: boolean;
    [key: string]: any;
  },
  visibleCharacterCount = 1,
): "frame_left" | "frame_right" | undefined {
  const rawEntryFacing = String(metaEntry?.facing_direction || "");
  const isBackFacing =
    metaEntry?.facing_camera === false ||
    /\b(?:back|backward|rear)\b/i.test(rawEntryFacing);
  if (isBackFacing) return undefined;

  if (visibleCharacterCount > 1) {
    if (metaEntry?.screen_side === "center") {
      if (
        /\bleft\b/i.test(rawEntryFacing) &&
        !/\bright\b/i.test(rawEntryFacing)
      )
        return "frame_left";
      if (
        /\bright\b/i.test(rawEntryFacing) &&
        !/\bleft\b/i.test(rawEntryFacing)
      )
        return "frame_right";
    }
    if (
      metaEntry?.partner_screen_direction === "frame_left" ||
      metaEntry?.partner_screen_direction === "frame_right"
    ) {
      return metaEntry.partner_screen_direction;
    }
    if (metaEntry?.screen_side === "left") return "frame_right";
    if (metaEntry?.screen_side === "right") return "frame_left";
    if (/\bleft\b/i.test(rawEntryFacing) && !/\bright\b/i.test(rawEntryFacing))
      return "frame_left";
    if (/\bright\b/i.test(rawEntryFacing) && !/\bleft\b/i.test(rawEntryFacing))
      return "frame_right";
    if (
      String(charId).toUpperCase() ===
        String(shot.subject || "").toUpperCase() &&
      (shot.look_direction === "frame_left" ||
        shot.look_direction === "frame_right")
    ) {
      return shot.look_direction;
    }
    return undefined;
  }

  if (
    shot.look_direction === "frame_left" ||
    (shot.look_direction !== "frame_right" && /\bleft\b/i.test(rawEntryFacing))
  ) {
    return "frame_left";
  }
  if (
    shot.look_direction === "frame_right" ||
    (shot.look_direction !== "frame_left" && /\bright\b/i.test(rawEntryFacing))
  ) {
    return "frame_right";
  }
  if (
    metaEntry?.partner_screen_direction === "frame_left" ||
    metaEntry?.partner_screen_direction === "frame_right"
  ) {
    return metaEntry.partner_screen_direction;
  }
  return undefined;
}

export function computeMinimumDialogueShotDurationSeconds(
  dialogueText?: string,
  options?: {
    handlePreSec?: number;
    handlePostSec?: number;
    maxDurationSec?: number;
  },
): number {
  const rawText = String(dialogueText || "");
  let inlineTagSec = 0;
  const tagRe = /<([^<>]+)>/g;
  let tagMatch: RegExpExecArray | null;
  while ((tagMatch = tagRe.exec(rawText)) !== null) {
    const normalized = tagMatch[1].trim().toLowerCase().replace(/\s+/g, " ");
    if (!GEMINI_TTS_INLINE_TAGS.has(normalized)) continue;
    if (normalized === "long pause") {
      inlineTagSec += 0.75;
    } else if (normalized === "short pause") {
      inlineTagSec += 0.35;
    } else {
      inlineTagSec += 0.25;
    }
  }
  const cleanText = rawText
    .replace(/<[^<>]+>/g, " ")
    .replace(/\(.*?\)/g, "")
    .replace(/\s+/g, " ")
    .trim();
  if (!cleanText && inlineTagSec === 0) return 3.0;
  const words = cleanText ? cleanText.split(/\s+/).filter(Boolean) : [];
  if (words.length === 0 && inlineTagSec === 0) return 3.0;
  const alphaNumChars = cleanText.replace(/[^a-zA-Z0-9]/g, "").length;
  const effectiveWordUnits = Math.max(words.length, alphaNumChars / 4.6);
  const withoutTrailingPunct = cleanText.replace(/[.?!…—-]+$/, "");
  const internalPauses = (
    withoutTrailingPunct.match(/(?:\.{2,}|…|—|--|[.,;?!:])/g) || []
  ).length;
  const speakingSec =
    effectiveWordUnits / 2.5 + internalPauses * 0.35 + inlineTagSec;
  const handleBudget = Math.max(
    1.2,
    (options?.handlePreSec ?? 0.25) + (options?.handlePostSec ?? 0.5),
  );
  const maxDur = options?.maxDurationSec ?? 10.0;
  return Math.min(maxDur, Math.max(4.0, Math.ceil(speakingSec + handleBudget)));
}

export interface DialogueAutoTrimResult {
  trimStartSec?: number;
  trimEndSec?: number;
}

/**
 * Computes optional leading and trailing trim timestamps for voice-converted dialogue clips
 * while preserving pre/post speech safety buffers (`0.25s` / `0.35s`) so spoken tails never clip.
 */
export function computeDialogueAutoTrimWindow(
  bounds: { speechStartSec: number; speechEndSec: number; totalDurationSec: number },
  options?: {
    prePadSec?: number;
    postPadSec?: number;
    minTotalSavedSec?: number;
    minSavedLeadSec?: number;
    minSavedTailSec?: number;
    minKeptDurationSec?: number;
  },
): DialogueAutoTrimResult {
  const prePad = options?.prePadSec ?? 0.25;
  const postPad = options?.postPadSec ?? 0.35;
  const minTotalSavedSec = options?.minTotalSavedSec ?? 1.0;
  const minSavedLeadSec = options?.minSavedLeadSec ?? 0.45;
  const minSavedTailSec = options?.minSavedTailSec ?? 0.75;
  const minKeptDurationSec = options?.minKeptDurationSec ?? 1.0;

  if (!(bounds.totalDurationSec > 1.5)) {
    return {};
  }
  const candidateStart = Math.max(0, bounds.speechStartSec - prePad);
  const candidateEnd = Math.min(
    bounds.totalDurationSec,
    bounds.speechEndSec + postPad,
  );
  const savedLead = candidateStart;
  const savedTail = bounds.totalDurationSec - candidateEnd;
  if (
    savedLead + savedTail < minTotalSavedSec ||
    candidateEnd - candidateStart < minKeptDurationSec
  ) {
    return {};
  }
  const trimStartSec =
    savedLead >= minSavedLeadSec ? Number(candidateStart.toFixed(3)) : undefined;
  const trimEndSec =
    savedTail >= minSavedTailSec ? Number(candidateEnd.toFixed(3)) : undefined;
  if (trimStartSec === undefined && trimEndSec === undefined) {
    return {};
  }
  return {
    ...(trimStartSec !== undefined ? { trimStartSec } : {}),
    ...(trimEndSec !== undefined ? { trimEndSec } : {}),
  };
}

/**
 * Filters a character's DNA/wardrobe description down to limb-visible details (skin tone, sleeve/cuff,
 * bare forearm, rings, jewelry, or footwear) so macro prop-insert video prompts never leak face/hair/eye tokens.
 */
export function extractLimbOnlyDnaSummary(dnaPrompt: string, wardrobe?: string): string {
  const combined = [dnaPrompt || "", wardrobe || ""]
    .map((s) => s.trim())
    .filter(Boolean)
    .join(", ");
  if (!combined) {
    return "matching Frame 1 hand skin tone, fingers, and sleeve/cuff appearance";
  }
  const isShirtless = /\b(?:shirtless|bare[- ]chest(?:ed)?|bare[- ]torso|no\s+shirt)\b/i.test(combined);
  const headOrBiometricRe =
    /\b(?:years?[- ]old|Caucasian|Korean[- ]American|African[- ]American|Hispanic|Asian|Latino|Latina|European|Middle[- ]Eastern|man|woman|male|female|person|guy|lady|boy|girl|tall|height|build|frame|shouldered|posture|expression|demeanor|gaze|eyes?|irises?|iris|brows?|eyebrows?|eyelashes?|hair|hairline|ponytail|bun|clip|bangs|strands|face|facial|features?|cheekbones?|cheeks?|chin|jaw|jawline|lips?|mouth|nose|ears?|neck|throat|forehead|stubble|beard|mustache|sideburns|glasses|spectacles|headset|headphones)\b/i;
  const heightNumRe = /\b\d'\d{1,2}"?|\b\d{2,3}\s*cm\b/i;
  const limbRelevantRe =
    /\b(?:skin|complexion|freckled?|freckles|pale|olive|tan(?:ned)?|bronzed?|sleeves?|cuffs?|forearms?|wrists?|hands?|knuckles|fingers?|palm|nails?|rings?|wedding\s+band|band|watches?|bracelets?|gloves?|mittens?|cardigan|jacket|coat|sweater|blouse|shirt|trench|blazer|hoodie|top|boots?|shoes?|loafers?|heels?|sneakers?|socks?|trousers|slacks|pants|jeans|sweatpants|bruising\s+on\s+(?:hand|wrist|forearm)|scar\s+on\s+(?:hand|wrist|forearm)|tattoo)\b/i;

  const clauses = combined
    .split(/[,;\n.]+/)
    .map((c) => c.trim())
    .filter(Boolean);

  const kept: string[] = [];
  if (isShirtless) {
    kept.push("bare hand and bare forearm (shirtless, no shirt sleeve)");
  }
  for (const clause of clauses) {
    if (headOrBiometricRe.test(clause) || heightNumRe.test(clause)) continue;
    if (!limbRelevantRe.test(clause)) continue;
    if (/\b(?:shirtless|bare\s+chest|ribcage|sternum|seatbelt\s+bruising)\b/i.test(clause)) continue;
    if (!kept.some((k) => k.toLowerCase() === clause.toLowerCase())) {
      kept.push(clause);
    }
  }
  if (kept.length === 0) {
    return "matching Frame 1 hand skin tone, fingers, and sleeve/cuff appearance";
  }
  return kept.join(", ");
}

export function sanitizeSafetyTriggerSynopsisText(text: string): string {
  if (!text) return text;
  return text
    .replace(
      /\bat\s+the\s+scene\s+of\s+the\s+murder\b/gi,
      "in the investigation",
    )
    .replace(
      /\bof\s+a\s+murdered\s+collector's\s+estate\b/gi,
      "of the collector's estate",
    )
    .replace(/\bhomicide\s+lieutenant\b/gi, "veteran detective")
    .replace(/\bcrime\s+scene\b/gi, "downstairs room")
    .replace(
      /\bfrom\s+the\s+downstairs\s+room\s+downstairs\b/gi,
      "from the hallway",
    )
    .replace(/\bwhere\s+police\s+tape\s+glints\b/gi, "in the hallway")
    .replace(/\bconfident\s+in\s+his\s+alibi\b/gi, "composed and steady")
    .replace(
      /\bdefending\s+his\s+1982\s+Bordeaux\s+alibi\b/gi,
      "discussing his 1982 Bordeaux vintage",
    )
    .replace(
      /\busing\s+disarming\s+folksy\s+humility\s+to\s+bait\s+Julian's\s+sommelier\s+vanity\s+until\s+the\s+physics\s+of\s+decanting\s+wine\s+traps\s+Julian\s+in\s+the\s+investigation\b/gi,
      "discussing vintage wine and the physics of decanting with Julian",
    )
    .replace(
      /\btraps\s+([A-Z][a-zA-Z0-9_]*)\s+in\s+the\s+investigation\b/gi,
      "concludes the discussion with $1",
    )
    .replace(/\b(?:murdered|murder)\b/gi, "investigation");
}

export function resolveCharacterEyelinePitch(
  charId: string,
  shot: DirectorShot,
  metaEntry?: {
    posture?: string;
    partner_vertical_direction?: string;
    [key: string]: any;
  },
): {
  verticalDirection: "upward" | "downward" | "level";
  partnerId?: string;
  selfPosture: "seated" | "standing";
  partnerPosture?: "seated" | "standing";
} {
  const shotPostures = shot.character_postures || {};
  const rawSelfPosture =
    metaEntry?.posture ||
    shotPostures[charId] ||
    shotPostures[String(charId).toUpperCase()] ||
    "standing";
  const selfIsSeated = /\b(?:sit|sitting|seated)\b/i.test(
    String(rawSelfPosture),
  );
  const selfPosture: "seated" | "standing" = selfIsSeated
    ? "seated"
    : "standing";

  const partnerId = Object.keys(shotPostures).find(
    (k) => k.toUpperCase() !== String(charId).toUpperCase(),
  );
  const rawPartnerPosture = partnerId ? shotPostures[partnerId] : undefined;
  const partnerIsSeated =
    rawPartnerPosture !== undefined
      ? /\b(?:sit|sitting|seated)\b/i.test(String(rawPartnerPosture))
      : undefined;
  const partnerPosture: "seated" | "standing" | undefined =
    partnerIsSeated === undefined
      ? undefined
      : partnerIsSeated
        ? "seated"
        : "standing";

  if (
    metaEntry?.partner_vertical_direction === "upward" ||
    (selfPosture === "seated" && partnerPosture === "standing")
  ) {
    return {
      verticalDirection: "upward",
      partnerId,
      selfPosture,
      partnerPosture: partnerPosture || "standing",
    };
  }
  if (
    metaEntry?.partner_vertical_direction === "downward" ||
    (selfPosture === "standing" && partnerPosture === "seated")
  ) {
    return {
      verticalDirection: "downward",
      partnerId,
      selfPosture,
      partnerPosture: partnerPosture || "seated",
    };
  }
  return { verticalDirection: "level", partnerId, selfPosture, partnerPosture };
}

export function buildCharacterActingPrompt(
  char: DirectorCharacter,
  shot: DirectorShot,
  metaEntry?: { screen_side?: string; posture?: string; [key: string]: any },
  visibleCharacterCount = 1,
  options?: { isMeasuredOrSlowStyle?: boolean },
): string {
  const parts: string[] = [];
  const name = char.id;
  const sideLabel = metaEntry?.screen_side
    ? ` (on screen ${metaEntry.screen_side})`
    : "";
  const hasDialogue = hasDirectorSpeakableDialogue(shot.dialogue);
  const isSilentListener = hasDialogue && shot.dialogue!.speaker_id !== name;
  const isPropInsert =
    shot.shot_type === "INSERT" ||
    Boolean(shot.subject?.toUpperCase().includes("PROP"));
  const rawZ = metaEntry?.camera_local?.z_local ?? metaEntry?.z_local;
  const isWideOrDistant =
    shot.shot_type === "WS" ||
    shot.shot_type === "MWS" ||
    shot.shot_type === "MS" ||
    shot.shot_type === "2S" ||
    (typeof shot.lens_mm === "number" && shot.lens_mm <= 35) ||
    (typeof rawZ === "number" && Math.abs(rawZ) >= 2.0);

  if (char.acting_profile) {
    let profileText = isSilentListener
      ? sanitizeSilentListenerActingText(char.acting_profile)
      : stripVocalProfileFromActingText(char.acting_profile);
    if (!isPropInsert) {
      profileText = sanitizeUnheldTabletopVesselText(profileText);
    }
    parts.push(`— ${name}${sideLabel}: ${profileText}`);
  } else {
    const engine = char.engine ? `Engine: ${char.engine}.` : "";
    let rawTics = char.tics
      ? isSilentListener
        ? sanitizeSilentListenerActingText(char.tics)
        : char.tics
      : "";
    if (!isPropInsert && rawTics)
      rawTics = sanitizeUnheldTabletopVesselText(rawTics);
    const tics = rawTics ? `Tics: ${rawTics}.` : "";
    let rawMask = char.mask_crack
      ? isSilentListener
        ? sanitizeSilentListenerActingText(char.mask_crack)
        : char.mask_crack
      : "";
    if (!isPropInsert && rawMask)
      rawMask = sanitizeUnheldTabletopVesselText(rawMask);
    const mask = rawMask ? `Crack: ${rawMask}.` : "";
    const habits = [engine, tics, mask].filter(Boolean).join(" ");
    if (habits) parts.push(`— ${name}${sideLabel}: ${habits}`);
  }

  const effectiveLookDir = resolveCharacterLookDirection(
    name,
    shot,
    metaEntry,
    visibleCharacterCount,
  );
  const pitchInfo = resolveCharacterEyelinePitch(name, shot, metaEntry);
  const partnerName = pitchInfo.partnerId || "their conversation partner";
  const verticalPitchPhrase =
    pitchInfo.verticalDirection === "upward"
      ? ` with chin and eye gaze angled slightly UPWARD (~10° elevation) from their seated height toward standing ${partnerName}'s face`
      : pitchInfo.verticalDirection === "downward"
        ? ` with head and eye gaze angled slightly DOWNWARD (~10° depression) from their standing height toward seated ${partnerName}'s face`
        : "";
  const partnerScope =
    visibleCharacterCount > 1
      ? `across the room locking gaze directly onto ${partnerName}'s face in-frame${verticalPitchPhrase}`
      : `off-camera (~20°–30° past the camera lens) at ${partnerName}${verticalPitchPhrase}`;
  const eyelineClause =
    effectiveLookDir === "frame_left"
      ? ` — EYELINE LOCKED 3/4 LEFT: head, nose, and eye gaze remain strictly directed toward the LEFT (to ${name}'s own anatomical right) looking ${partnerScope}; NEVER turn eyes or head to look into the camera lens`
      : effectiveLookDir === "frame_right"
        ? ` — EYELINE LOCKED 3/4 RIGHT: head, nose, and eye gaze remain strictly directed toward the RIGHT (to ${name}'s own anatomical left) looking ${partnerScope}; NEVER turn eyes or head to look into the camera lens`
        : "";

  if (isWideOrDistant) {
    parts.push(
      `— GAZE & HEAD ORIENTATION for ${name}${sideLabel}: steady head posture and natural conversational focus at full-room distance${eyelineClause}.`,
    );
  } else {
    parts.push(
      `— EYE LIFE for ${name}${sideLabel}: continuous natural ocular movement — micro-saccades leading head turns, phased blinking (lazy blink -> quick double-blink -> hard reset-blink), wet living eyes with visible catch-lights${eyelineClause}.`,
    );
  }

  const stakesScore = shot.reaction_stakes?.score ?? 0;
  const isReactionOrClimaxMoment =
    stakesScore >= 6 ||
    shot.power_status === "cornered" ||
    shot.dramatic_role === "reaction" ||
    shot.dramatic_role === "resolution" ||
    shot.dramatic_role === "pivot" ||
    shot.dramatic_role === "climax";

  if (isReactionOrClimaxMoment) {
    const rawCrackDesc =
      char.mask_crack ||
      "Sudden micro-freeze of all physical business, guarded eyes locking with suppressed tension";
    let crackDesc = isSilentListener
      ? sanitizeSilentListenerActingText(rawCrackDesc)
      : rawCrackDesc;
    if (!isPropInsert) crackDesc = sanitizeUnheldTabletopVesselText(crackDesc);
    parts.push(
      `— INTERRUPTED BUSINESS & REACTION STATE for ${name}${sideLabel}: ${crackDesc}. All casual idle business STOPS IMMEDIATELY; eyes remain wide open, alert, and locked in tense assessment.`,
    );
  } else if (char.business_default) {
    let bizText = isSilentListener
      ? sanitizeSilentListenerActingText(char.business_default)
      : char.business_default;
    if (!isPropInsert) bizText = sanitizeUnheldTabletopVesselText(bizText);
    parts.push(
      `— PHYSICAL BUSINESS for ${name}${sideLabel}: ${bizText}. If dramatic line or event lands, interrupt this action mid-motion as dramatic punctuation.`,
    );
  }

  if (hasDialogue) {
    if (shot.dialogue!.speaker_id === name) {
      const speakerEmotion = shot.dialogue?.emotion?.trim();
      const isMeasuredOrSlow =
        options?.isMeasuredOrSlowStyle ??
        isMeasuredOrSlowDeliveryStyle(shot.dialogue?.gemini_style);
      const speakerEmotionClause = speakerEmotion
        ? isMeasuredOrSlow
          ? ` with expressive ${speakerEmotion} delivery and natural conversational energy (never monotone)`
          : ` with expressive ${speakerEmotion} delivery and brisk conversational energy (never slow or monotone)`
        : "";
      if (isWideOrDistant) {
        parts.push(
          `— SPEECH ROLE for ${name}${sideLabel}: ACTIVE ON-SCREEN SPEAKER (in full-room medium-wide scale at their fixed position — maintain Frame 1 body scale at consistent full-room proportions). Visibly articulates the spoken dialogue from first word to last word with natural jaw, lip, and head movement once${speakerEmotionClause}, then closes lips.${eyelineClause}`,
        );
      } else {
        parts.push(
          `— SPEECH ROLE for ${name}${sideLabel}: ACTIVE ON-SCREEN SPEAKER. Visibly articulates the entire spoken dialogue from first word to last word with natural jaw, lip, and tongue movement once${speakerEmotionClause}, then closes lips.${eyelineClause}`,
        );
      }
    } else {
      parts.push(
        `— SPEECH ROLE for ${name}${sideLabel}: SILENT LISTENER (0 SPOKEN WORDS). Mouth, lips, jaw, and throat MUST remain completely closed and motionless throughout the entire shot; NEVER animate ${name} speaking or mouthing any words.`,
      );
    }
  } else if (!isPropInsert) {
    parts.push(
      `— SILENT PERFORMANCE RESTRAINT for ${name}${sideLabel}: composed, restrained stillness with lips softly closed and jaw completely relaxed; zero speech, zero phantom mouthing, zero theatrical mugging — convey subtext solely through subtle gaze focus and micro-posture.`,
    );
  }

  return parts.join("\n");
}

export function buildDirectorVideoPrompt(
  shot: DirectorShot,
  scene: DirectorScene,
  sequence: DirectorSequence,
  options?: {
    videoModel?: VideoModel | string;
    useInlineDialogueTags?: boolean;
    hasMidFrame?: boolean;
    hasEndFrame?: boolean;
    charactersInFrame?: Array<{ character_id: string; [key: string]: any }>;
    midCharactersInFrame?: Array<{ character_id: string; [key: string]: any }>;
    endCharactersInFrame?: Array<{ character_id: string; [key: string]: any }>;
    lensMm?: number;
    propsInFrame?: Array<{
      prop_id?: string;
      id?: string;
      screen_side?: string;
      [key: string]: any;
    }>;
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
    offscreenCharacterDirections?: Record<
      string,
      { screen_edge?: string; posture?: string }
    >;
  },
): string {
  const sections: string[] = [];
  const videoModel = options?.videoModel;
  const hasMidFrame = options?.hasMidFrame ?? false;
  const hasEndFrame = options?.hasEndFrame ?? false;
  const isMiniMax =
    videoModel &&
    (videoModel === VideoModel.MINIMAX_H3 ||
      isMiniMaxH3Model(videoModel as VideoModel) ||
      (videoModel as string) === "minimax-h3");
  const isLTX25 =
    videoModel &&
    (videoModel === VideoModel.LTX_2_5 ||
      isLTX25Model(videoModel as VideoModel) ||
      (videoModel as string) === "ltx-2.5");
  const isOmni =
    videoModel &&
    (isGeminiOmniModel(videoModel as VideoModel) ||
      String(videoModel).includes("gemini-omni"));
  const duration = shot.target_duration_seconds || 3.0;
  const durationStr = duration.toFixed(2);
  const propIdSet = new Set(
    (sequence?.props || []).map((p) => p.id.toUpperCase()),
  );
  const isPropInsertShot =
    shot.shot_type === "INSERT" ||
    shot.shot_type === "ECU" ||
    Boolean(shot.subject && propIdSet.has(shot.subject.toUpperCase())) ||
    Boolean(shot.subject?.toUpperCase().includes("PROP")) ||
    Boolean(shot.subject?.toUpperCase().includes("LUGGAGE"));

  // [MULTI-IMAGE FRAME ALIGNMENT INSTRUCTIONS]
  if (isMiniMax) {
    sections.push(
      `How the reference pictures align with the target video — Picture 1 aligns with the 0.00-second mark of the target video; Picture 2 aligns with the ${durationStr}-second mark of the target video.\n\n[INSTRUCTIONS]\nCreate a 16x9 high-fidelity cinematic production video clip.`,
    );
  } else if ((isLTX25 || isOmni || !videoModel) && hasMidFrame && hasEndFrame) {
    sections.push(
      `Use the provided start image as the first frame, the middle image as the midpoint keyframe, and the provided end image as the final frame anchor.\n\n[INSTRUCTIONS]\nCreate a 16x9 high-fidelity cinematic production video clip.`,
    );
  } else if ((isLTX25 || isOmni) && hasEndFrame) {
    sections.push(
      `Use the provided start image as the first frame and the provided end image as the final frame anchor.\n\n[INSTRUCTIONS]\nCreate a 16x9 high-fidelity cinematic production video clip.`,
    );
  }

  // Resolve characters visible in this shot
  let visibleCharacters = sequence.characters || [];
  let isZeroCharacters = false;
  let visibleCharIds: Set<string> | null = null;
  let validCharsInFrame: Array<{ character_id: string; [key: string]: any }> =
    [];
  const inFrameMap = new Map<string, any>();

  if (options?.charactersInFrame && Array.isArray(options.charactersInFrame)) {
    validCharsInFrame = filterVisibleCharactersInFrame(
      options.charactersInFrame,
      shot.shot_type,
    );

    if (validCharsInFrame.length === 0) {
      isZeroCharacters = true;
      visibleCharacters = [];
      visibleCharIds = new Set();
    } else {
      visibleCharIds = new Set(validCharsInFrame.map((c) => c.character_id));
      visibleCharacters = (sequence.characters || []).filter((c) =>
        visibleCharIds!.has(c.id),
      );
      for (const entry of validCharsInFrame) {
        if (entry?.character_id) {
          inFrameMap.set(entry.character_id, entry);
        }
      }
    }
  }

  const rawInteractingIds: string[] =
    isPropInsertShot && Array.isArray(shot.interacting_characters)
      ? shot.interacting_characters
          .map((c: string) => String(c || "").trim().toUpperCase())
          .filter(Boolean)
      : [];
  const interactingCharIds: string[] =
    rawInteractingIds.length > 0
      ? filterActiveLimbInteractingCharacters(
          rawInteractingIds,
          String(shot.visual_details || ""),
          (sequence.characters || []).map((c) => c.id),
        )
      : [];
  const interactingCharacters = interactingCharIds
    .map((cid: string) =>
      (sequence.characters || []).find(
        (c) => String(c.id || "").trim().toUpperCase() === cid,
      ),
    )
    .filter((c): c is NonNullable<typeof c> => Boolean(c));
  const hasLimbInteraction =
    isZeroCharacters && interactingCharacters.length > 0;

  const hasSpeakableDialogue = hasDirectorSpeakableDialogue(shot.dialogue);
  const activeSpeakerId = hasSpeakableDialogue
    ? shot.dialogue!.speaker_id
    : undefined;
  const isSpeakerVisible = hasSpeakableDialogue
    ? isDialogueSpeakerVisibleInShot(
        shot,
        sequence,
        options?.charactersInFrame && Array.isArray(options.charactersInFrame)
          ? validCharsInFrame
          : undefined,
      )
    : false;
  const hasOnScreenDialogue = hasSpeakableDialogue && isSpeakerVisible;
  const isInterior = isInteriorSceneOrLocation(scene, sequence);

  const beatWs = scene?.world_states?.find((ws) => ws.beat_id === shot.beat);
  const endBeatWs =
    shot.end_beat && shot.end_beat !== shot.beat
      ? scene?.world_states?.find((ws) => ws.beat_id === shot.end_beat)
      : undefined;
  const endBeatBlocking =
    shot.end_beat && shot.end_beat !== shot.beat
      ? scene?.relational_blocking?.beats?.find(
          (b) => b.beat_id === shot.end_beat,
        )
      : undefined;
  const shotIdx = (scene?.shots || []).findIndex(
    (s) => s.shot_id === shot.shot_id,
  );
  const hasCrossBeatTransition = Boolean(
    shot.end_beat && shot.end_beat !== shot.beat,
  );
  const firstBeatIdx = shot.beat
    ? (scene?.shots || []).findIndex(
        (s) => s.beat === shot.beat || s.end_beat === shot.beat,
      )
    : -1;
  const firstPrimaryBeatIdx = shot.beat
    ? (scene?.shots || []).findIndex((s) => s.beat === shot.beat)
    : -1;
  const isOpeningShotOfBeat =
    !hasCrossBeatTransition &&
    (shotIdx <= 0 ||
      firstBeatIdx === shotIdx ||
      firstPrimaryBeatIdx === shotIdx);
  const nextShotOpensEndBeat =
    hasCrossBeatTransition &&
    shotIdx >= 0 &&
    shotIdx + 1 < (scene?.shots || []).length &&
    (scene.shots[shotIdx + 1].beat === shot.end_beat ||
      scene.shots[shotIdx + 1].end_beat === shot.end_beat);

  // 1. SCENE CONTEXT (purely visual/location framing — no narrative plot synopsis)
  const allCharacterIds = (sequence?.characters || []).map((c) => c.id);
  const locId = scene?.location_id || "main_location";
  const locObj = (sequence?.locations || []).find((l) => l.id === locId);
  const locationLabel = (scene?.location_id || locObj?.name || "the room")
    .replace(/_S_/gi, "'s ")
    .replace(/_/g, " ")
    .toLowerCase()
    .replace(/(?:^|\s)\S/g, (ch) => ch.toUpperCase());
  const normalizeCastDnaText = (raw: string): string =>
    sanitizeSafetyTriggerSynopsisText(raw)
      .replace(/\.\s*,\s*/g, ". ")
      .replace(
        /\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck\s*\/\s*ears?\b/gi,
        "worn on head over ears",
      );
  const formatLimbEntryEdge = (cid: string): string => {
    const rawEdge =
      options?.offscreenCharacterDirections?.[cid]?.screen_edge ||
      options?.offscreenCharacterDirections?.[cid.toUpperCase()]?.screen_edge;
    return rawEdge
      ? `${String(rawEdge).trim().toLowerCase().replace(/_/g, "-")} edge`
      : "outer frame edge";
  };
  const inferLimbHandednessFromEdge = (cid: string): "left" | "right" | null => {
    const rawEdge =
      options?.offscreenCharacterDirections?.[cid]?.screen_edge ||
      options?.offscreenCharacterDirections?.[cid.toUpperCase()]?.screen_edge;
    if (!rawEdge) return null;
    const normalized = String(rawEdge).replace(/_/g, " ");
    if (/\bleft\b/i.test(normalized)) return "left";
    if (/\bright\b/i.test(normalized)) return "right";
    return null;
  };

  const charCountHeader = hasLimbInteraction
    ? `[MACRO PROP & LIMB INSERT — 0 FULL BODIES / FACES; LIMBS ONLY: ${interactingCharacters.map((c) => c.id).join(", ")}]`
    : isZeroCharacters
      ? `EXACT 0 HUMANS IN FRAME`
      : `EXACT ${visibleCharacters.length} CHARACTER${visibleCharacters.length === 1 ? "" : "S"} — NO DUPLICATES: ${visibleCharacters.map((c) => c.id).join(", ")}`;
  const cleanSceneContext = hasLimbInteraction
    ? `Macro prop & hand/limb interaction in ${locationLabel}`
    : isZeroCharacters
      ? `Pure still-life close-up in ${locationLabel} with zero human presence`
      : `${isInterior ? "Interior" : "Exterior"} ${locationLabel} scene`;
  sections.push(`SCENE CONTEXT
${charCountHeader}. ${cleanSceneContext}. Single continuous ${durationStr}-second shot, real time, no cuts.`);

  // 2. ACTIVE REFERENCES / [CAST_FIXED]
  const refLines: string[] = [];
  if (hasLimbInteraction) {
    const limbInventoryLines = interactingCharacters
      .map((c) => {
        const dnaText = extractLimbOnlyDnaSummary(
          normalizeCastDnaText(c.dna_prompt || ""),
          (c as any).wardrobe,
        );
        const entryEdge = formatLimbEntryEdge(c.id);
        const handedness =
          interactingCharacters.length === 1
            ? inferLimbHandednessFromEdge(c.id)
            : null;
        const limbLabel = handedness
          ? `single ${handedness} hand/limb entering from ${entryEdge}`
          : `limb entering from ${entryEdge}`;
        return `- ${c.id} (${limbLabel}): ${dnaText}`;
      })
      .join("\n");
    refLines.push(
      `[CHARACTER LIMB INVENTORY]\n${limbInventoryLines}\nSTRICT REQUIREMENT: Only the listed character limb(s) (hands, fingers, sleeve cuffs, or boots as framed in Frame 1) appear in this macro insert — NEVER introduce faces, heads, necks, or full bodies into frame.`,
    );
  } else if (isZeroCharacters) {
    refLines.push(
      `[CHARACTER INVENTORY: 0 HUMANS IN FRAME]\nNo human characters are visible in this camera framing. Do not depict any people, faces, heads, or silhouettes.`,
    );
  } else {
    const castLines = visibleCharacters
      .map((c) => {
        const details = [
          c.sex ? `Sex: ${c.sex}` : "",
          c.age ? `Age: ${c.age}` : "",
          c.dna_prompt ? normalizeCastDnaText(c.dna_prompt) : "",
        ]
          .filter(Boolean)
          .join(", ");
        return `- ${c.id}: ${details || normalizeCastDnaText(c.dna_prompt || "")}.`;
      })
      .join("\n");
    refLines.push(
      `[CAST_FIXED]\n${castLines}\nSTRICT REQUIREMENT: Maintain each character's race, age, hairstyle, face shape, clothing color.`,
    );

    const isLtxTarget = String(options?.videoModel || "")
      .toLowerCase()
      .includes("ltx");
    if (!isLtxTarget) {
      for (const c of visibleCharacters) {
        const details = [
          c.sex ? `${c.sex}` : "",
          c.age ? `in their ${c.age}` : "",
          c.dna_prompt ? sanitizeSafetyTriggerSynopsisText(c.dna_prompt) : "",
        ]
          .filter(Boolean)
          .join(", ");
        refLines.push(
          `@${c.id.toLowerCase()} for character reference — ${details}. 100% matches the reference.`,
        );
      }
    }
  }
  const rawLocDesc =
    locObj?.location_prompt || locationLabel || "cinematic interior";
  const locDesc = buildFrustumScopedLocationDescription(
    rawLocDesc,
    isInterior,
    options,
  );
  if (
    !String(options?.videoModel || "")
      .toLowerCase()
      .includes("ltx")
  ) {
    refLines.push(
      `@loc_${locId.toLowerCase()} for location reference — take only the space and the texture: ${locDesc}. Do not use as a starting frame, do not inherit the composition, angle, or grade.`,
    );
  }

  if (
    !String(options?.videoModel || "")
      .toLowerCase()
      .includes("ltx") &&
    (shot.shot_type === "INSERT" ||
      shot.subject?.toUpperCase().includes("PROP"))
  ) {
    for (const prop of sequence?.props || []) {
      if (
        new RegExp(`\\b${prop.id}\\b`, "i").test(shot.visual_details || "") ||
        shot.subject?.toUpperCase().includes(prop.id.toUpperCase())
      ) {
        refLines.push(
          `@prop_${prop.id.toLowerCase()} for prop reference — ${prop.prompt}.`,
        );
      }
    }
  }
  sections.push(`ACTIVE REFERENCES\n${refLines.join("\n")}`);

  // 3. LOCATION MAP (GEO SPATIAL LAYOUT)
  const geoLayout = generateGeoSpatialLayout(scene, sequence, options);
  sections.push(`LOCATION MAP\n${geoLayout}`);

  // 4. FIRST FRAME AND SPATIAL BLOCKING
  let hasActiveWalkTransition = false;
  const midInFrameMap = new Map<string, any>();
  if (
    options?.midCharactersInFrame &&
    Array.isArray(options.midCharactersInFrame)
  ) {
    for (const entry of options.midCharactersInFrame) {
      if (entry?.character_id) midInFrameMap.set(entry.character_id, entry);
    }
  }
  const endInFrameMap = new Map<string, any>();
  if (
    options?.endCharactersInFrame &&
    Array.isArray(options.endCharactersInFrame)
  ) {
    for (const entry of options.endCharactersInFrame) {
      if (entry?.character_id) endInFrameMap.set(entry.character_id, entry);
    }
  }
  const blockingLines: string[] = hasLimbInteraction
    ? (() => {
        if (interactingCharacters.length === 1) {
          const singleChar = interactingCharacters[0];
          const entryEdge = formatLimbEntryEdge(singleChar.id);
          const handedness = inferLimbHandednessFromEdge(singleChar.id);
          const handDesc = handedness
            ? `single ${handedness} hand/limb (${entryEdge})`
            : `single interacting limb (${entryEdge})`;
          const handLockClause = handedness
            ? `keep ONLY this single ${handedness} hand at the ${entryEdge}; NEVER introduce a second or opposite hand or describe a new hand reaching into frame.`
            : `keep ONLY this single limb at the ${entryEdge}; NEVER introduce a second or opposite hand or describe a new hand reaching into frame.`;
          return [
            `Frame 1 establishes the tight macro prop plate with ONLY ${singleChar.id}'s ${handDesc} already resting at the prop in Frame 1 — ${handLockClause}`,
            `Preserve the exact Frame 1 limb count, handedness, and entry edge throughout the shot with subtle natural finger/skin steadiness; no additional hands, faces, heads, or torsos enter the frame.`,
          ];
        }
        return [
          `Frame 1 establishes the tight macro prop plate with ONLY ${interactingCharacters.map((c) => `${c.id}'s single interacting limb (${formatLimbEntryEdge(c.id)})`).join(" and ")} already positioned at the prop per the start image.`,
          `Preserve the exact Frame 1 limb count, handedness, and entry edge throughout the shot with subtle natural finger/skin steadiness; no additional hands, faces, heads, or torsos enter the frame.`,
        ];
      })()
    : isZeroCharacters
      ? [
          `The first visible frame is a pure still-life composition containing 0 human characters, 0 hands, and 0 fingers.`,
          `No human bodies, arms, hands, fingers, or sleeves are present in Frame 1 or enter the frame at any point during the shot.`,
        ]
      : [
          `The first visible frame already contains all required characters in their correct positions.`,
          `No empty establishing frame. No delayed character reveal. The spatial relationship is readable immediately in frame one.`,
        ];
  if (!isZeroCharacters) {
    for (const c of visibleCharacters) {
      const metaEntry = inFrameMap.get(c.id);
      const posture = (
        metaEntry?.posture ||
        shot.character_postures?.[c.id] ||
        "standing"
      ).replace(/_/g, " ");
      const screenSide = metaEntry?.screen_side
        ? `on screen ${metaEntry.screen_side}`
        : "";
      const sanitizedMetaFacing = metaEntry?.facing_direction
        ? String(metaEntry.facing_direction)
            .replace(
              /\bfacing\s+front-left\s+towards\s+camera\b/gi,
              "angled 3/4 toward the left edge of the frame / to the character's own right, looking off-camera left",
            )
            .replace(
              /\bfacing\s+front-right\s+towards\s+camera\b/gi,
              "angled 3/4 toward the right edge of the frame / to the character's own left, looking off-camera right",
            )
            .replace(
              /\bfacing\s+forward\s+towards\s+camera\s*(?:\(frontal\s+view\))?/gi,
              "frontal torso view (gaze directed off-axis — NOT looking into the camera lens)",
            )
        : "";
      const resolvedLookDir = resolveCharacterLookDirection(
        c.id,
        shot,
        metaEntry,
        visibleCharacters.length,
      );
      const pitchInfo = resolveCharacterEyelinePitch(c.id, shot, metaEntry);
      const partnerName = pitchInfo.partnerId || "their conversation partner";
      const pitchClause =
        pitchInfo.verticalDirection === "upward"
          ? `, with chin and gaze angled slightly UPWARD (~10° elevation) toward standing ${partnerName}'s face`
          : pitchInfo.verticalDirection === "downward"
            ? `, with head and gaze angled slightly DOWNWARD (~10° depression) toward seated ${partnerName}'s face`
            : "";
      const lookDir =
        visibleCharacters.length > 1 && sanitizedMetaFacing
          ? sanitizedMetaFacing
          : resolvedLookDir === "frame_left"
            ? `three-quarter front-left (angled toward the left / to ${c.id}'s own anatomical right, ${visibleCharacters.length > 1 ? `looking left across the room locking gaze onto ${partnerName}'s face` : `tight conversational off-axis eyeline ~20°–30° past the left side of the camera lens looking off-camera left at ${partnerName}`}${pitchClause} — NEVER looking into the camera lens)`
            : resolvedLookDir === "frame_right"
              ? `three-quarter front-right (angled toward the right / to ${c.id}'s own anatomical left, ${visibleCharacters.length > 1 ? `looking right across the room locking gaze onto ${partnerName}'s face` : `tight conversational off-axis eyeline ~20°–30° past the right side of the camera lens looking off-camera right at ${partnerName}`}${pitchClause} — NEVER looking into the camera lens)`
              : sanitizedMetaFacing
                ? `${sanitizedMetaFacing}${pitchClause}`
                : shot.look_direction
                  ? `looking ${shot.look_direction.replace(/_/g, " ")}${pitchClause}`
                  : "facing scene action";
      const rawZ = metaEntry?.camera_local?.z_local ?? metaEntry?.z_local;
      const isStaticMultiWideOrOts =
        visibleCharacters.length >= 2 &&
        ["WS", "MWS", "2S", "OTS"].includes(
          (shot.shot_type || "").toUpperCase(),
        ) &&
        !hasEndFrame;
      const zDist =
        typeof rawZ === "number"
          ? isStaticMultiWideOrOts && Math.abs(rawZ) >= 3.0
            ? `(${Math.abs(rawZ).toFixed(1)}m from camera — distant background figure at their small Frame-1 scale; keep the closer foreground on screen ${metaEntry?.screen_side || "left/right"} completely empty and unobstructed with no additional foreground figure)`
            : `(${Math.abs(rawZ).toFixed(1)}m from camera)`
          : "";
      const poseMeta = resolvePosePromptMetadata(
        resolveCharacterPoseId(
          c.id,
          shot,
          metaEntry,
          findWorldStateActor(beatWs, c.id),
        ),
      );
      const roleTag = hasSpeakableDialogue
        ? hasOnScreenDialogue && c.id === activeSpeakerId
          ? "[ACTIVE ON-SCREEN SPEAKER]"
          : "[SILENT LISTENER — LIPS CLOSED]"
        : "";
      const details = [
        screenSide,
        posture,
        poseMeta ? `pose: ${poseMeta.label}` : "",
        lookDir,
        zDist,
        roleTag,
      ]
        .filter(Boolean)
        .join(", ");
      const midEntry = midInFrameMap.get(c.id);
      const endEntry = endInFrameMap.get(c.id);
      const cStartActor = findWorldStateActor(beatWs, c.id);
      const cEndActor =
        findWorldStateActor(endBeatWs, c.id) ||
        findBeatBlockingActor(endBeatBlocking, c.id);
      const canUseIntraBeatWalk =
        isOpeningShotOfBeat &&
        ((shot.camera_movement || "static").trim().toLowerCase() !== "static" ||
          posture.toLowerCase().includes("walk") ||
          Boolean(options?.endCharactersInFrame));
      const cStartZone = cEndActor
        ? cStartActor?.zone || cEndActor?.start_zone
        : canUseIntraBeatWalk
          ? cStartActor?.start_zone
          : cStartActor?.zone;
      const cEndZone = cEndActor ? cEndActor.zone : cStartActor?.zone;
      const hasExplicitZonePair = Boolean(cStartZone && cEndZone);
      const isCharacterWalking = hasExplicitZonePair
        ? cStartZone!.toLowerCase() !== cEndZone!.toLowerCase()
        : Boolean(
            hasMidFrame &&
            hasEndFrame &&
            midEntry &&
            endEntry &&
            (midEntry.screen_side !== metaEntry?.screen_side ||
              endEntry.screen_side !== metaEntry?.screen_side) &&
            posture.toLowerCase().includes("stand"),
          );
      const endPostureCand = String(
        endEntry?.posture ||
          cEndActor?.posture ||
          (canUseIntraBeatWalk ? cStartActor?.posture : undefined) ||
          posture,
      ).toLowerCase();
      const startIsSit = /\b(sit|seat)/i.test(posture);
      const startIsStand = /\bstand/i.test(posture);
      const endIsSit = /\b(sit|seat)/i.test(endPostureCand);
      const endIsStand = /\bstand/i.test(endPostureCand);
      const isSitToStand = startIsSit && endIsStand;
      const isStandToSit = startIsStand && endIsSit;
      const midSide = midEntry?.screen_side
        ? `on screen ${midEntry.screen_side}`
        : "in center";
      const midFace = midEntry?.facing_direction || "angled toward camera";
      const midZ =
        typeof (midEntry?.camera_local?.z_local ?? midEntry?.z_local) ===
        "number"
          ? `(${Math.abs(midEntry!.camera_local?.z_local ?? midEntry!.z_local).toFixed(1)}m from camera)`
          : "";
      const endSide = endEntry?.screen_side
        ? `on screen ${endEntry.screen_side}`
        : "";
      const endFace = endEntry?.facing_direction || "";
      const endZ =
        typeof (endEntry?.camera_local?.z_local ?? endEntry?.z_local) ===
        "number"
          ? `(${Math.abs(endEntry!.camera_local?.z_local ?? endEntry!.z_local).toFixed(1)}m from camera)`
          : "";
      const endZoneLabel = cEndZone ? ` at ${cEndZone.replace(/_/g, " ")}` : "";
      if (isSitToStand) {
        hasActiveWalkTransition = true;
        if (hasMidFrame && hasEndFrame && midEntry && endEntry) {
          if (
            nextShotOpensEndBeat &&
            cStartZone &&
            cEndZone &&
            cStartZone.toLowerCase() !== cEndZone.toLowerCase()
          ) {
            blockingLines.push(
              `— ${c.id}: Frame 1 (0.0s): ${details} -> Midpoint Keyframe (${(duration / 2).toFixed(1)}s): rising from the chair in an intermediate half-standing posture ${midSide}, ${midFace}${midZ ? `, ${midZ}` : ""} -> Final Frame (${durationStr}s): standing upright beside the chair at ${cStartZone.replace(/_/g, " ")} ${[endSide, endFace, endZ].filter(Boolean).join(", ")}.`,
            );
          } else {
            blockingLines.push(
              `— ${c.id}: Frame 1 (0.0s): ${details} -> Midpoint Keyframe (${(duration / 2).toFixed(1)}s): rising from the chair and stepping out into the open floor ${midSide}, ${midFace}${midZ ? `, ${midZ}` : ""} -> Final Frame (${durationStr}s): standing upright${endZoneLabel} ${[endSide, endFace, endZ].filter(Boolean).join(", ")}.`,
            );
          }
        } else {
          blockingLines.push(
            `— ${c.id}: Frame 1 (0.0s): ${details} -> rises smoothly from the chair to stand upright${endZoneLabel} by the final frame (${durationStr}s).`,
          );
        }
      } else if (isStandToSit) {
        hasActiveWalkTransition = true;
        if (hasMidFrame && hasEndFrame && midEntry && endEntry) {
          blockingLines.push(
            `— ${c.id}: Frame 1 (0.0s): ${details} -> Midpoint Keyframe (${(duration / 2).toFixed(1)}s): stepping up beside the chair and bending knees to lower into the seat ${midSide}, ${midFace}${midZ ? `, ${midZ}` : ""} -> Final Frame (${durationStr}s): seated comfortably in the chair${endZoneLabel} ${[endSide, endFace, endZ].filter(Boolean).join(", ")}.`,
          );
        } else {
          blockingLines.push(
            `— ${c.id}: Frame 1 (0.0s): ${details} -> steps beside the chair and lowers smoothly into a seated posture${endZoneLabel} by the final frame (${durationStr}s).`,
          );
        }
      } else if (
        hasMidFrame &&
        hasEndFrame &&
        midEntry &&
        endEntry &&
        isCharacterWalking &&
        posture.toLowerCase().includes("stand")
      ) {
        hasActiveWalkTransition = true;
        blockingLines.push(
          `— ${c.id}: Frame 1 (0.0s): ${details} -> Midpoint Keyframe (${(duration / 2).toFixed(1)}s): walking in active stride ${midSide}, ${midFace}${midZ ? `, ${midZ}` : ""} -> Final Frame (${durationStr}s): arriving${endZoneLabel} ${[endSide, endFace, endZ].filter(Boolean).join(", ")}.`,
        );
      } else if (
        posture.toLowerCase().includes("sit") ||
        posture.toLowerCase().includes("seat")
      ) {
        blockingLines.push(
          `— ${c.id}: ${details} (remains seated stationary in their starting seat throughout the entire shot — do NOT move, walk, or duplicate ${c.id}).`,
        );
      } else if (
        hasExplicitZonePair &&
        !isCharacterWalking &&
        posture.toLowerCase().includes("stand")
      ) {
        blockingLines.push(
          `— ${c.id}: ${details} (remains standing stationary in place at ${cEndZone!.replace(/_/g, " ")} throughout the entire shot with grounded, motionless feet).`,
        );
      } else {
        blockingLines.push(`— ${c.id}: ${details}.`);
      }
    }
    if (inFrameMap.size > 0) {
      blockingLines.push(
        `STRICT SPATIAL LOCK: The 3D viewport screen positions above (left/right/center, posture, and depth) match Frame 1 and OVERRIDE any conflicting left/right or foreground/midground claims in the raw action text.`,
      );
    }
  }
  sections.push(
    `FIRST FRAME AND SPATIAL BLOCKING\n${blockingLines.join("\n")}`,
  );

  // 5. FORMAT MODE
  sections.push(
    `FORMAT MODE\nSingle continuous take, ${durationStr} seconds, 16x9 widescreen, real time, no cuts, no speed ramps.`,
  );

  // 6. OPTICS
  const effectiveLensMm = options?.lensMm ?? shot.lens_mm;
  const isWideTwoShotOts =
    shot.shot_type === "OTS" &&
    visibleCharacters.length >= 2 &&
    typeof effectiveLensMm === "number" &&
    effectiveLensMm <= 24;
  const effectiveShotType = isWideTwoShotOts ? "2S" : shot.shot_type;
  const fovDeg = resolveShotFovDeg(effectiveLensMm, effectiveShotType);
  const fovPrompt = formatOpticsPrompt(fovDeg, effectiveShotType);
  const shotScale = effectiveShotType
    ? isWideTwoShotOts
      ? "Wide two-shot framing"
      : `${effectiveShotType} framing`
    : "cinematic framing";
  sections.push(
    `OPTICS\n${fovDeg}° diagonal field of view, ${shotScale}. ${fovPrompt}.`,
  );

  // 7. CAMERA
  const movement = shot.camera_movement || "static";
  const speedInfo = cameraMovementToPhysicalSpeed(movement);
  const speedStr =
    speedInfo.speedKmh > 0 ? ` at ${speedInfo.speedKmh} km/h` : "";
  const angle = shot.angle ? ` Camera angle: ${shot.angle}.` : "";
  sections.push(
    `CAMERA\nCinematic camera movement: ${movement}${speedStr}.${angle} Physical camera operator on shadow side. No digital jitter, no random shake.`,
  );

  // 8. ACTION TIMING
  const timingBlocks: string[] = [];
  let cleanAction = reconcileVisualDetailsScreenSides(
    (shot.visual_details || "").trim(),
    validCharsInFrame,
  );
  if (isWideTwoShotOts) {
    cleanAction = cleanAction
      .replace(
        /\bOver-the-shoulder\s+shot\s+(?:past|from\s+behind)\s+/gi,
        "Wide two-shot with ",
      )
      .replace(/\bover-the-shoulder\b/gi, "two-shot");
  }
  if (isZeroCharacters && !hasLimbInteraction) {
    cleanAction = sanitizeZeroCharacterPropActionText(
      cleanAction,
      allCharacterIds,
    );
  } else if (!isPropInsertShot) {
    cleanAction = sanitizeUnheldTabletopVesselText(cleanAction);
    if (Array.isArray(options?.propsInFrame) && options.propsInFrame.length === 0) {
      cleanAction = sanitizeUnrenderedPropBusinessText(cleanAction);
    }
    if (visibleCharIds && visibleCharIds.size > 0) {
      for (const cid of allCharacterIds) {
        if (!visibleCharIds.has(cid)) {
          const escaped = cid.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
          cleanAction = cleanAction.replace(
            new RegExp(
              `,?\\s*(?:while|as)\\s+${escaped}\\s+(?:watches|observes|listens|stands|sits)\\b[^.]*`,
              "gi",
            ),
            "",
          );
        }
      }
    }
  }
  if (shot.dialogue?.text) {
    cleanAction = cleanAction
      .replace(
        new RegExp(
          `"?${shot.dialogue.text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}"?`,
          "gi",
        ),
        "",
      )
      .trim();
    const clauses = shot.dialogue.text
      .split(/(?<=[.!?])\s+/)
      .map((s) => s.trim())
      .filter((s) => s.length >= 6);
    for (const clause of clauses) {
      cleanAction = cleanAction
        .replace(
          new RegExp(
            `"?${clause.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}"?`,
            "gi",
          ),
          "",
        )
        .trim();
    }
  }
  if (!cleanAction)
    cleanAction =
      "The subject maintains presence and dramatic tension in the frame.";

  const endCharIdSet =
    options?.endCharactersInFrame && Array.isArray(options.endCharactersInFrame)
      ? new Set(
          options.endCharactersInFrame.map((ec) =>
            typeof ec === "string" ? ec : ec.character_id,
          ),
        )
      : undefined;

  const resolveCharacterWalkExitSide = (
    charId: string,
  ): "left" | "right" | undefined => {
    const metaEntry = inFrameMap.get(charId);
    const startSide = metaEntry?.screen_side;
    const facingDir = String(metaEntry?.facing_direction || "").toLowerCase();
    const exitsFrame = endCharIdSet ? !endCharIdSet.has(charId) : false;
    const endEntry = endInFrameMap.get(charId);
    if (
      exitsFrame ||
      (!endEntry &&
        (startSide === "left" || startSide === "right") &&
        facingDir.includes(startSide))
    ) {
      return startSide === "right" ||
        (!startSide && facingDir.includes("right"))
        ? "right"
        : "left";
    }
    return undefined;
  };

  // Inject explicit cross-zone walk transitions when a visible character changes zones between shot.beat and shot.end_beat
  // (or within shot.beat via start_zone -> zone on the opening shot of the beat) without a posture change (e.g. MILLER walking from sideboard_zone to archway_zone in shot_026)
  let hasActiveSitToStand = false;
  let hasActiveStandToSit = false;
  if (
    !isZeroCharacters &&
    (hasCrossBeatTransition ||
      isOpeningShotOfBeat ||
      Boolean(options?.endCharactersInFrame)) &&
    (beatWs ||
      endBeatWs ||
      endBeatBlocking ||
      Boolean(options?.endCharactersInFrame))
  ) {
    const walkTransitions: string[] = [];
    for (const c of visibleCharacters) {
      const startActor = findWorldStateActor(beatWs, c.id);
      const endActor =
        findWorldStateActor(endBeatWs, c.id) ||
        findBeatBlockingActor(endBeatBlocking, c.id);
      const startZone = endActor
        ? startActor?.zone || endActor?.start_zone
        : startActor?.start_zone;
      const endZone = endActor ? endActor.zone : startActor?.zone;
      const startPosture = (
        inFrameMap.get(c.id)?.posture ||
        shot.character_postures?.[c.id] ||
        startActor?.posture ||
        "standing"
      ).toLowerCase();
      const endPosture = (
        endInFrameMap.get(c.id)?.posture ||
        endActor?.posture ||
        startActor?.posture ||
        startPosture
      ).toLowerCase();
      const startIsSit = /\b(sit|seat)/i.test(startPosture);
      const startIsStand = /\bstand/i.test(startPosture);
      const endIsSit = /\b(sit|seat)/i.test(endPosture);
      const endIsStand = /\bstand/i.test(endPosture);
      const samePosture =
        (startIsStand && endIsStand) ||
        (startIsSit && endIsSit) ||
        startPosture === endPosture;
      const fromLabel = startZone ? startZone.replace(/_/g, " ") : "the chair";
      const toLabel = endZone
        ? endZone.replace(/_/g, " ")
        : "the target position";
      if (startIsSit && endIsStand) {
        hasActiveWalkTransition = true;
        hasActiveSitToStand = true;
        if (
          nextShotOpensEndBeat &&
          startZone &&
          endZone &&
          startZone.toLowerCase() !== endZone.toLowerCase()
        ) {
          if (!/\b(rises?|stands?\s+up)\b/i.test(cleanAction)) {
            walkTransitions.push(
              `During the shot, ${c.id} leans forward slightly, pushes up from the chair at the ${fromLabel}, and rises smoothly to stand upright beside the chair.`,
            );
          }
        } else if (!/\b(rises?|stands?\s+up)\b/i.test(cleanAction)) {
          walkTransitions.push(
            `During the shot, ${c.id} rises smoothly from the chair at the ${fromLabel}, steps out into the open floor, and walks to stand upright at the ${toLabel}.`,
          );
        }
      } else if (startIsStand && endIsSit) {
        hasActiveWalkTransition = true;
        hasActiveStandToSit = true;
        if (!/\b(sits?\s+down|lowers?|seated)\b/i.test(cleanAction)) {
          walkTransitions.push(
            `During the shot, ${c.id} walks smoothly from the ${fromLabel} to the side of the chair at the ${toLabel}, bends knees at the midpoint, and lowers smoothly into a seated posture in the chair.`,
          );
        }
      } else if (
        samePosture &&
        startZone &&
        endZone &&
        startZone.toLowerCase() !== endZone.toLowerCase()
      ) {
        hasActiveWalkTransition = true;
        const exitSide = resolveCharacterWalkExitSide(c.id);
        if (exitSide) {
          const oppSide = exitSide === "left" ? "right" : "left";
          walkTransitions.push(
            `During the shot, ${c.id} (starting on screen ${exitSide}) walks forward to the ${exitSide} and exits completely off the ${exitSide} edge of the frame toward the ${toLabel} (do NOT turn or walk to the ${oppSide} across the frame).`,
          );
        } else if (
          !new RegExp(`\\bwalks?\\b.*\\b${toLabel.split(" ")[0]}\\b`, "i").test(
            cleanAction,
          )
        ) {
          walkTransitions.push(
            `During the shot, ${c.id} walks smoothly from the ${fromLabel} to the ${toLabel}.`,
          );
        }
      }
    }
    if (walkTransitions.length > 0) {
      cleanAction = `${cleanAction.replace(/\.$/, "")}. ${walkTransitions.join(" ")}`;
    }
  }

  let cleanIntent = shot.dramatic_intent
    ? reconcileVisualDetailsScreenSides(shot.dramatic_intent, validCharsInFrame)
    : "";
  if (isZeroCharacters && !hasLimbInteraction && cleanIntent) {
    cleanIntent = sanitizeZeroCharacterPropActionText(
      cleanIntent,
      allCharacterIds,
    );
  }
  if (isWideTwoShotOts && cleanIntent) {
    cleanIntent = cleanIntent
      .replace(
        /\banchoring\s+the\s+frame\s+on\s+\w+'s\s+shoulder\b/gi,
        "framing both characters across the room",
      )
      .replace(/\bover-the-shoulder\b/gi, "two-shot");
  }
  const dramaticIntent = cleanIntent ? ` Dramatic intent: ${cleanIntent}.` : "";
  const dialogueWordCount = hasOnScreenDialogue
    ? stripGeminiInlineTags(shot.dialogue?.text || "")
        .replace(/\(.*?\)/g, "")
        .trim()
        .split(/\s+/)
        .filter(Boolean).length
    : 0;
  const useImmediateDialogueOnset =
    hasOnScreenDialogue && (Boolean(isOmni) || dialogueWordCount >= 4);
  const speechEndStr = Math.max(1.5, duration - 0.6).toFixed(1);
  const rawDialogueEmotion = shot.dialogue?.emotion?.trim();
  const useInlineTags =
    options?.useInlineDialogueTags ??
    supportsGeminiInlineDialogueTags(options?.videoModel);
  const delivery = hasOnScreenDialogue
    ? resolveGeminiDialogueDelivery(shot.dialogue, {
        useInlineTags,
        videoModel: options?.videoModel,
      })
    : { text: "", style: "", hasInlineTags: false };
  const deliveryStyle = delivery.style.trim();
  const isMeasuredOrSlowStyle = isMeasuredOrSlowDeliveryStyle(deliveryStyle);
  const actionEmotionClause = rawDialogueEmotion
    ? isMeasuredOrSlowStyle
      ? ` with ${rawDialogueEmotion} emotional intensity at a natural real-time conversational tempo`
      : ` with ${rawDialogueEmotion} emotional intensity at a brisk, natural conversational tempo`
    : isMeasuredOrSlowStyle
      ? " at a natural real-time conversational tempo"
      : " at a brisk, natural conversational tempo";

  if (hasActiveSitToStand && hasMidFrame && hasEndFrame) {
    const midTimeStr = (duration / 2).toFixed(1);
    timingBlocks.push(
      `0.0–${durationStr}s — Continuous sit-to-stand transition (NO initial static hold, NO abrupt posture pop): Starting immediately at 0.0s, ${cleanAction.replace(/\.$/, "")}, shifting weight forward and rising from the chair through the intermediate rising midpoint keyframe at ${midTimeStr}s (angled toward the camera, never turning back to the camera) before settling upright into the standing final frame anchor at ${durationStr}s.${dramaticIntent}`,
    );
  } else if (hasActiveStandToSit && hasMidFrame && hasEndFrame) {
    const midTimeStr = (duration / 2).toFixed(1);
    timingBlocks.push(
      `0.0–${durationStr}s — Continuous walk and stand-to-sit transition (NO initial static hold, NO abrupt posture pop): Starting immediately at 0.0s, ${cleanAction.replace(/\.$/, "")}, walking to the side of the chair and bending knees to lower smoothly through the midpoint keyframe at ${midTimeStr}s (angled toward the camera/desk) before settling comfortably into the seated final frame anchor at ${durationStr}s.${dramaticIntent}`,
    );
  } else if (hasActiveWalkTransition && hasMidFrame && hasEndFrame) {
    const midTimeStr = (duration / 2).toFixed(1);
    timingBlocks.push(
      `0.0–${durationStr}s — Continuous walk and smooth frontal turn (NO initial static hold, NO back-to-camera spin): Starting immediately at 0.0s, ${cleanAction.replace(/\.$/, "")} at an unhurried, natural indoor walking pace (2.5 km/h) with continuous alternating footsteps, passing smoothly through the midpoint keyframe position at ${midTimeStr}s before arriving at the destination and smoothly pivoting open toward the camera (from 3/4 front-left through frontal to 3/4 front-right, never turning back to the camera) to settle into the final frame anchor at ${durationStr}s facing the other character.${dramaticIntent}`,
    );
  } else if (hasActiveWalkTransition) {
    timingBlocks.push(
      `0.0–${durationStr}s — Continuous unbroken walk from Frame 1 (NO initial static hold, NO end-of-walk spin): Starting immediately at 0.0s, ${cleanAction.replace(/\.$/, "")} at an unhurried, natural indoor walking pace (2.5 km/h) with continuous alternating footsteps across the entire ${durationStr}s shot while maintaining a consistent body orientation aligned with the direction of travel.${dramaticIntent}`,
    );
  } else if (useImmediateDialogueOnset && hasMidFrame && hasEndFrame) {
    const midTimeStr = (duration / 2).toFixed(1);
    timingBlocks.push(
      `0.0–${speechEndStr}s — Immediate dialogue delivery from Frame 1 (NO initial silent hold): Starting immediately at 0.0s, ${cleanAction.replace(/\.$/, "")}, visibly articulating the spoken line from the first word through the final word${actionEmotionClause} while passing smoothly through the midpoint keyframe position at ${midTimeStr}s.${dramaticIntent}`,
    );
    timingBlocks.push(
      `${speechEndStr}–${durationStr}s — Post-speech cushion: The speaker finishes the final word by ${speechEndStr}s, closes their lips completely, and settles into the final frame anchor at ${durationStr}s so the dialogue is never cut off.`,
    );
  } else if (useImmediateDialogueOnset) {
    timingBlocks.push(
      `0.0–${speechEndStr}s — Immediate dialogue delivery from Frame 1 (NO initial silent hold): Starting immediately at 0.0s, ${cleanAction.replace(/\.$/, "")}, visibly articulating the spoken line from the first word through the final word${actionEmotionClause} (completing the line at natural real-time speaking speed without dragging or slowing down syllables).${dramaticIntent}`,
    );
    timingBlocks.push(
      `${speechEndStr}–${durationStr}s — Post-speech cushion: The speaker finishes the final word by ${speechEndStr}s, closes their lips completely, and holds a composed silent expression through ${durationStr}s so the dialogue is never cut off.`,
    );
  } else if (hasMidFrame && hasEndFrame) {
    timingBlocks.push(
      `0.0–1.0s — Initial hold: subject positions locked, spatial arrangement clearly established.`,
    );
    const midTimeStr = (duration / 2).toFixed(1);
    timingBlocks.push(
      `1.0–${durationStr}s — ${cleanAction.replace(/\.$/, "")}, passing smoothly through the midpoint keyframe position at ${midTimeStr}s before settling into the final frame anchor at ${durationStr}s.${dramaticIntent}`,
    );
  } else {
    timingBlocks.push(
      `0.0–1.0s — Initial hold: subject positions locked, spatial arrangement clearly established.`,
    );
    timingBlocks.push(
      `1.0–${durationStr}s — ${cleanAction.replace(/\.$/, "")}.${dramaticIntent}`,
    );
  }
  if (hasOnScreenDialogue && activeSpeakerId) {
    if (visibleCharacters.length > 1) {
      const speakerChar = visibleCharacters.find(
        (c) => c.id === activeSpeakerId,
      );
      const speakerIdentity = formatCharacterSpatialIdentity(
        speakerChar,
        inFrameMap.get(activeSpeakerId),
      );
      const listeners = visibleCharacters
        .filter((c) => c.id !== activeSpeakerId)
        .map((c) => {
          const idDesc = formatCharacterSpatialIdentity(
            c,
            inFrameMap.get(c.id),
          );
          return idDesc ? `${c.id} (${idDesc})` : c.id;
        })
        .join(" and ");
      timingBlocks.push(
        `SPEAKER & LISTENER SPATIAL LOCK: ONLY ${activeSpeakerId}${speakerIdentity ? ` (${speakerIdentity})` : ""} speaks and moves their lips/jaw during this shot (speaking all clauses of the line from start to finish without conversational turn-taking). ${listeners} remains a silent listener with mouth, jaw, and lips completely closed and motionless throughout the entire ${durationStr}s shot.`,
      );
    }
    timingBlocks.push(
      `SINGLE-UTTERANCE LOCK: Do NOT quote or split dialogue words inside ACTION TIMING. The spoken line is delivered ONCE and ONLY ONCE as specified in the AUDIO section, after which the speaker keeps their lips closed.`,
    );
  } else if (hasSpeakableDialogue && !isSpeakerVisible && !isZeroCharacters) {
    const listeners = visibleCharacters
      .map((c) => {
        const idDesc = formatCharacterSpatialIdentity(c, inFrameMap.get(c.id));
        return idDesc ? `${c.id} (${idDesc})` : c.id;
      })
      .join(" and ");
    timingBlocks.push(
      `SILENT LISTENER LOCK: ${listeners} listens silently with mouth, jaw, and lips completely closed and motionless throughout the entire ${durationStr}s shot. No character in frame speaks or mouths any words.`,
    );
  }
  // 8.5 Optional beat-by-beat physical choreography cue for locomotion/posture transitions
  const hasChoreographyCue =
    hasActiveWalkTransition ||
    hasActiveSitToStand ||
    hasActiveStandToSit ||
    hasEndFrame ||
    Object.values(shot.character_postures || {}).some((p) =>
      /\b(?:walk|walking|->|transitions?)\b/i.test(String(p || "")),
    );
  if (hasChoreographyCue && !isZeroCharacters) {
    timingBlocks.push(
      `Physical Choreography: Break locomotion and posture changes into grounded biomechanical beats (foot plants -> weight shifts through hips -> torso pivots cleanly -> continuous stride -> settle into final stance).`,
    );
  }

  sections.push(`ACTION TIMING\n${timingBlocks.join("\n")}`);

  // 9. PHYSICS
  const dryInteriorPhysics = isInterior
    ? ` DRY SEALED INTERIOR: Completely dry indoor air and sealed interior space — zero falling rain, zero water droplets, zero mist, and zero weather precipitation inside the room.`
    : "";
  sections.push(
    `PHYSICS\nGravity, mass, and inertia respected throughout. Realistic weight transfer, contact shadows, authentic cloth drape, and natural ground pressure. No floating objects.${dryInteriorPhysics}`,
  );

  // 10. LIGHTING
  const todText = `${scene?.time_of_day || ""} ${scene?.slug || ""} ${sequence?.metadata?.time_of_day || ""}`;
  const isNightOrDusk = /\b(?:NIGHT|DUSK|EVENING|MIDNIGHT)\b/i.test(todText);
  const nightExposureGuardrail = isNightOrDusk
    ? ` NIGHT EXPOSURE LOCK: Preserve deep, rich unlit shadows lit solely by motivated practical sources (lamps, sconces, cool doorway/street spill) — avoid flat flash-lit fill or bright even auto-exposure.`
    : "";
  sections.push(
    `LIGHTING\nSingle motivated lighting logic: directional key light creating soft chiaroscuro and shadow-side camera framing. No flat front light, no beauty fill, no studio wash.${nightExposureGuardrail}`,
  );

  // 11. AUDIO
  // Off-screen voice-over dialogue is synthesized via a dedicated TTS+VC audio pipeline and muxed in ShotAssembler;
  // never pass off-screen dialogue text to the video diffusion model, as joint audio-video models bind speech to
  // visible listener faces or foreground props.
  const audioLines: string[] = [`Diegetic environmental SFX only.`];
  if (hasOnScreenDialogue) {
    const speaker = shot.dialogue!.speaker_id;
    const speakerChar = (sequence?.characters || []).find(
      (c) => c.id === speaker,
    );
    const voiceProfile = sanitizeVoiceProfileDescription(
      speakerChar?.voice_profile,
    );
    const speakerSpatialDesc = formatCharacterSpatialIdentity(
      speakerChar,
      inFrameMap.get(speaker),
    );
    const speakerLabel = speakerSpatialDesc
      ? `${speaker} (${speakerSpatialDesc})`
      : speaker;
    const isMultiChar = visibleCharacters.length > 1;
    const spokenLineText = normalizeMultiCharDialogueText(
      delivery.text,
      isMultiChar,
    );
    const emotionText = shot.dialogue?.emotion?.trim();
    const paceSpec = isMeasuredOrSlowStyle
      ? "pace: natural real-time conversational tempo"
      : "pace: brisk, natural conversational tempo";
    const vocalSpec = (() => {
      if (!emotionText && !deliveryStyle) {
        return `(vocal timbre: ${voiceProfile})`;
      }
      const styleIncludesEmotion = Boolean(
        emotionText &&
          deliveryStyle &&
          deliveryStyle.toLowerCase().includes(emotionText.toLowerCase()),
      );
      const specParts = [`vocal timbre: ${voiceProfile}`];
      if (emotionText && !styleIncludesEmotion) {
        specParts.push(`emotional tone: ${emotionText}`);
      }
      if (deliveryStyle) {
        specParts.push(`delivery style: ${deliveryStyle}`);
      }
      specParts.push(paceSpec);
      return `(${specParts.join("; ")})`;
    })();
    const emotionRequirement = emotionText
      ? isMeasuredOrSlowStyle
        ? ` with expressive ${emotionText} vocal inflection, dynamic pitch variation, and authentic emotional energy at a natural real-time conversational tempo (never flat or monotone)`
        : ` with expressive ${emotionText} vocal inflection, dynamic pitch variation, and authentic emotional energy at a brisk, natural real-time conversational tempo (never slow, flat, or monotone)`
      : "";
    audioLines.push(`[AUDIO & ON-SCREEN SPEECH]`);
    audioLines.push(
      `The on-screen character ${speakerLabel} is the SOLE active speaker on-camera ${vocalSpec}, speaking directly with visible, natural mouth, lip, and jaw movement synchronized to their continuous spoken line: "${spokenLineText}".`,
    );
    if (isMultiChar) {
      const silentListeners = visibleCharacters
        .filter((c) => c.id !== speaker)
        .map((c) => {
          const desc = formatCharacterSpatialIdentity(c, inFrameMap.get(c.id));
          return desc ? `${c.id} (${desc})` : c.id;
        })
        .join(" and ");
      const silentIds = visibleCharacters
        .filter((c) => c.id !== speaker)
        .map((c) => c.id)
        .join(" or ");
      audioLines.push(
        `STRICT MULTI-CHARACTER LIP-SYNC LOCK (NO CONVERSATIONAL TURN-TAKING): ONLY ${speakerLabel} moves their mouth and articulates speech for the ENTIRE line from the first word through the final word (including all clauses after any comma or pause). ${silentListeners} is listening silently and MUST keep their mouth and lips completely closed and jaw motionless throughout the entire shot — NEVER hand off the second half of the sentence to ${silentIds}, and NEVER animate ${silentIds} speaking ${speaker}'s dialogue.`,
      );
    }
    audioLines.push(
      `SINGLE-UTTERANCE LOCK: ${speaker} speaks this exact line ONCE and ONLY ONCE from start to finish, then closes their lips and holds silence for any remaining duration. Do NOT repeat any sentence, clause, or phrase.`,
    );
    audioLines.push(
      `STRICT REQUIREMENT: ${speaker} must visibly articulate the words on-camera with natural mouth movement and living eye catch-lights${emotionRequirement}. Maintain natural pacing. Silent characters keep lips and jaw completely motionless. No singing, and no closed-mouth speech. No music.`,
    );
  } else {
    audioLines.push(
      `[AUDIO]\nNo dialogue. There is no spoken audio in this shot. Ambient room tone only.`,
    );
  }
  audioLines.push(
    `STRICT REQUIREMENT: Environmental SFX only. NO background score, NO music.`,
  );
  sections.push(`AUDIO\n${audioLines.join("\n")}`);

  // 12. CHARACTER ACTING & EYE LIFE
  if (!isZeroCharacters) {
    const actingBlocks: string[] = [];
    for (const c of visibleCharacters) {
      actingBlocks.push(
        buildCharacterActingPrompt(
          c,
          shot,
          inFrameMap.get(c.id),
          visibleCharacters.length,
          { isMeasuredOrSlowStyle },
        ),
      );
    }
    sections.push(`CHARACTER ACTING & EYE LIFE\n${actingBlocks.join("\n\n")}`);
  }

  // 13. PROP & POSTURE RESTRICTIONS
  if (isPropInsertShot || isZeroCharacters) {
    const limbChars =
      interactingCharacters.length > 0
        ? interactingCharacters
        : !isZeroCharacters
          ? (sequence.characters || [])
              .filter((c) =>
                new RegExp(`\\b${c.id}\\b`, "i").test(shot.visual_details || ""),
              )
              .slice(0, 1)
          : [];
    if (limbChars.length > 0) {
      const charSpecs = limbChars
        .map((c) => {
          const limbSummary = extractLimbOnlyDnaSummary(
            normalizeCastDnaText(c.dna_prompt || ""),
            (c as any).wardrobe,
          );
          return `- ${c.id} (entering from ${formatLimbEntryEdge(c.id)}): ${limbSummary}`;
        })
        .join("\n");
      sections.push(`[PROP INTERACTION & LIMB RESTRICTION]
The interacting character limb(s):
${charSpecs}
STRICT REQUIREMENT: Only the listed character limb(s) (hand/fingers/sleeve or footwear when floor-level) matching their exact wardrobe may enter from their designated frame edge to interact with the prop.
STRICT REQUIREMENT: DO NOT generate, walk, or composite any faces, heads, or full-body human figures into the tight macro insert framing.`);
    } else {
      sections.push(`[PROP INSERT MACRO FRAMING]
STRICT REQUIREMENT: This is a tight macro still-life insert framing focused purely on the stationary prop with 0 human bodies, 0 hands, and 0 fingers in frame. Do not generate, introduce, or animate any human hands, fingers, sleeves, arms, or extraneous people anywhere in the shot.`);
    }
  }

  const heldLockLines: string[] = [];
  if (!isZeroCharacters && beatWs) {
    for (const c of visibleCharacters) {
      const cWs = findWorldStateActor(beatWs, c.id);
      const rawHeldIds = Array.isArray(cWs?.props_held) ? cWs.props_held : [];
      // Filter out tabletop vessels (wine glasses, decanters, bottles, candles) in non-insert character shots
      // because 3D character mannequins are rendered with empty hands while vessels sit on the table/sideboard.
      // When the 3D viewport explicitly reports `propsInFrame: []`, suppress held props so we don't
      // contradict SURFACE & EMPTY-HAND LOCK.
      const heldIds = isPropInsertShot
        ? rawHeldIds
        : Array.isArray(options?.propsInFrame) && options.propsInFrame.length === 0
          ? []
          : rawHeldIds.filter(
              (pid) =>
                !/(?:^|_)(?:GLASS|DECANTER|BOTTLE|CANDLE|CHALICE|GOBLET|PENLIGHT|FLASHLIGHT|PENCIL|PEN|NOTEPAD|NOTEBOOK|MAGNIFYING)(?:$|_)/i.test(
                  pid,
                ),
            );
      if (heldIds.length > 0) {
        const specs = heldIds
          .map((pid) => {
            const pDef = (sequence.props || []).find(
              (p) => p.id.toUpperCase() === pid.toUpperCase(),
            );
            return pDef ? `${pDef.id} (${pDef.prompt})` : pid;
          })
          .join("; ");
        heldLockLines.push(
          `- ${c.id} holds ONLY [${specs}]. Do NOT conjure any wine glass, crystal decanter, or bottle in ${c.id}'s hands unless already gripped in Frame 1.`,
        );
      } else {
        const poseMeta = resolvePosePromptMetadata(
          resolveCharacterPoseId(c.id, shot, inFrameMap.get(c.id), cWs),
        );
        const charPostureRaw = String(
          inFrameMap.get(c.id)?.posture ||
            shot.character_postures?.[c.id] ||
            cWs?.posture ||
            "standing",
        ).toLowerCase();
        const isCharSeated = /\b(?:sit|sitting|seated)\b/.test(charPostureRaw);
        heldLockLines.push(
          poseMeta
            ? `- ${c.id} has EMPTY HANDS maintaining their Frame-1 pose (${poseMeta.label}${poseMeta.description ? ` — ${poseMeta.description}` : ""}) without conjuring any unscripted props.`
            : isCharSeated
              ? `- ${c.id} has EMPTY HANDS resting naturally in their lap or on the nearest furniture surface (NEVER floating or held suspended in mid-air).`
              : `- ${c.id} has EMPTY HANDS resting naturally at their sides (or out of frame below the chest).`,
        );
      }
      if (/\b(?:headphones?|headset)\b/i.test(c.dna_prompt || "")) {
        heldLockLines.push(
          `- HEADGEAR & HEADPHONE PLACEMENT LOCK (${c.id}): ${c.id}'s studio headphones/headset remain firmly worn in place on their head over their ears throughout the entire shot (NEVER sliding down, duplicating, or resting around the neck).`,
        );
      }
    }
  }
  if (!isPropInsertShot && !isZeroCharacters) {
    const anyVisiblePosed = visibleCharacters.some((c) =>
      Boolean(
        resolveCharacterPoseId(
          c.id,
          shot,
          inFrameMap.get(c.id),
          findWorldStateActor(beatWs, c.id),
        ),
      ),
    );
    const allVisibleSeated =
      visibleCharacters.length > 0 &&
      visibleCharacters.every((c) => {
        const p = String(
          inFrameMap.get(c.id)?.posture ||
            shot.character_postures?.[c.id] ||
            findWorldStateActor(beatWs, c.id)?.posture ||
            "",
        ).toLowerCase();
        return /\b(?:sit|sitting|seated)\b/.test(p);
      });
    heldLockLines.push(
      anyVisiblePosed
        ? `- SURFACE & EMPTY-HAND LOCK: All visible props and furniture surfaces remain untouched and stationary. Characters keep both hands completely empty while preserving their Frame-1 posed arm and hand positions throughout this shot.`
        : allVisibleSeated
          ? `- SURFACE & EMPTY-HAND LOCK: All visible props and furniture surfaces remain untouched and stationary. Seated characters keep both hands completely empty and resting naturally in their lap or on the nearest support surface (never floating in mid-air) throughout this shot.`
          : `- SURFACE & EMPTY-HAND LOCK: All visible props remain untouched and stationary on the room surfaces. Characters keep both hands completely empty and relaxed at their sides throughout this shot.`,
    );
  }
  const isWideRoomShotForLampLock = ["WS", "MWS", "2S", "OTS"].includes(
    (shot.shot_type || "").toUpperCase(),
  );
  heldLockLines.push(
    isWideRoomShotForLampLock
      ? `- BACKGROUND SET & PROP LOCK: Keep background walls, framed artwork, lighting fixtures, and all room furniture and surfaces 100% locked to Frame 1.`
      : `- BACKGROUND SET & PROP LOCK: Keep background walls, framed artwork, and all room furniture and surfaces 100% locked to Frame 1.`,
  );
  heldLockLines.push(
    `- FRAME-1 OBJECT PERMANENCE LOCK: Every visible surface, prop, and background area remains 100% identical to Frame 1 throughout the entire shot. ONLY the exact objects already visible in Frame 1 are present in the scene; empty surfaces remain completely empty, clear, and unobstructed.`,
  );
  sections.push(
    `[HELD PROP & SET CONTINUITY LOCK]\n${heldLockLines.join("\n")}`,
  );

  if (!isZeroCharacters) {
    const postureMap: Record<string, string> = {};
    if (shot.character_postures) {
      for (const [charId, pos] of Object.entries(shot.character_postures)) {
        if (!visibleCharIds || visibleCharIds.has(charId)) {
          postureMap[charId] = pos;
        }
      }
    }
    if (
      options?.charactersInFrame &&
      Array.isArray(options.charactersInFrame)
    ) {
      for (const c of options.charactersInFrame) {
        if (
          c.character_id &&
          c.posture &&
          (!visibleCharIds || visibleCharIds.has(c.character_id))
        ) {
          postureMap[c.character_id] = c.posture;
        }
      }
    }

    const entries = Object.entries(postureMap);
    if (entries.length > 0) {
      let hasPostureTransition = false;
      const postureLines = entries
        .map(([charId, posture]) => {
          const p = posture.toLowerCase().replace(/_/g, " ");
          const startActor = findWorldStateActor(beatWs, charId);
          const endActor =
            findWorldStateActor(endBeatWs, charId) ||
            findBeatBlockingActor(endBeatBlocking, charId);
          const canUseIntraBeatStartZone =
            isOpeningShotOfBeat &&
            ((shot.camera_movement || "static").trim().toLowerCase() !==
              "static" ||
              p.includes("walk") ||
              Boolean(options?.endCharactersInFrame));
          const endPostureRaw =
            endInFrameMap.get(charId)?.posture ||
            endActor?.posture ||
            (canUseIntraBeatStartZone ? startActor?.posture : undefined);
          const startZone = endActor
            ? startActor?.zone || endActor?.start_zone
            : canUseIntraBeatStartZone
              ? startActor?.start_zone
              : undefined;
          const endZone = endActor ? endActor.zone : startActor?.zone;
          const endP = endPostureRaw
            ? endPostureRaw.toLowerCase().replace(/_/g, " ")
            : p;
          const startIsSit = /\b(sit|seat)/i.test(p);
          const startIsStand = /\bstand/i.test(p);
          const endIsSit = /\b(sit|seat)/i.test(endP);
          const endIsStand = /\bstand/i.test(endP);

          if (startIsSit && endIsStand) {
            hasPostureTransition = true;
            if (
              nextShotOpensEndBeat &&
              startZone &&
              endZone &&
              startZone.toLowerCase() !== endZone.toLowerCase()
            ) {
              return `- ${charId}: Starts ${p} in Frame 1 at ${startZone.replace(/_/g, " ")} and rises to ${endP} in place beside his chair by the final frame (remains at ${startZone.replace(/_/g, " ")} without walking across the room in this shot).`;
            }
            return `- ${charId}: Starts ${p} in Frame 1${startZone ? ` at ${startZone.replace(/_/g, " ")}` : ""}, rises smoothly from the chair through the midpoint keyframe, and steps out to finish ${endP} upright${endZone ? ` at ${endZone.replace(/_/g, " ")}` : ""} by the final frame.`;
          }
          if (startIsStand && endIsSit) {
            hasPostureTransition = true;
            return `- ${charId}: Starts ${p} in Frame 1${startZone ? ` at ${startZone.replace(/_/g, " ")}` : ""}, walks to the side of the chair and bends knees at the midpoint keyframe, and lowers smoothly to finish ${endP}${endZone ? ` in the chair at ${endZone.replace(/_/g, " ")}` : ""} by the final frame.`;
          }
          if (endPostureRaw && endP !== p) {
            hasPostureTransition = true;
            if (
              nextShotOpensEndBeat &&
              startZone &&
              endZone &&
              startZone.toLowerCase() !== endZone.toLowerCase()
            ) {
              return `- ${charId}: Starts ${p} in Frame 1 at ${startZone.replace(/_/g, " ")} and rises to ${endP} in place beside his chair by the final frame (remains at ${startZone.replace(/_/g, " ")} without walking across the room in this shot).`;
            }
            return `- ${charId}: Starts ${p} in Frame 1 and transitions to ${endP}${endZone ? ` toward ${endZone.replace(/_/g, " ")}` : ""} by the final frame.`;
          }
          if (
            startZone &&
            endZone &&
            startZone.toLowerCase() !== endZone.toLowerCase()
          ) {
            hasPostureTransition = true;
            const exitSide = resolveCharacterWalkExitSide(charId);
            if (exitSide) {
              const oppSide = exitSide === "left" ? "right" : "left";
              return `- ${charId}: Starts ${p} on screen ${exitSide} at ${startZone.replace(/_/g, " ")} in Frame 1, walks forward to the ${exitSide}, and exits completely off the ${exitSide} edge of the frame toward ${endZone.replace(/_/g, " ")} (do NOT turn or walk to the ${oppSide}).`;
            }
            return `- ${charId}: Starts ${p} at ${startZone.replace(/_/g, " ")} in Frame 1 and walks smoothly across to ${endZone.replace(/_/g, " ")} by the final frame.`;
          }
          const poseMeta = resolvePosePromptMetadata(
            resolveCharacterPoseId(
              charId,
              shot,
              inFrameMap.get(charId),
              startActor,
            ),
          );
          const poseSuffix = poseMeta
            ? ` Active pose: ${poseMeta.label} (${poseMeta.poseId}) — maintain this body and arm pose from Frame 1 throughout the shot.`
            : "";
          if (p.includes("lying") || p.includes("lie") || poseMeta?.basePosture === "lying") {
            return `- ${charId}: Lying flat. MUST REMAIN LYING FLAT in place throughout the entire shot without sitting up or standing up.${poseSuffix}`;
          }
          if (p.includes("kneel") || p.includes("crouch") || poseMeta?.basePosture === "kneeling") {
            return `- ${charId}: Kneeling in place. MUST REMAIN KNEELING at their starting coordinates throughout the entire shot without standing up.${poseSuffix}`;
          }
          if (p.includes("seat") || p.includes("sit")) {
            return `- ${charId}: Seated in chair/seat. MUST REMAIN SEATED throughout the entire shot without standing up.${poseSuffix}`;
          }
          if (p.includes("stand")) {
            return `- ${charId}: ${p.charAt(0).toUpperCase() + p.slice(1)}. Maintains this stance throughout the shot. STANDING PLACE-LOCK: ${charId} remains standing stationary at their exact starting floor coordinates throughout the entire shot with grounded, motionless feet.${poseSuffix}`;
          }
          return `- ${charId}: ${p.charAt(0).toUpperCase() + p.slice(1)}. Maintains this stance throughout the shot.${poseSuffix}`;
        })
        .join("\n");
      const strictPostureRule = hasPostureTransition
        ? `STRICT REQUIREMENT: Execute the specified posture or zone transition smoothly from the start frame anchor to the end frame anchor, while non-transitioning characters maintain their exact posture.`
        : `STRICT REQUIREMENT: Character postures from the reference frame must be preserved. Seated characters remain seated in their chair/seat, and standing characters remain standing anchored in place at their exact starting floor coordinates with grounded, motionless feet throughout the shot.`;
      sections.push(
        `[POSTURE & STANCE PROTECTION]\n${postureLines}\n${strictPostureRule}`,
      );
    }
  }

  // 14. POSITIVE CONSTRAINTS
  const constraints: string[] = [];
  if (hasLimbInteraction) {
    constraints.push(
      `[MACRO PROP & LIMB INSERT] — Tight macro framing showing ONLY ${interactingCharacters.map((c) => c.id).join(" and ")}'s interacting limb(s) from Frame 1; zero faces, heads, or full-body figures in frame.`,
    );
  } else if (isZeroCharacters) {
    constraints.push(
      `[CHARACTER INVENTORY: 0 HUMANS IN FRAME] — Exactly 0 humans, faces, or silhouettes in frame.`,
    );
  } else {
    constraints.push(
      `Exactly ${visibleCharacters.length} person/people in the room, and no one else. Never duplicate characters.`,
    );
  }
  if (
    shot.shot_type === "INSERT" ||
    shot.subject?.toUpperCase().includes("PROP")
  ) {
    constraints.push(
      `Prop insert framing: Exactly ONE featured prop, never multiplied.`,
    );
  }
  if (isInterior) {
    constraints.push(
      `Dry sealed indoor room — zero falling rain, zero water droplets, and zero precipitation inside the room.`,
    );
  }
  constraints.push(
    `Photoreal. NON-IP. 16:9. ${durationStr}s. SFX only. NO CGI. Cinematic.`,
  );
  sections.push(`POSITIVE CONSTRAINTS\n${constraints.join("\n")}`);

  const cinematographyLock = sequence?.metadata?.cinematography_lock?.trim();
  if (cinematographyLock) {
    sections.push(`[VERBATIM CINEMATOGRAPHY LOCK]\n${cinematographyLock}`);
  }

  return sections.join("\n\n");
}
