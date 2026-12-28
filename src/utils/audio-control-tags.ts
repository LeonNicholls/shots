import fsSync from 'node:fs';
import path from 'node:path';
import { z } from 'zod';

export interface AudioControlEmotionSpec {
  strong_drift_risk: boolean;
  video_prompt_desc: string;
  gemini_style?: string;
}

export interface AudioControlSimpleSpec {
  video_prompt_desc: string;
  is_pause?: boolean;
  gemini_style?: string;
  gemini_tag?: string | null;
}

export interface AudioControlSfxSpec {
  default_cue_text: string;
  allowed_cue_texts: string[];
  video_prompt_desc: string;
  gemini_tag?: string | null;
}

export interface AudioControlTagCatalog {
  version: string;
  engine: string;
  syntax: {
    prefix: string;
    suffix: string;
    separator: string;
    space_after_tag: boolean;
    shift_strong_emotion_after_first_word_min_words: number;
  };
  emotions: Record<string, AudioControlEmotionSpec>;
  styles: Record<string, AudioControlSimpleSpec>;
  prosody: Record<string, AudioControlSimpleSpec>;
  sfx: Record<string, AudioControlSfxSpec>;
  synonyms: {
    emotions: Record<string, string>;
    styles: Record<string, string>;
    prosody: Record<string, string>;
    sfx: Record<string, string>;
  };
}

export const AudioSfxControlSchema = z.object({
  type: z.string().describe('Canonical Higgs v3 SFX tag name (e.g. laughter, sigh, cough)'),
  cue_text: z.string().optional().describe('Paired written vocalization token (e.g. Haha, Ahh, Ahem)'),
  position: z.enum(['start', 'end']).optional().describe('Where to place the SFX tag relative to the line'),
});

export const AudioDeliveryControlsSchema = z.object({
  emotion: z.string().optional().describe('Canonical Higgs v3 emotion tag name'),
  style: z.string().optional().describe('Canonical Higgs v3 style tag name (singing, shouting, whispering)'),
  prosody: z.array(z.string()).optional().describe('Canonical Higgs v3 prosody tags'),
  sfx: z.array(AudioSfxControlSchema).optional().describe('Optional positional SFX cues'),
});

export type AudioDeliveryControls = z.infer<typeof AudioDeliveryControlsSchema>;

const INLINE_TAG_RE = /<\|[^|>]*\|>/g;

let cachedCatalog: AudioControlTagCatalog | null = null;

/**
 * Loads the shared canonical spoken-audio control tag catalog (cached).
 */
export function loadAudioControlTagCatalog(catalogPath?: string): AudioControlTagCatalog {
  if (!catalogPath && cachedCatalog) {
    return cachedCatalog;
  }
  const resolved = catalogPath
    ? path.resolve(catalogPath)
    : path.resolve('references/audio_control_tags.json');
  const parsed = JSON.parse(fsSync.readFileSync(resolved, 'utf-8')) as AudioControlTagCatalog;
  if (!catalogPath) {
    cachedCatalog = parsed;
  }
  return parsed;
}

function normalizeToken(raw: string): string {
  return raw.trim().toLowerCase().replace(/[\s-]+/g, '_');
}

function normalizeCategoryValue(
  raw: string | undefined,
  allowlist: Record<string, unknown>,
  synonyms: Record<string, string>,
): string | undefined {
  if (!raw) return undefined;
  const tok = normalizeToken(raw);
  if (tok in allowlist) return tok;
  const mapped = synonyms[tok];
  return mapped && mapped in allowlist ? mapped : undefined;
}

/**
 * Strips all Higgs v3 inline control tags (`<|...|>`), leaving clean spoken dialogue
 * suitable for quoting inside LTX/Veo/Gemini Omni video prompts.
 */
