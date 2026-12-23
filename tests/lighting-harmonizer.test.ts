import { describe, it, expect } from 'vitest';
import { createCanvas, loadImage } from 'canvas';
import { harmonizeShotLighting, measureLightingDiscrepancy, rgbToLab } from '../src/utils/lighting-harmonizer';

function makeFramePng(opts: {
  width?: number;
  height?: number;
  bgRgb: [number, number, number];
  charRgb: [number, number, number];
  lampHotspot?: boolean;
}): Buffer {
  const W = opts.width ?? 320;
  const H = opts.height ?? 180;
  const canvas = createCanvas(W, H);
  const ctx = canvas.getContext('2d');

  ctx.fillStyle = `rgb(${opts.bgRgb[0]}, ${opts.bgRgb[1]}, ${opts.bgRgb[2]})`;
  ctx.fillRect(0, 0, W, H);

  ctx.fillStyle = `rgb(${opts.charRgb[0]}, ${opts.charRgb[1]}, ${opts.charRgb[2]})`;
  ctx.fillRect(Math.round(W * 0.3), Math.round(H * 0.12), Math.round(W * 0.4), Math.round(H * 0.88));

  if (opts.lampHotspot) {
    ctx.fillStyle = 'rgb(245, 248, 245)';
    ctx.fillRect(Math.round(W * 0.82), Math.round(H * 0.68), Math.round(W * 0.14), Math.round(H * 0.24));
  }

  return canvas.toBuffer('image/png');
}

function makeIdPassPng(width = 320, height = 180): Buffer {
  const canvas = createCanvas(width, height);
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = 'rgb(0, 0, 0)';
  ctx.fillRect(0, 0, width, height);
  ctx.fillStyle = 'rgb(255, 0, 0)';
  ctx.fillRect(Math.round(width * 0.3), Math.round(height * 0.12), Math.round(width * 0.4), Math.round(height * 0.88));
  return canvas.toBuffer('image/png');
}

async function sampleRegionLab(buf: Buffer, x: number, y: number): Promise<{ L: number; a: number; b: number; r: number; g: number; bRgb: number }> {
  const img = await loadImage(buf);
  const canvas = createCanvas(img.width, img.height);
  const ctx = canvas.getContext('2d');
  ctx.drawImage(img, 0, 0);
  const data = ctx.getImageData(x, y, 1, 1).data;
  const lab = rgbToLab(data[0], data[1], data[2]);
  return { ...lab, r: data[0], g: data[1], bRgb: data[2] };
}

