import { describe, it, expect } from 'vitest';
import { ScriptValidator, ValidationResult } from '../src/utils/script-validator';
import { MovieSequence } from '../src/schemas/movie-document';

/**
 * Builds a minimal valid MovieSequence for testing.
 * Override specific fields via the `overrides` parameter.
 */
function makeSequence(overrides: Partial<MovieSequence> = {}): MovieSequence {
  return {
    movie_id: 'test-movie',
    metadata: { title: 'Test Movie', global_style: 'Cinematic' },
    characters: [
      { id: 'SARAH', dna_prompt: 'Young woman', voice_ref_wav: 'voices/sarah.wav' },
      { id: 'MARK', dna_prompt: 'Middle-aged man', voice_ref_wav: 'voices/mark.wav' }
    ],
    locations: [
      { id: 'RESTAURANT', location_prompt: 'Upscale restaurant' }
    ],
    scenes: [{
      scene_id: 'scene_1',
      location_id: 'RESTAURANT',
      situational_setup: 'Two people at a table.',
      shots: [
        {
          shot_id: 'shot_1',
          visual_details: 'Wide establishing shot of the restaurant.',
          cinematic_look: 'Warm cinematic',
          camera: { shot_type: 'Wide Shot', focal_length: '35mm', aperture: 'f/4', camera_movement: 'Static', angle: 'Eye Level' },
          blocking_anchor: 'table_1',
          target_duration_seconds: 3
        },
        {
          shot_id: 'shot_2',
          visual_details: 'MCU of Sarah speaking.',
          cinematic_look: 'Warm cinematic',
          camera: { shot_type: 'Medium Close-up', focal_length: '50mm', aperture: 'f/2.8', camera_movement: 'Static', angle: 'Eye Level' },
          blocking_anchor: 'SARAH',
          dialogue: { speaker_id: 'SARAH', text: 'Hello, Mark.', emotion: 'warm' },
          target_duration_seconds: 4
        },
        {
          shot_id: 'shot_3',
          visual_details: 'MCU of Mark responding.',
          cinematic_look: 'Warm cinematic',
          camera: { shot_type: 'Medium Close-up', focal_length: '50mm', aperture: 'f/2.8', camera_movement: 'Static', angle: 'Eye Level' },
          blocking_anchor: 'MARK',
          dialogue: { speaker_id: 'MARK', text: 'Good evening, Sarah.', emotion: 'gentle' },
          target_duration_seconds: 4
        }
      ]
    }],
    ...overrides
  };
}

