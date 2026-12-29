import fs from "node:fs";
import path from "node:path";

export interface PricingRecord {
  updated: string;
  providers: Record<
    string,
    Record<string, { unit_price: number; unit_type: string }>
  >;
}

const DEFAULT_PRICING: PricingRecord = {
  updated: "2026-12-09T00:00:00Z",
  providers: {
    "gemini-image": {
      "nano-banana-3-1K": { unit_price: 0.0336, unit_type: "image" },
      "nano-banana-3-2K": { unit_price: 0.0504, unit_type: "image" },
      "nano-banana-3-4K": { unit_price: 0.113, unit_type: "image" },
      "nano-banana-2.1-1K": { unit_price: 0.0336, unit_type: "image" },
      "nano-banana-2.1-2K": { unit_price: 0.0504, unit_type: "image" },
      "nano-banana-2.1-4K": { unit_price: 0.113, unit_type: "image" },
      "nano-banana-2-512": { unit_price: 0.045, unit_type: "image" },
      "nano-banana-2-1K": { unit_price: 0.067, unit_type: "image" },
      "nano-banana-2-2K": { unit_price: 0.101, unit_type: "image" },
      "nano-banana-2-4K": { unit_price: 0.151, unit_type: "image" },
      "nano-banana-pro-1K": { unit_price: 0.134, unit_type: "image" },
      "nano-banana-pro-2K": { unit_price: 0.134, unit_type: "image" },
      "nano-banana-pro-4K": { unit_price: 0.24, unit_type: "image" },
      "nano-banana-2-lite-1K": { unit_price: 0.0336, unit_type: "image" },
      "nano-banana-1K": { unit_price: 0.039, unit_type: "image" },
    },
    "openai-image": {
      "openai-gpt-image-2-512": { unit_price: 0.01, unit_type: "image" },
      "openai-gpt-image-2-1K": { unit_price: 0.02, unit_type: "image" },
      "openai-gpt-image-2-2K": { unit_price: 0.04, unit_type: "image" },
      "openai-gpt-image-2-4K": { unit_price: 0.08, unit_type: "image" },
    },
    "comfy-image": {
      "flux-2-dev": { unit_price: 0.0, unit_type: "free" },
      "flux-2-dev-512": { unit_price: 0.0, unit_type: "free" },
      "flux-2-dev-1K": { unit_price: 0.0, unit_type: "free" },
      "flux-2-dev-2K": { unit_price: 0.0, unit_type: "free" },
      "flux-2-dev-4K": { unit_price: 0.0, unit_type: "free" },
      "qwen-image-2.1": { unit_price: 0.0, unit_type: "free" },
      "qwen-image-2.1-512": { unit_price: 0.0, unit_type: "free" },
      "qwen-image-2.1-1K": { unit_price: 0.0, unit_type: "free" },
      "qwen-image-2.1-2K": { unit_price: 0.0, unit_type: "free" },
    },
    "gemini-video": {
      "veo-3.1": { unit_price: 0.15, unit_type: "video_second" },
      "veo-3.1-lite": { unit_price: 0.05, unit_type: "video_second" },
      "veo-3.1-fast": { unit_price: 0.08, unit_type: "video_second" },
    },
    "fal-video": {
      "seedance-2.0": { unit_price: 0.05, unit_type: "video_second" },
    },
    "gemini-omni": {
      "gemini-omni-flash-preview": {
        unit_price: 0.03,
        unit_type: "video_second",
      },
      "gemini-omni-1.2-flash": {
        unit_price: 0.0175,
        unit_type: "video_second",
      },
    },
    "comfy-video": {
      "ltx-2.3": { unit_price: 0.0, unit_type: "free" },
      "ltx-2.5": { unit_price: 0.0, unit_type: "free" },
      "minimax-h3": { unit_price: 0.0, unit_type: "free" },
    },
    "gemini-tts": {
      // Intro pre-2027 rates ($0.50/$9.00 per 1M for flash-tts, $0.50/$6.00 for flash-lite-tts).
      // Standard rates starting Jan 1, 2027: $1.00/$18.00 (flash-tts) and $1.00/$12.00 (flash-lite-tts).
      "gemini-3.8-flash-tts": { unit_price: 0.0005, unit_type: "1k_tokens_input" },
      "gemini-3.8-flash-tts-out": { unit_price: 0.009, unit_type: "1k_tokens_output" },
      "gemini-3.8-flash-lite-tts": { unit_price: 0.0005, unit_type: "1k_tokens_input" },
      "gemini-3.8-flash-lite-tts-out": { unit_price: 0.006, unit_type: "1k_tokens_output" },
    },
    "gemini-llm": {
      // unit_price is USD per 1k tokens; argon/carbon use Dec 1, 2026 Standard rates ($4/$20 per 1M; intro through Nov 30 is $2/$10)
      "gemini-omni-1.2-flash": {
        unit_price: 0.0015,
        unit_type: "1k_tokens_input",
      },
      "gemini-omni-1.2-flash-out": {
        unit_price: 0.009,
        unit_type: "1k_tokens_output",
      },
      "gemini-4-argon": { unit_price: 0.004, unit_type: "1k_tokens_input" },
      "gemini-4-argon-out": {
        unit_price: 0.02,
        unit_type: "1k_tokens_output",
      },
      "gemini-4-carbon": { unit_price: 0.004, unit_type: "1k_tokens_input" },
      "gemini-4-carbon-out": {
        unit_price: 0.02,
        unit_type: "1k_tokens_output",
      },
      "gemini-4-neon": { unit_price: 0.003, unit_type: "1k_tokens_input" },
      "gemini-4-neon-out": {
        unit_price: 0.015,
        unit_type: "1k_tokens_output",
      },
      "gemini-4-hydrogen": { unit_price: 0.0015, unit_type: "1k_tokens_input" },
      "gemini-4-hydrogen-out": {
        unit_price: 0.0075,
        unit_type: "1k_tokens_output",
      },
      "gemini-helium": { unit_price: 0.0015, unit_type: "1k_tokens_input" },
      "gemini-helium-out": {
        unit_price: 0.0075,
        unit_type: "1k_tokens_output",
      },
      "gemini-decision-2": { unit_price: 0.0001, unit_type: "1k_tokens_input" },
      "gemini-decision-2-out": {
        unit_price: 0,
        unit_type: "1k_tokens_output",
      },
      "gemini-3.8-flash": {
        unit_price: 0.00075,
        unit_type: "1k_tokens_input",
      }, // intro through Dec 31, 2026; $1.50/$7.50 starting Jan 1, 2027
      "gemini-3.8-flash-out": {
        unit_price: 0.00375,
        unit_type: "1k_tokens_output",
      },
      "gemini-3.5-flash-lite": {
        unit_price: 0.0003,
        unit_type: "1k_tokens_input",
      },
      "gemini-3.5-flash-lite-out": {
        unit_price: 0.0025,
        unit_type: "1k_tokens_output",
      },
      "gemini-3.7-flash": { unit_price: 7.5e-5, unit_type: "1k_tokens_input" },
      "gemini-3.7-flash-out": {
        unit_price: 0.0003,
        unit_type: "1k_tokens_output",
      },
      "gemini-3.6-flash": { unit_price: 7.5e-5, unit_type: "1k_tokens_input" },
      "gemini-3.6-flash-out": {
        unit_price: 0.0003,
        unit_type: "1k_tokens_output",
      },
      "gemini-3.5-flash": { unit_price: 7.5e-5, unit_type: "1k_tokens_input" },
      "gemini-3.5-flash-out": {
        unit_price: 0.0003,
        unit_type: "1k_tokens_output",
      },
      "gemini-3-flash": { unit_price: 7.5e-5, unit_type: "1k_tokens_input" },
      "gemini-3-flash-out": {
        unit_price: 0.0003,
        unit_type: "1k_tokens_output",
      },
    },
    tts: {
      "comfy-tts": { unit_price: 0.0, unit_type: "free" },
    },
    "ollama-llm": {
      "qwen4:35b-a3b-q4_K_M": { unit_price: 0.0, unit_type: "free" },
      "gemma4:26b": { unit_price: 0.0, unit_type: "free" },
      "muse-glimmer-1.5": { unit_price: 0.0, unit_type: "free" },
      default: { unit_price: 0.0, unit_type: "free" },
    },
    "ollama-cloud": {
      "kimi-k3.1-pro:cloud": {
        unit_price: 0.002,
        unit_type: "1k_tokens_input",
      },
      "kimi-k3.1-pro:cloud-out": {
        unit_price: 0.01,
        unit_type: "1k_tokens_output",
      },
      "kimi-k3:cloud": { unit_price: 0.003, unit_type: "1k_tokens_input" },
      "kimi-k3:cloud-out": { unit_price: 0.015, unit_type: "1k_tokens_output" },
      "mistral-large-4:cloud": {
        unit_price: 0.0007,
        unit_type: "1k_tokens_input",
      },
      "mistral-large-4:cloud-out": {
        unit_price: 0.0021,
        unit_type: "1k_tokens_output",
      },
      "deepseek-v4.1-flash:cloud": {
        unit_price: 0.0003,
        unit_type: "1k_tokens_input",
      },
      "deepseek-v4.1-flash:cloud-out": {
        unit_price: 0.0012,
        unit_type: "1k_tokens_output",
      },
      "deepseek-v4-pro:cloud": {
        unit_price: 0.00132,
        unit_type: "1k_tokens_input",
      },
      "deepseek-v4-pro:cloud-out": {
        unit_price: 0.00396,
        unit_type: "1k_tokens_output",
      },
      "ergo:cloud": { unit_price: 0.0011, unit_type: "1k_tokens_input" },
      "ergo:cloud-out": { unit_price: 0.0033, unit_type: "1k_tokens_output" },
      "glm-5.4:cloud": { unit_price: 0.0014, unit_type: "1k_tokens_input" },
      "glm-5.4:cloud-out": {
        unit_price: 0.0044,
        unit_type: "1k_tokens_output",
      },
      "glm-5.3:cloud": { unit_price: 0.0014, unit_type: "1k_tokens_input" },
      "glm-5.3:cloud-out": {
        unit_price: 0.0044,
        unit_type: "1k_tokens_output",
      },
      "glm-5.3-flash:cloud": {
        unit_price: 0.00015,
        unit_type: "1k_tokens_input",
      },
      "glm-5.3-flash:cloud-out": {
        unit_price: 0.0005,
        unit_type: "1k_tokens_output",
      },
      "gpt-oss:120b-cloud": {
        unit_price: 0.00015,
        unit_type: "1k_tokens_input",
      },
      "gpt-oss:120b-cloud-out": {
        unit_price: 0.0006,
        unit_type: "1k_tokens_output",
      },
      default: { unit_price: 0.0005, unit_type: "1k_tokens_input" },
      "default-out": { unit_price: 0.002, unit_type: "1k_tokens_output" },
    },
  },
};

