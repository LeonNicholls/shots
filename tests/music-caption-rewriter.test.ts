import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import type { LLMProvider } from "../src/types/providers";
import {
  MusicCaptionRewriter,
  buildFallbackMiniMaxCaption,
  parseFamilyIndex,
  parseGenreRouter,
  validateRewrittenCaption,
} from "../src/utils/music-caption-rewriter";

const VALID_INSTRUMENTAL_CAPTION = [
  "### Global Metadata",
  "Chamber neo-classical film score and restrained dark ambient underscore. Measured, unhurried pacing with gentle pulse and spacious stereo depth. Opens in quiet suspended tension, deepens slightly through the midpoint with warm low strings and subtle harmonic friction, and recedes into a hushed unresolved tail. Clean modern acoustic production with close-miked bowed string texture, muted felt piano resonance, soft natural hall decay, and disciplined low-mid control so the score leaves clear midrange clarity for spoken dialogue.",
  "",
  "### Vocal Details",
  "Strictly instrumental with no vocals, no singing, and no choir. The melodic and textural lead role belongs to a muted solo cello supported by soft felt piano figures and sustained ambient string pads.",
  "",
  "### Arrangement",
  "Intro: begins from near silence with a single sustained low string drone and sparse natural hall ambience. Instrumental: enters with a subdued solo cello motif over gentle arpeggiated felt piano chords, keeping dynamics restrained and uncluttered while adding subtle distant contrabass warmth. Bridge: pulls away the piano motion to leave suspended high string harmonics and bare room resonance, building quiet dramatic anticipation. Return: reintroduces the cello line slightly fuller in stereo width with soft bowed swells underneath. Outro: sheds secondary harmonic layers gradually until only a fragile decaying string tone lingers into silence.",
].join("\n");

