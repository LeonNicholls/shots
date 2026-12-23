import { GeminiImageProvider } from '../../pipeline/providers/gemini-image-provider';
import { OpenAIImageProvider } from '../../pipeline/providers/openai-image-provider';
import { ComfyImageProvider } from '../../pipeline/providers/comfy-image-provider';
import { ImageProvider } from '../../types/providers';
import { ImageModel, isOpenAIImageModel, isLocalImageModel, getImageModelId } from '../../types/image-model';
import { MovieSequence, MovieScene, MovieShot } from '../../schemas/movie-document';
import { deriveCinematicLook } from '../../utils/cinematic-utils';
import { VaultManager } from '../../utils/vault-manager';
import { PromptOptimizer } from '../../pipeline/prompt-optimizer';
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';

export class Stylist {
  private imageProvider: ImageProvider;
  private vaultManager: VaultManager;
  private styledCaches: Map<string, Buffer> = new Map();
  /** Canonical style reference per scene — the first styled shot. */
  private styleMasterCaches: Map<string, Buffer> = new Map();
  /** Re-anchor every N shots to reset accumulated identity drift. */
  private static readonly REANCHOR_INTERVAL = 8;

  constructor(
    apiKey: string,
    private outputDir: string,
    movie_id: string,
    private imageModel: ImageModel = ImageModel.NANO_BANANA_3,
    private promptOptimizer?: PromptOptimizer,
    private comfyUrl?: string
  ) {
    if (isLocalImageModel(imageModel)) {
      this.imageProvider = new ComfyImageProvider({
        url: comfyUrl || process.env.COMFY_URL || 'http://localhost:8188',
        output_path: path.join(outputDir, movie_id, 'comfy_assets'),
        imageModel,
        refinePrompt: promptOptimizer ? promptOptimizer.isOptimizationEnabled() : true,
      });
    } else if (isOpenAIImageModel(imageModel)) {
      const openaiKey = process.env.OPENAI_API_KEY;
      if (!openaiKey) {
        throw new Error('OPENAI_API_KEY environment variable is not set (required for openai-gpt-image-2).');
      }
      this.imageProvider = new OpenAIImageProvider(openaiKey, getImageModelId(imageModel));
    } else {
      this.imageProvider = new GeminiImageProvider(apiKey, getImageModelId(imageModel));
    }
    this.vaultManager = new VaultManager(outputDir, movie_id);
  }

