import { z } from 'zod';
import { GeminiLLMProvider } from '../../pipeline/providers/gemini-llm-provider';
import { TemplateCatalog, Template } from './TemplateCatalog';
import { ArchetypeBindingSchema, ArchetypeBinding } from './schemas/ArchetypeBinding';
import { StandingSetMasterCamera } from './StandingSetCatalog';

export class ArchetypeMatcher {
  constructor(
    private provider: GeminiLLMProvider,
    private catalog: TemplateCatalog
  ) {}

  async matchScene(sceneContext: any, shots: any[], scriptProps?: any[], additionalCameras?: StandingSetMasterCamera[]): Promise<ArchetypeBinding> {
    const catalogSummary = this.catalog.getSummary();

    // Build the additional master cameras prompt section if available
    const masterCamsSection = additionalCameras && additionalCameras.length > 0
      ? `\n\nADDITIONAL STANDING-SET MASTER CAMERAS:\nThe following cameras are hand-placed wide/establishing cameras specific to this scene's standing set. Use them for establishing shots (WS, EWS, MWS) or scene-master angles instead of archetype cameras. They capture the full environment from pre-designed vantage points.\n${additionalCameras.map(mc => `- ${mc.name} (${mc.lens_mm}mm ${mc.type}, use_for: ${mc.use_for.join(', ')})`).join('\n')}\n`
      : '';

    const systemInstruction = `
You are a cinematic casting director and spatial blocking expert.
Your job is to match a screenplay scene to a "Scene Archetype" from a catalog.

Available Archetypes:
${catalogSummary}
${masterCamsSection}
For the given scene:
1. Select the best Archetype ID.
2. Bind scene characters to template slots (ACTOR_A, ACTOR_B, etc.).
3. Bind scene hero props to the template's hero prop slots. You MUST use the EXACT slot IDs listed under "Hero Props" for the chosen archetype (e.g., HERO_PROP_1, HERO_PROP_2). Match each script prop from the "Script Props" list to one slot. Assign the prop's "asset" field to a snake_case asset name derived from the prop ID (e.g., PLAIN_ENVELOPE -> letter_envelope, RED_VELVET_CAKE -> red_velvet_cake). Unmatched slots should be omitted.
4. For each shot in the scene, select the best template camera (e.g., CAM_mcu_a, CAM_cu_b) by matching the shot type and dramatic intent against the template's camera use cases.
   - For ESTABLISHING, WIDE (WS/EWS/MWS), or SCENE MASTER shots: If standing-set master cameras are listed above, PREFER them over archetype template cameras. They are hand-placed with optimal angles and focal lengths for the specific location.
   CRITICAL — SPEAKER VISIBILITY RULES:
   - When a shot contains dialogue, the camera MUST feature the SPEAKING character as its primary subject. The audience needs to see who is talking.
   - Prefer MCU/CU cameras of the speaker (e.g., if ACTOR_A speaks, use CAM_mcu_a_dirty or CAM_mcu_a_clean, NOT CAM_mcu_b).
   - OTS camera naming: "CAM_ots_X_over_Y" means X is the PRIMARY SUBJECT (face visible, in focus) and Y's shoulder/back is in the foreground. So if ACTOR_A is speaking, use CAM_ots_a_over_b (A's face visible over B's shoulder), NOT CAM_ots_b_over_a (which would show the listener B's face).
   - Courtroom OTS camera naming: "CAM_ots_X_to_Y" (e.g., CAM_ots_witness_to_lawyer) means Y is the primary subject (facing camera, in focus) and X's shoulder/back is in the foreground. If Y is the speaker, use CAM_ots_X_to_Y (looking at Y). If X is the speaker, use CAM_ots_Y_to_X (looking at X).
   - Reserve cameras focused on the NON-speaking character for reaction shots (shots without dialogue where the intent is to show the listener's response).
   - DO NOT select a 2-shot (CAM_2shot) or master camera for dialogue lines when the speaking character is not in primary focus or is located across the room; select an MCU, CU, or OTS camera targeting the speaking character.
   - For INSERT shots that focus on a specific prop, use the matching per-prop camera: CAM_insert_hero_1 for HERO_PROP_1, CAM_insert_hero_2 for HERO_PROP_2, etc. Match the prop mentioned in the shot's visual_details to its bound hero prop slot.
   - STRICT PROP-VISIBILITY RULE: If the shot's visual_details or description mentions any prop (e.g., "plate", "cake", "envelope", "glass", etc.), you MUST select a camera where that prop is visible in the frame (such as dirty MCU/CU shots, OTS shots, or Medium/Wide shots). You MUST NOT select a clean Close-up (CU) or Extreme Close-up (ECU) camera (like CAM_cu_a_clean, CAM_cu_b_clean) because they completely cut out the table surface and the props in front of the character. Under this condition, you MUST prioritize prop visibility over matching the requested "shot_type" (e.g., you MUST override/ignore a requested CU/ECU shot type and select an OTS or dirty MCU camera if necessary to make the prop visible).
5. Provide a confidence score (0.0 to 1.0) and a rationale.

Return a JSON object matching the ArchetypeBinding schema.
`;

    const propsSection = scriptProps && scriptProps.length > 0
      ? `\nScript Props (bind these to hero prop slots):\n${JSON.stringify(scriptProps.map(p => ({ id: p.id, prompt: p.prompt })), null, 2)}\n`
      : '';

    const prompt = `
Scene Context:
${JSON.stringify(sceneContext, null, 2)}

Shots:
${JSON.stringify(shots, null, 2)}
${propsSection}
Select archetype and perform bindings.
`;

    const result = await this.provider.generateObject(
      prompt,
      ArchetypeBindingSchema,
      systemInstruction
    );

    return result;
  }
}
