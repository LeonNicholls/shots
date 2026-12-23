/**
 * Shared dialogue matching utilities.
 * Extracted from ContentParser for reuse across validation and deduplication.
 */

/**
 * Normalizes text for fuzzy comparison by converting to lowercase
 * and stripping all non-alphanumeric characters.
 */
export function normalizeComparisonText(text: string): string {
  return text.toLowerCase().replace(/[^a-z0-9]/g, '');
}

/**
 * Checks if a screenplay expected dialogue matches a shot's speaker and dialogue text.
 * Uses exact normalized match first, then falls back to substring containment
 * for strings longer than 5 normalized characters.
 */
export function isDialogueMatch(
  expected: { speaker: string; text: string },
  shotSpeaker: string,
  shotText: string
): boolean {
  if (normalizeComparisonText(expected.speaker) !== normalizeComparisonText(shotSpeaker)) {
    return false;
  }

  const normExpected = normalizeComparisonText(expected.text);
  const normShot = normalizeComparisonText(shotText);

  if (normExpected === normShot) {
    return true;
  }

  if (normExpected.length > 5 && normShot.length > 5) {
    if (normExpected.includes(normShot) || normShot.includes(normExpected)) {
      return true;
    }
  }

  return false;
}
