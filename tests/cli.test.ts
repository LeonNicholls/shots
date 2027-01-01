import { describe, it, expect, vi, beforeEach } from "vitest";
import { Command } from "commander";
import fs from "node:fs/promises";
import { Orchestrator } from "../src/pipeline/orchestrator";
import { DirectorOrchestrator } from "../src/pipeline/director-orchestrator";
import { GeminiLLMProvider } from "../src/pipeline/providers/gemini-llm-provider";
import { OllamaLLMProvider } from "../src/pipeline/providers/ollama-llm-provider";
import { ComfyImageProvider } from "../src/pipeline/providers/comfy-image-provider";
import { ComfyAudioProvider } from "../src/pipeline/providers/comfy-audio-provider";
import { ComfyVideoProvider } from "../src/pipeline/providers/comfy-video-provider";
import { FalVideoProvider } from "../src/pipeline/providers/fal-video-provider";

vi.mock("../src/pipeline/orchestrator");
vi.mock("../src/pipeline/director-orchestrator");
vi.mock("../src/pipeline/providers/gemini-llm-provider");
vi.mock("../src/pipeline/providers/ollama-llm-provider");
vi.mock("../src/pipeline/providers/comfy-image-provider");
vi.mock("../src/pipeline/providers/comfy-audio-provider");
vi.mock("../src/pipeline/providers/comfy-video-provider");
vi.mock("../src/pipeline/providers/fal-video-provider");
vi.mock("node:fs/promises");

describe("CLI generate command", () => {
  let mockOrchestrator: any;

  beforeEach(() => {
    vi.clearAllMocks();
    mockOrchestrator = {
      parseScript: vi.fn().mockResolvedValue({ movie_id: "test-id" }),
      dramaticDirection: vi
        .fn()
        .mockImplementation((seq) => Promise.resolve(seq)),
      editorialCoverage: vi
        .fn()
        .mockImplementation((seq) => Promise.resolve(seq)),
      preProduction: vi.fn().mockResolvedValue(undefined),
      generateAudio: vi.fn().mockResolvedValue(undefined),
      generateShots: vi.fn().mockResolvedValue(undefined),
      postProduction: vi.fn().mockResolvedValue(undefined),
    };
    (Orchestrator as any).mockImplementation(function () {
      return mockOrchestrator;
    });
    (GeminiLLMProvider as any).mockImplementation(function () {
      return {};
    });
    (ComfyImageProvider as any).mockImplementation(function () {
      return { close: vi.fn() };
    });
    (ComfyAudioProvider as any).mockImplementation(function () {
      return { close: vi.fn() };
    });
    (ComfyVideoProvider as any).mockImplementation(function () {
      return { close: vi.fn() };
    });
    (FalVideoProvider as any).mockImplementation(function () {
      return { close: vi.fn() };
    });
    (fs.readFile as any).mockResolvedValue("# Script");
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);
    (fs.stat as any).mockRejectedValue(new Error("ENOENT"));
    (fs.readdir as any).mockResolvedValue([]);
    process.env.GEMINI_API_KEY = "test-key";
  });

  it("should run the production pipeline with --images-only flag", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "generate",
      "--input",
      "test.md",
      "--images-only",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.generateShots).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ imagesOnly: true }),
    );

    process.argv = originalArgv;
  });

  it("should run the production pipeline with --locations-only flag and stop early", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "generate",
      "--input",
      "test.md",
      "--locations-only",
    ];

    // Clear modules to ensure CLI runs again
    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.preProduction).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({ locationsOnly: true }),
    );
    expect(mockOrchestrator.generateAudio).not.toHaveBeenCalled();
    expect(mockOrchestrator.generateShots).not.toHaveBeenCalled();
    expect(mockOrchestrator.postProduction).not.toHaveBeenCalled();

    process.argv = originalArgv;
  });

  it("should run the storyboard pipeline with --mode storyboard flag", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "generate",
      "--input",
      "test.md",
      "--mode",
      "storyboard",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.preProduction).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({ storyboard: true }),
    );
    expect(mockOrchestrator.generateShots).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ storyboard: true }),
    );
    expect(mockOrchestrator.postProduction).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ storyboard: true }),
    );

    process.argv = originalArgv;
  });

  it("should instantiate FalVideoProvider when --video-model is seedance-2.0", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "generate",
      "--input",
      "test.md",
      "--video-model",
      "seedance-2.0",
    ];
    process.env.FAL_KEY = "test-fal-key";

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(FalVideoProvider).toHaveBeenCalled();

    process.argv = originalArgv;
  });

  it("should match shot_1_1 correctly when regenerating with --shot shot_1_1", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "regenerate",
      "-i",
      "test.md",
      "--scene",
      "1",
      "--shot",
      "shot_1_1",
      "--movie-id",
      "test-movie",
    ];

    (fs.readFile as any).mockImplementation((filePath: string) => {
      if (filePath.includes("movie_sequence.json")) {
        return Promise.resolve(
          JSON.stringify({
            movie_id: "test-movie",
            metadata: { title: "Test" },
            scenes: [
              {
                scene_id: "scene_01",
                shots: [{ shot_id: "shot_1_1" }, { shot_id: "shot_2_1" }],
              },
            ],
          }),
        );
      }
      return Promise.resolve("# Script\nTitle: Test");
    });

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.generateShots).toHaveBeenCalled();
    process.argv = originalArgv;
  });

  it("should pass --phases style correctly to orchestrator", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "regenerate",
      "-i",
      "test.md",
      "--scene",
      "1",
      "--shot",
      "shot_1_1",
      "--phases",
      "style",
      "--movie-id",
      "test-movie",
    ];

    (fs.readFile as any).mockImplementation((filePath: string) => {
      if (filePath.includes("movie_sequence.json")) {
        return Promise.resolve(
          JSON.stringify({
            movie_id: "test-movie",
            metadata: { title: "Test" },
            scenes: [
              {
                scene_id: "scene_01",
                shots: [{ shot_id: "shot_1_1" }],
              },
            ],
          }),
        );
      }
      return Promise.resolve("# Script\nTitle: Test");
    });

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.generateShots).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ phases: "style" }),
    );
    process.argv = originalArgv;
  });

  it("should parse --image-model gemini-3.1-flash-lite-image and pass nano-banana-2-lite to orchestrator", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "generate",
      "--input",
      "test.md",
      "--image-model",
      "gemini-3.1-flash-lite-image",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.generateShots).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ imageModel: "nano-banana-2-lite" }),
    );

    process.argv = originalArgv;
  });

  it("should parse --image-model flux-2-dev and pass flux-2-dev to orchestrator", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "generate",
      "--input",
      "test.md",
      "--image-model",
      "flux-2-dev",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.generateShots).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ imageModel: "flux-2-dev" }),
    );

    process.argv = originalArgv;
  });

  it("should pass optimizePrompts: true by default to orchestrator", async () => {
    const originalArgv = process.argv;
    process.argv = ["node", "cli.ts", "generate", "--input", "test.md"];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(Orchestrator).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.anything(),
      expect.anything(),
      expect.anything(),
      undefined,
      expect.objectContaining({ optimizePrompts: true }),
    );

    process.argv = originalArgv;
  });

  it("should pass optimizePrompts: false when --no-optimize-prompts is passed", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "generate",
      "--input",
      "test.md",
      "--no-optimize-prompts",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(Orchestrator).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.anything(),
      expect.anything(),
      expect.anything(),
      undefined,
      expect.objectContaining({ optimizePrompts: false }),
    );

    process.argv = originalArgv;
  });

  it("should parse --upscale and pass to generateShots", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "generate",
      "--input",
      "test.md",
      "--upscale",
      "2",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.generateShots).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ upscale: 2 }),
    );

    process.argv = originalArgv;
  });

  it("should pass --video-upscale to generateShots", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "generate",
      "--input",
      "test.md",
      "--video-upscale",
      "2",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.generateShots).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ videoUpscale: 2 }),
    );

    process.argv = originalArgv;
  });

  it("should auto-resolve --video-upscaler relayvsr to 4x in generate", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "generate",
      "--input",
      "test.md",
      "--video-upscaler",
      "relayvsr",
    ];

    const mod = await import("../src/cli.ts?test=gen_relay_" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.generateShots).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ videoUpscale: 4, videoUpscaler: "relayvsr" }),
    );

    process.argv = originalArgv;
  });

  it("should pass --resolution 512 with nano-banana-2 to generateShots", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "generate",
      "--input",
      "test.md",
      "--image-model",
      "nano-banana-2",
      "--resolution",
      "512",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.generateShots).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({
        imageModel: "nano-banana-2",
        resolution: "512",
      }),
    );

    process.argv = originalArgv;
  });

  it("should default --image-model to nano-banana-3 in generate when omitted", async () => {
    const originalArgv = process.argv;
    process.argv = ["node", "cli.ts", "generate", "--input", "test.md"];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(mockOrchestrator.generateShots).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({
        imageModel: "nano-banana-3",
      }),
    );

    process.argv = originalArgv;
  });
});

