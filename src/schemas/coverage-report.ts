import { z } from 'zod';

export const CoverageGapCategorySchema = z.enum([
  'complete_scene_version',
  'character_coverage',
  'overlapping_action',
  'cut_points',
  'repair_material',
]);
export type CoverageGapCategory = z.infer<typeof CoverageGapCategorySchema>;

export const CoverageGapSeveritySchema = z.enum(['critical', 'warning', 'suggestion']);
export type CoverageGapSeverity = z.infer<typeof CoverageGapSeveritySchema>;

export const CoverageGapSchema = z.object({
  category: CoverageGapCategorySchema,
  description: z.string(),
  severity: CoverageGapSeveritySchema,
  injected_shot_id: z.string().optional(),
});
export type CoverageGap = z.infer<typeof CoverageGapSchema>;

export const BeatCoverageEntrySchema = z.object({
  beat_id: z.string(),
  speaker_id: z.string().nullable(),
  listener_ids: z.array(z.string()),
  action: z.string(),
  reaction: z.string(),
  preferred_shot_id: z.string(),
  backup_shot_id: z.string().nullable(),
  cutaway_shot_id: z.string().nullable(),
  gaps: z.array(CoverageGapSchema),
});
export type BeatCoverageEntry = z.infer<typeof BeatCoverageEntrySchema>;

export const DirectorCoverageTestSchema = z.object({
  can_play_continuously: z.boolean().describe('1. Can the scene play completely from beginning to end?'),
  every_important_line_covered: z.boolean().describe('2. Do we have a usable shot of every important line?'),
  listener_reactions_present: z.boolean().describe('3. Do we have the listener reaction to every important revelation?'),
  actions_multi_angle: z.boolean().describe('4. Is every major action covered from at least two useful angles?'),
  can_shorten: z.boolean().describe('5. Can the editor shorten the scene?'),
  can_adjust_pauses: z.boolean().describe('6. Can the editor add or remove pauses?'),
  can_change_perspective: z.boolean().describe('7. Can the editor change whose perspective controls the scene?'),
  continuity_concealable: z.boolean().describe('8. Can continuity mistakes be concealed?'),
  transitions_covered: z.boolean().describe('9. Are entrances, exits, and transitions covered?'),
  audio_clean: z.boolean().describe('10. Is the sound clean enough to reconstruct the scene?'),
});
export type DirectorCoverageTest = z.infer<typeof DirectorCoverageTestSchema>;

export const SceneCoverageReportSchema = z.object({
  scene_id: z.string(),
  total_beats: z.number(),
  covered_beats: z.number(),
  score: z.number(),
  shots_before: z.number(),
  shots_after: z.number(),
  injected_count: z.number(),
  beat_coverage: z.array(BeatCoverageEntrySchema),
  scene_level_gaps: z.array(CoverageGapSchema),
  director_test: DirectorCoverageTestSchema,
});
export type SceneCoverageReport = z.infer<typeof SceneCoverageReportSchema>;
