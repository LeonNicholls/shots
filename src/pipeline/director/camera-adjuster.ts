import * as childProcess from "node:child_process";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { promisify } from "node:util";
import {
  DirectorSequence,
  DirectorSequenceSchema,
} from "../../schemas/director-sequence";
import {
  RenderManifest,
  RenderManifestSchema,
} from "../../schemas/render-manifest";
import { withFileLock, writeJsonAtomic } from "../../utils/atomic-json";
import { matchShotId } from "./prompts";

export interface AdjustCameraOptions {
  outputDir?: string;
  movieId: string;
  shotId: string;
  blendPath?: string;
  scope?: "shot" | "camera";
  bindCamera?: string;
  offsetLocal?: string;
  offsetWorld?: string;
  setLocation?: string;
  lensMm?: number;
  aimActor?: string;
  aimPoint?: string;
  aimOffset?: string;
  saveAs?: string;
  allowSourceEdit?: boolean;
  reRender?: boolean;
  renderEngine?: "CYCLES" | "EEVEE";
  resolution?: string;
}

export interface AdjustCameraResult {
  ok: boolean;
  shot_id: string;
  marker_name: string;
  start_frame: number;
  end_frame: number;
  previous_camera: string;
  camera_name: string;
  cloned_for_shot: boolean;
  rebound_camera: boolean;
  location: number[];
  lens_mm: number;
  target_world: number[] | null;
  target_ndc: number[] | null;
  in_frame: boolean | null;
  obstructed: boolean;
  blocker_name: string | null;
  saved_blend: string;
  re_rendered?: boolean;
  invalidated_paths?: string[];
}

export async function resolveBlendPathForShot(options: {
  outputDir: string;
  movieId: string;
  shotId: string;
  explicitBlendPath?: string;
  sequence?: DirectorSequence;
  manifest?: RenderManifest;
}): Promise<string> {
  if (options.explicitBlendPath) {
    return path.resolve(options.explicitBlendPath);
  }
  const movieDir = path.join(options.outputDir, options.movieId);
  const dirPath = path.join(movieDir, "director");

  const manifestShot = options.manifest?.shots.find((s) =>
    matchShotId(options.shotId, s.shot_id),
  );
  const shotSetId = manifestShot?.set_id ?? undefined;

  if (shotSetId && options.manifest?.blend_files?.[shotSetId]) {
    const p = options.manifest.blend_files[shotSetId];
    if (fsSync.existsSync(p)) return path.resolve(p);
  }
  if (
    options.manifest?.blend_file &&
    fsSync.existsSync(options.manifest.blend_file)
  ) {
    return path.resolve(options.manifest.blend_file);
  }

  for (const manifestName of ["setup_manifest.json", "render_manifest.json"]) {
    const mPath = path.join(dirPath, manifestName);
    if (!fsSync.existsSync(mPath)) continue;
    try {
      const raw = JSON.parse(await fs.readFile(mPath, "utf-8"));
      if (shotSetId && raw?.staged_sets?.[shotSetId]) {
        const cand = raw.staged_sets[shotSetId];
        if (fsSync.existsSync(cand)) return path.resolve(cand);
      }
      if (shotSetId && raw?.blend_files?.[shotSetId]) {
        const cand = raw.blend_files[shotSetId];
        if (fsSync.existsSync(cand)) return path.resolve(cand);
      }
      if (raw?.blend_file && fsSync.existsSync(raw.blend_file)) {
        return path.resolve(raw.blend_file);
      }
    } catch {
      // ignore malformed manifest
    }
  }

  // Fallback: look for <set>_staged.blend in director/ or movieDir/
  for (const dir of [dirPath, movieDir]) {
    if (!fsSync.existsSync(dir)) continue;
    const entries = await fs.readdir(dir);
    if (shotSetId) {
      const match = entries.find(
        (f) => f.toLowerCase() === `${shotSetId.toLowerCase()}_staged.blend`,
      );
      if (match) return path.join(dir, match);
    }
    const staged =
      entries.find((f) => f.endsWith("_staged.blend")) ||
      entries.find((f) => f.endsWith(".blend"));
    if (staged) return path.join(dir, staged);
  }

  throw new Error(
    `Could not locate staged .blend file for movie '${options.movieId}' shot '${options.shotId}'. Pass --blend explicitly.`,
  );
}

