import fsSync from "node:fs";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { withFileLock, writeJsonAtomic } from "../src/utils/atomic-json";
import { inspectDirectorRun } from "../src/pipeline/director/status-inspector";
import { patchDirectorShot } from "../src/pipeline/director/shot-patcher";
import { adjustDirectorCamera } from "../src/pipeline/director/camera-adjuster";
import { DirectorOrchestrator } from "../src/pipeline/director-orchestrator";

function buildFixtureSequence(movieId: string) {
  return {
    movie_id: movieId,
    metadata: { title: "Test Movie", global_style: "Cinematic Noir" },
    characters: [
      {
        id: "LIEUTENANT",
        dna_prompt: "Detective in trench coat",
        voice_ref_wav: "voices/columbo.wav",
      },
      {
        id: "DISPATCHER",
        dna_prompt: "Off-screen voice",
        presence: "voice_only",
        voice_ref_wav: "voices/female.wav",
      },
    ],
    locations: [{ id: "LOC_1", location_prompt: "Office interior" }],
    props: [{ id: "KEYCARD", prompt: "Plastic keycard" }],
    scenes: [
      {
        scene_id: "scene_01",
        location_id: "LOC_1",
        standing_set_id: "office_set",
        synopsis: "Opening beat",
        shots: [
          {
            shot_id: "shot_001",
            shot_type: "MCU",
            camera_movement: "static",
            visual_details: "Lieutenant stares at the desk.",
            subject: "LIEUTENANT",
            target_duration_seconds: 3.0,
            dialogue: {
              speaker_id: "LIEUTENANT",
              text: "Just one more thing.",
              emotion: "calm",
            },
          },
          {
            shot_id: "shot_002",
            shot_type: "INSERT",
            camera_movement: "static",
            visual_details: "Close up of keycard.",
            subject: "KEYCARD",
            target_duration_seconds: 2.5,
          },
        ],
      },
    ],
  };
}

function buildFixtureManifest(movieId: string, blendFile: string) {
  return {
    movie_id: movieId,
    scene_id: "scene_01",
    blend_file: blendFile,
    render_engine: "CYCLES",
    resolution: [1920, 1080] as [number, number],
    location_ref_path: "location_ref.png",
    shots: [
      {
        shot_id: "shot_001",
        set_id: "office_set",
        marker_name: "shot_001",
        marker_frame: 1,
        end_frame: null,
        camera_name: "CAM_MCU_LIEUTENANT",
        beauty_path: "shots/shot_001/beauty.png",
        depth_path: "shots/shot_001/depth.png",
        metadata_path: "shots/shot_001/metadata.json",
        styled_path: "shots/shot_001/styled_base.png",
      },
      {
        shot_id: "shot_002",
        set_id: "office_set",
        marker_name: "shot_002",
        marker_frame: 73,
        end_frame: null,
        camera_name: "CAM_INSERT_KEYCARD",
        beauty_path: "shots/shot_002/beauty.png",
        depth_path: "shots/shot_002/depth.png",
        metadata_path: "shots/shot_002/metadata.json",
      },
    ],
  };
}

