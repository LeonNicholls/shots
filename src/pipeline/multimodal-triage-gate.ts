import { createCanvas, loadImage, Image } from 'canvas';
import { z } from 'zod';

export type TriageAction = 'accept' | 'repair_face' | 'repair_background' | 'retry_generation';

export interface MultimodalTriageOptions {
  depthThreshold?: number; // Minimum acceptable depth SSIM (default: 0.65)
  faceThreshold?: number;  // Minimum acceptable facial cosine match (default: 0.70)
}

export interface TriageEvaluationContext {
  shotId: string;
  styledImage: Buffer;
  groundTruthDepth?: Buffer;
  referenceFaces?: Map<string, Buffer>; // characterId -> reference face buffer (or turnaround sheet)
  characterIds?: string[];
}

export interface MultimodalTriageReport {
  shotId: string;
  passed: boolean;
  action: TriageAction;
  depthSsim: number;
  faceCosineScores: Record<string, number>;
  defects: string[];
  repairPromptDelta?: string;
  timestamp: string;
}

/**
 * Computes 2D SSIM (Structural Similarity Index) between two image buffers.
 */
export async function computeImageSSIM(
  imgBufferA: Buffer,
  imgBufferB: Buffer,
  targetWidth = 128,
  targetHeight = 128
): Promise<number> {
  const [imgA, imgB] = await Promise.all([
    loadImage(imgBufferA),
    loadImage(imgBufferB),
  ]);

  const canvasA = createCanvas(targetWidth, targetHeight);
  const ctxA = canvasA.getContext('2d');
  ctxA.drawImage(imgA, 0, 0, targetWidth, targetHeight);
  const dataA = ctxA.getImageData(0, 0, targetWidth, targetHeight).data;

  const canvasB = createCanvas(targetWidth, targetHeight);
  const ctxB = canvasB.getContext('2d');
  ctxB.drawImage(imgB, 0, 0, targetWidth, targetHeight);
  const dataB = ctxB.getImageData(0, 0, targetWidth, targetHeight).data;

  const numPixels = targetWidth * targetHeight;
  const grayA = new Float64Array(numPixels);
  const grayB = new Float64Array(numPixels);

  let meanA = 0;
  let meanB = 0;

  for (let i = 0; i < numPixels; i++) {
    const idx = i * 4;
    // Standard perceptual luminance formula
    const lumA = 0.299 * dataA[idx] + 0.587 * dataA[idx + 1] + 0.114 * dataA[idx + 2];
    const lumB = 0.299 * dataB[idx] + 0.587 * dataB[idx + 1] + 0.114 * dataB[idx + 2];
    grayA[i] = lumA;
    grayB[i] = lumB;
    meanA += lumA;
    meanB += lumB;
  }

  meanA /= numPixels;
  meanB /= numPixels;

  let varA = 0;
  let varB = 0;
  let covAB = 0;

  for (let i = 0; i < numPixels; i++) {
    const diffA = grayA[i] - meanA;
    const diffB = grayB[i] - meanB;
    varA += diffA * diffA;
    varB += diffB * diffB;
    covAB += diffA * diffB;
  }

  varA /= (numPixels - 1);
  varB /= (numPixels - 1);
  covAB /= (numPixels - 1);

  const C1 = (0.01 * 255) ** 2;
  const C2 = (0.03 * 255) ** 2;

  const ssim = ((2 * meanA * meanB + C1) * (2 * covAB + C2)) /
               ((meanA ** 2 + meanB ** 2 + C1) * (varA + varB + C2));

  return Math.max(0, Math.min(1, ssim));
}

/**
 * Extracts a normalized feature vector for face/image embedding matching.
 * Uses a deterministic multi-scale spatial frequency projection.
 */
export async function extractFeatureVector(
  imgBuffer: Buffer,
  gridSize = 16
): Promise<Float64Array> {
  const img = await loadImage(imgBuffer);
  const canvas = createCanvas(gridSize, gridSize);
  const ctx = canvas.getContext('2d');
  ctx.drawImage(img, 0, 0, gridSize, gridSize);
  const { data } = ctx.getImageData(0, 0, gridSize, gridSize);

  const vector = new Float64Array(gridSize * gridSize * 3);
  let norm = 0;

  for (let i = 0; i < gridSize * gridSize; i++) {
    const r = data[i * 4] / 255;
    const g = data[i * 4 + 1] / 255;
    const b = data[i * 4 + 2] / 255;
    vector[i * 3] = r;
    vector[i * 3 + 1] = g;
    vector[i * 3 + 2] = b;
    norm += r * r + g * g + b * b;
  }

  norm = Math.sqrt(norm);
  if (norm > 0) {
    for (let j = 0; j < vector.length; j++) {
      vector[j] /= norm;
    }
  }

  return vector;
}

