import { MovieSequence } from '../schemas/movie-document';
import { normalizeComparisonText, isDialogueMatch } from './dialogue-utils';

/**
 * Represents a single validation issue found during script validation.
 */
export interface ValidationIssue {
  severity: 'error' | 'warning';
  rule: string;
  scene_id: string;
  shot_id?: string;
  message: string;
}

/**
 * Result of a full script validation pass.
 * `valid` is true only when there are zero error-severity issues.
 */
export interface ValidationResult {
  valid: boolean;
  issues: ValidationIssue[];
}

/** Shot types considered valid for an establishing/opening shot. */
const ESTABLISHING_SHOT_TYPES = new Set(['WS', 'EWS', 'MWS']);

/** Maximum allowed consecutive identical shot types before a warning. */
const MAX_CONSECUTIVE_SAME_SHOT = 3;

/**
 * Deterministic validator for MovieSequence structural and cinematic rules.
 * Runs after LLM parsing to catch issues that Zod schema validation alone cannot detect.
 */
export class ScriptValidator {
  /**
   * Runs all validation rules against the sequence.
   * @param sequence The parsed MovieSequence to validate.
   * @param expectedDialogues Ground-truth dialogue lines extracted from the Fountain source, keyed by scene_id.
   */
  validate(
    sequence: MovieSequence,
    expectedDialogues?: Map<string, { speaker: string; text: string }[]>
  ): ValidationResult {
    const issues: ValidationIssue[] = [];

    this.checkIdCrossReferences(sequence, issues);
    this.checkEstablishingShots(sequence, issues);
    this.checkShotVariety(sequence, issues);
    this.checkRelationalBlockingSubjects(sequence, issues);
    this.checkEmotionalContinuity(sequence, issues);

    if (expectedDialogues) {
      this.checkDialogueCompleteness(sequence, expectedDialogues, issues);
    }

    const hasErrors = issues.some(i => i.severity === 'error');
    return { valid: !hasErrors, issues };
  }

  /**
   * Verifies every dialogue line from the source screenplay appears in the final sequence.
   * Missing lines are reported as errors since they represent silent data loss.
   */
  private checkDialogueCompleteness(
    sequence: MovieSequence,
    expectedDialogues: Map<string, { speaker: string; text: string }[]>,
    issues: ValidationIssue[]
  ): void {
    for (const scene of sequence.scenes) {
      const expected = expectedDialogues.get(scene.scene_id);
      if (!expected || expected.length === 0) continue;

      // Collect all dialogue from shots in this scene
      const shotDialogues: { speaker: string; text: string }[] = [];
      for (const shot of scene.shots) {
        if (shot.dialogue) {
          shotDialogues.push({
            speaker: shot.dialogue.speaker_id.trim().toUpperCase(),
            text: shot.dialogue.text.trim()
          });
        }
      }

      // Check each expected line has at least one match
      for (const exp of expected) {
        const found = shotDialogues.some(sd =>
          isDialogueMatch(exp, sd.speaker, sd.text)
        );
        if (!found) {
          issues.push({
            severity: 'error',
            rule: 'DIALOGUE_COMPLETENESS',
            scene_id: scene.scene_id,
            message: `Missing dialogue from ${exp.speaker}: "${exp.text}"`
          });
        }
      }
    }
  }

  /**
   * Checks that the first shot of every scene is an establishing shot type.
   */
  private checkEstablishingShots(
    sequence: MovieSequence,
    issues: ValidationIssue[]
  ): void {
    for (const scene of sequence.scenes) {
      if (scene.shots.length === 0) continue;

      const firstShotType = this.resolveShotType(scene, 0);
      if (!firstShotType) continue; // Can't determine shot type, skip

      if (!ESTABLISHING_SHOT_TYPES.has(firstShotType)) {
        // Allow a MS with secondary_subject (2-shot) as an establishing variant
        const rbShot = scene.relational_blocking?.shots?.[0];
        if (firstShotType === 'MS' && rbShot?.secondary_subject) continue;

        issues.push({
          severity: 'warning',
          rule: 'ESTABLISHING_SHOT',
          scene_id: scene.scene_id,
          shot_id: scene.shots[0].shot_id,
          message: `Scene opens with ${firstShotType} instead of an establishing shot (WS, EWS, or MWS)`
        });
      }
    }
  }

