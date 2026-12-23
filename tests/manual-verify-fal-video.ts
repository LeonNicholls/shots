import 'dotenv/config';
import { FalVideoProvider } from '../src/pipeline/providers/fal-video-provider';
import fs from 'node:fs/promises';
import path from 'node:path';

async function run() {
  const falKey = process.env.FAL_KEY;
  if (!falKey) {
    console.error('❌ Error: FAL_KEY environment variable is not set in your .env file.');
    process.exit(1);
  }

  const outputPath = './output/test_fal_video';
  console.log(`🚀 Starting Seedance 2.0 Video Generation via fal.ai Manual Verification...`);
  console.log(`🔑 FAL_KEY is configured.`);

  const provider = new FalVideoProvider({
    output_path: outputPath
  });

  try {
    // 1. Use an existing image as base (e.g., lab_360.png)
    const baseImagePath = 'lab_360.png';
    console.log(`🖼 Reading base image: ${baseImagePath}...`);
    const imageBuffer = await fs.readFile(baseImagePath);

    const prompt = 'The camera slowly pans across the laboratory in cinematic slow motion, revealing high-tech apparatus and green neon lights.';

    console.log(`🎬 Generating video (this will query fal.ai Cloud API)...`);
    const videoPath = await provider.generateVideo(imageBuffer, prompt, {
      resolution: '720p',
      duration: '10'
    });

    console.log(`✅ Success! Video saved to: ${videoPath}`);
  } catch (error) {
    console.error('❌ Verification failed:', error);
  } finally {
    await provider.close();
  }
}

run();
