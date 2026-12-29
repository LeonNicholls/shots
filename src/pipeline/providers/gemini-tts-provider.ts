import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import { GoogleGenAI } from "@google/genai";
import { RunContext } from "../../governance/run-context";
import type { DirectorSequence } from "../../schemas/director-sequence";
import { withFileLock, writeJsonAtomic } from "../../utils/atomic-json";
import { stripAudioControlTags } from "../../utils/audio-control-tags";
import { normalizeSpeakerKey } from "../director/voice-utils";

export const DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-tts";
export const SUPPORTED_GEMINI_TTS_MODELS = [
  "gemini-3.8-flash-tts",
  "gemini-3.8-flash-lite-tts",
] as const;
export const DEFAULT_GEMINI_VOICES_CATALOG = "references/gemini_tts_voices.json";

const TRANSIENT_STATUS_CODES = new Set([408, 429, 500, 502, 503, 504]);
const TRANSIENT_MESSAGE_PATTERN =
  /\b(408|429|500|502|503|504|DEADLINE_EXCEEDED|UNAVAILABLE|RESOURCE_EXHAUSTED|INTERNAL|timed?\s*out|abort(?:ed)?|AbortError|ECONNRESET|ETIMEDOUT|EAI_AGAIN|fetch\s+failed|socket\s+hang\s+up|terminated)\b/i;

const WORD_RE = /[a-z]{4,}/g;
const STOP_WORDS = new Set([
  "with", "from", "that", "this", "into", "over", "under", "like", "very", "more",
  "less", "some", "have", "been", "were", "they", "their", "them", "when", "what",
  "also", "just", "only", "male", "female", "woman", "voice", "speaks", "speech",
  "tone", "sound", "sounds", "years", "year", "wearing", "jacket", "coat", "shirt",
  "hair", "eyes", "tall", "short", "thin", "dark", "light",
]);

// Official Gemini 3.8 TTS pricing per 1M tokens: [input_text_usd, output_audio_usd].
// Intro rates apply through Dec 31, 2026; standard rates apply starting Jan 1, 2027.
const GEMINI_TTS_PRICING_PER_1M: Record<
  string,
  { pre2027: [number, number]; from2027: [number, number] }
> = {
  "gemini-3.8-flash-tts": {
    pre2027: [0.5, 9.0],
    from2027: [1.0, 18.0],
  },
  "gemini-3.8-flash-lite-tts": {
    pre2027: [0.5, 6.0],
    from2027: [1.0, 12.0],
  },
};

export interface GeminiVoiceEntry {
  id: string;
  display_name: string;
  language_code: string;
  region_code: string;
  accent: string;
  gender: string;
  pitch: string;
  persona: string;
  context: string;
  description: string;
  type: string;
}

export interface GeminiTtsSynthesisResult {
  wavBuffer: Buffer;
  costUsd: number;
  durationSec: number;
  inputTokens: number;
  outputTokens: number;
  model: string;
  voiceId: string;
}

