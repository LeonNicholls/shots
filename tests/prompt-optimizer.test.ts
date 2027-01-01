import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import {
  PromptOptimizer,
  PromptOptimizationContext,
  sanitizeOptimizedVideoPrompt,
  sanitizeDialogueActionTimingWindow,
  restoreStrippedInlineDialogueTags,
  parseDirectorVideoPromptSections,
  assembleStructuredDirectorVideoPrompt,
} from '../src/pipeline/prompt-optimizer';
import {
  buildDirectorVideoPrompt,
  resolveCharacterEyelinePitch,
  computeMinimumDialogueShotDurationSeconds,
} from '../src/pipeline/director-orchestrator';
import { OmniFlashProvider } from '../src/pipelines/blender3d/providers/omni-flash-provider';
import { LLMProvider } from '../src/types/providers';
import { ImageModel } from '../src/types/image-model';
import { VideoModel } from '../src/types/video-model';
import path from 'node:path';
import fs from 'node:fs/promises';
import os from 'node:os';

describe('PromptOptimizer', () => {
  let mockLLM: LLMProvider;
  let testCacheDir: string;

  beforeEach(async () => {
    testCacheDir = path.join(os.tmpdir(), `prompt_opt_test_${Date.now()}_${Math.random().toString(36).slice(2)}`);
    await fs.mkdir(testCacheDir, { recursive: true });

    mockLLM = {
      apiKey: 'test-api-key',
      generateText: vi.fn().mockImplementation(async (prompt: string, systemInstruction?: string) => {
        if (systemInstruction?.includes('model="NANO-BANANA-2"')) {
          return 'A cinematic medium shot of a detective standing under dim streetlights. High detail, positive framing.';
        }
        if (systemInstruction?.includes('model="LTX-2.5"')) {
          return 'A steady push-in medium shot reveals a detective looking down a rainy alley. Streetlights flicker in the background.';
        }
        if (systemInstruction?.includes('model="MINIMAX-H3"')) {
          return 'How the reference pictures align with the target video — Picture 1 aligns with the 0.00-second mark.\n\nintegrated_multimodal_description: [Shot 1] ...\n\noverall_soundscape: Ambient rain.\n\nnon_diegetic_music: None.';
        }
        if (systemInstruction?.includes('model="VEO-3.1-FAST"')) {
          return 'Cinematic 35mm establishing shot of a dimly lit street. Atmospheric fog rolls in.';
        }
        if (systemInstruction?.includes('model="FLUX-2-DEV"')) {
          return 'Detective in charcoal grey suit standing under dim streetlights in heavy rain, shot on Hasselblad X2D, 80mm lens, f/2.8, atmospheric night lighting.';
        }
        return 'Optimized generic response';
      }),
      generateObject: vi.fn(),
    };
  });

  afterEach(async () => {
    await fs.rm(testCacheDir, { recursive: true, force: true });
  });

  describe('Guide Resolution', () => {
    it('should map Nano Banana image models to nanobanana guide', () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      expect(optimizer.resolveImageGuideKey(ImageModel.NANO_BANANA_2)).toBe('nanobanana');
      expect(optimizer.resolveImageGuideKey(ImageModel.NANO_BANANA_2_1)).toBe('nanobanana');
      expect(optimizer.resolveImageGuideKey(ImageModel.NANO_BANANA_3)).toBe('nanobanana');
      expect(optimizer.resolveImageGuideKey(ImageModel.NANO_BANANA_2_LITE)).toBe('nanobanana');
      expect(optimizer.resolveImageGuideKey('nano-banana-2')).toBe('nanobanana');
      expect(optimizer.resolveImageGuideKey('gemini-nano-banana-2.1')).toBe('nanobanana');
      expect(optimizer.resolveImageGuideKey('nano-banana-3')).toBe('nanobanana');
      expect(optimizer.resolveImageGuideKey('gemini-nano-banana-3')).toBe('nanobanana');
    });

    it('should map Flux image models to flux guide', () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      expect(optimizer.resolveImageGuideKey(ImageModel.FLUX_2_DEV)).toBe('flux');
      expect(optimizer.resolveImageGuideKey('flux-2-dev')).toBe('flux');
      expect(optimizer.resolveImageGuideKey('flux2-dev')).toBe('flux');
    });

    it('should return null guide key for Qwen Image 2.1 (built-in ComfyUI prompt enhancer)', () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      expect(optimizer.resolveImageGuideKey(ImageModel.QWEN_IMAGE_2_1)).toBeNull();
      expect(optimizer.resolveImageGuideKey('qwen-image-2.1')).toBeNull();
    });

    it('should map LTX video models to ltx guide', () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      expect(optimizer.resolveVideoGuideKey(VideoModel.LTX_2_3)).toBe('ltx');
      expect(optimizer.resolveVideoGuideKey(VideoModel.LTX_2_5)).toBe('ltx');
      expect(optimizer.resolveVideoGuideKey('ltx-2.5')).toBe('ltx');
    });

    it('should map MiniMax video models to minimax guide', () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      expect(optimizer.resolveVideoGuideKey(VideoModel.MINIMAX_H3)).toBe('minimax');
      expect(optimizer.resolveVideoGuideKey('minimax-h3')).toBe('minimax');
    });

    it('should map Omni Flash video models to omni-flash guide', () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      expect(optimizer.resolveVideoGuideKey(VideoModel.GEMINI_OMNI_1_2_FLASH)).toBe('omni-flash');
      expect(optimizer.resolveVideoGuideKey('gemini-omni-1.2-flash')).toBe('omni-flash');
      expect(optimizer.resolveVideoGuideKey(VideoModel.GEMINI_OMNI_1_1_FLASH)).toBe('omni-flash');
      expect(optimizer.resolveVideoGuideKey('gemini-omni-1.2-flash')).toBe('omni-flash');
      expect(optimizer.resolveVideoGuideKey(VideoModel.GEMINI_OMNI_FLASH)).toBe('omni-flash');
      expect(optimizer.resolveVideoGuideKey('gemini-omni-flash-preview')).toBe('omni-flash');
    });

    it('should map Veo video models to omni guide', () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      expect(optimizer.resolveVideoGuideKey(VideoModel.VEO_3_1_LITE)).toBe('omni');
      expect(optimizer.resolveVideoGuideKey(VideoModel.VEO_3_1_FAST)).toBe('omni');
      expect(optimizer.resolveVideoGuideKey(VideoModel.VEO_3_1)).toBe('omni');
      expect(optimizer.resolveVideoGuideKey('veo-3.1-fast')).toBe('omni');
    });
  });

  describe('Guide Loading', () => {
    it('should load real guide markdown from references/', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const ltxGuide = await optimizer.loadGuide('ltx');
      expect(ltxGuide).toContain('LTX');

      const minimaxGuide = await optimizer.loadGuide('minimax');
      expect(minimaxGuide).toContain('T2VA');

      const nanoBananaGuide = await optimizer.loadGuide('nanobanana');
      expect(nanoBananaGuide).toContain('Nano Banana');

      const fluxGuide = await optimizer.loadGuide('flux');
      expect(fluxGuide).toContain('FLUX.2');

      const omniGuide = await optimizer.loadGuide('omni');
      expect(omniGuide).toContain('Omni');

      const omniFlashGuide = await optimizer.loadGuide('omni-flash');
      expect(omniFlashGuide).toContain('Omni Flash');
    });

    it('should cache guide files in memory after first load', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const firstLoad = await optimizer.loadGuide('ltx');
      const secondLoad = await optimizer.loadGuide('ltx');
      expect(firstLoad).toBe(secondLoad);
    });
  });

  describe('Prompt Optimization', () => {
    it('should optimize image prompts with Nano Banana guide context', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const genericPrompt = 'Shot of a detective in rain. No cars.';
      const result = await optimizer.optimizeImagePrompt(genericPrompt, ImageModel.NANO_BANANA_2, {
        aspectRatio: '16:9',
        resolution: '2K',
      });

      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
      expect(result).toContain('detective standing under dim streetlights');

      const systemInstruction = (mockLLM.generateText as any).mock.calls[0][1];
      expect(systemInstruction).toContain('prompting_guide');
      expect(systemInstruction).toContain('Nano Banana');
      expect(systemInstruction).toContain('NEVER allow depiction or imitation of real public figures, celebrities, famous actors');
    });

    it('should optimize image prompts with Flux guide context', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const genericPrompt = 'Detective standing in rain at night.';
      const result = await optimizer.optimizeImagePrompt(genericPrompt, ImageModel.FLUX_2_DEV, {
        aspectRatio: '16:9',
        resolution: '2K',
      });

      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
      expect(result).toContain('Detective in charcoal grey suit');

      const systemInstruction = (mockLLM.generateText as any).mock.calls[0][1];
      expect(systemInstruction).toContain('prompting_guide');
      expect(systemInstruction).toContain('FLUX.2');
    });

    it('should skip external LLM optimization for Qwen Image 2.1 and return prompt verbatim', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const genericPrompt = 'Replace the green figure in image_1 with the man from image_2.';
      const result = await optimizer.optimizeImagePrompt(genericPrompt, ImageModel.QWEN_IMAGE_2_1, {
        aspectRatio: '16:9',
        resolution: '1K',
      });

      expect(mockLLM.generateText).not.toHaveBeenCalled();
      expect(result).toBe(genericPrompt);
    });

    it('should optimize video prompts with LTX guide context', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const genericPrompt = 'Camera pans right as character walks.';
      const result = await optimizer.optimizeVideoPrompt(genericPrompt, VideoModel.LTX_2_5, {
        aspectRatio: '16:9',
        durationSeconds: 4.0,
      });

      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
      expect(result).toContain('push-in medium shot reveals a detective');

      const systemInstruction = (mockLLM.generateText as any).mock.calls[0][1];
      expect(systemInstruction).toContain('LTX');
    });

    it('should optimize video prompts with MiniMax guide context', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const genericPrompt = 'Start at shot 1, character walks to table.';
      const result = await optimizer.optimizeVideoPrompt(genericPrompt, VideoModel.MINIMAX_H3, {
        durationSeconds: 5.0,
        hasStartFrame: true,
        hasEndFrame: true,
      });

      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
      expect(result).toContain('integrated_multimodal_description');
      expect(result).toContain('overall_soundscape');
    });

    it('should optimize video prompts with Omni/Veo guide context', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const genericPrompt = 'Establishing street view with fog.';
      const result = await optimizer.optimizeVideoPrompt(genericPrompt, VideoModel.VEO_3_1_FAST, {
        cameraMovement: 'static',
      });

      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
      expect(result).toContain('Cinematic 35mm establishing shot');
    });

    it('should return cached prompt when called with identical input', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const prompt = 'Generic prompt to be cached';
      const ctx: PromptOptimizationContext = { aspectRatio: '16:9' };

      const res1 = await optimizer.optimizeImagePrompt(prompt, ImageModel.NANO_BANANA_2, ctx);
      const res2 = await optimizer.optimizeImagePrompt(prompt, ImageModel.NANO_BANANA_2, ctx);

      expect(res1).toBe(res2);
      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
    });

    it('should persist optimized prompt to disk cache and hit disk cache across separate instances', async () => {
      const tempCacheDir = path.join(os.tmpdir(), `prompt_cache_test_${Date.now()}_${Math.random().toString(36).slice(2)}`);
      const optimizer1 = new PromptOptimizer(mockLLM, { cacheDir: tempCacheDir });
      const prompt = 'Unique prompt for disk cache test';
      const ctx: PromptOptimizationContext = { aspectRatio: '16:9', shotType: 'MCU' };

      // Instance 1 optimizes and writes to disk
      const res1 = await optimizer1.optimizeImagePrompt(prompt, ImageModel.NANO_BANANA_2, ctx);
      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);

      // Verify file was written to disk
      const files = await fs.readdir(tempCacheDir);
      expect(files.length).toBeGreaterThan(0);
      expect(files.some(f => f.endsWith('.json'))).toBe(true);

      // Instance 2 (with empty in-memory state) should hit disk cache without calling LLM
      const optimizer2 = new PromptOptimizer(mockLLM, { cacheDir: tempCacheDir });
      const res2 = await optimizer2.optimizeImagePrompt(prompt, ImageModel.NANO_BANANA_2, ctx);

      expect(res2).toBe(res1);
      expect(mockLLM.generateText).toHaveBeenCalledTimes(1); // Still 1, no second call

      // Cleanup
      await fs.rm(tempCacheDir, { recursive: true, force: true });
    });

    it('should return raw prompt immediately when optimization is disabled', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { enabled: false, cacheDir: testCacheDir });
      const genericPrompt = 'Raw un-optimized prompt';
      const result = await optimizer.optimizeImagePrompt(genericPrompt, ImageModel.NANO_BANANA_2);

      expect(result).toBe(genericPrompt);
      expect(mockLLM.generateText).not.toHaveBeenCalled();
    });

    it('should gracefully fallback to generic prompt if LLM throws persistent error', async () => {
      mockLLM.generateText = vi.fn().mockRejectedValue(new Error('Persistent non-transient error'));
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const genericPrompt = 'Fallback prompt if LLM fails';

      const result = await optimizer.optimizeImagePrompt(genericPrompt, ImageModel.NANO_BANANA_2);
      expect(result).toBe(genericPrompt);
    });

    it('should automatically retry on transient 503 high-demand errors and succeed when a retry resolves', async () => {
      mockLLM.generateText = vi.fn()
        .mockRejectedValueOnce(new Error('This model is currently experiencing high demand. (503)'))
        .mockResolvedValueOnce('Optimized prompt on attempt 2');

      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const result = await optimizer.optimizeImagePrompt('test prompt with retry', ImageModel.NANO_BANANA_2);

      expect(result).toBe('Optimized prompt on attempt 2');
      expect(mockLLM.generateText).toHaveBeenCalledTimes(2);
    });

    it('should strip markdown code fences from LLM responses', async () => {
      mockLLM.generateText = vi.fn().mockResolvedValue('```text\nOptimized prompt inside markdown fence\n```');
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });

      const result = await optimizer.optimizeImagePrompt('test prompt with markdown fences', ImageModel.NANO_BANANA_2);
      expect(result).toBe('Optimized prompt inside markdown fence');
    });

    it('should return empty prompt without invoking LLM if prompt is empty string', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const result = await optimizer.optimizeImagePrompt('', ImageModel.NANO_BANANA_2);
      expect(result).toBe('');
      expect(mockLLM.generateText).not.toHaveBeenCalled();
    });

    it('should format extra production context correctly in LLM user prompt', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      await optimizer.optimizeVideoPrompt('base prompt', VideoModel.LTX_2_3, {
        aspectRatio: '16:9',
        durationSeconds: 3.5,
        hasStartFrame: true,
        hasEndFrame: true,
        hasDialogue: true,
        speakerId: 'ALICE',
        dialogueText: 'Look out!',
        cameraMovement: 'Pan left',
        lighting: 'Warm key',
        palette: 'Teal & Orange',
        extraContext: 'Hero entrance',
      });

      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
      const userPrompt = (mockLLM.generateText as any).mock.calls[0][0];
      expect(userPrompt).toContain('Target Aspect Ratio: 16:9');
      expect(userPrompt).toContain('Target Duration: 3.50s');
      expect(userPrompt).toContain('Start Frame Image (Picture 1): Present');
      expect(userPrompt).toContain('End Frame Image (Picture 2): Present');
      expect(userPrompt).toContain('Dialogue (ON-SCREEN SPEAKER): ALICE is actively speaking on-camera while maintaining an off-axis eyeline toward their conversation partner (NEVER looking into the camera lens or facing the viewer). Their mouth, lips, and jaw MUST visibly articulate the spoken words: "Look out!"');
      expect(userPrompt).toContain('Camera Movement: Pan left');
      expect(userPrompt).toContain('Lighting: Warm key');
      expect(userPrompt).toContain('Palette: Teal & Orange');
      expect(userPrompt).toContain('Extra Context: Hero entrance');
    });

    it('should format characterPostures, shotType, on-screen speech and posture persistence rules for video prompts', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      await optimizer.optimizeVideoPrompt('base prompt', VideoModel.LTX_2_5, {
        shotType: 'MCU',
        hasDialogue: true,
        speakerId: 'LIEUTENANT',
        dialogueText: 'Just one more thing.',
        isSpeakerInFrame: true,
        characterPostures: {
          DR_VALENTINE: 'seated',
          LIEUTENANT: 'standing',
        },
      });

      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
      const userPrompt = (mockLLM.generateText as any).mock.calls[0][0];
      const systemInstruction = (mockLLM.generateText as any).mock.calls[0][1];

      expect(userPrompt).toContain('Shot Scale / Type: MCU');
      expect(userPrompt).toContain('Dialogue (ON-SCREEN SPEAKER): LIEUTENANT is actively speaking on-camera while maintaining an off-axis eyeline toward their conversation partner (NEVER looking into the camera lens or facing the viewer). Their mouth, lips, and jaw MUST visibly articulate the spoken words: "Just one more thing."');
      expect(userPrompt).toContain('Character Postures & Stances:');
      expect(userPrompt).toContain('DR_VALENTINE: seated (must remain seated in chair/seat throughout shot, do NOT stand up)');
      expect(userPrompt).toContain('LIEUTENANT: standing (maintains this stance)');
      expect(systemInstruction).toContain('ON-SCREEN DIALOGUE & SPEECH ARTICULATION: When the dialogue speaker is an in-frame visible character');
      expect(systemInstruction).toContain('OFF-SCREEN DIALOGUE: If the dialogue speaker is off-camera');
      expect(systemInstruction).toContain('FRAMING & SHOT SCALE FIDELITY: Strictly preserve the exact camera framing scale');
      expect(systemInstruction).toContain('POSTURE & SEATING PERSISTENCE: Strictly preserve character physical postures and stances');
      expect(systemInstruction).toContain('remain seated throughout the continuous shot without standing up');
      expect(systemInstruction).toContain('BACKGROUND & ARCHITECTURE FIDELITY: Strictly preserve the background architecture');
      expect(systemInstruction).toContain('NEVER hallucinate or invent windows, exterior glass, city skyline backdrops');
    });

    it('should format cameraBackdrop into BACKGROUND FIDELITY & ARCHITECTURAL TRUTH block', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      await optimizer.optimizeVideoPrompt(
        'Captain speaks at his desk.',
        VideoModel.LTX_2_5,
        {
          cameraBackdrop: {
            background_wall: 'East',
            visible_features: ['filing_cabinet', 'framed_certificate'],
            has_window: false,
            has_exterior_view: false,
            primary_lighting: 'fluorescent overhead with warm desk lamp spill',
          },
        }
      );

      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
      const userPrompt = (mockLLM.generateText as any).mock.calls[0][0];
      expect(userPrompt).toContain('[BACKGROUND FIDELITY & ARCHITECTURAL TRUTH]');
      expect(userPrompt).toContain('Framing is strictly against the East wall');
      expect(userPrompt).toContain('Visible background architecture & props: filing_cabinet, framed_certificate');
      expect(userPrompt).toContain('Framed against a SOLID interior partition wall with ZERO windows or exterior glass');
      expect(userPrompt).toContain('Primary lighting ambiance: fluorescent overhead with warm desk lamp spill');
      expect(userPrompt).toContain('Do NOT hallucinate windows, city skylines, or outdoor environments');
    });

    it('should distinguish two-way observation mirrors from exterior windows and inject hallucination_guards', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      await optimizer.optimizeVideoPrompt(
        'Suspect sits across the steel table.',
        VideoModel.LTX_2_5,
        {
          cameraBackdrop: {
            background_wall: 'North',
            visible_features: ['two_way_mirror', 'cinderblock_wall'],
            has_window: false,
            has_exterior_window: false,
            has_observation_mirror: true,
            has_exterior_view: false,
            primary_lighting: 'overhead fluorescent fixture',
            hallucination_guards: [
              'Windowless sealed interior room: DO NOT add exterior windows, blinds, sky, trees, or natural daylight.',
              'North wall glass is an interior two-way observation mirror reflecting the holding room interior.',
            ],
          },
        }
      );

      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
      const userPrompt = (mockLLM.generateText as any).mock.calls[0][0];
      expect(userPrompt).toContain('recessed interior two-way observation mirror reflecting the room interior (NOT an exterior window, sky, or outdoor view; ZERO exterior windows)');
      expect(userPrompt).toContain('Windowless sealed interior room: DO NOT add exterior windows, blinds, sky, trees, or natural daylight.');
      expect(userPrompt).not.toContain('Background contains dry sealed interior window panes');
    });

    it('should include 3-panel and neutral grey background rules for character turnaround sheets in system instructions', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      await optimizer.optimizeImagePrompt(
        'Create a professional character reference sheet of SARAH.',
        ImageModel.NANO_BANANA_2,
        { aspectRatio: '16:9' }
      );

      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
      const systemInstruction = (mockLLM.generateText as any).mock.calls[0][1];

      expect(systemInstruction).toContain('arranged into exactly three vertical panels side-by-side in a single horizontal row (16:9 ratio)');
      expect(systemInstruction).toContain('Left Panel: Standing neck-down figure with NO HEAD (COMPLETELY HEADLESS');
      expect(systemInstruction).toContain('Right Panel: A large, highly detailed 3/4-view close-up photographic head and face portrait on the right');
    });

    it('should include distributed style, discrete FOV, and observable muscle performance rules in system instructions', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      await optimizer.optimizeVideoPrompt(
        'A tense dialogue scene between two detectives.',
        VideoModel.LTX_2_5,
        {
          fovDegrees: 47,
          cameraSpeedKmh: 4,
          operatorAxisDeg: 135,
          lightingContinuity: 'shadow side key from left',
          atmospherePercent: 30,
          characterStateDelta: {
            SARAH: 'wet trench coat, disheveled hair',
          },
        }
      );

      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);
      const userPrompt = (mockLLM.generateText as any).mock.calls[0][0];
      const systemInstruction = (mockLLM.generateText as any).mock.calls[0][1];

      expect(systemInstruction).toContain('DISTRIBUTED STYLE ARCHITECTURE & SECTION ORDER');
      expect(systemInstruction).toContain('DO NOT prepend a generic, heavy style header');
      expect(systemInstruction).toContain('OBSERVABLE PHYSICAL PERFORMANCE (ACTION VS MOOD)');
      expect(systemInstruction).toContain('Translate all emotional abstractions into observable physical actions');
      expect(systemInstruction).toContain('catch-lights in living eyes');
      expect(systemInstruction).toContain('CONCRETE PHYSICAL UNITS FOR MOTION & ATMOSPHERE');
      expect(systemInstruction).toContain('REVERSE-ANGLE & 180-DEGREE CONTINUITY');

      expect(userPrompt).toContain('Discrete Optics FOV: 47° FOV');
      expect(userPrompt).toContain('Camera Movement Velocity: 4 km/h');
      expect(userPrompt).toContain('Operator Axis / 180-deg Line: 135°');
      expect(userPrompt).toContain('Lighting Continuity / Shadow Side: shadow side key from left');
      expect(userPrompt).toContain('Atmospheric Volumetrics: 30% haze density');
      expect(userPrompt).toContain('Character Wardrobe / Condition State: SARAH: wet trench coat, disheveled hair');
    });

    it('should invalidate cache and re-query LLM when model guide content changes', async () => {
      const customRefDir = path.join(os.tmpdir(), `custom_ref_${Date.now()}`);
      await fs.mkdir(customRefDir, { recursive: true });
      const guidePath = path.join(customRefDir, 'Prompting_Guide_NanoBanana.md');

      // 1. Initial guide content
      await fs.writeFile(guidePath, '# Nano Banana V1 Guide\nInitial guidelines.');
      const opt1 = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir, referencesDir: customRefDir });
      await opt1.optimizeImagePrompt('A lonely detective in the rain', ImageModel.NANO_BANANA_2);
      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);

      // 2. Call again with unchanged guide -> cache hit (no new LLM call)
      const opt2 = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir, referencesDir: customRefDir });
      await opt2.optimizeImagePrompt('A lonely detective in the rain', ImageModel.NANO_BANANA_2);
      expect(mockLLM.generateText).toHaveBeenCalledTimes(1);

      // 3. Mutate guide content -> cache invalidated, triggers new LLM call
      await fs.writeFile(guidePath, '# Nano Banana V2 Guide\nNew modified rules and section orders.');
      const opt3 = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir, referencesDir: customRefDir });
      await opt3.optimizeImagePrompt('A lonely detective in the rain', ImageModel.NANO_BANANA_2);
      expect(mockLLM.generateText).toHaveBeenCalledTimes(2);

      await fs.rm(customRefDir, { recursive: true, force: true });
    });
  });

  describe('Indoor Weather Leakage Sanitization', () => {
    it('strips indoor thunderstorm and rain triggers from buildDirectorVideoPrompt and injects dry interior lock', () => {
      const shot: any = {
        shot_id: 'shot_016',
        shot_type: 'MS',
        camera_movement: 'dolly_in',
        target_duration_seconds: 14.6,
        visual_details: 'Medium shot as JULIAN begins seated at the head seat zone and rises smoothly.',
        subject: 'JULIAN',
      };
      const scene: any = {
        scene_id: 'scene_1',
        location_id: 'ARTHUR_S_DINING_ROOM',
        synopsis:
          "In Arthur's formal dining room during a thunderstorm, patrician wine collector Julian Vance uses a decanted 1982 Bordeaux.",
      };
      const sequence: any = {
        characters: [{ id: 'JULIAN', dna_prompt: 'Patrician collector in charcoal tweed blazer' }],
        locations: [
          {
            id: 'ARTHUR_S_DINING_ROOM',
            location_prompt:
              'Residential formal dining room. Rain streaks the dark window on the north wall; warm brass chandelier.',
          },
        ],
      };

      const rawPrompt = buildDirectorVideoPrompt(shot, scene, sequence, {
        videoModel: VideoModel.LTX_2_5,
        hasEndFrame: true,
        charactersInFrame: [{ character_id: 'JULIAN', screen_side: 'center', posture: 'sitting' }],
      });

      expect(rawPrompt).not.toMatch(/during a thunderstorm/i);
      expect(rawPrompt).not.toMatch(/Rain streaks the dark window/i);
      expect(rawPrompt).toMatch(/DRY SEALED INTERIOR: Completely dry indoor air/);
      expect(rawPrompt).toMatch(/Dry sealed indoor room — zero falling rain/);
    });

    it('sanitizes LLM-optimized indoor video prompts to remove rain-streaked windows, rain patter, and thunderstorm triggers', () => {
      const llmPrompt = [
        'SCENE CONTEXT',
        "EXACT 1 CHARACTER: JULIAN. Inside Arthur's formal dining room at night during a thunderstorm.",
        '',
        'ACTIVE REFERENCES',
        '@loc_arthur_s_dining_room: Residential formal dining room interior framed against the North wall. Mahogany dining table centered in midground, dark rain-streaked north window panes, contrasted with dim exterior rain ambience.',
        '',
        'LOCATION MAP (GEO SPATIAL LAYOUT)',
        'Background: Dark rain-streaked window, radiator fins along baseboard.',
        '',
        'PHYSICS',
        'Natural gravity, inertia, and mass preserved throughout.',
        '',
        'LIGHTING',
        'Subtle 5600K cool backlight glancing off hair and tweed shoulders from the rain window behind.',
        '',
        'AUDIO',
        'Diegetic Foley: Muffled rain patter against exterior glass, subtle wool fabric rustle as Julian rises.',
        '',
        'POSITIVE CONSTRAINTS',
        'Photoreal.',
      ].join('\n');

      const sanitized = sanitizeOptimizedVideoPrompt(llmPrompt, {
        cameraBackdrop: {
          background_wall: 'North',
          has_window: true,
          has_exterior_view: false,
          primary_lighting: 'tungsten_warm',
        },
      });

      expect(sanitized).not.toMatch(/during a thunderstorm/i);
      expect(sanitized).not.toMatch(/rain-streaked/i);
      expect(sanitized).not.toMatch(/exterior rain ambience/i);
      expect(sanitized).not.toMatch(/rain window/i);
      expect(sanitized).not.toMatch(/rain patter/i);
      expect(sanitized).toMatch(/zero falling rain, zero water droplets, and zero precipitation inside the room/);
    });
  });

  describe('Tabletop Vessel Empty-Hand Lock & Cross-Zone Walk Injection', () => {
    it('strips unheld wine glass / decanter holding phrases on non-insert shots and injects TABLETOP VESSEL & EMPTY-HAND LOCK and cross-zone walk', () => {
      const shot: any = {
        shot_id: 'shot_026',
        beat: 'barcode_check',
        end_beat: 'false_departure',
        shot_type: 'WS',
        camera_movement: 'pan_right',
        target_duration_seconds: 6.6,
        visual_details:
          'Wide shot across the dining room as MILLER stands at the sideboard zone. In the foreground left, JULIAN stands planted, smugly raising his crystal wine glass to inhale its bouquet.',
        subject: 'JULIAN',
      };
      const scene: any = {
        scene_id: 'scene_1',
        location_id: 'ARTHUR_S_DINING_ROOM',
        synopsis: 'Miller inspects the wine while Julian watches.',
        world_states: [
          {
            beat_id: 'barcode_check',
            actor_Zones: { JULIAN: 'sideboard_zone', MILLER: 'sideboard_zone' },
            props_held: {},
          },
          {
            beat_id: 'false_departure',
            actor_Zones: { JULIAN: 'sideboard_zone', MILLER: 'archway_zone' },
            props_held: {},
          },
        ],
      };
      const sequence: any = {
        characters: [
          {
            id: 'JULIAN',
            dna_prompt: 'Patrician collector in charcoal tweed blazer',
            tics: 'Polishes the rim of his crystal glass with a linen napkin; Sniffs the bouquet of his glass',
            business_default: 'Swirling his Riedel crystal wine glass by the stem',
          },
          {
            id: 'MILLER',
            dna_prompt: 'Rumpled detective in beige trench coat',
          },
        ],
        locations: [
          {
            id: 'ARTHUR_S_DINING_ROOM',
            location_prompt: 'Residential formal dining room.',
          },
        ],
      };

      const rawPrompt = buildDirectorVideoPrompt(shot, scene, sequence, {
        videoModel: VideoModel.LTX_2_5,
        hasEndFrame: true,
        charactersInFrame: [
          { character_id: 'JULIAN', screen_side: 'left', posture: 'standing' },
          { character_id: 'MILLER', screen_side: 'right', posture: 'standing' },
        ],
      });

      expect(rawPrompt).not.toMatch(/raising his crystal wine glass/i);
      expect(rawPrompt).not.toMatch(/Swirling his Riedel crystal wine glass/i);
      expect(rawPrompt).toMatch(/SURFACE & EMPTY-HAND LOCK/);
      expect(rawPrompt).toMatch(/During the shot, MILLER walks smoothly from the sideboard zone to the archway zone/);

      const llmHallucinatedVesselPrompt = [
        'SCENE CONTEXT',
        'MILLER stands opposite JULIAN, holding the luminous crystal decanter in hand while JULIAN swirls his crystal wine glass by the stem.',
        'DIEGETIC FOLEY',
        'Faint crystal clink as the wine glass tilts.',
      ].join('\n');

      const sanitized = sanitizeOptimizedVideoPrompt(llmHallucinatedVesselPrompt, {
        shotType: 'MCU',
      });

      expect(sanitized).not.toMatch(/holding the luminous crystal decanter/i);
      expect(sanitized).not.toMatch(/swirls his crystal wine glass/i);
      expect(sanitized).not.toMatch(/crystal clink/i);

      // Verify shot_022 regression: MCU of MILLER with props_held=['NOTEPAD','PENCIL','PENLIGHT'] and penlight in visual_details
      // strips all penlight/notepad/pencil references so LTX 2.5 does not hallucinate a handheld object
      const shot022: any = {
        shot_id: 'shot_022',
        beat: 'barcode_check',
        shot_type: 'MCU',
        camera_movement: 'static',
        target_duration_seconds: 15.51,
        visual_details:
          'Medium close-up of MILLER standing at the sideboard holding the active penlight aimed at the bottle label, his expression matter-of-fact as he glances sideways toward Julian.',
        subject: 'MILLER',
      };
      const scene022: any = {
        scene_id: 'scene_1',
        location_id: 'ARTHUR_S_DINING_ROOM',
        synopsis: 'Miller inspects the wine while Julian watches.',
        world_states: [
          {
            beat_id: 'barcode_check',
            actors: {
              MILLER: {
                character_id: 'MILLER',
                zone: 'sideboard_zone',
                posture: 'standing',
                props_held: ['NOTEPAD', 'PENCIL', 'PENLIGHT'],
              },
            },
          },
        ],
      };
      const rawPrompt022 = buildDirectorVideoPrompt(shot022, scene022, sequence, {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: [{ character_id: 'MILLER', screen_side: 'center', posture: 'standing' }],
      });
      expect(rawPrompt022).not.toMatch(/penlight/i);
      expect(rawPrompt022).not.toMatch(/notepad/i);
      expect(rawPrompt022).not.toMatch(/pencil/i);
      expect(rawPrompt022).toContain('MILLER has EMPTY HANDS');
    });
  });

  describe('Structured CineDance v4 Section IR Assembler', () => {
    it('locks deterministic ground-truth sections (FIRST FRAME, AUDIO, POSITIVE CONSTRAINTS) from basePrompt while merging LLM descriptive sections', () => {
      const shot: any = {
        shot_id: 'shot_005',
        beat: 'entry_interruption',
        shot_type: 'MS',
        camera_movement: 'static',
        look_direction: 'frame_left',
        target_duration_seconds: 9.7,
        visual_details: 'Medium shot of MILLER standing in the archway looking off-screen left toward Julian.',
        subject: 'MILLER',
        dialogue: {
          speaker_id: 'MILLER',
          text: 'Oh, I am sorry to barge in like this, Mr. Vance.',
        },
      };
      const scene: any = {
        scene_id: 'scene_1',
        location_id: 'ARTHUR_S_DINING_ROOM',
        synopsis: 'Miller questions Julian in the dining room.',
      };
      const sequence: any = {
        characters: [{ id: 'MILLER', dna_prompt: 'Rumpled detective in beige trench coat' }],
        locations: [{ id: 'ARTHUR_S_DINING_ROOM', location_prompt: 'Formal dining room.' }],
      };

      const basePrompt = buildDirectorVideoPrompt(shot, scene, sequence, {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: [
          {
            character_id: 'MILLER',
            screen_side: 'center',
            posture: 'standing',
            facing_direction: 'three-quarter front-left (angled ~35 deg toward frame_left)',
          },
        ],
      });

      // Simulate an LLM response that mutates FIRST FRAME and AUDIO but writes great ACTION TIMING and CAMERA
      const llmMutatedOutput = [
        'SCENE CONTEXT (EXACT 1 CHARACTER)',
        'Corrupted scene context.',
        '',
        'FIRST FRAME AND SPATIAL BLOCKING',
        'MILLER stands on screen right staring directly into the camera lens.',
        '',
        'CAMERA',
        'Locked static tripod camera at 0 km/h with subtle breathing isolation.',
        '',
        'ACTION TIMING',
        '0.0–1.0s — Initial hold: MILLER stands in the archway angled 3/4 toward the left edge of the frame.',
        '1.0–9.7s — MILLER gestures politely with his left hand while maintaining his off-axis gaze toward frame_left.',
        '',
        'AUDIO',
        'Corrupted audio section that dropped the verbatim dialogue line.',
        '',
        'CHARACTER ACTING & EYE LIFE',
        'MILLER: Natural phased blinking and living eye catch-lights directed off-screen left.',
        '',
        'POSITIVE CONSTRAINTS',
        'Corrupted constraints.',
      ].join('\n');

      const assembled = assembleStructuredDirectorVideoPrompt(basePrompt, llmMutatedOutput, {
        shotType: 'MS',
        lookDirection: 'frame_left',
        charactersInFrame: [{ character_id: 'MILLER', screen_side: 'center', posture: 'standing' }],
      });

      const parsed = parseDirectorVideoPromptSections(assembled);
      expect(parsed).not.toBeNull();
      // Deterministic sections are locked from basePrompt
      expect(assembled).toContain('Oh, I am sorry to barge in like this, Mr. Vance.');
      expect(assembled).not.toContain('Corrupted audio section');
      expect(assembled).not.toContain('staring directly into the camera lens');
      expect(assembled).toContain('SINGLE-UTTERANCE LOCK:');
      // Descriptive sections come from LLM
      expect(assembled).toContain('Locked static tripod camera at 0 km/h with subtle breathing isolation.');
      expect(assembled).toContain('MILLER gestures politely with his left hand');
    });

    it('supports JSON-structured LLM responses for descriptive sections while locking deterministic sections', () => {
      const shot: any = {
        shot_id: 'shot_005',
        beat: 'entry_interruption',
        shot_type: 'MS',
        camera_movement: 'static',
        look_direction: 'frame_left',
        target_duration_seconds: 5.0,
        visual_details: 'Medium shot of MILLER.',
        subject: 'MILLER',
      };
      const scene: any = { scene_id: 'scene_1', location_id: 'ROOM', synopsis: 'Interior.' };
      const sequence: any = {
        characters: [{ id: 'MILLER', dna_prompt: 'Detective in beige trench coat' }],
        locations: [{ id: 'ROOM', location_prompt: 'Room.' }],
      };
      const basePrompt = buildDirectorVideoPrompt(shot, scene, sequence, {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: [{ character_id: 'MILLER', screen_side: 'center', posture: 'standing' }],
      });

      const jsonLlmResponse = JSON.stringify({
        camera: 'Static 50mm lens at eye level (0 km/h).',
        action_timing: '0.0–5.0s — MILLER tilts his head thoughtfully while looking off-camera left.',
        lighting: 'Warm 3200K chandelier key light from upper left.',
      });

      const assembled = assembleStructuredDirectorVideoPrompt(basePrompt, jsonLlmResponse, {
        shotType: 'MS',
        lookDirection: 'frame_left',
      });

      expect(assembled).toContain('Static 50mm lens at eye level (0 km/h).');
      expect(assembled).toContain('0.0–5.0s — MILLER tilts his head thoughtfully while looking off-camera left.');
      expect(assembled).toContain('FIRST FRAME AND SPATIAL BLOCKING');
      expect(assembled).toContain('POSITIVE CONSTRAINTS');
    });

    it('strips character hands, fingers, penlights, and [PROP INTERACTION & LIMB RESTRICTION] on 0-character still-life prop shots (shot_035 / shot_014 / shot_039)', () => {
      const sequence: any = {
        characters: [
          {
            id: 'MILLER',
            dna_prompt: 'Rumpled detective in damp beige trench coat over brown suit',
          },
          {
            id: 'JULIAN',
            dna_prompt: 'Patrician collector in charcoal cashmere turtleneck',
          },
        ],
        props: [
          { id: 'CRYSTAL_DECANTER', prompt: 'Wide-bottomed lead crystal wine decanter' },
          { id: 'DECANTING_CANDLE', prompt: 'Low silver sommelier candlestick holder' },
          { id: 'BORDEAUX_BOTTLE', prompt: 'Antique dark-green glass 1982 Bordeaux wine bottle' },
        ],
        locations: [{ id: 'ARTHUR_S_DINING_ROOM', location_prompt: 'Formal dining room.' }],
      };
      const scene: any = {
        scene_id: 'scene_01',
        location_id: 'ARTHUR_S_DINING_ROOM',
        synopsis:
          'Julian Vance sits at the head of the table while Lieutenant Miller shambles in with a notepad, pencil, and penlight.',
      };

      const shot035: any = {
        shot_id: 'shot_035',
        beat: 'the_turn_approach',
        shot_type: 'CU',
        camera_movement: 'static',
        target_duration_seconds: 2.5,
        subject: 'CRYSTAL_DECANTER',
        visual_details:
          "Close insert shot on the wooden sideboard: MILLER's hand rests beside the wide-bottomed crystal decanter as the chandelier light catches the jewel-toned, completely transparent ruby-garnet wine inside without a single suspended fleck of cloudiness.",
        dramatic_intent:
          "This shot exists because isolating the crystal-clear wine in the decanter immediately precedes the scientific explanation of Stoke's Law sediment settling.",
      };

      const base035 = buildDirectorVideoPrompt(shot035, scene, sequence, {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: [],
      });

      expect(base035).toContain('EXACT 0 HUMANS IN FRAME');
      expect(base035).toContain('[PROP INSERT MACRO FRAMING]');
      expect(base035).not.toContain('[PROP INTERACTION & LIMB RESTRICTION]');
      expect(base035).not.toMatch(/MILLER/i);
      expect(base035).not.toMatch(/\bhand\s+rests\b/i);
      expect(base035).toContain(
        'Close insert shot on the wooden sideboard: the wide-bottomed crystal decanter sits stationary on the surface as the chandelier light catches'
      );

      // Also verify CoverageValidator-style prop insert (shot_014) and penlight ECU (shot_039) with 0 characters in frame
      const shot014: any = {
        shot_id: 'shot_014',
        beat: 'lock_in_transit',
        shot_type: 'INSERT',
        camera_movement: 'static',
        target_duration_seconds: 2.0,
        subject: 'DECANTING_CANDLE',
        visual_details:
          'Insert close-up shot of A low silver sommelier candlestick holder with a white taper candle and fresh wax drips on the saucer. as MILLER interacts with, touches, or points towards it.',
        dramatic_intent:
          'Provide clean detail insert coverage of A low silver sommelier candlestick holder with a white taper candle and fresh wax drips on the saucer. for story-critical physical interaction.',
      };
      const base014 = buildDirectorVideoPrompt(shot014, scene, sequence, {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: [],
      });
      expect(base014).not.toMatch(/interacts with, touches, or points/i);
      expect(base014).not.toContain('[PROP INTERACTION & LIMB RESTRICTION]');
      expect(base014).toContain('[PROP INSERT MACRO FRAMING]');

      const shot039: any = {
        shot_id: 'shot_039',
        beat: 'checkmate_sediment',
        shot_type: 'ECU',
        camera_movement: 'static',
        target_duration_seconds: 3.5,
        subject: 'BORDEAUX_BOTTLE',
        visual_details:
          "Extreme close-up on the bottom punt of the upright 1982 Bordeaux bottle on the sideboard: MILLER's active black aluminum penlight presses directly against the dark-green glass base, its tight LED beam illuminating a thick, tightly compacted cake of dark purple sediment settled cleanly at the bottom beneath transparent wine.",
      };
      const base039 = buildDirectorVideoPrompt(shot039, scene, sequence, {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: [],
      });
      expect(base039).not.toMatch(/penlight/i);
      expect(base039).not.toMatch(/MILLER/i);
      expect(base039).toContain('warm directional light illuminates the dark-green glass base, revealing');

      // Also verify sanitizeOptimizedVideoPrompt cleans up any LLM-hallucinated resting hand / shifting finger on a 0-character shot
      const llmLeakedHandOutput = [
        'LOCATION MAP',
        "— SPATIAL DEPTH: Grounded spatial staging with clear foreground mahogany surface, midground crystal decanter, wine glass, and Miller's resting hand, and background dark wood wainscoting.",
        '',
        'ACTION TIMING',
        "1.0–2.50s — Close insert shot on the wooden sideboard: Miller's resting hand and beige trench coat sleeve remain grounded and still beside the wide-bottomed crystal decanter as the warm chandelier light catches the jewel-toned wine inside. Miller's index finger makes a minute, micro-fractional settling shift against the dark wood grain while the hand remains planted in place. No other human anatomy enters the frame.",
        '',
        '[PROP INTERACTION & LIMB RESTRICTION]',
        'The interacting character is MILLER.',
      ].join('\n');

      const sanitized035 = sanitizeOptimizedVideoPrompt(llmLeakedHandOutput, {
        shotType: 'CU',
        charactersInFrame: [],
      });
      expect(sanitized035).not.toMatch(/Miller's resting hand/i);
      expect(sanitized035).not.toMatch(/index finger/i);
      expect(sanitized035).not.toContain('[PROP INTERACTION & LIMB RESTRICTION]');
      expect(sanitized035).toContain('[PROP INSERT MACRO FRAMING]');
      expect(sanitized035).toContain('Zero human hands, fingers, or anatomy appear anywhere in the frame.');
    });

    it('enforces standing place-lock and strips uncommanded locomotion verbs for stationary standing characters', () => {
      const sequence: any = {
        characters: [
          {
            id: 'MILLER',
            dna_prompt: 'A 52-year-old police lieutenant wearing a rumpled beige trench coat.',
          },
        ],
        props: [],
        scenes: [],
      };
      const scene: any = {
        scene_id: 'scene_1',
        world_states: [
          {
            beat_id: 'beat_1',
            actors: [
              {
                character_id: 'MILLER',
                zone: 'sideboard_zone',
                posture: 'standing',
              },
            ],
          },
        ],
        shots: [],
      };
      const shot: any = {
        shot_id: 'shot_015',
        beat: 'beat_1',
        shot_type: 'MS',
        camera_movement: 'static',
        target_duration_seconds: 5.0,
        subject: 'MILLER',
        character_postures: { MILLER: 'standing' },
        visual_details: 'Miller stands beside the mahogany sideboard examining the room.',
      };

      const basePrompt = buildDirectorVideoPrompt(shot, scene, sequence, {
        videoModel: VideoModel.LTX_2_5,
        hasEndFrame: false,
        charactersInFrame: [
          {
            character_id: 'MILLER',
            screen_side: 'left',
            posture: 'standing',
            facing_direction: 'three-quarter front-right',
          },
        ],
      });

      expect(basePrompt).toContain('STANDING PLACE-LOCK: MILLER remains standing stationary at their exact starting floor coordinates throughout the entire shot with grounded, motionless feet.');
      expect(basePrompt).not.toMatch(/NO walking, stepping forward, pacing/i);
      expect(basePrompt).not.toMatch(/do NOT walk, step, or pace/i);
      expect(basePrompt).not.toMatch(/conical lampshades/i);

      const rawLlmOutput = [
        'ACTION TIMING',
        '0.0–5.0s — MILLER walks slowly across the room toward the dining table and steps forward to inspect the glasses. Maintaining his fixed floor position without taking any steps or shifting his feet, Miller executes a subtle 2 cm forward weight shift of his upper torso.',
      ].join('\n');

      const sanitized = sanitizeOptimizedVideoPrompt(rawLlmOutput, {
        shotType: 'MS',
        hasEndFrame: false,
        characterPostures: { MILLER: 'standing' },
        charactersInFrame: [
          {
            character_id: 'MILLER',
            screen_side: 'left',
            posture: 'standing',
          },
        ],
      });

      expect(sanitized).not.toMatch(/walks slowly across the room/i);
      expect(sanitized).not.toMatch(/without taking any steps/i);
      expect(sanitized).not.toMatch(/forward weight shift/i);
      expect(sanitized).toContain('MILLER remains standing stationary in place at their starting floor position');
      expect(sanitized).toContain('with feet planted motionless on the floor');
      expect(sanitized).toContain('maintains a grounded, upright posture');
    });

    it('resolves opposing per-character eyelines and strips macro close-up facial terms on wide multi-character shots (shot_016)', () => {
      const sequence: any = {
        characters: [
          {
            id: 'JULIAN',
            dna_prompt: 'A 48-year-old patrician vintner wearing a charcoal tweed blazer.',
            acting_profile: 'Engine: Narcissistic intellectual superiority.',
          },
          {
            id: 'MILLER',
            dna_prompt: 'A 52-year-old police lieutenant wearing a rumpled beige trench coat.',
            acting_profile: 'Engine: Relentless working-class curiosity.',
          },
        ],
        props: [],
        scenes: [],
      };
      const scene: any = {
        scene_id: 'scene_1',
        world_states: [],
        shots: [],
      };
      const shot016: any = {
        shot_id: 'shot_016',
        beat: 'lock_in_transit',
        shot_type: 'MWS',
        camera_movement: 'static',
        target_duration_seconds: 10.0,
        subject: 'JULIAN',
        look_direction: 'frame_left',
        character_postures: { JULIAN: 'sitting', MILLER: 'standing' },
        dialogue: {
          speaker_id: 'JULIAN',
          text: 'And as any sommelier knows, an eighty-two Bordeaux throws a heavy crust.',
        },
        visual_details:
          'Medium wide shot across the dining table: JULIAN sits comfortably at the head of the table on screen right while MILLER stands by the sideboard on screen left.',
      };

      const charsInFrame = [
        {
          character_id: 'MILLER',
          screen_side: 'left',
          posture: 'standing',
          facing_direction: 'facing right (side profile)',
          partner_screen_direction: 'frame_right',
          role_in_shot: 'subject',
          camera_local: { z_local: -2.93 },
        },
        {
          character_id: 'JULIAN',
          screen_side: 'right',
          posture: 'sitting',
          facing_direction: 'facing left (side profile)',
          partner_screen_direction: 'frame_left',
          role_in_shot: 'subject',
          camera_local: { z_local: -3.91 },
        },
      ];

      const basePrompt = buildDirectorVideoPrompt(shot016, scene, sequence, {
        videoModel: VideoModel.LTX_2_5,
        hasEndFrame: false,
        charactersInFrame: charsInFrame,
        lensMm: 27,
      });

      // Miller on screen left must look RIGHT toward Julian, never left off-camera
      expect(basePrompt).toContain(
        '— GAZE & HEAD ORIENTATION for MILLER (on screen left): steady head posture and natural conversational focus at full-room distance — EYELINE LOCKED 3/4 RIGHT'
      );
      expect(basePrompt).not.toContain('MILLER (on screen left): continuous natural ocular movement — micro-saccades');
      expect(basePrompt).not.toMatch(/MILLER[^\n]*EYELINE LOCKED 3\/4 LEFT/);
      // Julian on screen right must look LEFT toward Miller
      expect(basePrompt).toContain(
        '— GAZE & HEAD ORIENTATION for JULIAN (on screen right): steady head posture and natural conversational focus at full-room distance — EYELINE LOCKED 3/4 LEFT'
      );

      // Sanitizer should also strip macro close-up facial terms and fix any cached reversed eyeline on MILLER
      const cachedLlmOutput = [
        'CHARACTER ACTING & EYE LIFE',
        "— MILLER (on screen left): Sub-dermal facial capillary realism, natural muscle tension along the jawline. Continuous ocular micro-saccades leading head turns, phased blinking (lazy blink -> quick double-blink -> hard reset-blink), living catch-lights reflecting chandelier tungsten in pupils. — EYELINE LOCKED 3/4 LEFT: head, nose, and eye gaze remain strictly directed toward the LEFT edge of the frame (to MILLER's own anatomical right) looking off-camera at their conversation partner.",
        "— JULIAN (on screen right): ACTIVE ON-SCREEN SPEAKER. Visibly articulates the spoken dialogue with natural jaw, lip, and tongue movement once, then closes lips.",
        '',
        'POSITIVE CONSTRAINTS',
        'Photoreal. NON-IP. 16:9.',
      ].join('\n');

      const sanitized = sanitizeOptimizedVideoPrompt(cachedLlmOutput, {
        shotType: 'MWS',
        fovDegrees: 63,
        charactersInFrame: charsInFrame,
      });

      expect(sanitized).not.toMatch(/Sub-dermal facial capillary realism/i);
      expect(sanitized).not.toMatch(/in pupils/i);
      expect(sanitized).not.toMatch(/tongue movement/i);
      expect(sanitized).toContain(
        "EYELINE LOCKED 3/4 RIGHT: head, nose, and eye gaze remain strictly directed toward the RIGHT edge of the frame (to MILLER's own anatomical left) looking across the room at their conversation partner"
      );
      expect(sanitized).toContain(
        'Single unified camera scale locked to Frame 1 — no split-screen composite, no close-up face overlay, and no cross-dissolve.'
      );
    });

    it('strips synopsis drinking claims and syncs JULIAN walk vs MILLER stationary lock on shot_018 (sommelier_pride part 2)', () => {
      const shot018: any = {
        shot_id: 'shot_018',
        beat: 'sommelier_pride',
        part: 2,
        shot_type: '2S',
        camera_movement: 'pan_left',
        lens_mm: 24,
        look_direction: 'frame_left',
        target_duration_seconds: 6.25,
        character_postures: {
          JULIAN: 'standing',
          MILLER: 'standing',
        },
        visual_details:
          'Two-shot panning with JULIAN on the right as he walks from the table head to the sideboard where MILLER waits on the left.',
        subject: 'JULIAN, MILLER',
        dialogue: {
          speaker_id: 'JULIAN',
          text: 'And for the record, Lieutenant, an eighty-two Lafite requires a minimum of two hours in the crystal to even begin to open up.',
        },
      };
      const scene018: any = {
        scene_id: 'scene_1',
        location_id: 'ARTHUR_S_DINING_ROOM',
        synopsis:
          "In the formal dining room of a murdered collector's estate, patrician suspect JULIAN sits at the head of the mahogany table drinking a decanted 1982 Bordeaux while rumpled Detective MILLER uses disarming humility and the physics of wine sediment to shatter Julian's alibi.",
        shots: [
          {
            shot_id: 'shot_017',
            beat: 'lock_in_transit',
            end_beat: 'sommelier_pride',
            part: 1,
          },
          shot018,
        ],
        world_states: [
          {
            beat_id: 'sommelier_pride',
            actors: {
              JULIAN: {
                character_id: 'JULIAN',
                start_zone: 'head_seat_zone',
                zone: 'sideboard_zone',
                posture: 'standing',
                props_held: ['WINE_GLASS'],
              },
              MILLER: {
                character_id: 'MILLER',
                start_zone: 'sideboard_zone',
                zone: 'sideboard_zone',
                posture: 'standing',
                props_held: ['NOTEPAD', 'PENCIL'],
              },
            },
          },
        ],
      };
      const sequence018: any = {
        characters: [
          { id: 'JULIAN', sex: 'male', age: 'late 40s', dna_prompt: 'Silver-templed hair, charcoal turtleneck' },
          { id: 'MILLER', sex: 'male', age: 'early 60s', dna_prompt: 'Rumpled detective in tan trench coat' },
        ],
        locations: [{ id: 'ARTHUR_S_DINING_ROOM', location_prompt: 'Formal dining room.' }],
      };
      const charsStart = [
        {
          character_id: 'MILLER',
          screen_side: 'left',
          posture: 'standing',
          facing_direction: 'facing away from camera (3/4 back-right view)',
          partner_screen_direction: 'frame_right',
          camera_local: { z_local: -2.41 },
        },
        {
          character_id: 'JULIAN',
          screen_side: 'right',
          posture: 'standing',
          facing_direction: 'facing left (side profile)',
          partner_screen_direction: 'frame_left',
          camera_local: { z_local: -4.58 },
        },
      ];
      const charsMid = [
        {
          character_id: 'MILLER',
          screen_side: 'center',
          posture: 'standing',
          facing_direction: 'facing away from camera (3/4 back-right view)',
          camera_local: { z_local: -2.35 },
        },
        {
          character_id: 'JULIAN',
          screen_side: 'right',
          posture: 'standing',
          facing_direction: 'three-quarter front-left (angled ~40 deg toward frame_left)',
          camera_local: { z_local: -3.65 },
        },
      ];
      const charsEnd = [
        {
          character_id: 'MILLER',
          screen_side: 'left',
          posture: 'standing',
          facing_direction: 'facing right (side profile)',
          camera_local: { z_local: -2.39 },
        },
        {
          character_id: 'JULIAN',
          screen_side: 'right',
          posture: 'standing',
          facing_direction: 'facing left (side profile)',
          camera_local: { z_local: -2.72 },
        },
      ];

      const basePrompt018 = buildDirectorVideoPrompt(shot018, scene018, sequence018, {
        videoModel: VideoModel.LTX_2_5,
        hasMidFrame: true,
        hasEndFrame: true,
        charactersInFrame: charsStart,
        midCharactersInFrame: charsMid,
        endCharactersInFrame: charsEnd,
        lensMm: 24,
      });

      // 1. No plot synopsis, drinking, or wine-glass contamination in SCENE CONTEXT or HELD PROP LOCK
      expect(basePrompt018).not.toMatch(/drinking a decanted 1982 Bordeaux/i);
      expect(basePrompt018).not.toMatch(/JULIAN sits at the head of the mahogany table/i);
      expect(basePrompt018).not.toMatch(/murdered collector|shatter Julian's alibi/i);
      expect(basePrompt018).toContain("Interior Arthur's Dining Room scene. Single continuous 6.25-second shot, real time, no cuts.");
      expect(basePrompt018).toContain('Keep background walls, framed artwork, lighting fixtures, and all room furniture and surfaces 100% locked to Frame 1.');

      // 2. MILLER is locked stationary at sideboard zone, while JULIAN gets the 3-keyframe walk trajectory
      expect(basePrompt018).toContain(
        '— MILLER: on screen left, standing, facing away from camera (3/4 back-right view), (2.4m from camera), [SILENT LISTENER — LIPS CLOSED] (remains standing stationary in place at sideboard zone throughout the entire shot with grounded, motionless feet).'
      );
      expect(basePrompt018).toContain(
        '— JULIAN: Frame 1 (0.0s): on screen right, standing, facing left (side profile), (4.6m from camera), [ACTIVE ON-SCREEN SPEAKER] -> Midpoint Keyframe (3.1s): walking in active stride on screen right'
      );
      expect(basePrompt018).toContain(
        '- JULIAN: Starts standing at head seat zone in Frame 1 and walks smoothly across to sideboard zone by the final frame.'
      );
      expect(basePrompt018).toContain(
        '- MILLER: Standing. Maintains this stance throughout the shot. STANDING PLACE-LOCK: MILLER remains standing stationary at their exact starting floor coordinates throughout the entire shot'
      );

      // 3. Sanitizer cleans up LLM "(standing, screen left to center)" and "without holding any glasses, decanters"
      const llmOutput018 = [
        'CHARACTER ACTING & EYE LIFE',
        '— MILLER (standing, screen left to center): SILENT LISTENER, without holding any glasses, decanters, or props.',
        '— JULIAN (standing and walking, screen right): ACTIVE ON-SCREEN SPEAKER.',
      ].join('\n');
      const sanitized018 = sanitizeOptimizedVideoPrompt(llmOutput018, {
        shotType: '2S',
        hasMidFrame: true,
        hasEndFrame: true,
        characterPostures: {
          JULIAN: 'standing -> walks to sideboard zone',
          MILLER: 'standing',
        },
        charactersInFrame: charsStart,
        midCharactersInFrame: charsMid,
        endCharactersInFrame: charsEnd,
      });
      expect(sanitized018).toContain('MILLER (standing stationary in place)');
      expect(sanitized018).not.toMatch(/without holding any glasses, decanters/i);
    });

    it('computes vertical eyeline pitch (upward vs downward vs level) and tight off-axis single vs in-frame two-shot eyelines', () => {
      const seatedVsStandingShot: any = {
        shot_id: 'shot_003',
        shot_type: 'MCU',
        subject: 'JULIAN',
        beat: 'beat_1',
        camera_movement: 'static',
        lens_mm: 50,
        target_duration_seconds: 5.0,
        look_direction: 'frame_right',
        visual_details: 'Medium close-up of Julian seated at the table looking toward Miller.',
        character_postures: {
          JULIAN: 'seated',
          MILLER: 'standing',
        },
        dialogue: {
          speaker_id: 'JULIAN',
          text: 'You are tracking mud onto a seventeenth-century Tabriz, Lieutenant.',
        },
      };

      const julianPitch = resolveCharacterEyelinePitch('JULIAN', seatedVsStandingShot);
      expect(julianPitch).toEqual({
        verticalDirection: 'upward',
        partnerId: 'MILLER',
        selfPosture: 'seated',
        partnerPosture: 'standing',
      });

      const millerPitch = resolveCharacterEyelinePitch('MILLER', seatedVsStandingShot);
      expect(millerPitch).toEqual({
        verticalDirection: 'downward',
        partnerId: 'JULIAN',
        selfPosture: 'standing',
        partnerPosture: 'seated',
      });

      const mockScene: any = {
        scene_id: 'scene_1',
        location_id: 'ARTHUR_S_DINING_ROOM',
        synopsis: 'Dining room confrontation.',
        shots: [seatedVsStandingShot],
      };
      const mockSeq: any = {
        movie_id: 'test-eyeline',
        metadata: { title: 'Test', global_style: 'Cinema' },
        characters: [
          { id: 'JULIAN', name: 'Julian', dna_prompt: 'Charcoal turtleneck.' },
          { id: 'MILLER', name: 'Miller', dna_prompt: 'Beige trench coat.' },
        ],
        locations: [{ id: 'ARTHUR_S_DINING_ROOM', name: 'Dining Room', location_prompt: 'Formal dining room.' }],
        props: [],
        scenes: [mockScene],
      };

      // 1. Single-character shot of seated JULIAN looking at standing MILLER
      const julianSinglePrompt = buildDirectorVideoPrompt(seatedVsStandingShot, mockScene, mockSeq, {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: [
          {
            character_id: 'JULIAN',
            screen_side: 'center',
            posture: 'sitting',
            facing_direction: 'three-quarter front-right',
            partner_screen_direction: 'frame_right',
            camera_local: { z_local: -1.6 },
          },
        ],
        lensMm: 50,
      });
      expect(julianSinglePrompt).toContain(
        'tight conversational off-axis eyeline ~20°–30° past the right side of the camera lens looking off-camera right at MILLER, with chin and gaze angled slightly UPWARD (~10° elevation) toward standing MILLER\'s face'
      );
      expect(julianSinglePrompt).toContain(
        'EYELINE LOCKED 3/4 RIGHT: head, nose, and eye gaze remain strictly directed toward the RIGHT (to JULIAN\'s own anatomical left) looking off-camera (~20°–30° past the camera lens) at MILLER with chin and eye gaze angled slightly UPWARD (~10° elevation) from their seated height toward standing MILLER\'s face'
      );

      // 2. Single-character shot of standing MILLER looking at seated JULIAN
      const millerSingleShot: any = {
        ...seatedVsStandingShot,
        shot_id: 'shot_004',
        subject: 'MILLER',
        look_direction: 'frame_left',
        visual_details: 'Medium close-up of standing Miller looking down at seated Julian.',
      };
      const millerSinglePrompt = buildDirectorVideoPrompt(millerSingleShot, mockScene, mockSeq, {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: [
          {
            character_id: 'MILLER',
            screen_side: 'center',
            posture: 'standing',
            facing_direction: 'three-quarter front-left',
            partner_screen_direction: 'frame_left',
            camera_local: { z_local: -1.6 },
          },
        ],
        lensMm: 50,
      });
      expect(millerSinglePrompt).toContain(
        'tight conversational off-axis eyeline ~20°–30° past the left side of the camera lens looking off-camera left at JULIAN, with head and gaze angled slightly DOWNWARD (~10° depression) toward seated JULIAN\'s face'
      );

      // 3. Multi-character two-shot with seated JULIAN on left and standing MILLER on right
      const twoShot: any = {
        ...seatedVsStandingShot,
        shot_id: 'shot_002',
        shot_type: '2S',
        lens_mm: 28,
      };
      const twoShotPrompt = buildDirectorVideoPrompt(twoShot, mockScene, mockSeq, {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: [
          {
            character_id: 'JULIAN',
            screen_side: 'left',
            posture: 'sitting',
            facing_direction: 'frontal torso view (chest angled forward, eyes directed off-axis — NOT looking into the camera lens)',
            partner_screen_direction: 'frame_right',
            camera_local: { z_local: -3.2 },
          },
          {
            character_id: 'MILLER',
            screen_side: 'right',
            posture: 'standing',
            facing_direction: 'three-quarter front-left',
            partner_screen_direction: 'frame_left',
            camera_local: { z_local: -3.9 },
          },
        ],
        lensMm: 28,
      });
      expect(twoShotPrompt).toContain(
        'EYELINE LOCKED 3/4 RIGHT: head, nose, and eye gaze remain strictly directed toward the RIGHT (to JULIAN\'s own anatomical left) looking across the room locking gaze directly onto MILLER\'s face in-frame with chin and eye gaze angled slightly UPWARD (~10° elevation) from their seated height toward standing MILLER\'s face'
      );
      expect(twoShotPrompt).toContain(
        'EYELINE LOCKED 3/4 LEFT: head, nose, and eye gaze remain strictly directed toward the LEFT (to MILLER\'s own anatomical right) looking across the room locking gaze directly onto JULIAN\'s face in-frame with head and eye gaze angled slightly DOWNWARD (~10° depression) from their standing height toward seated JULIAN\'s face'
      );
    });

    it('prevents dialogue cutoff via integer duration budgeting, immediate 0.0s speech onset, ACTION TIMING sanitizer, and OmniFlash simplifyPrompt quote preservation', () => {
      // 1. Duration budgeting expands fractional / under-budget dialogue shots to integer seconds
      expect(
        computeMinimumDialogueShotDurationSeconds(
          'Awful storm out there, Mr. Vance. The Medical Examiner just finished downstairs.'
        )
      ).toBe(8);
      expect(
        computeMinimumDialogueShotDurationSeconds(
          'Gee, Mr. Vance... did the power go out at ten, or do rich folks always pour wine with a candle?'
        )
      ).toBe(10);
      expect(
        computeMinimumDialogueShotDurationSeconds(
          'A single grain of disturbed sediment turns a priceless vintage into bitter sludge. Look at that decanter—brilliantly clear ruby-garnet.'
        )
      ).toBe(10);

      // 2. buildDirectorVideoPrompt uses immediate 0.0s speech onset (no 0.0-1.0s initial silent hold)
      // and softens background homicide/crime synopsis triggers
      const shot013: any = {
        shot_id: 'shot_013',
        shot_type: 'MCU',
        subject: 'MILLER',
        beat: 'beat_2',
        camera_movement: 'static',
        lens_mm: 50,
        target_duration_seconds: 10.0,
        look_direction: 'frame_left',
        visual_details: 'Medium close-up of MILLER standing at the archway asking Julian a question.',
        character_postures: { MILLER: 'standing', JULIAN: 'seated' },
        dialogue: {
          speaker_id: 'MILLER',
          text: 'Gee, Mr. Vance... did the power go out at ten, or do rich folks always pour wine with a candle?',
        },
      };
      const scene013: any = {
        scene_id: 'scene_1',
        location_id: 'ARTHUR_S_DINING_ROOM',
        synopsis:
          'Inside the formal dining room of a murdered collector\'s estate, a homicide lieutenant questions Julian at the scene of the murder.',
        shots: [shot013],
      };
      const seq013: any = {
        movie_id: 'test-cutoff',
        metadata: { title: 'Test', global_style: 'Cinema' },
        characters: [{ id: 'MILLER', name: 'Miller', dna_prompt: 'Beige trench coat.' }],
        locations: [
          {
            id: 'ARTHUR_S_DINING_ROOM',
            name: 'Dining Room',
            location_prompt: 'Formal dining room adjacent to a crime scene where police tape glints.',
          },
        ],
        props: [],
        scenes: [scene013],
      };

      const basePrompt013 = buildDirectorVideoPrompt(shot013, scene013, seq013, {
        videoModel: VideoModel.GEMINI_OMNI_1_1_FLASH,
        charactersInFrame: [{ character_id: 'MILLER', screen_side: 'right', posture: 'standing' }],
        lensMm: 50,
      });

      expect(basePrompt013).toContain('0.0–9.4s — Immediate dialogue delivery from Frame 1 (NO initial silent hold)');
      expect(basePrompt013).toContain('9.4–10.00s — Post-speech cushion');
      expect(basePrompt013).not.toContain('0.0–1.0s — Initial hold');
      expect(basePrompt013).toContain("Interior Arthur's Dining Room scene. Single continuous 10.00-second shot, real time, no cuts.");
      expect(basePrompt013).not.toMatch(/at the scene of the murder|homicide lieutenant|crime scene|where police tape glints|questions Julian/i);

      // 3. sanitizeDialogueActionTimingWindow removes LLM-generated [0.0-1.0s] Initial hold and extends early [6.2-7.6s] cutoff
      const rawLlmPrompt013 = [
        'SCENE CONTEXT',
        'EXACT 1 CHARACTER — NO DUPLICATES: MILLER. At the scene of the murder, a homicide lieutenant questions Julian.',
        '',
        'ACTION TIMING',
        '- [0.0-1.0s] Initial spatial hold: MILLER\'s standing position at the archway on screen right is locked.',
        '- [1.0-6.2s] MILLER speaks his continuous line with natural jaw and lip movement while maintaining his downward off-axis eyeline.',
        '- [6.2-7.6s] Spoken delivery concludes. MILLER immediately seals his lips, holding a composed expression.',
        '',
        'AUDIO',
        'The on-screen character MILLER speaks synchronized to their continuous spoken line: "Gee, Mr. Vance... did the power go out at ten, or do rich folks always pour wine with a candle?".',
      ].join('\n');

      const sanitized013 = sanitizeDialogueActionTimingWindow(rawLlmPrompt013, {
        hasDialogue: true,
        speakerId: 'MILLER',
        dialogueText: shot013.dialogue.text,
        durationSeconds: 10.0,
      });
      expect(sanitized013).not.toMatch(/Initial spatial hold/i);
      expect(sanitized013).toContain('- [0.0-9.4s] MILLER speaks his continuous line');
      expect(sanitized013).toContain('- [9.4-10.0s] Spoken delivery concludes.');
      expect(sanitized013).not.toMatch(/at the scene of the murder|homicide lieutenant/i);

      // 4. OmniFlashProvider.simplifyPrompt preserves quoted dialogue and apostrophes on safety retries
      const provider = new OmniFlashProvider('test-key');
      const simplified = (provider as any).simplifyPrompt(
        `SCENE CONTEXT\nEXACT 1 CHARACTER — NO DUPLICATES: MILLER. At the scene of the murder in Arthur's dining room, a homicide lieutenant investigates the crime scene, confident in his alibi until the physics of decanting wine traps Julian in the investigation.. Single continuous 10.00-second shot, real time, no cuts.\n\nAUDIO\nThe on-screen character MILLER speaks synchronized to their continuous spoken line: "It's that sixty-minute drive in your car trunk that's giving me a headache."`,
        1
      );
      expect(simplified).toContain('"It\'s that sixty-minute drive in your car trunk that\'s giving me a headache."');
      expect(simplified).toContain("Arthur's dining room");
      expect(simplified).not.toMatch(/at the scene of the murder|homicide lieutenant|crime scene|confident in his alibi|traps Julian/i);

      const simplified2 = (provider as any).simplifyPrompt(
        `SCENE CONTEXT\nEXACT 1 CHARACTER — NO DUPLICATES: MILLER. Late night in Arthur's formal dining room as a storm rages outside. Single continuous 10.00-second shot, real time, no cuts.\n@loc_arthur_s_dining_room for location reference\n\nAUDIO\n"It's that sixty-minute drive in your car trunk that's giving me a headache."`,
        2
      );
      expect(simplified2).toContain('Formal residential dining room interior conversation.');
      expect(simplified2).not.toContain('@loc_arthur_s_dining_room');
    });

    it('filters off-camera props and multi-wall room inventory from shot_021 so Omni Flash does not materialize a wine bottle on the sideboard', () => {
      const shot021: any = {
        shot_id: 'shot_021',
        beat: 'sommelier_pride',
        shot_type: 'MCU',
        camera_movement: 'static',
        lens_mm: 50,
        look_direction: 'frame_left',
        target_duration_seconds: 10,
        subject: 'JULIAN',
        visual_details:
          'Medium close-up of JULIAN standing proudly beside the sideboard, chin elevated, gesturing with open palm toward the luminous crystal decanter while holding his wine glass.',
        character_postures: { JULIAN: 'standing', MILLER: 'standing' },
        dialogue: {
          speaker_id: 'JULIAN',
          text: 'A single grain of disturbed sediment turns a priceless vintage into bitter sludge. Look at that decanter—brilliantly clear ruby-garnet.',
          emotion: 'arrogant, boastful',
        },
      };
      const scene021: any = {
        scene_id: 'scene_01',
        location_id: 'ARTHUR_S_DINING_ROOM',
        synopsis:
          "Late night in Arthur's formal dining room as a storm rages outside. Patrician wine collector JULIAN VANCE sits at the head of the mahogany table nursing a glass of 1982 Bordeaux.",
        shots: [shot021],
      };
      const seq021: any = {
        movie_id: '543f9af1-4d1f-4819-bbde-a86689ccf9a4',
        metadata: { title: 'THE BITTER DREGS', global_style: 'Cinematic' },
        characters: [
          {
            id: 'JULIAN',
            sex: 'male',
            age: '40s',
            dna_prompt:
              'Impeccably groomed patrician wine collector in his late 40s wearing a bespoke charcoal cashmere turtleneck under a tailored charcoal tweed blazer.',
          },
        ],
        locations: [
          {
            id: 'ARTHUR_S_DINING_ROOM',
            location_prompt:
              'Residential formal dining room at night. A six-seat rectangular mahogany dining table sits centered beneath a warm brass chandelier. Along the west wall stands a wooden sideboard holding an upright 1982 Bordeaux bottle, crystal decanter, and silver decanting candle. Rain streaks the dark window on the north wall; an archway on the east wall leads toward the kitchen and cellar stairs where police tape glints; a closed paneled door on the south wall. Atmospheric moody shadows, Kodak Vision3 500T.',
          },
        ],
        props: [
          { id: 'BORDEAUX_BOTTLE', prompt: 'An antique dark-green glass 1982 Bordeaux wine bottle standing upright.' },
          { id: 'CRYSTAL_DECANTER', prompt: 'A wide-bottomed lead crystal wine decanter half-filled with clear ruby-garnet wine.' },
          { id: 'WINE_GLASS', prompt: 'A large-bowled Riedel crystal Bordeaux wine glass.' },
          { id: 'DECANTING_CANDLE', prompt: 'A low silver sommelier candlestick holder.' },
        ],
        scenes: [scene021],
      };

      const propsInFrame = [{ prop_id: 'CRYSTAL_DECANTER', screen_side: 'left' }];
      const cameraBackdrop = {
        background_wall: 'West',
        has_window: false,
        has_exterior_view: false,
        primary_lighting: 'tungsten_warm',
      };

      const basePrompt021 = buildDirectorVideoPrompt(shot021, scene021, seq021, {
        videoModel: VideoModel.GEMINI_OMNI_1_1_FLASH,
        charactersInFrame: [{ character_id: 'JULIAN', screen_side: 'center', posture: 'standing' }],
        lensMm: 50,
        propsInFrame,
        cameraBackdrop,
      });

      expect(basePrompt021).toContain('CRYSTAL_DECANTER');
      expect(basePrompt021).toContain('FRAME-1 OBJECT PERMANENCE LOCK');
      expect(basePrompt021).toContain('emotional tone: arrogant, boastful; pace: brisk, natural conversational tempo');
      expect(basePrompt021).toContain('with expressive arrogant, boastful vocal inflection, dynamic pitch variation, and authentic emotional energy at a brisk, natural real-time conversational tempo');
      expect(basePrompt021).not.toMatch(/BORDEAUX_BOTTLE|1982 Bordeaux bottle|silver decanting candle|WINE_GLASS/i);
      expect(basePrompt021).not.toMatch(/six-seat rectangular mahogany dining table|multi-pane window|archway on the east wall/i);
      expect(basePrompt021).not.toMatch(/while\s*\./i);

      // Even if an LLM-cached LOCATION MAP tries to re-inject BORDEAUX_BOTTLE or off-camera walls,
      // assembleStructuredDirectorVideoPrompt + sanitizeOptimizedVideoPrompt strips them
      const pollutedLlmOutput = [
        'LOCATION MAP',
        '— LOCATION: ARTHUR_S_DINING_ROOM (Residential formal dining room at night. Along the west wall stands a wooden sideboard holding an upright 1982 Bordeaux bottle, crystal decanter, and silver decanting candle. A multi-pane window sits on the north wall; an archway on the east wall leads toward the kitchen and cellar stairs in the hallway; a closed paneled door on the south wall.).',
        '— LANDMARK ANCHORS: Key physical reference objects include BORDEAUX_BOTTLE, CRYSTAL_DECANTER, WINE_GLASS.',
        '',
        'CAMERA',
        'Static 50mm lens at 0 km/h.',
      ].join('\n');

      const assembled021 = assembleStructuredDirectorVideoPrompt(basePrompt021, pollutedLlmOutput, {
        shotType: 'MCU',
        propsInFrame,
        cameraBackdrop,
        charactersInFrame: [{ character_id: 'JULIAN', screen_side: 'center', posture: 'standing' }],
      });

      expect(assembled021).toContain('CRYSTAL_DECANTER');
      expect(assembled021).not.toMatch(/BORDEAUX_BOTTLE|1982 Bordeaux bottle|silver decanting candle|WINE_GLASS/i);
      expect(assembled021).not.toMatch(/multi-pane window|archway on the east wall/i);
    });

    it('strips close-up macro facial/ocular terms from MS / 63-degree FOV shots (shot_004) to prevent superimposed close-up face overlays', () => {
      const shot004: any = {
        shot_id: 'shot_004',
        shot_type: 'MS',
        camera_movement: 'static',
        lens_mm: 35,
        look_direction: 'frame_left',
        target_duration_seconds: 10.5,
        subject: 'DANA',
        visual_details: 'Medium shot of DANA seated at the console desk listening to the speakerphone.',
        character_postures: { DANA: 'sitting' },
        dialogue: {
          speaker_id: 'VANCE',
          text: 'Four million euros in Monero by twelve-thirty Eastern, Agent Dana.',
          emotion: 'filtered baritone',
        },
      };
      const scene004: any = {
        scene_id: 'scene_01',
        location_id: 'FBI_LISTENING_POST',
        synopsis: 'Cramped FBI listening post.',
        shots: [shot004],
      };
      const seq004: any = {
        movie_id: 'd37b57a7-182f-430e-9418-7e5dbe3b431b',
        metadata: { title: 'Sixty Cycles Down', global_style: 'Cinematic' },
        characters: [
          {
            id: 'DANA',
            sex: 'female',
            age: '30s',
            dna_prompt: 'Sharp-featured woman in her late 30s wearing charcoal merino turtleneck.',
          },
          {
            id: 'VANCE',
            sex: 'male',
            age: '40s',
            dna_prompt: 'Dark jacket.',
          },
        ],
        locations: [
          {
            id: 'FBI_LISTENING_POST',
            location_prompt: 'A cramped subterranean FBI listening post.',
          },
        ],
        props: [],
        scenes: [scene004],
      };

      const charsInFrame = [
        {
          character_id: 'DANA',
          screen_side: 'center',
          posture: 'sitting',
          camera_local: { z_local: -2.36 },
        },
      ];

      const basePrompt004 = buildDirectorVideoPrompt(shot004, scene004, seq004, {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: charsInFrame,
        lensMm: 35,
      });

      expect(basePrompt004).toContain('GAZE & HEAD ORIENTATION for DANA');
      expect(basePrompt004).not.toMatch(/micro-saccades|phased blinking|wet living eyes/i);

      const llmOutputWithMacroTerms = [
        'ACTION TIMING',
        '0.00–3.50s — Dana remains seated stationary in her chair, eyes darting in precise micro-saccades across the equipment displays while her lips stay closed.',
        '3.50–7.00s — Dana performs a subtle phased blink cycle, maintaining her downward eyeline.',
        '',
        'CHARACTER ACTING & EYE LIFE',
        '— DANA: Controlled forensic concentration. Continuous ocular life with rapid micro-saccades, wet living eyes featuring distinct specular catch-lights, and natural phased blinking (slow initial blink transitioning into a quick reset-blink). Subtle sub-dermal capillary flush along the cheekbones.',
      ].join('\n');

      const assembled004 = assembleStructuredDirectorVideoPrompt(basePrompt004, llmOutputWithMacroTerms, {
        shotType: 'MS',
        fovDegrees: 63,
        charactersInFrame: charsInFrame,
      });

      expect(assembled004).not.toMatch(/micro-saccades|phased blink|sub-dermal|capillary flush|specular catch-lights/i);
      expect(assembled004).toContain('SILENT LISTENER LOCK:');
      expect(assembled004).toContain('Single unified camera scale locked to Frame 1 — no split-screen composite, no close-up face overlay, and no cross-dissolve.');
    });

    it('suppresses Primary lighting ambiance: daylight in nighttime scenes and classifies empty Gemini responses as transient', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });

      // 1. Nighttime context suppresses cameraBackdrop.primary_lighting: daylight
      await optimizer.optimizeImagePrompt('Medium shot inside suburban bedroom at rest.', ImageModel.NANO_BANANA_2, {
        lighting: 'warm bedside lamp, dark bedroom at night',
        cameraBackdrop: {
          background_wall: 'north',
          primary_lighting: 'daylight',
          has_exterior_window: false,
        },
      });
      const nightPromptSent = (mockLLM.generateText as any).mock.calls[0][0];
      expect(nightPromptSent).not.toContain('Primary lighting ambiance: daylight');

      // Also suppressed when TIME OF DAY: NIGHT is in genericPrompt even if context.lighting is omitted
      await optimizer.optimizeImagePrompt('INT. BEDROOM - NIGHT. TIME OF DAY: NIGHT.', ImageModel.NANO_BANANA_2, {
        cameraBackdrop: {
          background_wall: 'east',
          primary_lighting: 'daylight',
          has_exterior_window: false,
        },
      });
      const nightGenericPromptSent = (mockLLM.generateText as any).mock.calls[1][0];
      expect(nightGenericPromptSent).not.toContain('Primary lighting ambiance: daylight');

      // 2. Daytime context preserves Primary lighting ambiance: daylight
      await optimizer.optimizeImagePrompt('Medium shot inside sunlit bedroom.', ImageModel.NANO_BANANA_2, {
        lighting: 'bright natural window light, day',
        cameraBackdrop: {
          background_wall: 'north',
          primary_lighting: 'daylight',
          has_exterior_window: true,
        },
      });
      const dayPromptSent = (mockLLM.generateText as any).mock.calls[2][0];
      expect(dayPromptSent).toContain('Primary lighting ambiance: daylight.');

      // 3. Empty Gemini responses trigger transient retry classification
      expect((optimizer as any).isTransientError(new Error('No response text from Gemini. Finish Reason: undefined'))).toBe(true);
      expect((optimizer as any).isTransientError(new Error('Transient empty response: No response text from Gemini (finishReason=STOP)'))).toBe(true);
      expect((optimizer as any).isTransientError(new Error('403 PERMISSION_DENIED'))).toBe(false);
    });

    it('uses macro prop & limb insert ground truth (never 0-human still-life) when interactingCharacters is present and overrides erroneous still-life LLM output', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const basePrompt037 = [
        'SCENE CONTEXT',
        '[MACRO PROP & LIMB INSERT — 0 FULL BODIES / FACES; LIMBS ONLY: ELENA]. Macro prop & hand/limb interaction in Suburban Primary Bedroom. Single continuous 2.80-second shot, real time, no cuts.',
        '',
        'FIRST FRAME AND SPATIAL BLOCKING',
        "Frame 1 establishes the tight macro prop plate with ONLY ELENA's single interacting limb (bottom-left edge) already positioned at the prop per the start image.",
        '',
        'ACTION TIMING',
        "0.0–2.80s — Macro prop close-up: ELENA's hand and fingers stay softly poised on the woven gauze pad throughout.",
        '',
        'AUDIO',
        '[AUDIO]\nNo dialogue. There is no spoken audio in this shot.',
      ].join('\n');

      await optimizer.optimizeVideoPrompt(basePrompt037, 'ltx-2.5', {
        shotType: 'INSERT',
        hasDialogue: false,
        durationSeconds: 2.8,
        charactersInFrame: [],
        interactingCharacters: ['ELENA'],
      });

      const sentPrompt = (mockLLM.generateText as any).mock.calls[0][0] as string;
      expect(sentPrompt).toContain('[3D VIEWPORT MACRO PROP & LIMB INSERT GROUND TRUTH (0 FULL BODIES / FACES; LIMBS ONLY: ELENA)]');
      expect(sentPrompt).not.toContain('[3D VIEWPORT STILL-LIFE GROUND TRUTH (EXACT 0 HUMANS, 0 HANDS, 0 FINGERS IN FRAME)]');

      const pollutedStillLifeLlm = [
        'ACTION TIMING',
        '0.0–2.80s — Pure stationary still-life hold: the GAUZE_PAD rests 100% motionless.',
        '',
        'CHARACTER ACTING & EYE LIFE',
        'Pure inanimate still-life shot with 0 humans present; all motion is restricted to natural, imperceptible stillness.',
      ].join('\n');

      const assembled = assembleStructuredDirectorVideoPrompt(basePrompt037, pollutedStillLifeLlm, {
        shotType: 'INSERT',
        charactersInFrame: [],
        interactingCharacters: ['ELENA'],
      });

      expect(assembled).not.toMatch(/Pure inanimate still-life shot with 0 humans present/i);
      expect(assembled).not.toMatch(/Pure stationary still-life hold/i);
      expect(assembled).toContain('ELENA');
      expect(assembled).toContain('Macro prop and limb insert: preserve the exact Frame 1 interacting hand/limb count');
    });

    it('opts into Gemini 4 cache writes only on cold large guides and sets cacheControl off on warm repeats and short instructions', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      const shortGuide = 'Short guide text.';
      const largeGuide = 'LTX PROMPTING RULE: keep motion continuous and grounded.\n'.repeat(300);
      vi.spyOn(optimizer, 'loadGuide').mockImplementation(async (key: any) => {
        return key === 'ltx' ? largeGuide : shortGuide;
      });

      await optimizer.optimizeVideoPrompt('Shot 1 base prompt', 'ltx-2.5', { shotType: 'MS' });
      await optimizer.optimizeVideoPrompt('Shot 2 base prompt', 'ltx-2.5', { shotType: 'MCU' });
      await optimizer.optimizeImagePrompt('Shot 3 image prompt', 'flux-2-dev', { shotType: 'WS' });
      await optimizer.optimizeImagePrompt('Shot 4 image prompt', 'flux-2-dev', { shotType: 'CU' });
      await optimizer.matchRelevantPropsWithLLM('A cup sits on the desk.', [{ id: 'CUP' }]);

      const calls = (mockLLM.generateText as any).mock.calls;
      expect(calls[0][2]?.cacheControl).toBe('auto');
      expect(calls[1][2]?.cacheControl).toBe('off');
      expect(calls[2][2]?.cacheControl).toBe('auto');
      expect(calls[3][2]?.cacheControl).toBe('off');
      expect(calls[4][2]?.cacheControl).toBeUndefined();
    });

    it('preserves cinematographyLock verbatim even if the LLM omits or paraphrases it', async () => {
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      vi.spyOn(optimizer, 'loadGuide').mockResolvedValue('Guide text for video.');
      const lock = 'Shot on 35mm Kodak Vision3 500T, muted tungsten shadows, natural halation, subtle organic grain.';
      (mockLLM.generateText as any).mockResolvedValue('Optimized prompt that forgot the lock.');

      const result = await optimizer.optimizeVideoPrompt('Base prompt', 'gemini-omni-1.2-flash', {
        shotType: 'MCU',
        cinematographyLock: lock,
      });

      expect(result).toContain(lock);
      const imageResult = await optimizer.optimizeImagePrompt('Base image prompt', 'nano-banana-3', {
        shotType: 'MCU',
        cinematographyLock: lock,
      });
      expect(imageResult).toContain(lock);
    });

    it('preserves Gemini TTS inline vocal tags in CineDance v4 prompts and restores stripped tags in free-form LTX prose', async () => {
      const taggedLine = 'Wait... <short pause> did you hear that? <gasp> Someone is here.';
      const restored = restoreStrippedInlineDialogueTags(
        'A tense close-up in a dim hallway. She whispers, "Wait... did you hear that? Someone is here."',
        {
          preserveInlineDialogueTags: true,
          dialogueText: taggedLine,
          charactersInFrame: [{ character_id: 'ALICE' }],
        }
      );
      expect(restored).toContain(`"${taggedLine}"`);

      // Multi-char restores tags while replacing ellipsis before tag with comma
      const restoredMulti = restoreStrippedInlineDialogueTags(
        'She turns sharply. "Wait, did you hear that? Someone is here."',
        {
          preserveInlineDialogueTags: true,
          dialogueText: taggedLine,
          charactersInFrame: [
            { character_id: 'ALICE', screen_side: 'left' },
            { character_id: 'BOB', screen_side: 'right' },
          ],
        }
      );
      expect(restoredMulti).toContain('"Wait, <short pause> did you hear that? <gasp> Someone is here."');

      // Does not leak inline tags into ACTION TIMING and sends style + preservation lock to LLM
      const optimizer = new PromptOptimizer(mockLLM, { cacheDir: testCacheDir });
      vi.spyOn(optimizer, 'loadGuide').mockResolvedValue('LTX Guide');
      const basePrompt = [
        'SCENE CONTEXT',
        'EXACT 1 CHARACTER — NO DUPLICATES: ALICE. Interior scene. Single continuous 5.00-second shot, real time, no cuts.',
        '',
        'FIRST FRAME AND SPATIAL BLOCKING',
        '— ALICE: on screen center, standing, [ACTIVE ON-SCREEN SPEAKER].',
        '',
        'ACTION TIMING',
        '0.0–4.4s — Alice leans in and speaks quietly.',
        '4.4–5.0s — Post-speech cushion.',
        '',
        'AUDIO',
        '[AUDIO & ON-SCREEN SPEECH]',
        `The on-screen character ALICE speaks: "${taggedLine}".`,
      ].join('\n');
      (mockLLM.generateText as any).mockResolvedValue(
        `A continuous take. Alice speaks: "Wait... did you hear that? Someone is here."`
      );
      const optimized = await optimizer.optimizeVideoPrompt(basePrompt, 'ltx-2.5', {
        shotType: 'MCU',
        durationSeconds: 5.0,
        hasDialogue: true,
        isSpeakerInFrame: true,
        speakerId: 'ALICE',
        dialogueText: taggedLine,
        dialogueEmotion: 'nervous',
        dialogueStyle: 'whispered, nervous',
        preserveInlineDialogueTags: true,
        charactersInFrame: [{ character_id: 'ALICE' }],
      });
      const sentUserPrompt = (mockLLM.generateText as any).mock.calls[0][0] as string;
      expect(sentUserPrompt).toContain('Vocal Delivery Style: "whispered, nervous"');
      expect(sentUserPrompt).toContain('INLINE VOCAL TAGS LOCK');
      expect(optimized).toContain(`"${taggedLine}"`);

      // Also verify sanitizeOptimizedVideoPrompt invokes restoreStrippedInlineDialogueTags
      const san = sanitizeOptimizedVideoPrompt(
        'AUDIO\nShe says: "Wait... did you hear that? Someone is here."',
        {
          preserveInlineDialogueTags: true,
          dialogueText: taggedLine,
          charactersInFrame: [{ character_id: 'ALICE' }],
        }
      );
      expect(san).toContain(`"${taggedLine}"`);

      // Does not alter unrelated dialogue quotes when preserveInlineDialogueTags is false
      const unchanged = restoreStrippedInlineDialogueTags(
        'She says: "Wait... did you hear that? Someone is here."',
        {
          preserveInlineDialogueTags: false,
          dialogueText: taggedLine,
        }
      );
      expect(unchanged).not.toContain('<short pause>');
    });

    it('invokes onBeforeLlmCall and unloadIfUsed only on live cache-miss calls, and omits brisk/never slow for measured styles', async () => {
      const unloadMock = vi.fn().mockResolvedValue(undefined);
      const onBeforeLlmCall = vi.fn().mockResolvedValue(undefined);
      const localLlm = {
        generateText: vi.fn().mockResolvedValue('AUDIO\nAlice speaks: "Take your time."'),
        generateObject: vi.fn(),
        unload: unloadMock,
      };
      const optimizer = new PromptOptimizer(localLlm as any, {
        cacheDir: testCacheDir,
        onBeforeLlmCall,
      });
      vi.spyOn(optimizer, 'loadGuide').mockResolvedValue('LTX Guide');

      const basePrompt = [
        'SCENE CONTEXT',
        'EXACT 1 CHARACTER — NO DUPLICATES: ALICE. Interior scene. Single continuous 6.00-second shot, real time, no cuts.',
        'AUDIO',
        '[AUDIO & ON-SCREEN SPEECH]',
        'The on-screen character ALICE speaks: "Take your time.".',
      ].join('\n');

      const ctx = {
        shotType: 'MCU',
        durationSeconds: 6.0,
        hasDialogue: true,
        isSpeakerInFrame: true,
        speakerId: 'ALICE',
        dialogueText: 'Take your time.',
        dialogueEmotion: 'exhausted',
        dialogueStyle: 'measured, thoughtful, understated, restrained',
        charactersInFrame: [{ character_id: 'ALICE' }],
      };

      // Cache miss: runs onBeforeLlmCall and sends measured/natural pace wording
      await optimizer.optimizeVideoPrompt(basePrompt, 'ltx-2.5', ctx);
      expect(onBeforeLlmCall).toHaveBeenCalledTimes(1);
      const sentUserPrompt = localLlm.generateText.mock.calls[0][0] as string;
      expect(sentUserPrompt).not.toMatch(/\bbrisk\b/i);
      expect(sentUserPrompt).not.toMatch(/\bnever slow\b/i);
      expect(sentUserPrompt).toContain('ACTION TIMING SPEECH WINDOW & NATURAL CONVERSATIONAL PACE');

      // unloadIfUsed fires once after live call, then becomes a no-op
      await optimizer.unloadIfUsed();
      expect(unloadMock).toHaveBeenCalledTimes(1);
      await optimizer.unloadIfUsed();
      expect(unloadMock).toHaveBeenCalledTimes(1);

      // Memory cache hit: neither onBeforeLlmCall nor unloadIfUsed fires
      await optimizer.optimizeVideoPrompt(basePrompt, 'ltx-2.5', ctx);
      expect(onBeforeLlmCall).toHaveBeenCalledTimes(1);
      await optimizer.unloadIfUsed();
      expect(unloadMock).toHaveBeenCalledTimes(1);
    });

    it('deterministically reconciles opposite handedness on single-limb macro inserts', () => {
      const basePrompt = [
        'SCENE CONTEXT',
        '[MACRO PROP & LIMB INSERT — 0 FULL BODIES / FACES; LIMBS ONLY: HASSAN_CALLAHAN]. Macro prop & hand/limb interaction.',
        '',
        'ACTIVE REFERENCES',
        '[CHARACTER LIMB INVENTORY]',
        '- HASSAN_CALLAHAN (single left hand/limb entering from bottom-left edge): navy sleeve cuff',
        'STRICT REQUIREMENT: Only the listed character limb(s) appear.',
        '',
        'FIRST FRAME AND SPATIAL BLOCKING',
        "Frame 1 establishes the tight macro prop plate with ONLY HASSAN_CALLAHAN's single left hand/limb (bottom-left edge).",
        '',
        'ACTION TIMING',
        '[0.0–5.50s] Hassan aligns the capsules with his left hand.',
        '',
        'AUDIO',
        'Ambient room tone only.',
      ].join('\n');

      const llmOutput = [
        'ACTION TIMING',
        "[0.0–5.50s] Hassan's right hand pinches the capsule. Right fingers steady the vial.",
        '',
        'PHYSICS',
        'Right wrist rests naturally on the wood table.',
        '',
        'CHARACTER ACTING & EYE LIFE',
        'HASSAN_CALLAHAN: only the right hand, fingers, and sleeve cuff are visible.',
      ].join('\n');

      const merged = assembleStructuredDirectorVideoPrompt(basePrompt, llmOutput, {
        shotType: 'INSERT',
        interactingCharacters: ['HASSAN_CALLAHAN'],
        charactersInFrame: [],
      });
      expect(merged).toContain("Hassan's left hand pinches the capsule. Left fingers steady the vial.");
      expect(merged).toContain('Left wrist rests naturally on the wood table.');
      expect(merged).toContain('only the left hand, fingers, and sleeve cuff are visible.');
      expect(merged).not.toMatch(/\bright\s+(?:hand|fingers|wrist)\b/i);
    });
  });
});


