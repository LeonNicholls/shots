import fs from 'node:fs/promises';
import path from 'node:path';
import { MovieSequence } from '../schemas/movie-document';
import { buildStylePrompt, buildVideoPrompt, buildMannequinStepPrompts } from '../utils/prompt-extractor';
import { VideoType } from '../types/video-type';
import { PromptOptimizer } from '../pipeline/prompt-optimizer';
import { GeminiLLMProvider } from '../pipeline/providers/gemini-llm-provider';

export interface ExportPromptsOptions {
  outputBaseDir: string;
  movieId: string;
  scene?: string;
  shot?: string;
  videoType?: VideoType;
  optimizePrompts?: boolean;
  promptOptimizer?: PromptOptimizer;
}

export async function exportPrompts(options: ExportPromptsOptions): Promise<string[]> {
  const movieDir = path.join(options.outputBaseDir, options.movieId);
  const sequencePath = path.join(movieDir, 'movie_sequence.json');

  let rawSequence: string;
  try {
    rawSequence = await fs.readFile(sequencePath, 'utf-8');
  } catch {
    throw new Error(`Movie sequence file not found at ${sequencePath}`);
  }

  const sequence: MovieSequence = JSON.parse(rawSequence);
  const exportedDirs: string[] = [];

  const promptOptimizer = options.promptOptimizer;

  for (const scene of sequence.scenes) {
    if (options.scene) {
      const sceneNum = String(options.scene);
      if (
        scene.scene_id !== sceneNum &&
        scene.scene_id !== `scene_${sceneNum}` &&
        scene.scene_id !== `scene_0${sceneNum}`
      ) {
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

      const manualShotDir = path.join(movieDir, 'manual', scene.scene_id, shot.shot_id);
      await fs.mkdir(manualShotDir, { recursive: true });

      // 1. Try loading 3D shot metadata (start and end frames) if available
      const blockingShotDir = path.join(movieDir, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id);
      let shotMeta: any = null;
      let shotMetaEnd: any = null;

      try {
        const metaPath = path.join(blockingShotDir, 'metadata.json');
        const metaRaw = await fs.readFile(metaPath, 'utf-8');
        shotMeta = JSON.parse(metaRaw);
      } catch {
        // No metadata.json found (e.g. 2D mode)
      }

      try {
        const metaEndPath = path.join(blockingShotDir, 'metadata_end.json');
        const metaEndRaw = await fs.readFile(metaEndPath, 'utf-8');
        shotMetaEnd = JSON.parse(metaEndRaw);
      } catch {
        // No metadata_end.json found
      }

      const isMicroDrama = options.videoType === VideoType.MICRO_DRAMA || sequence.promises?.aspect === '9:16';
      const videoType = isMicroDrama ? VideoType.MICRO_DRAMA : (options.videoType ?? VideoType.MOVIE);

      // 2. Build & write start-frame prompts
      let directImagePrompt = buildStylePrompt(shot, scene, sequence, shotMeta);
      let videoPrompt = buildVideoPrompt(shot, scene, sequence, shotMeta, { videoType });
      const mannequinSteps = buildMannequinStepPrompts(shot, scene, sequence, shotMeta);

      if (promptOptimizer) {
        directImagePrompt = await promptOptimizer.optimizeImagePrompt(directImagePrompt, 'nano-banana-3', {
          aspectRatio: isMicroDrama ? '9:16' : '16:9',
          resolution: '1K',
        });
        videoPrompt = await promptOptimizer.optimizeVideoPrompt(videoPrompt, 'veo-3.1-fast', {
          aspectRatio: isMicroDrama ? '9:16' : '16:9',
          durationSeconds: shot.target_duration_seconds,
          hasStartFrame: true,
          hasEndFrame: !!shotMetaEnd,
        });
      }

      await fs.writeFile(path.join(manualShotDir, 'image_prompt_direct.txt'), directImagePrompt, 'utf-8');
      await fs.writeFile(path.join(manualShotDir, 'video_prompt.txt'), videoPrompt, 'utf-8');

      // Write multi-turn mannequin editing step prompts for start frame
      for (const step of mannequinSteps) {
        await fs.writeFile(path.join(manualShotDir, step.filename), step.prompt, 'utf-8');
      }

      if (mannequinSteps.length > 0) {
        await fs.writeFile(path.join(manualShotDir, 'image_prompt.txt'), mannequinSteps[0].prompt, 'utf-8');
      } else {
        await fs.writeFile(path.join(manualShotDir, 'image_prompt.txt'), directImagePrompt, 'utf-8');
      }

      // 2b. Build & write end-frame prompts if metadata_end.json exists
      let endMannequinSteps: any[] = [];
      let endDirectImagePrompt = '';
      if (shotMetaEnd) {
        endDirectImagePrompt = buildStylePrompt(shot, scene, sequence, shotMetaEnd);
        endMannequinSteps = buildMannequinStepPrompts(shot, scene, sequence, shotMetaEnd);

        if (promptOptimizer) {
          endDirectImagePrompt = await promptOptimizer.optimizeImagePrompt(endDirectImagePrompt, 'nano-banana-3', {
            aspectRatio: isMicroDrama ? '9:16' : '16:9',
            resolution: '1K',
          });
        }

        await fs.writeFile(path.join(manualShotDir, 'image_prompt_end_direct.txt'), endDirectImagePrompt, 'utf-8');

        for (const step of endMannequinSteps) {
          const endFilename = step.filename.replace(/^image_prompt_step_/, 'image_prompt_end_step_');
          const endPrompt = step.prompt
            .replace(/beauty\.png/g, 'beauty_end.png')
            .replace(/image_1/g, 'image_1 (beauty_end.png)');
          await fs.writeFile(path.join(manualShotDir, endFilename), endPrompt, 'utf-8');
        }

        if (endMannequinSteps.length > 0) {
          const endStepPrompt = endMannequinSteps[0].prompt
            .replace(/beauty\.png/g, 'beauty_end.png')
            .replace(/image_1/g, 'image_1 (beauty_end.png)');
          await fs.writeFile(path.join(manualShotDir, 'image_prompt_end.txt'), endStepPrompt, 'utf-8');
        } else {
          await fs.writeFile(path.join(manualShotDir, 'image_prompt_end.txt'), endDirectImagePrompt, 'utf-8');
        }
      }

      // 3. Copy reference images (beauty, depth for both start and end frames)
      const refsToCopy = ['beauty.png', 'depth.png', 'beauty_end.png', 'depth_end.png'];
      for (const refName of refsToCopy) {
        const srcPath = path.join(blockingShotDir, refName);
        try {
          await fs.copyFile(srcPath, path.join(manualShotDir, refName));
        } catch {
          // File might not exist
        }
      }

      // 4. Copy character references from all possible locations
      for (const char of sequence.characters) {
        const candidateDirs = [
          path.join(movieDir, 'vault', 'characters', char.id),
          path.join('references', 'characters', char.id)
        ];

        for (const candidateDir of candidateDirs) {
          try {
            const files = await fs.readdir(candidateDir);
            const refFiles = files.filter(f => f.endsWith('.png') || f.endsWith('.jpg') || f.endsWith('.jpeg'));
            for (const refFile of refFiles) {
              await fs.copyFile(
                path.join(candidateDir, refFile),
                path.join(manualShotDir, `character_${char.id}_${refFile}`)
              );
            }
          } catch {
            // Directory doesn't exist
          }
        }

        if (char.reference_images) {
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

      // 5. Build detailed human-readable README.md
      const sceneNumOnly = scene.scene_id.replace(/^scene_0*/, '');
      const shotNumOnly = shot.shot_id.replace(/^shot_0*/, '');

      let mannequinWorkflowInstructions = '';
      if (mannequinSteps.length > 0) {
        mannequinWorkflowInstructions = `## Step 1a: Start Frame Image Generation (Sequential Mannequin Edit Mode)

This shot uses **3D Mannequin Edit Mode** for the Start Frame (\`beauty.png\`). Follow these turns in order in the Google Gemini App:

`;
        for (const step of mannequinSteps) {
          const imgList = step.inputImages.map((img) => `   - **${img}**`).join('\n');
          mannequinWorkflowInstructions += `### Turn ${step.stepIndex}: ${step.title}
1. Open Google Gemini (https://gemini.google.com).
2. Attach image(s) in this **EXACT order**:
${imgList}
3. Copy and paste the prompt from \`${step.filename}\`.
4. Generate the output image and save/copy it to use in the next step.

`;
        }
      } else {
        mannequinWorkflowInstructions = `## Step 1a: Start Frame Image Generation (Direct Mode)
1. Open Google Gemini (https://gemini.google.com).
2. Attach reference images in this directory (\`beauty.png\`, \`depth.png\`, character sheets).
3. Copy and paste the prompt from \`image_prompt_direct.txt\`.
4. Generate the image and download it as \`start_frame.png\`.
`;
      }

      if (shotMetaEnd) {
        if (endMannequinSteps.length > 0) {
          mannequinWorkflowInstructions += `\n## Step 1b: End Frame Image Generation (Sequential Mannequin Edit Mode)

For the End/Last Frame (\`beauty_end.png\`), follow these turns in order in the Google Gemini App:

`;
          for (const step of endMannequinSteps) {
            const endFilename = step.filename.replace(/^image_prompt_step_/, 'image_prompt_end_step_');
            const endImages = step.inputImages.map((img: string) => `   - **${img.replace('beauty.png', 'beauty_end.png')}**`).join('\n');
            mannequinWorkflowInstructions += `### Turn ${step.stepIndex}: ${step.title} (End Frame)
1. Open Google Gemini (https://gemini.google.com).
2. Attach image(s) in this **EXACT order**:
${endImages}
3. Copy and paste the prompt from \`${endFilename}\`.
4. Generate the output image and save/copy it as \`end_frame.png\`.

`;
          }
        } else {
          mannequinWorkflowInstructions += `\n## Step 1b: End Frame Image Generation (Direct Mode)
1. Open Google Gemini (https://gemini.google.com).
2. Attach reference images in this directory (\`beauty_end.png\`, \`depth_end.png\`, character sheets).
3. Copy and paste the prompt from \`image_prompt_end_direct.txt\`.
4. Generate the image and download it as \`end_frame.png\`.
`;
        }
      }

      const videoImageUploadStep = shotMetaEnd
        ? `2. Upload BOTH styled images generated above: first frame (\`start_frame.png\`) and last frame (\`end_frame.png\`).`
        : `2. Upload the styled image generated from Step 1a (\`start_frame.png\`).`;

      const importCmdExample = shotMetaEnd
        ? `npx tsx src/cli.ts import-manual --movie-id ${sequence.movie_id} --scene ${sceneNumOnly} --shot ${shotNumOnly} --image <path_to_start_frame.png> --end-image <path_to_end_frame.png> --video <path_to_downloaded_video.mp4> --resume`
        : `npx tsx src/cli.ts import-manual --movie-id ${sequence.movie_id} --scene ${sceneNumOnly} --shot ${shotNumOnly} --image <path_to_start_frame.png> --video <path_to_downloaded_video.mp4> --resume`;

      const readmeContent = `# Gemini App Manual Generation Kit
Scene: ${scene.scene_id} | Shot: ${shot.shot_id}

Follow these instructions to generate shot assets using your Google Gemini Ultra subscription.

${mannequinWorkflowInstructions}

## Step 2: Video Generation (Veo Motion)
1. Open Google Gemini (or Veo mode in Gemini app).
${videoImageUploadStep}
3. Copy and paste the text from \`video_prompt.txt\`.
4. Generate the video clip (${isMicroDrama ? '9:16' : '16:9'}) and download the video file.

## Step 3: Import Back Into Shots Pipeline
Run this CLI command from the repository root:

\`\`\`bash
${importCmdExample}
\`\`\`
`;
      await fs.writeFile(path.join(manualShotDir, 'README.md'), readmeContent, 'utf-8');
      exportedDirs.push(manualShotDir);
      console.log(`📦 Exported prompt kit for ${scene.scene_id}/${shot.shot_id} -> ${manualShotDir}`);
    }
  }

  return exportedDirs;
}
