import { describe, it, expect, vi, beforeEach } from 'vitest';
import { OllamaVisionProvider } from '../src/pipeline/providers/ollama-vision-provider';
import ollama from 'ollama';

vi.mock('ollama');

describe('OllamaVisionProvider', () => {
  let provider: OllamaVisionProvider;

  beforeEach(() => {
    vi.clearAllMocks();
    provider = new OllamaVisionProvider('gemma4');
  });

  it('should return success when image matches the prompt', async () => {
    const mockResponse = {
      message: {
        content: '{"success": true, "reason": "The image clearly shows a man in a red hat as requested.", "confidence": 0.95}'
      }
    };
    (ollama.chat as any).mockResolvedValue(mockResponse);

    const image = Buffer.from('fake-image');
    const prompt = 'A man wearing a red hat';
    const result = await provider.validateImage(image, prompt);

    expect(result.success).toBe(true);
    expect(result.confidence).toBeGreaterThan(0.9);
    expect(ollama.chat).toHaveBeenCalledWith(expect.objectContaining({
      model: 'gemma4',
      messages: expect.arrayContaining([
        expect.objectContaining({
          images: [image.toString('base64')]
        })
      ])
    }));
  });

  it('should return failure when image does not match the prompt', async () => {
    const mockResponse = {
      message: {
        content: '{"success": false, "reason": "The image shows a blue hat instead of red.", "confidence": 0.8}'
      }
    };
    (ollama.chat as any).mockResolvedValue(mockResponse);

    const image = Buffer.from('fake-image');
    const prompt = 'A man wearing a red hat';
    const result = await provider.validateImage(image, prompt);

    expect(result.success).toBe(false);
    expect(result.reason).toContain('blue hat');
  });

  it('should handle malformed JSON response from Ollama', async () => {
    const mockResponse = {
      message: {
        content: 'This is not JSON'
      }
    };
    (ollama.chat as any).mockResolvedValue(mockResponse);

    const image = Buffer.from('fake-image');
    const prompt = 'A man wearing a red hat';
    const result = await provider.validateImage(image, prompt);

    // Fallback behavior: assume success but low confidence, or just fail safely.
    // Given the importance of QA, let's say it fails if it can't be sure.
    expect(result.success).toBe(false);
    expect(result.reason).toContain('Failed to parse');
  });
});
