import { describe, it, expect, vi, beforeEach } from 'vitest';
import { ContentParser } from '../src/pipeline/content-parser';
import { LLMProvider } from '../src/types/providers';

describe('ContentParser Relational', () => {
  let mockProvider: LLMProvider;
  let parser: ContentParser;

  beforeEach(() => {
    mockProvider = {
      generateObject: vi.fn(),
    };
    parser = new ContentParser(mockProvider);
  });

  const sampleMarkdown = `
Title: Test
Author: Leon

EXT. RESTAURANT - NIGHT

SARAH and MARK sit at a table.
  `;

  it('should include relational blocking instructions in the system prompt', async () => {
    (mockProvider.generateObject as any).mockResolvedValue({ scenes: [] });

    await parser.parse(sampleMarkdown);

    const calls = (mockProvider.generateObject as any).mock.calls;
    // Find the call for parseBatch rather than resolveStandingSetForLocation
    const parseBatchCall = calls.find((c: any) => c[2] && c[2].includes('relational scene description'));
    expect(parseBatchCall).toBeDefined();
    const systemInstruction = parseBatchCall[2];

    expect(systemInstruction).toContain('relational scene description');
    expect(systemInstruction).toContain('Anchor Reference Grammar');
    expect(systemInstruction).not.toContain('precise 3D spatial coordinates [x, y, z]');
  });
});
