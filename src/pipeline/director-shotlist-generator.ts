import { LLMProvider } from '../types/providers';
import { DirectorSequence, DirectorSequenceSchema, BaselineDirectorSequenceSchema, BaselineDirectorSequence, normalizeDirectorAngle } from '../schemas/director-sequence';
import { DramaticDirector, resolveOpticalDefaults } from './dramatic-director';
import { CoverageValidator } from './coverage-validator';
import { formatCoverageConstraints, findUnmetCoverageRequirements, extractSubjectOrientation } from './coverage-requirements';
import { ContinuityStateMachine } from './continuity-state';
import { resolveEyelines } from './eyeline-resolver';
import { ShotValidator, ShotValidationError } from './shot-validator';
import { populateSequenceCharacterPoses } from './pose-selector';
import type { DecisionProvider } from './providers/decision-provider';
import { StandingSetCatalog } from '../pipelines/blender3d/StandingSetCatalog';
import { VideoType } from '../types/video-type';
import { compileFull, CompileError, type FullMetadata, type MetaCharacter } from '../../scripts/generator/compile';
import { parse as parseNss } from '../../scripts/generator/parser';
import { selectVoiceFromCatalogSync } from '../utils/voice-selector';
import { resolveSeriesVaultPath } from '../utils/vault-manager';
import { withFileLock, writeJsonAtomic } from '../utils/atomic-json';
import { loadSeriesVoiceCastSync, saveSeriesVoiceCast } from './director/voice-utils';
import { exec } from 'node:child_process';
import { promisify } from 'node:util';
import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { v4 as uuidv4 } from 'uuid';

const execAsync = promisify(exec);

const TIME_OF_DAY_ALIASES: Record<string, 'NIGHT' | 'DAY' | 'DUSK' | 'DAWN'> = {
  NIGHT: 'NIGHT',
  'LATE NIGHT': 'NIGHT',
  MIDNIGHT: 'NIGHT',
  EVENING: 'NIGHT',
  DUSK: 'DUSK',
  TWILIGHT: 'DUSK',
  SUNSET: 'DUSK',
  'MAGIC HOUR': 'DUSK',
  DAWN: 'DAWN',
  SUNRISE: 'DAWN',
  DAY: 'DAY',
  MORNING: 'DAY',
  AFTERNOON: 'DAY',
};

const TRIVIAL_LOCK_RE = /^(?:none|n\/a|null|undefined|cinematic|default)$/i;
const SERIES_CINEMATOGRAPHY_LOCK_FILENAME = 'cinematography_lock.json';

/**
 * Normalizes a cinematography lock string: trims whitespace, strips matching
 * outer quotes, collapses internal whitespace/newlines, and rejects empty or
 * trivial stub values.
 */
export function normalizeCinematographyLock(raw?: string): string | undefined {
  if (typeof raw !== 'string') return undefined;
  let cleaned = raw.trim();
  if (
    cleaned.length >= 2 &&
    ((cleaned.startsWith('"') && cleaned.endsWith('"')) ||
      (cleaned.startsWith("'") && cleaned.endsWith("'")))
  ) {
    cleaned = cleaned.slice(1, -1).trim();
  }
  cleaned = cleaned.replace(/\s+/g, ' ').trim();
  if (cleaned.length < 15 || TRIVIAL_LOCK_RE.test(cleaned)) {
    return undefined;
  }
  return cleaned;
}

/**
 * Extracts a `Cinematography Lock:` value from an NSS title page (case-insensitive).
 */
export function extractTitlePageCinematographyLock(
  titlePage?: Record<string, string>,
): string | undefined {
  if (!titlePage) return undefined;
  for (const [key, value] of Object.entries(titlePage)) {
    if (/^cinematography[\s_-]*lock$/i.test(key.trim())) {
      return normalizeCinematographyLock(value);
    }
  }
  return undefined;
}

/**
 * Reads the shared series `cinematography_lock.json` from `<vaultDir>` if present.
 */
export function loadSeriesCinematographyLockSync(vaultDir?: string): string | undefined {
  if (!vaultDir) return undefined;
  const lockPath = path.join(vaultDir, SERIES_CINEMATOGRAPHY_LOCK_FILENAME);
  try {
    if (!fsSync.existsSync(lockPath)) return undefined;
    const raw = JSON.parse(fsSync.readFileSync(lockPath, 'utf-8'));
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return undefined;
    return normalizeCinematographyLock((raw as { cinematography_lock?: string }).cinematography_lock);
  } catch {
    return undefined;
  }
}

/**
 * Atomically persists `<vaultDir>/cinematography_lock.json` for multi-episode continuity.
 * Existing locks are preserved unless `force: true` is passed.
 */
export async function saveSeriesCinematographyLock(
  vaultDir: string | undefined,
  lock: string,
  options?: { force?: boolean },
): Promise<void> {
  const normalized = normalizeCinematographyLock(lock);
  if (!vaultDir || !normalized) return;
  const lockPath = path.join(vaultDir, SERIES_CINEMATOGRAPHY_LOCK_FILENAME);
  await fs.mkdir(path.dirname(lockPath), { recursive: true });
  await withFileLock(lockPath, async () => {
    const existing = loadSeriesCinematographyLockSync(vaultDir);
    if (!existing || options?.force) {
      await writeJsonAtomic(lockPath, { cinematography_lock: normalized });
    }
  });
}

const NOCTURNAL_LIGHTING_PRESETS = new Set([
  'luxury_warm_night',
  'warm_amber_luxury_night',
  'moody_desk_lamp',
  'moody_walnut_desk_lamp',
  'noir_diner',
  'elevator_brass_dim',
  'intimate_dining_booth',
  'fbi_listening_post',
  'interrogation_box',
  'warehouse_industrial',
]);

const BRIGHT_LIGHTING_PRESETS = new Set([
  'neutral_daylight',
  'hospital_clinical',
  'courtroom_institutional',
  'domestic_warm',
]);

/**
 * Synthesizes a concise, scene-agnostic default `metadata.cinematography_lock`
 * from screenplay time-of-day, set lighting presets, authored lighting hints,
 * and global style. Deliberately omits room-specific furniture, character names,
 * fixed focal lengths, and camera movements so it stays safe across every shot.
 */
export function synthesizeDefaultCinematographyLock(input: {
  globalStyle?: string;
  timeOfDay?: string;
  lightingPresets?: string[];
  cinematicTropes?: string[];
  lightingFields?: Array<Record<string, string>>;
  locationPrompts?: string[];
}): string {
  const tod = (input.timeOfDay || '').trim().toUpperCase();
  const presets = (input.lightingPresets || [])
    .map(p => p.trim().toLowerCase())
    .filter(Boolean);
  const lightingFields = (input.lightingFields || []).filter(Boolean);
  const promptText = (input.locationPrompts || []).join(' ').toLowerCase();
  const normalizedPresets = presets.map(p => p.replace(/_/g, ' '));
  const signalText = `${normalizedPresets.join(' ')} ${promptText.replace(/_/g, ' ')}`.trim();

  const explicitFilm = lightingFields.map(f => f.film?.trim()).find(Boolean);
  const hasNocturnalPreset = presets.some(p => NOCTURNAL_LIGHTING_PRESETS.has(p));
  const hasBrightPreset = presets.some(p => BRIGHT_LIGHTING_PRESETS.has(p));
  const isNightLike = tod === 'NIGHT' || tod === 'DUSK' || hasNocturnalPreset;
  const isDayLike = tod === 'DAY' || tod === 'DAWN' || (!isNightLike && hasBrightPreset);

  let stockClause: string;
  if (explicitFilm) {
    stockClause = `Shot on ${explicitFilm}`;
  } else if (isNightLike) {
    stockClause = 'Shot on 35mm Kodak Vision3 500T film stock with vintage spherical cinema primes';
  } else if (isDayLike) {
    stockClause = 'Shot on 35mm Kodak Vision3 250D film stock with spherical cinema primes';
  } else {
    stockClause = 'Shot on 35mm Kodak Vision3 cinema film stock with spherical cinema primes';
  }

  const fieldParts: string[] = [];
  const keyHint = lightingFields.map(f => f.key?.trim()).find(Boolean);
  const fillHint = lightingFields.map(f => f.fill?.trim()).find(Boolean);
  const contrastHint = lightingFields.map(f => f.contrast?.trim()).find(Boolean);
  const paletteHint = lightingFields.map(f => f.palette?.trim()).find(Boolean);
  if (keyHint) fieldParts.push(`${keyHint} key lighting`);
  if (fillHint) fieldParts.push(`${fillHint} fill`);
  if (contrastHint) fieldParts.push(`${contrastHint} contrast`);
  if (paletteHint) fieldParts.push(`${paletteHint} palette`);

  let lightingClause: string;
  if (fieldParts.length > 0) {
    lightingClause = `${fieldParts.join(', ')} with smooth specular highlight roll-off`;
  } else if (
    (isNightLike || /\b(?:moody|dim|nocturnal|night|evening)\b/.test(signalText)) &&
    /\b(?:warm|amber|luxury|desk lamp|walnut|banker|booth|elevator|candle|hearth)\b/.test(signalText)
  ) {
    lightingClause =
      'rich warm-amber tungsten practicals against deep cool-slate nocturnal shadows, restrained chiaroscuro contrast with smooth specular highlight roll-off';
  } else if (/\b(?:noir|diner|neon)\b/.test(signalText)) {
    lightingClause =
      'high-contrast moody practical lighting with deep inky shadows, restrained tungsten and neon accents, and crisp highlight roll-off';
  } else if (/\b(?:listening|wiretap|surveillance|fbi|interrogat|dispatch|archive lab)\b/.test(signalText)) {
    lightingClause =
      'motivated overhead practical and console illumination against cool desaturated institutional shadows with controlled mid-contrast';
  } else if (/\b(?:hospital|clinical|courtroom|institutional|medical)\b/.test(signalText)) {
    lightingClause =
      'clean motivated architectural lighting with restrained neutral-cool color balance, soft natural shadow density, and authentic skin tones';
  } else if (/\b(?:warehouse|industrial|sodium|factory|garage)\b/.test(signalText)) {
    lightingClause =
      'high-contrast motivated sodium-vapor and cool industrial practicals with deep perimeter shadows and atmospheric shadow falloff';
  } else if (/\b(?:domestic|warm)\b/.test(signalText)) {
    lightingClause =
      'motivated warm practical interior lighting with soft natural bounce, gentle shadow roll-off, and rich organic color rendition';
  } else if (/\b(?:daylight|neutral daylight)\b/.test(normalizedPresets.join(' ')) || tod === 'DAY') {
    lightingClause =
      'natural motivated daylight with balanced highlight roll-off, authentic shadow depth, and restrained true-to-life color grade';
  } else if (tod === 'NIGHT') {
    lightingClause =
      'motivated practical nocturnal lighting against deep, clean shadows with restrained contrast and natural highlight roll-off';
  } else if (tod === 'DUSK' || tod === 'DAWN') {
    lightingClause =
      'low-angle twilight motivated light with warm-to-cool shadow separation and natural highlight roll-off';
  } else {
    lightingClause =
      'motivated cinematic practical lighting with controlled shadow depth, balanced contrast, and natural highlight roll-off';
  }

  const cleanGlobalStyle = (input.globalStyle || '').trim();
  const gradeClause =
    cleanGlobalStyle && !/^cinematic$/i.test(cleanGlobalStyle)
      ? `grade anchored to ${cleanGlobalStyle}, `
      : '';

  return `${stockClause}; ${lightingClause}, ${gradeClause}tactile natural surface realism (skin pores, woven fabrics, wood grain, aged metal) and fine organic photochemical film grain — zero glossy CGI sheen or digital oversharpening.`;
}

/**
 * Extracts normalized time-of-day token ('NIGHT' | 'DAY' | 'DUSK' | 'DAWN') from a screenplay slugline.
 */
export function extractTimeOfDayFromSlug(slug?: string): 'NIGHT' | 'DAY' | 'DUSK' | 'DAWN' | undefined {
  if (!slug || typeof slug !== 'string') return undefined;
  const upper = slug.trim().toUpperCase();
  if (!upper) return undefined;

  const suffixCandidates: string[] = [];
  const parenIdx = upper.lastIndexOf('(');
  const closeParenIdx = upper.lastIndexOf(')');
  if (parenIdx !== -1 && closeParenIdx > parenIdx) {
    suffixCandidates.push(upper.slice(parenIdx + 1, closeParenIdx).trim());
  }
  const dashIdx = upper.lastIndexOf('-');
  if (dashIdx !== -1) {
    suffixCandidates.push(upper.slice(dashIdx + 1).trim());
  }

  for (const candidate of [...suffixCandidates, upper]) {
    if (TIME_OF_DAY_ALIASES[candidate]) {
      return TIME_OF_DAY_ALIASES[candidate];
    }
  }
  for (const candidate of suffixCandidates) {
    const tokens = candidate.split(/\s+/);
    for (const tok of tokens) {
      if (TIME_OF_DAY_ALIASES[tok]) {
        return TIME_OF_DAY_ALIASES[tok];
      }
    }
  }
  return undefined;
}

export class DirectorShotlistGenerator {
  private cameraAngleFramework: string = '';
  private thinkingLlm: LLMProvider;
  private decisionProvider?: DecisionProvider;

  constructor(
    private llmProvider: LLMProvider,
    thinkingLlmProvider?: LLMProvider,
    decisionProvider?: DecisionProvider,
  ) {
    this.thinkingLlm = thinkingLlmProvider || llmProvider;
    this.decisionProvider = decisionProvider;
    this.loadCameraAngleFramework();
  }

  private loadCameraAngleFramework(): void {
    try {
      const frameworkPath = path.join(process.cwd(), 'references', 'camera_angle_framework.md');
      if (fsSync.existsSync(frameworkPath)) {
        this.cameraAngleFramework = fsSync.readFileSync(frameworkPath, 'utf-8');
      }
    } catch (e) {
      console.warn('⚠️ Could not load camera angle framework reference:', e);
    }
  }

