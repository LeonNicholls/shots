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
  delivery_qa_passed: z.boolean().nullable().optional(),
  shots: z.array(DirectorShotStatusSchema),
});

export type DirectorStatusReport = z.infer<typeof DirectorStatusReportSchema>;

export const ShotSignalQaSummarySchema = z.object({
  shot_id: z.string(),
  scene_id: z.string(),
  media_path: z.string(),
  passed: z.boolean(),
  hard_pre_gate_failed: z.boolean(),
  frame_count: z.number(),
  duration_sec: z.number(),
  av_drift_sec: z.number().nullable(),
  bt709_complete: z.boolean(),
  black_frame_ratio: z.number(),
  frozen_frame_ratio: z.number(),
  pop_event_count: z.number(),
  mean_shimmer: z.number(),
  p99_shimmer: z.number(),
  mean_luma: z.number(),
  tint_rg: z.number(),
  tint_bg: z.number(),
  audio_lufs: z.number().nullable(),
  audio_true_peak_dbtp: z.number().nullable(),
  audio_click_count: z.number().nullable(),
  audio_hf_steps: z.number().nullable(),
  dialogue_snr_min_db: z.number().nullable().optional(),
  defects: z.array(z.string()),
  warnings: z.array(z.string()),
});

export type ShotSignalQaSummary = z.infer<typeof ShotSignalQaSummarySchema>;

export const CutSeamQaSchema = z.object({
  scene_id: z.string(),
  from_shot_id: z.string(),
  to_shot_id: z.string(),
  mae: z.number(),
  blur3_mae: z.number(),
  blur12_mae: z.number(),
  psnr_db: z.number(),
  delta_mean_luma: z.number(),
  delta_tint_rg: z.number(),
  delta_tint_bg: z.number(),
  tint_delta_mag: z.number(),
  passed: z.boolean(),
  warnings: z.array(z.string()),
});

export type CutSeamQa = z.infer<typeof CutSeamQaSchema>;

export const MovieDeliveryQaSchema = z.object({
  kind: z.enum(["final", "edited"]),
  file_path: z.string(),
  passed: z.boolean(),
  frame_count: z.number(),
  duration_sec: z.number(),
  av_drift_sec: z.number().nullable(),
  bt709_complete: z.boolean(),
  cut_frames: z.array(z.number()),
  black_frame_ratio: z.number(),
  frozen_frame_ratio: z.number(),
  pop_event_count: z.number(),
  mean_shimmer: z.number(),
  max_general_flash_rate: z.number(),
  max_red_flash_rate: z.number(),
  audio_lufs: z.number().nullable(),
  audio_true_peak_dbtp: z.number().nullable(),
  audio_clipped_samples: z.number().nullable(),
  audio_click_count: z.number().nullable(),
  audio_sof_chop: z.boolean().nullable(),
  audio_eof_chop: z.boolean().nullable(),
  audio_hf_steps: z.number().nullable(),
  defects: z.array(z.string()),
  warnings: z.array(z.string()),
});

export type MovieDeliveryQa = z.infer<typeof MovieDeliveryQaSchema>;

export const DirectorQaReportSchema = z.object({
  movie_id: z.string(),
  director_dir: z.string(),
  target: z.enum(["all", "shots", "final", "edited"]),
  strict: z.boolean(),
  passed: z.boolean(),
  summary: z.object({
    shots_checked: z.number(),
    shots_failed: z.number(),
    cut_seams_checked: z.number(),
    cut_seams_flagged: z.number(),
    deliveries_checked: z.number(),
    deliveries_failed: z.number(),
  }),
  shots: z.array(ShotSignalQaSummarySchema),
  cut_seams: z.array(CutSeamQaSchema),
  deliveries: z.array(MovieDeliveryQaSchema),
  defects: z.array(z.string()),
  warnings: z.array(z.string()),
});

export type DirectorQaReport = z.infer<typeof DirectorQaReportSchema>;
