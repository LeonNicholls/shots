import crypto from "node:crypto";
import { exec } from "node:child_process";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { promisify } from "node:util";
import { execa } from "execa";
import {
  DirectorScene,
  DirectorSequence,
  DirectorSequenceSchema,
  DirectorShot,
} from "../../schemas/director-sequence";
import {
  RenderManifest,
  RenderManifestSchema,
} from "../../schemas/render-manifest";
import { withFileLock, writeJsonAtomic } from "../../utils/atomic-json";
import { buildEDL, exportFCPXML, exportOTIO } from "../../utils/edl-builder";
import {
  annotateSequenceForGeminiTts,
  GeminiTagMode,
  stripGeminiInlineTags,
} from "../../utils/gemini-tts-tagger";
import { collectSequenceWorldStates } from "../continuity-state";
import { normalizeMontageMetadataInSequence } from "../director-shotlist-generator";
import {
  assignGeminiVoices,
  DEFAULT_GEMINI_TTS_MODEL,
  DEFAULT_GEMINI_VOICES_CATALOG,
  fetchGeminiVoiceLibrary,
  GeminiTtsProvider,
} from "../providers/gemini-tts-provider";
import {
  filterVisibleCharactersInFrame,
  hasDirectorSpeakableDialogue,
  matchShotId,
  reconcileVisualDetailsScreenSides,
} from "./prompts";
import {
  extractTableReadGeminiCasting,
  importTableReadAudioClip,
  loadTableReadData,
  matchSequenceToTableRead,
  TableReadShotMatch,
} from "./table-read-reuse";
import { DirectorStageContext } from "./types";
import {
  loadSeriesGeminiVoiceCastSync,
  normalizeSpeakerKey,
  resolveVoiceRef,
  saveSeriesGeminiVoiceCast,
} from "./voice-utils";

const execAsync = promisify(exec);

export function getDistinctStandingSetIds(sequence: DirectorSequence): string[] {
  const ids: string[] = [];
  for (const sc of sequence.scenes || []) {
    const sid = String(sc.standing_set_id || "").trim();
    if (sid && !ids.includes(sid)) {
      ids.push(sid);
    }
  }
  return ids;
}

/**
 * Phase 1: Parse screenplay into minimal shot list format (director_sequence.json)
 */
export async function generateShotList(
ctx: DirectorStageContext,
  scriptPath: string,
  options?: {
    movieId?: string;
    title?: string;
    globalStyle?: string;
    cinematographyLock?: string;
    blendPath?: string;
    setZoneIds?: string[];
    setPropIds?: string[];
    maxShotDurationSec?: number;
  },
): Promise<DirectorSequence> {
  const sequence = await ctx.generator.generateShotList(scriptPath, {
    ...options,
    outputDir: ctx.options.outputDir,
    seriesVaultDir: ctx.options.seriesVaultDir,
    disableSeriesVault: ctx.options.disableSeriesVault,
  });
  const outDir = ctx.getOutputDir(sequence.movie_id);
  await fs.mkdir(outDir, { recursive: true });

  const sequencePath = path.join(outDir, "director_sequence.json");
  await fs.writeFile(sequencePath, JSON.stringify(sequence, null, 2));
  console.log(`📄 Saved director shot list to: ${sequencePath}`);
  if (sequence.metadata?.cinematography_lock) {
    console.log(`🎞️ Cinematography lock: ${sequence.metadata.cinematography_lock}`);
  }

  const worldStates = collectSequenceWorldStates(sequence.scenes);
  if (worldStates.length > 0) {
    const continuityPath = path.join(outDir, "continuity_state.json");
    await fs.writeFile(continuityPath, JSON.stringify(worldStates, null, 2));
    console.log(
      `🧭 Saved continuity world state graph to: ${continuityPath}`,
    );
  }

  const distinctSetIds = getDistinctStandingSetIds(sequence);
  const totalShots = (sequence.scenes || []).reduce(
    (sum, sc) => sum + (sc.shots?.length || 0),
    0,
  );
  if (distinctSetIds.length > 1) {
    console.log(
      `\n🏛️  Multiple sets detected in sequence (${distinctSetIds.length} sets across ${sequence.scenes.length} scene(s), ${totalShots} total shots):`,
    );
    for (const sid of distinctSetIds) {
      const matchingScenes = (sequence.scenes || []).filter(
        (sc) => sc.standing_set_id === sid,
      );
      const shotCount = matchingScenes.reduce(
        (sum, sc) => sum + (sc.shots?.length || 0),
        0,
      );
      const candidateBlend = path.join("blender", "sets", `${sid}.blend`);
      const exists = fsSync.existsSync(path.resolve(candidateBlend));
      console.log(
        `   • ${sid} (${matchingScenes.length} scene(s), ${shotCount} shot(s)) -> ${candidateBlend} [${exists ? "FOUND" : "MISSING"}]`,
      );
    }
    console.log(`👉 Movie ID for next steps: ${sequence.movie_id}`);
    console.log(`👉 Set IDs for next steps:  ${distinctSetIds.join(", ")}`);
    console.log(
      `👉 Next step (stage all sets): npx tsx src/cli.ts director setup --movie-id ${sequence.movie_id}`,
    );
  } else if (distinctSetIds.length === 1) {
    const sid = distinctSetIds[0];
    const candidateBlend = path.join("blender", "sets", `${sid}.blend`);
    console.log(
      `🏛️  Set ID: ${sid} (${sequence.scenes.length} scene(s), ${totalShots} shot(s))`,
    );
    console.log(`👉 Movie ID: ${sequence.movie_id}`);
    console.log(
      `👉 Next step: npx tsx src/cli.ts director setup --movie-id ${sequence.movie_id} --blend ${candidateBlend}`,
    );
  }

  return sequence;
}

/**
 * Phase 1.5: Setup Blender scene with mannequins, deduplicated cameras, and timeline markers
 */
