import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import {
  DirectorCharacter,
  DirectorSequence,
} from "../../schemas/director-sequence";
import { RenderManifest } from "../../schemas/render-manifest";
import { getDefaultImageResolution, ImageModel } from "../../types/image-model";
import { PromptSanitizer } from "../../utils/prompt-sanitizer";
import { VaultManager } from "../../utils/vault-manager";
import {
  collectBodyWornOnlyPropIds,
  collectInitialWornDressingsByCharacter,
} from "../continuity-state";
import { normalizeMontageMetadataInSequence } from "../director-shotlist-generator";
import { AsyncSemaphore } from "../providers/gemini-batch-image-provider";
import { DirectorStageContext } from "./types";

export interface GenerateAssetsOptions {
  characterIds?: string[];
  propIds?: string[];
  stateName?: string;
  force?: boolean;
  batch?: boolean;
  withProfile?: boolean;
}

export interface GenerateAssetsResult {
  vault_dir: string;
  saved_paths: string[];
  generated_characters: string[];
  cached_characters: string[];
  generated_profiles: string[];
  cached_profiles: string[];
  generated_states: string[];
  generated_props: string[];
  cached_props: string[];
  skipped_props: string[];
}

export async function getOrCreateVoSpeakerPortrait(
  ctx: DirectorStageContext,
  speakerChar: DirectorCharacter | undefined,
  sequence: DirectorSequence,
  fallbackImageBuf: Buffer,
): Promise<Buffer> {
  const speakerId = speakerChar?.id || "SPEAKER";
  const vaultDir = ctx.getVaultDir(sequence.movie_id, sequence);
  const portraitPath = path.join(
    vaultDir,
    "characters",
    speakerId,
    "vo_portrait.png",
  );

  try {
    if (fsSync.existsSync(portraitPath)) {
      const cached = await fs.readFile(portraitPath);
      if (cached && cached.length > 0) {
        return cached;
      }
    }
  } catch {
    // Proceed to generate
  }

  const sceneShots = (sequence.scenes || []).flatMap((sc) => sc.shots || []);
  const outDir = ctx.getOutputDir(sequence.movie_id);
  for (const candidateShot of sceneShots) {
    const st = String(candidateShot.shot_type || "").toUpperCase();
    if (
      (st === "MCU" || st === "CU") &&
      String(candidateShot.subject || "").toUpperCase() ===
        speakerId.toUpperCase()
    ) {
      const candidateStyledPath = path.join(
        outDir,
        "shots",
        candidateShot.shot_id,
        "styled_base.png",
      );
      try {
        if (fsSync.existsSync(candidateStyledPath)) {
          const existingBuf = await fs.readFile(candidateStyledPath);
          if (existingBuf && existingBuf.length > 0) {
            await fs.mkdir(path.dirname(portraitPath), { recursive: true });
            await fs.writeFile(portraitPath, existingBuf);
            return existingBuf;
          }
        }
      } catch {
        // continue searching
      }
    }
  }

  const rawDna = String(speakerChar?.dna_prompt || "").trim();
  const isGenericVoiceOnlyDna =
    !rawDna ||
    /^off[- ]?screen\s+character/i.test(rawDna) ||
    /^voice\s+only$/i.test(rawDna);
  const sexTerm = speakerChar?.sex ? `${speakerChar.sex}` : "person";
  const ageTerm = speakerChar?.age ? ` in their ${speakerChar.age}` : "";
  const appearanceDesc = isGenericVoiceOnlyDna
    ? `Sharp-featured ${sexTerm}${ageTerm} with intense, focused eyes, wearing a dark tactical jacket and speaking into a studio comms microphone in a dimly lit acoustic room`
    : `${sexTerm}${ageTerm}, ${PromptSanitizer.sanitizeCharacterDna(rawDna)}`;

  const portraitPrompt = `Cinematic 16:9 medium close-up (MCU) portrait of a single original fictional character (${appearanceDesc}) centered in frame inside a dimly lit, moody interior room. Head and shoulders visible, angled 3/4 slightly off-axis (~20° past the camera lens), calm and focused expression, directional chiaroscuro key light on face, dark uncluttered background. Photorealistic 35mm film still, natural skin tones, single person only, no text, no split panels.`;

  try {
    const imageProvider = ctx.createImageProvider();
    console.log(
      `  🖼️ [Off-Screen VO] Generating vocal-booth portrait for ${speakerId} (${portraitPath})...`,
    );
    const generatedBuf = await imageProvider.generateImage(portraitPrompt, {
      aspectRatio: "16:9",
      imageSize:
        ctx.options.resolution ||
        getDefaultImageResolution(ctx.options.imageModel),
    });
    if (generatedBuf && generatedBuf.length > 0) {
      await fs.mkdir(path.dirname(portraitPath), { recursive: true });
      await fs.writeFile(portraitPath, generatedBuf);
      return generatedBuf;
    }
  } catch (err) {
    console.warn(
      `  ⚠️ [Off-Screen VO] Could not generate dedicated VO portrait for ${speakerId} (${(err as Error).message}). Using fallback reference image.`,
    );
  }

  return ctx.characterBuffers.get(speakerId) || fallbackImageBuf;
}

