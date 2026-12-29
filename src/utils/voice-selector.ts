import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import path from 'node:path';
import { LLMProvider } from '../types/providers';
import { z } from 'zod';
import {
  GeminiDecisionProvider,
  buildTextBlock,
  isDecisionGateEnabled,
} from '../pipeline/providers/gemini-decision-provider';
import type { DecisionProvider } from '../pipeline/providers/decision-provider';
import { OllamaDecisionProvider } from '../pipeline/providers/ollama-decision-provider';

export interface VoiceEntry {
  path: string;
  sentence: string;
  age: string;
  gender: string;
  accents: string;
  locale: string;
}

function numericAgeToBucket(age: number): string | undefined {
  if (!Number.isFinite(age) || age <= 0) return undefined;
  if (age < 13) return 'child';
  if (age <= 19) return 'teens';
  if (age <= 29) return 'twenties';
  if (age <= 39) return 'thirties';
  if (age <= 49) return 'forties';
  if (age <= 59) return 'fifties';
  if (age <= 69) return 'sixties';
  return 'seventies';
}

export function normalizeAgeBucket(ageStr?: string, dnaPrompt?: string): string | undefined {
  const ageClean = String(ageStr || '').trim().toLowerCase();
  const explicitAgeNum = ageClean.match(/(?:^|\b)(\d{1,2})\b(?!s)/);
  if (explicitAgeNum) {
    const parsed = Number.parseInt(explicitAgeNum[1], 10);
    const bucket = numericAgeToBucket(parsed);
    if (bucket) return bucket;
  }

  const dnaLow = String(dnaPrompt || '').toLowerCase();
  const dnaAgeMatch =
    dnaLow.match(/\b(\d{1,2})[\s-]+(?:year|yr)s?[\s-]+old\b/) ||
    dnaLow.match(/\bage(?:d)?\s+(\d{1,2})\b(?!s)/);
  if (dnaAgeMatch) {
    const parsed = Number.parseInt(dnaAgeMatch[1], 10);
    const bucket = numericAgeToBucket(parsed);
    if (bucket) return bucket;
  }

  const combined = `${ageClean} ${dnaLow}`.replace(
    /\b\d{1,2}[\s-]+(?:year|yr)s?[\s-]+old\b/g,
    ' ',
  );
  if (/\b(child|kid|toddler)\b/.test(combined)) return 'child';
  if (/\b(teen|teens|teenager|adolescent)\b/.test(combined)) return 'teens';
  if (/\b(20s|twenties|twenty|young)\b/.test(combined)) return 'twenties';
  if (/\b(30s|thirties|thirty)\b/.test(combined)) return 'thirties';
  if (/\b(40s|forties|forty)\b/.test(combined)) return 'forties';
  if (/\b(50s|fifties|fifty)\b/.test(combined)) return 'fifties';
  if (/\b(60s|sixties|sixty)\b/.test(combined)) return 'sixties';
  if (
    /\b(70s|seventies|seventy|80s|eighties|elderly|aged|senior|octogenarian|septuagenarian)\b/.test(combined) ||
    /\bold\s+(?:man|woman|lady|gentleman)\b/.test(combined)
  ) {
    return 'seventies';
  }
  return undefined;
}

export function normalizeGenderBucket(sexStr?: string, dnaPrompt?: string): string | undefined {
  const combined = `${sexStr || ''} ${dnaPrompt || ''}`.toLowerCase();
  if (/\b(female|woman|girl|she|her|feminine)\b/.test(combined)) return 'female_feminine';
  if (/\b(male|man|boy|he|him|his|masculine|baritone|tenor)\b/.test(combined)) return 'male_masculine';
  return undefined;
}

/**
 * Deterministically selects an existing voice file from voices/voices.json
 * matching the character's sex and age bucket while avoiding already-used voice paths.
 */
export function selectVoiceFromCatalogSync(
  char?: { id?: string; sex?: string; age?: string; dna_prompt?: string },
  excludedPaths: string[] = []
): string {
  const defaultFallback = 'voices/common_voice_en_20320350.mp3';
  try {
    const voicesPath = path.resolve('voices/voices.json');
    const entries: VoiceEntry[] = JSON.parse(fsSync.readFileSync(voicesPath, 'utf-8'));
    if (!Array.isArray(entries) || entries.length === 0) return defaultFallback;

    const excludedBaseNames = new Set(excludedPaths.map(p => path.basename(p)));
    const existingEntries = entries.filter(e => {
      try {
        return fsSync.existsSync(path.join('voices', e.path));
      } catch {
        return false;
      }
    });
    const pool = existingEntries.length > 0 ? existingEntries : entries;
    const available = pool.filter(e => !excludedBaseNames.has(path.basename(e.path)));
    const candidates = available.length > 0 ? available : pool;

    const targetGender = normalizeGenderBucket(char?.sex, char?.dna_prompt);
    const targetAge = normalizeAgeBucket(char?.age, char?.dna_prompt);

    const genderMatches = targetGender
      ? candidates.filter(e => e.gender === targetGender)
      : candidates;
    const activeGenderPool = genderMatches.length > 0 ? genderMatches : candidates;

    const ageAndGenderMatches = targetAge
      ? activeGenderPool.filter(e => e.age === targetAge)
      : activeGenderPool;
    const finalPool = ageAndGenderMatches.length > 0 ? ageAndGenderMatches : activeGenderPool;

    return path.join('voices', finalPool[0].path);
  } catch {
    return defaultFallback;
  }
}

