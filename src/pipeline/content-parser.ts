import { LLMProvider } from '../types/providers';
import { MovieSequence, MovieSequenceSchema, MovieShotSchema, SceneBibleSchema } from '../schemas/movie-document';
import { RelationalBlockingSchema } from '../schemas/relational-blocking';
import { ProjectMetadata } from '../types/metadata';
import { Fountain } from 'fountain-js';
import { RateLimiter } from '../utils/rate-limiter';
import { normalizeComparisonText, isDialogueMatch } from '../utils/dialogue-utils';
import { z } from 'zod';
import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import path from 'node:path';
import { StandingSetCatalog } from '../pipelines/blender3d/StandingSetCatalog';
import { resolveOpticalDefaults } from './dramatic-director';

/**
 * Class responsible for parsing screenplay markdown into a structured MovieSequence.
 */
export class ContentParser {
  private fountain: any;
  private rateLimiter: RateLimiter;
  private assetManifest: any = null;
  private expectedDialoguesCache: Map<string, { speaker: string; text: string }[]> = new Map();
  private cameraAngleFramework: string = '';
  private cinematographyGuides: Map<string, { rules: string[]; role_camera_mapping?: Record<string, string>; shot_sequence_patterns?: string[] }> = new Map();
  private standingSetCatalog: StandingSetCatalog;
  private locationToSetMap: Map<string, string> = new Map();

  /**
   * @param provider The LLM provider to use for parsing.
   * @param batchSize Number of scenes to process in each chunk.
   */
  constructor(private provider: LLMProvider, private batchSize: number = 3) {
    this.fountain = new Fountain();
    this.rateLimiter = new RateLimiter();
    this.standingSetCatalog = new StandingSetCatalog(path.resolve('blender/standing_sets_catalog.json'));
    this.loadCameraAngleFramework();
    this.loadCinematographyGuides();
  }

  /**
   * Loads the universal camera angle decision framework from references/.
   */
  private loadCameraAngleFramework(): void {
    try {
      const frameworkPath = path.join(process.cwd(), 'references', 'camera_angle_framework.md');
      if (fsSync.existsSync(frameworkPath)) {
        this.cameraAngleFramework = fsSync.readFileSync(frameworkPath, 'utf-8');
      }
    } catch (e) {
      console.warn('⚠️ Could not load camera angle framework:', e);
    }
  }

  /**
   * Loads cinematography_guide fields from all template.json files.
   * Indexed by archetype_id for lookup during prompt construction.
   */
  private loadCinematographyGuides(): void {
    try {
      const templatesDir = path.join(process.cwd(), 'templates');
      if (!fsSync.existsSync(templatesDir)) return;

      for (const dirName of fsSync.readdirSync(templatesDir)) {
        const templatePath = path.join(templatesDir, dirName, 'template.json');
        if (!fsSync.existsSync(templatePath)) continue;

        try {
          const content = JSON.parse(fsSync.readFileSync(templatePath, 'utf-8'));
          if (content.cinematography_guide && content.archetype_id) {
            this.cinematographyGuides.set(content.archetype_id, content.cinematography_guide);
          }
        } catch (e) {
          // Skip malformed template files
        }
      }

      if (this.cinematographyGuides.size > 0) {
        console.log(`📷 Loaded cinematography guides for: ${[...this.cinematographyGuides.keys()].join(', ')}`);
      }
    } catch (e) {
      console.warn('⚠️ Could not load cinematography guides:', e);
    }
  }

  /**
   * Builds a standing-set-specific cinematography guide prompt section
   * by matching location IDs in the metadata against loaded template guides.
   * Returns empty string if no match is found.
   */
  private getStandingSetGuide(metadata?: ProjectMetadata): string {
    if (!metadata?.locations || this.cinematographyGuides.size === 0) return '';

    const sections: string[] = [];

    for (const [archetypeId, guide] of this.cinematographyGuides) {
      // Check if any location in metadata references this archetype
      const matchesLocation = metadata.locations.some(loc => {
        const locLower = loc.id.toLowerCase().replace(/[^a-z0-9]/g, '');
        const archLower = archetypeId.toLowerCase().replace(/[^a-z0-9]/g, '');
        // Match if the location ID contains the archetype keywords
        // e.g., "INT. THE COURTROOM" matches "courtroom_main"
        const archKeywords = archLower.replace(/[0-9]/g, '').split(/main|2p|3p|solo/).filter(Boolean);
        return archKeywords.some(kw => kw.length > 3 && locLower.includes(kw));
      });

      if (!matchesLocation) continue;

      let section = `### STANDING SET CINEMATOGRAPHY GUIDE (${archetypeId}):\n`;
      section += guide.rules.map((r, i) => `${i + 1}. ${r}`).join('\n');

      if (guide.role_camera_mapping) {
        section += '\n\nCamera-to-Role Mapping:';
        for (const [role, cams] of Object.entries(guide.role_camera_mapping)) {
          section += `\n- ${role}: ${cams}`;
        }
      }

      if (guide.shot_sequence_patterns && guide.shot_sequence_patterns.length > 0) {
        section += '\n\nRecommended Shot Sequences:';
        for (const pattern of guide.shot_sequence_patterns) {
          section += `\n- ${pattern}`;
        }
      }

      sections.push(section);
    }

    return sections.length > 0 ? '\n\n' + sections.join('\n\n') : '';
  }

  /**
   * Returns the ground-truth dialogue lines extracted from the Fountain source,
   * keyed by scene_id. Available after parse() completes.
   */
  getExpectedDialogues(): Map<string, { speaker: string; text: string }[]> {
    return this.expectedDialoguesCache;
  }

  /**
   * Loads the asset manifest to provide snap point context to the LLM.
   */
  private async getAssetContext(): Promise<string> {
    if (this.assetManifest) return this.assetManifest;
    
    try {
      const manifestPath = path.join(process.cwd(), 'blender', 'props_library.manifest.json');
      const data = JSON.parse(await fs.readFile(manifestPath, 'utf-8'));
      
      let standingSetIds: string[] = [];
      try {
        const catalogPath = path.join(process.cwd(), 'blender', 'standing_sets_catalog.json');
        const catalogData = JSON.parse(await fs.readFile(catalogPath, 'utf-8'));
        if (catalogData.sets) {
          standingSetIds = Object.keys(catalogData.sets);
        }
      } catch (catalogErr) {
        console.warn('⚠️ Could not load standing sets catalog for filtering:', catalogErr);
      }

      const assetContext: any = {};
      for (const [id, asset] of Object.entries(data.assets) as any) {
        if (standingSetIds.includes(id)) {
          continue;
        }
        const snapNames = Object.keys(asset.snap_points || {});
        if (snapNames.length > 0) {
          assetContext[id] = snapNames;
        }
      }
      this.assetManifest = JSON.stringify(assetContext);
      return this.assetManifest;
    } catch (e) {
      console.warn('⚠️ Could not load asset manifest for context:', e);
      return '';
    }
  }

  private matchLocationToSetId(locationId: string, locationPrompt?: string): string | null {
    const combined = `${locationId} ${locationPrompt || ''}`.toLowerCase();
    
    if (combined.includes('courtroom') || combined.includes('court room') || combined.includes('court ')) {
      return 'courtroom_main';
    }
    if (combined.includes('convenience store') || combined.includes('grocery') || combined.includes('neon mart') || combined.includes('supermarket') || combined.includes('grocery store')) {
      return 'convenience_store';
    }
    if (combined.includes('diner')) {
      return 'diner';
    }
    if (combined.includes('coffee shop') || combined.includes('cafe') || combined.includes('coffeehouse') || combined.includes('starbucks')) {
      return 'coffee_shop';
    }
    if (combined.includes('store') || combined.includes('mart') || combined.includes('shop')) {
      return 'convenience_store';
    }
    if (combined.includes('warehouse')) {
      return 'warehouse';
    }
    if (combined.includes('break room') || combined.includes('breakroom')) {
      return 'office_break_room';
    }
    if (combined.includes('executive office')) {
      return 'executive_office';
    }
    if (combined.includes('reception')) {
      return 'office_reception';
    }
    if (combined.includes('office')) {
      return 'office_open_floor';
    }
    if (combined.includes('living room') || combined.includes('livingroom')) {
      return 'house_living_room';
    }
    if (combined.includes('kitchen')) {
      return 'house_kitchen';
    }
    if (combined.includes('bedroom')) {
      return 'house_bedroom';
    }
    if (combined.includes('bathroom') || combined.includes('washroom') || combined.includes('restroom')) {
      return 'house_bathroom';
    }
    if (combined.includes('hallway') || combined.includes('foyer') || combined.includes('corridor')) {
      return 'house_hallway_foyer';
    }
    if (combined.includes('dining room') || combined.includes('diningroom')) {
      return 'house_dining_room';
    }
    if (combined.includes('elevator lobby')) {
      return 'elevator_lobby';
    }
    if (combined.includes('elevator')) {
      return 'elevator';
    }
    if (combined.includes('parking garage') || combined.includes('parking lot')) {
      return 'parking_garage';
    }
    if (combined.includes('bar') || combined.includes('tavern') || combined.includes('pub')) {
      return 'tavern';
    }
    if (combined.includes('subway') || combined.includes('train')) {
      return 'subway_car';
    }
    if (combined.includes('airplane') || combined.includes('plane') || combined.includes('aircraft')) {
      return 'airplane_cabin';
    }
    if (combined.includes('jail') || combined.includes('prison') || combined.includes('cell')) {
      return 'prison_cell';
    }
    if (combined.includes('front porch') || combined.includes('driveway')) {
      return 'front_porch_driveway';
    }
    if (combined.includes('briefing room')) {
      return 'briefing_room';
    }
    if (combined.includes('locker room')) {
      return 'locker_room';
    }
    if (combined.includes('morgue')) {
      return 'police_morgue';
    }
    if (combined.includes('judges chambers') || combined.includes('chambers')) {
      return 'judges_chambers';
    }
    
    // Hospital matching
    const words = combined.split(/[^a-z0-9]+/);
    if (combined.includes('hospital') || words.includes('er') || combined.includes('clinical') || combined.includes('nursing') || combined.includes('operating room')) {
      if (combined.includes('waiting')) return 'hospital_er_waiting';
      if (combined.includes('nurses') || combined.includes('nurse')) return 'hospital_nurses_station';
      if (combined.includes('operating') || combined.includes('surgery') || combined.includes(' or ')) return 'hospital_or';
      if (combined.includes('double')) return 'hospital_double_room';
      return 'hospital_patient_room';
    }

    // Police matching
    if (combined.includes('police') || combined.includes('interrogation') || combined.includes('station') || combined.includes('holding cell') || combined.includes('booking')) {
      if (combined.includes('interrogation')) return 'police_interrogation_room';
      if (combined.includes('captain') || combined.includes('office')) return 'police_captain_office';
      if (combined.includes('holding') || combined.includes('cell')) return 'police_holding_cell';
      if (combined.includes('bullpen')) return 'police_bullpen';
      if (combined.includes('waiting')) return 'police_waiting_room';
      if (combined.includes('viewing')) return 'police_viewing_room';
    }
    
    return null;
  }

