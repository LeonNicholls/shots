import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { LedgerWriter } from "../src/governance/ledger-writer";
import { TrailWriter } from "../src/governance/trail-writer";
import { estimateProduction } from "../src/governance/cost-estimator";
import { loadPricing, calculateActionCost } from "../src/governance/pricing";
import { GateEngine } from "../src/governance/gate-engine";
import { getThresholds } from "../src/governance/gate-config";
import { RunContext } from "../src/governance/run-context";
import {
  TrackedImageProvider,
  TrackedLLMProvider,
  TrackedVideoProvider,
} from "../src/governance/tracked-provider";

const TEST_DIR = path.resolve("output/test_governance_run");
const GOV_DIR = path.join(TEST_DIR, "governance");

describe("Greenlight Governance Layer", () => {
  beforeEach(() => {
    fs.mkdirSync(GOV_DIR, { recursive: true });
    // Write a dummy pricing.json to project directory if it doesn't exist
    if (!fs.existsSync("pricing.json")) {
      fs.writeFileSync(
        "pricing.json",
        JSON.stringify(
          {
            providers: {
              "gemini-llm": {
                input_1k_tokens: 0.075,
                output_1k_tokens: 0.3,
                rate_limit_rpm: 1000,
              },
              "gemini-image": { resolution_2K: 0.03, resolution_1K: 0.01 },
              "gemini-video": { cost_per_second: 0.07 },
              "fal-video": { cost_per_second: 0.05 },
              "comfy-video": { cost_per_second: 0.0 },
              "tts-local": { cost_per_second: 0.0 },
            },
          },
          null,
          2,
        ),
      );
    }
  });

  afterEach(() => {
    try {
      fs.rmSync(TEST_DIR, { recursive: true, force: true });
    } catch {}
  });

  describe("LedgerWriter", () => {
    it("should track reserves and reconciliations and enforce budget cap limits", () => {
      const ledger = new LedgerWriter(GOV_DIR, ".", "cap", 1.0); // cap limit of $1.00

      // First reserve: allowed
      const res1 = ledger.reserve({
        run_id: "test_run",
        phase: "style",
        provider: "gemini-image",
        model: "nano-banana-2-2K",
        purpose: "style_shot_01",
      });
      expect(res1.allowed).toBe(true);

      // Reconcile with actual spent cost
      ledger.reconcile({
        run_id: "test_run",
        phase: "style",
        provider: "gemini-image",
        model: "nano-banana-2-2K",
        cost: 0.03,
        duration_ms: 1200,
      });

      // Reserve that exceeds the budget cap
      const ledgerTight = new LedgerWriter(GOV_DIR, ".", "cap", 0.02); // cap limit of $0.02
      const res2 = ledgerTight.reserve({
        run_id: "test_run",
        phase: "style",
        provider: "gemini-image",
        model: "nano-banana-2-2K",
        purpose: "style_shot_01",
      });
      expect(res2.allowed).toBe(false);
      expect(res2.reason).toContain("exceed budget cap");
    });

    it("bills image actions per image rather than multiplying by wall-clock duration_ms", () => {
      const ledger = new LedgerWriter(GOV_DIR, ".", "cap", 0.1);

      ledger.reconcile({
        run_id: "run_batch_latency",
        phase: "style",
        provider: "gemini-image-batch",
        model: "nano-banana-2.1-1K",
        purpose: "style_initial",
        duration_ms: 184_668,
      });

      ledger.reconcile({
        run_id: "run_batch_latency",
        phase: "style",
        provider: "gemini-image",
        model: "nano-banana-2.1-1K",
        purpose: "mannequin_edit",
        duration_ms: 13_065,
      });

      const events = fs
        .readFileSync(path.join(GOV_DIR, "ledger.jsonl"), "utf8")
        .trim()
        .split("\n")
        .map((line) => JSON.parse(line));

      expect(events[0].actual_cost).toBeCloseTo(0.0168, 8);
      expect(events[1].actual_cost).toBeCloseTo(0.0336, 8);
      expect(ledger.calculateTotalSpend()).toBeCloseTo(0.0504, 8);

      const nextReserve = ledger.reserve({
        run_id: "run_batch_latency",
        phase: "style",
        provider: "gemini-image-batch",
        model: "nano-banana-2.1-1K",
        purpose: "style_initial",
      });
      expect(nextReserve.allowed).toBe(true);
    });

    it("reconciles TrackedImageProvider (batch, scene shots) and TrackedVideoProvider by output units instead of wall-clock latency", async () => {
      const runCtx = new RunContext(TEST_DIR, ".");

      const mockImageInner: any = {
        generateImage: vi.fn(async () => Buffer.from("img")),
        editMannequin: vi.fn(async () => Buffer.from("edited")),
        generateSceneShots: vi.fn(async () => [
          Buffer.from("s1"),
          Buffer.from("s2"),
          Buffer.from("s3"),
        ]),
      };
      const trackedBatchImg = new TrackedImageProvider(
        mockImageInner,
        runCtx,
        "gemini-image-batch",
        "nano-banana-2.1",
        true,
      );
      await trackedBatchImg.editMannequin(
        Buffer.from("scene"),
        [Buffer.from("sheet")],
        "Edit",
        {
          imageSize: "1K",
        },
      );

      const trackedRealtimeImg = new TrackedImageProvider(
        mockImageInner,
        runCtx,
        "gemini-image",
        "nano-banana-2.1",
        false,
      );
      await trackedRealtimeImg.generateSceneShots(
        "continuity",
        [{} as any, {} as any, {} as any],
        {
          imageSize: "1K",
        },
      );

      const mockVideoInner: any = {
        generateVideo: vi.fn(async () => {
          await new Promise((r) => setTimeout(r, 15));
          return "out.mp4";
        }),
        close: vi.fn(async () => {}),
      };
      const trackedVideo = new TrackedVideoProvider(
        mockVideoInner,
        runCtx,
        "gemini-video",
        "veo-3.1",
      );
      await trackedVideo.generateVideo(Buffer.from("img"), "motion", {
        duration: 4,
      });

      const reconciles = fs
        .readFileSync(path.join(GOV_DIR, "ledger.jsonl"), "utf8")
        .trim()
        .split("\n")
        .map((line) => JSON.parse(line))
        .filter((e) => e.event_type === "reconcile");

      expect(reconciles).toHaveLength(3);
      expect(reconciles[0].actual_cost).toBeCloseTo(0.0168, 8);
      expect(reconciles[1].actual_cost).toBeCloseTo(3 * 0.0336, 8);
      expect(reconciles[2].actual_cost).toBeCloseTo(4 * 0.15, 8);
    });
  });

  describe("TrailWriter", () => {
    it("should append and query decisions correctly", () => {
      const trail = new TrailWriter(GOV_DIR);

      trail.record({
        decision_type: "archetype_match",
        subject: { scene: "scene_01" },
        chosen: "restaurant_2p_table",
        confidence: 0.95,
        rule: "default_matching",
        alternatives: [],
      });

      trail.record({
        decision_type: "camera_selection",
        subject: { scene: "scene_01", shot: "shot_01" },
        chosen: "CAM_mcu_a_clean",
        confidence: 0.85,
        rule: "eyeline_matching",
      });

      const q1 = trail.query({ scene: "scene_01" });
      expect(q1.length).toBe(2);

      const q2 = trail.query({ shot: "shot_01" });
      expect(q2.length).toBe(1);
      expect(q2[0].chosen).toBe("CAM_mcu_a_clean");
    });
  });

  describe("CostEstimator", () => {
    it("should forecast scene costs correctly", () => {
      const dummySequence: any = {
        movie_id: "test_forecast",
        metadata: { title: "Test Film", global_style: "retro" },
        characters: [
          {
            id: "SARAH",
            dna_prompt: "woman",
            voice_ref_wav: "voices/sarah.wav",
          },
        ],
        locations: [{ id: "CAFE", location_prompt: "cafe" }],
        scenes: [
          {
            scene_id: "scene_01",
            location_id: "CAFE",
            situational_setup: "Sarah at cafe",
            shots: [
              {
                shot_id: "shot_01",
                camera: "CAM_master",
                target_duration_seconds: 4,
                dialogue: { speaker_id: "SARAH", text: "Hello" },
              },
            ],
          },
        ],
      };

      const estimate = estimateProduction(dummySequence, {
        resolution: "2K",
        variations: 1,
        imageModel: "nano-banana-2",
        videoModel: "ltx-2.3",
        videoType: "movie",
      });

      expect(estimate.totals.estimated_cost).toBeGreaterThanOrEqual(0);
      expect(estimate.phases.style.estimated_cost).toBeGreaterThanOrEqual(0);
    });

    it("should estimate nano-banana-2.1 2K image costs using updated pricing", () => {
      const dummySequence: any = {
        movie_id: "test_nb21_forecast",
        metadata: { title: "Test Film", global_style: "retro" },
        characters: [
          {
            id: "SARAH",
            dna_prompt: "woman",
            voice_ref_wav: "voices/sarah.wav",
          },
        ],
        locations: [{ id: "CAFE", location_prompt: "cafe" }],
        scenes: [
          {
            scene_id: "scene_01",
            location_id: "CAFE",
            situational_setup: "Sarah at cafe",
            shots: [
              {
                shot_id: "shot_01",
                camera: "CAM_master",
                target_duration_seconds: 4,
                dialogue: { speaker_id: "SARAH", text: "Hello" },
              },
            ],
          },
        ],
      };

      const estimate = estimateProduction(dummySequence, {
        resolution: "2K",
        variations: 1,
        imageModel: "nano-banana-2.1",
        videoModel: "ltx-2.3",
        videoType: "movie",
      });

      // 1 location * 5 anchor images + 1 shot image = 6 images @ $0.0504 = $0.3024 -> $0.302
      expect(estimate.phases.style.estimated_cost).toBeCloseTo(0.302, 3);
    });

    it("should default estimateProduction imageModel to nano-banana-3 at 1K when omitted", () => {
      const dummySequence: any = {
        movie_id: "test_default_nb21_forecast",
        metadata: { title: "Test Film", global_style: "retro" },
        characters: [
          {
            id: "SARAH",
            dna_prompt: "woman",
            voice_ref_wav: "voices/sarah.wav",
          },
        ],
        locations: [{ id: "CAFE", location_prompt: "cafe" }],
        scenes: [
          {
            scene_id: "scene_01",
            location_id: "CAFE",
            situational_setup: "Sarah at cafe",
            shots: [
              {
                shot_id: "shot_01",
                camera: "CAM_master",
                target_duration_seconds: 4,
                dialogue: { speaker_id: "SARAH", text: "Hello" },
              },
            ],
          },
        ],
      };

      const estimate = estimateProduction(dummySequence, {
        variations: 1,
        videoModel: "ltx-2.3",
        videoType: "movie",
      });

      // 1 location * 5 anchor images + 1 shot image = 6 images @ $0.0336 = $0.2016 -> $0.202
      expect(estimate.phases.style.estimated_cost).toBeCloseTo(0.202, 3);
    });

    it("should apply 50% Gemini Batch API discount in estimateProduction when batch: true", () => {
      const dummySequence: any = {
        movie_id: "test_batch_forecast",
        metadata: { title: "Test Film", global_style: "retro" },
        characters: [
          {
            id: "SARAH",
            dna_prompt: "woman",
            voice_ref_wav: "voices/sarah.wav",
          },
        ],
        locations: [{ id: "CAFE", location_prompt: "cafe" }],
        scenes: [
          {
            scene_id: "scene_01",
            location_id: "CAFE",
            situational_setup: "Sarah at cafe",
            shots: [
              {
                shot_id: "shot_01",
                camera: "CAM_master",
                target_duration_seconds: 4,
                dialogue: { speaker_id: "SARAH", text: "Hello" },
              },
            ],
          },
        ],
      };

      const estimate = estimateProduction(dummySequence, {
        variations: 1,
        imageModel: "nano-banana-2.1",
        resolution: "1K",
        videoModel: "ltx-2.3",
        videoType: "movie",
        batch: true,
      });

      // 6 images * $0.0168 = $0.1008 -> $0.101
      expect(estimate.phases.style.estimated_cost).toBeCloseTo(0.101, 3);
    });
  });

  describe("GateEngine", () => {
    it("should evaluate pre-phase gates and detect contract promises", async () => {
      const engine = new GateEngine(".");
      const dummySequence: any = {
        movie_id: "test_gates",
        promises: {
          aspect: "9:16",
          no_ots: true,
        },
        scenes: [
          {
            scene_id: "scene_01",
            location_id: "CAFE",
            situational_setup: "Sarah at cafe",
            shots: [],
          },
        ],
      };

      // Scene with violating OTS shot
      const binding: any = {
        archetype_id: "restaurant_2p_table",
        slots: {
          ACTOR_A: { character_id: "SARAH" },
        },
        shots: [{ shot_id: "shot_01", camera: "CAM_ots_a" }],
      };

      const results = await engine.runPrePhaseGates(
        dummySequence,
        "scene_01",
        binding,
        { videoType: "micro-drama" },
      );
      const noOtsGate = results.find((r) => r.gate_id === "no_ots_promise");
      expect(noOtsGate?.status).toBe("fail");
    });

    it("should check gate thresholds configurations", () => {
      const defaultT = getThresholds();
      expect(defaultT.min_actor_pixels).toBe(1200);

      const customT = getThresholds({ min_actor_pixels: 500 });
      expect(customT.min_actor_pixels).toBe(500);
    });
  });

  describe("PricingCatalog", () => {
    it("keeps pricing.json and fallback DEFAULT_PRICING aligned for gemini-llm and gemini-image", () => {
      const workspacePricing = loadPricing(".");
      const fallbackPricing = loadPricing(TEST_DIR);
      expect(fallbackPricing.providers["gemini-llm"]).toEqual(
        workspacePricing.providers["gemini-llm"],
      );
      expect(fallbackPricing.providers["gemini-image"]).toEqual(
        workspacePricing.providers["gemini-image"],
      );
    });

    it("computes exact per-image costs for all Gemini image models and raw model IDs without warnings", () => {
      const pricing = loadPricing(".");
      const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
      try {
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-3-1K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.0336, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-3-2K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.0504, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-3-4K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.113, 8);

        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-2.1-1K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.0336, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-2.1-2K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.0504, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-2.1-4K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.113, 8);

        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-2-lite-1K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.0336, 8);

        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-2-512",
            1,
            "image",
          ),
        ).toBeCloseTo(0.045, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-2-1K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.067, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-2-2K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.101, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-2-4K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.151, 8);

        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-pro-1K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.134, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-pro-2K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.134, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-pro-4K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.24, 8);

        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "nano-banana-1K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.039, 8);

        // Raw Gemini API model IDs fallback
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "gemini-nano-banana-3-2K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.0504, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "gemini-nano-banana-2.1-2K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.0504, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "gemini-3.1-flash-image-512",
            1,
            "image",
          ),
        ).toBeCloseTo(0.045, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "gemini-3.1-flash-lite-image-1K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.0336, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "gemini-3-pro-image-4K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.24, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-image",
            "gemini-2.5-flash-image-1K",
            1,
            "image",
          ),
        ).toBeCloseTo(0.039, 8);
        expect(warnSpy).not.toHaveBeenCalled();
      } finally {
        warnSpy.mockRestore();
      }
    });

    it("applies 50% Batch API discount when options.batch is true or provider is gemini-image-batch", () => {
      const pricing = loadPricing(".");
      expect(
        calculateActionCost(
          pricing,
          "gemini-image",
          "nano-banana-3-1K",
          1,
          "image",
          { batch: true },
        ),
      ).toBeCloseTo(0.0168, 8);
      expect(
        calculateActionCost(
          pricing,
          "gemini-image",
          "nano-banana-3-2K",
          1,
          "image",
          { batch: true },
        ),
      ).toBeCloseTo(0.0252, 8);
      expect(
        calculateActionCost(
          pricing,
          "gemini-image",
          "nano-banana-3-4K",
          1,
          "image",
          { batch: true },
        ),
      ).toBeCloseTo(0.0565, 8);
      expect(
        calculateActionCost(
          pricing,
          "gemini-image-batch",
          "nano-banana-3-1K",
          1,
          "image",
        ),
      ).toBeCloseTo(0.0168, 8);
      expect(
        calculateActionCost(
          pricing,
          "gemini-image",
          "nano-banana-2.1-1K",
          1,
          "image",
          { batch: true },
        ),
      ).toBeCloseTo(0.0168, 8);
      expect(
        calculateActionCost(
          pricing,
          "gemini-image",
          "nano-banana-2.1-2K",
          1,
          "image",
          { batch: true },
        ),
      ).toBeCloseTo(0.0252, 8);
      expect(
        calculateActionCost(
          pricing,
          "gemini-image",
          "nano-banana-2.1-4K",
          1,
          "image",
          { batch: true },
        ),
      ).toBeCloseTo(0.0565, 8);
      expect(
        calculateActionCost(
          pricing,
          "gemini-image-batch",
          "nano-banana-2.1-1K",
          1,
          "image",
        ),
      ).toBeCloseTo(0.0168, 8);
      expect(
        calculateActionCost(
          pricing,
          "gemini-image-batch",
          "nano-banana-2-1K",
          1,
          "image",
        ),
      ).toBeCloseTo(0.0335, 8);
    });

    it("computes exact per-1k token costs for Gemini 4 and legacy Flash models without warnings", () => {
      const pricing = loadPricing(".");
      const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
      try {
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-4-argon",
            1000,
            "llm_input",
          ),
        ).toBeCloseTo(0.004, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-4-argon",
            1000,
            "llm_output",
          ),
        ).toBeCloseTo(0.02, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-4-hydrogen",
            1000,
            "llm_input",
          ),
        ).toBeCloseTo(0.0015, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-4-hydrogen",
            1000,
            "llm_output",
          ),
        ).toBeCloseTo(0.0075, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-4-neon",
            1000,
            "llm_input",
          ),
        ).toBeCloseTo(0.003, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-4-neon",
            1000,
            "llm_output",
          ),
        ).toBeCloseTo(0.015, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-4-carbon",
            1000,
            "llm_input",
          ),
        ).toBeCloseTo(0.004, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-4-carbon",
            1000,
            "llm_output",
          ),
        ).toBeCloseTo(0.02, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-3.7-flash",
            1000,
            "llm_input",
          ),
        ).toBeCloseTo(7.5e-5, 10);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-3.7-flash",
            1000,
            "llm_output",
          ),
        ).toBeCloseTo(0.0003, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-3.5-flash-lite",
            1000,
            "llm_input",
          ),
        ).toBeCloseTo(0.0003, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-3.5-flash-lite",
            1000,
            "llm_output",
          ),
        ).toBeCloseTo(0.0025, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-helium",
            1000,
            "llm_input",
          ),
        ).toBeCloseTo(0.0015, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-helium",
            1000,
            "llm_output",
          ),
        ).toBeCloseTo(0.0075, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-3.8-flash",
            1000,
            "llm_input",
          ),
        ).toBeCloseTo(0.00075, 8);
        expect(
          calculateActionCost(
            pricing,
            "gemini-llm",
            "gemini-3.8-flash",
            1000,
            "llm_output",
          ),
        ).toBeCloseTo(0.00375, 8);
        expect(
          calculateActionCost(
            pricing,
            "ollama-llm",
            "qwen4:35b-a3b-q4_K_M",
            10000,
            "llm_input",
          ),
        ).toBe(0);
        expect(
          calculateActionCost(
            pricing,
            "ollama-llm",
            "qwen4:35b-a3b-q4_K_M",
            1000,
            "llm_output",
          ),
        ).toBe(0);
        expect(warnSpy).not.toHaveBeenCalled();
      } finally {
        warnSpy.mockRestore();
      }
    });

    it("applies 50% Flex discount and 95%/90% implicit cache discount for LLM tokens", () => {
      const pricing = loadPricing(".");
      // Gemini 4 Hydrogen: $1.50/1M input -> 50% Flex = $0.75/1M -> 1000 tokens = $0.00075
      expect(
        calculateActionCost(
          pricing,
          "gemini-llm",
          "gemini-4-hydrogen",
          1000,
          "llm_input",
          { flex: true },
        ),
      ).toBeCloseTo(0.00075, 8);
      // 10,000 input tokens on Gemini 4 Hydrogen with 8,000 cached (5% rate) = (2000*0.0015 + 8000*0.0015*0.05)/1000 = 0.0036; Flex 50% = 0.0018
      expect(
        calculateActionCost(
          pricing,
          "gemini-llm",
          "gemini-4-hydrogen",
          10000,
          "llm_input",
          {
            cachedTokens: 8000,
            flex: true,
          },
        ),
      ).toBeCloseTo(0.0018, 8);
      // Gemini Helium: $1.50/1M input -> 50% Flex = $0.75/1M -> 1000 tokens = $0.00075
      expect(
        calculateActionCost(
          pricing,
          "gemini-llm",
          "gemini-helium",
          1000,
          "llm_input",
          { flex: true },
        ),
      ).toBeCloseTo(0.00075, 8);
      // 10,000 input tokens on Gemini Helium with 8,000 cached (5% rate) = (2000*0.0015 + 8000*0.0015*0.05)/1000 = 0.0036
      expect(
        calculateActionCost(
          pricing,
          "gemini-llm",
          "gemini-helium",
          10000,
          "llm_input",
          { cachedTokens: 8000 },
        ),
      ).toBeCloseTo(0.0036, 8);
      // Gemini 3.5 Flash-Lite: 10% cached rate -> (2000*0.0003 + 8000*0.0003*0.10)/1000 = 0.00084
      expect(
        calculateActionCost(
          pricing,
          "gemini-llm",
          "gemini-3.5-flash-lite",
          10000,
          "llm_input",
          {
            cachedTokens: 8000,
          },
        ),
      ).toBeCloseTo(0.00084, 8);
    });

    it("records cached and thoughts tokens on TrackedLLMProvider reconcile and applies cached discount in LedgerWriter", async () => {
      const runCtx = new RunContext(TEST_DIR, ".");
      const mockLlmInner: any = {
        generateText: vi.fn(async () => "ok"),
        generateObject: vi.fn(async () => ({ ok: true })),
        getLastUsageMetadata: () => ({
          promptTokenCount: 10000,
          candidatesTokenCount: 200,
          thoughtsTokenCount: 300,
          cachedContentTokenCount: 8000,
        }),
      };

      const trackedLlm = new TrackedLLMProvider(
        mockLlmInner,
        runCtx,
        "gemini-llm",
        "gemini-helium",
      );
      await trackedLlm.generateText("prompt", "sys");

      // Also verify LedgerWriter.reconcile() applies cachedTokens when actual_cost is omitted
      runCtx.ledger.reconcile({
        run_id: runCtx.runId,
        phase: "block",
        provider: "gemini-llm",
        model: "gemini-helium",
        purpose: "direct_cached_reconcile",
        tokens: { input: 10000, output: 500, cached: 8000 },
      });

      const reconciles = fs
        .readFileSync(path.join(GOV_DIR, "ledger.jsonl"), "utf8")
        .trim()
        .split("\n")
        .map((line) => JSON.parse(line))
        .filter((e) => e.event_type === "reconcile");

      expect(reconciles).toHaveLength(2);
      // TrackedLLMProvider event: (2000*0.0015 + 8000*0.0015*0.05)/1000 + (500*0.0075)/1000 = 0.0036 + 0.00375 = 0.00735
      expect(reconciles[0].tokens).toEqual({
        input: 10000,
        output: 500,
        cached: 8000,
        thoughts: 300,
      });
      expect(reconciles[0].actual_cost).toBeCloseTo(0.00735, 8);
      // Direct LedgerWriter.reconcile() event with cached tokens
      expect(reconciles[1].tokens).toEqual({
        input: 10000,
        output: 500,
        cached: 8000,
      });
      expect(reconciles[1].actual_cost).toBeCloseTo(0.00735, 8);
    });
  });
});
