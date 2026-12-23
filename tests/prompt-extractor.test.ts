import { describe, test, expect } from "vitest";
import { buildStylePrompt, buildVideoPrompt, buildMannequinStepPrompts } from "../src/utils/prompt-extractor";
import { MovieSequence, MovieScene, MovieShot } from "../schemas/movie-document";

describe("prompt-extractor", () => {
  const dummySequence: MovieSequence = {
    movie_id: "test_movie",
    metadata: {
      title: "Test Movie",
      global_style: "Cinematic Muted Tones"
    },
    characters: [
      { id: "ALICE", dna_prompt: "Young woman with brown hair", voice_ref_wav: "voices/alice.wav" }
    ],
    scenes: []
  };

  const dummyScene: MovieScene = {
    scene_id: "scene_01",
    location_id: "office",
    shots: []
  };

  const dummyShot: MovieShot = {
    shot_id: "shot_01",
    visual_details: "Alice sitting at a desk reading a document",
    camera: {
      shot_type: "Medium Shot",
      focal_length_mm: 50,
      aperture: "f/2.8",
      camera_movement: "Static",
      angle: "Eye Level"
    },
    blocking_anchor: "desk",
    target_duration_seconds: 4
  };

  test("buildStylePrompt returns a non-empty formatted prompt", () => {
    const prompt = buildStylePrompt(dummyShot, dummyScene, dummySequence);
    expect(prompt).toContain("Test Movie");
    expect(prompt).toContain("Cinematic Muted Tones");
    expect(prompt).toContain("Alice sitting at a desk reading a document");
    expect(prompt).toContain("Medium Shot, 50mm, f/2.8");
  });

  test("buildVideoPrompt returns formatted sections for video generation", () => {
    const prompt = buildVideoPrompt(dummyShot, dummyScene, dummySequence);
    expect(prompt).toContain("[INSTRUCTIONS]");
    expect(prompt).toContain("[SHOT_DELTA] Static. Alice sitting at a desk reading a document");
    expect(prompt).toContain("[HANDS & ACTIONS PROTECTION]");
  });

  test("buildVideoPrompt explicitly states no spoken audio when shot has no dialogue", () => {
    const prompt = buildVideoPrompt(dummyShot, dummyScene, dummySequence);
    expect(prompt).toContain("[AUDIO]");
    expect(prompt).toContain("No dialogue. There is no spoken audio in this shot.");
  });

  test("buildVideoPrompt includes dialogue lines and strict pacing requirements when dialogue is present", () => {
    const shotWithDialogue: MovieShot = {
      ...dummyShot,
      dialogue: {
        speaker_id: "ALICE",
        text: "The package has arrived.",
        emotion: "suspicious"
      }
    };
    const prompt = buildVideoPrompt(shotWithDialogue, dummyScene, dummySequence);
    expect(prompt).toContain("[AUDIO]");
    expect(prompt).toContain('ALICE says: "The package has arrived."');
    expect(prompt).toContain("STRICT REQUIREMENT: The dialogue must be spoken at a natural pace.");
  });

  test("buildVideoPrompt prepends MiniMax-H3 reference picture alignment header when videoModel is minimax-h3", () => {
    const prompt = buildVideoPrompt(dummyShot, dummyScene, dummySequence, undefined, { videoModel: "minimax-h3" });
    expect(prompt).toContain("How the reference pictures align with the target video — Picture 1 aligns with the 0.00-second mark of the target video; Picture 2 aligns with the 4.00-second mark of the target video.");
  });

  test("buildVideoPrompt configures start and end frame anchor instructions when videoModel is ltx-2.5", () => {
    const prompt = buildVideoPrompt(dummyShot, dummyScene, dummySequence, undefined, { videoModel: "ltx-2.5" });
    expect(prompt).toContain("Use the provided start image as the first frame and the provided end image as the final frame anchor.");
  });

  test("buildMannequinStepPrompts includes camera depth of field instruction in strict requirements", () => {
    const shotMeta = {
      characters_in_frame: [
        { character_id: "ALICE", mannequin_color: "green", posture: "standing", role_in_shot: "subject" }
      ]
    };
    const steps = buildMannequinStepPrompts(dummyShot, dummyScene, dummySequence, shotMeta);
    expect(steps.length).toBeGreaterThan(0);
    const step1 = steps[0];
    expect(step1.prompt).toContain("Maintain the camera depth of field from image_1 (determine which characters are blurred and maintain that in the generated image).");
  });

  test("buildMannequinStepPrompts orders Photorealism pass before Location Continuity pass and sets Image 1 as target shot and Image 2 as look reference", () => {
    const shotMeta = {
      characters_in_frame: [
        { character_id: "ALICE", mannequin_color: "green", posture: "standing", role_in_shot: "subject" }
      ]
    };
    const steps = buildMannequinStepPrompts(dummyShot, dummyScene, dummySequence, shotMeta, "location_ref_realistic.png");
    expect(steps.length).toBe(3);
    // Step 1: Character Replacement
    expect(steps[0].title).toBe("Step 1: Replace GREEN Figure with ALICE");
    // Step 2: Photorealism Pass
    expect(steps[1].title).toBe("Step 2: Photorealism & Material Upgrade Pass");
    expect(steps[1].inputImages).toEqual(["Image 1: Output from Step 1"]);
    // Step 3: Location Continuity Pass
    expect(steps[2].title).toBe("Step 3: Location Continuity & World Alignment Pass");
    expect(steps[2].inputImages).toEqual(["Image 1: Output from Step 2", "Image 2: location_ref_realistic.png"]);
    expect(steps[2].prompt).toContain("Edit Image 1. Image 1 is the final shot");
    expect(steps[2].prompt).toContain("Image 2 is a look reference only — a swatch for surface qualities");
    expect(steps[2].prompt).toContain("Keep ALICE standing in position, in their exact current positions, poses, likenesses, and wardrobe.");
  });
});
