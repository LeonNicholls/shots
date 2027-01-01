import crypto from "node:crypto";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import { z } from "zod";
import type {
  DirectorScene,
  DirectorSequence,
  DirectorShot,
} from "../../schemas/director-sequence";
import type { RenderManifest } from "../../schemas/render-manifest";
import {
  DEFAULT_MUSIC_MODEL,
  DEFAULT_SFX_MODEL,
  type MusicModel,
  type SfxModel,
} from "../../types/audio-model";
import { withFileLock, writeJsonAtomic } from "../../utils/atomic-json";
import { MusicCaptionRewriter } from "../../utils/music-caption-rewriter";
import {
  SoundManifestSchema,
  type SceneSoundEntry,
  type SoundManifest,
} from "../../utils/timeline-audio-mixer";
import { buildInstrumentalLyricsTags } from "../providers/comfy-audio-provider";
import { matchShotId } from "./prompts";
import type { DirectorStageContext } from "./types";

export { SoundManifestSchema, type SceneSoundEntry, type SoundManifest };

export interface GenerateSoundOptions {
  shotId?: string;
  sceneId?: string;
  sfx?: boolean;
  roomTone?: boolean;
  music?: boolean;
  sfxModel?: SfxModel;
  musicModel?: MusicModel;
  spot?: boolean;
  rewriteMusic?: boolean;
  forceSfx?: boolean;
  forceMusic?: boolean;
}

export interface GenerateSoundResult {
  spotted_scenes: string[];
  generated_room_tones: string[];
  generated_sfx_shots: string[];
  generated_scores: string[];
  sound_manifest_path: string;
  failed_items: Array<{ id: string; phase: "spot" | "room_tone" | "sfx" | "music"; error: string }>;
}

const SceneSoundSpotSchema = z.object({
  room_tone_prompt: z.string().optional(),
  score_cue: z.string().optional(),
  shots: z
    .array(
      z.object({
        shot_id: z.string(),
        foley_cues: z
          .array(
            z.object({
              description: z.string(),
              offset_s: z.number().optional(),
              duration_s: z.number().optional(),
            }),
          )
          .max(2)
          .default([]),
      }),
    )
    .default([]),
});

function sha256Json(value: unknown): string {
  return crypto.createHash("sha256").update(JSON.stringify(value)).digest("hex");
}

function clampSeconds(val: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, val));
}

function resolveSceneScoreCue(scene: DirectorScene): string | undefined {
  if (scene.score_cue && scene.score_cue.trim()) {
    return scene.score_cue.trim();
  }
  for (const shot of scene.shots) {
    const cue = shot.audio?.score_cue || shot.score_cue;
    if (cue && cue.trim()) return cue.trim();
  }
  return undefined;
}

function hasAnyShotSfx(scene: DirectorScene): boolean {
  return scene.shots.some(
    (s) =>
      (s.audio?.foley_cues && s.audio.foley_cues.length > 0) ||
      (s.audio?.sound_effects && s.audio.sound_effects.length > 0),
  );
}