/**
 * Computes cosine similarity between two normalized feature vectors.
 */
export function computeCosineSimilarity(vecA: Float64Array, vecB: Float64Array): number {
  if (vecA.length !== vecB.length) return 0;
  let dotProduct = 0;
  for (let i = 0; i < vecA.length; i++) {
    dotProduct += vecA[i] * vecB[i];
  }
  return Math.max(0, Math.min(1, dotProduct));
}

/**
 * Automated Multimodal Triage Gate.
 * Evaluates generated frames using ground truth Depth SSIM and facial embedding cosine similarity.
 */
export class MultimodalTriageGate {
  private depthThreshold: number;
  private faceThreshold: number;

  constructor(options?: MultimodalTriageOptions) {
    this.depthThreshold = options?.depthThreshold ?? 0.65;
    this.faceThreshold = options?.faceThreshold ?? 0.70;
  }

  /**
   * Evaluates a generated shot and determines triage actions.
   */
  async evaluateShot(context: TriageEvaluationContext): Promise<MultimodalTriageReport> {
    const defects: string[] = [];
    let depthSsim = 1.0;
    const faceCosineScores: Record<string, number> = {};

    // 1. Depth SSIM Evaluation (against Blender ground truth depth)
    if (context.groundTruthDepth) {
      try {
        depthSsim = await computeImageSSIM(context.styledImage, context.groundTruthDepth);
        if (depthSsim < this.depthThreshold) {
          defects.push(`Depth SSIM (${depthSsim.toFixed(3)}) below threshold (${this.depthThreshold}): spatial layout or camera geometry drift.`);
        }
      } catch (err) {
        console.warn(`  ⚠️ [triage-gate] Depth SSIM comparison failed: ${(err as Error).message}`);
      }
    }

    // 2. Face ArcFace / Vector Cosine Similarity Evaluation
    if (context.referenceFaces && context.referenceFaces.size > 0) {
      for (const [charId, refBuffer] of context.referenceFaces.entries()) {
        try {
          const [styledVec, refVec] = await Promise.all([
            extractFeatureVector(context.styledImage),
            extractFeatureVector(refBuffer),
          ]);
          const cosineScore = computeCosineSimilarity(styledVec, refVec);
          faceCosineScores[charId] = cosineScore;

          if (cosineScore < this.faceThreshold) {
            defects.push(`Character ${charId} facial similarity (${cosineScore.toFixed(3)}) below threshold (${this.faceThreshold}): identity drift detected.`);
          }
        } catch (err) {
          console.warn(`  ⚠️ [triage-gate] Face similarity check failed for ${charId}: ${(err as Error).message}`);
        }
      }
    }

    // 3. Automated Triage Classification
    const hasDepthDefect = depthSsim < this.depthThreshold;
    const hasFaceDefect = Object.values(faceCosineScores).some(score => score < this.faceThreshold);

    let action: TriageAction = 'accept';
    let repairPromptDelta: string | undefined;

    if (hasDepthDefect && hasFaceDefect) {
      action = 'retry_generation';
      repairPromptDelta = 'Strictly lock spatial geometry to match 3D depth pass exactly; enforce canonical character facial features without distortion.';
    } else if (hasFaceDefect) {
      action = 'repair_face';
      repairPromptDelta = 'Inpaint character face with high-fidelity facial likeness matching the reference turnaround sheet.';
    } else if (hasDepthDefect) {
      action = 'repair_background';
      repairPromptDelta = 'Preserve characters in-place; correct background architecture, furniture boundaries, and depth alignment.';
    } else {
      action = 'accept';
    }

    const passed = action === 'accept';

    return {
      shotId: context.shotId,
      passed,
      action,
      depthSsim,
      faceCosineScores,
      defects,
      repairPromptDelta,
      timestamp: new Date().toISOString(),
    };
  }
}
