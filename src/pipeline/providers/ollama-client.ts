import defaultOllama, { type Ollama } from "ollama";

export const DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434";
export const DEFAULT_OLLAMA_CLOUD_HOST = "https://ollama.com";
export const DEFAULT_OLLAMA_NUM_CTX = 32768;

export const OLLAMA_SYSTEMONE_MODELS = new Set([
  "nimble",
  "tev1",
  "clef",
  "clef-flash",
]);

const OLLAMA_CLOUD_SUFFIX_RE = /(?::cloud|-cloud)$/i;
const CONTROL_TOKEN_RE = /<\|[^|>\n]{1,80}\|>/g;
const THINK_BLOCK_RE = /<think>[\s\S]*?<\/think>/gi;
const THINK_LEVEL_HINT_RE = /\b(low|medium|high|xhigh|level|effort|must be|one of)\b/i;

const TRANSIENT_STATUS_CODES = new Set([408, 429, 500, 502, 503, 504]);
const TRANSIENT_MESSAGE_PATTERN =
  /\b(408|429|500|502|503|504|DEADLINE_EXCEEDED|UNAVAILABLE|RESOURCE_EXHAUSTED|INTERNAL|timed?\s*out|abort(?:ed)?|AbortError|ECONNRESET|ETIMEDOUT|EAI_AGAIN|ECONNREFUSED|fetch\s+failed|socket\s+hang\s+up|terminated|Incomplete\s+JSON|network\s+error)\b/i;

/**
 * USD per 1M tokens: [input, cachedInput, output] for Ollama Cloud Pay-As-You-Go.
 * Mirrors scripts/feature_writer/runtime/router.py.
 */
export const OLLAMA_CLOUD_RATES_PER_1M: Record<
  string,
  readonly [number, number, number]
> = {
  beam: [0.125, 0.015, 0.4],
  clef: [0.24, 0.24, 0.0],
  "deepseek-v4.1-flash": [0.3, 0.006, 1.2],
  "deepseek-v4-pro": [1.32, 0.044, 3.96],
  ergo: [1.1, 0.033, 3.3],
  gemma4: [0.14, 0.05, 0.4],
  "glm-5.4": [1.4, 0.26, 4.4],
  "glm-5.3": [1.4, 0.26, 4.4],
  "glm-5.3-flash": [0.15, 0.03, 0.5],
  "glm-5.2": [1.4, 0.26, 4.4],
  "gpt-oss:120b": [0.15, 0.014, 0.6],
  "gpt-oss:20b": [0.07, 0.035, 0.3],
  hy4: [0.834, 0.042, 2.501],
  "inkling-2-small": [0.3, 0.03, 1.0],
  "kimi-k3.1-pro": [2.0, 0.2, 10.0],
  "kimi-k3": [3.0, 0.3, 15.0],
  "kimi-k2.7-code": [0.95, 0.19, 4.0],
  "kimi-k2.6": [0.95, 0.16, 4.0],
  "mimo-v2.6-flash": [0.14, 0.0028, 0.28],
  "mimo-v2.6-pro": [0.435, 0.0036, 0.87],
  "minimax-m3.1-flash": [0.15, 0.015, 0.6],
  "minimax-m3": [0.6, 0.12, 2.4],
  "mistral-large-4": [0.7, 0.07, 2.1],
  "muse-spark-open": [1.25, 0.15, 4.25],
  "nemotron-3-super": [0.015, 0.015, 0.6],
  "nemotron-3-ultra": [0.1, 0.1, 3.0],
  // Legacy aliases retained for historical runs
  "cogito-2.1:671b": [1.0, 0.25, 3.0],
  "deepseek-v4": [0.3, 0.03, 1.2],
  "glm-4.7": [0.435, 0.0029, 1.75],
  "glm-5": [1.0, 0.2, 3.2],
  "qwen3.5:397b": [0.435, 0.029, 1.75],
  "qwen3-coder-next": [0.5, 0.1, 2.0],
};

