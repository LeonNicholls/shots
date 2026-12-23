import { z } from 'zod';
import { GeminiLLMProvider } from '../../pipeline/providers/gemini-llm-provider';
import { StandingSetCatalog } from './StandingSetCatalog';
import { Template } from './TemplateCatalog';

export const ZoneAssignmentSchema = z.object({
  success: z.boolean(),
  assignments: z.record(z.string()).describe('Maps actor slot IDs to action zone names, e.g. {"ACTOR_A": "table_seat_N_zone"}'),
  confidence: z.number(),
  rationale: z.string(),
});

export type ZoneAssignment = z.infer<typeof ZoneAssignmentSchema>;

/**
 * Matches a blocking pattern's actor slots to a standing set's action
 * zones using LLM-based semantic matching.
 *
 * This replaces the old `alignment_zone` single-zone approach with a
 * per-slot zone assignment, enabling archetypes to place each actor
 * independently at the correct position within the set.
 */
export class BlockingPatternMatcher {
  constructor(
    private provider: GeminiLLMProvider,
    private catalog: StandingSetCatalog
  ) {}

  async matchPattern(
    template: Template,
    setId: string,
    sceneContext: string,
    dramaticContext?: { power_status?: string; spatial_tension?: string }
  ): Promise<ZoneAssignment | null> {
    const pattern = template.blocking_pattern;
    if (!pattern) {
      return null;
    }

    const setEntry = this.catalog.getSet(setId);
    if (!setEntry) {
      return null;
    }

    const zonesText = setEntry.action_zones
      .map((z: { name: string; archetype_tags?: string[] }) =>
        `  - ${z.name}: tags=[${(z.archetype_tags ?? []).join(', ')}]`
      )
      .join('\n');

    const requirementsText = pattern.zone_requirements
      .map(r =>
        `  - ${r.slot_id}: posture=${r.posture}, tags=[${r.zone_tags.join(', ')}], faces=${r.face_target}`
      )
      .join('\n');

    const systemInstruction = `
You are a cinematic blocking expert. Your job is to assign actor slots
from a Blocking Pattern to Action Zones in a Standing Set.

Rules:
1. Each actor slot must be assigned to exactly ONE action zone.
2. No two actor slots may share the same zone.
3. Prefer zones whose archetype_tags overlap with the slot's zone_tags.
4. For "face_to_face" arrangements, the assigned zones should have
   actors facing each other (opposing facing directions).
5. For "side_by_side" arrangements, the assigned zones should have
   actors facing a similar direction and be physically adjacent.
6. If no valid assignment exists, set "success" to false.

Return a JSON object with these fields:
{
  "success": true/false,
  "assignments": {"ACTOR_A": "zone_name", "ACTOR_B": "zone_name", ...},
  "confidence": 0.0-1.0,
  "rationale": "Brief explanation"
}
`;

    const prompt = `
Standing Set: ${setId}
Summary: ${setEntry.summary ?? ''}

Action Zones:
${zonesText}

Blocking Pattern: ${pattern.pattern_id}
Arrangement: ${pattern.arrangement}
Num Actors: ${pattern.num_actors}

Actor Requirements:
${requirementsText}

Scene Context: ${sceneContext}
${dramaticContext ? `Dramatic Context: Power Status=${dramaticContext.power_status || 'neutral'}, Spatial Tension=${dramaticContext.spatial_tension || 'static'}` : ''}

Assign each actor slot to the best matching action zone.
`;

    const result = await this.provider.generateObject(
      prompt,
      ZoneAssignmentSchema,
      systemInstruction
    );

    if (!result.success || result.confidence < 0.5) {
      console.warn(
        `  ⚠️ [blocking-pattern] Match failed: ${result.rationale}`
      );
      return null;
    }

    // Validate all required slots are assigned
    const requiredSlots = pattern.zone_requirements.map(r => r.slot_id);
    const assignedSlots = Object.keys(result.assignments);
    const missing = requiredSlots.filter(s => !assignedSlots.includes(s));
    if (missing.length > 0) {
      console.warn(
        `  ⚠️ [blocking-pattern] Missing zone assignments for: ${missing.join(', ')}`
      );
      return null;
    }

    // Validate assigned zones exist in the set
    const validZones = new Set(setEntry.action_zones.map((z: { name: string }) => z.name));
    for (const [slot, zone] of Object.entries(result.assignments)) {
      if (!validZones.has(zone)) {
        console.warn(
          `  ⚠️ [blocking-pattern] Slot ${slot} assigned to unknown zone: ${zone}`
        );
        return null;
      }
    }

    return result;
  }
}
