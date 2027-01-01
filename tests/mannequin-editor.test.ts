import { describe, it, expect, vi, beforeEach } from 'vitest';
import { createCanvas, loadImage } from 'canvas';
import { GeminiImageProvider } from '../src/pipeline/providers/gemini-image-provider';
import { OpenAIImageProvider } from '../src/pipeline/providers/openai-image-provider';
import { MannequinEditor, sanitizeQaFeedbackForEditPrompt } from '../src/pipeline/mannequin-editor';
import { GoogleGenAI } from '@google/genai';
import { MovieScene, MovieSequence, MovieShot } from '../src/schemas/movie-document';
import fs from 'node:fs/promises';

vi.mock('@google/genai');

describe('MannequinEditor and GeminiImageProvider Edit Mode', () => {
  let provider: GeminiImageProvider;
  const mockGenerateContent = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    (GoogleGenAI as any).mockImplementation(function () {
      return {
        models: {
          generateContent: mockGenerateContent,
        },
      };
    });
    provider = new GeminiImageProvider('test-api-key');
  });

  describe('GeminiImageProvider.editMannequin', () => {
    it('should format payload with input scene and character sheets correctly', async () => {
      const mockResponse = {
        candidates: [
          {
            content: {
              parts: [
                {
                  inlineData: {
                    mimeType: 'image/png',
                    data: Buffer.from('edited-image').toString('base64'),
                  },
                },
              ],
            },
          },
        ],
      };
      mockGenerateContent.mockResolvedValue(mockResponse);

      const sceneImage = Buffer.from('blender-beauty-render');
      const characterSheets = [
        Buffer.from('char-sheet-alice'),
        Buffer.from('char-sheet-bob'),
      ];
      const editPrompt = 'Replace green mannequin with Alice and blue mannequin with Bob';

      const result = await provider.editMannequin(sceneImage, characterSheets, editPrompt);

      expect(result.toString()).toBe('edited-image');
      expect(mockGenerateContent).toHaveBeenCalledTimes(1);

      const payload = mockGenerateContent.mock.calls[0][0];
      expect(payload.model).toBe('gemini-nano-banana-3');
      expect(payload.contents[0].parts).toHaveLength(7);

      // Verify scene image
      expect(payload.contents[0].parts[1]).toEqual({
        inlineData: {
          mimeType: 'image/png',
          data: sceneImage.toString('base64'),
        },
      });

      // Verify char sheets
      expect(payload.contents[0].parts[3]).toEqual({
        inlineData: {
          mimeType: 'image/png',
          data: characterSheets[0].toString('base64'),
        },
      });
      expect(payload.contents[0].parts[5]).toEqual({
        inlineData: {
          mimeType: 'image/png',
          data: characterSheets[1].toString('base64'),
        },
      });

      // Verify text prompt
      expect(payload.contents[0].parts[6]).toEqual({
        text: `INSTRUCTION: ${editPrompt}`,
      });
    });
  });

  describe('MannequinEditor.editShot', () => {
    it('should map mannequins to character sheets and build the edit prompt correctly when continuityReference is provided', async () => {
      const mannequinEditor = new MannequinEditor(provider);

      const beautyImage = Buffer.from('input-beauty-image');
      const bobResultImage = Buffer.from('bob-edited-image');
      const aliceResultImage = Buffer.from('alice-edited-image');
      const continuityResultImage = Buffer.from('continuity-edited-image');
      const whiteResultImage = Buffer.from('white-edited-image');
      const priorStyledImage = Buffer.from('prior-styled-image');

      // Spy on editMannequin returning successive buffers
      // BOB is further (z_local: -4.5) than ALICE (z_local: -2.0), so BOB is processed first
      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(bobResultImage)
        .mockResolvedValueOnce(aliceResultImage)
        .mockResolvedValueOnce(continuityResultImage)
        .mockResolvedValueOnce(whiteResultImage);

      const blenderMeta = {
        characters_in_frame: [
          {
            character_id: 'ALICE',
            mannequin_color: 'green',
            screen_side: 'left',
            role_in_shot: 'subject',
            facing_camera: true,
            z_local: -2.0, // closer
          },
          {
            character_id: 'BOB',
            mannequin_color: 'blue',
            screen_side: 'right',
            role_in_shot: 'reaction',
            facing_camera: false,
            z_local: -4.5, // further (should be processed first)
          },
        ],
        white_mannequins_in_frame: 1,
      };

      const scene: MovieScene = {
        scene_id: 'scene_01',
        situational_setup: 'Alice and Bob in the living room.',
        scene_bible: {
          standing_set_id: 'living_room',
          cast: [
            { id: 'ALICE', wardrobe: 'Blue dress.' },
            { id: 'BOB', wardrobe: 'Grey suit.' },
          ],
          lighting: {
            key_direction: 'east',
            key_kelvin: 4800,
            fill_kelvin: 3200,
            contrast_ratio: '3.5:1',
            palette: 'warm mahogany',
            film_emulation: 'Kodak Vision3',
          },
        },
        shots: [],
      } as any;
      (scene as any).standing_set_id = 'living_room';
      (scene as any).standing_set_description = 'A cozy living room.';

      const sequence: MovieSequence = {
        movie_id: 'movie_123',
        characters: [
          { id: 'ALICE', dna_prompt: 'A young woman with red hair.' },
          { id: 'BOB', dna_prompt: 'A tall man with glasses.' },
        ],
        scenes: [scene],
      } as any;

      const shot: MovieShot = {
        id: 'shot_1',
        shot_id: 'shot_1',
        visual_details: 'Alice looks at Bob.',
        camera: { shot_type: 'MS' },
      } as any;

      const characterSheets = new Map<string, Buffer>([
        ['ALICE', Buffer.from('alice-sheet-buffer')],
        ['BOB', Buffer.from('bob-sheet-buffer')],
      ]);

      const result = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets,
        { continuityReference: priorStyledImage }
      );

      expect(result.toString()).toBe('white-edited-image');
      expect(editSpy).toHaveBeenCalledTimes(4);

      // Call 1: BOB blue mannequin (processed first because it's further away)
      expect(editSpy.mock.calls[0][0]).toBe(beautyImage);
      expect(editSpy.mock.calls[0][1]).toEqual([Buffer.from('bob-sheet-buffer')]);
      expect(editSpy.mock.calls[0][2]).toContain('Replace ONLY the BLUE colored human figure with a photorealistic version of the character BOB');
      expect(editSpy.mock.calls[0][2]).toContain('Wardrobe: Grey suit');
      expect(editSpy.mock.calls[0][2]).toContain('[STANDING SET] Location: "living_room"');
      expect(editSpy.mock.calls[0][2]).toContain('[LIGHTING] key: east, 4800K. fill: 3200K. contrast: 3.5:1. palette: warm mahogany. film: Kodak Vision3.');
      expect(editSpy.mock.calls[0][2]).toContain('[SHOT_DELTA] Alice looks at Bob.');
      expect(editSpy.mock.calls[0][2]).toContain('Maintain the camera depth of field from image_1 (determine which characters are blurred and maintain that in the generated image).');
      expect(editSpy.mock.calls[0][3]).toEqual({ continuityReference: priorStyledImage });

      // Call 2: ALICE green mannequin (processed second because it's closer)
      expect(editSpy.mock.calls[1][0]).toBe(bobResultImage); // verifying chaining
      expect(editSpy.mock.calls[1][1]).toEqual([Buffer.from('alice-sheet-buffer')]);
      expect(editSpy.mock.calls[1][2]).toContain('Replace ONLY the GREEN colored human figure with a photorealistic version of the character ALICE');
      expect(editSpy.mock.calls[1][2]).toContain('Wardrobe: Blue dress');
      expect(editSpy.mock.calls[1][2]).toContain('[STANDING SET] Location: "living_room"');
      expect(editSpy.mock.calls[1][2]).toContain('[LIGHTING] key: east, 4800K. fill: 3200K. contrast: 3.5:1. palette: warm mahogany. film: Kodak Vision3.');
      expect(editSpy.mock.calls[1][2]).toContain('[SHOT_DELTA] Alice looks at Bob.');
      expect(editSpy.mock.calls[1][3]).toEqual({ continuityReference: priorStyledImage });

      // Call 3: Realism pass (runs before location continuity pass)
      expect(editSpy.mock.calls[2][0]).toBe(aliceResultImage); // verifying chaining
      expect(editSpy.mock.calls[2][1]).toEqual([
        Buffer.from('bob-sheet-buffer'),
        Buffer.from('alice-sheet-buffer'),
      ]);
      expect(editSpy.mock.calls[2][2]).toContain('Identify any computer-rendered, CGI, 3D-modeled, or otherwise artificial content');
      expect(editSpy.mock.calls[2][2]).toContain('Apply realistic human skin with visible pores');
      expect(editSpy.mock.calls[2][2]).toContain('CHARACTER IDENTITY & WARDROBE LOCK');
      expect(editSpy.mock.calls[2][2]).toContain('The final generated image must look like a single, professional, authentic photograph');

      // Call 4: Location Continuity & World Alignment pass (final step)
      expect(editSpy.mock.calls[3][0]).toBe(continuityResultImage);
      expect(editSpy.mock.calls[3][1]).toEqual([
        priorStyledImage,
        Buffer.from('bob-sheet-buffer'),
        Buffer.from('alice-sheet-buffer'),
      ]);
      expect(editSpy.mock.calls[3][2]).toContain('[CRITICAL CAMERA & PERSPECTIVE LOCK - DO NOT CHANGE FRAMING]');
      expect(editSpy.mock.calls[3][2]).toContain('Image 2 (Master Location Reference) is provided SOLELY as a look reference / color swatch');
    });

    it('should skip continuity pass for Shot 1 when no continuityReference is provided', async () => {
      const mannequinEditor = new MannequinEditor(provider);

      const beautyImage = Buffer.from('input-beauty-image');
      const bobResultImage = Buffer.from('bob-edited-image');
      const aliceResultImage = Buffer.from('alice-edited-image');
      const finalRealismImage = Buffer.from('final-realism-image');

      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(bobResultImage)
        .mockResolvedValueOnce(aliceResultImage)
        .mockResolvedValueOnce(finalRealismImage);

      const blenderMeta = {
        characters_in_frame: [
          { character_id: 'ALICE', mannequin_color: 'green', z_local: -2.0 },
          { character_id: 'BOB', mannequin_color: 'blue', z_local: -4.5 },
        ],
        white_mannequins_in_frame: 0,
      };

      const scene: any = { scene_id: 's1', scene_bible: { cast: [] } };
      const sequence: any = { movie_id: 'm1', characters: [] };
      const shot: any = { id: 'shot_1', shot_id: 'shot_1' };
      const characterSheets = new Map<string, Buffer>([
        ['ALICE', Buffer.from('alice')],
        ['BOB', Buffer.from('bob')],
      ]);

      // Call editShot WITHOUT continuityReference (Shot 1)
      const result = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets
      );

      expect(result.toString()).toBe('final-realism-image');
      // Exactly 3 calls: BOB replacement, ALICE replacement, Realism pass (NO continuity pass)
      expect(editSpy).toHaveBeenCalledTimes(3);
      expect(editSpy.mock.calls[0][2]).toContain('BOB');
      expect(editSpy.mock.calls[1][2]).toContain('ALICE');
      expect(editSpy.mock.calls[2][2]).toContain('Identify any computer-rendered, CGI');
    });

    it('should retry once if a mannequin replacement step fails and save intermediate images', async () => {
      // Mock fs module
      const mkdirSpy = vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);
      const writeFileSpy = vi.spyOn(fs, 'writeFile').mockResolvedValue(undefined as any);

      const mannequinEditor = new MannequinEditor(provider);

      const beautyImage = Buffer.from('input-beauty-image');
      const bobResultImage = Buffer.from('bob-edited-image');

      // BOB is subject and ALICE is ots_foreground, so BOB is processed first
      // First step (BOB) fails on attempt 1 (throws), succeeds on attempt 2
      // Second step (ALICE) fails completely (fails twice)
      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockRejectedValueOnce(new Error('API Timeout')) // Step 1 (BOB), Attempt 1
        .mockResolvedValueOnce(bobResultImage)            // Step 1 (BOB), Attempt 2 (Success!)
        .mockResolvedValueOnce(null as any)               // Step 2 (ALICE), Attempt 1 (empty result)
        .mockRejectedValueOnce(new Error('Quota Exceeded')) // Step 2 (ALICE), Attempt 2 (Failed completely)
        .mockResolvedValueOnce(bobResultImage);           // Realism pass

      const blenderMeta = {
        characters_in_frame: [
          { character_id: 'ALICE', mannequin_color: 'green', role_in_shot: 'ots_foreground' }, // closer/last
          { character_id: 'BOB', mannequin_color: 'blue', role_in_shot: 'subject' },           // further/first
        ],
      };

      const scene = { scene_bible: { cast: [] } } as any;
      const sequence = { characters: [] } as any;
      const shot = {} as any;
      const characterSheets = new Map<string, Buffer>([
        ['ALICE', Buffer.from('alice-sheet')],
        ['BOB', Buffer.from('bob-sheet')],
      ]);

      const result = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets,
        { outputDir: '/dummy/output/dir' }
      );

      // Should return bobResultImage since ALICE failed completely and we fall back to the best intermediate result
      expect(result.toString()).toBe('bob-edited-image');

      // editSpy should be called 5 times:
      // 1. BOB Attempt 1 (fails)
      // 2. BOB Attempt 2 (succeeds)
      // 3. ALICE Attempt 1 (fails)
      // 4. ALICE Attempt 2 (fails)
      // 5. Realism pass
      expect(editSpy).toHaveBeenCalledTimes(5);

      // Intermediate files written: BOB succeeded on step 1
      expect(mkdirSpy).toHaveBeenCalledWith('/dummy/output/dir', { recursive: true });
      expect(writeFileSpy).toHaveBeenCalledWith(
        expect.stringContaining('step_1_BLUE_BOB.png'),
        bobResultImage
      );

      mkdirSpy.mockRestore();
      writeFileSpy.mockRestore();
    });

    it('should style the environment if no characters in frame', async () => {
      const mannequinEditor = new MannequinEditor(provider);

      const beautyImage = Buffer.from('input-beauty-image');
      const editSpy = vi.spyOn(provider, 'editMannequin').mockResolvedValueOnce(Buffer.from('styled-environment-image'));

      const blenderMeta = {
        characters_in_frame: [],
        white_mannequins_in_frame: 0,
      };

      const scene = {
        scene_id: 'scene_01',
        situational_setup: 'An empty hallway.',
        scene_bible: {
          standing_set_id: 'hallway',
        },
      } as any;

      const sequence = { characters: [] } as any;
      const shot = { id: 'shot_1' } as any;
      const characterSheets = new Map<string, Buffer>();

      const result = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets
      );

      expect(result.toString()).toBe('styled-environment-image');
      expect(editSpy).toHaveBeenCalledTimes(1);
      expect(editSpy.mock.calls[0][0]).toBe(beautyImage);
      expect(editSpy.mock.calls[0][1]).toEqual([]);
      expect(editSpy.mock.calls[0][2]).toContain('Convert this computer generated image into a photorealistic architectural photograph');
      expect(editSpy.mock.calls[0][2]).toContain('Preserve the exact layout, prop positions, and camera angle');
    });

    it('should inject [BACKGROUND_ARCHITECTURE_LOCK] when camera_backdrop marks a windowless room or observation mirror', async () => {
      const mannequinEditor = new MannequinEditor(provider);
      const beautyImage = Buffer.from('input-beauty-image');
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(Buffer.from('suspect-styled'))
        .mockResolvedValueOnce(Buffer.from('final-realism'));

      const blenderMeta = {
        characters_in_frame: [
          { character_id: 'SUSPECT', mannequin_color: 'blue', role_in_shot: 'subject', posture: 'sitting' },
        ],
        camera_backdrop: {
          background_wall: 'North',
          visible_features: ['two_way_mirror'],
          has_window: false,
          has_exterior_window: false,
          has_observation_mirror: true,
          has_exterior_view: false,
          hallucination_guards: [
            'Windowless sealed interior room: DO NOT add exterior windows, blinds, sky, trees, or outdoor views.',
          ],
        },
      };

      const scene = { scene_id: 's1', scene_bible: { cast: [] } } as any;
      const sequence = { characters: [{ id: 'SUSPECT', wardrobe_default: 'grey hoodie' }] } as any;
      const shot = { id: 'shot_1', shot_id: 'shot_1' } as any;
      const characterSheets = new Map<string, Buffer>([['SUSPECT', Buffer.from('suspect-sheet')]]);

      await mannequinEditor.editShot(beautyImage, blenderMeta, scene, sequence, shot, characterSheets);

      expect(editSpy).toHaveBeenCalledTimes(2);
      // Both character replacement and final realism pass receive [BACKGROUND_ARCHITECTURE_LOCK]
      expect(editSpy.mock.calls[0][2]).toContain('[BACKGROUND_ARCHITECTURE_LOCK]');
      expect(editSpy.mock.calls[0][2]).toContain('two-way observation mirror reflecting the interior room');
      expect(editSpy.mock.calls[0][2]).toContain('Windowless sealed interior room');
      expect(editSpy.mock.calls[1][2]).toContain('[BACKGROUND_ARCHITECTURE_LOCK]');
    });

    it('should always run the final realism pass even if white_mannequins_in_frame is explicitly 0', async () => {
      const mannequinEditor = new MannequinEditor(provider);

      const beautyImage = Buffer.from('input-beauty-image');
      const aliceResultImage = Buffer.from('alice-edited-image');

      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(aliceResultImage)
        .mockResolvedValueOnce(aliceResultImage);

      const blenderMeta = {
        characters_in_frame: [
          {
            character_id: 'ALICE',
            mannequin_color: 'green',
            screen_side: 'left',
            role_in_shot: 'subject',
            facing_camera: true,
            z_local: -2.0,
          },
        ],
        white_mannequins_in_frame: 0,
      };

      const scene = { scene_bible: { cast: [] } } as any;
      const sequence = { characters: [] } as any;
      const shot = {} as any;
      const characterSheets = new Map<string, Buffer>([
        ['ALICE', Buffer.from('alice-sheet')],
      ]);

      const result = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets
      );

      expect(result.toString()).toBe('alice-edited-image');
      expect(editSpy).toHaveBeenCalledTimes(2);
    });
  });

  describe('pixelMatchesIdColor', () => {
    it('should match target identity colors with correct dominance and alpha', () => {
      const mannequinEditor = new MannequinEditor({} as any);

      // Green mannequin pixel (r=103, g=188, b=108, a=255) -> match
      expect((mannequinEditor as any).pixelMatchesIdColor(103, 188, 108, 255, 'green')).toBe(true);

      // Blue mannequin pixel (r=0, g=25, b=229, a=255) -> match
      expect((mannequinEditor as any).pixelMatchesIdColor(0, 25, 229, 255, 'blue')).toBe(true);

      // Yellow mannequin pixel (r=255, g=255, b=0, a=255) -> match
      expect((mannequinEditor as any).pixelMatchesIdColor(255, 255, 0, 255, 'yellow')).toBe(true);

      // Purple mannequin pixel (r=127, g=0, b=127, a=255) -> match
      expect((mannequinEditor as any).pixelMatchesIdColor(127, 0, 127, 255, 'purple')).toBe(true);

      // Cyan mannequin pixel (r=0, g=255, b=255, a=255) -> match
      expect((mannequinEditor as any).pixelMatchesIdColor(0, 255, 255, 255, 'cyan')).toBe(true);
    });

    it('should not match other colors or background pixels', () => {
      const mannequinEditor = new MannequinEditor({} as any);
      // Transparent background
      expect((mannequinEditor as any).pixelMatchesIdColor(0, 0, 0, 0, 'green')).toBe(false);
      // Neutral gray/white background extra
      expect((mannequinEditor as any).pixelMatchesIdColor(153, 153, 153, 255, 'green')).toBe(false);
    });
  });

  describe('isMannequinColorVisibleInIdPass', () => {
    it('should detect a color when it has enough matching pixels in the buffer', async () => {
      const { createCanvas } = await import('canvas');
      const canvas = createCanvas(10, 10);
      const ctx = canvas.getContext('2d');
      // Paint 60 pixels green (exceeds the 50 pixel threshold)
      ctx.fillStyle = 'rgba(0, 204, 25, 1)';
      ctx.fillRect(0, 0, 6, 10); // 6 * 10 = 60 pixels

      const buffer = canvas.toBuffer('image/png');
      const mannequinEditor = new MannequinEditor({} as any);

      const result = await (mannequinEditor as any).isMannequinColorVisibleInIdPass(buffer, 'green');
      expect(result).toBe(true);

      const resultBlue = await (mannequinEditor as any).isMannequinColorVisibleInIdPass(buffer, 'blue');
      expect(resultBlue).toBe(false);
    });

    it('should return false if there are too few matching pixels', async () => {
      const { createCanvas } = await import('canvas');
      const canvas = createCanvas(10, 10);
      const ctx = canvas.getContext('2d');
      // Paint 40 pixels green (below the 50 pixel threshold)
      ctx.fillStyle = 'rgba(0, 204, 25, 1)';
      ctx.fillRect(0, 0, 4, 10); // 40 pixels

      const buffer = canvas.toBuffer('image/png');
      const mannequinEditor = new MannequinEditor({} as any);

      const result = await (mannequinEditor as any).isMannequinColorVisibleInIdPass(buffer, 'green');
      expect(result).toBe(false);
    });
  });

  describe('MannequinEditor.editShot with ID pass culling', () => {
    it('should use ID pass to filter characters if id_pass_path is provided', async () => {
      const { createCanvas } = await import('canvas');
      // Create a green-only ID pass (ALICE is green, BOB is blue)
      const canvas = createCanvas(10, 10);
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = 'rgba(0, 204, 25, 1)';
      ctx.fillRect(0, 0, 10, 10); // 100 green pixels

      const idPassBuffer = canvas.toBuffer('image/png');

      const mockIdPassPath = '/tmp/dummy_id_pass.png';
      const readSpy = vi.spyOn(fs, 'readFile').mockImplementation(async (filePath: any) => {
        if (filePath === mockIdPassPath) {
          return idPassBuffer;
        }
        return Buffer.from('dummy-beauty-image');
      });

      const mannequinEditor = new MannequinEditor(provider);

      const beautyImage = Buffer.from('input-beauty-image');
      const aliceResultImage = Buffer.from('alice-edited-image');
      const realismResultImage = Buffer.from('realism-edited-image');

      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(aliceResultImage)   // ALICE replacement
        .mockResolvedValueOnce(realismResultImage); // Realism pass

      const blenderMeta = {
        id_pass_path: mockIdPassPath,
        characters_in_frame: [
          { character_id: 'ALICE', mannequin_color: 'green', role_in_shot: 'subject', z_local: -2.0 },
          { character_id: 'BOB', mannequin_color: 'blue', role_in_shot: 'reaction', z_local: -4.0 }
        ]
      };

      const scene = { scene_bible: { cast: [] } } as any;
      const sequence = { characters: [] } as any;
      const shot = { id: 'shot_1' } as any;
      const characterSheets = new Map<string, Buffer>([
        ['ALICE', Buffer.from('alice-sheet')]
      ]);

      const result = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets
      );

      expect(result.toString()).toBe('realism-edited-image');
      expect(editSpy).toHaveBeenCalledTimes(2);
      expect(editSpy.mock.calls[0][1]).toEqual([Buffer.from('alice-sheet')]);

      readSpy.mockRestore();
    });

    it('should call promptOptimizer.optimizeImagePrompt for all editing steps when provided with continuityReference', async () => {
      const mockOptimizer = {
        optimizeImagePrompt: vi.fn().mockImplementation((prompt: string) => Promise.resolve(`Optimized: ${prompt.slice(0, 20)}`)),
      };

      const mannequinEditor = new MannequinEditor(provider, mockOptimizer as any, 'nano-banana-2');
      const beautyImage = Buffer.from('input-beauty-image');
      const editedImage = Buffer.from('step-edited-image');

      const editSpy = vi.spyOn(provider, 'editMannequin').mockResolvedValue(editedImage);

      const blenderMeta = {
        characters_in_frame: [
          {
            character_id: 'ALICE',
            mannequin_color: 'green',
            screen_side: 'left',
            role_in_shot: 'subject',
            facing_camera: true,
            z_local: -2.0,
          },
        ],
      };

      const characterSheets = new Map<string, Buffer>();
      characterSheets.set('ALICE', Buffer.from('alice-sheet'));

      const scene = {
        scene_id: 'scene_1',
        shots: [],
        scene_bible: {
          cast: [{ id: 'ALICE', wardrobe: 'leather jacket' }],
        },
      } as unknown as MovieScene;

      const sequence = {
        movie_id: 'test-movie',
        characters: [{ id: 'ALICE', dna_prompt: 'Alice DNA' }],
      } as unknown as MovieSequence;

      const shot = {
        shot_id: 'shot_1',
        camera: { shot_type: 'Medium' },
      } as unknown as MovieShot;

      await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets,
        { continuityReference: Buffer.from('prior-styled-image') }
      );

      expect(mockOptimizer.optimizeImagePrompt).toHaveBeenCalled();
      // Step 1 replacement, Step 2 continuity, Step 3 realism
      expect(mockOptimizer.optimizeImagePrompt).toHaveBeenCalledTimes(3);
    });
  });

  describe('OpenAIImageProvider.editMannequin', () => {
    it('should format payload and delegate to generateImage correctly', async () => {
      const provider = new OpenAIImageProvider('test-api-key');
      const genSpy = vi.spyOn(provider, 'generateImage').mockResolvedValue(Buffer.from('edited-image'));

      const sceneImage = Buffer.from('blender-beauty-render');
      const characterSheets = [
        Buffer.from('char-sheet-alice'),
        Buffer.from('char-sheet-bob'),
      ];
      const editPrompt = 'Replace green and blue mannequins';

      const result = await provider.editMannequin(sceneImage, characterSheets, editPrompt, { imageSize: '512' });

      expect(result.toString()).toBe('edited-image');
      expect(genSpy).toHaveBeenCalledWith(
        editPrompt,
        expect.objectContaining({
          imageSize: '512',
          labeledImages: {
            image_1: sceneImage,
            image_2: characterSheets[0],
            image_3: characterSheets[1],
          },
        })
      );
    });

    it('should use posture from blenderMeta or shot.character_postures in edit prompt and continuity prompt', async () => {
      const mannequinEditor = new MannequinEditor(provider);

      const beautyImage = Buffer.from('input-beauty-image');
      const valResultImage = Buffer.from('val-edited-image');
      const continuityResultImage = Buffer.from('continuity-edited-image');
      const realismResultImage = Buffer.from('realism-edited-image');

      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(valResultImage)
        .mockResolvedValueOnce(continuityResultImage)
        .mockResolvedValueOnce(realismResultImage);

      const blenderMeta = {
        characters_in_frame: [
          {
            character_id: 'DR_VALENTINE',
            mannequin_color: 'green',
            screen_side: 'center',
            role_in_shot: 'subject',
            facing_camera: true,
            posture: 'seated',
            z_local: -2.5,
          },
        ],
        white_mannequins_in_frame: 0,
      };

      const scene: MovieScene = {
        scene_id: 'scene_01',
        situational_setup: 'Dr. Valentine in armchair.',
        scene_bible: {
          standing_set_id: 'apartment_loft',
          cast: [{ id: 'DR_VALENTINE', wardrobe: 'Charcoal three-piece suit.' }],
        },
        shots: [],
      } as any;

      const sequence: MovieSequence = {
        movie_id: 'movie_123',
        characters: [{ id: 'DR_VALENTINE', dna_prompt: 'Sharp jawline' }],
        scenes: [scene],
      } as any;

      const shot: MovieShot = {
        id: 'shot_1',
        shot_id: 'shot_1',
        visual_details: 'Dr. Valentine seated in armchair.',
        camera: { shot_type: 'MCU' },
        character_postures: {
          DR_VALENTINE: 'seated',
        },
      } as any;

      const characterSheets = new Map<string, Buffer>([
        ['DR_VALENTINE', Buffer.from('val-sheet-buffer')],
      ]);

      await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets,
        { continuityReference: Buffer.from('prior-styled-image') }
      );

      // Verify Step 1 replacement prompt contains seated posture
      expect(editSpy.mock.calls[0][2]).toContain('- Known pose: seated');

      // Verify Step 3 location continuity prompt contains seated posture
      expect(editSpy.mock.calls[2][2]).toContain('DR_VALENTINE (seated in the center)');
    });
  });

  describe('Interactive Mode & Step Review', () => {
    it('should retry a turn step when onStepReview returns retry and advance when accepted', async () => {
      const mannequinEditor = new MannequinEditor(provider);
      const beautyImage = Buffer.from('input-beauty-image');
      const step1Attempt1 = Buffer.from('step1-attempt-1');
      const step1Attempt2 = Buffer.from('step1-attempt-2');
      const realismResult = Buffer.from('realism-result');

      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(step1Attempt1)
        .mockResolvedValueOnce(step1Attempt2)
        .mockResolvedValueOnce(realismResult);

      const blenderMeta = {
        characters_in_frame: [
          {
            character_id: 'ALICE',
            mannequin_color: 'green',
            screen_side: 'center',
            role_in_shot: 'subject',
            facing_camera: true,
          },
        ],
      };

      const scene = {
        scene_id: 'scene_01',
        shots: [],
      } as unknown as MovieScene;

      const sequence = {
        movie_id: 'test_movie',
        characters: [{ id: 'ALICE', dna_prompt: 'Alice DNA' }],
      } as unknown as MovieSequence;

      const shot = {
        shot_id: 'shot_1',
        camera: { shot_type: 'Medium' },
      } as unknown as MovieShot;

      const characterSheets = new Map<string, Buffer>([
        ['ALICE', Buffer.from('alice-sheet')],
      ]);

      const reviewDecisions: ('accept' | 'retry')[] = ['retry', 'accept', 'accept'];
      let decisionIdx = 0;
      const onStepReviewMock = vi.fn().mockImplementation(async (stepInfo) => {
        return reviewDecisions[decisionIdx++] || 'accept';
      });

      const finalResult = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets,
        { onStepReview: onStepReviewMock }
      );

      // Verify onStepReview was called 3 times (Step 1 attempt 1, Step 1 attempt 2, Step 2 realism)
      expect(onStepReviewMock).toHaveBeenCalledTimes(3);
      expect(onStepReviewMock.mock.calls[0][0].stepIndex).toBe(1);
      expect(onStepReviewMock.mock.calls[1][0].stepIndex).toBe(1);
      expect(onStepReviewMock.mock.calls[2][0].stepIndex).toBe(2);

      // Verify editMannequin was called twice for Step 1 with the SAME beautyImage
      expect(editSpy.mock.calls[0][0]).toBe(beautyImage);
      expect(editSpy.mock.calls[1][0]).toBe(beautyImage);

      // Verify Step 2 (realism pass) used step1Attempt2 as its input
      expect(editSpy.mock.calls[2][0]).toBe(step1Attempt2);
      expect(finalResult).toBe(realismResult);
    });

    it('should throw an error and abort styling when onStepReview returns abort', async () => {
      const mannequinEditor = new MannequinEditor(provider);
      const beautyImage = Buffer.from('input-beauty-image');
      const step1Result = Buffer.from('step1-result');

      vi.spyOn(provider, 'editMannequin').mockResolvedValue(step1Result);

      const blenderMeta = {
        characters_in_frame: [
          {
            character_id: 'ALICE',
            mannequin_color: 'green',
            screen_side: 'center',
            role_in_shot: 'subject',
            facing_camera: true,
          },
        ],
      };

      const scene = { scene_id: 'scene_01', shots: [] } as unknown as MovieScene;
      const sequence = { movie_id: 'test_movie', characters: [{ id: 'ALICE' }] } as unknown as MovieSequence;
      const shot = { shot_id: 'shot_1' } as unknown as MovieShot;
      const characterSheets = new Map<string, Buffer>([['ALICE', Buffer.from('alice-sheet')]]);

      const onStepReviewMock = vi.fn().mockResolvedValue('abort');

      await expect(
        mannequinEditor.editShot(
          beautyImage,
          blenderMeta,
          scene,
          sequence,
          shot,
          characterSheets,
          { onStepReview: onStepReviewMock }
        )
      ).rejects.toThrow('Styling aborted by user at Step 1.');
    });
  });

  describe('Automated Visual QA Gate & Targeted Repair Escalation', () => {
    it('should inject targeted defect repair prompt on attempt 2 when QA invariant check fails on attempt 1', async () => {
      const mockQaGate = {
        inspectCharacterReplacement: vi.fn(),
        inspectFinalShot: vi.fn().mockResolvedValue({ passed: true, defects: [] }),
      };

      // First QA check fails with defects, second QA check passes
      mockQaGate.inspectCharacterReplacement
        .mockResolvedValueOnce({
          passed: false,
          hardInvariants: {
            targetReplaced: false,
            noResidualPlaceholderArtifacts: false,
            noDuplicateHumans: true,
            compositionPreserved: true,
            wardrobeMatched: true,
          },
          defects: ['Residual GREEN placeholder blockout detected (320 unreplaced emission pixels).'],
          repairPromptDelta: 'Remove all green paint.',
          score: 40,
        })
        .mockResolvedValueOnce({
          passed: true,
          hardInvariants: {
            targetReplaced: true,
            noResidualPlaceholderArtifacts: true,
            noDuplicateHumans: true,
            compositionPreserved: true,
            wardrobeMatched: true,
          },
          defects: [],
          repairPromptDelta: null,
          score: 95,
        });

      const mannequinEditor = new MannequinEditor(provider, undefined, undefined, mockQaGate as any);
      const beautyImage = Buffer.from('input-beauty-image');
      const step1Attempt1 = Buffer.from('step1-attempt1-defective');
      const step1Attempt2 = Buffer.from('step1-attempt2-fixed');
      const realismResult = Buffer.from('realism-result');

      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(step1Attempt1)
        .mockResolvedValueOnce(step1Attempt2)
        .mockResolvedValueOnce(realismResult);

      const blenderMeta = {
        characters_in_frame: [
          {
            character_id: 'ALICE',
            mannequin_color: 'green',
            screen_side: 'center',
            role_in_shot: 'subject',
            facing_camera: true,
          },
        ],
      };

      const scene = { scene_id: 'scene_01', shots: [] } as unknown as MovieScene;
      const sequence = { movie_id: 'test_movie', characters: [{ id: 'ALICE' }] } as unknown as MovieSequence;
      const shot = { shot_id: 'shot_1' } as unknown as MovieShot;
      const characterSheets = new Map<string, Buffer>([['ALICE', Buffer.from('alice-sheet')]]);

      const result = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets,
        { qaGate: mockQaGate }
      );

      // Verify editMannequin was called 3 times (Step 1 att 1, Step 1 att 2, Step 2 realism)
      expect(editSpy).toHaveBeenCalledTimes(3);

      // Verify Attempt 2 received the critical defect repair prompt
      const attempt2Prompt = editSpy.mock.calls[1][2];
      expect(attempt2Prompt).toContain('[CRITICAL CORRECTION FROM PREVIOUS ATTEMPT]');
      expect(attempt2Prompt).toContain('Residual GREEN placeholder blockout detected');
      expect(attempt2Prompt).toContain('Remove all green paint');

      expect(result).toBe(realismResult);
    });

    it('should filter out background mannequins and apply prop reference conditioning on INSERT shots', async () => {
      const mannequinEditor = new MannequinEditor(provider);

      const beautyImage = Buffer.from('beauty-luggage-insert');
      const propStyledImage = Buffer.from('prop-styled-image');
      const propBuffer = Buffer.from('packed-luggage-ref');

      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(propStyledImage);

      const blenderMeta = {
        characters_in_frame: [
          {
            character_id: 'LIEUTENANT',
            mannequin_color: 'red',
            screen_side: 'right',
            role_in_shot: 'subject',
            facing_camera: true,
            box_2d: [0.88, 0.0, 1.0, 1.0],
          },
        ],
      };

      const scene = { scene_id: 'scene_01', shots: [] } as unknown as MovieScene;
      const sequence = { movie_id: 'test_movie', characters: [{ id: 'LIEUTENANT' }] } as unknown as MovieSequence;
      const shot = {
        shot_id: 'shot_006',
        shot_type: 'INSERT',
        subject: 'PACKED_LUGGAGE',
      } as unknown as MovieShot;
      const characterSheets = new Map<string, Buffer>([['LIEUTENANT', Buffer.from('lt-sheet')]]);
      const propReferences = new Map<string, Buffer>([['PACKED_LUGGAGE', propBuffer]]);

      const result = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets,
        { propReferences } as any
      );

      // Verify editMannequin was called directly with the prop reference image and NO character replacement turns
      expect(editSpy).toHaveBeenCalledTimes(1);
      expect(editSpy.mock.calls[0][0]).toBe(beautyImage);
      expect(editSpy.mock.calls[0][1]).toEqual([propBuffer]);
      expect(editSpy.mock.calls[0][2]).toContain('[INSERT SHOT — PROP RESURFACING: PACKED_LUGGAGE]');
      expect(result.toString()).toBe('prop-styled-image');
    });

    it('should use limb-scoped prompts and attach prop + character references on interaction INSERT shots', async () => {
      const mannequinEditor = new MannequinEditor(provider);

      const beautyImage = Buffer.from('beauty-decanter-insert');
      const handStyledImage = Buffer.from('hand-styled-image');
      const realismImage = Buffer.from('final-realism-image');
      const propBuffer = Buffer.from('crystal-decanter-ref');
      const charBuffer = Buffer.from('lt-dna-sheet');

      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(handStyledImage)
        .mockResolvedValueOnce(realismImage);

      const blenderMeta = {
        characters_in_frame: [
          {
            character_id: 'LIEUTENANT',
            mannequin_color: 'red',
            screen_side: 'center',
            role_in_shot: 'subject',
            facing_camera: true,
            box_2d: [0.3, 0.4, 0.7, 0.9],
          },
        ],
      };

      const scene = { scene_id: 'scene_01', shots: [] } as unknown as MovieScene;
      const sequence = { movie_id: 'test_movie', characters: [{ id: 'LIEUTENANT' }] } as unknown as MovieSequence;
      const shot = {
        shot_id: 'shot_013',
        shot_type: 'INSERT',
        subject: 'CRYSTAL_DECANTER',
        actor_interaction: 'LIEUTENANT touches decanter stopper',
        visual_details: 'Lieutenant at counter gently resting his finger on the crystal decanter stopper.',
      } as unknown as MovieShot;
      const characterSheets = new Map<string, Buffer>([['LIEUTENANT', charBuffer]]);
      const propReferences = new Map<string, Buffer>([['CRYSTAL_DECANTER', propBuffer]]);

      const result = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot,
        characterSheets,
        { propReferences } as any
      );

      // Verify Step 1 used limb-scoped prompt without head/face hallucination
      expect(editSpy).toHaveBeenCalledTimes(2);
      expect(editSpy.mock.calls[0][0]).toBe(beautyImage);
      // Both prop reference and character sheet are passed
      expect(editSpy.mock.calls[0][1]).toEqual([propBuffer, charBuffer]);
      const turn1Prompt = editSpy.mock.calls[0][2];
      expect(turn1Prompt).toContain('INSERT SHOT featuring prop "CRYSTAL_DECANTER" and interacting limbs of character LIEUTENANT');
      expect(turn1Prompt).toContain('Resurface ONLY the visible hand, arm, and sleeve of LIEUTENANT');
      expect(turn1Prompt).toContain('DO NOT paint a head, facial features, or full body figure');
      expect(result.toString()).toBe('final-realism-image');
    });

    it('should resolve co-located station props and attach prop references during refineRealism on character shots (e.g. shot_017 at sideboard_zone)', async () => {
      const mannequinEditor = new MannequinEditor(provider);

      const beautyImage = Buffer.from('beauty-shot-017');
      const step1Image = Buffer.from('step1-miller-replaced');
      const realismImage = Buffer.from('step2-realism-with-decanter');
      const millerSheet = Buffer.from('miller-dna-sheet');
      const decanterRef = Buffer.from('crystal-decanter-ref');
      const candleRef = Buffer.from('decanting-candle-ref');
      const bottleRef = Buffer.from('bordeaux-bottle-ref');

      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(step1Image)
        .mockResolvedValueOnce(realismImage);

      const blenderMeta = {
        characters_in_frame: [
          {
            character_id: 'MILLER',
            mannequin_color: 'green',
            screen_side: 'center',
            role_in_shot: 'subject',
            facing_camera: true,
          },
        ],
        camera_backdrop: {
          visible_features: ['cabinet', 'wooden sideboard', 'delkarafelglas'],
        },
      };

      const shot016 = {
        shot_id: 'shot_016',
        shot_type: 'CU',
        subject: 'BORDEAUX_BOTTLE',
        blocking_anchor: 'sideboard_zone',
        visual_details: 'Close-up on the sideboard. Miller sets the dark glass wine bottle down next to a heavy cut-crystal decanter and a small brass candle holder.',
      } as unknown as MovieShot;

      const shot017 = {
        shot_id: 'shot_017',
        shot_type: 'MCU',
        subject: 'MILLER',
        blocking_anchor: 'sideboard_zone',
        visual_details: 'Medium close-up on Miller at the sideboard. He strikes a match and lights the small decanting candle.',
        dramatic_intent: 'Methodical ritual.',
      } as unknown as MovieShot;

      const scene = {
        scene_id: 'scene_01',
        location_prompt: 'A refined 1970s dining room with a dark mahogany dining table and a sideboard along the wall holding a heavy crystal decanter and a small brass candle holder.',
        shots: [shot016, shot017],
      } as unknown as MovieScene;

      const sequence = {
        movie_id: 'test_movie',
        characters: [{ id: 'MILLER', name: 'Miller' }],
        props: [
          { id: 'CRYSTAL_DECANTER', name: 'Crystal Decanter', visual_description: 'A heavy, multifaceted cut-crystal wine decanter with a wide base, slender neck, and a faceted glass stopper.' },
          { id: 'DECANTING_CANDLE', name: 'Decanting Candle', visual_description: 'A small, low-profile tarnished brass candle holder containing a short white wax taper candle.' },
          { id: 'BORDEAUX_BOTTLE', name: '1945 Bordeaux Bottle', visual_description: 'An aged, dark green glass wine bottle with a stained vintage paper label.' },
        ],
      } as unknown as MovieSequence;

      const characterSheets = new Map<string, Buffer>([['MILLER', millerSheet]]);
      const propReferences = new Map<string, Buffer>([
        ['CRYSTAL_DECANTER', decanterRef],
        ['DECANTING_CANDLE', candleRef],
        ['BORDEAUX_BOTTLE', bottleRef],
      ]);

      const resolved = MannequinEditor.resolveRelevantPropsForShot(
        shot017,
        scene,
        sequence,
        blenderMeta,
        propReferences
      );
      expect(resolved.map((p) => p.id)).toEqual(
        expect.arrayContaining(['CRYSTAL_DECANTER', 'DECANTING_CANDLE', 'BORDEAUX_BOTTLE'])
      );

      const result = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot017,
        characterSheets,
        { propReferences }
      );

      expect(editSpy).toHaveBeenCalledTimes(2);
      // Step 2 (refineRealism) must receive MILLER's character sheet AND the resolved prop reference buffers
      const step2Refs = editSpy.mock.calls[1][1];
      expect(step2Refs[0]).toBe(millerSheet);
      expect(step2Refs).toEqual(
        expect.arrayContaining([millerSheet, decanterRef, candleRef, bottleRef])
      );

      const step2Prompt = editSpy.mock.calls[1][2];
      expect(step2Prompt).toContain('HERO PROP MATERIAL & DESIGN UPGRADE (MATCH ATTACHED PROP REFERENCE IMAGES)');
      expect(step2Prompt).toContain('CRYSTAL_DECANTER');
      expect(step2Prompt).toContain('heavy, multifaceted cut-crystal wine decanter');
      expect(result).toBe(realismImage);
    });

    it('should attach prop reference buffers on 0-character CU/ECU prop shots (e.g. shot_038 CU on CRYSTAL_DECANTER)', async () => {
      const mannequinEditor = new MannequinEditor(provider);

      const beautyImage = Buffer.from('beauty-shot-038');
      const styledPropImage = Buffer.from('styled-decanter-cu');
      const decanterRef = Buffer.from('crystal-decanter-ref');

      const editSpy = vi.spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(styledPropImage);

      const blenderMeta = {
        characters_in_frame: [],
        props_in_frame: [
          {
            prop_id: 'CRYSTAL_DECANTER',
            object_name: 'Prop_Crystal_Decanter',
            screen_side: 'center',
            z_local: 1.1,
            box_2d: [0.35, 0.25, 0.65, 0.85],
          },
        ],
      };

      const shot038 = {
        shot_id: 'shot_038',
        shot_type: 'CU',
        subject: 'CRYSTAL_DECANTER',
        visual_details: 'Close-up on the crystal decanter on the table, dark red wine gleaming inside.',
      } as unknown as MovieShot;

      const scene = { scene_id: 'scene_01', shots: [shot038] } as unknown as MovieScene;
      const sequence = {
        movie_id: 'test_movie',
        characters: [],
        props: [
          {
            id: 'CRYSTAL_DECANTER',
            name: 'Crystal Decanter',
            visual_description: 'A heavy, multifaceted cut-crystal wine decanter with a wide base.',
          },
        ],
      } as unknown as MovieSequence;

      const characterSheets = new Map<string, Buffer>();
      const propReferences = new Map<string, Buffer>([['CRYSTAL_DECANTER', decanterRef]]);

      const result = await mannequinEditor.editShot(
        beautyImage,
        blenderMeta,
        scene,
        sequence,
        shot038,
        characterSheets,
        { propReferences }
      );

      expect(editSpy).toHaveBeenCalledTimes(1);
      expect(editSpy.mock.calls[0][0]).toBe(beautyImage);
      expect(editSpy.mock.calls[0][1]).toEqual([decanterRef]);
      expect(editSpy.mock.calls[0][2]).toContain('[PROP RESURFACING: CRYSTAL_DECANTER]');
      expect(editSpy.mock.calls[0][2]).toContain('heavy, multifaceted cut-crystal wine decanter');
      expect(result).toBe(styledPropImage);
    });

    it('should cull off-camera and character-occluded props using 3D camera frustum projection (shot_017 regression)', () => {
      const decanterRef = Buffer.from('crystal-decanter-ref');
      const candleRef = Buffer.from('decanting-candle-ref');
      const bottleRef = Buffer.from('bordeaux-bottle-ref');
      const glassRef = Buffer.from('wine-glass-ref');
      const notepadRef = Buffer.from('notepad-ref');

      const propReferences = new Map<string, Buffer>([
        ['BORDEAUX_BOTTLE', bottleRef],
        ['CRYSTAL_DECANTER', decanterRef],
        ['WINE_GLASS', glassRef],
        ['DECANTING_CANDLE', candleRef],
        ['NOTEPAD', notepadRef],
      ]);

      // Exact 3D world locations from movie 0e40986c-6cd1-4b2f-a3f1-5ce4e09df9da prop cameras
      const propWorldLocations: Record<string, [number, number, number]> = {
        BORDEAUX_BOTTLE: [-3.65, 0.34, 1.015],
        CRYSTAL_DECANTER: [-3.665, 0.78, 1.022],
        WINE_GLASS: [0.35, -0.5, 0.84],
        DECANTING_CANDLE: [-3.625, -0.088, 1.01],
        NOTEPAD: [0.045, -0.761, 0.748],
      };

      // Exact shot_017 metadata.json camera & character bounds
      const blenderMeta = {
        camera: {
          name: 'CAM_MCU_MILLER',
          focal_length_mm: 50.0,
          sensor_width_mm: 36.0,
          location: [-1.1948022842407227, 0.14604495465755463, 1.5209420919418335],
          rotation_euler_rad: [1.523772120475769, 4.656612873077393e-10, 1.4341036081314087],
        },
        characters_in_frame: [
          {
            character_id: 'MILLER',
            mannequin_color: 'red',
            screen_side: 'center',
            z_local: -1.757,
            box_2d: [0.2777, 0.1469, 0.7045, 1.0],
          },
        ],
        camera_backdrop: {
          visible_features: ['cabinet', 'wooden sideboard', 'delkarafelglas'],
        },
      };

      const shot016 = {
        shot_id: 'shot_016',
        shot_type: 'CU',
        subject: 'BORDEAUX_BOTTLE',
        blocking_anchor: 'sideboard_zone',
        visual_details:
          'Close-up on the sideboard. Miller sets the dark glass wine bottle down next to a heavy cut-crystal decanter and a small brass candle holder.',
      } as unknown as MovieShot;

      const shot017 = {
        shot_id: 'shot_017',
        shot_type: 'MCU',
        subject: 'MILLER',
        blocking_anchor: 'sideboard_zone',
        visual_details:
          'Medium close-up on Miller at the sideboard. He strikes a match and lights the small decanting candle.',
      } as unknown as MovieShot;

      const scene = {
        scene_id: 'scene_01',
        shots: [shot016, shot017],
      } as unknown as MovieScene;

      const sequence = {
        movie_id: 'test_movie',
        characters: [{ id: 'MILLER' }],
        locations: [
          {
            location_prompt:
              'A sideboard along the wall holding a 1982 Bordeaux bottle, a heavy crystal decanter, a wine glass, and a small brass candle holder.',
          },
        ],
      } as unknown as MovieSequence;

      const resolved = MannequinEditor.resolveRelevantPropsForShot(
        shot017,
        scene,
        sequence,
        blenderMeta,
        propReferences,
        propWorldLocations
      );

      // ONLY DECANTING_CANDLE (on left) and CRYSTAL_DECANTER (on right) are unoccluded in frustum!
      // BORDEAUX_BOTTLE is occluded behind MILLER, and WINE_GLASS / NOTEPAD are behind the camera.
      expect(resolved.map(p => p.id).sort()).toEqual(['CRYSTAL_DECANTER', 'DECANTING_CANDLE']);
      const candle = resolved.find(p => p.id === 'DECANTING_CANDLE')!;
      const decanter = resolved.find(p => p.id === 'CRYSTAL_DECANTER')!;
      expect(candle.screenSide).toBe('left');
      expect(decanter.screenSide).toBe('right');
      expect(decanter.box2d).toBeDefined();

      // Master location reference (!shot) must return [] so close-up props aren't composited onto wide room renders
      const masterResolved = MannequinEditor.resolveRelevantPropsForShot(
        undefined,
        scene,
        sequence,
        undefined,
        propReferences,
        propWorldLocations
      );
      expect(masterResolved).toEqual([]);
    });

    it('should detect solid-red 3D prop proxies in beautyImage and run surgical in-place prop replacement', async () => {
      const { createCanvas } = await import('canvas');
      const canvas = createCanvas(200, 112);
      const ctx = canvas.getContext('2d');
      // Neutral interior wall & sideboard background
      ctx.fillStyle = 'rgb(90, 80, 70)';
      ctx.fillRect(0, 0, 200, 112);
      // Paint solid bright-red 3D decanter placeholder on the right [0.57, 0.64, 0.76, 1.0]
      ctx.fillStyle = 'rgb(160, 20, 25)';
      ctx.fillRect(118, 74, 30, 38); // 30 * 38 = 1140 solid red pixels

      const beautyBuffer = canvas.toBuffer('image/png');

      // Output image after prop replacement has clear crystal neck (neutral grey/white)
      const replacedCanvas = createCanvas(200, 112);
      const rCtx = replacedCanvas.getContext('2d');
      rCtx.fillStyle = 'rgb(190, 190, 195)';
      rCtx.fillRect(0, 0, 200, 112);
      const replacedPropBuffer = replacedCanvas.toBuffer('image/png');

      const mockOptimizer = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (p: string) => `Optimized prompt: ${p.slice(0, 40)}`),
      };
      const mannequinEditor = new MannequinEditor(provider, mockOptimizer as any, 'nano-banana-2');

      const step1CharImage = Buffer.from('step1-char-image');
      const step3RealismImage = Buffer.from('step3-realism-image');

      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(step1CharImage) // Step 1: MILLER replacement
        .mockResolvedValueOnce(replacedPropBuffer) // Step 2: Red proxy prop replacement (CRYSTAL_DECANTER)
        .mockResolvedValueOnce(step3RealismImage); // Step 3: refineRealism

      const blenderMeta = {
        camera: {
          name: 'CAM_MCU_MILLER',
          focal_length_mm: 50.0,
          sensor_width_mm: 36.0,
          location: [-1.1948022842407227, 0.14604495465755463, 1.5209420919418335],
          rotation_euler_rad: [1.523772120475769, 4.656612873077393e-10, 1.4341036081314087],
        },
        characters_in_frame: [
          {
            character_id: 'MILLER',
            mannequin_color: 'red',
            screen_side: 'center',
            z_local: -1.757,
            box_2d: [0.2777, 0.1469, 0.7045, 1.0],
          },
        ],
      };

      const propWorldLocations: Record<string, [number, number, number]> = {
        CRYSTAL_DECANTER: [-3.665, 0.78, 1.022],
        DECANTING_CANDLE: [-3.625, -0.088, 1.01],
        BORDEAUX_BOTTLE: [-3.65, 0.34, 1.015],
      };

      const millerSheet = Buffer.from('miller-sheet');
      const decanterRef = Buffer.from('decanter-ref');
      const candleRef = Buffer.from('candle-ref');
      const bottleRef = Buffer.from('bottle-ref');

      const shot017 = {
        shot_id: 'shot_017',
        shot_type: 'MCU',
        subject: 'MILLER',
        blocking_anchor: 'sideboard_zone',
        visual_details: 'Medium close-up on Miller at the sideboard.',
      } as unknown as MovieShot;

      const scene = { scene_id: 'scene_01', shots: [shot017] } as unknown as MovieScene;
      const sequence = {
        movie_id: 'test_movie',
        characters: [{ id: 'MILLER' }],
        props: [
          { id: 'CRYSTAL_DECANTER', visual_description: 'Cut-crystal decanter half-filled with ruby wine.' },
          { id: 'DECANTING_CANDLE', visual_description: 'Silver candlestick.' },
        ],
      } as unknown as MovieSequence;

      const result = await mannequinEditor.editShot(
        beautyBuffer,
        blenderMeta,
        scene,
        sequence,
        shot017,
        new Map([['MILLER', millerSheet]]),
        {
          propReferences: new Map([
            ['CRYSTAL_DECANTER', decanterRef],
            ['DECANTING_CANDLE', candleRef],
            ['BORDEAUX_BOTTLE', bottleRef],
          ]),
          propWorldLocations,
        } as any
      );

      // Call 1: MILLER replacement
      // Call 2: Surgical red-proxy replacement for CRYSTAL_DECANTER on the right
      // Call 3: refineRealism with post-optimizer LOCKED HERO PROP appendix
      expect(editSpy).toHaveBeenCalledTimes(3);
      expect(editSpy.mock.calls[1][0]).toBe(step1CharImage);
      expect(editSpy.mock.calls[1][1]).toEqual([decanterRef]);
      expect(editSpy.mock.calls[1][2]).toContain('[LOCKED IN-PLACE TARGET COORDINATES]');
      expect(editSpy.mock.calls[1][2]).toContain('CRYSTAL_DECANTER');
      expect(editSpy.mock.calls[1][2]).toContain('on the right side');

      // Call 3 (refineRealism) must preserve the post-optimizer coordinate lock and NOT include BORDEAUX_BOTTLE
      expect(editSpy.mock.calls[2][1]).toEqual([millerSheet, decanterRef, candleRef]);
      expect(editSpy.mock.calls[2][2]).toContain('[LOCKED HERO PROP IN-PLACE COORDINATES & ZERO HALLUCINATION RULE]');
      expect(editSpy.mock.calls[2][2]).not.toContain('BORDEAUX_BOTTLE');
      expect(result).toBe(step3RealismImage);
    });

    it('should project tight 1:1 beauty prop bounds, generate scale-matched references, and retry on vertical prop overflow', async () => {
      const blenderMeta = {
        camera: {
          name: 'CAM_MCU_MILLER',
          focal_length_mm: 50.0,
          sensor_width_mm: 36.0,
          location: [-1.1948022842407227, 0.14604495465755463, 1.5209420919418335],
          rotation_euler_rad: [1.523772120475769, 4.656612873077393e-10, 1.4341036081314087],
        },
        characters_in_frame: [
          {
            character_id: 'MILLER',
            mannequin_color: 'red',
            screen_side: 'center',
            z_local: -1.757,
            box_2d: [0.2777, 0.1469, 0.7045, 1.0],
          },
        ],
      };

      const propWorldLocations: Record<string, [number, number, number]> = {
        CRYSTAL_DECANTER: [-3.665, 0.78, 1.022],
        DECANTING_CANDLE: [-3.625, -0.088, 1.01],
      };

      const frustumProps = MannequinEditor.computePropsInFrameFromCamera(blenderMeta, propWorldLocations);
      const candleFrustum = frustumProps.find(p => p.prop_id === 'DECANTING_CANDLE');
      const decanterFrustum = frustumProps.find(p => p.prop_id === 'CRYSTAL_DECANTER');

      expect(candleFrustum).toBeDefined();
      expect(decanterFrustum).toBeDefined();
      // Top of both props must stay below the horizontal wall molding (~67%), matching beauty.png (72%-79%)
      expect(candleFrustum!.box_2d[1]).toBeGreaterThanOrEqual(0.76);
      expect(candleFrustum!.bottom_crop_fraction).toBeGreaterThan(0.15);
      expect(decanterFrustum!.box_2d[1]).toBeGreaterThanOrEqual(0.72);

      // Verify scale-matched 16:9 reference generation places prop only inside its target box_2d
      const { createCanvas } = await import('canvas');
      const studioRefCanvas = createCanvas(128, 128);
      const sCtx = studioRefCanvas.getContext('2d');
      sCtx.fillStyle = 'rgb(128, 128, 128)';
      sCtx.fillRect(0, 0, 128, 128);
      sCtx.fillStyle = 'rgb(220, 190, 90)';
      sCtx.fillRect(24, 16, 80, 96);
      const studioRefBuffer = studioRefCanvas.toBuffer('image/png');

      const mannequinEditor = new MannequinEditor(provider, undefined, 'nano-banana-2');
      const scaledRefBuffer = await mannequinEditor.prepareScaleMatchedPropReference({
        id: 'DECANTING_CANDLE',
        buffer: studioRefBuffer,
        screenSide: 'left',
        box2d: candleFrustum!.box_2d,
        bottomCropFraction: candleFrustum!.bottom_crop_fraction,
      });
      expect(scaledRefBuffer.equals(studioRefBuffer)).toBe(false);

      // Verify hasPropVerticalOverflow detects when a prop is stretched above box_2d[1] into the wall
      const beforeCanvas = createCanvas(200, 112);
      const bCtx = beforeCanvas.getContext('2d');
      bCtx.fillStyle = 'rgb(70, 65, 60)';
      bCtx.fillRect(0, 0, 200, 112);
      const beforeBuf = beforeCanvas.toBuffer('image/png');

      const overflowCanvas = createCanvas(200, 112);
      const oCtx = overflowCanvas.getContext('2d');
      oCtx.fillStyle = 'rgb(70, 65, 60)';
      oCtx.fillRect(0, 0, 200, 112);
      // Draw an oversized prop neck/flame extending above y = 0.78 up to y = 0.58 within x = [0.13, 0.23]
      oCtx.fillStyle = 'rgb(240, 210, 150)';
      oCtx.fillRect(28, 66, 16, 20);
      const overflowBuf = overflowCanvas.toBuffer('image/png');

      const hasOverflow = await mannequinEditor.hasPropVerticalOverflow(
        beforeBuf,
        overflowBuf,
        candleFrustum!.box_2d
      );
      expect(hasOverflow).toBe(true);
    });

    it('should dynamically relocate a shifted red 3D prop proxy after character replacement and composite its glass contour without studio background box (shot_029 regression)', async () => {
      const { createCanvas, loadImage } = await import('canvas');

      // 1. Create a 320x180 scene image simulating shot_029 after character replacement:
      //    - Original beauty box2d [0.70, 0.58, 0.74, 0.69] is now covered by Julian's dark grey wool coat
      //    - The solid-red 3D carafe placeholder was shifted horizontally to [0.56, 0.52, 0.62, 0.66]
      const W = 320;
      const H = 180;
      const sceneCanvas = createCanvas(W, H);
      const sCtx = sceneCanvas.getContext('2d');
      sCtx.fillStyle = 'rgb(75, 65, 55)'; // warm interior wall/sideboard
      sCtx.fillRect(0, 0, W, H);
      sCtx.fillStyle = 'rgb(42, 42, 46)'; // Julian's dark grey wool coat covering x = 0.65..0.85
      sCtx.fillRect(Math.round(0.65 * W), Math.round(0.32 * H), Math.round(0.2 * W), Math.round(0.68 * H));
      // Shifted solid-red 3D carafe at x = [180..198] (0.5625..0.6188), y = [94..119] (0.5222..0.6611)
      sCtx.fillStyle = 'rgb(165, 22, 24)';
      sCtx.fillRect(180, 94, 18, 25); // 450 solid bright-red pixels
      const shiftedTurnBuffer = sceneCanvas.toBuffer('image/png');

      // 2. Create a 128x128 prop reference image with a radial spotlight gradient background
      //    and a clear crystal neck + ruby lower bowl in the center
      const refCanvas = createCanvas(128, 128);
      const rCtx = refCanvas.getContext('2d');
      for (let y = 0; y < 128; y++) {
        for (let x = 0; x < 128; x++) {
          // Radial studio spotlight gradient (brighter in center than corners)
          const dx = (x - 64) / 64;
          const dy = (y - 64) / 64;
          const v = Math.round(180 - 45 * (dx * dx + dy * dy));
          rCtx.fillStyle = `rgb(${v}, ${v}, ${v + 4})`;
          rCtx.fillRect(x, y, 1, 1);
        }
      }
      // Clear crystal neck (x = 52..76, y = 18..64) with crisp bright glass edges
      rCtx.fillStyle = 'rgb(245, 245, 250)';
      rCtx.fillRect(52, 18, 24, 46);
      // Wide lower bowl with ruby wine (x = 34..94, y = 64..112)
      rCtx.fillStyle = 'rgb(155, 18, 32)';
      rCtx.fillRect(34, 64, 60, 48);
      const decanterStudioRef = refCanvas.toBuffer('image/png');

      const mannequinEditor = new MannequinEditor(provider, undefined, 'nano-banana-2');
      const prop: any = {
        id: 'CRYSTAL_DECANTER',
        buffer: decanterStudioRef,
        screenSide: 'right',
        // Stale beauty.png box2d (now covered by Julian's dark grey coat)
        box2d: [0.7, 0.5778, 0.7438, 0.6861] as [number, number, number, number],
        isRedProxy: true,
      };

      const composited = await mannequinEditor.compositeRedProxyFromReference(shiftedTurnBuffer, prop);
      expect(composited).not.toBeNull();

      // Verify prop.box2d and prop.screenSide were dynamically updated to the shifted red proxy cluster
      expect(prop.box2d[0]).toBeCloseTo(180 / W, 2);
      expect(prop.box2d[1]).toBeCloseTo(94 / H, 2);
      expect(prop.box2d[2]).toBeCloseTo(198 / W, 2);
      expect(prop.box2d[3]).toBeCloseTo(119 / H, 2);
      expect(prop.screenSide).toBe('center');

      // Verify the upper neck region in the composited image is no longer solid red (replaced by clear crystal)
      const compImg = await loadImage(composited!);
      const checkCanvas = createCanvas(W, H);
      const cCtx = checkCanvas.getContext('2d');
      cCtx.drawImage(compImg, 0, 0);
      const cData = cCtx.getImageData(0, 0, W, H).data;

      let remainingBrightRedInNeck = 0;
      for (let y = 95; y < 104; y++) {
        for (let x = 180; x < 198; x++) {
          const idx = (y * W + x) * 4;
          if (cData[idx] > 130 && cData[idx] > cData[idx + 1] * 2.2) {
            remainingBrightRedInNeck++;
          }
        }
      }
      expect(remainingBrightRedInNeck).toBe(0);
    });

    it('should not falsely cull CRYSTAL_DECANTER when JULIAN stands in side profile next to the sideboard (shot_041 regression)', () => {
      const mannequinEditor = new MannequinEditor(provider, undefined, 'nano-banana-2');

      const shot041Meta = {
        shot_id: 'shot_041',
        camera: {
          name: 'CAM_2S_MILLER',
          focal_length_mm: 26.899999618530273,
          sensor_width_mm: 36.0,
          sensor_height_mm: 24.0,
          location: [-0.27733153104782104, 0.3500000238418579, 1.5209420919418335],
          rotation_euler_rad: [1.497954249382019, -0.0, 1.5707963705062866],
        },
        characters_in_frame: [
          {
            character_id: 'MILLER',
            mannequin_color: 'red',
            screen_side: 'left',
            facing_direction: 'facing right (side profile)',
            z_local: -2.521,
            box_2d: [0.2827, 0.3172, 0.4339, 1.0] as [number, number, number, number],
          },
          {
            character_id: 'JULIAN',
            mannequin_color: 'green',
            screen_side: 'right',
            facing_direction: 'facing left (side profile)',
            z_local: -2.521,
            box_2d: [0.5661, 0.3172, 0.7173, 1.0] as [number, number, number, number],
          },
        ],
      };

      const shot041 = {
        shot_id: 'shot_041',
        shot_type: '2S',
        subject: 'MILLER',
        blocking_anchor: 'sideboard_zone',
        visual_details: 'Two-shot profile of Miller and Julian standing on opposite sides of the sideboard.',
      } as unknown as MovieShot;

      const scene = {
        scene_id: 'scene_01',
        shots: [shot041],
      } as unknown as MovieScene;

      const sequence = {
        movie_id: 'test-movie',
        characters: [{ id: 'MILLER' }, { id: 'JULIAN' }],
        locations: [
          {
            location_prompt:
              'A sideboard along the wall holding a 1982 Bordeaux bottle, a heavy crystal decanter, a wine glass, and a small brass candle holder.',
          },
        ],
      } as unknown as MovieSequence;

      const propRefs = new Map<string, Buffer>([
        ['BORDEAUX_BOTTLE', Buffer.from('bordeaux-ref')],
        ['CRYSTAL_DECANTER', Buffer.from('decanter-ref')],
        ['DECANTING_CANDLE', Buffer.from('candle-ref')],
      ]);
      const propWorldLocs: Record<string, [number, number, number]> = {
        BORDEAUX_BOTTLE: [-3.65, 0.34, 1.015],
        CRYSTAL_DECANTER: [-3.665, 0.78, 1.022],
        DECANTING_CANDLE: [-3.625, -0.088, 1.01],
      };

      const resolved = mannequinEditor.resolveRelevantPropsForShot(
        shot041,
        scene,
        sequence,
        shot041Meta,
        propRefs,
        propWorldLocs
      );
      const resolvedIds = resolved.map((p) => p.id);
      expect(resolvedIds).toContain('BORDEAUX_BOTTLE');
      expect(resolvedIds).toContain('CRYSTAL_DECANTER');
      expect(resolvedIds).toContain('DECANTING_CANDLE');
    });

    it('should pre-composite front-facing wine bottle label onto 90-degree sideways UV bottle proxy, match top-crop in Image 2, and skip continuity pass on pure prop ECU shots (shot_043 regression)', async () => {
      const { createCanvas, loadImage } = await import('canvas');

      // 1. Simulate shot_043 beauty.png (320x180):
      //    - Top-cropped dark bottle cylinder at x = [125..205] (39%..64%), y = [0..157] (0%..87%)
      //    - Baked 3D UV label is rotated 90 deg sideways on the left profile edge x = [125..134], y = [68..108]
      //    - Front cylinder x = [135..205] is solid pitch-black (rgb(8, 8, 5))
      const W = 320;
      const H = 180;
      const beautyCanvas = createCanvas(W, H);
      const bCtx = beautyCanvas.getContext('2d');
      bCtx.fillStyle = 'rgb(72, 60, 52)'; // sideboard & wall
      bCtx.fillRect(0, 0, W, H);
      // Pitch-black bottle body (x = 125..205, y = 0..157)
      bCtx.fillStyle = 'rgb(8, 8, 5)';
      bCtx.fillRect(125, 0, 80, 157);
      // Sideways white UV stripe along left profile edge (x = 125..134, y = 68..108)
      bCtx.fillStyle = 'rgb(215, 215, 215)';
      bCtx.fillRect(125, 68, 9, 40);
      const beautyBuf = beautyCanvas.toBuffer('image/png');

      // 2. Simulate BORDEAUX_BOTTLE/reference.png (128x128):
      //    - Neutral grey studio background rgb(126, 126, 126)
      //    - Full bottle silhouette x = [42..86], y = [12..118]
      //    - Front-facing cream aged paper label + barcode across x = [44..84], y = [58..88]
      //    - Concave purple sediment punt at base x = [46..82], y = [104..116]
      const refCanvas = createCanvas(128, 128);
      const rCtx = refCanvas.getContext('2d');
      rCtx.fillStyle = 'rgb(126, 126, 126)';
      rCtx.fillRect(0, 0, 128, 128);
      // Bottle neck & shoulders (y = 12..58)
      rCtx.fillStyle = 'rgb(18, 28, 16)';
      rCtx.fillRect(56, 12, 16, 30);
      rCtx.fillRect(42, 42, 44, 76);
      // Front-facing aged paper label across full front width (x = 44..84, y = 58..88)
      rCtx.fillStyle = 'rgb(218, 204, 172)';
      rCtx.fillRect(44, 58, 40, 30);
      // Purple sediment punt at base (x = 46..82, y = 104..116)
      rCtx.fillStyle = 'rgb(95, 22, 68)';
      rCtx.fillRect(46, 104, 36, 12);
      const bottleStudioRef = refCanvas.toBuffer('image/png');

      const stylizedStep0Buffer = Buffer.from('stylized-step0-bordeaux-ecu');
      const editSpy = vi.spyOn(provider, 'editMannequin').mockResolvedValueOnce(stylizedStep0Buffer);

      const mannequinEditor = new MannequinEditor(provider, undefined, 'nano-banana-2');

      const shot043Meta = {
        camera: {
          name: 'CAM_ECU_BORDEAUX_BOTTLE',
          focal_length_mm: 85.0,
          sensor_width_mm: 36.0,
          location: [-2.85, 0.34, 1.07],
          rotation_euler_rad: [1.5583, 0.0, 1.5708],
        },
        characters_in_frame: [
          {
            character_id: 'MILLER',
            mannequin_color: 'red',
            screen_side: 'left',
            z_local: -0.95,
            box_2d: [0.0, 0.0, 0.25, 1.0],
          },
        ],
      };

      const shot043 = {
        shot_id: 'shot_043',
        shot_type: 'ECU',
        subject: 'BORDEAUX_BOTTLE',
        visual_details: 'Extreme close-up on the base of the 1982 Bordeaux bottle resting on the sideboard.',
      } as unknown as MovieShot;

      const scene = { scene_id: 'scene_01', shots: [shot043] } as unknown as MovieScene;
      const sequence = {
        movie_id: 'test_movie',
        characters: [{ id: 'MILLER' }],
        props: [
          {
            id: 'BORDEAUX_BOTTLE',
            visual_description:
              'Antique dark-green glass 1982 Bordeaux bottle with aged paper label, centered barcode sticker, and dense purple sediment in the punt.',
          },
        ],
      } as unknown as MovieSequence;

      const result = await mannequinEditor.editShot(
        beautyBuf,
        shot043Meta,
        scene,
        sequence,
        shot043,
        new Map([['MILLER', Buffer.from('miller-sheet')]]),
        {
          propReferences: new Map([['BORDEAUX_BOTTLE', bottleStudioRef]]),
          propWorldLocations: { BORDEAUX_BOTTLE: [-3.65, 0.34, 1.015] },
          continuityReference: Buffer.from('wide-room-location-ref'),
        } as any
      );

      // 1. Pure prop ECU shot must skip Step 1 Location Continuity pass so wide room ref doesn't overwrite the bottle
      expect(editSpy).toHaveBeenCalledTimes(1);
      expect(result).toBe(stylizedStep0Buffer);

      // 2. Verify prompt has top-crop lock (not contradictory "stay below 0%" or "bottom cropped at 100%")
      const step0Prompt = editSpy.mock.calls[0][2];
      expect(step0Prompt).toContain('cropped by the top frame border at vertical 0%');
      expect(step0Prompt).toContain('front-facing rectangular aged paper label');
      expect(step0Prompt).not.toContain('MUST NOT extend above vertical 0%');
      expect(step0Prompt).not.toContain('cropped by the bottom frame border at vertical 100%');

      // 3. Verify input image_1 passed to Step 0 has the front-facing cream label composited across the center of the bottle
      const step0InputImg = await loadImage(editSpy.mock.calls[0][0]);
      const checkCanvas = createCanvas(W, H);
      const cCtx = checkCanvas.getContext('2d');
      cCtx.drawImage(step0InputImg, 0, 0);
      const cData = cCtx.getImageData(0, 0, W, H).data;
      // Center of bottle label at x = 165, y = 45 should now be warm cream label (not pitch-black rgb(8,8,5))
      const centerIdx = (45 * W + 165) * 4;
      expect(cData[centerIdx]).toBeGreaterThan(100);
    });

    it('should prevent mahogany wood false-positive isRedProxy, gate non-subject pocket props, lock flat tabletop perspective, cull edge-clipped/occluded bottles, and lock full DNA wardrobe (shot_003/008/009/010/026/030/037 regressions)', async () => {
      const { createCanvas } = await import('canvas');
      const W = 320;
      const H = 180;

      // 1. Create a scene with warm reddish-brown mahogany wood (rgb(138, 56, 30)) on the table & sideboard
      //    and a tight crimson 3D carafe proxy (rgb(168, 20, 22)) at x = [194..212] (0.606..0.6625), y = [94..118] (0.522..0.6556)
      const beautyCanvas = createCanvas(W, H);
      const bCtx = beautyCanvas.getContext('2d');
      bCtx.fillStyle = 'rgb(138, 56, 30)'; // warm reddish-brown mahogany tabletop/sideboard
      bCtx.fillRect(0, 0, W, H);
      bCtx.fillStyle = 'rgb(168, 20, 22)'; // pure crimson 3D carafe proxy
      bCtx.fillRect(194, 94, 18, 24);
      const beautyBuf = beautyCanvas.toBuffer('image/png');

      const mannequinEditor = new MannequinEditor(provider, undefined, 'nano-banana-2');

      const propRefs = new Map<string, Buffer>([
        ['PENLIGHT', Buffer.from('penlight-ref')],
        ['PENCIL', Buffer.from('pencil-ref')],
        ['NOTEPAD', Buffer.from('notepad-ref')],
        ['CRYSTAL_DECANTER', Buffer.from('decanter-ref')],
        ['BORDEAUX_BOTTLE', Buffer.from('bottle-ref')],
      ]);

      // 2. shot_003 (OTS on MILLER): PENLIGHT, PENCIL, NOTEPAD in props_in_frame must NOT be attached because they are non-subject pocket props
      const shot003Resolved = mannequinEditor.resolveRelevantPropsForShot(
        { shot_id: 'shot_003', shot_type: 'OTS', subject: 'MILLER' } as any,
        { scene_id: 'scene_01', shots: [] } as any,
        { movie_id: 'm1', characters: [] } as any,
        {
          props_in_frame: [
            { prop_id: 'PENLIGHT', screen_side: 'right', z_local: -2.9, box_2d: [0.749, 0.648, 0.785, 0.653] },
            { prop_id: 'PENCIL', screen_side: 'right', z_local: -3.0, box_2d: [0.718, 0.642, 0.752, 0.653] },
            { prop_id: 'NOTEPAD', screen_side: 'right', z_local: -2.95, box_2d: [0.713, 0.644, 0.807, 0.674] },
          ],
        },
        propRefs
      );
      expect(shot003Resolved).toEqual([]);

      // 3. shot_008 (INSERT on NOTEPAD): ONLY NOTEPAD (primary subject) is resolved; PENCIL and PENLIGHT are gated out,
      //    and NOTEPAD is NOT falsely flagged as isRedProxy on the mahogany tabletop
      const shot008Resolved = mannequinEditor.resolveRelevantPropsForShot(
        { shot_id: 'shot_008', shot_type: 'INSERT', subject: 'NOTEPAD' } as any,
        { scene_id: 'scene_01', shots: [] } as any,
        { movie_id: 'm1', characters: [] } as any,
        {
          props_in_frame: [
            { prop_id: 'NOTEPAD', screen_side: 'center', z_local: -1.16, box_2d: [0.3383, 0.4449, 0.6388, 0.5707] },
            { prop_id: 'PENCIL', screen_side: 'left', z_local: -1.16, box_2d: [0.2367, 0.4701, 0.3916, 0.5629] },
            { prop_id: 'PENLIGHT', screen_side: 'center', z_local: -1.24, box_2d: [0.5435, 0.4442, 0.6368, 0.5023] },
          ],
        },
        propRefs
      );
      expect(shot008Resolved.map(p => p.id)).toEqual(['NOTEPAD']);

      const shot008Analyzed = await mannequinEditor.analyzeVisiblePropsInImage(shot008Resolved, beautyBuf, null);
      expect(shot008Analyzed).toHaveLength(1);
      expect(shot008Analyzed[0].isRedProxy).toBe(false);
      expect(shot008Analyzed[0].box2d).toEqual([0.3383, 0.4449, 0.6388, 0.5707]);
      const appendix008 = (mannequinEditor as any).buildLockedPropPromptAppendix(shot008Analyzed, 0);
      expect(appendix008).toContain('CRITICAL FLAT TABLETOP PERSPECTIVE LOCK: NOTEPAD lies 100% FLAT HORIZONTALLY');

      // 4. shot_009 / shot_030 end_frame: CRYSTAL_DECANTER on mahogany sideboard tightens to exact crimson proxy pixels
      //    without expanding into surrounding mahogany wood, and edge-clipped BORDEAUX_BOTTLE in shot_010 is culled
      const shot010And030Analyzed = await mannequinEditor.analyzeVisiblePropsInImage(
        [
          {
            id: 'CRYSTAL_DECANTER',
            buffer: Buffer.from('decanter-ref'),
            screenSide: 'right',
            box2d: [0.5955, 0.5158, 0.6733, 0.6848],
          },
          {
            id: 'BORDEAUX_BOTTLE',
            buffer: Buffer.from('bottle-ref'),
            screenSide: 'left',
            box2d: [0.0, 0.5545, 0.0365, 0.7173],
          },
        ],
        beautyBuf,
        null
      );
      // Edge-clipped BORDEAUX_BOTTLE (width 3.65% at x=0.0 with no bottle pixels) is culled!
      expect(shot010And030Analyzed.map(p => p.id)).toEqual(['CRYSTAL_DECANTER']);
      expect(shot010And030Analyzed[0].isRedProxy).toBe(true);
      // Tightly matches the 194..212, 94..118 crimson proxy rather than expanding into mahogany wood!
      expect(shot010And030Analyzed[0].box2d![0]).toBeCloseTo(194 / W, 2);
      expect(shot010And030Analyzed[0].box2d![1]).toBeCloseTo(94 / H, 2);
      expect(shot010And030Analyzed[0].box2d![2]).toBeCloseTo(212 / W, 2);
      expect(shot010And030Analyzed[0].box2d![3]).toBeCloseTo(118 / H, 2);

      // 5. shot_026: When explicit props_in_frame is present (and excludes BORDEAUX_BOTTLE behind JULIAN),
      //    computePropsInFrameFromCamera must NOT re-inject BORDEAUX_BOTTLE from propWorldLocations
      const shot026Resolved = mannequinEditor.resolveRelevantPropsForShot(
        { shot_id: 'shot_026', shot_type: '2S', subject: 'MILLER' } as any,
        { scene_id: 'scene_01', shots: [] } as any,
        { movie_id: 'm1', characters: [{ id: 'JULIAN' }] } as any,
        {
          camera: {
            name: 'CAM_2S_MILLER',
            focal_length_mm: 35.0,
            sensor_width_mm: 36.0,
            location: [-0.27, 0.35, 1.52],
            rotation_euler_rad: [1.49, 0.0, 1.57],
          },
          characters_in_frame: [
            {
              character_id: 'JULIAN',
              mannequin_color: 'green',
              screen_side: 'right',
              z_local: -3.55,
              box_2d: [0.6886, 0.3705, 0.8185, 1.0],
            },
          ],
          props_in_frame: [
            { prop_id: 'CRYSTAL_DECANTER', screen_side: 'right', z_local: -3.66, box_2d: [0.60, 0.52, 0.66, 0.66] },
          ],
        },
        propRefs,
        {
          BORDEAUX_BOTTLE: [-3.65, 0.34, 1.015],
          CRYSTAL_DECANTER: [-3.665, 0.78, 1.022],
        }
      );
      expect(shot026Resolved.map(p => p.id)).toEqual(['CRYSTAL_DECANTER']);

      // 6. shot_037: Full comma-separated wardrobe extracted from JULIAN's dna_prompt and locked post-optimizer
      const mockOpt = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (p: string) => `Optimized: ${p.slice(0, 30)}`),
      };
      const editorWithOpt = new MannequinEditor(provider, mockOpt as any, 'nano-banana-2');
      const editSpy = vi.spyOn(provider, 'editMannequin').mockResolvedValue(Buffer.from('styled-julian'));

      await editorWithOpt.editShot(
        Buffer.from('beauty-037'),
        {
          characters_in_frame: [
            {
              character_id: 'JULIAN',
              mannequin_color: 'green',
              screen_side: 'center',
              role_in_shot: 'subject',
              facing_camera: true,
              z_local: -1.5,
              box_2d: [0.22, 0.08, 0.79, 1.0],
            },
          ],
        },
        { scene_id: 'scene_01', shots: [], scene_bible: { cast: [] } } as any,
        {
          movie_id: 'm1',
          characters: [
            {
              id: 'JULIAN',
              dna_prompt:
                'Impeccably groomed patrician wine collector in his late 40s, wearing a bespoke charcoal cashmere turtleneck under a tailored tweed blazer., wearing Bespoke charcoal cashmere turtleneck, tailored charcoal tweed blazer, dark wool trousers, gold dress watch.',
            },
          ],
        } as any,
        { shot_id: 'shot_037', shot_type: 'MCU', subject: 'JULIAN' } as any,
        new Map([['JULIAN', Buffer.from('julian-dna-sheet')]])
      );

      const julianStepPrompt = editSpy.mock.calls[0][2];
      expect(julianStepPrompt).toContain('[LOCKED CHARACTER WARDROBE & REFERENCE SHEET LIKENESS — JULIAN]');
      expect(julianStepPrompt).toContain(
        'Bespoke charcoal cashmere turtleneck, tailored charcoal tweed blazer, dark wool trousers, gold dress watch'
      );

      // 7. shot_026 midpoint: JULIAN in midground (box_2d[3]=0.708) and MILLER in foreground (box_2d[3]=1.0, facing_camera: false)
      editSpy.mockClear();
      await editorWithOpt.editShot(
        Buffer.from('beauty-026-mid'),
        {
          characters_in_frame: [
            {
              character_id: 'JULIAN',
              mannequin_color: 'green',
              screen_side: 'left',
              role_in_shot: 'co_subject',
              facing_camera: true,
              facing_direction: 'facing camera',
              z_local: -4.439,
              box_2d: [0.311, 0.422, 0.362, 0.708],
            },
            {
              character_id: 'MILLER',
              mannequin_color: 'red',
              screen_side: 'right',
              role_in_shot: 'subject',
              facing_camera: false,
              facing_direction: 'facing right (side profile)',
              z_local: -1.894,
              box_2d: [0.7302, 0.3917, 0.8589, 1.0],
            },
          ],
        },
        { scene_id: 'scene_01', shots: [], scene_bible: { cast: [] } } as any,
        {
          movie_id: 'm1',
          characters: [
            {
              id: 'JULIAN',
              dna_prompt:
                'Handsome silver-fox patrician man in his late 50s, wearing Bespoke charcoal cashmere turtleneck, tailored charcoal tweed blazer, dark wool trousers.',
            },
            {
              id: 'MILLER',
              dna_prompt:
                'Rumpled working-class police lieutenant in his early 60s, wearing Heavy khaki-tan cotton trench coat, faded yellow shirt, crooked brown tie, worn brown leather shoes.',
            },
          ],
        } as any,
        { shot_id: 'shot_026', shot_type: 'MWS', subject: 'MILLER JULIAN' } as any,
        new Map([
          ['JULIAN', Buffer.from('julian-dna-sheet')],
          ['MILLER', Buffer.from('miller-dna-sheet')],
        ]),
        {
          isEndFrame: true,
          walkingCharacterIds: new Set(['MILLER']),
        }
      );

      const julianMidPrompt = editSpy.mock.calls[0][2];
      expect(julianMidPrompt).toContain('FOOT GROUNDING & 2D BOUNDING BOX LOCK');
      expect(julianMidPrompt).toContain('vertical 42% to 71%, horizontal 31% to 36%');

      const millerMidPrompt = editSpy.mock.calls[1][2];
      expect(millerMidPrompt).toContain('three-quarter back-right profile');
      expect(millerMidPrompt).toContain('"Full Body Back" center panel');
      expect(millerMidPrompt).toContain('CRITICAL OUTWARD EXIT ORIENTATION');
      expect(millerMidPrompt).toContain('BOTTOM FRAME CROP LOCK');
      expect(millerMidPrompt).not.toContain('faded yellow shirt');
      expect(millerMidPrompt).not.toContain('crooked brown tie');
      expect(millerMidPrompt).not.toContain('worn brown leather shoes');

      // 8. shot_004: MILLER in distant background archway (z_local=-5.847, box_2d=[0.5129, 0.4229, 0.5546, 0.6907])
      // with lower legs occluded behind foreground seated JULIAN (z_local=-2.137, box_2d=[0.3541, 0.4123, 0.5477, 1.0])
      editSpy.mockClear();
      await editorWithOpt.editShot(
        Buffer.from('beauty-004'),
        {
          camera: { name: 'CAM_OTS_MILLER', focal_length_mm: 18.4 },
          characters_in_frame: [
            {
              character_id: 'JULIAN',
              mannequin_color: 'green',
              screen_side: 'center',
              role_in_shot: 'ots_foreground',
              facing_camera: false,
              facing_direction: 'three-quarter back-right profile',
              posture: 'sitting',
              z_local: -2.137,
              box_2d: [0.3541, 0.4123, 0.5477, 1.0],
            },
            {
              character_id: 'MILLER',
              mannequin_color: 'red',
              screen_side: 'center',
              role_in_shot: 'subject',
              facing_camera: true,
              facing_direction: 'frontal torso view (gaze directed off-axis)',
              posture: 'standing',
              z_local: -5.847,
              box_2d: [0.5129, 0.4229, 0.5546, 0.6907],
            },
          ],
        },
        { scene_id: 'scene_01', shots: [], scene_bible: { cast: [] } } as any,
        {
          movie_id: 'm1',
          characters: [
            {
              id: 'JULIAN',
              dna_prompt:
                'Handsome silver-fox patrician man in his late 50s, wearing Bespoke charcoal cashmere turtleneck, tailored charcoal tweed blazer, dark wool trousers.',
            },
            {
              id: 'MILLER',
              dna_prompt:
                'Rumpled working-class police lieutenant in his early 60s, wearing Heavy khaki-tan cotton trench coat, faded yellow dress shirt, dark brown necktie, dark leather Oxford shoes.',
            },
          ],
        } as any,
        { shot_id: 'shot_004', shot_type: 'OTS', subject: 'MILLER' } as any,
        new Map([
          ['JULIAN', Buffer.from('julian-dna-sheet')],
          ['MILLER', Buffer.from('miller-dna-sheet')],
        ]),
        {
          continuityReference: Buffer.from('loc-ref'),
        }
      );

      const miller004Prompt = editSpy.mock.calls[0][2];
      expect(miller004Prompt).toContain('HEADROOM & DOORWAY CLEARANCE LOCK');
      expect(miller004Prompt).toContain('LOWER-BODY OCCLUSION & DISTANT SCALE LOCK');
      expect(miller004Prompt).toContain('5.8m background depth');
      expect(miller004Prompt).not.toContain('shoes/feet MUST rest on the floor at 69%');
      expect(miller004Prompt).not.toContain('dark leather Oxford shoes');

      const realism004Prompt = editSpy.mock.calls[2][2];
      expect(realism004Prompt).toContain('[LOCKED CHARACTER 2D BOUNDING BOXES & DEPTH PLANES — STRICT 1:1 SCALE]');
      expect(realism004Prompt).toContain('horizontal 51%–55% (4% frame width), vertical 42%–69%');

      const continuity004Prompt = editSpy.mock.calls[3][2];
      expect(continuity004Prompt).toContain('[LOCKED CHARACTER 2D BOUNDING BOXES & DEPTH PLANES — STRICT 1:1 SCALE]');

      // 9. shot_010 start/end regression:
      //    (a) Cull character-occluded BORDEAUX_BOTTLE sliver (<1.2% frame width) peeking under MILLER's arm
      //    (b) Exclude RED mannequin ID pixels when locating/pre-compositing overlapping CRYSTAL_DECANTER in end_frame
      //    (c) Do not attach intraShotStyleReference to Step 1 on moving/panning end_frame, and enforce empty-hands lock
      const idCanvas010 = createCanvas(W, H);
      const idCtx010 = idCanvas010.getContext('2d');
      idCtx010.fillStyle = 'rgb(0, 0, 0)';
      idCtx010.fillRect(0, 0, W, H);
      // RED mannequin at x = [74..132] (0.231..0.4125)
      idCtx010.fillStyle = 'rgb(255, 0, 0)';
      idCtx010.fillRect(74, 40, 58, 140);
      const idBuf010 = idCanvas010.toBuffer('image/png');

      const beautyEndCanvas010 = createCanvas(W, H);
      const bEndCtx010 = beautyEndCanvas010.getContext('2d');
      bEndCtx010.fillStyle = 'rgb(110, 82, 62)';
      bEndCtx010.fillRect(0, 0, W, H);
      // RED mannequin in beauty_end at x = [74..132]
      bEndCtx010.fillStyle = 'rgb(185, 18, 18)';
      bEndCtx010.fillRect(74, 40, 58, 140);
      // Overlapping RED 3D crystal decanter proxy peeking out to the right of Miller at x = [132..144] (0.4125..0.45), y = [96..128]
      bEndCtx010.fillStyle = 'rgb(168, 20, 22)';
      bEndCtx010.fillRect(120, 96, 24, 32);
      // Narrow 2px dark bottle sliver peeking in gap under arm at x = [132..134]
      bEndCtx010.fillStyle = 'rgb(8, 8, 5)';
      bEndCtx010.fillRect(110, 96, 24, 34);
      const beautyEndBuf010 = beautyEndCanvas010.toBuffer('image/png');

      const analyzed010 = await mannequinEditor.analyzeVisiblePropsInImage(
        [
          {
            id: 'BORDEAUX_BOTTLE',
            buffer: Buffer.from('bottle-ref'),
            screenSide: 'center',
            box2d: [110 / W, 96 / H, 134 / W, 130 / H],
          },
          {
            id: 'CRYSTAL_DECANTER',
            buffer: Buffer.from('decanter-ref'),
            screenSide: 'center',
            box2d: [120 / W, 96 / H, 144 / W, 128 / H],
          },
        ],
        beautyEndBuf010,
        idBuf010
      );
      // BORDEAUX_BOTTLE sliver (2px unoccluded out of 24px behind RED mannequin) is culled; CRYSTAL_DECANTER (12px unoccluded on right) is kept!
      expect(analyzed010.map(p => p.id)).toEqual(['CRYSTAL_DECANTER']);
      expect(analyzed010[0].box2d![0]).toBeCloseTo(134 / W, 2);
      expect(analyzed010[0].box2d![2]).toBeCloseTo(144 / W, 2);

      // Verify locateRedProxyClusterInImage with idBuf010 ignores any residual RED mannequin pixels at x=[86..106]
      // and locks strictly to the unoccluded decanter on the right of Miller at x=[132..144]
      const located010 = await mannequinEditor.locateRedProxyClusterInImage(
        beautyEndBuf010,
        analyzed010[0].box2d,
        idBuf010
      );
      expect(located010).not.toBeNull();
      expect(located010!.minX).toBeGreaterThanOrEqual(132);
      expect(located010!.maxX).toBeLessThanOrEqual(144);

      editSpy.mockClear();
      await editorWithOpt.editShot(
        Buffer.from('beauty-010-end'),
        {
          camera: { name: 'CAM_MS_MILLER', focal_length_mm: 55 },
          characters_in_frame: [
            {
              character_id: 'MILLER',
              mannequin_color: 'red',
              screen_side: 'left',
              role_in_shot: 'subject',
              facing_camera: true,
              posture: 'standing',
              z_local: -2.51,
              box_2d: [0.2322, 0.229, 0.4383, 1.0],
            },
          ],
        },
        { scene_id: 'scene_01', shots: [], scene_bible: { cast: [] }, world_states: [{ beat_id: 'beat_2', characters: [{ id: 'MILLER', props_held: [] }] }] } as any,
        {
          movie_id: 'm1',
          characters: [
            {
              id: 'MILLER',
              dna_prompt: 'Police lieutenant wearing Heavy khaki-tan cotton trench coat.',
            },
          ],
        } as any,
        {
          shot_id: 'shot_010',
          beat: 'beat_2',
          shot_type: 'MS',
          subject: 'MILLER',
          visual_details:
            'MILLER stands at the wooden sideboard, squinting down at his dog-eared notepad held open in his palm and tapping the page with his chewed yellow pencil.',
        } as any,
        new Map([['MILLER', Buffer.from('miller-dna-sheet')]]),
        {
          frameRole: 'end',
          intraShotStyleReference: Buffer.from('styled-base-010'),
        } as any
      );

      // Step 1 on moving end_frame must NOT attach intraShotStyleReference (styled_base.png) as a cutback plate
      expect(editSpy.mock.calls[0][1]).toEqual([Buffer.from('miller-dna-sheet')]);
      const miller010EndPrompt = editSpy.mock.calls[0][2];
      expect(miller010EndPrompt).toContain('[LOCKED ARM POSE & EMPTY-HANDS CONTINUITY — MILLER]');
      expect(miller010EndPrompt).toContain('NEVER raise or bend MILLER\'s arms/hands to hold a prop or object described in [SHOT_DELTA]');
      expect(miller010EndPrompt).not.toContain('[CAMERA CUTBACK & PLATE CONTINUITY LOCK]');
    });

    it('should cull headless border-clipped non-subject mannequin slivers and erase them from beauty plate (shot_026 regression)', async () => {
      const { createCanvas, loadImage } = await import('canvas');
      const W = 200;
      const H = 100;

      // Create beauty plate: warm wall (top) + sideboard (bottom), RED Miller in center [70..126, 12..100],
      // and headless GREEN Julian sliver clipping right edge [193..199, 54..100]
      const beautyCanvas = createCanvas(W, H);
      const bctx = beautyCanvas.getContext('2d');
      bctx.fillStyle = 'rgb(213, 189, 168)';
      bctx.fillRect(0, 0, W, 80);
      bctx.fillStyle = 'rgb(163, 117, 80)';
      bctx.fillRect(0, 80, W, 20);
      bctx.fillStyle = 'rgb(220, 30, 25)';
      bctx.fillRect(70, 12, 56, 88);
      bctx.fillStyle = 'rgb(30, 175, 40)';
      bctx.fillRect(193, 54, 7, 46);
      const beautyBuf026 = beautyCanvas.toBuffer('image/png');

      // Create ID pass plate: black background, RED Miller [70..126, 12..100], GREEN Julian sliver [193..199, 54..100]
      const idCanvas = createCanvas(W, H);
      const ictx = idCanvas.getContext('2d');
      ictx.fillStyle = 'rgb(0, 0, 0)';
      ictx.fillRect(0, 0, W, H);
      ictx.fillStyle = 'rgb(255, 10, 10)';
      ictx.fillRect(70, 12, 56, 88);
      ictx.fillStyle = 'rgb(10, 255, 10)';
      ictx.fillRect(193, 54, 7, 46);
      const idBuf026 = idCanvas.toBuffer('image/png');

      const editSpy = vi.spyOn(provider, 'editMannequin').mockResolvedValue(Buffer.from('styled-miller'));
      editSpy.mockClear();
      const mannequinEditor = new MannequinEditor(provider, undefined, 'nano-banana-2');
      await mannequinEditor.editShot(
        beautyBuf026,
        {
          camera: { name: 'CAM_MS_MILLER', focal_length_mm: 50 },
          characters_in_frame: [
            {
              character_id: 'MILLER',
              mannequin_color: 'red',
              screen_side: 'center',
              role_in_shot: 'subject',
              facing_camera: true,
              posture: 'standing',
              z_local: -3.27,
              box_2d: [0.3473, 0.1191, 0.6371, 1.0],
            },
            {
              character_id: 'JULIAN',
              mannequin_color: 'green',
              screen_side: 'right',
              role_in_shot: 'foreground',
              facing_camera: false,
              posture: 'standing',
              z_local: -2.18,
              // Inflated 3D bound_box projection from metadata.json
              box_2d: [0.8646, 0.0518, 1.0, 1.0],
            },
          ],
        },
        { scene_id: 'scene_01', shots: [], scene_bible: { cast: [] } } as any,
        {
          movie_id: 'm1',
          characters: [
            { id: 'MILLER', dna_prompt: 'Police lieutenant in khaki trench coat.' },
            { id: 'JULIAN', dna_prompt: 'Connoisseur in velvet smoking jacket.' },
          ],
        } as any,
        {
          shot_id: 'shot_026',
          beat: 'beat_3',
          shot_type: 'MS',
          subject: 'MILLER',
          visual_details: 'Medium shot on MILLER at the sideboard.',
        } as any,
        new Map([
          ['MILLER', Buffer.from('miller-dna-sheet')],
          ['JULIAN', Buffer.from('julian-dna-sheet')],
        ]),
        {
          idPassImage: idBuf026,
        }
      );

      // JULIAN must be culled from verifiedCharacters so only 2 calls run (Step 1: MILLER replacement, Step 2: Photorealism pass)
      expect(editSpy).toHaveBeenCalledTimes(2);
      const step1Prompt = editSpy.mock.calls[0][2];
      expect(step1Prompt).toContain('MILLER');
      expect(step1Prompt).not.toContain('JULIAN');
      const step2Prompt = editSpy.mock.calls[1][2];
      expect(step2Prompt).toContain('[LOCKED CHARACTER 2D BOUNDING BOXES & DEPTH PLANES — STRICT 1:1 SCALE]');
      expect(step2Prompt).toContain('**MILLER**');
      expect(step2Prompt).not.toContain('JULIAN');

      // And the beauty plate passed to Step 1 must have the right-edge GREEN sliver erased into the wall/sideboard color
      const step1PlateBuf: Buffer = editSpy.mock.calls[0][0];
      const step1Img = await loadImage(step1PlateBuf);
      const verifyCanvas = createCanvas(W, H);
      const vctx = verifyCanvas.getContext('2d');
      vctx.drawImage(step1Img, 0, 0);
      const vdata = vctx.getImageData(0, 0, W, H).data;
      const wallEdgeIdx = (65 * W + 196) * 4;
      expect(vdata[wallEdgeIdx]).toBe(213);
      expect(vdata[wallEdgeIdx + 1]).toBe(189);
      expect(vdata[wallEdgeIdx + 2]).toBe(168);
      const sideboardEdgeIdx = (90 * W + 196) * 4;
      expect(vdata[sideboardEdgeIdx]).toBe(163);
      expect(vdata[sideboardEdgeIdx + 1]).toBe(117);
      expect(vdata[sideboardEdgeIdx + 2]).toBe(80);
    });

    it('detects character scale underflow when replacement human is shrunk inside box_2d and detects unreplaced red prop proxy pixels', async () => {
      const { createCanvas } = await import('canvas');
      const W = 200;
      const H = 120;
      const mannequinEditor = new MannequinEditor(provider);

      // 1. Test hasCharacterScaleUnderflow:
      // Baseline image has neutral grey background (120, 120, 120)
      const baseCanvas = createCanvas(W, H);
      const bctx = baseCanvas.getContext('2d');
      bctx.fillStyle = 'rgb(120, 120, 120)';
      bctx.fillRect(0, 0, W, H);
      // Draw green mannequin filling [x=40..100, y=15..110] (box_2d = [0.20, 0.125, 0.50, 0.917])
      bctx.fillStyle = 'rgb(0, 220, 0)';
      bctx.fillRect(40, 15, 60, 95);
      const baseBuf = baseCanvas.toBuffer('image/png');

      // Shrunk candidate image: top 35% of box_2d (y=15..48) reverted to background grey (120, 120, 120),
      // while the character was drawn only in the bottom half (y=55..110) with tan coat color (170, 140, 100)
      // Wait — in Step 1, inputImage has the green mannequin at y=15..48, so if the model erased the upper torso
      // into background grey (120,120,120), inputImage vs candidateImage WOULD differ where the green mannequin was erased!
      // In Pass 2 (refineRealism), inputImage is the Step 1 image (tan coat at y=15..110) and candidateImage
      // has no change in the upper torso or shrinks. Wait: let's test Pass 1 where the green mannequin had background
      // around it, or where the upper band of box_2d has 0 changed pixels against a clean plate:
      const cleanPlateCanvas = createCanvas(W, H);
      const cpCtx = cleanPlateCanvas.getContext('2d');
      cpCtx.fillStyle = 'rgb(120, 120, 120)';
      cpCtx.fillRect(0, 0, W, H);
      const cleanPlateBuf = cleanPlateCanvas.toBuffer('image/png');

      const shrunkCanvas = createCanvas(W, H);
      const sctx = shrunkCanvas.getContext('2d');
      sctx.fillStyle = 'rgb(120, 120, 120)';
      sctx.fillRect(0, 0, W, H);
      // Character only painted in lower half of box_2d (y=55..110), leaving top 30% (y=15..44) unchanged from cleanPlateBuf
      sctx.fillStyle = 'rgb(175, 140, 105)';
      sctx.fillRect(50, 55, 40, 55);
      const shrunkBuf = shrunkCanvas.toBuffer('image/png');

      const fullScaleCanvas = createCanvas(W, H);
      const fctx = fullScaleCanvas.getContext('2d');
      fctx.fillStyle = 'rgb(120, 120, 120)';
      fctx.fillRect(0, 0, W, H);
      fctx.fillStyle = 'rgb(175, 140, 105)';
      fctx.fillRect(42, 16, 56, 94);
      const fullScaleBuf = fullScaleCanvas.toBuffer('image/png');

      const box2d: [number, number, number, number] = [0.2, 0.125, 0.5, 0.917];
      const isShrunk = await (mannequinEditor as any).hasCharacterScaleUnderflow(baseBuf, shrunkBuf, box2d);
      const isFullScale = await (mannequinEditor as any).hasCharacterScaleUnderflow(baseBuf, fullScaleBuf, box2d);
      expect(isShrunk).toBe(true);
      expect(isFullScale).toBe(false);

      // 2. Test hasUnreplacedRedPropProxy:
      const propCanvas = createCanvas(W, H);
      const pctx = propCanvas.getContext('2d');
      pctx.fillStyle = 'rgb(90, 70, 55)';
      pctx.fillRect(0, 0, W, H);
      // Flat crimson 3D proxy block at [140..165, 50..85]
      pctx.fillStyle = 'rgb(205, 22, 22)';
      pctx.fillRect(140, 50, 25, 35);
      const unreplacedPropBuf = propCanvas.toBuffer('image/png');

      const propBox2d: [number, number, number, number] = [140 / W, 50 / H, 165 / W, 85 / H];
      const hasRedProxy = await (mannequinEditor as any).hasUnreplacedRedPropProxy(unreplacedPropBuf, propBox2d);
      const hasRedProxyOnClean = await (mannequinEditor as any).hasUnreplacedRedPropProxy(cleanPlateBuf, propBox2d);
      expect(hasRedProxy).toBe(true);
      expect(hasRedProxyOnClean).toBe(false);
    });

    it('enforces 1:1 character height across resolution mismatches and moving pan frames without start-keyframe scale/furniture contamination (shot_034 regression)', async () => {
      const { createCanvas } = await import('canvas');
      const mannequinEditor = new MannequinEditor(provider);

      // 1. Cross-resolution head-crown & foot overflow detection:
      //    beforeImage at Blender 16:9 resolution (320x180), afterImage at Gemini resolution (224x126)
      const bW = 320;
      const bH = 180;
      const aW = 224;
      const aH = 126;

      const millerStartBox: [number, number, number, number] = [0.6917, 0.4031, 0.839, 1.0];
      const beforeStartCanvas = createCanvas(bW, bH);
      const bsCtx = beforeStartCanvas.getContext('2d');
      bsCtx.fillStyle = 'rgb(214, 195, 179)'; // warm dining room wall
      bsCtx.fillRect(0, 0, bW, bH);
      // Dark hallway doorway to the right of Miller (x >= 0.78, including x2 + 0.05 = 0.889)
      bsCtx.fillStyle = 'rgb(22, 26, 32)';
      bsCtx.fillRect(Math.round(0.78 * bW), Math.round(0.18 * bH), Math.round(0.22 * bW), Math.round(0.82 * bH));
      // RED mannequin inside [0.6917..0.839, 0.4031..1.0]
      bsCtx.fillStyle = 'rgb(210, 25, 25)';
      bsCtx.fillRect(
        Math.round(millerStartBox[0] * bW),
        Math.round(millerStartBox[1] * bH),
        Math.round((millerStartBox[2] - millerStartBox[0]) * bW),
        Math.round((millerStartBox[3] - millerStartBox[1]) * bH)
      );
      const beforeStartBuf = beforeStartCanvas.toBuffer('image/png');

      // Candidate A: Miller's head overflows upward into y = [0.315..0.403] across central 45% of shoulder box
      const overflowHeadCanvas = createCanvas(aW, aH);
      const ohCtx = overflowHeadCanvas.getContext('2d');
      ohCtx.fillStyle = 'rgb(218, 198, 182)'; // slight global warmth shift
      ohCtx.fillRect(0, 0, aW, aH);
      ohCtx.fillStyle = 'rgb(24, 28, 34)';
      ohCtx.fillRect(Math.round(0.78 * aW), Math.round(0.18 * aH), Math.round(0.22 * aW), Math.round(0.82 * aH));
      // Body inside box
      ohCtx.fillStyle = 'rgb(145, 128, 98)';
      ohCtx.fillRect(
        Math.round(millerStartBox[0] * aW),
        Math.round(millerStartBox[1] * aH),
        Math.round((millerStartBox[2] - millerStartBox[0]) * aW),
        Math.round((millerStartBox[3] - millerStartBox[1]) * aH)
      );
      // Oversized head stretching above y1 = 0.4031 up to y = 0.315 in central head band [0.72..0.79]
      ohCtx.fillStyle = 'rgb(75, 58, 48)';
      ohCtx.fillRect(
        Math.round(0.725 * aW),
        Math.round(0.315 * aH),
        Math.round(0.065 * aW),
        Math.round((0.4031 - 0.315) * aH)
      );
      const overflowHeadBuf = overflowHeadCanvas.toBuffer('image/png');

      // Candidate B: Clean 1:1 replacement respecting y1 = 0.4031 ceiling
      const cleanStartCanvas = createCanvas(aW, aH);
      const csCtx = cleanStartCanvas.getContext('2d');
      csCtx.fillStyle = 'rgb(218, 198, 182)';
      csCtx.fillRect(0, 0, aW, aH);
      csCtx.fillStyle = 'rgb(24, 28, 34)';
      csCtx.fillRect(Math.round(0.78 * aW), Math.round(0.18 * aH), Math.round(0.22 * aW), Math.round(0.82 * aH));
      csCtx.fillStyle = 'rgb(145, 128, 98)';
      csCtx.fillRect(
        Math.round(millerStartBox[0] * aW),
        Math.round(millerStartBox[1] * aH),
        Math.round((millerStartBox[2] - millerStartBox[0]) * aW),
        Math.round((millerStartBox[3] - millerStartBox[1]) * aH)
      );
      const cleanStartBuf = cleanStartCanvas.toBuffer('image/png');

      expect(
        await mannequinEditor.hasCharacterHeadOverflow(beforeStartBuf, overflowHeadBuf, millerStartBox)
      ).toBe(true);
      expect(
        await mannequinEditor.hasCharacterHeadOverflow(beforeStartBuf, cleanStartBuf, millerStartBox)
      ).toBe(false);

      // Candidate C: Foot/leg downward overflow below y2 = 0.8063 on End Frame Miller [0.4337, 0.4386, 0.4753, 0.8063]
      const millerEndBox: [number, number, number, number] = [0.4337, 0.4386, 0.4753, 0.8063];
      const beforeEndCanvas = createCanvas(bW, bH);
      const beCtx = beforeEndCanvas.getContext('2d');
      beCtx.fillStyle = 'rgb(185, 155, 125)';
      beCtx.fillRect(0, 0, bW, bH);
      beCtx.fillStyle = 'rgb(210, 25, 25)';
      beCtx.fillRect(
        Math.round(millerEndBox[0] * bW),
        Math.round(millerEndBox[1] * bH),
        Math.round((millerEndBox[2] - millerEndBox[0]) * bW),
        Math.round((millerEndBox[3] - millerEndBox[1]) * bH)
      );
      const beforeEndBuf = beforeEndCanvas.toBuffer('image/png');

      const overflowFootCanvas = createCanvas(aW, aH);
      const ofCtx = overflowFootCanvas.getContext('2d');
      ofCtx.fillStyle = 'rgb(185, 155, 125)';
      ofCtx.fillRect(0, 0, aW, aH);
      // Legs stretched downward from y2 = 0.8063 to y = 0.93
      ofCtx.fillStyle = 'rgb(55, 45, 38)';
      ofCtx.fillRect(
        Math.round(millerEndBox[0] * aW),
        Math.round(millerEndBox[1] * aH),
        Math.round((millerEndBox[2] - millerEndBox[0]) * aW),
        Math.round((0.93 - millerEndBox[1]) * aH)
      );
      const overflowFootBuf = overflowFootCanvas.toBuffer('image/png');

      expect(
        await mannequinEditor.hasCharacterHeadOverflow(beforeEndBuf, overflowFootBuf, millerEndBox)
      ).toBe(true);

      // 2. Verify shot_034 End Frame prompt & reference invariants:
      //    - No poisonous INTRA-SHOT HEIGHT CONTINUITY copying start-frame foreground height
      //    - Emits INTRA-SHOT PERSPECTIVE & DEPTH SCALE LOCK and EYE-LEVEL HORIZON HEAD LOCK
      //    - Does NOT attach unpanned start-frame intraShotStyleReference during refineRealism on moving pan frames
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(cleanStartBuf)
        .mockResolvedValueOnce(cleanStartBuf)
        .mockResolvedValueOnce(cleanStartBuf);

      await mannequinEditor.editShot(
        beforeEndBuf,
        {
          camera: { name: 'CAM_MWS_room_center', focal_length_mm: 16.6 },
          characters_in_frame: [
            {
              character_id: 'JULIAN',
              mannequin_color: 'green',
              screen_side: 'center',
              role_in_shot: 'subject',
              facing_camera: true,
              posture: 'standing',
              z_local: -5.302,
              box_2d: [0.5227, 0.4438, 0.5674, 0.7104],
            },
            {
              character_id: 'MILLER',
              mannequin_color: 'red',
              screen_side: 'center',
              role_in_shot: 'subject',
              facing_camera: false,
              facing_direction: 'three-quarter back-right (facing back-right away from camera, rear 3/4 view)',
              posture: 'standing',
              z_local: -3.945,
              box_2d: millerEndBox,
            },
          ],
        },
        { scene_id: 'scene_01', shots: [], scene_bible: { cast: [] } } as any,
        {
          movie_id: 'm1',
          characters: [
            { id: 'JULIAN', dna_prompt: 'Patrician man in charcoal turtleneck and tweed blazer.' },
            { id: 'MILLER', dna_prompt: 'Police lieutenant in khaki-tan cotton trench coat.' },
          ],
        } as any,
        {
          shot_id: 'shot_034',
          shot_type: 'MWS',
          subject: 'MILLER',
          visual_details: 'Re-establishing wide shot as MILLER walks into position at sideboard_zone.',
        } as any,
        new Map([
          ['JULIAN', Buffer.from('julian-sheet')],
          ['MILLER', Buffer.from('miller-sheet')],
        ]),
        {
          frameRole: 'end',
          intraShotStyleReference: Buffer.from('styled-base-start-frame'),
        } as any
      );

      expect(editSpy).toHaveBeenCalledTimes(3);
      const millerEndStepPrompt = editSpy.mock.calls[1][2];
      expect(millerEndStepPrompt).not.toContain('INTRA-SHOT HEIGHT CONTINUITY');
      expect(millerEndStepPrompt).toContain('INTRA-SHOT PERSPECTIVE & DEPTH SCALE LOCK');
      expect(millerEndStepPrompt).toContain('EYE-LEVEL HORIZON HEAD LOCK');
      expect(millerEndStepPrompt).toContain("level with JULIAN's head at ~44% from top");

      // Step 3 (refineRealism) on moving end frame must NOT include styled-base-start-frame in reference images
      const realismEndRefs = editSpy.mock.calls[2][1];
      expect(realismEndRefs).toEqual([Buffer.from('julian-sheet'), Buffer.from('miller-sheet')]);

      // When an empty locationStyleReference plate is provided on a moving mid/end frame,
      // refineRealism attaches the empty set plate while STILL excluding intraShotStyleReference
      const emptySetPlate = Buffer.from('empty-location-ref-plate');
      editSpy.mockClear();
      editSpy
        .mockResolvedValueOnce(cleanStartBuf)
        .mockResolvedValueOnce(cleanStartBuf)
        .mockResolvedValueOnce(cleanStartBuf);

      await mannequinEditor.editShot(
        beforeEndBuf,
        {
          camera: { name: 'CAM_MWS_room_center', focal_length_mm: 16.6 },
          characters_in_frame: [
            {
              character_id: 'JULIAN',
              mannequin_color: 'green',
              screen_side: 'center',
              role_in_shot: 'subject',
              facing_camera: true,
              posture: 'standing',
              z_local: -5.302,
              box_2d: [0.5227, 0.4438, 0.5674, 0.7104],
            },
            {
              character_id: 'MILLER',
              mannequin_color: 'red',
              screen_side: 'center',
              role_in_shot: 'subject',
              facing_camera: false,
              facing_direction: 'three-quarter back-right (facing back-right away from camera, rear 3/4 view)',
              posture: 'standing',
              z_local: -3.945,
              box_2d: millerEndBox,
            },
          ],
        },
        { scene_id: 'scene_01', shots: [], scene_bible: { cast: [] } } as any,
        {
          movie_id: 'm1',
          characters: [
            { id: 'JULIAN', dna_prompt: 'Patrician man in charcoal turtleneck and tweed blazer.' },
            { id: 'MILLER', dna_prompt: 'Police lieutenant in khaki-tan cotton trench coat.' },
          ],
        } as any,
        {
          shot_id: 'shot_034',
          shot_type: 'MWS',
          subject: 'MILLER',
          visual_details: 'Re-establishing wide shot as MILLER walks into position at sideboard_zone.',
        } as any,
        new Map([
          ['JULIAN', Buffer.from('julian-sheet')],
          ['MILLER', Buffer.from('miller-sheet')],
        ]),
        {
          frameRole: 'mid',
          intraShotStyleReference: Buffer.from('styled-base-start-frame'),
          locationStyleReference: emptySetPlate,
        } as any
      );
      const realismMidRefs = editSpy.mock.calls[2][1];
      expect(realismMidRefs).toEqual([
        Buffer.from('julian-sheet'),
        Buffer.from('miller-sheet'),
        emptySetPlate,
      ]);
      expect(realismMidRefs).not.toContainEqual(Buffer.from('styled-base-start-frame'));
    });

    it('detects composite glass carafe + bottom red wine cylinder (shot_035 regression), preserves full-height vessel box_2d without false occlusion, and erases salmon-pink top cap during pre-compositing', async () => {
      const { createCanvas, loadImage } = await import('canvas');
      const mannequinEditor = new MannequinEditor(provider);

      const W = 320;
      const H = 180;
      const fullVesselBox: [number, number, number, number] = [0.3523, 0.1653, 0.6562, 0.9037];

      // Construct a synthetic beauty.png matching shot_035:
      // Upper wall (y < 0.72): warm plaster (180, 152, 128)
      // Lower wooden sideboard top (y >= 0.72): walnut wood (102, 72, 48)
      // Inner squat ruby wine cylinder at [x = 0.395..0.605, y = 0.693..0.856]:
      //   - Top salmon-pink cap ellipse (y = 0.693..0.725) veiled by faint glass: RGB(178, 112, 88)
      //   - Crimson wine body (y = 0.725..0.856): RGB(170, 56, 38)
      const beautyCanvas = createCanvas(W, H);
      const bctx = beautyCanvas.getContext('2d');
      bctx.fillStyle = 'rgb(180, 152, 128)';
      bctx.fillRect(0, 0, W, Math.round(H * 0.72));
      bctx.fillStyle = 'rgb(102, 72, 48)';
      bctx.fillRect(0, Math.round(H * 0.72), W, H - Math.round(H * 0.72));

      const cylX1 = Math.round(0.395 * W);
      const cylX2 = Math.round(0.605 * W);
      const capY1 = Math.round(0.693 * H);
      const capY2 = Math.round(0.725 * H);
      const cylY2 = Math.round(0.856 * H);

      // Salmon-pink top cap ellipse of Decanter_Ruby_Wine_Fill
      bctx.fillStyle = 'rgb(178, 112, 88)';
      bctx.fillRect(cylX1, capY1, cylX2 - cylX1, capY2 - capY1);
      // Crimson cylinder body (actual shot_035 RGB: 168, 52, 42)
      bctx.fillStyle = 'rgb(168, 52, 42)';
      bctx.fillRect(cylX1, capY2, cylX2 - cylX1, cylY2 - capY2);
      const beautyBuf = beautyCanvas.toBuffer('image/png');

      // Construct a synthetic studio reference.png for CRYSTAL_DECANTER on neutral grey studio background (128, 128, 128)
      const refCanvas = createCanvas(200, 200);
      const rctx = refCanvas.getContext('2d');
      rctx.fillStyle = 'rgb(128, 128, 128)';
      rctx.fillRect(0, 0, 200, 200);
      // Faceted stopper + neck (y = 18..95, x = 82..118): bright crystal highlights (220, 224, 230)
      rctx.fillStyle = 'rgb(220, 224, 230)';
      rctx.fillRect(82, 18, 36, 77);
      // Tapered crystal shoulder (y = 95..148, x = 70..130) & wide crystal base (y = 148..175, x = 50..150): deep burgundy (125, 18, 28)
      rctx.fillStyle = 'rgb(125, 18, 28)';
      rctx.fillRect(70, 95, 60, 53);
      rctx.fillRect(50, 148, 100, 27);
      const refBuf = refCanvas.toBuffer('image/png');

      const propsInFrame: any[] = [
        {
          id: 'CRYSTAL_DECANTER',
          buffer: refBuf,
          box2d: fullVesselBox,
          screenSide: 'center',
        },
      ];
      const propRefs = new Map<string, Buffer>([['CRYSTAL_DECANTER', refBuf]]);

      const visibleProps = await (mannequinEditor as any).analyzeVisiblePropsInImage(
        propsInFrame,
        beautyBuf,
        null,
        propRefs
      );

      expect(visibleProps).toHaveLength(1);
      const resolved = visibleProps[0];
      expect(resolved.id).toBe('CRYSTAL_DECANTER');
      expect(resolved.isRedProxy).toBe(true);
      // Must NOT falsely flag occludedSide when 0 characters overlap the prop
      expect(resolved.occludedSide).toBeUndefined();
      // Must preserve full 3D glass vessel top Y (~0.1653) rather than shrinking to the bottom cylinder (0.693)
      expect(resolved.box2d[1]).toBeCloseTo(0.1653, 2);
      expect(resolved.box2d[3]).toBeGreaterThanOrEqual(0.84);

      // Verify pre-compositing erases the salmon-pink cylinder top cap and paints the upper glass neck/stopper
      const compositedBuf = await (mannequinEditor as any).compositeRedProxyFromReference(
        beautyBuf,
        resolved
      );
      expect(compositedBuf).not.toBeNull();
      const compImg = await loadImage(compositedBuf!);
      const vCanvas = createCanvas(W, H);
      const vctx = vCanvas.getContext('2d');
      vctx.drawImage(compImg, 0, 0);
      const vData = vctx.getImageData(0, 0, W, H).data;

      // Upper neck/stopper region (around y = 0.30 * H, x = 0.50 * W) must differ from bare plaster (180, 152, 128)
      const neckIdx = (Math.round(0.30 * H) * W + Math.round(0.50 * W)) * 4;
      const neckDiff =
        Math.abs(vData[neckIdx] - 180) +
        Math.abs(vData[neckIdx + 1] - 152) +
        Math.abs(vData[neckIdx + 2] - 128);
      expect(neckDiff).toBeGreaterThan(10);

      // Outer edge of the salmon-pink cylinder cap outside the narrow glass shoulder (x = cylX1 + 2, y = capY1 + 2)
      // must be erased to the clean wall color (180, 152, 128), NOT left as salmon-pink (178, 112, 88)
      const capEdgeIdx = ((capY1 + 2) * W + (cylX1 + 2)) * 4;
      expect(vData[capEdgeIdx + 1]).toBeGreaterThan(135); // green channel restored from 112 -> ~152
      expect(vData[capEdgeIdx + 2]).toBeGreaterThan(110); // blue channel restored from 88 -> ~128
    });

    it('prevents wide-shot character scale inflation via 16:9 sub-frame ROI crop-and-composite and detects narrow head overflow into dark hallways while ignoring floor reflection cleanup (shot_028 end frame regression)', async () => {
      const { createCanvas, loadImage } = await import('canvas');
      const mannequinEditor = new MannequinEditor(provider);

      const julianEndBox: [number, number, number, number] = [0.1522, 0.4332, 0.2114, 0.7629];
      const millerEndBox: [number, number, number, number] = [0.7778, 0.4288, 0.8748, 0.8411];

      // 1. Verify tight 16:9 sub-frame crop calculation around both wide-shot characters
      const julianCrop = mannequinEditor.computeCharacterSubframeCrop(julianEndBox, false);
      const millerCrop = mannequinEditor.computeCharacterSubframeCrop(millerEndBox, false);
      expect(julianCrop).not.toBeNull();
      expect(millerCrop).not.toBeNull();
      // Julian's crop is tightly bounded around [0.4332, 0.7629] -> [0.4092, 0.7829]
      expect(julianCrop![1]).toBeCloseTo(0.4092, 3);
      expect(julianCrop![3]).toBeCloseTo(0.7829, 3);
      // Miller's crop is tightly bounded around [0.4288, 0.8411] -> [0.4020, 0.8638]
      expect(millerCrop![1]).toBeCloseTo(0.402, 3);
      expect(millerCrop![3]).toBeCloseTo(0.8638, 3);

      // 2. Verify sub-frame crop-and-composite physically prevents character inflation outside [cropY1, cropY2]
      const W = 640;
      const H = 360;
      const baseCanvas = createCanvas(W, H);
      const bctx = baseCanvas.getContext('2d');
      bctx.fillStyle = 'rgb(205, 185, 160)'; // dining room wall
      bctx.fillRect(0, 0, W, Math.round(H * 0.65));
      bctx.fillStyle = 'rgb(95, 62, 38)'; // wood floor
      bctx.fillRect(0, Math.round(H * 0.65), W, H - Math.round(H * 0.65));
      // Dark hallway behind Miller on right
      bctx.fillStyle = 'rgb(25, 28, 33)';
      bctx.fillRect(Math.round(0.76 * W), Math.round(0.28 * H), Math.round(0.20 * W), Math.round(0.45 * H));
      // Green mannequin (Julian)
      bctx.fillStyle = 'rgb(30, 210, 45)';
      bctx.fillRect(
        Math.round(julianEndBox[0] * W),
        Math.round(julianEndBox[1] * H),
        Math.round((julianEndBox[2] - julianEndBox[0]) * W),
        Math.round((julianEndBox[3] - julianEndBox[1]) * H)
      );
      // Red mannequin (Miller)
      bctx.fillStyle = 'rgb(215, 30, 30)';
      bctx.fillRect(
        Math.round(millerEndBox[0] * W),
        Math.round(millerEndBox[1] * H),
        Math.round((millerEndBox[2] - millerEndBox[0]) * W),
        Math.round((millerEndBox[3] - millerEndBox[1]) * H)
      );
      const baseBuf = baseCanvas.toBuffer('image/png');

      // Simulate Gemini returning a cropped edit where Julian fills [5%..95%] of the cropped sub-frame height
      const cropEditCanvas = createCanvas(640, 360);
      const cectx = cropEditCanvas.getContext('2d');
      const [cx1, cy1, cx2, cy2] = julianCrop!;
      cectx.drawImage(
        baseCanvas,
        Math.round(cx1 * W),
        Math.round(cy1 * H),
        Math.round((cx2 - cx1) * W),
        Math.round((cy2 - cy1) * H),
        0,
        0,
        640,
        360
      );
      const jLocalX1 = Math.round(((julianEndBox[0] - cx1) / (cx2 - cx1)) * 640);
      const jLocalX2 = Math.round(((julianEndBox[2] - cx1) / (cx2 - cx1)) * 640);
      cectx.fillStyle = 'rgb(48, 52, 58)'; // charcoal blazer & trousers filling 5%..95% of crop
      cectx.fillRect(jLocalX1, Math.round(0.05 * 360), jLocalX2 - jLocalX1, Math.round(0.90 * 360));
      const cropEditBuf = cropEditCanvas.toBuffer('image/png');

      const compositedJulianBuf = await mannequinEditor.compositeSubframeCharacterEdit(
        baseBuf,
        cropEditBuf,
        julianCrop!,
        julianEndBox,
        null,
        'green',
        [{ box2d: millerEndBox, color: 'red' }]
      );

      // Verify composited Julian does NOT overflow his headroom in full-frame coordinates
      expect(
        await mannequinEditor.hasCharacterHeadOverflow(baseBuf, compositedJulianBuf, julianEndBox)
      ).toBe(false);

      // Verify pixels at y = 0.35 (where Julian's head wrongly inflated in shot_028 end frame) are 100% untouched wall
      const compImg = await loadImage(compositedJulianBuf);
      const vCanvas = createCanvas(W, H);
      const vctx = vCanvas.getContext('2d');
      vctx.drawImage(compImg, 0, 0);
      const vData = vctx.getImageData(0, 0, W, H).data;
      const aboveHeadIdx = (Math.round(0.35 * H) * W + Math.round(0.18 * W)) * 4;
      expect(vData[aboveHeadIdx]).toBe(205);
      expect(vData[aboveHeadIdx + 1]).toBe(185);
      expect(vData[aboveHeadIdx + 2]).toBe(160);

      // Verify pixels at y = 0.88 (where Julian's shoes wrongly inflated in shot_028 end frame) are 100% untouched floor
      const belowFeetIdx = (Math.round(0.88 * H) * W + Math.round(0.18 * W)) * 4;
      expect(vData[belowFeetIdx]).toBe(95);
      expect(vData[belowFeetIdx + 1]).toBe(62);
      expect(vData[belowFeetIdx + 2]).toBe(38);

      // 3. Verify hasCharacterHeadOverflow detects narrow head crown overflow in front of a dark hallway (Miller in shot_028 end)
      const millerOverflowCanvas = createCanvas(W, H);
      const moCtx = millerOverflowCanvas.getContext('2d');
      moCtx.drawImage(baseCanvas, 0, 0);
      // Paint Miller inside box
      moCtx.fillStyle = 'rgb(145, 125, 95)';
      moCtx.fillRect(
        Math.round(millerEndBox[0] * W),
        Math.round(millerEndBox[1] * H),
        Math.round((millerEndBox[2] - millerEndBox[0]) * W),
        Math.round((millerEndBox[3] - millerEndBox[1]) * H)
      );
      // Paint narrow head overflowing upward from y1 = 0.4288 to y = 0.375 across central 35% of shoulder box
      moCtx.fillStyle = 'rgb(130, 95, 75)';
      moCtx.fillRect(
        Math.round(0.808 * W),
        Math.round(0.375 * H),
        Math.round(0.035 * W),
        Math.round((0.4288 - 0.375) * H)
      );
      const millerOverflowBuf = millerOverflowCanvas.toBuffer('image/png');
      expect(
        await mannequinEditor.hasCharacterHeadOverflow(baseBuf, millerOverflowBuf, millerEndBox)
      ).toBe(true);
    });

    it('gives 3D set props precedence over conflicting 2D studio reference sheets, excludes voice_only partners from upward eyeline pitch, and supports LLM prop matching (fbi_listening_post regression)', async () => {
      const { createCanvas } = await import('canvas');
      const W = 320;
      const H = 180;

      // 1. Create a rendered 3D set beauty image containing a shaded 3D SPEAKERPHONE mesh on the console desk
      const beautyCanvas = createCanvas(W, H);
      const bctx = beautyCanvas.getContext('2d');
      bctx.fillStyle = 'rgb(75, 84, 88)'; // desk surface
      bctx.fillRect(0, 0, W, H);
      // Draw 3D speakerphone body with shaded edges/buttons inside box_2d = [0.40, 0.50, 0.62, 0.68]
      bctx.fillStyle = 'rgb(28, 32, 36)';
      bctx.fillRect(132, 92, 64, 28);
      bctx.fillStyle = 'rgb(165, 175, 180)';
      bctx.fillRect(140, 96, 16, 18); // handset / keypad edge contrast (dX > 24)
      const beautySpeakerphoneBuf = beautyCanvas.toBuffer('image/png');

      const mockOpt = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (p: string) => p),
        matchRelevantPropsWithLLM: vi.fn().mockResolvedValue(['SPEAKERPHONE']),
      };
      const editor = new MannequinEditor(provider, mockOpt as any, 'nano-banana-2');
      const editSpy = vi.spyOn(provider, 'editMannequin').mockResolvedValue(Buffer.from('styled-result'));

      const speakerphoneStudioRef = Buffer.from('conflicting-2d-studio-speakerphone-ref');
      const propReferences = new Map<string, Buffer>([['SPEAKERPHONE', speakerphoneStudioRef]]);

      // 2. Shot 005 (0-character INSERT on SPEAKERPHONE with 3D set mesh SPEAKERPHONE.001):
      //    Must detect isExisting3DSetProp=true, skip attaching conflicting 2D studio reference image,
      //    and emit [EXISTING 3D SET PROP PRECEDENCE — IN-PLACE MATERIAL UPGRADE ONLY]
      await editor.editShot(
        beautySpeakerphoneBuf,
        {
          characters_in_frame: [],
          props_in_frame: [
            {
              prop_id: 'SPEAKERPHONE',
              object_name: 'SPEAKERPHONE.001',
              screen_side: 'center',
              z_local: -0.95,
              box_2d: [0.4, 0.5, 0.62, 0.68],
            },
          ],
        },
        { scene_id: 'scene_01', standing_set_id: 'fbi_listening_post', shots: [] } as any,
        {
          movie_id: 'd37b57a7',
          characters: [
            { id: 'DANA', presence: 'on_screen' },
            { id: 'VANCE', presence: 'voice_only' },
          ],
          props: [
            {
              id: 'SPEAKERPHONE',
              prompt:
                'Heavy-duty matte-black encrypted tactical speakerphone unit with a glowing red active-line LED and perforated metal speaker grille.',
            },
          ],
        } as any,
        {
          shot_id: 'shot_005',
          shot_type: 'INSERT',
          subject: 'SPEAKERPHONE',
          visual_details:
            'Insert close-up shot of Heavy-duty matte-black encrypted tactical speakerphone unit with a glowing red active-line LED and perforated metal speaker grille. as DANA interacts with, touches, or points towards it.',
        } as any,
        new Map(),
        { propReferences } as any
      );

      expect(editSpy).toHaveBeenCalledTimes(1);
      // Conflicting 2D studio reference sheet must NOT be attached when 3D set mesh already exists in image_1
      expect(editSpy.mock.calls[0][1]).toEqual([]);
      const insertPrompt = editSpy.mock.calls[0][2];
      expect(insertPrompt).toContain('[EXISTING 3D SET PROP PRECEDENCE — IN-PLACE MATERIAL UPGRADE ONLY]');
      expect(insertPrompt).toContain('3D Set Mesh in Image 1 — preserve exact 3D geometry & silhouette in-place');
      expect(insertPrompt).toContain('This is a texture-and-material upgrade ONLY');
      expect(insertPrompt).toContain('Monitors & Illuminated Displays:');
      expect(insertPrompt).not.toContain('Heavy-duty matte-black encrypted tactical speakerphone');
      expect(insertPrompt).not.toContain('perforated metal speaker grille');
      expect(insertPrompt).not.toContain('keypad buttons');
      expect(mockOpt.optimizeImagePrompt.mock.calls[0][2]?.extraContext).toBeUndefined();

      // 3. Shot 003 / Shot 028 (Seated DANA with voice_only VANCE in sequence.characters):
      //    Must exclude voice_only VANCE from partner lookup and emit downward desk eyeline pitch
      editSpy.mockClear();
      await editor.editShot(
        beautySpeakerphoneBuf,
        {
          camera: { name: 'CAM_CU_DANA', focal_length_mm: 85 },
          characters_in_frame: [
            {
              character_id: 'DANA',
              mannequin_color: 'red',
              screen_side: 'center',
              role_in_shot: 'subject',
              posture: 'sitting',
              facing_camera: true,
              facing_direction: 'three-quarter front-left (angled 3/4 toward the left edge of the frame)',
              gaze_pitch_deg: -11.9,
              partner_vertical_direction: 'downward',
              z_local: -1.35,
              box_2d: [0.18, 0.14, 0.62, 1.0],
            },
          ],
          props_in_frame: [
            {
              prop_id: 'SPEAKERPHONE',
              object_name: 'SPEAKERPHONE.001',
              screen_side: 'left',
              z_local: -1.1,
              box_2d: [0.4, 0.5, 0.62, 0.68],
            },
          ],
        },
        { scene_id: 'scene_01', standing_set_id: 'fbi_listening_post', shots: [], scene_bible: { cast: [] } } as any,
        {
          movie_id: 'd37b57a7',
          characters: [
            {
              id: 'DANA',
              presence: 'on_screen',
              dna_prompt: 'FBI acoustic analyst in charcoal sweater.',
            },
            {
              id: 'VANCE',
              presence: 'voice_only',
              dna_prompt: 'Middle-aged caller on the speakerphone.',
            },
          ],
          props: [
            {
              id: 'SPEAKERPHONE',
              prompt:
                'Heavy-duty matte-black encrypted tactical speakerphone unit with a glowing red active-line LED and perforated metal speaker grille.',
            },
          ],
        } as any,
        {
          shot_id: 'shot_028',
          shot_type: 'CU',
          subject: 'DANA',
          character_postures: { DANA: 'sitting' },
          visual_details:
            'Tight close-up on Dana seated at the console desk listening to the glowing red Heavy-duty matte-black encrypted tactical speakerphone unit with a glowing red active-line LED and perforated metal speaker grille.',
        } as any,
        new Map([['DANA', Buffer.from('dana-dna-sheet')]]),
        { propReferences } as any
      );

      const danaStep1Prompt = editSpy.mock.calls[0][2];
      expect(danaStep1Prompt).toContain('VERTICAL EYELINE PITCH (SEATED LOOKING DOWN AT DESK / EQUIPMENT)');
      expect(danaStep1Prompt).toContain('DOWNWARD (~10°–15° depression) toward the desk surface and speakerphone/equipment');
      expect(danaStep1Prompt).toContain('SEATED ARM & HAND GRAVITY GROUNDING LOCK');
      expect(danaStep1Prompt).toContain('[SEATED ARM & HAND GRAVITY GROUNDING — DANA]');
      expect(danaStep1Prompt).not.toContain('SEATED LOOKING UP AT STANDING PARTNER');
      expect(danaStep1Prompt).not.toContain('UPWARD (~10° elevation)');
      expect(danaStep1Prompt).not.toContain('Heavy-duty matte-black encrypted tactical speakerphone');
      expect(danaStep1Prompt).not.toContain('perforated metal speaker grille');

      // Step 2 (refineRealism) must also keep only DANA's character sheet and NOT attach the 2D speakerphone studio ref
      const danaStep2Refs = editSpy.mock.calls[1][1];
      expect(danaStep2Refs).toEqual([Buffer.from('dana-dna-sheet')]);
      const danaStep2Prompt = editSpy.mock.calls[1][2];
      expect(danaStep2Prompt).toContain('EXISTING 3D SET PROP PRECEDENCE (IN-PLACE MATERIAL UPGRADE ONLY — NO REPLACEMENT)');
      expect(danaStep2Prompt).not.toContain('Heavy-duty matte-black encrypted tactical speakerphone');
      expect(danaStep2Prompt).not.toContain('perforated metal speaker grille');

      // 4. Verify resolveRelevantPropsForShotWithLLM delegates semantic prop matching to LLM when 3D frustum is absent
      const llmResolved = await editor.resolveRelevantPropsForShotWithLLM(
        {
          shot_id: 'shot_099',
          shot_type: 'MS',
          subject: 'DANA',
          visual_details: 'Dana reaches toward the desk telecommunications unit.',
        } as any,
        { scene_id: 'scene_01', shots: [] } as any,
        {
          movie_id: 'd37b57a7',
          props: [{ id: 'SPEAKERPHONE', prompt: 'Encrypted tactical speakerphone unit.' }],
        } as any,
        {},
        propReferences
      );
      expect(mockOpt.matchRelevantPropsWithLLM).toHaveBeenCalledTimes(1);
      expect(llmResolved.map(p => p.id)).toEqual(['SPEAKERPHONE']);
    });

    it('normalizes contradictory headphone placement in dna_prompt and locks intra-shot headgear across mid and end keyframes', async () => {
      const editor = new MannequinEditor(provider);
      const editSpy = vi.spyOn(provider, 'editMannequin').mockResolvedValue(Buffer.from('styled-end'));
      const styledBaseRef = Buffer.from('styled-base-or-mid-ref');

      await editor.editShot(
        Buffer.from('beauty-end'),
        {
          camera: { name: 'CAM_MS_DANA', focal_length_mm: 35 },
          characters_in_frame: [
            {
              character_id: 'DANA',
              mannequin_color: 'red',
              screen_side: 'center',
              posture: 'standing',
              facing_camera: true,
              facing_direction: 'three-quarter front-right',
              box_2d: [0.376, 0.131, 0.7081, 1.0],
            },
          ],
          props_in_frame: [],
        },
        {
          scene_id: 'scene_01',
          standing_set_id: 'fbi_listening_post',
          shots: [],
        } as any,
        {
          movie_id: 'd37b57a7',
          characters: [
            {
              id: 'DANA',
              presence: 'on_camera',
              dna_prompt:
                'Sharp-featured woman in her late 30s. Lean, coiled posture, wearing heavy circumaural studio headphones over one ear., Charcoal merino turtleneck with sleeves pushed to the elbows, dark tactical cargo trousers, FBI credentials clipped to belt, matte-black studio headset around neck/ear.',
            },
          ],
          props: [],
        } as any,
        {
          shot_id: 'shot_028',
          shot_type: 'MS',
          subject: 'DANA',
          character_postures: { DANA: 'standing' },
          visual_details: 'Dana rises from her desk chair.',
        } as any,
        new Map([['DANA', Buffer.from('dana-dna-sheet')]]),
        {
          frameRole: 'end',
          intraShotStyleReference: styledBaseRef,
          stylePasses: 1,
        } as any
      );

      expect(editSpy).toHaveBeenCalledTimes(1);
      const endRefs = editSpy.mock.calls[0][1];
      expect(endRefs).toEqual([Buffer.from('dana-dna-sheet')]);
      const endPrompt = editSpy.mock.calls[0][2];
      expect(endPrompt).toContain('Charcoal merino turtleneck with sleeves pushed to the elbows');
      expect(endPrompt).toContain('matte-black studio headset worn on head over ears');
      expect(endPrompt).not.toContain('around neck/ear');
      expect(endPrompt).toContain('HEADPHONE / HEADGEAR PLACEMENT LOCK');
      expect(endPrompt).toContain('[INTRA-SHOT KEYFRAME APPEARANCE & ACCESSORY CONTINUITY LOCK]');
    });

    it('extracts wardrobe from "wears" clauses in dna_prompt and enforces dual-ear headset lock across all camera angles', async () => {
      const editSpy = vi.spyOn(provider, 'editMannequin').mockResolvedValue(Buffer.from('styled-dana'));
      const mannequinEditor = new MannequinEditor(provider, undefined, 'nano-banana-2');

      const mockQa = {
        inspectCharacterReplacement: vi.fn().mockResolvedValue({
          passed: true,
          hardInvariants: {
            targetReplaced: true,
            noResidualPlaceholderArtifacts: true,
            noDuplicateHumans: true,
            compositionPreserved: true,
            wardrobeMatched: true,
          },
          defects: [],
          repairPromptDelta: null,
          score: 95,
          confidence: 0.95,
        }),
      };
      const priorStyledShotBuf = Buffer.from('prior-styled-shot-002');

      await mannequinEditor.editShot(
        Buffer.from('beauty-plate'),
        {
          camera: { name: 'CAM_MCU_DANA', focal_length_mm: 50 },
          characters_in_frame: [
            {
              character_id: 'DANA',
              mannequin_color: 'red',
              screen_side: 'center',
              role_in_shot: 'subject',
              facing_camera: true,
              posture: 'sitting',
              z_local: -1.7,
              facing_direction: 'three-quarter front-left',
              box_2d: [0.1, 0.09, 0.76, 1.0],
            },
          ],
          props_in_frame: [],
        },
        {
          scene_id: 'scene_01',
          standing_set_id: 'covert_negotiation_listening_post',
          shots: [],
        } as any,
        {
          movie_id: 'f5fdd65c',
          characters: [
            {
              id: 'DANA',
              presence: 'on_camera',
              dna_prompt:
                'Sharp-featured female crisis negotiator in her mid-30s. She wears a tailored charcoal blazer over a dark slate crew-neck top and a sleek silver dual-ear over-ear broadcast headset with silver earcups covering both ears and a brushed-aluminum boom mic.',
            },
          ],
          props: [],
        } as any,
        {
          shot_id: 'shot_003',
          shot_type: 'MCU',
          subject: 'DANA',
          character_postures: { DANA: 'seated' },
          visual_details: 'Medium close-up on DANA seated at the console.',
        } as any,
        new Map([['DANA', Buffer.from('dana-dna-sheet')]]),
        {
          stylePasses: 1,
          qaGate: mockQa,
          qaEnabled: true,
          priorStyledShotReference: priorStyledShotBuf,
        } as any
      );

      expect(editSpy).toHaveBeenCalledTimes(1);
      const prompt = editSpy.mock.calls[0][2];
      expect(prompt).toContain('sleek silver dual-ear over-ear broadcast headset');
      expect(prompt).toContain('HEADPHONE / HEADGEAR PLACEMENT LOCK: DANA wears the headphones/headset ON THEIR HEAD WITH EARCUPS COVERING BOTH EARS');
      expect(prompt).toContain('[LOCKED CHARACTER WARDROBE & REFERENCE SHEET LIKENESS — DANA]');
      expect(prompt).toContain('[SEQUENTIAL SHOT-TO-SHOT HEADGEAR & WARDROBE CONTINUITY LOCK — DANA]');
      expect(mockQa.inspectCharacterReplacement).toHaveBeenCalledTimes(1);
      expect(mockQa.inspectCharacterReplacement.mock.calls[0][1].priorStyledReference).toBe(priorStyledShotBuf);
    });

    it('emits [SCENE_LIGHTING_LOCK] from sequence.locations, strips out-of-frame hand amber cues on tight CUs, and wires labeled lighting references', async () => {
      const mockOpt = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (prompt: string) => prompt),
      };
      const mannequinEditor = new MannequinEditor(provider, mockOpt as any, 'nano-banana-2');
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(Buffer.from('step1-cole'))
        .mockResolvedValueOnce(Buffer.from('step2-realism'));

      const charLightingAnchor = Buffer.from('cole-mcu-lighting-anchor');
      const locationRef = Buffer.from('master-location-ref');

      await mannequinEditor.editShot(
        Buffer.from('beauty-cu-cole'),
        {
          camera: { name: 'CAM_CU_COLE', focal_length_mm: 85 },
          camera_backdrop: {
            background_wall: 'South',
            has_exterior_window: false,
            primary_lighting: 'cool_fluorescent',
          },
          characters_in_frame: [
            {
              character_id: 'COLE',
              mannequin_color: 'red',
              screen_side: 'center',
              role_in_shot: 'subject',
              facing_camera: true,
              posture: 'sitting',
              z_local: -1.34,
              facing_direction: 'three-quarter front-right',
              box_2d: [0.04, 0.0, 1.0, 1.0],
            },
          ],
          props_in_frame: [],
        },
        {
          scene_id: 'scene_01',
          location_id: 'POLICE_INTERROGATION_ROOM',
          standing_set_id: 'police_interrogation_room',
          time_of_day: 'NIGHT',
          world_states: [
            {
              beat_id: 'bare_knuckles',
              actors: {
                COLE: {
                  character_id: 'COLE',
                  zone: 'suspect_seat_zone',
                  posture: 'seated',
                  props_held: [],
                },
              },
              props: {},
              blocking_changed: false,
            },
          ],
          shots: [],
        } as any,
        {
          movie_id: 'sole_authorship',
          metadata: { title: 'Sole Authorship', global_style: 'Cinematic' },
          locations: [
            {
              id: 'POLICE_INTERROGATION_ROOM',
              location_prompt:
                'Cold institutional fluorescent key light, 4000K fill, Kodak Vision3 500T. Deep low-key chiaroscuro.',
            },
          ],
          characters: [
            {
              id: 'COLE',
              dna_prompt:
                'Lean 38-year-old male art restorer. Wearing rumpled charcoal wool chore jacket over a faded slate-blue chambray work shirt.',
            },
          ],
          props: [],
        } as any,
        {
          shot_id: 'shot_018',
          beat: 'bare_knuckles',
          shot_type: 'CU',
          subject: 'COLE',
          character_postures: { COLE: 'seated' },
          visual_details:
            'Tight gesture-inclusive close-up on COLE seated at the table with his bare hands pinned in the harsh foreground lamp beam: translucent honey-amber gilding crusts gleam on his left knuckles beside a crescent of grey wood-soot under his right thumbnail—his thumb halted dead mid-scrape as HANNAH\'s calm voice cuts from the dark.',
        } as any,
        new Map([['COLE', Buffer.from('cole-dna-sheet')]]),
        {
          stylePasses: 2,
          continuityReference: locationRef,
          characterLightingReference: charLightingAnchor,
        } as any
      );

      expect(editSpy).toHaveBeenCalledTimes(2);

      // Step 1: receives [SCENE_LIGHTING_LOCK], strips out-of-frame hand amber cue, attaches labeled character + lighting anchor
      const step1Refs = editSpy.mock.calls[0][1];
      const step1Prompt = editSpy.mock.calls[0][2];
      const step1Opts = editSpy.mock.calls[0][3] as any;
      expect(step1Prompt).toContain('[SCENE_LIGHTING_LOCK]');
      expect(step1Prompt).toContain('4000K');
      expect(step1Prompt).not.toContain('honey-amber gilding crusts');
      expect(step1Refs).toEqual([Buffer.from('cole-dna-sheet'), charLightingAnchor]);
      expect(step1Opts.referenceLabels).toHaveLength(2);
      expect(step1Opts.referenceLabels[0]).toContain('character reference sheet');
      expect(step1Opts.referenceLabels[1]).toContain('lighting');
      expect(mockOpt.optimizeImagePrompt.mock.calls[0][2]?.lighting).toContain('4000K');

      // Step 2 (refineRealism): passes locationRef via locationStyleReference and charLightingAnchor with explicit labels
      const step2Refs = editSpy.mock.calls[1][1];
      const step2Prompt = editSpy.mock.calls[1][2];
      const step2Opts = editSpy.mock.calls[1][3] as any;
      expect(step2Refs).toEqual([Buffer.from('cole-dna-sheet'), locationRef, charLightingAnchor]);
      expect(step2Prompt).toContain('[SCENE_LIGHTING_LOCK]');
      expect(step2Prompt).toContain('[MASTER ROOM LIGHTING & PALETTE SWATCH');
      expect(step2Prompt).toContain('[CHARACTER FACIAL LIGHTING & EXPOSURE SWATCH');
      expect(step2Opts.editTaskMode).toBe('realism_upgrade');
      expect(step2Opts.referenceLabels).toHaveLength(3);
      expect(step2Opts.referenceLabels[1]).toContain('lighting');
      expect(step2Opts.referenceLabels[2]).toContain('lighting');
    });

    it('attaches characterLightingReference in Step 2 refineRealism and prioritizes it in Step 1 + Final QA', async () => {
      const mockOpt = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (prompt: string) => prompt),
      };
      const mannequinEditor = new MannequinEditor(provider, mockOpt as any, 'nano-banana-2');
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(Buffer.from('step1-cole'))
        .mockResolvedValueOnce(Buffer.from('step2-realism'));

      const charLightingAnchor = Buffer.from('cole-mcu-lighting-anchor');
      const seqPriorRef = Buffer.from('older-seq-prior-shot');
      const locationRef = Buffer.from('master-location-ref');
      const mockQa = {
        inspectCharacterReplacement: vi.fn().mockResolvedValue({
          passed: true,
          hardInvariants: {
            targetReplaced: true,
            noResidualPlaceholderArtifacts: true,
            noDuplicateHumans: true,
            compositionPreserved: true,
            wardrobeMatched: true,
            lightingConsistent: true,
          },
          defects: [],
          repairPromptDelta: null,
          score: 95,
          confidence: 0.95,
        }),
        inspectFinalShot: vi.fn().mockResolvedValue({
          passed: true,
          characterCountExpected: 1,
          characterCountDetected: 1,
          lightingConsistent: true,
          defects: [],
          score: 95,
          confidence: 0.95,
        }),
      };

      await mannequinEditor.editShot(
        Buffer.from('beauty-cu-cole'),
        {
          camera: { name: 'CAM_CU_COLE', focal_length_mm: 85 },
          characters_in_frame: [
            {
              character_id: 'COLE',
              mannequin_color: 'red',
              screen_side: 'center',
              facing_camera: true,
              posture: 'sitting',
              z_local: -1.34,
              facing_direction: 'three-quarter front-right',
              box_2d: [0.04, 0.0, 1.0, 1.0],
            },
          ],
          props_in_frame: [],
        },
        { scene_id: 'scene_01', location_id: 'LOC_1', time_of_day: 'NIGHT', shots: [] } as any,
        {
          movie_id: 'm1',
          locations: [{ id: 'LOC_1', location_prompt: 'Cool 4000K fluorescent chiaroscuro' }],
          characters: [{ id: 'COLE', dna_prompt: 'Charcoal wool jacket' }],
          props: [],
        } as any,
        { shot_id: 'shot_018', shot_type: 'CU', subject: 'COLE', visual_details: 'CU of COLE' } as any,
        new Map([['COLE', Buffer.from('cole-dna-sheet')]]),
        {
          stylePasses: 'auto',
          continuityReference: locationRef,
          priorStyledShotReference: seqPriorRef,
          characterLightingReference: charLightingAnchor,
          qaGate: mockQa,
          qaEnabled: true,
        } as any
      );

      expect(editSpy).toHaveBeenCalledTimes(2);
      // Both Step 1 QA and Final QA prioritize charLightingAnchor over older seqPriorRef
      expect(mockQa.inspectCharacterReplacement.mock.calls[0][1].priorStyledReference).toBe(charLightingAnchor);
      expect(mockQa.inspectFinalShot.mock.calls[0][1].referenceImage).toBe(charLightingAnchor);
    });

    it('suppresses unmodeled held-prop continuity lock when prop is absent from non-empty shot visual_details, action, and props_in_frame', async () => {
      const mockOpt = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (prompt: string) => prompt),
      };
      const mannequinEditor = new MannequinEditor(provider, mockOpt as any, 'nano-banana-2');
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(Buffer.from('step1-elena'))
        .mockResolvedValueOnce(Buffer.from('step2-realism'));

      await mannequinEditor.editShot(
        Buffer.from('beauty-shot-020'),
        {
          camera: { name: 'CAM_MWS', focal_length_mm: 28 },
          characters_in_frame: [
            {
              character_id: 'ELENA',
              mannequin_color: 'red',
              screen_side: 'right',
              facing_camera: true,
              posture: 'standing',
              z_local: -2.4,
              facing_direction: 'facing left (side profile)',
              box_2d: [0.5, 0.2, 0.72, 0.9],
            },
          ],
          props_in_frame: [],
        },
        {
          scene_id: 'scene_01',
          location_id: 'BEDROOM',
          shots: [],
          world_states: [
            {
              beat_id: 'peeling_the_tape',
              actors: {
                ELENA: {
                  character_id: 'ELENA',
                  zone: 'bed_east_side',
                  posture: 'crouching',
                  action: 'peeling_tape',
                  props_held: ['FIRST_AID_KIT'],
                },
              },
              props: {},
              blocking_changed: false,
            },
          ],
        } as any,
        {
          movie_id: 'two_fingers_of_slack',
          characters: [{ id: 'ELENA', dna_prompt: 'Deep forest-green knit cardigan' }],
          props: [{ id: 'FIRST_AID_KIT', prompt: 'white hard-plastic household first-aid box with red cross emblem' }],
        } as any,
        {
          shot_id: 'shot_020',
          beat: 'peeling_the_tape',
          shot_type: 'MWS',
          subject: 'room.center',
          visual_details: 'Re-establishing wide shot showing new spatial arrangement: ELENA at bed_east_side, DANIEL at bed_main.',
        } as any,
        new Map([['ELENA', Buffer.from('elena-dna-sheet')]]),
        { stylePasses: 2 } as any
      );

      const step1Prompt = editSpy.mock.calls[0][2];
      expect(step1Prompt).not.toContain('HELD PROP CONTINUITY LOCK: ELENA holds ONLY [FIRST_AID_KIT');
      expect(step1Prompt).toContain('ELENA has EMPTY HANDS in image_1 and is NOT holding any handheld props or loose objects.');
    });

    it('isolates per-character lighting anchors via characterLightingAnchorsByChar and crops PNG anchor to subject swatch', async () => {
      const mockOpt = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (prompt: string) => prompt),
      };
      const mannequinEditor = new MannequinEditor(provider, mockOpt as any, 'nano-banana-2');
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(Buffer.from('step1-daniel'))
        .mockResolvedValueOnce(Buffer.from('step2-elena'))
        .mockResolvedValueOnce(Buffer.from('step3-realism'));

      const W = 320;
      const H = 180;
      const anchorStyledCanvas = createCanvas(W, H);
      const sCtx = anchorStyledCanvas.getContext('2d');
      sCtx.fillStyle = 'rgb(30, 26, 22)';
      sCtx.fillRect(0, 0, W, H);
      sCtx.fillStyle = 'rgb(140, 110, 90)';
      sCtx.fillRect(100, 30, 70, 130);
      const danielAnchorStyled = anchorStyledCanvas.toBuffer('image/png');

      const anchorIdCanvas = createCanvas(W, H);
      const idCtx = anchorIdCanvas.getContext('2d');
      idCtx.fillStyle = 'rgb(0, 0, 0)';
      idCtx.fillRect(0, 0, W, H);
      idCtx.fillStyle = 'rgb(0, 255, 0)';
      idCtx.fillRect(100, 30, 70, 130);
      const danielAnchorIdPass = anchorIdCanvas.toBuffer('image/png');

      await mannequinEditor.editShot(
        Buffer.from('beauty-two-shot'),
        {
          camera: { name: 'CAM_MCU_DANIEL', focal_length_mm: 50 },
          characters_in_frame: [
            {
              character_id: 'DANIEL',
              mannequin_color: 'green',
              screen_side: 'right',
              facing_camera: true,
              posture: 'sitting',
              z_local: -1.7,
              facing_direction: 'three-quarter front-left',
              box_2d: [0.34, 0.16, 1.0, 1.0],
            },
            {
              character_id: 'ELENA',
              mannequin_color: 'red',
              screen_side: 'left',
              facing_camera: false,
              posture: 'sitting',
              z_local: -1.3,
              facing_direction: 'three-quarter back-right',
              box_2d: [0.0, 0.19, 0.75, 1.0],
            },
          ],
          props_in_frame: [],
        },
        { scene_id: 'scene_01', location_id: 'BEDROOM', shots: [] } as any,
        {
          movie_id: 'two_fingers_of_slack',
          characters: [
            { id: 'DANIEL', dna_prompt: 'Shirtless man with bruising on lower left ribs' },
            { id: 'ELENA', dna_prompt: 'Woman in dark green cardigan' },
          ],
          props: [],
        } as any,
        {
          shot_id: 'shot_039',
          shot_type: 'MCU',
          subject: 'DANIEL',
          visual_details: 'MCU on DANIEL past ELENA',
        } as any,
        new Map([
          ['DANIEL', Buffer.from('daniel-sheet')],
          ['ELENA', Buffer.from('elena-sheet')],
        ]),
        {
          stylePasses: 2,
          characterLightingReference: danielAnchorStyled,
          characterLightingAnchor: {
            shotId: 'shot_004',
            characterId: 'DANIEL',
            styledBuffer: danielAnchorStyled,
            idPassBuffer: danielAnchorIdPass,
            mannequinColor: 'green',
          },
          characterLightingAnchorsByChar: {
            DANIEL: {
              shotId: 'shot_004',
              characterId: 'DANIEL',
              styledBuffer: danielAnchorStyled,
              idPassBuffer: danielAnchorIdPass,
              mannequinColor: 'green',
            },
          },
        } as any
      );

      expect(editSpy).toHaveBeenCalledTimes(3);

      // Step 1 (DANIEL): receives cropped swatch (< 320x180) rather than full wide-room anchor
      const step1Refs = editSpy.mock.calls[0][1];
      expect(step1Refs).toHaveLength(2);
      const swatchImg = await loadImage(step1Refs[1]);
      expect(swatchImg.width).toBeLessThan(W);
      expect(swatchImg.height).toBeLessThan(H);

      // Step 2 (ELENA): has no anchor in characterLightingAnchorsByChar, so must NOT receive DANIEL's anchor!
      const step2Refs = editSpy.mock.calls[1][1];
      const step2Prompt = editSpy.mock.calls[1][2];
      expect(step2Refs).toEqual([Buffer.from('elena-sheet')]);
      expect(step2Prompt).not.toContain('[SCENE CHARACTER LIGHTING CONTINUITY LOCK]');
    });

    it('ignores parenthetical anatomical notes in facing_direction so front-left never flips to STRICTLY TO THE RIGHT', async () => {
      const mockOpt = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (prompt: string) => prompt),
      };
      const mannequinEditor = new MannequinEditor(provider, mockOpt as any, 'nano-banana-2');
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(Buffer.from('step1-daniel'));

      await mannequinEditor.editShot(
        Buffer.from('beauty-shot-039'),
        {
          camera: { name: 'CAM_MCU', focal_length_mm: 50 },
          characters_in_frame: [
            {
              character_id: 'DANIEL',
              mannequin_color: 'green',
              screen_side: 'right',
              facing_camera: true,
              posture: 'sitting',
              z_local: -1.7,
              facing_direction:
                "three-quarter front-left (angled 3/4 toward the left edge of the frame / to the character's own right, front chest and 3/4 face visible, looking off-camera left)",
              box_2d: [0.34, 0.16, 1.0, 1.0],
            },
          ],
          props_in_frame: [],
        },
        { scene_id: 'scene_01', location_id: 'BEDROOM', shots: [] } as any,
        {
          movie_id: 'two_fingers_of_slack',
          characters: [{ id: 'DANIEL', dna_prompt: 'Shirtless man' }],
          props: [],
        } as any,
        {
          shot_id: 'shot_039',
          shot_type: 'MCU',
          subject: 'DANIEL',
          visual_details: 'MCU on DANIEL looking off-camera left',
        } as any,
        new Map([['DANIEL', Buffer.from('daniel-sheet')]]),
        { stylePasses: 1 } as any
      );

      const prompt = editSpy.mock.calls[0][2];
      expect(prompt).toContain('STRICTLY TO THE LEFT');
      expect(prompt).not.toContain('STRICTLY TO THE RIGHT');
      expect(prompt).not.toContain('CRITICAL OUTWARD EXIT ORIENTATION');
    });

    it('emits camera-relative anatomical left/right lock for front, right side profile, and rear views', async () => {
      const mockOpt = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (prompt: string) => prompt),
      };
      const mannequinEditor = new MannequinEditor(provider, mockOpt as any, 'nano-banana-2');
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValue(Buffer.from('step-result'));

      const runWithFacing = async (facingDirection: string, facingCamera: boolean) => {
        editSpy.mockClear();
        await mannequinEditor.editShot(
          Buffer.from('beauty'),
          {
            camera: { name: 'CAM_TEST', focal_length_mm: 50 },
            characters_in_frame: [
              {
                character_id: 'DANIEL',
                mannequin_color: 'green',
                screen_side: 'center',
                facing_camera: facingCamera,
                posture: 'sitting',
                z_local: -1.8,
                facing_direction: facingDirection,
                box_2d: [0.3, 0.15, 0.7, 0.95],
              },
            ],
            props_in_frame: [],
          },
          { scene_id: 'scene_01', location_id: 'BEDROOM', shots: [] } as any,
          {
            movie_id: 'two_fingers_of_slack',
            characters: [
              {
                id: 'DANIEL',
                dna_prompt: 'Shirtless man with mottled purple-yellow bruising along his lower left ribs',
              },
            ],
            props: [],
          } as any,
          { shot_id: 'shot_test', shot_type: 'MS', subject: 'DANIEL', visual_details: 'Shot of DANIEL' } as any,
          new Map([['DANIEL', Buffer.from('daniel-sheet')]]),
          { stylePasses: 1 } as any
        );
        return editSpy.mock.calls[0][2];
      };

      const frontPrompt = await runWithFacing('three-quarter front-left', true);
      expect(frontPrompt).toContain('[ANATOMICAL LEFT/RIGHT CAMERA-RELATIVE LOCK — DANIEL]');
      expect(frontPrompt).toMatch(/ANATOMICAL LEFT\b[^.\n]*VIEWER'S RIGHT/i);

      const rightProfilePrompt = await runWithFacing('facing right (side profile)', true);
      expect(rightProfilePrompt).toContain('[ANATOMICAL LEFT/RIGHT CAMERA-RELATIVE LOCK — DANIEL]');
      expect(rightProfilePrompt).toMatch(/camera-facing side[^.\n]*ANATOMICAL RIGHT/i);
      expect(rightProfilePrompt).toMatch(/ANATOMICAL LEFT\b[^.\n]*FAR SIDE AWAY FROM CAMERA/i);

      const rearPrompt = await runWithFacing('three-quarter back-right (facing back-right away from camera, rear 3/4 view)', false);
      expect(rearPrompt).toContain('[ANATOMICAL LEFT/RIGHT CAMERA-RELATIVE LOCK — DANIEL]');
      expect(rearPrompt).toMatch(/ANATOMICAL LEFT\b[^.\n]*VIEWER'S LEFT/i);
    });

    it('propagates beat world_state condition into character edit prompt and VisualQAGate contexts', async () => {
      const mockOpt = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (prompt: string) => prompt),
      };
      const mannequinEditor = new MannequinEditor(provider, mockOpt as any, 'nano-banana-2');
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(Buffer.from('step1-daniel'))
        .mockResolvedValueOnce(Buffer.from('step2-realism'));
      const mockQa = {
        inspectCharacterReplacement: vi.fn().mockResolvedValue({
          passed: true,
          hardInvariants: {
            targetReplaced: true,
            noResidualPlaceholderArtifacts: true,
            noDuplicateHumans: true,
            compositionPreserved: true,
            wardrobeMatched: true,
            lightingConsistent: true,
          },
          defects: [],
          repairPromptDelta: null,
          score: 95,
          confidence: 0.95,
        }),
        inspectFinalShot: vi.fn().mockResolvedValue({
          passed: true,
          characterCountExpected: 1,
          characterCountDetected: 1,
          lightingConsistent: true,
          defects: [],
          score: 95,
          confidence: 0.95,
        }),
      };

      const expectedCondition =
        'Active body dressing: ELASTIC_WRAP (Wrapped six-inch-wide tan woven elastic medical compression bandage around lower ribcage); NO OLD_RIB_TAPE (already removed)';

      await mannequinEditor.editShot(
        Buffer.from('beauty-shot-069'),
        {
          camera: { name: 'CAM_MCU_DANIEL', focal_length_mm: 50 },
          characters_in_frame: [
            {
              character_id: 'DANIEL',
              mannequin_color: 'green',
              screen_side: 'right',
              facing_camera: true,
              posture: 'sitting',
              z_local: -1.7,
              facing_direction: 'three-quarter front-left',
              box_2d: [0.3, 0.15, 0.95, 1.0],
            },
          ],
          props_in_frame: [],
        },
        {
          scene_id: 'scene_01',
          location_id: 'BEDROOM',
          shots: [],
          world_states: [
            {
              beat_id: 'doorway_ultimatum',
              actors: {
                DANIEL: {
                  character_id: 'DANIEL',
                  zone: 'bed_main',
                  posture: 'seated',
                  props_held: [],
                  condition: expectedCondition,
                },
              },
              props: {},
              blocking_changed: false,
            },
          ],
        } as any,
        {
          movie_id: 'two_fingers_of_slack',
          characters: [{ id: 'DANIEL', dna_prompt: 'Shirtless man' }],
          props: [],
        } as any,
        {
          shot_id: 'shot_069',
          beat: 'doorway_ultimatum',
          shot_type: 'MCU',
          subject: 'DANIEL',
          visual_details: 'MCU on DANIEL with tight tan elastic wrap around ribs',
        } as any,
        new Map([['DANIEL', Buffer.from('daniel-sheet')]]),
        {
          stylePasses: 2,
          qaGate: mockQa,
          qaEnabled: true,
        } as any
      );

      expect(editSpy).toHaveBeenCalledTimes(2);
      const step1Prompt = editSpy.mock.calls[0][2];
      const step2Prompt = editSpy.mock.calls[1][2];
      expect(step1Prompt).toContain('[BEAT BODY DRESSING & CONDITION LOCK — DANIEL]');
      expect(step1Prompt).toContain('ELASTIC_WRAP');
      expect(step2Prompt).toContain(expectedCondition);
      expect(mockQa.inspectCharacterReplacement).toHaveBeenCalledTimes(1);
      expect(mockQa.inspectCharacterReplacement.mock.calls[0][1].condition).toBe(expectedCondition);
      expect(mockQa.inspectFinalShot.mock.calls[0][1].expectedCharacters[0].condition).toBe(expectedCondition);
      expect(mockQa.inspectFinalShot.mock.calls[1][1].expectedCharacters[0].condition).toBe(expectedCondition);
    });

    it('uses reference-sheet default override directives so GONE dressings suppress baked-in tape while active dressings preserve it', async () => {
      const mockOpt = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (prompt: string) => prompt),
      };
      const mannequinEditor = new MannequinEditor(provider, mockOpt as any, 'nano-banana-2');
      const goneCondition =
        'Previously removed dressing [OLD_RIB_TAPE] is GONE — bare skin / natural bruising ONLY; NO medical tape, NO bandage wrap, NO chest gauze attached';
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(Buffer.from('step1-bare'))
        .mockResolvedValueOnce(Buffer.from('step2-realism'));

      await mannequinEditor.editShot(
        Buffer.from('beauty-shot-031'),
        {
          camera: { name: 'CAM_MWS_room_center', focal_length_mm: 24 },
          characters_in_frame: [
            {
              character_id: 'DANIEL',
              mannequin_color: 'green',
              screen_side: 'left',
              facing_camera: true,
              posture: 'sitting',
              z_local: -2.5,
              facing_direction: 'three-quarter front-left',
              box_2d: [0.25, 0.25, 0.55, 0.95],
            },
          ],
          props_in_frame: [],
        },
        {
          scene_id: 'scene_01',
          location_id: 'BEDROOM',
          shots: [],
          world_states: [
            {
              beat_id: 'sternum_pressure',
              actors: {
                DANIEL: {
                  character_id: 'DANIEL',
                  zone: 'bed_main',
                  posture: 'seated',
                  props_held: [],
                  condition: goneCondition,
                },
              },
              props: {},
              blocking_changed: false,
            },
          ],
        } as any,
        {
          movie_id: 'two_fingers_of_slack',
          characters: [{ id: 'DANIEL', dna_prompt: 'Shirtless man' }],
          props: [],
        } as any,
        {
          shot_id: 'shot_031',
          beat: 'sternum_pressure',
          shot_type: 'MWS',
          subject: 'room.center',
          visual_details: 'Wide shot on shirtless DANIEL with bare bruised ribs',
        } as any,
        new Map([['DANIEL', Buffer.from('daniel-sheet-with-tape')]]),
        {
          stylePasses: 2,
          qaEnabled: false,
        } as any
      );

      expect(editSpy).toHaveBeenCalledTimes(2);
      const step1Prompt = editSpy.mock.calls[0][2];
      const step2Prompt = editSpy.mock.calls[1][2];
      expect(step1Prompt).toContain("authoritative over image_2's default torso/dressing state");
      expect(step1Prompt).toContain('OMIT it completely to show bare skin/bruising only');
      expect(step1Prompt).toContain(goneCondition);
      expect(step2Prompt).toContain('reference sheet default torso/dressing state');
      expect(step2Prompt).toContain(goneCondition);
    });

    it('uses relaxed realism_upgrade thresholds for hasCharacterHeadOverflow and delegates Pass 2 head overflow to VisualQAGate while keeping scale underflow', async () => {
      const { createCanvas } = await import('canvas');
      const mannequinEditor = new MannequinEditor(provider);
      const W = 200;
      const H = 100;
      const charBox: [number, number, number, number] = [0.4, 0.3, 0.6, 0.9];

      // Construct beauty/before image: uniform dark background with character rectangle
      const beforeCanvas = createCanvas(W, H);
      const bCtx = beforeCanvas.getContext('2d');
      bCtx.fillStyle = 'rgb(40, 42, 48)';
      bCtx.fillRect(0, 0, W, H);
      bCtx.fillStyle = 'rgb(20, 150, 40)';
      bCtx.fillRect(Math.round(charBox[0] * W), Math.round(charBox[1] * H), Math.round(0.2 * W), Math.round(0.6 * H));
      const beforeBuf = beforeCanvas.toBuffer('image/png');

      // Moderate tone/hairline shadow delta (pixel diff = 67: > 55 character_replace threshold, < 95 realism_upgrade threshold)
      // covering y=0.22..0.28 above box top [0.30]: flagged by character_replace, tolerated by realism_upgrade.
      const mildLiftCanvas = createCanvas(W, H);
      const mCtx = mildLiftCanvas.getContext('2d');
      mCtx.fillStyle = 'rgb(52, 54, 60)';
      mCtx.fillRect(0, 0, W, H);
      mCtx.fillStyle = 'rgb(80, 75, 78)';
      mCtx.fillRect(Math.round(0.43 * W), Math.round(0.22 * H), Math.round(0.14 * W), Math.round(0.06 * H));
      mCtx.fillStyle = 'rgb(110, 95, 85)';
      mCtx.fillRect(Math.round(charBox[0] * W), Math.round(charBox[1] * H), Math.round(0.2 * W), Math.round(0.6 * H));
      const mildLiftBuf = mildLiftCanvas.toBuffer('image/png');

      expect(
        await mannequinEditor.hasCharacterHeadOverflow(beforeBuf, mildLiftBuf, charBox, {
          mode: 'character_replace',
        })
      ).toBe(true);
      expect(
        await mannequinEditor.hasCharacterHeadOverflow(beforeBuf, mildLiftBuf, charBox, {
          mode: 'realism_upgrade',
        })
      ).toBe(false);

      // Inside refineRealism: when qaGate is active, pixel-diff head overflow is skipped (only QA inspects),
      // while severe scale underflow still triggers retry/revert.
      const shrunkCanvas = createCanvas(W, H);
      const sCtx = shrunkCanvas.getContext('2d');
      sCtx.fillStyle = 'rgb(40, 42, 48)';
      sCtx.fillRect(0, 0, W, H);
      // Missing top/bottom of character -> shrunk below 50% of box
      sCtx.fillStyle = 'rgb(110, 95, 85)';
      sCtx.fillRect(Math.round(0.47 * W), Math.round(0.55 * H), Math.round(0.06 * W), Math.round(0.12 * H));
      const shrunkBuf = shrunkCanvas.toBuffer('image/png');

      const mockQa = {
        inspectFinalShot: vi.fn().mockResolvedValue({ passed: true, defects: [] }),
      };
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(shrunkBuf)
        .mockResolvedValueOnce(shrunkBuf);

      const underflowSpy = vi.spyOn(mannequinEditor, 'hasCharacterScaleUnderflow');
      const headOverflowSpy = vi.spyOn(mannequinEditor, 'hasCharacterHeadOverflow');
      let reverted = false;

      const out = await mannequinEditor.refineRealism(
        beforeBuf,
        {
          qaGate: mockQa as any,
          qaEnabled: true,
          sortedCharacters: [{ character_id: 'DANIEL', box_2d: charBox }],
          onRealismReverted: () => {
            reverted = true;
          },
        } as any,
        2,
        [Buffer.from('sheet')],
        ['DANIEL'],
        { scene_id: 's1', shots: [] } as any,
        { shot_id: 'shot_006', shot_type: 'MWS', visual_details: 'Wide shot' } as any
      );

      expect(headOverflowSpy).not.toHaveBeenCalled();
      expect(underflowSpy).toHaveBeenCalled();
      expect(editSpy).toHaveBeenCalledTimes(2);
      expect(reverted).toBe(true);
      expect(out).toBe(beforeBuf);
    });

    it('compositeSubframeCharacterEdit applies uniform border-ring median shift without scanline banding and leaves non-mannequin exterior untouched', async () => {
      const { createCanvas, loadImage } = await import('canvas');
      const mannequinEditor = new MannequinEditor(provider);
      const W = 200;
      const H = 120;
      const cropBox: [number, number, number, number] = [0.2, 0.1, 0.8, 0.9];
      const charBox: [number, number, number, number] = [0.42, 0.25, 0.58, 0.8];

      // Base image: uniform muted grey room wall + non-mannequin lamp in top-left of crop outside tight char box
      const baseCanvas = createCanvas(W, H);
      const bCtx = baseCanvas.getContext('2d');
      bCtx.fillStyle = 'rgb(100, 100, 100)';
      bCtx.fillRect(0, 0, W, H);
      // Warm bedside lamp inside cropBox (x=0.26..0.32, y=0.2..0.35), outside charBox [0.42..0.58]
      bCtx.fillStyle = 'rgb(210, 165, 95)';
      bCtx.fillRect(Math.round(0.26 * W), Math.round(0.2 * H), Math.round(0.06 * W), Math.round(0.15 * H));
      // Character mannequin inside charBox
      bCtx.fillStyle = 'rgb(20, 175, 40)';
      bCtx.fillRect(Math.round(charBox[0] * W), Math.round(charBox[1] * H), Math.round(0.16 * W), Math.round(0.55 * H));
      const baseBuf = baseCanvas.toBuffer('image/png');

      // Edited crop: +15 global brightness shift + bright orange artifact inside non-mannequin region (x=0.25..0.35)
      // + scanline-varying gradient right outside crop edge vs uniform wall
      const cropW = 120;
      const cropH = 96;
      const cropCanvas = createCanvas(cropW, cropH);
      const cCtx = cropCanvas.getContext('2d');
      cCtx.fillStyle = 'rgb(115, 115, 115)';
      cCtx.fillRect(0, 0, cropW, cropH);
      // Unwanted alteration over the bedside lamp area inside cropBox but outside tight charBox
      cCtx.fillStyle = 'rgb(10, 10, 220)';
      cCtx.fillRect(Math.round(0.1 * cropW), Math.round(0.125 * cropH), Math.round(0.12 * cropW), Math.round(0.2 * cropH));
      // Replaced human figure inside tight charBox (slightly outside crop center, mapped relative to cropBox [0.2..0.8, 0.1..0.9])
      const relX1 = (charBox[0] - cropBox[0]) / (cropBox[2] - cropBox[0]);
      const relY1 = (charBox[1] - cropBox[1]) / (cropBox[3] - cropBox[1]);
      const relX2 = (charBox[2] - cropBox[0]) / (cropBox[2] - cropBox[0]);
      const relY2 = (charBox[3] - cropBox[1]) / (cropBox[3] - cropBox[1]);
      cCtx.fillStyle = 'rgb(160, 125, 105)';
      cCtx.fillRect(Math.round(relX1 * cropW), Math.round(relY1 * cropH), Math.round((relX2 - relX1) * cropW), Math.round((relY2 - relY1) * cropH));
      const cropBuf = cropCanvas.toBuffer('image/png');

      const compositedBuf = await mannequinEditor.compositeSubframeCharacterEdit(
        baseBuf,
        cropBuf,
        cropBox,
        charBox
      );
      const outImg = await loadImage(compositedBuf);
      const outCanvas = createCanvas(outImg.width, outImg.height);
      const oCtx = outCanvas.getContext('2d');
      oCtx.drawImage(outImg, 0, 0);
      const data = oCtx.getImageData(0, 0, W, H).data;

      // 1. Bedside lamp outside tight charBox must remain warm yellow-orange, untouched by crop's blue artifact
      const lampIdx = (Math.round(0.27 * H) * W + Math.round(0.29 * W)) * 4;
      expect(data[lampIdx]).toBeGreaterThan(190);
      expect(data[lampIdx + 2]).toBeLessThan(115);

      // 2. Replaced human center should be skin/garment color compensated by median shift (-15 -> ~145, ~110, ~90)
      const charIdx = (Math.round(0.5 * H) * W + Math.round(0.5 * W)) * 4;
      expect(data[charIdx]).toBeGreaterThan(125);
      expect(data[charIdx] - data[charIdx + 2]).toBeGreaterThan(35);

      // 3. Top and bottom background rows immediately inside feather zone must be uniform (no per-row banding)
      const bgRowTopIdx = (Math.round(0.22 * H) * W + Math.round(0.65 * W)) * 4;
      const bgRowBotIdx = (Math.round(0.75 * H) * W + Math.round(0.65 * W)) * 4;
      expect(Math.abs(data[bgRowTopIdx] - data[bgRowBotIdx])).toBeLessThanOrEqual(3);
    });

    it('runs Pass 3 continuity fallback on mid/end frame when Pass 2 realism reverts and fallbackContinuityReference is provided, and skips Pass 3 when Pass 2 succeeds', async () => {
      const mannequinEditor = new MannequinEditor(provider);
      const beautyEnd = Buffer.from('beauty-end');
      const step1Out = Buffer.from('step1-end');
      const step3FallbackOut = Buffer.from('step3-continuity-end');

      const baseArgs: [any, any, any, any, any] = [
        {
          camera: { name: 'CAM_TEST' },
          characters_in_frame: [{ character_id: 'DANIEL', mannequin_color: 'green', box_2d: [0.3, 0.2, 0.7, 0.9] }],
        },
        { scene_id: 'scene_01', shots: [] },
        { movie_id: 'm1', characters: [{ id: 'DANIEL', dna_prompt: 'Man' }] },
        { shot_id: 'shot_068', shot_type: 'MCU', visual_details: 'Close-up on Daniel' },
        new Map([['DANIEL', Buffer.from('daniel-sheet')]]),
      ];

      // Case A: Pass 2 fails QA twice and reverts -> Pass 3 fallback runs with fallbackContinuityReference
      const mockQaRevert = {
        inspectCharacterReplacement: vi.fn().mockResolvedValue({ passed: true, defects: [] }),
        inspectFinalShot: vi
          .fn()
          .mockResolvedValueOnce({ passed: false, defects: ['scale mismatch'] })
          .mockResolvedValueOnce({ passed: false, defects: ['scale mismatch'] })
          .mockResolvedValueOnce({ passed: true, defects: [] }),
      };

      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(step1Out) // Step 1
        .mockResolvedValueOnce(Buffer.from('bad-realism-1')) // Pass 2 attempt 1
        .mockResolvedValueOnce(Buffer.from('bad-realism-2')) // Pass 2 attempt 2 -> reverts
        .mockResolvedValueOnce(step3FallbackOut); // Pass 3 fallback

      const outReverted = await mannequinEditor.editShot(
        beautyEnd,
        baseArgs[0],
        baseArgs[1],
        baseArgs[2],
        baseArgs[3],
        baseArgs[4],
        {
          frameRole: 'end',
          fallbackContinuityReference: Buffer.from('fallback-ref-swatch'),
          qaGate: mockQaRevert as any,
          qaEnabled: true,
        } as any
      );

      expect(outReverted).toEqual(step3FallbackOut);
      // 4 editMannequin calls: Step 1 + 2 Pass 2 attempts + 1 Pass 3 fallback
      expect(editSpy).toHaveBeenCalledTimes(4);
      expect(editSpy.mock.calls[3][1]).toContainEqual(Buffer.from('fallback-ref-swatch'));

      // Case B: Pass 2 succeeds on first attempt (and no primary continuityReference) -> Pass 3 skipped even though fallbackContinuityReference is passed
      editSpy.mockReset();
      const step2Out = Buffer.from('good-realism');
      editSpy
        .mockResolvedValueOnce(step1Out)
        .mockResolvedValueOnce(step2Out);

      const mockQaPass = {
        inspectCharacterReplacement: vi.fn().mockResolvedValue({ passed: true, defects: [] }),
        inspectFinalShot: vi.fn().mockResolvedValue({ passed: true, defects: [] }),
      };

      const outSucceeded = await mannequinEditor.editShot(
        beautyEnd,
        baseArgs[0],
        baseArgs[1],
        baseArgs[2],
        baseArgs[3],
        baseArgs[4],
        {
          frameRole: 'end',
          fallbackContinuityReference: Buffer.from('fallback-ref-swatch'),
          qaGate: mockQaPass as any,
          qaEnabled: true,
        } as any
      );

      expect(outSucceeded).toEqual(step2Out);
      expect(editSpy).toHaveBeenCalledTimes(2);
    });

    it('suppresses primary_lighting: daylight in NIGHT/dusk scenes while preserving it in DAY scenes', () => {
      const mannequinEditor = new MannequinEditor(provider) as any;
      const nightRes = mannequinEditor.buildSceneLightingLockBlock(
        { scene_id: 's1', time_of_day: 'NIGHT' },
        { metadata: { time_of_day: 'NIGHT' }, locations: [{ id: 'L1', location_prompt: 'Suburban bedroom' }] },
        { camera_backdrop: { primary_lighting: 'daylight' } }
      );
      expect(nightRes.lockBlock).not.toMatch(/primary_lighting:\s*daylight/i);
      expect(nightRes.lockBlock).toContain('time_of_day: NIGHT');

      const dayRes = mannequinEditor.buildSceneLightingLockBlock(
        { scene_id: 's1', time_of_day: 'DAY' },
        { metadata: { time_of_day: 'DAY' }, locations: [{ id: 'L1', location_prompt: 'Suburban bedroom' }] },
        { camera_backdrop: { primary_lighting: 'daylight' } }
      );
      expect(dayRes.lockBlock).toContain('primary_lighting: daylight');
    });

    it('resolves angle-aware rib tape condition: omits front rib tape on back/rear views and preserves it on frontal/left-flank views', async () => {
      const mannequinEditor = new MannequinEditor(provider);
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValue(Buffer.from('styled'));

      const beatCondition = 'Active body dressing: weathered beige medical tape across lower-left ribs; NO ELASTIC_WRAP worn yet';

      // 1. Rear back-turned angle (shot_009): must NOT paint front rib tape onto his back
      await mannequinEditor.editShot(
        Buffer.from('beauty-back'),
        {
          camera: { name: 'CAM_MS_rear' },
          characters_in_frame: [
            {
              character_id: 'DANIEL',
              mannequin_color: 'green',
              facing_camera: false,
              facing_direction: 'facing away (back view)',
              yaw_deg: 170,
              box_2d: [0.3, 0.2, 0.7, 0.9],
            },
          ],
        } as any,
        {
          scene_id: 's1',
          world_states: [
            {
              beat_id: 'b1',
              actors: {
                DANIEL: { character_id: 'DANIEL', condition: beatCondition, props_held: [] },
              },
              props: {},
            },
          ],
          shots: [],
        } as any,
        { movie_id: 'm1', characters: [{ id: 'DANIEL', dna_prompt: 'Shirtless man' }] } as any,
        { shot_id: 'shot_009', beat: 'b1', shot_type: 'MS', visual_details: 'Rear view of Daniel walking to bed' } as any,
        new Map([['DANIEL', Buffer.from('daniel-sheet')]]),
        { stylePasses: 1, qaEnabled: false } as any
      );

      const backPrompt = editSpy.mock.calls[0][2];
      expect(backPrompt).toContain('OCCLUDED from this rear view');
      expect(backPrompt).toContain('NEVER paint front rib tape or bandages onto the visible back or lumbar spine');
      expect(backPrompt).toContain('Do NOT paint front/far-side dressings onto this visible camera angle');
      expect(backPrompt).toContain('NO ELASTIC_WRAP worn yet');

      // 2. Frontal/left-flank view: preserves active rib tape on lower-left ribs
      editSpy.mockClear();
      await mannequinEditor.editShot(
        Buffer.from('beauty-front'),
        {
          camera: { name: 'CAM_MS_front' },
          characters_in_frame: [
            {
              character_id: 'DANIEL',
              mannequin_color: 'green',
              facing_camera: true,
              facing_direction: 'three-quarter front-left',
              yaw_deg: -30,
              box_2d: [0.3, 0.2, 0.7, 0.9],
            },
          ],
        } as any,
        {
          scene_id: 's1',
          world_states: [
            {
              beat_id: 'b1',
              actors: {
                DANIEL: { character_id: 'DANIEL', condition: beatCondition, props_held: [] },
              },
              props: {},
            },
          ],
          shots: [],
        } as any,
        { movie_id: 'm1', characters: [{ id: 'DANIEL', dna_prompt: 'Shirtless man' }] } as any,
        { shot_id: 'shot_006', beat: 'b1', shot_type: 'MS', visual_details: 'Front view of Daniel seated' } as any,
        new Map([['DANIEL', Buffer.from('daniel-sheet')]]),
        { stylePasses: 1, qaEnabled: false } as any
      );

      const frontPrompt = editSpy.mock.calls[0][2];
      expect(frontPrompt).toContain('weathered beige medical tape across lower-left ribs');
      expect(frontPrompt).not.toContain('occluded on DANIEL\'s anatomical front');
    });

    it('omits opposite-yaw visual face swatch in Step 1 and Pass 2 while preserving same-side visual face swatches', async () => {
      const mannequinEditor = new MannequinEditor(provider);
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValue(Buffer.from('styled'));

      const anchorLeftYaw = {
        shotId: 'shot_004',
        styledBuffer: Buffer.from('anchor-styled-left'),
        beautyBuffer: Buffer.from('anchor-beauty-left'),
        mannequinColor: 'green',
        yawDeg: -28,
      };

      // Opposite yaw target (+28°): visual swatch omitted in Step 1 & Pass 2
      await mannequinEditor.editShot(
        Buffer.from('beauty-right'),
        {
          camera: { name: 'CAM_CU_DANIEL' },
          characters_in_frame: [
            {
              character_id: 'DANIEL',
              mannequin_color: 'green',
              facing_camera: true,
              facing_direction: 'three-quarter front-right',
              yaw_deg: 28,
              box_2d: [0.3, 0.2, 0.7, 0.9],
            },
          ],
        } as any,
        { scene_id: 's1', shots: [] } as any,
        { movie_id: 'm1', characters: [{ id: 'DANIEL', dna_prompt: 'Man' }] } as any,
        { shot_id: 'shot_029', shot_type: 'CU', visual_details: 'Close-up facing right' } as any,
        new Map([['DANIEL', Buffer.from('daniel-sheet')]]),
        {
          stylePasses: 2,
          qaEnabled: false,
          characterLightingReference: anchorLeftYaw.styledBuffer,
          characterLightingAnchor: anchorLeftYaw,
        } as any
      );

      expect(editSpy).toHaveBeenCalledTimes(2);
      // Step 1: only character sheet attached (opposite-yaw swatch omitted)
      expect(editSpy.mock.calls[0][1]).toEqual([Buffer.from('daniel-sheet')]);
      expect(editSpy.mock.calls[0][2]).not.toContain('CANONICAL CHARACTER LIGHTING SWATCH');
      // Pass 2: only character sheet attached (opposite-yaw swatch omitted)
      expect(editSpy.mock.calls[1][1]).toEqual([Buffer.from('daniel-sheet')]);
      expect(editSpy.mock.calls[1][2]).not.toContain('CHARACTER FACIAL LIGHTING & EXPOSURE SWATCH');

      // Same-side yaw target (-25°): visual swatch IS attached in Step 1 & Pass 2
      editSpy.mockClear();
      await mannequinEditor.editShot(
        Buffer.from('beauty-left'),
        {
          camera: { name: 'CAM_CU_DANIEL' },
          characters_in_frame: [
            {
              character_id: 'DANIEL',
              mannequin_color: 'green',
              facing_camera: true,
              facing_direction: 'three-quarter front-left',
              yaw_deg: -25,
              box_2d: [0.3, 0.2, 0.7, 0.9],
            },
          ],
        } as any,
        { scene_id: 's1', shots: [] } as any,
        { movie_id: 'm1', characters: [{ id: 'DANIEL', dna_prompt: 'Man' }] } as any,
        { shot_id: 'shot_025', shot_type: 'CU', visual_details: 'Close-up facing left' } as any,
        new Map([['DANIEL', Buffer.from('daniel-sheet')]]),
        {
          stylePasses: 2,
          qaEnabled: false,
          characterLightingReference: anchorLeftYaw.styledBuffer,
          characterLightingAnchor: anchorLeftYaw,
        } as any
      );

      expect(editSpy).toHaveBeenCalledTimes(2);
      expect(editSpy.mock.calls[0][1]).toEqual([Buffer.from('daniel-sheet'), Buffer.from('anchor-styled-left')]);
      expect(editSpy.mock.calls[1][1]).toEqual([Buffer.from('daniel-sheet'), Buffer.from('anchor-styled-left')]);
    });

    it('suppresses unmodeled held-prop locks and QA propsHeld requirements when prop is absent from props_in_frame even if visual_details mentions carrying it (shot_006 Option A regression), and preserves them when modeled in props_in_frame', async () => {
      const mannequinEditor = new MannequinEditor(provider);
      const editSpy = vi
        .spyOn(provider, 'editMannequin')
        .mockResolvedValueOnce(Buffer.from('step1-elena'))
        .mockResolvedValueOnce(Buffer.from('step2-realism'))
        .mockResolvedValueOnce(Buffer.from('step1-elena-modeled'))
        .mockResolvedValueOnce(Buffer.from('step2-realism-modeled'));

      const mockQa = {
        inspectCharacterReplacement: vi.fn().mockResolvedValue({ passed: true, defects: [] }),
        inspectFinalShot: vi.fn().mockResolvedValue({ passed: true, defects: [], warnings: [], score: 90 }),
      };

      const elenaCharMeta = {
        character_id: 'ELENA',
        mannequin_color: 'red',
        screen_side: 'center',
        facing_camera: true,
        facing_direction: 'three-quarter front-right',
        posture: 'standing',
        z_local: -2.4,
        box_2d: [0.32, 0.09, 0.66, 1.0],
      };

      const scene = {
        scene_id: 'scene_01',
        location_id: 'BEDROOM',
        shots: [],
        world_states: [
          {
            beat_id: 'hidden_draft',
            actors: {
              ELENA: {
                character_id: 'ELENA',
                zone: 'doorway_zone',
                posture: 'standing',
                action: 'carrying $FIRST_AID_KIT',
                props_held: ['FIRST_AID_KIT'],
              },
            },
            props: { FIRST_AID_KIT: { prop_id: 'FIRST_AID_KIT', location: 'held_by:ELENA' } },
          },
        ],
      } as any;

      const sequence = {
        movie_id: 'two_fingers_of_slack',
        characters: [{ id: 'ELENA', dna_prompt: 'Deep forest-green knit cardigan' }],
        props: [
          {
            id: 'FIRST_AID_KIT',
            prompt: 'A compact white hard-plastic household first-aid box with a muted red cross emblem',
            role: 'dressing',
          },
        ],
      } as any;

      const shot006 = {
        shot_id: 'shot_006',
        beat: 'hidden_draft',
        shot_type: 'MS',
        subject: 'ELENA',
        visual_details:
          'Medium shot on ELENA standing in the bedroom doorway carrying the compact white first aid kit against her forest-green cardigan hip as she steps across the threshold.',
      } as any;

      // Case 1: props_in_frame is empty (3D mannequin has empty hands) -> suppress held prop in prompt AND in QA
      await mannequinEditor.editShot(
        Buffer.from('beauty-shot-006'),
        {
          camera: { name: 'CAM_MS_ELENA', focal_length_mm: 50 },
          characters_in_frame: [elenaCharMeta],
          props_in_frame: [],
        } as any,
        scene,
        sequence,
        shot006,
        new Map([['ELENA', Buffer.from('elena-dna-sheet')]]),
        {
          stylePasses: 2,
          propReferences: new Map([['FIRST_AID_KIT', Buffer.from('kit-ref')]]),
          qaGate: mockQa as any,
          qaEnabled: true,
        } as any
      );

      const unmodeledStep1Prompt = editSpy.mock.calls[0][2];
      expect(unmodeledStep1Prompt).not.toContain('HELD PROP CONTINUITY LOCK: ELENA holds ONLY [FIRST_AID_KIT');
      expect(unmodeledStep1Prompt).toContain('[LOCKED ARM POSE & EMPTY-HANDS CONTINUITY — ELENA]');
      expect(mockQa.inspectFinalShot).toHaveBeenCalledTimes(2); // Pass 2 + Final QA
      expect(mockQa.inspectFinalShot.mock.calls[0][1].expectedCharacters[0].propsHeld).toBeUndefined();
      expect(mockQa.inspectFinalShot.mock.calls[1][1].expectedCharacters[0].propsHeld).toBeUndefined();

      // Case 2: FIRST_AID_KIT IS physically present in props_in_frame -> enforce held prop lock AND QA propsHeld
      mockQa.inspectFinalShot.mockClear();
      await mannequinEditor.editShot(
        Buffer.from('beauty-shot-006-modeled'),
        {
          camera: { name: 'CAM_MS_ELENA', focal_length_mm: 50 },
          characters_in_frame: [elenaCharMeta],
          props_in_frame: [
            {
              prop_id: 'FIRST_AID_KIT',
              object_name: 'first_aid_kit_mesh',
              screen_side: 'center',
              box_2d: [0.4, 0.5, 0.55, 0.65],
            },
          ],
        } as any,
        scene,
        sequence,
        shot006,
        new Map([['ELENA', Buffer.from('elena-dna-sheet')]]),
        {
          stylePasses: 2,
          propReferences: new Map([['FIRST_AID_KIT', Buffer.from('kit-ref')]]),
          qaGate: mockQa as any,
          qaEnabled: true,
        } as any
      );

      const modeledStep1Prompt = editSpy.mock.calls[2][2];
      expect(modeledStep1Prompt).toContain('HELD PROP CONTINUITY LOCK: ELENA holds ONLY [FIRST_AID_KIT');
      expect(mockQa.inspectFinalShot).toHaveBeenCalledTimes(2);
      expect(mockQa.inspectFinalShot.mock.calls[0][1].expectedCharacters[0].propsHeld).toEqual(['FIRST_AID_KIT']);
      expect(mockQa.inspectFinalShot.mock.calls[1][1].expectedCharacters[0].propsHeld).toEqual(['FIRST_AID_KIT']);
    });

    it('culls mannequins visible in X-ray id_pass but completely occluded behind foreground geometry in beauty (shot_006/shot_009 regression)', async () => {
      const W = 200;
      const H = 100;

      // Beauty: dark wooden booth wall covers x=[90..150] where GREEN sits in id_pass, while RED is visible at [30..70]
      const beautyCanvas = createCanvas(W, H);
      const bctx = beautyCanvas.getContext('2d');
      bctx.fillStyle = 'rgb(28, 16, 10)';
      bctx.fillRect(0, 0, W, H);
      bctx.fillStyle = 'rgb(190, 45, 38)';
      bctx.fillRect(30, 20, 40, 60);
      const beautyBuf = beautyCanvas.toBuffer('image/png');

      // ID pass has BOTH RED (visible) and GREEN (occluded behind wall in beauty)
      const idCanvas = createCanvas(W, H);
      const ictx = idCanvas.getContext('2d');
      ictx.fillStyle = 'rgb(0, 0, 0)';
      ictx.fillRect(0, 0, W, H);
      ictx.fillStyle = 'rgb(255, 0, 0)';
      ictx.fillRect(30, 20, 40, 60);
      ictx.fillStyle = 'rgb(0, 255, 0)';
      ictx.fillRect(90, 15, 60, 85);
      const idBuf = idCanvas.toBuffer('image/png');

      const provider: any = { editMannequin: vi.fn() };
      const editSpy = provider.editMannequin.mockResolvedValue(beautyBuf);
      const mannequinEditor = new MannequinEditor(provider, undefined, 'nano-banana-2.1');

      await mannequinEditor.editShot(
        beautyBuf,
        {
          camera: { name: 'CAM_OTS_MIRIAM', focal_length_mm: 24 },
          characters_in_frame: [
            { character_id: 'MIRIAM', mannequin_color: 'red', posture: 'sitting', z_local: -3.4 },
            { character_id: 'SANJAY', mannequin_color: 'green', posture: 'sitting', z_local: -2.4 },
          ],
          props_in_frame: [],
        } as any,
        { scene_bible: { cast: [] } } as any,
        { characters: [{ id: 'MIRIAM', dna_prompt: 'Miriam' }, { id: 'SANJAY', dna_prompt: 'Sanjay' }] } as any,
        { shot_id: 'shot_006', characters: ['MIRIAM', 'SANJAY'], visual_details: 'OTS framing Miriam' } as any,
        new Map([
          ['MIRIAM', Buffer.from('miriam-sheet')],
          ['SANJAY', Buffer.from('sanjay-sheet')],
        ]),
        { idPassImage: idBuf, stylePasses: 1 } as any,
      );

      // Should ONLY edit RED MIRIAM (single pass = 1 call), never occluded GREEN SANJAY
      expect(editSpy).toHaveBeenCalledTimes(1);
      expect(editSpy.mock.calls[0][2]).toContain('MIRIAM');
      expect(editSpy.mock.calls[0][2]).not.toContain('SANJAY');
    });

    it('keeps dimly shaded visible mannequins in beauty plate (shot_005 regression)', async () => {
      const W = 200;
      const H = 100;

      // Beauty: dimly lit green mannequin (rgb(45, 78, 30)) under dark ambient shadow
      const beautyCanvas = createCanvas(W, H);
      const bctx = beautyCanvas.getContext('2d');
      bctx.fillStyle = 'rgb(18, 12, 8)';
      bctx.fillRect(0, 0, W, H);
      bctx.fillStyle = 'rgb(45, 78, 30)';
      bctx.fillRect(80, 30, 40, 40);
      const beautyBuf = beautyCanvas.toBuffer('image/png');

      const idCanvas = createCanvas(W, H);
      const ictx = idCanvas.getContext('2d');
      ictx.fillStyle = 'rgb(0, 0, 0)';
      ictx.fillRect(0, 0, W, H);
      ictx.fillStyle = 'rgb(0, 255, 0)';
      ictx.fillRect(80, 30, 40, 40);
      const idBuf = idCanvas.toBuffer('image/png');

      const mannequinEditor = new MannequinEditor({} as any);
      const res = await (mannequinEditor as any).getMannequinIdPassBounds(idBuf, 'green', beautyBuf);
      expect(res.visible).toBe(true);
      expect(res.occludedInBeauty).toBeUndefined();
    });

    it('detects bright bounce-lit cyan mannequin while still culling peach and cool-white drywall', async () => {
      const W = 200;
      const H = 120;
      const idCanvas = createCanvas(W, H);
      const ictx = idCanvas.getContext('2d');
      ictx.fillStyle = 'rgb(0, 0, 0)';
      ictx.fillRect(0, 0, W, H);
      ictx.fillStyle = 'rgb(0, 255, 255)';
      ictx.fillRect(60, 20, 40, 60);
      const idBuf = idCanvas.toBuffer('image/png');

      const makeBeauty = (rgb: string) => {
        const c = createCanvas(W, H);
        const ctx = c.getContext('2d');
        ctx.fillStyle = 'rgb(200, 160, 140)';
        ctx.fillRect(0, 0, W, H);
        ctx.fillStyle = rgb;
        ctx.fillRect(60, 20, 40, 60);
        return c.toBuffer('image/png');
      };

      const mannequinEditor = new MannequinEditor({} as any);
      const cyanRes = await (mannequinEditor as any).getMannequinIdPassBounds(idBuf, 'cyan', makeBeauty('rgb(186, 224, 220)'));
      expect(cyanRes.visible).toBe(true);
      expect(cyanRes.occludedInBeauty).toBeUndefined();

      const peachRes = await (mannequinEditor as any).getMannequinIdPassBounds(idBuf, 'cyan', makeBeauty('rgb(235, 185, 155)'));
      expect(peachRes.visible).toBe(false);
      expect(peachRes.occludedInBeauty).toBe(true);

      const drywallRes = await (mannequinEditor as any).getMannequinIdPassBounds(idBuf, 'cyan', makeBeauty('rgb(220, 228, 232)'));
      expect(drywallRes.visible).toBe(false);
      expect(drywallRes.occludedInBeauty).toBe(true);
    });
  });

  describe('Qwen Image 2.1 concise prompts & QA sanitization', () => {
    it('sanitizeQaFeedbackForEditPrompt rewrites QA-internal image_1/image_2/image_3 references', () => {
      const raw = 'image_1 is a collage. Miriam does not match the foreground mannequin in image_2 or image 2, and preserve the radiator from image_3.';
      const sanitized = sanitizeQaFeedbackForEditPrompt(raw);
      expect(sanitized).not.toMatch(/\bimage[_ ](?:2|3)\b/i);
      expect(sanitized).toContain('the previous attempt was a collage');
      expect(sanitized).toContain('in the original scene');
      expect(sanitized).toContain('from the original scene');
    });

    it('uses concise conflict-free prompts, sets image labels, and avoids Nano Banana boilerplate for qwen-image-2.1', async () => {
      const W = 600;
      const H = 340;
      const beautyCanvas = createCanvas(W, H);
      const bctx = beautyCanvas.getContext('2d');
      bctx.fillStyle = 'rgb(28, 16, 10)';
      bctx.fillRect(0, 0, W, H);
      bctx.fillStyle = 'rgb(25, 200, 35)';
      bctx.fillRect(140, 150, 54, 78); // [23%-32%, 44%-67%]
      const beautyBuf = beautyCanvas.toBuffer('image/png');

      const idCanvas = createCanvas(W, H);
      const ictx = idCanvas.getContext('2d');
      ictx.fillStyle = 'rgb(0, 0, 0)';
      ictx.fillRect(0, 0, W, H);
      ictx.fillStyle = 'rgb(0, 255, 0)';
      ictx.fillRect(140, 150, 54, 78);
      const idBuf = idCanvas.toBuffer('image/png');

      const editedCanvas = createCanvas(W, H);
      const ectx = editedCanvas.getContext('2d');
      ectx.fillStyle = 'rgb(160, 120, 90)';
      ectx.fillRect(0, 0, W, H);
      const editedBuf = editedCanvas.toBuffer('image/png');

      const provider: any = { editMannequin: vi.fn().mockResolvedValue(editedBuf) };
      const mannequinEditor = new MannequinEditor(provider, undefined, 'qwen-image-2.1');

      await mannequinEditor.editShot(
        beautyBuf,
        {
          camera: { name: 'CAM_WIDE', focal_length_mm: 15 },
          camera_backdrop: { has_window: false },
          characters_in_frame: [
            {
              character_id: 'SANJAY',
              mannequin_color: 'green',
              posture: 'sitting',
              screen_side: 'left',
              facing_direction: 'three-quarter front-right',
              box_2d: [0.23, 0.44, 0.32, 0.67],
              z_local: -4.6,
            },
          ],
          props_in_frame: [],
        } as any,
        {
          scene_bible: { cast: [{ id: 'SANJAY', wardrobe: 'olive overshirt, dark pants' }] },
          standing_set_id: 'korean_bbq_booth',
          location_id: 'BBQ_DINING',
          time_of_day: 'NIGHT',
        } as any,
        {
          characters: [{ id: 'SANJAY', dna_prompt: 'Sanjay' }],
          locations: [
            {
              id: 'BBQ_DINING',
              location_prompt:
                "Frosted glass storefront exit door with a turned 'CLOSED' sign and stacked wooden chairs.",
            },
          ],
        } as any,
        { shot_id: 'shot_001', shot_type: 'WS', characters: ['SANJAY'], visual_details: 'Wide shot' } as any,
        new Map([['SANJAY', Buffer.from('sanjay-sheet')]]),
        { idPassImage: idBuf, enableSubframeCrop: true, stylePasses: 1 } as any,
      );

      expect(provider.editMannequin).toHaveBeenCalledTimes(1);
      const [, charRefs, charPrompt, charOpts] = provider.editMannequin.mock.calls[0];
      expect(charRefs).toHaveLength(1);
      expect(charPrompt.split(/\s+/).length).toBeLessThan(350);
      expect(charPrompt).not.toContain('[STRICT REQUIREMENTS]');
      expect(charPrompt).not.toContain('Retail/Convenience Store');
      expect(charPrompt).not.toContain('CLOSED');
      expect(charPrompt).toContain('time_of_day: NIGHT');
      // Sub-frame crop mode must NOT emit conflicting full-frame box [23%-32%, 44%-67%]
      expect(charPrompt).toContain('cropped frame');
      expect(charPrompt).not.toContain('23%-32%');
      expect(charOpts?.inputImageLabel).toBeTruthy();
      expect(charOpts?.referenceLabels?.length).toBeGreaterThan(0);
    });

    it('drops character reference sheets and uses concise prompts in refineRealism and alignContinuityWorld for qwen-image-2.1', async () => {
      const dummyImg = Buffer.from('frame');
      const locRef = Buffer.from('loc-ref');
      const charSheet = Buffer.from('char-sheet');
      const provider: any = { editMannequin: vi.fn().mockResolvedValue(dummyImg) };
      const mannequinEditor = new MannequinEditor(provider, undefined, 'qwen-image-2.1');

      await mannequinEditor.refineRealism(
        dummyImg,
        {
          aspectRatio: '16:9',
          locationStyleReference: locRef,
          sequence: {
            locations: [
              {
                id: 'BBQ_DINING',
                location_prompt:
                  "Frosted glass storefront exit door with a turned 'CLOSED' sign and stacked wooden chairs.",
              },
            ],
          },
        } as any,
        3,
        [charSheet],
        ['SANJAY'],
        { standing_set_id: 'korean_bbq_booth', location_id: 'BBQ_DINING', time_of_day: 'NIGHT' } as any,
        { shot_id: 'shot_001', shot_type: 'WS', visual_details: 'Wide shot' } as any
      );

      expect(provider.editMannequin).toHaveBeenCalledTimes(1);
      const [, realismRefs, realismPrompt] = provider.editMannequin.mock.calls[0];
      expect(realismRefs).toEqual([locRef]);
      expect(realismPrompt.split(/\s+/).length).toBeLessThan(250);
      expect(realismPrompt).not.toContain('Retail/Convenience Store');
      expect(realismPrompt).not.toContain('CLOSED');
      expect(realismPrompt).toContain('time_of_day: NIGHT');

      await mannequinEditor.alignContinuityWorld(
        locRef,
        dummyImg,
        [{ character_id: 'SANJAY', posture: 'sitting', screen_side: 'left', box_2d: [0.23, 0.44, 0.32, 0.67] }],
        { standing_set_id: 'korean_bbq_booth' } as any,
        4,
        { activeCharSheets: [charSheet], activeCharNames: ['SANJAY'] } as any,
        { shot_id: 'shot_001', shot_type: 'WS', visual_details: 'Wide shot' } as any
      );

      expect(provider.editMannequin).toHaveBeenCalledTimes(2);
      const [, continuityRefs, continuityPrompt] = provider.editMannequin.mock.calls[1];
      expect(continuityRefs).toEqual([locRef]);
      expect(continuityPrompt.split(/\s+/).length).toBeLessThan(250);
      expect(continuityPrompt).toContain('SANJAY');
    });

    it('strips lower-body wardrobe, hands, and legs on tight CU shots and locks refineRealism framing for qwen-image-2.1', async () => {
      const W = 400;
      const H = 225;
      const beautyCanvas = createCanvas(W, H);
      const bctx = beautyCanvas.getContext('2d');
      bctx.fillStyle = 'rgb(24, 14, 10)';
      bctx.fillRect(0, 0, W, H);
      bctx.fillStyle = 'rgb(210, 40, 35)';
      bctx.fillRect(12, 0, 368, H); // [3%-95%, 0%-100%]
      const beautyBuf = beautyCanvas.toBuffer('image/png');

      const idCanvas = createCanvas(W, H);
      const ictx = idCanvas.getContext('2d');
      ictx.fillStyle = 'rgb(0, 0, 0)';
      ictx.fillRect(0, 0, W, H);
      ictx.fillStyle = 'rgb(255, 0, 0)';
      ictx.fillRect(12, 0, 368, H);
      const idBuf = idCanvas.toBuffer('image/png');

      const editedCanvas = createCanvas(W, H);
      const ectx = editedCanvas.getContext('2d');
      ectx.fillStyle = 'rgb(165, 130, 105)';
      ectx.fillRect(0, 0, W, H);
      const editedBuf = editedCanvas.toBuffer('image/png');

      const provider: any = { editMannequin: vi.fn().mockResolvedValue(editedBuf) };
      const mannequinEditor = new MannequinEditor(provider, undefined, 'qwen-image-2.1');
      const wideRoomLocRef = Buffer.from('wide-room-loc-ref');
      const miriamLightingSwatch = Buffer.from('miriam-lighting-swatch');

      await mannequinEditor.editShot(
        beautyBuf,
        {
          camera: { name: 'CAM_CU_MIRIAM', focal_length_mm: 85 },
          characters_in_frame: [
            {
              character_id: 'MIRIAM',
              mannequin_color: 'red',
              posture: 'standing',
              screen_side: 'center',
              facing_direction: 'three-quarter front-right',
              box_2d: [0.03, 0.0, 0.95, 1.0],
              z_local: -0.7,
            },
          ],
          props_in_frame: [],
        } as any,
        {
          scene_bible: {
            cast: [
              {
                id: 'MIRIAM',
                wardrobe:
                  'a crisp charcoal-black short-sleeve restaurant button-up, worn olive-canvas half-apron with deep front pockets, dark straight jeans, and practical black slip-resistant clogs',
              },
            ],
          },
          standing_set_id: 'korean_bbq_booth',
        } as any,
        { characters: [{ id: 'MIRIAM', dna_prompt: 'Miriam' }] } as any,
        { shot_id: 'shot_024', shot_type: 'CU', characters: ['MIRIAM'], visual_details: 'Close up of Miriam' } as any,
        new Map([['MIRIAM', Buffer.from('miriam-sheet')]]),
        {
          idPassImage: idBuf,
          stylePasses: 2,
          continuityReference: wideRoomLocRef,
          characterLightingReference: miriamLightingSwatch,
        } as any,
      );

      expect(provider.editMannequin).toHaveBeenCalledTimes(2);
      const charPrompt = provider.editMannequin.mock.calls[0][2] as string;
      expect(charPrompt).toContain('charcoal-black short-sleeve restaurant button-up');
      expect(charPrompt).not.toMatch(/\b(apron|jeans|clogs|Empty hands:|Extend legs\/garment)\b/i);
      expect(charPrompt).toContain('TIGHT CLOSE-UP LOCK');

      const [, realismRefs, realismPrompt] = provider.editMannequin.mock.calls[1] as [Buffer, Buffer[], string];
      expect(realismRefs).not.toContain(wideRoomLocRef);
      expect(realismRefs).toContain(miriamLightingSwatch);
      expect(realismPrompt).not.toContain('Master Location Reference');
      expect(realismPrompt).not.toContain('room lighting Kelvin and material palette');
      expect(realismPrompt).toContain('Do NOT zoom out, widen the camera framing');
      expect(realismPrompt).toContain('tight CU crop');
      expect(realismPrompt).toContain('shallow depth-of-field blur');
    });

    it('strips clogs and locks bottom-edge crop without shrinking on bottom-cropped MS shots for qwen-image-2.1 (shot_004 regression)', async () => {
      const W = 400;
      const H = 225;
      const beautyCanvas = createCanvas(W, H);
      const bctx = beautyCanvas.getContext('2d');
      bctx.fillStyle = 'rgb(24, 14, 10)';
      bctx.fillRect(0, 0, W, H);
      bctx.fillStyle = 'rgb(210, 40, 35)';
      bctx.fillRect(Math.round(0.37 * W), Math.round(0.17 * H), Math.round(0.25 * W), Math.round(0.83 * H));
      const beautyBuf = beautyCanvas.toBuffer('image/png');

      const idCanvas = createCanvas(W, H);
      const ictx = idCanvas.getContext('2d');
      ictx.fillStyle = 'rgb(0, 0, 0)';
      ictx.fillRect(0, 0, W, H);
      ictx.fillStyle = 'rgb(255, 0, 0)';
      ictx.fillRect(Math.round(0.37 * W), Math.round(0.17 * H), Math.round(0.25 * W), Math.round(0.83 * H));
      const idBuf = idCanvas.toBuffer('image/png');

      const editedCanvas = createCanvas(W, H);
      const ectx = editedCanvas.getContext('2d');
      ectx.fillStyle = 'rgb(24, 14, 10)';
      ectx.fillRect(0, 0, W, H);
      ectx.fillStyle = 'rgb(165, 130, 105)';
      ectx.fillRect(Math.round(0.37 * W), Math.round(0.17 * H), Math.round(0.25 * W), Math.round(0.83 * H));
      const editedBuf = editedCanvas.toBuffer('image/png');

      const provider: any = { editMannequin: vi.fn().mockResolvedValue(editedBuf) };
      const mannequinEditor = new MannequinEditor(provider, undefined, 'qwen-image-2.1');

      await mannequinEditor.editShot(
        beautyBuf,
        {
          camera: { name: 'CAM_MS_MIRIAM', focal_length_mm: 50 },
          characters_in_frame: [
            {
              character_id: 'MIRIAM',
              mannequin_color: 'red',
              posture: 'standing',
              screen_side: 'center',
              facing_direction: 'three-quarter front-right',
              box_2d: [0.37, 0.17, 0.62, 1.0],
              z_local: -1.8,
            },
          ],
          props_in_frame: [],
        } as any,
        {
          scene_bible: {
            cast: [
              {
                id: 'MIRIAM',
                wardrobe:
                  'a crisp charcoal-black short-sleeve restaurant button-up, worn olive-canvas half-apron with deep front pockets, dark straight jeans, and practical black slip-resistant clogs',
              },
            ],
          },
          standing_set_id: 'korean_bbq_booth',
        } as any,
        { characters: [{ id: 'MIRIAM', dna_prompt: 'Miriam' }] } as any,
        { shot_id: 'shot_004', shot_type: 'MS', characters: ['MIRIAM'], visual_details: 'Medium shot of Miriam' } as any,
        new Map([['MIRIAM', Buffer.from('miriam-sheet')]]),
        { idPassImage: idBuf, stylePasses: 2 } as any,
      );

      expect(provider.editMannequin).toHaveBeenCalledTimes(2);
      const charPrompt = provider.editMannequin.mock.calls[0][2] as string;
      expect(charPrompt).toContain('charcoal-black short-sleeve restaurant button-up');
      expect(charPrompt).toContain('worn olive-canvas half-apron with deep front pockets');
      expect(charPrompt).toContain('dark straight jeans');
      expect(charPrompt).not.toMatch(/\b(clogs|feet|shoes)\b/i);
      expect(charPrompt).toContain('BOTTOM-EDGE CROP LOCK');
    });

    it('keeps minimum subframe crop context >= 0.44, skips MEDIUM CLOSE-UP LOCK on distant OTS figures, and protects foreground depth occluders & background seams', async () => {
      const mannequinEditor = new MannequinEditor(provider, undefined, 'qwen-image-2.1');

      // 1. Minimum crop span keeps architectural scale context around small distant background characters
      const tinyBox: [number, number, number, number] = [0.60, 0.40, 0.645, 0.633];
      const expandedCrop = mannequinEditor.computeCharacterSubframeCrop(tinyBox, false, 0.44);
      expect(expandedCrop).not.toBeNull();
      expect(expandedCrop![2] - expandedCrop![0]).toBeGreaterThanOrEqual(0.439);
      expect(expandedCrop![3] - expandedCrop![1]).toBeGreaterThanOrEqual(0.439);

      // 2. Distant OTS character (not bottom-cropped) must NOT get MEDIUM CLOSE-UP LOCK; occluded fragment gets occlusion lock
      const distantOtsPrompt = (mannequinEditor as any).buildConciseQwenCharacterPrompt({
        isLimbInsert: false,
        color: 'red',
        resolvedId: 'TARIQ',
        posture: 'standing',
        facingDesc: 'three-quarter front-left',
        wardrobeForPrompt: 'charcoal suit',
        isBackTurned: false,
        selfIsSeated: false,
        heldPropSpecs: [],
        charCondition: '',
        conditionOccludedByAngle: false,
        hasHeadphonesOnHead: false,
        isBottomCropped: false,
        isLowerBodyOccluded: true,
        shotType: 'OTS',
        hasPropBuffer: false,
        boxCoords: [0.42, 0.35, 0.54, 0.88],
        fullBoxCoords: [0.61, 0.36, 0.66, 0.65],
        visibleBoxCoords: [0.42, 0.35, 0.54, 0.56],
        visibleFraction: 0.34,
        isHeadOccluded: false,
        isSubframeCropped: true,
      }) as string;
      expect(distantOtsPrompt).not.toContain('MEDIUM CLOSE-UP LOCK');
      expect(distantOtsPrompt).toContain('FOREGROUND OCCLUSION LOCK');
      expect(distantOtsPrompt).toContain('close-up portrait');
      expect(distantOtsPrompt).toContain('NEVER leave TARIQ headless');
      expect(distantOtsPrompt.split(/\s+/).length).toBeLessThan(350);

      // Heavy head+torso occlusion lock when only feet/legs peek out under furniture
      const headOccludedPrompt = (mannequinEditor as any).buildConciseQwenCharacterPrompt({
        isLimbInsert: false,
        color: 'green',
        resolvedId: 'NADIA',
        posture: 'sitting',
        facingDesc: 'facing left',
        wardrobeForPrompt: 'ivory blazer',
        isBackTurned: false,
        selfIsSeated: true,
        heldPropSpecs: [],
        charCondition: '',
        conditionOccludedByAngle: false,
        hasHeadphonesOnHead: false,
        isBottomCropped: false,
        isLowerBodyOccluded: false,
        shotType: 'OTS',
        hasPropBuffer: false,
        boxCoords: [0.35, 0.1, 0.65, 0.9],
        fullBoxCoords: [0.72, 0.51, 0.86, 0.87],
        visibleBoxCoords: [0.35, 0.72, 0.52, 0.88],
        visibleFraction: 0.1,
        isHeadOccluded: true,
        isSubframeCropped: true,
      }) as string;
      expect(headOccludedPrompt).toContain('HEAVY FOREGROUND OCCLUSION LOCK');

      // 3. Synthetic depth + beauty + ID-pass test for foreground occluder preservation & zero crop seam
      const W = 240;
      const H = 160;
      const charBox: [number, number, number, number] = [0.42, 0.25, 0.58, 0.75];
      const cropBox: [number, number, number, number] = [0.25, 0.12, 0.75, 0.88];

      // Beauty image: neutral wall, red upper torso y=0.25..0.50, brown podium covering lower torso y=0.50..0.75
      const bCanvas = createCanvas(W, H);
      const bCtx = bCanvas.getContext('2d');
      bCtx.fillStyle = 'rgb(180, 170, 155)';
      bCtx.fillRect(0, 0, W, H);
      bCtx.fillStyle = 'rgb(245, 145, 135)'; // bright red mannequin top
      bCtx.fillRect(Math.round(charBox[0] * W), Math.round(charBox[1] * H), Math.round(0.16 * W), Math.round(0.25 * H));
      bCtx.fillStyle = 'rgb(115, 62, 32)'; // brown foreground podium occluding lower half
      bCtx.fillRect(Math.round(0.35 * W), Math.round(0.5 * H), Math.round(0.3 * W), Math.round(0.32 * H));
      const beautyBuf = bCanvas.toBuffer('image/png');

      // X-ray ID pass has full red box y=0.25..0.75
      const idCanvas = createCanvas(W, H);
      const idCtx = idCanvas.getContext('2d');
      idCtx.clearRect(0, 0, W, H);
      idCtx.fillStyle = 'rgb(255, 0, 0)';
      idCtx.fillRect(Math.round(charBox[0] * W), Math.round(charBox[1] * H), Math.round(0.16 * W), Math.round(0.5 * H));
      const idBuf = idCanvas.toBuffer('image/png');

      // Depth pass: background & mannequin at depth 140, closer foreground podium at depth 165
      const depCanvas = createCanvas(W, H);
      const depCtx = depCanvas.getContext('2d');
      depCtx.fillStyle = 'rgb(140, 140, 140)';
      depCtx.fillRect(0, 0, W, H);
      depCtx.fillStyle = 'rgb(165, 165, 165)';
      depCtx.fillRect(Math.round(0.35 * W), Math.round(0.5 * H), Math.round(0.3 * W), Math.round(0.32 * H));
      const depBuf = depCanvas.toBuffer('image/png');

      // Malicious model crop: paints bright cyan suit OVER both the podium AND far wall border
      const cropCanvas = createCanvas(120, 122);
      const cCtx = cropCanvas.getContext('2d');
      cCtx.fillStyle = 'rgb(20, 220, 220)';
      cCtx.fillRect(0, 0, 120, 122);
      const cropBuf = cropCanvas.toBuffer('image/png');

      const composited = await mannequinEditor.compositeSubframeCharacterEdit(
        beautyBuf,
        cropBuf,
        cropBox,
        charBox,
        idBuf,
        'red',
        [],
        { beautyImageBuffer: beautyBuf, depthBuffer: depBuf }
      );
      const outImg = await loadImage(composited);
      const oCanvas = createCanvas(W, H);
      const oCtx = oCanvas.getContext('2d');
      oCtx.drawImage(outImg, 0, 0);
      const data = oCtx.getImageData(0, 0, W, H).data;

      // Visible upper torso (x=0.50, y=0.35) MUST be replaced with cyan crop edit
      const visIdx = (Math.round(0.35 * H) * W + Math.round(0.5 * W)) * 4;
      expect(data[visIdx]).toBeLessThan(60);
      expect(data[visIdx + 2]).toBeGreaterThan(180);

      // Extended facial/hair protrusion ~7px right of bald silhouette over background wall MUST stay replaced (not guillotined!)
      const noseIdx = (Math.round(0.32 * H) * W + (Math.round(charBox[2] * W) + 6)) * 4;
      expect(data[noseIdx]).toBeLessThan(65);
      expect(data[noseIdx + 2]).toBeGreaterThan(180);

      // Foreground podium (x=0.50, y=0.62) MUST stay original brown (R~115, B~32)
      const podIdx = (Math.round(0.62 * H) * W + Math.round(0.5 * W)) * 4;
      expect(data[podIdx]).toBeGreaterThan(95);
      expect(data[podIdx + 2]).toBeLessThan(55);

      // Distant crop wall edge (x=0.28, y=0.20 — inside cropBox but outside silhouette halo) MUST stay neutral wall (R~180, B~155)
      const seamIdx = (Math.round(0.2 * H) * W + Math.round(0.28 * W)) * 4;
      expect(data[seamIdx]).toBeGreaterThan(165);
      expect(data[seamIdx + 2]).toBeLessThan(170);

      // 4. AgX color tolerance check: deep shaded AgX red (200,53,28) and specular green (192,233,191) accepted; wood (122,65,33) rejected
      expect((MannequinEditor as any).matchesMannequinBeautyColor(200, 53, 28, 'red')).toBe(true);
      expect((MannequinEditor as any).matchesMannequinBeautyColor(192, 233, 191, 'green')).toBe(true);
      expect((MannequinEditor as any).matchesMannequinBeautyColor(122, 65, 33, 'red')).toBe(false);

      // 5. Holdout-clipped ID pass (id_pass only covers y=0.25..0.48 while charBox spans y=0.25..0.75)
      const holdoutIdCanvas = createCanvas(W, H);
      const hCtx = holdoutIdCanvas.getContext('2d');
      hCtx.clearRect(0, 0, W, H);
      hCtx.fillStyle = 'rgb(255, 0, 0)';
      hCtx.fillRect(Math.round(charBox[0] * W), Math.round(charBox[1] * H), Math.round(0.16 * W), Math.round(0.23 * H));
      const holdoutIdBuf = holdoutIdCanvas.toBuffer('image/png');
      const holdoutVis = await mannequinEditor.analyzeVisibleMannequinMask(
        beautyBuf,
        holdoutIdBuf,
        depBuf,
        charBox,
        'red'
      );
      expect(holdoutVis.visibleFraction).toBeLessThan(0.55);
      expect(holdoutVis.isHeadOccluded).toBe(false);
    });
  });

  describe('Flow Academy Lookdev & Reference Controls', () => {
    it('adds anti-composition-leakage phrasing, stylePackReferences, and verbatim cinematographyLock in refineRealism and alignContinuityWorld', async () => {
      const capturedCalls: Array<{ refs: Buffer[]; prompt: string }> = [];
      const mockProvider = {
        generateImage: vi.fn(),
        editMannequin: vi.fn(async (input: Buffer, refs: Buffer[], prompt: string) => {
          capturedCalls.push({ refs, prompt });
          return input;
        }),
      };
      const editor = new MannequinEditor(mockProvider as any, undefined, 'nano-banana-3');
      const makeSolid = (r: number, g: number, b: number) => {
        const c = createCanvas(32, 32);
        const cx = c.getContext('2d');
        cx.fillStyle = `rgb(${r},${g},${b})`;
        cx.fillRect(0, 0, 32, 32);
        return c.toBuffer('image/png');
      };
      const canvasBuf = makeSolid(120, 120, 120);
      const locRefBuf = makeSolid(80, 90, 100);
      const styleRefBuf = makeSolid(200, 150, 100);
      const lock = '35mm Kodak Vision3 500T, natural halation, fine organic grain.';
      const scene: any = { scene_id: 'sc_1', standing_set_id: 'dining_room', shots: [] };
      const shot: any = { shot_id: 'shot_001', shot_type: 'MCU', visual_details: 'Test shot.' };

      await editor.refineRealism(
        canvasBuf,
        {
          aspectRatio: '16:9',
          imageSize: '2K',
          locationStyleReference: locRefBuf,
          stylePackReferences: [styleRefBuf],
          cinematographyLock: lock,
          qaEnabled: false,
        } as any,
        1,
        undefined,
        undefined,
        scene,
        shot,
      );

      expect(capturedCalls[0].refs).toHaveLength(2);
      expect(capturedCalls[0].prompt).toMatch(/Use ONLY Image 2's place, materials, color palette, and light; completely ignore/i);
      expect(capturedCalls[0].prompt).toContain('CURATED STYLE PACK REFERENCES');
      expect(capturedCalls[0].prompt).toContain(lock);

      await editor.alignContinuityWorld(
        locRefBuf,
        canvasBuf,
        [],
        scene,
        2,
        {
          aspectRatio: '16:9',
          imageSize: '2K',
          cinematographyLock: lock,
          qaEnabled: false,
        } as any,
        shot,
      );

      expect(capturedCalls[1].prompt).toMatch(/Use ONLY Image 2's place, materials, color palette, and light; completely ignore/i);
      expect(capturedCalls[1].prompt).toContain(lock);
    });

    it('detects profile/OTS angles for companion side_profile.png attachment', () => {
      const editor = new MannequinEditor({} as any, undefined, 'nano-banana-3');
      expect((editor as any).isProfileOrOtsAngle({ facing_direction: 'side profile left' }, { shot_type: 'MS' })).toBe(true);
      expect((editor as any).isProfileOrOtsAngle({ yaw_deg: 90 }, { shot_type: 'MCU' })).toBe(true);
      expect((editor as any).isProfileOrOtsAngle({ yaw_deg: -15, facing_direction: 'three-quarter front' }, { shot_type: 'MCU' })).toBe(false);
    });
  });
});
