import { describe, it, expect, vi, beforeEach } from 'vitest';
import { VeoProvider } from '../src/pipelines/blender3d/providers/veo-provider';

vi.mock('@google/genai', () => {
  return {
    GoogleGenAI: class MockGoogleGenAI {
      models = {
        generateVideos: vi.fn().mockResolvedValue({
          done: true,
          response: {
            generatedVideos: [{ video: 'test_video_file' }]
          }
        })
      };
      operations = {
        getVideosOperation: vi.fn()
      };
      files = {
        download: vi.fn().mockResolvedValue(true)
      };
    }
  };
});

describe('VeoProvider', () => {
  const apiKey = 'test_key';
  const modelId = 'veo-3.1-generate-preview';
  let provider: VeoProvider;

  beforeEach(() => {
    vi.clearAllMocks();
    provider = new VeoProvider(apiKey, modelId);
  });

  describe('simplifyPrompt', () => {
    it('should strip [AUDIO] block completely', () => {
      const prompt = `[INSTRUCTIONS]
Create a video.

[AUDIO]
SARAH says: "Was." Dialogue and natural ambient sounds.

STRICT REQUIREMENT: NO TEXT.`;

      const simplified = (provider as any).simplifyPrompt(prompt);
      expect(simplified).not.toContain('[AUDIO]');
      expect(simplified).not.toContain('SARAH says:');
      expect(simplified).toContain('Create a video.');
      expect(simplified).toContain('STRICT REQUIREMENT: NO TEXT.');
    });

    it('should strip emotional keywords and quotes', () => {
      const prompt = `A tense and desperate confront between characters. Sarah says "No!" and looks angry.`;
      const simplified = (provider as any).simplifyPrompt(prompt);
      expect(simplified).not.toContain('tense');
      expect(simplified).not.toContain('desperate');
      expect(simplified).not.toContain('confront');
      expect(simplified).not.toContain('"No!"');
      expect(simplified).not.toContain('angry');
      expect(simplified).toBe('A and between characters. Sarah says and looks .');
    });
  });

  describe('attemptGeneration options', () => {
    it('should not pass generateAudio parameter by default', async () => {
      const generateVideosMock = vi.fn().mockResolvedValue({
        done: true,
        response: {
          generatedVideos: [{ video: 'test_video_file' }]
        }
      });
      
      const mockAI = {
        models: {
          generateVideos: generateVideosMock
        },
        files: {
          download: vi.fn().mockResolvedValue(true)
        }
      };
      
      (provider as any).ai = mockAI;
      
      await (provider as any).attemptGeneration('prompt', Buffer.from('image'), { outputDir: '/tmp' });
      
      expect(generateVideosMock).toHaveBeenCalled();
      const configArg = generateVideosMock.mock.calls[0][0].config;
      expect(configArg.generateAudio).toBeUndefined();
    });

    it('should not pass generateAudio parameter when disableAudio is true', async () => {
      const generateVideosMock = vi.fn().mockResolvedValue({
        done: true,
        response: {
          generatedVideos: [{ video: 'test_video_file' }]
        }
      });
      
      const mockAI = {
        models: {
          generateVideos: generateVideosMock
        },
        files: {
          download: vi.fn().mockResolvedValue(true)
        }
      };
      
      (provider as any).ai = mockAI;
      
      await (provider as any).attemptGeneration('prompt', Buffer.from('image'), { disableAudio: true, outputDir: '/tmp' });
      
      expect(generateVideosMock).toHaveBeenCalled();
      const configArg = generateVideosMock.mock.calls[0][0].config;
      expect(configArg.generateAudio).toBeUndefined();
    });
  });
});