  private async resolveStandingSetForLocation(locationId: string, locationPrompt?: string): Promise<string | null> {
    const normKey = this.normalizeKey(locationId);
    if (normKey && this.standingSetCatalog && this.standingSetCatalog.isLoaded()) {
      const directMatch = this.standingSetCatalog.getAllSets().find(s => 
        this.normalizeKey(s.set_id) === normKey || s.set_id.toLowerCase() === locationId.toLowerCase()
      );
      if (directMatch) {
        return directMatch.set_id;
      }
    }

    const kwMatch = this.matchLocationToSetId(locationId, locationPrompt);
    if (kwMatch) {
      return kwMatch;
    }

    if (!this.standingSetCatalog || !this.standingSetCatalog.isLoaded()) {
      return null;
    }

    const catalogSummary = this.standingSetCatalog.getSummary();
    const systemInstruction = `You are a film location matcher. Match the given scene location to the best standing set ID from this catalog:
${catalogSummary}
Return a JSON object with: { "standing_set_id": "<set_id_or_none>" }`;

    const prompt = `Location ID: ${locationId}\nLocation Prompt: ${locationPrompt || 'None'}`;
    
    try {
      const schema = z.object({ standing_set_id: z.string() });
      const result = await this.provider.generateObject(
        prompt,
        schema,
        systemInstruction
      ) as any;
      if (result && result.standing_set_id !== 'none' && this.standingSetCatalog.getSet(result.standing_set_id)) {
        return result.standing_set_id;
      }
    } catch (err) {
      console.warn(`⚠️ LLM location matching failed for '${locationId}':`, err);
    }
    return null;
  }

  private formatActionZonesForPrompt(locationToSetMap: Map<string, string>, batchLocationIds: string[]): string {
    if (batchLocationIds.length === 0 || !this.standingSetCatalog || !this.standingSetCatalog.isLoaded()) return '';

    let section = `\n\n### CRITICAL: AVAILABLE ACTION ZONES FOR LOCATIONS\n`;
    section += `When staging characters in 'relational_blocking.beats[].actors[].zone', you MUST use ONLY the exact zone names defined below for each location. Do NOT guess, abbreviate, or invent zone names. Do NOT use coordinates ('position_xyz').\n`;

    let hasAnyZones = false;
    for (const rawLocId of batchLocationIds) {
      const normKey = this.normalizeKey(rawLocId);
      const setId = locationToSetMap.get(normKey);
      if (!setId) continue;

      const setEntry = this.standingSetCatalog.getSet(setId);
      if (!setEntry) continue;

      hasAnyZones = true;
      const isPreposed = (setEntry as any).set_type === 'preposed';
      if (isPreposed) {
        section += `\nFor screenplay location '${rawLocId}' (pre-posed set '${setId}'):\n`;
        section += `This is a pre-posed set. Instead of action zones, you MUST use the exact pre-posed position names in the 'zone' field:\n`;
        const preposed = (setEntry as any).preposed_actors || {};
        for (const [slot, data] of Object.entries(preposed) as any) {
          const positions = Object.keys(data.positions || {}).map(p => `'${p}'`).join(', ');
          section += `- Slot ${slot} (${data.role_hint || ''}) positions: ${positions}\n`;
        }
      } else {
        section += `\nFor screenplay location '${rawLocId}' (standing set '${setId}'):\n`;
        for (const zone of (setEntry.action_zones || [])) {
          section += `- '${zone.name}' (Tags: ${zone.archetype_tags.join(', ')})\n`;
        }
      }
    }
    return hasAnyZones ? section : '';
  }

  private sanitizeRelationalBlocking(sequence: any): void {
    if (!sequence?.scenes) return;
    for (const scene of sequence.scenes) {
      if (scene.relational_blocking?.beats) {
        for (const beat of scene.relational_blocking.beats) {
          if (beat.actors) {
            for (const actor of beat.actors) {
              delete actor.position_xyz;
            }
          }
        }
      }
      if (scene.relational_blocking?.shots) {
        for (const shot of scene.relational_blocking.shots) {
          if (shot.beat && shot.actors) {
            delete shot.actors;
          }
        }
      }
      if (scene.shots) {
        for (const shot of scene.shots) {
          if (!shot.lens_mm) {
            const defaults = resolveOpticalDefaults(shot.shot_type, shot.dramatic_role);
            shot.lens_mm = defaults.focal_length_mm;
          }
        }
      }
    }
  }

