import fs from "node:fs/promises";
import fsSync from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DirectorOrchestrator } from "../src/pipeline/director-orchestrator";
import {
  loadSeriesVoiceCastSync,
  resolveVoiceRef,
  saveSeriesVoiceCast,
} from "../src/pipeline/director/voice-utils";
import { DirectorSequence } from "../src/schemas/director-sequence";
import { RenderManifest } from "../src/schemas/render-manifest";
import { ImageProvider, LLMProvider } from "../src/types/providers";
import { VaultManager, resolveSeriesVaultPath } from "../src/utils/vault-manager";

function makeStubLlm(): LLMProvider {
  return {
    apiKey: "",
    generateText: async () => "optimized prompt",
    generateObject: async () => ({} as any),
  } as unknown as LLMProvider;
}

function makeSequence(movieId: string, seriesId?: string): DirectorSequence {
  return {
    movie_id: movieId,
    metadata: {
      title: `Episode ${movieId}`,
      global_style: "Cinematic",
      ...(seriesId ? { series: { series_id: seriesId, episode: 1 } } : {}),
    },
    characters: [
      {
        id: "HANNAH_HALVORSEN",
        dna_prompt: "Early 40s Scandinavian-American woman in ivory silk gown",
        sex: "female",
        age: "42",
      },
    ],
    locations: [
      {
        id: "PENTHOUSE_SUITE",
        description: "Luxury penthouse anniversary salon",
      },
    ],
    props: [
      {
        id: "ESCROW_DEED",
        prompt: "Cream ivory escrow deed envelope",
        placement: "supper_table_zone",
      },
    ],
    scenes: [
      {
        scene_id: "scene_01",
        location_id: "PENTHOUSE_SUITE",
        standing_set_id: "penthouse_salon",
        synopsis: "Hannah inspects the deed.",
        shots: [],
      },
    ],
  };
}

function makeManifest(movieId: string): RenderManifest {
  return {
    movie_id: movieId,
    location_ref_path: "location_ref_penthouse_salon.png",
    location_ref_paths: {
      penthouse_salon: "location_ref_penthouse_salon.png",
    },
    shots: [],
  };
}

