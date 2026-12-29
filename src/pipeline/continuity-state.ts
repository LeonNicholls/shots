/**
 * continuity-state.ts — Compile NSS blocking declarations into a queryable
 * per-beat world state snapshot.
 *
 * The ContinuityStateMachine is the authoritative source of truth for where
 * every actor and prop is at any given beat. Downstream modules (coverage
 * validator, shot validator, eyeline resolver) query it instead of guessing
 * from visual_details text.
 */

import type { MetaBeat, MetaBeatBlocking, MetaZone, MetaProp } from '../../scripts/generator/compile';

// ---------------------------------------------------------------------------
// Public types
// ---------------------------------------------------------------------------

export interface ActorState {
  character_id: string;
  zone: string;
  start_zone?: string;
  posture: string;
  pose_id?: string;
  action?: string;
  facing?: string;          // derived from zone metadata or explicit
  props_held: string[];     // prop IDs the actor is interacting with
  wardrobe_state?: string;  // e.g. "wet trench coat", "jacket removed"
  condition?: string;       // e.g. "bloodied forehead", "disheveled"
}

export interface PropState {
  prop_id: string;
  location: string;         // zone ID or "held_by:CHARACTER_ID"
}

export interface BeatWorldState {
  beat_id: string;
  actors: Map<string, ActorState>;
  props: Map<string, PropState>;
  axis_of_action?: { actor_a: string; actor_b: string; a_side: string };
  blocking_changed: boolean; // true if any actor moved vs. previous beat
}

// ---------------------------------------------------------------------------
// Zone keyword extraction helpers
// ---------------------------------------------------------------------------

const ZONE_STOP_WORDS = new Set([
  'zone', 'room', 'area', 'place', 'side', 'spot', 'near', 'with', 'from',
  'that', 'this', 'wall', 'corner', 'space', 'floor', 'front', 'back', 'view',
  'head', 'foot', 'north', 'south', 'east', 'west', 'left', 'right', 'center',
  'seated', 'standing', 'sitting', 'actor', 'anchor', 'surface', 'interviewer',
  'window', 'exterior', 'interior', 'sound', 'baffle', 'skyline', 'studio',
  'cable', 'bundle', 'chair', 'table', 'seattle', 'maine', 'cottage',
  'boatshed', 'office', 'sunroom',
  'behind', 'beside', 'under', 'above', 'below', 'across', 'against',
  'along', 'between', 'around', 'through', 'into', 'onto',
]);

/**
 * Build a reverse lookup: keyword → Set<zone_id>, populated from actual zone
 * declarations so it works for any screenplay without sibling zone collisions.
 */
function buildZoneKeywordIndex(zones: MetaZone[]): Map<string, Set<string>> {
  const index = new Map<string, Set<string>>();
  for (const z of zones) {
    // Add the zone id itself (without braces) as a keyword
    const zid = z.id.toLowerCase();
    if (!index.has(zid)) index.set(zid, new Set());
    index.get(zid)!.add(z.id);

    // Skip furniture keyword extraction for generic template/anchor/surface empties
    if (/^(?:actor_[ab](?:_.*)?|.*_anchor_zone|.*_surface_zone)$/i.test(zid)) {
      continue;
    }

    // Add furniture description words
    if (z.furniture) {
      for (const rawWord of z.furniture.toLowerCase().split(/\s+/)) {
        const word = rawWord.replace(/[^a-z0-9]/g, '');
        if (word.length > 3 && !ZONE_STOP_WORDS.has(word)) {
          if (!index.has(word)) index.set(word, new Set());
          index.get(word)!.add(z.id);
        }
      }
    }

    // Seated zones inherently represent a chair or seat (and table if the set has table seating)
    if (z.posture === 'seated') {
      if (!index.has('chair')) index.set('chair', new Set());
      index.get('chair')!.add(z.id);
      if (!index.has('seat')) index.set('seat', new Set());
      index.get('seat')!.add(z.id);
      if (!index.has('table')) index.set('table', new Set());
      index.get('table')!.add(z.id);
    }
  }
  return index;
}

// ---------------------------------------------------------------------------
// State machine
// ---------------------------------------------------------------------------

export class ContinuityStateMachine {
  private states: Map<string, BeatWorldState> = new Map();
  private beatOrder: string[] = [];
  private zoneIndex: Map<string, Set<string>>;
  private zoneMetadata: Map<string, MetaZone>;
  private offScreenCharacters: Set<string>;
  private alwaysOffScreenCharacters: Set<string>;
  private flashbackOnlyCharacters: Set<string>;
  private beatSetMap: Map<string, string>;
  private beatSceneMap: Map<string, string>;
  private explicitSetZones: Map<string, Set<string>>;
  private observedSetZones: Map<string, Set<string>>;
  private zoneToSets: Map<string, Set<string>>;

  constructor(
    beats: MetaBeat[],
    zones: MetaZone[],
    props: MetaProp[],
    characters?: { id: string; presence?: string }[],
    beatSetMap?: Map<string, string>,
    setZonesMap?: Map<string, Iterable<string>>,
    beatSceneMap?: Map<string, string>,
  ) {
    this.zoneIndex = buildZoneKeywordIndex(zones);
    this.zoneMetadata = new Map(zones.map(z => [z.id, z]));
    this.alwaysOffScreenCharacters = new Set(
      (characters || [])
        .filter(c => ['voice_only', 'voiceover'].includes(String(c.presence || '').toLowerCase()))
        .map(c => c.id.toUpperCase())
    );
    this.flashbackOnlyCharacters = new Set(
      (characters || [])
        .filter(c => String(c.presence || '').toLowerCase() === 'flashback_only')
        .map(c => c.id.toUpperCase())
    );
    this.offScreenCharacters = new Set<string>([
      ...this.alwaysOffScreenCharacters,
      ...this.flashbackOnlyCharacters,
    ]);
    this.beatSetMap = beatSetMap || new Map();
    this.beatSceneMap = beatSceneMap || new Map();
    this.explicitSetZones = new Map();
    this.observedSetZones = new Map();
    this.zoneToSets = new Map();

    if (setZonesMap) {
      for (const [setKey, zoneIds] of setZonesMap) {
        if (!setKey) continue;
        for (const zid of zoneIds) {
          this.recordZoneOwnership(setKey, zid, this.explicitSetZones);
        }
      }
    }

    for (const beat of beats) {
      const setKey = this.beatSetMap.get(beat.beat_id);
      if (!setKey) continue;
      for (const zid of beat.zones || []) {
        this.recordZoneOwnership(setKey, zid, this.observedSetZones);
      }
      for (const blk of beat.blocking || []) {
        this.recordZoneOwnership(setKey, blk.start_zone, this.observedSetZones);
        this.recordZoneOwnership(setKey, blk.end_zone, this.observedSetZones);
        this.recordZoneOwnership(setKey, (blk as any).zone, this.observedSetZones);
      }
    }

    this.compile(beats, props);

    for (const [beatId, state] of this.states) {
      const setKey = this.beatSetMap.get(beatId);
      if (!setKey) continue;
      for (const actor of state.actors.values()) {
        this.recordZoneOwnership(setKey, actor.zone, this.observedSetZones);
        this.recordZoneOwnership(setKey, actor.start_zone, this.observedSetZones);
      }
    }
  }

  // -----------------------------------------------------------------------
  // Public API
  // -----------------------------------------------------------------------

