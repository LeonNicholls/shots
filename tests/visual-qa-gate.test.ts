import { describe, it, expect, vi, beforeEach } from 'vitest';
import { VisualQAGate } from '../src/pipeline/visual-qa-gate';
import { OllamaDecisionProvider } from '../src/pipeline/providers/ollama-decision-provider';
import { createCanvas, loadImage } from 'canvas';
import { GoogleGenAI } from '@google/genai';

const { mockOllamaChat } = vi.hoisted(() => ({
  mockOllamaChat: vi.fn(),
}));

vi.mock('@google/genai');
vi.mock('ollama', () => ({
  default: {
    chat: mockOllamaChat,
  },
}));

describe('VisualQAGate', () => {
  let qaGate: VisualQAGate;
  const mockGenerateContent = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    (GoogleGenAI as any).mockImplementation(function() {
      return {
        models: {
          generateContent: mockGenerateContent,
        },
      };
    });
    qaGate = new VisualQAGate({
      provider: 'gemini',
      apiKey: 'test-key',
      pixelThreshold: 50,
    });
  });

  describe('Deterministic Residual Mannequin Color Check', () => {
    it('should detect residual flat emission green color when present', async () => {
      // Create an image with a solid green emission block (e.g. 20x20 pixels = 400 matching pixels)
      const canvas = createCanvas(100, 100);
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#FFFFFF';
      ctx.fillRect(0, 0, 100, 100);
      ctx.fillStyle = '#00FF00'; // Pure bright green
      ctx.fillRect(20, 20, 20, 20);

      const buffer = canvas.toBuffer('image/png');
      const result = await qaGate.checkResidualMannequinColor(buffer, 'green');

      expect(result.hasResidualColor).toBe(true);
      expect(result.matchingPixels).toBeGreaterThanOrEqual(50);
      expect(result.colorName).toBe('green');
    });

    it('should pass clean images without residual emission colors', async () => {
      const canvas = createCanvas(100, 100);
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#808080'; // Neutral grey
      ctx.fillRect(0, 0, 100, 100);

      const buffer = canvas.toBuffer('image/png');
      const result = await qaGate.checkResidualMannequinColor(buffer, 'green');

      expect(result.hasResidualColor).toBe(false);
      expect(result.matchingPixels).toBe(0);
    });

    it('should differentiate between different mannequin colors (e.g., red vs green)', async () => {
      const canvas = createCanvas(100, 100);
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#FF0000'; // Pure red
      ctx.fillRect(10, 10, 20, 20);

      const buffer = canvas.toBuffer('image/png');

      const redCheck = await qaGate.checkResidualMannequinColor(buffer, 'red');
      expect(redCheck.hasResidualColor).toBe(true);

      const greenCheck = await qaGate.checkResidualMannequinColor(buffer, 'green');
      expect(greenCheck.hasResidualColor).toBe(false);
    });

    it('should ignore red room props (e.g. a red vase) outside the idPassBuffer mask', async () => {
      // Output image has replaced the mannequin at (10,10) with neutral grey,
      // but has a bright red ceramic vase at (70,70) (20x20 = 400 red pixels).
      const outputCanvas = createCanvas(100, 100);
      const outCtx = outputCanvas.getContext('2d');
      outCtx.fillStyle = '#505050';
      outCtx.fillRect(0, 0, 100, 100);
      outCtx.fillStyle = '#FF0000'; // Red ceramic vase prop at (70,70)
      outCtx.fillRect(70, 70, 20, 20);
      const outputBuffer = outputCanvas.toBuffer('image/png');

      // ID pass has RED mannequin at (10,10) and black (0,0,0) everywhere else (including the vase at 70,70)
      const idCanvas = createCanvas(100, 100);
      const idCtx = idCanvas.getContext('2d');
      idCtx.fillStyle = '#000000';
      idCtx.fillRect(0, 0, 100, 100);
      idCtx.fillStyle = '#FF0000';
      idCtx.fillRect(10, 10, 20, 20);
      const idPassBuffer = idCanvas.toBuffer('image/png');

      // Without idPassBuffer, the red vase triggers a false positive
      const unmaskedCheck = await qaGate.checkResidualMannequinColor(outputBuffer, 'red');
      expect(unmaskedCheck.hasResidualColor).toBe(true);

      // With idPassBuffer, only the mannequin silhouette at (10,10) is checked, ignoring the vase
      const maskedCheck = await qaGate.checkResidualMannequinColor(outputBuffer, 'red', idPassBuffer);
      expect(maskedCheck.hasResidualColor).toBe(false);
      expect(maskedCheck.matchingPixels).toBe(0);
    });
  });

  describe('inspectCharacterReplacement', () => {
    it('should fail fast without LLM call when residual mannequin color is detected', async () => {
      const canvas = createCanvas(100, 100);
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#00FF00';
      ctx.fillRect(20, 20, 20, 20);

      const imageWithGreen = canvas.toBuffer('image/png');

      const report = await qaGate.inspectCharacterReplacement(imageWithGreen, {
        stepIndex: 1,
        targetColor: 'green',
        characterId: 'SARAH',
        wardrobe: 'navy dress',
      });

      expect(report.passed).toBe(false);
      expect(report.hardInvariants.noResidualPlaceholderArtifacts).toBe(false);
      expect(report.hardInvariants.targetReplaced).toBe(false);
      expect(report.defects[0]).toContain('Residual GREEN placeholder blockout detected');
      expect(report.repairPromptDelta).toBeDefined();
      expect(mockGenerateContent).not.toHaveBeenCalled();
    });

    it('should invoke multimodal LLM and pass when invariants are satisfied', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const ctx = cleanCanvas.getContext('2d');
      ctx.fillStyle = '#404040';
      ctx.fillRect(0, 0, 100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      const mockResponse = {
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    targetReplaced: true,
                    noResidualPlaceholderArtifacts: true,
                    noDuplicateHumans: true,
                    compositionPreserved: true,
                    wardrobeMatched: true,
                    defects: [],
                    repairPromptDelta: null,
                    score: 98,
                    confidence: 0.95,
                  }),
                },
              ],
            },
          },
        ],
      };
      mockGenerateContent.mockResolvedValue(mockResponse);

      const report = await qaGate.inspectCharacterReplacement(cleanBuffer, {
        stepIndex: 1,
        targetColor: 'green',
        characterId: 'SARAH',
        wardrobe: 'navy dress',
      });

      expect(report.passed).toBe(true);
      expect(report.hardInvariants.targetReplaced).toBe(true);
      expect(report.defects).toHaveLength(0);
      expect(mockGenerateContent).toHaveBeenCalledTimes(1);
    });

    it('should fail when multimodal LLM reports invariant violations', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const ctx = cleanCanvas.getContext('2d');
      ctx.fillStyle = '#404040';
      ctx.fillRect(0, 0, 100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      const mockResponse = {
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    targetReplaced: true,
                    noResidualPlaceholderArtifacts: true,
                    noDuplicateHumans: false,
                    compositionPreserved: true,
                    wardrobeMatched: false,
                    defects: ['Duplicate human head rendered in background', 'Wardrobe is red shirt instead of navy dress'],
                    repairPromptDelta: 'Ensure only one instance of SARAH appears and wardrobe is navy dress.',
                    score: 60,
                    confidence: 0.9,
                  }),
                },
              ],
            },
          },
        ],
      };
      mockGenerateContent.mockResolvedValue(mockResponse);

      const report = await qaGate.inspectCharacterReplacement(cleanBuffer, {
        stepIndex: 1,
        targetColor: 'green',
        characterId: 'SARAH',
        wardrobe: 'navy dress',
      });

      expect(report.passed).toBe(false);
      expect(report.hardInvariants.noDuplicateHumans).toBe(false);
      expect(report.defects).toHaveLength(2);
      expect(report.repairPromptDelta).toContain('Ensure only one instance of SARAH appears');
    });

    it('should fail and synthesize repairPromptDelta when identity, orientation, scale, or prop invariants fail', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      mockGenerateContent.mockResolvedValue({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    targetReplaced: true,
                    noResidualPlaceholderArtifacts: true,
                    noDuplicateHumans: true,
                    compositionPreserved: true,
                    wardrobeMatched: true,
                    identityMatched: false,
                    orientationAndPoseMatched: false,
                    scaleAndFootprintMatched: false,
                    noDuplicatePropsOrHumans: false,
                    propsReplacedAndMatched: false,
                    noDuplicateProps: false,
                    defects: ['Character turned to face camera instead of 3/4 back-right', 'Extra decanter added on table'],
                    repairPromptDelta: null,
                    score: 45,
                    confidence: 0.92,
                  }),
                },
              ],
            },
          },
        ],
      });

      const report = await qaGate.inspectCharacterReplacement(cleanBuffer, {
        stepIndex: 1,
        targetColor: 'red',
        characterId: 'MILLER',
        wardrobe: 'rumpled tan trench coat',
        facingDirection: 'three-quarter back-right away from camera',
        screenSide: 'left',
        box2d: [0.1, 0.15, 0.45, 0.95],
        expectedTotalCharacters: 2,
        expectedProps: [
          {
            id: 'CRYSTAL_DECANTER',
            screenSide: 'right',
            box2d: [0.7, 0.5, 0.85, 0.8],
            referenceImage: cleanBuffer,
          },
        ],
      });

      expect(report.passed).toBe(false);
      expect(report.hardInvariants.identityMatched).toBe(false);
      expect(report.hardInvariants.orientationAndPoseMatched).toBe(false);
      expect(report.hardInvariants.scaleAndFootprintMatched).toBe(false);
      expect(report.hardInvariants.noDuplicatePropsOrHumans).toBe(false);
      expect(report.hardInvariants.propsReplacedAndMatched).toBe(false);
      expect(report.hardInvariants.noDuplicateProps).toBe(false);
      expect(report.repairPromptDelta).toContain("Match MILLER's exact facial bone structure");
      expect(report.repairPromptDelta).toContain("Lock MILLER's exact body and head orientation (three-quarter back-right away from camera)");
      expect(report.repairPromptDelta).toContain('Keep MILLER strictly at the exact 2D bounding box scale and depth plane');
      expect(report.repairPromptDelta).toContain('Render MILLER ONLY ONCE at the RED mannequin position');
      expect(report.repairPromptDelta).toContain('Upgrade 3D placeholder props in-place to match their reference designs');
    });
  });

  describe('inspectFinalShot', () => {
    it('should validate final shot and check character count', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      const mockResponse = {
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    characterCountDetected: 2,
                    passed: true,
                    defects: [],
                    score: 95,
                    confidence: 0.95,
                  }),
                },
              ],
            },
          },
        ],
      };
      mockGenerateContent.mockResolvedValue(mockResponse);

      const report = await qaGate.inspectFinalShot(cleanBuffer, {
        shotId: 'shot_001',
        expectedCharacters: [
          { id: 'SARAH', screenSide: 'left', wardrobe: 'navy dress' },
          { id: 'MARK', screenSide: 'right', wardrobe: 'charcoal suit' },
        ],
      });

      expect(report.passed).toBe(true);
      expect(report.characterCountExpected).toBe(2);
      expect(report.characterCountDetected).toBe(2);
      expect(report.defects).toHaveLength(0);
    });

    it('should normalize confidence values returned on 0-100 scale to 0.0-1.0', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      const mockResponse = {
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    characterCountDetected: 1,
                    passed: true,
                    defects: [],
                    score: 90,
                    confidence: 95, // 0-100 scale from LLM
                  }),
                },
              ],
            },
          },
        ],
      };
      mockGenerateContent.mockResolvedValue(mockResponse);

      const report = await qaGate.inspectFinalShot(cleanBuffer, {
        shotId: 'shot_001',
        expectedCharacters: [{ id: 'SARAH' }],
      });

      expect(report.passed).toBe(true);
      expect(report.confidence).toBe(0.95);
    });

    it('should fail final shot QA when identity, scale/orientation, prop replacement, or duplicate prop/character invariants fail', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      mockGenerateContent.mockResolvedValue({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    characterCountDetected: 2,
                    identityMatched: false,
                    scaleAndOrientationMatched: false,
                    propsReplacedAndMatched: false,
                    noDuplicateProps: false,
                    noDuplicateCharacters: false,
                    passed: true,
                    defects: ['Duplicate decanter on sideboard', 'MILLER shrunk smaller than 3D mannequin'],
                    repairPromptDelta: null,
                    score: 52,
                    confidence: 0.94,
                  }),
                },
              ],
            },
          },
        ],
      });

      const report = await qaGate.inspectFinalShot(cleanBuffer, {
        shotId: 'shot_017',
        beautyImage: cleanBuffer,
        expectedCharacters: [
          {
            id: 'MILLER',
            screenSide: 'left',
            wardrobe: 'tan trench coat',
            facingDirection: '3/4 front-right',
            box2d: [0.1, 0.1, 0.45, 0.95],
          },
        ],
        characterSheets: new Map([['MILLER', cleanBuffer]]),
        expectedProps: [
          {
            id: 'CRYSTAL_DECANTER',
            screenSide: 'right',
            box2d: [0.65, 0.45, 0.85, 0.85],
            referenceImage: cleanBuffer,
          },
        ],
      });

      expect(report.passed).toBe(false);
      expect(report.identityMatched).toBe(false);
      expect(report.scaleAndOrientationMatched).toBe(false);
      expect(report.propsReplacedAndMatched).toBe(false);
      expect(report.noDuplicateProps).toBe(false);
      expect(report.noDuplicateCharacters).toBe(false);
      expect(report.repairPromptDelta).toContain('Restore exact facial identity, hair, and wardrobe from the attached character reference sheets.');
      expect(report.repairPromptDelta).toContain('Replace any remaining solid-colored 3D prop proxies in-place');
    });

    it('should retry on transient 504 DEADLINE_EXCEEDED and fail-safe when QA gate remains unavailable', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const ctx = cleanCanvas.getContext('2d');
      ctx.fillStyle = '#404040';
      ctx.fillRect(0, 0, 100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      // First call fails with 504 DEADLINE_EXCEEDED, second succeeds
      mockGenerateContent
        .mockRejectedValueOnce(
          new Error('{"error":{"code":504,"message":"Deadline expired before operation could complete.","status":"DEADLINE_EXCEEDED"}}')
        )
        .mockResolvedValueOnce({
          candidates: [
            {
              content: {
                parts: [
                  {
                    text: JSON.stringify({
                      targetReplaced: true,
                      noResidualPlaceholderArtifacts: true,
                      noDuplicateHumans: true,
                      compositionPreserved: true,
                      wardrobeMatched: true,
                      defects: [],
                      repairPromptDelta: null,
                      score: 96,
                      confidence: 0.95,
                    }),
                  },
                ],
              },
            },
          ],
        });

      const retryReport = await qaGate.inspectCharacterReplacement(cleanBuffer, {
        stepIndex: 1,
        targetColor: 'red',
        characterId: 'VANCE',
        wardrobe: 'charcoal blazer',
      });

      expect(retryReport.passed).toBe(true);
      expect(mockGenerateContent).toHaveBeenCalledTimes(2);

      // If all retries fail with 504 and deterministic pixel check passed, fail-safe (passed: true)
      mockGenerateContent.mockReset();
      mockGenerateContent.mockRejectedValue(
        new Error('{"error":{"code":504,"message":"Deadline expired before operation could complete.","status":"DEADLINE_EXCEEDED"}}')
      );

      const fallbackReport = await qaGate.inspectCharacterReplacement(cleanBuffer, {
        stepIndex: 1,
        targetColor: 'red',
        characterId: 'VANCE',
        wardrobe: 'charcoal blazer',
      });

      expect(fallbackReport.passed).toBe(true);
      expect(fallbackReport.defects[0]).toContain('QA gate unavailable:');
      expect(mockGenerateContent).toHaveBeenCalledTimes(3);
    });

    it('should mark existing 3D set props as EXISTING 3D SET MESH in inspectFinalShot prompt', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      mockGenerateContent.mockResolvedValue({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    characterCountDetected: 1,
                    passed: true,
                    propsReplacedAndMatched: true,
                    defects: [],
                    score: 98,
                    confidence: 0.96,
                  }),
                },
              ],
            },
          },
        ],
      });

      const report = await qaGate.inspectFinalShot(cleanBuffer, {
        shotId: 'shot_015',
        expectedCharacters: [{ id: 'VANCE', screenSide: 'left', wardrobe: 'blazer' }],
        expectedProps: [
          {
            id: 'WRIST_BRACE',
            screenSide: 'right',
            box2d: [0.64, 0.49, 0.72, 0.56],
            isExisting3DSetProp: true,
          },
        ],
      });

      expect(report.passed).toBe(true);
      const lastCallArg = mockGenerateContent.mock.calls[mockGenerateContent.mock.calls.length - 1][0];
      expect(lastCallArg.config.systemInstruction).toContain('EXISTING 3D SET MESH');
    });
  });

  describe('inspectVideoClipFrames', () => {
    it('should fail when burned-in subtitles are detected on video frames', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      const mockResponse = {
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    passed: false,
                    noFourthWallBreak: true,
                    silentListenerMouthClosed: true,
                    noDuplicateHumans: true,
                    noSubtitlesOrTextOverlays: false,
                    defects: ['Burned-in white subtitle text appears across the bottom of the frame'],
                    repairPromptDelta: 'Remove all burned-in subtitles, captions, and on-screen text overlays.',
                    score: 40,
                    confidence: 0.98,
                  }),
                },
              ],
            },
          },
        ],
      };
      mockGenerateContent.mockResolvedValue(mockResponse);

      const report = await qaGate.inspectVideoClipFrames([cleanBuffer], {
        shotId: 'shot_006',
        shotType: 'CU',
        expectedLookDirection: 'frame_left',
        speakerId: 'MILLER',
        hasDialogue: true,
        expectedCharacters: [{ id: 'MILLER', screenSide: 'center', posture: 'standing' }],
      });

      expect(report.passed).toBe(false);
      expect(report.noSubtitlesOrTextOverlays).toBe(false);
      expect(report.defects).toContain('Burned-in white subtitle text appears across the bottom of the frame');
      expect(report.repairPromptDelta).toContain('Remove all burned-in subtitles');
    });

    it('should fail when a stationary character walks across the room or stands up compared to Frame 1', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      mockGenerateContent.mockResolvedValue({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    passed: true,
                    noFourthWallBreak: true,
                    silentListenerMouthClosed: true,
                    noDuplicateHumans: true,
                    noSubtitlesOrTextOverlays: true,
                    stationaryPostureAndPositionPreserved: false,
                    defects: ['MILLER walked from screen left across to screen right despite being locked stationary'],
                    repairPromptDelta: null,
                    score: 50,
                    confidence: 0.95,
                  }),
                },
              ],
            },
          },
        ],
      });

      const report = await qaGate.inspectVideoClipFrames([cleanBuffer], {
        shotId: 'shot_015',
        shotType: 'MS',
        expectedLookDirection: 'frame_right',
        speakerId: 'MILLER',
        hasDialogue: true,
        expectedCharacters: [{ id: 'MILLER', screenSide: 'left', posture: 'standing' }],
        startFrameImage: cleanBuffer,
        stationaryCharacterIds: ['MILLER'],
      });

      expect(report.passed).toBe(false);
      expect(report.stationaryPostureAndPositionPreserved).toBe(false);
      expect(report.repairPromptDelta).toContain('Keep MILLER planted in a stationary posture at their exact starting floor coordinates from frame 1');
    });

    it('should include final_frame_reference and movingCharacterIds rule when a character walks across zones', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      mockGenerateContent.mockResolvedValue({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    passed: true,
                    noFourthWallBreak: true,
                    silentListenerMouthClosed: true,
                    noDuplicateHumans: true,
                    noSubtitlesOrTextOverlays: true,
                    stationaryPostureAndPositionPreserved: true,
                    defects: [],
                    repairPromptDelta: null,
                    score: 98,
                    confidence: 0.96,
                  }),
                },
              ],
            },
          },
        ],
      });

      const report = await qaGate.inspectVideoClipFrames([cleanBuffer], {
        shotId: 'shot_018',
        shotType: '2S',
        expectedLookDirection: 'frame_left',
        speakerId: 'JULIAN',
        hasDialogue: true,
        expectedCharacters: [
          { id: 'MILLER', screenSide: 'left', posture: 'standing' },
          { id: 'JULIAN', screenSide: 'right', posture: 'standing' },
        ],
        startFrameImage: cleanBuffer,
        endFrameImage: cleanBuffer,
        stationaryCharacterIds: ['MILLER'],
        movingCharacterIds: ['JULIAN'],
      });

      expect(report.passed).toBe(true);
      const lastCallArg = mockGenerateContent.mock.calls[mockGenerateContent.mock.calls.length - 1][0];
      expect(lastCallArg.config.systemInstruction).toContain('Stationary Place-Locked Characters: MILLER.');
      expect(lastCallArg.config.systemInstruction).toContain('Active Walking / Repositioning Characters: JULIAN.');
      const textParts = lastCallArg.contents[0].parts
        .filter((p: any) => typeof p.text === 'string')
        .map((p: any) => p.text);
      expect(textParts.some((t: string) => t.includes('final_frame_reference'))).toBe(true);
    });

    it('should force stationaryPostureAndPositionPreserved=false when defects report a superimposed close-up face overlay and sanitize anchored-in-profile repair deltas', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      mockGenerateContent.mockResolvedValue({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    passed: false,
                    noFourthWallBreak: true,
                    silentListenerMouthClosed: true,
                    noDuplicateHumans: true,
                    noSubtitlesOrTextOverlays: true,
                    stationaryPostureAndPositionPreserved: true,
                    defects: ['Superimposed close-up face overlay interrupting unified shot scale'],
                    repairPromptDelta:
                      'Maintain a single unified medium shot composition matching frame_0_reference continuously. Keep the seated character anchored in profile at the desk.',
                    score: 100,
                    confidence: 1,
                  }),
                },
              ],
            },
          },
        ],
      });

      const report = await qaGate.inspectVideoClipFrames([cleanBuffer], {
        shotId: 'shot_004',
        shotType: 'MS',
        expectedLookDirection: 'frame_left',
        hasDialogue: false,
        expectedCharacters: [{ id: 'DANA', screenSide: 'center', posture: 'sitting' }],
        startFrameImage: cleanBuffer,
        stationaryCharacterIds: ['DANA'],
      });

      expect(report.passed).toBe(false);
      expect(report.stationaryPostureAndPositionPreserved).toBe(false);
      expect(report.repairPromptDelta).not.toContain('anchored in profile');
      expect(report.repairPromptDelta).toContain('anchored in their exact frame_0_reference posture and 3/4 orientation');
      expect(report.score).toBe(75);
    });

    it('uses interactingCharacters limb-insert rule, includes JSON schema & scoring rubric, normalizes/clamps score, and retries AbortError', async () => {
      const cleanBuffer = createCanvas(80, 80).toBuffer('image/png');

      // 1. Limb-interaction INSERT passes when Frame 1 interacting limb is preserved and normalizes fractional score
      mockGenerateContent.mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    passed: true,
                    noFourthWallBreak: true,
                    silentListenerMouthClosed: true,
                    noDuplicateHumans: true,
                    noSubtitlesOrTextOverlays: true,
                    stationaryPostureAndPositionPreserved: true,
                    defects: [],
                    repairPromptDelta: null,
                    score: 0.72,
                    confidence: 94,
                  }),
                },
              ],
            },
          },
        ],
      });

      const limbReport = await qaGate.inspectVideoClipFrames([cleanBuffer], {
        shotId: 'shot_037',
        shotType: 'INSERT',
        hasDialogue: false,
        expectedCharacters: [],
        interactingCharacters: ['ELENA'],
        startFrameImage: cleanBuffer,
      });

      const limbCall = mockGenerateContent.mock.calls[mockGenerateContent.mock.calls.length - 1][0];
      expect(limbCall.config.systemInstruction).toContain('macro prop + interacting-limb INSERT');
      expect(limbCall.config.systemInstruction).toContain('interacting limb(s) ONLY: ELENA');
      expect(limbCall.config.systemInstruction).not.toContain('0-HUMAN still-life prop shot');
      expect(limbCall.config.systemInstruction).toContain('SCORING & SEVERITY RULES:');
      expect(limbCall.config.systemInstruction).toContain('"score": number');
      expect(limbReport.passed).toBe(true);
      expect(limbReport.score).toBe(72);
      expect(limbReport.confidence).toBeCloseTo(0.94, 5);

      // 2. Omitted score on a failed report clamps strictly below 100 based on failed invariants
      mockGenerateContent.mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    passed: false,
                    noFourthWallBreak: false,
                    silentListenerMouthClosed: true,
                    noDuplicateHumans: false,
                    noSubtitlesOrTextOverlays: true,
                    stationaryPostureAndPositionPreserved: true,
                    defects: ['Extra hand enters and stares at lens'],
                    repairPromptDelta: 'Keep only one hand in frame',
                  }),
                },
              ],
            },
          },
        ],
      });

      const clampedFailReport = await qaGate.inspectVideoClipFrames([cleanBuffer], {
        shotId: 'shot_054',
        shotType: 'INSERT',
        expectedCharacters: [],
        interactingCharacters: ['ELENA'],
        startFrameImage: cleanBuffer,
      });
      expect(clampedFailReport.passed).toBe(false);
      expect(clampedFailReport.score).toBe(50);

      // 3. AbortError from 60s timeout triggers transient retry instead of silent fail-open
      vi.useFakeTimers();
      const abortErr = Object.assign(new Error('This operation was aborted'), { name: 'AbortError' });
      mockGenerateContent
        .mockRejectedValueOnce(abortErr)
        .mockResolvedValueOnce({
          candidates: [
            {
              content: {
                parts: [
                  {
                    text: JSON.stringify({
                      passed: true,
                      noFourthWallBreak: true,
                      silentListenerMouthClosed: true,
                      noDuplicateHumans: true,
                      noSubtitlesOrTextOverlays: true,
                      stationaryPostureAndPositionPreserved: true,
                      defects: [],
                      repairPromptDelta: null,
                      score: 91,
                      confidence: 0.96,
                    }),
                  },
                ],
              },
            },
          ],
        });

      const retryPromise = qaGate.inspectVideoClipFrames([cleanBuffer], {
        shotId: 'shot_067',
        shotType: 'CU',
        expectedLookDirection: 'frame_left',
        expectedCharacters: [{ id: 'DANIEL', screenSide: 'left', posture: 'sitting' }],
      });
      await vi.advanceTimersByTimeAsync(1500);
      const recoveredReport = await retryPromise;
      vi.useRealTimers();

      expect(recoveredReport.passed).toBe(true);
      expect(recoveredReport.score).toBe(91);
      expect(recoveredReport.confidence).toBe(0.96);
    });

    it('should attach priorStyledReference and enforce sequential shot-to-shot headgear/wardrobe continuity during inspectCharacterReplacement', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');
      const priorStyledBuf = Buffer.from('prior-styled-shot-002');

      mockGenerateContent.mockResolvedValue({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    targetReplaced: true,
                    noResidualPlaceholderArtifacts: true,
                    noDuplicateHumans: true,
                    compositionPreserved: true,
                    wardrobeMatched: false,
                    identityMatched: true,
                    orientationAndPoseMatched: true,
                    scaleAndFootprintMatched: true,
                    noDuplicatePropsOrHumans: true,
                    propsReplacedAndMatched: true,
                    noDuplicateProps: true,
                    defects: ['DANA headset missing on left ear compared to previous styled shot'],
                    repairPromptDelta: '',
                    score: 55,
                    confidence: 0.96,
                  }),
                },
              ],
            },
          },
        ],
      });

      const report = await qaGate.inspectCharacterReplacement(cleanBuffer, {
        stepIndex: 1,
        targetColor: 'red',
        characterId: 'DANA',
        wardrobe:
          'tailored charcoal blazer over a dark slate crew-neck top and a sleek silver dual-ear over-ear broadcast headset with silver earcups covering both ears and a brushed-aluminum boom mic',
        posture: 'sitting',
        characterSheet: cleanBuffer,
        inputImage: cleanBuffer,
        priorStyledReference: priorStyledBuf,
      });

      expect(report.passed).toBe(false);
      expect(report.hardInvariants.wardrobeMatched).toBe(false);
      expect(report.repairPromptDelta).toContain('OVER BOTH EARS');
      expect(report.repairPromptDelta).toContain('matching the previous styled shot reference');

      const lastCallArg = mockGenerateContent.mock.calls[mockGenerateContent.mock.calls.length - 1][0];
      expect(lastCallArg.config.systemInstruction).toContain('PREVIOUS STYLED SHOT REFERENCE');
      const textParts = lastCallArg.contents[0].parts
        .filter((p: any) => typeof p.text === 'string')
        .map((p: any) => p.text);
      expect(
        textParts.some((t: string) =>
          t.includes('PREVIOUS STYLED SHOT REFERENCE FOR SEQUENTIAL SHOT-TO-SHOT CONTINUITY OF DANA')
        )
      ).toBe(true);
    });

    it('should fail QA and synthesize lighting repairPromptDelta when lightingConsistent is false', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const ctx = cleanCanvas.getContext('2d');
      ctx.fillStyle = '#404040';
      ctx.fillRect(0, 0, 100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');

      mockGenerateContent.mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    targetReplaced: true,
                    noResidualPlaceholderArtifacts: true,
                    noDuplicateHumans: true,
                    compositionPreserved: true,
                    wardrobeMatched: true,
                    identityMatched: true,
                    orientationAndPoseMatched: true,
                    scaleAndFootprintMatched: true,
                    noDuplicatePropsOrHumans: true,
                    propsReplacedAndMatched: true,
                    noDuplicateProps: true,
                    lightingConsistent: false,
                    defects: ['Facial lighting flipped from cool 4000K fluorescent to warm amber tungsten compared to prior shot'],
                    repairPromptDelta: null,
                    score: 62,
                    confidence: 0.9,
                  }),
                },
              ],
            },
          },
        ],
      });

      const stepReport = await qaGate.inspectCharacterReplacement(cleanBuffer, {
        stepIndex: 1,
        targetColor: 'red',
        characterId: 'COLE',
        wardrobe: 'charcoal wool chore jacket',
        priorStyledReference: cleanBuffer,
      });

      expect(stepReport.passed).toBe(false);
      expect(stepReport.hardInvariants.lightingConsistent).toBe(false);
      expect(stepReport.repairPromptDelta).toMatch(/lighting|color temperature|Kelvin/i);

      mockGenerateContent.mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    characterCountDetected: 1,
                    passed: true,
                    identityMatched: true,
                    scaleAndOrientationMatched: true,
                    propsReplacedAndMatched: true,
                    noDuplicateProps: true,
                    noDuplicateCharacters: true,
                    lightingConsistent: false,
                    defects: ['Room exposure and facial color temperature drifted significantly from reference shot'],
                    repairPromptDelta: null,
                    score: 64,
                    confidence: 0.9,
                  }),
                },
              ],
            },
          },
        ],
      });

      const finalReport = await qaGate.inspectFinalShot(cleanBuffer, {
        shotId: 'shot_018',
        expectedCharacters: [{ id: 'COLE', screenSide: 'center' }],
        referenceImage: cleanBuffer,
      });

      expect(finalReport.passed).toBe(false);
      expect(finalReport.lightingConsistent).toBe(false);
      expect(finalReport.repairPromptDelta).toMatch(/lighting|color temperature|Kelvin/i);
    });

    it('evaluates beat body dressing conditions against reference sheet default state (both active and GONE overrides)', async () => {
      const cleanCanvas = createCanvas(100, 100);
      const cleanBuffer = cleanCanvas.toBuffer('image/png');
      const goneCondition =
        'Previously removed dressing [OLD_RIB_TAPE] is GONE — bare skin / natural bruising ONLY; NO medical tape, NO bandage wrap, NO chest gauze attached';

      mockGenerateContent.mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    targetReplaced: true,
                    noResidualPlaceholderArtifacts: true,
                    noDuplicateHumans: true,
                    compositionPreserved: true,
                    wardrobeMatched: true,
                    defects: [],
                    repairPromptDelta: null,
                    score: 96,
                    confidence: 0.95,
                  }),
                },
              ],
            },
          },
        ],
      });

      await qaGate.inspectCharacterReplacement(cleanBuffer, {
        stepIndex: 1,
        targetColor: 'green',
        characterId: 'DANIEL',
        wardrobe: 'shirtless, gray sweatpants',
        condition: goneCondition,
        characterSheet: cleanBuffer,
      });

      const stepCall = mockGenerateContent.mock.calls[0][0];
      expect(stepCall.config.systemInstruction).toContain(
        "OVERRIDES the reference sheet's default torso/dressing state",
      );
      expect(stepCall.config.systemInstruction).toMatch(
        /never penalize omitting a reference-sheet dressing marked GONE\/removed/i,
      );
      const stepUserText = stepCall.contents[0].parts.map((p: any) => p.text || '').join('\n');
      expect(stepUserText).toContain('OVERRIDES reference sheet default state');
      expect(stepUserText).toContain(goneCondition);

      mockGenerateContent.mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    characterCountDetected: 1,
                    passed: true,
                    identityMatched: true,
                    scaleAndOrientationMatched: true,
                    propsReplacedAndMatched: true,
                    noDuplicateProps: true,
                    noDuplicateCharacters: true,
                    lightingConsistent: true,
                    defects: [],
                    repairPromptDelta: null,
                    score: 95,
                    confidence: 0.95,
                  }),
                },
              ],
            },
          },
        ],
      });

      await qaGate.inspectFinalShot(cleanBuffer, {
        shotId: 'shot_031',
        expectedCharacters: [
          {
            id: 'DANIEL',
            screenSide: 'left',
            wardrobe: 'shirtless, gray sweatpants',
            condition: goneCondition,
          },
        ],
        characterSheets: new Map([['DANIEL', cleanBuffer]]),
      });

      const finalCall = mockGenerateContent.mock.calls[1][0];
      expect(finalCall.config.systemInstruction).toContain(
        'beat condition/dressing (OVERRIDES reference sheet default state)'
      );
      const finalUserText = finalCall.contents[0].parts.map((p: any) => p.text || '').join('\n');
      expect(finalUserText).toContain(goneCondition);
    });

    it('normalizes 0-1 fractional QA scores to 0-100 integers, injects propsHeld into inspectFinalShot, distinguishes warnings from blocking defects, and omits legacy noir examples', async () => {
      const cleanBuffer = Buffer.from('fake-img');
      mockGenerateContent.mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    characterCountDetected: 1,
                    passed: true,
                    identityMatched: true,
                    scaleAndOrientationMatched: true,
                    propsReplacedAndMatched: true,
                    noDuplicateProps: true,
                    noDuplicateCharacters: true,
                    lightingConsistent: true,
                    defects: [],
                    warnings: ['Slight specular softness on background drywall'],
                    repairPromptDelta: null,
                    score: 0.85,
                    confidence: 92,
                  }),
                },
              ],
            },
          },
        ],
      });

      const report = await qaGate.inspectFinalShot(cleanBuffer, {
        shotId: 'shot_010',
        expectedCharacters: [
          {
            id: 'DANIEL',
            screenSide: 'center',
            wardrobe: 'shirtless, gray sweatpants',
            propsHeld: ['CONFESSION_LETTER'],
          },
        ],
        characterSheets: new Map([['DANIEL', cleanBuffer]]),
      });

      const call = mockGenerateContent.mock.calls[0][0];
      expect(call.config.systemInstruction).toContain('actively held props (REQUIRED in hands)');
      expect(call.config.systemInstruction).not.toMatch(/\bdecanters\b|\bwine bottles\b|\bcandlesticks\b/i);
      const finalPartsText = call.contents[0].parts.map((p: any) => p.text || '').join('\n');
      expect(finalPartsText).toContain('actively held props (REQUIRED in hands): CONFESSION_LETTER');
      expect(report.passed).toBe(true);
      expect(report.score).toBe(85);
      expect(report.confidence).toBeCloseTo(0.92, 5);
      expect(report.warnings).toEqual(['Slight specular softness on background drywall']);
      expect(report.defects).toEqual([]);

      // Also verify score = 1 normalizes to 100 and score = 0 stays 0 in Step QA as well
      mockGenerateContent.mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    targetReplaced: true,
                    noResidualPlaceholderArtifacts: true,
                    noDuplicateHumans: true,
                    compositionPreserved: true,
                    wardrobeMatched: true,
                    defects: [],
                    repairPromptDelta: null,
                    score: 1,
                    confidence: 1,
                  }),
                },
              ],
            },
          },
        ],
      });
      const stepReport = await qaGate.inspectCharacterReplacement(cleanBuffer, {
        stepIndex: 1,
        targetColor: 'green',
        characterId: 'DANIEL',
        wardrobe: 'shirtless, gray sweatpants',
      });
      expect(stepReport.score).toBe(100);
      expect(mockGenerateContent.mock.calls[1][0].config.systemInstruction).not.toMatch(
        /\bdecanters\b|\bwine bottles\b|\bcandlesticks\b/i
      );
    });
  });

  describe('Gemini Decision 1 Tier-0 Pre-Gate', () => {
    const createCleanPng = () => {
      const canvas = createCanvas(64, 64);
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#606060';
      ctx.fillRect(0, 0, 64, 64);
      return canvas.toBuffer('image/png');
    };

    const mockAllNoulPass = (keys: string[], noul = 0.94, confidence = 0.94, qualityScore = 3.8) => {
      const answers: Record<string, any> = {
        qualityScore: {
          type: 'score',
          score: qualityScore,
          legend: { '0': 'Unusable', '4': 'Flawless' },
          probabilities: { '4': 0.85, '3': 0.15 },
          confidence: 0.85,
        },
      };
      for (const k of keys) {
        answers[k] = { type: 'noul', noul, confidence };
      }
      return {
        answers,
        usage: { total_input_tokens: 512, total_output_tokens: 0, total_tokens: 512 },
      };
    };

    it('fast-paths step QA pass without calling generateContent', async () => {
      const mockDecisionsCreate = vi.fn().mockResolvedValue(
        mockAllNoulPass([
          'targetReplaced',
          'noResidualPlaceholderArtifacts',
          'noDuplicateHumans',
          'compositionPreserved',
          'wardrobeMatched',
          'identityMatched',
          'orientationAndPoseMatched',
          'scaleAndFootprintMatched',
          'noDuplicatePropsOrHumans',
          'propsReplacedAndMatched',
          'noDuplicateProps',
          'lightingConsistent',
        ]),
      );
      (GoogleGenAI as any).mockImplementation(function () {
        return {
          models: { generateContent: mockGenerateContent },
          decisions: { create: mockDecisionsCreate },
        };
      });

      const gate = new VisualQAGate({ provider: 'gemini', apiKey: 'test-key' });
      const report = await gate.inspectCharacterReplacement(createCleanPng(), {
        stepIndex: 1,
        targetColor: 'green',
        characterId: 'ALICE',
        wardrobe: 'navy suit',
      });

      expect(mockDecisionsCreate).toHaveBeenCalledTimes(1);
      expect(mockGenerateContent).not.toHaveBeenCalled();
      expect(report.passed).toBe(true);
      expect(report.score).toBe(95);
      expect(report.confidence).toBe(0.94);
      expect(report.repairPromptDelta).toBeNull();
    });

    it('escalates step QA to generateContent with focus hints when a noul check fails', async () => {
      const passing = mockAllNoulPass([
        'targetReplaced',
        'noResidualPlaceholderArtifacts',
        'noDuplicateHumans',
        'compositionPreserved',
        'wardrobeMatched',
        'identityMatched',
        'orientationAndPoseMatched',
        'scaleAndFootprintMatched',
        'noDuplicatePropsOrHumans',
        'propsReplacedAndMatched',
        'noDuplicateProps',
        'lightingConsistent',
      ]);
      passing.answers.wardrobeMatched = { type: 'noul', noul: 0.18, confidence: 0.82 };

      const mockDecisionsCreate = vi.fn().mockResolvedValue(passing);
      mockGenerateContent.mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    targetReplaced: true,
                    noResidualPlaceholderArtifacts: true,
                    noDuplicateHumans: true,
                    compositionPreserved: true,
                    wardrobeMatched: false,
                    defects: ['Missing dual-ear headset'],
                    repairPromptDelta: 'Add dual-ear headset over both ears.',
                    score: 65,
                    confidence: 0.9,
                  }),
                },
              ],
            },
          },
        ],
      });
      (GoogleGenAI as any).mockImplementation(function () {
        return {
          models: { generateContent: mockGenerateContent },
          decisions: { create: mockDecisionsCreate },
        };
      });

      const gate = new VisualQAGate({ provider: 'gemini', apiKey: 'test-key' });
      const report = await gate.inspectCharacterReplacement(createCleanPng(), {
        stepIndex: 1,
        targetColor: 'green',
        characterId: 'ALICE',
        wardrobe: 'black headset over both ears',
      });

      expect(mockDecisionsCreate).toHaveBeenCalledTimes(1);
      expect(mockGenerateContent).toHaveBeenCalledTimes(1);
      const genParts = mockGenerateContent.mock.calls[0][0].contents[0].parts;
      expect(genParts[genParts.length - 1].text).toContain('wardrobeMatched (P=0.18)');
      expect(report.passed).toBe(false);
      expect(report.repairPromptDelta).toBe('Add dual-ear headset over both ears.');
    });

    it('escalates when confidence is below decisionUncertainFloor even if noul passes', async () => {
      const mockDecisionsCreate = vi.fn().mockResolvedValue(
        mockAllNoulPass(
          [
            'framingMatched',
            'characterCountExact',
            'identityMatched',
            'scaleAndOrientationMatched',
            'propsReplacedAndMatched',
            'noDuplicateProps',
            'noDuplicateCharacters',
            'lightingConsistent',
          ],
          0.72,
          0.72, // below default 0.75 floor
        ),
      );
      mockGenerateContent.mockResolvedValueOnce({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    characterCountDetected: 1,
                    passed: true,
                    defects: [],
                    warnings: [],
                    score: 90,
                    confidence: 0.9,
                  }),
                },
              ],
            },
          },
        ],
      });
      (GoogleGenAI as any).mockImplementation(function () {
        return {
          models: { generateContent: mockGenerateContent },
          decisions: { create: mockDecisionsCreate },
        };
      });

      const gate = new VisualQAGate({ provider: 'gemini', apiKey: 'test-key' });
      const report = await gate.inspectFinalShot(createCleanPng(), {
        shotId: 'shot_01',
        expectedCharacters: [{ id: 'ALICE' }],
      });

      expect(mockDecisionsCreate).toHaveBeenCalledTimes(1);
      expect(mockGenerateContent).toHaveBeenCalledTimes(1);
      expect(report.passed).toBe(true);
    });

    it('fast-paths final shot QA and video mid-frame QA when all checks pass confidently', async () => {
      const mockDecisionsCreate = vi
        .fn()
        .mockResolvedValueOnce(
          mockAllNoulPass(
            [
              'framingMatched',
              'characterCountExact',
              'identityMatched',
              'scaleAndOrientationMatched',
              'propsReplacedAndMatched',
              'noDuplicateProps',
              'noDuplicateCharacters',
              'lightingConsistent',
            ],
            0.95,
            0.95,
            4.0,
          ),
        )
        .mockResolvedValueOnce(
          mockAllNoulPass(
            [
              'noFourthWallBreak',
              'silentListenerMouthClosed',
              'noDuplicateHumans',
              'noSubtitlesOrTextOverlays',
              'stationaryPostureAndPositionPreserved',
            ],
            0.92,
            0.92,
            3.5,
          ),
        );
      (GoogleGenAI as any).mockImplementation(function () {
        return {
          models: { generateContent: mockGenerateContent },
          decisions: { create: mockDecisionsCreate },
        };
      });

      const gate = new VisualQAGate({ provider: 'gemini', apiKey: 'test-key' });
      const shotReport = await gate.inspectFinalShot(createCleanPng(), {
        shotId: 'shot_02',
        expectedCharacters: [{ id: 'ALICE' }],
      });
      const videoReport = await gate.inspectVideoClipFrames([createCleanPng()], {
        shotId: 'shot_02',
        expectedCharacters: [{ id: 'ALICE', screenSide: 'left', posture: 'seated' }],
      });

      expect(mockDecisionsCreate).toHaveBeenCalledTimes(2);
      expect(mockGenerateContent).not.toHaveBeenCalled();
      expect(shotReport.passed).toBe(true);
      expect(shotReport.score).toBe(100);
      expect(videoReport.passed).toBe(true);
      expect(videoReport.score).toBe(88);
    });

    it('bypasses decisions.create when useDecisionGate=false and falls back on Decision API errors', async () => {
      const mockDecisionsCreate = vi.fn().mockRejectedValue(new Error('400 INVALID_ARGUMENT'));
      mockGenerateContent.mockResolvedValue({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    passed: true,
                    defects: [],
                    score: 92,
                    confidence: 0.9,
                  }),
                },
              ],
            },
          },
        ],
      });
      (GoogleGenAI as any).mockImplementation(function () {
        return {
          models: { generateContent: mockGenerateContent },
          decisions: { create: mockDecisionsCreate },
        };
      });

      const disabledGate = new VisualQAGate({
        provider: 'gemini',
        apiKey: 'test-key',
        useDecisionGate: false,
      });
      await disabledGate.inspectVideoClipFrames([createCleanPng()], {
        shotId: 'shot_03',
        expectedCharacters: [{ id: 'ALICE' }],
      });
      expect(mockDecisionsCreate).not.toHaveBeenCalled();
      expect(mockGenerateContent).toHaveBeenCalledTimes(1);

      const fallbackGate = new VisualQAGate({ provider: 'gemini', apiKey: 'test-key' });
      const fallbackRes = await fallbackGate.inspectVideoClipFrames([createCleanPng()], {
        shotId: 'shot_04',
        expectedCharacters: [{ id: 'ALICE' }],
      });
      expect(mockDecisionsCreate).toHaveBeenCalledTimes(1);
      expect(mockGenerateContent).toHaveBeenCalledTimes(2);
      expect(fallbackRes.passed).toBe(true);
    });

    it('uses gemini-decision-2 pre-gate even when provider is ollama, passing clean frames with 0 Ollama calls', async () => {
      const mockDecisionsCreate = vi.fn().mockResolvedValue({
        answers: {
          targetReplaced: { type: 'noul', noul: 0.96, confidence: 0.95 },
          noResidualPlaceholderArtifacts: { type: 'noul', noul: 0.97, confidence: 0.95 },
          noDuplicateHumans: { type: 'noul', noul: 0.98, confidence: 0.95 },
          compositionPreserved: { type: 'noul', noul: 0.95, confidence: 0.92 },
          wardrobeMatched: { type: 'noul', noul: 0.94, confidence: 0.91 },
          identityMatched: { type: 'noul', noul: 0.94, confidence: 0.92 },
          orientationAndPoseMatched: { type: 'noul', noul: 0.95, confidence: 0.93 },
          scaleAndFootprintMatched: { type: 'noul', noul: 0.93, confidence: 0.9 },
          noDuplicatePropsOrHumans: { type: 'noul', noul: 0.98, confidence: 0.96 },
          propsReplacedAndMatched: { type: 'noul', noul: 0.95, confidence: 0.92 },
          noDuplicateProps: { type: 'noul', noul: 0.97, confidence: 0.95 },
          lightingConsistent: { type: 'noul', noul: 0.94, confidence: 0.9 },
          qualityScore: { type: 'score', choice: 4, expectedValue: 4.4, confidence: 0.9 },
        },
      });
      (GoogleGenAI as any).mockImplementation(function () {
        return {
          models: { generateContent: mockGenerateContent },
          decisions: { create: mockDecisionsCreate },
        };
      });

      const hybridOllamaGate = new VisualQAGate({
        provider: 'ollama',
        apiKey: 'test-key',
        model: 'gemma4:26b',
      });
      const res = await hybridOllamaGate.inspectCharacterReplacement(createCleanPng(), {
        stepIndex: 1,
        targetColor: 'red',
        characterId: 'ALICE',
        wardrobe: 'blue coat',
      });

      expect(res.passed).toBe(true);
      expect(mockDecisionsCreate).toHaveBeenCalledTimes(1);
      expect(mockGenerateContent).not.toHaveBeenCalled();
      expect(mockOllamaChat).not.toHaveBeenCalled();
    });
  });

  describe('Ollama QA Provider & Image Preprocessing', () => {
    const createPng = (w = 64, h = 64) => {
      const canvas = createCanvas(w, h);
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#555555';
      ctx.fillRect(0, 0, w, h);
      return canvas.toBuffer('image/png');
    };

    it('downscales large 1920x1080 frames to <=1024px wide and stamps a top banner above the image', async () => {
      const gate = new VisualQAGate({ provider: 'ollama', model: 'gemma4:26b', useDecisionGate: false });
      const bigPng = createPng(1920, 1080);

      const b64 = await gate.prepareOllamaImage(bigPng, 'IMAGE 1: SHOT TO EVALUATE');
      const outBuf = Buffer.from(b64, 'base64');
      // Expect JPEG header (FF D8 FF) when JPEG encoder is available
      expect(outBuf[0]).toBe(0xff);
      expect(outBuf[1]).toBe(0xd8);

      const decoded = await loadImage(outBuf);
      expect(decoded.width).toBe(1024);
      // Original scaled height = 576, plus banner >= 28px above the frame
      expect(decoded.height).toBeGreaterThan(576);
      expect(decoded.height).toBeLessThan(650);
    });

    it('inspectCharacterReplacement with ollama sends preprocessed images, inputImage, JSON schema object, and think=false', async () => {
      mockOllamaChat.mockResolvedValueOnce({
        message: {
          content: JSON.stringify({
            targetReplaced: true,
            noResidualPlaceholderArtifacts: true,
            noDuplicateHumans: true,
            compositionPreserved: true,
            wardrobeMatched: true,
            defects: [],
            repairPromptDelta: null,
            score: 94,
            confidence: 0.92,
          }),
        },
      });

      const gate = new VisualQAGate({ provider: 'ollama', model: 'gemma4:26b', useDecisionGate: false });
      const img = createPng(120, 80);
      const report = await gate.inspectCharacterReplacement(img, {
        stepIndex: 1,
        targetColor: 'red',
        characterId: 'MIRIAM',
        wardrobe: 'grey blazer',
        inputImage: img,
        characterSheet: img,
      });

      expect(report.passed).toBe(true);
      expect(mockOllamaChat).toHaveBeenCalledTimes(1);
      const callArg = mockOllamaChat.mock.calls[0][0];
      expect(callArg.model).toBe('gemma4:26b');
      expect(callArg.think).toBe(false);
      expect(callArg.format).toMatchObject({ type: 'object', properties: expect.any(Object) });
      // stepImage + inputImage + characterSheet
      expect(callArg.messages[1].images).toHaveLength(3);
      expect(callArg.messages[1].content).toContain('PREVIOUS STEP');
      expect(callArg.messages[1].content).toContain('CHARACTER REF SHEET');
    });

    it('inspectCharacterReplacement with muse-glimmer-1.5 sends think="low" and pins options.num_ctx from OLLAMA_CONTEXT_LENGTH', async () => {
      const prevCtx = process.env.OLLAMA_CONTEXT_LENGTH;
      process.env.OLLAMA_CONTEXT_LENGTH = '32768';
      try {
        mockOllamaChat.mockResolvedValueOnce({
          message: {
            content: JSON.stringify({
              targetReplaced: true,
              noResidualPlaceholderArtifacts: true,
              noDuplicateHumans: true,
              compositionPreserved: true,
              wardrobeMatched: true,
              defects: [],
              repairPromptDelta: null,
              score: 91,
              confidence: 0.9,
            }),
          },
        });

        const gate = new VisualQAGate({ provider: 'ollama', model: 'muse-glimmer-1.5', useDecisionGate: false });
        const img = createPng(120, 80);
        const report = await gate.inspectCharacterReplacement(img, {
          stepIndex: 1,
          targetColor: 'red',
          characterId: 'MIRIAM',
          wardrobe: 'grey blazer',
          inputImage: img,
        });

        expect(report.passed).toBe(true);
        const callArg = mockOllamaChat.mock.calls[0][0];
        expect(callArg.model).toBe('muse-glimmer-1.5');
        expect(callArg.think).toBe('low');
        expect(callArg.options).toEqual({ num_ctx: 32768 });
      } finally {
        if (prevCtx === undefined) delete process.env.OLLAMA_CONTEXT_LENGTH;
        else process.env.OLLAMA_CONTEXT_LENGTH = prevCtx;
      }
    });

    it('inspectFinalShot runs Decision pre-gate before Ollama and escalates to Ollama without "No QA provider available"', async () => {
      const mockDecisionsCreate = vi
        .fn()
        // Call 1: confident pass -> 0 Ollama calls
        .mockResolvedValueOnce({
          answers: {
            framingMatched: { type: 'noul', noul: 0.95, confidence: 0.95 },
            characterCountExact: { type: 'noul', noul: 0.96, confidence: 0.95 },
            identityMatched: { type: 'noul', noul: 0.94, confidence: 0.92 },
            scaleAndOrientationMatched: { type: 'noul', noul: 0.95, confidence: 0.93 },
            propsReplacedAndMatched: { type: 'noul', noul: 0.95, confidence: 0.92 },
            noDuplicateProps: { type: 'noul', noul: 0.97, confidence: 0.95 },
            noDuplicateCharacters: { type: 'noul', noul: 0.98, confidence: 0.96 },
            lightingConsistent: { type: 'noul', noul: 0.94, confidence: 0.9 },
            qualityScore: { type: 'score', score: 4.0, confidence: 0.92 },
          },
        })
        // Call 2: low confidence -> escalates to Ollama
        .mockResolvedValueOnce({
          answers: {
            framingMatched: { type: 'noul', noul: 0.85, confidence: 0.6 },
            characterCountExact: { type: 'noul', noul: 0.96, confidence: 0.95 },
            identityMatched: { type: 'noul', noul: 0.94, confidence: 0.92 },
            scaleAndOrientationMatched: { type: 'noul', noul: 0.95, confidence: 0.93 },
            propsReplacedAndMatched: { type: 'noul', noul: 0.95, confidence: 0.92 },
            noDuplicateProps: { type: 'noul', noul: 0.97, confidence: 0.95 },
            noDuplicateCharacters: { type: 'noul', noul: 0.98, confidence: 0.96 },
            lightingConsistent: { type: 'noul', noul: 0.94, confidence: 0.9 },
            qualityScore: { type: 'score', score: 3.5, confidence: 0.8 },
          },
        });
      (GoogleGenAI as any).mockImplementation(function () {
        return {
          models: { generateContent: mockGenerateContent },
          decisions: { create: mockDecisionsCreate },
        };
      });
      mockOllamaChat.mockResolvedValueOnce({
        message: {
          content: JSON.stringify({
            characterCountDetected: 1,
            passed: true,
            defects: [],
            warnings: [],
            score: 91,
            confidence: 0.9,
          }),
        },
      });

      const gate = new VisualQAGate({
        provider: 'ollama',
        apiKey: 'test-key',
        model: 'gemma4:26b',
      });
      const img = createPng(80, 60);

      const fastPass = await gate.inspectFinalShot(img, {
        shotId: 'shot_01',
        expectedCharacters: [{ id: 'MIRIAM' }],
      });
      expect(fastPass.passed).toBe(true);
      expect(mockDecisionsCreate).toHaveBeenCalledTimes(1);
      expect(mockOllamaChat).not.toHaveBeenCalled();

      const escalated = await gate.inspectFinalShot(img, {
        shotId: 'shot_02',
        expectedCharacters: [{ id: 'MIRIAM' }],
        inputBeautyImage: img,
      });
      expect(escalated.passed).toBe(true);
      expect(escalated.score).toBe(91);
      expect(mockDecisionsCreate).toHaveBeenCalledTimes(2);
      expect(mockOllamaChat).toHaveBeenCalledTimes(1);
      expect(mockOllamaChat.mock.calls[0][0].think).toBe(false);
      expect(mockOllamaChat.mock.calls[0][0].format).toMatchObject({ type: 'object' });
      expect(mockOllamaChat.mock.calls[0][0].messages[1].content).toContain('framingMatched');
    });

    it('inspectVideoClipFrames runs Decision pre-gate before Ollama and escalates cleanly to Ollama', async () => {
      const mockDecisionsCreate = vi
        .fn()
        .mockResolvedValueOnce({
          answers: {
            noFourthWallBreak: { type: 'noul', noul: 0.95, confidence: 0.94 },
            silentListenerMouthClosed: { type: 'noul', noul: 0.96, confidence: 0.94 },
            noDuplicateHumans: { type: 'noul', noul: 0.97, confidence: 0.95 },
            noSubtitlesOrTextOverlays: { type: 'noul', noul: 0.98, confidence: 0.96 },
            stationaryPostureAndPositionPreserved: { type: 'noul', noul: 0.95, confidence: 0.94 },
            qualityScore: { type: 'score', score: 3.5, confidence: 0.9 },
          },
        })
        .mockResolvedValueOnce({
          answers: {
            noFourthWallBreak: { type: 'noul', noul: 0.25, confidence: 0.9 },
            silentListenerMouthClosed: { type: 'noul', noul: 0.96, confidence: 0.94 },
            noDuplicateHumans: { type: 'noul', noul: 0.97, confidence: 0.95 },
            noSubtitlesOrTextOverlays: { type: 'noul', noul: 0.98, confidence: 0.96 },
            stationaryPostureAndPositionPreserved: { type: 'noul', noul: 0.95, confidence: 0.94 },
            qualityScore: { type: 'score', score: 1.0, confidence: 0.9 },
          },
        });
      (GoogleGenAI as any).mockImplementation(function () {
        return {
          models: { generateContent: mockGenerateContent },
          decisions: { create: mockDecisionsCreate },
        };
      });
      mockOllamaChat.mockResolvedValueOnce({
        message: {
          content: JSON.stringify({
            passed: false,
            noFourthWallBreak: false,
            silentListenerMouthClosed: true,
            noDuplicateHumans: true,
            noSubtitlesOrTextOverlays: true,
            stationaryPostureAndPositionPreserved: true,
            defects: ['Character stared directly at camera lens'],
            repairPromptDelta: 'Keep eyeline toward conversation partner frame_left.',
            score: 55,
            confidence: 0.93,
          }),
        },
      });

      const gate = new VisualQAGate({
        provider: 'ollama',
        apiKey: 'test-key',
        model: 'gemma4:26b',
      });
      const img = createPng(80, 60);

      const fastPass = await gate.inspectVideoClipFrames([img], {
        shotId: 'shot_v1',
        expectedCharacters: [{ id: 'MIRIAM', screenSide: 'right', posture: 'sitting' }],
      });
      expect(fastPass.passed).toBe(true);
      expect(mockOllamaChat).not.toHaveBeenCalled();

      const escalated = await gate.inspectVideoClipFrames([img], {
        shotId: 'shot_v2',
        expectedCharacters: [{ id: 'MIRIAM', screenSide: 'right', posture: 'sitting' }],
        startFrameImage: img,
      });
      expect(escalated.passed).toBe(false);
      expect(escalated.noFourthWallBreak).toBe(false);
      expect(escalated.defects).toContain('Character stared directly at camera lens');
      expect(mockOllamaChat).toHaveBeenCalledTimes(1);
      expect(mockOllamaChat.mock.calls[0][0].messages[1].images).toHaveLength(2);
    });

    it('skips text-only OllamaDecisionProvider (nimble) for visual QA without calling /v1/systemone', async () => {
      const fetchSpy = vi.spyOn(globalThis, 'fetch');
      try {
        const stepPassJson = JSON.stringify({
          targetReplaced: true,
          noResidualPlaceholderArtifacts: true,
          noDuplicateHumans: true,
          compositionPreserved: true,
          wardrobeMatched: true,
          defects: [],
          repairPromptDelta: null,
          score: 95,
          confidence: 0.94,
        });
        mockOllamaChat
          .mockResolvedValueOnce({ message: { content: stepPassJson } })
          .mockResolvedValueOnce({ message: { content: stepPassJson } });

        const img = createPng(80, 60);
        const nimbleDecision = new OllamaDecisionProvider({ model: 'nimble' });

        const gateExplicit = new VisualQAGate({
          provider: 'ollama',
          model: 'gemma4:26b',
          decisionProvider: nimbleDecision,
        });
        const r1 = await gateExplicit.inspectCharacterReplacement(img, {
          stepIndex: 1,
          targetColor: 'red',
          characterId: 'SONIA',
          wardrobe: 'grey blazer',
        });
        expect(r1.passed).toBe(true);

        const gateByType = new VisualQAGate({
          provider: 'ollama',
          model: 'gemma4:26b',
          decisionProviderType: 'ollama',
          decisionModel: 'nimble',
        });
        const r2 = await gateByType.inspectCharacterReplacement(img, {
          stepIndex: 1,
          targetColor: 'blue',
          characterId: 'BEN',
          wardrobe: 'apron',
        });
        expect(r2.passed).toBe(true);

        expect(fetchSpy).not.toHaveBeenCalled();
        expect(mockOllamaChat).toHaveBeenCalledTimes(2);
      } finally {
        fetchSpy.mockRestore();
      }
    });
  });

  describe('Gemini 4 Implicit Context Caching Layout', () => {
    const createCleanPng = () => {
      const canvas = createCanvas(64, 64);
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#505050';
      ctx.fillRect(0, 0, 64, 64);
      return canvas.toBuffer('image/png');
    };

    it('keeps systemInstruction byte-identical across character step QA calls and orders canonical sheets before candidate stepImage', async () => {
      const img = createCleanPng();
      const stepPass = {
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    targetReplaced: true,
                    noResidualPlaceholderArtifacts: true,
                    noDuplicateHumans: true,
                    compositionPreserved: true,
                    wardrobeMatched: true,
                    defects: [],
                    repairPromptDelta: null,
                    score: 96,
                    confidence: 0.95,
                  }),
                },
              ],
            },
          },
        ],
      };
      mockGenerateContent.mockResolvedValueOnce(stepPass).mockResolvedValueOnce(stepPass);

      const gate = new VisualQAGate({ provider: 'gemini', apiKey: 'test-key', useDecisionGate: false });
      await gate.inspectCharacterReplacement(img, {
        stepIndex: 1,
        targetColor: 'red',
        characterId: 'ALICE',
        wardrobe: 'red coat',
        characterSheet: Buffer.from('alice-sheet'),
        inputImage: Buffer.from('prev-step'),
        expectedProps: [
          { id: 'Z_PROP', referenceImage: Buffer.from('z-prop') },
          { id: 'A_PROP', referenceImage: Buffer.from('a-prop') },
        ],
      });
      await gate.inspectCharacterReplacement(img, {
        stepIndex: 2,
        targetColor: 'blue',
        characterId: 'BOB',
        wardrobe: 'navy suit',
        characterSheet: Buffer.from('bob-sheet'),
        inputImage: Buffer.from('prev-step-2'),
      });

      const call1 = mockGenerateContent.mock.calls[0][0];
      const call2 = mockGenerateContent.mock.calls[1][0];
      expect(call1.config.systemInstruction).toBe(call2.config.systemInstruction);

      const call1TextLabels = call1.contents[0].parts
        .filter((p: any) => typeof p.text === 'string')
        .map((p: any) => p.text);
      const charIdx = call1TextLabels.findIndex((t: string) => t.includes('CANONICAL CHARACTER REFERENCE SHEET FOR ALICE'));
      const propAIdx = call1TextLabels.findIndex((t: string) => t.includes('CANONICAL PROP REFERENCE SHEET FOR A_PROP'));
      const propZIdx = call1TextLabels.findIndex((t: string) => t.includes('CANONICAL PROP REFERENCE SHEET FOR Z_PROP'));
      const prevIdx = call1TextLabels.findIndex((t: string) => t.includes('PREVIOUS STEP BEFORE REPLACEMENT'));
      const candIdx = call1TextLabels.findIndex((t: string) => t.includes('CURRENT STEP RESULT - TO EVALUATE'));

      expect(charIdx).toBeGreaterThanOrEqual(0);
      expect(propAIdx).toBeGreaterThan(charIdx);
      expect(propZIdx).toBeGreaterThan(propAIdx);
      expect(prevIdx).toBeGreaterThan(propZIdx);
      expect(candIdx).toBeGreaterThan(prevIdx);
      expect(candIdx).toBe(call1TextLabels.length - 2); // trailing user prompt text comes last
    });

    it('keeps systemInstruction byte-identical across final shot QA calls, sorts sheets before finalImage, and preserves Ollama context', async () => {
      const img = createCleanPng();
      const finalPassJson = JSON.stringify({
        characterCountDetected: 1,
        passed: true,
        identityMatched: true,
        scaleAndOrientationMatched: true,
        propsReplacedAndMatched: true,
        noDuplicateProps: true,
        noDuplicateCharacters: true,
        lightingConsistent: true,
        defects: [],
        warnings: [],
        score: 95,
        confidence: 0.95,
      });
      mockGenerateContent
        .mockResolvedValueOnce({ candidates: [{ content: { parts: [{ text: finalPassJson }] } }] })
        .mockResolvedValueOnce({ candidates: [{ content: { parts: [{ text: finalPassJson }] } }] });

      const geminiGate = new VisualQAGate({ provider: 'gemini', apiKey: 'test-key', useDecisionGate: false });
      await geminiGate.inspectFinalShot(img, {
        shotId: 'shot_001',
        cameraFraming: 'MS',
        expectedCharacters: [
          { id: 'ZARA', screenSide: 'left', wardrobe: 'coat' },
          { id: 'ADAM', screenSide: 'right', wardrobe: 'jacket' },
        ],
        characterSheets: new Map([
          ['ZARA', Buffer.from('zara-sheet')],
          ['ADAM', Buffer.from('adam-sheet')],
        ]),
        expectedProps: [
          { id: 'PROP_B', screenSide: 'center', referenceImage: Buffer.from('pb') },
          { id: 'PROP_A', screenSide: 'left', referenceImage: Buffer.from('pa') },
        ],
        inputBeautyImage: Buffer.from('beauty-1'),
      });
      await geminiGate.inspectFinalShot(img, {
        shotId: 'shot_002',
        cameraFraming: 'CU',
        expectedCharacters: [{ id: 'ADAM', screenSide: 'center', wardrobe: 'jacket' }],
        characterSheets: new Map([['ADAM', Buffer.from('adam-sheet')]]),
      });

      const call1 = mockGenerateContent.mock.calls[0][0];
      const call2 = mockGenerateContent.mock.calls[1][0];
      expect(call1.config.systemInstruction).toBe(call2.config.systemInstruction);

      const labels = call1.contents[0].parts
        .filter((p: any) => typeof p.text === 'string')
        .map((p: any) => p.text);
      const adamIdx = labels.findIndex((t: string) => t.includes('CANONICAL CHARACTER REFERENCE SHEET FOR ADAM'));
      const zaraIdx = labels.findIndex((t: string) => t.includes('CANONICAL CHARACTER REFERENCE SHEET FOR ZARA'));
      const propAIdx = labels.findIndex((t: string) => t.includes('CANONICAL PROP REFERENCE SHEET FOR PROP_A'));
      const propBIdx = labels.findIndex((t: string) => t.includes('CANONICAL PROP REFERENCE SHEET FOR PROP_B'));
      const beautyIdx = labels.findIndex((t: string) => t.includes('ORIGINAL PREVIS BEAUTY RENDER'));
      const candIdx = labels.findIndex((t: string) => t.includes('FINAL PRODUCTION SHOT - TO EVALUATE'));

      expect(adamIdx).toBe(0);
      expect(zaraIdx).toBeGreaterThan(adamIdx);
      expect(propAIdx).toBeGreaterThan(zaraIdx);
      expect(propBIdx).toBeGreaterThan(propAIdx);
      expect(beautyIdx).toBeGreaterThan(propBIdx);
      expect(candIdx).toBeGreaterThan(beautyIdx);
      expect(candIdx).toBe(labels.length - 2);

      // Verify Ollama branch still receives expected character & framing context
      mockOllamaChat.mockResolvedValueOnce({ message: { content: finalPassJson } });
      const ollamaGate = new VisualQAGate({ provider: 'ollama', model: 'gemma4:26b', useDecisionGate: false });
      await ollamaGate.inspectFinalShot(img, {
        shotId: 'shot_003',
        cameraFraming: 'OTS',
        expectedCharacters: [{ id: 'ADAM', screenSide: 'left', wardrobe: 'jacket' }],
      });
      const ollamaUserContent = mockOllamaChat.mock.calls[0][0].messages[1].content;
      expect(ollamaUserContent).toContain('Expected character count: 1');
      expect(ollamaUserContent).toContain('- ADAM: screen side "left"');
      expect(ollamaUserContent).toContain('Expected camera shot type: OTS');
    });

    it('disables Gemini 4 cache writes on video_qa, <2 shared refs, and warm repeats (with miss invalidation)', async () => {
      const img = createCleanPng();
      const stepPassJson = JSON.stringify({
        targetReplaced: true,
        noResidualPlaceholderArtifacts: true,
        noDuplicateHumans: true,
        compositionPreserved: true,
        wardrobeMatched: true,
        identityMatched: true,
        orientationAndPoseMatched: true,
        scaleAndFootprintMatched: true,
        noDuplicatePropsOrHumans: true,
        propsReplacedAndMatched: true,
        noDuplicateProps: true,
        lightingConsistent: true,
        repairPromptDelta: null,
        defects: [],
        score: 95,
        confidence: 0.95,
      });
      const videoPassJson = JSON.stringify({
        noFourthWallBreak: true,
        silentListenerMouthClosed: true,
        noDuplicateHumans: true,
        noSubtitlesOrTextOverlays: true,
        stationaryPostureAndPositionPreserved: true,
        repairPromptDelta: null,
        defects: [],
        score: 95,
        confidence: 0.95,
      });

      mockGenerateContent
        // 1. video_qa: always OFF on Gemini 4
        .mockResolvedValueOnce({ candidates: [{ content: { parts: [{ text: videoPassJson }] } }] })
        // 2. step_qa with 1 ref (<2): OFF
        .mockResolvedValueOnce({ candidates: [{ content: { parts: [{ text: stepPassJson }] } }] })
        // 3. step_qa with 2 refs (cold): AUTO (no cacheControl)
        .mockResolvedValueOnce({
          candidates: [{ content: { parts: [{ text: stepPassJson }] } }],
          usageMetadata: { promptTokenCount: 5000, cachedContentTokenCount: 0 },
        })
        // 4. step_qa with same 2 refs (warm): OFF, reports 0 cached -> invalidates warm key
        .mockResolvedValueOnce({
          candidates: [{ content: { parts: [{ text: stepPassJson }] } }],
          usageMetadata: { promptTokenCount: 5000, cachedContentTokenCount: 0 },
        })
        // 5. step_qa after eviction invalidation: re-primes (AUTO)
        .mockResolvedValueOnce({
          candidates: [{ content: { parts: [{ text: stepPassJson }] } }],
          usageMetadata: { promptTokenCount: 5000, cachedContentTokenCount: 0 },
        });

      const gate = new VisualQAGate({
        provider: 'gemini',
        model: 'gemini-helium',
        apiKey: 'test-key',
        useDecisionGate: false,
      });

      await gate.inspectVideoClipFrames([img], {
        shotId: 'shot_001',
        expectedCharacters: [],
        startFrameImage: img,
      });

      await gate.inspectCharacterReplacement(img, {
        stepIndex: 0,
        targetColor: 'red',
        characterId: 'ADAM',
        characterSheet: Buffer.from('adam-sheet'),
      });

      const sharedCtx = {
        stepIndex: 0,
        targetColor: 'red',
        characterId: 'ADAM',
        characterSheet: Buffer.from('adam-sheet'),
        expectedProps: [{ id: 'PROP_A', referenceImage: Buffer.from('prop-a') }],
      };
      await gate.inspectCharacterReplacement(img, sharedCtx);
      await gate.inspectCharacterReplacement(img, sharedCtx);
      await gate.inspectCharacterReplacement(img, sharedCtx);

      expect(mockGenerateContent).toHaveBeenCalledTimes(5);
      expect(mockGenerateContent.mock.calls[0][0].config.httpOptions?.extraBody).toEqual({
        cacheControl: { mode: 'OFF' },
      });
      expect(mockGenerateContent.mock.calls[1][0].config.httpOptions?.extraBody).toEqual({
        cacheControl: { mode: 'OFF' },
      });
      expect(mockGenerateContent.mock.calls[2][0].config.httpOptions?.extraBody).toBeUndefined();
      expect(mockGenerateContent.mock.calls[3][0].config.httpOptions?.extraBody).toEqual({
        cacheControl: { mode: 'OFF' },
      });
      expect(mockGenerateContent.mock.calls[4][0].config.httpOptions?.extraBody).toBeUndefined();
    });

    it('enforces closed-mouth silentListenerMouthClosed check on 1-character silent/VO shots in both Decision and Gemini paths', async () => {
      const img = createCleanPng();
      const decisionEval = vi.fn().mockResolvedValue({
        answers: {
          noFourthWallBreak: { answer: 'yes', confidence: 0.99 },
          silentListenerMouthClosed: { answer: 'yes', confidence: 0.99 },
          noDuplicateHumans: { answer: 'yes', confidence: 0.99 },
          noSubtitlesOrTextOverlays: { answer: 'yes', confidence: 0.99 },
          stationaryPostureAndPositionPreserved: { answer: 'yes', confidence: 0.99 },
          qualityScore: { score: 4, confidence: 0.95 },
        },
      });
      const decisionGate = new VisualQAGate({
        provider: 'gemini',
        apiKey: 'test-key',
        useDecisionGate: true,
        decisionProvider: {
          isAvailable: () => true,
          supportsVision: () => true,
          evaluate: decisionEval,
        } as any,
      });

      await decisionGate.inspectVideoClipFrames([img], {
        shotId: 'shot_038',
        shotType: 'CU',
        hasDialogue: false,
        expectedCharacters: [{ id: 'HASSAN_CALLAHAN', screenSide: 'center', posture: 'standing' }],
      });
      const questions = decisionEval.mock.calls[0][1];
      expect(questions.silentListenerMouthClosed.instructions).toContain('ZERO on-screen speakers');

      mockGenerateContent.mockClear();
      mockGenerateContent.mockResolvedValueOnce({
        text: JSON.stringify({
          passed: false,
          noFourthWallBreak: true,
          silentListenerMouthClosed: false,
          noDuplicateHumans: true,
          noSubtitlesOrTextOverlays: true,
          stationaryPostureAndPositionPreserved: true,
          defects: ['Character mouth opens as if talking during off-screen VO.'],
          repairPromptDelta: 'Keep lips gently sealed and jaw relaxed.',
          score: 50,
          confidence: 0.92,
        }),
      });
      const geminiOnlyGate = new VisualQAGate({
        provider: 'gemini',
        apiKey: 'test-key',
        useDecisionGate: false,
      });
      const res = await geminiOnlyGate.inspectVideoClipFrames([img], {
        shotId: 'shot_038',
        shotType: 'CU',
        hasDialogue: false,
        expectedCharacters: [{ id: 'HASSAN_CALLAHAN', screenSide: 'center', posture: 'standing' }],
      });
      const sysPrompt = String(mockGenerateContent.mock.calls[0][0].config.systemInstruction);
      expect(sysPrompt).toContain('Active On-Screen Speaker: NONE');
      expect(sysPrompt).toContain('ZERO on-screen speakers');
      expect(res.silentListenerMouthClosed).toBe(false);
      expect(res.passed).toBe(false);
    });
  });

  describe('ComfyUI Qwen 3.5 QA provider', () => {
    function createMockComfyVision() {
      return {
        analyzeImages: vi.fn(),
        unloadIfUsed: vi.fn().mockResolvedValue(undefined),
      };
    }

    it('inspects character replacement steps via composite grid and delegates onBeforeComfyCall + unloadIfUsed', async () => {
      const mockComfy = createMockComfyVision();
      const onBeforeComfyCall = vi.fn().mockResolvedValue(undefined);
      mockComfy.analyzeImages.mockResolvedValueOnce(
        '<think>checking panel 1</think>\n```json\n' +
          JSON.stringify({
            targetReplaced: true,
            noResidualPlaceholderArtifacts: true,
            noDuplicateHumans: true,
            compositionPreserved: true,
            wardrobeMatched: true,
            identityMatched: true,
            orientationAndPoseMatched: true,
            scaleAndFootprintMatched: true,
            noDuplicatePropsOrHumans: true,
            propsReplacedAndMatched: true,
            noDuplicateProps: true,
            lightingConsistent: true,
            defects: [],
            repairPromptDelta: null,
            score: 94,
            confidence: 0.91,
          }) +
          '\n```',
      );

      const gate = new VisualQAGate({
        provider: 'comfyui',
        useDecisionGate: false,
        comfyVisionProvider: mockComfy as any,
        onBeforeComfyCall,
      });

      const report = await gate.inspectCharacterReplacement(
        Buffer.from('candidate'),
        {
          stepIndex: 1,
          targetColor: 'green',
          characterId: 'ALICE',
          inputImage: Buffer.from('prev'),
          characterSheet: Buffer.from('sheet'),
          priorStyledReference: Buffer.from('prior'),
        },
      );

      expect(onBeforeComfyCall).toHaveBeenCalledTimes(1);
      expect(mockComfy.analyzeImages).toHaveBeenCalledTimes(1);
      const [items, prompt, opts] = mockComfy.analyzeImages.mock.calls[0];
      expect(items).toHaveLength(4);
      expect(items[0].label).toContain('PANEL 1');
      expect(prompt).toContain('composite contact sheet');
      expect(opts).toMatchObject({ maxLength: 1024, temperature: 0.15 });
      expect(report.passed).toBe(true);
      expect(report.score).toBe(94);

      await gate.unloadIfUsed();
      expect(mockComfy.unloadIfUsed).toHaveBeenCalledTimes(1);
    });

    it('retries once with maxLength=1536 and a seed when Qwen 3.5 returns invalid JSON', async () => {
      const mockComfy = createMockComfyVision();
      mockComfy.analyzeImages
        .mockResolvedValueOnce('{"characterCountDetected": 1, "passed": true') // truncated JSON
        .mockResolvedValueOnce(
          JSON.stringify({
            characterCountDetected: 1,
            passed: true,
            identityMatched: true,
            scaleAndOrientationMatched: true,
            propsReplacedAndMatched: true,
            noDuplicateProps: true,
            noDuplicateCharacters: true,
            lightingConsistent: true,
            repairPromptDelta: null,
            defects: [],
            warnings: [],
            score: 91,
            confidence: 0.88,
          }),
        );

      const gate = new VisualQAGate({
        provider: 'comfyui',
        useDecisionGate: false,
        comfyVisionProvider: mockComfy as any,
      });

      const report = await gate.inspectFinalShot(Buffer.from('final'), {
        shotId: 'shot_001',
        expectedCharacters: [{ id: 'ALICE', screenSide: 'center' }],
        inputBeautyImage: Buffer.from('beauty'),
      });

      expect(report.passed).toBe(true);
      expect(report.score).toBe(91);
      expect(mockComfy.analyzeImages).toHaveBeenCalledTimes(2);
      expect(mockComfy.analyzeImages.mock.calls[0][2]).toMatchObject({
        maxLength: 1024,
        temperature: 0.15,
      });
      const retryOpts = mockComfy.analyzeImages.mock.calls[1][2];
      expect(retryOpts.maxLength).toBe(1536);
      expect(retryOpts.temperature).toBe(0.1);
      expect(typeof retryOpts.seed).toBe('number');
    });

    it('inspects video clip frames via ComfyUI Qwen 3.5 and supports hybrid gemini-decision-2 pre-gate', async () => {
      const mockComfy = createMockComfyVision();
      const decisionEval = vi.fn().mockResolvedValueOnce({
        answers: {
          noFourthWallBreak: { type: 'noul', noul: 0.99, confidence: 0.99 },
          silentListenerMouthClosed: { type: 'noul', noul: 0.99, confidence: 0.99 },
          noDuplicateHumans: { type: 'noul', noul: 0.99, confidence: 0.99 },
          noSubtitlesOrTextOverlays: { type: 'noul', noul: 0.99, confidence: 0.99 },
          stationaryPostureAndPositionPreserved: { type: 'noul', noul: 0.99, confidence: 0.99 },
          qualityScore: { type: 'score', score: 4 },
        },
        usage: { total_input_tokens: 100, total_output_tokens: 0, total_tokens: 100 },
        model: 'gemini-decision-2',
      });
      const mockDecision = {
        isAvailable: () => true,
        supportsVision: () => true,
        evaluate: decisionEval,
      };

      const hybridGate = new VisualQAGate({
        provider: 'comfyui',
        comfyVisionProvider: mockComfy as any,
        decisionProvider: mockDecision as any,
        useDecisionGate: true,
      });

      const fastPass = await hybridGate.inspectVideoClipFrames(
        [Buffer.from('frame1')],
        {
          shotId: 'shot_010',
          shotType: 'CU',
          expectedCharacters: [{ id: 'ALICE', screenSide: 'center' }],
        },
      );
      expect(fastPass.passed).toBe(true);
      expect(fastPass.score).toBe(100);
      expect(decisionEval).toHaveBeenCalledTimes(1);
      expect(mockComfy.analyzeImages).not.toHaveBeenCalled();

      mockComfy.analyzeImages.mockResolvedValueOnce(
        JSON.stringify({
          passed: false,
          noFourthWallBreak: false,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          noSubtitlesOrTextOverlays: true,
          stationaryPostureAndPositionPreserved: true,
          defects: ['Subject stares directly into the camera lens.'],
          repairPromptDelta: 'Keep eyeline directed frame_left.',
          score: 65,
          confidence: 0.9,
        }),
      );

      const directGate = new VisualQAGate({
        provider: 'comfyui',
        useDecisionGate: false,
        comfyVisionProvider: mockComfy as any,
      });
      const videoRes = await directGate.inspectVideoClipFrames(
        [Buffer.from('f1'), Buffer.from('f2')],
        {
          shotId: 'shot_010',
          shotType: 'CU',
          startFrameImage: Buffer.from('start'),
          endFrameImage: Buffer.from('end'),
          expectedCharacters: [{ id: 'ALICE', screenSide: 'center' }],
        },
      );
      expect(videoRes.passed).toBe(false);
      expect(videoRes.noFourthWallBreak).toBe(false);
      expect(mockComfy.analyzeImages.mock.calls[0][0]).toHaveLength(4);
    });
  });
});
