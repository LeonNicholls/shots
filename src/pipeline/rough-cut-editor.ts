import { execa } from 'execa';
import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import path from 'node:path';
import type { DirectorSequence, DirectorShot } from '../schemas/director-sequence';
import type { RenderManifest, RenderManifestShot } from '../schemas/render-manifest';
import type { CutawayDecision, EditDecision, EditDecisionList, EDLAudioTrack } from '../schemas/edl-schema';
import {
  buildLensPassFilterChain,
  ShotAssembler,
  trimRepeatedSpeechTail,
  type LensPassPreset,
  type SpeechBounds,
  type WhisperWordTimestamp,
} from '../utils/shot-assembler';
import {
  buildContiguousSceneSpans,
  loadSoundManifest,
  masterMovieAudio,
  mixTimelineSoundBed,
  type SoundManifest,
} from '../utils/timeline-audio-mixer';
import {
  BT709_SETPARAMS_FILTER,
  buildH264DeliveryArgs,
  canStreamCopyConcat,
  probeMediaStreams,
  withAtomicMediaOutput,
} from '../utils/media-io';
import {
  planSceneShotColorMatches,
  resolveShotDeflickerFilter,
  type DeflickerMode,
} from '../utils/video-finishing';
import { hasDirectorSpeakableDialogue } from './director-orchestrator';

export interface RoughCutOptions {
  /** Pre-speech silence handle to preserve in seconds (default: 0.25s) */
  preHandleSec?: number;
  /** Post-speech silence handle to preserve in seconds (default: 0.35s) */
  postHandleSec?: number;
  /** Enable automatic silence trimming on dialogue clips (default: true) */
  autoTrim?: boolean;
  /** Keep duplicate prop INSERT shots instead of deduplicating (default: false) */
  keepDuplicates?: boolean;
  /** Keep animated wide/medium beat-transition shots on V1 (default: false) */
  keepTransitions?: boolean;
  /** Frame rate for timeline quantization (default: 24) */
  frameRate?: number;
  /** Skip running FFmpeg video rendering (build EDL/timelines only) */
  dryRun?: boolean;
  /** Boundary audio crossfade/fade-smoothing duration in seconds across V1 spine cuts (default: 0.18s) */
  audioCrossfadeSec?: number;
  /** Mix a subtle continuous room-tone bed across V1 spine cuts so room tone shifts never feel abrupt (default: true) */
  roomToneBed?: boolean;
  /** Skip mixing scene-level music from audio/sound_manifest.json */
  skipMusic?: boolean;
  /** Skip mixing scene-level room tone from audio/sound_manifest.json */
  skipRoomTone?: boolean;
  /** Playback volume multiplier for continuous scene music (default: 0.30) */
  musicVolume?: number;
  /** Sidechain-duck music under dialogue/SFX bus (default: true) */
  duckMusic?: boolean;
  /** Unified finishing optical lens pass preset applied in the single segment encode */
  lensPass?: LensPassPreset;
  /** Cut-aware per-shot FFmpeg temporal deflicker mode (default: 'auto') */
  deflicker?: DeflickerMode;
  /** Apply conservative per-scene exposure/WB shot matching (default: true) */
  matchShots?: boolean;
  /** Strength for per-scene shot color matching in [0, 1] (default: 0.75) */
  matchShotsStrength?: number;
  /** Apply single two-pass BS.1770-4 audio mastering onto edited_movie.mp4 (default: true) */
  masterAudio?: boolean;
  /** Integrated loudness target in LUFS for mastering (default: -16.5) */
  targetLufs?: number;
  /** True-peak ceiling in dBTP for mastering (default: -1.6) */
  ceilingDbtp?: number;
}

export interface RoughCutShotSummary {
  shot_id: string;
  role: 'spine_dialogue' | 'spine_bookend' | 'spine_transition' | 'cutaway_v2' | 'dropped';
  reason: string;
  original_duration_s: number;
  edited_duration_s: number;
  trim_in_s?: number;
  trim_out_s?: number;
  host_shot_id?: string;
  offset_on_host_s?: number;
  placement?: 'cutaway' | 'l_cut' | 'j_cut';
}

export interface RoughCutResult {
  edl: EditDecisionList;
  editedMoviePath?: string;
  edlPath: string;
  otioPath: string;
  fcpxmlPath: string;
  summary: {
    totalShotsInSequence: number;
    spineShotCount: number;
    dialogueSpineCount: number;
    cutawayCount: number;
    droppedCount: number;
    rawSpineDurationSec: number;
    trimmedSpineDurationSec: number;
    silenceSavedSec: number;
    shots: RoughCutShotSummary[];
  };
}

interface ClassifiedShot {
  index: number;
  shot: DirectorShot;
  manifestShot?: RenderManifestShot;
  role: 'spine_dialogue' | 'spine_bookend' | 'spine_transition' | 'cutaway_v2' | 'dropped';
  cutawayKind?: 'reaction' | 'insert' | 'accent';
  reason: string;
}

export interface ProbedSpineClip {
  classified: ClassifiedShot;
  sourcePath?: string;
  absSourcePath?: string;
  mediaDurationSec: number;
  sourceInSec: number;
  sourceOutSec: number;
  trimmedDurationSec: number;
  speechBounds?: SpeechBounds | null;
  attachedCutaways: ClassifiedShot[];
}

const TRIGGER_STOPWORDS = new Set([
  'the', 'and', 'for', 'with', 'from', 'into', 'onto', 'over', 'under', 'that', 'this',
  'these', 'those', 'his', 'her', 'their', 'your', 'our', 'shot', 'insert', 'close',
  'closeup', 'macro', 'tight', 'view', 'camera', 'frame', 'shows', 'showing', 'resting',
  'sitting', 'standing', 'table', 'desk', 'room', 'floor', 'wall', 'hand', 'hands',
  'fingers', 'slightly', 'slowly', 'prop',
]);

/**
 * Resolves the host-local timestamp (in seconds from `host.sourceInSec`) where the speaker
 * utters the trigger noun associated with a V2 prop insert cutaway (e.g. "decanter", "notepad", "sediment").
 * Uses `whisper_words.json` word timestamps when available, or pause-aware word-index interpolation
 * across `[speechStartLocal, speechEndLocal]`.
 */