  getState(beatId: string): BeatWorldState | undefined {
    return this.states.get(beatId);
  }

  getAllStates(): BeatWorldState[] {
    return this.beatOrder.map(id => this.states.get(id)!);
  }

  getActorZone(characterId: string, beatId: string): string | undefined {
    return this.states.get(beatId)?.actors.get(characterId)?.zone;
  }

  getActorWardrobeState(characterId: string, beatId: string): string | undefined {
    return this.states.get(beatId)?.actors.get(characterId)?.wardrobe_state;
  }

  getActorCondition(characterId: string, beatId: string): string | undefined {
    return this.states.get(beatId)?.actors.get(characterId)?.condition;
  }

  getActorPoseId(characterId: string, beatId: string): string | undefined {
    return this.states.get(beatId)?.actors.get(characterId)?.pose_id;
  }

  didBlockingChange(beatId: string): boolean {
    return this.states.get(beatId)?.blocking_changed ?? false;
  }

  /**
   * Registers DramaticDirector sub-beats split from a coarse 1-beat NSS scene into the
   * authoritative world state, preserving opening Beat 1 invariants while propagating
   * validated actor zone/posture shifts (`blocking_changed`) for downstream coverage & Blender 3D walks.
   */
  upsertDirectedSubBeats(
    baseBeatId: string,
    directedBeats: Array<{
      beat_id: string;
      actors?: Array<{ id: string; zone?: string; posture?: string; face?: string }>;
    }>,
    validZoneIds?: Set<string>,
  ): void {
    const baseState = this.states.get(baseBeatId);
    if (!baseState || !Array.isArray(directedBeats) || directedBeats.length === 0) return;

    const normalizePosture = (raw: string | undefined, fallback: string): string => {
      const p = String(raw || '').trim().toLowerCase();
      if (!p) return fallback;
      if (p === 'seated_at_table' || p === 'sitting') return 'seated';
      if (['seated', 'standing', 'leaning', 'crouching', 'lying', 'kneeling'].includes(p)) {
        return p === 'kneeling' ? 'crouching' : p;
      }
      return fallback;
    };

    const ensureAxis = (actorsMap: Map<string, ActorState>, inherited?: BeatWorldState['axis_of_action']) => {
      if (inherited) return { ...inherited };
      const onScreenIds = Array.from(actorsMap.keys()).filter(id => !this.isOffScreenCharacter(id));
      if (onScreenIds.length >= 2) {
        return { actor_a: onScreenIds[0], actor_b: onScreenIds[1], a_side: 'south' };
      }
      return undefined;
    };

    if (!baseState.axis_of_action) {
      baseState.axis_of_action = ensureAxis(baseState.actors);
    }
    if (directedBeats.length <= 1) return;

    let insertAfterIdx = this.beatOrder.indexOf(baseBeatId);
    if (insertAfterIdx === -1) {
      this.beatOrder.push(baseBeatId);
      insertAfterIdx = this.beatOrder.length - 1;
    }

    let prevActors = baseState.actors;
    const baseSetKey = this.beatSetMap.get(baseBeatId);
    const baseSceneKey = this.beatSceneMap.get(baseBeatId);
    for (const db of directedBeats) {
      const subId = String(db?.beat_id || '').trim();
      if (!subId || subId === baseBeatId || this.states.has(subId)) continue;

      const nextActors = new Map<string, ActorState>();
      for (const [cid, st] of prevActors) {
        nextActors.set(cid, { ...st, props_held: [...st.props_held] });
      }

      for (const rawActor of db.actors || []) {
        const actorId = String(rawActor?.id || '').trim().toUpperCase();
        if (!actorId || this.isOffScreenCharacter(actorId)) continue;
        const prev = nextActors.get(actorId);
        const rawZone = String(rawActor?.zone || '').trim().replace(/^\{|\}$/g, '');
        const zoneAllowed =
          Boolean(rawZone) &&
          (!validZoneIds ||
            validZoneIds.size === 0 ||
            validZoneIds.has(rawZone.toLowerCase()) ||
            this.zoneMetadata.has(rawZone));
        const resolvedZone = zoneAllowed ? rawZone : (prev?.zone || rawZone || 'main_zone');
        const zoneDefaultPosture = this.zoneMetadata.get(resolvedZone)?.posture || prev?.posture || 'standing';
        const resolvedPosture = normalizePosture(
          rawActor?.posture,
          resolvedZone !== prev?.zone ? zoneDefaultPosture : (prev?.posture || zoneDefaultPosture),
        );

        nextActors.set(actorId, {
          character_id: actorId,
          zone: resolvedZone,
          start_zone: prev?.zone && prev.zone !== resolvedZone ? prev.zone : undefined,
          posture: resolvedPosture,
          ...(prev && prev.zone === resolvedZone && prev.posture === resolvedPosture && prev.pose_id
            ? { pose_id: prev.pose_id }
            : {}),
          facing: rawActor?.face || prev?.facing,
          props_held: prev ? [...prev.props_held] : [],
          wardrobe_state: prev?.wardrobe_state,
          condition: prev?.condition,
        });
      }

      let blockingChanged = false;
      for (const [cid, st] of nextActors) {
        const p = prevActors.get(cid);
        if (!p || p.zone !== st.zone || p.posture !== st.posture) {
          blockingChanged = true;
          break;
        }
      }

      const nextProps = new Map<string, PropState>();
      for (const [pid, pst] of baseState.props) {
        nextProps.set(pid, { ...pst });
      }

      this.states.set(subId, {
        beat_id: subId,
        actors: nextActors,
        props: nextProps,
        axis_of_action: ensureAxis(nextActors, baseState.axis_of_action),
        blocking_changed: blockingChanged,
      });
      if (baseSetKey) {
        this.beatSetMap.set(subId, baseSetKey);
        for (const st of nextActors.values()) {
          this.recordZoneOwnership(baseSetKey, st.zone, this.observedSetZones);
          this.recordZoneOwnership(baseSetKey, st.start_zone, this.observedSetZones);
        }
      }
      if (baseSceneKey) {
        this.beatSceneMap.set(subId, baseSceneKey);
      }
      insertAfterIdx++;
      this.beatOrder.splice(insertAfterIdx, 0, subId);
      prevActors = nextActors;
    }
  }

  isOffScreenCharacter(characterId: string): boolean {
    return this.offScreenCharacters.has(characterId.toUpperCase());
  }

  /**
   * Returns true if the given prop ID is held by any character in any compiled beat state.
   */
  isPropHeld(propId: string): boolean {
    const upper = propId.trim().toUpperCase();
    for (const state of this.states.values()) {
      for (const [pid, pState] of state.props) {
        if (pid.toUpperCase() === upper && pState.location.startsWith('held_by:')) {
          return true;
        }
      }
      for (const actor of state.actors.values()) {
        if (actor.props_held.some(p => p.toUpperCase() === upper)) {
          return true;
        }
      }
    }
    return false;
  }

  /**
   * Serialize internal world states into plain JSON-serializable objects
   * conforming to BeatWorldStateSchema for persistence and downstream caching.
   */
  serialize(): any[] {
    return this.beatOrder.map(id => {
      const state = this.states.get(id)!;
      const actorsObj: Record<string, ActorState> = {};
      for (const [k, v] of state.actors) {
        actorsObj[k] = { ...v, props_held: [...v.props_held] };
      }
      const propsObj: Record<string, PropState> = {};
      for (const [k, v] of state.props) {
        propsObj[k] = { ...v };
      }
      return {
        beat_id: state.beat_id,
        actors: actorsObj,
        props: propsObj,
        ...(state.axis_of_action ? { axis_of_action: { ...state.axis_of_action } } : {}),
        blocking_changed: state.blocking_changed,
      };
    });
  }

