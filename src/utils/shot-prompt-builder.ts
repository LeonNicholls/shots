/**
 * shot-prompt-builder.ts
 * ======================
 *
 * Builds image generation prompts using a strict source-image-first hierarchy.
 *
 * When a Blender blockout (beauty image) is available, the prompt treats it as
 * the PRIMARY SOURCE IMAGE to transform — not just a reference among many. All
 * other inputs (character sheets, wall anchors, text instructions) are
 * subordinate to the blockout's spatial authority.
 *
 * Section ordering (highest authority first):
 *   1. [PRIMARY SOURCE IMAGE]      — Blockout = base image to transform
 *   2. [REFERENCE IMAGE ROLES]     — Character/wall refs with scope limits
 *   3. [CAMERA LOCK]               — Blockout overrides ALL text for layout
 *   4. [PLACEHOLDER REPLACEMENT]   — Only replace what exists in blockout
 *   5. [CHARACTER PLACEMENT MAP]   — Per-mannequin replacement instructions
 *   6. [PROPS]                     — Only listed props, only if visible
 *   7. [HANDS AND ACTIONS]         — Preserve blockout poses
 *   8. [STYLE AND RENDERING]       — Visual quality directives
 *   9. [NEGATIVE CONSTRAINTS]      — Explicit prohibition list
 *  10. [FINAL CHECK BEFORE OUTPUT] — Pre-output verification checklist
 */

import { PromptSanitizer } from './prompt-sanitizer';

/** Blender metadata for a character visible in the camera frame. */
export interface CharacterInFrame {
  character_id: string;
  actor_role: string;
  role_in_shot: string;
  screen_side: string;
  facing_camera: boolean;
  facing_direction?: string;
  mannequin_color?: string;
}

/** Data required to build a shot prompt. */
export interface ShotPromptContext {
  /** The shot being rendered. */
  shot: {
    shot_id: string;
    visual_details: string;
    camera: {
      shot_type: string;
      focal_length_mm?: number;
      aperture?: string;
      camera_movement?: string;
      yaw_angle_degrees?: number;
    };
    dialogue?: {
      speaker_id?: string;
      text?: string;
    };
    derived?: {
      subject_screen_direction?: string;
      eyeline?: string;
      subject_facing?: string;
    };
    blocking_anchor?: string;
    subject?: string;
  };

  /** Scene-level data (bible, relational blocking, etc.). */
  scene: {
    scene_id: string;
    location_id: string;
    situational_setup: string;
    scene_bible?: {
      loc_tag: string;
      cast: Array<{
        id: string;
        wardrobe?: string;
        posture?: string;
        position_m?: number[];
        prop?: string;
      }>;
      wall_anchors: Record<string, string[]>;
      lighting?: {
        key_direction: string;
        key_kelvin: number;
        fill_kelvin: number;
        contrast_ratio: string;
        palette: string;
        film_emulation: string;
      };
      standing_set_id?: string;
      set_id?: string;
    };
    relational_blocking?: any;
    shots: any[];
  };

  /** Movie-level metadata. */
  sequence: {
    movie_id: string;
    metadata: { title: string; global_style?: string };
    characters: Array<{ id: string; dna_prompt?: string; wardrobe?: string }>;
    props?: Array<{ id: string; prompt?: string }>;
    locations: Array<{ id: string; location_prompt?: string }>;
  };

  /** Image label mapping (e.g. "CHARACTER_JUDGE" → "image 1"). */
  mapping: Map<string, string>;

  /** Textual descriptions for each attached image. */
  imageDescriptions: string[];

  /** Blender shot metadata (from metadata.json). */
  blenderMeta: {
    camera_type?: string;
    camera_use_for?: string[];
    camera?: string;
    characters_in_frame?: CharacterInFrame[];
    furniture_in_frame?: Array<{ id: string; screen_side: string }>;
    slots?: Record<string, any>;
    standing_set_id?: string;
    standing_set_meta?: { set_id?: string };
    background_anchor_paths?: Record<string, any>;
  } | null;

  /** Whether a Blender beauty image is available. */
  hasBlenderBeauty: boolean;

  /** The image label for the blockout (e.g. "image 6"). */
  blenderLabel: string;

  /** Whether this is a courtroom scene. */
  isCourtroomScene: boolean;

  /** Human-readable camera type description (e.g. "Medium Close-Up (MCU)"). */
  cameraTypeDesc: string;

  /** Focus target text (e.g. " focusing on Eleanor Vance"). */
  focusTarget: string;

  /** Shot type description from reference data. */
  shotTypeDescription: string | null;