export const OLLAMA_CLOUD_OFF_PEAK_MODELS = new Set([
  "deepseek-v4.1-flash",
  "deepseek-v4-pro",
]);

export type DirectorLlmProviderChoice = "gemini" | "ollama";

export interface ParsedModelSpec {
  provider: DirectorLlmProviderChoice;
  model?: string;
  forceCloud?: boolean;
}

export interface OllamaEndpointOptions {
  host?: string;
  cloudHost?: string;
  apiKey?: string;
}

export interface OllamaEndpointResolution {
  baseUrl: string;
  wireModel: string;
  headers: Record<string, string>;
  isCloud: boolean;
  isDirectCloud: boolean;
}

export function isOllamaDecisionModel(model: string | undefined): boolean {
  const stem = String(model || "")
    .trim()
    .toLowerCase()
    .split(":", 1)[0];
  return OLLAMA_SYSTEMONE_MODELS.has(stem);
}

/**
 * Returns true for models that require effort-level `think` values (e.g. "low"/"medium"/"high")
 * instead of boolean `think: false`.
 */
export function isOllamaLevelThinkModel(model: string | undefined): boolean {
  const clean = String(model || "").trim().toLowerCase();
  return clean.includes("gpt-oss") || clean.includes("muse-glimmer");
}

/**
 * Returns true for known bare Ollama model IDs that omit a `:tag` separator.
 */
export function isKnownBareOllamaModel(model: string | undefined): boolean {
  const clean = String(model || "").trim().toLowerCase();
  return isOllamaDecisionModel(clean) || clean.startsWith("muse-glimmer");
}

export function isThinkLevelRequiredError(
  err: unknown,
  wireModel?: string,
): boolean {
  if (isOllamaLevelThinkModel(wireModel)) {
    return true;
  }
  if (!isThinkUnsupportedError(err)) {
    return false;
  }
  const msg = (
    err instanceof Error ? err.message : String(err ?? "")
  ).toLowerCase();
  if (msg.includes("does not support") || msg.includes("unsupported")) {
    return false;
  }
  return THINK_LEVEL_HINT_RE.test(msg);
}

export function resolveLocalOllamaNumCtx(
  explicit?: number,
  skipEnvWhenVitest: boolean = false,
): number | undefined {
  if (
    typeof explicit === "number" &&
    Number.isFinite(explicit) &&
    explicit > 0
  ) {
    return Math.round(explicit);
  }
  if (skipEnvWhenVitest && process.env.VITEST === "true") {
    return undefined;
  }
  const envRaw = Number(process.env.OLLAMA_CONTEXT_LENGTH);
  if (Number.isFinite(envRaw) && envRaw > 0) {
    return Math.round(envRaw);
  }
  if (process.env.VITEST === "true") {
    return undefined;
  }
  return DEFAULT_OLLAMA_NUM_CTX;
}

export function isOllamaCloudModel(model: string | undefined): boolean {
  const clean = String(model || "").trim().toLowerCase();
  return clean.endsWith(":cloud") || clean.endsWith("-cloud");
}

export function stripOllamaCloudSuffix(model: string): string {
  return String(model || "")
    .trim()
    .replace(OLLAMA_CLOUD_SUFFIX_RE, "");
}

export function ensureOllamaCloudTag(model: string): string {
  const clean = String(model || "").trim();
  if (!clean) return clean;
  return isOllamaCloudModel(clean) ? clean : `${clean}:cloud`;
}

/**
 * Parses `provider` or `provider:model` (including multi-colon Ollama tags like
 * `ollama:qwen4:35b-a3b-q4_K_M` and cloud tags like `ollama:kimi-k3.1-pro:cloud` or
 * `ollama-cloud:mistral-large-4`) into normalized provider + optional model.
 */
