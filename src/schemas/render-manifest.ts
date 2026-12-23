import { z } from 'zod';

export const RenderManifestShotSchema = z.object({
  shot_id: z.string().describe('Shot ID matching director_sequence.json'),
  set_id: z.string().nullable().optional().describe('Standing set ID for multi-set sequences'),
  marker_name: z.string().describe('Blender timeline marker name'),
  marker_frame: z.number().describe('Timeline frame number of the marker'),
  mid_frame: z.number().nullable().optional().describe('Timeline frame number of the shot midpoint'),
  end_frame: z.number().nullable().optional().describe('Timeline frame number of the shot end'),
  camera_name: z.string().describe('Name of the bound camera object in Blender'),
  beauty_path: z.string().describe('Path to rendered beauty pass PNG'),
  depth_path: z.string().describe('Path to rendered depth pass PNG'),
  metadata_path: z.string().describe('Path to shot metadata JSON'),
  beauty_mid_path: z.string().nullable().optional().describe('Path to rendered midpoint frame beauty pass PNG'),
  depth_mid_path: z.string().nullable().optional().describe('Path to rendered midpoint frame depth pass PNG'),
  metadata_mid_path: z.string().nullable().optional().describe('Path to midpoint frame shot metadata JSON'),
  beauty_end_path: z.string().nullable().optional().describe('Path to rendered end frame beauty pass PNG'),
  depth_end_path: z.string().nullable().optional().describe('Path to rendered end frame depth pass PNG'),
  metadata_end_path: z.string().nullable().optional().describe('Path to end frame shot metadata JSON'),
  id_pass_path: z.string().nullable().optional().describe('Path to ID pass (flat emission color) PNG for start frame'),
  id_pass_mid_path: z.string().nullable().optional().describe('Path to ID pass PNG for midpoint frame'),
  id_pass_end_path: z.string().nullable().optional().describe('Path to ID pass PNG for end frame'),
  previz_video_path: z.string().nullable().optional().describe('Path to rendered 3D EEVEE previz video MP4 for animated shots'),
  styled_path: z.string().nullable().optional().describe('Path to styled keyframe image'),
  styled_mid_path: z.string().nullable().optional().describe('Path to styled midpoint frame keyframe image'),
  styled_end_path: z.string().nullable().optional().describe('Path to styled end frame keyframe image'),
  video_path: z.string().nullable().optional().describe('Path to generated video clip'),
  voice_audio_path: z.string().nullable().optional().describe('Path to TTS audio file'),
  ambient_audio_path: z.string().nullable().optional().describe('Path to ambient audio file'),
  assembled_path: z.string().nullable().optional().describe('Path to final assembled shot video'),
});

export const RenderManifestSchema = z.object({
  movie_id: z.string(),
  scene_id: z.string(),
  blend_file: z.string(),
  blend_files: z.record(z.string(), z.string()).optional().describe('Map of set_id -> staged .blend file path for multi-set sequences'),
  render_engine: z.string().default('EEVEE'),
  resolution: z.tuple([z.number(), z.number()]).default([1920, 1080]),
  location_ref_path: z.string().nullable().optional().describe('Path to CAM_Master location reference image rendered at Frame 0'),
  location_ref_paths: z.record(z.string(), z.string()).optional().describe('Map of set_id -> location_ref_<set_id>.png for multi-set sequences'),
  location_ref_realistic_path: z.string().nullable().optional().describe('Path to realistic refined CAM_Master location reference image'),
  location_ref_realistic_paths: z.record(z.string(), z.string()).optional().describe('Map of set_id -> location_ref_realistic_<set_id>.png for multi-set sequences'),
  shots: z.array(RenderManifestShotSchema),
});

export type RenderManifestShot = z.infer<typeof RenderManifestShotSchema>;
export type RenderManifest = z.infer<typeof RenderManifestSchema>;
