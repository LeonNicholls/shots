import 'dotenv/config';
import { ComfyImageProvider } from '../src/pipeline/providers/comfy-image-provider';
import fs from 'node:fs/promises';

async function run() {
  const comfyUrl = 'http://localhost:8188';
  const outputPath = process.env.COMFYUI_OUTPUT_PATH;

  if (!outputPath) {
    console.error('❌ Error: COMFYUI_OUTPUT_PATH is not defined in your .env file.');
    process.exit(1);
  }

  console.log(`🚀 Starting ComfyUI Manual Verification...`);
  console.log(`🔗 ComfyUI URL: ${comfyUrl}`);
  console.log(`📁 Output Path: ${outputPath}`);

  const provider = new ComfyImageProvider({
    url: comfyUrl,
    output_path: outputPath
  });

  try {
    const prompt = 'A professional cinematic shot of a futuristic robot filmmaker, 8k, highly detailed, film noir style';
    console.log(`🎨 Generating image with prompt: "${prompt}"...`);
    
    const buffer = await provider.generateImage(prompt);
    
    await fs.writeFile('test-comfy.png', buffer);
    console.log('✅ Success! Image saved to test-comfy.png');
  } catch (error) {
    console.error('❌ Verification failed:', error);
  } finally {
    await provider.close();
  }
}

run();