export function parseModelSpec(
  spec: string | undefined,
  defaultProvider: DirectorLlmProviderChoice = "gemini",
): ParsedModelSpec {
  const fallback: DirectorLlmProviderChoice =
    defaultProvider === "ollama" ? "ollama" : "gemini";
  const raw = String(spec || "").trim();
  if (!raw) {
    return { provider: fallback };
  }

  const low = raw.toLowerCase();
  if (low === "gemini") {
    return { provider: "gemini" };
  }
  if (low === "ollama") {
    return { provider: "ollama" };
  }
  if (low === "ollama-cloud" || low === "ollama_cloud") {
    return { provider: "ollama", forceCloud: true };
  }

  if (raw.includes(":")) {
    const colonIdx = raw.indexOf(":");
    const prefix = raw.slice(0, colonIdx).trim().toLowerCase();
    const rest = raw.slice(colonIdx + 1).trim();
    if (prefix === "ollama-cloud" || prefix === "ollama_cloud") {
      if (!rest) {
        return { provider: "ollama", forceCloud: true };
      }
      return {
        provider: "ollama",
        model: ensureOllamaCloudTag(rest),
        forceCloud: true,
      };
    }
    if (prefix === "ollama") {
      return rest
        ? { provider: "ollama", model: rest, forceCloud: isOllamaCloudModel(rest) || undefined }
        : { provider: "ollama" };
    }
    if (prefix === "gemini") {
      return rest ? { provider: "gemini", model: rest } : { provider: "gemini" };
    }
  }

  // Bare model identifier without explicit provider prefix
  if (isOllamaCloudModel(raw)) {
    return { provider: "ollama", model: raw, forceCloud: true };
  }
  if (isOllamaDecisionModel(raw)) {
    return { provider: "ollama", model: raw };
  }
  if (isKnownBareOllamaModel(raw)) {
    return { provider: "ollama", model: raw };
  }
  if (raw.includes(":")) {
    // Multi-part Ollama tag such as qwen4:35b-a3b-q4_K_M or gemma4:26b
    return { provider: "ollama", model: raw };
  }
  if (low.startsWith("gemini")) {
    return { provider: "gemini", model: raw };
  }

  return { provider: fallback, model: raw };
}

/**
 * Resolves whether a given Ollama model routes directly to https://ollama.com (when
 * OLLAMA_API_KEY is set or OLLAMA_HOST targets ollama.com, stripping :cloud/-cloud)
 * or to the local daemon (preserving :cloud/-cloud for signed-in `ollama signin` proxy).
 */
export function resolveOllamaEndpoint(
  model: string,
  opts?: OllamaEndpointOptions,
): OllamaEndpointResolution {
  const host = (opts?.host || process.env.OLLAMA_HOST || DEFAULT_OLLAMA_HOST)
    .trim()
    .replace(/\/+$/, "");
  const cloudHost = (
    opts?.cloudHost ||
    process.env.OLLAMA_CLOUD_HOST ||
    DEFAULT_OLLAMA_CLOUD_HOST
  )
    .trim()
    .replace(/\/+$/, "");
  const apiKey = (
    opts?.apiKey !== undefined ? opts.apiKey : process.env.OLLAMA_API_KEY || ""
  ).trim();

  const isCloudHost = host.toLowerCase().includes("ollama.com");
  const isCloudModel = isOllamaCloudModel(model) || isCloudHost;
  const useDirectCloudApi =
    (isOllamaCloudModel(model) && Boolean(apiKey)) || isCloudHost;

  if (useDirectCloudApi) {
    const baseUrl = isCloudHost ? host : cloudHost;
    const wireModel = stripOllamaCloudSuffix(model);
    const headers: Record<string, string> = {};
    if (apiKey) {
      headers.Authorization = `Bearer ${apiKey}`;
    }
    return {
      baseUrl,
      wireModel,
      headers,
      isCloud: true,
      isDirectCloud: true,
    };
  }

  return {
    baseUrl: host,
    wireModel: model.trim(),
    headers: {},
    isCloud: isCloudModel,
    isDirectCloud: false,
  };
}

