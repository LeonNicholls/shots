/**
 * optics.ts — Camera optics and discrete FOV mapping utilities.
 *
 * Implements discrete Field-of-View (FOV) degree anchors derived from
 * empirical cinematography and AI diffusion model evaluation (Higgsfield/Seedance).
 * Diffusion models reliably anchor spatial geometry when prompted with discrete FOV degrees
 * rather than arbitrary millimeter numbers or camera brand names.
 */

export interface DiscreteFovAnchor {
  fovDeg: number;
  minMm: number;
  maxMm: number;
  description: string;
  recommendedUse: string;
}

/**
 * Standard discrete FOV anchor table (based on 36x24mm full-frame 35mm equivalent sensors).
 */
export const DISCRETE_FOV_TABLE: DiscreteFovAnchor[] = [
  {
    fovDeg: 107,
    minMm: 12,
    maxMm: 17,
    description: 'Architectural ultra-wide',
    recommendedUse: 'Huge interiors, establishing masters, environmental scale',
  },
  {
    fovDeg: 84,
    minMm: 18,
    maxMm: 25,
    description: 'Wide angle',
    recommendedUse: 'Establishing shots, group blocking, environmental context',
  },
  {
    fovDeg: 63,
    minMm: 26,
    maxMm: 37,
    description: 'Observational wide',
    recommendedUse: 'Observational takes, wide dialogue, reportage',
  },
  {
    fovDeg: 47,
    minMm: 38,
    maxMm: 58,
    description: 'Neutral human perspective',
    recommendedUse: 'Universal establish, standard medium shot, balanced perspective',
  },
  {
    fovDeg: 29,
    minMm: 59,
    maxMm: 90,
    description: 'Portrait compression',
    recommendedUse: 'Medium-isolate, dialogue bust, medium close-up',
  },
  {
    fovDeg: 18,
    minMm: 91,
    maxMm: 150,
    description: 'Natural portrait',
    recommendedUse: 'Close portrait, close-up (CU), identity-preserving framing',
  },
  {
    fovDeg: 12,
    minMm: 151,
    maxMm: 250,
    description: 'Tele-detail',
    recommendedUse: 'Hands, prop inserts, detail-on-wide, tight macro',
  },
  {
    fovDeg: 8,
    minMm: 251,
    maxMm: 1000,
    description: 'Extreme telephoto compression',
    recommendedUse: 'Extreme compression, distance surveillance, extreme close-up',
  },
];

/**
 * Shot scale to default discrete FOV degrees mapping.
 */
export const SHOT_TYPE_TO_FOV: Record<string, number> = {
  EWS: 107,
  ESTABLISHING: 107,
  MASTER: 84,
  WS: 84,
  WIDE: 84,
  MWS: 63,
  FULL: 63,
  TWO_SHOT: 63,
  MS: 47,
  MEDIUM: 47,
  MCU: 29,
  OVER_THE_SHOULDER: 29,
  OTS: 29,
  REACTION: 29,
  CU: 18,
  CLOSE_UP: 18,
  DIRTY_MCU: 29,
  CLEAN_MCU: 29,
  CLEAN_CU: 18,
  ECU: 12,
  EXTREME_CLOSE_UP: 12,
  INSERT: 12,
  MACRO: 12,
};

/**
 * Converts a continuous focal length in mm (assuming 36mm sensor width by default)
 * to the closest discrete FOV degree anchor from the standard table.
 */
export function focalLengthToFovDeg(lensMm: number, sensorWidthMm = 36): number {
  if (!lensMm || isNaN(lensMm) || lensMm <= 0) {
    return 47; // Default neutral 50mm equivalent
  }

  // Check explicit focal length range bounds first
  const rangeMatch = DISCRETE_FOV_TABLE.find(a => lensMm >= a.minMm && lensMm <= a.maxMm);
  if (rangeMatch) {
    return rangeMatch.fovDeg;
  }

  // If outside standard ranges, find closest via FOV calculation (diagonal sensor 43.27mm)
  const sensorDiag = Math.sqrt(sensorWidthMm * sensorWidthMm + (sensorWidthMm * 0.667) * (sensorWidthMm * 0.667));
  const actualFovRad = 2 * Math.atan(sensorDiag / (2 * lensMm));
  const actualFovDeg = (actualFovRad * 180) / Math.PI;

  let closest = DISCRETE_FOV_TABLE[0];
  let minDiff = Math.abs(actualFovDeg - closest.fovDeg);

  for (let i = 1; i < DISCRETE_FOV_TABLE.length; i++) {
    const diff = Math.abs(actualFovDeg - DISCRETE_FOV_TABLE[i].fovDeg);
    if (diff < minDiff) {
      minDiff = diff;
      closest = DISCRETE_FOV_TABLE[i];
    }
  }

  return closest.fovDeg;
}

/**
 * Resolves a discrete FOV degree for a shot given optional lens mm and shot type.
 */
export function resolveShotFovDeg(lensMm?: number, shotType?: string): number {
  if (lensMm && lensMm > 0) {
    return focalLengthToFovDeg(lensMm);
  }
  if (shotType) {
    const normalized = shotType.toUpperCase().replace(/[- ]/g, '_');
    if (SHOT_TYPE_TO_FOV[normalized]) {
      return SHOT_TYPE_TO_FOV[normalized];
    }
  }
  return 47; // Default neutral
}

/**
 * Formats optics description for cinematic prompt strings.
 */
export function formatOpticsPrompt(fovDeg: number, shotType?: string): string {
  const anchor = DISCRETE_FOV_TABLE.find(a => a.fovDeg === fovDeg) || {
    fovDeg,
    description: 'Optics',
    recommendedUse: '',
  };
  const typeStr = shotType ? `${shotType.toUpperCase()} — ` : '';
  return `${typeStr}${anchor.fovDeg}° FOV (${anchor.description})`;
}

/**
 * Maps common camera movement descriptors into concrete physical speeds in km/h.
 */
export function cameraMovementToPhysicalSpeed(movement?: string): { speedKmh: number; description: string } {
  if (!movement || movement.toLowerCase() === 'static') {
    return { speedKmh: 0, description: 'static camera locked off' };
  }

  const m = movement.toLowerCase();
  if (m.includes('whip') || m.includes('fast') || m.includes('rush') || m.includes('crash')) {
    return { speedKmh: 15, description: `${movement} at 15 km/h` };
  }
  if (m.includes('slow') || m.includes('creep') || m.includes('gentle') || m.includes('subtle')) {
    return { speedKmh: 2, description: `${movement} at 2 km/h` };
  }
  if (m.includes('dolly') || m.includes('tracking') || m.includes('track') || m.includes('follow') || m.includes('push')) {
    return { speedKmh: 4, description: `${movement} at 4 km/h` };
  }
  if (m.includes('pan') || m.includes('tilt') || m.includes('orbit')) {
    return { speedKmh: 5, description: `${movement} at 5 km/h` };
  }

  return { speedKmh: 3, description: `${movement} at 3 km/h` };
}
