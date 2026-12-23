import { describe, it, expect, vi, beforeEach } from 'vitest';
import { GeminiImageProvider } from '../src/pipeline/providers/gemini-image-provider';
import { GoogleGenAI } from '@google/genai';

vi.mock('@google/genai');

describe('GeminiImageProvider', () => {
  let provider: GeminiImageProvider;
  const mockGenerateContent = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    (GoogleGenAI as any).mockImplementation(function() {
      return {
        models: {
          generateContent: mockGenerateContent,
        },
      };
    });
    provider = new GeminiImageProvider('test-api-key');
  });

  it('should format multi-image reference payloads correctly', async () => {
    const mockResponse = {
      candidates: [
        {
          content: {
            parts: [
              {
                inlineData: {
                  mimeType: 'image/png',
                  data: Buffer.from('fake-generated-image').toString('base64'),
                },
              },
            ],
          },
        },
      ],
    };
    mockGenerateContent.mockResolvedValue(mockResponse);

    const options = {
      labeledImages: {
        image_1: Buffer.from('location-image'),
        image_2: Buffer.from('character-image'),
      },
      imageSize: '4K'
    };

    await provider.generateImage('Match reference images', options);

    expect(mockGenerateContent).toHaveBeenCalledWith(
      expect.objectContaining({
        contents: [
          {
            role: 'user',
            parts: [
              { text: 'image_1:' },
              { inlineData: expect.objectContaining({ data: Buffer.from('location-image').toString('base64') }) },
              { text: 'image_2:' },
              { inlineData: expect.objectContaining({ data: Buffer.from('character-image').toString('base64') }) },
              { text: 'INSTRUCTION: Match reference images' },
            ],
          },
        ],
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '4K',
          }),
        }),
      })
    );
  });

  it('should generate multiple shots within a shared context', async () => {
    const mockResponses = [
      {
        candidates: [{ content: { parts: [{ inlineData: { data: Buffer.from('image-1').toString('base64'), mimeType: 'image/png' } }] } }]
      },
      {
        candidates: [{ content: { parts: [{ inlineData: { data: Buffer.from('image-2').toString('base64'), mimeType: 'image/png' } }] } }]
      }
    ];
    
    let callCount = 0;
    mockGenerateContent.mockImplementation(async () => {
      return mockResponses[callCount++];
    });

    const fixedBlock = "A clean, modern wooden desk in a well-lit room.";
    const shots = [
      { prompt: "Wide shot of the desk" },
      { prompt: "Close up of a futuristic laptop on the desk" }
    ];

    const results = await provider.generateSceneShots(fixedBlock, shots);

    expect(results).toHaveLength(2);
    expect(results[0].toString()).toBe('image-1');
    expect(results[1].toString()).toBe('image-2');

    // Verify first call
    expect(mockGenerateContent).toHaveBeenNthCalledWith(1, expect.objectContaining({
      contents: expect.arrayContaining([
        expect.objectContaining({
          parts: expect.arrayContaining([
            { text: expect.stringContaining(fixedBlock) },
            { text: expect.stringContaining(shots[0].prompt) }
          ])
        })
      ])
    }));

    // Verify second call includes the first image as context
    expect(mockGenerateContent).toHaveBeenNthCalledWith(2, expect.objectContaining({
      contents: expect.arrayContaining([
        expect.objectContaining({
          parts: expect.arrayContaining([
            { inlineData: expect.objectContaining({ data: Buffer.from('image-1').toString('base64') }) },
            { text: expect.stringContaining(shots[1].prompt) }
          ])
        })
      ])
    }));
  });

  it('should use a validator if provided and retry on failure', async () => {
    const mockImage = Buffer.from('fake-image');
    mockGenerateContent.mockResolvedValue({
      candidates: [{ content: { parts: [{ inlineData: { data: mockImage.toString('base64'), mimeType: 'image/png' } }] } }]
    });

    const mockValidator = {
      validateImage: vi.fn()
        .mockResolvedValueOnce({ success: false, reason: 'Bad lighting', confidence: 0.8 })
        .mockResolvedValueOnce({ success: true, reason: 'Fixed', confidence: 0.9 })
    };

    const prompt = 'A cat in a hat';
    const result = await provider.generateImage(prompt, { validator: mockValidator as any });

    expect(result).toEqual(mockImage);
    expect(mockValidator.validateImage).toHaveBeenCalledTimes(2);
    // Should include feedback in the second attempt
    expect(mockGenerateContent).toHaveBeenNthCalledWith(2, expect.objectContaining({
      contents: expect.arrayContaining([
        expect.objectContaining({
          parts: expect.arrayContaining([
            { text: expect.stringContaining('Bad lighting') }
          ])
        })
      ])
    }));
  });

  it('should default to gemini-nano-banana-3 when no model is passed', async () => {
    const mockImage = Buffer.from('img').toString('base64');
    mockGenerateContent.mockResolvedValue({
      candidates: [{ content: { parts: [{ inlineData: { data: mockImage, mimeType: 'image/png' } }] } }]
    });

    await provider.generateImage('Default model shot');
    expect(mockGenerateContent).toHaveBeenCalledWith(
      expect.objectContaining({
        model: 'gemini-nano-banana-3',
      })
    );
  });

  it('should pass "512" imageSize for gemini-3.1-flash-image and normalize aliases ("512px", "0.5K") across methods', async () => {
    const mockImage = Buffer.from('img').toString('base64');
    mockGenerateContent.mockResolvedValue({
      candidates: [{ content: { parts: [{ inlineData: { data: mockImage, mimeType: 'image/png' } }] } }]
    });

    const nb2Provider = new GeminiImageProvider('test-api-key', 'gemini-3.1-flash-image');
    await nb2Provider.generateImage('Prop reference', { aspectRatio: '1:1', imageSize: '512' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            aspectRatio: '1:1',
            imageSize: '512',
          }),
        }),
      })
    );

    await nb2Provider.generateSceneShots('Fixed block', [{ prompt: 'Shot 1' }], { imageSize: '512px' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '512',
          }),
        }),
      })
    );

    await nb2Provider.editMannequin(Buffer.from('scene'), [Buffer.from('sheet')], 'Replace', { imageSize: '0.5K' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      3,
      expect.objectContaining({
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '512',
          }),
        }),
      })
    );
  });

  it('should normalize "512" to "1K" for non-Nano-Banana-2 Gemini models and unrecognized sizes to "1K"', async () => {
    const mockImage = Buffer.from('img').toString('base64');
    mockGenerateContent.mockResolvedValue({
      candidates: [{ content: { parts: [{ inlineData: { data: mockImage, mimeType: 'image/png' } }] } }]
    });

    const proProvider = new GeminiImageProvider('test-api-key', 'gemini-3-pro-image');
    await proProvider.generateImage('Prop reference', { imageSize: '512' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '1K',
          }),
        }),
      })
    );

    const liteProvider = new GeminiImageProvider('test-api-key', 'gemini-3.1-flash-lite-image');
    await liteProvider.generateImage('Prop reference', { imageSize: '512' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '1K',
          }),
        }),
      })
    );

    await liteProvider.generateImage('Prop reference', { imageSize: '2K' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      3,
      expect.objectContaining({
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '1K',
          }),
        }),
      })
    );

    await provider.generateImage('Prop reference', { imageSize: '768' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      4,
      expect.objectContaining({
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '1K',
          }),
        }),
      })
    );
  });

  it('should pass 1K/2K/4K and normalize 512 to 1K for gemini-nano-banana-2.1', async () => {
    const mockImage = Buffer.from('img').toString('base64');
    mockGenerateContent.mockResolvedValue({
      candidates: [{ content: { parts: [{ inlineData: { data: mockImage, mimeType: 'image/png' } }] } }]
    });

    const nb21Provider = new GeminiImageProvider('test-api-key', 'gemini-nano-banana-2.1');
    await nb21Provider.generateImage('Wide shot', { imageSize: '2K' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({
        model: 'gemini-nano-banana-2.1',
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '2K',
          }),
        }),
      })
    );

    await nb21Provider.generateImage('Wide shot', { imageSize: '4K' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({
        model: 'gemini-nano-banana-2.1',
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '4K',
          }),
        }),
      })
    );

    await nb21Provider.generateImage('Wide shot', { imageSize: '512' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      3,
      expect.objectContaining({
        model: 'gemini-nano-banana-2.1',
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '1K',
          }),
        }),
      })
    );
  });

  it('should pass 1K/2K/4K and normalize 512 to 1K for gemini-nano-banana-3', async () => {
    const mockImage = Buffer.from('img').toString('base64');
    mockGenerateContent.mockResolvedValue({
      candidates: [{ content: { parts: [{ inlineData: { data: mockImage, mimeType: 'image/png' } }] } }]
    });

    const nb3Provider = new GeminiImageProvider('test-api-key', 'gemini-nano-banana-3');
    await nb3Provider.generateImage('Wide shot', { imageSize: '2K' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({
        model: 'gemini-nano-banana-3',
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '2K',
          }),
        }),
      })
    );

    await nb3Provider.generateImage('Wide shot', { imageSize: '4K' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({
        model: 'gemini-nano-banana-3',
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '4K',
          }),
        }),
      })
    );

    await nb3Provider.generateImage('Wide shot', { imageSize: '512' });
    expect(mockGenerateContent).toHaveBeenNthCalledWith(
      3,
      expect.objectContaining({
        model: 'gemini-nano-banana-3',
        config: expect.objectContaining({
          imageConfig: expect.objectContaining({
            imageSize: '1K',
          }),
        }),
      })
    );
  });

  it('should use custom referenceLabels, inputImageLabel, and editTaskMode in editMannequin when provided', async () => {
    mockGenerateContent.mockResolvedValue({
      candidates: [{ content: { parts: [{ inlineData: { data: Buffer.from('edited').toString('base64'), mimeType: 'image/png' } }] } }]
    });

    await provider.editMannequin(
      Buffer.from('scene-frame'),
      [Buffer.from('char-sheet'), Buffer.from('lighting-anchor')],
      'Upgrade surface realism and match lighting.',
      {
        editTaskMode: 'realism_upgrade',
        inputImageLabel: 'image_1 (locked shot frame to upgrade in-place)',
        referenceLabels: [
          'canonical character reference sheet for COLE — identity only',
          'canonical scene lighting anchor — match key Kelvin & shadow ratio',
        ],
      }
    );

    const callArg = mockGenerateContent.mock.calls[0][0];
    const textParts = callArg.contents[0].parts.filter((p: any) => typeof p.text === 'string').map((p: any) => p.text);
    expect(textParts[0]).toBe('image_1 (locked shot frame to upgrade in-place):');
    expect(textParts[1]).toBe('image_2 (canonical character reference sheet for COLE — identity only):');
    expect(textParts[2]).toBe('image_3 (canonical scene lighting anchor — match key Kelvin & shadow ratio):');
    expect(callArg.config.systemInstruction).not.toContain('Only replace the colored human figures, leave everything else in the environment untouched.');
    expect(callArg.config.systemInstruction).toContain('photorealistic');
  });
});
