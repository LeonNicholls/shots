/**
 * eyeline-resolver.ts — Derive look_direction per shot mechanically from
 * NSS axis_of_action + a_side + subject position.
 *
 * Applies the 180° rule: given the axis between two actors and the camera
 * side, each actor's screen direction is deterministic. This is the single
 * highest-leverage addition for AI video generation — without it, shot/
 * reverse-shot pairs randomly break the line and characters appear to talk
 * past each other.
 */

import type { ContinuityStateMachine, BeatWorldState } from './continuity-state';

export type LookDirection = 'frame_left' | 'frame_right' | 'away_from_camera';

export interface ShotEyelineInput {
  shot_id: string;
  beat: string;
  subject?: string;
  shot_type: string;
  dialogue?: { speaker_id: string };
}

export interface EyelineResult {
  shot_id: string;
  look_direction?: LookDirection;
}

/**
 * Resolve look_direction for an array of shots given a continuity state machine.
 *
 * Rules:
 * 1. For OTS shots: foreground character → away_from_camera, background → toward_camera.
 * 2. For standard dialogue/reaction shots on an active axis:
 *    - Camera on the declared a_side.
 *    - actor_a looks frame_right, actor_b looks frame_left (standard screen
 *      direction convention when camera is on the declared side).
 *    - If a_side flips between beats, the directions flip accordingly.
 * 3. For INSERT/cutaway/POV shots: no look_direction (omitted).
 * 4. For wide establishing shots: no look_direction.
 */
export function resolveEyelines(
  shots: ShotEyelineInput[],
  stateMachine: ContinuityStateMachine,
): EyelineResult[] {
  return shots.map(shot => {
    const result: EyelineResult = { shot_id: shot.shot_id };

    if (!shot.beat) return result;

    const shotType = (shot.shot_type || '').toUpperCase();

    // Skip insert/cutaway/wide shots — no meaningful eyeline
    if (['INSERT', 'EWS', 'WS', 'POV'].includes(shotType)) return result;

    const state = stateMachine.getState(shot.beat);
    if (!state) return result;

    let axis = state.axis_of_action;
    if (!axis) {
      // Derive a deterministic fallback axis from on-camera actors in the beat
      const onCamActors = Array.from(state.actors.keys()).filter(
        id => !stateMachine.isOffScreenCharacter(id),
      );
      if (onCamActors.length >= 2) {
        axis = {
          actor_a: onCamActors[0],
          actor_b: onCamActors[1],
          a_side: 'south',
        };
      } else {
        // Solo-actor beat: fall back to actor facing if known
        const targetId = shot.subject && state.actors.has(shot.subject)
          ? shot.subject
          : (shot.dialogue?.speaker_id && state.actors.has(shot.dialogue.speaker_id)
              ? shot.dialogue.speaker_id
              : onCamActors[0]);
        const actorState = targetId ? state.actors.get(targetId) : undefined;
        if (actorState?.facing) {
          result.look_direction = facingToLookDirection(actorState.facing, 'south');
        }
        return result;
      }
    }

    const { actor_a, actor_b, a_side } = axis;
    const rawSubject = shot.subject || '';

    // Determine effective subject on the axis
    let effectiveSubject = rawSubject;

    // For OTS shots, discriminate framed background subject vs foreground anchor
    if (shotType.includes('OTS')) {
      if (rawSubject === actor_a || rawSubject === actor_b) {
        effectiveSubject = rawSubject;
      } else {
        const shotIdLower = (shot.shot_id || '').toLowerCase();
        const shotTypeUpper = shotType.toUpperCase();

        if (shotTypeUpper === 'OTS_A' || shotIdLower.includes('a_over_b')) {
          // Camera is over A pointing at B -> B is the framed on-screen subject
          effectiveSubject = actor_b;
        } else if (shotTypeUpper === 'OTS_B' || shotIdLower.includes('b_over_a')) {
          // Camera is over B pointing at A -> A is the framed on-screen subject
          effectiveSubject = actor_a;
        } else if (shotIdLower.includes(`ots_${actor_a.toLowerCase()}`)) {
          effectiveSubject = actor_a;
        } else if (shotIdLower.includes(`ots_${actor_b.toLowerCase()}`)) {
          effectiveSubject = actor_b;
        } else if (state.actors.has(rawSubject)) {
          effectiveSubject = rawSubject;
        } else {
          effectiveSubject = shot.dialogue?.speaker_id || actor_a;
        }
      }

      const isFramedA = effectiveSubject === actor_a;
      const isFramedB = effectiveSubject === actor_b;

      if (isFramedA || isFramedB) {
        const flipped = isAxisOrderInverted(state, actor_a, actor_b, a_side);
        const aDir: LookDirection = flipped ? 'frame_left' : 'frame_right';
        const bDir: LookDirection = flipped ? 'frame_right' : 'frame_left';
        result.look_direction = isFramedA ? aDir : bDir;
        return result;
      }
    }

    if (!state.actors.has(effectiveSubject) && shot.dialogue?.speaker_id) {
      effectiveSubject = shot.dialogue.speaker_id;
    }

    if (!effectiveSubject) return result;

    const isActorA = effectiveSubject === actor_a;
    const isActorB = effectiveSubject === actor_b;

    if (!isActorA && !isActorB) {
      // Subject is not on the primary axis — skip or derive from facing
      const actorState = state.actors.get(effectiveSubject);
      if (actorState?.facing) {
        result.look_direction = facingToLookDirection(actorState.facing, a_side);
      }
      return result;
    }

    // Standard 180° rule application:
    // Convention: when camera is on a_side, the screen-left actor looks frame_right and the screen-right actor looks frame_left.
    // Check if actor_a and actor_b occupy distinct zones whose horizontal order is inverted relative to default (actor_a=left, actor_b=right).
    const flipped = isAxisOrderInverted(state, actor_a, actor_b, a_side);
    const aDir: LookDirection = flipped ? 'frame_left' : 'frame_right';
    const bDir: LookDirection = flipped ? 'frame_right' : 'frame_left';
    result.look_direction = isActorA ? aDir : bDir;

    return result;
  });
}

