import { describe, it, expect, vi, afterEach } from 'vitest';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createCanvas } from 'canvas';
import { DirectorOrchestrator } from '../src/pipeline/director-orchestrator';
import { VisualQAGate } from '../src/pipeline/visual-qa-gate';
import { MannequinEditor } from '../src/pipeline/mannequin-editor';

describe('DirectorOrchestrator.generateAssets body-worn dressing baking', () => {
  const tempDirs: string[] = [];

  afterEach(async () => {
    vi.restoreAllMocks();
    for (const dir of tempDirs.splice(0)) {
      await fs.rm(dir, { recursive: true, force: true });
    }
  });

  it('bakes initial worn_by dressing with anatomical-side guidance into DANIEL dna_sheet prompt and skips OLD_RIB_TAPE prop ref', async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-director-assets-'));
    tempDirs.push(tmpDir);

    const movieId = 'two_fingers_test';
    // Plant a stale OLD_RIB_TAPE prop reference to confirm generateAssets ignores & deletes it
    const stalePropDir = path.join(tmpDir, movieId, 'vault', 'props', 'OLD_RIB_TAPE');
    await fs.mkdir(stalePropDir, { recursive: true });
    await fs.writeFile(path.join(stalePropDir, 'reference.png'), Buffer.from('stale-rib-tape'));

    const mockLlm = {
      generateContent: vi.fn(),
      generateJSON: vi.fn(),
    } as any;

    const generateImageCalls: Array<{ prompt: string; options: any }> = [];
    const mockImageProvider = {
      generateImage: vi.fn(async (prompt: string, options: any) => {
        generateImageCalls.push({ prompt, options });
        return Buffer.from(`generated-img-${generateImageCalls.length}`);
      }),
    } as any;

    const orchestrator = new DirectorOrchestrator(
      mockLlm,
      mockImageProvider,
      undefined,
      undefined,
      {
        outputDir: tmpDir,
        optimizePrompts: false,
      }
    );

    const sequence = {
      movie_id: movieId,
      metadata: { title: 'Test', global_style: 'Cinematic' },
      characters: [
        {
          id: 'DANIEL',
          sex: 'male',
          age: '30s',
          presence: 'on_camera',
          dna_prompt:
            '38-year-old Korean-American man, shirtless from the waist up with deep purple-yellow seatbelt bruising along his lower left ribcage, wearing heather-gray sweatpants.',
        },
        {
          id: 'ELENA',
          sex: 'female',
          age: '30s',
          presence: 'on_camera',
          dna_prompt: '37-year-old Caucasian woman wearing a forest-green cardigan and charcoal slacks.',
        },
      ],
      locations: [],
      props: [
        {
          id: 'OLD_RIB_TAPE',
          prompt:
            'Three overlapping six-inch strips of weathered beige cloth medical tape adhered horizontally across bruised lower-left ribs before being peeled into curled sticky strips.',
          role: 'dressing',
          hero: false,
        },
        {
          id: 'CONFESSION_LETTER',
          prompt: 'Creased white business envelope hand-addressed in black ink.',
          role: 'hero',
          hero: true,
        },
        {
          id: 'ELASTIC_WRAP',
          prompt: 'Rolled six-inch-wide tan woven elastic compression bandage with two metal clips.',
          role: 'hero',
          hero: true,
        },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'BEDROOM',
          world_states: [
            {
              beat_id: 'beat_1',
              actors: {},
              props: {
                OLD_RIB_TAPE: { prop_id: 'OLD_RIB_TAPE', location: 'worn_by:DANIEL' },
                CONFESSION_LETTER: { prop_id: 'CONFESSION_LETTER', location: 'held_by:DANIEL' },
                ELASTIC_WRAP: { prop_id: 'ELASTIC_WRAP', location: 'bed_east_side' },
              },
              blocking_changed: false,
            },
          ],
          shots: [
            { shot_id: 'shot_001', beat: 'hidden_draft', shot_type: 'MS', subject: 'DANIEL' },
            { shot_id: 'shot_049', beat: 'winding_the_wrap', shot_type: 'INSERT', subject: 'ELASTIC_WRAP' },
          ],
        },
      ],
    } as any;

    await orchestrator.generateAssets(sequence);

    // Two characters (DANIEL, ELENA) + two non-body-worn-only props (CONFESSION_LETTER, ELASTIC_WRAP) + two default companion side_profile.png sheets = 6 images
    expect(generateImageCalls).toHaveLength(6);

    const danielPrompt = generateImageCalls[0].prompt;
    expect(danielPrompt).toContain('weathered beige cloth medical tape adhered horizontally across bruised lower-left ribs');
    expect(danielPrompt).not.toContain('before being peeled');
    expect(danielPrompt).toMatch(/anatomical LEFT side[^\n]*viewer's RIGHT side of this front-facing figure in Panel 1/i);

    const elenaPrompt = generateImageCalls[1].prompt;
    expect(elenaPrompt).not.toContain('medical tape');

    const propPrompts = generateImageCalls.slice(2).map(c => c.prompt);
    expect(propPrompts.some(p => p.includes('CONFESSION_LETTER'))).toBe(true);
    expect(propPrompts.some(p => p.includes('ELASTIC_WRAP'))).toBe(true);
    expect(propPrompts.some(p => p.includes('OLD_RIB_TAPE'))).toBe(false);

    const propBuffers: Map<string, Buffer> = (orchestrator as any).propBuffers;
    expect(propBuffers.has('OLD_RIB_TAPE')).toBe(false);
    expect(propBuffers.has('CONFESSION_LETTER')).toBe(true);
    expect(propBuffers.has('ELASTIC_WRAP')).toBe(true);
  });
});