describe("CLI director style command", () => {
  let mockDirectorOrchestrator: any;

  beforeEach(() => {
    vi.clearAllMocks();
    mockDirectorOrchestrator = {
      generateStyle: vi.fn().mockResolvedValue(undefined),
      generateMotion: vi.fn().mockResolvedValue("/tmp/final_movie.mp4"),
    };
    (DirectorOrchestrator as any).mockImplementation(function () {
      return mockDirectorOrchestrator;
    });
    (GeminiLLMProvider as any).mockImplementation(function () {
      return {};
    });
    (fs.readFile as any).mockImplementation((filePath: string) => {
      if (filePath.endsWith("director_sequence.json")) {
        return Promise.resolve(
          JSON.stringify({
            movie_id: "test-movie",
            metadata: { title: "Test", global_style: "Noir" },
            characters: [],
            locations: [{ id: "LOC_1", location_prompt: "Test loc" }],
            scenes: [
              {
                scene_id: "scene_01",
                location_id: "LOC_1",
                synopsis: "syn",
                shots: [],
              },
            ],
          }),
        );
      }
      if (filePath.endsWith("render_manifest.json")) {
        return Promise.resolve(
          JSON.stringify({
            movie_id: "test-movie",
            scene_id: "scene_01",
            blend_file: "test.blend",
            render_engine: "EEVEE",
            resolution: [1920, 1080],
            shots: [],
          }),
        );
      }
      return Promise.resolve("{}");
    });
    process.env.GEMINI_API_KEY = "test-key";
  });

  it("should parse --upscale and --comfy-url and pass to DirectorOrchestrator", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--resolution",
      "1K",
      "--upscale",
      "2",
      "--comfy-url",
      "http://127.0.0.1:8188",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({
        upscale: 2,
        comfyUrl: "http://127.0.0.1:8188",
        resolution: "1K",
      }),
    );
    expect(mockDirectorOrchestrator.generateStyle).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({ upscale: 2 }),
    );

    process.argv = originalArgv;
  });

  it("should accept --resolution 512 with nano-banana-2 in director style", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--image-model",
      "nano-banana-2",
      "--resolution",
      "512",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({
        imageModel: "nano-banana-2",
        resolution: "512",
      }),
    );

    process.argv = originalArgv;
  });

  it("should reject --resolution 512 with nano-banana-pro in director style", async () => {
    const originalArgv = process.argv;
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--image-model",
      "nano-banana-pro",
      "--resolution",
      "512",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).not.toHaveBeenCalled();
    expect(errorSpy).toHaveBeenCalledWith(
      expect.stringContaining("not supported"),
    );

    errorSpy.mockRestore();
    process.argv = originalArgv;
  });

  it("should accept --image-model gemini-nano-banana-2.1 --resolution 2K in director style", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--image-model",
      "gemini-nano-banana-2.1",
      "--resolution",
      "2K",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({
        imageModel: "nano-banana-2.1",
        resolution: "2K",
      }),
    );

    process.argv = originalArgv;
  });

  it("should reject --resolution 512 with nano-banana-2.1 in director style", async () => {
    const originalArgv = process.argv;
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--image-model",
      "nano-banana-2.1",
      "--resolution",
      "512",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).not.toHaveBeenCalled();
    expect(errorSpy).toHaveBeenCalledWith(
      expect.stringContaining("not supported"),
    );

    errorSpy.mockRestore();
    process.argv = originalArgv;
  });

  it("should reject --resolution 2K with nano-banana-2-lite in director style", async () => {
    const originalArgv = process.argv;
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--image-model",
      "nano-banana-2-lite",
      "--resolution",
      "2K",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).not.toHaveBeenCalled();
    expect(errorSpy).toHaveBeenCalledWith(
      expect.stringContaining("not supported"),
    );

    errorSpy.mockRestore();
    process.argv = originalArgv;
  });

  it("should default --image-model to nano-banana-3 in director style when omitted", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({
        imageModel: "nano-banana-3",
        resolution: "1K",
      }),
    );

    process.argv = originalArgv;
  });

  it("should accept --image-model nano-banana-3 --resolution 2K and gemini-nano-banana-3 --resolution 4K in director style", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--image-model",
      "nano-banana-3",
      "--resolution",
      "2K",
    ];

    await (
      await import("../src/cli.ts?test=nb3_2k_" + Date.now())
    ).parsePromise;

    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({
        imageModel: "nano-banana-3",
        resolution: "2K",
      }),
    );

    vi.clearAllMocks();
    (DirectorOrchestrator as any).mockImplementation(function () {
      return mockDirectorOrchestrator;
    });

    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--image-model",
      "gemini-nano-banana-3",
      "--resolution",
      "4K",
    ];

    await (
      await import("../src/cli.ts?test=nb3_4k_" + Date.now())
    ).parsePromise;

    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({
        imageModel: "nano-banana-3",
        resolution: "4K",
      }),
    );

    process.argv = originalArgv;
  });

  it("should reject --resolution 512 with nano-banana-3 in director style", async () => {
    const originalArgv = process.argv;
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--image-model",
      "nano-banana-3",
      "--resolution",
      "512",
    ];

    const mod = await import("../src/cli.ts?test=nb3_512_" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).not.toHaveBeenCalled();
    expect(errorSpy).toHaveBeenCalledWith(
      expect.stringContaining("not supported"),
    );

    errorSpy.mockRestore();
    process.argv = originalArgv;
  });

  it("should forward --batch and --batch-min-size 1 to DirectorOrchestrator and generateStyle", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--batch",
      "--batch-min-size",
      "1",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({
        imageModel: "nano-banana-3",
        batch: true,
        batchMinSize: 1,
      }),
    );
    expect(mockDirectorOrchestrator.generateStyle).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({
        batch: true,
        batchMinSize: 1,
      }),
    );

    process.argv = originalArgv;
  });

  it("should reject --batch with --interactive in director style", async () => {
    const originalArgv = process.argv;
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--batch",
      "--interactive",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).not.toHaveBeenCalled();
    expect(errorSpy).toHaveBeenCalledWith(
      expect.stringMatching(/interactive/i),
    );

    errorSpy.mockRestore();
    process.argv = originalArgv;
  });

  it("should warn and disable batch when --batch is used with a non-Gemini image model", async () => {
    const originalArgv = process.argv;
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--batch",
      "--image-model",
      "flux-2-dev",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(warnSpy).toHaveBeenCalledWith(expect.stringMatching(/batch/i));
    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({
        imageModel: "flux-2-dev",
        batch: false,
      }),
    );
    expect(mockDirectorOrchestrator.generateStyle).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({
        batch: false,
      }),
    );

    warnSpy.mockRestore();
    process.argv = originalArgv;
  });

  it("should accept --image-model qwen-image-2.1 in director style and disable batch with warning if --batch is set", async () => {
    const originalArgv = process.argv;
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "the_cost_of_the_grill",
      "--image-model",
      "qwen-image-2.1",
      "--resolution",
      "2K",
      "--batch",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(warnSpy).toHaveBeenCalledWith(expect.stringMatching(/batch/i));
    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({
        movieId: "the_cost_of_the_grill",
        imageModel: "qwen-image-2.1",
        resolution: "2K",
        batch: false,
      }),
    );
    expect(mockDirectorOrchestrator.generateStyle).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({
        batch: false,
      }),
    );

    warnSpy.mockRestore();
    process.argv = originalArgv;
  });

  it("should parse director style --movie-id the_cost_of_the_grill --image-model qwen-image-2.1 cleanly", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "the_cost_of_the_grill",
      "--image-model",
      "qwen-image-2.1",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({
        movieId: "the_cost_of_the_grill",
        imageModel: "qwen-image-2.1",
        resolution: "1K",
      }),
    );

    process.argv = originalArgv;
  });

  it("should resolve OLLAMA_LLM_MODEL and QA_PROVIDER from env without falling back to GEMINI_FAST_MODEL", async () => {
    const originalArgv = process.argv;
    const savedEnv = {
      PROMPT_OPTIMIZER_PROVIDER: process.env.PROMPT_OPTIMIZER_PROVIDER,
      OLLAMA_LLM_MODEL: process.env.OLLAMA_LLM_MODEL,
      GEMINI_FAST_MODEL: process.env.GEMINI_FAST_MODEL,
      QA_PROVIDER: process.env.QA_PROVIDER,
    };
    process.env.PROMPT_OPTIMIZER_PROVIDER = "ollama";
    process.env.OLLAMA_LLM_MODEL = "qwen4:35b-a3b-q4_K_M";
    process.env.GEMINI_FAST_MODEL = "gemini-helium";
    process.env.QA_PROVIDER = "ollama";
    (OllamaLLMProvider as any).mockImplementation(function () {
      return {};
    });

    try {
      process.argv = [
        "node",
        "cli.ts",
        "director",
        "style",
        "--movie-id",
        "test-movie",
      ];

      const mod = await import("../src/cli.ts?test=" + Date.now());
      await mod.parsePromise;

      expect(OllamaLLMProvider).toHaveBeenCalledWith("qwen4:35b-a3b-q4_K_M");
      expect(DirectorOrchestrator).toHaveBeenCalledWith(
        expect.anything(),
        undefined,
        undefined,
        undefined,
        expect.objectContaining({
          fastModel: "qwen4:35b-a3b-q4_K_M",
          qaProvider: "ollama",
        }),
      );
    } finally {
      process.argv = originalArgv;
      for (const [k, v] of Object.entries(savedEnv)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
      }
    }
  });

  it("should pass qaProvider comfyui and default qwen3.5 qaModel for director style --qa-provider comfyui", async () => {
    const originalArgv = process.argv;
    const savedEnv = {
      QA_PROVIDER: process.env.QA_PROVIDER,
      COMFY_VISION_MODEL: process.env.COMFY_VISION_MODEL,
    };
    delete process.env.QA_PROVIDER;
    delete process.env.COMFY_VISION_MODEL;

    try {
      process.argv = [
        "node",
        "cli.ts",
        "director",
        "style",
        "--movie-id",
        "test-movie",
        "--qa-provider",
        "comfyui",
      ];

      const mod = await import("../src/cli.ts?test=" + (Date.now() + 99));
      await mod.parsePromise;

      expect(DirectorOrchestrator).toHaveBeenCalledWith(
        expect.anything(),
        undefined,
        undefined,
        undefined,
        expect.objectContaining({
          qaProvider: "comfyui",
          qaModel: "qwen3.5",
        }),
      );
    } finally {
      process.argv = originalArgv;
      for (const [k, v] of Object.entries(savedEnv)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
      }
    }
  });

  it("should allow explicit --fast-model override for both ollama and gemini optimizer providers", async () => {
    const originalArgv = process.argv;
    const savedEnv = {
      PROMPT_OPTIMIZER_PROVIDER: process.env.PROMPT_OPTIMIZER_PROVIDER,
      OLLAMA_LLM_MODEL: process.env.OLLAMA_LLM_MODEL,
      GEMINI_FAST_MODEL: process.env.GEMINI_FAST_MODEL,
    };
    process.env.PROMPT_OPTIMIZER_PROVIDER = "ollama";
    process.env.OLLAMA_LLM_MODEL = "qwen4:35b-a3b-q4_K_M";
    process.env.GEMINI_FAST_MODEL = "gemini-helium";
    (OllamaLLMProvider as any).mockImplementation(function () {
      return {};
    });

    try {
      process.argv = [
        "node",
        "cli.ts",
        "director",
        "style",
        "--movie-id",
        "test-movie",
        "--fast-model",
        "gemma4:26b",
      ];
      const mod1 = await import("../src/cli.ts?test=" + (Date.now() + 1));
      await mod1.parsePromise;
      expect(OllamaLLMProvider).toHaveBeenCalledWith("gemma4:26b");

      vi.clearAllMocks();
      (DirectorOrchestrator as any).mockImplementation(function () {
        return mockDirectorOrchestrator;
      });
      (GeminiLLMProvider as any).mockImplementation(function () {
        return {};
      });

      process.argv = [
        "node",
        "cli.ts",
        "director",
        "style",
        "--movie-id",
        "test-movie",
        "--optimizer-provider",
        "gemini",
      ];
      const mod2 = await import("../src/cli.ts?test=" + (Date.now() + 2));
      await mod2.parsePromise;
      expect(GeminiLLMProvider).toHaveBeenCalledWith(
        "test-key",
        "gemini-helium",
      );
    } finally {
      process.argv = originalArgv;
      for (const [k, v] of Object.entries(savedEnv)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
      }
    }
  });
});

