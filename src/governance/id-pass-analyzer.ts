import { loadImage, createCanvas } from 'canvas';
import fs from 'node:fs';

export interface PixelCounts {
  [colorName: string]: number;
}

export function getClosestMannequinColor(r: number, g: number, b: number, a: number): string {
  if (a < 50) return 'background'; // alpha threshold for transparent backgrounds

  const colors: Record<string, [number, number, number]> = {
    red: [255, 0, 0],
    green: [0, 204, 25],
    blue: [0, 25, 230],
    yellow: [255, 255, 0],
    purple: [128, 0, 128],
    cyan: [0, 255, 255],
    gray: [153, 153, 153]
  };

  let closestColor = 'background';
  let minDistance = 100; // tolerance threshold

  for (const [name, [cr, cg, cb]] of Object.entries(colors)) {
    const dist = Math.hypot(r - cr, g - cg, b - cb);
    if (dist < minDistance) {
      minDistance = dist;
      closestColor = name;
    }
  }

  return closestColor;
}

export async function analyzeIdPass(idPassPath: string): Promise<PixelCounts> {
  if (!fs.existsSync(idPassPath)) {
    throw new Error(`ID Pass image file not found: ${idPassPath}`);
  }

  const img = await loadImage(idPassPath);
  const canvas = createCanvas(img.width, img.height);
  const ctx = canvas.getContext('2d');
  ctx.drawImage(img, 0, 0);

  const imgData = ctx.getImageData(0, 0, img.width, img.height);
  const data = imgData.data;
  const counts: PixelCounts = {
    red: 0,
    green: 0,
    blue: 0,
    yellow: 0,
    purple: 0,
    cyan: 0,
    gray: 0
  };

  for (let i = 0; i < data.length; i += 4) {
    const r = data[i];
    const g = data[i + 1];
    const b = data[i + 2];
    const a = data[i + 3];

    const colName = getClosestMannequinColor(r, g, b, a);
    if (colName !== 'background') {
      counts[colName]++;
    }
  }

  return counts;
}

/**
 * Maps pixel counts from color names to Actor Slot IDs based on the shot's characters_in_frame metadata.
 */
export function mapColorsToSlots(
  pixelCounts: PixelCounts,
  charactersInFrame: Array<{ actor_role: string; mannequin_color: string }>
): Record<string, number> {
  const result: Record<string, number> = {};

  for (const char of charactersInFrame) {
    const color = char.mannequin_color.toLowerCase();
    const count = pixelCounts[color] || 0;
    result[char.actor_role] = count;
  }

  return result;
}
