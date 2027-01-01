import { describe, it, expect, vi, beforeEach } from "vitest";
import { ComfyVideoProvider, getLTX25Dimensions, sanitizeZeroHumanPromptForDistilledCFG1, rewriteNegatedLensGazeForCFG1, rewriteNegatedSpeechForCFG1, LTX25_FULL_REBOOT_INTERVAL, RELAYVSR_FULL_REBOOT_INTERVAL } from "../src/pipeline/providers/comfy-video-provider";
import { sanitizeZeroCharacterPropActionText } from "../src/pipeline/director-orchestrator";
import { ComfyClient } from "../src/utils/comfy-client";
import { recordComfyWorkflow, resetComfyWorkflowTracker } from "../src/utils/comfy-workflow-tracker";
import * as videoUpscaleUtils from "../src/utils/video-upscale-utils";
import fs from "node:fs/promises";
import path from "node:path";

vi.mock("../src/utils/comfy-client");
vi.mock("node:fs/promises");
vi.mock("../src/utils/video-upscale-utils", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../src/utils/video-upscale-utils")>();
  return {
    ...actual,
    probeVideoMetadata: vi.fn(),
    splitVideoIntoChunks: vi.fn(),
    stitchUpscaledChunks: vi.fn(),
  };
});

describe("ComfyVideoProvider", () => {
  let provider: ComfyVideoProvider;
  let mockClient: any;

  beforeEach(() => {
    vi.clearAllMocks();
    resetComfyWorkflowTracker();
    mockClient = {
      uploadFile: vi.fn().mockResolvedValue(undefined),
      setNodeParameter: vi.fn(),
      queuePrompt: vi.fn().mockResolvedValue("test-prompt-id"),
      waitForCompletion: vi.fn().mockResolvedValue(true),
      getHistory: vi.fn().mockResolvedValue({
        outputs: {
          "1234": {
            videos: [{ filename: "test-video.mp4" }]
          }
        }
      }),
      getFile: vi.fn().mockResolvedValue(Buffer.from("fake-video-data")),
      reboot: vi.fn().mockResolvedValue(undefined),
      freeCache: vi.fn().mockResolvedValue(undefined),
      close: vi.fn().mockResolvedValue(undefined),
    };
    (ComfyClient as any).mockImplementation(function() {
      return mockClient;
    });

    // Mock workflow file read
    (fs.readFile as any).mockResolvedValue(JSON.stringify({
      "2004": { inputs: {} },
      "2483": { inputs: {} },
      "2612": { inputs: {} },
      "4979": { inputs: {} }
    }));
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    provider = new ComfyVideoProvider({
      url: "http://localhost:8188",
      output_path: "/tmp/comfy-video-output"
    });
  });

  it("should generate a video and return the local path", async () => {
    const image = Buffer.from("fake-image");
    const prompt = "Character walking slowly";
    
    const resultPath = await provider.generateVideo(image, prompt, { frames: 48 });

    expect(mockClient.reboot).toHaveBeenCalled();
    expect(resultPath).toContain("test-video.mp4");
    expect(mockClient.uploadFile).toHaveBeenCalledWith(image, expect.stringContaining("shot_base_"));
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "2004", "image", expect.anything());
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "2483", "text", prompt);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "4979", "value", 48);
    expect(mockClient.queuePrompt).toHaveBeenCalled();
    expect(mockClient.waitForCompletion).toHaveBeenCalledWith("test-prompt-id", 900000);
    expect(mockClient.getFile).toHaveBeenCalledWith("test-video.mp4");
    expect(fs.writeFile).toHaveBeenCalledWith(expect.stringContaining("test-video.mp4"), expect.anything());
  });

  it("should use default negative prompt if not provided", async () => {
    const image = Buffer.from("fake-image");
    const prompt = "Character walking slowly";
    
    await provider.generateVideo(image, prompt);

    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(
      expect.anything(), 
      "2612", 
      "text", 
      expect.stringContaining("music, background score")
    );
  });

  describe("MiniMax-H3 Model", () => {
    let minimaxProvider: ComfyVideoProvider;

    beforeEach(() => {
      (fs.readFile as any).mockResolvedValue(JSON.stringify({
        "114": { inputs: {} },
        "121": { inputs: {} },
        "105:111": { inputs: {} },
        "105:104": { inputs: { first_frame: ["114", 0], last_frame: ["121", 0] } }
      }));

      minimaxProvider = new ComfyVideoProvider({
        url: "http://localhost:8188",
        output_path: "/tmp/comfy-minimax-output",
        videoModel: "minimax-h3"
      });
    });

    it("should generate a MiniMax-H3 video with first frame, duration in seconds, and prompt", async () => {
      const image = Buffer.from("first-frame-image");
      const prompt = "Cinematic drone shot over cityscape";

      const resultPath = await minimaxProvider.generateVideo(image, prompt, { durationSeconds: 6 });

      expect(mockClient.reboot).toHaveBeenCalled();
      expect(resultPath).toContain("test-video.mp4");
      expect(mockClient.uploadFile).toHaveBeenCalledWith(image, expect.stringContaining("shot_base_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "114", "image", expect.stringContaining("shot_base_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "105:111", "value", 6);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "105:104", "prompt", prompt);
      expect(mockClient.queuePrompt).toHaveBeenCalled();
      expect(mockClient.getFile).toHaveBeenCalledWith("test-video.mp4");
    });

    it("should upload last frame and set node 121 when lastFrame option is provided", async () => {
      const firstFrame = Buffer.from("first-frame");
      const lastFrame = Buffer.from("last-frame");
      const prompt = "Transition between shots";

      await minimaxProvider.generateVideo(firstFrame, prompt, { lastFrame });

      expect(mockClient.uploadFile).toHaveBeenCalledTimes(2);
      expect(mockClient.uploadFile).toHaveBeenCalledWith(firstFrame, expect.stringContaining("shot_base_"));
      expect(mockClient.uploadFile).toHaveBeenCalledWith(lastFrame, expect.stringContaining("shot_end_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "121", "image", expect.stringContaining("shot_end_"));
    });

    it("should delete last_frame input from node 105:104 when lastFrame option is not provided", async () => {
      const firstFrame = Buffer.from("first-frame");
      const prompt = "No last frame provided";

      await minimaxProvider.generateVideo(firstFrame, prompt);

      const workflowArg = mockClient.queuePrompt.mock.calls[0][0];
      expect(workflowArg["105:104"].inputs.last_frame).toBeUndefined();
    });
  });

  describe("LTX-2.5 Model", () => {
    let ltx25Provider: ComfyVideoProvider;

    beforeEach(() => {
      (fs.readFile as any).mockResolvedValue(JSON.stringify({
        "31": { inputs: {} },
        "39": { inputs: {} },
        "251:252": { inputs: { value: "" } },
        "251:198": { inputs: { value: 5 } },
        "251:215": { inputs: { value: 1280 } },
        "251:216": { inputs: { value: 720 } },
        "251:204": { inputs: {} },
        "251:206": { inputs: {} },
        "251:210": { inputs: { video_latent: ["251:204", 2] } },
        "251:200": { inputs: { positive: ["251:204", 0], negative: ["251:204", 1] } },
        "251:235": { inputs: { positive: ["251:204", 0], negative: ["251:204", 1] } },
        "251:250": { inputs: { value: true } },
        "251:219": { inputs: { tile_size: 768, temporal_size: 4096 } }
      }));

      ltx25Provider = new ComfyVideoProvider({
        url: "http://localhost:8188",
        output_path: "/tmp/comfy-ltx25-output",
        videoModel: "ltx-2.5"
      });
    });

    it("should generate an LTX 2.5 video with first frame, default 720p resolution, duration, and prompt", async () => {
      const image = Buffer.from("first-frame-image");
      const prompt = "Cinematic shot of hero standing in the rain";

      const resultPath = await ltx25Provider.generateVideo(image, prompt, { durationSeconds: 8 });

      expect(mockClient.reboot).toHaveBeenCalled();
      expect(resultPath).toContain("test-video.mp4");
      expect(mockClient.uploadFile).toHaveBeenCalledWith(image, expect.stringContaining("shot_base_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "31", "image", expect.stringContaining("shot_base_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:252", "value", prompt);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:198", "value", 8);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:215", "value", 1280);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:216", "value", 720);
      expect(mockClient.queuePrompt).toHaveBeenCalled();
      expect(mockClient.getFile).toHaveBeenCalledWith("test-video.mp4");

      // Verify node 251:204 bypass when lastFrame is omitted
      const workflowArg = mockClient.queuePrompt.mock.calls[0][0];
      expect(workflowArg["251:210"].inputs.video_latent).toEqual(["251:206", 2]);
      expect(workflowArg["251:200"].inputs.positive).toEqual(["251:206", 0]);
      expect(workflowArg["251:235"].inputs.positive).toEqual(["251:206", 0]);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:250", "value", false);
      expect(workflowArg["251:219"].inputs.temporal_size).toBe(64);
      expect(workflowArg["251:219"].inputs.tile_size).toBe(512);
    });

    it("should upload last frame and set node 39 when lastFrame option is provided", async () => {
      const firstFrame = Buffer.from("first-frame");
      const lastFrame = Buffer.from("last-frame");
      const prompt = "Robotic hand transforming";

      await ltx25Provider.generateVideo(firstFrame, prompt, { lastFrame, resolution: "1080p", durationSeconds: 6 });

      expect(mockClient.uploadFile).toHaveBeenCalledTimes(2);
      expect(mockClient.uploadFile).toHaveBeenCalledWith(firstFrame, expect.stringContaining("shot_base_"));
      expect(mockClient.uploadFile).toHaveBeenCalledWith(lastFrame, expect.stringContaining("shot_end_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "39", "image", expect.stringContaining("shot_end_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:215", "value", 1920);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:216", "value", 1080);
    });

    it("should load image_to_video_ltx2_5_3frames.json, upload middle frame to node 259, and set midpoint frame_idx on node 251:262 when middleFrame and lastFrame are provided", async () => {
      (fs.readFile as any).mockResolvedValue(JSON.stringify({
        "31": { inputs: {} },
        "259": { inputs: {} },
        "39": { inputs: {} },
        "251:252": { inputs: { value: "" } },
        "251:198": { inputs: { value: 5 } },
        "251:205": { inputs: { value: 24 } },
        "251:215": { inputs: { value: 1280 } },
        "251:216": { inputs: { value: 720 } },
        "251:204": { inputs: {} },
        "251:206": { inputs: {} },
        "251:262": { inputs: { frame_idx: 56 } },
        "251:250": { inputs: { value: false } },
        "251:219": { inputs: { tile_size: 512, temporal_size: 64 } }
      }));

      const firstFrame = Buffer.from("first-frame");
      const middleFrame = Buffer.from("middle-frame");
      const lastFrame = Buffer.from("last-frame");
      const prompt = "Use the provided start image as the first frame, the middle image as the midpoint keyframe, and the provided end image as the final frame anchor.";

      await ltx25Provider.generateVideo(firstFrame, prompt, {
        middleFrame,
        lastFrame,
        durationSeconds: 5,
      });

      expect(fs.readFile).toHaveBeenCalledWith(
        expect.stringContaining("image_to_video_ltx2_5_3frames.json"),
        "utf-8"
      );
      expect(mockClient.uploadFile).toHaveBeenCalledTimes(3);
      expect(mockClient.uploadFile).toHaveBeenCalledWith(firstFrame, expect.stringContaining("shot_base_"));
      expect(mockClient.uploadFile).toHaveBeenCalledWith(middleFrame, expect.stringContaining("shot_mid_"));
      expect(mockClient.uploadFile).toHaveBeenCalledWith(lastFrame, expect.stringContaining("shot_end_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "31", "image", expect.stringContaining("shot_base_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "259", "image", expect.stringContaining("shot_mid_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "39", "image", expect.stringContaining("shot_end_"));
      // 5s * 24fps = 120, 120 / 2 = 60, nearest multiple of 8 is Math.round(60 / 8) * 8 = 56
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:262", "frame_idx", 56);
    });

    it("should anchor start, midpoint, and end frames to firstFrameFilename when lockToStartFrame is true on silent static shots", async () => {
      (fs.readFile as any).mockResolvedValue(JSON.stringify({
        "31": { inputs: {} },
        "259": { inputs: {} },
        "39": { inputs: {} },
        "251:252": { inputs: { value: "" } },
        "251:198": { inputs: { value: 4 } },
        "251:205": { inputs: { value: 24 } },
        "251:215": { inputs: { value: 1280 } },
        "251:216": { inputs: { value: 720 } },
        "251:204": { inputs: { strength: 0.7 } },
        "251:206": { inputs: { strength: 0.7 } },
        "251:262": { inputs: { frame_idx: 48, strength: 0.45 } },
        "251:250": { inputs: { value: false } },
        "251:219": { inputs: { tile_size: 512, temporal_size: 64 } }
      }));

      const firstFrame = Buffer.from("static-start-frame");
      const prompt = "SCENE CONTEXT\nMILLER stands stationary at the sideboard.";

      await ltx25Provider.generateVideo(firstFrame, prompt, {
        lockToStartFrame: true,
        hasDialogue: false,
        durationSeconds: 3.5,
      });

      expect(fs.readFile).toHaveBeenCalledWith(
        expect.stringContaining("image_to_video_ltx2_5_3frames.json"),
        "utf-8"
      );
      expect(mockClient.uploadFile).toHaveBeenCalledTimes(1);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "31", "image", expect.stringContaining("shot_base_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "259", "image", expect.stringContaining("shot_base_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "39", "image", expect.stringContaining("shot_base_"));
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:206", "strength", 0.85);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:262", "strength", 0.75);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:204", "strength", 0.85);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(
        expect.anything(),
        "251:252",
        "value",
        expect.stringContaining("Use the provided start image as the first frame, the middle image as the midpoint keyframe, and the provided end image as the final frame anchor.")
      );
    });

    it("should sanitize limb/human tokens from positive prompt, inject anti-human negative prompt, and chain 24-frame 0.95-strength LTXVAddGuide locks on 0-human static shots", async () => {
      (fs.readFile as any).mockResolvedValue(JSON.stringify({
        "31": { inputs: {} },
        "259": { inputs: {} },
        "39": { inputs: {} },
        "251:252": { inputs: { value: "" } },
        "251:217": { inputs: { text: "blurry, low quality" } },
        "251:198": { inputs: { value: 4 } },
        "251:205": { inputs: { value: 24 } },
        "251:215": { inputs: { value: 1280 } },
        "251:216": { inputs: { value: 720 } },
        "251:204": {
          class_type: "LTXVAddGuide",
          inputs: {
            positive: ["251:262", 0],
            negative: ["251:262", 1],
            vae: ["251:244", 2],
            latent: ["251:262", 2],
            image: ["251:239", 0],
            frame_idx: -1,
            strength: 0.7
          }
        },
        "251:206": {
          class_type: "LTXVAddGuide",
          inputs: {
            positive: ["251:212", 0],
            negative: ["251:212", 1],
            vae: ["251:244", 2],
            latent: ["251:218", 0],
            image: ["251:248", 0],
            frame_idx: 0,
            strength: 0.7
          }
        },
        "251:262": {
          class_type: "LTXVAddGuide",
          inputs: {
            positive: ["251:206", 0],
            negative: ["251:206", 1],
            vae: ["251:244", 2],
            latent: ["251:206", 2],
            image: ["251:260", 0],
            frame_idx: 48,
            strength: 0.45
          }
        },
        "251:250": { inputs: { value: false } },
        "251:219": { inputs: { tile_size: 512, temporal_size: 64 } }
      }));

      const firstFrame = Buffer.from("static-prop-frame");
      const prompt = [
        "[CHARACTER INVENTORY: 0 HUMANS IN FRAME]",
        "CRITICAL SCENE CONSTRAINT: This shot contains 0 human bodies, 0 hands, and 0 fingers. No human bodies, arms, hands, fingers, or sleeves are present in Frame 1 or enter the frame.",
        "Pure inanimate prop shot: no hands, fingers, or shadows touch or cross the equipment.",
        "Do not generate, introduce, or animate any human hands, fingers, sleeves, arms, or extraneous people."
      ].join("\n");

      await ltx25Provider.generateVideo(firstFrame, prompt, {
        lockToStartFrame: true,
        hasDialogue: false,
        durationSeconds: 4,
      });

      // Verify positive prompt had limb/human trigger words stripped
      const posCall = mockClient.setNodeParameter.mock.calls.find(
        (call: any[]) => call[1] === "251:252" && call[2] === "value"
      );
      expect(posCall).toBeDefined();
      const sanitizedPosPrompt = posCall[3] as string;
      expect(sanitizedPosPrompt).not.toMatch(/\b(hands?|fingers?|sleeves?|arms?|bodies|people|person|human)\b/i);
      expect(sanitizedPosPrompt).toContain("[INANIMATE STILL-LIFE INVENTORY]");

      // Verify negative prompt has anti-human/limb tokens prepended
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(
        expect.anything(),
        "251:217",
        "text",
        expect.stringContaining("person, people, human, man, woman, character, figure, silhouette, hand, hands, fingers")
      );

      // Verify 0.95 guide strength and intermediate 24-frame locks (for 4s = 96 frames: mid=48, beforeMid=24, afterMid=72)
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:206", "strength", 0.95);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:262", "strength", 0.95);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:204", "strength", 0.95);

      const workflowArg = mockClient.queuePrompt.mock.calls[0][0];
      expect(workflowArg["251:262_lock_24"]).toBeDefined();
      expect(workflowArg["251:262_lock_24"].inputs.frame_idx).toBe(24);
      expect(workflowArg["251:262_lock_24"].inputs.strength).toBe(0.95);
      expect(workflowArg["251:262_lock_72"]).toBeDefined();
      expect(workflowArg["251:262_lock_72"].inputs.frame_idx).toBe(72);
      expect(workflowArg["251:262_lock_72"].inputs.strength).toBe(0.95);
      expect(workflowArg["251:204"].inputs.latent).toEqual(["251:262_lock_72", 2]);
    });

    it("should strip seated character hand/pencil-business clauses and background fluctuating waveform triggers on 0-human notepad/pencil shots (shot_011)", () => {
      const rawVd =
        "Close-up on the console surface where Dana remains seated: her right hand holds the knurled metal grip of the pencil halted firmly on a handwritten frequency timestamp on the yellow notepad, right between the half-full white ceramic coffee cup and the cast-iron mute pedal";
      const rawDi =
        "This shot exists because the sudden stop of Dana's pencil business punctuates Vance's fatal lie about the diesel generator while planting the coffee mug and mute pedal in the same frame.";

      const cleanedVd = sanitizeZeroCharacterPropActionText(rawVd, ["DANA", "VANCE"]);
      const cleanedDi = sanitizeZeroCharacterPropActionText(rawDi, ["DANA", "VANCE"]);

      expect(cleanedVd).toBe(
        "Close-up on the console surface: the knurled metal grip of the pencil rests stationary on a handwritten frequency timestamp on the yellow notepad, right between the half-full white ceramic coffee cup and the cast-iron mute pedal"
      );
      expect(cleanedVd).not.toMatch(/\b(seated|hand|holds|Dana)\b/i);
      expect(cleanedDi).not.toContain("'s");
      expect(cleanedDi).toContain("the stationary pencil on the notepad");

      const cachedPrompt = [
        "[CHARACTER INVENTORY: 0 HUMANS IN FRAME]",
        "The mechanical pencil remains completely stationary, resting undisturbed across the handwritten timestamp notations on the yellow notepad.",
        "The green phosphor CRT screen and audio level meters on the spectrum analyzer display subtle, active fluctuating green electronic signal waveforms in real time.",
      ].join("\n");
      const sanitized = sanitizeZeroHumanPromptForDistilledCFG1(cachedPrompt);
      expect(sanitized).not.toContain("fluctuating");
      expect(sanitized).toContain("display a steady, unmoving green phosphor readout");
    });

    it("should use 3-frame workflow with a soft midpoint guide (0.45) and NO 24-frame lock chain on 10s wide on-screen dialogue shots (shot_029)", async () => {
      (fs.readFile as any).mockResolvedValue(JSON.stringify({
        "31": { inputs: {} },
        "259": { inputs: {} },
        "39": { inputs: {} },
        "251:252": { inputs: { value: "" } },
        "251:217": { inputs: { text: "blurry, low quality" } },
        "251:198": { inputs: { value: 4 } },
        "251:205": { inputs: { value: 24 } },
        "251:215": { inputs: { value: 1280 } },
        "251:216": { inputs: { value: 720 } },
        "251:204": {
          class_type: "LTXVAddGuide",
          inputs: {
            positive: ["251:262", 0],
            negative: ["251:262", 1],
            vae: ["251:244", 2],
            latent: ["251:262", 2],
            image: ["251:239", 0],
            frame_idx: -1,
            strength: 0.7
          }
        },
        "251:206": {
          class_type: "LTXVAddGuide",
          inputs: {
            positive: ["251:212", 0],
            negative: ["251:212", 1],
            vae: ["251:244", 2],
            latent: ["251:218", 0],
            image: ["251:248", 0],
            frame_idx: 0,
            strength: 0.7
          }
        },
        "251:262": {
          class_type: "LTXVAddGuide",
          inputs: {
            positive: ["251:206", 0],
            negative: ["251:206", 1],
            vae: ["251:244", 2],
            latent: ["251:206", 2],
            image: ["251:260", 0],
            frame_idx: 48,
            strength: 0.45
          }
        },
        "251:250": { inputs: { value: false } },
        "251:219": { inputs: { tile_size: 512, temporal_size: 64 } }
      }));

      const firstFrame = Buffer.from("wide-shot-029-frame");
      const prompt = [
        "OPTICS",
        "107° diagonal field of view, WS framing.",
        "CHARACTER ACTING & EYE LIFE",
        "— DANA: ACTIVE ON-SCREEN SPEAKER (maintain Frame 1 body scale without close-up zoom or overlay). Jaw, lips, and tongue articulate speech with natural phoneme-by-phoneme cadence, activating cheek, chin, and throat muscles.",
        "POSITIVE CONSTRAINTS",
        "Single unified camera scale locked to Frame 1 — no split-screen composite, no close-up face overlay, and no cross-dissolve."
      ].join("\n");

      await ltx25Provider.generateVideo(firstFrame, prompt, {
        lockToStartFrame: true,
        hasDialogue: true,
        durationSeconds: 10,
      });

      const posCall = mockClient.setNodeParameter.mock.calls.find(
        (call: any[]) => call[1] === "251:252" && call[2] === "value"
      );
      expect(posCall).toBeDefined();
      const sanitizedPosPrompt = posCall[3] as string;
      expect(sanitizedPosPrompt).not.toMatch(/close-up face overlay|cross-dissolve|close-up zoom or overlay|tongue/i);
      expect(sanitizedPosPrompt).toContain("with consistent full-room subject proportions throughout.");
      expect(sanitizedPosPrompt).toContain("Full-body figure speaks naturally from her standing position in the room");

      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:206", "strength", 0.8);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:262", "frame_idx", 120);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:262", "strength", 0.45);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:204", "strength", 0.8);

      const workflowArg = mockClient.queuePrompt.mock.calls[0][0];
      expect(workflowArg["251:262_lock_24"]).toBeUndefined();
      expect(workflowArg["251:262_lock_96"]).toBeUndefined();
    });

    it("should rewrite negated camera-lens phrases for CFG=1 safety and inject anti-fourth-wall negative tokens on off-axis eyeline shots", async () => {
      (fs.readFile as any).mockResolvedValue(JSON.stringify({
        "31": { inputs: {} },
        "39": { inputs: {} },
        "251:252": { inputs: { value: "" } },
        "251:217": { inputs: { text: "blurry, low quality" } },
        "251:198": { inputs: { value: 10 } },
        "251:215": { inputs: { value: 1280 } },
        "251:216": { inputs: { value: 720 } },
        "251:204": { inputs: {} },
        "251:206": { inputs: {} },
        "251:250": { inputs: { value: false } },
        "251:219": { inputs: { tile_size: 512, temporal_size: 64 } }
      }));

      const rawPrompt = [
        "FIRST FRAME AND SPATIAL BLOCKING",
        "— DANIEL: on screen left, sitting, three-quarter front-right (tight conversational off-axis eyeline ~20°–30° past the right side of the camera lens looking off-camera right at ELENA — NEVER looking into the camera lens).",
        "CHARACTER ACTING & EYE LIFE",
        "— DANIEL: Eyeline remains strictly locked 3/4 right toward standing ELENA; never looks into the camera lens."
      ].join("\n");

      expect(rewriteNegatedLensGazeForCFG1(rawPrompt)).not.toMatch(/\b(?:NEVER|never)\s+(?:looking|looks?)\s+into\s+the\s+camera\s+lens\b/i);

      const viewerTrailPrompt =
        "— HASSAN: NEVER turn eyes or head to look into the camera lens or face the viewer. Also NOT facing the viewer.";
      const viewerRewritten = rewriteNegatedLensGazeForCFG1(viewerTrailPrompt);
      expect(viewerRewritten).not.toMatch(/face\s+the\s+viewer|facing\s+the\s+viewer|camera\s+lens/i);
      expect(viewerRewritten).toContain("gaze held steadily off-axis toward the off-camera conversation partner");

      await ltx25Provider.generateVideo(Buffer.from("mcu-daniel"), rawPrompt, {
        lockToStartFrame: true,
        hasDialogue: true,
        durationSeconds: 10,
      });

      const posCall = mockClient.setNodeParameter.mock.calls.find(
        (call: any[]) => call[1] === "251:252" && call[2] === "value"
      );
      expect(posCall?.[3]).not.toMatch(/\binto\s+the\s+camera\s+lens\b/i);
      expect(posCall?.[3]).toContain("gaze held steadily off-axis toward the off-camera conversation partner");

      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(
        expect.anything(),
        "251:217",
        "text",
        expect.stringContaining("looking at camera, staring into camera lens, eye contact with viewer")
      );
    });

    it("should apply 0.9/0.85 lock guides and anti-face/anti-extra-hand negative tokens on [MACRO PROP & LIMB INSERT] shots", async () => {
      (fs.readFile as any).mockImplementation(async () => JSON.stringify({
        "31": { inputs: {} },
        "259": { inputs: {} },
        "39": { inputs: {} },
        "251:252": { inputs: { value: "" } },
        "251:217": { inputs: { text: "blurry, low quality" } },
        "251:198": { inputs: { value: 3 } },
        "251:205": { inputs: { value: 24 } },
        "251:215": { inputs: { value: 1280 } },
        "251:216": { inputs: { value: 720 } },
        "251:204": {
          class_type: "LTXVAddGuide",
          inputs: { positive: ["251:262", 0], negative: ["251:262", 1], vae: ["251:244", 2], latent: ["251:262", 2], image: ["251:239", 0], frame_idx: -1, strength: 0.7 }
        },
        "251:206": {
          class_type: "LTXVAddGuide",
          inputs: { positive: ["251:212", 0], negative: ["251:212", 1], vae: ["251:244", 2], latent: ["251:218", 0], image: ["251:248", 0], frame_idx: 0, strength: 0.7 }
        },
        "251:262": {
          class_type: "LTXVAddGuide",
          inputs: { positive: ["251:206", 0], negative: ["251:206", 1], vae: ["251:244", 2], latent: ["251:206", 2], image: ["251:260", 0], frame_idx: 32, strength: 0.45 }
        },
        "251:250": { inputs: { value: false } },
        "251:219": { inputs: { tile_size: 512, temporal_size: 64 } }
      }));

      const limbPrompt = [
        "SCENE CONTEXT",
        "[MACRO PROP & LIMB INSERT — 0 FULL BODIES / FACES; LIMBS ONLY: ELENA]. Macro prop & hand/limb interaction in Bedroom.",
        "POSITIVE CONSTRAINTS",
        "[MACRO PROP & LIMB INSERT] — Tight macro framing showing ONLY ELENA's interacting limb(s) from Frame 1."
      ].join("\n");

      await ltx25Provider.generateVideo(Buffer.from("limb-insert-plate"), limbPrompt, {
        lockToStartFrame: true,
        hasDialogue: false,
        durationSeconds: 4,
      });

      const posCall = mockClient.setNodeParameter.mock.calls.find(
        (call: any[]) => call[1] === "251:252" && call[2] === "value"
      );
      expect(posCall?.[3]).toContain("[MACRO PROP & LIMB INSERT");
      expect(posCall?.[3]).not.toContain("[INANIMATE STILL-LIFE INVENTORY]");

      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:206", "strength", 0.9);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:262", "strength", 0.85);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "251:204", "strength", 0.9);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(
        expect.anything(),
        "251:217",
        "text",
        expect.stringContaining("extra hand, extra hands, second hand, third hand, duplicate hand")
      );
      const workflowArg = mockClient.queuePrompt.mock.calls[0][0];
      expect(workflowArg["251:262_lock_24"].inputs.strength).toBe(0.85);
    });

    it("should reuse loaded LTX 2.5 weights via freeCache() between consecutive shots, reboot every N shots / on audio switch / on retry", async () => {
      // Calls 1..5 on consecutive LTX 2.5 shots: call 1 reboots, calls 2..5 use freeCache(), call 6 reboots periodically
      expect(LTX25_FULL_REBOOT_INTERVAL).toBe(5);
      for (let i = 1; i <= 6; i++) {
        await ltx25Provider.generateVideo(Buffer.from(`frame-${i}`), `Shot ${i}`, { durationSeconds: 3 });
      }
      expect(mockClient.reboot).toHaveBeenCalledTimes(2); // call 1 + call 6
      expect(mockClient.freeCache).toHaveBeenCalledTimes(4); // calls 2..5

      // Switching to ComfyAudioProvider and back forces full reboot on the next LTX 2.5 shot
      recordComfyWorkflow("http://localhost:8188", "comfy-audio", true);
      await ltx25Provider.generateVideo(Buffer.from("after-audio"), "Shot 7 after audio", { durationSeconds: 3 });
      expect(mockClient.reboot).toHaveBeenCalledTimes(3);

      // Error retry (attempt 2) always performs full reboot even during a cached streak
      const origSetTimeout = globalThis.setTimeout;
      const timeoutSpy = vi.spyOn(globalThis, "setTimeout").mockImplementation(((fn: any, ms?: number, ...args: any[]) => {
        const clampedMs = typeof ms === "number" && ms >= 5000 ? 0 : ms;
        return origSetTimeout(fn, clampedMs, ...args);
      }) as any);
      try {
        mockClient.queuePrompt
          .mockRejectedValueOnce(new Error("CUDA out of memory"))
          .mockResolvedValueOnce("recovered-prompt-id");
        await ltx25Provider.generateVideo(Buffer.from("retry-frame"), "Shot 8 OOM", { durationSeconds: 3 });
      } finally {
        timeoutSpy.mockRestore();
      }

      expect(mockClient.freeCache).toHaveBeenCalledTimes(5); // attempt 1 of Shot 8
      expect(mockClient.reboot).toHaveBeenCalledTimes(4); // attempt 2 of Shot 8 forced full reboot
    });

    it("should resolve correct dimensions for supported resolutions in landscape and portrait", () => {
      // Landscape 16:9
      expect(getLTX25Dimensions("720p", false)).toEqual({ width: 1280, height: 720 });
      expect(getLTX25Dimensions("1080p", false)).toEqual({ width: 1920, height: 1080 });
      expect(getLTX25Dimensions("1440p", false)).toEqual({ width: 2560, height: 1440 });
      expect(getLTX25Dimensions("4k", false)).toEqual({ width: 3840, height: 2160 });

      // Portrait 9:16
      expect(getLTX25Dimensions("720p", true)).toEqual({ width: 720, height: 1280 });
      expect(getLTX25Dimensions("1080p", true)).toEqual({ width: 1080, height: 1920 });
      expect(getLTX25Dimensions("1440p", true)).toEqual({ width: 1440, height: 2560 });
      expect(getLTX25Dimensions("4k", true)).toEqual({ width: 2160, height: 3840 });
    });
  });

  describe("upscaleVideo", () => {
    beforeEach(() => {
      (fs.readFile as any).mockImplementation((filePath: string) => {
        if (filePath.includes("rtx_video_upscale.json")) {
          return Promise.resolve(JSON.stringify({
            "1": { inputs: { "resize_type.scale": 2 } },
            "6": { inputs: { file: "test.mp4" } },
            "7": { inputs: {} },
            "8": { inputs: {} },
            "9": { inputs: { filename_prefix: "rtx_upscaled_video_ComfyUI" } }
          }));
        }
        return Promise.resolve(Buffer.from("raw-video-file-content"));
      });
    });

    it("should upscale video using RTX Video Super Resolution workflow with video file path", async () => {
      const videoPath = "/tmp/input_video.mp4";
      const resultPath = await provider.upscaleVideo(videoPath, 2);

      expect(mockClient.reboot).toHaveBeenCalledTimes(1);
      expect(mockClient.uploadFile).toHaveBeenCalledWith(
        Buffer.from("raw-video-file-content"),
        expect.stringMatching(/^upscale_video_input_.*\.mp4$/)
      );
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "1", "resize_type.scale", 2);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(
        expect.anything(),
        "6",
        "file",
        expect.stringMatching(/^upscale_video_input_.*\.mp4$/)
      );
      expect(mockClient.queuePrompt).toHaveBeenCalled();
      expect(mockClient.waitForCompletion).toHaveBeenCalledWith("test-prompt-id", 1800000);
      expect(mockClient.getFile).toHaveBeenCalledWith("test-video.mp4");
      expect(fs.writeFile).toHaveBeenCalledWith(
        expect.stringContaining("test-video.mp4"),
        Buffer.from("fake-video-data")
      );
      expect(resultPath).toBe(path.join("/tmp/comfy-video-output", "test-video.mp4"));
    });

    it("should upscale video using Buffer input", async () => {
      const videoBuffer = Buffer.from("raw-buffer-video");
      const resultPath = await provider.upscaleVideo(videoBuffer, 2, { outputFilename: "custom_upscaled.mp4" });

      expect(mockClient.reboot).toHaveBeenCalledTimes(1);
      expect(mockClient.uploadFile).toHaveBeenCalledWith(
        videoBuffer,
        expect.stringMatching(/^upscale_video_input_.*\.mp4$/)
      );
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "1", "resize_type.scale", 2);
      expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), "6", "file", expect.stringMatching(/^upscale_video_input_/));
      expect(resultPath).toBe(path.join("/tmp/comfy-video-output", "custom_upscaled.mp4"));
    });

    it("should return original path when scale <= 1", async () => {
      const videoPath = "/tmp/input_video.mp4";
      const resultPath = await provider.upscaleVideo(videoPath, 1);

      expect(mockClient.reboot).not.toHaveBeenCalled();
      expect(mockClient.queuePrompt).not.toHaveBeenCalled();
      expect(resultPath).toBe(videoPath);
    });

    it("should retry and reboot on transient failure in upscaleVideo", async () => {
      mockClient.queuePrompt
        .mockRejectedValueOnce(new Error("CUDA Out of Memory"))
        .mockResolvedValueOnce("test-prompt-id");

      vi.useFakeTimers();

      const videoPath = "/tmp/input_video.mp4";
      const promise = provider.upscaleVideo(videoPath, 2);
      await vi.advanceTimersByTimeAsync(10000);
      const resultPath = await promise;

      expect(resultPath).toBe(path.join("/tmp/comfy-video-output", "test-video.mp4"));
      expect(mockClient.reboot).toHaveBeenCalledTimes(2);
      expect(mockClient.queuePrompt).toHaveBeenCalledTimes(2);

      vi.useRealTimers();
    });

    it("should throw error if output path is missing", async () => {
      const invalidProvider = new ComfyVideoProvider({ url: "http://localhost:8188" } as any);
      await expect(invalidProvider.upscaleVideo("/tmp/test.mp4", 2)).rejects.toThrow("COMFYUI_OUTPUT_PATH");
    });

    describe("RelayVSR x4 workflow", () => {
      beforeEach(() => {
        (fs.rm as any).mockResolvedValue(undefined);
        (fs.unlink as any).mockResolvedValue(undefined);
        (fs.readFile as any).mockImplementation((filePath: string) => {
          if (filePath.includes("relayvsr_video_upscale_x4.json")) {
            return Promise.resolve(JSON.stringify({
              "1": { inputs: { file: "input.mp4" } },
              "106": { inputs: { filename_prefix: "RelayVSR", video: ["108:105", 0] } },
              "108:6": { inputs: { seed: 42 } },
            }));
          }
          return Promise.resolve(Buffer.from("raw-video-file-content"));
        });
        mockClient.getHistory.mockResolvedValue({
          outputs: {
            "106": {
              videos: [{ filename: "RelayVSR_00001_.mp4", subfolder: "", type: "output" }],
            },
          },
        });
        (videoUpscaleUtils.probeVideoMetadata as any).mockResolvedValue({
          durationSec: 8.5,
          fps: 24,
          nbFrames: 204,
          hasAudio: true,
        });
      });

      it("should upscale <= 15s videos in a single RelayVSR pass, defaulting scale to 4 and reusing weights", async () => {
        const videoPath = "/tmp/short.mp4";
        const firstPath = await provider.upscaleVideo(videoPath, undefined, { upscaler: "relayvsr" });
        const secondPath = await provider.upscaleVideo(videoPath, undefined, { upscaler: "relayvsr", seed: 1234 });

        expect(firstPath).toBe(path.join("/tmp/comfy-video-output", "RelayVSR_00001_.mp4"));
        expect(secondPath).toBe(path.join("/tmp/comfy-video-output", "RelayVSR_00001_.mp4"));
        expect(mockClient.reboot).toHaveBeenCalledTimes(1);
        expect(mockClient.freeCache).toHaveBeenCalledTimes(1);
        expect(mockClient.setNodeParameter).toHaveBeenCalledWith(
          expect.anything(),
          "1",
          "file",
          expect.stringMatching(/^upscale_video_input_.*\.mp4$/)
        );
        expect(mockClient.setNodeParameter).not.toHaveBeenCalledWith(
          expect.anything(),
          "1",
          "resize_type.scale",
          expect.anything()
        );
        expect(mockClient.setNodeParameter).toHaveBeenCalledWith(
          expect.anything(),
          "108:6",
          "seed",
          1234
        );
        expect(mockClient.getFile).toHaveBeenCalledWith("RelayVSR_00001_.mp4");
        expect(videoUpscaleUtils.splitVideoIntoChunks).not.toHaveBeenCalled();
        expect(videoUpscaleUtils.stitchUpscaledChunks).not.toHaveBeenCalled();
      });

      it("should pass subfolder and type to getFile when ComfyUI returns nested output", async () => {
        mockClient.getHistory.mockResolvedValueOnce({
          outputs: {
            "106": {
              videos: [{ filename: "RelayVSR_00002_.mp4", subfolder: "video", type: "output" }],
            },
          },
        });
        const resultPath = await provider.upscaleVideo("/tmp/short.mp4", 4, { upscaler: "relayvsr" });
        expect(mockClient.getFile).toHaveBeenCalledWith("RelayVSR_00002_.mp4", "video", "output");
        expect(resultPath).toBe(path.join("/tmp/comfy-video-output", "RelayVSR_00002_.mp4"));
      });

      it("should split, sequentially upscale with resident weights, stitch with original audio, and clean up for > 15s videos", async () => {
        (videoUpscaleUtils.probeVideoMetadata as any).mockResolvedValueOnce({
          durationSec: 35,
          fps: 24,
          nbFrames: 840,
          hasAudio: true,
        });
        (videoUpscaleUtils.splitVideoIntoChunks as any).mockResolvedValueOnce([
          "/tmp/chunk_000.mp4",
          "/tmp/chunk_001.mp4",
          "/tmp/chunk_002.mp4",
        ]);
        (videoUpscaleUtils.stitchUpscaledChunks as any).mockResolvedValueOnce(
          path.join("/tmp/comfy-video-output", "stitched.mp4")
        );

        const resultPath = await provider.upscaleVideo("/tmp/long_35s.mp4", undefined, {
          upscaler: "relayvsr",
          outputFilename: "stitched.mp4",
        });

        expect(resultPath).toBe(path.join("/tmp/comfy-video-output", "stitched.mp4"));
        expect(videoUpscaleUtils.splitVideoIntoChunks).toHaveBeenCalledTimes(1);
        expect(mockClient.reboot).toHaveBeenCalledTimes(1);
        expect(mockClient.freeCache).toHaveBeenCalledTimes(2);
        expect(videoUpscaleUtils.stitchUpscaledChunks).toHaveBeenCalledWith(
          expect.arrayContaining([expect.stringContaining("upscaled_chunk_000.mp4")]),
          "/tmp/long_35s.mp4",
          true,
          path.join("/tmp/comfy-video-output", "stitched.mp4"),
          expect.stringContaining("relayvsr_chunks_")
        );
        expect(fs.rm).toHaveBeenCalledWith(
          expect.stringContaining("relayvsr_chunks_"),
          { recursive: true, force: true }
        );
        expect(RELAYVSR_FULL_REBOOT_INTERVAL).toBe(5);
      });

      it("should reject non-4x scale > 1 and pass through scale <= 1", async () => {
        await expect(
          provider.upscaleVideo("/tmp/short.mp4", 2, { upscaler: "relayvsr" })
        ).rejects.toThrow(/exact 4x/i);

        const passThrough = await provider.upscaleVideo("/tmp/short.mp4", 1, { upscaler: "relayvsr" });
        expect(passThrough).toBe("/tmp/short.mp4");
        expect(mockClient.queuePrompt).not.toHaveBeenCalled();
      });

      it("should reboot and reset workflow tag on retry/terminal failure", async () => {
        mockClient.queuePrompt
          .mockRejectedValueOnce(new Error("Transient OOM"))
          .mockResolvedValueOnce("test-prompt-id");

        vi.useFakeTimers();
        const promise = provider.upscaleVideo("/tmp/short.mp4", 4, { upscaler: "relayvsr" });
        await vi.advanceTimersByTimeAsync(10000);
        await promise;
        vi.useRealTimers();

        expect(mockClient.reboot).toHaveBeenCalledTimes(2);
        expect(mockClient.freeCache).not.toHaveBeenCalled();
      });
    });

    describe("rewriteNegatedSpeechForCFG1", () => {
      it("rewrites negated silent-listener speech clauses into positive stillness while leaving active speakers untouched", () => {
        const silentPrompt = [
          "SILENT LISTENER LOCK: HASSAN_CALLAHAN (on screen center, standing) listens silently with mouth, jaw, and lips completely closed and motionless throughout the entire 9.50s shot. No character in frame speaks or mouths any words.",
          "AUDIO",
          "No dialogue. There is no spoken audio in this shot. Ambient room tone only.",
          "— SPEECH ROLE for HASSAN_CALLAHAN (on screen center): SILENT LISTENER (0 SPOKEN WORDS). Mouth, lips, jaw, and throat MUST remain completely closed and motionless throughout the entire shot; NEVER animate HASSAN_CALLAHAN speaking or mouthing any words.",
          "zero speech, zero phantom mouthing, zero theatrical mugging",
        ].join("\n");
        const rewritten = rewriteNegatedSpeechForCFG1(silentPrompt);
        expect(rewritten).toContain("SILENT STILLNESS LOCK: HASSAN_CALLAHAN (on screen center, standing) holds calm, quiet composure");
        expect(rewritten).toContain("— FACIAL STILLNESS for HASSAN_CALLAHAN (on screen center): Calm, quiet composure");
        expect(rewritten).toContain("Quiet ambient room tone only.");
        expect(rewritten).not.toMatch(/\bspeaks?\b|\bspeaking\b|\bmouthing\b|\b0 SPOKEN WORDS\b|\bNo dialogue\b/i);

        const activePrompt = [
          "[AUDIO & ON-SCREEN SPEECH]",
          "The on-screen character WALTER_ZIMMER is the SOLE active speaker on-camera.",
          "No character in frame speaks or mouths any words.",
        ].join("\n");
        expect(rewriteNegatedSpeechForCFG1(activePrompt)).toBe(activePrompt);

        const ollamaParaphrasePrompt = [
          "[SILENT LISTENER — LIPS CLOSED]",
          "SILENT LISTENER LOCK: FARAH_SALAZAR holds completely closed, motionless lips.",
          "Silent listener with 0 spoken words.",
          "FARAH_SALAZAR (zero spoken words) gazes steadily toward the console.",
          "Speech conveyed through sustained eye contact.",
          "Communicates through micro-expressions and breath.",
        ].join("\n");
        const rewrittenOllama = rewriteNegatedSpeechForCFG1(ollamaParaphrasePrompt);
        expect(rewrittenOllama).toContain("[QUIET STILLNESS — LIPS GENTLY SEALED]");
        expect(rewrittenOllama).toContain("SILENT STILLNESS LOCK: FARAH_SALAZAR");
        expect(rewrittenOllama).toContain("Calm, quiet composure with gently sealed lips.");
        expect(rewrittenOllama).toContain("(quiet closed-lip stillness)");
        expect(rewrittenOllama).toContain("Emotion conveyed solely through sustained eye contact.");
        expect(rewrittenOllama).toContain("Conveys quiet presence through micro-expressions and breath.");
        expect(rewrittenOllama).not.toMatch(/\bSpeech\b|\bspoken words\b|\bSILENT LISTENER\b|\bCommunicates\b/i);
      });
    });
  });
});