/**
 * Determine horizontal screen rank (-1 = screen left, 0 = center, +1 = screen right)
 * for an actor's zone relative to camera side (default south looking north).
 */
function zoneHorizontalRank(zoneId?: string, facing?: string, cameraSide?: string): number | null {
  if (!zoneId) return null;
  const z = zoneId.toLowerCase();
  const f = (facing || '').toLowerCase();
  const side = (cameraSide || 'south').toLowerCase();

  let rank: number | null = null;
  if (/(?:^|_|\b)(left|west|sideboard)(?:$|_|\b)|_w_/.test(z)) {
    rank = -1;
  } else if (/(?:^|_|\b)(right|east|archway)(?:$|_|\b)|_e_/.test(z)) {
    rank = 1;
  } else if (/(?:^|_|\b)(head_seat|foot_seat|center|table)(?:$|_|\b)/.test(z) || f === 'south' || f === 'north') {
    rank = 0;
  } else if (f === 'east') {
    rank = -1;
  } else if (f === 'west') {
    rank = 1;
  }

  if (rank !== null && (side === 'north' || side === 'east')) {
    rank = -rank;
  }
  return rank;
}

function isAxisOrderInverted(
  state: BeatWorldState,
  actorA: string,
  actorB: string,
  cameraSide?: string,
): boolean {
  const stateA = state.actors.get(actorA);
  const stateB = state.actors.get(actorB);
  if (!stateA?.zone || !stateB?.zone || stateA.zone === stateB.zone) {
    return false;
  }
  const rankA = zoneHorizontalRank(stateA.zone, stateA.facing, cameraSide);
  const rankB = zoneHorizontalRank(stateB.zone, stateB.facing, cameraSide);
  if (rankA === null || rankB === null || rankA === rankB) {
    return false;
  }
  // Default assumes actorA is on screen-left (rankA < rankB); inverted when rankA > rankB
  return rankA > rankB;
}

/**
 * Convert a cardinal facing direction to a screen look_direction
 * given where the camera is positioned (a_side).
 */
function facingToLookDirection(facing: string, cameraSide?: string): LookDirection {
  // Simplified: if facing toward camera side → toward_camera
  // if facing away → away_from_camera
  // otherwise → frame_left or frame_right based on relative position
  const facingLower = (facing || '').toLowerCase();
  const camSideLower = (cameraSide || 'south').toLowerCase();
  const sideMap: Record<string, string> = {
    north: 'south',
    south: 'north',
    east: 'west',
    west: 'east',
  };

  if (facingLower === camSideLower) {
    // Facing toward camera side — derive from east/west convention
    return 'frame_right';
  }
  if (facingLower === sideMap[camSideLower]) {
    return 'away_from_camera';
  }

  // Cross-axis: east/west when camera is north/south, or vice versa
  const eastWest = ['east', 'west'];
  const northSouth = ['north', 'south'];

  if (eastWest.includes(facingLower)) {
    return facingLower === 'east' ? 'frame_right' : 'frame_left';
  }
  if (northSouth.includes(facingLower)) {
    return facingLower === 'north' ? 'frame_right' : 'frame_left';
  }

  return 'frame_right'; // safe fallback
}
