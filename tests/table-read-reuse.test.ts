import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import {
  computeTableReadClipCacheKey,
  extractTableReadGeminiCasting,
  matchSequenceToTableRead,
} from "../src/pipeline/director/table-read-reuse";
import { generateStoryboardDetailed } from "../src/pipeline/director/blender-stage";
import { normalizeSpeakerKey } from "../src/pipeline/director/voice-utils";

describe("table-read-reuse", () => {
  it("normalizes speaker keys identically across space and underscore forms", () => {
    expect(normalizeSpeakerKey("CLAIRE EATON")).toBe("CLAIRE_EATON");
    expect(normalizeSpeakerKey("claire_eaton (O.S.)")).toBe("CLAIRE_EATON");
    expect(normalizeSpeakerKey("PEASE")).toBe("PEASE");
  });

  it("matches Python _clip_cache_key SHA-256 on real ep01_table_read.json L0007", () => {
    const trPath = path.resolve(
      "projects/01_quiet_title_cinemas/exports/table_read_gemini/ep01_table_read.json",
    );
    if (!fs.existsSync(trPath)) return;
    const data = JSON.parse(fs.readFileSync(trPath, "utf-8"));
    const l0007Idx = data.cue_sheet.findIndex((c: any) => c.line_id === "L0007");
    const l0007 = data.cue_sheet[l0007Idx];
    const hash = computeTableReadClipCacheKey({
      engine: data.engine,
      workflowId: data.tts_model,
      voiceId: data.voice_casting[l0007.speaker],
      referenceText: l0007.gemini_style || "",
      text: l0007.gemini_text || l0007.normalized_text || l0007.text,
      seed: null,
    });
    const chunkStr = String(l0007Idx + 1).padStart(3, "0");
    const expectedFile = path.join(
      path.dirname(trPath),
      "ep01_lines",
      `L0007_${chunkStr}_${hash}.wav`,
    );
    expect(fs.existsSync(expectedFile)).toBe(true);
  });

  it("matches exact, merged same-speaker spans across interleaved action cues, and substring metadata-only", () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "shots_tr_test_"));
    try {
      const linesDir = path.join(tmpDir, "ep01_lines");
      fs.mkdirSync(linesDir, { recursive: true });
      const trPath = path.join(tmpDir, "ep01_table_read.json");
      const casting = {
        NARRATOR: "en-us-enzo",
        "HASSAN CALLAHAN": "en-us-assistant-2",
        "CLAIRE EATON": "en-us-assistant-13",
      };
      const mkCue = (
        line_id: string,
        idx: number,
        speaker: string,
        segment_type: string,
        text: string,
        gemini_text: string,
        gemini_style: string,
        audio_controls: any = {},
      ) => {
        const key = computeTableReadClipCacheKey({
          engine: "gemini",
          workflowId: "gemini-3.8-flash-tts",
          voiceId: (casting as any)[speaker],
          referenceText: gemini_style,
          text: gemini_text,
          seed: null,
        });
        fs.writeFileSync(
          path.join(linesDir, `${line_id}_${String(idx).padStart(3, "0")}_${key}.wav`),
          Buffer.from("RIFFmockwav"),
        );
        return {
          line_id,
          scene_id: "S001",
          segment_type,
          speaker,
          text,
          normalized_text: text,
          gemini_text,
          gemini_style,
          audio_controls,
        };
      };

      const data = {
        episode_num: 1,
        engine: "gemini",
        tts_model: "gemini-3.8-flash-tts",
        voice_casting: casting,
        cue_sheet: [
          mkCue("L0001", 1, "CLAIRE EATON", "dialogue", "Wait.", "Wait.", "calm", { emotion: "contentment" }),
          mkCue("L0002", 2, "HASSAN CALLAHAN", "dialogue", "First part.", "First part.", "low", { prosody: ["pitch_low"] }),
          mkCue("L0003", 3, "NARRATOR", "action", "He flips the folder.", "He flips the folder.", ""),
          mkCue("L0004", 4, "HASSAN CALLAHAN", "dialogue", "Second part.", "<short pause> Second part.", "restrained", { prosody: ["pause"] }),
          mkCue("L0005", 5, "CLAIRE EATON", "dialogue", "The county owes us forty-two parcels and a signed receipt.", "The county owes us forty-two parcels and a signed receipt.", "cold", { emotion: "contemplation" }),
        ],
      };
      fs.writeFileSync(trPath, JSON.stringify(data));

      const seq = {
        movie_id: "test_ep01",
        metadata: { title: "T", global_style: "Cinematic" },
        characters: [],
        locations: [],
        props: [],
        scenes: [
          {
            scene_id: "S001",
            location_id: "loc",
            shots: [
              { shot_id: "shot_001", shot_type: "CU", visual_details: "", target_duration_seconds: 2, dialogue: { speaker_id: "CLAIRE_EATON", text: "Wait." } },
              { shot_id: "shot_002", shot_type: "MCU", visual_details: "", target_duration_seconds: 3, dialogue: { speaker_id: "HASSAN_CALLAHAN", text: "First part. Second part." } },
              { shot_id: "shot_003", shot_type: "CU", visual_details: "", target_duration_seconds: 2, dialogue: { speaker_id: "CLAIRE_EATON", text: "Forty-two parcels." } },
            ],
          },
        ],
      } as any;

      const geminiMatches = matchSequenceToTableRead(seq, data, trPath, { targetEngine: "gemini" });
      expect(geminiMatches.get("shot_001")?.matchType).toBe("exact");
      expect(geminiMatches.get("shot_001")?.audioReusable).toBe(true);
      expect(geminiMatches.get("shot_002")?.matchType).toBe("merged");
      expect(geminiMatches.get("shot_002")?.clipPaths).toHaveLength(2);
      expect(geminiMatches.get("shot_002")?.audioReusable).toBe(true);
      expect(geminiMatches.get("shot_003")?.matchType).toBe("substring_metadata_only");
      expect(geminiMatches.get("shot_003")?.audioReusable).toBe(false);
      expect(geminiMatches.get("shot_003")?.geminiStyle).toBe("cold");

      // Engine mismatch: higgs3 table read reused for gemini -> tags only, no audio reuse
      const higgsData = { ...data, engine: "higgs3" };
      const mismatchMatches = matchSequenceToTableRead(seq, higgsData, trPath, { targetEngine: "gemini" });
      expect(mismatchMatches.get("shot_001")?.audioReusable).toBe(false);
      expect(mismatchMatches.get("shot_001")?.audioControls?.emotion).toBe("contentment");
      expect(extractTableReadGeminiCasting(data)).toEqual({
        HASSAN_CALLAHAN: "en-us-assistant-2",
        CLAIRE_EATON: "en-us-assistant-13",
      });
      expect(extractTableReadGeminiCasting(higgsData)).toEqual({});
    } finally {
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it("invalidates legacy Kokoro speech.mp3 without speech.meta.json when switching to Gemini + caches subsequent run", async () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "shots_sb_cache_"));
    const movieId = "cache_ep01";
    const outDir = path.join(tmpDir, movieId, "director");
    const shotDir = path.join(outDir, "shots", "shot_001");
    const vaultDir = path.join(tmpDir, movieId, "vault");
    fs.mkdirSync(shotDir, { recursive: true });
    fs.mkdirSync(path.join(tmpDir, "ep01_lines"), { recursive: true });

    // Create legacy Kokoro speech.mp3 (no speech.meta.json)
    const legacyMp3 = path.join(shotDir, "speech.mp3");
    fs.writeFileSync(legacyMp3, Buffer.from("LEGACY_KOKORO_AUDIO"));
    fs.writeFileSync(path.join(shotDir, "beauty.png"), Buffer.from("PNG"));

    // Create real tiny WAV via ffmpeg? Skip ffmpeg by checking mock or creating valid 0.5s sine wav using Buffer?
    // Wait: importTableReadAudioClip invokes ffmpeg, so write a valid minimal PCM WAV header + silence.
    const sampleRate = 24000;
    const dataBytes = sampleRate * 2 * 1; // 1s mono 16-bit
    const wav = Buffer.alloc(44 + dataBytes);
    wav.write("RIFF", 0, "ascii");
    wav.writeUInt32LE(36 + dataBytes, 4);
    wav.write("WAVEfmt ", 8, "ascii");
    wav.writeUInt32LE(16, 16);
    wav.writeUInt16LE(1, 20);
    wav.writeUInt16LE(1, 22);
    wav.writeUInt32LE(sampleRate, 24);
    wav.writeUInt32LE(sampleRate * 2, 28);
    wav.writeUInt16LE(2, 32);
    wav.writeUInt16LE(16, 34);
    wav.write("data", 36, "ascii");
    wav.writeUInt32LE(dataBytes, 40);

    const gText = "Testing reuse.";
    const gStyle = "calm";
    const key = computeTableReadClipCacheKey({
      engine: "gemini",
      workflowId: "gemini-3.8-flash-tts",
      voiceId: "en-us-assistant-13",
      referenceText: gStyle,
      text: gText,
      seed: null,
    });
    fs.writeFileSync(path.join(tmpDir, "ep01_lines", `L0001_001_${key}.wav`), wav);
    const trPath = path.join(tmpDir, "ep01_table_read.json");
    fs.writeFileSync(
      trPath,
      JSON.stringify({
        episode_num: 1,
        engine: "gemini",
        tts_model: "gemini-3.8-flash-tts",
        voice_casting: { "CLAIRE EATON": "en-us-assistant-13" },
        cue_sheet: [
          {
            line_id: "L0001",
            scene_id: "S001",
            segment_type: "dialogue",
            speaker: "CLAIRE EATON",
            text: gText,
            normalized_text: gText,
            gemini_text: gText,
            gemini_style: gStyle,
            audio_controls: { emotion: "contentment" },
          },
        ],
      }),
    );

    const sequence = {
      movie_id: movieId,
      metadata: { title: "Cache Test", global_style: "Cinematic" },
      characters: [{ id: "CLAIRE_EATON", dna_prompt: "woman", voice_ref_wav: "a.mp3" }],
      locations: [{ id: "loc", location_prompt: "room" }],
      props: [],
      scenes: [
        {
          scene_id: "S001",
          location_id: "loc",
          shots: [
            {
              shot_id: "shot_001",
              shot_type: "MCU",
              camera_movement: "static",
              visual_details: "Claire speaks.",
              target_duration_seconds: 2.0,
              dialogue: { speaker_id: "CLAIRE_EATON", text: gText, emotion: "calm" },
            },
          ],
        },
      ],
    } as any;

    const manifest = {
      movie_id: movieId,
      scene_id: "S001",
      blend_file: "test.blend",
      render_engine: "CYCLES",
      resolution: [1920, 1080],
      shots: [
        {
          shot_id: "shot_001",
          marker_name: "shot_001",
          marker_frame: 1,
          camera_name: "CAM_1",
          beauty_path: "shots/shot_001/beauty.png",
          depth_path: "shots/shot_001/depth.png",
          metadata_path: "shots/shot_001/metadata.json",
        },
      ],
    } as any;

    const assembleShotMock = vi.fn(async (_img: string, opts: any) => {
      // Write a tiny valid mp4 using ffmpeg so concat succeeds
      const { execa } = await import("execa");
      await execa("ffmpeg", [
        "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=0.5:r=24",
        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "0.5",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", opts.outputPath,
      ]);
      return opts.outputPath;
    });

    const ctx = {
      options: {
        outputDir: tmpDir,
        movieId,
        ttsEngine: "gemini" as const,
        tableReadPath: trPath,
        tagMode: "auto" as const,
      },
      llmProvider: { apiKey: "", generateObject: vi.fn(), generateText: vi.fn() },
      shotAssembler: {
        detectSpeechBounds: vi.fn().mockResolvedValue(null),
        getAudioDurationSeconds: vi.fn().mockResolvedValue(1.0),
        assembleStoryboardShot: assembleShotMock,
      },
      getOutputDir: () => outDir,
      getVaultDir: () => vaultDir,
    } as any;

    try {
      const r1 = await generateStoryboardDetailed(ctx, sequence, manifest);
      expect(r1.ttsEngine).toBe("gemini");
      expect(r1.reusedTableReadClips).toBe(1);
      expect(r1.cachedClips).toBe(0);
      expect(r1.synthesizedClips).toBe(0);
      expect(r1.totalCostUsd).toBe(0);
      expect(fs.readFileSync(legacyMp3).toString("utf-8")).not.toBe("LEGACY_KOKORO_AUDIO");
      const meta = JSON.parse(fs.readFileSync(path.join(shotDir, "speech.meta.json"), "utf-8"));
      expect(meta.engine).toBe("gemini");
      expect(meta.source).toBe("table_read");
      expect(fs.existsSync(path.join(vaultDir, "voices", "gemini_voice_cast.json"))).toBe(true);

      // Second identical run should hit speech.meta.json cache
      const r2 = await generateStoryboardDetailed(ctx, sequence, manifest);
      expect(r2.reusedTableReadClips).toBe(0);
      expect(r2.cachedClips).toBe(1);
      expect(r2.synthesizedClips).toBe(0);
      expect(r2.totalCostUsd).toBe(0);
    } finally {
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});
