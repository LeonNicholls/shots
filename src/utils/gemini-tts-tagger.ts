import { z } from "zod";
import type {
  DirectorDialogue,
  DirectorSequence,
  DirectorShot,
} from "../schemas/director-sequence";
import type { LLMProvider } from "../types/providers";
import { isLTX25Model, type VideoModel } from "../types/video-model";
import {
  AudioDeliveryControls,
  AudioDeliveryControlsSchema,
  formatGeminiSpeechTurn,
  loadAudioControlTagCatalog,
  stripAudioControlTags,
} from "./audio-control-tags";

/**
 * Official Gemini 3.8 TTS inline vocal burst and pause tags (`speech-generation.md`).
 * Keep strictly limited to point-in-time human vocalizations and pauses inside angle brackets.
 */
export const GEMINI_TTS_INLINE_TAGS: ReadonlySet<string> = new Set([
  // Pauses
  "short pause",
  "long pause",
  // Vocal bursts and non-speech human sounds
  "argh",
  "breath",
  "heavy breath",
  "exhales",
  "cackle",
  "cheer",
  "chuckle",
  "chuckles",
  "cough",
  "cry",
  "gasp",
  "giggle",
  "groan",
  "growl",
  "grunt",
  "grr",
  "hiss",
  "laugh",
  "laughter",
  "moan",
  "pant",
  "pff",
  "phew",
  "scream",
  "shout",
  "shriek",
  "sigh",
  "sighs",
  "sneeze",
  "snicker",
  "snort",
  "sob",
  "throat-clearing",
  "tsk",
  "whimper",
  "whispers",
  "whispering",
  "yawn",
]);

export type GeminiTagMode = "auto" | "llm" | "heuristic" | "none";

const ANGLE_TAG_RE = /<([^<>]+)>/g;
const WORD_TOKEN_RE = /[A-Za-z0-9']+/g;

const LlmTaggingResponseSchema = z.object({
  lines: z.array(
    z.object({
      shot_id: z.string(),
      gemini_text: z.string(),
      gemini_style: z.string().optional().default(""),
      audio_controls: AudioDeliveryControlsSchema.optional(),
    }),
  ),
});

export function extractGeminiSpokenWords(text: string): string[] {
  const withoutTags = stripGeminiInlineTags(text);
  return (withoutTags.match(WORD_TOKEN_RE) || []).map((w) => w.toLowerCase());
}

/**
 * Returns true if `text` contains at least one official Gemini 3.8 TTS inline tag (`<...>`).
 */
export function hasGeminiInlineTags(text?: string | null): boolean {
  const raw = String(text || "");
  if (!raw.includes("<")) return false;
  let match: RegExpExecArray | null;
  const re = /<([^<>]+)>/g;
  while ((match = re.exec(raw)) !== null) {
    const normalized = match[1].trim().toLowerCase().replace(/\s+/g, " ");
    if (GEMINI_TTS_INLINE_TAGS.has(normalized)) {
      return true;
    }
  }
  return false;
}

/**
 * Replaces Gemini TTS pause tags (`<short pause>`, `<long pause>`) with ellipses (`...`)
 * for video models such as LTX 2.5 that literally speak the words "short pause" aloud,
 * while keeping vocal burst tags (`<sigh>`, `<gasp>`, `<chuckle>`, etc.) intact.
 */
export function replacePauseTagsWithEllipsis(text: string): string {
  const raw = String(text || "");
  if (!raw || !/<(?:short|long)\s+pause>/i.test(raw)) {
    return raw;
  }

  return raw
    // Preserve ? and ! before a pause tag so question/exclamation intonation remains.
    .replace(/([?!])\s*<(?:short|long)\s+pause>\s*/gi, "$1 ... ")
    // Fold preceding ellipsis / sentence / clause punctuation directly into a single ellipsis.
    .replace(/(?:\.{3,}|…|[.,;:]|—|--)\s*<(?:short|long)\s+pause>\s*/gi, "... ")
    // Replace bare pause tags (leading, mid-sentence, or trailing).
    .replace(/\s*<(?:short|long)\s+pause>\s*/gi, (match, offset: number, full: string) => {
      const before = full.slice(0, offset);
      const after = full.slice(offset + match.length);
      if (!before.trim()) {
        return after ? "... " : "...";
      }
      if (!after.trim()) {
        return "...";
      }
      return "... ";
    })
    // Clean any trailing whitespace left before end-of-string.
    .replace(/\s{2,}/g, " ")
    .trim();
}

/**
 * Resolves the spoken text and turn-level delivery style for a shot's dialogue.
 * When `useInlineTags` is true, prefers validated `gemini_text` (or derived `audio_controls`)
 * with official allowlisted `<...>` tags; otherwise returns clean plain spoken words.
 * For LTX 2.5, pause tags (`<short pause>`, `<long pause>`) are translated to `...` so the
 * model pauses naturally instead of speaking the tag words aloud.
 */
export function resolveGeminiDialogueDelivery(
  dialogue:
    | Pick<DirectorDialogue, "text" | "gemini_text" | "gemini_style" | "audio_controls">
    | undefined,
  options: { useInlineTags: boolean; videoModel?: VideoModel | string },
): { text: string; style: string; hasInlineTags: boolean } {
  if (!dialogue?.text) {
    return { text: "", style: "", hasInlineTags: false };
  }
  if (!options.useInlineTags) {
    return {
      text: stripGeminiInlineTags(dialogue.text),
      style: "",
      hasInlineTags: false,
    };
  }

  const hasControls = Boolean(
    dialogue.audio_controls && Object.keys(dialogue.audio_controls).length > 0,
  );
  const derivedFromControls = hasControls
    ? formatGeminiSpeechTurn(dialogue.text, dialogue.audio_controls)
    : undefined;

  let text: string;
  if (dialogue.gemini_text && dialogue.gemini_text.trim()) {
    text = sanitizeGeminiTaggedText(
      dialogue.text,
      dialogue.gemini_text,
      dialogue.audio_controls,
    ).text;
  } else if (derivedFromControls) {
    text = derivedFromControls.text;
  } else {
    text = stripGeminiInlineTags(dialogue.text);
  }

  if (options.videoModel && isLTX25Model(options.videoModel)) {
    text = replacePauseTagsWithEllipsis(text);
  }

  const style =
    typeof dialogue.gemini_style === "string" && dialogue.gemini_style.trim()
      ? dialogue.gemini_style.trim()
      : derivedFromControls?.style || "";

  return {
    text,
    style,
    hasInlineTags: hasGeminiInlineTags(text),
  };
}

function wordArraysEqual(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    if (a[i] !== b[i]) return false;
  }
  return true;
}