  /**
   * Rehydrate a ContinuityStateMachine from pre-compiled serialized JSON states.
   */
  static fromSerialized(states: any[]): ContinuityStateMachine {
    const instance = Object.create(ContinuityStateMachine.prototype) as ContinuityStateMachine;
    instance.states = new Map();
    instance.beatOrder = [];
    instance.zoneIndex = new Map();
    instance.zoneMetadata = new Map();
    instance.offScreenCharacters = new Set();
    instance.alwaysOffScreenCharacters = new Set();
    instance.flashbackOnlyCharacters = new Set();
    instance.beatSetMap = new Map();
    instance.beatSceneMap = new Map();
    instance.explicitSetZones = new Map();
    instance.observedSetZones = new Map();
    instance.zoneToSets = new Map();

    for (const raw of states) {
      instance.beatOrder.push(raw.beat_id);
      const actorsMap = new Map<string, ActorState>();
      if (raw.actors) {
        for (const [k, v] of Object.entries(raw.actors)) {
          actorsMap.set(k, { ...(v as ActorState), props_held: [...((v as any).props_held || [])] });
        }
      }
      const propsMap = new Map<string, PropState>();
      if (raw.props) {
        for (const [k, v] of Object.entries(raw.props)) {
          propsMap.set(k, { ...(v as PropState) });
        }
      }
      instance.states.set(raw.beat_id, {
        beat_id: raw.beat_id,
        actors: actorsMap,
        props: propsMap,
        axis_of_action: raw.axis_of_action ? { ...raw.axis_of_action } : undefined,
        blocking_changed: raw.blocking_changed ?? false,
      });
    }

    return instance;
  }

  /**
   * Deterministically validate a shot's structured attributes against the active blocking state.
   * Checks character_postures, subject identity/posture, and held prop integrity.
   * Returns an array of violation descriptions (empty = valid).
   */
  validateStructuredShot(shot: {
    shot_id: string;
    beat?: string;
    subject?: string;
    character_postures?: Record<string, string>;
    props?: string[];
  }, placedSetPropIds?: ReadonlySet<string>): string[] {
    const violations: string[] = [];
    if (!shot.beat) return violations;
    const state = this.states.get(shot.beat);
    if (!state) return violations;

    // 1. Validate structured character_postures against authoritative world state
    if (shot.character_postures) {
      for (const [charId, declaredPosture] of Object.entries(shot.character_postures)) {
        const actor = state.actors.get(charId);
        if (actor && actor.posture && declaredPosture) {
          const normDeclared = declaredPosture.toLowerCase().trim();
          const normAuthoritative = actor.posture.toLowerCase().trim();
          if (normDeclared !== normAuthoritative) {
            violations.push(
              `Actor ${charId} declared posture "${declaredPosture}" in shot, but authoritative world state has "${actor.posture}" at beat ${shot.beat}`
            );
          }
        }
      }
    }

    // 2. Validate subject presence in authoritative world state
    if (shot.subject) {
      const parts = shot.subject.includes('+')
        ? shot.subject.split('+').map(s => s.trim()).filter(Boolean)
        : [shot.subject];
      for (const part of parts) {
        const isActor = state.actors.has(part);
        const isProp = state.props.has(part) || Boolean(placedSetPropIds?.has(part.toUpperCase()));
        const isGeneric = part.includes('.') || part.toLowerCase().includes('master') || part.toLowerCase().includes('room');
        if (!isActor && !isProp && !isGeneric) {
          violations.push(
            `Subject ${part} is not present in authoritative world state at beat ${shot.beat}`
          );
        }
      }
    }

    // 3. Validate prop interaction / held integrity
    if (shot.props && shot.props.length > 0) {
      for (const propId of shot.props) {
        const prop = state.props.get(propId);
        if (prop && prop.location.startsWith('held_by:')) {
          const holder = prop.location.replace('held_by:', '');
          const actor = state.actors.get(holder);
          if (actor && !actor.props_held.includes(propId)) {
            violations.push(
              `Prop ${propId} is marked held by ${holder} in world state, but actor does not list it as held at beat ${shot.beat}`
            );
          }
        }
      }
    }

    return violations;
  }

