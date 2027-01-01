import { execa } from "execa";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import {
  assembleDirectorOutputs,
  generateMotionDetailed,
} from "../src/pipeline/director/motion-audio-stage";
import { runDirectorQa } from "../src/pipeline/director/qa-stage";
import { inspectDirectorRun } from "../src/pipeline/director/status-inspector";
import type { DirectorStageContext } from "../src/pipeline/director/types";
import { RoughCutEditor } from "../src/pipeline/rough-cut-editor";
import { VisualQAGate } from "../src/pipeline/visual-qa-gate";
import type { DirectorSequence } from "../src/schemas/director-sequence";
import type { RenderManifest } from "../src/schemas/render-manifest";
import {
  decodeAudioToF32Stereo,
  measureAudioLoudness,
} from "../src/utils/audio-signal-qa";
import { probeMediaStreams } from "../src/utils/media-io";
import { ShotAssembler } from "../src/utils/shot-assembler";

// Minimal 64x64 solid PNG buffer helper generated via FFmpeg in tests
async function writeTestPng(filePath: string, color: string): Promise<void> {
  await execa("ffmpeg", [
    "-v", "error", "-y",
    "-f", "lavfi", "-i", `color=c=${color}:s=320x180:d=0.1`,
    "-frames:v", "1",
    filePath,
  ]);
}

function makeMockCtx(
  outputDir: string,
  movieId: string,
  overrides?: Partial<DirectorStageContext>,
): DirectorStageContext {
  const shotAssembler = new ShotAssembler();
  return {
    options: {
      outputDir,
      movieId,
      skipAmbient: true,
      autoTrim: false,
      optimizePrompts: false,
      qaEnabled: true,
      levelDialogue: true,
      masterAudio: true,
      targetLufs: -16.5,
      ceilingDbtp: -1.6,
      deflicker: "auto",
      matchShots: true,
      matchShotsStrength: 0.75,
      videoSignalQa: true,
    },
    llmProvider: { generateObject: vi.fn(), generateText: vi.fn(), apiKey: "test" } as any,
    promptOptimizer: { optimizeVideoPrompt: vi.fn(async (p: string) => p) } as any,
    shotAssembler,
    generator: {} as any,
    isOllamaFastLlm: false,
    characterBuffers: new Map(),
    characterProfileBuffers: new Map(),
    propBuffers: new Map(),
    initRunContext: vi.fn() as any,
    getOutputDir: (id: string) => path.join(outputDir, id, "director"),
    getVaultDir: (id: string) => path.join(outputDir, id, "vault"),
    createImageProvider: vi.fn() as any,
    createBatchImageSetup: vi.fn(() => null),
    wrapPromptOptimizerForBatch: (opt) => opt,
    wrapQaGateForBatch: (qa) => qa,
    createUpscaler: vi.fn() as any,
    createVideoUpscaler: vi.fn() as any,
    getOrCreateSilentVideoProvider: vi.fn() as any,
    hasAudioStream: async () => false,
    extractVideoMidFrames: async () => [Buffer.from("frame")],
    ...overrides,
  };
}

