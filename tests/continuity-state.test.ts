import { describe, it, expect } from 'vitest';
import fs from 'fs';
import path from 'path';
import {
  ContinuityStateMachine,
  collectInitialWornDressingsByCharacter,
  collectBodyWornOnlyPropIds,
  collectSequenceWorldStates,
} from '../src/pipeline/continuity-state';
import { compileFull } from '../scripts/generator/compile';
import { parse } from '../scripts/generator/parser';

describe('ContinuityStateMachine (held prop release & body-dressing lifecycle)', () => {
  it('tracks FIRST_AID_KIT set-down, OLD_RIB_TAPE removal, bare bruising, and ELASTIC_WRAP application across two_fingers_of_slack beats', () => {
    const scriptPath = path.resolve(
      __dirname,
      '../scripts/writer/output/contact_drama_20261117_162837/two_fingers_of_slack.nss.md'
    );
    const src = fs.readFileSync(scriptPath, 'utf8');
    const meta = compileFull(parse(src));
    const allBeats = meta.scenes.flatMap(s => s.beats);
    const sm = new ContinuityStateMachine(allBeats, meta.zones || [], meta.props, meta.characters);

    // Beat 1: hidden_draft — ELENA enters carrying FIRST_AID_KIT; DANIEL wears OLD_RIB_TAPE (NOT handheld)
    const hiddenDraft = sm.getState('hidden_draft')!;
    expect(hiddenDraft.actors.get('ELENA')!.props_held).toContain('FIRST_AID_KIT');
    expect(hiddenDraft.actors.get('DANIEL')!.props_held).not.toContain('OLD_RIB_TAPE');
    expect(hiddenDraft.actors.get('DANIEL')!.condition).toContain('OLD_RIB_TAPE');

    // Beat 2: two_fingers_rule — ELENA sets FIRST_AID_KIT open beside {bed_east_side} at start of beat
    const twoFingers = sm.getState('two_fingers_rule')!;
    expect(twoFingers.actors.get('ELENA')!.props_held).not.toContain('FIRST_AID_KIT');
    expect(twoFingers.actors.get('DANIEL')!.props_held).not.toContain('OLD_RIB_TAPE');
    expect(twoFingers.actors.get('DANIEL')!.condition).toContain('OLD_RIB_TAPE');

    // Beat 3: peeling_the_tape — ELENA still empty-handed (kit on bed_east_side), peeling strips still present on DANIEL during beat
    const peeling = sm.getState('peeling_the_tape')!;
    expect(peeling.actors.get('ELENA')!.props_held).not.toContain('FIRST_AID_KIT');
    expect(peeling.actors.get('DANIEL')!.props_held).not.toContain('OLD_RIB_TAPE');
    expect(peeling.actors.get('DANIEL')!.condition).toContain('OLD_RIB_TAPE');

    // Beats 4-6: antiseptic_rehearsal, sternum_pressure, frozen_palm — OLD_RIB_TAPE is GONE (bare bruised skin)
    for (const bareBeatId of ['antiseptic_rehearsal', 'sternum_pressure', 'frozen_palm']) {
      const st = sm.getState(bareBeatId)!;
      expect(st.actors.get('ELENA')!.props_held).not.toContain('FIRST_AID_KIT');
      expect(st.actors.get('DANIEL')!.props_held).not.toContain('OLD_RIB_TAPE');
      const cond = st.actors.get('DANIEL')!.condition || '';
      expect(cond).toMatch(/OLD_RIB_TAPE.*GONE/i);
      expect(cond).toMatch(/bare skin|NO medical tape/i);
    }

    // Beats 7-11: winding_the_wrap through doorway_ultimatum — DANIEL wears ELASTIC_WRAP, NO OLD_RIB_TAPE
    for (const wrappedBeatId of [
      'winding_the_wrap',
      'zero_slack',
      'retrieving_the_pen',
      'dropping_the_pen',
      'doorway_ultimatum',
    ]) {
      const st = sm.getState(wrappedBeatId)!;
      expect(st.actors.get('ELENA')!.props_held).not.toContain('FIRST_AID_KIT');
      expect(st.actors.get('DANIEL')!.props_held).not.toContain('OLD_RIB_TAPE');
      const cond = st.actors.get('DANIEL')!.condition || '';
      expect(cond).toContain('ELASTIC_WRAP');
      expect(cond).toMatch(/NO OLD_RIB_TAPE/i);
    }

    // Beat 11: doorway_ultimatum — ELENA dropped CONFESSION_LETTER & NIGHTSTAND_PEN in dropping_the_pen; stands arms folded empty-handed
    const ultimatum = sm.getState('doorway_ultimatum')!;
    expect(ultimatum.actors.get('ELENA')!.props_held).toEqual([]);

    // ELENA must never inherit DANIEL's rib tape or elastic wrap condition on any beat
    for (const st of sm.getAllStates()) {
      const elena = st.actors.get('ELENA');
      if (elena) {
        expect(elena.condition).toBeUndefined();
      }
    }
  });

  it('handles generic prop set-down beside/into zones, body dressing peel-off, and wrapping onto another actor', () => {
    const zones = [
      { id: 'desk_zone', furniture: 'desk', posture: 'standing' },
      { id: 'chair_zone', furniture: 'chair', posture: 'seated' },
    ];
    const props: any[] = [
      { id: 'BRIEFCASE', placement: 'held(@ALICE)', prompt: 'worn leather briefcase' },
      { id: 'SHOULDER_SLING', placement: 'held(@BOB)', prompt: 'blue medical sling strapped across his left shoulder' },
      { id: 'COMBAT_BANDAGE', placement: 'surface({desk_zone})', prompt: 'A rolled wide tan elastic compression bandage' },
    ];
    const beats: any[] = [
      {
        beat_id: 'b1',
        props: ['BRIEFCASE', 'SHOULDER_SLING'],
        characters: ['ALICE', 'BOB'],
        blocking: [
          { character: 'ALICE', start_zone: 'desk_zone', posture: 'standing', action: 'entering' },
          { character: 'BOB', start_zone: 'chair_zone', posture: 'seated', action: 'waiting' },
        ],
        action_blocks: [
          '@ALICE crosses to {desk_zone} and sets $BRIEFCASE open beside the lamp.',
          '@ALICE tears $SHOULDER_SLING free off @BOB and drops it into the trash.',
        ],
      },
      {
        beat_id: 'b2',
        props: ['COMBAT_BANDAGE'],
        characters: ['ALICE', 'BOB'],
        blocking: [
          { character: 'ALICE', start_zone: 'desk_zone', posture: 'standing', action: 'bandaging' },
          { character: 'BOB', start_zone: 'chair_zone', posture: 'seated', action: 'bracing' },
        ],
        action_blocks: [
          '@ALICE wraps $COMBAT_BANDAGE tightly across his ribs around his torso.',
        ],
      },
    ];

    const sm = new ContinuityStateMachine(beats, zones as any, props);
    const s1 = sm.getState('b1')!;
    expect(s1.actors.get('ALICE')!.props_held).not.toContain('BRIEFCASE');
    expect(s1.actors.get('BOB')!.props_held).not.toContain('SHOULDER_SLING');
    expect(s1.actors.get('BOB')!.condition).toMatch(/SHOULDER_SLING.*GONE/i);

    const s2 = sm.getState('b2')!;
    expect(s2.actors.get('BOB')!.condition).toContain('COMBAT_BANDAGE');
    expect(s2.actors.get('BOB')!.condition).not.toContain('A rolled ');
  });

  it('collects initial worn dressings by character and identifies body-worn-only props excluding INSERT subjects', () => {
    const scriptPath = path.resolve(
      __dirname,
      '../scripts/writer/output/contact_drama_20261117_162837/two_fingers_of_slack.nss.md'
    );
    const src = fs.readFileSync(scriptPath, 'utf8');
    const meta = compileFull(parse(src));
    const allBeats = meta.scenes.flatMap(s => s.beats);
    const sm = new ContinuityStateMachine(allBeats, meta.zones || [], meta.props, meta.characters);
    const worldStates = sm.serialize();

    const twoFingersSeqLike = {
      props: meta.props,
      scenes: [
        {
          world_states: worldStates,
          shots: [
            { shot_id: 'shot_003', shot_type: 'INSERT', subject: 'NIGHTSTAND_PEN' },
            { shot_id: 'shot_026', shot_type: 'INSERT', subject: 'ANTISEPTIC_SWAB' },
            { shot_id: 'shot_036', shot_type: 'INSERT', subject: 'GAUZE_PAD' },
            { shot_id: 'shot_049', shot_type: 'INSERT', subject: 'ELASTIC_WRAP' },
          ],
        },
      ],
    };

    const wornMap = collectInitialWornDressingsByCharacter(twoFingersSeqLike);
    expect(Array.from(wornMap.keys())).toEqual(['DANIEL']);
    const danielDressings = wornMap.get('DANIEL')!;
    expect(danielDressings).toHaveLength(1);
    expect(danielDressings[0].propId).toBe('OLD_RIB_TAPE');
    expect(danielDressings[0].description).toContain('weathered beige cloth medical tape');
    expect(danielDressings[0].description).not.toContain('before being peeled');

    const bodyWornOnly = collectBodyWornOnlyPropIds(twoFingersSeqLike);
    expect(bodyWornOnly.has('OLD_RIB_TAPE')).toBe(true);
    expect(bodyWornOnly.has('ELASTIC_WRAP')).toBe(false);
    expect(bodyWornOnly.has('FIRST_AID_KIT')).toBe(false);
    expect(bodyWornOnly.has('CONFESSION_LETTER')).toBe(false);

    // If an initially worn dressing is ALSO the subject of an INSERT shot, keep it out of bodyWornOnly
    const seqWithWornInsert = {
      props: [
        { id: 'SHOULDER_SLING', prompt: 'blue medical sling across his left shoulder before being removed.' },
        { id: 'WRIST_SPLINT', visual_description: 'black neoprene brace on right wrist' },
      ],
      scenes: [
        {
          world_states: [
            {
              beat_id: 'beat_1',
              actors: {},
              props: {
                SHOULDER_SLING: { prop_id: 'SHOULDER_SLING', location: 'worn_by:BOB' },
                WRIST_SPLINT: { prop_id: 'WRIST_SPLINT', location: 'worn_by:BOB' },
              },
              blocking_changed: false,
            },
          ],
          shots: [{ shot_id: 'shot_010', shot_type: 'INSERT', subject: 'WRIST_SPLINT' }],
        },
      ],
    };

    const wornBob = collectInitialWornDressingsByCharacter(seqWithWornInsert).get('BOB')!;
    expect(wornBob.map(d => d.propId)).toEqual(['SHOULDER_SLING', 'WRIST_SPLINT']);
    expect(wornBob[0].description).toBe('blue medical sling across his left shoulder');

    const wornOnlyWithInsert = collectBodyWornOnlyPropIds(seqWithWornInsert);
    expect(wornOnlyWithInsert.has('SHOULDER_SLING')).toBe(true);
    expect(wornOnlyWithInsert.has('WRIST_SPLINT')).toBe(false);
  });

  it('collectSequenceWorldStates flattens world_states across all scenes and deduplicates beat_ids', () => {
    const scenes = [
      {
        scene_id: 'scene_01',
        world_states: [{ beat_id: 'host_prologue', actors: { HOST: { zone: 'host_spot_zone' } } }],
      },
      {
        scene_id: 'scene_02',
        world_states: [
          { beat_id: 'tavern_open', actors: { DANIEL: { zone: 'bar_stool_west_zone' } } },
          { beat_id: 'first_stall', actors: { DANIEL: { zone: 'behind_bar_zone' } } },
        ],
      },
      {
        scene_id: 'scene_03',
        world_states: [{ beat_id: 'host_prologue', actors: { HOST: { zone: 'duplicate_should_skip' } } }],
      },
      {
        scene_id: 'scene_04',
        world_states: [
          { beat_id: 'walkout_attempt', actors: { DANIEL: { zone: 'tavern_door_zone' } } },
        ],
      },
    ];

    const flattened = collectSequenceWorldStates(scenes);
    expect(flattened.map((b) => b.beat_id)).toEqual([
      'host_prologue',
      'tavern_open',
      'first_stall',
      'walkout_attempt',
    ]);
    expect(flattened[0].actors.HOST.zone).toBe('host_spot_zone');
    expect(collectSequenceWorldStates(undefined)).toEqual([]);
  });

  it('validateStructuredShot accepts compound +-joined subjects when all actors are present and flags missing constituents', () => {
    const zones = [
      { id: 'supper_table_zone', furniture: 'dining table', posture: 'seated' },
      { id: 'hearth_seating_zone', furniture: 'armchair', posture: 'seated' },
    ];
    const beats: any[] = [
      {
        beat_id: 'ep01_ch01_beat_1',
        characters: ['HANNAH_HALVORSEN', 'BENNETT_BRENNAN'],
        blocking: [
          { character: 'HANNAH_HALVORSEN', start_zone: 'supper_table_zone', posture: 'seated' },
          { character: 'BENNETT_BRENNAN', start_zone: 'hearth_seating_zone', posture: 'seated' },
        ],
      },
    ];
    const sm = new ContinuityStateMachine(beats, zones as any, []);

    const okViolations = sm.validateStructuredShot({
      shot_id: 'shot_021',
      beat: 'ep01_ch01_beat_1',
      subject: 'HANNAH_HALVORSEN+BENNETT_BRENNAN',
    });
    expect(okViolations).toEqual([]);

    const missingViolations = sm.validateStructuredShot({
      shot_id: 'shot_022',
      beat: 'ep01_ch01_beat_1',
      subject: 'HANNAH_HALVORSEN+GHOST_ACTOR',
    });
    expect(missingViolations).toHaveLength(1);
    expect(missingViolations[0]).toContain('GHOST_ACTOR');
    expect(missingViolations[0]).not.toContain('HANNAH_HALVORSEN');
  });

  it('upsertDirectedSubBeats preserves opening Beat 1 state and registers kinetic sub-beat zone/posture shifts', () => {
    const zones = [
      { id: 'supper_table_zone', furniture: 'dining table', posture: 'seated' },
      { id: 'credenza_phone_zone', furniture: 'credenza phone', posture: 'standing' },
      { id: 'foyer_door_zone', furniture: 'suite foyer door', posture: 'standing' },
    ];
    const beats: any[] = [
      {
        beat_id: 'ep01_ch01_beat_1',
        characters: ['HANNAH', 'SIMONE'],
        blocking: [
          { character: 'HANNAH', start_zone: 'supper_table_zone', posture: 'seated' },
          { character: 'SIMONE', start_zone: 'foyer_door_zone', posture: 'standing' },
        ],
      },
    ];
    const sm = new ContinuityStateMachine(beats, zones as any, []);

    sm.upsertDirectedSubBeats(
      'ep01_ch01_beat_1',
      [
        {
          beat_id: 'ep01_ch01_beat_1',
          actors: [
            { id: 'HANNAH', zone: 'supper_table_zone', posture: 'seated_at_table' },
            { id: 'SIMONE', zone: 'foyer_door_zone', posture: 'standing' },
          ],
        },
        {
          beat_id: 'ep01_ch01_beat_1_sub2',
          actors: [
            { id: 'HANNAH', zone: 'supper_table_zone', posture: 'seated_at_table' },
            { id: 'SIMONE', zone: 'credenza_phone_zone', posture: 'standing' },
          ],
        },
        {
          beat_id: 'ep01_ch01_beat_1_sub3',
          actors: [
            { id: 'HANNAH', zone: 'credenza_phone_zone', posture: 'standing' },
            { id: 'SIMONE', zone: 'invented_invalid_zone', posture: 'standing' },
          ],
        },
      ],
      new Set(['supper_table_zone', 'credenza_phone_zone', 'foyer_door_zone']),
    );

    expect(sm.getAllStates().map(s => s.beat_id)).toEqual([
      'ep01_ch01_beat_1',
      'ep01_ch01_beat_1_sub2',
      'ep01_ch01_beat_1_sub3',
    ]);
    expect(sm.getActorZone('SIMONE', 'ep01_ch01_beat_1_sub2')).toBe('credenza_phone_zone');
    expect(sm.didBlockingChange('ep01_ch01_beat_1_sub2')).toBe(true);
    // Invalid zone falls back safely to previous validated zone
    expect(sm.getActorZone('SIMONE', 'ep01_ch01_beat_1_sub3')).toBe('credenza_phone_zone');
    expect(sm.getState('ep01_ch01_beat_1_sub3')?.actors.get('HANNAH')?.posture).toBe('standing');
    expect(sm.getState('ep01_ch01_beat_1_sub2')?.axis_of_action).toEqual({
      actor_a: 'HANNAH',
      actor_b: 'SIMONE',
      a_side: 'south',
    });
  });

  it('tracks explicit blocking pose_id, carries over silently, and resets on explicit pose-less blocking', () => {
    const zones = [
      { id: 'desk_zone', posture: 'seated', furniture: 'desk' },
      { id: 'door_zone', posture: 'standing', furniture: 'door' },
    ];
    const beats: any[] = [
      {
        beat_id: 'b1',
        characters: ['ALICE', 'BOB'],
        blocking: [
          { character: 'ALICE', start_zone: 'desk_zone', posture: 'seated', pose: 'sitting_typing_at_desk' },
          { character: 'BOB', start_zone: 'door_zone', posture: 'standing', pose: 'standing_arms_crossed' },
        ],
      },
      {
        beat_id: 'b2',
        characters: ['ALICE', 'BOB'],
        blocking: [
          // Explicit blocking line without pose: clears ALICE's stale pose
          { character: 'ALICE', start_zone: 'desk_zone', posture: 'seated' },
        ],
      },
    ];
    const sm = new ContinuityStateMachine(beats, zones as any, []);
    expect(sm.getActorPoseId('ALICE', 'b1')).toBe('sitting_typing_at_desk');
    expect(sm.getActorPoseId('BOB', 'b1')).toBe('standing_arms_crossed');
    expect(sm.getActorPoseId('ALICE', 'b2')).toBeUndefined();
    // BOB has no blocking line in b2 -> silently carries pose_id forward
    expect(sm.getActorPoseId('BOB', 'b2')).toBe('standing_arms_crossed');
  });
});