  /**
   * @deprecated Use validateStructuredShot() for deterministic invariant checking without regex parsing.
   * Validate a shot's visual_details against the active blocking state.
   * Returns an array of violation descriptions (empty = valid).
   */
  validateShotBlocking(
    visualDetails: string,
    subject: string | undefined,
    beatId: string,
    endBeatId?: string,
  ): string[] {
    const violations: string[] = [];
    const state = this.states.get(beatId);
    if (!state || !subject) return violations;

    const actor = state.actors.get(subject);
    if (!actor) return violations; // subject is a prop or unknown — skip
    const endActor =
      endBeatId && endBeatId !== beatId
        ? this.states.get(endBeatId)?.actors.get(subject)
        : undefined;

    const detailsLower = visualDetails.toLowerCase();
    const beatSetKey = this.beatSetMap.get(beatId);

    // Check if visual_details mentions a zone that contradicts the actor's position
    for (const [keyword, zoneIds] of this.zoneIndex) {
      const scopedZoneIds = beatSetKey
        ? new Set(Array.from(zoneIds).filter(zid => this.isZoneAllowedInSet(zid, beatSetKey)))
        : zoneIds;
      if (scopedZoneIds.size === 0) continue;

      // If actor's active zone or transition start_zone (or end_beat zone) matches any zone associated with this keyword, it is valid
      if (
        scopedZoneIds.has(actor.zone) ||
        (actor.start_zone && scopedZoneIds.has(actor.start_zone)) ||
        (endActor && (scopedZoneIds.has(endActor.zone) || (endActor.start_zone && scopedZoneIds.has(endActor.start_zone))))
      ) continue;

      const wordRegex = new RegExp(`\\b${keyword}\\b`, 'i');
      const match = wordRegex.exec(detailsLower);
      if (match) {
        const subjectLower = subject.toLowerCase().replace(/_/g, ' ');
        const keywordIdx = match.index;
        const subjectIdx = detailsLower.indexOf(subjectLower);

        if (subjectIdx !== -1 && Math.abs(keywordIdx - subjectIdx) < 80) {
          // Check if gaze, transit, surface, or prepositional phrasing precedes the keyword (e.g. "looking toward the desk", "brushing past the sofa", "resting on the desk")
          const precedingSlice = detailsLower.slice(Math.max(0, keywordIdx - 35), keywordIdx);
          const isNonStationaryOrPreposition = /\b(toward|towards|facing|faces|at|across|to|from|past|near|by|on|in|beside|against|onto|along|over|behind)\s+(?:[\w'{-]+\s*){0,3}$/i.test(precedingSlice);
          if (isNonStationaryOrPreposition) continue;

          // Check if another character in this beat is mentioned closer to this keyword
          // and that other character is actually stationed at one of this keyword's zones
          let closerOtherActor = false;
          for (const [otherCharId, otherActor] of state.actors) {
            if (otherCharId === subject) continue;
            const otherLower = otherCharId.toLowerCase().replace(/_/g, ' ');
            const otherIdx = detailsLower.indexOf(otherLower);
            if (otherIdx !== -1) {
              if (Math.abs(keywordIdx - otherIdx) < Math.abs(keywordIdx - subjectIdx) && scopedZoneIds.has(otherActor.zone)) {
                closerOtherActor = true;
                break;
              }
            }
          }
          if (closerOtherActor) continue;

          const sampleZone = Array.from(scopedZoneIds)[0];
          violations.push(
            `${subject} described near "${keyword}" (zone: ${sampleZone}) but blocking has them at ${actor.zone}`,
          );
        }
      }
    }

    // Check if visual_details describes actor standing/rising when posture is seated
    if (actor.posture === 'seated' && (!endActor || endActor.posture === 'seated')) {
      const standingKeywords = ['stands up', 'standing', 'rises', 'gets up', 'stands smoothly'];
      const subjectLower = subject.toLowerCase().replace(/_/g, ' ');
      const subjectIdx = detailsLower.indexOf(subjectLower);
      for (const kw of standingKeywords) {
        const kwIdx = detailsLower.indexOf(kw);
        if (kwIdx !== -1 && subjectIdx !== -1 && Math.abs(kwIdx - subjectIdx) < 80) {
          // Check if this keyword is actually associated with another actor in the scene
          let belongsToOther = false;
          for (const [otherCharId, otherActor] of state.actors) {
            if (otherCharId === subject) continue;
            const otherLower = otherCharId.toLowerCase().replace(/_/g, ' ');
            const otherIdx = detailsLower.indexOf(otherLower);
            if (otherIdx !== -1 && Math.abs(kwIdx - otherIdx) < Math.abs(kwIdx - subjectIdx)) {
              belongsToOther = true;
              break;
            }
          }
          if (belongsToOther) continue;

          violations.push(
            `${subject} described as "${kw}" but blocking has them seated (${actor.zone})`,
          );
        }
      }
    }

    return violations;
  }

  /**
   * Returns all character IDs tracked by the state machine.
   */
  getCharacterIds(): string[] {
    const ids = new Set<string>();
    for (const state of this.states.values()) {
      for (const id of state.actors.keys()) ids.add(id);
    }
    return Array.from(ids);
  }

  // -----------------------------------------------------------------------
  // Compilation
  // -----------------------------------------------------------------------

  private compile(beats: MetaBeat[], props: MetaProp[]): void {
    const propMetaById = new Map<string, MetaProp>(props.map(p => [p.id, p]));
    // Initialize prop locations from their declared placements
    const propLocations = new Map<string, PropState>();
    const initialHeldByChar = new Map<string, string[]>();
    const initialWornByChar = new Map<string, Map<string, string>>();
    for (const p of props) {
      const placement = p.placement;
      const isBodyDressing = this.isBodyWornDressingProp(p);
      let location = 'unknown';
      if (typeof placement === 'string') {
        // e.g. "floor({door_zone})", "surface({kitchen_counter_zone})", or "held(@MILLER)"
        const heldMatch = placement.match(/held\s*\(\s*@?([A-Za-z0-9_]+)\s*\)/i);
        const zoneMatch = placement.match(/\{([^}]+)\}/);
        if (heldMatch) {
          const charId = heldMatch[1].toUpperCase();
          if (isBodyDressing) {
            location = `worn_by:${charId}`;
            const worn = initialWornByChar.get(charId) || new Map<string, string>();
            worn.set(p.id, this.formatWornDressingDescription(p, 'adhered'));
            initialWornByChar.set(charId, worn);
          } else {
            location = `held_by:${charId}`;
            const list = initialHeldByChar.get(charId) || [];
            if (!list.includes(p.id)) list.push(p.id);
            initialHeldByChar.set(charId, list);
          }
        } else {
          location = zoneMatch ? zoneMatch[1] : placement;
        }
      } else if (placement && typeof placement === 'object') {
        if ('character' in placement && placement.character) {
          const charId = String(placement.character).replace(/^@/, '').toUpperCase();
          if (isBodyDressing) {
            location = `worn_by:${charId}`;
            const worn = initialWornByChar.get(charId) || new Map<string, string>();
            worn.set(p.id, this.formatWornDressingDescription(p, 'adhered'));
            initialWornByChar.set(charId, worn);
          } else {
            location = `held_by:${charId}`;
            const list = initialHeldByChar.get(charId) || [];
            if (!list.includes(p.id)) list.push(p.id);
            initialHeldByChar.set(charId, list);
          }
        } else if ('zone' in placement && placement.zone) {
          location = placement.zone;
        }
      }
      propLocations.set(p.id, { prop_id: p.id, location });
    }

    const distinctSets = new Set<string>(this.beatSetMap.values());
    const flashbackAllowedSetsByChar = new Map<string, Set<string>>();
    if (distinctSets.size > 1 && this.flashbackOnlyCharacters.size > 0) {
      for (const b of beats) {
        const sk = this.beatSetMap.get(b.beat_id) || 'default';
        for (const blk of b.blocking || []) {
          const blkCharUpper = String(blk.character || (blk as any).character_id || '').toUpperCase();
          if (blkCharUpper && this.flashbackOnlyCharacters.has(blkCharUpper)) {
            if (!flashbackAllowedSetsByChar.has(blkCharUpper)) {
              flashbackAllowedSetsByChar.set(blkCharUpper, new Set<string>());
            }
            flashbackAllowedSetsByChar.get(blkCharUpper)!.add(sk);
          }
        }
      }
    }

    const isExcludedInSet = (charId: string, setKey: string): boolean => {
      const upper = charId.toUpperCase();
      if (this.alwaysOffScreenCharacters.has(upper)) return true;
      if (this.flashbackOnlyCharacters.has(upper)) {
        return !(flashbackAllowedSetsByChar.get(upper)?.has(setKey) ?? false);
      }
      return false;
    };

    const prevActorsBySet = new Map<string, Map<string, ActorState>>();
    const prevWornBySet = new Map<string, Map<string, Map<string, string>>>();
    const prevRemovedBySet = new Map<string, Map<string, Set<string>>>();
    const prevExplicitConditionBySet = new Map<string, Map<string, string>>();
    let lastSetKey: string | undefined;
    let lastSceneKey: string | undefined;

    for (const beat of beats) {
      const beatId = beat.beat_id;
      this.beatOrder.push(beatId);

      const setKey = this.beatSetMap.get(beatId) || 'default';
      const sceneKey = this.beatSceneMap.get(beatId);
      const isNewScene = Boolean(
        (sceneKey && lastSceneKey && sceneKey !== lastSceneKey) ||
        (!sceneKey && lastSetKey && lastSetKey !== setKey)
      );
      const hasExplicitBlocking = Boolean(beat.blocking && beat.blocking.length > 0);
      const prevActors = (isNewScene && hasExplicitBlocking)
        ? null
        : (prevActorsBySet.get(setKey) || null);
      const prevWorn = prevWornBySet.get(setKey) || null;
      const prevRemoved = prevRemovedBySet.get(setKey) || null;
      const prevExplicitCond = prevExplicitConditionBySet.get(setKey) || null;

      const actors = new Map<string, ActorState>();
      const wornByChar = new Map<string, Map<string, string>>();
      const removedDressingsByChar = new Map<string, Set<string>>();
      const explicitConditionByChar = new Map<string, string>();

      if (prevWorn) {
        for (const [cid, wornMap] of prevWorn) {
          wornByChar.set(cid, new Map(wornMap));
        }
      }
      if (prevRemoved) {
        for (const [cid, remSet] of prevRemoved) {
          removedDressingsByChar.set(cid, new Set(remSet));
        }
      }
      if (prevExplicitCond) {
        for (const [cid, cond] of prevExplicitCond) {
          explicitConditionByChar.set(cid, cond);
        }
      }

      const ensureActorDressingState = (charId: string): { worn: Map<string, string>; removed: Set<string> } => {
        const upper = String(charId || '').toUpperCase();
        if (!wornByChar.has(upper)) {
          const initWorn = initialWornByChar.get(upper);
          wornByChar.set(upper, initWorn ? new Map(initWorn) : new Map());
        }
        if (!removedDressingsByChar.has(upper)) {
          removedDressingsByChar.set(upper, new Set());
        }
        return {
          worn: wornByChar.get(upper)!,
          removed: removedDressingsByChar.get(upper)!,
        };
      };

      // Start with carry-over from previous beat in the same set/location
      if (prevActors) {
        for (const [id, state] of prevActors) {
          actors.set(id, { ...state, props_held: [...state.props_held] });
          ensureActorDressingState(id);
        }
      }

      // Apply explicit blocking declarations (authoritative)
      if (beat.blocking && beat.blocking.length > 0) {
        for (const blk of beat.blocking) {
          const blkChar = String(blk.character || (blk as any).character_id || '');
          if (!blkChar || isExcludedInSet(blkChar, setKey)) continue;
          const endZone = blk.end_zone || blk.start_zone;
          const facing = this.deriveFacing(endZone);
          ensureActorDressingState(blkChar);

          // Parse props explicitly declared on this character's blocking line
          // e.g. "@LIEUTENANT: {kitchen_counter_zone} standing, $CRYSTAL_DECANTER"
          const prevActor = prevActors?.get(blkChar);
          const propsHeld: string[] = prevActor
            ? [...prevActor.props_held]
            : [...(initialHeldByChar.get(blkChar.toUpperCase()) || initialHeldByChar.get(blkChar) || [])];
          if (blk.action) {
            const propMatches = blk.action.match(/\$([A-Z][A-Z0-9_]*)/g);
            if (propMatches) {
              for (const m of propMatches) {
                const pid = m.slice(1);
                if (!this.isBodyWornDressingProp(propMetaById.get(pid)) && !propsHeld.includes(pid)) {
                  propsHeld.push(pid);
                }
              }
            }
          }
          // Check individual sentences in beat.action_blocks where @CHARACTER is the subject holding/picking up a prop
          // without stealing surface props or props held by another character in the same sentence
          for (const block of beat.action_blocks || []) {
            if (/^(?:INSERT|CLOSE\s+ON|ECU|CU)\b/i.test(block.trim())) continue;
            const sentences = block.split(/(?<=[.!?])\s+/);
            for (const sent of sentences) {
              if (!sent.includes(`@${blkChar}`)) continue;
              // If sentence mentions multiple @CHARACTERs, split by clause so we only inspect clauses about blkChar
              const clauses = sent.split(/;\s*|\bwhile\b|\bas\b/i);
              for (const clause of clauses) {
                if (!clause.includes(`@${blkChar}`)) continue;
                const otherCharMentioned = /^.*@[A-Z][A-Z0-9_]*/.test(clause.replace(new RegExp(`@${blkChar}\\b`, 'g'), ''));
                if (otherCharMentioned) continue;
                for (const propId of beat.props || []) {
                  if (!clause.includes(`$${propId}`)) continue;
                  if (this.isBodyWornDressingProp(propMetaById.get(propId))) continue;
                  // Only transfer a surface prop into props_held if the verb directly governs picking up / holding that prop
                  const currentLoc = propLocations.get(propId)?.location || 'unknown';
                  const isAlreadyHeldByThis = currentLoc === `held_by:${blkChar}`;
                  const isPickupVerb = new RegExp(`\\b(picks\\s+up|grabs|holds|clutches|takes|lifts|carries|snatches\\s+up|retrieves)\\s+(?:the\\s+|his\\s+|her\\s+|their\\s+|a\\s+|an\\s+|uncapped\\s+)?(?:[a-z0-9_-]+\\s+){0,3}\\$${propId}\\b`, 'i').test(clause);
                  if (isAlreadyHeldByThis || isPickupVerb) {
                    if (!propsHeld.includes(propId)) propsHeld.push(propId);
                  }
                }
              }
            }
          }

          // Wardrobe and condition: track explicit declarations separately from synthesized dressing state
          const wardrobeState = blk.wardrobe || prevActor?.wardrobe_state;
          const explicitCond = blk.condition || explicitConditionByChar.get(blkChar.toUpperCase());
          if (blk.condition) {
            explicitConditionByChar.set(blkChar.toUpperCase(), blk.condition);
          }

          actors.set(blkChar, {
            character_id: blkChar,
            zone: endZone,
            start_zone: blk.start_zone,
            posture: blk.posture,
            ...(blk.pose ? { pose_id: blk.pose } : {}),
            action: blk.action,
            facing,
            props_held: propsHeld,
            wardrobe_state: wardrobeState,
            condition: explicitCond,
          });

          // Update prop locations for held props
          for (const pid of propsHeld) {
            propLocations.set(pid, { prop_id: pid, location: `held_by:${blkChar}` });
          }
        }
      }

      // For characters mentioned in the beat but not in blocking, carry over
      const blockedCharsUpper = new Set(
        (beat.blocking || []).map(blk => String(blk.character || (blk as any).character_id || '').toUpperCase()).filter(Boolean)
      );
      const actionBlocksText = (beat.action_blocks || []).join(' ');
      for (const charId of beat.characters || []) {
        if (isExcludedInSet(charId, setKey)) continue;
        const charUpper = charId.toUpperCase();
        const charDialogues = (beat.dialogue || []).filter(d => String(d.speaker_id || '').toUpperCase() === charUpper);
        const onlyOffScreenVoice =
          charDialogues.length > 0 &&
          charDialogues.every(d => (d as any).off_screen === true) &&
          !blockedCharsUpper.has(charUpper) &&
          !new RegExp(`@${charId}\\b`, 'i').test(actionBlocksText);
        if (onlyOffScreenVoice) continue;
        ensureActorDressingState(charId);
        if (!actors.has(charId) && prevActors?.has(charId)) {
          const prev = prevActors.get(charId)!;
          actors.set(charId, { ...prev, props_held: [...prev.props_held] });
        } else if (!actors.has(charId)) {
          // First appearance with no blocking — try to infer from action text
          const inferredZone = this.inferZoneFromText((beat.action_blocks || []).join(' '), charId);
          actors.set(charId, {
            character_id: charId,
            zone: inferredZone || 'unknown',
            posture: 'standing',
            facing: inferredZone ? this.deriveFacing(inferredZone) : undefined,
            props_held: [...(initialHeldByChar.get(charId.toUpperCase()) || initialHeldByChar.get(charId) || [])],
          });
        }
      }

      // Beat-level action-block transition pass:
      // 1) Release / set-down / drop / hide of handheld props
      // 2) Peel-off / removal of body-worn dressings (immediate or deferred to end-of-beat)
      // 3) Application of wrapped body dressings (e.g. compression wraps/bandages/slings)
      const deferredEndOfBeatRemovals: Array<{ propId: string; targetZone: string; charId?: string }> = [];
      const blocks = beat.action_blocks || [];
      const beatActorIds = Array.from(actors.keys());
      const propIdsInBeat = new Set<string>(beat.props || []);
      for (const st of actors.values()) {
        for (const pid of st.props_held) propIdsInBeat.add(pid);
      }
      for (const wMap of wornByChar.values()) {
        for (const pid of wMap.keys()) propIdsInBeat.add(pid);
      }

      for (let blockIdx = 0; blockIdx < blocks.length; blockIdx++) {
        const blockText = blocks[blockIdx];
        const sentences = blockText.split(/(?<=[.!?])\s+/);
        for (const sent of sentences) {
          for (const propId of propIdsInBeat) {
            if (!sent.includes(`$${propId}`)) continue;
            const propMeta = propMetaById.get(propId);
            const isBodyDressing = this.isBodyWornDressingProp(propMeta);

            // (A) Body-dressing application (wrap / fasten / tape / strap around body part)
            if (isBodyDressing && this.matchesBodyDressingApply(sent, propId)) {
              const recipientId = this.resolveDressingRecipient(sent, beatActorIds, propId, wornByChar);
              if (recipientId) {
                const { worn, removed } = ensureActorDressingState(recipientId);
                worn.set(propId, this.formatWornDressingDescription(propMeta, 'wrapped'));
                removed.delete(propId);
                propLocations.set(propId, { prop_id: propId, location: `worn_by:${recipientId}` });
                for (const st of actors.values()) {
                  const idx = st.props_held.indexOf(propId);
                  if (idx !== -1) st.props_held.splice(idx, 1);
                }
              }
              continue;
            }

            // (B) Body-dressing peel-off / removal
            if (isBodyDressing && this.matchesBodyDressingRemove(sent, propId)) {
              const targetZone = this.resolveReleaseTargetZone(sent, propLocations, actors);
              const earlierDepictsAttached = blocks
                .slice(0, blockIdx)
                .some(prevBlk => prevBlk.includes(`$${propId}`) && !this.matchesBodyDressingRemove(prevBlk, propId));
              const isFinalCleanupSentence =
                earlierDepictsAttached &&
                (blockIdx === blocks.length - 1 || /\blast\b[^.!?]*\b(?:free|off)\b/i.test(sent));
              const stillPeelingInEarlierBlock = earlierDepictsAttached || (blockIdx > 0 && /\bpeel/i.test(blocks.slice(0, blockIdx).join(' ')) && blocks.slice(0, blockIdx).some(b => b.includes(`$${propId}`)));

              let targetCharId: string | undefined;
              const charMention = sent.match(/@([A-Z][A-Z0-9_]*)/);
              if (charMention && wornByChar.get(charMention[1].toUpperCase())?.has(propId)) {
                targetCharId = charMention[1].toUpperCase();
              } else {
                for (const [cid, wMap] of wornByChar) {
                  if (wMap.has(propId)) {
                    targetCharId = cid;
                    break;
                  }
                }
              }

              if (isFinalCleanupSentence || stillPeelingInEarlierBlock) {
                deferredEndOfBeatRemovals.push({ propId, targetZone, charId: targetCharId });
              } else if (targetCharId) {
                const { worn, removed } = ensureActorDressingState(targetCharId);
                worn.delete(propId);
                removed.add(propId);
                propLocations.set(propId, { prop_id: propId, location: targetZone });
              }
              continue;
            }

            // (C) Handheld prop release / set-down / drop / slide-beneath
            if (!isBodyDressing && this.matchesHandheldPropRelease(sent, propId)) {
              const targetZone = this.resolveReleaseTargetZone(sent, propLocations, actors);
              for (const st of actors.values()) {
                const idx = st.props_held.indexOf(propId);
                if (idx !== -1) st.props_held.splice(idx, 1);
              }
              propLocations.set(propId, { prop_id: propId, location: targetZone });
            }
          }
        }
      }

      // Apply synthesized dressing/removal conditions to every actor snapshot in this beat
      for (const [id, state] of actors) {
        const upper = id.toUpperCase();
        const worn = wornByChar.get(upper) || new Map<string, string>();
        const removed = removedDressingsByChar.get(upper) || new Set<string>();
        const explicitCond = explicitConditionByChar.get(upper);
        state.condition = this.buildActorConditionText(explicitCond, worn, removed);
      }

      // Determine if blocking changed
      let blockingChanged = false;
      if (prevActors) {
        for (const [id, state] of actors) {
          const prev = prevActors.get(id);
          if (!prev || prev.zone !== state.zone || prev.posture !== state.posture) {
            blockingChanged = true;
            break;
          }
        }
      }

      // Build axis of action
      const axis = beat.axis_of_action
        ? {
            actor_a: beat.axis_of_action.actor_a,
            actor_b: beat.axis_of_action.actor_b,
            a_side: beat.axis_of_action.side_for_coverage || (beat.axis_of_action as any).a_side,
          }
        : undefined;

      this.states.set(beatId, {
        beat_id: beatId,
        actors,
        props: new Map(propLocations),
        axis_of_action: axis,
        blocking_changed: blockingChanged,
      });

      // Apply deferred end-of-beat removals only to carry-over state for subsequent beats
      const nextWornByChar = new Map<string, Map<string, string>>();
      for (const [cid, wMap] of wornByChar) {
        nextWornByChar.set(cid, new Map(wMap));
      }
      const nextRemovedByChar = new Map<string, Set<string>>();
      for (const [cid, rSet] of removedDressingsByChar) {
        nextRemovedByChar.set(cid, new Set(rSet));
      }
      for (const rem of deferredEndOfBeatRemovals) {
        const cid = rem.charId;
        if (cid) {
          nextWornByChar.get(cid)?.delete(rem.propId);
          if (!nextRemovedByChar.has(cid)) nextRemovedByChar.set(cid, new Set());
          nextRemovedByChar.get(cid)!.add(rem.propId);
        } else {
          for (const [k, wMap] of nextWornByChar) {
            if (wMap.delete(rem.propId)) {
              if (!nextRemovedByChar.has(k)) nextRemovedByChar.set(k, new Set());
              nextRemovedByChar.get(k)!.add(rem.propId);
            }
          }
        }
        propLocations.set(rem.propId, { prop_id: rem.propId, location: rem.targetZone });
      }

      prevActorsBySet.set(setKey, actors);
      prevWornBySet.set(setKey, nextWornByChar);
      prevRemovedBySet.set(setKey, nextRemovedByChar);
      prevExplicitConditionBySet.set(setKey, explicitConditionByChar);
      lastSetKey = setKey;
      if (sceneKey) lastSceneKey = sceneKey;
    }
  }

  private isBodyWornDressingProp(prop?: MetaProp): boolean {
    if (!prop) return false;
    const text = `${prop.id} ${prop.prompt || ''} ${(prop as any).description || ''}`;
    return (
      /\b(?:rib_tape|medical\s+tape|elastic_wrap|elastic\s+(?:medical\s+)?compression\s+bandage|compression\s+bandage|chest\s+wrap|gauze\s+wrap|adhesive\s+bandage|sling|cast|splint)\b/i.test(text) ||
      /\b(?:adhered|taped|wrapped|bandaged|strapped|fastened)\b[^.]{0,40}\b(?:ribs?|ribcage|chest|torso|flank|arm|wrist|forehead|neck|shoulder|leg|ankle|waist|skin|wound)\b/i.test(text)
    );
  }

  private formatWornDressingDescription(prop: MetaProp | undefined, mode: 'adhered' | 'wrapped'): string {
    const raw = String(prop?.prompt || (prop as any)?.visual_description || prop?.id || '');
    if (!raw.trim()) return prop?.id || '';
    let cleaned = cleanWornDressingPrompt(raw);
    if (mode === 'wrapped') {
      cleaned = cleaned.replace(/^a\s+rolled\s+/i, 'Wrapped ');
      if (!/\b(?:ribcage|torso|chest|shoulder|arm|wrist|waist|leg|ankle)\b/i.test(cleaned)) {
        cleaned += ' snugly wrapped horizontally around the lower ribcage/torso';
      }
    }
    return cleaned;
  }

  private matchesHandheldPropRelease(sent: string, propId: string): boolean {
    const verbRe = /\b(?:sets?|places?|puts?|lowers?|lays?|drops?|slides?|shoves?|tucks?|leaves?|discards?|tosses?)\b/gi;
    let m: RegExpExecArray | null;
    while ((m = verbRe.exec(sent)) !== null) {
      const afterVerb = sent.slice(m.index + m[0].length);
      const propMatch = new RegExp(`\\$${propId}\\b`).exec(afterVerb);
      if (!propMatch) continue;
      const between = afterVerb.slice(0, propMatch.index);
      // Do not match across prepositions (where $PROP is the destination receptacle, e.g. "drops them into $FIRST_AID_KIT")
      if (/\b(?:into|onto|beside|beneath|under|against|behind|on|in|from|off)\b/i.test(between)) continue;
      // Ensure this is a short direct object phrase (<= 8 words) followed by a spatial placement modifier
      const words = between.trim().split(/\s+/).filter(Boolean);
      if (words.length > 8) continue;
      const tail = afterVerb.slice(propMatch.index + propMatch[0].length);
      if (/(?:^|\s)(?:and\s+\$[A-Z0-9_]+\s+)*(?:open|down|back|flat|beside|on|onto|into|beneath|under|in|against|across)\b/i.test(tail)) {
        return true;
      }
    }
    return false;
  }

  private matchesBodyDressingRemove(sent: string, propId: string): boolean {
    const re = new RegExp(
      `\\b(?:draws?|peels?|pulls?|strips?|tears?|removes?|takes?)\\b[^.!?]{0,60}\\$${propId}\\b(?:[^.!?]{0,45}\\b(?:free|off|away)\\b|[^.!?]{0,70}\\b(?:drops?|discards?|tosses?)\\s+(?:it|them)\\s+(?:into|onto|in|on)\\b)`,
      'i'
    );
    return re.test(sent);
  }

  private matchesBodyDressingApply(sent: string, propId: string): boolean {
    const verbBeforeRe = new RegExp(
      `\\b(?:passing|passes|winding|winds|wrapping|wraps|looping|loops|feeding|feeds|hauling|hauls|pulling|pulls|fastening|fastens|taping|tapes|strapping|straps|securing|secures)\\b[^.!?]{0,60}\\$${propId}\\b[^.!?]{0,60}\\b(?:around|behind|across|over|tight\\s+across)\\b[^.!?]{0,45}\\b(?:spine|back|ribs?|ribcage|chest|torso|flank|waist|shoulder|arm|wrist|leg|ankle|skin|bruised)\\b`,
      'i'
    );
    const passiveRe = new RegExp(
      `\\$${propId}\\b[^.!?]{0,30}\\b(?:stretches|tightens|cinches|wraps)\\b[^.!?]{0,45}\\b(?:around|behind|across|over)\\b[^.!?]{0,45}\\b(?:spine|back|ribs?|ribcage|chest|torso|flank|waist|shoulder|arm|wrist|leg|ankle|skin|bruised)\\b`,
      'i'
    );
    return verbBeforeRe.test(sent) || passiveRe.test(sent);
  }

  private resolveDressingRecipient(
    sent: string,
    beatActorIds: string[],
    propId?: string,
    wornByChar?: Map<string, Map<string, string>>
  ): string | undefined {
    // Scope to the local clause containing $PROP so shot headers ("two-shot on @ELENA:") and unrelated clauses do not pollute recipient inference
    const clauses = sent.split(/(?:;\s*|:\s*|\bwhile\b|\bas\b)/i);
    const propClause = (propId ? clauses.find(c => c.includes(`$${propId}`)) : undefined) || sent;
    const propTokenIdx = propId ? propClause.indexOf(`$${propId}`) : -1;
    const afterProp = propTokenIdx !== -1 ? propClause.slice(propTokenIdx + propId!.length + 1) : propClause;
    const bodyTargetMatch = afterProp.match(
      /\b(?:around|behind|across|over|off|on)\s+(?:[^.!?]{0,20})@([A-Z][A-Z0-9_]*)\b/i
    );
    if (bodyTargetMatch) {
      return bodyTargetMatch[1].toUpperCase();
    }
    // If an actor is already wearing this body dressing in the scene, adjustments/tightening keep it on them
    if (propId && wornByChar) {
      for (const [cid, wMap] of wornByChar) {
        if (wMap.has(propId)) {
          return cid;
        }
      }
    }
    // Check possessive pronoun / applier-limb distinction inside the local clause
    const clauseActorMentions = Array.from(propClause.matchAll(/@([A-Z][A-Z0-9_]*)/g)).map(m => m[1].toUpperCase());
    if (clauseActorMentions.length === 1 && beatActorIds.length >= 2) {
      const actingUpper = clauseActorMentions[0];
      const hasPatientBodyPronoun =
        /\b(?:his|her|their)\s+(?:bare\s+)?(?:spine|back|ribs?|ribcage|chest|torso|flank|waist|shoulder)\b/i.test(afterProp);
      const hasApplierLimbPossessive = new RegExp(
        `@${actingUpper}\\s*'s\\s+(?:thumbs?|fingers?|hands?|palms?)\\b`,
        'i'
      ).test(propClause);
      if (hasPatientBodyPronoun || hasApplierLimbPossessive) {
        const other = beatActorIds.find(id => id.toUpperCase() !== actingUpper);
        if (other) return other;
      }
      return actingUpper;
    }
    return clauseActorMentions[0] || beatActorIds[beatActorIds.length - 1];
  }

  private resolveReleaseTargetZone(
    sent: string,
    propLocations: Map<string, PropState>,
    actors: Map<string, ActorState>
  ): string {
    const zoneMatch = sent.match(/\{([a-z0-9_]+)\}/i);
    if (zoneMatch) return zoneMatch[1];
    const intoPropMatch = sent.match(/\binto\s+(?:the\s+|open\s+)?\$([A-Z][A-Z0-9_]*)/i);
    if (intoPropMatch) {
      const containerLoc = propLocations.get(intoPropMatch[1])?.location;
      if (containerLoc && !containerLoc.startsWith('held_by:')) return containerLoc;
    }
    const charMatch = sent.match(/@([A-Z][A-Z0-9_]*)/);
    if (charMatch) {
      const actorZone = actors.get(charMatch[1])?.zone || actors.get(charMatch[1].toUpperCase())?.zone;
      if (actorZone && actorZone !== 'unknown') return actorZone;
    }
    return 'surface';
  }

  private buildActorConditionText(
    explicitCond: string | undefined,
    worn: Map<string, string>,
    removed: Set<string>
  ): string | undefined {
    const parts: string[] = [];
    if (explicitCond && explicitCond.trim().length > 0) {
      parts.push(explicitCond.trim());
    }
    if (worn.size > 0) {
      const wornEntries = Array.from(worn.entries())
        .map(([pid, desc]) => `${pid} (${desc})`)
        .join('; ');
      const removedSuffix =
        removed.size > 0 ? `; NO ${Array.from(removed).join(', ')} (already removed)` : '';
      parts.push(`Active body dressing: ${wornEntries}${removedSuffix}`);
    } else if (removed.size > 0) {
      parts.push(
        `Previously removed dressing [${Array.from(removed).join(', ')}] is GONE — bare skin / natural bruising ONLY; NO medical tape, NO bandage wrap, NO chest gauze attached`
      );
    }
    return parts.length > 0 ? parts.join(' | ') : undefined;
  }

  private normalizeZoneId(zoneId: string): string {
    return zoneId.trim().replace(/^\{|\}$/g, '').toLowerCase();
  }

  private recordZoneOwnership(
    setKey: string,
    zoneId: string | undefined,
    targetMap: Map<string, Set<string>>,
  ): void {
    if (!zoneId) return;
    const zLower = this.normalizeZoneId(zoneId);
    if (!zLower || zLower === 'unknown') return;
    let setZones = targetMap.get(setKey);
    if (!setZones) {
      setZones = new Set();
      targetMap.set(setKey, setZones);
    }
    setZones.add(zLower);

    let owners = this.zoneToSets.get(zLower);
    if (!owners) {
      owners = new Set();
      this.zoneToSets.set(zLower, owners);
    }
    owners.add(setKey);
  }

  private isZoneAllowedInSet(zoneId: string, setKey: string): boolean {
    const zLower = this.normalizeZoneId(zoneId);
    if (!zLower) return false;
    const explicitForSet = this.explicitSetZones.get(setKey);
    if (explicitForSet && explicitForSet.size > 0) {
      return explicitForSet.has(zLower) || Boolean(this.observedSetZones.get(setKey)?.has(zLower));
    }
    const owningSets = this.zoneToSets.get(zLower);
    if (owningSets && owningSets.size > 0 && !owningSets.has(setKey)) {
      return false;
    }
    return true;
  }

  private deriveFacing(zoneId: string): string | undefined {
    const zone = this.zoneMetadata.get(zoneId);
    return zone?.facing;
  }

  private inferZoneFromText(text: string, characterId: string): string | undefined {
    const lower = text.toLowerCase();
    const charLower = characterId.toLowerCase();

    // Look for patterns like "@CHARACTER ... {zone}"
    const charIdx = lower.indexOf(`@${charLower}`);
    if (charIdx === -1) return undefined;

    // Search for zone references near the character mention
    const nearby = lower.slice(charIdx, charIdx + 120);
    const zoneMatch = nearby.match(/\{([^}]+)\}/);
    return zoneMatch ? zoneMatch[1] : undefined;
  }
}

