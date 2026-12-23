import 'dotenv/config';
import fs from 'node:fs/promises';
import path from 'node:path';
import { ComfyImageProvider } from '../src/pipeline/providers/comfy-image-provider';

async function main() {
  const comfyUrl = process.env.COMFYUI_URL || 'http://127.0.0.1:8188';
  const outputPath = process.env.COMFYUI_OUTPUT_PATH;

  if (!outputPath) {
    console.error('❌ Error: COMFYUI_OUTPUT_PATH is not defined in your .env file.');
    process.exit(1);
  }

  const manifestPath = path.resolve('blender/textures/dressing/dressing_textures.json');
  const outDir = path.resolve('blender/textures/dressing');

  console.log(`🚀 Starting Dressing Textures Generation...`);
  console.log(`🔗 ComfyUI URL: ${comfyUrl}`);
  console.log(`📁 Target Output: ${outDir}`);

  // Load manifest
  let manifestData;
  try {
    const data = await fs.readFile(manifestPath, 'utf-8');
    manifestData = JSON.parse(data);
  } catch (error) {
    console.error(`❌ Failed to read manifest from ${manifestPath}:`, error);
    process.exit(1);
  }

  const textures = manifestData.textures;
  if (!textures || !Array.isArray(textures)) {
    console.error('❌ Invalid manifest: missing "textures" array');
    process.exit(1);
  }

  const provider = new ComfyImageProvider({
    url: comfyUrl,
    output_path: outputPath
  });

  try {
    for (const textSpec of textures) {
      const targetPath = path.join(outDir, `${textSpec.id}.jpg`);
      
      // Check if already generated
      try {
        await fs.access(targetPath);
        console.log(`⏭️  Texture ${textSpec.id} already exists. Skipping.`);
        continue;
      } catch {
        // Not found, continue to generate
      }

      console.log(`🎨 Generating texture '${textSpec.id}' (${textSpec.width}x${textSpec.height})...`);
      console.log(`   Prompt: "${textSpec.prompt}"`);

      try {
        const buffer = await provider.generateImage(textSpec.prompt, {
          imageSize: `${textSpec.width}x${textSpec.height}`
        });

        await fs.writeFile(targetPath, buffer);
        console.log(`✅ Saved ${textSpec.id} to ${targetPath}`);
      } catch (err) {
        console.error(`❌ Failed to generate texture '${textSpec.id}':`, err);
      }
    }
  } finally {
    await provider.close();
  }

  console.log('🎉 Texture generation pass complete.');
}

main().catch(console.error);
