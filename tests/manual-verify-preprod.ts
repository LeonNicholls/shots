import 'dotenv/config';
import { Orchestrator } from '../src/pipeline/orchestrator';
import { ComfyImageProvider } from '../src/pipeline/providers/comfy-image-provider';
import { GeminiLLMProvider } from '../src/pipeline/providers/gemini-llm-provider';
import fs from 'node:fs/promises';
import path from 'node:path';

async function run() {
  const comfyUrl = 'http://localhost:8188';
  const outputPath = process.env.COMFYUI_OUTPUT_PATH;
  const apiKey = process.env.GEMINI_API_KEY;

  if (!outputPath || !apiKey) {
    console.error('❌ Error: COMFYUI_OUTPUT_PATH or GEMINI_API_KEY is not defined in your .env file.');
    process.exit(1);
  }

  const movieId = 'preprod-verify-' + Date.now();
  console.log(`🚀 Starting Full Pre-Production Manual Verification...`);
  console.log(`📁 Project ID: ${movieId}`);

  const llmProvider = new GeminiLLMProvider(apiKey, process.env.GEMINI_MODEL || 'gemini-3.7-flash');
  const imageProvider = new ComfyImageProvider({ url: comfyUrl, output_path: outputPath });
  const orchestrator = new Orchestrator(llmProvider, imageProvider, './output');

  const sequence = {
    movie_id: movieId,
    metadata: { title: 'PreProd Test', global_style: 'Cinematic' },
    characters: [
      { id: 'HERO', dna_prompt: 'A futuristic knight in silver armor', voice_ref_wav: 'voices/hero.wav' }
    ],
    locations: [
      { id: 'BRIDGE', location_prompt: 'A starship bridge with a big viewscreen' }
    ],
    scenes: [
      { scene_id: 'scene_1', situational_setup: 'The hero stands alone on the bridge.' }
    ]
  };

  try {
    await orchestrator.preProduction(sequence as any);

    console.log('🧐 Verifying vault contents...');
    const vaultBase = path.join('./output', movieId, 'vault');

    const expectedFiles = [
      path.join(vaultBase, 'characters', 'HERO', 'dna_sheet.png'),
      path.join(vaultBase, 'locations', 'BRIDGE', 'env_bible.png'),
      path.join(vaultBase, 'blocking', 'scene_1.png')
    ];

    for (const file of expectedFiles) {
      await fs.access(file);
      console.log(`✅ Verified: ${file}`);
    }

    console.log('\n✨ FULL SUCCESS! All pre-production assets generated and stored correctly.');
    console.log(`📂 You can inspect them at: output/${movieId}/vault/`);

  } catch (error) {
    console.error('❌ Verification failed:', error);
  } finally {
    await imageProvider.close();
  }
}

run();
