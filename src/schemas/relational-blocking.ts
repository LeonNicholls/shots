import { z } from 'zod';

/**
 * Anchor reference grammar: <entity_id>.<snap_name> or room.<reserved>
 */
const AnchorSchema = z.string().regex(/^([a-zA-Z0-9_\s]+)\.([a-zA-Z0-9_]+)$/, {
  message: "Anchor must be in the format '<entity_id>.<snap_name>' or 'room.<reserved>'"
});

const PostureEnum = z.enum(['standing', 'seated', 'seated_at_table', 'leaning', 'lying', 'crouching']);
const ShotTypeEnum = z.enum(['ECU', 'CU', 'MCU', 'MS', 'MWS', 'WS', 'EWS', 'OTS', 'POV', 'INSERT']);
const FramingEnum = z.enum(['eyes', 'face', 'head_and_shoulders', 'chest_up', 'waist_up', 'full_body']);
const AngleEnum = z.enum(['frontal', '3q_frontal_left', '3q_frontal_right', 'profile_left', 'profile_right', '3q_back_left', '3q_back_right', 'back']);
const HeightEnum = z.enum(['low', 'eye_level', 'high', 'overhead', 'dutch_left', 'dutch_right']);

const BeatActorSchema = z.object({
  id: z.string(),
  zone: z.string().optional(),
  posture: PostureEnum,
  pose_id: z.string().optional(),
  face: z.string().optional(),
  position_xyz: z.array(z.number()).length(3).optional(),
});

const BeatSchema = z.object({
  beat_id: z.string(),
  description: z.string(),
  actors: z.array(BeatActorSchema),
  /** Dramatic function of this beat (e.g., "opening_condition", "pressure", "resistance", "turn", "aftermath") */
  dramatic_function: z.string().optional().describe('Dramatic function of this beat (e.g., "opening_condition", "pressure", "resistance", "turn", "aftermath")'),
  /** Audience POV statement (e.g., "Audience is standing with SARAH, noticing LEO\'s discomfort") */
  audience_pov: z.string().optional().describe('Audience POV statement describing whose experience the audience shares'),
});

