import { LLMProvider } from '../types/providers';
import { MovieSequence, MovieShot } from '../schemas/movie-document';
import { RelationalBlocking } from '../schemas/relational-blocking';
import { ProjectMetadata } from '../types/metadata';
import { z } from 'zod';
import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import path from 'node:path';
import { v4 as uuidv4 } from 'uuid';
import { StandingSetCatalog } from '../pipelines/blender3d/StandingSetCatalog';
import { compileFullSource, compileFull, MetaBeat, MetaDialogue } from '../../scripts/generator/compile';
import { parse as parseNss } from '../../scripts/generator/parser';

export class NssContentParser {
  private standingSetCatalog: StandingSetCatalog;
  private cameraAngleFramework: string = '';
  private cinematographyGuides: Map<string, { rules: string[]; role_camera_mapping?: Record<string, string>; shot_sequence_patterns?: string[] }> = new Map();
  private assetManifest: any = null;
  private expectedDialogues: Map<string, { speaker: string; text: string }[]> = new Map();

  constructor(private provider: LLMProvider) {
    this.standingSetCatalog = new StandingSetCatalog(path.resolve('blender/standing_sets_catalog.json'));
    this.loadCameraAngleFramework();
    this.loadCinematographyGuides();
  }

  getExpectedDialogues(): Map<string, { speaker: string; text: string }[]> {
    return this.expectedDialogues;
  }

  async refineSequence(sequence: MovieSequence, metadata?: ProjectMetadata, feedback?: string): Promise<MovieSequence> {
    console.log(`  ℹ️ [NSS] refineSequence called. NSS does not require LLM refinement passes. Returning sequence.`);
    return sequence;
  }

  private loadCameraAngleFramework(): void {
    try {
      const frameworkPath = path.join(process.cwd(), 'references', 'camera_angle_framework.md');
      if (fsSync.existsSync(frameworkPath)) {
        this.cameraAngleFramework = fsSync.readFileSync(frameworkPath, 'utf-8');
      }
    } catch (e) {
      console.warn('⚠️ Could not load camera angle framework:', e);
    }
  }

  private loadCinematographyGuides(): void {
    try {
      const templatesDir = path.join(process.cwd(), 'templates');
      if (!fsSync.existsSync(templatesDir)) return;

      for (const dirName of fsSync.readdirSync(templatesDir)) {
        const templatePath = path.join(templatesDir, dirName, 'template.json');
        if (!fsSync.existsSync(templatePath)) continue;

        try {
          const content = JSON.parse(fsSync.readFileSync(templatePath, 'utf-8'));
          if (content.cinematography_guide && content.archetype_id) {
            this.cinematographyGuides.set(content.archetype_id, content.cinematography_guide);
          }
        } catch (e) {
          // Skip malformed template files
        }
      }
    } catch (e) {
      console.warn('⚠️ Could not load cinematography guides:', e);
    }
  }

  private getStandingSetGuide(metadata?: ProjectMetadata): string {
    if (!metadata?.locations || this.cinematographyGuides.size === 0) return '';

    const sections: string[] = [];

    for (const [archetypeId, guide] of this.cinematographyGuides) {
      const matchesLocation = metadata.locations.some(loc => {
        const locLower = loc.id.toLowerCase().replace(/[^a-z0-9]/g, '');
        const archLower = archetypeId.toLowerCase().replace(/[^a-z0-9]/g, '');
        const archKeywords = archLower.replace(/[0-9]/g, '').split(/main|2p|3p|solo/).filter(Boolean);
        return archKeywords.some(kw => kw.length > 3 && locLower.includes(kw));
      });

      if (!matchesLocation) continue;

      let section = `### STANDING SET CINEMATOGRAPHY GUIDE (${archetypeId}):\n`;
      section += guide.rules.map((r, i) => `${i + 1}. ${r}`).join('\n');

      if (guide.role_camera_mapping) {
        section += '\n\nCamera-to-Role Mapping:';
        for (const [role, cams] of Object.entries(guide.role_camera_mapping)) {
          section += `\n- ${role}: ${cams}`;
        }
      }

      if (guide.shot_sequence_patterns && guide.shot_sequence_patterns.length > 0) {
        section += '\n\nRecommended Shot Sequences:';
        for (const pattern of guide.shot_sequence_patterns) {
          section += `\n- ${pattern}`;
        }
      }

      sections.push(section);
    }

    return sections.length > 0 ? '\n\n' + sections.join('\n\n') : '';
  }

