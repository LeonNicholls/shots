import { describe, it, expect, vi } from 'vitest';
import {
  DirectorShotlistGenerator,
  discoverSetInventory,
  extractTimeOfDayFromSlug,
  extractTitlePageCinematographyLock,
  loadSeriesCinematographyLockSync,
  mergeStructuralCharacters,
  normalizeCinematographyLock,
  partitionScenesByStructuralMeta,
  reconcileDialogueShotBeats,
  resolveMetaScenesForScene,
  saveSeriesCinematographyLock,
  splitLongMonologueShots,
  synthesizeDefaultCinematographyLock,
  enforceConsecutiveSameSubjectAngleContrast,
  ensureGlobalSequentialShotIds,
} from '../src/pipeline/director-shotlist-generator';
import { DramaticDirector } from '../src/pipeline/dramatic-director';
import { CoverageValidator } from '../src/pipeline/coverage-validator';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { LLMProvider } from '../src/types/providers';
import { RoughCutEditor } from '../src/pipeline/rough-cut-editor';
import { DirectorSequence, DirectorCharacterSchema } from '../src/schemas/director-sequence';
import { compileFullSource } from '../scripts/generator/compile';

describe('splitLongMonologueShots', () => {
  it('preserves monologues up to 11.5s and 38 words as a single continuous take without unnecessary splitting', () => {
    const shots = [
      {
        shot_id: 'shot_001',
        beat: 'beat_1',
        shot_type: 'MCU',
        subject: 'MILLER',
        camera_movement: 'static',
        dialogue: {
          speaker_id: 'MILLER',
          // 25 words (~10.6s estimated speech duration)
          text: 'Fine phenolic and tartrate sediment in a forty-year-old Bordeaux settles by gravity at only three to four centimeters an hour inside a cool cellar.',
        },
        target_duration_seconds: 10.8,
      },
    ];

    const result = splitLongMonologueShots(shots);
    expect(result).toHaveLength(1);
    expect(result[0].shot_id).toBe('shot_001');
    expect(result[0].shot_type).toBe('MCU');
  });

  it('splits monologues exceeding threshold across progressive camera scales (MCU -> CU -> MS), clears stale camera overrides, and sets reuse_source_shot_id', () => {
    const shots = [
      {
        shot_id: 'shot_005',
        beat: 'beat_2',
        shot_type: 'MCU',
        subject: 'MILLER',
        preferred_camera_override: 'CAM_MCU_MILLER_A',
        camera: {
          shot_type: 'MCU',
          focal_length_mm: 65,
          aperture: 'f/2.8',
          camera_movement: 'static',
          preferred_camera_override: 'CAM_MCU_MILLER_A',
        },
        dialogue: {
          speaker_id: 'MILLER',
          text: 'First sentence of a very long scientific explanation that runs well over the single take limit for our detective in the dining room. Second sentence continues the deduction about the forty-year-old vintage bottle sitting on the mahogany sideboard right now. Third sentence concludes the trap by pointing out that the wine in the decanter is completely transparent and free of any sediment.',
        },
        target_duration_seconds: 26.0,
      },
    ];

    const result = splitLongMonologueShots(shots, 10.0, 28);
    expect(result).toHaveLength(3);
    expect(result.map(s => s.shot_id)).toEqual(['shot_001', 'shot_002', 'shot_003']);

    // Progressive 3-step scale (MCU -> CU -> MS) instead of oscillating MCU -> CU -> MCU
    expect(result[0].shot_type).toBe('MCU');
    expect(result[1].shot_type).toBe('CU');
    expect(result[2].shot_type).toBe('MS');

    // First chunk keeps preferred_camera_override; continuation chunks with changed shot_type clear it
    expect(result[0].preferred_camera_override).toBe('CAM_MCU_MILLER_A');
    expect(result[1].preferred_camera_override).toBeUndefined();
    expect(result[1].camera?.preferred_camera_override).toBeUndefined();
    expect(result[2].preferred_camera_override).toBeUndefined();

    // Continuation chunks link back to the first chunk's new shot_id via reuse_source_shot_id
    expect((result[0] as any).reuse_source_shot_id).toBeUndefined();
    expect((result[1] as any).reuse_source_shot_id).toBe('shot_001');
    expect((result[2] as any).reuse_source_shot_id).toBe('shot_001');

    // Continuation chunks rotate horizontal camera.angle (>=35 deg yaw contrast) and vertical angle
    expect(result[0].camera?.angle).toBe('3q_frontal_right');
    expect(result[1].camera?.angle).toBe('profile_right');
    expect(result[2].camera?.angle).toBe('frontal');
    expect(Math.abs((result[1].camera?.yaw_angle_degrees ?? 0) - (result[0].camera?.yaw_angle_degrees ?? 25))).toBeGreaterThanOrEqual(35);
    expect(result[0].angle).toBe('eye_level');
    expect(result[1].angle).toBe('low');
    expect(result[2].angle).toBe('high');
  });

  it('enforceConsecutiveSameSubjectAngleContrast rotates horizontal angle, yaw_angle_degrees, vertical angle, and scale on back-to-back same-subject shots', () => {
    const shots = [
      {
        shot_id: 'shot_007',
        beat: 'part1_sympathy_trap',
        shot_type: 'MCU',
        subject: 'JULIAN',
        angle: 'eye_level',
        lens_mm: 50,
        camera: {
          shot_type: 'MCU',
          angle: '3q_frontal_right',
          focal_length_mm: 50,
          yaw_angle_degrees: 25,
        },
      },
      {
        shot_id: 'shot_008',
        beat: 'part1_sympathy_trap',
        shot_type: 'MCU',
        subject: 'JULIAN',
        angle: 'eye_level',
        lens_mm: 50,
        camera: {
          shot_type: 'MCU',
          angle: '3q_frontal_right',
          focal_length_mm: 50,
          yaw_angle_degrees: 25,
        },
      },
    ];

    const contrasted = enforceConsecutiveSameSubjectAngleContrast(shots);
    expect(contrasted[0].camera.angle).toBe('3q_frontal_right');
    expect(contrasted[1].camera.angle).toBe('profile_right');
    expect(Math.abs(contrasted[1].camera.yaw_angle_degrees - contrasted[0].camera.yaw_angle_degrees)).toBeGreaterThanOrEqual(30);
    expect(contrasted[1].angle).not.toBe(contrasted[0].angle);
    expect(contrasted[1].shot_type).toBe('CU');
  });

  it('ensureGlobalSequentialShotIds assigns globally unique sequential shot_ids across multi-set scenes and remaps reuse_source_shot_id', () => {
    const scenes = [
      {
        scene_id: 'scene_01',
        standing_set_id: 'maine_boatshed_interview',
        shots: [
          { shot_id: 'shot_001', shot_type: 'MCU', subject: 'CALEB' },
          { shot_id: 'shot_002', shot_type: 'CU', subject: 'CALEB', reuse_source_shot_id: 'shot_001' },
        ],
      },
      {
        scene_id: 'scene_02',
        standing_set_id: 'seattle_law_office_interview',
        shots: [
          { shot_id: 'shot_001', shot_type: 'MCU', subject: 'NATHAN' },
          { shot_id: 'shot_002', shot_type: 'CU', subject: 'NATHAN', reuse_source_shot_id: 'shot_001' },
        ],
      },
      {
        scene_id: 'scene_03',
        standing_set_id: 'maine_cottage_sunroom_interview',
        shots: [
          { shot_id: 'shot_001', shot_type: 'MCU', subject: 'EVELYN' },
        ],
      },
    ];

    ensureGlobalSequentialShotIds(scenes);

    expect(scenes[0].shots.map(s => s.shot_id)).toEqual(['shot_001', 'shot_002']);
    expect((scenes[0].shots[1] as any).reuse_source_shot_id).toBe('shot_001');

    expect(scenes[1].shots.map(s => s.shot_id)).toEqual(['shot_003', 'shot_004']);
    expect((scenes[1].shots[1] as any).reuse_source_shot_id).toBe('shot_003');

    expect(scenes[2].shots.map(s => s.shot_id)).toEqual(['shot_005']);
  });

  it('RoughCutEditor classifies shots across all scenes in a multi-set sequence', () => {
    const sequence: DirectorSequence = {
      movie_id: 'finish_each_others',
      title: "Finish Each Other's",
      genre: 'oral_history',
      style_reference: 'Documentary',
      characters: [
        { id: 'CALEB', name: 'Caleb', description: 'Older brother', wardrobe: 'Flannel' },
        { id: 'NATHAN', name: 'Nathan', description: 'Younger brother', wardrobe: 'Suit' },
      ],
      props: [],
      scenes: [
        {
          scene_id: 'scene_01',
          standing_set_id: 'maine_boatshed_interview',
          setting: 'INT. MAINE BOATSHED - DAY',
          atmosphere: 'Dusty',
          shots: [
            {
              shot_id: 'shot_001',
              shot_type: 'MCU',
              subject: 'CALEB',
              visual_details: 'Caleb speaks in the boatshed.',
              camera_movement: 'static',
              angle: 'eye_level',
              lens_mm: 50,
              target_duration_seconds: 5,
              dialogue: { speaker_id: 'CALEB', text: 'He never understood the hull.' },
            },
          ],
        },
        {
          scene_id: 'scene_02',
          standing_set_id: 'seattle_law_office_interview',
          setting: 'INT. SEATTLE LAW OFFICE - DAY',
          atmosphere: 'Glass',
          shots: [
            {
              shot_id: 'shot_002',
              shot_type: 'MCU',
              subject: 'NATHAN',
              visual_details: 'Nathan speaks in the law office.',
              camera_movement: 'static',
              angle: 'eye_level',
              lens_mm: 85,
              target_duration_seconds: 5,
              dialogue: { speaker_id: 'NATHAN', text: 'And the ledger never balanced.' },
            },
          ],
        },
      ],
    };

    const editor = new RoughCutEditor();
    const classified = editor.classifyShots(sequence);
    expect(classified).toHaveLength(2);
    expect(classified.map(c => c.shot.shot_id)).toEqual(['shot_001', 'shot_002']);
    expect(classified.every(c => c.role === 'spine_dialogue')).toBe(true);
  });

  it('folds implicit preamble beat_1 in multi-scene NSS scripts and resolves merged consecutive scenes without off-by-one shift', () => {
    const mockLlm: LLMProvider = {
      generateText: vi.fn(),
      generateObject: vi.fn(),
    };
    const generator = new DirectorShotlistGenerator(mockLlm);

    const nssText = `Title: FINISH EACH OTHER'S
Format: NoosphereScreenplay v0.2

/*== CAST ==
@CAL
dna: Older brother shipwright
presence: on_camera
sex: male
age: 42

@NATE
dna: Younger brother attorney
presence: on_camera
sex: male
age: 38

@RUTH
dna: Silver-haired matriarch in a wool cardigan
presence: on_camera
sex: female
age: 68

== PROPS ==
$YARD_LEDGER: A heavy leather-bound yard ledger.
  persists: true
  placement: surface({boatshed_chair_zone})

== ZONES ==
{boatshed_chair_zone}
posture: seated
furniture: oak_shipwright_chair

{seattle_chair_zone}
posture: seated
furniture: black_leather_armchair

{sunroom_chair_zone}
posture: seated
furniture: wicker_armchair

== SETS ==
#MAINE_BOATSHED
slug: INT. MAINE BOATSHED - DAY
set_id: maine_boatshed_interview
desc: Maine boatshed
zones: {boatshed_chair_zone}

#SEATTLE_LAW_OFFICE
slug: INT. SEATTLE LAW OFFICE - DAY
set_id: seattle_law_office_interview
desc: Seattle law office
zones: {seattle_chair_zone}

#MAINE_COTTAGE_SUNROOM
slug: INT. MAINE COTTAGE SUNROOM - DAY
set_id: maine_cottage_sunroom_interview
desc: Maine cottage sunroom
zones: {sunroom_chair_zone}
==*/

#MAINE_BOATSHED (DAY)
The boatshed smells of cedar shavings and cold river water.

>> part1_cal_open
:: blocking: @CAL ({boatshed_chair_zone}, seated)
@CAL rests his hand on $YARD_LEDGER.

@CAL (dry):
My condition was simple: I do not say his name on camera.

#SEATTLE_LAW_OFFICE (DAY)
Three thousand miles west, rain streaks the glass wall.

>> part1_nate_open
:: blocking: @NATE ({seattle_chair_zone}, seated)

@NATE (measured):
I agreed to sit down because the record needs to be accurate.

#SEATTLE_LAW_OFFICE (DAY)

>> part2_nate_version
:: blocking: @NATE ({seattle_chair_zone}, seated)

@NATE (controlled):
November fourteenth, he called Seattle at eleven at night.

#MAINE_COTTAGE_SUNROOM (DAY)
Pale sun warms the wicker table.

>> part3_ruth_reveal
:: blocking: @RUTH ({sunroom_chair_zone}, seated)

@RUTH (gentle):
Neither of them knows why your father took that loan.
`;

    const parsed = (generator as any).parseNssStructurally(nssText);
    // Implicit preamble beat_1 in multi-scene scripts should be folded into each scene's explicit opening beat
    const allBeatIds = parsed.scenes.flatMap((s: any) => s.beats.map((b: any) => b.beat_id));
    expect(allBeatIds).not.toContain('beat_1');
    expect(allBeatIds).toEqual(['part1_cal_open', 'part1_nate_open', 'part2_nate_version', 'part3_ruth_reveal']);

    // Simulate LLM merging the two consecutive #SEATTLE_LAW_OFFICE blocks into scene_02, shifting scene_03 (Ruth) to index 2 while fullMeta.scenes has 4 scenes
    const rawSeq: DirectorSequence = {
      title: "Finish Each Other's",
      style_reference: 'Documentary',
      characters: [
        { id: 'CAL', name: 'Cal', description: 'Older brother', wardrobe: 'Flannel' },
        { id: 'NATE', name: 'Nate', description: 'Younger brother', wardrobe: 'Suit' },
        { id: 'RUTH', name: 'Ruth', description: 'Mother', wardrobe: 'Cardigan' },
      ],
      props: [],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'MAINE_BOATSHED',
          setting: 'INT. MAINE BOATSHED - DAY',
          atmosphere: 'Cold',
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'part1_cal_open',
              shot_type: 'MCU',
              subject: 'CAL',
              visual_details: 'Cal rests his hand on the yard ledger.',
              camera_movement: 'static',
              angle: 'eye_level',
              lens_mm: 50,
              target_duration_seconds: 5,
              dialogue: { speaker_id: 'CAL', text: 'My condition was simple: I do not say his name on camera.' },
            },
          ],
        },
        {
          scene_id: 'scene_02',
          location_id: 'SEATTLE_LAW_OFFICE',
          setting: 'INT. SEATTLE LAW OFFICE - DAY',
          atmosphere: 'Rainy',
          shots: [
            {
              shot_id: 'shot_002',
              beat: 'part1_nate_open',
              shot_type: 'MCU',
              subject: 'NATE',
              visual_details: 'Nate sits in his Seattle law office.',
              camera_movement: 'static',
              angle: 'eye_level',
              lens_mm: 85,
              target_duration_seconds: 5,
              dialogue: { speaker_id: 'NATE', text: 'I agreed to sit down because the record needs to be accurate.' },
            },
            {
              shot_id: 'shot_003',
              beat: 'part2_nate_version',
              shot_type: 'CU',
              subject: 'NATE',
              visual_details: 'Nate continues in his Seattle law office.',
              camera_movement: 'static',
              angle: 'eye_level',
              lens_mm: 85,
              target_duration_seconds: 5,
              dialogue: { speaker_id: 'NATE', text: 'November fourteenth, he called Seattle at eleven at night.' },
            },
          ],
        },
        {
          scene_id: 'scene_03',
          location_id: 'MAINE_COTTAGE_SUNROOM',
          setting: 'INT. MAINE COTTAGE SUNROOM - DAY',
          atmosphere: 'Warm',
          shots: [
            {
              shot_id: 'shot_004',
              beat: 'part3_ruth_reveal',
              shot_type: 'MCU',
              subject: 'RUTH',
              visual_details: 'Ruth sits in the sunroom.',
              camera_movement: 'static',
              angle: 'eye_level',
              lens_mm: 50,
              target_duration_seconds: 5,
              dialogue: { speaker_id: 'RUTH', text: 'Neither of them knows why your father took that loan.' },
            },
          ],
        },
      ],
    };

    const matchedScene1 = resolveMetaScenesForScene(rawSeq.scenes[0], 0, parsed);
    const matchedScene2 = resolveMetaScenesForScene(rawSeq.scenes[1], 1, parsed);
    const matchedScene3 = resolveMetaScenesForScene(rawSeq.scenes[2], 2, parsed);

    expect(matchedScene1.map(s => s.standing_set_id)).toEqual(['maine_boatshed_interview']);
    // Scene 2 spans both consecutive #SEATTLE_LAW_OFFICE blocks
    expect(matchedScene2.flatMap(s => s.beats.map(b => b.beat_id))).toEqual(['part1_nate_open', 'part2_nate_version']);
    // Scene 3 must resolve to maine_cottage_sunroom_interview (NOT shifted to parsed.scenes[2] which was seattle_law_office_interview!)
    expect(matchedScene3.map(s => s.standing_set_id)).toEqual(['maine_cottage_sunroom_interview']);
    expect(matchedScene3.flatMap(s => s.beats.map(b => b.beat_id))).toEqual(['part3_ruth_reveal']);

    // Also verify partitionScenesByStructuralMeta when LLM collapses all beats into a single scene_01
    const collapsedSeq: any = {
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'MAINE_BOATSHED',
          shots: rawSeq.scenes.flatMap(sc => sc.shots),
        },
      ],
    };
    partitionScenesByStructuralMeta(collapsedSeq, parsed);
    expect(collapsedSeq.scenes).toHaveLength(3);
    expect(collapsedSeq.scenes.map((s: any) => s.standing_set_id)).toEqual([
      'maine_boatshed_interview',
      'seattle_law_office_interview',
      'maine_cottage_sunroom_interview',
    ]);
    expect(collapsedSeq.scenes[0].shots.map((s: any) => s.beat)).toEqual(['part1_cal_open']);
    expect(collapsedSeq.scenes[1].shots.map((s: any) => s.beat)).toEqual(['part1_nate_open', 'part2_nate_version']);
    expect(collapsedSeq.scenes[2].shots.map((s: any) => s.beat)).toEqual(['part3_ruth_reveal']);
  });
});

