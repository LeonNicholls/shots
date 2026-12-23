export interface GateThresholds {
  min_actor_pixels: number;
  luminance_min: number;
  luminance_max: number;
  defect_score_max: number;
  duration_tolerance: number;
  loudness_target_lufs: number;
  loudness_tolerance_lufs: number;
  min_subject_frame_area: number;
  min_speaker_frame_area: number;
}

export const DEFAULT_GATE_THRESHOLDS: GateThresholds = {
  min_actor_pixels: 1200,
  luminance_min: 0.05,
  luminance_max: 0.95,
  defect_score_max: 7.0,
  duration_tolerance: 0.10,
  loudness_target_lufs: -16,
  loudness_tolerance_lufs: 6,
  min_subject_frame_area: 0.03,
  min_speaker_frame_area: 0.05,
};

/**
   * Helper to merge sequence-level promises with default thresholds.
   */
export function getThresholds(sequencePromises?: any): GateThresholds {
  const t = { ...DEFAULT_GATE_THRESHOLDS };
  if (!sequencePromises) return t;

  if (sequencePromises.min_actor_pixels !== undefined) {
    t.min_actor_pixels = sequencePromises.min_actor_pixels;
  }
  return t;
}
