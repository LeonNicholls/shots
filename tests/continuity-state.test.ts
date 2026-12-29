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

describe('ContinuityStateMachine cross-set zone scoping in validateShotBlocking', () => {
  it('isolates zones across sets using beatSetMap alone (without setZonesMap)', () => {
    const zones = [
      { id: 'board_head_zone', posture: 'seated', furniture: 'head desk with brass receipt stamp, ledger drawer' },
      { id: 'behind_bar_zone', posture: 'standing', furniture: 'service area behind the bar with a scanner' },
      { id: 'bar_counter_center_zone', posture: 'standing', furniture: 'long mahogany bar counter' },
      { id: 'intake_counter_zone', posture: 'standing', furniture: 'intake counter with desk phone and blotter' },
      { id: 'office_threshold_zone', posture: 'standing', furniture: 'office threshold with radio console' },
      { id: 'waiting_bench_zone', posture: 'seated', furniture: 'wooden waiting bench' },
    ];
    const beats: any[] = [
      {
        beat_id: 'ch01_b1',
        characters: ['CLAIRE_EATON'],
        blocking: [
          { character: 'CLAIRE_EATON', start_zone: 'board_head_zone', posture: 'seated' },
        ],
      },
      {
        beat_id: 'ch03_b3',
        characters: ['WALTER_ZIMMER', 'HASSAN_CALLAHAN'],
        blocking: [
          { character: 'WALTER_ZIMMER', start_zone: 'behind_bar_zone', posture: 'standing' },
          { character: 'HASSAN_CALLAHAN', start_zone: 'bar_counter_center_zone', posture: 'standing' },
        ],
      },
      {
        beat_id: 'ch05_b2',
        characters: ['HASSAN_CALLAHAN', 'FARAH_SALAZAR'],
        blocking: [
          { character: 'HASSAN_CALLAHAN', start_zone: 'intake_counter_zone', posture: 'standing' },
          { character: 'FARAH_SALAZAR', start_zone: 'office_threshold_zone', posture: 'standing' },
        ],
      },
    ];
    const beatSetMap = new Map<string, string>([
      ['ch01_b1', 'conference_boardroom'],
      ['ch03_b3', 'the_precinct_tap_tavern'],
      ['ch05_b2', 'police_waiting_room'],
    ]);

    const sm = new ContinuityStateMachine(beats, zones as any, [], undefined, beatSetMap);

    // Tavern: "brass" must not match conference_boardroom's board_head_zone
    expect(
      sm.validateShotBlocking(
        'Close-up on Walter Zimmer behind the bar beneath the warm brass sconce.',
        'WALTER_ZIMMER',
        'ch03_b3',
      ),
    ).toEqual([]);

    // Tavern: "console" must not match police_waiting_room's office_threshold_zone
    expect(
      sm.validateShotBlocking(
        'Hassan Callahan at the bar counter as the console crackles.',
        'HASSAN_CALLAHAN',
        'ch03_b3',
      ),
    ).toEqual([]);

    // Waiting room: "behind" must not match the_precinct_tap_tavern's behind_bar_zone
    expect(
      sm.validateShotBlocking(
        'Hassan Callahan stands motionless behind the intake counter.',
        'HASSAN_CALLAHAN',
        'ch05_b2',
      ),
    ).toEqual([]);

    // Waiting room: "receipt" must not match conference_boardroom's board_head_zone
    expect(
      sm.validateShotBlocking(
        'Farah Salazar slides the digital transmission receipt across the blotter.',
        'FARAH_SALAZAR',
        'ch05_b2',
      ),
    ).toEqual([]);
  });

  it('scopes unoccupied declared zones via setZonesMap and reports same-set zone on shared keywords', () => {
    const zones = [
      { id: 'board_head_zone', posture: 'seated', furniture: 'head desk with brass receipt stamp' },
      { id: 'vault_alcove_zone', posture: 'standing', furniture: 'steel vault safe' },
      { id: 'intake_counter_zone', posture: 'standing', furniture: 'intake counter with desk phone and blotter' },
      { id: 'waiting_bench_zone', posture: 'seated', furniture: 'wooden waiting bench' },
    ];
    const beats: any[] = [
      {
        beat_id: 'b_board',
        characters: ['CLAIRE_EATON'],
        blocking: [
          { character: 'CLAIRE_EATON', start_zone: 'board_head_zone', posture: 'seated' },
        ],
      },
      {
        beat_id: 'b_wait',
        characters: ['FARAH_SALAZAR'],
        blocking: [
          { character: 'FARAH_SALAZAR', start_zone: 'waiting_bench_zone', posture: 'seated' },
        ],
      },
    ];
    const beatSetMap = new Map<string, string>([
      ['b_board', 'conference_boardroom'],
      ['b_wait', 'police_waiting_room'],
    ]);
    const setZonesMap = new Map<string, Iterable<string>>([
      ['conference_boardroom', ['board_head_zone', 'vault_alcove_zone']],
      ['police_waiting_room', ['intake_counter_zone', 'waiting_bench_zone']],
    ]);

    const sm = new ContinuityStateMachine(beats, zones as any, [], undefined, beatSetMap, setZonesMap);

    // Unoccupied zone declared only in conference_boardroom must not leak into police_waiting_room
    expect(
      sm.validateShotBlocking(
        'Farah Salazar checks the vault safe status on her phone.',
        'FARAH_SALAZAR',
        'b_wait',
      ),
    ).toEqual([]);

    // Same-set contradiction on shared keyword "desk" must report intake_counter_zone, not board_head_zone
    const violations = sm.validateShotBlocking(
      'Farah Salazar studies the intake desk ledger.',
      'FARAH_SALAZAR',
      'b_wait',
    );
    expect(violations.some(v => v.includes('intake_counter_zone'))).toBe(true);
    expect(violations.some(v => v.includes('board_head_zone'))).toBe(false);
  });

  it('propagates setKey to directed sub-beats created by upsertDirectedSubBeats', () => {
    const zones = [
      { id: 'board_head_zone', posture: 'seated', furniture: 'head desk with brass receipt stamp' },
      { id: 'behind_bar_zone', posture: 'standing', furniture: 'service area behind the bar' },
      { id: 'bar_counter_center_zone', posture: 'standing', furniture: 'long mahogany bar counter' },
    ];
    const beats: any[] = [
      {
        beat_id: 'b_board',
        characters: ['CLAIRE_EATON'],
        blocking: [
          { character: 'CLAIRE_EATON', start_zone: 'board_head_zone', posture: 'seated' },
        ],
      },
      {
        beat_id: 'b_tavern',
        characters: ['WALTER_ZIMMER'],
        blocking: [
          { character: 'WALTER_ZIMMER', start_zone: 'behind_bar_zone', posture: 'standing' },
        ],
      },
    ];
    const beatSetMap = new Map<string, string>([
      ['b_board', 'conference_boardroom'],
      ['b_tavern', 'the_precinct_tap_tavern'],
    ]);

    const sm = new ContinuityStateMachine(beats, zones as any, [], undefined, beatSetMap);
    sm.upsertDirectedSubBeats(
      'b_tavern',
      [
        {
          beat_id: 'b_tavern',
          actors: [{ id: 'WALTER_ZIMMER', zone: 'behind_bar_zone', posture: 'standing' }],
        },
        {
          beat_id: 'b_tavern_sub2',
          actors: [{ id: 'WALTER_ZIMMER', zone: 'bar_counter_center_zone', posture: 'standing' }],
        },
      ],
      new Set(['behind_bar_zone', 'bar_counter_center_zone']),
    );

    expect(
      sm.validateShotBlocking(
        'Walter Zimmer polishes a glass beneath the warm brass sconce holding a receipt.',
        'WALTER_ZIMMER',
        'b_tavern_sub2',
      ),
    ).toEqual([]);
  });

  it('ignores spatial prepositions such as "behind" as zone furniture keywords in single-set fixtures', () => {
    const zones = [
      { id: 'behind_bar_zone', posture: 'standing', furniture: 'service area behind the bar' },
      { id: 'bar_counter_center_zone', posture: 'standing', furniture: 'long mahogany bar counter' },
    ];
    const beats: any[] = [
      {
        beat_id: 'b1',
        characters: ['HASSAN_CALLAHAN'],
        blocking: [
          { character: 'HASSAN_CALLAHAN', start_zone: 'bar_counter_center_zone', posture: 'standing' },
        ],
      },
    ];

    const sm = new ContinuityStateMachine(beats, zones as any, []);
    expect(
      sm.validateShotBlocking(
        'Hassan Callahan stands behind the counter.',
        'HASSAN_CALLAHAN',
        'b1',
      ),
    ).toEqual([]);
  });
});