describe('NSS slugline & time_of_day propagation', () => {
  it('extractTimeOfDayFromSlug normalizes standard screenplay slugline suffixes', () => {
    expect(extractTimeOfDayFromSlug('INT. CUSTOMS HOLDING ROOM - NIGHT')).toBe('NIGHT');
    expect(extractTimeOfDayFromSlug('INT. MAINE BOATSHED - DAY')).toBe('DAY');
    expect(extractTimeOfDayFromSlug('INT. FBI LISTENING POST - DUSK')).toBe('DUSK');
    expect(extractTimeOfDayFromSlug('EXT. HARBOR PIER - DAWN')).toBe('DAWN');
    expect(extractTimeOfDayFromSlug('#CUSTOMS_HOLDING_ROOM (NIGHT)')).toBe('NIGHT');
    expect(extractTimeOfDayFromSlug('INT. CUSTOMS HOLDING ROOM - DUSK TO NIGHT')).toBe('DUSK');
    expect(extractTimeOfDayFromSlug('CUSTOMS_HOLDING_ROOM')).toBeUndefined();
  });

  it('propagates single-scene NSS #SET slug and time_of_day into DirectorSequence without breaking location_id linkage', () => {
    const mockLlm: LLMProvider = {
      generateText: vi.fn(),
      generateObject: vi.fn(),
    };
    const generator = new DirectorShotlistGenerator(mockLlm);

    const nssText = `Title: LOOSE LIKE GRAVEL
Format: NoosphereScreenplay v0.2

/*== CAST ==
@PRIYA
dna: Detective in charcoal wool overcoat
presence: on_camera
sex: female
age: 34

== ZONES ==
{detective_stand_zone}
posture: standing
furniture: floor_marker

== SETS ==
#CUSTOMS_HOLDING_ROOM
slug: INT. CUSTOMS HOLDING ROOM - NIGHT
set_id: customs_holding_room
desc: Windowless port customs holding room
zones: {detective_stand_zone}
==*/

#CUSTOMS_HOLDING_ROOM (NIGHT)

>> beat_open
:: blocking: @PRIYA ({detective_stand_zone}, standing)

@PRIYA (dry):
Sign the line, Ben.
`;

    const fullMeta = (generator as any).parseNssStructurally(nssText);
    const baselineSeq = {
      movie_id: 'loose_like_gravel',
      metadata: { title: 'LOOSE LIKE GRAVEL', global_style: 'Cinematic' },
      characters: [
        { id: 'PRIYA', dna_prompt: 'Detective', voice_ref_wav: '' },
      ],
      locations: [
        { id: 'CUSTOMS_HOLDING_ROOM', location_prompt: 'Windowless interrogation room' },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'CUSTOMS_HOLDING_ROOM',
          synopsis: 'Interrogation scene',
          beats: [{ beat_id: 'beat_open', description: 'Opening beat' }],
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'beat_open',
              shot_type: 'MCU',
              subject: 'PRIYA',
              visual_details: 'Priya watches across the metal table.',
              camera_movement: 'static',
              target_duration_seconds: 3.0,
              dialogue: { speaker_id: 'PRIYA', text: 'Sign the line, Ben.', emotion: 'dry' },
            },
          ],
        },
      ],
    };

    const finalized = (generator as any).finalizeDirectorSequence(
      baselineSeq,
      { movieId: 'loose_like_gravel', title: 'LOOSE LIKE GRAVEL', globalStyle: 'Cinematic' },
      undefined,
      fullMeta,
    );

    expect(finalized.metadata.time_of_day).toBe('NIGHT');
    expect(finalized.locations[0].id).toBe('CUSTOMS_HOLDING_ROOM');
    expect(finalized.locations[0].slug).toBe('INT. CUSTOMS HOLDING ROOM - NIGHT');
    expect(finalized.scenes[0].location_id).toBe('CUSTOMS_HOLDING_ROOM');
    expect(finalized.scenes[0].slug).toBe('INT. CUSTOMS HOLDING ROOM - NIGHT');
    expect(finalized.scenes[0].time_of_day).toBe('NIGHT');
  });

  it('accepts flashback_only in DirectorCharacterSchema and preserves presence from NSS metadata', () => {
    const parsedChar = DirectorCharacterSchema.parse({
      id: 'MARCUS_BELL',
      dna_prompt: 'Security guard',
      presence: 'flashback_only',
      voice_ref_wav: 'voices/test.wav',
    });
    expect(parsedChar.presence).toBe('flashback_only');

    const mockLlm: LLMProvider = {
      generateText: vi.fn(),
      generateObject: vi.fn(),
    };
    const generator = new DirectorShotlistGenerator(mockLlm);

    const nssText = `Title: SOLE AUTHORSHIP
Format: NoosphereScreenplay v0.2

/*== CAST ==
@COLE
dna: Male art restorer
presence: on_camera
sex: male
age: 38

@HANNAH
dna: Female principal conservator
presence: voice_only
voice: female.wav

@MARCUS_BELL
dna: Estate security guard
presence: flashback_only
sex: male
age: 58

== ZONES ==
{suspect_seat_zone}
posture: seated
furniture: chair

== SETS ==
#POLICE_INTERROGATION_ROOM
slug: INT. POLICE INTERROGATION ROOM - NIGHT
set_id: police_interrogation_room
desc: Interrogation room
zones: {suspect_seat_zone}
==*/

#POLICE_INTERROGATION_ROOM (NIGHT)

>> beat_open
:: blocking: @COLE ({suspect_seat_zone}, seated)

@COLE:
I never touched the frame.
`;

    const fullMeta = (generator as any).parseNssStructurally(nssText);
    const baselineSeq = {
      movie_id: 'sole_authorship',
      metadata: { title: 'SOLE AUTHORSHIP', global_style: 'Cinematic' },
      characters: [
        { id: 'COLE', dna_prompt: 'Art restorer', voice_ref_wav: '' },
        { id: 'HANNAH', dna_prompt: 'Conservator', voice_ref_wav: '' },
        { id: 'MARCUS_BELL', dna_prompt: 'Security guard', voice_ref_wav: '' },
      ],
      locations: [
        { id: 'POLICE_INTERROGATION_ROOM', location_prompt: 'Interrogation room' },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'POLICE_INTERROGATION_ROOM',
          beats: [{ beat_id: 'beat_open', description: 'Opening beat' }],
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'beat_open',
              shot_type: 'MCU',
              subject: 'COLE',
              visual_details: 'Cole sits at the table.',
              camera_movement: 'static',
              target_duration_seconds: 3.0,
              dialogue: { speaker_id: 'COLE', text: 'I never touched the frame.' },
            },
          ],
        },
      ],
    };

    const finalized = (generator as any).finalizeDirectorSequence(
      baselineSeq,
      { movieId: 'sole_authorship', title: 'SOLE AUTHORSHIP', globalStyle: 'Cinematic' },
      undefined,
      fullMeta,
    );

    const marcus = finalized.characters.find((c: any) => c.id === 'MARCUS_BELL');
    const hannah = finalized.characters.find((c: any) => c.id === 'HANNAH');
    const cole = finalized.characters.find((c: any) => c.id === 'COLE');
    expect(marcus?.presence).toBe('flashback_only');
    expect(hannah?.presence).toBe('voice_only');
    expect(cole?.presence).toBe('on_camera');
  });

  it('backfills voice_only characters omitted by LLM via mergeStructuralCharacters and validates speaker_id in generateShotList', async () => {
    const merged = mergeStructuralCharacters(
      [{ id: 'SIMONE', dna_prompt: 'Flight suit commander', voice_ref_wav: '' }],
      [
        {
          id: 'SIMONE',
          dna_prompt: 'Weathered commander',
          presence: 'on_camera',
          sex: 'female',
          age: '43',
          engine: 'Control through procedure',
        },
        {
          id: 'JONAH',
          dna_prompt: 'Voice-only caller JONAH',
          presence: 'voice_only',
          voice_ref_wav: 'male_17_tenor_jonah.wav',
          voice_profile: 'Thin radio-filtered tenor',
          audio_bed: { claimed: 'quiet hum', actual: 'crackling umbilical' },
          engine: 'Earn respect',
        },
      ]
    );

    expect(merged).toHaveLength(2);
    expect(merged.map((c: any) => c.id)).toEqual(['SIMONE', 'JONAH']);
    expect(merged[0].engine).toBe('Control through procedure');
    expect(merged[1].presence).toBe('voice_only');
    expect(merged[1].voice_ref_wav).toBe('male_17_tenor_jonah.wav');
    expect(merged[1].voice_profile).toBe('Thin radio-filtered tenor');
    expect(merged[1].audio_bed).toEqual({ claimed: 'quiet hum', actual: 'crackling umbilical' });

    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-voiceonly-backfill-'));
    const scriptPath = path.join(tmpDir, 'capsule.nss.md');
    const nssText = `Title: THE PYRO LINE
Format: NoosphereScreenplay v0.2

/*== CAST ==
@SIMONE
dna: Ivory pressure suit commander
presence: on_camera
sex: female
age: 43

@JONAH
presence: voice_only
voice: male_17_tenor_jonah.wav
voice_profile: Thin radio-filtered tenor
audio_bed:
  actual: Crackling hard-wired aft comm umbilical
  claimed: Quiet ventilation hum

== ZONES ==
{pilot_couch_zone}
posture: seated
furniture: pilot couch
facing: north

== SETS ==
#ORBITAL_COMMAND_CAPSULE
slug: INT. ORBITAL COMMAND CAPSULE - CONTINUOUS
set_id: orbital_command_capsule
desc: Confined space capsule cabin
zones: {pilot_couch_zone}
==*/

#ORBITAL_COMMAND_CAPSULE

>> the_burn_check
  blocking:
    @SIMONE: {pilot_couch_zone} seated

WS, eye_level on @SIMONE: @SIMONE checks telemetry in {pilot_couch_zone}.

JONAH (V.O.)
Pod Two checking in, Flight.
`;
    await fs.writeFile(scriptPath, nssText, 'utf8');

    const mockLlm: LLMProvider = {
      generateText: vi.fn().mockResolvedValue('{}'),
      generateObject: vi.fn().mockResolvedValue({
        movie_id: 'the_pyro_line',
        metadata: { title: 'THE PYRO LINE', global_style: 'Cinematic' },
        // Deliberately omit JONAH as the LLM did on voice_only cast members
        characters: [
          { id: 'SIMONE', dna_prompt: 'Ivory pressure suit commander', sex: 'female', age: '43', voice_ref_wav: '' },
        ],
        locations: [
          { id: 'ORBITAL_COMMAND_CAPSULE', location_prompt: 'Confined space capsule cabin' },
        ],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'ORBITAL_COMMAND_CAPSULE',
            beats: [{ beat_id: 'the_burn_check', description: 'Check telemetry' }],
            shots: [
              {
                shot_id: 'shot_001',
                beat: 'the_burn_check',
                shot_type: 'WS',
                subject: 'SIMONE',
                visual_details: 'Simone sits strapped into pilot couch looking forward.',
                camera_movement: 'static',
                camera: { shot_type: 'WS', camera_movement: 'static', focal_length_mm: 24, aperture: 'f/4' },
                target_duration_seconds: 3.0,
              },
              {
                shot_id: 'shot_002',
                beat: 'the_burn_check',
                shot_type: 'MCU',
                subject: 'SIMONE',
                visual_details: 'Simone listens closely to the headset intercom.',
                camera_movement: 'static',
                camera: { shot_type: 'MCU', camera_movement: 'static', focal_length_mm: 50, aperture: 'f/2.8' },
                dialogue: {
                  speaker_id: 'JONAH',
                  text: 'Pod Two checking in, Flight.',
                  emotion: 'calm',
                },
                target_duration_seconds: 3.0,
              },
            ],
          },
        ],
      }),
    };

    const directSpy = vi.spyOn(DramaticDirector.prototype, 'direct').mockImplementation(async (seq: any) => seq);
    const covSpy = vi.spyOn(CoverageValidator.prototype, 'validate').mockImplementation(async (seq: any) => ({
      sequence: seq,
      report: { passed: true } as any,
    }));

    try {
      const generator = new DirectorShotlistGenerator(mockLlm);
      const result = await generator.generateShotList(scriptPath, { movieId: 'the_pyro_line' });
      const jonah = result.characters.find((c: any) => c.id === 'JONAH') as any;
      expect(jonah).toBeDefined();
      expect(jonah.presence).toBe('voice_only');
      expect(jonah.voice_profile).toBe('Thin radio-filtered tenor');
      expect(jonah.voice_ref_wav.length).toBeGreaterThan(0);
      expect(result.scenes[0].shots.some((s: any) => s.dialogue?.speaker_id === 'JONAH')).toBe(true);
    } finally {
      directSpy.mockRestore();
      covSpy.mockRestore();
      await fs.rm(tmpDir, { recursive: true, force: true });
    }
  });
});

