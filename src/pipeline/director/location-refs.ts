import fs from "node:fs/promises";
import path from "node:path";
import { DirectorSequence } from "../../schemas/director-sequence";
import { RenderManifest } from "../../schemas/render-manifest";
import { getDefaultImageResolution, ImageModel } from "../../types/image-model";
import { withFileLock, writeJsonAtomic } from "../../utils/atomic-json";
import { MannequinEditor } from "../mannequin-editor";
import {
  AsyncSemaphore,
} from "../providers/gemini-batch-image-provider";
import { ComfyImageProvider } from "../providers/comfy-image-provider";
import { VisualQAGate } from "../visual-qa-gate";
import { DEFAULT_COMFY_VISION_MODEL } from "../providers/comfy-vision-provider";
import type { QaProviderChoice } from "../providers/llm-factory";
import { isOllamaCloudModel } from "../providers/ollama-client";
import { resolveLocationRefStylePolicy } from "./prompts";
import { BatchImageSetup, DirectorStageContext } from "./types";

export interface GenerateLocationRefsOptions {
  setIds?: string[];
  shotId?: string;
  force?: boolean;
  batch?: boolean;
  upscale?: number;
  interactive?: boolean;
  persistManifest?: boolean;
  // Optional pre-constructed collaborators when called from generateStyle
  qaGate?: VisualQAGate;
  batchQaGate?: VisualQAGate;
  batchSetup?: BatchImageSetup | null;
  mannequinEditor?: MannequinEditor;
  batchMannequinEditor?: MannequinEditor;
  upscaler?: ComfyImageProvider;
  gpuSemaphore?: AsyncSemaphore;
}

export interface GenerateLocationRefsResult {
  output_dir: string;
  shared_vault_dir?: string;
  locationRefRealisticBuf?: Buffer;
  rawLocationRefBuf?: Buffer;
  locationRefRealisticBySet: Map<string, Buffer>;
  rawLocationRefBySet: Map<string, Buffer>;
  sets: Record<
    string,
    {
      raw_path: string;
      realistic_path: string;
      saved_path: string;
      shared_vault_path?: string;
      generated: boolean;
    }
  >;
}

/**
 * Loads up to `maxImages` curated Style Pack reference buffers from
 * `sequence.metadata.style_pack_dir` (if set) or `<vaultDir>/style_pack/`.
 */
export async function loadStylePackBuffers(
  vaultDir: string,
  sequence: DirectorSequence,
  maxImages = 3,
): Promise<{ buffers: Buffer[]; paths: string[] }> {
  const dir = sequence.metadata?.style_pack_dir
    ? path.resolve(sequence.metadata.style_pack_dir)
    : path.join(vaultDir, "style_pack");
  try {
    const entries = (await fs.readdir(dir))
      .filter((f) => /\.(png|jpe?g|webp)$/i.test(f))
      .sort((a, b) => a.localeCompare(b))
      .slice(0, maxImages);
    const buffers: Buffer[] = [];
    const paths: string[] = [];
    for (const file of entries) {
      const fullPath = path.join(dir, file);
      const buf = await fs.readFile(fullPath);
      if (buf && buf.length > 0) {
        buffers.push(buf);
        paths.push(fullPath);
      }
    }
    return { buffers, paths };
  } catch {
    return { buffers: [], paths: [] };
  }
}