function cleanWornDressingPrompt(rawText: string): string {
  return String(rawText || '')
    .trim()
    .replace(/\.\s*$/, '')
    .replace(/,?\s+before\s+being\b[^.;]*/i, '')
    .trim()
    .replace(/\.\s*$/, '');
}

function getWorldStatePropEntries(props: unknown): Array<[string, any]> {
  if (!props) return [];
  if (props instanceof Map) {
    return Array.from(props.entries());
  }
  if (typeof props === 'object') {
    return Object.entries(props as Record<string, any>);
  }
  return [];
}

/**
 * Collects initial body-worn dressings (`location: "worn_by:<CHARACTER_ID>"`) from the
 * earliest populated `world_states[].props` snapshot in each scene, keyed by uppercase character ID.
 */
export function collectInitialWornDressingsByCharacter(sequence: {
  props?: any[];
  scenes?: any[];
}): Map<string, Array<{ propId: string; description: string }>> {
  const propMetaById = new Map<string, any>();
  for (const prop of sequence?.props || []) {
    const pid = String(prop?.id || '').trim().toUpperCase();
    if (pid) {
      propMetaById.set(pid, prop);
    }
  }

  const byCharacter = new Map<string, Array<{ propId: string; description: string }>>();
  const seenPropsByCharacter = new Map<string, Set<string>>();

  for (const scene of sequence?.scenes || []) {
    const worldStates = Array.isArray(scene?.world_states) ? scene.world_states : [];
    const earliestWithProps = worldStates.find(
      (ws: any) => getWorldStatePropEntries(ws?.props).length > 0,
    );
    if (!earliestWithProps) continue;

    for (const [key, pState] of getWorldStatePropEntries(earliestWithProps.props)) {
      const location = String(pState?.location || '').trim();
      if (!/^worn_by:/i.test(location)) continue;

      const charId = location.slice('worn_by:'.length).trim().toUpperCase();
      const propId = String(pState?.prop_id || key).trim().toUpperCase();
      if (!charId || !propId) continue;

      let seen = seenPropsByCharacter.get(charId);
      if (!seen) {
        seen = new Set<string>();
        seenPropsByCharacter.set(charId, seen);
      }
      if (seen.has(propId)) continue;
      seen.add(propId);

      const propMeta = propMetaById.get(propId);
      const rawDesc = String(
        propMeta?.prompt || propMeta?.visual_description || propId,
      );
      const description = cleanWornDressingPrompt(rawDesc) || propId;

      let list = byCharacter.get(charId);
      if (!list) {
        list = [];
        byCharacter.set(charId, list);
      }
      list.push({ propId, description });
    }
  }

  return byCharacter;
}