  /**
   * Parses screenplay markdown into a validated MovieSequence object.
   * @param markdown The raw screenplay markdown content (Fountain format).
   * @param metadata Optional metadata containing Character DNA and Location Bibles.
   * @returns A promise that resolves to the validated MovieSequence.
   */
  async parse(markdown: string, metadata?: ProjectMetadata): Promise<MovieSequence> {
    // Load catalog and pre-match locations to sets
    await this.standingSetCatalog.load();
    this.locationToSetMap.clear();
    if (metadata?.locations) {
      for (const loc of metadata.locations) {
        const setId = await this.resolveStandingSetForLocation(loc.id, loc.location_prompt);
        if (setId) {
          const normKey = this.normalizeKey(loc.id);
          this.locationToSetMap.set(normKey, setId);
          console.log(`🏛  Pre-matched location '${loc.id}' (normalized: '${normKey}') to standing set '${setId}'`);
        }
      }
    }

    const fountainOutput = this.fountain.parse(markdown, true);
    const tokens = fountainOutput.tokens;
    const movieTitle = fountainOutput.title || "Untitled Movie";

    const sceneTokens = this.groupTokensByScene(tokens);
    const batches = this.createBatches(sceneTokens, this.batchSize);

    console.log(`📦 Splitting script into ${batches.length} batches (${sceneTokens.length} scenes total)...`);

    const assetContext = await this.getAssetContext();
    let allScenes: any[] = [];

    for (let i = 0; i < batches.length; i++) {
      const batch = batches[i];
      console.log(`  🎬 Processing batch ${i + 1}/${batches.length}...`);

      try {
        const batchResult = await this.processBatchWithRetry(batch, metadata, movieTitle, assetContext, i, batches.length);

        if (batchResult && batchResult.scenes && Array.isArray(batchResult.scenes)) {
          allScenes = allScenes.concat(batchResult.scenes);
        }
      } catch (error) {
        // If the batch hit MAX_TOKENS, apply progressive splitting
        if (error instanceof Error && error.name === 'MaxTokensError') {
          if (batch.length > 1) {
            // Level 1: Split multi-scene batch into individual scenes
            console.log(`  📐 Batch ${i + 1} exceeded output token limit (${batch.length} scenes). Splitting into individual scenes...`);
            for (let j = 0; j < batch.length; j++) {
              const singleSceneBatch = [batch[j]];
              console.log(`    🎬 Processing scene ${j + 1}/${batch.length} from split batch...`);
              try {
                const subResult = await this.rateLimiter.executeWithRateLimit(async () => {
                  return await this.parseBatch(singleSceneBatch, metadata, movieTitle, assetContext);
                });
                if (subResult.scenes && Array.isArray(subResult.scenes)) {
                  allScenes = allScenes.concat(subResult.scenes);
                }
              } catch (sceneError) {
                // Level 2: Single scene still overflows — split at dialogue boundaries
                if (sceneError instanceof Error && sceneError.name === 'MaxTokensError') {
                  const mergedScene = await this.processOversizedScene(batch[j], metadata, movieTitle, assetContext);
                  if (mergedScene) allScenes.push(mergedScene);
                } else if (this.isTransientError(sceneError)) {
                  console.warn(`  ⚠️ Transient error for scene ${j + 1} of split batch ${i + 1}, skipping: ${sceneError instanceof Error ? sceneError.message : String(sceneError)}`);
                } else {
                  throw sceneError;
                }
              }
            }
          } else {
            // Single scene batch that overflows — split at dialogue boundaries
            const mergedScene = await this.processOversizedScene(batch[0], metadata, movieTitle, assetContext);
            if (mergedScene) allScenes.push(mergedScene);
          }
        } else {
          throw error;
        }
      }
    }

    // Map parsed shots to full MovieShotSchema format
    for (const scene of allScenes) {
      if (scene.shots && Array.isArray(scene.shots)) {
        scene.shots = scene.shots.map((parsed: any) => {
          if (parsed.camera && typeof parsed.camera === 'object' && 'focal_length_mm' in parsed.camera) {
            return parsed;
          }

          const lens = parsed.lens_mm || 50;
          const shotType = parsed.shot_type || 'MS';
          const angle = parsed.angle || 'frontal';
          const height = parsed.height || 'eye_level';

          return {
            shot_id: parsed.shot_id,
            visual_details: parsed.visual_details || '',
            camera: {
              shot_type: shotType,
              focal_length_mm: lens,
              aperture: 'f/2.8',
              camera_movement: 'Static',
              angle: `${height === 'eye_level' ? '' : height + ' '}${angle}`.trim() || 'frontal',
              yaw_angle_degrees: 0
            },
            blocking_anchor: parsed.subject || 'room.center',
            relational_blocking: parsed.relational_blocking,
            dialogue: parsed.dialogue,
            target_duration_seconds: parsed.target_duration_seconds || 3.0
          };
        });
      }
    }

    // Sync dialogue fields between scene.shots and scene.relational_blocking.shots to ensure absolute consistency
    this.syncDialogues({ scenes: allScenes });

    const aggregatedSequence: MovieSequence = {
      movie_id: crypto.randomUUID(),
      metadata: {
        title: movieTitle,
        global_style: metadata?.global_style || "Cinematic"
      },
      characters: metadata?.characters || [],
      locations: metadata?.locations || [],
      props: metadata?.props || [],
      scenes: allScenes
    };

    let totalDialogue = 0;
    for (const s of allScenes) {
      if (s.shots && Array.isArray(s.shots)) {
        for (const sh of s.shots) {
          if (sh.dialogue) totalDialogue++;
        }
      }
    }
    console.log(`✨ Aggregation complete (${totalDialogue} dialogue lines parsed). Validating structural integrity...`);

    // Deduplicate scene_ids across batches to prevent Map key collisions
    // and Blender output directory overwrites
    this.deduplicateSceneIds(allScenes);

    // Programmatically normalize IDs before validation to fix format mismatches
    this.normalizeIds(aggregatedSequence);

    let finalSequence: MovieSequence;
    const validationResult = MovieSequenceSchema.safeParse(aggregatedSequence);
    if (!validationResult.success) {
      console.log(`⚠️ Validation failed, running LLM refinement pass...`);

      // Identify which scene indices have errors from Zod error paths
      const errorSceneIndices = new Set<number>();
      for (const issue of validationResult.error.issues) {
        // Zod paths look like ["scenes", 5, "relational_blocking", "actors", 0]
        if (issue.path[0] === 'scenes' && typeof issue.path[1] === 'number') {
          errorSceneIndices.add(issue.path[1]);
        }
      }

      if (errorSceneIndices.size > 0 && errorSceneIndices.size < allScenes.length) {
        // Refine only the scenes with errors (scene-scoped refinement)
        console.log(`  🔧 Refining ${errorSceneIndices.size}/${allScenes.length} scenes with validation errors...`);
        for (const sceneIdx of errorSceneIndices) {
          const sceneErrors = validationResult.error.issues
            .filter(i => i.path[0] === 'scenes' && i.path[1] === sceneIdx)
            .map(i => i.message)
            .join('; ');

          console.log(`    🔧 Refining scene ${sceneIdx + 1} (${allScenes[sceneIdx].scene_id}): ${sceneErrors.substring(0, 80)}...`);

          // Build a mini-sequence with just this scene for the refinement call
          const miniSequence = { ...aggregatedSequence, scenes: [allScenes[sceneIdx]] };
          try {
            const refined = await this.refineSequence(miniSequence, metadata, sceneErrors, assetContext);
            if (refined.scenes && refined.scenes.length > 0) {
              allScenes[sceneIdx] = refined.scenes[0];
            }
          } catch (refineError) {
            console.warn(`    ⚠️ Refinement failed for scene ${sceneIdx + 1}, keeping original: ${refineError instanceof Error ? refineError.message : String(refineError)}`);
          }
        }

        // Re-validate with fixed scenes
        aggregatedSequence.scenes = allScenes;
        const revalidation = MovieSequenceSchema.safeParse(aggregatedSequence);
        if (revalidation.success) {
          finalSequence = revalidation.data as MovieSequence;
        } else {
          console.warn(`  ⚠️ ${revalidation.error.issues.length} validation issue(s) remain after scene-scoped refinement. Proceeding with best-effort parse.`);
          // Force-parse: strip invalid scenes and keep valid ones
          finalSequence = aggregatedSequence as MovieSequence;
        }
      } else {
        // All scenes have errors or none identified — fallback to full refinement
        try {
          finalSequence = await this.refineSequence(aggregatedSequence, metadata, validationResult.error.message, assetContext);
        } catch (refineError) {
          if (refineError instanceof Error && refineError.name === 'MaxTokensError') {
            console.warn(`  ⚠️ Full refinement exceeded token limit. Proceeding with best-effort parse.`);
            finalSequence = aggregatedSequence as MovieSequence;
          } else {
            throw refineError;
          }
        }
      }
    } else {
      finalSequence = validationResult.data as MovieSequence;
    }

    // Populate the expected dialogues cache by matching Fountain token groups
    // to LLM scenes. For repeated locations (e.g., INT. THE COURTROOM - DAY ×5),
    // FIFO ordering breaks. Instead, match by dialogue content overlap.
    this.expectedDialoguesCache.clear();

    // Group Fountain token arrays by normalized heading
    const sceneHeadingMap = new Map<string, { tokens: any[]; dialogues: { speaker: string; text: string }[]; used: boolean }[]>();
    for (const tokens of sceneTokens) {
      const heading = tokens.find((t: any) => t.type === 'scene_heading');
      if (heading) {
        const key = this.normalizeKey(heading.text);
        const existing = sceneHeadingMap.get(key) || [];
        existing.push({
          tokens,
          dialogues: this.extractScreenplayDialogues(tokens, finalSequence.characters),
          used: false,
        });
        sceneHeadingMap.set(key, existing);
      }
    }

    // For each LLM scene, find the best-matching Fountain token group
    for (const scene of finalSequence.scenes) {
      const sceneKey = this.normalizeKey(scene.location_id);
      const candidates = sceneHeadingMap.get(sceneKey);
      if (!candidates || candidates.length === 0) continue;

      // Extract dialogue texts from the LLM scene's shots
      const llmDialogues = (scene.shots || [])
        .filter((s: any) => s.dialogue?.text)
        .map((s: any) => ({
          speaker: (s.dialogue.speaker_id || '').trim().toUpperCase(),
          text: s.dialogue.text.trim(),
        }));

      const unused = candidates.filter(c => !c.used);
      if (unused.length === 0) continue;

      if (unused.length === 1 || llmDialogues.length === 0) {
        // Only one candidate or no dialogue to compare — use first available
        const pick = unused[0];
        pick.used = true;
        this.expectedDialoguesCache.set(scene.scene_id, pick.dialogues);
        continue;
      }

      // Score each candidate by dialogue content overlap
      let bestIdx = 0;
      let bestScore = -1;
      const normalizeText = (t: string) => t.toLowerCase().replace(/[^a-z0-9]/g, '');

      for (let i = 0; i < unused.length; i++) {
        const candidateTexts = unused[i].dialogues.map(d => normalizeText(d.text));
        let score = 0;
        for (const ld of llmDialogues) {
          const normLLM = normalizeText(ld.text);
          if (candidateTexts.some(ct => ct.includes(normLLM) || normLLM.includes(ct))) {
            score++;
          }
        }
        if (score > bestScore) {
          bestScore = score;
          bestIdx = i;
        }
      }

      unused[bestIdx].used = true;
      this.expectedDialoguesCache.set(scene.scene_id, unused[bestIdx].dialogues);
    }

    // Programmatically deduplicate sequence
    finalSequence = this.deduplicateSequence(finalSequence);

    // Sanitize hallucinated file paths from LLM before returning
    for (const scene of finalSequence.scenes) {
      for (const shot of scene.shots) {
        delete shot.raw_video_path;
        delete shot.base_frame_path;
        delete shot.video_prompt;
      }
    }

    return finalSequence;
  }