export async function collectExisting3DSetPropIds(
  ctx: DirectorStageContext,
  sequence: DirectorSequence,
  manifest?: RenderManifest,
): Promise<Set<string>> {
  const outputBase = ctx.options.outputDir || "./output";
  const movieDir = path.join(outputBase, sequence.movie_id);
  const existing3DSetPropIds = new Set<string>();
  const motifPropIds = new Set<string>(
    (sequence.props || [])
      .filter((p: any) => p?.is_motif === true)
      .map((p: any) => String(p?.id || "").trim().toUpperCase())
      .filter(Boolean),
  );

  for (const sc of sequence.scenes || []) {
    const setId = String(
      (sc as any)?.standing_set_id || (sc as any)?.location_id || "",
    )
      .trim()
      .toLowerCase();
    if (!setId) continue;
    try {
      const setSidecarPath = path.join(
        process.cwd(),
        "blender",
        "sets",
        `${setId}.json`,
      );
      const setSidecar = JSON.parse(await fs.readFile(setSidecarPath, "utf-8"));
      for (const hp of setSidecar?.hero_props || []) {
        if (hp?.id)
          existing3DSetPropIds.add(String(hp.id).trim().toUpperCase());
        for (const alias of hp?.aliases || []) {
          if (alias)
            existing3DSetPropIds.add(String(alias).trim().toUpperCase());
        }
      }
    } catch {
      // Sidecar optional
    }
  }

  const inspectShotEntry = async (sEntry: any, baseDir: string) => {
    if (sEntry?.is_montage || sEntry?.camera_name === "MONTAGE_SET_FREE") {
      return;
    }
    for (const pEntry of sEntry?.props_in_frame || []) {
      const pid = String(pEntry?.prop_id || "")
        .trim()
        .toUpperCase();
      const objName = String(pEntry?.object_name || "").trim();
      if (
        pid &&
        !motifPropIds.has(pid) &&
        objName &&
        !/^(?:Prop_|Motif_)/i.test(objName)
      ) {
        existing3DSetPropIds.add(pid);
      }
    }
    if (sEntry?.metadata_path && baseDir) {
      try {
        const metaPath = path.isAbsolute(sEntry.metadata_path)
          ? sEntry.metadata_path
          : path.join(baseDir, sEntry.metadata_path);
        const metaData = JSON.parse(await fs.readFile(metaPath, "utf-8"));
        if (metaData?.is_montage) {
          return;
        }
        for (const pEntry of metaData?.props_in_frame || []) {
          const pid = String(pEntry?.prop_id || "")
            .trim()
            .toUpperCase();
          const objName = String(pEntry?.object_name || "").trim();
          if (
            pid &&
            !motifPropIds.has(pid) &&
            objName &&
            !/^(?:Prop_|Motif_)/i.test(objName)
          ) {
            existing3DSetPropIds.add(pid);
          }
        }
      } catch {
        // Per-shot metadata optional
      }
    }
  };

  if (manifest?.shots) {
    const outDir = ctx.getOutputDir(sequence.movie_id);
    for (const sEntry of manifest.shots) {
      await inspectShotEntry(sEntry, outDir);
    }
  }

  const manifestCandidates = [
    path.join(ctx.getOutputDir(sequence.movie_id), "render_manifest.json"),
    path.join(movieDir, "renders", "render_manifest.json"),
  ];
  for (const manifestPath of manifestCandidates) {
    try {
      const manifestData = JSON.parse(await fs.readFile(manifestPath, "utf-8"));
      const baseDir = path.dirname(manifestPath);
      for (const sEntry of manifestData?.shots || []) {
        await inspectShotEntry(sEntry, baseDir);
      }
    } catch {
      // Manifest optional during initial pre-render asset pass
    }
  }

  for (const mid of motifPropIds) {
    existing3DSetPropIds.delete(mid);
  }

  return existing3DSetPropIds;
}

