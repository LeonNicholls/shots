import { z } from 'zod';

// ---------------------------------------------------------------------------
// Audio track reference within an edit decision
// ---------------------------------------------------------------------------

export const EDLAudioTrackSchema = z.object({
  type: z.enum(['dialogue', 'ambient', 'foley', 'score', 'music']),
  path: z.string().optional().describe('Path to the audio file'),
  volume: z.number().default(1.0).describe('Volume multiplier (1.0 = unity)'),
  offset_s: z.number().default(0).describe('Offset from record_in in seconds'),
});

// ---------------------------------------------------------------------------
// Track V2 cutaway decision overlaid onto a Track V1 spine decision
// ---------------------------------------------------------------------------

export const CutawayDecisionSchema = z.object({
  shot_id: z.string().describe('Shot ID of the B-roll cutaway from the director sequence'),
  scene_id: z.string().describe('Scene ID this cutaway belongs to'),
  kind: z.enum(['reaction', 'insert', 'accent']).default('insert')
    .describe('Editorial classification of the cutaway'),
  placement: z.enum(['cutaway', 'l_cut', 'j_cut']).default('cutaway')
    .describe('How the cutaway is placed over the spine clip'),
  source_path: z.string().optional().describe('Path to the cutaway source media file'),
  source_in_s: z.number().describe('Source in-point in seconds within the cutaway media'),
  source_out_s: z.number().describe('Source out-point in seconds within the cutaway media'),
  media_duration_s: z.number().optional().describe('Total available duration of the cutaway media file in seconds'),
  offset_s: z.number().describe('Offset in seconds from the parent V1 spine clip record_in_s'),
  record_in_s: z.number().describe('Global timeline in-point in seconds'),
  record_out_s: z.number().describe('Global timeline out-point in seconds'),
});

// ---------------------------------------------------------------------------
// Single edit decision (one shot on the timeline)
// ---------------------------------------------------------------------------

export const EditDecisionSchema = z.object({
  shot_id: z.string().describe('Shot ID from the director sequence'),
  scene_id: z.string().describe('Scene ID this shot belongs to'),
  source_path: z.string().optional().describe('Path to the source media file'),
  source_in_s: z.number().describe('Source in-point in seconds'),
  source_out_s: z.number().describe('Source out-point in seconds'),
  record_in_s: z.number().describe('Timeline in-point in seconds'),
  record_out_s: z.number().describe('Timeline out-point in seconds'),
  media_duration_s: z.number().optional().describe('Total available media file duration in seconds including handles'),
  transition_in: z.enum(['cut', 'dissolve', 'fade_from_black', 'fade_from_white']).default('cut')
    .describe('Transition into this decision'),
  transition_out: z.enum(['cut', 'dissolve', 'fade_to_black', 'fade_to_white']).default('cut')
    .describe('Transition out of this decision'),
  transition_duration_s: z.number().default(0)
    .describe('Duration of the transition in seconds'),
  audio_tracks: z.array(EDLAudioTrackSchema).default([])
    .describe('Audio track assignments for this decision'),
  cutaways: z.array(CutawayDecisionSchema).default([])
    .describe('Track V2 B-roll cutaways (inserts/reactions) overlaid on this spine clip'),
});

// ---------------------------------------------------------------------------
// Complete edit decision list for a movie
// ---------------------------------------------------------------------------

export const EditDecisionListSchema = z.object({
  movie_id: z.string().describe('Movie production UUID'),
  created_at: z.string().describe('ISO timestamp of EDL creation'),
  frame_rate: z.number().default(24).describe('Frame rate for timecode conversion'),
  decisions: z.array(EditDecisionSchema).describe('Ordered list of edit decisions'),
  total_duration_s: z.number().describe('Total timeline duration in seconds'),
});

export type EDLAudioTrack = z.infer<typeof EDLAudioTrackSchema>;
export type CutawayDecision = z.infer<typeof CutawayDecisionSchema>;
export type EditDecision = z.infer<typeof EditDecisionSchema>;
export type EditDecisionList = z.infer<typeof EditDecisionListSchema>;