describe('splitLongMonologueShots honorific preservation', () => {
  it('never splits sentences after Mrs., Mr., Dr., or single-letter initials', () => {
    const shots = [
      {
        shot_id: 'shot_052',
        beat: 'ep01_ch03_beat_1',
        shot_type: 'CU',
        subject: 'SIMONE_LOMBARDI',
        camera_movement: 'static',
        dialogue: {
          speaker_id: 'SIMONE_LOMBARDI',
          text: 'Forgive the slowness, sir, for the silver goes last and the pour goes quiet. Your hem has caught, Mrs. Halvorsen—just one thread, and it wants a needle before the silk gives, does it not?',
        },
        target_duration_seconds: 14.0,
      },
      {
        shot_id: 'shot_053',
        beat: 'ep01_ch03_beat_1',
        shot_type: 'MCU',
        subject: 'BENNETT_BRENNAN',
        camera_movement: 'static',
        dialogue: {
          speaker_id: 'BENNETT_BRENNAN',
          text: 'I spoke with Mr. Brennan and Dr. Vance before the ink dried. The ledger still showed T. F. on the routing line, and nobody else in this building even touched the folio until half past nine.',
        },
        target_duration_seconds: 14.0,
      },
    ];

    const result = splitLongMonologueShots(shots, 11.5);
    expect(result.length).toBeGreaterThanOrEqual(2);
    for (const s of result) {
      expect(s.dialogue.text).not.toMatch(/\b(?:Mrs|Mr|Dr)\.$/);
      expect(s.dialogue.text).not.toMatch(/^(?:Halvorsen|Brennan|Vance)\b/);
      expect(s.dialogue.text).not.toMatch(/(?:^|\s)T\.$/);
    }
  });
});

