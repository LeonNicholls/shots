import { z } from 'zod';
import { GeminiLLMProvider } from '../../pipeline/providers/gemini-llm-provider';
import {
  GeminiDecisionProvider,
  DecisionInputContent,
  buildTextBlock,
  isDecisionGateEnabled,
} from '../../pipeline/providers/gemini-decision-provider';
import { StandingSetCatalog } from './StandingSetCatalog';

export const StandingSetMatchSchema = z.object({
  set_id: z.string(),
  confidence: z.number(),
  rationale: z.string(),
  alignment_zone: z.string().describe('Action zone in the standing set to align the archetype focal point with'),
});

export type StandingSetMatch = z.infer<typeof StandingSetMatchSchema>;

/**
 * Matches a scene's location description to the best standing set
 * from the catalog, using Gemini Decision 1 choice routing with LLM fallback.
 */
export class StandingSetMatcher {
  private decisionProvider: GeminiDecisionProvider | null = null;

  constructor(
    private provider: GeminiLLMProvider,
    private catalog: StandingSetCatalog,
    decisionProvider?: GeminiDecisionProvider,
  ) {
    if (isDecisionGateEnabled()) {
      const apiKey = (provider as any)?.apiKey;
      const candidate =
        decisionProvider ||
        (apiKey ? new GeminiDecisionProvider({ apiKey }) : null);
      if (candidate && candidate.isAvailable()) {
        this.decisionProvider = candidate;
      }
    }
  }