export interface OllamaClientBundle extends OllamaEndpointResolution {
  client: Pick<Ollama, "chat" | "embeddings" | "list">;
}

/**
 * Instantiates an endpoint-aware Ollama client. Preserves Vitest mocks that only stub
 * the default singleton when hitting unauthenticated localhost:11434.
 */
export function createOllamaClient(
  model: string,
  opts?: OllamaEndpointOptions,
): OllamaClientBundle {
  const endpoint = resolveOllamaEndpoint(model, opts);
  const isDefaultLocalEndpoint =
    !endpoint.isDirectCloud &&
    endpoint.baseUrl === DEFAULT_OLLAMA_HOST &&
    Object.keys(endpoint.headers).length === 0;
  if (isDefaultLocalEndpoint) {
    return { client: defaultOllama, ...endpoint };
  }

  const DefaultCtor = (defaultOllama as any)?.constructor as
    | (new (config?: { host?: string; headers?: Record<string, string> }) => Ollama)
    | undefined;
  const client =
    typeof DefaultCtor === "function" && (DefaultCtor as unknown) !== Object
      ? new DefaultCtor({
          host: endpoint.baseUrl,
          ...(Object.keys(endpoint.headers).length > 0
            ? { headers: endpoint.headers }
            : {}),
        })
      : defaultOllama;

  return { client, ...endpoint };
}

export function resolveOllamaNumCtx(explicit?: number): number {
  if (typeof explicit === "number" && Number.isFinite(explicit) && explicit > 0) {
    return Math.round(explicit);
  }
  const raw = Number(process.env.OLLAMA_CONTEXT_LENGTH);
  if (Number.isFinite(raw) && raw > 0) {
    return Math.round(raw);
  }
  return DEFAULT_OLLAMA_NUM_CTX;
}

export function stripControlTokens(raw: string): string {
  return String(raw || "").replace(CONTROL_TOKEN_RE, "");
}

/**
 * Cleans <think> blocks, control tokens (<|...|>) and markdown fences, then recovers
 * the first balanced JSON object or array if surrounding prose leaked in.
 */
export function extractJsonPayload(raw: string): string {
  let txt = stripControlTokens(raw).replace(THINK_BLOCK_RE, "").trim();
  if (txt.startsWith("```")) {
    const lines = txt.split(/\r?\n/);
    if (lines.length > 0 && lines[0].startsWith("```")) {
      lines.shift();
    }
    if (lines.length > 0 && lines[lines.length - 1].trim() === "```") {
      lines.pop();
    }
    txt = lines.join("\n").trim();
  }
  if (!txt) return "";

  try {
    JSON.parse(txt);
    return txt;
  } catch {
    // Fall through to balanced JSON object/array extraction
  }

  for (let i = 0; i < txt.length; i++) {
    const startChar = txt[i];
    if (startChar !== "{" && startChar !== "[") continue;
    const endChar = startChar === "{" ? "}" : "]";
    let depth = 0;
    let inString = false;
    let escaped = false;

    for (let j = i; j < txt.length; j++) {
      const ch = txt[j];
      if (inString) {
        if (escaped) {
          escaped = false;
        } else if (ch === "\\") {
          escaped = true;
        } else if (ch === '"') {
          inString = false;
        }
        continue;
      }
      if (ch === '"') {
        inString = true;
      } else if (ch === startChar) {
        depth++;
      } else if (ch === endChar) {
        depth--;
        if (depth === 0) {
          const candidate = txt.slice(i, j + 1);
          try {
            JSON.parse(candidate);
            return candidate;
          } catch {
            break;
          }
        }
      }
    }
  }

  return txt;
}

