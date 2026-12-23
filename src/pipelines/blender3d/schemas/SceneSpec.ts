import { z } from 'zod';

export const SceneSpecSchema = z.object({
  scene_id: z.string(),
  scene_bible: z.any().optional(),
  relational_blocking: z.any().optional(),
  room: z.object({
    dimensions: z.array(z.number()).length(3),
    walls: z.record(z.string(), z.array(z.string()))
  }).optional(),
  actors: z.array(z.object({
    id: z.string(),
    position: z.array(z.number()).length(3),
    orientation: z.number(),
    rig_type: z.string(),
    posture: z.string().optional()
  })).optional(),
  props: z.array(z.object({
    id: z.string(),
    position: z.array(z.number()).length(3),
    shape: z.string(),
    label: z.string()
  })).optional(),
  shots: z.array(z.object({
    shot_id: z.string(),
    camera: z.object({
      position: z.array(z.number()).length(3),
      yaw: z.number(),
      pitch: z.number(),
      roll: z.number(),
      fov: z.number(),
      focal_length: z.number(),
      aperture: z.number()
    }),
    blender_camera: z.string().optional()
  })).optional(),
  render_config: z.object({
    resolution: z.array(z.number()).length(2),
    samples: z.number()
  }).optional()
});

export const ShotManifestSchema = z.object({
  shot_id: z.string(),
  scene_id: z.string(),
  movie_id: z.string(),
  pipeline: z.object({
    blocking_mode: z.enum(['2d', '3d']),
    shot_pipeline: z.enum(['comfy', 'gemini-veo'])
  }),
  inputs_hash: z.string(),
  seed: z.number(),
  phases: z.object({
    block: z.object({
      ok: z.boolean(),
      artifact: z.string().optional(),
      ms: z.number()
    }).optional(),
    render: z.object({
      ok: z.boolean(),
      artifacts: z.record(z.string(), z.union([z.string(), z.array(z.string())])).optional(),
      ms: z.number()
    }).optional(),
    style: z.object({
      ok: z.boolean(),
      artifact: z.string().optional(),
      model: z.string().optional(),
      prompt_sha: z.string().optional(),
      ms: z.number()
    }).optional(),
    motion: z.object({
      ok: z.boolean(),
      artifact: z.string().optional(),
      model: z.string().optional(),
      prompt_sha: z.string().optional(),
      ms: z.number()
    }).optional()
  }),
  started_at: z.string().datetime(),
  completed_at: z.string().datetime()
});

export type SceneSpec = z.infer<typeof SceneSpecSchema>;
export type ShotManifest = z.infer<typeof ShotManifestSchema>;