describe("Series Vault continuity across multi-episode Director runs", () => {
  const tempDirs: string[] = [];

  afterEach(async () => {
    for (const d of tempDirs.splice(0)) {
      await fs.rm(d, { recursive: true, force: true });
    }
  });

  it("resolves vault path precedence (disable > explicit > auto series_id > movie fallback)", async () => {
    const tmp = await fs.mkdtemp(path.join(os.tmpdir(), "shots-sv-"));
    tempDirs.push(tmp);

    // 1. Auto-uses <out>/series/<series_id>/vault when series_id is present
    expect(
      resolveSeriesVaultPath(tmp, "ep01", { seriesId: "compliments_of_the_house" }),
    ).toBe(path.join(tmp, "series", "compliments_of_the_house", "vault"));

    // 2. Explicit seriesVaultDir overrides auto seriesId
    const customVault = path.join(tmp, "custom_shared_vault");
    expect(
      resolveSeriesVaultPath(tmp, "ep01", {
        seriesId: "compliments_of_the_house",
        seriesVaultDir: customVault,
      }),
    ).toBe(path.resolve(customVault));

    // 3. disableSeriesVault isolates to <out>/<movie_id>/vault
    expect(
      resolveSeriesVaultPath(tmp, "ep01", {
        seriesId: "compliments_of_the_house",
        seriesVaultDir: customVault,
        disableSeriesVault: true,
      }),
    ).toBe(path.join(tmp, "ep01", "vault"));

    // 4. Non-series fallback uses <out>/<movie_id>/vault
    expect(resolveSeriesVaultPath(tmp, "ep01", {})).toBe(
      path.join(tmp, "ep01", "vault"),
    );

    // VaultManager with explicitVaultPath initializes all subdirectories including voices/
    const vm = new VaultManager(tmp, "ep01", path.join(tmp, "series", "s1", "vault"));
    await vm.initialize();
    for (const sub of ["characters", "locations", "blocking", "props", "voices"]) {
      expect(fsSync.existsSync(path.join(vm.getVaultPath(), sub))).toBe(true);
    }
  });

  it("persists and reuses voice_cast.json voice assignments across episodes", async () => {
    const tmp = await fs.mkdtemp(path.join(os.tmpdir(), "shots-voice-"));
    tempDirs.push(tmp);
    const sharedVault = path.join(tmp, "series", "glass_house", "vault");

    const seq1 = makeSequence("ep01", "glass_house");
    const seq2 = makeSequence("ep02", "glass_house");
    // Reverse order / shift catalog competition in episode 2
    seq2.characters.unshift({
      id: "SECOND_WOMAN",
      dna_prompt: "Younger woman in tailored suit",
      sex: "female",
      age: "28",
    });

    const ep1Voice = await resolveVoiceRef(
      undefined,
      seq1.characters[0],
      seq1,
      sharedVault,
    );
    expect(ep1Voice).toBeTruthy();

    const savedCast = loadSeriesVoiceCastSync(sharedVault);
    expect(savedCast.HANNAH_HALVORSEN).toBe(ep1Voice);

    // Ensure voice lock returns same path in ep02 even when another character took the first slot
    await saveSeriesVoiceCast(sharedVault, { SECOND_WOMAN: "voices/other.wav" });
    const ep2Voice = await resolveVoiceRef(
      undefined,
      seq2.characters[1],
      seq2,
      sharedVault,
    );
    expect(ep2Voice).toBe(ep1Voice);
  });

  it("reuses character DNA sheets, prop references, and realistic location plates across episodes", async () => {
    const tmp = await fs.mkdtemp(path.join(os.tmpdir(), "shots-assets-"));
    tempDirs.push(tmp);

    const pngStub = Buffer.from([
      0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x00,
    ]);
    const imageGenSpy = vi.fn(async () => pngStub);
    const imageProvider: ImageProvider = {
      generateImage: imageGenSpy,
    } as unknown as ImageProvider;

    const seq1 = makeSequence("ep01", "compliments_of_the_house");
    const seq2 = makeSequence("ep02", "compliments_of_the_house");

    const orch1 = new DirectorOrchestrator(makeStubLlm(), imageProvider, undefined, undefined, {
      outputDir: tmp,
      movieId: "ep01",
      qaEnabled: false,
      optimizePrompts: false,
    });
    const orch2 = new DirectorOrchestrator(makeStubLlm(), imageProvider, undefined, undefined, {
      outputDir: tmp,
      movieId: "ep02",
      qaEnabled: false,
      optimizePrompts: false,
    });

    const res1 = await orch1.generateAssets(seq1);
    expect(res1.generated_characters).toEqual(["HANNAH_HALVORSEN"]);
    expect(res1.generated_profiles).toEqual(["HANNAH_HALVORSEN"]);
    expect(res1.generated_props).toEqual(["ESCROW_DEED"]);
    expect(imageGenSpy).toHaveBeenCalledTimes(3);

    const sharedCharPath = path.join(
      tmp,
      "series",
      "compliments_of_the_house",
      "vault",
      "characters",
      "HANNAH_HALVORSEN",
      "dna_sheet.png",
    );
    expect(fsSync.existsSync(sharedCharPath)).toBe(true);

    // Ep 2 loads assets and companion side_profile.png from shared series vault with ZERO new image calls
    const res2 = await orch2.generateAssets(seq2);
    expect(res2.generated_characters).toEqual([]);
    expect(res2.cached_characters).toEqual(["HANNAH_HALVORSEN"]);
    expect(res2.cached_profiles).toEqual(["HANNAH_HALVORSEN"]);
    expect(res2.generated_props).toEqual([]);
    expect(res2.cached_props).toEqual(["ESCROW_DEED"]);
    expect(imageGenSpy).toHaveBeenCalledTimes(3);

    // Location plate caching across ep01 -> ep02
    const dir1 = path.join(tmp, "ep01", "director");
    const dir2 = path.join(tmp, "ep02", "director");
    await fs.mkdir(dir1, { recursive: true });
    await fs.mkdir(dir2, { recursive: true });
    await fs.writeFile(path.join(dir1, "location_ref_penthouse_salon.png"), pngStub);
    await fs.writeFile(path.join(dir2, "location_ref_penthouse_salon.png"), pngStub);

    const refineSpy = vi.fn(async () => pngStub);
    const fakeEditor = { refineRealism: refineSpy } as any;

    const locRes1 = await orch1.generateLocationRefs(seq1, makeManifest("ep01"), {
      mannequinEditor: fakeEditor,
      persistManifest: false,
    });
    expect(locRes1.locationRefRealisticBuf).toEqual(pngStub);
    expect(refineSpy).toHaveBeenCalledTimes(1);

    const sharedLocPlate = path.join(
      tmp,
      "series",
      "compliments_of_the_house",
      "vault",
      "locations",
      "penthouse_salon",
      "location_ref_realistic.png",
    );
    expect(fsSync.existsSync(sharedLocPlate)).toBe(true);

    const locRes2 = await orch2.generateLocationRefs(seq2, makeManifest("ep02"), {
      mannequinEditor: fakeEditor,
      persistManifest: false,
    });
    expect(locRes2.locationRefRealisticBuf).toEqual(pngStub);
    expect(fsSync.existsSync(path.join(dir2, "location_ref_realistic.png"))).toBe(true);
    expect(refineSpy).toHaveBeenCalledTimes(1);
  });
});