  private extractWardrobeFromDna(dna?: string): string | undefined {
    if (!dna) return undefined;
    const match = dna.match(/\b(?:wearing|wears|dressed in|clad in)\s+([^.;\n]+)/i);
    if (match && match[1].trim().length > 0) {
      return match[1].trim();
    }
    return undefined;
  }

  private async getAssetContext(): Promise<string> {
    if (this.assetManifest) return this.assetManifest;

    try {
      const manifestPath = path.join(process.cwd(), 'blender', 'props_library.manifest.json');
      const data = JSON.parse(await fs.readFile(manifestPath, 'utf-8'));

      let standingSetIds: string[] = [];
      try {
        const catalogPath = path.join(process.cwd(), 'blender', 'standing_sets_catalog.json');
        const catalogData = JSON.parse(await fs.readFile(catalogPath, 'utf-8'));
        if (catalogData.sets) {
          standingSetIds = Object.keys(catalogData.sets);
        }
      } catch (catalogErr) {
        console.warn('⚠️ Could not load standing sets catalog for filtering:', catalogErr);
      }

      const assetContext: any = {};
      for (const [id, asset] of Object.entries(data.assets) as any) {
        if (standingSetIds.includes(id)) {
          continue;
        }
        const snapNames = Object.keys(asset.snap_points || {});
        if (snapNames.length > 0) {
          assetContext[id] = snapNames;
        }
      }
      this.assetManifest = JSON.stringify(assetContext, null, 2);
      return this.assetManifest;
    } catch (e) {
      console.warn('⚠️ Could not load asset manifest for context:', e);
      return '';
    }
  }

