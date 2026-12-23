import 'dotenv/config';
import { ComfyVideoProvider } from '../src/pipeline/providers/comfy-video-provider';
import fs from 'node:fs/promises';
import path from 'node:path';

async function run() {
  const comfyUrl = process.env.COMFYUI_URL || 'http://localhost:8188';
  const outputPath = './output/test_video';

  console.log(`🚀 Starting LTX 2.3 Video Generation Manual Verification...`);
  console.log(`🔗 ComfyUI URL: ${comfyUrl}`);

  const provider = new ComfyVideoProvider({
    url: comfyUrl,
    output_path: outputPath
  });

  try {
    // 1. Use an existing image as base (e.g., lab_360.png)
    const baseImagePath = 'lab_360.png';
    console.log(`🖼 Reading base image: ${baseImagePath}...`);
    const imageBuffer = await fs.readFile(baseImagePath);

    const prompt = 'A close-up shot of a young waitress in a retro 1950s diner, her warm brown eyes meeting the camera with a gentle smile. She wears a black polka-dot dress with an elegant cream lace collar, her reddish-brown hair styled in an elaborate updo with delicate curls framing her freckled face. Soft, warm light from overhead fixtures illuminates her features as she stands behind a yellow counter. The camera begins slightly to her side, then slowly pushes in toward her face, revealing the subtle rosy blush on her cheeks. In the blurred background, the soft teal walls and a glowing red "Diner" sign create a nostalgic atmosphere. She tilts her head slightly and says in a friendly, warm voice: "Welcome to Rosie\'s. What can I get for you today?" The mood is inviting, timeless, and full of classic American diner charm.';
    
    console.log(`🎬 Generating video (this will take a few minutes)...`);
    // Use a small number of frames for verification (e.g., 24 frames = 1 sec)
    const videoPath = await provider.generateVideo(imageBuffer, prompt, { frames: 24 });
    
    console.log(`✅ Success! Video saved to: ${videoPath}`);
  } catch (error) {
    console.error('❌ Verification failed:', error);
  } finally {
    await provider.close();
  }
}

run();