// 30 curated studio prebuilt voices used ONLY when allowFallback=true (offline tests/mock).
export const GEMINI_PREBUILT_FALLBACK_VOICES: readonly GeminiVoiceEntry[] = [
  { id: "Charon", display_name: "Charon", gender: "male", pitch: "low", language_code: "en-US", region_code: "US", accent: "American", persona: "Informative, Authoritative, Narrator", context: "Audiobook, Documentary", description: "Deep, steady, authoritative narrator voice.", type: "prebuilt" },
  { id: "Puck", display_name: "Puck", gender: "male", pitch: "medium", language_code: "en-US", region_code: "US", accent: "American", persona: "Upbeat, Sharp, Energetic", context: "Conversational, Character", description: "Lively, agile mid-register male voice.", type: "prebuilt" },
  { id: "Fenrir", display_name: "Fenrir", gender: "male", pitch: "low", language_code: "en-US", region_code: "US", accent: "American", persona: "Excitable, Intense, Gritty", context: "Drama, Character", description: "Bold, resonant low male voice with edge.", type: "prebuilt" },
  { id: "Orus", display_name: "Orus", gender: "male", pitch: "low", language_code: "en-US", region_code: "US", accent: "American", persona: "Firm, Steady, Guarded", context: "Drama, Narration", description: "Grounded, firm, deliberate male delivery.", type: "prebuilt" },
  { id: "Enceladus", display_name: "Enceladus", gender: "male", pitch: "low", language_code: "en-US", region_code: "US", accent: "American", persona: "Breathy, Intimate, Calm", context: "Audiobook, Drama", description: "Quiet, close-mic breathy male voice.", type: "prebuilt" },
  { id: "Iapetus", display_name: "Iapetus", gender: "male", pitch: "medium", language_code: "en-US", region_code: "US", accent: "American", persona: "Clear, Measured, Direct", context: "News, Conversational", description: "Crisp, clear, articulate male voice.", type: "prebuilt" },
  { id: "Umbriel", display_name: "Umbriel", gender: "male", pitch: "low", language_code: "en-US", region_code: "US", accent: "American", persona: "Easygoing, Dry, Wry", context: "Conversational, Drama", description: "Relaxed, slightly dry low male tone.", type: "prebuilt" },
  { id: "Algieba", display_name: "Algieba", gender: "male", pitch: "medium", language_code: "en-GB", region_code: "GB", accent: "British", persona: "Smooth, Polished, Formal", context: "Audiobook, Drama", description: "Smooth, refined British male delivery.", type: "prebuilt" },
  { id: "Algenib", display_name: "Algenib", gender: "male", pitch: "low", language_code: "en-US", region_code: "US", accent: "American", persona: "Gravelly, Weathered, Tough", context: "Character, Drama", description: "Rough-edged gravelly baritone.", type: "prebuilt" },
  { id: "Rasalgethi", display_name: "Rasalgethi", gender: "male", pitch: "medium", language_code: "en-GB", region_code: "GB", accent: "British", persona: "Informative, Crisp, Analytical", context: "Documentary, News", description: "Precise, articulate analytical voice.", type: "prebuilt" },
  { id: "Alnilam", display_name: "Alnilam", gender: "male", pitch: "low", language_code: "en-US", region_code: "US", accent: "American", persona: "Firm, Commanding, Blunt", context: "Drama, Narration", description: "Direct, commanding lower male voice.", type: "prebuilt" },
  { id: "Schedar", display_name: "Schedar", gender: "male", pitch: "medium", language_code: "en-US", region_code: "US", accent: "American", persona: "Even, Calm, Clinical", context: "Documentary, Narration", description: "Balanced, understated even male tone.", type: "prebuilt" },
  { id: "Achird", display_name: "Achird", gender: "male", pitch: "medium", language_code: "en-US", region_code: "US", accent: "American", persona: "Friendly, Warm, Approachable", context: "Conversational, Character", description: "Natural, warm conversational male voice.", type: "prebuilt" },
  { id: "Zubenelgenubi", display_name: "Zubenelgenubi", gender: "male", pitch: "low", language_code: "en-US", region_code: "US", accent: "American", persona: "Casual, Deadpan, Flat", context: "Conversational, Drama", description: "Unfussy, deadpan casual male register.", type: "prebuilt" },
  { id: "Sadachbia", display_name: "Sadachbia", gender: "male", pitch: "medium", language_code: "en-US", region_code: "US", accent: "American", persona: "Lively, Alert, Brisk", context: "Conversational, Character", description: "Quick, alert mid-register male voice.", type: "prebuilt" },
  { id: "Sadaltager", display_name: "Sadaltager", gender: "male", pitch: "low", language_code: "en-GB", region_code: "GB", accent: "British", persona: "Knowledgeable, Narrator, Poised", context: "Audiobook, Documentary", description: "Composed, seasoned British narrator.", type: "prebuilt" },
  { id: "Kore", display_name: "Kore", gender: "female", pitch: "medium", language_code: "en-US", region_code: "US", accent: "American", persona: "Firm, Poised, Articulate", context: "Drama, Narration", description: "Clear, firm, poised female lead voice.", type: "prebuilt" },
  { id: "Zephyr", display_name: "Zephyr", gender: "female", pitch: "high", language_code: "en-US", region_code: "US", accent: "American", persona: "Bright, Agile, Modern", context: "Conversational, Character", description: "Bright, crisp higher-register female voice.", type: "prebuilt" },
  { id: "Leda", display_name: "Leda", gender: "female", pitch: "high", language_code: "en-US", region_code: "US", accent: "American", persona: "Youthful, Curious, Quick", context: "Character, Conversational", description: "Youthful, nimble female voice.", type: "prebuilt" },
  { id: "Aoede", display_name: "Aoede", gender: "female", pitch: "medium", language_code: "en-US", region_code: "US", accent: "American", persona: "Breezy, Warm, Natural", context: "Conversational, Audiobook", description: "Relaxed, natural warm female tone.", type: "prebuilt" },
  { id: "Callirrhoe", display_name: "Callirrhoe", gender: "female", pitch: "medium", language_code: "en-US", region_code: "US", accent: "American", persona: "Easygoing, Grounded, Dry", context: "Drama, Conversational", description: "Unforced, grounded female voice.", type: "prebuilt" },
  { id: "Autonoe", display_name: "Autonoe", gender: "female", pitch: "high", language_code: "en-US", region_code: "US", accent: "American", persona: "Bright, Alert, Energetic", context: "Conversational, Character", description: "Energetic, expressive bright female voice.", type: "prebuilt" },
  { id: "Despina", display_name: "Despina", gender: "female", pitch: "medium", language_code: "en-GB", region_code: "GB", accent: "British", persona: "Smooth, Refined, Cool", context: "Audiobook, Drama", description: "Silky, composed British female voice.", type: "prebuilt" },
  { id: "Erinome", display_name: "Erinome", gender: "female", pitch: "medium", language_code: "en-US", region_code: "US", accent: "American", persona: "Clear, Clinical, Precise", context: "News, Documentary", description: "Clean, crisp, analytical female tone.", type: "prebuilt" },
  { id: "Laomedeia", display_name: "Laomedeia", gender: "female", pitch: "high", language_code: "en-US", region_code: "US", accent: "American", persona: "Upbeat, Animated, Expressive", context: "Conversational, Character", description: "Lively, animated female voice.", type: "prebuilt" },
  { id: "Achernar", display_name: "Achernar", gender: "female", pitch: "high", language_code: "en-US", region_code: "US", accent: "American", persona: "Soft, Intimate, Guarded", context: "Audiobook, Drama", description: "Soft, delicate female delivery.", type: "prebuilt" },
  { id: "Gacrux", display_name: "Gacrux", gender: "female", pitch: "low", language_code: "en-US", region_code: "US", accent: "American", persona: "Mature, Measured, Authoritative", context: "Drama, Narration", description: "Mature, resonant low female voice.", type: "prebuilt" },
  { id: "Pulcherrima", display_name: "Pulcherrima", gender: "female", pitch: "medium", language_code: "en-US", region_code: "US", accent: "American", persona: "Forward, Assertive, Confident", context: "Drama, Character", description: "Direct, confident, forward female tone.", type: "prebuilt" },
  { id: "Vindemiatrix", display_name: "Vindemiatrix", gender: "female", pitch: "low", language_code: "en-GB", region_code: "GB", accent: "British", persona: "Gentle, Older, Refined", context: "Audiobook, Drama", description: "Gentle, dignified mature British female voice.", type: "prebuilt" },
  { id: "Sulafat", display_name: "Sulafat", gender: "female", pitch: "medium", language_code: "en-US", region_code: "US", accent: "American", persona: "Warm, Velvety, Empathetic", context: "Audiobook, Conversational", description: "Warm, rich, velvety female delivery.", type: "prebuilt" },
];