  async parse(markdown: string, metadata?: ProjectMetadata): Promise<MovieSequence> {
    console.log('🎬 [NSS] Phase 1: Screenplay Parsing & Deterministic Compilation...');
    
    // Load standing set catalog and get valid set IDs
    await this.standingSetCatalog.load();
    const validSetIds = this.standingSetCatalog.getAllSets().map(s => s.set_id);

    // Parse raw document first (need it for cast/sets fields lookup)
    const parsedDoc = parseNss(markdown);

    // Compile screenplay AST and validate it against live set registry
    const fullMeta = compileFull(parsedDoc, { registry: validSetIds });
    console.log('  ✅ NoosphereScreenplay compiled successfully (Zero errors).');

    // Populate expected dialogues for validation compatibility
    this.expectedDialogues.clear();
    for (const scene of fullMeta.scenes) {
      const sceneId = scene.scene_id;
      const dialogues: { speaker: string; text: string }[] = [];
      for (const beat of scene.beats) {
        for (const d of beat.dialogue) {
          dialogues.push({
            speaker: d.speaker_id,
            text: d.text
          });
        }
      }
      this.expectedDialogues.set(sceneId, dialogues);
      const unpaddedId = `scene_${parseInt(sceneId.replace('scene_', ''), 10)}`;
      this.expectedDialogues.set(unpaddedId, dialogues);
    }

    // Extract title page info
    const title = parsedDoc.titlePage['Title'] || 'Untitled Movie';
    const globalStyle = parsedDoc.titlePage['Global Style'] || metadata?.global_style || 'Cinematic';

    // Construct baseline MovieSequence
    const sequence: MovieSequence = {
      movie_id: uuidv4(),
      metadata: {
        title,
        global_style: globalStyle
      },
      characters: fullMeta.characters.map(c => ({
        id: c.id,
        dna_prompt: c.dna_prompt,
        ...(c.presence ? { presence: c.presence as any } : {}),
        sex: c.sex,
        age: c.age,
        voice_ref_wav: c.voice_ref_wav || `voices/${c.id}.wav`,
        voice_profile: c.voice_profile,
        acting_profile: c.acting_profile,
        engine: c.engine,
        tics: c.tics,
        mask_crack: c.mask_crack,
        gait: c.gait,
        business_default: c.business_default,
        softening_target: c.softening_target,
        reference_images: []
      })),
      locations: fullMeta.locations,
      props: fullMeta.props.map(p => ({
        id: p.id,
        prompt: p.prompt
      })),
      scenes: []
    };

    const assetContext = await this.getAssetContext();

    // Process each scene
    for (const scene of fullMeta.scenes) {
      console.log(`  🎬 Processing scene: ${scene.scene_id} (${scene.location_id})...`);
      
      const catalogSetId = (parsedDoc.sets[scene.set_id]?.fields?.set_id as string) || scene.set_id;
      const setEntry = this.standingSetCatalog.getSet(catalogSetId);
      if (!setEntry) {
        throw new Error(`Standing set '${catalogSetId}' (resolved from '${scene.set_id}') not found in catalog.`);
      }

      // Build scene bible deterministically
      const room_size_m = setEntry.dimensions_m;
      const wall_anchors: Record<string, string[]> = {};
      for (const [dir, desc] of Object.entries(setEntry.wall_features)) {
        wall_anchors[dir] = [desc];
      }

      // Collect all active characters in the scene
      const sceneChars = new Set<string>();
      for (const beat of scene.beats) {
        for (const c of beat.characters) {
          sceneChars.add(c);
        }
      }

      const scene_bible: any = {
        set_id: catalogSetId,
        loc_tag: scene.location_id,
        axes: { x: 'east', y: 'north', z: 'up' },
        room_size_m,
        axis_of_action: {
          actor_a: '',
          actor_b: '',
          side_for_coverage: ''
        },
        wall_anchors,
        cast: Array.from(sceneChars).map(charId => {
          const castEntry = parsedDoc.cast[charId];
          const dna = castEntry?.fields?.dna || '';
          const extractedWardrobe = this.extractWardrobeFromDna(dna);
          const wardrobe = castEntry?.fields?.wardrobe_default || castEntry?.fields?.wardrobe || extractedWardrobe || 'standard attire';
          const posture = castEntry?.fields?.posture || 'standing';
          return {
            id: charId,
            position_m: [0, 0, 0],
            facing: 'north',
            posture: String(posture),
            wardrobe: String(wardrobe)
          };
        }),
        lighting: setEntry.lighting_setup ? {
          key_direction: setEntry.lighting_setup.key_direction || 'overhead',
          key_kelvin: setEntry.lighting_setup.key_kelvin || 5600,
          fill_kelvin: setEntry.lighting_setup.fill_kelvin || 5000,
          contrast_ratio: setEntry.lighting_setup.contrast_ratio || '4:1',
          palette: setEntry.lighting_setup.palette || 'cinematic',
          film_emulation: setEntry.lighting_setup.film_emulation || 'Fujifilm Superia 400'
        } : undefined
      };

      // Construct system instruction and user prompt for the constrained LLM shot breakdown
      const systemInstruction = `You are a professional cinematic director and script supervisor.
Your task is to transform a structured screenplay scene (composed of a series of beats, prose, dialogue, and active entities) into a relational staging and shot list.

CORE RESPONSIBILITIES:
1. **Shot Breakdown:** You MUST cover every single beat and every line of dialogue in the scene. Each line of dialogue must be assigned to exactly one shot within its corresponding beat.
2. **Relational Staging:** Assign actor postures, place furniture, and place hand props using a relational schema.
   - Use '<entity_id>.<snap_name>' for anchors (e.g. 'table_1.seat_S1').
   - SEATING: A 'seated' or 'seated_at_table' actor MUST reference a chair (seated_on: "chair_id"). Do NOT use the 'anchor' field for seated postures.
   - TABLE SCENES: If two characters sit at a table, they MUST sit across from each other (e.g., 'table_1.seat_N1' and 'table_1.seat_S1').
   - CHAIR ANCHORING: Chairs MUST be anchored to a specific seat snap of a table (e.g. "table_1.seat_S1"). NEVER anchor a chair to "table_1.center" or "table_1.surface".
   - UNIQUE ANCHORS: Every entity (furniture, actor, prop) MUST have a unique anchor. Two entities CANNOT share the same snap point.
   - HAND PROPS: Props MUST default to resting on a surface (e.g., 'table_1.surface') unless the script EXPLICITLY states a character holds them.
3. **No Hallucination:** You MUST ONLY use the characters, props, and zones declared in the screenplay beats. Do NOT invent new characters or props!
4. **Cinematic Staging:** Ensure the first shot of the scene is an establishing wide shot (WS or EWS) to establish the location geography. Ensure a rich variety of angles and framings for subsequent shots.
5. **Speaker Visibility & Proximity:** When a shot contains on-screen spoken dialogue, the camera's 'subject' MUST be the SPEAKING character, framed at close conversational distance (MCU or CU, >= 50mm lens, <= 2.0m from camera). NEVER use EWS, WS, or MWS for on-screen spoken dialogue, and only use 2S or OTS for spoken dialogue when both characters are in tight personal proximity (<= 1.2m apart, >= 50mm lens); otherwise use an isolated MCU/CU on the speaker.
6. **Eyelines & Gaze:** Explicitly state where characters are looking in the "visual_details" prose, keeping it consistent with the dialogue and spatial layout.
7. **Body Movement & Posture:** When describing movements like "leaning forward" or "leaning back" in 'visual_details', explicitly state the character's base posture.
8. **Action/Non-Dialogue Shots:** For action/non-dialogue shots showing a character interacting with a station, furniture, or object (like getting coffee at a beverage machine, opening a door, paying at a counter, etc.), the shot MUST make it clear where the character is standing in the location and what the character is doing. You MUST NOT use tight close-ups (CU/ECU) of the face for these shots. Instead, prefer Medium Shots (MS), Medium Wide Shots (MWS), or Wide Shots (WS) (with profile, back, or behind angles if they are interacting with furniture/stations) and write 'visual_details' describing the character's body, hands, and their interaction with the environment/station/furniture. Additionally, in the beat's relational blocking, ensure their 'face' target is set to the station, furniture, or zone they are interacting with (e.g., 'coffee_station_zone' or 'table_coffee') rather than the other character, so that the character is correctly oriented to face the station during the action.
9. **CAMERA MOVEMENT DECOMPOSITION:** When an action line or shot describes a camera movement that starts on one subject/region and ends on a different subject/region (e.g., "Pan from decanter to coat rack", "Dolly across the room from X to Y", "Crane up from street to rooftop"), you MUST decompose it into two or more shots:
   (a) A **start composition shot** framing the origin subject/region (static or with micro-movement).
   (b) An **end composition shot** framing the destination subject/region (static or with micro-movement).
   Both shots share the same beat. The original movement description should inform the 'visual_details' of both — the start shot describes what we see first, the end shot describes what we arrive at. This gives the editor clean cut-in and cut-out points.
10. **CHARACTER MOVEMENT TRANSITION SHOTS:** When characters change positions between beats (e.g., standing at the counter → walking to the door, sitting down → getting up and crossing the room), you MUST add an intermediate **transition shot** showing the character in motion between the two positions. This shot should use a wider angle (MS, MWS, or WS) to show the character moving through the space. Set 'beat' to the origin beat_id and 'end_beat' to the destination beat_id so the renderer produces both a start and end reference frame.
11. **GEOGRAPHY ESTABLISHMENT:** Before any shot that reveals a new region of the location not previously shown (e.g., the first time the camera looks at the far side of the room, or a character walks to a previously unseen area), you MUST include an establishing or orienting shot (WS or MWS) that places the upcoming action in spatial context. The audience needs to understand WHERE things are happening before seeing them in close-up.
12. **GENERAL PRINCIPLE:** Prefer more shots with simpler, clearer motion over fewer shots with complex compound motion. Each shot should ideally have ONE clear visual intention. Think of shots as building blocks the editor will assemble — it is always better to have more coverage than too little.
13. **END_BEAT FIELD:** For ANY shot where characters physically move between zones, or the camera tracks across significantly different regions, you MUST set the 'end_beat' field to the beat_id that represents the final character configuration. This tells the 3D renderer to produce both a start frame and end frame, giving the AI video model two reference images to interpolate between. Use 'end_beat' whenever the scene's spatial arrangement at the END of a shot differs from the START.
`;

      const isPreposed = (setEntry as any).set_type === 'preposed';
      let zonesContext = '';
      if (isPreposed) {
        zonesContext = `### STANDING SET PRE-POSED ACTORS & POSITIONS:\nThis is a pre-posed mannequin set. Do NOT use standard furniture assets or random action zones. You MUST place characters only in their defined pre-posed positions:\n`;
        const preposed = (setEntry as any).preposed_actors || {};
        for (const [slot, data] of Object.entries(preposed) as any) {
          const positions = Object.keys(data.positions || {}).map(p => `{${p}}`).join(', ');
          zonesContext += `- ${slot} (${data.role_hint || ''}): ${positions}\n`;
        }
      } else {
        zonesContext = `### STANDING SET ASSETS & ZONES:\nAvailable Furniture Assets in Catalog:\n${assetContext}\n\nValid Standing Set Action Zones for this Set:\n${(setEntry.action_zones || []).map(z => `- {${z.name}} (${z.description || ''})`).join('\n')}\n`;
      }

      const userPrompt = `### SCENE SETTING:
Location: "${scene.location_id}" (Set ID: "${catalogSetId}")
Set Description: "${setEntry.description || ''}"

${zonesContext}
### CHARACTERS IN SCENE:
${Array.from(sceneChars).map(c => `- @${c}: DNA: "${parsedDoc.cast[c]?.fields?.dna || ''}"`).join('\n')}

### PROPS IN SCENE:
${fullMeta.props.map(p => `- $${p.id}: "${p.prompt}"`).join('\n')}

### CINEMATOGRAPHY GUIDELINES:
${this.cameraAngleFramework}
${this.getStandingSetGuide(metadata)}

### SCREENPLAY BEATS TO PROCESS (IN ORDER):
${JSON.stringify(scene.beats.map(b => ({
  beat_id: b.beat_id,
  action_prose: b.action_blocks.join(' '),
  dialogue: b.dialogue.map(d => ({
    speaker_id: d.speaker_id,
    text: d.text
  })),
  active_characters: b.characters,
  active_props: b.props,
  active_zones: b.zones,
  axis_of_action: b.axis_of_action
})), null, 2)}

Please generate the situational_setup, furniture placement, actor postures, hand props, and shot breakdown. Every shot must map to a valid beat_id and assign dialogue correctly.
`;

      const ResponseSchema = z.object({
        situational_setup: z.string(),
        furniture: z.array(z.object({
          id: z.string(),
          asset: z.string(),
          anchor: z.string(),
          offset_local: z.array(z.number()).length(3).optional(),
          yaw_deg: z.number().optional(),
          face: z.string().optional()
        })),
        actors: z.array(z.object({
          id: z.string(),
          posture: z.enum(['standing', 'seated', 'seated_at_table', 'leaning', 'lying', 'crouching']),
          anchor: z.string().optional(),
          seated_on: z.string().optional(),
          table: z.string().optional(),
          lying_on: z.string().optional(),
          offset_local: z.array(z.number()).length(3).optional(),
          face: z.string().optional(),
          gaze: z.string().optional(),
          acting_note: z.string().optional()
        })),
        hand_props: z.array(z.object({
          id: z.string(),
          asset: z.string(),
          on: z.string().optional(),
          held_by: z.string().optional(),
          hand: z.enum(['left', 'right']).optional(),
          offset_local: z.array(z.number()).length(3).optional()
        })),
        shots: z.array(z.object({
          shot_id: z.string(),
          beat: z.string(),
          end_beat: z.string().optional().describe('The beat_id this shot ends on, for shots where characters move between zones or the camera moves to a different region'),
          shot_type: z.enum(['ECU', 'CU', 'MCU', 'MS', 'MWS', 'WS', 'EWS', 'OTS', 'POV', 'INSERT']),
          subject: z.string(),
          secondary_subject: z.string().nullable().optional(),
          target_anchor: z.string().optional(),
          framing: z.enum(['eyes', 'face', 'head_and_shoulders', 'chest_up', 'waist_up', 'full_body']),
          angle: z.enum(['frontal', '3q_frontal_left', '3q_frontal_right', 'profile_left', 'profile_right', '3q_back_left', '3q_back_right', 'back']),
          height: z.enum(['low', 'eye_level', 'high', 'overhead']),
          lens_mm: z.number().optional(),
          camera_movement: z.string().optional(),
          visual_details: z.string(),
          dialogue: z.object({
            speaker_id: z.string(),
            text: z.string(),
            emotion: z.string()
          }).optional(),
          target_duration_seconds: z.number()
        }))
      });

      console.log('  🧠 Invoking LLM for constrained shot breakdown & staging...');
      const generated = await this.provider.generateObject(
        userPrompt,
        ResponseSchema,
        systemInstruction,
        { httpOptions: { timeout: 300000 } }
      );
      console.log(`  ✅ Staging and ${generated.shots.length} shots generated by LLM.`);

      // Propagate first beat's axis of action to scene bible if present
      const firstBeatAxis = scene.beats[0]?.axis_of_action;
      if (firstBeatAxis) {
        scene_bible.axis_of_action = firstBeatAxis;
      } else {
        // Fallback or fill with first two actors
        const actorsList = Array.from(sceneChars);
        if (actorsList.length >= 2) {
          scene_bible.axis_of_action = {
            actor_a: actorsList[0],
            actor_b: actorsList[1],
            side_for_coverage: 'east'
          };
        }
      }

      // Map generated shots to MovieShot format
      const shots: MovieShot[] = generated.shots.map(shot => {
        return {
          shot_id: shot.shot_id,
          beat: shot.beat,
          end_beat: shot.end_beat,
          subject: shot.subject,
          camera: {
            shot_type: shot.shot_type,
            focal_length_mm: shot.lens_mm || 50,
            aperture: 'f/2.8',
            camera_movement: shot.camera_movement || 'Static',
            angle: shot.angle,
            yaw_angle_degrees: 0
          },
          blocking_anchor: shot.target_anchor || 'room.center',
          visual_details: shot.visual_details,
          dialogue: shot.dialogue ? {
            speaker_id: shot.dialogue.speaker_id,
            text: shot.dialogue.text,
            emotion: shot.dialogue.emotion || 'neutral'
          } : undefined,
          target_duration_seconds: shot.target_duration_seconds || 3.0,
          sound_effects: []
        };
      });

      // Track actor states across beats to carry over positions
      const lastActorState = new Map<string, { posture: string; zone: string; face?: string; pose_id?: string }>();

      const declaredZonesMap = new Map<string, any>();
      if ((fullMeta as any).zones) {
        for (const z of (fullMeta as any).zones) {
          declaredZonesMap.set(z.id, z);
        }
      }

      const relational_blocking_beats = scene.beats.map(b => {
        const prose = b.action_blocks.join(' ');
        // Split prose into sentences using a lookbehind to keep the punctuation
        const sentences = prose.split(/(?<=[.!?])\s+/);

        const beatActors = b.characters.map(cId => {
          let assignedZone: string | undefined = undefined;
          let assignedPosture: string | undefined = undefined;
          let assignedPoseId: string | undefined = undefined;

          // Check if explicit beat.blocking annotation exists for this character
          const explicitBlocking = (b as any).blocking?.find((blk: any) => blk.character === cId);
          if (explicitBlocking) {
            assignedZone = explicitBlocking.end_zone || explicitBlocking.start_zone;
            assignedPosture = explicitBlocking.posture;
            assignedPoseId = explicitBlocking.pose || undefined;
          } else {
            // Search sentences for associations with character
            for (const sentence of sentences) {
              const hasChar = sentence.toLowerCase().includes(`@${cId.toLowerCase()}`);
              if (hasChar) {
                // Extract all zones {zone_name} from this sentence
                const zoneRegex = /\{([^}]+)\}/g;
                let match;
                const foundZones: string[] = [];
                while ((match = zoneRegex.exec(sentence)) !== null) {
                  foundZones.push(match[1]);
                }

                if (foundZones.length > 0) {
                  assignedZone = foundZones[0];

                  // Check if zone has declared posture in == ZONES ==
                  const declaredZone = declaredZonesMap.get(assignedZone);
                  if (declaredZone && declaredZone.posture) {
                    assignedPosture = declaredZone.posture;
                  } else {
                    // Detect posture from sentence keywords
                    const sentenceLower = sentence.toLowerCase();
                    if (/\b(lies|lying|lay|sleep|recovering)\b/.test(sentenceLower)) {
                      assignedPosture = 'lying';
                    } else if (/\b(sit|sitting|seated|chair)\b/.test(sentenceLower)) {
                      assignedPosture = 'seated';
                    } else if (/\b(stands|standing|walks|enters|approaches)\b/.test(sentenceLower)) {
                      assignedPosture = 'standing';
                    } else if (/\b(leaning|leans)\b/.test(sentenceLower)) {
                      assignedPosture = 'leaning';
                    } else if (/\b(crouch|crouching|kneel)\b/.test(sentenceLower)) {
                      assignedPosture = 'crouching';
                    }
                  }
                  break; // Found the sentence defining this character's action/staging
                }
              }
            }
          }

          // If not explicitly found in this beat's sentences, carry over from last beat
          if (!assignedZone && lastActorState.has(cId)) {
            const lastState = lastActorState.get(cId)!;
            assignedZone = lastState.zone;
            assignedPosture = lastState.posture;
            assignedPoseId = lastState.pose_id;
          }

          // If still not found, fallback to the LLM-generated global actor staging
          if (!assignedZone) {
            const matchedActor = generated.actors.find(a => a.id === cId);
            assignedZone = matchedActor ? (matchedActor.anchor || matchedActor.lying_on || matchedActor.seated_on) : undefined;
            assignedPosture = matchedActor ? matchedActor.posture : 'standing';
          }

          const matchedActor = generated.actors.find(a => a.id === cId);
          const face = matchedActor ? matchedActor.face : undefined;

          // Save state for carry over
          if (assignedZone && assignedPosture) {
            lastActorState.set(cId, {
              zone: assignedZone,
              posture: assignedPosture,
              face,
              pose_id: assignedPoseId
            });
          }

          return {
            id: cId,
            posture: (assignedPosture || 'standing') as any,
            zone: assignedZone,
            ...(assignedPoseId ? { pose_id: assignedPoseId } : {}),
            face
          };
        });

        return {
          beat_id: b.beat_id,
          description: b.action_blocks.join(' '),
          actors: beatActors
        };
      });

      // Construct relational blocking
      const relational_blocking: RelationalBlocking = {
        scene_id: scene.scene_id,
        beats: relational_blocking_beats,
        room: {
          size_m: room_size_m,
          wall_anchors: {
            north: wall_anchors.north || [],
            south: wall_anchors.south || [],
            east: wall_anchors.east || [],
            west: wall_anchors.west || []
          },
          loc_tag: scene.location_id
        },
        furniture: generated.furniture,
        actors: generated.actors,
        hand_props: generated.hand_props,
        shots: generated.shots.map(shot => ({
          shot_id: shot.shot_id,
          beat: shot.beat,
          end_beat: shot.end_beat,
          shot_type: shot.shot_type,
          subject: shot.subject,
          secondary_subject: shot.secondary_subject,
          target_anchor: shot.target_anchor,
          framing: shot.framing,
          angle: shot.angle,
          height: shot.height,
          lens_mm: shot.lens_mm,
          dialogue: shot.dialogue
        }))
      };

      sequence.scenes.push({
        scene_id: scene.scene_id,
        location_id: scene.location_id,
        situational_setup: generated.situational_setup || scene.beats[0]?.action_blocks.join(' ') || '',
        scene_bible,
        relational_blocking,
        standing_set_id: catalogSetId,
        standing_set_description: setEntry.summary || setEntry.description || '',
        shots
      });
    }

    return sequence;
  }
}