async function computeSceneDurationSec(
  ctx: DirectorStageContext,
  outDir: string,
  scene: DirectorScene,
  manifest: RenderManifest,
): Promise<number> {
  let total = 0;
  for (const shot of scene.shots) {
    const shotOutDir = path.join(outDir, "shots", shot.shot_id);
    const finalShotPath = path.join(shotOutDir, "final_shot.mp4");
    const manifestShot = manifest.shots.find((s) => s.shot_id === shot.shot_id);
    let dur: number | null = null;

    if (fsSync.existsSync(finalShotPath)) {
      dur = await ctx.shotAssembler.probeMediaDuration(finalShotPath);
    }
    if (dur === null && manifestShot?.video_path) {
      const rawPath = path.isAbsolute(manifestShot.video_path)
        ? manifestShot.video_path
        : path.join(outDir, manifestShot.video_path);
      if (fsSync.existsSync(rawPath)) {
        const rawDur = await ctx.shotAssembler.probeMediaDuration(rawPath);
        if (rawDur !== null) {
          let trimStart = 0;
          let trimEnd = rawDur;
          const metaPath = path.join(shotOutDir, "audio_meta.json");
          if (fsSync.existsSync(metaPath)) {
            try {
              const meta = JSON.parse(await fs.readFile(metaPath, "utf-8"));
              if (typeof meta?.trimStartSec === "number" && meta.trimStartSec > 0) {
                trimStart = meta.trimStartSec;
              }
              if (typeof meta?.trimEndSec === "number" && meta.trimEndSec > trimStart) {
                trimEnd = Math.min(rawDur, meta.trimEndSec);
              }
            } catch {
              // ignore unreadable audio_meta
            }
          }
          dur = Math.max(0.5, trimEnd - trimStart);
        }
      }
    }

    total += dur ?? (shot.target_duration_seconds || 3.0);
  }
  return Number(total.toFixed(2));
}

const NON_PLAYABLE_SFX_CUE_RE =
  /\b(voice|voices|speech|talking|speaking|whispering|radio transmission|cessation of|absence of|silence)\b/i;

/**
 * Returns false for SFX descriptions that conflict with MOSS-SoundEffect's
 * non-voice negative prompt, duplicate diegetic radio/telephone voice DSP,
 * or describe abstract non-sounds (e.g. "cessation of movement", "silence").
 */
export function isPlayablePhysicalSfxCue(description: string): boolean {
  const trimmed = description.trim();
  if (!trimmed) return false;
  return !NON_PLAYABLE_SFX_CUE_RE.test(trimmed);
}

async function moveIfDifferent(src: string, dest: string): Promise<void> {
  await fs.mkdir(path.dirname(dest), { recursive: true });
  if (path.resolve(src) === path.resolve(dest)) return;
  try {
    await fs.rename(src, dest);
  } catch {
    await fs.copyFile(src, dest);
    await fs.unlink(src).catch(() => {});
  }
}

async function readExistingSoundManifest(
  soundManifestPath: string,
  movieId: string,
  sfxModel: SfxModel,
  musicModel: MusicModel,
): Promise<SoundManifest> {
  if (fsSync.existsSync(soundManifestPath)) {
    try {
      const raw = JSON.parse(await fs.readFile(soundManifestPath, "utf-8"));
      return SoundManifestSchema.parse({
        ...raw,
        sfx_model: sfxModel,
        music_model: musicModel,
      });
    } catch {
      // Recreate malformed manifest
    }
  }
  return {
    movie_id: movieId,
    sfx_model: sfxModel,
    music_model: musicModel,
    scenes: {},
  };
}

/**
 * Generates batched scene room tones, per-shot spot SFX/foley (MOSS-SoundEffect v2.0 /
 * Stable Audio), and continuous scene music beds (MiniMax Music 3 with progressive-disclosure
 * caption rewriting / AceStep 1.5), strictly serializing:
 *   Phase A: All LLM spotting + caption rewriting -> unload local Ollama
 *   Phase B: All SFX & room-tone ComfyUI jobs together (keeps MOSS v2.0 warm)
 *   Phase C: All music ComfyUI jobs together (keeps MiniMax Music 3 warm)
 */