export async function generateLocationRefs(
  ctx: DirectorStageContext,
  sequence: DirectorSequence,
  manifest: RenderManifest,
  options: GenerateLocationRefsOptions = {},
): Promise<GenerateLocationRefsResult> {
  const outDir = ctx.getOutputDir(sequence.movie_id);
  const vaultDir = ctx.getVaultDir(sequence.movie_id, sequence);
  const defaultVaultDir = path.join(
    ctx.options.outputDir || "./output",
    sequence.movie_id,
    "vault",
  );
  const isSharedVault =
    path.resolve(vaultDir) !== path.resolve(defaultVaultDir);
  const stylePack = await loadStylePackBuffers(vaultDir, sequence, 3);
  const cinematographyLock = sequence.metadata?.cinematography_lock?.trim() || undefined;
  const defaultLocRes =
    ctx.options.resolution || getDefaultImageResolution(ctx.options.imageModel);
  if (stylePack.buffers.length > 0) {
    console.log(
      `  🎨 Loaded ${stylePack.buffers.length} curated Style Pack reference(s) for location-ref lookdev`,
    );
  }
  const primaryScene = sequence.scenes[0];
  if (!primaryScene) {
    throw new Error("No scenes found in sequence.");
  }

  const forceRender = Boolean(options.force || ctx.options.forceRender);
  const isInteractive = Boolean(options.interactive ?? ctx.options.interactive);
  const upscaleFactor = options.upscale ?? ctx.options.upscale;
  const upscaler =
    options.upscaler ||
    (upscaleFactor && upscaleFactor > 1 ? ctx.createUpscaler() : undefined);

  let qaGate = options.qaGate;
  const resolvedQaProvider: QaProviderChoice =
    ctx.options.qaProvider ||
    (process.env.QA_PROVIDER as QaProviderChoice | undefined) ||
    (ctx.llmProvider.apiKey || process.env.GEMINI_API_KEY ? "gemini" : "ollama");
  const resolvedQaModel =
    ctx.options.qaModel ||
    (resolvedQaProvider === "comfyui"
      ? process.env.COMFY_VISION_MODEL || DEFAULT_COMFY_VISION_MODEL
      : resolvedQaProvider === "ollama"
        ? process.env.OLLAMA_VISION_MODEL || "qwen4:35b-a3b-q4_K_M"
        : process.env.GEMINI_MODEL || "gemini-helium");
  if (!qaGate && ctx.options.qaEnabled !== false) {
    qaGate = new VisualQAGate({
      provider: resolvedQaProvider,
      apiKey: ctx.llmProvider.apiKey || process.env.GEMINI_API_KEY,
      model: resolvedQaModel,
      useDecisionGate: ctx.options.qaDecisionGate,
      decisionProvider: ctx.options.decisionProvider,
      decisionProviderType: ctx.options.decisionProviderType,
      decisionModel: ctx.options.decisionModel,
      comfyUrl:
        ctx.options.comfyUrl ||
        process.env.COMFYUI_URL ||
        process.env.COMFY_URL,
      comfyOutputPath: process.env.COMFYUI_OUTPUT_PATH,
      onBeforeComfyCall: ctx.isOllamaFastLlm
        ? () => ctx.promptOptimizer.unloadIfUsed?.() ?? Promise.resolve()
        : undefined,
    });
  }

  const batchSetup =
    options.batchSetup !== undefined
      ? options.batchSetup
      : ctx.createBatchImageSetup(outDir, { batch: options.batch });
  const gpuSemaphore =
    options.gpuSemaphore || (batchSetup ? new AsyncSemaphore(1) : undefined);
  const llmSemaphore = batchSetup ? new AsyncSemaphore(6) : undefined;
  const isLocalGpuQa =
    (resolvedQaProvider === "ollama" && !isOllamaCloudModel(resolvedQaModel)) ||
    resolvedQaProvider === "comfyui";

  const batchPromptOptimizer =
    options.batchMannequinEditor || !llmSemaphore
      ? ctx.promptOptimizer
      : ctx.wrapPromptOptimizerForBatch(
          ctx.promptOptimizer,
          ctx.isOllamaFastLlm ? gpuSemaphore! : llmSemaphore,
        );
  const batchQaGate =
    options.batchQaGate !== undefined
      ? options.batchQaGate
      : batchSetup && qaGate
        ? ctx.wrapQaGateForBatch(
            qaGate,
            isLocalGpuQa ? gpuSemaphore! : llmSemaphore!,
          )
        : qaGate;

  const imageProvider = batchSetup
    ? batchSetup.trackedRealTimeProvider
    : ctx.createImageProvider();
  const mannequinEditor =
    options.mannequinEditor ||
    new MannequinEditor(
      imageProvider,
      ctx.promptOptimizer,
      ctx.options.imageModel || ImageModel.NANO_BANANA_3,
      qaGate,
    );
  const batchMannequinEditor =
    options.batchMannequinEditor ||
    (batchSetup
      ? new MannequinEditor(
          batchSetup.trackedBatchProvider,
          batchPromptOptimizer,
          ctx.options.imageModel || ImageModel.NANO_BANANA_3,
          batchQaGate,
        )
      : mannequinEditor);

  let locationRefRealisticBuf: Buffer | undefined;
  let rawLocationRefBuf: Buffer | undefined;
  const locationRefRealisticBySet = new Map<string, Buffer>();
  const rawLocationRefBySet = new Map<string, Buffer>();
  const setsSummary: Record<
    string,
    {
      raw_path: string;
      realistic_path: string;
      saved_path: string;
      shared_vault_path?: string;
      generated: boolean;
    }
  > = {};

  const rawLocRefPath = manifest.location_ref_path || "location_ref.png";
  const locRefFullPath = path.join(outDir, rawLocRefPath);
  const locRefRealisticFullPath = path.join(
    outDir,
    "location_ref_realistic.png",
  );

  const explicitSetFilter = options.setIds?.length
    ? new Set(options.setIds.map((s) => s.trim().toLowerCase()))
    : null;

  try {
    const { forceRegenerateLocationRefs, requiredSetIds } =
      resolveLocationRefStylePolicy(
        sequence,
        manifest,
        options.shotId,
        forceRender,
      );
    const multiSetEntries = manifest.location_ref_paths
      ? Object.entries(manifest.location_ref_paths)
      : [];

    if (multiSetEntries.length > 1) {
      manifest.location_ref_realistic_paths =
        manifest.location_ref_realistic_paths || {};

      interface SetRefPlan {
        setId: string;
        relRefPath: string;
        setRefRealisticFilename: string;
        setRefRealisticFullPath: string;
        setRawBuf: Buffer;
        setRefinedBuf?: Buffer;
        generated: boolean;
      }
      const setPlans: SetRefPlan[] = [];
      for (const [setId, relRefPath] of multiSetEntries) {
        const setRefFullPath = path.join(outDir, relRefPath);
        const setRefRealisticFilename = `location_ref_realistic_${setId}.png`;
        const setRefRealisticFullPath = path.join(
          outDir,
          setRefRealisticFilename,
        );
        let setRawBuf: Buffer | null = null;
        try {
          setRawBuf = await fs.readFile(setRefFullPath);
        } catch {
          // ignore missing per-set raw ref
        }
        if (!setRawBuf) continue;
        let setRefinedBuf: Buffer | undefined;
        const matchesExplicit =
          !explicitSetFilter || explicitSetFilter.has(setId.toLowerCase());
        if (!(forceRegenerateLocationRefs && matchesExplicit)) {
          try {
            setRefinedBuf = await fs.readFile(setRefRealisticFullPath);
            console.log(
              `  📸 Loaded cached realistic location reference for "${setId}": ${setRefRealisticFullPath}`,
            );
          } catch {
            if (isSharedVault) {
              const sharedLocPath = path.join(
                vaultDir,
                "locations",
                setId,
                "location_ref_realistic.png",
              );
              try {
                setRefinedBuf = await fs.readFile(sharedLocPath);
                await fs.mkdir(path.dirname(setRefRealisticFullPath), {
                  recursive: true,
                });
                await fs.writeFile(setRefRealisticFullPath, setRefinedBuf);
                console.log(
                  `  📸 Reused series-vault realistic location reference for "${setId}": ${sharedLocPath} -> ${setRefRealisticFullPath}`,
                );
              } catch {
                // generate below
              }
            }
          }
        }
        setPlans.push({
          setId,
          relRefPath,
          setRefRealisticFilename,
          setRefRealisticFullPath,
          setRawBuf,
          setRefinedBuf,
          generated: false,
        });
      }

      const refineSingleSetPlan = async (
        plan: SetRefPlan,
        editorToUse: MannequinEditor,
      ): Promise<void> => {
        const setScene =
          sequence.scenes.find((sc) => sc.standing_set_id === plan.setId) ||
          primaryScene;
        console.log(
          `  📸 Applying realism refinement to master location reference for "${plan.setId}" (${plan.relRefPath})...`,
        );
        let refined = await editorToUse.refineRealism(
          plan.setRawBuf,
          {
            aspectRatio: "16:9",
            imageSize: defaultLocRes,
            outputDir: outDir,
            outputFilename: plan.setRefRealisticFilename,
            interactive: isInteractive,
            qaGate: batchSetup ? batchQaGate : qaGate,
            qaEnabled: ctx.options.qaEnabled !== false,
            ...(stylePack.buffers.length > 0
              ? { stylePackReferences: stylePack.buffers }
              : {}),
            ...(cinematographyLock ? { cinematographyLock } : {}),
          } as any,
          undefined,
          undefined,
          undefined,
          setScene,
        );
        if (refined) {
          if (upscaler && upscaleFactor && upscaleFactor > 1) {
            console.log(
              `  🔍 Upscaling master location reference for "${plan.setId}" (${upscaleFactor}x)...`,
            );
            refined = gpuSemaphore
              ? await gpuSemaphore.run(() =>
                  upscaler.upscaleImage(refined!, upscaleFactor),
                )
              : await upscaler.upscaleImage(refined, upscaleFactor);
          }
          await fs.writeFile(plan.setRefRealisticFullPath, refined);
          console.log(
            `  ✅ Realistic master location reference for "${plan.setId}" saved: ${plan.setRefRealisticFullPath}`,
          );
          if (isSharedVault) {
            const sharedLocPath = path.join(
              vaultDir,
              "locations",
              plan.setId,
              "location_ref_realistic.png",
            );
            await fs.mkdir(path.dirname(sharedLocPath), { recursive: true });
            await fs.writeFile(sharedLocPath, refined);
            console.log(
              `  📁 Synced realistic location reference for "${plan.setId}" to series vault: ${sharedLocPath}`,
            );
          }
          plan.setRefinedBuf = refined;
          plan.generated = true;
        }
      };

      const missingSetPlans = setPlans.filter((p) => {
        if (p.setRefinedBuf) return false;
        if (explicitSetFilter && !explicitSetFilter.has(p.setId.toLowerCase())) {
          return false;
        }
        return !requiredSetIds || requiredSetIds.has(p.setId);
      });

      if (missingSetPlans.length > 0) {
        if (batchSetup) {
          await batchSetup.batchProvider.runWave(
            "location_refs",
            missingSetPlans,
            async (plan) => {
              try {
                await refineSingleSetPlan(plan, batchMannequinEditor);
              } catch (setLocErr) {
                console.warn(
                  `  ⚠️ Failed to process location reference for set "${plan.setId}":`,
                  setLocErr,
                );
              }
            },
          );
        } else {
          for (const plan of missingSetPlans) {
            try {
              await refineSingleSetPlan(plan, mannequinEditor);
            } catch (setLocErr) {
              console.warn(
                `  ⚠️ Failed to process location reference for set "${plan.setId}":`,
                setLocErr,
              );
            }
          }
        }
      }

      for (const plan of setPlans) {
        if (plan.setRefinedBuf) {
          locationRefRealisticBySet.set(plan.setId, plan.setRefinedBuf);
          rawLocationRefBySet.set(plan.setId, plan.setRawBuf);
          const relOut = path.relative(outDir, plan.setRefRealisticFullPath);
          manifest.location_ref_realistic_paths[plan.setId] = relOut;
          setsSummary[plan.setId] = {
            raw_path: plan.relRefPath,
            realistic_path: relOut,
            saved_path: plan.setRefRealisticFullPath,
            ...(isSharedVault
              ? {
                  shared_vault_path: path.join(
                    vaultDir,
                    "locations",
                    plan.setId,
                    "location_ref_realistic.png",
                  ),
                }
              : {}),
            generated: plan.generated,
          };
          if (!locationRefRealisticBuf) {
            locationRefRealisticBuf = plan.setRefinedBuf;
            rawLocationRefBuf = plan.setRawBuf;
            await fs.writeFile(locRefRealisticFullPath, plan.setRefinedBuf);
            manifest.location_ref_realistic_path = path.relative(
              outDir,
              locRefRealisticFullPath,
            );
          }
        }
      }
    } else {
      let rawLocRefBuf: Buffer | null = null;
      try {
        rawLocRefBuf = await fs.readFile(locRefFullPath);
      } catch {
        // raw location ref does not exist
      }

      const singleSetKey =
        multiSetEntries.length === 1
          ? multiSetEntries[0][0]
          : primaryScene.standing_set_id || "default";
      if (rawLocRefBuf) {
        rawLocationRefBuf = rawLocRefBuf;
        let generated = false;
        if (!forceRegenerateLocationRefs) {
          try {
            locationRefRealisticBuf = await fs.readFile(
              locRefRealisticFullPath,
            );
            console.log(
              `  📸 Loaded cached realistic location reference: ${locRefRealisticFullPath}`,
            );
          } catch {
            if (isSharedVault) {
              const sharedLocPath = path.join(
                vaultDir,
                "locations",
                singleSetKey,
                "location_ref_realistic.png",
              );
              try {
                locationRefRealisticBuf = await fs.readFile(sharedLocPath);
                await fs.mkdir(path.dirname(locRefRealisticFullPath), {
                  recursive: true,
                });
                await fs.writeFile(
                  locRefRealisticFullPath,
                  locationRefRealisticBuf,
                );
                console.log(
                  `  📸 Reused series-vault realistic location reference: ${sharedLocPath} -> ${locRefRealisticFullPath}`,
                );
              } catch {
                // cached realistic ref does not exist, will generate below
              }
            }
          }
        }

        if (!locationRefRealisticBuf) {
          console.log(
            `  📸 Applying realism refinement to master location reference (${rawLocRefPath})...`,
          );
          let refinedLocRef = await mannequinEditor.refineRealism(
            rawLocRefBuf,
            {
              aspectRatio: "16:9",
              imageSize: defaultLocRes,
              outputDir: outDir,
              interactive: isInteractive,
              qaGate,
              qaEnabled: ctx.options.qaEnabled !== false,
              ...(stylePack.buffers.length > 0
                ? { stylePackReferences: stylePack.buffers }
                : {}),
              ...(cinematographyLock ? { cinematographyLock } : {}),
            },
            undefined,
            undefined,
            undefined,
            primaryScene,
          );
          if (refinedLocRef) {
            if (upscaler && upscaleFactor && upscaleFactor > 1) {
              console.log(
                `  🔍 Upscaling master location reference (${upscaleFactor}x)...`,
              );
              refinedLocRef = await upscaler.upscaleImage(
                refinedLocRef,
                upscaleFactor,
              );
            }
            await fs.writeFile(locRefRealisticFullPath, refinedLocRef);
            console.log(
              `  ✅ Realistic master location reference saved: ${locRefRealisticFullPath}`,
            );
            if (isSharedVault) {
              const sharedLocPath = path.join(
                vaultDir,
                "locations",
                singleSetKey,
                "location_ref_realistic.png",
              );
              await fs.mkdir(path.dirname(sharedLocPath), { recursive: true });
              await fs.writeFile(sharedLocPath, refinedLocRef);
              console.log(
                `  📁 Synced realistic location reference for "${singleSetKey}" to series vault: ${sharedLocPath}`,
              );
            }
            locationRefRealisticBuf = refinedLocRef;
            generated = true;
          }
        }
        const relRealistic = path.relative(outDir, locRefRealisticFullPath);
        manifest.location_ref_realistic_path = relRealistic;
        setsSummary[singleSetKey] = {
          raw_path: rawLocRefPath,
          realistic_path: relRealistic,
          saved_path: locRefRealisticFullPath,
          ...(isSharedVault
            ? {
                shared_vault_path: path.join(
                  vaultDir,
                  "locations",
                  singleSetKey,
                  "location_ref_realistic.png",
                ),
              }
            : {}),
          generated,
        };
        if (multiSetEntries.length === 1 && locationRefRealisticBuf) {
          const [singleSetId] = multiSetEntries[0];
          const setRefRealisticFullPath = path.join(
            outDir,
            `location_ref_realistic_${singleSetId}.png`,
          );
          await fs.writeFile(setRefRealisticFullPath, locationRefRealisticBuf);
          locationRefRealisticBySet.set(singleSetId, locationRefRealisticBuf);
          if (rawLocRefBuf) {
            rawLocationRefBySet.set(singleSetId, rawLocRefBuf);
          }
          manifest.location_ref_realistic_paths =
            manifest.location_ref_realistic_paths || {};
          manifest.location_ref_realistic_paths[singleSetId] = path.relative(
            outDir,
            setRefRealisticFullPath,
          );
        }
      } else {
        console.warn(
          `  ⚠️ Master location reference (${rawLocRefPath}) not found in ${outDir}. Shots will style without location continuity anchor.`,
        );
      }
    }
  } catch (locErr) {
    console.warn(`  ⚠️ Failed to process master location reference:`, locErr);
  }

  if (options.persistManifest) {
    const manifestPath = path.join(outDir, "render_manifest.json");
    await withFileLock(manifestPath, async () => {
      await writeJsonAtomic(manifestPath, manifest);
    });
  }

  return {
    output_dir: outDir,
    ...(isSharedVault ? { shared_vault_dir: vaultDir } : {}),
    locationRefRealisticBuf,
    rawLocationRefBuf,
    locationRefRealisticBySet,
    rawLocationRefBySet,
    sets: setsSummary,
  };
}
