import { MovieShot, MovieScene, MovieSequence } from '../schemas/movie-document';
import { DirectorShot, DirectorScene, DirectorSequence } from '../schemas/director-sequence';
import { deriveCinematicLook } from './cinematic-utils';
import { VideoType } from '../types/video-type';
import { VideoModel, isMiniMaxH3Model, isLTX25Model } from '../types/video-model';

function cleanWallFeatures(wallFeatures: string[] | undefined): string {
  if (!wallFeatures || wallFeatures.length === 0) return '';
  return wallFeatures.join(', ');
}

function computeBackgroundDirections(shot: MovieShot | DirectorShot, scene: MovieScene | DirectorScene, shotMeta?: any): string[] {
  const directions: string[] = [];
  if (!scene.scene_bible?.wall_anchors && !shotMeta?.standing_set_wall_features) return directions;

  const yaw = typeof shotMeta?.yaw_angle_degrees === 'number'
    ? shotMeta.yaw_angle_degrees
    : shot.camera.yaw_angle_degrees;

  if (typeof yaw === 'number') {
    // In Blender camera space:
    // yaw = 0deg (or 360deg) -> Camera looks SOUTH (-Y axis)
    // yaw = 90deg -> Camera looks WEST (-X axis)
    // yaw = 180deg -> Camera looks NORTH (+Y axis)
    // yaw = 270deg -> Camera looks EAST (+X axis)
    const normYaw = ((yaw % 360) + 360) % 360;
    const CORNER_THRESHOLD = 15;

    // Corner checks (+/- 15deg around 45deg, 135deg, 225deg, 315deg)
    const boundaries: [number, string, string][] = [
      [45, 'south', 'west'],
      [135, 'west', 'north'],
      [225, 'north', 'east'],
      [315, 'east', 'south'],
    ];
    for (const [boundary, wallA, wallB] of boundaries) {
      const dist = Math.min(Math.abs(normYaw - boundary), 360 - Math.abs(normYaw - boundary));
      if (dist <= CORNER_THRESHOLD) return [wallA, wallB];
    }

    if (normYaw >= 315 || normYaw < 45) directions.push('south');
    else if (normYaw >= 45 && normYaw < 135) directions.push('west');
    else if (normYaw >= 135 && normYaw < 225) directions.push('north');
    else if (normYaw >= 225 && normYaw < 315) directions.push('east');
  }
  return directions;
}

function resolveWardrobe(castMember: any, globalChar?: any): string {
  if (castMember?.wardrobe) return castMember.wardrobe.trim().replace(/\.$/, '');
  if (globalChar?.dna_prompt) return globalChar.dna_prompt;
  return 'Standard';
}

function hasSpeakableDialogue(shot: MovieShot | DirectorShot): boolean {
  if (!shot.dialogue?.text) return false;
  const stripped = shot.dialogue.text
    .replace(/\(.*?\)/g, '')
    .replace(/[^\p{L}\p{N}]/gu, '');
  return stripped.length > 0;
}

const SLOT_COLOR_MAP: Record<string, string> = {
  ACTOR_A: 'RED',
  ACTOR_B: 'GREEN',
  ACTOR_C: 'BLUE',
  ACTOR_D: 'YELLOW',
  ACTOR_E: 'PURPLE',
  ACTOR_F: 'CYAN'
};

/**
 * Builds the direct text-to-image prompt for a shot (matching Stylist logic).
 */