export async function generateDirectorAssets(
  ctx: DirectorStageContext,
  sequence: DirectorSequence,
  options?: GenerateAssetsOptions,
): Promise<GenerateAssetsResult> {
  normalizeMontageMetadataInSequence(sequence);
  const useBatch = options?.batch ?? ctx.options.batch;
  if (useBatch && ctx.options.interactive) {
    throw new Error("--batch cannot be combined with --interactive mode.");
  }

  const outputBase = ctx.options.outputDir || "./output";
  const vaultDir = ctx.getVaultDir(sequence.movie_id, sequence);
  const vault = new VaultManager(outputBase, sequence.movie_id, vaultDir);
  await vault.initialize();
  console.log(`  📁 Vault directory: ${vaultDir}`);
  const outDir = ctx.getOutputDir(sequence.movie_id);
  const batchSetup = ctx.createBatchImageSetup(outDir, { batch: useBatch });
  const imageProvider = batchSetup
    ? batchSetup.trackedBatchProvider
    : ctx.createImageProvider();
  const llmSemaphore = batchSetup ? new AsyncSemaphore(6) : undefined;
  const activeOptimizer = llmSemaphore
    ? ctx.wrapPromptOptimizerForBatch(ctx.promptOptimizer, llmSemaphore)
    : ctx.promptOptimizer;

  const result: GenerateAssetsResult = {
    vault_dir: vaultDir,
    saved_paths: [],
    generated_characters: [],
    cached_characters: [],
    generated_profiles: [],
    cached_profiles: [],
    generated_states: [],
    generated_props: [],
    cached_props: [],
    skipped_props: [],
  };
  const assetResolution =
    ctx.options.resolution || getDefaultImageResolution(ctx.options.imageModel);
  const withProfile = options?.withProfile !== false;

  const charFilter = options?.characterIds?.length
    ? new Set(options.characterIds.map((c) => c.trim().toUpperCase()))
    : null;
  const propFilter = options?.propIds?.length
    ? new Set(options.propIds.map((p) => p.trim().toUpperCase()))
    : null;
  const stateFilter = options?.stateName?.trim().toLowerCase() || null;
  const force = Boolean(options?.force);

  interface PendingAssetTask {
    logMessage: string;
    rawPrompt: string;
    optContext: { aspectRatio: string; resolution: string };
    imgOptions: Record<string, any>;
    onGenerated: (buf: Buffer) => Promise<void>;
  }
  const pendingAssetTasks: PendingAssetTask[] = [];
  const pendingProfileSpecs: Array<{
    charId: string;
    cacheKey: string;
    filename: string;
    stateKey?: string;
  }> = [];

  let characterSheetStyleBuffer: Buffer | undefined;
  try {
    characterSheetStyleBuffer = await fs.readFile(
      "references/character_sheet_template.jpg",
    );
  } catch {
    try {
      characterSheetStyleBuffer = await fs.readFile(
        "references/simplified_character_sheet_template.jpg",
      );
    } catch {
      console.warn(
        "⚠️ Could not load character sheet style reference image.",
      );
    }
  }

  const initialWornDressingsByChar =
    collectInitialWornDressingsByCharacter(sequence);

  // 1. Character DNA Sheets
  for (const char of sequence.characters) {
    if (charFilter && !charFilter.has(char.id.trim().toUpperCase())) {
      continue;
    }
    const presence = String((char as any)?.presence || "").toLowerCase();
    if (presence === "voice_only" || presence === "off_screen") {
      console.log(
        `  👥 Skipping DNA Sheet for ${char.id} (presence: ${presence})`,
      );
      continue;
    }

    if (!stateFilter) {
      const charDnaPath = path.join(
        vaultDir,
        "characters",
        char.id,
        "dna_sheet.png",
      );
      let loadedExisting = false;
      if (!force) {
        try {
          const buffer = await fs.readFile(charDnaPath);
          ctx.characterBuffers.set(char.id, buffer);
          result.cached_characters.push(char.id);
          console.log(
            `  👥 Re-using existing DNA Sheet for ${char.id}: ${charDnaPath}`,
          );
          loadedExisting = true;
        } catch {
          // generate below
        }
      }

      if (!loadedExisting) {
        const sanitizedDna = PromptSanitizer.sanitizeCharacterDna(
          char.dna_prompt,
        );
        let charDescriptor = "";
        if (char.sex && char.age) {
          charDescriptor = `a ${char.sex} character in their ${char.age}`;
        } else if (char.sex) {
          charDescriptor = `a ${char.sex} character`;
        } else if (char.age) {
          charDescriptor = `a character in their ${char.age}`;
        }
        const initialDressings =
          initialWornDressingsByChar.get(char.id.toUpperCase()) || [];
        const initialDressingText = initialDressings
          .map(({ description }) => {
            const hasLeft = /\bleft\b/i.test(description);
            const hasRight = /\bright\b/i.test(description);
            if (hasLeft && !hasRight) {
              return `${description} (strictly on the character's anatomical LEFT side — i.e., the viewer's RIGHT side of this front-facing figure in Panel 1)`;
            }
            if (hasRight && !hasLeft) {
              return `${description} (strictly on the character's anatomical RIGHT side — i.e., the viewer's LEFT side of this front-facing figure in Panel 1)`;
            }
            return description;
          })
          .join("; ");
        const dnaWithDressings = initialDressingText
          ? `${sanitizedDna}, with body dressing: ${initialDressingText}`
          : sanitizedDna;
        const fullDescriptor = charDescriptor
          ? `${charDescriptor} with ${dnaWithDressings}`
          : dnaWithDressings;
        const hasHeadgearInDna = /\b(?:headphones?|headset)\b/i.test(
          sanitizedDna,
        );
        const characterSheetPrompt = `Create a technical 3-panel character turnaround reference sheet for an original, unique fictional character (${fullDescriptor}) on a solid, seamless neutral 18% grey studio cyclorama backdrop (16:9 ratio).

STRICT COMPOSITION: Arrange into exactly three distinct vertical panels side-by-side in a single 16:9 horizontal image:
1. Left Panel (Headless Front Wardrobe): A standing neck-down figure strictly from the base of the neck down to the shoes. CRITICAL MANDATORY REQUIREMENT: THIS LEFT FIGURE IS 100% HEADLESS. ZERO HEAD, ZERO FACE, ZERO HAIR ABOVE THE COLLAR. The neck is cleanly cut off at the collar line, displaying ONLY the shoulders, torso, arms resting relaxed at sides, legs, footwear, and the front clothing (${sanitizedDna})${initialDressingText ? `, accurately depicting ${initialDressingText}` : ""}. DO NOT draw a head or face on the left panel.
2. Middle Panel (Back View): A standing back view of the character facing away from the camera, displaying the back of the head, hair styling,${hasHeadgearInDna ? " the headphones/headset headband and earcups worn over both ears viewed from behind," : ""} back collar, and full wardrobe from behind.
3. Right Panel (3/4 Close-Up Portrait): A large, highly detailed 3/4-view close-up photographic portrait of the character's head, face, and collar at eye level.${hasHeadgearInDna ? " Clearly depict the headphones/headset worn on the head with earcups over both ears and boom microphone as described." : ""} Showcase crisp facial features, skin pores, and wet living eyes with pinpoint specular catch-lights. Calm, neutral resting expression with closed lips and neutral brow.

STRICT REQUIREMENT: Character must be a completely original, fictional person (no celebrities or public figures). Full natural color photography with authentic skin tones and realistic clothing colors (NO black and white, greyscale, or sepia). Solid neutral grey background with zero clutter, props, or furniture.
Lighting & Style: Uniform 5600K studio softbox illumination, balanced depth of field, edge-to-edge optical clarity, photorealistic DSLR. No text.`;
        const charOptions: any = {
          aspectRatio: "16:9",
          imageSize: assetResolution,
          allowText: true,
        };
        if (characterSheetStyleBuffer) {
          charOptions.labeledImages = {
            character_sheet_style: characterSheetStyleBuffer,
          };
        }
        pendingAssetTasks.push({
          logMessage: `  👥 Generating DNA Sheet for ${char.id}...`,
          rawPrompt: characterSheetPrompt,
          optContext: {
            aspectRatio: "16:9",
            resolution: assetResolution,
          },
          imgOptions: charOptions,
          onGenerated: async (buffer: Buffer) => {
            await vault.saveCharacterAsset(char.id, "dna_sheet.png", buffer);
            ctx.characterBuffers.set(char.id, buffer);
            result.generated_characters.push(char.id);
            result.saved_paths.push(charDnaPath);
            console.log(`  ✅ Saved DNA Sheet for ${char.id}: ${charDnaPath}`);
          },
        });
      }

      if (withProfile) {
        const profilePath = path.join(
          vaultDir,
          "characters",
          char.id,
          "side_profile.png",
        );
        let loadedProfile = false;
        if (!force) {
          try {
            const pBuf = await fs.readFile(profilePath);
            ctx.characterProfileBuffers.set(char.id, pBuf);
            result.cached_profiles.push(char.id);
            console.log(
              `  👤 Re-using existing Side-Profile Sheet for ${char.id}: ${profilePath}`,
            );
            loadedProfile = true;
          } catch {
            // generate below
          }
        }
        if (!loadedProfile) {
          pendingProfileSpecs.push({
            charId: char.id,
            cacheKey: char.id,
            filename: "side_profile.png",
          });
        }
      }
    }

    // 1b. Character State DNA Sheets
    if (char.states && typeof char.states === "object") {
      for (const [stateKey, stateObj] of Object.entries(char.states)) {
        if (stateFilter && stateKey.toLowerCase() !== stateFilter) {
          continue;
        }
        const stateCharKey = `${char.id}_${stateKey}`;
        const stateDnaPath = path.join(
          vaultDir,
          "characters",
          char.id,
          `dna_sheet_${stateKey}.png`,
        );
        let loadedState = false;
        if (!force) {
          try {
            const buffer = await fs.readFile(stateDnaPath);
            ctx.characterBuffers.set(stateCharKey, buffer);
            console.log(
              `  👥 Re-using existing DNA Sheet for state: ${stateCharKey}: ${stateDnaPath}`,
            );
            loadedState = true;
          } catch {
            // generate below
          }
        }
        if (!loadedState) {
          const stateSanitizedDna = PromptSanitizer.sanitizeCharacterDna(
            stateObj.dna_prompt,
          );
          const stateSheetPrompt = `Create a technical 3-panel character turnaround reference sheet for ${char.id} in state "${stateKey}" (${stateSanitizedDna}) on a solid seamless neutral grey studio backdrop (16:9 ratio).
Panel 1 (Left): Neck-down standing figure (COMPLETELY HEADLESS, zero head/face/hair above collar, wardrobe only).
Panel 2 (Middle): Standing back view (back of head, hair, clothing).
Panel 3 (Right): Large highly detailed 3/4-view close-up head and face portrait with wet living catch-lights, calm neutral expression.
Full natural color, photorealistic, DSLR. No text.`;
          pendingAssetTasks.push({
            logMessage: `  👥 Generating DNA Sheet for state ${stateCharKey}...`,
            rawPrompt: stateSheetPrompt,
            optContext: {
              aspectRatio: "16:9",
              resolution: assetResolution,
            },
            imgOptions: {
              aspectRatio: "16:9",
              imageSize: assetResolution,
              allowText: true,
            },
            onGenerated: async (buffer: Buffer) => {
              await vault.saveCharacterAsset(
                char.id,
                `dna_sheet_${stateKey}.png`,
                buffer,
              );
              ctx.characterBuffers.set(stateCharKey, buffer);
              result.generated_states.push(stateCharKey);
              result.saved_paths.push(stateDnaPath);
              console.log(
                `  ✅ Saved DNA Sheet for state ${stateCharKey}: ${stateDnaPath}`,
              );
            },
          });
        }
        if (withProfile) {
          const stateProfileFilename = `side_profile_${stateKey}.png`;
          const stateProfilePath = path.join(
            vaultDir,
            "characters",
            char.id,
            stateProfileFilename,
          );
          let loadedStateProfile = false;
          if (!force) {
            try {
              const spBuf = await fs.readFile(stateProfilePath);
              ctx.characterProfileBuffers.set(stateCharKey, spBuf);
              result.cached_profiles.push(stateCharKey);
              console.log(
                `  👤 Re-using existing Side-Profile Sheet for state ${stateCharKey}: ${stateProfilePath}`,
              );
              loadedStateProfile = true;
            } catch {
              // generate below
            }
          }
          if (!loadedStateProfile) {
            pendingProfileSpecs.push({
              charId: char.id,
              cacheKey: stateCharKey,
              filename: stateProfileFilename,
              stateKey,
            });
          }
        }
      }
    }
  }

  // 2. Prop Reference Images (skip if only characterIds or stateFilter requested without propIds)
  const shouldProcessProps =
    (!charFilter && !stateFilter) || Boolean(propFilter);
  if (shouldProcessProps) {
    const existing3DSetPropIds = await collectExisting3DSetPropIds(
      ctx,
      sequence,
    );
    const bodyWornOnlyPropIds = collectBodyWornOnlyPropIds(sequence);

    for (const prop of sequence.props || []) {
      const upperPropId = String(prop.id || "")
        .trim()
        .toUpperCase();
      if (propFilter && !propFilter.has(upperPropId)) {
        continue;
      }
      if (existing3DSetPropIds.has(upperPropId)) {
        ctx.propBuffers.delete(prop.id);
        result.skipped_props.push(prop.id);
        console.log(
          `  📦 Skipping 2D studio reference sheet for Prop: ${prop.id} (already modeled in 3D standing set — 3D set mesh takes precedence)`,
        );
        continue;
      }
      if (bodyWornOnlyPropIds.has(upperPropId)) {
        ctx.propBuffers.delete(prop.id);
        result.skipped_props.push(prop.id);
        console.log(
          `  📦 Skipping 2D studio reference sheet for Prop: ${prop.id} (body-worn dressing baked into character DNA sheet)`,
        );
        continue;
      }
      const propRefPath = path.join(
        vaultDir,
        "props",
        prop.id,
        "reference.png",
      );
      if (!force) {
        try {
          const buffer = await fs.readFile(propRefPath);
          ctx.propBuffers.set(prop.id, buffer);
          result.cached_props.push(prop.id);
          console.log(
            `  📦 Re-using existing Reference Image for Prop: ${prop.id}: ${propRefPath}`,
          );
          continue;
        } catch {
          // Generate new prop reference
        }
      }

      const propPrompt = `Create a professional, PHOTOREALISTIC cinematic reference image of a prop: ${prop.id}: ${prop.prompt}. High detail, cinematic lighting, macro photography, isolated on a neutral studio background. NO DRAWING, NO ANIMATION, NO CONCEPT ART, NO TEXT.`;
      const propResolution = assetResolution;
      pendingAssetTasks.push({
        logMessage: `  📦 Generating Reference Image for Prop: ${prop.id}...`,
        rawPrompt: propPrompt,
        optContext: { aspectRatio: "1:1", resolution: propResolution },
        imgOptions: {
          aspectRatio: "1:1",
          imageSize: propResolution,
        },
        onGenerated: async (buffer: Buffer) => {
          await vault.savePropAsset(prop.id, "reference.png", buffer);
          ctx.propBuffers.set(prop.id, buffer);
          result.generated_props.push(prop.id);
          result.saved_paths.push(propRefPath);
          console.log(
            `  ✅ Saved Reference Image for Prop ${prop.id}: ${propRefPath}`,
          );
        },
      });
    }
  }

  const executeAssetTask = async (task: PendingAssetTask): Promise<void> => {
    console.log(task.logMessage);
    const optimizedPrompt = await activeOptimizer.optimizeImagePrompt(
      task.rawPrompt,
      ctx.options.imageModel || ImageModel.NANO_BANANA_3,
      task.optContext,
    );
    const buffer = await imageProvider.generateImage(
      optimizedPrompt,
      task.imgOptions,
    );
    await task.onGenerated(buffer);
  };

  if (pendingAssetTasks.length > 0) {
    if (batchSetup) {
      const settled = await batchSetup.batchProvider.runWave(
        "preprod_assets",
        pendingAssetTasks,
        executeAssetTask,
      );
      const firstRejected = settled.find(
        (r): r is PromiseRejectedResult => r.status === "rejected",
      );
      if (firstRejected) {
        throw firstRejected.reason;
      }
    } else {
      for (const task of pendingAssetTasks) {
        await executeAssetTask(task);
      }
    }
  }

  if (pendingProfileSpecs.length > 0) {
    const profileTasks: PendingAssetTask[] = pendingProfileSpecs.map((spec) => {
      const dnaBuf =
        ctx.characterBuffers.get(spec.cacheKey) ||
        ctx.characterBuffers.get(spec.charId);
      const stateSuffix = spec.stateKey ? ` in state "${spec.stateKey}"` : "";
      const profilePrompt = `Create a clean 2-panel side-profile turnaround reference sheet matching the exact original fictional character${stateSuffix}${dnaBuf ? " from character_dna" : ` (${spec.charId})`} on a solid seamless 18% neutral grey studio backdrop (16:9 ratio).

STRICT COMPOSITION: Two distinct side-by-side vertical panels:
1. Left Panel: Strict 90-degree LEFT side profile bust (head, nose bridge, jawline, ear, hairline, neck, and upper collar facing left).
2. Right Panel: Strict 90-degree RIGHT side profile bust (head, nose bridge, jawline, ear, hairline, neck, and upper collar facing right).

Calm neutral resting expression with closed lips, 85mm neutral lens, uniform 5600K studio softbox lighting, full natural color DSLR photography. Solid neutral grey background with zero clutter or text.`;
      const profileImgOptions: Record<string, any> = {
        aspectRatio: "16:9",
        imageSize: assetResolution,
        allowText: true,
      };
      if (dnaBuf) {
        profileImgOptions.labeledImages = { character_dna: dnaBuf };
      }
      return {
        logMessage: `  👤 Generating companion Side-Profile Sheet for ${spec.cacheKey}...`,
        rawPrompt: profilePrompt,
        optContext: {
          aspectRatio: "16:9",
          resolution: assetResolution,
        },
        imgOptions: profileImgOptions,
        onGenerated: async (buffer: Buffer) => {
          await vault.saveCharacterAsset(spec.charId, spec.filename, buffer);
          const profileSavedPath = path.join(
            vaultDir,
            "characters",
            spec.charId,
            spec.filename,
          );
          ctx.characterProfileBuffers.set(spec.cacheKey, buffer);
          result.generated_profiles.push(spec.cacheKey);
          result.saved_paths.push(profileSavedPath);
          console.log(
            `  ✅ Saved Side-Profile Sheet for ${spec.cacheKey}: ${profileSavedPath}`,
          );
        },
      };
    });

    if (batchSetup) {
      const settled = await batchSetup.batchProvider.runWave(
        "preprod_profiles",
        profileTasks,
        executeAssetTask,
      );
      const firstRejected = settled.find(
        (r): r is PromiseRejectedResult => r.status === "rejected",
      );
      if (firstRejected) {
        throw firstRejected.reason;
      }
    } else {
      for (const task of profileTasks) {
        await executeAssetTask(task);
      }
    }
  }

  console.log(
    `✅ Asset generation complete. Characters: ${ctx.characterBuffers.size}, Profiles: ${ctx.characterProfileBuffers.size}, Props: ${ctx.propBuffers.size} (vault: ${vaultDir})`,
  );
  return result;
}
