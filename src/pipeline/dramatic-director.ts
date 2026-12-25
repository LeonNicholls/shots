import { LLMProvider } from '../types/providers';
import { MovieSequence, MovieScene } from '../schemas/movie-document';
import { DirectorSequence, DirectorScene, DirectorShot, DirectorCharacter, DirectorProp, normalizeDirectorAngle, SpielbergAnalysisSchema, SpielbergAnalysis } from '../schemas/director-sequence';
import { extractSubjectOrientation } from './coverage-requirements';
import { StandingSetCatalog, StandingSetEntry } from '../pipelines/blender3d/StandingSetCatalog';
import { RateLimiter } from '../utils/rate-limiter';
import { VideoType } from '../types/video-type';
import { z } from 'zod';
import fs from 'node:fs/promises';
import path from 'node:path';

/**
 * Structured standing set context extracted for the director's use.
 * Filters out low-level 3D/material data and surfaces only what a
 * human director would care about: space, zones, iconic shots, vocabulary.
 */
export interface StandingSetDirectorContext {
  set_id: string;
  summary: string;
  dimensions_m: [number, number, number];
  action_zones: Array<{
    name: string;
    archetype_tags: string[];
  }>;
  wall_features: Record<string, string>;
  iconic_shots: string[];
  cinematic_vocabulary: string[];
  lighting_style: string;
  set_type?: string;
  preposed_actors?: Record<string, any>;
}

/** Maximum shots per director LLM call before chunking. */
const MAX_SHOTS_PER_CHUNK = 25;

/**
 * Extracts the "Iconic shots:" and "CINEMATIC VOCABULARY:" sections
 * from a standing set's free-text description. These are the parts
 * a director would find useful; the rest is 3D geometry / material data.
 */
function extractDirectorSections(description: string): {
  iconicShots: string[];
  cinematicVocabulary: string[];
} {
  const iconicShots: string[] = [];
  const cinematicVocabulary: string[] = [];

  // Extract iconic shots (lines after "Iconic shots:" heading)
  const iconicMatch = description.match(/Iconic shots:\n([\s\S]*?)(?=\n\n[A-Z]|\n\nDISTINCT|$)/i);
  if (iconicMatch) {
    const lines = iconicMatch[1].split('\n');
    let current = '';
    for (const line of lines) {
      const trimmed = line.trim();
      if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
        if (current) iconicShots.push(current.trim());
        current = trimmed.replace(/^[-*]\s*/, '');
      } else if (trimmed && current) {
        current += ' ' + trimmed;
      }
    }
    if (current) iconicShots.push(current.trim());
  }

  // Extract cinematic vocabulary (lines after "CINEMATIC VOCABULARY:" heading)
  const vocabMatch = description.match(/CINEMATIC VOCABULARY:\n([\s\S]*?)(?=\n\n[A-Z]|\n\nDISTINCT|$)/i);
  if (vocabMatch) {
    const lines = vocabMatch[1].split('\n');
    for (const line of lines) {
      const trimmed = line.trim();
      if (trimmed.startsWith('* ') || trimmed.startsWith('- ')) {
        const entry = trimmed.replace(/^[-*]\s*/, '').trim();
        if (entry) cinematicVocabulary.push(entry);
      }
    }
  }

  return { iconicShots, cinematicVocabulary };
}

/**
 * Builds a StandingSetDirectorContext from a catalog entry,
 * extracting only director-relevant information.
 */
function buildDirectorContext(entry: StandingSetEntry): StandingSetDirectorContext {
  const { iconicShots, cinematicVocabulary } = extractDirectorSections(entry.description);

  return {
    set_id: entry.set_id,
    summary: entry.summary || entry.description || '',
    dimensions_m: entry.dimensions_m,
    action_zones: entry.action_zones || [],
    wall_features: entry.wall_features,
    iconic_shots: iconicShots,
    cinematic_vocabulary: cinematicVocabulary,
    lighting_style: entry.lighting_style,
    set_type: (entry as any).set_type,
    preposed_actors: (entry as any).preposed_actors,
  };
}

export { SpielbergAnalysisSchema, SpielbergAnalysis };

/**
 * AI-powered dramatic direction pass that evaluates and improves
 * the generated movie_sequence.json using directing best practices.
 *
 * Positioned as Phase 1.5 — after Script Parsing (Phase 1) generates
 * the structural sequence, and before Pre-Production (Phase 2) generates
 * visual assets. The director reshapes beats, adds reaction shots,
 * varies camera angles, and annotates dramatic intent.
 */
export class DramaticDirector {
  private rateLimiter: RateLimiter;

  constructor(
    private llmProvider: LLMProvider,
    private standingSetCatalog: StandingSetCatalog,
    private directingReference: string,
    private cameraAngleFramework: string = '',
    private videoType: VideoType = VideoType.MOVIE,
    private spielbergReference: string = '',
    private blockingConstraints: string = '',
    /** Pre-formatted COVERAGE REQUIREMENTS section (see coverage-requirements.ts); '' = none. */
    private coverageConstraints: string = '',
  ) {
    this.rateLimiter = new RateLimiter();
  }

  /**
   * Pre-pass: Spielberg Steps 1-3 Analysis (Emotional turn, Conventional compositions, Geography mapping).
   * Runs only for MOVIE mode when spielbergReference is available.
   */
  private async analyzeScene(
    scene: MovieScene,
    characters: MovieSequence['characters'],
    props: NonNullable<MovieSequence['props']>,
    setContext: StandingSetDirectorContext | null
  ): Promise<SpielbergAnalysis | null> {
    if (this.videoType !== VideoType.MOVIE || !this.spielbergReference) {
      return null;
    }

    console.log(`    🔍 [spielberg-analysis] Analyzing scene ${scene.scene_id} (Steps 1–3: emotional turn, conventional compositions, geography)...`);

    const systemInstruction = `You are Steven Spielberg preparing to direct a scene.
Your task is to analyze the scene and perform Steps 1, 2, and 3 of your scene construction process BEFORE any spatial blocking or camera movement is decided:

1. **Step 1 — Find the Scene's Emotional Turn**: Identify the single moment where the scene changes (the realization, power shift, reveal). Everything in staging exists to deliver that beat.
2. **Step 2 — List Your Compositions Conventionally**: Shot-list the scene conventionally (master, single A, single B, insert, reveal). These are your target destinations.
3. **Step 3 — Map the Geography**: Sketch the space (entrances, exits, key objects, windows/doorways/mirrors, target of the scene, character screen sides).

${this.spielbergReference}

${setContext ? `Available Action Zones for Geography:\n${(setContext.action_zones || []).map(z => `- ${z.name}`).join('\n')}` : ''}`;

    const userPrompt = `Analyze this scene for Steps 1–3 of the Spielberg process:

Scene ID: ${scene.scene_id}
Location ID: ${scene.location_id}
Situational Setup: ${scene.situational_setup}

Characters:
${JSON.stringify(characters.map(c => c.id), null, 2)}

Existing Shots/Dialogue:
${JSON.stringify(scene.shots.map(s => ({ shot_id: s.shot_id, dialogue: s.dialogue, visual_details: s.visual_details })), null, 2)}

Return a JSON object conforming strictly to the requested schema.`;

    try {
      const analysis = await this.rateLimiter.executeWithRateLimit(async () => {
        return await this.llmProvider.generateObject(
          userPrompt,
          SpielbergAnalysisSchema,
          systemInstruction,
          { httpOptions: { timeout: 120000 } }
        );
      });
      console.log(`    ✅ [spielberg-analysis] Emotional turn identified: beat '${analysis.emotional_turn.beat_id}' (${analysis.emotional_turn.description.substring(0, 60)}...)`);
      return analysis;
    } catch (error) {
      const errMsg = error instanceof Error ? error.message : String(error);
      console.warn(`    ⚠️ [spielberg-analysis] Analysis pre-pass failed: ${errMsg.substring(0, 150)}. Proceeding without pre-pass analysis.`);
      return null;
    }
  }

  /**
   * Runs the dramatic direction pass over an entire sequence (DirectorSequence or MovieSequence).
   * Processes scene-by-scene to manage LLM context window limits.
   */
  async direct<T extends DirectorSequence | MovieSequence>(sequence: T): Promise<T> {
    console.log(`🎬 Phase 1.5: Dramatic Direction — ${sequence.scenes.length} scene(s) to direct...`);

    const directedScenes: any[] = [];

    for (let i = 0; i < sequence.scenes.length; i++) {
      const scene = sequence.scenes[i];
      console.log(`  🎭 Directing scene ${i + 1}/${sequence.scenes.length} (${scene.scene_id})...`);

      const sceneBeatIds = new Set<string>([
        ...((scene as any).beats || []).map((b: any) => b.beat_id).filter(Boolean),
        ...(scene.relational_blocking?.beats || []).map((b: any) => b.beat_id).filter(Boolean),
        ...scene.shots.map((s: any) => s.beat).filter(Boolean),
      ]);

      let sceneCharacters = sequence.characters as any[];
      if (sequence.scenes.length > 1) {
        const knownCharSet = new Set(sceneCharacters.map(c => c.id));
        const activeCharIds = new Set<string>();
        for (const s of scene.shots) {
          if (s.dialogue?.speaker_id && knownCharSet.has(s.dialogue.speaker_id)) {
            activeCharIds.add(s.dialogue.speaker_id);
          }
          if ((s as any).subject && knownCharSet.has((s as any).subject)) {
            activeCharIds.add((s as any).subject);
          }
          if (s.blocking_anchor && knownCharSet.has(s.blocking_anchor)) {
            activeCharIds.add(s.blocking_anchor);
          }
        }
        for (const rbBeat of scene.relational_blocking?.beats || []) {
          for (const act of rbBeat.actors || []) {
            if (act.id && knownCharSet.has(act.id)) activeCharIds.add(act.id);
          }
        }
        if (this.blockingConstraints && sceneBeatIds.size > 0) {
          for (const block of this.blockingConstraints.split(/\n\n+/)) {
            const beatHeader = block.match(/^Beat\s+"([^"]+)":/);
            if (beatHeader && sceneBeatIds.has(beatHeader[1])) {
              for (const line of block.split('\n').slice(1)) {
                const actorMatch = line.match(/^\s*-\s*([A-Za-z0-9_]+):/);
                if (actorMatch && knownCharSet.has(actorMatch[1])) {
                  activeCharIds.add(actorMatch[1]);
                }
              }
            }
          }
        }
        const filtered = sceneCharacters.filter(c => activeCharIds.has(c.id));
        if (filtered.length > 0) {
          sceneCharacters = filtered;
        }
      }

      try {
        const directedScene = await this.directScene(
          scene,
          sceneCharacters as any,
          (sequence.props || []) as any,
          sequence.metadata.global_style,
          undefined,
          sequence.scenes.length,
          sceneBeatIds,
        );
        directedScenes.push(directedScene);

        // Log summary of changes
        const origShotCount = scene.shots.length;
        const newShotCount = directedScene.shots.length;
        const delta = newShotCount - origShotCount;
        const deltaStr = delta > 0 ? `+${delta}` : delta === 0 ? '±0' : `${delta}`;
        console.log(`    ✅ Directed: ${origShotCount} → ${newShotCount} shots (${deltaStr})`);
      } catch (error) {
        const errMsg = error instanceof Error ? error.message : String(error);
        console.warn(`    ⚠️ Director pass failed for ${scene.scene_id}: ${errMsg.substring(0, 200)}. Keeping original.`);
        directedScenes.push(scene);
      }
    }

