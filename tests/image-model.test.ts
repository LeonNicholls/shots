import { describe, it, expect } from "vitest";
import {
  ImageModel,
  ImageResolution,
  validateImageModel,
  getImageModelId,
  isNanoBanana2Model,
  isNanoBanana2LiteModel,
  isQwenImageModel,
  isLocalImageModel,
  normalizeImageResolution,
  getAllowedImageResolutions,
  validateImageModelResolution,
} from "../src/types/image-model";

describe("ImageModel type and validation", () => {
  it("should return correct model ID for Nano Banana 2.1", () => {
    expect(getImageModelId(ImageModel.NANO_BANANA_2_1)).toBe("gemini-nano-banana-2.1");
  });

  it("should return correct model ID for Nano Banana 3", () => {
    expect(getImageModelId(ImageModel.NANO_BANANA_3)).toBe("gemini-nano-banana-3");
  });

  it("should return correct model ID for Nano Banana 2 Lite", () => {
    expect(getImageModelId(ImageModel.NANO_BANANA_2_LITE)).toBe("gemini-3.1-flash-lite-image");
  });

  it("should return correct model ID for Nano Banana Pro", () => {
    expect(getImageModelId(ImageModel.NANO_BANANA_PRO)).toBe("gemini-3-pro-image");
  });

  it("should validate enum value nano-banana-pro and aliases", () => {
    expect(validateImageModel("nano-banana-pro")).toBe(ImageModel.NANO_BANANA_PRO);
    expect(validateImageModel("nanobanana-pro")).toBe(ImageModel.NANO_BANANA_PRO);
    expect(validateImageModel("gemini-3-pro-image")).toBe(ImageModel.NANO_BANANA_PRO);
    expect(validateImageModel("gemini-3.0-pro-image")).toBe(ImageModel.NANO_BANANA_PRO);
  });

  it("should validate enum value nano-banana-2-lite", () => {
    const result = validateImageModel("nano-banana-2-lite");
    expect(result).toBe(ImageModel.NANO_BANANA_2_LITE);
  });

  it("should validate provider model ID gemini-3.1-flash-lite-image", () => {
    const result = validateImageModel("gemini-3.1-flash-lite-image");
    expect(result).toBe(ImageModel.NANO_BANANA_2_LITE);
  });

  it("should validate nano-banana-2 and gemini-3.1-flash-image", () => {
    expect(validateImageModel("nano-banana-2")).toBe(ImageModel.NANO_BANANA_2);
    expect(validateImageModel("gemini-3.1-flash-image")).toBe(ImageModel.NANO_BANANA_2);
  });

  it("should validate nano-banana-2.1 and aliases", () => {
    expect(validateImageModel("nano-banana-2.1")).toBe(ImageModel.NANO_BANANA_2_1);
    expect(validateImageModel("gemini-nano-banana-2.1")).toBe(ImageModel.NANO_BANANA_2_1);
    expect(validateImageModel("nano-banana-2-1")).toBe(ImageModel.NANO_BANANA_2_1);
    expect(validateImageModel("nanobanana-2-1")).toBe(ImageModel.NANO_BANANA_2_1);
  });

  it("should validate nano-banana-3 and aliases", () => {
    expect(validateImageModel("nano-banana-3")).toBe(ImageModel.NANO_BANANA_3);
    expect(validateImageModel("gemini-nano-banana-3")).toBe(ImageModel.NANO_BANANA_3);
    expect(validateImageModel("nanobanana-3")).toBe(ImageModel.NANO_BANANA_3);
  });

  it("should validate openai-gpt-image-2 and gpt-image-2", () => {
    expect(validateImageModel("openai-gpt-image-2")).toBe(ImageModel.OPENAI_GPT_IMAGE);
    expect(validateImageModel("gpt-image-2")).toBe(ImageModel.OPENAI_GPT_IMAGE);
  });

  it("should validate flux-2-dev and aliases", () => {
    expect(getImageModelId(ImageModel.FLUX_2_DEV)).toBe("flux-2-dev");
    expect(validateImageModel("flux-2-dev")).toBe(ImageModel.FLUX_2_DEV);
    expect(validateImageModel("flux2-dev")).toBe(ImageModel.FLUX_2_DEV);
    expect(validateImageModel("flux.2-dev")).toBe(ImageModel.FLUX_2_DEV);
    expect(validateImageModel("flux-2")).toBe(ImageModel.FLUX_2_DEV);
    expect(validateImageModel("flux2")).toBe(ImageModel.FLUX_2_DEV);
  });

  it("should validate qwen-image-2.1 and aliases and identify local models", () => {
    expect(getImageModelId(ImageModel.QWEN_IMAGE_2_1)).toBe("qwen-image-2.1");
    expect(validateImageModel("qwen-image-2.1")).toBe(ImageModel.QWEN_IMAGE_2_1);
    expect(validateImageModel("qwen-image-2-1")).toBe(ImageModel.QWEN_IMAGE_2_1);
    expect(validateImageModel("qwen-image-21")).toBe(ImageModel.QWEN_IMAGE_2_1);
    expect(validateImageModel("qwen-image")).toBe(ImageModel.QWEN_IMAGE_2_1);
    expect(isQwenImageModel(ImageModel.QWEN_IMAGE_2_1)).toBe(true);
    expect(isQwenImageModel("qwen-image-2.1")).toBe(true);
    expect(isQwenImageModel(ImageModel.FLUX_2_DEV)).toBe(false);
    expect(isLocalImageModel(ImageModel.QWEN_IMAGE_2_1)).toBe(true);
    expect(isLocalImageModel(ImageModel.FLUX_2_DEV)).toBe(true);
    expect(isLocalImageModel(ImageModel.NANO_BANANA_2_1)).toBe(false);
    expect(isLocalImageModel(ImageModel.NANO_BANANA_3)).toBe(false);
  });

  it("should throw error for unknown image model", () => {
    expect(() => validateImageModel("unknown-model")).toThrow(/Unknown image model/);
  });

  it("should identify Nano Banana 2 models and variants", () => {
    expect(isNanoBanana2Model(ImageModel.NANO_BANANA_2)).toBe(true);
    expect(isNanoBanana2Model("nano-banana-2")).toBe(true);
    expect(isNanoBanana2Model("gemini-3.1-flash-image")).toBe(true);
    expect(isNanoBanana2Model("gemini-3.1-flash-image-preview")).toBe(true);
    expect(isNanoBanana2Model(ImageModel.NANO_BANANA_PRO)).toBe(false);
    expect(isNanoBanana2Model("gemini-3-pro-image")).toBe(false);
    expect(isNanoBanana2Model("gemini-3.1-flash-lite-image")).toBe(false);
    expect(isNanoBanana2Model("gemini-nano-banana-2.1")).toBe(false);
    expect(isNanoBanana2Model("gemini-nano-banana-3")).toBe(false);
    expect(isNanoBanana2Model(ImageModel.NANO_BANANA_3)).toBe(false);
  });

  it("should identify Nano Banana 2 Lite models and variants", () => {
    expect(isNanoBanana2LiteModel(ImageModel.NANO_BANANA_2_LITE)).toBe(true);
    expect(isNanoBanana2LiteModel("nano-banana-2-lite")).toBe(true);
    expect(isNanoBanana2LiteModel("gemini-3.1-flash-lite-image")).toBe(true);
    expect(isNanoBanana2LiteModel(ImageModel.NANO_BANANA_2)).toBe(false);
    expect(isNanoBanana2LiteModel("gemini-nano-banana-2.1")).toBe(false);
    expect(isNanoBanana2LiteModel("gemini-nano-banana-3")).toBe(false);
    expect(isNanoBanana2LiteModel(ImageModel.NANO_BANANA_3)).toBe(false);
  });

  it("should normalize image resolution tokens case-insensitively", () => {
    expect(normalizeImageResolution()).toBe(ImageResolution.RES_1K);
    expect(normalizeImageResolution("512")).toBe(ImageResolution.RES_512);
    expect(normalizeImageResolution("512px")).toBe(ImageResolution.RES_512);
    expect(normalizeImageResolution("0.5k")).toBe(ImageResolution.RES_512);
    expect(normalizeImageResolution("1k")).toBe(ImageResolution.RES_1K);
    expect(normalizeImageResolution("2K")).toBe(ImageResolution.RES_2K);
    expect(normalizeImageResolution("4k")).toBe(ImageResolution.RES_4K);
    expect(normalizeImageResolution("768")).toBeNull();
  });

  it("should return allowed resolutions per image model", () => {
    expect(getAllowedImageResolutions(ImageModel.NANO_BANANA_2)).toEqual([
      ImageResolution.RES_512,
      ImageResolution.RES_1K,
      ImageResolution.RES_2K,
      ImageResolution.RES_4K,
    ]);
    expect(getAllowedImageResolutions(ImageModel.FLUX_2_DEV)).toEqual([
      ImageResolution.RES_512,
      ImageResolution.RES_1K,
      ImageResolution.RES_2K,
      ImageResolution.RES_4K,
    ]);
    expect(getAllowedImageResolutions(ImageModel.QWEN_IMAGE_2_1)).toEqual([
      ImageResolution.RES_512,
      ImageResolution.RES_1K,
      ImageResolution.RES_2K,
    ]);
    expect(getAllowedImageResolutions(ImageModel.NANO_BANANA_2_1)).toEqual([
      ImageResolution.RES_1K,
      ImageResolution.RES_2K,
      ImageResolution.RES_4K,
    ]);
    expect(getAllowedImageResolutions(ImageModel.NANO_BANANA_3)).toEqual([
      ImageResolution.RES_1K,
      ImageResolution.RES_2K,
      ImageResolution.RES_4K,
    ]);
    expect(getAllowedImageResolutions(ImageModel.NANO_BANANA_PRO)).toEqual([
      ImageResolution.RES_1K,
      ImageResolution.RES_2K,
      ImageResolution.RES_4K,
    ]);
    expect(getAllowedImageResolutions(ImageModel.NANO_BANANA_2_LITE)).toEqual([
      ImageResolution.RES_1K,
    ]);
    expect(getAllowedImageResolutions(ImageModel.OPENAI_GPT_IMAGE)).toEqual([
      ImageResolution.RES_1K,
      ImageResolution.RES_2K,
      ImageResolution.RES_4K,
    ]);
  });

  it("should validate image model resolutions and allow 512 for Nano Banana 2 and Flux.2 Dev", () => {
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_2, "512")).toBe("512");
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_2, "512px")).toBe("512");
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_2, "0.5K")).toBe("512");
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_2, "1k")).toBe("1K");
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_2, "2K")).toBe("2K");
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_2, "4K")).toBe("4K");

    expect(validateImageModelResolution(ImageModel.NANO_BANANA_2_1, "1k")).toBe("1K");
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_2_1, "2K")).toBe("2K");
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_2_1, "4K")).toBe("4K");
    expect(() => validateImageModelResolution(ImageModel.NANO_BANANA_2_1, "512")).toThrow(/not supported/);

    expect(validateImageModelResolution(ImageModel.NANO_BANANA_3, "1k")).toBe("1K");
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_3, "2K")).toBe("2K");
    expect(validateImageModelResolution(ImageModel.NANO_BANANA_3, "4K")).toBe("4K");
    expect(() => validateImageModelResolution(ImageModel.NANO_BANANA_3, "512")).toThrow(/not supported/);

    expect(validateImageModelResolution(ImageModel.NANO_BANANA_2_LITE, "1k")).toBe("1K");
    expect(() => validateImageModelResolution(ImageModel.NANO_BANANA_2_LITE, "512")).toThrow(/not supported/);
    expect(() => validateImageModelResolution(ImageModel.NANO_BANANA_2_LITE, "2K")).toThrow(/not supported/);
    expect(() => validateImageModelResolution(ImageModel.NANO_BANANA_2_LITE, "4K")).toThrow(/not supported/);

    expect(validateImageModelResolution(ImageModel.FLUX_2_DEV, "512")).toBe("512");
    expect(validateImageModelResolution(ImageModel.FLUX_2_DEV, "1024x576")).toBe("1024x576");

    expect(validateImageModelResolution(ImageModel.QWEN_IMAGE_2_1, "512")).toBe("512");
    expect(validateImageModelResolution(ImageModel.QWEN_IMAGE_2_1, "1k")).toBe("1K");
    expect(validateImageModelResolution(ImageModel.QWEN_IMAGE_2_1, "2K")).toBe("2K");
    expect(validateImageModelResolution(ImageModel.QWEN_IMAGE_2_1, "1280x720")).toBe("1280x720");
    expect(() => validateImageModelResolution(ImageModel.QWEN_IMAGE_2_1, "4K")).toThrow(/not supported/);

    expect(() => validateImageModelResolution(ImageModel.NANO_BANANA_PRO, "512")).toThrow(/not supported/);
    expect(() => validateImageModelResolution(ImageModel.OPENAI_GPT_IMAGE, "512")).toThrow(/not supported/);
    expect(() => validateImageModelResolution(ImageModel.NANO_BANANA_2, "768")).toThrow(/Unknown image resolution/);
  });
});
