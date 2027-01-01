import { ImageProvider, ImageProviderOptions } from '../types/providers';
import { MovieScene, MovieSequence, MovieShot } from '../schemas/movie-document';
import { DirectorScene, DirectorSequence, DirectorShot } from '../schemas/director-sequence';
import { PromptOptimizer } from './prompt-optimizer';
import { ImageModel, isQwenImageModel } from '../types/image-model';
import { promptStepReview } from '../utils/interactive-review';
import { VisualQAGate, StepQAReport } from './visual-qa-gate';
import { measureLightingDiscrepancy, LightingAnchor } from '../utils/lighting-harmonizer';
import { filterActiveLimbInteractingCharacters } from './shot-validator';
import { resolveCharacterPoseId, resolvePosePromptMetadata } from './pose-selector';
import fs from 'node:fs/promises';
import path from 'node:path';
import { createCanvas, loadImage } from 'canvas';

export interface ResolvedPropReference {
  id: string;
  buffer: Buffer;
  prompt?: string;
  screenSide?: string;
  isPrimarySubject?: boolean;
  box2d?: [number, number, number, number];
  zLocal?: number;
  isRedProxy?: boolean;
  isDarkBottleProxy?: boolean;
  isFaintGlassProxy?: boolean;
  hasSetMesh?: boolean;
  isExisting3DSetProp?: boolean;
  bottomCropFraction?: number;
}

/**
 * Rewrites VisualQAGate internal image labels (`image_1` = candidate, `image_2` = beauty ground truth)
 * so they never collide with `editMannequin` reference image slots (`image_1` = canvas, `image_2+` = references).
 */
export function sanitizeQaFeedbackForEditPrompt(text: string): string {
  return text
    .replace(/\b(in|from|of|to|on)\s+image[_ ](?:2|3)\b/gi, '$1 the original scene')
    .replace(/\bimage[_ ](?:2|3)\b/gi, 'the original scene')
    .replace(/\bimage[_ ]1\s+is\b/gi, 'the previous attempt was')
    .replace(/\b(in|from|of|on)\s+image[_ ]1\b/gi, '$1 the previous attempt');
}

export class MannequinEditor {
  constructor(
    private imageProvider: ImageProvider,
    private promptOptimizer?: PromptOptimizer,
    private imageModel: ImageModel | string = ImageModel.NANO_BANANA_3,
    private qaGate?: VisualQAGate
  ) { }

  private isQwenImage(): boolean {
    return isQwenImageModel(this.imageModel);
  }

  private isProfileOrOtsAngle(charMeta: any, shot: any): boolean {
    const facing = String(charMeta?.facing_direction || charMeta?._computedFacingDesc || '');
    if (/\b(?:profile|side[- ]?view|side[- ]?on|90°|90\s*deg)/i.test(facing)) {
      return true;
    }
    const rawYaw = typeof charMeta?.yaw_deg === 'number' ? Math.abs(charMeta.yaw_deg) : null;
    if (rawYaw !== null && rawYaw >= 60 && rawYaw <= 120) {
      return true;
    }
    const shotType = String(shot?.shot_type || shot?.camera?.composition || '').toUpperCase();
    if ((shotType === 'OTS' || shotType === 'OVER_THE_SHOULDER') && rawYaw !== null && rawYaw >= 45) {
      return true;
    }
    return false;
  }

  private buildConciseQwenCharacterPrompt(params: {
    isLimbInsert: boolean;
    color: string;
    resolvedId: string;
    posture: string;
    facingDesc: string;
    wardrobeForPrompt: string;
    isBackTurned: boolean;
    selfIsSeated: boolean;
    heldPropSpecs: string[];
    charCondition: string;
    conditionOccludedByAngle: boolean;
    hasHeadphonesOnHead: boolean;
    isBottomCropped: boolean;
    isLowerBodyOccluded: boolean;
    shotType?: string;
    propSubject?: string;
    hasPropBuffer: boolean;
    boxCoords: [number, number, number, number] | null;
    fullBoxCoords?: [number, number, number, number] | null;
    visibleBoxCoords?: [number, number, number, number] | null;
    visibleFraction?: number;
    isHeadOccluded?: boolean;
    isSubframeCropped: boolean;
    blenderMeta?: any;
    lightingSummary?: string;
    extraRefKind?: 'cutback' | 'char_lighting' | 'env';
    extraRefIndex?: number;
    repairNote?: string;
  }): string {
    const colorUpper = params.color.toUpperCase();
    const charRefSlot = `image_${params.hasPropBuffer ? 3 : 2}`;

    if (params.isLimbInsert) {
      const propName = params.propSubject || 'featured prop';
      const propLine = params.hasPropBuffer
        ? `Resurface "${propName}" to match image_2 while preserving its exact 1:1 scale and placement in image_1.`
        : `Keep "${propName}" and all room geometry in image_1 at their exact coordinates.`;
      const lines = [
        `Edit image_1 by replacing ONLY the ${colorUpper} placeholder hand/arm/sleeve interacting with "${propName}" with ${params.resolvedId}'s realistic hand and sleeve (${params.wardrobeForPrompt}, skin tone from ${charRefSlot}).`,
        `Do NOT render a head, face, or full body. Match the exact grip and contact position in image_1. ${propLine}`,
      ];
      if (params.repairNote) lines.push(params.repairNote);
      return lines.join('\n');
    }

    const upperShotType = String(params.shotType || '').trim().toUpperCase();
    const boxW = params.boxCoords ? params.boxCoords[2] - params.boxCoords[0] : 0;
    const fullBox = params.fullBoxCoords ?? params.boxCoords;
    const fullBoxW = fullBox ? fullBox[2] - fullBox[0] : 0;
    const fullBoxH = fullBox ? fullBox[3] - fullBox[1] : 0;
    const isHeadShouldersCloseUp =
      ['CU', 'ECU', 'CLOSE-UP', 'CLOSE_UP', 'EXTREME_CLOSE_UP'].includes(upperShotType) ||
      (!params.isSubframeCropped &&
        params.isBottomCropped &&
        params.boxCoords !== null &&
        params.boxCoords[1] <= 0.12 &&
        boxW >= 0.45);
    const isChestUpMcu =
      !isHeadShouldersCloseUp &&
      ((['MCU', 'MEDIUM_CLOSE_UP', 'MEDIUM CLOSE-UP'].includes(upperShotType) &&
        (params.isBottomCropped || fullBoxH >= 0.48)) ||
        (['OTS', 'OVER_THE_SHOULDER'].includes(upperShotType) &&
          (params.isBottomCropped || (fullBoxH >= 0.5 && fullBoxW >= 0.25))) ||
        (!params.isSubframeCropped &&
          params.isBottomCropped &&
          params.boxCoords !== null &&
          params.boxCoords[1] <= 0.15 &&
          boxW >= 0.35));
    const isTightUpperBodyFraming = isHeadShouldersCloseUp || isChestUpMcu;

    let effectiveWardrobe = params.wardrobeForPrompt;
    if (isTightUpperBodyFraming) {
      const keptClauses = params.wardrobeForPrompt
        .split(/[,;]/)
        .map(c => c.trim())
        .filter(
          c =>
            Boolean(c) &&
            !/\b(?:apron|half-apron|jeans|pants|trousers|slacks|chinos|skirt|shorts|belt|shoes|boots|clogs|loafers|oxfords|sneakers|heels|sandals|flats|slippers|footwear|pockets)\b/i.test(
              c
            )
        );
      if (keptClauses.length === 1) {
        keptClauses[0] = keptClauses[0].replace(/^and\s+/i, '').trim();
      }
      if (keptClauses.length > 0) {
        effectiveWardrobe = keptClauses.join(', ');
      }
    }

    const fmtBox = (b: [number, number, number, number] | null | undefined): string =>
      b
        ? ` inside [horizontal ${Math.round(b[0] * 100)}%-${Math.round(b[2] * 100)}%, vertical ${Math.round(b[1] * 100)}%-${Math.round(b[3] * 100)}%]`
        : '';
    const isHeavilyOccluded =
      params.visibleFraction !== undefined && params.visibleFraction < 0.72 && Boolean(params.visibleBoxCoords);
    const activeCoords = isHeavilyOccluded ? params.visibleBoxCoords! : params.boxCoords;
    const boxPhrase = fmtBox(activeCoords);
    const scopePrefix = params.isSubframeCropped
      ? `image_1 is a cropped frame around the ${colorUpper} placeholder.`
      : `image_1 is the scene canvas.`;

    const orientationLine = /never look(?:ing)?\s+(?:directly\s+)?into the camera lens/i.test(params.facingDesc)
      ? `Orientation & eyeline: ${params.facingDesc}.`
      : `Orientation & eyeline: ${params.facingDesc} (never look into the camera lens).`;
    const poseNotes: string[] = [
      `Posture: ${params.posture}.`,
      orientationLine,
    ];
    if (params.heldPropSpecs.length > 0) {
      poseNotes.push(`Held prop: ${params.heldPropSpecs.join('; ')}.`);
    } else if (!isTightUpperBodyFraming) {
      if (params.selfIsSeated) {
        poseNotes.push(
          `Empty hands: rest forearms and hands naturally with gravity on chair armrests, lap, or table surface (never hovering in mid-air).`
        );
      } else {
        poseNotes.push(`Empty hands: match the ${colorUpper} figure's exact arm and hand pose.`);
      }
    }
    if (params.isBackTurned) {
      poseNotes.push(`Rear view: match the back view panel of ${charRefSlot}; keep front chest/shirt hidden.`);
    }
    if (params.charCondition) {
      poseNotes.push(
        params.conditionOccludedByAngle
          ? `Condition: ${params.charCondition} (keep occluded far-side markings hidden).`
          : `Authoritative condition/dressing: ${params.charCondition}.`
      );
    }
    if (params.hasHeadphonesOnHead) {
      poseNotes.push(`Keep headphones/headset worn on the head covering both ears.`);
    }
    if (isHeadShouldersCloseUp) {
      poseNotes.push(
        `TIGHT CLOSE-UP LOCK: image_1 frames ONLY the head, neck, and upper shoulders/collar — match this exact tight close-up crop at the bottom edge without zooming out or shrinking the subject.`
      );
    } else if (isChestUpMcu) {
      poseNotes.push(
        `MEDIUM CLOSE-UP LOCK: image_1 frames ONLY from the chest/mid-torso up — match this exact medium close-up crop at the bottom edge without zooming out or shrinking the subject.`
      );
    } else if (params.isBottomCropped) {
      poseNotes.push(
        `BOTTOM-EDGE CROP LOCK: the ${colorUpper} figure extends directly off the bottom frame edge (100%) — preserve this exact crop and scale without shrinking the subject to fit their full body inside the frame.`
      );
    } else if (params.isHeadOccluded && params.visibleBoxCoords) {
      poseNotes.push(
        `HEAVY FOREGROUND OCCLUSION LOCK: ${params.resolvedId}'s head and upper torso are hidden behind foreground furniture/walls in image_1 — replace ONLY the tiny visible ${colorUpper} limb/clothing fragment${boxPhrase}, and NEVER paint a face, head, or torso on top of the foreground wall/furniture.`
      );
    } else if (isHeavilyOccluded && params.visibleBoxCoords) {
      poseNotes.push(
        `FOREGROUND OCCLUSION LOCK: Only the visible ${colorUpper} portion${boxPhrase} is unoccluded in image_1; the lower body is hidden behind foreground furniture (podium, bench, or desk). Keep ALL foreground furniture at its exact size, height, and position in front of ${params.resolvedId} — NEVER shrink or remove the podium/bench/desk and NEVER draw ${params.resolvedId}'s torso, arms, or legs in front of it.`
      );
    } else if (params.isLowerBodyOccluded) {
      poseNotes.push(`Keep lower legs/feet occluded behind foreground furniture as in image_1.`);
    }

    const preserveParts: string[] = [
      params.isHeadOccluded
        ? `Match the exact scale and position of the visible ${colorUpper} fragment${boxPhrase} without enlarging, shifting, or painting over foreground furniture/walls.`
        : `Match the exact head-top height, scale, and silhouette footprint of the ${colorUpper} figure${boxPhrase} without enlarging or shifting ${params.resolvedId}.`,
      `Do NOT paste reference-sheet panel borders, grey studio background, or text labels.`,
      `Keep all other colored placeholders, already-rendered people, furniture, props, lighting${params.lightingSummary ? ` (${params.lightingSummary})` : ''}, and camera framing in image_1 completely unchanged.`,
    ];
    if (params.blenderMeta?.camera_backdrop?.has_window === false) {
      preserveParts.push(`Keep background walls solid and windowless as shown in image_1.`);
    }
    if (params.extraRefKind && params.extraRefIndex) {
      const refRole =
        params.extraRefKind === 'cutback'
          ? `Match room exposure, lighting Kelvin, and wall finish from image_${params.extraRefIndex}.`
          : params.extraRefKind === 'char_lighting'
            ? `Match facial key-light exposure and skin-tone Kelvin from image_${params.extraRefIndex} ONLY (do not copy its pose or framing).`
            : `Match material palette and lighting mood from image_${params.extraRefIndex}.`;
      preserveParts.push(refRole);
    }

    const charOpening =
      !params.isBackTurned && !params.isHeadOccluded
        ? `${scopePrefix} Replace ONLY the solid ${colorUpper} placeholder figure${boxPhrase} with one complete photorealistic person representing ${params.resolvedId} (head, face, hair, and visible body). Use ${params.resolvedId}'s exact face, head, hair, and skin tone from the close-up portrait (right panel of ${charRefSlot}) combined with the wardrobe (${effectiveWardrobe}) from the front body panel (left panel of ${charRefSlot}) — ALWAYS render ${params.resolvedId}'s complete head and face above the collar (NEVER leave ${params.resolvedId} headless like the left wardrobe panel of ${charRefSlot}).`
        : `${scopePrefix} Replace ONLY the solid ${colorUpper} placeholder figure${boxPhrase} with one photorealistic person representing ${params.resolvedId}, using facial identity, hair, and wardrobe (${effectiveWardrobe}) from ${charRefSlot}.`;
    const sections = [
      charOpening,
      poseNotes.join(' '),
      preserveParts.join(' '),
    ];
    if (params.repairNote) sections.push(params.repairNote);
    return sections.join('\n\n');
  }

  /**
   * Checks whether a 2D normalized bounding box `[x1, y1, x2, y2]` at camera depth `zLocal`
   * is heavily occluded behind any closer character in `charactersInFrame`.
   */
  public static isPropOccludedByCharacter(
    propBox2d: [number, number, number, number],
    propZLocal: number,
    charactersInFrame?: any[]
  ): boolean {
    if (!Array.isArray(charactersInFrame) || charactersInFrame.length === 0) {
      return false;
    }
    const [px1, py1, px2, py2] = propBox2d;
    const propArea = Math.max(1e-6, (px2 - px1) * (py2 - py1));
    const uCenter = 0.5 * (px1 + px2);
    const vCenter = 0.5 * (py1 + py2);

    for (const c of charactersInFrame) {
      const charZ = typeof c?.z_local === 'number' ? c.z_local : null;
      // In camera local coordinates, z_local is negative in front of the camera.
      // A character is closer to the camera than the prop when charZ > propZLocal + 0.04.
      if (charZ === null || charZ <= propZLocal + 0.04) continue;
      const cbox = c?.box_2d;
      if (!Array.isArray(cbox) || cbox.length !== 4) continue;

      const [cx1, cy1, cx2, cy2] = cbox;
      // Narrow the character's full-body 2D box by 28% on each side (inner 44% core spine) so
      // outstretched arms/elbows or side-profile nose/chin/foot protrusions (e.g. shot_041)
      // do not falsely cull visible background props beside the character's waist/chest.
      // Pixel-exact occlusion against the character's actual silhouette is then verified in id_pass.png.
      const charW = Math.max(0, cx2 - cx1);
      const torsoX1 = cx1 + 0.28 * charW;
      const torsoX2 = cx2 - 0.28 * charW;

      const ix1 = Math.max(px1, torsoX1);
      const iy1 = Math.max(py1, cy1);
      const ix2 = Math.min(px2, torsoX2);
      const iy2 = Math.min(py2, cy2);
      if (ix2 > ix1 && iy2 > iy1) {
        const overlapArea = (ix2 - ix1) * (iy2 - iy1);
        const centerInsideTorso =
          uCenter >= torsoX1 &&
          uCenter <= torsoX2 &&
          vCenter >= cy1 + 0.04 &&
          vCenter <= cy2;
        if (overlapArea / propArea > 0.55 || centerInsideTorso) {
          return true;
        }
      }
    }
    return false;
  }

  /**
   * Projects known 3D world coordinates of props into the shot camera's 2D normalized frustum
   * (`[0, 1] x [0, 1]`), culling props behind the camera, outside the frame, or occluded
   * behind closer characters in `blenderMeta.characters_in_frame`.
   */
  public static computePropsInFrameFromCamera(
    blenderMeta?: any,
    propWorldLocations?: Record<string, [number, number, number]>
  ): Array<{
    prop_id: string;
    screen_side: string;
    z_local: number;
    box_2d: [number, number, number, number];
    bottom_crop_fraction?: number;
    world_location: [number, number, number];
  }> {
    const cam = blenderMeta?.camera;
    const locations = propWorldLocations || blenderMeta?.prop_world_locations;
    const hasRad = Array.isArray(cam?.rotation_euler_rad) && cam.rotation_euler_rad.length >= 3;
    const hasDeg = Array.isArray(cam?.rotation_euler) && cam.rotation_euler.length >= 3;
    if (
      !cam ||
      !Array.isArray(cam.location) ||
      cam.location.length < 3 ||
      (!hasRad && !hasDeg) ||
      !locations ||
      typeof locations !== 'object'
    ) {
      return [];
    }

    const [camX, camY, camZ] = cam.location.map(Number);
    const [rx, ry, rz] = hasRad
      ? cam.rotation_euler_rad.map(Number)
      : cam.rotation_euler.map((d: any) => (Number(d) * Math.PI) / 180.0);
    const lensMm = Number(cam.focal_length_mm) || Number(cam.lens_mm) || 35.0;
    const sensorWidth = Number(cam.sensor_width_mm) || 36.0;
    const aspect = 16.0 / 9.0;

    const cx = Math.cos(rx), sx = Math.sin(rx);
    const cy = Math.cos(ry), sy = Math.sin(ry);
    const cz = Math.cos(rz), sz = Math.sin(rz);

    // Blender XYZ Euler (R = Rz * Ry * Rx) camera basis column vectors in world space
    const right: [number, number, number] = [
      cz * cy,
      sz * cy,
      -sy,
    ];
    const up: [number, number, number] = [
      cz * sy * sx - sz * cx,
      sz * sy * sx + cz * cx,
      cy * sx,
    ];
    const back: [number, number, number] = [
      cz * sy * cx + sz * sx,
      sz * sy * cx - cz * sx,
      cy * cx,
    ];

    const worldToCam = (wx: number, wy: number, wz: number): [number, number, number] => {
      const dx = wx - camX;
      const dy = wy - camY;
      const dz = wz - camZ;
      return [
        dx * right[0] + dy * right[1] + dz * right[2],
        dx * up[0] + dy * up[1] + dz * up[2],
        dx * back[0] + dy * back[1] + dz * back[2],
      ];
    };

    const results: Array<{
      prop_id: string;
      screen_side: string;
      z_local: number;
      box_2d: [number, number, number, number];
      bottom_crop_fraction?: number;
      world_location: [number, number, number];
    }> = [];

    const charactersInFrame = Array.isArray(blenderMeta?.characters_in_frame)
      ? blenderMeta.characters_in_frame
      : [];

    for (const [rawPropId, coords] of Object.entries(locations)) {
      if (!Array.isArray(coords) || coords.length < 3) continue;
      const [wx, wy, wz] = coords.map(Number);
      const [cxCam, cyCam, czCam] = worldToCam(wx, wy, wz);
      if (czCam >= -0.08) continue; // Behind or on camera near plane

      // Project a realistic tabletop prop bounding volume (~15cm width, ~21-23cm height).
      // When wz > 0.95 (e.g. a camera look-at center near the upper-mid section of a tabletop prop
      // on a ~0.88m table/sideboard), bound [-0.145m, +0.085m] around wz; when wz <= 0.95
      // (a tabletop base resting point), bound [0.0m, +0.21m] above wz.
      const halfExtentXY = 0.075;
      const dzMin = wz > 0.95 ? -0.145 : 0.0;
      const dzMax = wz > 0.95 ? 0.085 : 0.21;
      const us: number[] = [];
      const vs: number[] = [];

      for (const ox of [-halfExtentXY, halfExtentXY]) {
        for (const oy of [-halfExtentXY, halfExtentXY]) {
          for (const oz of [dzMin, dzMax]) {
            const [px, py, pz] = worldToCam(wx + ox, wy + oy, wz + oz);
            if (pz >= -0.05) continue;
            const halfW = (sensorWidth / (2.0 * lensMm)) * -pz;
            const halfH = halfW / aspect;
            us.push(0.5 + px / (2.0 * halfW));
            vs.push(0.5 - py / (2.0 * halfH));
          }
        }
      }

      if (us.length === 0) continue;
      const uMinRaw = Math.min(...us);
      const uMaxRaw = Math.max(...us);
      const vMinRaw = Math.min(...vs);
      const vMaxRaw = Math.max(...vs);

      // Must intersect the camera frustum with meaningful margin
      if (uMaxRaw < 0.02 || uMinRaw > 0.98 || vMaxRaw < 0.02 || vMinRaw > 0.98) {
        continue;
      }

      const x1 = Number(Math.max(0.0, Math.min(1.0, uMinRaw)).toFixed(4));
      const y1 = Number(Math.max(0.0, Math.min(1.0, vMinRaw)).toFixed(4));
      const x2 = Number(Math.max(0.0, Math.min(1.0, uMaxRaw)).toFixed(4));
      const y2 = Number(Math.max(0.0, Math.min(1.0, vMaxRaw)).toFixed(4));
      if (x2 - x1 < 0.015 || y2 - y1 < 0.015) continue;

      const box2d: [number, number, number, number] = [x1, y1, x2, y2];
      if (this.isPropOccludedByCharacter(box2d, czCam, charactersInFrame)) {
        continue;
      }

      const vSpanRaw = Math.max(1e-6, vMaxRaw - vMinRaw);
      const bottomCropFraction = Number(Math.max(0.0, (vMaxRaw - 1.0) / vSpanRaw).toFixed(3));

      const uCenter = 0.5 * (x1 + x2);
      const screenSide = uCenter < 0.4 ? 'left' : uCenter > 0.6 ? 'right' : 'center';

      results.push({
        prop_id: rawPropId.trim().toUpperCase(),
        screen_side: screenSide,
        z_local: Number(czCam.toFixed(4)),
        box_2d: box2d,
        bottom_crop_fraction: bottomCropFraction,
        world_location: [wx, wy, wz],
      });
    }

    return results;
  }

  /**
   * Resolves all hero props from `propReferences` that are visible in the current shot.
   * When 3D camera frustum data (`props_in_frame` or `camera` + `propWorldLocations`) is available,
   * strictly filters props with known 3D positions to those actually inside the camera frustum
   * and not occluded behind characters, preventing off-camera or character-occluded props from
   * being hallucinated onto empty surfaces.
   */
  public static resolveRelevantPropsForShot(
    shot?: MovieShot | DirectorShot,
    scene?: MovieScene | DirectorScene,
    sequence?: MovieSequence | DirectorSequence,
    blenderMeta?: any,
    propReferences?: Map<string, Buffer>,
    propWorldLocations?: Record<string, [number, number, number]>
  ): ResolvedPropReference[] {
    const explicitPropsInFrame: any[] = Array.isArray(blenderMeta?.props_in_frame) ? blenderMeta.props_in_frame : [];
    const sequenceProps: Array<{
      id: string;
      prompt?: string;
      visual_description?: string;
      role?: string;
      hero?: boolean;
      clue?: boolean;
      aliases?: string[];
    }> = ((sequence as any)?.props as any[]) || [];

    const has3DSetMeshPropsInFrame =
      Boolean(shot) &&
      explicitPropsInFrame.some(p => p?.prop_id && p?.object_name && !/^Prop_/i.test(String(p.object_name))) &&
      sequenceProps.length > 0;

    if ((!propReferences || propReferences.size === 0) && !has3DSetMeshPropsInFrame) {
      return [];
    }

    // Master location reference (!shot) must NOT attach close-up prop reference sheets unless
    // explicit props_in_frame metadata was provided, as attaching close-up prop references to
    // wide architectural room renders causes diffusion models to composite giant bottles/decanters.
    if (!shot && explicitPropsInFrame.length === 0) {
      return [];
    }

    const propInfoMap = new Map<
      string,
      {
        id: string;
        buffer: Buffer;
        prompt?: string;
        phrase: string;
        tokens: string[];
        meshAliases: string[];
        isHeldOrPersonalProp: boolean;
      }
    >();

    for (const [rawId, buffer] of (propReferences ?? new Map<string, Buffer>()).entries()) {
      if (!Buffer.isBuffer(buffer)) continue;
      const id = rawId.trim();
      const seqProp = sequenceProps.find(p => p.id?.toUpperCase() === id.toUpperCase());
      const cleanPhrase = id
        .toLowerCase()
        .replace(/^(prop_|hero_prop_|hero_)/i, '')
        .replace(/_/g, ' ')
        .trim();
      const tokens = cleanPhrase.split(/\s+/).filter(w => w.length >= 4);

      const meshAliases: string[] = [
        cleanPhrase.replace(/\s+/g, ''),
        ...tokens,
        ...(Array.isArray(seqProp?.aliases)
          ? seqProp!.aliases.map(a => String(a).toLowerCase().replace(/\s+/g, ''))
          : []),
      ];

      const roleLower = String(seqProp?.role || '').toLowerCase();
      const isHeldInWorldState =
        Array.isArray((scene as any)?.world_states) &&
        (scene as any).world_states.some(
          (ws: any) =>
            Array.isArray(ws?.characters) &&
            ws.characters.some(
              (c: any) =>
                Array.isArray(c?.props_held) &&
                c.props_held.some((pid: any) => String(pid || '').toUpperCase() === id.toUpperCase())
            )
        );
      const isHeldOrPersonalProp =
        roleLower === 'personal' ||
        roleLower === 'handheld' ||
        roleLower === 'pocket' ||
        Boolean(isHeldInWorldState);

      propInfoMap.set(id.toUpperCase(), {
        id,
        buffer,
        prompt: seqProp?.prompt || seqProp?.visual_description,
        phrase: cleanPhrase,
        tokens,
        meshAliases,
        isHeldOrPersonalProp,
      });
    }

    const canonicalizePropId = (rawKey: string): string =>
      rawKey.trim().toUpperCase().replace(/^(PROP_|HERO_PROP_|HERO_)/, '');

    // Also register any 3D set props present in `explicitPropsInFrame` that have a sequence definition
    // even if no 2D studio reference sheet was generated for them (since 3D set meshes take precedence).
    for (const p of explicitPropsInFrame) {
      if (!p?.prop_id || !p?.object_name || /^Prop_/i.test(String(p.object_name))) continue;
      const cleanId = canonicalizePropId(String(p.prop_id));
      if (propInfoMap.has(cleanId)) continue;
      const seqProp = sequenceProps.find(sp => canonicalizePropId(String(sp?.id || '')) === cleanId);
      if (!seqProp) continue;
      const cleanPhrase = cleanId.toLowerCase().replace(/_/g, ' ').trim();
      const tokens = cleanPhrase.split(/\s+/).filter(w => w.length >= 4);
      const roleLower = String(seqProp.role || '').toLowerCase();
      propInfoMap.set(cleanId, {
        id: seqProp.id || cleanId,
        buffer: Buffer.alloc(0),
        prompt: seqProp.prompt || seqProp.visual_description,
        phrase: cleanPhrase,
        tokens,
        meshAliases: [cleanPhrase.replace(/\s+/g, ''), ...tokens],
        isHeldOrPersonalProp: roleLower === 'personal' || roleLower === 'handheld' || roleLower === 'pocket',
      });
    }

    const worldLocs: Record<string, [number, number, number]> = {
      ...(blenderMeta?.prop_world_locations || {}),
      ...(propWorldLocations || {}),
    };
    const known3DPropIds = new Set<string>();
    for (const key of Object.keys(worldLocs)) {
      known3DPropIds.add(canonicalizePropId(key));
    }
    for (const p of explicitPropsInFrame) {
      if (p?.prop_id) known3DPropIds.add(canonicalizePropId(String(p.prop_id)));
    }

    // Use computed 3D camera frustum projection only as a fallback when Blender's explicit
    // per-frame `props_in_frame` list is not present in metadata.json.
    const computedFrustumProps =
      explicitPropsInFrame.length === 0
        ? this.computePropsInFrameFromCamera(blenderMeta, worldLocs)
        : [];
    const has3DCameraFrustum =
      Array.isArray(blenderMeta?.props_in_frame) ||
      Boolean(
        blenderMeta?.camera &&
          Array.isArray(blenderMeta.camera.location) &&
          (Array.isArray(blenderMeta.camera.rotation_euler_rad) ||
            Array.isArray(blenderMeta.camera.rotation_euler)) &&
          known3DPropIds.size > 0
      );

    const visible3DMap = new Map<
      string,
      {
        screenSide?: string;
        box2d?: [number, number, number, number];
        zLocal?: number;
        bottomCropFraction?: number;
        hasSetMesh?: boolean;
      }
    >();

    const charactersInFrame: any[] = Array.isArray(blenderMeta?.characters_in_frame)
      ? blenderMeta.characters_in_frame
      : [];

    for (const p of computedFrustumProps) {
      visible3DMap.set(canonicalizePropId(p.prop_id), {
        screenSide: p.screen_side,
        box2d: p.box_2d,
        zLocal: p.z_local,
        bottomCropFraction: p.bottom_crop_fraction,
        hasSetMesh: false,
      });
    }

    for (const p of explicitPropsInFrame) {
      if (!p?.prop_id) continue;
      const cleanId = canonicalizePropId(String(p.prop_id));
      const box2d: [number, number, number, number] | undefined =
        Array.isArray(p.box_2d) && p.box_2d.length === 4
          ? [Number(p.box_2d[0]), Number(p.box_2d[1]), Number(p.box_2d[2]), Number(p.box_2d[3])]
          : visible3DMap.get(cleanId)?.box2d;
      const zLocal = typeof p.z_local === 'number' ? p.z_local : visible3DMap.get(cleanId)?.zLocal;
      const bottomCropFraction =
        typeof p.bottom_crop_fraction === 'number'
          ? p.bottom_crop_fraction
          : visible3DMap.get(cleanId)?.bottomCropFraction;
      const hasSetMesh = Boolean(p.object_name) || Boolean(visible3DMap.get(cleanId)?.hasSetMesh);

      if (box2d && typeof zLocal === 'number' && this.isPropOccludedByCharacter(box2d, zLocal, charactersInFrame)) {
        visible3DMap.delete(cleanId);
        continue;
      }

      visible3DMap.set(cleanId, {
        screenSide: p.screen_side || visible3DMap.get(cleanId)?.screenSide,
        box2d,
        zLocal,
        bottomCropFraction,
        hasSetMesh,
      });
    }

    const shotTypeUpper = String(shot?.shot_type || (shot as any)?.camera?.composition || '').toUpperCase();
    const isWideShot = ['WS', 'MWS', 'EWS', 'ESTABLISHING', 'MASTER', 'WIDE'].includes(shotTypeUpper);
    const subjectCleanKey = shot?.subject ? canonicalizePropId(String(shot.subject)) : '';
    const isSubjectKnownProp = Boolean(
      subjectCleanKey &&
        Array.from(propInfoMap.values()).some(p => canonicalizePropId(p.id) === subjectCleanKey)
    );
    const isPropFocusShot = ['INSERT', 'CU', 'ECU'].includes(shotTypeUpper) && isSubjectKnownProp;

    const matched = new Map<string, ResolvedPropReference>();
    const addMatch = (
      propKeyOrId: string,
      opts?: {
        screenSide?: string;
        isPrimarySubject?: boolean;
        box2d?: [number, number, number, number];
        zLocal?: number;
        bottomCropFraction?: number;
        hasSetMesh?: boolean;
        bypassFrustumGate?: boolean;
      }
    ) => {
      const cleanKey = canonicalizePropId(propKeyOrId);
      const info =
        propInfoMap.get(propKeyOrId.trim().toUpperCase()) ||
        Array.from(propInfoMap.values()).find(p => canonicalizePropId(p.id) === cleanKey);
      if (!info) return;

      // On dedicated prop close-ups / inserts (e.g. INSERT on NOTEPAD or SPEAKERPHONE),
      // only attach the primary subject prop so adjacent secondary items are not inflated.
      if (isPropFocusShot && !opts?.isPrimarySubject && cleanKey !== subjectCleanKey) {
        return;
      }

      if (info.isHeldOrPersonalProp && !opts?.isPrimarySubject) {
        return;
      }

      // Gate against 3D camera frustum & character occlusion: when 3D camera frustum data is available,
      // any prop that is NOT physically visible and unoccluded in this camera's 3D frustum (visible3DMap)
      // must NOT be attached unless it is the shot's explicit primary subject/anchor.
      const frustumEntry = visible3DMap.get(cleanKey);
      if (has3DCameraFrustum && !opts?.bypassFrustumGate && !opts?.isPrimarySubject && !frustumEntry) {
        return;
      }

      // Geometric 3D frustum size gate: when a non-subject prop has a tiny projected 2D bounding box
      // in the camera frustum (height < 6% of frame and area < 0.4% of frame, such as small tabletop items
      // in an OTS/MS character shot), do not attach its close-up studio reference sheet.
      const effectiveBox2d = opts?.box2d || frustumEntry?.box2d;
      if (!opts?.isPrimarySubject && effectiveBox2d) {
        const boxW = Math.max(0, effectiveBox2d[2] - effectiveBox2d[0]);
        const boxH = Math.max(0, effectiveBox2d[3] - effectiveBox2d[1]);
        if (boxH < 0.06 && boxW * boxH < 0.004) {
          return;
        }
      }

      const existing = matched.get(info.id);
      if (existing) {
        if ((opts?.screenSide || frustumEntry?.screenSide) && !existing.screenSide) {
          existing.screenSide = opts?.screenSide || frustumEntry?.screenSide;
        }
        if ((opts?.box2d || frustumEntry?.box2d) && !existing.box2d) {
          existing.box2d = opts?.box2d || frustumEntry?.box2d;
        }
        if ((opts?.zLocal !== undefined || frustumEntry?.zLocal !== undefined) && existing.zLocal === undefined) {
          existing.zLocal = opts?.zLocal ?? frustumEntry?.zLocal;
        }
        if (
          (opts?.bottomCropFraction !== undefined || frustumEntry?.bottomCropFraction !== undefined) &&
          existing.bottomCropFraction === undefined
        ) {
          existing.bottomCropFraction = opts?.bottomCropFraction ?? frustumEntry?.bottomCropFraction;
        }
        if (opts?.hasSetMesh || frustumEntry?.hasSetMesh) {
          existing.hasSetMesh = true;
        }
        if (opts?.isPrimarySubject) existing.isPrimarySubject = true;
        return;
      }
      matched.set(info.id, {
        id: info.id,
        buffer: info.buffer,
        prompt: info.prompt,
        screenSide: opts?.screenSide || frustumEntry?.screenSide,
        isPrimarySubject: opts?.isPrimarySubject,
        box2d: opts?.box2d || frustumEntry?.box2d,
        zLocal: opts?.zLocal ?? frustumEntry?.zLocal,
        bottomCropFraction: opts?.bottomCropFraction ?? frustumEntry?.bottomCropFraction,
        hasSetMesh: Boolean(opts?.hasSetMesh ?? frustumEntry?.hasSetMesh),
      });
    };

    const matchPropsInText = (text: string, includePersonalProps = true): string[] => {
      if (!text) return [];
      const lower = text.toLowerCase();
      const wordsInText = lower.split(/[^a-z0-9]+/).filter(w => w.length >= 5);
      const hits: string[] = [];
      for (const info of propInfoMap.values()) {
        if (!includePersonalProps && info.isHeldOrPersonalProp) continue;
        if (info.phrase && lower.includes(info.phrase)) {
          hits.push(info.id);
          continue;
        }
        const headNoun = info.tokens[info.tokens.length - 1];
        if (headNoun && headNoun.length >= 6) {
          const re = new RegExp(`\\b${headNoun.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}s?\\b`, 'i');
          if (re.test(lower)) {
            hits.push(info.id);
            continue;
          }
          // Prefix/stem match for compound single-token prop IDs (e.g. CANDLESTICK <-> candle)
          if (
            info.tokens.length === 1 &&
            wordsInText.some(w => w.length >= 6 && (headNoun.startsWith(w) || w.startsWith(headNoun)))
          ) {
            hits.push(info.id);
            continue;
          }
        }
      }
      return hits;
    };

    // 1. 3D camera frustum detection (from render_markers.py `props_in_frame` and/or camera projection)
    for (const [cleanId, frustumEntry] of visible3DMap.entries()) {
      addMatch(cleanId, {
        screenSide: frustumEntry.screenSide,
        box2d: frustumEntry.box2d,
        zLocal: frustumEntry.zLocal,
        bottomCropFraction: frustumEntry.bottomCropFraction,
        hasSetMesh: frustumEntry.hasSetMesh,
        isPrimarySubject: Boolean(shot?.subject && canonicalizePropId(String(shot.subject)) === cleanId),
        bypassFrustumGate: true,
      });
    }

    // 2. Shot primary subject or blocking_anchor matching a prop ID
    if (shot?.subject) {
      addMatch(String(shot.subject), { isPrimarySubject: true, bypassFrustumGate: true });
    }
    if ((shot as any)?.blocking_anchor) {
      addMatch(String((shot as any).blocking_anchor), { isPrimarySubject: true, bypassFrustumGate: true });
    }

    // 3. 3D raycast backdrop features (`camera_backdrop.visible_features`)
    const visibleFeatures: string[] = Array.isArray(blenderMeta?.camera_backdrop?.visible_features)
      ? blenderMeta.camera_backdrop.visible_features
      : [];
    for (const feat of visibleFeatures) {
      const featClean = String(feat).toLowerCase().replace(/[^a-z0-9]/g, '');
      for (const info of propInfoMap.values()) {
        if (
          info.meshAliases.some(alias => {
            const cleanAlias = alias.replace(/[^a-z0-9]/g, '');
            return cleanAlias.length >= 5 && (featClean.includes(cleanAlias) || cleanAlias.includes(featClean));
          })
        ) {
          addMatch(info.id);
        }
      }
    }

    // 4. Direct text mentions in shot visual_details / dramatic_intent
    const shotText = `${shot?.visual_details || ''} ${(shot as any)?.dramatic_intent || ''}`;
    for (const hitId of matchPropsInText(shotText, !isWideShot)) {
      addMatch(hitId);
    }

    // 5. Co-located action-zone station props (fallback ONLY when 3D camera frustum is not available)
    if (!has3DCameraFrustum) {
      const activeStations = new Set<string>();
      const rawAnchor = String((shot as any)?.blocking_anchor || '').toLowerCase().trim();
      if (rawAnchor && !propInfoMap.has(rawAnchor.toUpperCase())) {
        const strippedAnchor = rawAnchor.replace(/_zone$|^zone_/, '').replace(/_/g, ' ').trim();
        if (strippedAnchor && !['room.center', 'room center', 'archway'].includes(strippedAnchor)) {
          activeStations.add(strippedAnchor);
        }
      }
      const sceneShots: any[] = Array.isArray((scene as any)?.shots) ? (scene as any).shots : [];
      const combinedContextLower = `${shotText} ${visibleFeatures.join(' ')}`.toLowerCase();
      for (const s of sceneShots) {
        const candidateStation = String(s?.blocking_anchor || '')
          .toLowerCase()
          .replace(/_zone$|^zone_/, '')
          .replace(/_/g, ' ')
          .trim();
        if (
          candidateStation &&
          !['room.center', 'room center', 'archway'].includes(candidateStation) &&
          new RegExp(`\\b${candidateStation.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(combinedContextLower)
        ) {
          activeStations.add(candidateStation);
        }
      }
      for (const feat of visibleFeatures) {
        const featTokens = String(feat)
          .toLowerCase()
          .replace(/_zone$|^zone_/, '')
          .replace(/_/g, ' ')
          .trim()
          .split(/\s+/)
          .filter(w => w.length >= 4);
        const headFeat = featTokens[featTokens.length - 1];
        if (headFeat && new RegExp(`\\b${headFeat.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(shotText)) {
          activeStations.add(headFeat);
        }
      }

      if (activeStations.size > 0) {
        // 5a. Check sibling shots in scene.shots that share the same blocking_anchor or station
        for (const s of sceneShots) {
          const sAnchor = String(s?.blocking_anchor || '').toLowerCase().replace(/_zone$|^zone_/, '').replace(/_/g, ' ').trim();
          const sText = `${s?.visual_details || ''}`.toLowerCase();
          const sharesStation = Array.from(activeStations).some(
            st => (sAnchor && sAnchor === st) || new RegExp(`\\b${st.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(sText)
          );
          if (!sharesStation) continue;
          const subjInfo = s?.subject ? propInfoMap.get(String(s.subject).toUpperCase()) : undefined;
          if (subjInfo && !subjInfo.isHeldOrPersonalProp) {
            addMatch(String(s.subject));
            for (const hitId of matchPropsInText(s?.visual_details || '', false)) {
              addMatch(hitId);
            }
          }
        }

        // 5b. Check location_prompt / standing_set_description clauses mentioning the station
        const locTexts: string[] = [];
        if (Array.isArray((sequence as any)?.locations)) {
          for (const loc of (sequence as any).locations) {
            if (loc?.location_prompt) locTexts.push(String(loc.location_prompt));
          }
        }
        if ((scene as any)?.standing_set_description) locTexts.push(String((scene as any).standing_set_description));
        if ((scene as any)?.synopsis) locTexts.push(String((scene as any).synopsis));

        const clauses = locTexts.join('. ').split(/[.;\n]+/);
        for (const clause of clauses) {
          const clauseLower = clause.toLowerCase();
          if (
            Array.from(activeStations).some(st =>
              new RegExp(`\\b${st.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(clauseLower)
            )
          ) {
            for (const hitId of matchPropsInText(clause, false)) {
              addMatch(hitId);
            }
          }
        }
      }
    }

    // 6. For wide room establishing shots without 3D frustum data, include stationary tabletop/room props
    const shotType = String((shot as any)?.shot_type || (shot as any)?.camera?.composition || '').toUpperCase();
    if (shot && !has3DCameraFrustum && ['WS', 'MWS', 'ESTABLISHING', 'MASTER'].includes(shotType)) {
      for (const info of propInfoMap.values()) {
        if (!info.isHeldOrPersonalProp) {
          addMatch(info.id);
        }
      }
    }

    // Sort: primary subject first, then stationary set props before personal/held props
    const results = Array.from(matched.values()).sort((a, b) => {
      if (a.isPrimarySubject && !b.isPrimarySubject) return -1;
      if (!a.isPrimarySubject && b.isPrimarySubject) return 1;
      const aHeld = propInfoMap.get(a.id.toUpperCase())?.isHeldOrPersonalProp ? 1 : 0;
      const bHeld = propInfoMap.get(b.id.toUpperCase())?.isHeldOrPersonalProp ? 1 : 0;
      return aHeld - bHeld;
    });

    const MAX_PROP_REFS = 4;
    return results.slice(0, MAX_PROP_REFS);
  }

  public resolveRelevantPropsForShot(
    shot?: MovieShot | DirectorShot,
    scene?: MovieScene | DirectorScene,
    sequence?: MovieSequence | DirectorSequence,
    blenderMeta?: any,
    propReferences?: Map<string, Buffer>,
    propWorldLocations?: Record<string, [number, number, number]>
  ): ResolvedPropReference[] {
    return MannequinEditor.resolveRelevantPropsForShot(
      shot,
      scene,
      sequence,
      blenderMeta,
      propReferences,
      propWorldLocations
    );
  }

  /**
   * Resolves relevant props for a shot, using 3D camera frustum ground truth when available
   * and delegating text/context matching to the LLM (`promptOptimizer.matchRelevantPropsWithLLM`)
   * when 3D frustum data is absent.
   */
  public async resolveRelevantPropsForShotWithLLM(
    shot?: MovieShot | DirectorShot,
    scene?: MovieScene | DirectorScene,
    sequence?: MovieSequence | DirectorSequence,
    blenderMeta?: any,
    propReferences?: Map<string, Buffer>,
    propWorldLocations?: Record<string, [number, number, number]>
  ): Promise<ResolvedPropReference[]> {
    const baseMatched = this.resolveRelevantPropsForShot(
      shot,
      scene,
      sequence,
      blenderMeta,
      propReferences,
      propWorldLocations
    );
    const hasExplicitFrustum =
      Array.isArray(blenderMeta?.props_in_frame) && blenderMeta.props_in_frame.length > 0;
    if (
      hasExplicitFrustum ||
      !shot ||
      !propReferences ||
      propReferences.size === 0 ||
      typeof (this.promptOptimizer as any)?.matchRelevantPropsWithLLM !== 'function'
    ) {
      return baseMatched;
    }
    const sequenceProps: Array<{ id: string; prompt?: string; visual_description?: string; role?: string }> =
      ((sequence as any)?.props as any[]) || [];
    const candidateProps = Array.from(propReferences.keys()).map(id => {
      const seqProp = sequenceProps.find(p => p.id?.toUpperCase() === id.trim().toUpperCase());
      return {
        id: id.trim(),
        description: seqProp?.prompt || seqProp?.visual_description,
        role: seqProp?.role,
      };
    });
    const visibleFeatures: string[] = Array.isArray(blenderMeta?.camera_backdrop?.visible_features)
      ? blenderMeta.camera_backdrop.visible_features
      : [];
    const shotContext = [
      shot.shot_type ? `Shot Type: ${shot.shot_type}` : '',
      shot.subject ? `Subject: ${shot.subject}` : '',
      (shot as any).blocking_anchor ? `Blocking Anchor: ${(shot as any).blocking_anchor}` : '',
      shot.visual_details ? `Visual Details: ${shot.visual_details}` : '',
      (shot as any).dramatic_intent ? `Dramatic Intent: ${(shot as any).dramatic_intent}` : '',
      visibleFeatures.length > 0 ? `Visible Backdrop Features: ${visibleFeatures.join(', ')}` : '',
    ]
      .filter(Boolean)
      .join('\n');
    const llmMatchedIds = await (this.promptOptimizer as any).matchRelevantPropsWithLLM(
      shotContext,
      candidateProps
    );
    if (!Array.isArray(llmMatchedIds) || llmMatchedIds.length === 0) {
      return baseMatched;
    }
    const existingIds = new Set(baseMatched.map(p => p.id.toUpperCase()));
    const combined = [...baseMatched];
    for (const rawId of llmMatchedIds) {
      const matchedKey = Array.from(propReferences.keys()).find(
        k => k.trim().toUpperCase() === String(rawId).trim().toUpperCase()
      );
      if (!matchedKey || existingIds.has(matchedKey.trim().toUpperCase())) continue;
      const buf = propReferences.get(matchedKey);
      if (!Buffer.isBuffer(buf)) continue;
      const seqProp = sequenceProps.find(p => p.id?.toUpperCase() === matchedKey.trim().toUpperCase());
      existingIds.add(matchedKey.trim().toUpperCase());
      combined.push({
        id: matchedKey.trim(),
        buffer: buf,
        prompt: seqProp?.prompt || seqProp?.visual_description,
        isPrimarySubject: Boolean(
          shot.subject && String(shot.subject).trim().toUpperCase() === matchedKey.trim().toUpperCase()
        ),
      });
    }
    return combined.slice(0, 4);
  }

  /**
   * Helper to invoke interactive step review when interactive mode or onStepReview is enabled.
   */
  private async reviewStep(
    stepIndex: number,
    stepTitle: string,
    imagePath: string,
    imageBuffer: Buffer,
    options?: ImageProviderOptions
  ): Promise<'accept' | 'retry' | 'abort'> {
    if (options?.onStepReview) {
      return await options.onStepReview({
        stepIndex,
        stepTitle,
        imagePath,
        imageBuffer,
      });
    }
    if (options?.interactive) {
      return await promptStepReview({
        stepIndex,
        stepTitle,
        imagePath,
        imageBuffer,
      });
    }
    return 'accept';
  }

  /**
   * Resolves a character ID in the cast list to the corresponding canonical character ID in the sequence.
   */
  private resolveCharacterId(castId: string, sequence: MovieSequence | DirectorSequence): string | null {
    const cleanWords = (s: string) => s.toLowerCase().replace(/[^a-z0-9\s_]/g, '').replace(/_/g, ' ').split(/\s+/).filter(Boolean);
    const castWords = cleanWords(castId);

    for (const char of sequence.characters) {
      const seqWords = cleanWords(char.id);
      const match = castWords.every(cw => seqWords.some(sw => sw.includes(cw) || cw.includes(sw)));
      if (match) return char.id;
    }
    return null;
  }

  /**
   * Tests whether a single pixel (r, g, b, a) matches the given mannequin
   * flat emission color signature from the ID pass.
   */
  private pixelMatchesIdColor(r: number, g: number, b: number, a: number, colorName: string): boolean {
    if (a < 50) return false; // Transparent/background pixel

    switch (colorName.toLowerCase()) {
      case 'red':
        return r > 150 && r > g + 80 && r > b + 80;
      case 'green':
        return g > 120 && g > r + 50 && g > b + 50;
      case 'blue':
        return b > 120 && b > r + 50 && b > g + 50;
      case 'yellow':
        return r > 150 && g > 150 && r > b + 80 && g > b + 80;
      case 'purple':
        return r > 100 && b > 100 && r > g + 50 && b > g + 50;
      case 'cyan':
        return g > 150 && b > 150 && g > r + 80 && b > r + 80;
      default:
        return false;
    }
  }

  /**
   * Shadow-tolerant hue check for mannequin colors in Cycles beauty renders (as opposed to flat
   * emission ID passes). Used to verify that an ID-pass silhouette isn't X-raying through an
   * opaque foreground wall or booth divider in the beauty plate.
   */
  private pixelMatchesShadedMannequinColor(r: number, g: number, b: number, a: number, colorName: string): boolean {
    if (a < 50) return false;

    switch (colorName.toLowerCase()) {
      case 'red':
        return (
          (r > 40 && r > g * 1.45 && r > b * 1.45 && r - Math.max(g, b) >= 20) ||
          (r >= 175 && r - Math.max(g, b) >= 28)
        );
      case 'green':
        return (
          (g > 35 && g > r * 1.35 && g > b * 1.35 && g - Math.max(r, b) >= 15) ||
          (g >= 175 && g - Math.max(r, b) >= 22)
        );
      case 'blue':
        return (
          (b > 35 && b > r * 1.35 && b > g * 1.35 && b - Math.max(r, g) >= 15) ||
          (b >= 175 && b - Math.max(r, g) >= 22)
        );
      case 'yellow':
        return (
          (r > 45 && g > 45 && r > b * 1.45 && g > b * 1.45 && Math.min(r, g) - b >= 20) ||
          (Math.min(r, g) >= 175 && Math.min(r, g) - b >= 28)
        );
      case 'purple':
        return (
          (r > 35 && b > 35 && r > g * 1.35 && b > g * 1.35 && Math.min(r, b) - g >= 15) ||
          (Math.min(r, b) >= 175 && Math.min(r, b) - g >= 22)
        );
      case 'cyan':
        return (
          (g > 35 && b > 35 && g > r * 1.35 && b > r * 1.35 && Math.min(g, b) - r >= 15) ||
          (Math.min(g, b) >= 175 && Math.min(g, b) - r >= 22)
        );
      default:
        return false;
    }
  }

  /**
   * Checks whether a mannequin color is visible in the ID pass image by
   * counting pixels that match the flat emission color signature across the full image,
   * and returns the tight normalized 2D bounding box of matching pixels when image dimensions >= 64x64.
   * When `beautyImage` is also supplied for real-sized frames (>= 64x64), cross-checks pixels
   * inside the ID mask against `beautyImage` so X-rayed ID silhouettes behind solid walls/dividers
   * are culled as occluded.
   */
  private async getMannequinIdPassBounds(
    idPassImage: Buffer,
    colorName: string,
    beautyImage?: Buffer
  ): Promise<{ visible: boolean; matchCount: number; box2d?: [number, number, number, number]; occludedInBeauty?: boolean }> {
    try {
      const img = await loadImage(idPassImage);
      const W = img.width;
      const H = img.height;
      const canvas = createCanvas(W, H);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(img, 0, 0);

      const imageData = ctx.getImageData(0, 0, W, H);
      const pixels = imageData.data; // RGBA flat array

      let matchCount = 0;
      const MIN_MATCHING_PIXELS = 50;
      let minX = W;
      let minY = H;
      let maxX = -1;
      let maxY = -1;

      for (let y = 0; y < H; y++) {
        const rowOff = y * W * 4;
        for (let x = 0; x < W; x++) {
          const idx = rowOff + x * 4;
          if (this.pixelMatchesIdColor(pixels[idx], pixels[idx + 1], pixels[idx + 2], pixels[idx + 3], colorName)) {
            matchCount++;
            if (x < minX) minX = x;
            if (x > maxX) maxX = x;
            if (y < minY) minY = y;
            if (y > maxY) maxY = y;
          }
        }
      }

      if (matchCount < MIN_MATCHING_PIXELS) {
        return { visible: false, matchCount };
      }

      if (beautyImage && W >= 64 && H >= 64) {
        try {
          const beautyImg = await loadImage(beautyImage);
          const bCanvas = createCanvas(W, H);
          const bCtx = bCanvas.getContext('2d');
          bCtx.drawImage(beautyImg, 0, 0, W, H);
          const bPixels = bCtx.getImageData(0, 0, W, H).data;

          let beautyMatchCount = 0;
          for (let y = minY; y <= maxY; y++) {
            const rowOff = y * W * 4;
            for (let x = minX; x <= maxX; x++) {
              const idx = rowOff + x * 4;
              if (!this.pixelMatchesIdColor(pixels[idx], pixels[idx + 1], pixels[idx + 2], pixels[idx + 3], colorName)) {
                continue;
              }
              if (this.pixelMatchesShadedMannequinColor(bPixels[idx], bPixels[idx + 1], bPixels[idx + 2], bPixels[idx + 3], colorName)) {
                beautyMatchCount++;
                if (beautyMatchCount >= MIN_MATCHING_PIXELS) break;
              }
            }
            if (beautyMatchCount >= MIN_MATCHING_PIXELS) break;
          }

          if (beautyMatchCount < MIN_MATCHING_PIXELS) {
            return { visible: false, matchCount: beautyMatchCount, occludedInBeauty: true };
          }
        } catch {
          // Non-decodable/mock beauty buffer — keep ID pass visibility result
        }
      }

      if (W >= 64 && H >= 64 && maxX >= minX && maxY >= minY) {
        return {
          visible: true,
          matchCount,
          box2d: [
            Number((minX / W).toFixed(4)),
            Number((minY / H).toFixed(4)),
            Number(((maxX + 1) / W).toFixed(4)),
            Number(((maxY + 1) / H).toFixed(4)),
          ],
        };
      }

      return { visible: true, matchCount };
    } catch {
      // Fallback: if decoding fails, assume visible to avoid false culling
      return { visible: true, matchCount: 50 };
    }
  }

  private async isMannequinColorVisibleInIdPass(idPassImage: Buffer, colorName: string): Promise<boolean> {
    const res = await this.getMannequinIdPassBounds(idPassImage, colorName);
    return res.visible;
  }

  /**
   * Crops a canonical scene lighting anchor PNG to a tight head-and-upper-shoulders swatch around
   * its target mannequin using id_pass bounds, preventing wide room framing or tabletop props from
   * leaking into tight MCU/CU generation while returning null gracefully for non-PNG mock buffers.
   */
  private async cropLightingAnchorToSubjectSwatch(anchor?: LightingAnchor): Promise<Buffer | null> {
    if (!Buffer.isBuffer(anchor?.styledBuffer) || !Buffer.isBuffer(anchor?.idPassBuffer)) {
      return null;
    }
    try {
      const styledImg = await loadImage(anchor.styledBuffer);
      const W = styledImg.width;
      const H = styledImg.height;
      if (W < 64 || H < 64) return null;

      let boundsBox: [number, number, number, number] | undefined;
      const candidateColors = anchor.mannequinColor
        ? [anchor.mannequinColor]
        : ['green', 'red', 'blue', 'yellow', 'purple', 'cyan'];
      for (const col of candidateColors) {
        const res = await this.getMannequinIdPassBounds(anchor.idPassBuffer, col);
        if (res.visible && res.box2d) {
          boundsBox = res.box2d;
          break;
        }
      }
      if (!boundsBox) return null;

      const [x1, y1, x2, y2] = boundsBox;
      const boxW = x2 - x1;
      const boxH = y2 - y1;
      if (boxW <= 0.02 || boxH <= 0.02) return null;

      const upperY2 = Math.min(y2, y1 + Math.max(boxH * 0.44, 0.25));
      const padX = boxW * 0.15;
      const padY = (upperY2 - y1) * 0.12;
      const sx1 = Math.max(0, x1 - padX);
      const sy1 = Math.max(0, y1 - padY);
      const sx2 = Math.min(1, x2 + padX);
      const sy2 = Math.min(1, upperY2 + padY);

      const px1 = Math.floor(sx1 * W);
      const py1 = Math.floor(sy1 * H);
      const sw = Math.max(1, Math.min(W - px1, Math.ceil((sx2 - sx1) * W)));
      const sh = Math.max(1, Math.min(H - py1, Math.ceil((sy2 - sy1) * H)));
      if (sw < 64 || sh < 64 || sw * sh >= W * H * 0.75) {
        return null;
      }

      const canvas = createCanvas(sw, sh);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(styledImg, px1, py1, sw, sh, 0, 0, sw, sh);
      return canvas.toBuffer('image/png');
    } catch {
      return null;
    }
  }

  /**
   * Filters narrative beat `props_held` entries so empty-handed 3D mannequins are never forced
   * to carry unmodeled phantom props: returns only props physically verified in Blender
   * `props_in_frame` (`verifiedShotProps`), suppressing unmodeled held props in both styling
   * prompts and Visual QA checks.
   */
  private filterUnmodeledHeldProps(
    propsHeld: string[],
    _shot: MovieShot | DirectorShot | undefined,
    verifiedShotProps: ResolvedPropReference[],
    _actorAction?: string
  ): string[] {
    if (!Array.isArray(propsHeld) || propsHeld.length === 0) return [];
    if (!Array.isArray(verifiedShotProps) || verifiedShotProps.length === 0) return [];

    return propsHeld.filter(pid => {
      const pidUpper = String(pid).trim().toUpperCase();
      if (!pidUpper) return false;
      return verifiedShotProps.some(p => p.id.toUpperCase() === pidUpper);
    });
  }

  /**
   * Builds camera-relative anatomical left/right guidance whenever character DNA, wardrobe, or
   * beat condition references an asymmetric side (e.g. "lower-left ribs"), preventing models from
   * mirroring injuries/tape onto the wrong screen side or painting far-side marks on visible profile.
   */
  private buildAnatomicalSideLockText(
    resolvedId: string,
    combinedText: string,
    isBackTurned: boolean,
    isSideProfile: boolean,
    isFacingLeft: boolean,
    isFacingRight: boolean,
    yawDeg?: number
  ): string {
    const match = /\b(?:lower-|upper-)?(left|right)\s+(?:ribs?|ribcage|flank|side|shoulder|arm|forearm|wrist|hand|cheek|eye|brow|temple|jaw|ear|collarbone|hip|thigh|leg|knee)\b/i.exec(
      combinedText
    );
    if (!match) return '';

    if (isBackTurned) {
      return `\n- ANATOMICAL LEFT/RIGHT CAMERA-RELATIVE LOCK (${resolvedId}): Viewed from behind (rear view), ${resolvedId}'s ANATOMICAL LEFT side is on the VIEWER'S LEFT (screen-left half of ${resolvedId}'s back/ribcage), and ${resolvedId}'s ANATOMICAL RIGHT side is on the VIEWER'S RIGHT. Keep any referenced asymmetrical rib bruising/tape strictly on ${resolvedId}'s true anatomical side — NEVER flip or mirror it onto the opposite side.`;
    }
    const isObliqueFrontSide = yawDeg !== undefined && Math.abs(yawDeg) < 78;
    if (isSideProfile && isFacingRight && !isObliqueFrontSide) {
      return `\n- ANATOMICAL LEFT/RIGHT CAMERA-RELATIVE LOCK (${resolvedId}): Because ${resolvedId} is in a 90° RIGHT-FACING SIDE PROFILE, the camera-facing side of ${resolvedId}'s body is ${resolvedId}'s ANATOMICAL RIGHT side, while ${resolvedId}'s ANATOMICAL LEFT side is on the FAR SIDE AWAY FROM CAMERA. If any portion of ${resolvedId}'s anatomical-left lower ribs remains visible along the far viewer-right edge of the torso in image_1, render anatomical-left bruising/tape ONLY there and NEVER relocate or paint it onto the camera-facing anatomical RIGHT ribs!`;
    }
    if (isSideProfile && isFacingLeft && !isObliqueFrontSide) {
      return `\n- ANATOMICAL LEFT/RIGHT CAMERA-RELATIVE LOCK (${resolvedId}): Because ${resolvedId} is in a 90° LEFT-FACING SIDE PROFILE, the camera-facing side of ${resolvedId}'s body is ${resolvedId}'s ANATOMICAL LEFT side, while ${resolvedId}'s ANATOMICAL RIGHT side is on the FAR SIDE AWAY FROM CAMERA. Render any anatomical-LEFT rib markings clearly on the camera-facing flank without moving them onto the anatomical right.`;
    }
    return `\n- ANATOMICAL LEFT/RIGHT CAMERA-RELATIVE LOCK (${resolvedId}): Because ${resolvedId}'s torso faces toward/3-4 toward the camera, ${resolvedId}'s ANATOMICAL LEFT side (such as lower-left ribs/left flank) appears on the VIEWER'S RIGHT (screen-right half of ${resolvedId}'s torso matching the front panel of image_2), and ${resolvedId}'s ANATOMICAL RIGHT side appears on the VIEWER'S LEFT. NEVER mirror anatomical-left ribs onto the viewer's left side of their torso!`;
  }

  /**
   * Returns true when lighting anchor and target character face opposite horizontal sides
   * (e.g. +25° vs -25°), so a cropped visual face swatch is omitted rather than inducing gaze flips.
   */
  public areYawsHorizontallyOpposed(anchorYaw?: number, targetYaw?: number): boolean {
    if (
      typeof anchorYaw !== 'number' ||
      !Number.isFinite(anchorYaw) ||
      typeof targetYaw !== 'number' ||
      !Number.isFinite(targetYaw)
    ) {
      return false;
    }
    if (Math.abs(anchorYaw) < 12 || Math.abs(anchorYaw) >= 110) return false;
    if (Math.abs(targetYaw) < 12 || Math.abs(targetYaw) >= 110) return false;
    return anchorYaw * targetYaw < 0;
  }

  /**
   * Adapts a beat-level body-dressing condition for camera angles where a front or single-side
   * dressing (such as front/lower-left rib tape) is occluded from behind or opposite side profile,
   * while keeping circumferential wraps (e.g. ELASTIC_WRAP) active in all views.
   */
  public resolveAngleAwareConditionText(
    charCondition: string | undefined,
    resolvedId: string,
    isBackTurned: boolean,
    isSideProfile: boolean,
    isFacingLeft: boolean,
    isFacingRight: boolean,
    yawDeg?: number
  ): { promptCondition: string; occludedByAngle: boolean } {
    const raw = String(charCondition || '').trim();
    if (!raw) return { promptCondition: '', occludedByAngle: false };
    if (
      /\b(?:GONE|bare\s+skin\s*\/\s*natural\s+bruising\s+ONLY)\b/i.test(raw) &&
      !/^Active body dressing:/i.test(raw)
    ) {
      return { promptCondition: raw, occludedByAngle: false };
    }

    const activePart = raw.split(/;\s*NO\b/i)[0] || raw;
    const isCircumferential =
      /\b(?:ELASTIC_WRAP|compression\s+bandage|chest\s+wrap)\b/i.test(activePart) ||
      /\bwrapped\b[^.;]{0,50}\b(?:around|encircling)\b[^.;]{0,40}\b(?:torso|ribcage|waist|chest)\b/i.test(
        activePart
      ) ||
      /\b(?:back|spine|lumbar|rear)\b/i.test(activePart);
    const isFrontOrRibDressing = /\b(?:ribs?|ribcage|chest|sternum|abdomen|flank)\b/i.test(activePart);
    if (!isFrontOrRibDressing || isCircumferential) {
      return { promptCondition: raw, occludedByAngle: false };
    }

    const mentionsLeft =
      /\b(?:lower-|upper-)?left\b/i.test(activePart) && !/\b(?:lower-|upper-)?right\b/i.test(activePart);
    const mentionsRight =
      /\b(?:lower-|upper-)?right\b/i.test(activePart) && !/\b(?:lower-|upper-)?left\b/i.test(activePart);
    const goneTailMatch = raw.match(/;\s*NO\b.*$/i);
    const goneTail = goneTailMatch ? goneTailMatch[0] : '';

    if (isBackTurned) {
      return {
        promptCondition: `${resolvedId}'s active front/lateral rib dressing is on the FRONT/LATERAL ribcage, OCCLUDED from this rear view — match Panel 2 ("Full Body Back") clean bare back/spine and NEVER paint front rib tape or bandages onto the visible back or lumbar spine${goneTail}`,
        occludedByAngle: true,
      };
    }

    const isHardRightProfile = isSideProfile && isFacingRight && (yawDeg === undefined || Math.abs(yawDeg) >= 78);
    const isHardLeftProfile = isSideProfile && isFacingLeft && (yawDeg === undefined || Math.abs(yawDeg) >= 78);
    if (mentionsLeft && isHardRightProfile) {
      return {
        promptCondition: `${resolvedId}'s anatomical lower-left rib dressing is on the FAR SIDE away from camera in this right-facing profile${yawDeg !== undefined ? ` (yaw ${yawDeg.toFixed(0)}°)` : ''} — keep the visible camera-facing anatomical RIGHT ribs/flank bare and NEVER paint left-rib tape onto the visible right flank${goneTail}`,
        occludedByAngle: true,
      };
    }
    if (mentionsRight && isHardLeftProfile) {
      return {
        promptCondition: `${resolvedId}'s anatomical lower-right rib dressing is on the FAR SIDE away from camera in this left-facing profile${yawDeg !== undefined ? ` (yaw ${yawDeg.toFixed(0)}°)` : ''} — keep the visible camera-facing anatomical LEFT ribs/flank bare and NEVER paint right-rib tape onto the visible left flank${goneTail}`,
        occludedByAngle: true,
      };
    }

    return { promptCondition: raw, occludedByAngle: false };
  }

  private getEffectiveEntryCondition(
    beatWorldState: any,
    charId: string,
    entry?: any
  ): string | undefined {
    const resolved = (entry as any)?._resolvedAngleCondition;
    if (typeof resolved === 'string' && resolved.trim().length > 0) {
      return resolved;
    }
    const st = this.findBeatActorState(beatWorldState, charId);
    return st?.condition ? String(st.condition).trim() : undefined;
  }

  /**
   * Erases a headless border-clipped mannequin sliver (e.g. an off-axis character's elbow/shoulder
   * clipping the extreme left or right 1-6% edge of a single-subject shot) from `imageBuffer`
   * by extending the clean adjacent horizontal background/wall/furniture scanlines across the sliver.
   */
  private async eraseEdgeClippedMannequinSliver(
    imageBuffer: Buffer,
    idPassImage: Buffer | null,
    colorName: string,
    sliverBox2d: [number, number, number, number]
  ): Promise<Buffer> {
    try {
      const beautyImg = await loadImage(imageBuffer);
      const W = beautyImg.width;
      const H = beautyImg.height;
      if (W < 64 || H < 64) return imageBuffer;

      const canvas = createCanvas(W, H);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(beautyImg, 0, 0);
      const imgData = ctx.getImageData(0, 0, W, H);
      const pixels = imgData.data;

      let idPixels: Uint8ClampedArray | null = null;
      if (idPassImage) {
        try {
          const idImg = await loadImage(idPassImage);
          const idCanvas = createCanvas(W, H);
          const idCtx = idCanvas.getContext('2d');
          idCtx.drawImage(idImg, 0, 0, W, H);
          idPixels = idCtx.getImageData(0, 0, W, H).data;
        } catch {
          idPixels = null;
        }
      }

      const touchingRight = sliverBox2d[2] >= 0.985 && sliverBox2d[0] > 0.85;
      const touchingLeft = sliverBox2d[0] <= 0.015 && sliverBox2d[2] < 0.15;
      if (!touchingRight && !touchingLeft) return imageBuffer;

      const x0 = Math.max(0, Math.floor(sliverBox2d[0] * W) - 8);
      const x1 = Math.min(W - 1, Math.ceil(sliverBox2d[2] * W) + 8);
      const y0 = Math.max(0, Math.floor(sliverBox2d[1] * H) - 8);
      const y1 = Math.min(H - 1, Math.ceil(sliverBox2d[3] * H) + 8);

      const matchesBeautyMannequinTone = (r: number, g: number, b: number, a: number, cName: string): boolean => {
        if (a < 50) return false;
        switch (cName.toLowerCase()) {
          case 'green':
            return g > 60 && g > r + 25 && g > b + 25;
          case 'red':
            return r > 90 && r > g + 45 && r > b + 45 && Math.abs(g - b) <= 22;
          case 'blue':
            return b > 70 && b > r + 30 && b > g + 30;
          case 'yellow':
            return r > 90 && g > 90 && r > b + 45 && g > b + 45;
          case 'purple':
            return r > 70 && b > 70 && r > g + 30 && b > g + 30;
          case 'cyan':
            return g > 90 && b > 90 && g > r + 45 && b > r + 45;
          default:
            return false;
        }
      };

      for (let y = y0; y <= y1; y++) {
        let rowMinX = W;
        let rowMaxX = -1;
        const rowOff = y * W * 4;
        for (let x = x0; x <= x1; x++) {
          const idx = rowOff + x * 4;
          const idMatch = idPixels
            ? this.pixelMatchesIdColor(idPixels[idx], idPixels[idx + 1], idPixels[idx + 2], idPixels[idx + 3], colorName)
            : false;
          const beautyMatch = matchesBeautyMannequinTone(pixels[idx], pixels[idx + 1], pixels[idx + 2], pixels[idx + 3], colorName);
          if (idMatch || beautyMatch) {
            if (x < rowMinX) rowMinX = x;
            if (x > rowMaxX) rowMaxX = x;
          }
        }

        if (rowMinX <= rowMaxX) {
          if (touchingRight) {
            const fillStart = Math.max(0, rowMinX - 4);
            const srcBaseX = Math.max(0, rowMinX - 6);
            for (let x = fillStart; x < W; x++) {
              const srcX = Math.max(0, srcBaseX - ((x - fillStart) % 4));
              const dstIdx = rowOff + x * 4;
              const srcIdx = rowOff + srcX * 4;
              pixels[dstIdx] = pixels[srcIdx];
              pixels[dstIdx + 1] = pixels[srcIdx + 1];
              pixels[dstIdx + 2] = pixels[srcIdx + 2];
              pixels[dstIdx + 3] = pixels[srcIdx + 3];
            }
          } else if (touchingLeft) {
            const fillEnd = Math.min(W - 1, rowMaxX + 4);
            const srcBaseX = Math.min(W - 1, rowMaxX + 6);
            for (let x = 0; x <= fillEnd; x++) {
              const srcX = Math.min(W - 1, srcBaseX + (x % 4));
              const dstIdx = rowOff + x * 4;
              const srcIdx = rowOff + srcX * 4;
              pixels[dstIdx] = pixels[srcIdx];
              pixels[dstIdx + 1] = pixels[srcIdx + 1];
              pixels[dstIdx + 2] = pixels[srcIdx + 2];
              pixels[dstIdx + 3] = pixels[srcIdx + 3];
            }
          }
        }
      }

      ctx.putImageData(imgData, 0, 0);
      return canvas.toBuffer('image/png');
    } catch {
      return imageBuffer;
    }
  }

  /**
   * Inspects the actual pixel regions of resolved props in `beautyImage` (and `idPassImage` when available)
   * to:
   * 1. Cull non-primary props whose 2D bounding box is >= 75% covered by a character mannequin in `idPassImage`.
   * 2. Detect whether each visible prop appears in `beautyImage` as a solid bright-red 3D CGI proxy mesh
   *    (`isRedProxy = true`, e.g. `Hero_Crystal_Decanter` with `RubyCrystalCarafe_Mat`).
   */
  public async analyzeVisiblePropsInImage(
    props: ResolvedPropReference[],
    beautyImage?: Buffer,
    idPassImage?: Buffer | null,
    propReferences?: Map<string, Buffer>,
    sequence?: MovieSequence | DirectorSequence
  ): Promise<ResolvedPropReference[]> {
    if (!beautyImage || (props.length === 0 && (!propReferences || propReferences.size === 0))) {
      return props;
    }

    try {
      const bImg = await loadImage(beautyImage);
      if (bImg.width < 64 || bImg.height < 64) {
        return props;
      }
      const bCanvas = createCanvas(bImg.width, bImg.height);
      const bCtx = bCanvas.getContext('2d');
      bCtx.drawImage(bImg, 0, 0);
      const bData = bCtx.getImageData(0, 0, bImg.width, bImg.height).data;

      let idData: Uint8ClampedArray | null = null;
      if (idPassImage) {
        try {
          const idImg = await loadImage(idPassImage);
          if (idImg.width === bImg.width && idImg.height === bImg.height) {
            const idCanvas = createCanvas(idImg.width, idImg.height);
            const idCtx = idCanvas.getContext('2d');
            idCtx.drawImage(idImg, 0, 0);
            idData = idCtx.getImageData(0, 0, idImg.width, idImg.height).data;
          }
        } catch {
          idData = null;
        }
      }

      const isAnyMannequinIdPixel = (r: number, g: number, b: number, a: number): boolean =>
        this.pixelMatchesIdColor(r, g, b, a, 'red') ||
        this.pixelMatchesIdColor(r, g, b, a, 'green') ||
        this.pixelMatchesIdColor(r, g, b, a, 'blue') ||
        this.pixelMatchesIdColor(r, g, b, a, 'yellow') ||
        this.pixelMatchesIdColor(r, g, b, a, 'purple') ||
        this.pixelMatchesIdColor(r, g, b, a, 'cyan');

      // Matches pure crimson/ruby 3D CGI proxy pixels (RubyCrystalCarafe_Mat or Decanter_Ruby_Wine_Fill)
      // plus the glass-veiled salmon-pink top cap ellipse of Decanter_Ruby_Wine_Fill inside a transparent glass carafe,
      // while strictly excluding warm reddish-brown mahogany tabletop/sideboard wood (where g - b > 28 or r <= 135).
      const isSolidRedProxyPixel = (r: number, g: number, b: number, a: number): boolean =>
        a >= 50 &&
        ((r > 135 &&
          r > g * 2.15 &&
          r > b * 2.15 &&
          r - Math.max(g, b) > 50 &&
          Math.abs(g - b) <= 16) ||
          (r > 165 &&
            g >= 70 &&
            b >= 60 &&
            r > g * 1.48 &&
            r - g >= 52 &&
            g - b >= 0 &&
            g - b <= 28));

      const verified: ResolvedPropReference[] = [];
      for (const prop of props) {
        const isBottleProp = /bottle/i.test(prop.id);
        const isCarafeOrDecanterProp = /decanter|carafe/i.test(prop.id);
        const isGlasswareProp = /\b(decanter|carafe|glass|goblet|stemware|tumbler|pitcher)\b/i.test(prop.id);
        const scanBox: [number, number, number, number] | undefined =
          prop.box2d || (prop.isPrimarySubject ? [0.05, 0.0, 0.95, 0.98] : undefined);
        if (!scanBox) {
          verified.push(prop);
          continue;
        }

        // Pad scanBox so projected 3D origin boxes capture the full rendered top lip/neck and base of 3D proxies.
        // Only use wider vertical padding (0.3) on close-up / primary-subject bottle shots (e.g. shot_043 ECU);
        // on medium/wide shots, tight padding (0.035) prevents scanning across foreground characters' dark trousers.
        const isLargeOrPrimaryBottle =
          isBottleProp && (prop.isPrimarySubject || scanBox[3] - scanBox[1] >= 0.25);
        const padX = prop.box2d ? (isCarafeOrDecanterProp ? 0.015 : 0.025) : 0;
        const padY = prop.box2d ? (isLargeOrPrimaryBottle ? 0.3 : isCarafeOrDecanterProp ? 0.015 : 0.035) : 0;
        const x1 = Math.max(0, Math.min(bImg.width - 1, Math.floor((scanBox[0] - padX) * bImg.width)));
        const y1 = Math.max(0, Math.min(bImg.height - 1, Math.floor((scanBox[1] - padY) * bImg.height)));
        const x2 = Math.max(0, Math.min(bImg.width, Math.ceil((scanBox[2] + padX) * bImg.width)));
        const y2 = Math.max(0, Math.min(bImg.height, Math.ceil((scanBox[3] + (isCarafeOrDecanterProp && prop.box2d ? 0.005 : padY)) * bImg.height)));

        let totalPixels = 0;
        let unoccludedPixels = 0;
        let redBeautyUnoccluded = 0;
        let rMinX = bImg.width;
        let rMinY = bImg.height;
        let rMaxX = -1;
        let rMaxY = -1;

        let darkBottleCoreUnoccluded = 0;
        let bMinX = bImg.width;
        let bMinY = bImg.height;
        let bMaxX = -1;
        let bMaxY = -1;
        let glassEdgeUnoccluded = 0;

        for (let y = y1; y < y2; y++) {
          let rowDarkCount = 0;
          let rowDarkMinX = bImg.width;
          let rowDarkMaxX = -1;

          for (let x = x1; x < x2; x++) {
            totalPixels++;
            const idx = (y * bImg.width + x) * 4;
            if (idData && isAnyMannequinIdPixel(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3])) {
              continue;
            }
            unoccludedPixels++;
            const r = bData[idx];
            const g = bData[idx + 1];
            const b = bData[idx + 2];
            const a = bData[idx + 3];
            if (isCarafeOrDecanterProp && isSolidRedProxyPixel(r, g, b, a)) {
              redBeautyUnoccluded++;
              if (x < rMinX) rMinX = x;
              if (y < rMinY) rMinY = y;
              if (x > rMaxX) rMaxX = x;
              if (y > rMaxY) rMaxY = y;
            }
            if (x > x1 && x < x2 - 1) {
              const iL = (y * bImg.width + (x - 1)) * 4;
              const iR = (y * bImg.width + (x + 1)) * 4;
              const dX =
                Math.abs(bData[iR] - bData[iL]) +
                Math.abs(bData[iR + 1] - bData[iL + 1]) +
                Math.abs(bData[iR + 2] - bData[iL + 2]);
              if (dX > 24) glassEdgeUnoccluded++;
            }
            if (isBottleProp && a >= 50) {
              const isBlackCore = r < 28 && g < 18 && b < 12;
              const isRedCapsule =
                y < bImg.height * 0.45 && r > 110 && r > g * 2.0 && r > b * 2.0 && r - g > 55;
              if (isBlackCore || isRedCapsule) {
                rowDarkCount++;
                if (isBlackCore) darkBottleCoreUnoccluded++;
                if (x < rowDarkMinX) rowDarkMinX = x;
                if (x > rowDarkMaxX) rowDarkMaxX = x;
              }
            }
          }

          if (isBottleProp && rowDarkCount >= 4 && rowDarkMaxX >= rowDarkMinX) {
            const span = rowDarkMaxX - rowDarkMinX + 1;
            const maxLeftExpand = Math.min(rowDarkMinX - x1, Math.round(span * 0.18));
            const wallSampleX = Math.max(0, rowDarkMinX - maxLeftExpand - 6);
            const wIdx = (y * bImg.width + wallSampleX) * 4;
            const wR = bData[wIdx];
            const wG = bData[wIdx + 1];
            const wB = bData[wIdx + 2];
            let trueLeft = rowDarkMinX;
            for (let x = rowDarkMinX - 1; x >= rowDarkMinX - maxLeftExpand; x--) {
              const i = (y * bImg.width + x) * 4;
              const distWall =
                Math.abs(bData[i] - wR) + Math.abs(bData[i + 1] - wG) + Math.abs(bData[i + 2] - wB);
              if (distWall > 18) {
                trueLeft = x;
              }
            }
            const trueRight = Math.min(x2 - 1, rowDarkMaxX + Math.round(span * 0.04));
            if (trueLeft < bMinX) bMinX = trueLeft;
            if (trueRight > bMaxX) bMaxX = trueRight;
            if (y < bMinY) bMinY = y;
            if (y > bMaxY) bMaxY = y;
          }
        }

        if (idData && prop.box2d && !prop.isPrimarySubject && totalPixels > 0) {
          const unoccludedRatio = unoccludedPixels / totalPixels;
          if (unoccludedRatio < 0.25) {
            console.log(
              `[MannequinEditor] Culled prop ${prop.id} — ${(100 * (1 - unoccludedRatio)).toFixed(1)}% occluded by character in ID pass.`
            );
            continue;
          }
        }

        const redRatio = unoccludedPixels > 0 ? redBeautyUnoccluded / unoccludedPixels : 0;
        const redClusterArea =
          rMaxX >= rMinX && rMaxY >= rMinY ? (rMaxX - rMinX + 1) * (rMaxY - rMinY + 1) : 0;
        const redClusterDensity = redClusterArea > 0 ? redBeautyUnoccluded / redClusterArea : 0;
        const isRedProxy =
          isCarafeOrDecanterProp &&
          (prop.box2d
            ? (redBeautyUnoccluded >= 200 && redRatio >= 0.06) ||
              (redBeautyUnoccluded >= 140 && redRatio >= 0.02 && redClusterDensity >= 0.25)
            : redBeautyUnoccluded >= 500 && redRatio >= 0.08);

        const darkBottleRatio = unoccludedPixels > 0 ? darkBottleCoreUnoccluded / unoccludedPixels : 0;
        const isDarkBottleProxy =
          isBottleProp &&
          !isRedProxy &&
          darkBottleCoreUnoccluded >= 200 &&
          darkBottleRatio >= 0.05 &&
          bMaxX > bMinX &&
          bMaxY > bMinY;

        const isFaintGlassProxy =
          Boolean(prop.box2d) &&
          isGlasswareProp &&
          !isRedProxy &&
          !isDarkBottleProxy &&
          unoccludedPixels >= 200 &&
          glassEdgeUnoccluded / Math.max(1, unoccludedPixels) < 0.035;

        // Cull character-overlapped bottle slivers (e.g. BORDEAUX_BOTTLE in shot_010 start frame where
        // the bottle sits behind MILLER at box_2d=[0.3995, 0.5397, 0.4409, 0.7320] with ~71% character
        // occlusion and only a 15px / 0.78% sliver peeking under the bare mannequin's arm that gets 100%
        // covered once the character's coat sleeve is rendered).
        if (
          idData &&
          prop.box2d &&
          !prop.isPrimarySubject &&
          isBottleProp &&
          totalPixels > 0 &&
          unoccludedPixels / totalPixels < 0.75
        ) {
          const origW = Math.max(1e-6, prop.box2d[2] - prop.box2d[0]);
          const visibleBottleW =
            isDarkBottleProxy && bMaxX >= bMinX ? (bMaxX - bMinX + 1) / bImg.width : 0;
          if (!isDarkBottleProxy || visibleBottleW < 0.012 || visibleBottleW < origW * 0.35) {
            console.log(
              `[MannequinEditor] Culled character-occluded bottle sliver ${prop.id} (unoccluded=${(100 * (unoccludedPixels / totalPixels)).toFixed(1)}%, visibleW=${(visibleBottleW * 100).toFixed(2)}%).`
            );
            continue;
          }
        }

        // Cull non-primary props that are >95% clipped off the left/right frame border with no visible proxy pixels
        // (e.g. BORDEAUX_BOTTLE in shot_010 at x=[0.0, 0.0365] with 0 dark bottle pixels), preventing the realism pass
        // from hallucinating a full unclipped foreground bottle/decanter at the frame edge.
        if (
          prop.box2d &&
          !prop.isPrimarySubject &&
          !isRedProxy &&
          !isDarkBottleProxy &&
          (prop.box2d[0] <= 0.005 || prop.box2d[2] >= 0.995) &&
          prop.box2d[2] - prop.box2d[0] < 0.045
        ) {
          console.log(
            `[MannequinEditor] Culled edge-clipped prop ${prop.id} (box_2d=[${prop.box2d.join(', ')}]) with no visible proxy silhouette.`
          );
          continue;
        }

        let refinedBox2d = prop.box2d;
        let refinedBottomCrop = prop.bottomCropFraction;
        let occludedSide: 'left' | 'right' | undefined;
        let fullVesselBox2d: [number, number, number, number] | undefined;
        if (isRedProxy && prop.box2d && rMaxX > rMinX && rMaxY > rMinY) {
          const redBox2d: [number, number, number, number] = [
            Number((rMinX / bImg.width).toFixed(4)),
            Number((rMinY / bImg.height).toFixed(4)),
            Number(Math.min(1.0, (rMaxX + 1) / bImg.width).toFixed(4)),
            Number(Math.min(1.0, (rMaxY + 1) / bImg.height).toFixed(4)),
          ];
          const origW = prop.box2d[2] - prop.box2d[0];
          const origH = prop.box2d[3] - prop.box2d[1];
          const visW = redBox2d[2] - redBox2d[0];
          const redH = redBox2d[3] - redBox2d[1];
          const isBottomLiquidCylinder =
            origH > 0.03 &&
            ((redH < origH * 0.65 && redBox2d[1] - prop.box2d[1] > origH * 0.25) ||
              (prop.box2d[1] <= 0.02 && redH < origH * 0.72 && redBox2d[1] - prop.box2d[1] > origH * 0.18));
          const hasCharacterOcclusionInBox =
            totalPixels > 0 && unoccludedPixels < totalPixels * 0.95;

          if (
            origW > 0.04 &&
            visW < origW * 0.85 &&
            (!isBottomLiquidCylinder || hasCharacterOcclusionInBox)
          ) {
            const leftClip = Math.max(0, redBox2d[0] - prop.box2d[0]);
            const rightClip = Math.max(0, prop.box2d[2] - redBox2d[2]);
            if (rightClip > leftClip * 1.3 && rightClip > 0.015) {
              occludedSide = 'right';
            } else if (leftClip > rightClip * 1.3 && leftClip > 0.015) {
              occludedSide = 'left';
            }
          }

          if (isBottomLiquidCylinder && !occludedSide) {
            // Preserve the full 3D top lip Y of the transparent glass carafe above the bottom wine cylinder,
            // anchored at the wine cylinder's resting base Y and horizontal center.
            const topY = prop.box2d[1];
            const botY = redBox2d[3];
            const fullH = Math.max(redH, botY - topY);
            const vesselW = Math.min(origW, Math.max(visW * 1.18, fullH * 0.43));
            const redCenterX = 0.5 * (redBox2d[0] + redBox2d[2]);
            refinedBox2d = [
              Number(Math.max(0, redCenterX - vesselW * 0.5).toFixed(4)),
              Number(topY.toFixed(4)),
              Number(Math.min(1.0, redCenterX + vesselW * 0.5).toFixed(4)),
              Number(botY.toFixed(4)),
            ];
            fullVesselBox2d = [...refinedBox2d];
          } else {
            refinedBox2d = redBox2d;
            if (isBottomLiquidCylinder) {
              fullVesselBox2d = [
                redBox2d[0],
                prop.box2d[1],
                redBox2d[2],
                redBox2d[3],
              ];
            }
          }
        } else if (isDarkBottleProxy && bMaxX > bMinX && bMaxY > bMinY) {
          refinedBox2d = [
            Number((bMinX / bImg.width).toFixed(4)),
            Number((bMinY / bImg.height).toFixed(4)),
            Number(Math.min(1.0, (bMaxX + 1) / bImg.width).toFixed(4)),
            Number(Math.min(1.0, (bMaxY + 1) / bImg.height).toFixed(4)),
          ];
          if (refinedBox2d[3] < 0.96) {
            refinedBottomCrop = 0;
          }
        }

        const isExisting3DSetProp = Boolean(
          prop.hasSetMesh &&
            !isRedProxy &&
            !isDarkBottleProxy &&
            !isFaintGlassProxy &&
            (glassEdgeUnoccluded >= 8 || prop.buffer.length === 0)
        );

        const verifiedEntry: ResolvedPropReference = {
          ...prop,
          box2d: refinedBox2d,
          bottomCropFraction: refinedBottomCrop,
          isRedProxy,
          isDarkBottleProxy,
          isFaintGlassProxy,
          isExisting3DSetProp,
        };
        if (fullVesselBox2d) {
          (verifiedEntry as any)._fullProxyBox2d = fullVesselBox2d;
        }
        if (occludedSide) {
          (verifiedEntry as any).occludedSide = occludedSide;
          (verifiedEntry as any).unoccludedBox2d = prop.box2d ? [...prop.box2d] : undefined;
        }
        verified.push(verifiedEntry);
      }

      // If a carafe/decanter prop exists in propReferences (e.g. CRYSTAL_DECANTER) but was omitted from
      // metadata.json's props_in_frame (e.g. due to a wide character 3D bound_box or 0-character shot), check whether an
      // unoccluded crimson 3D proxy cluster is physically visible in beautyImage outside all ID-pass masks.
      if (propReferences && !verified.some(v => /decanter|carafe/i.test(v.id))) {
        for (const [rawId, buffer] of (propReferences ?? new Map<string, Buffer>()).entries()) {
          if (!Buffer.isBuffer(buffer) || !/decanter|carafe/i.test(rawId)) continue;
          const located = await this.locateRedProxyClusterInImage(beautyImage, undefined, idPassImage);
          if (located) {
            const seqProps: any[] = ((sequence as any)?.props as any[]) || [];
            const seqProp = seqProps.find(p => String(p?.id || '').toUpperCase() === rawId.trim().toUpperCase());
            verified.push({
              id: rawId.trim(),
              buffer,
              prompt: seqProp?.prompt || seqProp?.visual_description,
              screenSide: located.screenSide,
              box2d: located.box2d,
              bottomCropFraction: located.box2d[3] >= 0.985 ? 0.15 : 0,
              isRedProxy: true,
              isDarkBottleProxy: false,
            });
            console.log(
              `[MannequinEditor] Auto-detected visible crimson 3D prop proxy ${rawId.trim()} in beauty.png at box_2d=[${located.box2d.join(', ')}] (${located.screenSide}).`
            );
          }
          break;
        }
      }

      return verified;
    } catch {
      return props;
    }
  }

  /**
   * Generates a 16:9 scale-matched and bottom-crop-matched studio reference image for a prop
   * when it appears at medium/background scale (`boxHeight < 0.55`).
   * Placing the prop on its seamless studio grey background at the exact `[x1, y1, x2, y2]`
   * coordinates, scale, and bottom-frame crop (`bottomCropFraction`) of `beauty.png` prevents
   * diffusion models from inflating the prop to match a full-frame `1024x1024` close-up reference
   * or lifting a bottom-cropped base/saucer up into the frame.
   */
  /**
   * Extracts the true per-row horizontal contour `[refRowLeft[y]..refRowRight[y]]` and tight
   * bounding box `[minX, minY, maxX, maxY]` of a prop from its studio reference sheet.
   * Uses horizontal derivative `|dI/dx|` + chromatic saturation so radial studio spotlights
   * and tabletop horizon gradients (e.g. in `CRYSTAL_DECANTER/reference.png`) are never mistaken
   * for foreground prop pixels, falling back to corner color distance for flat synthetic test canvases.
   */
  private extractPropContourFromReference(
    rData: Uint8ClampedArray,
    rW: number,
    rH: number
  ): {
    minX: number;
    minY: number;
    maxX: number;
    maxY: number;
    bgR: number;
    bgG: number;
    bgB: number;
    refRowLeft: Int32Array;
    refRowRight: Int32Array;
  } | null {
    const corners = [0, (rW - 1) * 4, (rH - 1) * rW * 4, ((rH - 1) * rW + (rW - 1)) * 4];
    let bgR = 0;
    let bgG = 0;
    let bgB = 0;
    for (const ci of corners) {
      bgR += rData[ci];
      bgG += rData[ci + 1];
      bgB += rData[ci + 2];
    }
    bgR = Math.round(bgR / 4);
    bgG = Math.round(bgG / 4);
    bgB = Math.round(bgB / 4);

    const refRowLeft = new Int32Array(rH).fill(rW);
    const refRowRight = new Int32Array(rH).fill(-1);
    let minX = rW;
    let minY = rH;
    let maxX = 0;
    let maxY = 0;

    const marginX = Math.max(2, Math.floor(rW * 0.04));
    const marginY = Math.max(2, Math.floor(rH * 0.04));
    for (let y = marginY; y < rH - marginY; y++) {
      for (let x = marginX; x < rW - marginX; x++) {
        const i = (y * rW + x) * 4;
        const r = rData[i];
        const g = rData[i + 1];
        const b = rData[i + 2];
        const sat = Math.max(r, g, b) - Math.min(r, g, b);
        const iL = (y * rW + Math.max(0, x - 2)) * 4;
        const iR = (y * rW + Math.min(rW - 1, x + 2)) * 4;
        const dX =
          Math.abs(rData[iR] - rData[iL]) +
          Math.abs(rData[iR + 1] - rData[iL + 1]) +
          Math.abs(rData[iR + 2] - rData[iL + 2]);
        // Exclude soft horizontal floor/tabletop cast-shadow, caustic fringes, and low-saturation studio floor
        // micro-grain near the bottom of studio sheets (e.g. y > 0.78 * rH in CRYSTAL_DECANTER/reference.png)
        const isBottomFloorZone = y > rH * 0.78;
        const isEdge = isBottomFloorZone
          ? (dX > 55 && (sat > 20 || dX > 110)) || (sat > 42 && dX > 36)
          : dX > 36 || sat > 36;
        if (isEdge) {
          if (x < refRowLeft[y]) refRowLeft[y] = x;
          if (x > refRowRight[y]) refRowRight[y] = x;
          if (x < minX) minX = x;
          if (y < minY) minY = y;
          if (x > maxX) maxX = x;
          if (y > maxY) maxY = y;
        }
      }
    }

    // Fallback for low-contrast synthetic test canvases on a uniform background
    if (maxX <= minX || maxY <= minY) {
      minX = rW;
      minY = rH;
      maxX = 0;
      maxY = 0;
      refRowLeft.fill(rW);
      refRowRight.fill(-1);
      for (let y = 0; y < rH; y++) {
        for (let x = 0; x < rW; x++) {
          const i = (y * rW + x) * 4;
          const dist =
            Math.abs(rData[i] - bgR) + Math.abs(rData[i + 1] - bgG) + Math.abs(rData[i + 2] - bgB);
          if (dist > 28) {
            if (x < refRowLeft[y]) refRowLeft[y] = x;
            if (x > refRowRight[y]) refRowRight[y] = x;
            if (x < minX) minX = x;
            if (y < minY) minY = y;
            if (x > maxX) maxX = x;
            if (y > maxY) maxY = y;
          }
        }
      }
    }

    if (maxX <= minX || maxY <= minY) return null;

    // Vertical median filter across ±18 rows to reject isolated background specks while smoothing the glass profile
    const smoothLeft = new Int32Array(refRowLeft);
    const smoothRight = new Int32Array(refRowRight);
    let cleanMinX = rW;
    let cleanMaxX = 0;
    for (let y = minY; y <= maxY; y++) {
      const lVals: number[] = [];
      const rVals: number[] = [];
      for (let dy = -18; dy <= 18; dy++) {
        const ny = Math.max(minY, Math.min(maxY, y + dy));
        if (refRowRight[ny] >= refRowLeft[ny]) {
          lVals.push(refRowLeft[ny]);
          rVals.push(refRowRight[ny]);
        }
      }
      if (lVals.length > 0) {
        lVals.sort((a, b) => a - b);
        rVals.sort((a, b) => a - b);
        const mid = Math.floor(lVals.length / 2);
        smoothLeft[y] = lVals[mid];
        smoothRight[y] = rVals[mid];
        if (smoothLeft[y] < cleanMinX) cleanMinX = smoothLeft[y];
        if (smoothRight[y] > cleanMaxX) cleanMaxX = smoothRight[y];
      }
    }
    if (cleanMaxX > cleanMinX) {
      minX = cleanMinX;
      maxX = cleanMaxX;
    }

    return {
      minX,
      minY,
      maxX,
      maxY,
      bgR,
      bgG,
      bgB,
      refRowLeft: smoothLeft,
      refRowRight: smoothRight,
    };
  }

  public async prepareScaleMatchedPropReference(prop: ResolvedPropReference): Promise<Buffer> {
    if (!prop.box2d) return prop.buffer;
    const [x1, y1, x2, y2] = prop.box2d;
    const boxW = x2 - x1;
    const boxH = y2 - y1;
    const isTopCropped = y1 <= 0.02;
    const isBottomCropped =
      (typeof prop.bottomCropFraction === 'number' && prop.bottomCropFraction > 0.02) || y2 >= 0.985;
    if (prop.isPrimarySubject && (boxH >= 0.55 || boxW >= 0.55) && !isTopCropped && !isBottomCropped) {
      return prop.buffer;
    }

    try {
      const refImg = await loadImage(prop.buffer);
      if (refImg.width < 64 || refImg.height < 64) {
        return prop.buffer;
      }

      const rCanvas = createCanvas(refImg.width, refImg.height);
      const rCtx = rCanvas.getContext('2d');
      rCtx.drawImage(refImg, 0, 0);
      const rData = rCtx.getImageData(0, 0, refImg.width, refImg.height).data;

      const contour = this.extractPropContourFromReference(rData, refImg.width, refImg.height);
      if (!contour) {
        return prop.buffer;
      }
      const { minX, minY, maxX, maxY, bgR, bgG, bgB, refRowLeft, refRowRight } = contour;

      const cropW = maxX - minX + 1;
      const cropH = maxY - minY + 1;

      const outW = 1376;
      const outH = 768;
      const outCanvas = createCanvas(outW, outH);
      const outCtx = outCanvas.getContext('2d');
      outCtx.fillStyle = `rgb(${bgR}, ${bgG}, ${bgB})`;
      outCtx.fillRect(0, 0, outW, outH);

      const tx1 = Math.round(x1 * outW);
      const ty1 = Math.round(y1 * outH);
      const tx2 = Math.round(x2 * outW);
      const ty2 = Math.round(y2 * outH);
      const tW = Math.max(12, tx2 - tx1);
      const tH = Math.max(12, ty2 - ty1);

      const bottomCrop =
        typeof prop.bottomCropFraction === 'number' && prop.bottomCropFraction > 0.02 && y2 >= 0.985
          ? Math.min(0.45, prop.bottomCropFraction)
          : 0;
      const propAspect = cropW / Math.max(1, cropH);
      const isFlatTabletopProp = boxW > boxH * 1.45 && propAspect < 0.95;

      let refStartY = minY;
      let refEndY = maxY;
      let drawW = tW;
      let drawH = tH;
      let drawX = tx1;
      const drawY = ty1;

      const occludedSide: 'left' | 'right' | undefined = (prop as any).occludedSide;
      if (isTopCropped) {
        const fullUnclippedH = Math.max(tH, Math.round(tW / Math.max(0.05, propAspect)));
        if (bottomCrop > 0) {
          refEndY = Math.round(maxY - bottomCrop * cropH);
          const visibleFrac = Math.min(1.0 - bottomCrop, tH / Math.max(1, fullUnclippedH));
          refStartY = Math.max(minY, Math.round(refEndY - visibleFrac * cropH));
        } else {
          const topCropFrac = Math.max(0, Math.min(0.65, 1.0 - tH / Math.max(1, fullUnclippedH)));
          refStartY = Math.round(minY + topCropFrac * cropH);
        }
      } else if (isFlatTabletopProp) {
        // Preserve the foreshortened horizontal tabletop footprint [tW x tH] from beauty.png
        // so the diffusion model does not stand a flat horizontal notepad vertically upright on its edge.
        drawW = tW;
        drawH = tH;
        drawX = tx1;
      } else if (occludedSide === 'right' || occludedSide === 'left') {
        // When a foreground character occludes the right or left portion of a prop (e.g. JULIAN occluding
        // the right half of CRYSTAL_DECANTER in shot_021), render the prop at its full unoccluded width
        // and clip it horizontally to [tx1, tx2] so the reference image shows a partial view of the
        // full-sized prop rather than a miniature full prop squeezed into the visible sliver.
        const fullTargetH = bottomCrop > 0 ? Math.round(tH / (1.0 - bottomCrop)) : tH;
        drawH = fullTargetH;
        drawW = Math.max(tW, Math.round(drawH * propAspect));
        drawX = occludedSide === 'right' ? tx1 : tx2 - drawW;
      } else {
        const fullTargetH = bottomCrop > 0 ? Math.round(tH / (1.0 - bottomCrop)) : tH;
        drawH = fullTargetH;
        drawW = Math.min(Math.round(tW * 1.18), Math.max(12, Math.round(drawH * propAspect)));
        drawX = Math.round(tx1 + (tW - drawW) / 2);
      }

      const refSliceH = Math.max(1, refEndY - refStartY + 1);
      const patchCanvas = createCanvas(drawW, drawH);
      const patchCtx = patchCanvas.getContext('2d');
      patchCtx.drawImage(refImg, minX, refStartY, cropW, refSliceH, 0, 0, drawW, drawH);
      const pImgData = patchCtx.getImageData(0, 0, drawW, drawH);
      const pData = pImgData.data;

      const feather = 5;
      for (let py = 0; py < drawH; py++) {
        const srcY = Math.min(
          refEndY,
          Math.max(refStartY, Math.round(refStartY + (py / Math.max(1, drawH - 1)) * (refSliceH - 1)))
        );
        const rowL =
          refRowRight[srcY] >= refRowLeft[srcY]
            ? Math.floor(((refRowLeft[srcY] - minX) / Math.max(1, cropW - 1)) * (drawW - 1))
            : 0;
        const rowR =
          refRowRight[srcY] >= refRowLeft[srcY]
            ? Math.ceil(((refRowRight[srcY] - minX) / Math.max(1, cropW - 1)) * (drawW - 1))
            : drawW - 1;

        for (let px = 0; px < drawW; px++) {
          const i = (py * drawW + px) * 4;
          if (px < rowL || px > rowR) {
            pData[i] = bgR;
            pData[i + 1] = bgG;
            pData[i + 2] = bgB;
            continue;
          }
          const dLeft = occludedSide === 'left' ? 999 : px - rowL;
          const dRight = occludedSide === 'right' ? 999 : rowR - px;
          const dTop = isTopCropped ? 999 : py;
          const dBottom = bottomCrop > 0 ? 999 : drawH - 1 - py;
          const dEdge = Math.min(dLeft, dRight, dTop, dBottom);
          if (dEdge < feather) {
            const t = dEdge / feather;
            pData[i] = Math.round(bgR * (1 - t) + pData[i] * t);
            pData[i + 1] = Math.round(bgG * (1 - t) + pData[i + 1] * t);
            pData[i + 2] = Math.round(bgB * (1 - t) + pData[i + 2] * t);
          }
        }
      }
      patchCtx.putImageData(pImgData, 0, 0);
      if (occludedSide === 'right' || occludedSide === 'left') {
        outCtx.save();
        outCtx.beginPath();
        outCtx.rect(tx1, 0, Math.max(1, tx2 - tx1), outH);
        outCtx.clip();
        outCtx.drawImage(patchCanvas, drawX, drawY);
        outCtx.restore();
      } else {
        outCtx.drawImage(patchCanvas, drawX, drawY);
      }

      return outCanvas.toBuffer('image/png');
    } catch {
      return prop.buffer;
    }
  }

  /**
   * Locates a solid bright-red 3D CGI prop proxy in `imageBuffer`.
   * First checks `preferredBox2d` (from `beauty.png`); if a prior character replacement turn
   * shifted the background/sideboard horizontally (as in `shot_029`, where replacing `GREEN -> JULIAN`
   * moved the red 3D carafe from `[0.70, 0.58, 0.74, 0.69]` to `[0.57, 0.54, 0.60, 0.64]`),
   * automatically locates the largest remaining bright-red 3D proxy cluster in `imageBuffer`
   * and returns its updated `box2d`, `screenSide`, and pixel mask.
   */
  public async locateRedProxyClusterInImage(
    imageBuffer: Buffer,
    preferredBox2d?: [number, number, number, number],
    idPassImage?: Buffer | null
  ): Promise<{
    box2d: [number, number, number, number];
    screenSide: 'left' | 'center' | 'right';
    minX: number;
    minY: number;
    maxX: number;
    maxY: number;
    W: number;
    H: number;
    redMask: Uint8Array;
  } | null> {
    try {
      const baseImg = await loadImage(imageBuffer);
      if (baseImg.width < 64 || baseImg.height < 64) return null;
      const W = baseImg.width;
      const H = baseImg.height;
      const canvas = createCanvas(W, H);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(baseImg, 0, 0);
      const data = ctx.getImageData(0, 0, W, H).data;

      let idData: Uint8ClampedArray | null = null;
      if (idPassImage && Buffer.isBuffer(idPassImage)) {
        try {
          const idImg = await loadImage(idPassImage);
          if (idImg.width >= 32 && idImg.height >= 32) {
            const idCanvas = createCanvas(W, H);
            const idCtx = idCanvas.getContext('2d');
            idCtx.imageSmoothingEnabled = false;
            idCtx.drawImage(idImg, 0, 0, W, H);
            idData = idCtx.getImageData(0, 0, W, H).data;
          }
        } catch {
          idData = null;
        }
      }

      const isMannequinPixelAt = (idx: number): boolean =>
        Boolean(
          idData &&
            (this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'red') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'green') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'blue') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'yellow') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'purple') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'cyan'))
        );

      const classifySide = (cxNorm: number): 'left' | 'center' | 'right' =>
        cxNorm < 0.38 ? 'left' : cxNorm > 0.62 ? 'right' : 'center';

      // Matches pure crimson/ruby 3D CGI proxy pixels plus the glass-veiled salmon-pink top cap ellipse
      // of Decanter_Ruby_Wine_Fill inside a transparent glass carafe, while strictly excluding warm mahogany wood
      const isCrimsonProxyPixel = (r: number, g: number, b: number): boolean =>
        (r > 130 && r > g * 2.15 && r > b * 2.15 && r - Math.max(g, b) > 50 && Math.abs(g - b) <= 16) ||
        (r > 165 && g >= 70 && b >= 60 && r > g * 1.48 && r - g >= 52 && g - b >= 0 && g - b <= 28);

      if (preferredBox2d) {
        const sx1 = Math.max(0, Math.floor((preferredBox2d[0] - 0.015) * W));
        const sy1 = Math.max(0, Math.floor((preferredBox2d[1] - 0.015) * H));
        const sx2 = Math.min(W - 1, Math.ceil((preferredBox2d[2] + 0.015) * W));
        const sy2 = Math.min(H - 1, Math.ceil((preferredBox2d[3] + 0.005) * H));
        const redMask = new Uint8Array(W * H);
        let pMinX = W;
        let pMinY = H;
        let pMaxX = 0;
        let pMaxY = 0;
        let redCount = 0;

        for (let y = sy1; y <= sy2; y++) {
          for (let x = sx1; x <= sx2; x++) {
            const i = (y * W + x) * 4;
            if (isMannequinPixelAt(i)) continue;
            const r = data[i];
            const g = data[i + 1];
            const b = data[i + 2];
            if (isCrimsonProxyPixel(r, g, b)) {
              redMask[y * W + x] = 1;
              redCount++;
              if (x < pMinX) pMinX = x;
              if (y < pMinY) pMinY = y;
              if (x > pMaxX) pMaxX = x;
              if (y > pMaxY) pMaxY = y;
            }
          }
        }

        if (redCount >= 100 && pMaxX > pMinX && pMaxY > pMinY) {
          const box2d: [number, number, number, number] = [
            Number((pMinX / W).toFixed(4)),
            Number((pMinY / H).toFixed(4)),
            Number(((pMaxX + 1) / W).toFixed(4)),
            Number(((pMaxY + 1) / H).toFixed(4)),
          ];
          return {
            box2d,
            screenSide: classifySide((box2d[0] + box2d[2]) / 2),
            minX: pMinX,
            minY: pMinY,
            maxX: pMaxX,
            maxY: pMaxY,
            W,
            H,
            redMask,
          };
        }
      }

      // Fallback: search for a shifted solid bright-red 3D prop proxy cluster in the frame
      // (strictly excluding any pixel that belonged to a character mannequin in id_pass.png)
      const candMask = new Uint8Array(W * H);
      const yStart = Math.floor(0.25 * H);
      const xStart = Math.floor(0.05 * W);
      const xEnd = Math.ceil(0.95 * W);
      for (let y = yStart; y < H; y++) {
        for (let x = xStart; x < xEnd; x++) {
          const i = (y * W + x) * 4;
          if (isMannequinPixelAt(i)) continue;
          const r = data[i];
          const g = data[i + 1];
          const b = data[i + 2];
          if (isCrimsonProxyPixel(r, g, b)) {
            candMask[y * W + x] = 1;
          }
        }
      }

      const visited = new Uint8Array(W * H);
      let bestComp: {
        count: number;
        minX: number;
        minY: number;
        maxX: number;
        maxY: number;
        pixels: number[];
      } | null = null;

      for (let y = yStart; y < H; y++) {
        for (let x = xStart; x < xEnd; x++) {
          const startIdx = y * W + x;
          if (!candMask[startIdx] || visited[startIdx]) continue;
          const queue = [startIdx];
          visited[startIdx] = 1;
          let head = 0;
          let cMinX = x;
          let cMaxX = x;
          let cMinY = y;
          let cMaxY = y;

          while (head < queue.length) {
            const curr = queue[head++];
            const cy = Math.floor(curr / W);
            const cx = curr % W;
            if (cx < cMinX) cMinX = cx;
            if (cx > cMaxX) cMaxX = cx;
            if (cy < cMinY) cMinY = cy;
            if (cy > cMaxY) cMaxY = cy;

            for (let dy = -2; dy <= 2; dy++) {
              for (let dx = -2; dx <= 2; dx++) {
                const ny = cy + dy;
                const nx = cx + dx;
                if (ny >= yStart && ny < H && nx >= xStart && nx < xEnd) {
                  const nIdx = ny * W + nx;
                  if (candMask[nIdx] && !visited[nIdx]) {
                    visited[nIdx] = 1;
                    queue.push(nIdx);
                  }
                }
              }
            }
          }

          const cW = cMaxX - cMinX + 1;
          const cH = cMaxY - cMinY + 1;
          const density = queue.length / Math.max(1, cW * cH);
          if (
            queue.length >= 150 &&
            cW >= 12 &&
            cH >= 18 &&
            cW <= 0.35 * W &&
            cH <= 0.55 * H &&
            density >= 0.25
          ) {
            if (!bestComp || queue.length > bestComp.count) {
              bestComp = {
                count: queue.length,
                minX: cMinX,
                minY: cMinY,
                maxX: cMaxX,
                maxY: cMaxY,
                pixels: queue,
              };
            }
          }
        }
      }

      if (!bestComp) return null;

      const redMask = new Uint8Array(W * H);
      for (const pIdx of bestComp.pixels) {
        redMask[pIdx] = 1;
      }
      // Also include slightly softer red edge pixels inside bestComp's tight bounding box
      for (let y = bestComp.minY; y <= bestComp.maxY; y++) {
        for (let x = bestComp.minX; x <= bestComp.maxX; x++) {
          const i = (y * W + x) * 4;
          if (isMannequinPixelAt(i)) continue;
          const r = data[i];
          const g = data[i + 1];
          const b = data[i + 2];
          if (isCrimsonProxyPixel(r, g, b)) {
            redMask[y * W + x] = 1;
          }
        }
      }

      const box2d: [number, number, number, number] = [
        Number((bestComp.minX / W).toFixed(4)),
        Number((bestComp.minY / H).toFixed(4)),
        Number(((bestComp.maxX + 1) / W).toFixed(4)),
        Number(((bestComp.maxY + 1) / H).toFixed(4)),
      ];
      return {
        box2d,
        screenSide: classifySide((box2d[0] + box2d[2]) / 2),
        minX: bestComp.minX,
        minY: bestComp.minY,
        maxX: bestComp.maxX,
        maxY: bestComp.maxY,
        W,
        H,
        redMask,
      };
    } catch {
      return null;
    }
  }

  /**
   * Pre-composites the authentic prop reference image (`prop.buffer`) directly into the exact
   * pixel bounding box of a solid-red 3D CGI placeholder mesh on `currentImage` using the prop's
   * extracted horizontal glass contour (`[refRowLeft[y]..refRowRight[y]]`).
   * Because solid-red 3D carafes/decanters have 100% red pixels up to the top glass lip (or a squat
   * red liquid cylinder at the bottom of a nearly invisible transparent 3D glass carafe), diffusion
   * models otherwise mistake the red cylinder for the entire prop height or fail to find the proxy.
   */
  public async compositeRedProxyFromReference(
    currentImage: Buffer,
    prop: ResolvedPropReference,
    idPassImage?: Buffer | null
  ): Promise<Buffer | null> {
    try {
      const incomingFullBox2d: [number, number, number, number] | undefined =
        (prop as any)._fullProxyBox2d || (prop.box2d ? [...prop.box2d] : undefined);
      const located = await this.locateRedProxyClusterInImage(currentImage, prop.box2d, idPassImage);
      if (!located) return null;

      // Keep prop.box2d and prop.screenSide synchronized with the actual red proxy location in currentImage
      prop.box2d = located.box2d;
      prop.screenSide = located.screenSide;

      const baseImg = await loadImage(currentImage);
      const refImg = await loadImage(prop.buffer);
      if (baseImg.width < 64 || baseImg.height < 64 || refImg.width < 64 || refImg.height < 64) {
        return null;
      }

      const { W, H, minX: pMinX, minY: pMinY, maxX: pMaxX, maxY: pMaxY, redMask } = located;
      const canvas = createCanvas(W, H);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(baseImg, 0, 0);
      const imgData = ctx.getImageData(0, 0, W, H);
      const data = imgData.data;

      let idData: Uint8ClampedArray | null = null;
      if (idPassImage && Buffer.isBuffer(idPassImage)) {
        try {
          const idImg = await loadImage(idPassImage);
          if (idImg.width >= 32 && idImg.height >= 32) {
            const idCanvas = createCanvas(W, H);
            const idCtx = idCanvas.getContext('2d');
            idCtx.imageSmoothingEnabled = false;
            idCtx.drawImage(idImg, 0, 0, W, H);
            idData = idCtx.getImageData(0, 0, W, H).data;
          }
        } catch {
          idData = null;
        }
      }

      const isMannequinPixelAt = (idx: number): boolean =>
        Boolean(
          idData &&
            (this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'red') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'green') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'blue') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'yellow') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'purple') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'cyan'))
        );

      const rCanvas = createCanvas(refImg.width, refImg.height);
      const rCtx = rCanvas.getContext('2d');
      rCtx.drawImage(refImg, 0, 0);
      const rData = rCtx.getImageData(0, 0, refImg.width, refImg.height).data;

      const contour = this.extractPropContourFromReference(rData, refImg.width, refImg.height);
      if (!contour) return null;
      const { minX: rMinX, minY: rMinY, maxX: rMaxX, maxY: rMaxY, refRowLeft, refRowRight } = contour;

      // Also include pink/salmon specular highlights and the glass-veiled top cap ellipse on the red 3D proxy
      // within its bounding box so zero pink or salmon cylinder rims remain
      for (let y = Math.max(0, pMinY - 6); y <= Math.min(H - 1, pMaxY + 4); y++) {
        for (let x = Math.max(0, pMinX - 4); x <= Math.min(W - 1, pMaxX + 4); x++) {
          const i = (y * W + x) * 4;
          if (isMannequinPixelAt(i)) continue;
          const r = data[i];
          const g = data[i + 1];
          const b = data[i + 2];
          if (
            (r > 135 && r - Math.max(g, b) > 35 && Math.abs(g - b) <= 22) ||
            (r > 165 && g >= 70 && b >= 60 && r > g * 1.45 && r - g >= 48 && g - b >= 0 && g - b <= 28)
          ) {
            redMask[y * W + x] = 1;
          }
        }
      }

      const rawProxyW = pMaxX - pMinX + 1;
      const rawRedH = pMaxY - pMinY + 1;
      const sidePad = Math.max(3, Math.min(18, Math.round(rawProxyW * 0.055)));

      // Dilate red mask horizontally by sidePad and vertically by 3px so anti-aliased red/pink silhouette
      // fringes and 3D outer glass bowl rims around the red cylinder are completely erased,
      // while never dilating into foreground character mannequin pixels from idPassImage
      const dilatedMask = new Uint8Array(redMask);
      for (let y = Math.max(3, pMinY - 4); y <= Math.min(H - 4, pMaxY + 3); y++) {
        for (let x = Math.max(sidePad, pMinX - 4); x <= Math.min(W - 1 - sidePad, pMaxX + 4); x++) {
          if (redMask[y * W + x]) {
            for (let dy = -3; dy <= 3; dy++) {
              for (let dx = -sidePad; dx <= sidePad; dx++) {
                const ny = y + dy;
                const nx = x + dx;
                if (!isMannequinPixelAt((ny * W + nx) * 4)) {
                  dilatedMask[ny * W + nx] = 1;
                }
              }
            }
          }
        }
      }

      const rowRedMaxArr = new Int32Array(H).fill(pMaxX);
      const rowRedMinArr = new Int32Array(H).fill(pMinX);
      const rightIsDarkOccluder = new Uint8Array(H);
      const leftIsDarkOccluder = new Uint8Array(H);
      let rightOccRows = 0;
      let leftOccRows = 0;

      // Erase all solid-red proxy pixels by interpolating clean horizontal wall/sideboard scanlines.
      // When one side of the scanline is a dark foreground character coat (e.g. Julian's charcoal blazer
      // on the right edge in shot_041 or shot_021) or an overlapping character mannequin (e.g. Miller's RED
      // mannequin on the left edge in shot_010 end_frame or shot_017) and the other is the clean wall/sideboard,
      // fill from the clean wall/sideboard side rather than smearing coat or mannequin pixels across the wall.
      for (let y = Math.max(0, pMinY - 4); y <= Math.min(H - 1, pMaxY + 3); y++) {
        let rowRedMin = W;
        let rowRedMax = -1;
        for (let x = Math.max(0, pMinX - sidePad - 2); x <= Math.min(W - 1, pMaxX + sidePad + 2); x++) {
          if (dilatedMask[y * W + x]) {
            if (x < rowRedMin) rowRedMin = x;
            if (x > rowRedMax) rowRedMax = x;
          }
        }
        if (rowRedMax < rowRedMin) continue;
        rowRedMinArr[y] = rowRedMin;
        rowRedMaxArr[y] = rowRedMax;
        const leftX = Math.max(0, rowRedMin - 5);
        const rightX = Math.min(W - 1, rowRedMax + 5);
        const lIdx = (y * W + leftX) * 4;
        const rIdx = (y * W + rightX) * 4;
        const lLum = (data[lIdx] + data[lIdx + 1] + data[lIdx + 2]) / 3;
        const rLum = (data[rIdx] + data[rIdx + 1] + data[rIdx + 2]) / 3;
        let leftIsMannequin =
          isMannequinPixelAt(lIdx) ||
          (data[lIdx] > 125 && data[lIdx] > data[lIdx + 1] * 2.0 && data[lIdx] > data[lIdx + 2] * 2.0);
        let rightIsMannequin =
          isMannequinPixelAt(rIdx) ||
          (data[rIdx] > 125 && data[rIdx] > data[rIdx + 1] * 2.0 && data[rIdx] > data[rIdx + 2] * 2.0);
        for (let dx = 1; dx <= 8; dx++) {
          if (rowRedMax + dx < W && isMannequinPixelAt((y * W + rowRedMax + dx) * 4)) {
            rightIsMannequin = true;
          }
          if (rowRedMin - dx >= 0 && isMannequinPixelAt((y * W + rowRedMin - dx) * 4)) {
            leftIsMannequin = true;
          }
        }

        if (rightIsMannequin && !leftIsMannequin) {
          rightIsDarkOccluder[y] = 1;
          rightOccRows++;
        } else if (leftIsMannequin && !rightIsMannequin) {
          leftIsDarkOccluder[y] = 1;
          leftOccRows++;
        } else if (lLum - rLum > 35 && rLum < 70) {
          rightIsDarkOccluder[y] = 1;
          rightOccRows++;
        } else if (rLum - lLum > 35 && lLum < 70) {
          leftIsDarkOccluder[y] = 1;
          leftOccRows++;
        }

        for (let x = rowRedMin; x <= rowRedMax; x++) {
          if (!dilatedMask[y * W + x]) continue;
          const idx = (y * W + x) * 4;
          if (leftIsMannequin && !rightIsMannequin) {
            data[idx] = data[rIdx];
            data[idx + 1] = data[rIdx + 1];
            data[idx + 2] = data[rIdx + 2];
          } else if (rightIsMannequin && !leftIsMannequin) {
            data[idx] = data[lIdx];
            data[idx + 1] = data[lIdx + 1];
            data[idx + 2] = data[lIdx + 2];
          } else if (Math.abs(lLum - rLum) > 45) {
            const srcIdx = lLum > rLum ? lIdx : rIdx;
            data[idx] = data[srcIdx];
            data[idx + 1] = data[srcIdx + 1];
            data[idx + 2] = data[srcIdx + 2];
          } else {
            const t = (x - leftX) / Math.max(1, rightX - leftX);
            data[idx] = Math.round(data[lIdx] * (1 - t) + data[rIdx] * t);
            data[idx + 1] = Math.round(data[lIdx + 1] * (1 - t) + data[rIdx + 1] * t);
            data[idx + 2] = Math.round(data[lIdx + 2] * (1 - t) + data[rIdx + 2] * t);
          }
        }
      }

      const rCropW = rMaxX - rMinX + 1;
      const rCropH = rMaxY - rMinY + 1;
      // Determine full vertical span [drawMinY..drawMaxY]:
      // When the red cluster is a squat bottom wine cylinder inside a taller transparent 3D glass carafe
      // (e.g. Decanter_Ruby_Wine_Fill inside Hero_Crystal_Decanter in shot_035, shot_014, shot_039, shot_016, shot_041),
      // anchor the bottom at pMaxY and extend drawMinY up to the full 3D glass vessel top lip.
      let drawMinY = pMinY;
      const drawMaxY = pMaxY;
      if (incomingFullBox2d) {
        const prefMinY = Math.max(0, Math.round(incomingFullBox2d[1] * H));
        if (
          prefMinY < pMinY - Math.max(6, Math.round(rawRedH * 0.25)) &&
          drawMaxY - prefMinY + 1 >= rawRedH * 1.45
        ) {
          drawMinY = prefMinY;
        }
      } else if (pMinY > 0.04 * H && rawRedH < rawProxyW * 0.85 && rCropH > rCropW * 1.1) {
        const inferredFullH = Math.round(rawProxyW * 1.12 * (rCropH / Math.max(1, rCropW)));
        drawMinY = Math.max(0, drawMaxY - inferredFullH + 1);
      }

      const pH = Math.max(1, drawMaxY - drawMinY + 1);
      const isTopCroppedVessel = drawMinY <= Math.round(0.02 * H) && drawMaxY < Math.round(0.95 * H);
      let refSampleStartY = rMinY;
      const refSampleEndY = rMaxY;
      let aspectTargetW = Math.round(pH * (rCropW / Math.max(1, rCropH)));
      if (isTopCroppedVessel && rawProxyW > 0 && rCropH > rCropW) {
        const fullUnclippedH = Math.max(pH, Math.round(rawProxyW * 1.12 * (rCropH / Math.max(1, rCropW))));
        const topCropFrac = Math.max(0, Math.min(0.65, 1.0 - pH / Math.max(1, fullUnclippedH)));
        refSampleStartY = Math.round(rMinY + topCropFrac * (rCropH - 1));
        aspectTargetW = Math.round(fullUnclippedH * (rCropW / Math.max(1, rCropH)));
      }
      const refSampleH = Math.max(1, refSampleEndY - refSampleStartY + 1);

      const isRightOccluded =
        (prop as any).occludedSide === 'right' ||
        (rightOccRows > rawRedH * 0.25 && rightOccRows > leftOccRows * 1.5);
      const isLeftOccluded =
        !isRightOccluded &&
        ((prop as any).occludedSide === 'left' ||
          (leftOccRows > rawRedH * 0.25 && leftOccRows > rightOccRows * 1.5));

      let pW: number;
      let drawStartX: number;
      if (isRightOccluded || isLeftOccluded) {
        // When a foreground character occludes one side of the decanter (e.g. JULIAN occluding the right half
        // in shot_021, or MILLER occluding the left side in shot_017), keep the full 1:1 unoccluded decanter
        // width (aspectTargetW) and align the unoccluded contour row-by-row so we render a partial view of the
        // full-sized decanter rather than shrinking the entire decanter into the visible sliver.
        (prop as any).occludedSide = isRightOccluded ? 'right' : 'left';
        pW = Math.max(rawProxyW, aspectTargetW);
        const startXCandidates: number[] = [];
        for (let py = 0; py < pH; py++) {
          const y = drawMinY + py;
          if (y < pMinY || rowRedMaxArr[y] < rowRedMinArr[y]) continue;
          const refY = Math.min(
            refSampleEndY,
            Math.max(
              refSampleStartY,
              Math.round(refSampleStartY + (py / Math.max(1, pH - 1)) * (refSampleH - 1))
            )
          );
          const pxLeft = Math.floor(((refRowLeft[refY] - rMinX) / Math.max(1, rCropW - 1)) * (pW - 1));
          const pxRight = Math.ceil(((refRowRight[refY] - rMinX) / Math.max(1, rCropW - 1)) * (pW - 1));
          if (isRightOccluded) {
            startXCandidates.push(rowRedMinArr[y] - pxLeft);
          } else {
            startXCandidates.push(rowRedMaxArr[y] - pxRight);
          }
        }
        startXCandidates.sort((a, b) => a - b);
        drawStartX =
          startXCandidates.length > 0
            ? startXCandidates[Math.floor(startXCandidates.length / 2)]
            : isRightOccluded
              ? pMinX
              : pMaxX - pW + 1;
      } else {
        const maxWidthScale = drawMinY < pMinY - 4 ? 1.48 : 1.15;
        pW = Math.min(Math.round(rawProxyW * maxWidthScale), Math.max(rawProxyW, aspectTargetW));
        let neckCenterSum = 0;
        let neckCenterCount = 0;
        const neckEndY = Math.min(pMaxY, pMinY + Math.max(6, Math.floor(rawRedH * 0.35)));
        for (let y = pMinY; y <= neckEndY; y++) {
          if (rowRedMaxArr[y] >= rowRedMinArr[y]) {
            neckCenterSum += (rowRedMinArr[y] + rowRedMaxArr[y]) / 2;
            neckCenterCount++;
          }
        }
        const centerX = neckCenterCount > 0 ? neckCenterSum / neckCenterCount : (pMinX + pMaxX) / 2;
        drawStartX = Math.round(centerX - pW / 2);
      }

      const scaledCanvas = createCanvas(pW, pH);
      const sCtx = scaledCanvas.getContext('2d');
      sCtx.drawImage(refImg, rMinX, refSampleStartY, rCropW, refSampleH, 0, 0, pW, pH);
      const sData = sCtx.getImageData(0, 0, pW, pH).data;

      // Composite only pixels inside the extracted prop contour [refRowLeft[refY]..refRowRight[refY]]
      // so zero rectangular studio backdrop pixels are ever drawn onto the scene
      for (let py = 0; py < pH; py++) {
        const refY = Math.min(
          refSampleEndY,
          Math.max(
            refSampleStartY,
            Math.round(refSampleStartY + (py / Math.max(1, pH - 1)) * (refSampleH - 1))
          )
        );
        const rL = refRowLeft[refY];
        const rR = refRowRight[refY];
        if (rR < rL) continue;

        const pxLeft = Math.floor(((rL - rMinX) / Math.max(1, rCropW - 1)) * (pW - 1));
        const pxRight = Math.ceil(((rR - rMinX) / Math.max(1, rCropW - 1)) * (pW - 1));
        const y = drawMinY + py;
        if (y < 0 || y >= H) continue;

        const wallSampleLeftX = Math.max(0, drawStartX + pxLeft - 6);
        const wallSampleRightX = Math.min(W - 1, drawStartX + pxRight + 6);
        const wLIdx = (y * W + wallSampleLeftX) * 4;
        const wRIdx = (y * W + wallSampleRightX) * 4;

        for (let px = Math.max(0, pxLeft); px <= Math.min(pW - 1, pxRight); px++) {
          const x = drawStartX + px;
          if (x < 0 || x >= W) continue;
          const di = (y * W + x) * 4;
          if (isMannequinPixelAt(di)) continue;
          // Respect foreground character occlusion on either side of the prop
          const rowOccY = Math.max(pMinY, Math.min(pMaxY, y));
          if (rightIsDarkOccluder[rowOccY] && x > rowRedMaxArr[rowOccY] + 1) continue;
          if (leftIsDarkOccluder[rowOccY] && x < rowRedMinArr[rowOccY] - 1) continue;

          const si = (py * pW + px) * 4;
          const sr = sData[si];
          const sg = sData[si + 1];
          const sb = sData[si + 2];

          const edgeDist = Math.min(
            px - pxLeft,
            pxRight - px,
            isTopCroppedVessel ? 999 : py,
            pH - 1 - py
          );
          const bottomCausticDamp =
            py >= pH * 0.95 ? Math.max(0.08, (pH - 1 - py) / Math.max(1, pH * 0.05)) : 1.0;
          const edgeFeather =
            Math.min(1.0, Math.max(0.15, (edgeDist + 1) / 3.0)) * bottomCausticDamp;

          let backR = data[di];
          let backG = data[di + 1];
          let backB = data[di + 2];
          if (y < pMinY && !isRightOccluded && !isLeftOccluded) {
            // Interpolate clean wall across the upper transparent glass neck/shoulders so any faint
            // 3D interior meniscus ring in beauty.png is removed strictly inside the glass contour
            const wt = (px - pxLeft) / Math.max(1, pxRight - pxLeft);
            backR = Math.round(data[wLIdx] * (1 - wt) + data[wRIdx] * wt);
            backG = Math.round(data[wLIdx + 1] * (1 - wt) + data[wRIdx + 1] * wt);
            backB = Math.round(data[wLIdx + 2] * (1 - wt) + data[wRIdx + 2] * wt);
          }

          const lum = (sr + sg + sb) / 3;
          const sat = Math.max(sr, sg, sb) - Math.min(sr, sg, sb);
          const isWine =
            py < pH * 0.94 && sr > sg * 1.25 && sr > sb * 1.25 && sat > 22 && lum < 165;

          if (isWine) {
            const alpha = 0.92 * edgeFeather;
            data[di] = Math.round(backR * (1 - alpha) + sr * 0.9 * alpha);
            data[di + 1] = Math.round(backG * (1 - alpha) + sg * 0.85 * alpha);
            data[di + 2] = Math.round(backB * (1 - alpha) + sb * 0.85 * alpha);
          } else {
            const centerNorm =
              1.0 -
              Math.abs(px - (pxLeft + pxRight) / 2) / Math.max(1, (pxRight - pxLeft) / 2);
            const highlight = Math.max(0, (lum - 135) / 110);
            const rimStrength = (1.0 - centerNorm) * 0.52 + highlight * 0.65;
            const alpha = Math.min(0.82, Math.max(0.24, rimStrength)) * edgeFeather;
            const warmR = Math.min(255, sr * 0.95);
            const warmG = Math.min(255, sg * 0.89);
            const warmB = Math.min(255, sb * 0.8);
            data[di] = Math.round(backR * (1 - alpha) + warmR * alpha);
            data[di + 1] = Math.round(backG * (1 - alpha) + warmG * alpha);
            data[di + 2] = Math.round(backB * (1 - alpha) + warmB * alpha);
          }
        }
      }

      const fullDrawnBox2d: [number, number, number, number] =
        isRightOccluded || isLeftOccluded
          ? [
              located.box2d[0],
              Number((drawMinY / H).toFixed(4)),
              located.box2d[2],
              Number(((drawMaxY + 1) / H).toFixed(4)),
            ]
          : [
              Number((Math.max(0, drawStartX) / W).toFixed(4)),
              Number((drawMinY / H).toFixed(4)),
              Number((Math.min(W, drawStartX + pW) / W).toFixed(4)),
              Number(((drawMaxY + 1) / H).toFixed(4)),
            ];
      prop.box2d = fullDrawnBox2d;
      (prop as any)._fullProxyBox2d = [...fullDrawnBox2d];

      ctx.putImageData(imgData, 0, 0);
      return canvas.toBuffer('image/png');
    } catch {
      return null;
    }
  }

  /**
   * Pre-composites a faint/transparent 3D glassware prop (e.g. `WINE_GLASS` or an empty crystal vessel
   * rendered with ultra-low EEVEE alpha) from its studio reference image (`prop.buffer`) into `prop.box2d`
   * on `currentImage` so the diffusion model sees a clear, refracting glass silhouette in `image_1`.
   */
  public async compositeFaintGlassPropFromReference(
    currentImage: Buffer,
    prop: ResolvedPropReference,
    idPassImage?: Buffer | null
  ): Promise<Buffer | null> {
    if (!prop.box2d || !Buffer.isBuffer(prop.buffer)) return null;
    try {
      const baseImg = await loadImage(currentImage);
      const refImg = await loadImage(prop.buffer);
      if (baseImg.width < 64 || baseImg.height < 64 || refImg.width < 64 || refImg.height < 64) {
        return null;
      }

      const W = baseImg.width;
      const H = baseImg.height;
      const canvas = createCanvas(W, H);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(baseImg, 0, 0);
      const imgData = ctx.getImageData(0, 0, W, H);
      const data = imgData.data;

      let idData: Uint8ClampedArray | null = null;
      if (idPassImage && Buffer.isBuffer(idPassImage)) {
        try {
          const idImg = await loadImage(idPassImage);
          if (idImg.width >= 32 && idImg.height >= 32) {
            const idCanvas = createCanvas(W, H);
            const idCtx = idCanvas.getContext('2d');
            idCtx.imageSmoothingEnabled = false;
            idCtx.drawImage(idImg, 0, 0, W, H);
            idData = idCtx.getImageData(0, 0, W, H).data;
          }
        } catch {
          idData = null;
        }
      }

      const isMannequinPixelAt = (idx: number): boolean =>
        Boolean(
          idData &&
            (this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'red') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'green') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'blue') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'yellow') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'purple') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'cyan'))
        );

      const rCanvas = createCanvas(refImg.width, refImg.height);
      const rCtx = rCanvas.getContext('2d');
      rCtx.drawImage(refImg, 0, 0);
      const rData = rCtx.getImageData(0, 0, refImg.width, refImg.height).data;

      const contour = this.extractPropContourFromReference(rData, refImg.width, refImg.height);
      if (!contour) return null;
      const { minX: rMinX, minY: rMinY, maxX: rMaxX, maxY: rMaxY, refRowLeft, refRowRight } = contour;
      const rCropW = rMaxX - rMinX + 1;
      const rCropH = rMaxY - rMinY + 1;

      const drawMinY = Math.max(0, Math.round(prop.box2d[1] * H));
      const drawMaxY = Math.min(H - 1, Math.round(prop.box2d[3] * H) - 1);
      const pH = Math.max(1, drawMaxY - drawMinY + 1);
      const boxW = Math.max(1, Math.round((prop.box2d[2] - prop.box2d[0]) * W));
      const aspectTargetW = Math.max(8, Math.round(pH * (rCropW / Math.max(1, rCropH))));
      const pW = Math.min(Math.round(boxW * 1.15), Math.max(boxW, aspectTargetW));
      const centerX = Math.round(((prop.box2d[0] + prop.box2d[2]) * 0.5) * W);
      const drawStartX = Math.round(centerX - pW / 2);

      const scaledCanvas = createCanvas(pW, pH);
      const sCtx = scaledCanvas.getContext('2d');
      sCtx.drawImage(refImg, rMinX, rMinY, rCropW, rCropH, 0, 0, pW, pH);
      const sData = sCtx.getImageData(0, 0, pW, pH).data;

      for (let py = 0; py < pH; py++) {
        const refY = Math.min(
          rMaxY,
          Math.max(rMinY, Math.round(rMinY + (py / Math.max(1, pH - 1)) * (rCropH - 1)))
        );
        const rL = refRowLeft[refY];
        const rR = refRowRight[refY];
        if (rR < rL) continue;

        const pxLeft = Math.floor(((rL - rMinX) / Math.max(1, rCropW - 1)) * (pW - 1));
        const pxRight = Math.ceil(((rR - rMinX) / Math.max(1, rCropW - 1)) * (pW - 1));
        const y = drawMinY + py;
        if (y < 0 || y >= H) continue;

        for (let px = Math.max(0, pxLeft); px <= Math.min(pW - 1, pxRight); px++) {
          const x = drawStartX + px;
          if (x < 0 || x >= W) continue;
          const di = (y * W + x) * 4;
          if (isMannequinPixelAt(di)) continue;

          const si = (py * pW + px) * 4;
          const sr = sData[si];
          const sg = sData[si + 1];
          const sb = sData[si + 2];

          const edgeDist = Math.min(px - pxLeft, pxRight - px, py, pH - 1 - py);
          const edgeFeather = Math.min(1.0, Math.max(0.15, (edgeDist + 1) / 3.0));

          const backR = data[di];
          const backG = data[di + 1];
          const backB = data[di + 2];

          const lum = (sr + sg + sb) / 3;
          const sat = Math.max(sr, sg, sb) - Math.min(sr, sg, sb);
          const isWine = sr > sg * 1.25 && sr > sb * 1.25 && sat > 22 && lum < 165;

          if (isWine) {
            const alpha = 0.9 * edgeFeather;
            data[di] = Math.round(backR * (1 - alpha) + sr * 0.9 * alpha);
            data[di + 1] = Math.round(backG * (1 - alpha) + sg * 0.85 * alpha);
            data[di + 2] = Math.round(backB * (1 - alpha) + sb * 0.85 * alpha);
          } else {
            const centerNorm =
              1.0 -
              Math.abs(px - (pxLeft + pxRight) / 2) / Math.max(1, (pxRight - pxLeft) / 2);
            const highlight = Math.max(0, (lum - 135) / 110);
            const rimStrength = (1.0 - centerNorm) * 0.52 + highlight * 0.65;
            const alpha = Math.min(0.8, Math.max(0.24, rimStrength)) * edgeFeather;
            const warmR = Math.min(255, sr * 0.95);
            const warmG = Math.min(255, sg * 0.89);
            const warmB = Math.min(255, sb * 0.8);
            data[di] = Math.round(backR * (1 - alpha) + warmR * alpha);
            data[di + 1] = Math.round(backG * (1 - alpha) + warmG * alpha);
            data[di + 2] = Math.round(backB * (1 - alpha) + warmB * alpha);
          }
        }
      }

      ctx.putImageData(imgData, 0, 0);
      return canvas.toBuffer('image/png');
    } catch {
      return null;
    }
  }

  /**
   * Pre-composites the front-facing bottle label, barcode sticker, dark-green glass, and concave
   * purple sediment punt from the studio prop reference (`BORDEAUX_BOTTLE/reference.png`) directly
   * onto a pitch-black 3D wine bottle mesh whose baked UV texture label faces 90° sideways to the left
   * (e.g. `shot_043`, `shot_028`, `shot_016`), while preserving 3D cylindrical shading and foreground
   * character occlusion.
   */
  public async compositeDarkBottleProxyFromReference(
    baseImage: Buffer,
    prop: ResolvedPropReference,
    idPassImage?: Buffer | null
  ): Promise<Buffer | null> {
    if (!prop.box2d) return null;
    try {
      const baseImg = await loadImage(baseImage);
      const refImg = await loadImage(prop.buffer);
      if (
        baseImg.width < 64 ||
        baseImg.height < 64 ||
        refImg.width < 32 ||
        refImg.height < 32
      ) {
        return null;
      }

      const W = baseImg.width;
      const H = baseImg.height;
      const canvas = createCanvas(W, H);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(baseImg, 0, 0);
      const imgData = ctx.getImageData(0, 0, W, H);
      const data = imgData.data;

      let idData: Uint8ClampedArray | null = null;
      if (idPassImage) {
        try {
          const idImg = await loadImage(idPassImage);
          if (idImg.width >= 32 && idImg.height >= 32) {
            const idCanvas = createCanvas(W, H);
            const idCtx = idCanvas.getContext('2d');
            idCtx.imageSmoothingEnabled = false;
            idCtx.drawImage(idImg, 0, 0, W, H);
            idData = idCtx.getImageData(0, 0, W, H).data;
          }
        } catch {
          idData = null;
        }
      }

      const isAnyMannequinIdPixel = (r: number, g: number, b: number, a: number): boolean =>
        this.pixelMatchesIdColor(r, g, b, a, 'red') ||
        this.pixelMatchesIdColor(r, g, b, a, 'green') ||
        this.pixelMatchesIdColor(r, g, b, a, 'blue') ||
        this.pixelMatchesIdColor(r, g, b, a, 'yellow') ||
        this.pixelMatchesIdColor(r, g, b, a, 'purple') ||
        this.pixelMatchesIdColor(r, g, b, a, 'cyan');

      const refCanvas = createCanvas(refImg.width, refImg.height);
      const refCtx = refCanvas.getContext('2d');
      refCtx.drawImage(refImg, 0, 0);
      const refData = refCtx.getImageData(0, 0, refImg.width, refImg.height).data;
      const fgBounds = this.extractPropContourFromReference(
        refData,
        refImg.width,
        refImg.height
      );
      if (!fgBounds) return null;
      const {
        minX: rMinX,
        minY: rMinY,
        maxX: rMaxX,
        maxY: rMaxY,
        refRowLeft,
        refRowRight,
      } = fgBounds;

      let maxBodySpan = 0;
      for (let ry = Math.round(rMinY + 0.45 * (rMaxY - rMinY)); ry <= rMaxY; ry++) {
        const span = refRowRight[ry] - refRowLeft[ry] + 1;
        if (span > maxBodySpan) maxBodySpan = span;
      }
      if (maxBodySpan < 8) maxBodySpan = rMaxX - rMinX + 1;
      const bodyLeft = Math.round((rMinX + rMaxX - maxBodySpan) / 2);
      const bodyRight = bodyLeft + maxBodySpan;

      const [x1, y1, x2, y2] = prop.box2d;
      const bx1 = Math.max(0, Math.floor((x1 - 0.01) * W));
      const by1 = Math.max(0, Math.floor(y1 * H));
      const bx2 = Math.min(W - 1, Math.ceil((x2 + 0.01) * W));
      const by2 = Math.min(H - 1, Math.ceil(y2 * H));

      const rowMinX = new Int32Array(H).fill(W);
      const rowMaxX = new Int32Array(H).fill(-1);
      let pMinY = H;
      let pMaxY = -1;

      for (let y = by1; y <= by2; y++) {
        for (let x = bx1; x <= bx2; x++) {
          const idx = (y * W + x) * 4;
          if (idData && isAnyMannequinIdPixel(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3])) {
            continue;
          }
          const r = data[idx];
          const g = data[idx + 1];
          const b = data[idx + 2];
          const lum = (r + g + b) / 3;
          const sat = Math.max(r, g, b) - Math.min(r, g, b);
          // Skip bright saturated mannequin pixels (e.g. Miller's red hand/arm overlapping in shot_028)
          if (sat > 65 && r > 110) continue;
          const isDarkCore = lum < 24 && Math.abs(r - g) <= 10 && Math.abs(g - b) <= 10;
          const isSidewaysWhiteLabel =
            lum > 110 && sat < 35 && x <= bx1 + Math.round(0.35 * (bx2 - bx1));
          if (isDarkCore || isSidewaysWhiteLabel) {
            if (x < rowMinX[y]) rowMinX[y] = x;
            if (x > rowMaxX[y]) rowMaxX[y] = x;
          }
        }
        if (rowMaxX[y] - rowMinX[y] >= Math.max(4, Math.round(0.012 * W))) {
          if (y < pMinY) pMinY = y;
          if (y > pMaxY) pMaxY = y;
        } else {
          rowMinX[y] = W;
          rowMaxX[y] = -1;
        }
      }

      if (pMaxY - pMinY < 10) return null;

      const isTopCropped = y1 <= 0.02 && y2 < 0.96;
      const bottomCrop = Math.max(0, Math.min(0.45, prop.bottomCropFraction ?? 0));
      const fullRefH = Math.max(1, rMaxY - rMinY);
      let rCropMinY = rMinY;
      let rCropMaxY = rMaxY;
      if (isTopCropped) {
        const visibleHeightFraction = Math.max(0.42, Math.min(0.62, (y2 - y1) * 0.62));
        rCropMinY = Math.min(
          rMaxY - 8,
          Math.round(rMaxY - visibleHeightFraction * fullRefH)
        );
      } else if (bottomCrop > 0.01) {
        rCropMaxY = Math.max(rMinY + 8, Math.round(rMaxY - bottomCrop * fullRefH));
      }

      for (let y = pMinY; y <= pMaxY; y++) {
        const rL = rowMinX[y];
        const rR = rowMaxX[y];
        if (rR <= rL) continue;
        const rowW = rR - rL;
        const vNorm = (y - pMinY) / Math.max(1, pMaxY - pMinY);
        const refY = Math.min(
          rCropMaxY,
          Math.max(rCropMinY, Math.round(rCropMinY + vNorm * (rCropMaxY - rCropMinY)))
        );
        const refContourL = refRowLeft[refY] <= refRowRight[refY] ? refRowLeft[refY] : bodyLeft;
        const refContourR = refRowLeft[refY] <= refRowRight[refY] ? refRowRight[refY] : bodyRight;
        const refSpan = refContourR - refContourL;
        const useL = refSpan >= maxBodySpan * 0.82 ? bodyLeft : refContourL;
        const useR = refSpan >= maxBodySpan * 0.82 ? bodyRight : refContourR;

        for (let x = rL; x <= rR; x++) {
          const di = (y * W + x) * 4;
          if (idData && isAnyMannequinIdPixel(idData[di], idData[di + 1], idData[di + 2], idData[di + 3])) {
            continue;
          }
          const u = (x - rL) / Math.max(1, rowW);
          const refX = Math.min(
            refImg.width - 1,
            Math.max(0, Math.round(useL + u * (useR - useL)))
          );
          const si = (refY * refImg.width + refX) * 4;
          const sr = refData[si];
          const sg = refData[si + 1];
          const sb = refData[si + 2];

          const cylShade = 0.56 + 0.46 * Math.sin(Math.max(0, Math.min(1, u)) * Math.PI);
          const spec = Math.exp(-Math.pow((u - 0.24) / 0.06, 2)) * 20;
          const edgeDist = Math.min(x - rL, rR - x, y - pMinY, pMaxY - y);
          const alpha = Math.min(0.95, Math.max(0.25, (edgeDist + 1) / 3.0));

          const targetR = Math.min(255, Math.round(sr * cylShade * 0.96 + spec));
          const targetG = Math.min(255, Math.round(sg * cylShade * 0.93 + spec * 0.95));
          const targetB = Math.min(255, Math.round(sb * cylShade * 0.88 + spec * 0.85));

          data[di] = Math.round(data[di] * (1 - alpha) + targetR * alpha);
          data[di + 1] = Math.round(data[di + 1] * (1 - alpha) + targetG * alpha);
          data[di + 2] = Math.round(data[di + 2] * (1 - alpha) + targetB * alpha);
        }
      }

      ctx.putImageData(imgData, 0, 0);
      return canvas.toBuffer('image/png');
    } catch {
      return null;
    }
  }

  /**
   * Detects whether an edited candidate image stretched or grew a prop vertically above its
   * `beauty.png` top boundary (`box2d[1]`) into the background wall area `[box2d[1] - 0.16, box2d[1] - 0.025]`.
   * Uses scanline-relative horizontal contrast against the adjacent clean wall (`box2d[2] + 0.05` or `box2d[0] - 0.05`)
   * so global lighting or color-temperature changes on the wall do not trigger false positives.
   */
  public async hasPropVerticalOverflow(
    beforeImage: Buffer,
    afterImage: Buffer,
    box2d?: [number, number, number, number]
  ): Promise<boolean> {
    if (!box2d) return false;
    try {
      const [x1, y1, x2] = box2d;
      if (y1 < 0.15) return false;

      const bImg = await loadImage(beforeImage);
      const aImg = await loadImage(afterImage);
      if (
        bImg.width < 64 ||
        bImg.height < 64 ||
        aImg.width < 64 ||
        aImg.height < 64
      ) {
        return false;
      }

      const W = aImg.width;
      const H = aImg.height;
      const bCanvas = createCanvas(W, H);
      const bCtx = bCanvas.getContext('2d');
      bCtx.drawImage(bImg, 0, 0, W, H);
      const bData = bCtx.getImageData(0, 0, W, H).data;

      const aCanvas = createCanvas(W, H);
      const aCtx = aCanvas.getContext('2d');
      aCtx.drawImage(aImg, 0, 0, W, H);
      const aData = aCtx.getImageData(0, 0, W, H).data;

      const checkY1 = Math.max(0, Math.floor((y1 - 0.16) * H));
      const checkY2 = Math.max(checkY1 + 1, Math.floor((y1 - 0.025) * H));
      const checkX1 = Math.max(0, Math.floor((x1 + 0.01) * W));
      const checkX2 = Math.min(W - 1, Math.ceil((x2 - 0.01) * W));
      if (checkX2 <= checkX1 || checkY2 <= checkY1) return false;

      // Choose a clean wall reference column just outside the prop's horizontal span
      const refNormX = x2 + 0.05 < 0.96 ? x2 + 0.05 : Math.max(0.04, x1 - 0.05);
      const refX = Math.max(0, Math.min(W - 1, Math.round(refNormX * W)));

      let total = 0;
      let anomaly = 0;
      for (let y = checkY1; y < checkY2; y++) {
        const refIdx = (y * W + refX) * 4;
        const bRefR = bData[refIdx];
        const bRefG = bData[refIdx + 1];
        const bRefB = bData[refIdx + 2];
        const aRefR = aData[refIdx];
        const aRefG = aData[refIdx + 1];
        const aRefB = aData[refIdx + 2];

        for (let x = checkX1; x < checkX2; x++) {
          total++;
          const idx = (y * W + x) * 4;
          const dR = Math.abs(aData[idx] - aRefR - (bData[idx] - bRefR));
          const dG = Math.abs(aData[idx + 1] - aRefG - (bData[idx + 1] - bRefG));
          const dB = Math.abs(aData[idx + 2] - aRefB - (bData[idx + 2] - bRefB));
          if (dR + dG + dB > 55) {
            anomaly++;
          }
        }
      }

      return total > 0 && anomaly / total > 0.055;
    } catch {
      return false;
    }
  }

  /**
   * Detects whether an edited character image stretched or grew the character's head/hair
   * vertically above its `box2d[1]` skull-top boundary into the open background/doorway headroom
   * `[box2d[1] - 0.09, box2d[1] - 0.025]`.
   * Uses scanline-relative horizontal contrast against an adjacent reference column so global
   * lighting or color-temperature shifts do not trigger false positives.
   */
  public async hasCharacterHeadOverflow(
    beforeImage: Buffer,
    afterImage: Buffer,
    box2d?: [number, number, number, number],
    options?: { mode?: 'character_replace' | 'realism_upgrade' }
  ): Promise<boolean> {
    if (!box2d || box2d.length !== 4) return false;
    try {
      const [x1, y1, x2, y2] = box2d;
      if (y1 < 0.12 && y2 > 0.92) return false;

      const isRealismMode = options?.mode === 'realism_upgrade';
      const headDiffThreshold = isRealismMode ? 95 : 55;
      const headTotalRatio = isRealismMode ? 0.35 : 0.18;
      const headCenterRatio = isRealismMode ? 0.40 : 0.22;
      const headNearCoreRatio = isRealismMode ? 0.45 : 0.28;
      const footDiffThreshold = isRealismMode ? 105 : 65;
      const footRatioThreshold = isRealismMode ? 0.40 : 0.25;

      const bImg = await loadImage(beforeImage);
      const aImg = await loadImage(afterImage);
      if (
        bImg.width < 64 ||
        bImg.height < 64 ||
        aImg.width < 64 ||
        aImg.height < 64
      ) {
        return false;
      }

      const W = aImg.width;
      const H = aImg.height;
      const bCanvas = createCanvas(W, H);
      const bCtx = bCanvas.getContext('2d');
      bCtx.drawImage(bImg, 0, 0, W, H);
      const bData = bCtx.getImageData(0, 0, W, H).data;

      const aCanvas = createCanvas(W, H);
      const aCtx = aCanvas.getContext('2d');
      aCtx.drawImage(aImg, 0, 0, W, H);
      const aData = aCtx.getImageData(0, 0, W, H).data;

      const refCols = [x1 - 0.05, x1 - 0.11, x2 + 0.05, x2 + 0.11]
        .filter((nx) => nx >= 0.02 && nx <= 0.98)
        .map((nx) => Math.max(0, Math.min(W - 1, Math.round(nx * W))));
      if (refCols.length === 0) {
        refCols.push(Math.max(0, Math.min(W - 1, Math.round((x2 + 0.05 < 0.96 ? x2 + 0.05 : Math.max(0.04, x1 - 0.05)) * W))));
      }

      const getScanlineShift = (y: number): [number, number, number] => {
        let bestDiff = Infinity;
        let sR = 0;
        let sG = 0;
        let sB = 0;
        for (const rx of refCols) {
          const rIdx = (y * W + rx) * 4;
          const dr = aData[rIdx] - bData[rIdx];
          const dg = aData[rIdx + 1] - bData[rIdx + 1];
          const db = aData[rIdx + 2] - bData[rIdx + 2];
          const diff = Math.abs(dr) + Math.abs(dg) + Math.abs(db);
          if (diff < bestDiff) {
            bestDiff = diff;
            sR = Math.max(-35, Math.min(35, dr));
            sG = Math.max(-35, Math.min(35, dg));
            sB = Math.max(-35, Math.min(35, db));
          }
        }
        return [sR, sG, sB];
      };

      const boxW = Math.max(0.01, x2 - x1);

      // 1. Check head-crown upward overflow into open wall/doorway headroom above y1
      if (y1 >= 0.12) {
        const checkY1 = Math.max(0, Math.floor((y1 - 0.09) * H));
        const checkY2 = Math.max(checkY1 + 1, Math.floor((y1 - 0.02) * H));
        const nearY1 = Math.max(checkY1, Math.floor((y1 - 0.055) * H));
        const checkX1 = Math.max(0, Math.floor((x1 - 0.01) * W));
        const checkX2 = Math.min(W - 1, Math.ceil((x2 + 0.01) * W));
        const centerX1 = Math.max(checkX1, Math.floor((x1 + 0.15 * boxW) * W));
        const centerX2 = Math.min(checkX2, Math.ceil((x2 - 0.15 * boxW) * W));
        const coreX1 = Math.max(checkX1, Math.floor((x1 + 0.22 * boxW) * W));
        const coreX2 = Math.min(checkX2, Math.ceil((x2 - 0.22 * boxW) * W));

        if (checkX2 > checkX1 && checkY2 > checkY1) {
          let total = 0;
          let anomaly = 0;
          let centerTotal = 0;
          let centerAnomaly = 0;
          let nearCoreTotal = 0;
          let nearCoreAnomaly = 0;
          for (let y = checkY1; y < checkY2; y++) {
            const [sR, sG, sB] = getScanlineShift(y);
            for (let x = checkX1; x < checkX2; x++) {
              total++;
              const inCenter = x >= centerX1 && x <= centerX2;
              const inNearCore = y >= nearY1 && x >= coreX1 && x <= coreX2;
              if (inCenter) centerTotal++;
              if (inNearCore) nearCoreTotal++;
              const idx = (y * W + x) * 4;
              const dR = Math.abs(aData[idx] - bData[idx] - sR);
              const dG = Math.abs(aData[idx + 1] - bData[idx + 1] - sG);
              const dB = Math.abs(aData[idx + 2] - bData[idx + 2] - sB);
              if (dR + dG + dB > headDiffThreshold) {
                anomaly++;
                if (inCenter) centerAnomaly++;
                if (inNearCore) nearCoreAnomaly++;
              }
            }
          }
          if (
            (total > 0 && anomaly / total > headTotalRatio) ||
            (centerTotal > 0 && centerAnomaly / centerTotal > headCenterRatio) ||
            (nearCoreTotal > 0 && nearCoreAnomaly / nearCoreTotal > headNearCoreRatio)
          ) {
            return true;
          }
        }
      }

      // 2. Check foot/leg downward overflow below y2 for non-bottom-cropped background/midground characters
      if (y2 <= 0.92) {
        const footY1 = Math.min(H - 2, Math.ceil((y2 + 0.025) * H));
        const footY2 = Math.min(H - 1, Math.ceil(Math.min(0.97, y2 + 0.10) * H));
        const footX1 = Math.max(0, Math.floor((x1 + 0.10 * boxW) * W));
        const footX2 = Math.min(W - 1, Math.ceil((x2 - 0.10 * boxW) * W));
        if (footX2 > footX1 && footY2 > footY1) {
          let footTotal = 0;
          let footAnomaly = 0;
          for (let y = footY1; y < footY2; y++) {
            const [sR, sG, sB] = getScanlineShift(y);
            for (let x = footX1; x < footX2; x++) {
              footTotal++;
              const idx = (y * W + x) * 4;
              const bR = bData[idx];
              const bG = bData[idx + 1];
              const bB = bData[idx + 2];
              const dR = Math.abs(aData[idx] - bR - sR);
              const dG = Math.abs(aData[idx + 1] - bG - sG);
              const dB = Math.abs(aData[idx + 2] - bB - sB);
              const diff = dR + dG + dB;
              const aLuma = 0.299 * aData[idx] + 0.587 * aData[idx + 1] + 0.114 * aData[idx + 2];
              // Ignore EEVEE colored mannequin specular reflection on glossy wood floor turning into normal floor shadow
              const isGreenOrRedFloorReflectionCleanup =
                ((bG > bB + 32 && bR > bB + 32) || (bR > bG + 40 && bR > bB + 45)) &&
                aData[idx] >= aData[idx + 1] &&
                aData[idx + 1] >= aData[idx + 2] &&
                aLuma >= 18 &&
                diff < 115;
              if (diff > footDiffThreshold && !isGreenOrRedFloorReflectionCleanup) {
                footAnomaly++;
              }
            }
          }
          if (footTotal > 0 && footAnomaly / footTotal > footRatioThreshold) {
            return true;
          }
        }
      }

      return false;
    } catch {
      return false;
    }
  }

  private static matchesMannequinIdColor(r: number, g: number, b: number, cName?: string): boolean {
    const c = (cName || '').toLowerCase();
    if (c === 'green') return g > 95 && g > r * 1.25 && g > b * 1.25;
    if (c === 'red') return r > 95 && r > g * 1.25 && r > b * 1.25;
    if (c === 'blue') return b > 95 && b > r * 1.25 && b > g * 1.25;
    if (c === 'yellow') return r > 120 && g > 120 && b < 80;
    if (c === 'cyan') return g > 120 && b > 120 && r < 80;
    if (c === 'magenta' || c === 'purple') return r > 120 && b > 120 && g < 80;
    return false;
  }

  private static matchesMannequinBeautyColor(r: number, g: number, b: number, cName?: string): boolean {
    const c = (cName || '').toLowerCase();
    if (c === 'red') {
      // Filmic AgX red mannequins preserve nearly balanced G/B channels or strong R-G separation relative to G-B,
      // whereas oak/walnut wood has much stronger yellow/green channel bias.
      return r > 95 && r - g >= 35 && r - b >= 40 && (g - b <= 24 || b >= g * 0.72 || r - g >= (g - b) * 3.0);
    }
    if (c === 'green') {
      return g > 70 && ((g > r * 1.12 && g > b * 1.15) || (g >= 180 && g - r >= 12 && g - b >= 12));
    }
    if (c === 'blue') {
      return b > 68 && ((b > r * 1.18 && b > g * 1.12) || (b >= 180 && b - r >= 12 && b - g >= 12));
    }
    if (c === 'yellow') return r > 105 && g > 105 && r > b + 40 && g > b + 40;
    if (c === 'purple' || c === 'magenta') return r > 85 && b > 85 && r > g + 30 && b > g + 30;
    if (c === 'cyan') return g > 95 && b > 95 && g > r + 40 && b > r + 40;
    return false;
  }

  /**
   * Analyzes which pixels of a character's `id_pass` mask are actually visible (unoccluded by
   * foreground furniture/walls) in `beautyImage`, along with their visible bounding box, visible
   * fraction, whether the head is hidden, and the 90th-percentile near depth value (`depth.png`,
   * where brighter pixels are closer to the camera).
   */
  public async analyzeVisibleMannequinMask(
    beautyImage: Buffer | null | undefined,
    idPassBuffer: Buffer | null | undefined,
    depthBuffer: Buffer | null | undefined,
    charBox?: [number, number, number, number],
    targetColor?: string
  ): Promise<{
    width: number;
    height: number;
    visibleMask: Uint8Array | null;
    idMask: Uint8Array | null;
    depthData: Uint8ClampedArray | null;
    visibleBox: [number, number, number, number] | null;
    visibleFraction: number;
    isHeadOccluded: boolean;
    mannequinNearDepth: number | null;
  }> {
    const emptyResult = {
      width: 0,
      height: 0,
      visibleMask: null,
      idMask: null,
      depthData: null,
      visibleBox: null,
      visibleFraction: 1,
      isHeadOccluded: false,
      mannequinNearDepth: null,
    };
    if (!idPassBuffer || !targetColor) return emptyResult;
    try {
      const idImg = await loadImage(idPassBuffer);
      const beautyImg = beautyImage ? await loadImage(beautyImage).catch(() => null) : null;
      const depthImg = depthBuffer ? await loadImage(depthBuffer).catch(() => null) : null;
      const W = beautyImg?.width || idImg.width;
      const H = beautyImg?.height || idImg.height;
      if (W < 32 || H < 32) return emptyResult;

      const idCanvas = createCanvas(W, H);
      const idCtx = idCanvas.getContext('2d');
      idCtx.drawImage(idImg, 0, 0, W, H);
      const idData = idCtx.getImageData(0, 0, W, H).data;

      let bData: Uint8ClampedArray | null = null;
      if (beautyImg) {
        const bCanvas = createCanvas(W, H);
        const bCtx = bCanvas.getContext('2d');
        bCtx.drawImage(beautyImg, 0, 0, W, H);
        bData = bCtx.getImageData(0, 0, W, H).data;
      }

      let dData: Uint8ClampedArray | null = null;
      if (depthImg) {
        const dCanvas = createCanvas(W, H);
        const dCtx = dCanvas.getContext('2d');
        dCtx.drawImage(depthImg, 0, 0, W, H);
        dData = dCtx.getImageData(0, 0, W, H).data;
      }

      const idMask = new Uint8Array(W * H);
      const visMask = new Uint8Array(W * H);
      let idCount = 0;
      let visCount = 0;
      let minX = W;
      let minY = H;
      let maxX = -1;
      let maxY = -1;

      for (let y = 0; y < H; y++) {
        for (let x = 0; x < W; x++) {
          const p = y * W + x;
          const idx = p * 4;
          if (idData[idx + 3] < 40) continue;
          if (!MannequinEditor.matchesMannequinIdColor(idData[idx], idData[idx + 1], idData[idx + 2], targetColor)) {
            continue;
          }
          idMask[p] = 1;
          idCount++;
          const isVis =
            !bData || MannequinEditor.matchesMannequinBeautyColor(bData[idx], bData[idx + 1], bData[idx + 2], targetColor);
          if (isVis) {
            visMask[p] = 1;
            visCount++;
            if (x < minX) minX = x;
            if (y < minY) minY = y;
            if (x > maxX) maxX = x;
            if (y > maxY) maxY = y;
          }
        }
      }

      if (idCount === 0) {
        return { ...emptyResult, width: W, height: H, depthData: dData };
      }

      // If beauty match rejected all pixels (e.g., stylized tint shift), fall back to full ID mask
      const effectiveVisMask = visCount >= 16 ? visMask : idMask;
      const effectiveVisCount = visCount >= 16 ? visCount : idCount;
      if (visCount < 16) {
        minX = W;
        minY = H;
        maxX = -1;
        maxY = -1;
        for (let y = 0; y < H; y++) {
          for (let x = 0; x < W; x++) {
            if (!effectiveVisMask[y * W + x]) continue;
            if (x < minX) minX = x;
            if (y < minY) minY = y;
            if (x > maxX) maxX = x;
            if (y > maxY) maxY = y;
          }
        }
      }

      let mannequinNearDepth: number | null = null;
      if (dData && effectiveVisCount > 0) {
        const samples: number[] = [];
        const step = Math.max(1, Math.floor(effectiveVisCount / 1500));
        let seen = 0;
        for (let p = 0; p < W * H; p++) {
          if (!effectiveVisMask[p]) continue;
          if (seen % step === 0) {
            samples.push(dData[p * 4]);
          }
          seen++;
        }
        if (samples.length > 0) {
          samples.sort((a, b) => a - b);
          mannequinNearDepth = samples[Math.min(samples.length - 1, Math.floor(samples.length * 0.9))];
        }
      }

      // Rescue any ID-mask pixels rejected solely by strict beauty color thresholds when depth proves
      // they are NOT behind a closer foreground occluder.
      let finalVisCount = effectiveVisCount;
      if (dData && mannequinNearDepth !== null && visCount >= 16) {
        for (let y = 0; y < H; y++) {
          for (let x = 0; x < W; x++) {
            const p = y * W + x;
            if (idMask[p] !== 1 || effectiveVisMask[p] === 1) continue;
            if (dData[p * 4] <= mannequinNearDepth + 4) {
              effectiveVisMask[p] = 1;
              finalVisCount++;
              if (x < minX) minX = x;
              if (y < minY) minY = y;
              if (x > maxX) maxX = x;
              if (y > maxY) maxY = y;
            }
          }
        }
      }

      const visibleBox: [number, number, number, number] | null =
        maxX >= minX && maxY >= minY
          ? [
              Number((minX / W).toFixed(4)),
              Number((minY / H).toFixed(4)),
              Number(((maxX + 1) / W).toFixed(4)),
              Number(((maxY + 1) / H).toFixed(4)),
            ]
          : null;
      const pixelVisFraction = visCount >= 16 ? Math.min(1, finalVisCount / Math.max(1, idCount)) : 1;
      // When id_pass.png is holdout-occluded (furniture already clipped out), pixelVisFraction == 1.0,
      // so also measure visible vertical span against the full projected 3D box (entry.box_2d).
      let boxHeightCoverage = 1;
      if (visibleBox && charBox && charBox.length === 4) {
        const metaH = Math.max(0.02, charBox[3] - charBox[1]);
        const visH = Math.max(0, visibleBox[3] - visibleBox[1]);
        boxHeightCoverage = Math.min(1, visH / metaH);
      }
      const visibleFraction = Math.min(pixelVisFraction, boxHeightCoverage);
      const isHeadOccluded =
        Boolean(visibleBox && charBox && charBox.length === 4) &&
        visibleFraction < 0.28 &&
        visibleBox![1] > charBox![1] + 0.3 * Math.max(0.02, charBox![3] - charBox![1]);

      return {
        width: W,
        height: H,
        visibleMask: effectiveVisMask,
        idMask,
        depthData: dData,
        visibleBox,
        visibleFraction,
        isHeadOccluded,
        mannequinNearDepth,
      };
    } catch {
      return emptyResult;
    }
  }

  /**
   * Computes a tight 16:9 normalized sub-frame crop `[cropX1, cropY1, cropX2, cropY2]` around a
   * character's 2D bounding box `[x1, y1, x2, y2]` when the character occupies `<= 86%` of the
   * frame height. Because the character spans ~85–92% of the cropped sub-frame's vertical height
   * (matching the scale of the full-body Character Reference Sheet `image_2`), the image model has
   * zero incentive to inflate the character and is physically prevented from stretching the head
   * above `cropY1` (`y1 - topMargin`) or feet below `cropY2` (`y2 + bottomMargin`).
   * Optional `minCropSpan` enforces a minimum normalized crop width/height so tiny distant
   * mannequins keep enough architectural context for accurate scale.
   */
  public computeCharacterSubframeCrop(
    box2d?: [number, number, number, number],
    isBottomCropped?: boolean,
    minCropSpan = 0
  ): [number, number, number, number] | null {
    if (!box2d || box2d.length !== 4) return null;
    const [x1, y1, x2, y2] = box2d;
    const boxW = Math.max(0.01, x2 - x1);
    const boxH = Math.max(0.01, y2 - y1);
    const bottomCropped = isBottomCropped ?? y2 >= 0.94;
    const topMargin = Math.min(y1, Math.max(0.024, 0.065 * boxH));
    const bottomMargin = bottomCropped
      ? Math.max(0, 1.0 - y2)
      : Math.min(1.0 - y2, Math.max(0.02, 0.055 * boxH));
    let cropY1 = Math.max(0, y1 - topMargin);
    let cropY2 = Math.min(1.0, y2 + bottomMargin);
    let cropH = cropY2 - cropY1;
    let cropW = Math.min(1.0, Math.max(cropH, boxW / 0.65));
    if (minCropSpan > 0) {
      const minSpan = Math.max(0.25, Math.min(0.75, minCropSpan));
      if (cropH < minSpan) {
        const midY = (cropY1 + cropY2) * 0.5;
        cropH = minSpan;
        if (bottomCropped) {
          cropY2 = 1.0;
          cropY1 = Math.max(0, 1.0 - cropH);
        } else {
          cropY1 = Math.max(0, Math.min(1.0 - cropH, midY - cropH * 0.5));
          cropY2 = Math.min(1.0, cropY1 + cropH);
        }
      }
      cropW = Math.min(1.0, Math.max(cropW, cropH, minSpan));
    }
    if (cropH > 0.86 || cropW > 0.86) return null;
    const centerX = (x1 + x2) / 2;
    const cropX1 = Math.max(0, Math.min(1.0 - cropW, centerX - cropW / 2));
    const cropX2 = Math.min(1.0, cropX1 + cropW);
    return [
      Number(cropX1.toFixed(4)),
      Number(cropY1.toFixed(4)),
      Number(cropX2.toFixed(4)),
      Number(cropY2.toFixed(4)),
    ];
  }

  /**
   * Crops a normalized sub-frame `[cropX1, cropY1, cropX2, cropY2]` from `imageBuffer` into a
   * 16:9 canvas buffer suitable for `editMannequin`.
   */
  private async cropImageToSubframe(
    imageBuffer: Buffer,
    cropBox: [number, number, number, number]
  ): Promise<Buffer | null> {
    try {
      const img = await loadImage(imageBuffer);
      if (img.width < 64 || img.height < 64) return null;
      const [cx1, cy1, cx2, cy2] = cropBox;
      const sx = Math.max(0, Math.floor(cx1 * img.width));
      const sy = Math.max(0, Math.floor(cy1 * img.height));
      const sw = Math.max(1, Math.min(img.width - sx, Math.ceil((cx2 - cx1) * img.width)));
      const sh = Math.max(1, Math.min(img.height - sy, Math.ceil((cy2 - cy1) * img.height)));
      const outW = Math.min(1376, img.width);
      const outH = Math.min(768, img.height);
      const canvas = createCanvas(outW, outH);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(img, sx, sy, sw, sh, 0, 0, outW, outH);
      return canvas.toBuffer('image/png');
    } catch {
      return null;
    }
  }

  /**
   * Composites an edited 16:9 sub-frame (`editedCropBuffer`) back into its exact `[cropX1, cropY1, cropX2, cropY2]`
   * region on `baseImageBuffer` with cosine edge feathering, per-scanline color-shift matching,
   * optional ID-pass silhouette halo masking, depth-based foreground occluder protection,
   * and protection of any adjacent characters' bounding boxes / ID-pass masks.
   */
  public async compositeSubframeCharacterEdit(
    baseImageBuffer: Buffer,
    editedCropBuffer: Buffer,
    cropBox: [number, number, number, number],
    charBox: [number, number, number, number],
    idPassBuffer?: Buffer | null,
    targetColor?: string,
    otherCharBoxes?: Array<{ box2d: [number, number, number, number]; color?: string }>,
    compositeOptions?: { beautyImageBuffer?: Buffer | null; depthBuffer?: Buffer | null }
  ): Promise<Buffer> {
    try {
      const baseImg = await loadImage(baseImageBuffer);
      const cropImg = await loadImage(editedCropBuffer);
      if (baseImg.width < 64 || baseImg.height < 64 || cropImg.width < 32 || cropImg.height < 32) {
        return editedCropBuffer;
      }

      const W = baseImg.width;
      const H = baseImg.height;
      const [cropX1, cropY1, cropX2, cropY2] = cropBox;
      const [x1, y1, x2, y2] = charBox;

      const px1 = Math.max(0, Math.floor(cropX1 * W));
      const py1 = Math.max(0, Math.floor(cropY1 * H));
      const px2 = Math.min(W, Math.ceil(cropX2 * W));
      const py2 = Math.min(H, Math.ceil(cropY2 * H));
      const pW = Math.max(1, px2 - px1);
      const pH = Math.max(1, py2 - py1);

      const outCanvas = createCanvas(W, H);
      const outCtx = outCanvas.getContext('2d');
      outCtx.drawImage(baseImg, 0, 0, W, H);
      const outImgData = outCtx.getImageData(0, 0, W, H);
      const baseData = outImgData.data;

      const scaledCropCanvas = createCanvas(pW, pH);
      const scaledCropCtx = scaledCropCanvas.getContext('2d');
      scaledCropCtx.drawImage(cropImg, 0, 0, pW, pH);
      const cropData = scaledCropCtx.getImageData(0, 0, pW, pH).data;

      let idData: Uint8ClampedArray | null = null;
      if (idPassBuffer) {
        try {
          const idImg = await loadImage(idPassBuffer);
          const idCanvas = createCanvas(W, H);
          const idCtx = idCanvas.getContext('2d');
          idCtx.drawImage(idImg, 0, 0, W, H);
          idData = idCtx.getImageData(0, 0, W, H).data;
        } catch {
          idData = null;
        }
      }

      const maskInfo =
        idData && targetColor
          ? await this.analyzeVisibleMannequinMask(
              compositeOptions?.beautyImageBuffer ?? null,
              idPassBuffer,
              compositeOptions?.depthBuffer ?? null,
              charBox,
              targetColor
            )
          : null;
      const visMask = maskInfo?.visibleMask || null;
      const depthData = maskInfo?.depthData || null;
      const mannequinNearDepth = maskInfo?.mannequinNearDepth ?? null;
      const effVisBox = maskInfo?.visibleBox || charBox;

      const boxW = Math.max(0.01, x2 - x1);
      const padNormX = Math.max(0.055, 0.65 * boxW);
      let bNormX1 = Math.max(cropX1, x1 - padNormX);
      let bNormX2 = Math.min(cropX2, x2 + padNormX);

      if (Array.isArray(otherCharBoxes)) {
        for (const other of otherCharBoxes) {
          if (!other?.box2d || other.box2d.length !== 4) continue;
          const [ox1, , ox2] = other.box2d;
          if (ox2 <= x1 + 0.015) {
            bNormX1 = Math.max(bNormX1, (ox2 + x1) / 2 - 0.005);
          } else if (ox1 >= x2 - 0.015) {
            bNormX2 = Math.min(bNormX2, (x2 + ox1) / 2 + 0.005);
          }
        }
      }

      const bx1 = Math.max(px1, Math.floor(bNormX1 * W));
      const bx2 = Math.min(px2, Math.ceil(bNormX2 * W));
      const coreX1 = Math.max(bx1, Math.floor((x1 - 0.012) * W));
      const coreX2 = Math.min(bx2, Math.ceil((x2 + 0.012) * W));
      const coreY1 = Math.max(py1, Math.floor((y1 - 0.012) * H));
      const coreY2 = Math.min(py2, Math.ceil((y2 + 0.01) * H));
      const tightX1 = Math.max(bx1, Math.floor((x1 - 0.025) * W));
      const tightX2 = Math.min(bx2, Math.ceil((x2 + 0.025) * W));
      const tightY1 = Math.max(py1, Math.floor((y1 - 0.025) * H));
      const tightY2 = Math.min(py2, Math.ceil((y2 + 0.02) * H));

      const featherX = Math.max(6, Math.min(Math.floor((bx2 - bx1) * 0.22), Math.round(0.022 * W)));
      const featherY = Math.max(8, Math.min(Math.floor(pH * 0.16), Math.round(0.03 * H)));

      // When visible ID-pass silhouette is available, compute a Chamfer distance field inside [px1..px2, py1..py2]
      // so edits are masked cleanly around the visible character halo and foreground occluders in depth.png are protected.
      let haloWeightField: Float32Array | null = null;
      let fgOccluderAlphaField: Float32Array | null = null;
      if (visMask) {
        const cropArea = pW * pH;
        const INF = 1e6;
        const distField = new Float32Array(cropArea);
        const visBoxW_px = Math.max(8, (effVisBox[2] - effVisBox[0]) * W);

        for (let y = py1; y < py2; y++) {
          const cy = y - py1;
          for (let x = px1; x < px2; x++) {
            const cx = x - px1;
            const cPos = cy * pW + cx;
            distField[cPos] = visMask[y * W + x] === 1 ? 0 : INF;
          }
        }
        // Two-pass L1 chamfer distance transform in O(pW * pH)
        for (let cy = 0; cy < pH; cy++) {
          const row = cy * pW;
          for (let cx = 0; cx < pW; cx++) {
            let d = distField[row + cx];
            if (cx > 0) d = Math.min(d, distField[row + cx - 1] + 1);
            if (cy > 0) d = Math.min(d, distField[(cy - 1) * pW + cx] + 1);
            distField[row + cx] = d;
          }
        }
        for (let cy = pH - 1; cy >= 0; cy--) {
          const row = cy * pW;
          for (let cx = pW - 1; cx >= 0; cx--) {
            let d = distField[row + cx];
            if (cx + 1 < pW) d = Math.min(d, distField[row + cx + 1] + 1);
            if (cy + 1 < pH) d = Math.min(d, distField[(cy + 1) * pW + cx] + 1);
            distField[row + cx] = d;
          }
        }

        const coreHaloPx = Math.max(Math.round(0.012 * W), Math.min(Math.round(0.032 * W), Math.round(0.35 * visBoxW_px)));
        const fadePx = Math.max(Math.round(0.01 * W), Math.min(Math.round(0.025 * W), Math.round(0.28 * visBoxW_px)));
        haloWeightField = new Float32Array(cropArea);
        for (let i = 0; i < cropArea; i++) {
          const d = distField[i];
          if (d <= coreHaloPx) {
            haloWeightField[i] = 1.0;
          } else if (d < coreHaloPx + fadePx) {
            const t = (d - coreHaloPx) / fadePx;
            haloWeightField[i] = 0.5 + 0.5 * Math.cos(Math.PI * t);
          } else {
            haloWeightField[i] = 0.0;
          }
        }

        if (depthData && mannequinNearDepth !== null) {
          // Higher value in depth.png = closer to camera (0.1m -> 255, 10.0m -> 0)
          const occluderDepthThreshold = mannequinNearDepth + 4;
          const rawOcc = new Float32Array(cropArea);
          for (let y = py1; y < py2; y++) {
            const cy = y - py1;
            for (let x = px1; x < px2; x++) {
              const cx = x - px1;
              const p = y * W + x;
              if (visMask[p] === 1) continue;
              if (depthData[p * 4] > occluderDepthThreshold) {
                rawOcc[cy * pW + cx] = 1.0;
              }
            }
          }
          // Light 3x3 box soften along foreground furniture edges
          fgOccluderAlphaField = new Float32Array(cropArea);
          for (let cy = 0; cy < pH; cy++) {
            for (let cx = 0; cx < pW; cx++) {
              const p = (py1 + cy) * W + (px1 + cx);
              if (visMask[p] === 1) {
                fgOccluderAlphaField[cy * pW + cx] = 0.0;
                continue;
              }
              if (rawOcc[cy * pW + cx] === 1.0) {
                fgOccluderAlphaField[cy * pW + cx] = 1.0;
                continue;
              }
              let sum = 0;
              let cnt = 0;
              for (let dy = -1; dy <= 1; dy++) {
                const ny = cy + dy;
                if (ny < 0 || ny >= pH) continue;
                for (let dx = -1; dx <= 1; dx++) {
                  const nx = cx + dx;
                  if (nx < 0 || nx >= pW) continue;
                  sum += rawOcc[ny * pW + nx];
                  cnt++;
                }
              }
              fgOccluderAlphaField[cy * pW + cx] = (sum / Math.max(1, cnt)) * 0.65;
            }
          }
        }
      }

      // Sample border ring around the crop (outside the character core) and compute a single robust
      // median RGB exposure shift to eliminate row-to-row horizontal scanline banding.
      const ringDr: number[] = [];
      const ringDg: number[] = [];
      const ringDb: number[] = [];
      for (let y = py1; y < py2; y++) {
        const cy = y - py1;
        const isYBorder = y < py1 + 5 || y >= py2 - 5;
        for (let x = px1; x < px2; x++) {
          const isXBorder = x < px1 + 5 || x >= px2 - 5;
          if (!isYBorder && !isXBorder) continue;
          if (x >= coreX1 && x <= coreX2 && y >= coreY1 && y <= coreY2) continue;
          const bIdx = (y * W + x) * 4;
          if (
            (idData && MannequinEditor.matchesMannequinIdColor(idData[bIdx], idData[bIdx + 1], idData[bIdx + 2], targetColor)) ||
            MannequinEditor.matchesMannequinIdColor(baseData[bIdx], baseData[bIdx + 1], baseData[bIdx + 2], targetColor)
          ) {
            continue;
          }
          if (Array.isArray(otherCharBoxes)) {
            let overlapsOther = false;
            for (const other of otherCharBoxes) {
              if (
                other?.color &&
                ((idData && MannequinEditor.matchesMannequinIdColor(idData[bIdx], idData[bIdx + 1], idData[bIdx + 2], other.color)) ||
                  MannequinEditor.matchesMannequinIdColor(baseData[bIdx], baseData[bIdx + 1], baseData[bIdx + 2], other.color))
              ) {
                overlapsOther = true;
                break;
              }
            }
            if (overlapsOther) continue;
          }
          const cIdx = (cy * pW + (x - px1)) * 4;
          ringDr.push(cropData[cIdx] - baseData[bIdx]);
          ringDg.push(cropData[cIdx + 1] - baseData[bIdx + 1]);
          ringDb.push(cropData[cIdx + 2] - baseData[bIdx + 2]);
        }
      }

      const medianClamped = (vals: number[]): number => {
        if (vals.length < 8) return 0;
        vals.sort((a, b) => a - b);
        const mid = vals[Math.floor(vals.length / 2)];
        return Math.max(-35, Math.min(35, mid));
      };
      const medR = medianClamped(ringDr);
      const medG = medianClamped(ringDg);
      const medB = medianClamped(ringDb);

      const loopX1 = haloWeightField ? px1 : bx1;
      const loopX2 = haloWeightField ? px2 : bx2;

      for (let y = py1; y < py2; y++) {
        const cy = y - py1;

        let wy = 1.0;
        if (y < coreY1 && py1 > 2) {
          const span = Math.max(1, Math.min(featherY, coreY1 - py1));
          const t = Math.min(1, Math.max(0, (y - py1) / span));
          wy = 0.5 - 0.5 * Math.cos(Math.PI * t);
        } else if (y > coreY2 && py2 < H - 2) {
          const span = Math.max(1, Math.min(featherY, py2 - 1 - coreY2));
          const t = Math.min(1, Math.max(0, (py2 - 1 - y) / span));
          wy = 0.5 - 0.5 * Math.cos(Math.PI * t);
        }

        for (let x = loopX1; x < loopX2; x++) {
          const cx = x - px1;
          const cPos = cy * pW + cx;
          const bIdx = (y * W + x) * 4;
          if (idData && Array.isArray(otherCharBoxes)) {
            let isOtherCharMannequin = false;
            for (const other of otherCharBoxes) {
              if (
                other?.color &&
                MannequinEditor.matchesMannequinIdColor(idData[bIdx], idData[bIdx + 1], idData[bIdx + 2], other.color)
              ) {
                isOtherCharMannequin = true;
                break;
              }
            }
            if (isOtherCharMannequin) continue;
          }

          let wx = 1.0;
          if (!haloWeightField) {
            if (x < coreX1 && bx1 > px1 + 2) {
              const span = Math.max(1, Math.min(featherX, coreX1 - bx1));
              const t = Math.min(1, Math.max(0, (x - bx1) / span));
              wx = 0.5 - 0.5 * Math.cos(Math.PI * t);
            } else if (x > coreX2 && bx2 < px2 - 2) {
              const span = Math.max(1, Math.min(featherX, bx2 - 1 - coreX2));
              const t = Math.min(1, Math.max(0, (bx2 - 1 - x) / span));
              wx = 0.5 - 0.5 * Math.cos(Math.PI * t);
            }
          }

          const cIdx = cPos * 4;
          const isTargetMannequinPixel =
            (visMask && visMask[y * W + x] === 1) ||
            (idData && MannequinEditor.matchesMannequinIdColor(idData[bIdx], idData[bIdx + 1], idData[bIdx + 2], targetColor)) ||
            MannequinEditor.matchesMannequinIdColor(baseData[bIdx], baseData[bIdx + 1], baseData[bIdx + 2], targetColor);

          const adjR = Math.max(0, Math.min(255, cropData[cIdx] - medR));
          const adjG = Math.max(0, Math.min(255, cropData[cIdx + 1] - medG));
          const adjB = Math.max(0, Math.min(255, cropData[cIdx + 2] - medB));
          const diffFromBase =
            Math.abs(adjR - baseData[bIdx]) +
            Math.abs(adjG - baseData[bIdx + 1]) +
            Math.abs(adjB - baseData[bIdx + 2]);

          // Use raw crop colors strictly on the replaced character pixels / tight character margin,
          // and keep surrounding pixels outside the tight box shift-compensated so no box seam appears.
          const insideTightCharBox = x >= tightX1 && x <= tightX2 && y >= tightY1 && y <= tightY2;
          const charPresence = isTargetMannequinPixel
            ? 1.0
            : insideTightCharBox
              ? Math.min(1, Math.max(0, (diffFromBase - 18) / 36))
              : 0;
          const targetR = cropData[cIdx] * charPresence + adjR * (1 - charPresence);
          const targetG = cropData[cIdx + 1] * charPresence + adjG * (1 - charPresence);
          const targetB = cropData[cIdx + 2] * charPresence + adjB * (1 - charPresence);

          let wxBorder = 1.0;
          const borderSpanX = Math.min(12, Math.floor(pW * 0.08));
          if (borderSpanX > 0) {
            if (x - px1 < borderSpanX && px1 > 2) {
              const t = (x - px1) / borderSpanX;
              wxBorder = 0.5 - 0.5 * Math.cos(Math.PI * t);
            } else if (px2 - 1 - x < borderSpanX && px2 < W - 2) {
              const t = (px2 - 1 - x) / borderSpanX;
              wxBorder = 0.5 - 0.5 * Math.cos(Math.PI * t);
            }
          }
          let wyBorder = 1.0;
          const borderSpanY = Math.min(12, Math.floor(pH * 0.08));
          if (borderSpanY > 0) {
            if (y - py1 < borderSpanY && py1 > 2) {
              const t = (y - py1) / borderSpanY;
              wyBorder = 0.5 - 0.5 * Math.cos(Math.PI * t);
            } else if (py2 - 1 - y < borderSpanY && py2 < H - 2) {
              const t = (py2 - 1 - y) / borderSpanY;
              wyBorder = 0.5 - 0.5 * Math.cos(Math.PI * t);
            }
          }

          let w = haloWeightField
            ? haloWeightField[cPos] * wxBorder * wyBorder
            : (isTargetMannequinPixel ? Math.max(0.95, wx * wy) : wx * wy);
          if (fgOccluderAlphaField) {
            w *= 1.0 - fgOccluderAlphaField[cPos];
          }
          if (w <= 0.001) continue;

          baseData[bIdx] = Math.round(baseData[bIdx] * (1 - w) + targetR * w);
          baseData[bIdx + 1] = Math.round(baseData[bIdx + 1] * (1 - w) + targetG * w);
          baseData[bIdx + 2] = Math.round(baseData[bIdx + 2] * (1 - w) + targetB * w);
        }
      }

      outCtx.putImageData(outImgData, 0, 0);
      return outCanvas.toBuffer('image/png');
    } catch {
      return editedCropBuffer;
    }
  }

  /**
   * Deterministic check for character scale underflow (shrinking inside `box2d`):
   * Verifies that the upper head/shoulder band `[y1 .. y1 + 0.18*(y2-y1)]` of `box2d`
   * that contained the foreground mannequin/character silhouette in `beforeImage` did not
   * collapse back into plain background wall in `afterImage` (indicating the character was
   * drawn significantly smaller/shorter than their 3D mannequin bounding box).
   */
  public async hasCharacterScaleUnderflow(
    beforeImage: Buffer,
    afterImage: Buffer,
    box2d?: [number, number, number, number]
  ): Promise<boolean> {
    if (!box2d || box2d.length !== 4) return false;
    try {
      const [x1, y1, x2, y2] = box2d;
      if (y2 - y1 < 0.18 || x2 - x1 < 0.04) return false;

      const bImg = await loadImage(beforeImage);
      const aImg = await loadImage(afterImage);
      if (
        bImg.width < 64 ||
        bImg.height < 64 ||
        aImg.width < 64 ||
        aImg.height < 64
      ) {
        return false;
      }

      const W = aImg.width;
      const H = aImg.height;
      const bCanvas = createCanvas(W, H);
      const bCtx = bCanvas.getContext('2d');
      bCtx.drawImage(bImg, 0, 0, W, H);
      const bData = bCtx.getImageData(0, 0, W, H).data;

      const aCanvas = createCanvas(W, H);
      const aCtx = aCanvas.getContext('2d');
      aCtx.drawImage(aImg, 0, 0, W, H);
      const aData = aCtx.getImageData(0, 0, W, H).data;

      const checkY1 = Math.max(0, Math.floor(y1 * H));
      const checkY2 = Math.max(checkY1 + 2, Math.floor((y1 + 0.18 * (y2 - y1)) * H));
      const checkX1 = Math.max(0, Math.floor(x1 * W));
      const checkX2 = Math.min(W - 1, Math.ceil(x2 * W));
      if (checkX2 <= checkX1 || checkY2 <= checkY1) return false;

      const refNormX = x2 + 0.06 < 0.96 ? x2 + 0.06 : Math.max(0.04, x1 - 0.06);
      const refX = Math.max(0, Math.min(W - 1, Math.round(refNormX * W)));

      let total = 0;
      let beforeForeground = 0;
      let afterForeground = 0;
      for (let y = checkY1; y < checkY2; y++) {
        const refIdx = (y * W + refX) * 4;
        const bRefR = bData[refIdx];
        const bRefG = bData[refIdx + 1];
        const bRefB = bData[refIdx + 2];
        const aRefR = aData[refIdx];
        const aRefG = aData[refIdx + 1];
        const aRefB = aData[refIdx + 2];

        for (let x = checkX1; x < checkX2; x++) {
          total++;
          const idx = (y * W + x) * 4;
          const bDiff =
            Math.abs(bData[idx] - bRefR) +
            Math.abs(bData[idx + 1] - bRefG) +
            Math.abs(bData[idx + 2] - bRefB);
          const aDiff =
            Math.abs(aData[idx] - aRefR) +
            Math.abs(aData[idx + 1] - aRefG) +
            Math.abs(aData[idx + 2] - aRefB);
          if (bDiff > 45) beforeForeground++;
          if (aDiff > 32) afterForeground++;
        }
      }

      if (total < 16) return false;
      const beforeRatio = beforeForeground / total;
      const afterRatio = afterForeground / total;
      return beforeRatio >= 0.25 && afterRatio < beforeRatio * 0.2;
    } catch {
      return false;
    }
  }

  /**
   * Checks whether the lower 28% of a mannequin's ID-pass silhouette (`[y1 + 0.72*h .. y2]`)
   * is heavily occluded by foreground furniture (such as a dining table or chair back) in `beautyImage`.
   */
  private async isMannequinLowerBodyOccludedInBeauty(
    beautyImage: Buffer,
    idPassBuffer: Buffer | null,
    colorName: string,
    box2d?: [number, number, number, number]
  ): Promise<boolean> {
    if (!idPassBuffer || !box2d || box2d.length !== 4 || !colorName) return false;
    try {
      const bImg = await loadImage(beautyImage);
      const idImg = await loadImage(idPassBuffer);
      if (bImg.width < 64 || bImg.height < 64) return false;

      const W = bImg.width;
      const H = bImg.height;
      const bCanvas = createCanvas(W, H);
      const bCtx = bCanvas.getContext('2d');
      bCtx.drawImage(bImg, 0, 0);
      const bData = bCtx.getImageData(0, 0, W, H).data;

      const idCanvas = createCanvas(W, H);
      const idCtx = idCanvas.getContext('2d');
      idCtx.drawImage(idImg, 0, 0, W, H);
      const idData = idCtx.getImageData(0, 0, W, H).data;

      const [x1, y1, x2, y2] = box2d;
      const startY = Math.max(0, Math.floor((y1 + 0.72 * (y2 - y1)) * H));
      const endY = Math.min(H - 1, Math.ceil(y2 * H));
      const startX = Math.max(0, Math.floor(x1 * W));
      const endX = Math.min(W - 1, Math.ceil(x2 * W));

      const matchesColor = (r: number, g: number, b: number, a: number, relaxed: boolean): boolean => {
        if (a < 50) return false;
        const c = colorName.toLowerCase();
        if (c === 'red') return relaxed ? r > 80 && r > g + 35 && r > b + 35 : r > 150 && r > g + 80 && r > b + 80;
        if (c === 'green') return relaxed ? g > 70 && g > r + 30 && g > b + 30 : g > 120 && g > r + 50 && g > b + 50;
        if (c === 'blue') return relaxed ? b > 70 && b > r + 30 && b > g + 30 : b > 120 && b > r + 50 && b > g + 50;
        if (c === 'yellow') return relaxed ? r > 90 && g > 90 && r > b + 40 && g > b + 40 : r > 150 && g > 150 && r > b + 80 && g > b + 80;
        if (c === 'purple') return relaxed ? r > 70 && b > 70 && r > g + 30 && b > g + 30 : r > 100 && b > 100 && r > g + 50 && b > g + 50;
        if (c === 'cyan') return relaxed ? g > 90 && b > 90 && g > r + 40 && b > r + 40 : g > 150 && b > 150 && g > r + 80 && b > r + 80;
        return false;
      };

      let idCount = 0;
      let beautyVisibleCount = 0;
      for (let y = startY; y <= endY; y++) {
        for (let x = startX; x <= endX; x++) {
          const i = (y * W + x) * 4;
          if (matchesColor(idData[i], idData[i + 1], idData[i + 2], idData[i + 3], false)) {
            idCount++;
            if (matchesColor(bData[i], bData[i + 1], bData[i + 2], bData[i + 3], true)) {
              beautyVisibleCount++;
            }
          }
        }
      }

      return idCount >= 50 && beautyVisibleCount / idCount < 0.45;
    } catch {
      return false;
    }
  }

  /**
   * Builds a deterministic per-character 2D bounding box, head-crown ceiling, and camera depth
   * lock block for multi-pass realism and continuity prompts so background characters are never
   * enlarged into the midground or stretched to fill doorway headers.
   */
  private buildCharacterBoundingBoxLockBlock(sortedCharacters?: any[]): string {
    if (!Array.isArray(sortedCharacters) || sortedCharacters.length === 0) return '';
    const lines: string[] = [];
    for (const c of sortedCharacters) {
      if (!Array.isArray(c?.box_2d) || c.box_2d.length !== 4) continue;
      const charId = c.character_id || 'CHARACTER';
      const leftPct = Math.round(c.box_2d[0] * 100);
      const skullTopPct = Math.round(c.box_2d[1] * 100);
      const rightPct = Math.round(c.box_2d[2] * 100);
      const footBottomPct = Math.round(c.box_2d[3] * 100);
      const widthPct = Math.max(1, Math.round((c.box_2d[2] - c.box_2d[0]) * 100));
      const heightPct = Math.max(1, Math.round((c.box_2d[3] - c.box_2d[1]) * 100));
      const hairTopMinPct = Math.max(0, skullTopPct - 2);
      const depthMeters = typeof c.z_local === 'number' ? Math.abs(c.z_local) : null;
      const depthTag =
        depthMeters !== null
          ? depthMeters >= 3.8
            ? `, distant background at ${depthMeters.toFixed(1)}m from camera`
            : `, ${depthMeters.toFixed(1)}m from camera`
          : '';
      const eyelineSummary = (c as any)._computedEyelineSummary
        ? ` Locked eyeline: ${(c as any)._computedEyelineSummary}.`
        : '';
      lines.push(
        `- **${charId}** (${c.posture || 'standing'} on ${c.screen_side || 'frame'}${depthTag}): locked 2D screen box [horizontal ${leftPct}%–${rightPct}% (${widthPct}% frame width), vertical ${skullTopPct}%–${footBottomPct}% (${heightPct}% frame height)]. Head crown (including hair) MUST stay at ${hairTopMinPct}%–${skullTopPct}% from the top edge (preserving all open doorway/wall headroom above vertical ${hairTopMinPct}%), and body width MUST NOT expand beyond horizontal ${leftPct}%–${rightPct}%.${eyelineSummary}`
      );
    }
    if (lines.length === 0) return '';
    return `\n\n[LOCKED CHARACTER 2D BOUNDING BOXES & DEPTH PLANES — STRICT 1:1 SCALE]\n${lines.join('\n')}\n- NEVER enlarge background characters into the midground/foreground, NEVER stretch a character's head upward to fill a doorway frame above their locked skull-top percentage, NEVER alter their horizontal width, and NEVER alter any character's head pitch or eye-line direction.`;
  }

  /**
   * Softly clamps pixel edits outside a padded bounding box `[x1, y1, x2, y2]` back to `baseImage`,
   * guaranteeing that a surgical single-prop pass cannot alter characters, background walls, or
   * other props outside the target footprint.
   */
  private async clampImageOutsideBox(
    baseImage: Buffer,
    candidateImage: Buffer,
    box2d?: [number, number, number, number]
  ): Promise<Buffer> {
    if (!box2d) return candidateImage;
    try {
      const bImg = await loadImage(baseImage);
      const cImg = await loadImage(candidateImage);
      if (bImg.width < 64 || bImg.height < 64) return candidateImage;

      const W = bImg.width;
      const H = bImg.height;
      const bCanvas = createCanvas(W, H);
      const bCtx = bCanvas.getContext('2d');
      bCtx.drawImage(bImg, 0, 0);
      const bData = bCtx.getImageData(0, 0, W, H);

      const cCanvas = createCanvas(W, H);
      const cCtx = cCanvas.getContext('2d');
      cCtx.drawImage(cImg, 0, 0, W, H);
      const cData = cCtx.getImageData(0, 0, W, H).data;

      const out = bData.data;
      const ix1 = Math.max(0, Math.floor((box2d[0] - 0.025) * W));
      const iy1 = Math.max(0, Math.floor((box2d[1] - 0.02) * H));
      const ix2 = Math.min(W - 1, Math.ceil((box2d[2] + 0.025) * W));
      const iy2 = Math.min(H - 1, Math.ceil((box2d[3] + 0.015) * H));
      const feather = Math.max(6, Math.round(0.012 * W));

      for (let y = iy1; y <= iy2; y++) {
        for (let x = ix1; x <= ix2; x++) {
          const dLeft = x - ix1;
          const dRight = ix2 - x;
          const dTop = y - iy1;
          const dBottom = iy2 - y;
          const minEdge = Math.min(dLeft, dRight, dTop, box2d[3] >= 0.985 ? 9999 : dBottom);
          const alpha = minEdge >= feather ? 1.0 : Math.max(0.0, minEdge / feather);
          const i = (y * W + x) * 4;
          out[i] = Math.round(out[i] * (1 - alpha) + cData[i] * alpha);
          out[i + 1] = Math.round(out[i + 1] * (1 - alpha) + cData[i + 1] * alpha);
          out[i + 2] = Math.round(out[i + 2] * (1 - alpha) + cData[i + 2] * alpha);
        }
      }

      bCtx.putImageData(bData, 0, 0);
      return bCanvas.toBuffer('image/png');
    } catch {
      return candidateImage;
    }
  }

  /**
   * Checks whether the upper neck/rim of a target prop bounding box still contains
   * solid bright-red 3D placeholder pixels (indicating the model left a red 3D carafe/decanter
   * placeholder untouched instead of converting its upper neck to clear transparent crystal).
   */
  private async hasRemainingRedProxyNeck(
    imageBuffer: Buffer,
    box2d?: [number, number, number, number],
    idPassImage?: Buffer | null
  ): Promise<boolean> {
    if (!box2d) return false;
    try {
      const img = await loadImage(imageBuffer);
      if (img.width < 64 || img.height < 64) return false;
      const canvas = createCanvas(img.width, img.height);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(img, 0, 0);
      const data = ctx.getImageData(0, 0, img.width, img.height).data;

      let idData: Uint8ClampedArray | null = null;
      if (idPassImage && Buffer.isBuffer(idPassImage)) {
        try {
          const idImg = await loadImage(idPassImage);
          if (idImg.width >= 32 && idImg.height >= 32) {
            const idCanvas = createCanvas(img.width, img.height);
            const idCtx = idCanvas.getContext('2d');
            idCtx.imageSmoothingEnabled = false;
            idCtx.drawImage(idImg, 0, 0, img.width, img.height);
            idData = idCtx.getImageData(0, 0, img.width, img.height).data;
          }
        } catch {
          idData = null;
        }
      }

      const x1 = Math.max(0, Math.min(img.width - 1, Math.floor(box2d[0] * img.width)));
      const y1 = Math.max(0, Math.min(img.height - 1, Math.floor(box2d[1] * img.height)));
      const x2 = Math.max(0, Math.min(img.width, Math.ceil(box2d[2] * img.width)));
      const yNeckEnd = Math.max(
        y1 + 1,
        Math.min(img.height, Math.ceil((box2d[1] + 0.38 * (box2d[3] - box2d[1])) * img.height))
      );

      let total = 0;
      let redCount = 0;
      for (let y = y1; y < yNeckEnd; y++) {
        for (let x = x1; x < x2; x++) {
          const idx = (y * img.width + x) * 4;
          if (
            idData &&
            (this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'red') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'green') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'blue') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'yellow') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'purple') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'cyan'))
          ) {
            continue;
          }
          total++;
          const r = data[idx];
          const g = data[idx + 1];
          const b = data[idx + 2];
          const a = data[idx + 3];
          if (a >= 50 && r > 110 && r > g * 2.1 && r > b * 2.1 && r - Math.max(g, b) > 55) {
            redCount++;
          }
        }
      }

      return total > 0 && redCount >= 350 && redCount / total >= 0.09;
    } catch {
      return false;
    }
  }

  /**
   * Deterministic pixel verification check that detects whether a solid-red 3D prop proxy
   * (such as `CRYSTAL_DECANTER` rendered with `RubyCrystalCarafe_Mat`, `R > 165, G < 55, B < 55`)
   * remains unreplaced inside `propBox2d` (excluding any character mannequin pixels in `idPassBuffer`).
   */
  public async hasUnreplacedRedPropProxy(
    imageBuffer: Buffer,
    propBox2d?: [number, number, number, number],
    idPassBuffer?: Buffer | null
  ): Promise<boolean> {
    if (!propBox2d || propBox2d.length !== 4) return false;
    try {
      if (await this.hasRemainingRedProxyNeck(imageBuffer, propBox2d, idPassBuffer)) {
        return true;
      }
      const img = await loadImage(imageBuffer);
      if (img.width < 32 || img.height < 32) return false;
      const canvas = createCanvas(img.width, img.height);
      const ctx = canvas.getContext('2d');
      ctx.drawImage(img, 0, 0);
      const data = ctx.getImageData(0, 0, img.width, img.height).data;

      let idData: Uint8ClampedArray | null = null;
      if (idPassBuffer && Buffer.isBuffer(idPassBuffer)) {
        try {
          const idImg = await loadImage(idPassBuffer);
          if (idImg.width >= 32 && idImg.height >= 32) {
            const idCanvas = createCanvas(img.width, img.height);
            const idCtx = idCanvas.getContext('2d');
            idCtx.imageSmoothingEnabled = false;
            idCtx.drawImage(idImg, 0, 0, img.width, img.height);
            idData = idCtx.getImageData(0, 0, img.width, img.height).data;
          }
        } catch {
          idData = null;
        }
      }

      const x1 = Math.max(0, Math.min(img.width - 1, Math.floor(propBox2d[0] * img.width)));
      const y1 = Math.max(0, Math.min(img.height - 1, Math.floor(propBox2d[1] * img.height)));
      const x2 = Math.max(0, Math.min(img.width, Math.ceil(propBox2d[2] * img.width)));
      const yUpperEnd = Math.max(
        y1 + 1,
        Math.min(img.height, Math.ceil((propBox2d[1] + 0.45 * (propBox2d[3] - propBox2d[1])) * img.height))
      );

      let total = 0;
      let flatRedPixels = 0;
      for (let y = y1; y < yUpperEnd; y++) {
        for (let x = x1; x < x2; x++) {
          const idx = (y * img.width + x) * 4;
          if (
            idData &&
            (this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'red') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'green') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'blue') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'yellow') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'purple') ||
              this.pixelMatchesIdColor(idData[idx], idData[idx + 1], idData[idx + 2], idData[idx + 3], 'cyan'))
          ) {
            continue;
          }
          total++;
          const r = data[idx];
          const g = data[idx + 1];
          const b = data[idx + 2];
          const a = data[idx + 3];
          if (a >= 50 && r > 165 && g < 55 && b < 55 && r - Math.max(g, b) > 105) {
            flatRedPixels++;
          }
        }
      }

      const minPixels = Math.max(20, Math.min(250, Math.floor(total * 0.08)));
      return total > 0 && flatRedPixels >= minPixels && flatRedPixels / total >= 0.08;
    } catch {
      return false;
    }
  }

  /**
   * Checks whether the diffusion model accidentally erased the pre-composited ruby crystal decanter
   * inside `box2d` back into the plain background wall/sideboard.
   */
  private async hasErasedRedProxyProp(
    preCompositedBuffer: Buffer,
    candidateBuffer: Buffer,
    box2d?: [number, number, number, number]
  ): Promise<boolean> {
    if (!box2d) return false;
    try {
      const preImg = await loadImage(preCompositedBuffer);
      const candImg = await loadImage(candidateBuffer);
      if (preImg.width < 64 || preImg.height < 64) return false;
      const W = preImg.width;
      const H = preImg.height;

      const preCanvas = createCanvas(W, H);
      const preCtx = preCanvas.getContext('2d');
      preCtx.drawImage(preImg, 0, 0);
      const preData = preCtx.getImageData(0, 0, W, H).data;

      const candCanvas = createCanvas(W, H);
      const candCtx = candCanvas.getContext('2d');
      candCtx.drawImage(candImg, 0, 0, W, H);
      const candData = candCtx.getImageData(0, 0, W, H).data;

      const x1 = Math.max(0, Math.min(W - 1, Math.floor(box2d[0] * W)));
      const y1 = Math.max(0, Math.min(H - 1, Math.floor(box2d[1] * H)));
      const x2 = Math.max(0, Math.min(W, Math.ceil(box2d[2] * W)));
      const y2 = Math.max(0, Math.min(H, Math.ceil(box2d[3] * H)));
      const yBowlStart = Math.max(y1, Math.floor(y1 + 0.45 * (y2 - y1)));

      const isWinePixel = (r: number, g: number, b: number): boolean =>
        r > g * 1.35 && r > b * 1.35 && r - Math.max(g, b) >= 22;

      let preWine = 0;
      let candWine = 0;
      for (let y = yBowlStart; y < y2; y++) {
        for (let x = x1; x < x2; x++) {
          const i = (y * W + x) * 4;
          if (isWinePixel(preData[i], preData[i + 1], preData[i + 2])) preWine++;
          if (isWinePixel(candData[i], candData[i + 1], candData[i + 2])) candWine++;
        }
      }

      return preWine >= 40 && candWine < preWine * 0.25;
    } catch {
      return false;
    }
  }

  /**
   * Performs a dedicated, surgical in-place replacement of a solid bright-red 3D prop placeholder
   * (such as `CRYSTAL_DECANTER` rendered with `RubyCrystalCarafe_Mat`) using its prop reference sheet.
   */
  private async replaceRedProxyProp(
    currentImage: Buffer,
    prop: ResolvedPropReference,
    stepIndex: number,
    activeCharacterNames: string[],
    options?: ImageProviderOptions,
    idPassBuffer?: Buffer | null
  ): Promise<Buffer | null> {
    // Pre-composite the reference prop into the exact red proxy silhouette on currentImage FIRST
    // (unless already pre-composited prior to RED character replacement and free of raw red neck pixels).
    // This also dynamically locates the red proxy if an earlier character turn shifted it horizontally
    // (as in shot_029) and updates prop.box2d + prop.screenSide before building the prompt and scaleMatchedRef.
    const fullProxyBox2d: [number, number, number, number] | undefined =
      (prop as any)._fullProxyBox2d || (prop.box2d ? [...prop.box2d] : undefined);
    const alreadyPreComposited =
      Boolean((prop as any)._preCompositedBeforeChars) &&
      !(await this.hasRemainingRedProxyNeck(currentImage, fullProxyBox2d, idPassBuffer));
    const preComposited = alreadyPreComposited
      ? currentImage
      : await this.compositeRedProxyFromReference(currentImage, prop, idPassBuffer);
    if (
      fullProxyBox2d &&
      prop.box2d &&
      prop.box2d[1] > fullProxyBox2d[1] + 0.05
    ) {
      // Prevent re-detection on an already-composited decanter from shrinking box2d to only the lower ruby wine bowl
      prop.box2d = fullProxyBox2d;
    }

    const occludedSide: 'left' | 'right' | undefined = (prop as any).occludedSide;
    if ((occludedSide === 'left' || occludedSide === 'right') && preComposited) {
      // When a foreground character partially occludes the decanter (e.g. JULIAN occluding the right half
      // in shot_021), preComposited already contains the exact 1:1 full-scale partial view clipped behind
      // the character's silhouette. Returning it directly prevents an intermediate Gemini prop-only turn
      // from replacing the partial view with a miniature symmetrical decanter inside the visible sliver.
      if (options?.outputDir) {
        try {
          await fs.mkdir(options.outputDir, { recursive: true });
          const safePropName = prop.id.replace(/[^a-zA-Z0-9_-]/g, '_');
          const filePath = path.join(options.outputDir, `step_${stepIndex}_PROP_${safePropName}.png`);
          await fs.writeFile(filePath, preComposited);
          console.log(`[MannequinEditor] Saved partial-view pre-composited prop image to ${filePath}`);
        } catch (fsErr) {
          console.error(`[MannequinEditor] Failed to save intermediate prop image:`, fsErr);
        }
      }
      return preComposited;
    }

    const inputForModel = preComposited || currentImage;
    const scaleMatchedRef = await this.prepareScaleMatchedPropReference(prop);

    const sideDesc = prop.screenSide
      ? prop.screenSide === 'center'
        ? 'in the center'
        : `on the ${prop.screenSide} side`
      : 'in the frame';
    const topPct = prop.box2d ? Math.round(prop.box2d[1] * 100) : 72;
    const bottomPct = prop.box2d ? Math.round(prop.box2d[3] * 100) : 100;
    const leftPct = prop.box2d ? Math.round(prop.box2d[0] * 100) : 61;
    const rightPct = prop.box2d ? Math.round(prop.box2d[2] * 100) : 71;
    const wineLinePct = prop.box2d
      ? Math.round((prop.box2d[1] + 0.46 * (prop.box2d[3] - prop.box2d[1])) * 100)
      : 85;
    const boxDesc = prop.box2d
      ? ` (within screen region: horizontal ${leftPct}%-${rightPct}%, vertical ${topPct}%-${bottomPct}%)`
      : '';
    const charLock =
      activeCharacterNames.length > 0
        ? `Keep ${activeCharacterNames.join(', ')} completely untouched in exact position, pose, facial identity, and wardrobe.`
        : 'Do not add any human figures.';

    const basePrompt = `[INSTRUCTIONS]
Edit the first input image (image_1) by refining ONLY the hero prop "${prop.id}" located ${sideDesc}${boxDesc} to match the prop reference in the second input image (image_2) at 100% identical 1:1 silhouette scale — leave everything else in image_1 completely untouched.

TARGET PROP REPLACEMENT & STRICT 1:1 BOUNDING BOX LOCK (${prop.id} from image_2):
- In image_1, the vessel located ${sideDesc}${boxDesc} represents "${prop.id}"${prop.prompt ? ` (${prop.prompt})` : ''}.
- The ENTIRE height of "${prop.id}" (from the bottom base at vertical ${bottomPct}% to the very top flared crystal rim/lip at vertical ${topPct}%) MUST stay strictly inside vertical ${topPct}%-${bottomPct}% and horizontal ${leftPct}%-${rightPct}%, matching the exact scale and position shown in image_2.
- CRITICAL HEIGHT CAP: The top crystal rim of "${prop.id}" MUST stay at vertical ${topPct}% (strictly BELOW the horizontal wall molding line above it). DO NOT draw a taller neck above vertical ${topPct}%.
- The upper neck and shoulders (from vertical ${topPct}% down to ${wineLinePct}%) MUST be clear, colorless, transparent cut crystal with geometric light-refracting facets, while only the lower bowl (from vertical ${wineLinePct}% to ${bottomPct}%) contains clear ruby-garnet wine.

STRICT PRESERVATION & ZERO HALLUCINATION LOCK:
- Modify ONLY the vessel ${sideDesc}${boxDesc}.
- ${charLock}
- Keep all other existing props (such as candlesticks), furniture, wooden sideboard/table surfaces, and walls in image_1 100% untouched.
- DO NOT add, paint, or composite any extra decanters, wine bottles, or wine glasses onto empty sideboard or table surfaces.`;

    let finalPrompt = basePrompt;
    if (this.promptOptimizer) {
      finalPrompt = await this.promptOptimizer.optimizeImagePrompt(basePrompt, this.imageModel, {
        aspectRatio: options?.aspectRatio,
        resolution: options?.imageSize,
        extraContext: `Surgical in-place 1:1 scale refinement of ${prop.id} ${sideDesc}${boxDesc} matching image_2 (${prop.prompt || 'transparent cut-crystal decanter'}). Top rim MUST stay at vertical ${topPct}% (below wall molding); ruby wine level at vertical ${wineLinePct}%-${bottomPct}%. Do NOT enlarge the prop or modify ${activeCharacterNames.join(', ') || 'the room'}.`,
      });
    }

    finalPrompt += `\n\n[LOCKED IN-PLACE TARGET COORDINATES]
- Target coordinates in image_1: ONLY ${sideDesc}${boxDesc}.
- Top crystal lip/rim MUST NOT extend above vertical ${topPct}% of the frame height.
- Clear colorless cut-crystal neck occupies vertical ${topPct}%-${wineLinePct}%; ruby-garnet wine occupies only the lower bowl at vertical ${wineLinePct}%-${bottomPct}%.
- Do NOT enlarge "${prop.id}" beyond horizontal ${leftPct}%-${rightPct}%, vertical ${topPct}%-${bottomPct}%, and do NOT place a second decanter, bottle, or glass anywhere else.`;

    let attempts = 0;
    while (attempts < 2) {
      attempts++;
      try {
        console.log(
          `[MannequinEditor] Replacing solid-red 3D prop proxy step ${stepIndex} (RED PROXY -> ${prop.id} ${sideDesc}), attempt ${attempts}...`
        );
        const promptForAttempt =
          attempts === 1
            ? finalPrompt
            : `${finalPrompt}\n\n[CRITICAL CORRECTION FROM ATTEMPT 1]: Preserve the exact 1:1 size of ${prop.id} within horizontal ${leftPct}%-${rightPct}%, vertical ${topPct}%-${bottomPct}%. The top crystal rim MUST NOT extend above vertical ${topPct}% (stay strictly below the horizontal wall molding), and the upper neck must be clear colorless crystal.`;

        const rawCandidate = await this.imageProvider.editMannequin!(
          inputForModel,
          [scaleMatchedRef],
          promptForAttempt,
          options
        );
        if (rawCandidate) {
          const stillRedNeck = await this.hasRemainingRedProxyNeck(rawCandidate, prop.box2d);
          const overflowedTop = await this.hasPropVerticalOverflow(inputForModel, rawCandidate, prop.box2d);
          const erasedProp = preComposited
            ? await this.hasErasedRedProxyProp(preComposited, rawCandidate, prop.box2d)
            : false;

          if ((stillRedNeck || overflowedTop || erasedProp) && attempts < 2) {
            console.warn(
              `[MannequinEditor] Prop ${prop.id} ${sideDesc} failed validation after attempt ${attempts} (stillRedNeck=${stillRedNeck}, overflowedTop=${overflowedTop}, erasedProp=${erasedProp}); retrying...`
            );
            continue;
          }

          let finalCandidate: Buffer;
          if ((stillRedNeck || overflowedTop || erasedProp) && preComposited) {
            console.warn(
              `[MannequinEditor] Model output for ${prop.id} ${sideDesc} failed bounds/presence check (erasedProp=${erasedProp}); locking to exact 1:1 pre-composited reference silhouette.`
            );
            finalCandidate = preComposited;
          } else {
            finalCandidate = await this.clampImageOutsideBox(inputForModel, rawCandidate, prop.box2d);
          }

          if (options?.outputDir) {
            try {
              await fs.mkdir(options.outputDir, { recursive: true });
              const safePropName = prop.id.replace(/[^a-zA-Z0-9_-]/g, '_');
              const filePath = path.join(options.outputDir, `step_${stepIndex}_PROP_${safePropName}.png`);
              await fs.writeFile(filePath, finalCandidate);
              console.log(`[MannequinEditor] Saved intermediate prop replacement image to ${filePath}`);
            } catch (fsErr) {
              console.error(`[MannequinEditor] Failed to save intermediate prop replacement image:`, fsErr);
            }
          }
          return finalCandidate;
        }
      } catch (err) {
        console.error(`[MannequinEditor] Prop proxy replacement for ${prop.id} failed on attempt ${attempts}:`, err);
      }
    }

    return preComposited;
  }

  /**
   * Builds a deterministic, post-optimizer prompt appendix locking each visible hero prop
   * to its exact screen side, 1:1 2D bounding box, and bottom frame crop while forbidding
   * off-camera prop hallucination or vertical scale inflation.
   */
  private buildLockedPropPromptAppendix(
    matchedProps: ResolvedPropReference[],
    charRefCount: number
  ): string {
    if (matchedProps.length === 0) return '';
    let refOffset = 0;
    let emittedExistingSetLock = false;
    const lines: string[] = [];
    for (const p of matchedProps) {
      const hasRefImg = !p.isExisting3DSetProp && p.buffer.length > 0;
      const refImgNum = hasRefImg ? 1 + charRefCount + ++refOffset : null;
      const refLabel = hasRefImg
        ? `Reference: Image ${refImgNum}`
        : '3D Set Mesh in Image 1 — preserve exact 3D geometry & silhouette in-place';
      const displayPropName = p.isExisting3DSetProp ? 'Existing 3D Set Object' : p.id;
      const posStr = p.screenSide
        ? p.screenSide === 'center'
          ? ' in the center'
          : ` on the ${p.screenSide}`
        : '';
      if (p.isExisting3DSetProp) {
        if (!emittedExistingSetLock) {
          emittedExistingSetLock = true;
          lines.push(
            `- ${displayPropName} (${refLabel}): EXISTING 3D SET MODEL LOCK — Every tabletop, desk, and room object in Image 1 is already modeled in the 3D set. Preserve 100% of the exact 3D model geometry, original base color, physical components, illuminated monitor/screen displays and waveforms, silhouette, proportions, orientation, and surface placement of ALL objects in Image 1, and upgrade only their surface materials in-place without redesigning, recoloring, replacing, moving, or duplicating any object.`
          );
        }
        continue;
      }
      if (!p.box2d) {
        lines.push(`- ${displayPropName} (${refLabel}): resurface ONLY in-place${posStr} at its exact 1:1 scale from Image 1.`);
        continue;
      }
      const leftPct = Math.round(p.box2d[0] * 100);
      const topPct = Math.round(p.box2d[1] * 100);
      const rightPct = Math.round(p.box2d[2] * 100);
      const bottomPct = Math.round(p.box2d[3] * 100);
      const boxStr = ` (locked 1:1 bounding box: horizontal ${leftPct}%-${rightPct}%, vertical ${topPct}%-${bottomPct}%)`;
      const isTopCropped = p.box2d[1] <= 0.02 && p.box2d[3] < 0.96;
      const heightLock = isTopCropped
        ? ` Its upper portion (neck/top) is cropped by the top frame border at vertical 0%, while its lower body and base rest visibly on the surface at vertical ${bottomPct}% — DO NOT shrink the prop down to fit the uncropped top/neck into the frame.`
        : ` Topmost point/flame/rim MUST NOT extend above vertical ${topPct}% (stay strictly below the horizontal wall molding line).`;
      const bottomCropLock =
        (typeof p.bottomCropFraction === 'number' && p.bottomCropFraction > 0.02) || p.box2d[3] >= 0.985
          ? ` Its lower base/saucer pan is cropped by the bottom frame border at vertical 100% — DO NOT lift, shrink, or uncrop the bottom saucer/base up onto the table surface.`
          : '';
      const redHint = p.isRedProxy
        ? ` Keep its already-fitted transparent cut-crystal neck (vertical ${topPct}%-${Math.round((p.box2d[1] + 0.46 * (p.box2d[3] - p.box2d[1])) * 100)}%) and lower ruby wine bowl at exact 1:1 scale without enlarging it.`
        : '';
      const occludedSide: 'left' | 'right' | undefined = (p as any).occludedSide;
      const occlusionHint = occludedSide
        ? ` PARTIAL FOREGROUND OCCLUSION LOCK: ${p.id} sits behind the foreground character so ONLY its unoccluded ${occludedSide === 'right' ? 'left' : 'right'} portion (horizontal ${leftPct}%-${rightPct}%) is visible peeking out from behind the character's coat/torso while its ${occludedSide} side is hidden behind the character (matching Image 1${refImgNum ? ` and Reference Image ${refImgNum}` : ''}) — keep it as a partial view of the full-sized prop tucked directly behind the character's coat edge, and NEVER shrink, narrow, or draw a complete miniature symmetrical decanter inside horizontal ${leftPct}%-${rightPct}%!`
        : '';
      const bottleHint = p.isDarkBottleProxy
        ? ` Keep its front-facing rectangular aged paper label, centered barcode sticker, dark-green glass, and concave purple sediment punt at the base aligned to Image ${refImgNum} at exact 1:1 scale.`
        : '';
      const flatTabletopHint =
        p.box2d[2] - p.box2d[0] > (p.box2d[3] - p.box2d[1]) * 1.45
          ? ` CRITICAL FLAT TABLETOP PERSPECTIVE LOCK: ${p.id} lies 100% FLAT HORIZONTALLY on the wooden tabletop surface within horizontal ${leftPct}%-${rightPct}%, vertical ${topPct}%-${bottomPct}%, matching its foreshortened horizontal polygon in Image 1 — NEVER stand ${p.id} vertically upright on its bottom edge or tilt it toward the camera! Keep any adjacent slender pencil or penlight resting on the table at its exact thin 1:1 3D geometry and position from Image 1 without enlarging or thickening it.`
          : '';
      lines.push(`- ${p.id} (${refLabel}): resurface ONLY in-place${posStr}${boxStr}.${heightLock}${bottomCropLock}${redHint}${occlusionHint}${bottleHint}${flatTabletopHint}`);
    }
    return `\n\n[LOCKED HERO PROP IN-PLACE COORDINATES & ZERO HALLUCINATION RULE]
${lines.join('\n')}
- STRICT 1:1 PROPORTION LOCK: Every prop's height and width in the output MUST match its exact pixel silhouette in Image 1 (and its scale-matched Reference Image). Never enlarge background/midground props to close-up scale.
- STRICT EXCLUSION: Do NOT add, paint, or composite any extra wine bottles, decanters, wine glasses, or props onto empty table or sideboard surfaces where no 3D prop mesh exists in Image 1.`;
  }

  /**
   * Sanitizes `shot.visual_details` so that pre-staging text descriptions (`p.prompt`) or script IDs
   * of props that already exist as 3D meshes in the standing set (`isExisting3DSetProp`) are never
   * passed into `PromptOptimizer` or the image model to overwrite the actual 3D mesh design in `image_1`.
   */
  private sanitizeVisualDetailsForExisting3DSetProps(
    visualDetails: string | undefined,
    sequence: MovieSequence | DirectorSequence | undefined,
    blenderMeta: any,
    verifiedShotProps: ResolvedPropReference[],
    charactersInFrameCount: number
  ): string {
    if (!visualDetails || !visualDetails.trim()) return '';
    const hasProxyPropsForRef = verifiedShotProps.some(p => !p.isExisting3DSetProp && p.buffer.length > 0);
    // On 0-character shots where every visible prop is already an authentic 3D set mesh in image_1,
    // image_1 is the complete visual ground truth. Omitting [SHOT_DELTA] prevents text-only PromptOptimizer
    // from hallucinating conflicting prop designs (e.g. a matte-black circular-grille speakerphone over a grey corded desk phone).
    if (charactersInFrameCount === 0 && !hasProxyPropsForRef) {
      return '';
    }

    const existingSetPropIds = new Set<string>();
    for (const vp of verifiedShotProps) {
      if (vp.isExisting3DSetProp || vp.buffer.length === 0) {
        existingSetPropIds.add(vp.id.trim().toUpperCase());
      }
    }
    for (const pEntry of Array.isArray(blenderMeta?.props_in_frame) ? blenderMeta.props_in_frame : []) {
      const pid = String(pEntry?.prop_id || '').trim().toUpperCase();
      const objName = String(pEntry?.object_name || '').trim();
      if (pid && objName && !/^Prop_/i.test(objName)) {
        existingSetPropIds.add(pid);
      }
    }

    let cleaned = visualDetails;
    if (charactersInFrameCount === 0) {
      cleaned = cleaned.replace(
        /\s+as\s+(?:[A-Z0-9_]+|a\s+character|he|she|they)\s+(?:interacts?\s+with|touches?|points?\s+(?:to|at|towards?)|examines?|holds?|reaches?\s+for|picks?\s+up|handles?)\b[^.]*\.?/gi,
        '.'
      );
    }

    const seqProps: Array<{ id: string; prompt?: string; visual_description?: string }> =
      ((sequence as any)?.props as any[]) || [];
    for (const sp of seqProps) {
      const pidUpper = String(sp?.id || '').trim().toUpperCase();
      if (!pidUpper || !existingSetPropIds.has(pidUpper)) continue;
      const rawPrompt = String(sp?.prompt || sp?.visual_description || '').trim();
      if (rawPrompt) {
        const promptNoDot = rawPrompt.replace(/\.+$/, '').trim();
        for (const candidate of [rawPrompt, promptNoDot]) {
          if (!candidate) continue;
          const escaped = candidate.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
          cleaned = cleaned.replace(
            new RegExp(
              `(?:(?:the\\s+)?(?:matte-black|glowing\\s+red|green-phosphor|16-channel|brushed-brass|white\\s+ceramic|yellow|mechanical|cast-iron)\\s+)?\\$?${escaped}\\.?(?:\\s+with\\s+its\\s+glowing\\s+red\\s+LED)?(?:\\s+glowing\\s+red)?`,
              'gi'
            ),
            'the existing 3D desk equipment in image_1'
          );
        }
      }
      const escapedId = pidUpper.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const phrase = pidUpper.toLowerCase().replace(/_/g, '\\s+');
      cleaned = cleaned
        .replace(new RegExp(`\\$${escapedId}\\b`, 'gi'), 'the existing 3D desk equipment in image_1')
        .replace(
          new RegExp(
            `(?:the\\s+perforated\\s+grille\\s+of\\s+the\\s+|(?:the\\s+)?(?:glowing\\s+red|matte-black)\\s+)?\\b(?:${escapedId}|${phrase})\\b`,
            'gi'
          ),
          'the existing 3D desk equipment in image_1'
        );
    }

    return cleaned
      .replace(/\bthe\s+the\s+/gi, 'the ')
      .replace(/\.\s*\./g, '.')
      .replace(/\s{2,}/g, ' ')
      .trim();
  }

  /**
   * Converts a raw Blender 3D render into a photorealistic image.
   * Applies realistic materials to the environment and converts MakeHuman
   * background extras into photorealistic humans, while preserving colored
   * blocky mannequins for subsequent per-character replacement.
   */
  private async stylizeBlenderRender(
    beautyImage: Buffer,
    contextBlock: string,
    options?: ImageProviderOptions,
    shot?: MovieShot | DirectorShot,
    scene?: MovieScene | DirectorScene
  ): Promise<Buffer | null> {
    const preResolvedProps: ResolvedPropReference[] | undefined = (options as any)?.resolvedPropsOverride;
    const matchedProps =
      preResolvedProps ??
      (await this.analyzeVisiblePropsInImage(
        this.resolveRelevantPropsForShot(
          shot,
          scene,
          (options as any)?.sequence,
          (options as any)?.blenderMeta,
          (options as any)?.propReferences,
          (options as any)?.propWorldLocations
        ),
        beautyImage,
        (options as any)?.idPassBuffer,
        (options as any)?.propReferences,
        (options as any)?.sequence
      ));
    let workingBeautyImage = beautyImage;
    for (const prop of matchedProps) {
      if (prop.isRedProxy) {
        const replaced = await this.replaceRedProxyProp(
          workingBeautyImage,
          prop,
          0,
          [],
          options,
          (options as any)?.idPassBuffer
        );
        if (replaced) {
          workingBeautyImage = replaced;
        }
      } else if (prop.isDarkBottleProxy && prop.box2d) {
        const compositedBottle = await this.compositeDarkBottleProxyFromReference(
          workingBeautyImage,
          prop,
          (options as any)?.idPassBuffer
        );
        if (compositedBottle) {
          workingBeautyImage = compositedBottle;
        }
      } else if (prop.isFaintGlassProxy && prop.box2d) {
        const compositedGlass = await this.compositeFaintGlassPropFromReference(
          workingBeautyImage,
          prop,
          (options as any)?.idPassBuffer
        );
        if (compositedGlass) {
          workingBeautyImage = compositedGlass;
        }
      }
    }

    const proxyPropsForRef = matchedProps.filter(p => !p.isExisting3DSetProp && p.buffer.length > 0);
    const existing3DSetProps = matchedProps.filter(p => p.isExisting3DSetProp || p.buffer.length === 0);
    const propBuffers = await Promise.all(
      proxyPropsForRef.map(p => this.prepareScaleMatchedPropReference(p))
    );

    let prompt = `[INSTRUCTIONS]
Convert this computer generated image into a photorealistic architectural photograph. Preserve the exact layout, prop positions, and camera angle. Apply photorealistic materials and add atmospheric depth.

**TASK:**
Process the input image (Image 1). Identify any computer-rendered, CGI, 3D-modeled, or otherwise artificial content — including environments, walls, doors, furniture, monitors, and props. Photo-realistically upgrade all artificial elements into a single, coherent, real photograph. This is a texture-and-material upgrade ONLY: you are re-surfacing existing geometry while keeping every object at the exact coordinates, orientation, and scale it appears in the input.

**CORE PRINCIPLE — IDENTICAL INVENTORY & SPATIAL FOOTPRINT:**
* The output contains 100% the exact same objects, props, furniture, wall art, doors, windows, and monitors as the input image (Image 1) — the same items, the same count, in the same positions and scales.
* Every object in the output corresponds to an object already present in Image 1. When uncertain whether something exists in Image 1, leave the scene exactly as-is.

[CHARACTER INVENTORY: 0 HUMANS]
There are ZERO (0) human characters in this shot.
DO NOT add, describe, or depict any human figures, faces, silhouettes, or characters.
The entire shot consists purely of the set architecture and props.`;

    if (matchedProps.length > 0) {
      if (proxyPropsForRef.length > 0) {
        const shotTypeStr = String((shot as any)?.shot_type || (shot as any)?.camera?.composition || '').toUpperCase();
        const primaryPropId = proxyPropsForRef[0].id;
        const headerTag =
          shotTypeStr === 'INSERT'
            ? `[INSERT SHOT — PROP RESURFACING: ${primaryPropId}]`
            : `[PROP RESURFACING: ${primaryPropId}]`;
        const propLines = proxyPropsForRef
          .map((p, idx) => {
            const refLabel = `image_${idx + 2}`;
            const sideInfo = p.screenSide ? ` on the ${p.screenSide}` : '';
            const desc = p.prompt ? ` — ${p.prompt}` : '';
            return `* "${p.id}"${sideInfo} (Reference: ${refLabel})${desc}`;
          })
          .join('\n');
        prompt += `\n\n${headerTag}\n[HERO PROP RESURFACING — MATCH ATTACHED PROP REFERENCE IMAGES]
The following hero prop(s) are present in image_1 and have authentic visual reference sheet(s) attached:
${propLines}
Resurface the 3D placeholder geometry for each prop in image_1 (including any untextured, solid-colored, or opaque red/grey proxy meshes) so it matches the authentic design, transparency, cut-crystal facets, glass refraction, liquid level, materials, and surface details from its corresponding reference image, while locking its exact 3D position, orientation, scale, and placement from image_1.`;
      }
      if (existing3DSetProps.length > 0) {
        prompt += `\n\n[EXISTING 3D SET PROP PRECEDENCE — IN-PLACE MATERIAL UPGRADE ONLY]
All tabletop, desk, and room objects in Image 1 are ALREADY modeled as authentic 3D set meshes in Image 1 (no separate studio reference sheet is attached for them):
* Existing 3D Set Meshes in Image 1 (3D Set Mesh in Image 1 — preserve exact 3D geometry & silhouette in-place)
Preserve 100% of the exact 3D model geometry, original base color, physical components, illuminated monitor/screen displays and waveforms, silhouette, proportions, orientation, and surface placement of EVERY object on the desk and in the room as rendered in Image 1. Upgrade only their surface materials, realistic textures, subtle sheen, and lighting in-place without replacing, recoloring, moving, or redesigning any 3D object.`;
      }
    }

    prompt += contextBlock;

    prompt += `\n\n**STRICT PRESERVATION & REALISM UPGRADE SPECIFICATIONS (Maintain 100% Exact Match to Image 1):**
* **Scene & Architecture Integrity:** Retain the exact scene layout, composition, spatial relationships, background walls, doors, windows, framed wall art, clocks, safes, furniture, lighting direction, shadow placement, camera angle, and lens perspective from Image 1.
* **Surface Materials & Original Colors:** Render authentic material properties for every existing surface while strictly preserving the original color value, darkness, and finish family of walls, floors, doors, desks, and furniture from Image 1. If walls in Image 1 are dark textured concrete or weathered industrial panels, keep that exact dark textured concrete/industrial wall finish; if walls in Image 1 are smooth painted drywall, keep clean painted drywall. If a desk or console in Image 1 is painted grey/slate metal or matte laminate, preserve that exact grey/slate surface (NEVER replace a metal/grey desk with wood grain or replace dark concrete walls with bright plaster).
* **Monitors & Illuminated Displays:** Preserve 100% of the graphic layout, waveforms, frequency spikes, text panels, and screen colors on any monitor or digital display in Image 1 at their exact screen coordinates.
* **Object & Prop Identity:** Retain the exact position, count, scale, original color, and orientation of every prop on the desk and in the room (such as monitors, telephones, coffee mugs, white spiral notepads, pencils, mixing consoles, and background furniture). Do not replace a white spiral notepad with black notebooks, do not move wall frames, and do not add chairs or windows not present in Image 1.
* **Lighting & Shadows:** Illumination, exposure, darkness, and color temperature must strictly follow the established key and fill vectors and light sources already in Image 1. Ground every existing object with physically accurate contact shadows, crevice ambient occlusion, and natural bounce light matching Image 1's light sources (NEVER brighten a dark moody interior into a bright 4000K sunlit office).

[STRICT REQUIREMENTS]
* Exactly preserve the environment, background, camera perspective, camera angle, and crop of the input image.
* Do not add additional humans that are not present in the input image.
* Maintain all furniture, objects, and props in their exact screen positions, original colors, physical components, and scales as seen in input image. Do not move, add, redesign, or remove any props on tables or surfaces; resurface existing 3D props in-place.
* Do not add any new items or objects to the scene.
* Ensure no humans are duplicated; a human can only appear once within an image.`;

    let finalPrompt = prompt;
    const lightingInfo = this.buildSceneLightingLockBlock(scene, (options as any)?.sequence, (options as any)?.blenderMeta);
    if (this.promptOptimizer) {
      const proxyContext =
        proxyPropsForRef.length > 0
          ? `Hero prop resurfacing shot featuring: ${proxyPropsForRef.map((p, i) => `${p.id}${p.screenSide ? ` on the ${p.screenSide}` : ''} (match reference image_${i + 2}${p.prompt ? `: ${p.prompt}` : ''})`).join('; ')}. Replace any simplified or opaque solid-colored 3D proxy meshes in image_1 with the exact photorealistic materials, transparency, cut-crystal facets, and details from their reference images at the exact same 3D coordinates. Do NOT add any extra props not in this list.`
          : '';
      finalPrompt = await this.promptOptimizer.optimizeImagePrompt(prompt, this.imageModel, {
        aspectRatio: options?.aspectRatio,
        resolution: options?.imageSize,
        ...(lightingInfo.summary ? { lighting: lightingInfo.summary } : {}),
        extraContext: proxyContext || undefined,
      });
    }
    if (lightingInfo.lockBlock && !finalPrompt.includes('[SCENE_LIGHTING_LOCK]')) {
      finalPrompt += `\n\n${lightingInfo.lockBlock}`;
    }
    finalPrompt += this.buildLockedPropPromptAppendix(matchedProps, 0);

    const step0RefLabels = proxyPropsForRef.map(
      p => `scale-matched prop reference sheet for ${p.id} — match material and texture ONLY at locked 3D coordinates`
    );
    const step0Options: ImageProviderOptions = {
      ...options,
      editTaskMode: 'realism_upgrade',
      inputImageLabel: 'image_1 (3D scene render to upgrade in-place to photorealistic materials)',
      ...(step0RefLabels.length > 0 ? { referenceLabels: step0RefLabels } : {}),
    };

    let stepAccepted = false;
    let finalResultImage: Buffer | null = null;

    while (!stepAccepted) {
      let success = false;
      let attempts = 0;
      let resultImage: Buffer | null = null;

      let promptWithRepair = finalPrompt;
      const activeQa = options?.qaGate || this.qaGate;

      while (attempts < 2 && !success) {
        attempts++;
        try {
          console.log(
            `[MannequinEditor] Photorealistic conversion (Step 0), attempt ${attempts}${matchedProps.length > 0 ? ` [Props: ${matchedProps.map(p => p.id).join(', ')}]` : ''}...`
          );
          resultImage = await this.imageProvider.editMannequin!(
            workingBeautyImage,
            propBuffers,
            promptWithRepair,
            step0Options
          );
          if (resultImage) {
            if (activeQa && options?.qaEnabled !== false) {
              const qaReport = await activeQa.inspectCharacterReplacement(resultImage, {
                stepIndex: 0,
                targetColor: 'none',
                characterId: 'environment',
                inputImage: workingBeautyImage,
                expectedProps: matchedProps.map(p => ({
                  id: p.id,
                  screenSide: p.screenSide,
                  box2d: p.box2d,
                  referenceImage: p.isExisting3DSetProp || p.buffer.length === 0 ? undefined : p.buffer,
                  isExisting3DSetProp: p.isExisting3DSetProp,
                })),
              });

              if (!qaReport.passed && attempts < 2) {
                console.warn(`[MannequinEditor] Step 0 QA invariant check failed (attempt ${attempts}): ${qaReport.defects.join(', ')}`);
                promptWithRepair = `${finalPrompt}\n\n[CRITICAL CORRECTION FROM PREVIOUS ATTEMPT]: Fix the following issues:\n${qaReport.defects.map((d: string) => `* ${d}`).join('\n')}\n${qaReport.repairPromptDelta || ''}`;
                continue;
              }
            }
            success = true;
          } else {
            console.warn(`[MannequinEditor] Realism pass returned empty result on attempt ${attempts}.`);
          }
        } catch (error) {
          console.error(`[MannequinEditor] Realism pass failed on attempt ${attempts}:`, error);
        }
      }

      if (success && resultImage) {
        let filePath = '';
        if (options?.outputDir) {
          try {
            await fs.mkdir(options.outputDir, { recursive: true });
            filePath = path.join(options.outputDir, `step_0_realism.png`);
            await fs.writeFile(filePath, resultImage);
            console.log(`[MannequinEditor] Saved realism pass image to ${filePath}`);
          } catch (fsError) {
            console.error(`[MannequinEditor] Failed to save realism pass image:`, fsError);
          }
        }

        const decision = await this.reviewStep(
          0,
          'Photorealistic Background Conversion (Step 0)',
          filePath,
          resultImage,
          options
        );

        if (decision === 'retry') {
          console.log(`[MannequinEditor] Retrying Photorealistic Background Conversion (Step 0)...`);
          continue;
        }
        if (decision === 'abort') {
          throw new Error(`Styling aborted by user at Step 0.`);
        }

        finalResultImage = resultImage;
        stepAccepted = true;
      } else {
        console.warn(`[MannequinEditor] Realism pass failed after ${attempts} attempts. Proceeding with original render.`);
        return null;
      }
    }

    if (finalResultImage) {
      for (const prop of matchedProps) {
        if (
          prop.isRedProxy &&
          (await this.hasUnreplacedRedPropProxy(finalResultImage, prop.box2d, (options as any)?.idPassBuffer))
        ) {
          console.warn(
            `[MannequinEditor] Detected unreplaced red proxy pixels for ${prop.id} after Step 0 realism pass; auto-compositing reference prop...`
          );
          const repaired = await this.compositeRedProxyFromReference(
            finalResultImage,
            prop,
            (options as any)?.idPassBuffer
          );
          if (repaired) {
            finalResultImage = repaired;
          }
        }
      }
    }

    return finalResultImage;
  }

  private buildBackdropArchitectureLock(blenderMeta: any): string {
    const bd = blenderMeta?.camera_backdrop;
    if (!bd || typeof bd !== 'object') return '';
    const hasExtWindow = bd.has_exterior_window ?? bd.has_window;
    const hasMirror = bd.has_observation_mirror === true;
    const guards: string[] = Array.isArray(bd.hallucination_guards)
      ? bd.hallucination_guards.filter((g: any) => typeof g === 'string' && g.trim().length > 0)
      : [];
    if (!hasMirror && hasExtWindow !== false && guards.length === 0) {
      return '';
    }
    const clauses: string[] = [];
    if (bd.background_wall) {
      clauses.push(`Camera is framed against the ${bd.background_wall} wall.`);
    }
    if (hasMirror) {
      clauses.push(
        'Recessed interior glass on this wall is a silvered two-way observation mirror reflecting the interior room — DO NOT turn it into an exterior window, sky, trees, or outdoor view.'
      );
    } else if (hasExtWindow === false) {
      clauses.push(
        'Sealed windowless interior wall — DO NOT invent exterior windows, blinds, daylight shafts, or outdoor views.'
      );
    }
    for (const g of guards) {
      if (!clauses.some(c => c.toLowerCase() === g.trim().toLowerCase())) {
        clauses.push(g.trim());
      }
    }
    return `\n\n[BACKGROUND_ARCHITECTURE_LOCK] ${clauses.join(' ')}`;
  }

  private getBeatActorsList(
    beatWorldState: any
  ): Array<{ id: string; posture?: string; action?: string; props_held?: string[]; zone?: string; condition?: string; wardrobe_state?: string }> {
    if (!beatWorldState || typeof beatWorldState !== 'object') return [];
    if (Array.isArray(beatWorldState.characters)) {
      return beatWorldState.characters.map((c: any) => ({
        id: String(c?.id || c?.character_id || '').trim(),
        posture: c?.posture,
        action: c?.action,
        props_held: Array.isArray(c?.props_held) ? c.props_held : undefined,
        zone: c?.zone,
        condition: c?.condition,
        wardrobe_state: c?.wardrobe_state,
      })).filter((c: any) => c.id.length > 0);
    }
    if (beatWorldState.actors && typeof beatWorldState.actors === 'object' && !Array.isArray(beatWorldState.actors)) {
      return Object.entries(beatWorldState.actors).map(([key, val]: [string, any]) => ({
        id: String(val?.character_id || val?.id || key).trim(),
        posture: val?.posture,
        action: val?.action,
        props_held: Array.isArray(val?.props_held) ? val.props_held : undefined,
        zone: val?.zone,
        condition: val?.condition,
        wardrobe_state: val?.wardrobe_state,
      })).filter((c: any) => c.id.length > 0);
    }
    return [];
  }

  private findBeatActorState(
    beatWorldState: any,
    charId?: string
  ): { id: string; posture?: string; action?: string; props_held?: string[]; zone?: string; condition?: string; wardrobe_state?: string } | undefined {
    if (!charId) return undefined;
    const upper = String(charId).trim().toUpperCase();
    return this.getBeatActorsList(beatWorldState).find(c => c.id.toUpperCase() === upper);
  }

  private buildSceneLightingLockBlock(
    scene?: MovieScene | DirectorScene,
    sequence?: MovieSequence | DirectorSequence,
    blenderMeta?: any
  ): { lockBlock: string; legacyLine: string; summary?: string; compactSummary?: string } {
    const bibleLt = (scene as any)?.scene_bible?.lighting;
    if (bibleLt) {
      const legacyLine = `[LIGHTING] key: ${bibleLt.key_direction}, ${bibleLt.key_kelvin}K. fill: ${bibleLt.fill_kelvin}K. contrast: ${bibleLt.contrast_ratio}. palette: ${bibleLt.palette}. film: ${bibleLt.film_emulation}.`;
      const summary = `${bibleLt.key_direction} key, ${bibleLt.key_kelvin}K key / ${bibleLt.fill_kelvin}K fill, contrast ${bibleLt.contrast_ratio}, ${bibleLt.palette}, ${bibleLt.film_emulation}`;
      const lockBlock = `[SCENE_LIGHTING_LOCK] ${summary}. Maintain identical color temperature (Kelvin), key/fill contrast ratio, shadow depth, and exposure across every shot in this scene matching image_1's 3D lighting vectors. Do NOT shift room or facial color temperature warmer or cooler due to prop color adjectives or dramatic metaphors in [SHOT_DELTA], and do NOT copy neutral 5600K studio lighting from character/prop reference sheets.`;
      return { lockBlock, legacyLine, summary, compactSummary: summary };
    }

    const sceneLocId = String((scene as any)?.location_id || '').trim().toUpperCase();
    const matchedLoc = Array.isArray((sequence as any)?.locations)
      ? (sequence as any).locations.find((l: any) => String(l?.id || '').trim().toUpperCase() === sceneLocId) ||
        ((sequence as any).locations.length === 1 ? (sequence as any).locations[0] : undefined)
      : undefined;
    const locPrompt = String(matchedLoc?.location_prompt || '').trim();
    const primaryLighting = String(blenderMeta?.camera_backdrop?.primary_lighting || '').trim();
    const timeOfDay = String((scene as any)?.time_of_day || (sequence as any)?.metadata?.time_of_day || '').trim();
    const globalStyle = String((sequence as any)?.metadata?.global_style || '').trim();
    const isNightLikeTime = /\b(?:night|dusk|evening)\b/i.test(timeOfDay);
    const isDaylightTag = /\b(?:daylight|sunlight)\b/i.test(primaryLighting);

    const compactParts: string[] = [];
    if (primaryLighting && !(isNightLikeTime && isDaylightTag)) {
      compactParts.push(`primary_lighting: ${primaryLighting.replace(/_/g, ' ')}`);
    }
    if (timeOfDay) compactParts.push(`time_of_day: ${timeOfDay}`);

    const parts: string[] = [];
    if (locPrompt) parts.push(locPrompt);
    parts.push(...compactParts);
    if (globalStyle && !locPrompt) parts.push(`style: ${globalStyle}`);

    if (parts.length === 0) {
      return { lockBlock: '', legacyLine: '' };
    }

    const summary = parts.join('; ');
    const compactSummary = compactParts.length > 0 ? compactParts.join('; ') : undefined;
    const lockBlock = `[SCENE_LIGHTING_LOCK] Canonical scene lighting: ${summary}. Maintain 100% consistent color temperature (Kelvin), key/fill contrast ratio, practical light quality, and shadow darkness across every shot in this scene matching image_1's 3D lighting vectors. Do NOT shift room or facial color temperature warmer or cooler due to prop color adjectives (e.g. amber, gold, crimson) or dramatic metaphors in [SHOT_DELTA], and do NOT copy neutral 5600K studio lighting from character/prop reference sheets.`;
    return { lockBlock, legacyLine: '', summary, compactSummary };
  }

  private sanitizeOutOfFrameHandDetails(
    visualDetails: string,
    shot: MovieShot | DirectorShot | undefined,
    blenderMeta: any,
    verifiedShotProps: ResolvedPropReference[],
    charCount: number
  ): string {
    if (!visualDetails || charCount !== 1 || verifiedShotProps.length > 0) {
      return visualDetails;
    }
    const shotTypeUpper = String((shot as any)?.shot_type || (shot as any)?.camera?.composition || '').toUpperCase();
    if (!['CU', 'ECU'].includes(shotTypeUpper)) {
      return visualDetails;
    }
    const chars = Array.isArray(blenderMeta?.characters_in_frame) ? blenderMeta.characters_in_frame : [];
    const singleBox = chars.length === 1 && Array.isArray(chars[0]?.box_2d) && chars[0].box_2d.length === 4 ? chars[0].box_2d : null;
    if (!singleBox || singleBox[3] < 0.96 || singleBox[3] - singleBox[1] < 0.88) {
      return visualDetails;
    }
    const offFrameHandCueRe = /\b(?:knuckles?|thumbnails?|bare\s+hands?|fingertips?|amber\s+flake|gilding\s+crusts?|oil\s+size|wood-soot|mid-scrape)\b/i;
    if (!offFrameHandCueRe.test(visualDetails)) {
      return visualDetails;
    }

    let cleaned = visualDetails
      .replace(/\s*,?\s*with\s+(?:his|her|their)\s+bare\s+hands[^:;.]*/gi, '')
      .replace(/:\s*[^.;]*(?:knuckles?|thumbnails?|gilding\s+crusts?|amber\s+flake|wood-soot|mid-scrape)[^.;]*?(?=(?:\s+(?:as|while|when)\s+[A-Z]|\s*\.|$))/gi, ' ')
      .replace(/;\s*[^.;]*(?:knuckles?|thumbnails?|gilding\s+crusts?|amber\s+flake|wood-soot|mid-scrape)[^.;]*?(?=(?:\s+(?:while|as|when)\b|\s*\.|$))/gi, ' ')
      .replace(/\s{2,}/g, ' ')
      .replace(/\s+([.,;])/g, '$1')
      .trim();

    if (!cleaned) {
      cleaned = `Close-up on ${(shot as any)?.subject || 'subject'}.`;
    }
    return `${cleaned} [OUT-OF-FRAME HANDS]: Hands and tabletop lie below the bottom frame edge — frame ONLY head, neck, and upper shoulders as in image_1.`;
  }

  private formatOffscreenEntryEdge(screenEdge?: string): string {
    if (!screenEdge) return 'outer frame edge';
    const normalized = String(screenEdge).trim().toLowerCase().replace(/_/g, '-');
    return normalized ? `${normalized} edge` : 'outer frame edge';
  }

  private resolveCharacterSheetBuffer(
    characterSheets: Map<string, Buffer>,
    rawId: string,
    resolvedId: string
  ): Buffer | undefined {
    const direct =
      characterSheets.get(rawId) ||
      characterSheets.get(resolvedId) ||
      characterSheets.get(rawId.toUpperCase()) ||
      characterSheets.get(resolvedId.toUpperCase());
    if (direct) return direct;
    const rawUpper = rawId.trim().toUpperCase();
    const resUpper = resolvedId.trim().toUpperCase();
    for (const [k, buf] of characterSheets.entries()) {
      const ku = String(k).trim().toUpperCase();
      if (ku === rawUpper || ku === resUpper) {
        return buf;
      }
    }
    return undefined;
  }

  private async compositeInteractingLimbsOnInsertPlate(
    plateBuffer: Buffer,
    interactingIds: string[],
    blenderMeta: any,
    scene: MovieScene | DirectorScene,
    sequence: MovieSequence | DirectorSequence,
    shot: MovieShot | DirectorShot,
    characterSheets: Map<string, Buffer>,
    options?: ImageProviderOptions
  ): Promise<Buffer> {
    if (!Array.isArray(interactingIds) || interactingIds.length === 0 || !this.imageProvider?.editMannequin) {
      return plateBuffer;
    }
    const offscreenDirs = blenderMeta?.offscreen_character_directions || {};
    const vdText = String(shot?.visual_details || '').trim();
    const allCharIds = [
      ...(sequence.characters || []).map(c => String(c.id || '').trim()),
      ...((scene.scene_bible?.cast || []) as any[]).map(c => String(c?.id || '').trim()),
      ...interactingIds,
    ].filter(Boolean);
    const activeLimbIds = filterActiveLimbInteractingCharacters(interactingIds, vdText, allCharIds);
    const activeSet = new Set(activeLimbIds);
    const droppedBystanders = [
      ...new Set(
        interactingIds
          .map(c => String(c || '').trim().toUpperCase())
          .filter(c => c && !activeSet.has(c))
      ),
    ];
    if (droppedBystanders.length > 0) {
      console.log(
        `[MannequinEditor] Filtered passive bystander(s) from INSERT limb composite on ${shot.shot_id || (shot as any).id || 'INSERT'}: ${droppedBystanders.join(', ')} -> keeping [${activeLimbIds.join(', ')}]`
      );
    }

    const isFootwearBeat = /\b(?:boots?|shoes?|heels?|foot|feet|step|steps|stepping|kicks?|toe)\b/i.test(vdText);
    const COMPLEMENTARY_EDGE: Record<string, string> = {
      bottom_left: 'bottom_right',
      bottom_right: 'bottom_left',
      top_left: 'top_right',
      top_right: 'top_left',
      left: 'right',
      right: 'left',
      top: 'bottom',
      bottom: 'top',
    };
    const usedEdges = new Set<string>();
    let currentImage = plateBuffer;

    for (let idx = 0; idx < activeLimbIds.length; idx++) {
      const rawId = String(activeLimbIds[idx] || '').trim();
      if (!rawId) continue;
      const resolvedId = this.resolveCharacterId(rawId, sequence) || rawId;
      const charBuffer = this.resolveCharacterSheetBuffer(characterSheets, rawId, resolvedId);
      if (!charBuffer) {
        console.warn(
          `[MannequinEditor] Character reference sheet not found for interacting character ${rawId} (${resolvedId}). Skipping limb composite.`
        );
        continue;
      }

      const castMember = scene.scene_bible?.cast?.find(
        (c: any) => String(c.id).toUpperCase() === rawId.toUpperCase() || String(c.id).toUpperCase() === resolvedId.toUpperCase()
      );
      const seqChar = sequence.characters?.find(
        c => String(c.id).toUpperCase() === rawId.toUpperCase() || String(c.id).toUpperCase() === resolvedId.toUpperCase()
      );
      const dnaRaw = String((castMember as any)?.dna || (seqChar as any)?.dna_prompt || '').trim();
      const wardrobeRaw = String(castMember?.wardrobe || (seqChar as any)?.wardrobe || (seqChar as any)?.wardrobe_default || '').trim();
      const appearanceParts = [dnaRaw, wardrobeRaw && !dnaRaw.includes(wardrobeRaw) ? `wardrobe: ${wardrobeRaw}` : '']
        .filter(Boolean)
        .join('; ');

      const edgeInfo = offscreenDirs[rawId.toUpperCase()] || offscreenDirs[resolvedId.toUpperCase()];
      const rawEdge = String(edgeInfo?.screen_edge || '')
        .trim()
        .toLowerCase()
        .replace(/-/g, '_');
      let chosenEdge = rawEdge;
      if (idx > 0 && chosenEdge && usedEdges.has(chosenEdge)) {
        const alt = COMPLEMENTARY_EDGE[chosenEdge];
        if (alt && !usedEdges.has(alt)) {
          chosenEdge = alt;
        }
      }
      if (chosenEdge) usedEdges.add(chosenEdge);
      const edgeLabel = this.formatOffscreenEntryEdge(chosenEdge || edgeInfo?.screen_edge);

      const isShirtless = /\b(?:shirtless|bare\s+chest|bare\s+torso|no\s+shirt)\b/i.test(appearanceParts);
      const limbKind = isFootwearBeat
        ? `${resolvedId}'s leather boot/shoe, ankle, and lower trouser cuff`
        : isShirtless
          ? `${resolvedId}'s bare hand, fingers/knuckles, skin tone, and bare wrist/forearm (shirtless — NO shirt sleeve or cuff)`
          : `${resolvedId}'s hand, fingers/knuckles, skin tone, and forearm sleeve/cuff fabric`;
      const preserveClause =
        idx > 0
          ? `Preserve 100% of image_1 including all props, typography, tabletop lighting, and the already-composited character limb(s) from prior passes — add ONLY ${resolvedId}'s limb. Enter cleanly from the ${edgeLabel} without severing, overlapping, or replacing the existing wrist/forearm or stacking a duplicate hand of the same handedness on top of it.`
          : `Preserve 100% of image_1's prop geometry, printed typography, surface textures, lighting, and camera angle unchanged.`;

      const limbPrompt = [
        `Macro insert limb composite for shot ${shot.shot_id || (shot as any).id || 'INSERT'}:`,
        `image_1 is the photorealistic 16:9 macro prop plate. ${preserveClause}`,
        `image_2 is ${resolvedId}'s canonical character reference sheet (${appearanceParts || resolvedId}).`,
        `Match ONLY ${limbKind} accurately from image_2, entering image_1 solely from the ${edgeLabel} to perform the exact physical contact in [ACTION]: ${vdText || `interacting with ${shot.subject || 'the prop'}`}.`,
        `STRICT FRAMING LOCK: This is a tight macro detail shot — NEVER paint ${resolvedId}'s head, face, neck, shoulders, or full torso anywhere in frame, and keep all prop objects in image_1 anchored identically without moving or duplicating them.`,
      ].join('\n\n');

      console.log(
        `[MannequinEditor] Limb composite step ${idx + 1}/${activeLimbIds.length} for ${resolvedId} entering from ${edgeLabel}`
      );
      try {
        const edited = await this.imageProvider.editMannequin!(currentImage, [charBuffer], limbPrompt, options);
        if (Buffer.isBuffer(edited) && edited.length > 0) {
          currentImage = edited;
          if (options?.outputDir) {
            try {
              await fs.mkdir(options.outputDir, { recursive: true });
              const safeId = resolvedId.replace(/[^a-zA-Z0-9_-]/g, '_');
              const limbPath = path.join(options.outputDir, `step_limb_${idx + 1}_${safeId}.png`);
              await fs.writeFile(limbPath, currentImage);
              console.log(`[MannequinEditor] Saved limb composite image to ${limbPath}`);
            } catch (fsError) {
              console.error(`[MannequinEditor] Failed to save limb composite image for ${resolvedId}:`, fsError);
            }
          }
        } else {
          console.warn(`[MannequinEditor] Limb composite returned empty buffer for ${resolvedId}; keeping prior plate.`);
        }
      } catch (err) {
        console.error(`[MannequinEditor] Limb composite failed for ${resolvedId}:`, err);
      }
    }

    return currentImage;
  }

  /**
   * Edits the Blender beauty render by replacing visible mannequins with photorealistic characters
   * sequentially, one-by-one, using the Gemini Image Provider's editMannequin capability.
   */
  async editShot(
    beautyImage: Buffer,
    blenderMeta: any,
    scene: MovieScene | DirectorScene,
    sequence: MovieSequence | DirectorSequence,
    shot: MovieShot | DirectorShot,
    characterSheets: Map<string, Buffer>,
    options?: ImageProviderOptions
  ): Promise<Buffer> {
    const charactersInFrame = blenderMeta?.characters_in_frame || [];
    const activeQa = options?.qaGate || this.qaGate;

    if (typeof this.imageProvider.editMannequin !== 'function') {
      throw new Error(`The configured ImageProvider does not support editMannequin operations.`);
    }

    // Add structured context blocks to guide character relative positioning and style
    let baseContextBlock = '';

    const standingSetId = scene.standing_set_id || blenderMeta?.standing_set_id;
    const standingSetDesc = scene.standing_set_description || blenderMeta?.standing_set_description;
    if (standingSetId && standingSetDesc) {
      //baseContextBlock += `\n\n[STANDING SET] Location: "${standingSetId}". ${standingSetDesc}`;
      baseContextBlock += `\n\n[STANDING SET] Location: "${standingSetId}".`;
    }

    const sceneLightingInfo = this.buildSceneLightingLockBlock(scene, sequence, blenderMeta);
    if (sceneLightingInfo.legacyLine) {
      baseContextBlock += `\n\n${sceneLightingInfo.legacyLine}`;
    }
    if (sceneLightingInfo.lockBlock) {
      baseContextBlock += `\n\n${sceneLightingInfo.lockBlock}`;
    }

    const backdropLockBlock = this.buildBackdropArchitectureLock(blenderMeta);
    if (backdropLockBlock) {
      baseContextBlock += backdropLockBlock;
    }

    const cameraName = String(blenderMeta?.camera?.name || '').toUpperCase();
    const isPropSubject = Boolean(
      shot?.subject &&
        ((options as any)?.propReferences?.has(shot.subject) ||
          ((sequence as any)?.props || []).some(
            (p: any) => String(p?.id || '').toUpperCase() === String(shot.subject).toUpperCase()
          ) ||
          (Array.isArray(blenderMeta?.props_in_frame) &&
            blenderMeta.props_in_frame.some(
              (p: any) => String(p?.prop_id || '').toUpperCase() === String(shot.subject).toUpperCase()
            )))
    );
    const isCharacterCamera =
      !isPropSubject &&
      (cameraName.startsWith('CAM_CU_') ||
        cameraName.startsWith('CAM_MCU_') ||
        cameraName.startsWith('CAM_MS_') ||
        cameraName.startsWith('CAM_OTS_') ||
        cameraName.startsWith('CAM_2S_') ||
        cameraName.startsWith('CAM_MASTER_') ||
        cameraName.startsWith('CAM_REACTION_'));
    const shotTypeUpper = (shot?.shot_type || (shot as any)?.camera?.composition || '').toUpperCase();
    const isPropInsertShot = ['INSERT', 'CU', 'ECU'].includes(shotTypeUpper) && isPropSubject && !isCharacterCamera;

    // Load the ID pass and depth pass if available (loaded before zero-character / prop-insert branches)
    const idPassPath = blenderMeta?.id_pass_path;
    let idPassBuffer: Buffer | null = Buffer.isBuffer((options as any)?.idPassImage)
      ? (options as any).idPassImage
      : null;
    if (!idPassBuffer && idPassPath) {
      try {
        idPassBuffer = await fs.readFile(idPassPath);
      } catch (e) {
        console.warn(`[MannequinEditor] Could not load ID pass image from path: ${idPassPath}`, e);
      }
    }

    const explicitDepthPath = blenderMeta?.depth_path;
    const derivedDepthPath =
      !explicitDepthPath && typeof idPassPath === 'string' && /id_pass/i.test(path.basename(idPassPath))
        ? path.join(path.dirname(idPassPath), path.basename(idPassPath).replace(/id_pass/i, 'depth'))
        : undefined;
    const depthPath = explicitDepthPath || derivedDepthPath;
    let depthBuffer: Buffer | null = Buffer.isBuffer((options as any)?.depthImage)
      ? (options as any).depthImage
      : null;
    if (!depthBuffer && depthPath) {
      try {
        depthBuffer = await fs.readFile(depthPath);
      } catch {
        depthBuffer = null;
      }
    }

    // Resolve and pixel-verify visible props in frame up front so both zero-character shots
    // and multi-character shots replace red/dark-bottle 3D proxies consistently.
    const rawShotProps = this.resolveRelevantPropsForShot(
      shot,
      scene,
      sequence,
      blenderMeta,
      (options as any)?.propReferences,
      (options as any)?.propWorldLocations
    );
    const verifiedShotProps = await this.analyzeVisiblePropsInImage(
      rawShotProps,
      beautyImage,
      idPassBuffer,
      (options as any)?.propReferences,
      sequence
    );

    const buildContextBlock = (charCount: number): string => {
      const sanitizedSetDetails = this.sanitizeVisualDetailsForExisting3DSetProps(
        shot.visual_details,
        sequence,
        blenderMeta,
        verifiedShotProps,
        charCount
      );
      const sanitizedDetails = this.sanitizeOutOfFrameHandDetails(
        sanitizedSetDetails,
        shot,
        blenderMeta,
        verifiedShotProps,
        charCount
      );
      if (!sanitizedDetails) return baseContextBlock;
      return `${baseContextBlock}\n\n[SHOT_DELTA] ${sanitizedDetails}\nPROPS: The design, color, physical components, position, orientation, and existence of all props are controlled exclusively by image_1. Do not redesign, recolor, replace, add, remove, or duplicate props.`;
    };

    // If no named characters are in frame, run the realism pass and optional limb composite / continuity pass.
    if (charactersInFrame.length === 0) {
      console.log(`[MannequinEditor] No characters in frame for shot ${shot.shot_id || (shot as any).id}. Running realism pass.`);
      let stylizedImage =
        (await this.stylizeBlenderRender(
          beautyImage,
          buildContextBlock(0),
          { ...options, blenderMeta, sequence, idPassBuffer, resolvedPropsOverride: verifiedShotProps } as any,
          shot,
          scene
        )) || beautyImage;
      const rawInteracting = Array.isArray((shot as any)?.interacting_characters)
        ? (shot as any).interacting_characters.filter((c: any) => typeof c === 'string' && c.trim().length > 0)
        : [];
      if (['INSERT', 'ECU'].includes(shotTypeUpper) && rawInteracting.length > 0) {
        stylizedImage = await this.compositeInteractingLimbsOnInsertPlate(
          stylizedImage,
          rawInteracting,
          blenderMeta,
          scene,
          sequence,
          shot,
          characterSheets,
          options
        );
        return stylizedImage;
      }
      const continuityRef = (options as any)?.continuityReference || (options as any)?.locationReference;
      if (continuityRef && Buffer.isBuffer(continuityRef) && !isPropInsertShot) {
        stylizedImage =
          (await this.alignContinuityWorld(
            continuityRef,
            stylizedImage,
            [],
            scene,
            1,
            { ...options, beautyImage, resolvedPropsOverride: verifiedShotProps } as any,
            shot
          )) || stylizedImage;
      }
      return stylizedImage;
    }

    // Verify each character's mannequin color is actually visible in the
    // rendered ID pass image. Frustum-based metadata can include actors
    // that are technically "in frustum" but not actually visible.
    const verifiedCharacters: any[] = [];
    const shotBlocking = blenderMeta?.shot_blocking || [];

    for (const entry of charactersInFrame) {
      const slotId = entry.actor_role;
      const blockingOverride = shotBlocking.find((b: any) => b.id === slotId);

      let isVisible = false;
      let idPassBox2d: [number, number, number, number] | undefined;
      if (blockingOverride && typeof blockingOverride.visible === 'boolean') {
        if (blockingOverride.visible === false) {
          isVisible = false;
          console.log(`[MannequinEditor] Character ${entry.character_id} (${slotId}) explicitly hidden via shot_blocking.`);
        } else {
          // If explicitly marked visible, run color check to verify they aren't completely clipped/absent
          const color = entry.mannequin_color || '';
          if (!color || !idPassBuffer) {
            isVisible = true;
          } else {
            const idBounds = await this.getMannequinIdPassBounds(idPassBuffer, color, beautyImage);
            isVisible = idBounds.visible;
            idPassBox2d = idBounds.box2d;
            console.log(`[MannequinEditor] Character ${entry.character_id} (${slotId}) visibility from ID pass relaxed check: ${isVisible}`);
            if (!isVisible) {
              console.log(
                `[MannequinEditor] Filtered out ${entry.character_id} (${color.toUpperCase()}) — ${
                  idBounds.occludedInBeauty ? 'occluded in beauty plate' : 'color not detected in ID pass'
                } for shot ${shot.shot_id || (shot as any).id}.`
              );
            }
          }
        }
      } else {
        const color = entry.mannequin_color || '';
        if (!color || !idPassBuffer) {
          isVisible = true;
        } else {
          const idBounds = await this.getMannequinIdPassBounds(idPassBuffer, color, beautyImage);
          isVisible = idBounds.visible;
          idPassBox2d = idBounds.box2d;
          if (!isVisible) {
            console.log(
              `[MannequinEditor] Filtered out ${entry.character_id} (${color.toUpperCase()}) — ${
                idBounds.occludedInBeauty ? 'occluded in beauty plate' : 'color not detected in ID pass'
              } for shot ${shot.shot_id || (shot as any).id}.`
            );
          }
        }
      }

      if (isVisible && idPassBox2d) {
        const [bx0, by0, bx1] = idPassBox2d;
        const visW = bx1 - bx0;
        const isBorderClipped = (bx0 <= 0.015 && bx1 < 0.12) || (bx1 >= 0.985 && bx0 > 0.88);
        const isHeadlessEdgeSliver = isBorderClipped && (visW < 0.065 || (visW < 0.09 && by0 > 0.35));
        const shotSubjUpper = String(shot?.subject || '').trim().toUpperCase();
        const charIdUpper = String(entry.character_id || '').trim().toUpperCase();
        const isPrimaryShotSubject = Boolean(charIdUpper && (shotSubjUpper === charIdUpper || shotSubjUpper.includes(charIdUpper)));
        if (isHeadlessEdgeSliver && !isPrimaryShotSubject) {
          const color = entry.mannequin_color || '';
          console.log(
            `[MannequinEditor] Culling headless edge-clipped mannequin sliver ${entry.character_id} (${color.toUpperCase()}) ` +
            `[id_pass box=${idPassBox2d.map((v) => (v * 100).toFixed(1) + '%').join(', ')}] and erasing from beauty plate on shot ${shot.shot_id || (shot as any).id}.`
          );
          beautyImage = await this.eraseEdgeClippedMannequinSliver(beautyImage, idPassBuffer, color, idPassBox2d);
          isVisible = false;
        }
      }

      if (isVisible) {
        verifiedCharacters.push(entry);
      }
    }
    // Insert / detail shots focus primarily on props and objects when the subject is a known prop reference.
    // If no actor interaction is declared on a prop detail shot, filter out background character mannequins.
    // However, if the subject is a character (e.g. CU/Insert of Chloe/Lieutenant) or camera is a character camera,
    // characters in frame must be preserved and replaced with full fidelity.
    const visualDetailsWithoutAutoClause = (shot?.visual_details || '').replace(
      /\s+as\s+[A-Z0-9_]+\s+interacts\s+with,\s+touches,\s+or\s+points\s+towards\s+it\.?/gi,
      ''
    );
    const hasActorInteraction = Boolean(
      (shot as any)?.actor_interaction ||
      (shot as any)?.interacting_actor ||
      ((shot as any)?.interaction && String((shot as any).interaction).toLowerCase().includes('actor')) ||
      (visualDetailsWithoutAutoClause && /(?:hand|finger|touch|hold|reach|point|pour|pick|grab|carry|handle|drop|take|give|pass)/i.test(visualDetailsWithoutAutoClause))
    );

    if (isPropInsertShot && !hasActorInteraction) {
      console.log(`[MannequinEditor] Shot ${shot.shot_id || (shot as any).id} is a pure prop ${shotTypeUpper} shot (Subject: ${shot.subject || 'prop'}). Filtering out background character mannequins.`);
      verifiedCharacters.length = 0;
    }

    const contextBlock = buildContextBlock(verifiedCharacters.length);

    // If no verified characters remain, run the realism pass and location continuity pass.
    if (verifiedCharacters.length === 0) {
      console.log(`[MannequinEditor] No verified characters in frame for shot ${shot.shot_id || (shot as any).id}. Running realism pass.`);
      let stylizedImage =
        (await this.stylizeBlenderRender(
          beautyImage,
          contextBlock,
          { ...options, blenderMeta, sequence, idPassBuffer, resolvedPropsOverride: verifiedShotProps } as any,
          shot,
          scene
        )) || beautyImage;
      const continuityRef = (options as any)?.continuityReference || (options as any)?.locationReference;
      if (continuityRef && Buffer.isBuffer(continuityRef) && !isPropInsertShot) {
        stylizedImage =
          (await this.alignContinuityWorld(
            continuityRef,
            stylizedImage,
            [],
            scene,
            1,
            { ...options, beautyImage, resolvedPropsOverride: verifiedShotProps } as any,
            shot
          )) || stylizedImage;
      }
      return stylizedImage;
    }

    // Sort characters from furthest to closest to the camera (descending absolute depth).
    // z_local is negative in camera coordinates, so further characters have more negative z_local (larger absolute value).
    const sortedCharacters = [...verifiedCharacters].sort((a: any, b: any) => {
      const aDepth = a.z_local !== undefined ? Math.abs(a.z_local) : null;
      const bDepth = b.z_local !== undefined ? Math.abs(b.z_local) : null;

      if (aDepth !== null && bDepth !== null) {
        return bDepth - aDepth; // Descending depth (furthest to closest)
      }

      // Fallback: ots_foreground is closest (should be last)
      const aIsForeground = a.role_in_shot === 'ots_foreground';
      const bIsForeground = b.role_in_shot === 'ots_foreground';
      if (aIsForeground && !bIsForeground) return 1;
      if (!aIsForeground && bIsForeground) return -1;

      return 0;
    });

    console.log(`[MannequinEditor] Sequentially editing ${sortedCharacters.length} character(s) in frame for shot ${shot.shot_id || (shot as any).id}.`);

    let currentImage = beautyImage;
    let stepIndex = 1;
    const beatWorldState = Array.isArray((scene as any)?.world_states)
      ? (scene as any).world_states.find((ws: any) => ws.beat_id === (shot as any)?.beat)
      : undefined;

    // Pre-composite any solid-red 3D prop proxy (e.g. CRYSTAL_DECANTER in shot_010, shot_016, shot_041)
    // before character replacement turns (while masking out mannequin ID pixels via idPassBuffer) so
    // character turns never see a raw red plastic cylinder on the sideboard or confuse it with a RED mannequin.
    for (const prop of verifiedShotProps) {
      if (prop.isRedProxy) {
        const preComp = await this.compositeRedProxyFromReference(currentImage, prop, idPassBuffer);
        if (preComp) {
          currentImage = preComp;
          (prop as any)._preCompositedBeforeChars = true;
          if (prop.box2d) {
            (prop as any)._fullProxyBox2d = [...prop.box2d];
          }
        }
      } else if (prop.isFaintGlassProxy && prop.box2d) {
        const preGlass = await this.compositeFaintGlassPropFromReference(currentImage, prop, idPassBuffer);
        if (preGlass) {
          currentImage = preGlass;
        }
      }
    }

    for (const entry of sortedCharacters) {
      const color = entry.mannequin_color;
      const resolvedId = this.resolveCharacterId(entry.character_id, sequence) || entry.character_id;
      const charBuffer = characterSheets.get(entry.character_id) || characterSheets.get(resolvedId);

      if (!charBuffer) {
        console.warn(`[MannequinEditor] Character reference sheet not found in map for character ID: ${entry.character_id} (${resolvedId}). Skipping replacement.`);
        continue;
      }

      // Look up wardrobe from scene bible or sequence characters
      let wardrobe = 'standard attire';
      const castMember = scene.scene_bible?.cast?.find((c: any) => c.id === entry.character_id || c.id === resolvedId);
      const seqChar = sequence.characters?.find(c => c.id === entry.character_id || c.id === resolvedId);
      const rawWardrobe = castMember?.wardrobe || (seqChar as any)?.wardrobe || (seqChar as any)?.wardrobe_default;
      const dna = castMember?.dna || (seqChar as any)?.dna_prompt;
      const dnaStr = dna ? String(dna) : '';
      const wearingMatches = dnaStr
        ? Array.from(dnaStr.matchAll(/\b(?:wearing|wears|dressed in|clad in)\s+([^.;\n]+)/gi))
        : [];
      const wearingClause =
        wearingMatches.length > 0
          ? wearingMatches[wearingMatches.length - 1][1].trim().replace(/\.$/, '')
          : '';
      if (rawWardrobe && rawWardrobe !== 'standard attire' && rawWardrobe !== 'Standard') {
        wardrobe = rawWardrobe.trim().replace(/\.$/, '');
        if (
          wearingClause &&
          /\b(?:headphones?|headset)\b/i.test(wearingClause) &&
          !/\b(?:headphones?|headset)\b/i.test(wardrobe)
        ) {
          wardrobe = `${wardrobe}, ${wearingClause}`;
        }
      } else if (dnaStr) {
        const dotCommaParts = dnaStr.split(/\.\s*,\s*/);
        const trailingWardrobe =
          dotCommaParts.length > 1
            ? dotCommaParts.slice(1).join(', ').trim().replace(/\.$/, '')
            : '';
        if (trailingWardrobe && wearingClause) {
          const wearingHasHeadset = /\b(?:headphones?|headset)\b/i.test(wearingClause);
          const trailingHasHeadset = /\b(?:headphones?|headset)\b/i.test(trailingWardrobe);
          wardrobe = wearingHasHeadset && trailingHasHeadset
            ? trailingWardrobe
            : `${trailingWardrobe}, ${wearingClause}`;
        } else if (trailingWardrobe) {
          wardrobe = trailingWardrobe;
        } else if (wearingClause) {
          wardrobe = wearingClause;
        } else if (rawWardrobe) {
          wardrobe = rawWardrobe.trim().replace(/\.$/, '');
        }
      } else if (rawWardrobe) {
        wardrobe = rawWardrobe.trim().replace(/\.$/, '');
      }
      // Normalize contradictory or slash-ambiguous headphone/headset placement (e.g. "over one ear" + "around neck/ear")
      // so intra-shot keyframes never oscillate between headphones on the head vs around the neck.
      const combinedHeadgearContext = `${dna || ''} ${wardrobe}`;
      if (
        /\b(?:headphones?|headset)\b/i.test(combinedHeadgearContext) &&
        (/\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck\s*\/\s*ears?\b/i.test(combinedHeadgearContext) ||
          (/\b(?:over\s+(?:one\s+|both\s+|her\s+|his\s+|their\s+|the\s+)?ears?|on\s+(?:her\s+|his\s+|their\s+|the\s+)?head)\b/i.test(
            combinedHeadgearContext
          ) &&
            /\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck\b/i.test(combinedHeadgearContext)))
      ) {
        wardrobe = wardrobe.replace(
          /\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck(?:\s*\/\s*ears?)?\b/gi,
          'worn on head over ears'
        );
      }

      const shotPostures = (shot as any)?.character_postures;
      const postureRaw = entry.posture || shotPostures?.[entry.character_id] || shotPostures?.[resolvedId] || 'standing';
      const activePoseId =
        resolveCharacterPoseId(
          resolvedId,
          shot as any,
          entry as any,
          this.findBeatActorState(beatWorldState, resolvedId)
        ) || resolveCharacterPoseId(entry.character_id, shot as any, entry as any);
      const poseMeta = resolvePosePromptMetadata(activePoseId);
      const hasActivePose = Boolean(poseMeta);
      const isOffScreenOrVoiceOnlyChar = (cid: string | undefined): boolean => {
        if (!cid) return false;
        const upper = String(cid).trim().toUpperCase();
        const seqChar = (sequence.characters || []).find(
          (c: any) => String(c?.id || '').trim().toUpperCase() === upper
        );
        const presence = String((seqChar as any)?.presence || '').toLowerCase();
        return presence === 'voice_only' || presence === 'off_screen';
      };
      const partnerEntry =
        charactersInFrame.length > 1
          ? charactersInFrame.find(
              (c: any) =>
                c !== entry &&
                String(c?.character_id || '').toUpperCase() !== resolvedId.toUpperCase() &&
                !isOffScreenOrVoiceOnlyChar(c?.character_id)
            ) || charactersInFrame.find((c: any) => c !== entry && !isOffScreenOrVoiceOnlyChar(c?.character_id))
          : undefined;
      const beatActors = this.getBeatActorsList(beatWorldState);
      const partnerLookupId =
        partnerEntry?.character_id ||
        Object.keys(shotPostures || {}).find(
          k => k.toUpperCase() !== resolvedId.toUpperCase() && !isOffScreenOrVoiceOnlyChar(k)
        ) ||
        beatActors.find(
          c => c.id.toUpperCase() !== resolvedId.toUpperCase() && !isOffScreenOrVoiceOnlyChar(c.id)
        )?.id ||
        (sequence.characters || []).find(
          (c: any) =>
            String(c?.id || '').toUpperCase() !== resolvedId.toUpperCase() &&
            !isOffScreenOrVoiceOnlyChar(c?.id)
        )?.id;
      const hasOnScreenPartner = Boolean(partnerEntry || partnerLookupId);
      const partnerId = hasOnScreenPartner
        ? 'their conversation partner'
        : 'the console desk equipment in front of them';
      const partnerPostureRaw = hasOnScreenPartner
        ? partnerEntry?.posture ||
          (partnerLookupId ? shotPostures?.[partnerLookupId] || shotPostures?.[String(partnerLookupId).toUpperCase()] : undefined) ||
          this.findBeatActorState(beatWorldState, partnerLookupId)?.posture ||
          'standing'
        : undefined;
      const selfIsSeated = /\b(?:sit|sitting|seated)\b/i.test(String(postureRaw));
      const partnerIsSeated =
        partnerPostureRaw !== undefined ? /\b(?:sit|sitting|seated)\b/i.test(String(partnerPostureRaw)) : undefined;
      const hasDownwardGazePitch =
        typeof (entry as any).gaze_pitch_deg === 'number' && (entry as any).gaze_pitch_deg <= -3.5;
      const verticalPitch: 'upward' | 'downward' | 'level' =
        (entry as any).partner_vertical_direction === 'upward' ||
        (hasOnScreenPartner && selfIsSeated && partnerIsSeated === false)
          ? 'upward'
          : (entry as any).partner_vertical_direction === 'downward' ||
              hasDownwardGazePitch ||
              (hasOnScreenPartner && !selfIsSeated && partnerIsSeated === true) ||
              (!hasOnScreenPartner && selfIsSeated)
            ? 'downward'
            : 'level';
      const partnerHeadCoords =
        partnerEntry && Array.isArray(partnerEntry.box_2d) && partnerEntry.box_2d.length === 4
          ? ` (head/eyes at ~${Math.round(((partnerEntry.box_2d[0] + partnerEntry.box_2d[2]) / 2) * 100)}% horizontal, ~${Math.round((partnerEntry.box_2d[1] + (partnerEntry.box_2d[3] - partnerEntry.box_2d[1]) * 0.14) * 100)}% vertical from top)`
          : '';
      const verticalPitchClause =
        verticalPitch === 'upward'
          ? `with chin and eye gaze angled slightly UPWARD (~10° elevation) from their seated height toward standing ${partnerId}'s face/eyes`
          : verticalPitch === 'downward'
            ? selfIsSeated && !hasOnScreenPartner
              ? `with head and eye gaze angled slightly DOWNWARD (~10°–15° depression) toward the console desk surface and speakerphone/equipment in front of them`
              : `with head and eye gaze angled slightly DOWNWARD (~10° depression) from their standing height toward seated ${partnerId}'s face/eyes`
            : `at a direct level eye-line toward ${partnerId}'s eyes`;

      const sanitizedEntryFacing = entry.facing_direction
        ? String(entry.facing_direction)
            .replace(/\bfacing\s+front-left\s+towards\s+camera\b/gi, "angled 3/4 toward the left edge of the frame / to the character's own right, looking off-camera left")
            .replace(/\bfacing\s+front-right\s+towards\s+camera\b/gi, "angled 3/4 toward the right edge of the frame / to the character's own left, looking off-camera right")
            .replace(/\bfacing\s+forward\s+towards\s+camera\s*(?:\(frontal\s+view\))?/gi, 'frontal torso view (gaze directed off-axis — NOT looking into the camera lens)')
        : '';
      const rawFacingDesc =
        sanitizedEntryFacing ||
        (entry.facing_camera ? 'frontal torso view (gaze directed off-axis)' : 'facing backward away from camera');
      const isBackTurned =
        entry.facing_camera === false || /\b(?:back|backward|rear)\b/i.test(rawFacingDesc);
      const partnerScreenDir: 'frame_left' | 'frame_right' | undefined =
        (entry as any).partner_screen_direction === 'frame_left' || (entry as any).partner_screen_direction === 'frame_right'
          ? (entry as any).partner_screen_direction
          : partnerEntry?.screen_side === 'right' && entry.screen_side !== 'right'
            ? 'frame_right'
            : partnerEntry?.screen_side === 'left' && entry.screen_side !== 'left'
              ? 'frame_left'
              : undefined;
      const isSingleSubject = charactersInFrame.length === 1;
      const shotLookDir = isSingleSubject && !isBackTurned ? (shot as any)?.look_direction : undefined;
      const rawFacingPrimary = rawFacingDesc.replace(/\([^)]*\)/g, '').trim() || rawFacingDesc;
      const hasExplicitRawHorizDir = /\b(?:left|right)\b/i.test(rawFacingPrimary);
      const isFacingRight =
        shotLookDir === 'frame_right' ||
        (shotLookDir !== 'frame_left' &&
          (hasExplicitRawHorizDir ? /\bright\b/i.test(rawFacingPrimary) : !isBackTurned && partnerScreenDir === 'frame_right'));
      const isFacingLeft =
        shotLookDir === 'frame_left' ||
        (shotLookDir !== 'frame_right' &&
          (hasExplicitRawHorizDir ? /\bleft\b/i.test(rawFacingPrimary) : !isBackTurned && partnerScreenDir === 'frame_left'));
      const isSideProfile = !shotLookDir && /\bside\s+profile\b/i.test(rawFacingDesc);
      const isRawOutwardExit =
        hasExplicitRawHorizDir &&
        ((/\bright\b/i.test(rawFacingPrimary) && entry.screen_side === 'right') ||
          (/\bleft\b/i.test(rawFacingPrimary) && entry.screen_side === 'left'));
      const isPartnerInFrameTarget = Boolean(partnerEntry && !isRawOutwardExit);
      const facingDesc =
        isBackTurned && isFacingRight
          ? `three-quarter back-right profile (facing right and away from camera — rear back of coat and back of shoulders visible to camera matching the "Full Body Back" center panel of image_2, head/right cheek profile and nose pointing strictly RIGHT${isPartnerInFrameTarget ? ` toward ${partnerId} in-frame on screen-right${partnerHeadCoords} ${verticalPitchClause}` : ' toward the right edge of the frame'}; front chest, shirt front, and necktie hidden on the far side away from camera)`
          : isBackTurned && isFacingLeft
            ? `three-quarter back-left profile (facing left and away from camera — rear back of coat and back of shoulders visible to camera matching the "Full Body Back" center panel of image_2, head/left cheek profile and nose pointing strictly LEFT${isPartnerInFrameTarget ? ` toward ${partnerId} in-frame on screen-left${partnerHeadCoords} ${verticalPitchClause}` : ' toward the left edge of the frame'}; front chest, shirt front, and necktie hidden on the far side away from camera)`
            : isSideProfile && isFacingLeft
              ? `90-degree left side profile (walking/facing laterally toward the LEFT side of the room <-, with left profile of face and body oriented across the room toward ${partnerId} on camera-left${partnerHeadCoords} ${verticalPitchClause} — NOT turned toward the front-left camera corner)`
              : isSideProfile && isFacingRight
                ? `90-degree right side profile (walking/facing laterally toward the RIGHT side of the room ->, with right profile of face and body oriented across the room toward ${partnerId} on camera-right${partnerHeadCoords} ${verticalPitchClause} — NOT turned toward the front-right camera corner)`
                : !isBackTurned && isFacingLeft
                  ? isPartnerInFrameTarget
                    ? `three-quarter front-left (head, nose, and eyes turned toward the LEFT <-, which is to ${resolvedId}'s own anatomical RIGHT, locking gaze directly onto ${partnerId}'s face in-frame on screen-left${partnerHeadCoords} ${verticalPitchClause} — NEVER looking into the camera lens)`
                    : `three-quarter front-left with a tight conversational off-axis eyeline (head and eyes angled ~20°–30° past the LEFT side of the camera lens <-, which is to ${resolvedId}'s own anatomical RIGHT, looking off-camera at ${partnerId} ${verticalPitchClause} — both eyes clearly visible, NEVER turned into a hard 90° side profile and NEVER looking directly into the camera lens)`
                  : !isBackTurned && isFacingRight
                    ? isPartnerInFrameTarget
                      ? `three-quarter front-right (head, nose, and eyes turned toward the RIGHT ->, which is to ${resolvedId}'s own anatomical LEFT, locking gaze directly onto ${partnerId}'s face in-frame on screen-right${partnerHeadCoords} ${verticalPitchClause} — NEVER looking into the camera lens)`
                      : `three-quarter front-right with a tight conversational off-axis eyeline (head and eyes angled ~20°–30° past the RIGHT side of the camera lens ->, which is to ${resolvedId}'s own anatomical LEFT, looking off-camera at ${partnerId} ${verticalPitchClause} — both eyes clearly visible, NEVER turned into a hard 90° side profile and NEVER looking directly into the camera lens)`
                    : rawFacingDesc;
      (entry as any)._computedFacingDesc = facingDesc;
      (entry as any)._computedEyelineSummary = `${isFacingLeft ? 'looking screen-left' : isFacingRight ? 'looking screen-right' : 'off-axis'} ${verticalPitchClause}${partnerHeadCoords}`;
      const isBottomCropped =
        Array.isArray(entry.box_2d) && entry.box_2d.length === 4 && entry.box_2d[3] >= 0.96;
      const depthMeters = typeof entry.z_local === 'number' ? Math.abs(entry.z_local) : null;
      const focalLengthMm =
        typeof blenderMeta?.camera?.focal_length_mm === 'number'
          ? Math.round(blenderMeta.camera.focal_length_mm * 10) / 10
          : null;
      const boxWidth =
        Array.isArray(entry.box_2d) && entry.box_2d.length === 4 ? entry.box_2d[2] - entry.box_2d[0] : 1;
      const boxHeight =
        Array.isArray(entry.box_2d) && entry.box_2d.length === 4 ? entry.box_2d[3] - entry.box_2d[1] : 1;
      const isDistantBackground =
        (depthMeters !== null && depthMeters >= 3.8) || (boxWidth < 0.08 && boxHeight < 0.35);
      const hasOverlappingForegroundChar = charactersInFrame.some(
        (other: any) =>
          other !== entry &&
          typeof other?.z_local === 'number' &&
          typeof entry.z_local === 'number' &&
          other.z_local > entry.z_local + 1.5 &&
          Array.isArray(other?.box_2d) &&
          Array.isArray(entry.box_2d) &&
          other.box_2d[3] > entry.box_2d[3] + 0.15 &&
          Math.max(other.box_2d[0], entry.box_2d[0] - 0.08) <= Math.min(other.box_2d[2], entry.box_2d[2] + 0.08)
      );
      const analyzedVisibility =
        Array.isArray(entry.box_2d) && entry.box_2d.length === 4
          ? await this.analyzeVisibleMannequinMask(beautyImage, idPassBuffer, depthBuffer, entry.box_2d, color)
          : null;
      const isHoldoutLowerBodyOccluded = Boolean(
        analyzedVisibility?.visibleBox &&
          Array.isArray(entry.box_2d) &&
          entry.box_2d.length === 4 &&
          analyzedVisibility.visibleBox[3] <
            entry.box_2d[3] - 0.14 * Math.max(0.02, entry.box_2d[3] - entry.box_2d[1])
      );
      const isLowerBodyOccluded =
        !isBottomCropped &&
        Array.isArray(entry.box_2d) &&
        entry.box_2d.length === 4 &&
        (isHoldoutLowerBodyOccluded ||
          (await this.isMannequinLowerBodyOccludedInBeauty(beautyImage, idPassBuffer, color, entry.box_2d)) ||
          (hasOverlappingForegroundChar && entry.box_2d[3] < 0.82));

      const walkingCharSet = new Set(
        Array.isArray((options as any)?.walkingCharacterIds)
          ? (options as any).walkingCharacterIds.map((id: string) => String(id).toUpperCase())
          : []
      );
      const isMidpointWalkingChar =
        (options as any)?.frameRole === 'mid' &&
        (walkingCharSet.has(String(entry.character_id || '').toUpperCase()) ||
          walkingCharSet.has(String(resolvedId || '').toUpperCase())) &&
        postureRaw.toLowerCase().includes('stand');
      const posture = isMidpointWalkingChar
        ? isBottomCropped
          ? `walking in active mid-stride (${facingDesc}) with lower legs and feet cropped below the bottom edge of the frame at vertical 100%`
          : `walking in active mid-stride (${facingDesc}) with one foot stepping forward in the direction of travel`
        : postureRaw.replace(/_/g, ' ');
      let wardrobeForPrompt = isBackTurned
        ? wardrobe
            .split(',')
            .filter(
              clause =>
                !/\b(?:shirt|necktie|tie|cravat|bowtie)\b/i.test(clause) ||
                /\b(?:headphones?|headset|blazer|jacket|coat|suit|cardigan|sweater)\b/i.test(clause)
            )
            .join(',')
            .replace(/^,\s*/, '')
            .trim() || wardrobe
        : wardrobe;
      if (isBottomCropped || isLowerBodyOccluded) {
        wardrobeForPrompt =
          wardrobeForPrompt
            .replace(
              /,?\s*[^,;.]*\b(?:shoes|boots|clogs|loafers|oxfords|sneakers|heels|sandals|flats|slippers|footwear)\b[^,;.]*/gi,
              ''
            )
            .replace(/^,\s*/, '')
            .trim() || wardrobeForPrompt;
      }

      const depthPlaneDesc = isDistantBackground
        ? ` in the distant background (${depthMeters ? `${depthMeters.toFixed(1)}m from the camera, ` : ''}small background scale: ${Math.max(1, Math.round(boxWidth * 100))}% frame width by ${Math.max(1, Math.round(boxHeight * 100))}% frame height — NOT midground or foreground)`
        : depthMeters !== null
          ? ` at ${depthMeters.toFixed(1)}m camera depth`
          : '';
      const lensDesc = focalLengthMm !== null ? ` (${focalLengthMm}mm camera lens perspective)` : '';
      const charBoxDesc =
        Array.isArray(entry.box_2d) && entry.box_2d.length === 4
          ? `${depthPlaneDesc} within locked 2D screen box [horizontal ${Math.round(entry.box_2d[0] * 100)}%-${Math.round(entry.box_2d[2] * 100)}%, vertical ${Math.round(entry.box_2d[1] * 100)}%-${Math.round(entry.box_2d[3] * 100)}%]${lensDesc}`
          : depthPlaneDesc;

      const charWorldState = this.findBeatActorState(beatWorldState, resolvedId);
      const rawPropsHeld: string[] = Array.isArray(charWorldState?.props_held) ? charWorldState.props_held : [];
      const propsHeld = this.filterUnmodeledHeldProps(
        rawPropsHeld,
        shot,
        verifiedShotProps,
        charWorldState?.action
      );
      const rawCharCondition = charWorldState?.condition ? String(charWorldState.condition).trim() : '';
      const yawDeg = typeof (entry as any).yaw_deg === 'number' ? (entry as any).yaw_deg : undefined;
      const { promptCondition: charCondition, occludedByAngle: conditionOccludedByAngle } =
        this.resolveAngleAwareConditionText(
          rawCharCondition,
          resolvedId,
          isBackTurned,
          isSideProfile,
          isFacingLeft,
          isFacingRight,
          yawDeg
        );
      (entry as any)._resolvedAngleCondition = charCondition || undefined;
      const combinedAnatomicalText = [dnaStr, wardrobeForPrompt, rawCharCondition].filter(Boolean).join(' ');
      const anatomicalSideLockText = this.buildAnatomicalSideLockText(
        resolvedId,
        combinedAnatomicalText,
        isBackTurned,
        isSideProfile,
        isFacingLeft,
        isFacingRight,
        yawDeg
      );
      const conditionLockText = charCondition
        ? `\n- BEAT BODY DRESSING & CONDITION LOCK: ${resolvedId}'s authoritative physical condition/dressing for THIS beat is: ${charCondition}. ${
            conditionOccludedByAngle
              ? 'Do NOT paint front/far-side dressings onto this visible camera angle.'
              : `This beat-level condition OVERRIDES Reference Image 2 (image_2)'s default torso/dressing state when they differ — if Reference Image 2 already depicts this active dressing, replicate its exact strip layout, color, texture, and anatomical side consistently; if a dressing shown on Reference Image 2 is marked GONE/removed for this beat, OMIT it completely to show bare skin/bruising only; if a different active dressing is specified, render the specified active dressing instead.`
          }`
        : '';
      const heldPropSpecs = propsHeld
        .map((pid: string) => {
          const pDef = (sequence.props || []).find(p => p.id.toUpperCase() === pid.toUpperCase());
          return pDef ? `${pDef.id} (${pDef.prompt})` : pid;
        })
        .filter(Boolean);
      const heldPropLockText =
        heldPropSpecs.length > 0
          ? `\n- HELD PROP CONTINUITY LOCK: ${resolvedId} holds ONLY [${heldPropSpecs.join('; ')}]. Preserve the exact vessel/object shape, scale, color, and material specified above — DO NOT morph its design/dimensions or place any other unheld props into ${resolvedId}'s hands.`
          : poseMeta
            ? `\n- HELD PROP & ACTIVE POSE LOCK: ${resolvedId} is NOT holding any handheld props or loose objects in this beat. Strictly preserve ${resolvedId}'s intentional "${poseMeta.label}" (${poseMeta.poseId}) arm, hand, finger, and torso pose from the ${color.toUpperCase()} placeholder figure in image_1 — do NOT drop their arms down to their lap, armrests, or sides, and NEVER conjure any unheld props from [SHOT_DELTA].`
            : selfIsSeated
              ? `\n- SEATED ARM & HAND GRAVITY GROUNDING LOCK: ${resolvedId} is NOT holding any handheld props or loose objects in this beat. Because ${resolvedId} is seated with empty hands, lower and rest ${resolvedId}'s forearms, wrists, and hands naturally with gravity onto a physical support surface — resting comfortably on the chair armrests, in ${resolvedId}'s lap/thighs, or flat on the desk/table surface. NEVER render ${resolvedId}'s arms, forearms, or hands floating, hovering, or held suspended horizontally in mid-air above the desk/table! If the ${color.toUpperCase()} placeholder figure in image_1 has stiff arms extended horizontally in mid-air above the desk, DO NOT copy that floating mid-air arm pose — replace the floating ${color.toUpperCase()} arm region with the clean background behind it and rest ${resolvedId}'s arms naturally down on the chair armrests, lap/thighs, or desk surface.`
              : `\n- HELD PROP & ARM POSE CONTINUITY LOCK: ${resolvedId} is NOT holding any handheld props or loose objects in this beat unless visibly gripped in image_1. Keep ${resolvedId}'s arms and hands in the exact pose of the ${color.toUpperCase()} figure in image_1 — do NOT bend or raise ${resolvedId}'s elbows/forearms or place any extra props or objects into ${resolvedId}'s hands, even if mentioned in [SHOT_DELTA].`;

      const isLimbInsert = isPropInsertShot && hasActorInteraction;

      const hasHeadphonesOnHead =
        /\b(?:headphones?|headset)\b/i.test(wardrobeForPrompt) &&
        (!/\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck\b/i.test(wardrobeForPrompt) ||
          /\b(?:over\s+(?:one\s+|both\s+|her\s+|his\s+|their\s+|the\s+)?ears?|on\s+(?:her\s+|his\s+|their\s+|the\s+)?head)\b/i.test(
            wardrobeForPrompt
          ));
      const headgearLockText = hasHeadphonesOnHead
        ? `\n- HEADPHONE / HEADGEAR PLACEMENT LOCK: ${resolvedId} wears the headphones/headset ON THEIR HEAD WITH EARCUPS COVERING BOTH EARS in every frame of this shot (whether viewed from the left side, right side, front, or back). Even if any panel of Reference Image 2 (image_2) omits the headset or depicts it around the neck, ALWAYS place the headphones/headset ON ${resolvedId}'s HEAD covering BOTH ears — NEVER omit the headset and NEVER place it around ${resolvedId}'s neck or collar!`
        : '';

      let finalEditPrompt = '';
      if (!this.isQwenImage()) {
        let editPrompt = '';
        if (isLimbInsert) {
        const propSubject = shot.subject || 'featured prop';
        const verifiedSubjectProp = verifiedShotProps.find(
          p => p.id.toUpperCase() === String(propSubject).toUpperCase()
        );
        const propBuffer = verifiedSubjectProp?.isExisting3DSetProp
          ? null
          : (options as any)?.propReferences?.get(propSubject);
        editPrompt = `[INSTRUCTIONS]
Edit image_1 for an INSERT SHOT featuring prop "${propSubject}" and interacting limbs of character ${resolvedId}.

TARGET: Resurface the ${color.toUpperCase()} placeholder limb/hand interacting with the prop using the character reference sheet (${propBuffer ? 'image_3' : 'image_2'}):
- Resurface ONLY the visible hand, arm, and sleeve of ${resolvedId} (wardrobe: ${wardrobe}, skin tone from reference sheet).
- DO NOT paint a head, facial features, or full body figure.
- Match the exact contact point, hand pose, grip, and position from image_1.
${propBuffer ? `- Resurface the prop "${propSubject}" to match the authentic materials, textures, and finishes from the prop reference sheet (image_2).` : `- Preserve the exact 3D model geometry, silhouette, and surface placement of "${propSubject}" in image_1 and upgrade only its surface materials in-place.`}

OCCLUSION HANDLING: Maintain the exact depth layering between the hand, the prop, and surrounding furniture.
`;
      } else {
        editPrompt = `[INSTRUCTIONS]
Edit the first input image (image_1) by replacing exactly ONE colored placeholder figure with a photorealistic human matching the reference sheet — leave everything else untouched.

TARGET: Replace ONLY the ${color.toUpperCase()} colored human figure with a photorealistic version of the character ${resolvedId} matching the character reference sheet in the second input image (image_2):
- Match the ${color.toUpperCase()} human figure's exact position, scale, height, pose, posture, and body orientation on the ${entry.screen_side || 'frame'}${charBoxDesc}.
- Known pose: ${poseMeta ? `${posture} — ${poseMeta.label}${poseMeta.description ? ` (${poseMeta.description})` : ''} [pose_id: ${poseMeta.poseId}]. Preserve the exact posed arm, hand, finger, torso, and leg arrangement of the ${color.toUpperCase()} placeholder figure.` : posture}
- Facing direction & orientation: ${facingDesc}. The character's ${isBackTurned ? 'back, rear shoulders, head, and eyeline' : 'torso, chest, shoulders, head, and eyeline'} must strictly match this facing angle and orientation from image_1.
- Wardrobe: ${wardrobeForPrompt}${isBackTurned ? ' (viewed from behind / rear-profile matching the "Full Body Back" center panel of image_2 — front chest, shirt front, and necktie are hidden on the far side away from camera)' : ''}.${heldPropLockText}${headgearLockText}${conditionLockText}${anatomicalSideLockText}

CRITICAL PRESERVATION:
- Lock ${resolvedId} strictly inside the ${color.toUpperCase()} placeholder's 2D footprint${charBoxDesc}. DO NOT enlarge ${resolvedId}, pull them forward into the midground/foreground, stretch their head up to fill any doorway/archway frame above them, or shift them horizontally outside the ${color.toUpperCase()} silhouette.
- Do NOT touch, alter, redraw, or recolor any already-photorealistic humans in image_1. Maintain their exact facial likenesses, hair, wardrobe, and positions.
- Do NOT re-render, move, or alter any furniture, room architecture, walls, lighting, or existing tabletop/surface props from image_1. NEVER multiply or hallucinate extra props or objects onto empty surfaces in the background or on tables.
- Keep all other colored placeholder figures untouched.

OCCLUSION HANDLING: If the ${color.toUpperCase()} human figure is partially obscured behind other humans, furniture, or props, infer the occluded geometry, scale, and pose from the visible parts of the ${color.toUpperCase()} human figure in image_1, maintaining the exact depth layering so the replacement human remains correctly obscured behind foreground elements.
`;
      }

      if (isMidpointWalkingChar) {
        // Strip [SHOT_DELTA] destination spoilers on midpoint walking frames so the image model
        // does not prematurely turn the character around as if they already arrived at the destination zone.
        editPrompt += contextBlock.replace(/\n\n\[SHOT_DELTA\][\s\S]*$/, '');
      } else {
        editPrompt += contextBlock;
      }

      if (isLimbInsert) {
        editPrompt += `\n\n[STRICT REQUIREMENTS]
1. Resurface ONLY the ${color.toUpperCase()} hand/arm/sleeve in contact with the prop.
2. DO NOT render a head, face, or full body figure.
3. Maintain all prop positions, room layout, and camera framing strictly locked to image_1.
4. Wardrobe sleeve fabric and skin tone must match the reference sheet precisely.`;
      } else {
        editPrompt += `\n\n[STRICT REQUIREMENTS]
1. Replace ONLY the ${color.toUpperCase()} figure in image_1${charBoxDesc}. Every other colored placeholder figure stays exactly as-is — do not alter, recolor, move, or remove them.
2. Do not alter any already-photorealistic humans in image_1.
3. Do not add, remove, or hallucinate any characters, furniture, or props from screenplay descriptions that are not physically present in image_1.
4. For any character interactions with or gazing at props, use the existing props in image_1 at their exact coordinates without shifting them horizontally or vertically.
5. Do not add or remove any mannequins, humans, furniture, or props. No duplicates — ${resolvedId} appears exactly once.
6. Exactly preserve environment, background, camera perspective/angle, framing, and crop.
7. Preserve staging, eyelines, blocking, and exact screen position${charBoxDesc} of the replaced figure. Do NOT pull ${resolvedId} into the foreground or cover adjacent sideboard/tabletop props.
8. The replacement must inherit the ${color.toUpperCase()} figure's exact posture, ${selfIsSeated && heldPropSpecs.length === 0 && !hasActivePose ? 'torso/head orientation, head direction, and eyeline, while resting their forearms and hands naturally with gravity on the chair armrests, in their lap/thighs, or flat on the desk/table surface (NEVER floating or held suspended horizontally in mid-air above the desk)' : 'arm position, hand placement, body orientation, head direction, and eyeline'}. Do NOT invent new gestures (e.g., scratching head/eyebrow, touching face, pointing, waving) that are not present on the placeholder figure.
9. Hard priority order if conflicts arise: (a) image_1 geometry/position > (b) reference-sheet identity > (c) wardrobe description. Never let wardrobe or identity override the placeholder's actual screen pose.
10. Facial identity and wardrobe must match the reference sheet precisely.
11. Avoid adding nametags, labels, banners, or any text to the output image.
12. Maintain the camera depth of field from image_1 (determine which characters are blurred and maintain that in the generated image).`;
      }

      const isMovingFrameRoleLocal =
        (options as any)?.frameRole === 'mid' ||
        (options as any)?.frameRole === 'end' ||
        Boolean((options as any)?.isEndFrame);

      finalEditPrompt = editPrompt;
      if (this.promptOptimizer) {
        finalEditPrompt = await this.promptOptimizer.optimizeImagePrompt(editPrompt, this.imageModel, {
          aspectRatio: options?.aspectRatio,
          resolution: options?.imageSize,
          cameraBackdrop: blenderMeta?.camera_backdrop,
          ...(sceneLightingInfo.summary ? { lighting: sceneLightingInfo.summary } : {}),
          extraContext: isLimbInsert
            ? `Insert shot with character interaction. Feature prop: ${shot.subject || 'prop'}. Only stylize the interacting hand/arm of ${resolvedId} and the prop.`
            : `Replacing ONLY the ${color.toUpperCase()} mannequin on the ${entry.screen_side || 'frame'}${charBoxDesc} with character ${resolvedId} (${wardrobeForPrompt}). LOCKED CAMERA FRAMING & 2D FOOTPRINT: ${entry.role_in_shot || 'shot'}${charBoxDesc}. Maintain exact ${posture} pose, orientation (${facingDesc}), and screen position of the ${color.toUpperCase()} figure without pulling ${resolvedId} forward or shifting tabletop/room props.${hasHeadphonesOnHead ? ` HEADPHONE PLACEMENT LOCK: ${resolvedId} wears their headphones/headset ON THEIR HEAD WITH EARCUPS COVERING BOTH EARS in every camera angle (left side, right side, front, or back — NEVER omitted and NEVER resting around the neck, even if image_2 omits them on one panel).` : ''}${Array.isArray(entry.box_2d) && entry.box_2d.length === 4 && entry.box_2d[1] >= 0.18 ? ` STRICT 1:1 VERTICAL SCALE & HEADROOM CEILING: ${resolvedId} spans ONLY vertical ${Math.round(entry.box_2d[1] * 100)}% to ${Math.round(entry.box_2d[3] * 100)}% (${Math.max(1, Math.round(boxHeight * 100))}% of frame height) and horizontal ${Math.round(entry.box_2d[0] * 100)}% to ${Math.round(entry.box_2d[2] * 100)}% (${Math.max(1, Math.round(boxWidth * 100))}% of frame width); ${resolvedId}'s head crown MUST stay at vertical ${Math.round(entry.box_2d[1] * 100)}% from the top edge, leaving all wall/doorway space above vertical ${Math.max(0, Math.round(entry.box_2d[1] * 100) - 2)}% completely open — NEVER draw ${resolvedId} taller or wider than the ${color.toUpperCase()} mannequin.` : ''}${isDistantBackground ? ` DISTANT BACKGROUND SCALE LOCK: ${resolvedId} is in the distant background (${depthMeters ? `${depthMeters.toFixed(1)}m from camera, ` : ''}width ${Math.max(1, Math.round(boxWidth * 100))}% of frame) — NEVER describe ${resolvedId} as "midground", NEVER invent a 47° lens when camera focal length is ${focalLengthMm || 18}mm, and NEVER stretch ${resolvedId}'s head upward to fill a doorway frame above vertical ${Array.isArray(entry.box_2d) ? Math.round(entry.box_2d[1] * 100) : 42}%.` : ''}${isLowerBodyOccluded ? ` LOWER-BODY OCCLUSION LOCK: ${resolvedId}'s lower legs/feet below vertical ${Array.isArray(entry.box_2d) ? Math.round(entry.box_2d[3] * 100) : 69}% are occluded behind foreground furniture (chair/table); do NOT mention shoes/footwear or place feet on top of furniture.` : ''}${isBackTurned ? ` REAR-PROFILE ORIENTATION LOCK: The ${color.toUpperCase()} mannequin has its back turned to the camera; match the "Full Body Back" center panel of image_2 for the rear view of ${resolvedId}'s outer garment (${wardrobeForPrompt}) and DO NOT mention or show ${resolvedId}'s front chest, open front lapels, or shirt front.` : ''}${heldPropSpecs.length > 0 ? ` Held prop lock: ${heldPropSpecs.join('; ')}.` : poseMeta ? ` ACTIVE POSE LOCK (${poseMeta.poseId} — ${poseMeta.label}): ${resolvedId} holds ZERO props in image_1 — strictly preserve ${resolvedId}'s exact posed arm, hand, finger, and torso pose (${poseMeta.label}) from the ${color.toUpperCase()} figure with empty hands; do NOT drop their arms down to their lap/sides and do NOT include any held props or loose objects from [SHOT_DELTA].` : selfIsSeated ? ` SEATED ARM & HAND GRAVITY GROUNDING LOCK: ${resolvedId} holds ZERO props in image_1 and is seated — lower and rest ${resolvedId}'s forearms and hands naturally with gravity on the chair armrests, in their lap/thighs, or flat on the desk/table surface (NEVER leave ${resolvedId}'s arms or hands floating or hovering horizontally in mid-air above the desk, even if the ${color.toUpperCase()} mannequin's stiff arms hover in image_1), and DO NOT include any held props or loose objects from [SHOT_DELTA].` : ` EMPTY-HANDS & ARM-POSE LOCK: ${resolvedId} holds ZERO props in image_1 — keep ${resolvedId}'s arms and hands in the exact pose of the ${color.toUpperCase()} figure with empty hands and DO NOT include any held props or loose objects from [SHOT_DELTA].`}${conditionLockText}${anatomicalSideLockText} CRITICAL: Do NOT alter or redraw any other already-rendered characters or room furniture in image_1.`,
        });
      }
      if (!isLimbInsert && backdropLockBlock && !finalEditPrompt.includes('[BACKGROUND_ARCHITECTURE_LOCK]')) {
        finalEditPrompt += backdropLockBlock;
      }
      if (!isLimbInsert && sceneLightingInfo.lockBlock && !finalEditPrompt.includes('[SCENE_LIGHTING_LOCK]')) {
        finalEditPrompt += `\n\n${sceneLightingInfo.lockBlock}`;
      }
      if (!isLimbInsert && heldPropSpecs.length === 0) {
        if (poseMeta) {
          finalEditPrompt += `\n\n[LOCKED ACTIVE POSE & EMPTY-HANDS CONTINUITY — ${resolvedId}]
- ${resolvedId} has EMPTY HANDS in image_1 and is NOT holding any handheld props or loose objects.
- ${resolvedId} is intentionally posed in "${poseMeta.label}" (${poseMeta.poseId})${poseMeta.description ? ` — ${poseMeta.description}` : ''}. Strictly preserve the exact arm, hand, finger, and body silhouette of the ${color.toUpperCase()} placeholder figure in image_1; do NOT flatten or drop their arms to their lap, armrests, or sides, and NEVER conjure props described in [SHOT_DELTA]!`;
        } else if (selfIsSeated) {
          finalEditPrompt += `\n\n[SEATED ARM & HAND GRAVITY GROUNDING — ${resolvedId}]
- ${resolvedId} has EMPTY HANDS in image_1 and is NOT holding any handheld props or loose objects.
- Because ${resolvedId} is seated, lower and rest ${resolvedId}'s forearms, wrists, and hands naturally with gravity onto a physical support surface — resting comfortably on the chair armrests, in ${resolvedId}'s lap/on their thighs, or flat on the desk/table surface.
- NEVER render ${resolvedId} holding their arms, forearms, or hands floating or hovering suspended horizontally in mid-air above the desk/table! If the ${color.toUpperCase()} placeholder figure in image_1 has stiff arms extended in mid-air above the desk, replace that floating ${color.toUpperCase()} arm area with the clean background behind it and rest ${resolvedId}'s arms naturally down on the chair armrests, lap/thighs, or desk surface.`;
        } else {
          finalEditPrompt += `\n\n[LOCKED ARM POSE & EMPTY-HANDS CONTINUITY — ${resolvedId}]
- ${resolvedId} has EMPTY HANDS in image_1 and is NOT holding any handheld props or loose objects.
- Preserve the exact arm and hand silhouette of the ${color.toUpperCase()} placeholder figure in image_1 (keep arms hanging naturally at ${resolvedId}'s sides if the placeholder's arms are down). NEVER raise or bend ${resolvedId}'s arms/hands to hold a prop or object described in [SHOT_DELTA]!`;
        }
      }
      if (!isLimbInsert && wardrobe && wardrobe !== 'standard attire') {
        if (isBackTurned) {
          finalEditPrompt += `\n\n[LOCKED CHARACTER WARDROBE & REAR-VIEW REFERENCE SHEET LIKENESS — ${resolvedId}]
- Because the ${color.toUpperCase()} figure in image_1 has its BACK turned toward the camera (${facingDesc}), ${resolvedId} MUST be rendered from behind / rear-profile matching the "Full Body Back" (center panel) of Reference Image 2 (image_2): ${wardrobeForPrompt}.
- ${resolvedId}'s front chest, open front coat lapels, and shirt front are on the far side facing away from the camera and MUST NOT be visible. NEVER rotate ${resolvedId}'s torso toward the camera or left just to show their front chest or shirt!${headgearLockText}`;
        } else {
          finalEditPrompt += `\n\n[LOCKED CHARACTER WARDROBE & REFERENCE SHEET LIKENESS — ${resolvedId}]
- ${resolvedId} MUST wear the exact garments, colors, fabric weave, and collar style shown in Reference Image 2 (image_2): ${wardrobeForPrompt}.
- Do NOT change garment colors, fabric texture, or neckline (never substitute unrelated garments when Reference Image 2 shows ${wardrobeForPrompt}).${headgearLockText}`;
        }
      }
      if (!isLimbInsert && charCondition && !finalEditPrompt.includes(`[BEAT BODY DRESSING & CONDITION LOCK — ${resolvedId}]`)) {
        finalEditPrompt += conditionOccludedByAngle
          ? `\n\n[BEAT BODY DRESSING & CONDITION LOCK — ${resolvedId}]\n- ${charCondition}.`
          : `\n\n[BEAT BODY DRESSING & CONDITION LOCK — ${resolvedId}]
- Authoritative beat dressing/condition (authoritative over image_2's default torso/dressing state): ${charCondition}.
- If image_2 already depicts this active dressing, replicate its exact strip count, placement, color, texture, and anatomical side consistently; if a dressing shown on image_2 is marked GONE/removed for this beat, OMIT it completely to show bare skin/bruising only; if a different active dressing is specified, render the specified active dressing instead.`;
      }
      if (!isLimbInsert && anatomicalSideLockText && !finalEditPrompt.includes(`[ANATOMICAL LEFT/RIGHT CAMERA-RELATIVE LOCK — ${resolvedId}]`)) {
        finalEditPrompt += `\n\n[ANATOMICAL LEFT/RIGHT CAMERA-RELATIVE LOCK — ${resolvedId}]${anatomicalSideLockText}`;
      }
      if (!isLimbInsert && Array.isArray(entry.box_2d) && entry.box_2d.length === 4) {
        const leftPct = Math.round(entry.box_2d[0] * 100);
        const skullTopPct = Math.round(entry.box_2d[1] * 100);
        const rightPct = Math.round(entry.box_2d[2] * 100);
        const hairTopMinPct = Math.max(0, skullTopPct - 2);
        const footBottomPct = Math.round(entry.box_2d[3] * 100);
        const widthPct = Math.max(1, Math.round((entry.box_2d[2] - entry.box_2d[0]) * 100));
        const heightPct = Math.max(1, Math.round((entry.box_2d[3] - entry.box_2d[1]) * 100));
        const sameHorizonPeer = charactersInFrame.find(
          (other: any) =>
            other !== entry &&
            Array.isArray(other?.box_2d) &&
            other.box_2d.length === 4 &&
            Math.abs(other.box_2d[1] - entry.box_2d[1]) <= 0.06
        );
        const horizonLock =
          skullTopPct >= 22
            ? `\n- EYE-LEVEL HORIZON HEAD LOCK: Because the camera is at standing eye level, ${resolvedId}'s head crown (${skullTopPct}% from top) sits on the same horizontal eye-level horizon as the ${color.toUpperCase()} skull in image_1${sameHorizonPeer ? ` (level with ${sameHorizonPeer.character_id}'s head at ~${Math.round(sameHorizonPeer.box_2d[1] * 100)}% from top)` : ''}. Closer camera depth extends ${resolvedId}'s legs/body DOWNWARD toward ${footBottomPct}%, NEVER upward toward the ceiling — ${resolvedId}'s head/hair MUST NOT rise above vertical ${hairTopMinPct}%!`
            : '';
        const headroomLock =
          skullTopPct >= 22
            ? `\n- HEADROOM & DOORWAY CLEARANCE LOCK: All space ABOVE vertical ${hairTopMinPct}% (from vertical 0% down to ${hairTopMinPct}%, including any open doorway/archway header, staircase, or wall space above the ${color.toUpperCase()} skull top at ${skullTopPct}%) MUST remain 100% open background architecture. NEVER stretch ${resolvedId}'s head or hair upward into vertical ${Math.max(0, skullTopPct - 12)}%–${hairTopMinPct}% to fill a doorway frame, and NEVER widen ${resolvedId} outside horizontal ${leftPct}%–${rightPct}% (${widthPct}% frame width)!`
            : '';
        const bottomLock = isBottomCropped
          ? `\n- BOTTOM FRAME CROP LOCK: The ${color.toUpperCase()} figure in image_1 extends all the way down to the bottom edge of the frame (vertical 100%, cropped at the thighs/legs at the exact anatomical level of the ${color.toUpperCase()} mannequin). ${resolvedId}'s body/coat/trousers MUST also extend all the way down to the bottom edge of the frame (vertical 100%) at the exact 1:1 anatomical scale of the ${color.toUpperCase()} figure — NEVER zoom in or crop higher up on ${resolvedId}'s thighs/waist (which would enlarge ${resolvedId} and push their head crown above ${hairTopMinPct}%), and NEVER shrink ${resolvedId}, raise their head crown above ${hairTopMinPct}%, or pull their feet/shoes up into the frame!`
          : isLowerBodyOccluded
            ? `\n- LOWER-BODY OCCLUSION & DISTANT SCALE LOCK: The visible portion of ${resolvedId} spans ONLY vertical ${skullTopPct}% to ${footBottomPct}% (${heightPct}% of frame height) and horizontal ${leftPct}% to ${rightPct}% (${widthPct}% of frame width)${depthMeters ? ` at ${depthMeters.toFixed(1)}m background depth` : ''}. Below vertical ${footBottomPct}% (and behind any foreground chair slats or table surfaces overlapping the lower legs), ${resolvedId}'s lower legs and feet are OCCLUDED behind foreground furniture — do NOT draw shoes/feet resting on top of the table/chair at ${footBottomPct}%, and NEVER enlarge ${resolvedId} or pull them forward into the midground in front of the furniture!`
            : `\n- FOOT GROUNDING & 2D BOUNDING BOX LOCK: The bottom of ${resolvedId}'s shoes/feet MUST rest on the floor at ${footBottomPct}% from the top edge of the frame (within locked 2D box: vertical ${skullTopPct}% to ${footBottomPct}%, horizontal ${leftPct}% to ${rightPct}%). NEVER stretch ${resolvedId}'s legs downward below ${footBottomPct}%, pull ${resolvedId} into the foreground, or widen ${resolvedId} outside horizontal ${leftPct}%–${rightPct}%!`;
        const intraShotScaleLock = isMovingFrameRoleLocal
          ? `\n- INTRA-SHOT PERSPECTIVE & DEPTH SCALE LOCK: Because the camera or ${resolvedId} moves in depth during this shot, ${resolvedId}'s 2D screen size in image_1 (vertical ${skullTopPct}% to ${footBottomPct}%, horizontal ${leftPct}% to ${rightPct}%) intentionally differs from earlier keyframes. Lock ${resolvedId}'s height, head crown (${skullTopPct}%), foot level (${footBottomPct}%), and width (${leftPct}%–${rightPct}%) 100% to the ${color.toUpperCase()} figure in image_1 — NEVER copy ${resolvedId}'s larger foreground scale or screen position from the start keyframe!`
          : options?.intraShotStyleReference && !isBottomCropped
            ? `\n- INTRA-SHOT HEIGHT CONTINUITY: Maintain the exact same head-crown height, shoulder level, and coat/garment hem length for ${resolvedId} as established in the start-of-shot keyframe.`
            : '';
        finalEditPrompt += `\n\n[VERTICAL HEIGHT & HEAD-CROWN LOCK — ${resolvedId}]
- The top of the ${color.toUpperCase()} placeholder skull in image_1 is at ${skullTopPct}% from the top edge of the frame (vertical span: ${skullTopPct}% to ${footBottomPct}%, horizontal span: ${leftPct}% to ${rightPct}%).
- ${resolvedId}'s head crown (including hair) MUST align with the ${color.toUpperCase()} skull top at ${hairTopMinPct}%–${skullTopPct}% from the top edge.
- NEVER stretch ${resolvedId} taller, raise their head crown above ${hairTopMinPct}%, elevate their shoulders, or lengthen their coat/garment hem relative to the ${color.toUpperCase()} figure in image_1, even if other characters are standing in the midground.${horizonLock}${headroomLock}${bottomLock}${intraShotScaleLock}`;
      }
      if (
        !isLimbInsert &&
        (isMidpointWalkingChar ||
          isBackTurned ||
          isFacingRight ||
          isFacingLeft ||
          (!hasOnScreenPartner && selfIsSeated && verticalPitch === 'downward'))
      ) {
        const horizDirLabel = isFacingRight
          ? isPartnerInFrameTarget
            ? `STRICTLY TO THE RIGHT (-> toward ${partnerId} in-frame on screen-right${partnerHeadCoords}, i.e. to ${resolvedId}'s own anatomical left)`
            : `STRICTLY TO THE RIGHT (~20°–30° past the right side of the camera lens ->, i.e. to ${resolvedId}'s own anatomical left)`
          : isFacingLeft
            ? isPartnerInFrameTarget
              ? `STRICTLY TO THE LEFT (<- toward ${partnerId} in-frame on screen-left${partnerHeadCoords}, i.e. to ${resolvedId}'s own anatomical right)`
              : `STRICTLY TO THE LEFT (~20°–30° past the left side of the camera lens <-, i.e. to ${resolvedId}'s own anatomical right)`
            : `in the ${facingDesc} direction`;
        const isOutwardFacing =
          isRawOutwardExit &&
          ((isFacingRight && entry.screen_side === 'right') ||
            (isFacingLeft && entry.screen_side === 'left'));
        const verticalPitchRule =
          verticalPitch === 'upward'
            ? `\n- VERTICAL EYELINE PITCH (SEATED LOOKING UP AT STANDING PARTNER): Because ${resolvedId} is seated and ${partnerId} is standing at a higher eye level, ${resolvedId}'s chin and eye gaze MUST angle slightly UPWARD (~10° elevation) toward ${partnerId}'s standing head height — do NOT paint ${resolvedId} staring flatly horizontally at ${partnerId}'s waist/chest or downward at the table!`
            : verticalPitch === 'downward'
              ? selfIsSeated && !hasOnScreenPartner
                ? `\n- VERTICAL EYELINE PITCH (SEATED LOOKING DOWN AT DESK / EQUIPMENT): Because ${resolvedId} is seated at the console desk with no standing conversation partner in the room, ${resolvedId}'s chin, head, and eye gaze MUST angle slightly DOWNWARD (~10°–15° depression) toward the desk surface and speakerphone/equipment in front of them — NEVER tilt ${resolvedId}'s chin or eyes upward toward the ceiling or upper wall!`
                : `\n- VERTICAL EYELINE PITCH (STANDING LOOKING DOWN AT SEATED PARTNER): Because ${resolvedId} is standing and ${partnerId} is seated at a lower eye level, ${resolvedId}'s head and eye gaze MUST angle slightly DOWNWARD (~10° depression) toward ${partnerId}'s seated face height — do NOT paint ${resolvedId} staring horizontally straight ahead over ${partnerId}'s head!`
              : `\n- VERTICAL EYELINE PITCH (LEVEL EYE-LINE): Maintain a direct level horizontal eye-line matching ${partnerId}'s eye height.`;
        finalEditPrompt += `\n\n[LOCKED 3/4 EYELINE & DIRECTION — ${resolvedId}]
- ${resolvedId} is oriented ${horizDirLabel} (${facingDesc}).
- ${isBackTurned ? `The BACK of ${resolvedId}'s coat and shoulders MUST face the camera (matching the "Full Body Back" center panel of image_2) while ${resolvedId}'s head, nose, and gaze point ${horizDirLabel} ${verticalPitchClause} matching the ${color.toUpperCase()} mannequin in image_1. Do NOT show ${resolvedId}'s front chest, shirt front, or necktie.` : isPartnerInFrameTarget ? `${resolvedId}'s head, nose, face, and eye gaze MUST point ${horizDirLabel} ${verticalPitchClause}, locking eye contact directly onto ${partnerId}'s face in the frame — NEVER looking into the camera lens.` : `${resolvedId}'s head, nose, face, and eye gaze MUST point ${horizDirLabel} ${verticalPitchClause}${hasOnScreenPartner ? ` looking off-camera at ${partnerId}` : ''} — NEVER looking directly into the camera lens (NO FOURTH-WALL BREAK, even though the portrait on image_2 looks toward the viewer).`}${verticalPitchRule}${isOutwardFacing ? `\n- CRITICAL OUTWARD EXIT ORIENTATION: ${resolvedId} is on the ${entry.screen_side} side of the frame and is facing/walking OUTWARD toward the ${entry.screen_side} edge of the frame (with their back turned to the rest of the room and away from any other character in the room). ${resolvedId} MUST NOT face inward toward the center of the room or look back at the other character!` : ''}
- NEVER flip, mirror, or turn ${resolvedId} to face the opposite horizontal direction or stare into the camera lens!`;
      }
      }

      const isMovingFrameRole =
        (options as any)?.frameRole === 'mid' ||
        (options as any)?.frameRole === 'end' ||
        Boolean((options as any)?.isEndFrame);

      const rawStylePasses = (options as any)?.stylePasses;
      const isSingleCharCoverage =
        sortedCharacters.length === 1 && (blenderMeta?.white_mannequins_in_frame || 0) === 0;
      const isSameCameraStaticCutbackPass1 =
        !isMovingFrameRole && Buffer.isBuffer((options as any)?.intraShotStyleReference);
      const effectiveStylePasses: 1 | 2 | 3 =
        rawStylePasses === 1
          ? 1
          : rawStylePasses === 2
            ? 2
            : rawStylePasses === 3
              ? 3
              : rawStylePasses === 'auto' && isSingleCharCoverage
                ? (isSameCameraStaticCutbackPass1 ? 1 : 2)
                : 3;

      const cutbackPlateBuf =
        !isMovingFrameRole && Buffer.isBuffer((options as any)?.intraShotStyleReference)
          ? ((options as any).intraShotStyleReference as Buffer)
          : undefined;
      const anchorsByChar = (options as any)?.characterLightingAnchorsByChar as Record<string, LightingAnchor> | undefined;
      const stepCharLightingAnchor: LightingAnchor | undefined = anchorsByChar
        ? (anchorsByChar[resolvedId] ??
          anchorsByChar[resolvedId.toUpperCase()] ??
          Object.entries(anchorsByChar).find(([k]) => k.toUpperCase() === resolvedId.toUpperCase())?.[1])
        : ((options as any)?.characterLightingAnchor as LightingAnchor | undefined);
      const isOppositeYawStepAnchor = this.areYawsHorizontallyOpposed(
        stepCharLightingAnchor?.yawDeg,
        yawDeg
      );
      const charLightingRefBuf =
        !isMovingFrameRole && !cutbackPlateBuf && !isOppositeYawStepAnchor
          ? anchorsByChar
            ? (Buffer.isBuffer(stepCharLightingAnchor?.styledBuffer) ? stepCharLightingAnchor!.styledBuffer : undefined)
            : (Buffer.isBuffer((options as any)?.characterLightingReference)
                ? ((options as any).characterLightingReference as Buffer)
                : undefined)
          : undefined;
      const hasIntraShotMovingStyleRef =
        isMovingFrameRole && Buffer.isBuffer((options as any)?.intraShotStyleReference);
      const sequentialPriorStyledBuf = Buffer.isBuffer((options as any)?.intraShotStyleReference)
        ? ((options as any).intraShotStyleReference as Buffer)
        : Buffer.isBuffer((options as any)?.priorStyledShotReference)
          ? ((options as any).priorStyledShotReference as Buffer)
          : undefined;
      const singlePassEnvBuf =
        effectiveStylePasses === 1 && !cutbackPlateBuf && !charLightingRefBuf && Buffer.isBuffer((options as any)?.continuityReference)
          ? ((options as any).continuityReference as Buffer)
          : undefined;

      if (!this.isQwenImage() && cutbackPlateBuf) {
        finalEditPrompt += `\n\n[CAMERA CUTBACK & PLATE CONTINUITY LOCK]
- An already-styled reference frame from this exact camera setup is attached as the final reference image.
- Match the exact background room architecture, wall/wood textures, lighting color temperature, shadows, and garment/collar fabric details from that same-camera reference plate while keeping ${resolvedId}'s head pose and expression locked to image_1.`;
      } else if (!this.isQwenImage() && charLightingRefBuf) {
        finalEditPrompt += `\n\n[SCENE CHARACTER LIGHTING CONTINUITY LOCK]
- A canonical already-styled shot of ${resolvedId} from this exact scene is attached as the final reference image (lighting, exposure, and skin-tone swatch ONLY).
- Match the exact key-light Kelvin color temperature, facial skin-tone warmth/coolness, shadow contrast ratio, and room ambient exposure from that canonical anchor image while keeping ${resolvedId}'s framing, scale, pose, head orientation, and background wall strictly locked to image_1.`;
      } else if (!this.isQwenImage() && hasIntraShotMovingStyleRef) {
        finalEditPrompt += `\n\n[INTRA-SHOT KEYFRAME APPEARANCE & ACCESSORY CONTINUITY LOCK]
- This frame is the ${(options as any)?.frameRole === 'mid' ? 'midpoint' : 'final'} keyframe of a continuous multi-keyframe shot.
- Lock 100% of ${resolvedId}'s headgear and accessory placement (specifically keeping any studio headphones/headset in the exact same position on ${resolvedId}'s head over their ears as established at the start of the shot — NEVER move headphones from the head to the neck or vice versa between keyframes of the same shot!), hairstyle, garment fabric weave, collar, and belt/badge details.
- Keep ${resolvedId}'s 3D body posture (${posture}), facing direction (${facingDesc}), screen coordinates, and 2D bounding box strictly locked to the ${color.toUpperCase()} placeholder figure in image_1.`;
      } else if (!this.isQwenImage() && singlePassEnvBuf) {
        finalEditPrompt += `\n\n[SINGLE-PASS PHOTOREALISM & LOCATION CONTINUITY]
- Upgrade both ${resolvedId} and the surrounding 3D room environment in image_1 to full live-action 35mm cinema photorealism in this single pass, matching the material palette and lighting of the attached location reference image.`;
      }
      if (!this.isQwenImage() && sequentialPriorStyledBuf && !hasIntraShotMovingStyleRef) {
        finalEditPrompt += `\n\n[SEQUENTIAL SHOT-TO-SHOT HEADGEAR & WARDROBE CONTINUITY LOCK — ${resolvedId}]
- Maintain strict sequential continuity with the preceding styled shot of ${resolvedId}: ${hasHeadphonesOnHead ? `${resolvedId}'s dual-ear headset/headphones MUST remain ON THEIR HEAD WITH EARCUPS COVERING BOTH EARS and boom mic in place (NEVER disappearing between consecutive shots and NEVER dropping to the neck)` : `preserve ${resolvedId}'s exact headgear and accessories`} along with their canonical ${wardrobeForPrompt}.`;
      }

      const entryBoxH =
        Array.isArray(entry.box_2d) && entry.box_2d.length === 4
          ? Math.max(0.01, entry.box_2d[3] - entry.box_2d[1])
          : 1;
      const adaptiveMinCropSpan = entryBoxH < 0.26 ? Math.min(0.3, Math.max(0.24, entryBoxH * 1.35)) : 0;
      const candidateSubframeCrop =
        !isLimbInsert && Array.isArray(entry.box_2d) && entry.box_2d.length === 4
          ? this.computeCharacterSubframeCrop(entry.box_2d, isBottomCropped, adaptiveMinCropSpan)
          : null;
      const charVisibility = !isLimbInsert ? analyzedVisibility : null;
      const otherCharBoxes = sortedCharacters
        .filter((c: any) => c !== entry && Array.isArray(c?.box_2d) && c.box_2d.length === 4)
        .map((c: any) => ({
          box2d: c.box_2d as [number, number, number, number],
          color: c.mannequin_color as string | undefined,
        }));

      let stepAccepted = false;

      while (!stepAccepted) {
        let success = false;
        let attempts = 0;
        let stepResult: Buffer | null = null;
        let promptWithRepair = finalEditPrompt;
        let qwenRepairNote = '';
        let forceSubframeOnRetry = false;

        while (attempts < 2 && !success) {
          attempts++;
          try {
            console.log(`[MannequinEditor] Replacing colored human figure step ${stepIndex} (${color.toUpperCase()} -> ${resolvedId}), attempt ${attempts}...`);
            const propSubject = shot.subject;
            const verifiedSubjectProp = propSubject
              ? verifiedShotProps.find(p => p.id.toUpperCase() === String(propSubject).toUpperCase())
              : undefined;
            const propBuffer =
              isLimbInsert && propSubject && !verifiedSubjectProp?.isExisting3DSetProp
                ? (options as any)?.propReferences?.get(propSubject)
                : null;

            let useSubframeCrop = false;
            if (candidateSubframeCrop && (options as any)?.enableSubframeCrop !== false) {
              if ((options as any)?.enableSubframeCrop === true || forceSubframeOnRetry) {
                useSubframeCrop = true;
              } else {
                try {
                  const probeImg = await loadImage(currentImage);
                  if (probeImg.width >= 512 && probeImg.height >= 288) {
                    useSubframeCrop = true;
                  }
                } catch {
                  useSubframeCrop = false;
                }
              }
            }

            const croppedInput =
              useSubframeCrop && candidateSubframeCrop
                ? await this.cropImageToSubframe(currentImage, candidateSubframeCrop)
                : null;

            const inputRefs: Buffer[] = propBuffer ? [propBuffer, charBuffer] : [charBuffer];
            const refLabels: string[] = propBuffer
              ? [
                  `prop reference sheet for ${propSubject}`,
                  `canonical character reference sheet for ${resolvedId} — 5600K studio grey cyclorama is for facial identity & wardrobe ONLY; DO NOT copy studio lighting`,
                ]
              : [
                  `canonical character reference sheet for ${resolvedId} — 5600K studio grey cyclorama is for facial identity & wardrobe ONLY; DO NOT copy studio lighting`,
                ];
            const profileMap = options?.characterProfileReferences;
            const profileBuf =
              !isLimbInsert &&
              !this.isQwenImage() &&
              profileMap &&
              this.isProfileOrOtsAngle(entry, shot)
                ? profileMap.get(resolvedId) ?? profileMap.get(resolvedId.toUpperCase())
                : undefined;
            if (profileBuf && Buffer.isBuffer(profileBuf) && profileBuf.length > 0 && inputRefs.length < 5) {
              inputRefs.push(profileBuf);
              const profileImgNum = 1 + inputRefs.length;
              refLabels.push(
                `90-degree side-profile reference sheet for ${resolvedId} — nose bridge, jawline, ear, and hairline contour ONLY`
              );
              if (!promptWithRepair.includes('side-profile nose bridge')) {
                promptWithRepair += `\n\n[SIDE-PROFILE CONTOUR LOCK (IMAGE ${profileImgNum})]: Match ${resolvedId}'s exact side-profile nose bridge, jawline, ear, and hairline contour from Image ${profileImgNum} (5600K grey backdrop is reference-only).`;
              }
            }
            if (cutbackPlateBuf) {
              const croppedCutback =
                croppedInput && candidateSubframeCrop
                  ? await this.cropImageToSubframe(cutbackPlateBuf, candidateSubframeCrop)
                  : null;
              inputRefs.push(croppedCutback || cutbackPlateBuf);
              refLabels.push(
                'same-camera styled reference plate — match background wall texture, room exposure, key-light Kelvin color temperature, and skin shading'
              );
            } else if (charLightingRefBuf) {
              const croppedLightingSwatch = stepCharLightingAnchor
                ? await this.cropLightingAnchorToSubjectSwatch(stepCharLightingAnchor)
                : null;
              inputRefs.push(croppedLightingSwatch || charLightingRefBuf);
              refLabels.push(
                `canonical scene lighting & skin-tone anchor for ${resolvedId} — match key-light Kelvin color temperature, facial exposure, and room shadow contrast ratio ONLY; DO NOT copy framing, pose, or background wall`
              );
            } else if (singlePassEnvBuf) {
              const croppedEnv =
                croppedInput && candidateSubframeCrop
                  ? await this.cropImageToSubframe(singlePassEnvBuf, candidateSubframeCrop)
                  : null;
              inputRefs.push(croppedEnv || singlePassEnvBuf);
              refLabels.push(
                'master room lighting & material reference — match wall finish, shadow contrast, and lighting Kelvin color temperature'
              );
            }

            let effectivePrompt = promptWithRepair;
            if (this.isQwenImage()) {
              const fullBoxCoords: [number, number, number, number] | null =
                Array.isArray(entry.box_2d) && entry.box_2d.length === 4
                  ? [entry.box_2d[0], entry.box_2d[1], entry.box_2d[2], entry.box_2d[3]]
                  : null;
              const remapToCrop = (b: [number, number, number, number] | null): [number, number, number, number] | null => {
                if (!b || !croppedInput || !candidateSubframeCrop) return b;
                const [cropX1, cropY1, cropX2, cropY2] = candidateSubframeCrop;
                const spanX = Math.max(0.01, cropX2 - cropX1);
                const spanY = Math.max(0.01, cropY2 - cropY1);
                return [
                  (b[0] - cropX1) / spanX,
                  (b[1] - cropY1) / spanY,
                  (b[2] - cropX1) / spanX,
                  (b[3] - cropY1) / spanY,
                ];
              };
              const boxCoords = remapToCrop(fullBoxCoords);
              const visibleBoxCoords = remapToCrop(charVisibility?.visibleBox ?? null);
              const extraRefKind = cutbackPlateBuf
                ? 'cutback'
                : charLightingRefBuf
                  ? 'char_lighting'
                  : singlePassEnvBuf
                    ? 'env'
                    : undefined;
              effectivePrompt = this.buildConciseQwenCharacterPrompt({
                isLimbInsert,
                color,
                resolvedId,
                posture,
                facingDesc,
                wardrobeForPrompt,
                isBackTurned,
                selfIsSeated,
                heldPropSpecs,
                charCondition,
                conditionOccludedByAngle,
                hasHeadphonesOnHead,
                isBottomCropped,
                isLowerBodyOccluded,
                shotType: (shot as any)?.shot_type || (shot as any)?.camera?.composition,
                propSubject: shot.subject,
                hasPropBuffer: Boolean(propBuffer),
                boxCoords,
                fullBoxCoords,
                visibleBoxCoords,
                visibleFraction: charVisibility?.visibleFraction,
                isHeadOccluded: charVisibility?.isHeadOccluded,
                isSubframeCropped: Boolean(croppedInput && candidateSubframeCrop),
                blenderMeta,
                lightingSummary: sceneLightingInfo.compactSummary,
                extraRefKind,
                extraRefIndex: extraRefKind ? 1 + inputRefs.length : undefined,
                repairNote: qwenRepairNote || undefined,
              });
            } else if (croppedInput && candidateSubframeCrop && Array.isArray(entry.box_2d)) {
              const [cropX1, cropY1, cropX2, cropY2] = candidateSubframeCrop;
              const cx1 = Math.round(((entry.box_2d[0] - cropX1) / Math.max(0.01, cropX2 - cropX1)) * 100);
              const cy1 = Math.round(((entry.box_2d[1] - cropY1) / Math.max(0.01, cropY2 - cropY1)) * 100);
              const cx2 = Math.round(((entry.box_2d[2] - cropX1) / Math.max(0.01, cropX2 - cropX1)) * 100);
              const cy2 = Math.round(((entry.box_2d[3] - cropY1) / Math.max(0.01, cropY2 - cropY1)) * 100);
              effectivePrompt += `\n\n[SUB-FRAME 1:1 IN-PLACE BOUNDING BOX LOCK]: image_1 is a tight 16:9 detail crop around the ${color.toUpperCase()} placeholder figure. Inside this cropped image_1, the ${color.toUpperCase()} figure spans [horizontal ${cx1}%–${cx2}%, vertical ${cy1}%–${cy2}%]. Replace the ${color.toUpperCase()} figure strictly 1:1 in-place so ${resolvedId}'s head crown aligns with vertical ${cy1}% from the top edge and ${isBottomCropped ? 'lower torso/legs extend to the bottom edge (100%)' : `feet/shoes align with vertical ${cy2}% from the top edge`} of image_1. Do NOT crop, zoom, or shift the surrounding background architecture inside image_1.`;
            }

            const hasExtraRefOrLabelOverride = Boolean(
              this.isQwenImage() ||
                propBuffer ||
                cutbackPlateBuf ||
                charLightingRefBuf ||
                singlePassEnvBuf ||
                options?.referenceLabels ||
                options?.editTaskMode ||
                options?.inputImageLabel
            );
            const defaultQwenInputLabel = croppedInput
              ? 'input cropped scene with colored human figure to replace'
              : 'input scene with colored human figure to replace';
            const stepOptions: ImageProviderOptions | undefined = hasExtraRefOrLabelOverride
              ? {
                  ...options,
                  editTaskMode: options?.editTaskMode || 'character_replace',
                  inputImageLabel:
                    options?.inputImageLabel ||
                    (this.isQwenImage()
                      ? defaultQwenInputLabel
                      : 'image_1 (input scene with colored human figure to replace)'),
                  referenceLabels: options?.referenceLabels || refLabels,
                }
              : options;

            const rawStepResult = await this.imageProvider.editMannequin(
              croppedInput || currentImage,
              inputRefs,
              effectivePrompt,
              stepOptions
            );

            stepResult =
              rawStepResult && croppedInput && candidateSubframeCrop && Array.isArray(entry.box_2d)
                ? await this.compositeSubframeCharacterEdit(
                    currentImage,
                    rawStepResult,
                    candidateSubframeCrop,
                    entry.box_2d,
                    idPassBuffer,
                    color,
                    otherCharBoxes,
                    { beautyImageBuffer: beautyImage, depthBuffer }
                  )
                : rawStepResult;

            if (stepResult) {
              const headOverflowed =
                !isLimbInsert && Array.isArray(entry.box_2d) && entry.box_2d.length === 4
                  ? await this.hasCharacterHeadOverflow(currentImage, stepResult, entry.box_2d)
                  : false;
              const scaleUnderflowed =
                !isLimbInsert && !headOverflowed && Array.isArray(entry.box_2d) && entry.box_2d.length === 4
                  ? await this.hasCharacterScaleUnderflow(currentImage, stepResult, entry.box_2d)
                  : false;
              if ((headOverflowed || scaleUnderflowed) && attempts < 2) {
                if (headOverflowed) {
                  forceSubframeOnRetry = true;
                }
                const leftPct = Math.round(entry.box_2d[0] * 100);
                const skullTopPct = Math.round(entry.box_2d[1] * 100);
                const rightPct = Math.round(entry.box_2d[2] * 100);
                const footBottomPct = Math.round(entry.box_2d[3] * 100);
                console.warn(
                  `[MannequinEditor] Step ${stepIndex} character ${resolvedId} ${headOverflowed ? `overflowed vertical headroom above ${skullTopPct}%` : `underflowed (shrunk below) vertical head-crown ${skullTopPct}%`} on attempt ${attempts}; retrying with strict height lock...`
                );
                promptWithRepair = `${finalEditPrompt}\n\n[CRITICAL HEAD-CROWN & 1:1 BOUNDING BOX SCALE CORRECTION]: In the previous attempt, ${resolvedId} was drawn ${headOverflowed ? `too large and stretched above vertical ${skullTopPct}% into the open doorway/wall headroom above their head` : `too small/shrunk below vertical ${skullTopPct}% inside their placeholder box`}. Keep ${resolvedId} strictly at their exact 1:1 placeholder scale inside [horizontal ${leftPct}%–${rightPct}%, vertical ${skullTopPct}%–${footBottomPct}%]. The top of ${resolvedId}'s head/hair MUST align with vertical ${skullTopPct}% from the top edge of the frame!`;
                qwenRepairNote = `[CORRECTION]: In the previous attempt, ${resolvedId} was drawn ${headOverflowed ? 'too large above the placeholder head crown' : 'too small inside the placeholder box'}. Match the exact head-top height and silhouette scale of the ${color.toUpperCase()} placeholder in image_1.`;
                continue;
              }

              if (!isLimbInsert && attempts < 2 && stepCharLightingAnchor && idPassBuffer) {
                const lightingDisc = await measureLightingDiscrepancy(stepResult, stepCharLightingAnchor, {
                  targetBeauty: beautyImage,
                  targetIdPass: idPassBuffer,
                  targetMannequinColor: color,
                });
                if (
                  lightingDisc.hasComparableFace &&
                  (Math.abs(lightingDisc.faceMeanDeltaL) > 13.0 ||
                    Math.abs(lightingDisc.faceP80DeltaL) > 15.0 ||
                    lightingDisc.faceChromaDelta > 9.5)
                ) {
                  const tooBright = lightingDisc.faceMeanDeltaL > 0 || lightingDisc.faceP80DeltaL > 15.0;
                  const lightingRepairDesc = tooBright
                    ? `${resolvedId}'s facial skin was rendered too bright/over-exposed compared to the canonical scene lighting anchor; lower facial highlight/midtone brightness and preserve deep low-key scene shadow contrast matching the canonical lighting reference image`
                    : `${resolvedId}'s facial skin was rendered too dark/under-exposed compared to the canonical scene lighting anchor; match the facial key-light exposure and skin warmth/coolness of the canonical lighting reference image`;
                  console.warn(
                    `[MannequinEditor] Step ${stepIndex} character ${resolvedId} facial lighting drifted (ΔmeanL=${lightingDisc.faceMeanDeltaL.toFixed(1)}, Δp80L=${lightingDisc.faceP80DeltaL.toFixed(1)}, Δchroma=${lightingDisc.faceChromaDelta.toFixed(1)}) on attempt ${attempts}; retrying with strict exposure lock...`
                  );
                  promptWithRepair = `${finalEditPrompt}\n\n[CRITICAL FACIAL EXPOSURE & LIGHTING LOCK CORRECTION]: ${lightingRepairDesc}.`;
                  qwenRepairNote = `[CORRECTION]: ${lightingRepairDesc}.`;
                  continue;
                }
              }

              if (activeQa && options?.qaEnabled !== false) {
                const qaReport = await activeQa.inspectCharacterReplacement(stepResult, {
                  stepIndex,
                  targetColor: color,
                  characterId: resolvedId,
                  wardrobe: wardrobeForPrompt,
                  condition: charCondition || undefined,
                  posture,
                  facingDirection: facingDesc,
                  screenSide: entry.screen_side,
                  isBottomCropped,
                  expectedTotalCharacters: sortedCharacters.length,
                  expectedProps: verifiedShotProps.map(p => ({
                    id: p.id,
                    screenSide: p.screenSide,
                    box2d: p.box2d,
                    referenceImage: p.isExisting3DSetProp || p.buffer.length === 0 ? undefined : p.buffer,
                    isExisting3DSetProp: p.isExisting3DSetProp,
                  })),
                  characterSheet: charBuffer,
                  inputImage: currentImage,
                  idPassImage: idPassBuffer || undefined,
                  priorStyledReference: cutbackPlateBuf ?? charLightingRefBuf ?? sequentialPriorStyledBuf,
                  box2d: Array.isArray(entry.box_2d) && entry.box_2d.length === 4 ? entry.box_2d : undefined,
                  zLocal: typeof entry.z_local === 'number' ? entry.z_local : undefined,
                  isLowerBodyOccluded,
                });

                if (!qaReport.passed && attempts < 2) {
                  console.warn(`[MannequinEditor] Step ${stepIndex} QA invariant check failed (attempt ${attempts}): ${qaReport.defects.join(', ')}`);
                  const sanitizedDefects = qaReport.defects.map((d: string) => sanitizeQaFeedbackForEditPrompt(d));
                  const sanitizedDelta = qaReport.repairPromptDelta
                    ? sanitizeQaFeedbackForEditPrompt(qaReport.repairPromptDelta)
                    : '';
                  promptWithRepair = `${finalEditPrompt}\n\n[CRITICAL CORRECTION FROM PREVIOUS ATTEMPT]: Previous attempt failed with defects:\n${sanitizedDefects.map((d: string) => `* ${d}`).join('\n')}\n${sanitizedDelta}\nStrictly correct these defects while replacing ${color.toUpperCase()} with ${resolvedId}.`;
                  qwenRepairNote = `[CORRECTION FROM PREVIOUS ATTEMPT]: Fix: ${sanitizedDefects.join('; ')}${sanitizedDelta ? ` ${sanitizedDelta}` : ''}`;
                  continue;
                }
              }
              success = true;
            } else {
              console.warn(`[MannequinEditor] Step ${stepIndex} returned empty result on attempt ${attempts}.`);
            }
          } catch (error) {
            console.error(`[MannequinEditor] Step ${stepIndex} failed on attempt ${attempts}:`, error);
          }
        }

        if (success && stepResult) {
          let filePath = '';
          if (options?.outputDir) {
            try {
              await fs.mkdir(options.outputDir, { recursive: true });
              const safeCharName = resolvedId.replace(/[^a-zA-Z0-9_-]/g, '_');
              const safeColor = color.replace(/[^a-zA-Z0-9_-]/g, '_').toUpperCase();
              const filename = `step_${stepIndex}_${safeColor}_${safeCharName}.png`;
              filePath = path.join(options.outputDir, filename);
              await fs.writeFile(filePath, stepResult);
              console.log(`[MannequinEditor] Saved intermediate step image to ${filePath}`);
            } catch (fsError) {
              console.error(`[MannequinEditor] Failed to save intermediate step image:`, fsError);
            }
          }

          const decision = await this.reviewStep(
            stepIndex,
            `Replace ${color.toUpperCase()} figure with ${resolvedId}`,
            filePath,
            stepResult,
            options
          );

          if (decision === 'retry') {
            console.log(`[MannequinEditor] Retrying Step ${stepIndex} (${color.toUpperCase()} -> ${resolvedId})...`);
            continue;
          }
          if (decision === 'abort') {
            throw new Error(`Styling aborted by user at Step ${stepIndex}.`);
          }

          currentImage = stepResult;
          stepAccepted = true;
          stepIndex++;
        } else {
          console.warn(`[MannequinEditor] Sequential replacement step ${stepIndex} for ${resolvedId} failed completely after 2 attempts.`);
          break;
        }
      }
    }

    // Collect active character reference sheets and names for character locking in realism pass
    const activeCharSheets: Buffer[] = [];
    const activeCharNames: string[] = [];
    for (const entry of sortedCharacters) {
      const resolvedId = this.resolveCharacterId(entry.character_id, sequence) || entry.character_id;
      const buf = characterSheets.get(entry.character_id) || characterSheets.get(resolvedId);
      if (buf) {
        activeCharSheets.push(buf);
        activeCharNames.push(resolvedId);
      }
    }

    // If any visible prop is a solid-red 3D proxy mesh (e.g. CRYSTAL_DECANTER on the right of shot_017
    // or in the background of shot_029), perform a dedicated surgical replacement step now (while it is
    // the ONLY bright-red CGI placeholder remaining in currentImage after character replacement) before
    // the global realism upgrade pass.
    for (const prop of verifiedShotProps) {
      if (prop.isRedProxy) {
        const propReplaced = await this.replaceRedProxyProp(
          currentImage,
          prop,
          stepIndex,
          activeCharNames,
          options,
          idPassBuffer
        );
        if (propReplaced) {
          currentImage = propReplaced;
          stepIndex++;
        }
      } else if (prop.isDarkBottleProxy && prop.box2d) {
        const compositedBottle = await this.compositeDarkBottleProxyFromReference(
          currentImage,
          prop,
          idPassBuffer
        );
        if (compositedBottle) {
          currentImage = compositedBottle;
        }
      }
    }

    const rawStylePassesFinal = (options as any)?.stylePasses;
    const isSingleCharCoverageFinal =
      sortedCharacters.length === 1 && (blenderMeta?.white_mannequins_in_frame || 0) === 0;
    const isSameCameraStaticCutback =
      !((options as any)?.frameRole === 'mid' || (options as any)?.frameRole === 'end' || (options as any)?.isEndFrame) &&
      Buffer.isBuffer((options as any)?.intraShotStyleReference);
    const effectiveStylePassesFinal: 1 | 2 | 3 =
      rawStylePassesFinal === 1
        ? 1
        : rawStylePassesFinal === 2
          ? 2
          : rawStylePassesFinal === 3
            ? 3
            : rawStylePassesFinal === 'auto' && isSingleCharCoverageFinal
              ? (isSameCameraStaticCutback ? 1 : 2)
              : 3;

    // --- Step N+1: Photorealism & Material Upgrade Pass ---
    let realismReverted = false;
    if (effectiveStylePassesFinal >= 2) {
      console.log(`[MannequinEditor] Running Photorealism & Material Upgrade pass (Step ${stepIndex})...`);
      const continuityRefForRealism =
        effectiveStylePassesFinal === 2 && !Buffer.isBuffer((options as any)?.intraShotStyleReference)
          ? ((options as any)?.continuityReference || (options as any)?.locationReference)
          : undefined;
      currentImage = (await this.refineRealism(
        currentImage,
        {
          ...options,
          beautyImage,
          idPassBuffer,
          sortedCharacters,
          characterSheetsMap: characterSheets,
          blenderMeta,
          sequence,
          resolvedPropsOverride: verifiedShotProps,
          onRealismReverted: () => {
            realismReverted = true;
          },
          ...(Buffer.isBuffer(continuityRefForRealism) ? { locationStyleReference: continuityRefForRealism } : {}),
        } as any,
        stepIndex,
        activeCharSheets.length > 0 ? activeCharSheets : undefined,
        activeCharNames.length > 0 ? activeCharNames : undefined,
        scene,
        shot
      )) || currentImage;
      stepIndex++;
    } else {
      console.log(`[MannequinEditor] Collapsed style chain to 1 pass for shot ${shot.shot_id || (shot as any).id} (skipping separate realism & continuity passes).`);
    }

    // Post-Pass-2 deterministic prop proxy verification: ensure no solid-red 3D prop proxy
    // survived or re-emerged after refineRealism.
    for (const prop of verifiedShotProps) {
      if (
        prop.isRedProxy &&
        (await this.hasUnreplacedRedPropProxy(currentImage, prop.box2d, idPassBuffer))
      ) {
        console.warn(
          `[MannequinEditor] Detected unreplaced red proxy pixels for ${prop.id} after realism pass; auto-compositing reference prop...`
        );
        const repaired = await this.compositeRedProxyFromReference(currentImage, prop, idPassBuffer);
        if (repaired) {
          currentImage = repaired;
        }
      }
    }

    // --- Step N+2 (Final Step): Location Continuity & World Alignment Pass ---
    // Runs after the photorealism refinement pass, using the realistic location reference (location_ref_realistic.png)
    // as the canonical anchor for environment geography, props, materials, and lighting consistency.
    const preContinuityImage = currentImage;
    const primaryContinuityRef = (options as any)?.continuityReference || (options as any)?.locationReference;
    const isMovingMidOrEndFrame =
      (options as any)?.frameRole === 'mid' ||
      (options as any)?.frameRole === 'end' ||
      Boolean((options as any)?.isEndFrame);
    const fallbackContinuityRef =
      !primaryContinuityRef && realismReverted && isMovingMidOrEndFrame
        ? (options as any)?.fallbackContinuityReference
        : undefined;
    const continuityRef = primaryContinuityRef || fallbackContinuityRef;
    const shouldRunContinuityPass =
      Boolean(continuityRef && Buffer.isBuffer(continuityRef)) &&
      (effectiveStylePassesFinal >= 3 || Boolean(fallbackContinuityRef));
    if (shouldRunContinuityPass && Buffer.isBuffer(continuityRef)) {
      if (fallbackContinuityRef) {
        console.log(
          `[MannequinEditor] Pass 2 realism refinement reverted on shot ${shot.shot_id || (shot as any).id} (${(options as any)?.frameRole || 'end'} frame); running fallback Location Continuity pass using reference swatch...`
        );
      }
      const continuityResult = await this.alignContinuityWorld(
        continuityRef,
        currentImage,
        sortedCharacters,
        scene,
        stepIndex,
        {
          ...options,
          beautyImage,
          activeCharSheets,
          activeCharNames,
          characterSheetsMap: characterSheets,
          resolvedPropsOverride: verifiedShotProps,
        } as any,
        shot
      );
      if (continuityResult) {
        currentImage = continuityResult;
        stepIndex++;
      }
    } else if (effectiveStylePassesFinal === 2) {
      console.log(`[MannequinEditor] Collapsed style chain to 2 passes for single-character shot ${shot.shot_id || (shot as any).id} (skipped separate Pass 3 continuity alignment).`);
    } else if (effectiveStylePassesFinal >= 3) {
      console.log(`[MannequinEditor] No location / continuity reference provided. Skipping location continuity pass for shot ${shot.shot_id || (shot as any).id}.`);
    }

    // --- Final Shot QA Report ---
    if (activeQa && options?.qaEnabled !== false && typeof activeQa.inspectFinalShot === 'function') {
      try {
        const finalPriorStyledRef = Buffer.isBuffer((options as any)?.intraShotStyleReference)
          ? ((options as any).intraShotStyleReference as Buffer)
          : Buffer.isBuffer((options as any)?.characterLightingReference)
            ? ((options as any).characterLightingReference as Buffer)
            : Buffer.isBuffer((options as any)?.priorStyledShotReference)
              ? ((options as any).priorStyledShotReference as Buffer)
              : undefined;
        const finalQaReport = await activeQa.inspectFinalShot(currentImage, {
          shotId: shot.shot_id || (shot as any).id || 'shot',
          expectedCharacters: sortedCharacters.map((c: any) => {
            const cId = c.character_id;
            const cBible = scene.scene_bible?.cast?.find((x: any) => x.id === cId);
            const cSeq = sequence.characters?.find((x: any) => x.id === cId);
            const cWardrobe =
              this.normalizeHeadphoneWardrobe(
                cBible?.wardrobe ||
                  (cSeq as any)?.wardrobe ||
                  this.extractWardrobeFromDnaPrompt(cSeq?.dna_prompt),
                cSeq?.dna_prompt
              ) || undefined;
            const cWorld = this.findBeatActorState(beatWorldState, cId);
            const cPropsHeld = this.filterUnmodeledHeldProps(
              Array.isArray(cWorld?.props_held) ? cWorld.props_held : [],
              shot,
              verifiedShotProps,
              cWorld?.action
            );
            return {
              id: cId,
              screenSide: c.screen_side,
              wardrobe: cWardrobe,
              propsHeld: cPropsHeld.length > 0 ? cPropsHeld : undefined,
              condition: this.getEffectiveEntryCondition(beatWorldState, cId, c),
              posture: c.posture,
              facingDirection: (c as any)._computedFacingDesc || c.facing_direction,
              box2d: Array.isArray(c.box_2d) && c.box_2d.length === 4 ? c.box_2d : undefined,
            };
          }),
          expectedProps: verifiedShotProps.map(p => ({
            id: p.id,
            screenSide: p.screenSide,
            box2d: p.box2d,
            referenceImage: p.isExisting3DSetProp || p.buffer.length === 0 ? undefined : p.buffer,
            isExisting3DSetProp: p.isExisting3DSetProp,
          })),
          characterSheets,
          cameraFraming: (shot as any).shot_type || (shot as any)?.camera?.composition,
          visualDetails: shot.visual_details,
          referenceImage: finalPriorStyledRef,
          inputBeautyImage: beautyImage,
        });

        if (typeof (options as any)?.onQaReport === 'function') {
          (options as any).onQaReport(finalQaReport);
        }

        if (options?.outputDir) {
          await fs.writeFile(
            path.join(options.outputDir, 'qa_report.json'),
            JSON.stringify(finalQaReport, null, 2)
          );
          console.log(`[MannequinEditor] Shot QA report saved to ${path.join(options.outputDir, 'qa_report.json')} (Passed: ${finalQaReport.passed})`);
        }

        if (!finalQaReport.passed && currentImage !== preContinuityImage) {
          console.warn(
            `[MannequinEditor] Final shot QA failed after continuity alignment (${finalQaReport.defects.join('; ')}). Reverting to pre-continuity realism frame.`
          );
          currentImage = preContinuityImage;
        }
      } catch (qaErr) {
        console.warn(`[MannequinEditor] Final shot QA inspection encountered an error:`, qaErr);
      }
    }

    // Final Mannequin Pixel Verification Gate: ensure raw unreplaced 3D mannequin renders
    // (e.g. bright green/red/blue placeholder figures) are never returned silently.
    if (verifiedCharacters.length > 0 && currentImage.equals(beautyImage)) {
      console.warn(
        `[MannequinEditor] Final output for shot ${shot.shot_id || (shot as any).id} is byte-identical to raw beauty render (mannequin replacement failed).`
      );
    }

    return currentImage;
  }

  /**
   * Location Continuity & World Alignment Pass: edits the target shot frame (Image 1)
   * using the Master Location Reference (Image 2, e.g. location_ref_realistic.png) as a look
   * reference / swatch for surface qualities, materials, and lighting atmosphere.
   */
  async alignContinuityWorld(
    referenceImage: Buffer,
    targetImage: Buffer,
    sortedCharacters: any[],
    scene: MovieScene | DirectorScene,
    stepIndex: number,
    options?: ImageProviderOptions,
    shot?: MovieShot | DirectorShot
  ): Promise<Buffer | null> {
    const shotPostures = (shot as any)?.character_postures;
    const shotType = (shot as any)?.shot_type || (shot as any)?.camera?.composition || 'shot';
    const charSheetRefs: Buffer[] = Array.isArray((options as any)?.activeCharSheets)
      ? (options as any).activeCharSheets
      : [];
    const effectiveCharSheetRefs = this.isQwenImage() ? [] : charSheetRefs;
    const continuityInputRefs: Buffer[] = [referenceImage, ...effectiveCharSheetRefs];
    const resolvedPropsForContinuity: ResolvedPropReference[] = Array.isArray(
      (options as any)?.resolvedPropsOverride
    )
      ? (options as any).resolvedPropsOverride
      : [];
    let charPreservation = '';
    const charBoxLockAppendix = this.buildCharacterBoundingBoxLockBlock(sortedCharacters);
    if (sortedCharacters.length > 0) {
      const parts = sortedCharacters.map((c: any) => {
        const postureRaw = c.posture || shotPostures?.[c.character_id] || 'standing';
        const cPoseMeta = resolvePosePromptMetadata(resolveCharacterPoseId(c.character_id, shot as any, c));
        const postureDesc = `${postureRaw.replace(/_/g, ' ')}${cPoseMeta ? ` — ${cPoseMeta.label}` : ''}`;
        const sideDesc = c.screen_side ? (c.screen_side === 'center' ? 'in the center' : `on the ${c.screen_side}`) : 'in position';
        const boxDesc =
          Array.isArray(c.box_2d) && c.box_2d.length === 4
            ? `, locked 2D box: horizontal ${Math.round(c.box_2d[0] * 100)}%-${Math.round(c.box_2d[2] * 100)}%, vertical ${Math.round(c.box_2d[1] * 100)}%-${Math.round(c.box_2d[3] * 100)}%`
            : '';
        return `${c.character_id} (${postureDesc} ${sideDesc}${boxDesc})`;
      });
      const sheetRefNote =
        charSheetRefs.length > 0
          ? ` Match each character's exact facial bone structure, hair, and wardrobe to their attached canonical Character Reference Sheet(s) (Image 3${charSheetRefs.length > 1 ? `..Image ${2 + charSheetRefs.length}` : ''}) so Pass 3 never drifts character identity.`
          : '';
      charPreservation = `Keep character(s) [${parts.join(', ')}] in their exact current positions, depth planes, floor footprints, scales, poses, facial likenesses, hair, and wardrobe from Image 1 untouched.${sheetRefNote}`;
    } else {
      charPreservation = `[CHARACTER INVENTORY: 0 HUMANS]
This shot contains ZERO (0) human characters. It is an empty environment/prop framing.
DO NOT introduce, draw, or composite any human figures, faces, heads, silhouettes, or characters into this shot.`;
    }

    const aspect = options?.aspectRatio || '16:9';
    const continuityLightingInfo = this.buildSceneLightingLockBlock(
      scene,
      (options as any)?.sequence,
      (options as any)?.blenderMeta
    );
    const continuityLightingSection = continuityLightingInfo.lockBlock
      ? `\n\n${continuityLightingInfo.lockBlock}`
      : '';

    const prompt = `[CRITICAL CAMERA & PERSPECTIVE LOCK - DO NOT CHANGE FRAMING]
Image 1 is the locked shot frame. Its camera perspective is a ${shotType.toUpperCase()} shot.
- DO NOT switch or zoom out to the wide symmetrical room view shown in Image 2.
- Maintain the exact lens focal length, depth of field, camera angle, perspective, and cropping from Image 1.
- LOCKED FURNITURE GEOMETRY: Every table, desk, chair, armchair, and sideboard in Image 1 MUST remain in its exact screen position, 3D rotation angle, and perspective orientation from Image 1. DO NOT rotate, shift, or re-center existing tables, beds, or chairs to match Image 2's camera angle, and DO NOT detach a table or furniture piece from a character seated at it in Image 1.

[IMAGE 2 IS A LOOK/MATERIAL SWATCH ONLY]
Image 2 (Master Location Reference) is provided SOLELY as a look reference / color swatch for surface qualities and lighting atmosphere.
- Use ONLY Image 2's place, materials, color palette, and light; completely ignore Image 2's camera angle, framing, and composition.
- From Image 2, apply ONLY: the color palette, wall/floor material finishes, surface texture details, light color temperature, and soft shadow falloff.
- Repaint existing surfaces, walls, floors, and furniture in Image 1 so they match the physical materials and lighting of Image 2, as if the same set were redressed and relit.
- Every person, table, chair, and object in Image 1 stays in their exact screen position, orientation, depth plane, and camera framing; only their surface appearance and illumination change.${continuityLightingSection}

[STRICT EXCLUSIONS - DO NOT ADD OR MOVE FURNITURE OR PROPS]
- DO NOT add, insert, or composite any furniture, chairs, armchairs, tables, doors, lamps, or decorative props from Image 2 that are not already present at those exact coordinates in Image 1.
- In Image 1, those other set elements are completely off-camera or viewed from a different angle.
- Keep any empty wood table, nightstand, or sideboard surfaces in Image 1 completely empty of extra props.
- If the background in Image 1 is a plain painted wall, neutral drywall, or out-of-focus backdrop behind the subject, KEEP IT AS A CLEAN, PLAIN PAINTED WALL matching Image 2's paint texture and lighting. DO NOT populate empty wall space with cabinets, stools, doors, or extra furniture.

[CHARACTER & HERO PROP PRESERVATION]
${charPreservation}
- Preserve all already-photorealistic tabletop, nightstand, and surface props in Image 1 in their exact photorealistic design, materials, scale, and screen positions from Image 1 untouched.

Cinematic film still, unified color grading, rich tactile textures, ${aspect}.`;

    console.log(`[MannequinEditor] Running Location Continuity & World Alignment pass (Step ${stepIndex})...`);
    let stepAccepted = false;
    let finalResultImage: Buffer | null = null;
    const activeQa = options?.qaGate || this.qaGate;

    const continuityBeatWorldState = Array.isArray((scene as any)?.world_states)
      ? (scene as any).world_states.find((ws: any) => ws.beat_id === (shot as any)?.beat)
      : undefined;
    const continuityCharConditions = sortedCharacters
      .map((c: any) => {
        const effCond = this.getEffectiveEntryCondition(continuityBeatWorldState, c.character_id, c);
        return effCond ? `${c.character_id}: ${effCond}` : null;
      })
      .filter((x): x is string => Boolean(x));

    let finalPrompt = prompt;
    if (this.isQwenImage()) {
      const charListDesc =
        sortedCharacters.length > 0
          ? `Preserve exact character(s) [${sortedCharacters.map((c: any) => c.character_id).join(', ')}] in their current positions, scales, poses, faces, and wardrobes untouched (do not add, remove, or duplicate anyone).`
          : `Zero humans in frame — do not introduce any people or silhouettes.`;
      const condNote =
        continuityCharConditions.length > 0 ? ` Beat conditions: ${continuityCharConditions.join('; ')}.` : '';
      const lightNote = continuityLightingInfo.compactSummary
        ? ` Lighting: ${continuityLightingInfo.compactSummary}.`
        : '';
      finalPrompt = `image_1 is the locked ${shotType.toUpperCase()} shot frame; image_2 is the Master Location Reference used SOLELY as a material, color-grading, and lighting swatch.

Apply image_2's wall/floor surface textures, color palette, shadow contrast, and lighting Kelvin temperature onto existing surfaces in image_1.${lightNote}

Keep image_1's exact camera framing, perspective, furniture positions/orientations, and prop inventory completely unchanged. ${charListDesc}${condNote} Do NOT copy image_2's framing or add furniture or props from image_2.`;
    } else {
      if (this.promptOptimizer) {
        finalPrompt = await this.promptOptimizer.optimizeImagePrompt(prompt, this.imageModel, {
          aspectRatio: options?.aspectRatio,
          resolution: options?.imageSize,
          ...(continuityLightingInfo.summary ? { lighting: continuityLightingInfo.summary } : {}),
          palette: scene.scene_bible?.lighting ? JSON.stringify(scene.scene_bible.lighting) : undefined,
          extraContext: `Location continuity styling for a ${shotType} shot. LOCKED CAMERA FRAMING & FURNITURE ORIENTATION: ${shotType}. DO NOT alter shot type, character depth/scale, hero prop appearance, or furniture orientation and positions from Image 1. Image 2 is strictly a material/lighting swatch; do NOT copy Image 2's framing or add extra chairs, furniture, or loose props.`,
        });
      }

      if (continuityLightingInfo.lockBlock && !finalPrompt.includes('[SCENE_LIGHTING_LOCK]')) {
        finalPrompt += `\n\n${continuityLightingInfo.lockBlock}`;
      }
      if (continuityCharConditions.length > 0 && !finalPrompt.includes('[BEAT BODY DRESSING & CONDITION LOCK')) {
        finalPrompt += `\n\n[BEAT BODY DRESSING & CONDITION LOCK (authoritative over reference sheet default torso/dressing state — replicate active dressing identically, omit any dressing marked GONE/removed, or replace with the beat's active dressing)]:\n${continuityCharConditions.map(line => `- ${line}`).join('\n')}`;
      }
      finalPrompt += charBoxLockAppendix;
      const continuityLock = options?.cinematographyLock?.trim();
      if (continuityLock && !finalPrompt.includes(continuityLock)) {
        finalPrompt += `\n\n[VERBATIM CINEMATOGRAPHY LOCK]\n${continuityLock}`;
      }
    }

    const activeNamesForContinuity: string[] = Array.isArray((options as any)?.activeCharNames)
      ? (options as any).activeCharNames
      : [];
    const continuityRefLabels: string[] = [
      'Master Location Reference — room lighting Kelvin color temperature, shadow contrast, and surface material swatch ONLY',
      ...effectiveCharSheetRefs.map((_, idx) => `canonical character reference sheet for ${activeNamesForContinuity[idx] || 'character'}`),
    ];
    const continuityEditOptions: ImageProviderOptions = {
      ...options,
      editTaskMode: 'continuity_align',
      inputImageLabel: 'image_1 (locked shot frame — preserve exact framing, geometry, and characters)',
      referenceLabels: continuityRefLabels,
    };

    while (!stepAccepted) {
      let attempts = 0;
      let resultImage: Buffer | null = null;
      let currentAttemptPrompt = finalPrompt;

      while (attempts < 2 && !resultImage) {
        attempts++;
        try {
          console.log(`[MannequinEditor] Location continuity alignment pass, attempt ${attempts}...`);
          const candidate = await this.imageProvider.editMannequin!(
            targetImage,
            continuityInputRefs,
            currentAttemptPrompt,
            continuityEditOptions
          );

          if (candidate) {
            // Run Visual QA Gate on continuity result against ground-truth beautyImage (or targetImage fallback)
            if (activeQa && options?.qaEnabled !== false) {
              const qaReport = await activeQa.inspectFinalShot(candidate, {
                shotId: shot?.shot_id || (shot as any)?.id || 'shot',
                expectedCharacters: sortedCharacters.map((c: any) => {
                  const cWorld = this.findBeatActorState(continuityBeatWorldState, c.character_id);
                  const cPropsHeld = this.filterUnmodeledHeldProps(
                    Array.isArray(cWorld?.props_held) ? cWorld.props_held : [],
                    shot,
                    resolvedPropsForContinuity,
                    cWorld?.action
                  );
                  return {
                    id: c.character_id,
                    screenSide: c.screen_side,
                    wardrobe: scene.scene_bible?.cast?.find((x: any) => x.id === c.character_id)?.wardrobe,
                    propsHeld: cPropsHeld.length > 0 ? cPropsHeld : undefined,
                    condition: this.getEffectiveEntryCondition(continuityBeatWorldState, c.character_id, c),
                    posture: c.posture,
                    facingDirection: (c as any)._computedFacingDesc || c.facing_direction,
                    box2d: Array.isArray(c.box_2d) && c.box_2d.length === 4 ? c.box_2d : undefined,
                  };
                }),
                expectedProps: resolvedPropsForContinuity.map(p => ({
                  id: p.id,
                  screenSide: p.screenSide,
                  box2d: p.box2d,
                  referenceImage: p.isExisting3DSetProp || p.buffer.length === 0 ? undefined : p.buffer,
                  isExisting3DSetProp: p.isExisting3DSetProp,
                })),
                characterSheets: (options as any)?.characterSheetsMap,
                cameraFraming: shotType,
                visualDetails: shot?.visual_details,
                inputBeautyImage: (options as any)?.beautyImage || targetImage,
              });

              if (!qaReport.passed) {
                console.warn(
                  `[VisualQAGate] Continuity alignment candidate failed QA on attempt ${attempts}: ${qaReport.defects.join(', ')}`
                );
                if (attempts < 2) {
                  const sanitizedDefects = qaReport.defects.map((d: string) => sanitizeQaFeedbackForEditPrompt(d));
                  const sanitizedDelta = qaReport.repairPromptDelta
                    ? sanitizeQaFeedbackForEditPrompt(qaReport.repairPromptDelta)
                    : '';
                  currentAttemptPrompt = `${finalPrompt}\n\n[CRITICAL CORRECTION FROM PREVIOUS ATTEMPT]: Fix the following defect(s): ${sanitizedDefects.join('. ')}.${sanitizedDelta ? ` ${sanitizedDelta}` : ''} DO NOT rotate, shift, or re-center existing tables, beds, or chairs to match Image 2, and DO NOT add extra chairs or off-screen furniture from Image 2. Maintain the locked ${shotType} framing, exact furniture orientation, and exact character depth/scale from Image 1.`;
                  continue;
                } else {
                  console.warn(
                    `[MannequinEditor] Continuity alignment pass failed QA after 2 attempts (${qaReport.defects.join('; ')}). Safely reverting to pristine realism output from previous step.`
                  );
                  return targetImage;
                }
              }
            }

            resultImage = candidate;
          }
        } catch (error) {
          console.error(`[MannequinEditor] Location continuity alignment pass failed on attempt ${attempts}:`, error);
        }
      }

      if (resultImage) {
        let filePath = '';
        if (options?.outputDir) {
          try {
            await fs.mkdir(options.outputDir, { recursive: true });
            filePath = path.join(options.outputDir, `step_${stepIndex}_continuity_alignment.png`);
            await fs.writeFile(filePath, resultImage);
            console.log(`[MannequinEditor] Saved continuity alignment step image to ${filePath}`);
          } catch (fsError) {
            console.error(`[MannequinEditor] Failed to save continuity alignment step image:`, fsError);
          }
        }

        const decision = await this.reviewStep(
          stepIndex,
          `Location Continuity & World Alignment Pass (Step ${stepIndex})`,
          filePath,
          resultImage,
          options
        );

        if (decision === 'retry') {
          console.log(`[MannequinEditor] Retrying Location Continuity & World Alignment pass (Step ${stepIndex})...`);
          continue;
        }
        if (decision === 'abort') {
          throw new Error(`Styling aborted by user at Location Continuity & World Alignment pass.`);
        }

        finalResultImage = resultImage;
        stepAccepted = true;
      } else {
        console.warn(`[MannequinEditor] Location continuity alignment pass returned no result. Safely preserving previous step.`);
        return targetImage;
      }
    }

    return finalResultImage;
  }

  /**
   * Refines a computer-rendered image into a photorealistic photograph.
   * Upgrades surfaces, materials, lighting, textures, and human figures
   * into DSLR photography while strictly preserving composition and geometry.
   */
  async refineRealism(
    image: Buffer,
    options?: ImageProviderOptions,
    stepIndex?: number,
    characterSheets?: Buffer[],
    characterNames?: string[],
    scene?: MovieScene | DirectorScene,
    shot?: MovieShot | DirectorShot
  ): Promise<Buffer | null> {
    const hasCharacters = Boolean(characterSheets && characterSheets.length > 0);
    const charRefs = hasCharacters ? characterSheets! : [];
    const effectiveCharRefs = this.isQwenImage() ? [] : charRefs;
    const preResolvedProps: ResolvedPropReference[] | undefined = (options as any)?.resolvedPropsOverride;
    const matchedProps =
      preResolvedProps ??
      (await this.analyzeVisiblePropsInImage(
        this.resolveRelevantPropsForShot(
          shot,
          scene,
          (options as any)?.sequence,
          (options as any)?.blenderMeta,
          (options as any)?.propReferences,
          (options as any)?.propWorldLocations
        ),
        (options as any)?.beautyImage || image,
        (options as any)?.idPassBuffer,
        (options as any)?.propReferences,
        (options as any)?.sequence
      ));
    const proxyPropsForRef = matchedProps.filter(p => !p.isExisting3DSetProp && p.buffer.length > 0);
    const existing3DSetProps = matchedProps.filter(p => p.isExisting3DSetProp || p.buffer.length === 0);
    const propRefs = await Promise.all(
      proxyPropsForRef.map(p => this.prepareScaleMatchedPropReference(p))
    );
    const shotType = (shot as any)?.shot_type || (shot as any)?.camera?.composition || 'shot';
    const upperShotType = shotType.toUpperCase();
    const isTightCloseUpShot = ['CU', 'ECU', 'CLOSE-UP', 'CLOSE_UP', 'EXTREME_CLOSE_UP'].includes(upperShotType);
    const isMovingFrameRole =
      (options as any)?.frameRole === 'mid' ||
      (options as any)?.frameRole === 'end' ||
      Boolean((options as any)?.isEndFrame);
    const intraShotStyleRef: Buffer | undefined =
      !isMovingFrameRole && Buffer.isBuffer((options as any)?.intraShotStyleReference)
        ? (options as any).intraShotStyleReference
        : undefined;
    const locationStyleRef: Buffer | undefined =
      !intraShotStyleRef &&
      !(this.isQwenImage() && isTightCloseUpShot) &&
      Buffer.isBuffer((options as any)?.locationStyleReference)
        ? ((options as any).locationStyleReference as Buffer)
        : undefined;
    const sortedCharacters = (options as any)?.sortedCharacters as any[] | undefined;
    const realismCharLightingAnchor = (options as any)?.characterLightingAnchor as LightingAnchor | undefined;
    const realismAnchorCharEntry =
      realismCharLightingAnchor?.characterId && Array.isArray(sortedCharacters)
        ? sortedCharacters.find(
            (c: any) =>
              String(c?.character_id || '').trim().toUpperCase() ===
              realismCharLightingAnchor.characterId!.toUpperCase()
          ) || sortedCharacters[0]
        : sortedCharacters?.[0];
    const targetRealismYaw =
      typeof realismAnchorCharEntry?.yaw_deg === 'number' ? realismAnchorCharEntry.yaw_deg : undefined;
    const isOppositeYawRealismAnchor = this.areYawsHorizontallyOpposed(
      realismCharLightingAnchor?.yawDeg,
      targetRealismYaw
    );
    const rawQaCharLightingRef: Buffer | undefined =
      !isMovingFrameRole && !intraShotStyleRef && Buffer.isBuffer((options as any)?.characterLightingReference)
        ? ((options as any).characterLightingReference as Buffer)
        : undefined;
    const rawCharLightingRef: Buffer | undefined = !isOppositeYawRealismAnchor
      ? rawQaCharLightingRef
      : undefined;
    const croppedRealismCharLightingRef =
      rawCharLightingRef && realismCharLightingAnchor
        ? await this.cropLightingAnchorToSubjectSwatch(realismCharLightingAnchor)
        : null;
    const charLightingRef: Buffer | undefined = croppedRealismCharLightingRef || rawCharLightingRef;
    const rawStylePackRefs: Buffer[] =
      !isMovingFrameRole && !this.isQwenImage() && Array.isArray(options?.stylePackReferences)
        ? options!.stylePackReferences.filter((b): b is Buffer => Buffer.isBuffer(b) && b.length > 0)
        : [];
    const baseRefCount =
      effectiveCharRefs.length +
      propRefs.length +
      (intraShotStyleRef ? 1 : 0) +
      (locationStyleRef ? 1 : 0) +
      (charLightingRef ? 1 : 0);
    const maxStylePackSlots = Math.max(0, Math.min(3, 6 - baseRefCount));
    const stylePackRefs = rawStylePackRefs.slice(0, maxStylePackSlots);
    const allReferenceImages = [
      ...effectiveCharRefs,
      ...propRefs,
      ...(intraShotStyleRef ? [intraShotStyleRef] : []),
      ...(locationStyleRef ? [locationStyleRef] : []),
      ...(charLightingRef ? [charLightingRef] : []),
      ...stylePackRefs,
    ];
    const intraShotStyleImgNum = intraShotStyleRef
      ? 1 + effectiveCharRefs.length + propRefs.length + 1
      : undefined;
    const locationStyleImgNum = locationStyleRef
      ? 1 + effectiveCharRefs.length + propRefs.length + (intraShotStyleRef ? 1 : 0) + 1
      : undefined;
    const charLightingStyleImgNum = charLightingRef
      ? 1 +
        effectiveCharRefs.length +
        propRefs.length +
        (intraShotStyleRef ? 1 : 0) +
        (locationStyleRef ? 1 : 0) +
        1
      : undefined;
    const stylePackStartImgNum = stylePackRefs.length > 0 ? 1 + baseRefCount + 1 : undefined;
    const stylePackEndImgNum =
      stylePackStartImgNum !== undefined ? stylePackStartImgNum + stylePackRefs.length - 1 : undefined;

    const hasDistantBackgroundChar =
      Array.isArray(sortedCharacters) &&
      sortedCharacters.some((c: any) => typeof c?.z_local === 'number' && Math.abs(c.z_local) >= 3.8);
    const isWideOrRoomShot =
      ['WS', 'MWS', 'ESTABLISHING', 'MASTER'].includes(upperShotType) || hasDistantBackgroundChar;
    const charBoxLockAppendix = this.buildCharacterBoundingBoxLockBlock(sortedCharacters);

    const realismBeatWorldState = Array.isArray((scene as any)?.world_states)
      ? (scene as any).world_states.find((ws: any) => ws.beat_id === (shot as any)?.beat)
      : undefined;
    const realismCharConditions = hasCharacters
      ? (characterNames || [])
          .map(cid => {
            const matchedEntry = Array.isArray(sortedCharacters)
              ? sortedCharacters.find(
                  (c: any) => String(c?.character_id || '').trim().toUpperCase() === String(cid).trim().toUpperCase()
                )
              : undefined;
            const effCond = this.getEffectiveEntryCondition(realismBeatWorldState, cid, matchedEntry);
            return effCond ? `${cid}: ${effCond}` : null;
          })
          .filter((x): x is string => Boolean(x))
      : [];
    const realismConditionBlock =
      realismCharConditions.length > 0
        ? `\n* **Authoritative Beat Body Dressings / Conditions (authoritative over reference sheet default torso/dressing state — match active dressing or keep bare skin if removed):**\n${realismCharConditions.map(line => `  - ${line}`).join('\n')}`
        : '';

    const charLockSection = hasCharacters
      ? `\n**CHARACTER IDENTITY & WARDROBE LOCK (STRICT 100% SPATIAL & DEPTH PRESERVATION):**
* The character(s) [${characterNames?.join(', ')}] visible in the input image (Image 1) are already positioned at their exact 3D room coordinates, depth planes, and scales.
* Preserve their exact screen coordinates, floor footprints, spatial depth (foreground vs midground vs background), body scale, posture, facing direction, facial likeness, hair, headgear/headphone placement (keep any headphones worn on the head over the ears in Image 1 strictly on the head over the ears — NEVER move headphones from the head to the neck or vice versa), and wardrobe from Image 1.${realismConditionBlock}
* DO NOT move, enlarge, rescale, or pull background/midground characters forward into the foreground, NEVER stretch a background character's head upward to fill a doorway frame above their skull top in Image 1, and DO NOT swap left/right character positions.
* Focus all material, surface, and texture upgrades exclusively on the background architecture, walls, floors, furniture, set dressing, props, ambient occlusion shadows, and lighting.${charBoxLockAppendix}\n`
      : '';

    const proxyUpgradeBlock =
      proxyPropsForRef.length > 0
        ? `\n**HERO PROP MATERIAL & DESIGN UPGRADE (MATCH ATTACHED PROP REFERENCE IMAGES):**
* The input image (Image 1) contains simplified 3D CGI placeholder or existing geometry for ONLY the following visible hero prop(s), each paired with a 16:9 scale-matched and crop-matched Prop Reference Image:
${proxyPropsForRef
  .map((p, idx) => {
    const refImgNum = 1 + effectiveCharRefs.length + idx + 1;
    const locHint = p.screenSide ? `, located on the ${p.screenSide}` : '';
    const boxHint = p.box2d
      ? ` [locked 1:1 screen box: horizontal ${Math.round(p.box2d[0] * 100)}%-${Math.round(p.box2d[2] * 100)}%, vertical ${Math.round(p.box2d[1] * 100)}%-${Math.round(p.box2d[3] * 100)}%]`
      : '';
    const isTopCropped = p.box2d && p.box2d[1] <= 0.02 && p.box2d[3] < 0.96;
    const heightLock = p.box2d
      ? isTopCropped
        ? ` — upper neck/top is cropped by the top frame edge at vertical 0% while base rests on surface at vertical ${Math.round(p.box2d[3] * 100)}% (DO NOT shrink down to show the top neck)`
        : ` — topmost rim/flame MUST NOT extend above vertical ${Math.round(p.box2d[1] * 100)}% (strictly below the horizontal wall molding)`
      : '';
    const bottomCropLock =
      p.box2d && ((typeof p.bottomCropFraction === 'number' && p.bottomCropFraction > 0.02) || p.box2d[3] >= 0.985)
        ? `; lower base/saucer pan is cropped by the bottom edge of the frame at vertical 100% (DO NOT lift or uncrop the bottom saucer/base up onto the table)`
        : '';
    const occludedSide: 'left' | 'right' | undefined = (p as any).occludedSide;
    const occlusionLock = occludedSide
      ? `; partially occluded on its ${occludedSide} side behind the foreground character's coat/torso so ONLY its unoccluded ${occludedSide === 'right' ? 'left' : 'right'} portion is visible (keep it as a partial view of the full-sized prop tucked behind the character's coat — NEVER shrink or draw a miniature full-width symmetrical vessel inside this partial width)`
      : '';
    const desc = p.prompt ? `: ${p.prompt}` : '';
    return `  - **${p.id}** (Prop Reference: Image ${refImgNum}${locHint}${boxHint}${heightLock}${bottomCropLock}${occlusionLock})${desc}`;
  })
  .join('\n')}
* For each hero prop listed above, **upgrade its surface materials, transparency, facets, finish, and details strictly in-place to match its scale-matched Prop Reference Image while locking 100% of its exact 1:1 height, width, top boundary, and bottom frame crop from Image 1**.
* NEVER enlarge a prop vertically or horizontally beyond its 3D bounding box in Image 1, and NEVER add extra unprompted props onto empty table or furniture surfaces.\n`
        : '';

    const setMeshUpgradeBlock =
      existing3DSetProps.length > 0
        ? `\n**EXISTING 3D SET PROP PRECEDENCE (IN-PLACE MATERIAL UPGRADE ONLY — NO REPLACEMENT):**
* All tabletop, desk, and room objects in Image 1 are ALREADY modeled as authentic 3D meshes in the standing set in Image 1 (no separate studio reference sheet is attached for them):
  - **Existing 3D Set Meshes in Image 1** (3D Set Mesh in Image 1 — preserve exact 3D geometry & silhouette in-place)
* Preserve 100% of the exact 3D model geometry, original base color, physical components, illuminated monitor/screen displays and waveforms, silhouette, proportions, orientation, and desk/surface placement of EVERY set object from Image 1. Upgrade ONLY their surface materials, textures, and lighting in-place without replacing, recoloring, moving, or redesigning any 3D object.\n`
        : '';

    const propUpgradeSection = `${proxyUpgradeBlock}${setMeshUpgradeBlock}`;

    const framingLockSection = shot
      ? isWideOrRoomShot
        ? `\n**CRITICAL CAMERA FRAMING & SPATIAL DEPTH LOCK (STRICT 100% PRESERVATION):**
* Locked Camera Framing: ${upperShotType} wide room shot.
* Maintain the exact wide field-of-view, camera distance, room geometry, and character scale from Image 1.
* Characters standing in the midground or background of Image 1 (e.g. near a far wall, doorway, or sideboard) MUST remain at that exact small/midground scale and floor position. DO NOT zoom in on characters, crop to waist-up, or pull them forward toward the camera.\n`
        : `\n**CRITICAL CAMERA FRAMING & BLOCKING LOCK (STRICT 100% PRESERVATION):**
* Locked Camera Framing: ${upperShotType} shot.
* The composition in the input image (Image 1) is strictly framed as a ${upperShotType} shot.
* DO NOT widen the camera angle, zoom out, or convert a medium/tight shot into a full-body wide shot.
* Even though the attached character reference sheets show full-body turnaround models, maintain the input image's exact framing, character positions, scale, and camera distance. NEVER draw legs/feet or pull back the camera if they are not in the input image.\n`
      : '';

    const setArch = scene?.standing_set_id ? `Location / Set: "${scene.standing_set_id}". ` : '';
    const realismLightingInfo = this.buildSceneLightingLockBlock(
      scene,
      (options as any)?.sequence,
      (options as any)?.blenderMeta
    );
    const intraShotStyleSection = intraShotStyleImgNum
      ? `\n**INTRA-SHOT KEYFRAME MATERIAL & FLOORING LOCK (MATCH IMAGE ${intraShotStyleImgNum} 100%):**
* Image ${intraShotStyleImgNum} is the already-styled start keyframe of this exact same continuous camera shot.
* Every architectural surface in Image 1 — especially the flooring material, wood species, plank vs. smooth finish, floor color/darkness, wall paint tone, and ambient lighting temperature — MUST match Image ${intraShotStyleImgNum} 100% identically so the floor and walls never morph across the video take.
* Keep all character and camera positions locked to Image 1; use Image ${intraShotStyleImgNum} strictly as the authoritative surface/floor finish reference.\n`
      : '';
    const locationStyleSection = locationStyleImgNum
      ? `\n**MASTER ROOM LIGHTING & PALETTE SWATCH (IMAGE ${locationStyleImgNum}):**
* Image ${locationStyleImgNum} is the Master Location Reference provided SOLELY as a room lighting, Kelvin color-temperature, and material swatch.
* Use ONLY Image ${locationStyleImgNum}'s place, materials, color palette, and light; completely ignore Image ${locationStyleImgNum}'s camera angle, framing, and composition.
* Match Image ${locationStyleImgNum}'s key/fill color temperature (Kelvin), wall paint/concrete tone, ambient shadow darkness, and cinematic contrast ratio so every camera angle in the room shares identical atmospheric lighting.
* DO NOT copy Image ${locationStyleImgNum}'s wide-angle framing, furniture placement, or add off-camera items from Image ${locationStyleImgNum} — keep framing, characters, and objects 100% locked to Image 1.\n`
      : '';
    const stylePackSection =
      stylePackStartImgNum !== undefined && stylePackEndImgNum !== undefined
        ? `\n**CURATED STYLE PACK REFERENCES (${stylePackStartImgNum === stylePackEndImgNum ? `IMAGE ${stylePackStartImgNum}` : `IMAGES ${stylePackStartImgNum}-${stylePackEndImgNum}`}):**
* Use ONLY ${stylePackStartImgNum === stylePackEndImgNum ? `Image ${stylePackStartImgNum}'s` : `Images ${stylePackStartImgNum}-${stylePackEndImgNum}'s`} place, materials, color palette, film texture, and light; completely ignore their camera angle, subjects, framing, and composition.\n`
        : '';
    const charLightingSection = charLightingStyleImgNum
      ? `\n**CHARACTER FACIAL LIGHTING & EXPOSURE SWATCH (IMAGE ${charLightingStyleImgNum}):**
* Image ${charLightingStyleImgNum} is a canonical scene-lit shot showing the subject's exact facial key-light exposure, highlight roll-off, shadow contrast ratio, and skin-tone Kelvin warmth/coolness in this scene.
* Lock facial skin exposure, highlight brightness, and key/fill warmth to Image ${charLightingStyleImgNum} rather than brightening the face toward the neutral 5600K studio character reference sheet.\n`
      : '';
    const lightingLockSection = realismLightingInfo.lockBlock
      ? `\n${realismLightingInfo.lockBlock}\n`
      : '';
    const envSection = `\n**ENVIRONMENT ARCHITECTURE & INTERIOR FINISHES (STRICT RESURFACING ONLY):**
* ${setArch}Render walls, doors, trim, desks, and flooring strictly consistent with the original surface material family, base color, and darkness shown in the input image (Image 1).
* If walls in Image 1 are smooth painted drywall or plaster, keep them as clean painted surfaces with subtle eggshell/matte sheen; if walls in Image 1 are dark textured concrete, weathered industrial panels, or masonry, preserve that exact dark textured concrete/industrial finish from Image 1 (NEVER replace dark textured concrete walls with bright painted plaster or add unrequested windows).
* Preserve the exact material family and color of doors, desks, and furniture from Image 1 (metal/laminate console desks and steel doors remain metal/laminate with accurate sheen; wooden furniture and trim exhibit natural wood grain with soft varnish).
* Preserve all illuminated monitor screens, digital displays, waveforms, and glowing UI graphics in Image 1 at their exact screen coordinates, colors, and layouts.
* Floors must preserve the exact base color, wood tone/darkness, and surface finish family shown in the input image (Image 1)${intraShotStyleImgNum ? ` and Image ${intraShotStyleImgNum}` : ''}. DO NOT replace a smooth dark reddish-brown or mahogany floor with light oak, bleached wood, or contrasting wide rustic planks.\n`;

    const prompt = `**TASK:**
Process the input image. Identify any computer-rendered, CGI, 3D-modeled, or otherwise artificial content — including human figures, environments, furniture, and props. Photo-realistically upgrade all artificial elements into a single, coherent, real photograph. This is a texture-and-material upgrade ONLY: you are re-surfacing existing geometry while keeping every object and person at the exact coordinates and scale they appear in the input.

**CORE PRINCIPLE — IDENTICAL INVENTORY & SPATIAL FOOTPRINT:**
* The output contains exactly the same objects and people as the input image — the same items, the same count, in the same room positions and scales.
* Every object and person in the output corresponds to an object or person already present in the input image.
* The realism upgrades below describe how to re-render surfaces that already exist. Treat them strictly as surface re-texturing of existing geometry. For example, "dust or scratches" means painting those textures onto surfaces already in the scene, keeping the object count unchanged.
* When uncertain whether something exists in the input image, leave the scene exactly as-is.
${charLockSection}${propUpgradeSection}${framingLockSection}${intraShotStyleSection}${locationStyleSection}${stylePackSection}${charLightingSection}${lightingLockSection}${envSection}
**STRICT PRESERVATION (Maintain 100% Exact Match):**
* **Scene Integrity:** Retain the exact scene layout, composition, spatial relationships, background, lighting direction, shadow placement, camera angle, and lens perspective.
* **Realistic Elements:** Keep any human figures, objects, or surfaces that already appear photographically real exactly as they are, untouched.
* **Target Human Figures:** Retain the exact identity, face shape, body proportions, scale, depth plane, floor footprint, pose, facial expression, gaze direction, hairstyle, and clothing of all individuals. Keep the people count identical.
* **Object Identity:** Retain the exact position, scale, and orientation of every prop, furniture piece, and environmental element. For hero props with attached reference images, upgrade their surface materials, transparency, cut-crystal facets, and design details to match their reference images in-place; for all other set furniture and dressing, retain their original color, material type, and design.

**REALISM UPGRADE SPECIFICATIONS — HUMAN FIGURES (Applicable Only to CGI/3D Targets):**
* **Skin Texture:** Apply realistic human skin with visible pores, fine textures, subtle natural blemishes, realistic subsurface scattering, natural color variations, and slight asymmetry, while keeping the skin clear of any plastic, smooth, or airbrushed appearance.
* **Eyes and Face:** Render highly detailed, believable eyes with natural moisture and reflections, realistic eyelashes, individual eyebrow hairs, and natural lip texture.
* **Hair and Clothing:** Upgrade hair to show individual strands, realistic volume, and soft natural flyaways. Enhance clothing with authentic fabric weave textures, realistic folds, seams, and natural shadow depth.

**REALISM UPGRADE SPECIFICATIONS — ENVIRONMENT, FURNITURE & PROPS (Applicable Only to CGI/3D Targets):**
* **Surface Materials:** Render authentic material properties for every existing surface — subtle natural wood grain, brushed or polished metal with accurate specular highlights, glass with genuine refraction and reflections, fabric weave and pile, stone porosity, plastic with appropriate sheen, and ceramic glaze. Preserve the original color value, darkness, and finish family of floors, walls, and furniture from the input image${intraShotStyleImgNum ? ` (and match Image ${intraShotStyleImgNum}'s exact floor/wall finishes)` : ''} rather than inventing contrasting floor planks or different wood species.
* **Retail/Convenience Store Product Depth:** For shelves that feature product facades rendered from flat texture images, simulate realistic depth within that existing geometry. Render the boundaries of individual items (e.g., the spaces between boxes or bottles) with sharp, defined edges and realistic contact shadows. Apply micro-shadows (ambient occlusion) between items to make them appear individually stocked rather than a flat texture wall, while maintaining the exact placement, orientation, and count of products present in the original input.
* **Exterior Architecture & Vegetation (Applicable Only to Outdoor/Exterior Scenes):** Only if the input scene explicitly contains outdoor buildings or plants, render building facades with accurate masonry, stone texture, and natural environmental weathering, and foliage with organic leaf structure.
* **Wear & Imperfection:** On surfaces that already exist, paint subtle, natural signs of real-world use appropriate to each object — fine scratches, edge wear, dust, fingerprints, smudges, fabric creasing, minor dents, and slight color fading. Keep these strictly as surface textures on existing geometry, so they read as marks on objects rather than as new items, debris, or clutter. Replace factory-perfect geometry with lived-in texture while keeping the object count unchanged. 
* **Lighting & Shadows:** Ground every existing object with physically accurate contact shadows, ambient occlusion in crevices, realistic soft/hard shadow falloff, and natural light bounce and color bleed between adjacent surfaces. Match all reflections and highlights to the established light sources already in the scene.
* **Geometry & Edges:** Soften unnaturally perfect CGI edges with realistic bevels, micro-rounding, and slight irregularities, while keeping the existing proportions and structural detail intact. Refine only the edges of geometry that is already there.
* **Depth & Optics:** Apply photographic depth-of-field, focus falloff, and atmospheric depth consistent with the existing camera angle and lens perspective, so foreground and background integrate naturally.

**STYLE FILTER:**
The final generated image must look like a single, professional, authentic photograph captured with a real camera — featuring tangible textures, consistent physically-based lighting, natural imperfections, and a complete elimination of any CGI, render, wax-figure, doll-like, plastic, or computer-generated aesthetic across *all* elements, not just the people.

**[STRICT REQUIREMENTS]**
* Keep the object inventory of the output exactly matching the input image — same items, same count, same positions.
* Upgrade the realism of existing props, furniture, objects, and environmental details strictly in place, leaving their arrangement intact.
* Keep the people count, character scale, and floor positions identical to the input image, preserving every individual already present.
* Hold the input image's scene layout, composition, and camera fixed.
* Apply the realism upgrade to the input image uniformly so human figures, environment, and props share one consistent photographic lighting and texture treatment.
* Avoid adding any signage, posters, or logos unless they are explicitly part of the input image.

**[VERIFICATION]**
Ask yourself this question: does the final generated image look like a more photorealistic version of the input image or does it look like a different scene with different people?`;

    const stepLabel = stepIndex !== undefined ? ` (step ${stepIndex})` : '';
    let stepAccepted = false;
    let finalResultImage: Buffer | null = null;
    const activeQa = options?.qaGate || this.qaGate;

    const proxyExtraCtx =
      proxyPropsForRef.length > 0
        ? ` HERO PROP 1:1 SILHOUETTE & RESURFACING LOCK: Match attached scale-matched prop reference images strictly at their exact 1:1 bounding boxes (${proxyPropsForRef.map((p, i) => `${p.id}${p.screenSide ? ` on the ${p.screenSide}` : ''}${p.box2d ? ` [x:${Math.round(p.box2d[0] * 100)}%-${Math.round(p.box2d[2] * 100)}%, y:${Math.round(p.box2d[1] * 100)}%-${Math.round(p.box2d[3] * 100)}%, top<=vertical ${Math.round(p.box2d[1] * 100)}%]` : ''} = Image ${1 + charRefs.length + i + 1}${p.prompt ? ` [${p.prompt}]` : ''}`).join('; ')}). Do NOT enlarge props vertically or uncrop bottom-cropped bases/saucers.`
        : '';
    const setMeshExtraCtx =
      existing3DSetProps.length > 0
        ? ` EXISTING 3D SET PROP PRECEDENCE: All tabletop, desk, and room objects in Image 1 are already modeled in the 3D set. Preserve 100% of the exact 3D model geometry, original base color, physical components, illuminated monitor/screen displays and waveforms, silhouette, and placement of all objects in Image 1 and upgrade only their surface materials in-place without replacing or redesigning any 3D object.`
        : '';
    const propExtraContext = `${proxyExtraCtx}${setMeshExtraCtx}`;

    let finalPrompt = prompt;
    if (this.isQwenImage()) {
      const charPreserveLine = hasCharacters
        ? `Preserve existing photorealistic character(s) [${(characterNames || []).join(', ')}] in their exact positions, depth planes, scales, poses, faces, and wardrobes from image_1 — do NOT add, remove, duplicate, or enlarge any people.`
        : `There are 0 humans in image_1 — do NOT add any people or faces.`;
      const propLines: string[] = [];
      proxyPropsForRef.forEach((p, idx) => {
        const refSlot = 1 + effectiveCharRefs.length + idx + 1;
        propLines.push(
          `Resurface prop "${p.id}" in-place to match image_${refSlot} while locking its exact 1:1 scale and position in image_1.`
        );
      });
      if (intraShotStyleImgNum) {
        propLines.push(
          `Match flooring, wall finish, and lighting temperature identically to image_${intraShotStyleImgNum}.`
        );
      }
      if (locationStyleImgNum) {
        propLines.push(
          `Match room lighting Kelvin and material palette to image_${locationStyleImgNum} without copying its framing or adding furniture.`
        );
      }
      if (charLightingStyleImgNum) {
        propLines.push(
          `Match facial key-light exposure and skin-tone warmth to image_${charLightingStyleImgNum} ONLY.`
        );
      }
      const backdropLine =
        (options as any)?.blenderMeta?.camera_backdrop?.has_window === false
          ? ` Keep background walls solid and windowless as in image_1.`
          : '';
      const lightingSummaryLine = realismLightingInfo.compactSummary
        ? ` Lighting & set: ${realismLightingInfo.compactSummary}.`
        : scene?.standing_set_id
          ? ` Set: "${scene.standing_set_id}".`
          : '';
      const closeUpCropLockLine = [
        'CU',
        'ECU',
        'MCU',
        'CLOSE-UP',
        'CLOSE_UP',
        'EXTREME_CLOSE_UP',
        'MEDIUM_CLOSE_UP',
      ].includes(upperShotType)
        ? ` Do NOT zoom out, widen the camera framing, or shrink the subject beyond image_1's tight ${upperShotType} crop — keep image_1's exact out-of-focus background, wall elements, and shallow depth-of-field blur intact.`
        : '';
      const refNotesBlock = propLines.length > 0 ? `\n\n${propLines.join(' ')}` : '';
      finalPrompt = `Upgrade all CGI/3D surfaces in image_1 (walls, wood grain, fabric, metal, glass, skin/hair realism, contact shadows, natural light bounce, subtle wear) into an authentic 35mm live-action photograph.${lightingSummaryLine}

Keep image_1's exact ${upperShotType} camera angle, framing, object count, furniture positions, floor/wall color tones, and lighting direction 100% locked.${closeUpCropLockLine}${backdropLine} ${charPreserveLine}${refNotesBlock}`;
    } else {
      if (this.promptOptimizer) {
        finalPrompt = await this.promptOptimizer.optimizeImagePrompt(prompt, this.imageModel, {
          aspectRatio: options?.aspectRatio,
          resolution: options?.imageSize,
          cinematographyLock: options?.cinematographyLock,
          cameraBackdrop: (options as any)?.blenderMeta?.camera_backdrop,
          ...(realismLightingInfo.summary ? { lighting: realismLightingInfo.summary } : {}),
          extraContext: hasCharacters
            ? isWideOrRoomShot
              ? `Photorealism & material upgrade for a ${upperShotType} wide room shot with characters: ${characterNames?.join(', ')}. LOCKED WIDE CAMERA FRAMING & CHARACTER DEPTH: Preserve exact character scale, floor footprints, and background/midground room positions from Image 1. DO NOT enlarge characters, crop to waist-up, or pull characters forward into the foreground. Upgrade only set/props/lighting.${propExtraContext}`
              : `Photorealism & material upgrade for a ${upperShotType} shot with characters: ${characterNames?.join(', ')}. LOCKED CAMERA FRAMING: ${upperShotType}. DO NOT expand framing to full-body or zoom out to match reference sheets, and DO NOT alter character scale or positions from Image 1. Upgrade only set/props/lighting.${propExtraContext}`
            : proxyExtraCtx || undefined,
        });
      }
      finalPrompt += charBoxLockAppendix;
      finalPrompt += this.buildLockedPropPromptAppendix(matchedProps, charRefs.length);
      const stylizeBackdropLock = this.buildBackdropArchitectureLock((options as any)?.blenderMeta);
      if (stylizeBackdropLock && !finalPrompt.includes('[BACKGROUND_ARCHITECTURE_LOCK]')) {
        finalPrompt += stylizeBackdropLock;
      }
      if (realismLightingInfo.lockBlock && !finalPrompt.includes('[SCENE_LIGHTING_LOCK]')) {
        finalPrompt += `\n\n${realismLightingInfo.lockBlock}`;
      }
      if (realismCharConditions.length > 0 && !finalPrompt.includes('[BEAT BODY DRESSING & CONDITION LOCK')) {
        finalPrompt += `\n\n[BEAT BODY DRESSING & CONDITION LOCK (authoritative over reference sheet default torso/dressing state)]:\n${realismCharConditions.map(line => `- ${line}`).join('\n')}`;
      }
      if (intraShotStyleImgNum) {
        finalPrompt += `\n\n[INTRA-SHOT KEYFRAME SURFACE & FLOORING LOCK (IMAGE ${intraShotStyleImgNum})]:
- Match the exact flooring material, wood species, plank vs. smooth finish, floor color/darkness, and wall paint finish of Image ${intraShotStyleImgNum} (the styled start keyframe of this shot) 100% identically.
- Keep all character and camera positions locked to Image 1.`;
      }
      if (locationStyleImgNum) {
        finalPrompt += `\n\n[MASTER ROOM LIGHTING & PALETTE SWATCH (IMAGE ${locationStyleImgNum})]:
- Use ONLY Image ${locationStyleImgNum}'s place, materials, color palette, and light; completely ignore Image ${locationStyleImgNum}'s camera angle, framing, and composition.
- Match the room lighting Kelvin color temperature, shadow darkness, contrast ratio, and wall/surface finish palette of Image ${locationStyleImgNum} without altering Image 1's framing, character positions, or inventory.`;
      }
      if (stylePackStartImgNum !== undefined && stylePackEndImgNum !== undefined) {
        const refRange = stylePackStartImgNum === stylePackEndImgNum ? `Image ${stylePackStartImgNum}` : `Images ${stylePackStartImgNum}-${stylePackEndImgNum}`;
        finalPrompt += `\n\n[STYLE PACK TEXTURE & GRADE SWATCH (${refRange.toUpperCase()})]:
- Use ONLY ${refRange}'s place, materials, color palette, texture grain, and light; completely ignore its camera angle, subjects, and composition.`;
      }
      if (charLightingStyleImgNum) {
        finalPrompt += `\n\n[CHARACTER FACIAL LIGHTING & EXPOSURE SWATCH (IMAGE ${charLightingStyleImgNum})]:
- Match Image ${charLightingStyleImgNum}'s exact facial key-light exposure, highlight roll-off, shadow contrast ratio, and skin-tone Kelvin warmth/coolness. Do NOT brighten the face toward the 5600K studio character sheet or copy Image ${charLightingStyleImgNum}'s framing/pose.`;
      }
      const verbatimCinematographyLock = options?.cinematographyLock?.trim();
      if (verbatimCinematographyLock && !finalPrompt.includes(verbatimCinematographyLock)) {
        finalPrompt += `\n\n[VERBATIM CINEMATOGRAPHY LOCK]\n${verbatimCinematographyLock}`;
      }
    }

    const realismRefLabels: string[] = [
      ...effectiveCharRefs.map((_, idx) => `canonical character reference sheet for ${characterNames?.[idx] || 'character'} — facial identity & wardrobe ONLY; DO NOT copy studio lighting or wide framing`),
      ...proxyPropsForRef.map(p => `scale-matched prop reference sheet for ${p.id}`),
      ...(intraShotStyleRef ? ['same-camera styled reference frame — match background surface textures, room lighting Kelvin, and exposure'] : []),
      ...(locationStyleRef ? ['Master Location Reference — use ONLY its place, materials, color palette, and lighting; ignore camera angle and composition'] : []),
      ...(charLightingRef ? ['canonical scene character lighting & skin-tone exposure swatch — match facial key/shadow exposure, contrast ratio, and Kelvin color temperature ONLY; DO NOT copy framing or pose'] : []),
      ...stylePackRefs.map((_, idx) => `curated Style Pack reference ${idx + 1} — use ONLY its materials, color grade, texture grain, and lighting; ignore camera angle, subjects, and composition`),
    ];
    const realismEditOptions: ImageProviderOptions = {
      ...options,
      editTaskMode: 'realism_upgrade',
      inputImageLabel: 'image_1 (locked shot frame to upgrade in-place to photorealistic materials and consistent lighting)',
      ...(realismRefLabels.length > 0 ? { referenceLabels: realismRefLabels } : {}),
    };

    while (!stepAccepted) {
      let success = false;
      let attempts = 0;
      let resultImage: Buffer | null = null;
      let currentAttemptPrompt = finalPrompt;

      while (attempts < 2 && !success) {
        attempts++;
        try {
          console.log(
            `[MannequinEditor] Photorealism & Material Upgrade pass${stepLabel}, attempt ${attempts}${matchedProps.length > 0 ? ` [Props: ${matchedProps.map(p => p.id).join(', ')}]` : ''}...`
          );
          const candidate = await this.imageProvider.editMannequin!(
            image,
            allReferenceImages,
            currentAttemptPrompt,
            realismEditOptions
          );
          if (candidate) {
            const hasVisualQa = Boolean(activeQa && options?.qaEnabled !== false && shot);
            const overflowingChars: Array<{ char: any; reasons: string[] }> = [];
            if (Array.isArray(sortedCharacters)) {
              for (const c of sortedCharacters) {
                if (!Array.isArray(c?.box_2d) || c.box_2d.length !== 4) continue;
                const headOverflow = !hasVisualQa
                  ? await this.hasCharacterHeadOverflow(image, candidate, c.box_2d, { mode: 'realism_upgrade' })
                  : false;
                const scaleUnderflow = await this.hasCharacterScaleUnderflow(image, candidate, c.box_2d);
                if (headOverflow || scaleUnderflow) {
                  const reasons: string[] = [];
                  if (headOverflow) reasons.push('headOverflow');
                  if (scaleUnderflow) reasons.push('scaleUnderflow');
                  overflowingChars.push({ char: c, reasons });
                }
              }
            }
            if (overflowingChars.length > 0) {
              const charOverflowDesc = overflowingChars
                .map(
                  ({ char: c, reasons }) =>
                    `${c.character_id} [${reasons.join('+')}] violated locked 2D bounding box scale at vertical ${Math.round(c.box_2d[1] * 100)}% (box: horizontal ${Math.round(c.box_2d[0] * 100)}%-${Math.round(c.box_2d[2] * 100)}%, vertical ${Math.round(c.box_2d[1] * 100)}%-${Math.round(c.box_2d[3] * 100)}%)`
                )
                .join('; ');
              if (attempts < 2) {
                console.warn(
                  `[MannequinEditor] Realism pass character scale check failed on attempt ${attempts}: ${charOverflowDesc}. Retrying with strict character height cap...`
                );
                currentAttemptPrompt = `${finalPrompt}\n\n[CRITICAL CHARACTER SCALE & HEADROOM LOCK CORRECTION]: ${charOverflowDesc}. Do NOT enlarge or shrink characters or stretch their heads upward into open doorway/wall space above their skull top in Image 1.`;
                continue;
              } else {
                console.warn(
                  `[MannequinEditor] Realism pass character scale check failed after 2 attempts (${charOverflowDesc}). Safely preserving input image from previous step.`
                );
                (options as any)?.onRealismReverted?.();
                return image;
              }
            }

            const overflowingProps: ResolvedPropReference[] = [];
            for (const p of matchedProps) {
              if (p.box2d && (await this.hasPropVerticalOverflow(image, candidate, p.box2d))) {
                overflowingProps.push(p);
              }
            }
            if (overflowingProps.length > 0 && attempts < 2) {
              const overflowDesc = overflowingProps
                .map(
                  p =>
                    `${p.id} (${p.screenSide || 'in frame'}) exceeded its top vertical boundary of ${Math.round(p.box2d![1] * 100)}%`
                )
                .join('; ');
              console.warn(
                `[MannequinEditor] Realism pass prop proportion check failed on attempt ${attempts}: ${overflowDesc}. Retrying with strict height cap...`
              );
              currentAttemptPrompt = `${finalPrompt}\n\n[CRITICAL PROP SCALE & HEIGHT LOCK CORRECTION]: ${overflowDesc}. Keep every prop strictly inside its exact 1:1 bounding box from Image 1 (${overflowingProps.map(p => `${p.id}: horizontal ${Math.round(p.box2d![0] * 100)}%-${Math.round(p.box2d![2] * 100)}%, vertical ${Math.round(p.box2d![1] * 100)}%-${Math.round(p.box2d![3] * 100)}%`).join('; ')}). Do NOT stretch prop necks or candle flames above the horizontal wall molding line, and keep bottom-cropped bases/saucers cropped at the bottom frame edge.`;
              continue;
            }

            const realismIdPass = (options as any)?.idPassBuffer as Buffer | undefined;
            const matchedAnchorCharEntry = realismCharLightingAnchor?.characterId && Array.isArray(sortedCharacters)
              ? sortedCharacters.find(
                  (c: any) => String(c?.character_id || '').trim().toUpperCase() === realismCharLightingAnchor.characterId!.toUpperCase()
                )
              : undefined;
            const targetAnchorColor = matchedAnchorCharEntry?.mannequin_color || sortedCharacters?.[0]?.mannequin_color;
            if (attempts < 2 && realismCharLightingAnchor && realismIdPass) {
              const disc = await measureLightingDiscrepancy(candidate, realismCharLightingAnchor, {
                targetBeauty: (options as any)?.beautyImage || image,
                targetIdPass: realismIdPass,
                targetMannequinColor: targetAnchorColor,
              });
              if (
                disc.hasComparableFace &&
                (Math.abs(disc.faceMeanDeltaL) > 12.0 ||
                  Math.abs(disc.faceP80DeltaL) > 14.0 ||
                  disc.faceChromaDelta > 9.5)
              ) {
                const tooBright = disc.faceMeanDeltaL > 0 || disc.faceP80DeltaL > 14.0;
                const swatchRefLabel = charLightingStyleImgNum ? ` (Image ${charLightingStyleImgNum})` : '';
                const lightingRepair = tooBright
                  ? `Pass 2 over-brightened the character's facial skin/highlights compared to the canonical scene lighting anchor${swatchRefLabel}; darken facial highlight/midtone exposure and preserve low-key scene shadow contrast matching Image 1 and the canonical lighting baseline`
                  : `Pass 2 under-exposed/shifted the character's facial lighting; match the exact facial key-light exposure and skin warmth/coolness of the canonical lighting anchor${swatchRefLabel}`;
                console.warn(
                  `[MannequinEditor] Realism pass facial lighting drifted (ΔmeanL=${disc.faceMeanDeltaL.toFixed(1)}, Δp80L=${disc.faceP80DeltaL.toFixed(1)}, Δchroma=${disc.faceChromaDelta.toFixed(1)}) on attempt ${attempts}; retrying...`
                );
                currentAttemptPrompt = `${finalPrompt}\n\n[CRITICAL FACIAL EXPOSURE & LIGHTING LOCK CORRECTION]: ${lightingRepair}.`;
                continue;
              }
            }

            // Run Visual QA Gate on realism result against ground-truth beautyImage (or image fallback) if available
            if (activeQa && options?.qaEnabled !== false && shot) {
              const seqFromOpts = (options as any)?.sequence;
              const expectedChars = sortedCharacters && sortedCharacters.length > 0
                ? sortedCharacters.map((c: any) => {
                    const cBible = scene?.scene_bible?.cast?.find((x: any) => x.id === c.character_id);
                    const cSeq = seqFromOpts?.characters?.find((x: any) => x.id === c.character_id);
                    const cWorld = this.findBeatActorState(realismBeatWorldState, c.character_id);
                    const cPropsHeld = this.filterUnmodeledHeldProps(
                      Array.isArray(cWorld?.props_held) ? cWorld.props_held : [],
                      shot,
                      matchedProps,
                      cWorld?.action
                    );
                    return {
                      id: c.character_id,
                      screenSide: c.screen_side,
                      wardrobe:
                        this.normalizeHeadphoneWardrobe(
                          cBible?.wardrobe ||
                            (cSeq as any)?.wardrobe ||
                            this.extractWardrobeFromDnaPrompt(cSeq?.dna_prompt),
                          cSeq?.dna_prompt
                        ) || undefined,
                      propsHeld: cPropsHeld.length > 0 ? cPropsHeld : undefined,
                      condition: this.getEffectiveEntryCondition(realismBeatWorldState, c.character_id, c),
                      posture: c.posture,
                      facingDirection: (c as any)._computedFacingDesc || c.facing_direction,
                      box2d: Array.isArray(c.box_2d) && c.box_2d.length === 4 ? c.box_2d : undefined,
                    };
                  })
                : (characterNames || []).map(name => ({
                    id: name,
                    condition: this.getEffectiveEntryCondition(realismBeatWorldState, name),
                  }));
              const qaReport = await activeQa.inspectFinalShot(candidate, {
                shotId: shot.shot_id || (shot as any).id || 'shot',
                expectedCharacters: expectedChars,
                expectedProps: matchedProps.map(p => ({
                  id: p.id,
                  screenSide: p.screenSide,
                  box2d: p.box2d,
                  referenceImage: p.isExisting3DSetProp || p.buffer.length === 0 ? undefined : p.buffer,
                  isExisting3DSetProp: p.isExisting3DSetProp,
                })),
                characterSheets: (options as any)?.characterSheetsMap,
                cameraFraming: shotType,
                visualDetails: shot.visual_details,
                ...(rawQaCharLightingRef ? { referenceImage: rawQaCharLightingRef } : {}),
                inputBeautyImage: (options as any)?.beautyImage || image,
              });

              if (!qaReport.passed) {
                console.warn(
                  `[VisualQAGate] Realism pass candidate failed QA on attempt ${attempts}: ${qaReport.defects.join(', ')}`
                );
                if (attempts < 2) {
                  const sanitizedDefects = qaReport.defects.map((d: string) => sanitizeQaFeedbackForEditPrompt(d));
                  const sanitizedDelta = qaReport.repairPromptDelta
                    ? sanitizeQaFeedbackForEditPrompt(qaReport.repairPromptDelta)
                    : '';
                  currentAttemptPrompt = `${finalPrompt}\n\n[CRITICAL CORRECTION FROM PREVIOUS ATTEMPT]: Fix defect(s): ${sanitizedDefects.join('. ')}.${sanitizedDelta ? ` ${sanitizedDelta}` : ''} Preserve the exact character scale, floor footprint, depth plane, and left/right positions from Image 1. Do NOT enlarge background characters or move them into the foreground.`;
                  continue;
                } else {
                  console.warn(
                    `[MannequinEditor] Realism pass failed QA after 2 attempts (${qaReport.defects.join('; ')}). Safely preserving input image from previous step.`
                  );
                  (options as any)?.onRealismReverted?.();
                  return image;
                }
              }
            }

            resultImage = candidate;
            success = true;
          } else {
            console.warn(`[MannequinEditor] Realism refinement returned empty result on attempt ${attempts}.`);
          }
        } catch (error) {
          console.error(`[MannequinEditor] Realism refinement failed on attempt ${attempts}:`, error);
        }
      }

      if (success && resultImage) {
        let filePath = '';
        if (options?.outputDir) {
          try {
            await fs.mkdir(options.outputDir, { recursive: true });
            const customOutputFilename = (options as any)?.outputFilename
              ? String((options as any).outputFilename).trim()
              : '';
            const filename = stepIndex !== undefined
              ? `step_${stepIndex}_realism_refinement.png`
              : (customOutputFilename || `location_ref_realistic.png`);
            filePath = path.join(options.outputDir, filename);
            await fs.writeFile(filePath, resultImage);
            console.log(`[MannequinEditor] Saved realism refinement image to ${filePath}`);
          } catch (fsError) {
            console.error(`[MannequinEditor] Failed to save realism refinement image:`, fsError);
          }
        }

        const reviewFilename = (options as any)?.outputFilename || 'location_ref_realistic.png';
        const decision = await this.reviewStep(
          stepIndex ?? 1,
          stepIndex !== undefined ? `Photorealism & Material Upgrade Pass (Step ${stepIndex})` : `Master Location Reference Refinement (${reviewFilename})`,
          filePath,
          resultImage,
          options
        );

        if (decision === 'retry') {
          console.log(`[MannequinEditor] Retrying Photorealism & Material Upgrade pass${stepLabel}...`);
          continue;
        }
        if (decision === 'abort') {
          throw new Error(`Styling aborted by user at Photorealism & Material Upgrade pass.`);
        }

        finalResultImage = resultImage;
        stepAccepted = true;
      } else {
        console.warn(`[MannequinEditor] Realism refinement failed after ${attempts} attempts. Keeping previous result.`);
        (options as any)?.onRealismReverted?.();
        return image;
      }
    }

    return finalResultImage;
  }

  /**
   * Extracts a character's wardrobe description from their DNA prompt string
   * when an explicit `wardrobe` field is not present.
   */
  public extractWardrobeFromDnaPrompt(dnaPrompt?: string): string | undefined {
    const dnaStr = dnaPrompt ? String(dnaPrompt).trim() : '';
    if (!dnaStr) return undefined;

    const wearingMatches = Array.from(
      dnaStr.matchAll(/\b(?:wearing|wears|dressed in|clad in)\s+([^.;\n]+)/gi)
    );
    const wearingClause =
      wearingMatches.length > 0
        ? wearingMatches[wearingMatches.length - 1][1].trim().replace(/\.$/, '')
        : '';

    const dotCommaParts = dnaStr.split(/\.\s*,\s*/);
    const trailingWardrobe =
      dotCommaParts.length > 1
        ? dotCommaParts.slice(1).join(', ').trim().replace(/\.$/, '')
        : '';

    if (trailingWardrobe && wearingClause) {
      const wearingHasHeadset = /\b(?:headphones?|headset)\b/i.test(wearingClause);
      const trailingHasHeadset = /\b(?:headphones?|headset)\b/i.test(trailingWardrobe);
      return wearingHasHeadset && trailingHasHeadset
        ? trailingWardrobe
        : `${trailingWardrobe}, ${wearingClause}`;
    }
    if (trailingWardrobe) return trailingWardrobe;
    if (wearingClause) return wearingClause;
    return undefined;
  }

  /**
   * Normalizes contradictory or slash-ambiguous headphone/headset placement
   * (e.g. "over one ear" + "around neck/ear") so intra-shot keyframes never oscillate
   * between headphones on the head vs around the neck.
   */
  public normalizeHeadphoneWardrobe(wardrobe?: string, dnaPrompt?: string): string | undefined {
    const trimmed = wardrobe ? String(wardrobe).trim().replace(/\.$/, '') : '';
    if (!trimmed) return undefined;
    const combinedHeadgearContext = `${dnaPrompt || ''} ${trimmed}`;
    if (
      /\b(?:headphones?|headset)\b/i.test(combinedHeadgearContext) &&
      (/\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck\s*\/\s*ears?\b/i.test(combinedHeadgearContext) ||
        (/\b(?:over\s+(?:one\s+|both\s+|her\s+|his\s+|their\s+|the\s+)?ears?|on\s+(?:her\s+|his\s+|their\s+|the\s+)?head)\b/i.test(
          combinedHeadgearContext
        ) &&
          /\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck\b/i.test(combinedHeadgearContext)))
    ) {
      return trimmed.replace(
        /\baround\s+(?:her\s+|his\s+|their\s+|the\s+)?neck(?:\s*\/\s*ears?)?\b/gi,
        'worn on head over ears'
      );
    }
    return trimmed;
  }

  /**
   * Alias for refineRealism for backward compatibility.
   */
  private async refineHumanRealism(
    image: Buffer,
    stepIndex: number,
    options?: ImageProviderOptions
  ): Promise<Buffer | null> {
    return this.refineRealism(image, options, stepIndex);
  }
}
