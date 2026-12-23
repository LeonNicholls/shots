import { z } from 'zod';
import { GeminiLLMProvider } from '../pipeline/providers/gemini-llm-provider';
import { ProjectMetadata } from '../types/metadata';
import fs from 'node:fs/promises';
import 'dotenv/config';

/**
 * Schema for the initial metadata extraction.
 */
const MetadataSchema = z.object({
  characters: z.array(z.object({
    id: z.string().describe('The name of the character in ALL CAPS'),
    dna_prompt: z.string().describe('A detailed physical description for visual consistency'),
    voice_ref_wav: z.string().describe('Path to voice file (e.g., "voices/NAME.wav")')
  })),
  locations: z.array(z.object({
    id: z.string().describe('The location name in ALL CAPS'),
    location_prompt: z.string().describe('A descriptive prompt for the location\'s visual identity and atmosphere')
  })),
  props: z.array(z.object({
    id: z.string().describe('The prop name/ID in ALL CAPS (e.g. HERO_ENVELOPE)'),
    prompt: z.string().describe('A descriptive visual prompt for the prop to ensure consistency')
  })).optional()
});

async function main() {
  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey) {
    console.error('❌ Error: GEMINI_API_KEY environment variable is not set.');
    process.exit(1);
  }

  const inputPath = process.argv[2];
  const outputPath = process.argv[3] || 'metadata.json';

  if (!inputPath) {
    console.error('❌ Usage: npx tsx src/utils/metadata-generator.ts <script.fountain> [output.json]');
    process.exit(1);
  }

  try {
    const script = await fs.readFile(inputPath, 'utf-8');
    // Using thinking model for complex extraction and strict object adherence
    const thinkingModel = process.env.GEMINI_THINKING_MODEL || process.env.GEMINI_MODEL || 'gemini-4-neon';
    const provider = new GeminiLLMProvider(apiKey, thinkingModel);

    console.log(`🔍 Analyzing script: ${inputPath}...`);

    const metadata = (await provider.generateObject(
      `You are a film pre-production specialist. Your task is to extract all characters and locations from the screenplay and provide detailed visual DNA for each.

    CORE REQUIREMENTS:
    1. **Characters:** List every character with dialogue or action. Create a descriptive 'dna_prompt' for their visual appearance (age, build, hair, face shape, baseline clothing).
       - **Strict Neutrality:** The 'dna_prompt' MUST describe a base identity with a completely NEUTRAL facial expression and standing baseline posture.
       - **NO EMOTIONS OR POSES:** DO NOT include ANY emotional states, facial expressions, reactions, or specific postures/poses (e.g., no "crying", "red eyes", "cold expression", "flinching", "sitting", "lying down", "kneeling"). The reference prompt handles posture and layout.
       - This prompt is used to generate a reusable character model sheet, so it must represent their clean, neutral, baseline appearance.
    2. **Locations:** List every scene location. Create a 'location_prompt' for the environment and lighting.
    3. **Props:** List any key props mentioned in the script that require persistent visual consistency. Give each a unique ID and a descriptive 'prompt'.
    4. **Format:** Output as a JSON object with "characters", "locations", and "props" arrays of objects.
    **CRITICAL: DO NOT JUST RETURN A LIST OF NAMES. YOU MUST FILL IN THE DESCRIPTIONS.**

    **SCREENPLAY TO ANALYZE:**
    ${script}`,
      MetadataSchema,
      undefined,
      // @ts-ignore - provider might expect 3 args but we want to pass timeout via httpOptions in the impl
      { httpOptions: { timeout: 120000 } } 
    )) as ProjectMetadata;

    await fs.writeFile(outputPath, JSON.stringify(metadata, null, 2));
    console.log(`✅ Metadata successfully generated at: ${outputPath}`);
    console.log(`👥 Characters found: ${metadata.characters?.length || 0}`);
    console.log(`📍 Locations found: ${metadata.locations?.length || 0}`);
    console.log(`📦 Props found: ${metadata.props?.length || 0}`);

  } catch (error) {
    console.error('❌ Metadata generation failed:', error);
    process.exit(1);
  }
}

main();
