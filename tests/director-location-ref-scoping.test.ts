import { describe, it, expect, vi, beforeEach } from "vitest";
import fs from "node:fs/promises";
import {
  DirectorOrchestrator,
  resolveLocationRefStylePolicy,
} from "../src/pipeline/director-orchestrator";
import { MannequinEditor } from "../src/pipeline/mannequin-editor";

vi.mock("node:fs/promises");

const multiSetSequence = {
  movie_id: "movie-locref-scope",
  metadata: { title: "Test", global_style: "Noir" },
  characters: [],
  locations: [],
  props: [],
  scenes: [
    {
      scene_id: "scene_01",
      location_id: "LOC_1",
      standing_set_id: "municipal_police_briefing_room",
      synopsis: "Briefing room",
      shots: [
        { shot_id: "shot_001", camera_movement: "static", target_duration_seconds: 3.0 },
        { shot_id: "shot_036", camera_movement: "static", target_duration_seconds: 3.0 },
      ],
    },
    {
      scene_id: "scene_02",
      location_id: "LOC_2",
      standing_set_id: "municipal_records_archive",
      synopsis: "Records archive",
      shots: [
        { shot_id: "shot_012", camera_movement: "static", target_duration_seconds: 3.0 },
        { shot_id: "shot_026", camera_movement: "static", target_duration_seconds: 3.0 },
      ],
    },
    {
      scene_id: "scene_03",
      location_id: "LOC_3",
      standing_set_id: "subterranean_archival_media_lab",
      synopsis: "Media lab",
      shots: [
        { shot_id: "shot_053", camera_movement: "static", target_duration_seconds: 3.0 },
      ],
    },
  ],
} as any;

const multiSetManifest = {
  movie_id: "movie-locref-scope",
  scene_id: "scene_01",
  blend_file: "test.blend",
  location_ref_paths: {
    municipal_police_briefing_room: "location_ref_municipal_police_briefing_room.png",
    municipal_records_archive: "location_ref_municipal_records_archive.png",
    subterranean_archival_media_lab: "location_ref_subterranean_archival_media_lab.png",
  },
  shots: [
    {
      shot_id: "shot_001",
      set_id: "municipal_police_briefing_room",
      marker_name: "F_01",
      marker_frame: 1,
      camera_name: "CAM_1",
      beauty_path: "shots/shot_001/beauty.png",
      depth_path: "shots/shot_001/depth.png",
      metadata_path: "shots/shot_001/metadata.json",
    },
    {
      shot_id: "shot_012",
      set_id: "municipal_records_archive",
      marker_name: "F_11",
      marker_frame: 11,
      camera_name: "CAM_2",
      beauty_path: "shots/shot_012/beauty.png",
      depth_path: "shots/shot_012/depth.png",
      metadata_path: "shots/shot_012/metadata.json",
    },
    {
      shot_id: "shot_053",
      set_id: "subterranean_archival_media_lab",
      marker_name: "F_21",
      marker_frame: 21,
      camera_name: "CAM_3",
      beauty_path: "shots/shot_053/beauty.png",
      depth_path: "shots/shot_053/depth.png",
      metadata_path: "shots/shot_053/metadata.json",
    },
  ],
} as any;