    return {
      ...sequence,
      scenes: directedScenes,
    } as T;
  }

  /**
   * Directs a single scene by building context and sending to the LLM.
   * For scenes with many shots, splits into chunks.
   */
  private async directScene(
    scene: MovieScene,
    characters: MovieSequence['characters'],
    props: NonNullable<MovieSequence['props']>,
    globalStyle: string,
    chunkInfo?: { index: number; total: number; totalSceneShots: number },
    totalScenes?: number,
    sceneBeatIds?: Set<string>,
  ): Promise<MovieScene> {
    if (scene.shots.length > MAX_SHOTS_PER_CHUNK && !chunkInfo) {
      return this.directOversizedScene(scene, characters, props, globalStyle);
    }

    const setContext = this.getStandingSetContext(scene);
    const isShortIntercutScene = Boolean((totalScenes ?? 1) > 3 && scene.shots.length <= 3);

    // Run Spielberg Steps 1-3 Analysis Pre-Pass for MOVIE mode (if not chunked and not a short intercut micro-scene)
    let spielbergAnalysis: SpielbergAnalysis | null = null;
    if (this.videoType === VideoType.MOVIE && this.spielbergReference && !chunkInfo && !isShortIntercutScene) {
      spielbergAnalysis = await this.analyzeScene(scene, characters, props, setContext);
    }

    const systemInstruction = this.buildSystemInstruction(setContext, spielbergAnalysis);
    const userPrompt = this.buildUserPrompt(
      scene,
      characters,
      props,
      globalStyle,
      setContext,
      chunkInfo,
      spielbergAnalysis,
      totalScenes,
      sceneBeatIds,
    );

    const DirectedBeatActorSchema = z.object({
      id: z.string().describe('Character ID (e.g., "LEO", "SARAH")'),
      zone: z.string().describe('Action zone name from the standing set (e.g., "door_entry_zone", "clerk_at_counter_zone")'),
      posture: z.enum(['standing', 'seated', 'seated_at_table', 'leaning', 'lying', 'crouching']),
      face: z.string().optional().describe('What to face: another character ID, a zone name, or "camera"'),
    });

    const DirectedBeatSchema = z.object({
      beat_id: z.string(),
      description: z.string(),
      dramatic_function: z.string().optional(),
      audience_pov: z.string().optional(),
      actors: z.array(DirectedBeatActorSchema),
    });

    // Define the output schema — a single scene with director annotations
    const DirectedSceneSchema = z.object({
      scene_id: z.string(),
      location_id: z.string(),
      situational_setup: z.string(),
      relational_blocking: z.object({
        beats: z.array(DirectedBeatSchema),
      }).optional(),
      spielberg_analysis: SpielbergAnalysisSchema.optional().describe('Spielberg Steps 1-3 analysis results'),
      shots: z.array(z.object({
        shot_id: z.string(),
        beat: z.string().describe('The beat_id this shot belongs to — determines character positions'),
        end_beat: z.string().optional().describe('The beat_id this shot ends on, representing the final character configuration for movement'),
        visual_details: z.string(),
        camera: z.object({
          shot_type: z.string(),
          focal_length_mm: z.number().optional(),
          aperture: z.string().optional(),
          camera_movement: z.string(),
          angle: z.string().describe('Camera height and subject orientation, e.g. "eye_level frontal", "low profile_left", "high 3q_back_right"'),
          yaw_angle_degrees: z.number().optional(),
        }),
        subject: z.string().optional().describe('The primary subject of the shot: a character ID, prop ID, or "room.center" for wide establishing shots. Never use an action zone (*_zone) as subject.'),
        interacting_characters: z.array(z.string()).optional().describe('On concrete prop INSERT shots, character IDs whose hands, sleeves, or boots physically enter frame to touch/manipulate the prop. Omit for pure 0-human prop cutaways.'),
        blocking_anchor: z.string(),
        dialogue: z.object({
          speaker_id: z.string(),
          text: z.string(),
          emotion: z.string(),
          off_screen: z.boolean().optional(),
        }).optional(),
        target_duration_seconds: z.number(),
        director_priority: z.enum(['must', 'should', 'could']).optional(),
        dramatic_intent: z.string().optional(),
        dramatic_role: z.string().optional().describe('Dramatic role/intent (e.g. master, mcu_clean, confrontation)'),
        power_status: z.string().optional().describe('Dynamic power status of shot subject (e.g. dominant, submissive, cornered, neutral)'),
        spatial_tension: z.string().optional().describe('Relational spatial tension (e.g. confrontational, intimate, estranged, static)'),
        actor_motivation: z.string().optional().describe('What actor movement triggers this camera move (Spielberg Step 6)'),
        sustained_take: z.boolean().optional().describe('Whether this shot is protected from cutting (Spielberg Step 9)'),
      })),
    });

    const result = await this.rateLimiter.executeWithRateLimit(async () => {
      return await this.llmProvider.generateObject(
        userPrompt,
        DirectedSceneSchema,
        systemInstruction,
        { httpOptions: { timeout: 300000 } }
      );
    });

    // Merge the directed result back into the original scene structure,
    // preserving fields the director doesn't touch (scene_bible, standing_set_id, etc.)
    const merged = this.mergeDirectedScene(scene, result, spielbergAnalysis);

    if (isShortIntercutScene) {
      const maxIntercutShots = Math.max(4, scene.shots.length * 2 + 1);
      if (merged.shots.length > maxIntercutShots) {
        const kept: MovieScene['shots'] = [];
        for (let idx = 0; idx < merged.shots.length; idx++) {
          const s = merged.shots[idx];
          const isFirst = idx === 0;
          const hasDlg = Boolean(s.dialogue?.text);
          const isMust = s.director_priority === 'must';
          if (isFirst || hasDlg || isMust || kept.length < maxIntercutShots) {
            kept.push(s);
          }
        }
        merged.shots = kept.slice(0, Math.max(maxIntercutShots, merged.shots.filter(s => s.dialogue?.text).length + 1));
      }
    }

    return merged;
  }

  /**
   * Handles scenes with > MAX_SHOTS_PER_CHUNK shots by splitting at
   * dialogue boundaries into overlapping chunks.
   */
  private async directOversizedScene(
    scene: MovieScene,
    characters: MovieSequence['characters'],
    props: NonNullable<MovieSequence['props']>,
    globalStyle: string
  ): Promise<MovieScene> {
    const totalSceneShots = scene.shots.length;
    console.log(`    📐 Scene has ${totalSceneShots} shots — splitting into chunks...`);

    const chunks = this.splitShotsIntoChunks(scene.shots, MAX_SHOTS_PER_CHUNK);
    let allDirectedShots: MovieScene['shots'] = [];
    let updatedBlocking = scene.relational_blocking;

    for (let c = 0; c < chunks.length; c++) {
      console.log(`    📦 Chunk ${c + 1}/${chunks.length} (${chunks[c].length} shots)...`);

      // Build a mini-scene for this chunk
      const chunkScene: MovieScene = {
        ...scene,
        shots: chunks[c],
      };

      try {
        const chunkInfo = { index: c, total: chunks.length, totalSceneShots };
        const directed = await this.directScene(chunkScene, characters, props, globalStyle, chunkInfo);

        // Sanity Check (Fix 3): Cap chunk shot expansion at 2.5x to prevent LLM full-scene hallucination
        const maxAllowedShots = Math.ceil(chunks[c].length * 2.5);
        if (directed.shots.length > maxAllowedShots) {
          console.warn(`    ⚠️ [director-chunk] Chunk ${c + 1} inflated from ${chunks[c].length} to ${directed.shots.length} shots (exceeds cap of ${maxAllowedShots}). Falling back to input chunk shots.`);
          allDirectedShots.push(...chunks[c]);
        } else {
          allDirectedShots.push(...directed.shots);
        }

        // Take blocking updates from first chunk only (it has the full context)
        if (c === 0 && directed.relational_blocking) {
          updatedBlocking = directed.relational_blocking;
        }
      } catch (error) {
        console.warn(`    ⚠️ Chunk ${c + 1} direction failed, keeping original shots.`);
        allDirectedShots.push(...chunks[c]);
      }
    }

    // Post-Merge Deduplication (Fix 1): Remove duplicate dialogue & prune orphan trailing silent shots
    const seenDialogues = new Set<string>();
    const cleanedShots: MovieScene['shots'] = [];

    for (const shot of allDirectedShots) {
      if (shot.dialogue && shot.dialogue.text) {
        const normText = shot.dialogue.text.trim().toLowerCase();
        if (seenDialogues.has(normText)) {
          console.warn(`    ✂️ [chunk-dedup] Removing duplicate dialogue line from shot ${shot.shot_id}: "${shot.dialogue.text.substring(0, 40)}..."`);
          cleanedShots.push({ ...shot, dialogue: undefined });
        } else {
          seenDialogues.add(normText);
          cleanedShots.push(shot);
        }
      } else {
        cleanedShots.push(shot);
      }
    }

    // Prune excessive trailing silent shots if dialogue has ended and > 2 silent shots remain
    let lastDialogueIdx = -1;
    for (let i = cleanedShots.length - 1; i >= 0; i--) {
      if (cleanedShots[i].dialogue) {
        lastDialogueIdx = i;
        break;
      }
    }

    let finalShots = cleanedShots;
    if (lastDialogueIdx !== -1 && cleanedShots.length - 1 - lastDialogueIdx > 3) {
      const excess = cleanedShots.length - 1 - lastDialogueIdx - 2;
      console.log(`    ✂️ [chunk-dedup] Trimming ${excess} redundant trailing silent shots after dialogue end (keeping 2 reaction/resolution shots)`);
      finalShots = [
        ...cleanedShots.slice(0, lastDialogueIdx + 1),
        ...cleanedShots.slice(lastDialogueIdx + 1, lastDialogueIdx + 3)
      ];
    }

    // Re-index shot_ids cleanly
    finalShots = finalShots.map((s, idx) => ({
      ...s,
      shot_id: `shot_${String(idx + 1).padStart(3, '0')}`
    }));

    return {
      ...scene,
      relational_blocking: updatedBlocking,
      shots: finalShots,
    };
  }

  /**
   * Splits shots into chunks at dialogue boundaries to avoid breaking
   * in the middle of a dialogue exchange, merging tiny trailing chunks (< 5 shots)
   * into the preceding chunk.
   */
  private splitShotsIntoChunks(shots: MovieScene['shots'], maxSize: number): MovieScene['shots'][] {
    const chunks: MovieScene['shots'][] = [];
    let start = 0;

    while (start < shots.length) {
      // If the remaining shots fit within maxSize + 5 (preventing tiny 1-4 shot orphan chunks), take them all
      if (shots.length - start <= maxSize + 5) {
        chunks.push(shots.slice(start));
        break;
      }

      let end = Math.min(start + maxSize, shots.length);

      // Try to find a dialogue boundary near the end of the chunk
      if (end < shots.length) {
        for (let i = end - 1; i > start + Math.floor(maxSize / 2); i--) {
          // Split after a shot with dialogue (natural boundary)
          if (shots[i].dialogue) {
            end = i + 1;
            break;
          }
        }
      }

      chunks.push(shots.slice(start, end));
      start = end;
    }

    return chunks;
  }

  /**
   * Resolves standing set metadata for a scene from the catalog.
   */
  private getStandingSetContext(scene: MovieScene): StandingSetDirectorContext | null {
    // First check the scene's own standing_set_id (set during Phase 1)
    const setId = (scene as any)._standingSetId || (scene as any).standing_set_id;
    if (!setId) return null;

    const entry = this.standingSetCatalog.getSet(setId);
    if (!entry) return null;

    return buildDirectorContext(entry);
  }

  /**
   * Builds the LLM system instruction containing directing reference material.
   */
  private buildSystemInstruction(
    setContext: StandingSetDirectorContext | null,
    spielbergAnalysis?: SpielbergAnalysis | null
  ): string {
    const isMicroDrama = this.videoType === VideoType.MICRO_DRAMA;

    let instruction = `You are an experienced ${isMicroDrama ? 'micro-drama director specializing in hyper-compressed, vertical-first content' : 'film director reviewing a first-draft scene breakdown'}.
Your job is to apply professional directing craft to transform a mechanically correct but dramatically flat scene into one with clear dramatic intention, visual variety, and emotional power.

## YOUR DIRECTING REFERENCE

${this.directingReference}

## YOUR CORE DIRECTIVES

`;

    if (isMicroDrama) {
      instruction += `### 1. DRAMATIC BEAT MAPPING
Evaluate every beat in the scene against the 4-beat Micro-Drama structure:
- **The Hook**: Start *in media res*. Use an immediate, tight shot to capture high-stakes conflict.
- **The Escalation**: Rapid-fire dialogue. Keep the camera tight on faces to capture intense emotion.
- **The Twist/Slap**: The power dynamic abruptly shifts. Use an extreme close-up or an insert shot of a critical detail (e.g., a signed contract, a revealed luxury item).
- **The Cliffhanger**: The scene does not resolve. End on a sudden action (a raised hand, a gasp) and freeze the frame. Do NOT allow an aftermath.

Annotate each beat with its 'dramatic_function' and 'audience_pov'.

### 2. CAMERA VARIETY AND INTENT
Optimize all coverage for a 9:16 Vertical Aspect Ratio:
- Prioritize Medium Close-Ups (MCU) and Extreme Close-Ups (ECU) of facial expressions.
- Avoid Over-the-Shoulder (OTS) shots entirely in 9:16 vertical layouts. Clean close-ups (MCU, CU) are highly preferred as foreground shoulder occlusion is highly ambiguous, visually distracting, and claustrophobic in narrow vertical frames.
- Limit Wide or Full shots unless absolutely necessary to establish a high-society location or a public humiliation.
- When staging a two-shot, characters must be blocked to stand intimately or aggressively close to fit the vertical frame.
- Encourage rapid, repetitive A/B ping-ponging between alternating tight close-ups to build anxiety and highlight extreme power imbalances.
- **Action/Non-Dialogue Shots**: For action/non-dialogue shots where there is no dialogue (e.g., walking, getting coffee at a station, paying at a counter, etc.), the shot MUST make it clear where the character is standing in the location and what the character is doing. Even in micro-drama mode, do NOT use tight close-ups (CU/ECU) of the face for these shots. Instead, prefer Medium Shots (MS) or Medium Wide Shots (MWS) that show the character's body, hands, and their interaction with the environment/station/furniture, and write 'visual_details' describing these physical actions. Additionally, in the beat's relational blocking, ensure their 'face' target is set to the station, furniture, or zone they are interacting with (e.g., 'coffee_station_zone' or 'table_coffee') rather than the other character, so that the character is correctly oriented to face the station during the action.

### 3. REACTION AND COVERAGE SHOTS
After key dialogue moments, add listener-focused reaction shots (MCU or CU/ECU on the non-speaker) to capture intense, immediate reactions.
The truth in drama is often carried by the LISTENER, not the speaker.

### 4. INSERT SHOTS AT TURNING POINTS
At the scene's dramatic turn/twist, ensure there is an insert shot of a story-critical detail (e.g., a signed contract, a revealed luxury item, a phone screen).

### 5. SHOT PRIORITIZATION
Tag every shot as:
- **must**: Without this, the scene cannot cut or the story beat is lost (geography, key close-ups, critical insert, final reaction).
- **should**: Improves rhythm, emotion, or visual elegance (alternate angles, motivated dolly, tight reactions).
- **could**: Useful if time remains; never protect over must-have material (extra inserts, stylized cutaway, experimental angle).

### 6. DRAMATIC INTENT ANNOTATION
For every shot, write a 'dramatic_intent' that completes the sentence: "This shot exists because..."
Examples:
- "Withhold the speaker — stay on the listener to show Sarah's dawning realization"
- "The insert of the crumpled dollar bill externalizes Sarah's depleted state"
- "Pull back to wide shot to make Leo's isolation visible after Sarah exits"

### 7. ZONE-AWARE BEAT BLOCKING
For each beat, specify WHERE each active character is positioned using the standing set's action zones.
Each beat in 'relational_blocking.beats[]' MUST include an 'actors' array with:
- 'id': Character ID (e.g., "LEO")
- 'zone': An exact action zone name from the standing set (listed below)
- 'posture': standing, seated, seated_at_table, leaning, lying, or crouching
- 'face': Who/what the character faces (another character ID or zone name)

CRITICAL FOR BLOCKING:
- Emphasize "Forced Proximity" in character positions. If characters are in conflict or romantic tension, block them into shared, tight zones.
- Include physical micro-tropes if the text supports it (e.g., "blocking to corner the character," or "grabbing the wrist to prevent exit") to prevent characters from leaving the tight vertical frame and artificially spike tension.
- Use ONLY zone names from the standing set's Available Action Zones list.
- DO NOT invent zone names or use coordinates.

Every shot MUST reference a beat via the 'beat' field.
Multiple shots can share the same beat if the character positions don't change.
Create a new beat only when characters physically move to different zones.
If a shot involves character movement (e.g. walking, running, or moving between zones), it can also reference an ending beat via the 'end_beat' field, which defines the final position and posture of the characters at the end of the shot.

### 8. SHOT DECOMPOSITION FOR EDITABILITY
Think like an editor who needs building blocks to tell the story. It is always better to have more shots than too little coverage.
- **Camera Movement Decomposition**: When a shot describes a camera movement that starts on one subject/region and ends on a different subject/region (e.g., "pan from decanter to coat rack", "dolly across room from X to Y", "crane up from X revealing Y"), you MUST decompose it into two or more separate shots:
  (a) A **start composition shot** framing the origin subject/region (static or micro-movement).
  (b) An **end composition shot** framing the destination subject/region (static or micro-movement).
  Both shots share the same 'beat'. The original movement description informs the 'visual_details' of both — the start shot describes what we see first, the end shot describes what we arrive at. This gives the editor clean cut-in/cut-out points and gives the AI video model clear start and end frame guidance.
- **Character Movement Transition Shots**: When characters change zones between consecutive beats, you MUST add a **transition shot** between the last shot of the origin beat and the first shot of the destination beat. This transition shot should use a wider angle (MS, MWS, or WS) showing the character in motion (walking, turning, getting up). Set 'beat' to the origin beat and 'end_beat' to the destination beat. This establishes the geography of the movement for the viewer.
- **Geography Establishment**: Before any shot that reveals a new region of the location not previously shown (e.g., the first time the camera looks at the far side of the room, or a character walks to a previously unseen area), insert an establishing/orienting shot (WS or MWS) that places the upcoming action in spatial context. The audience needs to understand WHERE things are happening before seeing them in close-up.
- **General Principle**: Prefer more shots with simpler, clearer motion over fewer shots with complex compound motion. Each shot should have ONE clear visual intention.

### 9. ACTING & PERFORMANCE: STATES OVER TRANSITIONS & PHYSICAL BUSINESS
1. **States Over Transitions**: Describe characters *already in the action state* ("mid-pour", "mid-grab of the wrist", "gaze locked on phone screen", "standing pinned against wall") rather than narrating sequences of micro-actions.
2. **The Interrupted-Action Rule**: Use the sudden freeze/stop of a physical task as punctuation for dramatic reveals and cliffhangers.
3. **Listening & Assessment**: Frame listener reaction close-ups capturing the assessment moment (micro-pause, saccades, breath catch) before any response.
4. **Status Hierarchy**: High-status characters project stillness and held eye contact; low-status characters fidget and shift weight.`;
    } else {
      instruction += `### 1. SPIELBERG STEP 1 & 2 — EMOTIONAL TURN & CONVENTIONAL COMPOSITIONS
Identify the single moment where the scene changes (the realization, power shift, reveal). Everything in staging exists to deliver that beat.
List compositions conventionally (master, single A, single B, insert, reveal) as target destinations that camera/blocking movement will connect.

### 2. SPIELBERG STEP 3 — GEOGRAPHY & SCREEN DIRECTION
Establish screen direction and keep it consistent. The audience should always know who is on which side of the screen and why.
Identify the scene's "target" (the thing being discussed, feared, or desired). Use doorways, windows, or mirrors as secondary frames.

### 3. SPIELBERG STEP 4 — BLOCK ACTORS FROM MOTIVATION, NOT MARKS
Give each character a physical task or trajectory (pouring a drink, packing a bag, crossing to a window) that expresses their agenda.
- Seeking character approaches; avoiding character turns away; character in power stays planted while others orbit.
- SODERBERGH SILENT TEST: If you muted the dialogue, the blocking alone must tell the story.

### 4. SPIELBERG STEP 5 — STAGE IN DEPTH ACROSS PLANES
Arrange character movement across foreground, midground, and background planes rather than a flat line.
- Place one actor near lens, another deep.
- Use a character's simple walk toward or away from camera as an organic size change (reducing unnecessary cuts).

### 5. SPIELBERG STEP 6 — CHOREOGRAPH CAMERA INTO ACTOR BLOCKING
Bring the camera in ONLY after blocking is set. Connect conventional compositions with camera moves that are EACH TRIGGERED BY AN ACTOR'S MOVE (e.g. she stands → camera booms up; he crosses frame → pan carries to reverse).
- If a camera move has no actor motivation, cut it or re-block.
- For every camera move shot, write 'actor_motivation' describing the triggering actor movement.

### 6. SPIELBERG STEP 7 — DESIGN REVEALS (REACTION BEFORE OBJECT)
Stage the REACTION BEFORE THE OBJECT. Frame reacting character at or slightly below eye level, hold longer than comfortable, then reveal.
Plant object inserts earlier (the rippling glass principle) so audience knows threat/information before character.

### 7. SPIELBERG STEP 8 — STAND-IN GEOMETRY & FIXED FRAMES
Plan camera positions as fixed compositions connected by motion. Specify precise lens height, dolly speed, and frame-crossing beats.

### 8. SPIELBERG STEP 9 — DECIDE WHAT YOU REFUSE TO CUT (SUSTAINED TAKES)
Mark beats where scene is strongest unbroken (especially the emotional turn) and tag shots as 'sustained_take': true.
Reserve cuts for genuine shifts in information or perspective. Frame must stay alive for full length during sustained takes.

### 9. SPIELBERG STEP 10 — STRESS-TEST GEOGRAPHY
Ensure at every moment the audience knows where everyone is, where exits are, and where threat/goal sits.
If any move breaks screen direction, fix the blocking, not the audience.

### 10. REACTION & COVERAGE SHOTS, SHOT-SCALE PROGRESSION & CLOSING HOLD
After key dialogue moments, add listener-focused reaction shots (MCU or CU on non-speaker).
The truth in drama is often carried by the LISTENER, not the speaker.
- **Shot-Scale Progression & Dirty OTS Depth**: Save claustrophobic shared tight two-shots (\`2S\` / nose-to-nose invasion of personal space) for alliance or confrontation climax peaks so visual tension ratchets monotonically. During mid-scene rising action and forensic/tactical exchanges, break isolated \`MCU\`/\`CU\` talking-head ping-pong by weaving dirty foreground over-the-shoulder (\`OTS\`, \`50mm\`–\`85mm\`) reverse coverage whenever two conversing characters share conversational proximity (\`<= 2.5m\`, e.g., across a desk, table, counter, or adjacent stations), tightening into isolated \`CU\` (\`85mm\`) chokers as the trap closes.
- **No Wide Dialogue Shots (Lip-Sync Proximity Rule)**: NEVER frame on-screen spoken dialogue in \`EWS\`, \`WS\`, or \`MWS\` (video diffusion models hallucinate duplicate foreground faces when a speaker is distant). Use \`OTS\` (\`50mm\`–\`85mm\`) when conversing partners are within \`<= 2.5m\` conversational proximity and speaker is \`<= 2.2m\` from camera, reserve \`2S\` for tight personal proximity (\`<= 1.3m\` apart, \`>= 50mm\` lens), and use single close coverage (\`MCU\` or \`CU\`, \`50mm\`–\`85mm\`) when characters stand across opposite sides of a large room.
- **Motivated 3D Camera Motion & Rhythmic Stillness Contrast**: Do NOT leave 100% of shots \`static\`. Assign 3D-keyframed camera movement on ~20–30% of shots where motivated by actor blocking or dramatic revelation: \`slow_dolly_in\` on high-stakes pivot/revelation \`MCU\`/\`CU\` beats, \`pan_left\`/\`pan_right\` on \`beat -> end_beat\` cross-zone transitions, and \`dolly_back\` on isolating aftermath wides. Contrast those moves with an abrupt dead-still \`static\` \`85mm\` \`CU\` lock on the interrupted-action emotional turn and closing realization hold.
- **Closing Silent Realization Hold**: For revelation, confrontation, or mystery-trap scenes, do NOT end the scene abruptly on the speaker's final word. After the final climactic dialogue shot, append a dedicated 3.5–4.0 second silent isolated close-up (\`CU\`, \`85mm\`, \`camera_movement: 'static'\`, \`dramatic_role: 'resolution'\`) on the target listener's face to let the audience watch their composure or arrogance crumble in stark silence.

### 11. SHOT PRIORITIZATION & DRAMATIC INTENT
Tag every shot with 'director_priority' (must/should/could) and 'dramatic_intent' ("This shot exists because...").

### 12. ZONE-AWARE BEAT BLOCKING & SHOT DECOMPOSITION
For each beat, specify WHERE each active character is positioned using standing set action zones in 'relational_blocking.beats[]'.
Decompose complex camera moves into start/end composition shots. Add transition shots when characters change zones.
- **Motivated Status-Arc Blocking (No Unmotivated Ping-Ponging)**: Only move characters between zones when motivated by the story and power dynamic — for example, the antagonist initially holding the upper hand (standing over the seated protagonist), stepping to a station to inspect a physical clue, a false retreat to the doorway, and the climactic power reversal where the protagonist takes the standing dominant position while the antagonist yields/sits. Do NOT oscillate characters back and forth between the same zones across beats.
- **Natural Conversational Proximity (No Opposite-Wall Separation)**: Unless a character is explicitly crossing to the doorway to exit, keep conversing characters in natural human proximity (e.g., across a central island/table or at adjacent stations). Never station two conversing characters on opposite perimeter walls across the room (such as one at \`fridge_zone\` on the far West wall and the other at \`stove_zone\` on the far East wall).
- **Consecutive Same-Subject Angle Contrast**: Never place two consecutive shots of the same character with the same camera angle and scale. Rotate horizontal orientation (\`3q_frontal_*\` vs \`profile_*\` vs \`frontal\`), vertical angle (\`eye_level\` / \`low\` / \`high\`), and shot scale (\`MCU\` / \`CU\` / \`MS\`) whenever consecutive shots frame the same character.

### 13. ACTING & PERFORMANCE: STATES OVER TRANSITIONS & PHYSICAL BUSINESS
1. **States Over Transitions (AI Motion Rule)**: Video generation diffusion models fail multi-step process transitions ("walks across, picks up glass, pours, drinks") and excel at state snapshots. In 'visual_details' and character action descriptions, describe characters *already in the action state* ("mid-pour with bottle tilted", "fingers halted on glass stem", "gaze locked on doorway", "leaning forward with weight on forearms") rather than narrating sequences of micro-actions.
2. **The Interrupted-Action Rule (Dramatic Punctuation)**: Every character should have a physical task or business (pouring drink, inspecting paperwork, adjusting cuffs, lighting a cigarette). At the scene's emotional turn or power shift, use the sudden STOP of that business as the primary visual accent ("stops slicing mid-stroke as the accusation lands").
3. **Listening & Assessment Beats**: The truth in drama lives in the listener's assessment. When a character delivers a crucial line, stage the partner's reaction shot capturing the *assessment moment* (eyes scanning the speaker's face, micro-swallow, breath held, eyes leading the head turn) before any response line is spoken.
4. **Status Hierarchy in the Body**: High-status and dangerous characters move with stillness, economical gestures, held eye contact, and lower speaking volume. Low-status and anxious characters fidget, self-touch, pace, and shift weight.`;
    }

    instruction += `\n\n## CRITICAL CONSTRAINTS
1. **NEVER delete, modify, summarize, or duplicate dialogue text.** Preserve every dialogue line's exact text and speaker_id.
2. **Each original dialogue line must appear EXACTLY ONCE in the output shots.** Do NOT duplicate dialogue text across multiple shots. If you add reaction shots, insert shots, or cutaways, they must NOT contain dialogue (i.e., completely omit the 'dialogue' field).
3. **Maintain scene_id and location_id exactly as given.**
4. **Keep shot_ids sequential** (shot_01, shot_02, etc.). When adding new shots, renumber as needed.
5. **Preserve the relational_blocking beat structure** — you may add/rename beats and update their dramatic_function, but do not remove beats that have dialogue shots referencing them.
6. **INSERT vs. Gesture MCU Discipline**: NEVER use shot_type 'INSERT' with a character ID as 'subject' or for single-character hand/body-language beats (e.g., knuckles on table, rubbing fingers); use a tight tabletop/gesture-inclusive MCU or MS (>= 50mm) on that character instead. Reserve INSERT strictly for concrete placed prop close-ups (prefer pure 0-human prop cutaways with 'interacting_characters' omitted; populate interacting_characters: ["CHAR_ID"] ONLY when physical hand/boot contact on that placed prop is required).
7. **Return ONLY a valid JSON scene object.** Do not include explanatory text.`;

    if (isMicroDrama) {
      instruction += `\n7. **Every scene MUST end on a cliffhanger. Do NOT allow aftermath beats or resolved endings.**`;
      instruction += `\n8. **Shot duration target: 2-4 seconds average.** Maximum total duration: 60 seconds.`;
      instruction += `\n9. **First shot MUST contain a visual hook** (action, reveal, or striking composition).`;
      instruction += `\n10. **Prefer singles over two-shots** — the vertical 9:16 frame is too narrow for two-shots to read clearly.`;
      instruction += `\n11. **Dialogue strategy:** When the speaker is visible on-screen, use Veo native audio. When the speaker is off-screen (reaction shots, inserts), fallback to TTS. Bias dialogue shots toward listener/reaction cameras to avoid lip-sync artifacts.`;
    }

    // Inject camera angle framework if available
    if (this.cameraAngleFramework) {
      instruction += `\n\n## CAMERA ANGLE DECISION FRAMEWORK\n${this.cameraAngleFramework}`;
    }

    // Inject Spielberg reference for movie mode
    if (this.spielbergReference && !isMicroDrama) {
      instruction += `\n\n## SPIELBERG DIRECTING PROCESS & CRAFT\n${this.spielbergReference}`;
    }

    // Inject standing set context
    if (setContext) {
      const isPreposed = setContext.set_type === 'preposed';
      let zonesText = '';
      if (isPreposed) {
        zonesText = `### Pre-posed Actor Positions\nThis set is pre-posed. Use the exact pre-posed positions for characters instead of action zones:\n`;
        for (const [slot, data] of Object.entries(setContext.preposed_actors || {})) {
          zonesText += `- **${slot}** (${(data as any).role_hint || ''}): ${Object.keys((data as any).positions || {}).join(', ')}\n`;
        }
      } else {
        zonesText = `### Available Action Zones\n${(setContext.action_zones || []).map(z => `- **${z.name}**: ${z.archetype_tags.slice(0, 5).join(', ')}`).join('\n')}`;
      }

      instruction += `\n\n## STANDING SET: ${setContext.set_id}
Summary: ${setContext.summary}
Dimensions: ${setContext.dimensions_m[0]}m × ${setContext.dimensions_m[1]}m × ${setContext.dimensions_m[2]}m
Lighting: ${setContext.lighting_style}

${zonesText}

### Wall Features (for background continuity)
${Object.entries(setContext.wall_features).map(([dir, desc]) => `- ${dir}: ${desc}`).join('\n')}`;

      if (setContext.cinematic_vocabulary.length > 0) {
        instruction += `\n\n### Cinematic Vocabulary (named poses/moments for this set)
These are dramatic blocking references specific to this location. Use them to inspire character placement and camera choices:
${setContext.cinematic_vocabulary.map(v => `- ${v}`).join('\n')}`;
      }

      if (setContext.iconic_shots.length > 0) {
        instruction += `\n\n### Iconic Camera Positions for This Set
These are proven camera positions for this specific standing set. Consider using them where dramatically appropriate:
${setContext.iconic_shots.map(s => `- ${s}`).join('\n')}`;
      }
    }

    return instruction;
  }

  /**
   * Builds the user prompt containing the scene to direct.
   */
  private buildUserPrompt(
    scene: MovieScene,
    characters: MovieSequence['characters'],
    props: NonNullable<MovieSequence['props']>,
    globalStyle: string,
    setContext: StandingSetDirectorContext | null,
    chunkInfo?: { index: number; total: number; totalSceneShots: number },
    spielbergAnalysis?: SpielbergAnalysis | null,
    totalScenes?: number,
    sceneBeatIds?: Set<string>,
  ): string {
    const isMicroDrama = this.videoType === VideoType.MICRO_DRAMA;
    const isShortIntercutScene = Boolean((totalScenes ?? 1) > 3 && scene.shots.length <= 3);

    let scopedBlockingConstraints = this.blockingConstraints;
    if (this.blockingConstraints && sceneBeatIds && sceneBeatIds.size > 0 && (totalScenes ?? 1) > 1) {
      const blocks = this.blockingConstraints.split(/\n\n+/);
      const matchingBlocks = blocks.filter(block => {
        const m = block.match(/^Beat\s+"([^"]+)":/);
        return m ? sceneBeatIds.has(m[1]) : false;
      });
      if (matchingBlocks.length > 0) {
        scopedBlockingConstraints = matchingBlocks.join('\n\n');
      }
    }

    // Build a lean version of the scene for the prompt (strip generated asset paths)
    const leanScene = {
      scene_id: scene.scene_id,
      location_id: scene.location_id,
      situational_setup: scene.situational_setup,
      relational_blocking: scene.relational_blocking ? {
        scene_id: scene.relational_blocking.scene_id,
        beats: scene.relational_blocking.beats,
        room: scene.relational_blocking.room,
        actors: scene.relational_blocking.actors,
        shots: scene.relational_blocking.shots,
      } : undefined,
      shots: scene.shots.map(s => ({
        shot_id: s.shot_id,
        visual_details: s.visual_details,
        camera: s.camera,
        ...((s as any).subject ? { subject: (s as any).subject } : {}),
        ...((s as any).interacting_characters ? { interacting_characters: (s as any).interacting_characters } : {}),
        blocking_anchor: s.blocking_anchor,
        dialogue: s.dialogue,
        target_duration_seconds: s.target_duration_seconds,
      })),
    };

    // Build lean character/prop context
    const leanCharacters = characters.map(c => ({
      id: c.id,
      dna_prompt: c.dna_prompt,
      ...((c as any).acting_profile ? { acting_profile: (c as any).acting_profile } : {}),
      ...((c as any).engine ? { engine: (c as any).engine } : {}),
      ...((c as any).tics ? { tics: (c as any).tics } : {}),
      ...((c as any).mask_crack ? { mask_crack: (c as any).mask_crack } : {}),
      ...((c as any).business_default ? { business_default: (c as any).business_default } : {}),
    }));

    const leanProps = props.map(p => ({
      id: p.id,
      prompt: p.prompt,
    }));

    const chunkInstruction = chunkInfo
      ? `\n11. CRITICAL FOR CHUNK DIRECTION: You are directing ONLY chunk ${chunkInfo.index + 1} of ${chunkInfo.total} (this chunk contains ${scene.shots.length} shots out of ${chunkInfo.totalSceneShots} total scene shots). Do NOT generate shots for dialogue lines outside this chunk. Your output must contain ONLY directed versions of the provided input shots plus any new reaction/insert shots you add between them.`
      : isShortIntercutScene
        ? `\n11. INTERCUT SCENE PACING: This scene is a concise intercut beat (${scene.shots.length} baseline shot(s)) within a ${totalScenes}-scene sequence. Keep coverage tight and focused (at most ${Math.max(3, scene.shots.length * 2)} shots total for this scene), and ONLY frame characters physically present in this scene (${characters.map(c => c.id).join(', ')}). Do NOT add cross-cut shots of characters in other locations.`
        : '';

    const isSingleCoarseBeatScene = Boolean(
      scopedBlockingConstraints &&
      !scopedBlockingConstraints.includes('\n\nBeat ') &&
      !isShortIntercutScene &&
      scene.shots.length >= 6
    );
    const spielbergSection = spielbergAnalysis
      ? `\n## PRE-COMPUTED SPIELBERG ANALYSIS (Steps 1–3)
${JSON.stringify(spielbergAnalysis, null, 2)}
Use this analysis to guide your Steps 4–10 execution:
- Focus blocking and camera convergence on emotional turn beat '${spielbergAnalysis.emotional_turn.beat_id}'.
- Connect the target compositions listed in 'conventional_compositions'.
- Maintain character screen sides (${spielbergAnalysis.geography.character_screen_sides.map(s => `${s.character_id}:${s.screen_side}`).join(', ')}).
- Protect sustained take beats (${spielbergAnalysis.sustained_take_beats.join(', ')}) with 'sustained_take: true'.
`
      : '';

    return `Review and direct this scene. Apply the dramatic directing principles to improve the beat structure, camera variety, character placement, and dramatic intent.

## GLOBAL STYLE
${globalStyle}

## CHARACTERS
${JSON.stringify(leanCharacters, null, 2)}

## PROPS
${JSON.stringify(leanProps, null, 2)}
${scopedBlockingConstraints ? (isSingleCoarseBeatScene ? `
## OPENING BEAT BLOCKING SEED (Beat 1 Ground Truth — Sub-Beat Kinetic Expansion Allowed)
This scene currently has only 1 coarse screenplay blocking beat:

${scopedBlockingConstraints}

RULES FOR SUB-BEAT CHOREOGRAPHY:
- Keep the opening beat ID and its exact character zones/postures above as the IMMUTABLE Beat 1 opening state.
- Because this scene spans ${scene.shots.length} shots, DO NOT leave actors frozen in Beat 1 for the entire scene: split 'relational_blocking.beats[]' into 3–4 motivated kinetic sub-beats (keep the opening beat ID first, then append '<opening_beat_id>_sub2', '<opening_beat_id>_sub3', etc.) using ONLY valid standing-set action zones as power shifts across the scene (e.g., busy physical task -> closing distance/flanking at the pressure shift -> threshold or desk confrontation -> dead-still freeze on the turn).
- Whenever a character changes zones or rises/sits between consecutive sub-beats, include an 'MS' or 'MWS' transition shot with 'beat' set to the origin beat and 'end_beat' set to the destination sub-beat.
` : `
## BLOCKING CONSTRAINTS (IMMUTABLE — from screenplay blocking annotations)
The following per-beat character positions and postures are GROUND TRUTH derived from the screenplay's blocking annotations. You MUST NOT contradict these in visual_details or relational_blocking:

${scopedBlockingConstraints}

RULES:
- If a character is listed as "seated" at a beat, do NOT describe them standing, walking, rising, or moving in any shot tagged to that beat.
- If a character is at a specific zone, do NOT describe them at a different zone in that beat.
- Posture transitions (e.g., seated → standing) happen ONLY at the beat where the new posture first appears. Do not anticipate transitions in earlier beats.
- When consecutive beats change a character's zone or posture, bridge them with an 'MS' or 'MWS' transition shot ('beat' = origin beat, 'end_beat' = destination beat).
- You may choose camera angles, shot types, and dramatic framing freely — the constraint is only on character POSTURE and POSITION.
`) : ''}
${this.coverageConstraints ? `
## ${this.coverageConstraints}
Satisfy every coverage requirement across the directed scene: add or re-frame non-dialogue shots as needed and set camera.shot_type and camera.angle accordingly.
` : ''}
${spielbergSection}
## SCENE TO DIRECT
${JSON.stringify(leanScene, null, 2)}

## INSTRUCTIONS
1. Analyze the scene's dramatic arc: What changes? Who has power? Where is the turn?
2. Map beats to the ${isMicroDrama ? '4-beat micro-drama structure (Hook, Escalation, Twist, Cliffhanger)' : '10-step Spielberg process structure'}. Add 'dramatic_function' and 'audience_pov' to each beat.
3. Every shot MUST reference a beat via the 'beat' field (multiple consecutive shots can share the same beat). If the character physically moves during the shot, also specify the ending beat via 'end_beat'.
4. ${this.blockingConstraints ? 'OBEY the BLOCKING CONSTRAINTS above — character postures and zones must match the screenplay annotations for each beat.' : 'Define structured actors, zones, postures, and facing directions inside \'relational_blocking.beats[]\''}
5. Evaluate each shot's camera placement. ${isMicroDrama ? 'Optimize for a 9:16 Vertical Aspect Ratio. Prioritize MCUs and ECUs. Staging must stand intimately close to fit vertical frame.' : 'Break MCU ping-pong patterns. Use motivated camera moves triggered by actor movement.'}
6. Add reaction shots after critical dialogue moments.
7. Add insert shots at dramatic turning points.
8. Tag every shot with 'director_priority' (must/should/could) and 'dramatic_intent'.
9. ${setContext ? `Exploit the standing set's action zones and cinematic vocabulary for blocking opportunities.` : 'Consider spatial blocking opportunities in the location.'}
10. Return the complete directed scene as a JSON object with the same schema.${chunkInstruction}
 