describe("MusicCaptionRewriter", () => {
  const realSkillDir = path.resolve("references/music-caption-rewriter");

  it("parses all 18 families from the real genre-router.md and cards from family index", async () => {
    const routerMd = await fs.readFile(
      path.join(realSkillDir, "references", "genre-router.md"),
      "utf-8",
    );
    const routes = parseGenreRouter(routerMd);
    expect(routes.length).toBe(18);
    expect(routes.some((r) => r.route === "cinematic-orchestral-epic")).toBe(true);

    const idxMd = await fs.readFile(
      path.join(realSkillDir, "references", "index-cinematic-orchestral-epic.md"),
      "utf-8",
    );
    const cards = parseFamilyIndex(idxMd);
    expect(cards.length).toBe(42);
    expect(cards[0].templateRelPath.startsWith("templates/")).toBe(true);
  });

  it("follows 3-step progressive disclosure, reads only router + selected indexes + 1-3 templates, caches results, and unloads LLM", async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "mcr-test-"));
    const cachePath = path.join(tmpDir, "cache.json");

    const readSpy = vi.spyOn(fs, "readFile");
    const mockLlm: LLMProvider = {
      generateObject: vi
        .fn()
        .mockResolvedValueOnce({
          primary_family: "cinematic-orchestral-epic",
          secondary_family: "nonexistent-family",
          brief: {
            macro_genre: "dark chamber film score",
            mood_arc: "tense stillness to quiet resolve",
            tempo_groove: "slow free pulse",
            vocal_mode: "strictly instrumental",
            core_instruments: "cello, felt piano",
            section_plan: "Intro -> Instrumental -> Bridge -> Outro",
            exclusions: "no vocals, no drums",
          },
        })
        .mockResolvedValueOnce({
          foundation_id: "cinematic-orchestral-ballad_0001",
          modifier_id: "hallucinated-id_9999",
          arrangement_id: "contemporary-classical-ambient-ballad_0001",
        }),
      generateText: vi.fn().mockResolvedValue(VALID_INSTRUMENTAL_CAPTION),
      unload: vi.fn().mockResolvedValue(undefined),
    };

    const rewriter = new MusicCaptionRewriter(mockLlm, {
      skillDir: realSkillDir,
      cachePath,
    });

    const input = {
      caption: "Tense dark chamber score with solo cello and felt piano",
      instrumental: true,
      durationSeconds: 45,
      lyrics: "[Intro]\n\n[Instrumental]\n\n[Bridge]\n\n[Outro]",
    };

    const first = await rewriter.rewrite(input);
    expect(first.usedFallback).toBe(false);
    expect(first.fromCache).toBe(false);
    expect(first.primaryFamily).toBe("cinematic-orchestral-epic");
    expect(first.secondaryFamily).toBeUndefined();
    expect(first.selectedTemplates).toEqual([
      "cinematic-orchestral-ballad_0001",
      "contemporary-classical-ambient-ballad_0001",
    ]);

    const readPaths = readSpy.mock.calls.map((c) => String(c[0]));
    const indexReads = readPaths.filter((p) => p.includes("index-"));
    const templateReads = readPaths.filter((p) =>
      p.includes(`${path.sep}templates${path.sep}`),
    );
    expect(indexReads.length).toBe(1);
    expect(templateReads.length).toBe(2);

    await rewriter.unloadIfUsed();
    expect(mockLlm.unload).toHaveBeenCalledTimes(1);
    await rewriter.unloadIfUsed();
    expect(mockLlm.unload).toHaveBeenCalledTimes(1);

    // Repeat call hits cache without invoking LLM
    const second = await rewriter.rewrite(input);
    expect(second.fromCache).toBe(true);
    expect(second.rewrittenCaption).toBe(first.rewrittenCaption);
    expect(mockLlm.generateObject).toHaveBeenCalledTimes(2);
    expect(mockLlm.generateText).toHaveBeenCalledTimes(1);

    readSpy.mockRestore();
    await fs.rm(tmpDir, { recursive: true, force: true });
  });

  it("validates headings, leaked template IDs, instrumental lock, leaked lyrics, and runs exactly 1 repair pass", async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "mcr-repair-"));
    const mockLlm: LLMProvider = {
      generateObject: vi
        .fn()
        .mockResolvedValueOnce({
          primary_family: "cinematic-orchestral-epic",
          brief: {
            macro_genre: "score",
            mood_arc: "tense",
            tempo_groove: "slow",
            vocal_mode: "instrumental",
            core_instruments: "strings",
            section_plan: "Intro -> Outro",
          },
        })
        .mockResolvedValueOnce({
          foundation_id: "cinematic-orchestral-ballad_0001",
        }),
      generateText: vi
        .fn()
        // First draft violates instrumental lock, leaks ID, and leaks lyric line
        .mockResolvedValueOnce(
          [
            "### Global Metadata",
            "Inspired by cinematic-orchestral-ballad_0001, midnight raindrops fall softly on the window glass.",
            "### Vocal Details",
            "Singer A male lead vocalist singing softly.",
            "### Arrangement",
            "Intro then outro.",
          ].join("\n"),
        )
        // Second (repair) pass fixes everything
        .mockResolvedValueOnce(VALID_INSTRUMENTAL_CAPTION),
    };

    const badCheck = validateRewrittenCaption(
      "### Global Metadata\ncinematic-orchestral-ballad_0001 midnight raindrops fall softly on the window glass\n### Vocal Details\nSinger A male lead vocalist.\n### Arrangement\nShort.",
      {
        caption: "test",
        instrumental: true,
        lyrics: "[Verse]\nMidnight raindrops fall softly on the window glass",
      },
      ["cinematic-orchestral-ballad_0001"],
    );
    expect(badCheck.ok).toBe(false);
    expect(badCheck.errors.some((e) => e.includes("template ID"))).toBe(true);
    expect(badCheck.errors.some((e) => e.includes("lyric"))).toBe(true);
    expect(badCheck.errors.some((e) => e.includes("instrumental"))).toBe(true);

    const rewriter = new MusicCaptionRewriter(mockLlm, {
      skillDir: realSkillDir,
      cachePath: path.join(tmpDir, "cache.json"),
    });
    const res = await rewriter.rewrite({
      caption: "Brooding string underscore",
      instrumental: true,
      lyrics: "[Verse]\nMidnight raindrops fall softly on the window glass",
      durationSeconds: 30,
    });
    expect(res.validationRepaired).toBe(true);
    expect(res.usedFallback).toBe(false);
    expect(mockLlm.generateText).toHaveBeenCalledTimes(2);

    await fs.rm(tmpDir, { recursive: true, force: true });
  });

  it("produces a valid fallback caption via buildFallbackMiniMaxCaption", () => {
    const fb = buildFallbackMiniMaxCaption({
      caption: "Minimalist tense pulsing low strings",
      instrumental: true,
      durationSeconds: 35,
    });
    const check = validateRewrittenCaption(fb, {
      caption: "Minimalist tense pulsing low strings",
      instrumental: true,
      durationSeconds: 35,
    });
    expect(check.ok).toBe(true);
  });
});