export const RelationalBlockingSchema = z.object({
  scene_id: z.string(),
  beats: z.array(BeatSchema).describe("List of distinct beats (spatial configurations) if characters move around in the scene. If the scene is static and characters do not move, return an empty array []."),
  room: z.object({
    size_m: z.array(z.number()).length(3),
    wall_anchors: z.object({
      north: z.array(z.string()),
      south: z.array(z.string()),
      east: z.array(z.string()),
      west: z.array(z.string())
    }),
    loc_tag: z.string()
  }),
  furniture: z.array(z.object({
    id: z.string(),
    asset: z.string(),
    anchor: AnchorSchema,
    offset_local: z.array(z.number()).length(3).optional(),
    yaw_deg: z.number().optional(),
    yaw_relative_deg: z.number().optional(),
    face: z.string().optional()
  })).superRefine((furniture, ctx) => {
    const adj = new Map<string, string>();
    furniture.forEach(f => {
      const anchorId = f.anchor.split('.')[0];
      if (anchorId !== 'room') {
        adj.set(f.id, anchorId);
      }
    });

    for (const startId of adj.keys()) {
      let current: string | undefined = startId;
      const visited = new Set<string>();
      while (current) {
        if (visited.has(current)) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: `Circular dependency detected in furniture anchors starting at '${startId}'`,
            path: [furniture.findIndex(f => f.id === current)]
          });
          break;
        }
        visited.add(current);
        current = adj.get(current);
      }
    }
  }),
  actors: z.array(z.object({
    id: z.string(),
    posture: PostureEnum,
    anchor: AnchorSchema.optional().describe("Use for standing/leaning/crouching. DO NOT use for seated postures."),
    seated_on: z.string().optional().describe("REQUIRED for 'seated' and 'seated_at_table'. The ID of the chair."),
    table: z.string().optional().describe("REQUIRED for 'seated_at_table'. The ID of the table."),
    lying_on: z.string().optional().describe("REQUIRED for 'lying' posture."),
    offset_local: z.array(z.number()).length(3).optional(),
    face: z.string().optional(),
    gaze: z.string().optional(),
    acting_note: z.string().optional()
  })).superRefine((actors, ctx) => {
    actors.forEach((actor, index) => {
      if (actor.posture === 'seated_at_table') {
        if (!actor.seated_on || !actor.table) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "posture 'seated_at_table' requires both 'seated_on' and 'table' fields",
            path: [index]
          });
        }
      }
      if (actor.posture === 'seated' && !actor.seated_on) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "posture 'seated' requires 'seated_on' field",
            path: [index]
          });
      }
      if (actor.posture === 'lying' && !actor.lying_on) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "posture 'lying' requires 'lying_on' field (e.g. 'ground', 'bed', 'gurney')",
            path: [index]
          });
      }
    });
  }).transform((actors) =>
    actors.map((actor) => ({
      ...actor,
      // Default lying_on to 'ground' — the most common lying surface.
      // Unlike seated postures (which need specific chair/table IDs for 3D assembly),
      // lying on the ground requires no furniture reference.
      lying_on: actor.posture === 'lying' && !actor.lying_on ? 'ground' : actor.lying_on,
    }))
  ),
  hand_props: z.array(z.object({
    id: z.string(),
    asset: z.string(),
    on: AnchorSchema.optional(),
    held_by: z.string().optional(),
    hand: z.enum(['left', 'right']).optional(),
    offset_local: z.array(z.number()).length(3).optional()
  })),
  wall_decor: z.array(z.object({
    id: z.string(),
    asset: z.string(),
    anchor: AnchorSchema,
    height_m: z.number().optional(),
    yaw_deg: z.number().optional()
  })).optional(),
  lighting: z.array(z.object({
    id: z.string(),
    asset: z.string(),
    anchor: AnchorSchema,
    offset_local: z.array(z.number()).length(3).optional()
  })),
  shots: z.array(z.object({
    shot_id: z.string(),
    beat: z.string().optional(),
    end_beat: z.string().optional(),
    shot_type: ShotTypeEnum,
    subject: z.string(),
    secondary_subject: z.string().nullable().optional(),
    target_anchor: AnchorSchema.optional(),
    framing: FramingEnum,
    angle: AngleEnum,
    height: HeightEnum,
    lens_mm: z.number().optional(),
    distance_m_override: z.number().optional().nullable(),
    dialogue: z.object({
      speaker_id: z.string(),
      text: z.string(),
      emotion: z.string()
    }).optional(),
    actors: z.array(z.object({
      id: z.string(),
      posture: PostureEnum.optional(),
      anchor: AnchorSchema.optional(),
      seated_on: z.string().optional(),
      table: z.string().optional(),
      face: z.string().optional(),
      gaze: z.string().optional(),
      visible: z.boolean().optional()
    })).optional()
  }))
}).superRefine((data, ctx) => {
  const hasBeatShot = data.shots.some(s => s.beat);
  if (hasBeatShot) {
    if (!data.beats || data.beats.length === 0) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "At least one shot references a 'beat', so the global 'beats' array must be defined and contain the beat configurations."
      });
    } else {
      const beatIds = new Set(data.beats.map(b => b.beat_id));
      data.shots.forEach((shot, index) => {
        if (shot.beat) {
          if (!beatIds.has(shot.beat)) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              message: `Shot '${shot.shot_id}' references beat '${shot.beat}' which does not exist in the global 'beats' array.`,
              path: ['shots', index, 'beat']
            });
          }
          if (shot.actors && shot.actors.length > 0) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              message: `Shot '${shot.shot_id}' references beat '${shot.beat}', so it must not define shot-specific 'actors' overrides. Actor positioning must be configured at the beat level in the global 'beats' array.`,
              path: ['shots', index, 'actors']
            });
          }
        }
      });
    }
  }

  if (data.beats && data.beats.length > 0) {
    const beatIds = new Set<string>();
    data.beats.forEach((beat, index) => {
      if (beatIds.has(beat.beat_id)) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: `Duplicate beat_id '${beat.beat_id}' found in beats.`,
          path: ['beats', index, 'beat_id']
        });
      }
      beatIds.add(beat.beat_id);
    });
  }
});

export type RelationalBlocking = z.infer<typeof RelationalBlockingSchema>;

