import { describe, it, expect } from 'vitest';
import { MovieSequenceSchema } from '../src/schemas/movie-document';
import { SpielbergAnalysisSchema } from '../src/pipeline/dramatic-director';

describe('Spielberg 10-Step Process Integration', () => {
  const validSpielbergAnalysis = {
    emotional_turn: {
      beat_id: 'beat_3_realization',
      description: 'Sarah realizes Mark has already signed the agreement without her knowledge.',
      convergence_composition: 'Extreme push-in on Sarah face as she drops the document.',
    },
    conventional_compositions: [
      { composition_type: 'master', subject: 'executive_desk', purpose: 'Establish spatial relationship across desk' },
      { composition_type: 'single_a', subject: 'SARAH', purpose: 'Capture Sarah confrontation' },
      { composition_type: 'single_b', subject: 'MARK', purpose: 'Capture Mark evasion' },
      { composition_type: 'insert', subject: 'CONTRACT', purpose: 'Show signed signature line' },
      { composition_type: 'reaction', subject: 'SARAH', purpose: 'Hold reaction at emotional turn' },
    ],
    geography: {
      target_object: 'CONTRACT',
      character_screen_sides: [
        { character_id: 'SARAH', screen_side: 'left', reason: 'Seeking truth, approaching from doorway' },
        { character_id: 'MARK', screen_side: 'right', reason: 'Position of authority behind desk' },
      ],
      frames_within_frames: ['exec_office_doorway', 'glass_partition'],
      depth_planes: ['Foreground: coffee cup', 'Midground: desk and Mark', 'Background: city window'],
    },
    sustained_take_beats: ['beat_3_realization'],
    reveal_design: {
      has_reveal: true,
      reaction_before_object: 'Hold 3 seconds on Sarah widening eyes before cutting to contract signature',
      planted_insert: 'Pen resting on desk beside document early in shot 1',
    },
  };

  it('should validate a correct SpielbergAnalysis object', () => {
    const result = SpielbergAnalysisSchema.safeParse(validSpielbergAnalysis);
    expect(result.success).toBe(true);
  });

  it('should validate a MovieSequence with spielberg_analysis, actor_motivation, and sustained_take fields', () => {
    const validMovieSequence = {
      movie_id: '550e8400-e29b-41d4-a716-446655440000',
      metadata: {
        title: 'The Director Test',
        global_style: 'Cinematic drama',
      },
      characters: [
        { id: 'SARAH', dna_prompt: 'Young associate', voice_ref_wav: 'voices/sarah.wav' },
        { id: 'MARK', dna_prompt: 'Senior partner', voice_ref_wav: 'voices/mark.wav' },
      ],
      locations: [
        { id: 'loc_office', location_prompt: 'Executive office' },
      ],
      scenes: [
        {
          scene_id: 'scene_1',
          location_id: 'loc_office',
          situational_setup: 'Sarah confronts Mark in his executive office.',
          spielberg_analysis: validSpielbergAnalysis,
          shots: [
            {
              shot_id: 'shot_01',
              visual_details: 'Sarah enters office, camera dollies in as Mark stands.',
              camera: {
                shot_type: 'MS',
                focal_length_mm: 35,
                aperture: 'f/2.8',
                camera_movement: 'Dolly In',
                angle: 'frontal',
              },
              blocking_anchor: 'exec_desk',
              actor_motivation: 'Mark stands from chair triggering camera boom up',
              sustained_take: true,
              target_duration_seconds: 4,
            },
          ],
        },
      ],
    };

    const result = MovieSequenceSchema.safeParse(validMovieSequence);
    expect(result.success).toBe(true);
    if (result.success) {
      const scene = result.data.scenes[0];
      expect(scene.spielberg_analysis?.emotional_turn.beat_id).toBe('beat_3_realization');
      expect(scene.shots[0].actor_motivation).toBe('Mark stands from chair triggering camera boom up');
      expect(scene.shots[0].sustained_take).toBe(true);
    }
  });

  it('should validate character acting fields inside MovieSequence characters', () => {
    const movieWithActing = {
      movie_id: '550e8400-e29b-41d4-a716-446655440001',
      metadata: {
        title: 'The Acting Test',
        global_style: 'Cinematic drama',
      },
      characters: [
        {
          id: 'SARAH',
          dna_prompt: 'Young associate with sharp gaze',
          voice_ref_wav: 'voices/sarah.wav',
          voice_profile: 'Crisp, measured soprano with tight diction',
          engine: 'Needs to uncover the truth before the audit deadline',
          tics: 'Checks watch when cornered; goes dead still when lied to',
          mask_crack: 'However, when Mark threatens her license, her composed posture breaks into rapid breathing',
          gait: 'Determined executive stride',
          business_default: 'Reviewing printed audit documents',
          softening_target: 'Her mentor photo',
          acting_profile: 'Character acting as SARAH. Engine: Needs truth.',
        },
      ],
      locations: [
        { id: 'loc_office', location_prompt: 'Executive office' },
      ],
      scenes: [],
    };

    const result = MovieSequenceSchema.safeParse(movieWithActing);
    expect(result.success).toBe(true);
    if (result.success) {
      const char = result.data.characters[0];
      expect(char.voice_profile).toBe('Crisp, measured soprano with tight diction');
      expect(char.engine).toBe('Needs to uncover the truth before the audit deadline');
      expect(char.tics).toContain('Checks watch');
      expect(char.mask_crack).toContain('rapid breathing');
      expect(char.business_default).toBe('Reviewing printed audit documents');
    }
  });
});