export function buildStylePrompt(
  shot: MovieShot | DirectorShot,
  scene: MovieScene | DirectorScene,
  sequence: MovieSequence | DirectorSequence,
  shotMeta?: any
): string {
  const bible = scene.scene_bible;
  const lighting = bible?.lighting
    ? `Lighting: ${bible.lighting.key_direction} key at ${bible.lighting.key_kelvin}K, palette: ${bible.lighting.palette}, film: ${bible.lighting.film_emulation}.`
    : '';

  let propDescriptions = '';
  let standingSetDescription = '';
  let charactersInFrame: Array<any> = [];

  if (shotMeta) {
    if (shotMeta.slots) {
      for (const [slotId, slotData] of Object.entries(shotMeta.slots)) {
        if ((slotData as any).description_override) {
          propDescriptions += `Prop ${slotId}: ${(slotData as any).description_override}. `;
        }
      }
    }
    if (shotMeta.standing_set_id) {
      standingSetDescription = shotMeta.standing_set_description || '';
      const wallFeatures = shotMeta.standing_set_wall_features;
      if (wallFeatures && Object.keys(wallFeatures).length > 0) {
        const wallLines = Object.entries(wallFeatures)
          .map(([dir, desc]) => `${dir}: ${desc}`)
          .join('. ');
        standingSetDescription += ` Wall layout: ${wallLines}.`;
      }
    } else if (scene.standing_set_id) {
      standingSetDescription = scene.standing_set_description || '';
    }
    if (shotMeta.characters_in_frame && Array.isArray(shotMeta.characters_in_frame)) {
      charactersInFrame = shotMeta.characters_in_frame;
    }
  } else if (scene.standing_set_id) {
    standingSetDescription = scene.standing_set_description || '';
  }

  const environmentBlock = standingSetDescription
    ? `\nENVIRONMENT: ${standingSetDescription}\nSTRICT REQUIREMENT: The environment MUST match the standing set geometry visible in the BEAUTY and DEPTH references.`
    : '';

  let identityBlock = 'Maintain strict character identity using the provided character references.';
  if (charactersInFrame.length > 0) {
    const lines = charactersInFrame.map((entry: any) => {
      let wardrobe = 'Standard';
      if (bible) {
        const castMember = bible.cast.find((c: any) => c.id === entry.character_id);
        if (castMember?.wardrobe) {
          wardrobe = castMember.wardrobe.trim().replace(/\.$/, '');
        }
      }
      const facingDesc = entry.facing_camera ? 'facing camera' : 'back to camera';
      const roleDesc =
        entry.role_in_shot === 'ots_foreground'
          ? 'foreground shoulder, out of focus'
          : entry.role_in_shot === 'ensemble'
            ? 'visible in scene'
            : 'subject, in focus';
      const colorRef = entry.mannequin_color ? ` (${entry.mannequin_color.toUpperCase()} human figure in the reference)` : '';
      return `- ${(entry.screen_side || 'center').toUpperCase()} side (${roleDesc}, ${facingDesc}): ${entry.character_id}${colorRef}. Wardrobe: ${wardrobe}.`;
    });
    identityBlock = `CHARACTER IDENTITY MAP — match each character to their exact screen position:\n${lines.join('\n')}`;
  }

  return `
Create a high-fidelity photorealistic cinematic frame for "${sequence.metadata.title}".
GLOBAL STYLE & COLOR PALETTE: ${sequence.metadata.global_style}
STRICT REQUIREMENT: Preserve the LAYOUT and framing from the REFERENCE BEAUTY and DEPTH images exactly.
${lighting}
${environmentBlock}
${propDescriptions}
Shot Details: ${shot.visual_details}.
Look: ${deriveCinematicLook(shot.camera)}.
Camera: ${shot.camera.shot_type}, ${shot.camera.focal_length_mm}mm, ${shot.camera.aperture}.
${identityBlock}
NO TEXT in the final image.
  `.trim();
}

export interface MannequinStepPrompt {
  stepIndex: number;
  filename: string;
  title: string;
  inputImages: string[];
  prompt: string;
}

/**
 * Builds the exact multi-turn sequential prompts used by MannequinEditor.
 * Strictly uses characters_in_frame from Blender 3D metadata (only characters
 * actually visible in the camera frustum).
 */