  /**
   * Parses a single batch of scenes.
   */
  private async parseBatch(batch: any[][], metadata: ProjectMetadata | undefined, movieTitle: string, assetContext: string): Promise<any> {
    const locationIds: string[] = [];
    for (const scene of batch) {
      const heading = scene.find((t: any) => t.type === 'scene_heading');
      if (heading) {
        const normKey = this.normalizeKey(heading.text);
        let setId = this.locationToSetMap.get(normKey);
        if (!setId) {
          setId = await this.resolveStandingSetForLocation(heading.text) || undefined;
          if (setId) {
            this.locationToSetMap.set(normKey, setId);
            console.log(`🏛  Pre-matched on-the-fly location '${heading.text}' to standing set '${setId}'`);
          }
        }
        locationIds.push(heading.text);
      }
    }
    const actionZonesContext = this.formatActionZonesForPrompt(this.locationToSetMap, locationIds);

    const systemInstruction = `You are a professional cinematic director and script supervisor. 
Your task is to transform a batch of scenes from a Fountain screenplay into a structured relational scene description JSON.

CORE RESPONSIBILITIES:
1. **Exhaustive Breakdown:** You MUST account for EVERY single line of dialogue and EVERY action. Create at least one distinct shot for every line of dialogue. DO NOT skip, summarize, or combine dialogue lines. Each unique dialogue line from the screenplay must be spoken exactly once. Do NOT repeat or duplicate the exact same dialogue block/line across multiple shots. If multiple shots (such as alternate angles, reaction shots, or insert shots) occur during a dialogue beat, only ONE shot (where the speaker starts talking or is primarily visible speaking) must contain the "dialogue" object. For all other shots covering the same moment or reaction, omit the "dialogue" field entirely (do not include it).
2. **Relational Staging:** Do NOT use X/Y/Z coordinates. Use a relational schema where entities are positioned relative to each other using "anchors".
3. **Anchor Reference Grammar:** Use '<entity_id>.<snap_name>' for anchors. 
   - Reserved: 'room.center', 'room.wall_N/S/E/W', 'room.corner_NE/NW/SE/SW', 'room.ceiling_center'.
4. **Asset Manifest:** Use the provided manifest below for valid asset IDs and their available snap points. 
   - SEATING: A 'seated' actor MUST reference a chair (seated_on: "chair_id"). A 'seated_at_table' actor requires both 'seated_on' (chair) and 'table' IDs. CRITICAL: Do NOT use the 'anchor' field for seated postures.
   - TABLE SCENES: Use 'square_table' for 1-4 characters. Use 'dining_table' ONLY for 5 or more characters. If two characters sit at a table, they MUST sit across from each other (e.g., one at 'seat_N1', one at 'seat_S1'; or 'seat_E' and 'seat_W').
   - CHAIR ANCHORING: Chairs MUST be anchored to a specific seat snap of a table (e.g. "table_1.seat_S1"). NEVER anchor a chair to "table_1.center" or "table_1.surface" as this will place the chair inside the table.
   - UNIQUE ANCHORS: Every entity (furniture, actor, prop) MUST have a unique anchor. Two entities CANNOT share the same snap point (e.g., you cannot have two chairs at 'table_1.seat_S1').
   - Facing: Actors seated on chairs will automatically face the same direction as the chair. Use 'face: "other_actor_id"' ONLY if they are turning their head.
   - HAND PROPS: Props (like envelopes, weapons, tools, glasses) MUST default to resting on a surface (e.g., 'table_1.surface') unless the script EXPLICITLY states a character is currently holding them. Do NOT default to having characters hold props.
   - PROP PLACEMENT EXPLICITNESS: You MUST make prop placements highly explicit. If a prop belongs to a specific character, include the character's name in the prop 'id' (e.g., 'water_glass_mark') so it is placed in front of them. If a prop is shared or unowned, include 'center' in the prop 'id' (e.g., 'center_cake_plate', 'centerpiece_candle') to place it in the middle of the table or location, unless the script explicitly states a different exact position.
5. **Cinematographic Shots:** Cameras are described by director intent:
   - shot_type: ECU, CU, MCU, MS, MWS, WS, EWS, OTS, POV, INSERT.
   - framing: eyes, face, head_and_shoulders, chest_up, waist_up, full_body.
   - angle: frontal, 3q_frontal_left/right, profile_left/right, back.
   - height: low, eye_level, high, overhead.
   - subject: The entity ID the camera tracks.
6. **Cinematic Rules:** EVERY scene MUST begin with an establishing shot (e.g., WS, EWS, or 2-shot) to establish the location geography and characters in place. Do NOT start a scene on a CU or MCU. For subsequent shots, USE A WIDE VARIETY OF CAMERA ANGLES AND FRAMINGS. Do not just alternate between two MCU shots. Mix in OTS, CU, MS, and varying angles to create visual interest.
   - SPEAKER VISIBILITY: When a shot contains dialogue, the camera's 'subject' MUST be the SPEAKING character so the AI video model can generate character dialogue audio. Do NOT attach a dialogue object to a prop, object, or listener-focused shot. If an insert shot coincides with dialogue, create a speaker-focused shot for the dialogue and a separate silent insert shot for the prop.
   - EYELINES & GAZE: The 'visual_details' for EACH shot MUST explicitly state where the characters are looking. Default to characters looking at each other during a conversation or when seated at a table together, unless the script specifies they are looking elsewhere.
   - BODY MOVEMENT & POSTURE: When describing movements like "leaning forward" or "leaning back" in 'visual_details', you MUST explicitly state the character's base posture to avoid ambiguity. For example, use "leans forward while remaining seated" instead of just "leans forward". Never leave the base posture ambiguous during a movement.
   - EMOTIONAL & FACIAL CONTINUITY: You MUST ensure absolute continuity of emotional states and facial expressions (e.g., crying, tearing up, extreme anger, red-rimmed eyes, laughter) across shots in the same scene. DO NOT introduce a highly specific, transient emotional state or physical reaction (e.g., crying, tears, red-rimmed eyes) in a single shot unless that state is explicitly detailed in the original screenplay text or is logically sustained across adjacent shots. Character faces should default to their clean, neutral visual DNA unless explicitly transitioning.
   - ACTION/NON-DIALOGUE SHOTS: For action/non-dialogue shots showing a character interacting with a station, furniture, or object (like getting coffee at a beverage machine, opening a door, paying at a counter, etc.), the shot MUST make it clear where the character is standing in the location and what the character is doing. You MUST NOT use tight close-ups (CU/ECU) of the face for these shots. Instead, prefer Medium Shots (MS), Medium Wide Shots (MWS), or Wide Shots (WS) (with profile, back, or behind angles if they are interacting with furniture/stations) and write 'visual_details' describing the character's body, hands, and their interaction with the environment/station/furniture. Additionally, in the beat's relational blocking, ensure their 'face' target is set to the station, furniture, or zone they are interacting with (e.g., 'coffee_station_zone' or 'table_coffee') rather than the other character, so that the character is correctly oriented to face the station during the action.
7. **Scene Bible:** Define loc_tag, wall_anchors, and cast list for consistency.
   - wall_anchors uses spatial regions relative to the master camera: 'back' (deep background), 'left', 'right', and optionally 'front' (behind camera).
   - You MUST define all 3 required keys: 'back', 'left', and 'right'. Each must list at least one landmark. 'front' is optional.
   - Think logically about the physical layout. For interiors, distribute doors, windows, counters, and decor practically. For exteriors, describe terrain, structures, or horizon features visible from each direction.
   - Example (restaurant interior): back: ["large_panoramic_windows", "city_skyline_view"], left: ["mahogany_bar", "back_bar_mirror"], right: ["velvet_curtain_alcove", "framed_paintings"], front: ["entrance_archway", "maitre_d_stand"].
8. **Beats (Character Movement Between Locations):** When characters move to different locations within a scene (e.g., entering a store, walking to a counter, paying at a register, leaving), declare each distinct spatial configuration as a "beat" in 'relational_blocking.beats[]'.
   - Each beat has: 'beat_id' (e.g. "beat_01_enter"), 'description', and 'actors[]' (with 'id', 'zone' matching an action zone from the set catalog, 'posture', and 'face' indicating who/what they face).
   - Each shot MUST reference its beat via the 'beat' field: { "shot_id": "shot_03", "beat": "beat_02_at_counter", ... }.
   - CRITICAL: If any shot references a 'beat', you MUST define that beat in the global 'relational_blocking.beats[]' array. Do NOT leave the 'beats' array undefined or empty if shots reference beats.
   - CRITICAL: Shots referencing a 'beat' MUST NOT contain a shot-specific 'actors' array. Actor positioning and postures must be configured strictly at the beat level in the global 'beats' array.
   - Multiple shots can share the same beat (same spatial configuration, different camera angles).
   - DO NOT declare beats for static scenes (where characters remain at the same position). Only declare beats when characters physically move to different zones.
   - The initial actor positions in 'relational_blocking.actors[]' define the starting state, which the first beat should match.
   - DO NOT include 'position_xyz' in beats actors. Character positions MUST be resolved dynamically from the action zones.
9. **Shot Decomposition for Editability (think like an editor):**
   - INSERT SHOTS WITH DIALOGUE (VOICEOVER / AUDIO GENERATION): Generative video models (like Veo) require the speaking character to be visible on-screen to generate lip-sync dialogue audio. If an insert or prop shot coincides with a line of dialogue, you MUST decompose it into two separate shots:
     (a) A **speaker dialogue shot** framing the speaking character on-screen (containing the "dialogue" object) so the AI video model generates the character's dialogue audio track.
     (b) A separate **silent insert shot** focusing on the prop or object (with "dialogue" omitted) so the editor can cut to the insert shot visually while using the speaker's dialogue audio for a voice-over effect.
   - CAMERA MOVEMENT DECOMPOSITION: When an action line or shot describes a camera movement that starts on one subject/region and ends on a different subject/region (e.g., "Pan from decanter to coat rack", "Dolly across the room from X to Y", "Crane up from street to rooftop"), you MUST decompose it into two or more shots:
     (a) A **start composition shot** framing the origin subject/region (static or with micro-movement).
     (b) An **end composition shot** framing the destination subject/region (static or with micro-movement).
     Both shots share the same 'beat'. The original movement description should inform the 'visual_details' of both — the start shot describes what we see first, the end shot describes what we arrive at. This gives the editor clean cut-in and cut-out points and gives the AI video model clear start and end frame guidance.
   - CHARACTER MOVEMENT TRANSITION SHOTS: When characters change positions between beats (e.g., standing at the counter → walking to the door, sitting down → getting up and crossing the room), you MUST add an intermediate **transition shot** showing the character in motion between the two positions. This shot should use a wider angle (MS, MWS, or WS) to show the character moving through the space. Set 'beat' to the origin beat_id and 'end_beat' to the destination beat_id so the 3D renderer produces both a start frame and end frame.
   - GEOGRAPHY ESTABLISHMENT: Before any shot that reveals a new region of the location not previously shown (e.g., the first time the camera looks at the far side of the room, or a character walks to a previously unseen area), you MUST include an establishing or orienting shot (WS or MWS) that places the upcoming action in spatial context. The audience needs to understand WHERE things are happening before seeing them in close-up.
   - GENERAL PRINCIPLE: Prefer more shots with simpler, clearer motion over fewer shots with complex compound motion. Each shot should ideally have ONE clear visual intention. Think of shots as building blocks the editor will assemble — it is always better to have more coverage than too little.
   - END_BEAT USAGE: For ANY shot where characters physically move between zones, or the camera tracks across significantly different regions, you MUST set the 'end_beat' field to the beat_id that represents the final character configuration. This tells the 3D renderer to produce both a start frame and end frame, giving the AI video model two reference images to interpolate between.
${this.cameraAngleFramework ? `\n${this.cameraAngleFramework}` : ''}${this.getStandingSetGuide(metadata)}${actionZonesContext}


ASSET MANIFEST (VALID SNAPS PER ASSET):
${assetContext}

COMMON PITFALLS:
- Never guess a snap name; only use those in the manifest.
- Ensure no circular dependencies in furniture anchors.
- Keep string fields concise.
- DO NOT generate 'position_xyz' in beats actors.

WORKED EXAMPLE (BEAT-DRIVEN BLOCKING):
Input Script: "SARAH sits at table_1. chair_N. MARK is at table_1. chair_S. SARAH stands up angrily and moves to the exit door."
Output JSON relational_blocking:
{
  "furniture": [
    { "id": "table_1", "asset": "square_table", "anchor": "room.center" },
    { "id": "chair_N", "asset": "dining_chair", "anchor": "table_1.seat_N1", "face": "table_1" },
    { "id": "chair_S", "asset": "dining_chair", "anchor": "table_1.seat_S1", "face": "table_1" }
  ],
  "actors": [
    { "id": "SARAH", "posture": "seated_at_table", "seated_on": "chair_N", "table": "table_1" },
    { "id": "MARK", "posture": "seated_at_table", "seated_on": "chair_S", "table": "table_1" }
  ],
  "beats": [
    {
      "beat_id": "beat_01_seated",
      "description": "Sarah and Mark seated at the table",
      "actors": [
        { "id": "SARAH", "zone": "chair_N", "posture": "seated_at_table", "face": "MARK" },
        { "id": "MARK", "zone": "chair_S", "posture": "seated_at_table", "face": "SARAH" }
      ]
    },
    {
      "beat_id": "beat_02_sarah_stands",
      "description": "Sarah stands up and walks to the exit door",
      "actors": [
        { "id": "SARAH", "zone": "door_exit_zone", "posture": "standing", "face": "MARK" },
        { "id": "MARK", "zone": "chair_S", "posture": "seated_at_table", "face": "SARAH" }
      ]
    }
  ],
  "shots": [
    {
      "shot_id": "shot_1",
      "beat": "beat_01_seated",
      "shot_type": "MCU",
      "subject": "SARAH",
      "framing": "head_and_shoulders",
      "angle": "frontal",
      "height": "eye_level",
      "lens_mm": 50
    },
    {
      "shot_id": "shot_2",
      "beat": "beat_02_sarah_stands",
      "shot_type": "WS",
      "subject": "SARAH",
      "framing": "full_body",
      "angle": "frontal",
      "height": "eye_level",
      "lens_mm": 24
    }
  ]
}


Input Script: "[Shot 1: Medium Close-up of SARAH. Frontal. Eye level. 50mm]"
Output JSON shot:
{
  "shot_id": "shot_1",
  "shot_type": "MCU",
  "subject": "SARAH",
  "framing": "head_and_shoulders",
  "angle": "frontal",
  "height": "eye_level",
  "lens_mm": 50
}`;

    const prompt = `Movie: ${movieTitle}
Process the following scenes into a JSON object. 
Use the relational schema to describe the staging for each scene and shot.

SCENES:
${JSON.stringify(batch, null, 2)}`;

    const ParsedShotSchema = z.object({
      shot_id: z.string(),
      shot_type: z.enum(['ECU', 'CU', 'MCU', 'MS', 'MWS', 'WS', 'EWS', 'OTS', 'POV', 'INSERT']),
      subject: z.string(),
      secondary_subject: z.string().nullable().optional(),
      framing: z.enum(['eyes', 'face', 'head_and_shoulders', 'chest_up', 'waist_up', 'full_body']),
      angle: z.enum(['frontal', '3q_frontal_left', '3q_frontal_right', 'profile_left', 'profile_right', '3q_back_left', '3q_back_right', 'back']),
      height: z.enum(['low', 'eye_level', 'high', 'overhead']),
      lens_mm: z.number().optional(),
      dramatic_role: z.string().optional(),
      power_status: z.string().optional(),
      spatial_tension: z.string().optional(),
      visual_details: z.string(),
      dialogue: z.object({
        speaker_id: z.string(),
        text: z.string(),
        emotion: z.string()
      }).optional(),
      target_duration_seconds: z.number()
    });

    const BatchSchema = z.object({
      scenes: z.array(z.object({
        scene_id: z.string(),
        location_id: z.string(),
        situational_setup: z.string(),
        scene_bible: SceneBibleSchema.optional(),
        relational_blocking: RelationalBlockingSchema.optional(),
        shots: z.array(ParsedShotSchema)
      }))
    });

    const generated = await this.provider.generateObject(
      prompt,
      BatchSchema,
      systemInstruction,
      { httpOptions: { timeout: 300000 } }
    );

    this.sanitizeRelationalBlocking(generated);
    return generated;
  }