describe('baseline empty-scene guard and partitionScenesByStructuralMeta safety', () => {
  const makeMinimalNss = () => `Title: Guard Test
Format: NoosphereScreenplay v0.2

/*== CAST ==
@ALICE
  dna: 40s woman in charcoal coat, neutral expression
  presence: on_camera
  sex: female
  age: 40

== ZONES ==
{desk_zone}
  posture: seated
  furniture: executive desk

== SETS ==
#OFFICE
  slug: INT. OFFICE - NIGHT
  set_id: executive_office
  desc: Dark walnut executive office at night with a desk lamp.
  zones: {desk_zone}

==*/

#OFFICE

>> beat_open
  blocking:
    @ALICE: {desk_zone} seated

@ALICE sits at the desk.

ALICE
Line one.
`;

  it('retries Step 2 when LLM returns empty scenes[] and succeeds on retry', async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-baseline-retry-'));
    const scriptPath = path.join(tmpDir, 'guard.nss.md');
    await fs.writeFile(scriptPath, makeMinimalNss(), 'utf-8');

    const generateObject = vi.fn()
      .mockResolvedValueOnce({
        movie_id: 'guard_test',
        metadata: { title: 'Guard Test', global_style: 'Cinematic' },
        characters: [{ id: 'ALICE', dna_prompt: 'Alice' }],
        locations: [{ id: 'INT. OFFICE - NIGHT', slug: 'INT. OFFICE - NIGHT', location_prompt: 'Office' }],
        scenes: [],
      })
      .mockResolvedValueOnce({
        movie_id: 'guard_test',
        metadata: { title: 'Guard Test', global_style: 'Cinematic' },
        characters: [{ id: 'ALICE', dna_prompt: 'Alice' }],
        locations: [{ id: 'INT. OFFICE - NIGHT', slug: 'INT. OFFICE - NIGHT', location_prompt: 'Office' }],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'INT. OFFICE - NIGHT',
            beats: [{ beat_id: 'beat_open', description: 'Opening' }],
            shots: [
              {
                shot_id: 'shot_001',
                beat: 'beat_open',
                shot_type: 'MCU',
                subject: 'ALICE',
                visual_details: 'Alice speaks calmly at the desk.',
                camera_movement: 'static',
                camera: { shot_type: 'MCU', camera_movement: 'static', focal_length_mm: 50, aperture: 'f/2.8' },
                angle: 'eye_level',
                lens_mm: 50,
                target_duration_seconds: 3,
                dialogue: { speaker_id: 'ALICE', text: 'Line one.', emotion: 'calm' },
              },
            ],
          },
        ],
      });

    const directSpy = vi.spyOn(DramaticDirector.prototype, 'direct').mockImplementation(async (seq: any) => seq);
    const covSpy = vi.spyOn(CoverageValidator.prototype, 'validate').mockImplementation(async (seq: any) => ({
      sequence: seq,
      report: { passed: true } as any,
    }));

    try {
      const generator = new DirectorShotlistGenerator({ generateText: vi.fn(), generateObject });
      const result = await generator.generateShotList(scriptPath, { movieId: 'guard_test' });
      const baselineCalls = generateObject.mock.calls.filter(
        call => typeof call[0] === 'string' && call[0].includes('Generate the minimal director shot list JSON'),
      );
      expect(baselineCalls).toHaveLength(2);
      expect(baselineCalls[1][0]).toContain('CRITICAL RETRY');
      expect(result.scenes).toHaveLength(1);
      expect(result.scenes[0].shots).toHaveLength(1);
    } finally {
      directSpy.mockRestore();
      covSpy.mockRestore();
      await fs.rm(tmpDir, { recursive: true, force: true });
    }
  });

  it('throws loudly when all Step 2 baseline attempts return empty scenes[]', async () => {
    const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-baseline-fail-'));
    const scriptPath = path.join(tmpDir, 'guard.nss.md');
    await fs.writeFile(scriptPath, makeMinimalNss(), 'utf-8');

    const generateObject = vi.fn().mockResolvedValue({
      movie_id: 'guard_test',
      metadata: { title: 'Guard Test', global_style: 'Cinematic' },
      characters: [{ id: 'ALICE', dna_prompt: 'Alice' }],
      locations: [{ id: 'INT. OFFICE - NIGHT', slug: 'INT. OFFICE - NIGHT', location_prompt: 'Office' }],
      scenes: [],
    });

    try {
      const generator = new DirectorShotlistGenerator({ generateText: vi.fn(), generateObject });
      await expect(generator.generateShotList(scriptPath, { movieId: 'guard_test' }))
        .rejects.toThrow(/Baseline shotlist generation failed after 3 attempts/);
      expect(generateObject).toHaveBeenCalledTimes(3);
    } finally {
      await fs.rm(tmpDir, { recursive: true, force: true });
    }
  });

  it('partitionScenesByStructuralMeta does not fabricate dummy scenes for 0 total shots and seeds all beats in uncovered multi-beat groups', () => {
    const fullMeta: any = {
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. OFFICE - NIGHT',
          standing_set_id: 'executive_office',
          beats: [
            {
              beat_id: 'ep01_ch01_beat_1',
              action_blocks: ['Alice waits.'],
              characters: ['ALICE'],
              props: [],
              zones: ['desk_zone'],
              blocking: [{ character: 'ALICE', start_zone: 'desk_zone', posture: 'seated' }],
              dialogue: [{ speaker_id: 'ALICE', text: 'Opening.' }],
            },
          ],
        },
        {
          scene_id: 'scene_02',
          location_id: 'INT. PENTHOUSE - NIGHT',
          standing_set_id: 'penthouse_suite',
          beats: [
            {
              beat_id: 'ep01_ch02_beat_1',
              action_blocks: ['First penthouse beat.'],
              characters: ['ALICE'],
              props: [],
              zones: ['table_zone'],
              blocking: [{ character: 'ALICE', start_zone: 'table_zone', posture: 'seated' }],
              dialogue: [{ speaker_id: 'ALICE', text: 'Beat two.' }],
            },
          ],
        },
        {
          scene_id: 'scene_03',
          location_id: 'INT. PENTHOUSE - NIGHT',
          standing_set_id: 'penthouse_suite',
          beats: [
            {
              beat_id: 'ep01_ch03_beat_1',
              action_blocks: ['Second penthouse beat.'],
              characters: ['ALICE'],
              props: [],
              zones: ['table_zone'],
              blocking: [{ character: 'ALICE', start_zone: 'table_zone', posture: 'seated' }],
              dialogue: [{ speaker_id: 'ALICE', text: 'Beat three.' }],
            },
          ],
        },
      ],
    };

    const emptySeq: any = { scenes: [] };
    partitionScenesByStructuralMeta(emptySeq, fullMeta);
    expect(emptySeq.scenes).toEqual([]);

    const partialSeq: any = {
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. OFFICE - NIGHT',
          beats: [{ beat_id: 'ep01_ch01_beat_1', description: 'Opening' }],
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'ep01_ch01_beat_1',
              shot_type: 'MCU',
              subject: 'ALICE',
              visual_details: 'Alice waits.',
              dialogue: { speaker_id: 'ALICE', text: 'Opening.' },
            },
          ],
        },
      ],
    };
    partitionScenesByStructuralMeta(partialSeq, fullMeta);
    expect(partialSeq.scenes).toHaveLength(2);
    expect(partialSeq.scenes[1].shots.map((s: any) => s.beat)).toEqual([
      'ep01_ch02_beat_1',
      'ep01_ch03_beat_1',
    ]);
  });

  it('synthesizeDefaultCinematographyLock produces scene-agnostic locks tailored to presets, time of day, and global style', () => {
    const luxuryNight = synthesizeDefaultCinematographyLock({
      globalStyle: 'Cinematic',
      timeOfDay: 'NIGHT',
      lightingPresets: ['warm_amber_luxury_night', 'moody_walnut_desk_lamp'],
      locationPrompts: ['Penthouse salon with walnut wainscoting'],
    });
    expect(luxuryNight).toContain('35mm Kodak Vision3 500T');
    expect(luxuryNight).toContain('warm-amber tungsten practicals');
    expect(luxuryNight).toContain('zero glossy CGI sheen');
    expect(luxuryNight).not.toMatch(/\b(?:50mm|35mm lens|dolly|pan|penthouse|wainscoting)\b/i);

    const clinicalDay = synthesizeDefaultCinematographyLock({
      globalStyle: 'Bleak Scandinavian Noir',
      timeOfDay: 'DAY',
      lightingPresets: ['hospital_clinical'],
    });
    expect(clinicalDay).toContain('35mm Kodak Vision3 250D');
    expect(clinicalDay).toContain('clean motivated architectural lighting');
    expect(clinicalDay).toContain('grade anchored to Bleak Scandinavian Noir');

    const generic = synthesizeDefaultCinematographyLock({});
    expect(generic).toContain('35mm Kodak Vision3 cinema film stock');
    expect(generic).toContain('motivated cinematic practical lighting');
    expect(generic).not.toContain('grade anchored to');
  });

  it('finalizeDirectorSequence always populates cinematography_lock with strict precedence and rejects trivial stubs', () => {
    const generator = new DirectorShotlistGenerator({ generateText: vi.fn(), generateObject: vi.fn() });
    const baseSeq = {
      movie_id: 'lock_test',
      metadata: {
        title: 'Lock Test',
        global_style: 'Cinematic',
        style_pack_dir: '/tmp/custom_pack',
      },
      characters: [{ id: 'ALICE', dna_prompt: 'Alice' }],
      locations: [{ id: 'INT. SALON - NIGHT', location_prompt: 'Warm luxury salon at night' }],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. SALON - NIGHT',
          shots: [{ shot_id: 'shot_001', beat: 'beat_1', shot_type: 'WS', visual_details: 'Wide room.' }],
        },
      ],
    };

    // Synthesized fallback when omitted or stubbed
    const stubbed = (generator as any).finalizeDirectorSequence(
      { ...baseSeq, metadata: { ...baseSeq.metadata, cinematography_lock: 'Cinematic' } },
      { movieId: 'lock_test' },
      undefined,
      {
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'INT. SALON - NIGHT',
            set_id: '#SALON',
            lighting_preset: 'warm_amber_luxury_night',
            line: 1,
            beats: [],
          },
        ],
      },
    );
    expect(stubbed.metadata.cinematography_lock).toContain('35mm Kodak Vision3 500T');
    expect(stubbed.metadata.style_pack_dir).toBe('/tmp/custom_pack');

    // Valid LLM-authored lock preserved
    const llmLock = 'Shot on 35mm tungsten stock, crisp highlights, muted emerald and amber palette, fine film grain.';
    const fromLlm = (generator as any).finalizeDirectorSequence(
      { ...baseSeq, metadata: { ...baseSeq.metadata, cinematography_lock: llmLock } },
      { movieId: 'lock_test' },
      undefined,
      null,
    );
    expect(fromLlm.metadata.cinematography_lock).toBe(llmLock);

    // Title-page lock beats LLM lock
    const titleLock = 'Anamorphic 35mm film emulation, cool overcast daylight, restrained contrast, organic grain.';
    const fromTitle = (generator as any).finalizeDirectorSequence(
      { ...baseSeq, metadata: { ...baseSeq.metadata, cinematography_lock: llmLock } },
      { movieId: 'lock_test' },
      undefined,
      {
        title_page: { 'Cinematography Lock': `"${titleLock}"` },
        scenes: [],
      },
    );
    expect(fromTitle.metadata.cinematography_lock).toBe(titleLock);
    expect(extractTitlePageCinematographyLock({ 'cinematography lock': titleLock })).toBe(titleLock);
    expect(normalizeCinematographyLock('  "none"  ')).toBeUndefined();

    // Explicit option beats title-page lock
    const explicitLock = 'Large-format 65mm monochrome feel, deep ink blacks, silver highlights, crisp organic grain.';
    const fromOption = (generator as any).finalizeDirectorSequence(
      { ...baseSeq, metadata: { ...baseSeq.metadata, cinematography_lock: llmLock } },
      { movieId: 'lock_test', cinematographyLock: explicitLock },
      undefined,
      {
        title_page: { 'Cinematography Lock': titleLock },
        scenes: [],
      },
    );
    expect(fromOption.metadata.cinematography_lock).toBe(explicitLock);
  });

  it('persists and reuses cinematography_lock.json across series episodes via the shared vault', async () => {
    const tmpOut = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-series-lock-'));
    const makeSeriesNss = (ep: number) => `Title: Series Ep ${ep}
Author: Test
Format: NoosphereScreenplay v0.2

/*== CAST ==
@ALICE
  dna: Woman in wool coat.
  sex: female
  age: 35
== ZONES ==
{desk_zone}
  posture: seated
  furniture: executive desk
== SETS ==
#OFFICE
  slug: INT. OFFICE - NIGHT
  set_id: executive_office
  desc: Dim walnut office at night.
  zones: {desk_zone}
  lighting_preset: moody_walnut_desk_lamp
== SERIES ==
  series_id: test_lock_series
  episode: ${ep}
  recurring_cast: [@ALICE]
==*/

#OFFICE

>> ep${ep}_beat_1
  blocking:
    @ALICE: {desk_zone} seated

ALICE
Checking the ledger.
`;
    const ep1Path = path.join(tmpOut, 'ep1.nss.md');
    const ep2Path = path.join(tmpOut, 'ep2.nss.md');
    await fs.writeFile(ep1Path, makeSeriesNss(1), 'utf-8');
    await fs.writeFile(ep2Path, makeSeriesNss(2), 'utf-8');

    const ep1Lock = 'Shot on 35mm Kodak Vision3 500T, warm tungsten practicals, deep slate shadows, fine photochemical grain.';
    const ep2LlmLock = 'Shot on harsh digital monochrome with cyan strobe lighting and heavy artificial vignette.';
    let baselineCallIdx = 0;
    const generateObject = vi.fn().mockImplementation(async (prompt: string) => {
      if (!prompt.includes('Generate the minimal director shot list JSON')) {
        return { has_contradiction: false };
      }
      baselineCallIdx++;
      const lock = baselineCallIdx === 1 ? ep1Lock : ep2LlmLock;
      return {
        movie_id: baselineCallIdx === 1 ? 'ep1_movie' : 'ep2_movie',
        metadata: { title: `Ep ${baselineCallIdx}`, global_style: 'Cinematic', cinematography_lock: lock },
        characters: [{ id: 'ALICE', dna_prompt: 'Woman in wool coat.' }],
        locations: [{ id: 'INT. OFFICE - NIGHT', slug: 'INT. OFFICE - NIGHT', location_prompt: 'Dim office' }],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'INT. OFFICE - NIGHT',
            beats: [{ beat_id: `ep${baselineCallIdx}_beat_1`, description: 'Checking.' }],
            shots: [
              {
                shot_id: 'shot_001',
                beat: `ep${baselineCallIdx}_beat_1`,
                shot_type: 'MCU',
                camera: { shot_type: 'MCU', camera_movement: 'static' },
                subject: 'ALICE',
                visual_details: 'Alice checks the ledger.',
                dialogue: { speaker_id: 'ALICE', text: 'Checking the ledger.' },
              },
            ],
          },
        ],
      };
    });

    const directSpy = vi.spyOn(DramaticDirector.prototype, 'direct').mockImplementation(async (seq: any) => seq);
    const covSpy = vi.spyOn(CoverageValidator.prototype, 'validate').mockImplementation(async (seq: any) => ({
      sequence: seq,
      report: { passed: true } as any,
    }));

    try {
      const generator = new DirectorShotlistGenerator({ generateText: vi.fn(), generateObject });
      const ep1 = await generator.generateShotList(ep1Path, { movieId: 'ep1_movie', outputDir: tmpOut });
      const vaultDir = path.join(tmpOut, 'series', 'test_lock_series', 'vault');
      expect(ep1.metadata.cinematography_lock).toBe(ep1Lock);
      expect(loadSeriesCinematographyLockSync(vaultDir)).toBe(ep1Lock);

      // Ep 2 automatically inherits Ep 1's lock verbatim and passes it into baseline prompt
      const ep2 = await generator.generateShotList(ep2Path, { movieId: 'ep2_movie', outputDir: tmpOut });
      expect(ep2.metadata.cinematography_lock).toBe(ep1Lock);
      const baselineCalls = generateObject.mock.calls.filter(
        call => typeof call[0] === 'string' && call[0].includes('Generate the minimal director shot list JSON'),
      );
      expect(baselineCalls).toHaveLength(2);
      expect(baselineCalls[1][0]).toContain(`CINEMATOGRAPHY LOCK (PRESERVE VERBATIM): ${ep1Lock}`);

      // Explicit save with force updates the lock
      const overrideLock = 'Shot on 35mm Vision3 250D, crisp tungsten-balanced highlights, natural wood grain, zero CGI sheen.';
      await saveSeriesCinematographyLock(vaultDir, overrideLock, { force: true });
      expect(loadSeriesCinematographyLockSync(vaultDir)).toBe(overrideLock);
    } finally {
      directSpy.mockRestore();
      covSpy.mockRestore();
      await fs.rm(tmpOut, { recursive: true, force: true });
    }
  });

  it('strips leading $ and includes dynamic_props in discoverSetInventory, and scopes set props per scene in multi-set shotlists', async () => {
    const execInv = await discoverSetInventory(undefined, 'executive_office');
    expect(execInv.props).toContain('CASE_DOSSIER');
    expect(execInv.props).toContain('DESK_LAMP');
    expect(execInv.props).toContain('EXECUTIVE_BRIEFCASE');
    expect(execInv.props.some(p => p.startsWith('$'))).toBe(false);

    const tmpOut = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-multiset-props-'));
    const scriptPath = path.join(tmpOut, 'ep.nss.md');
    await fs.writeFile(
      scriptPath,
      `Title: Multiset Props Test
Author: Test
Format: NoosphereScreenplay v0.2

/*== CAST ==
@BENNETT_BRENNAN
  dna: Man in tuxedo.
  sex: male
  age: 46
== PROPS ==
$BENNETT_BRIEFCASE: Black leather briefcase
  placement: surface({service_foyer_zone})
$SILVER_TRAY: Polished silver tray
  placement: surface({exec_at_desk_zone})
$SPEAKERPHONE_CONSOLE: Black executive speakerphone console
  placement: surface({exec_at_desk_zone})
== ZONES ==
{service_foyer_zone}
  posture: standing
  furniture: foyer
{exec_at_desk_zone}
  posture: seated
  furniture: executive desk
== SETS ==
#PENTHOUSE
  slug: INT. PENTHOUSE - NIGHT
  set_id: penthouse_suite_1010_anniversary_salon
  zones: {service_foyer_zone}
#OFFICE
  slug: INT. OFFICE - NIGHT
  set_id: executive_office
  zones: {exec_at_desk_zone}
==*/

#PENTHOUSE

>> b1 | axis: BENNETT_BRENNAN<->BENNETT_BRENNAN | a_side: south
  blocking:
    @BENNETT_BRENNAN: {service_foyer_zone} standing
BENNETT_BRENNAN
Checking the briefcase.

#OFFICE

>> b2 | axis: BENNETT_BRENNAN<->BENNETT_BRENNAN | a_side: south
  blocking:
    @BENNETT_BRENNAN: {exec_at_desk_zone} seated
BENNETT_BRENNAN
Checking the tray and speakerphone.
`,
      'utf-8',
    );

    const generateObject = vi.fn(async () => ({
      movie_id: 'multiset_props',
      metadata: { title: 'Multiset Props Test', global_style: 'Cinematic' },
      characters: [{ id: 'BENNETT_BRENNAN', dna_prompt: 'Man in tuxedo.' }],
      locations: [
        { id: 'INT. PENTHOUSE - NIGHT', location_prompt: 'Penthouse' },
        { id: 'INT. OFFICE - NIGHT', location_prompt: 'Office' },
      ],
      props: [
        { id: 'BENNETT_BRIEFCASE', prompt: 'Black leather briefcase' },
        { id: 'SILVER_TRAY', prompt: 'Polished silver tray' },
        { id: 'SPEAKERPHONE_CONSOLE', prompt: 'Black executive speakerphone console' },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. PENTHOUSE - NIGHT',
          standing_set_id: 'penthouse_suite_1010_anniversary_salon',
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'b1',
              shot_type: 'INSERT',
              camera: { shot_type: 'INSERT', camera_movement: 'static' },
              subject: 'BENNETT_BRIEFCASE',
              blocking_anchor: 'service_foyer_zone',
              visual_details: 'Insert of bennett briefcase resting on floor.',
            },
          ],
        },
        {
          scene_id: 'scene_02',
          location_id: 'INT. OFFICE - NIGHT',
          standing_set_id: 'executive_office',
          shots: [
            {
              shot_id: 'shot_002',
              beat: 'b2',
              shot_type: 'INSERT',
              camera: { shot_type: 'INSERT', camera_movement: 'static' },
              subject: 'SILVER_TRAY',
              blocking_anchor: 'exec_at_desk_zone',
              visual_details: 'Insert of silver tray resting on desk.',
            },
            {
              shot_id: 'shot_003',
              beat: 'b2',
              shot_type: 'INSERT',
              camera: { shot_type: 'INSERT', camera_movement: 'static' },
              subject: 'SPEAKERPHONE_CONSOLE',
              blocking_anchor: 'exec_at_desk_zone',
              visual_details: 'Insert of speakerphone console resting on desk.',
            },
          ],
        },
      ],
    }));

    const directSpy = vi.spyOn(DramaticDirector.prototype, 'direct').mockImplementation(async (seq: any) => seq);
    const covSpy = vi.spyOn(CoverageValidator.prototype, 'validate').mockImplementation(async (seq: any) => ({
      sequence: seq,
      report: { passed: true } as any,
    }));

    try {
      const generator = new DirectorShotlistGenerator({ generateText: vi.fn(), generateObject });
      const seq = await generator.generateShotList(scriptPath, { movieId: 'multiset_props', outputDir: tmpOut });
      const scene1Subj = seq.scenes[0].shots.map(s => s.subject);
      const scene2Subj = seq.scenes[1].shots.map(s => s.subject);
      expect(scene1Subj).not.toContain('EXECUTIVE_BRIEFCASE');
      expect(scene1Subj).toContain('BENNETT_BRIEFCASE');
      expect(scene2Subj).not.toContain('SILVER_TUREEN');
      expect(scene2Subj).not.toContain('SPEAKERPHONE');
      expect(scene2Subj).toContain('SILVER_TRAY');
      expect(scene2Subj).toContain('SPEAKERPHONE_CONSOLE');
    } finally {
      directSpy.mockRestore();
      covSpy.mockRestore();
      await fs.rm(tmpOut, { recursive: true, force: true });
    }
  });
});