  /**
   * Parse NSS screenplay structurally (deterministic, no LLM) to extract
   * blocking declarations, axis of action, zones, props — everything needed
   * for the ContinuityStateMachine.
   */
  private parseNssStructurally(rawContent: string): FullMetadata | null {
    try {
      const parsedDoc = parseNss(rawContent);
      // Build standing set registry from catalog + custom set files
      const catalogPath = path.resolve('blender/standing_sets_catalog.json');
      let validSetIds: string[] = [];
      if (fsSync.existsSync(catalogPath)) {
        const catalogData = JSON.parse(fsSync.readFileSync(catalogPath, 'utf-8'));
        validSetIds = catalogData.sets ? Object.keys(catalogData.sets) : [];
      }
      // Also include custom standing set files from blender/sets/
      const customSetsDir = path.resolve('blender/sets');
      const customBlendIds = new Set<string>();
      if (fsSync.existsSync(customSetsDir)) {
        const customFiles = fsSync.readdirSync(customSetsDir);
        for (const f of customFiles) {
          if (f.endsWith('.blend')) {
            const setId = path.basename(f, '.blend');
            customBlendIds.add(setId.toLowerCase());
            if (!validSetIds.includes(setId)) validSetIds.push(setId);
          } else if (f.endsWith('.metadata.json')) {
            const setId = path.basename(f, '.metadata.json');
            if (!validSetIds.includes(setId)) validSetIds.push(setId);
          } else if (f.endsWith('.json')) {
            const setId = path.basename(f, '.json');
            if (!validSetIds.includes(setId)) validSetIds.push(setId);
          }
        }
      }
      let compiledMeta: FullMetadata;
      try {
        compiledMeta = compileFull(parsedDoc, { registry: validSetIds });
      } catch (innerErr) {
        if (
          innerErr instanceof CompileError &&
          innerErr.diagnostics.length > 0 &&
          innerErr.diagnostics.every(d => d.code === 'E010')
        ) {
          const missingSets = innerErr.diagnostics.map(d => `${d.entity}@${d.line}`).join(', ');
          console.warn(
            `  ⚠️ Standing set(s) not yet in local registry (${missingSets}) — proceeding with structural NSS parse.`
          );
          compiledMeta = compileFull(parsedDoc, { registry: [] });
        } else {
          throw innerErr;
        }
      }

      // Prefer episode-scoped blender/sets/<#set_name>.blend when exported on disk
      for (const s of compiledMeta.scenes) {
        const episodeSetSlug = (s.set_id || '')
          .trim()
          .replace(/^#/, '')
          .toLowerCase()
          .replace(/[^a-z0-9_]+/g, '_');
        if (episodeSetSlug && customBlendIds.has(episodeSetSlug)) {
          s.standing_set_id = episodeSetSlug;
        }
      }

      // In multi-scene screenplays, prevent implicit preamble "beat_1" IDs from colliding across scenes:
      // if a scene has a preamble beat_1 (with no explicit blocking/dialogue) followed by an explicit beat,
      // fold its action_blocks/characters/props into the first explicit beat; otherwise scope beat_1 by scene_id.
      if (compiledMeta.scenes.length > 1) {
        for (const s of compiledMeta.scenes) {
          if (
            s.beats.length > 1 &&
            s.beats[0].beat_id === 'beat_1' &&
            (!s.beats[0].blocking || s.beats[0].blocking.length === 0) &&
            (!s.beats[0].dialogue || s.beats[0].dialogue.length === 0)
          ) {
            const preamble = s.beats.shift()!;
            const firstExplicit = s.beats[0];
            firstExplicit.action_blocks = [
              ...(preamble.action_blocks || []),
              ...(firstExplicit.action_blocks || []),
            ];
            firstExplicit.characters = [
              ...new Set([...(preamble.characters || []), ...(firstExplicit.characters || [])]),
            ];
            firstExplicit.props = [
              ...new Set([...(preamble.props || []), ...(firstExplicit.props || [])]),
            ];
          } else if (s.beats.length >= 1 && s.beats[0].beat_id === 'beat_1') {
            s.beats[0].beat_id = `${s.scene_id}_beat_1`;
          }
        }
      }

      return compiledMeta;
    } catch (e) {
      console.warn('  ⚠️ NSS structural parse failed — blocking validation will be skipped:', (e as Error).message);
      return null;
    }
  }

  /**
   * Generates baseline DirectorSequence from screenplay text using LLM reasoning.
   */
  private async generateBaselineDirectorSequence(
    scriptPath: string,
    options?: {
      movieId?: string;
      title?: string;
      globalStyle?: string;
      cinematographyLock?: string;
      lockedSeriesCinematographyLock?: string;
    },
    fullMeta?: FullMetadata | null
  ): Promise<DirectorSequence> {
    const rawContent = await fs.readFile(scriptPath, 'utf-8');

    let beatConstraintSection = '';
    const allMetaScenes = fullMeta?.scenes || [];
    const distinctMetaSets = new Set(allMetaScenes.map(s => s.standing_set_id).filter(Boolean));
    const frameMetaSets = new Set(
      allMetaScenes
        .filter(s => s.standing_set_id && s.beats.some(b => b.directives?.mode !== 'montage'))
        .map(s => s.standing_set_id!)
    );
    const beatToStandingSet = new Map<string, string>();
    for (const ms of allMetaScenes) {
      if (!ms.standing_set_id) continue;
      for (const mb of ms.beats) {
        beatToStandingSet.set(mb.beat_id, ms.standing_set_id);
      }
    }

    const allMetaBeats = allMetaScenes.flatMap(s => s.beats) || [];
    if (allMetaBeats.length > 0) {
      const beatList = allMetaBeats
        .map(b => {
          const isMontageBeat = b.directives?.mode === 'montage';
          const beatSetId = beatToStandingSet.get(b.beat_id);
          const isDedicatedFlashbackSet =
            isMontageBeat &&
            distinctMetaSets.size > 1 &&
            Boolean(beatSetId) &&
            !frameMetaSets.has(beatSetId!);
          const tag = isDedicatedFlashbackSet
            ? ` [MODE: FLASHBACK_SET — staged in dedicated 3D set "${beatSetId}"; frame blocked characters normally and mark any V.O./off-screen narrator dialogue with off_screen: true]`
            : isMontageBeat
              ? ' [MODE: MONTAGE — set-free flashback/b-roll imagery]'
              : '';
          return `- "${b.beat_id}"${tag}: ${b.action_blocks?.join(' ') || b.beat_id}`;
        })
        .join('\n');
      const motifNote =
        fullMeta?.motifs && fullMeta.motifs.length > 0
          ? `\nSET-FREE MONTAGE MOTIFS (== MOTIFS ==): ${fullMeta.motifs.map(m => `${m.id} (${m.dna})`).join('; ')}. Keep these motifs strictly inside [MODE: MONTAGE] shots (do NOT place them into standing-set room beats as tabletop INSERTs).\n`
          : '';
      const multiSceneNote =
        fullMeta && fullMeta.scenes.length > 1
          ? `\nCRITICAL MULTI-SCENE / MULTI-SET CONSTRAINT:\nThis screenplay contains ${fullMeta.scenes.length} scene blocks across multiple sets (${[...new Set(fullMeta.scenes.map(s => s.location_id))].join(', ')}). Do NOT collapse the entire screenplay into a single scene_01. Create a separate scene entry in scenes[] whenever the location (#SET) changes:\n${fullMeta.scenes
              .map(
                (s, i) =>
                  `- Scene ${i + 1} (location_id: "${s.location_id}"${s.standing_set_id ? `, standing_set_id: "${s.standing_set_id}"` : ''}): beats [${s.beats.map(b => `"${b.beat_id}"`).join(', ')}]`
              )
              .join('\n')}\n`
          : '';
      beatConstraintSection = `${multiSceneNote}${motifNote}
CRITICAL BEAT ASSIGNMENT CONSTRAINT:
You MUST assign every shot to one of the following exact beat_id values from the screenplay. Do NOT invent new beat IDs:
${beatList}
`;
    }

    const coverageSection = formatCoverageConstraints(fullMeta?.coverage);

    const systemPrompt = `
You are an expert film director and script supervisor parsing a screenplay into a shot list.
Output a JSON document adhering strictly to the schema provided.

CRITICAL INSTRUCTIONS:
1. Extract all characters (including voice_only / off-screen speakers), locations, props, scene synopsis, and beats.
2. Break down every beat and dialogue into cinematic shots (EWS, WS, MWS, MS, MCU, CU, OTS, 2S, INSERT). NEVER assign on-screen spoken dialogue to wide shots (EWS, WS, MWS); frame on-screen speakers in close conversational coverage (MCU, CU, or dirty foreground OTS at 50mm-85mm when two partners share conversational proximity <= 2.5m across a desk, table, or adjacent stations), and reserve tight shared two-shots (2S, <= 1.3m apart, >= 50mm lens) for alliance or confrontation peaks.
3. Reserve INSERT strictly for concrete placed prop close-ups (never use INSERT with a character ID as 'subject' or for single-character body-language/hand-tic beats like knuckles on a table or rubbing fingers — use a tight tabletop/gesture-inclusive MCU or MS >= 50mm on that character instead). Prefer clean 0-human prop-state INSERT cutaways (omit 'interacting_characters'); populate interacting_characters: ["CHAR_ID"] ONLY when physical hand, finger, or boot contact with that placed prop is essential to the beat.
4. Specify camera movement (static, slow_dolly_in, pan_right, etc.), visual details, dramatic intent, dialogue mapping, and target duration for each shot.
5. DO NOT include any 3D coordinates, room dimensions, action zones, or material properties.
6. ALWAYS populate metadata.cinematography_lock with a single concise (25-55 words) verbatim lookdev/cinematography lock tailored to the screenplay's genre, time of day, lighting presets, and global style: film stock/sensor texture, lens rendering character (without fixing one focal length or camera movement), lighting color temperature & shadow contrast, color grade, and tactile material/film-grain realism with zero CGI sheen. Keep it scene-agnostic across all sets — never mention specific rooms, furniture, props, or character names.
${beatConstraintSection}
${coverageSection ? `${coverageSection}\n` : ''}
${this.cameraAngleFramework ? `USE THIS CAMERA ANGLE DECISION FRAMEWORK:\n${this.cameraAngleFramework.substring(0, 1500)}...\n` : ''}
`;

    const pinnedCinematographyLock =
      normalizeCinematographyLock(options?.cinematographyLock) ||
      extractTitlePageCinematographyLock(fullMeta?.title_page) ||
      normalizeCinematographyLock(options?.lockedSeriesCinematographyLock);
    const lightingHints = fullMeta?.scenes
      ? [...new Set(
          fullMeta.scenes.flatMap(s => [
            s.lighting_preset ? `lighting_preset=${s.lighting_preset}` : '',
            s.cinematic_trope ? `cinematic_trope=${s.cinematic_trope}` : '',
          ]).filter(Boolean)
        )]
      : [];
    const cinematographyPromptHint = pinnedCinematographyLock
      ? `\nCINEMATOGRAPHY LOCK (PRESERVE VERBATIM): ${pinnedCinematographyLock}`
      : lightingHints.length > 0
        ? `\nSET LIGHTING / TROPE HINTS: ${lightingHints.join(', ')}`
        : '';

    const userPrompt = `
SCREENPLAY SCRIPT:
${rawContent}

GLOBAL STYLE: ${options?.globalStyle || 'Cinematic'}
MOVIE ID: ${options?.movieId || uuidv4()}
TITLE: ${options?.title || path.basename(scriptPath, path.extname(scriptPath))}${cinematographyPromptHint}

Generate the minimal director shot list JSON adhering to the target schema.
`;

    const expectedDialogueCount = allMetaBeats.reduce(
      (sum, b) => sum + ((b.dialogue || []).filter(d => Boolean(d?.text?.trim())).length),
      0,
    );
    const minAcceptableShots = expectedDialogueCount >= 6
      ? Math.max(3, Math.floor(expectedDialogueCount * 0.35))
      : 1;
    const maxAttempts = 3;
    let response: BaselineDirectorSequence | undefined;
    let lastSceneCount = 0;
    let lastShotCount = 0;
    let attemptUserPrompt = userPrompt;

    for (let attempt = 1; attempt <= maxAttempts; attempt++) {
      let candidate: BaselineDirectorSequence;
      try {
        candidate = await this.thinkingLlm.generateObject<BaselineDirectorSequence>(
          attemptUserPrompt,
          BaselineDirectorSequenceSchema as any,
          systemPrompt
        );
      } catch (err) {
        const errMsg = err instanceof Error ? err.message : String(err);
        const isSchemaSizeError =
          Array.isArray((err as any)?.issues) ||
          /\b(?:too_small|at least 1|scenes|shots|zod)\b/i.test(errMsg);
        if (!isSchemaSizeError) {
          throw err;
        }
        lastSceneCount = 0;
        lastShotCount = 0;
        if (attempt < maxAttempts) {
          console.warn(
            `  ⚠️ Baseline shotlist attempt ${attempt}/${maxAttempts} failed coverage validation (${errMsg}). Retrying...`
          );
          attemptUserPrompt = `${userPrompt}\n\nCRITICAL RETRY: Your previous response returned an empty or truncated scenes[] array. You MUST populate scenes[] with complete shot-by-shot coverage for every scene and dialogue line in the screenplay.`;
          continue;
        }
        throw new Error(
          `Baseline shotlist generation failed after ${maxAttempts} attempts: ${errMsg}`
        );
      }

      const rawScenes = Array.isArray(candidate?.scenes) ? candidate.scenes : [];
      const nonEmptyScenes = rawScenes.filter(
        sc => Array.isArray(sc?.shots) && sc.shots.length > 0,
      );
      const totalShots = nonEmptyScenes.reduce((sum, sc) => sum + sc.shots.length, 0);
      lastSceneCount = nonEmptyScenes.length;
      lastShotCount = totalShots;

      if (nonEmptyScenes.length > 0 && totalShots >= minAcceptableShots) {
        candidate.scenes = nonEmptyScenes;
        response = candidate;
        break;
      }

      if (attempt < maxAttempts) {
        console.warn(
          `  ⚠️ Baseline shotlist attempt ${attempt}/${maxAttempts} returned insufficient coverage (scenes=${nonEmptyScenes.length}, shots=${totalShots}, expected>=${minAcceptableShots}). Retrying...`
        );
        attemptUserPrompt = `${userPrompt}\n\nCRITICAL RETRY: Your previous response returned an empty or truncated scenes[] array. You MUST populate scenes[] with complete shot-by-shot coverage for every scene and dialogue line in the screenplay.`;
      }
    }

    if (!response) {
      throw new Error(
        `Baseline shotlist generation failed after ${maxAttempts} attempts: LLM returned ${lastSceneCount} scene(s) and ${lastShotCount} shot(s) (expected at least ${minAcceptableShots}).`
      );
    }

    if (options?.movieId) response.movie_id = options.movieId;
    if (options?.globalStyle) response.metadata.global_style = options.globalStyle;
    const explicitLock = normalizeCinematographyLock(options?.cinematographyLock);
    if (explicitLock) response.metadata.cinematography_lock = explicitLock;

    return response as DirectorSequence;
  }



  /**
   * Finalizes DirectorSequence schema, validating all fields and ensuring complete audio and metadata propagation.
   */
  private finalizeDirectorSequence(
    sequence: DirectorSequence | any,
    options?: {
      movieId?: string;
      title?: string;
      globalStyle?: string;
      cinematographyLock?: string;
      outputDir?: string;
      seriesVaultDir?: string;
      disableSeriesVault?: boolean;
    },
    stateMachine?: ContinuityStateMachine,
    fullMeta?: FullMetadata | null
  ): DirectorSequence {
    if (fullMeta && fullMeta.scenes.length > 1 && Array.isArray(sequence?.scenes)) {
      partitionScenesByStructuralMeta(sequence, fullMeta);
    }
    if (Array.isArray(sequence?.scenes) && sequence.scenes.length > 1) {
      ensureGlobalSequentialShotIds(sequence.scenes);
    }
    const beatLookup = new Map<string, any>();
    if (fullMeta) {
      for (const s of fullMeta.scenes) {
        for (const b of s.beats) {
          beatLookup.set(b.beat_id, b);
        }
      }

      let firstWakeShotId: string | undefined;
      const isMultiSceneMeta = sequence.scenes.length > 1 && fullMeta.scenes.length > 1;

      for (let sceneIdx = 0; sceneIdx < sequence.scenes.length; sceneIdx++) {
        const scene = sequence.scenes[sceneIdx] as any;
        const matchedMetaScenes = isMultiSceneMeta
          ? resolveMetaScenesForScene(scene, sceneIdx, fullMeta)
          : [fullMeta.scenes[0]].filter(Boolean);
        const matchedMetaScene = matchedMetaScenes[0];
        if (matchedMetaScene?.standing_set_id) {
          scene.standing_set_id = matchedMetaScene.standing_set_id;
        }
        const origLocId = scene.location_id;
        if (matchedMetaScene?.location_id && isMultiSceneMeta) {
          scene.location_id = matchedMetaScene.location_id;
        }
        if (matchedMetaScene?.location_id) {
          scene.slug = scene.slug || matchedMetaScene.location_id;
          if (Array.isArray(sequence.locations)) {
            const matchedLoc =
              sequence.locations.find((l: any) => l.id === scene.location_id || l.id === origLocId) ||
              (sequence.locations.length === 1 && fullMeta.scenes.length === 1 ? sequence.locations[0] : undefined);
            if (matchedLoc && !(matchedLoc as any).slug) {
              (matchedLoc as any).slug = matchedMetaScene.location_id;
            }
          }
        }
        for (let shotIdx = 0; shotIdx < scene.shots.length; shotIdx++) {
          const shot = scene.shots[shotIdx] as any;
          if (shot.beat && beatLookup.has(shot.beat)) {
            const nssBeat = beatLookup.get(shot.beat);
            if (nssBeat.part !== undefined) shot.part = nssBeat.part;
            if (nssBeat.directives) {
              if (nssBeat.directives.cam) shot.camera_source = nssBeat.directives.cam;
              if (nssBeat.directives.timestamp) shot.timestamp_osd = nssBeat.directives.timestamp;
              if (nssBeat.directives.loop) {
                shot.loop_iteration = parseInt(nssBeat.directives.loop, 10);
                if (shot.loop_iteration === 1 && !firstWakeShotId && (shot.shot_type === 'WS' || shot.shot_type === 'ESTABLISHING' || shot.visual_details?.toLowerCase().includes('wake') || shotIdx === 0)) {
                  firstWakeShotId = shot.shot_id;
                }
              }
            }
          }
        }
      }

      for (const scene of sequence.scenes) {
        const loopWakeShotReused = new Set<number>();
        for (let shotIdx = 0; shotIdx < scene.shots.length; shotIdx++) {
          const shot = scene.shots[shotIdx] as any;
          if (shot.loop_iteration && shot.loop_iteration > 1) {
            const isWakeCandidate = shot.shot_type === 'WS' || shot.shot_type === 'ESTABLISHING' || (shotIdx === 0 && !shot.dialogue);
            if (isWakeCandidate && !loopWakeShotReused.has(shot.loop_iteration)) {
              shot.asset_mode = 'reuse';
              shot.reuse_source_shot_id = firstWakeShotId || 'shot_001';
              loopWakeShotReused.add(shot.loop_iteration);
              const baseDur = shot.target_duration_seconds || 3.0;
              if (shot.loop_iteration === 2) {
                shot.target_duration_seconds = Math.max(1.8, Number((baseDur * 0.6).toFixed(1)));
              } else if (shot.loop_iteration === 3) {
                shot.target_duration_seconds = Math.max(1.2, Number((baseDur * 0.35).toFixed(1)));
              } else if (shot.loop_iteration >= 4) {
                shot.target_duration_seconds = 1.0;
              }
            } else {
              shot.asset_mode = 'generate';
            }
          }
        }
      }
    }

    if (Array.isArray(sequence?.scenes)) {
      for (const s of sequence.scenes as any[]) {
        const inferredTod = extractTimeOfDayFromSlug(s.slug || s.setting || s.location_id);
        if (inferredTod && !s.time_of_day) {
          s.time_of_day = inferredTod;
        }
      }
    }

    const primaryTimeOfDay =
      sequence.metadata?.time_of_day ||
      (Array.isArray(sequence?.scenes) ? sequence.scenes.find((s: any) => s.time_of_day)?.time_of_day : undefined) ||
      extractTimeOfDayFromSlug(fullMeta?.scenes?.[0]?.location_id);

    const resolvedMovieId = options?.movieId || sequence.movie_id || uuidv4();
    const seriesMeta = fullMeta?.series || (sequence.metadata as any)?.series;
    const sharedVaultDir =
      !options?.disableSeriesVault && (options?.seriesVaultDir?.trim() || seriesMeta?.series_id)
        ? resolveSeriesVaultPath(options?.outputDir || './output', resolvedMovieId, {
            seriesVaultDir: options?.seriesVaultDir,
            disableSeriesVault: options?.disableSeriesVault,
            seriesId: seriesMeta?.series_id,
          })
        : undefined;
    const lockedVoiceCast = sharedVaultDir ? loadSeriesVoiceCastSync(sharedVaultDir) : {};
    const resolvedGlobalStyle = options?.globalStyle || sequence.metadata?.global_style || 'Cinematic';
    const resolvedCinematographyLock =
      normalizeCinematographyLock(options?.cinematographyLock) ||
      extractTitlePageCinematographyLock(fullMeta?.title_page) ||
      loadSeriesCinematographyLockSync(sharedVaultDir) ||
      normalizeCinematographyLock(sequence.metadata?.cinematography_lock) ||
      synthesizeDefaultCinematographyLock({
        globalStyle: resolvedGlobalStyle,
        timeOfDay: primaryTimeOfDay,
        lightingPresets: (fullMeta?.scenes || [])
          .map(s => s.lighting_preset)
          .filter((p): p is string => Boolean(p)),
        cinematicTropes: (fullMeta?.scenes || [])
          .map(s => s.cinematic_trope)
          .filter((t): t is string => Boolean(t)),
        lightingFields: (fullMeta?.scenes || [])
          .map(s => s.lighting)
          .filter((l): l is Record<string, string> => Boolean(l)),
        locationPrompts: (sequence.locations || [])
          .map((l: any) => String(l?.location_prompt || ''))
          .filter(Boolean),
      });

    const sequenceData: DirectorSequence = {
      movie_id: resolvedMovieId,
      metadata: {
        title: options?.title || sequence.metadata?.title || 'Untitled',
        global_style: resolvedGlobalStyle,
        ...(primaryTimeOfDay ? { time_of_day: primaryTimeOfDay } : {}),
        cinematography_lock: resolvedCinematographyLock,
        ...(sequence.metadata?.style_pack_dir ? { style_pack_dir: sequence.metadata.style_pack_dir } : {}),
        ...(seriesMeta ? { series: seriesMeta } : {}),
      },
      ...(sequence.promises ? { promises: sequence.promises } : {}),
      characters: (() => {
        const assignedVoices: string[] = [];
        for (const v of Object.values(lockedVoiceCast)) {
          if (v && (fsSync.existsSync(v) || fsSync.existsSync(path.join('voices', path.basename(v))))) {
            assignedVoices.push(v);
          }
        }
        return mergeStructuralCharacters(sequence.characters || [], fullMeta?.characters).map(c => {
          const extraChar = c as any;
          const metaChar = fullMeta?.characters?.find(
            mc => String(mc.id || '').trim().toUpperCase() === String(c.id || '').trim().toUpperCase()
          );
          const resolvedPresence = extraChar.presence || metaChar?.presence;
          const charKeyUpper = String(c.id || '').trim().toUpperCase();
          let voiceRef = c.voice_ref_wav || '';
          const directExists = Boolean(voiceRef && fsSync.existsSync(voiceRef));
          const voicesDirPath = voiceRef ? path.join('voices', path.basename(voiceRef)) : '';
          const voicesDirExists = Boolean(voicesDirPath && fsSync.existsSync(voicesDirPath));
          const lockedRaw = lockedVoiceCast[charKeyUpper] || '';
          const lockedDirect = Boolean(lockedRaw && fsSync.existsSync(lockedRaw));
          const lockedVoicesDir = lockedRaw ? path.join('voices', path.basename(lockedRaw)) : '';
          const lockedVoicesExists = Boolean(lockedVoicesDir && fsSync.existsSync(lockedVoicesDir));
          if (directExists) {
            assignedVoices.push(voiceRef);
          } else if (voicesDirExists) {
            voiceRef = voicesDirPath;
            assignedVoices.push(voiceRef);
          } else if (lockedDirect) {
            voiceRef = lockedRaw;
            assignedVoices.push(voiceRef);
          } else if (lockedVoicesExists) {
            voiceRef = lockedVoicesDir;
            assignedVoices.push(voiceRef);
          } else {
            voiceRef = selectVoiceFromCatalogSync(
              { id: c.id, sex: c.sex, age: c.age, dna_prompt: c.dna_prompt },
              assignedVoices
            );
            assignedVoices.push(voiceRef);
          }
          return {
            id: c.id,
            dna_prompt: c.dna_prompt,
            sex: c.sex,
            age: c.age,
            voice_ref_wav: voiceRef,
            reference_images: c.reference_images,
            ...(resolvedPresence ? { presence: resolvedPresence } : {}),
            ...(extraChar.render_fidelity ? { render_fidelity: extraChar.render_fidelity } : {}),
            ...(extraChar.audio_bed ? { audio_bed: extraChar.audio_bed } : {}),
            ...(c.engine ? { engine: c.engine } : {}),
            ...(c.tics ? { tics: c.tics } : {}),
            ...(c.mask_crack ? { mask_crack: c.mask_crack } : {}),
            ...(c.gait ? { gait: c.gait } : {}),
            ...(c.business_default ? { business_default: c.business_default } : {}),
            ...(c.softening_target ? { softening_target: c.softening_target } : {}),
            ...(c.voice_profile ? { voice_profile: c.voice_profile } : {}),
            ...(c.acting_profile ? { acting_profile: c.acting_profile } : {}),
            ...((extraChar.wardrobe || extraChar.wardrobe_default) ? { wardrobe: extraChar.wardrobe || extraChar.wardrobe_default } : {}),
            ...(extraChar.states ? { states: extraChar.states } : {}),
          };
        });
      })(),
      locations: sequence.locations.map(l => ({
        id: l.id,
        ...((l as any).slug ? { slug: (l as any).slug } : {}),
        location_prompt: l.location_prompt,
        ...(l.blend_file ? { blend_file: l.blend_file } : {}),
      })),
      props: (sequence.props || []).map(p => {
        const extraProp = p as any;
        return {
          id: p.id,
          prompt: p.prompt,
          reference_path: p.reference_path,
          ...(extraProp.is_motif !== undefined ? { is_motif: extraProp.is_motif } : {}),
          ...(extraProp.persists !== undefined ? { persists: extraProp.persists } : {}),
          ...(extraProp.role ? { role: extraProp.role } : {}),
          ...(extraProp.hero !== undefined ? { hero: extraProp.hero } : {}),
          ...(extraProp.clue !== undefined ? { clue: extraProp.clue } : {}),
          ...(extraProp.states ? { states: extraProp.states } : {}),
        };
      }),
      scenes: sequence.scenes.map(scene => {
        const sceneBeats = ((scene as any).beats || scene.relational_blocking?.beats?.map(b => ({
          beat_id: b.beat_id,
          description: b.description,
        })) || []).map((b: any) => ({
          beat_id: b.beat_id,
          description: b.description,
          ...(b.mode ? { mode: b.mode } : {}),
          ...(b.veracity ? { veracity: b.veracity } : {}),
        }));
        const sceneBeatIdSet = new Set<string>([
          ...sceneBeats.map((b: any) => b.beat_id).filter(Boolean),
          ...scene.shots.map(s => s.beat).filter((b): b is string => Boolean(b)),
        ]);
        const serializedWorldStates = stateMachine
          ? (sequence.scenes.length > 1 && sceneBeatIdSet.size > 0
              ? stateMachine.serialize().filter((ws: any) => sceneBeatIdSet.has(ws.beat_id))
              : stateMachine.serialize())
          : undefined;
        return {
        scene_id: scene.scene_id,
        location_id: scene.location_id,
        ...((scene as any).slug ? { slug: (scene as any).slug } : {}),
        ...((scene as any).time_of_day ? { time_of_day: (scene as any).time_of_day } : {}),
        synopsis: scene.situational_setup || (scene as any).synopsis,
        ...(scene.standing_set_id ? { standing_set_id: scene.standing_set_id } : {}),
        ...(scene.standing_set_description ? { standing_set_description: scene.standing_set_description } : {}),
        ...(scene.compiled_slots ? { compiled_slots: scene.compiled_slots } : {}),
        ...(scene.spielberg_analysis ? { spielberg_analysis: scene.spielberg_analysis } : {}),
        ...(scene.coverage_report ? { coverage_report: scene.coverage_report } : {}),
        ...(scene.scene_bible ? { scene_bible: scene.scene_bible } : {}),
        ...(serializedWorldStates ? { world_states: serializedWorldStates } : ((scene as any).world_states ? { world_states: (scene as any).world_states } : {})),
        ...(scene.relational_blocking && (scene.relational_blocking as any).room ? { relational_blocking: scene.relational_blocking } : {}),
        ...((scene as any).geo_spatial_layout ? { geo_spatial_layout: (scene as any).geo_spatial_layout } : {}),
        beats: sceneBeats,
        shots: scene.shots.map(s => {
          const extra = s as any;
          let character_postures = extra.character_postures;
          if (!character_postures && s.beat && stateMachine) {
            const state = stateMachine.getState(s.beat);
            if (state) {
              character_postures = {};
              for (const [charId, actor] of state.actors.entries()) {
                if (actor.posture) {
                  character_postures[charId] = actor.posture;
                }
              }
            }
          }
          // Construct audio metadata block
          const handlePre = extra.handle_pre_seconds !== undefined ? extra.handle_pre_seconds : 0.25;
          const handlePost = extra.handle_post_seconds !== undefined ? extra.handle_post_seconds : 0;
          const dialogueTiming = s.dialogue ? {
            start_offset_s: handlePre,
            estimated_duration_s: Math.max(1.0, Number(((s.target_duration_seconds || 3.0) - handlePre - handlePost).toFixed(2))),
          } : undefined;

          const roomToneProfile = scene.standing_set_id
            ? `${scene.standing_set_id}_acoustic`
            : `${scene.location_id}_acoustic`;

          const audioMeta = {
            ...(dialogueTiming ? { dialogue_timing: dialogueTiming } : {}),
            room_tone_profile: roomToneProfile,
            ...(extra.score_cue ? { score_cue: extra.score_cue } : {}),
            ...(extra.foley_cues ? { foley_cues: extra.foley_cues } : {}),
            ...(extra.sound_effects ? { sound_effects: extra.sound_effects } : {}),
          };

          const candidateAngle = [
            extra.angle,
            s.camera?.angle,
            extra.height,
            (s as any).camera_height,
          ].find(v => normalizeDirectorAngle(v) !== undefined);
          const normalizedAngle = normalizeDirectorAngle(candidateAngle);

          const nssBeatForShot = s.beat ? beatLookup.get(s.beat) : undefined;
          const beatOrientation = (() => {
            if (!nssBeatForShot?.action_blocks?.length) return undefined;
            const st = (s.camera?.shot_type || s.shot_type || '').toUpperCase();
            const matchingBlock = st
              ? nssBeatForShot.action_blocks.find((ab: string) => new RegExp(`^\\s*${st}\\b`, 'i').test(ab) && extractSubjectOrientation(ab))
              : undefined;
            if (matchingBlock) return extractSubjectOrientation(matchingBlock);
            for (const ab of nssBeatForShot.action_blocks) {
              const orient = extractSubjectOrientation(ab);
              if (orient) return orient;
            }
            return undefined;
          })();
          const explicitOrientation =
            extractSubjectOrientation(s.camera?.angle) ||
            extractSubjectOrientation(s.visual_details) ||
            beatOrientation;

          return {
            shot_id: s.shot_id,
            beat: s.beat,
            ...(extra.part !== undefined ? { part: extra.part } : {}),
            shot_type: s.camera?.shot_type || 'WS',
            camera_movement: s.camera?.camera_movement || 'static',
            asset_mode: extra.asset_mode || 'generate',
            ...(extra.reuse_source_shot_id ? { reuse_source_shot_id: extra.reuse_source_shot_id } : {}),
            ...(extra.camera_source ? { camera_source: extra.camera_source } : {}),
            ...(extra.timestamp_osd ? { timestamp_osd: extra.timestamp_osd } : {}),
            ...(extra.transition_type ? { transition_type: extra.transition_type } : {}),
            ...(extra.text_card_body ? { text_card_body: extra.text_card_body } : {}),
            ...(extra.audio_bed ? { audio_bed: extra.audio_bed } : {}),
            ...(extra.loop_iteration !== undefined ? { loop_iteration: extra.loop_iteration } : {}),
            visual_details: s.visual_details,
            cinematic_look: s.cinematic_look,
            dramatic_intent: s.dramatic_intent,
            subject: s.subject || ((s.blocking_anchor && !/^zone_|_zone$/i.test(s.blocking_anchor.trim())) ? s.blocking_anchor : 'room.center'),
            ...(extra.interacting_characters &&
            Array.isArray(extra.interacting_characters) &&
            extra.interacting_characters.length > 0 &&
            (s.camera?.shot_type || s.shot_type || '').toUpperCase() === 'INSERT'
              ? {
                  interacting_characters: [
                    ...new Set(
                      extra.interacting_characters
                        .map((id: string) => String(id).trim().toUpperCase())
                        .filter(Boolean)
                    ),
                  ],
                }
              : {}),
            ...(extra.is_montage !== undefined ? { is_montage: extra.is_montage } : {}),
            ...(extra.montage_veracity ? { montage_veracity: extra.montage_veracity } : {}),
            ...(Array.isArray(extra.motifs) && extra.motifs.length > 0 ? { motifs: extra.motifs } : {}),
            ...(Array.isArray(extra.montage_characters) ? { montage_characters: extra.montage_characters } : {}),
            blocking_anchor: s.blocking_anchor || s.subject,
            aperture: s.camera?.aperture || extra.aperture || resolveOpticalDefaults(s.camera?.shot_type || s.shot_type || 'MS', extra.dramatic_role).aperture,
            end_beat: s.end_beat,
            derived: s.derived,
            dialogue: s.dialogue ? {
              speaker_id: s.dialogue.speaker_id,
              text: s.dialogue.text,
              emotion: s.dialogue.emotion || 'neutral',
              ...((s.dialogue as any).off_screen ? { off_screen: true } : {}),
            } : undefined,
            target_duration_seconds: s.target_duration_seconds || 3.0,
            director_priority: ['must', 'should', 'could'].includes(s.director_priority as any) ? s.director_priority : undefined,
            audio: Object.keys(audioMeta).length > 0 ? audioMeta : undefined,
            // Propagate new fields from coverage validator / eyeline resolver / state machine
            ...(extra.look_direction ? { look_direction: extra.look_direction } : {}),
            ...(extra.handle_pre_seconds !== undefined ? { handle_pre_seconds: extra.handle_pre_seconds } : {}),
            ...(extra.handle_post_seconds !== undefined ? { handle_post_seconds: extra.handle_post_seconds } : {}),
            ...(extra.reaction_stakes ? { reaction_stakes: extra.reaction_stakes } : {}),
            ...(extra.transition_out ? { transition_out: extra.transition_out } : {}),
            ...(normalizedAngle ? { angle: normalizedAngle } : {}),
            lens_mm: s.camera?.focal_length_mm || extra.lens_mm || resolveOpticalDefaults(s.camera?.shot_type || s.shot_type || 'MS', extra.dramatic_role).focal_length_mm,
            ...(extra.dramatic_role ? { dramatic_role: extra.dramatic_role } : {}),
            ...(extra.power_status ? { power_status: extra.power_status } : {}),
            ...(extra.spatial_tension ? { spatial_tension: extra.spatial_tension } : {}),
            ...(s.camera ? {
              camera: {
                ...s.camera,
                ...(explicitOrientation ? { angle: explicitOrientation } : (normalizedAngle ? { angle: normalizedAngle } : {})),
              },
            } : {}),
            ...(extra.score_cue ? { score_cue: extra.score_cue } : {}),
            ...(character_postures && Object.keys(character_postures).length > 0 ? { character_postures } : {}),
            ...(extra.character_poses && Object.keys(extra.character_poses).length > 0 ? { character_poses: extra.character_poses } : {}),
          };
        }),
      };
      }),
    };

    normalizeMontageMetadataInSequence(sequenceData, fullMeta);
    populateSequenceCharacterPoses(sequenceData);
    return DirectorSequenceSchema.parse(sequenceData);
  }

  /**
   * Parses screenplay markdown content (.nss.md) through:
   * 1. NSS Structural Parse → ContinuityStateMachine (blocking validation)
   * 2. LLM Baseline Shot List Generation
   * 3. DramaticDirector Pass (Spielberg 10-step analysis, dramatic intent)
   * 4. EyelineResolver Pass (look_direction from axis/a_side)
   * 5. CoverageValidator Pass (scored reactions, re-establishing wides, OTS pairs, handles)
   * 6. ShotValidator Pass (ID integrity, enum normalization, blocking validation)
   * 7. Minimal DirectorSequence compilation
   */
  async generateShotList(
    scriptPath: string,
    options?: {
      movieId?: string;
      title?: string;
      globalStyle?: string;
      cinematographyLock?: string;
      blendPath?: string;
      setZoneIds?: string[];
      setPropIds?: string[];
      maxShotDurationSec?: number;
      outputDir?: string;
      seriesVaultDir?: string;
      disableSeriesVault?: boolean;
    }
  ): Promise<DirectorSequence> {
    console.log(`🎬 Generating director shot list from script: ${scriptPath}...`);

    // Step 1: Parse NSS structurally for blocking data
    console.log('  🔧 Step 1: Structural NSS parse for blocking & continuity data...');
    const rawContent = await fs.readFile(scriptPath, 'utf-8');
    const fullMeta = this.parseNssStructurally(rawContent);
    const inferredSetIds = [
      ...new Set(
        (fullMeta?.scenes || [])
          .map(s => s.standing_set_id)
          .filter((id): id is string => typeof id === 'string' && id.trim().length > 0)
      ),
    ];
    if (inferredSetIds.length > 1) {
      console.log(`    🏛️ Multiple sets detected in screenplay (${inferredSetIds.length} sets): ${inferredSetIds.join(', ')}`);
    }
    const discoveredZones: string[] = [];
    const discoveredProps: string[] = [];
    const setInventoryBySetId = new Map<string, { zones: string[]; props: string[] }>();
    if (inferredSetIds.length > 0) {
      for (let i = 0; i < inferredSetIds.length; i++) {
        const inv = await discoverSetInventory(i === 0 ? options?.blendPath : undefined, inferredSetIds[i]);
        setInventoryBySetId.set(inferredSetIds[i], inv);
        discoveredZones.push(...inv.zones);
        discoveredProps.push(...inv.props);
      }
    } else {
      const inv = await discoverSetInventory(options?.blendPath, undefined);
      discoveredZones.push(...inv.zones);
      discoveredProps.push(...inv.props);
    }
    const metaZoneIds = (fullMeta?.zones || [])
      .map((z: any) => (typeof z === 'string' ? z : z?.id))
      .filter((z): z is string => typeof z === 'string' && z.trim().length > 0);
    const heldMetaPropIds = (fullMeta?.props || [])
      .filter((p: any) => {
        const pl = p?.placement;
        return (typeof pl === 'string' && /\bheld\s*\(/i.test(pl)) || (pl && typeof pl === 'object' && pl.character);
      })
      .map((p: any) => String(p.id).trim().toUpperCase())
      .filter(Boolean);
    const validSetZoneIds = [
      ...new Set([
        ...(options?.setZoneIds || []),
        ...discoveredZones,
        ...metaZoneIds,
      ]),
    ];
    const validSetPropIds = [
      ...new Set([
        ...(options?.setPropIds || []),
        ...discoveredProps,
        ...(discoveredProps.length > 0 || (options?.setPropIds && options.setPropIds.length > 0) ? heldMetaPropIds : []),
      ]),
    ];

    let stateMachine: ContinuityStateMachine | undefined;

    if (fullMeta) {
      if (validSetZoneIds.length > 0) {
        const existingZoneSet = new Set(
          (fullMeta.zones || []).map((z: any) => String(typeof z === 'string' ? z : z?.id || '').toLowerCase())
        );
        for (const zid of validSetZoneIds) {
          const cleanZid = String(zid).trim().replace(/^\{|\}$/g, '');
          if (cleanZid && !existingZoneSet.has(cleanZid.toLowerCase())) {
            fullMeta.zones = fullMeta.zones || [];
            fullMeta.zones.push({
              id: cleanZid,
              furniture: '',
              posture: /seat|chair|sofa|couch|booth|stool/i.test(cleanZid) ? 'seated' : 'standing',
            } as any);
            existingZoneSet.add(cleanZid.toLowerCase());
          }
        }
      }
      const beatSetMap = new Map<string, string>();
      const setZonesMap = new Map<string, Set<string>>();
      const beatSceneMap = new Map<string, string>();
      if (fullMeta.scenes.length > 1) {
        for (let sIdx = 0; sIdx < fullMeta.scenes.length; sIdx++) {
          const s = fullMeta.scenes[sIdx];
          const setKey = s.standing_set_id || s.location_id || s.scene_id || 'default';
          const sceneKey = s.scene_id || `scene_${sIdx + 1}`;
          for (const b of s.beats) {
            beatSetMap.set(b.beat_id, setKey);
            beatSceneMap.set(b.beat_id, sceneKey);
          }
          const zSet = setZonesMap.get(setKey) || new Set<string>();
          for (const zid of s.set_zones || []) {
            const clean = String(zid).trim().replace(/^\{|\}$/g, '');
            if (clean) zSet.add(clean);
          }
          if (s.standing_set_id) {
            for (const zid of setInventoryBySetId.get(s.standing_set_id)?.zones || []) {
              const clean = String(zid).trim().replace(/^\{|\}$/g, '');
              if (clean) zSet.add(clean);
            }
          }
          if (zSet.size > 0) {
            setZonesMap.set(setKey, zSet);
          }
        }
      }
      const allBeats = fullMeta.scenes.flatMap(s => s.beats);
      stateMachine = new ContinuityStateMachine(
        allBeats,
        fullMeta.zones || [],
        fullMeta.props,
        fullMeta.characters,
        beatSetMap,
        setZonesMap,
        beatSceneMap,
      );
      const states = stateMachine.getAllStates();
      const blockingChanges = states.filter(s => s.blocking_changed).length;
      console.log(`    ✅ ContinuityStateMachine: ${states.length} beats, ${blockingChanges} blocking changes`);
    }

    // Step 2: Generate baseline director sequence via LLM reasoning
    console.log('  📄 Step 2: Generating baseline shot list from screenplay...');
    const preSeriesId = fullMeta?.series?.series_id;
    const preVaultDir =
      !options?.disableSeriesVault && (options?.seriesVaultDir?.trim() || preSeriesId)
        ? resolveSeriesVaultPath(options?.outputDir || './output', options?.movieId || 'pending', {
            seriesVaultDir: options?.seriesVaultDir,
            disableSeriesVault: options?.disableSeriesVault,
            seriesId: preSeriesId,
          })
        : undefined;
    const lockedSeriesCinematographyLock = loadSeriesCinematographyLockSync(preVaultDir);
    const baselineDirSeq = await this.generateBaselineDirectorSequence(
      scriptPath,
      {
        ...options,
        ...(lockedSeriesCinematographyLock ? { lockedSeriesCinematographyLock } : {}),
      },
      fullMeta,
    );

    // Step 2b: Map LLM beat IDs → NSS structural beat IDs
    let sceneTransitionOut: string | undefined;
    if (fullMeta) {
      // Backfill and enrich characters with compiled structural NSS metadata (including voice_only speakers)
      baselineDirSeq.characters = mergeStructuralCharacters(
        baselineDirSeq.characters || [],
        fullMeta.characters,
      );

      // Ensure all props declared structurally in fullMeta are present in baselineDirSeq.props
      if (fullMeta.props && fullMeta.props.length > 0) {
        baselineDirSeq.props = baselineDirSeq.props || [];
        const existingPropIds = new Set(baselineDirSeq.props.map(p => p.id));
        for (const metaProp of fullMeta.props) {
          if (!existingPropIds.has(metaProp.id)) {
            baselineDirSeq.props.push({
              id: metaProp.id,
              prompt: metaProp.prompt || metaProp.id,
              reference_path: metaProp.reference_path || '',
              ...(metaProp.hero !== undefined ? { hero: metaProp.hero } : {}),
              ...(metaProp.clue !== undefined ? { clue: metaProp.clue } : {}),
            });
            existingPropIds.add(metaProp.id);
          }
        }
      }

      const isMultiScene = baselineDirSeq.scenes.length > 1 && fullMeta.scenes.length > 1;
      for (let sceneIdx = 0; sceneIdx < baselineDirSeq.scenes.length; sceneIdx++) {
        const scene = baselineDirSeq.scenes[sceneIdx];
        const matchedMetaScenes = isMultiScene
          ? resolveMetaScenesForScene(scene, sceneIdx, fullMeta)
          : [fullMeta.scenes[0]].filter(Boolean);
        const matchedMetaScene = matchedMetaScenes[0];
        if (matchedMetaScene?.standing_set_id) {
          (scene as any).standing_set_id = matchedMetaScene.standing_set_id;
        }
        if (matchedMetaScene?.location_id && isMultiScene) {
          scene.location_id = matchedMetaScene.location_id;
        }
        const allNssBeats = fullMeta.scenes.flatMap(s => s.beats);
        const scopedRawBeats = (isMultiScene && matchedMetaScenes.length > 0)
          ? matchedMetaScenes.flatMap(ms => ms.beats)
          : allNssBeats;
        const activeNssBeats = scopedRawBeats.filter(
          b => b.axis_of_action || (b.blocking && b.blocking.length > 0) || (b.directives && Object.keys(b.directives).length > 0) || (b.action_blocks && b.action_blocks.length > 0) || (b.beat_id !== 'beat_1')
        );
        const nssBeats = activeNssBeats.length > 0 ? activeNssBeats : scopedRawBeats;
        const validNssBeatIds = scopedRawBeats.map(b => b.beat_id);
        const allValidNssBeatIds = allNssBeats.map(b => b.beat_id);
        const llmBeatIds = [
          ...new Set([
            ...(scene.beats || []).map(b => b.beat_id),
            ...scene.shots.map(s => s.beat).filter((b): b is string => Boolean(b)),
          ]),
        ];
        const beatIdMap = new Map<string, string>();

        for (const rawBeatId of llmBeatIds) {
          const matched =
            (rawBeatId !== 'beat_1' && allValidNssBeatIds.includes(rawBeatId) ? rawBeatId : undefined) ||
            matchBeatId(rawBeatId, validNssBeatIds, nssBeats) ||
            (nssBeats.length === 1 ? nssBeats[0].beat_id : undefined) ||
            matchBeatId(rawBeatId, allValidNssBeatIds, allNssBeats);
          if (matched) {
            beatIdMap.set(rawBeatId, matched);
          } else {
            console.warn(`  ⚠️ Could not match LLM beat "${rawBeatId}" to structural NSS beats (${validNssBeatIds.join(', ')}).`);
          }
        }

        if (beatIdMap.size > 0) {
          // Rewrite beat IDs on scene beats
          for (const beat of scene.beats || []) {
            const mapped = beatIdMap.get(beat.beat_id);
            if (mapped) beat.beat_id = mapped;
          }
          // Ensure scoped NSS beats exist in scene.beats
          const existingBeatIds = new Set((scene.beats || []).map(b => b.beat_id));
          for (const nssBeat of nssBeats) {
            if (!existingBeatIds.has(nssBeat.beat_id)) {
              scene.beats = scene.beats || [];
              scene.beats.push({
                beat_id: nssBeat.beat_id,
                description: nssBeat.action_blocks?.join(' ') || nssBeat.beat_id,
              });
              existingBeatIds.add(nssBeat.beat_id);
            }
          }
          // Rewrite beat IDs on shots
          for (const shot of scene.shots) {
            if (shot.beat) {
              const mapped = beatIdMap.get(shot.beat);
              if (mapped) shot.beat = mapped;
            }
          }
          console.log(`    🔗 Beat ID mapping: ${beatIdMap.size} LLM beats → NSS beats (${[...new Set(beatIdMap.values())].join(', ')})`);
        }
        const reconciledBaseline = reconcileDialogueShotBeats(scene.shots as any[], nssBeats);
        if (reconciledBaseline > 0) {
          console.log(`    🎯 Reconciled ${reconciledBaseline} dialogue shot(s) to authoritative NSS beats`);
        }
      }

      if (fullMeta.scenes.length > 1) {
        const beforeSceneCount = baselineDirSeq.scenes.length;
        partitionScenesByStructuralMeta(baselineDirSeq, fullMeta);
        if (baselineDirSeq.scenes.length !== beforeSceneCount) {
          const distinctSets = [
            ...new Set(baselineDirSeq.scenes.map((s: any) => s.standing_set_id || s.location_id).filter(Boolean)),
          ];
          console.log(
            `    🏛️ Partitioned ${beforeSceneCount} LLM scene(s) into ${baselineDirSeq.scenes.length} structural scene(s) across ${distinctSets.length} set(s) (${distinctSets.join(', ')})`
          );
        }
      }

      // Extract scene transition from raw screenplay (FADE OUT, CUT TO, etc.)
      const fadeMatch = rawContent.match(/^>?\s*FADE\s+OUT\.?\s*$/im);
      if (fadeMatch) {
        sceneTransitionOut = 'fade';
      }
    }

    // Step 3: Load references & run Dramatic Direction Pass directly on DirectorSequence
    const standingSetCatalog = new StandingSetCatalog(path.resolve('blender/standing_sets_catalog.json'));
    await standingSetCatalog.load();

    let directingReference = '';
    let cameraAngleFramework = '';
    let spielbergReference = '';

    try {
      const dirPath = path.join(process.cwd(), 'references', 'Directing_Framework.md');
      const camPath = path.join(process.cwd(), 'references', 'camera_angle_framework.md');
      const procPath = path.join(process.cwd(), 'references', 'Steven_Spielberg_Scene_Construction.md');
      const craftPath = path.join(process.cwd(), 'references', 'Steven_Spielberg_Craft.md');

      if (fsSync.existsSync(dirPath)) directingReference = fsSync.readFileSync(dirPath, 'utf-8');
      if (fsSync.existsSync(camPath)) cameraAngleFramework = fsSync.readFileSync(camPath, 'utf-8');
      if (fsSync.existsSync(procPath) && fsSync.existsSync(craftPath)) {
        spielbergReference = `${fsSync.readFileSync(procPath, 'utf-8')}\n\n---\n\n${fsSync.readFileSync(craftPath, 'utf-8')}`;
      }
    } catch (e) {
      console.warn('  ⚠️ Could not load complete cinematic reference guides — proceeding with defaults.');
    }

    // Build blocking constraints from the state machine for the DramaticDirector
    let blockingConstraints = '';
    if (stateMachine) {
      const allStates = stateMachine.getAllStates();
      const lines: string[] = [];
      for (const state of allStates) {
        const actorLines: string[] = [];
        for (const [charId, actor] of state.actors) {
          actorLines.push(`  - ${charId}: ${actor.posture} at ${actor.zone}`);
        }
        if (actorLines.length > 0) {
          lines.push(`Beat "${state.beat_id}":\n${actorLines.join('\n')}`);
        } else {
          lines.push(`Beat "${state.beat_id}":\n  - (preamble before the first blocking beat — characters already hold their first-beat positions; the scene's opening shot must be a wide that shows them in the location)`);
        }
      }
      blockingConstraints = lines.join('\n\n');
    }

    console.log('  🎭 Step 3: Running DramaticDirector pass (Spielberg 10-step analysis & dramatic intent)...');
    const director = new DramaticDirector(
      this.thinkingLlm,
      standingSetCatalog,
      directingReference,
      cameraAngleFramework,
      VideoType.MOVIE,
      spielbergReference,
      blockingConstraints,
      formatCoverageConstraints(fullMeta?.coverage)
    );
    const directedSequence = await director.direct(baselineDirSeq);

    // Step 3b: Map directed beat IDs -> NSS structural beat IDs
    if (fullMeta) {
      const isMultiScene = directedSequence.scenes.length > 1 && fullMeta.scenes.length > 1;
      const allNssBeats = fullMeta.scenes.flatMap(s => s.beats);
      const allValidNssBeatIds = allNssBeats.map(b => b.beat_id);
      const canonicalOrder = new Map<string, number>(allNssBeats.map((b, idx) => [b.beat_id, idx]));

      for (let sceneIdx = 0; sceneIdx < directedSequence.scenes.length; sceneIdx++) {
        const scene = directedSequence.scenes[sceneIdx];
        const matchedMetaScenes = isMultiScene
          ? resolveMetaScenesForScene(scene, sceneIdx, fullMeta)
          : [fullMeta.scenes[0]].filter(Boolean);
        const matchedMetaScene = matchedMetaScenes[0];
        if (matchedMetaScene?.standing_set_id) {
          scene.standing_set_id = matchedMetaScene.standing_set_id;
        }
        if (matchedMetaScene?.location_id && isMultiScene) {
          scene.location_id = matchedMetaScene.location_id;
        }
        const scopedRawBeats = (isMultiScene && matchedMetaScenes.length > 0)
          ? matchedMetaScenes.flatMap(ms => ms.beats)
          : allNssBeats;
        // Filter NSS beats to active ones with directives, blocking, axis of action, or opening action blocks
        const activeNssBeats = scopedRawBeats.filter(
          b => b.axis_of_action || (b.blocking && b.blocking.length > 0) || (b.directives && Object.keys(b.directives).length > 0) || (b.action_blocks && b.action_blocks.length > 0) || (b.beat_id !== 'beat_1')
        );
        const nssBeats = activeNssBeats.length > 0 ? activeNssBeats : scopedRawBeats;
        const validNssBeatIds = scopedRawBeats.map(b => b.beat_id);

        const rawSceneBeatIds = [
          ...new Set([
            ...(scene.relational_blocking?.beats || []).map(b => b.beat_id).filter(Boolean),
            ...((scene as any).beats || []).map((b: any) => b.beat_id).filter(Boolean),
            ...scene.shots.map(s => s.beat).filter((b): b is string => Boolean(b)),
          ]),
        ];
        const beatIdMap = new Map<string, string>();

        const hasDirectedSubBeatsOnCoarseScene =
          nssBeats.length === 1 &&
          rawSceneBeatIds.length >= 2 &&
          (scene.relational_blocking?.beats || []).filter(b => (b.actors || []).length > 0).length >= 2;

        if (hasDirectedSubBeatsOnCoarseScene) {
          const baseBeatId = nssBeats[0].beat_id;
          const baseOrder = canonicalOrder.get(baseBeatId) ?? sceneIdx * 10;
          let subCounter = 1;
          for (let rIdx = 0; rIdx < rawSceneBeatIds.length; rIdx++) {
            const rawBeatId = rawSceneBeatIds[rIdx];
            if (rIdx === 0 || rawBeatId === baseBeatId) {
              beatIdMap.set(rawBeatId, baseBeatId);
            } else {
              subCounter++;
              const subBeatId = `${baseBeatId}_sub${subCounter}`;
              beatIdMap.set(rawBeatId, subBeatId);
              canonicalOrder.set(subBeatId, baseOrder + (subCounter - 1) * 0.01);
            }
          }
        } else {
          for (const rawBeatId of rawSceneBeatIds) {
            const matched =
              (rawBeatId !== 'beat_1' && allValidNssBeatIds.includes(rawBeatId) ? rawBeatId : undefined) ||
              matchBeatId(rawBeatId, validNssBeatIds, nssBeats) ||
              (nssBeats.length === 1 ? nssBeats[0].beat_id : undefined) ||
              matchBeatId(rawBeatId, allValidNssBeatIds, allNssBeats);
            if (matched) {
              beatIdMap.set(rawBeatId, matched);
            } else {
              console.warn(`  ⚠️ Could not match directed beat "${rawBeatId}" to structural NSS beats (${validNssBeatIds.join(', ')}).`);
            }
          }
        }

        if (beatIdMap.size > 0) {
          if ((scene as any).beats) {
            for (const beat of (scene as any).beats) {
              const mapped = beatIdMap.get(beat.beat_id);
              if (mapped) beat.beat_id = mapped;
            }
          }
          if (scene.relational_blocking?.beats) {
            for (const beat of scene.relational_blocking.beats) {
              const mapped = beatIdMap.get(beat.beat_id);
              if (mapped) beat.beat_id = mapped;
            }
          }
          for (const shot of scene.shots) {
            if (shot.beat) {
              const mapped = beatIdMap.get(shot.beat);
              if (mapped) shot.beat = mapped;
            }
            if ((shot as any).end_beat) {
              const mappedEnd = beatIdMap.get((shot as any).end_beat);
              if (mappedEnd) (shot as any).end_beat = mappedEnd;
            }
          }
          if (hasDirectedSubBeatsOnCoarseScene && stateMachine && scene.relational_blocking?.beats) {
            const sceneSetEntry = scene.standing_set_id ? standingSetCatalog.getSet(scene.standing_set_id) : undefined;
            const allowedZoneSet = new Set<string>([
              ...(fullMeta.zones || []).map(z => z.id.toLowerCase()),
              ...((sceneSetEntry?.action_zones || []).map((z: any) => String(z.name || z.id || '').toLowerCase()).filter(Boolean)),
            ]);
            stateMachine.upsertDirectedSubBeats(nssBeats[0].beat_id, scene.relational_blocking.beats as any, allowedZoneSet);
          }
          console.log(`    🔗 Beat ID mapping: ${beatIdMap.size} directed beats mapped to NSS beats (${[...new Set(beatIdMap.values())].join(', ')})`);

          // If the opening NSS beat (e.g., beat_1) has 0 shots after DramaticDirector,
          // and the very first shot is a non-dialogue establishing shot, keep it on the opening beat.
          if (
            nssBeats.length > 0 &&
            scene.shots.length > 0 &&
            !scene.shots.some(s => s.beat === nssBeats[0].beat_id) &&
            !scene.shots[0].dialogue?.text
          ) {
            scene.shots[0].beat = nssBeats[0].beat_id;
          }

          // Ensure all active NSS beats exist in scene.beats in canonical chronological order
          (scene as any).beats = (scene as any).beats || [];
          const existingBeats = new Set((scene as any).beats.map((b: any) => b.beat_id));
          for (const nb of nssBeats) {
            if (!existingBeats.has(nb.beat_id)) {
              (scene as any).beats.push({
                beat_id: nb.beat_id,
                description: nb.action_blocks?.join(' ') || nb.beat_id,
              });
              existingBeats.add(nb.beat_id);
            }
          }
          (scene as any).beats.sort(
            (a: any, b: any) => (canonicalOrder.get(a.beat_id) ?? 999) - (canonicalOrder.get(b.beat_id) ?? 999)
          );
          // Deduplicate scene.beats entries collapsed onto the same beat_id
          const dedupedBeats: any[] = [];
          const beatById = new Map<string, any>();
          for (const b of (scene as any).beats) {
            const existing = beatById.get(b.beat_id);
            if (!existing) {
              const copy = { ...b };
              beatById.set(b.beat_id, copy);
              dedupedBeats.push(copy);
            } else if (b.description && b.description !== existing.description) {
              existing.description = existing.description
                ? `${existing.description} ${b.description}`
                : b.description;
            }
          }
          (scene as any).beats = dedupedBeats;

          if (scene.relational_blocking?.beats) {
            const existingBlockBeats = new Set(scene.relational_blocking.beats.map(b => b.beat_id));
            for (const nb of nssBeats) {
              if (!existingBlockBeats.has(nb.beat_id)) {
                scene.relational_blocking.beats.push({
                  beat_id: nb.beat_id,
                  description: nb.action_blocks?.join(' ') || nb.beat_id,
                  actors: [],
                });
                existingBlockBeats.add(nb.beat_id);
              }
            }
            const dedupedBlockBeats: typeof scene.relational_blocking.beats = [];
            const blockBeatById = new Map<string, (typeof scene.relational_blocking.beats)[number]>();
            for (const bb of scene.relational_blocking.beats) {
              const existing = blockBeatById.get(bb.beat_id);
              if (!existing) {
                const copy = { ...bb, actors: [...(bb.actors || [])] };
                blockBeatById.set(bb.beat_id, copy);
                dedupedBlockBeats.push(copy);
              } else if (bb.description && bb.description !== existing.description) {
                existing.description = existing.description
                  ? `${existing.description} ${bb.description}`
                  : bb.description;
              }
            }
            scene.relational_blocking.beats = dedupedBlockBeats;
          }

          // Deduplicate relational_blocking.beats by beat_id (merge descriptions) and sort chronologically
          if (scene.relational_blocking?.beats) {
            const dedupMap = new Map<string, typeof scene.relational_blocking.beats[0]>();
            for (const beat of scene.relational_blocking.beats) {
              const existing = dedupMap.get(beat.beat_id);
              if (existing) {
                // Merge descriptions, avoiding pure duplicates
                if (beat.description && !existing.description.includes(beat.description)) {
                  existing.description = `${existing.description} | ${beat.description}`;
                }
              } else {
                dedupMap.set(beat.beat_id, { ...beat });
              }
            }
            scene.relational_blocking.beats = Array.from(dedupMap.values()).sort(
              (a, b) => (canonicalOrder.get(a.beat_id) ?? 999) - (canonicalOrder.get(b.beat_id) ?? 999)
            );
            if (dedupMap.size < beatIdMap.size) {
              console.log(`    🔗 Beat dedup: ${beatIdMap.size} → ${dedupMap.size} unique beats`);
            }
          }
        }
        const reconciledDirected = reconcileDialogueShotBeats(scene.shots as any[], nssBeats);
        if (reconciledDirected > 0) {
          console.log(`    🎯 Reconciled ${reconciledDirected} dialogue shot(s) to authoritative NSS beats`);
        }
      }
      normalizeMontageMetadataInSequence(directedSequence, fullMeta);
    }

    // Step 3c: Split long monologues (>11.5s) at sentence boundaries before coverage validation
    const maxShotDur = options?.maxShotDurationSec ?? 11.5;
    for (const scene of directedSequence.scenes) {
      const beforeCount = scene.shots.length;
      scene.shots = enforceConsecutiveSameSubjectAngleContrast(
        splitLongMonologueShots(scene.shots as any[], maxShotDur)
      ) as any;
      if (scene.shots.length > beforeCount) {
        console.log(`    ✂️ Split long monologues (> ${maxShotDur}s): ${beforeCount} → ${scene.shots.length} shots`);
      }
    }
    if (directedSequence.scenes.length > 1) {
      ensureGlobalSequentialShotIds(directedSequence.scenes);
    }

    // Step 4: Editorial Coverage Validation Pass (runs before eyeline so eyelines see injected OTS/dialogue shots)
    console.log('  ✂️ Step 4: Running CoverageValidator pass (scored reactions, OTS pairs, re-establishing wides)...');
    const validator = new CoverageValidator(this.thinkingLlm, standingSetCatalog, stateMachine, fullMeta || undefined);
    const { sequence: patchedSequence } = await validator.validate(directedSequence, { sceneTransitionOut });

    // Step 4b: Ensure any long monologue shots after coverage validation are split into <=10s takes
    for (const scene of patchedSequence.scenes) {
      const beforeCount = scene.shots.length;
      scene.shots = enforceConsecutiveSameSubjectAngleContrast(
        splitLongMonologueShots(scene.shots as any[], maxShotDur)
      ) as any;
      if (scene.shots.length > beforeCount) {
        console.log(`    ✂️ Post-coverage monologue split (> ${maxShotDur}s): ${beforeCount} → ${scene.shots.length} shots`);
      }
      if (fullMeta?.scenes?.length) {
        const allNssBeats = fullMeta.scenes.flatMap(s => s.beats);
        const reconciledPostCov = reconcileDialogueShotBeats(scene.shots as any[], allNssBeats);
        if (reconciledPostCov > 0) {
          console.log(`    🎯 Post-coverage beat-order reconciliation adjusted ${reconciledPostCov} shot(s)`);
        }
      }
    }
    if (patchedSequence.scenes.length > 1) {
      ensureGlobalSequentialShotIds(patchedSequence.scenes);
    }

    // Step 5: Eyeline Resolution Pass (runs on full patched shot list)
    if (stateMachine) {
      console.log('  👁️ Step 5: Running EyelineResolver pass (look_direction from axis/a_side)...');
      for (const scene of patchedSequence.scenes) {
        const eyelineInputs = scene.shots.map(s => ({
          shot_id: s.shot_id,
          beat: s.beat || '',
          subject: s.subject,
          shot_type: s.camera?.shot_type || '',
          dialogue: s.dialogue,
        }));
        const results = resolveEyelines(eyelineInputs, stateMachine);
        for (const result of results) {
          if (result.look_direction) {
            const shot = scene.shots.find(s => s.shot_id === result.shot_id);
            if (shot) (shot as any).look_direction = result.look_direction;
          }
        }
        const resolved = results.filter(r => r.look_direction).length;
        console.log(`    ✅ Eyelines resolved: ${resolved}/${scene.shots.length} shots`);
      }
    } else {
      console.log('  ⏭️ Step 5: Skipping EyelineResolver (no NSS blocking data available)');
    }

    // Step 6: Shot Validator Pass (ID integrity, enum normalization, blocking validation)
    console.log('  🔍 Step 6: Running ShotValidator pass (ID integrity, enums, required fields, eyeline mirror, beat integrity)...');
    if (fullMeta?.characters?.length) {
      patchedSequence.characters = mergeStructuralCharacters(
        patchedSequence.characters || [],
        fullMeta.characters,
      );
    }
    const characterIds = patchedSequence.characters.map(c => c.id);
    // Ensure patchedSequence.props contains all props from fullMeta and stateMachine
    patchedSequence.props = patchedSequence.props || [];
    const allKnownProps = [
      ...(patchedSequence.props || []),
      ...(fullMeta?.props || []),
      ...(stateMachine?.props || [] as any[]),
    ];
    const uniquePropsMap = new Map<string, any>();
    for (const p of allKnownProps) {
      if (p && p.id && !uniquePropsMap.has(p.id)) {
        uniquePropsMap.set(p.id, p);
      }
    }
    patchedSequence.props = Array.from(uniquePropsMap.values());
    const propIds = patchedSequence.props.map(p => p.id);
    const locationIds = patchedSequence.locations.map(l => l.id);
    const isMultiSceneValidation = patchedSequence.scenes.length > 1;

    for (let sceneIdx = 0; sceneIdx < patchedSequence.scenes.length; sceneIdx++) {
      const scene = patchedSequence.scenes[sceneIdx];
      const activeShotBeats = new Set(scene.shots.map(s => s.beat).filter((b): b is string => Boolean(b)));
      const matchedMetaScenes =
        isMultiSceneValidation && fullMeta
          ? resolveMetaScenesForScene(scene, sceneIdx, fullMeta)
          : [];
      const matchedMetaScene = matchedMetaScenes[0];
      const nssBeatSetForScene = new Set(
        (matchedMetaScenes.length > 0 ? matchedMetaScenes.flatMap(ms => ms.beats) : (fullMeta?.scenes.flatMap(s => s.beats) || [])).map(b => b.beat_id)
      );

      // Prune unreferenced LLM-invented beat entries that have 0 shots in this scene
      if (activeShotBeats.size > 0) {
        if (scene.relational_blocking?.beats && scene.relational_blocking.beats.length > 1) {
          const filtered = scene.relational_blocking.beats.filter(
            b => activeShotBeats.has(b.beat_id) || nssBeatSetForScene.has(b.beat_id)
          );
          if (filtered.length > 0) scene.relational_blocking.beats = filtered;
        }
        if ((scene as any).beats && (scene as any).beats.length > 1) {
          const filtered = (scene as any).beats.filter(
            (b: any) => activeShotBeats.has(b.beat_id) || nssBeatSetForScene.has(b.beat_id)
          );
          if (filtered.length > 0) (scene as any).beats = filtered;
        }
      }

      const sceneKnownBeatIds = new Set<string>();
      for (const beat of (scene.relational_blocking?.beats || [])) {
        sceneKnownBeatIds.add(beat.beat_id);
      }
      for (const beat of ((scene as any).beats || [])) {
        sceneKnownBeatIds.add(beat.beat_id);
      }
      for (const b of activeShotBeats) {
        sceneKnownBeatIds.add(b);
      }
      if (!isMultiSceneValidation) {
        if (stateMachine) {
          for (const state of stateMachine.getAllStates()) {
            sceneKnownBeatIds.add(state.beat_id);
          }
        }
        if (fullMeta) {
          for (const s of fullMeta.scenes) {
            for (const beat of s.beats) {
              sceneKnownBeatIds.add(beat.beat_id);
            }
          }
        }
      } else if (matchedMetaScenes.length > 0) {
        for (const ms of matchedMetaScenes) {
          for (const beat of ms.beats) {
            sceneKnownBeatIds.add(beat.beat_id);
          }
        }
      }

      const sceneSetId = (scene as any).standing_set_id || matchedMetaScene?.standing_set_id;
      const scopedSetInv = sceneSetId ? setInventoryBySetId.get(sceneSetId) : undefined;
      const scopedMetaZones = matchedMetaScenes.flatMap(ms => ms.set_zones || []);
      const sceneMetaZoneIds = scopedMetaZones.length > 0 ? scopedMetaZones : metaZoneIds;
      if (scopedSetInv && scopedSetInv.zones.length > 0) {
        const setZoneSetLower = new Set(scopedSetInv.zones.map(z => z.trim().toLowerCase()));
        const usedOrDeclared = new Set<string>();
        for (const z of sceneMetaZoneIds) {
          const clean = String(z).trim().replace(/^\{|\}$/g, '');
          if (clean) usedOrDeclared.add(clean);
        }
        if (stateMachine) {
          for (const bid of sceneKnownBeatIds) {
            const st = stateMachine.getState(bid);
            if (!st) continue;
            for (const actor of st.actors.values()) {
              if (actor.zone && actor.zone !== 'unknown') {
                usedOrDeclared.add(actor.zone.trim().replace(/^\{|\}$/g, ''));
              }
            }
          }
        }
        const missingZones = Array.from(usedOrDeclared).filter(z => !setZoneSetLower.has(z.toLowerCase()));
        if (missingZones.length > 0) {
          console.log(
            `      ⚠️ Set "${sceneSetId}": NSS zone(s) not in 3D set ActionZones (${missingZones.join(', ')}); Blender setup will fall back to posture/tag matching (available: ${scopedSetInv.zones.join(', ')})`
          );
        }
      }
      const validSetZoneIdsForScene = scopedSetInv
        ? [...new Set([...(options?.setZoneIds || []), ...scopedSetInv.zones, ...sceneMetaZoneIds])]
        : validSetZoneIds;
      const validSetPropIdsForScene = scopedSetInv
        ? [
            ...new Set([
              ...(options?.setPropIds || []),
              ...scopedSetInv.props,
              ...(scopedSetInv.props.length > 0 || (options?.setPropIds && options.setPropIds.length > 0)
                ? heldMetaPropIds
                : []),
            ]),
          ]
        : validSetPropIds;

      const shotValidator = new ShotValidator(
        characterIds,
        propIds,
        stateMachine,
        this.llmProvider,
        sceneKnownBeatIds,
        patchedSequence.props || [],
        locationIds,
        validSetZoneIdsForScene,
        validSetPropIdsForScene,
        this.decisionProvider,
      );

      const { shots: validatedShots, issues } = await shotValidator.validate(
        scene.shots.map(s => ({
          // Pass through extra fields first so explicit fields below are not overwritten by undefined keys on s
          ...(s as any),
          shot_id: s.shot_id,
          beat: s.beat,
          shot_type: s.camera?.shot_type || 'MS',
          camera_movement: s.camera?.camera_movement,
          visual_details: s.visual_details || '',
          dramatic_intent: s.dramatic_intent,
          subject: s.subject || s.blocking_anchor,
          dialogue: s.dialogue ? {
            speaker_id: s.dialogue.speaker_id,
            text: s.dialogue.text,
            emotion: s.dialogue.emotion,
            ...((s.dialogue as any).off_screen ? { off_screen: true } : {}),
          } : undefined,
          target_duration_seconds: s.target_duration_seconds || 3.0,
          director_priority: s.director_priority,
        }))
      );

      // Build a lookup from validated shots by shot_id
      const validatedById = new Map(validatedShots.map(v => [v.shot_id, v]));

      // Apply validated changes back to scene shots
      for (const original of scene.shots) {
        const validated = validatedById.get(original.shot_id);
        if (!validated) continue;
        original.subject = validated.subject;
        if (validated.blocking_anchor) {
          original.blocking_anchor = validated.blocking_anchor;
        }
        original.visual_details = validated.visual_details;
        original.camera.shot_type = validated.shot_type;
        original.camera.camera_movement = validated.camera_movement || 'static';
        if ((validated as any).camera?.focal_length_mm) {
          original.camera.focal_length_mm = (validated as any).camera.focal_length_mm;
        } else if ((validated as any).lens_mm) {
          original.camera.focal_length_mm = (validated as any).lens_mm;
        }
        if ((validated as any).lens_mm) {
          (original as any).lens_mm = (validated as any).lens_mm;
        }
        if (!validated.dialogue) {
          original.dialogue = undefined;
          original.target_duration_seconds = validated.target_duration_seconds;
        } else if (original.dialogue) {
          original.dialogue.speaker_id = validated.dialogue.speaker_id || original.dialogue.speaker_id;
        }
        original.director_priority = validated.director_priority as any;
        original.dramatic_intent = validated.dramatic_intent;
        // Write back look_direction (eyeline mirror fixes + propagation)
        if (validated.look_direction !== undefined) {
          (original as any).look_direction = validated.look_direction;
        }
        if (Array.isArray(validated.interacting_characters) && validated.interacting_characters.length > 0) {
          (original as any).interacting_characters = validated.interacting_characters;
        } else {
          delete (original as any).interacting_characters;
        }
      }

      const errors = issues.filter(i => i.severity === 'error');
      const warnings = issues.filter(i => i.severity === 'warning').length;
      const fixed = issues.filter(i => i.severity === 'fixed').length;
      if (issues.length > 0) {
        console.log(`    📋 Validation: ${fixed} auto-fixed, ${warnings} warnings, ${errors.length} errors`);
        for (const issue of issues.filter(i => i.severity !== 'fixed')) {
          console.log(`      ⚠️ ${issue.shot_id}: [${issue.field}] ${issue.message}`);
        }
      } else {
        console.log('    ✅ All shots pass validation');
      }

      if (errors.length > 0) {
        const detailMsg = errors.map(e => `  - [${e.shot_id}:${e.field}] ${e.message}`).join('\n');
        throw new ShotValidationError(`Shot list validation failed with ${errors.length} error(s):\n${detailMsg}`, errors);
      }
    }

    // Step 7: Finalize and validate DirectorSequence format
    console.log('  📋 Step 7: Finalizing director sequence schema...');
    const finalSequence = this.finalizeDirectorSequence(patchedSequence, options, stateMachine, fullMeta);
    const activeSeriesId = finalSequence.metadata?.series?.series_id;
    if (!options?.disableSeriesVault && (options?.seriesVaultDir?.trim() || activeSeriesId)) {
      const vaultDir = resolveSeriesVaultPath(options?.outputDir || './output', finalSequence.movie_id, {
        seriesVaultDir: options?.seriesVaultDir,
        disableSeriesVault: options?.disableSeriesVault,
        seriesId: activeSeriesId,
      });
      const castUpdates: Record<string, string> = {};
      for (const ch of finalSequence.characters) {
        if (ch.id && ch.voice_ref_wav) {
          castUpdates[ch.id] = ch.voice_ref_wav;
        }
      }
      await saveSeriesVoiceCast(vaultDir, castUpdates);
      if (finalSequence.metadata?.cinematography_lock) {
        const forceLockUpdate = Boolean(
          normalizeCinematographyLock(options?.cinematographyLock) ||
            extractTitlePageCinematographyLock(fullMeta?.title_page),
        );
        await saveSeriesCinematographyLock(vaultDir, finalSequence.metadata.cinematography_lock, {
          force: forceLockUpdate,
        });
      }
    }

    // Step 8: Deterministic check of the screenplay's == COVERAGE == requirements (warn only)
    if (fullMeta?.coverage) {
      const unmet = findUnmetCoverageRequirements(finalSequence.scenes as any, fullMeta.coverage);
      if (unmet.length > 0) {
        console.warn(`  ⚠️ Step 8: Coverage requirements not met (${unmet.length}):`);
        for (const message of unmet) console.warn(`      - ${message}`);
      } else {
        console.log('  ✅ Step 8: All screenplay coverage requirements met');
      }
    }
    return finalSequence;
  }
}

/**
 * Merges structural NSS characters into `existingChars`, enriching existing entries
 * and backfilling any cast members omitted by LLM extraction (e.g., `voice_only` speakers).
 */
export function mergeStructuralCharacters(
  existingChars: any[],
  metaChars?: MetaCharacter[],
): any[] {
  const result = (existingChars || []).map((c) => ({ ...c }));
  if (!metaChars || metaChars.length === 0) {
    return result;
  }

  const metaByUpper = new Map<string, MetaCharacter>();
  for (const mc of metaChars) {
    const key = String(mc?.id || '').trim().toUpperCase();
    if (key) metaByUpper.set(key, mc);
  }

  const seenUpper = new Set<string>();
  for (const char of result) {
    const key = String(char?.id || '').trim().toUpperCase();
    if (!key) continue;
    seenUpper.add(key);
    const metaChar = metaByUpper.get(key);
    if (!metaChar) continue;

    if (!char.dna_prompt) {
      char.dna_prompt = metaChar.dna_prompt || (metaChar.presence ? `Voice-only caller ${metaChar.id}` : metaChar.id);
    }
    if (!char.sex && metaChar.sex) char.sex = metaChar.sex;
    if (!char.age && metaChar.age) char.age = metaChar.age;
    if (!char.voice_ref_wav && metaChar.voice_ref_wav) char.voice_ref_wav = metaChar.voice_ref_wav;
    if (metaChar.engine) char.engine = metaChar.engine;
    if (metaChar.tics) char.tics = metaChar.tics;
    if (metaChar.mask_crack) char.mask_crack = metaChar.mask_crack;
    if (metaChar.gait) char.gait = metaChar.gait;
    if (metaChar.business_default) char.business_default = metaChar.business_default;
    if (metaChar.softening_target) char.softening_target = metaChar.softening_target;
    if (metaChar.voice_profile) char.voice_profile = metaChar.voice_profile;
    if (metaChar.acting_profile) char.acting_profile = metaChar.acting_profile;
    if (metaChar.presence) char.presence = metaChar.presence;
    if (metaChar.render_fidelity) char.render_fidelity = metaChar.render_fidelity;
    if (metaChar.audio_bed) char.audio_bed = metaChar.audio_bed;
    if (metaChar.wardrobe_default && !char.wardrobe) char.wardrobe = metaChar.wardrobe_default;
  }

  for (const metaChar of metaChars) {
    const key = String(metaChar?.id || '').trim().toUpperCase();
    if (!key || seenUpper.has(key)) continue;
    seenUpper.add(key);
    result.push({
      id: metaChar.id,
      dna_prompt: metaChar.dna_prompt || (metaChar.presence ? `Voice-only caller ${metaChar.id}` : metaChar.id),
      voice_ref_wav: metaChar.voice_ref_wav || '',
      ...(metaChar.sex ? { sex: metaChar.sex } : {}),
      ...(metaChar.age ? { age: metaChar.age } : {}),
      ...(metaChar.presence ? { presence: metaChar.presence } : {}),
      ...(metaChar.render_fidelity ? { render_fidelity: metaChar.render_fidelity } : {}),
      ...(metaChar.audio_bed ? { audio_bed: metaChar.audio_bed } : {}),
      ...(metaChar.engine ? { engine: metaChar.engine } : {}),
      ...(metaChar.tics ? { tics: metaChar.tics } : {}),
      ...(metaChar.mask_crack ? { mask_crack: metaChar.mask_crack } : {}),
      ...(metaChar.gait ? { gait: metaChar.gait } : {}),
      ...(metaChar.business_default ? { business_default: metaChar.business_default } : {}),
      ...(metaChar.softening_target ? { softening_target: metaChar.softening_target } : {}),
      ...(metaChar.voice_profile ? { voice_profile: metaChar.voice_profile } : {}),
      ...(metaChar.acting_profile ? { acting_profile: metaChar.acting_profile } : {}),
      ...(metaChar.wardrobe_default ? { wardrobe: metaChar.wardrobe_default } : {}),
    });
  }

  return result;
}

/**
 * Deterministically partitions `sequence.scenes` to align with `fullMeta.scenes` when
 * the screenplay has multiple scenes/sets (e.g., if the LLM collapsed all beats into a
 * single `scene_01` or merged beats from different sets into one scene).
 * Consecutive `fullMeta.scenes` that share the same `(standing_set_id || location_id)`
 * are grouped into a single contiguous scene block.
 */
export function partitionScenesByStructuralMeta(
  sequence: any,
  fullMeta: FullMetadata,
): void {
  if (!fullMeta?.scenes || fullMeta.scenes.length <= 1 || !Array.isArray(sequence?.scenes)) {
    return;
  }

  interface CanonicalGroup {
    groupIdx: number;
    location_id: string;
    standing_set_id?: string;
    beats: FullMetadata['scenes'][number]['beats'];
    beatIds: Set<string>;
  }

  const canonicalGroups: CanonicalGroup[] = [];
  for (const ms of fullMeta.scenes) {
    if (!ms.beats || ms.beats.length === 0) continue;
    const setKey = ms.standing_set_id || ms.location_id || '';
    const prev = canonicalGroups[canonicalGroups.length - 1];
    const prevKey = prev ? (prev.standing_set_id || prev.location_id || '') : '';
    if (prev && setKey && setKey === prevKey) {
      for (const b of ms.beats) {
        if (!prev.beatIds.has(b.beat_id)) {
          prev.beats.push(b);
          prev.beatIds.add(b.beat_id);
        }
      }
    } else {
      canonicalGroups.push({
        groupIdx: canonicalGroups.length,
        location_id: ms.location_id,
        standing_set_id: ms.standing_set_id,
        beats: [...ms.beats],
        beatIds: new Set(ms.beats.map(b => b.beat_id)),
      });
    }
  }

  if (canonicalGroups.length <= 1) return;

  const beatToGroupIdx = new Map<string, number>();
  const allNssBeats: FullMetadata['scenes'][number]['beats'] = [];
  for (const g of canonicalGroups) {
    for (const b of g.beats) {
      beatToGroupIdx.set(b.beat_id, g.groupIdx);
      allNssBeats.push(b);
    }
  }
  const allValidBeatIds = allNssBeats.map(b => b.beat_id);

  // Check if sequence.scenes already separates sets cleanly without mixing groups in a single scene
  const hasMixedGroupScene = sequence.scenes.some((sc: any) => {
    const groupIdxs = new Set(
      (sc.shots || [])
        .map((s: any) => (s.beat ? beatToGroupIdx.get(s.beat) : undefined))
        .filter((idx: number | undefined): idx is number => idx !== undefined)
    );
    return groupIdxs.size > 1;
  });
  const alreadyAligned =
    sequence.scenes.length >= canonicalGroups.length &&
    !hasMixedGroupScene;

  if (alreadyAligned) {
    for (let i = 0; i < sequence.scenes.length; i++) {
      const matched = resolveMetaScenesForScene(sequence.scenes[i], i, fullMeta)[0];
      if (matched?.standing_set_id) sequence.scenes[i].standing_set_id = matched.standing_set_id;
      if (matched?.location_id) sequence.scenes[i].location_id = matched.location_id;
    }
    return;
  }

  const totalInputShots = sequence.scenes.reduce(
    (sum: number, sc: any) => sum + (Array.isArray(sc?.shots) ? sc.shots.length : 0),
    0,
  );
  if (totalInputShots === 0) {
    return;
  }

  const beatDescMap = new Map<string, string>();
  for (const sc of sequence.scenes) {
    for (const b of sc.beats || []) {
      if (b.beat_id && b.description) {
        beatDescMap.set(b.beat_id, b.description);
      }
    }
  }

  const shotsByGroup: any[][] = canonicalGroups.map(() => []);
  let lastGroupIdx = 0;

  for (const sc of sequence.scenes) {
    for (const shot of sc.shots || []) {
      let targetGroupIdx: number | undefined;
      if (shot.beat && beatToGroupIdx.has(shot.beat)) {
        targetGroupIdx = beatToGroupIdx.get(shot.beat);
      } else if (shot.beat) {
        const matchedBeat = matchBeatId(shot.beat, allValidBeatIds, allNssBeats);
        if (matchedBeat && beatToGroupIdx.has(matchedBeat)) {
          shot.beat = matchedBeat;
          targetGroupIdx = beatToGroupIdx.get(matchedBeat);
        }
      }

      if (targetGroupIdx === undefined && shot.dialogue?.text) {
        const dlgNorm = String(shot.dialogue.text).toLowerCase().replace(/[^a-z0-9]/g, '').slice(0, 28);
        if (dlgNorm.length >= 8) {
          for (const g of canonicalGroups) {
            for (const b of g.beats) {
              const found = (b.dialogue || []).some(d => {
                const dn = String(d.text || '').toLowerCase().replace(/[^a-z0-9]/g, '').slice(0, 28);
                return dn.length >= 8 && (dn.includes(dlgNorm.slice(0, 16)) || dlgNorm.includes(dn.slice(0, 16)));
              });
              if (found) {
                targetGroupIdx = g.groupIdx;
                shot.beat = b.beat_id;
                break;
              }
            }
            if (targetGroupIdx !== undefined) break;
          }
        }
      }

      if (targetGroupIdx === undefined) {
        targetGroupIdx = lastGroupIdx;
      }
      lastGroupIdx = targetGroupIdx;

      const grp = canonicalGroups[targetGroupIdx];
      const isSubBeatOfGroup = Boolean(
        shot.beat && Array.from(grp.beatIds).some(bid => String(shot.beat).startsWith(`${bid}_sub`))
      );
      if (!shot.beat || (!grp.beatIds.has(shot.beat) && !isSubBeatOfGroup)) {
        shot.beat = grp.beats[0].beat_id;
      }

      // Drop false cross-room reaction shots injected when scenes were collapsed
      if (!shot.dialogue?.text) {
        const groupChars = new Set<string>();
        for (const b of grp.beats) {
          for (const blk of b.blocking || []) if (blk.character) groupChars.add(blk.character.toUpperCase());
          for (const cid of b.characters || []) groupChars.add(cid.toUpperCase());
          for (const dlg of b.dialogue || []) if (dlg.speaker_id) groupChars.add(dlg.speaker_id.toUpperCase());
        }
        const detailsStr = String(shot.visual_details || '');
        const reactionTargetMatch = detailsStr.match(/\b(?:reaction\s+close-up\s+(?:of|on)|tight\s+reaction\s+close-up\s+on)\s+([A-Z][A-Z0-9_]*)\b/i);
        if (reactionTargetMatch && groupChars.size > 0 && !groupChars.has(reactionTargetMatch[1].toUpperCase())) {
          continue;
        }
      }

      shotsByGroup[targetGroupIdx].push(shot);
    }
  }

  const newScenes: any[] = [];
  for (const grp of canonicalGroups) {
    const groupShots = shotsByGroup[grp.groupIdx];
    if (groupShots.length === 0) {
      grp.beats.forEach((beat, bIdx) => {
        const firstDlg = beat.dialogue?.[0];
        const firstBlk = beat.blocking?.[0];
        const subj = (!firstDlg?.off_screen ? firstDlg?.speaker_id : undefined) || firstBlk?.character || beat.characters?.[0] || 'room.center';
        groupShots.push({
          shot_id: grp.beats.length > 1
            ? `shot_seed_${grp.groupIdx + 1}_${bIdx + 1}`
            : `shot_seed_${grp.groupIdx + 1}`,
          beat: beat.beat_id,
          shot_type: 'MCU',
          subject: subj,
          visual_details: beat.action_blocks?.join(' ') || `${subj} in ${grp.location_id}.`,
          camera_movement: 'static',
          angle: 'eye_level',
          lens_mm: 50,
          target_duration_seconds: 4.0,
          ...(firstDlg ? {
            dialogue: {
              speaker_id: firstDlg.speaker_id,
              text: firstDlg.text,
              emotion: 'neutral',
              ...(firstDlg.off_screen ? { off_screen: true } : {}),
            },
          } : {}),
        });
      });
    }

    newScenes.push({
      scene_id: `scene_${String(grp.groupIdx + 1).padStart(2, '0')}`,
      location_id: grp.location_id,
      ...(grp.standing_set_id ? { standing_set_id: grp.standing_set_id } : {}),
      synopsis: grp.beats
        .map(b => beatDescMap.get(b.beat_id) || b.action_blocks?.join(' ') || b.beat_id)
        .join(' '),
      beats: grp.beats.map(b => ({
        beat_id: b.beat_id,
        description: beatDescMap.get(b.beat_id) || b.action_blocks?.join(' ') || b.beat_id,
      })),
      shots: groupShots,
    });
  }

  sequence.scenes = newScenes;
  ensureGlobalSequentialShotIds(sequence.scenes);
}

/**
 * Resolves the structural NSS MetaScene(s) corresponding to a DirectorSequence scene
 * by matching explicit beat IDs and dialogue lines before falling back to scene_id or index.
 */
export function resolveMetaScenesForScene(
  scene: any,
  sceneIdx: number,
  fullMeta: FullMetadata,
): FullMetadata['scenes'] {
  if (!fullMeta?.scenes || fullMeta.scenes.length === 0) return [];
  if (fullMeta.scenes.length === 1) return [fullMeta.scenes[0]];

  const explicitBeatIds = new Set<string>(
    [
      ...((scene as any).beats || []).map((b: any) => b.beat_id),
      ...(scene.relational_blocking?.beats || []).map((b: any) => b.beat_id),
      ...(scene.shots || []).map((s: any) => s.beat),
    ].filter((id): id is string => Boolean(id && id !== 'beat_1' && !/^beat_0*\d+$/i.test(id)))
  );

  if (explicitBeatIds.size > 0) {
    const matchedByBeats = fullMeta.scenes.filter(ms =>
      ms.beats.some(b => explicitBeatIds.has(b.beat_id))
    );
    if (matchedByBeats.length > 0) return matchedByBeats;
  }

  const shotDlgNorms = (scene.shots || [])
    .filter((s: any) => s.dialogue?.text)
    .map((s: any) => String(s.dialogue.text).toLowerCase().replace(/[^a-z0-9]/g, '').slice(0, 28))
    .filter((t: string) => t.length >= 8);

  if (shotDlgNorms.length > 0) {
    const matchedByDlg = fullMeta.scenes.filter(ms =>
      ms.beats.some(b =>
        (b.dialogue || []).some(d => {
          const dNorm = String(d.text || '').toLowerCase().replace(/[^a-z0-9]/g, '').slice(0, 28);
          return dNorm.length >= 8 && shotDlgNorms.some((sn: string) => sn.includes(dNorm.slice(0, 16)) || dNorm.includes(sn.slice(0, 16)));
        })
      )
    );
    if (matchedByDlg.length > 0) return matchedByDlg;
  }

  const byIdx = fullMeta.scenes[sceneIdx];
  if (
    byIdx &&
    (!scene.location_id || byIdx.location_id === scene.location_id || byIdx.set_id === scene.location_id || byIdx.standing_set_id === scene.standing_set_id)
  ) {
    return [byIdx];
  }

  const byIdOrLoc = fullMeta.scenes.find(
    ms =>
      ms.scene_id === scene.scene_id ||
      (scene.standing_set_id && ms.standing_set_id === scene.standing_set_id) ||
      (scene.location_id && (ms.location_id === scene.location_id || ms.set_id === scene.location_id))
  );
  if (byIdOrLoc) return [byIdOrLoc];

  return [byIdx || fullMeta.scenes[0]];
}

/**
 * Deterministic semantic beat matcher: maps raw/LLM beat ID to structural NSS beat ID.
 */
export function matchBeatId(
  rawBeatId: string,
  validBeatIds: string[],
  nssBeats: { beat_id: string; action_blocks?: string[] }[]
): string | undefined {
  if (!rawBeatId) return undefined;
  // 1. Exact match
  if (validBeatIds.includes(rawBeatId)) return rawBeatId;

  // 2. Normalized match (case-insensitive, strip punctuation)
  const normRaw = rawBeatId.toLowerCase().replace(/[^a-z0-9]/g, '');
  for (const validId of validBeatIds) {
    if (validId.toLowerCase().replace(/[^a-z0-9]/g, '') === normRaw) {
      return validId;
    }
  }

  // 3. Substring match
  for (const validId of validBeatIds) {
    const normValid = validId.toLowerCase().replace(/[^a-z0-9]/g, '');
    if (normRaw.includes(normValid) || normValid.includes(normRaw)) {
      return validId;
    }
  }

  // 4. Token overlap against beat descriptions (excluding generic structural tokens like part1/part2/beat/open)
  let bestBeat: string | undefined;
  let bestScore = 0;
  const genericBeatTokens = /^(?:part\d*|beat\d*|scene\d*|open|opening|hook|version|choice|reveal|counter|truth)$/i;
  const rawTokens = rawBeatId
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter(t => t.length > 2 && !genericBeatTokens.test(t));
  if (rawTokens.length > 0) {
    for (const b of nssBeats) {
      const desc = (b.action_blocks?.join(' ') || '').toLowerCase();
      const score = rawTokens.filter(t => desc.includes(t) || b.beat_id.toLowerCase().includes(t)).length;
      if (score > bestScore) {
        bestScore = score;
        bestBeat = b.beat_id;
      }
    }
  }
  if (bestScore > 0 && bestBeat) return bestBeat;

  return undefined;
}

/**
 * Deterministically reconciles dialogue shots whose beat ID drifted onto an adjacent NSS beat
 * back to their authoritative NSS beat based on speaker + dialogue text matching.
 */
export function reconcileDialogueShotBeats(
  shots: Array<Record<string, any>>,
  nssBeats: Array<{ beat_id: string; dialogue?: Array<{ speaker_id?: string; text?: string }> }>,
): number {
  if (!Array.isArray(shots) || !Array.isArray(nssBeats) || nssBeats.length < 2) {
    return 0;
  }
  const normalizeText = (raw: string): string =>
    String(raw || '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, ' ')
      .trim();

  const beatOrder = new Map<string, number>();
  const entries: Array<{ beat_id: string; speaker: string; norm: string; words: Set<string> }> = [];
  for (let idx = 0; idx < nssBeats.length; idx++) {
    const b = nssBeats[idx];
    beatOrder.set(b.beat_id, idx);
    for (const d of b.dialogue || []) {
      const norm = normalizeText(d?.text || '');
      if (!norm) continue;
      entries.push({
        beat_id: b.beat_id,
        speaker: String(d?.speaker_id || '').trim().toUpperCase(),
        norm,
        words: new Set(norm.split(' ').filter(Boolean)),
      });
    }
  }
  if (entries.length === 0) return 0;

  const isTextMatch = (
    normShot: string,
    shotWords: Set<string>,
    normNss: string,
    nssWords: Set<string>,
  ): boolean => {
    if (normShot === normNss) return true;
    if (Math.min(normShot.length, normNss.length) >= 18 && (normShot.includes(normNss) || normNss.includes(normShot))) {
      return true;
    }
    const minWords = Math.min(shotWords.size, nssWords.size);
    if (minWords >= 4) {
      let shared = 0;
      for (const w of shotWords) {
        if (nssWords.has(w)) shared++;
      }
      if (shared / minWords >= 0.75) return true;
    }
    return false;
  };

  let reconciledCount = 0;
  for (const shot of shots) {
    const rawText = shot?.dialogue?.text;
    if (typeof rawText !== 'string' || !rawText.trim()) continue;
    const currentBeat = String(shot.beat || '');
    if (/_sub\d+$/i.test(currentBeat)) continue;

    const normShot = normalizeText(rawText);
    if (!normShot) continue;
    const shotWords = new Set(normShot.split(' ').filter(Boolean));
    const shotSpeaker = String(shot.dialogue?.speaker_id || '').trim().toUpperCase();

    const pool = shotSpeaker
      ? entries.filter(e => e.speaker === shotSpeaker)
      : entries;

    const matchedSet = new Set<string>();
    for (const entry of pool) {
      if (isTextMatch(normShot, shotWords, entry.norm, entry.words)) {
        matchedSet.add(entry.beat_id);
      }
    }
    if (matchedSet.size === 0) continue;

    const matched = Array.from(matchedSet).sort(
      (a, b) => (beatOrder.get(a) ?? 999) - (beatOrder.get(b) ?? 999),
    );
    const target = matched.length === 1
      ? matched[0]
      : (matched.includes(currentBeat) ? currentBeat : matched[0]);

    if (target && target !== currentBeat) {
      shot.beat = target;
      if (typeof shot.end_beat === 'string') {
        const endOrd = beatOrder.get(shot.end_beat);
        const targetOrd = beatOrder.get(target);
        if (endOrd !== undefined && targetOrd !== undefined && endOrd < targetOrd) {
          delete shot.end_beat;
        }
      }
      reconciledCount++;
    }
  }

  // Relocate non-dialogue forward transition shots stranded after the first shot of their end_beat
  // (e.g. after dialogue shots from end_beat were reconciled forward past the transition).
  const isNonDialogueShot = (s: Record<string, any>): boolean => {
    const raw = s?.dialogue?.text;
    return !(typeof raw === 'string' && raw.trim().length > 0);
  };
  const strandedTransitions: Array<Record<string, any>> = [];
  for (let i = 0; i < shots.length; i++) {
    const shot = shots[i];
    if (!isNonDialogueShot(shot)) continue;
    const b = String(shot.beat || '');
    const eb = String(shot.end_beat || '');
    if (!b || !eb || /_sub\d+$/i.test(b) || /_sub\d+$/i.test(eb)) continue;
    const bOrd = beatOrder.get(b);
    const ebOrd = beatOrder.get(eb);
    if (bOrd === undefined || ebOrd === undefined || ebOrd <= bOrd) continue;
    const firstDestIdx = shots.findIndex(s => String(s.beat || '') === eb);
    if (firstDestIdx !== -1 && firstDestIdx < i) {
      strandedTransitions.push(shot);
    }
  }
  for (const shot of strandedTransitions) {
    const currIdx = shots.indexOf(shot);
    const firstDestIdx = shots.findIndex(s => String(s.beat || '') === String(shot.end_beat || ''));
    if (currIdx !== -1 && firstDestIdx !== -1 && firstDestIdx < currIdx) {
      shots.splice(currIdx, 1);
      shots.splice(firstDestIdx, 0, shot);
      reconciledCount++;
    }
  }

  // Advance stale non-dialogue shots (without a forward end_beat) sandwiched after a later beat
  // when all subsequent known-beat shots are at or after that high-water beat.
  let highWaterOrd = -1;
  let highWaterBeat = '';
  for (let i = 0; i < shots.length; i++) {
    const shot = shots[i];
    const b = String(shot.beat || '');
    if (!b || /_sub\d+$/i.test(b)) continue;
    const currOrd = beatOrder.get(b);
    if (currOrd === undefined) continue;
    if (currOrd >= highWaterOrd) {
      highWaterOrd = currOrd;
      highWaterBeat = b;
      continue;
    }
    if (!isNonDialogueShot(shot)) continue;
    const eb = String(shot.end_beat || '');
    const ebOrd = eb ? beatOrder.get(eb) : undefined;
    if (ebOrd !== undefined && ebOrd > currOrd) continue;
    let hasEarlierLaterShot = false;
    for (let j = i + 1; j < shots.length; j++) {
      const laterBeat = String(shots[j].beat || '');
      if (!laterBeat || /_sub\d+$/i.test(laterBeat)) continue;
      const laterOrd = beatOrder.get(laterBeat);
      if (laterOrd !== undefined && laterOrd < highWaterOrd) {
        hasEarlierLaterShot = true;
        break;
      }
    }
    if (!hasEarlierLaterShot && highWaterBeat) {
      shot.beat = highWaterBeat;
      if (ebOrd !== undefined && ebOrd < highWaterOrd) {
        delete shot.end_beat;
      }
      reconciledCount++;
    }
  }

  return reconciledCount;
}

/**
 * Splits dialogue shots exceeding `maxDurationSec` (default 11.5s, or >38 words) at sentence/clause
 * boundaries into multiple consecutive shots within LTX-2.5's single-take sweet spot, progressing
 * framing across distinct camera scales (e.g., MCU -> CU -> MS) while linking continuation chunks
 * via `reuse_source_shot_id` to prevent axial jump-cut drift, and re-numbering shot_ids sequentially.
 */
export function splitLongMonologueShots<T extends Record<string, any>>(
  shots: T[],
  maxDurationSec: number = 11.5,
  maxWords: number = 38,
): T[] {
  const estimateSpeechSec = (text: string): number => {
    const words = text.trim().split(/\s+/).filter(Boolean).length;
    return Number(Math.max(2.5, words / 2.6 + 1.0).toFixed(1));
  };

  const splitIntoSentenceChunks = (text: string, maxSec: number): string[] => {
    const rawParts = text
      .trim()
      .split(/(?<=[.!?…]+["'”’)]*)\s+/)
      .map(s => s.trim())
      .filter(Boolean);

    // Merge segments split after common honorifics/abbreviations or single-letter initials
    const ABBREV_END_RE = /\b(?:Mr|Mrs|Ms|Dr|Prof|St|Sr|Jr|Lt|Sgt|Det|Capt|Col|Gen|Rev|Hon|No|vs|etc|Inc|Ltd|Co|U\.S|U\.K)\.["'”’)]*$/i;
    const INITIAL_END_RE = /(?:^|\s)[A-Z]\.$/;
    const rawSentences: string[] = [];
    for (const part of rawParts) {
      if (rawSentences.length > 0) {
        const prev = rawSentences[rawSentences.length - 1];
        if (ABBREV_END_RE.test(prev) || INITIAL_END_RE.test(prev)) {
          rawSentences[rawSentences.length - 1] = `${prev} ${part}`;
          continue;
        }
      }
      rawSentences.push(part);
    }

    // Further break any single sentence that alone exceeds maxSec at clause punctuation (, ; — :)
    // while keeping short introductory clauses (< 5 words, e.g. "See,") attached to the following clause
    const units: string[] = [];
    for (const sent of rawSentences) {
      if (estimateSpeechSec(sent) > maxSec) {
        const rawClauses = sent
          .split(/(?<=[,;—:]+)\s+/)
          .map(c => c.trim())
          .filter(Boolean);
        if (rawClauses.length > 1) {
          const mergedClauses: string[] = [];
          let pendingPrefix = '';
          for (const cl of rawClauses) {
            const combined = pendingPrefix ? `${pendingPrefix} ${cl}` : cl;
            if (combined.split(/\s+/).filter(Boolean).length < 5) {
              pendingPrefix = combined;
            } else {
              mergedClauses.push(combined);
              pendingPrefix = '';
            }
          }
          if (pendingPrefix) {
            if (mergedClauses.length > 0) {
              mergedClauses[mergedClauses.length - 1] += ` ${pendingPrefix}`;
            } else {
              mergedClauses.push(pendingPrefix);
            }
          }
          if (mergedClauses.length > 1) {
            units.push(...mergedClauses);
            continue;
          }
        }
      }
      units.push(sent);
    }

    if (units.length <= 1) return [text.trim()];

    const chunks: string[] = [];
    let current = '';
    for (const unit of units) {
      const candidate = current ? `${current} ${unit}` : unit;
      if (current && estimateSpeechSec(candidate) > maxSec) {
        chunks.push(current);
        current = unit;
      } else {
        current = candidate;
      }
    }
    if (current) chunks.push(current);
    return chunks.length > 0 ? chunks : [text.trim()];
  };

  const alternateFraming = (baseType: string, chunkIdx: number): { shot_type: string; focal_length_mm: number; aperture: string } => {
    const upper = (baseType || 'MCU').toUpperCase();
    const step = chunkIdx % 3;
    if (step === 0) {
      const opt = resolveOpticalDefaults(upper, 'dialogue_core');
      return { shot_type: upper, focal_length_mm: opt.focal_length_mm, aperture: opt.aperture };
    }
    if (step === 1) {
      const nextType = upper === 'MCU' ? 'CU' : upper === 'CU' ? 'MCU' : upper === 'MS' ? 'MCU' : upper === 'OTS' ? 'MCU' : 'CU';
      const opt = resolveOpticalDefaults(nextType, 'dialogue_core');
      return { shot_type: nextType, focal_length_mm: opt.focal_length_mm, aperture: opt.aperture };
    }
    const thirdType = upper === 'MCU' ? 'MS' : upper === 'CU' ? 'MS' : upper === 'MS' ? 'CU' : upper === 'OTS' ? 'CU' : 'MS';
    const opt = resolveOpticalDefaults(thirdType, 'dialogue_core');
    return { shot_type: thirdType, focal_length_mm: opt.focal_length_mm, aperture: opt.aperture };
  };

  // Enforce the 30-degree camera rule across consecutive monologue chunks on the same side of the 180° axis
  const alternateHorizontalAngle = (
    baseAngle: string | undefined,
    baseYaw: number | undefined,
    chunkIdx: number
  ): { angle: string; yaw_angle_degrees: number } => {
    const norm = String(baseAngle || '3q_frontal_right').trim().toLowerCase();
    const step = chunkIdx % 3;
    if (step === 0) {
      const defaultYaw =
        norm === '3q_frontal_left' ? -25 :
        norm === 'profile_left' ? -65 :
        norm === 'profile_right' ? 65 :
        norm === 'frontal' ? 0 : 25;
      return {
        angle: baseAngle || '3q_frontal_right',
        yaw_angle_degrees: typeof baseYaw === 'number' ? baseYaw : defaultYaw,
      };
    }
    if (step === 1) {
      if (norm === '3q_frontal_left') return { angle: 'profile_left', yaw_angle_degrees: -65 };
      if (norm === 'profile_left') return { angle: '3q_frontal_left', yaw_angle_degrees: -25 };
      if (norm === 'profile_right') return { angle: '3q_frontal_right', yaw_angle_degrees: 25 };
      if (norm === 'frontal') {
        const sign = (typeof baseYaw === 'number' && baseYaw < 0) ? -1 : 1;
        return sign < 0
          ? { angle: '3q_frontal_left', yaw_angle_degrees: -35 }
          : { angle: '3q_frontal_right', yaw_angle_degrees: 35 };
      }
      return { angle: 'profile_right', yaw_angle_degrees: 65 };
    }
    // step === 2
    if (norm === '3q_frontal_left' || norm === 'profile_left') {
      return { angle: 'frontal', yaw_angle_degrees: -10 };
    }
    if (norm === '3q_frontal_right' || norm === 'profile_right') {
      return { angle: 'frontal', yaw_angle_degrees: 10 };
    }
    return { angle: 'profile_right', yaw_angle_degrees: 60 };
  };

  const alternateVerticalAngle = (baseVert: string | undefined, chunkIdx: number): string => {
    const norm = String(baseVert || 'eye_level').trim().toLowerCase();
    const step = chunkIdx % 3;
    if (step === 0) return baseVert || 'eye_level';
    if (step === 1) {
      return norm === 'eye_level' ? 'low' : 'eye_level';
    }
    return norm === 'high' ? 'eye_level' : 'high';
  };

  const SHOT_SCALE_PHRASE: Record<string, string> = {
    CU: 'close-up',
    MCU: 'medium close-up',
    MS: 'medium shot',
    MWS: 'medium wide shot',
    WS: 'wide shot',
  };
  const SHOT_SCALE_PHRASE_RE = /\b(extreme\s+close[- ]?up|medium\s+close[- ]?up|medium\s+wide\s+shot|medium\s+shot|close[- ]?up|wide\s+shot|over[- ]the[- ]shoulder(?:\s+shot)?)\b/i;

  const rewriteVisualDetailsShotScale = (
    visualDetails: string | undefined,
    targetShotType: string,
  ): string | undefined => {
    if (!visualDetails) return visualDetails;
    const targetPhrase = SHOT_SCALE_PHRASE[targetShotType.toUpperCase()];
    if (!targetPhrase) return visualDetails;
    return visualDetails.replace(SHOT_SCALE_PHRASE_RE, (match) => {
      if (match[0] && match[0] === match[0].toUpperCase() && match[0] !== match[0].toLowerCase()) {
        return targetPhrase[0].toUpperCase() + targetPhrase.slice(1);
      }
      return targetPhrase;
    });
  };

  const expanded: T[] = [];
  const oldToFirstNewIdx = new Map<string, number>();

  for (const shot of shots) {
    const dlgText = shot.dialogue?.text?.trim();
    const wordCount = dlgText ? dlgText.split(/\s+/).filter(Boolean).length : 0;
    const estDur = dlgText ? estimateSpeechSec(dlgText) : 0;
    const targetDur = Number(shot.target_duration_seconds || 3.0);
    const effectiveDur = Math.max(targetDur, estDur);

    if (!dlgText || (effectiveDur <= maxDurationSec && wordCount <= maxWords)) {
      if (shot.shot_id) oldToFirstNewIdx.set(shot.shot_id, expanded.length);
      expanded.push({ ...shot });
      continue;
    }

    const chunks = splitIntoSentenceChunks(dlgText, maxDurationSec);
    if (chunks.length <= 1) {
      if (shot.shot_id) oldToFirstNewIdx.set(shot.shot_id, expanded.length);
      expanded.push({ ...shot });
      continue;
    }

    const sourceOldId = shot.shot_id || `__monologue_src_${expanded.length}`;
    oldToFirstNewIdx.set(sourceOldId, expanded.length);
    const baseShotType = shot.camera?.shot_type || shot.shot_type || 'MCU';
    const baseHorizAngle = shot.camera?.angle;
    const baseYaw = shot.camera?.yaw_angle_degrees;
    const baseVertAngle = shot.angle;

    for (let idx = 0; idx < chunks.length; idx++) {
      const rawChunkText = chunks[idx].trim();
      const chunkText = rawChunkText
        .replace(/^[a-z]/, ch => ch.toUpperCase())
        .replace(/[,;:—]+$/, '.');
      const chunkDur = Math.min(maxDurationSec, Math.max(3.5, estimateSpeechSec(chunkText)));
      const isLast = idx === chunks.length - 1;
      const framing = alternateFraming(baseShotType, idx);
      const horiz = alternateHorizontalAngle(baseHorizAngle, baseYaw, idx);
      const vertAngle = alternateVerticalAngle(baseVertAngle, idx);
      const framingChanged =
        framing.shot_type.toUpperCase() !== String(baseShotType).toUpperCase() ||
        idx > 0;

      const clone: any = {
        ...shot,
        shot_type: framing.shot_type,
        angle: idx === 0 ? (shot.angle || vertAngle) : vertAngle,
        lens_mm: idx === 0 ? (shot.lens_mm || framing.focal_length_mm) : framing.focal_length_mm,
        aperture: idx === 0 ? (shot.aperture || framing.aperture) : framing.aperture,
        camera_movement: idx === 0 ? (shot.camera?.camera_movement || shot.camera_movement || 'static') : 'static',
        camera: shot.camera
          ? {
              ...shot.camera,
              shot_type: framing.shot_type,
              angle: idx === 0 ? (shot.camera.angle || horiz.angle) : horiz.angle,
              yaw_angle_degrees: idx === 0 ? (shot.camera.yaw_angle_degrees ?? horiz.yaw_angle_degrees) : horiz.yaw_angle_degrees,
              focal_length_mm: idx === 0 ? (shot.camera.focal_length_mm || framing.focal_length_mm) : framing.focal_length_mm,
              aperture: idx === 0 ? (shot.camera.aperture || framing.aperture) : framing.aperture,
              camera_movement: idx === 0 ? (shot.camera.camera_movement || 'static') : 'static',
            }
          : {
              shot_type: framing.shot_type,
              angle: horiz.angle,
              yaw_angle_degrees: horiz.yaw_angle_degrees,
              focal_length_mm: framing.focal_length_mm,
              aperture: framing.aperture,
              camera_movement: 'static',
            },
        dialogue: {
          ...shot.dialogue,
          text: chunkText,
        },
        target_duration_seconds: chunkDur,
        end_beat: isLast ? shot.end_beat : undefined,
      };
      if (idx > 0) {
        clone.reuse_source_shot_id = shot.reuse_source_shot_id || sourceOldId;
        if (framing.shot_type.toUpperCase() !== String(baseShotType).toUpperCase()) {
          clone.visual_details = rewriteVisualDetailsShotScale(shot.visual_details, framing.shot_type);
        }
        if (framingChanged) {
          delete clone.preferred_camera_override;
          if (clone.camera) {
            delete clone.camera.preferred_camera_override;
          }
        }
      }
      expanded.push(clone);
    }
  }

  // Re-index shot_ids sequentially (shot_001, shot_002, ...) and update reuse_source_shot_id references
  const oldIdToNewId = new Map<string, string>();
  for (const [oldId, newIdx] of oldToFirstNewIdx.entries()) {
    oldIdToNewId.set(oldId, `shot_${String(newIdx + 1).padStart(3, '0')}`);
  }

  return expanded.map((shot, idx) => {
    const newId = `shot_${String(idx + 1).padStart(3, '0')}`;
    const updated: any = {
      ...shot,
      shot_id: newId,
    };
    if (updated.reuse_source_shot_id && oldIdToNewId.has(updated.reuse_source_shot_id)) {
      updated.reuse_source_shot_id = oldIdToNewId.get(updated.reuse_source_shot_id);
    }
    return updated as T;
  });
}

/**
 * Ensures shot_ids across all scenes in a multi-scene sequence are globally unique and sequential
 * (shot_001 .. shot_NNN), updating intra-scene reuse_source_shot_id and relational_blocking.shots references.
 */
export function ensureGlobalSequentialShotIds(scenes: any[]): void {
  if (!Array.isArray(scenes) || scenes.length <= 1) return;
  let globalIdx = 0;
  for (const scene of scenes) {
    if (!scene || !Array.isArray(scene.shots)) continue;
    const oldToNew = new Map<string, string>();
    for (const shot of scene.shots) {
      globalIdx++;
      const newId = `shot_${String(globalIdx).padStart(3, '0')}`;
      if (shot.shot_id) {
        oldToNew.set(shot.shot_id, newId);
      }
      shot.shot_id = newId;
    }
    for (const shot of scene.shots) {
      if (shot.reuse_source_shot_id && shot.asset_mode !== 'reuse') {
        if (oldToNew.has(shot.reuse_source_shot_id)) {
          shot.reuse_source_shot_id = oldToNew.get(shot.reuse_source_shot_id);
        } else {
          delete shot.reuse_source_shot_id;
        }
      }
    }
    if (Array.isArray(scene.relational_blocking?.shots)) {
      for (const rbShot of scene.relational_blocking.shots) {
        if (rbShot?.shot_id && oldToNew.has(rbShot.shot_id)) {
          rbShot.shot_id = oldToNew.get(rbShot.shot_id);
        }
      }
    }
  }
}

/**
 * Enforces the 30-degree camera rule and scale contrast on any two consecutive character shots
 * that frame the same subject (e.g., a reaction followed by dialogue of the same character, or
 * two consecutive dialogue turns of the same speaker).
 */
export function enforceConsecutiveSameSubjectAngleContrast<T extends Record<string, any>>(shots: T[]): T[] {
  if (!Array.isArray(shots) || shots.length < 2) return shots;
  const result = shots.map(s => ({ ...s, ...(s.camera ? { camera: { ...s.camera } } : {}) }));

  const angleToYaw = (angle: string | undefined, explicitYaw?: number): number => {
    if (typeof explicitYaw === 'number' && !Number.isNaN(explicitYaw)) return explicitYaw;
    const norm = String(angle || '3q_frontal_right').trim().toLowerCase();
    if (norm === 'frontal') return 0;
    if (norm === '3q_frontal_left') return -25;
    if (norm === '3q_frontal_right') return 25;
    if (norm === 'profile_left') return -65;
    if (norm === 'profile_right') return 65;
    return 25;
  };

  for (let i = 1; i < result.length; i++) {
    const prev: any = result[i - 1];
    const curr: any = result[i];
    const prevSubj = String(prev.subject || '').trim().toUpperCase();
    const currSubj = String(curr.subject || '').trim().toUpperCase();
    if (!prevSubj || prevSubj !== currSubj) continue;
    if (prevSubj === 'ROOM.CENTER' || prevSubj.includes('MASTER')) continue;

    const prevType = String(prev.camera?.shot_type || prev.shot_type || 'MCU').toUpperCase();
    const currType = String(curr.camera?.shot_type || curr.shot_type || 'MCU').toUpperCase();
    if (prevType === 'INSERT' || currType === 'INSERT' || prevType === 'WS' || currType === 'WS') continue;

    const prevAngle = String(prev.camera?.angle || '3q_frontal_right').trim().toLowerCase();
    const currAngle = String(curr.camera?.angle || '3q_frontal_right').trim().toLowerCase();
    const prevYaw = angleToYaw(prevAngle, prev.camera?.yaw_angle_degrees);
    const currYaw = angleToYaw(currAngle, curr.camera?.yaw_angle_degrees);

    // If horizontal angle is identical or differs by < 30 degrees, shift to a distinct >=35 degree angle
    if (prevAngle === currAngle || Math.abs(currYaw - prevYaw) < 30) {
      let nextAngle = 'profile_right';
      let nextYaw = 65;
      if (prevAngle === '3q_frontal_left') {
        nextAngle = 'profile_left';
        nextYaw = -65;
      } else if (prevAngle === 'profile_left') {
        nextAngle = '3q_frontal_left';
        nextYaw = -25;
      } else if (prevAngle === 'profile_right') {
        nextAngle = '3q_frontal_right';
        nextYaw = 25;
      } else if (prevAngle === 'frontal') {
        nextAngle = prevYaw < 0 ? '3q_frontal_left' : '3q_frontal_right';
        nextYaw = prevYaw < 0 ? -35 : 35;
      } else {
        nextAngle = 'profile_right';
        nextYaw = 65;
      }

      curr.camera = {
        ...(curr.camera || {}),
        angle: nextAngle,
        yaw_angle_degrees: nextYaw,
      };
      const prevVert = String(prev.angle || 'eye_level').toLowerCase();
      const currVert = String(curr.angle || 'eye_level').toLowerCase();
      if (prevVert === currVert) {
        curr.angle = prevVert === 'eye_level' ? 'low' : 'eye_level';
      }
    }

    // Also ensure shot scale differs if two consecutive shots of the same subject share the same shot_type
    if (prevType === currType) {
      const nextScale = prevType === 'MCU' ? 'CU' : prevType === 'CU' ? 'MCU' : prevType === 'MS' ? 'MCU' : 'CU';
      const opt = resolveOpticalDefaults(nextScale, 'dialogue_core');
      curr.shot_type = nextScale;
      curr.lens_mm = opt.focal_length_mm;
      curr.aperture = opt.aperture;
      curr.camera = {
        ...(curr.camera || {}),
        shot_type: nextScale,
        focal_length_mm: opt.focal_length_mm,
        aperture: opt.aperture,
      };
    }
  }

  return result;
}

/**
 * Discovers ActionZones and placed prop IDs from a standing set JSON spec or a .blend file
 * (via `director_setup.py --inspect-only`).
 */
export async function discoverSetInventory(
  blendPath?: string,
  standingSetId?: string,
): Promise<{ zones: string[]; props: string[] }> {
  const zones = new Set<string>();
  const props = new Set<string>();

  const collectFromSetJson = (data: any) => {
    if (!data || typeof data !== 'object') return;
    if (Array.isArray(data.action_zones)) {
      for (const z of data.action_zones) {
        const zid = typeof z === 'string' ? z : (z?.id || z?.name || z?.zone_id);
        if (zid) zones.add(String(zid).trim().toLowerCase());
      }
    } else if (data.action_zones && typeof data.action_zones === 'object') {
      for (const k of Object.keys(data.action_zones)) {
        zones.add(k.trim().toLowerCase());
      }
    }
    if (Array.isArray(data.zones)) {
      for (const z of data.zones) {
        const zid = typeof z === 'string' ? z : (z?.id || z?.name || z?.zone_id);
        if (zid) zones.add(String(zid).trim().toLowerCase());
      }
    }
    for (const listKey of ['props', 'dressing_props', 'hero_props', 'dynamic_props', 'objects', 'placements']) {
      if (Array.isArray(data[listKey])) {
        for (const p of data[listKey]) {
          const pid = typeof p === 'string' ? p : (p?.id || p?.prop_id || p?.name);
          if (pid) {
            const clean = String(pid).trim().replace(/^\$/, '').replace(/^(prop_|hero_prop_|hero_)/i, '').toUpperCase();
            if (clean) props.add(clean);
          }
        }
      }
    }
  };

  // 1. Check standing_sets_catalog.json and blender/sets/<id>.json
  const candidateSetIds = new Set<string>();
  if (standingSetId) candidateSetIds.add(standingSetId);
  if (blendPath) {
    candidateSetIds.add(path.basename(blendPath, path.extname(blendPath)).replace(/_staged$/, ''));
  }

  for (const setId of candidateSetIds) {
    const customSetJson = path.resolve('blender/sets', `${setId}.json`);
    if (fsSync.existsSync(customSetJson)) {
      try {
        collectFromSetJson(JSON.parse(fsSync.readFileSync(customSetJson, 'utf-8')));
      } catch {}
    }
    const catalogPath = path.resolve('blender/standing_sets_catalog.json');
    if (fsSync.existsSync(catalogPath)) {
      try {
        const cat = JSON.parse(fsSync.readFileSync(catalogPath, 'utf-8'));
        if (cat?.sets?.[setId]) collectFromSetJson(cat.sets[setId]);
      } catch {}
    }
  }

  // 2. If a .blend file is explicitly provided and exists, inspect its live ActionZones and Props
  if (blendPath && fsSync.existsSync(blendPath)) {
    const tmpJson = path.join(os.tmpdir(), `shots_set_inspect_${Date.now()}_${Math.random().toString(36).slice(2, 7)}.json`);
    const scriptPath = path.resolve('blender/director_setup.py');
    if (fsSync.existsSync(scriptPath)) {
      try {
        const blenderBin = process.env.BLENDER_PATH || 'blender';
        await execAsync(
          `"${blenderBin}" -b "${path.resolve(blendPath)}" --python "${scriptPath}" -- --inspect-only "${tmpJson}"`,
          { timeout: 30000 }
        );
        if (fsSync.existsSync(tmpJson)) {
          const inspected = JSON.parse(fsSync.readFileSync(tmpJson, 'utf-8'));
          collectFromSetJson(inspected);
          await fs.unlink(tmpJson).catch(() => {});
        }
      } catch {
        // Fallback gracefully if headless Blender is unavailable in test/CI environment
      }
    }
  }

  return {
    zones: [...zones],
    props: [...props],
  };
}

function escapeRegexForMontage(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function stripNegatedAndNarrationClauses(rawText: string): string {
  return String(rawText || '')
    .replace(/\b(?:stripped\s+of|without|devoid\s+of|absent)\s+[^,:;.]*/gi, ' ')
    .replace(/\b[A-Za-z0-9_]+(?:\s+[A-Za-z0-9_]+){0,2}\s+gone\b/gi, ' ')
    .replace(/\b(?:while|as)\s+[A-Za-z0-9_ ]+?'s\s+voice(?:over)?\b[^.;]*/gi, ' ')
    .replace(/\b(?:while|as)\s+[A-Za-z0-9_ ]+?\s+narrates\b[^.;]*/gi, ' ')
    .replace(/\b[A-Za-z0-9_]+(?:\s+[A-Za-z0-9_]+){0,2}'s\s+(?:fantasy|lie|lies|alibi|story|fiction|illusion|memory|memories|ghost|voice|words|name|signature)\b/gi, ' ')
    .replace(/\b[A-Za-z0-9_]+(?:\s+[A-Za-z0-9_]+){0,2}'s\s+(?:[A-Za-z0-9_-]+\s+){0,3}(?:studio|shop|workshop|bench|workbenches|office|room|apartment|house|townhouse|gallery|ledger|catalog)\b/gi, ' ');
}

function stripQuotedPrintedText(rawText: string): string {
  return String(rawText || '')
    .replace(/"[^"\n]{4,}"/g, ' ')
    .replace(/(^|[\s(:])'[^'\n]{4,}'(?=[\s.,;:)!?]|$)/g, '$1 ');
}

function matchesEntityWholeWord(text: string, rawId: string): boolean {
  if (!text || !rawId) return false;
  const clean = rawId.trim();
  const spaced = clean.replace(/_/g, ' ');
  const candidates = spaced.toLowerCase() !== clean.toLowerCase() ? [clean, spaced] : [clean];
  return candidates.some((cand) => {
    const rx = new RegExp(`(?<![A-Za-z0-9_])${escapeRegexForMontage(cand)}(?![A-Za-z0-9_])`, 'i');
    return rx.test(text);
  });
}

function collectPlacedPropsFromSetSidecar(setId: string, outSet: Set<string>): void {
  const cleanId = String(setId || '').trim();
  if (!cleanId) return;
  const sidecarPath = path.resolve('blender/sets', `${cleanId}.json`);
  if (!fsSync.existsSync(sidecarPath)) return;
  try {
    const parsed = JSON.parse(fsSync.readFileSync(sidecarPath, 'utf-8'));
    for (const key of ['hero_props', 'dynamic_props', 'props']) {
      if (!Array.isArray(parsed?.[key])) continue;
      for (const entry of parsed[key]) {
        const pid = typeof entry === 'string'
          ? entry
          : (entry?.prop_id || entry?.id || entry?.name);
        if (pid) {
          outSet.add(String(pid).trim().replace(/^(?:prop_|hero_prop_|hero_)/i, '').toUpperCase());
        }
      }
    }
  } catch {
    // Sidecar inspection is best-effort
  }
}

/**
 * Annotates set-free montage motifs (`prop.is_motif = true`) and montage/flashback/recall
 * shots (`is_montage`, `montage_veracity`, `motifs`, `montage_characters`) deterministically
 * from compiled NSS metadata or (for legacy sequences) world_states + presence fallback.
 */
export function normalizeMontageMetadataInSequence(sequence: any, fullMeta?: FullMetadata | null): void {
  if (!sequence || !Array.isArray(sequence.scenes)) return;

  sequence.props = Array.isArray(sequence.props) ? sequence.props : [];
  const propsByUpper = new Map<string, any>();
  for (const p of sequence.props) {
    if (p?.id) propsByUpper.set(String(p.id).trim().toUpperCase(), p);
  }

  const declaredPropIds = new Set<string>(
    (fullMeta?.props || []).map((p) => String(p.id || '').trim().toUpperCase()).filter(Boolean)
  );
  const motifIdSet = new Set<string>();

  for (const p of sequence.props) {
    if (p?.id && p.is_motif === true) {
      motifIdSet.add(String(p.id).trim().toUpperCase());
    }
  }

  if (fullMeta?.motifs && fullMeta.motifs.length > 0) {
    for (const m of fullMeta.motifs) {
      const mid = String(m.id || '').trim();
      const midUp = mid.toUpperCase();
      if (!midUp || declaredPropIds.has(midUp)) continue;
      motifIdSet.add(midUp);
      const existing = propsByUpper.get(midUp);
      if (existing) {
        existing.is_motif = true;
        if (!existing.prompt && m.dna) existing.prompt = m.dna;
      } else {
        const created = { id: mid, prompt: m.dna || mid, is_motif: true };
        sequence.props.push(created);
        propsByUpper.set(midUp, created);
      }
    }
  } else {
    // Legacy fallback when fullMeta is absent: infer unplaced motifs from world_states + sidecars
    const hasFlashbackChar = (sequence.characters || []).some(
      (c: any) => String(c?.presence || '').trim().toLowerCase() === 'flashback_only'
    );
    const hasMontageBeatHint = sequence.scenes.some((sc: any) =>
      (sc.beats || []).some(
        (b: any) => b?.mode === 'montage' || /\bmontage\b/i.test(String(b?.description || ''))
      )
    );
    const placedWorldPropIds = new Set<string>();
    for (const sc of sequence.scenes) {
      if (sc?.standing_set_id) collectPlacedPropsFromSetSidecar(sc.standing_set_id, placedWorldPropIds);
      for (const ws of sc?.world_states || []) {
        if (ws?.props && typeof ws.props === 'object') {
          for (const [k, v] of Object.entries<any>(ws.props)) {
            const pid = String(v?.prop_id || k || '').trim().toUpperCase();
            if (pid) placedWorldPropIds.add(pid);
          }
        }
        if (ws?.actors && typeof ws.actors === 'object') {
          for (const actor of Object.values<any>(ws.actors)) {
            for (const held of actor?.props_held || []) {
              const pid = String(held || '').trim().toUpperCase();
              if (pid) placedWorldPropIds.add(pid);
            }
          }
        }
      }
    }
    if ((hasFlashbackChar || hasMontageBeatHint) && placedWorldPropIds.size > 0) {
      for (const p of sequence.props) {
        const pidUp = String(p?.id || '').trim().toUpperCase();
        if (pidUp && !placedWorldPropIds.has(pidUp)) {
          p.is_motif = true;
          motifIdSet.add(pidUp);
        }
      }
    }
  }

  const flashbackCharSet = new Set<string>();
  const visibleEligibleChars: Array<{ upper: string; id: string }> = [];
  for (const c of sequence.characters || []) {
    const cid = String(c?.id || '').trim();
    if (!cid) continue;
    const upper = cid.toUpperCase();
    const pres = String(c?.presence || '').trim().toLowerCase();
    if (pres === 'flashback_only') flashbackCharSet.add(upper);
    if (pres !== 'voice_only' && pres !== 'voiceover') {
      visibleEligibleChars.push({ upper, id: cid });
    }
  }

  const placedStandingSetProps = new Set<string>();
  for (const p of sequence.props) {
    const pidUp = String(p?.id || '').trim().toUpperCase();
    if (pidUp && !motifIdSet.has(pidUp) && p?.is_motif !== true) {
      placedStandingSetProps.add(pidUp);
    }
  }

  const metaMontageBeats = new Map<string, string | undefined>();
  const metaOffScreenSpeakersByBeat = new Map<string, Set<string>>();
  for (const ms of fullMeta?.scenes || []) {
    for (const mb of ms?.beats || []) {
      if (mb?.directives?.mode === 'montage') {
        metaMontageBeats.set(mb.beat_id, mb.directives.veracity);
      }
      if (mb?.beat_id && Array.isArray(mb.dialogue)) {
        const flagsBySpeaker = new Map<string, boolean[]>();
        for (const d of mb.dialogue as any[]) {
          const spkUp = String(d?.speaker_id || '').trim().toUpperCase();
          if (!spkUp) continue;
          const arr = flagsBySpeaker.get(spkUp) || [];
          arr.push(d?.off_screen === true);
          flagsBySpeaker.set(spkUp, arr);
        }
        for (const [spkUp, flags] of flagsBySpeaker.entries()) {
          if (flags.length > 0 && flags.every(Boolean)) {
            if (!metaOffScreenSpeakersByBeat.has(mb.beat_id)) {
              metaOffScreenSpeakersByBeat.set(mb.beat_id, new Set());
            }
            metaOffScreenSpeakersByBeat.get(mb.beat_id)!.add(spkUp);
          }
        }
      }
    }
  }

  // First propagate beat montage modes onto sc.beats so dedicated flashback sets remain identifiable
  // even on downstream re-invocations without fullMeta (e.g. director-orchestrator).
  for (const sc of sequence.scenes) {
    for (const b of sc?.beats || []) {
      if (!b?.beat_id) continue;
      if (metaMontageBeats.has(b.beat_id)) {
        b.mode = 'montage';
        const ver = metaMontageBeats.get(b.beat_id);
        if (ver && !b.veracity) b.veracity = ver;
      }
    }
  }

  // Detect dedicated 3D flashback sets in multi-set productions (sets whose scenes only contain montage/flashback beats).
  const distinctStandingSets = new Set<string>();
  const frameSetIds = new Set<string>();
  for (const sc of sequence.scenes) {
    const sid = String(sc?.standing_set_id || '').trim();
    if (!sid) continue;
    distinctStandingSets.add(sid);
    const scBeats = Array.isArray(sc?.beats) ? sc.beats : [];
    const scMeta = fullMeta?.scenes?.find(
      (ms) => ms.standing_set_id === sid || (sc?.location_id && ms.location_id === sc.location_id)
    );
    const metaBeats = Array.isArray(scMeta?.beats) ? scMeta!.beats : [];
    let hasNonMontageBeat = false;
    if (scBeats.length > 0) {
      hasNonMontageBeat = scBeats.some((b: any) => {
        const bid = b?.beat_id;
        const isM =
          b?.mode === 'montage' ||
          (bid && metaMontageBeats.has(bid)) ||
          /\bmontage\b/i.test(String(b?.description || ''));
        return !isM;
      });
    } else if (metaBeats.length > 0) {
      hasNonMontageBeat = metaBeats.some((mb) => mb?.directives?.mode !== 'montage');
    } else {
      const locLabel = String(sc?.slug || sc?.location_id || '');
      hasNonMontageBeat = !/\b(?:FLASHBACK|MEMORY|RECALL)\b/i.test(locLabel);
    }
    if (hasNonMontageBeat) {
      frameSetIds.add(sid);
    }
  }
  const dedicatedFlashbackSetIds = new Set<string>();
  if (distinctStandingSets.size > 1) {
    for (const sid of distinctStandingSets) {
      if (!frameSetIds.has(sid)) {
        dedicatedFlashbackSetIds.add(sid);
      }
    }
  }

  const validVeracities = new Set(['true', 'embellished', 'false']);

  for (const sc of sequence.scenes) {
    const isDedicatedFlashbackScene = Boolean(
      sc?.standing_set_id && dedicatedFlashbackSetIds.has(String(sc.standing_set_id).trim())
    );
    const worldActorsByBeat = new Map<string, Set<string>>();
    for (const ws of sc?.world_states || []) {
      if (ws?.beat_id && ws?.actors && typeof ws.actors === 'object') {
        const keys = Object.keys(ws.actors).map((k) => k.trim().toUpperCase()).filter(Boolean);
        if (keys.length > 0) {
          worldActorsByBeat.set(ws.beat_id, new Set(keys));
        }
      }
    }

    const montageBeatMap = new Map<string, string | undefined>(metaMontageBeats);
    for (const b of sc?.beats || []) {
      if (!b?.beat_id) continue;
      if (b.mode === 'montage' || /\bmontage\b/i.test(String(b.description || ''))) {
        montageBeatMap.set(b.beat_id, b.veracity || montageBeatMap.get(b.beat_id));
      }
    }

    for (const shot of sc?.shots || []) {
      if (!shot || typeof shot !== 'object') continue;

      const rawVd = String(shot.visual_details || '');
      const vdUnquoted = stripQuotedPrintedText(rawVd);
      const vdUnquotedNorm = vdUnquoted.replace(/\s+/g, ' ').trim().toLowerCase();
      const subjRaw = String(shot.subject || '').trim();
      const subjUp = subjRaw.toUpperCase().replace(/^\$/, '');

      // Stamp dialogue.off_screen for V.O./O.S. narrators regardless of montage status
      if (shot.dialogue && shot.dialogue.speaker_id) {
        const spkUp = String(shot.dialogue.speaker_id).trim().toUpperCase();
        const metaOffScreen = Boolean(shot.beat && metaOffScreenSpeakersByBeat.get(shot.beat)?.has(spkUp));
        const wsActors = shot.beat ? worldActorsByBeat.get(shot.beat) : undefined;
        const absentFromWorldState = Boolean(wsActors && wsActors.size > 0 && !wsActors.has(spkUp) && spkUp !== subjUp);
        if (shot.dialogue.off_screen === true || metaOffScreen || absentFromWorldState) {
          shot.dialogue.off_screen = true;
        }
      }

      if (shot.reaction_stakes) continue;

      // Dedicated 3D flashback sets stage characters, room masters, and placed props in Blender 3D;
      // only pure unmodeled &MOTIF macro inserts remain set-free is_montage shots.
      if (isDedicatedFlashbackScene) {
        if (motifIdSet.has(subjUp)) {
          shot.is_montage = true;
          shot.camera_movement = 'static';
          if (shot.camera && typeof shot.camera === 'object') {
            shot.camera.camera_movement = 'static';
          }
          shot.motifs = [propsByUpper.get(subjUp)?.id || subjRaw];
          const beatVeracity = shot.beat ? montageBeatMap.get(shot.beat) : undefined;
          if (!shot.montage_veracity && beatVeracity && validVeracities.has(beatVeracity.toLowerCase())) {
            shot.montage_veracity = beatVeracity.toLowerCase();
          }
          shot.montage_characters = [];
        } else {
          delete shot.is_montage;
          delete shot.montage_characters;
        }
        continue;
      }

      if (placedStandingSetProps.has(subjUp)) continue;
      const visualText = stripNegatedAndNarrationClauses(rawVd);

      const matchedMotifs: string[] = [];
      for (const midUp of motifIdSet) {
        const mProp = propsByUpper.get(midUp);
        const canonicalId = mProp?.id || midUp;
        const promptNorm = String(mProp?.prompt || '').replace(/\s+/g, ' ').trim().toLowerCase();
        const promptCore = promptNorm.replace(/^(?:a|an|the)\s+/i, '');
        const promptPrefix = promptCore.length >= 20 ? promptCore.slice(0, Math.min(28, promptCore.length)) : '';
        if (
          subjUp === midUp ||
          matchesEntityWholeWord(vdUnquoted, canonicalId) ||
          (promptPrefix && vdUnquotedNorm.includes(promptPrefix))
        ) {
          matchedMotifs.push(canonicalId);
        }
      }

      const inMontageBeat = Boolean(shot.beat && montageBeatMap.has(shot.beat));
      const subjectIsFlashbackChar = flashbackCharSet.has(subjUp);
      const mentionsFlashbackCharInProse = Array.from(flashbackCharSet).some((fcUp) => {
        const charEntry = visibleEligibleChars.find((v) => v.upper === fcUp);
        return matchesEntityWholeWord(visualText, charEntry?.id || fcUp);
      });
      const hasMontageProseCue = /\b(?:flashback|memory[- ]?bleed|recall|montage)\b/i.test(rawVd);
      const mentionsFlashbackChar =
        subjectIsFlashbackChar ||
        (mentionsFlashbackCharInProse && (inMontageBeat || hasMontageProseCue));

      const mentionsPlacedProp = Array.from(placedStandingSetProps).some((pidUp) =>
        matchesEntityWholeWord(rawVd, propsByUpper.get(pidUp)?.id || pidUp)
      );
      const hasStandingSetCue =
        !mentionsFlashbackChar &&
        matchedMotifs.length === 0 &&
        !/\b(?:recall|flashback|memory|workshop|studio|stove|dockside|river|gallery|wingback|townhouse)\b/i.test(rawVd) &&
        (placedStandingSetProps.has(subjUp) ||
          subjRaw.toLowerCase() === 'room.center' ||
          mentionsPlacedProp ||
          /\b(?:interrogation\s+table|dark\s+laminate|clamp[- ]lamp|suspect_seat_zone|standing_over_table_zone|back_corner_zone|one-way\s+(?:observation\s+)?mirror)\b/i.test(rawVd));

      const shouldMarkMontage =
        shot.is_montage === true ||
        motifIdSet.has(subjUp) ||
        subjectIsFlashbackChar ||
        matchedMotifs.length > 0 ||
        mentionsFlashbackChar ||
        (inMontageBeat && !hasStandingSetCue);

      if (!shouldMarkMontage) continue;

      shot.is_montage = true;
      shot.camera_movement = 'static';
      if (shot.camera && typeof shot.camera === 'object') {
        shot.camera.camera_movement = 'static';
      }

      if (matchedMotifs.length > 0) {
        shot.motifs = matchedMotifs;
      } else if (motifIdSet.has(subjUp)) {
        shot.motifs = [propsByUpper.get(subjUp)?.id || subjRaw];
      }

      const beatVeracity = shot.beat ? montageBeatMap.get(shot.beat) : undefined;
      if (!shot.montage_veracity && beatVeracity && validVeracities.has(beatVeracity.toLowerCase())) {
        shot.montage_veracity = beatVeracity.toLowerCase();
      }

      if (!Array.isArray(shot.montage_characters)) {
        const shotTypeUp = String(shot.shot_type || shot.camera?.shot_type || '').trim().toUpperCase();
        const interactingChars: string[] = Array.isArray(shot.interacting_characters)
          ? shot.interacting_characters.map((c: any) => String(c || '').trim().toUpperCase()).filter(Boolean)
          : [];

        if (shotTypeUp === 'INSERT' && interactingChars.length === 0) {
          shot.montage_characters = [];
        } else {
          const presentChars: string[] = [];
          for (const vc of visibleEligibleChars) {
            if (matchesEntityWholeWord(visualText, vc.id) || (vc.upper === subjUp && flashbackCharSet.has(vc.upper))) {
              if (!presentChars.includes(vc.id)) presentChars.push(vc.id);
            }
          }
          if (presentChars.length === 0 && subjUp && visibleEligibleChars.some((v) => v.upper === subjUp)) {
            if (!/\b(?:voice|voiceover|narrat)/i.test(rawVd)) {
              const match = visibleEligibleChars.find((v) => v.upper === subjUp);
              if (match) presentChars.push(match.id);
            }
          }
          shot.montage_characters = presentChars;
        }
      }
    }
  }
}