const CORE_STUDIO_IDS = new Set(GEMINI_PREBUILT_FALLBACK_VOICES.map((v) => v.id.toLowerCase()));

const ACCENT_HINTS: Array<[string, string[]]> = [
  ["british", ["british", "uk", "english", "posh", "london", "old-world", "old world", "refined"]],
  ["australian", ["australian", "aussie", "sydney", "melbourne"]],
  ["irish", ["irish", "dublin", "celtic"]],
  ["scottish", ["scottish", "edinburgh", "glasgow"]],
  ["canadian", ["canadian", "toronto", "montreal"]],
  ["indian", ["indian", "south asian", "mumbai", "delhi"]],
  ["french", ["french", "paris"]],
  ["german", ["german", "berlin"]],
  ["spanish", ["spanish", "castilian", "latin", "mexican"]],
  ["italian", ["italian", "roman"]],
  ["russian", ["russian", "slavic", "eastern european"]],
  ["american", ["american", "united states", "midwest", "mid-atlantic", "new york", "southern", "california", "texas", "boston", "chicago"]],
];

const DRAMATIC_CONTEXT_TOKENS = [
  "audiobook", "story", "narration", "narrative", "drama", "character",
  "conversational", "dialogue", "film", "fiction", "podcast", "radio", "theater", "theatre",
];

