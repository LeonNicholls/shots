/**
 * prompt-sanitizer.ts
 * ===================
 *
 * Lightweight post-processing utility that scans an assembled image prompt
 * for known contradiction patterns before sending it to Gemini.
 *
 * Catches:
 *  1. Crowd contradictions ("packed gallery" + "DO NOT add extra people")
 *  2. Camera recomposition language that fights the blockout authority
 *  3. Excessive character identity references (>4 triggers a warning)
 */

/** Record of a single sanitization applied to the prompt. */
interface SanitizationEntry {
  rule: string;
  original: string;
  replacement: string;
}

export class PromptSanitizer {
  /**
   * Scans and fixes known contradiction patterns in an assembled prompt.
   *
   * @param prompt          The fully assembled image prompt text.
   * @param identityRefCount Number of character images labeled as full identity refs.
   * @returns The sanitized prompt text.
   */
  static sanitize(prompt: string, identityRefCount: number = 0): string {
    const log: SanitizationEntry[] = [];
    let result = prompt;

    // --- Rule 1: Crowd / spectator contradictions ---
    // If the prompt both describes a crowd AND forbids extra people,
    // soften the crowd language to defer to blockout mannequins.
    const crowdPatterns = [
      /tightly packed with spectators/gi,
      /packed with spectators/gi,
      /crowded gallery/gi,
      /gallery is full/gi,
      /filled with onlookers/gi,
      /packed courtroom/gi,
      /audience fills? the/gi,
      /spectators fill/gi,
    ];

    const hasNoExtraPeople = /DO NOT add any extra human characters/i.test(result) ||
                             /DO NOT add.*extra.*people/i.test(result);

    if (hasNoExtraPeople) {
      for (const pattern of crowdPatterns) {
        const match = result.match(pattern);
        if (match) {
          const original = match[0];
          const replacement = 'the gallery contains people only where mannequin placeholders exist in the blockout';
          result = result.replace(pattern, replacement);
          log.push({ rule: 'crowd-contradiction', original, replacement });
        }
      }
    }

    // --- Rule 2: Camera recomposition language ---
    // These phrases give the model permission to override the blockout's camera.
    const recompPatterns: Array<{ pattern: RegExp; replacement: string }> = [
      {
        pattern: /choose (?:the |a )?(?:best|better|optimal|ideal) (?:angle|composition|framing)/gi,
        replacement: '',
      },
      {
        pattern: /(?:feel free to |you may )(?:adjust|change|improve|optimize) the (?:framing|angle|composition)/gi,
        replacement: '',
      },
      {
        pattern: /recompose the shot/gi,
        replacement: '',
      },
    ];

    for (const { pattern, replacement } of recompPatterns) {
      const match = result.match(pattern);
      if (match) {
        result = result.replace(pattern, replacement);
        log.push({ rule: 'camera-recomp', original: match[0], replacement });
      }
    }

    // --- Rule 3: Excessive character identity references ---
    if (identityRefCount > 4) {
      console.warn(
        `⚠️ [prompt-sanitizer] ${identityRefCount} character identity references ` +
        `detected (Gemini supports ~4 for strong consistency). ` +
        `Back-to-camera characters have been automatically demoted to wardrobe-only references.`
      );
      log.push({
        rule: 'identity-ref-count',
        original: `${identityRefCount} identity refs`,
        replacement: 'auto-demotion applied for back-to-camera characters',
      });
    }

    // --- Log sanitizations ---
    if (log.length > 0) {
      console.log(`🧹 [prompt-sanitizer] Applied ${log.length} sanitization(s):`);
      for (const entry of log) {
        if (entry.original !== entry.replacement) {
          console.log(`   [${entry.rule}] "${entry.original}" → "${entry.replacement}"`);
        } else {
          console.log(`   [${entry.rule}] ${entry.replacement}`);
        }
      }
    }

    return result;
  }

