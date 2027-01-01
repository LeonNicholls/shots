import { describe, it, expect, vi, beforeEach } from 'vitest';
import { ComfyAudioProvider } from '../src/pipeline/providers/comfy-audio-provider';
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
});