function sanitizePrebuiltVoice(raw: unknown): GeminiVoiceEntry | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const vType = String(r.type || "").trim().toLowerCase();
  if (vType !== "prebuilt") return null;
  const id = String(r.id || "").trim();
  if (!id) return null;
  return {
    id,
    display_name: String(r.display_name || id).trim(),
    language_code: String(r.language_code || "").trim(),
    region_code: String(r.region_code || "").trim(),
    accent: String(r.accent || "").trim(),
    gender: String(r.gender || "").trim().toLowerCase(),
    pitch: String(r.pitch || "").trim().toLowerCase(),
    persona: String(r.persona || "").trim(),
    context: String(r.context || "").trim(),
    description: String(r.description || "").trim(),
    type: "prebuilt",
  };
}

/**
 * Estimates Gemini 3.8 TTS USD cost from input text tokens and output audio tokens,
 * switching cleanly between pre-2027 intro rates and 2027+ standard rates.
 */
export function estimateGeminiTtsCostUsd(
  model: string,
  inputTokens: number,
  outputTokens: number,
  now: Date = new Date(),
): number {
  const key = (model || DEFAULT_GEMINI_TTS_MODEL).trim().toLowerCase();
  const bucket = GEMINI_TTS_PRICING_PER_1M[key] || GEMINI_TTS_PRICING_PER_1M[DEFAULT_GEMINI_TTS_MODEL];
  const cutoffMs = Date.UTC(2027, 0, 1);
  const [inRate, outRate] = now.getTime() < cutoffMs ? bucket.pre2027 : bucket.from2027;
  const cost = (Math.max(0, inputTokens) / 1_000_000) * inRate + (Math.max(0, outputTokens) / 1_000_000) * outRate;
  return Number(cost.toFixed(6));
}

/**
 * Parses a RIFF WAV buffer to return its duration in seconds.
 * Falls back to assuming 24 kHz, mono, 16-bit PCM (48,000 bytes/sec) with 44-byte header.
 */
export function getWavDurationSeconds(wavBuf: Buffer): number {
  if (!wavBuf || wavBuf.length <= 12) return 0;
  try {
    if (
      wavBuf.subarray(0, 4).toString("ascii") === "RIFF" &&
      wavBuf.subarray(8, 12).toString("ascii") === "WAVE"
    ) {
      let byteRate = 0;
      let dataSize = 0;
      let offset = 12;
      while (offset + 8 <= wavBuf.length) {
        const chunkId = wavBuf.subarray(offset, offset + 4).toString("ascii");
        const chunkSize = wavBuf.readUInt32LE(offset + 4);
        const bodyStart = offset + 8;
        if (chunkId === "fmt " && bodyStart + 12 <= wavBuf.length) {
          byteRate = wavBuf.readUInt32LE(bodyStart + 8);
        } else if (chunkId === "data") {
          dataSize = Math.min(chunkSize, Math.max(0, wavBuf.length - bodyStart));
          break;
        }
        offset = bodyStart + chunkSize + (chunkSize % 2);
      }
      if (byteRate > 0 && dataSize > 0) {
        return dataSize / byteRate;
      }
    }
  } catch {
    // Fall through to standard 24 kHz mono 16-bit PCM fallback
  }
  return Math.max(0, wavBuf.length - 44) / (24000 * 2);
}

/**
 * Loads the cached prebuilt Gemini Extended Voice Library catalog from disk.
 */
export function loadGeminiVoiceCatalog(
  catalogPath: string = DEFAULT_GEMINI_VOICES_CATALOG,
  options?: { allowFallback?: boolean },
): GeminiVoiceEntry[] {
  const resolved = path.resolve(catalogPath);
  if (fsSync.existsSync(resolved)) {
    const raw = JSON.parse(fsSync.readFileSync(resolved, "utf-8"));
    const list = Array.isArray(raw) ? raw : Array.isArray(raw?.voices) ? raw.voices : null;
    if (list) {
      const voices = list
        .map((item: unknown) => sanitizePrebuiltVoice(item))
        .filter((v: GeminiVoiceEntry | null): v is GeminiVoiceEntry => v !== null);
      if (voices.length > 0) {
        return voices;
      }
    }
  }
  if (options?.allowFallback) {
    return GEMINI_PREBUILT_FALLBACK_VOICES.map((v) => ({ ...v }));
  }
  throw new Error(
    `Missing or empty Gemini voice catalog at ${resolved}. Pass --refresh-gemini-voices with GEMINI_API_KEY set to fetch the free Extended Voice Library.`,
  );
}

