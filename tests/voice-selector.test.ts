import { describe, it, expect, vi, beforeEach } from 'vitest';
import {
  VoiceSelector,
  normalizeAgeBucket,
  selectVoiceFromCatalogSync,
} from '../src/utils/voice-selector';
import fsSync from 'node:fs';
import { LLMProvider } from '../src/types/providers';
import { GeminiDecisionProvider } from '../src/pipeline/providers/gemini-decision-provider';
import fs from 'node:fs/promises';

// Mock LLMProvider
const mockLLMProvider: LLMProvider = {
  generateObject: vi.fn()
};

describe('VoiceSelector', () => {
  let selector: VoiceSelector;

  beforeEach(() => {
    vi.clearAllMocks();
    selector = new VoiceSelector(mockLLMProvider);
  });

  it('should select a voice based on DNA prompt', async () => {
    const mockDna = '20s female, athletic body, tactical gear';
    const mockSelectedPath = 'common_voice_en_25150046.mp3';

    // Setup mocks
    (mockLLMProvider.generateObject as any).mockResolvedValue({ path: mockSelectedPath });
    vi.spyOn(fs, 'readFile').mockResolvedValue(JSON.stringify([
      { path: mockSelectedPath, age: 'twenties', gender: 'female_feminine' }
    ]));

    const result = await selector.selectVoice(mockDna);

    expect(mockLLMProvider.generateObject).toHaveBeenCalledWith(
      expect.stringContaining(mockDna),
      expect.any(Object),
      expect.stringContaining('casting director')
    );
    expect(result).toBe(`voices/${mockSelectedPath}`);
  });

  it('uses Gemini Decision 1 choice routing when Decision provider is available and >= 2 voices exist', async () => {
    const mockDecisionProvider = {
      isAvailable: () => true,
      supportsVision: () => false,
      evaluate: vi.fn().mockResolvedValue({
        answers: {
          selected_voice: {
            type: 'choice',
            choice: 'voice_female_20s.mp3',
            probabilities: { 'voice_female_20s.mp3': 0.92, 'voice_male_50s.mp3': 0.08 },
            confidence: 0.92,
          },
        },
        usage: { total_input_tokens: 150, total_output_tokens: 0, total_tokens: 150 },
        model: 'gemini-decision-2',
      }),
    } as unknown as GeminiDecisionProvider;

    const decisionSelector = new VoiceSelector(mockLLMProvider, mockDecisionProvider);
    vi.spyOn(fs, 'readFile').mockResolvedValue(
      JSON.stringify([
        { path: 'voice_female_20s.mp3', age: 'twenties', gender: 'female_feminine', accents: 'us', locale: 'en', sentence: 'Hello' },
        { path: 'voice_male_50s.mp3', age: 'fifties', gender: 'male_masculine', accents: 'uk', locale: 'en', sentence: 'World' },
      ]),
    );

    const result = await decisionSelector.selectVoice('ELENA', '20s female operative');
    expect((mockDecisionProvider.evaluate as any)).toHaveBeenCalledTimes(1);
    expect(mockLLMProvider.generateObject).not.toHaveBeenCalled();
    expect(result).toBe('voices/voice_female_20s.mp3');
  });

  it('falls back to LLMProvider if Decision choice returns an excluded or unknown voice', async () => {
    const mockDecisionProvider = {
      isAvailable: () => true,
      supportsVision: () => false,
      evaluate: vi.fn().mockResolvedValue({
        answers: {
          selected_voice: {
            type: 'choice',
            choice: 'voice_taken.mp3',
            probabilities: { 'voice_taken.mp3': 0.8 },
            confidence: 0.8,
          },
        },
      }),
    } as unknown as GeminiDecisionProvider;

    const decisionSelector = new VoiceSelector(mockLLMProvider, mockDecisionProvider);
    vi.spyOn(fs, 'readFile').mockResolvedValue(
      JSON.stringify([
        { path: 'voice_taken.mp3', age: 'twenties', gender: 'female_feminine', accents: '', locale: 'en', sentence: 'A' },
        { path: 'voice_free_1.mp3', age: 'twenties', gender: 'female_feminine', accents: '', locale: 'en', sentence: 'B' },
        { path: 'voice_free_2.mp3', age: 'thirties', gender: 'female_feminine', accents: '', locale: 'en', sentence: 'C' },
      ]),
    );
    (mockLLMProvider.generateObject as any).mockResolvedValue({ path: 'voice_free_1.mp3' });

    const result = await decisionSelector.selectVoice('ELENA', '20s female', ['voices/voice_taken.mp3']);
    expect(mockLLMProvider.generateObject).toHaveBeenCalledTimes(1);
    expect(result).toBe('voices/voice_free_1.mp3');
  });

  it('normalizes numeric ages and ignores year-old / bare old adjectives', () => {
    expect(normalizeAgeBucket('9')).toBe('child');
    expect(normalizeAgeBucket('16')).toBe('teens');
    expect(normalizeAgeBucket('31')).toBe('thirties');
    expect(normalizeAgeBucket('34')).toBe('thirties');
    expect(normalizeAgeBucket('38')).toBe('thirties');
    expect(normalizeAgeBucket('49')).toBe('forties');
    expect(normalizeAgeBucket('56')).toBe('fifties');
    expect(normalizeAgeBucket('62')).toBe('sixties');
    expect(normalizeAgeBucket('64')).toBe('sixties');
    expect(normalizeAgeBucket('75')).toBe('seventies');
    expect(normalizeAgeBucket(undefined, '38-year-old man in an old coat')).toBe('thirties');
    expect(normalizeAgeBucket('40s', 'detective')).toBe('forties');
    expect(normalizeAgeBucket(undefined, 'elderly woman')).toBe('seventies');
    expect(normalizeAgeBucket(undefined, 'old man with cane')).toBe('seventies');
    expect(normalizeAgeBucket(undefined, 'woman wearing an old flannel shirt')).toBeUndefined();
  });

  it('casts quiet_title characters to distinct age- and gender-matched voices from voices.json', () => {
    const entries: Array<{ path: string; age: string; gender: string }> = JSON.parse(
      fsSync.readFileSync('voices/voices.json', 'utf-8'),
    );
    const byBase = new Map(entries.map((e) => [e.path, e]));
    const cast = [
      { id: 'CLAIRE_EATON', age: '49', dna_prompt: '49-year-old woman', expGender: 'female_feminine', expAge: 'forties' },
      { id: 'HASSAN_CALLAHAN', age: '38', dna_prompt: '38-year-old man', expGender: 'male_masculine', expAge: 'thirties' },
      { id: 'FARAH_SALAZAR', age: '34', dna_prompt: '34-year-old woman', expGender: 'female_feminine', expAge: 'thirties' },
      { id: 'NINA_CHO', age: '31', dna_prompt: '31-year-old forensic lab technician, woman', expGender: 'female_feminine', expAge: 'thirties' },
      { id: 'SHERIFF_BRADY', age: '56', dna_prompt: '56-year-old county sheriff, baritone', expGender: 'male_masculine', expAge: 'fifties' },
      { id: 'PEASE', age: '62', dna_prompt: '62-year-old municipal zoning chairman, gravelly', expGender: 'male_masculine', expAge: 'sixties' },
      { id: 'WALTER_ZIMMER', age: '64', dna_prompt: '64-year-old man, stocky weathered build', expGender: 'male_masculine', expAge: 'sixties' },
    ];
    const used: string[] = [];
    for (const c of cast) {
      const picked = selectVoiceFromCatalogSync(c, used);
      const base = picked.replace(/^voices\//, '');
      const meta = byBase.get(base);
      expect(meta, `missing metadata for ${picked}`).toBeDefined();
      expect(meta!.gender, `${c.id} gender`).toBe(c.expGender);
      expect(meta!.age, `${c.id} age`).toBe(c.expAge);
      expect(used).not.toContain(picked);
      used.push(picked);
    }
  });
});
