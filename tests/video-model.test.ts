import { describe, it, expect } from "vitest";
import {
  VideoModel,
  VideoResolution,
  validateModelResolution,
  isLTX25Model,
  isMiniMaxH3Model,
  isVeoModel,
  isGeminiOmniModel,
  getGeminiOmniModelId,
  getVideoDimensions
} from "../src/types/video-model";

describe("VideoModel and VideoResolution Validation", () => {
  it("should validate all supported resolutions for LTX 2.5", () => {
    expect(() => validateModelResolution(VideoModel.LTX_2_5, VideoResolution.RES_720P)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.LTX_2_5, VideoResolution.RES_1080P)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.LTX_2_5, VideoResolution.RES_1440P)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.LTX_2_5, VideoResolution.RES_4K)).not.toThrow();
  });

  it("should enforce single resolution for LTX 2.3", () => {
    expect(() => validateModelResolution(VideoModel.LTX_2_3, VideoResolution.RES_720P)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.LTX_2_3, VideoResolution.RES_1080P)).toThrow();
    expect(() => validateModelResolution(VideoModel.LTX_2_3, VideoResolution.RES_1440P)).toThrow();
    expect(() => validateModelResolution(VideoModel.LTX_2_3, VideoResolution.RES_4K)).toThrow();
  });

  it("should validate supported resolutions for Gemini Omni 1.1 Flash", () => {
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_1_1_FLASH, VideoResolution.RES_360P)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_1_1_FLASH, VideoResolution.RES_720P)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_1_1_FLASH, VideoResolution.RES_1080P)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_1_1_FLASH, VideoResolution.RES_4K)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_1_1_FLASH, VideoResolution.RES_1440P)).toThrow();
  });

  it("should validate supported resolutions for Gemini Omni 1.2 Flash", () => {
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_1_2_FLASH, VideoResolution.RES_360P)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_1_2_FLASH, VideoResolution.RES_720P)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_1_2_FLASH, VideoResolution.RES_1080P)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_1_2_FLASH, VideoResolution.RES_4K)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_1_2_FLASH, VideoResolution.RES_1440P)).toThrow();
  });

  it("should validate supported resolutions for Gemini Omni Flash Preview", () => {
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_FLASH, VideoResolution.RES_720P)).not.toThrow();
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_FLASH, VideoResolution.RES_360P)).toThrow();
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_FLASH, VideoResolution.RES_1080P)).toThrow();
    expect(() => validateModelResolution(VideoModel.GEMINI_OMNI_FLASH, VideoResolution.RES_4K)).toThrow();
  });

  it("should correctly identify Gemini Omni models", () => {
    expect(isGeminiOmniModel(VideoModel.GEMINI_OMNI_1_2_FLASH)).toBe(true);
    expect(isGeminiOmniModel(VideoModel.GEMINI_OMNI_1_1_FLASH)).toBe(true);
    expect(isGeminiOmniModel(VideoModel.GEMINI_OMNI_FLASH)).toBe(true);
    expect(isGeminiOmniModel(VideoModel.VEO_3_1)).toBe(false);
    expect(isGeminiOmniModel(VideoModel.LTX_2_5)).toBe(false);
  });

  it("should return correct model IDs for Gemini Omni models", () => {
    expect(getGeminiOmniModelId(VideoModel.GEMINI_OMNI_1_2_FLASH)).toBe("gemini-omni-1.2-flash");
    expect(getGeminiOmniModelId(VideoModel.GEMINI_OMNI_1_1_FLASH)).toBe("gemini-omni-1.2-flash");
    expect(getGeminiOmniModelId(VideoModel.GEMINI_OMNI_FLASH)).toBe("gemini-omni-flash-preview");
    expect(() => getGeminiOmniModelId(VideoModel.VEO_3_1)).toThrow();
  });

  it("should correctly identify LTX 2.5 model with isLTX25Model", () => {
    expect(isLTX25Model(VideoModel.LTX_2_5)).toBe(true);
    expect(isLTX25Model("ltx-2.5")).toBe(true);
    expect(isLTX25Model(VideoModel.LTX_2_3)).toBe(false);
    expect(isLTX25Model("minimax-h3")).toBe(false);
  });

  it("should resolve correct dimensions with getVideoDimensions", () => {
    expect(getVideoDimensions(VideoResolution.RES_360P)).toEqual({ width: 640, height: 360 });
    expect(getVideoDimensions(VideoResolution.RES_720P)).toEqual({ width: 1280, height: 720 });
    expect(getVideoDimensions(VideoResolution.RES_1080P)).toEqual({ width: 1920, height: 1080 });
    expect(getVideoDimensions(VideoResolution.RES_1440P)).toEqual({ width: 2560, height: 1440 });
    expect(getVideoDimensions(VideoResolution.RES_4K)).toEqual({ width: 3840, height: 2160 });

    // Portrait 9:16
    expect(getVideoDimensions(VideoResolution.RES_360P, true)).toEqual({ width: 360, height: 640 });
    expect(getVideoDimensions(VideoResolution.RES_720P, true)).toEqual({ width: 720, height: 1280 });
    expect(getVideoDimensions(VideoResolution.RES_1080P, true)).toEqual({ width: 1080, height: 1920 });
    expect(getVideoDimensions(VideoResolution.RES_4K, true)).toEqual({ width: 2160, height: 3840 });
  });
});
