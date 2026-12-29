import crypto from "node:crypto";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import { execa } from "execa";
import type { DirectorSequence, DirectorShot } from "../../schemas/director-sequence";
import type { AudioDeliveryControls } from "../../utils/audio-control-tags";
import { normalizeSpeakerKey } from "./voice-utils";

export interface TableReadCue {
  line_id: string;
  scene_id?: string;
  episode_num?: number | null;
  segment_type?: string;
  speaker?: string;
  extension?: string;
  text?: string;
  normalized_text?: string;
  tagged_text?: string;
  gemini_text?: string;
  gemini_style?: string;
  audio_controls?: AudioDeliveryControls;
  pause_after_ms?: number;
}

export interface TableReadData {
  episode_num?: number;
  engine?: string;
  tts_model?: string;
  tts_cost_usd?: number;
  tag_mode?: string;
  tag_cost_usd?: number;
  voice_casting?: Record<string, string>;
  voice_casting_details?: Record<string, Record<string, unknown>>;
  cue_sheet: TableReadCue[];
}

export type TableReadMatchType = "exact" | "merged" | "substring_metadata_only";

export interface TableReadShotMatch {
  shotId: string;
  matchType: TableReadMatchType;
  cues: TableReadCue[];
  clipPaths: string[];
  audioReusable: boolean;
  audioControls?: AudioDeliveryControls;
  geminiText?: string;
  geminiStyle?: string;
}

interface IndexedDialogueCue {
  cue: TableReadCue;
  cueIndex: number;
  chunkIdx: number;
  normSpeaker: string;
  normText: string;
  clipPath: string | null;
}

const HIGGS_TAG_RE = /<\|[^|>]*\|>/g;
const ANGLE_TAG_RE = /<[^>]+>/g;
const BRACKET_TAG_RE = /\[[^\]]+\]/g;

/**
 * Normalizes dialogue text for cross-artifact matching between `table_read.json`
 * and `director_sequence.json` (strips inline tags, brackets, and punctuation).
 */
