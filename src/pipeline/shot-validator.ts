/**
 * shot-validator.ts — Hard-fail validation pass that runs after all generation
 * and injection. Catches ID referential integrity violations, enum mismatches,
 * missing required fields, and blocking contradictions.
 *
 * This is the last gate before the shot list is serialized to JSON.
 */

import type { ContinuityStateMachine } from './continuity-state';
import type { LLMProvider } from '../types/providers';
import { z } from 'zod';
import {
  GeminiDecisionProvider,
  DecisionInputContent,
  DecisionQuestion,
  buildTextBlock,
  isDecisionGateEnabled,
} from './providers/gemini-decision-provider';
import type { DecisionProvider } from './providers/decision-provider';
import { OllamaDecisionProvider } from './providers/ollama-decision-provider';

const LIMB_NOUN_RE =
  /\b(?:hands?|palms?|fingers?|fingertips?|thumbs?|knuckles?|wrists?|forearms?|arms?|sleeves?|cuffs?|fists?|boots?|shoes?|feet|foot|heels?)\b/i;

const ACTIVE_LIMB_VERB_RE =
  /\b(?:press(?:es|ing)?|grip(?:s|ping)?|snap(?:s|ping)?|hold(?:s|ing)?|touch(?:es|ing)?|slid(?:e|es|ing)|peel(?:s|ing)?|plac(?:e|es|ing)|pick(?:s|ing)?|lift(?:s|ing)?|reach(?:es|ing)?|sign(?:s|ing)?|writ(?:e|es|ing)|set(?:s|ting)?|drop(?:s|ping)?|pull(?:s|ing)?|twist(?:s|ing)?|wrap(?:s|ping)?|step(?:s|ping)?|kick(?:s|ing)?)\b/i;

const POSSESSIVE_STOP_RE =
  /\b(?:rises?|heaves?|falls?|stays?|rests?|sits?|stands?|is|are|was|were|beneath|under|underneath|below|above|over|against|while|as|when|with)\b/i;

/**
 * Extracts character IDs whose hands, sleeves, or footwear are actively depicted in `text`,
 * respecting clause and possessive boundaries so passive torso/reaction references (e.g.
 * "DANIEL's bruised bare sternum: ELENA's fingers...") never trigger duplicate limbs.
 */
