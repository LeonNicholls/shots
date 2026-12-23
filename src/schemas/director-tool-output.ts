import { z } from "zod";

export const DirectorShotFailureSchema = z.object({
  shot_id: z.string(),
  phase: z.string(),
  error: z.string(),
});

export type DirectorShotFailure = z.infer<typeof DirectorShotFailureSchema>;

export const DirectorCommandResultSchema = z.object({
  ok: z.boolean(),
  command: z.string(),
  movie_id: z.string(),
  data: z.record(z.string(), z.unknown()).optional(),
  warnings: z.array(z.string()).optional(),
  failed_shots: z.array(DirectorShotFailureSchema).optional(),
  error: z.string().optional(),
});

export type DirectorCommandResult = z.infer<typeof DirectorCommandResultSchema>;

export const DirectorShotStatusSchema = z.object({
  shot_id: z.string(),
  scene_number: z.number().optional(),
  set_id: z.string().nullable().optional(),
  shot_type: z.string(),
  camera_name: z.string().nullable().optional(),
  camera_movement: z.string().nullable().optional(),
  director_priority: z.string().nullable().optional(),
  has_dialogue: z.boolean(),
  setup_qa_status: z.enum(["pass", "fail", "unknown"]),
  setup_qa_notes: z.array(z.string()),
  render_fresh: z.boolean(),
  style_fresh: z.boolean(),
  style_qa_passed: z.boolean().nullable().optional(),
  style_qa_defects: z.array(z.string()),
  video_fresh: z.boolean(),
  audio_ready: z.boolean(),
  assembled_fresh: z.boolean(),
  stale_reasons: z.array(z.string()),
  paths: z.record(z.string(), z.string().nullable()),
});

export type DirectorShotStatus = z.infer<typeof DirectorShotStatusSchema>;

export const DirectorStatusReportSchema = z.object({
  movie_id: z.string(),
  director_dir: z.string(),
  phases: z.object({
    shotlist: z.boolean(),
    setup: z.boolean(),
    render: z.boolean(),
    assets: z.boolean(),
    location_ref: z.boolean(),
    style: z.boolean(),
    motion: z.boolean(),
    edit: z.boolean(),
  }),
  sync_errors: z.array(z.string()),
  vault: z.object({
    characters: z.record(
      z.string(),
      z.object({
        dna_sheet: z.boolean(),
        side_profile: z.boolean().optional(),
        path: z.string().nullable(),
      }),
    ),
    props: z.record(
      z.string(),
      z.object({
        reference: z.boolean(),
        path: z.string().nullable(),
      }),
    ),
    style_pack_count: z.number().optional(),
    cinematography_lock_present: z.boolean().optional(),
  }),
  location_refs: z.object({
    raw: z.record(z.string(), z.string()),
    realistic: z.record(z.string(), z.string()),
    missing_realistic_sets: z.array(z.string()),
  }),
  summary: z.object({
    total_shots: z.number(),
    rendered: z.number(),
    styled: z.number(),
    video_ready: z.number(),
    assembled: z.number(),
    failed_setup_qa: z.number(),
    failed_style_qa: z.number(),
    stale_shots: z.number(),
  }),
  failed_shots: z.array(z.string()),
  stale_shots: z.array(z.string()),
  shots: z.array(DirectorShotStatusSchema),
});

export type DirectorStatusReport = z.infer<typeof DirectorStatusReportSchema>;
