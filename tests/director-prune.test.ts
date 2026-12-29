import { describe, expect, it } from "vitest";
import { pruneSequence } from "../src/pipeline/director/blender-stage";

function buildFixture() {
  const sequence = {
    movie_id: "prune_test",
    metadata: { title: "Prune Test", global_style: "Cinematic" },
    characters: [
      { id: "CLAIRE", dna_prompt: "woman", voice_ref_wav: "a.mp3" },
    ],
    locations: [{ id: "room", location_prompt: "office" }],
    props: [{ id: "VIAL", prompt: "amber vial" }],
    scenes: [
      {
        scene_id: "scene_01",
        location_id: "room",
        shots: [
          {
            shot_id: "shot_001",
            shot_type: "WS",
            visual_details: "Opening establishing shot.",
            target_duration_seconds: 3,
            director_priority: "should",
          },
          {
            shot_id: "shot_002",
            shot_type: "MCU",
            visual_details: "Dialogue shot tagged should.",
            target_duration_seconds: 3,
            director_priority: "should",
            dialogue: { speaker_id: "CLAIRE", text: "Keep this line." },
          },
          {
            shot_id: "shot_003",
            shot_type: "MS",
            visual_details: "Silent must beat.",
            target_duration_seconds: 2.5,
            director_priority: "must",
          },
          {
            shot_id: "shot_004",
            shot_type: "MWS",
            visual_details: "Silent should filler.",
            target_duration_seconds: 5,
            director_priority: "should",
          },
          {
            shot_id: "shot_005",
            shot_type: "CU",
            visual_details: "Silent could cutaway.",
            target_duration_seconds: 2,
            director_priority: "could",
          },
          {
            shot_id: "shot_006",
            shot_type: "INSERT",
            subject: "VIAL",
            visual_details: "First insert of vial.",
            target_duration_seconds: 2,
            director_priority: "must",
          },
          {
            shot_id: "shot_007",
            shot_type: "CU",
            subject: "VIAL",
            visual_details: "Duplicate manifest CAM_Insert_ shot of vial.",
            target_duration_seconds: 2,
            director_priority: "must",
          },
        ],
      },
    ],
  } as any;

  const manifest = {
    movie_id: "prune_test",
    scene_id: "scene_01",
    blend_file: "test.blend",
    render_engine: "CYCLES",
    resolution: [1920, 1080],
    shots: sequence.scenes[0].shots.map((sh: any, i: number) => ({
      shot_id: sh.shot_id,
      marker_name: sh.shot_id,
      marker_frame: i * 10 + 1,
      camera_name: sh.shot_id === "shot_007" ? "CAM_Insert_VIAL" : `CAM_${sh.shot_id}`,
      beauty_path: `shots/${sh.shot_id}/beauty.png`,
      depth_path: `shots/${sh.shot_id}/depth.png`,
      metadata_path: `shots/${sh.shot_id}/metadata.json`,
    })),
  } as any;

  return { sequence, manifest };
}

describe("pruneSequence", () => {
  it("keeps opening shot, dialogue shots, and must shots while removing silent should/could and duplicate CAM_Insert_ shots", () => {
    const { sequence, manifest } = buildFixture();
    const res = pruneSequence({ options: {} } as any, sequence, manifest, {
      minPriority: "must",
    });

    const kept = res.sequence.scenes[0].shots.map((s) => s.shot_id);
    expect(kept).toEqual(["shot_001", "shot_002", "shot_003", "shot_006"]);
    expect(res.removedShotIds).toEqual(["shot_004", "shot_005", "shot_007"]);
    expect(res.manifest?.shots.map((s) => s.shot_id)).toEqual(kept);
  });

  it("keeps must and should shots and removes only could shots under --priority should", () => {
    const { sequence, manifest } = buildFixture();
    const res = pruneSequence({ options: {} } as any, sequence, manifest, {
      minPriority: "should",
    });

    const kept = res.sequence.scenes[0].shots.map((s) => s.shot_id);
    expect(kept).toEqual(["shot_001", "shot_002", "shot_003", "shot_004", "shot_006"]);
    expect(res.removedShotIds).toEqual(["shot_005", "shot_007"]);
  });

  it("deduplicates non-dialogue prop inserts even under --priority all", () => {
    const { sequence, manifest } = buildFixture();
    const res = pruneSequence({ options: {} } as any, sequence, manifest, {
      minPriority: "all",
    });

    const kept = res.sequence.scenes[0].shots.map((s) => s.shot_id);
    expect(kept).toEqual([
      "shot_001",
      "shot_002",
      "shot_003",
      "shot_004",
      "shot_005",
      "shot_006",
    ]);
    expect(res.removedShotIds).toEqual(["shot_007"]);
  });
});
