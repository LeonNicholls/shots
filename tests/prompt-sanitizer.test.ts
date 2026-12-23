import { describe, it, expect, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';

import { PromptSanitizer } from '../src/utils/prompt-sanitizer';

describe('Prompt Sanitizer for Off-Screen Characters', () => {
  let orchestrator: Orchestrator;

  beforeEach(() => {
    orchestrator = new Orchestrator(
      {} as any,
      {} as any,
      {} as any,
      {} as any,
      '/tmp/output',
      {} as any
    );
  });

  describe('sanitizeVisualDetailsForOffScreenCharacters', () => {
    it('should pass through text unchanged if there are no off-screen variants', () => {
      const details = 'Eleanor Vance stands immediately. She looks at Finch.';
      const variants = new Map<string, 'male' | 'female'>();
      const result = (orchestrator as any).sanitizeVisualDetailsForOffScreenCharacters(details, variants);
      expect(result).toBe(details);
    });

    it('should filter out direct actions of off-screen characters', () => {
      const details = 'Eleanor Vance stands immediately. Arthur Pendleton is seen sitting down in the background. She looks at him.';
      // Arthur Pendleton is off-screen male
      const variants = new Map<string, 'male' | 'female'>([
        ['arthur pendleton', 'male'],
        ['arthur', 'male'],
        ['pendleton', 'male']
      ]);
      const result = (orchestrator as any).sanitizeVisualDetailsForOffScreenCharacters(details, variants);
      expect(result).toBe('Eleanor Vance stands immediately. She looks at him.');
    });

    it('should filter out actions starting with transition phrases', () => {
      const details = 'Eleanor Vance stands immediately. In the background, Arthur Pendleton sits back down.';
      const variants = new Map<string, 'male' | 'female'>([
        ['arthur pendleton', 'male']
      ]);
      const result = (orchestrator as any).sanitizeVisualDetailsForOffScreenCharacters(details, variants);
      expect(result).toBe('Eleanor Vance stands immediately.');
    });

    it('should handle pronoun propagation for filtered characters', () => {
      const details = 'Eleanor Vance stands. Arthur Pendleton sits. He sighs. She looks at him.';
      const variants = new Map<string, 'male' | 'female'>([
        ['arthur pendleton', 'male'],
        ['arthur', 'male'],
        ['pendleton', 'male']
      ]);
      const result = (orchestrator as any).sanitizeVisualDetailsForOffScreenCharacters(details, variants);
      expect(result).toBe('Eleanor Vance stands. She looks at him.');
    });

    it('should not filter pronoun if the last filtered gender does not match', () => {
      const details = 'Eleanor Vance stands. Arthur Pendleton sits. She sighs.';
      const variants = new Map<string, 'male' | 'female'>([
        ['arthur pendleton', 'male']
      ]);
      const result = (orchestrator as any).sanitizeVisualDetailsForOffScreenCharacters(details, variants);
      // "She sighs" should not be filtered because the filtered character (Arthur) was male
      expect(result).toBe('Eleanor Vance stands. She sighs.');
    });
  });

  describe('prepareShotPrompt Name Variant & Ambiguity Resolution Integration', () => {
    it('should derive variants and resolve ambiguities correctly', () => {
      const shot = {
        shot_id: 'shot_1',
        visual_details: 'Eleanor Vance stands. Arthur Pendleton sits back down. Dr. Arlo Finch looks at Eleanor. Leo Vance remains seated.',
        camera: { shot_type: 'MCU' }
      };

      const scene = {
        scene_id: 'scene_1',
        scene_bible: {
          set_id: 'courtroom',
          loc_tag: 'INT. COURTROOM',
          cast: [
            { id: 'ELEANOR_VANCE', wardrobe: 'Sharp blazer' },
            { id: 'LEO_VANCE', wardrobe: 'Oversized suit' },
            { id: 'DISTRICT_ATTORNEY_ARTHUR_PENDLETON', wardrobe: 'Navy suit' },
            { id: 'DR_ARLO_FINCH', wardrobe: 'Tweed jacket' }
          ],
          wall_anchors: {}
        }
      };

      const sequence = {
        movie_id: 'movie_1',
        characters: [
          { id: 'ELEANOR_VANCE', dna_prompt: 'Eleanor Vance is a sharp woman wearing a blazer' },
          { id: 'LEO_VANCE', dna_prompt: 'Leo Vance is a young pale male' },
          { id: 'DISTRICT_ATTORNEY_ARTHUR_PENDLETON', dna_prompt: 'Arthur Pendleton is an immaculate male DA' },
          { id: 'DR_ARLO_FINCH', dna_prompt: 'Arlo Finch is a rumpled doctor male' }
        ]
      };

      // Shot metadata indicates Eleanor Vance and Leo Vance are in frame.
      // Arthur Pendleton and Arlo Finch are off-screen.
      const shotMeta = {
        characters_in_frame: [
          { character_id: 'ELEANOR_VANCE' },
          { character_id: 'LEO_VANCE' }
        ]
      };

      // Mock loadShotMetadataSync to return our custom shotMeta
      (orchestrator as any).loadShotMetadataSync = () => shotMeta;

      const prompt = (orchestrator as any).prepareShotPrompt(shot, scene, sequence);

      // 1. Arthur Pendleton (off-screen) should be filtered out
      expect(prompt).not.toContain('Arthur Pendleton sits back down');

      // 2. Arlo Finch (off-screen) should be filtered out
      expect(prompt).not.toContain('Dr. Arlo Finch looks at Eleanor');

      // 3. Eleanor Vance (on-screen) must be preserved
      expect(prompt).toContain('Eleanor Vance stands');

      // 4. Leo Vance (on-screen) must be preserved
      expect(prompt).toContain('Leo Vance remains seated');
    });
  });

  describe('prepareShotPrompt 3-Wall Visibility Integration', () => {
    it('should correctly format and include 3 visible walls in the perspective instruction', () => {
      const shot = {
        shot_id: 'shot_1',
        visual_details: 'Wide master shot.',
        camera: { shot_type: 'WS' }
      };

      const scene = {
        scene_id: 'scene_1',
        scene_bible: {
          set_id: 'courtroom',
          loc_tag: 'INT. COURTROOM',
          cast: [],
          wall_anchors: {
            north: ['judge bench'],
            west: ['defense table'],
            east: ['jury box']
          }
        }
      };

      const sequence = {
        movie_id: 'movie_1',
        characters: []
      };

      // Mock shotMeta indicating 3 walls are visible
      const shotMeta = {
        background_anchor_paths: {
          dominant_wall_dir: 'north',
          secondary_wall_dir: 'west',
          tertiary_wall_dir: 'east'
        }
      };

      (orchestrator as any).loadShotMetadataSync = () => shotMeta;

      const prompt = (orchestrator as any).prepareShotPrompt(shot, scene, sequence);

      // Verify prompt contains all three wall descriptions mapped correctly
      expect(prompt).toContain('[BACKGROUND PERSPECTIVE] featuring: left side of the background: defense table; center of the background: judge bench; right side of the background: jury box.');
    });
  });

  describe('prepareShotPrompt Dynamic Postures Integration', () => {
    it('should read dynamic postures from characters_in_frame in shotMeta', () => {
      const shot = {
        shot_id: 'shot_1',
        visual_details: 'Finch is standing.',
        camera: { shot_type: 'CU' }
      };

      const scene = {
        scene_id: 'scene_1',
        scene_bible: {
          set_id: 'courtroom',
          loc_tag: 'INT. COURTROOM',
          cast: [
            { id: 'DR_ARLO_FINCH', wardrobe: 'Tweed jacket', posture: 'seated' }
          ],
          wall_anchors: {}
        }
      };

      const sequence = {
        movie_id: 'movie_1',
        characters: [
          { id: 'DR_ARLO_FINCH', dna_prompt: 'Finch DNA' }
        ]
      };

      // Mock shotMeta indicating Finch is standing in this shot
      const shotMeta = {
        characters_in_frame: [
          { character_id: 'DR_ARLO_FINCH', posture: 'standing' }
        ]
      };

      (orchestrator as any).loadShotMetadataSync = () => shotMeta;

      const prompt = (orchestrator as any).prepareShotPrompt(shot, scene, sequence);

      // Verify the posture in CAST_FIXED is updated to "standing" instead of static "seated"
      expect(prompt).toContain('Posture: standing');
    });
  });

  describe('prepareShotPrompt Enhanced Seating Postures Integration', () => {
    it('should enhance seated postures with specific courtroom layout locations', () => {
      const shot = {
        shot_id: 'shot_1',
        visual_details: 'Finch is seated.',
        camera: { shot_type: 'CU' }
      };

      const scene = {
        scene_id: 'scene_1',
        scene_bible: {
          set_id: 'courtroom',
          loc_tag: 'INT. COURTROOM',
          cast: [
            { id: 'DR_ARLO_FINCH', wardrobe: 'Tweed jacket', posture: 'seated' },
            { id: 'JUDGE_MARGARET_VANE', wardrobe: 'Robes', posture: 'sitting' },
            { id: 'ELEANOR_VANCE', wardrobe: 'Blazer', posture: 'seated_at_table' }
          ],
          wall_anchors: {}
        }
      };

      const sequence = {
        movie_id: 'movie_1',
        characters: [
          { id: 'DR_ARLO_FINCH', dna_prompt: 'Finch DNA' },
          { id: 'JUDGE_MARGARET_VANE', dna_prompt: 'Judge DNA' },
          { id: 'ELEANOR_VANCE', dna_prompt: 'Eleanor DNA' }
        ]
      };

      // Mock shotMeta with standing_set_id and character slots mapping
      const shotMeta = {
        standing_set_id: 'courtroom_main',
        slots: {
          ACTOR_WITNESS: { character_id: 'DR_ARLO_FINCH' },
          ACTOR_JUDGE: { character_id: 'JUDGE_MARGARET_VANE' },
          ACTOR_LAWYER: { character_id: 'ELEANOR_VANCE' }
        },
        characters_in_frame: [
          { character_id: 'DR_ARLO_FINCH', actor_role: 'ACTOR_WITNESS', posture: 'seated' },
          { character_id: 'JUDGE_MARGARET_VANE', actor_role: 'ACTOR_JUDGE', posture: 'sitting' },
          { character_id: 'ELEANOR_VANCE', actor_role: 'ACTOR_LAWYER', posture: 'seated_at_table' }
        ]
      };

      (orchestrator as any).loadShotMetadataSync = () => shotMeta;

      const prompt = (orchestrator as any).prepareShotPrompt(shot, scene, sequence);

      // Verify the enhanced postures are included in the prompt
      expect(prompt).toContain('Posture: seated in the witness stand');
      expect(prompt).toContain('Posture: seated at the judge\'s bench');
      expect(prompt).toContain('Posture: seated at the defense counsel table');
    });

    it('should support courtroom_witness_stand and handle name variation/punctuation differences', () => {
      const shot = {
        shot_id: 'shot_2',
        visual_details: 'Witness speaks.',
        camera: { shot_type: 'CU' }
      };

      const scene = {
        scene_id: 'scene_2',
        scene_bible: {
          set_id: 'courtroom_witness_stand',
          loc_tag: 'INT. COURTROOM',
          cast: [
            { id: 'DR_ARLO_FINCH', wardrobe: 'Tweed jacket', posture: 'seated' },
            { id: 'ARTHUR_PENDLETON', wardrobe: 'Tailored suit', posture: 'seated_at_table' }
          ],
          wall_anchors: {}
        }
      };

      const sequence = {
        movie_id: 'movie_2',
        characters: [
          { id: 'DR. ARLO FINCH', dna_prompt: 'Finch DNA' },
          { id: 'ARTHUR PENDLETON', dna_prompt: 'Arthur DNA' }
        ]
      };

      // Mock shotMeta with slots containing varying name formatting and punctuation
      const shotMeta = {
        standing_set_id: 'courtroom_witness_stand',
        slots: {
          ACTOR_WITNESS: { character_id: 'DR. ARLO FINCH' },
          ACTOR_LAWYER: { character_id: 'ARTHUR PENDLETON' }
        },
        characters_in_frame: [
          { character_id: 'DR. ARLO FINCH', actor_role: 'ACTOR_WITNESS', posture: 'seated' },
          { character_id: 'ARTHUR PENDLETON', actor_role: 'ACTOR_LAWYER', posture: 'seated_at_table' }
        ]
      };

      (orchestrator as any).loadShotMetadataSync = () => shotMeta;

      const prompt = (orchestrator as any).prepareShotPrompt(shot, scene, sequence);

      // Verify the enhanced postures match even with name differences and target the correct table/stand
      expect(prompt).toContain('Posture: seated in the witness stand');
      expect(prompt).toContain('Posture: seated at the defense counsel table');
    });

    it('should map ACTOR_JUROR to seated in the jury box', () => {
      const shot = {
        shot_id: 'shot_3',
        visual_details: 'Juror reacts.',
        camera: { shot_type: 'CU' }
      };

      const scene = {
        scene_id: 'scene_3',
        scene_bible: {
          set_id: 'courtroom_main',
          loc_tag: 'INT. COURTROOM',
          cast: [
            { id: 'JUROR_01', wardrobe: 'Plain shirt', posture: 'seated' }
          ],
          wall_anchors: {}
        }
      };

      const sequence = {
        movie_id: 'movie_3',
        characters: [
          { id: 'JUROR_01', dna_prompt: 'Juror DNA' }
        ]
      };

      const shotMeta = {
        standing_set_id: 'courtroom_main',
        slots: {
          ACTOR_JUROR_01: { character_id: 'JUROR_01' }
        },
        characters_in_frame: [
          { character_id: 'JUROR_01', actor_role: 'ACTOR_JUROR_01', posture: 'seated' }
        ]
      };

      (orchestrator as any).loadShotMetadataSync = () => shotMeta;

      const prompt = (orchestrator as any).prepareShotPrompt(shot, scene, sequence);

      expect(prompt).toContain('Posture: seated in the jury box');
    });

    it('should cleanly execute prepareVeoVideoPrompt without ReferenceError', () => {
      const shot = {
        shot_id: 'shot_4',
        visual_details: 'Finch is seated.',
        camera: { shot_type: 'CU', camera_movement: 'Pan' }
      };

      const scene = {
        scene_id: 'scene_4',
        scene_bible: {
          set_id: 'courtroom_main',
          loc_tag: 'INT. COURTROOM',
          cast: [
            { id: 'DR_ARLO_FINCH', wardrobe: 'Tweed jacket', posture: 'seated' }
          ],
          wall_anchors: {}
        }
      };

      const sequence = {
        movie_id: 'movie_4',
        characters: [
          { id: 'DR_ARLO_FINCH', dna_prompt: 'Finch DNA' }
        ]
      };

      const shotMeta = {
        standing_set_id: 'courtroom_main',
        slots: {
          ACTOR_WITNESS: { character_id: 'DR_ARLO_FINCH' }
        },
        characters_in_frame: [
          { character_id: 'DR_ARLO_FINCH', actor_role: 'ACTOR_WITNESS', posture: 'seated' }
        ]
      };

      (orchestrator as any).loadShotMetadataSync = () => shotMeta;

      const prompt = (orchestrator as any).prepareVeoVideoPrompt(shot, scene, sequence);

      // Verify prompt was built and contains the posture enhancement
      expect(prompt).toContain('Posture: seated in the witness stand');

      const minimaxPrompt = (orchestrator as any).prepareVeoVideoPrompt(shot, scene, sequence, false, 'minimax-h3');
      expect(minimaxPrompt).toContain('How the reference pictures align with the target video — Picture 1 aligns with the 0.00-second mark of the target video; Picture 2 aligns with the 5.00-second mark of the target video.');
    });
  });

  describe('PromptSanitizer.sanitizeCharacterDna', () => {
    it('should strip transient emotional states and crying descriptions', () => {
      const input = 'ARTHUR, a sick 50-year-old man, eyes are slightly red from crying, sitting in bed';
      const sanitized = PromptSanitizer.sanitizeCharacterDna(input);
      expect(sanitized).not.toContain('crying');
      expect(sanitized).not.toContain('sitting');
      expect(sanitized).toContain('ARTHUR, a sick 50-year-old man');
    });

    it('should strip expressions and posture descriptors', () => {
      const input = 'BEN, a 30-year-old man, with a nervous, guilty, and defensive expression, visibly tense and flinching under pressure';
      const sanitized = PromptSanitizer.sanitizeCharacterDna(input);
      expect(sanitized).not.toContain('flinching');
      expect(sanitized).not.toContain('nervous');
      expect(sanitized).not.toContain('expression');
      expect(sanitized).toBe('BEN, a 30-year-old man');
    });

    it('should strip standing/sitting prop and furniture attachments', () => {
      const input = 'A concerned 30-year-old man, wearing casual street clothes, standing next to a hospital bed';
      const sanitized = PromptSanitizer.sanitizeCharacterDna(input);
      expect(sanitized).not.toContain('hospital bed');
      expect(sanitized).not.toContain('standing');
      expect(sanitized).toBe('A concerned 30-year-old man, wearing casual street clothes');
    });

    it('should strip anxious expressions, wide fearful eyes, and trembling hands', () => {
      const input = 'Anxious expression, wide fearful eyes, pale complexion, trembling hands';
      const sanitized = PromptSanitizer.sanitizeCharacterDna(input);
      expect(sanitized).not.toContain('Anxious expression');
      expect(sanitized).not.toContain('wide fearful eyes');
      expect(sanitized).not.toContain('trembling hands');
      expect(sanitized).toBe('pale complexion');
    });
  });
});
