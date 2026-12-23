import { z } from 'zod';

export const ArchetypeSlotSchema = z.object({
  character_id: z.string().optional(),
  wardrobe: z.string().optional(),
  asset: z.string().optional(),
  description_override: z.string().optional(),
  bible_path: z.string().optional(),
});

export const ArchetypeShotBlockingActorSchema = z.object({
  id: z.string(),
  posture: z.string().optional(),
  anchor: z.string().optional(),
  seated_on: z.string().optional(),
  table: z.string().optional(),
  face: z.string().optional(),
  gaze: z.string().optional(),
  visible: z.boolean().optional(),
});

export const ArchetypeShotSchema = z.object({
  shot_id: z.string(),
  camera: z.string(),
  dialogue: z.object({
    speaker_id: z.string(),
    text: z.string(),
    emotion: z.string().optional(),
  }).optional(),
  shot_blocking: z.array(ArchetypeShotBlockingActorSchema).optional(),
});

export const ArchetypeBindingSchema = z.object({
  scene_id: z.string(),
  archetype_id: z.string(),
  archetype_version: z.string(),
  slots: z.record(ArchetypeSlotSchema),
  perturbation_seed: z.number(),
  shots: z.array(ArchetypeShotSchema),
  confidence: z.number().optional(),
  rationale: z.string().optional(),
  standing_set_id: z.string().optional(),
  standing_set_alignment_zone: z.string().optional(),
  zone_assignments: z.record(z.string()).optional(),
});

export type ArchetypeBinding = z.infer<typeof ArchetypeBindingSchema>;
