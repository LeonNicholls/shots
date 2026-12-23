import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';
import { NssContentParser } from '../src/pipeline/nss-content-parser';
import { ContinuityManager } from '../src/utils/continuity-manager';

vi.mock('../src/pipeline/nss-content-parser');
vi.mock('../src/utils/continuity-manager');

describe('Orchestrator Relational Fix-it', () => {
  let orchestrator: Orchestrator;
  let mockParser: any;
  let mockLLMProvider: any;
  let mockContinuityManager: any;

  beforeEach(() => {
    vi.clearAllMocks();
    mockParser = {
      parse: vi.fn(),
      refineSequence: vi.fn(),
      getExpectedDialogues: vi.fn().mockReturnValue(new Map())
    };
    mockContinuityManager = {
      validateSequence: vi.fn()
    };
    (NssContentParser as any).mockImplementation(function() { return mockParser; });
    (ContinuityManager as any).mockImplementation(function() { return mockContinuityManager; });
    
    mockLLMProvider = {
      generateObject: vi.fn()
    };

    orchestrator = new Orchestrator(mockLLMProvider);
  });

  it('should trigger refinement pass on validation failure', async () => {
    const initialSequence = { movie_id: 'test', characters: [], locations: [], scenes: [] };
    const refinedSequence = { movie_id: 'test-refined', characters: [], locations: [], scenes: [] };
    
    mockParser.parse.mockResolvedValue(initialSequence);
    mockParser.refineSequence.mockResolvedValue(refinedSequence);
    
    // First call fails, second call (after refinement) passes
    mockContinuityManager.validateSequence
      .mockImplementationOnce(() => { throw new Error('Cinematic Violation: Invalid anchor'); })
      .mockImplementationOnce(() => { /* success */ });

    const result = await orchestrator.parseScript('# Script');

    expect(mockParser.refineSequence).toHaveBeenCalledWith(
      initialSequence, 
      undefined, 
      expect.stringContaining('Cinematic Violation: Invalid anchor')
    );
    expect(result).toEqual(refinedSequence);
  });
});