/**
 * Fetches and caches prebuilt Extended Voice Library entries via `client.voices.list()`.
 */
export async function fetchGeminiVoiceLibrary(
  apiKey: string,
  catalogPath: string = DEFAULT_GEMINI_VOICES_CATALOG,
  options?: { client?: any; pageSize?: number; maxPages?: number },
): Promise<GeminiVoiceEntry[]> {
  const key = String(apiKey || "").trim();
  if (!key && !options?.client) {
    throw new Error("GEMINI_API_KEY is required to refresh the Gemini Extended Voice Library.");
  }
  const client =
    options?.client ||
    new GoogleGenAI({ apiKey: key, httpOptions: { apiVersion: "v1beta" } });
  const pageSize = Math.max(1, Math.min(1000, Math.floor(options?.pageSize ?? 1000)));
  const maxPages = options?.maxPages ?? 20;

  const voices: GeminiVoiceEntry[] = [];
  const seenIds = new Set<string>();
  let pageToken = "";

  for (let pageIdx = 0; pageIdx < maxPages; pageIdx++) {
    const params: Record<string, unknown> = {
      type: ["prebuilt"],
      page_size: pageSize,
    };
    if (pageToken) {
      params.page_token = pageToken;
    }
    const resp = await client.voices.list(params);
    const rawVoices = Array.isArray(resp?.voices) ? resp.voices : [];
    for (const rv of rawVoices) {
      const cleaned = sanitizePrebuiltVoice(rv);
      if (!cleaned || seenIds.has(cleaned.id)) continue;
      seenIds.add(cleaned.id);
      voices.push(cleaned);
    }
    const nextToken = String(resp?.next_page_token || "").trim();
    if (!nextToken) break;
    pageToken = nextToken;
  }

  voices.sort((a, b) => a.id.toLowerCase().localeCompare(b.id.toLowerCase()));
  const resolved = path.resolve(catalogPath);
  await fs.mkdir(path.dirname(resolved), { recursive: true });
  await withFileLock(resolved, async () => {
    await writeJsonAtomic(resolved, {
      fetched_at: new Date().toISOString(),
      source: "gemini_v1beta_voices_prebuilt",
      count: voices.length,
      voices,
    });
  });
  return voices;
}

function parseAgeInt(ageVal: unknown, dnaText: string): number | null {
  if (typeof ageVal === "number" && Number.isFinite(ageVal)) {
    const v = Math.floor(ageVal);
    return v >= 5 && v <= 115 ? v : null;
  }
  const ageStr = String(ageVal || "").trim();
  const exact = /\b(\d{1,3})\b/.exec(ageStr);
  if (exact) {
    const v = parseInt(exact[1], 10);
    if (v >= 5 && v <= 115) return v;
  }
  const combined = `${ageStr} ${dnaText}`.toLowerCase();
  const dec = /\b(?:(early|mid|late)\s+)?(20|30|40|50|60|70|80)s\b/.exec(combined);
  if (dec) {
    const mod = dec[1];
    const base = parseInt(dec[2], 10);
    const offset = mod === "early" ? 2 : mod === "late" ? 8 : 5;
    return base + offset;
  }
  if (/(elderly|septuagenarian|retired)/.test(combined)) return 72;
  if (/(young|twenties)/.test(combined)) return 25;
  return null;
}

function detectAccentHint(combinedHint: string): string {
  for (const [canonical, tokens] of ACCENT_HINTS) {
    for (const tok of tokens) {
      const escaped = tok.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      if (new RegExp(`\\b${escaped}\\b`).test(combinedHint)) {
        return canonical;
      }
    }
  }
  return "";
}

function extractKeywords(text: string): Set<string> {
  const out = new Set<string>();
  const matches = text.toLowerCase().match(WORD_RE) || [];
  for (const w of matches) {
    if (!STOP_WORDS.has(w)) out.add(w);
  }
  return out;
}

function voiceIsEnglish(voice: GeminiVoiceEntry): boolean {
  const lang = voice.language_code.toLowerCase();
  if (lang) return lang.startsWith("en");
  const acc = voice.accent.toLowerCase();
  return /(american|british|english|australian|canadian|irish|scottish)/.test(acc);
}

