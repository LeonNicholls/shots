import 'dotenv/config';
import { ComfyAudioProvider } from '../src/pipeline/providers/comfy-audio-provider';
import fs from 'node:fs/promises';
import path from 'node:path';

async function run() {
  const comfyUrl = process.env.COMFYUI_URL || 'http://localhost:8188';
  const outputPath = './output/test_audio';

  console.log(`🚀 Starting Audio Generation Manual Verification...`);
  console.log(`🔗 ComfyUI URL: ${comfyUrl}`);

  const provider = new ComfyAudioProvider({
    url: comfyUrl,
    output_path: outputPath,
    mmaudio: {
      path: '/home/leon/MMAudio',
      venv_path: '/home/leon/mmaudioenv'
    }
  });

  try {
    // 1. Test Voice Conversion
    console.log(`🎙 Testing Voice Conversion (Chatterbox)...`);
    // Use an existing video and a target voice from the dataset
    const testVideoPath = 'output/test_video/output_F_00011_.mp4'; // From previous step
    const targetVoicePath = 'voices/common_voice_en_28473826.mp3'; // A female voice

    if (await fs.access(testVideoPath).then(() => true).catch(() => false)) {
      const convertedPath = await provider.convertVoice(testVideoPath, targetVoicePath);
      console.log(`  ✅ Voice converted: ${convertedPath}`);
    } else {
      console.warn(`  ⚠️ Skip Voice Conversion: ${testVideoPath} not found.`);
    }

    // 2. Test Ambient Audio Generation
    console.log(`🔊 Testing Ambient Audio Generation (MMAudio)...`);
    const prompt = 'Location is retro 1950s diner. The ambient sounds of clinking dishes, distant conversations, and the gentle hum of a jukebox fill the air.';
    
    if (await fs.access(testVideoPath).then(() => true).catch(() => false)) {
      const ambientPath = await provider.generateAmbientAudio(testVideoPath, prompt);
      console.log(`  ✅ Ambient audio generated: ${ambientPath}`);
    } else {
      console.warn(`  ⚠️ Skip Ambient Audio: ${testVideoPath} not found.`);
    }

  } catch (error) {
    console.error('❌ Verification failed:', error);
  } finally {
    await provider.close();
  }
}

run();