describe('reconcileDialogueShotBeats', () => {
  it('snaps drifted, split, and merged dialogue shots to authoritative NSS beats without shifting valid repeated lines or _sub beats', () => {
    const nssBeats: any[] = [
      {
        beat_id: 'ep01_ch03_beat_1',
        dialogue: [],
      },
      {
        beat_id: 'ep01_ch03_beat_2',
        dialogue: [
          { speaker_id: 'HASSAN_CALLAHAN', text: 'Copy.' },
          { speaker_id: 'WALTER_ZIMMER', text: 'Running the shift, huh?' },
        ],
      },
      {
        beat_id: 'ep01_ch03_beat_3',
        dialogue: [
          { speaker_id: 'WALTER_ZIMMER', text: "Cold coffee beats a cold grave, doesn't it? Town Hall likes its deaths tidy." },
          { speaker_id: 'HASSAN_CALLAHAN', text: "Nobody's playing hero." },
          { speaker_id: 'WALTER_ZIMMER', text: 'Good. Heroes are hell on a fixed income.' },
          { speaker_id: 'WALTER_ZIMMER', text: 'You want to shake Town Hall, count who is standing under it first.' },
        ],
      },
      {
        beat_id: 'ep01_ch03_beat_4',
        dialogue: [
          { speaker_id: 'SHERIFF_BRADY', text: "Callahan, you copy? Storm's eating the county line. Keep your house quiet till the plows run." },
          { speaker_id: 'HASSAN_CALLAHAN', text: 'Copy.' },
        ],
      },
    ];

    const shots: any[] = [
      // Single-line drift (placed on beat_2, belongs on beat_3)
      {
        shot_id: 'shot_063',
        beat: 'ep01_ch03_beat_2',
        dialogue: { speaker_id: 'HASSAN_CALLAHAN', text: "Nobody's playing hero." },
      },
      // Split monologue chunk drift (placed on beat_2, belongs on beat_3)
      {
        shot_id: 'shot_062',
        beat: 'ep01_ch03_beat_2',
        end_beat: 'ep01_ch03_beat_2',
        dialogue: { speaker_id: 'WALTER_ZIMMER', text: "Cold coffee beats a cold grave, doesn't it?" },
      },
      // Merged two-line shot drift (placed on beat_2, belongs on beat_3)
      {
        shot_id: 'shot_068',
        beat: 'ep01_ch03_beat_2',
        dialogue: { speaker_id: 'WALTER_ZIMMER', text: 'Good. Heroes are hell on a fixed income. You want to shake Town Hall, count who is standing under it first.' },
      },
      // Drift with end_beat earlier than target (placed on beat_3, belongs on beat_4)
      {
        shot_id: 'shot_070',
        beat: 'ep01_ch03_beat_3',
        end_beat: 'ep01_ch03_beat_3',
        dialogue: { speaker_id: 'SHERIFF_BRADY', text: "Callahan, you copy? Storm's eating the county line. Keep your house quiet till the plows run." },
      },
      // Repeated short line already on a valid beat (must NOT jump back to beat_2)
      {
        shot_id: 'shot_072',
        beat: 'ep01_ch03_beat_4',
        dialogue: { speaker_id: 'HASSAN_CALLAHAN', text: 'Copy.' },
      },
      // Kinetic sub-beat must NOT be rewritten
      {
        shot_id: 'shot_sub',
        beat: 'ep01_ch03_beat_2_sub2',
        dialogue: { speaker_id: 'WALTER_ZIMMER', text: 'Running the shift, huh?' },
      },
    ];

    const reconciled = reconcileDialogueShotBeats(shots, nssBeats);
    expect(reconciled).toBe(4);
    expect(shots[0].beat).toBe('ep01_ch03_beat_3');
    expect(shots[1].beat).toBe('ep01_ch03_beat_3');
    expect(shots[1].end_beat).toBeUndefined();
    expect(shots[2].beat).toBe('ep01_ch03_beat_3');
    expect(shots[3].beat).toBe('ep01_ch03_beat_4');
    expect(shots[3].end_beat).toBeUndefined();
    expect(shots[4].beat).toBe('ep01_ch03_beat_4');
    expect(shots[5].beat).toBe('ep01_ch03_beat_2_sub2');
  });

  it('relocates stranded non-dialogue transition shots before end_beat and advances sandwiched stale non-dialogue shots', () => {
    const nssBeats: any[] = [
      {
        beat_id: 'ep01_ch02_beat_3',
        dialogue: [{ speaker_id: 'CLAIRE_EATON', text: 'Sign the overtime sheet.' }],
      },
      {
        beat_id: 'ep01_ch02_beat_4',
        dialogue: [
          { speaker_id: 'HASSAN_CALLAHAN', text: 'Roads are closed. County is not coming.' },
          { speaker_id: 'CLAIRE_EATON', text: 'The maintenance log stays in my binder.' },
        ],
      },
    ];

    const shots: any[] = [
      {
        shot_id: 'shot_043',
        beat: 'ep01_ch02_beat_3',
        dialogue: { speaker_id: 'CLAIRE_EATON', text: 'Sign the overtime sheet.' },
      },
      // Dialogue shots from beat_4 drifted onto beat_3 and will be reconciled to beat_4
      {
        shot_id: 'shot_044',
        beat: 'ep01_ch02_beat_3',
        dialogue: { speaker_id: 'HASSAN_CALLAHAN', text: 'Roads are closed. County is not coming.' },
      },
      // Sandwiched stale non-dialogue reaction shot between beat_4 shots
      {
        shot_id: 'shot_045',
        beat: 'ep01_ch02_beat_3',
        shot_type: 'CU',
        dialogue: null,
      },
      {
        shot_id: 'shot_046',
        beat: 'ep01_ch02_beat_4',
        dialogue: { speaker_id: 'CLAIRE_EATON', text: 'The maintenance log stays in my binder.' },
      },
      // Stranded non-dialogue beat_3 -> beat_4 transition shot (mirrors shot_048)
      {
        shot_id: 'shot_048',
        beat: 'ep01_ch02_beat_3',
        end_beat: 'ep01_ch02_beat_4',
        shot_type: 'MS',
        dialogue: null,
      },
      {
        shot_id: 'shot_049',
        beat: 'ep01_ch02_beat_4',
        shot_type: 'CU',
        dialogue: null,
      },
    ];

    const reconciled = reconcileDialogueShotBeats(shots, nssBeats);
    expect(reconciled).toBeGreaterThanOrEqual(3);
    expect(shots.map(s => s.shot_id)).toEqual([
      'shot_043',
      'shot_048',
      'shot_044',
      'shot_045',
      'shot_046',
      'shot_049',
    ]);
    expect(shots.find(s => s.shot_id === 'shot_048')?.beat).toBe('ep01_ch02_beat_3');
    expect(shots.find(s => s.shot_id === 'shot_048')?.end_beat).toBe('ep01_ch02_beat_4');
    expect(shots.find(s => s.shot_id === 'shot_045')?.beat).toBe('ep01_ch02_beat_4');
  });
});