  async styleShot(
    shot: MovieShot,
    scene: MovieScene,
    sequence: MovieSequence,
    options?: {
      resolution?: string;
      seed?: number;
      variations?: number;
      scorer?: any;
      outputDir?: string;
      isEndFrame?: boolean;
      upscale?: number;
      shotDir?: string;
      forceRender?: boolean;
    }
  ): Promise<Buffer> {
    const isEndFrame = !!options?.isEndFrame;
    console.log(`🎨 Styling shot ${shot.shot_id} (${isEndFrame ? 'End Frame' : 'Start Frame'})...`);

    const primaryShotDir = options?.shotDir || path.join(this.outputDir, sequence.movie_id, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id);
    const directorShotDir = path.join(this.outputDir, sequence.movie_id, 'director', 'shots', shot.shot_id);
    let shotDir = primaryShotDir;

    const beautyFile = isEndFrame ? 'beauty_end.png' : 'beauty.png';
    const depthFile = isEndFrame ? 'depth_end.png' : 'depth.png';
    const metaFile = isEndFrame ? 'metadata_end.json' : 'metadata.json';
    const styledFile = isEndFrame ? 'end.png' : 'base.png';
    const manifestFile = isEndFrame ? 'styled_end.meta.json' : 'styled.meta.json';

    // Check if assets exist in primary directory, fallback to director directory
    const beautyExistsInPrimary = await fs.access(path.join(primaryShotDir, beautyFile)).then(() => true).catch(() => false);
    if (!beautyExistsInPrimary) {
      const beautyExistsInDirector = await fs.access(path.join(directorShotDir, beautyFile)).then(() => true).catch(() => false);
      if (beautyExistsInDirector) {
        shotDir = directorShotDir;
      }
    }

    const finalShotDir = path.join(this.outputDir, sequence.movie_id, 'shots', shot.shot_id);
    await fs.mkdir(finalShotDir, { recursive: true });

    // 1. Load Structural Assets
    const labeledImages: Record<string, Buffer> = {};
    try {
      labeledImages['beauty'] = await fs.readFile(path.join(shotDir, beautyFile));
      labeledImages['depth'] = await fs.readFile(path.join(shotDir, depthFile));
    } catch (error) {
      console.warn(`  ⚠️ Missing structural assets for ${shot.shot_id} (${isEndFrame ? 'End' : 'Start'}), falling back to non-3D mode logic.`);
    }

    // 2. Load Character and Prop References
    for (const char of sequence.characters) {
      const charRefDir = path.join('references', 'characters', char.id);
      try {
        const files = await fs.readdir(charRefDir);
        const refFile = files.find(f => f.endsWith('.png') || f.endsWith('.jpg'));
        if (refFile) {
          labeledImages[`character_${char.id}`] = await fs.readFile(path.join(charRefDir, refFile));
        }
      } catch (e) {}
    }

    // 3. Identity Lock Chain
    const shotIndex = scene.shots.indexOf(shot);
    const isReanchorShot = shotIndex > 0 && shotIndex % Stylist.REANCHOR_INTERVAL === 0;

    // Always attach style master if available (canonical visual reference)
    const styleMaster = this.styleMasterCaches.get(scene.scene_id);
    if (styleMaster) {
      labeledImages['style_master'] = styleMaster;
    }

    if (isEndFrame) {
      // Use the styled start frame of the same shot as the consistency lock anchor
      const baseStyledPath = path.join(finalShotDir, 'base.png');
      try {
        labeledImages['prior_styled_anchor'] = await fs.readFile(baseStyledPath);
      } catch (e) {
        // Fallback to prior shot's cache if base.png isn't generated yet (unlikely)
        const priorShot = this.findPriorShotInScene(shot, scene);
        if (priorShot && this.styledCaches.has(priorShot.shot_id)) {
          labeledImages['prior_styled_anchor'] = this.styledCaches.get(priorShot.shot_id)!;
        }
      }
    } else if (isReanchorShot) {
      // Re-anchor shot: drop prior_styled_anchor, rely solely on style_master
      // + character DNA to reset accumulated drift
      console.log(`  🔄 [re-anchor] Shot ${shot.shot_id} re-anchoring to style master (drift reset)`);
    } else {
      const priorShot = this.findPriorShotInScene(shot, scene);
      if (priorShot && this.styledCaches.has(priorShot.shot_id)) {
        labeledImages['prior_styled_anchor'] = this.styledCaches.get(priorShot.shot_id)!;
      }
    }

    // 4. Construct Prompt
    let propDescriptions = '';
    let standingSetDescription = '';
    let charactersInFrame: Array<{character_id: string; actor_role: string; role_in_shot: string; screen_side: string; facing_camera: boolean}> = [];
    try {
      const metaPath = path.join(shotDir, metaFile);
      const metadata = JSON.parse(await fs.readFile(metaPath, 'utf8'));
      if (metadata.slots) {
        for (const [slotId, slotData] of Object.entries(metadata.slots)) {
          if ((slotData as any).description_override) {
            propDescriptions += `Prop ${slotId}: ${(slotData as any).description_override}. `;
          }
        }
      }
      if (metadata.standing_set_id) {
        standingSetDescription = metadata.standing_set_description || '';
        const wallFeatures = metadata.standing_set_wall_features;
        if (wallFeatures && Object.keys(wallFeatures).length > 0) {
          const wallLines = Object.entries(wallFeatures)
            .map(([dir, desc]) => `${dir}: ${desc}`)
            .join('. ');
          standingSetDescription += ` Wall layout: ${wallLines}.`;
        }
      }
      if (metadata.characters_in_frame && Array.isArray(metadata.characters_in_frame)) {
        charactersInFrame = metadata.characters_in_frame;
      }
      // Load background anchor images for wall visual identity
      if (metadata.background_anchor_paths) {
        const bgAnchors = metadata.background_anchor_paths;
        const vaultDir = path.join(this.vaultManager.getVaultPath(), 'locations', scene.location_id);
        if (bgAnchors.dominant_wall) {
          try {
            const basename = path.basename(bgAnchors.dominant_wall);
            const wallPath = path.join(vaultDir, `anchor_${basename}`);
            labeledImages['wall_anchor'] = await fs.readFile(wallPath);
          } catch (e) {}
        }
      }
    } catch (e) {}

    let prompt = this.constructPrompt(shot, scene, sequence, propDescriptions, standingSetDescription, charactersInFrame);
    if (this.promptOptimizer) {
      prompt = await this.promptOptimizer.optimizeImagePrompt(prompt, this.imageModel, {
        aspectRatio: sequence.promises?.aspect || '16:9',
        resolution: options?.resolution || '1K',
        cameraMovement: shot.camera.camera_movement,
        lighting: scene.scene_bible?.lighting?.palette,
      });
    }

    // 5. Check Cache / Idempotency
    const inputsHash = this.computeInputsHash(prompt, labeledImages, options);
    const manifestPath = path.join(shotDir, manifestFile);
    const styledPath = path.join(finalShotDir, styledFile);

    if (!options?.forceRender) {
      try {
        const existingManifest = JSON.parse(await fs.readFile(manifestPath, 'utf8'));
        if (existingManifest.inputs_hash === inputsHash && await fs.access(styledPath).then(() => true).catch(() => false)) {
          console.log(`  ✅ Cache hit for ${shot.shot_id} (${isEndFrame ? 'End' : 'Start'}).`);
          const buffer = await fs.readFile(styledPath);
          if (!isEndFrame) {
            this.styledCaches.set(shot.shot_id, buffer);
          }
          return buffer;
        }
      } catch (e) {}
    }

    // 6. Generate Image
    const startTime = Date.now();
    let buffer = await this.imageProvider.generateImage(prompt, {
      labeledImages,
      imageSize: options?.resolution || '1K',
      variations: options?.variations,
      scorer: options?.scorer,
      outputDir: options?.outputDir
    });

    if (options?.upscale && options.upscale > 1) {
      console.log(`  🔍 Upscaling styled frame for ${shot.shot_id} (${options.upscale}x)...`);
      const upscaler = new ComfyImageProvider({
        url: this.comfyUrl || process.env.COMFY_URL || 'http://localhost:8188',
        output_path: path.join(this.outputDir, sequence.movie_id, 'comfy_assets'),
      });
      buffer = await upscaler.upscaleImage(buffer, options.upscale);
    }
    const endTime = Date.now();

    // 7. Save and Write Manifest
    if (!isEndFrame) {
      this.styledCaches.set(shot.shot_id, buffer);
      // Store first styled shot as style master for this scene
      if (shotIndex === 0 && !this.styleMasterCaches.has(scene.scene_id)) {
        this.styleMasterCaches.set(scene.scene_id, buffer);
        console.log(`  🎯 [style-master] Stored establishing shot as style master for scene ${scene.scene_id}`);
      }
    }
    await fs.mkdir(path.dirname(styledPath), { recursive: true });
    await fs.writeFile(styledPath, buffer);

    const manifest = {
      shot_id: shot.shot_id,
      inputs_hash: inputsHash,
      model: getImageModelId(this.imageModel),
      prompt_sha: crypto.createHash('sha256').update(prompt).digest('hex'),
      ms: endTime - startTime,
      timestamp: new Date().toISOString()
    };
    await fs.mkdir(path.dirname(manifestPath), { recursive: true });
    await fs.writeFile(manifestPath, JSON.stringify(manifest, null, 2));

    return buffer;
  }