  /**
   * Sanitizes character DNA descriptions for turnaround reference sheet generation by removing
   * transient emotions, facial expressions, and specific non-standing postures.
   */
  static sanitizeCharacterDna(prompt: string): string {
    let result = prompt;

    // 1. Remove non-standing postures and environmental/location/prop attachments
    const posturePatterns = [
      /\b(?:standing|sitting|seated|lying down|lying|kneeling|crouching|slumped|leaning back|leaning|walking|running|stepping)(?:\s+(?:in|on|at|under|next to|near|by|beside|against|front of|behind)\s+[^,.]*)?/gi,
      /\b(?:next to|near|by|beside|against)\s+(?:a|an|the)\s+[^,.]*/gi,
      /\bin a (?:sitting|seated|kneeling|crouching|slumped) (?:position|pose)\b/gi,
      /\bin bed\b/gi
    ];
    for (const p of posturePatterns) {
      result = result.replace(p, '');
    }

    // 2. Remove facial expressions, emotional clauses, eye states, and transient physical reactions
    const expressionPatterns = [
      /,?\s*(?:with\s+)?(?:a|an)?\s*(?:(?:nervous|guilty|defensive|cold|sharp|angry|scared|sad|anxious|tearful|determined|tense|shocked|surprised|fearful|panicked)\s*(?:,\s*(?:and\s+)?|\s+and\s+|\s+))+(?:expression|look|demeanor|posture|gaze|countenance)\b[^,.]*/gi,
      /\b(?:anxious|fearful|panicked|terrified|shocked|surprised|scared|worried|frightened|nervous|guilty|defensive|cold|sharp|angry|sad|tearful|determined|tense|crying|weeping|smiling|frowning|smirking|gasping|flinching|puzzled|confused|distressed|furious|hysterical)\s+(?:expression|look|demeanor|countenance|gaze|state)\b[^,.]*/gi,
      /,?\s*expression is [^,.]*/gi,
      /\b(?:wide,?\s+)?(?:fearful|panicked|terrified|shocked|surprised|scared|worried|frightened|anxious|crying|watery|tearful|swollen|red|pleading|desperate)\s+eyes\b/gi,
      /\bwide\s+eyes\b/gi,
      /,?\s*eyes (?:are )?(?:slightly |wide |very )?(?:red|watery|tearful|swollen|fearful|wide|panicked|shocked|anxious)[^,.]*/gi,
      /\b(?:trembling|shaking|clenched|fidgeting|sweaty|wringing)\s+hands\b/gi,
      /,?\s*visibly (?:tense|anxious|defensive|guilty|flinching|trembling|shaking|upset|distressed)[^,.]*/gi,
      /,?\s*flinching under pressure[^,.]*/gi,
      /\b(?:crying|flinching|frowning|smirking|gasping|weeping|shivering|trembling)\b/gi
    ];
    for (const p of expressionPatterns) {
      result = result.replace(p, '');
    }

    // 3. Clean up formatting, stray connectors, double spaces, and trailing punctuation
    result = result
      .replace(/\s{2,}/g, ' ')
      .replace(/,\s*,/g, ',')
      .replace(/,\s*\./g, '.')
      .replace(/^\s*,\s*/, '')
      .replace(/\s*,\s*$/, '')
      .replace(/\s*\.\s*$/, '')
      .trim();

    return result;
  }