describe('splitLongMonologueShots visual_details shot-scale sync', () => {
  it('rewrites shot-scale phrasing on continuation chunks to match their new shot_type', () => {
    const shots = [
      {
        shot_id: 'shot_068',
        beat: 'ep01_ch03_beat_3',
        shot_type: 'CU',
        camera: { shot_type: 'CU', angle: '3q_frontal_right', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'static' },
        subject: 'WALTER_ZIMMER',
        visual_details: 'Sustained close-up on Walter Zimmer behind the bar, eyes sharp and unblinking beneath the warm brass sconce as he presses his advantage.',
        dialogue: {
          speaker_id: 'WALTER_ZIMMER',
          text: 'Good heroes are hell on a fixed income and nobody around here retires clean when Town Hall audits the ledger. Meadowbrook takes its draft every Friday night whether your incident sheet looks pretty or not. You want to shake Town Hall, count who is standing under it first before you sign anything.',
        },
        target_duration_seconds: 24.0,
      },
    ];

    const split = splitLongMonologueShots(shots, 10.0, 28);
    expect(split.length).toBeGreaterThanOrEqual(3);
    expect(split[0].shot_type).toBe('CU');
    expect(split[0].visual_details).toContain('Sustained close-up on Walter Zimmer');
    expect(split[1].shot_type).toBe('MCU');
    expect(split[1].visual_details).toContain('Sustained medium close-up on Walter Zimmer');
    expect(split[2].shot_type).toBe('MS');
    expect(split[2].visual_details).toContain('Sustained medium shot on Walter Zimmer');
  });
});

