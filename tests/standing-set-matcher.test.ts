import { describe, it, expect, vi, beforeEach } from "vitest";
import { GoogleGenAI } from "@google/genai";
import { StandingSetMatcher } from "../src/pipelines/blender3d/StandingSetMatcher";
import { StandingSetCatalog, StandingSetEntry, computeSetReadinessTier } from "../src/pipelines/blender3d/StandingSetCatalog";
import { GeminiLLMProvider } from "../src/pipeline/providers/gemini-llm-provider";

vi.mock("@google/genai");

function makeSet(set_id: string, zones: string[]): StandingSetEntry {
  return {
    set_id,
    summary: `${set_id} summary`,
    description: `${set_id} description`,
    dimensions_m: [6, 5, 3],
    action_zones: zones.map((name) => ({ name, archetype_tags: ["dialogue"] })),
    wall_features: { north: "window" },
    keywords: [set_id],
    lighting_style: "natural",
    compatible_archetypes: ["restaurant_2p_table"],
  };
}

describe("StandingSetMatcher (Decision 1 routing)", () => {
  const mockDecisionsCreate = vi.fn();
  const mockGenerateObject = vi.fn();

  let catalog: StandingSetCatalog;
  let llmProvider: GeminiLLMProvider;

  beforeEach(() => {
    vi.clearAllMocks();
    (GoogleGenAI as any).mockImplementation(function () {
      return {
        decisions: { create: mockDecisionsCreate },
      };
    });
    const sets = [
      makeSet("diner_booth", ["booth_seat_N"]),
      makeSet("office_suite", ["desk_host", "sofa_corner"]),
    ];
    catalog = {
      isLoaded: () => true,
      getAllSets: () => sets,
      getSet: (id: string) => sets.find((s) => s.set_id === id),
      getSummary: () => "diner_booth, office_suite",
    } as unknown as StandingSetCatalog;

    llmProvider = {
      apiKey: "test-key",
      generateObject: mockGenerateObject,
    } as unknown as GeminiLLMProvider;
  });

  it("picks standing set in 1 call when matched set has a single action zone", async () => {
    mockDecisionsCreate.mockResolvedValueOnce({
      answers: {
        has_matching_set: { type: "noul", noul: 0.94, confidence: 0.94 },
        best_set_id: {
          type: "choice",
          choice: "diner_booth",
          probabilities: { diner_booth: 0.92, office_suite: 0.08 },
          confidence: 0.92,
        },
      },
    });

    const matcher = new StandingSetMatcher(llmProvider, catalog);
    const match = await matcher.matchScene("Corner diner", "Two friends eat breakfast");

    expect(mockDecisionsCreate).toHaveBeenCalledTimes(1);
    expect(mockGenerateObject).not.toHaveBeenCalled();
    expect(match).toEqual(
      expect.objectContaining({
        set_id: "diner_booth",
        confidence: 0.92,
        alignment_zone: "booth_seat_N",
      }),
    );
  });

  it("runs a second choice call for alignment_zone when matched set has >= 2 zones", async () => {
    mockDecisionsCreate
      .mockResolvedValueOnce({
        answers: {
          has_matching_set: { type: "noul", noul: 0.91, confidence: 0.91 },
          best_set_id: {
            type: "choice",
            choice: "office_suite",
            probabilities: { office_suite: 0.88, diner_booth: 0.12 },
            confidence: 0.88,
          },
        },
      })
      .mockResolvedValueOnce({
        answers: {
          alignment_zone: {
            type: "choice",
            choice: "sofa_corner",
            probabilities: { sofa_corner: 0.81, desk_host: 0.19 },
            confidence: 0.81,
          },
        },
      });

    const matcher = new StandingSetMatcher(llmProvider, catalog);
    const match = await matcher.matchScene(
      "Executive office",
      "Sitting casually on the lounge sofa",
      "living_room_couch_2p_adjacent",
    );

    expect(mockDecisionsCreate).toHaveBeenCalledTimes(2);
    expect(mockGenerateObject).not.toHaveBeenCalled();
    expect(match?.set_id).toBe("office_suite");
    expect(match?.alignment_zone).toBe("sofa_corner");
  });

  it("returns null when has_matching_set or choice confidence is below 0.6", async () => {
    mockDecisionsCreate.mockResolvedValueOnce({
      answers: {
        has_matching_set: { type: "noul", noul: 0.25, confidence: 0.75 },
        best_set_id: {
          type: "choice",
          choice: "office_suite",
          probabilities: { office_suite: 0.55, diner_booth: 0.45 },
          confidence: 0.55,
        },
      },
    });

    const matcher = new StandingSetMatcher(llmProvider, catalog);
    const match = await matcher.matchScene("Lunar crater rooftop", "Spacewalk");

    expect(match).toBeNull();
    expect(mockGenerateObject).not.toHaveBeenCalled();
  });

  it("falls back to GeminiLLMProvider.generateObject when Decision call throws", async () => {
    mockDecisionsCreate.mockRejectedValueOnce(new Error("400 INVALID_ARGUMENT"));
    mockGenerateObject.mockResolvedValueOnce({
      set_id: "diner_booth",
      confidence: 0.85,
      rationale: "LLM fallback",
      alignment_zone: "booth_seat_N",
    });

    const matcher = new StandingSetMatcher(llmProvider, catalog);
    const match = await matcher.matchScene("Diner", "Coffee talk");

    expect(mockGenerateObject).toHaveBeenCalledTimes(1);
    expect(match?.set_id).toBe("diner_booth");
  });

  it("computes readiness tiers and passes tier metadata + preference in Decision criteria", async () => {
    const legacySet = makeSet("tavern", ["bar_seat"]);
    const modernSet: StandingSetEntry = {
      ...makeSet("the_precinct_tap_tavern", ["bar_seat"]),
      blend_path: "blender/sets/the_precinct_tap_tavern.blend",
      cameras: [{ name: "CAM_bar_seat_CU", type: "CU", use_for: ["isolation"], lens_mm: 65 }],
      camera_backdrops: {
        CAM_bar_seat_CU: {
          background_wall: "North",
          visible_features: ["bar_mirror"],
          has_window: false,
          has_exterior_view: false,
          primary_lighting: "warm",
        },
      },
      action_zones: [{ name: "bar_seat", archetype_tags: ["seated_at_bar"], location: [0, 0, 0], facing_deg: 0, chair_object: "Stool" }],
      dynamic_props: [{ prop_id: "GLASS" }],
    };
    const refinalizedSet: StandingSetEntry = {
      ...modernSet,
      set_id: "diner_refinalized",
      refinalized_from_legacy: true,
    };

    expect(computeSetReadinessTier(legacySet).readiness_tier).toBe("legacy_procedural");
    expect(computeSetReadinessTier(modernSet).readiness_tier).toBe("modern");
    expect(computeSetReadinessTier(refinalizedSet).readiness_tier).toBe("early_overlord");

    const normedSets = [legacySet, modernSet].map((s) => ({ ...s, ...computeSetReadinessTier(s) }));
    const tieredCatalog = {
      isLoaded: () => true,
      getAllSets: () => normedSets,
      getSet: (id: string) => normedSets.find((s) => s.set_id === id),
      getSummary: () => "summary",
    } as unknown as StandingSetCatalog;

    mockDecisionsCreate.mockResolvedValueOnce({
      answers: {
        has_matching_set: { type: "noul", noul: 0.95, confidence: 0.95 },
        best_set_id: {
          type: "choice",
          choice: "the_precinct_tap_tavern",
          probabilities: { the_precinct_tap_tavern: 0.91, tavern: 0.09 },
          confidence: 0.91,
        },
      },
    });

    const matcher = new StandingSetMatcher(llmProvider, tieredCatalog);
    const match = await matcher.matchScene("Neighborhood cop bar", "Two detectives argue at the bar");

    expect(match?.set_id).toBe("the_precinct_tap_tavern");
    const callArg = mockDecisionsCreate.mock.calls[0][0];
    const bestSetQuestion = callArg.questions.best_set_id;
    expect(bestSetQuestion.instructions).toContain("tier=modern");
    expect(bestSetQuestion.criteria.the_precinct_tap_tavern).toContain("tier=modern");
    expect(bestSetQuestion.criteria.tavern).toContain("tier=legacy_procedural");
  });
});
