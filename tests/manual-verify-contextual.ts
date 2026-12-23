import 'dotenv/config';
import { GeminiImageProvider } from '../src/pipeline/providers/gemini-image-provider';
import fs from 'node:fs/promises';

async function run() {
  const apiKey = process.env.GEMINI_API_KEY;

  if (!apiKey) {
    console.error('❌ Error: GEMINI_API_KEY is not defined in your .env file.');
    process.exit(1);
  }

  console.log(`🚀 Starting Gemini Contextual Scene Manual Verification...`);

  const provider = new GeminiImageProvider(apiKey);

  try {
    const fixedBlock = "A clean, modern wooden desk in a well-lit minimalist room. Soft cinematic lighting from a window on the left.";
    const shots = [
      { prompt: "Wide shot of the empty desk, 35mm lens, f/4 aperture." },
      { prompt: "Close up of a futuristic laptop placed in the center of the same desk. Keep the lighting and perspective identical." }
    ];

    console.log(`🎬 Generating ${shots.length} contextual shots...`);
    
    const buffers = await provider.generateSceneShots(fixedBlock, shots);
    
    for (let i = 0; i < buffers.length; i++) {
      const filename = `manual_context_shot_${i + 1}.png`;
      await fs.writeFile(filename, buffers[i]);
      console.log(`✅ Saved ${filename}`);
    }
    
    console.log('✨ Success! Contextual sequence generated.');
  } catch (error) {
    console.error('❌ Verification failed:', error);
  }
}

run();
