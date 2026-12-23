import { describe, it, expect } from 'vitest';
import {
  formatCoverageConstraints,
  findUnmetCoverageRequirements,
  type CoverageScene,
} from '../src/pipeline/coverage-requirements';
import type { MetaCoverage } from '../scripts/generator/compile';

const SECOND_BELL_COVERAGE: MetaCoverage = {
  subject: 'DANA',
  min_shots: 3,
  shot_sizes: ['WS', 'CU', 'ECU'],
  heights: ['eye_level', 'low'],
  orientations: ['profile', 'three_quarter_back'],
};

function scene(shots: CoverageScene['shots'], relational?: CoverageScene['relational_blocking']): CoverageScene {
  return { shots, relational_blocking: relational };
}

describe('formatCoverageConstraints', () => {
  it('returns an empty string when there are no requirements', () => {
    expect(formatCoverageConstraints(undefined)).toBe('');
    expect(formatCoverageConstraints({ subject: 'DANA' })).toBe('');
  });

  it('lists every requirement for the prompt', () => {
    const text = formatCoverageConstraints(SECOND_BELL_COVERAGE);
    expect(text).toContain('Subject: DANA');
    expect(text).toContain('At least 3 shots must feature DANA');
    expect(text).toContain('WS, CU, ECU');
    expect(text).toContain('eye_level, low');
    expect(text).toContain('profile (profile_left / profile_right)');
    expect(text).toContain('"low profile_left"');
  });
});

describe('findUnmetCoverageRequirements', () => {
  it('reports nothing when every requirement is met', () => {
    const scenes = [scene(
      [
        { shot_id: 's1', subject: 'DANA', camera: { shot_type: 'WS' }, angle: 'eye_level' },
        { shot_id: 's2', subject: '@DANA', camera: { shot_type: 'CU' }, angle: 'low' },
        { shot_id: 's3', subject: 'DANA.head', camera: { shot_type: 'ECU' }, angle: 'eye_level' },
      ],
      { shots: [
        { shot_id: 's1', angle: 'profile_left', height: 'eye_level' },
        { shot_id: 's2', angle: '3q_back_right', height: 'low' },
      ] }
    )];
    expect(findUnmetCoverageRequirements(scenes, SECOND_BELL_COVERAGE)).toEqual([]);
  });

  it('reports shot count, sizes, heights and orientations that are missing for the subject only', () => {
    const scenes = [scene([
      { shot_id: 's1', subject: 'DANA', camera: { shot_type: 'WS' }, angle: 'eye_level' },
      // Not the subject: must not satisfy anything
      { shot_id: 's2', subject: '$WAVEFORM_MONITOR', camera: { shot_type: 'ECU' }, angle: 'low' },
    ], { shots: [{ shot_id: 's1', angle: 'profile_right', height: 'eye_level' }] })];

    expect(findUnmetCoverageRequirements(scenes, SECOND_BELL_COVERAGE)).toEqual([
      'only 1 shot(s) feature DANA (required at least 3)',
      'missing shot sizes for DANA: CU, ECU',
      'missing camera heights for DANA: low',
      'missing subject orientations for DANA: three_quarter_back',
    ]);
  });

  it('says orientations are unverifiable when no shot carries a structured orientation', () => {
    const scenes = [scene([
      { shot_id: 's1', subject: 'DANA', camera: { shot_type: 'WS', angle: 'eye_level' }, angle: 'eye_level' },
    ])];
    const unmet = findUnmetCoverageRequirements(scenes, { subject: 'DANA', orientations: ['profile'] });
    expect(unmet).toEqual(['subject orientations for DANA could not be verified (no shot carries a structured orientation): profile']);
  });

  it('maps relational dutch_left heights onto the dutch requirement', () => {
    const scenes = [scene(
      [{ shot_id: 's1', subject: 'DANA', camera: { shot_type: 'MS' } }],
      { shots: [{ shot_id: 's1', angle: 'frontal', height: 'dutch_left' }] }
    )];
    expect(findUnmetCoverageRequirements(scenes, { heights: ['dutch'] })).toEqual([]);
  });

  it('recognizes combined "<height> <orientation>" strings in shot.camera.angle without relational_blocking', () => {
    const scenes = [scene([
      { shot_id: 's1', subject: 'DANA', camera: { shot_type: 'WS', angle: 'eye_level profile_left' }, angle: 'eye_level' },
      { shot_id: 's2', subject: 'DANA', camera: { shot_type: 'CU', angle: 'low 3q_back_right' }, angle: 'low' },
      { shot_id: 's3', subject: 'DANA', camera: { shot_type: 'ECU', angle: 'eye_level frontal' }, angle: 'eye_level' },
    ])];
    expect(findUnmetCoverageRequirements(scenes, SECOND_BELL_COVERAGE)).toEqual([]);
  });
});