export function buildMannequinStepPrompts(
  shot: MovieShot | DirectorShot,
  scene: MovieScene | DirectorScene,
  sequence: MovieSequence | DirectorSequence,
  shotMeta: any,
  priorStyledRef?: string
): MannequinStepPrompt[] {
  if (!shotMeta) {
    return [];
  }

  let charactersToProcess: any[] = [];

  if (Array.isArray(shotMeta.characters_in_frame) && shotMeta.characters_in_frame.length > 0) {
    charactersToProcess = shotMeta.characters_in_frame;
  } else if (shotMeta.slots && typeof shotMeta.slots === 'object') {
    // Fallback for legacy metadata where characters_in_frame is missing
    const map = new Map<string, any>();
    for (const [slotId, slotData] of Object.entries(shotMeta.slots)) {
      const charId = (slotData as any)?.character_id;
      if (charId && !map.has(charId)) {
        const blockingItem = Array.isArray(shotMeta.shot_blocking)
          ? shotMeta.shot_blocking.find((b: any) => b.id === charId || b.id === slotId)
          : null;
        if (!blockingItem || blockingItem.visible !== false) {
          const color = (slotData as any)?.mannequin_color || SLOT_COLOR_MAP[slotId] || 'RED';
          map.set(charId, {
            character_id: charId,
            actor_role: slotId,
            mannequin_color: color.toLowerCase(),
            posture: blockingItem?.posture || 'standing',
            role_in_shot: 'visible in scene'
          });
        }
      }
    }
    charactersToProcess = Array.from(map.values());
  }

  const steps: MannequinStepPrompt[] = [];

  let contextBlock = '';
  const standingSetId = scene.standing_set_id || shotMeta?.standing_set_id;
  if (standingSetId) {
    contextBlock += `\n\n[STANDING SET] Location: "${standingSetId}".`;
  }
  if (scene.scene_bible?.lighting) {
    const lt = scene.scene_bible.lighting;
    contextBlock += `\n\n[LIGHTING] key: ${lt.key_direction}, ${lt.key_kelvin}K. fill: ${lt.fill_kelvin}K. contrast: ${lt.contrast_ratio}. palette: ${lt.palette}. film: ${lt.film_emulation}.`;
  }
  if (shot.visual_details) {
    contextBlock += `\n\n[SHOT_DELTA] ${shot.visual_details}\nPROPS: The position, orientation, and existence of all props are controlled exclusively by image_1. Do not add, remove, or duplicate props.`;
  }

  // Sort characters furthest to closest (exact logic from MannequinEditor.ts)
  const sortedCharacters = [...charactersToProcess].sort((a: any, b: any) => {
    const aDepth = a.z_local !== undefined ? Math.abs(a.z_local) : null;
    const bDepth = b.z_local !== undefined ? Math.abs(b.z_local) : null;

    if (aDepth !== null && bDepth !== null) {
      return bDepth - aDepth; // Descending depth (furthest to closest)
    }

    const aIsForeground = a.role_in_shot === 'ots_foreground';
    const bIsForeground = b.role_in_shot === 'ots_foreground';
    if (aIsForeground && !bIsForeground) return 1;
    if (!aIsForeground && bIsForeground) return -1;

    return 0;
  });

  let stepIdx = 1;
  let prevImageRef = 'beauty.png';

  for (const entry of sortedCharacters) {
    const color = (entry.mannequin_color || 'GREEN').toUpperCase();
    const charId = entry.character_id;

    let wardrobe = 'standard attire';
    const castMember = scene.scene_bible?.cast?.find((c: any) => c.id === charId);
    const seqChar = sequence.characters?.find(c => c.id === charId);
    const rawWardrobe = castMember?.wardrobe || (seqChar as any)?.wardrobe;
    if (rawWardrobe && rawWardrobe !== 'standard attire' && rawWardrobe !== 'Standard') {
      wardrobe = rawWardrobe.trim().replace(/\.$/, '');
    } else {
      const dna = castMember?.dna || (seqChar as any)?.dna_prompt;
      const match = dna ? dna.match(/\b(?:wearing|wears|dressed in|clad in)\s+([^.;\n]+)/i) : null;
      if (match && match[1].trim().length > 0) {
        wardrobe = match[1].trim();
      } else if (rawWardrobe) {
        wardrobe = rawWardrobe.trim().replace(/\.$/, '');
      }
    }

    const posture = entry.posture ? entry.posture.replace(/_/g, ' ') : 'standing';

    const prompt = `[INSTRUCTIONS]
Edit the first input image (image_1) by replacing exactly ONE colored placeholder figure with a photorealistic human matching the reference sheet — leave everything else untouched.

TARGET: Replace the ${color} colored human figure with a photorealistic version of the character ${charId} matching the character reference sheet in the second input image (image_2):
- Match the ${color} human figure's exact position, scale, height, pose, posture and orientation.
- Known pose: ${posture}
- Wardrobe: ${wardrobe}.

OCCLUSION HANDLING: The ${color} colored human figure might be facing away from the camera or partially obscured behind other humans, furniture, or props. You must infer the occluded geometry, scale, and pose from the visible parts of the ${color} colored human figure in image_1, maintaining the exact depth layering so the replacement human remains correctly obscured behind foreground elements.
${contextBlock}

[STRICT REQUIREMENTS]
1. Replace ONLY the ${color} figure. Every other colored placeholder figure stays exactly as-is — do not alter, recolor, move, or remove them.
2. Do not alter any already-photorealistic humans in image_1.
3. For any character interactions with or gazing at props, use the existing props in image_1.
4. Do not add or remove any mannequins, humans, furniture, or props. No duplicates — ${charId} appears exactly once.
5. Exactly preserve environment, background, camera perspective/angle, framing, and crop.
6. Preserve staging, eyelines, blocking, and exact screen position of the replaced figure.
7. The replacement must inherit the ${color} figure's exact posture, body orientation, head direction, and eyeline.
8. Hard priority order if conflicts arise: (a) image_1 geometry/position > (b) reference-sheet identity > (c) wardrobe description. Never let wardrobe or identity override the placeholder's actual screen pose.
9. Facial identity and wardrobe must match the reference sheet precisely.
10. Avoid adding nametags, labels, banners, or any text to the output image.
11. Maintain the camera depth of field from image_1 (determine which characters are blurred and maintain that in the generated image).`;

    const charRefFile = `character_${charId}_dna_sheet.png`;
    steps.push({
      stepIndex: stepIdx,
      filename: `image_prompt_step_${stepIdx}_${color}_${charId}.txt`,
      title: `Step ${stepIdx}: Replace ${color} Figure with ${charId}`,
      inputImages: [`Image 1: ${prevImageRef}`, `Image 2: ${charRefFile}`],
      prompt
    });

    prevImageRef = `Output from Step ${stepIdx}`;
    stepIdx++;
  }

  // Step N+1: Photorealism & Material Upgrade Pass Step (runs after character replacements)
  const realismPrompt = `**TASK:**
Process the input image. Identify any computer-rendered, CGI, 3D-modeled, or otherwise artificial content — including human figures, environments, furniture, and props. Photo-realistically upgrade all artificial elements into a single, coherent, real photograph. This is a texture-and-material upgrade ONLY: you are re-surfacing existing geometry while keeping every object exactly as it appears in the input.

**CORE PRINCIPLE — IDENTICAL INVENTORY:**
* The output contains exactly the same objects as the input image — the same items, the same count, in the same positions.
* Every object in the output corresponds to an object already present in the input image.
* The realism upgrades below describe how to re-render surfaces that already exist. Treat them strictly as surface re-texturing of existing geometry. For example, "dust or scratches" means painting those textures onto surfaces already in the scene, keeping the object count unchanged.
* When uncertain whether something exists in the input image, leave the scene exactly as-is.

**STRICT PRESERVATION (Maintain 100% Exact Match):**
* **Scene Integrity:** Retain the exact scene layout, composition, spatial relationships, background, lighting direction, shadow placement, camera angle, and lens perspective.
* **Realistic Elements:** Keep any human figures, objects, or surfaces that already appear photographically real exactly as they are, untouched.
* **Target Human Figures:** Retain the exact identity, face shape, body proportions, pose, facial expression, gaze direction, hairstyle, and clothing of all individuals. Keep the people count identical.
* **Object Identity:** Retain the exact position, scale, orientation, color, material type, and design of every prop, furniture piece, and environmental element. Keep each item in place, in its original form.

**REALISM UPGRADE SPECIFICATIONS — HUMAN FIGURES (Applicable Only to CGI/3D Targets):**
* **Skin Texture:** Apply realistic human skin with visible pores, fine textures, subtle natural blemishes, realistic subsurface scattering, natural color variations, and slight asymmetry, while keeping the skin clear of any plastic, smooth, or airbrushed appearance.
* **Eyes and Face:** Render highly detailed, believable eyes with natural moisture and reflections, realistic eyelashes, individual eyebrow hairs, and natural lip texture.
* **Hair and Clothing:** Upgrade hair to show individual strands, realistic volume, and soft natural flyaways. Enhance clothing with authentic fabric weave textures, realistic folds, seams, and natural shadow depth.

**REALISM UPGRADE SPECIFICATIONS — ENVIRONMENT, FURNITURE & PROPS (Applicable Only to CGI/3D Targets):**
* **Surface Materials:** Render authentic material properties for every existing surface — real wood grain, brushed or polished metal with accurate specular highlights, glass with genuine refraction and reflections, fabric weave and pile, stone porosity, plastic with appropriate sheen, and ceramic glaze. Replace any flat, untextured, or uniformly colored CGI surface with realistic material, applying this only to surfaces already present.
* **Retail/Convenience Store Product Depth:** For shelves that feature product facades rendered from flat texture images, simulate realistic depth within that existing geometry. Render the boundaries of individual items (e.g., the spaces between boxes or bottles) with sharp, defined edges and realistic contact shadows. Apply micro-shadows (ambient occlusion) between items to make them appear individually stocked rather than a flat texture wall, while maintaining the exact placement, orientation, and count of products present in the original input.
* **Exterior Architecture, Flora & Vehicles:** Upgrade outdoor elements strictly on existing geometry. Render building facades with accurate masonry, concrete porosity, and natural environmental weathering like subtle water stains or dirt accumulation. Enhance existing foliage with defined leaf structures, organic bark roughness, and natural light translucency. Render vehicles with physically accurate metallic paint, genuine glass reflections of the surrounding environment, and realistic tire rubber. Ensure the exact structural scale and placement of all low-poly elements or geometric facades used as set dressing remain locked in place.
* **Wear & Imperfection:** On surfaces that already exist, paint subtle, natural signs of real-world use appropriate to each object — fine scratches, edge wear, dust, fingerprints, smudges, fabric creasing, minor dents, and slight color fading. Keep these strictly as surface textures on existing geometry, so they read as marks on objects rather than as new items, debris, or clutter. Replace factory-perfect geometry with lived-in texture while keeping the object count unchanged. 
* **Lighting & Shadows:** Ground every existing object with physically accurate contact shadows, ambient occlusion in crevices, realistic soft/hard shadow falloff, and natural light bounce and color bleed between adjacent surfaces. Match all reflections and highlights to the established light sources already in the scene.
* **Geometry & Edges:** Soften unnaturally perfect CGI edges with realistic bevels, micro-rounding, and slight irregularities, while keeping the existing proportions and structural detail intact. Refine only the edges of geometry that is already there.
* **Depth & Optics:** Apply photographic depth-of-field, focus falloff, and atmospheric depth consistent with the existing camera angle and lens perspective, so foreground and background integrate naturally.

**STYLE FILTER:**
The final generated image must look like a single, professional, authentic photograph captured with a real camera — featuring tangible textures, consistent physically-based lighting, natural imperfections, and a complete elimination of any CGI, render, wax-figure, doll-like, plastic, or computer-generated aesthetic across *all* elements, not just the people.

**[STRICT REQUIREMENTS]**
* Keep the object inventory of the output exactly matching the input image — same items, same count, same positions.
* Upgrade the realism of existing props, furniture, objects, and environmental details strictly in place, leaving their arrangement intact.
* Keep the people count identical to the input image, preserving every individual already present.
* Hold the input image's scene layout, composition, and camera fixed.
* Apply the realism upgrade to the input image uniformly so human figures, environment, and props share one consistent photographic lighting and texture treatment.
* Avoid adding any signage, posters, or logos unless they are explicitly part of the input image.

**[VERIFICATION]**
Ask yourself this question: does the final generated image look like a more photorealistic version of the input image or does it look like a different scene with different people?`;

  steps.push({
    stepIndex: stepIdx,
    filename: `image_prompt_step_${stepIdx}_realism_refinement.txt`,
    title: `Step ${stepIdx}: Photorealism & Material Upgrade Pass`,
    inputImages: [`Image 1: ${prevImageRef}`],
    prompt: realismPrompt
  });

  prevImageRef = `Output from Step ${stepIdx}`;
  stepIdx++;

  // Step N+2 (Final Step): Location Continuity & World Alignment Pass (runs after realism pass if location/continuity anchor exists)
  if (priorStyledRef) {
    let charPreservation = '';
    if (sortedCharacters.length > 0) {
      const parts = sortedCharacters.map((c: any) => {
        const postureDesc = c.posture ? c.posture.replace(/_/g, ' ') : 'standing';
        const sideDesc = c.screen_side ? (c.screen_side === 'center' ? 'in the center' : `on the ${c.screen_side}`) : 'in position';
        return `${c.character_id} ${postureDesc} ${sideDesc}`;
      });
      charPreservation = `Keep ${parts.join(' and ')}, in their exact current positions, poses, likenesses, and wardrobe.`;
    } else {
      charPreservation = `Keep all characters and scene elements in Image 1 in their exact current positions, poses, likenesses, and wardrobe.`;
    }

    const continuityPrompt = `Edit Image 1. Image 1 is the final shot: its camera position, lens perspective, depth of field, 16:9 framing, and character placement are locked and final.
${charPreservation}

Image 2 is a look reference only — a swatch for surface qualities. From Image 2, apply: the color palette, wall and floor material finishes, texture detail, light color and softness, shadow falloff, and overall color grade.

Repaint the existing surfaces and objects in Image 1 so they match the materials and lighting of Image 2, as if the same set were redressed and relit. Every object in Image 1 stays where it is; only its surface appearance and illumination change.

Cinematic film still, unified color grading, rich tactile textures, 16:9.`;

    steps.push({
      stepIndex: stepIdx,
      filename: `image_prompt_step_${stepIdx}_continuity_alignment.txt`,
      title: `Step ${stepIdx}: Location Continuity & World Alignment Pass`,
      inputImages: [`Image 1: ${prevImageRef}`, `Image 2: ${priorStyledRef}`],
      prompt: continuityPrompt
    });

    prevImageRef = `Output from Step ${stepIdx}`;
    stepIdx++;
  }

  return steps;
}

