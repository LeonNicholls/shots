import { z } from 'zod';

export const DecisionRecordSchema = z.object({
  ts: z.string().describe('ISO timestamp of the decision'),
  run_id: z.string().describe('Unique identifier for this specific pipeline run'),
  phase: z.string().describe('Pipeline phase: block, render, style, motion, etc.'),
  decision_type: z.string().describe('Type of decision: archetype_match, camera_selection, fallback, typo_correction, gate, etc.'),
  subject: z.object({
    scene: z.number().optional(),
    shot: z.string().optional(),
  }).describe('The subject of the decision (scene number, shot ID)'),
  chosen: z.string().describe('The chosen candidate / action'),
  alternatives: z.array(z.object({
    id: z.string(),
    score: z.number().optional(),
    rejected_because: z.string().optional()
  })).optional().describe('Other considered alternatives and why they were rejected'),
  confidence: z.number().optional().describe('Confidence score of the decision'),
  rule: z.string().optional().describe('The rule or heuristic that forced/guided this decision'),
  inputs_hash: z.string().optional().describe('Content hash of inputs at decision time')
});

export type DecisionRecord = z.infer<typeof DecisionRecordSchema>;

export const RejectionCategorySchema = z.enum([
  'residual_mannequin',
  'wrong_posture',
  'background_hallucination',
  'framing_mismatch',
  'character_identity_drift',
  'safety_block',
  'timeout',
  'api_error',
  'qa_unavailable',
]);
export type RejectionCategory = z.infer<typeof RejectionCategorySchema>;

export const LedgerEventSchema = z.object({
  ts: z.string(),
  run_id: z.string(),
  event_type: z.enum(['reserve', 'reconcile', 'local']), // reserve: expected cost, reconcile: actual cost, local: zero-cost local tracking
  phase: z.string(),
  scene: z.number().optional(),
  shot: z.string().optional(),
  provider: z.string(), // gemini, openai, fal, comfy, etc.
  model: z.string(), // model name
  purpose: z.string(), // e.g. style_initial, style_refinement_turn_2, bg_anchor, tts
  estimated_cost: z.number().optional(),
  actual_cost: z.number().optional(),
  tokens: z.object({
    input: z.number().optional(),
    output: z.number().optional(),
    cached: z.number().optional(),
    thoughts: z.number().optional(),
  }).optional(),
  duration_ms: z.number().optional(),
  currency: z.string().default('USD'),
  // Per-shot telemetry (all optional for backwards compatibility)
  shot_id: z.string().optional().describe('Shot ID for per-shot cost tracking'),
  attempt_number: z.number().optional().describe('Generation attempt number for this shot'),
  rejection_category: RejectionCategorySchema.optional().describe('Categorized reason for QA rejection'),
  prompt_cache_key: z.string().optional().describe('Prompt optimizer cache key used'),
  guide_version: z.string().optional().describe('Hash or version of the prompting guide'),
});

export type LedgerEvent = z.infer<typeof LedgerEventSchema>;

export const PricingItemSchema = z.object({
  unit_price: z.number().describe('Price per unit (per image, per token, per second, etc.)'),
  unit_type: z.enum(['image', 'video_second', '1k_tokens_input', '1k_tokens_output', '1k_characters', 'free'])
});

export const PricingTableSchema = z.record(z.record(PricingItemSchema));

export type PricingTable = z.infer<typeof PricingTableSchema>;

export const EstimateSchema = z.object({
  movie_id: z.string(),
  ts: z.string(),
  totals: z.object({
    estimated_cost: z.number(),
    local_duration_estimate_ms: z.number()
  }),
  phases: z.record(z.object({
    estimated_cost: z.number(),
    local_duration_estimate_ms: z.number()
  })),
  scenes: z.array(z.object({
    scene_id: z.string(),
    estimated_cost: z.number(),
    shots: z.array(z.object({
      shot_id: z.string(),
      estimated_cost: z.number(),
      reason: z.string()
    }))
  }))
});

export type Estimate = z.infer<typeof EstimateSchema>;

export const GateResultSchema = z.object({
  ts: z.string(),
  phase: z.string(),
  scene_id: z.string().optional(),
  shot_id: z.string().optional(),
  gate_id: z.string().describe('Unique name of the gate (e.g. actor_pixel_count, luminance_sanity)'),
  status: z.enum(['pass', 'warn', 'fail']),
  measured_value: z.any().describe('The observed value'),
  threshold: z.any().describe('The expected or threshold value'),
  message: z.string().describe('Descriptive status/error message')
});

export type GateResult = z.infer<typeof GateResultSchema>;

export const ApprovalSchema = z.object({
  approved: z.boolean(),
  ts: z.string(),
  frames_hash: z.string(),
  shots_to_refine: z.array(z.string()).optional()
});

export type Approval = z.infer<typeof ApprovalSchema>;
