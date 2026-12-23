import { describe, it, expect } from 'vitest';
import { SceneSpecSchema, ShotManifestSchema } from '../src/pipelines/blender3d/schemas/SceneSpec';

describe('Blender 3D Schemas', () => {
  describe('SceneSpecSchema', () => {
    const validSceneSpec = {
      scene_id: 'SCENE_001',
      room: {
        dimensions: [8.0, 5.0, 3.2],
        walls: {
          north: ['window'],
          east: ['door'],
          south: ['painting'],
          west: ['bookshelf']
        }
      },
      actors: [
        {
          id: 'char_1',
          position: [3.2, 2.5, 0.0],
          orientation: 90,
          rig_type: 'mannequin_male'
        }
      ],
      props: [
        {
          id: 'prop_1',
          position: [2.0, 2.0, 0.8],
          shape: 'cylinder',
          label: 'cake'
        }
      ],
      shots: [
        {
          shot_id: 'S001_SH01',
          camera: {
            position: [1.0, 1.0, 1.6],
            yaw: 45,
            pitch: 0,
            roll: 0,
            fov: 50,
            focal_length: 35,
            aperture: 2.8
          }
        }
      ],
      render_config: {
        resolution: [1920, 1080],
        samples: 32
      }
    };

    it('should validate a correct SceneSpec object', () => {
      const result = SceneSpecSchema.safeParse(validSceneSpec);
      expect(result.success).toBe(true);
    });

    it('should fail on invalid dimensions', () => {
      const invalid = { ...validSceneSpec, room: { ...validSceneSpec.room, dimensions: [8.0, 5.0] } };
      const result = SceneSpecSchema.safeParse(invalid);
      expect(result.success).toBe(false);
    });
  });

  describe('ShotManifestSchema', () => {
    const validShotManifest = {
      shot_id: 'S001_SH03',
      scene_id: 'SCENE_001',
      movie_id: '269d11d3-6e3a-44e2-9b22-835697401234',
      pipeline: {
        blocking_mode: '3d',
        shot_pipeline: 'gemini-veo'
      },
      inputs_hash: 'sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
      seed: 42,
      phases: {
        block: {
          ok: true,
          artifact: 'scene.blend',
          ms: 1234
        },
        render: {
          ok: true,
          artifacts: {
            beauty: 'beauty.png',
            depth: 'depth.png',
            pose: 'pose.png',
            normal: 'normal.png',
            masks: ['mask_char_1.png']
          },
          ms: 18230
        },
        style: {
          ok: true,
          artifact: '../shots/S001_SH03/base.png',
          model: 'gemini-3-flash-image-preview',
          prompt_sha: 'sha256:abc...',
          ms: 7401
        },
        motion: {
          ok: true,
          artifact: '../shots/S001_SH03/shot.mp4',
          model: 'veo-3.1',
          prompt_sha: 'sha256:def...',
          ms: 41210
        }
      },
      started_at: '2026-04-26T18:22:01Z',
      completed_at: '2026-04-26T18:23:09Z'
    };

    it('should validate a correct ShotManifest object', () => {
      const result = ShotManifestSchema.safeParse(validShotManifest);
      expect(result.success).toBe(true);
    });

    it('should fail on missing shot_id', () => {
      const invalid = { ...validShotManifest };
      delete (invalid as any).shot_id;
      const result = ShotManifestSchema.safeParse(invalid);
      expect(result.success).toBe(false);
    });
  });
});
