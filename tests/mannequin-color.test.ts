import { describe, it, expect } from 'vitest';
import { ShotPromptBuilder } from '../src/utils/shot-prompt-builder';
import { Orchestrator } from '../src/pipeline/orchestrator';
import { Stylist } from '../src/pipelines/blender3d/stylist';

describe('Mannequin Identity Color Coding', () => {
  describe('ShotPromptBuilder.buildCharacterPlacementSection', () => {
    it('should include the mannequin color reference if provided', () => {
      const mockCtx: any = {
        resolveCharacterId: (id: string) => id,
        mapping: new Map([
          ['CHARACTER_MARCUS', 'image 2']
        ]),
        scene: {
          scene_bible: {
            cast: [
              { id: 'MARCUS', wardrobe: 'Dark suit.' }
            ]
          }
        }
      };

      const charactersInFrame = [
        {
          character_id: 'MARCUS',
          actor_role: 'ACTOR_A',
          role_in_shot: 'subject',
          screen_side: 'left',
          facing_camera: true,
          mannequin_color: 'green'
        }
      ];

      const demotedIds = new Set<string>();

      const result = (ShotPromptBuilder as any).buildCharacterPlacementSection(
        mockCtx,
        charactersInFrame,
        demotedIds
      );

      expect(result).toContain('- LEFT side of frame (subject, in focus, facing camera): MARCUS (GREEN human figure in the reference). Use image 2. Wardrobe: Dark suit.');
    });

    it('should NOT include mannequin color reference if mannequin_color is missing', () => {
      const mockCtx: any = {
        resolveCharacterId: (id: string) => id,
        mapping: new Map([
          ['CHARACTER_MARCUS', 'image 2']
        ]),
        scene: {
          scene_bible: {
            cast: [
              { id: 'MARCUS', wardrobe: 'Dark suit.' }
            ]
          }
        }
      };

      const charactersInFrame = [
        {
          character_id: 'MARCUS',
          actor_role: 'ACTOR_A',
          role_in_shot: 'subject',
          screen_side: 'left',
          facing_camera: true
        }
      ];

      const demotedIds = new Set<string>();

      const result = (ShotPromptBuilder as any).buildCharacterPlacementSection(
        mockCtx,
        charactersInFrame,
        demotedIds
      );

      expect(result).toContain('- LEFT side of frame (subject, in focus, facing camera): MARCUS. Use image 2. Wardrobe: Dark suit.');
      expect(result).not.toContain('human figure in the reference');
    });

    it('should NOT include OFF-SCREEN character entries in buildCharacterPlacementSection', () => {
      const mockCtx: any = {
        resolveCharacterId: (id: string) => id,
        mapping: new Map([
          ['CHARACTER_MARCUS', 'image 2'],
          ['CHARACTER_OFF_SCREEN_CHAR', 'image 3']
        ]),
        scene: {
          scene_bible: {
            cast: [
              { id: 'MARCUS', wardrobe: 'Dark suit.' },
              { id: 'OFF_SCREEN_CHAR', wardrobe: 'Tweed jacket.' }
            ]
          }
        }
      };

      const charactersInFrame = [
        {
          character_id: 'MARCUS',
          actor_role: 'ACTOR_A',
          role_in_shot: 'subject',
          screen_side: 'left',
          facing_camera: true,
          mannequin_color: 'green'
        }
      ];

      const demotedIds = new Set<string>();

      const result = (ShotPromptBuilder as any).buildCharacterPlacementSection(
        mockCtx,
        charactersInFrame,
        demotedIds
      );

      expect(result).toContain('MARCUS (GREEN human figure in the reference)');
      expect(result).not.toContain('OFF_SCREEN_CHAR');
    });
  });

  describe('Orchestrator.buildCharacterIdentityBlock', () => {
    it('should include the mannequin color reference in identity block', () => {
      const orchestrator = new (Orchestrator as any)('api_key', 'output_dir');
      
      const charactersInFrame = [
        {
          character_id: 'MARCUS',
          actor_role: 'ACTOR_A',
          role_in_shot: 'subject',
          screen_side: 'left',
          facing_camera: true,
          mannequin_color: 'green'
        }
      ];

      const mockScene: any = {
        scene_bible: {
          cast: [
            { id: 'MARCUS', wardrobe: 'Dark suit.' }
          ]
        },
        shots: []
      };

      const mockSequence: any = {
        characters: []
      };

      const mockMapping = new Map([
        ['CHARACTER_MARCUS', 'image 2']
      ]);

      const result = (orchestrator as any).buildCharacterIdentityBlock(
        charactersInFrame,
        mockScene,
        mockSequence,
        mockMapping
      );

      expect(result).toContain('- LEFT side of frame (subject, in focus, facing camera): MARCUS (GREEN human figure in the reference). Use image 2. Wardrobe: Dark suit.');
    });

    it('should NOT filter out visible characters in tight/medium shots', () => {
      const orchestrator = new (Orchestrator as any)('api_key', 'output_dir');
      
      const charactersInFrame = [
        {
          character_id: 'ELEANOR_VANCE',
          actor_role: 'ACTOR_LAWYER',
          role_in_shot: 'subject',
          screen_side: 'left',
          facing_camera: false,
          mannequin_color: 'green'
        },
        {
          character_id: 'DR_ARLO_FINCH',
          actor_role: 'ACTOR_WITNESS',
          role_in_shot: 'subject',
          screen_side: 'center',
          facing_camera: true,
          mannequin_color: 'teal'
        }
      ];

      const mockScene: any = {
        scene_bible: {
          cast: [
            { id: 'ELEANOR_VANCE', wardrobe: 'Dark navy pantsuit.' },
            { id: 'DR_ARLO_FINCH', wardrobe: 'Rumpled tweed jacket.' }
          ]
        },
        shots: [
          {
            visual_details: 'Eleanor Vance speaking',
            dialogue: { speaker_id: 'ELEANOR_VANCE' }
          }
        ]
      };

      const mockSequence: any = {
        characters: []
      };

      const mockMapping = new Map([
        ['CHARACTER_ELEANOR_VANCE', 'image 2'],
        ['CHARACTER_DR_ARLO_FINCH', 'image 3']
      ]);

      const result = (orchestrator as any).buildCharacterIdentityBlock(
        charactersInFrame,
        mockScene,
        mockSequence,
        mockMapping,
        'MS',
        'Eleanor Vance speaking'
      );

      // Without the fix, DR_ARLO_FINCH would be filtered out and marked as OFF-SCREEN.
      // With the fix, DR_ARLO_FINCH should be listed in the character identity map.
      expect(result).toContain('DR_ARLO_FINCH (TEAL human figure in the reference)');
      expect(result).toContain('ELEANOR_VANCE (GREEN human figure in the reference)');
      expect(result).not.toContain('DR_ARLO_FINCH: OFF-SCREEN');
    });

    it('should NOT include OFF-SCREEN character entries in buildCharacterIdentityBlock', () => {
      const orchestrator = new (Orchestrator as any)('api_key', 'output_dir');
      
      const charactersInFrame = [
        {
          character_id: 'MARCUS',
          actor_role: 'ACTOR_A',
          role_in_shot: 'subject',
          screen_side: 'left',
          facing_camera: true,
          mannequin_color: 'green'
        }
      ];

      const mockScene: any = {
        scene_bible: {
          cast: [
            { id: 'MARCUS', wardrobe: 'Dark suit.' },
            { id: 'OFF_SCREEN_CHAR', wardrobe: 'Tweed jacket.' }
          ]
        },
        shots: []
      };

      const mockSequence: any = {
        characters: []
      };

      const mockMapping = new Map([
        ['CHARACTER_MARCUS', 'image 2'],
        ['CHARACTER_OFF_SCREEN_CHAR', 'image 3']
      ]);

      const result = (orchestrator as any).buildCharacterIdentityBlock(
        charactersInFrame,
        mockScene,
        mockSequence,
        mockMapping
      );

      expect(result).toContain('MARCUS (GREEN human figure in the reference)');
      expect(result).not.toContain('OFF_SCREEN_CHAR');
    });
  });

  describe('Stylist.constructPrompt', () => {
    it('should include the mannequin color reference in stylist prompt', () => {
      const stylist = new Stylist('api_key', 'output_dir', 'movie_1');

      const mockShot: any = {
        visual_details: 'Marcus talking',
        cinematic_look: 'Cinematic',
        camera: {
          shot_type: 'Medium',
          focal_length: '50mm',
          aperture: 'f/1.4'
        }
      };

      const mockScene: any = {
        scene_bible: {
          cast: [
            { id: 'MARCUS', wardrobe: 'Dark suit.' }
          ]
        }
      };

      const mockSequence: any = {
        metadata: { title: 'Test Title', global_style: 'Style' }
      };

      const charactersInFrame = [
        {
          character_id: 'MARCUS',
          actor_role: 'ACTOR_A',
          role_in_shot: 'subject',
          screen_side: 'left',
          facing_camera: true,
          mannequin_color: 'green'
        }
      ];

      const result = (stylist as any).constructPrompt(
        mockShot,
        mockScene,
        mockSequence,
        'Props',
        'Set',
        charactersInFrame
      );

      expect(result).toContain('- LEFT side (subject, in focus, facing camera): MARCUS (GREEN human figure in the reference). Wardrobe: Dark suit.');
    });
  });
});
