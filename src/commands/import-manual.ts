import fs from 'node:fs/promises';
import path from 'node:path';
import { MovieSequence, MovieScene, MovieShot } from '../schemas/movie-document';
import { VaultManager } from '../utils/vault-manager';
import { ShotAssembler } from '../utils/shot-assembler';
import { AudioProvider } from '../types/providers';
import { ComfyAudioProvider } from '../pipeline/providers/comfy-audio-provider';
import { exec } from 'node:child_process';
import { promisify } from 'node:util';

const execAsync = promisify(exec);

export interface ImportManualOptions {
  outputBaseDir: string;
  movieId: string;
  scene: string;
  shot: string;
  image?: string;
  endImage?: string;
  video?: string;
  resume?: boolean;
  audioProvider?: AudioProvider;
  comfyUrl?: string;
  skipAmbient?: boolean;
  useTts?: boolean;
}

/**
 * Checks if a video file has an audio stream.
 */
async function hasAudioStream(filePath: string): Promise<boolean> {
  try {
    const { stdout } = await execAsync(`ffprobe -v error -select_streams a -show_entries stream=codec_type -of csv=p=0 "${filePath}"`);
    return stdout.trim().length > 0;
  } catch {
    return false;
  }
}

/**
 * Helper to check if a shot has speakable dialogue text.
 */
function hasSpeakableDialogue(shot: MovieShot): boolean {
  if (!shot.dialogue?.text) return false;
  const stripped = shot.dialogue.text
    .replace(/\(.*?\)/g, '')
    .replace(/[^\p{L}\p{N}]/gu, '');
  return stripped.length > 0;
}

