import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import {
  DirectorSequenceSchema,
  DirectorShot,
  normalizeDirectorAngle,
} from "../../schemas/director-sequence";
import {
  RenderManifest,
  RenderManifestSchema,
} from "../../schemas/render-manifest";
import { withFileLock, writeJsonAtomic } from "../../utils/atomic-json";
import { loadPoseCatalog } from "../pose-selector";
import { matchShotId } from "./prompts";

export interface DirectorShotPatch {
  shotType?: string;
  cameraMovement?: string;
  cameraName?: string;
  lensMm?: number;
  angle?: string;
  priority?: "must" | "should" | "could";
  durationSeconds?: number;
  dialogueOffScreen?: boolean;
  visualDetails?: string;
  dramaticIntent?: string;
  characterPoses?: Record<string, string | null>;
  invalidateDownstream?: boolean;
  forceMovement?: boolean;
}

export interface PatchDirectorShotResult {
  shot_id: string;
  changed_fields: string[];
  invalidated_paths: string[];
  sequence_path: string;
  manifest_path?: string;
}

export async function patchDirectorShot(options: {
  outputDir: string;
  movieId: string;
  shotId: string;
  patch: DirectorShotPatch;
}): Promise<PatchDirectorShotResult> {
  const dirPath = path.join(
    options.outputDir || "./output",
    options.movieId,
    "director",
  );
  const sequencePath = path.join(dirPath, "director_sequence.json");
  const manifestPath = path.join(dirPath, "render_manifest.json");

  if (!fsSync.existsSync(sequencePath)) {
    throw new Error(`Missing director_sequence.json at ${sequencePath}`);
  }

  return withFileLock(sequencePath, async () => {
    const sequence = DirectorSequenceSchema.parse(
      JSON.parse(await fs.readFile(sequencePath, "utf-8")),
    );

    const allShots: DirectorShot[] = [];
    for (const sc of sequence.scenes || []) {
      for (const s of sc.shots || []) {
        allShots.push(s);
      }
    }

    const targetShot = allShots.find((s) =>
      matchShotId(options.shotId, s.shot_id),
    );
    if (!targetShot) {
      const validIds = allShots.map((s) => s.shot_id).join(", ");
      throw new Error(
        `Shot "${options.shotId}" not found in director_sequence.json. Valid shots: ${validIds}`,
      );
    }

    const hasManifest = fsSync.existsSync(manifestPath);
    let manifest: RenderManifest | undefined;
    if (hasManifest) {
      manifest = RenderManifestSchema.parse(
        JSON.parse(await fs.readFile(manifestPath, "utf-8")),
      );
    }
    const manifestShot = manifest?.shots.find(
      (s) => s.shot_id === targetShot.shot_id,
    );

    const { patch } = options;
    const changedFields: string[] = [];

    // Guard static-shot camera movement invariant
    if (patch.cameraMovement !== undefined) {
      const normalizedMove = patch.cameraMovement.trim().toLowerCase();
      const isStaticMove = ["static", "none", "locked"].includes(
        normalizedMove,
      );
      if (
        manifestShot &&
        manifestShot.end_frame == null &&
        !manifestShot.beauty_end_path &&
        !isStaticMove &&
        !patch.forceMovement
      ) {
        throw new Error(
          `Refusing to set camera_movement='${patch.cameraMovement}' on static shot ${targetShot.shot_id} (end_frame is null). Static renders with non-static camera_movement cause diffusion warping; pass forceMovement=true to override.`,
        );
      }
      targetShot.camera_movement = patch.cameraMovement;
      if (targetShot.camera) {
        targetShot.camera.camera_movement = patch.cameraMovement;
      }
      changedFields.push("camera_movement");
    }

    if (patch.shotType !== undefined) {
      targetShot.shot_type = patch.shotType;
      if (targetShot.camera) {
        targetShot.camera.shot_type = patch.shotType;
      }
      changedFields.push("shot_type");
    }

    if (patch.lensMm !== undefined) {
      targetShot.lens_mm = patch.lensMm;
      if (targetShot.camera) {
        targetShot.camera.focal_length_mm = patch.lensMm;
      }
      changedFields.push("lens_mm");
    }

    if (patch.angle !== undefined) {
      const normalized = normalizeDirectorAngle(patch.angle);
      if (!normalized) {
        throw new Error(
          `Invalid angle "${patch.angle}". Expected one of: low, eye_level, high, overhead, dutch.`,
        );
      }
      targetShot.angle = normalized;
      if (targetShot.camera) {
        targetShot.camera.angle = normalized;
      }
      changedFields.push("angle");
    }

    if (patch.priority !== undefined) {
      targetShot.director_priority = patch.priority;
      changedFields.push("director_priority");
    }

    if (patch.durationSeconds !== undefined) {
      if (patch.durationSeconds < 0.1) {
        throw new Error("durationSeconds must be >= 0.1");
      }
      targetShot.target_duration_seconds = patch.durationSeconds;
      changedFields.push("target_duration_seconds");
    }

    if (patch.dialogueOffScreen !== undefined) {
      if (!targetShot.dialogue) {
        throw new Error(
          `Shot ${targetShot.shot_id} has no dialogue object to set off_screen on.`,
        );
      }
      targetShot.dialogue.off_screen = patch.dialogueOffScreen;
      changedFields.push("dialogue.off_screen");
    }

    if (patch.visualDetails !== undefined) {
      targetShot.visual_details = patch.visualDetails;
      changedFields.push("visual_details");
    }

    if (patch.dramaticIntent !== undefined) {
      targetShot.dramatic_intent = patch.dramaticIntent;
      changedFields.push("dramatic_intent");
    }

    if (patch.cameraName !== undefined) {
      if (manifestShot) {
        manifestShot.camera_name = patch.cameraName;
      }
      changedFields.push("camera_name");
    }

    if (patch.characterPoses !== undefined) {
      const catalog = loadPoseCatalog();
      const validIds = new Set(
        (catalog?.poses || [])
          .filter((p) => p.qa_status !== "rejected")
          .map((p) => p.pose_id),
      );
      const nextPoses: Record<string, string> = {
        ...(targetShot.character_poses || {}),
      };
      for (const [rawCid, rawPoseId] of Object.entries(patch.characterPoses)) {
        const cid = rawCid.trim().toUpperCase();
        if (!cid) continue;
        if (
          rawPoseId === null ||
          rawPoseId === "" ||
          rawPoseId.toLowerCase() === "none" ||
          rawPoseId.toLowerCase() === "clear"
        ) {
          delete nextPoses[cid];
        } else {
          const cleanPose = rawPoseId.trim();
          if (catalog && !validIds.has(cleanPose)) {
            const sampleValid = Array.from(validIds).sort().join(", ");
            throw new Error(
              `Unknown pose_id "${cleanPose}" for ${cid}. Valid pose IDs: ${sampleValid}`,
            );
          }
          nextPoses[cid] = cleanPose;
        }
      }
      if (Object.keys(nextPoses).length > 0) {
        targetShot.character_poses = nextPoses;
      } else {
        delete targetShot.character_poses;
      }
      changedFields.push("character_poses");
    }

    const framingChanged =
      patch.shotType !== undefined ||
      patch.cameraName !== undefined ||
      patch.lensMm !== undefined ||
      patch.angle !== undefined ||
      patch.characterPoses !== undefined;

    const shouldInvalidate =
      patch.invalidateDownstream !== undefined
        ? patch.invalidateDownstream
        : framingChanged;

    const invalidatedPaths: string[] = [];
    if (shouldInvalidate && manifestShot) {
      const clearKeys: Array<keyof typeof manifestShot> = [
        "styled_path",
        "styled_mid_path",
        "styled_end_path",
        "video_path",
        "assembled_path",
      ];
      for (const k of clearKeys) {
        if (manifestShot[k]) {
          invalidatedPaths.push(String(manifestShot[k]));
          (manifestShot as any)[k] = null;
        }
      }
    }

    const validatedSequence = DirectorSequenceSchema.parse(sequence);
    await writeJsonAtomic(sequencePath, validatedSequence);

    if (manifest) {
      const validatedManifest = RenderManifestSchema.parse(manifest);
      await writeJsonAtomic(manifestPath, validatedManifest);
    }

    return {
      shot_id: targetShot.shot_id,
      changed_fields: changedFields,
      invalidated_paths: invalidatedPaths,
      sequence_path: sequencePath,
      manifest_path: manifest ? manifestPath : undefined,
    };
  });
}