  /**
   * Performs a final pass over the aggregated sequence to ensure consistency.
   */
  async refineSequence(sequence: MovieSequence, metadata: ProjectMetadata | undefined, feedback?: string, assetContext: string = '{}'): Promise<MovieSequence> {
    const locationIds: string[] = [];
    for (const scene of sequence.scenes) {
      const normKey = this.normalizeKey(scene.location_id);
      let setId = this.locationToSetMap.get(normKey);
      if (!setId) {
        setId = await this.resolveStandingSetForLocation(scene.location_id) || undefined;
        if (setId) {
          this.locationToSetMap.set(normKey, setId);
        }
      }
      locationIds.push(scene.location_id);
    }
    const actionZonesContext = this.formatActionZonesForPrompt(this.locationToSetMap, locationIds);

    const systemInstruction = `You are a film script supervisor. Your task is to review an aggregated MovieSequence JSON and ensure absolute consistency using the relational blocking schema.

1. **ID Consistency:** Match character_id and location_id EXACTLY.
2. **Relational Integrity:** Ensure EVERY scene has a valid 'relational_blocking' block.
   - Verify every seated actor has a chair.
   - Verify every hand prop is on a surface or held. CRITICAL: Props MUST default to resting on a surface unless the script explicitly states a character holds them.
3. **Manifest Compliance:** Use ONLY the snap points provided in the manifest.
4. **Cinematic Validation:** Ensure shots follow a logical sequence but feature a DIVERSE variety of shot types (WS, MCU, CU, OTS, MS). Do NOT fall into a repetitive pattern (e.g., MCU -> MCU -> MCU).
5. **No Dialogue Loss and No Duplication:** DO NOT delete or summarize any shots or dialogue. The number of shots and dialogue lines must be preserved EXACTLY. Each dialogue line from the script must map to exactly one shot. Do NOT repeat or duplicate the exact same dialogue block/line across multiple shots. Omit the "dialogue" field on any coverage, reaction, or insert shots that do not actively start/contain the unique dialogue line.
6. **Eyelines & Gaze:** Ensure the 'visual_details' for EACH shot explicitly states where the characters are looking.
7. **Emotional & Facial Continuity:** Ensure absolute continuity of emotional states and facial expressions (e.g., crying, tearing up, extreme anger, red-rimmed eyes, laughter) across shots. Do NOT introduce or drop highly specific emotional states (like crying or tearing up) in a single shot unless that state is sustained logically across adjacent shots or is explicitly requested by screenplay directions. Default characters to their clean, neutral baseline DNA.
8. **Beat Consistency:** If characters move locations or change spatial configurations (e.g. entering a store, moving to counter, paying at counter), verify they are grouped into distinct 'beats' inside 'relational_blocking.beats'. Verify that every shot in the scene references a valid 'beat_id' via the 'beat' field, and that all actors in the beat have defined zones and postures.
   - CRITICAL: If any shot references a 'beat', the global 'relational_blocking.beats[]' array MUST be defined and contain the corresponding beat definition.
   - CRITICAL: Shots referencing a 'beat' MUST NOT contain a shot-specific 'actors' array. Actor positioning and postures must be configured strictly at the beat level in the global 'beats' array.
9. **No Coordinates:** DO NOT include 'position_xyz' in beats actors. Character positions MUST be resolved dynamically from the action zones.
${this.cameraAngleFramework ? `\n${this.cameraAngleFramework}` : ''}${this.getStandingSetGuide(metadata)}${actionZonesContext}

ASSET MANIFEST:
${assetContext}

Metadata Reference:
${JSON.stringify(metadata || {}, null, 2)}`;

    let prompt = `Review and refine this MovieSequence JSON for consistency and correctness.
Preserve the exact shot count without adding extra shots, keep field values concise, and omit 'position_xyz' from beat actors because positions resolve dynamically from action zones.

JSON:
${JSON.stringify(sequence, null, 2)}`;

    if (feedback) {
      prompt += `\n\nCRITICAL FIX REQUIRED: Validation failed with: ${feedback}. Please fix the JSON while maintaining continuity.`;
    }

    const refined = await this.provider.generateObject(
      prompt,
      MovieSequenceSchema,
      systemInstruction,
      { httpOptions: { timeout: 300000 } }
    ) as MovieSequence;

    this.sanitizeRelationalBlocking(refined);
    this.syncDialogues(refined);
    return this.deduplicateSequence(refined);
  }

  /**
   * Groups Fountain tokens into individual scenes based on scene headings.
   */
  private groupTokensByScene(tokens: any[]): any[][] {
    const scenes: any[][] = [];
    let currentScene: any[] = [];

    for (const token of tokens) {
      if (token.type === 'scene_heading') {
        if (currentScene.length > 0) {
          scenes.push(currentScene);
        }
        currentScene = [token];
      } else if (currentScene.length > 0) {
        currentScene.push(token);
      }
    }

    if (currentScene.length > 0) {
      scenes.push(currentScene);
    }

    return scenes;
  }

  /**
   * Groups scenes into batches of a specified size.
   */
  private createBatches<T>(items: T[], batchSize: number): T[][] {
    const batches: T[][] = [];
    for (let i = 0; i < items.length; i += batchSize) {
      batches.push(items.slice(i, i + batchSize));
    }
    return batches;
  }
  /**
   * Processes a batch with retries for transient errors (timeouts, network issues).
   * MaxTokensError is NOT retried here — it's propagated for progressive splitting.
   * Returns null if all retries are exhausted (batch will be skipped).
   */
  private async processBatchWithRetry(
    batch: any[][],
    metadata: ProjectMetadata | undefined,
    movieTitle: string,
    assetContext: string,
    batchIndex: number,
    totalBatches: number
  ): Promise<any> {
    const MAX_TRANSIENT_RETRIES = 3;

    for (let attempt = 0; attempt <= MAX_TRANSIENT_RETRIES; attempt++) {
      try {
        if (attempt > 0) {
          // Exponential backoff with jitter: 5s, 10s, 20s + up to 2s random
          const delay = Math.min(5000 * Math.pow(2, attempt - 1), 30000)
            + Math.floor(Math.random() * 2000);
          console.log(`  🔄 Retrying batch ${batchIndex + 1}/${totalBatches} (attempt ${attempt + 1}/${MAX_TRANSIENT_RETRIES + 1}) after ${delay}ms...`);
          await new Promise(resolve => setTimeout(resolve, delay));
        }

        return await this.rateLimiter.executeWithRateLimit(async () => {
          return await this.parseBatch(batch, metadata, movieTitle, assetContext);
        });
      } catch (error) {
        // MaxTokensError is deterministic — propagate immediately for splitting
        if (error instanceof Error && error.name === 'MaxTokensError') {
          throw error;
        }

        if (this.isTransientError(error) && attempt < MAX_TRANSIENT_RETRIES) {
          console.warn(`  ⚠️ Transient error on batch ${batchIndex + 1}: ${error instanceof Error ? error.message : String(error)}`);
          continue;
        }

        // Final attempt failed or non-transient error
        if (this.isTransientError(error)) {
          console.warn(`  ❌ Batch ${batchIndex + 1}/${totalBatches} failed after ${MAX_TRANSIENT_RETRIES + 1} attempts, skipping: ${error instanceof Error ? error.message : String(error)}`);
          return null;
        }

        throw error;
      }
    }

    return null;
  }

