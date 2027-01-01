import { execa } from "execa";
import fs from "node:fs/promises";
import fsSync from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import {
  generateDirectorSound,
  isPlayablePhysicalSfxCue,
} from "../src/pipeline/director/sound-stage";
import { buildInstrumentalLyricsTags } from "../src/pipeline/providers/comfy-audio-provider";
import type { DirectorStageContext } from "../src/pipeline/director/types";
import type { DirectorSequence } from "../src/schemas/director-sequence";
import type { RenderManifest } from "../src/schemas/render-manifest";
import { ShotAssembler } from "../src/utils/shot-assembler";
import {
  buildContiguousSceneSpans,
  mixTimelineSoundBed,
  type SoundManifest,
} from "../src/utils/timeline-audio-mixer";

describe("Director sound stage & timeline audio mixer", () => {
  it("runs spotting -> caption rewrite -> LLM unload -> MOSS SFX batch -> MiniMax music batch, preserves audio_meta, and caches by hash", async () => {
    const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), "director-sound-"));
    const outDir = path.join(tmpRoot, "movie_1", "director");
    const shot1Dir = path.join(outDir, "shots", "shot_001");
    await fs.mkdir(shot1Dir, { recursive: true });

    // Pre-existing dialogue audio_meta.json must be preserved
    await fs.writeFile(
      path.join(shot1Dir, "audio_meta.json"),
      JSON.stringify({
        voiceAudioPath: "shots/shot_001/speech.mp3",
        usedVoiceConversion: true,
        dialogueOffset: 0,
        voiceFilter: null,
        trimStartSec: 0.2,
        trimEndSec: 3.1,
      }),
    );

    const callOrder: string[] = [];
    const mockLlm = {
      generateObject: vi.fn(async (prompt: string) => {
        if (prompt.includes("Shots:")) {
          callOrder.push("spot");
          return {
            room_tone_prompt: "Quiet late-night library ambience, faint HVAC hum",
            score_cue: "Brooding solo cello and muted felt piano underscore",
            shots: [
              {
                shot_id: "shot_001",
                foley_cues: [
                  {
                    description: "Heavy glass tumbler set gently on wooden desk",
                    offset_s: 0.5,
                    duration_s: 2,
                  },
                  {
                    description: "Distorted, low-fidelity voice through telephone earpiece",
                    offset_s: 1.0,
                    duration_s: 3,
                  },
                  {
                    description: "Sudden cessation of tea tray movement",
                    offset_s: 2.0,
                    duration_s: 1,
                  },
                ],
              },
            ],
          };
        }
        if (prompt.includes("Available style families")) {
          callOrder.push("rewrite_route");
          return {
            primary_family: "cinematic-orchestral-epic",
            brief: {
              macro_genre: "chamber score",
              mood_arc: "tense stillness",
              tempo_groove: "slow pulse",
              vocal_mode: "instrumental",
              core_instruments: "cello, piano",
              section_plan: "Intro -> Instrumental -> Outro",
            },
          };
        }
        callOrder.push("rewrite_select");
        return { foundation_id: "cinematic-orchestral-ballad_0001" };
      }),
      generateText: vi.fn(async () => {
        callOrder.push("rewrite_synthesize");
        return [
          "### Global Metadata",
          "Chamber film score with restrained dark ambient tension and unhurried measured pulse across a spacious stereo field. Begins quietly with minimal harmonic movement, thickens softly in the midpoint, and fades gently into silence. Warm acoustic production with clean low-mid control leaving space for spoken dialogue.",
          "### Vocal Details",
          "Strictly instrumental with no vocals, no singing, and no choir. A muted solo cello carries the main melodic voice supported by soft felt piano chords and distant sustained string textures.",
          "### Arrangement",
          "Intro: enters softly with sustained low strings and hushed room resonance. Instrumental: introduces the solo cello line over sparse felt piano arpeggios while keeping dynamics controlled and spacious. Bridge: strips back the piano to leave suspended string harmonics. Outro: peels back layers smoothly into a fragile decaying tail.",
        ].join("\n");
      }),
      unload: vi.fn(async () => {
        callOrder.push("unload");
      }),
    };

    const dummyMp3 = Buffer.from("fake-mp3-data");
    const mockAudio = {
      convertVoice: vi.fn(),
      generateSpeech: vi.fn(),
      generateAmbientAudio: vi.fn(),
      close: vi.fn(),
      generateSfx: vi.fn(async (opts: any) => {
        callOrder.push(`sfx:${opts.model}:${opts.filename_prefix}`);
        const p = path.join(opts.output_dir, `${opts.filename_prefix}_raw.mp3`);
        await fs.mkdir(opts.output_dir, { recursive: true });
        await fs.writeFile(p, dummyMp3);
        return p;
      }),
      generateMusic: vi.fn(async (opts: any) => {
        callOrder.push(`music:${opts.model}:${opts.filename_prefix}`);
        const p = path.join(opts.output_dir, `${opts.filename_prefix}_raw.mp3`);
        await fs.mkdir(opts.output_dir, { recursive: true });
        await fs.writeFile(p, dummyMp3);
        return p;
      }),
    };

    const sequence: DirectorSequence = {
      movie_id: "movie_1",
      metadata: { title: "Test", global_style: "Neo-noir" },
      characters: [],
      locations: [{ id: "LOC_1", location_prompt: "Dim oak library" }],
      scenes: [
        {
          scene_id: "scene_01",
          location_id: "LOC_1",
          synopsis: "A detective pauses at a desk.",
          shots: [
            {
              shot_id: "shot_001",
              shot_type: "MS",
              asset_mode: "generate",
              visual_details: "Detective sets a glass tumbler on the desk.",
              target_duration_seconds: 5,
            },
          ],
        },
      ],
    };

    const manifest: RenderManifest = {
      movie_id: "movie_1",
      scene_id: "scene_01",
      blend_file: "scene.blend",
      render_engine: "EEVEE",
      resolution: [1280, 720],
      shots: [
        {
          shot_id: "shot_001",
          marker_name: "M1",
          marker_frame: 1,
          camera_name: "CAM_1",
          beauty_path: "b.png",
          depth_path: "d.png",
          metadata_path: "m.json",
        },
      ],
    };

    const ctx = {
      options: { outputDir: tmpRoot, movieId: "movie_1" },
      llmProvider: mockLlm,
      fastLlmProvider: mockLlm,
      audioProvider: mockAudio,
      shotAssembler: new ShotAssembler(),
      getOutputDir: () => outDir,
    } as unknown as DirectorStageContext;

    const first = await generateDirectorSound(ctx, sequence, manifest);
    expect(first.spotted_scenes).toEqual(["scene_01"]);
    expect(first.generated_room_tones).toEqual(["scene_01"]);
    expect(first.generated_sfx_shots).toEqual(["shot_001"]);
    expect(first.generated_scores).toEqual(["scene_01"]);
    expect(first.failed_items).toEqual([]);

    // Verify strict batch order: LLM work -> unload -> all SFX -> all music
    const unloadIdx = callOrder.indexOf("unload");
    const firstSfxIdx = callOrder.findIndex((c) => c.startsWith("sfx:"));
    const firstMusicIdx = callOrder.findIndex((c) => c.startsWith("music:"));
    expect(unloadIdx).toBeGreaterThan(-1);
    expect(firstSfxIdx).toBeGreaterThan(unloadIdx);
    expect(firstMusicIdx).toBeGreaterThan(firstSfxIdx);
    expect(
      callOrder.slice(0, unloadIdx).every((c) => !c.startsWith("sfx:") && !c.startsWith("music:")),
    ).toBe(true);

    // Verify audio_meta.json kept dialogue fields and merged foleyAudioPaths
    const updatedMeta = JSON.parse(
      await fs.readFile(path.join(shot1Dir, "audio_meta.json"), "utf-8"),
    );
    expect(updatedMeta.voiceAudioPath).toBe("shots/shot_001/speech.mp3");
    expect(updatedMeta.usedVoiceConversion).toBe(true);
    expect(updatedMeta.trimStartSec).toBe(0.2);
    expect(updatedMeta.foleyAudioPaths).toHaveLength(1);
    expect(updatedMeta.foleyAudioPaths[0].path).toBe("shots/shot_001/sfx_0.mp3");

    // Verify moveIfDifferent removed ComfyUI *_raw.mp3 duplicates
    expect(fsSync.existsSync(path.join(outDir, "audio", "room_tone_scene_01_raw.mp3"))).toBe(false);
    expect(fsSync.existsSync(path.join(outDir, "audio", "score_scene_01_raw.mp3"))).toBe(false);
    expect(fsSync.existsSync(path.join(shot1Dir, "sfx_shot_001_0_raw.mp3"))).toBe(false);

    // Verify instrumental lyrics tags aligned across rewriter & generateMusic
    const expectedLyrics = buildInstrumentalLyricsTags(10);
    expect(mockAudio.generateMusic).toHaveBeenCalledWith(
      expect.objectContaining({ lyrics: expectedLyrics }),
    );
    const rewriterStage3Prompt = String(mockLlm.generateText.mock.calls[0][0]);
    expect(rewriterStage3Prompt).toContain("[Intro]");
    expect(rewriterStage3Prompt).toContain("[Instrumental]");
    expect(rewriterStage3Prompt).toContain("[Outro]");

    // Verify sound_manifest.json persisted
    const soundManifest: SoundManifest = JSON.parse(
      await fs.readFile(first.sound_manifest_path, "utf-8"),
    );
    expect(soundManifest.sfx_model).toBe("moss-sfx-2");
    expect(soundManifest.music_model).toBe("minimax-music-3");
    expect(soundManifest.scenes.scene_01.room_tone_path).toBe("audio/room_tone_scene_01.mp3");
    expect(soundManifest.scenes.scene_01.score_path).toBe("audio/score_scene_01.mp3");
    expect(soundManifest.scenes.scene_01.lyrics).toBe(expectedLyrics);

    // Second run hits hash caches and generates nothing new
    const second = await generateDirectorSound(ctx, sequence, manifest, {
      spot: false,
    });
    expect(second.generated_room_tones).toEqual([]);
    expect(second.generated_sfx_shots).toEqual([]);
    expect(second.generated_scores).toEqual([]);
    expect(mockAudio.generateSfx).toHaveBeenCalledTimes(2);
    expect(mockAudio.generateMusic).toHaveBeenCalledTimes(1);

    // Force flags regenerate cached tracks
    const third = await generateDirectorSound(ctx, sequence, manifest, {
      spot: false,
      forceSfx: true,
      forceMusic: true,
    });
    expect(third.generated_room_tones).toEqual(["scene_01"]);
    expect(third.generated_sfx_shots).toEqual(["shot_001"]);
    expect(third.generated_scores).toEqual(["scene_01"]);

    await fs.rm(tmpRoot, { recursive: true, force: true });
  });

  it("mixes per-shot foley via ShotAssembler and timeline room tone + shorter-than-span score with sidechain ducking via FFmpeg", async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "ffmix-sound-"));
    const videoPath = path.join(tmpDir, "base.mp4");
    const voicePath = path.join(tmpDir, "voice.wav");
    const foleyPath = path.join(tmpDir, "foley.wav");
    const shotOutPath = path.join(tmpDir, "final_shot.mp4");
    const roomTonePath = path.join(tmpDir, "room_tone.wav");
    const shortScorePath = path.join(tmpDir, "short_score.wav");
    const finalOutPath = path.join(tmpDir, "final_movie.mp4");

    await execa("ffmpeg", [
      "-y",
      "-f", "lavfi", "-i", "color=c=black:s=640x360:r=24:d=4",
      "-c:v", "libx264", "-pix_fmt", "yuv420p", videoPath,
    ]);
    await execa("ffmpeg", [
      "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2.5", voicePath,
    ]);
    await execa("ffmpeg", [
      "-y", "-f", "lavfi", "-i", "sine=frequency=1200:duration=0.4", foleyPath,
    ]);
    await execa("ffmpeg", [
      "-y", "-f", "lavfi", "-i", "anoisesrc=color=pink:duration=1.5:amplitude=0.05", roomTonePath,
    ]);
    // Score intentionally shorter (1.8s) than the 4s scene span (MiniMax max_duration ceiling case)
    await execa("ffmpeg", [
      "-y", "-f", "lavfi", "-i", "sine=frequency=220:duration=1.8", shortScorePath,
    ]);

    const assembler = new ShotAssembler();
    await assembler.assembleShot(videoPath, {
      outputPath: shotOutPath,
      voiceAudioPath: voicePath,
      foleyAudioPaths: [{ path: foleyPath, offsetSec: 0.6, volume: 0.8 }],
    });

    const manifest: SoundManifest = {
      movie_id: "movie_ff",
      sfx_model: "moss-sfx-2",
      music_model: "minimax-music-3",
      scenes: {
        scene_01: {
          scene_id: "scene_01",
          shot_ids: ["shot_001"],
          duration_sec: 4,
          room_tone_path: roomTonePath,
          score_path: shortScorePath,
        },
      },
    };

    const spans = buildContiguousSceneSpans([
      { sceneId: "scene_01", durationSec: 2 },
      { sceneId: "scene_01", durationSec: 2 },
    ]);
    expect(spans).toEqual([{ sceneId: "scene_01", startSec: 0, endSec: 4 }]);

    const didMix = await mixTimelineSoundBed(shotOutPath, finalOutPath, manifest, spans, {
      baseDir: tmpDir,
      duckMusic: true,
    });
    expect(didMix).toBe(true);

    const { stdout } = await execa("ffprobe", [
      "-v", "error",
      "-show_entries", "stream=codec_type,codec_name,sample_rate,channels",
      "-of", "json",
      finalOutPath,
    ]);
    const probe = JSON.parse(stdout);
    const vStream = probe.streams.find((s: any) => s.codec_type === "video");
    const aStream = probe.streams.find((s: any) => s.codec_type === "audio");
    expect(vStream?.codec_name).toBe("h264");
    expect(aStream?.sample_rate).toBe("48000");
    expect(aStream?.channels).toBe(2);

    await fs.rm(tmpDir, { recursive: true, force: true });
  });

  it("filters out voice, radio transmission, and abstract non-sound SFX cues via isPlayablePhysicalSfxCue", () => {
    expect(isPlayablePhysicalSfxCue("Heavy brass stamp striking manila folder")).toBe(true);
    expect(isPlayablePhysicalSfxCue("Porcelain cup clinking on wooden saucer")).toBe(true);
    expect(isPlayablePhysicalSfxCue("Distorted, low-fidelity voice through telephone earpiece")).toBe(false);
    expect(isPlayablePhysicalSfxCue("Static-heavy, distorted police radio transmission")).toBe(false);
    expect(isPlayablePhysicalSfxCue("Sudden cessation of tea tray movement")).toBe(false);
    expect(isPlayablePhysicalSfxCue("Brief awkward silence")).toBe(false);
    expect(isPlayablePhysicalSfxCue("Whispering behind a closed door")).toBe(false);
    expect(isPlayablePhysicalSfxCue("Absence of footsteps")).toBe(false);
  });
});