  async matchScene(locationPrompt: string, sceneSetup: string, archetypeId?: string): Promise<StandingSetMatch | null> {
    if (!this.catalog.isLoaded()) {
      return null;
    }

    const allSets = this.catalog.getAllSets();
    if (this.decisionProvider?.isAvailable() && allSets.length >= 2 && allSets.length <= 255) {
      try {
        const setCriteria: Record<string, string> = {};
        for (const s of allSets) {
          const dims = Array.isArray(s.dimensions_m) ? `${s.dimensions_m.join('x')}m` : '';
          const walls = Object.entries(s.wall_features || {})
            .map(([dir, desc]) => `${dir}:${desc}`)
            .join('; ');
          const archetypes = (s.compatible_archetypes || []).join(',');
          const tier = s.readiness_tier || 'legacy_procedural';
          const env = s.environment_type || 'interior';
          setCriteria[s.set_id] = `${s.summary || s.description || s.set_id}; tier=${tier}; env=${env}; dims=${dims}; walls=${walls}; archetypes=${archetypes}`;
        }

        const sharedInput: DecisionInputContent[] = [
          buildTextBlock(`Location Description: ${locationPrompt}`),
          buildTextBlock(`Scene Setup: ${sceneSetup}`),
        ];
        if (archetypeId) {
          sharedInput.push(
            buildTextBlock(`Matched 3D Blocking Archetype: ${archetypeId} (prefer sets physically compatible with this archetype)`),
          );
        }

        const setRes = await this.decisionProvider.evaluate(
          sharedInput,
          {
            has_matching_set: {
              type: 'noul',
              instructions: 'Does any standing set in the catalog physically match this screenplay location (e.g., do not force an outdoor rooftop into an indoor garage)?',
              criteria: {
                true_description: 'At least one catalog standing set is an authentic physical match for the scene location.',
                false_description: 'No catalog standing set fits this scene location.',
              },
            },
            best_set_id: {
              type: 'choice',
              instructions: 'Select the single best matching standing set ID from the catalog for this scene location. When multiple sets match the location equally well, prefer tier=modern over tier=early_overlord, and prefer both over tier=legacy_procedural.',
              criteria: setCriteria,
            },
          },
          { purpose: 'standing_set_match', timeoutMs: 30000 },
        );

        const hasMatch = GeminiDecisionProvider.getNoul(setRes.answers, 'has_matching_set');
        const chosenSet = GeminiDecisionProvider.getChoice(setRes.answers, 'best_set_id');
        if (!hasMatch || hasMatch.noul < 0.6 || !chosenSet?.choice || chosenSet.confidence < 0.6) {
          return null;
        }

        const setEntry = this.catalog.getSet(chosenSet.choice);
        if (!setEntry) {
          console.warn(`  ⚠️ [standing-set] Decision returned unknown set_id: ${chosenSet.choice}`);
          return null;
        }

        // Resolve alignment_zone
        const isPreposed = (setEntry as any).set_type === 'preposed';
        const zoneEntries: Array<{ name: string; desc: string }> = isPreposed
          ? Object.entries((setEntry as any).preposed_actors || {}).flatMap(([slot, data]: any) =>
              Object.keys(data?.positions || {}).map((posName) => ({
                name: posName,
                desc: `Preposed ${slot} position "${posName}"`,
              })),
            )
          : (setEntry.action_zones || []).map((z) => ({
              name: z.name,
              desc: z.archetype_tags?.length ? `archetype_tags: ${z.archetype_tags.join(', ')}` : z.name,
            }));

        const uniqueZones = Array.from(
          new Map(zoneEntries.map((z) => [z.name, z])).values(),
        );

        let alignmentZone = '';
        if (uniqueZones.length === 1) {
          alignmentZone = uniqueZones[0].name;
        } else if (uniqueZones.length >= 2 && uniqueZones.length <= 255) {
          const zoneCriteria: Record<string, string> = {};
          for (const z of uniqueZones) {
            zoneCriteria[z.name] = z.desc;
          }
          const zoneInput: DecisionInputContent[] = [
            ...sharedInput,
            buildTextBlock(`Selected Standing Set: ${setEntry.set_id} (${setEntry.summary || setEntry.description || ''})`),
          ];
          const zoneRes = await this.decisionProvider.evaluate(
            zoneInput,
            {
              alignment_zone: {
                type: 'choice',
                instructions: archetypeId
                  ? `Select the action zone in "${setEntry.set_id}" physically compatible with archetype "${archetypeId}" as the scene focal point.`
                  : `Select the primary action zone in "${setEntry.set_id}" for this scene's main interaction.`,
                criteria: zoneCriteria,
              },
            },
            { purpose: 'standing_set_zone_match', timeoutMs: 30000 },
          );
          const chosenZone = GeminiDecisionProvider.getChoice(zoneRes.answers, 'alignment_zone');
          alignmentZone = chosenZone?.choice && zoneCriteria[chosenZone.choice]
            ? chosenZone.choice
            : uniqueZones[0].name;
        } else if (uniqueZones.length > 255) {
          // Exceeds 255-option cap: fall through to generative LLM
          alignmentZone = '__FALLBACK__';
        }

        if (alignmentZone !== '__FALLBACK__') {
          const topCandidates = Object.entries(chosenSet.probabilities || {})
            .sort((a, b) => b[1] - a[1])
            .slice(0, 2)
            .map(([id, p]) => `${id}=${p.toFixed(2)}`)
            .join(', ');
          const rationale = `Decision router selected "${setEntry.set_id}" (P(match)=${hasMatch.noul.toFixed(2)}, confidence=${chosenSet.confidence.toFixed(2)}; top: ${topCandidates || setEntry.set_id}).`;
          return {
            set_id: setEntry.set_id,
            confidence: chosenSet.confidence,
            rationale,
            alignment_zone: alignmentZone,
          };
        }
      } catch (err) {
        console.warn(`  ⚠️ [standing-set] Decision matching failed (falling back to LLM): ${(err as Error).message}`);
      }
    }

    const catalogSummary = this.catalog.getSummary();

    const systemInstruction = `
You are a location scout for a film production. Your job is to match a screenplay scene's
location description to the best physical standing set from a catalog of pre-built sets.

Available Standing Sets:
${catalogSummary}

For the given scene:
1. Select the best matching standing set ID, or "none" if no set is appropriate. When multiple sets match equally well, prefer [modern] over [early_overlord], and prefer both over [legacy_procedural].
2. Provide a confidence score (0.0 to 1.0). Be honest — a restaurant scene should match
   a restaurant set with high confidence, but a "rooftop" scene should not be forced into
   a "parking_garage" with low confidence.
3. Identify which action zone in the set should be the focal point for the scene's primary
   interaction (e.g., "booth_seat_N" for a character seated in a restaurant booth).
4. Explain your reasoning briefly.

Return a JSON object with: set_id, confidence, rationale, alignment_zone.
If no set is appropriate, set set_id to "none" and confidence to 0.0.
${archetypeId ? `
CRITICAL: The scene has been matched to the 3D blocking archetype: "${archetypeId}".
You MUST select an alignment_zone in the standing set that is physically compatible with this archetype.
For example:
- For "across_a_counter_2p", you MUST choose a counter-related zone (like "clerk_at_counter_zone" or "customer_at_counter_zone"). Do NOT align it to a fridge, doorway, or other non-counter zone.
- For "restaurant_2p_table", choose a table/booth zone.
- For "living_room_couch_2p_adjacent", choose a couch/sofa zone.
Prioritize matching the physical nature of the archetype to ensure characters and props are placed correctly.` : ''}
`;

    const prompt = `
Location Description: ${locationPrompt}

Scene Setup: ${sceneSetup}

Select the best matching standing set.
`;

    const result = await this.provider.generateObject(
      prompt,
      StandingSetMatchSchema,
      systemInstruction
    );

    if (result.set_id === 'none' || result.confidence < 0.6) {
      return null;
    }

    // Validate the set_id exists in the catalog
    const setEntry = this.catalog.getSet(result.set_id);
    if (!setEntry) {
      console.warn(`  ⚠️ [standing-set] LLM returned unknown set_id: ${result.set_id}`);
      return null;
    }

    return result;
  }
}