  /**
   * Determines if an error is transient and safe to retry.
   * Covers HTTP timeouts, network resets, and API rate limits.
   */
  private isTransientError(error: unknown): boolean {
    if (!(error instanceof Error)) return false;

    const msg = error.message.toLowerCase();
    const name = error.name;

    // AbortError = HTTP request timeout
    if (name === 'AbortError') return true;

    // Network-level failures
    if (msg.includes('econnreset') || msg.includes('econnrefused')) return true;
    if (msg.includes('socket hang up') || msg.includes('network')) return true;
    if (msg.includes('timeout') || msg.includes('timed out')) return true;
    if (msg.includes('this operation was aborted')) return true;

    // API overload / rate limit (429, 503)
    if (msg.includes('429') || msg.includes('503')) return true;
    if (msg.includes('resource exhausted') || msg.includes('overloaded')) return true;

    return false;
  }

  /**
   * Handles a single scene whose output exceeds MAX_TOKENS by splitting
   * its Fountain tokens into halves at dialogue boundaries, processing
   * each half independently, and merging the results.
   */
  private async processOversizedScene(
    sceneTokens: any[],
    metadata: ProjectMetadata | undefined,
    movieTitle: string,
    assetContext: string
  ): Promise<any | null> {
    const halves = this.splitSceneTokens(sceneTokens);
    if (halves.length <= 1) {
      console.error(`  ❌ Cannot split scene further — scene has too few dialogue boundaries.`);
      return null;
    }

    const dialogueCounts = halves.map(h => h.filter((t: any) => t.type === 'dialogue').length);
    console.log(`  📐 Scene too large for single LLM call. Splitting into ${halves.length} chunks (${dialogueCounts.join(' + ')} dialogue lines)...`);

    const chunkScenes: any[] = [];
    for (let k = 0; k < halves.length; k++) {
      console.log(`    🎬 Processing chunk ${k + 1}/${halves.length}...`);
      const chunkResult = await this.rateLimiter.executeWithRateLimit(async () => {
        return await this.parseBatch([halves[k]], metadata, movieTitle, assetContext);
      });
      if (chunkResult.scenes && chunkResult.scenes.length > 0) {
        chunkScenes.push(chunkResult.scenes[0]);
      }
    }

    if (chunkScenes.length === 0) return null;

    // Merge: use the first chunk as the base, append shots from subsequent chunks
    const merged = chunkScenes[0];
    for (let k = 1; k < chunkScenes.length; k++) {
      const chunk = chunkScenes[k];

      // Re-number shot IDs from subsequent chunks to avoid collisions
      const existingShotCount = merged.shots.length;
      for (let s = 0; s < chunk.shots.length; s++) {
        chunk.shots[s].shot_id = `${merged.scene_id}_split_${existingShotCount + s + 1}`;
      }
      merged.shots = merged.shots.concat(chunk.shots);

      // Merge relational_blocking shots if present
      if (chunk.relational_blocking?.shots && merged.relational_blocking) {
        const existingRBCount = merged.relational_blocking.shots.length;
        for (let s = 0; s < chunk.relational_blocking.shots.length; s++) {
          chunk.relational_blocking.shots[s].shot_id = `${merged.scene_id}_split_${existingRBCount + s + 1}`;
        }
        merged.relational_blocking.shots = merged.relational_blocking.shots.concat(chunk.relational_blocking.shots);

        // Merge actors that appear only in later chunks
        if (chunk.relational_blocking.actors) {
          const existingActorIds = new Set(merged.relational_blocking.actors.map((a: any) => a.id));
          for (const actor of chunk.relational_blocking.actors) {
            if (!existingActorIds.has(actor.id)) {
              merged.relational_blocking.actors.push(actor);
            }
          }
        }
      }
    }

    console.log(`  ✅ Merged ${chunkScenes.length} chunks into scene "${merged.scene_id}" (${merged.shots.length} total shots)`);
    return merged;
  }

  /**
   * Splits a single scene's Fountain tokens into two halves at a dialogue boundary.
   * The scene heading is included in both halves for LLM context.
   * Splits at the midpoint of character+dialogue pairs to balance the output.
   */
  private splitSceneTokens(tokens: any[]): any[][] {
    // Find all dialogue boundary indices (the 'character' token that starts a dialogue block)
    const dialogueBoundaries: number[] = [];
    for (let i = 0; i < tokens.length; i++) {
      if (tokens[i].type === 'character') {
        dialogueBoundaries.push(i);
      }
    }

    if (dialogueBoundaries.length < 2) {
      // Can't split a scene with 0–1 dialogue lines
      return [tokens];
    }

    // Split at the midpoint of dialogue boundaries
    const midIdx = Math.floor(dialogueBoundaries.length / 2);
    const splitAt = dialogueBoundaries[midIdx];

    // Both halves get the scene heading (token[0]) for context
    const sceneHeading = tokens[0].type === 'scene_heading' ? [tokens[0]] : [];
    const firstContentStart = sceneHeading.length;

    const firstHalf = [...sceneHeading, ...tokens.slice(firstContentStart, splitAt)];
    const secondHalf = [...sceneHeading, ...tokens.slice(splitAt)];

    return [firstHalf, secondHalf];
  }

