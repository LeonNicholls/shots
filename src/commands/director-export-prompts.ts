import fs from 'node:fs/promises';
import path from 'node:path';
import { DirectorSequence, DirectorSequenceSchema, DirectorShot, DirectorScene } from '../schemas/director-sequence';
import { RenderManifest, RenderManifestSchema, RenderManifestShot } from '../schemas/render-manifest';
import { buildMannequinStepPrompts } from '../utils/prompt-extractor';
import {
  buildDirectorVideoPrompt,
  hasDirectorSpeakableDialogue,
  DirectorOrchestrator,
  filterVisibleCharactersInFrame,
} from '../pipeline/director-orchestrator';
import { PromptOptimizer } from '../pipeline/prompt-optimizer';
import { GeminiLLMProvider } from '../pipeline/providers/gemini-llm-provider';
import { ImageModel } from '../types/image-model';
import { VideoModel, supportsThreeFrameVideo } from '../types/video-model';
import { VaultManager } from '../utils/vault-manager';
import { resolveShotFovDeg, cameraMovementToPhysicalSpeed } from '../utils/optics';

export interface DirectorExportPromptsOptions {
  outputBaseDir: string;
  movieId: string;
  scene?: string;
  shot?: string;
  imageModel?: ImageModel;
  videoModel?: VideoModel;
  silentVideoModel?: VideoModel;
  optimizePrompts?: boolean;
  promptOptimizer?: PromptOptimizer;
}