/**
 * Builds the Veo video motion prompt for a shot (matching Orchestrator logic).
 */
export function buildVideoPrompt(
  shot: MovieShot | DirectorShot,
  scene: MovieScene | DirectorScene,
  sequence: MovieSequence | DirectorSequence,
  shotMeta?: any,
  options?: { videoType?: VideoType; videoModel?: VideoModel | string; durationSeconds?: number }
): string {
  const sections: string[] = [];

  const isMicroDrama = options?.videoType === VideoType.MICRO_DRAMA || sequence.promises?.aspect === '9:16';
  const aspectStr = isMicroDrama ? '9x16' : '16x9';

  const isMiniMax = options?.videoModel && (options.videoModel === VideoModel.MINIMAX_H3 || isMiniMaxH3Model(options.videoModel as VideoModel) || options.videoModel === 'minimax-h3');
  const isLTX25 = options?.videoModel && (options.videoModel === VideoModel.LTX_2_5 || isLTX25Model(options.videoModel as VideoModel) || options.videoModel === 'ltx-2.5');
  const duration = options?.durationSeconds ?? shot.target_duration_seconds ?? 5;
  const durationStr = duration.toFixed(2);

  // [INSTRUCTIONS]
  if (isMiniMax) {
    sections.push(`How the reference pictures align with the target video — Picture 1 aligns with the 0.00-second mark of the target video; Picture 2 aligns with the ${durationStr}-second mark of the target video.\n\n[INSTRUCTIONS]\nCreate a ${aspectStr} high-fidelity cinematic production video clip.`);
  } else if (isLTX25) {
    sections.push(`Use the provided start image as the first frame and the provided end image as the final frame anchor.\n\n[INSTRUCTIONS]\nCreate a ${aspectStr} high-fidelity cinematic production video clip.`);
  } else {
    sections.push(`Image 1 (first photo): camera reference image for location and characters\n\n[INSTRUCTIONS]\nCreate a ${aspectStr} high-fidelity cinematic production video clip.`);
  }

  // [SET_FIXED]
  /*
  if (scene.scene_bible) {
    sections.push(`[SET_FIXED] ${scene.scene_bible.loc_tag}.`);
  }
  */

  // [BACKGROUND PERSPECTIVE]
  /*
  const bgDirections = computeBackgroundDirections(shot, scene, shotMeta);
  if (bgDirections.length > 0 && scene.scene_bible?.wall_anchors) {
    const relMap: Record<string, string> = { north: 'back', east: 'right', south: 'front', west: 'left' };
    const leftRightFeatures: { pos: string; text: string }[] = [];

    if (bgDirections.length === 1) {
      const bgDirection = bgDirections[0];
      const wallFeatures =
        scene.scene_bible.wall_anchors[bgDirection as keyof typeof scene.scene_bible.wall_anchors] ||
        scene.scene_bible.wall_anchors[relMap[bgDirection] as keyof typeof scene.scene_bible.wall_anchors];
      if (wallFeatures && wallFeatures.length > 0) {
        leftRightFeatures.push({ pos: 'background', text: cleanWallFeatures(wallFeatures) });
      }
    } else if (bgDirections.length === 2) {
      const dirA = bgDirections[0];
      const dirB = bgDirections[1];
      const isLeftOf = (a: string, b: string) => {
        if (a === 'north' && b === 'east') return true;
        if (a === 'east' && b === 'south') return true;
        if (a === 'south' && b === 'west') return true;
        if (a === 'west' && b === 'north') return true;
        return false;
      };
      let leftDir = dirA;
      let rightDir = dirB;
      if (!isLeftOf(dirA, dirB)) { leftDir = dirB; rightDir = dirA; }

      const leftFeatures = scene.scene_bible.wall_anchors[leftDir as keyof typeof scene.scene_bible.wall_anchors] || scene.scene_bible.wall_anchors[relMap[leftDir] as keyof typeof scene.scene_bible.wall_anchors];
      const rightFeatures = scene.scene_bible.wall_anchors[rightDir as keyof typeof scene.scene_bible.wall_anchors] || scene.scene_bible.wall_anchors[relMap[rightDir] as keyof typeof scene.scene_bible.wall_anchors];
      if (leftFeatures && leftFeatures.length > 0) leftRightFeatures.push({ pos: 'left side of the background', text: cleanWallFeatures(leftFeatures) });
      if (rightFeatures && rightFeatures.length > 0) leftRightFeatures.push({ pos: 'right side of the background', text: cleanWallFeatures(rightFeatures) });
    }

    if (leftRightFeatures.length > 0) {
      const parts = leftRightFeatures.map(f => `${f.pos}: ${f.text}`);
      sections.push(`[BACKGROUND PERSPECTIVE] featuring: ${parts.join('; ')}.`);
    }
  }
  */

  // [STANDING SET]
  /*
  const standingSetId = shotMeta?.standing_set_id || scene.standing_set_id;
  const standingSetDesc = shotMeta?.standing_set_description || scene.standing_set_description;
  if (standingSetId && standingSetDesc) {
    sections.push(`[STANDING SET] Location: "${standingSetId}". ${standingSetDesc}`);
  }
  */

  // [LIGHTING]
  if (scene.scene_bible?.lighting) {
    const l = scene.scene_bible.lighting;
    sections.push(
      `[LIGHTING] key: ${l.key_direction}, ${l.key_kelvin}K. fill: ${l.fill_kelvin}K. contrast: ${l.contrast_ratio}. palette: ${l.palette}. film: ${l.film_emulation}.`
    );
  }

  function resolveHumanPosture(
    c: any,
    shot: MovieShot | DirectorShot,
    scene: MovieScene | DirectorScene,
    sequence: MovieSequence | DirectorSequence,
    shotMeta?: any
  ): string {
    const namesMatch = (nameA: string, nameB: string): boolean => {
      if (!nameA || !nameB) return false;
      const titles = new Set(['DR', 'JUDGE', 'MR', 'MRS', 'MS', 'DOCTOR', 'HONORABLE', 'DISTRICT', 'ATTORNEY', 'DA', 'DEFENDANT']);
      const norm = (s: string) => s.toUpperCase().replace(/[^A-Z0-9]/g, ' ').split(/\s+/).filter(w => w.length > 0 && !titles.has(w));
      const wa = norm(nameA);
      const wb = norm(nameB);
      if (wa.length === 0 || wb.length === 0) return false;
      if (wa.length > 1 && wb.length > 1) {
        return wa[0] === wb[0];
      }
      return wa.some(w => wb.includes(w)) || wb.some(w => wa.includes(w));
    };

    let humanPosture = c.posture ? c.posture.replace(/_/g, ' ') : '';

    if (shotMeta?.characters_in_frame) {
      const inFrameChar = shotMeta.characters_in_frame.find(
        (cf: any) => cf.character_id && namesMatch(cf.character_id, c.id)
      );
      if (inFrameChar?.posture) {
        humanPosture = inFrameChar.posture.replace(/_/g, ' ');
      }
    }

    const blockShot = (scene as any).relational_blocking?.shots?.find(
      (s: any) => s.shot_id === shot.shot_id
    );
    if (blockShot?.actors) {
      const overrideActor = blockShot.actors.find(
        (a: any) => a.id && namesMatch(a.id, c.id)
      );
      if (overrideActor?.posture) {
        humanPosture = overrideActor.posture.replace(/_/g, ' ');
      }
    }

    if (!humanPosture && shotMeta?.shot_blocking) {
      const blockingItem = shotMeta.shot_blocking.find(
        (b: any) => b.id && namesMatch(b.id, c.id)
      );
      if (blockingItem?.posture) {
        humanPosture = blockingItem.posture.replace(/_/g, ' ');
      }
    }

    if (!humanPosture) {
      humanPosture = 'standing';
    }

    return humanPosture;
  }

  // [CAST_FIXED] — only characters visible in this shot
  if (scene.scene_bible) {
    const inFrameIds = new Set<string>();
    if (shotMeta?.characters_in_frame?.length > 0) {
      for (const entry of shotMeta.characters_in_frame) {
        inFrameIds.add(entry.character_id);
      }
    }

    const visibleCast = inFrameIds.size > 0
      ? scene.scene_bible.cast.filter((c: any) => inFrameIds.has(c.id))
      : scene.scene_bible.cast;

    if (visibleCast.length > 0) {
      const castLines = visibleCast.map((c: any) => {
        const cleanWardrobe = resolveWardrobe(c, sequence.characters?.find(sc => sc.id === c.id));
        const posture = resolveHumanPosture(c, shot, scene, sequence, shotMeta);
        return `- ${c.id} (Wardrobe: ${cleanWardrobe}, Posture: ${posture}).`;
      }).join('\n');
      sections.push(`[CAST_FIXED]\n${castLines}\nSTRICT REQUIREMENT: Maintain each character's race, age, hairstyle, face shape, clothing color.`);
    }
  }

  // [SHOT_DELTA]
  sections.push(`[SHOT_DELTA] ${shot.camera.camera_movement}. ${shot.visual_details}`);

  // [OFF-SCREEN ELEMENTS PROTECTION]
  sections.push(`[OFF-SCREEN ELEMENTS PROTECTION]
Only include characters and props that are explicitly visible in the camera reference image (for example, because the shot is a close-up or looking in a different direction).
Only include background extras that are explicitly visible in the background reference image(s).`);

  // [HANDS & ACTIONS PROTECTION]
  sections.push(`[HANDS & ACTIONS PROTECTION]\nCharacters should have their hands resting naturally and EMPTY unless the [SHOT_DELTA] explicitly describes them holding an item or performing a specific hand action. Do not make them hold props just because the props are mentioned in the scene setup. Characters must NOT touch, take off, adjust, or put on any glasses, hats, or other accessories they are wearing; if they wear glasses, they must keep them on and untouched throughout the shot.`);

  // [CHARACTER IDENTITY MAP]
  if (shotMeta?.characters_in_frame?.length > 0) {
    const idLines: string[] = [];
    const inFrameIdsForMap = new Set<string>();
    const offScreenIds: string[] = [];

    for (const entry of shotMeta.characters_in_frame) {
      inFrameIdsForMap.add(entry.character_id);
      let wardrobe = 'Standard';
      if (scene.scene_bible) {
        const castMember = scene.scene_bible.cast.find((c: any) => c.id === entry.character_id);
        if (castMember?.wardrobe) wardrobe = castMember.wardrobe.trim().replace(/\.$/, '');
      }
      const facingDesc = entry.facing_camera ? 'facing camera' : 'back to camera';
      const roleDesc =
        entry.role_in_shot === 'ots_foreground'
          ? 'foreground shoulder, out of focus'
          : entry.role_in_shot === 'ensemble'
            ? 'visible in scene'
            : 'subject, in focus';
      idLines.push(`- ${(entry.screen_side || 'center').toUpperCase()} side of frame (${roleDesc}, ${facingDesc}): ${entry.character_id}. Wardrobe: ${wardrobe}.`);
    }

    if (scene.scene_bible?.cast) {
      for (const castMember of scene.scene_bible.cast) {
        if (!inFrameIdsForMap.has(castMember.id)) {
          offScreenIds.push(castMember.id);
        }
      }
    }

    sections.push(`[CHARACTER IDENTITY MAP]\nMatch each character to their exact screen position:\n${idLines.join('\n')}`);

    const subjectChar = shotMeta.characters_in_frame.find((c: any) => c.facing_camera)?.character_id || shotMeta.characters_in_frame[0]?.character_id;

    if (subjectChar) {
      if (shotMeta.offscreen_characters && shotMeta.offscreen_characters.length > 0) {
        const eyelineInstructions = shotMeta.offscreen_characters.map((oc: any) => {
          const relDir = oc.relative_direction || 'off-screen';
          if (relDir === 'towards camera lens') {
            return `${subjectChar} must look directly towards the camera lens (at off-screen ${oc.character_id}). Maintain steady eye direction throughout the shot.`;
          } else {
            return `${subjectChar} must look ${relDir} (towards off-screen ${oc.character_id}). Maintain steady eye direction throughout the shot.`;
          }
        });
        sections.push(`[EYELINE DIRECTION]\n${eyelineInstructions.join('\n')}`);
      } else if (offScreenIds.length > 0) {
        sections.push(
          `[EYELINE DIRECTION]\n${subjectChar} must look towards off-screen ${offScreenIds.join('/')}. Maintain steady eye direction throughout the shot.`
        ); ``
      }
    }
  }

  // [AUDIO]
  if (hasSpeakableDialogue(shot)) {
    sections.push(`[AUDIO]
${shot.dialogue!.speaker_id} says: "${shot.dialogue!.text}".
STRICT REQUIREMENT: The dialogue must be spoken at a natural pace. Maintain realistic pauses between words and sentences. The pronunciation of all words should be clear. No singing.`);
  } else {
    sections.push(`[AUDIO]\nNo dialogue. There is no spoken audio in this shot.`);
  }
  sections.push(`STRICT REQUIREMENT: No ambient sounds, sound effects, music or audience laugh tracks.`);

  sections.push('STRICT REQUIREMENT: NO TEXT. NO SUBTITLES.');
  sections.push('STRICT REQUIREMENT: NEVER duplicate characters. A character can only appear once in the video.');
  sections.push('STRICT REQUIREMENT: Avoid film emulation such as classic film stock color grading, film grain, halation, gate weave, distress or artifacts.');

  return sections.join('\n\n');
}