export function loadPricing(projectRootDir: string = "."): PricingRecord {
  const globalPath = path.join(projectRootDir, "pricing.json");
  if (fs.existsSync(globalPath)) {
    try {
      const content = fs.readFileSync(globalPath, "utf8");
      return JSON.parse(content) as PricingRecord;
    } catch (e) {
      console.warn(
        `[Pricing] Failed to read ${globalPath}, falling back to defaults`,
      );
    }
  } else {
    // Write the default file to root so it can be operator-maintained
    try {
      fs.writeFileSync(globalPath, JSON.stringify(DEFAULT_PRICING, null, 2));
      console.log(`[Pricing] Created default pricing file in ${globalPath}`);
    } catch (e) {
      // Ignored if root is not writeable
    }
  }
  return DEFAULT_PRICING;
}

export function snapshotPricing(
  projectRootDir: string,
  governanceDir: string,
): void {
  const pricing = loadPricing(projectRootDir);
  if (!fs.existsSync(governanceDir)) {
    fs.mkdirSync(governanceDir, { recursive: true });
  }
  fs.writeFileSync(
    path.join(governanceDir, "pricing.json"),
    JSON.stringify(pricing, null, 2),
  );
}

const GEMINI_IMAGE_PRICING_PREFIXES: Array<[string, string]> = [
  ["gemini-nano-banana-3-", "nano-banana-3-"],
  ["gemini-nano-banana-2.1-", "nano-banana-2.1-"],
  ["gemini-3.1-flash-lite-image-", "nano-banana-2-lite-"],
  ["gemini-3.1-flash-image-", "nano-banana-2-"],
  ["gemini-3-pro-image-", "nano-banana-pro-"],
  ["gemini-2.5-flash-image-", "nano-banana-"],
];

