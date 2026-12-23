import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { GeminiImageProvider } from '../src/pipeline/providers/gemini-image-provider';
import { GoogleGenAI } from "@google/genai";

vi.mock("@google/genai");

describe('GeminiImageProvider Session Support', () => {
  let provider: GeminiImageProvider;
  let mockGenerateContent: any;

  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    mockGenerateContent = vi.fn().mockResolvedValue({
      candidates: [{
        content: {
          role: 'model',
          parts: [{ inlineData: { data: Buffer.from('fake-image').toString('base64'), mimeType: 'image/png' } }]
        }
      }]
    });

    (GoogleGenAI as any).mockImplementation(function() {
      return {
        models: {
          generateContent: mockGenerateContent
        }
      };
    });

    provider = new GeminiImageProvider('fake-api-key');
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('should pass the first shot as a persistent wide shot reference to subsequent shots', async () => {
    const fixedContinuityBlock = 'Fixed Context';
    const shots = [
      { prompt: 'Wide Shot', metadata: { shot_id: 'shot_wide' } },
      { prompt: 'Close Up', metadata: { shot_id: 'shot_1' } },
      { prompt: 'Medium Shot', metadata: { shot_id: 'shot_2' } }
    ];

    const generatePromise = provider.generateSceneShots(fixedContinuityBlock, shots);
    
    // We need to run all timers because there are delays between shots
    await vi.runAllTimersAsync();
    
    await generatePromise;

    // 1st call: No previous shot anchor
    // 2nd call: Should have Wide Shot as anchor
    // 3rd call: Should have Wide Shot AND previous shot as anchors? 
    // The requirement says "based on the wide shot as an input reference".
    
    expect(mockGenerateContent).toHaveBeenCalledTimes(3);

    const secondCallContents = mockGenerateContent.mock.calls[1][0].contents;
    const secondCallUserParts = secondCallContents[secondCallContents.length - 1].parts;
    
    const wideShotAnchor = secondCallUserParts.find((p: any) => p.text?.includes('WIDE SHOT (MASTER REFERENCE)'));
    expect(wideShotAnchor).toBeDefined();

    const thirdCallContents = mockGenerateContent.mock.calls[2][0].contents;
    const thirdCallUserParts = thirdCallContents[thirdCallContents.length - 1].parts;
    
    const wideShotAnchor3 = thirdCallUserParts.find((p: any) => p.text?.includes('WIDE SHOT (MASTER REFERENCE)'));
    expect(wideShotAnchor3).toBeDefined();
  });
});
