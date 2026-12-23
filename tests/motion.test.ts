import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Motion } from '../src/pipelines/blender3d/motion';

vi.mock('../../src/pipelines/blender3d/providers/veo-provider');

describe('Motion', () => {
  const apiKey = 'test_key';
  let motion: Motion;

  beforeEach(() => {
    vi.clearAllMocks();
    motion = new Motion(apiKey);
  });

  const mockShot = {
    shot_id: 'shot_1',
    visual_details: 'Detail',
    camera: {
      camera_movement: 'Dolly In'
    },
    target_duration_seconds: 5,
    dialogue: {
      speaker_id: 'char_1',
      text: 'Hello'
    }
  };

  it('should call generateVideo with correct motion prompt', async () => {
    const generateVideoSpy = vi.spyOn((motion as any).veoProvider, 'generateVideo')
      .mockResolvedValue('path/to/video.mp4');

    await motion.generateMotion(Buffer.from('styled_image'), mockShot as any, {} as any, {} as any);

    expect(generateVideoSpy).toHaveBeenCalled();
    const [buffer, prompt, options] = generateVideoSpy.mock.calls[0];
    expect(prompt).toContain('Dolly In');
    expect(prompt).toContain('char_1 says: "Hello"');
    expect(options.frames).toBe(120); // 5s * 24fps
  });

  it('should optimize motion prompt when promptOptimizer is provided', async () => {
    const mockOptimizer = {
      optimizeVideoPrompt: vi.fn().mockResolvedValue('Optimized Veo Motion Prompt'),
    };

    const motionWithOptimizer = new Motion(apiKey, mockOptimizer as any);
    const generateVideoSpy = vi.spyOn((motionWithOptimizer as any).veoProvider, 'generateVideo')
      .mockResolvedValue('path/to/video.mp4');

    await motionWithOptimizer.generateMotion(Buffer.from('styled_image'), mockShot as any, {} as any, {} as any);

    expect(mockOptimizer.optimizeVideoPrompt).toHaveBeenCalled();
    expect(generateVideoSpy).toHaveBeenCalledWith(expect.anything(), 'Optimized Veo Motion Prompt', expect.anything());
  });
});
