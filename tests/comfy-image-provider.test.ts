import { describe, it, expect, vi, beforeEach } from 'vitest';
import { ComfyImageProvider, formatQwenImagePrompt } from '../src/pipeline/providers/comfy-image-provider';
import { ComfyClient } from '../src/utils/comfy-client';
import fs from 'node:fs/promises';
import path from 'node:path';

vi.mock('../src/utils/comfy-client');
vi.mock('node:fs/promises');

describe('ComfyImageProvider', () => {
  let provider: ComfyImageProvider;
  let mockClient: any;

  beforeEach(() => {
    vi.clearAllMocks();
    mockClient = {
      reboot: vi.fn().mockResolvedValue(undefined),
      freeCache: vi.fn().mockResolvedValue(undefined),
      queuePrompt: vi.fn().mockResolvedValue('test-prompt-id'),
      waitForCompletion: vi.fn().mockResolvedValue(true),
      getHistory: vi.fn().mockResolvedValue({
        outputs: {
          '9': {
            images: [{ filename: 'test-image.png' }]
          }
        }
      }),
      getFile: vi.fn().mockResolvedValue(Buffer.from('fake-image-data')),
      uploadFile: vi.fn().mockResolvedValue({ name: 'test.png' }),
      setNodeParameter: vi.fn().mockImplementation((workflow: any, nodeId: string, key: string, value: any) => {
        if (!workflow[nodeId]) workflow[nodeId] = { inputs: {} };
        if (!workflow[nodeId].inputs) workflow[nodeId].inputs = {};
        workflow[nodeId].inputs[key] = value;
      }),
      close: vi.fn().mockResolvedValue(undefined),
    };
    (ComfyClient as any).mockImplementation(function() {
      return mockClient;
    });
    
    // Mock workflow file read
    (fs.readFile as any).mockImplementation((file: string) => {
      if (file.endsWith('rtx_image_upscale.json')) {
        return Promise.resolve(JSON.stringify({
          '1': { inputs: { 'resize_type': 'scale by multiplier', 'resize_type.scale': 2, 'quality': 'ULTRA', images: ['2', 0] } },
          '2': { inputs: { image: '' } },
          '3': { inputs: { filename_prefix: 'rtx_upscaled_image_ComfyUI', images: ['1', 0] } }
        }));
      }
      if (file.endsWith('image_to_image_flux2_dev.json')) {
        return Promise.resolve(JSON.stringify({
          '42': { inputs: { image: '' } },
          '46': { inputs: { image: '' } },
          '62:6': { inputs: { text: '' } },
          '62:25': { inputs: { noise_seed: 0 } },
          '9': { inputs: { filename_prefix: 'Flux2' } }
        }));
      }
      if (file.endsWith('image_to_image_qwen_image_2_1.json')) {
        return Promise.resolve(JSON.stringify({
          '461': { inputs: { filename_prefix: 'Qwen_image_2.1', images: ['459:457', 0] }, class_type: 'SaveImageAdvanced' },
          '470': { inputs: { image: 'portrait_model_denim.png' }, class_type: 'LoadImage' },
          '475': { inputs: { image: 'clothing_light_blue_denim_shirt.png' }, class_type: 'LoadImage' },
          '459:456': { inputs: { width: 1024, height: 1024, batch_size: 1 }, class_type: 'EmptyLatentImage' },
          '459:458': { inputs: { seed: 204393552275824, steps: 25, cfg: 1 }, class_type: 'KSampler' },
          '459:468': { inputs: { switch: false, on_false: ['459:474', 2], on_true: ['459:456', 0] }, class_type: 'ComfySwitchNode' },
          '459:474': {
            inputs: {
              prompt: ['459:480', 0],
              negative_prompt: '',
              resolution: 0,
              'images.image_1': ['470', 0],
              'images.image_6': ['475', 0],
              'images.image_2': ['475', 0],
            },
            class_type: 'TextEncodeQwenImage21'
          },
          '459:484': { inputs: { switch: true, on_false: '', on_true: ['459:500', 0] }, class_type: 'ComfySwitchNode' },
          '459:485': {
            inputs: {
              'images.image0': ['470', 0],
              'images.image1': ['475', 0],
              'images.image8': ['475', 0],
            },
            class_type: 'BatchImagesNode'
          },
          '459:500': {
            inputs: {
              prompt: '',
              max_length: 4096,
              'sampling_mode.seed': 204393552275824,
              image: ['459:485', 0],
            },
            class_type: 'TextGenerate'
          }
        }));
      }
      if (file.endsWith('.json')) {
        return Promise.resolve(JSON.stringify({
          '57:27': { inputs: { text: '' } }
        }));
      }
      return Promise.resolve(Buffer.from('fake-workflow-data'));
    });
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    provider = new ComfyImageProvider({
      url: 'http://localhost:8188',
      output_path: '/tmp/comfy-output'
    });
  });

  it('should reboot ComfyUI, generate an image and return a buffer', async () => {
    const prompt = 'A beautiful cinematic landscape';
    const buffer = await provider.generateImage(prompt);

    expect(mockClient.reboot).toHaveBeenCalled();
    expect(buffer.toString()).toBe('fake-image-data');
    expect(mockClient.queuePrompt).toHaveBeenCalled();
    expect(mockClient.waitForCompletion).toHaveBeenCalledWith('test-prompt-id');
    expect(mockClient.getFile).toHaveBeenCalledWith('test-image.png');
    expect(fs.writeFile).toHaveBeenCalledWith(expect.stringContaining('test-image.png'), expect.anything());
  });

  it('should generate multiple shots sequentially', async () => {
    const fixedBlock = "Diner scene, red booths.";
    const shots = [
      { prompt: "Wide shot" },
      { prompt: "Close up" }
    ];

    const results = await provider.generateSceneShots(fixedBlock, shots);

    expect(results).toHaveLength(2);
    expect(mockClient.reboot).toHaveBeenCalledTimes(2);
    expect(mockClient.queuePrompt).toHaveBeenCalledTimes(2);
    
    // Check if prompt was combined correctly for the first shot
    const firstWorkflow = mockClient.queuePrompt.mock.calls[0][0];
    expect(firstWorkflow['57:27'].inputs.text).toContain(fixedBlock);
    expect(firstWorkflow['57:27'].inputs.text).toContain(shots[0].prompt);
  });

  it('should reboot ComfyUI and edit mannequins using Flux.2 Dev workflow', async () => {
    const fluxProvider = new ComfyImageProvider({
      url: 'http://localhost:8188',
      output_path: '/tmp/comfy-output',
      imageModel: 'flux-2-dev'
    });

    const sceneImage = Buffer.from('scene-image-bytes');
    const charSheet = Buffer.from('char-sheet-bytes');
    const editPrompt = 'Replace green mannequin with Alice';

    const result = await fluxProvider.editMannequin(sceneImage, [charSheet], editPrompt);

    expect(mockClient.reboot).toHaveBeenCalled();
    expect(result.toString()).toBe('fake-image-data');
    expect(mockClient.uploadFile).toHaveBeenCalledTimes(2);

    const queuedWorkflow = mockClient.queuePrompt.mock.calls[0][0];
    expect(queuedWorkflow['42'].inputs.image).toMatch(/^flux2_img1_/);
    expect(queuedWorkflow['46'].inputs.image).toMatch(/^flux2_img2_/);
    expect(queuedWorkflow['62:6'].inputs.text).toBe(editPrompt);
    expect(queuedWorkflow['62:25'].inputs.noise_seed).toBeDefined();
    expect(mockClient.waitForCompletion).toHaveBeenCalledWith('test-prompt-id', 900000);
    expect(mockClient.getFile).toHaveBeenCalledWith('test-image.png');
  });

  it('should fallback image 2 to scene image when character sheets is empty in editMannequin', async () => {
    const fluxProvider = new ComfyImageProvider({
      url: 'http://localhost:8188',
      output_path: '/tmp/comfy-output',
      imageModel: 'flux-2-dev'
    });

    const sceneImage = Buffer.from('realism-pass-input');
    const editPrompt = 'Convert to photorealistic architectural photo';

    const result = await fluxProvider.editMannequin(sceneImage, [], editPrompt);

    expect(mockClient.reboot).toHaveBeenCalled();
    expect(result.toString()).toBe('fake-image-data');
    expect(mockClient.uploadFile).toHaveBeenCalledTimes(2);
    // Both image 1 and image 2 uploaded with scene image content
    expect(mockClient.uploadFile).toHaveBeenNthCalledWith(1, sceneImage, expect.stringContaining('flux2_img1_'));
    expect(mockClient.uploadFile).toHaveBeenNthCalledWith(2, sceneImage, expect.stringContaining('flux2_img2_'));
  });

  it('should use Flux.2 Dev workflow in generateImage when configured with flux-2-dev and labeledImages', async () => {
    const fluxProvider = new ComfyImageProvider({
      url: 'http://localhost:8188',
      output_path: '/tmp/comfy-output',
      imageModel: 'flux-2-dev'
    });

    const beauty = Buffer.from('beauty-frame');
    const charRef = Buffer.from('char-ref');

    const result = await fluxProvider.generateImage('Style shot prompt', {
      labeledImages: {
        beauty,
        character_alice: charRef,
      }
    });

    expect(mockClient.reboot).toHaveBeenCalledTimes(1);
    expect(result.toString()).toBe('fake-image-data');
    expect(mockClient.uploadFile).toHaveBeenCalledTimes(2);
    expect(mockClient.uploadFile).toHaveBeenNthCalledWith(1, beauty, expect.stringContaining('flux2_img1_'));
    expect(mockClient.uploadFile).toHaveBeenNthCalledWith(2, charRef, expect.stringContaining('flux2_img2_'));
  });

  it('should retry and reboot on transient failure in editMannequin', async () => {
    const fluxProvider = new ComfyImageProvider({
      url: 'http://localhost:8188',
      output_path: '/tmp/comfy-output',
      imageModel: 'flux-2-dev'
    });

    mockClient.queuePrompt
      .mockRejectedValueOnce(new Error('CUDA Out of Memory'))
      .mockResolvedValueOnce('test-prompt-id');

    // Use fake timers to fast forward the 10s retry wait
    vi.useFakeTimers();

    const sceneImage = Buffer.from('scene-image-bytes');
    const editPrompt = 'Replace green mannequin with Alice';

    const promise = fluxProvider.editMannequin(sceneImage, [], editPrompt);
    await vi.advanceTimersByTimeAsync(10000);
    const result = await promise;

    expect(result.toString()).toBe('fake-image-data');
    expect(mockClient.reboot).toHaveBeenCalledTimes(2);
    expect(mockClient.queuePrompt).toHaveBeenCalledTimes(2);

    vi.useRealTimers();
  });

  it('should upscale image using RTX Video Super Resolution workflow', async () => {
    const inputBuf = Buffer.from('input-1k-image');
    const result = await provider.upscaleImage(inputBuf, 2);

    expect(mockClient.reboot).toHaveBeenCalledTimes(1);
    expect(mockClient.uploadFile).toHaveBeenCalledWith(inputBuf, expect.stringContaining('upscale_input_'));
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), '1', 'resize_type.scale', 2);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.anything(), '2', 'image', expect.stringContaining('upscale_input_'));
    expect(mockClient.queuePrompt).toHaveBeenCalled();
    expect(mockClient.waitForCompletion).toHaveBeenCalledWith('test-prompt-id', 300000);
    expect(mockClient.getFile).toHaveBeenCalledWith('test-image.png');
    expect(fs.writeFile).toHaveBeenCalledWith(expect.stringContaining('test-image.png'), expect.anything());
    expect(result.toString()).toBe('fake-image-data');
  });

  it('should return original buffer when scale is <= 1', async () => {
    const inputBuf = Buffer.from('original-image');
    const result = await provider.upscaleImage(inputBuf, 1);

    expect(mockClient.reboot).not.toHaveBeenCalled();
    expect(mockClient.queuePrompt).not.toHaveBeenCalled();
    expect(result).toBe(inputBuf);
  });

  it('should retry and reboot on transient failure in upscaleImage', async () => {
    mockClient.queuePrompt
      .mockRejectedValueOnce(new Error('CUDA Out of Memory'))
      .mockResolvedValueOnce('test-prompt-id');

    vi.useFakeTimers();

    const inputBuf = Buffer.from('input-image');
    const promise = provider.upscaleImage(inputBuf, 2);
    await vi.advanceTimersByTimeAsync(10000);
    const result = await promise;

    expect(result.toString()).toBe('fake-image-data');
    expect(mockClient.reboot).toHaveBeenCalledTimes(2);
    expect(mockClient.queuePrompt).toHaveBeenCalledTimes(2);

    vi.useRealTimers();
  });

  it('should throw error if output path is missing', async () => {
    const invalidProvider = new ComfyImageProvider({ url: 'http://localhost:8188' } as any);
    await expect(invalidProvider.generateImage('test')).rejects.toThrow('COMFYUI_OUTPUT_PATH');
    await expect(invalidProvider.upscaleImage(Buffer.from('test'), 2)).rejects.toThrow('COMFYUI_OUTPUT_PATH');
  });

  describe('Qwen Image 2.1 workflow', () => {
    it('should normalize prompt tags for single-image and multi-image edits', () => {
      expect(formatQwenImagePrompt('Upgrade image_1 to photorealistic cinema.', 1)).toBe(
        'Upgrade the image to photorealistic cinema.'
      );
      expect(formatQwenImagePrompt('Keep <image1> untouched.', 1)).toBe(
        'Keep the image untouched.'
      );

      const multi = formatQwenImagePrompt(
        'Replace green figure in image_1 with character from image_2 matching lighting from image_3.',
        3,
        {
          inputImageLabel: 'image_1 (input scene with colored human figure)',
          referenceLabels: ['character reference sheet for MARCUS', 'canonical lighting swatch'],
        }
      );
      expect(multi).toContain('Input images:');
      expect(multi).toContain('- <image1>: input scene with colored human figure');
      expect(multi).toContain('- <image2>: character reference sheet for MARCUS');
      expect(multi).toContain('- <image3>: canonical lighting swatch');
      expect(multi).toContain('Replace green figure in <image1> with character from <image2> matching lighting from <image3>.');
    });

    it('should wire 3+ images cleanly, strip stale template links, and extract SaveImageAdvanced output', async () => {
      mockClient.getHistory.mockResolvedValue({
        outputs: {
          '459:480': { text: ['Rewritten prompt from Qwen 3.5 9B enhancer'] },
          '461': { images: [{ filename: 'Qwen_image_2.1_00001_.png' }] },
        }
      });

      const qwenProvider = new ComfyImageProvider({
        url: 'http://localhost:8188',
        output_path: '/tmp/comfy-output',
        imageModel: 'qwen-image-2.1',
      });

      const sceneImage = Buffer.from('scene-img');
      const charSheet = Buffer.from('char-sheet');
      const lightingSwatch = Buffer.from('light-swatch');

      const result = await qwenProvider.editMannequin(
        sceneImage,
        [charSheet, lightingSwatch],
        'Replace GREEN mannequin in image_1 with MARCUS from image_2 using lighting from image_3.',
        {
          imageSize: '2K',
          seed: 424242,
          inputImageLabel: 'image_1 (input scene)',
          referenceLabels: ['MARCUS sheet', 'lighting swatch'],
        } as any
      );

      expect(result.toString()).toBe('fake-image-data');
      expect(mockClient.freeCache).toHaveBeenCalledTimes(1);
      expect(mockClient.reboot).not.toHaveBeenCalled();
      expect(mockClient.uploadFile).toHaveBeenCalledTimes(3);
      expect(mockClient.uploadFile).toHaveBeenNthCalledWith(1, sceneImage, expect.stringContaining('qwen21_img1_'));
      expect(mockClient.uploadFile).toHaveBeenNthCalledWith(2, charSheet, expect.stringContaining('qwen21_img2_'));
      expect(mockClient.uploadFile).toHaveBeenNthCalledWith(3, lightingSwatch, expect.stringContaining('qwen21_img3_'));

      const queuedWorkflow = mockClient.queuePrompt.mock.calls[0][0];
      expect(queuedWorkflow['470'].inputs.image).toMatch(/^qwen21_img1_/);
      expect(queuedWorkflow['475'].inputs.image).toMatch(/^qwen21_img2_/);
      expect(queuedWorkflow['901'].class_type).toBe('LoadImage');
      expect(queuedWorkflow['901'].inputs.image).toMatch(/^qwen21_img3_/);

      // Stale image_6 / image8 links stripped and real 1..3 wired
      expect(queuedWorkflow['459:474'].inputs['images.image_6']).toBeUndefined();
      expect(queuedWorkflow['459:474'].inputs['images.image_1']).toEqual(['470', 0]);
      expect(queuedWorkflow['459:474'].inputs['images.image_2']).toEqual(['475', 0]);
      expect(queuedWorkflow['459:474'].inputs['images.image_3']).toEqual(['901', 0]);
      expect(queuedWorkflow['459:474'].inputs.resolution).toBe(2048);

      expect(queuedWorkflow['459:485'].inputs['images.image8']).toBeUndefined();
      expect(queuedWorkflow['459:485'].inputs['images.image0']).toEqual(['470', 0]);
      expect(queuedWorkflow['459:485'].inputs['images.image1']).toEqual(['475', 0]);
      expect(queuedWorkflow['459:485'].inputs['images.image2']).toEqual(['901', 0]);
      expect(queuedWorkflow['459:500'].inputs.image).toEqual(['459:485', 0]);

      expect(queuedWorkflow['459:484'].inputs.switch).toBe(true);
      expect(queuedWorkflow['459:500'].inputs.prompt).toContain('<image1>');
      expect(queuedWorkflow['459:500'].inputs.prompt).toContain('<image2>');
      expect(queuedWorkflow['459:500'].inputs.prompt).toContain('<image3>');
      expect(queuedWorkflow['459:484'].inputs.on_false).toBe(queuedWorkflow['459:500'].inputs.prompt);
      expect(queuedWorkflow['459:458'].inputs.seed).toBe(424242);
      expect(queuedWorkflow['459:500'].inputs['sampling_mode.seed']).toBe(424242);
      expect(queuedWorkflow['459:500'].inputs.max_length).toBe(6144);
      expect(queuedWorkflow['459:468'].inputs.switch).toBe(false);

      expect(mockClient.getFile).toHaveBeenCalledWith('Qwen_image_2.1_00001_.png');
    });

    it('should support single-image editMannequin without BatchImagesNode or unused LoadImage 475', async () => {
      mockClient.getHistory.mockResolvedValue({
        outputs: {
          '461': { images: [{ filename: 'Qwen_image_2.1_single.png' }] },
        }
      });

      const qwenProvider = new ComfyImageProvider({
        url: 'http://localhost:8188',
        output_path: '/tmp/comfy-output',
        imageModel: 'qwen-image-2.1',
      });

      const sceneImage = Buffer.from('realism-pass-input');
      await qwenProvider.editMannequin(
        sceneImage,
        [],
        'Upgrade surfaces in image_1 to photorealistic cinema.',
        { imageSize: '1280x720' }
      );

      expect(mockClient.uploadFile).toHaveBeenCalledTimes(1);
      const queuedWorkflow = mockClient.queuePrompt.mock.calls[0][0];
      expect(queuedWorkflow['475']).toBeUndefined();
      expect(queuedWorkflow['459:485']).toBeUndefined();
      expect(queuedWorkflow['459:500'].inputs.image).toEqual(['470', 0]);
      expect(queuedWorkflow['459:474'].inputs['images.image_1']).toEqual(['470', 0]);
      expect(queuedWorkflow['459:474'].inputs['images.image_2']).toBeUndefined();
      expect(queuedWorkflow['459:474'].inputs['images.image_6']).toBeUndefined();
      expect(queuedWorkflow['459:500'].inputs.prompt).toBe('Upgrade surfaces in the image to photorealistic cinema.');
      expect(queuedWorkflow['459:468'].inputs.switch).toBe(true);
      expect(queuedWorkflow['459:456'].inputs.width).toBe(1280);
      expect(queuedWorkflow['459:456'].inputs.height).toBe(720);
      expect(queuedWorkflow['459:474'].inputs.resolution).toBe(0);
    });

    it('should forward all labeledImages (up to 10) in generateImage when configured with qwen-image-2.1', async () => {
      mockClient.getHistory.mockResolvedValue({
        outputs: {
          '461': { images: [{ filename: 'Qwen_image_2.1_montage.png' }] },
        }
      });

      const qwenProvider = new ComfyImageProvider({
        url: 'http://localhost:8188',
        output_path: '/tmp/comfy-output',
        imageModel: 'qwen-image-2.1',
      });

      await qwenProvider.generateImage('Compose scene with Alice and Bob.', {
        labeledImages: {
          beauty: Buffer.from('beauty-frame'),
          character_alice: Buffer.from('alice-ref'),
          character_bob: Buffer.from('bob-ref'),
        },
        imageSize: '1K',
      });

      expect(mockClient.uploadFile).toHaveBeenCalledTimes(3);
      const queuedWorkflow = mockClient.queuePrompt.mock.calls[0][0];
      expect(queuedWorkflow['459:474'].inputs['images.image_3']).toEqual(['901', 0]);
      expect(queuedWorkflow['459:474'].inputs.resolution).toBe(1024);
      expect(queuedWorkflow['459:500'].inputs.prompt).toContain('- <image1>: beauty');
      expect(queuedWorkflow['459:500'].inputs.prompt).toContain('- <image2>: character_alice');
      expect(queuedWorkflow['459:500'].inputs.prompt).toContain('- <image3>: character_bob');
    });

    it('should set 459:484 switch to false when refinePrompt is false in config or options', async () => {
      mockClient.getHistory.mockResolvedValue({
        outputs: {
          '461': { images: [{ filename: 'Qwen_image_2.1_direct.png' }] },
        }
      });

      const qwenProvider = new ComfyImageProvider({
        url: 'http://localhost:8188',
        output_path: '/tmp/comfy-output',
        imageModel: 'qwen-image-2.1',
        refinePrompt: false,
      });

      await qwenProvider.editMannequin(
        Buffer.from('scene-img'),
        [Buffer.from('char-sheet')],
        'Replace GREEN figure in image_1 with character from image_2.'
      );

      const firstWorkflow = mockClient.queuePrompt.mock.calls[0][0];
      expect(firstWorkflow['459:484'].inputs.switch).toBe(false);
      expect(firstWorkflow['459:484'].inputs.on_false).toContain('<image1>');

      // Also verify per-call override when config defaults to true
      const qwenDefaultProvider = new ComfyImageProvider({
        url: 'http://localhost:8188',
        output_path: '/tmp/comfy-output',
        imageModel: 'qwen-image-2.1',
      });
      await qwenDefaultProvider.editMannequin(
        Buffer.from('scene-img'),
        [Buffer.from('char-sheet')],
        'Direct prompt override.',
        { refinePrompt: false }
      );
      const secondWorkflow = mockClient.queuePrompt.mock.calls[1][0];
      expect(secondWorkflow['459:484'].inputs.switch).toBe(false);
      expect(secondWorkflow['459:484'].inputs.on_false).toBe('Direct prompt override.');
    });

    it('should retry with refine_prompt=false when Qwen Prompt Enhancer returns empty output', async () => {
      mockClient.queuePrompt
        .mockResolvedValueOnce('prompt-attempt-1')
        .mockResolvedValueOnce('prompt-attempt-2');
      mockClient.getHistory
        .mockResolvedValueOnce({
          outputs: {
            '459:480': { text: [''] },
            '461': { images: [{ filename: 'Qwen_image_2.1_bad_empty.png' }] },
          }
        })
        .mockResolvedValueOnce({
          outputs: {
            '461': { images: [{ filename: 'Qwen_image_2.1_retry_direct.png' }] },
          }
        });

      const qwenProvider = new ComfyImageProvider({
        url: 'http://localhost:8188',
        output_path: '/tmp/comfy-output',
        imageModel: 'qwen-image-2.1',
      });

      const result = await qwenProvider.editMannequin(
        Buffer.from('scene-img'),
        [Buffer.from('char-sheet')],
        'Replace GREEN figure in image_1 with character from image_2.'
      );

      expect(result.toString()).toBe('fake-image-data');
      expect(mockClient.freeCache).toHaveBeenCalledTimes(1);
      expect(mockClient.reboot).toHaveBeenCalledTimes(1);
      expect(mockClient.queuePrompt).toHaveBeenCalledTimes(2);
      expect(mockClient.queuePrompt.mock.calls[0][0]['459:484'].inputs.switch).toBe(true);
      expect(mockClient.queuePrompt.mock.calls[1][0]['459:484'].inputs.switch).toBe(false);
      expect(mockClient.getFile).toHaveBeenCalledTimes(1);
      expect(mockClient.getFile).toHaveBeenCalledWith('Qwen_image_2.1_retry_direct.png');
    });

    it('should skip per-pass freeCache and reboot on Qwen Image 2.1 attempt 1 when freeCachePerPass is false', async () => {
      mockClient.getHistory.mockResolvedValueOnce({
        outputs: {
          '461': { images: [{ filename: 'Qwen_image_2.1_ok.png' }] },
        },
      });

      const qwenProvider = new ComfyImageProvider({
        url: 'http://localhost:8188',
        output_path: '/tmp/comfy-output',
        imageModel: 'qwen-image-2.1',
        freeCachePerPass: false,
      });

      const result = await qwenProvider.editMannequin(
        Buffer.from('scene-img'),
        [Buffer.from('char-sheet')],
        'Replace GREEN figure in image_1 with character from image_2.'
      );

      expect(result.toString()).toBe('fake-image-data');
      expect(mockClient.freeCache).not.toHaveBeenCalled();
      expect(mockClient.reboot).not.toHaveBeenCalled();
      expect(mockClient.queuePrompt).toHaveBeenCalledTimes(1);
    });

    it('should still call reboot on Qwen Image 2.1 retry attempt 2 when freeCachePerPass is false', async () => {
      mockClient.queuePrompt
        .mockRejectedValueOnce(new Error('Transient failure'))
        .mockResolvedValueOnce('prompt-attempt-2');
      mockClient.getHistory.mockResolvedValueOnce({
        outputs: {
          '461': { images: [{ filename: 'Qwen_image_2.1_retry_ok.png' }] },
        },
      });

      vi.useFakeTimers();

      const qwenProvider = new ComfyImageProvider({
        url: 'http://localhost:8188',
        output_path: '/tmp/comfy-output',
        imageModel: 'qwen-image-2.1',
        freeCachePerPass: false,
      });

      const promise = qwenProvider.editMannequin(
        Buffer.from('scene-img'),
        [Buffer.from('char-sheet')],
        'Replace GREEN figure in image_1 with character from image_2.'
      );
      await vi.advanceTimersByTimeAsync(10000);
      const result = await promise;

      expect(result.toString()).toBe('fake-image-data');
      expect(mockClient.freeCache).not.toHaveBeenCalled();
      expect(mockClient.reboot).toHaveBeenCalledTimes(1);
      expect(mockClient.queuePrompt).toHaveBeenCalledTimes(2);

      vi.useRealTimers();
    });
  });
});