export function normalizeDialogueForMatch(text: string): string {
  return String(text || "")
    .replace(HIGGS_TAG_RE, " ")
    .replace(ANGLE_TAG_RE, " ")
    .replace(BRACKET_TAG_RE, " ")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

/**
 * Serializes a flat primitive JSON object identically to Python's
 * `json.dumps(payload, sort_keys=True)` (uses `", "` and `": "` separators),
 * ensuring 100% SHA-256 parity with `scripts/feature_writer/verify/table_read.py`.
 */
function pythonJsonDumpsSorted(obj: Record<string, string | number | null>): string {
  const keys = Object.keys(obj).sort();
  const pairs = keys.map((k) => `${JSON.stringify(k)}: ${JSON.stringify(obj[k])}`);
  return `{${pairs.join(", ")}}`;
}

/**
 * Computes the exact 12-hex-char clip cache key produced by Python's
 * `_clip_cache_key()` in `scripts/feature_writer/verify/table_read.py`.
 */
export function computeTableReadClipCacheKey(params: {
  engine: string;
  workflowId: string;
  voiceId: string;
  referenceText: string;
  text: string;
  seed: number | null;
}): string {
  const serialized = pythonJsonDumpsSorted({
    engine: params.engine,
    ref_text: params.referenceText,
    seed: params.seed,
    text: params.text,
    voice: params.voiceId,
    workflow: params.workflowId,
  });
  return crypto.createHash("sha256").update(serialized, "utf-8").digest("hex").slice(0, 12);
}

/**
 * Resolves a `--table-read` CLI argument (file or directory) to a concrete `*_table_read.json` path.
 */
export function resolveTableReadJsonPath(
  tableReadArg: string,
  sequence: DirectorSequence,
): string {
  const resolved = path.resolve(tableReadArg);
  if (!fsSync.existsSync(resolved)) {
    throw new Error(`Table-read path not found: ${resolved}`);
  }
  const stat = fsSync.statSync(resolved);
  if (stat.isFile()) {
    return resolved;
  }

  // Directory: try matching episode number from sequence metadata or movie_id
  const epFromMeta = Number((sequence.metadata as any)?.series?.episode);
  const epMatch = /ep[_-]?(\d+)/i.exec(sequence.movie_id || "");
  const epNum = Number.isFinite(epFromMeta) && epFromMeta > 0
    ? epFromMeta
    : epMatch
      ? parseInt(epMatch[1], 10)
      : null;

  if (epNum !== null && Number.isFinite(epNum) && epNum > 0) {
    const candidate = path.join(resolved, `ep${String(epNum).padStart(2, "0")}_table_read.json`);
    if (fsSync.existsSync(candidate)) {
      return candidate;
    }
  }

  const found = fsSync
    .readdirSync(resolved)
    .filter((f) => f.endsWith("_table_read.json") || f === "table_read.json")
    .sort();
  if (found.length === 1) {
    return path.join(resolved, found[0]);
  }
  throw new Error(
    found.length === 0
      ? `No *_table_read.json file found in directory: ${resolved}`
      : `Multiple table-read JSON files found in ${resolved} (${found.join(", ")}); specify the exact file path with --table-read.`,
  );
}

/**
 * Loads and validates basic structure of a `*_table_read.json` file.
 */
export function loadTableReadData(
  tableReadArg: string,
  sequence: DirectorSequence,
): { tableReadPath: string; data: TableReadData } {
  const tableReadPath = resolveTableReadJsonPath(tableReadArg, sequence);
  const raw = JSON.parse(fsSync.readFileSync(tableReadPath, "utf-8")) as TableReadData;
  if (!raw || typeof raw !== "object" || !Array.isArray(raw.cue_sheet)) {
    throw new Error(`Invalid table-read JSON at ${tableReadPath}: expected object with cue_sheet array.`);
  }
  return { tableReadPath, data: raw };
}

/**
 * Extracts normalized speaker -> Gemini voice ID casting from a Gemini table-read JSON,
 * excluding NARRATOR.
 */
export function extractTableReadGeminiCasting(data: TableReadData): Record<string, string> {
  if ((data.engine || "").trim().toLowerCase() !== "gemini") {
    return {};
  }
  const casting = data.voice_casting;
  if (!casting || typeof casting !== "object" || Array.isArray(casting)) {
    return {};
  }
  const out: Record<string, string> = {};
  for (const [speaker, voiceId] of Object.entries(casting)) {
    const key = normalizeSpeakerKey(speaker);
    const val = String(voiceId || "").trim();
    if (!key || key === "NARRATOR" || !val) continue;
    out[key] = val;
  }
  return out;
}

function resolveLinesDir(tableReadPath: string, data: TableReadData): string | null {
  const parentDir = path.dirname(tableReadPath);
  const epNum = Number(data.episode_num);
  if (Number.isFinite(epNum) && epNum > 0) {
    const epDir = path.join(parentDir, `ep${String(epNum).padStart(2, "0")}_lines`);
    if (fsSync.existsSync(epDir) && fsSync.statSync(epDir).isDirectory()) {
      return epDir;
    }
  }
  const baseMatch = /^(ep\d+)_table_read\.json$/i.exec(path.basename(tableReadPath));
  if (baseMatch) {
    const guessed = path.join(parentDir, `${baseMatch[1].toLowerCase()}_lines`);
    if (fsSync.existsSync(guessed) && fsSync.statSync(guessed).isDirectory()) {
      return guessed;
    }
  }
  return null;
}

function resolveCueClipPath(
  cue: TableReadCue,
  rowIdxOneBased: number,
  chunkIdx: number,
  data: TableReadData,
  linesDir: string | null,
  dirFiles: string[] | null,
): string | null {
  if (!linesDir) return null;
  const engine = String(data.engine || "").trim().toLowerCase();
  const lineId = String(cue.line_id || `L${String(rowIdxOneBased).padStart(4, "0")}`);
  const chunkStr = String(chunkIdx).padStart(3, "0");

  if (engine === "gemini") {
    const casting = data.voice_casting || {};
    const spUpper = String(cue.speaker || "").trim().toUpperCase();
    const defaultFallback = casting.NARRATOR || Object.values(casting)[0] || "";
    const voiceId = casting[spUpper] || defaultFallback;
    const gText = String(cue.gemini_text || cue.normalized_text || cue.text || "").trim();
    const gStyle = String(cue.gemini_style || "").trim();
    const model = String(data.tts_model || "gemini-3.8-flash-tts").trim();
    const key = computeTableReadClipCacheKey({
      engine: "gemini",
      workflowId: model,
      voiceId,
      referenceText: gStyle,
      text: gText,
      seed: null,
    });
    const exactPath = path.join(linesDir, `${lineId}_${chunkStr}_${key}.wav`);
    if (fsSync.existsSync(exactPath) && fsSync.statSync(exactPath).size > 0) {
      return exactPath;
    }
  }

  // Unique prefix fallback for any engine (gemini/higgs3/kokoro)
  if (dirFiles) {
    const prefix = `${lineId}_${chunkStr}_`;
    const candidates = dirFiles.filter(
      (f) => f.startsWith(prefix) && (f.endsWith(".wav") || f.endsWith(".mp3")),
    );
    if (candidates.length === 1) {
      const fullPath = path.join(linesDir, candidates[0]);
      if (fsSync.existsSync(fullPath) && fsSync.statSync(fullPath).size > 0) {
        return fullPath;
      }
    }
  }

  return null;
}

function buildIndexedDialogueCues(
  data: TableReadData,
  tableReadPath: string,
): IndexedDialogueCue[] {
  const linesDir = resolveLinesDir(tableReadPath, data);
  const dirFiles = linesDir ? fsSync.readdirSync(linesDir) : null;
  const engine = String(data.engine || "").trim().toLowerCase();

  const indexed: IndexedDialogueCue[] = [];
  let chunkIdx = 0;

  for (let i = 0; i < data.cue_sheet.length; i++) {
    const cue = data.cue_sheet[i];
    const segType = String(cue.segment_type || "dialogue").trim().toLowerCase();

    // Mirror Python's chunk_idx counting across ALL non-empty cues in cue_sheet
    // (for gemini, g_text = gemini_text || normalized_text || text).
    const activeText =
      engine === "gemini"
        ? String(cue.gemini_text || cue.normalized_text || cue.text || "").trim()
        : String(cue.tagged_text || cue.normalized_text || cue.text || "").trim();
    if (!activeText) continue;
    chunkIdx++;

    if (segType !== "dialogue") continue;
    const normSpeaker = normalizeSpeakerKey(cue.speaker || "");
    const normText = normalizeDialogueForMatch(cue.text || cue.normalized_text || "");
    if (!normSpeaker || !normText) continue;

    const clipPath = resolveCueClipPath(cue, i + 1, chunkIdx, data, linesDir, dirFiles);
    indexed.push({
      cue,
      cueIndex: i,
      chunkIdx,
      normSpeaker,
      normText,
      clipPath,
    });
  }

  return indexed;
}

/**
 * Matches dialogue shots in `sequence` against `table_read.json` dialogue cues.
 * Supports:
 * 1. Exact 1-to-1 `(speaker, text)` match (chronological preference)
 * 2. Merged consecutive same-speaker dialogue cue span (2-4 cues, same `scene_id`)
 * 3. Substring metadata-only fallback (no audio reuse)
 */
export function matchSequenceToTableRead(
  sequence: DirectorSequence,
  data: TableReadData,
  tableReadPath: string,
  options?: { targetEngine?: "kokoro" | "gemini" },
): Map<string, TableReadShotMatch> {
  const results = new Map<string, TableReadShotMatch>();
  const dialCues = buildIndexedDialogueCues(data, tableReadPath);
  const trEngine = String(data.engine || "").trim().toLowerCase();
  const engineAllowsAudioReuse =
    !options?.targetEngine || trEngine === options.targetEngine;

  const consumed = new Set<number>();

  const dialogueShots: DirectorShot[] = [];
  for (const sc of sequence.scenes || []) {
    for (const sh of sc.shots || []) {
      if (sh.dialogue && String(sh.dialogue.text || "").trim()) {
        dialogueShots.push(sh);
      }
    }
  }

  for (const shot of dialogueShots) {
    const sp = normalizeSpeakerKey(shot.dialogue!.speaker_id);
    const tx = normalizeDialogueForMatch(shot.dialogue!.text);
    if (!sp || !tx) continue;

    // 1. Exact 1-to-1 match (prefer unconsumed cue in script order)
    let exactIdx = dialCues.findIndex(
      (item, idx) => !consumed.has(idx) && item.normSpeaker === sp && item.normText === tx,
    );
    if (exactIdx < 0) {
      exactIdx = dialCues.findIndex(
        (item) => item.normSpeaker === sp && item.normText === tx,
      );
    }
    if (exactIdx >= 0) {
      consumed.add(exactIdx);
      const hit = dialCues[exactIdx];
      const clipPaths = hit.clipPath ? [hit.clipPath] : [];
      results.set(shot.shot_id, {
        shotId: shot.shot_id,
        matchType: "exact",
        cues: [hit.cue],
        clipPaths,
        audioReusable: engineAllowsAudioReuse && clipPaths.length === 1,
        audioControls: hit.cue.audio_controls,
        geminiText: hit.cue.gemini_text,
        geminiStyle: hit.cue.gemini_style,
      });
      continue;
    }

    // 2. Merged consecutive same-speaker dialogue cue span (2-4 cues within same scene)
    let mergedSpan: number[] | null = null;
    for (let i = 0; i < dialCues.length; i++) {
      if (consumed.has(i) || dialCues[i].normSpeaker !== sp) continue;
      const startScene = dialCues[i].cue.scene_id;
      const acc: string[] = [dialCues[i].normText];
      const spanIdxs: number[] = [i];

      for (let j = i + 1; j < Math.min(dialCues.length, i + 4); j++) {
        if (consumed.has(j)) break;
        if (dialCues[j].normSpeaker !== sp) break;
        if (startScene && dialCues[j].cue.scene_id && dialCues[j].cue.scene_id !== startScene) {
          break;
        }
        acc.push(dialCues[j].normText);
        spanIdxs.push(j);
        if (acc.join(" ") === tx) {
          mergedSpan = spanIdxs;
          break;
        }
      }
      if (mergedSpan) break;
    }
    if (mergedSpan) {
      const cues: TableReadCue[] = [];
      const clipPaths: string[] = [];
      let allHaveClips = true;
      for (const idx of mergedSpan) {
        consumed.add(idx);
        const item = dialCues[idx];
        cues.push(item.cue);
        if (item.clipPath) {
          clipPaths.push(item.clipPath);
        } else {
          allHaveClips = false;
        }
      }
      const joinedGeminiText = cues
        .map((c) => String(c.gemini_text || c.normalized_text || c.text || "").trim())
        .filter(Boolean)
        .join(" ");
      const firstStyle = cues.map((c) => String(c.gemini_style || "").trim()).find(Boolean) || "";
      results.set(shot.shot_id, {
        shotId: shot.shot_id,
        matchType: "merged",
        cues,
        clipPaths: allHaveClips ? clipPaths : [],
        audioReusable: engineAllowsAudioReuse && allHaveClips && clipPaths.length === cues.length,
        audioControls: cues[0].audio_controls,
        geminiText: joinedGeminiText || undefined,
        geminiStyle: firstStyle || undefined,
      });
      continue;
    }

    // 3. Substring metadata-only fallback (no audio reuse)
    const subHit = dialCues.find(
      (item) =>
        item.normSpeaker === sp &&
        item.normText.length > 0 &&
        (tx.includes(item.normText) || item.normText.includes(tx)),
    );
    if (subHit) {
      results.set(shot.shot_id, {
        shotId: shot.shot_id,
        matchType: "substring_metadata_only",
        cues: [subHit.cue],
        clipPaths: [],
        audioReusable: false,
        audioControls: subHit.cue.audio_controls,
        geminiStyle: subHit.cue.gemini_style,
      });
    }
  }

  return results;
}

/**
 * Transcodes a single matched table-read clip or concatenates multiple merged clips
 * (with a brief silence gap between cues) into a normalized 24 kHz mono MP3.
 */
export async function importTableReadAudioClip(
  clipPaths: string[],
  outputMp3Path: string,
  interLinePauseMs: number = 250,
): Promise<void> {
  if (clipPaths.length === 0) {
    throw new Error("importTableReadAudioClip requires at least one clip path.");
  }
  await fs.mkdir(path.dirname(outputMp3Path), { recursive: true });

  if (clipPaths.length === 1) {
    await execa("ffmpeg", [
      "-y",
      "-i",
      path.resolve(clipPaths[0]),
      "-c:a",
      "libmp3lame",
      "-ar",
      "24000",
      "-ac",
      "1",
      "-b:a",
      "192k",
      path.resolve(outputMp3Path),
    ]);
    return;
  }

  const pauseSec = Math.max(0, interLinePauseMs) / 1000;
  const inputArgs: string[] = [];
  const filterParts: string[] = [];
  const concatLabels: string[] = [];

  for (let i = 0; i < clipPaths.length; i++) {
    inputArgs.push("-i", path.resolve(clipPaths[i]));
    filterParts.push(`[${i}:a]aresample=24000,aformat=sample_fmts=fltp:channel_layouts=mono[a${i}]`);
    concatLabels.push(`[a${i}]`);
    if (pauseSec > 0 && i < clipPaths.length - 1) {
      filterParts.push(`anullsrc=r=24000:cl=mono,atrim=duration=${pauseSec.toFixed(3)}[s${i}]`);
      concatLabels.push(`[s${i}]`);
    }
  }

  filterParts.push(`${concatLabels.join("")}concat=n=${concatLabels.length}:v=0:a=1[out]`);

  await execa("ffmpeg", [
    "-y",
    ...inputArgs,
    "-filter_complex",
    filterParts.join(";"),
    "-map",
    "[out]",
    "-c:a",
    "libmp3lame",
    "-ar",
    "24000",
    "-ac",
    "1",
    "-b:a",
    "192k",
    path.resolve(outputMp3Path),
  ]);
}
