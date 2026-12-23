import { describe, it, expect } from 'vitest';
import {
  DISCRETE_FOV_TABLE,
  SHOT_TYPE_TO_FOV,
  focalLengthToFovDeg,
  resolveShotFovDeg,
  formatOpticsPrompt,
  cameraMovementToPhysicalSpeed,
} from '../src/utils/optics';

describe('Optics Utilities', () => {
  describe('focalLengthToFovDeg', () => {
    it('should map wide lenses to discrete wide FOV degrees', () => {
      expect(focalLengthToFovDeg(14)).toBe(107);
      expect(focalLengthToFovDeg(16)).toBe(107);
      expect(focalLengthToFovDeg(24)).toBe(84);
      expect(focalLengthToFovDeg(28)).toBe(63);
      expect(focalLengthToFovDeg(35)).toBe(63);
    });

    it('should map standard and portrait lenses to discrete FOV degrees', () => {
      expect(focalLengthToFovDeg(50)).toBe(47);
      expect(focalLengthToFovDeg(85)).toBe(29);
      expect(focalLengthToFovDeg(100)).toBe(18);
      expect(focalLengthToFovDeg(135)).toBe(18);
    });

    it('should map telephoto and macro lenses to discrete FOV degrees', () => {
      expect(focalLengthToFovDeg(200)).toBe(12);
      expect(focalLengthToFovDeg(400)).toBe(8);
    });

    it('should fallback to 47 degrees when lensMm is missing or invalid', () => {
      expect(focalLengthToFovDeg(0)).toBe(47);
      expect(focalLengthToFovDeg(NaN)).toBe(47);
    });
  });

  describe('resolveShotFovDeg', () => {
    it('should prioritize lensMm if valid', () => {
      expect(resolveShotFovDeg(24, 'CU')).toBe(84);
      expect(resolveShotFovDeg(135, 'WIDE')).toBe(18);
    });

    it('should fallback to shotType when lensMm is omitted', () => {
      expect(resolveShotFovDeg(undefined, 'CU')).toBe(18);
      expect(resolveShotFovDeg(undefined, 'MCU')).toBe(29);
      expect(resolveShotFovDeg(undefined, 'MS')).toBe(47);
      expect(resolveShotFovDeg(undefined, 'WIDE')).toBe(84);
      expect(resolveShotFovDeg(undefined, 'ESTABLISHING')).toBe(107);
      expect(resolveShotFovDeg(undefined, 'INSERT')).toBe(12);
    });

    it('should return 47 default when both lens and shotType are missing/unknown', () => {
      expect(resolveShotFovDeg(undefined, undefined)).toBe(47);
      expect(resolveShotFovDeg(undefined, 'UNKNOWN_TYPE')).toBe(47);
    });
  });

  describe('formatOpticsPrompt', () => {
    it('should format clean optics string with description', () => {
      expect(formatOpticsPrompt(47, 'MS')).toBe('MS — 47° FOV (Neutral human perspective)');
      expect(formatOpticsPrompt(18, 'CU')).toBe('CU — 18° FOV (Natural portrait)');
      expect(formatOpticsPrompt(107)).toBe('107° FOV (Architectural ultra-wide)');
    });
  });

  describe('cameraMovementToPhysicalSpeed', () => {
    it('should map static to 0 km/h', () => {
      const res = cameraMovementToPhysicalSpeed('static');
      expect(res.speedKmh).toBe(0);
      expect(res.description).toContain('static');
    });

    it('should map slow moves to 2 km/h', () => {
      const res = cameraMovementToPhysicalSpeed('slow dolly in');
      expect(res.speedKmh).toBe(2);
      expect(res.description).toContain('2 km/h');
    });

    it('should map pans/tilts/tracking to concrete speeds', () => {
      const panRes = cameraMovementToPhysicalSpeed('pan left');
      expect(panRes.speedKmh).toBe(5);

      const whipRes = cameraMovementToPhysicalSpeed('whip pan');
      expect(whipRes.speedKmh).toBe(15);
    });
  });
});