  /** Background perspective instruction text. */
  backgroundPerspective: string;

  /** Standing set prompt block. */
  standingSetBlock: string;

  /** Derived eyeline directives. */
  derivedEyelines: string;

  /** Character identity resolver function. */
  resolveCharacterId: (id: string) => string;
}

/**
 * Builds image prompts using a strict source-image-first hierarchy.
 *
 * When a Blender blockout exists, the prompt is structured as a constrained
 * image transformation task ("convert this blockout into a photorealistic
 * frame") rather than a scene composition task.
 */
export class ShotPromptBuilder {

  /**
   * Builds the full prompt for a shot that has a Blender blockout.
   * Returns the assembled prompt string with strict section ordering.
   */
  static buildBlockoutPrompt(ctx: ShotPromptContext): string {
    const sections: string[] = [];
    const hasCharacters = !!(ctx.scene.scene_bible?.cast?.length);
    const charactersInFrame = ctx.blenderMeta?.characters_in_frame ?? [];

    // Determine identity ref count and apply demotion if >4
    const identityRefCount = ctx.imageDescriptions.filter(
      d => d.includes('Reference sheet for character')
    ).length;
    const { descriptions: finalDescriptions, demotedIds } =
      PromptSanitizer.demoteCharacterRefs(
        ctx.imageDescriptions,
        ctx.mapping,
        charactersInFrame,
        ctx.resolveCharacterId
      );

    // === Section 1: PRIMARY SOURCE IMAGE ===
    sections.push(this.buildPrimarySourceSection(ctx));

    // === Section 2: REFERENCE IMAGE ROLES ===
    sections.push(this.buildReferenceRolesSection(
      finalDescriptions, demotedIds, ctx.blenderLabel
    ));

    // === Section 3: CAMERA LOCK ===
    sections.push(this.buildCameraLockSection(ctx));

    // === Section 4: PLACEHOLDER REPLACEMENT RULE ===
    sections.push(this.buildPlaceholderReplacementSection(ctx, hasCharacters));

    // === Section 5: CHARACTER PLACEMENT MAP ===
    if (hasCharacters && charactersInFrame.length > 0) {
      const charSection = this.buildCharacterPlacementSection(
        ctx, charactersInFrame, demotedIds
      );
      if (charSection) sections.push(charSection);
    }

    // === Section 6: HANDS AND ACTIONS ===
    sections.push(this.buildHandsAndActionsSection(ctx));

    // === Section 8: SHOT DELTA (sanitized) ===
    sections.push(this.buildShotDeltaSection(ctx, hasCharacters));

    // === Section 9: STYLE AND RENDERING ===
    sections.push(this.buildStyleSection(ctx));

    // === Section 10: NEGATIVE CONSTRAINTS ===
    sections.push(this.buildNegativeConstraintsSection(hasCharacters));

    // === Section 11: FINAL CHECK BEFORE OUTPUT ===
    sections.push(this.buildFinalCheckSection(hasCharacters));

    // Apply sanitizer to the fully assembled prompt
    const assembled = sections.join('\n\n');
    return PromptSanitizer.sanitize(assembled, identityRefCount);
  }

  // ---- Section Builders ----

  private static buildPrimarySourceSection(ctx: ShotPromptContext): string {
    return `[PRIMARY SOURCE IMAGE]
${ctx.blenderLabel} is the PRIMARY SOURCE IMAGE and must be treated as the base image to transform.

Task: Convert ${ctx.blenderLabel} from a 3D blockout into a high-fidelity 16:9 cinematic photorealistic production frame.

The final image must preserve the camera view from ${ctx.blenderLabel} exactly:
- same camera position
- same lens perspective
- same horizon line
- same vanishing points
- same crop
- same screen-space position of every visible mannequin
- same screen-space position of every visible prop and furniture block
- same scale relationships
- same occlusion relationships
- same amount of floor, walls, furniture, and background visible

Do not alter the shot composition.
Do not choose a better cinematic angle.
Do not widen, tighten, tilt, dolly, pan, boom, or rotate the camera.
Do not move any subject to improve framing.
Do not add new people or props.`;
  }

  private static buildReferenceRolesSection(
    descriptions: string[],
    demotedIds: Set<string>,
    blenderLabel: string
  ): string {
    const lines: string[] = ['[REFERENCE IMAGE ROLES]'];

    for (const desc of descriptions) {
      lines.push(desc);
    }

    lines.push('');
    lines.push(`${blenderLabel}: PRIMARY SOURCE IMAGE (3D blockout to transform). Overrides all other images and all text for camera angle, perspective, composition, object placement, subject placement, scale, crop, and visibility.`);

    return lines.join('\n');
  }