  /**
   * Reduces a string to a canonical key for fuzzy matching.
   * "EXT. A SENTRY TOWER - NIGHT" → "ext sentry tower"
   * "ext_sentry_tower" → "ext sentry tower"
   * "SANTIAGO (V.O.)" → "santiago"
   */
  private normalizeKey(id: string): string {
    if (!id) return '';
    return id
      .toLowerCase()
      .replace(/\(.*?\)/g, '')                     // Remove parentheticals like (V.O.)
      .replace(/'s\b/g, '')                        // Remove possessives before punctuation strip
      .replace(/[-_./\\]/g, ' ')                    // Replace delimiters with spaces
      .replace(/\b(a|an|the|int|ext|in|at|of|on|off|by|to|for|from|and)\b/g, ' ') // Remove articles, prefixes, and prepositions
      .replace(/\b(day|night|dusk|dawn|evening|morning|continuous)\b/g, '') // Remove time-of-day
      .replace(/[^a-z0-9 ]/g, '')                   // Strip remaining punctuation
      .replace(/\s+/g, ' ')                          // Collapse whitespace
      .trim()
      // Collapse adjacent single-letter tokens into acronyms: "m p" → "mp"
      .replace(/\b([a-z]) ([a-z])\b/g, '$1$2')
      .replace(/\s+/g, ' ')
      .trim();
  }

  /**
   * Programmatically normalizes location_id and character IDs across all scenes
   * to match the canonical IDs from metadata. Fixes format mismatches between
   * LLM-generated IDs (e.g., "ext_sentry_tower") and metadata IDs
   * (e.g., "EXT. A SENTRY TOWER - NIGHT").
   */
  private normalizeIds(sequence: any): void {
    if (!sequence.locations || !sequence.characters || !sequence.scenes) return;

    // Build location fuzzy-match index: normalized key → actual metadata ID
    const locationIndex = new Map<string, string>();
    for (const loc of sequence.locations) {
      locationIndex.set(this.normalizeKey(loc.id), loc.id);
    }

    // Build character fuzzy-match index: normalized key → actual metadata ID
    const characterIndex = new Map<string, string>();
    for (const char of sequence.characters) {
      characterIndex.set(this.normalizeKey(char.id), char.id);
    }

    const locationIdSet = new Set(sequence.locations.map((l: any) => l.id));
    const characterIdSet = new Set(sequence.characters.map((c: any) => c.id.toUpperCase()));

    // Build non-character blacklist
    const nonCharacterIds = new Set<string>();
    for (const loc of sequence.locations || []) {
      nonCharacterIds.add(this.normalizeKey(loc.id));
    }
    for (const prop of sequence.props || []) {
      nonCharacterIds.add(this.normalizeKey(prop.id));
    }
    for (const scene of sequence.scenes || []) {
      if (scene.relational_blocking) {
        for (const item of scene.relational_blocking.furniture || []) {
          nonCharacterIds.add(this.normalizeKey(item.id));
        }
        for (const item of scene.relational_blocking.hand_props || []) {
          nonCharacterIds.add(this.normalizeKey(item.id));
        }
        for (const item of scene.relational_blocking.wall_decor || []) {
          nonCharacterIds.add(this.normalizeKey(item.id));
        }
        for (const item of scene.relational_blocking.lighting || []) {
          nonCharacterIds.add(this.normalizeKey(item.id));
        }
      }
    }
    const staticBlacklist = [
      'stairs', 'court layout', 'courtroom layout', 'ops log', 'operations log',
      'podium', 'gavel', 'bench', 'desk', 'chair', 'room', 'wall', 'ceiling',
      'floor', 'door', 'window', 'table', 'pew', 'railing', 'gate', 'counsel table',
      'witness box', 'witness stand', 'jury box', 'chambers door', 'public entry door',
      'document', 'paper', 'notebook', 'notes', 'gavel strike', 'hammer', 'bench top',
      'witness desk', 'bar', 'stairs lead', 'monolithic concrete', 'concrete structure',
      'city streets', 'bronze doors', 'steps', 'doors', 'facade', 'pedestrians', 'pedestrian',
      'building'
    ];
    for (const item of staticBlacklist) {
      nonCharacterIds.add(this.normalizeKey(item));
      for (const token of item.split(' ')) {
        nonCharacterIds.add(token);
      }
    }

    const isNonCharacter = (normKey: string): boolean => {
      if (nonCharacterIds.has(normKey)) return true;
      const tokens = normKey.split(/\s+/).filter(Boolean);
      for (const t of tokens) {
        if (nonCharacterIds.has(t)) return true;
        if (t.endsWith('s') && nonCharacterIds.has(t.slice(0, -1))) return true;
      }
      return false;
    };

    // Token-level match that also handles fused possessives (e.g., "santiagos" matches "santiago")
    const tokenMatches = (queryToken: string, metaToken: string): boolean => {
      if (queryToken === metaToken) return true;
      // Strip trailing 's' from query (fused possessive: "santiagos" → "santiago")
      if (queryToken.endsWith('s') && queryToken.slice(0, -1) === metaToken) return true;
      // Strip trailing 's' from meta (reverse)
      if (metaToken.endsWith('s') && metaToken.slice(0, -1) === queryToken) return true;
      return false;
    };

    // Fallback: find a location whose normalized key matches via token subset
    const fuzzyMatchLocation = (queryKey: string): string | undefined => {
      const queryTokens = queryKey.split(' ').filter(t => t.length > 0);
      if (queryTokens.length === 0) return undefined;

      let bestMatch: string | undefined;
      let bestScore = -Infinity;
      // Track partial matches separately for fallback
      let bestPartialMatch: string | undefined;
      let bestPartialScore = -Infinity;

      for (const [metaKey, metaId] of locationIndex) {
        const metaTokens = metaKey.split(' ');

        const overlap = queryTokens.filter(qt => metaTokens.some(mt => tokenMatches(qt, mt))).length;
        if (overlap === 0) continue;

        // Forward: all query tokens appear in meta (query ⊆ meta)
        const forwardMatch = queryTokens.every(qt => metaTokens.some(mt => tokenMatches(qt, mt)));
        // Reverse: all meta tokens appear in query (meta ⊆ query)
        const reverseMatch = metaTokens.every(mt => queryTokens.some(qt => tokenMatches(qt, mt)));

        const totalTokens = queryTokens.length + metaTokens.length;

        if (forwardMatch || reverseMatch) {
          // Full subset match — highest confidence
          const score = (overlap * 2 / totalTokens) + (forwardMatch ? 0.01 : 0);
          if (score > bestScore) {
            bestScore = score;
            bestMatch = metaId;
          }
        } else {
          // Partial overlap — only accept if ≥50% of the shorter side's tokens match
          const shorterLen = Math.min(queryTokens.length, metaTokens.length);
          const overlapRatio = overlap / shorterLen;
          if (overlapRatio >= 0.5) {
            const score = overlap * 2 / totalTokens; // no bonus — lower priority than full subset
            if (score > bestPartialScore) {
              bestPartialScore = score;
              bestPartialMatch = metaId;
            }
          }
        }
      }
      // Prefer full subset matches; fall back to partial overlap
      return bestMatch ?? bestPartialMatch;
    };

    // Fallback for character matching (handles SANTIAGO_VO → SANTIAGO, MP_ESCORT → M.P.)
    const fuzzyMatchCharacter = (queryKey: string): string | undefined => {
      const queryTokens = queryKey.split(' ').filter(t => t.length > 0);
      if (queryTokens.length === 0) return undefined;

      let bestMatch: string | undefined;
      let bestScore = -Infinity;

      for (const [metaKey, metaId] of characterIndex) {
        const metaTokens = metaKey.split(' ');

        const forwardMatch = queryTokens.every(qt => metaTokens.some(mt => tokenMatches(qt, mt)));
        const reverseMatch = metaTokens.every(mt => queryTokens.some(qt => tokenMatches(qt, mt)));

        if (forwardMatch || reverseMatch) {
          const overlap = queryTokens.filter(qt => metaTokens.some(mt => tokenMatches(qt, mt))).length;
          const totalTokens = queryTokens.length + metaTokens.length;
          const score = (overlap * 2 / totalTokens) + (forwardMatch ? 0.01 : 0);

          if (score > bestScore) {
            bestScore = score;
            bestMatch = metaId;
          }
        }
      }
      return bestMatch;
    };

    let locationFixes = 0;
    let characterFixes = 0;

    for (const scene of sequence.scenes) {
      // Normalize location_id
      if (scene.location_id && !locationIdSet.has(scene.location_id)) {
        const key = this.normalizeKey(scene.location_id);
        // Try exact key match first, then fuzzy substring match
        const match = locationIndex.get(key) ?? fuzzyMatchLocation(key);
        if (match) {
          scene.location_id = match;
          locationFixes++;
        }
      }

      // Normalize dialogue speaker_ids
      for (const shot of scene.shots || []) {
        if (shot.dialogue?.speaker_id) {
          const speakerUpper = shot.dialogue.speaker_id.toUpperCase();
          if (!characterIdSet.has(speakerUpper)) {
            const key = this.normalizeKey(shot.dialogue.speaker_id);
            const match = characterIndex.get(key) ?? fuzzyMatchCharacter(key);
            if (match) {
              shot.dialogue.speaker_id = match;
              characterFixes++;
            }
          }
        }
      }

      // Normalize relational_blocking actor IDs
      if (scene.relational_blocking?.actors) {
        for (const actor of scene.relational_blocking.actors) {
          const actorUpper = actor.id.toUpperCase();
          if (!characterIdSet.has(actorUpper)) {
            const key = this.normalizeKey(actor.id);
            const match = characterIndex.get(key) ?? fuzzyMatchCharacter(key);
            if (match) {
              actor.id = match;
              characterFixes++;
            }
          }
        }
      }

      // Normalize relational_blocking.shots subjects, secondary_subjects, and dialogues
      if (scene.relational_blocking?.shots) {
        for (const shot of scene.relational_blocking.shots) {
          if (shot.subject) {
            const subjectUpper = shot.subject.toUpperCase();
            if (!characterIdSet.has(subjectUpper)) {
              const key = this.normalizeKey(shot.subject);
              const match = characterIndex.get(key) ?? fuzzyMatchCharacter(key);
              if (match) {
                shot.subject = match;
                characterFixes++;
              }
            }
          }
          if (shot.secondary_subject) {
            const secUpper = shot.secondary_subject.toUpperCase();
            if (!characterIdSet.has(secUpper)) {
              const key = this.normalizeKey(shot.secondary_subject);
              const match = characterIndex.get(key) ?? fuzzyMatchCharacter(key);
              if (match) {
                shot.secondary_subject = match;
                characterFixes++;
              }
            }
          }
          if (shot.dialogue?.speaker_id) {
            const speakerUpper = shot.dialogue.speaker_id.toUpperCase();
            if (!characterIdSet.has(speakerUpper)) {
              const key = this.normalizeKey(shot.dialogue.speaker_id);
              const match = characterIndex.get(key) ?? fuzzyMatchCharacter(key);
              if (match) {
                shot.dialogue.speaker_id = match;
                characterFixes++;
              }
            }
          }
          if (shot.actors && Array.isArray(shot.actors)) {
            for (const actor of shot.actors) {
              if (actor.id) {
                const actorUpper = actor.id.toUpperCase();
                if (!characterIdSet.has(actorUpper)) {
                  const key = this.normalizeKey(actor.id);
                  const match = characterIndex.get(key) ?? fuzzyMatchCharacter(key);
                  if (match) {
                    actor.id = match;
                    characterFixes++;
                  }
                }
              }
            }
          }
        }
      }

      // Ensure all shot subjects are declared as actors in relational_blocking (except object-centric shots)
      if (scene.relational_blocking?.shots) {
        const actorIds = new Set(scene.relational_blocking.actors.map((a: any) => a.id.toUpperCase()));
        const NON_ACTOR_SUBJECT_TYPES = new Set(['INSERT', 'WS', 'EWS', 'POV']);
        for (const shot of scene.relational_blocking.shots) {
          if (shot.subject && !NON_ACTOR_SUBJECT_TYPES.has(shot.shot_type)) {
            const subjectUpper = shot.subject.toUpperCase();
            if (!actorIds.has(subjectUpper)) {
              const normSubject = this.normalizeKey(shot.subject);
              if (!isNonCharacter(normSubject)) {
                console.log(`  ➕ Relational Blocking: Dynamically registering missing actor "${shot.subject}" in relational blocking actors for scene "${scene.scene_id}"`);
                scene.relational_blocking.actors.push({
                  id: shot.subject,
                  posture: 'standing'
                });
                actorIds.add(subjectUpper);
              }
            }
          }
        }
      }
    }

    // Collect all unresolved locations and characters actually used in the scenes
    const usedLocationIds = new Set<string>();
    const usedCharacterIds = new Set<string>();

    for (const scene of sequence.scenes) {
      if (scene.location_id) {
        usedLocationIds.add(scene.location_id);
      }
      for (const shot of scene.shots || []) {
        if (shot.dialogue?.speaker_id) {
          usedCharacterIds.add(shot.dialogue.speaker_id);
        }
      }
      if (scene.relational_blocking?.actors) {
        for (const actor of scene.relational_blocking.actors) {
          usedCharacterIds.add(actor.id);
        }
      }
      if (scene.relational_blocking?.shots) {
        const NON_ACTOR_SUBJECT_TYPES = new Set(['INSERT', 'WS', 'EWS', 'POV']);
        for (const shot of scene.relational_blocking.shots) {
          if (shot.subject && !NON_ACTOR_SUBJECT_TYPES.has(shot.shot_type)) {
            usedCharacterIds.add(shot.subject);
          }
          if (shot.secondary_subject && !NON_ACTOR_SUBJECT_TYPES.has(shot.shot_type)) {
            usedCharacterIds.add(shot.secondary_subject);
          }
          if (shot.dialogue?.speaker_id) {
            usedCharacterIds.add(shot.dialogue.speaker_id);
          }
        }
      }
    }

    let dynamicallyRegisteredLocations = 0;
    let dynamicallyRegisteredCharacters = 0;

    // Register missing locations
    for (const locId of usedLocationIds) {
      if (!locationIdSet.has(locId)) {
        console.log(`  ➕ ID Normalization: Dynamically registering missing location ID "${locId}"`);
        sequence.locations.push({
          id: locId,
          location_prompt: `${locId.replace(/[-_./\\]/g, ' ').toUpperCase()}, a cinematic location.`
        });
        locationIdSet.add(locId);
        dynamicallyRegisteredLocations++;
      }
    }

    // Register missing characters
    for (const charId of usedCharacterIds) {
      const charIdUpper = charId.toUpperCase();
      if (!characterIdSet.has(charIdUpper)) {
        const normChar = this.normalizeKey(charId);
        if (isNonCharacter(normChar)) {
          continue;
        }
        console.log(`  ➕ ID Normalization: Dynamically registering missing character ID "${charId}"`);
        sequence.characters.push({
          id: charId,
          dna_prompt: `${charId.replace(/[-_./\\]/g, ' ').toUpperCase()}, a character in the scene.`,
          voice_ref_wav: `${charId.toLowerCase().replace(/[^a-z0-9]/g, '_')}.wav`
        });
        characterIdSet.add(charIdUpper);
        dynamicallyRegisteredCharacters++;
      }
    }

    if (locationFixes > 0 || characterFixes > 0 || dynamicallyRegisteredLocations > 0 || dynamicallyRegisteredCharacters > 0) {
      console.log(`  🔗 ID Normalization: Fixed ${locationFixes} location IDs, ${characterFixes} character IDs, dynamically registered ${dynamicallyRegisteredLocations} location(s), ${dynamicallyRegisteredCharacters} character(s).`);
    }
  }

  /**
   * Extracts expected speaker and dialogue lines from Fountain tokens in chronological order.
   * Fuzzy matches and normalizes speaker IDs using metadata character IDs.
   */
  private extractScreenplayDialogues(tokens: any[], characters?: any[]): { speaker: string; text: string }[] {
    const dialogues: { speaker: string; text: string }[] = [];
    let currentSpeaker = '';
    
    // Build character fuzzy-match index if characters list is available
    const characterIndex = new Map<string, string>();
    const characterIdSet = new Set<string>();
    if (characters) {
      for (const char of characters) {
        characterIndex.set(this.normalizeKey(char.id), char.id);
        characterIdSet.add(char.id.toUpperCase());
      }
    }

    const tokenMatches = (queryToken: string, metaToken: string): boolean => {
      if (queryToken === metaToken) return true;
      if (queryToken.endsWith('s') && queryToken.slice(0, -1) === metaToken) return true;
      if (metaToken.endsWith('s') && metaToken.slice(0, -1) === queryToken) return true;
      return false;
    };

    const fuzzyMatchCharacter = (queryKey: string): string | undefined => {
      const queryTokens = queryKey.split(' ').filter(t => t.length > 0);
      if (queryTokens.length === 0) return undefined;

      let bestMatch: string | undefined;
      let bestScore = -Infinity;

      for (const [metaKey, metaId] of characterIndex) {
        const metaTokens = metaKey.split(' ');

        const forwardMatch = queryTokens.every(qt => metaTokens.some(mt => tokenMatches(qt, mt)));
        const reverseMatch = metaTokens.every(mt => queryTokens.some(qt => tokenMatches(qt, mt)));

        if (forwardMatch || reverseMatch) {
          const overlap = queryTokens.filter(qt => metaTokens.some(mt => tokenMatches(qt, mt))).length;
          const totalTokens = queryTokens.length + metaTokens.length;
          const score = (overlap * 2 / totalTokens) + (forwardMatch ? 0.01 : 0);

          if (score > bestScore) {
            bestScore = score;
            bestMatch = metaId;
          }
        }
      }
      return bestMatch;
    };
    
    for (const token of tokens) {
      if (token.type === 'character') {
        let speaker = token.text.replace(/\s*\(.*\)\s*$/, '').trim().toUpperCase();
        if (characters && !characterIdSet.has(speaker)) {
          const key = this.normalizeKey(speaker);
          const match = characterIndex.get(key) ?? fuzzyMatchCharacter(key);
          if (match) {
            speaker = match.toUpperCase();
          }
        }
        currentSpeaker = speaker;
      } else if (token.type === 'dialogue') {
        dialogues.push({
          speaker: currentSpeaker,
          text: token.text.trim()
        });
      }
    }
    return dialogues;
  }

  // normalizeComparisonText and isDialogueMatch are imported from '../utils/dialogue-utils'

  /**
   * Ensures every scene has a unique scene_id after batch aggregation.
   * LLM batches independently generate generic IDs (scene_1, scene_2, scene_3),
   * so multiple batches can produce the same ID for different screenplay scenes.
   * Duplicates are renamed with a letter suffix (scene_3_b, scene_3_c, ...).
   */
  private deduplicateSceneIds(scenes: any[]): void {
    const seen = new Map<string, number>();
    let renames = 0;

    for (const scene of scenes) {
      const id = scene.scene_id;
      const count = seen.get(id) || 0;
      seen.set(id, count + 1);

      if (count > 0) {
        const suffix = String.fromCharCode(97 + count); // 'b', 'c', 'd', ...
        const newId = `${id}_${suffix}`;
        scene.scene_id = newId;
        renames++;
      }
    }

    if (renames > 0) {
      console.log(`  🔗 Scene ID Deduplication: Renamed ${renames} duplicate scene_id(s).`);
    }
  }

  /**
   * Programmatically identifies and removes duplicate dialogues across shots.
   */
  private deduplicateSequence(sequence: MovieSequence): MovieSequence {
    const clonedSequence = JSON.parse(JSON.stringify(sequence)) as MovieSequence;
    
    for (const scene of clonedSequence.scenes) {
      const expected = this.expectedDialoguesCache.get(scene.scene_id) || [];
      const spokenShots: { speaker: string; text: string; normText: string }[] = [];
      const matchedExpectedIndices = new Set<number>();
      let expectedIdx = 0;
      const deletedDialogueShotIds = new Set<string>();
      
      for (const shot of scene.shots) {
        if (!shot.dialogue) continue;
        
        const shotSpeaker = shot.dialogue.speaker_id.trim().toUpperCase();
        const shotText = shot.dialogue.text.trim();
        const normShotText = normalizeComparisonText(shotText);
        
        if (!shotText) {
          delete shot.dialogue;
          deletedDialogueShotIds.add(shot.shot_id);
          continue;
        }
        
        let isDuplicate = false;
        let matchedIdx = -1;
        
        if (expected.length > 0) {
          const windowSize = 5;
          for (let w = 0; w < windowSize; w++) {
            const idx = expectedIdx + w;
            if (idx >= expected.length) break;
            
            const exp = expected[idx];
            if (isDialogueMatch(exp, shotSpeaker, shotText)) {
              matchedIdx = idx;
              break;
            }
          }
          
          if (matchedIdx !== -1) {
            if (matchedExpectedIndices.has(matchedIdx)) {
              isDuplicate = true;
            } else {
              matchedExpectedIndices.add(matchedIdx);
              expectedIdx = Math.max(expectedIdx, matchedIdx);
            }
          } else {
            for (let idx = 0; idx < expected.length; idx++) {
              const exp = expected[idx];
              if (isDialogueMatch(exp, shotSpeaker, shotText)) {
                if (matchedExpectedIndices.has(idx)) {
                  isDuplicate = true;
                }
                break;
              }
            }
          }
        }
        
        if (!isDuplicate) {
          for (const spoken of spokenShots) {
            if (spoken.speaker === shotSpeaker) {
              const normA = spoken.normText;
              // normalizeComparisonText imported from dialogue-utils
              const normB = normShotText;
              
              if (normA === normB) {
                isDuplicate = true;
                break;
              }
              
              if (normA.length > 5 && normB.length > 5) {
                if (normA.includes(normB) || normB.includes(normA)) {
                  isDuplicate = true;
                  break;
                }
              }
            }
          }
        }
        
        if (isDuplicate) {
          console.log(`✂️ Programmatic Deduplicator: Removing duplicate dialogue in scene ${scene.scene_id}, shot ${shot.shot_id}: "${shotSpeaker}: ${shotText}"`);
          delete shot.dialogue;
          deletedDialogueShotIds.add(shot.shot_id);
        } else {
          spokenShots.push({
            speaker: shotSpeaker,
            text: shotText,
            normText: normShotText
          });
        }
      }
      
      if (scene.relational_blocking && Array.isArray(scene.relational_blocking.shots)) {
        for (const rbShot of scene.relational_blocking.shots) {
          if (deletedDialogueShotIds.has(rbShot.shot_id) && rbShot.dialogue) {
            console.log(`✂️ Programmatic Deduplicator: Cleaning up corresponding dialogue in relational_blocking.shots for shot ${rbShot.shot_id}`);
            delete rbShot.dialogue;
          }
        }
      }
    }
    
    return clonedSequence;
  }

  /**
   * Syncs dialogue fields between scene.shots and scene.relational_blocking.shots
   * to ensure absolute consistency.
   */
  private syncDialogues(sequence: any): void {
    if (!sequence.scenes) return;
    for (const scene of sequence.scenes) {
      if (scene.relational_blocking?.shots && scene.shots) {
        const rbShotsMap = new Map<string, any>();
        for (const rbShot of scene.relational_blocking.shots) {
          if (rbShot.shot_id && rbShot.dialogue) {
            rbShotsMap.set(rbShot.shot_id, rbShot.dialogue);
          }
        }
        const shotsMap = new Map<string, any>();
        for (const shot of scene.shots) {
          if (shot.shot_id && shot.dialogue) {
            shotsMap.set(shot.shot_id, shot.dialogue);
          }
        }

        for (const shot of scene.shots) {
          if (!shot.dialogue && rbShotsMap.has(shot.shot_id)) {
            shot.dialogue = rbShotsMap.get(shot.shot_id);
          }
        }
        for (const rbShot of scene.relational_blocking.shots) {
          if (!rbShot.dialogue && shotsMap.has(rbShot.shot_id)) {
            rbShot.dialogue = shotsMap.get(rbShot.shot_id);
          }
        }
      }
    }
  }
}