/**
 * Returns uppercase prop IDs for initially worn body dressings that never appear as the
 * subject of a standalone INSERT shot, so the pipeline does not generate separate 2D studio
 * close-up prop reference sheets for dressings baked directly into a character's DNA sheet.
 */
export function collectBodyWornOnlyPropIds(sequence: {
  props?: any[];
  scenes?: any[];
}): Set<string> {
  const initialWorn = collectInitialWornDressingsByCharacter(sequence);
  const insertSubjects = new Set<string>();
  for (const scene of sequence?.scenes || []) {
    for (const shot of scene?.shots || []) {
      if (String(shot?.shot_type || '').trim().toUpperCase() === 'INSERT') {
        const subject = String(shot?.subject || '').trim().toUpperCase();
        if (subject) {
          insertSubjects.add(subject);
        }
      }
    }
  }

  const bodyWornOnly = new Set<string>();
  for (const dressings of initialWorn.values()) {
    for (const { propId } of dressings) {
      if (!insertSubjects.has(propId)) {
        bodyWornOnly.add(propId);
      }
    }
  }
  return bodyWornOnly;
}

/**
 * Flattens `world_states` across all scenes in a sequence while preserving scene/beat order
 * and deduplicating entries with the same non-empty `beat_id`.
 */
export function collectSequenceWorldStates<T extends { beat_id?: string }>(
  scenes: Array<{ world_states?: T[] }> | undefined,
): T[] {
  const result: T[] = [];
  const seenBeatIds = new Set<string>();

  for (const scene of scenes || []) {
    if (!Array.isArray(scene?.world_states)) continue;
    for (const ws of scene.world_states) {
      if (!ws) continue;
      const beatId = typeof ws.beat_id === 'string' ? ws.beat_id.trim() : '';
      if (beatId) {
        if (seenBeatIds.has(beatId)) continue;
        seenBeatIds.add(beatId);
      }
      result.push(ws);
    }
  }

  return result;
}