export function isThinkUnsupportedError(err: unknown): boolean {
  const status = Number(
    (err as any)?.status_code ?? (err as any)?.status ?? (err as any)?.code,
  );
  const msg = (err instanceof Error ? err.message : String(err ?? "")).toLowerCase();
  const isBadRequest = status === 400 || msg.includes("400") || msg.includes("invalid");
  return isBadRequest && msg.includes("think");
}

export function isTransientOllamaError(err: unknown): boolean {
  const status = Number(
    (err as any)?.status_code ?? (err as any)?.status ?? (err as any)?.code,
  );
  if (TRANSIENT_STATUS_CODES.has(status)) return true;
  if (err instanceof Error && err.name === "AbortError") return true;
  const msg = err instanceof Error ? err.message : String(err ?? "");
  return TRANSIENT_MESSAGE_PATTERN.test(msg);
}

function parseRetryAfterMs(err: unknown): number | undefined {
  const raw =
    (err as any)?.headers?.get?.("retry-after") ??
    (err as any)?.headers?.["retry-after"] ??
    (err as any)?.headers?.["Retry-After"];
  if (raw === undefined || raw === null) return undefined;
  const seconds = Number(raw);
  if (Number.isFinite(seconds) && seconds >= 0) {
    return Math.round(seconds * 1000);
  }
  return undefined;
}

export async function retryOllamaOperation<T>(
  op: () => Promise<T>,
  opts?: {
    maxRetries?: number;
    baseDelayMs?: number;
    label?: string;
  },
): Promise<T> {
  const maxRetries = Math.max(0, opts?.maxRetries ?? 3);
  const baseDelayMs = Math.max(0, opts?.baseDelayMs ?? 1500);
  let lastError: unknown;

  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    try {
      return await op();
    } catch (err) {
      lastError = err;
      if (!isTransientOllamaError(err) || attempt >= maxRetries) {
        throw err;
      }
      const retryAfterMs = parseRetryAfterMs(err);
      const backoffMs =
        baseDelayMs === 0
          ? 0
          : retryAfterMs ??
            Math.min(15000, baseDelayMs * Math.pow(2, attempt)) +
              Math.round(Math.random() * 400);
      const label = opts?.label ? `[${opts.label}] ` : "[ollama] ";
      console.warn(
        `⚠️ ${label}Transient error (attempt ${attempt + 1}/${maxRetries + 1}): ${
          err instanceof Error ? err.message : String(err)
        }. Retrying in ${backoffMs}ms...`,
      );
      if (backoffMs > 0) {
        await new Promise((resolve) => setTimeout(resolve, backoffMs));
      }
    }
  }

  throw lastError;
}

export function isOllamaCloudOffPeak(nowUtc: Date = new Date()): boolean {
  const day = nowUtc.getUTCDay(); // 0=Sun, 6=Sat
  if (day === 0 || day === 6) return true;
  const hour = nowUtc.getUTCHours();
  return !(hour >= 12 && hour < 18);
}

export function lookupOllamaCloudRatePer1M(
  model: string,
  nowUtc: Date = new Date(),
): readonly [number, number, number] {
  const base = stripOllamaCloudSuffix(model).toLowerCase();
  let matchedKey = "";
  if (OLLAMA_CLOUD_RATES_PER_1M[base]) {
    matchedKey = base;
  } else {
    const stem = base.split(":", 1)[0];
    if (OLLAMA_CLOUD_RATES_PER_1M[stem]) {
      matchedKey = stem;
    }
  }
  const rates = OLLAMA_CLOUD_RATES_PER_1M[matchedKey] ?? [0.5, 0.05, 2.0];
  if (
    OLLAMA_CLOUD_OFF_PEAK_MODELS.has(matchedKey) &&
    isOllamaCloudOffPeak(nowUtc)
  ) {
    return [rates[0] * 0.5, rates[1] * 0.5, rates[2] * 0.5];
  }
  return rates;
}