  /**
   * Validates that speaker_id, location_id, and actor IDs reference declared entities.
   */
  private checkIdCrossReferences(
    sequence: MovieSequence,
    issues: ValidationIssue[]
  ): void {
    const characterIds = new Set(sequence.characters.map(c => c.id.toUpperCase()));
    const locationIds = new Set(sequence.locations.map(l => l.id));

    for (const scene of sequence.scenes) {
      // Check location_id
      if (!locationIds.has(scene.location_id)) {
        issues.push({
          severity: 'error',
          rule: 'ID_CROSS_REF',
          scene_id: scene.scene_id,
          message: `location_id "${scene.location_id}" not found in sequence.locations [${[...locationIds].join(', ')}]`
        });
      }

      // Check dialogue speaker IDs
      for (const shot of scene.shots) {
        if (shot.dialogue && !characterIds.has(shot.dialogue.speaker_id.toUpperCase())) {
          issues.push({
            severity: 'error',
            rule: 'ID_CROSS_REF',
            scene_id: scene.scene_id,
            shot_id: shot.shot_id,
            message: `dialogue.speaker_id "${shot.dialogue.speaker_id}" not found in sequence.characters [${[...characterIds].join(', ')}]`
          });
        }
      }

      // Check relational blocking actor IDs
      if (scene.relational_blocking?.actors) {
        for (const actor of scene.relational_blocking.actors) {
          if (!characterIds.has(actor.id.toUpperCase())) {
            issues.push({
              severity: 'error',
              rule: 'ID_CROSS_REF',
              scene_id: scene.scene_id,
              message: `relational_blocking actor "${actor.id}" not found in sequence.characters [${[...characterIds].join(', ')}]`
            });
          }
        }
      }
    }
  }

  /**
   * Detects sequences of 3+ consecutive identical shot types.
   * - Warning: 3+ consecutive identical shot types across any subjects.
   * - Error: 3+ consecutive identical shot types of the SAME subject character.
   */
  private checkShotVariety(
    sequence: MovieSequence,
    issues: ValidationIssue[]
  ): void {
    for (const scene of sequence.scenes) {
      if (scene.shots.length < MAX_CONSECUTIVE_SAME_SHOT) continue;

      // 1. Check identical shot types generally (warning)
      {
        let consecutiveCount = 1;
        let prevType = this.resolveShotType(scene, 0);

        for (let i = 1; i < scene.shots.length; i++) {
          const currentType = this.resolveShotType(scene, i);
          if (currentType && currentType === prevType) {
            consecutiveCount++;
            if (consecutiveCount >= MAX_CONSECUTIVE_SAME_SHOT) {
              const startIdx = i - consecutiveCount + 1;
              issues.push({
                severity: 'warning',
                rule: 'SHOT_VARIETY',
                scene_id: scene.scene_id,
                shot_id: scene.shots[i].shot_id,
                message: `${consecutiveCount} consecutive ${currentType} shots (shots ${startIdx + 1}-${i + 1}). Mix in different shot types for visual variety.`
              });
              // Reset to avoid re-reporting overlapping runs
              consecutiveCount = 1;
            }
          } else {
            consecutiveCount = 1;
          }
          prevType = currentType;
        }
      }

      // 2. Check identical shot types on the SAME character (error)
      {
        let consecutiveCount = 1;
        let prevType = this.resolveShotType(scene, 0);
        let prevSubject = this.resolveShotSubject(scene, 0);

        for (let i = 1; i < scene.shots.length; i++) {
          const currentType = this.resolveShotType(scene, i);
          const currentSubject = this.resolveShotSubject(scene, i);

          if (currentType && currentType === prevType && currentSubject && currentSubject === prevSubject) {
            consecutiveCount++;
            if (consecutiveCount >= MAX_CONSECUTIVE_SAME_SHOT) {
              const startIdx = i - consecutiveCount + 1;
              issues.push({
                severity: 'error',
                rule: 'SHOT_VARIETY_SAME_SUBJECT',
                scene_id: scene.scene_id,
                shot_id: scene.shots[i].shot_id,
                message: `${consecutiveCount} consecutive ${currentType} shots of the same character "${currentSubject}" (shots ${startIdx + 1}-${i + 1}). Avoid repeating the same shot type on the same character in sequence; mix in alternates like MCU, OTS, or reaction shots.`
              });
              // Reset to avoid re-reporting overlapping runs
              consecutiveCount = 1;
            }
          } else {
            consecutiveCount = 1;
          }
          prevType = currentType;
          prevSubject = currentSubject;
        }
      }
    }
  }