export function resolveTriggerWordOffsetSec(
  cutawayShot: DirectorShot,
  host: Pick<ProbedSpineClip, 'classified' | 'sourceInSec' | 'trimmedDurationSec' | 'speechBounds'>,
  outDir?: string,
): number | null {
  const dialogueText = (host.classified.shot.dialogue?.text || '').trim();
  if (!dialogueText) return null;

  // 1. Extract candidate trigger tokens from cutaway subject & visual/action descriptions
  const rawSubject = (cutawayShot.subject || '').replace(/^PROP_/i, '');
  const subjectTokens = rawSubject
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter((t) => t.length >= 3 && !TRIGGER_STOPWORDS.has(t));

  const descText = `${cutawayShot.action_description || ''} ${cutawayShot.visual_details || ''}`.toLowerCase();
  const descTokens = descText
    .split(/[^a-z0-9]+/)
    .filter((t) => t.length >= 4 && !TRIGGER_STOPWORDS.has(t));

  // Prioritize subject tokens first, then specific descriptive nouns
  const triggerTokens = Array.from(new Set([...subjectTokens, ...descTokens]));
  if (triggerTokens.length === 0) return null;

  const matchesToken = (word: string, token: string): boolean => {
    const cleanWord = word.toLowerCase().replace(/[^a-z0-9]/g, '');
    if (!cleanWord || cleanWord.length < 3) return false;
    if (cleanWord === token) return true;
    if (cleanWord.length >= 4 && token.length >= 4) {
      const stemLen = Math.min(cleanWord.length, token.length, 6);
      if (cleanWord.slice(0, stemLen) === token.slice(0, stemLen)) return true;
    }
    return false;
  };

  // 2. Check for Whisper word-level timestamps on host speechBounds or on disk
  let whisperWords: WhisperWordTimestamp[] | undefined = (
    host.speechBounds as (SpeechBounds & { whisperWords?: WhisperWordTimestamp[] }) | null | undefined
  )?.whisperWords;

  if (!whisperWords && outDir) {
    const whisperPath = path.join(outDir, 'shots', host.classified.shot.shot_id, 'whisper_words.json');
    if (fsSync.existsSync(whisperPath)) {
      try {
        const parsed = JSON.parse(fsSync.readFileSync(whisperPath, 'utf-8'));
        if (Array.isArray(parsed)) {
          whisperWords = parsed;
        }
      } catch {
        // Ignore malformed whisper_words.json
      }
    }
  }

  if (whisperWords && whisperWords.length > 0) {
    // Search subject tokens first for highest specificity, then description tokens
    for (const token of triggerTokens) {
      const matched = whisperWords.find((w) => matchesToken(w.word, token));
      if (matched) {
        return Math.max(0, Number((matched.start - host.sourceInSec - 0.15).toFixed(4)));
      }
    }
  }

  // 3. Fallback: word-index fractional interpolation across [speechStartLocal, speechEndLocal]
  const dialogueWords = dialogueText
    .split(/\s+/)
    .map((w) => w.replace(/[^a-zA-Z0-9'-]/g, ''))
    .filter(Boolean);
  if (dialogueWords.length === 0) return null;

  let matchedIdx = -1;
  for (const token of triggerTokens) {
    const idx = dialogueWords.findIndex((w) => matchesToken(w, token));
    if (idx !== -1) {
      matchedIdx = idx;
      break;
    }
  }
  if (matchedIdx === -1) return null;

  const speechStartLocal = host.speechBounds
    ? Math.max(0, host.speechBounds.speechStartSec - host.sourceInSec)
    : 0.25;
  const speechEndLocal = host.speechBounds
    ? Math.min(host.trimmedDurationSec, Math.max(speechStartLocal + 0.8, host.speechBounds.speechEndSec - host.sourceInSec))
    : Math.max(speechStartLocal + 0.8, host.trimmedDurationSec - 0.35);

  const frac = dialogueWords.length > 1 ? matchedIdx / (dialogueWords.length - 1) : 0.5;
  const rawLocalOffset = speechStartLocal + frac * (speechEndLocal - speechStartLocal) - 0.15;
  return Math.max(0, Number(rawLocalOffset.toFixed(4)));
}

/**
 * Automated Rough-Cut Editor (`director edit`).
 *
 * Implements the 4-step deterministic film-editing workflow without LLM frame guessing:
 * 1. Lock the Dialogue Spine on Track V1/A1 so zero dialogue is ever lost.
 * 2. Convert Reactions & Prop Inserts into Track V2 Cutaways (mid-monologue & L/J-cuts)
 *    over continuous V1 dialogue audio.
 * 3. Auto-Trim Silence Handles outside `[t_start - 0.25s, t_end + 0.35s]` on every dialogue clip.
 * 4. Export both `edited_movie.mp4` and multi-track `timeline.otio` / `timeline.fcpxml` (V1/A1 + V2).
 */
export class RoughCutEditor {
  private shotAssembler: ShotAssembler;

  constructor(shotAssembler?: ShotAssembler) {
    this.shotAssembler = shotAssembler ?? new ShotAssembler();
  }

  /**
   * Checks whether a shot's styled image is missing or identical to the raw 3D mannequin beauty render.
   */
  public isUnstyledMannequinShot(shotId: string, outDir?: string): boolean {
    if (!outDir) return false;
    const shotDir = path.join(outDir, 'shots', shotId);
    const beautyPath = path.join(shotDir, 'beauty.png');
    const styledBasePath = path.join(shotDir, 'styled_base.png');
    if (!fsSync.existsSync(beautyPath)) return false;
    if (!fsSync.existsSync(styledBasePath)) return true;
    try {
      const beautyStat = fsSync.statSync(beautyPath);
      const styledStat = fsSync.statSync(styledBasePath);
      if (beautyStat.size === styledStat.size) {
        const beautyBuf = fsSync.readFileSync(beautyPath);
        const styledBuf = fsSync.readFileSync(styledBasePath);
        if (beautyBuf.equals(styledBuf)) {
          return true;
        }
      }
    } catch {
      return false;
    }
    return false;
  }

  /**
   * Normalizes posture strings ('seated'/'sitting' -> 'sitting', 'standing' -> 'standing') for comparison.
   */
  private normalizePosture(posture?: string): string {
    if (!posture) return '';
    const p = posture.trim().toLowerCase();
    if (p === 'seated' || p === 'sitting' || p.includes('sit')) return 'sitting';
    if (p === 'standing' || p.includes('stand')) return 'standing';
    return p;
  }

  /**
   * Reads the rendered posture of a character in a shot's metadata file (if present on disk).
   */
  private readRenderedPosture(
    shotId: string,
    charId: string,
    outDir: string | undefined,
    useEndFrame: boolean,
  ): string | undefined {
    if (!outDir) return undefined;
    const metaFile = useEndFrame ? 'metadata_end.json' : 'metadata.json';
    const metaPath = path.join(outDir, 'shots', shotId, metaFile);
    if (!fsSync.existsSync(metaPath)) return undefined;
    try {
      const raw = JSON.parse(fsSync.readFileSync(metaPath, 'utf-8'));
      const chars = Array.isArray(raw?.characters_in_frame) ? raw.characters_in_frame : [];
      const match = chars.find(
        (c: { character_id?: string }) => (c.character_id || '').toUpperCase() === charId.toUpperCase(),
      );
      return match?.posture ? this.normalizePosture(match.posture) : undefined;
    } catch {
      return undefined;
    }
  }

  /**
   * Returns true if `shots/<shotId>/metadata.json` exists and reports at least one character's
   * face visible to the camera (`facing_camera === true` with significant screen occupancy),
   * indicating a silent character close-up rather than a pure prop/hands insert.
   */
  private hasVisibleCharacterFaceInMetadata(shotId: string, outDir?: string): boolean {
    if (!outDir) return false;
    const metaPath = path.join(outDir, 'shots', shotId, 'metadata.json');
    if (!fsSync.existsSync(metaPath)) return false;
    try {
      const raw = JSON.parse(fsSync.readFileSync(metaPath, 'utf-8'));
      const chars = Array.isArray(raw?.characters_in_frame) ? raw.characters_in_frame : [];
      return chars.some((c: { facing_camera?: boolean; box_2d?: number[] }) => {
        if (!c?.facing_camera) return false;
        if (Array.isArray(c.box_2d) && c.box_2d.length === 4) {
          const width = Math.abs(c.box_2d[2] - c.box_2d[0]);
          const height = Math.abs(c.box_2d[3] - c.box_2d[1]);
          return width * height >= 0.08;
        }
        return true;
      });
    } catch {
      return false;
    }
  }

  /**
   * Returns uppercase character IDs whose faces are visible in `shots/<shotId>/metadata.json`.
   */
  private getVisibleCharacterIdsInMetadata(shotId: string, outDir?: string): Set<string> {
    const ids = new Set<string>();
    if (!outDir) return ids;
    const metaPath = path.join(outDir, 'shots', shotId, 'metadata.json');
    if (!fsSync.existsSync(metaPath)) return ids;
    try {
      const raw = JSON.parse(fsSync.readFileSync(metaPath, 'utf-8'));
      const chars = Array.isArray(raw?.characters_in_frame) ? raw.characters_in_frame : [];
      for (const c of chars) {
        if (c?.character_id && c?.facing_camera !== false) {
          ids.add(String(c.character_id).toUpperCase().trim());
        }
      }
    } catch {
      // ignore metadata read errors
    }
    return ids;
  }

  /**
   * Detects when a two-frame transition shot rotates the camera by more than 90 degrees
   * between metadata.json and metadata_end.json (e.g. flipping from the East wall to the West wall),
   * which causes first-last-frame video models (flf2v) to cross-fade disjoint backgrounds.
   */
  private isOppositeWallFlipTransition(shotId: string, outDir?: string): boolean {
    if (!outDir) return false;
    const startMetaPath = path.join(outDir, 'shots', shotId, 'metadata.json');
    const endMetaPath = path.join(outDir, 'shots', shotId, 'metadata_end.json');
    if (!fsSync.existsSync(startMetaPath) || !fsSync.existsSync(endMetaPath)) return false;
    try {
      const startMeta = JSON.parse(fsSync.readFileSync(startMetaPath, 'utf-8'));
      const endMeta = JSON.parse(fsSync.readFileSync(endMetaPath, 'utf-8'));
      const startYaw = startMeta?.camera?.rotation_euler_rad?.[2];
      const endYaw = endMeta?.camera?.rotation_euler_rad?.[2];
      if (typeof startYaw === 'number' && typeof endYaw === 'number') {
        let diff = Math.abs(endYaw - startYaw) % (2 * Math.PI);
        if (diff > Math.PI) diff = 2 * Math.PI - diff;
        if (diff > Math.PI / 2) {
          return true;
        }
      }
      return false;
    } catch {
      return false;
    }
  }

  /**
   * Classifies all shots in the scene into V1 spine, V2 cutaways, or dropped coverage.
   */
  public classifyShots(
    sequence: DirectorSequence,
    manifest?: RenderManifest,
    options: RoughCutOptions = {},
    outDir?: string,
  ): ClassifiedShot[] {
    const scenes = sequence.scenes || [];
    const shots: DirectorShot[] = [];
    const sceneRanges: Array<{
      sceneId: string;
      startIdx: number;
      endIdx: number;
      firstDialogueIdx: number;
      lastDialogueIdx: number;
      beats: string[];
    }> = [];
    const sceneMetaByShotIdx: Array<{
      sceneId: string;
      startIdx: number;
      endIdx: number;
      firstDialogueIdx: number;
      lastDialogueIdx: number;
    }> = [];
    const beatToSceneRange = new Map<string, (typeof sceneRanges)[number]>();

    for (const sc of scenes) {
      const scShots = sc.shots || [];
      if (scShots.length === 0) continue;
      const startIdx = shots.length;
      let firstDialogueIdx = -1;
      let lastDialogueIdx = -1;
      const scBeats: string[] = [];
      for (let local = 0; local < scShots.length; local++) {
        const s = scShots[local];
        const flatIdx = startIdx + local;
        shots.push(s);
        if (hasDirectorSpeakableDialogue(s.dialogue)) {
          if (firstDialogueIdx === -1) firstDialogueIdx = flatIdx;
          lastDialogueIdx = flatIdx;
        }
        if (s.beat && !scBeats.includes(s.beat)) {
          scBeats.push(s.beat);
        }
      }
      const endIdx = shots.length - 1;
      const range = {
        sceneId: sc.scene_id,
        startIdx,
        endIdx,
        firstDialogueIdx,
        lastDialogueIdx,
        beats: scBeats,
      };
      sceneRanges.push(range);
      for (let k = startIdx; k <= endIdx; k++) {
        sceneMetaByShotIdx[k] = range;
      }
      for (const b of scBeats) {
        if (!beatToSceneRange.has(b)) beatToSceneRange.set(b, range);
      }
    }
    if (shots.length === 0) {
      return [];
    }
    const manifestIndex = new Map<string, RenderManifestShot>();
    if (manifest) {
      for (const ms of manifest.shots) {
        manifestIndex.set(ms.shot_id, ms);
      }
    }

    const propIds = new Set((sequence.props || []).map((p) => p.id.toUpperCase()));

    // Detect beats where a character changes posture (e.g. sitting -> standing) or zone across consecutive beats within the SAME scene
    const postureShiftTargetBeats = new Map<string, { charId: string; fromPosture: string; toPosture: string }>();
    const zoneShiftTargetBeats = new Set<string>();
    const worldStates = scenes.flatMap((sc) => (Array.isArray(sc.world_states) ? sc.world_states : []));
    const beatPostures = new Map<string, Record<string, string>>();
    const beatZones = new Map<string, Record<string, string>>();
    for (const ws of worldStates) {
      if (!ws?.beat_id) continue;
      const map: Record<string, string> = {};
      const zmap: Record<string, string> = {};
      if (ws.actors && typeof ws.actors === 'object') {
        for (const [aid, astate] of Object.entries(ws.actors)) {
          if (astate?.posture) {
            map[aid.toUpperCase()] = this.normalizePosture(astate.posture);
          }
          if (astate?.zone) {
            zmap[aid.toUpperCase()] = astate.zone.trim().toLowerCase();
          }
        }
      }
      const actorZones = (ws as any).actor_Zones || (ws as any).actor_zones;
      if (actorZones && typeof actorZones === 'object') {
        for (const [aid, zval] of Object.entries(actorZones)) {
          if (typeof zval === 'string' && zval.trim()) {
            zmap[aid.toUpperCase()] = zval.trim().toLowerCase();
          }
        }
      }
      beatPostures.set(ws.beat_id, map);
      beatZones.set(ws.beat_id, zmap);
    }
    for (const s of shots) {
      const postures = s.character_postures ?? (s as any).posture_constraints;
      if (!s.beat || !postures) continue;
      const existing = beatPostures.get(s.beat) ?? {};
      for (const [aid, post] of Object.entries(postures)) {
        if (typeof post === 'string' && post && !existing[aid.toUpperCase()]) {
          existing[aid.toUpperCase()] = this.normalizePosture(post);
        }
      }
      beatPostures.set(s.beat, existing);
    }

    for (const range of sceneRanges) {
      for (let bIdx = 1; bIdx < range.beats.length; bIdx++) {
        const prevBeat = range.beats[bIdx - 1];
        const currBeat = range.beats[bIdx];
        const prevMap = beatPostures.get(prevBeat) ?? {};
        const currMap = beatPostures.get(currBeat) ?? {};
        for (const [cid, currPost] of Object.entries(currMap)) {
          const prevPost = prevMap[cid];
          if (prevPost && currPost && prevPost !== currPost) {
            postureShiftTargetBeats.set(currBeat, {
              charId: cid,
              fromPosture: prevPost,
              toPosture: currPost,
            });
          }
        }

        const prevZMap = beatZones.get(prevBeat) ?? {};
        const currZMap = beatZones.get(currBeat) ?? {};
        for (const [cid, currZone] of Object.entries(currZMap)) {
          const prevZone = prevZMap[cid];
          if (prevZone && currZone && prevZone !== currZone) {
            zoneShiftTargetBeats.add(currBeat);
          }
        }
      }
    }

    // Select one transitional V1 bridge shot per posture-shift or cross-zone beat (scoped within its scene)
    const promotedTransitionIndices = new Set<number>();
    for (const [targetBeat, shift] of postureShiftTargetBeats.entries()) {
      const range = beatToSceneRange.get(targetBeat);
      const searchStart = range ? range.startIdx : 0;
      const sceneEnd = range ? range.endIdx + 1 : shots.length;
      let firstDlgInTarget = -1;
      for (let k = searchStart; k < sceneEnd; k++) {
        if (shots[k].beat === targetBeat && hasDirectorSpeakableDialogue(shots[k].dialogue)) {
          firstDlgInTarget = k;
          break;
        }
      }
      const searchEnd = firstDlgInTarget !== -1 ? firstDlgInTarget : sceneEnd;
      let transitionIdx = -1;
      let reestablishingIdx = -1;
      for (let i = searchStart; i < searchEnd; i++) {
        const s = shots[i];
        if (hasDirectorSpeakableDialogue(s.dialogue)) continue;
        if (s.end_beat === targetBeat || (s.dramatic_role === 'beat_transition' && shots[i + 1]?.beat === targetBeat)) {
          transitionIdx = i;
        } else if (
          s.beat === targetBeat &&
          (['WS', 'MWS', '2S'].includes((s.shot_type || '').toUpperCase()) ||
            /re-establishing wide shot/i.test(s.visual_details || ''))
        ) {
          reestablishingIdx = i;
        }
      }

      if (transitionIdx !== -1 && reestablishingIdx !== -1) {
        const endPostureInTrans =
          this.readRenderedPosture(shots[transitionIdx].shot_id, shift.charId, outDir, true) ??
          this.readRenderedPosture(shots[transitionIdx].shot_id, shift.charId, outDir, false);
        const endPostureInReest =
          this.readRenderedPosture(shots[reestablishingIdx].shot_id, shift.charId, outDir, true) ??
          this.readRenderedPosture(shots[reestablishingIdx].shot_id, shift.charId, outDir, false);
        if (endPostureInTrans && endPostureInTrans !== shift.toPosture && endPostureInReest === shift.toPosture) {
          promotedTransitionIndices.add(reestablishingIdx);
        } else {
          promotedTransitionIndices.add(transitionIdx);
        }
      } else if (transitionIdx !== -1) {
        promotedTransitionIndices.add(transitionIdx);
      } else if (reestablishingIdx !== -1) {
        promotedTransitionIndices.add(reestablishingIdx);
      }
    }

    // Also promote dedicated cross-zone beat_transition bridges or cross-zone re-establishing/walk shots unless they flip >90 degrees to an opposite wall (which causes flf2v cross-fades)
    for (const targetBeat of zoneShiftTargetBeats) {
      if (postureShiftTargetBeats.has(targetBeat)) continue;
      const range = beatToSceneRange.get(targetBeat);
      const searchStart = range ? range.startIdx : 0;
      const sceneEnd = range ? range.endIdx + 1 : shots.length;
      let firstDlgInTarget = -1;
      for (let k = searchStart; k < sceneEnd; k++) {
        if (shots[k].beat === targetBeat && hasDirectorSpeakableDialogue(shots[k].dialogue)) {
          firstDlgInTarget = k;
          break;
        }
      }
      const searchEnd = firstDlgInTarget !== -1 ? firstDlgInTarget : sceneEnd;
      let transitionIdx = -1;
      let reestablishingIdx = -1;
      for (let i = searchStart; i < searchEnd; i++) {
        const s = shots[i];
        if (hasDirectorSpeakableDialogue(s.dialogue)) continue;
        if (s.end_beat === targetBeat && s.dramatic_role === 'beat_transition') {
          if (this.isOppositeWallFlipTransition(s.shot_id, outDir)) continue;
          transitionIdx = i;
          break;
        } else if (
          s.beat === targetBeat &&
          (['WS', 'MWS', '2S'].includes((s.shot_type || '').toUpperCase()) ||
            /re-establishing wide shot/i.test(s.visual_details || ''))
        ) {
          if (this.isOppositeWallFlipTransition(s.shot_id, outDir)) continue;
          reestablishingIdx = i;
        }
      }
      if (transitionIdx !== -1) {
        promotedTransitionIndices.add(transitionIdx);
      } else if (reestablishingIdx !== -1) {
        promotedTransitionIndices.add(reestablishingIdx);
      }
    }

    // Early setup beats scoped per scene: beats prior to the scene's first posture shift or first 38% of beats
    const earlySetupBeats = new Set<string>();
    for (const range of sceneRanges) {
      const sceneFirstShiftIdx = range.beats.findIndex((b) => postureShiftTargetBeats.has(b));
      const sceneSetupCutoff =
        sceneFirstShiftIdx > 0
          ? sceneFirstShiftIdx
          : Math.max(1, Math.floor(range.beats.length * 0.38));
      for (const b of range.beats.slice(0, sceneSetupCutoff)) {
        earlySetupBeats.add(b);
      }
    }

    // Track beats that have consecutive same-speaker dialogue shots (e.g. split monologues shot_007 -> shot_008)
    // so bespoke prop inserts in those beats are preserved to bridge the same-speaker cut
    const beatsWithSameSpeakerPairs = new Set<string>();
    let prevDlgSpeaker = '';
    let prevDlgBeat = '';
    for (const s of shots) {
      if (!hasDirectorSpeakableDialogue(s.dialogue)) continue;
      const spk = (s.dialogue?.speaker_id || s.subject || '').toUpperCase().trim();
      const bt = s.beat || '';
      if (spk && bt && spk === prevDlgSpeaker && bt === prevDlgBeat) {
        beatsWithSameSpeakerPairs.add(bt);
      }
      prevDlgSpeaker = spk;
      prevDlgBeat = bt;
    }

    // Track bespoke (non-generic) prop inserts so generic CoverageValidator clones of the same prop can be skipped
    const bespokePropSubjects = new Set<string>();
    for (const s of shots) {
      if (hasDirectorSpeakableDialogue(s.dialogue)) continue;
      const subj = (s.subject || '').toUpperCase().trim();
      const isGenericInsert = /^Insert close-up shot of .* as .* interacts with/i.test(s.visual_details || '');
      if (
        subj &&
        !isGenericInsert &&
        (s.shot_type === 'INSERT' || s.shot_type === 'ECU' || s.dramatic_role === 'accent' || s.dramatic_role === 'climax')
      ) {
        bespokePropSubjects.add(subj);
      }
    }

    const seenGenericInsertSubjects = new Set<string>();
    const seenReactionPerPrecedingDialogue = new Set<string>();
    const seenOpeningBookendByScene = new Set<string>();
    const results: ClassifiedShot[] = [];
    let lastSeenDialogueShotId = 'opening';
    let currentSceneId: string | undefined;

    for (let i = 0; i < shots.length; i++) {
      const shot = shots[i];
      const sceneMeta = sceneMetaByShotIdx[i];
      if (sceneMeta.sceneId !== currentSceneId) {
        currentSceneId = sceneMeta.sceneId;
        lastSeenDialogueShotId = `scene_opening_${sceneMeta.sceneId}`;
      }
      const manifestShot = manifestIndex.get(shot.shot_id);
      const hasDialogue = hasDirectorSpeakableDialogue(shot.dialogue);

      // 1. Every speakable dialogue shot is locked onto the V1/A1 spine
      if (hasDialogue) {
        lastSeenDialogueShotId = shot.shot_id;
        results.push({
          index: i,
          shot,
          manifestShot,
          role: 'spine_dialogue',
          reason: `Dialogue spine (${shot.dialogue!.speaker_id})`,
        });
        continue;
      }

      // Quarantine unstyled 3D mannequin pre-vis shots before they can enter V1 or V2
      if (this.isUnstyledMannequinShot(shot.shot_id, outDir)) {
        results.push({
          index: i,
          shot,
          manifestShot,
          role: 'dropped',
          reason: 'Unstyled 3D mannequin placeholder (styled_base matches raw beauty render)',
        });
        continue;
      }

      const shotTypeUpper = (shot.shot_type || '').toUpperCase();
      const roleLower = (shot.dramatic_role || '').toLowerCase();
      const visualDetails = shot.visual_details || '';
      const subjUpper = (shot.subject || '').toUpperCase().trim();
      const camNameUpper = (manifestShot?.camera_name || '').toUpperCase();

      const isReaction =
        Boolean(shot.reaction_stakes) ||
        roleLower === 'reaction' ||
        /\b(reaction|reacts|listens|listening)\b/i.test(visualDetails);

      const isCharacterSubject =
        subjUpper !== '' && !propIds.has(subjUpper) && subjUpper !== 'ROOM.CENTER';
      const hasVisibleCharacterFace =
        isCharacterSubject && this.hasVisibleCharacterFaceInMetadata(shot.shot_id, outDir);
      const isCharacterFaceEcu =
        shotTypeUpper === 'ECU' &&
        isCharacterSubject &&
        (hasVisibleCharacterFace ||
          /\b(eyes?|face|expression|gaze|brow|eyebrow|lips|mouth|profile)\b/i.test(visualDetails));
      const isMacroOrInsertType =
        shotTypeUpper === 'INSERT' ||
        (shotTypeUpper === 'ECU' && !isCharacterFaceEcu) ||
        camNameUpper.includes('INSERT');

      const isPropOrInsert =
        isMacroOrInsertType ||
        (subjUpper !== '' && propIds.has(subjUpper)) ||
        (!isCharacterSubject && (roleLower === 'accent' || (roleLower === 'climax' && !hasDialogue)));

      // 2. Per-scene opening establishing / master bookend shots before scene's first dialogue stay on V1
      const localIdx = i - sceneMeta.startIdx;
      const isBeforeFirstDialogue =
        sceneMeta.firstDialogueIdx === -1 || i < sceneMeta.firstDialogueIdx;
      const isOpeningBookendEligible =
        localIdx === 0 ||
        roleLower === 'establishing' ||
        roleLower === 'master' ||
        (shot.director_priority === 'must' &&
          roleLower !== 'beat_transition' &&
          !seenOpeningBookendByScene.has(sceneMeta.sceneId));
      if (
        isBeforeFirstDialogue &&
        !isReaction &&
        !isPropOrInsert &&
        isOpeningBookendEligible
      ) {
        seenOpeningBookendByScene.add(sceneMeta.sceneId);
        results.push({
          index: i,
          shot,
          manifestShot,
          role: 'spine_bookend',
          reason: 'Opening establishing/master shot on V1',
        });
        continue;
      }

      // 3. Per-scene closing resolution / silent realization bookend shots after scene's final dialogue stay on V1
      const isAfterLastDialogue =
        sceneMeta.lastDialogueIdx !== -1 && i > sceneMeta.lastDialogueIdx;
      if (
        isAfterLastDialogue &&
        !isPropOrInsert &&
        ((shot.director_priority === 'must' && !isReaction) ||
          roleLower === 'resolution' ||
          (Boolean(shot.transition_out) && shot.transition_out !== 'cut') ||
          (i === sceneMeta.endIdx && !isReaction))
      ) {
        results.push({
          index: i,
          shot,
          manifestShot,
          role: 'spine_bookend',
          reason: 'Closing resolution shot on V1',
        });
        continue;
      }

      // 3b. Promoted spatial/posture transition bridge on V1
      if (promotedTransitionIndices.has(i)) {
        results.push({
          index: i,
          shot,
          manifestShot,
          role: 'spine_transition',
          reason: `Spatial/posture transition bridge to ${shot.end_beat || shot.beat}`,
        });
        continue;
      }

      // 4. Reactions -> Track V2 Cutaway
      if (isReaction) {
        const reactionKey = `${lastSeenDialogueShotId}:${subjUpper || shot.shot_id}`;
        if (!options.keepDuplicates && seenReactionPerPrecedingDialogue.has(reactionKey)) {
          results.push({
            index: i,
            shot,
            manifestShot,
            role: 'dropped',
            reason: `Duplicate reaction for ${subjUpper} after ${lastSeenDialogueShotId}`,
          });
          continue;
        }
        seenReactionPerPrecedingDialogue.add(reactionKey);
        results.push({
          index: i,
          shot,
          manifestShot,
          role: 'cutaway_v2',
          cutawayKind: 'reaction',
          reason: `Listener reaction cutaway (${subjUpper || 'character'})`,
        });
        continue;
      }

      // 5. Prop Inserts / Accents -> Track V2 Cutaway (suppressed in early setup beats unless pivotal/climax or needed to bridge same-speaker dialogue pairs)
      if (isPropOrInsert) {
        const isGenericInsert = /^Insert close-up shot of .* as .* interacts with/i.test(visualDetails);
        const isPivotalBespokeInsert =
          !isGenericInsert && (roleLower === 'pivot' || roleLower === 'climax');
        const neededForSameSpeakerBridge =
          !isGenericInsert && Boolean(shot.beat && beatsWithSameSpeakerPairs.has(shot.beat));
        if (
          !options.keepDuplicates &&
          shot.beat &&
          earlySetupBeats.has(shot.beat) &&
          !neededForSameSpeakerBridge &&
          !isPivotalBespokeInsert
        ) {
          results.push({
            index: i,
            shot,
            manifestShot,
            role: 'dropped',
            reason: `Suppressed early setup beat prop insert (${subjUpper || shot.shot_type}) to keep opening pacing wide`,
          });
          continue;
        }
        if (!options.keepDuplicates && isGenericInsert && subjUpper) {
          if (seenGenericInsertSubjects.has(subjUpper)) {
            results.push({
              index: i,
              shot,
              manifestShot,
              role: 'dropped',
              reason: `Duplicate generic prop insert (${subjUpper})`,
            });
            continue;
          }
          // If this same beat already has a bespoke insert for this prop, skip the generic clone
          const hasBespokeInSameBeat = shots.some(
            (other, otherIdx) =>
              otherIdx !== i &&
              other.beat === shot.beat &&
              (other.subject || '').toUpperCase().trim() === subjUpper &&
              !/^Insert close-up shot of .* as .* interacts with/i.test(other.visual_details || ''),
          );
          if (hasBespokeInSameBeat && bespokePropSubjects.has(subjUpper)) {
            results.push({
              index: i,
              shot,
              manifestShot,
              role: 'dropped',
              reason: `Redundant generic prop insert (${subjUpper}) superseded by bespoke beat insert`,
            });
            continue;
          }
          seenGenericInsertSubjects.add(subjUpper);
        }

        results.push({
          index: i,
          shot,
          manifestShot,
          role: 'cutaway_v2',
          cutawayKind: roleLower === 'accent' || roleLower === 'climax' ? 'accent' : 'insert',
          reason: `Prop/detail insert cutaway (${subjUpper || shot.shot_type})`,
        });
        continue;
      }

      // 6. Optional animated beat transition shots on V1
      const isAnimatedMove =
        Boolean(shot.camera_movement) &&
        shot.camera_movement!.trim().toLowerCase() !== 'static';
      if (options.keepTransitions && isAnimatedMove) {
        results.push({
          index: i,
          shot,
          manifestShot,
          role: 'spine_transition',
          reason: `Animated beat transition (${shot.camera_movement})`,
        });
        continue;
      }

      // 7. Everything else is unmotivated coverage-validator padding (e.g. static OTS / re-establishing wide)
      results.push({
        index: i,
        shot,
        manifestShot,
        role: 'dropped',
        reason: 'Redundant non-dialogue coverage padding',
      });
    }

    return results;
  }

  /**
   * Builds the multi-track Rough-Cut EDL (V1 spine + V2 cutaways + A1 audio trims)
   * and optionally renders `edited_movie.mp4` + `.otio` + `.fcpxml`.
   */
  public async editMovie(
    sequence: DirectorSequence,
    manifest: RenderManifest | undefined,
    outDir: string,
    options: RoughCutOptions = {},
  ): Promise<RoughCutResult> {
    const preHandleSec = options.preHandleSec ?? 0.25;
    const postHandleSec = options.postHandleSec ?? 0.35;
    const autoTrim = options.autoTrim !== false;
    const fps = options.frameRate ?? 24;
    const scene = sequence.scenes[0];
    if (!scene) {
      throw new Error('No scenes found in director sequence.');
    }
    const shotToSceneId = new Map<string, string>();
    for (const sc of sequence.scenes || []) {
      for (const sh of sc.shots || []) {
        shotToSceneId.set(sh.shot_id, sc.scene_id);
      }
    }

    const classified = this.classifyShots(sequence, manifest, options, outDir);
    const spineItems = classified.filter(
      (c) => c.role === 'spine_dialogue' || c.role === 'spine_bookend' || c.role === 'spine_transition',
    );
    const cutawayItems = classified.filter((c) => c.role === 'cutaway_v2');

    // Step 2: Probe & Auto-Trim Silence Handles on Spine Clips
    const probedSpine: ProbedSpineClip[] = [];
    let rawSpineDurationSec = 0;
    let trimmedSpineDurationSec = 0;

    for (const item of spineItems) {
      const { shot, manifestShot } = item;
      const relSourcePath =
        manifestShot?.assembled_path ??
        manifestShot?.video_path ??
        path.join('shots', shot.shot_id, 'final_shot.mp4');
      const absSourcePath = path.isAbsolute(relSourcePath)
        ? relSourcePath
        : path.join(outDir, relSourcePath);
      const fileExists = fsSync.existsSync(absSourcePath);

      let mediaDurationSec = shot.target_duration_seconds;
      if (fileExists || options.dryRun) {
        const probedDur = await this.shotAssembler.probeMediaDuration(absSourcePath);
        if (probedDur && probedDur > 0) {
          mediaDurationSec = probedDur;
        }
      }

      let sourceInSec = 0;
      let sourceOutSec = mediaDurationSec;
      let speechBounds: SpeechBounds | null = null;

      if (item.role === 'spine_transition' && mediaDurationSec > 2.4) {
        const has3KeyframeWalk =
          fsSync.existsSync(path.join(outDir, 'shots', shot.shot_id, 'metadata_mid.json')) ||
          fsSync.existsSync(path.join(outDir, 'shots', shot.shot_id, 'styled_mid.png'));
        if (!has3KeyframeWalk) {
          // Keep non-keyframed spatial/posture transition bridges tight (~2.2s)
          const targetTransDur = this.quantizeToFrame(Math.min(2.2, mediaDurationSec), fps);
          sourceInSec = this.quantizeToFrame(Math.max(0, (mediaDurationSec - targetTransDur) / 2), fps);
          sourceOutSec = this.quantizeToFrame(sourceInSec + targetTransDur, fps);
        }
      } else if (item.role === 'spine_dialogue' && autoTrim && (fileExists || options.dryRun)) {
        speechBounds = await this.shotAssembler.detectSpeechBounds(absSourcePath);
        if (!speechBounds && manifestShot?.voice_audio_path) {
          const voiceFullPath = path.isAbsolute(manifestShot.voice_audio_path)
            ? manifestShot.voice_audio_path
            : path.join(outDir, manifestShot.voice_audio_path);
          if (fsSync.existsSync(voiceFullPath) || options.dryRun) {
            speechBounds = await this.shotAssembler.detectSpeechBounds(voiceFullPath);
          }
        }

        if (speechBounds) {
          speechBounds = trimRepeatedSpeechTail(speechBounds, shot.dialogue?.text);
        }

        if (speechBounds && speechBounds.totalDurationSec > 1.2) {
          const effectiveTotal = mediaDurationSec > 0 ? mediaDurationSec : speechBounds.totalDurationSec;
          const candidateStart = Math.max(0, speechBounds.speechStartSec - preHandleSec);
          const candidateEnd = Math.min(effectiveTotal, speechBounds.speechEndSec + postHandleSec);
          if (candidateEnd - candidateStart >= 1.0) {
            sourceInSec = this.quantizeToFrame(candidateStart, fps);
            sourceOutSec = this.quantizeToFrame(candidateEnd, fps);
            if (sourceOutSec <= sourceInSec) {
              sourceInSec = 0;
              sourceOutSec = effectiveTotal;
            }
          }
        }
      }

      const trimmedDurationSec = Math.max(0.5, Number((sourceOutSec - sourceInSec).toFixed(4)));
      rawSpineDurationSec += mediaDurationSec;
      trimmedSpineDurationSec += trimmedDurationSec;

      probedSpine.push({
        classified: item,
        sourcePath: fileExists ? relSourcePath : manifestShot?.assembled_path ?? manifestShot?.video_path ?? undefined,
        absSourcePath: fileExists ? absSourcePath : undefined,
        mediaDurationSec,
        sourceInSec,
        sourceOutSec,
        trimmedDurationSec,
        speechBounds,
        attachedCutaways: [],
      });
    }

    // Step 2b: Ensure a closing silent realization hold after the final dialogue shot if none exists in sequence
    if (probedSpine.length > 0 && probedSpine[probedSpine.length - 1].classified.role === 'spine_dialogue') {
      const finalSpineClip = probedSpine[probedSpine.length - 1];
      const finalSpeaker = (finalSpineClip.classified.shot.dialogue?.speaker_id || '').toUpperCase().trim();
      const finalBeat = finalSpineClip.classified.shot.beat;

      // Look for the highest-stakes close-up reaction cutaway of the non-speaking target in the final beat
      const candidateClosingReactions = cutawayItems.filter(
        (c) =>
          c.cutawayKind === 'reaction' &&
          c.shot.beat === finalBeat &&
          (c.shot.subject || '').toUpperCase().trim() !== '' &&
          (c.shot.subject || '').toUpperCase().trim() !== finalSpeaker &&
          ['CU', 'ECU', 'MCU'].includes((c.shot.shot_type || '').toUpperCase()),
      );

      // Only promote to closing spine bookend when the final beat has at least one reaction cutaway of the target listener
      // and either has a dedicated high-stakes reaction (stakes >= 8 or 'must') or multiple reactions in the climax
      const closingReaction =
        candidateClosingReactions.length >= 2
          ? candidateClosingReactions[candidateClosingReactions.length - 1]
          : candidateClosingReactions.find(
              (c) =>
                c.shot.director_priority === 'must' &&
                /stakes=(9|10)\b/i.test(c.shot.reaction_stakes || ''),
            );

      if (closingReaction) {
        const closingClone: ClassifiedShot = {
          ...closingReaction,
          role: 'spine_bookend',
          reason: `Closing silent realization hold on ${closingReaction.shot.subject}`,
          shot: {
            ...closingReaction.shot,
            transition_out:
              closingReaction.shot.transition_out && closingReaction.shot.transition_out !== 'cut'
                ? closingReaction.shot.transition_out
                : finalSpineClip.classified.shot.transition_out &&
                    finalSpineClip.classified.shot.transition_out !== 'cut'
                  ? finalSpineClip.classified.shot.transition_out
                  : 'fade_to_black',
          },
        };

        // If there is only 1 reaction in the final beat, remove it from cutaways so it isn't immediately repeated;
        // if there are >= 2 reactions in the final beat (e.g. shot_042 on shot_041 and shot_045 on shot_044),
        // allow shot_045 to also provide a short J-cut on shot_044 before returning after shot_048 as the 3.5s silent hold.
        if (candidateClosingReactions.length < 2) {
          const cwIdx = cutawayItems.indexOf(closingReaction);
          if (cwIdx !== -1) {
            cutawayItems.splice(cwIdx, 1);
          }
        }

        const relSourcePath =
          closingClone.manifestShot?.assembled_path ??
          closingClone.manifestShot?.video_path ??
          path.join('shots', closingClone.shot.shot_id, 'final_shot.mp4');
        const absSourcePath = path.isAbsolute(relSourcePath)
          ? relSourcePath
          : path.join(outDir, relSourcePath);
        const fileExists = fsSync.existsSync(absSourcePath);

        let mediaDurationSec = closingClone.shot.target_duration_seconds || 3.0;
        if (fileExists || options.dryRun) {
          const probedDur = await this.shotAssembler.probeMediaDuration(absSourcePath);
          if (probedDur && probedDur > 0) {
            mediaDurationSec = probedDur;
          }
        }

        const holdDurationSec = this.quantizeToFrame(Math.max(3.5, mediaDurationSec), fps);
        rawSpineDurationSec += mediaDurationSec;
        trimmedSpineDurationSec += holdDurationSec;

        if (finalSpineClip.classified.shot.transition_out) {
          finalSpineClip.classified.shot = {
            ...finalSpineClip.classified.shot,
            transition_out: 'cut',
          };
        }

        probedSpine.push({
          classified: closingClone,
          sourcePath: fileExists
            ? relSourcePath
            : closingClone.manifestShot?.assembled_path ?? closingClone.manifestShot?.video_path ?? undefined,
          absSourcePath: fileExists ? absSourcePath : undefined,
          mediaDurationSec,
          sourceInSec: 0,
          sourceOutSec: holdDurationSec,
          trimmedDurationSec: holdDurationSec,
          speechBounds: null,
          attachedCutaways: [],
        });
      }
    }

    // Step 3: Attach Cutaways to Host Dialogue Spine Clips
    const dialogueSpineClips = probedSpine.filter((p) => p.classified.role === 'spine_dialogue');
    this.assignCutawaysToDialogueSpine(cutawayItems, dialogueSpineClips, outDir);

    // Load optional sound_manifest.json once for EDL stem hydration and final timeline mixing
    const soundManifest = await loadSoundManifest(outDir);

    // Build EDL decisions and schedule V2 cutaway timings on each spine clip
    const decisions: EditDecision[] = [];
    const shotSummaries = new Map<string, RoughCutShotSummary>();
    let timelineCursor = 0;

    for (let sIdx = 0; sIdx < probedSpine.length; sIdx++) {
      const ps = probedSpine[sIdx];
      const nextSpineClip = probedSpine[sIdx + 1];
      const { shot, manifestShot, role, reason } = ps.classified;
      const recordInSec = this.quantizeToFrame(timelineCursor, fps);
      const recordOutSec = this.quantizeToFrame(recordInSec + ps.trimmedDurationSec, fps);

      const shotSceneId = shotToSceneId.get(shot.shot_id) || scene.scene_id;
      const cutaways = await this.scheduleCutawaysForHost(
        ps,
        recordInSec,
        shotSceneId,
        outDir,
        fps,
        shotSummaries,
        nextSpineClip,
      );

      let foleyMeta: Array<{ path: string; offsetSec?: number; volume?: number }> | undefined;
      const audioMetaPath = path.join(outDir, 'shots', shot.shot_id, 'audio_meta.json');
      if (fsSync.existsSync(audioMetaPath)) {
        try {
          const parsedMeta = JSON.parse(await fs.readFile(audioMetaPath, 'utf-8'));
          if (Array.isArray(parsedMeta?.foleyAudioPaths)) {
            foleyMeta = parsedMeta.foleyAudioPaths;
          }
        } catch {
          // ignore unreadable audio_meta.json
        }
      }

      const audioTracks = this.buildSpineAudioTracks(
        shot,
        manifestShot,
        ps.sourceInSec,
        shotSceneId,
        soundManifest,
        foleyMeta,
        options,
      );

      decisions.push({
        shot_id: shot.shot_id,
        scene_id: shotSceneId,
        source_path: ps.sourcePath,
        source_in_s: ps.sourceInSec,
        source_out_s: ps.sourceOutSec,
        record_in_s: recordInSec,
        record_out_s: recordOutSec,
        media_duration_s: ps.mediaDurationSec,
        transition_in: 'cut',
        transition_out: this.mapTransition(shot.transition_out),
        transition_duration_s: 0,
        audio_tracks: audioTracks,
        cutaways,
      });

      shotSummaries.set(shot.shot_id, {
        shot_id: shot.shot_id,
        role,
        reason,
        original_duration_s: Number(ps.mediaDurationSec.toFixed(2)),
        edited_duration_s: Number(ps.trimmedDurationSec.toFixed(2)),
        trim_in_s: Number(ps.sourceInSec.toFixed(2)),
        trim_out_s: Number(ps.sourceOutSec.toFixed(2)),
      });

      timelineCursor = recordOutSec;
    }

    // Record summaries for any unattached or dropped shots
    for (const item of classified) {
      if (!shotSummaries.has(item.shot.shot_id)) {
        shotSummaries.set(item.shot.shot_id, {
          shot_id: item.shot.shot_id,
          role: 'dropped',
          reason: item.role === 'cutaway_v2' ? 'No host dialogue capacity available' : item.reason,
          original_duration_s: item.shot.target_duration_seconds,
          edited_duration_s: 0,
        });
      }
    }

    const edl: EditDecisionList = {
      movie_id: sequence.movie_id,
      created_at: new Date().toISOString(),
      frame_rate: fps,
      decisions,
      total_duration_s: Number(timelineCursor.toFixed(4)),
    };

    await fs.mkdir(outDir, { recursive: true });
    const edlPath = path.join(outDir, 'edl.json');
    const otioPath = path.join(outDir, 'timeline.otio');
    const fcpxmlPath = path.join(outDir, 'timeline.fcpxml');

    // Step 4: Render `edited_movie.mp4` via FFmpeg if not in dryRun mode
    let editedMoviePath: string | undefined;
    const allSpineExist = probedSpine.length > 0 && probedSpine.every((p) => Boolean(p.absSourcePath));
    if (!options.dryRun && allSpineExist) {
      const resolution = manifest?.resolution ?? [1280, 704];
      editedMoviePath = await this.renderEditedMovie(edl, probedSpine, outDir, resolution, options, soundManifest);
    }

    const placedCutawayCount = decisions.reduce((acc, d) => acc + (d.cutaways?.length ?? 0), 0);
    const orderedSummaries = classified.map((c) => shotSummaries.get(c.shot.shot_id)!);
    const droppedCount = orderedSummaries.filter((s) => s.role === 'dropped').length;

    return {
      edl,
      editedMoviePath,
      edlPath,
      otioPath,
      fcpxmlPath,
      summary: {
        totalShotsInSequence: classified.length,
        spineShotCount: probedSpine.length,
        dialogueSpineCount: dialogueSpineClips.length,
        cutawayCount: placedCutawayCount,
        droppedCount,
        rawSpineDurationSec: Number(rawSpineDurationSec.toFixed(2)),
        trimmedSpineDurationSec: Number(trimmedSpineDurationSec.toFixed(2)),
        silenceSavedSec: Number(Math.max(0, rawSpineDurationSec - trimmedSpineDurationSec).toFixed(2)),
        shots: orderedSummaries,
      },
    };
  }

  /**
   * Assigns cutaway candidates to host dialogue spine clips in the same beat,
   * preventing speaker self-cutaways and cross-beat cutaway teleportation.
   */
  private assignCutawaysToDialogueSpine(
    cutaways: ClassifiedShot[],
    dialogueSpine: ProbedSpineClip[],
    outDir?: string,
  ): void {
    if (dialogueSpine.length === 0 || cutaways.length === 0) return;

    const finalDialogueClip = dialogueSpine[dialogueSpine.length - 1];

    const maxCapacityForClip = (clip: ProbedSpineClip): number => {
      const d = clip.trimmedDurationSec;
      if (d < 2.6) return 0;
      // Keep the final climactic two-shot unbroken if it is a two-shot closing accusation
      const isFinalTwoShotClimax =
        clip === finalDialogueClip &&
        (clip.classified.shot.shot_type || '').toUpperCase() === '2S' &&
        (clip.classified.shot.dramatic_role || '').toLowerCase() === 'climax';
      if (isFinalTwoShotClimax) return 0;
      if (d < 6.5) return 1;
      return Math.max(1, Math.floor((d - 1.5) / 4.2));
    };

    const isCompatibleHost = (cw: ClassifiedShot, host: ProbedSpineClip): boolean => {
      const cwSubj = (cw.shot.subject || '').toUpperCase().trim();
      const hostSpeaker = (host.classified.shot.dialogue?.speaker_id || '').toUpperCase().trim();
      const hostSubj = (host.classified.shot.subject || '').toUpperCase().trim();
      const cwShotType = (cw.shot.shot_type || '').toUpperCase().trim();
      const cwVisibleChars = this.getVisibleCharacterIdsInMetadata(cw.shot.shot_id, outDir);
      const cwHasVisibleFace = this.hasVisibleCharacterFaceInMetadata(cw.shot.shot_id, outDir);
      const isPurePropInsert = cwShotType === 'INSERT' && !cwHasVisibleFace;

      // Never cut away from a speaker to a silent character shot where that same speaker's face is visible
      if (!isPurePropInsert) {
        if (hostSpeaker && (cwSubj === hostSpeaker || cwVisibleChars.has(hostSpeaker))) {
          return false;
        }
        // Also never overlay a silent character cutaway of character X onto a host clip where character X is the sole on-screen subject
        // (e.g. a silent CU of DANA at the corkboard laid over a CU of DANA listening at the console while off-screen VANCE speaks)
        if (
          cwSubj &&
          hostSubj &&
          cwSubj === hostSubj &&
          (cw.cutawayKind === 'reaction' || cwHasVisibleFace || cwShotType !== 'ECU')
        ) {
          return false;
        }
      }
      return true;
    };

    for (const cw of cutaways) {
      const beat = cw.shot.beat;
      const sameBeatDialogue = dialogueSpine.filter((ds) => ds.classified.shot.beat === beat);

      // Find the immediately preceding dialogue clip in the entire spine
      let immediatelyPrecedingGlobal: ProbedSpineClip | undefined;
      for (const ds of dialogueSpine) {
        if (ds.classified.index < cw.index) {
          immediatelyPrecedingGlobal = ds;
        }
      }

      // Find the immediately preceding dialogue clip in the same beat
      let preferredHost: ProbedSpineClip | undefined;
      for (const ds of sameBeatDialogue) {
        if (ds.classified.index < cw.index && isCompatibleHost(cw, ds)) {
          preferredHost = ds;
        }
      }

      // If a reaction cutaway is placed at the very start of a beat (before any dialogue in that beat),
      // it is reacting to the immediately preceding dialogue line at the end of the previous beat (e.g. shot_042 after shot_041)
      if (
        !preferredHost &&
        cw.cutawayKind === 'reaction' &&
        immediatelyPrecedingGlobal &&
        isCompatibleHost(cw, immediatelyPrecedingGlobal)
      ) {
        preferredHost = immediatelyPrecedingGlobal;
      }

      const candidatePool = sameBeatDialogue.filter((ds) => isCompatibleHost(cw, ds));
      if (!preferredHost && candidatePool.length > 0) {
        preferredHost = candidatePool[0];
      }
      if (!preferredHost) {
        continue;
      }

      const preferredCap = maxCapacityForClip(preferredHost);
      if (preferredHost.attachedCutaways.length < preferredCap) {
        preferredHost.attachedCutaways.push(cw);
        continue;
      }

      // Rebalance only within the same beat's compatible dialogue clips (never teleport cutaways to distant beats)
      const findBestAlt = (pool: ProbedSpineClip[]): ProbedSpineClip | undefined => {
        let bestAlt: ProbedSpineClip | undefined;
        let bestRemainingSec = -1;
        for (const ds of pool) {
          if (!isCompatibleHost(cw, ds)) continue;
          const cap = maxCapacityForClip(ds);
          if (ds.attachedCutaways.length < cap) {
            const usedSec = ds.attachedCutaways.reduce((s, c) => s + (c.shot.target_duration_seconds || 2.5), 0);
            const remaining = ds.trimmedDurationSec * 0.6 - usedSec;
            if (remaining > bestRemainingSec) {
              bestRemainingSec = remaining;
              bestAlt = ds;
            }
          }
        }
        return bestAlt;
      };

      const isPurePropInsert =
        cw.cutawayKind === 'insert' && (cw.shot.shot_type || '').toUpperCase() === 'INSERT';
      const hostIdx = dialogueSpine.indexOf(preferredHost);
      const prevSpineHost = hostIdx > 0 ? dialogueSpine[hostIdx - 1] : undefined;
      const adjacentLongMonologue =
        isPurePropInsert && prevSpineHost && prevSpineHost.trimmedDurationSec >= 12.0
          ? [prevSpineHost]
          : [];

      const bestAlt = findBestAlt(candidatePool) ?? findBestAlt(adjacentLongMonologue);
      if (bestAlt) {
        bestAlt.attachedCutaways.push(cw);
      } else if (
        isCompatibleHost(cw, preferredHost) &&
        preferredHost.trimmedDurationSec >= 4.0 &&
        preferredHost.attachedCutaways.length === 0
      ) {
        preferredHost.attachedCutaways.push(cw);
      }
    }

    // Post-pass: Bridge consecutive same-speaker dialogue shots (e.g. split monologues shot_007 -> shot_008)
    // When clip[i] and clip[i+1] feature the same speaker in the same beat, cutting directly from clip[i] to clip[i+1]
    // creates an axial jump cut. If clip[i] has 0 cutaways, rebalance a compatible cutaway from clip[i+1] (when clip[i+1]
    // is not itself followed by the same speaker, or has >1 cutaways) or from an earlier multi-cutaway clip in the same beat.
    const getClipSpeaker = (clip: ProbedSpineClip | undefined): string =>
      (
        clip?.classified.shot.dialogue?.speaker_id ||
        clip?.classified.shot.subject ||
        ''
      )
        .toUpperCase()
        .trim();

    // Collect all consecutive same-speaker dialogue pairs in need of a cutaway bridge
    const sameSpeakerPairIndices: number[] = [];
    for (let i = 0; i < dialogueSpine.length - 1; i++) {
      const curr = dialogueSpine[i];
      const next = dialogueSpine[i + 1];
      const currSpeaker = getClipSpeaker(curr);
      const nextSpeaker = getClipSpeaker(next);
      if (!currSpeaker || currSpeaker !== nextSpeaker) continue;
      if (curr.classified.shot.beat !== next.classified.shot.beat) continue;
      if (curr.trimmedDurationSec < 2.6 || curr.attachedCutaways.length > 0) continue;
      sameSpeakerPairIndices.push(i);
    }

    // Prioritize same-speaker pairs whose first clip explicitly mentions a cutaway prop (or is immediately adjacent to a cutaway)
    const pairAffinityScore = (idx: number): number => {
      const curr = dialogueSpine[idx];
      const sameBeatWithCutaways = dialogueSpine.filter(
        (ds) => ds.classified.shot.beat === curr.classified.shot.beat && ds.attachedCutaways.length > 0,
      );
      let best = 0;
      for (const donor of sameBeatWithCutaways) {
        for (const cw of donor.attachedCutaways) {
          if (!isCompatibleHost(cw, curr)) continue;
          let score = 1;
          if (resolveTriggerWordOffsetSec(cw.shot, curr, outDir) !== null) score += 10;
          if (Math.abs(cw.index - curr.classified.index) === 1) score += 5;
          if (score > best) best = score;
        }
      }
      return best;
    };
    sameSpeakerPairIndices.sort((a, b) => pairAffinityScore(b) - pairAffinityScore(a) || a - b);

    for (const i of sameSpeakerPairIndices) {
      const curr = dialogueSpine[i];
      const next = dialogueSpine[i + 1];
      if (curr.attachedCutaways.length > 0) continue;
      const nextSpeaker = getClipSpeaker(next);

      const afterNext = i + 2 < dialogueSpine.length ? dialogueSpine[i + 2] : undefined;
      const nextAlsoFollowedBySameSpeaker =
        Boolean(afterNext) &&
        getClipSpeaker(afterNext) === nextSpeaker &&
        afterNext?.classified.shot.beat === next.classified.shot.beat;

      // 1. Prefer moving a compatible cutaway from `next` if `next` does not precede another same-speaker clip (or has >1)
      if (
        next.attachedCutaways.length > 0 &&
        (!nextAlsoFollowedBySameSpeaker || next.attachedCutaways.length > 1)
      ) {
        const donorIdx = next.attachedCutaways.findIndex((cw) => isCompatibleHost(cw, curr));
        if (donorIdx !== -1) {
          const [moved] = next.attachedCutaways.splice(donorIdx, 1);
          curr.attachedCutaways.push(moved);
          continue;
        }
      }

      // 2. Otherwise check other clips in the same beat that have >1 cutaways (or aren't followed by the same speaker)
      const sameBeatClips = dialogueSpine.filter(
        (ds) => ds.classified.shot.beat === curr.classified.shot.beat && ds !== curr && ds !== next,
      );
      for (const donor of sameBeatClips) {
        const donorSpineIdx = dialogueSpine.indexOf(donor);
        const donorNext = donorSpineIdx >= 0 && donorSpineIdx + 1 < dialogueSpine.length ? dialogueSpine[donorSpineIdx + 1] : undefined;
        const donorFollowedBySame =
          Boolean(donorNext) &&
          getClipSpeaker(donorNext) === getClipSpeaker(donor) &&
          donorNext?.classified.shot.beat === donor.classified.shot.beat;
        if (donor.attachedCutaways.length > 1 || (!donorFollowedBySame && donor.attachedCutaways.length === 1)) {
          const donorIdx = donor.attachedCutaways.findIndex((cw) => isCompatibleHost(cw, curr));
          if (donorIdx !== -1) {
            const [moved] = donor.attachedCutaways.splice(donorIdx, 1);
            curr.attachedCutaways.push(moved);
            break;
          }
        }
      }
    }
  }

  /**
   * Computes exact source/record timing and offsets for V2 cutaways attached to a single V1 host clip.
   */
  private async scheduleCutawaysForHost(
    host: ProbedSpineClip,
    hostRecordInSec: number,
    sceneId: string,
    outDir: string,
    fps: number,
    shotSummaries: Map<string, RoughCutShotSummary>,
    nextSpineClip?: ProbedSpineClip,
  ): Promise<CutawayDecision[]> {
    const rawAttached = host.attachedCutaways;
    if (rawAttached.length === 0) return [];

    const hostDur = host.trimmedDurationSec;
    if (hostDur < 2.6) return [];

    // Order cutaways: prop inserts/accents during the body of the monologue, listener reactions after/at tail
    const ordered = [...rawAttached].sort((a, b) => {
      const aIsReaction = a.cutawayKind === 'reaction' ? 1 : 0;
      const bIsReaction = b.cutawayKind === 'reaction' ? 1 : 0;
      if (aIsReaction !== bIsReaction) return aIsReaction - bIsReaction;
      return a.index - b.index;
    });

    // Probe each cutaway's media file and determine target duration
    const prepared: Array<{
      item: ClassifiedShot;
      relPath?: string;
      mediaDur: number;
      targetDur: number;
    }> = [];

    for (const item of ordered) {
      const relPath =
        item.manifestShot?.assembled_path ??
        item.manifestShot?.video_path ??
        path.join('shots', item.shot.shot_id, 'final_shot.mp4');
      const absPath = path.isAbsolute(relPath) ? relPath : path.join(outDir, relPath);
      const exists = fsSync.existsSync(absPath);

      let mediaDur = item.shot.target_duration_seconds || 2.5;
      if (exists) {
        const probed = await this.shotAssembler.probeMediaDuration(absPath);
        if (probed && probed > 0) mediaDur = probed;
      }

      const desiredDur = Math.min(item.shot.target_duration_seconds || 2.5, mediaDur, 3.0);
      prepared.push({
        item,
        relPath: exists ? relPath : item.manifestShot?.assembled_path ?? item.manifestShot?.video_path ?? undefined,
        mediaDur,
        targetDur: Math.max(1.2, desiredDur),
      });
    }

    // Prevent same-subject axial jump cuts: if the tail reaction cutaway shares the same character subject
    // as the immediately following single spine clip (e.g. shot_011 CU MILLER -> shot_013 MCU MILLER),
    // place the reaction inside the monologue so V1 returns to the host speaker before cutting to nextSpineClip.
    const lastCandidate = prepared[prepared.length - 1]?.item;
    const lastSubj = (lastCandidate?.shot.subject || '').toUpperCase().trim();
    const nextSubj = (
      nextSpineClip?.classified.shot.subject ||
      nextSpineClip?.classified.shot.dialogue?.speaker_id ||
      ''
    )
      .toUpperCase()
      .trim();
    const nextShotType = (nextSpineClip?.classified.shot.shot_type || '').toUpperCase().trim();
    const hostEndsWithQuestion = /\?\s*["']?\s*$/.test(host.classified.shot.dialogue?.text || '');
    const nextIsSingleOnSameSubject = Boolean(
      !hostEndsWithQuestion &&
        lastCandidate?.cutawayKind === 'reaction' &&
        lastSubj &&
        nextSubj &&
        lastSubj === nextSubj &&
        ['CU', 'MCU', 'ECU', 'MS'].includes(nextShotType) &&
        hostDur >= 6.0,
    );

    // Cap total V2 coverage at 60% of host duration so speaker remains visible for at least 40%
    const maxTotalCutawaySec = hostDur * 0.60;
    const minLeadSec = Math.max(1.2, Math.min(1.5, hostDur * 0.20));
    const minGapSec = nextIsSingleOnSameSubject ? 1.1 : 1.5;
    const minTailReturnSec = nextIsSingleOnSameSubject ? 1.6 : 0.3;
    const minDurFloor = nextIsSingleOnSameSubject ? 1.5 : 1.8;

    // Trim excess cutaways if they cannot fit with minimum spacing
    while (prepared.length > 1) {
      const sumDur = prepared.reduce((acc, p) => acc + p.targetDur, 0);
      const requiredSpan = minLeadSec + sumDur + (prepared.length - 1) * minGapSec + minTailReturnSec;
      if (sumDur <= maxTotalCutawaySec && requiredSpan <= hostDur) {
        break;
      }
      // If slightly over budget, try scaling durations down to minDurFloor first
      const minPossibleSum = prepared.length * minDurFloor;
      const availForCutaways = Math.min(
        maxTotalCutawaySec,
        hostDur - minLeadSec - minTailReturnSec - (prepared.length - 1) * minGapSec,
      );
      if (minPossibleSum <= availForCutaways) {
        const scale = Math.min(1, availForCutaways / sumDur);
        for (const p of prepared) {
          p.targetDur = Math.max(minDurFloor, this.quantizeToFrame(p.targetDur * scale, fps));
        }
        break;
      }
      // Otherwise drop the lowest-priority cutaway
      const dropIdx = prepared.findIndex((p) => p.item.shot.director_priority !== 'must');
      prepared.splice(dropIdx !== -1 ? dropIdx : prepared.length - 1, 1);
    }

    if (prepared.length === 0) return [];
    if (prepared.length === 1 && prepared[0].targetDur > maxTotalCutawaySec) {
      prepared[0].targetDur = this.quantizeToFrame(Math.max(1.2, maxTotalCutawaySec), fps);
    }

    // Convert speech pause timestamps into host-trimmed local coordinates
    const localPauses: number[] = [];
    if (host.speechBounds?.pauses) {
      for (const p of host.speechBounds.pauses) {
        const relStart = p.start - host.sourceInSec;
        if (relStart >= minLeadSec && relStart <= hostDur - 1.5) {
          localPauses.push(relStart);
        }
      }
    }

    const decisions: CutawayDecision[] = [];
    const lastIdx = prepared.length - 1;
    const hostRoleLower = (host.classified.shot.dramatic_role || '').toLowerCase();
    const isPivotHost = hostRoleLower === 'pivot';
    const isClimaxHost = hostRoleLower === 'climax';

    const hostSubj = (
      host.classified.shot.subject ||
      host.classified.shot.dialogue?.speaker_id ||
      ''
    )
      .toUpperCase()
      .trim();
    const nextIsSameSpeakerSingle = Boolean(
      hostSubj &&
        nextSubj &&
        hostSubj === nextSubj &&
        lastSubj !== nextSubj &&
        ['CU', 'MCU', 'ECU', 'MS'].includes(nextShotType),
    );

    // On a 'pivot' line (e.g. "Oh, just one more thing, Mr. Vance..."), cut to the listener's reaction
    // immediately after the opening hook (~1.2s in) rather than waiting for the tail of the clip,
    // UNLESS the next V1 spine clip is also a single shot of the same speaker (e.g. shot_028 MCU MILLER -> shot_033 MCU MILLER),
    // in which case placing the listener reaction flush at the tail (L-cut) bridges the cut and prevents a same-speaker jump cut,
    // OR it is a long question-ending forensic monologue (hostDur >= 10s) where the tail J-cut lands on the pre-punchline pause.
    const placePivotReactionEarly =
      isPivotHost &&
      !nextIsSameSpeakerSingle &&
      prepared.length === 1 &&
      prepared[0].item.cutawayKind === 'reaction' &&
      hostDur >= 3.8 &&
      !(hostDur >= 10.0 && hostEndsWithQuestion);

    const lastIsReactionTailCut =
      !placePivotReactionEarly &&
      !nextIsSingleOnSameSubject &&
      (prepared[lastIdx].item.cutawayKind === 'reaction' || nextIsSameSpeakerSingle) &&
      hostDur >= 2.6;

    // Reserve tail slot if the final cutaway is a listener reaction tail J/L-cut
    const interiorEndSec = lastIsReactionTailCut
      ? Math.max(minLeadSec + 1.0, hostDur - prepared[lastIdx].targetDur - minGapSec)
      : nextIsSingleOnSameSubject
        ? Math.max(minLeadSec + 1.0, hostDur - minTailReturnSec)
        : Math.max(minLeadSec + 1.0, hostDur - 0.8);

    const interiorCount = lastIsReactionTailCut ? prepared.length - 1 : prepared.length;
    const interiorCutaways = prepared.slice(0, interiorCount);
    const totalInteriorDur = interiorCutaways.reduce((s, p) => s + p.targetDur, 0);
    const availableInteriorGap = Math.max(0, (interiorEndSec - minLeadSec) - totalInteriorDur);
    const stepGap = interiorCount > 0 ? availableInteriorGap / (interiorCount + 1) : 0;

    let cursor = minLeadSec + stepGap;

    for (let idx = 0; idx < prepared.length; idx++) {
      const p = prepared[idx];
      let dur = this.quantizeToFrame(p.targetDur, fps);
      let offsetSec: number;
      let placement: 'cutaway' | 'l_cut' | 'j_cut' = 'cutaway';

      if (placePivotReactionEarly && idx === 0) {
        // Cut to the listener right after the pivot hook ("Oh, just one more thing...") so we watch their reaction live
        const earlyPause = localPauses.find((pt) => pt >= 1.0 && pt <= 1.85);
        offsetSec = this.quantizeToFrame(earlyPause ?? Math.min(1.25, hostDur - dur - 0.5), fps);
        placement = 'j_cut';
      } else if (idx === lastIdx && lastIsReactionTailCut) {
        // Snap tail reaction J-cut to a natural pre-punchline pause (e.g. right before "...so how come this wine isn't mud?")
        const endsWithQuestion = /\?\s*["']?$/.test((host.classified.shot.dialogue?.text || '').trim());
        const prePunchlinePause =
          hostDur >= 10.0 && endsWithQuestion
            ? localPauses.find((pt) => pt >= Math.max(cursor, hostDur - 3.8) && pt <= hostDur - 2.2)
            : undefined;
        if (prePunchlinePause !== undefined) {
          offsetSec = this.quantizeToFrame(prePunchlinePause, fps);
          dur = this.quantizeToFrame(Math.max(1.2, hostDur - offsetSec), fps);
          placement = 'j_cut';
        } else {
          // Place listener reaction flush through the end of the speaker's line (zero 0.12s tail snapback flash)
          // so the speaker's final words bleed over the listener's close-up before the next shot
          offsetSec = this.quantizeToFrame(Math.max(cursor, hostDur - dur), fps);
          dur = this.quantizeToFrame(Math.max(1.0, hostDur - offsetSec), fps);
          placement = isClimaxHost || isPivotHost ? 'j_cut' : 'l_cut';
        }
      } else {
        const minAfterPrev =
          decisions.length > 0
            ? decisions[decisions.length - 1].offset_s +
              (decisions[decisions.length - 1].source_out_s - decisions[decisions.length - 1].source_in_s) +
              1.0
            : minLeadSec;
        const isInsertCutaway =
          p.item.cutawayKind === 'insert' || (p.item.shot.shot_type || '').toUpperCase() === 'INSERT';
        const triggerOffset = isInsertCutaway
          ? resolveTriggerWordOffsetSec(p.item.shot, host, outDir)
          : null;

        let candidateOffset = cursor;
        if (
          triggerOffset !== null &&
          triggerOffset >= minAfterPrev - 0.4 &&
          triggerOffset + dur <= interiorEndSec + 0.6
        ) {
          candidateOffset = Math.max(minAfterPrev, triggerOffset);
        } else {
          // Snap to a nearby natural speech pause if within ±0.75s and respects cursor
          for (const pauseTime of localPauses) {
            if (
              Math.abs(pauseTime - candidateOffset) <= 0.75 &&
              pauseTime >= minAfterPrev &&
              pauseTime + dur <= interiorEndSec + 0.4
            ) {
              candidateOffset = pauseTime;
              break;
            }
          }
        }
        const maxAllowedOffset = nextIsSingleOnSameSubject
          ? hostDur - dur - minTailReturnSec
          : hostDur - dur - 0.25;
        offsetSec = this.quantizeToFrame(Math.min(candidateOffset, maxAllowedOffset), fps);
        offsetSec = Math.max(this.quantizeToFrame(minLeadSec, fps), offsetSec);
        cursor = offsetSec + dur + Math.max(minGapSec, stepGap);
      }

      // Select clean center range from cutaway source media (or stretch slightly when snapped to a pre-punchline pause)
      const stretchTailCutaway = idx === lastIdx && lastIsReactionTailCut && dur > p.mediaDur;
      const srcIn = stretchTailCutaway
        ? 0
        : this.quantizeToFrame(
            Math.max(0, Math.min(1.0, (p.mediaDur - dur) / 2)),
            fps,
          );
      const srcOut = stretchTailCutaway
        ? this.quantizeToFrame(dur, fps)
        : this.quantizeToFrame(Math.min(p.mediaDur, srcIn + dur), fps);
      const actualDur = this.quantizeToFrame(srcOut - srcIn, fps);
      if (idx === lastIdx && lastIsReactionTailCut && offsetSec + actualDur < hostDur) {
        // Ensure tail cutaways align flush with the end of the host clip so V1 never flashes for 1-3 frames
        offsetSec = this.quantizeToFrame(Math.max(0, hostDur - actualDur), fps);
      }
      const recordIn = this.quantizeToFrame(hostRecordInSec + offsetSec, fps);
      const recordOut = this.quantizeToFrame(recordIn + actualDur, fps);

      decisions.push({
        shot_id: p.item.shot.shot_id,
        scene_id: sceneId,
        kind: p.item.cutawayKind ?? 'insert',
        placement,
        source_path: p.relPath,
        source_in_s: srcIn,
        source_out_s: srcOut,
        media_duration_s: p.mediaDur,
        offset_s: offsetSec,
        record_in_s: recordIn,
        record_out_s: recordOut,
      });

      shotSummaries.set(p.item.shot.shot_id, {
        shot_id: p.item.shot.shot_id,
        role: 'cutaway_v2',
        reason: p.item.reason,
        original_duration_s: Number(p.mediaDur.toFixed(2)),
        edited_duration_s: Number(actualDur.toFixed(2)),
        trim_in_s: Number(srcIn.toFixed(2)),
        trim_out_s: Number(srcOut.toFixed(2)),
        host_shot_id: host.classified.shot.shot_id,
        offset_on_host_s: Number(offsetSec.toFixed(2)),
        placement,
      });
    }

    return decisions;
  }

  /**
   * Renders each V1 spine segment (with V2 cutaways composited over continuous V1 audio)
   * and concatenates them into `edited_movie.mp4`.
   */
  private async renderEditedMovie(
    edl: EditDecisionList,
    probedSpine: ProbedSpineClip[],
    outDir: string,
    defaultResolution: [number, number],
    options: RoughCutOptions = {},
    preloadedSoundManifest?: SoundManifest | null,
  ): Promise<string> {
    const audioCrossfadeSec = Math.max(0, options.audioCrossfadeSec ?? 0.18);
    const spineById = new Map<string, ProbedSpineClip>();
    for (const ps of probedSpine) {
      spineById.set(ps.classified.shot.shot_id, ps);
    }

    // Probe actual video dimensions of the first spine clip so overlays match native resolution
    let width = defaultResolution[0] || 1280;
    let height = defaultResolution[1] || 704;
    const firstAbsPath = probedSpine[0]?.absSourcePath;
    if (firstAbsPath) {
      const dims = await this.probeVideoDimensions(firstAbsPath);
      if (dims) {
        width = dims.width;
        height = dims.height;
      }
    }

    const segmentPaths: string[] = [];
    const lensPass: LensPassPreset = options.lensPass ?? 'none';
    const deflickerMode: DeflickerMode = options.deflicker ?? 'auto';
    const shouldMatchShots = options.matchShots !== false;

    const colorMatchPlans = shouldMatchShots
      ? await planSceneShotColorMatches(
          edl.decisions
            .map((d) => {
              const ps = spineById.get(d.shot_id);
              return ps?.absSourcePath
                ? { shotId: d.shot_id, sceneId: d.scene_id, videoPath: ps.absSourcePath }
                : null;
            })
            .filter((x): x is { shotId: string; sceneId: string; videoPath: string } => x !== null),
          {},
          { strength: options.matchShotsStrength ?? 0.75 },
        )
      : new Map();

    for (const decision of edl.decisions) {
      const ps = spineById.get(decision.shot_id);
      if (!ps?.absSourcePath) continue;

      const shotOutDir = path.join(outDir, 'shots', decision.shot_id);
      await fs.mkdir(shotOutDir, { recursive: true });
      const segmentOutPath = path.join(shotOutDir, 'edited_spine.mp4');

      // Read cached shimmer metric for auto deflicker (zero extra decode)
      let cachedShimmer: number | null = null;
      if (deflickerMode === 'auto') {
        const sigQaPath = path.join(shotOutDir, 'signal_qa.json');
        if (fsSync.existsSync(sigQaPath)) {
          try {
            const sigQa = JSON.parse(await fs.readFile(sigQaPath, 'utf-8'));
            if (typeof sigQa?.flicker?.meanShimmer === 'number') {
              cachedShimmer = sigQa.flicker.meanShimmer;
            }
          } catch {
            cachedShimmer = null;
          }
        }
      }
      const deflickerRes = resolveShotDeflickerFilter(deflickerMode, cachedShimmer);
      const colorPlan = colorMatchPlans.get(decision.shot_id);

      const validCutaways = (decision.cutaways || []).filter((c) => {
        if (!c.source_path) return false;
        const abs = path.isAbsolute(c.source_path) ? c.source_path : path.join(outDir, c.source_path);
        return fsSync.existsSync(abs);
      });

      const hasAudio = await this.hasAudioStream(ps.absSourcePath);
      const inputArgs: string[] = ['-i', ps.absSourcePath];
      for (const cw of validCutaways) {
        const cwAbs = path.isAbsolute(cw.source_path!)
          ? cw.source_path!
          : path.join(outDir, cw.source_path!);
        inputArgs.push('-i', cwAbs);
      }

      const filters: string[] = [];
      const durNum = decision.source_out_s - decision.source_in_s;
      const srcIn = decision.source_in_s.toFixed(4);
      const effectiveMediaEnd = Math.min(decision.source_out_s, ps.mediaDurationSec || decision.source_out_s);
      const srcOut = effectiveMediaEnd.toFixed(4);
      const clipDur = durNum.toFixed(4);
      const availDur = Math.max(0.5, effectiveMediaEnd - decision.source_in_s);
      const slowFactor = durNum > availDur + 0.05 ? (durNum / availDur).toFixed(4) : '1.0000';
      const setPtsExpr = slowFactor !== '1.0000' ? `setpts=${slowFactor}*(PTS-STARTPTS)` : 'setpts=PTS-STARTPTS';
      const fadeFilter =
        decision.transition_out === 'fade_to_black' && durNum >= 1.5
          ? `,fade=t=out:st=${(durNum - 0.5).toFixed(4)}:d=0.5`
          : '';
      const deflickerFilter = deflickerRes.filter ? `,${deflickerRes.filter}` : '';
      const colorFilter =
        colorPlan?.applied && colorPlan.ffmpegFilter ? `,${colorPlan.ffmpegFilter}` : '';

      // Base V1 video trimmed to [source_in_s, source_out_s] with per-shot finishing
      filters.push(
        `[0:v]trim=start=${srcIn}:end=${srcOut},${setPtsExpr}${deflickerFilter}${colorFilter},fps=24,scale=${width}:${height}:force_original_aspect_ratio=decrease,pad=${width}:${height}:(ow-iw)/2:(oh-ih)/2,format=yuv420p${fadeFilter}[v0]`,
      );

      let lastVLabel = '[v0]';
      for (let i = 0; i < validCutaways.length; i++) {
        const cw = validCutaways[i];
        const inputIdx = i + 1;
        const cwDurNum = cw.source_out_s - cw.source_in_s;
        const cwEffectiveEnd = Math.min(cw.source_out_s, cw.media_duration_s || cw.source_out_s);
        const cwAvailDur = Math.max(0.5, cwEffectiveEnd - cw.source_in_s);
        const cwSlowFactor = cwDurNum > cwAvailDur + 0.05 ? (cwDurNum / cwAvailDur).toFixed(4) : '1.0000';
        const cwIn = cw.source_in_s.toFixed(4);
        const cwOut = cwEffectiveEnd.toFixed(4);
        const cwStart = cw.offset_s.toFixed(4);
        const cwEnd = (cw.offset_s + cwDurNum).toFixed(4);
        const cwSetPts =
          cwSlowFactor !== '1.0000'
            ? `setpts=${cwSlowFactor}*(PTS-STARTPTS)+${cwStart}/TB`
            : `setpts=PTS-STARTPTS+${cwStart}/TB`;
        const cwLabel = `[cv${inputIdx}]`;
        const nextVLabel = `[v${inputIdx}]`;

        filters.push(
          `[${inputIdx}:v]trim=start=${cwIn}:end=${cwOut},${cwSetPts},fps=24,scale=${width}:${height}:force_original_aspect_ratio=decrease,pad=${width}:${height}:(ow-iw)/2:(oh-ih)/2,format=yuv420p${cwLabel}`,
        );
        filters.push(
          `${lastVLabel}${cwLabel}overlay=x=0:y=0:eof_action=pass:enable='between(t,${cwStart},${cwEnd})'${nextVLabel}`,
        );
        lastVLabel = nextVLabel;
      }

      if (lensPass !== 'none') {
        const lensChain = buildLensPassFilterChain(lensPass, { width, height });
        if (lensChain) {
          filters.push(
            lensChain.replace(/^\[0:v\]/, lastVLabel).replace(/\[vout\]$/, '[vfinal]'),
          );
          lastVLabel = '[vfinal]';
        }
      } else {
        filters.push(`${lastVLabel}${BT709_SETPARAMS_FILTER},format=yuv420p[vfinal]`);
        lastVLabel = '[vfinal]';
      }

      // Continuous V1 audio trimmed to [source_in_s, source_out_s]
      // with boundary afade smoothing (default 180ms) so room-tone shifts between takes never butt-cut abruptly
      const isSilentClosingHold =
        ps.classified.role === 'spine_bookend' && decision === edl.decisions[edl.decisions.length - 1];
      const fadeDur = Math.min(audioCrossfadeSec, Math.max(0, durNum / 3));
      const afadeChain =
        fadeDur >= 0.02
          ? `,afade=t=in:st=0:d=${fadeDur.toFixed(4)},afade=t=out:st=${Math.max(0, durNum - fadeDur).toFixed(4)}:d=${fadeDur.toFixed(4)}`
          : '';

      if (hasAudio && !isSilentClosingHold) {
        filters.push(
          `[0:a]atrim=start=${srcIn}:end=${srcOut},asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo${afadeChain}[aout]`,
        );
      } else {
        const nullIdx = inputArgs.filter((a) => a === '-i').length;
        inputArgs.push('-f', 'lavfi', '-t', clipDur, '-i', 'anullsrc=channel_layout=stereo:sample_rate=48000');
        filters.push(`[${nullIdx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[aout]`);
      }

      await withAtomicMediaOutput(
        segmentOutPath,
        async (stagedSeg) => {
          const args: string[] = [
            '-hide_banner',
            '-y',
            ...inputArgs,
            '-filter_complex',
            filters.join(';'),
            '-map',
            lastVLabel,
            '-map',
            '[aout]',
            ...buildH264DeliveryArgs('print', { fps: 24 }),
            '-c:a',
            'aac',
            '-ar',
            '48000',
            '-ac',
            '2',
            '-b:a',
            '256k',
            '-t',
            clipDur,
            stagedSeg,
          ];
          await execa('ffmpeg', args);
        },
        { requireVideo: true, requireAudio: true },
      );
      segmentPaths.push(segmentOutPath);
    }

    const concatListPath = path.join(outDir, 'concat_list_edited.txt');
    const concatContent = segmentPaths
      .map((p) => `file '${path.resolve(p).replace(/'/g, "'\\''")}'`)
      .join('\n');
    await fs.writeFile(concatListPath, concatContent, 'utf-8');

    const editedMoviePath = path.join(outDir, 'edited_movie.mp4');
    const segProbes = await Promise.all(segmentPaths.map((p) => probeMediaStreams(p)));
    const copyCheck = canStreamCopyConcat(segProbes);

    await withAtomicMediaOutput(
      editedMoviePath,
      async (stagedMovie) => {
        if (copyCheck.ok) {
          await execa('ffmpeg', [
            '-hide_banner',
            '-y',
            '-f',
            'concat',
            '-safe',
            '0',
            '-i',
            concatListPath,
            '-c:v',
            'copy',
            '-c:a',
            'copy',
            '-movflags',
            '+faststart+write_colr',
            stagedMovie,
          ]);
        } else {
          console.warn(
            `  ⚠️ Stream-copy concat unavailable (${copyCheck.mismatchReason}); re-encoding edited movie once with print profile.`,
          );
          await execa('ffmpeg', [
            '-hide_banner',
            '-y',
            '-f',
            'concat',
            '-safe',
            '0',
            '-i',
            concatListPath,
            ...buildH264DeliveryArgs('print', { fps: 24 }),
            '-c:a',
            'aac',
            '-ar',
            '48000',
            '-ac',
            '2',
            '-b:a',
            '256k',
            stagedMovie,
          ]);
        }
      },
      { requireVideo: true, requireAudio: true },
    );

    // Mix continuous scene room tone & score beds (with dialogue sidechain ducking) when sound_manifest.json exists
    if (!options.skipMusic || !options.skipRoomTone) {
      const soundManifest =
        preloadedSoundManifest !== undefined
          ? preloadedSoundManifest
          : await loadSoundManifest(outDir);
      if (soundManifest) {
        const sceneSpans = buildContiguousSceneSpans(
          edl.decisions.map((d) => ({
            sceneId: d.scene_id,
            durationSec: Math.max(0, d.record_out_s - d.record_in_s),
          })),
        );
        const mixed = await mixTimelineSoundBed(editedMoviePath, editedMoviePath, soundManifest, sceneSpans, {
          baseDir: outDir,
          skipMusic: options.skipMusic,
          skipRoomTone: options.skipRoomTone,
          musicVolume: options.musicVolume,
          duckMusic: options.duckMusic,
        });
        if (mixed) {
          console.log(`  🎵 Mixed timeline room tone & score beds into ${editedMoviePath}`);
        }
      }
    }

    // Single two-pass static BS.1770-4 audio mastering (stream-copies video)
    if (options.masterAudio !== false) {
      try {
        const masterRes = await masterMovieAudio(editedMoviePath, editedMoviePath, {
          targetLufs: options.targetLufs ?? -16.5,
          ceilingDbtp: options.ceilingDbtp ?? -1.6,
        });
        if (masterRes.applied) {
          console.log(
            `  🎚️ Mastered audio for ${editedMoviePath}: ${masterRes.before.integratedLufs.toFixed(1)} -> ${(masterRes.after?.integratedLufs ?? masterRes.plan.predictedLufs).toFixed(1)} LUFS (gain=${masterRes.plan.gainDb >= 0 ? '+' : ''}${masterRes.plan.gainDb.toFixed(2)} dB, limitedBy=${masterRes.plan.limitedBy})`,
          );
        }
      } catch (masterErr) {
        console.warn(
          `  ⚠️ Audio mastering failed (leaving unmastered cut intact): ${(masterErr as Error).message}`,
        );
      }
    }

    return editedMoviePath;
  }

  private async probeVideoDimensions(filePath: string): Promise<{ width: number; height: number } | null> {
    try {
      const { stdout } = await execa('ffprobe', [
        '-v',
        'error',
        '-select_streams',
        'v:0',
        '-show_entries',
        'stream=width,height',
        '-of',
        'csv=p=0:s=x',
        filePath,
      ]);
      const match = stdout.trim().match(/^(\d+)x(\d+)$/);
      if (!match) return null;
      return { width: parseInt(match[1], 10), height: parseInt(match[2], 10) };
    } catch {
      return null;
    }
  }

  private async hasAudioStream(filePath: string): Promise<boolean> {
    try {
      const { stdout } = await execa('ffprobe', [
        '-v',
        'error',
        '-select_streams',
        'a',
        '-show_entries',
        'stream=codec_type',
        '-of',
        'csv=p=0',
        filePath,
      ]);
      return stdout.trim().length > 0;
    } catch {
      return false;
    }
  }

  private buildSpineAudioTracks(
    shot: DirectorShot,
    manifestShot: RenderManifestShot | undefined,
    sourceInSec: number,
    sceneId?: string,
    soundManifest?: SoundManifest | null,
    foleyMeta?: Array<{ path: string; offsetSec?: number; volume?: number }>,
    options: RoughCutOptions = {},
  ): EDLAudioTrack[] {
    const tracks: EDLAudioTrack[] = [];
    const sceneSound = sceneId ? soundManifest?.scenes?.[sceneId] : undefined;

    if (manifestShot?.voice_audio_path) {
      tracks.push({
        type: 'dialogue',
        path: manifestShot.voice_audio_path,
        volume: 1.5,
        offset_s: sourceInSec,
      });
    }
    if (manifestShot?.ambient_audio_path) {
      tracks.push({
        type: 'ambient',
        path: manifestShot.ambient_audio_path,
        volume: 0.2,
        offset_s: 0,
      });
    } else if (!options.skipRoomTone && sceneSound?.room_tone_path) {
      tracks.push({
        type: 'ambient',
        path: sceneSound.room_tone_path,
        volume: 0.15,
        offset_s: 0,
      });
    }
    if (foleyMeta && foleyMeta.length > 0) {
      for (const cue of foleyMeta) {
        if (!cue?.path) continue;
        tracks.push({
          type: 'foley',
          path: cue.path,
          volume: cue.volume ?? 0.6,
          offset_s: Math.max(0, Number(((cue.offsetSec ?? 0) - sourceInSec).toFixed(4))),
        });
      }
    }
    if (!options.skipMusic && sceneSound?.score_path) {
      tracks.push({
        type: 'music',
        path: sceneSound.score_path,
        volume: options.musicVolume ?? 0.3,
        offset_s: 0,
      });
    }
    return tracks;
  }

  private mapTransition(
    transitionOut: string | undefined,
  ): 'cut' | 'dissolve' | 'fade_to_black' | 'fade_to_white' {
    if (!transitionOut) return 'cut';
    const lower = transitionOut.toLowerCase();
    if (lower === 'dissolve' || lower.includes('dissolve')) return 'dissolve';
    if (lower === 'fade' || lower.includes('fade_to_black')) return 'fade_to_black';
    if (lower.includes('fade_to_white')) return 'fade_to_white';
    return 'cut';
  }

  private quantizeToFrame(seconds: number, fps: number): number {
    return Number((Math.round(seconds * fps) / fps).toFixed(4));
  }
}