describe("Director Atomic Tools", () => {
  let tmpRoot: string;
  const movieId = "atomic_test_movie";

  beforeEach(async () => {
    tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), "shots_atomic_"));
  });

  afterEach(async () => {
    vi.restoreAllMocks();
    await fs.rm(tmpRoot, { recursive: true, force: true });
  });

  it("serializes concurrent mutations with withFileLock and writes atomically via writeJsonAtomic", async () => {
    const targetPath = path.join(tmpRoot, "counter.json");
    await writeJsonAtomic(targetPath, { count: 0 });

    await Promise.all(
      Array.from({ length: 8 }, async () => {
        await withFileLock(targetPath, async () => {
          const cur = JSON.parse(await fs.readFile(targetPath, "utf-8"));
          await new Promise((r) => setTimeout(r, 10));
          cur.count += 1;
          await writeJsonAtomic(targetPath, cur);
        });
      }),
    );

    const final = JSON.parse(await fs.readFile(targetPath, "utf-8"));
    expect(final.count).toBe(8);
    expect(fsSync.existsSync(`${targetPath}.lock`)).toBe(false);
  });

  it("inspectDirectorRun detects staleness, QA failures, static mismatch, and 1-to-1 desync", async () => {
    const dirPath = path.join(tmpRoot, movieId, "director");
    const shot1Dir = path.join(dirPath, "shots", "shot_001");
    const shot2Dir = path.join(dirPath, "shots", "shot_002");
    await fs.mkdir(path.join(shot1Dir, "turns"), { recursive: true });
    await fs.mkdir(shot2Dir, { recursive: true });

    const seq = buildFixtureSequence(movieId);
    // Deliberate static mismatch on shot_002
    (seq.scenes[0].shots[1] as any).camera_movement = "slow_dolly_in";
    const manifest = buildFixtureManifest(
      movieId,
      path.join(dirPath, "office_set_staged.blend"),
    );

    await writeJsonAtomic(path.join(dirPath, "director_sequence.json"), seq);
    await writeJsonAtomic(path.join(dirPath, "render_manifest.json"), manifest);
    await writeJsonAtomic(path.join(dirPath, "setup_qa_report.json"), {
      shots: [
        { shot_id: "shot_001", status: "PASS", checks: { frustum_match: true } },
        {
          shot_id: "shot_002",
          status: "FAIL",
          checks: { los_match: false },
          remediation_notes: ["Blocked by lamp"],
        },
      ],
    });

    // Write beauty and older styled_base for shot_001
    const styledPath = path.join(shot1Dir, "styled_base.png");
    const beautyPath = path.join(shot1Dir, "beauty.png");
    await fs.writeFile(styledPath, Buffer.from("styled_old"));
    await fs.writeFile(beautyPath, Buffer.from("beauty_new"));
    const nowSec = Date.now() / 1000;
    await fs.utimes(styledPath, nowSec - 20, nowSec - 20);
    await fs.utimes(beautyPath, nowSec, nowSec);

    await writeJsonAtomic(path.join(shot1Dir, "turns", "qa_report.json"), {
      passed: false,
      defects: ["Character shifted left"],
    });
    await fs.writeFile(path.join(dirPath, "location_ref.png"), Buffer.from("loc"));

    const report = await inspectDirectorRun({ outputDir: tmpRoot, movieId });
    expect(report.summary.total_shots).toBe(2);
    expect(report.summary.failed_setup_qa).toBe(1);
    expect(report.summary.failed_style_qa).toBe(1);
    expect(report.failed_shots).toEqual(["shot_001", "shot_002"]);
    expect(report.location_refs.missing_realistic_sets).toEqual(["default"]);

    const s1 = report.shots.find((s) => s.shot_id === "shot_001")!;
    expect(s1.style_fresh).toBe(false);
    expect(s1.stale_reasons).toContain("styled_base.png is older than beauty.png");
    expect(s1.style_qa_defects).toContain("Character shifted left");

    const s2 = report.shots.find((s) => s.shot_id === "shot_002")!;
    expect(s2.setup_qa_status).toBe("fail");
    expect(s2.stale_reasons.some((r) => r.includes("camera_movement='slow_dolly_in'"))).toBe(true);
  });

  it("inspectDirectorRun treats clean REMEDIATED setup QA entries as pass and flags WARN/issues or failed checks", async () => {
    const dirPath = path.join(tmpRoot, movieId, "director");
    await fs.mkdir(dirPath, { recursive: true });
    const seq = buildFixtureSequence(movieId);
    seq.scenes[0].shots[1].camera_movement = "static";
    const manifest = buildFixtureManifest(
      movieId,
      path.join(dirPath, "office_set_staged.blend"),
    );
    await writeJsonAtomic(path.join(dirPath, "director_sequence.json"), seq);
    await writeJsonAtomic(path.join(dirPath, "render_manifest.json"), manifest);
    await writeJsonAtomic(path.join(dirPath, "setup_qa_report.json"), {
      shots: [
        {
          shot_id: "shot_001",
          status: "REMEDIATED",
          checks: { frustum_match: true, obstacle_match: true },
          issues: [],
          remediation_notes: ["Pushed actor out of chair"],
        },
        {
          shot_id: "shot_002",
          status: "WARN",
          checks: { frustum_match: true, obstacle_match: true },
          issues: ["Actor slightly near wall"],
          remediation_notes: [],
        },
      ],
    });
    const shot1Dir = path.join(dirPath, "shots", "shot_001");
    const shot2Dir = path.join(dirPath, "shots", "shot_002");
    await fs.mkdir(shot1Dir, { recursive: true });
    await fs.mkdir(shot2Dir, { recursive: true });
    await fs.writeFile(path.join(shot1Dir, "beauty.png"), Buffer.from("b1"));
    await fs.writeFile(path.join(shot2Dir, "beauty.png"), Buffer.from("b2"));

    const report = await inspectDirectorRun({ outputDir: tmpRoot, movieId });
    expect(report.summary.failed_setup_qa).toBe(1);
    expect(report.failed_shots).toEqual(["shot_002"]);
    expect(report.shots.find((s) => s.shot_id === "shot_001")!.setup_qa_status).toBe("pass");
    const s2 = report.shots.find((s) => s.shot_id === "shot_002")!;
    expect(s2.setup_qa_status).toBe("fail");
    expect(s2.setup_qa_notes).toContain("Actor slightly near wall");

    // A REMEDIATED entry with a false check must still fail
    await writeJsonAtomic(path.join(dirPath, "setup_qa_report.json"), {
      shots: [
        {
          shot_id: "shot_001",
          status: "REMEDIATED",
          checks: { frustum_match: false },
          issues: [],
          remediation_notes: ["Attempted auto-fit"],
        },
        {
          shot_id: "shot_002",
          status: "PASS",
          checks: { frustum_match: true },
          issues: [],
        },
      ],
    });
    const report2 = await inspectDirectorRun({ outputDir: tmpRoot, movieId });
    expect(report2.summary.failed_setup_qa).toBe(1);
    expect(report2.failed_shots).toEqual(["shot_001"]);
    expect(report2.shots.find((s) => s.shot_id === "shot_001")!.setup_qa_status).toBe("fail");
  });

  it("patchDirectorShot updates sequence and manifest atomically, invalidates downstream, and guards static camera_movement", async () => {
    const dirPath = path.join(tmpRoot, movieId, "director");
    await fs.mkdir(dirPath, { recursive: true });
    const seq = buildFixtureSequence(movieId);
    const manifest = buildFixtureManifest(
      movieId,
      path.join(dirPath, "office_set_staged.blend"),
    );
    manifest.shots[0].video_path = "shots/shot_001/motion.mp4" as any;
    manifest.shots[0].assembled_path = "shots/shot_001/final_shot.mp4" as any;

    await writeJsonAtomic(path.join(dirPath, "director_sequence.json"), seq);
    await writeJsonAtomic(path.join(dirPath, "render_manifest.json"), manifest);

    // Guard against setting non-static camera_movement when end_frame is null
    await expect(
      patchDirectorShot({
        outputDir: tmpRoot,
        movieId,
        shotId: "1",
        patch: { cameraMovement: "slow_dolly_in" },
      }),
    ).rejects.toThrow(/end_frame is null/i);

    const patchRes = await patchDirectorShot({
      outputDir: tmpRoot,
      movieId,
      shotId: "1",
      patch: {
        shotType: "CU",
        cameraName: "CAM_CU_LIEUTENANT",
        lensMm: 85,
        priority: "must",
      },
    });

    expect(patchRes.shot_id).toBe("shot_001");
    expect(patchRes.changed_fields).toEqual(
      expect.arrayContaining(["shot_type", "lens_mm", "director_priority", "camera_name"]),
    );
    expect(patchRes.invalidated_paths).toEqual(
      expect.arrayContaining([
        "shots/shot_001/styled_base.png",
        "shots/shot_001/motion.mp4",
        "shots/shot_001/final_shot.mp4",
      ]),
    );

    const updatedSeq = JSON.parse(
      await fs.readFile(path.join(dirPath, "director_sequence.json"), "utf-8"),
    );
    const updatedManifest = JSON.parse(
      await fs.readFile(path.join(dirPath, "render_manifest.json"), "utf-8"),
    );
    expect(updatedSeq.scenes[0].shots[0].shot_type).toBe("CU");
    expect(updatedSeq.scenes[0].shots[0].lens_mm).toBe(85);
    expect(updatedManifest.shots[0].camera_name).toBe("CAM_CU_LIEUTENANT");
    expect(updatedManifest.shots[0].styled_path).toBeNull();
  });

  it("adjustDirectorCamera updates manifest camera_name from report JSON and triggers forceRender when reRender is true", async () => {
    const dirPath = path.join(tmpRoot, movieId, "director");
    await fs.mkdir(dirPath, { recursive: true });
    const blendPath = path.join(dirPath, "office_set_staged.blend");
    await fs.writeFile(blendPath, "mock-blend");

    const seq = buildFixtureSequence(movieId);
    const manifest = buildFixtureManifest(movieId, blendPath);
    await writeJsonAtomic(path.join(dirPath, "director_sequence.json"), seq);
    await writeJsonAtomic(path.join(dirPath, "render_manifest.json"), manifest);

    const fakeBlender = path.join(tmpRoot, "fake_blender.sh");
    await fs.writeFile(
      fakeBlender,
      `#!/usr/bin/env python3
import json, sys
args = sys.argv[1:]
report_path = args[args.index("--report-json") + 1]
with open(report_path, "w") as f:
    json.dump({
        "ok": True,
        "shot_id": "shot_001",
        "marker_name": "shot_001",
        "start_frame": 1,
        "end_frame": 1,
        "previous_camera": "CAM_MCU_LIEUTENANT",
        "camera_name": "CAM_adj_shot_001",
        "cloned_for_shot": True,
        "rebound_camera": False,
        "location": [1.0, -2.0, 1.5],
        "lens_mm": 50.0,
        "target_world": [0.0, 0.0, 1.5],
        "target_ndc": [0.5, 0.5, 2.2],
        "in_frame": True,
        "obstructed": False,
        "blocker_name": None,
        "saved_blend": ${JSON.stringify(blendPath)},
    }, f)
`,
      { mode: 0o755 },
    );
    const prevBlender = process.env.BLENDER_PATH;
    process.env.BLENDER_PATH = fakeBlender;

    const reRenderCalls: any[] = [];
    let res: any;
    try {
      res = await adjustDirectorCamera(
        {
          outputDir: tmpRoot,
          movieId,
          shotId: "shot_001",
          offsetLocal: "0.1,0,0.2",
          lensMm: 50,
          reRender: true,
        },
        async (bp, _s, opts) => {
          reRenderCalls.push({ bp, opts });
        },
      );
    } finally {
      if (prevBlender === undefined) delete process.env.BLENDER_PATH;
      else process.env.BLENDER_PATH = prevBlender;
    }

    expect(res.camera_name).toBe("CAM_adj_shot_001");
    expect(res.cloned_for_shot).toBe(true);
    expect(res.re_rendered).toBe(true);
    expect(reRenderCalls).toEqual([
      { bp: blendPath, opts: { shotId: "shot_001", forceRender: true } },
    ]);

    const updatedManifest = JSON.parse(
      await fs.readFile(path.join(dirPath, "render_manifest.json"), "utf-8"),
    );
    expect(updatedManifest.shots[0].camera_name).toBe("CAM_adj_shot_001");
    expect(updatedManifest.shots[0].styled_path).toBeNull();
  });

  it("DirectorOrchestrator supports targeted generateAssets, generateLocationRefs, skipAssets/skipLocationRef in generateStyle, and atomic video/audio/assemble", async () => {
    const dirPath = path.join(tmpRoot, movieId, "director");
    const shot1Dir = path.join(dirPath, "shots", "shot_001");
    await fs.mkdir(shot1Dir, { recursive: true });
    const seq = buildFixtureSequence(movieId);
    // Simplify shot_002 out for clean single-shot atomic verification
    seq.scenes[0].shots = [seq.scenes[0].shots[0]];
    const manifest = buildFixtureManifest(
      movieId,
      path.join(dirPath, "office_set_staged.blend"),
    );
    manifest.shots = [manifest.shots[0]];

    await fs.writeFile(path.join(shot1Dir, "beauty.png"), Buffer.from("beauty"));
    await fs.writeFile(path.join(shot1Dir, "depth.png"), Buffer.from("depth"));
    await fs.writeFile(
      path.join(shot1Dir, "metadata.json"),
      JSON.stringify({
        characters_in_frame: [{ character_id: "LIEUTENANT", screen_side: "left" }],
        props_in_frame: [],
      }),
    );
    await fs.writeFile(path.join(dirPath, "location_ref.png"), Buffer.from("raw_loc"));
    await writeJsonAtomic(path.join(dirPath, "director_sequence.json"), seq);
    await writeJsonAtomic(path.join(dirPath, "render_manifest.json"), manifest);

    const mockLlm = {
      apiKey: "test-key",
      generateText: vi.fn().mockResolvedValue("optimized prompt"),
      generateObject: vi.fn(),
    };
    const mockImage = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from("generated_img")),
      editImage: vi.fn().mockResolvedValue(Buffer.from("edited_img")),
    };
    const mockAudio = {
      generateTTS: vi.fn().mockResolvedValue(Buffer.from("tts-mp3")),
      generateSpeech: vi.fn().mockResolvedValue("/tmp/speech.mp3"),
      convertVoice: vi.fn().mockResolvedValue("/tmp/vc.mp3"),
    };
    const mockVideo = {
      generateVideo: vi.fn().mockResolvedValue(path.join(shot1Dir, "motion.mp4")),
    };

    const orchestrator = new DirectorOrchestrator(
      mockLlm as any,
      mockImage as any,
      mockAudio as any,
      mockVideo as any,
      {
        outputDir: tmpRoot,
        movieId,
        qaEnabled: false,
        optimizePrompts: false,
      },
    );

    // 1. Standalone filtered assets
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});
    const assetRes = await orchestrator.generateAssets(seq as any, {
      characterIds: ["LIEUTENANT"],
    });
    const assetLogs = logSpy.mock.calls.map((args) => args.join(" ")).join("\n");
    logSpy.mockClear();
    expect(assetRes.generated_characters).toEqual(["LIEUTENANT"]);
    expect(assetRes.generated_props).toEqual([]);
    expect(assetRes.vault_dir).toBe(path.join(tmpRoot, movieId, "vault"));
    expect(assetRes.saved_paths).toEqual([
      path.join(tmpRoot, movieId, "vault", "characters", "LIEUTENANT", "dna_sheet.png"),
      path.join(tmpRoot, movieId, "vault", "characters", "LIEUTENANT", "side_profile.png"),
    ]);
    expect(assetLogs).toContain(assetRes.vault_dir);
    expect(assetLogs).toContain(assetRes.saved_paths[0]);
    expect(assetLogs).toContain(assetRes.saved_paths[1]);

    // 2. Standalone location-ref
    const { MannequinEditor } = await import("../src/pipeline/mannequin-editor");
    const refineSpy = vi
      .spyOn(MannequinEditor.prototype, "refineRealism")
      .mockResolvedValue(Buffer.from("realistic_loc"));
    const locRes = await orchestrator.generateLocationRefs(
      seq as any,
      manifest as any,
    );
    const locLogs = logSpy.mock.calls.map((args) => args.join(" ")).join("\n");
    logSpy.mockRestore();
    expect(locRes.output_dir).toBe(dirPath);
    expect(locRes.sets.office_set.generated).toBe(true);
    expect(locRes.sets.office_set.saved_path).toBe(
      path.join(dirPath, "location_ref_realistic.png"),
    );
    expect(locLogs).toContain(locRes.sets.office_set.saved_path);
    expect(refineSpy).toHaveBeenCalledTimes(1);

    // 3. generateStyle with skipAssets + skipLocationRef does not call refineRealism again
    const editShotSpy = vi
      .spyOn(MannequinEditor.prototype, "editShot")
      .mockResolvedValue(Buffer.from("styled_shot_1"));
    await orchestrator.generateStyle(seq as any, manifest as any, {
      shotId: "shot_001",
      skipAssets: true,
      skipLocationRef: true,
    });
    expect(refineSpy).toHaveBeenCalledTimes(1);
    expect(editShotSpy).toHaveBeenCalledTimes(1);
    expect(fsSync.existsSync(path.join(shot1Dir, "styled_base.png"))).toBe(true);

    // 4. Atomic video, audio, and assemble
    const videoRes = await orchestrator.generateVideoOnly(
      seq as any,
      manifest as any,
      { shotId: "shot_001" },
    );
    expect(videoRes.generated_shots).toEqual(["shot_001"]);
    await fs.writeFile(path.join(shot1Dir, "motion.mp4"), Buffer.from("mp4"));

    const audioRes = await orchestrator.generateAudioOnly(
      seq as any,
      manifest as any,
      { shotId: "shot_001" },
    );
    expect(audioRes.generated_shots).toEqual(["shot_001"]);
    expect(fsSync.existsSync(path.join(shot1Dir, "audio_meta.json"))).toBe(true);

    const assembleShotSpy = vi
      .spyOn((orchestrator as any).shotAssembler, "assembleShot")
      .mockImplementation(async (_v: any, opts: any) => {
        await fs.writeFile(opts.outputPath, Buffer.from("final_shot_mp4"));
        return opts.outputPath;
      });
    const assembleRes = await orchestrator.assembleOutputs(
      seq as any,
      manifest as any,
      { shotId: "shot_001", assembleMovie: false },
    );
    expect(assembleShotSpy).toHaveBeenCalledTimes(1);
    expect(assembleRes.assembled_shots).toEqual(["shot_001"]);
    expect(assembleRes.final_movie_path).toBeNull();
  });

  it("writes audio_meta.json from generateMotionDetailed and infers VC offset/auto-trim in assembleDirectorOutputs when absent", async () => {
    const tmpRoot = await fs.mkdtemp(
      path.join(os.tmpdir(), "shots_audio_parity_"),
    );
    const movieId = "audio_parity";
    const dirPath = path.join(tmpRoot, movieId, "director");
    const shot1Dir = path.join(dirPath, "shots", "shot_001");
    const shot2Dir = path.join(dirPath, "shots", "shot_002");
    const shot3Dir = path.join(dirPath, "shots", "shot_003");
    await fs.mkdir(shot1Dir, { recursive: true });
    await fs.mkdir(shot2Dir, { recursive: true });
    await fs.mkdir(shot3Dir, { recursive: true });

    const seq = {
      movie_id: movieId,
      title: "Audio Parity Test",
      characters: [
        { id: "ALICE", dna_prompt: "Detective.", voice_ref_wav: "voices/alice.wav" },
        { id: "DISPATCH", dna_prompt: "Off-screen voice.", presence: "voice_only", voice_ref_wav: "voices/disp.wav" },
      ],
      locations: [{ id: "LOC", location_prompt: "Office." }],
      props: [],
      scenes: [
        {
          scene_id: "scene_01",
          slug: "INT. OFFICE - NIGHT",
          location_id: "LOC",
          shots: [
            {
              shot_id: "shot_001",
              beat: "b1",
              shot_type: "MCU",
              camera_movement: "static",
              target_duration_seconds: 5.0,
              handle_pre_seconds: 0.25,
              visual_details: "Alice speaks.",
              dialogue: { speaker_id: "ALICE", text: "Hello there.", emotion: "calm" },
              audio: { dialogue_timing: { start_offset_s: 0.8, estimated_duration_s: 2.0 } },
            },
            {
              shot_id: "shot_002",
              beat: "b1",
              shot_type: "MCU",
              camera_movement: "static",
              target_duration_seconds: 5.0,
              handle_pre_seconds: 0.25,
              visual_details: "Alice replies.",
              dialogue: { speaker_id: "ALICE", text: "Still waiting.", emotion: "calm" },
              audio: { dialogue_timing: { start_offset_s: 0.8, estimated_duration_s: 2.0 } },
            },
            {
              shot_id: "shot_003",
              beat: "b1",
              shot_type: "MCU",
              camera_movement: "static",
              target_duration_seconds: 4.0,
              handle_pre_seconds: 0.25,
              visual_details: "Alice listens to radio.",
              dialogue: { speaker_id: "DISPATCH", text: "Copy that.", emotion: "calm", off_screen: true },
              audio: { dialogue_timing: { start_offset_s: 0.25, estimated_duration_s: 1.5 } },
            },
          ],
        },
      ],
    };

    const rawVideo = path.join(dirPath, "raw.mp4");
    await fs.writeFile(rawVideo, Buffer.from("fake-mp4"));
    await fs.writeFile(path.join(shot1Dir, "styled_base.png"), Buffer.from("img"));
    await fs.writeFile(path.join(shot1Dir, "metadata.json"), JSON.stringify({ characters_in_frame: [{ character_id: "ALICE", screen_side: "center", posture: "standing" }] }));
    await fs.writeFile(path.join(shot2Dir, "speech.mp3"), Buffer.from("vc-mp3"));
    await fs.writeFile(path.join(shot2Dir, "metadata.json"), JSON.stringify({ characters_in_frame: [{ character_id: "ALICE", screen_side: "center", posture: "standing" }] }));
    await fs.writeFile(path.join(shot3Dir, "speech.mp3"), Buffer.from("vo-vc-mp3"));
    await fs.writeFile(path.join(shot3Dir, "metadata.json"), JSON.stringify({ characters_in_frame: [{ character_id: "ALICE", screen_side: "center", posture: "standing" }] }));

    const manifest = {
      movie_id: movieId,
      shots: [
        { shot_id: "shot_001", marker_name: "shot_001", marker_frame: 1, styled_path: "shots/shot_001/styled_base.png", metadata_path: "shots/shot_001/metadata.json", video_path: "raw.mp4" },
        { shot_id: "shot_002", marker_name: "shot_002", marker_frame: 10, metadata_path: "shots/shot_002/metadata.json", video_path: "raw.mp4", voice_audio_path: "shots/shot_002/speech.mp3" },
        { shot_id: "shot_003", marker_name: "shot_003", marker_frame: 20, metadata_path: "shots/shot_003/metadata.json", video_path: "raw.mp4", voice_audio_path: "shots/shot_003/speech.mp3" },
      ],
    };
    await fs.writeFile(path.join(dirPath, "director_sequence.json"), JSON.stringify(seq, null, 2));
    await fs.writeFile(path.join(dirPath, "render_manifest.json"), JSON.stringify(manifest, null, 2));

    const mockAudio = {
      convertVoice: vi.fn().mockResolvedValue(path.join(shot1Dir, "converted.mp3")),
      generateTTS: vi.fn(),
      generateSpeech: vi.fn(),
      close: vi.fn(),
    };
    await fs.writeFile(path.join(shot1Dir, "converted.mp3"), Buffer.from("vc-1"));
    const mockVideo = { generateVideo: vi.fn().mockResolvedValue(rawVideo), close: vi.fn() };
    const orchestrator = new DirectorOrchestrator(
      { apiKey: "k", generateText: vi.fn(), generateObject: vi.fn() } as any,
      undefined,
      mockAudio as any,
      mockVideo as any,
      {
        outputDir: tmpRoot,
        movieId,
        videoModel: "ltx-2.5" as any,
        qaEnabled: false,
        optimizePrompts: false,
        tagMode: "none",
      },
    );

    vi.spyOn(orchestrator as any, "hasAudioStream").mockResolvedValue(true);
    const boundsSpy = vi
      .spyOn((orchestrator as any).shotAssembler, "detectSpeechBounds")
      .mockResolvedValue({
        speechStartSec: 1.2,
        speechEndSec: 3.4,
        totalDurationSec: 5.0,
      });
    vi.spyOn((orchestrator as any).shotAssembler, "detectWhisperWordTimestamps").mockResolvedValue(null);
    const assembleShotSpy = vi
      .spyOn((orchestrator as any).shotAssembler, "assembleShot")
      .mockImplementation(async (_v: any, opts: any) => {
        await fs.writeFile(opts.outputPath, Buffer.from("final"));
        return opts.outputPath;
      });

    // 1. generateMotionDetailed writes audio_meta.json with VC offset=0 and trim window
    await orchestrator.generateMotionDetailed(seq as any, manifest as any, {
      shotId: "shot_001",
      assembleMovie: false,
    });
    const meta1 = JSON.parse(await fs.readFile(path.join(shot1Dir, "audio_meta.json"), "utf-8"));
    expect(meta1.usedVoiceConversion).toBe(true);
    expect(meta1.dialogueOffset).toBe(0);
    expect(meta1.trimStartSec).toBeCloseTo(0.95, 2);
    expect(meta1.trimEndSec).toBeCloseTo(3.75, 2);

    // 2. assembleOutputs without audio_meta.json on on-screen VC shot_002 infers VC offset=0 + trims + writes audio_meta.json
    assembleShotSpy.mockClear();
    boundsSpy.mockClear();
    await orchestrator.assembleOutputs(seq as any, manifest as any, {
      shotId: "shot_002",
      assembleMovie: false,
    });
    expect(boundsSpy).toHaveBeenCalledTimes(1);
    expect(assembleShotSpy.mock.calls[0][1]).toEqual(
      expect.objectContaining({
        dialogueOffsetSec: 0,
        trimStartSec: expect.closeTo(0.95, 2),
        trimEndSec: expect.closeTo(3.75, 2),
      }),
    );
    const meta2 = JSON.parse(await fs.readFile(path.join(shot2Dir, "audio_meta.json"), "utf-8"));
    expect(meta2.usedVoiceConversion).toBe(true);
    expect(meta2.dialogueOffset).toBe(0);

    // 3. autoTrim: false skips trimming while keeping dialogueOffsetSec: 0
    await fs.unlink(path.join(shot2Dir, "audio_meta.json"));
    assembleShotSpy.mockClear();
    boundsSpy.mockClear();
    await orchestrator.assembleOutputs(seq as any, manifest as any, {
      shotId: "shot_002",
      assembleMovie: false,
      autoTrim: false,
    });
    expect(boundsSpy).not.toHaveBeenCalled();
    expect(assembleShotSpy.mock.calls[0][1]).toEqual(
      expect.objectContaining({
        dialogueOffsetSec: 0,
        trimStartSec: undefined,
        trimEndSec: undefined,
      }),
    );

    // 4. Off-screen vocal-booth shot_003 (no speech_tts_raw.mp3) uses offset=0, radio filter, and does NOT trim
    assembleShotSpy.mockClear();
    boundsSpy.mockClear();
    await orchestrator.assembleOutputs(seq as any, manifest as any, {
      shotId: "shot_003",
      assembleMovie: false,
    });
    expect(boundsSpy).not.toHaveBeenCalled();
    expect(assembleShotSpy.mock.calls[0][1]).toEqual(
      expect.objectContaining({
        dialogueOffsetSec: 0,
        voiceFilter: "radio",
        trimStartSec: undefined,
        trimEndSec: undefined,
      }),
    );

    await fs.rm(tmpRoot, { recursive: true, force: true });
  });
});
