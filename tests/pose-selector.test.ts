import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  clearPoseCatalogCache,
  isPoseCompatibleWithPosture,
  loadPoseCatalog,
  populateSequenceCharacterPoses,
  resolveCharacterPoseId,
  resolvePosePromptMetadata,
  sanitizePosePromptDescription,
  selectPoseForActor,
} from '../src/pipeline/pose-selector';
import { buildDirectorVideoPrompt } from '../src/pipeline/director/prompts';
import { MannequinEditor } from '../src/pipeline/mannequin-editor';
import { patchDirectorShot } from '../src/pipeline/director/shot-patcher';
import { DirectorSequenceSchema } from '../src/schemas/director-sequence';

const tmpDirs: string[] = [];

afterEach(async () => {
  clearPoseCatalogCache();
  while (tmpDirs.length > 0) {
    const dir = tmpDirs.pop()!;
    await fs.rm(dir, { recursive: true, force: true });
  }
});

describe('pose-selector', () => {
  it('loads the scaled narrative catalog with zero rejected entries and all 28 pilot poses intact', () => {
    const catalog = loadPoseCatalog();
    expect(catalog).not.toBeNull();
    expect(catalog!.schema_version).toBe(1);
    expect(catalog!.total_poses).toBeGreaterThanOrEqual(100);
    expect(catalog!.poses).toHaveLength(catalog!.total_poses);
    expect(catalog!.poses.filter((p) => p.qa_status === 'rejected')).toHaveLength(0);
    const ids = new Set(catalog!.poses.map((p) => p.pose_id));
    for (const pilotId of [
      'standing_arms_crossed',
      'sitting_typing_at_desk',
      'upper_phone_to_ear',
      'lying_flat_and_still',
      'kneeling_one_knee_down',
    ]) {
      expect(ids.has(pilotId)).toBe(true);
    }
  });

  it('matches newly added narrative poses via Tier-2 catalog scoring while staying conservative on generic dialogue', () => {
    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'MS',
        shotVisualDetails: 'Alice is texting on a phone near the window.',
        isSubject: true,
      }),
    ).toBe('everyday_texting_on_a_phone');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'MS',
        shotVisualDetails: 'Alice stands holding an umbrella in the rain.',
        isSubject: true,
      }),
    ).toBe('everyday_holding_an_umbrella');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'MS',
        shotVisualDetails: 'Alice checks the time impatiently.',
        isSubject: true,
      }),
    ).toBe('everyday_checking_the_time');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'MS',
        shotVisualDetails: 'Alice waves hello across the lobby.',
        isSubject: true,
      }),
    ).toBe('standing_waving_hello');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'MCU',
        shotVisualDetails: 'Alice looks at Bob and delivers her line steadily.',
        isSubject: true,
      }),
    ).toBeUndefined();
  });

  it('enforces posture compatibility across layers', () => {
    const catalog = loadPoseCatalog()!;
    const byId = new Map(catalog.poses.map((p) => [p.pose_id, p]));

    expect(isPoseCompatibleWithPosture(byId.get('upper_arms_folded')!, 'standing')).toBe(true);
    expect(isPoseCompatibleWithPosture(byId.get('upper_arms_folded')!, 'sitting')).toBe(true);
    expect(isPoseCompatibleWithPosture(byId.get('upper_arms_folded')!, 'seated_at_table')).toBe(true);
    expect(isPoseCompatibleWithPosture(byId.get('sitting_typing_at_desk')!, 'sitting')).toBe(true);
    expect(isPoseCompatibleWithPosture(byId.get('sitting_typing_at_desk')!, 'standing')).toBe(false);
    expect(isPoseCompatibleWithPosture(byId.get('standing_arms_crossed')!, 'sitting')).toBe(false);
    expect(isPoseCompatibleWithPosture(byId.get('kneeling_one_knee_down')!, 'kneeling')).toBe(true);
    expect(isPoseCompatibleWithPosture(byId.get('lying_flat_and_still')!, 'lying')).toBe(true);
    expect(
      isPoseCompatibleWithPosture(
        { ...byId.get('standing_neutral_stance')!, qa_status: 'rejected' },
        'standing',
      ),
    ).toBe(false);
  });

  it('matches high-confidence physical cues accurately', () => {
    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'sitting',
        shotType: 'MS',
        shotVisualDetails: 'Alice sits typing at her keyboard.',
        isSubject: true,
      }),
    ).toBe('sitting_typing_at_desk');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'MCU',
        shotVisualDetails: 'Alice adjusts her glasses nervously.',
        isSubject: true,
      }),
    ).toBe('upper_adjusting_glasses');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'sitting',
        shotType: 'MCU',
        shotVisualDetails: 'Alice puts a hand over her mouth, stifling a gasp.',
        isSubject: true,
      }),
    ).toBe('upper_hand_over_mouth');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'WS',
        shotVisualDetails: 'Alice stands with arms crossed.',
        isSubject: true,
      }),
    ).toBe('standing_arms_crossed');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'sitting',
        shotType: 'MS',
        shotVisualDetails: 'Alice sits with arms crossed.',
        isSubject: true,
      }),
    ).toBe('sitting_seated_with_arms_crossed');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'sitting',
        shotType: 'MCU',
        shotVisualDetails: 'Alice folds her arms.',
        isSubject: true,
      }),
    ).toBe('upper_arms_folded');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'MCU',
        shotVisualDetails: 'Alice holds a phone to her ear.',
        isSubject: true,
      }),
    ).toBe('upper_phone_to_ear');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'sitting',
        shotType: 'MS',
        shotVisualDetails: 'Alice props her chin on her hand.',
        isSubject: true,
      }),
    ).toBe('sitting_chin_on_hand');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'sitting',
        shotType: 'MS',
        shotVisualDetails: 'Alice leans forward with elbows on knees.',
        isSubject: true,
      }),
    ).toBe('sitting_elbows_on_knees');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'sitting',
        shotType: 'MS',
        shotVisualDetails: 'Alice rests her ankle on her knee.',
        isSubject: true,
      }),
    ).toBe('sitting_ankle_on_knee');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'kneeling',
        shotType: 'MS',
        shotVisualDetails: 'Alice kneels on one knee by the door.',
        isSubject: true,
      }),
    ).toBe('kneeling_one_knee_down');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'lying',
        shotType: 'WS',
        shotVisualDetails: 'Alice lies flat on her back.',
        isSubject: true,
      }),
    ).toBe('lying_flat_and_still');
  });

  it('isolates pose cues per character in multi-character shots', () => {
    const seq = {
      characters: [{ id: 'ALICE' }, { id: 'BOB' }],
      scenes: [
        {
          beats: [{ beat_id: 'b1', description: 'Alice folds her arms. Bob listens quietly.' }],
          world_states: [
            {
              beat_id: 'b1',
              actors: {
                ALICE: { character_id: 'ALICE', posture: 'standing' },
                BOB: { character_id: 'BOB', posture: 'standing' },
              },
            },
          ],
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'b1',
              shot_type: '2S',
              subject: 'ALICE',
              visual_details: 'Alice folds her arms tightly. Bob watches across the room.',
              character_postures: { ALICE: 'standing', BOB: 'standing' },
            },
          ],
        },
      ],
    };

    populateSequenceCharacterPoses(seq);
    expect((seq.scenes[0].world_states[0].actors.ALICE as any).pose_id).toBe('standing_arms_crossed');
    expect((seq.scenes[0].world_states[0].actors.BOB as any).pose_id).toBeUndefined();
    expect((seq.scenes[0].shots[0] as any).character_poses).toEqual({
      ALICE: 'standing_arms_crossed',
    });
  });

  it('stays conservative on generic dialogue, INSERT, and montage shots', () => {
    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'MCU',
        shotVisualDetails: 'Alice looks at Bob and delivers her line steadily.',
        isSubject: true,
      }),
    ).toBeUndefined();
    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'INSERT',
        shotVisualDetails: 'Alice points forward at a key.',
        isSubject: true,
      }),
    ).toBeUndefined();
    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'MS',
        isMontage: true,
        shotVisualDetails: 'Alice crosses her arms.',
        isSubject: true,
      }),
    ).toBeUndefined();
  });

  it('validates DirectorSequenceSchema with character_poses and ActorState.pose_id', () => {
    const parsed = DirectorSequenceSchema.parse({
      movie_id: 'test-pose-movie',
      metadata: { title: 'Test', global_style: 'naturalistic' },
      characters: [{ id: 'ALICE', dna_prompt: 'woman', voice_ref_wav: 'a.wav' }],
      locations: [{ id: 'loc1', location_prompt: 'room' }],
      scenes: [
        {
          scene_id: 's1',
          location_id: 'loc1',
          beats: [{ beat_id: 'b1', description: 'Opening' }],
          world_states: [
            {
              beat_id: 'b1',
              actors: {
                ALICE: {
                  character_id: 'ALICE',
                  zone: 'zone_a',
                  posture: 'standing',
                  pose_id: 'standing_arms_crossed',
                  props_held: [],
                },
              },
              props: {},
              blocking_changed: false,
            },
          ],
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'b1',
              shot_type: 'MS',
              visual_details: 'Alice stands.',
              character_postures: { ALICE: 'standing' },
              character_poses: { ALICE: 'standing_arms_crossed' },
            },
          ],
        },
      ],
    });
    expect(parsed.scenes[0].shots[0].character_poses).toEqual({ ALICE: 'standing_arms_crossed' });
    expect(parsed.scenes[0].world_states![0].actors.ALICE.pose_id).toBe('standing_arms_crossed');
  });

  it('patchDirectorShot sets, clears, and rejects unknown pose IDs', async () => {
    const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-pose-patch-'));
    tmpDirs.push(tmpRoot);
    const directorDir = path.join(tmpRoot, 'm1', 'director');
    await fs.mkdir(directorDir, { recursive: true });
    await fs.writeFile(
      path.join(directorDir, 'director_sequence.json'),
      JSON.stringify({
        movie_id: 'm1',
        metadata: { title: 'Test', global_style: 'naturalistic' },
        characters: [{ id: 'ALICE', dna_prompt: 'woman', voice_ref_wav: 'a.wav' }],
        locations: [{ id: 'loc1', location_prompt: 'room' }],
        scenes: [
          {
            scene_id: 's1',
            location_id: 'loc1',
            shots: [
              {
                shot_id: 'shot_001',
                shot_type: 'MS',
                visual_details: 'Alice stands.',
                character_postures: { ALICE: 'standing' },
              },
            ],
          },
        ],
      }),
    );

    const setRes = await patchDirectorShot({
      outputDir: tmpRoot,
      movieId: 'm1',
      shotId: 'shot_001',
      patch: { characterPoses: { ALICE: 'standing_arms_crossed' } },
    });
    expect(setRes.changed_fields).toContain('character_poses');
    const afterSet = JSON.parse(await fs.readFile(setRes.sequence_path, 'utf-8'));
    expect(afterSet.scenes[0].shots[0].character_poses).toEqual({ ALICE: 'standing_arms_crossed' });

    await expect(
      patchDirectorShot({
        outputDir: tmpRoot,
        movieId: 'm1',
        shotId: 'shot_001',
        patch: { characterPoses: { ALICE: 'nonexistent_pose_xyz' } },
      }),
    ).rejects.toThrow(/Unknown pose_id/);

    const clearRes = await patchDirectorShot({
      outputDir: tmpRoot,
      movieId: 'm1',
      shotId: 'shot_001',
      patch: { characterPoses: { ALICE: null } },
    });
    const afterClear = JSON.parse(await fs.readFile(clearRes.sequence_path, 'utf-8'));
    expect(afterClear.scenes[0].shots[0].character_poses).toBeUndefined();
  });

  it('resolves character pose IDs with metadata > shot > beat precedence and humanizes fallbacks', () => {
    expect(
      resolveCharacterPoseId(
        'alice',
        { character_poses: { ALICE: 'standing_arms_crossed' } },
        { pose_id: 'upper_phone_to_ear' },
        { pose_id: 'standing_hands_on_hips' },
      ),
    ).toBe('upper_phone_to_ear');
    expect(
      resolveCharacterPoseId(
        'alice',
        { character_poses: { ALICE: 'standing_arms_crossed' } },
        {},
        { pose_id: 'standing_hands_on_hips' },
      ),
    ).toBe('standing_arms_crossed');
    expect(
      resolveCharacterPoseId(
        'ALICE',
        {},
        undefined,
        { pose_id: 'standing_hands_on_hips' },
      ),
    ).toBe('standing_hands_on_hips');
    expect(resolveCharacterPoseId('ALICE', {}, {}, {})).toBeUndefined();

    const catalogMeta = resolvePosePromptMetadata('sitting_chin_on_hand');
    expect(catalogMeta).not.toBeNull();
    expect(catalogMeta!.poseId).toBe('sitting_chin_on_hand');
    expect(catalogMeta!.label.length).toBeGreaterThan(0);
    expect(catalogMeta!.description).toBeTruthy();

    const fallbackMeta = resolvePosePromptMetadata('standing_custom_wave_pose', null);
    expect(fallbackMeta).toEqual({
      poseId: 'standing_custom_wave_pose',
      label: 'Custom wave pose',
    });
    expect(resolvePosePromptMetadata(undefined)).toBeNull();
  });

  it('syncs active pose metadata into buildDirectorVideoPrompt without altering unposed shots', () => {
    const baseSeq: any = {
      movie_id: 'pose_prompt_test',
      metadata: { title: 'Pose Test', global_style: 'naturalistic' },
      characters: [{ id: 'ALICE', dna_prompt: 'woman in dark blazer', voice_ref_wav: 'a.wav' }],
      locations: [{ id: 'loc1', location_prompt: 'quiet office' }],
      scenes: [],
    };
    const baseScene: any = {
      scene_id: 's1',
      location_id: 'loc1',
      beats: [{ beat_id: 'b1', description: 'Opening' }],
      world_states: [
        {
          beat_id: 'b1',
          actors: {
            ALICE: { character_id: 'ALICE', zone: 'chair_zone', posture: 'sitting', props_held: [] },
          },
          props: {},
          blocking_changed: false,
        },
      ],
      shots: [],
    };

    const chinMeta = resolvePosePromptMetadata('sitting_chin_on_hand')!;
    const posedPrompt = buildDirectorVideoPrompt(
      {
        shot_id: 'shot_001',
        beat: 'b1',
        shot_type: 'MS',
        camera_movement: 'static',
        subject: 'ALICE',
        visual_details: 'Alice sits quietly.',
        character_postures: { ALICE: 'sitting' },
        character_poses: { ALICE: 'sitting_chin_on_hand' },
      } as any,
      baseScene,
      baseSeq,
      {
        charactersInFrame: [
          { character_id: 'ALICE', screen_side: 'center', posture: 'sitting', pose_id: 'sitting_chin_on_hand' },
        ],
      },
    );
    expect(posedPrompt).toContain(`pose: ${chinMeta.label}`);
    expect(posedPrompt).toContain(`Active pose: ${chinMeta.label} (sitting_chin_on_hand)`);
    expect(posedPrompt).not.toContain('EMPTY HANDS resting naturally in their lap');
    expect(posedPrompt).not.toContain('EMPTY HANDS resting naturally at their sides');
    expect(posedPrompt).toContain('preserving their Frame-1 posed arm and hand positions');

    const lyingPrompt = buildDirectorVideoPrompt(
      {
        shot_id: 'shot_002',
        beat: 'b1',
        shot_type: 'WS',
        camera_movement: 'static',
        subject: 'ALICE',
        visual_details: 'Alice lies still on the bed.',
        character_postures: { ALICE: 'lying' },
        character_poses: { ALICE: 'lying_flat_and_still' },
      } as any,
      baseScene,
      baseSeq,
      {
        charactersInFrame: [
          { character_id: 'ALICE', screen_side: 'center', posture: 'lying', pose_id: 'lying_flat_and_still' },
        ],
      },
    );
    expect(lyingPrompt).toContain('MUST REMAIN LYING FLAT');
    expect(lyingPrompt).toContain('lying_flat_and_still');

    const unposedPrompt = buildDirectorVideoPrompt(
      {
        shot_id: 'shot_003',
        beat: 'b1',
        shot_type: 'MS',
        camera_movement: 'static',
        subject: 'ALICE',
        visual_details: 'Alice sits quietly.',
        character_postures: { ALICE: 'sitting' },
      } as any,
      baseScene,
      baseSeq,
      {
        charactersInFrame: [
          { character_id: 'ALICE', screen_side: 'center', posture: 'sitting' },
        ],
      },
    );
    expect(unposedPrompt).toContain('EMPTY HANDS resting naturally in their lap');
    expect(unposedPrompt).not.toContain('Active pose:');
  });

  it('locks active pose instead of seated lap grounding in MannequinEditor edit prompts', async () => {
    const fakeEdit = vi.fn().mockResolvedValue(Buffer.from('styled-img'));
    const fakeProvider: any = { editMannequin: fakeEdit };
    const fakeOpt: any = {
      optimizeImagePrompt: vi.fn().mockImplementation(async (prompt: string) => prompt),
    };
    const editor = new MannequinEditor(fakeProvider, fakeOpt);

    const chinMeta = resolvePosePromptMetadata('sitting_chin_on_hand')!;
    await editor.editShot(
      Buffer.from('beauty-img'),
      {
        camera: { name: 'CAM_MS_ALICE', focal_length_mm: 50 },
        characters_in_frame: [
          {
            character_id: 'ALICE',
            mannequin_color: 'red',
            screen_side: 'center',
            role_in_shot: 'subject',
            posture: 'sitting',
            pose_id: 'sitting_chin_on_hand',
            facing_camera: true,
            facing_direction: 'three-quarter front-left',
            z_local: -1.6,
            box_2d: [0.3, 0.15, 0.7, 0.95],
          },
        ],
      },
      { scene_id: 's1', shots: [], scene_bible: { cast: [] } } as any,
      {
        movie_id: 'pose_me_test',
        characters: [{ id: 'ALICE', presence: 'on_screen', dna_prompt: 'woman in blazer' }],
        props: [],
      } as any,
      {
        shot_id: 'shot_001',
        shot_type: 'MS',
        subject: 'ALICE',
        character_postures: { ALICE: 'sitting' },
        character_poses: { ALICE: 'sitting_chin_on_hand' },
        visual_details: 'Alice sits with chin on hand.',
      } as any,
      new Map([['ALICE', Buffer.from('alice-dna')]]),
    );

    const step1Prompt = fakeEdit.mock.calls[0][2] as string;
    const step1Extra = fakeOpt.optimizeImagePrompt.mock.calls[0][2]?.extraContext as string;
    expect(step1Prompt).toContain(`[pose_id: sitting_chin_on_hand]`);
    expect(step1Prompt).toContain('[LOCKED ACTIVE POSE & EMPTY-HANDS CONTINUITY — ALICE]');
    expect(step1Prompt).not.toContain('SEATED ARM & HAND GRAVITY GROUNDING');
    expect(step1Extra).toContain(`ACTIVE POSE LOCK (sitting_chin_on_hand — ${chinMeta.label})`);
    expect(step1Extra).not.toContain('SEATED ARM & HAND GRAVITY GROUNDING LOCK');
  });

  it('sanitizes camera-gaze and turntable framing boilerplate from pose prompt descriptions', () => {
    const tuckMeta = resolvePosePromptMetadata('upper_tucking_hair_behind_ear');
    expect(tuckMeta?.description).toBeTruthy();
    expect(tuckMeta!.description!.toLowerCase()).toContain('right hand is raised');
    expect(tuckMeta!.description!).not.toMatch(/\bcamera\b|\blens\b|head turned back/i);

    expect(
      sanitizePosePromptDescription('The figure stands facing the camera with feet hip-width apart.'),
    ).toBe('The figure stands with feet hip-width apart.');

    expect(
      sanitizePosePromptDescription(
        'Framed from the waist up, the figure holds a phone with the head turned back toward the camera.',
      ),
    ).toBe('The figure holds a phone.');
  });

  it('rejects dog-eared + behind false positives while preserving true tucking-hair and hands-behind-head cues', () => {
    expect(
      selectPoseForActor({
        characterId: 'WALTER_ZIMMER',
        posture: 'standing',
        shotType: 'MCU',
        shotVisualDetails:
          "Medium close-up of Walter Zimmer: Reverse close framing past Hassan's foreground shoulder onto Walter standing dominant behind the bar, the brass cash register drawer popped open against a dog-eared yellowed pension stub taped to the register.",
        isSubject: true,
      }),
    ).toBeUndefined();

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'MCU',
        shotVisualDetails: 'Alice tucks her hair behind her ear.',
        isSubject: true,
      }),
    ).toBe('upper_tucking_hair_behind_ear');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'sitting',
        shotType: 'MS',
        shotVisualDetails: 'Alice leans back with hands behind her head.',
        isSubject: true,
      }),
    ).toBe('sitting_seated_hands_behind_head');

    expect(
      selectPoseForActor({
        characterId: 'ALICE',
        posture: 'standing',
        shotType: 'MS',
        shotVisualDetails: 'Alice stands with hands behind her head.',
        isSubject: true,
      }),
    ).toBe('standing_hands_behind_head');
  });
});
