import { LLMProvider } from '../types/providers';
import { MovieSequence, MovieScene, MovieShot } from '../schemas/movie-document';
import { DirectorSequence, DirectorScene, DirectorShot } from '../schemas/director-sequence';
import {
  SceneCoverageReport,
  BeatCoverageEntry,
  CoverageGap,
  DirectorCoverageTest,
} from '../schemas/coverage-report';
import { StandingSetCatalog } from '../pipelines/blender3d/StandingSetCatalog';
import { ContinuityStateMachine } from './continuity-state';
import { resolveMetaScenesForScene } from './director-shotlist-generator';
import type { FullMetadata } from '../../scripts/generator/compile';
import { z } from 'zod';

const LLMEvalSchema = z.object({
  evaluations: z.array(
    z.object({
      beat_id: z.string(),
      backup_shot_id: z.string().nullable().optional(),
      cutaway_shot_id: z.string().nullable().optional(),
      action: z.string().optional(),
      reaction: z.string().optional(),
    })
  ),
  director_test_eval: z.object({
    can_shorten: z.boolean().default(true),
    can_adjust_pauses: z.boolean().default(true),
    can_change_perspective: z.boolean().default(true),
    continuity_concealable: z.boolean().default(true),
    audio_clean: z.boolean().default(true),
  }),
});

/**
 * LLM-based reaction scoring schema.
 * Replaces fragile keyword matching with semantic evaluation.
 */
const ReactionScoreSchema = z.object({
  reactions: z.array(z.object({
    listener: z.string(),
    score: z.number().int().min(0).max(10),
    reasons: z.array(z.enum([
      'directly_addressed',
      'contradicts_prior_claim',
      'accusation_or_threat',
      'emotional_turn',
      'reveals_information',
      'listener_implicated',
    ])),
    rationale: z.string(),
  })),
});

/**
 * LLM-based relationship classification schema.
 * Replaces keyword-based conspirator detection.
 */
const RelationshipClassificationSchema = z.object({
  pairs: z.array(z.object({
    character_a: z.string(),
    character_b: z.string(),
    relationship: z.enum([
      'conspirators',
      'witness_cites',
      'adversarial',
      'neutral',
    ]),
    confidence: z.number().min(0).max(1),
    rationale: z.string(),
  })),
});

/**
 * Editorial Coverage Validator (Phase 1.75 Editor).
 * Analyzes shot coverage across 5 core areas, injects missing coverage shots,
 * re-indexes sequence shot IDs, and produces diagnostic reports.
 */
export class CoverageValidator {
  constructor(
    private llmProvider?: LLMProvider,
    private standingSetCatalog?: StandingSetCatalog,
    private stateMachine?: ContinuityStateMachine,
    private fullMeta?: FullMetadata,
  ) {}

  /**
   * Validates and patches an entire sequence (DirectorSequence or MovieSequence).
   */
  async validate<T extends DirectorSequence | MovieSequence>(
    sequence: T,
    options?: { sceneTransitionOut?: string },
  ): Promise<{ sequence: T; reports: SceneCoverageReport[] }> {
    const reports: SceneCoverageReport[] = [];
    const patchedScenes: any[] = [];

    for (let sceneIdx = 0; sceneIdx < sequence.scenes.length; sceneIdx++) {
      const scene = sequence.scenes[sceneIdx];
      const { scene: patchedScene, report } = await this.validateScene(
        scene as any,
        sequence.characters as any,
        (sequence.props || []) as any,
        options,
        sceneIdx,
        sequence.scenes.length,
      );
      patchedScenes.push(patchedScene);
      reports.push(report);
    }

    return {
      sequence: {
        ...sequence,
        scenes: patchedScenes,
      } as T,
      reports,
    };
  }