function voiceMatchesAccent(voice: GeminiVoiceEntry, accentHint: string): boolean {
  if (!accentHint) return false;
  const acc = voice.accent.toLowerCase();
  const reg = voice.region_code.toUpperCase();
  const lang = voice.language_code.toLowerCase();
  if (accentHint === "american") {
    return acc.includes("american") || acc.includes("united states") || reg === "US" || lang === "en-us";
  }
  if (accentHint === "british") {
    return acc.includes("british") || acc.includes("english") || acc.includes("uk") || reg === "GB" || lang === "en-gb";
  }
  return acc.includes(accentHint) || voice.description.toLowerCase().includes(accentHint);
}

/**
 * Deterministically assigns unique prebuilt Gemini Extended Voice Library IDs per character.
 * Priority: `importedCast` (table-read) > `lockedCast` (series vault) > `char.gemini_voice_id` > catalog scoring.
 */
export function assignGeminiVoices(
  characters: DirectorSequence["characters"],
  options?: {
    catalogPath?: string;
    lockedCast?: Record<string, string>;
    importedCast?: Record<string, string>;
    allowFallback?: boolean;
  },
): Record<string, string> {
  const catalog = loadGeminiVoiceCatalog(options?.catalogPath || DEFAULT_GEMINI_VOICES_CATALOG, {
    allowFallback: options?.allowFallback,
  });

  const importedNorm: Record<string, string> = {};
  for (const [k, v] of Object.entries(options?.importedCast || {})) {
    const nk = normalizeSpeakerKey(k);
    if (nk && v && String(v).trim()) importedNorm[nk] = String(v).trim();
  }
  const lockedNorm: Record<string, string> = {};
  for (const [k, v] of Object.entries(options?.lockedCast || {})) {
    const nk = normalizeSpeakerKey(k);
    if (nk && v && String(v).trim()) lockedNorm[nk] = String(v).trim();
  }

  const assigned: Record<string, string> = {};
  const usedIds = new Set<string>();

  // Pass 1: Lock explicit imported, vault-locked, or character-level voice IDs first
  for (const char of characters || []) {
    const key = normalizeSpeakerKey(char.id);
    if (!key) continue;
    const explicit = importedNorm[key] || lockedNorm[key] || String(char.gemini_voice_id || "").trim();
    if (explicit) {
      assigned[key] = explicit;
      usedIds.add(explicit);
    }
  }

  // Pass 2: Score Extended Voice Library catalog for any remaining unassigned characters
  for (const char of characters || []) {
    const key = normalizeSpeakerKey(char.id);
    if (!key || assigned[key]) continue;

    const sexHint = String(char.sex || "").trim().toLowerCase();
    const profHint = String(char.voice_profile || "").trim().toLowerCase();
    const dnaHint = String(char.dna_prompt || "").trim().toLowerCase();
    const combinedHint = `${profHint} ${dnaHint}`.trim();
    const ageInt = parseAgeInt(char.age, dnaHint);
    const accentHint = detectAccentHint(combinedHint);
    const keywords = extractKeywords(combinedHint);

    const isFemale =
      sexHint === "female" ||
      sexHint === "f" ||
      sexHint === "woman" ||
      /\b(female|woman|alto|soprano|contralto|gown|mrs\.|ms\.)\b/.test(combinedHint);
    const targetGender = isFemale ? "female" : "male";

    let targetPitch = "";
    if (/(baritone|bass|deep|gravel|low|raspy|rasp|contralto)/.test(profHint)) {
      targetPitch = "low";
    } else if (/(soprano|bright|high|light|youthful|sharp|tenor)/.test(profHint)) {
      targetPitch = "high";
    } else if (ageInt !== null) {
      targetPitch = ageInt >= 55 ? "low" : ageInt <= 28 ? "high" : "medium";
    }

    let bestEntry = catalog[0];
    let bestScore = -9999;
    let bestIdLower = "";

    for (const cand of catalog) {
      let score = 0;
      if (!usedIds.has(cand.id)) score += 20;
      if (voiceIsEnglish(cand)) score += 8;

      if (cand.gender === targetGender) score += 10;
      else if (cand.gender === "male" || cand.gender === "female") score -= 8;

      if (accentHint && voiceMatchesAccent(cand, accentHint)) score += 8;
      else if (!accentHint && voiceMatchesAccent(cand, "american")) score += 8;

      if (ageInt !== null) {
        const descAgeMatch = /\b(\d{2})-year-old\b/.exec(cand.description.toLowerCase());
        if (descAgeMatch) {
          const diff = Math.abs(parseInt(descAgeMatch[1], 10) - ageInt);
          if (diff <= 8) score += 4;
          else if (diff <= 15) score += 2;
        }
      }

      if (targetPitch && cand.pitch === targetPitch) score += 3;

      const ctxLow = cand.context.toLowerCase();
      if (DRAMATIC_CONTEXT_TOKENS.some((tok) => ctxLow.includes(tok)) || ctxLow.includes("content & media")) {
        score += 2;
      }

      if (keywords.size > 0) {
        const haystack = extractKeywords(`${cand.persona} ${cand.context} ${cand.description}`);
        let overlap = 0;
        for (const kw of keywords) {
          if (haystack.has(kw)) overlap++;
        }
        score += Math.min(6, overlap * 2);
      }

      if (!CORE_STUDIO_IDS.has(cand.id.toLowerCase())) score += 2;

      const cidLower = cand.id.toLowerCase();
      if (score > bestScore || (score === bestScore && (bestIdLower === "" || cidLower < bestIdLower))) {
        bestScore = score;
        bestIdLower = cidLower;
        bestEntry = cand;
      }
    }

    assigned[key] = bestEntry.id;
    usedIds.add(bestEntry.id);
  }

  return assigned;
}