  /**
   * Validates relational blocking integrity:
   * - Every shot subject references a declared actor (for person-centric shot types).
   * - Dialogue shots have the speaker as the camera subject (speaker visibility rule).
   * - No duplicate shot_ids within a scene.
   *
   * INSERT, WS, EWS, and POV shots are exempt from the actor-subject check
   * because they can legitimately focus on props, furniture, or location elements.
   */
  private checkRelationalBlockingSubjects(
    sequence: MovieSequence,
    issues: ValidationIssue[]
  ): void {
    /** Shot types where the subject can be a non-actor element. */
    const NON_ACTOR_SUBJECT_TYPES = new Set([
      'INSERT', 'WS', 'EWS', 'POV', 'PROP', 'DETAIL', 'MACRO', 'CU_INSERT'
    ]);

    const globalPropIds = new Set((sequence.props || []).map(p => p.id.toUpperCase()));

    for (const scene of sequence.scenes) {
      const rb = scene.relational_blocking;
      if (!rb) continue;

      const actorIds = new Set((rb.actors || []).map((a: any) => a.id.toUpperCase()));
      const propIds = new Set([
        ...globalPropIds,
        ...(rb.hand_props || []).map((p: any) => p.id.toUpperCase()),
        ...(rb.furniture || []).map((f: any) => f.id.toUpperCase())
      ]);

      // Check for duplicate shot IDs
      const seenShotIds = new Set<string>();
      for (const shot of rb.shots) {
        if (seenShotIds.has(shot.shot_id)) {
          issues.push({
            severity: 'error',
            rule: 'RB_DUPLICATE_SHOT_ID',
            scene_id: scene.scene_id,
            shot_id: shot.shot_id,
            message: `Duplicate shot_id "${shot.shot_id}" in relational_blocking`
          });
        }
        seenShotIds.add(shot.shot_id);
      }

      for (const shot of rb.shots) {
        // Check subject references a declared actor or prop (skip for object-centric shot types)
        const subjUpper = shot.subject ? shot.subject.toUpperCase() : '';
        if (
          !NON_ACTOR_SUBJECT_TYPES.has(shot.shot_type) &&
          !actorIds.has(subjUpper) &&
          !propIds.has(subjUpper)
        ) {
          issues.push({
            severity: 'error',
            rule: 'RB_SUBJECT',
            scene_id: scene.scene_id,
            shot_id: shot.shot_id,
            message: `relational_blocking shot subject "${shot.subject}" not found in actors [${[...actorIds].join(', ')}] or props`
          });
        }

        // Speaker visibility: dialogue speaker should be the camera subject
        if (shot.dialogue) {
          const speakerId = shot.dialogue.speaker_id.toUpperCase();
          const subjectId = shot.subject ? shot.subject.toUpperCase() : '';
          // OTS and object/prop shots are exempt — speaker may be off-screen or camera focusing on an insert/prop
          if (
            speakerId !== subjectId &&
            shot.shot_type !== 'OTS' &&
            !NON_ACTOR_SUBJECT_TYPES.has(shot.shot_type) &&
            !propIds.has(subjectId)
          ) {
            issues.push({
              severity: 'warning',
              rule: 'RB_SPEAKER_VISIBILITY',
              scene_id: scene.scene_id,
              shot_id: shot.shot_id,
              message: `Dialogue speaker "${shot.dialogue.speaker_id}" differs from camera subject "${shot.subject}". Audience may not see who is speaking.`
            });
          }
        }
      }
    }
  }

  /**
   * Resolves the shot type for a given shot index, preferring the relational blocking
   * enum value over the freeform camera.shot_type string.
   */
  private resolveShotType(scene: any, shotIndex: number): string | null {
    // Prefer relational blocking shot_type (strict enum)
    const rbShots = scene.relational_blocking?.shots;
    if (rbShots && rbShots[shotIndex]?.shot_type) {
      return rbShots[shotIndex].shot_type;
    }

    // Fallback: parse from camera.shot_type freeform string
    const cameraType = scene.shots[shotIndex]?.camera?.shot_type;
    if (!cameraType) return null;

    // Match known abbreviations in the freeform string
    const upper = cameraType.toUpperCase().replace(/[^A-Z]/g, ' ');
    const knownTypes = ['EWS', 'MWS', 'WS', 'ECU', 'CU', 'MCU', 'MS', 'OTS', 'POV', 'INSERT'];
    for (const type of knownTypes) {
      // Check for the abbreviation as a word boundary
      if (upper === type || upper.includes(` ${type}`) || upper.startsWith(`${type} `)) {
        return type;
      }
    }

    // Try common long-form names
    const lowerType = cameraType.toLowerCase();
    if (lowerType.includes('extreme wide')) return 'EWS';
    if (lowerType.includes('medium wide')) return 'MWS';
    if (lowerType.includes('wide shot') || lowerType.includes('wide-shot')) return 'WS';
    if (lowerType.includes('extreme close')) return 'ECU';
    if (lowerType.includes('medium close')) return 'MCU';
    if (lowerType.includes('close-up') || lowerType.includes('close up') || lowerType.includes('closeup')) return 'CU';
    if (lowerType.includes('medium shot') || lowerType.includes('medium-shot')) return 'MS';
    if (lowerType.includes('over the shoulder') || lowerType.includes('over-the-shoulder')) return 'OTS';
    if (lowerType.includes('point of view')) return 'POV';
    if (lowerType.includes('insert')) return 'INSERT';

    return null;
  }

