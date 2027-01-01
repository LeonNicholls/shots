import crypto from "node:crypto";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import { z } from "zod";
import type { LLMProvider } from "../types/providers";
import { writeJsonAtomic } from "./atomic-json";

export interface GenreRouterEntry {
  route: string;
  positiveCues: string;
  disambiguation: string;
  indexRelPath: string;
}

export interface FamilyIndexCard {
  id: string;
  style: string;
  secondaryRoutes: string;
  tempoKey: string;
  moodArc: string;
  vocalCue: string;
  corePalette: string;
  templateRelPath: string;
}

export interface RewriteMusicCaptionInput {
  caption: string;
  lyrics?: string;
  instrumental?: boolean;
  durationSeconds?: number;
  constraints?: string;
}

export interface RewriteMusicCaptionResult {
  rewrittenCaption: string;
  fromCache: boolean;
  usedFallback: boolean;
  primaryFamily?: string;
  secondaryFamily?: string;
  selectedTemplates?: string[];
  validationRepaired?: boolean;
}

export interface MusicCaptionRewriterOptions {
  skillDir?: string;
  cachePath?: string;
}

const DEFAULT_SKILL_DIR = path.resolve("references/music-caption-rewriter");

const RouteSchema = z.object({
  primary_family: z.string(),
  secondary_family: z.string().nullable().optional(),
  brief: z.object({
    macro_genre: z.string(),
    mood_arc: z.string(),
    tempo_groove: z.string(),
    vocal_mode: z.string(),
    core_instruments: z.string(),
    section_plan: z.string(),
    exclusions: z.string().optional(),
  }),
});

const SelectionSchema = z.object({
  foundation_id: z.string(),
  modifier_id: z.string().nullable().optional(),
  arrangement_id: z.string().nullable().optional(),
});

function splitMarkdownRow(line: string): string[] {
  const trimmed = line.trim();
  if (!trimmed.startsWith("|") || !trimmed.endsWith("|")) return [];
  return trimmed
    .slice(1, -1)
    .split("|")
    .map((c) => c.trim());
}

function stripBackticks(value: string): string {
  return value.replace(/^`+|`+$/g, "").trim();
}

/**
 * Parses the `## Family map` table from `references/music-caption-rewriter/references/genre-router.md`.
 */
export function parseGenreRouter(markdown: string): GenreRouterEntry[] {
  const lines = markdown.split(/\r?\n/);
  const headerIdx = lines.findIndex((l) => l.trim().startsWith("| Route |"));
  if (headerIdx < 0) return [];

  const entries: GenreRouterEntry[] = [];
  for (let i = headerIdx + 2; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line.startsWith("|")) break;
    const cols = splitMarkdownRow(line);
    if (cols.length < 4) continue;
    const route = stripBackticks(cols[0]);
    const positiveCues = cols[1];
    const disambiguation = cols[2];
    const linkMatch = cols[3].match(/\(([^)]+)\)/);
    const indexRelPath = linkMatch ? linkMatch[1].trim() : stripBackticks(cols[3]);
    if (!route || !indexRelPath) continue;
    entries.push({ route, positiveCues, disambiguation, indexRelPath });
  }
  return entries;
}

/**
 * Parses the compact style card table from a single `references/index-<family>.md` file.
 */
export function parseFamilyIndex(markdown: string): FamilyIndexCard[] {
  const lines = markdown.split(/\r?\n/);
  const headerIdx = lines.findIndex((l) => l.trim().startsWith("| ID |"));
  if (headerIdx < 0) return [];

  const cards: FamilyIndexCard[] = [];
  for (let i = headerIdx + 2; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line.startsWith("|")) break;
    const cols = splitMarkdownRow(line);
    if (cols.length < 8) continue;
    const id = stripBackticks(cols[0]);
    const templateRelPath = stripBackticks(cols[7]);
    if (!id || !templateRelPath) continue;
    cards.push({
      id,
      style: cols[1],
      secondaryRoutes: cols[2],
      tempoKey: cols[3],
      moodArc: cols[4],
      vocalCue: cols[5],
      corePalette: cols[6],
      templateRelPath,
    });
  }
  return cards;
}

/**
 * Separates bracketed structural/control tags (executable directives) from plain
 * lyric text so non-tag lyric content is never quoted or reproduced inside captions.
 */