  private static buildCameraLockSection(ctx: ShotPromptContext): string {
    return `[CAMERA LOCK]
${ctx.blenderLabel} overrides all other images and all text instructions for:
camera angle, perspective, composition, object placement, subject placement, scale, crop, and visibility.

If any instruction conflicts with ${ctx.blenderLabel}, follow ${ctx.blenderLabel}.

This shot is a ${ctx.cameraTypeDesc}${ctx.focusTarget}.${ctx.shotTypeDescription ? ` (${ctx.shotTypeDescription})` : ''}`;
  }

  private static buildPlaceholderReplacementSection(
    ctx: ShotPromptContext,
    hasCharacters: boolean
  ): string {
    const lines: string[] = ['[PLACEHOLDER REPLACEMENT RULE]',
      `Only replace visible placeholders that already exist in ${ctx.blenderLabel}.`,
      ''
    ];

    if (hasCharacters) {
      if (ctx.isCourtroomScene) {
        lines.push(
          `Mannequin placeholders representing named characters become real human characters using the character reference sheets.`,
          `Mannequin placeholders in the jury box and gallery pews are anonymous background extras. Style them as photorealistic people in appropriate formal courtroom attire, maintaining their exact positions, poses, and scale from ${ctx.blenderLabel}.`
        );
      } else {
        lines.push(
          `Mannequin placeholders become real human characters using the character reference sheets.`
        );
      }
    }

    lines.push(
      `Blocky furniture placeholders become photorealistic furniture.`,
      `The replacement must occupy the same silhouette footprint, pose, size, depth position, and screen position as the placeholder.`,
      '',
      `Do not add spectators unless spectators are already represented by placeholders in ${ctx.blenderLabel}.`,
      `Do not add background people.`,
      `Do not duplicate any character.`
    );

    return lines.join('\n');
  }

  private static buildCharacterPlacementSection(
    ctx: ShotPromptContext,
    charactersInFrame: CharacterInFrame[],
    demotedIds: Set<string>
  ): string | null {
    if (charactersInFrame.length === 0) return null;

    const lines: string[] = [
      '[CHARACTER PLACEMENT MAP]',
      'Replace each visible colored human figure placeholder with the corresponding character. Match each character to their exact screen position:'
    ];

    const inFrameIds = new Set<string>();
    const offScreenIds: string[] = [];

    for (const entry of charactersInFrame) {
      const resolvedId = ctx.resolveCharacterId(entry.character_id);
      inFrameIds.add(entry.character_id);
      inFrameIds.add(resolvedId);

      const charLabel = ctx.mapping.get(`CHARACTER_${entry.character_id}`) ||
        ctx.mapping.get(`CHARACTER_${resolvedId}`) ||
        `character reference ${resolvedId}`;

      let wardrobe = 'Standard';
      if (ctx.scene.scene_bible) {
        const castMember = ctx.scene.scene_bible.cast.find(
          (c) => c.id === entry.character_id || c.id === resolvedId
        );
        if (castMember?.wardrobe) {
          wardrobe = castMember.wardrobe.trim().replace(/\.$/, '');
        }
      }

      const facingDesc = entry.facing_camera ? 'facing camera' : 'back to camera';
      const roleDesc = entry.role_in_shot === 'ots_foreground'
        ? 'foreground shoulder, out of focus'
        : entry.role_in_shot === 'ensemble'
          ? 'visible in scene'
          : 'subject, in focus';

      const isDemoted = demotedIds.has(entry.character_id) || demotedIds.has(resolvedId);
      const refNote = isDemoted
        ? `Because ${resolvedId} is back-to-camera, prioritize wardrobe, posture, and silhouette over face detail.`
        : '';

      const colorRef = entry.mannequin_color ? ` (${entry.mannequin_color.toUpperCase()} human figure in the reference)` : '';

      lines.push(
        `- ${(entry.screen_side || 'center').toUpperCase()} side of frame (${roleDesc}, ${facingDesc}): ` +
        `${resolvedId}${colorRef}. Use ${charLabel}. Wardrobe: ${wardrobe}.` +
        (refNote ? ` ${refNote}` : '')
      );
    }

    // OFF-SCREEN characters
    if (ctx.scene.scene_bible?.cast) {
      for (const castMember of ctx.scene.scene_bible.cast) {
        const resolvedCastId = ctx.resolveCharacterId(castMember.id);
        if (!inFrameIds.has(castMember.id) && !inFrameIds.has(resolvedCastId)) {
          offScreenIds.push(resolvedCastId);
        }
      }
    }

    // Eyeline directive for tight shots
    const tightShotTypes = ['CU', 'MCU', 'ECU'];
    const cameraType = ctx.blenderMeta?.camera_type || '';
    const isTightShot = tightShotTypes.includes(cameraType);
    const visibleFacing = charactersInFrame.filter(
      c => c.facing_camera && c.role_in_shot === 'subject'
    );
    if (isTightShot && visibleFacing.length === 1 && offScreenIds.length > 0) {
      const gazeKeywords = /\b(look(?:s|ing)?\s+(?:down|away|up|at\s+\w+)|eyes?\s+(?:downcast|downward|closed|averted)|gaze[sd]?\s+(?:down|away|up)|staring\s+(?:at|down|away)|glances?\s+(?:down|away|up))/i;
      const hasExplicitGaze = gazeKeywords.test(ctx.shot.visual_details);
      if (!hasExplicitGaze) {
        const subjectResolvedId = ctx.resolveCharacterId(visibleFacing[0].character_id);
        lines.push('');
        lines.push(`[EYELINE DIRECTION]`);
        lines.push(
          `${subjectResolvedId} must look directly towards the camera lens (at the off-screen ${offScreenIds.join('/')} sitting across from them). ` +
          `Maintain steady, deliberate eye contact with the camera throughout the shot.`
        );
      }
    }

    return lines.join('\n');
  }