export function extractActiveLimbCharacters(
  text: string,
  characterIds: Iterable<string>,
): string[] {
  if (!text) return [];
  const normalizedIds = [
    ...new Set(
      Array.from(characterIds)
        .map(c => String(c || '').trim().toUpperCase())
        .filter(Boolean),
    ),
  ];
  if (normalizedIds.length === 0) return [];

  const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const combinedCharRe = new RegExp(
    `\\b(?:${normalizedIds.map(escapeRe).join('|')})(?:'s|’s)?\\b`,
    'i',
  );

  const sliceUntilOtherChar = (raw: string, selfCid: string): string => {
    const otherIds = normalizedIds.filter(id => id !== selfCid);
    if (otherIds.length === 0) return raw;
    const otherRe = new RegExp(`\\b(?:${otherIds.map(escapeRe).join('|')})\\b`, 'i');
    const hit = otherRe.exec(raw);
    return hit ? raw.slice(0, hit.index) : raw;
  };

  const matches: Array<{ id: string; idx: number }> = [];

  for (const cid of normalizedIds) {
    const cidRe = new RegExp(`\\b${escapeRe(cid)}(?:'s|’s)?\\b`, 'gi');
    let m: RegExpExecArray | null;
    while ((m = cidRe.exec(text)) !== null) {
      const token = m[0];
      const isPossessive = /(?:'s|’s)$/i.test(token);
      const afterRaw = text.slice(m.index + token.length, Math.min(text.length, m.index + token.length + 65));

      if (isPossessive) {
        const upToPunct = afterRaw.split(/[.,:;!?]/)[0];
        const upToOtherChar = sliceUntilOtherChar(upToPunct, cid);
        const stopHit = POSSESSIVE_STOP_RE.exec(upToOtherChar);
        const ownedNp = stopHit ? upToOtherChar.slice(0, stopHit.index) : upToOtherChar;
        if (LIMB_NOUN_RE.test(ownedNp)) {
          matches.push({ id: cid, idx: m.index });
          break;
        }
        continue;
      }

      const beforeRaw = text.slice(Math.max(0, m.index - 35), m.index);
      const beforeClause = beforeRaw.split(/[.,:;!?]/).pop() || '';
      const otherInBefore = combinedCharRe.exec(beforeClause);
      const scopedBefore = otherInBefore
        ? beforeClause.slice(otherInBefore.index + otherInBefore[0].length)
        : beforeClause;
      if (
        /\b(?:of|from|by)\s*$/i.test(scopedBefore) &&
        LIMB_NOUN_RE.test(scopedBefore)
      ) {
        matches.push({ id: cid, idx: m.index });
        break;
      }

      const forwardRaw = afterRaw.slice(0, 60);
      const forwardPunct = forwardRaw.split(/[.,:;!?]/)[0];
      const forwardChar = sliceUntilOtherChar(forwardPunct, cid);
      const passiveUnderHit = /\b(?:beneath|under|underneath|below)\s+(?:her|his|their)\b/i.exec(forwardChar);
      const scopedForward = passiveUnderHit ? forwardChar.slice(0, passiveUnderHit.index) : forwardChar;
      if (LIMB_NOUN_RE.test(scopedForward) || ACTIVE_LIMB_VERB_RE.test(scopedForward)) {
        matches.push({ id: cid, idx: m.index });
        break;
      }
    }
  }

  matches.sort((a, b) => a.idx - b.idx);
  return matches.map(m => m.id);
}

/**
 * Filters an explicit `interacting_characters` list using active-limb extraction on `text`,
 * pruning passive recipients while preserving explicit overrides when `text` names no characters.
 */
export function filterActiveLimbInteractingCharacters(
  explicitIds: string[],
  text: string,
  allCharacterIds: Iterable<string>,
): string[] {
  const normalizedExplicit = [
    ...new Set(
      (explicitIds || [])
        .map(c => String(c || '').trim().toUpperCase())
        .filter(Boolean),
    ),
  ];
  const trimmedText = String(text || '').trim();
  if (!trimmedText) return normalizedExplicit;

  const candidatePool = new Set<string>(normalizedExplicit);
  for (const cid of allCharacterIds) {
    const up = String(cid || '').trim().toUpperCase();
    if (up) candidatePool.add(up);
  }

  const inferred = extractActiveLimbCharacters(trimmedText, candidatePool);
  if (inferred.length === 0) return normalizedExplicit;

  const inferredSet = new Set(inferred);
  const filtered = normalizedExplicit.filter(id => inferredSet.has(id));
  return filtered.length > 0 ? filtered : inferred;
}

// ---------------------------------------------------------------------------
// Closed vocabularies
// ---------------------------------------------------------------------------

export const VALID_SHOT_TYPES = new Set([
  'ECU', 'CU', 'MCU', 'MS', 'MWS', 'WS', 'EWS',
  'OTS', 'OTS_A', 'OTS_B', 'POV', 'INSERT', '2S',
]);

export const VALID_CAMERA_MOVEMENTS = new Set([
  'static', 'slow_dolly_in', 'slow_dolly_out',
  'dolly_in', 'dolly_out', 'dolly_back',
  'pan_left', 'pan_right', 'pan_up', 'pan_down', 'tracking_pan',
  'tilt_up', 'tilt_down',
  'tracking_left', 'tracking_right',
  'crane_up', 'crane_down',
  'orbit_left', 'orbit_right',
  'push_in', 'pull_out', 'slow_push_in',
  'handheld', 'tracking',
]);

/**
 * Fuzzy normalization map: common LLM output → canonical value.
 * Keys are lowercase. Only used when the raw value is not already valid.
 */
const CAMERA_MOVEMENT_ALIASES: Record<string, string> = {
  'static': 'static',
  'none': 'static',
  'locked': 'static',
  'slow dolly': 'slow_dolly_in',
  'slow dolly in': 'slow_dolly_in',
  'slow dolly out': 'slow_dolly_out',
  'dolly': 'dolly_in',
  'dolly in': 'dolly_in',
  'dolly out': 'dolly_out',
  'pan left': 'pan_left',
  'pan right': 'pan_right',
  'pan_left': 'pan_left',
  'pan_right': 'pan_right',
  'tilt up': 'tilt_up',
  'tilt down': 'tilt_down',
  'track': 'tracking',
  'track left': 'tracking_left',
  'track right': 'tracking_right',
  'track_left': 'tracking_left',
  'track_right': 'tracking_right',
  'tracking left': 'tracking_left',
  'tracking right': 'tracking_right',
  'tracking pan': 'tracking_pan',
  'crane up': 'crane_up',
  'crane down': 'crane_down',
  'boom up': 'crane_up',
  'boom_up': 'crane_up',
  'boom down': 'crane_down',
  'boom_down': 'crane_down',
  'orbit left': 'orbit_left',
  'orbit right': 'orbit_right',
  'push in': 'push_in',
  'push': 'push_in',
  'slow push': 'slow_push_in',
  'slow_push': 'slow_push_in',
  'pull out': 'pull_out',
  'pull': 'pull_out',
  'fast_push_in': 'push_in',
  'fast push in': 'push_in',
  'fast_pull_out': 'pull_out',
  'fast pull out': 'pull_out',
  'handheld': 'handheld',
  'hand held': 'handheld',
  'pan or static': 'static',
  'handheld_shake': 'handheld',
  'dolly_back': 'dolly_back',
  'pan_down': 'pan_down',
  'pan_up': 'pan_up',
  'slow_pan_right': 'pan_right',
  'slow_pan_left': 'pan_left',
  'slow pan right': 'pan_right',
  'slow pan left': 'pan_left',
  'slow_tilt_up': 'tilt_up',
  'slow_tilt_down': 'tilt_down',
  'slow tilt up': 'tilt_up',
  'slow tilt down': 'tilt_down',
  'slow_tilt': 'tilt_up',
  'slow tilt': 'tilt_up',
  'tilt': 'tilt_up',
  'zoom_in': 'push_in',
  'zoom in': 'push_in',
  'zoom_out': 'pull_out',
  'zoom out': 'pull_out',
  'slow_zoom_in': 'slow_push_in',
  'slow zoom in': 'slow_push_in',
  'slow_zoom_out': 'pull_out',
  'slow zoom out': 'pull_out',
  'slow creep-in': 'slow_push_in',
  'slow creep in': 'slow_push_in',
  'slow_creep_in': 'slow_push_in',
  'creep in': 'slow_push_in',
  'creep-in': 'slow_push_in',
  'creep_in': 'slow_push_in',
  'slow_drift': 'slow_dolly_in',
  'slow drift': 'slow_dolly_in',
  'drift': 'tracking',
  'tracking_back': 'dolly_back',
  'tracking back': 'dolly_back',
  'track_back': 'dolly_back',
  'track back': 'dolly_back',
  'tracking_backward': 'dolly_back',
  'tracking backward': 'dolly_back',
  'slow_dolly_back': 'slow_dolly_out',
  'slow dolly back': 'slow_dolly_out',
  'tracking_forward': 'dolly_in',
  'tracking forward': 'dolly_in',
  'track_forward': 'dolly_in',
  'track forward': 'dolly_in',
  'track_in': 'dolly_in',
  'track in': 'dolly_in',
  'tracking_in': 'dolly_in',
  'tracking in': 'dolly_in',
  'track_out': 'dolly_out',
  'track out': 'dolly_out',
  'tracking_out': 'dolly_out',
  'tracking out': 'dolly_out',
  'truck_left': 'tracking_left',
  'truck left': 'tracking_left',
  'truck_right': 'tracking_right',
  'truck right': 'tracking_right',
  'slow_truck_left': 'tracking_left',
  'slow truck left': 'tracking_left',
  'slow_truck_right': 'tracking_right',
  'slow truck right': 'tracking_right',
  'pan': 'pan_right',
  'slow_pan': 'pan_right',
  'slow pan': 'pan_right',
  'slow_pull_back': 'dolly_back',
  'slow pull back': 'dolly_back',
  'pull back': 'dolly_back',
  'pull_back': 'dolly_back',
  'slow_pull_out': 'slow_dolly_out',
  'slow pull out': 'slow_dolly_out',
  'dolly_right': 'tracking_right',
  'dolly right': 'tracking_right',
  'dolly_left': 'tracking_left',
  'dolly left': 'tracking_left',
  'truck_in': 'dolly_in',
  'truck in': 'dolly_in',
  'truck_out': 'dolly_back',
  'truck out': 'dolly_back',
  'dolly_down': 'crane_down',
  'dolly down': 'crane_down',
  'dolly_up': 'crane_up',
  'dolly up': 'crane_up',
  'boom_up': 'crane_up',
  'boom up': 'crane_up',
  'slight_boom_up': 'crane_up',
  'slight boom up': 'crane_up',
  'slow_boom_up': 'crane_up',
  'slow boom up': 'crane_up',
  'boom_down': 'crane_down',
  'boom down': 'crane_down',
  'slight_boom_down': 'crane_down',
  'slight boom down': 'crane_down',
  'slow_boom_down': 'crane_down',
  'slow boom down': 'crane_down',
  'pan_follow': 'tracking_pan',
  'pan follow': 'tracking_pan',
  'follow_pan': 'tracking_pan',
  'follow pan': 'tracking_pan',
};

const SHOT_TYPE_ALIASES: Record<string, string> = {
  'ecu': 'ECU', 'extreme close-up': 'ECU', 'extreme close up': 'ECU', 'extreme_close_up': 'ECU', 'extreme_close-up': 'ECU',
  'cu': 'CU', 'close-up': 'CU', 'close up': 'CU', 'closeup': 'CU', 'close_up': 'CU',
  'mcu': 'MCU', 'medium close-up': 'MCU', 'medium close up': 'MCU', 'medium_close_up': 'MCU', 'medium_close-up': 'MCU',
  'ms': 'MS', 'medium shot': 'MS', 'medium': 'MS', 'medium_shot': 'MS',
  'mws': 'MWS', 'medium wide': 'MWS', 'medium wide shot': 'MWS', 'medium_wide': 'MWS', 'medium_wide_shot': 'MWS',
  'mls': 'MWS', 'medium long': 'MWS', 'medium-long': 'MWS', 'medium_long': 'MWS', 'medium long shot': 'MWS', 'medium-long shot': 'MWS', 'medium_long_shot': 'MWS',
  'mfs': 'MWS', 'medium full': 'MWS', 'medium-full': 'MWS', 'medium_full': 'MWS', 'medium full shot': 'MWS', 'medium-full shot': 'MWS', 'medium_full_shot': 'MWS',
  'ws': 'WS', 'wide shot': 'WS', 'wide': 'WS', 'wide_shot': 'WS', 'full shot': 'WS', 'full_shot': 'WS', 'full': 'WS', 'fs': 'WS', 'wide establishing': 'WS', 'wide_establishing': 'WS', 'establishing shot': 'WS', 'establishing_shot': 'WS', 'establishing': 'WS',
  'ews': 'EWS', 'extreme wide shot': 'EWS', 'extreme wide': 'EWS', 'extreme_wide': 'EWS', 'extreme_wide_shot': 'EWS',
  'ots': 'OTS', 'over the shoulder': 'OTS', 'over-the-shoulder': 'OTS', 'over_the_shoulder': 'OTS',
  'ots_a': 'OTS_A', 'ots_b': 'OTS_B',
  'pov': 'POV', 'point of view': 'POV',
  'insert': 'INSERT', 'insert shot': 'INSERT', 'insert_shot': 'INSERT',
  '2s': '2S', 'two-shot': '2S', 'two shot': '2S', '2-shot': '2S', 'two_shot': '2S', 'deep two shot': '2S', 'deep-two-shot': '2S', 'deep_two_shot': '2S', 'deep two-shot': '2S', 'deep_two': '2S',
};

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface ValidationIssue {
  shot_id: string;
  severity: 'error' | 'warning' | 'fixed';
  field: string;
  message: string;
  auto_fixed?: boolean;
}

export interface ShotForValidation {
  shot_id: string;
  beat?: string;
  shot_type: string;
  camera_movement?: string;
  visual_details: string;
  dramatic_intent?: string;
  subject?: string;
  dialogue?: { speaker_id: string; text: string; emotion?: string };
  target_duration_seconds: number;
  director_priority?: string;
  [key: string]: any; // allow extra fields
}

export interface ValidationResult {
  shots: ShotForValidation[];
  issues: ValidationIssue[];
  hasErrors: boolean;
}

export class ShotValidationError extends Error {
  constructor(
    message: string,
    public issues: ValidationIssue[] = []
  ) {
    super(message);
    this.name = 'ShotValidationError';
  }
}

// ---------------------------------------------------------------------------
// Validator
// ---------------------------------------------------------------------------

export class ShotValidator {
  private validIds: Set<string>;
  private characterIds: Set<string>;
  private idAliases: Map<string, string>;
  private locationIds: Set<string>;
  private propPromptMap: Map<string, string>;
  private validZoneIds: Set<string>;
  private setPropIds: Set<string>;
  private heldPropIds: Set<string>;
  private decisionProvider: DecisionProvider | null = null;

  constructor(
    characterIds: string[],
    propIds: string[],
    private stateMachine?: ContinuityStateMachine,
    private llmProvider?: LLMProvider,
    private knownBeatIds?: Set<string>,
    propPrompts?: { id: string; prompt: string; placement?: any }[],
    locationIds?: string[],
    validZoneIds?: string[],
    setPropIds?: string[],
    decisionProvider?: DecisionProvider,
  ) {
    if (isDecisionGateEnabled()) {
      const isOllamaLlm =
        !llmProvider?.apiKey &&
        typeof (llmProvider as any)?.getProviderName === 'function';
      const candidate: DecisionProvider | null =
        decisionProvider ||
        (llmProvider?.apiKey
          ? new GeminiDecisionProvider({ apiKey: llmProvider.apiKey })
          : isOllamaLlm && process.env.OLLAMA_DECISION_MODEL?.trim()
            ? new OllamaDecisionProvider()
            : null);
      if (candidate && candidate.isAvailable()) {
        this.decisionProvider = candidate;
      }
    }
    // Build the set of all valid subject/speaker IDs
    const allPropIds = [...new Set([...propIds, ...(setPropIds || [])])];
    this.validIds = new Set([...characterIds, ...allPropIds]);
    this.characterIds = new Set(characterIds.map(c => c.toUpperCase()));
    this.locationIds = new Set((locationIds || []).map(l => l.toUpperCase()));
    this.validZoneIds = new Set(
      (validZoneIds || [])
        .map((z: any) =>
          String(typeof z === 'string' ? z : (z?.id || z?.name || ''))
            .trim()
            .toLowerCase()
            .replace(/^\{|\}$/g, '')
        )
        .filter(Boolean)
    );
    this.setPropIds = new Set(
      (setPropIds || [])
        .map((p: any) => String(typeof p === 'string' ? p : (p?.id || p?.name || '')).trim().replace(/^\$/, '').toUpperCase())
        .filter(Boolean)
    );
    this.heldPropIds = new Set();

    // Build prop ID → prompt text map
    this.propPromptMap = new Map();
    for (const p of (propPrompts || [])) {
      this.propPromptMap.set(p.id, p.prompt);
      const placement = (p as any).placement;
      if (
        (typeof placement === 'string' && /\bheld\s*\(/i.test(placement)) ||
        (placement && typeof placement === 'object' && placement.character)
      ) {
        this.heldPropIds.add(p.id.trim().toUpperCase());
      }
    }

    // Build fuzzy alias map for common prop ID mismatches
    // e.g. COAT → TRENCH_COAT, DECANTER → CRYSTAL_DECANTER
    this.idAliases = new Map();
    for (const id of [...characterIds, ...allPropIds]) {
      // Map each suffix to the full ID
      const parts = id.split('_');
      for (let i = 1; i < parts.length; i++) {
        const suffix = parts.slice(i).join('_');
        if (suffix.length >= 3 && !this.validIds.has(suffix)) {
          this.idAliases.set(suffix, id);
        }
      }
    }
  }

  private buildPostureContradictionRules(
    charId: string,
    posture: string,
    zone: string,
    hasEndPostureTransition: boolean,
  ): string {
    const lines: string[] = [];
    if (!hasEndPostureTransition && posture === 'seated') {
      lines.push(`- Does the text describe ${charId} as standing, rising, getting up, walking, moving, or in any posture other than seated?`);
    }
    if (!hasEndPostureTransition && posture === 'standing') {
      lines.push(`- Does the text describe ${charId} as sitting down, seated, in a chair, or in any posture other than standing?`);
    }
    lines.push(
      hasEndPostureTransition
        ? `- Does the text describe ${charId} walking across the room to another zone (instead of simply rising/changing posture in place at ${zone})?`
        : `- Does the text describe ${charId} at a different location/zone than ${zone}? (e.g., walking to another zone, being at a different zone)`,
    );
    if (!hasEndPostureTransition) {
      lines.push(`- Does the text describe ${charId} performing a posture transition (e.g., "rises from chair", "sits down") that should not happen at this beat?`);
    }
    return lines.join('\n');
  }

  private async screenPostureContradictionsBatch(
    shots: ShotForValidation[],
  ): Promise<Map<string, boolean> | null> {
    if (!this.stateMachine || !this.llmProvider || !this.decisionProvider?.isAvailable()) {
      return null;
    }

    const checks: Array<{
      key: string;
      shotId: string;
      charId: string;
      knownStateDesc: string;
      rules: string;
    }> = [];
    const shotTextById = new Map<string, string>();

    const charIds = this.stateMachine.getCharacterIds();
    for (const shot of shots) {
      if (!shot.beat) continue;
      for (const charId of charIds) {
        const actorState = (this.stateMachine as any).getState(shot.beat)?.actors.get(charId);
        if (!actorState?.posture) continue;
        const endActorState =
          shot.end_beat && shot.end_beat !== shot.beat
            ? (this.stateMachine as any).getState(shot.end_beat)?.actors.get(charId)
            : undefined;
        const hasEndPostureTransition = Boolean(
          endActorState?.posture && endActorState.posture !== actorState.posture,
        );
        const charNorm = charId.toLowerCase().replace(/[._-]/g, ' ').replace(/\s+/g, ' ');
        const detailsNorm = shot.visual_details.toLowerCase().replace(/[._-]/g, ' ').replace(/\s+/g, ' ');
        const charTokens = charNorm.split(' ').filter(t => t.length > 2);
        const isMentioned = detailsNorm.includes(charNorm) || charTokens.some(t => detailsNorm.includes(t));
        if (!isMentioned) continue;

        const posture = actorState.posture;
        const zone = actorState.zone;
        const endPosture = endActorState?.posture || posture;
        const knownStateDesc = hasEndPostureTransition
          ? `Starts ${posture.toUpperCase()} at ${zone}, and transitions in-place to ${endPosture.toUpperCase()} at ${zone} at the end of the shot (walking to another zone happens in the NEXT shot)`
          : `${posture.toUpperCase()} at ${zone}`;

        shotTextById.set(shot.shot_id, shot.visual_details);
        checks.push({
          key: `${shot.shot_id}::${charId}`,
          shotId: shot.shot_id,
          charId,
          knownStateDesc,
          rules: this.buildPostureContradictionRules(charId, posture, zone, hasEndPostureTransition),
        });
      }
    }

    if (checks.length === 0) return null;

    const screenMap = new Map<string, boolean>();
    const BATCH_LIMIT = 500;
    try {
      for (let i = 0; i < checks.length; i += BATCH_LIMIT) {
        const chunk = checks.slice(i, i + BATCH_LIMIT);
        const chunkShotIds = new Set(chunk.map(c => c.shotId));
        const inputBlocks: DecisionInputContent[] = [];
        for (const sid of chunkShotIds) {
          inputBlocks.push(buildTextBlock(`[${sid}] ${shotTextById.get(sid) || ''}`));
        }
        const questions: Record<string, DecisionQuestion> = {};
        chunk.forEach((c, idx) => {
          const qKey = `q_${idx}`;
          questions[qKey] = {
            type: 'noul',
            instructions: `In [${c.shotId}], does the visual description contradict ${c.charId}'s known state (${c.knownStateDesc})?\n${c.rules}`,
            criteria: {
              true_description: 'The shot description contradicts the character posture, zone, or permitted transition.',
              false_description: 'The shot description is consistent with the known posture and zone.',
            },
          };
        });

        const res = await this.decisionProvider.evaluate(inputBlocks, questions, {
          purpose: 'shot_posture_batch_screen',
          timeoutMs: 45000,
        });
        chunk.forEach((c, idx) => {
          const ans = GeminiDecisionProvider.getNoul(res.answers, `q_${idx}`);
          // Conservative: flag as needing LLM rewrite if P(contradiction) >= 0.50 or low confidence
          const flagged = !ans || ans.noul >= 0.5 || ans.confidence < 0.7;
          screenMap.set(c.key, flagged);
        });
      }
      return screenMap;
    } catch (err) {
      console.warn(`[ShotValidator] Batched Decision posture screening failed (falling back to per-shot LLM): ${(err as Error).message}`);
      return null;
    }
  }

  async validate(shots: ShotForValidation[]): Promise<ValidationResult> {
    const issues: ValidationIssue[] = [];

    for (const shot of shots) {
      // 0. Resolve raw prop IDs in visual_details and dramatic_intent to prompt text
      //    (For props already modeled in the 3D set inventory, resolve to a clean noun phrase rather than
      //    splicing pre-staging hypothetical appearance prompts that can contradict the 3D set mesh.)
      if (this.propPromptMap.size > 0) {
        for (const [propId, promptText] of this.propPromptMap) {
          const isSetProp = this.setPropIds.has(propId.toUpperCase());
          const cleanReplacement = isSetProp
            ? propId.toLowerCase().replace(/_/g, ' ')
            : promptText.replace(/\.+$/, '');
          if (shot.visual_details.includes(propId)) {
            shot.visual_details = shot.visual_details
              .split(`$${propId}`)
              .join(cleanReplacement)
              .split(propId)
              .join(cleanReplacement);
            issues.push({
              shot_id: shot.shot_id,
              severity: 'fixed',
              field: 'visual_details',
              message: `Resolved raw prop ID "${propId}" → "${cleanReplacement.substring(0, 40)}..."`,
              auto_fixed: true,
            });
          }
          if (shot.dramatic_intent && shot.dramatic_intent.includes(propId)) {
            shot.dramatic_intent = shot.dramatic_intent
              .split(`$${propId}`)
              .join(cleanReplacement)
              .split(propId)
              .join(cleanReplacement);
          }
        }
      }

      // 1. Normalize shot_type
      this.normalizeEnum(shot, 'shot_type', SHOT_TYPE_ALIASES, VALID_SHOT_TYPES, issues);

      // 2. Normalize camera_movement
      this.normalizeCameraMovement(shot, issues);

      // 3. Validate and fix subject ID (infer from shot context if missing or set to a standing-set action zone)
      if (!shot.subject || this.isActionZoneId(shot.subject)) {
        const prevSubj = shot.subject;
        const inferred = this.inferSubjectFromContext(shot);
        if (prevSubj || shot.blocking_anchor) {
          issues.push({
            shot_id: shot.shot_id,
            severity: 'fixed',
            field: 'subject',
            message: prevSubj
              ? `Action zone "${prevSubj}" used as subject → resolved to "${inferred}"`
              : `Missing subject → inferred "${inferred}" from shot context`,
            auto_fixed: true,
          });
        }
        shot.subject = inferred;
      } else {
        shot.subject = this.resolveId(shot.shot_id, 'subject', shot.subject, issues);
      }

      // 4. Validate and fix dialogue speaker_id
      if (shot.dialogue?.speaker_id) {
        shot.dialogue.speaker_id = this.resolveId(
          shot.shot_id, 'dialogue.speaker_id', shot.dialogue.speaker_id, issues,
        );
      }

      // 4a. Enforce INSERT vs Gesture MCU discipline and resolve interacting_characters
      this.normalizeInsertAndHandShot(shot, issues);

      // 4b. Set-aware zone & prop validation (when .blend / standing set inventory is provided)
      if (this.validZoneIds.size > 0 && shot.blocking_anchor) {
        const rawAnchor = shot.blocking_anchor.trim().replace(/^\{|\}$/g, '');
        const lowerAnchor = rawAnchor.toLowerCase();
        const upperAnchor = rawAnchor.toUpperCase();
        if (upperAnchor === 'ROOM_CENTER') {
          issues.push({
            shot_id: shot.shot_id,
            severity: 'fixed',
            field: 'blocking_anchor',
            message: `Invalid set zone "${shot.blocking_anchor}" → auto-corrected to "room.center"`,
            auto_fixed: true,
          });
          shot.blocking_anchor = 'room.center';
        }
        const normalizedAnchor = shot.blocking_anchor.trim().replace(/^\{|\}$/g, '');
        const normalizedLower = normalizedAnchor.toLowerCase();
        const normalizedUpper = normalizedAnchor.toUpperCase();
        const isSpatialAnchor =
          ['ROOM', 'ROOM.CENTER', 'CENTER', 'ENVIRONMENT', 'SET', 'LOCATION', 'ALL', 'ENSEMBLE', 'CAST', 'SCENE'].includes(normalizedUpper) ||
          /^ROOM\.(?:WALL_[NSEW]|CORNER_(?:NE|NW|SE|SW)|CEILING_CENTER)$/.test(normalizedUpper) ||
          normalizedAnchor.includes('+') ||
          normalizedAnchor.includes('&');
        const isKnownActorOrProp = this.validIds.has(normalizedAnchor) || this.validIds.has(normalizedUpper);
        if (!isSpatialAnchor && (!isKnownActorOrProp || this.isActionZoneId(normalizedAnchor))) {
          if (!this.validZoneIds.has(normalizedLower)) {
            const resolvedZone = this.resolveZoneId(normalizedAnchor, shot);
            if (resolvedZone && resolvedZone !== normalizedLower) {
              issues.push({
                shot_id: shot.shot_id,
                severity: 'fixed',
                field: 'blocking_anchor',
                message: `Invalid set zone "${shot.blocking_anchor}" → auto-corrected to "${resolvedZone}"`,
                auto_fixed: true,
              });
              shot.blocking_anchor = resolvedZone;
            } else {
              issues.push({
                shot_id: shot.shot_id,
                severity: 'warning',
                field: 'blocking_anchor',
                message: `Zone "${shot.blocking_anchor}" not found in set ActionZones (${Array.from(this.validZoneIds).join(', ')})`,
              });
            }
          } else if (shot.blocking_anchor !== normalizedLower) {
            shot.blocking_anchor = normalizedLower;
          }
        }
      }

      if (this.setPropIds.size > 0 && shot.subject) {
        const subjUpper = shot.subject.trim().toUpperCase();
        const isChar = this.characterIds.has(subjUpper);
        const isSpatial = ['ROOM', 'ROOM.CENTER', 'CENTER', 'ENVIRONMENT', 'SET', 'LOCATION', 'ALL', 'ENSEMBLE', 'CAST', 'SCENE'].includes(subjUpper) || subjUpper.includes('+');
        const isHeldProp = this.heldPropIds.has(subjUpper) || Boolean(this.stateMachine?.isPropHeld(subjUpper));
        if (!isChar && !isSpatial && !isHeldProp && !this.setPropIds.has(subjUpper)) {
          const matchedSetProp = this.resolveSetPropId(subjUpper);
          if (matchedSetProp && matchedSetProp !== subjUpper) {
            issues.push({
              shot_id: shot.shot_id,
              severity: 'fixed',
              field: 'subject',
              message: `Prop "${shot.subject}" not in 3D set → auto-corrected to placed set prop "${matchedSetProp}"`,
              auto_fixed: true,
            });
            shot.subject = matchedSetProp;
          } else {
            issues.push({
              shot_id: shot.shot_id,
              severity: 'warning',
              field: 'subject',
              message: `Prop "${shot.subject}" is not placed in the 3D set inventory (${Array.from(this.setPropIds).join(', ')})`,
            });
          }
        }
      }

      // 5. Required fields with defaults
      if (!shot.director_priority || !['must', 'should', 'could'].includes(shot.director_priority)) {
        if (shot.director_priority) {
          issues.push({
            shot_id: shot.shot_id,
            severity: 'fixed',
            field: 'director_priority',
            message: `Invalid value "${shot.director_priority}" → defaulted to "should"`,
            auto_fixed: true,
          });
        } else {
          issues.push({
            shot_id: shot.shot_id,
            severity: 'fixed',
            field: 'director_priority',
            message: `Missing director_priority → defaulted to "should"`,
            auto_fixed: true,
          });
        }
        shot.director_priority = 'should';
      }

      if (!shot.dramatic_intent) {
        const fallback = shot.dialogue
          ? `Deliver dialogue: "${shot.dialogue.text.substring(0, 40)}..."`
          : `Visual coverage: ${shot.visual_details.substring(0, 50)}...`;
        shot.dramatic_intent = fallback;
        issues.push({
          shot_id: shot.shot_id,
          severity: 'fixed',
          field: 'dramatic_intent',
          message: `Missing dramatic_intent → auto-derived from ${shot.dialogue ? 'dialogue' : 'visual_details'}`,
          auto_fixed: true,
        });
      }

      if (!shot.beat) {
        shot.beat = 'beat_01';
        issues.push({
          shot_id: shot.shot_id,
          severity: 'fixed',
          field: 'beat',
          message: 'Missing beat → defaulted to "beat_01"',
          auto_fixed: true,
        });
      }
    }

    // Batch-screen posture/position checks across all shots in one Decisions prefill pass
    const postureScreenMap = await this.screenPostureContradictionsBatch(shots);

    for (const shot of shots) {
      // 6. Blocking & posture contradiction check with auto-fix
      if (this.stateMachine && shot.beat) {
        const charIds = this.stateMachine.getCharacterIds();
        for (const charId of charIds) {
          const actorState = (this.stateMachine as any).getState(shot.beat)?.actors.get(charId);
          if (!actorState?.posture) continue;
          const endActorState =
            shot.end_beat && shot.end_beat !== shot.beat
              ? (this.stateMachine as any).getState(shot.end_beat)?.actors.get(charId)
              : undefined;
          const hasEndPostureTransition = Boolean(
            endActorState?.posture && endActorState.posture !== actorState.posture
          );

          const charNorm = charId.toLowerCase().replace(/[._-]/g, ' ').replace(/\s+/g, ' ');
          const detailsNorm = shot.visual_details.toLowerCase().replace(/[._-]/g, ' ').replace(/\s+/g, ' ');
          const charTokens = charNorm.split(' ').filter(t => t.length > 2);
          const isMentioned = detailsNorm.includes(charNorm) || charTokens.some(t => detailsNorm.includes(t));

          // Check if this character is even mentioned in visual_details
          if (!isMentioned) continue;

          const posture = actorState.posture; // 'seated', 'standing', 'crouching', etc.
          const zone = actorState.zone;
          const endPosture = endActorState?.posture || posture;

          const checkKey = `${shot.shot_id}::${charId}`;
          const screenedFlagged = postureScreenMap ? postureScreenMap.get(checkKey) : undefined;
          if (this.llmProvider && screenedFlagged !== false) {
            // LLM-based semantic posture check
            try {
              const PostureCheckSchema = z.object({
                has_contradiction: z.boolean(),
                rewritten_text: z.string().optional(),
                contradiction_description: z.string().optional(),
              });
              const knownStateDesc = hasEndPostureTransition
                ? `Starts ${posture.toUpperCase()} at ${zone}, and transitions in-place to ${endPosture.toUpperCase()} at ${zone} at the end of the shot (walking to another zone happens in the NEXT shot)`
                : `${posture.toUpperCase()} at ${zone}`;
              const contradictionRules = this.buildPostureContradictionRules(
                charId,
                posture,
                zone,
                hasEndPostureTransition,
              );
              const result = await this.llmProvider.generateObject(
                `Check if this shot description contradicts the character's known posture and position.

Character: ${charId}
Known state: ${knownStateDesc}
Shot visual_details: "${shot.visual_details}"

CONTRADICTIONS TO CHECK:
${contradictionRules}

If ANY contradiction exists, set has_contradiction=true and provide concise rewritten_text (under 60 words) that corrects the posture/position to match "${knownStateDesc}" while preserving the rest of the description.
If no contradiction exists, set has_contradiction=false.`,
                PostureCheckSchema,
                'You are a script supervisor checking for continuity errors. Be concise and precise. Output a brief JSON response without looping.',
                { httpOptions: { timeout: 30000 } }
              );

              if (result.has_contradiction && result.rewritten_text) {
                issues.push({
                  shot_id: shot.shot_id,
                  severity: 'fixed',
                  field: 'visual_details',
                  message: `LLM auto-fixed posture/position contradiction for ${charId} (should be ${knownStateDesc}): ${result.contradiction_description || 'character described in wrong posture or position'}`,
                  auto_fixed: true,
                });
                shot.visual_details = result.rewritten_text;
              }
            } catch (e) {
              // Fall through to deterministic fallback
              if (posture === 'seated' && !hasEndPostureTransition) {
                this.deterministicPostureFix(shot, charNorm, charId, issues);
              }
            }
          } else if (posture === 'seated' && !hasEndPostureTransition) {
            // Deterministic fallback: keyword matching (only for seated when not transitioning posture)
            this.deterministicPostureFix(shot, charNorm, charId, issues);
          }
        }

        // Auto-correct off-set character subject or postures if beat has authoritative actors
        const activeBeatState = this.stateMachine.getState(shot.beat);
        if (activeBeatState && activeBeatState.actors.size > 0) {
          if (
            shot.subject &&
            this.characterIds.has(shot.subject.toUpperCase()) &&
            !activeBeatState.actors.has(shot.subject)
          ) {
            const prevSubj = shot.subject;
            const fallbackActor =
              (shot.dialogue?.speaker_id && activeBeatState.actors.has(shot.dialogue.speaker_id))
                ? shot.dialogue.speaker_id
                : Array.from(activeBeatState.actors.keys())[0];
            shot.subject = fallbackActor;
            if (shot.blocking_anchor === prevSubj) {
              shot.blocking_anchor = fallbackActor;
            }
            issues.push({
              shot_id: shot.shot_id,
              severity: 'fixed',
              field: 'subject',
              message: `Subject "${prevSubj}" not in active beat "${shot.beat}" → auto-corrected to "${fallbackActor}"`,
              auto_fixed: true,
            });
          }
          if (shot.character_postures) {
            for (const cid of Object.keys(shot.character_postures)) {
              if (!activeBeatState.actors.has(cid)) {
                delete shot.character_postures[cid];
              }
            }
          }
          if (shot.character_poses) {
            for (const cid of Object.keys(shot.character_poses)) {
              if (!activeBeatState.actors.has(cid)) {
                delete shot.character_poses[cid];
              }
            }
            if (Object.keys(shot.character_poses).length === 0) {
              delete shot.character_poses;
            }
          }
        }

        // Structured invariant validation against authoritative world state
        const structuredViolations = this.stateMachine.validateStructuredShot(shot, this.setPropIds);
        for (const v of structuredViolations) {
          issues.push({
            shot_id: shot.shot_id,
            severity: 'warning',
            field: 'character_postures',
            message: `Structured blocking contradiction: ${v}`,
          });
        }

        if (shot.subject) {
          const violations = this.stateMachine.validateShotBlocking(
            shot.visual_details, shot.subject, shot.beat, shot.end_beat,
          );
          for (const v of violations) {
            issues.push({
              shot_id: shot.shot_id,
              severity: 'warning',
              field: 'visual_details',
              message: `Blocking contradiction: ${v}`,
            });
          }
        }
      }

      // 7. Multi-character single-shot heuristic & OTS auto-promotion
      // Auto-fix shots whose visual_details explicitly describe OTS framing to shot_type "OTS".
      const vdLower = (shot.visual_details || '').toLowerCase();
      let shotTypeUpper = (shot.shot_type || '').toUpperCase();
      const hasSpokenLine = Boolean(shot.dialogue?.text?.trim() && shot.dialogue?.speaker_id?.trim());
      const vdDescribesWidePair = /\b(?:wide\b|full\s+shot|across\s+the\s+(?:room|counter|table|bunker|shop|space)|distant\b)/i.test(vdLower);

      if (vdLower.includes('over-the-shoulder') && !shotTypeUpper.includes('OTS') && !(hasSpokenLine && vdDescribesWidePair)) {
        const prevType = shot.shot_type;
        shot.shot_type = 'OTS';
        if (shot.camera) shot.camera.shot_type = 'OTS';
        shotTypeUpper = 'OTS';
        issues.push({
          shot_id: shot.shot_id,
          severity: 'fixed',
          field: 'shot_type',
          message: `visual_details describes OTS framing but shot_type was ${prevType} → auto-fixed to OTS`,
          auto_fixed: true,
        });
      } else if ((vdLower.includes('two-shot') || vdLower.includes('two shot')) && ['ECU', 'CU', 'MCU', 'MS'].includes(shotTypeUpper) && !(hasSpokenLine && vdDescribesWidePair)) {
        const prevType = shot.shot_type;
        shot.shot_type = '2S';
        if (shot.camera) shot.camera.shot_type = '2S';
        shotTypeUpper = '2S';
        issues.push({
          shot_id: shot.shot_id,
          severity: 'fixed',
          field: 'shot_type',
          message: `visual_details describes two-shot framing but shot_type was ${prevType} → auto-fixed to 2S`,
          auto_fixed: true,
        });
      }

      // Flag tight shots (ECU/CU/MCU) whose visual_details describe 2+ distinct human characters
      // performing independent active actions — physically impossible in tight close-up framing.
      // Mentions that are merely background staging, gaze targets, or possessive speech/concept references
      // do not count as foreground human bodies.
      // For MS (medium shot), a medium shot comfortably frames two people (e.g. waist up across a desk);
      // if it has a compound subject, auto-promote to 2S (two-shot).
      if (['ECU', 'CU', 'MCU'].includes(shotTypeUpper)) {
        const foregroundText = this.filterForegroundText(shot.visual_details);
        const onCameraCharacterIds = [...this.characterIds].filter(
          id => !this.stateMachine?.isOffScreenCharacter(id),
        );
        const charactersInDetails = this.countCharactersInText(
          foregroundText, onCameraCharacterIds,
        );

        if (charactersInDetails >= 2) {
          const hasIndependentActions = /\b(watches|watching|listening)\b/i.test(foregroundText) ||
            /\bwhile\s+(?![a-z]+ing\b)(?!(?:he|she|it|they|his|her|their)\b)[a-z]+/i.test(foregroundText) ||
            /\bas\s+(?!(?:he|she|it|they|his|her|their)\b)[a-z]+/i.test(foregroundText);
          const isGazeTargetOnly = /\b(looking\s+(?:down\s+|up\s+|across\s+)?at|facing|turns\s+to|toward)\s+[A-Z_a-z]+/i.test(foregroundText);
          if (hasIndependentActions && !isGazeTargetOnly) {
            issues.push({
              shot_id: shot.shot_id,
              severity: 'warning',
              field: 'visual_details',
              message: `${shotTypeUpper} tight shot describes ${charactersInDetails} characters performing independent actions — may be impossible in a single close-up frame. Consider splitting into separate shots or using WS/2S.`,
            });
          }
        }
      } else if (shotTypeUpper === 'MS') {
        if (shot.subject && (shot.subject.includes('+') || shot.subject.includes('&'))) {
          shot.shot_type = '2S';
          if (shot.camera) shot.camera.shot_type = '2S';
          issues.push({
            shot_id: shot.shot_id,
            severity: 'fixed',
            field: 'shot_type',
            message: `MS shot has compound subject "${shot.subject}" → auto-promoted to "2S" (two-shot)`,
            auto_fixed: true,
          });
        }
      }

      // 8. Prompt hygiene lint for visual_details
      // Ensures visual_details is present-tense, visual-only, no motive/plot language.
      if (shot.visual_details) {
        // Auto-fix: double periods
        if (shot.visual_details.includes('..')) {
          shot.visual_details = shot.visual_details.replace(/\.{2,}/g, '.');
          issues.push({
            shot_id: shot.shot_id,
            severity: 'fixed',
            field: 'visual_details',
            message: 'Auto-fixed double periods in visual_details',
            auto_fixed: true,
          });
        }

        // Warn: past tense indicators
        const pastTensePatterns = /\b(walked|had been|was standing|were sitting|had left|turned away|looked back|realized|decided|knew that|felt that)\b/i;
        const pastMatch = shot.visual_details.match(pastTensePatterns);
        if (pastMatch) {
          issues.push({
            shot_id: shot.shot_id,
            severity: 'warning',
            field: 'visual_details',
            message: `Past-tense language detected ("${pastMatch[0]}") — visual_details should be present-tense for video generation`,
          });
        }

        // Warn: motive/plot/non-visual language
        const motivePatterns = /\b(because|though|realizes? that|plans? to|thinks? about|feels? that|knows? that|remembers?|recalls?|intends?|wonders?\s+(?:if|whether|about|why|how|that)|considers?)\b/i;
        const motiveMatch = shot.visual_details.match(motivePatterns);
        if (motiveMatch) {
          issues.push({
            shot_id: shot.shot_id,
            severity: 'warning',
            field: 'visual_details',
            message: `Non-visual/motive language detected ("${motiveMatch[0]}") — keep "why" in dramatic_intent, not visual_details`,
          });
        }
      }
    }

    // 9. Beat↔shot bidirectional integrity
    if (this.knownBeatIds && this.knownBeatIds.size > 0) {
      // Forward: every shot's beat must exist
      for (const shot of shots) {
        if (shot.beat && !this.knownBeatIds.has(shot.beat)) {
          const normalized = shot.beat.replace(/^beat_0*(\d+)$/, 'beat_$1');
          if (this.knownBeatIds.has(normalized)) {
            shot.beat = normalized;
            issues.push({
              shot_id: shot.shot_id,
              severity: 'fixed',
              field: 'beat',
              message: `Auto-normalized beat "${shot.beat}" to "${normalized}"`,
            });
            continue;
          }
          issues.push({
            shot_id: shot.shot_id,
            severity: 'error',
            field: 'beat',
            message: `Shot references beat "${shot.beat}" which does not exist in the beats array. Known beats: ${[...this.knownBeatIds].join(', ')}`,
          });
        }
      }
      // Reverse: every beat must have ≥1 shot
      for (const beatId of this.knownBeatIds) {
        // Skip implicit preamble beat_1 if other explicit beats have coverage
        if (beatId === 'beat_1' && shots.some(s => s.beat && s.beat !== 'beat_1')) continue;
        const hasShotInBeat = shots.some(s => s.beat === beatId);
        if (!hasShotInBeat) {
          issues.push({
            shot_id: 'scene',
            severity: 'warning',
            field: 'beat',
            message: `Beat "${beatId}" has no shots — consider removing from beats array or adding coverage`,
          });
        }
      }
    }

    // 10. Eyeline mirror validation
    // Dialogue partners' look_directions must oppose (frame_left ↔ frame_right).
    // Also propagate look_direction to reaction CUs based on subject's canonical direction.
    {
      // Build canonical look_direction per character from dialogue shots
      const canonicalLook = new Map<string, string>();
      for (const shot of shots) {
        if (shot.dialogue?.speaker_id && shot.look_direction && shot.subject) {
          if (!canonicalLook.has(shot.subject)) {
            canonicalLook.set(shot.subject, shot.look_direction);
          }
        }
      }

      // Check dialogue pairs for mirror violations
      for (let i = 0; i < shots.length - 1; i++) {
        const a = shots[i];
        const b = shots[i + 1];
        if (!a.dialogue?.speaker_id || !b.dialogue?.speaker_id) continue;
        if (a.dialogue.speaker_id === b.dialogue.speaker_id) continue;
        if (!a.look_direction || !b.look_direction) continue;

        if (a.look_direction === b.look_direction) {
          // Same direction = looking past each other. Fix: flip b to oppose a.
          const flipped = a.look_direction === 'frame_right' ? 'frame_left' : 'frame_right';
          issues.push({
            shot_id: b.shot_id,
            severity: 'fixed',
            field: 'look_direction',
            message: `Eyeline mirror fix: ${b.dialogue.speaker_id} flipped from ${b.look_direction} to ${flipped} (must oppose ${a.dialogue.speaker_id}'s ${a.look_direction})`,
            auto_fixed: true,
          });
          b.look_direction = flipped;
          // Update canonical
          canonicalLook.set(b.subject || b.dialogue.speaker_id, flipped);
        }
      }

      // Propagate to reaction CUs and OTS stubs missing look_direction
      for (const shot of shots) {
        if (shot.look_direction) continue; // already has one
        const subj = shot.subject;
        if (!subj) continue;
        const canonical = canonicalLook.get(subj);
        if (canonical) {
          shot.look_direction = canonical;
          issues.push({
            shot_id: shot.shot_id,
            severity: 'fixed',
            field: 'look_direction',
            message: `Propagated look_direction ${canonical} from ${subj}'s canonical direction`,
            auto_fixed: true,
          });
        }
      }
    }

    // 11. Type/description/subject agreement lint
    for (const shot of shots) {
      const shotTypeUpper = (shot.shot_type || '').toUpperCase();
      const vdLower = (shot.visual_details || '').toLowerCase();

      // OTS framing described but shot_type is not OTS
      if (vdLower.includes('over-the-shoulder') && !shotTypeUpper.includes('OTS')) {
        const prevType = shot.shot_type;
        shot.shot_type = 'OTS';
        if (shot.camera) shot.camera.shot_type = 'OTS';
        issues.push({
          shot_id: shot.shot_id,
          severity: 'fixed',
          field: 'shot_type',
          message: `visual_details describes OTS framing but shot_type was ${prevType} → auto-fixed to OTS`,
          auto_fixed: true,
        });
      }

      // Subject/description mismatch: visual_details frames one character but subject is another
      if (shot.subject && this.validIds.has(shot.subject)) {
        const vdNorm = vdLower.replace(/[._-]/g, ' ').replace(/\s+/g, ' ');
        const subjectNorm = shot.subject.toLowerCase().replace(/[._-]/g, ' ').replace(/\s+/g, ' ');
        const subjectTokens = subjectNorm.split(' ').filter(t => t.length > 2);
        const isSubjectMentioned = vdNorm.includes(subjectNorm) || subjectTokens.some(t => vdNorm.includes(t));

        // Find all character IDs mentioned in visual_details
        const mentionedChars: string[] = [];
        for (const id of this.validIds) {
          const idNorm = id.toLowerCase().replace(/[._-]/g, ' ').replace(/\s+/g, ' ');
          const idTokens = idNorm.split(' ').filter(t => t.length > 2);
          if (vdNorm.includes(idNorm) || idTokens.some(t => vdNorm.includes(t))) {
            mentionedChars.push(id);
          }
        }

        // If visual_details mentions characters/props but NOT the declared subject, auto-correct for tight single-subject shots
        if (mentionedChars.length > 0 && !isSubjectMentioned) {
          const humanChars = mentionedChars.filter(id => this.characterIds.has(id));
          const candidates = (shotTypeUpper !== 'INSERT' && humanChars.length > 0) ? humanChars : mentionedChars;
          let earliestEntity = candidates[0];
          let earliestIndex = Infinity;
          for (const id of candidates) {
            const idNorm = id.toLowerCase().replace(/[._-]/g, ' ');
            const idx = vdNorm.indexOf(idNorm);
            if (idx !== -1 && idx < earliestIndex) {
              earliestIndex = idx;
              earliestEntity = id;
            }
          }

          const tightFraming = ['CU', 'MCU', 'ECU', 'INSERT'].includes(shotTypeUpper);
          if (tightFraming && earliestEntity !== shot.subject) {
            const oldSubject = shot.subject;
            shot.subject = earliestEntity;
            issues.push({
              shot_id: shot.shot_id,
              severity: 'fixed',
              field: 'subject',
              message: `${shotTypeUpper} shot subject auto-corrected from "${oldSubject}" to "${earliestEntity}" based on visual framing`,
              auto_fixed: true,
            });
          } else if (candidates.length === 1 && candidates[0] !== shot.subject) {
            const oldSubject = shot.subject;
            shot.subject = candidates[0];
            issues.push({
              shot_id: shot.shot_id,
              severity: 'fixed',
              field: 'subject',
              message: `visual_details frames ${candidates[0]} but subject was ${oldSubject} → auto-fixed to ${candidates[0]}`,
              auto_fixed: true,
            });
          }
        }
      }
    }

    // 11b. Duplicate dialogue deduplication
    // Ensure identical dialogue lines are not duplicated across multiple shots (e.g. a prop insert /
    // listener reaction shot AND a speaker dialogue shot).
    {
      const dialogueGroups = new Map<string, ShotForValidation[]>();
      for (const shot of shots) {
        if (!shot.dialogue?.text) continue;
        const normText = shot.dialogue.text.trim().toLowerCase().replace(/\s+/g, ' ');
        if (!normText) continue;
        const loopKey = shot.loop_iteration !== undefined ? String(shot.loop_iteration) : '';
        const speakerKey = (shot.dialogue.speaker_id || '').toUpperCase();
        const key = `${loopKey}|${speakerKey}|${normText}`;
        const list = dialogueGroups.get(key) || [];
        list.push(shot);
        dialogueGroups.set(key, list);
      }

      const scoreDialogueOwner = (shot: ShotForValidation): number => {
        let score = 0;
        const speaker = (shot.dialogue?.speaker_id || '').toUpperCase();
        const subj = (shot.subject || '').toUpperCase();
        const role = (shot.dramatic_role || '').toLowerCase();
        const st = (shot.shot_type || '').toUpperCase();

        if (role === 'accent' || role === 'insert' || role === 'reaction') score -= 50;
        if (role === 'dialogue_core' || role === 'pivot' || role === 'climax') score += 25;
        if (st === 'INSERT' || st === 'ECU') score -= 40;

        if (subj && speaker) {
          const subjParts = subj.split(/[+&,]/).map(s => s.trim());
          if (subj === speaker || subjParts.includes(speaker)) {
            score += 30;
          } else if (this.characterIds.has(subj)) {
            score -= 40;
          } else if (this.validIds.has(subj)) {
            score -= 50;
          }
        }
        return score;
      };

      for (const [, group] of dialogueGroups) {
        if (group.length < 2) continue;
        let bestShot = group[0];
        let bestScore = scoreDialogueOwner(bestShot);
        for (let i = 1; i < group.length; i++) {
          const s = scoreDialogueOwner(group[i]);
          if (s > bestScore) {
            bestScore = s;
            bestShot = group[i];
          }
        }

        for (const shot of group) {
          if (shot === bestShot) continue;
          const dupText = shot.dialogue?.text || '';
          shot.dialogue = undefined;
          if (shot.audio?.dialogue_timing) {
            delete shot.audio.dialogue_timing;
          }
          const st = (shot.shot_type || '').toUpperCase();
          const role = (shot.dramatic_role || '').toLowerCase();
          const subj = (shot.subject || '').toUpperCase();
          const isPropSubj = Boolean(subj && !this.characterIds.has(subj) && this.validIds.has(subj));
          if (shot.target_duration_seconds > 4.0) {
            shot.target_duration_seconds = (st === 'INSERT' || st === 'ECU' || role === 'accent' || role === 'insert' || isPropSubj) ? 2.5 : 3.0;
          }
          issues.push({
            shot_id: shot.shot_id,
            severity: 'fixed',
            field: 'dialogue',
            message: `Removed duplicate dialogue "${dupText.substring(0, 40)}..." (kept on ${bestShot.shot_id})`,
            auto_fixed: true,
          });
        }
      }
    }

      // 11c. Talking-character camera proximity enforcement
      // Video generation models require talking characters to be framed at conversational proximity
      // (MCU/CU/close MS, >= 50mm lens, <= 2.0m distance) so mouth articulation has sufficient spatial
      // resolution without forcing the diffusion model to hallucinate a foreground copy of the speaker.
    for (const shot of shots) {
      const dlgText = shot.dialogue?.text?.trim();
      const rawSpeaker = shot.dialogue?.speaker_id?.trim();
      if (!dlgText || !rawSpeaker) continue;

      const speakerId = rawSpeaker.toUpperCase();
      if (!this.characterIds.has(speakerId)) continue;

      const shotTypeUpper = (shot.shot_type || '').toUpperCase();
      const subjUpper = (shot.subject || '').trim().toUpperCase();
      const isPropSubj = Boolean(
        shotTypeUpper === 'INSERT' ||
        (subjUpper && !this.characterIds.has(subjUpper) && this.validIds.has(shot.subject!))
      );
      if (isPropSubj) continue;

      const beatState = (this.stateMachine && shot.beat) ? this.stateMachine.getState(shot.beat) : undefined;
      if (beatState) {
        const speakerState = beatState.actors.get(speakerId);
        if (!speakerState || !speakerState.zone || speakerState.zone === 'unknown') {
          continue; // Voice-only / off-screen character in this beat
        }
      } else {
        const hasSpeakerPosture = Boolean(
          shot.character_postures &&
          Object.keys(shot.character_postures).some(k => k.toUpperCase() === speakerId)
        );
        if (subjUpper !== speakerId && subjUpper !== 'ROOM.CENTER' && !hasSpeakerPosture) {
          continue;
        }
      }

      const onScreenActors = beatState
        ? Array.from(beatState.actors.values()).filter(a => a.zone && a.zone !== 'unknown')
        : [];
      const vdLower11c = (shot.visual_details || '').toLowerCase();
      const isSingleActorOtsOr2S =
        ['OTS', '2S'].includes(shotTypeUpper) && Boolean(beatState && onScreenActors.length <= 1);
      const isWideDescribedPair =
        ['OTS', '2S'].includes(shotTypeUpper) &&
        /\b(?:wide\b|full\s+shot|across\s+the\s+(?:room|counter|table|bunker|shop|space)|distant\b)/i.test(vdLower11c);
      const isTooWideForSpeech =
        ['WS', 'EWS', 'WIDE', 'MWS'].includes(shotTypeUpper) || isSingleActorOtsOr2S || isWideDescribedPair;

      if (isTooWideForSpeech) {
        const prevType = shot.shot_type;
        shot.shot_type = 'MCU';
        shot.subject = speakerId;
        if (!shot.blocking_anchor || shot.blocking_anchor === 'room.center' || shot.blocking_anchor.endsWith('_zone')) {
          shot.blocking_anchor = speakerId;
        }
        shot.lens_mm = 50;
        if (shot.camera && typeof shot.camera === 'object') {
          shot.camera.shot_type = 'MCU';
          shot.camera.focal_length_mm = 50;
        }
        if (shot.visual_details) {
          const vdRaw = shot.visual_details;
          const wideHeaderPattern =
            '(?:(?:eye[\\s-]+level|low[\\s-]+angle|high[\\s-]+angle)\\s+)?(?:extreme\\s+wide\\s+shot|wide\\s+(?:[a-z-]+\\s+)*(?:shot|two[\\s-]*shot|over[\\s-]*the[\\s-]*shoulder)|medium[\\s-]+wide\\s+shot|medium[\\s-]+long\\s+shot|full\\s+shot|(?:profile\\s+|medium\\s+)*(?:two[\\s-]*shot|over[\\s-]*the[\\s-]*shoulder))';
          let vdRewritten = vdRaw.replace(
            new RegExp(`^${wideHeaderPattern}[^:]*:\\s*(?:[^,;.]*?\\bwhile\\s+)?`, 'i'),
            'Medium close-up: ',
          );
          if (vdRewritten === vdRaw) {
            vdRewritten = vdRaw.replace(
              new RegExp(`^${wideHeaderPattern}(?:\\s+across\\s+[^.,;]+?)?(?:\\s+as\\s+|\\.\\s+)`, 'i'),
              'Medium close-up: ',
            );
          }
          if (vdRewritten === vdRaw) {
            vdRewritten = vdRaw.replace(
              new RegExp(`^${wideHeaderPattern}\\b`, 'i'),
              'Medium close-up',
            );
          }
          shot.visual_details = vdRewritten;
        }
        issues.push({
          shot_id: shot.shot_id,
          severity: 'fixed',
          field: 'shot_type',
          message: `On-screen talking character (${speakerId}) framed in ${prevType} → auto-adjusted to MCU (50mm) for realistic lip-sync proximity`,
          auto_fixed: true,
        });
      } else {
        const currentLens = Number(shot.lens_mm ?? shot.camera?.focal_length_mm ?? 50);
        if (Number.isFinite(currentLens) && currentLens > 0 && currentLens < 50) {
          shot.lens_mm = 50;
          if (shot.camera && typeof shot.camera === 'object') {
            shot.camera.focal_length_mm = 50;
          }
          issues.push({
            shot_id: shot.shot_id,
            severity: 'fixed',
            field: 'lens_mm',
            message: `On-screen talking character (${speakerId}) had wide lens (${currentLens}mm) → auto-adjusted to 50mm for realistic lip-sync proximity`,
            auto_fixed: true,
          });
        }
      }
    }

    // 12. Reaction-to-dialogue anchor validation
    // Every reaction shot must have a preceding dialogue shot from the referenced speaker.
    for (let i = 0; i < shots.length; i++) {
      const shot = shots[i];
      const vdLower = (shot.visual_details || '').toLowerCase();

      // Detect reaction shots
      const isReaction = !shot.dialogue &&
        (vdLower.includes('reaction') || vdLower.includes('processing'));

      if (!isReaction) continue;

      // Extract the referenced speaker: "processing LIEUTENANT's words" → LIEUTENANT
      let referencedSpeaker: string | undefined;
      for (const id of this.validIds) {
        const idLower = id.toLowerCase().replace(/_/g, ' ');
        // Match "processing X's words" pattern
        if (vdLower.includes(`processing ${idLower}`) || vdLower.includes(`${idLower}'s words`)) {
          referencedSpeaker = id;
          break;
        }
      }

      if (!referencedSpeaker) continue;

      // Scan backward for a dialogue shot by the referenced speaker
      let foundAnchor = false;
      for (let j = i - 1; j >= Math.max(0, i - 10); j--) {
        const prev = shots[j];
        if (prev.dialogue?.speaker_id === referencedSpeaker) {
          foundAnchor = true;
          break;
        }
      }

      // If not found in the immediate 10 shots, check if the referenced speaker spoke
      // in the same beat or previous beat (e.g. across intervening inserts / wide shots)
      if (!foundAnchor && shot.beat) {
        for (let j = i - 1; j >= 0; j--) {
          const prev = shots[j];
          if (prev.dialogue?.speaker_id === referencedSpeaker && (prev.beat === shot.beat || Math.abs(i - j) <= 12)) {
            foundAnchor = true;
            break;
          }
        }
      }

      if (!foundAnchor) {
        issues.push({
          shot_id: shot.shot_id,
          severity: 'warning',
          field: 'visual_details',
          message: `Orphan reaction: references ${referencedSpeaker}'s dialogue but no preceding dialogue shot from ${referencedSpeaker} found within preceding context`,
        });
      }
    }

    return {
      shots,
      issues,
      hasErrors: issues.some(i => i.severity === 'error'),
    };
  }

  // -----------------------------------------------------------------------
  // Private helpers
  // -----------------------------------------------------------------------

  private getPlacedPropCandidates(): string[] {
    if (this.setPropIds.size > 0) {
      return [...this.setPropIds];
    }
    return [...this.validIds]
      .filter(id => !this.characterIds.has(id.toUpperCase()) && !this.heldPropIds.has(id.toUpperCase()) && !this.stateMachine?.isPropHeld(id))
      .map(id => id.toUpperCase());
  }

  private isPropHeldInBeat(propUpper: string, beatId?: string): boolean {
    if (!this.stateMachine || !beatId) return false;
    const bState = this.stateMachine.getState(beatId);
    if (!bState) return false;
    for (const [pid, pState] of bState.props.entries()) {
      if (pid.toUpperCase() === propUpper && String(pState.location || '').toLowerCase().startsWith('held_by:')) {
        return true;
      }
    }
    for (const actor of bState.actors.values()) {
      if (Array.isArray(actor.props_held) && actor.props_held.some(p => String(p).toUpperCase() === propUpper)) {
        return true;
      }
    }
    return false;
  }

  private resolveHeldPropHolder(propUpper: string, beatId?: string): string | undefined {
    if (!this.stateMachine) return undefined;
    const states = beatId && this.stateMachine.getState(beatId)
      ? [this.stateMachine.getState(beatId)!]
      : this.stateMachine.getAllStates();
    for (const bState of states) {
      for (const [pid, pState] of bState.props.entries()) {
        if (pid.toUpperCase() === propUpper && String(pState.location || '').toLowerCase().startsWith('held_by:')) {
          const rawHolder = String(pState.location).split(':', 2)[1]?.trim().toUpperCase();
          if (rawHolder && this.characterIds.has(rawHolder) && !this.stateMachine.isOffScreenCharacter(rawHolder)) {
            return rawHolder;
          }
        }
      }
      for (const [cid, actor] of bState.actors.entries()) {
        if (Array.isArray(actor.props_held) && actor.props_held.some(p => String(p).toUpperCase() === propUpper)) {
          const cidUpper = cid.toUpperCase();
          if (this.characterIds.has(cidUpper) && !this.stateMachine.isOffScreenCharacter(cidUpper)) {
            return cidUpper;
          }
        }
      }
    }
    return undefined;
  }

  private extractLimbInteractingCharacters(text: string): string[] {
    if (!text) return [];
    const activeCharIds = Array.from(this.characterIds).filter(
      cid => !this.stateMachine?.isOffScreenCharacter(cid),
    );
    return extractActiveLimbCharacters(text, activeCharIds);
  }

  private findMentionedPlacedProp(text: string, placedPropIds: string[]): { id: string; index: number } | undefined {
    const low = text.toLowerCase();
    let best: { id: string; index: number } | undefined;
    for (const propId of placedPropIds) {
      const spaced = propId.toLowerCase().replace(/_/g, ' ');
      const needles = [propId.toLowerCase(), `$${propId.toLowerCase()}`, spaced];
      const mappedPrompt = (this.propPromptMap.get(propId) || '').replace(/\.+$/, '').trim().toLowerCase();
      if (mappedPrompt.length >= 12) {
        needles.push(mappedPrompt.slice(0, 32));
      }
      for (const needle of needles) {
        if (!needle) continue;
        const idx = low.indexOf(needle);
        if (idx !== -1 && (!best || idx < best.index)) {
          best = { id: propId, index: idx };
        }
      }
    }
    return best;
  }

  private cleanSyntheticInsertBoilerplate(rawVd: string, subject?: string): string | null {
    if (!rawVd) return null;
    const subjLabel = String(subject || 'the prop').trim().replace(/^\$/, '').toLowerCase().replace(/_/g, ' ');
    if (/\bas\s+(?:[A-Z0-9_]+|a\s+character|he|she|they)\s+interacts?\s+with,\s+touches?,?\s+or\s+points?\s+towards?\s+it\.?$/i.test(rawVd)) {
      return `Close-up insert detail shot of ${subjLabel} resting in position.`;
    }
    const leadingMatch = rawVd.match(/^(?:[A-Z0-9_]+|a\s+character|he|she|they)\s+interacts?\s+with\s+(?:the\s+)?(.+)$/i);
    if (leadingMatch) {
      const rest = leadingMatch[1].trim().replace(/^[A-Z][a-z]+/, w => (w === 'Clear' || w === 'The' || w === 'A' ? w.toLowerCase() : w));
      return `Close-up insert detail shot of ${rest}`;
    }
    return null;
  }

  private rewriteInsertPrefixToMcu(rawVd: string, charId: string): string {
    const text = String(rawVd || '').trim();
    if (!text) {
      return `Tight tabletop-inclusive medium close-up on ${charId}.`;
    }
    const prefixRe = /^(?:(?:extreme\s+tight|extreme\s+macro|tight\s+tabletop|high-angle\s+tabletop|low\s+floor-level|macro\s+tabletop|macro|tight|overhead)\s+)?insert(?:\s+close-up)?(?:\s+shot)?(?=\s+on\b|\s*:|\s+)/i;
    if (prefixRe.test(text)) {
      return text.replace(prefixRe, 'Tight tabletop-inclusive medium close-up');
    }
    return `Tight tabletop-inclusive medium close-up on ${charId}: ${text}`;
  }

  private upgradeInsertToCharacterMcu(
    shot: ShotForValidation,
    charId: string,
    issues: ValidationIssue[],
    reason: string,
  ): void {
    const prevType = shot.shot_type;
    const prevSubj = shot.subject;
    shot.shot_type = 'MCU';
    shot.subject = charId;
    shot.blocking_anchor = charId;
    shot.lens_mm = 50;
    if (shot.camera && typeof shot.camera === 'object') {
      shot.camera.shot_type = 'MCU';
      shot.camera.focal_length_mm = 50;
    }
    delete (shot as any).interacting_characters;
    shot.visual_details = this.rewriteInsertPrefixToMcu(shot.visual_details, charId);
    issues.push({
      shot_id: shot.shot_id,
      severity: 'fixed',
      field: 'shot_type',
      message: `${reason} ("${prevSubj}" / ${prevType}) → upgraded to MCU (50mm) on ${charId}`,
      auto_fixed: true,
    });
  }

  private normalizeInsertAndHandShot(
    shot: ShotForValidation,
    issues: ValidationIssue[],
  ): void {
    const shotTypeUpper = (shot.shot_type || '').toUpperCase();
    if (shotTypeUpper !== 'INSERT') {
      if ((shot as any).interacting_characters !== undefined) {
        delete (shot as any).interacting_characters;
      }
      return;
    }

    const subjUpper = (shot.subject || '').trim().toUpperCase();
    const isCharSubj = Boolean(subjUpper && this.characterIds.has(subjUpper));
    const placedPropIds = this.getPlacedPropCandidates();
    const rawVd = String(shot.visual_details || '').trim();

    // Rule 1b: Clean synthetic CoverageValidator boilerplate into pure 0-human prop cutaways
    const cleanedBoilerplate = this.cleanSyntheticInsertBoilerplate(rawVd, shot.subject);
    if (cleanedBoilerplate !== null) {
      shot.visual_details = cleanedBoilerplate;
      delete (shot as any).interacting_characters;
      issues.push({
        shot_id: shot.shot_id,
        severity: 'fixed',
        field: 'visual_details',
        message: `Cleaned synthetic interaction boilerplate on INSERT shot ${shot.shot_id} into pure 0-human prop cutaway`,
        auto_fixed: true,
      });
      return;
    }

    // Rule 1a: Character-subject INSERT -> tabletop-inclusive MCU (50mm) on character
    if (isCharSubj) {
      this.upgradeInsertToCharacterMcu(shot, shot.subject!.trim(), issues, 'character-subject INSERT');
      return;
    }

    // Rule 1c: Unplaced / held_by:<CHAR> prop INSERT triage
    const isHeldProp =
      Boolean(subjUpper) &&
      (this.heldPropIds.has(subjUpper) || this.isPropHeldInBeat(subjUpper, shot.beat)) &&
      !this.setPropIds.has(subjUpper);
    if (isHeldProp) {
      const interacting = this.extractLimbInteractingCharacters(rawVd);
      const holderId = this.resolveHeldPropHolder(subjUpper, shot.beat) || interacting[0];
      const placedMatch = this.findMentionedPlacedProp(rawVd, placedPropIds);
      const beforePlaced = placedMatch ? rawVd.slice(Math.max(0, placedMatch.index - 24), placedMatch.index) : '';
      const isIncidentalBeside = /\b(?:beside|next\s+to|near|behind)\s+(?:the\s+)?$/i.test(beforePlaced);
      const isTabletopStateManipulation = Boolean(
        placedMatch &&
        (interacting.length >= 2 ||
          (!isIncidentalBeside &&
            /\b(?:across|onto|above|over|signature\s+(?:line|block)|signing)\b/i.test(rawVd)))
      );
      if (placedMatch && isTabletopStateManipulation) {
        shot.subject = placedMatch.id;
        shot.blocking_anchor = placedMatch.id;
        if (interacting.length > 0) {
          (shot as any).interacting_characters = interacting;
        } else {
          delete (shot as any).interacting_characters;
        }
        issues.push({
          shot_id: shot.shot_id,
          severity: 'fixed',
          field: 'subject',
          message: `Re-anchored held-prop INSERT (${subjUpper}) onto placed prop "${placedMatch.id}" with interacting_characters=[${interacting.join(', ')}]`,
          auto_fixed: true,
        });
        return;
      }
      if (holderId) {
        this.upgradeInsertToCharacterMcu(shot, holderId, issues, `held-prop "${subjUpper}" hand/gesture INSERT`);
        return;
      }
    }

    // Rule 1d: Placed prop INSERT — populate/normalize explicit limb-contact characters
    const activeCharIds = Array.from(this.characterIds).filter(
      c => !this.stateMachine?.isOffScreenCharacter(c),
    );
    const activeCharSet = new Set(activeCharIds);
    const explicitInteracting: string[] = Array.isArray((shot as any).interacting_characters)
      ? [
          ...new Set<string>(
            ((shot as any).interacting_characters as unknown[])
              .map((c: unknown) => String(c || '').trim().toUpperCase())
              .filter((c: string) => activeCharSet.has(c)),
          ),
        ]
      : [];
    const inferredInteracting = this.extractLimbInteractingCharacters(rawVd);
    const mergedInteracting =
      explicitInteracting.length > 0
        ? filterActiveLimbInteractingCharacters(explicitInteracting, rawVd, activeCharIds)
        : inferredInteracting;
    if (mergedInteracting.length > 0) {
      (shot as any).interacting_characters = mergedInteracting;
    } else if ((shot as any).interacting_characters !== undefined) {
      delete (shot as any).interacting_characters;
    }
  }

  private deterministicPostureFix(
    shot: ShotForValidation,
    charName: string,
    charId: string,
    issues: ValidationIssue[],
  ): void {
    const detailsLower = shot.visual_details.toLowerCase();
    const standingPhrases = [
      'stands up smoothly from his chair',
      'stands up smoothly from her chair',
      'stands up smoothly',
      'stands up',
      'rises smoothly',
      'rising from',
      'gets up',
      'standing up',
    ];

    for (const phrase of standingPhrases) {
      if (detailsLower.includes(phrase) && detailsLower.includes(charName)) {
        const re = new RegExp(phrase, 'gi');
        shot.visual_details = shot.visual_details.replace(re, 'remains seated in the armchair');
        issues.push({
          shot_id: shot.shot_id,
          severity: 'fixed',
          field: 'visual_details',
          message: `Auto-fixed posture contradiction for ${charId}: replaced "${phrase}" with "remains seated in the armchair"`,
          auto_fixed: true,
        });
        break;
      }
    }
  }

  private isActionZoneId(rawId?: string): boolean {
    if (!rawId) return false;
    const clean = rawId.trim().replace(/^\{|\}$/g, '');
    if (/^zone_/i.test(clean) || /_zone$/i.test(clean)) return true;
    const upper = clean.toUpperCase();
    if (this.validIds.has(clean) || this.validIds.has(upper) || this.idAliases.has(upper) || this.idAliases.has(clean)) {
      return false;
    }
    for (const validId of this.validIds) {
      if (validId.includes(upper) || upper.includes(validId)) return false;
    }
    const norm = clean.toLowerCase().replace(/[\s-]+/g, '_');
    if (
      this.validZoneIds.has(norm) ||
      this.validZoneIds.has(`${norm}_zone`) ||
      this.validZoneIds.has(`zone_${norm}`)
    ) {
      return true;
    }
    for (const z of this.validZoneIds) {
      if (z.replace(/^zone_/, '').replace(/_zone$/, '') === norm) return true;
    }
    const zoneMetaMap: Map<string, any> | undefined = (this.stateMachine as any)?.zoneMetadata;
    if (zoneMetaMap) {
      for (const [zid, zmeta] of zoneMetaMap.entries()) {
        const zClean = String(zid).toLowerCase().replace(/^\{|\}$/g, '').replace(/^zone_/, '').replace(/_zone$/, '');
        const furnClean = String(zmeta?.furniture || '').trim().toLowerCase().replace(/[\s-]+/g, '_');
        if (
          zClean === norm ||
          (furnClean && (furnClean === norm || (norm.length >= 4 && furnClean.includes(norm))))
        ) {
          return true;
        }
      }
    }
    if (
      /(?:^|_)(?:table|desk|chair|armchair|bench|workbench|counter|countertop|shelf|bookshelf|credenza|sideboard|console|sofa|couch|stool|booth|podium|lectern|bed|window|sill|door|doorway|threshold|archway|wall|floor|ceiling|slipway|rack|racks)$/i.test(
        norm
      )
    ) {
      return true;
    }
    return false;
  }

  private resolveZoneId(rawZone: string, shot: ShotForValidation): string | undefined {
    const clean = rawZone.trim().toLowerCase().replace(/^\{|\}$/g, '');
    if (this.validZoneIds.has(clean)) return clean;

    const cleanCore = clean.replace(/^zone_/, '').replace(/_zone$/, '');
    const cleanTokens = cleanCore.split(/[_\s-]+/).filter(t => t.length >= 2);

    const zoneMetaMap: Map<string, any> | undefined = (this.stateMachine as any)?.zoneMetadata;
    if (zoneMetaMap && cleanCore.length >= 4) {
      for (const [zid, zmeta] of zoneMetaMap.entries()) {
        const zNorm = String(zid).trim().toLowerCase().replace(/^\{|\}$/g, '');
        const furnClean = String(zmeta?.furniture || '').trim().toLowerCase().replace(/[\s-]+/g, '_');
        if (furnClean && (furnClean === cleanCore || furnClean.includes(cleanCore))) {
          if (this.validZoneIds.size === 0 || this.validZoneIds.has(zNorm)) {
            return zNorm;
          }
        }
      }
    }

    let bestZone: string | undefined;
    let bestScore = 0;
    for (const candidate of this.validZoneIds) {
      const candCore = candidate.replace(/^zone_/, '').replace(/_zone$/, '');
      if (candCore === cleanCore) return candidate;
      if (candCore.includes(cleanCore) || cleanCore.includes(candCore)) {
        const score = 0.85;
        if (score > bestScore) {
          bestScore = score;
          bestZone = candidate;
        }
      }
      const candTokens = candCore.split(/[_\s-]+/).filter(t => t.length >= 2);
      const overlap = cleanTokens.filter(t => candTokens.includes(t)).length;
      if (overlap > 0) {
        const score = overlap / Math.max(cleanTokens.length, candTokens.length);
        if (score > bestScore) {
          bestScore = score;
          bestZone = candidate;
        }
      }
    }
    if (bestZone && bestScore >= 0.4) return bestZone;

    // Fallback to subject's known zone in the continuity state machine at this beat
    if (this.stateMachine && shot.beat && shot.subject) {
      const actorState = (this.stateMachine as any).getState?.(shot.beat)?.actors?.get(shot.subject);
      const stateZone = actorState?.zone ? String(actorState.zone).trim().toLowerCase() : undefined;
      if (stateZone && this.validZoneIds.has(stateZone)) {
        return stateZone;
      }
    }
    return undefined;
  }

  private static readonly BENIGN_PROP_MODIFIERS = new Set<string>([
    'SILVER', 'GOLD', 'GOLDEN', 'BRASS', 'BRONZE', 'COPPER', 'STEEL', 'IRON', 'CHROME', 'METAL', 'METALLIC',
    'WOOD', 'WOODEN', 'WALNUT', 'MAHOGANY', 'OAK', 'CRYSTAL', 'LINEN', 'DAMASK', 'SILK', 'VELVET', 'LEATHER',
    'PAPER', 'CARBON', 'IVORY', 'MARBLE', 'CERAMIC', 'PORCELAIN', 'PLASTIC', 'BRUSHED', 'POLISHED', 'ENGRAVED',
    'GILDED', 'BLACK', 'WHITE', 'DARK', 'LIGHT', 'RED', 'BLUE', 'GREEN', 'BROWN', 'CLEAR', 'AMBER', 'OLD',
    'ANTIQUE', 'VINTAGE', 'HEAVY', 'SMALL', 'LARGE', 'TALL', 'THIN', 'THICK', 'FLAT', 'OPEN', 'CLOSED',
    'BROKEN', 'SHATTERED', 'DAMP', 'WET', 'DRY', 'CLEAN', 'FRESH', 'CHILLED', 'EMPTY', 'FOLDED', 'PRINTED',
    'HANDWRITTEN', 'BOUND', 'SEALED', 'UNLOCKED', 'ABANDONED', 'DISCARDED', 'SECOND', 'FIRST', 'SINGLE',
    'DOUBLE', 'SPARE', 'BACKUP', 'EXECUTIVE', 'HOTEL', 'SUITE', 'ARCHIVE', 'ARCHIVAL', 'SERVICE', 'GUEST',
    'PRIVATE', 'PERSONAL', 'MASTER', 'OFFLINE', 'CONFERENCE', 'SUPPER', 'DINING', 'CRUMB', 'FOUNTAIN',
    'CONSOLE', 'SUMMIT',
  ]);

  private static readonly ROOM_SURFACE_TOKENS = new Set<string>([
    'DESK', 'TABLE', 'CREDENZA', 'MANTEL', 'SIDEBOARD', 'WALL', 'FLOOR',
  ]);

  private resolveSetPropId(rawPropId: string): string | undefined {
    const upper = rawPropId.trim().replace(/^\$/, '').toUpperCase();
    if (!upper) return undefined;
    if (this.setPropIds.has(upper)) return upper;

    const singularize = (tok: string): string => {
      if (tok.length >= 5 && tok.endsWith('IES')) return `${tok.slice(0, -3)}Y`;
      if (tok.length >= 5 && /(?:SH|CH|X|Z|SS)ES$/.test(tok)) return tok.slice(0, -2);
      if (tok.length >= 4 && tok.endsWith('S') && !/(?:SS|US|IS)$/.test(tok)) return tok.slice(0, -1);
      return tok;
    };
    const normalizeTokens = (id: string): string[] =>
      id
        .trim()
        .replace(/^\$/, '')
        .replace(/^(?:PROP_|HERO_PROP_|HERO_)/i, '')
        .toUpperCase()
        .split(/[_\s-]+/)
        .filter(Boolean)
        .map(singularize);
    const isCodeSuffix = (tok: string): boolean =>
      /^\d+[A-Z]?$/.test(tok) || /^(?:I|II|III|IV|V|VI)$/.test(tok) || tok.length <= 2;
    const headNoun = (tokens: string[]): string | undefined => {
      let idx = tokens.length - 1;
      while (idx >= 0 && isCodeSuffix(tokens[idx])) idx--;
      if (idx < 0) return undefined;
      if (tokens[idx] === 'CONSOLE') {
        let prev = idx - 1;
        while (prev >= 0 && isCodeSuffix(tokens[prev])) prev--;
        if (prev >= 0) return tokens[prev];
      }
      return tokens[idx];
    };

    const charTokens = new Set<string>();
    for (const cid of this.characterIds) {
      for (const tok of cid.toUpperCase().split(/[_\s-]+/)) {
        if (tok) charTokens.add(tok);
      }
    }
    const isBenignOrCode = (tok: string, treatPureDigitsAsSpecific = false): boolean => {
      if (treatPureDigitsAsSpecific && /^\d+$/.test(tok)) return false;
      return (
        ShotValidator.BENIGN_PROP_MODIFIERS.has(tok) ||
        charTokens.has(tok) ||
        isCodeSuffix(tok)
      );
    };

    const rawNorm = normalizeTokens(upper);
    if (rawNorm.length === 0) return undefined;
    const rawKey = rawNorm.join('_');
    const rawSet = new Set(rawNorm);
    const rawHead = headNoun(rawNorm);
    const rawHasMagnifying = rawSet.has('MAGNIFYING');
    const rawIsHolder = rawHead === 'HOLDER';

    let bestCandidate: string | undefined;
    let bestScore = 0;

    for (const candidate of this.setPropIds) {
      const candNorm = normalizeTokens(candidate);
      if (candNorm.length === 0) continue;
      if (rawKey === candNorm.join('_')) return candidate;

      const candSet = new Set(candNorm);
      const candHead = headNoun(candNorm);

      // Hard incompatibility guards
      if (rawHasMagnifying !== candSet.has('MAGNIFYING')) continue;
      if (rawIsHolder !== (candHead === 'HOLDER')) continue;

      let score = 0;

      // Path A: Multi-token non-benign core overlap
      const rawCore = rawNorm.filter(t => t.length >= 3 && !isBenignOrCode(t));
      const candCore = candNorm.filter(t => t.length >= 3 && !isBenignOrCode(t));
      const sharedCore = [...new Set(rawCore.filter(t => candSet.has(t)))];
      if (sharedCore.length >= 2) {
        const allCandCoreInRaw = candCore.length > 0 && candCore.every(t => rawSet.has(t));
        score = 60 + sharedCore.length * 10 + (allCandCoreInRaw ? 10 : 0);
      }

      // Path B: Compatible head-noun match
      if (rawHead && candHead && rawHead === candHead && !ShotValidator.BENIGN_PROP_MODIFIERS.has(rawHead)) {
        const rawUnmatchedSpecific = rawNorm.filter(
          t => t !== rawHead && !candSet.has(t) && !isBenignOrCode(t)
        );
        const candUnmatchedSpecific = candNorm.filter(
          t => t !== candHead && !rawSet.has(t) && !isBenignOrCode(t, rawUnmatchedSpecific.length > 0)
        );
        let pathBScore = 0;
        if (rawUnmatchedSpecific.length === 0 || candUnmatchedSpecific.length === 0) {
          if (candUnmatchedSpecific.length === 0) {
            const candUnmatchedAll = candNorm.filter(t => t !== candHead && !rawSet.has(t)).length;
            pathBScore = 40 + (candUnmatchedAll === 0 ? 15 : 0) + (rawUnmatchedSpecific.length === 0 ? 10 : 0);
          } else if (candUnmatchedSpecific.every(t => ShotValidator.ROOM_SURFACE_TOKENS.has(t))) {
            pathBScore = 35;
          }
        }
        if (pathBScore > score) score = pathBScore;
      }

      if (score > bestScore) {
        bestScore = score;
        bestCandidate = candidate;
      }
    }

    return bestScore > 0 ? bestCandidate : undefined;
  }

  private inferSubjectFromContext(shot: ShotForValidation): string {
    const st = (shot.shot_type || 'MS').toUpperCase();
    const role = String(shot.dramatic_role || '').toLowerCase();
    const vd = shot.visual_details || '';
    const vdNorm = vd.toLowerCase().replace(/[._-]/g, ' ').replace(/\s+/g, ' ');

    const propIds = [...this.validIds].filter(id => !this.characterIds.has(id.toUpperCase()));
    const charIds = [...this.characterIds];

    const findEarliestMatch = (candidates: string[]): { id?: string; index: number } => {
      let bestId: string | undefined;
      let bestIdx = Infinity;
      for (const id of candidates) {
        const idNorm = id.toLowerCase().replace(/[._-]/g, ' ').replace(/\s+/g, ' ').trim();
        const fullIdx = vdNorm.indexOf(idNorm);
        if (fullIdx !== -1 && fullIdx < bestIdx) {
          bestIdx = fullIdx;
          bestId = id;
          continue;
        }
        const tokens = idNorm.split(' ').filter(t => t.length >= 4);
        for (const tok of tokens) {
          const re = new RegExp(`\\b${tok}\\b`, 'i');
          const m = re.exec(vdNorm);
          if (m && m.index < bestIdx) {
            bestIdx = m.index;
            bestId = id;
          }
        }
      }
      return { id: bestId, index: bestIdx };
    };

    const earliestChar = findEarliestMatch(charIds);
    const earliestProp = findEarliestMatch(propIds);

    // 1. Wide establishing / master room shots -> room.center
    if (
      role === 'establishing' ||
      ((st === 'WS' || st === 'EWS') && (/establishing|empty\s+room|entire\s+room|formal\s+dining\s+room/i.test(vd) || !earliestChar.id))
    ) {
      return 'room.center';
    }

    // 2. Prop insert / macro close-up shots -> earliest prop ID
    const isExplicitPropShot =
      st === 'INSERT' ||
      role === 'insert' ||
      /\b(close\s+insert|insert\s+shot|insert\s+on|macro\s+close-up)\b/i.test(vd);
    if (isExplicitPropShot && earliestProp.id) {
      return earliestProp.id;
    }
    if ((st === 'ECU' || st === 'CU') && earliestProp.id && earliestProp.index < earliestChar.index) {
      return earliestProp.id;
    }

    // 3. Earliest foreground character in visual_details
    if (earliestChar.id) {
      return earliestChar.id;
    }

    // 4. Active dialogue speaker
    if (shot.dialogue?.speaker_id) {
      const spk = shot.dialogue.speaker_id.trim().toUpperCase();
      if (this.characterIds.has(spk) || this.validIds.has(spk)) {
        return spk;
      }
    }

    // 5. Prop fallback if a prop was mentioned in visual_details
    if (earliestProp.id) {
      return earliestProp.id;
    }

    // 6. Continuity state machine lookup by blocking_anchor / zone in current beat
    const anchorZone = String(shot.blocking_anchor || shot.subject || '').trim().toLowerCase();
    if (anchorZone && this.stateMachine && shot.beat) {
      const beatState = (this.stateMachine as any).getState?.(shot.beat);
      if (beatState?.actors) {
        for (const [cid, aState] of beatState.actors.entries()) {
          if (String((aState as any)?.zone || '').toLowerCase() === anchorZone) {
            return cid;
          }
        }
      }
    }

    return 'room.center';
  }

  private resolveId(
    shotId: string, field: string, rawId: string, issues: ValidationIssue[],
  ): string {
    const cleanId = rawId.replace(/^[@$]/, '').trim();
    if (this.validIds.has(cleanId)) return cleanId;

    // Try uppercase
    const upper = cleanId.toUpperCase();
    if (this.validIds.has(upper)) return upper;

    // For subject field: support compound subjects, spatial anchors, and location anchors
    if (field === 'subject') {
      if (rawId.includes('+') || rawId.includes('&') || rawId.includes(',')) {
        const parts = rawId.split(/[+&,]/).map(p => p.trim());
        const allPartsValid = parts.every(p => this.validIds.has(p.toUpperCase()) || this.idAliases.has(p.toUpperCase()));
        if (allPartsValid) {
          return parts.map(p => this.idAliases.get(p.toUpperCase()) || p.toUpperCase()).join('+');
        }
      }

      const spatialKeywords = new Set(['ROOM', 'ROOM.CENTER', 'CENTER', 'ENVIRONMENT', 'SET', 'LOCATION', 'ALL', 'ENSEMBLE', 'CAST', 'SCENE']);
      if (spatialKeywords.has(upper)) {
        return rawId;
      }

      if (this.locationIds && this.locationIds.size > 0) {
        for (const locId of this.locationIds) {
          const locNorm = locId.replace(/[^A-Z0-9_]/g, '_');
          if (locNorm.includes(upper) || upper.includes(locNorm)) {
            return rawId;
          }
          const tokens = locId.replace(/^(INT|EXT)[.\s]+/g, '').replace(/-\s*[A-Z]+$/g, '').trim().split(/[\s_]+/);
          const tokenUpper = tokens.join('_');
          if (tokenUpper === upper || tokens.some(t => t.length >= 4 && upper.includes(t))) {
            return rawId;
          }
        }
      }
    }

    // Try alias lookup
    const alias = this.idAliases.get(upper) || this.idAliases.get(rawId);
    if (alias) {
      issues.push({
        shot_id: shotId,
        severity: 'fixed',
        field,
        message: `"${rawId}" → corrected to "${alias}" (fuzzy match)`,
        auto_fixed: true,
      });
      return alias;
    }

    // Try partial match against valid IDs
    for (const validId of this.validIds) {
      if (validId.includes(upper) || upper.includes(validId)) {
        issues.push({
          shot_id: shotId,
          severity: 'fixed',
          field,
          message: `"${rawId}" → corrected to "${validId}" (partial match)`,
          auto_fixed: true,
        });
        return validId;
      }
    }

    // Unresolvable
    issues.push({
      shot_id: shotId,
      severity: 'error',
      field,
      message: `"${rawId}" not found in cast/prop registry. Valid IDs: ${Array.from(this.validIds).join(', ')}`,
    });
    return rawId;
  }

  /**
   * Count how many distinct known character IDs appear in a text string.
   */
  private countCharactersInText(text: string, knownIds: string[]): number {
    return knownIds.filter(id => {
      const idUpper = id.toUpperCase();
      const regex = new RegExp(`\\b${idUpper.replace(/_/g, '[\\s_]')}\\b`, 'i');
      return regex.test(text);
    }).length;
  }

  /**
   * Strip out descriptions from visual_details where characters are not active foreground figures:
   * 1. Background staging ("as security officers flank Vance in the soft background blur")
   * 2. Possessive speech / document / abstract noun references ("registers Vance's admission")
   * 3. Gaze target destinations ("darts up to Miller's face")
   */
  private filterForegroundText(text: string): string {
    if (!text) return '';
    let filtered = text;

    // 1. Remove background staging clauses
    filtered = filtered.replace(/(?:(?:as|while|with)\s+[^,.]*?)?\b(?:in|into)\s+(?:the\s+)?(?:soft\s+)?(?:background|distance)(?:\s+blur)?[^,.]*/gi, '');

    // 2. Remove possessive references to speech, thoughts, documents, or abstract concepts
    filtered = filtered.replace(/\b[A-Za-z_]+['’]s\s+(?:[\w-]+\s+){0,2}(?:admission|words|voice|dialogue|question|claim|speech|plea|accusation|theory|story|reaction|paperwork|desk|chair)\b/gi, '');

    // 3. Remove gaze target, orientation, or spatial gesture destination phrases
    filtered = filtered.replace(/(?:(?:up|down|across)\s+to|toward|towards|at|on|upon|(?:fixed|locked|focused|trained|pinned)(?:\s+\w+)?\s+on|(?:squarely\s+)?before|in\s+front\s+of|over)\s+[A-Za-z_]+(?:['’]s)?(?:\s+(?:face|eyes|expression|reaction))?\b/gi, '');
    filtered = filtered.replace(/(?:(?:locks?|locking)\s+eyes\s+with|(?:makes?|making)\s+eye\s+contact\s+with|(?:meets?|meeting)\s+(?:the\s+)?(?:eyes|gaze)\s+of|(?:exchanges?|exchanging|shares?|sharing)\s+(?:a\s+)?(?:glance|look)\s+with)\s+[A-Za-z_]+/gi, '');
    filtered = filtered.replace(/\b(?:between\s+[^,.]*?\s+and|from\s+[^,.]*?\s+to)\s+[A-Za-z_]+\b/gi, '');

    // 4. Remove interpersonal action target references where another character is the object/recipient
    filtered = filtered.replace(/\b(?:dismiss(?:es|ed|ing)?|address(?:es|ed|ing)?|confront(?:s|ed|ing)?|mock(?:s|ed|ing)?|cut(?:s|ting)?\s+off|interrupt(?:s|ed|ing)?|wav(?:es|ing)\s+(?:away|off)|ignor(?:es|ed|ing)?|challeng(?:es|ing)|thank(?:s|ing)|scoff(?:s|ing)\s+at|pierc(?:es|ed|ing)|drill(?:s|ed|ing)|pinn(?:s|ed|ing)|ey(?:es|ed|ing)|scrutiniz(?:es|ed|ing)|study(?:ing|ies|ied))\s+[A-Za-z_]+\b/gi, '');

    return filtered;
  }

  private normalizeEnum(
    shot: ShotForValidation,
    field: 'shot_type',
    aliases: Record<string, string>,
    validSet: Set<string>,
    issues: ValidationIssue[],
  ): void {
    const raw = shot[field];
    if (!raw) return;

    // Check if parenthesized abbreviation exists (e.g. "OVER-THE-SHOULDER (OTS)" -> "OTS")
    const parenMatch = raw.match(/\(([^)]+)\)/);
    if (parenMatch) {
      const inside = parenMatch[1].trim().toUpperCase();
      if (validSet.has(inside)) {
        issues.push({
          shot_id: shot.shot_id,
          severity: 'fixed',
          field,
          message: `"${raw}" → normalized to "${inside}"`,
          auto_fixed: true,
        });
        shot[field] = inside;
        return;
      }
    }

    const upper = raw.toUpperCase().trim();
    if (validSet.has(upper)) {
      shot[field] = upper;
      return;
    }

    const lower = raw.toLowerCase().trim();
    const spaced = lower.replace(/[-_]+/g, ' ').trim();
    const dashed = lower.replace(/[\s_]+/g, '-').trim();
    const snaked = lower.replace(/[\s-]+/g, '_').trim();
    const resolved = aliases[lower] || aliases[spaced] || aliases[dashed] || aliases[snaked];
    if (resolved) {
      issues.push({
        shot_id: shot.shot_id,
        severity: 'fixed',
        field,
        message: `"${raw}" → normalized to "${resolved}"`,
        auto_fixed: true,
      });
      shot[field] = resolved;
      return;
    }

    // Heuristic pattern matching for compound/descriptive shot types
    const shotTypeHeuristics: [RegExp, string][] = [
      [/two[_\s-]*shot|2[_\s-]*shot|\b2s\b/i, '2S'],
      [/extreme[_\s-]+close[_\s-]*up|\becu\b/i, 'ECU'],
      [/medium[_\s-]+close[_\s-]*up|\bmcu\b/i, 'MCU'],
      [/close[_\s-]*up|\bcu\b/i, 'CU'],
      [/medium[_\s-]+(?:wide|long|full)|\bmws\b|\bmls\b|\bmfs\b/i, 'MWS'],
      [/medium[_\s-]*shot|\bms\b/i, 'MS'],
      [/extreme[_\s-]+wide|\bews\b/i, 'EWS'],
      [/wide[_\s-]*shot|establishing|master|\bws\b/i, 'WS'],
      [/over[_\s-]+the[_\s-]+shoulder|\bots\b/i, 'OTS'],
      [/point[_\s-]+of[_\s-]+view|\bpov\b/i, 'POV'],
      [/insert|\bmacro\b/i, 'INSERT'],
    ];

    for (const [regex, target] of shotTypeHeuristics) {
      if (regex.test(lower) || regex.test(spaced) || regex.test(snaked)) {
        issues.push({
          shot_id: shot.shot_id,
          severity: 'fixed',
          field,
          message: `"${raw}" → normalized to "${target}"`,
          auto_fixed: true,
        });
        shot[field] = target;
        return;
      }
    }

    issues.push({
      shot_id: shot.shot_id,
      severity: 'warning',
      field,
      message: `"${raw}" is not in the closed ${field} vocabulary — kept as-is`,
    });
  }

  private normalizeCameraMovement(
    shot: ShotForValidation,
    issues: ValidationIssue[],
  ): void {
    if (!shot.camera_movement) return;

    const lower = shot.camera_movement.toLowerCase().trim();

    // Already valid?
    if (VALID_CAMERA_MOVEMENTS.has(lower)) {
      shot.camera_movement = lower;
      return;
    }

    // Try snake_case normalization
    const snaked = lower.replace(/[\s-]+/g, '_');
    if (VALID_CAMERA_MOVEMENTS.has(snaked)) {
      shot.camera_movement = snaked;
      return;
    }

    // Try alias map
    const alias = CAMERA_MOVEMENT_ALIASES[lower] || CAMERA_MOVEMENT_ALIASES[snaked] || CAMERA_MOVEMENT_ALIASES[lower.replace(/_/g, ' ')];
    if (alias) {
      issues.push({
        shot_id: shot.shot_id,
        severity: 'fixed',
        field: 'camera_movement',
        message: `"${shot.camera_movement}" → normalized to "${alias}"`,
        auto_fixed: true,
      });
      shot.camera_movement = alias;
      return;
    }

    // Heuristic pattern matching for compound/descriptive motions (e.g. "slow tilt up to vance", "whip_pan_hold")
    const heuristics: [RegExp, string][] = [
      [/slow.*(?:dolly|push|truck|track).*(?:in|forward)/, 'slow_dolly_in'],
      [/slow.*(?:dolly|pull|truck|track).*(?:out|back)/, 'slow_dolly_out'],
      [/slow.*push\b/, 'slow_push_in'],
      [/slow.*dolly\b/, 'slow_dolly_in'],
      [/(?:dolly|push|truck|track).*(?:in|forward)/, 'dolly_in'],
      [/(?:dolly|pull|truck|track).*(?:out|back)/, 'dolly_out'],
      [/push\b/, 'push_in'],
      [/pull\b/, 'pull_out'],
      [/slow.*pan.*right/, 'pan_right'],
      [/slow.*pan.*left/, 'pan_left'],
      [/slow.*pan/, 'pan_right'],
      [/whip.*pan/, 'pan_right'],
      [/pan.*right/, 'pan_right'],
      [/pan.*left/, 'pan_left'],
      [/pan.*up/, 'pan_up'],
      [/pan.*down/, 'pan_down'],
      [/pan\b/, 'pan_right'],
      [/slow.*tilt.*up/, 'tilt_up'],
      [/slow.*tilt.*down/, 'tilt_down'],
      [/slow.*tilt/, 'tilt_up'],
      [/tilt.*up/, 'tilt_up'],
      [/tilt.*down/, 'tilt_down'],
      [/tilt\b/, 'tilt_up'],
      [/(?:crane|boom|pedestal|jib).*up/, 'crane_up'],
      [/(?:crane|boom|pedestal|jib).*down/, 'crane_down'],
      [/orbit.*left/, 'orbit_left'],
      [/orbit.*right/, 'orbit_right'],
      [/track.*left/, 'tracking_left'],
      [/track.*right/, 'tracking_right'],
      [/.*zoom.*(?:in|forward)|subtle.*push|creep/, 'slow_push_in'],
      [/.*zoom.*(?:out|back)/, 'pull_out'],
      [/slow.*drift|drift/, 'slow_dolly_in'],
      [/dolly.*(?:down|lower)/, 'crane_down'],
      [/dolly.*(?:up|raise)/, 'crane_up'],
      [/pan.*follow|follow.*pan/, 'tracking_pan'],
      [/handheld/, 'handheld'],
      [/static|locked|hold/, 'static'],
    ];

    for (const [regex, target] of heuristics) {
      if (regex.test(lower) || regex.test(snaked)) {
        issues.push({
          shot_id: shot.shot_id,
          severity: 'fixed',
          field: 'camera_movement',
          message: `"${shot.camera_movement}" → normalized to "${target}"`,
          auto_fixed: true,
        });
        shot.camera_movement = target;
        return;
      }
    }

    issues.push({
      shot_id: shot.shot_id,
      severity: 'warning',
      field: 'camera_movement',
      message: `"${shot.camera_movement}" is not in the closed camera_movement vocabulary — defaulted to "static"`,
    });
    shot.camera_movement = 'static';
  }
}
