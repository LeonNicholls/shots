import { describe, it, expect } from 'vitest';
import {
  DirectorShotSchema,
  BaselineDirectorShotSchema,
  SceneDramaturgySchema,
  normalizeDirectorAngle,
} from '../src/schemas/director-sequence';
import { DramaticDirector } from '../src/pipeline/dramatic-director';
import { VideoType } from '../src/types/video-type';

describe('Decoupled Director Intent & Optical Solvers', () => {
  it('should validate semantic dramatic fields on BaselineDirectorShotSchema and DirectorShotSchema', () => {
    const baselineShot = {
      shot_id: 'shot_001',
      shot_type: 'MCU',
      visual_details: 'Miller leans forward with intense focus',
      dramatic_intent: 'Increase pressure on suspect',
      dramatic_role: 'mcu_clean',
      power_status: 'dominant',
      spatial_tension: 'confrontational',
      target_duration_seconds: 3.5,
      director_priority: 'must',
    };

    const parsedBaseline = BaselineDirectorShotSchema.parse(baselineShot);
    expect(parsedBaseline.dramatic_role).toBe('mcu_clean');
    expect(parsedBaseline.power_status).toBe('dominant');
    expect(parsedBaseline.spatial_tension).toBe('confrontational');

    const fullShot = {
      ...baselineShot,
      blocking_anchor: 'table',
      camera: {
        shot_type: 'MCU',
        camera_movement: 'static',
        angle: 'eye_level',
      },
    };

    const parsedFull = DirectorShotSchema.parse(fullShot);
    expect(parsedFull.dramatic_role).toBe('mcu_clean');
    expect(parsedFull.power_status).toBe('dominant');
    expect(parsedFull.spatial_tension).toBe('confrontational');
  });

  it('should validate SceneDramaturgySchema for two-stage baseline generation', () => {
    const dramaturgy = {
      scene_id: 'scene_01',
      dramatic_spine: 'Miller uses Julian\'s cold drink to break his tea alibi',
      power_shift_beat_id: 'beat_03_columbo_turn',
      character_objectives: {
        MILLER: 'Disprove the 3-hour alibi without revealing suspect status',
        JULIAN: 'Dismiss the investigator and exit the room',
      },
      causal_chain: [
        {
          beat_id: 'beat_01',
          trigger_action: 'Miller brings up the server room sabotage',
          psychological_effect: 'Julian tightens watch and claims tea alibi',
        },
        {
          beat_id: 'beat_03_columbo_turn',
          trigger_action: 'Miller points to condensation on titanium flask',
          psychological_effect: 'Julian realizes physical evidence contradicts alibi',
        },
      ],
    };

    const parsed = SceneDramaturgySchema.parse(dramaturgy);
    expect(parsed.dramatic_spine).toContain('cold drink');
    expect(parsed.causal_chain).toHaveLength(2);
    expect(parsed.character_objectives['MILLER']).toBeDefined();
  });

  it('should deterministically derive lens_mm and aperture when omitted in DramaticDirector', async () => {
    const mockProvider = {
      generateObject: async () => ({}),
    } as any;

    const director = new DramaticDirector(mockProvider, VideoType.MOVIE);

    const originalScene: any = {
      scene_id: 'scene_01',
      location_id: 'office_conference',
      situational_setup: 'Interrogation in conference room',
      shots: [
        {
          shot_id: 'shot_001',
          shot_type: 'CU',
          visual_details: 'Close up on Julian face',
          blocking_anchor: 'table',
          target_duration_seconds: 3.0,
        },
        {
          shot_id: 'shot_002',
          shot_type: 'WS',
          visual_details: 'Wide establishing conference table',
          blocking_anchor: 'room.center',
          target_duration_seconds: 4.0,
        },
        {
          shot_id: 'shot_003',
          shot_type: 'INSERT',
          visual_details: 'Macro shot of titanium flask condensation',
          blocking_anchor: 'flask',
          target_duration_seconds: 2.0,
        },
      ],
    };

    // Directed scene without explicit focal_length_mm or aperture
    const directedResult: any = {
      scene_id: 'scene_01',
      location_id: 'office_conference',
      situational_setup: 'Interrogation in conference room',
      shots: [
        {
          shot_id: 'shot_001',
          beat: 'beat_01',
          visual_details: 'Close up on Julian face',
          blocking_anchor: 'table',
          camera: {
            shot_type: 'CU',
            camera_movement: 'static',
            angle: 'eye_level',
          },
          dramatic_role: 'cu_clean',
          power_status: 'cornered',
          spatial_tension: 'confrontational',
          target_duration_seconds: 3.0,
        },
        {
          shot_id: 'shot_002',
          beat: 'beat_01',
          visual_details: 'Wide establishing conference table',
          blocking_anchor: 'room.center',
          camera: {
            shot_type: 'WS',
            camera_movement: 'slow_dolly_in',
            angle: 'eye_level',
          },
          dramatic_role: 'master',
          power_status: 'neutral',
          spatial_tension: 'static',
          target_duration_seconds: 4.0,
        },
        {
          shot_id: 'shot_003',
          beat: 'beat_02',
          visual_details: 'Macro shot of titanium flask condensation',
          blocking_anchor: 'flask',
          camera: {
            shot_type: 'INSERT',
            camera_movement: 'static',
            angle: 'eye_level',
          },
          dramatic_role: 'insert',
          power_status: 'neutral',
          spatial_tension: 'static',
          target_duration_seconds: 2.0,
        },
      ],
    };

    const merged = (director as any).mergeDirectedScene(originalScene, directedResult);

    expect(merged.shots).toHaveLength(3);

    // CU -> 65mm, f/2.0
    expect(merged.shots[0].camera.focal_length_mm).toBe(65);
    expect(merged.shots[0].camera.aperture).toBe('f/2.0');
    expect(merged.shots[0].lens_mm).toBe(65);
    expect(merged.shots[0].aperture).toBe('f/2.0');
    expect(merged.shots[0].power_status).toBe('cornered');
    expect(merged.shots[0].dramatic_role).toBe('cu_clean');

    // WS -> 24mm, f/4.0
    expect(merged.shots[1].camera.focal_length_mm).toBe(24);
    expect(merged.shots[1].camera.aperture).toBe('f/4.0');
    expect(merged.shots[1].lens_mm).toBe(24);
    expect(merged.shots[1].aperture).toBe('f/4.0');
    expect(merged.shots[1].dramatic_role).toBe('master');

    // INSERT -> 85mm, f/2.8
    expect(merged.shots[2].camera.focal_length_mm).toBe(85);
    expect(merged.shots[2].camera.aperture).toBe('f/2.8');
    expect(merged.shots[2].lens_mm).toBe(85);
    expect(merged.shots[2].aperture).toBe('f/2.8');
    expect(merged.shots[2].dramatic_role).toBe('insert');
  });

  it('should normalize camera angle variations (e.g. high_angle, low_angle) into standard schema enums', () => {
    expect(normalizeDirectorAngle('high_angle')).toBe('high');
    expect(normalizeDirectorAngle('HIGH-ANGLE')).toBe('high');
    expect(normalizeDirectorAngle('low_angle')).toBe('low');
    expect(normalizeDirectorAngle('low-angle')).toBe('low');
    expect(normalizeDirectorAngle('worm_eye')).toBe('low');
    expect(normalizeDirectorAngle('ground_level')).toBe('low');
    expect(normalizeDirectorAngle('dutch_angle')).toBe('dutch');
    expect(normalizeDirectorAngle('dutch_tilt')).toBe('dutch');
    expect(normalizeDirectorAngle('canted')).toBe('dutch');
    expect(normalizeDirectorAngle('birds_eye')).toBe('overhead');
    expect(normalizeDirectorAngle('bird_eye_view')).toBe('overhead');
    expect(normalizeDirectorAngle('top_down')).toBe('overhead');
    expect(normalizeDirectorAngle('eye_level')).toBe('eye_level');
    expect(normalizeDirectorAngle('eye_level_angle')).toBe('eye_level');
    expect(normalizeDirectorAngle('neutral')).toBe('eye_level');
    expect(normalizeDirectorAngle('frontal')).toBeUndefined();
    expect(normalizeDirectorAngle('profile_left')).toBeUndefined();
    expect(normalizeDirectorAngle(undefined)).toBeUndefined();

    // Verify DirectorShotSchema preprocess handles high_angle / low_angle gracefully
    const shotWithHighAngle = {
      shot_id: 'shot_010',
      shot_type: 'MCU',
      visual_details: 'Suspect looking down',
      angle: 'high_angle',
    };
    const parsed = DirectorShotSchema.parse(shotWithHighAngle);
    expect(parsed.angle).toBe('high');

    const shotWithLowAngle = {
      shot_id: 'shot_011',
      shot_type: 'MCU',
      visual_details: 'Investigator towering',
      angle: 'low_angle',
    };
    const parsedLow = DirectorShotSchema.parse(shotWithLowAngle);
    expect(parsedLow.angle).toBe('low');

    const shotWithFacingAngle = {
      shot_id: 'shot_012',
      shot_type: 'MCU',
      visual_details: 'Frontal shot',
      angle: 'frontal',
    };
    const parsedFacing = DirectorShotSchema.parse(shotWithFacingAngle);
    expect(parsedFacing.angle).toBeUndefined();
  });

  it('should not leak original dialogue onto inserted silent prop/reaction shots when shot_ids shift during mergeDirectedScene', () => {
    const mockProvider = {
      generateObject: async () => ({}),
    } as any;

    const director = new DramaticDirector(mockProvider, VideoType.MOVIE);

    // Original baseline has a dialogue shot at shot_016
    const originalScene: any = {
      scene_id: 'scene_01',
      location_id: 'dining_room',
      situational_setup: 'Dining room interrogation',
      shots: [
        {
          shot_id: 'shot_015',
          beat: 'lock_in_transit',
          shot_type: 'CU',
          subject: 'MILLER',
          visual_details: 'Miller peers at the bottle',
          blocking_anchor: 'MILLER',
          target_duration_seconds: 3.0,
        },
        {
          shot_id: 'shot_016',
          beat: 'lock_in_transit',
          shot_type: 'MCU',
          subject: 'MILLER',
          visual_details: 'Miller gestures toward the candle',
          blocking_anchor: 'MILLER',
          dialogue: {
            speaker_id: 'MILLER',
            text: 'Gee, Mr. Vance... did the power go out at ten, or do rich folks always pour wine with a candle?',
            emotion: 'inquisitive',
          },
          target_duration_seconds: 9.5,
        },
      ],
    };

    // Directed result inserts a silent bottle CU at shot_016 and shifts Miller's dialogue to shot_017
    const directedResult: any = {
      scene_id: 'scene_01',
      location_id: 'dining_room',
      situational_setup: 'Dining room interrogation',
      shots: [
        {
          shot_id: 'shot_015',
          beat: 'lock_in_transit',
          visual_details: 'Miller peers at the bottle',
          blocking_anchor: 'MILLER',
          camera: { shot_type: 'CU', camera_movement: 'static', angle: 'eye_level' },
          dramatic_role: 'reaction',
          target_duration_seconds: 3.0,
        },
        {
          shot_id: 'shot_016',
          beat: 'lock_in_transit',
          visual_details: 'Tight close-up of the Bordeaux bottle neck and wax seal',
          blocking_anchor: 'BORDEAUX_BOTTLE',
          camera: { shot_type: 'CU', camera_movement: 'static', angle: 'high' },
          dramatic_role: 'insert',
          target_duration_seconds: 2.5,
        },
        {
          shot_id: 'shot_017',
          beat: 'lock_in_transit',
          visual_details: 'Miller gestures toward the candle while speaking',
          blocking_anchor: 'MILLER',
          camera: { shot_type: 'MCU', camera_movement: 'static', angle: 'eye_level' },
          dramatic_role: 'pivot',
          dialogue: {
            speaker_id: 'MILLER',
            text: 'Gee, Mr. Vance... did the power go out at ten, or do rich folks always pour wine with a candle?',
            emotion: 'inquisitive',
          },
          target_duration_seconds: 9.5,
        },
      ],
    };

    const merged = (director as any).mergeDirectedScene(originalScene, directedResult);

    expect(merged.shots).toHaveLength(3);
    expect(merged.shots[1].shot_id).toBe('shot_016');
    expect(merged.shots[1].dialogue).toBeUndefined();
    expect(merged.shots[2].shot_id).toBe('shot_017');
    expect(merged.shots[2].dialogue?.text).toContain('did the power go out at ten');
  });

  it('keeps the subject orientation from a combined "<height> <orientation>" camera.angle in relational blocking', () => {
    const director = new DramaticDirector({ generateObject: async () => ({}) } as any, VideoType.MOVIE);
    const originalScene: any = {
      scene_id: 'scene_01',
      location_id: 'listening_post',
      situational_setup: 'Negotiator alone at the console',
      relational_blocking: {
        scene_id: 'scene_01',
        beats: [],
        room: { size_m: [6, 7, 3], wall_anchors: { north: [], south: [], east: [], west: [] }, loc_tag: 'post' },
        furniture: [],
        shots: [],
      },
      shots: [{ shot_id: 'shot_001', shot_type: 'MCU', subject: 'DANA', visual_details: 'Dana', blocking_anchor: 'DANA', target_duration_seconds: 3 }],
    };
    const directedResult: any = {
      scene_id: 'scene_01',
      location_id: 'listening_post',
      situational_setup: 'Negotiator alone at the console',
      shots: [{
        shot_id: 'shot_001',
        beat: 'beat_1',
        visual_details: 'Dana in profile against the blinds',
        subject: 'DANA',
        blocking_anchor: 'DANA',
        camera: { shot_type: 'MCU', camera_movement: 'static', angle: 'low profile_left' },
        target_duration_seconds: 3,
      }],
    };

    const merged = (director as any).mergeDirectedScene(originalScene, directedResult);

    expect(merged.shots[0].angle).toBe('low');
    expect(merged.relational_blocking.shots[0].angle).toBe('profile_left');
    expect(merged.relational_blocking.shots[0].height).toBe('low');
  });

  it('re-inserts fully omitted dialogue onto matching speaker/prop shots without shifting onto establishing WS', () => {
    const director = new DramaticDirector({ generateObject: async () => ({}) } as any, VideoType.MOVIE);

    const originalScene: any = {
      scene_id: 'scene_03',
      location_id: 'penthouse_suite',
      situational_setup: 'Penthouse suite confrontation',
      shots: [
        {
          shot_id: 'shot_040',
          beat: 'ep01_ch03_beat_1',
          shot_type: 'WS',
          subject: 'room.center',
          dramatic_role: 'establishing',
          visual_details: 'Rain lashes the tall north balcony windows of the penthouse salon.',
          blocking_anchor: 'room.center',
          camera: { shot_type: 'WS', camera_movement: 'slow_dolly_in', angle: 'eye_level' },
          target_duration_seconds: 4,
        },
        {
          shot_id: 'shot_041',
          beat: 'ep01_ch03_beat_1',
          shot_type: 'MCU',
          subject: 'SIMONE_LOMBARDI',
          visual_details: 'Simone stands upright at the credenza holding the bottle.',
          blocking_anchor: 'SIMONE_LOMBARDI',
          camera: { shot_type: 'MCU', camera_movement: 'static', angle: 'eye_level' },
          dialogue: {
            speaker_id: 'SIMONE_LOMBARDI',
            text: 'The house sends the thirty-year vintage, Mr. Brennan.',
            emotion: 'courteous',
          },
          target_duration_seconds: 4,
        },
        {
          shot_id: 'shot_042',
          beat: 'ep01_ch03_beat_1',
          shot_type: 'MCU',
          subject: 'HANNAH_HALVORSEN',
          visual_details: 'Hannah smiles serenely from the hearth.',
          blocking_anchor: 'HANNAH_HALVORSEN',
          camera: { shot_type: 'MCU', camera_movement: 'static', angle: 'eye_level' },
          dialogue: {
            speaker_id: 'HANNAH_HALVORSEN',
            text: 'How thoughtful of the house.',
            emotion: 'poised',
          },
          target_duration_seconds: 3,
        },
        {
          shot_id: 'shot_043',
          beat: 'ep01_ch03_beat_1',
          shot_type: 'MCU',
          subject: 'BENNETT_BRENNAN',
          visual_details: 'Bennett waves a dismissive hand by the foyer.',
          blocking_anchor: 'BENNETT_BRENNAN',
          camera: { shot_type: 'MCU', camera_movement: 'static', angle: 'eye_level' },
          dialogue: {
            speaker_id: 'BENNETT_BRENNAN',
            text: 'Set it on the tray.',
            emotion: 'clipped',
          },
          target_duration_seconds: 3,
        },
        {
          shot_id: 'shot_044',
          beat: 'ep01_ch03_beat_1',
          shot_type: 'INSERT',
          subject: 'SPEAKERPHONE',
          dramatic_role: 'accent',
          visual_details: 'Close insert on the black speakerphone blinking amber.',
          blocking_anchor: 'SPEAKERPHONE',
          camera: { shot_type: 'INSERT', camera_movement: 'static', angle: 'close_up_detail' },
          dialogue: {
            speaker_id: 'THE_CALLER',
            text: 'Nine eighteen. Confirmation pending.',
            emotion: 'flat',
            off_screen: true,
          },
          target_duration_seconds: 3,
        },
        {
          shot_id: 'shot_045',
          beat: 'ep01_ch03_beat_1',
          shot_type: 'CU',
          subject: 'BENNETT_BRENNAN',
          visual_details: 'Bennett thumbs the speakerphone dark.',
          blocking_anchor: 'BENNETT_BRENNAN',
          camera: { shot_type: 'CU', camera_movement: 'static', angle: 'eye_level' },
          dialogue: {
            speaker_id: 'BENNETT_BRENNAN',
            text: 'Pour what is open.',
            emotion: 'cold',
          },
          target_duration_seconds: 3,
        },
      ],
    };

    // Directed output keeps all 6 shots (+ silent closing reaction) but drops dialogue on every shot
    const directedResult: any = {
      scene_id: 'scene_03',
      location_id: 'penthouse_suite',
      situational_setup: 'Penthouse suite confrontation',
      shots: [
        {
          shot_id: 'shot_040',
          beat: 'ep01_ch03_beat_1',
          subject: 'room.center',
          dramatic_role: 'establishing',
          visual_details: 'Rain lashes the tall north balcony windows.',
          blocking_anchor: 'room.center',
          camera: { shot_type: 'WS', camera_movement: 'slow_dolly_in', angle: 'eye_level' },
          target_duration_seconds: 4,
        },
        {
          shot_id: 'shot_041',
          beat: 'ep01_ch03_beat_1',
          subject: 'SIMONE_LOMBARDI',
          visual_details: 'Simone stands upright at the credenza holding the bottle.',
          blocking_anchor: 'SIMONE_LOMBARDI',
          camera: { shot_type: 'MCU', camera_movement: 'static', angle: 'eye_level' },
          target_duration_seconds: 4,
        },
        {
          shot_id: 'shot_042',
          beat: 'ep01_ch03_beat_1',
          subject: 'HANNAH_HALVORSEN',
          visual_details: 'Hannah smiles serenely from the hearth.',
          blocking_anchor: 'HANNAH_HALVORSEN',
          camera: { shot_type: 'MCU', camera_movement: 'static', angle: 'eye_level' },
          target_duration_seconds: 3,
        },
        {
          shot_id: 'shot_043',
          beat: 'ep01_ch03_beat_1',
          subject: 'BENNETT_BRENNAN',
          visual_details: 'Bennett waves a dismissive hand by the foyer.',
          blocking_anchor: 'BENNETT_BRENNAN',
          camera: { shot_type: 'MCU', camera_movement: 'static', angle: 'eye_level' },
          target_duration_seconds: 3,
        },
        {
          shot_id: 'shot_044',
          beat: 'ep01_ch03_beat_1',
          subject: 'SPEAKERPHONE',
          dramatic_role: 'accent',
          visual_details: 'Close insert on the black speakerphone blinking amber.',
          blocking_anchor: 'SPEAKERPHONE',
          camera: { shot_type: 'INSERT', camera_movement: 'static', angle: 'close_up_detail' },
          target_duration_seconds: 3,
        },
        {
          shot_id: 'shot_045',
          beat: 'ep01_ch03_beat_1',
          subject: 'BENNETT_BRENNAN',
          visual_details: 'Bennett thumbs the speakerphone dark.',
          blocking_anchor: 'BENNETT_BRENNAN',
          camera: { shot_type: 'CU', camera_movement: 'static', angle: 'eye_level' },
          target_duration_seconds: 3,
        },
        {
          shot_id: 'shot_046',
          beat: 'ep01_ch03_beat_1',
          subject: 'BENNETT_BRENNAN',
          dramatic_role: 'reaction',
          visual_details: 'Silent closing hold on Bennett.',
          blocking_anchor: 'BENNETT_BRENNAN',
          camera: { shot_type: 'CU', camera_movement: 'static', angle: 'eye_level' },
          target_duration_seconds: 2.5,
        },
      ],
    };

    const merged = (director as any).mergeDirectedScene(originalScene, directedResult);

    expect(merged.shots).toHaveLength(7);
    expect(merged.shots[0].shot_type).toBe('WS');
    expect(merged.shots[0].subject).toBe('room.center');
    expect(merged.shots[0].dialogue).toBeUndefined();

    expect(merged.shots[1].subject).toBe('SIMONE_LOMBARDI');
    expect(merged.shots[1].dialogue?.speaker_id).toBe('SIMONE_LOMBARDI');
    expect(merged.shots[1].dialogue?.text).toContain('thirty-year vintage');

    expect(merged.shots[2].subject).toBe('HANNAH_HALVORSEN');
    expect(merged.shots[2].dialogue?.speaker_id).toBe('HANNAH_HALVORSEN');

    expect(merged.shots[3].subject).toBe('BENNETT_BRENNAN');
    expect(merged.shots[3].dialogue?.speaker_id).toBe('BENNETT_BRENNAN');
    expect(merged.shots[3].dialogue?.text).toBe('Set it on the tray.');

    expect(merged.shots[4].subject).toBe('SPEAKERPHONE');
    expect(merged.shots[4].shot_type).toBe('INSERT');
    expect(merged.shots[4].dialogue?.speaker_id).toBe('THE_CALLER');
    expect(merged.shots[4].dialogue?.off_screen).toBe(true);

    expect(merged.shots[5].subject).toBe('BENNETT_BRENNAN');
    expect(merged.shots[5].dialogue?.speaker_id).toBe('BENNETT_BRENNAN');
    expect(merged.shots[5].dialogue?.text).toBe('Pour what is open.');

    expect(merged.shots[6].dialogue).toBeUndefined();
  });

  it('splices a missing dialogue shot chronologically instead of overwriting establishing or wrong-speaker shots', () => {
    const director = new DramaticDirector({ generateObject: async () => ({}) } as any, VideoType.MOVIE);

    const originalScene: any = {
      scene_id: 'scene_03',
      location_id: 'penthouse_suite',
      situational_setup: 'Penthouse suite',
      shots: [
        {
          shot_id: 'shot_001',
          beat: 'b1',
          shot_type: 'WS',
          subject: 'room.center',
          dramatic_role: 'establishing',
          visual_details: 'Wide master of the suite.',
          blocking_anchor: 'room.center',
          camera: { shot_type: 'WS', camera_movement: 'static', angle: 'eye_level' },
          target_duration_seconds: 3,
        },
        {
          shot_id: 'shot_002',
          beat: 'b1',
          shot_type: 'MCU',
          subject: 'HANNAH',
          visual_details: 'Hannah speaks calmly.',
          blocking_anchor: 'HANNAH',
          camera: { shot_type: 'MCU', camera_movement: 'static', angle: 'eye_level' },
          dialogue: { speaker_id: 'HANNAH', text: 'Leave the deed shut.', emotion: 'calm' },
          target_duration_seconds: 3,
        },
        {
          shot_id: 'shot_003',
          beat: 'b1',
          shot_type: 'CU',
          subject: 'BENNETT',
          visual_details: 'Bennett answers sharply.',
          blocking_anchor: 'BENNETT',
          camera: { shot_type: 'CU', camera_movement: 'static', angle: 'eye_level' },
          dialogue: { speaker_id: 'BENNETT', text: 'I run this wing.', emotion: 'angry' },
          target_duration_seconds: 3,
        },
      ],
    };

    // Directed output dropped shot_002 (HANNAH) entirely
    const directedResult: any = {
      scene_id: 'scene_03',
      location_id: 'penthouse_suite',
      situational_setup: 'Penthouse suite',
      shots: [
        {
          shot_id: 'shot_001',
          beat: 'b1',
          subject: 'room.center',
          dramatic_role: 'establishing',
          visual_details: 'Wide master of the suite.',
          blocking_anchor: 'room.center',
          camera: { shot_type: 'WS', camera_movement: 'static', angle: 'eye_level' },
          target_duration_seconds: 3,
        },
        {
          shot_id: 'shot_003',
          beat: 'b1',
          subject: 'BENNETT',
          visual_details: 'Bennett answers sharply.',
          blocking_anchor: 'BENNETT',
          camera: { shot_type: 'CU', camera_movement: 'static', angle: 'eye_level' },
          dialogue: { speaker_id: 'BENNETT', text: 'I run this wing.', emotion: 'angry' },
          target_duration_seconds: 3,
        },
      ],
    };

    const merged = (director as any).mergeDirectedScene(originalScene, directedResult);

    expect(merged.shots).toHaveLength(3);
    expect(merged.shots[0].shot_id).toBe('shot_001');
    expect(merged.shots[0].dialogue).toBeUndefined();
    expect(merged.shots[1].subject).toBe('HANNAH');
    expect(merged.shots[1].dialogue?.speaker_id).toBe('HANNAH');
    expect(merged.shots[1].dialogue?.text).toBe('Leave the deed shut.');
    expect(merged.shots[2].subject).toBe('BENNETT');
    expect(merged.shots[2].dialogue?.text).toBe('I run this wing.');
  });
});