  private static buildHandsAndActionsSection(ctx: ShotPromptContext): string {
    return `[HANDS AND ACTIONS]
Preserve the poses from ${ctx.blenderLabel}.
Do not invent large gestures.
Characters should have their hands resting naturally and EMPTY unless the [SHOT_DELTA] explicitly describes them holding an item or performing a specific hand action.
Do not make them hold props just because the props are mentioned in the scene setup.
Characters must NOT touch, take off, adjust, or put on any glasses, hats, or other accessories they are wearing; if they wear glasses, they must keep them on and untouched throughout the shot.`;
  }

  private static buildShotDeltaSection(
    ctx: ShotPromptContext,
    hasCharacters: boolean
  ): string {
    // Sanitize visual_details to remove crowd contradictions
    const sanitizedDetails = PromptSanitizer.sanitizeShotDelta(ctx.shot.visual_details);

    const lines: string[] = [`[SHOT_DELTA] ${sanitizedDetails}`];

    if (ctx.derivedEyelines) {
      lines.push(ctx.derivedEyelines);
    }

    return lines.join('\n');
  }

  private static buildStyleSection(ctx: ShotPromptContext): string {
    const lines: string[] = ['[STYLE AND RENDERING]'];
    lines.push('Photorealistic cinematic production still.');
    lines.push('16:9 widescreen.');
    lines.push('High-fidelity realistic humans.');

    if (ctx.scene.scene_bible?.lighting) {
      const l = ctx.scene.scene_bible.lighting;
      lines.push(`Key light: ${l.key_direction}, ${l.key_kelvin}K.`);
      lines.push(`Fill: ${l.fill_kelvin}K.`);
      lines.push(`Contrast: ${l.contrast_ratio}.`);
      lines.push(`Palette: ${l.palette}.`);
      lines.push(`Film: ${l.film_emulation}.`);
    }

    lines.push('Natural skin texture, realistic fabric folds, realistic wood grain.');
    lines.push('No Text.');

    return lines.join('\n');
  }

  private static buildNegativeConstraintsSection(hasCharacters: boolean): string {
    const constraints = [
      'No camera movement.',
      'No new camera angle.',
      'No alternate composition.',
      'No extra humans.',
      'No duplicate characters.',
      'No changed blocking.',
      'No shifted desks.',
      'No added props.',
      'No changed crop.',
      'No altered vanishing point.',
      'No expanded layout.',
      'No decorative clutter not present in the blockout.'
    ];

    return `[NEGATIVE CONSTRAINTS]\n${constraints.join('\n')}`;
  }

  private static buildFinalCheckSection(hasCharacters: boolean): string {
    const checks: string[] = [
      `1. Does the output match the blockout's camera angle and crop?`,
      `2. Are all characters in the exact same screen positions as the colored human figures?`,
      `3. Are furniture and desks in the same positions as the blockout?`,
    ];

    if (hasCharacters) {
      checks.push(`4. Are there exactly the right number of named characters and no extra people?`);
      checks.push(`5. Did wall/material references influence materials only, not camera or layout?`);
    }

    return `[FINAL CHECK BEFORE OUTPUT]\nBefore generating the final image, prioritize this checklist:\n${checks.join('\n')}`;
  }
}