describe('compileFullSource voice_only inference', () => {
  it('marks unblocked off-screen-only speakers as voice_only while keeping action-tagged silent actors on-camera', () => {
    const src = `Title: Voicemail Safeguard
Author: Test
Format: NoosphereScreenplay v0.2

/*== CAST ==
@NADIA_CALLAHAN
  dna: Nadia Callahan, grounded thriller character in neutral wardrobe and expression
  scope: episode

@CLAIRE_EATON
  dna: 49-year-old woman in tailored charcoal blazer, calm neutral expression.
  scope: series

@SILENT_WITNESS
  dna: 55-year-old man in grey overcoat, calm neutral expression.
  scope: episode

== ZONES ==
{desk_zone}
  posture: seated
  furniture: wooden desk

== SETS ==
#OFFICE
  slug: INT. Office - NIGHT
  set_id: executive_office
  desc: Small walnut municipal office
  zones: {desk_zone}
==*/

#OFFICE

>> beat_1
  blocking:
    @CLAIRE_EATON: {desk_zone} seated

@CLAIRE_EATON listens as @SILENT_WITNESS watches from the corner.

NADIA_CALLAHAN (V.O.)
Leave the ledger untouched.

CLAIRE_EATON
Not tonight.
`;

    const meta = compileFullSource(src, { draft: true });
    const nadia = meta.characters.find(c => c.id === 'NADIA_CALLAHAN');
    const claire = meta.characters.find(c => c.id === 'CLAIRE_EATON');
    const witness = meta.characters.find(c => c.id === 'SILENT_WITNESS');
    expect(nadia?.presence).toBe('voice_only');
    expect(claire?.presence).toBeUndefined();
    expect(witness?.presence).toBeUndefined();
  });
});