export async function directorExportPrompts(options: DirectorExportPromptsOptions): Promise<string[]> {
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
    throw new Error(`Render manifest not found at ${manifestPath}. Please run "director render" before exporting prompts.`);
  }

  const manifest: RenderManifest = RenderManifestSchema.parse(JSON.parse(rawManifest));
  const exportedDirs: string[] = [];

  // Initialize prompt optimizer if requested
  let promptOptimizer = options.promptOptimizer;
  if (!promptOptimizer && options.optimizePrompts !== false && process.env.GEMINI_API_KEY) {
    const llm = new GeminiLLMProvider(process.env.GEMINI_API_KEY);
    promptOptimizer = new PromptOptimizer(llm, { enabled: true });
  }

  const movieDir = path.join(options.outputBaseDir, options.movieId);

  for (const scene of sequence.scenes) {
    if (options.scene) {
      const sceneInput = String(options.scene).trim();
      const isExactMatch =
        scene.scene_id === sceneInput ||
        scene.scene_id === `scene_${sceneInput}` ||
        scene.scene_id === `scene_0${sceneInput}`;

      const inputNum = sceneInput.match(/\d+/);
      const sceneNum = scene.scene_id.match(/\d+/);
      const isNumericMatch = inputNum && sceneNum && parseInt(inputNum[0], 10) === parseInt(sceneNum[0], 10);

      if (!isExactMatch && !isNumericMatch) {
        continue;
      }
    }

    for (const shot of scene.shots) {
      if (options.shot) {
        const shotInput = String(options.shot).trim();
        const numericMatch = shotInput.match(/\d+/);
        const inputNumInt = numericMatch ? parseInt(numericMatch[0], 10) : null;

        const shotIdNumericMatch = shot.shot_id.match(/\d+/);
        const currentShotNumInt = shotIdNumericMatch ? parseInt(shotIdNumericMatch[0], 10) : null;

        const isExactMatch =
          shot.shot_id === shotInput ||
          shot.shot_id === `shot_${shotInput}` ||
          shot.shot_id === `shot_0${shotInput}` ||
          shot.shot_id === `shot_00${shotInput}`;

        const isNumericMatch = inputNumInt !== null && currentShotNumInt !== null && inputNumInt === currentShotNumInt;

        if (!isExactMatch && !isNumericMatch) {
          continue;
        }
      }

      const manifestShot = manifest.shots.find(s => s.shot_id === shot.shot_id);
      if (!manifestShot) {
        console.warn(`⚠️ Shot "${shot.shot_id}" not found in render manifest, skipping.`);
        continue;
      }

      const manualShotDir = path.join(dirPath, 'manual', shot.shot_id);
      await fs.mkdir(manualShotDir, { recursive: true });

      // Clean up any stale prompt files from earlier versions
      await fs.unlink(path.join(manualShotDir, 'image_prompt.txt')).catch(() => {});
      await fs.unlink(path.join(manualShotDir, 'image_prompt_end.txt')).catch(() => {});
      await fs.unlink(path.join(manualShotDir, 'image_prompt_direct.txt')).catch(() => {});
      await fs.unlink(path.join(manualShotDir, 'image_prompt_end_direct.txt')).catch(() => {});

      // 1. Load Blender metadata (start frame, optional mid frame, and optional end frame)
      let shotMeta: any = null;
      let shotMetaMid: any = null;
      let shotMetaEnd: any = null;

      try {
        const metaPath = path.join(dirPath, manifestShot.metadata_path);
        const metaRaw = await fs.readFile(metaPath, 'utf-8');
        shotMeta = JSON.parse(metaRaw);
      } catch {
        // metadata.json not found or optional
      }

      const isStatic = (shot.camera_movement || '').trim().toLowerCase() === 'static';
      if (!isStatic && manifestShot.metadata_mid_path) {
        try {
          const metaMidPath = path.join(dirPath, manifestShot.metadata_mid_path);
          const metaMidRaw = await fs.readFile(metaMidPath, 'utf-8');
          shotMetaMid = JSON.parse(metaMidRaw);
        } catch {
          // metadata_mid.json not found
        }
      }
      if (!isStatic && manifestShot.metadata_end_path) {
        try {
          const metaEndPath = path.join(dirPath, manifestShot.metadata_end_path);
          const metaEndRaw = await fs.readFile(metaEndPath, 'utf-8');
          shotMetaEnd = JSON.parse(metaEndRaw);
        } catch {
          // metadata_end.json not found
        }
      }

      // Determine if location reference exists
      const hasLocationRef = !!(manifest.location_ref_path || manifest.location_ref_realistic_path);
      const locRefFilename = 'location_ref_realistic.png';

      // 2. Build & write start-frame prompts
      const mannequinSteps = buildMannequinStepPrompts(
        shot,
        scene,
        sequence,
        shotMeta,
        hasLocationRef ? locRefFilename : undefined
      );

      const charactersInFrame = filterVisibleCharactersInFrame(shotMeta?.characters_in_frame, shot.shot_type);
      let filteredPostures = shot.character_postures;
      if (Array.isArray(charactersInFrame)) {
        const visibleIds = new Set(charactersInFrame.map((c: any) => c.character_id));
        filteredPostures = {};
        if (shot.character_postures) {
          for (const [charId, pos] of Object.entries(shot.character_postures)) {
            if (visibleIds.has(charId)) {
              filteredPostures[charId] = pos;
            }
          }
        }
      }

      const hasSpeakableDialogue = hasDirectorSpeakableDialogue(shot.dialogue);
      const hasMidFrame = !isStatic && !!manifestShot.beauty_mid_path;
      const hasEndFrame = !isStatic && !!manifestShot.beauty_end_path;
      const hasCharacterMovement =
        !isStatic ||
        hasMidFrame ||
        hasEndFrame ||
        Boolean(shot.end_beat && shot.end_beat !== shot.beat);
      const effectiveVideoModel =
        !hasSpeakableDialogue && !hasCharacterMovement && options.silentVideoModel
          ? options.silentVideoModel
          : options.videoModel;
      const useMidFrameForVideo =
        hasMidFrame &&
        hasEndFrame &&
        supportsThreeFrameVideo(effectiveVideoModel || VideoModel.VEO_3_1_FAST);
      let videoPrompt = buildDirectorVideoPrompt(shot, scene, sequence, {
        videoModel: effectiveVideoModel,
        hasMidFrame: useMidFrameForVideo,
        hasEndFrame,
        charactersInFrame,
        propsInFrame: shotMeta?.props_in_frame,
        cameraBackdrop: shotMeta?.camera_backdrop,
      });

      if (promptOptimizer) {
        for (const step of mannequinSteps) {
          step.prompt = await promptOptimizer.optimizeImagePrompt(
            step.prompt,
            options.imageModel || ImageModel.NANO_BANANA_3,
            { aspectRatio: '16:9', resolution: '1K', palette: sequence.metadata?.global_style }
          );
        }

        const isSpeakerInFrame = shot.dialogue?.speaker_id
          ? (Array.isArray(charactersInFrame) ? charactersInFrame.some((c: any) => c.character_id === shot.dialogue?.speaker_id) : true)
          : undefined;

        const fovDeg = resolveShotFovDeg(shot.lens_mm, shot.shot_type);
        const speedInfo = cameraMovementToPhysicalSpeed(shot.camera_movement);

        videoPrompt = await promptOptimizer.optimizeVideoPrompt(
          videoPrompt,
          effectiveVideoModel || VideoModel.VEO_3_1_FAST,
          {
            aspectRatio: '16:9',
            durationSeconds: shot.target_duration_seconds,
            hasStartFrame: true,
            hasMidFrame: useMidFrameForVideo,
            hasEndFrame,
            hasDialogue: hasSpeakableDialogue,
            speakerId: shot.dialogue?.speaker_id,
            dialogueText: shot.dialogue?.text,
            dialogueEmotion: shot.dialogue?.emotion,
            isSpeakerInFrame,
            cameraMovement: shot.camera_movement,
            shotType: shot.shot_type,
            fovDegrees: fovDeg,
            cameraSpeedKmh: speedInfo.speedKmh,
            characterPostures: filteredPostures,
            cameraBackdrop: shotMeta?.camera_backdrop,
            propsInFrame: shotMeta?.props_in_frame,
          }
        );
      }

      await fs.writeFile(path.join(manualShotDir, 'video_prompt.txt'), videoPrompt, 'utf-8');

      // Write multi-turn mannequin editing step prompts for start frame
      for (const step of mannequinSteps) {
        await fs.writeFile(path.join(manualShotDir, step.filename), step.prompt, 'utf-8');
      }

      // 2b. Build & write mid-frame prompts if moving shot with mid frame
      let midMannequinSteps: any[] = [];
      if (hasMidFrame) {
        midMannequinSteps = buildMannequinStepPrompts(
          shot,
          scene,
          sequence,
          shotMetaMid,
          hasLocationRef ? locRefFilename : undefined
        );

        if (promptOptimizer) {
          for (const step of midMannequinSteps) {
            step.prompt = await promptOptimizer.optimizeImagePrompt(
              step.prompt,
              options.imageModel || ImageModel.NANO_BANANA_3,
              { aspectRatio: '16:9', resolution: '1K', palette: sequence.metadata?.global_style }
            );
          }
        }

        for (const step of midMannequinSteps) {
          const midFilename = step.filename.replace(/^image_prompt_step_/, 'image_prompt_mid_step_');
          const midPrompt = step.prompt
            .replace(/beauty\.png/g, 'beauty_mid.png')
            .replace(/image_1/g, 'image_1 (beauty_mid.png)');
          await fs.writeFile(path.join(manualShotDir, midFilename), midPrompt, 'utf-8');
        }
      }

      // 2c. Build & write end-frame prompts if moving shot with end frame
      let endMannequinSteps: any[] = [];
      if (hasEndFrame) {
        endMannequinSteps = buildMannequinStepPrompts(
          shot,
          scene,
          sequence,
          shotMetaEnd,
          hasLocationRef ? locRefFilename : undefined
        );

        if (promptOptimizer) {
          for (const step of endMannequinSteps) {
            step.prompt = await promptOptimizer.optimizeImagePrompt(
              step.prompt,
              options.imageModel || ImageModel.NANO_BANANA_3,
              { aspectRatio: '16:9', resolution: '1K', palette: sequence.metadata?.global_style }
            );
          }
        }

        for (const step of endMannequinSteps) {
          const endFilename = step.filename.replace(/^image_prompt_step_/, 'image_prompt_end_step_');
          const endPrompt = step.prompt
            .replace(/beauty\.png/g, 'beauty_end.png')
            .replace(/image_1/g, 'image_1 (beauty_end.png)');
          await fs.writeFile(path.join(manualShotDir, endFilename), endPrompt, 'utf-8');
        }
      }

      // 3. Copy reference images from Blender renders
      const filesToCopy: Array<{ src: string; dest: string }> = [
        { src: path.join(dirPath, manifestShot.beauty_path), dest: 'beauty.png' },
        { src: path.join(dirPath, manifestShot.depth_path), dest: 'depth.png' },
      ];

      if (manifest.location_ref_realistic_path) {
        filesToCopy.push({ src: path.join(dirPath, manifest.location_ref_realistic_path), dest: 'location_ref_realistic.png' });
      } else if (manifest.location_ref_path) {
        filesToCopy.push({ src: path.join(dirPath, manifest.location_ref_path), dest: 'location_ref_realistic.png' });
      }

      if (manifestShot.id_pass_path) {
        filesToCopy.push({ src: path.join(dirPath, manifestShot.id_pass_path), dest: 'id_pass.png' });
      }
      if (manifestShot.metadata_path) {
        filesToCopy.push({ src: path.join(dirPath, manifestShot.metadata_path), dest: 'metadata.json' });
      }

      if (hasMidFrame) {
        if (manifestShot.beauty_mid_path) {
          filesToCopy.push({ src: path.join(dirPath, manifestShot.beauty_mid_path), dest: 'beauty_mid.png' });
        }
        if (manifestShot.depth_mid_path) {
          filesToCopy.push({ src: path.join(dirPath, manifestShot.depth_mid_path), dest: 'depth_mid.png' });
        }
        if (manifestShot.id_pass_mid_path) {
          filesToCopy.push({ src: path.join(dirPath, manifestShot.id_pass_mid_path), dest: 'id_pass_mid.png' });
        }
        if (manifestShot.metadata_mid_path) {
          filesToCopy.push({ src: path.join(dirPath, manifestShot.metadata_mid_path), dest: 'metadata_mid.json' });
        }
      }

      if (hasEndFrame) {
        if (manifestShot.beauty_end_path) {
          filesToCopy.push({ src: path.join(dirPath, manifestShot.beauty_end_path), dest: 'beauty_end.png' });
        }
        if (manifestShot.depth_end_path) {
          filesToCopy.push({ src: path.join(dirPath, manifestShot.depth_end_path), dest: 'depth_end.png' });
        }
        if (manifestShot.id_pass_end_path) {
          filesToCopy.push({ src: path.join(dirPath, manifestShot.id_pass_end_path), dest: 'id_pass_end.png' });
        }
        if (manifestShot.metadata_end_path) {
          filesToCopy.push({ src: path.join(dirPath, manifestShot.metadata_end_path), dest: 'metadata_end.json' });
        }
      }

      for (const item of filesToCopy) {
        try {
          await fs.copyFile(item.src, path.join(manualShotDir, item.dest));
        } catch {
          // File might not exist
        }
      }

      // 4. Copy character DNA reference sheets (base and states)
      for (const char of sequence.characters) {
        const candidatePaths = [
          path.join(movieDir, 'vault', 'characters', char.id, 'dna_sheet.png'),
          path.join('references', 'characters', char.id, 'dna_sheet.png'),
        ];

        let copied = false;
        for (const candidate of candidatePaths) {
          try {
            await fs.copyFile(candidate, path.join(manualShotDir, `character_${char.id}_dna_sheet.png`));
            copied = true;
            break;
          } catch {
            // Path not accessible
          }
        }

        if (char.states && typeof char.states === 'object') {
          for (const stateKey of Object.keys(char.states)) {
            const stateCandidate = path.join(movieDir, 'vault', 'characters', char.id, `dna_sheet_${stateKey}.png`);
            try {
              await fs.copyFile(stateCandidate, path.join(manualShotDir, `character_${char.id}_${stateKey}_dna_sheet.png`));
            } catch {
              // Ignore if not present
            }
          }
        }

        if (!copied && char.reference_images) {
          for (const refPath of char.reference_images) {
            try {
              const basename = path.basename(refPath);
              await fs.copyFile(refPath, path.join(manualShotDir, `character_${char.id}_${basename}`));
            } catch {
              // File not accessible
            }
          }
        }
      }

      // 5. Copy prop references
      for (const prop of sequence.props || []) {
        const candidatePaths = [
          path.join(movieDir, 'vault', 'props', prop.id, 'reference.png'),
          prop.reference_path,
        ].filter(Boolean) as string[];

        for (const candidate of candidatePaths) {
          try {
            await fs.copyFile(candidate, path.join(manualShotDir, `prop_${prop.id}_reference.png`));
            break;
          } catch {
            // Path not accessible
          }
        }
      }

      // 6. Build detailed human-readable README.md
      let mannequinWorkflowInstructions = `## Step 1a: Start Frame Image Generation (Sequential Mannequin Editing)

This shot uses sequential multi-image editing turns to replace 3D placeholder mannequins in \`beauty.png\` with photorealistic characters and apply a realism/material upgrade pass. Follow these turns in order:
`;

      if (mannequinSteps.length > 0) {
        for (const step of mannequinSteps) {
          const imgList = step.inputImages.map((img) => `   - **${img}**`).join('\n');
          mannequinWorkflowInstructions += `
### Turn ${step.stepIndex}: ${step.title}
1. Open your AI image editing tool (e.g. Google Gemini https://gemini.google.com).
2. Attach image(s) in this **EXACT order**:
${imgList}
3. Copy and paste the prompt from \`${step.filename}\`.
4. Generate the output image and save/copy it to use in the next turn.
`;
        }
        mannequinWorkflowInstructions += `\nSave the final output image from Turn ${mannequinSteps.length} as \`start_frame.png\`.\n`;
      }

      if (hasMidFrame) {
        mannequinWorkflowInstructions += `\n---\n\n## Step 1b: Midpoint Frame Image Generation (Moving Shot Midpoint Keyframe)

For the moving camera midpoint frame (\`beauty_mid.png\`), follow these sequential turns in order:
`;
        if (midMannequinSteps.length > 0) {
          for (const step of midMannequinSteps) {
            const midFilename = step.filename.replace(/^image_prompt_step_/, 'image_prompt_mid_step_');
            const midImages = step.inputImages.map((img: string) => `   - **${img.replace('beauty.png', 'beauty_mid.png')}**`).join('\n');
            mannequinWorkflowInstructions += `
### Turn ${step.stepIndex}: ${step.title} (Midpoint Frame)
1. Open your AI image editing tool (e.g. Google Gemini https://gemini.google.com).
2. Attach image(s) in this **EXACT order**:
${midImages}
3. Copy and paste the prompt from \`${midFilename}\`.
4. Generate the output image and save/copy it to use in the next turn.
`;
          }
          mannequinWorkflowInstructions += `\nSave the final output image from Turn ${midMannequinSteps.length} as \`mid_frame.png\`.\n`;
        }
      }

      if (hasEndFrame) {
        mannequinWorkflowInstructions += `\n---\n\n## Step 1c: End Frame Image Generation (Moving Shot End Frame)

For the moving camera end frame (\`beauty_end.png\`), follow these sequential turns in order:
`;
        if (endMannequinSteps.length > 0) {
          for (const step of endMannequinSteps) {
            const endFilename = step.filename.replace(/^image_prompt_step_/, 'image_prompt_end_step_');
            const endImages = step.inputImages.map((img: string) => `   - **${img.replace('beauty.png', 'beauty_end.png')}**`).join('\n');
            mannequinWorkflowInstructions += `
### Turn ${step.stepIndex}: ${step.title} (End Frame)
1. Open your AI image editing tool (e.g. Google Gemini https://gemini.google.com).
2. Attach image(s) in this **EXACT order**:
${endImages}
3. Copy and paste the prompt from \`${endFilename}\`.
4. Generate the output image and save/copy it to use in the next turn.
`;
          }
          mannequinWorkflowInstructions += `\nSave the final output image from Turn ${endMannequinSteps.length} as \`end_frame.png\`.\n`;
        }
      }

      const videoImageUploadStep = useMidFrameForVideo
        ? `2. Upload ALL THREE styled images generated above: first frame (\`start_frame.png\`), midpoint keyframe (\`mid_frame.png\`), and last frame (\`end_frame.png\`).`
        : hasEndFrame
          ? `2. Upload BOTH styled images generated above: first frame (\`start_frame.png\`) and last frame (\`end_frame.png\`).`
          : `2. Upload the styled image generated from Step 1a (\`start_frame.png\`).`;

      const importCmdExample = hasMidFrame && hasEndFrame
        ? `npx tsx src/cli.ts director import-manual --movie-id ${sequence.movie_id} --shot ${shot.shot_id} --image <path_to_start_frame.png> --mid-image <path_to_mid_frame.png> --end-image <path_to_end_frame.png> --video <path_to_downloaded_video.mp4> --resume`
        : hasEndFrame
          ? `npx tsx src/cli.ts director import-manual --movie-id ${sequence.movie_id} --shot ${shot.shot_id} --image <path_to_start_frame.png> --end-image <path_to_end_frame.png> --video <path_to_downloaded_video.mp4> --resume`
          : `npx tsx src/cli.ts director import-manual --movie-id ${sequence.movie_id} --shot ${shot.shot_id} --image <path_to_start_frame.png> --video <path_to_downloaded_video.mp4> --resume`;

      const readmeContent = `# Director Pipeline Manual Generation Kit
Scene: ${scene.scene_id} | Shot: ${shot.shot_id} | Type: ${shot.shot_type} | Movement: ${shot.camera_movement || 'static'}

Follow these instructions to manually generate shot assets using Google Gemini / Veo / ComfyUI / external gen AI tools.

${mannequinWorkflowInstructions}

## Step 2: Video Generation (Veo / LTX / MiniMax Motion)
1. Open your AI video generation tool (e.g., Google Veo in Gemini App, LTX, or MiniMax).
${videoImageUploadStep}
3. Copy and paste the text from \`video_prompt.txt\`.
4. Generate the video clip (16:9) and download the video file.

## Step 3: Import Back Into Director Pipeline
Run this CLI command from the repository root:

\`\`\`bash
${importCmdExample}
\`\`\`
`;
      await fs.writeFile(path.join(manualShotDir, 'README.md'), readmeContent, 'utf-8');
      exportedDirs.push(manualShotDir);
      console.log(`📦 Exported director prompt kit for ${shot.shot_id} -> ${manualShotDir}`);
    }
  }

  return exportedDirs;
}
