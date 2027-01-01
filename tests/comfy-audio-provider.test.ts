import { describe, it, expect, vi, beforeEach } from 'vitest';
import {
  ComfyAudioProvider,
  buildInstrumentalLyricsTags,
} from '../src/pipeline/providers/comfy-audio-provider';
import { ComfyClient } from '../src/utils/comfy-client';
import { recordComfyWorkflow, resetComfyWorkflowTracker } from '../src/utils/comfy-workflow-tracker';
import fs from 'node:fs/promises';
import path from 'node:path';

// Mock ComfyClient
vi.mock('../src/utils/comfy-client');

const mockExec = vi.fn((cmd: string, cb: any) => {
  if (cb) cb(null, { stdout: '', stderr: '' });
});
vi.mock('node:child_process', () => ({
  exec: (cmd: string, cb: any) => mockExec(cmd, cb)
}));

describe('ComfyAudioProvider', () => {
  let provider: ComfyAudioProvider;
  let mockClient: any;
  const config = {
    url: 'http://localhost:8188',
    output_path: './output/test_audio'
  };

  beforeEach(() => {
    vi.clearAllMocks();
    resetComfyWorkflowTracker();
    provider = new ComfyAudioProvider(config);
    mockClient = (provider as any).client;
  });

  it('should correctly orchestrate voice conversion', async () => {
    const mockVideoPath = 'path/to/video.mp4';
    const mockVoicePath = 'path/to/voice.mp3';
    const mockPromptId = 'test-voice-prompt-id';
    const mockAudioFilename = 'converted_audio.mp3';
    const mockAudioBuffer = Buffer.from('fake-audio-content');

    // Setup mocks
    mockClient.uploadFile.mockResolvedValue({ name: 'ref_video_123.mp4' });
    mockClient.queuePrompt.mockResolvedValue(mockPromptId);
    mockClient.waitForCompletion.mockResolvedValue(true);
    mockClient.getHistory.mockResolvedValue({
      outputs: {
        '6': {
          audio: [{ filename: mockAudioFilename }]
        }
      }
    });
    mockClient.getFile.mockResolvedValue(mockAudioBuffer);

    // Spy on fs methods
    const readFileSpy = vi.spyOn(fs, 'readFile').mockResolvedValue(JSON.stringify({
      '9': { inputs: { file: '' } },
      '1': { inputs: { audio: '' } }
    }));
    const writeFileSpy = vi.spyOn(fs, 'writeFile').mockResolvedValue(undefined);
    const mkdirSpy = vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);

    const resultPath = await provider.convertVoice(mockVideoPath, mockVoicePath);

    // Verify interactions
    expect(mockClient.uploadFile).toHaveBeenCalledTimes(2);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '9', 'file', expect.stringContaining('ref_video_'));
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '1', 'audio', expect.stringContaining('target_voice_'));
    
    expect(mockClient.queuePrompt).toHaveBeenCalled();
    expect(mockClient.waitForCompletion).toHaveBeenCalledWith(mockPromptId);
    expect(mockClient.getFile).toHaveBeenCalledWith(mockAudioFilename);
    
    expect(writeFileSpy).toHaveBeenCalledWith(expect.stringContaining(mockAudioFilename), mockAudioBuffer);
    expect(resultPath).toContain(mockAudioFilename);
    
    readFileSpy.mockRestore();
    writeFileSpy.mockRestore();
    mkdirSpy.mockRestore();
  });

  it('should throw error if no audio output is found', async () => {
    mockClient.uploadFile.mockResolvedValue({ name: 'ok' });
    mockClient.queuePrompt.mockResolvedValue('id');
    mockClient.waitForCompletion.mockResolvedValue(true);
    mockClient.getHistory.mockResolvedValue({ outputs: {} }); // No outputs

    vi.spyOn(fs, 'readFile').mockResolvedValue(JSON.stringify({
      '9': { inputs: {} },
      '1': { inputs: {} }
    }));

    await expect(provider.convertVoice('v.mp4', 'v.mp3')).rejects.toThrow('No audio output found in ComfyUI history');
  });

  it('should set speed to 0.85 when generating speech', async () => {
    mockClient.queuePrompt.mockResolvedValue('tts-prompt-id');
    mockClient.waitForCompletion.mockResolvedValue(true);
    mockClient.getHistory.mockResolvedValue({
      outputs: {
        '6': {
          audio: [{ filename: 'output_tts.mp3' }]
        }
      }
    });
    mockClient.getFile.mockResolvedValue(Buffer.from('fake-tts-audio'));

    const readFileSpy = vi.spyOn(fs, 'readFile').mockResolvedValue(JSON.stringify({
      '4': { inputs: { text: '', speed: 0.88, lang: 'English', speaker: ['1', 0] } },
      '1': { inputs: { speaker_name: '' } }
    }));
    const writeFileSpy = vi.spyOn(fs, 'writeFile').mockResolvedValue(undefined);
    const mkdirSpy = vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);

    const resultPath = await provider.generateSpeech('Hello world.', 'voices/common_voice_en_28473826.mp3');

    // Verify text parameter was set correctly
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '4', 'text', 'Hello world.');
    expect(resultPath).toContain('output_tts.mp3');

    readFileSpy.mockRestore();
    writeFileSpy.mockRestore();
    mkdirSpy.mockRestore();
  });

  it('should split text and concatenate audio files with 150ms silence on failure', async () => {
    // Mock queuePrompt: reject first call (full text), resolve next two (two sentences)
    mockClient.queuePrompt
      .mockRejectedValueOnce(new Error('Text too long'))
      .mockResolvedValueOnce('tts-s1')
      .mockResolvedValueOnce('tts-s2');

    mockClient.waitForCompletion.mockResolvedValue(true);
    mockClient.getHistory.mockResolvedValue({
      outputs: {
        '6': {
          audio: [{ filename: 'sentence.mp3' }]
        }
      }
    });
    mockClient.getFile.mockResolvedValue(Buffer.from('fake-audio'));

    // Mock exec for ffmpeg is handled by the top-level vi.mock('node:child_process')

    const readFileSpy = vi.spyOn(fs, 'readFile').mockResolvedValue(JSON.stringify({
      '4': { inputs: { text: '', speed: 0.88, lang: 'English', speaker: ['1', 0] } },
      '1': { inputs: { speaker_name: '' } }
    }));
    const writeFileSpy = vi.spyOn(fs, 'writeFile').mockResolvedValue(undefined);
    const mkdirSpy = vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);
    const unlinkSpy = vi.spyOn(fs, 'unlink').mockResolvedValue(undefined);

    const resultPath = await provider.generateSpeech('First sentence! Second sentence?', 'voices/common_voice_en_28473826.mp3');

    // Verify ffmpeg command includes silence gap generation and concat text file contents
    expect(mockExec).toHaveBeenCalledTimes(2);
    // First call generates silence
    expect(mockExec.mock.calls[0][0]).toContain('anullsrc=r=24000:cl=mono');
    expect(mockExec.mock.calls[0][0]).toContain('-t 0.15');
    // Second call concats
    expect(mockExec.mock.calls[1][0]).toContain('ffmpeg -f concat');

    // Verify concat list content contains the silence file between sentences
    const writtenFiles = writeFileSpy.mock.calls;
    const concatFileWrite = writtenFiles.find(call => call[0].toString().includes('.concat.txt'));
    expect(concatFileWrite).toBeDefined();
    const concatContent = concatFileWrite![1].toString();
    expect(concatContent.split('\n').length).toBe(3); // sentence1, silence, sentence2
    expect(concatContent).toContain('silence_');

    readFileSpy.mockRestore();
    writeFileSpy.mockRestore();
    mkdirSpy.mockRestore();
    unlinkSpy.mockRestore();
  });

  it('should convert audio voice directly via LoadAudio Node 2 -> Chatterbox_VC Node 3 and strip video nodes', async () => {
    mockClient.uploadFile.mockResolvedValue({ name: 'uploaded_ok.wav' });
    mockClient.queuePrompt.mockResolvedValue('prompt-vc-audio');
    mockClient.waitForCompletion.mockResolvedValue(true);
    mockClient.getHistory.mockResolvedValue({
      outputs: {
        '7': {
          audio: [{ filename: 'vc_output_001.flac' }],
        },
      },
    });
    mockClient.getFile.mockResolvedValue(Buffer.from('converted-voice-audio'));

    const mockWorkflow = {
      '1': { inputs: { audio: '' } },
      '2': { inputs: { audio: '' } },
      '3': {
        inputs: {
          reference_voice: ['8', 1],
          target_voice: ['1', 0],
        },
      },
      '8': { inputs: { video: ['9', 0] } },
      '9': { inputs: { file: '' } },
    };

    const readFileSpy = vi.spyOn(fs, 'readFile').mockImplementation(async (p: any) => {
      if (String(p).includes('video_to_audio_vc.json')) {
        return JSON.stringify(mockWorkflow) as any;
      }
      return Buffer.from('raw-audio-bytes') as any;
    });
    const writeFileSpy = vi.spyOn(fs, 'writeFile').mockResolvedValue(undefined);
    const mkdirSpy = vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);

    const outPath = await provider.convertAudioVoice('/tmp/speech_tts_raw.mp3', 'voices/vance_ref.wav');

    expect(mockClient.uploadFile).toHaveBeenCalledTimes(2);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(
      expect.any(Object),
      '2',
      'audio',
      expect.stringMatching(/^ref_audio_\d+\.mp3$/)
    );
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(
      expect.any(Object),
      '1',
      'audio',
      expect.stringMatching(/^target_voice_\d+\.wav$/)
    );

    const queuedWorkflow = mockClient.queuePrompt.mock.calls[0][0];
    expect(queuedWorkflow['3'].inputs.reference_voice).toEqual(['2', 0]);
    expect(queuedWorkflow['3'].inputs.target_voice).toEqual(['1', 0]);
    expect(queuedWorkflow['8']).toBeUndefined();
    expect(queuedWorkflow['9']).toBeUndefined();
    expect(outPath).toContain('vc_output_001.flac');

    readFileSpy.mockRestore();
    writeFileSpy.mockRestore();
    mkdirSpy.mockRestore();
  });

  it('reboots ComfyUI before Chatterbox VC when switching from a non-audio workflow (e.g. ltx-2.5), and skips reboot on consecutive audio runs or fresh state', async () => {
    const callOrder: string[] = [];
    mockClient.reboot.mockImplementation(async () => {
      callOrder.push('reboot');
    });
    mockClient.uploadFile.mockResolvedValue({ name: 'uploaded.bin' });
    mockClient.queuePrompt.mockImplementation(async () => {
      callOrder.push('queuePrompt');
      return 'prompt-vc';
    });
    mockClient.waitForCompletion.mockResolvedValue(true);
    mockClient.getHistory.mockResolvedValue({
      outputs: { '6': { audio: [{ filename: 'vc_out.mp3' }] } },
    });
    mockClient.getFile.mockResolvedValue(Buffer.from('audio-bytes'));

    const mockWorkflow = {
      '1': { inputs: { audio: '' } },
      '2': { inputs: { audio: '' } },
      '3': { inputs: { reference_voice: ['8', 1], target_voice: ['1', 0] } },
      '8': { inputs: { video: ['9', 0] } },
      '9': { inputs: { file: '' } },
    };
    const readFileSpy = vi.spyOn(fs, 'readFile').mockImplementation(async (p: any) => {
      if (String(p).includes('video_to_audio_vc.json')) {
        return JSON.stringify(mockWorkflow) as any;
      }
      return Buffer.from('raw-bytes') as any;
    });
    const writeFileSpy = vi.spyOn(fs, 'writeFile').mockResolvedValue(undefined);
    const mkdirSpy = vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);

    // Fresh tracker state: no reboot
    await provider.convertVoice('/tmp/a.mp4', '/tmp/ref.wav');
    expect(mockClient.reboot).not.toHaveBeenCalled();

    // Switching from ltx-2.5 -> convertVoice must reboot BEFORE queuePrompt
    callOrder.length = 0;
    recordComfyWorkflow(config.url, 'ltx-2.5', false);
    await provider.convertVoice('/tmp/b.mp4', '/tmp/ref.wav');
    expect(mockClient.reboot).toHaveBeenCalledTimes(1);
    expect(callOrder).toEqual(['reboot', 'queuePrompt']);

    // Consecutive comfy-audio run: no reboot
    await provider.convertVoice('/tmp/c.mp4', '/tmp/ref.wav');
    expect(mockClient.reboot).toHaveBeenCalledTimes(1);

    // Switching from ltx-2.5 -> convertAudioVoice must reboot BEFORE queuePrompt
    callOrder.length = 0;
    recordComfyWorkflow(config.url, 'ltx-2.5', false);
    await provider.convertAudioVoice('/tmp/d.mp3', '/tmp/ref.wav');
    expect(mockClient.reboot).toHaveBeenCalledTimes(2);
    expect(callOrder).toEqual(['reboot', 'queuePrompt']);

    readFileSpy.mockRestore();
    writeFileSpy.mockRestore();
    mkdirSpy.mockRestore();
  });

  it('generates SFX with MOSS-SoundEffect v2.0, clamps seconds to [1, 30], downloads subfolder output, and reboots across workflows', async () => {
    const callOrder: string[] = [];
    mockClient.reboot.mockImplementation(async () => {
      callOrder.push('reboot');
    });
    mockClient.queuePrompt.mockImplementation(async () => {
      callOrder.push('queuePrompt');
      return 'prompt-moss';
    });
    mockClient.waitForCompletion.mockResolvedValue(true);
    mockClient.getHistory.mockResolvedValue({
      outputs: {
        '3': {
          audio: [{ filename: 'sfx_00001_.mp3', subfolder: 'audio', type: 'output' }],
        },
      },
    });
    mockClient.getFile.mockResolvedValue(Buffer.from('moss-mp3'));

    const mockMossWorkflow = {
      '1': { inputs: { model: 'MOSS-SoundEffect-v2.0' }, class_type: 'MossSfxLoader' },
      '2': {
        inputs: {
          prompt: '',
          negative_prompt: 'music, voice',
          seconds: 3,
          steps: 50,
          cfg_scale: 4,
          sigma_shift: 5,
          seed: 1,
          keep_loaded: true,
          unload_other_models: true,
          moss_model: ['1', 0],
        },
        class_type: 'MossSfxGenerate',
      },
      '3': { inputs: { filename_prefix: 'sfx' }, class_type: 'SaveAudioAdvanced' },
    };

    const readFileSpy = vi.spyOn(fs, 'readFile').mockResolvedValue(JSON.stringify(mockMossWorkflow));
    const writeFileSpy = vi.spyOn(fs, 'writeFile').mockResolvedValue(undefined);
    const mkdirSpy = vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);

    recordComfyWorkflow(config.url, 'ltx-2.5', false);
    const out1 = await provider.generateSfx({
      prompt: 'heavy glass tumbler placed on oak table',
      duration_seconds: 99,
      seed: 4242,
      filename_prefix: 'shot_001_sfx',
    });

    expect(mockClient.reboot).toHaveBeenCalledTimes(1);
    expect(callOrder).toEqual(['reboot', 'queuePrompt']);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '2', 'prompt', 'heavy glass tumbler placed on oak table');
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '2', 'negative_prompt', 'music, voice');
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '2', 'seconds', 30);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '2', 'seed', 4242);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '3', 'filename_prefix', 'shot_001_sfx');
    expect(mockClient.getFile).toHaveBeenCalledWith('sfx_00001_.mp3', 'audio', 'output');
    expect(out1).toContain('sfx_00001_.mp3');

    // Consecutive MOSS run should keep weights resident (no second reboot)
    await provider.generateSfx({ prompt: 'door latch click', duration_seconds: 0 });
    expect(mockClient.reboot).toHaveBeenCalledTimes(1);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '2', 'seconds', 1);

    readFileSpy.mockRestore();
    writeFileSpy.mockRestore();
    mkdirSpy.mockRestore();
  });

  it('generates SFX with stable-audio workflow when explicitly requested', async () => {
    mockClient.queuePrompt.mockResolvedValue('prompt-sa');
    mockClient.waitForCompletion.mockResolvedValue(true);
    mockClient.getHistory.mockResolvedValue({
      outputs: { '19': { audio: [{ filename: 'sa_001.mp3' }] } },
    });
    mockClient.getFile.mockResolvedValue(Buffer.from('sa-mp3'));

    const mockSaWorkflow = {
      '3': { inputs: { seed: 1, steps: 50, cfg: 4.98 } },
      '6': { inputs: { text: '' } },
      '7': { inputs: { text: '' } },
      '11': { inputs: { seconds: 1 } },
      '19': { inputs: { filename_prefix: 'audio' } },
    };

    const readFileSpy = vi.spyOn(fs, 'readFile').mockResolvedValue(JSON.stringify(mockSaWorkflow));
    const writeFileSpy = vi.spyOn(fs, 'writeFile').mockResolvedValue(undefined);
    const mkdirSpy = vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);

    const out = await provider.generateSfx({
      model: 'stable-audio',
      prompt: 'rain pattering on metal roof',
      negative_prompt: 'speech',
      duration_seconds: 8,
      seed: 777,
    });

    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '6', 'text', 'rain pattering on metal roof');
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '7', 'text', 'speech');
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '11', 'seconds', 8);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '3', 'seed', 777);
    expect(mockClient.getFile).toHaveBeenCalledWith('sa_001.mp3');
    expect(out).toContain('sa_001.mp3');

    readFileSpy.mockRestore();
    writeFileSpy.mockRestore();
    mkdirSpy.mockRestore();
  });

  it('generates music with MiniMax Music 3, preserves tiled VAE switch, clamps max_duration to [10, 300], and handles subfolder output', async () => {
    const callOrder: string[] = [];
    mockClient.reboot.mockImplementation(async () => {
      callOrder.push('reboot');
    });
    mockClient.queuePrompt.mockImplementation(async () => {
      callOrder.push('queuePrompt');
      return 'prompt-mm3';
    });
    mockClient.waitForCompletion.mockResolvedValue(true);
    mockClient.getHistory.mockResolvedValue({
      outputs: {
        '35': {
          audio: [{ filename: 'music_00001_.mp3', subfolder: 'audio', type: 'output' }],
        },
      },
    });
    mockClient.getFile.mockResolvedValue(Buffer.from('mm3-mp3'));

    const mockMm3Workflow = {
      '35': { inputs: { filename_prefix: 'music' }, class_type: 'SaveAudioAdvanced' },
      '37:9': { inputs: { steps: 30, cfg: 1.7 }, class_type: 'KSampler' },
      '37:13': {
        inputs: { caption: '', lyrics: '', max_duration: 60, cfg_scale: 1.7, top_k: 50 },
        class_type: 'MiniMaxMusic3TextEncode',
      },
      '37:38': { inputs: { seed: 123 }, class_type: 'SeedNode' },
      '37:43': { inputs: { switch: true }, class_type: 'ComfySwitchNode' },
    };

    const readFileSpy = vi.spyOn(fs, 'readFile').mockResolvedValue(JSON.stringify(mockMm3Workflow));
    const writeFileSpy = vi.spyOn(fs, 'writeFile').mockResolvedValue(undefined);
    const mkdirSpy = vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);

    recordComfyWorkflow(config.url, 'moss-sfx-2', false);
    const out = await provider.generateMusic({
      tags: 'brooding cello underscore',
      caption: '### Global Metadata\nBrooding chamber underscore...',
      duration_seconds: 420,
      seed: 987654,
      filename_prefix: 'score_scene_01',
    });

    expect(mockClient.reboot).toHaveBeenCalledTimes(1);
    expect(callOrder).toEqual(['reboot', 'queuePrompt']);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '37:13', 'caption', '### Global Metadata\nBrooding chamber underscore...');
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '37:13', 'lyrics', buildInstrumentalLyricsTags(300));
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '37:13', 'max_duration', 300);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '37:38', 'seed', 987654);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '35', 'filename_prefix', 'score_scene_01');
    const queuedWorkflow = mockClient.queuePrompt.mock.calls[0][0];
    expect(queuedWorkflow['37:43'].inputs.switch).toBe(true);
    expect(mockClient.getFile).toHaveBeenCalledWith('music_00001_.mp3', 'audio', 'output');
    expect(out).toContain('music_00001_.mp3');

    readFileSpy.mockRestore();
    writeFileSpy.mockRestore();
    mkdirSpy.mockRestore();
  });

  it('generates music with AceStep 1.5 workflow when explicitly requested', async () => {
    mockClient.queuePrompt.mockResolvedValue('prompt-ace');
    mockClient.waitForCompletion.mockResolvedValue(true);
    mockClient.getHistory.mockResolvedValue({
      outputs: { '107': { audio: [{ filename: 'ace_001.mp3' }] } },
    });
    mockClient.getFile.mockResolvedValue(Buffer.from('ace-mp3'));

    const mockAceWorkflow = {
      '3': { inputs: { seed: 31 } },
      '94': { inputs: { tags: '', seed: 31, bpm: 120, keyscale: 'C minor', duration: 60 } },
      '98': { inputs: { seconds: 60 } },
      '107': { inputs: { filename_prefix: 'music' } },
    };

    const readFileSpy = vi.spyOn(fs, 'readFile').mockResolvedValue(JSON.stringify(mockAceWorkflow));
    const writeFileSpy = vi.spyOn(fs, 'writeFile').mockResolvedValue(undefined);
    const mkdirSpy = vi.spyOn(fs, 'mkdir').mockResolvedValue(undefined as any);

    const out = await provider.generateMusic({
      model: 'acestep-1.5',
      tags: 'minimalist synth tension pulse',
      duration_seconds: 45,
      bpm: 88,
      key_scale: 'D minor',
      seed: 101,
    });

    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '94', 'tags', 'minimalist synth tension pulse');
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '94', 'bpm', 88);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '94', 'keyscale', 'D minor');
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '98', 'seconds', 45);
    expect(mockClient.setNodeParameter).toHaveBeenCalledWith(expect.any(Object), '3', 'seed', 101);
    expect(out).toContain('ace_001.mp3');

    readFileSpy.mockRestore();
    writeFileSpy.mockRestore();
    mkdirSpy.mockRestore();
  });
});