function modalityTokens(entries: unknown, targetModality: string): number {
  if (!Array.isArray(entries)) return 0;
  let total = 0;
  const target = targetModality.toLowerCase();
  for (const item of entries) {
    if (!item || typeof item !== "object") continue;
    const rec = item as Record<string, unknown>;
    const mod = String(rec.modality || "").trim().toLowerCase();
    if (mod === target || mod.includes(target)) {
      const val = rec.tokens ?? rec.token_count;
      if (typeof val === "number" && Number.isFinite(val)) {
        total += Math.floor(val);
      }
    }
  }
  return total;
}

function extractBase64Audio(response: any): string {
  if (typeof response?.output_audio?.data === "string" && response.output_audio.data.length > 0) {
    return response.output_audio.data;
  }
  if (Array.isArray(response?.steps)) {
    for (let i = response.steps.length - 1; i >= 0; i--) {
      const step = response.steps[i];
      if (!step || step.type !== "model_output" || !Array.isArray(step.content)) continue;
      for (let j = step.content.length - 1; j >= 0; j--) {
        const block = step.content[j];
        if (block && block.type === "audio" && typeof block.data === "string" && block.data.length > 0) {
          return block.data;
        }
      }
    }
  }
  if (Array.isArray(response?.outputs)) {
    for (let i = response.outputs.length - 1; i >= 0; i--) {
      const block = response.outputs[i];
      if (block && block.type === "audio" && typeof block.data === "string" && block.data.length > 0) {
        return block.data;
      }
    }
  }
  throw new Error(
    `Gemini TTS response did not contain audio data (keys=${Object.keys(response || {}).sort().join(",")}).`,
  );
}

function isTransientError(err: unknown): boolean {
  const anyErr = err as any;
  const status = Number(anyErr?.status ?? anyErr?.statusCode ?? anyErr?.response?.status);
  if (TRANSIENT_STATUS_CODES.has(status)) return true;
  const msg = String(anyErr?.message || err || "");
  return TRANSIENT_MESSAGE_PATTERN.test(msg);
}

export interface GeminiTtsProviderOptions {
  apiKey?: string;
  model?: string;
  runContext?: RunContext;
  client?: any;
}

/**
 * Gemini 3.8 TTS provider backed by the `v1beta` Interactions API (`@google/genai`).
 * Supports turn-level `speech_metadata.style` annotations and inline angle-bracket vocal/pause tags.
 */
export class GeminiTtsProvider {
  private readonly client: any;
  private readonly defaultModel: string;
  private readonly runContext?: RunContext;

  constructor(options: GeminiTtsProviderOptions = {}) {
    const key = (options.apiKey ?? process.env.GEMINI_API_KEY ?? "").trim();
    this.defaultModel = (options.model || DEFAULT_GEMINI_TTS_MODEL).trim();
    this.runContext = options.runContext;
    if (options.client) {
      this.client = options.client;
    } else if (key) {
      this.client = new GoogleGenAI({ apiKey: key, httpOptions: { apiVersion: "v1beta" } });
    } else {
      throw new Error("GEMINI_API_KEY is required for Gemini TTS synthesis.");
    }
  }