  /**
   * Validates and patches a single scene.
   */
  private async validateScene(
    scene: MovieScene,
    characters: MovieSequence['characters'],
    props: { id: string; prompt: string; reference_path?: string }[],
    options?: { sceneTransitionOut?: string },
    sceneIdx?: number,
    totalScenes?: number,
  ): Promise<{ scene: MovieScene; report: SceneCoverageReport }> {
    const originalShotsCount = scene.shots.length;
    const sceneLevelGaps: CoverageGap[] = [];
    const beatEntries: BeatCoverageEntry[] = [];
    let newShots: any[] = scene.shots.map(s => {
      const shotType = s.camera?.shot_type || (s as any).shot_type || 'MS';
      const camMovement = s.camera?.camera_movement || (s as any).camera_movement || 'static';
      return {
        ...s,
        shot_type: shotType,
        camera_movement: camMovement,
        camera: s.camera || {
          shot_type: shotType,
          focal_length_mm: (s as any).lens_mm || 35,
          aperture: (s as any).aperture || 'f/2.8',
          camera_movement: camMovement,
          angle: (s as any).angle || 'eye_level',
        },
      };
    });

    // Resolve the matching NSS structural scene(s) for this scene
    const sceneBeatIdHints = new Set<string>([
      ...((scene as any).beats || []).map((b: any) => b.beat_id).filter(Boolean),
      ...(scene.relational_blocking?.beats || []).map(b => b.beat_id).filter(Boolean),
      ...newShots.map(s => s.beat).filter(Boolean),
    ]);
    const matchedNssScenes = this.fullMeta?.scenes
      ? resolveMetaScenesForScene({ ...scene, shots: newShots }, sceneIdx ?? 0, this.fullMeta)
      : [];
    const matchedNssBeats = matchedNssScenes.flatMap(ms => ms.beats);
    const sceneSetZones = new Set<string>(
      matchedNssScenes.flatMap(ms => ms.set_zones || []).map(z => z.toLowerCase())
    );
    const sceneBeatProps = new Set<string>(
      matchedNssBeats.flatMap(b => b.props || []).map(p => p.toUpperCase())
    );

    // Helper: separate always-off-screen characters (voice_only/voiceover) from flashback_only characters.
    // On multi-scene sequences with dedicated 3D flashback sets, flashback_only characters participate on-camera
    // in scenes where they have blocking (either in continuity_state or NSS beat blocking).
    const alwaysOffScreenIds = new Set(
      characters
        .filter(c => ['voice_only', 'voiceover'].includes(String((c as any).presence || '').toLowerCase()))
        .map(c => c.id)
    );
    const flashbackOnlyIds = new Set(
      characters
        .filter(c => String((c as any).presence || '').toLowerCase() === 'flashback_only')
        .map(c => c.id)
    );
    const allOnScreenCharacterIds = characters
      .map(c => c.id)
      .filter(id => !alwaysOffScreenIds.has(id) && !flashbackOnlyIds.has(id));

    const blockedFlashbackIds = new Set<string>();
    if ((totalScenes ?? 1) > 1 && flashbackOnlyIds.size > 0) {
      const candidateBeatIds = new Set<string>([
        ...sceneBeatIdHints,
        ...matchedNssBeats.map(b => b.beat_id),
      ]);
      if (this.stateMachine) {
        for (const bid of candidateBeatIds) {
          const st = this.stateMachine.getState(bid);
          if (st) {
            for (const cid of st.actors.keys()) {
              if (flashbackOnlyIds.has(cid)) blockedFlashbackIds.add(cid);
            }
          }
        }
      }
      for (const nb of matchedNssBeats) {
        for (const blk of nb.blocking || []) {
          if (blk.character && flashbackOnlyIds.has(blk.character)) {
            blockedFlashbackIds.add(blk.character);
          }
        }
      }
    }

    const offScreenCharacterIds = new Set<string>([
      ...alwaysOffScreenIds,
      ...Array.from(flashbackOnlyIds).filter(id => !blockedFlashbackIds.has(id)),
    ]);
    const sceneEligibleIds = characters.map(c => c.id).filter(id => !offScreenCharacterIds.has(id));

    // In multi-scene sequences, scope characterIds to the characters actually present in this scene
    let characterIds = sceneEligibleIds;
    if ((totalScenes ?? 1) > 1) {
      const presentCharIds = new Set<string>(blockedFlashbackIds);
      const candidateBeatIds = new Set<string>([
        ...sceneBeatIdHints,
        ...matchedNssBeats.map(b => b.beat_id),
      ]);
      if (this.stateMachine) {
        for (const bid of candidateBeatIds) {
          const st = this.stateMachine.getState(bid);
          if (st) {
            for (const cid of st.actors.keys()) presentCharIds.add(cid);
          }
        }
      }
      for (const nb of matchedNssBeats) {
        const beatActors = this.stateMachine?.getState(nb.beat_id)?.actors;
        const actionText = (nb.action_blocks || []).join(' ');
        const blockedSet = new Set((nb.blocking || []).map(blk => blk.character).filter(Boolean));
        for (const blk of nb.blocking || []) {
          if (blk.character) presentCharIds.add(blk.character);
        }
        for (const dlg of nb.dialogue || []) {
          if (dlg.speaker_id && !(dlg as any).off_screen) presentCharIds.add(dlg.speaker_id);
        }
        for (const cid of nb.characters || []) {
          const cidDlgs = (nb.dialogue || []).filter(d => d.speaker_id === cid);
          const strictlyOffScreenInBeat =
            cidDlgs.length > 0 && cidDlgs.every(d => (d as any).off_screen === true);
          const inAction = new RegExp(`@${cid.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(actionText);
          if (beatActors?.has(cid) || blockedSet.has(cid) || inAction || (!strictlyOffScreenInBeat && !this.stateMachine)) {
            presentCharIds.add(cid);
          }
        }
      }
      for (const s of newShots) {
        if (s.dialogue?.speaker_id && !(s.dialogue as any)?.off_screen) presentCharIds.add(s.dialogue.speaker_id);
      }
      const scoped = sceneEligibleIds.filter(id => presentCharIds.has(id));
      if (scoped.length > 0) {
        characterIds = scoped;
      }
    }

    // Ensure non-INSERT on-screen dialogue shots that visually frame the speaker have subject === speaker_id
    for (const s of newShots) {
      const stUpper = (s.camera?.shot_type || s.shot_type || '').toUpperCase();
      if (
        s.dialogue?.speaker_id &&
        !(s.dialogue as any)?.off_screen &&
        characterIds.includes(s.dialogue.speaker_id) &&
        s.subject &&
        s.subject !== s.dialogue.speaker_id &&
        !stUpper.includes('INSERT')
      ) {
        const vdLower = (s.visual_details || '').toLowerCase();
        const speakerNorm = s.dialogue.speaker_id.toLowerCase().replace(/_/g, ' ');
        if (
          vdLower.includes(`of ${speakerNorm}`) ||
          vdLower.includes(`onto ${speakerNorm}`) ||
          vdLower.startsWith(speakerNorm)
        ) {
          s.subject = s.dialogue.speaker_id;
        }
      }
    }

    // -------------------------------------------------------------
    // Area 2 & 3 & 4 & 5: Beat-level and Character-level Coverage
    // -------------------------------------------------------------
    const beats = ((scene as any).beats && (scene as any).beats.length > 0)
      ? (scene as any).beats
      : (scene.relational_blocking?.beats && scene.relational_blocking.beats.length > 0)
        ? scene.relational_blocking.beats
        : (matchedNssScene?.beats && matchedNssScene.beats.length > 0)
          ? matchedNssScene.beats
          : [{ beat_id: newShots[0]?.beat || 'beat_1', description: 'Main beat', actors: [] }];

    const montageBeatIds = new Set<string>();
    for (const nb of matchedNssBeats) {
      if (nb?.directives?.mode === 'montage' && nb.beat_id) {
        montageBeatIds.add(nb.beat_id);
      }
    }
    for (const b of beats) {
      if (b?.beat_id && (b.mode === 'montage' || /\bmontage\b/i.test(String(b.description || '')))) {
        montageBeatIds.add(b.beat_id);
      }
    }

    const defaultFirstBeat = beats[0]?.beat_id || newShots[0]?.beat || 'beat_1';
    const defaultLastBeat = beats[beats.length - 1]?.beat_id || defaultFirstBeat;

    // -------------------------------------------------------------
    // Area 1: Complete version of the scene (Master shot coverage)
    // -------------------------------------------------------------
    // Geography first: the scene must OPEN on a wide that establishes the location and where the
    // characters are. A wide appearing later (e.g. a mid-scene re-establishing MWS) does not count —
    // LLM passes can relabel the screenplay's opening wide or front-load a prop insert, so this is
    // enforced deterministically here rather than only by prompt instructions.
    const isWideShotType = (s: MovieShot) => {
      const st = (s.camera.shot_type || '').toUpperCase();
      return st.includes('WS') || st.includes('EWS') || st.includes('MWS') || st.includes('WIDE') ||
        st === 'ESTABLISHING' || st === 'MASTER';
    };
    const hasWideMaster = newShots.some(isWideShotType);
    const opensWithWide = newShots.length > 0 && isWideShotType(newShots[0]);

    if (!opensWithWide) {
      const gap: CoverageGap = {
        category: 'complete_scene_version',
        description: hasWideMaster
          ? 'Scene does not open on an establishing wide (WS/MWS); its only wides come later, so the opening never shows the location geography and character positions.'
          : 'Scene lacks a wide master shot (WS/MWS) covering the overall space and blocking.',
        severity: 'critical',
      };
      sceneLevelGaps.push(gap);

      // Inject wide master shot at position 0
      const primarySpeaker = newShots.find(s => s.dialogue?.speaker_id)?.dialogue?.speaker_id || characterIds[0] || 'ACTOR';
      const masterVisualDetails = characterIds.length === 1
        ? `Establishing wide master shot of ${scene.situational_setup || 'the scene location'}, framing ${primarySpeaker} in the environment.`
        : `Establishing wide master shot of ${scene.situational_setup || 'the scene location'}. Shows all characters in spatial relation.`;
      const masterShot: MovieShot = {
        shot_id: 'shot_master_injected',
        beat: newShots[0]?.beat || defaultFirstBeat,
        visual_details: masterVisualDetails,
        camera: {
          shot_type: 'WS',
          focal_length_mm: 24,
          aperture: 'f/4.0',
          camera_movement: 'Static',
          angle: 'frontal',
        },
        blocking_anchor: 'room.center',
        target_duration_seconds: 5,
        director_priority: 'should',
        dramatic_intent: 'Wide master shot to protect the editor and anchor scene geography.',
      };
      newShots.unshift(masterShot);
      gap.injected_shot_id = masterShot.shot_id;
    }

    const insertShotForBeat = (shot: MovieShot, beatId: string) => {
      let insertIdx = -1;
      for (let i = newShots.length - 1; i >= 0; i--) {
        if (newShots[i].beat === beatId) {
          insertIdx = i + 1;
          break;
        }
      }
      if (insertIdx !== -1) {
        newShots.splice(insertIdx, 0, shot);
      } else {
        newShots.push(shot);
      }
    };

    // Track active speaker and listener reaction state to prevent self-reactions
    let lastSpeakerId: string | null = null;


    for (const beat of beats) {
      const beatShots = newShots.filter(s => s.beat === beat.beat_id || !s.beat);
      const beatGaps: CoverageGap[] = [];

      // Identify speaker and listeners for this beat
      const dialogueShots = beatShots.filter(s => s.dialogue);
      const speakerId = dialogueShots[0]?.dialogue?.speaker_id || null;
      if (speakerId) {
        lastSpeakerId = speakerId;
      }

      // Listeners must be OTHER characters present in the scene, never the speaker!
      const activeSpeaker = speakerId || lastSpeakerId;
      const listenerIds = characterIds.filter(id => id !== activeSpeaker);

      // Preferred shot for this beat
      const preferredShot = beatShots[0] || newShots[0];

      // Check 2a: Character coverage — Singles for on-screen speakers (skip set-free montage beats)
      if (speakerId && !offScreenCharacterIds.has(speakerId) && !montageBeatIds.has(beat.beat_id)) {
        const hasSingle = beatShots.some(
          s => s.subject === speakerId || s.dialogue?.speaker_id === speakerId
        );
        if (!hasSingle) {
          const gap: CoverageGap = {
            category: 'character_coverage',
            description: `Missing medium single or close-up for speaker ${speakerId}.`,
            severity: 'critical',
          };
          beatGaps.push(gap);

          const injectedSingle: MovieShot = {
            shot_id: `shot_single_${speakerId}_injected`,
            beat: beat.beat_id,
            visual_details: `Medium single shot of ${speakerId} speaking during beat ${beat.beat_id}.`,
            camera: {
              shot_type: 'MCU',
              focal_length_mm: 50,
              aperture: 'f/2.0',
              camera_movement: 'Static',
              angle: 'frontal',
            },
            blocking_anchor: speakerId,
            target_duration_seconds: 3,
            director_priority: 'should',
            dramatic_intent: `Provide clean single coverage for ${speakerId}.`,
          };
          insertShotForBeat(injectedSingle, beat.beat_id);
          gap.injected_shot_id = injectedSingle.shot_id;
        }
      }

      // Check 3: Overlapping action
      const movesInBeat = beat.actors?.some(a => a.zone) || false;
      const isMultiAngle = beatShots.length >= 2;
      if (movesInBeat && !isMultiAngle) {
        beatGaps.push({
          category: 'overlapping_action',
          description: `Action in beat ${beat.beat_id} is only covered in 1 shot size. Overlapping coverage recommended.`,
          severity: 'warning',
        });
      }

      beatEntries.push({
        beat_id: beat.beat_id,
        speaker_id: speakerId,
        listener_ids: listenerIds,
        action: beat.description || 'Character interaction',
        reaction: listenerIds.length > 0 ? `${listenerIds.join(', ')} listening` : 'No listeners',
        preferred_shot_id: preferredShot?.shot_id || 'shot_001',
        backup_shot_id: beatShots[1]?.shot_id || null,
        cutaway_shot_id: beatShots.find(s => s.camera.shot_type === 'INSERT')?.shot_id || null,
        gaps: beatGaps,
      });
    }

    // -------------------------------------------------------------
    // Area 2b: LLM-Scored Selective Reaction Injection
    // -------------------------------------------------------------
    // Strip stale/misplaced blanket reaction shots, then inject scored
    // reactions only where the listener has editorial stakes.
    // Uses LLM semantic matching instead of keyword heuristics.
    const sanitizedShots: MovieShot[] = [];

    // Build dialogue history incrementally (only lines seen so far)
    const characterDialogueHistory: Map<string, string[]> = new Map();

    // Identify the emotional turn beat from dramatic director (if tagged)
    const emotionalTurnBeat = newShots.find(s =>
      (s as any).is_emotional_turn || s.dramatic_intent?.toLowerCase().includes('emotional turn')
    )?.beat;

    // Track must-reaction count per beat for distribution cap
    const mustReactionsPerBeat = new Map<string, number>();

    for (let i = 0; i < newShots.length; i++) {
      const shot = newShots[i];

      // Strip existing blanket reaction shots or reaction shots targeting off-screen (voice_only) or off-scene characters
      const isOffScreenSubject = Boolean(
        !shot.dialogue && shot.subject && offScreenCharacterIds.has(shot.subject)
      );
      const isOffSceneCharacter = Boolean(
        (totalScenes ?? 1) > 1 &&
        !shot.dialogue &&
        shot.subject &&
        allOnScreenCharacterIds.includes(shot.subject) &&
        !characterIds.includes(shot.subject)
      );
      const isCoarseReaction = !shot.dialogue && (
        isOffScreenSubject ||
        isOffSceneCharacter ||
        shot.visual_details?.includes('listening and processing') ||
        shot.visual_details?.includes('Clean reaction shot') ||
        shot.dramatic_intent?.includes('silent emotional reaction')
      );
      if (isCoarseReaction) {
        continue;
      }

      sanitizedShots.push(shot);

      // Score and selectively inject reactions after dialogue shots (skip set-free montage shots/beats)
      if (shot.dialogue && shot.dialogue.speaker_id && !(shot as any).is_montage && !montageBeatIds.has(shot.beat || defaultFirstBeat)) {
        const speaker = shot.dialogue.speaker_id;
        const dialogueText = shot.dialogue.text || '';
        const listeners = characterIds.filter(id => id !== speaker);
        const beatId = shot.beat || defaultFirstBeat;

        type ScoredReaction = { listener: string; score: number; rationale: string; reasons: string[] };
        let scoredListeners: ScoredReaction[] = [];

        if (listeners.length === 0) {
          const history = characterDialogueHistory.get(speaker) || [];
          history.push(dialogueText);
          characterDialogueHistory.set(speaker, history);
          continue;
        }

        if (this.llmProvider) {
          // LLM-based semantic scoring
          try {
            const listenerHistoryBlock = listeners.map(l => {
              const history = characterDialogueHistory.get(l) || [];
              return `${l}: ${history.length > 0 ? history.map(h => `"${h}"`).join(' | ') : 'No prior dialogue yet'}`;
            }).join('\n');

            const prompt = `Score how important it is to show each listener's reaction to this dialogue line.

Speaker: ${speaker}
Line: "${dialogueText}"
Beat: ${beatId}
Is emotional turn beat: ${beatId === emotionalTurnBeat ? 'YES' : 'no'}

Listener dialogue history (lines spoken BEFORE this moment):
${listenerHistoryBlock}

Score 0-10 based on dramatic stakes.
RULES:
- Only cite 'contradicts_prior_claim' if the listener has actually spoken a prior line that this dialogue contradicts.
- Only cite 'accusation_or_threat' if the speaker is genuinely accusing or threatening the listener.
- 'directly_addressed' means the speaker names or directs speech at that listener.
- 'emotional_turn' only if this is the scene's emotional turning point.
- 'reveals_information' if the speaker reveals something that changes the listener's situation.
- 'listener_implicated' if what's said implicates the listener in wrongdoing.`;

            const result = await this.llmProvider.generateObject(
              prompt,
              ReactionScoreSchema,
              'You are a film editor scoring reaction shot priority. Be precise about dramatic stakes.',
            );

            scoredListeners = result.reactions.map(r => ({
              listener: r.listener,
              score: r.score,
              rationale: r.rationale,
              reasons: r.reasons,
            }));
          } catch (e) {
            // Fallback to deterministic scoring on LLM failure
            scoredListeners = this.deterministicReactionScore(
              speaker, dialogueText, listeners, characterDialogueHistory, beatId, emotionalTurnBeat, newShots, i,
            );
          }
        } else {
          // Deterministic fallback (no LLM available)
          scoredListeners = this.deterministicReactionScore(
            speaker, dialogueText, listeners, characterDialogueHistory, beatId, emotionalTurnBeat, newShots, i,
          );
        }

        // Distribution cap & reaction prioritization:
        // Sort by score descending, take ONLY the single top listener with score >= 5 (max 1 reaction per dialogue shot)
        scoredListeners.sort((a, b) => b.score - a.score);
        const topListener = scoredListeners.find(r => r.score >= 5);

        if (topListener) {
          const { listener, score, rationale, reasons } = topListener;

          let priority: 'must' | 'should' = score >= 8 ? 'must' : 'should';
          const currentMustCount = mustReactionsPerBeat.get(beatId) || 0;
          if (priority === 'must' && currentMustCount >= 1) {
            priority = 'should';
          }
          if (priority === 'must') {
            mustReactionsPerBeat.set(beatId, currentMustCount + 1);
          }

          const shotType = score >= 8 ? 'CU' : 'MCU';
          const lensMm = score >= 8 ? 85 : 50;
          const isHighStakesReaction =
            score >= 8 ||
            reasons.some((r) =>
              ['contradicts_prior_claim', 'accusation_or_threat', 'listener_implicated'].includes(r),
            ) ||
            ['pivot', 'climax'].includes(((shot as any).dramatic_role || '').toLowerCase());

          const reactionVisualDetails = isHighStakesReaction
            ? `Tight reaction ${shotType === 'CU' ? 'close-up' : 'medium close-up'} on ${listener}: their casual composure stiffens and freezes mid-motion as ${speaker}'s words land, eyes locked in guarded silent tension without any casual sipping, swirling, or idle movement.`
            : `Reaction ${shotType === 'CU' ? 'close-up' : 'medium close-up'} of ${listener} processing ${speaker}'s words.`;

          const injectedReaction: MovieShot = {
            shot_id: `shot_reaction_${listener}_injected`,
            beat: beatId,
            visual_details: reactionVisualDetails,
            camera: {
              shot_type: shotType,
              focal_length_mm: lensMm,
              aperture: 'f/2.0',
              camera_movement: 'Static',
              angle: '3q_frontal_left',
            },
            blocking_anchor: listener,
            subject: listener,
            dramatic_role: 'reaction',
            target_duration_seconds: score >= 8 ? 3.0 : 2.5,
            director_priority: priority,
            dramatic_intent: `Scored reaction (stakes=${score}): ${rationale}`,
          };
          if (isHighStakesReaction) {
            (injectedReaction as any).power_status = 'cornered';
          }
          (injectedReaction as any).reaction_stakes = `stakes=${score}: ${reasons.join(', ')}. ${rationale}`;
          sanitizedShots.push(injectedReaction);
        }

        // Update dialogue history AFTER processing this shot (incremental)
        const history = characterDialogueHistory.get(speaker) || [];
        history.push(dialogueText);
        characterDialogueHistory.set(speaker, history);
      }
    }

    // -------------------------------------------------------------
    // Area 2c: LLM-Based Conspirator Two-Shot Injection
    // -------------------------------------------------------------
    if (this.llmProvider && characterIds.length >= 2) {
      try {
        const dialoguePerCharacter = characterIds.map(c => {
          const lines = characterDialogueHistory.get(c) || [];
          return `${c}: ${lines.length > 0 ? lines.map(l => `"${l}"`).join(' | ') : 'No dialogue'}`;
        }).join('\n');

        const prompt = `Classify the dramatic relationship between each pair of characters based on their dialogue in this scene.

Characters: ${characterIds.join(', ')}
Dialogue history per character:
${dialoguePerCharacter}

RULES:
- 'conspirators': BOTH characters actively protect each other or share a guilty secret. They corroborate each other's stories to hide something.
- 'witness_cites': One character cites the other as a witness or authority, but they are NOT co-conspirators.
- 'adversarial': One character confronts, interrogates, or accuses the other.
- 'neutral': No meaningful dramatic relationship in this scene.

Only classify pairs where both characters have dialogue.`;

        const result = await this.llmProvider.generateObject(
          prompt,
          RelationshipClassificationSchema,
          'You are a script analyst classifying character relationships. Be precise.',
        );

        const injectedTwoShots = new Set<string>();
        for (const pair of result.pairs) {
          if (pair.relationship !== 'conspirators' || pair.confidence < 0.7) continue;
          const pairKey = [pair.character_a, pair.character_b].sort().join('+');
          if (injectedTwoShots.has(pairKey)) continue;
          injectedTwoShots.add(pairKey);

          const turnBeat = emotionalTurnBeat || defaultLastBeat;
          const twoShot: MovieShot = {
            shot_id: `shot_2s_${pair.character_a}_${pair.character_b}_injected`,
            beat: turnBeat,
            visual_details: `Two-shot of ${pair.character_a} and ${pair.character_b} exchanging a glance — ${pair.rationale}.`,
            camera: {
              shot_type: '2S',
              focal_length_mm: 50,
              aperture: 'f/2.0',
              camera_movement: 'Static',
              angle: 'frontal',
            },
            blocking_anchor: pair.character_a,
            subject: `${pair.character_a}+${pair.character_b}`,
            target_duration_seconds: 2.5,
            director_priority: 'should',
            dramatic_intent: `Conspirator two-shot: ${pair.rationale}`,
          };
          (twoShot as any).reaction_stakes = `conspirator_pair: ${pair.rationale}`;
          let lastTurnIdx = -1;
          for (let idx = sanitizedShots.length - 1; idx >= 0; idx--) {
            if (sanitizedShots[idx].beat === turnBeat) {
              lastTurnIdx = idx;
              break;
            }
          }
          if (lastTurnIdx !== -1) {
            sanitizedShots.splice(lastTurnIdx + 1, 0, twoShot);
          } else {
            sanitizedShots.push(twoShot);
          }
        }
      } catch (e) {
        // No conspirator injection on LLM failure — safe default
      }
    }

    newShots.length = 0;
    newShots.push(...sanitizedShots);





    // -------------------------------------------------------------
    // Area 6: Entrance & Exit Threshold Coverage (Editor Options)
    // -------------------------------------------------------------
    const entranceKeywords = /\b(enters|walks in|steps in|stepping inside|arrives at door|doorway|threshold|opens door|holds door)\b/i;
    for (let i = 0; i < newShots.length; i++) {
      const shot = newShots[i];
      const st = (shot.camera?.shot_type || '').toUpperCase();
      if (st.includes('INSERT') || st === 'ECU') continue;
      const desc = shot.visual_details || '';
      if (entranceKeywords.test(desc)) {
        const charId =
          characterIds.find(c => desc.toUpperCase().includes(c)) ||
          characterIds.find(c => c.toUpperCase() === (shot.subject || '').toUpperCase());
        if (!charId) continue;

        // Check if there is an explicit entrance option shot (e.g. crossing threshold / holding door)
        const hasThresholdOption = newShots.some((s, idx) => {
          if (idx === i) return false;
          const details = s.visual_details || '';
          return details.toLowerCase().includes('door') || details.toLowerCase().includes('threshold') || details.toLowerCase().includes('enters');
        });

        if (!hasThresholdOption) {
          const entranceOptionShot: MovieShot = {
            shot_id: `shot_entrance_${charId}_injected`,
            beat: shot.beat || defaultFirstBeat,
            visual_details: `Wide threshold shot of ${charId} entering through the door threshold, with assisting character holding or observing at the entryway. Gives editor entrance choices.`,
            camera: {
              shot_type: 'MWS',
              focal_length_mm: 35,
              aperture: 'f/2.8',
              camera_movement: 'Pan or Static',
              angle: 'frontal',
            },
            blocking_anchor: 'door_zone',
            subject: charId,
            target_duration_seconds: 3.5,
            director_priority: 'should',
            dramatic_intent: `Provide editor threshold entrance options for ${charId}.`,
          };
          newShots.splice(i, 0, entranceOptionShot);
          i++; // Shift index after injection
        }
      }
    }

    // -------------------------------------------------------------
    // Area 7: Positional Continuity & Movement Transition Coverage (Anti-Teleportation)
    // -------------------------------------------------------------
    // Track location zones of subjects across consecutive shots (fallback when stateMachine is absent;
    // when stateMachine is present, Area 11 handles beat blocking transitions deterministically).
    if (!this.stateMachine) {
      for (let i = 0; i < newShots.length - 1; i++) {
        const currentShot = newShots[i];
        const nextShot = newShots[i + 1];

        const cDesc = (currentShot.visual_details || '').toLowerCase();
        const nDesc = (nextShot.visual_details || '').toLowerCase();

        // Extract zone hints
        const zoneKeywords = ['door', 'entrance', 'sofa', 'armchair', 'counter', 'kitchen', 'bed', 'window', 'table'];
        const cZone = zoneKeywords.find(z => cDesc.includes(z));
        const nZone = zoneKeywords.find(z => nDesc.includes(z));

        const sameSubject = currentShot.subject && nextShot.subject && currentShot.subject === nextShot.subject;
        const isCharSubject = Boolean(
          currentShot.subject && characterIds.some(c => c.toUpperCase() === currentShot.subject!.toUpperCase())
        );

        // If same subject jumps from zone A to zone B without movement description in between
        if (sameSubject && isCharSubject && cZone && nZone && cZone !== nZone) {
          const hasTransition = cDesc.includes('walk') || cDesc.includes('move') || cDesc.includes('pacing') || nDesc.includes('walk') || nDesc.includes('move') || nDesc.includes('arrives');
          if (!hasTransition) {
            const moveTransitionShot: MovieShot = {
              shot_id: `shot_move_transition_${currentShot.subject}_injected`,
              beat: currentShot.beat || defaultFirstBeat,
              visual_details: `Tracking movement shot of ${currentShot.subject} walking across the room from the ${cZone} area towards the ${nZone} area.`,
              camera: {
                shot_type: 'MWS',
                focal_length_mm: 35,
                aperture: 'f/2.8',
                camera_movement: 'Tracking Pan',
                angle: 'profile_right',
              },
              blocking_anchor: currentShot.subject!,
              subject: currentShot.subject!,
              target_duration_seconds: 3.5,
              director_priority: 'must',
              dramatic_intent: `Prevent spatial teleportation by capturing ${currentShot.subject}'s physical transition from ${cZone} to ${nZone}.`,
            };
            newShots.splice(i + 1, 0, moveTransitionShot);
            i++; // Shift index after injection
          }
        }
      }
    }

    // -------------------------------------------------------------
    // Area 8: Complete Movement Coverage (Start -> Tracking -> Arrival)
    // -------------------------------------------------------------
    const arrivalKeywords = /\b(stops pacing|arrives at|pauses at|sits down at|reaches the)\b/i;
    for (let i = 0; i < newShots.length; i++) {
      const shot = newShots[i];
      const st = (shot.camera?.shot_type || '').toUpperCase();
      if (st.includes('INSERT') || st === 'ECU') continue;
      const desc = shot.visual_details || '';
      if (arrivalKeywords.test(desc)) {
        const prevDesc = i > 0 ? (newShots[i - 1].visual_details || '').toLowerCase() : '';
        const hasStartOrPacing = prevDesc.includes('walk') || prevDesc.includes('start') || prevDesc.includes('pacing') || prevDesc.includes('move');

        if (!hasStartOrPacing) {
          const charMatch =
            characterIds.find(c => desc.toUpperCase().includes(c)) ||
            characterIds.find(c => c.toUpperCase() === (shot.subject || '').toUpperCase());
          if (!charMatch) continue;
          const moveStartShot: MovieShot = {
            shot_id: `shot_move_start_${charMatch}_injected`,
            beat: shot.beat || defaultFirstBeat,
            visual_details: `Tracking shot of ${charMatch} starting to move and pace across the room before arriving at destination.`,
            camera: {
              shot_type: 'MS',
              focal_length_mm: 50,
              aperture: 'f/2.8',
              camera_movement: 'Slow Dolly',
              angle: '3q_frontal_left',
            },
            blocking_anchor: charMatch,
            subject: charMatch,
            target_duration_seconds: 3.0,
            director_priority: 'should',
            dramatic_intent: `Provide complete movement coverage showing the start of ${charMatch}'s physical move.`,
          };
          newShots.splice(i, 0, moveStartShot);
          i++; // Shift index
        }
      }
    }


    // -------------------------------------------------------------
    // Area 10: Interacted & Pointed-At Prop Insert Coverage
    // Only trigger on active physical manipulation (excluding passive gaze/gestures or negated "without touching")
    // and verify via ContinuityStateMachine that the actor is in the prop's zone or holding the prop.
    // -------------------------------------------------------------
    const propInteractionRegex = /(?<!-)\b(touch|touches|touching|point|points|pointing|pick|picks|picking|hold|holds|holding|pour|pours|pouring|open|opens|opening|inspect|inspects|inspecting|tap|taps|tapping|reach|reaches|reaching)\b(?!-)/i;
    const motifPropIds = new Set<string>([
      ...(this.fullMeta?.motifs || []).map(m => String(m.id || '').trim().toUpperCase()).filter(Boolean),
      ...props.filter((p: any) => p?.is_motif === true).map(p => String(p.id || '').trim().toUpperCase()).filter(Boolean),
    ]);
    // Derive prop keywords from the scene's actual placed prop registry (excluding set-free montage motifs)
    const GENERIC_PROP_TOKENS = new Set([
      'brass', 'silver', 'gold', 'golden', 'dark', 'light', 'black', 'white',
      'red', 'blue', 'green', 'pink', 'brown', 'leather', 'paper', 'glass',
      'wooden', 'wood', 'metal', 'steel', 'plastic', 'small', 'large', 'old',
      'new', 'folded', 'framed', 'vintage', 'heavy', 'thin', 'clean', 'creased',
      'formal', 'personal', 'room', 'desk', 'table', 'wall', 'hand', 'side',
      'open', 'closed',
    ]);
    const makeWordRegex = (kw: string): RegExp =>
      new RegExp(`(?<!-)\\b${kw.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b(?!-)`, 'i');
    const knownPropKeywords = props
      .filter((p: any) => !p?.is_motif && !motifPropIds.has(String(p?.id || '').trim().toUpperCase()))
      .map(p => {
        const idLower = p.id.toLowerCase();
        const idWords = idLower.replace(/_/g, ' ');
        const fullPatterns = [makeWordRegex(idLower), makeWordRegex(idWords)];
        const tokens = Array.from(new Set(idWords.split(' ').filter(w => w.length >= 3)));
        const nonGenericTokens = tokens.filter(w => !GENERIC_PROP_TOKENS.has(w));
        const tokenPatterns = tokens.map(t => ({
          token: t,
          generic: GENERIC_PROP_TOKENS.has(t),
          rx: makeWordRegex(t),
        }));
        const matches = (text: string): boolean => {
          if (fullPatterns.some(rx => rx.test(text))) return true;
          if (tokens.length < 2) return false;
          const matched = tokenPatterns.filter(tp => tp.rx.test(text));
          if (nonGenericTokens.length >= 2) {
            return matched.filter(tp => !tp.generic).length >= 2;
          }
          return matched.length >= 2 && matched.some(tp => !tp.generic);
        };
        return { id: p.id, matches };
      });

    for (let i = 0; i < newShots.length; i++) {
      const shot = newShots[i];
      if ((shot as any).is_montage) continue;
      const stUpper = (shot.camera?.shot_type || '').toUpperCase();
      if (stUpper.includes('INSERT') || stUpper === 'ECU') continue;
      // Match only physical interactions described in visual_details (not spoken words in dialogue.text)
      // Strip negated phrases like "without touching" before testing
      const desc = `${shot.visual_details || ''}`.replace(/\bwithout\s+(?:ever\s+)?(?:touching|holding|picking|opening|reaching)\b/gi, '');

      if (propInteractionRegex.test(desc)) {
        // Find registered props mentioned in this interaction shot, prioritizing props other than the shot's primary subject
        const subjUpper = (shot.subject || '').trim().toUpperCase();
        const matchedPropEntries = knownPropKeywords
          .filter(p => p.matches(desc))
          .sort((a, b) => Number(a.id.toUpperCase() === subjUpper) - Number(b.id.toUpperCase() === subjUpper));
        for (const matchedPropEntry of matchedPropEntries) {
          const propName = matchedPropEntry.id;
          // Scope prop inserts to the current scene's standing set zones when known
          if (sceneSetZones.size > 0 && this.stateMachine && shot.beat) {
            const beatState = this.stateMachine.getState(shot.beat);
            const propState = beatState
              ? (beatState.props instanceof Map
                  ? beatState.props.get(propName.toUpperCase()) || beatState.props.get(propName)
                  : (beatState.props as any)?.[propName.toUpperCase()] || (beatState.props as any)?.[propName])
              : undefined;
            const loc = String(propState?.location || '').trim().toLowerCase();
            if (
              loc &&
              !loc.startsWith('held_by:') &&
              loc !== 'surface' &&
              !sceneSetZones.has(loc) &&
              !sceneBeatProps.has(propName.toUpperCase())
            ) {
              continue;
            }
          }
          // Skip unplaced character-held personal props (covered via MCU/MS on the holder, not INSERT).
          const isHeldPersonalProp = (() => {
            if (this.stateMachine && shot.beat) {
              const beatState = this.stateMachine.getState(shot.beat);
              const propState = beatState
                ? (beatState.props instanceof Map
                    ? beatState.props.get(propName.toUpperCase()) || beatState.props.get(propName)
                    : (beatState.props as any)?.[propName.toUpperCase()] || (beatState.props as any)?.[propName])
                : undefined;
              if (propState?.location && /^held_by:/i.test(propState.location)) {
                return true;
              }
            }
            return Boolean(this.stateMachine?.isPropHeld(propName));
          })();
          if (isHeldPersonalProp) {
            continue;
          }

          const subjCharMatch = characterIds.find(c => c.toUpperCase() === (shot.subject || '').toUpperCase());
          let holderFromState: string | undefined;
          if (this.stateMachine && shot.beat) {
            const bState = this.stateMachine.getState(shot.beat);
            if (bState) {
              const pState =
                bState.props instanceof Map
                  ? bState.props.get(propName.toUpperCase()) || bState.props.get(propName)
                  : (bState.props as any)?.[propName.toUpperCase()] || (bState.props as any)?.[propName];
              if (pState?.location && /^held_by:/i.test(pState.location)) {
                const rawHolder = pState.location.replace(/^held_by:/i, '').trim();
                holderFromState = characterIds.find(c => c.toUpperCase() === rawHolder.toUpperCase()) || rawHolder;
              }
              if (!holderFromState && bState.actors) {
                const actorEntries: any[] =
                  bState.actors instanceof Map
                    ? Array.from(bState.actors.values())
                    : Object.values(bState.actors as any);
                const holdingActor = actorEntries.find(a =>
                  Array.isArray(a?.props_held) &&
                  a.props_held.some((p: string) => String(p).toUpperCase() === propName.toUpperCase())
                );
                if (holdingActor?.character_id) {
                  const rawHolder = String(holdingActor.character_id);
                  holderFromState = characterIds.find(c => c.toUpperCase() === rawHolder.toUpperCase()) || rawHolder;
                }
              }
            }
          }
          const charMatch =
            characterIds.find(c => new RegExp(`\\b${c.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(desc)) ||
            subjCharMatch ||
            holderFromState;

          // Check spatial/held proximity in ContinuityStateMachine if available
          let canPhysicallyInteract = true;
          if (charMatch && this.stateMachine && shot.beat) {
            const beatState = this.stateMachine.getState(shot.beat);
            if (beatState) {
              const actorState =
                beatState.actors instanceof Map
                  ? beatState.actors.get(charMatch.toUpperCase()) || beatState.actors.get(charMatch)
                  : (beatState.actors as any)?.[charMatch.toUpperCase()] || (beatState.actors as any)?.[charMatch];
              const propState =
                beatState.props instanceof Map
                  ? beatState.props.get(propName.toUpperCase()) || beatState.props.get(propName)
                  : (beatState.props as any)?.[propName.toUpperCase()] || (beatState.props as any)?.[propName];
              if (actorState && propState) {
                const isHeldByActor =
                  (actorState.props_held || []).some((p: string) => p.toUpperCase() === propName.toUpperCase()) ||
                  propState.location.toUpperCase() === `HELD_BY:${charMatch.toUpperCase()}`;
                const isSameZone =
                  !propState.location.startsWith('held_by:') &&
                  actorState.zone &&
                  actorState.zone.toLowerCase() === propState.location.toLowerCase();
                if (!isHeldByActor && !isSameZone) {
                  canPhysicallyInteract = false;
                }
              }
            }
          }

          // Check if an explicit close-up insert or ECU shot already exists in this beat or within 2 shots
          const nearbyShots = newShots.filter((s, idx) =>
            (s.beat && s.beat === shot.beat) || (idx >= Math.max(0, i - 1) && idx <= Math.min(newShots.length - 1, i + 2))
          );
          const hasPropInsert = nearbyShots.some(s => {
            const st = (s.camera.shot_type || '').toUpperCase();
            const isInsertType = /\b(INSERT|ECU)\b/i.test(st);
            return isInsertType && (s.subject?.toUpperCase().includes(propName.toUpperCase()) || s.visual_details?.toUpperCase().includes(propName.toUpperCase()));
          });


          if (!hasPropInsert && canPhysicallyInteract) {
            const propLabel = propName.toLowerCase().replace(/_/g, ' ');
            const propInsertShot: MovieShot = {
              shot_id: `shot_prop_insert_${propName}_injected`,
              beat: shot.beat || defaultFirstBeat,
              visual_details: `Close-up insert detail shot of ${propLabel} resting in position.`,
              camera: {
                shot_type: 'INSERT',
                focal_length_mm: 85,
                aperture: 'f/2.0',
                camera_movement: 'Static',
                angle: 'close_up_detail',
              },
              blocking_anchor: propName,
              subject: propName,
              target_duration_seconds: 2.0,
              director_priority: 'should',
              dramatic_intent: `Establish story-critical physical state of ${propLabel}.`,
            };
            // Insert immediately after the shot that triggered the match
            newShots.splice(i + 1, 0, propInsertShot);
            i++; // Shift index after insertion
            break;
          }
        }
      }
    }


    // -------------------------------------------------------------
    // Area 5: Repair Material (Inserts / Cutaways)
    // -------------------------------------------------------------

    const hasInsert = newShots.some(s => {
      const st = (s.camera.shot_type || '').toUpperCase();
      return st.includes('INSERT') || st === 'ECU' || (!s.dialogue?.text && s.dramatic_role === 'reaction');
    });
    if (!hasInsert && (totalScenes ?? 1) <= 3) {
      const gap: CoverageGap = {
        category: 'repair_material',
        description: 'Scene lacks insert or cutaway coverage to conceal potential edits.',
        severity: 'warning',
      };
      sceneLevelGaps.push(gap);

      const injectedInsert: MovieShot = {
        shot_id: 'shot_insert_injected',
        beat: defaultFirstBeat,
        visual_details: 'Insert cutaway of story-relevant prop or environmental detail.',
        camera: {
          shot_type: 'INSERT',
          focal_length_mm: 85,
          aperture: 'f/2.8',
          camera_movement: 'Static',
          angle: 'overhead',
        },
        blocking_anchor: newShots[0]?.blocking_anchor || 'room.center',
        target_duration_seconds: 2,
        director_priority: 'could',
        dramatic_intent: 'Editorial repair material / insert cutaway.',
      };
      insertShotForBeat(injectedInsert, defaultFirstBeat);
      gap.injected_shot_id = injectedInsert.shot_id;
    }

    // -------------------------------------------------------------
    // Optional LLM Pass: Refine backup/cutaway fields and subjective notes
    // -------------------------------------------------------------
    let directorTest: DirectorCoverageTest = {
      can_play_continuously: hasWideMaster,
      every_important_line_covered: beatEntries.every(b => !b.gaps.some(g => g.category === 'character_coverage')),
      listener_reactions_present: beatEntries.every(b => !b.gaps.some(g => g.description.includes('reaction'))),
      actions_multi_angle: beatEntries.every(b => !b.gaps.some(g => g.category === 'overlapping_action')),
      can_shorten: true,
      can_adjust_pauses: true,
      can_change_perspective: true,
      continuity_concealable: hasInsert,
      transitions_covered: true,
      audio_clean: true,
    };

    if (this.llmProvider) {
      try {
        const prompt = `Review this scene's shot list and evaluate editorial coverage:
Scene ID: ${scene.scene_id}
Shots: ${JSON.stringify(newShots.map(s => ({ id: s.shot_id, beat: s.beat, type: s.camera.shot_type, dialogue: s.dialogue })), null, 2)}
Beats: ${JSON.stringify(beats, null, 2)}`;

        const llmEval = await this.llmProvider.generateObject(
          prompt,
          LLMEvalSchema,
          'You are a senior film editor evaluating scene coverage.'
        );

        if (llmEval?.evaluations) {
          for (const ev of llmEval.evaluations) {
            const bEntry = beatEntries.find(b => b.beat_id === ev.beat_id);
            if (bEntry) {
              if (ev.backup_shot_id) bEntry.backup_shot_id = ev.backup_shot_id;
              if (ev.cutaway_shot_id) bEntry.cutaway_shot_id = ev.cutaway_shot_id;
              if (ev.action) bEntry.action = ev.action;
              if (ev.reaction) bEntry.reaction = ev.reaction;
            }
          }
        }
        if (llmEval?.director_test_eval) {
          directorTest = {
            ...directorTest,
            ...llmEval.director_test_eval,
          };
        }
      } catch (e) {
        // Fallback to rule-based evaluation if LLM call fails
      }
    }

    // -------------------------------------------------------------
    // Area 9: Deterministic Timeline Sequence Sanitizer & Re-Orderer
    // -------------------------------------------------------------
    let currentSpeaker: string | null = null;
    for (let i = 0; i < newShots.length; i++) {
      const shot = newShots[i];
      if (shot.dialogue && shot.dialogue.speaker_id) {
        currentSpeaker = shot.dialogue.speaker_id;
      } else if (currentSpeaker && (!shot.dialogue || !shot.dialogue.text)) {
        const details = shot.visual_details || '';
        const intent = shot.dramatic_intent || '';
        if (details.includes('processing') || details.includes('listening') || intent.includes('emotional reaction')) {
          if (shot.subject === currentSpeaker) {
            const alternateListener = characterIds.find(c => c !== currentSpeaker);
            if (alternateListener) {
              shot.subject = alternateListener;
              shot.blocking_anchor = alternateListener;
              shot.visual_details = `Reaction close-up of ${alternateListener} processing ${currentSpeaker}'s words.`;
              shot.dramatic_intent = `Scored reaction of listener ${alternateListener} to ${currentSpeaker}.`;
            }
          } else if (shot.subject) {
            shot.visual_details = `Reaction close-up of ${shot.subject} processing ${currentSpeaker}'s words.`;
            shot.dramatic_intent = `Scored reaction of listener ${shot.subject} to ${currentSpeaker}.`;
          }
        }
      }
    }

    // -------------------------------------------------------------
    // Area 11: Re-establishing Wides After Blocking Changes
    // -------------------------------------------------------------
    if (this.stateMachine) {
      const processedBeats = new Set<string>();
      for (let i = 0; i < newShots.length; i++) {
        const shot = newShots[i];
        const beatId = shot.beat;
        if (!beatId || processedBeats.has(beatId)) continue;
        processedBeats.add(beatId);

        if (this.stateMachine.didBlockingChange(beatId)) {
          const state = this.stateMachine.getState(beatId);
          const prevBeatId = i > 0 ? newShots[i - 1].beat : undefined;
          const prevState = prevBeatId ? this.stateMachine.getState(prevBeatId) : undefined;
          const movingActors = state
            ? Array.from(state.actors.values()).filter(a => {
                const prevZone = prevState?.actors.get(a.character_id)?.zone;
                const explicitStart =
                  a.start_zone && a.zone && a.start_zone.toLowerCase() !== a.zone.toLowerCase()
                    ? a.start_zone
                    : undefined;
                const startZone = explicitStart || prevZone || a.start_zone;
                return Boolean(startZone && a.zone && startZone.toLowerCase() !== a.zone.toLowerCase());
              })
            : [];
          const compoundPostureActors = movingActors.filter(a => {
            const prevPosture = prevState?.actors.get(a.character_id)?.posture;
            return Boolean(
              prevPosture &&
              a.posture &&
              prevPosture.toLowerCase() === 'seated' &&
              a.posture.toLowerCase() === 'standing'
            );
          });

          // If an actor changes BOTH posture (seated -> standing) and zone, stage 1 of the movement
          // happens at the end of the preceding shot (rising in place at start_zone) and stage 2 (walking
          // into the new zone) happens in this beat's opening wide shot, unless the preceding shot is a
          // tight CU/ECU or dialogue shot and this beat will open with its own wide re-establishing shot.
          const prevShot = i > 0 ? newShots[i - 1] : undefined;
          const prevSt = (prevShot?.camera?.shot_type || '').toUpperCase();
          const prevIsTightOrDialogue =
            prevSt === 'CU' || prevSt === 'ECU' || Boolean(prevShot?.dialogue?.text);
          if (compoundPostureActors.length > 0 && prevShot && !prevIsTightOrDialogue) {
            prevShot.end_beat = beatId;
          } else if (movingActors.length > 0 && prevBeatId) {
            // For pure cross-zone walks (without a posture change), stage the walk on the opening wide/MWS
            // re-establishing shot of the new beat rather than on a tight MS/MCU/CU dialogue shot where
            // a 160° camera rotation leaves zero background overlap across frames.
            for (let k = 0; k < i; k++) {
              const candidate = newShots[k];
              if (candidate.beat === prevBeatId && candidate.end_beat === beatId) {
                const st = (candidate.camera?.shot_type || '').toUpperCase();
                const isWide = st.includes('WS') || st.includes('MWS') || st.includes('EWS');
                if (!isWide) {
                  delete candidate.end_beat;
                  if (candidate.camera) {
                    candidate.camera.camera_movement = 'Static';
                  }
                  if (candidate.dramatic_role === 'beat_transition' && candidate.dialogue) {
                    candidate.dramatic_role = 'dialogue_core';
                  }
                }
              }
            }
          }

          // Check if a wide already exists for this beat (if actors move across zones, the opening
          // shot of the beat must be a non-dialogue wide/MWS so the walk transition precedes dialogue).
          const beatShots = newShots.filter(s => s.beat === beatId);
          const firstBeatShot = beatShots[0];
          const firstSt = (firstBeatShot?.camera?.shot_type || '').toUpperCase();
          const firstHasDialogue = Boolean(
            firstBeatShot?.dialogue?.text && firstBeatShot.dialogue.text.trim().length > 0
          );
          const firstIsExplicitBeatTransition =
            firstBeatShot?.dramatic_role === 'beat_transition' ||
            ((firstBeatShot?.camera?.camera_movement || 'static').trim().toLowerCase() !== 'static' &&
              (firstBeatShot?.camera?.camera_movement || '').trim().toLowerCase() !== 'none');
          const firstIsWide =
            Boolean(firstBeatShot) &&
            (firstSt.includes('WS') || firstSt.includes('MWS') || firstSt.includes('EWS'));
          const hasWide = movingActors.length > 0
            ? (firstIsWide && (!firstHasDialogue || firstIsExplicitBeatTransition))
            : beatShots.some(s => {
                const st = (s.camera.shot_type || '').toUpperCase();
                return st.includes('WS') || st.includes('MWS') || st.includes('EWS');
              });

          if (!hasWide) {
            const actorPositions = state
              ? Array.from(state.actors.values()).map(a => `${a.character_id} at ${a.zone}`).join(', ')
              : 'updated positions';
            const movementDesc = movingActors.length > 0
              ? `Re-establishing wide shot as ${movingActors.map(a => `${a.character_id} walks into position at ${a.zone}`).join(' and ')} (${actorPositions}).`
              : `Re-establishing wide shot showing new spatial arrangement: ${actorPositions}.`;

            const reEstablishShot: MovieShot = {
              shot_id: `shot_reestablish_${beatId}_injected`,
              beat: beatId,
              visual_details: movementDesc,
              camera: {
                shot_type: 'MWS',
                focal_length_mm: 28,
                aperture: 'f/4.0',
                camera_movement: movingActors.length > 0 ? 'pan_left' : 'Static',
                angle: 'frontal',
              },
              blocking_anchor: 'room.center',
              target_duration_seconds: movingActors.length > 0 ? 6.0 : 3.5,
              director_priority: 'should',
              dramatic_intent: `Re-orient the audience after blocking change in ${beatId}.`,
            };
            // Place AT THE START of this beat so the spatial/movement transition
            // precedes close coverage at the new zone
            newShots.splice(i, 0, reEstablishShot);
            i++; // Skip past injected shot

            // Since the injected wide shot at the start of beatId now executes the cross-room walk,
            // strip redundant beat_transition role, self-referencing end_beat, and tracking pans
            // from subsequent non-wide shots in this beat where the actor has already arrived.
            if (movingActors.length > 0) {
              for (const bShot of beatShots) {
                const st = (bShot.camera?.shot_type || '').toUpperCase();
                const isWide = st.includes('WS') || st.includes('MWS') || st.includes('EWS');
                if (!isWide) {
                  if (bShot.end_beat === beatId) {
                    delete bShot.end_beat;
                  }
                  const camMove = (bShot.camera?.camera_movement || '').toLowerCase();
                  if (
                    bShot.dramatic_role === 'beat_transition' &&
                    (camMove.includes('pan_') || camMove.includes('track_'))
                  ) {
                    bShot.camera.camera_movement = 'Static';
                  }
                  if (bShot.dramatic_role === 'beat_transition') {
                    bShot.dramatic_role = bShot.dialogue ? 'dialogue_core' : 'reaction';
                  }
                }
              }
            }
          } else if (movingActors.length > 0) {
            const firstWide = beatShots.find(s => {
              const st = (s.camera.shot_type || '').toUpperCase();
              return st.includes('WS') || st.includes('MWS') || st.includes('EWS');
            });
            if (firstWide && (!firstWide.camera.camera_movement || firstWide.camera.camera_movement.toLowerCase() === 'static')) {
              firstWide.camera.camera_movement = 'pan_left';
            }
          }
        }
      }
    }

    // -------------------------------------------------------------
    // Area 12: Scored OTS Pairs — First-Axis-Beat + Emotional Turn Only
    // -------------------------------------------------------------
    // Instead of injecting OTS pairs for every beat, only inject for:
    // (a) The first beat where a character pair has their first dialogue exchange
    // (b) The emotional turn beat (where stakes peak)
    // Max 1 OTS pair per scene per axis.
    if (this.stateMachine) {
      const axisPairsInjected = new Set<string>();

      // Find the emotional turn beat
      const emotionalTurnBeat = newShots.find(s =>
        (s as any).is_emotional_turn || s.dramatic_intent?.toLowerCase().includes('emotional turn')
      )?.beat;

      // Collect per-axis: first beat with dialogue, emotional turn beat
      const axisBeats = new Map<string, { firstDialogueBeat: string | null; emotionalTurnBeat: string | null; actor_a: string; actor_b: string }>();

      for (const beat of beats) {
        const state = this.stateMachine.getState(beat.beat_id);
        let axis = state?.axis_of_action;
        if (!axis && state && state.actors.size >= 2) {
          const onScreenActors = Array.from(state.actors.keys()).filter(
            id =>
              characterIds.includes(id) &&
              !offScreenCharacterIds.has(id) &&
              !this.stateMachine!.isOffScreenCharacter(id) &&
              newShots.some(
                s =>
                  s.beat === beat.beat_id &&
                  (s.subject === id || (s.dialogue?.speaker_id === id && !(s.dialogue as any)?.off_screen)),
              ),
          );
          if (onScreenActors.length >= 2) {
            axis = { actor_a: onScreenActors[0], actor_b: onScreenActors[1], a_side: 'south' };
          }
        }
        if (!axis) continue;

        const { actor_a, actor_b } = axis;
        if (!characterIds.includes(actor_a) || !characterIds.includes(actor_b)) continue;
        if (offScreenCharacterIds.has(actor_a) || offScreenCharacterIds.has(actor_b)) continue;
        if (this.stateMachine.isOffScreenCharacter(actor_a) || this.stateMachine.isOffScreenCharacter(actor_b)) continue;
        const pairKey = [actor_a, actor_b].sort().join('+');

        if (!axisBeats.has(pairKey)) {
          axisBeats.set(pairKey, { firstDialogueBeat: null, emotionalTurnBeat: null, actor_a, actor_b });
        }
        const entry = axisBeats.get(pairKey)!;

        // Check for dialogue in this beat
        const beatHasDialogue = newShots.some(
          s => s.beat === beat.beat_id && s.dialogue?.speaker_id
        );

        if (beatHasDialogue && !entry.firstDialogueBeat) {
          entry.firstDialogueBeat = beat.beat_id;
        }
        if (beat.beat_id === emotionalTurnBeat) {
          entry.emotionalTurnBeat = beat.beat_id;
        }
      }

      // Inject OTS pairs only for qualifying beats
      for (const [pairKey, entry] of axisBeats) {
        const qualifyingBeats = new Set<string>();
        if (entry.firstDialogueBeat) qualifyingBeats.add(entry.firstDialogueBeat);
        if (entry.emotionalTurnBeat && entry.emotionalTurnBeat !== entry.firstDialogueBeat) {
          qualifyingBeats.add(entry.emotionalTurnBeat);
        }

        for (const beatId of qualifyingBeats) {
          if (axisPairsInjected.has(`${pairKey}_${beatId}`)) continue;
          axisPairsInjected.add(`${pairKey}_${beatId}`);

          const { actor_a, actor_b } = entry;

          // Check existing OTS coverage for this beat
          const beatShots = newShots.filter(s => s.beat === beatId);

          // Skip tight OTS injection when characters are estranged across opposite sides of the room
          const beatState = this.stateMachine.getState(beatId);
          const zoneA = beatState?.actors.get(actor_a)?.zone?.toLowerCase() || '';
          const zoneB = beatState?.actors.get(actor_b)?.zone?.toLowerCase() || '';
          const isEstrangedBeat =
            beatShots.some(s => (s as any).spatial_tension === 'estranged') ||
            (Boolean(zoneA && zoneB && zoneA !== zoneB) &&
              (/archway|door|entry|threshold/.test(zoneA) !== /archway|door|entry|threshold/.test(zoneB)));
          if (isEstrangedBeat) continue;

          const hasOtsA = beatShots.some(s =>
            (s.camera.shot_type || '').toUpperCase().includes('OTS') && s.subject === actor_a
          );
          const hasOtsB = beatShots.some(s =>
            (s.camera.shot_type || '').toUpperCase().includes('OTS') && s.subject === actor_b
          );

          // Find insertion index: must be AFTER any opening WS/MWS/EWS or beat_transition walk shot in this beat
          const firstBeatIdx = newShots.findIndex(s => s.beat === beatId);
          if (firstBeatIdx === -1) continue;
          let insertIdx = firstBeatIdx;
          while (insertIdx < newShots.length && newShots[insertIdx].beat === beatId) {
            const candidate = newShots[insertIdx];
            const st = (candidate.camera.shot_type || '').toUpperCase();
            const move = (candidate.camera.camera_movement || 'static').toLowerCase();
            const isOpeningWideOrWalk =
              st.includes('WS') ||
              st.includes('MWS') ||
              st.includes('EWS') ||
              candidate.dramatic_role === 'beat_transition' ||
              move !== 'static';
            if (isOpeningWideOrWalk && insertIdx === firstBeatIdx) {
              insertIdx++;
            } else {
              break;
            }
          }

          if (!hasOtsA && characterIds.includes(actor_a)) {
            const otsShot: MovieShot = {
              shot_id: `shot_ots_${actor_a}_${beatId}_injected`,
              beat: beatId,
              visual_details: `Over-the-shoulder shot from behind ${actor_b}, framing ${actor_a}.`,
              camera: {
                shot_type: 'OTS',
                focal_length_mm: 50,
                aperture: 'f/2.0',
                camera_movement: 'Static',
                angle: '3q_frontal_left',
              },
              blocking_anchor: actor_a,
              subject: actor_a,
              target_duration_seconds: 3.0,
              director_priority: 'should',
              dramatic_intent: `Establishing OTS coverage for ${actor_a}<->${actor_b} dialogue axis.`,
            };
            newShots.splice(insertIdx, 0, otsShot);
          }

          if (!hasOtsB && characterIds.includes(actor_b)) {
            const otsShot: MovieShot = {
              shot_id: `shot_ots_${actor_b}_${beatId}_injected`,
              beat: beatId,
              visual_details: `Over-the-shoulder shot from behind ${actor_a}, framing ${actor_b}.`,
              camera: {
                shot_type: 'OTS',
                focal_length_mm: 50,
                aperture: 'f/2.0',
                camera_movement: 'Static',
                angle: '3q_frontal_right',
              },
              blocking_anchor: actor_b,
              subject: actor_b,
              target_duration_seconds: 3.0,
              director_priority: 'should',
              dramatic_intent: `Establishing OTS coverage for ${actor_a}<->${actor_b} dialogue axis.`,
            };
            newShots.splice(insertIdx, 0, otsShot);
          }
        }
      }
    }


    // -------------------------------------------------------------
    // Area 14: Beat Completeness — Dropped Beat Recovery
    // -------------------------------------------------------------
    const beatOrderIndex = new Map<string, number>();
    beats.forEach((b: any, idx: number) => beatOrderIndex.set(b.beat_id, idx));

    for (let bIdx = 0; bIdx < beats.length; bIdx++) {
      const beat = beats[bIdx];
      const beatShots = newShots.filter(s => s.beat === beat.beat_id);
      if (beatShots.length === 0) {
        sceneLevelGaps.push({
          category: 'character_coverage',
          description: `Beat "${beat.beat_id}" has zero shots — entire beat dropped.`,
          severity: 'critical',
        });

        const recoveryShot: MovieShot = {
          shot_id: `shot_recovery_${beat.beat_id}_injected`,
          beat: beat.beat_id,
          visual_details: `Coverage for dropped beat: ${beat.description || 'Action beat'}.`,
          camera: {
            shot_type: bIdx === 0 ? 'WS' : 'MS',
            focal_length_mm: bIdx === 0 ? 28 : 50,
            aperture: 'f/2.8',
            camera_movement: 'Static',
            angle: 'frontal',
          },
          blocking_anchor: 'room.center',
          target_duration_seconds: 3.0,
          director_priority: 'must',
          dramatic_intent: `Recover dropped beat "${beat.beat_id}".`,
        };

        // Insert in chronological beat order rather than always appending to the end of the movie
        let insertAt = newShots.length;
        for (let sIdx = 0; sIdx < newShots.length; sIdx++) {
          const shotBeatIdx = beatOrderIndex.get(newShots[sIdx].beat || '');
          if (shotBeatIdx !== undefined && shotBeatIdx > bIdx) {
            insertAt = sIdx;
            break;
          }
        }
        newShots.splice(insertAt, 0, recoveryShot);
      }
    }

    // -------------------------------------------------------------
    // Area 16: Action Line & Blocking Gesture Coverage Enforcement
    // Extracts @CHARACTER/$PROP action lines, INSERT/CLOSE ON directives,
    // and blocking gesture tags from the NSS metadata. Checks that each
    // has ≥1 corresponding shot. Injects coverage shots for any gaps.
    // Resolves IDs to prompt text for clean visual_details.
    // -------------------------------------------------------------
    if (this.fullMeta) {
      // Build prop ID → prompt text lookup
      const propPromptMap = new Map<string, string>();
      for (const p of props) {
        propPromptMap.set(p.id, p.prompt);
        propPromptMap.set(p.id.toLowerCase(), p.prompt);
      }

      // Helper: resolve a raw ID to readable text
      const resolveId = (rawId: string): string => {
        const prompt = propPromptMap.get(rawId) || propPromptMap.get(rawId.toUpperCase());
        if (prompt) return prompt;
        // Character IDs: DR_VALENTINE → Dr. Valentine
        return rawId.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
      };

      // Helper: check if an existing shot already covers a (beat, subject, shot_type) tuple
      const hasCoverage = (beatId: string, subjectId: string, shotType: string): boolean => {
        return newShots.some(s =>
          s.beat === beatId &&
          (s.subject === subjectId || s.blocking_anchor === subjectId) &&
          (s.camera.shot_type || '').toUpperCase() === shotType.toUpperCase()
        );
      };

      // Helper: remap NSS beat ID to a known scene beat ID
      // If the NSS beat exists in the scene's beats, use it directly.
      // Otherwise, fall back to the last known beat.
      const knownBeatIdSet = new Set(beats.map(b => b.beat_id));
      const remapBeat = (nssBeatId: string): string => {
        if (knownBeatIdSet.has(nssBeatId)) return nssBeatId;
        // Fall back to the last known beat
        const lastBeat = defaultLastBeat;
        return lastBeat;
      };

      if (matchedNssBeats.length > 0) {
        for (const nssBeat of matchedNssBeats) {
          // --- 16a: Action line coverage ---
          for (const actionLine of nssBeat.action_blocks) {
            const directiveMatch = actionLine.match(/^\s*(?:>\s*)?(?:INSERT\s+SHOT|CLOSE\s+ON|ANGLE\s+ON)\b/i);
            const charMatch = actionLine.match(/@([A-Z][A-Z0-9_]*)/);
            const propMatches = actionLine.match(/\$([A-Z][A-Z0-9_]*)/g);

            if (directiveMatch || (charMatch && propMatches)) {
              // Check if any existing shot covers this action line
              const coveredByShot = newShots.some(s => {
                const shotText = `${s.visual_details || ''} ${s.dramatic_intent || ''}`.toLowerCase();
                if (directiveMatch) {
                  const st = (s.camera.shot_type || '').toUpperCase();
                  if (s.beat === nssBeat.beat_id && (st === 'INSERT' || st === 'ECU')) return true;
                }
                if (charMatch) {
                  const charId = charMatch[1];
                  if (!shotText.includes(charId.toLowerCase().replace(/_/g, ' '))) return false;
                  if (propMatches) {
                    return propMatches.some(pm => {
                      const propId = pm.slice(1);
                      const propText = propPromptMap.get(propId)?.toLowerCase() || propId.toLowerCase().replace(/_/g, ' ');
                      return shotText.includes(propText) || shotText.includes(propId.toLowerCase().replace(/_/g, ' '));
                    });
                  }
                  return true;
                }
                return false;
              });

              if (!coveredByShot) {
                const charId = charMatch?.[1] || 'CHARACTER';
                const propId = propMatches?.[0]?.slice(1);
                const subjectId = propId || charId;
                const shotType = (directiveMatch || propId) ? 'INSERT' : 'MS';

                // Skip if (beat, subject, shot_type) already exists
                if (hasCoverage(nssBeat.beat_id, subjectId, shotType)) continue;

                const charReadable = resolveId(charId);
                const propReadable = propId ? resolveId(propId) : undefined;

                // Build clean visual_details from resolved names
                let visualDetails: string;
                if (directiveMatch && propReadable) {
                  visualDetails = `Close-up detail shot of ${propReadable}.`;
                } else if (propReadable) {
                  visualDetails = `${charReadable} interacts with ${propReadable}.`;
                } else {
                  visualDetails = `${charReadable} in action.`;
                }

                const gap: CoverageGap = {
                  category: 'character_coverage',
                  description: `Uncovered action line in beat ${nssBeat.beat_id}: "${actionLine.substring(0, 80)}"`,
                  severity: 'critical',
                };
                sceneLevelGaps.push(gap);

                const coverageShot: MovieShot = {
                  shot_id: `shot_action_${nssBeat.beat_id}_${subjectId}_injected`,
                  beat: remapBeat(nssBeat.beat_id),
                  visual_details: visualDetails,
                  camera: {
                    shot_type: shotType,
                    focal_length_mm: shotType === 'INSERT' ? 85 : 50,
                    aperture: 'f/2.0',
                    camera_movement: 'Static',
                    angle: 'frontal',
                  },
                  blocking_anchor: subjectId,
                  subject: subjectId,
                  target_duration_seconds: shotType === 'INSERT' ? 2.5 : 3.0,
                  director_priority: 'must',
                  dramatic_intent: `Action line coverage for beat ${nssBeat.beat_id}: ${charReadable}${propReadable ? ' with ' + propReadable : ''}.`,
                };
                insertShotForBeat(coverageShot, remapBeat(nssBeat.beat_id));
                gap.injected_shot_id = coverageShot.shot_id;
                console.log(`    📎 Area 16a: Injected action-line coverage: ${visualDetails.substring(0, 60)}`);
              }
            }
          }

          // --- 16b: Blocking gesture coverage ---
          // Extract meaningful gestures from beat.blocking[].action
          if (nssBeat.blocking) {
            for (const blk of nssBeat.blocking) {
              if (!blk.action) continue;
              const gesture = blk.action;
              // Skip generic postures, only cover meaningful dramatic gestures
              const meaningfulGestures = ['dropping_paper', 'dropping', 'pointing', 'confronting', 'shattering', 'collapsing'];
              const isSignificant = meaningfulGestures.some(g => gesture.toLowerCase().includes(g));
              if (!isSignificant) continue;

              // Check if any existing shot covers this gesture
              const gestureLower = gesture.toLowerCase().replace(/_/g, ' ');
              const charLower = blk.character.toLowerCase().replace(/_/g, ' ');
              const coveredByShot = newShots.some(s => {
                const shotText = `${s.visual_details || ''}`.toLowerCase();
                return s.beat === nssBeat.beat_id &&
                  shotText.includes(charLower) &&
                  (shotText.includes(gestureLower) || shotText.includes(gesture.replace(/_/g, ' ')));
              });

              if (!coveredByShot) {
                const shotType = gesture.includes('dropping') ? 'INSERT' : 'CU';
                if (hasCoverage(nssBeat.beat_id, blk.character, shotType)) continue;

                const charReadable = resolveId(blk.character);
                const gestureReadable = gesture.replace(/_/g, ' ');

                // Derive target character from the beat's other actors
                let targetContext = '';
                if (this.stateMachine) {
                  const beatState = this.stateMachine.getState(nssBeat.beat_id);
                  if (beatState) {
                    // Find other characters at or near the same zone, or just any other character
                    const others: string[] = [];
                    for (const [actorId, actorState] of beatState.actors) {
                      if (actorId !== blk.character) {
                        others.push(resolveId(actorId));
                      }
                    }
                    // Pick the most likely target: the one who is being spoken to / facing
                    if (others.length === 1) {
                      targetContext = ` ${others[0]}`;
                    } else if (others.length > 1) {
                      // Use the end_zone or face target if available
                      const endZone = blk.end_zone || blk.start_zone;
                      targetContext = ` ${others[0]}`; // Default to first other actor
                    }
                  }
                }
                const zoneContext = blk.start_zone ? ` at ${blk.start_zone.replace(/_/g, ' ')}` : '';
                const visualDetails = `${charReadable} ${gestureReadable}${targetContext}${zoneContext}.`;
                const gap: CoverageGap = {
                  category: 'character_coverage',
                  description: `Uncovered blocking gesture in beat ${nssBeat.beat_id}: ${blk.character} ${gesture}`,
                  severity: 'critical',
                };
                sceneLevelGaps.push(gap);

                const coverageShot: MovieShot = {
                  shot_id: `shot_gesture_${nssBeat.beat_id}_${blk.character}_injected`,
                  beat: remapBeat(nssBeat.beat_id),
                  visual_details: visualDetails,
                  camera: {
                    shot_type: shotType,
                    focal_length_mm: shotType === 'INSERT' ? 85 : 65,
                    aperture: 'f/2.0',
                    camera_movement: 'Static',
                    angle: 'frontal',
                  },
                  blocking_anchor: blk.character,
                  subject: blk.character,
                  target_duration_seconds: 2.5,
                  director_priority: 'must',
                  dramatic_intent: `Blocking gesture coverage: ${charReadable} ${gestureReadable}${targetContext}${zoneContext}.`,
                };
                insertShotForBeat(coverageShot, remapBeat(nssBeat.beat_id));
                gap.injected_shot_id = coverageShot.shot_id;
                console.log(`    📎 Area 16b: Injected blocking gesture coverage: ${charReadable} ${gestureReadable}${targetContext}`);
              }
            }
          }
        }
      }

      // -------------------------------------------------------------
      // Area 18: Dialogue Completeness Check
      // Every NSS dialogue line must appear in at least one shot.
      // Injects MCU dialogue shots (or comms-prop/listener reactions for off-screen speakers)
      // chronologically for any unmatched lines.
      // Runs inside the fullMeta block to access resolveId/remapBeat/insertShotForBeat.
      // -------------------------------------------------------------
      {
        const nssDialogue: { beat_id: string; speaker_id: string; text: string; off_screen: boolean }[] = [];
        for (const nssBeat of matchedNssBeats) {
          for (const dlg of (nssBeat.dialogue || [])) {
            if (dlg.text && dlg.speaker_id) {
              nssDialogue.push({
                beat_id: nssBeat.beat_id,
                speaker_id: dlg.speaker_id,
                text: dlg.text,
                off_screen: Boolean((dlg as any).off_screen),
              });
            }
          }
        }

        const normalizeFull = (text: string): string =>
          text.toLowerCase().replace(/[^a-z0-9\s]/g, ' ').replace(/\s+/g, ' ').trim();

        const matchesNorm = (shotNorm: string, nssNorm: string): boolean => {
          if (!nssNorm) return true;
          const needle = nssNorm.slice(0, Math.min(28, nssNorm.length)).trim();
          return (
            shotNorm === nssNorm ||
            shotNorm.includes(needle) ||
            (shotNorm.length >= 16 && nssNorm.includes(shotNorm))
          );
        };

        const findCoveringShotIdx = (nssNorm: string): number => {
          for (let si = 0; si < newShots.length; si++) {
            const s = newShots[si];
            if (!s.dialogue?.text) continue;
            const normA = normalizeFull(s.dialogue.text);
            if (matchesNorm(normA, nssNorm)) return si;
            // Also check consecutive shots by the same speaker (e.g., split monologue lines)
            const spkA = s.dialogue.speaker_id;
            if (spkA) {
              for (let sj = si + 1; sj < newShots.length; sj++) {
                const next = newShots[sj];
                if (!next.dialogue?.text) continue;
                if (next.dialogue.speaker_id !== spkA) break;
                const combined = `${normA} ${normalizeFull(next.dialogue.text)}`;
                if (matchesNorm(combined, nssNorm)) return sj;
                break;
              }
            }
          }
          return -1;
        };

        const resolveOffScreenVisualTarget = (
          beatId: string,
        ): { subject: string; shotType: 'INSERT' | 'MCU'; isCommsProp: boolean } => {
          const beatState = this.stateMachine?.getState(beatId);
          if (beatState?.props) {
            const propEntries =
              beatState.props instanceof Map
                ? Array.from(beatState.props.entries())
                : Object.entries(beatState.props as Record<string, any>);
            for (const [pid, pState] of propEntries) {
              if (!/PHONE|RADIO|INTERCOM|SPEAKER|WALKIE/i.test(pid)) continue;
              const loc = String((pState as any)?.location || '').trim().toLowerCase();
              const inScene =
                sceneSetZones.size === 0 ||
                loc === 'surface' ||
                loc.startsWith('held_by:') ||
                sceneSetZones.has(loc) ||
                sceneBeatProps.has(pid.toUpperCase());
              if (inScene) {
                return { subject: pid, shotType: 'INSERT', isCommsProp: true };
              }
            }
          }
          const actorOnCam = beatState?.actors
            ? Array.from(beatState.actors.keys()).find(id => characterIds.includes(id))
            : undefined;
          const listener = actorOnCam || characterIds[0] || 'room.center';
          return { subject: listener, shotType: 'MCU', isCommsProp: false };
        };

        const matchedShotIndices: Array<{ beat: string; shotIdx: number }> = [];
        let injectedCount = 0;

        for (const nssLine of nssDialogue) {
          const nssNorm = normalizeFull(nssLine.text);
          const mappedBeat = remapBeat(nssLine.beat_id);
          const coveredIdx = findCoveringShotIdx(nssNorm);
          if (coveredIdx !== -1) {
            matchedShotIndices.push({ beat: mappedBeat, shotIdx: coveredIdx });
            continue;
          }

          const charReadable = resolveId(nssLine.speaker_id);
          const isOffScreenSpeaker =
            offScreenCharacterIds.has(nssLine.speaker_id) || nssLine.off_screen === true;

          let dialogueShot: MovieShot;
          if (isOffScreenSpeaker) {
            const target = resolveOffScreenVisualTarget(nssLine.beat_id);
            const targetReadable = target.subject === 'room.center' ? 'the room' : resolveId(target.subject);
            const visualDetails = target.isCommsProp
              ? `Close-up on ${targetReadable} as ${charReadable}'s voice comes over the line.`
              : `${targetReadable} listens silently as ${charReadable}'s voice plays off-screen.`;
            dialogueShot = {
              shot_id: `shot_dialogue_${nssLine.beat_id}_${nssLine.speaker_id}_injected`,
              beat: mappedBeat,
              visual_details: visualDetails,
              camera: {
                shot_type: target.shotType,
                focal_length_mm: target.isCommsProp ? 85 : 50,
                aperture: 'f/2.0',
                camera_movement: 'Static',
                angle: target.isCommsProp ? 'close_up_detail' : 'eye_level',
              },
              blocking_anchor: target.subject,
              subject: target.subject,
              dialogue: {
                speaker_id: nssLine.speaker_id,
                text: nssLine.text,
                emotion: 'neutral',
                off_screen: true,
              },
              target_duration_seconds: Math.max(3, nssLine.text.length / 15),
              director_priority: 'must',
              dramatic_intent: `Off-screen dialogue coverage: line not present in any existing shot.`,
            };
          } else {
            let stateDesc = '';
            if (this.stateMachine) {
              const actorState = this.stateMachine.getState(nssLine.beat_id)?.actors.get(nssLine.speaker_id);
              if (actorState) {
                stateDesc = `, ${actorState.posture} at ${actorState.zone.replace(/_/g, ' ')}`;
              }
            }
            dialogueShot = {
              shot_id: `shot_dialogue_${nssLine.beat_id}_${nssLine.speaker_id}_injected`,
              beat: mappedBeat,
              visual_details: `${charReadable}${stateDesc}, delivering dialogue.`,
              camera: {
                shot_type: 'MCU',
                focal_length_mm: 50,
                aperture: 'f/2.0',
                camera_movement: 'Static',
                angle: 'eye_level',
              },
              subject: nssLine.speaker_id,
              dialogue: {
                speaker_id: nssLine.speaker_id,
                text: nssLine.text,
                emotion: 'neutral',
              },
              target_duration_seconds: Math.max(3, nssLine.text.length / 15),
              director_priority: 'must',
              dramatic_intent: `Dialogue coverage: line not present in any existing shot.`,
            };
          }

          // Insert chronologically after the nearest preceding covered line in the same beat
          let prevShotIdx = -1;
          for (let m = matchedShotIndices.length - 1; m >= 0; m--) {
            if (matchedShotIndices[m].beat === mappedBeat) {
              prevShotIdx = matchedShotIndices[m].shotIdx;
              break;
            }
          }
          if (prevShotIdx !== -1) {
            const insertAt = prevShotIdx + 1;
            newShots.splice(insertAt, 0, dialogueShot);
            for (const entry of matchedShotIndices) {
              if (entry.shotIdx >= insertAt) entry.shotIdx++;
            }
            matchedShotIndices.push({ beat: mappedBeat, shotIdx: insertAt });
          } else {
            insertShotForBeat(dialogueShot, mappedBeat);
            const insertedIdx = newShots.indexOf(dialogueShot);
            if (insertedIdx !== -1) {
              for (const entry of matchedShotIndices) {
                if (entry.shotIdx >= insertedIdx) entry.shotIdx++;
              }
              matchedShotIndices.push({ beat: mappedBeat, shotIdx: insertedIdx });
            }
          }
          injectedCount++;
          console.log(`    📎 Area 18: Injected missing dialogue: ${charReadable}: "${nssLine.text.substring(0, 50)}..."`);
        }
        if (injectedCount > 0) {
          console.log(`    ✅ Area 18: Injected ${injectedCount} missing dialogue shot(s)`);
        }
      }
    }

    // -------------------------------------------------------------
    // Area 17: Shot Dedup by (beat, subject, shot_type)
    // Eliminates duplicate coverage from uncoordinated injection passes.
    // Keeps the shot with richer visual_details (longer text).
    // Protects any post-climax closing reaction shot after the final dialogue line.
    // -------------------------------------------------------------
    {
      let lastDlgIdxBeforeDedup = -1;
      for (let i = 0; i < newShots.length; i++) {
        if (newShots[i].dialogue?.text) lastDlgIdxBeforeDedup = i;
      }

      const seen = new Map<string, number>(); // key → index of kept shot
      const toRemove = new Set<number>();
      for (let i = 0; i < newShots.length; i++) {
        const s = newShots[i];
        const isPostFinalDialogue = lastDlgIdxBeforeDedup !== -1 && i > lastDlgIdxBeforeDedup;
        const key = `${isPostFinalDialogue ? 'post_final_dlg' : s.beat}|${s.subject || ''}|${(s.camera.shot_type || '').toUpperCase()}`;
        const existingIdx = seen.get(key);
        if (existingIdx !== undefined) {
          const existing = newShots[existingIdx];
          // Never remove a shot carrying a distinct dialogue line
          const existingHasDialogue = !!existing.dialogue?.text;
          const currentHasDialogue = !!s.dialogue?.text;
          if (existingHasDialogue && currentHasDialogue) {
            const normExisting = existing.dialogue!.text.toLowerCase().replace(/[^a-z0-9]/g, '').slice(0, 30);
            const normCurrent = s.dialogue!.text.toLowerCase().replace(/[^a-z0-9]/g, '').slice(0, 30);
            if (normExisting !== normCurrent) {
              seen.set(key, i);
              continue;
            }
          }
          const isInjected = (shot: MovieShot): boolean => shot.shot_id.includes('_injected');
          const isLocalDuplicate = Math.abs(i - existingIdx) <= 2;
          if (existingHasDialogue && !currentHasDialogue) {
            // Keep existing (has dialogue), remove current only if injected or adjacent
            if (isInjected(s) || isLocalDuplicate) {
              toRemove.add(i);
            } else {
              seen.set(key, i);
            }
          } else if (!existingHasDialogue && currentHasDialogue) {
            // Keep current (has dialogue), remove existing only if injected or adjacent
            if (isInjected(existing) || isLocalDuplicate) {
              toRemove.add(existingIdx);
            }
            seen.set(key, i);
          } else {
            // Neither or both have identical dialogue — dedup only injected or local duplicates
            if (existingHasDialogue && currentHasDialogue) {
              const existingLen = (existing.visual_details || '').length;
              const currentLen = (s.visual_details || '').length;
              if (currentLen > existingLen) {
                toRemove.add(existingIdx);
                seen.set(key, i);
              } else {
                toRemove.add(i);
              }
            } else if (isInjected(existing) || isInjected(s) || isLocalDuplicate) {
              const existingLen = (existing.visual_details || '').length;
              const currentLen = (s.visual_details || '').length;
              if (currentLen > existingLen) {
                toRemove.add(existingIdx);
                seen.set(key, i);
              } else {
                toRemove.add(i);
              }
            } else {
              seen.set(key, i);
            }
          }
        } else {
          seen.set(key, i);
        }
      }
      if (toRemove.size > 0) {
        const beforeCount = newShots.length;
        newShots = newShots.filter((_, idx) => !toRemove.has(idx));
        console.log(`    🔀 Area 17: Dedup removed ${beforeCount - newShots.length} duplicate shots (by beat+subject+type)`);
      }
    }

    // Stage 2: Semantic dedup across different shot_types at same (beat, subject)
    {
      let lastDlgIdxStage2 = -1;
      for (let i = 0; i < newShots.length; i++) {
        if (newShots[i].dialogue?.text) lastDlgIdxStage2 = i;
      }

      const toRemoveSemantic = new Set<number>();

      // Group shots by (beat, subject), keeping post-final-dialogue shots in their own group
      const groups = new Map<string, number[]>();
      for (let i = 0; i < newShots.length; i++) {
        const s = newShots[i];
        const isPostFinalDialogue = lastDlgIdxStage2 !== -1 && i > lastDlgIdxStage2;
        const key = `${isPostFinalDialogue ? 'post_final_dlg' : s.beat}|${s.subject || ''}`;
        const arr = groups.get(key) || [];
        arr.push(i);
        groups.set(key, arr);
      }

      for (const [_key, indices] of groups) {
        if (indices.length < 2) continue;

        // Reaction dedup: if multiple non-dialogue shots at same (beat, subject),
        // and one is an injected template reaction, drop it in favor of the richer LLM-generated version.
        // Never dedup shots with dialogue text.
        const isTemplateReaction = (s: MovieShot): boolean => {
          if (s.dialogue?.text) return false; // Protect dialogue shots
          if (s.shot_id.includes('_reaction_')) return true;
          const vd = (s.visual_details || '').toLowerCase();
          return (
            (vd.includes('reaction close-up') || vd.includes('reaction medium close-up')) &&
            ((vd.includes('processing') && vd.includes("'s words")) || vd.includes("'s words land"))
          );
        };

        const templateIndices = indices.filter(i => isTemplateReaction(newShots[i]));
        const richIndices = indices.filter(i => !isTemplateReaction(newShots[i]) && !newShots[i].dialogue);

        // If there are both template reactions and richer non-dialogue shots for the same subject,
        // drop the templates
        if (templateIndices.length > 0 && richIndices.length > 0) {
          for (const ti of templateIndices) {
            toRemoveSemantic.add(ti);
          }
        }

        // Insert/ECU dedup: if multiple non-dialogue INSERT or ECU shots at same (beat, subject), keep the richest / highest-priority one
        const insertIndices = indices.filter(i => {
          if (newShots[i].dialogue?.text) return false; // Never drop dialogue-bearing INSERT/ECU shots
          const st = (newShots[i].camera.shot_type || '').toUpperCase();
          return st === 'INSERT' || st === 'ECU';
        });
        if (insertIndices.length > 1) {
          const isTemplateInsert = (s: MovieShot): boolean =>
            s.shot_id.includes('_prop_insert_') ||
            (s.visual_details || '').startsWith('Insert close-up shot of ') ||
            (s.dramatic_intent || '').startsWith('Provide clean detail insert coverage of ');
          // Prefer non-template / 'must' priority / longer visual_details
          const sorted = [...insertIndices].sort((a, b) => {
            const aTmpl = isTemplateInsert(newShots[a]) ? 1 : 0;
            const bTmpl = isTemplateInsert(newShots[b]) ? 1 : 0;
            if (aTmpl !== bTmpl) return aTmpl - bTmpl;
            const aMust = newShots[a].director_priority === 'must' ? 1 : 0;
            const bMust = newShots[b].director_priority === 'must' ? 1 : 0;
            if (aMust !== bMust) return bMust - aMust;
            return (newShots[b].visual_details || '').length - (newShots[a].visual_details || '').length;
          });
          for (let j = 1; j < sorted.length; j++) {
            toRemoveSemantic.add(sorted[j]);
          }
        }

        // Gesture dedup: if an injected gesture shot overlaps with an LLM shot
        // that describes the same action verb, drop the injected one
        const gestureIndices = indices.filter(i =>
          newShots[i].shot_id.includes('_gesture_')
        );
        const nonGestureIndices = indices.filter(i =>
          !newShots[i].shot_id.includes('_gesture_') && !newShots[i].shot_id.includes('_action_')
        );
        if (gestureIndices.length > 0 && nonGestureIndices.length > 0) {
          for (const gi of gestureIndices) {
            const gestureVd = (newShots[gi].visual_details || '').toLowerCase();
            // Check if any non-gesture shot covers the same action
            const actionVerbs = ['pointing', 'confronting', 'dropping', 'shattering', 'collapsing'];
            const gestureVerb = actionVerbs.find(v => gestureVd.includes(v));
            if (gestureVerb) {
              const coveredByLLM = nonGestureIndices.some(ni =>
                (newShots[ni].visual_details || '').toLowerCase().includes(gestureVerb)
              );
              if (coveredByLLM) {
                toRemoveSemantic.add(gi);
              }
            }
          }
        }
      }

      if (toRemoveSemantic.size > 0) {
        const beforeCount = newShots.length;
        newShots = newShots.filter((_, idx) => !toRemoveSemantic.has(idx));
        console.log(`    🔀 Area 17b: Semantic dedup removed ${beforeCount - newShots.length} duplicate shots (by beat+subject overlap)`);
      }

      // Stage 2b: Scene-wide template prop insert cap (at most 1 auto-injected template INSERT per prop across the scene)
      const seenTemplatePropInserts = new Set<string>();
      const duplicatePropInsertIndices = new Set<number>();
      for (let i = 0; i < newShots.length; i++) {
        const s = newShots[i];
        const st = (s.camera.shot_type || '').toUpperCase();
        if (st !== 'INSERT') continue;
        const isTemplate =
          s.shot_id.includes('_prop_insert_') ||
          (s.visual_details || '').startsWith('Insert close-up shot of ') ||
          (s.dramatic_intent || '').startsWith('Provide clean detail insert coverage of ');
        if (!isTemplate) continue;
        const propKey = (s.subject || s.blocking_anchor || '').toUpperCase();
        if (!propKey) continue;
        if (seenTemplatePropInserts.has(propKey)) {
          duplicatePropInsertIndices.add(i);
        } else {
          seenTemplatePropInserts.add(propKey);
        }
      }
      if (duplicatePropInsertIndices.size > 0) {
        newShots = newShots.filter((_, idx) => !duplicatePropInsertIndices.has(idx));
        console.log(`    🔀 Area 17c: Removed ${duplicatePropInsertIndices.size} redundant scene-wide template prop insert(s)`);
      }

      // Stage 3: Prune any orphaned template reaction shots whose referenced speaker
      // does not speak within the preceding 3 shots
      const orphanReactionIndices = new Set<number>();
      for (let i = 0; i < newShots.length; i++) {
        const s = newShots[i];
        if (s.dialogue?.text) continue;
        const match =
          (s.visual_details || '').match(/processing\s+([A-Z_a-z0-9]+)'s\s+words/i) ||
          (s.visual_details || '').match(/as\s+([A-Z_a-z0-9]+)'s\s+words\s+land/i);
        if (!match) continue;
        const refSpeaker = match[1].toUpperCase();
        const lookbackStart = Math.max(0, i - 3);
        let foundSpeaker = false;
        for (let j = lookbackStart; j < i; j++) {
          if (newShots[j].dialogue?.speaker_id?.toUpperCase() === refSpeaker) {
            foundSpeaker = true;
            break;
          }
        }
        if (!foundSpeaker) {
          orphanReactionIndices.add(i);
        }
      }
      if (orphanReactionIndices.size > 0) {
        newShots = newShots.filter((_, idx) => !orphanReactionIndices.has(idx));
      }
    }

    // -------------------------------------------------------------
    // Area 12b: Shot-Scale Progression Guard (Don't Peak Too Early on Tight Two-Shots)
    // If the final dialogue shot is a climactic 2S and an earlier dialogue shot in the second half
    // is also a 2S separated by isolated CU/MCU singles, convert the earlier 2S to an MCU single.
    // -------------------------------------------------------------
    {
      const dialogueIndices: number[] = [];
      for (let i = 0; i < newShots.length; i++) {
        if (newShots[i].dialogue?.text) dialogueIndices.push(i);
      }
      if (dialogueIndices.length >= 3) {
        const finalDlgIdx = dialogueIndices[dialogueIndices.length - 1];
        const finalDlgShot = newShots[finalDlgIdx];
        if ((finalDlgShot.camera.shot_type || '').toUpperCase() === '2S') {
          for (let dIdx = 0; dIdx < dialogueIndices.length - 1; dIdx++) {
            const shotIdx = dialogueIndices[dIdx];
            const candidate = newShots[shotIdx];
            const roleLower = ((candidate as any).dramatic_role || '').toLowerCase();
            if (roleLower === 'setup' || roleLower === 'establishing') continue;
            const hasInterveningSingles = dialogueIndices
              .slice(dIdx + 1, dialogueIndices.length - 1)
              .some((idx) => ['CU', 'MCU', 'ECU'].includes((newShots[idx].camera.shot_type || '').toUpperCase()));
            if ((candidate.camera.shot_type || '').toUpperCase() === '2S' && hasInterveningSingles) {
              const speaker = candidate.dialogue?.speaker_id || candidate.subject || 'CHARACTER';
              candidate.camera.shot_type = 'MCU';
              candidate.camera.focal_length_mm = 50;
              candidate.subject = speaker;
              if (candidate.visual_details) {
                candidate.visual_details = candidate.visual_details.replace(
                  /^(Tight\s+)?two-shot/i,
                  `Medium close-up on ${speaker}`,
                );
              }
            }
          }
        }
      }
    }

    // -------------------------------------------------------------
    // Area 12c: Visual Rhythm — Dirty OTS Relief & Motivated 3D Camera Motion Contrast
    // 1) Breaks runs of 4+ consecutive isolated clean singles (MCU/CU) between two on-screen
    //    partners in non-estranged beats by upgrading every 4th exchange shot to a dirty 50mm OTS.
    // 2) Prevents 100%-static multi-shot scenes by assigning 3D-keyframed slow_dolly_in / pan_*
    //    on pivot/transition shots (~18-25% cap), while leaving the trailing closing hold Static.
    // -------------------------------------------------------------
    {
      const onScreenSet = new Set(
        characterIds.filter(c => !offScreenCharacterIds.has(c) && !this.stateMachine?.isOffScreenCharacter(c)),
      );
      let consecutiveCleanSingles = 0;
      let runBeatId = '';
      const runPartners = new Set<string>();

      for (let i = 0; i < newShots.length - 1; i++) {
        const s = newShots[i];
        if ((s as any).is_montage || (s as any).sustained_take) {
          consecutiveCleanSingles = 0;
          runPartners.clear();
          continue;
        }
        const st = (s.camera?.shot_type || '').toUpperCase();
        const subj = String(s.subject || s.dialogue?.speaker_id || '').trim();
        const isOnScreenSingle =
          (st === 'MCU' || st === 'CU') &&
          Boolean(subj) &&
          onScreenSet.has(subj) &&
          !(s.dialogue as any)?.off_screen;

        if (!isOnScreenSingle || (s.beat || '') !== runBeatId) {
          runBeatId = s.beat || '';
          consecutiveCleanSingles = isOnScreenSingle ? 1 : 0;
          runPartners.clear();
          if (isOnScreenSingle) runPartners.add(subj);
          continue;
        }

        consecutiveCleanSingles++;
        runPartners.add(subj);

        if (consecutiveCleanSingles >= 4 && consecutiveCleanSingles % 4 === 0 && runPartners.size >= 2) {
          const beatState = runBeatId ? this.stateMachine?.getState(runBeatId) : undefined;
          const partner = Array.from(runPartners).find(p => p !== subj);
          const zoneA = (partner ? beatState?.actors.get(partner)?.zone : '')?.toLowerCase() || '';
          const zoneB = (beatState?.actors.get(subj)?.zone || '')?.toLowerCase() || '';
          const isEstranged =
            (s as any).spatial_tension === 'estranged' ||
            (Boolean(zoneA && zoneB && zoneA !== zoneB) &&
              (/archway|door|entry|threshold/.test(zoneA) !== /archway|door|entry|threshold/.test(zoneB)));
          if (!isEstranged && partner) {
            s.camera.shot_type = 'OTS';
            s.camera.focal_length_mm = 50;
            if (!s.camera.angle || s.camera.angle === 'frontal' || s.camera.angle === 'eye_level') {
              s.camera.angle = consecutiveCleanSingles % 8 === 0 ? '3q_frontal_right' : '3q_frontal_left';
            }
            if (s.visual_details && !/\bover[- ]the[- ]shoulder\b/i.test(s.visual_details)) {
              s.visual_details = `Over-the-shoulder from behind ${partner}, framing ${s.visual_details.charAt(0).toLowerCase()}${s.visual_details.slice(1)}`;
            }
          }
        }
      }

      // Motivated 3D camera motion contrast pass (Blender director_setup.py keyframes true 3D motion)
      const eligibleShots = newShots.filter(s => !(s as any).is_montage);
      const isStaticMove = (m?: string) => {
        const low = String(m || 'static').trim().toLowerCase();
        return !low || low === 'static' || low === 'none';
      };
      const currentMovedCount = eligibleShots.filter(s => !isStaticMove(s.camera?.camera_movement)).length;

      if (eligibleShots.length >= 6 && currentMovedCount / eligibleShots.length < 0.15) {
        const targetMoveBudget = Math.max(2, Math.min(5, Math.round(eligibleShots.length * 0.22)));
        let needed = Math.max(0, targetMoveBudget - currentMovedCount);

        // 1) Cross-zone / wide transitions get a motivated horizontal pan
        for (let i = 0; i < newShots.length - 1 && needed > 0; i++) {
          const s = newShots[i];
          if ((s as any).is_montage || !isStaticMove(s.camera?.camera_movement)) continue;
          const st = (s.camera?.shot_type || '').toUpperCase();
          const hasZoneShift = Boolean((s as any).end_beat && (s as any).end_beat !== s.beat);
          const isTransitionRole = String((s as any).dramatic_role || '').toLowerCase() === 'beat_transition';
          if ((hasZoneShift || isTransitionRole) && (st === 'MWS' || st === 'WS' || st === 'MS')) {
            s.camera.camera_movement = i % 2 === 0 ? 'pan_right' : 'pan_left';
            needed--;
          }
        }

        // 2) High-stakes pivot, climax, and high-stakes reaction close-ups get slow_dolly_in
        //    (strictly excluding the final shot of the scene, which holds dead-still Static for L&O contrast)
        const scoredCandidates: Array<{ idx: number; weight: number }> = [];
        for (let i = 1; i < newShots.length - 1; i++) {
          const s = newShots[i];
          if ((s as any).is_montage || !isStaticMove(s.camera?.camera_movement)) continue;
          const st = (s.camera?.shot_type || '').toUpperCase();
          if (!['CU', 'MCU', 'OTS', '2S'].includes(st)) continue;
          const role = String((s as any).dramatic_role || '').toLowerCase();
          const stakesMatch = String((s as any).reaction_stakes || '').match(/stakes=(\d+)/);
          const stakesVal = stakesMatch ? parseInt(stakesMatch[1], 10) : 0;
          let weight = 0;
          if ((s as any).is_emotional_turn) weight += 10;
          if (role === 'pivot' || role === 'climax') weight += 8;
          if (stakesVal >= 7) weight += 6;
          if (s.director_priority === 'must') weight += 3;
          if (st === 'CU') weight += 2;
          if (weight > 0) scoredCandidates.push({ idx: i, weight });
        }
        scoredCandidates.sort((a, b) => b.weight - a.weight || a.idx - b.idx);

        const chosenIndices: number[] = [];
        for (const cand of scoredCandidates) {
          if (needed <= 0) break;
          // Space dolly moves by at least 3 shots so camera push-ins punctuate turns rather than floating constantly
          if (chosenIndices.some(ci => Math.abs(ci - cand.idx) < 3)) continue;
          newShots[cand.idx].camera.camera_movement = 'slow_dolly_in';
          chosenIndices.push(cand.idx);
          needed--;
        }
      }
    }

    // -------------------------------------------------------------
    // Area 13: Closing Shot / Silent Realization Hold & FADE OUT Enforcement (runs LAST)
    // Must run after all injection passes so it operates on the final shot.
    // -------------------------------------------------------------
    const hasFadeOut = options?.sceneTransitionOut === 'fade';
    const lastBeatId = defaultLastBeat;
    let finalDialogueIdx = -1;
    for (let i = 0; i < newShots.length; i++) {
      if (newShots[i].dialogue?.text) finalDialogueIdx = i;
    }

    const lastShot = newShots[newShots.length - 1];
    const isFinalScene = (totalScenes ?? 1) <= 1 || sceneIdx === (totalScenes ?? 1) - 1;
    if (lastShot && isFinalScene) {
      const finalDlgShot = finalDialogueIdx !== -1 ? newShots[finalDialogueIdx] : undefined;
      const finalSpeaker = finalDlgShot?.dialogue?.speaker_id?.toUpperCase();
      const distinctListener = characterIds.find((c) => c.toUpperCase() !== finalSpeaker);
      const targetListener = distinctListener || characterIds[0] || 'CHARACTER';
      const isClimacticFinale =
        Boolean(finalDlgShot) &&
        (['climax', 'pivot', 'resolution'].includes(((finalDlgShot as any).dramatic_role || '').toLowerCase()) ||
          finalDlgShot?.director_priority === 'must');

      const lastDetails = (lastShot.visual_details || '').toLowerCase();
      const lastShotType = (lastShot.camera.shot_type || '').toUpperCase();
      const lastReactionSubject = (lastShot.subject || targetListener).toUpperCase();
      const isPostDialogueReaction =
        Boolean(distinctListener) &&
        lastReactionSubject !== finalSpeaker &&
        finalDialogueIdx !== -1 &&
        newShots.length - 1 > finalDialogueIdx &&
        !lastShot.dialogue?.text &&
        (lastDetails.includes('reaction') ||
          lastDetails.includes('processing') ||
          lastDetails.includes('words land') ||
          Boolean((lastShot as any).reaction_stakes) ||
          ((lastShot as any).dramatic_role || '').toLowerCase() === 'reaction');

      if (isPostDialogueReaction) {
        // Upgrade the trailing listener reaction shot into the scene's silent closing realization hold
        lastShot.camera.shot_type = 'CU';
        lastShot.camera.focal_length_mm = 85;
        lastShot.target_duration_seconds = Math.max(4.0, lastShot.target_duration_seconds);
        lastShot.director_priority = 'must';
        (lastShot as any).dramatic_role = 'resolution';
        (lastShot as any).power_status = 'cornered';
        lastShot.visual_details = `Isolated tight close-up (choker) on ${lastShot.subject || targetListener} holding in stark silence for 4 seconds as the weight of ${finalSpeaker || 'the speaker'}'s final words lands and their composure crumbles.`;
      } else if (finalDialogueIdx === newShots.length - 1 && isClimacticFinale && characterIds.length >= 2 && distinctListener) {
        // Scene ended abruptly on a spoken line — append a 4.0s silent isolated close-up on the target listener
        const closingReactionHold: MovieShot = {
          shot_id: `shot_closing_reaction_${targetListener}_injected`,
          beat: lastBeatId,
          visual_details: `Isolated tight close-up (choker) on ${targetListener} holding in stark silence for 4 seconds as the weight of ${finalSpeaker || 'the speaker'}'s final words lands and their composure crumbles.`,
          camera: {
            shot_type: 'CU',
            focal_length_mm: 85,
            aperture: 'f/2.0',
            camera_movement: 'Static',
            angle: 'eye_level',
          },
          blocking_anchor: targetListener,
          subject: targetListener,
          target_duration_seconds: 4.0,
          director_priority: 'must',
          dramatic_intent: `Silent closing realization hold on ${targetListener} after the final line.`,
        };
        (closingReactionHold as any).dramatic_role = 'resolution';
        (closingReactionHold as any).power_status = 'cornered';
        newShots.push(closingReactionHold);
      } else {
        if (lastShot.target_duration_seconds < 4.0) {
          lastShot.target_duration_seconds = 4.0;
        }
        const isWeakCloser =
          lastShotType === 'INSERT' ||
          (lastShot.camera.shot_type === '2S' && lastShot.director_priority !== 'must');
        if (isWeakCloser) {
          const closingShot: MovieShot = {
            shot_id: 'shot_closing_injected',
            beat: lastBeatId,
            visual_details: 'Final tableau: slow push-in or sustained hold on the aftermath. Characters frozen in the new reality.',
            camera: {
              shot_type: 'MS',
              focal_length_mm: 50,
              aperture: 'f/2.8',
              camera_movement: 'slow_dolly_in',
              angle: 'frontal',
            },
            blocking_anchor: 'room.center',
            target_duration_seconds: 5.0,
            director_priority: 'must',
            dramatic_intent: "Final tableau to land the scene's emotional resolution.",
          };
          newShots.push(closingShot);
        }
      }
    }

    // Strip transition_out from ALL shots, then apply only to the very last one
    for (const s of newShots) {
      delete (s as any).transition_out;
    }
    if (newShots.length > 0) {
      (newShots[newShots.length - 1] as any).transition_out = hasFadeOut ? 'fade' : 'cut';
    }

    // -------------------------------------------------------------
    // Area 15: Duration Heuristic & Role-Aware Handle Metadata (runs AFTER Area 13)
    // Avoids flat 1.0s pre/post handles across all shots while preserving dramatic breathing room on pivots/climaxes.
    // -------------------------------------------------------------
    for (const shot of newShots) {
      const explicitPre = typeof (shot as any).handle_pre_seconds === 'number' ? (shot as any).handle_pre_seconds : undefined;
      const explicitPost = typeof (shot as any).handle_post_seconds === 'number' ? (shot as any).handle_post_seconds : undefined;

      if (shot.dialogue?.text) {
        const role = ((shot as any).dramatic_role || '').toLowerCase();
        const isPivotOrClimax = role === 'pivot' || role === 'climax';
        const handlePre = explicitPre ?? (isPivotOrClimax ? 0.8 : 0.25);
        const handlePost = explicitPost ?? (isPivotOrClimax ? 0.8 : 0.35);
        (shot as any).handle_pre_seconds = handlePre;
        (shot as any).handle_post_seconds = handlePost;

        const cleanText = shot.dialogue.text.replace(/\(.*?\)/g, '').trim();
        const words = cleanText.split(/\s+/).filter(Boolean);
        const alphaNumChars = cleanText.replace(/[^a-zA-Z0-9]/g, '').length;
        const effectiveWordUnits = Math.max(words.length, alphaNumChars / 4.6);
        const withoutTrailingPunct = cleanText.replace(/[.?!…—-]+$/, '');
        const internalPauses = (withoutTrailingPunct.match(/(?:\.{2,}|…|—|--|[.,;?!:])/g) || []).length;
        const speakingDuration = (effectiveWordUnits / 2.5) + (internalPauses * 0.35);
        const paddingSec = Math.max(1.2, handlePre + handlePost);
        const quantizedDuration = Math.min(10.0, Math.max(4.0, Math.ceil(speakingDuration + paddingSec)));
        shot.target_duration_seconds = Math.max(shot.target_duration_seconds || 2.5, quantizedDuration);
      } else {
        // Non-dialogue shots: zero handles on inserts/reactions, light 0.2s handles on wides/transitions
        const st = (shot.camera.shot_type || '').toUpperCase();
        const isInsertOrEcu = st.includes('INSERT') || st.includes('ECU');
        const isWide = st.includes('WS') || st.includes('EWS') || st.includes('MWS');
        const isReaction = (shot.visual_details || '').toLowerCase().includes('reaction');

        if (isInsertOrEcu) {
          (shot as any).handle_pre_seconds = explicitPre ?? 0.0;
          (shot as any).handle_post_seconds = explicitPost ?? 0.0;
          shot.target_duration_seconds = Math.max(shot.target_duration_seconds || 2.0, 2.0);
        } else if (isReaction) {
          (shot as any).handle_pre_seconds = explicitPre ?? 0.0;
          (shot as any).handle_post_seconds = explicitPost ?? 0.0;
          const stakes = (shot as any).reaction_stakes;
          const stakesScore = stakes?.includes('stakes=')
            ? parseInt(stakes.match(/stakes=(\d+)/)?.[1] || '0', 10)
            : 0;
          shot.target_duration_seconds = stakesScore >= 8 ? 2.5 : 2.0;
        } else if (isWide) {
          (shot as any).handle_pre_seconds = explicitPre ?? 0.2;
          (shot as any).handle_post_seconds = explicitPost ?? 0.2;
          shot.target_duration_seconds = Math.max(shot.target_duration_seconds || 3.5, 3.5);
        } else {
          (shot as any).handle_pre_seconds = explicitPre ?? 0.2;
          (shot as any).handle_post_seconds = explicitPost ?? 0.2;
        }
      }

      // Lens_mm defaults: derive from shot_type when missing
      if (!shot.camera.focal_length_mm || shot.camera.focal_length_mm === 50) {
        const stForLens = (shot.camera.shot_type || '').toUpperCase();
        const lensDefaults: Record<string, number> = {
          ECU: 85, CU: 85, MCU: 50, MS: 50, MWS: 35, WS: 35,
          EWS: 24, OTS: 50, INSERT: 85, '2S': 50, POV: 35,
        };
        // Find the most specific match
        const matchedType = ['ECU', 'MCU', 'CU', 'MWS', 'EWS', 'WS', 'MS', 'OTS', 'INSERT', '2S', 'POV']
          .find(t => stForLens.includes(t));
        if (matchedType && lensDefaults[matchedType] !== 50) {
          shot.camera.focal_length_mm = lensDefaults[matchedType];
        }
      }
    }

    // -------------------------------------------------------------
    // Re-index all shot_ids sequentially and update relational_blocking
    // -------------------------------------------------------------
    const oldToNewShotId = new Map<string, string>();
    newShots.forEach((shot, idx) => {
      if (shot?.shot_id) {
        oldToNewShotId.set(shot.shot_id, `shot_${String(idx + 1).padStart(3, '0')}`);
      }
    });

    const finalShots: any[] = newShots.map((shot, idx) => {
      const newId = `shot_${String(idx + 1).padStart(3, '0')}`;
      const shotType = shot.camera?.shot_type || shot.shot_type || 'MS';
      const camMovement = shot.camera?.camera_movement || shot.camera_movement || 'static';
      const remapped: any = {
        ...shot,
        shot_id: newId,
        shot_type: shotType,
        camera_movement: camMovement,
        camera: shot.camera || {
          shot_type: shotType,
          focal_length_mm: shot.lens_mm || 35,
          aperture: shot.aperture || 'f/2.8',
          camera_movement: camMovement,
          angle: shot.angle || 'eye_level',
        },
      };
      if (remapped.reuse_source_shot_id) {
        if (oldToNewShotId.has(remapped.reuse_source_shot_id)) {
          remapped.reuse_source_shot_id = oldToNewShotId.get(remapped.reuse_source_shot_id);
        } else if (remapped.asset_mode !== 'reuse') {
          delete remapped.reuse_source_shot_id;
        }
      }
      return remapped;
    });

    const finalRBShots = finalShots.map(s => {
      const stUpper = (s.camera?.shot_type || s.shot_type || 'MS').toUpperCase();
      let normType: any = 'MS';
      if (stUpper.includes('ECU')) normType = 'ECU';
      else if (stUpper.includes('MCU')) normType = 'MCU';
      else if (stUpper.includes('CU')) normType = 'CU';
      else if (stUpper.includes('MWS')) normType = 'MWS';
      else if (stUpper.includes('EWS')) normType = 'EWS';
      else if (stUpper.includes('WS')) normType = 'WS';
      else if (stUpper.includes('OTS')) normType = 'OTS';
      else if (stUpper.includes('POV')) normType = 'POV';
      else if (stUpper.includes('INSERT')) normType = 'INSERT';

      return {
        shot_id: s.shot_id,
        beat: s.beat,
        end_beat: s.end_beat,
        shot_type: normType,
        subject: s.blocking_anchor || 'room.center',
        framing: 'waist_up' as const,
        angle: 'frontal' as const,
        height: 'eye_level' as const,
        lens_mm: s.camera?.focal_length_mm || 35,
        dialogue: s.dialogue,
      };
    });

    const injectedCount = finalShots.length - originalShotsCount;
    const totalGapsCount = sceneLevelGaps.length + beatEntries.reduce((acc, b) => acc + b.gaps.length, 0);
    const criticalGapsCount = sceneLevelGaps.filter(g => g.severity === 'critical').length +
      beatEntries.reduce((acc, b) => acc + b.gaps.filter(g => g.severity === 'critical').length, 0);

    // Weighted Coverage Ratio Scoring System (0-100)
    // 1. Wide Master Protection: 25 pts
    const masterScore = hasWideMaster ? 25 : 0;
    // 2. Editorial Repair Inserts: 15 pts
    const insertScore = hasInsert ? 15 : 0;
    // 3. Speaker Coverage: 30 pts
    const dialogueBeats = beatEntries.filter(b => b.speaker_id !== null);
    const speakerCoveredBeats = dialogueBeats.filter(b => !b.gaps.some(g => g.category === 'character_coverage' && g.severity === 'critical'));
    const speakerScore = dialogueBeats.length > 0 ? (speakerCoveredBeats.length / dialogueBeats.length) * 30 : 30;
    // 4. Listener Reaction Coverage: 20 pts
    const listenerBeats = beatEntries.filter(b => b.listener_ids.length > 0 && b.speaker_id !== null);
    const listenerCoveredBeats = listenerBeats.filter(b => !b.gaps.some(g => g.description.includes('reaction')));
    const listenerScore = listenerBeats.length > 0 ? (listenerCoveredBeats.length / listenerBeats.length) * 20 : 20;
    // 5. Multi-Angle & Action Coverage: 10 pts
    const actionBeats = beatEntries.filter(b => b.gaps.some(g => g.category === 'overlapping_action') || b.backup_shot_id !== null);
    const actionCoveredBeats = actionBeats.filter(b => !b.gaps.some(g => g.category === 'overlapping_action'));
    const actionScore = actionBeats.length > 0 ? (actionCoveredBeats.length / actionBeats.length) * 10 : 10;

    const score = Math.min(100, Math.max(0, Math.round(masterScore + insertScore + speakerScore + listenerScore + actionScore)));

    const report: SceneCoverageReport = {
      scene_id: scene.scene_id,
      total_beats: beats.length,
      covered_beats: beatEntries.filter(b => b.gaps.length === 0).length,
      score,
      shots_before: originalShotsCount,
      shots_after: finalShots.length,
      injected_count: injectedCount,
      beat_coverage: beatEntries,
      scene_level_gaps: sceneLevelGaps,
      director_test: directorTest,
    };

    const patchedScene: any = {
      ...scene,
      shots: finalShots,
      relational_blocking: scene.relational_blocking
        ? {
            ...scene.relational_blocking,
            shots: finalRBShots,
          }
        : undefined,
      coverage_report: report,
    };

    return { scene: patchedScene, report };
  }

  /**
   * Deterministic fallback for reaction scoring when no LLM is available.
   * Only uses safe mechanical signals — no semantic matching.
   */
  private deterministicReactionScore(
    speaker: string,
    dialogueText: string,
    listeners: string[],
    dialogueHistory: Map<string, string[]>,
    beatId: string,
    emotionalTurnBeat: string | undefined,
    allShots: MovieShot[],
    currentIdx: number,
  ): { listener: string; score: number; rationale: string; reasons: string[] }[] {
    const dialogueLower = dialogueText.toLowerCase();
    return listeners.map(listener => {
      let score = 0;
      const reasons: string[] = [];
      const listenerLower = listener.toLowerCase().replace(/_/g, ' ');

      // +3: Line names or directly addresses the listener
      if (dialogueLower.includes(listenerLower) || dialogueLower.includes(listener.toLowerCase())) {
        score += 3;
        reasons.push('directly_addressed');
      }

      // +2: This is the emotional turn beat
      if (beatId === emotionalTurnBeat) {
        score += 2;
        reasons.push('emotional_turn');
      }

      // +5: Current dialogue shot is explicitly marked as a pivot or climax
      const currentRole = ((allShots[currentIdx] as any)?.dramatic_role || '').toLowerCase();
      if (currentRole === 'pivot' || currentRole === 'climax') {
        score += 5;
        reasons.push(currentRole === 'climax' ? 'listener_implicated' : 'emotional_turn');
      }

      // +1: Listener has upcoming dialogue (needs screen presence)
      const hasUpcoming = allShots.slice(currentIdx + 1).some(
        s => s.dialogue?.speaker_id === listener,
      );
      if (hasUpcoming) {
        score += 1;
        reasons.push('has upcoming dialogue');
      }

      return {
        listener,
        score,
        rationale: reasons.length > 0 ? reasons.join('; ') : 'minimal deterministic score',
        reasons,
      };
    });
  }
}
