import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import path from 'node:path';
import { DirectorSequence, DirectorSequenceSchema, DirectorShot, DirectorScene } from '../schemas/director-sequence';
import { RenderManifest, RenderManifestSchema, RenderManifestShot } from '../schemas/render-manifest';
import { hasDirectorSpeakableDialogue } from '../pipeline/director-orchestrator';
import { VaultManager } from '../utils/vault-manager';
import { ShotAssembler } from '../utils/shot-assembler';
import { AudioProvider } from '../types/providers';
import { ComfyAudioProvider } from '../pipeline/providers/comfy-audio-provider';
import { exec } from 'node:child_process';
import { promisify } from 'node:util';

const execAsync = promisify(exec);

export interface DirectorImportManualOptions {
  outputBaseDir: string;
  movieId: string;
  shot: string;
  scene?: string;
  image?: string;
  midImage?: string;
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

export async function directorImportManual(options: DirectorImportManualOptions): Promise<{
  directorSequencePath: string;
  renderManifestPath: string;
  importedImagePath?: string;
  importedMidImagePath?: string;
  importedEndImagePath?: string;
  importedVideoPath?: string;
  assembledShotPath?: string;
}> {
  const dirPath = path.join(options.outputBaseDir, options.movieId, 'director');
  const sequencePath = path.join(dirPath, 'director_sequence.json');
  const manifestPath = path.join(dirPath, 'render_manifest.json');

  let rawSequence: string;
  try {
    rawSequence = await fs.readFile(sequencePath, 'utf-8');
  } catch {
    throw new Error(`Director sequence file not found at ${sequencePath}`);
  }

  const sequence: DirectorSequence = DirectorSequenceSchema.parse(JSON.parse(rawSequence));

  let rawManifest: string;
  try {
    rawManifest = await fs.readFile(manifestPath, 'utf-8');
  } catch {
    throw new Error(`Render manifest not found at ${manifestPath}. Please run "director render" first.`);
  }

  const manifest: RenderManifest = RenderManifestSchema.parse(JSON.parse(rawManifest));

  // Match target scene
  let matchedScene: DirectorScene | undefined;
  if (options.scene) {
    const targetSceneInput = String(options.scene).trim();
    matchedScene = sequence.scenes.find((s: DirectorScene) =>
      s.scene_id === targetSceneInput ||
      s.scene_id === `scene_${targetSceneInput}` ||
      s.scene_id === `scene_0${targetSceneInput}`
    );

    if (!matchedScene) {
      const inputNum = targetSceneInput.match(/\d+/);
      if (inputNum) {
        matchedScene = sequence.scenes.find((s: DirectorScene) => {
          const sNum = s.scene_id.match(/\d+/);
          return sNum && parseInt(sNum[0], 10) === parseInt(inputNum[0], 10);
        });
      }
    }

    if (!matchedScene) {
      throw new Error(`Scene "${options.scene}" not found in director sequence.`);
    }
  }

  const targetShotInput = String(options.shot).trim();
  const numericMatch = targetShotInput.match(/\d+/);
  const inputNumInt = numericMatch ? parseInt(numericMatch[0], 10) : null;

  let matchedShot: DirectorShot | undefined;
  let targetScene: DirectorScene | undefined;

  const scenesToSearch = matchedScene ? [matchedScene] : sequence.scenes;
  for (const sc of scenesToSearch) {
    const s = sc.shots.find((curShot: DirectorShot) => {
      const shotIdNumericMatch = curShot.shot_id.match(/\d+/);
      const currentShotNumInt = shotIdNumericMatch ? parseInt(shotIdNumericMatch[0], 10) : null;

      const isExactMatch =
        curShot.shot_id === targetShotInput ||
        curShot.shot_id === `shot_${targetShotInput}` ||
        curShot.shot_id === `shot_0${targetShotInput}` ||
        curShot.shot_id === `shot_00${targetShotInput}`;

      const isNumericMatch = inputNumInt !== null && currentShotNumInt !== null && inputNumInt === currentShotNumInt;
      return isExactMatch || isNumericMatch;
    });

    if (s) {
      matchedShot = s;
      targetScene = sc;
      break;
    }
  }

  if (!matchedShot || !targetScene) {
    throw new Error(`Shot "${options.shot}" not found in director sequence.`);
  }

  const manifestShot = manifest.shots.find((s: RenderManifestShot) => s.shot_id === matchedShot!.shot_id);
  if (!manifestShot) {
    throw new Error(`Shot "${matchedShot.shot_id}" not found in render manifest.`);
  }

  const vaultManager = new VaultManager(options.outputBaseDir, options.movieId);
  await vaultManager.initialize();

  const shotDir = path.join(dirPath, 'shots', matchedShot.shot_id);
  await fs.mkdir(shotDir, { recursive: true });

  let importedImagePath: string | undefined;
  let importedMidImagePath: string | undefined;
  let importedEndImagePath: string | undefined;
  let importedVideoPath: string | undefined;
  let assembledShotPath: string | undefined;

  // 1. Process manually generated image (start frame)
  if (options.image) {
    const imageBuffer = await fs.readFile(options.image);

    // Save to vault as base_frame.png
    importedImagePath = await vaultManager.saveShotAsset(targetScene.scene_id, matchedShot.shot_id, 'base_frame.png', imageBuffer);

    // Copy to director shot styled_base.png path
    const finalStyledPath = path.join(shotDir, 'styled_base.png');
    await fs.writeFile(finalStyledPath, imageBuffer);
    manifestShot.styled_path = path.relative(dirPath, finalStyledPath);

    // Write manifest metadata in vault
    const styledMeta = {
      shot_id: matchedShot.shot_id,
      model: 'manual-gemini-app',
      timestamp: new Date().toISOString(),
    };
    const vaultShotDir = path.join(vaultManager.getVaultPath(), 'shots', targetScene.scene_id, matchedShot.shot_id);
    await fs.mkdir(vaultShotDir, { recursive: true });
    await fs.writeFile(path.join(vaultShotDir, 'styled.meta.json'), JSON.stringify(styledMeta, null, 2));

    console.log(`🖼  Imported manual start-frame image for ${matchedShot.shot_id} -> ${importedImagePath}`);
  }

  // 1b. Process manually generated mid-frame image
  if (options.midImage) {
    const midImageBuffer = await fs.readFile(options.midImage);

    // Save to vault as mid_frame.png
    importedMidImagePath = await vaultManager.saveShotAsset(targetScene.scene_id, matchedShot.shot_id, 'mid_frame.png', midImageBuffer);

    // Copy to director shot styled_mid.png path
    const finalStyledMidPath = path.join(shotDir, 'styled_mid.png');
    await fs.writeFile(finalStyledMidPath, midImageBuffer);
    manifestShot.styled_mid_path = path.relative(dirPath, finalStyledMidPath);

    console.log(`🖼  Imported manual mid-frame image for ${matchedShot.shot_id} -> ${importedMidImagePath}`);
  }

  // 1c. Process manually generated end-frame image
  if (options.endImage) {
    const endImageBuffer = await fs.readFile(options.endImage);

    // Save to vault as end_frame.png
    importedEndImagePath = await vaultManager.saveShotAsset(targetScene.scene_id, matchedShot.shot_id, 'end_frame.png', endImageBuffer);

    // Copy to director shot styled_end.png path
    const finalStyledEndPath = path.join(shotDir, 'styled_end.png');
    await fs.writeFile(finalStyledEndPath, endImageBuffer);
    manifestShot.styled_end_path = path.relative(dirPath, finalStyledEndPath);

    console.log(`🖼  Imported manual end-frame image for ${matchedShot.shot_id} -> ${importedEndImagePath}`);
  }

  // 2. Process manually generated video
  if (options.video) {
    const videoBuffer = await fs.readFile(options.video);

    const videoExt = path.extname(options.video) || '.mp4';
    const videoFilename = `manual_${Date.now()}${videoExt}`;
    importedVideoPath = await vaultManager.saveShotAsset(targetScene.scene_id, matchedShot.shot_id, videoFilename, videoBuffer);

    // Copy to director shot video.mp4 path
    const finalVideoPath = path.join(shotDir, 'video.mp4');
    await fs.writeFile(finalVideoPath, videoBuffer);
    manifestShot.video_path = path.relative(dirPath, finalVideoPath);

    // Invalidate cached audio tracks
    manifestShot.voice_audio_path = null;
    manifestShot.ambient_audio_path = null;

    console.log(`🎥 Imported manual video for ${matchedShot.shot_id} -> ${importedVideoPath}`);
  }

  // Save intermediate manifest
  await fs.writeFile(manifestPath, JSON.stringify(manifest, null, 2), 'utf-8');
  await fs.writeFile(sequencePath, JSON.stringify(sequence, null, 2), 'utf-8');

  // 3. Downstream Audio Generation & Shot Assembly
  if (options.resume) {
    let audioProvider = options.audioProvider;
    let createdAudioProvider = false;

    if (!audioProvider && (process.env.NODE_ENV !== 'test' && process.env.VITEST !== 'true')) {
      const comfyUrl = options.comfyUrl || 'http://localhost:8188';
      audioProvider = new ComfyAudioProvider({
        url: comfyUrl,
        output_path: path.join(dirPath, 'comfy_assets'),
      });
      createdAudioProvider = true;
    }

    try {
      const shotAssembler = new ShotAssembler();

      if (manifestShot.video_path) {
        const videoFullPath = path.join(dirPath, manifestShot.video_path);

        // 3a. Voice Generation / Voice Conversion
        const char = matchedShot.dialogue
          ? sequence.characters.find(c => c.id === matchedShot.dialogue?.speaker_id)
          : null;

        if (hasDirectorSpeakableDialogue(matchedShot.dialogue) && audioProvider && char?.voice_ref_wav) {
          let tempVoicePath: string;
          const videoHasAudio = await hasAudioStream(videoFullPath);

          if (videoHasAudio && !options.useTts) {
            console.log(`🎙  Found audio stream in video. Running voice conversion (Chatterbox)...`);
            try {
              tempVoicePath = await audioProvider.convertVoice(videoFullPath, char.voice_ref_wav);
            } catch (e) {
              console.warn(`⚠️ Voice conversion failed (${(e as Error).message}). Falling back to TTS...`);
              tempVoicePath = await audioProvider.generateSpeech(matchedShot.dialogue!.text, char.voice_ref_wav);
            }
          } else {
            console.log(`🎙  Generating speech via TTS...`);
            try {
              const ttsBuf = await audioProvider.generateTTS(matchedShot.dialogue!.text, char.voice_ref_wav);
              tempVoicePath = path.join(shotDir, 'speech.mp3');
              await fs.writeFile(tempVoicePath, ttsBuf);
            } catch {
              tempVoicePath = await audioProvider.generateSpeech(matchedShot.dialogue!.text, char.voice_ref_wav);
            }
          }

          const finalVoicePath = path.join(shotDir, path.basename(tempVoicePath));
          if (tempVoicePath !== finalVoicePath) {
            try {
              await fs.rename(tempVoicePath, finalVoicePath);
            } catch {
              await fs.copyFile(tempVoicePath, finalVoicePath);
            }
          }
          manifestShot.voice_audio_path = path.relative(dirPath, finalVoicePath);
          console.log(`✅ Voice audio generated -> ${finalVoicePath}`);
        }

        // 3b. Ambient Audio Generation
        if (audioProvider && !options.skipAmbient) {
          const loc = sequence.locations?.find(l => l.id === targetScene!.location_id);
          const locDetails = loc ? loc.location_prompt : '';
          const ambientPrompt = `Natural background ambiance, room tone, and subtle foley for: ${targetScene!.location_id}. ${locDetails}. Pure environmental sounds, no voices, no talking, no speech, no music.`;

          console.log(`🔊 Generating ambient audio (MMAudio)...`);
          try {
            const tempAmbientPath = await audioProvider.generateAmbientAudio(
              videoFullPath,
              ambientPrompt,
              'talking, speaking, voices, voice, speech, narration, monologue, whispering, vocal, singing'
            );

            const finalAmbientPath = path.join(shotDir, path.basename(tempAmbientPath));
            if (tempAmbientPath !== finalAmbientPath) {
              try {
                await fs.rename(tempAmbientPath, finalAmbientPath);
              } catch {
                await fs.copyFile(tempAmbientPath, finalAmbientPath);
              }
            }
            manifestShot.ambient_audio_path = path.relative(dirPath, finalAmbientPath);
            console.log(`✅ Ambient audio generated -> ${finalAmbientPath}`);
          } catch (e) {
            console.warn(`⚠️ Ambient audio generation failed: ${(e as Error).message}`);
          }
        }

        // 3c. Assemble Final Shot Video
        const finalShotVideoPath = path.join(shotDir, 'final_shot.mp4');
        console.log(`⚙️ Assembling final shot video for ${matchedShot.shot_id}...`);
        assembledShotPath = await shotAssembler.assembleShot(videoFullPath, {
          outputPath: finalShotVideoPath,
          voiceAudioPath: manifestShot.voice_audio_path ? path.join(dirPath, manifestShot.voice_audio_path) : undefined,
          ambientAudioPath: manifestShot.ambient_audio_path && !options.skipAmbient ? path.join(dirPath, manifestShot.ambient_audio_path) : undefined,
          skipAmbient: options.skipAmbient,
        });
        manifestShot.assembled_path = path.relative(dirPath, finalShotVideoPath);
        console.log(`✅ Assembled final shot video -> ${assembledShotPath}`);

        // Save updated manifest
        await fs.writeFile(manifestPath, JSON.stringify(manifest, null, 2), 'utf-8');

        // Check if all shots are assembled for final movie concatenation
        const allAssembled = manifest.shots.every(s => s.assembled_path && fsSync.existsSync(path.join(dirPath, s.assembled_path)));
        if (allAssembled) {
          const finalMoviePath = path.join(dirPath, 'final_movie.mp4');
          const concatListPath = path.join(dirPath, 'concat_list_final.txt');
          const concatContent = manifest.shots.map(s => `file '${path.resolve(path.join(dirPath, s.assembled_path!))}'`).join('\n');
          await fs.writeFile(concatListPath, concatContent);
          const concatCmd = `ffmpeg -y -f concat -safe 0 -i "${concatListPath}" -c:v libx264 -pix_fmt yuv420p -r 24 -c:a aac -ar 48000 -ac 2 -b:a 192k "${finalMoviePath}"`;
          try {
            await execAsync(concatCmd);
            console.log(`✅ Final movie assembly complete: ${finalMoviePath}`);
          } catch (e) {
            console.warn(`⚠️ Final movie concatenation failed: ${(e as Error).message}`);
          }
        }
      } else if (manifestShot.styled_path) {
        // Assemble Storyboard Shot from styled frame
        const styledStartFullPath = path.join(dirPath, manifestShot.styled_path);
        const isStatic = (matchedShot.camera_movement || '').trim().toLowerCase() === 'static';
        const styledEndFullPath = (!isStatic && manifestShot.styled_end_path)
          ? path.join(dirPath, manifestShot.styled_end_path)
          : undefined;

        // Dialogue TTS
        let voiceAudioPath: string | undefined = undefined;
        if (hasDirectorSpeakableDialogue(matchedShot.dialogue) && audioProvider) {
          try {
            const char = sequence.characters.find(c => c.id === matchedShot!.dialogue!.speaker_id);
            const voiceRef = char?.voice_ref_wav || 'voices/common_voice_en_20320350.mp3';
            const ttsBuf = await audioProvider.generateTTS(matchedShot.dialogue!.text, voiceRef);
            const voicePath = path.join(shotDir, 'speech.mp3');
            await fs.writeFile(voicePath, ttsBuf);
            manifestShot.voice_audio_path = path.relative(dirPath, voicePath);
            voiceAudioPath = voicePath;
          } catch (e) {
            console.warn(`  ⚠️ TTS generation failed for ${matchedShot.shot_id}:`, e);
          }
        }

        const storyboardShotPath = path.join(shotDir, 'storyboard_shot.mp4');
        console.log(`🎞 Assembling storyboard shot for ${matchedShot.shot_id}...`);
        assembledShotPath = await shotAssembler.assembleStoryboardShot(styledStartFullPath, {
          outputPath: storyboardShotPath,
          voiceAudioPath,
          durationSeconds: matchedShot.target_duration_seconds || 3.0,
          skipAmbient: true,
          endFramePath: styledEndFullPath,
        });
        manifestShot.assembled_path = path.relative(dirPath, storyboardShotPath);
        console.log(`✅ Assembled storyboard shot -> ${assembledShotPath}`);

        // Save updated manifest
        await fs.writeFile(manifestPath, JSON.stringify(manifest, null, 2), 'utf-8');

        // Check if all shots are assembled for storyboard concatenation
        const allAssembled = manifest.shots.every(s => s.assembled_path && fsSync.existsSync(path.join(dirPath, s.assembled_path)));
        if (allAssembled) {
          const storyboardPath = path.join(dirPath, 'storyboard.mp4');
          const concatListPath = path.join(dirPath, 'concat_list.txt');
          const concatContent = manifest.shots.map(s => `file '${path.resolve(path.join(dirPath, s.assembled_path!))}'`).join('\n');
          await fs.writeFile(concatListPath, concatContent);
          const concatCmd = `ffmpeg -y -f concat -safe 0 -i "${concatListPath}" -c:v libx264 -pix_fmt yuv420p -r 24 -c:a aac -ar 48000 -ac 2 -b:a 192k "${storyboardPath}"`;
          try {
            await execAsync(concatCmd);
            console.log(`✅ Storyboard assembly complete: ${storyboardPath}`);
          } catch (e) {
            console.warn(`⚠️ Storyboard concatenation failed: ${(e as Error).message}`);
          }
        }
      }
    } finally {
      if (createdAudioProvider && audioProvider) {
        await audioProvider.close();
      }
    }
  }

  // Save final manifest
  await fs.writeFile(manifestPath, JSON.stringify(manifest, null, 2), 'utf-8');

  return {
    directorSequencePath: sequencePath,
    renderManifestPath: manifestPath,
    importedImagePath,
    importedMidImagePath,
    importedEndImagePath,
    importedVideoPath,
    assembledShotPath,
  };
}