describe("resolveLocationRefStylePolicy", () => {
  it("regenerates all sets on full-movie forceRender without shot filter", () => {
    const policy = resolveLocationRefStylePolicy(
      multiSetSequence,
      multiSetManifest,
      undefined,
      true,
    );
    expect(policy.forceRegenerateLocationRefs).toBe(true);
    expect(policy.requiredSetIds).toBeNull();
  });

  it("reuses cached location refs and scopes to the matched set on single-shot --force-render", () => {
    const policy = resolveLocationRefStylePolicy(
      multiSetSequence,
      multiSetManifest,
      "shot_053",
      true,
    );
    expect(policy.forceRegenerateLocationRefs).toBe(false);
    expect(policy.requiredSetIds).toEqual(
      new Set(["subterranean_archival_media_lab"]),
    );
  });

  it("scopes to multiple standing sets when comma-separated --shots are provided", () => {
    const policy = resolveLocationRefStylePolicy(
      multiSetSequence,
      multiSetManifest,
      "shot_012,shot_053",
      true,
    );
    expect(policy.forceRegenerateLocationRefs).toBe(false);
    expect(policy.requiredSetIds).toEqual(
      new Set(["municipal_records_archive", "subterranean_archival_media_lab"]),
    );
  });

  it("resolves requiredSetIds from manifest shots when scenes omit standing_set_id", () => {
    const untaggedScenes = {
      scenes: [{ shots: [{ shot_id: "shot_053" }] }],
    } as any;
    const policy = resolveLocationRefStylePolicy(
      untaggedScenes,
      multiSetManifest,
      "shot_053",
      true,
    );
    expect(policy.forceRegenerateLocationRefs).toBe(false);
    expect(policy.requiredSetIds).toEqual(
      new Set(["subterranean_archival_media_lab"]),
    );
  });

  it("returns null requiredSetIds and disables forced regeneration on untagged single-set shot runs", () => {
    const singleSeq = {
      scenes: [{ shots: [{ shot_id: "shot_001" }] }],
    } as any;
    const singleManifest = {
      shots: [{ shot_id: "shot_001" }],
    } as any;
    const policy = resolveLocationRefStylePolicy(
      singleSeq,
      singleManifest,
      "shot_001",
      true,
    );
    expect(policy.forceRegenerateLocationRefs).toBe(false);
    expect(policy.requiredSetIds).toBeNull();
  });
});

describe("DirectorOrchestrator.generateStyle location reference scoping", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.clearAllMocks();
  });

  const makeOrchestrator = (forceRender: boolean) => {
    const mockLLM = { apiKey: "test", generateText: vi.fn(), generateObject: vi.fn() };
    const mockImg = { editImage: vi.fn() };
    return new DirectorOrchestrator(
      mockLLM as any,
      mockImg as any,
      undefined,
      undefined,
      {
        outputDir: "/tmp/test_locref_scoping",
        movieId: "movie-locref-scope",
        forceRender,
        qaEnabled: false,
      },
    );
  };

  it("reuses cached location_ref_realistic_<set_id>.png even with --force-render when --shots is set", async () => {
    const orch = makeOrchestrator(true);
    const refineSpy = vi
      .spyOn(MannequinEditor.prototype, "refineRealism")
      .mockResolvedValue(Buffer.from("styled_shot_or_ref"));
    vi.spyOn(MannequinEditor.prototype, "editShot").mockResolvedValue(
      Buffer.from("styled_shot"),
    );

    (fs.readFile as any).mockImplementation((filePath: string) => {
      const p = String(filePath);
      if (p.endsWith("metadata.json")) return Promise.resolve("{}");
      return Promise.resolve(Buffer.from("cached_or_raw_buf"));
    });
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    const clonedManifest = JSON.parse(JSON.stringify(multiSetManifest));
    await orch.generateStyle(multiSetSequence, clonedManifest, {
      shotId: "shot_053",
      forceRender: true,
    });

    // Only called during shot_053 styling (single-frame realism pass), NOT for any location_ref_realistic_*
    const locRefCalls = refineSpy.mock.calls.filter(
      (args) => String(args[1]?.outputFilename || "").startsWith("location_ref_realistic"),
    );
    expect(locRefCalls).toHaveLength(0);
  });

  it("generates missing master location ref ONLY for the set needed by --shots", async () => {
    const orch = makeOrchestrator(true);
    const refineSpy = vi
      .spyOn(MannequinEditor.prototype, "refineRealism")
      .mockResolvedValue(Buffer.from("refined_buf"));
    vi.spyOn(MannequinEditor.prototype, "editShot").mockResolvedValue(
      Buffer.from("styled_shot"),
    );

    (fs.readFile as any).mockImplementation((filePath: string) => {
      const p = String(filePath);
      if (p.includes("location_ref_realistic_")) {
        return Promise.reject(new Error("ENOENT"));
      }
      if (p.endsWith("metadata.json")) return Promise.resolve("{}");
      return Promise.resolve(Buffer.from("raw_buf"));
    });
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    const clonedManifest = JSON.parse(JSON.stringify(multiSetManifest));
    await orch.generateStyle(multiSetSequence, clonedManifest, {
      shotId: "shot_053",
      forceRender: true,
    });

    const locRefFiles = refineSpy.mock.calls
      .map((args) => String(args[1]?.outputFilename || ""))
      .filter((name) => name.startsWith("location_ref_realistic"));
    expect(locRefFiles).toEqual([
      "location_ref_realistic_subterranean_archival_media_lab.png",
    ]);
  });
});
