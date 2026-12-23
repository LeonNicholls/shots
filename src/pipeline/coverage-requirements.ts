/**
 * coverage-requirements.ts — explicit camera-coverage requirements from the NSS
 * `== COVERAGE ==` block (compiled to `FullMetadata.coverage`).
 *
 * Two jobs:
 *  1. `formatCoverageConstraints` renders the requirements as hard constraints for the
 *     shot-list LLM prompts (baseline generation + DramaticDirector).
 *  2. `findUnmetCoverageRequirements` deterministically checks a finished shot list and
 *     returns one message per unmet requirement (logged as warnings, never thrown).
 */
import type { MetaCoverage } from '../../scripts/generator/compile';
import { normalizeDirectorAngle, type CameraAngle } from '../schemas/director-sequence';

type CoverageOrientation = NonNullable<MetaCoverage['orientations']>[number];
type CoverageHeight = NonNullable<MetaCoverage['heights']>[number];

/** Maps the director's 8-way subject orientation enum onto the 5 coverage families. */
const ORIENTATION_FAMILY: Record<string, CoverageOrientation> = {
  frontal: 'frontal',
  '3q_frontal_left': 'three_quarter_front',
  '3q_frontal_right': 'three_quarter_front',
  three_quarter_front: 'three_quarter_front',
  profile_left: 'profile',
  profile_right: 'profile',
  profile: 'profile',
  '3q_back_left': 'three_quarter_back',
  '3q_back_right': 'three_quarter_back',
  three_quarter_back: 'three_quarter_back',
  back: 'back',
};

/**
 * Extracts a canonical 8-way subject orientation token from a structured angle string
 * (e.g. "low profile_left", "high 3q_back_right", "three_quarter_back") or action/visual text.
 * Returns undefined when no orientation token is present (e.g. pure height "eye_level").
 */
export function extractSubjectOrientation(val: unknown): string | undefined {
  if (!val || typeof val !== 'string') return undefined;
  const clean = val.trim().toLowerCase();
  if (!clean) return undefined;
  if (clean in ORIENTATION_FAMILY) {
    if (clean === 'three_quarter_front') return '3q_frontal_left';
    if (clean === 'profile') return 'profile_left';
    if (clean === 'three_quarter_back') return '3q_back_left';
    return clean;
  }
  if (/\b(?:3q_frontal_left|3\/4\s+frontal\s+left|three[_-\s]quarter[_-\s]front(?:al)?[_-\s]left)\b/.test(clean)) return '3q_frontal_left';
  if (/\b(?:3q_frontal_right|3\/4\s+frontal\s+right|three[_-\s]quarter[_-\s]front(?:al)?[_-\s]right)\b/.test(clean)) return '3q_frontal_right';
  if (/\b(?:three[_-\s]quarter[_-\s]front(?:al)?|3\/4\s+front(?:al)?|3q_front(?:al)?)\b/.test(clean)) return '3q_frontal_left';
  if (/\b(?:profile_left|profile\s+left|left\s+profile)\b/.test(clean)) return 'profile_left';
  if (/\b(?:profile_right|profile\s+right|right\s+profile)\b/.test(clean)) return 'profile_right';
  if (/\bprofile\b/.test(clean)) return 'profile_left';
  if (/\b(?:3q_back_left|3\/4\s+back\s+left|three[_-\s]quarter[_-\s]back[_-\s]left)\b/.test(clean)) return '3q_back_left';
  if (/\b(?:3q_back_right|3\/4\s+back\s+right|three[_-\s]quarter[_-\s]back[_-\s]right)\b/.test(clean)) return '3q_back_right';
  if (/\b(?:three[_-\s]quarter[_-\s]back|3\/4\s+back|3q_back)\b/.test(clean)) return '3q_back_left';
  if (/\bfrontal\b/.test(clean)) return 'frontal';
  const tokens = clean.split(/[\s,]+/).filter(Boolean);
  if (tokens.length <= 3 && tokens.includes('back')) return 'back';
  return undefined;
}

const ORIENTATION_VALUES: Record<CoverageOrientation, string> = {
  frontal: 'frontal',
  three_quarter_front: '3q_frontal_left / 3q_frontal_right',
  profile: 'profile_left / profile_right',
  three_quarter_back: '3q_back_left / 3q_back_right',
  back: 'back',
};

/** Relational-blocking heights include dutch_left / dutch_right; coverage only knows 'dutch'. */
const HEIGHT_FAMILY: Record<string, CoverageHeight> = {
  low: 'low',
  eye_level: 'eye_level',
  high: 'high',
  overhead: 'overhead',
  dutch_left: 'dutch',
  dutch_right: 'dutch',
};

export interface CoverageShot {
  shot_id: string;
  subject?: string;
  shot_type?: string;
  angle?: string;
  camera?: { shot_type?: string; angle?: string };
}

export interface CoverageRelationalShot {
  shot_id: string;
  angle?: string;
  height?: string;
}