export function stripAudioControlTags(text: string): string {
  return String(text || '')
    .replace(INLINE_TAG_RE, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

/**
 * Formats plain dialogue text with Higgs v3 inline control tags following the
 * nodepack guardrails (no space after tags; strong emotions shifted after word 1
 * on lines with >= 3 words; SFX paired with written vocalization cue text).
 */
export function formatHiggsTaggedText(
  text: string,
  controls?: AudioDeliveryControls,
  catalogPath?: string,
): string {
  const cleanText = stripAudioControlTags(text);
  if (!cleanText || !controls) return cleanText;

  const catalog = loadAudioControlTagCatalog(catalogPath);
  const minWords = catalog.syntax.shift_strong_emotion_after_first_word_min_words ?? 3;

  const emotion = normalizeCategoryValue(controls.emotion, catalog.emotions, catalog.synonyms.emotions);
  const style = normalizeCategoryValue(controls.style, catalog.styles, catalog.synonyms.styles);
  const prosody = (controls.prosody || [])
    .map((p) => normalizeCategoryValue(p, catalog.prosody, catalog.synonyms.prosody))
    .filter((p): p is string => Boolean(p));

  const startPrefixTags: string[] = [];
  const pausePrefixTags: string[] = [];
  if (style) startPrefixTags.push(`<|style:${style}|>`);
  for (const p of prosody) {
    const tag = `<|prosody:${p}|>`;
    if (catalog.prosody[p]?.is_pause) {
      pausePrefixTags.push(tag);
    } else if (!startPrefixTags.includes(tag)) {
      startPrefixTags.push(tag);
    }
  }

  const startSfxChunks: string[] = [];
  const endSfxChunks: string[] = [];
  for (const item of controls.sfx || []) {
    const sfxName = normalizeCategoryValue(item?.type, catalog.sfx, catalog.synonyms.sfx);
    if (!sfxName) continue;
    const spec = catalog.sfx[sfxName];
    const cue = item.cue_text?.trim() || spec.default_cue_text;
    const chunk = `<|sfx:${sfxName}|>${cue}`;
    if (item.position === 'end') {
      endSfxChunks.push(chunk);
    } else {
      startSfxChunks.push(chunk);
    }
  }

  const words = cleanText.split(/\s+/).filter(Boolean);
  let body = cleanText;

  if (emotion) {
    const emotionTag = `<|emotion:${emotion}|>`;
    const strongRisk = Boolean(catalog.emotions[emotion]?.strong_drift_risk);
    if (strongRisk && words.length >= minWords) {
      // Establish the cloned speaker with the first word before strong emotion tags.
      body = `${words[0]} ${emotionTag}${words.slice(1).join(' ')}`;
    } else {
      body = `${emotionTag}${body}`;
    }
  }

  if (startPrefixTags.length > 0) {
    // Attach directly to the first word/tag with no intervening space.
    body = `${startPrefixTags.join('')}${body}`;
  }
  if (pausePrefixTags.length > 0) {
    body = `${pausePrefixTags.join('')} ${body}`;
  }
  if (startSfxChunks.length > 0) {
    body = `${startSfxChunks.join(' ')} ${body}`;
  }
  if (endSfxChunks.length > 0) {
    body = `${body} ${endSfxChunks.join(' ')}`;
  }

  return body.replace(/\s+/g, ' ').trim();
}

/**
 * Translates structured audio delivery controls into natural-language vocal direction
 * suitable for future LTX/Veo/Gemini Omni video generation prompts.
 */
export function describeAudioControlsForVideoPrompt(
  controls?: AudioDeliveryControls,
  catalogPath?: string,
): string {
  if (!controls) return '';
  const catalog = loadAudioControlTagCatalog(catalogPath);
  const phrases: string[] = [];

  const style = normalizeCategoryValue(controls.style, catalog.styles, catalog.synonyms.styles);
  if (style) phrases.push(catalog.styles[style].video_prompt_desc);

  const emotion = normalizeCategoryValue(controls.emotion, catalog.emotions, catalog.synonyms.emotions);
  if (emotion) phrases.push(catalog.emotions[emotion].video_prompt_desc);

  for (const rawP of controls.prosody || []) {
    const p = normalizeCategoryValue(rawP, catalog.prosody, catalog.synonyms.prosody);
    if (p) {
      const desc = catalog.prosody[p].video_prompt_desc;
      if (!phrases.includes(desc)) phrases.push(desc);
    }
  }

  for (const item of controls.sfx || []) {
    const s = normalizeCategoryValue(item?.type, catalog.sfx, catalog.synonyms.sfx);
    if (s) {
      const desc = catalog.sfx[s].video_prompt_desc;
      if (!phrases.includes(desc)) phrases.push(desc);
    }
  }

  return phrases.join(', ');
}

/**
 * Converts structured audio delivery controls into a clean Gemini 3.8 TTS turn
 * (`text` with inline angle-bracket vocal/pause tags and zero `<|...|>` tokens,
 * plus concise turn-level `speech_metadata.style`).
 */
export function formatGeminiSpeechTurn(
  text: string,
  controls?: AudioDeliveryControls,
  catalogPath?: string,
): { text: string; style: string } {
  const cleanText = stripAudioControlTags(text);
  if (!cleanText || !controls) return { text: cleanText, style: '' };

  const catalog = loadAudioControlTagCatalog(catalogPath);
  const styleParts: string[] = [];
  const pushStyle = (raw?: string): void => {
    const s = String(raw || '').trim();
    if (s && !styleParts.includes(s) && styleParts.length < 2) {
      styleParts.push(s);
    }
  };

  const style = normalizeCategoryValue(controls.style, catalog.styles, catalog.synonyms.styles);
  if (style) pushStyle(catalog.styles[style].gemini_style);

  const emotion = normalizeCategoryValue(controls.emotion, catalog.emotions, catalog.synonyms.emotions);
  if (emotion) pushStyle(catalog.emotions[emotion].gemini_style);

  const wordCount = cleanText.split(/\s+/).filter(Boolean).length;
  const pauseTags: string[] = [];
  for (const rawP of controls.prosody || []) {
    const p = normalizeCategoryValue(rawP, catalog.prosody, catalog.synonyms.prosody);
    if (!p) continue;
    const spec = catalog.prosody[p];
    if (spec.is_pause) {
      if (p === 'pause' && wordCount <= 6) continue;
      const gTag = String(spec.gemini_tag || '').trim();
      if (gTag && !pauseTags.includes(gTag)) pauseTags.push(gTag);
    } else {
      pushStyle(spec.gemini_style);
    }
  }

  const startSfx: string[] = [];
  const endSfx: string[] = [];
  for (const item of controls.sfx || []) {
    const s = normalizeCategoryValue(item?.type, catalog.sfx, catalog.synonyms.sfx);
    if (!s) continue;
    const gTag = catalog.sfx[s].gemini_tag;
    if (!gTag) continue;
    const tagStr = String(gTag).trim();
    if (!tagStr) continue;
    if (item.position === 'end') {
      endSfx.push(tagStr);
    } else {
      startSfx.push(tagStr);
    }
  }

  let body = cleanText;
  if (pauseTags.length > 0) {
    const pauseStr = pauseTags.join(' ');
    const breakMatch = /(?<=[.!?;—])\s+/.exec(body);
    if (breakMatch) {
      body = `${body.slice(0, breakMatch.index)} ${pauseStr} ${body.slice(breakMatch.index + breakMatch[0].length)}`;
    } else {
      body = `${pauseStr} ${body}`;
    }
  }
  if (startSfx.length > 0) {
    body = `${startSfx.join(' ')} ${body}`;
  }
  if (endSfx.length > 0) {
    body = `${body} ${endSfx.join(' ')}`;
  }

  return {
    text: body.replace(/\s+/g, ' ').trim(),
    style: styleParts.join(', '),
  };
}
