import { describe, expect, it, vi } from "vitest";
import {
  annotateSequenceForGeminiTts,
  hasGeminiInlineTags,
  heuristicGeminiDelivery,
  replacePauseTagsWithEllipsis,
  resolveGeminiDialogueDelivery,
  sanitizeGeminiTaggedText,
  stripGeminiInlineTags,
} from "../src/utils/gemini-tts-tagger";
import { supportsGeminiInlineDialogueTags } from "../src/types/video-model";

describe("gemini-tts-tagger", () => {
  it("preserves official Gemini 3.8 inline tags and strips unknown/Higgs tags", () => {
    const raw =
      "<|emotion:anger|>Wait... <short pause> <door slams> <Sigh> did you <throat-clearing> hear that?";
    const res = sanitizeGeminiTaggedText(
      "Wait... did you hear that?",
      raw,
    );
    expect(res.preserved).toBe(true);
    expect(res.text).toBe("Wait... <short pause> <sigh> did you <throat-clearing> hear that?");
    expect(stripGeminiInlineTags(res.text)).toBe("Wait... did you hear that?");
  });

  it("rejects LLM candidates that alter, add, or drop spoken words", () => {
    const drifted = sanitizeGeminiTaggedText(
      "An assessment can wait for daylight.",
      "<sigh> That assessment can wait until morning.",
      { emotion: "contentment", prosody: ["pause"] },
    );
    expect(drifted.preserved).toBe(false);
    expect(stripGeminiInlineTags(drifted.text)).toBe("An assessment can wait for daylight.");
  });

  it("maps compound shot emotions, voice_profile, and punctuation heuristically at $0", () => {
    const out = heuristicGeminiDelivery(
      {
        shot_id: "shot_004",
        shot_type: "MCU",
        visual_details: "Claire sets down her teacup.",
        target_duration_seconds: 4,
        dialogue: {
          speaker_id: "CLAIRE_EATON",
          text: "Wait... you really think that holds up?",
          emotion: "polite_cold",
        },
      } as any,
      {
        id: "CLAIRE_EATON",
        dna_prompt: "49-year-old woman",
        voice_ref_wav: "a.mp3",
        voice_profile: "Soft-spoken, measured, never raises her volume.",
      } as any,
    );

    expect(out.gemini_text).toContain("<short pause>");
    expect(out.gemini_style.toLowerCase()).toContain("polite");
    expect(out.gemini_style.toLowerCase()).toContain("cold");
  });

  it("supports auto (skips pre-tagged shots), llm (re-tags all), heuristic, and none modes", async () => {
    const makeSeq = () =>
      ({
        movie_id: "test_ep",
        metadata: { title: "Test", global_style: "Cinematic" },
        characters: [
          {
            id: "CLAIRE_EATON",
            dna_prompt: "woman",
            voice_ref_wav: "a.mp3",
            voice_profile: "Soft-spoken, precise.",
          },
        ],
        locations: [{ id: "room", location_prompt: "office" }],
        props: [],
        scenes: [
          {
            scene_id: "S001",
            location_id: "room",
            shots: [
              {
                shot_id: "shot_001",
                shot_type: "MCU",
                visual_details: "Claire looks up.",
                target_duration_seconds: 3,
                dialogue: {
                  speaker_id: "CLAIRE_EATON",
                  text: "Already tagged line.",
                  emotion: "calm",
                  gemini_text: "<breath> Already tagged line.",
                  gemini_style: "calm, poised",
                },
              },
              {
                shot_id: "shot_002",
                shot_type: "MCU",
                visual_details: "Claire exhales.",
                target_duration_seconds: 3,
                dialogue: {
                  speaker_id: "CLAIRE_EATON",
                  text: "Untagged line here.",
                  emotion: "impatient",
                },
              },
            ],
          },
        ],
      }) as any;

    const llmAuto = {
      generateObject: vi.fn().mockResolvedValue({
        lines: [
          {
            shot_id: "shot_002",
            gemini_text: "<exhales> Untagged line here.",
            gemini_style: "clipped, impatient",
          },
        ],
      }),
      generateText: vi.fn(),
      getLastUsageMetadata: vi.fn().mockReturnValue({ promptTokenCount: 200, candidatesTokenCount: 40 }),
    };

    const seqAuto = makeSeq();
    const resAuto = await annotateSequenceForGeminiTts(seqAuto, {
      mode: "auto",
      llmProvider: llmAuto as any,
    });
    expect(llmAuto.generateObject).toHaveBeenCalledTimes(1);
    const autoPrompt = llmAuto.generateObject.mock.calls[0][0] as string;
    expect(autoPrompt).not.toContain("shot_001");
    expect(autoPrompt).toContain("shot_002");
    expect(seqAuto.scenes[0].shots[0].dialogue.gemini_text).toBe("<breath> Already tagged line.");
    expect(seqAuto.scenes[0].shots[1].dialogue.gemini_text).toBe("<exhales> Untagged line here.");
    expect(resAuto.llmTaggedShots).toBe(1);
    expect(resAuto.costUsd).toBeGreaterThan(0);

    const llmForce = {
      generateObject: vi.fn().mockResolvedValue({
        lines: [
          { shot_id: "shot_001", gemini_text: "<sigh> Already tagged line.", gemini_style: "weary" },
          { shot_id: "shot_002", gemini_text: "<tsk> Untagged line here.", gemini_style: "sharp" },
        ],
      }),
      generateText: vi.fn(),
    };
    const seqLlm = makeSeq();
    const resLlm = await annotateSequenceForGeminiTts(seqLlm, {
      mode: "llm",
      llmProvider: llmForce as any,
    });
    expect(resLlm.llmTaggedShots).toBe(2);
    expect(seqLlm.scenes[0].shots[0].dialogue.gemini_text).toBe("<sigh> Already tagged line.");

    const seqNone = makeSeq();
    const resNone = await annotateSequenceForGeminiTts(seqNone, { mode: "none" });
    expect(resNone.costUsd).toBe(0);
    expect(seqNone.scenes[0].shots[0].dialogue.gemini_text).toBe("Already tagged line.");
    expect(seqNone.scenes[0].shots[0].dialogue.gemini_style).toBe("");
  });

  it("gates inline tags strictly to Gemini Omni and LTX 2.5", () => {
    expect(supportsGeminiInlineDialogueTags("ltx-2.5")).toBe(true);
    expect(supportsGeminiInlineDialogueTags("gemini-omni-1.2-flash")).toBe(true);
    expect(supportsGeminiInlineDialogueTags("gemini-omni-1.1-flash")).toBe(true);
    expect(supportsGeminiInlineDialogueTags("gemini-omni-flash-preview")).toBe(true);
    expect(supportsGeminiInlineDialogueTags("ltx-2.3")).toBe(false);
    expect(supportsGeminiInlineDialogueTags("veo-3.1-fast")).toBe(false);
    expect(supportsGeminiInlineDialogueTags("minimax-h3")).toBe(false);
    expect(supportsGeminiInlineDialogueTags("seedance-2.0")).toBe(false);
    expect(supportsGeminiInlineDialogueTags(undefined)).toBe(false);
  });

  it("resolves inline tags vs stripped text, filters allowlist, and falls back on malformed LLM output", async () => {
    expect(hasGeminiInlineTags("Wait... <short pause> no.")).toBe(true);
    expect(hasGeminiInlineTags("Wait... <door slams> no.")).toBe(false);

    const inlineRes = resolveGeminiDialogueDelivery(
      {
        text: "Wait... did you hear that?",
        gemini_text: "Wait... <short pause> <door slams> <SIGH> did you hear that?",
        gemini_style: "  hushed, nervous  ",
      },
      { useInlineTags: true },
    );
    expect(inlineRes.text).toBe("Wait... <short pause> <sigh> did you hear that?");
    expect(inlineRes.style).toBe("hushed, nervous");
    expect(inlineRes.hasInlineTags).toBe(true);

    const driftedRes = resolveGeminiDialogueDelivery(
      {
        text: "Keep the file closed.",
        gemini_text: "<sigh> Keep that ledger locked.",
        audio_controls: { emotion: "anger", prosody: ["long_pause"] },
      },
      { useInlineTags: true },
    );
    expect(driftedRes.text).toContain("Keep the file closed.");
    expect(driftedRes.text).toContain("<long pause>");
    expect(driftedRes.style).toBeTruthy();

    const plainRes = resolveGeminiDialogueDelivery(
      {
        text: "Wait... <sigh> no.",
        gemini_text: "Wait... <short pause> <sigh> no.",
        gemini_style: "weary",
      },
      { useInlineTags: false },
    );
    expect(plainRes).toEqual({ text: "Wait... no.", style: "", hasInlineTags: false });

    const seq = {
      movie_id: "malformed_llm",
      metadata: { title: "Test", global_style: "Noir" },
      characters: [{ id: "A", dna_prompt: "woman", voice_ref_wav: "a.wav" }],
      locations: [{ id: "R", location_prompt: "room" }],
      props: [],
      scenes: [
        {
          scene_id: "S1",
          location_id: "R",
          shots: [
            {
              shot_id: "shot_001",
              shot_type: "MCU",
              visual_details: "A speaks.",
              target_duration_seconds: 3,
              dialogue: {
                speaker_id: "A",
                text: "Wait... stop right there before you leave the room.",
                emotion: "impatient",
              },
            },
          ],
        },
      ],
    } as any;
    const undefinedLlm = {
      generateObject: vi.fn().mockResolvedValue(undefined),
      generateText: vi.fn(),
    };
    const res = await annotateSequenceForGeminiTts(seq, {
      mode: "llm",
      llmProvider: undefinedLlm as any,
    });
    expect(res.heuristicTaggedShots).toBe(1);
    expect(seq.scenes[0].shots[0].dialogue.gemini_text).toContain("<short pause>");
  });

  it("replaces pause tags with ellipses for LTX 2.5 while preserving vocal bursts and Gemini Omni pause tags", () => {
    expect(replacePauseTagsWithEllipsis("Wait. <short pause> No.")).toBe("Wait... No.");
    expect(replacePauseTagsWithEllipsis("Wait; <short pause> no.")).toBe("Wait... no.");
    expect(replacePauseTagsWithEllipsis("Wait... <short pause> no.")).toBe("Wait... no.");
    expect(replacePauseTagsWithEllipsis("Really? <short pause> Fine.")).toBe("Really? ... Fine.");
    expect(replacePauseTagsWithEllipsis("I found <short pause> the ledger.")).toBe("I found... the ledger.");
    expect(replacePauseTagsWithEllipsis("<short pause> Well.")).toBe("... Well.");
    expect(replacePauseTagsWithEllipsis("I see. <long pause>")).toBe("I see...");
    expect(replacePauseTagsWithEllipsis("<sigh> Wait. <short pause> <chuckle> Fine.")).toBe(
      "<sigh> Wait... <chuckle> Fine.",
    );

    const dialogue = {
      text: "Wait. You knew all along.",
      gemini_text: "<sigh> Wait. <short pause> You knew <long pause> all along.",
      gemini_style: "weary, measured",
    };

    const ltxRes = resolveGeminiDialogueDelivery(dialogue, {
      useInlineTags: true,
      videoModel: "ltx-2.5",
    });
    expect(ltxRes.text).toBe("<sigh> Wait... You knew... all along.");
    expect(ltxRes.text).not.toContain("<short pause>");
    expect(ltxRes.text).not.toContain("<long pause>");
    expect(ltxRes.hasInlineTags).toBe(true);

    const omniRes = resolveGeminiDialogueDelivery(dialogue, {
      useInlineTags: true,
      videoModel: "gemini-omni-1.2-flash",
    });
    expect(omniRes.text).toBe("<sigh> Wait. <short pause> You knew <long pause> all along.");
  });
});