function makeSolidPng(r: number, g: number, b: number, w = 64, h = 64): Buffer {
  const c = createCanvas(w, h);
  const ctx = c.getContext('2d');
  ctx.fillStyle = `rgb(${r}, ${g}, ${b})`;
  ctx.fillRect(0, 0, w, h);
  return c.toBuffer('image/png');
}

describe('DirectorOrchestrator.generateStyle cache & QA invariant gating', () => {
  const tempDirs: string[] = [];

  afterEach(async () => {
    vi.restoreAllMocks();
    for (const dir of tempDirs.splice(0)) {
      await fs.rm(dir, { recursive: true, force: true });
    }
  });

  async function seedShotFixture(
    baseDir: string,
    movieId: string,
    shotEntries: Array<{
      shotId: string;
      beatId: string;
      cameraName: string;
      yawDeg: number;
      facingDirection: string;
      box2d?: [number, number, number, number];
      condition?: string;
      propsHeld?: string[];
      zone?: string;
    }>,
    options?: { stylePasses?: 1 | 2 | 3; forceRender?: boolean }
  ) {
    const movieDir = path.join(baseDir, movieId);
    const dirOut = path.join(movieDir, 'director');
    await fs.mkdir(path.join(movieDir, 'vault', 'characters', 'DANIEL'), { recursive: true });
    await fs.writeFile(
      path.join(movieDir, 'vault', 'characters', 'DANIEL', 'dna_sheet.png'),
      makeSolidPng(90, 90, 95)
    );

    const beautyBuf = makeSolidPng(15, 160, 25);
    const manifestShots: any[] = [];
    const worldStates: any[] = [];
    const seqShots: any[] = [];
    const seenBeats = new Set<string>();

    for (const entry of shotEntries) {
      const shotRelDir = path.join('shots', entry.shotId);
      const shotAbsDir = path.join(dirOut, shotRelDir);
      await fs.mkdir(shotAbsDir, { recursive: true });
      await fs.writeFile(path.join(shotAbsDir, 'beauty.png'), beautyBuf);
      const meta = {
        camera: {
          name: entry.cameraName,
          focal_length_mm: 50,
          location: [1.0, -2.0, 1.4],
          rotation_euler: [0, 0, 0],
        },
        camera_backdrop: { background_wall: 'north', primary_lighting: 'tungsten' },
        characters_in_frame: [
          {
            character_id: 'DANIEL',
            mannequin_color: 'green',
            screen_side: 'center',
            role_in_shot: 'subject',
            posture: 'sitting',
            facing_camera: Math.abs(entry.yawDeg) < 110,
            facing_direction: entry.facingDirection,
            yaw_deg: entry.yawDeg,
            box_2d: entry.box2d || [0.3, 0.2, 0.7, 0.9],
          },
        ],
        props_in_frame: [],
      };
      await fs.writeFile(path.join(shotAbsDir, 'metadata.json'), JSON.stringify(meta));
      manifestShots.push({
        shot_id: entry.shotId,
        beat: entry.beatId,
        camera_name: entry.cameraName,
        start_frame: 1,
        end_frame: null,
        beauty_path: path.join(shotRelDir, 'beauty.png'),
        metadata_path: path.join(shotRelDir, 'metadata.json'),
      });
      seqShots.push({
        shot_id: entry.shotId,
        beat: entry.beatId,
        shot_type: 'MCU',
        subject: 'DANIEL',
        camera_movement: 'static',
        visual_details: `Shot ${entry.shotId}`,
      });
      if (!seenBeats.has(entry.beatId)) {
        seenBeats.add(entry.beatId);
        worldStates.push({
          beat_id: entry.beatId,
          actors: {
            DANIEL: {
              character_id: 'DANIEL',
              zone: entry.zone || 'bed_main',
              posture: 'sitting',
              props_held: entry.propsHeld || [],
              condition: entry.condition || 'Active body dressing: weathered medical tape',
            },
          },
          props: {},
        });
      }
    }

    const sequence = {
      movie_id: movieId,
      metadata: { title: 'Cache Test', global_style: 'Dark realism', time_of_day: 'NIGHT' },
      characters: [{ id: 'DANIEL', dna_prompt: 'Shirtless man in sweatpants' }],
      locations: [{ id: 'BEDROOM', location_prompt: 'Dim bedroom at night' }],
      props: [{ id: 'CONFESSION_LETTER', prompt: 'Creased white envelope', role: 'hero' }],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'BEDROOM',
          standing_set_id: 'BEDROOM',
          world_states: worldStates,
          shots: seqShots,
        },
      ],
    } as any;

    const manifest = { movie_id: movieId, shots: manifestShots } as any;
    const styledCandidate = makeSolidPng(180, 140, 120);
    const editCalls: Array<{ shotId: string; intra?: Buffer; prior?: Buffer; charLight?: Buffer }> = [];

    let callIdx = 0;
    const mockImageProvider = {
      generateImage: vi.fn(async () => styledCandidate),
      editMannequin: vi.fn(async () => makeSolidPng(170 + (callIdx++ % 40), 130, 115)),
    } as any;
    const mockLlm = { apiKey: 'test-key', generateText: vi.fn(), generateObject: vi.fn() } as any;

    const origEditShot = MannequinEditor.prototype.editShot;
    vi.spyOn(MannequinEditor.prototype, 'editShot').mockImplementation(function (
      this: MannequinEditor,
      beauty,
      meta,
      sc,
      seq,
      sh,
      chars,
      opts: any
    ) {
      editCalls.push({
        shotId: sh.shot_id,
        intra: opts?.intraShotStyleReference,
        prior: opts?.priorStyledShotReference,
        charLight: opts?.characterLightingReference,
      });
      return origEditShot.call(this, beauty, meta, sc, seq, sh, chars, opts);
    });

    const orchestrator = new DirectorOrchestrator(
      mockLlm,
      mockImageProvider,
      undefined,
      undefined,
      {
        outputDir: baseDir,
        optimizePrompts: false,
        stylePasses: options?.stylePasses ?? 1,
        forceRender: options?.forceRender ?? false,
        qaEnabled: true,
      }
    );

    return { orchestrator, sequence, manifest, dirOut, editCalls, mockImageProvider };
  }

  it('prevents QA-failed shots (identityMatched/scaleAndOrientationMatched false) from poisoning exactStyleCache, cameraPlateCache, or lighting anchors', async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-qa-cache-'));
    tempDirs.push(tmpDir);

    vi.spyOn(VisualQAGate.prototype, 'inspectCharacterReplacement').mockResolvedValue({
      passed: true,
      hardInvariants: {
        targetReplaced: true,
        noResidualPlaceholderArtifacts: true,
        noDuplicateHumans: true,
        compositionPreserved: true,
        wardrobeMatched: true,
        identityMatched: true,
        orientationAndPoseMatched: true,
        scaleAndFootprintMatched: true,
        noDuplicatePropsOrHumans: true,
        propsReplacedAndMatched: true,
        noDuplicateProps: true,
        lightingConsistent: true,
      },
      defects: [],
      repairPromptDelta: null,
      score: 95,
      confidence: 0.95,
    });

    const inspectFinalSpy = vi
      .spyOn(VisualQAGate.prototype, 'inspectFinalShot')
      // shot_001 fails identityMatched -> must NOT populate caches or anchors
      .mockResolvedValueOnce({
        passed: false,
        characterCountExpected: 1,
        characterCountDetected: 1,
        identityMatched: false,
        scaleAndOrientationMatched: true,
        noDuplicateCharacters: true,
        defects: ['Wrong face identity'],
        warnings: [],
        score: 40,
        confidence: 0.95,
      })
      // shot_002 passes -> DOES populate exactStyleCache for shot_003
      .mockResolvedValueOnce({
        passed: true,
        characterCountExpected: 1,
        characterCountDetected: 1,
        identityMatched: true,
        scaleAndOrientationMatched: true,
        noDuplicateCharacters: true,
        defects: [],
        warnings: [],
        score: 94,
        confidence: 0.96,
      });

    const { orchestrator, sequence, manifest, editCalls } = await seedShotFixture(
      tmpDir,
      'qa_gate_cache_test',
      [
        { shotId: 'shot_001', beatId: 'beat_1', cameraName: 'CAM_MCU_DANIEL', yawDeg: -28, facingDirection: 'three-quarter front-left' },
        { shotId: 'shot_002', beatId: 'beat_1', cameraName: 'CAM_MCU_DANIEL', yawDeg: -28, facingDirection: 'three-quarter front-left' },
        { shotId: 'shot_003', beatId: 'beat_1', cameraName: 'CAM_MCU_DANIEL', yawDeg: -28, facingDirection: 'three-quarter front-left' },
      ]
    );

    await orchestrator.generateStyle(sequence, manifest, { forceRender: true });

    expect(inspectFinalSpy).toHaveBeenCalledTimes(2);
    // shot_001 & shot_002 both invoke editShot; shot_002 receives NO tainted anchors/plates from shot_001!
    // shot_003 reuses shot_002 via exactStyleCache and skips editShot!
    expect(editCalls.map((c) => c.shotId)).toEqual(['shot_001', 'shot_002']);
    expect(editCalls[1].intra).toBeUndefined();
    expect(editCalls[1].prior).toBeUndefined();
    expect(editCalls[1].charLight).toBeUndefined();
  });

  it('isolates cameraPlateCache by facing polarity (face=L vs face=R) and exactPoseKey by condition/props_held, while enabling intra-run exactStyleCache under forceRender', async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-key-cache-'));
    tempDirs.push(tmpDir);

    vi.spyOn(VisualQAGate.prototype, 'inspectCharacterReplacement').mockResolvedValue({
      passed: true,
      hardInvariants: {
        targetReplaced: true,
        noResidualPlaceholderArtifacts: true,
        noDuplicateHumans: true,
        compositionPreserved: true,
        wardrobeMatched: true,
        identityMatched: true,
        orientationAndPoseMatched: true,
        scaleAndFootprintMatched: true,
        noDuplicatePropsOrHumans: true,
        propsReplacedAndMatched: true,
        noDuplicateProps: true,
        lightingConsistent: true,
      },
      defects: [],
      repairPromptDelta: null,
      score: 96,
      confidence: 0.96,
    });
    vi.spyOn(VisualQAGate.prototype, 'inspectFinalShot').mockResolvedValue({
      passed: true,
      characterCountExpected: 1,
      characterCountDetected: 1,
      identityMatched: true,
      scaleAndOrientationMatched: true,
      noDuplicateCharacters: true,
      defects: [],
      warnings: [],
      score: 96,
      confidence: 0.96,
    });

    const { orchestrator, sequence, manifest, dirOut, editCalls } = await seedShotFixture(
      tmpDir,
      'key_polarity_cache_test',
      [
        // shot_001: CAM_CU_DANIEL, yaw=-45 (face=L), tape active
        {
          shotId: 'shot_001',
          beatId: 'beat_tape',
          cameraName: 'CAM_CU_DANIEL',
          yawDeg: -45,
          facingDirection: 'three-quarter front-left',
          condition: 'Active body dressing: weathered medical tape',
          propsHeld: [],
        },
        // shot_002: exact same camera & zone & pose & condition & props_held -> hits intra-run exactStyleCache even with forceRender=true!
        {
          shotId: 'shot_002',
          beatId: 'beat_tape',
          cameraName: 'CAM_CU_DANIEL',
          yawDeg: -45,
          facingDirection: 'three-quarter front-left',
          condition: 'Active body dressing: weathered medical tape',
          propsHeld: [],
        },
        // shot_003: same CAM_CU_DANIEL & bed_main, opposite yaw (+45 -> face=R) -> must NOT hit cameraPlateCache!
        {
          shotId: 'shot_003',
          beatId: 'beat_turn_right',
          cameraName: 'CAM_CU_DANIEL',
          yawDeg: 45,
          facingDirection: 'three-quarter front-right',
          condition: 'Active body dressing: weathered medical tape',
          propsHeld: [],
        },
        // shot_004: same CAM_CU_DANIEL & yaw=-45 as shot_001, identical box_2d, ONLY condition/props_held changed -> must NOT hit exactStyleCache!
        {
          shotId: 'shot_004',
          beatId: 'beat_tape_gone',
          cameraName: 'CAM_CU_DANIEL',
          yawDeg: -45,
          facingDirection: 'three-quarter front-left',
          condition: 'GONE (medical tape removed)',
          propsHeld: ['CONFESSION_LETTER'],
        },
      ],
      { forceRender: true }
    );

    // Plant stale on-disk styled_base.png files to confirm forceRender ignores pre-existing disk files
    const staleSentinel = makeSolidPng(5, 5, 5);
    await fs.writeFile(path.join(dirOut, 'shots', 'shot_001', 'styled_base.png'), staleSentinel);
    await fs.writeFile(path.join(dirOut, 'shots', 'shot_002', 'styled_base.png'), staleSentinel);

    await orchestrator.generateStyle(sequence, manifest, { forceRender: true });

    // shot_001 renders fresh (ignores staleSentinel); shot_002 reuses shot_001 via intra-run exactStyleCache;
    // shot_003 renders fresh and receives NO intraShotStyleReference from shot_001 because yaw polarity flipped (L vs R);
    // shot_004 renders fresh because condition/props_held changed (does NOT reuse shot_001 via exactPoseKey).
    expect(editCalls.map((c) => c.shotId)).toEqual(['shot_001', 'shot_003', 'shot_004']);
    expect(editCalls.find((c) => c.shotId === 'shot_003')?.intra).toBeUndefined();

    const shot1Disk = await fs.readFile(path.join(dirOut, 'shots', 'shot_001', 'styled_base.png'));
    const shot2Disk = await fs.readFile(path.join(dirOut, 'shots', 'shot_002', 'styled_base.png'));
    expect(shot1Disk.equals(staleSentinel)).toBe(false);
    expect(shot2Disk.equals(shot1Disk)).toBe(true);
  });

  it('reuses existing vault DNA sheets and prop references during generateStyle(--force-render), while regenerating them on generateAssets({ force: true })', async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-vault-reuse-'));
    tempDirs.push(tmpDir);

    vi.spyOn(VisualQAGate.prototype, 'inspectCharacterReplacement').mockResolvedValue({
      passed: true,
      targetReplaced: true,
      noResidualPlaceholderArtifacts: true,
      noDuplicateHumans: true,
      compositionPreserved: true,
      wardrobeMatched: true,
      identityMatched: true,
      orientationAndPoseMatched: true,
      scaleAndFootprintMatched: true,
      noDuplicatePropsOrHumans: true,
      defects: [],
      repairPromptDelta: null,
      score: 95,
      confidence: 0.95,
    });
    vi.spyOn(VisualQAGate.prototype, 'inspectFinalShot').mockResolvedValue({
      passed: true,
      characterCountExpected: 1,
      characterCountDetected: 1,
      identityMatched: true,
      scaleAndOrientationMatched: true,
      propsReplacedAndMatched: true,
      noDuplicateProps: true,
      noDuplicateCharacters: true,
      lightingConsistent: true,
      defects: [],
      warnings: [],
      score: 96,
      confidence: 0.95,
    });

    const movieId = 'vault_reuse_test';
    const { orchestrator, sequence, manifest, dirOut, editCalls, mockImageProvider } = await seedShotFixture(
      tmpDir,
      movieId,
      [
        {
          shotId: 'shot_001',
          beatId: 'beat_1',
          cameraName: 'CAM_MCU_DANIEL',
          yawDeg: -25,
          facingDirection: 'three-quarter front-left',
        },
      ],
      { forceRender: true }
    );

    const movieDir = path.join(tmpDir, movieId);
    const dnaPath = path.join(movieDir, 'vault', 'characters', 'DANIEL', 'dna_sheet.png');
    const profilePath = path.join(movieDir, 'vault', 'characters', 'DANIEL', 'side_profile.png');
    const propDir = path.join(movieDir, 'vault', 'props', 'CONFESSION_LETTER');
    const propPath = path.join(propDir, 'reference.png');
    await fs.mkdir(propDir, { recursive: true });
    const seededPropBuf = makeSolidPng(42, 84, 126);
    await fs.writeFile(propPath, seededPropBuf);
    const seededDnaBuf = await fs.readFile(dnaPath);
    await fs.writeFile(profilePath, makeSolidPng(60, 60, 60));

    // Prevent location_ref generation from calling generateImage
    await fs.writeFile(path.join(dirOut, 'location_ref_realistic.png'), makeSolidPng(70, 70, 70));

    await orchestrator.generateStyle(sequence, manifest, { forceRender: true, shotId: 'shot_001' });

    expect(editCalls.map((c) => c.shotId)).toEqual(['shot_001']);
    expect(mockImageProvider.generateImage).not.toHaveBeenCalled();
    expect((await fs.readFile(dnaPath)).equals(seededDnaBuf)).toBe(true);
    expect((await fs.readFile(propPath)).equals(seededPropBuf)).toBe(true);

    // Explicit `director assets --force` must regenerate cached vault assets (including default companion side_profile.png)
    const regenResult = await orchestrator.generateAssets(sequence, { force: true });
    expect(regenResult.generated_characters).toContain('DANIEL');
    expect(regenResult.generated_profiles).toContain('DANIEL');
    expect(regenResult.generated_props).toContain('CONFESSION_LETTER');
    expect(mockImageProvider.generateImage).toHaveBeenCalledTimes(3);
    const dnaCallOpts = (mockImageProvider.generateImage as any).mock.calls[0][1];
    expect(dnaCallOpts.imageSize).toBe('2K');
    expect((await fs.readFile(dnaPath)).equals(seededDnaBuf)).toBe(false);
    expect((await fs.readFile(propPath)).equals(seededPropBuf)).toBe(false);

    // Skipping companion side-profile generation with `withProfile: false`
    (mockImageProvider.generateImage as any).mockClear();
    const noProfileResult = await orchestrator.generateAssets(sequence, { force: true, withProfile: false });
    expect(noProfileResult.generated_profiles).toEqual([]);
    expect(mockImageProvider.generateImage).toHaveBeenCalledTimes(2);
  });
});