describe('ContinuityStateMachine scene-boundary actor carry-over', () => {
  it('resets stale actor carry-over when revisiting a set with explicit opening blocking (with and without beatSceneMap)', () => {
    const zones = [
      { id: 'board_head_zone', posture: 'seated', furniture: 'head desk' },
      { id: 'board_east_seat_zone', posture: 'seated', furniture: 'east seat' },
      { id: 'board_west_seat_zone', posture: 'seated', furniture: 'west seat' },
      { id: 'door_zone', posture: 'standing', furniture: 'entry door' },
      { id: 'tavern_door_zone', posture: 'standing', furniture: 'tavern door' },
      { id: 'behind_bar_zone', posture: 'standing', furniture: 'behind bar' },
    ];
    const beats: any[] = [
      {
        beat_id: 'ep01_ch02_beat_4',
        characters: ['CLAIRE_EATON', 'HASSAN_CALLAHAN'],
        blocking: [
          { character: 'CLAIRE_EATON', start_zone: 'board_east_seat_zone', posture: 'seated' },
          { character: 'HASSAN_CALLAHAN', start_zone: 'board_west_seat_zone', posture: 'standing' },
        ],
      },
      {
        beat_id: 'ep01_ch03_beat_1',
        characters: ['HASSAN_CALLAHAN', 'WALTER_ZIMMER'],
        blocking: [
          { character: 'HASSAN_CALLAHAN', start_zone: 'tavern_door_zone', posture: 'standing' },
          { character: 'WALTER_ZIMMER', start_zone: 'behind_bar_zone', posture: 'standing' },
        ],
      },
      {
        beat_id: 'ep01_ch04_beat_1',
        characters: ['CLAIRE_EATON', 'FARAH_SALAZAR'],
        blocking: [
          { character: 'CLAIRE_EATON', start_zone: 'board_head_zone', posture: 'standing' },
          { character: 'FARAH_SALAZAR', start_zone: 'door_zone', posture: 'standing' },
        ],
      },
      {
        beat_id: 'ep01_ch04_beat_2',
        characters: ['CLAIRE_EATON', 'FARAH_SALAZAR'],
        blocking: [
          { character: 'CLAIRE_EATON', start_zone: 'board_head_zone', posture: 'standing' },
          { character: 'FARAH_SALAZAR', start_zone: 'board_west_seat_zone', posture: 'leaning' },
        ],
      },
      {
        beat_id: 'ep01_ch04_beat_3',
        characters: ['CLAIRE_EATON', 'FARAH_SALAZAR', 'HASSAN_CALLAHAN'],
        blocking: [
          { character: 'CLAIRE_EATON', start_zone: 'board_east_seat_zone', posture: 'standing' },
          { character: 'FARAH_SALAZAR', start_zone: 'board_west_seat_zone', posture: 'standing' },
          { character: 'HASSAN_CALLAHAN', start_zone: 'door_zone', posture: 'standing' },
        ],
      },
    ];
    const beatSetMap = new Map<string, string>([
      ['ep01_ch02_beat_4', 'conference_boardroom'],
      ['ep01_ch03_beat_1', 'the_precinct_tap_tavern'],
      ['ep01_ch04_beat_1', 'conference_boardroom'],
      ['ep01_ch04_beat_2', 'conference_boardroom'],
      ['ep01_ch04_beat_3', 'conference_boardroom'],
    ]);
    const beatSceneMap = new Map<string, string>([
      ['ep01_ch02_beat_4', 'scene_02'],
      ['ep01_ch03_beat_1', 'scene_03'],
      ['ep01_ch04_beat_1', 'scene_04'],
      ['ep01_ch04_beat_2', 'scene_04'],
      ['ep01_ch04_beat_3', 'scene_04'],
    ]);

    for (const sm of [
      new ContinuityStateMachine(beats, zones as any, [], undefined, beatSetMap, undefined, beatSceneMap),
      new ContinuityStateMachine(beats, zones as any, [], undefined, beatSetMap),
    ]) {
      const ch4b1 = sm.getState('ep01_ch04_beat_1')!;
      const ch4b2 = sm.getState('ep01_ch04_beat_2')!;
      const ch4b3 = sm.getState('ep01_ch04_beat_3')!;
      expect(ch4b1.actors.has('HASSAN_CALLAHAN')).toBe(false);
      expect(ch4b1.blocking_changed).toBe(false);
      expect(ch4b2.actors.has('HASSAN_CALLAHAN')).toBe(false);
      expect([...ch4b3.actors.keys()].sort()).toEqual(['CLAIRE_EATON', 'FARAH_SALAZAR', 'HASSAN_CALLAHAN']);
      expect(new Set([...ch4b3.actors.values()].map(a => a.zone)).size).toBe(3);
    }
  });

  it('resets stale actor carry-over across consecutive scenes on the same set when beatSceneMap is provided', () => {
    const zones = [
      { id: 'board_head_zone', posture: 'seated', furniture: 'head desk' },
      { id: 'board_east_seat_zone', posture: 'seated', furniture: 'east seat' },
      { id: 'door_zone', posture: 'standing', furniture: 'entry door' },
    ];
    const beats: any[] = [
      {
        beat_id: 's1_b1',
        characters: ['CLAIRE_EATON', 'HASSAN_CALLAHAN'],
        blocking: [
          { character: 'CLAIRE_EATON', start_zone: 'board_head_zone', posture: 'seated' },
          { character: 'HASSAN_CALLAHAN', start_zone: 'board_east_seat_zone', posture: 'seated' },
        ],
      },
      {
        beat_id: 's2_b1',
        characters: ['CLAIRE_EATON', 'FARAH_SALAZAR'],
        blocking: [
          { character: 'CLAIRE_EATON', start_zone: 'board_head_zone', posture: 'seated' },
          { character: 'FARAH_SALAZAR', start_zone: 'door_zone', posture: 'standing' },
        ],
      },
    ];
    const beatSetMap = new Map<string, string>([
      ['s1_b1', 'conference_boardroom'],
      ['s2_b1', 'conference_boardroom'],
    ]);
    const beatSceneMap = new Map<string, string>([
      ['s1_b1', 'scene_01'],
      ['s2_b1', 'scene_02'],
    ]);

    const sm = new ContinuityStateMachine(beats, zones as any, [], undefined, beatSetMap, undefined, beatSceneMap);
    expect(sm.getState('s2_b1')!.actors.has('HASSAN_CALLAHAN')).toBe(false);
    expect([...sm.getState('s2_b1')!.actors.keys()].sort()).toEqual(['CLAIRE_EATON', 'FARAH_SALAZAR']);
  });

  it('preserves actor carry-over for intercut scenes revisiting a set with empty blocking', () => {
    const zones = [
      { id: 'boatshed_chair_zone', posture: 'seated', furniture: 'canvas chair' },
      { id: 'seattle_chair_zone', posture: 'seated', furniture: 'leather chair' },
    ];
    const beats: any[] = [
      {
        beat_id: 'cal_1',
        characters: ['CAL'],
        blocking: [{ character: 'CAL', start_zone: 'boatshed_chair_zone', posture: 'seated' }],
      },
      {
        beat_id: 'nate_1',
        characters: ['NATE'],
        blocking: [{ character: 'NATE', start_zone: 'seattle_chair_zone', posture: 'seated' }],
      },
      {
        beat_id: 'cal_2',
        characters: ['CAL'],
        blocking: [],
      },
    ];
    const beatSetMap = new Map<string, string>([
      ['cal_1', 'maine_boatshed_interview'],
      ['nate_1', 'seattle_law_office_interview'],
      ['cal_2', 'maine_boatshed_interview'],
    ]);
    const beatSceneMap = new Map<string, string>([
      ['cal_1', 'scene_01'],
      ['nate_1', 'scene_02'],
      ['cal_2', 'scene_03'],
    ]);

    const sm = new ContinuityStateMachine(beats, zones as any, [], undefined, beatSetMap, undefined, beatSceneMap);
    expect([...sm.getState('cal_2')!.actors.keys()]).toEqual(['CAL']);
    expect(sm.getActorZone('CAL', 'cal_2')).toBe('boatshed_chair_zone');
  });

  it('allows rising/standing and end_beat zone descriptions on forward beat_transition shots', () => {
    const zones = [
      { id: 'officer_at_desk_zone', posture: 'seated', furniture: 'Precinct desk' },
      { id: 'door_zone', posture: 'standing', furniture: 'Oak doorway' },
    ];
    const beats: any[] = [
      {
        beat_id: 'b1',
        characters: ['HASSAN'],
        blocking: [{ character: 'HASSAN', start_zone: 'officer_at_desk_zone', posture: 'seated' }],
      },
      {
        beat_id: 'b2',
        characters: ['HASSAN'],
        blocking: [{ character: 'HASSAN', start_zone: 'door_zone', posture: 'standing' }],
      },
      {
        beat_id: 'b3',
        characters: ['HASSAN'],
        blocking: [{ character: 'HASSAN', start_zone: 'officer_at_desk_zone', posture: 'seated' }],
      },
    ];
    const sm = new ContinuityStateMachine(beats, zones as any, []);

    // Still flagged when no endBeatId or when endBeatId is also seated
    expect(sm.validateShotBlocking('HASSAN rises to standing near doorway.', 'HASSAN', 'b1').length).toBeGreaterThan(0);
    expect(sm.validateShotBlocking('HASSAN rises to standing.', 'HASSAN', 'b1', 'b3').length).toBeGreaterThan(0);

    // Allowed on forward transition b1 (seated) -> b2 (standing, door_zone)
    expect(sm.validateShotBlocking('HASSAN rises to standing near doorway.', 'HASSAN', 'b1', 'b2')).toEqual([]);
  });
});
