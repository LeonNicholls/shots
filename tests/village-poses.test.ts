import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import {
  applyVillagePosePatch,
  getAvailablePosesPayload,
  resolveVillageSequenceFile,
} from '../src/village/server';

const tmpDirs: string[] = [];

afterEach(async () => {
  while (tmpDirs.length > 0) {
    const dir = tmpDirs.pop()!;
    await fs.rm(dir, { recursive: true, force: true });
  }
});

describe('Video Village pose API helpers', () => {
  it('returns non-rejected catalog entries from getAvailablePosesPayload', () => {
    const payload = getAvailablePosesPayload({
      schema_version: 1,
      total_poses: 2,
      poses: [
        {
          pose_id: 'standing_arms_crossed',
          title: 'Arms crossed',
          category: 'STANDING',
          layer: 'full_body',
          base_posture: 'standing',
          qa_status: 'verified',
        },
        {
          pose_id: 'bad_pose',
          title: 'Bad',
          category: 'STANDING',
          layer: 'full_body',
          base_posture: 'standing',
          qa_status: 'rejected',
        },
      ],
    });
    expect(payload.total).toBe(1);
    expect(payload.poses.map((p) => p.pose_id)).toEqual(['standing_arms_crossed']);
  });

  it('resolves movie_sequence.json and falls back to director/director_sequence.json', async () => {
    const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), 'village-seq-'));
    tmpDirs.push(tmpRoot);

    expect(resolveVillageSequenceFile(tmpRoot)).toBeNull();

    const dirSeqDir = path.join(tmpRoot, 'director');
    await fs.mkdir(dirSeqDir, { recursive: true });
    await fs.writeFile(path.join(dirSeqDir, 'director_sequence.json'), '{}');
    expect(resolveVillageSequenceFile(tmpRoot)).toEqual({
      seqPath: path.join(dirSeqDir, 'director_sequence.json'),
      format: 'director',
    });

    await fs.writeFile(path.join(tmpRoot, 'movie_sequence.json'), '{}');
    expect(resolveVillageSequenceFile(tmpRoot)).toEqual({
      seqPath: path.join(tmpRoot, 'movie_sequence.json'),
      format: 'movie',
    });
  });

  it('patches, clears, and rejects invalid poses on movie_sequence.json + binding.json', async () => {
    const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), 'village-movie-pose-'));
    tmpDirs.push(tmpRoot);
    const movieDir = path.join(tmpRoot, 'm_legacy');
    const bindingDir = path.join(movieDir, 'blocking_3d', 'scene_01');
    await fs.mkdir(bindingDir, { recursive: true });

    await fs.writeFile(
      path.join(movieDir, 'movie_sequence.json'),
      JSON.stringify({
        movie_id: 'm_legacy',
        scenes: [
          {
            scene_id: 'scene_01',
            shots: [{ shot_id: 'shot_001', visual_details: 'Alice stands.' }],
          },
        ],
      }),
    );
    await fs.writeFile(
      path.join(bindingDir, 'binding.json'),
      JSON.stringify({
        shots: [{ shot_id: 'shot_001', camera: 'CAM_master' }],
      }),
    );

    const setRes = await applyVillagePosePatch({
      outputDir: tmpRoot,
      movieId: 'm_legacy',
      sceneId: 'scene_01',
      shotId: 'shot_001',
      characterPoses: { ALICE: 'standing_arms_crossed' },
    });
    expect(setRes.character_poses).toEqual({ ALICE: 'standing_arms_crossed' });

    const savedSeq = JSON.parse(await fs.readFile(path.join(movieDir, 'movie_sequence.json'), 'utf-8'));
    expect(savedSeq.scenes[0].shots[0].character_poses).toEqual({ ALICE: 'standing_arms_crossed' });
    const savedBinding = JSON.parse(await fs.readFile(path.join(bindingDir, 'binding.json'), 'utf-8'));
    expect(savedBinding.shots[0].character_poses).toEqual({ ALICE: 'standing_arms_crossed' });

    await expect(
      applyVillagePosePatch({
        outputDir: tmpRoot,
        movieId: 'm_legacy',
        sceneId: 'scene_01',
        shotId: 'shot_001',
        characterPoses: { ALICE: 'definitely_not_a_pose_xyz' },
      }),
    ).rejects.toThrow(/Unknown or rejected pose_id/);

    const clearRes = await applyVillagePosePatch({
      outputDir: tmpRoot,
      movieId: 'm_legacy',
      sceneId: 'scene_01',
      shotId: 'shot_001',
      characterPoses: { ALICE: null },
    });
    expect(clearRes.character_poses).toBeNull();
    const afterClear = JSON.parse(await fs.readFile(path.join(movieDir, 'movie_sequence.json'), 'utf-8'));
    expect(afterClear.scenes[0].shots[0].character_poses).toBeUndefined();
    const bindingAfterClear = JSON.parse(await fs.readFile(path.join(bindingDir, 'binding.json'), 'utf-8'));
    expect(bindingAfterClear.shots[0].character_poses).toBeUndefined();
  });

  it('delegates director/director_sequence.json pose patches to patchDirectorShot', async () => {
    const tmpRoot = await fs.mkdtemp(path.join(os.tmpdir(), 'village-dir-pose-'));
    tmpDirs.push(tmpRoot);
    const directorDir = path.join(tmpRoot, 'm_dir', 'director');
    await fs.mkdir(directorDir, { recursive: true });
    await fs.writeFile(
      path.join(directorDir, 'director_sequence.json'),
      JSON.stringify({
        movie_id: 'm_dir',
        metadata: { title: 'Test', global_style: 'naturalistic' },
        characters: [{ id: 'ALICE', dna_prompt: 'woman', voice_ref_wav: 'a.wav' }],
        locations: [{ id: 'loc1', location_prompt: 'room' }],
        scenes: [
          {
            scene_id: 's1',
            location_id: 'loc1',
            shots: [{ shot_id: 'shot_001', shot_type: 'MS', visual_details: 'Alice stands.' }],
          },
        ],
      }),
    );

    const res = await applyVillagePosePatch({
      outputDir: tmpRoot,
      movieId: 'm_dir',
      shotId: 'shot_001',
      characterPoses: { ALICE: 'standing_arms_crossed' },
    });
    expect(res.character_poses).toEqual({ ALICE: 'standing_arms_crossed' });
  });
});