describe("CLI director motion command", () => {
  let mockDirectorOrchestrator: any;

  beforeEach(() => {
    vi.clearAllMocks();
    mockDirectorOrchestrator = {
      generateMotion: vi.fn().mockResolvedValue("/tmp/final_movie.mp4"),
    };
    (DirectorOrchestrator as any).mockImplementation(function () {
      return mockDirectorOrchestrator;
    });
    (GeminiLLMProvider as any).mockImplementation(function () {
      return {};
    });
    (fs.readFile as any).mockImplementation((filePath: string) => {
      if (filePath.endsWith("director_sequence.json")) {
        return Promise.resolve(
          JSON.stringify({
            movie_id: "test-movie",
            metadata: { title: "Test", global_style: "Noir" },
            characters: [],
            locations: [{ id: "LOC_1", location_prompt: "Test loc" }],
            scenes: [
              {
                scene_id: "scene_01",
                location_id: "LOC_1",
                synopsis: "syn",
                shots: [],
              },
            ],
          }),
        );
      }
      if (filePath.endsWith("render_manifest.json")) {
        return Promise.resolve(
          JSON.stringify({
            movie_id: "test-movie",
            scene_id: "scene_01",
            blend_file: "test.blend",
            render_engine: "EEVEE",
            resolution: [1920, 1080],
            shots: [],
          }),
        );
      }
      return Promise.resolve("{}");
    });
    process.env.GEMINI_API_KEY = "test-key";
  });

  it("should parse --video-upscale and pass to DirectorOrchestrator and generateMotion", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "motion",
      "--movie-id",
      "test-movie",
      "--video-model",
      "gemini-omni-1.2-flash",
      "--video-resolution",
      "360p",
      "--video-upscale",
      "2",
      "--shot",
      "shot_001",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      expect.anything(),
      expect.anything(),
      expect.objectContaining({
        videoUpscale: 2,
      }),
    );
    expect(mockDirectorOrchestrator.generateMotion).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({
        shotId: "shot_001",
        videoUpscale: 2,
      }),
    );

    process.argv = originalArgv;
  });

  it("should support --upscale alias for video upscaling in director motion", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "motion",
      "--movie-id",
      "test-movie",
      "--video-model",
      "gemini-omni-1.2-flash",
      "--video-resolution",
      "360p",
      "--upscale",
      "2",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      expect.anything(),
      expect.anything(),
      expect.objectContaining({
        videoUpscale: 2,
      }),
    );
    expect(mockDirectorOrchestrator.generateMotion).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({
        videoUpscale: 2,
      }),
    );

    process.argv = originalArgv;
  });

  it("should auto-resolve --video-upscaler relayvsr to 4x in director motion", async () => {
    const originalArgv = process.argv;
    process.argv = [
      "node",
      "cli.ts",
      "director",
      "motion",
      "--movie-id",
      "test-movie",
      "--video-upscaler",
      "relayvsr",
    ];

    const mod = await import("../src/cli.ts?test=motion_relay_" + Date.now());
    await mod.parsePromise;

    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      expect.anything(),
      expect.anything(),
      expect.objectContaining({
        videoUpscale: 4,
        videoUpscaler: "relayvsr",
      }),
    );
    expect(mockDirectorOrchestrator.generateMotion).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({
        videoUpscale: 4,
        videoUpscaler: "relayvsr",
      }),
    );

    process.argv = originalArgv;
  });

  it("should parse --tag-mode (default auto, none, invalid rejection) and --table-read on director motion", async () => {
    const originalArgv = process.argv;
    const errSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      process.argv = [
        "node",
        "cli.ts",
        "director",
        "motion",
        "--movie-id",
        "test-movie",
        "--video-model",
        "gemini-omni-1.2-flash",
        "--table-read",
        "/tmp/ep01_table_read.json",
      ];
      await (
        await import("../src/cli.ts?test=motion_tag_auto_" + Date.now())
      ).parsePromise;

      expect(DirectorOrchestrator).toHaveBeenCalledWith(
        expect.anything(),
        undefined,
        expect.anything(),
        expect.anything(),
        expect.objectContaining({
          tagMode: "auto",
          tableReadPath: "/tmp/ep01_table_read.json",
        }),
      );
      expect(mockDirectorOrchestrator.generateMotion).toHaveBeenCalledWith(
        expect.anything(),
        expect.anything(),
        expect.objectContaining({
          tagMode: "auto",
          tableReadPath: "/tmp/ep01_table_read.json",
        }),
      );

      vi.clearAllMocks();
      (DirectorOrchestrator as any).mockImplementation(function () {
        return mockDirectorOrchestrator;
      });
      process.argv = [
        "node",
        "cli.ts",
        "director",
        "motion",
        "--movie-id",
        "test-movie",
        "--tag-mode",
        "none",
      ];
      await (
        await import("../src/cli.ts?test=motion_tag_none_" + Date.now())
      ).parsePromise;
      expect(mockDirectorOrchestrator.generateMotion).toHaveBeenCalledWith(
        expect.anything(),
        expect.anything(),
        expect.objectContaining({ tagMode: "none" }),
      );

      vi.clearAllMocks();
      (DirectorOrchestrator as any).mockImplementation(function () {
        return mockDirectorOrchestrator;
      });
      errSpy.mockClear();
      process.argv = [
        "node",
        "cli.ts",
        "director",
        "motion",
        "--movie-id",
        "test-movie",
        "--tag-mode",
        "bogus",
      ];
      await (
        await import("../src/cli.ts?test=motion_tag_bad_" + Date.now())
      ).parsePromise;
      expect(mockDirectorOrchestrator.generateMotion).not.toHaveBeenCalled();
      expect(errSpy).toHaveBeenCalledWith(
        expect.stringContaining('Invalid --tag-mode "bogus"'),
      );
    } finally {
      process.argv = originalArgv;
      errSpy.mockRestore();
    }
  });

  it("should parse --tag-mode and --table-read on director video", async () => {
    const originalArgv = process.argv;
    mockDirectorOrchestrator.generateVideoOnly = vi
      .fn()
      .mockResolvedValue({ generated_shots: ["shot_001"], failed_shots: [] });
    try {
      process.argv = [
        "node",
        "cli.ts",
        "director",
        "video",
        "--movie-id",
        "test-movie",
        "--video-model",
        "ltx-2.5",
        "--tag-mode",
        "heuristic",
        "--table-read",
        "/tmp/ep01_table_read.json",
      ];
      await (
        await import("../src/cli.ts?test=video_tag_mode_" + Date.now())
      ).parsePromise;

      expect(mockDirectorOrchestrator.generateVideoOnly).toHaveBeenCalledWith(
        expect.anything(),
        expect.anything(),
        expect.objectContaining({
          tagMode: "heuristic",
          tableReadPath: "/tmp/ep01_table_read.json",
        }),
      );
    } finally {
      process.argv = originalArgv;
    }
  });
});

