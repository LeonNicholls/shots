import { describe, it, expect } from 'vitest';
import { createCanvas } from 'canvas';
import {
  MultimodalTriageGate,
  computeImageSSIM,
  extractFeatureVector,
  computeCosineSimilarity,
} from '../src/pipeline/multimodal-triage-gate';

describe('MultimodalTriageGate', () => {
  // Helper to create solid color or pattern buffers
  function createTestImageBuffer(color: string, width = 64, height = 64): Buffer {
    const canvas = createCanvas(width, height);
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = color;
    ctx.fillRect(0, 0, width, height);
    return canvas.toBuffer('image/png');
  }

  function createGradientImageBuffer(width = 64, height = 64): Buffer {
    const canvas = createCanvas(width, height);
    const ctx = canvas.getContext('2d');
    const grad = ctx.createLinearGradient(0, 0, width, height);
    grad.addColorStop(0, '#000000');
    grad.addColorStop(1, '#ffffff');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, width, height);
    return canvas.toBuffer('image/png');
  }

  it('should compute high SSIM for identical images and lower for different images', async () => {
    const imgA = createGradientImageBuffer();
    const imgB = createGradientImageBuffer();
    const imgC = createTestImageBuffer('#ff0000');

    const ssimIdentical = await computeImageSSIM(imgA, imgB);
    const ssimDifferent = await computeImageSSIM(imgA, imgC);

    expect(ssimIdentical).toBeGreaterThan(0.99);
    expect(ssimDifferent).toBeLessThan(0.70);
  });

  it('should compute high cosine similarity for identical vectors and low for orthogonal', async () => {
    const imgA = createTestImageBuffer('#336699');
    const imgB = createTestImageBuffer('#336699');
    const imgC = createTestImageBuffer('#ffcc00');

    const [vecA, vecB, vecC] = await Promise.all([
      extractFeatureVector(imgA),
      extractFeatureVector(imgB),
      extractFeatureVector(imgC),
    ]);

    const simMatch = computeCosineSimilarity(vecA, vecB);
    const simDiff = computeCosineSimilarity(vecA, vecC);

    expect(simMatch).toBeGreaterThan(0.99);
    expect(simDiff).toBeLessThan(0.80);
  });

  it('should triage as "accept" when both depth SSIM and face match exceed thresholds', async () => {
    const gate = new MultimodalTriageGate({ depthThreshold: 0.65, faceThreshold: 0.70 });
    const styledImage = createGradientImageBuffer();
    const groundTruthDepth = createGradientImageBuffer();
    const referenceFace = createGradientImageBuffer();

    const referenceFaces = new Map<string, Buffer>([['CHAR_1', referenceFace]]);

    const report = await gate.evaluateShot({
      shotId: 'shot_001',
      styledImage,
      groundTruthDepth,
      referenceFaces,
    });

    expect(report.passed).toBe(true);
    expect(report.action).toBe('accept');
    expect(report.defects).toHaveLength(0);
  });

  it('should triage as "repair_face" when face similarity is below threshold', async () => {
    const gate = new MultimodalTriageGate({ depthThreshold: 0.65, faceThreshold: 0.70 });
    const styledImage = createGradientImageBuffer();
    const groundTruthDepth = createGradientImageBuffer(); // Depth matches (SSIM ~ 1.0)
    const referenceFace = createTestImageBuffer('#00ff00'); // Face does not match (cosine ~ 0.57 < 0.70)

    const referenceFaces = new Map<string, Buffer>([['CHAR_1', referenceFace]]);

    const report = await gate.evaluateShot({
      shotId: 'shot_002',
      styledImage,
      groundTruthDepth,
      referenceFaces,
    });

    expect(report.passed).toBe(false);
    expect(report.action).toBe('repair_face');
    expect(report.repairPromptDelta).toContain('Inpaint character face');
  });

  it('should triage as "repair_background" when depth SSIM is below threshold but face matches', async () => {
    const gate = new MultimodalTriageGate({ depthThreshold: 0.65, faceThreshold: 0.70 });
    const styledImage = createGradientImageBuffer();
    const groundTruthDepth = createTestImageBuffer('#ff0000'); // Depth differs structurally (SSIM < 0.65)
    const referenceFace = createGradientImageBuffer(); // Face matches (cosine ~ 1.0)

    const referenceFaces = new Map<string, Buffer>([['CHAR_1', referenceFace]]);

    const report = await gate.evaluateShot({
      shotId: 'shot_003',
      styledImage,
      groundTruthDepth,
      referenceFaces,
    });

    expect(report.passed).toBe(false);
    expect(report.action).toBe('repair_background');
    expect(report.repairPromptDelta).toContain('Preserve characters in-place');
  });

  it('should triage as "retry_generation" when both depth and face have defects', async () => {
    const gate = new MultimodalTriageGate({ depthThreshold: 0.65, faceThreshold: 0.70 });
    const styledImage = createGradientImageBuffer();
    const groundTruthDepth = createTestImageBuffer('#ff0000'); // Depth differs structurally (SSIM < 0.65)
    const referenceFace = createTestImageBuffer('#0000ff'); // Face differs (cosine < 0.70)

    const referenceFaces = new Map<string, Buffer>([['CHAR_1', referenceFace]]);

    const report = await gate.evaluateShot({
      shotId: 'shot_004',
      styledImage,
      groundTruthDepth,
      referenceFaces,
    });

    expect(report.passed).toBe(false);
    expect(report.action).toBe('retry_generation');
    expect(report.repairPromptDelta).toContain('Strictly lock spatial geometry');
  });
});