export async function setupBlenderScene(
ctx: DirectorStageContext,
  blendPath: string | undefined,
  sequence: DirectorSequence,
  options?: {
    saveAs?: string;
    skipPreviewRenders?: boolean;
    previewResolution?: string;
    render?: boolean;
    renderEngine?: "EEVEE" | "CYCLES";
    renderResolution?: string;
    forceRender?: boolean;
    setId?: string;
  },
): Promise<string> {
  normalizeMontageMetadataInSequence(sequence);
  const outDir = ctx.getOutputDir(sequence.movie_id);
  const sequencePath = path.join(outDir, "director_sequence.json");
  await fs.mkdir(outDir, { recursive: true });

  // Ensure sequence JSON exists
  await fs.writeFile(sequencePath, JSON.stringify(sequence, null, 2));

  const blenderPath = process.env.BLENDER_PATH || "blender";
  const setupScript = path.resolve("blender/director_setup.py");
  const allDistinctSetIds = getDistinctStandingSetIds(sequence);
  const distinctSetIds = options?.setId
    ? allDistinctSetIds.filter((s) => s.toLowerCase() === options.setId!.trim().toLowerCase())
    : allDistinctSetIds;
  if (options?.setId && distinctSetIds.length === 0) {
    distinctSetIds.push(options.setId.trim());
  }
  const rawBlendList = (blendPath || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  // Multi-set staging when more than 1 distinct standing_set_id is present
  if (distinctSetIds.length > 1) {
    console.log(
      `\n🏛️  Multiple sets detected for staging (${distinctSetIds.length} sets): ${distinctSetIds.join(", ")}`,
    );
    const setPlans: Array<{
      setId: string;
      inputBlendPath: string;
      saveAsPath: string;
    }> = [];
    const missingSetIds: string[] = [];

    for (const setId of distinctSetIds) {
      const matchedProvided = rawBlendList.find((p) => {
        const stem = path.basename(p, ".blend").replace(/_staged$/, "");
        return stem.toLowerCase() === setId.toLowerCase();
      });
      const defaultSetBlend = path.resolve("blender/sets", `${setId}.blend`);
      let candidatePath: string | undefined;

      if (matchedProvided) {
        candidatePath = path.resolve(matchedProvided);
      } else if (fsSync.existsSync(defaultSetBlend)) {
        candidatePath = defaultSetBlend;
      } else if (
        rawBlendList.length === 1 &&
        !distinctSetIds.some((sid) =>
          fsSync.existsSync(path.resolve("blender/sets", `${sid}.blend`)),
        )
      ) {
        // Single explicit .blend path provided (e.g. test fixture) when no catalog .blend files exist
        candidatePath = path.resolve(rawBlendList[0]);
      }

      if (candidatePath) {
        try {
          await fs.access(candidatePath);
          setPlans.push({
            setId,
            inputBlendPath: candidatePath,
            saveAsPath: path.join(outDir, `${setId}_staged.blend`),
          });
        } catch {
          missingSetIds.push(setId);
        }
      } else {
        missingSetIds.push(setId);
      }
    }

    if (missingSetIds.length > 0) {
      console.warn(
        `⚠️  Missing Blender set file(s) for ${missingSetIds.length} set(s): ${missingSetIds.map((id) => `blender/sets/${id}.blend`).join(", ")}`,
      );
      console.warn(
        `   To generate missing set(s): ./blender/sets/generator/.venv/bin/python blender/sets/generator/main.py --set-spec output/set_spec.json --set-id <set_id> --generate-reference --auto-complete`,
      );
    }

    if (setPlans.length === 0) {
      throw new Error(
        `Blender set files not found for multi-set movie (${distinctSetIds.map((id) => `blender/sets/${id}.blend`).join(", ")})`,
      );
    }

    const stagedPaths: string[] = [];
    for (let i = 0; i < setPlans.length; i++) {
      const plan = setPlans[i];
      console.log(
        `\n🎬 [${i + 1}/${setPlans.length}] Staging set '${plan.setId}' (${plan.inputBlendPath} -> ${plan.saveAsPath})...`,
      );
      let cmd = `"${blenderPath}" --background "${plan.inputBlendPath}" --python-exit-code 1 --python "${setupScript}" -- --sequence "${sequencePath}" --blend "${plan.inputBlendPath}" --out-dir "${outDir}" --set-id "${plan.setId}" --save-as "${plan.saveAsPath}"`;
      if (options?.skipPreviewRenders) {
        cmd += ` --skip-preview-renders`;
      }
      if (options?.previewResolution) {
        cmd += ` --preview-resolution "${options.previewResolution}"`;
      }
      if (options?.render) {
        cmd += ` --render`;
        const engine =
          options.renderEngine || ctx.options.renderEngine || "CYCLES";
        cmd += ` --render-engine ${engine}`;
        const res = options.renderResolution || ctx.options.resolution;
        if (res) {
          cmd += ` --render-resolution "${res}"`;
        }
        if (options.forceRender || ctx.options.forceRender) {
          cmd += ` --force-render`;
        }
      }

      console.log(`🎬 Invoking Blender setup command:\n  ${cmd}`);
      const { stdout, stderr } = await execAsync(cmd, {
        maxBuffer: 50 * 1024 * 1024,
      });
      if (stdout) {
        console.log(stdout.trim());
      }
      if (stderr && stderr.trim().length > 0) {
        console.warn(stderr.trim());
      }

      try {
        await fs.access(plan.saveAsPath);
      } catch {
        throw new Error(
          `Blender setup failed: expected staged .blend file was not created at ${plan.saveAsPath}`,
        );
      }
      if (options?.saveAs) {
        const saveAsDir = path.dirname(path.resolve(options.saveAs));
        const mirroredPath = path.join(saveAsDir, `${plan.setId}.blend`);
        if (
          mirroredPath !== path.resolve(plan.saveAsPath) &&
          mirroredPath !== path.resolve(plan.inputBlendPath)
        ) {
          await fs.mkdir(saveAsDir, { recursive: true });
          await fs.copyFile(plan.saveAsPath, mirroredPath);
        }
      }
      stagedPaths.push(plan.saveAsPath);
    }

    try {
      const updatedSeqRaw = await fs.readFile(sequencePath, "utf-8");
      const updatedSeq = DirectorSequenceSchema.parse(
        JSON.parse(updatedSeqRaw),
      );
      sequence.scenes = updatedSeq.scenes;
    } catch {
      // Ignore if sequence reload fails
    }

    console.log(
      `\n✅ Multi-set Blender staging complete (${stagedPaths.length}/${distinctSetIds.length} set(s)):`,
    );
    for (const plan of setPlans) {
      console.log(`   • ${plan.setId} -> ${plan.saveAsPath}`);
    }
    console.log(
      `👉 Next step: npx tsx src/cli.ts director render --movie-id ${sequence.movie_id}`,
    );
    return stagedPaths.join(",");
  }

  const resolvedSingleInput =
    rawBlendList[0] ||
    (distinctSetIds[0]
      ? path.join("blender", "sets", `${distinctSetIds[0]}.blend`)
      : "");
  if (!resolvedSingleInput) {
    throw new Error(
      "No Blender set file specified and no standing_set_id found in sequence.",
    );
  }
  const inputBlendPath = path.resolve(resolvedSingleInput);
  try {
    await fs.access(inputBlendPath);
  } catch {
    throw new Error(`Blender set file not found: ${inputBlendPath}`);
  }
  // Never write back over the source set: default to <outDir>/<set_id>_staged.blend,
  // matching the multi-set branch and the staged-file lookup in renderFromBlender.
  const stagedSetId =
    distinctSetIds[0] ||
    path.basename(inputBlendPath, ".blend").replace(/_staged$/, "");
  const saveAsPath = options?.saveAs
    ? path.resolve(options.saveAs)
    : path.resolve(outDir, `${stagedSetId}_staged.blend`);

  let cmd = `"${blenderPath}" --background "${inputBlendPath}" --python-exit-code 1 --python "${setupScript}" -- --sequence "${sequencePath}" --blend "${inputBlendPath}" --out-dir "${outDir}" --save-as "${saveAsPath}"`;
  if (options?.setId || allDistinctSetIds.length > 1) {
    cmd += ` --set-id "${stagedSetId}"`;
  }
  if (options?.skipPreviewRenders) {
    cmd += ` --skip-preview-renders`;
  }
  if (options?.previewResolution) {
    cmd += ` --preview-resolution "${options.previewResolution}"`;
  }
  if (options?.render) {
    cmd += ` --render`;
    const engine =
      options.renderEngine || ctx.options.renderEngine || "CYCLES";
    cmd += ` --render-engine ${engine}`;
    const res = options.renderResolution || ctx.options.resolution;
    if (res) {
      cmd += ` --render-resolution "${res}"`;
    }
    if (options.forceRender || ctx.options.forceRender) {
      cmd += ` --force-render`;
    }
  }

  console.log(`🎬 Invoking Blender setup command:\n  ${cmd}`);
  const { stdout, stderr } = await execAsync(cmd, {
    maxBuffer: 50 * 1024 * 1024,
  });
  if (stdout) {
    console.log(stdout.trim());
  }
  if (stderr && stderr.trim().length > 0) {
    console.warn(stderr.trim());
  }

  try {
    await fs.access(saveAsPath);
  } catch {
    throw new Error(
      `Blender setup failed: expected staged .blend file was not created at ${saveAsPath}`,
    );
  }

  try {
    const updatedSeqRaw = await fs.readFile(sequencePath, "utf-8");
    const updatedSeq = DirectorSequenceSchema.parse(
      JSON.parse(updatedSeqRaw),
    );
    sequence.scenes = updatedSeq.scenes;
  } catch {
    // Ignore if sequence reload fails
  }

  console.log(`✅ Blender set staging complete: ${saveAsPath}`);
  return saveAsPath;
}

/**
 * Phase 2: Render Blender scene markers bound to cameras (render_markers.py)
 */
export async function renderFromBlender(
ctx: DirectorStageContext,
  blendPath: string | undefined,
  sequence: DirectorSequence,
  options?: { shotId?: string; setId?: string; exportPrevizVideo?: boolean },
): Promise<RenderManifest> {
  normalizeMontageMetadataInSequence(sequence);
  const outDir = ctx.getOutputDir(sequence.movie_id);
  const shotListPath = path.join(outDir, "director_sequence.json");
  await fs.mkdir(outDir, { recursive: true });

  // Save shot list if not already saved
  await fs.writeFile(shotListPath, JSON.stringify(sequence, null, 2));

  const blenderPath = process.env.BLENDER_PATH || "blender";
  const renderScript = path.resolve("blender/render_markers.py");
  const allDistinctSetIds = getDistinctStandingSetIds(sequence);
  const distinctSetIds = options?.setId
    ? allDistinctSetIds.filter((s) => s.toLowerCase() === options.setId!.trim().toLowerCase())
    : allDistinctSetIds;
  if (options?.setId && distinctSetIds.length === 0) {
    distinctSetIds.push(options.setId.trim());
  }
  const rawBlendList = (blendPath || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  if (distinctSetIds.length > 1) {
    let stagedSetsFromManifest: Array<{
      set_id?: string;
      blend_file?: string;
    }> = [];
    try {
      const setupManifestRaw = await fs.readFile(
        path.join(outDir, "setup_manifest.json"),
        "utf-8",
      );
      const setupManifest = JSON.parse(setupManifestRaw);
      if (Array.isArray(setupManifest?.staged_sets)) {
        stagedSetsFromManifest = setupManifest.staged_sets;
      }
    } catch {
      // setup_manifest.json is optional
    }

    const targetSetIds = options?.shotId
      ? distinctSetIds.filter((sid) =>
          (sequence.scenes || []).some(
            (sc) =>
              sc.standing_set_id === sid &&
              (sc.shots || []).some((s) =>
                matchShotId(options.shotId, s.shot_id),
              ),
          ),
        )
      : distinctSetIds;
    const effectiveSetIds =
      targetSetIds.length > 0 ? targetSetIds : distinctSetIds;

    const renderPlans: Array<{ setId: string; resolvedBlendPath: string }> =
      [];
    for (const setId of effectiveSetIds) {
      const fromArg = rawBlendList.find((p) => {
        const stem = path.basename(p, ".blend").replace(/_staged$/, "");
        return stem.toLowerCase() === setId.toLowerCase();
      });
      const fromSetupManifest = stagedSetsFromManifest.find(
        (st) => String(st.set_id || "").toLowerCase() === setId.toLowerCase(),
      )?.blend_file;
      const stagedInOutDir = path.join(outDir, `${setId}_staged.blend`);
      const defaultSetBlend = path.resolve("blender/sets", `${setId}.blend`);

      const candidates = [
        fromArg ? path.resolve(fromArg) : undefined,
        fromSetupManifest ? path.resolve(fromSetupManifest) : undefined,
        fsSync.existsSync(stagedInOutDir) ? stagedInOutDir : undefined,
        fsSync.existsSync(defaultSetBlend) ? defaultSetBlend : undefined,
        rawBlendList.length === 1 ? path.resolve(rawBlendList[0]) : undefined,
      ].filter((c): c is string => Boolean(c));

      let chosen: string | undefined;
      for (const c of candidates) {
        try {
          await fs.access(c);
          chosen = c;
          break;
        } catch {
          // try next candidate
        }
      }
      if (chosen) {
        renderPlans.push({ setId, resolvedBlendPath: chosen });
      } else {
        console.warn(
          `⚠️  Skipping render for set '${setId}': no staged or base .blend file found (checked ${stagedInOutDir} and ${defaultSetBlend}).`,
        );
      }
    }

    if (renderPlans.length === 0) {
      throw new Error(
        `Blender set files not found for multi-set render (${effectiveSetIds.map((id) => `blender/sets/${id}.blend`).join(", ")})`,
      );
    }

    console.log(
      `\n🏛️  Rendering multi-set sequence (${renderPlans.length} set(s)): ${renderPlans.map((p) => p.setId).join(", ")}`,
    );

    for (let i = 0; i < renderPlans.length; i++) {
      const plan = renderPlans[i];
      let cmd = `"${blenderPath}" --background "${plan.resolvedBlendPath}" --python "${renderScript}" -- --out-dir "${outDir}" --shot-list "${shotListPath}" --set-id "${plan.setId}"`;
      const engine = ctx.options.renderEngine || "CYCLES";
      cmd += ` --render-engine ${engine}`;
      if (ctx.options.resolution) {
        cmd += ` --resolution ${ctx.options.resolution}`;
      }
      if (options?.shotId) {
        cmd += ` --shot ${options.shotId}`;
      }
      if (ctx.options.forceRender) {
        cmd += ` --force-render`;
      }
      if (options?.exportPrevizVideo || ctx.options.exportPrevizVideo) {
        cmd += ` --export-previz-video`;
      }

      console.log(
        `\n🎥 [${i + 1}/${renderPlans.length}] Invoking Blender marker render for set '${plan.setId}':\n  ${cmd}`,
      );
      const { stdout, stderr } = await execAsync(cmd, {
        maxBuffer: 50 * 1024 * 1024,
      });
      if (stdout) {
        console.log(stdout.trim());
      }
      if (stderr && stderr.trim().length > 0) {
        console.warn(stderr.trim());
      }
    }
  } else {
    const fallbackSingle =
      rawBlendList[0] ||
      (distinctSetIds[0]
        ? path.join("blender", "sets", `${distinctSetIds[0]}.blend`)
        : "");
    const resolvedBlendPath = path.resolve(fallbackSingle);
    try {
      await fs.access(resolvedBlendPath);
    } catch {
      throw new Error(`Blender set file not found: ${resolvedBlendPath}`);
    }

    let cmd = `"${blenderPath}" --background "${resolvedBlendPath}" --python "${renderScript}" -- --out-dir "${outDir}" --shot-list "${shotListPath}"`;

    const engine = ctx.options.renderEngine || "CYCLES";
    cmd += ` --render-engine ${engine}`;
    if (ctx.options.resolution) {
      cmd += ` --resolution ${ctx.options.resolution}`;
    }
    if (options?.shotId) {
      cmd += ` --shot ${options.shotId}`;
    }
    if (ctx.options.forceRender) {
      cmd += ` --force-render`;
    }
    if (options?.exportPrevizVideo || ctx.options.exportPrevizVideo) {
      cmd += ` --export-previz-video`;
    }

    console.log(`🎥 Invoking Blender marker render command:\n  ${cmd}`);
    const { stdout, stderr } = await execAsync(cmd, {
      maxBuffer: 50 * 1024 * 1024,
    });
    if (stdout) {
      console.log(stdout.trim());
    }
    if (stderr && stderr.trim().length > 0) {
      console.warn(stderr.trim());
    }
  }

  const manifestPath = path.join(outDir, "render_manifest.json");
  const rawManifest = await fs.readFile(manifestPath, "utf-8");
  const manifest = RenderManifestSchema.parse(JSON.parse(rawManifest));

  // Reconcile director_sequence.json with 3D ground-truth metadata (lens_mm, postures, screen_side)
  try {
    const reconciledCount = await reconcileSequenceWithRenderMetadata(ctx, 
      sequence,
      manifest,
      outDir,
    );
    if (reconciledCount > 0) {
      await fs.writeFile(shotListPath, JSON.stringify(sequence, null, 2));
      console.log(
        `🔄 Reconciled ${reconciledCount} shot(s) in director_sequence.json with 3D Blender metadata.`,
      );
    }
  } catch (recErr) {
    console.warn(`  ⚠️ Sequence metadata reconciliation skipped:`, recErr);
  }

  // Generate standalone local HTML preview contact sheet (no web server required)
  try {
    const htmlPath = await generateRenderPreviewHtml(ctx, 
      sequence,
      manifest,
      outDir,
    );
    console.log(`🖼  Render preview HTML written to: ${htmlPath}`);
  } catch (htmlErr) {
    console.warn(`  ⚠️ Render preview HTML generation skipped:`, htmlErr);
  }

  console.log(
    `✅ Render phase complete. Processed ${manifest.shots.length} shots.`,
  );
  return manifest;
}

/**
 * Generates a standalone local HTML file (`render_preview.html`) in `outDir`
 * using relative file paths so all rendered `beauty.png` / `beauty_mid.png` / `beauty_end.png`
 * (plus optional depth, ID pass, and styled images) can be inspected directly via `file://`
 * without running a web server.
 */
export async function generateRenderPreviewHtml(
ctx: DirectorStageContext,
  sequence: DirectorSequence,
  manifest: RenderManifest,
  outDirOverride?: string,
): Promise<string> {
  const outDir = outDirOverride || ctx.getOutputDir(sequence.movie_id);
  const seqShotsMap = new Map<string, DirectorShot>();
  for (const sc of sequence.scenes || []) {
    for (const s of sc?.shots || []) {
      seqShotsMap.set(s.shot_id, s);
    }
  }

  const esc = (val: unknown): string =>
    String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");

  const toRelPosix = (p?: string | null): string | null => {
    if (!p) return null;
    const rel = path.isAbsolute(p) ? path.relative(outDir, p) : p;
    return rel.split(path.sep).join("/");
  };

  const readJsonSafe = async (relOrAbs?: string | null): Promise<any> => {
    if (!relOrAbs) return null;
    try {
      const full = path.isAbsolute(relOrAbs)
        ? relOrAbs
        : path.join(outDir, relOrAbs);
      return JSON.parse(await fs.readFile(full, "utf-8"));
    } catch {
      return null;
    }
  };

  const formatMetaPills = (meta: any): string => {
    if (!meta) return "";
    const chars: any[] = Array.isArray(meta.characters_in_frame)
      ? meta.characters_in_frame
      : [];
    const props: any[] = Array.isArray(meta.props_in_frame)
      ? meta.props_in_frame
      : [];
    const charPills =
      chars.length > 0
        ? chars
            .map((c) => {
              const details = [c.screen_side, c.posture, c.facing_direction]
                .filter(Boolean)
                .join(" · ");
              return `<span class="pill pill-char" title="${esc(details)}">👤 ${esc(c.character_id)}${details ? ` <small>(${esc(details)})</small>` : ""}</span>`;
            })
            .join("")
        : `<span class="pill pill-empty">0 chars in frame</span>`;
    const propPills = props
      .map((p) => `<span class="pill pill-prop">🏺 ${esc(p.prop_id)}</span>`)
      .join("");
    return `<div class="meta-pills">${charPills}${propPills}</div>`;
  };

  let movingCount = 0;
  let threeFrameCount = 0;
  let twoFrameCount = 0;
  let staticCount = 0;
  const cardHtmlList: string[] = [];

  for (const mShot of manifest.shots) {
    const sShot = seqShotsMap.get(mShot.shot_id);
    const movement = (
      sShot?.camera_movement || (mShot.beauty_end_path ? "moving" : "static")
    ).trim();
    const isStatic = !mShot.beauty_end_path;
    if (isStatic) {
      staticCount++;
    } else {
      movingCount++;
      if (mShot.beauty_mid_path) threeFrameCount++;
      else twoFrameCount++;
    }

    const metaStart = await readJsonSafe(mShot.metadata_path);
    const metaMid = await readJsonSafe(mShot.metadata_mid_path);
    const metaEnd = await readJsonSafe(mShot.metadata_end_path);
    const isMontageShot = Boolean((sShot as any)?.is_montage || metaStart?.is_montage);

    const beautyStart = toRelPosix(mShot.beauty_path);
    const beautyMid = toRelPosix(mShot.beauty_mid_path);
    const beautyEnd = toRelPosix(mShot.beauty_end_path);

    const depthStart = toRelPosix(mShot.depth_path);
    const depthMid = toRelPosix(mShot.depth_mid_path);
    const depthEnd = toRelPosix(mShot.depth_end_path);

    const idStart = toRelPosix(mShot.id_pass_path);
    const idMid = toRelPosix(mShot.id_pass_mid_path);
    const idEnd = toRelPosix(mShot.id_pass_end_path);

    const resolveExistingRel = (
      relPath: string | null | undefined,
      fallbackRel: string,
    ): string | null => {
      const candidate = toRelPosix(relPath);
      if (candidate && fsSync.existsSync(path.join(outDir, candidate))) {
        return candidate;
      }
      if (fsSync.existsSync(path.join(outDir, fallbackRel))) {
        return fallbackRel.split(path.sep).join("/");
      }
      return candidate;
    };

    const styledStart = resolveExistingRel(
      mShot.styled_path,
      path.join("shots", mShot.shot_id, "styled_base.png"),
    );
    const styledMid = beautyMid
      ? resolveExistingRel(
          mShot.styled_mid_path,
          path.join("shots", mShot.shot_id, "styled_mid.png"),
        )
      : null;
    const styledEnd = beautyEnd
      ? resolveExistingRel(
          mShot.styled_end_path,
          path.join("shots", mShot.shot_id, "styled_end.png"),
        )
      : null;

    const shotType = sShot?.shot_type || "";
    const subject = sShot?.subject || "";
    const beatLabel =
      sShot?.end_beat && sShot.end_beat !== sShot.beat
        ? `${sShot.beat} → ${sShot.end_beat}`
        : sShot?.beat || "";
    const lensMm = metaStart?.camera?.focal_length_mm
      ? `${Math.round(metaStart.camera.focal_length_mm)}mm`
      : sShot?.lens_mm
        ? `${sShot.lens_mm}mm`
        : "";
    const durStr = sShot?.target_duration_seconds
      ? `${sShot.target_duration_seconds}s`
      : "";

    const renderFrameBox = (
      label: string,
      frameNum: number | null | undefined,
      beautyRel: string | null,
      depthRel: string | null,
      idRel: string | null,
      styledRel: string | null,
      metaObj: any,
    ): string => {
      if (!beautyRel) return "";
      const frameTag =
        frameNum !== null && frameNum !== undefined
          ? ` (Frame ${frameNum})`
          : "";
      return `
        <div class="frame-col">
          <div class="frame-label">${esc(label)}${esc(frameTag)}</div>
          <a class="img-link" href="${esc(beautyRel)}" data-lightbox="${esc(beautyRel)}" data-caption="${esc(mShot.shot_id)} — ${esc(label)}${esc(frameTag)} (${esc(mShot.camera_name)})">
            <img src="${esc(beautyRel)}" alt="${esc(mShot.shot_id)} ${esc(label)}" loading="lazy" />
          </a>
          ${formatMetaPills(metaObj)}
          ${
            styledRel
              ? `
            <div class="aux-pass styled-pass">
              <div class="aux-label">✨ Styled (${esc(label)})</div>
              <a class="img-link" href="${esc(styledRel)}" data-lightbox="${esc(styledRel)}" data-caption="${esc(mShot.shot_id)} — Styled ${esc(label)}">
                <img src="${esc(styledRel)}" alt="${esc(mShot.shot_id)} Styled ${esc(label)}" loading="lazy" />
              </a>
            </div>
          `
              : ""
          }
          ${
            depthRel || idRel
              ? `
            <div class="aux-pass tech-pass">
              ${
                depthRel
                  ? `
                <div class="tech-item">
                  <div class="aux-label">Depth</div>
                  <a class="img-link" href="${esc(depthRel)}" data-lightbox="${esc(depthRel)}" data-caption="${esc(mShot.shot_id)} — Depth ${esc(label)}">
                    <img src="${esc(depthRel)}" alt="Depth" loading="lazy" />
                  </a>
                </div>
              `
                  : ""
              }
              ${
                idRel
                  ? `
                <div class="tech-item">
                  <div class="aux-label">ID Pass</div>
                  <a class="img-link" href="${esc(idRel)}" data-lightbox="${esc(idRel)}" data-caption="${esc(mShot.shot_id)} — ID Pass ${esc(label)}">
                    <img src="${esc(idRel)}" alt="ID Pass" loading="lazy" />
                  </a>
                </div>
              `
                  : ""
              }
            </div>
          `
              : ""
          }
        </div>
      `;
    };

    const framesHtml = [
      renderFrameBox(
        isMontageShot ? "Set-Free Montage Slate" : "Start Frame",
        mShot.marker_frame,
        beautyStart,
        depthStart,
        idStart,
        styledStart,
        metaStart,
      ),
      renderFrameBox(
        "Midpoint Frame",
        mShot.mid_frame,
        beautyMid,
        depthMid,
        idMid,
        styledMid,
        metaMid,
      ),
      renderFrameBox(
        "End Frame",
        mShot.end_frame,
        beautyEnd,
        depthEnd,
        idEnd,
        styledEnd,
        metaEnd,
      ),
    ]
      .filter(Boolean)
      .join("");

    const dialogueHtml = sShot?.dialogue?.text
      ? `<div class="shot-dialogue">🗣 <strong>${esc(sShot.dialogue.speaker_id)}:</strong> &ldquo;${esc(sShot.dialogue.text)}&rdquo;</div>`
      : "";

    const shotSetId = mShot.set_id || "";
    const hasMultiSets = Boolean(
      manifest.location_ref_paths &&
      Object.keys(manifest.location_ref_paths).length > 1,
    );

    cardHtmlList.push(`
      <section class="shot-card ${isStatic ? "is-static" : "is-moving"}" id="${esc(mShot.shot_id)}" data-movement="${isStatic ? "static" : "moving"}">
        <div class="shot-header">
          <div class="shot-title-group">
            <span class="shot-id">${esc(mShot.shot_id)}</span>
            ${shotType ? `<span class="badge badge-type">${esc(shotType)}</span>` : ""}
            ${subject ? `<span class="badge badge-subj">${esc(subject)}</span>` : ""}
            <span class="badge ${isStatic ? "badge-static" : "badge-moving"}">${esc(movement)}</span>
            ${lensMm ? `<span class="badge badge-meta">${esc(lensMm)}</span>` : ""}
            ${durStr ? `<span class="badge badge-meta">⏱ ${esc(durStr)}</span>` : ""}
            ${beatLabel ? `<span class="badge badge-beat">${esc(beatLabel)}</span>` : ""}
            ${isMontageShot ? `<span class="badge badge-beat">🎞 MONTAGE (SET-FREE)</span>` : ""}
            ${hasMultiSets && shotSetId ? `<span class="badge badge-beat">🏛️ ${esc(shotSetId)}</span>` : ""}
          </div>
          <div class="shot-cam">🎥 <code>${esc(mShot.camera_name)}</code></div>
        </div>
        ${sShot?.visual_details ? `<div class="shot-desc">${esc(sShot.visual_details)}</div>` : ""}
        ${dialogueHtml}
        <div class="frames-grid cols-${[beautyStart, beautyMid, beautyEnd].filter(Boolean).length}">
          ${framesHtml}
        </div>
      </section>
    `);
  }

  const locBannerEntries: Array<{
    setId?: string;
    rawRel: string;
    realRel: string | null;
  }> = [];
  const locPathsEntries = manifest.location_ref_paths
    ? Object.entries(manifest.location_ref_paths)
    : [];
  if (locPathsEntries.length > 0) {
    for (const [setId, rawPath] of locPathsEntries) {
      const rawRel = toRelPosix(rawPath);
      if (!rawRel) continue;
      const explicitRealRel = toRelPosix(
        manifest.location_ref_realistic_paths?.[setId],
      );
      const fallbackPerSetReal = `location_ref_realistic_${setId}.png`;
      const fallbackSingleReal =
        locPathsEntries.length === 1 ? "location_ref_realistic.png" : null;
      const realRel =
        (explicitRealRel &&
        fsSync.existsSync(path.join(outDir, explicitRealRel))
          ? explicitRealRel
          : null) ||
        (fsSync.existsSync(path.join(outDir, fallbackPerSetReal))
          ? fallbackPerSetReal
          : null) ||
        (fallbackSingleReal &&
        fsSync.existsSync(path.join(outDir, fallbackSingleReal))
          ? fallbackSingleReal
          : null) ||
        explicitRealRel;
      locBannerEntries.push({
        setId: locPathsEntries.length > 1 ? setId : undefined,
        rawRel,
        realRel,
      });
    }
  } else {
    const locRefRel = toRelPosix(manifest.location_ref_path);
    const locRefRealRel =
      toRelPosix(manifest.location_ref_realistic_path) ||
      (fsSync.existsSync(path.join(outDir, "location_ref_realistic.png"))
        ? "location_ref_realistic.png"
        : null);
    if (locRefRel) {
      locBannerEntries.push({ rawRel: locRefRel, realRel: locRefRealRel });
    }
  }

  const distinctSets = Array.from(
    new Set(
      (sequence.scenes || [])
        .map((sc) => sc.standing_set_id)
        .filter((id): id is string => Boolean(id)),
    ),
  );
  const sceneSummary =
    sequence.scenes && sequence.scenes.length > 1
      ? distinctSets.length > 1
        ? `${sequence.scenes.length} scenes (${distinctSets.join(", ")})`
        : `${sequence.scenes.length} scenes`
      : manifest.scene_id;

  const html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Director Render Preview — ${esc(manifest.movie_id)}</title>
<style>
  :root {
    --bg: #0f1115;
    --card: #171a21;
    --border: #2a2f3d;
    --text: #e6e9f0;
    --muted: #9aa3b5;
    --accent: #4f8cff;
    --moving: #f59e0b;
    --static: #10b981;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    padding: 20px 28px 60px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.45;
  }
  header {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    padding-bottom: 18px;
    margin-bottom: 22px;
    border-bottom: 1px solid var(--border);
  }
  h1 { margin: 0; font-size: 1.35rem; }
  .subtitle { color: var(--muted); font-size: 0.88rem; margin-top: 4px; }
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
    position: sticky;
    top: 0;
    z-index: 20;
    background: rgba(15, 17, 21, 0.92);
    backdrop-filter: blur(8px);
    padding: 10px 0;
    margin-bottom: 18px;
    border-bottom: 1px solid var(--border);
  }
  .btn {
    background: var(--card);
    color: var(--text);
    border: 1px solid var(--border);
    padding: 6px 12px;
    border-radius: 6px;
    cursor: pointer;
    font-size: 0.85rem;
  }
  .btn.active {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
    font-weight: 600;
  }
  label.toggle {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 0.85rem;
    color: var(--muted);
    cursor: pointer;
    margin-left: 8px;
  }
  .loc-banner {
    display: flex;
    gap: 16px;
    flex-wrap: wrap;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px;
    margin-bottom: 22px;
  }
  .loc-banner .loc-item {
    flex: 1 1 320px;
    max-width: 480px;
  }
  .loc-banner img {
    width: 100%;
    border-radius: 6px;
    border: 1px solid var(--border);
    display: block;
  }
  .shots-list {
    display: flex;
    flex-direction: column;
    gap: 20px;
  }
  .shot-card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px;
  }
  .shot-card.is-moving {
    border-left: 4px solid var(--moving);
  }
  .shot-card.is-static {
    border-left: 4px solid var(--static);
  }
  .shot-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 8px;
  }
  .shot-title-group {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
  }
  .shot-id {
    font-weight: 700;
    font-size: 1.05rem;
    color: #fff;
  }
  .badge {
    font-size: 0.75rem;
    padding: 2px 8px;
    border-radius: 4px;
    font-weight: 600;
    background: #252a36;
    color: var(--text);
  }
  .badge-type { background: #1e3a8a; color: #bfdbfe; }
  .badge-subj { background: #312e81; color: #ddd6fe; }
  .badge-moving { background: rgba(245, 158, 11, 0.2); color: #fcd34d; border: 1px solid rgba(245, 158, 11, 0.4); }
  .badge-static { background: rgba(16, 185, 129, 0.15); color: #6ee7b7; border: 1px solid rgba(16, 185, 129, 0.35); }
  .badge-beat { background: #27272a; color: #d4d4d8; }
  .shot-cam { color: var(--muted); font-size: 0.85rem; }
  .shot-desc { color: #cbd5e1; font-size: 0.9rem; margin-bottom: 6px; }
  .shot-dialogue {
    background: rgba(79, 140, 255, 0.08);
    border-left: 3px solid var(--accent);
    padding: 6px 10px;
    margin-bottom: 10px;
    font-size: 0.88rem;
    border-radius: 0 4px 4px 0;
  }
  .frames-grid {
    display: grid;
    gap: 14px;
    margin-top: 10px;
  }
  .frames-grid.cols-1 { grid-template-columns: minmax(280px, 640px); }
  .frames-grid.cols-2 { grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); }
  .frames-grid.cols-3 { grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); }
  .frame-col {
    background: #111318;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px;
  }
  .frame-label {
    font-size: 0.8rem;
    font-weight: 600;
    color: var(--muted);
    margin-bottom: 6px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
  .frame-col img {
    width: 100%;
    aspect-ratio: 16 / 9;
    object-fit: cover;
    border-radius: 5px;
    display: block;
    background: #08090c;
    cursor: zoom-in;
  }
  .meta-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
    margin-top: 8px;
  }
  .pill {
    font-size: 0.73rem;
    padding: 2px 7px;
    border-radius: 4px;
    background: #1e2330;
    color: #cbd5e1;
  }
  .pill-char { background: rgba(59, 130, 246, 0.16); color: #93c5fd; }
  .pill-prop { background: rgba(168, 85, 247, 0.16); color: #d8b4fe; }
  .pill-empty { background: rgba(239, 68, 68, 0.16); color: #fca5a5; }
  .aux-pass { margin-top: 10px; padding-top: 8px; border-top: 1px dashed var(--border); }
  .aux-label { font-size: 0.75rem; color: var(--muted); margin-bottom: 4px; }
  .tech-pass { display: none; gap: 8px; }
  body.show-tech .tech-pass { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); }
  body.hide-styled .styled-pass { display: none; }
  /* Lightbox */
  #lightbox {
    display: none;
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.9);
    z-index: 100;
    flex-direction: column;
    justify-content: center;
    align-items: center;
    padding: 24px;
  }
  #lightbox.open { display: flex; }
  #lightbox img {
    max-width: 95vw;
    max-height: 85vh;
    border-radius: 6px;
    box-shadow: 0 12px 40px rgba(0,0,0,0.6);
  }
  #lightbox-caption {
    margin-top: 12px;
    color: #fff;
    font-size: 0.95rem;
  }
</style>
</head>
<body>
<header>
  <div>
    <h1>🎬 Director 3D Render Preview — <code>${esc(manifest.movie_id)}</code></h1>
    <div class="subtitle">
      Scene: <strong>${esc(sceneSummary)}</strong> · Engine: <strong>${esc(manifest.render_engine || "CYCLES")}</strong> · Resolution: <strong>${esc(Array.isArray(manifest.resolution) ? manifest.resolution.join("×") : "1920×1080")}</strong> · Total Shots: <strong>${manifest.shots.length}</strong> (${threeFrameCount} 3-frame, ${twoFrameCount} 2-frame, ${staticCount} static)
    </div>
  </div>
</header>

<div class="toolbar">
  <button class="btn active" data-filter="all">All Shots (${manifest.shots.length})</button>
  <button class="btn" data-filter="moving">Moving Shots (${movingCount})</button>
  <button class="btn" data-filter="static">Static Shots (${staticCount})</button>
  <label class="toggle">
    <input type="checkbox" id="toggle-tech" /> Show Depth &amp; ID Passes
  </label>
  <label class="toggle">
    <input type="checkbox" id="toggle-styled" checked /> Show Styled Frames (if present)
  </label>
</div>

${locBannerEntries
  .map(
    ({ setId, rawRel, realRel }) => `
  <div class="loc-banner">
    <div class="loc-item">
      <div class="frame-label">📍 Master Location Reference${setId ? ` — ${esc(setId)}` : ""} (CAM_Master Frame 0)</div>
      <a class="img-link" href="${esc(rawRel)}" data-lightbox="${esc(rawRel)}" data-caption="Location Reference${setId ? ` (${esc(setId)})` : ""} (CAM_Master)">
        <img src="${esc(rawRel)}" alt="Location Reference${setId ? ` (${esc(setId)})` : ""}" />
      </a>
    </div>
    ${
      realRel
        ? `
      <div class="loc-item">
        <div class="frame-label">✨ Styled Master Location Reference${setId ? ` — ${esc(setId)}` : ""}</div>
        <a class="img-link" href="${esc(realRel)}" data-lightbox="${esc(realRel)}" data-caption="Styled Master Location Reference${setId ? ` (${esc(setId)})` : ""}">
          <img src="${esc(realRel)}" alt="Styled Location Reference${setId ? ` (${esc(setId)})` : ""}" />
        </a>
      </div>
    `
        : ""
    }
  </div>
`,
  )
  .join("\n")}

<main class="shots-list">
  ${cardHtmlList.join("\n")}
</main>

<div id="lightbox">
  <img id="lightbox-img" src="" alt="" />
  <div id="lightbox-caption"></div>
</div>

<script>
  // Filter buttons
  const buttons = document.querySelectorAll('.toolbar .btn[data-filter]');
  const cards = document.querySelectorAll('.shot-card');
  buttons.forEach(btn => {
    btn.addEventListener('click', () => {
      buttons.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const mode = btn.getAttribute('data-filter');
      cards.forEach(card => {
        if (mode === 'all' || card.getAttribute('data-movement') === mode) {
          card.style.display = '';
        } else {
          card.style.display = 'none';
        }
      });
    });
  });

  // Toggles
  document.getElementById('toggle-tech').addEventListener('change', (e) => {
    document.body.classList.toggle('show-tech', e.target.checked);
  });
  document.getElementById('toggle-styled').addEventListener('change', (e) => {
    document.body.classList.toggle('hide-styled', !e.target.checked);
  });

  // Lightbox with arrow navigation
  const lightbox = document.getElementById('lightbox');
  const lbImg = document.getElementById('lightbox-img');
  const lbCap = document.getElementById('lightbox-caption');
  const links = Array.from(document.querySelectorAll('a[data-lightbox]'));
  let currentIndex = -1;

  function openLightbox(idx) {
    if (idx < 0 || idx >= links.length) return;
    currentIndex = idx;
    const link = links[idx];
    lbImg.src = link.getAttribute('data-lightbox');
    lbCap.textContent = link.getAttribute('data-caption') || '';
    lightbox.classList.add('open');
  }

  links.forEach((link, idx) => {
    link.addEventListener('click', (e) => {
      e.preventDefault();
      openLightbox(idx);
    });
  });

  lightbox.addEventListener('click', () => {
    lightbox.classList.remove('open');
  });

  window.addEventListener('keydown', (e) => {
    if (!lightbox.classList.contains('open')) return;
    if (e.key === 'Escape') lightbox.classList.remove('open');
    if (e.key === 'ArrowRight') openLightbox((currentIndex + 1) % links.length);
    if (e.key === 'ArrowLeft') openLightbox((currentIndex - 1 + links.length) % links.length);
  });
</script>
</body>
</html>`;

  const htmlPath = path.join(outDir, "render_preview.html");
  await fs.writeFile(htmlPath, html, "utf-8");
  return htmlPath;
}

/**
 * Synchronizes `director_sequence.json` fields (`lens_mm`, `camera.focal_length_mm`,
 * `character_postures`, and reversed left/right screen-side descriptions in `visual_details`)
 * with the 3D ground-truth `shots/<shot_id>/metadata.json` written by Blender.
 */
export async function reconcileSequenceWithRenderMetadata(
ctx: DirectorStageContext,
  sequence: DirectorSequence,
  manifest: RenderManifest,
  outDirOverride?: string,
): Promise<number> {
  const outDir = outDirOverride || ctx.getOutputDir(sequence.movie_id);
  if (!sequence.scenes || sequence.scenes.length === 0) return 0;

  let updatedShots = 0;
  const allShots = sequence.scenes.flatMap((sc) => sc.shots || []);

  for (const shot of allShots) {
    const manifestShot = manifest.shots.find(
      (s) => s.shot_id === shot.shot_id,
    );
    if (!manifestShot?.metadata_path) continue;

    let blenderMeta: any;
    try {
      const metaFull = path.isAbsolute(manifestShot.metadata_path)
        ? manifestShot.metadata_path
        : path.join(outDir, manifestShot.metadata_path);
      blenderMeta = JSON.parse(await fs.readFile(metaFull, "utf-8"));
    } catch {
      continue;
    }

    let changed = false;

    // 0. Enforce single-frame static invariant: if Blender rendered a single static frame
    // (end_frame == null && !beauty_end_path && mid_frame == null && !beauty_mid_path),
    // force camera_movement to "static" so video models are never instructed to dolly/track/arc from a single frame.
    const hasMultiFrameRender = Boolean(
      manifestShot.end_frame != null ||
      manifestShot.beauty_end_path != null ||
      manifestShot.mid_frame != null ||
      manifestShot.beauty_mid_path != null,
    );
    if (!hasMultiFrameRender) {
      if (
        (shot.camera_movement || "static").trim().toLowerCase() !== "static"
      ) {
        shot.camera_movement = "static";
        changed = true;
      }
      if (
        shot.camera &&
        typeof shot.camera === "object" &&
        ((shot.camera as any).camera_movement || "static")
          .trim()
          .toLowerCase() !== "static"
      ) {
        (shot.camera as any).camera_movement = "static";
        changed = true;
      }
    }

    // 1. Sync lens_mm and camera.focal_length_mm from rendered 3D camera
    const renderedLens = blenderMeta?.camera?.focal_length_mm;
    if (
      typeof renderedLens === "number" &&
      Number.isFinite(renderedLens) &&
      renderedLens > 0
    ) {
      const roundedLens = Math.round(renderedLens);
      if (shot.lens_mm !== roundedLens) {
        shot.lens_mm = roundedLens;
        changed = true;
      }
      if (shot.camera && shot.camera.focal_length_mm !== roundedLens) {
        shot.camera.focal_length_mm = roundedLens;
        changed = true;
      }
    }

    // 2. Sync character postures and screen sides from characters_in_frame
    const visibleChars = filterVisibleCharactersInFrame(
      blenderMeta?.characters_in_frame,
      shot.shot_type,
    );
    if (visibleChars.length > 0) {
      if (!shot.character_postures) {
        shot.character_postures = {};
      }
      for (const c of visibleChars) {
        if (
          c.character_id &&
          (c.posture === "standing" || c.posture === "seated")
        ) {
          if (shot.character_postures[c.character_id] !== c.posture) {
            shot.character_postures[c.character_id] = c.posture;
            changed = true;
          }
        }
      }

      // 3. Sync 3D ground-truth look_direction on character-subject shots from partner_screen_direction
      const subjUpper = String(shot.subject || "")
        .toUpperCase()
        .trim();
      const subjectMetaChar =
        visibleChars.length === 1 &&
        ["MS", "MCU", "CU", "ECU"].includes(
          (shot.shot_type || "").toUpperCase(),
        )
          ? visibleChars[0]
          : subjUpper
            ? visibleChars.find(
                (c) =>
                  String(c.character_id || "").toUpperCase() === subjUpper,
              )
            : undefined;
      if (subjectMetaChar) {
        const renderedLookDir = subjectMetaChar.partner_screen_direction;
        if (
          (renderedLookDir === "frame_left" ||
            renderedLookDir === "frame_right") &&
          shot.look_direction !== renderedLookDir
        ) {
          shot.look_direction = renderedLookDir;
          changed = true;
        }
      }

      // 4. Reconcile reversed left/right screen-side descriptions in visual_details
      if (shot.visual_details) {
        const reconciledDetails = reconcileVisualDetailsScreenSides(
          shot.visual_details,
          visibleChars,
        );
        if (reconciledDetails !== shot.visual_details) {
          shot.visual_details = reconciledDetails;
          changed = true;
        }
      }
    }

    if (changed) {
      updatedShots++;
    }
  }

  return updatedShots;
}

/**
 * Prunes duplicate non-dialogue prop INSERT shots and optional lower-priority
 * non-dialogue coverage ("should" / "could") while preserving all dialogue shots,
 * the opening establishing shot, and existing shot_id numbering.
 */
export function pruneSequence(
ctx: DirectorStageContext,
  sequence: DirectorSequence,
  manifest?: RenderManifest,
  options?: { minPriority?: "must" | "should" | "all" },
): {
  sequence: DirectorSequence;
  manifest?: RenderManifest;
  removedShotIds: string[];
} {
  const minPriority =
    options?.minPriority || ctx.options.minPriority || "all";
  if (!sequence.scenes || sequence.scenes.length === 0) {
    return { sequence, manifest, removedShotIds: [] };
  }

  const seenPropInserts = new Set<string>();
  const propNames = new Set(
    (sequence.props || []).map((p) => p.id.toUpperCase()),
  );
  const manifestCameraByShotId = new Map<string, string>(
    (manifest?.shots || []).map((ms) => [ms.shot_id, ms.camera_name || ""]),
  );
  const removedShotIds: string[] = [];
  const allKeptIds = new Set<string>();
  let globalIdx = 0;

  for (const scene of sequence.scenes) {
    const keptShots: DirectorShot[] = [];
    for (let idx = 0; idx < (scene.shots || []).length; idx++) {
      const shot = scene.shots[idx];
      const hasDialogue = hasDirectorSpeakableDialogue(shot.dialogue);
      const isOpeningShot = globalIdx === 0;
      globalIdx++;

      // Always keep opening shot and any shot with speakable dialogue
      if (isOpeningShot || hasDialogue) {
        if (shot.shot_type === "INSERT" || shot.shot_type === "ECU") {
          const subj = (shot.subject || "").toUpperCase().trim();
          if (subj) seenPropInserts.add(subj);
        }
        keptShots.push(shot);
        allKeptIds.add(shot.shot_id);
        continue;
      }

      // Deduplicate non-dialogue prop INSERT/ECU shots across the sequence
      const subj = (shot.subject || "").toUpperCase().trim();
      const isPropInsert =
        shot.shot_type === "INSERT" ||
        (shot.shot_type === "ECU" && propNames.has(subj)) ||
        (manifestCameraByShotId.get(shot.shot_id) || "").startsWith(
          "CAM_Insert_",
        );
      if (isPropInsert && subj) {
        if (seenPropInserts.has(subj)) {
          removedShotIds.push(shot.shot_id);
          continue;
        }
        seenPropInserts.add(subj);
      }

      // Filter by director_priority if requested
      const priority = shot.director_priority || "must";
      if (minPriority === "must" && priority !== "must") {
        removedShotIds.push(shot.shot_id);
        continue;
      }
      if (minPriority === "should" && priority === "could") {
        removedShotIds.push(shot.shot_id);
        continue;
      }

      keptShots.push(shot);
      allKeptIds.add(shot.shot_id);
    }

    if (keptShots.length !== (scene.shots || []).length) {
      scene.shots = keptShots;
      if (scene.relational_blocking?.shots) {
        scene.relational_blocking.shots =
          scene.relational_blocking.shots.filter((s) =>
            allKeptIds.has(s.shot_id),
          );
      }
    }
  }

  if (removedShotIds.length > 0 && manifest) {
    manifest.shots = manifest.shots.filter((s) => allKeptIds.has(s.shot_id));
  }

  return { sequence, manifest, removedShotIds };
}

/**
 * Loads `director_sequence.json` (and `render_manifest.json` if present) for `movieId`,
 * prunes duplicate prop inserts and low-priority coverage, backs up the original files,
 * and writes the pruned files to disk.
 */
export async function pruneMovieSequence(
ctx: DirectorStageContext,
  movieId: string,
  options?: { minPriority?: "must" | "should" | "all" },
): Promise<{ keptCount: number; removedShotIds: string[] }> {
  const outDir = ctx.getOutputDir(movieId);
  const sequencePath = path.join(outDir, "director_sequence.json");
  const manifestPath = path.join(outDir, "render_manifest.json");

  const rawSeq = await fs.readFile(sequencePath, "utf-8");
  const sequence = DirectorSequenceSchema.parse(JSON.parse(rawSeq));

  let manifest: RenderManifest | undefined;
  try {
    const rawManifest = await fs.readFile(manifestPath, "utf-8");
    manifest = RenderManifestSchema.parse(JSON.parse(rawManifest));
  } catch {
    // render_manifest.json is optional if pruning before render
  }

  const result = pruneSequence(ctx, sequence, manifest, options);
  if (result.removedShotIds.length > 0) {
    const backupSeqPath = path.join(
      outDir,
      "director_sequence.unpruned.json",
    );
    if (!fsSync.existsSync(backupSeqPath)) {
      await fs.writeFile(backupSeqPath, rawSeq);
    }
    await withFileLock(sequencePath, async () => {
      await writeJsonAtomic(sequencePath, sequence);
    });
    if (manifest) {
      await withFileLock(manifestPath, async () => {
        await writeJsonAtomic(manifestPath, manifest);
      });
    }
  }

  const keptCount = (sequence.scenes || []).reduce(
    (sum, sc) => sum + (sc.shots?.length || 0),
    0,
  );
  return { keptCount, removedShotIds: result.removedShotIds };
}

export interface StoryboardStageOptions {
  ttsEngine?: "kokoro" | "gemini";
  ttsModel?: string;
  tableReadPath?: string;
  tagMode?: GeminiTagMode;
  maxCostUsd?: number;
  ttsConcurrency?: number;
  geminiVoicesCatalog?: string;
  refreshGeminiVoices?: boolean;
  forceTts?: boolean;
}

export interface StoryboardStageResult {
  storyboardPath: string;
  ttsEngine: "kokoro" | "gemini";
  ttsModel?: string;
  tagMode?: GeminiTagMode;
  reusedTableReadClips: number;
  cachedClips: number;
  synthesizedClips: number;
  tagCostUsd: number;
  ttsCostUsd: number;
  totalCostUsd: number;
  voiceCasting?: Record<string, string>;
  tableReadPath?: string;
}

interface SpeechMeta {
  engine: "kokoro" | "gemini" | "table_read";
  model?: string;
  voice_id?: string;
  text?: string;
  style?: string;
  source: "kokoro_tts" | "gemini_tts" | "table_read";
  cache_key: string;
}

function readSpeechMetaSync(metaPath: string): SpeechMeta | null {
  try {
    if (!fsSync.existsSync(metaPath)) return null;
    const raw = JSON.parse(fsSync.readFileSync(metaPath, "utf-8"));
    if (!raw || typeof raw !== "object" || !raw.engine || !raw.cache_key) {
      return null;
    }
    return raw as SpeechMeta;
  } catch {
    return null;
  }
}

function computeSpeechCacheKey(payload: Record<string, unknown>): string {
  return crypto
    .createHash("sha256")
    .update(JSON.stringify(payload))
    .digest("hex")
    .slice(0, 16);
}

async function transcodeWavBufferToMp3(
  wavBuf: Buffer,
  outputMp3Path: string,
): Promise<void> {
  await fs.mkdir(path.dirname(outputMp3Path), { recursive: true });
  const tmpWav = path.join(
    os.tmpdir(),
    `shots_gtts_${process.pid}_${Date.now()}_${crypto.randomBytes(4).toString("hex")}.wav`,
  );
  await fs.writeFile(tmpWav, wavBuf);
  try {
    await execa("ffmpeg", [
      "-y",
      "-i",
      tmpWav,
      "-c:a",
      "libmp3lame",
      "-ar",
      "24000",
      "-ac",
      "1",
      "-b:a",
      "192k",
      path.resolve(outputMp3Path),
    ]);
  } finally {
    await fs.unlink(tmpWav).catch(() => {});
  }
}

/**
 * Phase 3: Create video storyboard using raw Blender renders & TTS audio
 */
export async function generateStoryboard(
  ctx: DirectorStageContext,
  sequence: DirectorSequence,
  manifest: RenderManifest,
  options?: StoryboardStageOptions,
): Promise<string> {
  const res = await generateStoryboardDetailed(ctx, sequence, manifest, options);
  return res.storyboardPath;
}

/**
 * Phase 3 (detailed): Create video storyboard supporting Kokoro (local) or Gemini 3.8 TTS
 * with inline vocal/pause tags and 3-layer `table-read` reuse.
 */
export async function generateStoryboardDetailed(
  ctx: DirectorStageContext,
  sequence: DirectorSequence,
  manifest: RenderManifest,
  options?: StoryboardStageOptions,
): Promise<StoryboardStageResult> {
  if (ctx.options.minPriority && ctx.options.minPriority !== "all") {
    const pruned = pruneSequence(ctx, sequence, manifest, {
      minPriority: ctx.options.minPriority,
    });
    if (pruned.removedShotIds.length > 0) {
      console.log(
        `  ✂️ Pruned ${pruned.removedShotIds.length} shot(s) via --priority ${ctx.options.minPriority}: ${pruned.removedShotIds.join(", ")}`,
      );
    }
  }
  const outDir = ctx.getOutputDir(sequence.movie_id);
  if (!sequence.scenes || sequence.scenes.length === 0)
    throw new Error("No scenes found in sequence.");
  const allSceneShots = sequence.scenes.flatMap((sc) =>
    (sc.shots || []).map((shot) => ({ scene: sc, shot })),
  );

  const tableReadArg = options?.tableReadPath ?? ctx.options.tableReadPath;
  const loadedTableRead = tableReadArg
    ? loadTableReadData(tableReadArg, sequence)
    : undefined;
  const trEngine = String(loadedTableRead?.data.engine || "").trim().toLowerCase();

  const explicitEngine = options?.ttsEngine ?? ctx.options.ttsEngine;
  const ttsEngine: "kokoro" | "gemini" =
    explicitEngine || (trEngine === "gemini" ? "gemini" : "kokoro");
  const ttsModel =
    ttsEngine === "gemini"
      ? (options?.ttsModel ?? ctx.options.ttsModel ?? DEFAULT_GEMINI_TTS_MODEL).trim()
      : undefined;
  const tagMode: GeminiTagMode =
    options?.tagMode ?? ctx.options.tagMode ?? "auto";
  const maxCostUsd = options?.maxCostUsd ?? ctx.options.maxCostUsd;
  const ttsConcurrency = Math.max(
    1,
    Math.min(8, Math.floor(options?.ttsConcurrency ?? ctx.options.ttsConcurrency ?? 4)),
  );
  const voicesCatalog =
    options?.geminiVoicesCatalog ??
    ctx.options.geminiVoicesCatalog ??
    DEFAULT_GEMINI_VOICES_CATALOG;
  const refreshVoices = Boolean(
    options?.refreshGeminiVoices ?? ctx.options.refreshGeminiVoices,
  );
  const forceTts = Boolean(options?.forceTts ?? ctx.options.forceTts);

  let reusedTableReadClips = 0;
  let cachedClips = 0;
  let synthesizedClips = 0;
  let tagCostUsd = 0;
  let ttsCostUsd = 0;
  let voiceCasting: Record<string, string> | undefined;

  console.log(
    `🎞 Generating Storyboard for movie ${sequence.movie_id} (tts_engine=${ttsEngine}${ttsModel ? `, model=${ttsModel}` : ""}${loadedTableRead ? `, table_read=${path.basename(loadedTableRead.tableReadPath)}` : ""})...`,
  );

  const tableReadMatches: Map<string, TableReadShotMatch> = loadedTableRead
    ? matchSequenceToTableRead(
        sequence,
        loadedTableRead.data,
        loadedTableRead.tableReadPath,
        { targetEngine: ttsEngine },
      )
    : new Map();

  // --- Pre-pass for Gemini TTS (voice lock, table-read import, inline tagging, concurrent synth) ---
  const geminiPlanByShot = new Map<
    string,
    {
      source: "cache" | "table_read" | "gemini_tts";
      cacheKey: string;
      voiceId: string;
      text: string;
      style: string;
      match?: TableReadShotMatch;
    }
  >();

  if (ttsEngine === "gemini") {
    const vaultDir = ctx.getVaultDir(sequence.movie_id, sequence);
    const apiKey = (ctx.llmProvider?.apiKey || process.env.GEMINI_API_KEY || "").trim();

    if (refreshVoices) {
      await fetchGeminiVoiceLibrary(apiKey, voicesCatalog);
    }

    const lockedCast = loadSeriesGeminiVoiceCastSync(vaultDir);
    const importedCast = loadedTableRead
      ? extractTableReadGeminiCasting(loadedTableRead.data)
      : {};
    voiceCasting = assignGeminiVoices(sequence.characters, {
      catalogPath: voicesCatalog,
      lockedCast,
      importedCast,
    });
    for (const char of sequence.characters || []) {
      const ck = normalizeSpeakerKey(char.id);
      if (ck && voiceCasting[ck]) {
        char.gemini_voice_id = voiceCasting[ck];
      }
    }
    const vaultUpdates: Record<string, string> = {
      ...voiceCasting,
      ...importedCast,
    };
    await saveSeriesGeminiVoiceCast(vaultDir, vaultUpdates, {
      overwrite: Object.keys(importedCast).length > 0,
    });

    // Apply matched table-read controls/tags onto sequence shots (unless --tag-mode llm forces refresh)
    const reusableTableReadShotIds = new Set<string>();
    for (const { shot } of allSceneShots) {
      if (!shot.dialogue || !String(shot.dialogue.text || "").trim()) continue;
      const match = tableReadMatches.get(shot.shot_id);
      if (!match) continue;
      if (tagMode !== "llm") {
        if (match.audioControls && Object.keys(match.audioControls).length > 0) {
          shot.dialogue.audio_controls = match.audioControls;
        }
        if (match.matchType !== "substring_metadata_only") {
          if (match.geminiText) {
            shot.dialogue.gemini_text = match.geminiText;
          }
          if (match.geminiStyle !== undefined) {
            shot.dialogue.gemini_style = match.geminiStyle;
          }
        } else if (match.geminiStyle && !shot.dialogue.gemini_style) {
          shot.dialogue.gemini_style = match.geminiStyle;
        }
        if (trEngine === "gemini" && match.audioReusable && match.clipPaths.length > 0) {
          reusableTableReadShotIds.add(shot.shot_id);
        }
      }
    }

    // Annotate any non-reused shots (or all dialogue shots when --tag-mode llm)
    const tagRes = await annotateSequenceForGeminiTts(sequence, {
      mode: tagMode,
      llmProvider: ctx.llmProvider,
      maxCostUsd,
      skipShotIds: reusableTableReadShotIds,
    });
    tagCostUsd = tagRes.costUsd;

    const pendingGeminiJobs: Array<{
      shotId: string;
      speechPath: string;
      metaPath: string;
      voiceId: string;
      text: string;
      style: string;
      cacheKey: string;
    }> = [];

    for (const { shot } of allSceneShots) {
      if (!shot.dialogue || !String(shot.dialogue.text || "").trim()) continue;
      const manifestShot = manifest.shots.find((s) => s.shot_id === shot.shot_id);
      if (!manifestShot) continue;

      const shotOutDir = path.join(outDir, "shots", shot.shot_id);
      await fs.mkdir(shotOutDir, { recursive: true });
      const speechPath = path.join(shotOutDir, "speech.mp3");
      const metaPath = path.join(shotOutDir, "speech.meta.json");

      const spKey = normalizeSpeakerKey(shot.dialogue.speaker_id);
      const voiceId =
        voiceCasting[spKey] || importedCast[spKey] || Object.values(voiceCasting)[0] || "";
      const gText =
        tagMode === "none"
          ? stripGeminiInlineTags(shot.dialogue.text)
          : String(shot.dialogue.gemini_text || shot.dialogue.text).trim();
      const gStyle = tagMode === "none" ? "" : String(shot.dialogue.gemini_style || "").trim();

      const match = tableReadMatches.get(shot.shot_id);
      const isTableReadEligible = reusableTableReadShotIds.has(shot.shot_id) && Boolean(match);
      const clipSigs = isTableReadEligible && match
        ? match.clipPaths.map((cp) => `${path.basename(cp)}:${fsSync.statSync(cp).size}`)
        : undefined;
      const cacheKey = computeSpeechCacheKey({
        engine: "gemini",
        model: ttsModel,
        voiceId,
        text: gText,
        style: gStyle,
        source: isTableReadEligible ? "table_read" : "gemini_tts",
        clipSigs,
      });

      const existingMeta = readSpeechMetaSync(metaPath);
      const speechExists =
        fsSync.existsSync(speechPath) && fsSync.statSync(speechPath).size > 0;
      if (!forceTts && speechExists && existingMeta?.cache_key === cacheKey) {
        geminiPlanByShot.set(shot.shot_id, {
          source: "cache",
          cacheKey,
          voiceId,
          text: gText,
          style: gStyle,
        });
        cachedClips++;
      } else if (isTableReadEligible && match) {
        geminiPlanByShot.set(shot.shot_id, {
          source: "table_read",
          cacheKey,
          voiceId,
          text: gText,
          style: gStyle,
          match,
        });
      } else {
        geminiPlanByShot.set(shot.shot_id, {
          source: "gemini_tts",
          cacheKey,
          voiceId,
          text: gText,
          style: gStyle,
        });
        pendingGeminiJobs.push({
          shotId: shot.shot_id,
          speechPath,
          metaPath,
          voiceId,
          text: gText,
          style: gStyle,
          cacheKey,
        });
      }
    }

    // Run live Gemini TTS synthesis only for non-reused, uncached shots
    if (pendingGeminiJobs.length > 0) {
      const ttsProvider = new GeminiTtsProvider({
        apiKey,
        model: ttsModel,
        runContext: ctx.runContext,
      });
      let cursor = 0;
      let budgetError: Error | null = null;
      const workers = Array.from(
        { length: Math.min(ttsConcurrency, pendingGeminiJobs.length) },
        async () => {
          while (true) {
            if (budgetError) return;
            const idx = cursor++;
            if (idx >= pendingGeminiJobs.length) return;
            const job = pendingGeminiJobs[idx];
            if (maxCostUsd !== undefined && tagCostUsd + ttsCostUsd >= maxCostUsd) {
              budgetError = new Error(
                `Gemini TTS budget cap reached ($${(tagCostUsd + ttsCostUsd).toFixed(4)} >= $${maxCostUsd.toFixed(4)}) before synthesizing ${job.shotId}.`,
              );
              return;
            }
            const res = await ttsProvider.synthesizeTurn({
              text: job.text,
              voiceId: job.voiceId,
              style: job.style,
              model: ttsModel,
              shotId: job.shotId,
            });
            await transcodeWavBufferToMp3(res.wavBuffer, job.speechPath);
            const meta: SpeechMeta = {
              engine: "gemini",
              model: res.model,
              voice_id: res.voiceId,
              text: job.text,
              style: job.style,
              source: "gemini_tts",
              cache_key: job.cacheKey,
            };
            await writeJsonAtomic(job.metaPath, meta);
            ttsCostUsd += res.costUsd;
            synthesizedClips++;
          }
        },
      );
      await Promise.all(workers);
      if (budgetError) {
        throw budgetError;
      }
    }
  }

  const assembledShotPaths: string[] = [];

  for (const { scene, shot } of allSceneShots) {
    const manifestShot = manifest.shots.find(
      (s) => s.shot_id === shot.shot_id,
    );
    if (!manifestShot) {
      console.warn(
        `  ⚠️ Shot ${shot.shot_id} not found in render manifest, skipping.`,
      );
      continue;
    }

    const beautyFullPath = path.join(outDir, manifestShot.beauty_path);
    const shotOutDir = path.join(outDir, "shots", shot.shot_id);
    await fs.mkdir(shotOutDir, { recursive: true });

    let voiceAudioPath: string | undefined = undefined;
    const defaultSpeechPath = path.join(shotOutDir, "speech.mp3");
    const defaultMetaPath = path.join(shotOutDir, "speech.meta.json");

    if (ttsEngine === "gemini") {
      const plan = geminiPlanByShot.get(shot.shot_id);
      if (plan) {
        if (plan.source === "table_read" && plan.match) {
          await importTableReadAudioClip(plan.match.clipPaths, defaultSpeechPath);
          const meta: SpeechMeta = {
            engine: "gemini",
            model: loadedTableRead?.data.tts_model || ttsModel,
            voice_id: plan.voiceId,
            text: plan.text,
            style: plan.style,
            source: "table_read",
            cache_key: plan.cacheKey,
          };
          await writeJsonAtomic(defaultMetaPath, meta);
          reusedTableReadClips++;
        }
        if (
          fsSync.existsSync(defaultSpeechPath) &&
          fsSync.statSync(defaultSpeechPath).size > 0
        ) {
          voiceAudioPath = defaultSpeechPath;
          manifestShot.voice_audio_path = path.relative(outDir, voiceAudioPath);
        } else {
          delete manifestShot.voice_audio_path;
        }
      } else {
        delete manifestShot.voice_audio_path;
      }
    } else if (shot.dialogue) {
      // Kokoro mode (default): preserve legacy speech.mp3 caching; honor --table-read & --force-tts
      const trMatch = tableReadMatches.get(shot.shot_id);
      const existingMeta = readSpeechMetaSync(defaultMetaPath);
      const speechExists =
        fsSync.existsSync(defaultSpeechPath) &&
        fsSync.statSync(defaultSpeechPath).size > 0;
      const isCompatibleKokoroCache =
        !forceTts &&
        speechExists &&
        (!existingMeta || existingMeta.engine === "kokoro");

      if (trMatch?.audioReusable && trMatch.clipPaths.length > 0 && forceTts) {
        await importTableReadAudioClip(trMatch.clipPaths, defaultSpeechPath);
        const trCacheKey = computeSpeechCacheKey({
          engine: trEngine || "kokoro",
          source: "table_read",
          clipSigs: trMatch.clipPaths.map((cp) => `${path.basename(cp)}:${fsSync.statSync(cp).size}`),
        });
        await writeJsonAtomic(defaultMetaPath, {
          engine: trEngine === "kokoro" ? "kokoro" : "table_read",
          source: "table_read",
          text: shot.dialogue.text,
          cache_key: trCacheKey,
        } satisfies SpeechMeta);
        voiceAudioPath = defaultSpeechPath;
        manifestShot.voice_audio_path = path.relative(outDir, voiceAudioPath);
        reusedTableReadClips++;
      } else if (isCompatibleKokoroCache && (!trMatch?.audioReusable || trEngine !== "kokoro")) {
        voiceAudioPath = defaultSpeechPath;
        manifestShot.voice_audio_path = path.relative(outDir, voiceAudioPath);
        cachedClips++;
      } else if (trMatch?.audioReusable && trMatch.clipPaths.length > 0) {
        await importTableReadAudioClip(trMatch.clipPaths, defaultSpeechPath);
        const trCacheKey = computeSpeechCacheKey({
          engine: trEngine || "kokoro",
          source: "table_read",
          clipSigs: trMatch.clipPaths.map((cp) => `${path.basename(cp)}:${fsSync.statSync(cp).size}`),
        });
        await writeJsonAtomic(defaultMetaPath, {
          engine: trEngine === "kokoro" ? "kokoro" : "table_read",
          source: "table_read",
          text: shot.dialogue.text,
          cache_key: trCacheKey,
        } satisfies SpeechMeta);
        voiceAudioPath = defaultSpeechPath;
        manifestShot.voice_audio_path = path.relative(outDir, voiceAudioPath);
        reusedTableReadClips++;
      } else if (ctx.audioProvider) {
        try {
          const char = sequence.characters.find(
            (c) => c.id === shot.dialogue!.speaker_id,
          );
          const voiceRef = await resolveVoiceRef(
            char?.voice_ref_wav,
            char,
            sequence,
            ctx.getVaultDir(sequence.movie_id, sequence),
          );
          const ttsBuf = await ctx.audioProvider.generateTTS(
            shot.dialogue.text,
            voiceRef,
          );
          voiceAudioPath = defaultSpeechPath;
          await fs.writeFile(voiceAudioPath, ttsBuf);
          await writeJsonAtomic(defaultMetaPath, {
            engine: "kokoro",
            voice_id: voiceRef,
            text: shot.dialogue.text,
            source: "kokoro_tts",
            cache_key: computeSpeechCacheKey({
              engine: "kokoro",
              voiceRef,
              text: shot.dialogue.text,
            }),
          } satisfies SpeechMeta);
          manifestShot.voice_audio_path = path.relative(outDir, voiceAudioPath);
          synthesizedClips++;
        } catch (e) {
          console.warn(`  ⚠️ TTS generation failed for ${shot.shot_id}:`, e);
        }
      } else {
        delete manifestShot.voice_audio_path;
      }
    } else {
      delete manifestShot.voice_audio_path;
    }

    const hasMultiFrameRender = Boolean(
      manifestShot.end_frame != null ||
      manifestShot.beauty_end_path != null ||
      manifestShot.mid_frame != null ||
      manifestShot.beauty_mid_path != null,
    );
    if (
      !hasMultiFrameRender &&
      (shot.camera_movement || "static").trim().toLowerCase() !== "static"
    ) {
      shot.camera_movement = "static";
      if ((shot as any).camera && typeof (shot as any).camera === "object") {
        (shot as any).camera.camera_movement = "static";
      }
    }
    const isStatic =
      (shot.camera_movement || "").trim().toLowerCase() === "static";
    const beautyMidFullPath =
      !isStatic && manifestShot.beauty_mid_path
        ? path.join(outDir, manifestShot.beauty_mid_path)
        : undefined;
    const beautyEndFullPath =
      !isStatic && manifestShot.beauty_end_path
        ? path.join(outDir, manifestShot.beauty_end_path)
        : undefined;

    // Pre-Timing Lock from TTS: lock target_duration_seconds and estimated_duration_s to measured TTS speech + pre/post handles
    const dialogueOffset =
      shot.audio?.dialogue_timing?.start_offset_s ??
      shot.handle_pre_seconds ??
      0;
    const postHandle = shot.handle_post_seconds ?? 0.35;
    let effectiveDuration = shot.target_duration_seconds;
    if (voiceAudioPath) {
      const speechBounds =
        await ctx.shotAssembler.detectSpeechBounds(voiceAudioPath);
      const rawVoiceDur =
        await ctx.shotAssembler.getAudioDurationSeconds(voiceAudioPath);
      const voiceDur =
        speechBounds &&
        speechBounds.speechEndSec > speechBounds.speechStartSec
          ? Math.max(
              0.4,
              speechBounds.speechEndSec - speechBounds.speechStartSec,
            )
          : rawVoiceDur;
      if (voiceDur !== null && Number.isFinite(voiceDur) && voiceDur > 0) {
        const lockedDuration = Math.max(
          2.0,
          Number((dialogueOffset + voiceDur + postHandle).toFixed(2)),
        );
        if (Math.abs(lockedDuration - effectiveDuration) >= 0.05) {
          console.log(
            `  ⏱ Pre-timing lock on ${shot.shot_id}: ${effectiveDuration}s -> ${lockedDuration}s from TTS speech (${voiceDur.toFixed(2)}s)`,
          );
        }
        effectiveDuration = lockedDuration;
        shot.target_duration_seconds = lockedDuration;
        shot.audio = shot.audio || {
          room_tone_profile: `${scene.standing_set_id || scene.location_id}_acoustic`,
        };
        shot.audio.dialogue_timing = {
          start_offset_s: dialogueOffset,
          estimated_duration_s: Number(voiceDur.toFixed(2)),
        };
      }
    }

    // Assemble single storyboard shot with dialogue offset
    const shotVideoPath = path.join(shotOutDir, "storyboard_shot.mp4");
    await ctx.shotAssembler.assembleStoryboardShot(beautyFullPath, {
      outputPath: shotVideoPath,
      voiceAudioPath,
      dialogueOffsetSec: dialogueOffset,
      durationSeconds: effectiveDuration,
      skipAmbient: true,
      midFramePath: beautyMidFullPath,
      endFramePath: beautyEndFullPath,
    });

    manifestShot.assembled_path = path.relative(outDir, shotVideoPath);
    assembledShotPaths.push(shotVideoPath);
  }

  // Concatenate all shot videos into storyboard.mp4
  const concatListPath = path.join(outDir, "concat_list.txt");
  const concatContent = assembledShotPaths
    .map((p) => `file '${path.resolve(p)}'`)
    .join("\n");
  await fs.writeFile(concatListPath, concatContent);

  const storyboardPath = path.join(outDir, "storyboard.mp4");
  const concatCmd = `ffmpeg -y -f concat -safe 0 -i "${concatListPath}" -c:v libx264 -pix_fmt yuv420p -r 24 -c:a aac -ar 48000 -ac 2 -b:a 192k "${storyboardPath}"`;
  await execAsync(concatCmd);

  // Save updated manifest & sequence (with expanded TTS durations)
  const manifestOutPath = path.join(outDir, "render_manifest.json");
  const sequenceOutPath = path.join(outDir, "director_sequence.json");
  await withFileLock(manifestOutPath, async () => {
    await writeJsonAtomic(manifestOutPath, manifest);
  });
  await withFileLock(sequenceOutPath, async () => {
    await writeJsonAtomic(sequenceOutPath, sequence);
  });

  // Export timeline (EDL, OTIO, FCPXML)
  try {
    const edl = buildEDL(sequence, [manifest]);
    await fs.writeFile(
      path.join(outDir, "edl.json"),
      JSON.stringify(edl, null, 2),
    );
    await fs.writeFile(path.join(outDir, "timeline.otio"), exportOTIO(edl));
    await fs.writeFile(
      path.join(outDir, "timeline.fcpxml"),
      exportFCPXML(edl),
    );
    console.log(
      `  🎬 Timeline exported: ${path.join(outDir, "timeline.otio")} & timeline.fcpxml`,
    );
  } catch (e) {
    console.warn(`  ⚠️ Storyboard timeline export failed:`, e);
  }

  const totalCostUsd = Number((tagCostUsd + ttsCostUsd).toFixed(6));
  console.log(
    `✅ Storyboard assembly complete: ${storyboardPath} (engine=${ttsEngine}, reused=${reusedTableReadClips}, cached=${cachedClips}, synthesized=${synthesizedClips}, cost=$${totalCostUsd.toFixed(4)})`,
  );
  return {
    storyboardPath,
    ttsEngine,
    ttsModel,
    tagMode: ttsEngine === "gemini" ? tagMode : undefined,
    reusedTableReadClips,
    cachedClips,
    synthesizedClips,
    tagCostUsd: Number(tagCostUsd.toFixed(6)),
    ttsCostUsd: Number(ttsCostUsd.toFixed(6)),
    totalCostUsd,
    voiceCasting,
    tableReadPath: loadedTableRead?.tableReadPath,
  };
}