describe("CLI atomic director subcommands & --json output", () => {
  let mockDirectorOrchestrator: any;

  beforeEach(() => {
    vi.clearAllMocks();
    mockDirectorOrchestrator = {
      inspectStatus: vi.fn().mockResolvedValue({
        movie_id: "test-movie",
        director_dir: "output/test-movie/director",
        phases: {
          shotlist: true,
          setup: true,
          render: true,
          assets: true,
          location_ref: true,
          style: true,
          motion: false,
          edit: false,
        },
        sync_errors: [],
        vault: { characters: {}, props: {} },
        location_refs: { raw: {}, realistic: {}, missing_realistic_sets: [] },
        summary: {
          total_shots: 1,
          rendered: 1,
          styled: 1,
          video_ready: 0,
          assembled: 0,
          failed_setup_qa: 0,
          failed_style_qa: 0,
          stale_shots: 0,
        },
        failed_shots: [],
        stale_shots: [],
        shots: [],
      }),
      patchShot: vi.fn().mockResolvedValue({
        shot_id: "shot_001",
        changed_fields: ["shot_type"],
        invalidated_paths: ["shots/shot_001/styled_base.png"],
        sequence_path: "output/test-movie/director/director_sequence.json",
      }),
      adjustCamera: vi.fn().mockResolvedValue({
        ok: true,
        shot_id: "shot_001",
        marker_name: "shot_001",
        start_frame: 1,
        end_frame: 1,
        previous_camera: "CAM_1",
        camera_name: "CAM_adj_shot_001",
        cloned_for_shot: true,
        rebound_camera: false,
        location: [0, 0, 1],
        lens_mm: 50,
        target_world: [0, 1, 1],
        target_ndc: [0.5, 0.5, 1],
        in_frame: true,
        obstructed: false,
        blocker_name: null,
        saved_blend: "output/test-movie/director/set_staged.blend",
        re_rendered: true,
      }),
      generateAssets: vi.fn().mockResolvedValue({
        generated_characters: ["LIEUTENANT"],
        cached_characters: [],
        generated_states: [],
        generated_props: [],
        cached_props: [],
        skipped_props: [],
      }),
      generateLocationRefs: vi.fn().mockResolvedValue({
        sets: {
          default: {
            raw_path: "location_ref.png",
            realistic_path: "location_ref_realistic.png",
            generated: true,
          },
        },
      }),
      generateVideoOnly: vi.fn().mockResolvedValue({
        generated_shots: ["shot_001"],
        failed_shots: [],
      }),
      generateAudioOnly: vi.fn().mockResolvedValue({
        generated_shots: ["shot_001"],
        failed_shots: [],
      }),
      assembleOutputs: vi.fn().mockResolvedValue({
        assembled_shots: ["shot_001"],
        final_movie_path: null,
        failed_shots: [],
      }),
      generateStyle: vi.fn().mockResolvedValue(undefined),
    };
    (DirectorOrchestrator as any).mockImplementation(function () {
      return mockDirectorOrchestrator;
    });
    (GeminiLLMProvider as any).mockImplementation(function () {
      return {};
    });
    (fs.readFile as any).mockImplementation((filePath: string) => {
      if (filePath.endsWith("director_sequence.json")) {
        return Promise.resolve(
          JSON.stringify({
            movie_id: "test-movie",
            metadata: { title: "Test", global_style: "Noir" },
            characters: [],
            locations: [{ id: "LOC_1", location_prompt: "Test loc" }],
            scenes: [
              {
                scene_id: "scene_01",
                location_id: "LOC_1",
                synopsis: "syn",
                shots: [],
              },
            ],
          }),
        );
      }
      if (filePath.endsWith("render_manifest.json")) {
        return Promise.resolve(
          JSON.stringify({
            movie_id: "test-movie",
            scene_id: "scene_01",
            blend_file: "test.blend",
            render_engine: "EEVEE",
            resolution: [1920, 1080],
            shots: [],
          }),
        );
      }
      return Promise.resolve("{}");
    });
    process.env.GEMINI_API_KEY = "test-key";
  });

  it("emits pure JSON on stdout and redirects progress logs to stderr for director status --json", async () => {
    const originalArgv = process.argv;
    let stdoutBuf = "";
    const stdoutSpy = vi.spyOn(process.stdout, "write").mockImplementation(((
      chunk: any,
    ) => {
      stdoutBuf += String(chunk);
      return true;
    }) as any);
    const stderrSpy = vi.spyOn(console, "error").mockImplementation(() => {});

    mockDirectorOrchestrator.inspectStatus.mockImplementation(async () => {
      console.log("Noisy progress line that must stay off stdout");
      return {
        movie_id: "test-movie",
        director_dir: "output/test-movie/director",
        phases: {
          shotlist: true,
          setup: true,
          render: true,
          assets: true,
          location_ref: true,
          style: true,
          motion: false,
          edit: false,
        },
        sync_errors: [],
        vault: { characters: {}, props: {} },
        location_refs: { raw: {}, realistic: {}, missing_realistic_sets: [] },
        summary: {
          total_shots: 1,
          rendered: 1,
          styled: 1,
          video_ready: 0,
          assembled: 0,
          failed_setup_qa: 0,
          failed_style_qa: 0,
          stale_shots: 0,
        },
        failed_shots: [],
        stale_shots: [],
        shots: [],
      };
    });

    process.argv = [
      "node",
      "cli.ts",
      "director",
      "status",
      "--movie-id",
      "test-movie",
      "--shot",
      "shot_001",
      "--json",
    ];

    const mod = await import("../src/cli.ts?test=" + Date.now());
    await mod.parsePromise;

    const parsed = JSON.parse(stdoutBuf);
    expect(parsed.ok).toBe(true);
    expect(parsed.command).toBe("status");
    expect(parsed.movie_id).toBe("test-movie");
    expect(stderrSpy).toHaveBeenCalledWith(
      "Noisy progress line that must stay off stdout",
    );

    stdoutSpy.mockRestore();
    stderrSpy.mockRestore();
    process.argv = originalArgv;
  });

  it("routes patch-shot, adjust-camera, assets, location-ref, video, audio, assemble, and style skip flags", async () => {
    const originalArgv = process.argv;
    const stdoutSpy = vi
      .spyOn(process.stdout, "write")
      .mockImplementation((() => true) as any);

    process.argv = [
      "node",
      "cli.ts",
      "director",
      "patch-shot",
      "--movie-id",
      "test-movie",
      "--shot",
      "shot_001",
      "--shot-type",
      "CU",
      "--lens-mm",
      "85",
      "--json",
    ];
    await (
      await import("../src/cli.ts?test=patch_" + Date.now())
    ).parsePromise;
    expect(mockDirectorOrchestrator.patchShot).toHaveBeenCalledWith(
      expect.objectContaining({
        movieId: "test-movie",
        shotId: "shot_001",
        patch: expect.objectContaining({ shotType: "CU", lensMm: 85 }),
      }),
    );

    process.argv = [
      "node",
      "cli.ts",
      "director",
      "adjust-camera",
      "--movie-id",
      "test-movie",
      "--shot",
      "shot_001",
      "--offset-local",
      "0.1,0,0.2",
      "--aim-actor",
      "LIEUTENANT",
      "--re-render",
      "--json",
    ];
    await (
      await import("../src/cli.ts?test=adj_" + Date.now())
    ).parsePromise;
    expect(mockDirectorOrchestrator.adjustCamera).toHaveBeenCalledWith(
      expect.objectContaining({
        movieId: "test-movie",
        shotId: "shot_001",
        offsetLocal: "0.1,0,0.2",
        aimActor: "LIEUTENANT",
        reRender: true,
      }),
    );

    process.argv = [
      "node",
      "cli.ts",
      "director",
      "assets",
      "--movie-id",
      "test-movie",
      "--character",
      "LIEUTENANT",
      "--image-model",
      "nano-banana-3",
      "--force",
      "--json",
    ];
    await (
      await import("../src/cli.ts?test=assets_" + Date.now())
    ).parsePromise;
    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({ imageModel: "nano-banana-3" }),
    );
    expect(mockDirectorOrchestrator.generateAssets).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({ characterIds: ["LIEUTENANT"], force: true }),
    );

    process.argv = [
      "node",
      "cli.ts",
      "director",
      "location-ref",
      "--movie-id",
      "test-movie",
      "--set",
      "office_set",
      "--image-model",
      "nano-banana-3",
      "--json",
    ];
    await (
      await import("../src/cli.ts?test=loc_" + Date.now())
    ).parsePromise;
    expect(DirectorOrchestrator).toHaveBeenCalledWith(
      expect.anything(),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({ imageModel: "nano-banana-3" }),
    );
    expect(mockDirectorOrchestrator.generateLocationRefs).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({ setIds: ["office_set"] }),
    );

    process.argv = [
      "node",
      "cli.ts",
      "director",
      "style",
      "--movie-id",
      "test-movie",
      "--shot",
      "shot_001",
      "--skip-assets",
      "--skip-location-ref",
      "--json",
    ];
    await (
      await import("../src/cli.ts?test=style_skip_" + Date.now())
    ).parsePromise;
    expect(mockDirectorOrchestrator.generateStyle).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({
        shotId: "shot_001",
        skipAssets: true,
        skipLocationRef: true,
      }),
    );

    process.argv = [
      "node",
      "cli.ts",
      "director",
      "video",
      "--movie-id",
      "test-movie",
      "--shot",
      "shot_001",
      "--json",
    ];
    await (
      await import("../src/cli.ts?test=vid_" + Date.now())
    ).parsePromise;
    expect(mockDirectorOrchestrator.generateVideoOnly).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({ shotId: "shot_001" }),
    );

    process.argv = [
      "node",
      "cli.ts",
      "director",
      "audio",
      "--movie-id",
      "test-movie",
      "--shot",
      "shot_001",
      "--json",
    ];
    await (
      await import("../src/cli.ts?test=aud_" + Date.now())
    ).parsePromise;
    expect(mockDirectorOrchestrator.generateAudioOnly).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({ shotId: "shot_001" }),
    );

    process.argv = [
      "node",
      "cli.ts",
      "director",
      "assemble",
      "--movie-id",
      "test-movie",
      "--shot",
      "shot_001",
      "--no-assemble-movie",
      "--json",
    ];
    await (
      await import("../src/cli.ts?test=asm_" + Date.now())
    ).parsePromise;
    expect(mockDirectorOrchestrator.assembleOutputs).toHaveBeenCalledWith(
      expect.anything(),
      expect.anything(),
      expect.objectContaining({ shotId: "shot_001", assembleMovie: false }),
    );

    stdoutSpy.mockRestore();
    process.argv = originalArgv;
  });

  it("runs director shotlist, style (qwen-image-2.1), and motion (ltx-2.5) with Ollama local/cloud when GEMINI_API_KEY is unset", async () => {
    const originalArgv = process.argv;
    const savedGeminiKey = process.env.GEMINI_API_KEY;
    const savedOllamaKey = process.env.OLLAMA_API_KEY;
    const savedFastModel = process.env.OLLAMA_FAST_MODEL;
    const savedLlmModel = process.env.OLLAMA_LLM_MODEL;
    const savedThinkingModel = process.env.OLLAMA_THINKING_MODEL;
    delete process.env.GEMINI_API_KEY;
    delete process.env.OLLAMA_FAST_MODEL;
    delete process.env.OLLAMA_LLM_MODEL;
    delete process.env.OLLAMA_THINKING_MODEL;
    (OllamaLLMProvider as any).mockImplementation(function (model: string) {
      return { getModel: () => model };
    });

    try {
      mockDirectorOrchestrator.generateShotList = vi.fn().mockResolvedValue({
        movie_id: "test-movie",
        scenes: [{ scene_id: "scene_01", shots: [{ shot_id: "shot_001" }] }],
      });
      mockDirectorOrchestrator.generateMotion = vi
        .fn()
        .mockResolvedValue("/tmp/final_movie.mp4");

      process.argv = [
        "node",
        "cli.ts",
        "director",
        "shotlist",
        "-i",
        "script.nss.md",
        "--movie-id",
        "test-movie",
        "--provider",
        "ollama",
      ];
      await (
        await import("../src/cli.ts?test=shotlist_ollama_" + Date.now())
      ).parsePromise;
      expect(OllamaLLMProvider).toHaveBeenCalledWith("qwen4:35b-a3b-q4_K_M");
      expect(OllamaLLMProvider).toHaveBeenCalledWith("muse-glimmer-1.5");
      expect(DirectorOrchestrator).toHaveBeenCalledWith(
        expect.anything(),
        undefined,
        undefined,
        undefined,
        expect.objectContaining({
          llmProviderName: "ollama-llm",
          model: "qwen4:35b-a3b-q4_K_M",
          thinkingModel: "muse-glimmer-1.5",
        }),
      );

      vi.clearAllMocks();
      (DirectorOrchestrator as any).mockImplementation(function () {
        return mockDirectorOrchestrator;
      });
      (OllamaLLMProvider as any).mockImplementation(function (model: string) {
        return { getModel: () => model };
      });

      process.argv = [
        "node",
        "cli.ts",
        "director",
        "style",
        "--movie-id",
        "test-movie",
        "--provider",
        "ollama",
        "--image-model",
        "qwen-image-2.1",
      ];
      await (
        await import("../src/cli.ts?test=style_ollama_" + Date.now())
      ).parsePromise;
      expect(DirectorOrchestrator).toHaveBeenCalledWith(
        expect.anything(),
        undefined,
        undefined,
        undefined,
        expect.objectContaining({
          imageModel: "qwen-image-2.1",
          fastProviderName: "ollama-llm",
          qaProvider: "ollama",
        }),
      );

      vi.clearAllMocks();
      (DirectorOrchestrator as any).mockImplementation(function () {
        return mockDirectorOrchestrator;
      });
      (OllamaLLMProvider as any).mockImplementation(function (model: string) {
        return { getModel: () => model };
      });
      process.env.OLLAMA_API_KEY = "cloud-test-key";

      process.argv = [
        "node",
        "cli.ts",
        "director",
        "motion",
        "--movie-id",
        "test-movie",
        "--provider",
        "ollama-cloud",
        "--video-model",
        "ltx-2.5",
      ];
      await (
        await import("../src/cli.ts?test=motion_cloud_" + Date.now())
      ).parsePromise;
      expect(DirectorOrchestrator).toHaveBeenCalledWith(
        expect.anything(),
        undefined,
        expect.anything(),
        expect.anything(),
        expect.objectContaining({
          videoModel: "ltx-2.5",
          fastProviderName: "ollama-cloud",
          fastModel: "deepseek-v4.1-flash:cloud",
          qaProvider: "ollama",
        }),
      );
    } finally {
      process.argv = originalArgv;
      if (savedGeminiKey === undefined) delete process.env.GEMINI_API_KEY;
      else process.env.GEMINI_API_KEY = savedGeminiKey;
      if (savedOllamaKey === undefined) delete process.env.OLLAMA_API_KEY;
      else process.env.OLLAMA_API_KEY = savedOllamaKey;
      if (savedFastModel === undefined) delete process.env.OLLAMA_FAST_MODEL;
      else process.env.OLLAMA_FAST_MODEL = savedFastModel;
      if (savedLlmModel === undefined) delete process.env.OLLAMA_LLM_MODEL;
      else process.env.OLLAMA_LLM_MODEL = savedLlmModel;
      if (savedThinkingModel === undefined)
        delete process.env.OLLAMA_THINKING_MODEL;
      else process.env.OLLAMA_THINKING_MODEL = savedThinkingModel;
    }
  });

  it("should support --video-upscaler relayvsr on director video and director assemble", async () => {
    const originalArgv = process.argv;
    try {
      process.argv = [
        "node",
        "cli.ts",
        "director",
        "video",
        "--movie-id",
        "test-movie",
        "--video-upscaler",
        "relayvsr",
        "--video-upscale",
        "4",
      ];
      await (
        await import("../src/cli.ts?test=video_relay_" + Date.now())
      ).parsePromise;

      expect(mockDirectorOrchestrator.generateVideoOnly).toHaveBeenCalledWith(
        expect.anything(),
        expect.anything(),
        expect.objectContaining({
          videoUpscale: 4,
          videoUpscaler: "relayvsr",
        }),
      );

      vi.clearAllMocks();
      (DirectorOrchestrator as any).mockImplementation(function () {
        return mockDirectorOrchestrator;
      });

      process.argv = [
        "node",
        "cli.ts",
        "director",
        "assemble",
        "--movie-id",
        "test-movie",
        "--video-upscaler",
        "relayvsr",
      ];
      await (
        await import("../src/cli.ts?test=assemble_relay_" + Date.now())
      ).parsePromise;

      expect(mockDirectorOrchestrator.assembleOutputs).toHaveBeenCalledWith(
        expect.anything(),
        expect.anything(),
        expect.objectContaining({
          upscaleStage: "final",
          finalUpscale: 4,
          videoUpscaler: "relayvsr",
        }),
      );
    } finally {
      process.argv = originalArgv;
    }
  });

  it("should reject invalid --video-upscaler and non-4x scale with relayvsr", async () => {
    const originalArgv = process.argv;
    const errSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      process.argv = [
        "node",
        "cli.ts",
        "director",
        "assemble",
        "--movie-id",
        "test-movie",
        "--video-upscaler",
        "foo",
      ];
      await (
        await import("../src/cli.ts?test=bad_upscaler_" + Date.now())
      ).parsePromise;

      expect(mockDirectorOrchestrator.assembleOutputs).not.toHaveBeenCalled();
      expect(errSpy).toHaveBeenCalledWith(expect.stringContaining('Invalid --video-upscaler "foo"'));

      errSpy.mockClear();

      process.argv = [
        "node",
        "cli.ts",
        "director",
        "assemble",
        "--movie-id",
        "test-movie",
        "--video-upscaler",
        "relayvsr",
        "--video-upscale",
        "2",
      ];
      await (
        await import("../src/cli.ts?test=bad_scale_" + Date.now())
      ).parsePromise;

      expect(mockDirectorOrchestrator.assembleOutputs).not.toHaveBeenCalled();
      expect(errSpy).toHaveBeenCalledWith(expect.stringContaining("exact 4x"));
    } finally {
      process.argv = originalArgv;
      errSpy.mockRestore();
    }
  });
});