/**
 * Strips both Higgs `<|...|>` tokens and Gemini angle-bracket `<...>` inline tags.
 */
export function stripGeminiInlineTags(text: string): string {
  const noHiggs = stripAudioControlTags(text);
  return noHiggs
    .replace(ANGLE_TAG_RE, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * Filters `<...>` tags strictly to `GEMINI_TTS_INLINE_TAGS`, strips Higgs `<|...|>` tokens,
 * and enforces 100% verbatim spoken-word preservation against `originalText`.
 */
export function sanitizeGeminiTaggedText(
  originalText: string,
  candidateText?: string | null,
  fallbackControls?: AudioDeliveryControls,
): { text: string; preserved: boolean } {
  const cleanOriginal = stripGeminiInlineTags(originalText);
  if (!cleanOriginal) {
    return { text: "", preserved: true };
  }

  const rawCand = String(candidateText || "").trim();
  if (rawCand) {
    const noHiggs = stripAudioControlTags(rawCand);
    const filtered = noHiggs
      .replace(ANGLE_TAG_RE, (_match, inner: string) => {
        const normalized = inner.trim().toLowerCase().replace(/\s+/g, " ");
        if (GEMINI_TTS_INLINE_TAGS.has(normalized)) {
          return `<${normalized}>`;
        }
        return " ";
      })
      .replace(/\s+/g, " ")
      .trim();

    const origWords = extractGeminiSpokenWords(cleanOriginal);
    const candWords = extractGeminiSpokenWords(filtered);
    if (wordArraysEqual(origWords, candWords)) {
      return { text: filtered, preserved: true };
    }
  }

  const fallback = formatGeminiSpeechTurn(cleanOriginal, fallbackControls).text;
  return {
    text: fallback || cleanOriginal,
    preserved: false,
  };
}

function normalizeEmotionTokens(raw?: string): string[] {
  return String(raw || "")
    .trim()
    .toLowerCase()
    .split(/[\s_/,-]+/)
    .map((t) => t.trim())
    .filter((t) => Boolean(t) && t !== "neutral");
}

/**
 * Zero-cost deterministic mapping from shot emotion, character voice_profile,
 * and punctuation into structured `audio_controls`, `gemini_text`, and `gemini_style`.
 */
export function heuristicGeminiDelivery(
  shot: DirectorShot,
  char?: DirectorSequence["characters"][number],
): {
  audio_controls: AudioDeliveryControls;
  gemini_text: string;
  gemini_style: string;
} {
  const dialogue = shot.dialogue;
  const baseText = stripGeminiInlineTags(dialogue?.text || "");
  if (!dialogue || !baseText) {
    return { audio_controls: {}, gemini_text: baseText, gemini_style: "" };
  }

  const catalog = loadAudioControlTagCatalog();
  const emotionRaw = String(dialogue.emotion || "").trim().toLowerCase();
  const emotionTokens = normalizeEmotionTokens(emotionRaw);
  const voiceProfile = String(char?.voice_profile || "").trim().toLowerCase();

  const controls: AudioDeliveryControls = {};
  const prosody: string[] = [];

  for (const tok of emotionTokens) {
    if (!controls.style) {
      if (tok in catalog.styles) {
        controls.style = tok;
      } else if (catalog.synonyms.styles[tok]) {
        controls.style = catalog.synonyms.styles[tok];
      }
    }
    if (!controls.emotion) {
      if (tok in catalog.emotions) {
        controls.emotion = tok;
      } else if (catalog.synonyms.emotions[tok]) {
        controls.emotion = catalog.synonyms.emotions[tok];
      } else if (tok === "impatient" || tok === "annoyed" || tok === "irritated" || tok === "sharp") {
        controls.emotion = "anger";
      } else if (tok === "suspicious" || tok === "guarded" || tok === "wary" || tok === "measured") {
        controls.emotion = "contemplation";
      } else if (tok === "tired" || tok === "weary" || tok === "exhausted") {
        controls.emotion = "helplessness";
      } else if (tok === "polite" || tok === "courteous" || tok === "calm" || tok === "composed") {
        controls.emotion = "contentment";
      }
    }
    const pMatch = tok in catalog.prosody ? tok : catalog.synonyms.prosody[tok];
    if (pMatch && !prosody.includes(pMatch)) {
      prosody.push(pMatch);
    }
  }

  if (voiceProfile) {
    if (!prosody.includes("speed_slow") && !prosody.includes("speed_fast")) {
      if (/(unhurried|measured|deliberate|slow|rationing)/.test(voiceProfile)) {
        prosody.push("speed_slow");
      } else if (/(rapid|fast|urgent|caffeinated)/.test(voiceProfile)) {
        prosody.push("speed_fast");
      }
    }
    if (!prosody.includes("expressive_low") && !prosody.includes("expressive_high")) {
      if (/(deadpan|clinical|scalpel|monotone|soft-spoken|never raises)/.test(voiceProfile)) {
        prosody.push("expressive_low");
      }
    }
    if (!prosody.includes("pitch_low") && !prosody.includes("pitch_high")) {
      if (/(baritone|gravel|gravelly|deep|rasp|raspy|low)/.test(voiceProfile)) {
        prosody.push("pitch_low");
      }
    }
  }

  if (
    (baseText.includes("...") || baseText.includes("…") || /\s(?:—|--)\s/.test(baseText)) &&
    !prosody.includes("pause") &&
    !prosody.includes("long_pause")
  ) {
    prosody.push("pause");
  }
  if (!controls.emotion && baseText.endsWith("!")) {
    if (controls.style === "shouting") {
      controls.emotion = "anger";
    } else if (!prosody.includes("expressive_low")) {
      prosody.push("expressive_high");
    }
  }

  if (prosody.length > 0) {
    controls.prosody = prosody;
  }

  const formatted = formatGeminiSpeechTurn(baseText, controls);
  let geminiStyle = formatted.style;

  // Enrich with descriptive emotion adjectives when raw compound emotions (e.g. "polite_cold",
  // "calm_lethal", "impatient", "tired") carry nuance beyond the Higgs allowlist.
  if (emotionTokens.length > 0) {
    const cleanEmotionPhrase = emotionTokens.join(", ");
    if (!geminiStyle) {
      geminiStyle = cleanEmotionPhrase;
    } else if (
      emotionTokens.length >= 2 ||
      (!controls.emotion && !geminiStyle.toLowerCase().includes(emotionTokens[0]))
    ) {
      const styleLower = geminiStyle.toLowerCase();
      const missing = emotionTokens.filter((t) => !styleLower.includes(t));
      if (missing.length > 0) {
        geminiStyle = [missing.slice(0, 2).join(", "), geminiStyle].filter(Boolean).join(", ");
      }
    }
  }
  if (dialogue.off_screen && !/off|phone|distance|quiet/i.test(geminiStyle)) {
    // Keep turn style concise (do not bloat every O.S. line).
  }

  return {
    audio_controls: controls,
    gemini_text: formatted.text || baseText,
    gemini_style: geminiStyle,
  };
}

function estimateLlmCallCostUsd(provider: LLMProvider, promptChars: number, outputChars: number): number {
  const usage = provider.getLastUsageMetadata?.();
  const inTokens = usage?.promptTokenCount ?? Math.max(1, Math.ceil(promptChars / 4));
  const outTokens = usage?.candidatesTokenCount ?? Math.max(1, Math.ceil(outputChars / 4));
  const model = String((provider as any)?.getModel?.() || process.env.GEMINI_MODEL || "gemini-helium").toLowerCase();
  // Conservative default rates matching src/governance/pricing.ts (USD per 1M tokens)
  let inPer1M = 1.5;
  let outPer1M = 7.5;
  if (model.includes("flash-lite")) {
    inPer1M = 0.25;
    outPer1M = 1.5;
  } else if (model.includes("3.8-flash")) {
    inPer1M = 0.75;
    outPer1M = 3.75;
  } else if (model.includes("argon") || model.includes("carbon")) {
    inPer1M = 4.0;
    outPer1M = 20.0;
  } else if (model.includes("neon")) {
    inPer1M = 3.0;
    outPer1M = 15.0;
  }
  return (inTokens / 1_000_000) * inPer1M + (outTokens / 1_000_000) * outPer1M;
}

export interface AnnotateSequenceForGeminiTtsOptions {
  mode: GeminiTagMode;
  llmProvider?: LLMProvider;
  maxCostUsd?: number;
  skipShotIds?: ReadonlySet<string>;
}

export interface AnnotateSequenceForGeminiTtsResult {
  taggedShots: number;
  llmTaggedShots: number;
  heuristicTaggedShots: number;
  costUsd: number;
}

/**
 * Populates `shot.dialogue.gemini_text`, `gemini_style`, and `audio_controls`
 * across dialogue shots in a `DirectorSequence`.
 *
 * Modes:
 * - `none`: verbatim transcript, empty style, no LLM call.
 * - `heuristic`: zero-cost deterministic controls + inline pause tags.
 * - `auto`: preserve existing `gemini_text`/`audio_controls` at $0; run batched LLM tagging only on untagged shots.
 * - `llm`: run batched native Gemini 3.8 LLM tagging on all eligible dialogue shots.
 */
export async function annotateSequenceForGeminiTts(
  sequence: DirectorSequence,
  options: AnnotateSequenceForGeminiTtsOptions,
): Promise<AnnotateSequenceForGeminiTtsResult> {
  const mode = options.mode;
  const skipShotIds = options.skipShotIds;
  const charsById = new Map(
    (sequence.characters || []).map((c) => [c.id.trim().toUpperCase(), c]),
  );

  let taggedShots = 0;
  let llmTaggedShots = 0;
  let heuristicTaggedShots = 0;
  let costUsd = 0;

  const llmTargetsByScene: Array<{
    sceneId: string;
    synopsis: string;
    shots: DirectorShot[];
  }> = [];

  for (const scene of sequence.scenes || []) {
    const sceneTargets: DirectorShot[] = [];
    for (const shot of scene.shots || []) {
      const dialogue = shot.dialogue;
      if (!dialogue || !String(dialogue.text || "").trim()) continue;
      if (skipShotIds?.has(shot.shot_id)) continue;

      const char = charsById.get(dialogue.speaker_id.trim().toUpperCase());

      if (mode === "none") {
        dialogue.gemini_text = stripGeminiInlineTags(dialogue.text);
        dialogue.gemini_style = "";
        taggedShots++;
        continue;
      }

      if (mode === "heuristic") {
        const h = heuristicGeminiDelivery(shot, char);
        dialogue.audio_controls = h.audio_controls;
        dialogue.gemini_text = h.gemini_text;
        dialogue.gemini_style = h.gemini_style;
        taggedShots++;
        heuristicTaggedShots++;
        continue;
      }

      if (mode === "auto") {
        if (dialogue.gemini_text && dialogue.gemini_text.trim()) {
          const san = sanitizeGeminiTaggedText(
            dialogue.text,
            dialogue.gemini_text,
            dialogue.audio_controls,
          );
          dialogue.gemini_text = san.text;
          if (dialogue.gemini_style === undefined && dialogue.audio_controls) {
            dialogue.gemini_style = formatGeminiSpeechTurn(
              dialogue.text,
              dialogue.audio_controls,
            ).style;
          }
          taggedShots++;
          continue;
        }
        if (dialogue.audio_controls && Object.keys(dialogue.audio_controls).length > 0) {
          const formatted = formatGeminiSpeechTurn(dialogue.text, dialogue.audio_controls);
          dialogue.gemini_text = formatted.text;
          dialogue.gemini_style = dialogue.gemini_style?.trim() || formatted.style;
          taggedShots++;
          heuristicTaggedShots++;
          continue;
        }
      }

      // Eligible for LLM tagging (`llm` mode or untagged shot in `auto` mode)
      sceneTargets.push(shot);
    }

    if (sceneTargets.length > 0) {
      llmTargetsByScene.push({
        sceneId: scene.scene_id,
        synopsis: scene.synopsis || "",
        shots: sceneTargets,
      });
    }
  }

  if (llmTargetsByScene.length === 0) {
    return { taggedShots, llmTaggedShots, heuristicTaggedShots, costUsd: Number(costUsd.toFixed(6)) };
  }

  const isUnconfiguredGemini =
    options.llmProvider?.constructor?.name === "GeminiLLMProvider" &&
    !String(options.llmProvider.apiKey || "").trim();
  if (!options.llmProvider || isUnconfiguredGemini) {
    console.warn(
      `  ⚠️ Gemini TTS tag-mode='${mode}' requested without an LLM provider; falling back to heuristic tagging.`,
    );
    for (const group of llmTargetsByScene) {
      for (const shot of group.shots) {
        const char = charsById.get(shot.dialogue!.speaker_id.trim().toUpperCase());
        const h = heuristicGeminiDelivery(shot, char);
        shot.dialogue!.audio_controls = h.audio_controls;
        shot.dialogue!.gemini_text = h.gemini_text;
        shot.dialogue!.gemini_style = h.gemini_style;
        taggedShots++;
        heuristicTaggedShots++;
      }
    }
    return { taggedShots, llmTaggedShots, heuristicTaggedShots, costUsd: 0 };
  }

  const allowedTagList = Array.from(GEMINI_TTS_INLINE_TAGS).sort().map((t) => `<${t}>`).join(", ");
  const systemInstruction = [
    "You are a voice director annotating screenplay dialogue for Gemini 3.8 TTS.",
    "Split performance direction into two channels:",
    "1. `gemini_style` (speech_metadata.style): concise 2-5 word turn-level delivery (emotion, pace, volume, prosody, e.g. 'polite, icy, restrained', 'whispered urgently', 'gravelly, impatient', 'measured, weary'). Leave empty string for neutral matter-of-fact lines.",
    `2. \`gemini_text\`: the VERBATIM spoken transcript with optional point-in-time inline angle-bracket tags ONLY from this allowlist: ${allowedTagList}.`,
    "STRICT RULES:",
    "- NEVER add, drop, change, or rephrase a single spoken word inside `gemini_text`.",
    "- Do NOT put stage directions or non-vocal SFX (like <door slams> or <music>) inside `gemini_text`.",
    "- Use inline vocal tags with dramatic restraint (not every line needs a sigh or chuckle; use <short pause>/<long pause> and subtle vocalizations like <breath>, <exhales>, <sigh>, <chuckle>, <throat-clearing>, <tsk>, <gasp> only where motivated by subtext and action).",
    "- Return one entry per requested `shot_id`.",
  ].join("\n");

  for (const group of llmTargetsByScene) {
    if (options.maxCostUsd !== undefined && costUsd >= options.maxCostUsd) {
      throw new Error(
        `Gemini TTS budget cap reached ($${costUsd.toFixed(4)} >= $${options.maxCostUsd.toFixed(4)}) before tagging scene ${group.sceneId}.`,
      );
    }

    const speakerProfiles = new Set<string>();
    const shotLines = group.shots.map((shot) => {
      const d = shot.dialogue!;
      const char = charsById.get(d.speaker_id.trim().toUpperCase());
      if (char?.voice_profile) {
        speakerProfiles.add(`- ${char.id}: ${char.voice_profile}`);
      }
      const visualSnippet = String(shot.visual_details || "").replace(/\s+/g, " ").trim().slice(0, 180);
      return JSON.stringify({
        shot_id: shot.shot_id,
        speaker_id: d.speaker_id,
        emotion: d.emotion || "neutral",
        off_screen: Boolean(d.off_screen),
        dramatic_intent: shot.dramatic_intent || "",
        visual_context: visualSnippet,
        text: stripGeminiInlineTags(d.text),
      });
    });

    const prompt = [
      `SCENE: ${group.sceneId}`,
      group.synopsis ? `SYNOPSIS: ${group.synopsis}` : "",
      speakerProfiles.size > 0 ? `SPEAKER VOICE PROFILES:\n${Array.from(speakerProfiles).join("\n")}` : "",
      "DIALOGUE SHOTS TO ANNOTATE:",
      shotLines.join("\n"),
    ]
      .filter(Boolean)
      .join("\n\n");

    // Seed heuristic fallbacks for every shot in this scene first
    const byId = new Map<string, DirectorShot>();
    for (const shot of group.shots) {
      byId.set(shot.shot_id, shot);
      const char = charsById.get(shot.dialogue!.speaker_id.trim().toUpperCase());
      const h = heuristicGeminiDelivery(shot, char);
      shot.dialogue!.audio_controls = shot.dialogue!.audio_controls || h.audio_controls;
      shot.dialogue!.gemini_text = h.gemini_text;
      shot.dialogue!.gemini_style = h.gemini_style;
    }

    try {
      const result = await options.llmProvider.generateObject(
        prompt,
        LlmTaggingResponseSchema,
        systemInstruction,
        { thinkingLevel: "MINIMAL" },
      );
      if (!result || !Array.isArray(result.lines)) {
        throw new Error(
          "Malformed or empty LLM tagging response (expected lines array).",
        );
      }
      costUsd += estimateLlmCallCostUsd(
        options.llmProvider,
        systemInstruction.length + prompt.length,
        JSON.stringify(result || {}).length,
      );

      const appliedIds = new Set<string>();
      for (const item of result.lines || []) {
        const shot = byId.get(item.shot_id);
        if (!shot || !shot.dialogue) continue;
        const san = sanitizeGeminiTaggedText(
          shot.dialogue.text,
          item.gemini_text,
          item.audio_controls || shot.dialogue.audio_controls,
        );
        if (san.preserved) {
          shot.dialogue.gemini_text = san.text;
          const cleanStyle = String(item.gemini_style || "").replace(/\s+/g, " ").trim();
          shot.dialogue.gemini_style = cleanStyle;
          if (item.audio_controls && Object.keys(item.audio_controls).length > 0) {
            shot.dialogue.audio_controls = item.audio_controls;
          }
          llmTaggedShots++;
          taggedShots++;
          appliedIds.add(shot.shot_id);
        }
      }
      for (const shot of group.shots) {
        if (!appliedIds.has(shot.shot_id)) {
          heuristicTaggedShots++;
          taggedShots++;
        }
      }
    } catch (err) {
      console.warn(
        `  ⚠️ Gemini TTS LLM tagging failed for scene ${group.sceneId} (${(err as Error).message}); keeping heuristic tags.`,
      );
      for (const _shot of group.shots) {
        heuristicTaggedShots++;
        taggedShots++;
      }
    }
  }

  return {
    taggedShots,
    llmTaggedShots,
    heuristicTaggedShots,
    costUsd: Number(costUsd.toFixed(6)),
  };
}