export async function adjustDirectorCamera(
  options: AdjustCameraOptions,
  onReRender?: (
    blendPath: string,
    sequence: DirectorSequence,
    renderOpts: { shotId: string; forceRender: boolean },
  ) => Promise<void>,
): Promise<AdjustCameraResult> {
  const outputDir = options.outputDir || "./output";
  const dirPath = path.join(outputDir, options.movieId, "director");
  const sequencePath = path.join(dirPath, "director_sequence.json");
  const manifestPath = path.join(dirPath, "render_manifest.json");

  const sequence = fsSync.existsSync(sequencePath)
    ? DirectorSequenceSchema.parse(
        JSON.parse(await fs.readFile(sequencePath, "utf-8")),
      )
    : undefined;
  const manifest = fsSync.existsSync(manifestPath)
    ? RenderManifestSchema.parse(
        JSON.parse(await fs.readFile(manifestPath, "utf-8")),
      )
    : undefined;

  const targetBlend = await resolveBlendPathForShot({
    outputDir,
    movieId: options.movieId,
    shotId: options.shotId,
    explicitBlendPath: options.blendPath,
    sequence,
    manifest,
  });

  const blenderPath = process.env.BLENDER_PATH || "blender";
  const scriptPath = path.resolve("blender/director_adjust_camera.py");
  const reportTmp = path.join(
    os.tmpdir(),
    `shots_adjust_cam_${process.pid}_${Date.now()}.json`,
  );

  const scriptArgs: string[] = [
    "--background",
    targetBlend,
    "--python",
    scriptPath,
    "--",
    "--shot",
    options.shotId,
    "--scope",
    options.scope || "shot",
    "--report-json",
    reportTmp,
  ];
  if (fsSync.existsSync(sequencePath)) {
    scriptArgs.push("--sequence", sequencePath);
  }
  if (fsSync.existsSync(manifestPath)) {
    scriptArgs.push("--manifest", manifestPath);
  }
  if (options.bindCamera) scriptArgs.push("--bind-camera", options.bindCamera);
  if (options.offsetLocal)
    scriptArgs.push(`--offset-local=${options.offsetLocal}`);
  if (options.offsetWorld)
    scriptArgs.push(`--offset-world=${options.offsetWorld}`);
  if (options.setLocation)
    scriptArgs.push(`--set-location=${options.setLocation}`);
  if (options.lensMm !== undefined)
    scriptArgs.push("--lens-mm", String(options.lensMm));
  if (options.aimActor) scriptArgs.push("--aim-actor", options.aimActor);
  if (options.aimPoint) scriptArgs.push(`--aim-point=${options.aimPoint}`);
  if (options.aimOffset) scriptArgs.push(`--aim-offset=${options.aimOffset}`);
  if (options.saveAs) scriptArgs.push("--save-as", path.resolve(options.saveAs));
  if (options.allowSourceEdit) scriptArgs.push("--allow-source-edit");

  let result: AdjustCameraResult;
  const execFileAsync = promisify(childProcess.execFile);
  try {
    await execFileAsync(blenderPath, scriptArgs, {
      maxBuffer: 20 * 1024 * 1024,
    });
    const rawReport = await fs.readFile(reportTmp, "utf-8");
    result = JSON.parse(rawReport) as AdjustCameraResult;
  } finally {
    await fs.unlink(reportTmp).catch(() => {});
  }

  // Update render_manifest.json with new camera_name & invalidate stale downstream artifacts
  const invalidatedPaths: string[] = [];
  if (fsSync.existsSync(manifestPath)) {
    await withFileLock(manifestPath, async () => {
      const lockedManifest = RenderManifestSchema.parse(
        JSON.parse(await fs.readFile(manifestPath, "utf-8")),
      );
      const ms = lockedManifest.shots.find((s) =>
        matchShotId(result.shot_id, s.shot_id),
      );
      if (ms) {
        ms.camera_name = result.camera_name;
        const clearKeys: Array<keyof typeof ms> = [
          "styled_path",
          "styled_mid_path",
          "styled_end_path",
          "video_path",
          "assembled_path",
        ];
        for (const k of clearKeys) {
          if (ms[k]) {
            invalidatedPaths.push(String(ms[k]));
            (ms as any)[k] = null;
          }
        }
      }
      await writeJsonAtomic(manifestPath, lockedManifest);
    });
  }

  // Also sync lens_mm into director_sequence.json if explicitly changed
  if (options.lensMm !== undefined && fsSync.existsSync(sequencePath)) {
    await withFileLock(sequencePath, async () => {
      const lockedSeq = DirectorSequenceSchema.parse(
        JSON.parse(await fs.readFile(sequencePath, "utf-8")),
      );
      for (const sc of lockedSeq.scenes || []) {
        const sh = (sc.shots || []).find((s) =>
          matchShotId(result.shot_id, s.shot_id),
        );
        if (sh) {
          sh.lens_mm = options.lensMm;
          if (sh.camera) {
            sh.camera.focal_length_mm = options.lensMm;
          }
          break;
        }
      }
      await writeJsonAtomic(sequencePath, lockedSeq);
    });
  }

  result.invalidated_paths = invalidatedPaths;

  if (options.reRender && sequence && onReRender) {
    await onReRender(result.saved_blend, sequence, {
      shotId: result.shot_id,
      forceRender: true,
    });
    result.re_rendered = true;
  } else {
    result.re_rendered = false;
  }

  return result;
}