  /**
   * Sanitizes shot delta / visual_details text by stripping crowd and
   * spectator language that would contradict placeholder constraints.
   *
   * This runs BEFORE prompt assembly so the contradiction never enters
   * the prompt in the first place.
   */
  static sanitizeShotDelta(text: string): string {
    let result = text;

    const crowdReplacements: Array<{ pattern: RegExp; replacement: string }> = [
      { pattern: /\.\s*The wooden gallery is tightly packed with spectators\./gi, replacement: '.' },
      { pattern: /The wooden gallery is tightly packed with spectators\.\s*/gi, replacement: '' },
      { pattern: /\.\s*The gallery is tightly packed with spectators\./gi, replacement: '.' },
      { pattern: /The gallery is tightly packed with spectators\.\s*/gi, replacement: '' },
      { pattern: /\.\s*The gallery is packed with spectators\./gi, replacement: '.' },
      { pattern: /The gallery is packed with spectators\.\s*/gi, replacement: '' },
      { pattern: /\.\s*The courtroom is packed\./gi, replacement: '.' },
      { pattern: /The courtroom is packed\.\s*/gi, replacement: '' },
      { pattern: /\.\s*Spectators fill the gallery\./gi, replacement: '.' },
      { pattern: /Spectators fill the gallery\.\s*/gi, replacement: '' },
      { pattern: /tightly packed with spectators/gi, replacement: '' },
      { pattern: /packed with spectators/gi, replacement: '' },
      { pattern: /crowded gallery/gi, replacement: 'gallery' },
      { pattern: /packed courtroom/gi, replacement: 'courtroom' },
      { pattern: /filled with onlookers/gi, replacement: '' },
      { pattern: /audience fills? the gallery/gi, replacement: 'gallery' },
    ];

    let changed = false;
    for (const { pattern, replacement } of crowdReplacements) {
      if (pattern.test(result)) {
        result = result.replace(pattern, replacement);
        changed = true;
      }
    }

    // Clean up double spaces and leading/trailing dots
    result = result.replace(/\s{2,}/g, ' ').replace(/\.\s*\./g, '.').trim();

    if (changed) {
      console.log(`🧹 [prompt-sanitizer] Cleaned crowd/spectator language from shot delta.`);
    }

    return result;
  }

  /**
   * Demotes character identity references to wardrobe-only when the total
   * count exceeds Gemini's ~4 character consistency limit.
   *
   * Demotion priority: back-to-camera characters first, then ensemble roles.
   *
   * @param imageDescriptions  The "image N - Reference sheet for character X" lines.
   * @param mapping            The label mapping (CHARACTER_X → "image N").
   * @param charactersInFrame  Blender metadata for visible characters.
   * @param resolveCharacterId Function to resolve character IDs.
   * @returns Updated descriptions and the set of demoted character IDs.
   */
  static demoteCharacterRefs(
    imageDescriptions: string[],
    mapping: Map<string, string>,
    charactersInFrame: Array<{
      character_id: string;
      facing_camera: boolean;
      role_in_shot: string;
    }>,
    resolveCharacterId: (id: string) => string
  ): { descriptions: string[]; demotedIds: Set<string> } {
    const demotedIds = new Set<string>();

    // Count identity references
    const identityDescriptions = imageDescriptions.filter(
      d => d.includes('Reference sheet for character')
    );

    if (identityDescriptions.length <= 4) {
      return { descriptions: [...imageDescriptions], demotedIds };
    }

    // Rank characters by demotion priority (back-to-camera first)
    const demotionCandidates: Array<{ id: string; priority: number }> = [];
    for (const entry of charactersInFrame) {
      let priority = 0;
      if (!entry.facing_camera) priority += 10;           // Back to camera — highest demotion priority
      if (entry.role_in_shot === 'ots_foreground') priority += 5;  // OTS foreground — likely partial view
      if (entry.role_in_shot === 'ensemble') priority += 3;        // Ensemble — less prominent
      demotionCandidates.push({ id: entry.character_id, priority });
    }

    // Sort descending by priority (higher = demote first)
    demotionCandidates.sort((a, b) => b.priority - a.priority);

    // Demote until we're at 4 identity refs
    const numToDemote = identityDescriptions.length - 4;
    const idsToActuallyDemote = new Set<string>();

    for (let i = 0; i < numToDemote && i < demotionCandidates.length; i++) {
      const candidateId = demotionCandidates[i].id;
      const resolvedId = resolveCharacterId(candidateId);
      idsToActuallyDemote.add(candidateId);
      idsToActuallyDemote.add(resolvedId);
      demotedIds.add(candidateId);
      demotedIds.add(resolvedId);
    }

    // Apply demotion to descriptions
    const updatedDescriptions = imageDescriptions.map(desc => {
      for (const demotedId of idsToActuallyDemote) {
        if (desc.includes(`character ${demotedId}`)) {
          const updated = desc
            .replace('Reference sheet for character', 'Wardrobe/style reference for')
            .replace(/\.\s*$/, '. Face detail not needed (back-to-camera).');
          console.log(`🧹 [prompt-sanitizer] Demoted ${demotedId} to wardrobe-only reference.`);
          return updated;
        }
      }
      return desc;
    });

    return { descriptions: updatedDescriptions, demotedIds };
  }
}