  /**
   * Resolves the subject of the camera tracking for a given shot index.
   * Preferring relational blocking subject, falling back to speaker_id or blocking anchor.
   */
  private resolveShotSubject(scene: any, shotIndex: number): string | null {
    const shot = scene.shots[shotIndex];
    if (!shot) return null;

    // 1. Try relational blocking
    if (scene.relational_blocking?.shots) {
      const rbShots = scene.relational_blocking.shots;
      const match = rbShots.find((s: any) => s.shot_id === shot.shot_id) || rbShots[shotIndex];
      if (match?.subject) {
        return match.subject.toUpperCase();
      }
    }

    // 2. Fallback to shot properties
    const subject = shot.dialogue?.speaker_id || shot.blocking_anchor;
    if (subject) {
      return subject.toUpperCase();
    }

    return null;
  }

  /**
   * Scans scenes for highly specific emotional/facial keywords (e.g. crying, tears, weeping, red-rimmed)
   * that appear in only a single isolated shot within a scene. These represent transient spikes
   * that break visual continuity unless sustained or explicitly requested across surrounding shots.
   */
  private checkEmotionalContinuity(
    sequence: MovieSequence,
    issues: ValidationIssue[]
  ): void {
    const transientKeywords = [
      /\bcrying\b/i,
      /\btears?\b/i,
      /\bweep(?:ing|s)?\b/i,
      /\bred-rimmed\b/i,
      /\bwatery eyes\b/i,
      /\bsob(?:bing|s)?\b/i,
      /\bscream(?:ing|s)?\b/i,
      /\blaugh(?:ing|s|ter)?\b/i
    ];

    for (const scene of sequence.scenes) {
      if (scene.shots.length <= 1) continue;

      // Group occurrences of each keyword by character
      const characterEmotionCounts = new Map<string, Map<number, { shotId: string; matchedRegex: RegExp }[]>>();

      scene.shots.forEach((shot, shotIdx) => {
        // Detect character subject of this shot
        let charId = shot.dialogue?.speaker_id || shot.blocking_anchor;
        if (!charId && scene.relational_blocking?.shots) {
          const rbShot = scene.relational_blocking.shots.find(s => s.shot_id === shot.shot_id);
          if (rbShot) charId = rbShot.subject;
        }

        if (!charId) return;
        const normCharId = charId.toUpperCase();

        transientKeywords.forEach((regex, regexIdx) => {
          const details = shot.visual_details || '';
          if (regex.test(details)) {
            if (!characterEmotionCounts.has(normCharId)) {
              characterEmotionCounts.set(normCharId, new Map());
            }
            const emotionMap = characterEmotionCounts.get(normCharId)!;
            if (!emotionMap.has(regexIdx)) {
              emotionMap.set(regexIdx, []);
            }
            emotionMap.get(regexIdx)!.push({ shotId: shot.shot_id, matchedRegex: regex });
          }
        });
      });

      // Analyze occurrences
      for (const [charId, emotionMap] of characterEmotionCounts.entries()) {
        for (const [regexIdx, occurrences] of emotionMap.entries()) {
          // If a transient emotion appears in exactly ONE shot, flag it as a continuity warning
          if (occurrences.length === 1) {
            const regex = occurrences[0].matchedRegex;
            const cleanPattern = regex.source.replace(/\\b/g, '');
            issues.push({
              severity: 'warning',
              rule: 'EMOTIONAL_CONTINUITY',
              scene_id: scene.scene_id,
              shot_id: occurrences[0].shotId,
              message: `Character "${charId}" displays highly transient emotion/facial state matching "${cleanPattern}" in exactly one shot (${occurrences[0].shotId}). Sustain this state across adjacent shots or return the character to their neutral baseline DNA to preserve continuity.`
            });
          }
        }
      }
    }
  }
}

