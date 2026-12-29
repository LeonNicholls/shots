import { describe, it, expect, vi } from 'vitest';
import { ShotValidator, ShotValidationError, ShotForValidation } from '../src/pipeline/shot-validator';
import { matchBeatId } from '../src/pipeline/director-shotlist-generator';
import { ContinuityStateMachine } from '../src/pipeline/continuity-state';

describe('ShotValidator & Beat Matching', () => {
  const characterIds = ['LIEUTENANT', 'DR_VALENTINE', 'CHLOE'];
  const propIds = ['CRYSTAL_DECANTER', 'TRENCH_COAT', 'PACKED_LUGGAGE'];
  const knownBeatIds = new Set(['beat_entrance', 'beat_confrontation', 'beat_exit']);

  it('should validate and pass clean shots without error', async () => {
    const validator = new ShotValidator(characterIds, propIds, undefined, undefined, knownBeatIds);
    const sampleShots: ShotForValidation[] = [
      {
        shot_id: 'shot_001',
        beat: 'beat_entrance',
        shot_type: 'WS',
        camera_movement: 'slow_dolly_in',
        visual_details: 'Lieutenant steps into the room.',
        dramatic_intent: 'Establish spatial presence.',
        subject: 'LIEUTENANT',
        dialogue: {
          speaker_id: 'LIEUTENANT',
          text: 'Pardon me, Doctor.',
          emotion: 'humble',
        },
        target_duration_seconds: 3.5,
        director_priority: 'must',
      },
    ];

    const result = await validator.validate(sampleShots);
    expect(result.hasErrors).toBe(false);
    expect(result.shots.length).toBe(1);
    expect(result.shots[0].subject).toBe('LIEUTENANT');
  });

  it('should flag unresolvable subject IDs as error severity and NOT remove the shot', async () => {
    const validator = new ShotValidator(characterIds, propIds, undefined, undefined, knownBeatIds);
    const sampleShots: ShotForValidation[] = [
      {
        shot_id: 'shot_insert_001',
        beat: 'beat_entrance',
        shot_type: 'INSERT',
        camera_movement: 'static',
        visual_details: 'Extreme macro close-up of a golden locket.',
        dramatic_intent: 'Planted clue.',
        subject: 'UNKNOWN_GOLDEN_LOCKET',
        target_duration_seconds: 2.0,
        director_priority: 'should',
      },
    ];

    const result = await validator.validate(sampleShots);
    expect(result.hasErrors).toBe(true);
    // Crucial check: shot must NOT be silently removed
    expect(result.shots.length).toBe(1);
    expect(result.shots[0].shot_id).toBe('shot_insert_001');
    const errorIssue = result.issues.find(i => i.severity === 'error' && i.field === 'subject');
    expect(errorIssue).toBeDefined();
    expect(errorIssue?.message).toContain('UNKNOWN_GOLDEN_LOCKET');
  });

  it('should resolve prop and character aliases via fuzzy matching', async () => {
    const validator = new ShotValidator(characterIds, propIds, undefined, undefined, knownBeatIds);
    const sampleShots: ShotForValidation[] = [
      {
        shot_id: 'shot_002',
        beat: 'beat_entrance',
        shot_type: 'CU',
        camera_movement: 'static',
        visual_details: 'The crystal decanter on the table.',
        subject: 'DECANTER',
        target_duration_seconds: 2.5,
      },
    ];

    const result = await validator.validate(sampleShots);
    expect(result.shots[0].subject).toBe('CRYSTAL_DECANTER');
    const fixedIssue = result.issues.find(i => i.severity === 'fixed' && i.field === 'subject');
    expect(fixedIssue).toBeDefined();
    expect(fixedIssue?.message).toContain('CRYSTAL_DECANTER');
  });

  it('should normalize fuzzy camera movements and shot types', async () => {
    const validator = new ShotValidator(characterIds, propIds, undefined, undefined, knownBeatIds);
    const sampleShots: ShotForValidation[] = [
      {
        shot_id: 'shot_003',
        beat: 'beat_entrance',
        shot_type: 'close-up',
        camera_movement: 'slow push in',
        visual_details: 'Lieutenant looks down.',
        subject: 'LIEUTENANT',
        target_duration_seconds: 3.0,
      },
    ];

    const result = await validator.validate(sampleShots);
    expect(result.shots[0].shot_type).toBe('CU');
    expect(result.shots[0].camera_movement).toBe('slow_push_in');
  });

  it('should match beat IDs semantically using matchBeatId', () => {
    const validBeats = ['part1_entrance', 'part2_orbit', 'part3_reveal'];
    const nssBeats = [
      { beat_id: 'part1_entrance', action_blocks: ['Lieutenant enters the loft through the front door'] },
      { beat_id: 'part2_orbit', action_blocks: ['Lieutenant circles around the table'] },
      { beat_id: 'part3_reveal', action_blocks: ['Valentine reveals the hidden photograph'] },
    ];

    // Exact match
    expect(matchBeatId('part1_entrance', validBeats, nssBeats)).toBe('part1_entrance');

    // Case and punctuation normalized
    expect(matchBeatId('PART1_ENTRANCE', validBeats, nssBeats)).toBe('part1_entrance');
    expect(matchBeatId('part1-entrance', validBeats, nssBeats)).toBe('part1_entrance');
    expect(matchBeatId('part1 entrance', validBeats, nssBeats)).toBe('part1_entrance');

    // Substring match
    expect(matchBeatId('entrance', validBeats, nssBeats)).toBe('part1_entrance');
    expect(matchBeatId('reveal', validBeats, nssBeats)).toBe('part3_reveal');

    // Token overlap against description
    expect(matchBeatId('enters_front_door', validBeats, nssBeats)).toBe('part1_entrance');

    // Unmatched
    expect(matchBeatId('totally_unrelated_xyz', validBeats, nssBeats)).toBeUndefined();
  });

  it('should normalize snake_case shot types and generic camera movements', async () => {
    const validator = new ShotValidator(characterIds, propIds, undefined, undefined, knownBeatIds);
    const sampleShots: ShotForValidation[] = [
      {
        shot_id: 'shot_101',
        beat: 'beat_entrance',
        shot_type: 'medium_shot',
        camera_movement: 'pan',
        visual_details: 'Lieutenant looks down.',
        target_duration_seconds: 3.0,
      },
      {
        shot_id: 'shot_102',
        beat: 'beat_entrance',
        shot_type: 'OVER-THE-SHOULDER (OTS)',
        camera_movement: 'slow_pull_back',
        visual_details: 'Over Valentine shoulder toward Lieutenant.',
        target_duration_seconds: 3.0,
      },
      {
        shot_id: 'shot_103',
        beat: 'beat_entrance',
        shot_type: 'extreme_wide_shot',
        camera_movement: 'truck_in',
        visual_details: 'Wide view of the entire room.',
        target_duration_seconds: 3.0,
      },
      {
        shot_id: 'shot_104',
        beat: 'beat_entrance',
        shot_type: 'close_up',
        camera_movement: 'dolly_right',
        visual_details: 'Close up on eyes.',
        target_duration_seconds: 3.0,
      },
      {
        shot_id: 'shot_105',
        beat: 'beat_entrance',
        shot_type: 'MS',
        camera_movement: 'slow push',
        visual_details: 'Miller looks intently.',
        target_duration_seconds: 3.0,
      },
    ];

    const result = await validator.validate(sampleShots);
    expect(result.shots[0].shot_type).toBe('MS');
    expect(result.shots[0].camera_movement).toBe('pan_right');

    expect(result.shots[1].shot_type).toBe('OTS');
    expect(result.shots[1].camera_movement).toBe('dolly_back');

    expect(result.shots[2].shot_type).toBe('EWS');
    expect(result.shots[2].camera_movement).toBe('dolly_in');

    expect(result.shots[3].shot_type).toBe('CU');
    expect(result.shots[3].camera_movement).toBe('tracking_right');

    expect(result.shots[4].camera_movement).toBe('slow_push_in');
  });

  it('should not flag false-positive blocking contradictions on sibling furniture zones or relational gaze', () => {
    const beats = [
      {
        beat_id: 'beat_1',
        blocking: [
          { character_id: 'MILLER', zone: 'visitor_chair_w_zone', posture: 'seated' },
          { character_id: 'VANCE', zone: 'exec_at_desk_zone', posture: 'seated' },
        ],
      },
    ];
    const zones = [
      { id: 'visitor_chair_w_zone', furniture: 'plush leather visitor armchair west' },
      { id: 'visitor_chair_e_zone', furniture: 'plush leather visitor armchair east' },
      { id: 'exec_at_desk_zone', furniture: 'rosewood executive desk and leather chair' },
      { id: 'window_zone', furniture: 'floor-to-ceiling glass window' },
    ];
    const stateMachine = new ContinuityStateMachine(beats as any, zones as any, []);

    // 1. Miller at visitor_chair_w_zone described as sitting in "visitor chair" should not trigger violation
    const v1 = stateMachine.validateShotBlocking(
      'Miller leans back in the visitor chair.',
      'MILLER',
      'beat_1',
    );
    expect(v1).toHaveLength(0);

    // 2. Vance looking at Miller in the visitor chair should not flag Vance
    const v2 = stateMachine.validateShotBlocking(
      'Vance leans back while watching Miller seated in the visitor chair.',
      'VANCE',
      'beat_1',
    );
    expect(v2).toHaveLength(0);

    // 3. Miller looking toward the desk should not flag Miller
    const v3 = stateMachine.validateShotBlocking(
      'Miller glances across toward the desk.',
      'MILLER',
      'beat_1',
    );
    expect(v3).toHaveLength(0);
  });

  it('should handle multi-character heuristics accurately for MS, 2S, tight CUs, and props', async () => {
    const validator = new ShotValidator(['MILLER', 'VANCE'], ['STEEL_BADGE']);

    const shots: ShotForValidation[] = [
      // 1. MS on primary subject looking at secondary actor should not trigger warning
      {
        shot_id: 'shot_ms_clean',
        beat: 'beat_1',
        shot_type: 'MS',
        subject: 'MILLER',
        visual_details: 'Miller standing rigid at the desk looking down at Vance whose hands rest on the table.',
        target_duration_seconds: 4.0,
      },
      // 2. MS with compound subject should auto-promote to 2S
      {
        shot_id: 'shot_ms_compound',
        beat: 'beat_1',
        shot_type: 'MS',
        subject: 'MILLER+VANCE',
        visual_details: 'Miller and Vance facing each other across the desk.',
        target_duration_seconds: 4.0,
      },
      // 3. Tight CU with 2 characters performing active actions should emit warning
      {
        shot_id: 'shot_cu_warning',
        beat: 'beat_1',
        shot_type: 'CU',
        subject: 'MILLER',
        visual_details: 'Miller smirks while Vance frantically types on his laptop.',
        target_duration_seconds: 3.0,
      },
      // 4. Tight CU with a character and a prop should NOT count prop as a character
      {
        shot_id: 'shot_cu_prop',
        beat: 'beat_1',
        shot_type: 'CU',
        subject: 'MILLER',
        visual_details: 'Miller peers down as the steel_badge glistens with cold condensation.',
        target_duration_seconds: 3.0,
      },
    ];

    const result = await validator.validate(shots);

    // shot 1: MS preserved, no warning
    expect(result.shots[0].shot_type).toBe('MS');
    const shot1Warnings = result.issues.filter(i => i.shot_id === 'shot_ms_clean' && i.severity === 'warning');
    expect(shot1Warnings).toHaveLength(0);

    // shot 2: auto-promoted to 2S
    expect(result.shots[1].shot_type).toBe('2S');
    const shot2Fix = result.issues.find(i => i.shot_id === 'shot_ms_compound' && i.severity === 'fixed' && i.field === 'shot_type');
    expect(shot2Fix).toBeDefined();

    // shot 3: CU warned
    const shot3Warning = result.issues.find(i => i.shot_id === 'shot_cu_warning' && i.severity === 'warning');
    expect(shot3Warning).toBeDefined();

    // shot 4: CU with prop has NO multi-character warning
    const shot4Warnings = result.issues.filter(i => i.shot_id === 'shot_cu_prop' && i.severity === 'warning');
    expect(shot4Warnings).toHaveLength(0);
  });

  it('should auto-correct subject on tight shots when visual_details unambiguously frames another character', async () => {
    const validator = new ShotValidator(['MILLER', 'VANCE'], ['GLASS_TABLET', 'STEEL_BADGE']);

    const shots: ShotForValidation[] = [
      {
        shot_id: 'shot_ecu_reaction',
        beat: 'beat_1',
        shot_type: 'ECU',
        subject: 'MILLER', // speaker is Miller, but visual details frame Vance's hands
        dialogue: { speaker_id: 'MILLER', text: 'Dew point never lies.' },
        visual_details: "Extreme close up of Vance's hands trembling violently as the glass tablet slips from his fingers.",
        target_duration_seconds: 5.0,
      },
    ];

    const result = await validator.validate(shots);
    expect(result.shots[0].subject).toBe('VANCE');
    expect(result.shots[0].dialogue?.speaker_id).toBe('MILLER');
    const autoFix = result.issues.find(i => i.shot_id === 'shot_ecu_reaction' && i.severity === 'fixed' && i.field === 'subject');
    expect(autoFix).toBeDefined();
    const warnings = result.issues.filter(i => i.severity === 'warning');
    expect(warnings).toHaveLength(0);
  });

  it('should auto-fix OTS, normalize drift, filter foreground characters, and respect reaction lookback', async () => {
    const validator = new ShotValidator(['MILLER', 'VANCE'], ['INFRARED_THERMOMETER']);

    const shots: ShotForValidation[] = [
      // 0. Miller dialogue shot
      {
        shot_id: 'shot_029',
        beat: 'false_departure',
        shot_type: 'WS',
        subject: 'MILLER',
        dialogue: { speaker_id: 'MILLER', text: 'I will sign off on the telemetry.' },
        visual_details: 'Miller sighs standing near the door.',
        target_duration_seconds: 5.0,
      },
      // 1-5: Intervening shots (inserts, opp dialogue, wide shots)
      { shot_id: 'shot_030', beat: 'false_departure', shot_type: 'INSERT', subject: 'CERAMIC_MUG', visual_details: 'Ceramic mug.', target_duration_seconds: 2.0 },
      { shot_id: 'shot_031', beat: 'false_departure', shot_type: 'INSERT', subject: 'PEN', visual_details: 'Pen.', target_duration_seconds: 2.0 },
      { shot_id: 'shot_032', beat: 'false_departure', shot_type: 'CU', subject: 'VANCE', dialogue: { speaker_id: 'VANCE', text: 'Appreciated.' }, visual_details: 'Vance speaks.', target_duration_seconds: 3.0 },
      { shot_id: 'shot_033', beat: 'false_departure', shot_type: 'MCU', subject: 'MILLER', visual_details: 'Miller reacts.', target_duration_seconds: 2.0 },
      { shot_id: 'shot_034', beat: 'columbo_turn', shot_type: 'MWS', subject: 'room.center', visual_details: 'Re-establishing wide.', target_duration_seconds: 4.0 },
      // 6. Reaction shot 6 shots after Miller dialogue (shot_029)
      {
        shot_id: 'shot_035',
        beat: 'columbo_turn',
        shot_type: 'CU',
        subject: 'VANCE',
        visual_details: "Reaction close-up of VANCE processing MILLER's words.",
        target_duration_seconds: 3.0,
      },
      // 7. Shot with slow_drift camera movement and abstract possessive reference
      {
        shot_id: 'shot_015',
        beat: 'inspect_badge',
        shot_type: 'CU',
        camera_movement: 'slow_drift',
        subject: 'MILLER',
        visual_details: "Tight close-up of Miller. His tired eyes narrow as he registers Vance's admission.",
        target_duration_seconds: 4.0,
      },
      // 8. Shot with gaze destination
      {
        shot_id: 'shot_045',
        beat: 'laser_scan',
        shot_type: 'CU',
        subject: 'VANCE',
        visual_details: "High-angle close-up on Vance as his eyes dart from the laser beam up to Miller's face.",
        target_duration_seconds: 3.5,
      },
      // 9. OTS shot described as MCU -> auto-fix to OTS
      {
        shot_id: 'shot_047',
        beat: 'resolution',
        shot_type: 'MCU',
        subject: 'VANCE',
        visual_details: 'Over-the-shoulder medium shot from behind Miller looking down on Vance.',
        target_duration_seconds: 3.0,
      },
      // 10. Foreground profile with soft background blur
      {
        shot_id: 'shot_050',
        beat: 'resolution',
        shot_type: 'MCU',
        subject: 'MILLER',
        visual_details: 'Medium close-up profile of Miller capping his pen as security officers flank Vance in the soft background blur.',
        target_duration_seconds: 4.0,
      },
      // 11. Shot with track in movement -> auto-fix to dolly_in
      {
        shot_id: 'shot_022',
        beat: 'resolution',
        shot_type: 'CU',
        camera_movement: 'track in',
        subject: 'MILLER',
        visual_details: 'Miller looks forward.',
        target_duration_seconds: 3.0,
      },
      // 12. Shot with medium_full -> auto-fix to MWS
      {
        shot_id: 'shot_003',
        beat: 'disarming_entry',
        shot_type: 'medium_full',
        subject: 'MILLER',
        visual_details: 'Miller stands at full height.',
        target_duration_seconds: 3.0,
      },
      // 13. Shot with wide_establishing -> auto-fix to WS
      {
        shot_id: 'shot_001_est',
        beat: 'beat_1',
        shot_type: 'wide_establishing',
        subject: 'room.center',
        visual_details: 'Wide establishing view of the office.',
        target_duration_seconds: 4.0,
      },
      // 14. Shot with deep_two_shot -> auto-fix to 2S
      {
        shot_id: 'shot_002_deep2s',
        beat: 'beat_1',
        shot_type: 'deep_two_shot',
        subject: 'MILLER+VANCE',
        visual_details: 'Deep two shot of Miller and Vance across the room.',
        target_duration_seconds: 4.0,
      },
      // 15. Shot with dolly_down -> auto-fix to crane_down
      {
        shot_id: 'shot_023_dollydown',
        beat: 'inspect_badge',
        shot_type: 'CU',
        camera_movement: 'dolly_down',
        subject: 'MILLER',
        visual_details: 'Miller looks down.',
        target_duration_seconds: 3.0,
      },
      // 16. Shot with pan_follow -> auto-fix to tracking_pan
      {
        shot_id: 'shot_030_panfollow',
        beat: 'orbit_room',
        shot_type: 'MCU',
        camera_movement: 'pan_follow',
        subject: 'MILLER',
        visual_details: 'Miller walks across.',
        target_duration_seconds: 3.0,
      },
      // 17. Shot with "fixed unblinkingly on Vance" gaze target -> no multi-character warning
      {
        shot_id: 'shot_046_gaze',
        beat: 'laser_scan',
        shot_type: 'MCU',
        subject: 'MILLER',
        visual_details: 'Medium close-up of Miller holding the scanner, his eyes fixed unblinkingly on Vance as he delivers the forensic deduction.',
        target_duration_seconds: 4.0,
      },
      // 18. Compound descriptive shot types (deep_focus_two_shot, wide_master)
      {
        shot_id: 'shot_018_deep',
        beat: 'inspect_badge',
        shot_type: 'deep_focus_two_shot',
        subject: 'MILLER+VANCE',
        visual_details: 'Deep focus two shot.',
        target_duration_seconds: 4.0,
      },
      {
        shot_id: 'shot_019_master',
        beat: 'inspect_badge',
        shot_type: 'wide_master',
        subject: 'room.center',
        visual_details: 'Wide master shot.',
        target_duration_seconds: 4.0,
      },
      // 19. slight_zoom_in camera movement -> auto-fix to slow_push_in
      {
        shot_id: 'shot_031_zoom',
        beat: 'orbit_room',
        shot_type: 'CU',
        camera_movement: 'slight_zoom_in',
        subject: 'MILLER',
        visual_details: 'Miller looks closely.',
        target_duration_seconds: 3.0,
      },
      // 20. Gesture before another character ("squarely before Vance") -> no multi-character warning
      {
        shot_id: 'shot_039_before',
        beat: 'laser_scan',
        shot_type: 'MCU',
        subject: 'MILLER',
        visual_details: 'Low-angle medium close-up of Miller. His posture is commanding as he holds the lit scanner screen squarely before Vance.',
        target_duration_seconds: 4.0,
      },
      // 21. Mutual gaze ("locks eyes with Vance") -> no multi-character warning
      {
        shot_id: 'shot_027_eyes',
        beat: 'shift_badge',
        shot_type: 'MCU',
        subject: 'MILLER',
        visual_details: 'Low-angle medium close-up of Miller standing planted beside the desk. His piercing stillness holds as he locks eyes with Vance.',
        target_duration_seconds: 4.0,
      },
      // 22. Bare "tilt" camera movement -> auto-fix to "tilt_up"
      {
        shot_id: 'shot_019_tilt',
        beat: 'shift_badge',
        shot_type: 'MS',
        camera_movement: 'tilt',
        subject: 'MILLER',
        visual_details: 'Miller stands at desk.',
        target_duration_seconds: 3.0,
      },
      // 23. Interpersonal dismiss ("as he dismisses Miller") in MCU -> no multi-character warning
      {
        shot_id: 'shot_030_dismiss',
        beat: 'false_departure',
        shot_type: 'MCU',
        subject: 'VANCE',
        visual_details: 'Medium close-up of Vance bringing the charcoal mug to his lips, smirking in condescending triumph as he dismisses Miller with a flick of his fingers.',
        target_duration_seconds: 5.0,
      },
      // 24. Gaze destination between object and character ("as his gaze darts between the steel badge and Miller")
      {
        shot_id: 'shot_045_darts',
        beat: 'laser_scan',
        shot_type: 'CU',
        subject: 'VANCE',
        visual_details: 'Close-up reaction on Vance. His rigid composure shatters into rapid micro-blinks and a visible throat swallow. Perspiration gleams along his temple under the cold office downlights as his gaze darts between the steel badge and Miller.',
        target_duration_seconds: 3.5,
      },
      // 25. "Over Miller's standing shoulder, Vance clears his throat..." -> no posture contradiction warning on Vance
      {
        shot_id: 'shot_039_shoulder',
        beat: 'columbo_turn',
        shot_type: 'OTS',
        subject: 'VANCE',
        visual_details: "Over Miller's standing shoulder, Vance clears his throat dryly and sets the ceramic mug onto the leather desk blotter with a hollow ceramic clatter.",
        target_duration_seconds: 3.5,
      },
      // 26. "piercing Vance with deadpan, unwavering eye contact while pointing downward" -> no multi-character warning on MCU
      {
        shot_id: 'shot_041_pierce',
        beat: 'columbo_turn',
        shot_type: 'MCU',
        subject: 'MILLER',
        visual_details: 'Miller leans slightly forward across the desk plane, piercing Vance with deadpan, unwavering eye contact while pointing downward toward the steel badge.',
        target_duration_seconds: 4.0,
      },
    ];

    const result = await validator.validate(shots);

    // 1. shot_035 should NOT have orphan reaction warning
    const orphanWarnings = result.issues.filter(i => i.shot_id === 'shot_035' && i.severity === 'warning');
    expect(orphanWarnings).toHaveLength(0);

    // 2. shot_015 camera_movement auto-fixed to slow_dolly_in and NO multi-character warning
    expect(result.shots[7].camera_movement).toBe('slow_dolly_in');
    const shot015Warnings = result.issues.filter(i => i.shot_id === 'shot_015' && i.severity === 'warning');
    expect(shot015Warnings).toHaveLength(0);

    // 3. shot_045 NO multi-character warning
    const shot045Warnings = result.issues.filter(i => i.shot_id === 'shot_045' && i.severity === 'warning');
    expect(shot045Warnings).toHaveLength(0);

    // 4. shot_047 auto-fixed to OTS
    expect(result.shots[9].shot_type).toBe('OTS');
    const shot047Warnings = result.issues.filter(i => i.shot_id === 'shot_047' && i.severity === 'warning');
    expect(shot047Warnings).toHaveLength(0);

    // 5. shot_050 NO multi-character warning
    const shot050Warnings = result.issues.filter(i => i.shot_id === 'shot_050' && i.severity === 'warning');
    expect(shot050Warnings).toHaveLength(0);

    // 6. shot_022 track in auto-fixed to dolly_in
    expect(result.shots[11].camera_movement).toBe('dolly_in');
    const shot022Warnings = result.issues.filter(i => i.shot_id === 'shot_022' && i.severity === 'warning');
    expect(shot022Warnings).toHaveLength(0);

    // 7. shot_003 medium_full auto-fixed to MWS
    expect(result.shots[12].shot_type).toBe('MWS');
    const shot003Warnings = result.issues.filter(i => i.shot_id === 'shot_003' && i.severity === 'warning');
    expect(shot003Warnings).toHaveLength(0);

    // 8. wide_establishing auto-fixed to WS
    expect(result.shots[13].shot_type).toBe('WS');

    // 9. deep_two_shot auto-fixed to 2S
    expect(result.shots[14].shot_type).toBe('2S');

    // 10. dolly_down auto-fixed to crane_down
    expect(result.shots[15].camera_movement).toBe('crane_down');

    // 11. pan_follow auto-fixed to tracking_pan
    expect(result.shots[16].camera_movement).toBe('tracking_pan');

    // 12. fixed unblinkingly on Vance has NO multi-character warning
    const shot046Warnings = result.issues.filter(i => i.shot_id === 'shot_046_gaze' && i.severity === 'warning');
    expect(shot046Warnings).toHaveLength(0);

    // 13. deep_focus_two_shot auto-fixed to 2S
    const shot018 = result.shots.find(s => s.shot_id === 'shot_018_deep');
    expect(shot018?.shot_type).toBe('2S');
    const shot018Warnings = result.issues.filter(i => i.shot_id === 'shot_018_deep' && i.severity === 'warning');
    expect(shot018Warnings).toHaveLength(0);

    // 14. wide_master auto-fixed to WS
    const shot019 = result.shots.find(s => s.shot_id === 'shot_019_master');
    expect(shot019?.shot_type).toBe('WS');
    const shot019Warnings = result.issues.filter(i => i.shot_id === 'shot_019_master' && i.severity === 'warning');
    expect(shot019Warnings).toHaveLength(0);

    // 15. slight_zoom_in auto-fixed to slow_push_in
    const shot031 = result.shots.find(s => s.shot_id === 'shot_031_zoom');
    expect(shot031?.camera_movement).toBe('slow_push_in');
    const shot031Warnings = result.issues.filter(i => i.shot_id === 'shot_031_zoom' && i.severity === 'warning');
    expect(shot031Warnings).toHaveLength(0);

    // 16. squarely before Vance has NO multi-character warning
    const shot039Warnings = result.issues.filter(i => i.shot_id === 'shot_039_before' && i.severity === 'warning');
    expect(shot039Warnings).toHaveLength(0);

    // 17. locks eyes with Vance has NO multi-character warning
    const shot027Warnings = result.issues.filter(i => i.shot_id === 'shot_027_eyes' && i.severity === 'warning');
    expect(shot027Warnings).toHaveLength(0);

    // 18. bare "tilt" auto-fixed to tilt_up with no warnings
    const shot019Tilt = result.shots.find(s => s.shot_id === 'shot_019_tilt');
    expect(shot019Tilt?.camera_movement).toBe('tilt_up');
    const shot019TiltWarnings = result.issues.filter(i => i.shot_id === 'shot_019_tilt' && i.severity === 'warning');
    expect(shot019TiltWarnings).toHaveLength(0);

    // 19. "as he dismisses Miller" has NO multi-character warning
    const shot030Warnings = result.issues.filter(i => i.shot_id === 'shot_030_dismiss' && i.severity === 'warning');
    expect(shot030Warnings).toHaveLength(0);

    // 20. "as his gaze darts between the steel badge and Miller" has NO multi-character warning
    const shot045DartsWarnings = result.issues.filter(i => i.shot_id === 'shot_045_darts' && i.severity === 'warning');
    expect(shot045DartsWarnings).toHaveLength(0);

    // 21. "Over Miller's standing shoulder, Vance clears throat" has NO posture contradiction warning
    const shot039ShoulderWarnings = result.issues.filter(i => i.shot_id === 'shot_039_shoulder' && i.severity === 'warning');
    expect(shot039ShoulderWarnings).toHaveLength(0);

    // 22. "piercing Vance with eye contact while pointing" has NO multi-character warning
    const shot041PierceWarnings = result.issues.filter(i => i.shot_id === 'shot_041_pierce' && i.severity === 'warning');
    expect(shot041PierceWarnings).toHaveLength(0);
  });

  it('should validate structured blocking invariants and support serialization round-trip', () => {
    const beats = [
      {
        beat_id: 'beat_1',
        blocking: [
          { character: 'MILLER', zone: 'visitor_chair_w_zone', posture: 'seated' },
          { character: 'VANCE', zone: 'exec_at_desk_zone', posture: 'seated' },
        ],
      },
      {
        beat_id: 'beat_2',
        blocking: [
          { character: 'MILLER', zone: 'visitor_chair_w_zone', posture: 'standing' },
          { character: 'VANCE', zone: 'exec_at_desk_zone', posture: 'seated' },
        ],
      },
    ];
    const zones = [
      { id: 'visitor_chair_w_zone', furniture: 'plush leather visitor armchair west' },
      { id: 'exec_at_desk_zone', furniture: 'rosewood executive desk and leather chair' },
    ];
    const props = [
      { id: 'WHISKEY_GLASS', location: 'exec_at_desk_zone' },
    ];
    const stateMachine = new ContinuityStateMachine(beats as any, zones as any, props as any);

    // 1. Valid structured shot matching authoritative world state
    const cleanViolations = stateMachine.validateStructuredShot({
      shot_id: 'shot_clean',
      beat: 'beat_1',
      subject: 'MILLER',
      character_postures: { MILLER: 'seated', VANCE: 'seated' },
    });
    expect(cleanViolations).toHaveLength(0);

    // 2. Contradiction: declared standing when authoritative world state is seated at beat_1
    const postureViolations = stateMachine.validateStructuredShot({
      shot_id: 'shot_bad_posture',
      beat: 'beat_1',
      subject: 'MILLER',
      character_postures: { MILLER: 'standing' },
    });
    expect(postureViolations).toHaveLength(1);
    expect(postureViolations[0]).toContain('Actor MILLER declared posture "standing"');

    // 3. Serialization round-trip
    const serialized = stateMachine.serialize();
    expect(serialized).toHaveLength(2);
    expect(serialized[0].beat_id).toBe('beat_1');
    expect(serialized[0].actors['MILLER'].posture).toBe('seated');
    expect(serialized[1].actors['MILLER'].posture).toBe('standing');

    // 4. Rehydrate from serialized
    const rehydrated = ContinuityStateMachine.fromSerialized(serialized);
    expect(rehydrated.getAllStates()).toHaveLength(2);
    const rehydratedViolations = rehydrated.validateStructuredShot({
      shot_id: 'shot_bad_posture',
      beat: 'beat_1',
      subject: 'MILLER',
      character_postures: { MILLER: 'standing' },
    });
    expect(rehydratedViolations).toHaveLength(1);
    expect(rehydratedViolations[0]).toContain('Actor MILLER declared posture "standing"');
  });

  it('should deduplicate identical dialogue lines across shots, keeping the speaker shot and clearing prop/reaction duplicates', async () => {
    const validator = new ShotValidator(['MILLER', 'JULIAN'], ['BORDEAUX_BOTTLE']);

    const shots: ShotForValidation[] = [
      {
        shot_id: 'shot_016',
        beat: 'lock_in_transit',
        shot_type: 'CU',
        subject: 'BORDEAUX_BOTTLE',
        visual_details: 'Tight close-up of the Bordeaux bottle on the table.',
        dialogue: {
          speaker_id: 'MILLER',
          text: 'Gee, Mr. Vance... did the power go out at ten, or do rich folks always pour wine with a candle?',
        },
        target_duration_seconds: 9.5,
      },
      {
        shot_id: 'shot_017',
        beat: 'lock_in_transit',
        shot_type: 'MCU',
        subject: 'MILLER',
        visual_details: 'Miller gestures toward the candle as he speaks.',
        dialogue: {
          speaker_id: 'MILLER',
          text: 'Gee, Mr. Vance... did the power go out at ten, or do rich folks always pour wine with a candle?',
        },
        target_duration_seconds: 9.5,
      },
    ];

    const result = await validator.validate(shots);
    expect(result.shots[0].dialogue).toBeUndefined();
    expect(result.shots[0].target_duration_seconds).toBe(2.5);
    expect(result.shots[1].dialogue?.speaker_id).toBe('MILLER');
    expect(result.shots[1].target_duration_seconds).toBe(9.5);
    const dedupFix = result.issues.find(i => i.shot_id === 'shot_016' && i.field === 'dialogue' && i.severity === 'fixed');
    expect(dedupFix).toBeDefined();
  });

  it('should resolve action-zone subject IDs (*_zone) to room.center, prop IDs, or character IDs based on shot context', async () => {
    const validator = new ShotValidator(['MILLER', 'JULIAN'], ['BORDEAUX_BOTTLE', 'CRYSTAL_DECANTER']);

    const shots: ShotForValidation[] = [
      {
        shot_id: 'shot_001',
        beat: 'beat_1',
        shot_type: 'WS',
        dramatic_role: 'establishing',
        subject: 'sideboard_zone',
        blocking_anchor: 'sideboard_zone',
        visual_details: "Wide establishing shot of Arthur's formal dining room at night.",
        target_duration_seconds: 3.5,
      },
      {
        shot_id: 'shot_007',
        beat: 'beat_1',
        shot_type: 'MS',
        subject: 'archway_zone',
        blocking_anchor: 'archway_zone',
        visual_details: 'Medium shot of MILLER standing at the east archway threshold looking toward JULIAN.',
        target_duration_seconds: 3.0,
      },
      {
        shot_id: 'shot_016',
        beat: 'beat_2',
        shot_type: 'CU',
        subject: 'sideboard_zone',
        blocking_anchor: 'sideboard_zone',
        visual_details: 'Close insert on the wooden sideboard: the upright dark-green 1982 Bordeaux bottle rests beside the silver candlestick.',
        target_duration_seconds: 2.5,
      },
      {
        shot_id: 'shot_028',
        beat: 'beat_3',
        shot_type: 'ECU',
        subject: 'sideboard_zone',
        blocking_anchor: 'sideboard_zone',
        visual_details: "Extreme close-up on the 1982 Bordeaux bottle's aged paper label.",
        target_duration_seconds: 2.5,
      },
      {
        shot_id: 'shot_038',
        beat: 'beat_4',
        shot_type: 'CU',
        subject: 'archway_zone',
        blocking_anchor: 'archway_zone',
        visual_details: "Close insert of the wide-bottomed crystal decanter held steady in MILLER's hand.",
        target_duration_seconds: 3.0,
      },
      {
        shot_id: 'shot_042',
        beat: 'beat_5',
        shot_type: 'CU',
        subject: 'sideboard_zone',
        blocking_anchor: 'sideboard_zone',
        visual_details: 'Close-up on JULIAN standing at the sideboard, his jaw clenching.',
        target_duration_seconds: 2.5,
      },
    ];

    const result = await validator.validate(shots);
    expect(result.hasErrors).toBe(false);
    expect(result.shots[0].subject).toBe('room.center');
    expect(result.shots[1].subject).toBe('MILLER');
    expect(result.shots[2].subject).toBe('BORDEAUX_BOTTLE');
    expect(result.shots[3].subject).toBe('BORDEAUX_BOTTLE');
    expect(result.shots[4].subject).toBe('CRYSTAL_DECANTER');
    expect(result.shots[5].subject).toBe('JULIAN');
  });

  it('should resolve bare zone/furniture subject IDs (without _zone suffix) when present in validZoneIds or stateMachine zones', async () => {
    const validZoneIds = ['potting_bench_zone', 'specimen_shelf_zone', 'door_threshold_zone'];
    const validator = new ShotValidator(
      ['CLARA', 'MARA'],
      ['TERRACOTTA_POTS', 'CARE_LETTERS', 'INK_BOTTLE'],
      undefined,
      undefined,
      new Set(['msg_1_clara']),
      undefined,
      ['BOTANICAL_GLASSHOUSE_CONSERVATORY'],
      validZoneIds,
    );

    const shots: ShotForValidation[] = [
      {
        shot_id: 'shot_001',
        beat: 'msg_1_clara',
        shot_type: 'WS',
        dramatic_role: 'establishing',
        subject: 'potting_bench',
        blocking_anchor: 'potting_bench',
        visual_details: 'Wide establishing shot of the Victorian glasshouse conservatory and cedar potting bench.',
        target_duration_seconds: 3.5,
      },
      {
        shot_id: 'shot_002',
        beat: 'msg_1_clara',
        shot_type: 'INSERT',
        subject: 'potting_bench',
        blocking_anchor: 'potting_bench_zone',
        visual_details: 'Insert shot at the potting bench: an octagonal glass INK_BOTTLE rests beside heavy cream CARE_LETTERS.',
        target_duration_seconds: 3.0,
      },
    ];

    const result = await validator.validate(shots);
    expect(result.hasErrors).toBe(false);
    expect(result.shots[0].subject).toBe('room.center');
    expect(result.shots[0].blocking_anchor).toBe('potting_bench_zone');
    expect(result.shots[1].subject).toBe('INK_BOTTLE');
  });

  it('should auto-adjust wide shots with on-screen talking characters to MCU (50mm) while preserving voice-only / prop VO shots', async () => {
    const beats = [
      {
        beat_id: 'part3_threshold_trap',
        blocking: [
          { character: 'DANA', start_zone: 'actor_a_threshold_2p_zone', end_zone: 'actor_a_threshold_2p_zone', posture: 'standing' },
        ],
      },
      {
        beat_id: 'part4_climax',
        blocking: [
          { character: 'DANA', start_zone: 'actor_a_threshold_2p_zone', end_zone: 'actor_a_threshold_2p_zone', posture: 'standing' },
          { character: 'MARK', start_zone: 'actor_a_threshold_2p_zone', end_zone: 'actor_a_threshold_2p_zone', posture: 'standing' },
        ],
      },
    ];
    const zones = [
      { id: 'actor_a_threshold_2p_zone', furniture: 'steel blast door threshold' },
      { id: 'actor_b_console_2p_zone', furniture: 'monitoring console desk' },
    ];
    const props = [
      { id: 'SPEAKERPHONE', placement: 'surface({actor_b_console_2p_zone})' },
    ];
    const characters = [
      { id: 'DANA', presence: 'on_screen' },
      { id: 'MARK', presence: 'on_screen' },
      { id: 'ROURKE', presence: 'voice_only' },
    ];
    const stateMachine = new ContinuityStateMachine(beats as any, zones as any, props as any, characters as any);
    const validator = new ShotValidator(['DANA', 'MARK', 'ROURKE'], ['SPEAKERPHONE'], stateMachine);

    const shots: ShotForValidation[] = [
      // 1. On-screen character (DANA) speaking in a 15mm WS -> must auto-upgrade to MCU (50mm)
      {
        shot_id: 'shot_029',
        beat: 'part3_threshold_trap',
        shot_type: 'WS',
        lens_mm: 15,
        camera: { shot_type: 'WS', focal_length_mm: 15 },
        subject: 'DANA',
        visual_details:
          'Medium wide shot across the depth of the bunker: the desk telephone sits on the foreground console left while Dana stands poised at the rear threshold right beside the heavy steel door, her right hand raised with her thumb hovering over the black push button of the brushed-brass elevator call panel',
        dialogue: {
          speaker_id: 'DANA',
          text: 'Just one small thing. Take your thumb off the switch and hold your mic to the stone floor for five seconds so I can hear Julien breathing.',
        },
        target_duration_seconds: 10.0,
      },
      // 2. Voice-only character (ROURKE) speaking over a WS -> must stay WS
      {
        shot_id: 'shot_003',
        beat: 'part3_threshold_trap',
        shot_type: 'WS',
        lens_mm: 24,
        subject: 'DANA',
        visual_details: 'Wide shot of Dana listening across the bunker.',
        dialogue: {
          speaker_id: 'ROURKE',
          text: 'Forty seconds left, Dana.',
        },
        target_duration_seconds: 4.0,
      },
      // 3. On-screen character speaking in MS with ultra-wide 18mm lens -> lens clamped to 50mm
      {
        shot_id: 'shot_031',
        beat: 'part3_threshold_trap',
        shot_type: 'MS',
        lens_mm: 18,
        camera: { shot_type: 'MS', focal_length_mm: 18 },
        subject: 'DANA',
        visual_details: 'Medium shot of Dana speaking.',
        dialogue: {
          speaker_id: 'DANA',
          text: 'Your watch ticks at four hertz.',
        },
        target_duration_seconds: 4.0,
      },
      // 4. Multi-actor beat: wide two-shot prose on spoken dialogue -> upgrades to MCU (50mm)
      {
        shot_id: 'shot_032',
        beat: 'part4_climax',
        shot_type: '2S',
        lens_mm: 24,
        camera: { shot_type: '2S', focal_length_mm: 24 },
        subject: 'DANA',
        visual_details: 'Wide profile two-shot across the room as Dana confronts Mark.',
        dialogue: {
          speaker_id: 'DANA',
          text: 'Step into the light.',
        },
        target_duration_seconds: 4.0,
      },
      // 5. Multi-actor beat: tight two-shot with 28mm lens -> stays 2S (for 3D solver) and clamps lens >= 50mm
      {
        shot_id: 'shot_033',
        beat: 'part4_climax',
        shot_type: '2S',
        lens_mm: 28,
        camera: { shot_type: '2S', focal_length_mm: 28 },
        subject: 'DANA',
        visual_details: 'Tight profile two-shot as Dana confronts Mark face-to-face.',
        dialogue: {
          speaker_id: 'DANA',
          text: 'Look at the dial.',
        },
        target_duration_seconds: 4.0,
      },
    ];

    const result = await validator.validate(shots);
    expect(result.hasErrors).toBe(false);

    // 1. shot_029 auto-adjusted from WS (15mm) to MCU (50mm)
    expect(result.shots[0].shot_type).toBe('MCU');
    expect(result.shots[0].lens_mm).toBe(50);
    expect(result.shots[0].camera?.shot_type).toBe('MCU');
    expect(result.shots[0].camera?.focal_length_mm).toBe(50);
    expect(result.shots[0].visual_details).toBe(
      'Medium close-up: Dana stands poised at the rear threshold right beside the heavy steel door, her right hand raised with her thumb hovering over the black push button of the brushed-brass elevator call panel'
    );
    const fix029 = result.issues.find(i => i.shot_id === 'shot_029' && i.field === 'shot_type' && i.severity === 'fixed');
    expect(fix029).toBeDefined();

    // 2. shot_003 with voice-only ROURKE stays WS (24mm)
    expect(result.shots[1].shot_type).toBe('WS');
    expect(result.shots[1].lens_mm).toBe(24);

    // 3. shot_031 with on-screen DANA in MS has lens clamped from 18mm to 50mm
    expect(result.shots[2].shot_type).toBe('MS');
    expect(result.shots[2].lens_mm).toBe(50);
    expect(result.shots[2].camera?.focal_length_mm).toBe(50);

    // 4. shot_032 wide two-shot with on-screen DANA speaking upgrades to MCU (50mm) and strips "two-shot"
    expect(result.shots[3].shot_type).toBe('MCU');
    expect(result.shots[3].lens_mm).toBe(50);
    expect(result.shots[3].visual_details?.toLowerCase()).not.toContain('two-shot');

    // 5. shot_033 tight two-shot stays 2S and clamps lens from 28mm to 50mm
    expect(result.shots[4].shot_type).toBe('2S');
    expect(result.shots[4].lens_mm).toBe(50);
    expect(result.shots[4].camera?.focal_length_mm).toBe(50);
  });

  it('should not warn on reserved spatial blocking_anchor ("room.center") or voice_only characters in MCU shots', async () => {
    const beats = [
      {
        beat_id: 'part1_first_chime',
        blocking: [
          { character: 'DANA', start_zone: 'console_zone', end_zone: 'console_zone', posture: 'seated' },
        ],
      },
    ];
    const zones = [
      { id: 'console_zone', posture: 'seated', furniture: 'console table and swivel chair' },
      { id: 'window_zone', posture: 'standing', furniture: 'venetian blind window sill' },
    ];
    const props = [
      { id: 'SPEAKERPHONE', placement: 'surface({console_zone})' },
    ];
    const characters = [
      { id: 'DANA', presence: 'on_camera' },
      { id: 'VANCE', presence: 'voice_only' },
    ];
    const stateMachine = new ContinuityStateMachine(beats as any, zones as any, props as any, characters as any);
    const validator = new ShotValidator(
      ['DANA', 'VANCE'],
      ['SPEAKERPHONE'],
      stateMachine,
      undefined,
      new Set(['part1_first_chime']),
      undefined,
      ['COVERT_NEGOTIATION_LISTENING_POST'],
      ['console_zone', 'window_zone'],
    );

    const shots: ShotForValidation[] = [
      {
        shot_id: 'shot_001',
        beat: 'part1_first_chime',
        shot_type: 'WS',
        subject: 'room.center',
        blocking_anchor: 'room.center',
        visual_details: 'Wide establishing shot of the covert listening post.',
        target_duration_seconds: 3.5,
      },
      {
        shot_id: 'shot_012',
        beat: 'part1_first_chime',
        shot_type: 'MCU',
        subject: 'DANA',
        blocking_anchor: 'console_zone',
        visual_details:
          "DANA seated at the console in left profile, her hand resting on the mute toggle as Vance's dismissive voice emanates from the speakerphone.",
        target_duration_seconds: 3.5,
      },
      {
        shot_id: 'shot_009',
        beat: 'part1_first_chime',
        shot_type: 'MCU',
        subject: 'DANA',
        blocking_anchor: 'DANA',
        visual_details: 'Shot from behind {window_zone}, framing DANA seated at the console.',
        target_duration_seconds: 3.0,
      },
    ];

    const result = await validator.validate(shots);
    const warnings = result.issues.filter(i => i.severity === 'warning');
    expect(warnings).toEqual([]);
  });

  it('should resolve compound furniture surface nouns (e.g. "oak_tea_table") to registered props or characters', async () => {
    const beats = [
      {
        beat_id: 'part1_ruth_open',
        blocking: [
          { character: 'RUTH', start_zone: 'sunroom_chair_zone', end_zone: 'sunroom_chair_zone', posture: 'seated' },
        ],
      },
    ];
    const zones = [
      { id: 'sunroom_chair_zone', posture: 'seated', furniture: 'wicker_armchair_and_oak_tea_table' },
    ];
    const props = [
      { id: 'CARBON_WIRE_SLIP', placement: 'surface({sunroom_chair_zone}, center)' },
      { id: 'STONEWARE_TEACUP', placement: 'surface({sunroom_chair_zone}, right)' },
    ];
    const stateMachine = new ContinuityStateMachine(beats as any, zones as any, props as any);
    const validator = new ShotValidator(
      ['CAL', 'NATE', 'RUTH', 'DIRECTOR'],
      ['CARBON_WIRE_SLIP', 'STONEWARE_TEACUP'],
      stateMachine,
      undefined,
      new Set(['part1_ruth_open']),
      undefined,
      ['MAINE_COTTAGE_SUNROOM'],
      ['sunroom_chair_zone'],
    );

    const shots: ShotForValidation[] = [
      {
        shot_id: 'shot_001',
        beat: 'part1_ruth_open',
        shot_type: 'INSERT',
        subject: 'oak_tea_table',
        blocking_anchor: 'oak_tea_table',
        visual_details:
          'Close insert on the round oak tea table where a folded yellow CARBON_WIRE_SLIP rests untouched next to a speckled STONEWARE_TEACUP.',
        target_duration_seconds: 2.5,
      },
    ];

    const result = await validator.validate(shots);
    expect(result.hasErrors).toBe(false);
    expect(result.shots[0].subject).toBe('CARBON_WIRE_SLIP');
    expect(result.shots[0].blocking_anchor).toBe('sunroom_chair_zone');
  });

  it('scopes ContinuityStateMachine actor carry-over per set, exempts held props from setPropIds warning, and ignores template/anchor zone stop-words', async () => {
    const beats = [
      {
        beat_id: 'part1_cal_open',
        blocking: [
          { character: 'CAL', start_zone: 'boatshed_chair_zone', end_zone: 'boatshed_chair_zone', posture: 'seated' },
        ],
      },
      {
        beat_id: 'part1_nate_counter',
        blocking: [
          { character: 'NATE', start_zone: 'seattle_chair_zone', end_zone: 'seattle_chair_zone', posture: 'seated' },
        ],
      },
      {
        beat_id: 'part1_cal_followup',
        characters: ['CAL'],
        blocking: [],
      },
    ];
    const zones = [
      { id: 'boatshed_chair_zone', posture: 'seated', furniture: 'canvas director chair' },
      { id: 'seattle_chair_zone', posture: 'seated', furniture: 'leather executive chair' },
      { id: 'actor_b_seated_zone', posture: 'seated', furniture: 'actor b seated' },
      { id: 'north_seattle_skyline_anchor_zone', posture: 'standing', furniture: 'north seattle skyline anchor' },
      { id: 'interviewer_chair_zone', posture: 'seated', furniture: 'interviewer chair' },
    ];
    const props = [
      { id: 'BRASS_CARPENTER_RULE', prompt: 'Brass carpenter rule', placement: 'held(@CAL)' },
      { id: 'SILVER_PEN', prompt: 'Silver fountain pen', placement: 'held(@NATE)' },
      { id: 'YARD_LEDGER', prompt: 'Heavy leather-bound yard ledger', placement: 'surface({boatshed_chair_zone})' },
    ];
    const beatSetMap = new Map<string, string>([
      ['part1_cal_open', 'maine_boatshed_interview'],
      ['part1_nate_counter', 'seattle_law_office_interview'],
      ['part1_cal_followup', 'maine_boatshed_interview'],
    ]);

    const stateMachine = new ContinuityStateMachine(
      beats as any,
      zones as any,
      props as any,
      [
        { id: 'CAL', presence: 'on_camera' },
        { id: 'NATE', presence: 'on_camera' },
      ],
      beatSetMap,
    );

    // 1. CAL does NOT leak into NATE's Seattle beat, and NATE does NOT leak into CAL's follow-up Maine beat
    expect([...stateMachine.getState('part1_cal_open')!.actors.keys()]).toEqual(['CAL']);
    expect([...stateMachine.getState('part1_nate_counter')!.actors.keys()]).toEqual(['NATE']);
    expect([...stateMachine.getState('part1_cal_followup')!.actors.keys()]).toEqual(['CAL']);

    // 2. Held props are recognized by stateMachine.isPropHeld()
    expect(stateMachine.isPropHeld('BRASS_CARPENTER_RULE')).toBe(true);
    expect(stateMachine.isPropHeld('SILVER_PEN')).toBe(true);
    expect(stateMachine.isPropHeld('YARD_LEDGER')).toBe(false);

    const validator = new ShotValidator(
      ['CAL', 'NATE'],
      ['BRASS_CARPENTER_RULE', 'SILVER_PEN', 'YARD_LEDGER'],
      stateMachine,
      undefined,
      new Set(['part1_cal_open', 'part1_nate_counter']),
      props as any,
      ['MAINE_BOATSHED', 'SEATTLE_LAW_OFFICE'],
      ['boatshed_chair_zone', 'seattle_chair_zone'],
      ['YARD_LEDGER'], // Only static room prop is in 3D set inventory
    );

    const shots: ShotForValidation[] = [
      {
        shot_id: 'shot_001',
        beat: 'part1_cal_open',
        shot_type: 'MCU',
        subject: 'CAL',
        blocking_anchor: 'boatshed_chair_zone',
        visual_details: 'CAL is seated in the canvas chair, holding the brass rule.',
        target_duration_seconds: 4.0,
      },
      {
        shot_id: 'shot_002',
        beat: 'part1_cal_open',
        shot_type: 'INSERT',
        subject: 'BRASS_CARPENTER_RULE',
        blocking_anchor: 'boatshed_chair_zone',
        visual_details: 'Tight insert on CAL thumbing the brass hinge of the rule.',
        target_duration_seconds: 2.5,
      },
      {
        shot_id: 'shot_003',
        beat: 'part1_nate_counter',
        shot_type: 'MCU',
        subject: 'NATE',
        blocking_anchor: 'seattle_chair_zone',
        visual_details: 'NATE is seated in his Seattle office with the skyline behind him.',
        target_duration_seconds: 4.0,
      },
      {
        shot_id: 'shot_004',
        beat: 'part1_cal_open',
        shot_type: 'CU',
        subject: 'NATE', // Off-set character hallucinated into CAL's beat
        blocking_anchor: 'NATE',
        visual_details: 'Reaction close-up.',
        target_duration_seconds: 2.5,
      },
    ];

    const result = await validator.validate(shots);
    const warnings = result.issues.filter(i => i.severity === 'warning');
    expect(warnings).toEqual([]);
    // Off-set subject NATE in part1_cal_open was auto-corrected to CAL
    expect(result.shots[3].subject).toBe('CAL');
  });

  it('batch-screens posture checks with GeminiDecisionProvider and only invokes llmProvider on flagged shots', async () => {
    const stateMachine = new ContinuityStateMachine(
      [
        {
          beat_id: 'b1',
          summary: 'Alice seated at desk, Bob standing at door',
          blocking: [
            { character: 'ALICE', start_zone: 'desk_chair', end_zone: 'desk_chair', posture: 'seated' },
            { character: 'BOB', start_zone: 'doorway', end_zone: 'doorway', posture: 'standing' },
          ],
        },
      ] as any,
      [
        { id: 'desk_chair', furniture: 'desk chair' },
        { id: 'doorway', furniture: 'doorway' },
      ] as any,
      [] as any,
      [
        { id: 'ALICE', presence: 'on_screen' },
        { id: 'BOB', presence: 'on_screen' },
      ] as any,
    );

    const mockLlm = {
      apiKey: 'test-key',
      generateObject: vi.fn().mockResolvedValue({
        has_contradiction: true,
        rewritten_text: 'ALICE remains seated at desk_chair reviewing the file.',
        contradiction_description: 'ALICE was described as pacing',
      }),
    };

    const mockDecisionProvider = {
      isAvailable: () => true,
      supportsVision: () => false,
      evaluate: vi.fn().mockResolvedValue({
        answers: {
          q_0: { type: 'noul', noul: 0.92, confidence: 0.92 }, // shot_1 ALICE flagged
          q_1: { type: 'noul', noul: 0.05, confidence: 0.95 }, // shot_2 BOB clean
        },
        usage: { total_input_tokens: 120, total_output_tokens: 0, total_tokens: 120 },
        model: 'gemini-decision-2',
      }),
    };

    const validator = new ShotValidator(
      ['ALICE', 'BOB'],
      [],
      stateMachine,
      mockLlm as any,
      new Set(['b1']),
      undefined,
      undefined,
      ['desk_chair', 'doorway'],
      undefined,
      mockDecisionProvider as any,
    );

    const shots: ShotForValidation[] = [
      {
        shot_id: 'shot_1',
        beat: 'b1',
        shot_type: 'MS',
        subject: 'ALICE',
        blocking_anchor: 'desk_chair',
        visual_details: 'ALICE paces across the room.',
        target_duration_seconds: 3,
      },
      {
        shot_id: 'shot_2',
        beat: 'b1',
        shot_type: 'MS',
        subject: 'BOB',
        blocking_anchor: 'doorway',
        visual_details: 'BOB stands quietly in the doorway.',
        target_duration_seconds: 3,
      },
    ];

    const res = await validator.validate(shots);
    expect(mockDecisionProvider.evaluate).toHaveBeenCalledTimes(1);
    expect(mockLlm.generateObject).toHaveBeenCalledTimes(1);
    expect(mockLlm.generateObject.mock.calls[0][0]).toContain('Character: ALICE');
    expect(res.shots[0].visual_details).toBe('ALICE remains seated at desk_chair reviewing the file.');
    expect(res.shots[1].visual_details).toBe('BOB stands quietly in the doorway.');
  });

  it('uses modifier-aware scored prop matching and suppresses false-positive world-state warnings for valid set props', async () => {
    const stateMachine = new ContinuityStateMachine(
      [
        {
          beat_id: 'b1',
          blocking: [
            { character: 'BENNETT_BRENNAN', start_zone: 'desk_zone', end_zone: 'desk_zone', posture: 'seated' },
          ],
        },
      ] as any,
      [{ id: 'desk_zone', posture: 'seated', furniture: 'desk' }] as any,
      [
        { id: 'WATER_GLASS', prompt: 'Tall crystal water glass', placement: 'surface({desk_zone})' },
        { id: 'SILVER_CRUMB_TRAY', prompt: 'Silver crumb tray', placement: 'surface({desk_zone})' },
        { id: 'CHAMPAGNE_BOTTLE', prompt: 'Champagne bottle', placement: 'surface({desk_zone})' },
        { id: 'CHAMPAGNE_FLUTE', prompt: 'Champagne flute', placement: 'surface({desk_zone})' },
        { id: 'MANTEL_CLOCK', prompt: 'Mantel clock', placement: 'surface({desk_zone})' },
        { id: 'SKELETON_KEY', prompt: 'Brass skeleton key', placement: 'surface({desk_zone})' },
        { id: 'SILVER_ICE_BUCKET', prompt: 'Silver ice bucket', placement: 'surface({desk_zone})' },
        { id: 'HOTEL_WIRE_RECEIPT', prompt: 'Hotel wire receipt', placement: 'surface({desk_zone})' },
        { id: 'FOLIO_704_RECEIPT', prompt: 'Folio 704 receipt', placement: 'surface({desk_zone})' },
        { id: 'SPEAKERPHONE_CONSOLE', prompt: 'Speakerphone console', placement: 'surface({desk_zone})' },
        { id: 'BENNETT_BRIEFCASE', prompt: 'Bennett briefcase', placement: 'surface({desk_zone})' },
      ] as any,
      [{ id: 'BENNETT_BRENNAN', presence: 'on_camera' }],
    );

    const setProps = [
      'SILVER_TUREEN',
      'BRASS_MAGNIFYING_GLASS',
      'DESK_MAGNIFYING_GLASS',
      'CHAMPAGNE_FLUTES',
      'MANTEL_BOTTLE',
      'CREDENZA_CLOCK',
      'SILVER_CHAMPAGNE_KEY',
      'KEY_10',
      'LOWBALL_GLASSES',
      'TRAY',
      'ICE_BUCKET',
      'FOLIO',
      'WIRE_RECEIPT_FOLIO_1010A',
      'SPEAKERPHONE',
      'EXECUTIVE_BRIEFCASE',
    ];

    const validator = new ShotValidator(
      ['BENNETT_BRENNAN'],
      [
        'WATER_GLASS', 'SILVER_CRUMB_TRAY', 'CHAMPAGNE_BOTTLE', 'CHAMPAGNE_FLUTE',
        'MANTEL_CLOCK', 'SKELETON_KEY', 'SILVER_ICE_BUCKET', 'HOTEL_WIRE_RECEIPT',
        'FOLIO_704_RECEIPT', 'SPEAKERPHONE_CONSOLE', 'BENNETT_BRIEFCASE', 'MYSTERY_RELIC',
      ],
      stateMachine,
      undefined,
      new Set(['b1']),
      undefined,
      undefined,
      ['desk_zone'],
      setProps,
    );

    const makeInsert = (shot_id: string, subject: string): ShotForValidation => ({
      shot_id,
      beat: 'b1',
      shot_type: 'INSERT',
      subject,
      blocking_anchor: 'desk_zone',
      visual_details: `Tight insert of ${subject.toLowerCase().replace(/_/g, ' ')}.`,
      target_duration_seconds: 2.0,
    });

    const res = await validator.validate([
      // Rejections (must NOT rewrite to incompatible set props)
      makeInsert('rej_water_glass', 'WATER_GLASS'),
      makeInsert('rej_champagne_bottle', 'CHAMPAGNE_BOTTLE'),
      makeInsert('rej_mantel_clock', 'MANTEL_CLOCK'),
      makeInsert('rej_skeleton_key', 'SKELETON_KEY'),
      // Valid scored matches
      makeInsert('ok_flute', 'CHAMPAGNE_FLUTE'),
      makeInsert('ok_ice_bucket', 'SILVER_ICE_BUCKET'),
      makeInsert('ok_crumb_tray', 'SILVER_CRUMB_TRAY'),
      makeInsert('ok_wire_receipt', 'HOTEL_WIRE_RECEIPT'),
      makeInsert('ok_folio_receipt', 'FOLIO_704_RECEIPT'),
      makeInsert('ok_speakerphone', 'SPEAKERPHONE_CONSOLE'),
      makeInsert('ok_briefcase', 'BENNETT_BRIEFCASE'),
      // Truly unknown prop retains warning
      makeInsert('warn_unknown', 'MYSTERY_RELIC'),
    ]);

    const byId = new Map(res.shots.map(s => [s.shot_id, s]));
    expect(byId.get('rej_water_glass')!.subject).toBe('WATER_GLASS');
    expect(byId.get('rej_champagne_bottle')!.subject).toBe('CHAMPAGNE_BOTTLE');
    expect(byId.get('rej_mantel_clock')!.subject).toBe('MANTEL_CLOCK');
    expect(byId.get('rej_skeleton_key')!.subject).toBe('SKELETON_KEY');

    expect(byId.get('ok_flute')!.subject).toBe('CHAMPAGNE_FLUTES');
    expect(byId.get('ok_ice_bucket')!.subject).toBe('ICE_BUCKET');
    expect(byId.get('ok_crumb_tray')!.subject).toBe('TRAY');
    expect(byId.get('ok_wire_receipt')!.subject).toBe('WIRE_RECEIPT_FOLIO_1010A');
    expect(byId.get('ok_folio_receipt')!.subject).toBe('WIRE_RECEIPT_FOLIO_1010A');
    expect(byId.get('ok_speakerphone')!.subject).toBe('SPEAKERPHONE');
    expect(byId.get('ok_briefcase')!.subject).toBe('EXECUTIVE_BRIEFCASE');

    const structuredWarnings = res.issues.filter(i => i.message.includes('Structured blocking contradiction'));
    expect(structuredWarnings.map(w => w.shot_id)).toEqual(['warn_unknown']);
  });

  it('auto-corrects blocking_anchor room_center to room.center with zero warnings', async () => {
    const validator = new ShotValidator(
      ['CLAIRE'],
      [],
      undefined,
      undefined,
      new Set(['ep05_ch03_beat_1']),
      undefined,
      undefined,
      ['anxious_pacing_zone', 'officer_at_desk_zone'],
    );
    const res = await validator.validate([
      {
        shot_id: 'shot_057',
        beat: 'ep05_ch03_beat_1',
        shot_type: 'WS',
        subject: 'room.center',
        blocking_anchor: 'room_center',
        visual_details: 'Wide establishing shot of the waiting room.',
        camera: { shot_type: 'WS', focal_length_mm: 28, aperture: 'f/4', camera_movement: 'static', angle: 'frontal' },
        target_duration_seconds: 4.0,
        director_priority: 'must',
      } as any,
    ]);
    expect(res.shots[0].blocking_anchor).toBe('room.center');
    const anchorWarnings = res.issues.filter(i => i.field === 'blocking_anchor' && i.severity === 'warning');
    expect(anchorWarnings).toEqual([]);
  });
});


