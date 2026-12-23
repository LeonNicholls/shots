import { describe, it, expect, vi, beforeEach } from 'vitest';
import { VideoModel, supportsThreeFrameVideo } from '../src/types/video-model';
import { OmniFlashProvider } from '../src/pipelines/blender3d/providers/omni-flash-provider';
import { buildDirectorVideoPrompt, DirectorOrchestrator } from '../src/pipeline/director-orchestrator';
import { sanitizeOptimizedVideoPrompt } from '../src/pipeline/prompt-optimizer';
import { RenderManifestShotSchema } from '../src/schemas/render-manifest';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

describe('3-Frame Video Generation Support (LTX 2.5 & Gemini Omni)', () => {
  describe('supportsThreeFrameVideo', () => {
    it('returns true for LTX 2.5 and Gemini Omni models', () => {
      expect(supportsThreeFrameVideo()).toBe(true);
      expect(supportsThreeFrameVideo(VideoModel.LTX_2_5)).toBe(true);
      expect(supportsThreeFrameVideo('ltx-2.5')).toBe(true);
      expect(supportsThreeFrameVideo(VideoModel.GEMINI_OMNI_1_2_FLASH)).toBe(true);
      expect(supportsThreeFrameVideo('gemini-omni-1.2-flash')).toBe(true);
      expect(supportsThreeFrameVideo(VideoModel.GEMINI_OMNI_1_1_FLASH)).toBe(true);
      expect(supportsThreeFrameVideo('gemini-omni-1.2-flash')).toBe(true);
      expect(supportsThreeFrameVideo(VideoModel.GEMINI_OMNI_FLASH)).toBe(true);
      expect(supportsThreeFrameVideo('gemini-omni-flash-preview')).toBe(true);
    });

    it('returns false for 2-frame only models', () => {
      expect(supportsThreeFrameVideo(VideoModel.LTX_2_3)).toBe(false);
      expect(supportsThreeFrameVideo(VideoModel.MINIMAX_H3)).toBe(false);
      expect(supportsThreeFrameVideo(VideoModel.VEO_3_1)).toBe(false);
      expect(supportsThreeFrameVideo(VideoModel.VEO_3_1_FAST)).toBe(false);
      expect(supportsThreeFrameVideo(VideoModel.VEO_3_1_LITE)).toBe(false);
      expect(supportsThreeFrameVideo(VideoModel.SEEDANCE_2_0)).toBe(false);
    });
  });

  describe('RenderManifestShotSchema midpoint fields', () => {
    it('validates midpoint render and styled paths', () => {
      const parsed = RenderManifestShotSchema.parse({
        shot_id: 'shot_001',
        marker_name: 'shot_001',
        marker_frame: 1,
        mid_frame: 6,
        end_frame: 10,
        camera_name: 'CAM_MS_HERO',
        beauty_path: 'shots/shot_001/beauty.png',
        depth_path: 'shots/shot_001/depth.png',
        metadata_path: 'shots/shot_001/metadata.json',
        beauty_mid_path: 'shots/shot_001/beauty_mid.png',
        depth_mid_path: 'shots/shot_001/depth_mid.png',
        metadata_mid_path: 'shots/shot_001/metadata_mid.json',
        id_pass_mid_path: 'shots/shot_001/id_pass_mid.png',
        styled_mid_path: 'shots/shot_001/styled_mid.png',
        beauty_end_path: 'shots/shot_001/beauty_end.png',
        depth_end_path: 'shots/shot_001/depth_end.png',
        metadata_end_path: 'shots/shot_001/metadata_end.json',
      });
      expect(parsed.mid_frame).toBe(6);
      expect(parsed.beauty_mid_path).toBe('shots/shot_001/beauty_mid.png');
      expect(parsed.styled_mid_path).toBe('shots/shot_001/styled_mid.png');
    });
  });

  describe('buildDirectorVideoPrompt & sanitizeOptimizedVideoPrompt (3 frames)', () => {
    const mockShot: any = {
      shot_id: 'shot_001',
      shot_type: 'MS',
      subject: 'MILLER',
      camera_movement: 'pan_left',
      target_duration_seconds: 5,
      visual_details: 'Miller walks across the dining room.',
    };
    const mockScene: any = {
      scene_id: 'scene_01',
      location_id: 'DINING_ROOM',
      synopsis: 'Miller walks across the room.',
      shots: [mockShot],
    };
    const mockSequence: any = {
      movie_id: 'test-movie',
      characters: [{ id: 'MILLER', name: 'Miller', dna_prompt: 'tall man in dark suit' }],
      locations: [{ id: 'DINING_ROOM', location_prompt: 'formal dining room' }],
      scenes: [mockScene],
    };

    it('includes 3-frame alignment header and midpoint timing for LTX 2.5 and Gemini Omni', () => {
      const ltxPrompt = buildDirectorVideoPrompt(mockShot, mockScene, mockSequence, {
        videoModel: VideoModel.LTX_2_5,
        hasMidFrame: true,
        hasEndFrame: true,
      });
      expect(ltxPrompt).toContain(
        'Use the provided start image as the first frame, the middle image as the midpoint keyframe, and the provided end image as the final frame anchor.'
      );
      expect(ltxPrompt).toContain('passing smoothly through the midpoint keyframe position at 2.5s');

      const omniPrompt = buildDirectorVideoPrompt(mockShot, mockScene, mockSequence, {
        videoModel: VideoModel.GEMINI_OMNI_1_1_FLASH,
        hasMidFrame: true,
        hasEndFrame: true,
      });
      expect(omniPrompt).toContain(
        'Use the provided start image as the first frame, the middle image as the midpoint keyframe, and the provided end image as the final frame anchor.'
      );
    });

    it('falls back to 2-frame instruction when hasMidFrame is false', () => {
      const ltx2FramePrompt = buildDirectorVideoPrompt(mockShot, mockScene, mockSequence, {
        videoModel: VideoModel.LTX_2_5,
        hasMidFrame: false,
        hasEndFrame: true,
      });
      expect(ltx2FramePrompt).toContain(
        'Use the provided start image as the first frame and the provided end image as the final frame anchor.'
      );
      expect(ltx2FramePrompt).not.toContain('midpoint keyframe');
    });

    it('preserves/restores 3-frame header in sanitizeOptimizedVideoPrompt when hasMidFrame and hasEndFrame are true', () => {
      const rawOptimized = 'SCENE CONTEXT\nEXACT 1 CHARACTER — NO DUPLICATES: MILLER.';
      const sanitized = sanitizeOptimizedVideoPrompt(rawOptimized, {
        hasStartFrame: true,
        hasMidFrame: true,
        hasEndFrame: true,
      });
      expect(sanitized.startsWith(
        'Use the provided start image as the first frame, the middle image as the midpoint keyframe, and the provided end image as the final frame anchor.'
      )).toBe(true);
    });

    it('emits continuous 0.0s walking timing without Initial hold and includes Midpoint/Final Frame spatial blocking on beat-walk shots', () => {
      const walkShot: any = {
        ...mockShot,
        beat: 'beat_3',
        camera_movement: 'static',
      };
      const walkScene: any = {
        ...mockScene,
        shots: [walkShot],
        beats: [
          {
            id: 'beat_3',
            actors: [
              {
                actor: 'MILLER',
                posture: 'standing',
                start_zone: 'east_wall_sideboard_zone',
                zone: 'dining_room_west_entry_zone',
                movement_style: 'steady, deliberate pace',
              },
            ],
          },
        ],
      };
      const walkPrompt = buildDirectorVideoPrompt(walkShot, walkScene, mockSequence, {
        videoModel: VideoModel.LTX_2_5,
        hasMidFrame: true,
        hasEndFrame: true,
        charactersInFrame: [
          { character_id: 'MILLER', posture: 'standing', screen_side: 'right', facing_direction: 'facing left (side profile)' },
        ],
        midCharactersInFrame: [
          { character_id: 'MILLER', posture: 'standing', screen_side: 'center', facing_direction: 'facing left (side profile)' },
        ],
        endCharactersInFrame: [
          { character_id: 'MILLER', posture: 'standing', screen_side: 'left', facing_direction: 'facing right (3/4 profile)' },
        ],
      });

      expect(walkPrompt).not.toContain('0.0–1.0s — Initial hold');
      expect(walkPrompt).toContain('0.0–5.00s — Continuous walk and smooth frontal turn (NO initial static hold, NO back-to-camera spin)');
      expect(walkPrompt).toContain('Midpoint Keyframe (2.5s): walking in active stride on screen center');
      expect(walkPrompt).toContain('Final Frame (5.00s): arriving on screen left');
    });

    it('strips Initial hold and 0 km/h stop phrases and preserves destination screen_side in sanitizeOptimizedVideoPrompt on walk shots', () => {
      const llmOutput = [
        'ACTION AND TIMING',
        '0.0–1.0s — Initial hold: MILLER holds his opening position.',
        '1.0–5.0s — MILLER walks from the right side of the frame through the center to the left side of the frame, coming to a natural stop at 0 km/h.',
      ].join('\n');

      const sanitized = sanitizeOptimizedVideoPrompt(llmOutput, {
        hasStartFrame: true,
        hasMidFrame: true,
        hasEndFrame: true,
        charactersInFrame: [{ character_id: 'MILLER', posture: 'standing', screen_side: 'right' }],
        midCharactersInFrame: [{ character_id: 'MILLER', posture: 'standing', screen_side: 'center' }],
        endCharactersInFrame: [{ character_id: 'MILLER', posture: 'standing', screen_side: 'left' }],
        characterPostures: {
          MILLER: 'walking continuously across the room from right to left',
        },
      });

      expect(sanitized).not.toContain('Initial hold');
      expect(sanitized).not.toContain('coming to a natural stop at 0 km/h');
      expect(sanitized).toContain('left side of the frame');
      expect(sanitized).not.toContain('MILLER: standing (maintains this stance)');
    });

    it('prevents ghost character duplication by stripping duplicate @char references and stationary seated screen-shift claims', () => {
      const llmGhostPrompt = [
        'ACTIVE REFERENCES',
        '@miller: MILLER — Late 50s male detective in beige trench coat.',
        '@julian: JULIAN — Patrician collector in charcoal tweed blazer.',
        '— MILLER (standing, walking from screen right through center to screen left): Late 50s male detective.',
        '— JULIAN (seated, screen left moving to screen right): Patrician collector in charcoal tweed blazer.',
        '',
        'FIRST FRAME AND SPATIAL BLOCKING',
        'MIDPOINT KEYFRAME (~50% DURATION / 2.25s): MILLER is positioned at screen center; JULIAN is positioned at screen center (sitting, facing right, 3.0m from camera).',
        'FINAL FRAME ANCHOR (100% DURATION / 4.50s): MILLER arrives at screen left; JULIAN is positioned at screen right (sitting, facing forward, 3.0m from camera).',
      ].join('\n');

      const sanitized = sanitizeOptimizedVideoPrompt(llmGhostPrompt, {
        hasStartFrame: true,
        hasMidFrame: true,
        hasEndFrame: true,
        charactersInFrame: [
          { character_id: 'MILLER', posture: 'standing', screen_side: 'right' },
          { character_id: 'JULIAN', posture: 'sitting', screen_side: 'left' },
        ],
        characterPostures: {
          MILLER: 'walking continuously across the room from east_wall_sideboard_zone to dining_room_west_entry_zone',
          JULIAN: 'sitting',
        },
      });

      expect(sanitized).not.toContain('@miller:');
      expect(sanitized).not.toContain('@julian:');
      expect(sanitized).not.toContain('screen left moving to screen right');
      expect(sanitized).toContain('— JULIAN (seated, stationary in seat)');
      expect(sanitized).toContain('JULIAN remains seated stationary in their seat');
    });
  });

  describe('OmniFlashProvider 3-frame and 2-frame payload construction', () => {
    beforeEach(() => {
      vi.restoreAllMocks();
    });

    it('attaches 3 images (@Image1, @Image2, @Image3) when middleFrame and lastFrame are provided', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
        ok: true,
        json: async () => ({
          outputs: [{ content: [{ type: 'video', data: Buffer.from('fake-mp4').toString('base64') }] }],
        }),
      } as any);

      const provider = new OmniFlashProvider('test-key', 'gemini-omni-1.2-flash');
      const startBuf = Buffer.from('start-png');
      const midBuf = Buffer.from('mid-png');
      const endBuf = Buffer.from('end-png');

      await provider.generateVideo(startBuf, 'Test 3-frame prompt', {
        middleFrame: midBuf,
        lastFrame: endBuf,
      });

      expect(fetchSpy).toHaveBeenCalledTimes(1);
      const body = JSON.parse(fetchSpy.mock.calls[0][1]?.body as string);
      expect(body.model).toBe('gemini-omni-1.2-flash');
      expect(body.input).toHaveLength(4);
      expect(body.input[0]).toEqual({ type: 'image', data: startBuf.toString('base64'), mime_type: 'image/png' });
      expect(body.input[1]).toEqual({ type: 'image', data: midBuf.toString('base64'), mime_type: 'image/png' });
      expect(body.input[2]).toEqual({ type: 'image', data: endBuf.toString('base64'), mime_type: 'image/png' });
      expect(body.input[3].text).toContain('[# Sources <FIRST_FRAME>@Image1] [# References <IMAGE_REF_0>@Image2 <IMAGE_REF_1>@Image3]');
    });

    it('attaches 2 images (@Image1, @Image2) when only lastFrame is provided', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
        ok: true,
        json: async () => ({
          outputs: [{ content: [{ type: 'video', data: Buffer.from('fake-mp4').toString('base64') }] }],
        }),
      } as any);

      const provider = new OmniFlashProvider('test-key', 'gemini-omni-1.2-flash');
      const startBuf = Buffer.from('start-png');
      const endBuf = Buffer.from('end-png');

      await provider.generateVideo(startBuf, 'Test 2-frame prompt', {
        lastFrame: endBuf,
      });

      const body = JSON.parse(fetchSpy.mock.calls[0][1]?.body as string);
      expect(body.input).toHaveLength(3);
      expect(body.input[2].text).toContain('[# Sources <FIRST_FRAME>@Image1] [# References <IMAGE_REF_0>@Image2]');
    });
  });

  describe('DirectorOrchestrator.generateRenderPreviewHtml', () => {
    it('writes a standalone render_preview.html with relative paths for start, mid, and end frames', async () => {
      const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-preview-test-'));
      try {
        const orchestrator = new DirectorOrchestrator(undefined, undefined, undefined, undefined, {
          outputDir: tmpDir,
          movieId: 'preview-movie',
        });

        const sequence: any = {
          movie_id: 'preview-movie',
          characters: [],
          locations: [],
          scenes: [
            {
              scene_id: 'scene_01',
              location_id: 'DINING_ROOM',
              shots: [
                {
                  shot_id: 'shot_001',
                  shot_type: 'MS',
                  subject: 'MILLER',
                  camera_movement: 'pan_left',
                  target_duration_seconds: 5,
                  visual_details: 'Miller walks across the room.',
                },
              ],
            },
          ],
        };

        const manifest: any = {
          movie_id: 'preview-movie',
          scene_id: 'scene_01',
          blend_file: 'test.blend',
          render_engine: 'CYCLES',
          resolution: [1920, 1080],
          location_ref_path: 'location_ref.png',
          shots: [
            {
              shot_id: 'shot_001',
              marker_name: 'shot_001',
              marker_frame: 1,
              mid_frame: 6,
              end_frame: 10,
              camera_name: 'CAM_MS_MILLER',
              beauty_path: 'shots/shot_001/beauty.png',
              depth_path: 'shots/shot_001/depth.png',
              metadata_path: 'shots/shot_001/metadata.json',
              beauty_mid_path: 'shots/shot_001/beauty_mid.png',
              depth_mid_path: 'shots/shot_001/depth_mid.png',
              metadata_mid_path: 'shots/shot_001/metadata_mid.json',
              beauty_end_path: 'shots/shot_001/beauty_end.png',
              depth_end_path: 'shots/shot_001/depth_end.png',
              metadata_end_path: 'shots/shot_001/metadata_end.json',
            },
          ],
        };

        const htmlPath = await orchestrator.generateRenderPreviewHtml(sequence, manifest, tmpDir);
        const htmlContent = await fs.readFile(htmlPath, 'utf-8');
        expect(htmlContent).toContain('shots/shot_001/beauty.png');
        expect(htmlContent).toContain('shots/shot_001/beauty_mid.png');
        expect(htmlContent).toContain('shots/shot_001/beauty_end.png');
        expect(htmlContent).toContain('Start Frame (Frame 1)');
        expect(htmlContent).toContain('Midpoint Frame (Frame 6)');
        expect(htmlContent).toContain('End Frame (Frame 10)');
      } finally {
        await fs.rm(tmpDir, { recursive: true, force: true });
      }
    });
  });
});