  /**
   * Builds the single-speaker `interactions.create` payload for Gemini 3.8 TTS.
   */
  buildRequest(
    text: string,
    voiceId: string,
    style?: string,
    model?: string,
  ): Record<string, unknown> {
    const cleanText = stripAudioControlTags(text);
    const cleanStyle = String(style || "").replace(/\s+/g, " ").trim();
    const contentBlock: Record<string, unknown> = {
      type: "text",
      text: cleanText,
    };
    if (cleanStyle) {
      contentBlock.annotations = [{ type: "speech_metadata", style: cleanStyle }];
    }
    return {
      model: (model || this.defaultModel).trim(),
      store: false,
      input: [
        {
          type: "user_input",
          content: [contentBlock],
        },
      ],
      response_format: { type: "audio" },
      generation_config: {
        speech_config: [{ voice: String(voiceId).trim() }],
      },
    };
  }

  /**
   * Synthesizes a single dialogue turn and returns WAV bytes plus USD cost telemetry.
   */
  async synthesizeTurn(params: {
    text: string;
    voiceId: string;
    style?: string;
    model?: string;
    shotId?: string;
    maxRetries?: number;
    retryBaseDelayMs?: number;
    now?: Date;
  }): Promise<GeminiTtsSynthesisResult> {
    const effModel = (params.model || this.defaultModel).trim();
    const payload = this.buildRequest(params.text, params.voiceId, params.style, effModel);
    const maxRetries = Math.max(0, params.maxRetries ?? 3);
    const baseDelayMs = Math.max(10, params.retryBaseDelayMs ?? 400);

    let response: any;
    let lastError: unknown;
    for (let attempt = 0; attempt <= maxRetries; attempt++) {
      try {
        response = await this.client.interactions.create(payload);
        break;
      } catch (err) {
        lastError = err;
        if (attempt >= maxRetries || !isTransientError(err)) {
          throw err;
        }
        const jitter = Math.random() * 100;
        await new Promise((resolve) =>
          setTimeout(resolve, baseDelayMs * Math.pow(2, attempt) + jitter),
        );
      }
    }
    if (!response) {
      throw lastError instanceof Error ? lastError : new Error(String(lastError || "Gemini TTS failed"));
    }

    const b64Audio = extractBase64Audio(response);
    const wavBuffer = Buffer.from(b64Audio, "base64");
    const durationSec = getWavDurationSeconds(wavBuffer);

    const usage = (response?.usage && typeof response.usage === "object") ? response.usage : {};
    const cleanText = stripAudioControlTags(params.text);
    const cleanStyle = String(params.style || "").trim();

    let inputTokens = modalityTokens(usage.input_tokens_by_modality, "text");
    if (inputTokens <= 0) {
      inputTokens = Number(usage.total_input_tokens ?? usage.input_tokens ?? 0) || 0;
    }
    if (inputTokens <= 0) {
      inputTokens = Math.max(1, Math.ceil((cleanText.length + cleanStyle.length) / 4));
    }

    let outputTokens = modalityTokens(usage.output_tokens_by_modality, "audio");
    if (outputTokens <= 0) {
      outputTokens = Number(usage.total_output_tokens ?? usage.output_tokens ?? 0) || 0;
    }
    if (outputTokens <= 0 && durationSec > 0) {
      outputTokens = Math.max(1, Math.round(durationSec * 25));
    }

    const costUsd = estimateGeminiTtsCostUsd(effModel, inputTokens, outputTokens, params.now);

    if (this.runContext?.ledger) {
      try {
        this.runContext.ledger.reconcile({
          run_id: this.runContext.runId,
          phase: "storyboard",
          shot_id: params.shotId,
          shot: params.shotId,
          provider: "gemini-tts",
          model: effModel,
          purpose: "tts",
          actual_cost: costUsd,
          tokens: { input: inputTokens, output: outputTokens },
          duration_ms: Math.round(durationSec * 1000),
          currency: "USD",
        });
      } catch {
        // Best-effort ledger write
      }
    }

    return {
      wavBuffer,
      costUsd,
      durationSec: Number(durationSec.toFixed(3)),
      inputTokens,
      outputTokens,
      model: effModel,
      voiceId: params.voiceId,
    };
  }
}