  private computeInputsHash(prompt: string, labeledImages: Record<string, Buffer>, options?: any): string {
    const hash = crypto.createHash('sha256');
    hash.update(prompt);
    for (const [label, buffer] of Object.entries(labeledImages)) {
      hash.update(label);
      hash.update(buffer);
    }
    if (options?.resolution) hash.update(options.resolution);
    if (options?.upscale) hash.update(options.upscale.toString());
    if (options?.seed) hash.update(options.seed.toString());
    return hash.digest('hex');
  }

  private findPriorShotInScene(shot: MovieShot, scene: MovieScene): MovieShot | null {
    const index = scene.shots.findIndex(s => s.shot_id === shot.shot_id);
    if (index > 0) {
      return scene.shots[index - 1];
    }
    return null;
  }

  private constructPrompt(shot: MovieShot, scene: MovieScene, sequence: MovieSequence, propDescriptions: string = '', standingSetDescription: string = '', charactersInFrame: Array<{character_id: string; actor_role: string; role_in_shot: string; screen_side: string; facing_camera: boolean; mannequin_color?: string}> = []): string {
    const bible = scene.scene_bible;
    const lighting = bible?.lighting ? 
      `Lighting: ${bible.lighting.key_direction} key at ${bible.lighting.key_kelvin}K, palette: ${bible.lighting.palette}, film: ${bible.lighting.film_emulation}.` : '';

    const environmentBlock = standingSetDescription
      ? `\nENVIRONMENT: ${standingSetDescription}\nSTRICT REQUIREMENT: The environment MUST match the standing set geometry visible in the BEAUTY and DEPTH references.`
      : '';

    // Build per-character identity block from Blender metadata
    let identityBlock = 'Maintain strict character identity using the provided character references.';
    if (charactersInFrame.length > 0) {
      const lines = charactersInFrame.map(entry => {
        let wardrobe = 'Standard';
        if (bible) {
          const castMember = bible.cast.find((c: any) => c.id === entry.character_id);
          if (castMember?.wardrobe) {
            wardrobe = castMember.wardrobe.trim().replace(/\.$/, '');
          }
        }
        const facingDesc = entry.facing_camera ? 'facing camera' : 'back to camera';
        const roleDesc = entry.role_in_shot === 'ots_foreground'
          ? 'foreground shoulder, out of focus'
          : entry.role_in_shot === 'ensemble'
          ? 'visible in scene'
          : 'subject, in focus';
        const colorRef = entry.mannequin_color ? ` (${entry.mannequin_color.toUpperCase()} human figure in the reference)` : '';
        return `- ${entry.screen_side.toUpperCase()} side (${roleDesc}, ${facingDesc}): ${entry.character_id}${colorRef}. Wardrobe: ${wardrobe}.`;
      });
      identityBlock = `CHARACTER IDENTITY MAP — match each character to their exact screen position:\n${lines.join('\n')}`;
    }

    return `
Create a high-fidelity photorealistic cinematic frame for "${sequence.metadata.title}".
GLOBAL STYLE & COLOR PALETTE: ${sequence.metadata.global_style}
STRICT REQUIREMENT: Preserve the LAYOUT and framing from the REFERENCE BEAUTY and DEPTH images exactly.
${lighting}
${environmentBlock}
${propDescriptions}
Shot Details: ${shot.visual_details}.
Look: ${deriveCinematicLook(shot.camera)}.
Camera: ${shot.camera.shot_type}, ${shot.camera.focal_length_mm}mm, ${shot.camera.aperture}.
${identityBlock}
NO TEXT in the final image.
    `.trim();
  }
}