export async function importManual(options: ImportManualOptions): Promise<{
  movieSequencePath: string;
  importedImagePath?: string;
  importedVideoPath?: string;
  assembledShotPath?: string;
}> {
  const movieDir = path.join(options.outputBaseDir, options.movieId);
  const sequencePath = path.join(movieDir, 'movie_sequence.json');

  let rawSequence: string;
  try {
    rawSequence = await fs.readFile(sequencePath, 'utf-8');
  } catch {
    throw new Error(`Movie sequence file not found at ${sequencePath}`);
  }

  const sequence: MovieSequence = JSON.parse(rawSequence);

  // Match target scene
  const targetSceneNum = String(options.scene);
  const scene = sequence.scenes.find((s: MovieScene) =>
    s.scene_id === targetSceneNum ||
    s.scene_id === `scene_${targetSceneNum}` ||
    s.scene_id === `scene_0${targetSceneNum}`
  );

  if (!scene) {
    throw new Error(`Scene "${targetSceneNum}" not found in movie sequence.`);
  }

  const targetShotInput = String(options.shot).trim();
  const numericMatch = targetShotInput.match(/\d+/);
  const inputNumInt = numericMatch ? parseInt(numericMatch[0], 10) : null;

  const shot = scene.shots.find((s: MovieShot) => {
    const shotIdNumericMatch = s.shot_id.match(/\d+/);
    const currentShotNumInt = shotIdNumericMatch ? parseInt(shotIdNumericMatch[0], 10) : null;

    const isExactMatch =
      s.shot_id === targetShotInput ||
      s.shot_id === `shot_${targetShotInput}` ||
      s.shot_id === `shot_0${targetShotInput}` ||
      s.shot_id === `shot_00${targetShotInput}`;

    const isNumericMatch = inputNumInt !== null && currentShotNumInt !== null && inputNumInt === currentShotNumInt;
    return isExactMatch || isNumericMatch;
  });

  if (!shot) {
    throw new Error(`Shot "${targetShotNum}" not found in Scene "${scene.scene_id}".`);
  }

  const vaultManager = new VaultManager(options.outputBaseDir, options.movieId);
  await vaultManager.initialize();

  let importedImagePath: string | undefined;
  let importedEndImagePath: string | undefined;
  let importedVideoPath: string | undefined;
  let assembledShotPath: string | undefined;

  // 1. Process manually generated image (start frame)
  if (options.image) {
    const imageBuffer = await fs.readFile(options.image);

    // Save to vault as base_frame.png
    importedImagePath = await vaultManager.saveShotAsset(scene.scene_id, shot.shot_id, 'base_frame.png', imageBuffer);
    shot.base_frame_path = path.resolve(importedImagePath);

    // Also copy to styled shot base.png path
    const finalShotDir = path.join(movieDir, 'shots', shot.shot_id);
    await fs.mkdir(finalShotDir, { recursive: true });
    await fs.writeFile(path.join(finalShotDir, 'base.png'), imageBuffer);

    // Write manifest metadata
    const manifest = {
      shot_id: shot.shot_id,
      model: 'manual-gemini-app',
      timestamp: new Date().toISOString()
    };
    const vaultShotDir = path.join(vaultManager.getVaultPath(), 'shots', scene.scene_id, shot.shot_id);
    await fs.writeFile(path.join(vaultShotDir, 'styled.meta.json'), JSON.stringify(manifest, null, 2));

    console.log(`🖼  Imported manual start-frame image for ${scene.scene_id}/${shot.shot_id} -> ${importedImagePath}`);
  }

  // 1b. Process manually generated end-frame image
  if (options.endImage) {
    const endImageBuffer = await fs.readFile(options.endImage);

    // Save to vault as end_frame.png
    importedEndImagePath = await vaultManager.saveShotAsset(scene.scene_id, shot.shot_id, 'end_frame.png', endImageBuffer);
    shot.end_frame_path = path.resolve(importedEndImagePath);

    // Also copy to styled shot base_end.png path
    const finalShotDir = path.join(movieDir, 'shots', shot.shot_id);
    await fs.mkdir(finalShotDir, { recursive: true });
    await fs.writeFile(path.join(finalShotDir, 'base_end.png'), endImageBuffer);

    console.log(`🖼  Imported manual end-frame image for ${scene.scene_id}/${shot.shot_id} -> ${importedEndImagePath}`);
  }

  // 2. Process manually generated video
  if (options.video) {
    const videoBuffer = await fs.readFile(options.video);

    const videoExt = path.extname(options.video) || '.mp4';
    const videoFilename = `manual_${Date.now()}${videoExt}`;
    importedVideoPath = await vaultManager.saveShotAsset(scene.scene_id, shot.shot_id, videoFilename, videoBuffer);

    shot.raw_video_path = path.resolve(importedVideoPath);

    // Invalidate cached audio tracks so downstream assembly re-evaluates audio
    shot.voice_audio_path = undefined;
    shot.ambient_audio_path = undefined;

    console.log(`🎥 Imported manual video for ${scene.scene_id}/${shot.shot_id} -> ${importedVideoPath}`);
  }

  // Record generation model in shot metadata
  if (!shot.generation) {
    shot.generation = {};
  }
  shot.generation.model = 'manual-gemini-app';

  // Save updated movie_sequence.json
  await fs.writeFile(sequencePath, JSON.stringify(sequence, null, 2), 'utf-8');
  console.log(`💾 Updated ${sequencePath}`);

  // 3. Downstream Audio Generation & Shot Assembly
  if (options.resume) {
    const shotDir = path.join(vaultManager.getVaultPath(), 'shots', scene.scene_id, shot.shot_id);
    let audioProvider = options.audioProvider;
    let createdAudioProvider = false;

    if (!audioProvider && (process.env.NODE_ENV !== 'test' && process.env.VITEST !== 'true')) {
      const comfyUrl = options.comfyUrl || 'http://localhost:8188';
      audioProvider = new ComfyAudioProvider({
        url: comfyUrl,
        output_path: path.join(movieDir, 'vault', 'audio')
      });
      createdAudioProvider = true;
    }

    try {
      // 3a. Voice Generation / Voice Conversion
      const char = shot.dialogue ? sequence.characters.find(c => c.id === shot.dialogue?.speaker_id) : null;

      if (shot.raw_video_path && hasSpeakableDialogue(shot) && audioProvider && char?.voice_ref_wav) {
        let tempVoicePath: string;
        const videoHasAudio = await hasAudioStream(shot.raw_video_path);

        if (videoHasAudio && !options.useTts) {
          console.log(`🎙  Found audio stream in video. Running voice conversion (Chatterbox)...`);
          try {
            tempVoicePath = await audioProvider.convertVoice(shot.raw_video_path, char.voice_ref_wav);
          } catch (e) {
            console.warn(`⚠️ Voice conversion failed (${(e as Error).message}). Falling back to TTS...`);
            tempVoicePath = await audioProvider.generateSpeech(shot.dialogue!.text, char.voice_ref_wav);
          }
        } else {
          console.log(`🎙  Generating speech via TTS (Kokoro)...`);
          tempVoicePath = await audioProvider.generateSpeech(shot.dialogue!.text, char.voice_ref_wav);
        }

        const finalVoicePath = path.join(shotDir, path.basename(tempVoicePath));
        await fs.mkdir(shotDir, { recursive: true });
        try {
          await fs.rename(tempVoicePath, finalVoicePath);
        } catch {
          await fs.copyFile(tempVoicePath, finalVoicePath);
        }
        shot.voice_audio_path = path.resolve(finalVoicePath);
        console.log(`✅ Voice audio generated -> ${shot.voice_audio_path}`);
      }

      // 3b. Ambient Audio Generation
      if (shot.raw_video_path && audioProvider && !options.skipAmbient) {
        const loc = sequence.locations?.find(l => l.id === scene.location_id);
        const locDetails = loc ? loc.location_prompt : '';
        const ambientPrompt = `Natural background ambiance, room tone, and subtle foley for: ${scene.location_id}. ${locDetails}. Pure environmental sounds, no voices, no talking, no speech, no music.`;

        console.log(`🔊 Generating ambient audio (MMAudio)...`);
        try {
          const tempAmbientPath = await audioProvider.generateAmbientAudio(
            shot.raw_video_path,
            ambientPrompt,
            'talking, speaking, voices, voice, speech, narration, monologue, whispering, vocal, singing'
          );

          const finalAmbientPath = path.join(shotDir, path.basename(tempAmbientPath));
          await fs.mkdir(shotDir, { recursive: true });
          try {
            await fs.rename(tempAmbientPath, finalAmbientPath);
          } catch {
            await fs.copyFile(tempAmbientPath, finalAmbientPath);
          }
          shot.ambient_audio_path = path.resolve(finalAmbientPath);
          console.log(`✅ Ambient audio generated -> ${shot.ambient_audio_path}`);
        } catch (e) {
          console.warn(`⚠️ Ambient audio generation failed: ${(e as Error).message}`);
        }
      }

      // Save sequence again with audio paths updated
      await fs.writeFile(sequencePath, JSON.stringify(sequence, null, 2), 'utf-8');

      // 3c. Assemble Shot
      const shotAssembler = new ShotAssembler();

      if (shot.raw_video_path) {
        const finalShotPath = path.join(movieDir, 'scenes', scene.scene_id, `final_${shot.shot_id}.mp4`);
        console.log(`⚙️ Assembling final shot video for ${shot.shot_id}...`);
        assembledShotPath = await shotAssembler.assembleShot(shot.raw_video_path, {
          outputPath: finalShotPath,
          voiceAudioPath: shot.voice_audio_path,
          ambientAudioPath: options.skipAmbient ? undefined : shot.ambient_audio_path,
          skipAmbient: options.skipAmbient
        });
        console.log(`✅ Assembled shot video -> ${assembledShotPath}`);
      } else if (shot.base_frame_path) {
        const finalShotPath = path.join(movieDir, 'scenes', scene.scene_id, `final_${shot.shot_id}.mp4`);
        console.log(`🎞 Assembling storyboard shot for ${shot.shot_id}...`);
        assembledShotPath = await shotAssembler.assembleStoryboardShot(shot.base_frame_path, {
          outputPath: finalShotPath,
          voiceAudioPath: shot.voice_audio_path,
          ambientAudioPath: options.skipAmbient ? undefined : shot.ambient_audio_path,
          skipAmbient: options.skipAmbient,
          durationSeconds: shot.target_duration_seconds || 5,
          endFramePath: shot.end_frame_path
        });
        console.log(`✅ Assembled storyboard video -> ${assembledShotPath}`);
      }
    } finally {
      if (createdAudioProvider && audioProvider) {
        await audioProvider.close();
      }
    }
  }

  return {
    movieSequencePath: sequencePath,
    importedImagePath,
    importedVideoPath,
    assembledShotPath
  };
}