describe('ScriptValidator', () => {
  const validator = new ScriptValidator();

  // --- DIALOGUE COMPLETENESS ---

  describe('Dialogue Completeness', () => {
    it('should pass when all expected dialogues are present', () => {
      const seq = makeSequence();
      const expected = new Map([
        ['scene_1', [
          { speaker: 'SARAH', text: 'Hello, Mark.' },
          { speaker: 'MARK', text: 'Good evening, Sarah.' }
        ]]
      ]);
      const result = validator.validate(seq, expected);
      const dialogueIssues = result.issues.filter(i => i.rule === 'DIALOGUE_COMPLETENESS');
      expect(dialogueIssues).toHaveLength(0);
    });

    it('should report error when a dialogue line is missing', () => {
      const seq = makeSequence();
      const expected = new Map([
        ['scene_1', [
          { speaker: 'SARAH', text: 'Hello, Mark.' },
          { speaker: 'MARK', text: 'Good evening, Sarah.' },
          { speaker: 'SARAH', text: 'How have you been?' }
        ]]
      ]);
      const result = validator.validate(seq, expected);
      const dialogueIssues = result.issues.filter(i => i.rule === 'DIALOGUE_COMPLETENESS');
      expect(dialogueIssues).toHaveLength(1);
      expect(dialogueIssues[0].severity).toBe('error');
      expect(dialogueIssues[0].message).toContain('How have you been');
    });

    it('should match dialogue with minor punctuation differences (fuzzy)', () => {
      const seq = makeSequence();
      // Expected without period, shot has period
      const expected = new Map([
        ['scene_1', [
          { speaker: 'SARAH', text: 'Hello Mark' },
          { speaker: 'MARK', text: 'Good evening Sarah' }
        ]]
      ]);
      const result = validator.validate(seq, expected);
      const dialogueIssues = result.issues.filter(i => i.rule === 'DIALOGUE_COMPLETENESS');
      expect(dialogueIssues).toHaveLength(0);
    });

    it('should match speaker IDs with special characters (# vs _)', () => {
      const seq = makeSequence({
        characters: [
          { id: 'FISHERMAN_1', dna_prompt: 'Old fisherman', voice_ref_wav: 'voices/fish1.wav' }
        ]
      });
      seq.scenes[0].shots = [{
        shot_id: 'shot_1',
        visual_details: 'Wide shot of the boat.',
        cinematic_look: 'Nautical',
        camera: { shot_type: 'Wide Shot', focal_length: '35mm', aperture: 'f/4', camera_movement: 'Static', angle: 'Eye Level' },
        blocking_anchor: 'boat',
        target_duration_seconds: 3
      }, {
        shot_id: 'shot_2',
        visual_details: 'MCU of fisherman.',
        cinematic_look: 'Nautical',
        camera: { shot_type: 'Medium Close-up', focal_length: '50mm', aperture: 'f/2.8', camera_movement: 'Static', angle: 'Eye Level' },
        blocking_anchor: 'FISHERMAN_1',
        dialogue: { speaker_id: 'FISHERMAN_1', text: 'Nothing but you, the boat, and the sea.', emotion: 'content' },
        target_duration_seconds: 5
      }];
      // Fountain parser extracts "FISHERMAN #1" — should still match "FISHERMAN_1" in the shot
      const expected = new Map([
        ['scene_1', [
          { speaker: 'FISHERMAN #1', text: 'Nothing but you, the boat, and the sea.' }
        ]]
      ]);
      const result = validator.validate(seq, expected);
      const dialogueIssues = result.issues.filter(i => i.rule === 'DIALOGUE_COMPLETENESS');
      expect(dialogueIssues).toHaveLength(0);
    });
  });

  // --- ESTABLISHING SHOT ---

  describe('Establishing Shot', () => {
    it('should pass when scene opens with a Wide Shot', () => {
      const seq = makeSequence();
      const result = validator.validate(seq);
      const estIssues = result.issues.filter(i => i.rule === 'ESTABLISHING_SHOT');
      expect(estIssues).toHaveLength(0);
    });

    it('should warn when scene opens with MCU', () => {
      const seq = makeSequence();
      seq.scenes[0].shots[0].camera.shot_type = 'Medium Close-up';
      const result = validator.validate(seq);
      const estIssues = result.issues.filter(i => i.rule === 'ESTABLISHING_SHOT');
      expect(estIssues).toHaveLength(1);
      expect(estIssues[0].severity).toBe('warning');
      expect(estIssues[0].message).toContain('MCU');
    });
  });

  // --- ID CROSS-REFERENCE ---

  describe('ID Cross-Reference', () => {
    it('should pass when all IDs match declared entities', () => {
      const seq = makeSequence();
      const result = validator.validate(seq);
      const idIssues = result.issues.filter(i => i.rule === 'ID_CROSS_REF');
      expect(idIssues).toHaveLength(0);
    });

    it('should report error for orphan dialogue speaker_id', () => {
      const seq = makeSequence();
      seq.scenes[0].shots[1].dialogue = {
        speaker_id: 'GHOST',
        text: 'I should not exist.',
        emotion: 'spooky'
      };
      const result = validator.validate(seq);
      const idIssues = result.issues.filter(i => i.rule === 'ID_CROSS_REF');
      expect(idIssues.some(i => i.message.includes('GHOST'))).toBe(true);
      expect(idIssues[0].severity).toBe('error');
    });

    it('should report error for orphan location_id', () => {
      const seq = makeSequence();
      seq.scenes[0].location_id = 'MARS';
      const result = validator.validate(seq);
      const idIssues = result.issues.filter(i => i.rule === 'ID_CROSS_REF');
      expect(idIssues.some(i => i.message.includes('MARS'))).toBe(true);
      expect(idIssues[0].severity).toBe('error');
    });
  });

  // --- SHOT VARIETY ---

  describe('Shot Variety', () => {
    it('should pass with diverse shot types', () => {
      const seq = makeSequence();
      // Default fixture has WS, MCU, MCU (only 2 consecutive) — should pass
      const result = validator.validate(seq);
      const varietyIssues = result.issues.filter(i => i.rule === 'SHOT_VARIETY');
      expect(varietyIssues).toHaveLength(0);
    });

    it('should warn on 3+ consecutive identical shot types', () => {
      const seq = makeSequence();
      // Add a third MCU shot, but on MARK so it is different subjects (SARAH, MARK, MARK - wait, let's look at makeSequence default:
      // shot 1: WS (no subject)
      // shot 2: MCU (SARAH)
      // shot 3: MCU (MARK)
      // Let's add a fourth MCU on ALICE to make 3 consecutive MCUs but with different subjects)
      seq.scenes[0].shots.push({
        shot_id: 'shot_4',
        visual_details: 'Another MCU.',
        cinematic_look: 'Warm cinematic',
        camera: { shot_type: 'Medium Close-up', focal_length: '50mm', aperture: 'f/2.8', camera_movement: 'Static', angle: 'Eye Level' },
        blocking_anchor: 'ALICE', // different subject
        target_duration_seconds: 3
      });
      const result = validator.validate(seq);
      const varietyIssues = result.issues.filter(i => i.rule === 'SHOT_VARIETY');
      expect(varietyIssues).toHaveLength(1);
      expect(varietyIssues[0].severity).toBe('warning');
      expect(varietyIssues[0].message).toContain('MCU');

      // It should NOT be an error because they are different subjects
      const sameSubjectErrors = result.issues.filter(i => i.rule === 'SHOT_VARIETY_SAME_SUBJECT');
      expect(sameSubjectErrors).toHaveLength(0);
    });

    it('should report error on 3+ consecutive identical shot types of the SAME character', () => {
      const seq = makeSequence();
      // Change shot 3 to also be on SARAH
      seq.scenes[0].shots[2].blocking_anchor = 'SARAH';
      seq.scenes[0].shots[2].dialogue = { speaker_id: 'SARAH', text: 'Where is it?', emotion: 'tense' };

      // Add a third MCU on SARAH
      seq.scenes[0].shots.push({
        shot_id: 'shot_4',
        visual_details: 'Sarah stares silently.',
        cinematic_look: 'Warm cinematic',
        camera: { shot_type: 'Medium Close-up', focal_length: '50mm', aperture: 'f/2.8', camera_movement: 'Static', angle: 'Eye Level' },
        blocking_anchor: 'SARAH',
        target_duration_seconds: 3
      });

      const result = validator.validate(seq);
      const sameSubjectErrors = result.issues.filter(i => i.rule === 'SHOT_VARIETY_SAME_SUBJECT');
      expect(sameSubjectErrors).toHaveLength(1);
      expect(sameSubjectErrors[0].severity).toBe('error');
      expect(sameSubjectErrors[0].message).toContain('consecutive MCU shots of the same character "SARAH"');
    });
  });

  // --- RELATIONAL BLOCKING SUBJECTS ---

  describe('Relational Blocking Subject Validation', () => {
    it('should pass when all subjects reference declared actors', () => {
      const seq = makeSequence();
      (seq.scenes[0] as any).relational_blocking = {
        scene_id: 'scene_1',
        room: { size_m: [10, 10, 3], wall_anchors: { north: [], south: [], east: [], west: [] }, loc_tag: 'restaurant' },
        furniture: [],
        actors: [
          { id: 'SARAH', posture: 'seated_at_table', seated_on: 'chair_1', table: 'table_1' },
          { id: 'MARK', posture: 'seated_at_table', seated_on: 'chair_2', table: 'table_1' }
        ],
        hand_props: [],
        lighting: [],
        shots: [
          { shot_id: 'shot_1', shot_type: 'WS', subject: 'SARAH', framing: 'full_body', angle: 'frontal', height: 'eye_level' },
          { shot_id: 'shot_2', shot_type: 'MCU', subject: 'SARAH', framing: 'head_and_shoulders', angle: 'frontal', height: 'eye_level',
            dialogue: { speaker_id: 'SARAH', text: 'Hello, Mark.', emotion: 'warm' } }
        ]
      };
      const result = validator.validate(seq);
      const rbIssues = result.issues.filter(i => i.rule === 'RB_SUBJECT');
      expect(rbIssues).toHaveLength(0);
    });

    it('should report error when person-centric shot subject is not in actors', () => {
      const seq = makeSequence();
      (seq.scenes[0] as any).relational_blocking = {
        scene_id: 'scene_1',
        room: { size_m: [10, 10, 3], wall_anchors: { north: [], south: [], east: [], west: [] }, loc_tag: 'restaurant' },
        furniture: [],
        actors: [
          { id: 'SARAH', posture: 'standing', anchor: 'room.center' }
        ],
        hand_props: [],
        lighting: [],
        shots: [
          { shot_id: 'shot_1', shot_type: 'MCU', subject: 'GHOST', framing: 'head_and_shoulders', angle: 'frontal', height: 'eye_level' }
        ]
      };
      const result = validator.validate(seq);
      const rbIssues = result.issues.filter(i => i.rule === 'RB_SUBJECT');
      expect(rbIssues).toHaveLength(1);
      expect(rbIssues[0].severity).toBe('error');
      expect(rbIssues[0].message).toContain('GHOST');
    });

    it('should allow non-actor subjects for INSERT shots (props, furniture, locations)', () => {
      const seq = makeSequence();
      (seq.scenes[0] as any).relational_blocking = {
        scene_id: 'scene_1',
        room: { size_m: [10, 10, 3], wall_anchors: { north: [], south: [], east: [], west: [] }, loc_tag: 'restaurant' },
        furniture: [],
        actors: [
          { id: 'SARAH', posture: 'standing', anchor: 'room.center' }
        ],
        hand_props: [],
        lighting: [],
        shots: [
          { shot_id: 'shot_1', shot_type: 'INSERT', subject: 'envelope_sarah', framing: 'head_and_shoulders', angle: 'frontal', height: 'eye_level' },
          { shot_id: 'shot_2', shot_type: 'WS', subject: 'room.center', framing: 'full_body', angle: 'frontal', height: 'eye_level' },
          { shot_id: 'shot_3', shot_type: 'POV', subject: 'raft_structure', framing: 'full_body', angle: 'frontal', height: 'eye_level' }
        ]
      };
      const result = validator.validate(seq);
      const rbIssues = result.issues.filter(i => i.rule === 'RB_SUBJECT');
      expect(rbIssues).toHaveLength(0);
    });

    it('should allow declared props and furniture as shot subjects', () => {
      const seq = makeSequence();
      (seq.scenes[0] as any).relational_blocking = {
        scene_id: 'scene_1',
        room: { size_m: [10, 10, 3], wall_anchors: { north: [], south: [], east: [], west: [] }, loc_tag: 'restaurant' },
        furniture: [
          { id: 'throw_pillow_1', asset: 'pillow', anchor: 'room.center' }
        ],
        actors: [
          { id: 'SARAH', posture: 'standing', anchor: 'room.center' }
        ],
        hand_props: [
          { id: 'trench_coat_1', asset: 'coat', on: 'room.center' }
        ],
        lighting: [],
        shots: [
          { shot_id: 'shot_1', shot_type: 'MCU', subject: 'throw_pillow_1', framing: 'close_up', angle: 'frontal', height: 'eye_level' },
          { shot_id: 'shot_2', shot_type: 'CU', subject: 'trench_coat_1', framing: 'close_up', angle: 'frontal', height: 'eye_level' }
        ]
      };
      const result = validator.validate(seq);
      const rbIssues = result.issues.filter(i => i.rule === 'RB_SUBJECT');
      expect(rbIssues).toHaveLength(0);
    });

    it('should warn when dialogue speaker differs from camera subject (non-OTS)', () => {
      const seq = makeSequence();
      (seq.scenes[0] as any).relational_blocking = {
        scene_id: 'scene_1',
        room: { size_m: [10, 10, 3], wall_anchors: { north: [], south: [], east: [], west: [] }, loc_tag: 'restaurant' },
        furniture: [],
        actors: [
          { id: 'SARAH', posture: 'standing', anchor: 'room.center' },
          { id: 'MARK', posture: 'standing', anchor: 'room.wall_N' }
        ],
        hand_props: [],
        lighting: [],
        shots: [
          // Camera on MARK but SARAH is speaking — audience can't see the speaker
          { shot_id: 'shot_2', shot_type: 'MCU', subject: 'MARK', framing: 'head_and_shoulders', angle: 'frontal', height: 'eye_level',
            dialogue: { speaker_id: 'SARAH', text: 'Hello, Mark.', emotion: 'warm' } }
        ]
      };
      const result = validator.validate(seq);
      const visIssues = result.issues.filter(i => i.rule === 'RB_SPEAKER_VISIBILITY');
      expect(visIssues).toHaveLength(1);
      expect(visIssues[0].severity).toBe('warning');
    });
  });

  // --- EMOTIONAL CONTINUITY ---

  describe('Emotional Continuity', () => {
    it('should pass when character expressions are clean and neutral', () => {
      const seq = makeSequence();
      const result = validator.validate(seq);
      const emotionalIssues = result.issues.filter(i => i.rule === 'EMOTIONAL_CONTINUITY');
      expect(emotionalIssues).toHaveLength(0);
    });

    it('should warn when a character displays crying in only a single isolated shot', () => {
      const seq = makeSequence();
      // Add isolated "crying" to shot 2
      seq.scenes[0].shots[1].visual_details = 'MCU of Sarah speaking, crying and showing tears.';
      const result = validator.validate(seq);
      const emotionalIssues = result.issues.filter(i => i.rule === 'EMOTIONAL_CONTINUITY');
      expect(emotionalIssues).toHaveLength(2); // One for "crying", one for "tears"
      expect(emotionalIssues[0].severity).toBe('warning');
      expect(emotionalIssues[0].message).toContain('highly transient emotion');
    });

    it('should pass when a character\'s crying expression is sustained across multiple shots', () => {
      const seq = makeSequence();
      // Sustain "crying" in both shots covering Sarah, resolving to SARAH
      seq.scenes[0].shots[1].visual_details = 'MCU of Sarah crying.';
      seq.scenes[0].shots[2].visual_details = 'Wide shot of the room, Sarah is still crying.';
      // Change dialogue speaker to SARAH on shot_3 as well so it maps to the same character
      seq.scenes[0].shots[2].dialogue = { speaker_id: 'SARAH', text: 'Good evening, Sarah.', emotion: 'crying' };
      const result = validator.validate(seq);
      const emotionalIssues = result.issues.filter(i => i.rule === 'EMOTIONAL_CONTINUITY');
      expect(emotionalIssues).toHaveLength(0);
    });
  });

  // --- OVERALL VALID FLAG ---

  describe('Overall Validation Result', () => {
    it('should be valid when no errors exist (warnings are ok)', () => {
      const seq = makeSequence();
      const result = validator.validate(seq);
      expect(result.valid).toBe(true);
    });

    it('should be invalid when errors exist', () => {
      const seq = makeSequence();
      seq.scenes[0].location_id = 'NONEXISTENT';
      const result = validator.validate(seq);
      expect(result.valid).toBe(false);
    });
  });
});