export interface CoverageScene {
  shots: CoverageShot[];
  relational_blocking?: { shots?: CoverageRelationalShot[] };
}

function subjectKey(subject: string | undefined): string {
  return (subject || '').trim().replace(/^@/, '').split('.')[0].toUpperCase();
}

function hasRequirements(coverage: MetaCoverage): boolean {
  return Boolean(
    coverage.min_shots ||
      coverage.shot_sizes?.length ||
      coverage.heights?.length ||
      coverage.orientations?.length
  );
}

/** Renders coverage requirements as an LLM prompt section ('' when there are none). */
export function formatCoverageConstraints(coverage: MetaCoverage | undefined): string {
  if (!coverage || !hasRequirements(coverage)) return '';
  const subject = coverage.subject;
  const lines = ['COVERAGE REQUIREMENTS (HARD CONSTRAINTS — declared in the screenplay\'s == COVERAGE == block):'];
  if (subject) {
    lines.push(`- Subject: ${subject}. The requirements below count only shots whose \`subject\` is ${subject}.`);
  }
  if (coverage.min_shots) {
    lines.push(`- At least ${coverage.min_shots} shots must feature ${subject ?? 'the cast'}.`);
  }
  if (coverage.shot_sizes?.length) {
    lines.push(`- Each of these shot sizes (camera.shot_type) must appear at least once: ${coverage.shot_sizes.join(', ')}.`);
  }
  if (coverage.heights?.length) {
    lines.push(`- Each of these camera heights must appear at least once: ${coverage.heights.join(', ')}.`);
  }
  if (coverage.orientations?.length) {
    const described = coverage.orientations.map(o => `${o} (${ORIENTATION_VALUES[o]})`);
    lines.push(`- Each of these subject orientations must appear at least once: ${described.join(', ')}.`);
  }
  if (coverage.heights?.length || coverage.orientations?.length) {
    lines.push('- Encode the camera height and the subject orientation together in camera.angle as "<height> <orientation>", e.g. "low profile_left", "high 3q_back_right", "eye_level frontal".');
  }
  return lines.join('\n');
}

/**
 * Returns one human-readable message per unmet requirement (empty array = all met).
 * Heights and orientations prefer the structured relational-blocking shot (enum values)
 * and fall back to the director shot fields.
 */
export function findUnmetCoverageRequirements(scenes: CoverageScene[], coverage: MetaCoverage | undefined): string[] {
  if (!coverage || !hasRequirements(coverage)) return [];
  const wantedSubject = coverage.subject ? subjectKey(coverage.subject) : undefined;

  const sizes = new Set<string>();
  const heights = new Set<CoverageHeight>();
  const orientations = new Set<CoverageOrientation>();
  let subjectShotCount = 0;

  for (const scene of scenes) {
    const relationalById = new Map((scene.relational_blocking?.shots || []).map(s => [s.shot_id, s]));
    for (const shot of scene.shots) {
      if (wantedSubject && subjectKey(shot.subject) !== wantedSubject) continue;
      subjectShotCount++;

      const size = (shot.camera?.shot_type || shot.shot_type || '').trim().toUpperCase();
      if (size) sizes.add(size);

      const relational = relationalById.get(shot.shot_id);
      const height: CameraAngle | CoverageHeight | undefined =
        (relational?.height ? HEIGHT_FAMILY[relational.height] : undefined) ?? normalizeDirectorAngle(shot.angle);
      if (height) heights.add(height);

      const rawOrientation =
        extractSubjectOrientation(relational?.angle) ??
        extractSubjectOrientation(shot.camera?.angle);
      const orientation = rawOrientation ? ORIENTATION_FAMILY[rawOrientation] : undefined;
      if (orientation) orientations.add(orientation);
    }
  }

  const who = coverage.subject ?? 'the cast';
  const unmet: string[] = [];
  if (coverage.min_shots && subjectShotCount < coverage.min_shots) {
    unmet.push(`only ${subjectShotCount} shot(s) feature ${who} (required at least ${coverage.min_shots})`);
  }
  const missingSizes = (coverage.shot_sizes || []).filter(s => !sizes.has(s));
  if (missingSizes.length) unmet.push(`missing shot sizes for ${who}: ${missingSizes.join(', ')}`);
  const missingHeights = (coverage.heights || []).filter(h => !heights.has(h));
  if (missingHeights.length) unmet.push(`missing camera heights for ${who}: ${missingHeights.join(', ')}`);
  const missingOrientations = (coverage.orientations || []).filter(o => !orientations.has(o));
  if (missingOrientations.length && orientations.size === 0) {
    unmet.push(`subject orientations for ${who} could not be verified (no shot carries a structured orientation): ${missingOrientations.join(', ')}`);
  } else if (missingOrientations.length) {
    unmet.push(`missing subject orientations for ${who}: ${missingOrientations.join(', ')}`);
  }
  return unmet;
}