describe("director qa, BS.1770-4 mastering, and single-gen finishing", () => {
  it("assembles, edits, masters to -16.5 LUFS with BT.709 tags, and passes runDirectorQa end-to-end", async () => {
    const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), "director-e2e-qa-"));
    const movieId = "qa_finish_movie";
    const outDir = path.join(tmpRoot, movieId, "director");
    const shot1Dir = path.join(outDir, "shots", "shot_001");
    const shot2Dir = path.join(outDir, "shots", "shot_002");
    await fs.mkdir(shot1Dir, { recursive: true });
    await fs.mkdir(shot2Dir, { recursive: true });

    // Generate two distinct-brightness moving clips (testsrc2) and quiet faded speech WAVs
    const raw1 = path.join(shot1Dir, "motion.mp4");
    const raw2 = path.join(shot2Dir, "motion.mp4");
    const voice1 = path.join(shot1Dir, "speech.wav");
    const voice2 = path.join(shot2Dir, "speech.wav");

    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-f", "lavfi", "-i", "color=c=0x787878:s=320x180:r=24:d=2.5",
      "-f", "lavfi", "-i", "color=c=0xc0c0c0:s=80x100:r=24:d=2.5",
      "-filter_complex", "[0:v][1:v]overlay=x='t*90':y=40[v]",
      "-map", "[v]",
      "-c:v", "libx264", "-pix_fmt", "yuv420p", raw1,
    ]);
    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-f", "lavfi", "-i", "color=c=0x787878:s=320x180:r=24:d=2.5",
      "-f", "lavfi", "-i", "color=c=0xc0c0c0:s=80x100:r=24:d=2.5",
      "-filter_complex", "[0:v][1:v]overlay=x='t*90':y=40,eq=brightness=-0.10:gamma=0.92,colorchannelmixer=bb=1.08[v]",
      "-map", "[v]",
      "-c:v", "libx264", "-pix_fmt", "yuv420p", raw2,
    ]);

    // Quiet -26 dBFS dialogue tones with clean 50 ms lead/tail fade handles so SOF/EOF chop passes
    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2.5",
      "-af", "volume=0.05,afade=t=in:st=0.04:d=0.08,afade=t=out:st=2.38:d=0.08,volume=enable='lt(t,0.04)+gt(t,2.46)':volume=0,pan=stereo|c0=c0|c1=c0",
      "-c:a", "pcm_s16le", voice1,
    ]);
    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=2.5",
      "-af", "volume=0.04,afade=t=in:st=0.04:d=0.08,afade=t=out:st=2.38:d=0.08,volume=enable='lt(t,0.04)+gt(t,2.46)':volume=0,pan=stereo|c0=c0|c1=c0",
      "-c:a", "pcm_s16le", voice2,
    ]);

    await fs.writeFile(
      path.join(shot1Dir, "audio_meta.json"),
      JSON.stringify({
        voiceAudioPath: "shots/shot_001/speech.wav",
        usedVoiceConversion: true,
        dialogueOffset: 0,
        voiceFilter: null,
      }),
    );
    await fs.writeFile(
      path.join(shot2Dir, "audio_meta.json"),
      JSON.stringify({
        voiceAudioPath: "shots/shot_002/speech.wav",
        usedVoiceConversion: true,
        dialogueOffset: 0,
        voiceFilter: null,
      }),
    );

    const sequence: DirectorSequence = {
      movie_id: movieId,
      metadata: { title: "QA Finish E2E", global_style: "Realism" },
      characters: [
        {
          id: "ALICE",
          dna_prompt: "Detective",
          sex: "female",
          age: "35",
          voice_ref_wav: "voices/alice.wav",
        },
      ],
      locations: [{ id: "office", location_prompt: "Office" }],
      props: [],
      scenes: [
        {
          scene_id: "scene_01",
          location_id: "office",
          synopsis: "Two dialogue shots",
          standing_set_id: "office_set",
          shots: [
            {
              shot_id: "shot_001",
              beat: "beat_1",
              shot_type: "MCU",
              camera_movement: "slow_dolly_in",
              visual_details: "Alice speaks.",
              dialogue: { speaker_id: "ALICE", text: "First line here.", emotion: "calm" },
              target_duration_seconds: 2.5,
              transition_out: "cut",
            },
            {
              shot_id: "shot_002",
              beat: "beat_2",
              shot_type: "CU",
              camera_movement: "slow_dolly_in",
              visual_details: "Alice continues.",
              dialogue: { speaker_id: "ALICE", text: "Second line here.", emotion: "calm" },
              target_duration_seconds: 2.5,
              transition_out: "cut",
            },
          ],
        },
      ],
    };

    const manifest: RenderManifest = {
      movie_id: movieId,
      scene_id: "scene_01",
      blend_file: "office_set.blend",
      shots: [
        {
          shot_id: "shot_001",
          set_id: "office_set",
          marker_name: "F_01",
          marker_frame: 1,
          camera_name: "CAM_1",
          beauty_path: "shots/shot_001/beauty.png",
          depth_path: "shots/shot_001/depth.png",
          metadata_path: "shots/shot_001/metadata.json",
          end_frame: 60,
          video_path: "shots/shot_001/motion.mp4",
          voice_audio_path: "shots/shot_001/speech.wav",
        },
        {
          shot_id: "shot_002",
          set_id: "office_set",
          marker_name: "F_02",
          marker_frame: 61,
          camera_name: "CAM_2",
          beauty_path: "shots/shot_002/beauty.png",
          depth_path: "shots/shot_002/depth.png",
          metadata_path: "shots/shot_002/metadata.json",
          end_frame: 120,
          video_path: "shots/shot_002/motion.mp4",
          voice_audio_path: "shots/shot_002/speech.wav",
        },
      ],
    };

    await fs.writeFile(
      path.join(outDir, "director_sequence.json"),
      JSON.stringify(sequence, null, 2),
    );
    await fs.writeFile(
      path.join(outDir, "render_manifest.json"),
      JSON.stringify(manifest, null, 2),
    );

    const ctx = makeMockCtx(tmpRoot, movieId);
    const assembleRes = await assembleDirectorOutputs(ctx, sequence, manifest, {
      skipAmbient: true,
      skipSfx: true,
      skipMusic: true,
      skipRoomTone: true,
      levelDialogue: true,
      masterAudio: true,
      targetLufs: -16.5,
      ceilingDbtp: -1.6,
      deflicker: "auto",
      matchShots: true,
    });

    expect(assembleRes.failed_shots).toEqual([]);
    expect(assembleRes.final_movie_path).toBeTruthy();

    const finalProbe = await probeMediaStreams(assembleRes.final_movie_path!);
    expect(finalProbe?.video?.bt709Complete).toBe(true);
    expect(finalProbe?.avDriftSec ?? 0).toBeLessThanOrEqual(0.1);

    const finalAudio = await decodeAudioToF32Stereo(assembleRes.final_movie_path!);
    const finalLoudness = measureAudioLoudness(finalAudio.samples, finalAudio.sampleRate);
    expect(finalLoudness.integratedLufs).toBeGreaterThanOrEqual(-17.1);
    expect(finalLoudness.integratedLufs).toBeLessThanOrEqual(-15.9);
    expect(finalLoudness.truePeakDbtp).toBeLessThanOrEqual(-1.4);

    // Run RoughCutEditor with autoTrim disabled (since test tones are continuous sines)
    const editor = new RoughCutEditor(ctx.shotAssembler);
    const editRes = await editor.editMovie(sequence, manifest, outDir, {
      autoTrim: false,
      audioCrossfadeSec: 0.12,
      skipMusic: true,
      skipRoomTone: true,
      deflicker: "auto",
      matchShots: true,
      masterAudio: true,
      targetLufs: -16.5,
      ceilingDbtp: -1.6,
    });
    expect(editRes.editedMoviePath).toBeTruthy();
    await fs.writeFile(
      path.join(outDir, "edl.json"),
      JSON.stringify(editRes.edl, null, 2),
    );

    const editedProbe = await probeMediaStreams(editRes.editedMoviePath!);
    expect(editedProbe?.video?.bt709Complete).toBe(true);
    expect(editedProbe?.avDriftSec ?? 0).toBeLessThanOrEqual(0.1);

    const editedAudio = await decodeAudioToF32Stereo(editRes.editedMoviePath!);
    const editedLoudness = measureAudioLoudness(editedAudio.samples, editedAudio.sampleRate);
    expect(editedLoudness.integratedLufs).toBeGreaterThanOrEqual(-17.2);
    expect(editedLoudness.integratedLufs).toBeLessThanOrEqual(-15.8);
    expect(editedLoudness.truePeakDbtp).toBeLessThanOrEqual(-1.4);

    // Verify no leftover temp files in director/
    const rootEntries = fsSync.readdirSync(outDir);
    expect(rootEntries.filter((e) => e.startsWith(".") && e.endsWith(".mp4"))).toEqual([]);

    // Run deterministic signal QA gate across shots, seams, final, and edited
    const qaReport = await runDirectorQa({
      outputDir: tmpRoot,
      movieId,
      target: "all",
      strict: true,
    });
    expect(qaReport.summary.shots_checked).toBe(2);
    expect(qaReport.summary.cut_seams_checked).toBe(1);
    expect(qaReport.summary.deliveries_checked).toBe(2);
    expect(qaReport.defects).toEqual([]);
    expect(qaReport.passed).toBe(true);
    expect(fsSync.existsSync(path.join(outDir, "qa_report.json"))).toBe(true);

    const status = await inspectDirectorRun({ outputDir: tmpRoot, movieId });
    expect(status.delivery_qa_passed).toBe(true);

    await fs.rm(tmpRoot, { recursive: true, force: true });
  }, 30_000);

  it("short-circuits VLM video QA when the pre-VLM signal gate detects an all-black clip", async () => {
    const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), "director-pregate-"));
    const movieId = "pregate_movie";
    const outDir = path.join(tmpRoot, movieId, "director");
    const shotDir = path.join(outDir, "shots", "shot_001");
    await fs.mkdir(shotDir, { recursive: true });

    const styledPath = path.join(shotDir, "styled_base.png");
    const blackClip = path.join(shotDir, "black_gen.mp4");
    const goodClip = path.join(shotDir, "good_gen.mp4");
    await writeTestPng(styledPath, "0x808080");
    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-f", "lavfi", "-i", "color=c=black:s=320x180:r=24:d=1.0",
      "-c:v", "libx264", "-pix_fmt", "yuv420p", blackClip,
    ]);
    await execa("ffmpeg", [
      "-v", "error", "-y",
      "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=1.0",
      "-c:v", "libx264", "-pix_fmt", "yuv420p", goodClip,
    ]);

    const inspectSpy = vi
      .spyOn(VisualQAGate.prototype, "inspectVideoClipFrames")
      .mockResolvedValue({
        passed: true,
        noFourthWallBreak: true,
        silentListenerMouthClosed: true,
        noDuplicateHumans: true,
        noSubtitlesOrTextOverlays: true,
        stationaryPostureAndPositionPreserved: true,
        defects: [],
        repairPromptDelta: null,
        score: 95,
        confidence: 0.95,
      });

    let callIdx = 0;
    const mockVideoProvider = {
      generateVideo: vi.fn(async () => {
        callIdx++;
        return callIdx === 1 ? blackClip : goodClip;
      }),
    };

    const sequence: DirectorSequence = {
      movie_id: movieId,
      metadata: { title: "PreGate", global_style: "Realism" },
      characters: [
        {
          id: "ALICE",
          dna_prompt: "Detective",
          sex: "female",
          age: "35",
          voice_ref_wav: "voices/alice.wav",
        },
      ],
      locations: [{ id: "office", location_prompt: "Office" }],
      props: [],
      scenes: [
        {
          scene_id: "scene_01",
          location_id: "office",
          synopsis: "Test scene",
          standing_set_id: "office_set",
          shots: [
            {
              shot_id: "shot_001",
              beat: "beat_1",
              shot_type: "MCU",
              camera_movement: "slow_dolly_in",
              visual_details: "Alice stands in the office.",
              target_duration_seconds: 1.0,
              transition_out: "cut",
            },
          ],
        },
      ],
    };

    const manifest: RenderManifest = {
      movie_id: movieId,
      scene_id: "scene_01",
      blend_file: "office_set.blend",
      shots: [
        {
          shot_id: "shot_001",
          set_id: "office_set",
          marker_name: "F_01",
          marker_frame: 1,
          camera_name: "CAM_1",
          beauty_path: "shots/shot_001/beauty.png",
          depth_path: "shots/shot_001/depth.png",
          metadata_path: "shots/shot_001/metadata.json",
          end_frame: 24,
          styled_path: "shots/shot_001/styled_base.png",
        },
      ],
    };

    const ctx = makeMockCtx(tmpRoot, movieId, {
      videoProvider: mockVideoProvider as any,
      options: {
        outputDir: tmpRoot,
        movieId,
        videoModel: "ltx-2.5" as any,
        skipAmbient: true,
        autoTrim: false,
        optimizePrompts: false,
        qaEnabled: true,
        videoSignalQa: true,
        masterAudio: false,
        matchShots: false,
        deflicker: "off",
      },
    });

    await generateMotionDetailed(ctx, sequence, manifest, {
      shotId: "shot_001",
      assembleMovie: false,
      tagMode: "none",
    });

    // Attempt 1 returned an all-black clip -> pre-gate rejected it WITHOUT calling VLM!
    // Attempt 2 returned a valid moving clip -> VLM was called once on attempt 2 only.
    expect(mockVideoProvider.generateVideo).toHaveBeenCalledTimes(2);
    expect(inspectSpy).toHaveBeenCalledTimes(1);
    expect(fsSync.existsSync(path.join(shotDir, "signal_qa.json"))).toBe(true);

    inspectSpy.mockRestore();
    await fs.rm(tmpRoot, { recursive: true, force: true });
  }, 30_000);
});