describe('LightingHarmonizer (CIE L*a*b* 3D-guided photometric lock)', () => {
  it('converges cool-cyan vs dim-amber styled shots with identical 3D beauty shading within tight Lab tolerance', async () => {
    const idPass = makeIdPassPng();
    const beautyCommon = makeFramePng({
      bgRgb: [22, 26, 22],
      charRgb: [110, 14, 6],
    });

    // Anchor shot (e.g. balanced cool-neutral interrogation look)
    const anchorStyled = makeFramePng({
      bgRgb: [22, 30, 27],
      charRgb: [86, 74, 65],
    });

    // Target shot drifted warm/dim amber (e.g. shot_018) despite identical 3D beauty illumination
    const driftedAmberStyled = makeFramePng({
      bgRgb: [25, 22, 16],
      charRgb: [68, 52, 38],
    });

    const harmonized = await harmonizeShotLighting(
      driftedAmberStyled,
      {
        shotId: 'shot_015',
        styledBuffer: anchorStyled,
        beautyBuffer: beautyCommon,
        idPassBuffer: idPass,
      },
      {
        targetBeauty: beautyCommon,
        targetIdPass: idPass,
      }
    );

    const anchorChar = await sampleRegionLab(anchorStyled, 160, 90);
    const targetChar = await sampleRegionLab(harmonized, 160, 90);
    const anchorBg = await sampleRegionLab(anchorStyled, 30, 30);
    const targetBg = await sampleRegionLab(harmonized, 30, 30);

    expect(Math.abs(targetChar.a - anchorChar.a)).toBeLessThan(2.5);
    expect(Math.abs(targetChar.b - anchorChar.b)).toBeLessThan(2.5);
    expect(Math.abs(targetChar.L - anchorChar.L)).toBeLessThan(3.5);
    expect(Math.abs(targetBg.a - anchorBg.a)).toBeLessThan(2.5);
    expect(Math.abs(targetBg.b - anchorBg.b)).toBeLessThan(2.5);
  });

  it('preserves bright practical lamp specular highlights without clipping or mask-edge halos', async () => {
    const idPass = makeIdPassPng();
    const beautyAnchor = makeFramePng({
      bgRgb: [22, 26, 22],
      charRgb: [110, 14, 6],
    });
    const beautyWithLamp = makeFramePng({
      bgRgb: [22, 26, 22],
      charRgb: [110, 14, 6],
      lampHotspot: true,
    });

    const anchorStyled = makeFramePng({
      bgRgb: [22, 30, 27],
      charRgb: [86, 74, 65],
    });
    const shotWithLampStyled = makeFramePng({
      bgRgb: [26, 23, 17],
      charRgb: [68, 52, 38],
      lampHotspot: true,
    });

    const harmonized = await harmonizeShotLighting(
      shotWithLampStyled,
      {
        shotId: 'shot_008',
        styledBuffer: anchorStyled,
        beautyBuffer: beautyAnchor,
        idPassBuffer: idPass,
      },
      {
        targetBeauty: beautyWithLamp,
        targetIdPass: idPass,
      }
    );

    // Lamp hotspot at (285, 140) remains bright and neutral (>230)
    const lampSample = await sampleRegionLab(harmonized, 285, 140);
    expect(lampSample.r).toBeGreaterThan(230);
    expect(lampSample.g).toBeGreaterThan(230);
    expect(lampSample.bRgb).toBeGreaterThan(230);

    // Adjacent background pixels immediately outside vs inside border have zero mask discontinuity
    const bgLeftOfBorder = await sampleRegionLab(harmonized, 92, 90);
    const bgFarLeft = await sampleRegionLab(harmonized, 20, 90);
    expect(Math.abs(bgLeftOfBorder.L - bgFarLeft.L)).toBeLessThan(0.5);
    expect(Math.abs(bgLeftOfBorder.a - bgFarLeft.a)).toBeLessThan(0.5);
    expect(Math.abs(bgLeftOfBorder.b - bgFarLeft.b)).toBeLessThan(0.5);
  });

  it('preserves legitimate 3D brightness increases observed in beauty.png rather than flattening them', async () => {
    const idPass = makeIdPassPng();
    const beautyAnchor = makeFramePng({
      bgRgb: [22, 26, 22],
      charRgb: [100, 14, 6],
    });
    const beautyBrighter3D = makeFramePng({
      bgRgb: [28, 33, 28],
      charRgb: [135, 18, 8], // +35% stronger 3D diffuse light on actor
    });

    const anchorStyled = makeFramePng({
      bgRgb: [24, 30, 27],
      charRgb: [72, 62, 54],
    });
    const targetBrighterStyled = makeFramePng({
      bgRgb: [29, 36, 33],
      charRgb: [98, 84, 73],
    });

    const harmonized = await harmonizeShotLighting(
      targetBrighterStyled,
      {
        shotId: 'shot_anchor',
        styledBuffer: anchorStyled,
        beautyBuffer: beautyAnchor,
        idPassBuffer: idPass,
      },
      {
        targetBeauty: beautyBrighter3D,
        targetIdPass: idPass,
      }
    );

    const anchorChar = await sampleRegionLab(anchorStyled, 160, 90);
    const resultChar = await sampleRegionLab(harmonized, 160, 90);

    // Must remain meaningfully brighter than anchor rather than crushed down to anchor's exact luminance
    expect(resultChar.L).toBeGreaterThan(anchorChar.L + 5.0);
  });

  it('returns the exact input buffer gracefully when passed non-PNG or tiny mock buffers', async () => {
    const mockStyled = Buffer.from('styled_shot_009');
    const mockAnchor = Buffer.from('styled_shot_005');

    const result = await harmonizeShotLighting(mockStyled, {
      shotId: 'shot_005',
      styledBuffer: mockAnchor,
    });

    expect(result).toBe(mockStyled);
  });

  it('aligns facial skin L*a*b* across MCU and tight-CU framing despite dark hair/wardrobe crop changes', async () => {
    const W = 320;
    const H = 180;

    // Build MCU anchor: small head (top 38% of char box), bright slate shirt on torso, wall [24,30,26]
    const buildMcu = (idOnly: boolean, isBeauty = false): Buffer => {
      const c = createCanvas(W, H);
      const ctx = c.getContext('2d');
      ctx.fillStyle = idOnly ? 'rgb(0,0,0)' : isBeauty ? 'rgb(20,24,20)' : 'rgb(24,30,26)';
      ctx.fillRect(0, 0, W, H);
      // Shoulders/torso y=78..180, x=80..220
      ctx.fillStyle = idOnly ? 'rgb(255,0,0)' : isBeauty ? 'rgb(125,18,8)' : 'rgb(42,46,50)';
      ctx.fillRect(80, 78, 140, 102);
      if (!idOnly) {
        // Bright slate shirt center on torso shifts whole-mask mean UP
        ctx.fillStyle = isBeauty ? 'rgb(125,18,8)' : 'rgb(85,102,118)';
        ctx.fillRect(122, 82, 46, 98);
      }
      // Head y=14..78, x=115..165 (width 50)
      ctx.fillStyle = idOnly ? 'rgb(255,0,0)' : isBeauty ? 'rgb(110,14,6)' : 'rgb(75,60,50)';
      ctx.fillRect(115, 14, 50, 64);
      if (!idOnly) {
        // Dark hair crown y=14..29
        ctx.fillStyle = isBeauty ? 'rgb(110,14,6)' : 'rgb(10,10,12)';
        ctx.fillRect(115, 14, 50, 15);
        // Lit right cheek x=142..165, y=30..74 (L* ~ 50)
        ctx.fillStyle = isBeauty ? 'rgb(116,15,6)' : 'rgb(142,114,96)';
        ctx.fillRect(142, 30, 23, 44);
      }
      return c.toBuffer('image/png');
    };

    // Build tight-CU target: large head (top 62% of frame), only dark charcoal shoulders (no shirt),
    // dark hair crown, and over-bright hot lit cheek (L* ~ 60) + darker wall [16,20,18]
    const buildTightCu = (idOnly: boolean, isBeauty = false): Buffer => {
      const c = createCanvas(W, H);
      const ctx = c.getContext('2d');
      ctx.fillStyle = idOnly ? 'rgb(0,0,0)' : isBeauty ? 'rgb(20,24,20)' : 'rgb(16,20,18)';
      ctx.fillRect(0, 0, W, H);
      // Shoulders y=112..180, x=40..280 (no bright shirt — dark charcoal only!)
      ctx.fillStyle = idOnly ? 'rgb(255,0,0)' : isBeauty ? 'rgb(100,14,6)' : 'rgb(24,26,28)';
      ctx.fillRect(40, 112, 240, 68);
      // Head y=0..112, x=110..210 (width 100)
      ctx.fillStyle = idOnly ? 'rgb(255,0,0)' : isBeauty ? 'rgb(110,14,6)' : 'rgb(82,65,54)';
      ctx.fillRect(110, 0, 100, 112);
      if (!idOnly) {
        // Thick black hair crown y=0..25
        ctx.fillStyle = isBeauty ? 'rgb(110,14,6)' : 'rgb(10,10,12)';
        ctx.fillRect(110, 0, 100, 25);
        // Over-bright lit cheek x=162..210, y=26..104 (L* ~ 60)
        ctx.fillStyle = isBeauty ? 'rgb(116,15,6)' : 'rgb(172,138,118)';
        ctx.fillRect(162, 26, 48, 78);
      }
      return c.toBuffer('image/png');
    };

    const anchorStyled = buildMcu(false, false);
    const anchorBeauty = buildMcu(false, true);
    const anchorId = buildMcu(true, false);

    const cuStyled = buildTightCu(false, false);
    const cuBeauty = buildTightCu(false, true);
    const cuId = buildTightCu(true, false);

    const beforeLitCheek = await sampleRegionLab(cuStyled, 185, 60);
    const anchorLitCheek = await sampleRegionLab(anchorStyled, 152, 50);

    const harmonized = await harmonizeShotLighting(
      cuStyled,
      {
        shotId: 'shot_008_mcu',
        styledBuffer: anchorStyled,
        beautyBuffer: anchorBeauty,
        idPassBuffer: anchorId,
      },
      {
        targetBeauty: cuBeauty,
        targetIdPass: cuId,
      }
    );

    const afterLitCheek = await sampleRegionLab(harmonized, 185, 60);
    const afterHairCrown = await sampleRegionLab(harmonized, 150, 12);
    const afterWall = await sampleRegionLab(harmonized, 20, 40);
    const anchorWall = await sampleRegionLab(anchorStyled, 20, 40);

    // Crucial: CU's hot lit cheek MUST be toned DOWN toward MCU (not boosted above beforeLitCheek.L!)
    expect(afterLitCheek.L).toBeLessThan(beforeLitCheek.L - 4.0);
    expect(Math.abs(afterLitCheek.L - anchorLitCheek.L)).toBeLessThan(3.5);
    expect(Math.abs(afterLitCheek.a - anchorLitCheek.a)).toBeLessThan(2.0);
    expect(Math.abs(afterLitCheek.b - anchorLitCheek.b)).toBeLessThan(2.0);
    // Hair stays dark and wall shifts toward anchor wall
    expect(afterHairCrown.L).toBeLessThan(8.0);
    expect(Math.abs(afterWall.L - anchorWall.L)).toBeLessThan(3.0);
  });

  it('harmonizes walls toward 0-character location_ref_realistic.png without shifting character face exposure', async () => {
    const W = 320;
    const H = 180;
    // Empty room location_ref (0 characters, darker warmer wall [16,14,12])
    const locStyled = makeFramePng({
      bgRgb: [16, 14, 12],
      charRgb: [16, 14, 12],
    });
    const locBeauty = makeFramePng({
      bgRgb: [20, 24, 24],
      charRgb: [20, 24, 24],
    });

    // Character shot with brighter cooler wall [36,48,48] and bright face skin [120,95,80] (L* ~ 42)
    const idPass = makeIdPassPng(W, H);
    const charStyled = makeFramePng({
      bgRgb: [36, 48, 48],
      charRgb: [120, 95, 80],
    });
    const charBeauty = makeFramePng({
      bgRgb: [20, 24, 24],
      charRgb: [110, 14, 6],
    });

    const beforeFace = await sampleRegionLab(charStyled, 160, 90);
    const anchorWall = await sampleRegionLab(locStyled, 25, 25);

    const harmonized = await harmonizeShotLighting(
      charStyled,
      {
        shotId: 'location_ref',
        styledBuffer: locStyled,
        beautyBuffer: locBeauty,
      },
      {
        targetBeauty: charBeauty,
        targetIdPass: idPass,
      }
    );

    const afterFace = await sampleRegionLab(harmonized, 160, 90);
    const afterWall = await sampleRegionLab(harmonized, 25, 25);

    // Wall color shifts toward empty room anchor while character face L* stays virtually unchanged
    expect(Math.abs(afterWall.b - anchorWall.b)).toBeLessThan(3.0);
    expect(Math.abs(afterFace.L - beforeFace.L)).toBeLessThan(1.5);
  });

  it('preserves legitimately darker backlit or shadow-side 3D beauty lighting (ratio ~0.43 like shot_029)', async () => {
    const idPass = makeIdPassPng();
    // Anchor beauty green max = 74, lit styled face L* ~ 47
    const beautyAnchor = makeFramePng({
      bgRgb: [22, 26, 22],
      charRgb: [14, 74, 14],
    });
    const anchorStyled = makeFramePng({
      bgRgb: [22, 24, 20],
      charRgb: [130, 106, 88],
    });

    // Shadow-side target beauty green max = 32 (32 / 74 = 0.432), faithfully darker styled face L* ~ 21
    const beautyShadow = makeFramePng({
      bgRgb: [16, 18, 16],
      charRgb: [8, 32, 8],
    });
    const targetShadowStyled = makeFramePng({
      bgRgb: [18, 20, 18],
      charRgb: [60, 49, 40],
    });

    const disc = await measureLightingDiscrepancy(
      targetShadowStyled,
      {
        shotId: 'shot_004',
        styledBuffer: anchorStyled,
        beautyBuffer: beautyAnchor,
        idPassBuffer: idPass,
      },
      {
        targetBeauty: beautyShadow,
        targetIdPass: idPass,
      }
    );

    expect(disc.hasComparableFace).toBe(true);
    expect(Math.abs(disc.faceMeanDeltaL)).toBeLessThan(8.0);

    const beforeChar = await sampleRegionLab(targetShadowStyled, 160, 90);
    const anchorChar = await sampleRegionLab(anchorStyled, 160, 90);

    const harmonized = await harmonizeShotLighting(
      targetShadowStyled,
      {
        shotId: 'shot_004',
        styledBuffer: anchorStyled,
        beautyBuffer: beautyAnchor,
        idPassBuffer: idPass,
      },
      {
        targetBeauty: beautyShadow,
        targetIdPass: idPass,
      }
    );

    const resultChar = await sampleRegionLab(harmonized, 160, 90);
    expect(resultChar.L).toBeLessThan(anchorChar.L - 12.0);
    expect(Math.abs(resultChar.L - beforeChar.L)).toBeLessThan(6.0);
  });

  it('guards against misaligned ID-pass sampling dark wall pixels so it never washes out the shot (shot_039 mode)', async () => {
    const W = 320;
    const H = 180;
    const idPass = makeIdPassPng(W, H);

    const beautyCommon = makeFramePng({
      width: W,
      height: H,
      bgRgb: [22, 24, 20],
      charRgb: [14, 74, 14],
    });

    // Anchor has properly aligned lit face skin L* ~ 59
    const anchorStyled = makeFramePng({
      width: W,
      height: H,
      bgRgb: [32, 30, 26],
      charRgb: [165, 136, 115],
    });

    // Target drifted slightly so the id_pass mask covers dark bedroom wall [48, 42, 36] (L* ~ 17.5),
    // while actual midground object/skin outside mask is around [80, 70, 60] (L* ~ 30).
    const canvas = createCanvas(W, H);
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = 'rgb(42, 37, 32)';
    ctx.fillRect(0, 0, W, H);
    // Midground object on right side (outside mask)
    ctx.fillStyle = 'rgb(80, 70, 60)';
    ctx.fillRect(240, 20, 60, 120);
    // Misaligned wall pixels inside the ID mask region
    ctx.fillStyle = 'rgb(48, 42, 36)';
    ctx.fillRect(Math.round(W * 0.3), Math.round(H * 0.12), Math.round(W * 0.4), Math.round(H * 0.88));
    const misalignedTargetStyled = canvas.toBuffer('image/png');

    const beforeMidground = await sampleRegionLab(misalignedTargetStyled, 270, 80);

    const harmonized = await harmonizeShotLighting(
      misalignedTargetStyled,
      {
        shotId: 'shot_004',
        styledBuffer: anchorStyled,
        beautyBuffer: beautyCommon,
        idPassBuffer: idPass,
      },
      {
        targetBeauty: beautyCommon,
        targetIdPass: idPass,
      }
    );

    const afterMidground = await sampleRegionLab(harmonized, 270, 80);
    expect(afterMidground.L - beforeMidground.L).toBeLessThanOrEqual(4.0);
  });

  it('never inverts dark sleeves or cast shadows into cyan/grey solarization halos on bright tabletop macro inserts against dark room anchors (shot_037/shot_054 regression)', async () => {
    const W = 320;
    const H = 180;

    // Dark 0-character room anchor (e.g. bedroom location_ref_realistic at L ~ 10)
    const darkRoomAnchor = makeFramePng({
      width: W,
      height: H,
      bgRgb: [28, 22, 16],
      charRgb: [28, 22, 16],
    });
    const darkRoomBeauty = makeFramePng({
      width: W,
      height: H,
      bgRgb: [24, 20, 16],
      charRgb: [24, 20, 16],
    });

    // Bright wooden tabletop insert (bgL > 42) with dark knit sleeve + cast shadow
    const buildTabletopInsert = (): Buffer => {
      const c = createCanvas(W, H);
      const ctx = c.getContext('2d');
      ctx.fillStyle = 'rgb(155, 108, 66)';
      ctx.fillRect(0, 0, W, H);
      // Cast shadow next to gauze (L ~ 7)
      ctx.fillStyle = 'rgb(24, 18, 12)';
      ctx.fillRect(60, 60, 70, 60);
      // Dark forest-green knit sleeve entering bottom-left (L ~ 15)
      ctx.fillStyle = 'rgb(18, 42, 32)';
      ctx.fillRect(0, 110, 90, 70);
      return c.toBuffer('image/png');
    };

    const insertStyled = buildTabletopInsert();
    const insertBeauty = makeFramePng({
      width: W,
      height: H,
      bgRgb: [145, 98, 56],
      charRgb: [145, 98, 56],
    });

    const beforeShadow = await sampleRegionLab(insertStyled, 90, 90);
    const beforeSleeve = await sampleRegionLab(insertStyled, 30, 150);
    const beforeWood = await sampleRegionLab(insertStyled, 250, 40);

    const harmonized = await harmonizeShotLighting(
      insertStyled,
      {
        shotId: 'location_ref',
        styledBuffer: darkRoomAnchor,
        beautyBuffer: darkRoomBeauty,
      },
      {
        targetBeauty: insertBeauty,
      }
    );

    const afterShadow = await sampleRegionLab(harmonized, 90, 90);
    const afterSleeve = await sampleRegionLab(harmonized, 30, 150);
    const afterWood = await sampleRegionLab(harmonized, 250, 40);

    // Luminance ordering must stay strictly monotonic (shadow < sleeve < wood), with zero inversion/solarization
    expect(afterShadow.L).toBeLessThan(afterSleeve.L);
    expect(afterSleeve.L).toBeLessThan(afterWood.L);
    expect(Math.abs(afterShadow.L - beforeShadow.L)).toBeLessThan(2.0);
    expect(Math.abs(afterSleeve.L - beforeSleeve.L)).toBeLessThan(2.0);
    expect(Math.abs(afterWood.L - beforeWood.L)).toBeLessThan(2.0);
  });
});
