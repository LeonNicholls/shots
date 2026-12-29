import { describe, expect, it, vi } from "vitest";
import {
  assignGeminiVoices,
  estimateGeminiTtsCostUsd,
  GeminiTtsProvider,
  getWavDurationSeconds,
} from "../src/pipeline/providers/gemini-tts-provider";

function buildMockWav(durationSec: number, sampleRate = 24000, channels = 1): Buffer {
  const bytesPerSample = 2;
  const dataSize = Math.round(durationSec * sampleRate * channels * bytesPerSample);
  const buf = Buffer.alloc(44 + dataSize);
  buf.write("RIFF", 0, "ascii");
  buf.writeUInt32LE(36 + dataSize, 4);
  buf.write("WAVE", 8, "ascii");
  buf.write("fmt ", 12, "ascii");
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20); // PCM
  buf.writeUInt16LE(channels, 22);
  buf.writeUInt32LE(sampleRate, 24);
  buf.writeUInt32LE(sampleRate * channels * bytesPerSample, 28);
  buf.writeUInt16LE(channels * bytesPerSample, 32);
  buf.writeUInt16LE(16, 34);
  buf.write("data", 36, "ascii");
  buf.writeUInt32LE(dataSize, 40);
  return buf;
}

describe("GeminiTtsProvider", () => {
  it("builds Interactions API request payload with speech_metadata.style only when non-empty", () => {
    const provider = new GeminiTtsProvider({ client: { interactions: { create: vi.fn() } } });

    const withStyle = provider.buildRequest(
      "Wait... <short pause> <|emotion:anger|>did you hear that?",
      "en-us-assistant-13",
      "whispered urgently",
      "gemini-3.8-flash-tts",
    );
    expect(withStyle).toEqual({
      model: "gemini-3.8-flash-tts",
      store: false,
      input: [
        {
          type: "user_input",
          content: [
            {
              type: "text",
              text: "Wait... <short pause> did you hear that?",
              annotations: [{ type: "speech_metadata", style: "whispered urgently" }],
            },
          ],
        },
      ],
      response_format: { type: "audio" },
      generation_config: { speech_config: [{ voice: "en-us-assistant-13" }] },
    });

    const withoutStyle = provider.buildRequest("Plain line.", "Kore", "   ");
    const contentBlock = ((withoutStyle.input as any[])[0].content as any[])[0];
    expect(contentBlock.annotations).toBeUndefined();
  });

  it("extracts base64 WAV from output_audio and steps[] fallback and computes cost", async () => {
    const wav = buildMockWav(2.0);
    const b64 = wav.toString("base64");
    const createMock = vi
      .fn()
      .mockResolvedValueOnce({
        output_audio: { data: b64 },
        usage: {
          input_tokens_by_modality: [{ modality: "text", tokens: 100 }],
          output_tokens_by_modality: [{ modality: "audio", tokens: 50 }],
        },
      })
      .mockResolvedValueOnce({
        steps: [
          { type: "model_output", content: [{ type: "audio", data: b64 }] },
        ],
      });

    const provider = new GeminiTtsProvider({ client: { interactions: { create: createMock } } });
    const r1 = await provider.synthesizeTurn({
      text: "Hello there.",
      voiceId: "en-us-assistant-2",
      style: "calm",
      now: new Date(Date.UTC(2026, 11, 28)),
    });
    expect(r1.wavBuffer.equals(wav)).toBe(true);
    expect(r1.durationSec).toBeCloseTo(2.0, 2);
    expect(r1.inputTokens).toBe(100);
    expect(r1.outputTokens).toBe(50);
    expect(r1.costUsd).toBeCloseTo(0.0005, 6);

    const r2 = await provider.synthesizeTurn({
      text: "Fallback steps extraction.",
      voiceId: "en-us-bodi",
      now: new Date(Date.UTC(2026, 11, 28)),
    });
    expect(r2.wavBuffer.equals(wav)).toBe(true);
    // Fallback audio tokens = durationSec * 25 = 50
    expect(r2.outputTokens).toBe(50);
  });

  it("retries transient 429/503 errors and immediately throws non-transient 400 errors", async () => {
    const wav = buildMockWav(1.0);
    const createMock = vi
      .fn()
      .mockRejectedValueOnce(Object.assign(new Error("503 Service Unavailable"), { status: 503 }))
      .mockResolvedValueOnce({ output_audio: { data: wav.toString("base64") } });

    const provider = new GeminiTtsProvider({ client: { interactions: { create: createMock } } });
    const res = await provider.synthesizeTurn({
      text: "Retry test.",
      voiceId: "Kore",
      retryBaseDelayMs: 10,
    });
    expect(res.wavBuffer.equals(wav)).toBe(true);
    expect(createMock).toHaveBeenCalledTimes(2);

    const fatalMock = vi
      .fn()
      .mockRejectedValueOnce(Object.assign(new Error("400 Invalid argument"), { status: 400 }));
    const fatalProvider = new GeminiTtsProvider({ client: { interactions: { create: fatalMock } } });
    await expect(
      fatalProvider.synthesizeTurn({ text: "Bad.", voiceId: "Kore", retryBaseDelayMs: 10 }),
    ).rejects.toThrow("400 Invalid argument");
    expect(fatalMock).toHaveBeenCalledTimes(1);
  });

  it("calculates pre-2027 and 2027+ pricing across Flash and Flash-Lite models", () => {
    const pre2027 = new Date(Date.UTC(2026, 11, 28));
    const in2027 = new Date(Date.UTC(2027, 0, 5));

    expect(estimateGeminiTtsCostUsd("gemini-3.8-flash-tts", 1_000_000, 1_000_000, pre2027)).toBe(9.5);
    expect(estimateGeminiTtsCostUsd("gemini-3.8-flash-tts", 1_000_000, 1_000_000, in2027)).toBe(19.0);
    expect(estimateGeminiTtsCostUsd("gemini-3.8-flash-lite-tts", 1_000_000, 1_000_000, pre2027)).toBe(6.5);
    expect(estimateGeminiTtsCostUsd("gemini-3.8-flash-lite-tts", 1_000_000, 1_000_000, in2027)).toBe(13.0);
    expect(getWavDurationSeconds(buildMockWav(3.5))).toBeCloseTo(3.5, 2);
  });

  it("assigns unique voices honoring importedCast > lockedCast > catalog scoring", () => {
    const chars = [
      { id: "CLAIRE_EATON", dna_prompt: "49-year-old woman", sex: "female", age: "49", voice_ref_wav: "a.mp3", voice_profile: "soft-spoken American" },
      { id: "HASSAN_CALLAHAN", dna_prompt: "42-year-old man", sex: "male", age: "42", voice_ref_wav: "b.mp3", voice_profile: "gravelly baritone American" },
      { id: "INSPECTOR_MILES", dna_prompt: "55-year-old British man", sex: "male", age: "55", voice_ref_wav: "c.mp3", voice_profile: "crisp British accent" },
      { id: "DETECTIVE_KIM", dna_prompt: "32-year-old woman", sex: "female", age: "32", voice_ref_wav: "d.mp3", voice_profile: "bright agile American" },
    ];
    const cast = assignGeminiVoices(chars as any, {
      allowFallback: true,
      catalogPath: "__nonexistent_catalog__.json",
      importedCast: { "CLAIRE EATON": "en-us-assistant-13" },
      lockedCast: { CLAIRE_EATON: "override-should-lose", HASSAN_CALLAHAN: "en-us-assistant-2" },
    });

    expect(cast.CLAIRE_EATON).toBe("en-us-assistant-13");
    expect(cast.HASSAN_CALLAHAN).toBe("en-us-assistant-2");
    expect(cast.INSPECTOR_MILES).toBeTruthy();
    expect(cast.DETECTIVE_KIM).toBeTruthy();
    expect(new Set(Object.values(cast)).size).toBe(4);
  });
});