export function extractLyricDirectives(lyrics?: string): {
  sectionTags: string[];
  nonTagLines: string[];
} {
  if (!lyrics || !lyrics.trim()) {
    return { sectionTags: [], nonTagLines: [] };
  }
  const sectionTags: string[] = [];
  const nonTagLines: string[] = [];
  for (const rawLine of lyrics.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line) continue;
    const tagMatches = line.match(/\[[^\]]+\]/g);
    if (tagMatches) {
      for (const t of tagMatches) {
        sectionTags.push(t.trim());
      }
    }
    const stripped = line.replace(/\[[^\]]+\]/g, "").trim();
    if (stripped.length > 0) {
      nonTagLines.push(stripped);
    }
  }
  return { sectionTags, nonTagLines };
}

/**
 * Normalizes the three required headings to `### Global Metadata`, `### Vocal Details`,
 * and `### Arrangement` if the model emitted colon or alternate heading prefixes.
 */
export function normalizeCaptionHeadings(raw: string): string {
  let text = raw.trim();
  const replacements: Array<[RegExp, string]> = [
    [/^(?:#{1,4}\s*|\*\*)?Global Metadata(?:\*\*)?\s*:?\s*$/gim, "### Global Metadata"],
    [/^(?:#{1,4}\s*|\*\*)?Vocal Details(?:\*\*)?\s*:?\s*$/gim, "### Vocal Details"],
    [/^(?:#{1,4}\s*|\*\*)?Arrangement(?:\*\*)?\s*:?\s*$/gim, "### Arrangement"],
  ];
  for (const [pattern, target] of replacements) {
    text = text.replace(pattern, target);
  }
  return text;
}

function countWords(text: string): number {
  const matches = text.match(/\b[\w'-]+\b/g);
  return matches ? matches.length : 0;
}

/**
 * Validates a rewritten MiniMax Music 3 structured caption against the SKILL.md
 * output contract and explicit user constraints.
 */
export function validateRewrittenCaption(
  text: string,
  input: RewriteMusicCaptionInput,
  selectedIds: string[] = [],
): { ok: boolean; errors: string[] } {
  const errors: string[] = [];
  const trimmed = text.trim();

  if (!trimmed) {
    return { ok: false, errors: ["Caption is empty."] };
  }
  if (trimmed.includes("```")) {
    errors.push("Caption must not contain markdown code fences.");
  }

  // Exact three required headings in order
  const gIdx = trimmed.indexOf("### Global Metadata");
  const vIdx = trimmed.indexOf("### Vocal Details");
  const aIdx = trimmed.indexOf("### Arrangement");
  if (gIdx < 0) errors.push('Missing heading "### Global Metadata".');
  if (vIdx < 0) errors.push('Missing heading "### Vocal Details".');
  if (aIdx < 0) errors.push('Missing heading "### Arrangement".');
  if (gIdx >= 0 && vIdx >= 0 && aIdx >= 0 && !(gIdx < vIdx && vIdx < aIdx)) {
    errors.push(
      "Headings must appear in order: Global Metadata, Vocal Details, Arrangement.",
    );
  }

  // Reject leaked template paths or IDs
  if (/templates\//i.test(trimmed)) {
    errors.push("Caption must not reference template file paths.");
  }
  if (/\b[a-z0-9-]+_\d{4}\b/i.test(trimmed)) {
    errors.push("Caption must not leak template IDs.");
  }
  for (const id of selectedIds) {
    if (id && trimmed.toLowerCase().includes(id.toLowerCase())) {
      errors.push(`Caption leaked selected template ID "${id}".`);
    }
  }

  // Reject verbatim leaked non-tag lyric lines (>= 4 words)
  const { nonTagLines } = extractLyricDirectives(input.lyrics);
  const lowerCaption = trimmed.toLowerCase();
  for (const line of nonTagLines) {
    const words = line.toLowerCase().match(/\b[\w'-]+\b/g) || [];
    if (words.length >= 4 && lowerCaption.includes(line.toLowerCase())) {
      errors.push("Caption must not quote or reproduce lyric lines.");
      break;
    }
  }

  // Enforce instrumental lock inside Vocal Details section
  if (input.instrumental === true && vIdx >= 0 && aIdx > vIdx) {
    const vocalSection = trimmed
      .slice(vIdx + "### Vocal Details".length, aIdx)
      .toLowerCase();
    const declaresInstrumental =
      /\binstrumental\b|\bno vocals?\b|\bwithout vocals?\b|\bnon-vocal\b|\bno singing\b/.test(
        vocalSection,
      );
    if (!declaresInstrumental) {
      errors.push(
        "Instrumental request must explicitly state instrumental / no vocals in Vocal Details.",
      );
    }
    const contradictsInstrumental =
      /\bsinger a\b|\blead vocalist\b|\bmale lead\b|\bfemale lead\b|\bbelting\b|\bsung by\b|\brapping\b|\brapped\b/.test(
        vocalSection,
      );
    if (contradictsInstrumental) {
      errors.push(
        "Instrumental request must not describe a singing lead vocalist in Vocal Details.",
      );
    }
  }

  const wc = countWords(trimmed);
  if (wc < 80 || wc > 650) {
    errors.push(
      `Caption word count (${wc}) is outside acceptable bounds (80-650 words; target 250-450).`,
    );
  }

  return { ok: errors.length === 0, errors };
}

/**
 * Deterministic, valid 3-section MiniMax Music 3 caption fallback used when
 * `--no-rewrite-music` is specified or no LLM provider is available.
 */
export function buildFallbackMiniMaxCaption(
  input: RewriteMusicCaptionInput,
): string {
  const cue = input.caption.trim() || "Subtle cinematic underscoring cue";
  const isInstrumental = input.instrumental !== false;
  const duration = Math.max(10, Math.round(input.durationSeconds ?? 45));
  const { sectionTags } = extractLyricDirectives(input.lyrics);
  const tagList =
    sectionTags.length > 0
      ? sectionTags.join(", ")
      : duration < 25
        ? "[Intro], [Instrumental], [Outro]"
        : duration <= 90
          ? "[Intro], [Instrumental], [Bridge], [Instrumental], [Outro]"
          : "[Intro], [Verse], [Instrumental], [Bridge], [Solo], [Outro]";

  const tempoDesc =
    duration < 25
      ? "slow, unhurried pulse with restrained phrasing"
      : "measured, steady cinematic pacing suited to picture underscore";

  const vocalBlock = isInstrumental
    ? "This cue is strictly instrumental with no vocals, no singing, and no choir. The melodic and textural focus is carried entirely by the acoustic and electronic underscore instruments described above, leaving clear midrange space for spoken dialogue."
    : "Sparse, restrained vocal texture sitting softly behind the instrumental bed with natural breathy timbre, minimal processing, gentle room ambience, and no intrusive dense harmonies.";

  const constraintLine = input.constraints?.trim()
    ? ` Production constraints: ${input.constraints.trim()}.`
    : "";

  return [
    "### Global Metadata",
    `Film score and atmospheric underscore rooted in the brief: ${cue}. Built around a ${tempoDesc} across approximately ${duration} seconds with cohesive tonal stability and clean dynamic headroom. Emotional progression moves from an understated opening bed into a modest central swell before resolving quietly back into negative space. Clean modern cinema production with wide stereo depth, warm low-mid control, subtle natural hall ambience, and restrained transient sharpness so the track sits smoothly under picture and dialogue.${constraintLine}`,
    "",
    "### Vocal Details",
    vocalBlock,
    "",
    "### Arrangement",
    `Structured across the timeline (${tagList}). Intro: establishes the primary harmonic bed and room ambience softly from silence, letting sustained tones settle into the stereo field without abrupt attacks. Main Instrumental / Development: introduces the core textural pulse and gentle secondary layers from the brief, gradually thickening midrange harmonic weight while keeping dynamics disciplined and uncluttered. Bridge / Shift: briefly pulls back secondary motion to expose the foundational motif and create subtle dramatic suspension. Return / Build: restores the primary instrumental texture with slightly fuller stereo width and controlled low-end warmth, peaking smoothly rather than aggressively. Outro: peels back secondary elements in sequence and lets the core harmonic bed decay cleanly into a natural, unresolved tail ready for picture fade-out.`,
  ].join("\n");
}

function buildCacheKey(input: RewriteMusicCaptionInput): string {
  const durationBucket =
    input.durationSeconds !== undefined
      ? Math.round(input.durationSeconds / 5) * 5
      : null;
  const payload = JSON.stringify({
    caption: input.caption.trim(),
    lyrics: input.lyrics?.trim() || "",
    instrumental: input.instrumental ?? null,
    durationBucket,
    constraints: input.constraints?.trim() || "",
  });
  return crypto.createHash("sha256").update(payload).digest("hex");
}

/**
 * Progressive-disclosure MiniMax Music 3 caption rewriter implementing
 * `references/music-caption-rewriter/SKILL.md` directly over local markdown/text files.
 */
export class MusicCaptionRewriter {
  private skillDir: string;
  private cachePath?: string;
  private usedLlm = false;

  constructor(
    private llmProvider?: LLMProvider,
    options?: MusicCaptionRewriterOptions,
  ) {
    this.skillDir = options?.skillDir
      ? path.resolve(options.skillDir)
      : DEFAULT_SKILL_DIR;
    this.cachePath = options?.cachePath;
  }

  /**
   * Unloads local Ollama LLM weights if this rewriter performed at least one live LLM call.
   */
  async unloadIfUsed(): Promise<void> {
    if (!this.usedLlm) return;
    this.usedLlm = false;
    await this.llmProvider?.unload?.();
  }

  private async readCache(): Promise<Record<string, RewriteMusicCaptionResult>> {
    if (!this.cachePath || !fsSync.existsSync(this.cachePath)) return {};
    try {
      const raw = await fs.readFile(this.cachePath, "utf-8");
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch {
      return {};
    }
  }

  private async writeCacheEntry(
    key: string,
    entry: RewriteMusicCaptionResult,
  ): Promise<void> {
    if (!this.cachePath) return;
    const cache = await this.readCache();
    cache[key] = { ...entry, fromCache: true };
    await writeJsonAtomic(this.cachePath, cache);
  }

  async rewrite(
    input: RewriteMusicCaptionInput,
  ): Promise<RewriteMusicCaptionResult> {
    const cacheKey = buildCacheKey(input);
    const cache = await this.readCache();
    if (cache[cacheKey]?.rewrittenCaption) {
      return { ...cache[cacheKey], fromCache: true };
    }

    if (!this.llmProvider) {
      return {
        rewrittenCaption: buildFallbackMiniMaxCaption(input),
        fromCache: false,
        usedFallback: true,
      };
    }

    const refsDir = path.join(this.skillDir, "references");
    const templatesRoot = path.resolve(this.skillDir, "templates");
    const routerPath = path.join(refsDir, "genre-router.md");

    let routerEntries: GenreRouterEntry[];
    try {
      const routerMd = await fs.readFile(routerPath, "utf-8");
      routerEntries = parseGenreRouter(routerMd);
    } catch {
      return {
        rewrittenCaption: buildFallbackMiniMaxCaption(input),
        fromCache: false,
        usedFallback: true,
      };
    }
    if (routerEntries.length === 0) {
      return {
        rewrittenCaption: buildFallbackMiniMaxCaption(input),
        fromCache: false,
        usedFallback: true,
      };
    }

    const routeMap = new Map(routerEntries.map((e) => [e.route, e]));
    const { sectionTags } = extractLyricDirectives(input.lyrics);
    const instrumentalNote =
      input.instrumental === true
        ? "STRICT INSTRUMENTAL (no vocals, no singing, no choir)."
        : input.instrumental === false
          ? "Vocals allowed if implied by brief."
          : "Vocal presence unspecified; keep conservative/instrumental for film score cues unless vocals are requested.";

    // Stage 1: Route via genre-router.md and construct internal Music Brief
    const routerSummary = routerEntries
      .map(
        (e) =>
          `- ${e.route}: ${e.positiveCues} (${e.disambiguation})`,
      )
      .join("\n");

    const stage1Prompt = [
      `Music Brief input:`,
      `Caption: ${input.caption}`,
      sectionTags.length > 0
        ? `Bracketed lyric section tags: ${sectionTags.join(" ")}`
        : "Bracketed lyric section tags: (none)",
      `Duration target: ${input.durationSeconds ? `${Math.round(input.durationSeconds)}s` : "unspecified"}`,
      `Vocal constraint: ${instrumentalNote}`,
      input.constraints ? `Extra constraints: ${input.constraints}` : "",
      "",
      "Available style families (choose primary_family and optional secondary_family only from this exact list):",
      routerSummary,
    ]
      .filter(Boolean)
      .join("\n");

    const stage1Sys =
      "You are the routing stage of the MiniMax Music 3 caption rewriter. Choose 1 primary style family and at most 1 secondary family for an explicit fusion. Favor genre, groove, and instrumentation over generic mood words. Return JSON matching the schema.";

    let routed: z.infer<typeof RouteSchema>;
    try {
      this.usedLlm = true;
      routed = await this.llmProvider.generateObject(
        stage1Prompt,
        RouteSchema,
        stage1Sys,
      );
    } catch {
      return {
        rewrittenCaption: buildFallbackMiniMaxCaption(input),
        fromCache: false,
        usedFallback: true,
      };
    }

    const fallbackPrimary = /orchestr|score|cinematic|trailer|symphon/i.test(
      input.caption,
    )
      ? "cinematic-orchestral-epic"
      : "general-pop-ballad";
    const primaryFamily = routeMap.has(routed.primary_family)
      ? routed.primary_family
      : routeMap.has(fallbackPrimary)
        ? fallbackPrimary
        : routerEntries[0].route;
    const secondaryFamily =
      routed.secondary_family &&
      routed.secondary_family !== primaryFamily &&
      routeMap.has(routed.secondary_family)
        ? routed.secondary_family
        : undefined;

    // Stage 2: Read ONLY the 1–2 selected index-*.md files and pick 1–3 distinct card IDs
    const selectedFamilies = secondaryFamily
      ? [primaryFamily, secondaryFamily]
      : [primaryFamily];
    const cardMap = new Map<string, FamilyIndexCard>();
    const indexBlocks: string[] = [];

    for (const fam of selectedFamilies) {
      const entry = routeMap.get(fam);
      if (!entry) continue;
      const idxPath = path.resolve(refsDir, entry.indexRelPath);
      if (!idxPath.startsWith(path.resolve(refsDir) + path.sep)) continue;
      const idxMd = await fs.readFile(idxPath, "utf-8");
      const cards = parseFamilyIndex(idxMd);
      for (const card of cards) {
        if (!cardMap.has(card.id)) {
          cardMap.set(card.id, card);
        }
      }
      indexBlocks.push(
        `### Family: ${fam}\n` +
          cards
            .map(
              (c) =>
                `- ${c.id} | ${c.style} | ${c.tempoKey} | Vocal: ${c.vocalCue} | Palette: ${c.corePalette}`,
            )
            .join("\n"),
      );
    }

    if (cardMap.size === 0) {
      return {
        rewrittenCaption: buildFallbackMiniMaxCaption(input),
        fromCache: false,
        usedFallback: true,
        primaryFamily,
        secondaryFamily,
      };
    }

    const stage2Prompt = [
      `Music Brief:`,
      JSON.stringify(routed.brief, null, 2),
      `Original Caption: ${input.caption}`,
      `Vocal constraint: ${instrumentalNote}`,
      "",
      "Select 1 to 3 distinct reference card IDs by role (foundation_id required, modifier_id optional, arrangement_id optional). Use ONLY exact IDs listed below:",
      indexBlocks.join("\n\n"),
    ].join("\n");

    const stage2Sys =
      "You select 1-3 distinct reference cards with roles Foundation (overall identity), Modifier (secondary texture/color), and Arrangement (timeline/energy contour). Penalize direct conflicts with explicit constraints. Return JSON matching the schema.";

    let selection: z.infer<typeof SelectionSchema>;
    try {
      this.usedLlm = true;
      selection = await this.llmProvider.generateObject(
        stage2Prompt,
        SelectionSchema,
        stage2Sys,
      );
    } catch {
      const firstId = Array.from(cardMap.keys())[0];
      selection = { foundation_id: firstId };
    }

    const chosenIds: string[] = [];
    for (const candidate of [
      selection.foundation_id,
      selection.modifier_id,
      selection.arrangement_id,
    ]) {
      if (
        candidate &&
        cardMap.has(candidate) &&
        !chosenIds.includes(candidate) &&
        chosenIds.length < 3
      ) {
        chosenIds.push(candidate);
      }
    }
    if (chosenIds.length === 0) {
      chosenIds.push(Array.from(cardMap.keys())[0]);
    }

    // Stage 3: Read ONLY the 1–3 chosen full template files
    const roleLabels = ["Foundation", "Modifier", "Arrangement"];
    const refExcerpts: string[] = [];
    for (let i = 0; i < chosenIds.length; i++) {
      const card = cardMap.get(chosenIds[i])!;
      const tplPath = path.resolve(this.skillDir, card.templateRelPath);
      if (!tplPath.startsWith(templatesRoot + path.sep)) continue;
      try {
        const tplText = await fs.readFile(tplPath, "utf-8");
        refExcerpts.push(
          `[${roleLabels[i]} Reference]\n${tplText.trim()}`,
        );
      } catch {
        // Skip unreadable template
      }
    }

    const stage3Sys = [
      "You are the synthesis stage of the MiniMax Music 3 caption rewriter.",
      "Output ONLY a new English structured caption with EXACTLY these three headings in order:",
      "### Global Metadata",
      "### Vocal Details",
      "### Arrangement",
      "Rules:",
      "- Target 250-450 English words total. No markdown code fences, no song title, no reasoning trace.",
      "- NEVER include any template ID, filename, or templates/ path.",
      "- NEVER copy sentences or a complete template structure; synthesize freshly around the user's Music Brief.",
      "- NEVER quote, paraphrase, or summarize lyric text; use only bracketed section tags as structural directives.",
      "- Do not invent exact BPM or key unless explicit or clearly justified.",
      "- Preserve explicit instrumental/no-vocal constraints strictly inside Vocal Details.",
      "- Make Arrangement a readable section-by-section timeline detailing entrances, changes, energy arc, and exits.",
      "- Use the exact provided bracketed section tags in Arrangement (do NOT invent timestamps like [0:00 - 0:30] or rename section tags).",
    ].join("\n");

    const stage3Prompt = [
      `User Caption: ${input.caption}`,
      sectionTags.length > 0
        ? `Section tags to follow in Arrangement: ${sectionTags.join(" -> ")}`
        : "Section tags: choose an appropriate concise timeline for the duration.",
      `Duration target: ${input.durationSeconds ? `${Math.round(input.durationSeconds)}s` : "unspecified"}`,
      `Vocal constraint: ${instrumentalNote}`,
      input.constraints ? `Extra constraints: ${input.constraints}` : "",
      "",
      `Synthesized Music Brief: ${JSON.stringify(routed.brief)}`,
      "",
      "Reference inspiration (do NOT copy sentences, IDs, or unsupported vocalist/key/BPM details):",
      refExcerpts.join("\n\n---\n\n"),
    ]
      .filter(Boolean)
      .join("\n");

    let candidateText = "";
    try {
      this.usedLlm = true;
      candidateText = normalizeCaptionHeadings(
        await this.llmProvider.generateText(stage3Prompt, stage3Sys),
      );
    } catch {
      return {
        rewrittenCaption: buildFallbackMiniMaxCaption(input),
        fromCache: false,
        usedFallback: true,
        primaryFamily,
        secondaryFamily,
        selectedTemplates: chosenIds,
      };
    }

    let check = validateRewrittenCaption(candidateText, input, chosenIds);
    let validationRepaired = false;

    // Stage 4: Single targeted repair pass if any validation check fails
    if (!check.ok) {
      const repairPrompt = [
        "Fix every validation error below and return ONLY the corrected caption with exact headings (### Global Metadata, ### Vocal Details, ### Arrangement):",
        check.errors.map((e) => `- ${e}`).join("\n"),
        "",
        `Vocal constraint: ${instrumentalNote}`,
        "Draft caption:",
        candidateText,
      ].join("\n");

      try {
        this.usedLlm = true;
        candidateText = normalizeCaptionHeadings(
          await this.llmProvider.generateText(repairPrompt, stage3Sys),
        );
        check = validateRewrittenCaption(candidateText, input, chosenIds);
        validationRepaired = true;
      } catch {
        check = { ok: false, errors: ["Repair call failed."] };
      }
    }

    if (!check.ok) {
      return {
        rewrittenCaption: buildFallbackMiniMaxCaption(input),
        fromCache: false,
        usedFallback: true,
        primaryFamily,
        secondaryFamily,
        selectedTemplates: chosenIds,
        validationRepaired,
      };
    }

    const result: RewriteMusicCaptionResult = {
      rewrittenCaption: candidateText,
      fromCache: false,
      usedFallback: false,
      primaryFamily,
      secondaryFamily,
      selectedTemplates: chosenIds,
      validationRepaired,
    };
    await this.writeCacheEntry(cacheKey, result);
    return result;
  }
}