/**
 * Utility to select the best matching voice for a character based on their DNA prompt.
 */
export class VoiceSelector {
  private voices: VoiceEntry[] = [];
  private decisionProvider: DecisionProvider | null = null;

  constructor(
    private llmProvider: LLMProvider,
    decisionProvider?: DecisionProvider,
  ) {
    if (isDecisionGateEnabled()) {
      const isOllamaLlm =
        !llmProvider?.apiKey &&
        typeof (llmProvider as any)?.getProviderName === 'function';
      const candidate: DecisionProvider | null =
        decisionProvider ||
        (llmProvider?.apiKey
          ? new GeminiDecisionProvider({ apiKey: llmProvider.apiKey })
          : isOllamaLlm && process.env.OLLAMA_DECISION_MODEL?.trim()
            ? new OllamaDecisionProvider()
            : null);
      if (candidate && candidate.isAvailable()) {
        this.decisionProvider = candidate;
      }
    }
  }

  /**
   * Loads the voices metadata from the voices.json file.
   */
  async loadVoices(): Promise<void> {
    const voicesPath = path.resolve('voices/voices.json');
    const content = await fs.readFile(voicesPath, 'utf-8');
    this.voices = JSON.parse(content);
  }

  /**
   * Selects the best voice for a character using the LLM.
   * @param charIdOrDna The ID or name of the character.
   * @param dnaPrompt The DNA prompt of the character.
   * @param excludedPaths Optional list of voice paths already assigned to other characters.
   * @returns The path to the selected voice file.
   */
  async selectVoice(charIdOrDna: string, dnaPrompt?: string, excludedPaths: string[] = []): Promise<string> {
    if (this.voices.length === 0) {
      await this.loadVoices();
    }

    const actualCharId = dnaPrompt ? charIdOrDna : 'Unknown';
    const actualDna = dnaPrompt || charIdOrDna;
    const excludedBaseNames = new Set(excludedPaths.map(p => path.basename(p)));
    const candidateVoices = this.voices.filter(v => !excludedBaseNames.has(path.basename(v.path)));
    const datasetToUse = candidateVoices.length > 0 ? candidateVoices : this.voices;

    if (this.decisionProvider?.isAvailable() && datasetToUse.length >= 2) {
      let choicePool = datasetToUse;
      if (choicePool.length > 255) {
        const targetGender = normalizeGenderBucket(undefined, actualDna);
        const targetAge = normalizeAgeBucket(undefined, actualDna);
        const narrowed = choicePool.filter(
          v =>
            (!targetGender || v.gender === targetGender) &&
            (!targetAge || v.age === targetAge),
        );
        if (narrowed.length >= 2 && narrowed.length <= 255) {
          choicePool = narrowed;
        } else if (targetGender) {
          const genderOnly = choicePool.filter(v => v.gender === targetGender);
          if (genderOnly.length >= 2 && genderOnly.length <= 255) {
            choicePool = genderOnly;
          }
        }
      }

      if (choicePool.length >= 2 && choicePool.length <= 255) {
        try {
          const criteria: Record<string, string> = {};
          for (const v of choicePool) {
            const key = path.basename(v.path);
            criteria[key] = `gender=${v.gender}, age=${v.age}, accent=${v.accents || 'neutral'}, locale=${v.locale || 'en'}, sample=${String(v.sentence || '').slice(0, 80)}`;
          }
          const decisionRes = await this.decisionProvider.evaluate(
            [
              buildTextBlock(`Character Name: ${actualCharId}`),
              buildTextBlock(`Character DNA: ${actualDna}`),
            ],
            {
              selected_voice: {
                type: 'choice',
                instructions: 'Select the best matching voice from the dataset for this character based on age, gender, accent, and vocal persona.',
                criteria,
              },
            },
            { purpose: 'voice_selection', timeoutMs: 30000 },
          );
          const chosen = GeminiDecisionProvider.getChoice(decisionRes.answers, 'selected_voice');
          const basename = path.basename(chosen?.choice || '');
          const candidatePath = path.join('voices', basename);
          const isInDataset = this.voices.some(v => path.basename(v.path) === basename);
          if (
            basename &&
            (isInDataset || fsSync.existsSync(candidatePath)) &&
            !excludedBaseNames.has(basename)
          ) {
            return candidatePath;
          }
        } catch (err) {
          console.warn(`[VoiceSelector] Decision voice selection failed (falling back to LLM): ${(err as Error).message}`);
        }
      }
    }

    const systemInstruction = `You are a casting director. Your task is to select the best voice from a dataset for a character based on their character name and DNA description.
Match the age and gender as closely as possible.

VOICE DATASET:
${JSON.stringify(datasetToUse, null, 2)}`;

    const prompt = `Character Name: ${actualCharId}
Character DNA: ${actualDna}

Select the most appropriate voice from the dataset. 
Return a JSON object with a "path" field containing the filename of the selected voice.`;

    const ResponseSchema = z.object({
      path: z.string().describe('The filename of the selected voice from the dataset')
    });

    const result = await this.llmProvider.generateObject(
      prompt,
      ResponseSchema,
      systemInstruction
    );

    const basename = path.basename(result.path || '');
    const candidatePath = path.join('voices', basename);
    const isInDataset = this.voices.some(v => path.basename(v.path) === basename);
    if (basename && (isInDataset || fsSync.existsSync(candidatePath)) && !excludedBaseNames.has(basename)) {
      return candidatePath;
    }

    return selectVoiceFromCatalogSync({ id: actualCharId, dna_prompt: actualDna }, excludedPaths);
  }
}