export async function generateDirectorSound(
  ctx: DirectorStageContext,
  sequence: DirectorSequence,
  manifest: RenderManifest,
  options: GenerateSoundOptions = {},
): Promise<GenerateSoundResult> {
  const outDir = ctx.getOutputDir(sequence.movie_id);
  const audioDir = path.join(outDir, "audio");
  await fs.mkdir(audioDir, { recursive: true });

  const sfxModel: SfxModel = options.sfxModel ?? DEFAULT_SFX_MODEL;
  const musicModel: MusicModel = options.musicModel ?? DEFAULT_MUSIC_MODEL;
  const enableSfx = options.sfx !== false;
  const enableRoomTone = options.roomTone !== false;
  const enableMusic = options.music !== false;
  const enableSpot = options.spot !== false;
  const enableRewriteMusic = options.rewriteMusic !== false;

  const sceneFilterSet = options.sceneId
    ? new Set(
        options.sceneId
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      )
    : null;

  const targetScenes = sequence.scenes.filter((scene) => {
    if (sceneFilterSet && !sceneFilterSet.has(scene.scene_id)) return false;
    if (
      options.shotId &&
      !scene.shots.some((sh) => matchShotId(options.shotId, sh.shot_id))
    ) {
      return false;
    }
    return true;
  });

  const targetShotFilter = (shot: DirectorShot): boolean =>
    !options.shotId || matchShotId(options.shotId, shot.shot_id);

  const soundManifestPath = path.join(audioDir, "sound_manifest.json");
  const soundManifest = await readExistingSoundManifest(
    soundManifestPath,
    sequence.movie_id,
    sfxModel,
    musicModel,
  );

  const spottedScenes: string[] = [];
  const generatedRoomTones: string[] = [];
  const generatedSfxShots: string[] = [];
  const generatedScores: string[] = [];
  const failedItems: GenerateSoundResult["failed_items"] = [];

  // -------------------------------------------------------------------------
  // Phase A: All LLM work first (spotting + MiniMax Music 3 caption rewrite)
  // -------------------------------------------------------------------------
  const spotLlm = ctx.fastLlmProvider || ctx.llmProvider;
  const canUseLlm =
    Boolean(spotLlm) &&
    typeof (spotLlm as any).generateObject === "function" &&
    typeof (spotLlm as any).generateText === "function";
  let usedSpotLlm = false;
  let sequenceDirty = false;

  if (enableSpot && canUseLlm) {
    for (const scene of targetScenes) {
      const needsRoomTone = enableRoomTone && !scene.room_tone_prompt?.trim();
      const needsScore = enableMusic && !resolveSceneScoreCue(scene);
      const needsFoley = enableSfx && !hasAnyShotSfx(scene);
      if (!needsRoomTone && !needsScore && !needsFoley) continue;

      const location = sequence.locations.find(
        (l) => l.id === scene.location_id,
      );
      const shotsDigest = scene.shots
        .map(
          (s) =>
            `- ${s.shot_id} (${s.shot_type}, ${s.target_duration_seconds}s): ${s.visual_details}${s.dialogue?.text ? ` | DIALOGUE: "${s.dialogue.text}"` : ""}`,
        )
        .join("\n");

      const spotPrompt = [
        `Scene: ${scene.scene_id} (${scene.slug || location?.slug || scene.location_id})`,
        location?.location_prompt ? `Location: ${location.location_prompt}` : "",
        scene.synopsis ? `Synopsis: ${scene.synopsis}` : "",
        scene.time_of_day ? `Time of day: ${scene.time_of_day}` : "",
        sequence.metadata?.global_style
          ? `Global style: ${sequence.metadata.global_style}`
          : "",
        "",
        "Shots:",
        shotsDigest,
        "",
        "Return JSON containing:",
        needsRoomTone
          ? "- room_tone_prompt: single concise environmental room-tone/ambience description (no music, no speech, no voices)."
          : "- (room_tone_prompt already set; omit)",
        needsScore
          ? "- score_cue: concise instrumental underscore mood/genre/instrumentation cue (1-2 sentences, no lyrics, no vocals)."
          : "- (score_cue already set; omit)",
        needsFoley
          ? "- shots: select ONLY ~20-35% of shots with concrete, clearly audible physical actions or hero prop impacts (max 2 short cues per shot, duration_s 1-6s). Assign 0 cues for static talking heads or subtle cloth/posture shifts. FORBIDDEN: any voice, speech, talking, whispering, telephone voice, radio transmission chatter/static (handled separately by dialogue DSP), or abstract non-sounds (e.g. 'cessation of movement', 'silence', 'pause', 'gaze')."
          : "- (foley cues already set; omit shots)",
      ]
        .filter(Boolean)
        .join("\n");

      const spotSys =
        "You are a supervising film sound designer and music spotter. Be selective and diegetically grounded: target roughly 20-35% of shots with concrete, audible physical impacts or hero prop sounds only. Never emit music vocals, voice/speech/whispering, telephone-voice or radio-transmission cues, subtle cloth shifts, or abstract non-sounds (silence, pause, gaze, cessation of movement). Return JSON matching the schema.";

      console.log(`🎧 Spotting sound cues for ${scene.scene_id}...`);
      try {
        usedSpotLlm = true;
        const spotted = await spotLlm.generateObject(
          spotPrompt,
          SceneSoundSpotSchema,
          spotSys,
        );
        let touched = false;
        let spottedFoleyCount = 0;
        let spottedRoomTone = false;
        let spottedScore = false;
        if (needsRoomTone && spotted.room_tone_prompt?.trim()) {
          scene.room_tone_prompt = spotted.room_tone_prompt.trim();
          spottedRoomTone = true;
          touched = true;
        }
        if (needsScore && spotted.score_cue?.trim()) {
          scene.score_cue = spotted.score_cue.trim();
          spottedScore = true;
          touched = true;
        }
        if (needsFoley && Array.isArray(spotted.shots)) {
          for (const spottedShot of spotted.shots) {
            if (!spottedShot.foley_cues || spottedShot.foley_cues.length === 0) {
              continue;
            }
            const shot = scene.shots.find(
              (s) => s.shot_id === spottedShot.shot_id,
            );
            if (!shot) continue;
            shot.audio = shot.audio || {};
            if (!shot.audio.foley_cues || shot.audio.foley_cues.length === 0) {
              shot.audio.foley_cues = spottedShot.foley_cues
                .filter(
                  (c) =>
                    c.description &&
                    c.description.trim() &&
                    isPlayablePhysicalSfxCue(c.description),
                )
                .slice(0, 2)
                .map((c) => ({
                  description: c.description.trim(),
                  ...(c.offset_s !== undefined
                    ? { offset_s: Math.max(0, c.offset_s) }
                    : {}),
                  ...(c.duration_s !== undefined
                    ? { duration_s: clampSeconds(c.duration_s, 1, 30) }
                    : {}),
                }));
              if (shot.audio.foley_cues.length > 0) {
                spottedFoleyCount += shot.audio.foley_cues.length;
                touched = true;
              }
            }
          }
        }
        console.log(
          `   ↳ ${scene.scene_id}: room_tone=${spottedRoomTone ? "yes" : "skipped"}, score_cue=${spottedScore ? "yes" : "skipped"}, foley_cues=${spottedFoleyCount}`,
        );
        if (touched) {
          spottedScenes.push(scene.scene_id);
          sequenceDirty = true;
        }
      } catch (err) {
        failedItems.push({
          id: scene.scene_id,
          phase: "spot",
          error: (err as Error)?.message || String(err),
        });
      }
    }

    if (sequenceDirty) {
      const seqSavePath = path.join(outDir, "director_sequence.json");
      await withFileLock(seqSavePath, async () => {
        await writeJsonAtomic(seqSavePath, sequence);
      });
    }
  }

  // Pre-compute scene durations and rewrite MiniMax Music 3 captions before unloading Ollama
  const sceneDurations = new Map<string, number>();
  const rewrittenCaptions = new Map<string, string>();
  const sceneLyrics = new Map<string, string | undefined>();
  const rewriter = new MusicCaptionRewriter(canUseLlm ? spotLlm : undefined, {
    cachePath: path.join(audioDir, "music_caption_cache.json"),
  });
  let usedRewriteLlm = false;

  if (enableMusic) {
    for (const scene of targetScenes) {
      const durSec = await computeSceneDurationSec(ctx, outDir, scene, manifest);
      sceneDurations.set(scene.scene_id, durSec);

      const rawCue = resolveSceneScoreCue(scene);
      if (!rawCue) continue;

      const instrumental = scene.score_instrumental ?? !scene.score_lyrics;
      if (musicModel === "minimax-music-3") {
        const targetDur = clampSeconds(Math.ceil(durSec + 3), 10, 300);
        const effectiveLyrics =
          scene.score_lyrics !== undefined
            ? scene.score_lyrics
            : instrumental
              ? buildInstrumentalLyricsTags(targetDur)
              : undefined;
        sceneLyrics.set(scene.scene_id, effectiveLyrics);
        if (enableRewriteMusic) {
          console.log(
            `🎼 Rewriting MiniMax Music 3 caption for ${scene.scene_id} (${targetDur}s)...`,
          );
          const rewritten = await rewriter.rewrite({
            caption: rawCue,
            lyrics: effectiveLyrics,
            instrumental,
            durationSeconds: targetDur,
          });
          if (!rewritten.fromCache && !rewritten.usedFallback) {
            usedRewriteLlm = true;
          }
          const statusLabel = rewritten.fromCache
            ? "cached"
            : rewritten.usedFallback
              ? "fallback"
              : `rewritten${rewritten.primaryFamily ? ` (${rewritten.primaryFamily})` : ""}`;
          console.log(`   ↳ ${scene.scene_id}: ${statusLabel}`);
          rewrittenCaptions.set(scene.scene_id, rewritten.rewrittenCaption);
        } else {
          rewrittenCaptions.set(scene.scene_id, rawCue);
        }
      } else {
        sceneLyrics.set(scene.scene_id, scene.score_lyrics);
        rewrittenCaptions.set(scene.scene_id, rawCue);
      }
    }
  }

  // Unload local Ollama weights before queueing ComfyUI audio workflows on RTX 4090
  if (usedSpotLlm || usedRewriteLlm) {
    console.log("🧹 Unloading local LLM before ComfyUI audio batch...");
  }
  await rewriter.unloadIfUsed();
  if (usedSpotLlm) {
    await spotLlm?.unload?.();
  }

  if (!ctx.audioProvider) {
    await writeJsonAtomic(soundManifestPath, soundManifest);
    return {
      spotted_scenes: spottedScenes,
      generated_room_tones: generatedRoomTones,
      generated_sfx_shots: generatedSfxShots,
      generated_scores: generatedScores,
      sound_manifest_path: soundManifestPath,
      failed_items: failedItems,
    };
  }

  // -------------------------------------------------------------------------
  // Phase B: SFX & Room-Tone Batch (keeps MOSS-SoundEffect v2.0 hot in VRAM)
  // -------------------------------------------------------------------------
  if ((enableRoomTone || enableSfx) && typeof ctx.audioProvider.generateSfx === "function") {
    for (const scene of targetScenes) {
      const durSec =
        sceneDurations.get(scene.scene_id) ??
        (await computeSceneDurationSec(ctx, outDir, scene, manifest));
      sceneDurations.set(scene.scene_id, durSec);

      const entry: SceneSoundEntry = soundManifest.scenes[scene.scene_id] || {
        scene_id: scene.scene_id,
        shot_ids: scene.shots.map((s) => s.shot_id),
        duration_sec: durSec,
      };
      entry.shot_ids = scene.shots.map((s) => s.shot_id);
      entry.duration_sec = durSec;

      if (enableRoomTone && scene.room_tone_prompt?.trim()) {
        const prompt = scene.room_tone_prompt.trim();
        const rtSeconds = sfxModel === "moss-sfx-2" ? 30 : 30;
        const rtHash = sha256Json({ model: sfxModel, prompt, seconds: rtSeconds });
        const rtTargetPath = path.join(audioDir, `room_tone_${scene.scene_id}.mp3`);
        const rtRelPath = path.relative(outDir, rtTargetPath);
        const cacheHit =
          !options.forceSfx &&
          entry.room_tone_hash === rtHash &&
          fsSync.existsSync(rtTargetPath);

        if (!cacheHit) {
          try {
            const genPath = await ctx.audioProvider.generateSfx({
              prompt,
              negative_prompt: "music, voice, speech, talking, singing",
              duration_seconds: rtSeconds,
              model: sfxModel,
              output_dir: audioDir,
              filename_prefix: `room_tone_${scene.scene_id}`,
            });
            await moveIfDifferent(genPath, rtTargetPath);
            entry.room_tone_path = rtRelPath;
            entry.room_tone_prompt = prompt;
            entry.room_tone_hash = rtHash;
            generatedRoomTones.push(scene.scene_id);
          } catch (err) {
            failedItems.push({
              id: scene.scene_id,
              phase: "room_tone",
              error: (err as Error)?.message || String(err),
            });
          }
        }
      }

      soundManifest.scenes[scene.scene_id] = entry;
    }

    if (enableSfx) {
      for (const scene of targetScenes) {
        for (const shot of scene.shots) {
          if (!targetShotFilter(shot)) continue;
          const cues = [
            ...(shot.audio?.foley_cues || []),
            ...(shot.audio?.sound_effects || []),
          ].filter((c) => c.description && c.description.trim());
          if (cues.length === 0) continue;

          const shotOutDir = path.join(outDir, "shots", shot.shot_id);
          await fs.mkdir(shotOutDir, { recursive: true });
          const audioMetaPath = path.join(shotOutDir, "audio_meta.json");
          let existingMeta: Record<string, any> = {};
          if (fsSync.existsSync(audioMetaPath)) {
            try {
              existingMeta = JSON.parse(await fs.readFile(audioMetaPath, "utf-8"));
            } catch {
              existingMeta = {};
            }
          }
          const existingFoley: Array<{
            path: string;
            offsetSec?: number;
            volume?: number;
            description?: string;
            promptHash?: string;
          }> = Array.isArray(existingMeta.foleyAudioPaths)
            ? existingMeta.foleyAudioPaths
            : [];

          const updatedFoley: Array<{
            path: string;
            offsetSec?: number;
            volume?: number;
            description: string;
            promptHash: string;
          }> = [];
          let anyGenerated = false;

          for (let i = 0; i < cues.length; i++) {
            const cue = cues[i];
            const prompt = cue.description.trim();
            const seconds = clampSeconds(
              Math.round(cue.duration_s ?? 3),
              1,
              30,
            );
            const promptHash = sha256Json({
              model: sfxModel,
              prompt,
              seconds,
            });
            const targetPath = path.join(shotOutDir, `sfx_${i}.mp3`);
            const relPath = path.relative(outDir, targetPath);
            const prevEntry = existingFoley[i];
            const cacheHit =
              !options.forceSfx &&
              prevEntry?.promptHash === promptHash &&
              fsSync.existsSync(targetPath);

            if (cacheHit) {
              updatedFoley.push({
                path: relPath,
                offsetSec: cue.offset_s ?? 0,
                volume: cue.volume ?? 0.6,
                description: prompt,
                promptHash,
              });
              continue;
            }

            try {
              const genPath = await ctx.audioProvider.generateSfx({
                prompt,
                negative_prompt: "music, voice",
                duration_seconds: seconds,
                model: sfxModel,
                output_dir: shotOutDir,
                filename_prefix: `sfx_${shot.shot_id}_${i}`,
              });
              await moveIfDifferent(genPath, targetPath);
              updatedFoley.push({
                path: relPath,
                offsetSec: cue.offset_s ?? 0,
                volume: cue.volume ?? 0.6,
                description: prompt,
                promptHash,
              });
              anyGenerated = true;
            } catch (err) {
              failedItems.push({
                id: `${shot.shot_id}:sfx_${i}`,
                phase: "sfx",
                error: (err as Error)?.message || String(err),
              });
            }
          }

          if (updatedFoley.length > 0) {
            await writeJsonAtomic(audioMetaPath, {
              ...existingMeta,
              foleyAudioPaths: updatedFoley,
            });
            if (anyGenerated) {
              generatedSfxShots.push(shot.shot_id);
            }
          }
        }
      }
    }
  }

  // -------------------------------------------------------------------------
  // Phase C: Music / Score Batch (keeps MiniMax Music 3 hot in VRAM)
  // -------------------------------------------------------------------------
  if (enableMusic && typeof ctx.audioProvider.generateMusic === "function") {
    for (const scene of targetScenes) {
      const rawScoreCue = resolveSceneScoreCue(scene);
      if (!rawScoreCue) continue;

      const durSec =
        sceneDurations.get(scene.scene_id) ??
        (await computeSceneDurationSec(ctx, outDir, scene, manifest));
      const maxCap = musicModel === "minimax-music-3" ? 300 : 240;
      const targetDur = clampSeconds(Math.ceil(durSec + 3), 10, maxCap);
      const instrumental = scene.score_instrumental ?? !scene.score_lyrics;
      const effectiveCaption =
        rewrittenCaptions.get(scene.scene_id) || rawScoreCue;
      const effectiveLyrics = sceneLyrics.get(scene.scene_id) ?? scene.score_lyrics;

      const scoreHash = sha256Json({
        model: musicModel,
        caption: effectiveCaption,
        lyrics: effectiveLyrics || "",
        instrumental,
        duration: targetDur,
      });

      const scoreTargetPath = path.join(audioDir, `score_${scene.scene_id}.mp3`);
      const scoreRelPath = path.relative(outDir, scoreTargetPath);
      const entry: SceneSoundEntry = soundManifest.scenes[scene.scene_id] || {
        scene_id: scene.scene_id,
        shot_ids: scene.shots.map((s) => s.shot_id),
        duration_sec: durSec,
      };
      entry.shot_ids = scene.shots.map((s) => s.shot_id);
      entry.duration_sec = durSec;

      const cacheHit =
        !options.forceMusic &&
        entry.score_hash === scoreHash &&
        fsSync.existsSync(scoreTargetPath);

      if (!cacheHit) {
        try {
          const genPath = await ctx.audioProvider.generateMusic({
            model: musicModel,
            tags: rawScoreCue,
            caption: effectiveCaption,
            lyrics: effectiveLyrics,
            instrumental,
            duration_seconds: targetDur,
            output_dir: audioDir,
            filename_prefix: `score_${scene.scene_id}`,
          });
          await moveIfDifferent(genPath, scoreTargetPath);
          entry.score_path = scoreRelPath;
          entry.score_cue = rawScoreCue;
          entry.rewritten_caption = effectiveCaption;
          entry.lyrics = effectiveLyrics;
          entry.instrumental = instrumental;
          entry.score_hash = scoreHash;
          entry.music_model = musicModel;
          generatedScores.push(scene.scene_id);
        } catch (err) {
          failedItems.push({
            id: scene.scene_id,
            phase: "music",
            error: (err as Error)?.message || String(err),
          });
        }
      }

      soundManifest.scenes[scene.scene_id] = entry;
    }
  }

  await writeJsonAtomic(soundManifestPath, soundManifest);

  return {
    spotted_scenes: spottedScenes,
    generated_room_tones: generatedRoomTones,
    generated_sfx_shots: generatedSfxShots,
    generated_scores: generatedScores,
    sound_manifest_path: soundManifestPath,
    failed_items: failedItems,
  };
}
