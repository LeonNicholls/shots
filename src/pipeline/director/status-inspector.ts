import crypto from "node:crypto";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import {
  DirectorSequence,
  DirectorSequenceSchema,
} from "../../schemas/director-sequence";
import {
  RenderManifest,
  RenderManifestSchema,
  RenderManifestShot,
} from "../../schemas/render-manifest";
import {
  DirectorShotStatus,
  DirectorStatusReport,
  DirectorStatusReportSchema,
} from "../../schemas/director-tool-output";
import { hasDirectorSpeakableDialogue, matchShotId } from "./prompts";
import { resolveSeriesVaultPath } from "../../utils/vault-manager";

async function readJsonSafe<T = any>(filePath: string): Promise<T | null> {
  if (!fsSync.existsSync(filePath)) return null;
  try {
    const raw = await fs.readFile(filePath, "utf-8");
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

function getMtimeMs(filePath: string | null | undefined): number {
  if (!filePath || !fsSync.existsSync(filePath)) return 0;
  try {
    return fsSync.statSync(filePath).mtimeMs;
  } catch {
    return 0;
  }
}

function getFileSize(filePath: string | null | undefined): number {
  if (!filePath || !fsSync.existsSync(filePath)) return -1;
  try {
    return fsSync.statSync(filePath).size;
  } catch {
    return -1;
  }
}

function sha256FileSync(filePath: string): string | null {
  try {
    const buf = fsSync.readFileSync(filePath);
    return crypto.createHash("sha256").update(buf).digest("hex");
  } catch {
    return null;
  }
}

function resolveDirectorPath(
  directorDir: string,
  relOrAbs: string | null | undefined,
  fallbackRel: string,
): string | null {
  if (relOrAbs) {
    const cand = path.isAbsolute(relOrAbs)
      ? relOrAbs
      : path.join(directorDir, relOrAbs);
    if (fsSync.existsSync(cand)) return cand;
  }
  const fb = path.join(directorDir, fallbackRel);
  if (fsSync.existsSync(fb)) return fb;
  return null;
}

export async function inspectDirectorRun(options: {
  outputDir: string;
  movieId: string;
  shotId?: string;
  seriesVaultDir?: string;
  disableSeriesVault?: boolean;
}): Promise<DirectorStatusReport> {
  const movieDir = path.join(options.outputDir || "./output", options.movieId);
  const directorDir = path.join(movieDir, "director");

  const sequencePath = path.join(directorDir, "director_sequence.json");
  const manifestPath = path.join(directorDir, "render_manifest.json");
  const setupManifestPath = path.join(directorDir, "setup_manifest.json");
  const setupQaPath = path.join(directorDir, "setup_qa_report.json");

  const rawSeq = await readJsonSafe<any>(sequencePath);
  const sequence: DirectorSequence | null = rawSeq
    ? DirectorSequenceSchema.parse(rawSeq)
    : null;

  const rawManifest = await readJsonSafe<any>(manifestPath);
  const manifest: RenderManifest | null = rawManifest
    ? RenderManifestSchema.parse(rawManifest)
    : null;

  const setupManifest = await readJsonSafe<any>(setupManifestPath);
  const setupQa = await readJsonSafe<any>(setupQaPath);

  const syncErrors: string[] = [];

  const allSceneShots = sequence
    ? sequence.scenes.flatMap((sc, idx) =>
        (sc.shots || []).map((shot) => ({
          scene: sc,
          sceneNumber: idx + 1,
          shot,
        })),
      )
    : [];

  const manifestShots: RenderManifestShot[] = manifest?.shots || [];
  const manifestById = new Map<string, RenderManifestShot>();
  for (const ms of manifestShots) {
    manifestById.set(ms.shot_id, ms);
  }

  if (sequence && manifest) {
    const seqIds = allSceneShots.map((s) => s.shot.shot_id);
    const manIds = manifestShots.map((s) => s.shot_id);
    if (
      seqIds.length !== manIds.length ||
      seqIds.some((id, idx) => id !== manIds[idx])
    ) {
      syncErrors.push(
        `1-to-1 manifest desync: director_sequence.json (${seqIds.length} shots) != render_manifest.json (${manIds.length} shots)`,
      );
    }
    for (const { shot } of allSceneShots) {
      if (!manifestById.has(shot.shot_id)) {
        syncErrors.push(
          `[${shot.shot_id}] Present in director_sequence.json but missing from render_manifest.json`,
        );
      }
    }
  }

  // Vault assets coverage
  const vaultDir = resolveSeriesVaultPath(
    options.outputDir || "./output",
    options.movieId,
    {
      seriesVaultDir: options.seriesVaultDir,
      disableSeriesVault: options.disableSeriesVault,
      seriesId: sequence?.metadata?.series?.series_id,
    },
  );
  const vaultCharacters: Record<
    string,
    { dna_sheet: boolean; side_profile: boolean; path: string | null }
  > = {};
  for (const ch of sequence?.characters || []) {
    const presence = String((ch as any)?.presence || "").toLowerCase();
    if (presence === "voice_only" || presence === "off_screen") {
      continue;
    }
    const dnaPath = path.join(
      vaultDir,
      "characters",
      ch.id,
      "dna_sheet.png",
    );
    const profilePath = path.join(
      vaultDir,
      "characters",
      ch.id,
      "side_profile.png",
    );
    const exists = fsSync.existsSync(dnaPath);
    const profileExists = fsSync.existsSync(profilePath);
    vaultCharacters[ch.id] = {
      dna_sheet: exists,
      side_profile: profileExists,
      path: exists ? dnaPath : null,
    };
  }

  let stylePackCount = 0;
  try {
    const stylePackDir = sequence?.metadata?.style_pack_dir
      ? path.resolve(sequence.metadata.style_pack_dir)
      : path.join(vaultDir, "style_pack");
    if (fsSync.existsSync(stylePackDir)) {
      stylePackCount = fsSync
        .readdirSync(stylePackDir)
        .filter((f) => /\.(png|jpe?g|webp)$/i.test(f)).length;
    }
  } catch {
    stylePackCount = 0;
  }
  const cinematographyLockPresent = Boolean(
    sequence?.metadata?.cinematography_lock?.trim(),
  );

  const vaultProps: Record<
    string,
    { reference: boolean; path: string | null }
  > = {};
  for (const prop of sequence?.props || []) {
    const refPath = path.join(
      vaultDir,
      "props",
      prop.id,
      "reference.png",
    );
    const exists = fsSync.existsSync(refPath);
    vaultProps[prop.id] = {
      reference: exists,
      path: exists ? refPath : null,
    };
  }

  // Location refs coverage
  const rawLocRefs: Record<string, string> = {};
  const realisticLocRefs: Record<string, string> = {};
  const missingRealisticSets: string[] = [];

  if (manifest?.location_ref_paths && Object.keys(manifest.location_ref_paths).length > 0) {
    for (const [setId, rel] of Object.entries(manifest.location_ref_paths)) {
      const fullRaw = path.isAbsolute(rel) ? rel : path.join(directorDir, rel);
      if (fsSync.existsSync(fullRaw)) {
        rawLocRefs[setId] = fullRaw;
      }
      const relReal =
        manifest.location_ref_realistic_paths?.[setId] ||
        `location_ref_realistic_${setId}.png`;
      const fullReal = path.isAbsolute(relReal)
        ? relReal
        : path.join(directorDir, relReal);
      if (fsSync.existsSync(fullReal)) {
        realisticLocRefs[setId] = fullReal;
      } else {
        missingRealisticSets.push(setId);
      }
    }
  } else {
    const rawRel = manifest?.location_ref_path || "location_ref.png";
    const fullRaw = path.isAbsolute(rawRel)
      ? rawRel
      : path.join(directorDir, rawRel);
    if (fsSync.existsSync(fullRaw)) {
      rawLocRefs.default = fullRaw;
    }
    const realRel =
      manifest?.location_ref_realistic_path || "location_ref_realistic.png";
    const fullReal = path.isAbsolute(realRel)
      ? realRel
      : path.join(directorDir, realRel);
    if (fsSync.existsSync(fullReal)) {
      realisticLocRefs.default = fullReal;
    } else if (fsSync.existsSync(fullRaw)) {
      missingRealisticSets.push("default");
    }
  }

  // Setup QA lookup
  const setupQaById = new Map<string, any>();
  for (const entry of setupQa?.shots || []) {
    if (entry?.shot_id) {
      setupQaById.set(entry.shot_id, entry);
    }
  }

  // Shot-level inspection
  const shotStatuses: DirectorShotStatus[] = [];
  const failedShots: string[] = [];
  const staleShots: string[] = [];

  const targetList = allSceneShots.length
    ? allSceneShots
    : manifestShots.map((ms) => ({
        scene: { standing_set_id: ms.set_id || undefined } as any,
        sceneNumber: 1,
        shot: {
          shot_id: ms.shot_id,
          shot_type: "UNKNOWN",
          camera_movement: undefined,
          director_priority: undefined,
          dialogue: undefined,
          is_montage: false,
          asset_mode: "generate" as const,
        } as any,
      }));

  for (const { scene, sceneNumber, shot } of targetList) {
    if (options.shotId && !matchShotId(options.shotId, shot.shot_id)) {
      continue;
    }

    const ms = manifestById.get(shot.shot_id);
    const staleReasons: string[] = [];

    // Setup QA
    const sqEntry = setupQaById.get(shot.shot_id);
    let setupQaStatus: "pass" | "fail" | "unknown" = "unknown";
    const setupQaNotes: string[] = [];
    if (sqEntry) {
      const checksOk = sqEntry.checks
        ? Object.values(sqEntry.checks).every(Boolean)
        : true;
      const hasIssues =
        (Array.isArray(sqEntry.errors) && sqEntry.errors.length > 0) ||
        (Array.isArray(sqEntry.issues) && sqEntry.issues.length > 0);
      const rawStatus = String(sqEntry.status || "PASS").toUpperCase();
      const isPass =
        (rawStatus === "PASS" || rawStatus === "REMEDIATED") &&
        checksOk &&
        !hasIssues;
      setupQaStatus = isPass ? "pass" : "fail";
      if (!isPass) {
        const failedChecks = Object.entries(sqEntry.checks || {})
          .filter(([, ok]) => !ok)
          .map(([k]) => k);
        if (failedChecks.length > 0) {
          setupQaNotes.push(`failed_checks: ${failedChecks.join(", ")}`);
        }
        for (const note of [
          ...(sqEntry.issues || []),
          ...(sqEntry.errors || []),
          ...(sqEntry.remediation_notes || []),
        ]) {
          setupQaNotes.push(String(note));
        }
      }
    }

    // Paths
    const beautyPath = resolveDirectorPath(
      directorDir,
      ms?.beauty_path,
      path.join("shots", shot.shot_id, "beauty.png"),
    );
    const beautyMidPath = resolveDirectorPath(
      directorDir,
      ms?.beauty_mid_path,
      path.join("shots", shot.shot_id, "beauty_mid.png"),
    );
    const beautyEndPath = resolveDirectorPath(
      directorDir,
      ms?.beauty_end_path,
      path.join("shots", shot.shot_id, "beauty_end.png"),
    );
    const styledPath = resolveDirectorPath(
      directorDir,
      ms?.styled_path,
      path.join("shots", shot.shot_id, "styled_base.png"),
    );
    const styledMidPath = resolveDirectorPath(
      directorDir,
      ms?.styled_mid_path,
      path.join("shots", shot.shot_id, "styled_mid.png"),
    );
    const styledEndPath = resolveDirectorPath(
      directorDir,
      ms?.styled_end_path,
      path.join("shots", shot.shot_id, "styled_end.png"),
    );
    const videoPath = resolveDirectorPath(
      directorDir,
      ms?.video_path,
      path.join("shots", shot.shot_id, "motion.mp4"),
    );
    const voicePath = resolveDirectorPath(
      directorDir,
      ms?.voice_audio_path,
      path.join("shots", shot.shot_id, "speech.mp3"),
    );
    const ambientPath = resolveDirectorPath(
      directorDir,
      ms?.ambient_audio_path,
      path.join("shots", shot.shot_id, "ambient.wav"),
    );
    const assembledPath = resolveDirectorPath(
      directorDir,
      ms?.assembled_path,
      path.join("shots", shot.shot_id, "final_shot.mp4"),
    );

    const beautyMtime = getMtimeMs(beautyPath);
    const styledMtime = getMtimeMs(styledPath);
    const videoMtime = getMtimeMs(videoPath);
    const assembledMtime = getMtimeMs(assembledPath);

    const isNon3D = Boolean(shot.is_montage) || shot.asset_mode === "reuse" || shot.asset_mode === "typeset";
    const renderFresh = isNon3D ? true : Boolean(beautyPath);
    if (!renderFresh && ms) {
      staleReasons.push("missing beauty.png");
    }

    // Style freshness
    let styleFresh = Boolean(styledPath);
    if (styledPath && beautyMtime > 0 && styledMtime + 1000 < beautyMtime) {
      styleFresh = false;
      staleReasons.push("styled_base.png is older than beauty.png");
    }
    if (ms?.styled_path === null || (ms && !ms.styled_path && styledPath)) {
      // Manifest pointer explicitly cleared or missing while disk artifact exists
      if (ms && !ms.styled_path) {
        styleFresh = false;
        staleReasons.push("render_manifest styled_path is unset/invalidated");
      }
    }
    if (
      (ms?.mid_frame != null || beautyMidPath) &&
      (!styledMidPath ||
        (beautyMtime > 0 && getMtimeMs(styledMidPath) + 1000 < beautyMtime))
    ) {
      if (styledPath) {
        styleFresh = false;
        staleReasons.push("missing or stale styled_mid.png");
      }
    }
    if (
      (ms?.end_frame != null || beautyEndPath) &&
      (!styledEndPath ||
        (beautyMtime > 0 && getMtimeMs(styledEndPath) + 1000 < beautyMtime))
    ) {
      if (styledPath) {
        styleFresh = false;
        staleReasons.push("missing or stale styled_end.png");
      }
    }

    // Byte-identical unstyled mannequin check
    let unstyledIdentical = false;
    if (styledPath && beautyPath) {
      if (
        getFileSize(styledPath) === getFileSize(beautyPath) &&
        sha256FileSync(styledPath) === sha256FileSync(beautyPath)
      ) {
        unstyledIdentical = true;
        styleFresh = false;
        staleReasons.push("styled_base.png is byte-identical to raw beauty.png");
      }
    }

    // Style QA report
    const qaReportPath = path.join(
      directorDir,
      "shots",
      shot.shot_id,
      "turns",
      "qa_report.json",
    );
    const qaReport = await readJsonSafe<any>(qaReportPath);
    let styleQaPassed: boolean | null = null;
    const styleQaDefects: string[] = [];
    if (qaReport) {
      if (typeof qaReport.passed === "boolean") {
        styleQaPassed = qaReport.passed;
      } else if (typeof qaReport.overallPassed === "boolean") {
        styleQaPassed = qaReport.overallPassed;
      }
      if (Array.isArray(qaReport.defects)) {
        styleQaDefects.push(...qaReport.defects.map(String));
      } else if (Array.isArray(qaReport.reasons)) {
        styleQaDefects.push(...qaReport.reasons.map(String));
      }
      if (styleQaPassed === false && styleQaDefects.length === 0 && qaReport.repairPromptDelta) {
        styleQaDefects.push(String(qaReport.repairPromptDelta));
      }
    }

    // Static-shot camera_movement mismatch
    const camMove =
      shot.camera_movement || (shot as any)?.camera?.camera_movement || null;
    const hasEndFrame = Boolean(ms?.end_frame != null || beautyEndPath);
    let staticMismatch = false;
    if (
      ms &&
      !hasEndFrame &&
      camMove &&
      !["static", "none", "locked"].includes(String(camMove).trim().toLowerCase())
    ) {
      staticMismatch = true;
      staleReasons.push(
        `static render (end_frame=null) has non-static camera_movement='${camMove}'`,
      );
    }

    // Video freshness
    let videoFresh = Boolean(videoPath);
    if (videoPath && styledMtime > 0 && videoMtime + 1000 < styledMtime) {
      videoFresh = false;
      staleReasons.push("motion.mp4 is older than styled_base.png");
    }
    if (ms && !ms.video_path && videoPath) {
      videoFresh = false;
      staleReasons.push("render_manifest video_path is unset/invalidated");
    }

    // Audio readiness
    const hasDialogue = hasDirectorSpeakableDialogue(shot.dialogue);
    const audioReady = hasDialogue ? Boolean(voicePath) : true;

    // Assembled freshness
    const upstreamMtime = Math.max(beautyMtime, styledMtime, videoMtime);
    let assembledFresh = Boolean(assembledPath);
    if (
      assembledPath &&
      upstreamMtime > 0 &&
      assembledMtime + 1000 < upstreamMtime
    ) {
      assembledFresh = false;
      staleReasons.push("final_shot.mp4 is older than upstream render/style/video");
    }
    if (ms && !ms.assembled_path && assembledPath) {
      assembledFresh = false;
      staleReasons.push("render_manifest assembled_path is unset/invalidated");
    }

    const isFailed =
      setupQaStatus === "fail" ||
      styleQaPassed === false ||
      unstyledIdentical ||
      staticMismatch ||
      (!renderFresh && Boolean(ms));

    if (isFailed) {
      failedShots.push(shot.shot_id);
    }
    if (staleReasons.length > 0 || !styleFresh || !videoFresh || !assembledFresh) {
      // Only flag stale_shots when upstream exists or downstream is out-of-date
      if (staleReasons.length > 0) {
        staleShots.push(shot.shot_id);
      }
    }

    shotStatuses.push({
      shot_id: shot.shot_id,
      scene_number: sceneNumber,
      set_id: ms?.set_id ?? scene?.standing_set_id ?? null,
      shot_type: shot.shot_type,
      camera_name: ms?.camera_name ?? null,
      camera_movement: camMove,
      director_priority: shot.director_priority ?? null,
      has_dialogue: hasDialogue,
      setup_qa_status: setupQaStatus,
      setup_qa_notes: setupQaNotes,
      render_fresh: renderFresh,
      style_fresh: styleFresh,
      style_qa_passed: styleQaPassed,
      style_qa_defects: styleQaDefects,
      video_fresh: videoFresh,
      audio_ready: audioReady,
      assembled_fresh: assembledFresh,
      stale_reasons: staleReasons,
      paths: {
        beauty: beautyPath,
        beauty_mid: beautyMidPath,
        beauty_end: beautyEndPath,
        styled_base: styledPath,
        styled_mid: styledMidPath,
        styled_end: styledEndPath,
        video: videoPath,
        voice: voicePath,
        ambient: ambientPath,
        assembled: assembledPath,
        qa_report: fsSync.existsSync(qaReportPath) ? qaReportPath : null,
      },
    });
  }

  const charEntries = Object.values(vaultCharacters);
  const propEntries = Object.values(vaultProps);
  const deliveryQa = await readJsonSafe<{ passed?: boolean }>(
    path.join(directorDir, "qa_report.json"),
  );

  const report: DirectorStatusReport = {
    movie_id: options.movieId,
    director_dir: directorDir,
    phases: {
      shotlist: Boolean(sequence),
      setup: Boolean(
        setupManifest ||
          manifest?.blend_file ||
          (manifest?.blend_files && Object.keys(manifest.blend_files).length > 0),
      ),
      render: Boolean(manifest) && shotStatuses.some((s) => s.render_fresh),
      assets:
        charEntries.length > 0
          ? charEntries.every((c) => c.dna_sheet) &&
            propEntries.every((p) => p.reference)
          : false,
      location_ref:
        Object.keys(realisticLocRefs).length > 0 &&
        missingRealisticSets.length === 0,
      style:
        shotStatuses.length > 0 && shotStatuses.every((s) => s.style_fresh),
      motion: fsSync.existsSync(path.join(directorDir, "final_movie.mp4")),
      edit: fsSync.existsSync(path.join(directorDir, "edited_movie.mp4")),
    },
    sync_errors: syncErrors,
    vault: {
      characters: vaultCharacters,
      props: vaultProps,
      style_pack_count: stylePackCount,
      cinematography_lock_present: cinematographyLockPresent,
    },
    location_refs: {
      raw: rawLocRefs,
      realistic: realisticLocRefs,
      missing_realistic_sets: missingRealisticSets,
    },
    summary: {
      total_shots: shotStatuses.length,
      rendered: shotStatuses.filter((s) => s.render_fresh).length,
      styled: shotStatuses.filter((s) => s.style_fresh).length,
      video_ready: shotStatuses.filter((s) => s.video_fresh).length,
      assembled: shotStatuses.filter((s) => s.assembled_fresh).length,
      failed_setup_qa: shotStatuses.filter((s) => s.setup_qa_status === "fail")
        .length,
      failed_style_qa: shotStatuses.filter((s) => s.style_qa_passed === false)
        .length,
      stale_shots: staleShots.length,
    },
    failed_shots: Array.from(new Set(failedShots)),
    stale_shots: Array.from(new Set(staleShots)),
    delivery_qa_passed:
      typeof deliveryQa?.passed === "boolean" ? deliveryQa.passed : null,
    shots: shotStatuses,
  };

  return DirectorStatusReportSchema.parse(report);
}