CRITICAL: Preserve all dialogue lines exactly. You may add new non-dialogue shots, reorder shots, change camera settings, and add/modify beats, but never remove or alter dialogue text.${isMicroDrama ? ' Every scene MUST end on a cliffhanger. Do NOT allow aftermath beats or resolved endings.' : ''}`;
  }

  /**
   * Merges the LLM's directed output back into the original scene,
   * preserving fields the director doesn't touch (scene_bible,
   * standing_set_id, compiled_slots, etc.).
   */
  private mergeDirectedScene(original: MovieScene, directed: any, spielbergAnalysis?: SpielbergAnalysis | null): MovieScene {
    // Chronological Dialogue Alignment & Duplication Cleaner
    const originalDialogueShots = (original.shots || []).filter(s => s.dialogue);
    const originalDialogues = originalDialogueShots.map(s => s.dialogue!);

    const directedShots: any[] = Array.isArray(directed.shots) ? [...directed.shots] : [];

    // Step 1: For each directed shot, match its dialogue (if any) to the closest original dialogue.
    const shotMatches: number[] = directedShots.map((dShot: any) => {
      if (!dShot.dialogue) return -1;
      const dText = (dShot.dialogue.text || '').trim().toLowerCase();
      
      let bestIdx = -1;
      let highestScore = 0;
      
      for (let j = 0; j < originalDialogues.length; j++) {
        const oText = originalDialogues[j].text.trim().toLowerCase();
        
        let score = 0;
        if (oText === dText) {
          score = 100;
        } else if (oText.includes(dText) || dText.includes(oText)) {
          score = 50 + Math.min(oText.length, dText.length);
        } else {
          const oWords = new Set(oText.split(/\s+/));
          const dWords = dText.split(/\s+/);
          const common = dWords.filter((w: string) => w.length > 2 && oWords.has(w)).length;
          score = common;
        }
        
        if (score > highestScore && score > 0) {
          highestScore = score;
          bestIdx = j;
        }
      }
      return bestIdx;
    });

    // Step 2: Ensure each original dialogue is assigned to exactly one directed shot.
    // When multiple directed shots match the same original dialogue, prefer the shot
    // that actually frames the speaker (e.g. dialogue_core/pivot/climax on speaker_id)
    // over a prop insert or listener reaction shot.
    const scoreDialogueCandidate = (dShot: any, origDlg: { speaker_id: string; text: string }): number => {
      let score = 0;
      const role = (dShot.dramatic_role || '').toLowerCase();
      const st = (dShot.camera?.shot_type || dShot.shot_type || '').toUpperCase();
      const subj = (dShot.subject || dShot.blocking_anchor || '').toUpperCase();
      const speaker = (origDlg.speaker_id || '').toUpperCase();
      const vd = (dShot.visual_details || '').toLowerCase();
      const speakerLower = speaker.toLowerCase().replace(/_/g, ' ');

      if (role === 'accent' || role === 'insert' || role === 'reaction') score -= 50;
      if (role === 'dialogue_core' || role === 'pivot' || role === 'climax') score += 25;
      if (st === 'INSERT' || st === 'ECU') score -= 40;
      if (subj && speaker && (subj === speaker || subj.split(/[+&,]/).includes(speaker))) score += 30;
      if (speakerLower && vd.includes(speakerLower)) score += 10;
      return score;
    };

    const bestShotForDialogue = new Map<number, number>();
    for (let i = 0; i < directedShots.length; i++) {
      const matchedIdx = shotMatches[i];
      if (matchedIdx === -1) continue;
      const prevBestShotIdx = bestShotForDialogue.get(matchedIdx);
      if (prevBestShotIdx === undefined) {
        bestShotForDialogue.set(matchedIdx, i);
      } else {
        const prevScore = scoreDialogueCandidate(directedShots[prevBestShotIdx], originalDialogues[matchedIdx]);
        const currScore = scoreDialogueCandidate(directedShots[i], originalDialogues[matchedIdx]);
        if (currScore > prevScore) {
          bestShotForDialogue.set(matchedIdx, i);
        }
      }
    }

    const assignedOriginalIndices = new Set<number>();

    for (let i = 0; i < directedShots.length; i++) {
      const dShot = directedShots[i];
      const matchedIdx = shotMatches[i];

      if (matchedIdx !== -1 && bestShotForDialogue.get(matchedIdx) === i && !assignedOriginalIndices.has(matchedIdx)) {
        const origDlg = originalDialogueShots[matchedIdx].dialogue!;
        const isOffScreen = Boolean((dShot.dialogue as any)?.off_screen ?? (origDlg as any).off_screen);
        dShot.dialogue = {
          speaker_id: origDlg.speaker_id,
          text: origDlg.text,
          emotion: dShot.dialogue.emotion || origDlg.emotion || 'neutral',
          ...(isOffScreen ? { off_screen: true } : {}),
        };
        assignedOriginalIndices.add(matchedIdx);
      } else {
        dShot.dialogue = undefined;
        shotMatches[i] = -1;
      }
    }

    // Step 3: Handle missing dialogues with speaker/subject/order-aware matching and safe splice fallback.
    const getShotType = (s: any): string => (s.camera?.shot_type || s.shot_type || '').toUpperCase();
    const getRole = (s: any): string => (s.dramatic_role || '').toLowerCase();
    const getSubject = (s: any): string => (s.subject || s.blocking_anchor || '').trim().toUpperCase();
    const isEstablishingOrWide = (s: any): boolean => {
      const role = getRole(s);
      const st = getShotType(s);
      const subj = getSubject(s);
      return (
        role === 'establishing' ||
        role === 'master' ||
        st === 'WS' ||
        st === 'EWS' ||
        st === 'MWS' ||
        subj === 'ROOM.CENTER' ||
        subj.includes('.')
      );
    };
    const isInsertOrReaction = (s: any): boolean => {
      const role = getRole(s);
      const st = getShotType(s);
      return role === 'accent' || role === 'insert' || role === 'reaction' || st === 'INSERT' || st === 'ECU';
    };
    const matchesSubject = (s: any, targetUpper: string): boolean => {
      if (!targetUpper || targetUpper === 'ROOM.CENTER') return false;
      const subj = (s.subject || '').trim().toUpperCase();
      const anchor = (s.blocking_anchor || '').trim().toUpperCase();
      if (subj === targetUpper || anchor === targetUpper) return true;
      return subj.split(/[+&,]/).map((t: string) => t.trim()).includes(targetUpper);
    };
    const escapeRx = (v: string): string => v.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const matchesNameInVisuals = (s: any, nameUpper: string): boolean => {
      if (!nameUpper || nameUpper === 'ROOM.CENTER') return false;
      const vd = s.visual_details || '';
      if (!vd) return false;
      const fullPhrase = nameUpper.replace(/_/g, ' ').trim();
      if (fullPhrase && new RegExp(`\\b${escapeRx(fullPhrase)}\\b`, 'i').test(vd)) return true;
      const firstToken = fullPhrase.split(/\s+/)[0] || '';
      if (firstToken.length >= 3 && firstToken !== 'THE') {
        return new RegExp(`\\b${escapeRx(firstToken)}\\b`, 'i').test(vd);
      }
      return false;
    };

    for (let j = 0; j < originalDialogueShots.length; j++) {
      if (assignedOriginalIndices.has(j)) continue;
      const origShot = originalDialogueShots[j];
      const origDlg = origShot.dialogue!;
      const speakerUpper = (origDlg.speaker_id || '').trim().toUpperCase();
      const origSubjUpper = getSubject(origShot);
      const origIsInsertOrProp =
        isInsertOrReaction(origShot) ||
        Boolean(origSubjUpper && speakerUpper && origSubjUpper !== speakerUpper);
      const isOffScreen = Boolean((origDlg as any).off_screen);

      console.warn(`    ⚠️ Dialogue line missing from director output: "${origDlg.text}". Re-inserting programmatically...`);

      // Compute chronological search window [minIdx, maxIdxExclusive)
      let minIdx = 0;
      for (let p = j - 1; p >= 0; p--) {
        const prevIdx = shotMatches.indexOf(p);
        if (prevIdx !== -1) {
          minIdx = prevIdx + 1;
          break;
        }
      }
      let maxIdxExclusive = directedShots.length;
      for (let q = j + 1; q < originalDialogueShots.length; q++) {
        const nextIdx = shotMatches.indexOf(q);
        if (nextIdx !== -1 && nextIdx >= minIdx) {
          maxIdxExclusive = nextIdx;
          break;
        }
      }

      let chosenIdx = -1;

      // Pass 1: Exact shot_id match + compatible subject/type
      for (let k = minIdx; k < maxIdxExclusive; k++) {
        const cand = directedShots[k];
        if (cand.dialogue || isEstablishingOrWide(cand)) continue;
        if (cand.shot_id !== origShot.shot_id) continue;
        const compatible = origIsInsertOrProp
          ? matchesSubject(cand, origSubjUpper)
          : !isInsertOrReaction(cand) && (matchesSubject(cand, speakerUpper) || !getSubject(cand));
        if (compatible) {
          chosenIdx = k;
          break;
        }
      }

      // Pass 2: Exact subject / speaker match
      if (chosenIdx === -1) {
        if (isOffScreen || origIsInsertOrProp) {
          for (let k = minIdx; k < maxIdxExclusive; k++) {
            const cand = directedShots[k];
            if (cand.dialogue || isEstablishingOrWide(cand)) continue;
            if (matchesSubject(cand, origSubjUpper)) {
              chosenIdx = k;
              break;
            }
          }
          if (chosenIdx === -1 && isOffScreen) {
            for (let k = minIdx; k < maxIdxExclusive; k++) {
              const cand = directedShots[k];
              if (cand.dialogue || isEstablishingOrWide(cand)) continue;
              if (
                matchesNameInVisuals(cand, speakerUpper) ||
                matchesNameInVisuals(cand, origSubjUpper)
              ) {
                chosenIdx = k;
                break;
              }
            }
          }
        } else {
          for (let k = minIdx; k < maxIdxExclusive; k++) {
            const cand = directedShots[k];
            if (cand.dialogue || isEstablishingOrWide(cand) || isInsertOrReaction(cand)) continue;
            if (matchesSubject(cand, speakerUpper)) {
              chosenIdx = k;
              break;
            }
          }
        }
      }

      // Pass 3: Visual-details speaker match for on-camera dialogue
      if (chosenIdx === -1 && !isOffScreen && !origIsInsertOrProp) {
        for (let k = minIdx; k < maxIdxExclusive; k++) {
          const cand = directedShots[k];
          if (cand.dialogue || isEstablishingOrWide(cand) || isInsertOrReaction(cand)) continue;
          const candSubj = getSubject(cand);
          if (
            matchesNameInVisuals(cand, speakerUpper) &&
            (!candSubj || matchesSubject(cand, speakerUpper))
          ) {
            chosenIdx = k;
            break;
          }
        }
      }

      const dialoguePayload = {
        speaker_id: origDlg.speaker_id,
        text: origDlg.text,
        emotion: origDlg.emotion || 'neutral',
        ...(isOffScreen ? { off_screen: true } : {}),
      };

      if (chosenIdx !== -1) {
        directedShots[chosenIdx].dialogue = dialoguePayload;
        shotMatches[chosenIdx] = j;
        assignedOriginalIndices.add(j);
      } else {
        // Pass 4: Splice a clean copy of the original dialogue shot instead of hijacking an establishing or wrong-speaker shot
        let insertAt = Math.min(maxIdxExclusive, minIdx);
        if (insertAt === 0 && directedShots.length > 0 && isEstablishingOrWide(directedShots[0])) {
          insertAt = Math.min(maxIdxExclusive, 1);
        }
        const shotId = directedShots.some((ds: any) => ds.shot_id === origShot.shot_id)
          ? `${origShot.shot_id}_reinsert`
          : origShot.shot_id;
        const clonedOrig: any = {
          ...origShot,
          shot_id: shotId,
          dialogue: dialoguePayload,
        };
        directedShots.splice(insertAt, 0, clonedOrig);
        shotMatches.splice(insertAt, 0, j);
        assignedOriginalIndices.add(j);
      }
    }

    const hasDirectedShots = directedShots.length > 0;
    const sameShotCount = hasDirectedShots && directedShots.length === (original.shots || []).length;

    const finalShots = (hasDirectedShots ? directedShots : original.shots).map((shot: any, i: number) => {
      let origShot: any = {};
      if (!hasDirectedShots) {
        origShot = shot || {};
      } else if (shotMatches[i] !== -1 && shotMatches[i] < originalDialogueShots.length) {
        origShot = originalDialogueShots[shotMatches[i]] || {};
      } else if (sameShotCount) {
        const byId = (original.shots || []).find((s: any) => s.shot_id === shot.shot_id && !s.dialogue);
        const byIdx = !original.shots?.[i]?.dialogue ? original.shots?.[i] : undefined;
        origShot = byId || byIdx || {};
      } else {
        origShot = (original.shots || []).find(
          (s: any) => s.shot_id === shot.shot_id && !s.dialogue && (!shot.beat || !s.beat || s.beat === shot.beat)
        ) || {};
      }

      const shotType = shot.camera?.shot_type || shot.shot_type || origShot.shot_type || origShot.camera?.shot_type || 'MS';
      const camMovement = shot.camera?.camera_movement || shot.camera_movement || origShot.camera_movement || origShot.camera?.camera_movement || 'static';
      const dramaticRole = shot.dramatic_role || origShot.dramatic_role;
      const powerStatus = shot.power_status || origShot.power_status;
      const spatialTension = shot.spatial_tension || origShot.spatial_tension;
      const opticalDefaults = resolveOpticalDefaults(shotType, dramaticRole);

      const focalLength = shot.camera?.focal_length_mm || origShot.camera?.focal_length_mm || origShot.lens_mm || opticalDefaults.focal_length_mm;
      const aperture = shot.camera?.aperture || origShot.camera?.aperture || origShot.aperture || opticalDefaults.aperture;

      const rawCameraAngle = shot.camera?.angle || origShot.camera?.angle || origShot.angle;
      const resolvedAngle = normalizeDirectorAngle(rawCameraAngle) || 'eye_level';
      const explicitOrientation = extractSubjectOrientation(rawCameraAngle);

      const cameraObj = {
        shot_type: shotType,
        camera_movement: camMovement,
        angle: explicitOrientation || resolvedAngle,
        yaw_angle_degrees: shot.camera?.yaw_angle_degrees || origShot.camera?.yaw_angle_degrees,
        focal_length_mm: focalLength,
        aperture: aperture,
      };

      return {
        ...origShot,
        shot_id: shot.shot_id,
        beat: shot.beat || origShot.beat,
        end_beat: shot.end_beat || origShot.end_beat,
        shot_type: shotType,
        camera_movement: camMovement,
        visual_details: shot.visual_details || origShot.visual_details || '',
        camera: cameraObj,
        blocking_anchor: shot.blocking_anchor || origShot.blocking_anchor || 'room.center',
        dialogue: (() => {
          const dlg = hasDirectedShots ? shot.dialogue : origShot.dialogue;
          if (!dlg) return undefined;
          const isOffScreen = (dlg as any).off_screen ?? origShot.dialogue?.off_screen;
          return isOffScreen ? { ...dlg, off_screen: true } : dlg;
        })(),
        target_duration_seconds: shot.target_duration_seconds || origShot.target_duration_seconds || 3,
        director_priority: shot.director_priority || origShot.director_priority,
        dramatic_intent: shot.dramatic_intent || origShot.dramatic_intent,
        dramatic_role: dramaticRole,
        power_status: powerStatus,
        spatial_tension: spatialTension,
        actor_motivation: shot.actor_motivation || origShot.actor_motivation,
        sustained_take: shot.sustained_take !== undefined ? shot.sustained_take : origShot.sustained_take,
        subject: (() => {
          const isZone = (v?: string) => Boolean(v && (/^zone_/i.test(v.trim()) || /_zone$/i.test(v.trim())));
          const sSubj = !isZone(shot.subject) ? shot.subject : undefined;
          const oSubj = !isZone(origShot.subject) ? origShot.subject : undefined;
          return sSubj || oSubj || (shot.dialogue?.speaker_id ? shot.dialogue.speaker_id : undefined);
        })(),
        ...(() => {
          const rawInteracting =
            Array.isArray(shot.interacting_characters)
              ? shot.interacting_characters
              : Array.isArray(origShot.interacting_characters)
                ? origShot.interacting_characters
                : undefined;
          if (shotType.toUpperCase() !== 'INSERT' || !rawInteracting || rawInteracting.length === 0) {
            return {};
          }
          const normalized = [
            ...new Set(rawInteracting.map((id: string) => String(id).trim().toUpperCase()).filter(Boolean)),
          ];
          return normalized.length > 0 ? { interacting_characters: normalized } : {};
        })(),
        look_direction: origShot.look_direction,
        handle_pre_seconds: origShot.handle_pre_seconds,
        handle_post_seconds: origShot.handle_post_seconds,
        reaction_stakes: origShot.reaction_stakes,
        transition_out: origShot.transition_out,
        angle: normalizeDirectorAngle(origShot.angle) || resolvedAngle,
        lens_mm: focalLength,
        aperture: aperture,
        score_cue: origShot.score_cue,
        character_postures: origShot.character_postures,
        ...(origShot.character_poses ? { character_poses: origShot.character_poses } : {}),
        cinematic_look: origShot.cinematic_look,
        derived: origShot.derived,
        generation: origShot.generation,
        audio: origShot.audio,
        ...((shot.is_montage ?? origShot.is_montage) !== undefined ? { is_montage: shot.is_montage ?? origShot.is_montage } : {}),
        ...((shot.montage_veracity || origShot.montage_veracity) ? { montage_veracity: shot.montage_veracity || origShot.montage_veracity } : {}),
        ...((Array.isArray(shot.motifs) && shot.motifs.length > 0 ? shot.motifs : origShot.motifs)
          ? { motifs: Array.isArray(shot.motifs) && shot.motifs.length > 0 ? shot.motifs : origShot.motifs }
          : {}),
        ...((Array.isArray(shot.montage_characters) ? shot.montage_characters : origShot.montage_characters) !== undefined
          ? { montage_characters: Array.isArray(shot.montage_characters) ? shot.montage_characters : origShot.montage_characters }
          : {}),
      };
    });

    // Enforce Shot-Scale Progression: if a later climax dialogue shot uses a tight 2S,
    // convert any earlier 'pivot' dialogue shot using premature 2S/OTS into an isolated 50mm MCU single on its speaker.
    const climaxTwoShotIdx = finalShots.findIndex(
      (s: any) =>
        Boolean(s.dialogue) &&
        ['2S', 'TWO_SHOT'].includes(String(s.shot_type || '').toUpperCase()) &&
        String(s.dramatic_role || '').toLowerCase() === 'climax',
    );
    if (climaxTwoShotIdx > 0) {
      for (let idx = 0; idx < climaxTwoShotIdx; idx++) {
        const s = finalShots[idx];
        const stUpper = String(s.shot_type || '').toUpperCase();
        const roleLower = String(s.dramatic_role || '').toLowerCase();
        if (s.dialogue && roleLower === 'pivot' && ['OTS', '2S', 'TWO_SHOT'].includes(stUpper)) {
          s.shot_type = 'MCU';
          s.lens_mm = 50;
          s.aperture = 'f/2.8';
          if (s.camera) {
            s.camera.shot_type = 'MCU';
            s.camera.focal_length_mm = 50;
            s.camera.aperture = 'f/2.8';
          }
          if (typeof s.visual_details === 'string') {
            s.visual_details = s.visual_details
              .replace(
                /^Over-the-shoulder shot past [^,]+,\s*focusing on\s+/i,
                'Isolated medium close-up of ',
              )
              .replace(/\bstanding close opposite him,\s*/i, 'standing at the sideboard zone, ');
          }
        }
      }
    }

    const finalRBShots = finalShots.map((mergedShot: any, i: number) => {
      const matchedIdx = shotMatches[i];
      let origRBShot: any = undefined;
      if (original.relational_blocking?.shots) {
        // First try matching by shot_id
        origRBShot = original.relational_blocking.shots.find((s: any) => s.shot_id === mergedShot.shot_id);
        
        // If not found by shot_id, try matching via the matched dialogue index
        if (!origRBShot && matchedIdx !== -1 && matchedIdx < originalDialogueShots.length) {
          const origDialogueShot = originalDialogueShots[matchedIdx];
          origRBShot = original.relational_blocking.shots.find((s: any) => s.shot_id === origDialogueShot.shot_id);
        }
      }

      const shotType = normalizeShotType(mergedShot.camera.shot_type);
      // mergedShot.camera.angle has already been collapsed to a camera *height* (normalizeDirectorAngle),
      // so read the subject orientation (profile_left, 3q_back_right, ...) from the director's raw angle.
      const rawDirectorAngle = (hasDirectedShots ? directed.shots : original.shots)[i]?.camera?.angle;

      return {
        shot_id: mergedShot.shot_id,
        beat: mergedShot.beat || origRBShot?.beat,
        end_beat: mergedShot.end_beat || origRBShot?.end_beat,
        shot_type: shotType,
        subject: mergedShot.blocking_anchor || origRBShot?.subject || 'room.center',
        secondary_subject: origRBShot?.secondary_subject || null,
        target_anchor: origRBShot?.target_anchor,
        framing: origRBShot?.framing || getFramingFromShotType(shotType),
        angle: normalizeAngle(rawDirectorAngle || mergedShot.camera.angle || origRBShot?.angle || 'frontal'),
        height: normalizeHeight(origRBShot?.height || mergedShot.angle || rawDirectorAngle || mergedShot.camera?.angle || 'eye_level'),
        lens_mm: mergedShot.camera.focal_length_mm || origRBShot?.lens_mm,
        distance_m_override: origRBShot?.distance_m_override,
        dialogue: mergedShot.dialogue,
        actors: origRBShot?.actors,
      };
    });

    const hasFullRelational = Boolean(original.relational_blocking?.room || (directed.relational_blocking as any)?.room);
    const mergedRelationalBlocking = hasFullRelational ? {
      ...(original.relational_blocking || {}),
      ...(directed.relational_blocking || {}),
      beats: directed.relational_blocking?.beats || original.relational_blocking?.beats || [],
      shots: finalRBShots,
    } : undefined;

    const origBeatMap = new Map<string, any>(((original as any).beats || []).map((ob: any) => [ob.beat_id, ob]));
    const mergedBeats = (directed.relational_blocking?.beats || (original as any).beats || []).map((b: any) => {
      const origBeat = origBeatMap.get(b.beat_id);
      return {
        beat_id: b.beat_id,
        description: b.description || b.beat_id,
        ...((b.mode || origBeat?.mode) ? { mode: b.mode || origBeat?.mode } : {}),
        ...((b.veracity || origBeat?.veracity) ? { veracity: b.veracity || origBeat?.veracity } : {}),
      };
    });

    const mergedSpielbergAnalysis = directed.spielberg_analysis || spielbergAnalysis || original.spielberg_analysis;

    // Build the merged scene: keep original metadata, use directed shots and blocking
    return {
      ...original,
      situational_setup: directed.situational_setup || original.situational_setup,
      beats: mergedBeats.length > 0 ? mergedBeats : (original as any).beats,
      relational_blocking: mergedRelationalBlocking,
      spielberg_analysis: mergedSpielbergAnalysis,
      shots: finalShots,
    };
  }
}

/**
 * Resolves deterministic optical defaults (focal_length_mm and aperture)
 * from cinematic taxonomy based on shot_type and dramatic_role.
 * Decouples dramatic intent from hardcoded geometry.
 */
export function resolveOpticalDefaults(shotType: string, dramaticRole?: string): { focal_length_mm: number; aperture: string } {
  const role = (dramaticRole || '').toLowerCase();
  const type = (shotType || '').toUpperCase();

  if (role.includes('insert') || type.includes('INSERT') || role.includes('ecu') || type.includes('ECU')) {
    return { focal_length_mm: 85, aperture: 'f/2.8' };
  }
  if (role.includes('cu_clean') || role.includes('emotional_climax') || (type === 'CU' && !role.includes('mcu'))) {
    return { focal_length_mm: 65, aperture: 'f/2.0' };
  }
  if (role.includes('mcu') || type === 'MCU') {
    return { focal_length_mm: 50, aperture: 'f/2.8' };
  }
  if (role.includes('two_shot') || type === 'TWO_SHOT' || type === 'MS') {
    return { focal_length_mm: 35, aperture: 'f/2.8' };
  }
  if (role.includes('master') || type === 'WS' || type === 'EWS') {
    return { focal_length_mm: 24, aperture: 'f/4.0' };
  }
  return { focal_length_mm: 35, aperture: 'f/2.8' };
}

function normalizeShotType(st: string): 'ECU' | 'CU' | 'MCU' | 'MS' | 'MWS' | 'WS' | 'EWS' | 'OTS' | 'POV' | 'INSERT' {
  if (!st) return 'MS';
  const clean = st.trim().toUpperCase();
  if (clean.includes('ECU') || clean.includes('EXTREME CLOSE')) return 'ECU';
  if (clean.includes('MCU') || clean.includes('MEDIUM CLOSE')) return 'MCU';
  if (clean.includes('CU') || clean.includes('CLOSE')) return 'CU';
  if (clean.includes('MWS') || clean.includes('MEDIUM WIDE')) return 'MWS';
  if (clean.includes('EWS') || clean.includes('EXTREME WIDE')) return 'EWS';
  if (clean.includes('WS') || clean.includes('WIDE')) return 'WS';
  if (clean.includes('OTS') || clean.includes('OVER THE SHOULDER')) return 'OTS';
  if (clean.includes('POV') || clean.includes('POINT OF VIEW')) return 'POV';
  if (clean.includes('INSERT')) return 'INSERT';
  if (clean.includes('MS') || clean.includes('MEDIUM')) return 'MS';
  return 'MS';
}

function getFramingFromShotType(st: string): 'eyes' | 'face' | 'head_and_shoulders' | 'chest_up' | 'waist_up' | 'full_body' {
  const norm = normalizeShotType(st);
  switch (norm) {
    case 'ECU': return 'eyes';
    case 'CU': return 'face';
    case 'MCU': return 'head_and_shoulders';
    case 'MS': return 'waist_up';
    case 'MWS': return 'waist_up';
    case 'WS': return 'full_body';
    case 'EWS': return 'full_body';
    case 'OTS': return 'head_and_shoulders';
    case 'POV': return 'face';
    case 'INSERT': return 'face';
    default: return 'waist_up';
  }
}

function normalizeAngle(ang: string): 'frontal' | '3q_frontal_left' | '3q_frontal_right' | 'profile_left' | 'profile_right' | '3q_back_left' | '3q_back_right' | 'back' {
  if (!ang) return 'frontal';
  const clean = ang.trim().toLowerCase();
  if (clean === 'frontal') return 'frontal';
  if (clean.includes('3q_frontal_left') || clean.includes('3/4 frontal left') || (clean.includes('3q') && clean.includes('left') && clean.includes('front'))) return '3q_frontal_left';
  if (clean.includes('3q_frontal_right') || clean.includes('3/4 frontal right') || (clean.includes('3q') && clean.includes('right') && clean.includes('front'))) return '3q_frontal_right';
  if (clean.includes('profile_left') || clean.includes('profile left')) return 'profile_left';
  if (clean.includes('profile_right') || clean.includes('profile right')) return 'profile_right';
  if (clean.includes('3q_back_left') || clean.includes('3/4 back left') || (clean.includes('3q') && clean.includes('left') && clean.includes('back'))) return '3q_back_left';
  if (clean.includes('3q_back_right') || clean.includes('3/4 back right') || (clean.includes('3q') && clean.includes('right') && clean.includes('back'))) return '3q_back_right';
  if (clean === 'back') return 'back';
  if (clean.includes('left') && clean.includes('back')) return '3q_back_left';
  if (clean.includes('right') && clean.includes('back')) return '3q_back_right';
  if (clean.includes('left')) return '3q_frontal_left';
  if (clean.includes('right')) return '3q_frontal_right';
  return 'frontal';
}

function normalizeHeight(h: string): 'low' | 'eye_level' | 'high' | 'overhead' | 'dutch_left' | 'dutch_right' {
  if (!h) return 'eye_level';
  const clean = h.trim().toLowerCase();
  if (clean.includes('eye_level') || clean.includes('eye level') || clean.includes('normal')) return 'eye_level';
  if (clean.includes('low')) return 'low';
  if (clean.includes('high')) return 'high';
  if (clean.includes('overhead')) return 'overhead';
  if (clean.includes('dutch_left') || clean.includes('dutch left')) return 'dutch_left';
  if (clean.includes('dutch_right') || clean.includes('dutch right')) return 'dutch_right';
  return 'eye_level';
}