function resolveGeminiImagePricingKey(model: string): string {
  let key = model.trim();
  const lower = key.toLowerCase();
  for (const [rawPrefix, canonicalPrefix] of GEMINI_IMAGE_PRICING_PREFIXES) {
    if (lower.startsWith(rawPrefix)) {
      key = `${canonicalPrefix}${key.slice(rawPrefix.length)}`;
      break;
    }
  }
  return key
    .replace(/-(?:512px|0\.5k)$/i, "-512")
    .replace(/-1k$/i, "-1K")
    .replace(/-2k$/i, "-2K")
    .replace(/-4k$/i, "-4K");
}

/**
 * Estimates cost from a pricing snapshot.
 */
export function calculateActionCost(
  pricing: PricingRecord,
  provider: string,
  model: string,
  metric: number, // quantity (number of images, duration in seconds, or token count)
  type: "image" | "video" | "llm_input" | "llm_output" | "token",
  options?: { batch?: boolean; flex?: boolean; cachedTokens?: number },
): number {
  const normalizedProvider = provider.toLowerCase();
  const isBatchImage =
    Boolean(options?.batch) || normalizedProvider.includes("batch");
  let providerSection: string | undefined;

  if (normalizedProvider.includes("ollama")) {
    return 0;
  } else if (
    normalizedProvider.includes("gemini-image") ||
    (normalizedProvider === "gemini" && type === "image")
  ) {
    providerSection = "gemini-image";
  } else if (
    normalizedProvider.includes("openai-image") ||
    (normalizedProvider === "openai" && type === "image")
  ) {
    providerSection = "openai-image";
  } else if (
    normalizedProvider.includes("gemini-video") ||
    (normalizedProvider === "gemini" && type === "video")
  ) {
    providerSection = "gemini-video";
  } else if (
    normalizedProvider.includes("fal") ||
    normalizedProvider === "seedance"
  ) {
    providerSection = "fal-video";
  } else if (normalizedProvider.includes("gemini-omni")) {
    providerSection = "gemini-omni";
  } else if (normalizedProvider.includes("comfy") && type === "image") {
    providerSection = "comfy-image";
  } else if (normalizedProvider.includes("comfy") && type === "video") {
    providerSection = "comfy-video";
  } else if (
    normalizedProvider.includes("llm") ||
    (normalizedProvider === "gemini" &&
      (type === "llm_input" || type === "llm_output"))
  ) {
    providerSection = "gemini-llm";
  } else {
    // Search all sections
    for (const key of Object.keys(pricing.providers)) {
      if (pricing.providers[key][model]) {
        providerSection = key;
        break;
      }
    }
  }

  if (!providerSection || !pricing.providers[providerSection]) {
    return 0;
  }

  const modelKey = type === "llm_output" ? `${model}-out` : model;
  let item =
    pricing.providers[providerSection][modelKey] ||
    pricing.providers[providerSection][model];
  if (!item && providerSection === "gemini-image") {
    item =
      pricing.providers[providerSection][
        resolveGeminiImagePricingKey(modelKey)
      ];
  }

  if (!item) {
    console.warn(
      `[Pricing] Missing pricing entry for provider='${providerSection}', model='${modelKey}' — returning $0.00. Add tariffs to pricing.json.`,
    );
    return 0;
  }

  if (item.unit_type === "free") {
    return 0;
  }

  if (
    item.unit_type === "1k_tokens_input" ||
    item.unit_type === "1k_tokens_output"
  ) {
    let cost = 0;
    if (
      type === "llm_input" &&
      options?.cachedTokens &&
      options.cachedTokens > 0
    ) {
      const cached = Math.min(metric, options.cachedTokens);
      const uncached = Math.max(0, metric - cached);
      const cachedMultiplier = /^gemini-(?:4|helium)/i.test(model) ? 0.05 : 0.1;
      cost =
        (uncached / 1000) * item.unit_price +
        (cached / 1000) * item.unit_price * cachedMultiplier;
    } else {
      cost = (metric / 1000) * item.unit_price;
    }
    if (options?.flex && providerSection === "gemini-llm") {
      cost *= 0.5;
    }
    return cost;
  }

  let cost = metric * item.unit_price;
  if (providerSection === "gemini-image" && isBatchImage) {
    cost *= 0.5;
  }
  return cost;
}
