import { describe, it, expect, beforeEach } from 'vitest';
import { resolveEyelines, ShotEyelineInput } from '../src/pipeline/eyeline-resolver';
import { ContinuityStateMachine } from '../src/pipeline/continuity-state';
import type { MetaBeat, MetaZone, MetaProp } from '../scripts/generator/compile';

describe('EyelineResolver', () => {
  let stateMachine: ContinuityStateMachine;

  beforeEach(() => {
    const mockZones: MetaZone[] = [
      { id: 'zone_desk_left', label: 'Left Desk Zone', facing: 'east' },
      { id: 'zone_desk_right', label: 'Right Desk Zone', facing: 'west' },
      { id: 'zone_door', label: 'Door Zone', facing: 'north' },
    ];

    const mockBeats: MetaBeat[] = [
      {
        beat_id: 'beat_01',
        axis_of_action: {
          actor_a: 'SARAH',
          actor_b: 'LEO',
          a_side: 'south',
        },
        blocking: [
          { character: 'SARAH', start_zone: 'zone_desk_left', posture: 'standing' },
          { character: 'LEO', start_zone: 'zone_desk_right', posture: 'seated' },
          { character: 'GUARD', start_zone: 'zone_door', posture: 'standing' },
        ],
      },
    ];

    const mockProps: MetaProp[] = [];

    stateMachine = new ContinuityStateMachine(mockBeats, mockZones, mockProps);
  });

  describe('Standard Axis Dialogue Singles', () => {
    it('should assign frame_right to actor_a when camera is on declared a_side', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_1', beat: 'beat_01', subject: 'SARAH', shot_type: 'CU' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBe('frame_right');
    });

    it('should assign frame_left to actor_b when camera is on declared a_side', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_2', beat: 'beat_01', subject: 'LEO', shot_type: 'MCU' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBe('frame_left');
    });

    it('should fallback to dialogue speaker when subject is not explicitly on axis', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_3', beat: 'beat_01', shot_type: 'MS', dialogue: { speaker_id: 'SARAH' } },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBe('frame_right');
    });
  });

  describe('Over-The-Shoulder (OTS) Framing', () => {
    it('should assign frame_right when OTS frames Actor A', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_ots_1', beat: 'beat_01', shot_type: 'OTS', subject: 'SARAH' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBe('frame_right');
    });

    it('should assign frame_left when OTS frames Actor B', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_ots_2', beat: 'beat_01', shot_type: 'OTS', subject: 'LEO' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBe('frame_left');
    });

    it('should resolve OTS_A as camera over A pointing at B (framing Leo, looking frame_left)', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_ots_a', beat: 'beat_01', shot_type: 'OTS_A' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBe('frame_left');
    });

    it('should resolve OTS_B as camera over B pointing at A (framing Sarah, looking frame_right)', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_ots_b', beat: 'beat_01', shot_type: 'OTS_B' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBe('frame_right');
    });

    it('should resolve a_over_b in shot_id to frame_left', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_CAM_ots_a_over_b', beat: 'beat_01', shot_type: 'OTS' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBe('frame_left');
    });

    it('should resolve b_over_a in shot_id to frame_right', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_CAM_ots_b_over_a', beat: 'beat_01', shot_type: 'OTS' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBe('frame_right');
    });

    it('should resolve shot_ots_SARAH_injected to frame_right', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_ots_SARAH_beat_01_injected', beat: 'beat_01', shot_type: 'OTS' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBe('frame_right');
    });

    it('should resolve shot_ots_LEO_injected to frame_left', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_ots_LEO_beat_01_injected', beat: 'beat_01', shot_type: 'OTS' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBe('frame_left');
    });
  });

  describe('Non-Eyeline and Off-Axis Shots', () => {
    it('should omit look_direction for WS, EWS, INSERT, POV shots', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 's_ws', beat: 'beat_01', shot_type: 'WS', subject: 'SARAH' },
        { shot_id: 's_ews', beat: 'beat_01', shot_type: 'EWS', subject: 'SARAH' },
        { shot_id: 's_ins', beat: 'beat_01', shot_type: 'INSERT', subject: 'DOCUMENTS' },
        { shot_id: 's_pov', beat: 'beat_01', shot_type: 'POV', subject: 'LEO' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      expect(results[0].look_direction).toBeUndefined();
      expect(results[1].look_direction).toBeUndefined();
      expect(results[2].look_direction).toBeUndefined();
      expect(results[3].look_direction).toBeUndefined();
    });

    it('should derive look_direction from facing direction for off-axis actors', () => {
      const shots: ShotEyelineInput[] = [
        { shot_id: 'shot_guard', beat: 'beat_01', subject: 'GUARD', shot_type: 'CU' },
      ];
      const results = resolveEyelines(shots, stateMachine);
      // Guard facing north, camera side south -> away from camera
      expect(results[0].look_direction).toBe('away_from_camera');
    });

    it('should invert look_direction when actor_a is in an east/right zone (archway_zone) and actor_b is in a center/west zone (head_seat_zone or sideboard_zone)', () => {
      const diningZones: MetaZone[] = [
        { id: 'head_seat_zone', posture: 'seated', furniture: 'head seat', facing: 'south' },
        { id: 'sideboard_zone', posture: 'standing', furniture: 'sideboard', facing: 'west' },
        { id: 'archway_zone', posture: 'standing', furniture: 'archway', facing: 'west' },
      ];
      const diningBeats: MetaBeat[] = [
        {
          beat_id: 'vintage_alibi',
          line: 1,
          directives: {},
          action_blocks: [],
          dialogue: [],
          characters: ['MILLER', 'JULIAN'],
          props: [],
          zones: ['head_seat_zone', 'archway_zone'],
          axis_of_action: { actor_a: 'MILLER', actor_b: 'JULIAN', side_for_coverage: 'south' },
          blocking: [
            { character: 'JULIAN', start_zone: 'head_seat_zone', posture: 'seated' },
            { character: 'MILLER', start_zone: 'archway_zone', posture: 'standing' },
          ],
        },
        {
          beat_id: 'lock_in_transit',
          line: 10,
          directives: {},
          action_blocks: [],
          dialogue: [],
          characters: ['MILLER', 'JULIAN'],
          props: [],
          zones: ['head_seat_zone', 'sideboard_zone'],
          axis_of_action: { actor_a: 'MILLER', actor_b: 'JULIAN', side_for_coverage: 'south' },
          blocking: [
            { character: 'JULIAN', start_zone: 'head_seat_zone', posture: 'seated' },
            { character: 'MILLER', start_zone: 'archway_zone', end_zone: 'sideboard_zone', posture: 'standing' },
          ],
        },
      ];
      const sm = new ContinuityStateMachine(diningBeats, diningZones, []);
      const results = resolveEyelines(
        [
          { shot_id: 'shot_005', beat: 'vintage_alibi', subject: 'MILLER', shot_type: 'MS' },
          { shot_id: 'shot_006', beat: 'vintage_alibi', subject: 'JULIAN', shot_type: 'MCU' },
          { shot_id: 'shot_010', beat: 'lock_in_transit', subject: 'JULIAN', shot_type: 'MCU' },
          { shot_id: 'shot_011', beat: 'lock_in_transit', subject: 'MILLER', shot_type: 'CU' },
        ],
        sm,
      );
      // In vintage_alibi: MILLER at east archway (screen right) looks left; JULIAN at table (screen left) looks right
      expect(results[0].look_direction).toBe('frame_left');
      expect(results[1].look_direction).toBe('frame_right');
      // In lock_in_transit: MILLER at west sideboard (screen left) looks right; JULIAN at table (screen right) looks left
      expect(results[2].look_direction).toBe('frame_left');
      expect(results[3].look_direction).toBe('frame_right');
    });

    it('should resolve opposing eyelines using fallback axis when axis_of_action is omitted', () => {
      const zones: MetaZone[] = [
        { id: 'supper_table_zone', posture: 'seated', furniture: 'table', facing: 'east' },
        { id: 'credenza_phone_zone', posture: 'standing', furniture: 'credenza', facing: 'west' },
      ];
      const beats: MetaBeat[] = [
        {
          beat_id: 'no_axis_beat',
          line: 1,
          directives: {},
          action_blocks: [],
          dialogue: [],
          characters: ['HANNAH', 'BENNETT'],
          props: [],
          zones: ['supper_table_zone', 'credenza_phone_zone'],
          blocking: [
            { character: 'HANNAH', start_zone: 'supper_table_zone', posture: 'seated' },
            { character: 'BENNETT', start_zone: 'credenza_phone_zone', posture: 'standing' },
          ],
        },
      ];
      const sm = new ContinuityStateMachine(beats, zones, []);
      const results = resolveEyelines(
        [
          { shot_id: 's1', beat: 'no_axis_beat', subject: 'HANNAH', shot_type: 'MCU' },
          { shot_id: 's2', beat: 'no_axis_beat', subject: 'BENNETT', shot_type: 'CU' },
        ],
        sm,
      );
      expect(results[0].look_direction).toBe('frame_right');
      expect(results[1].look_direction).toBe('frame_left');
    });
  });
});
