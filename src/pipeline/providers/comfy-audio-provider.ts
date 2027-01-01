import fs from 'node:fs/promises';
import path from 'node:path';
import { ComfyClient } from '../../utils/comfy-client';
import { getComfyWorkflowState, recordComfyWorkflow } from '../../utils/comfy-workflow-tracker';
import { AudioProvider } from '../../types/providers';
import { MMAudioProvider } from './mmaudio-provider';

export interface ComfyAudioProviderConfig {
  url: string;
  output_path: string;
  mmaudio?: {
    path: string;
    venv_path: string;
  };
}

/**
 * Audio provider implementation using local ComfyUI and MMAudio.
 */
export class ComfyAudioProvider implements AudioProvider {
  private client: ComfyClient;
  private baseUrl: string;
  private outputPath: string;
  private mmaudioProvider?: MMAudioProvider;

  constructor(private config: ComfyAudioProviderConfig | string) {
    const url = typeof config === 'string' ? config : config.url;
    const outputPath = typeof config === 'string' ? './output' : config.output_path;
    this.baseUrl = url;
    this.client = new ComfyClient({ baseUrl: url });
    this.outputPath = outputPath;

    if (typeof config !== 'string' && config.mmaudio) {
      this.mmaudioProvider = new MMAudioProvider(
        config.mmaudio.path,
        config.mmaudio.venv_path,
        config.output_path
      );
    }
  }

  /**
   * Unloads resident non-audio ComfyUI models (e.g. LTX 2.5 transformer/VAEs) before queueing
   * Chatterbox VC or Kokoro TTS so custom audio nodes allocating directly on CUDA do not collide
   * with DynamicVRAM video weights.
   */
  private async prepareVramForAudioWorkflow(): Promise<void> {
    const prev = getComfyWorkflowState(this.baseUrl);
    if (
      prev &&
      prev.tag !== 'comfy-audio' &&
      typeof (this.client as any).reboot === 'function'
    ) {
      await this.client.reboot();
    }
    recordComfyWorkflow(this.baseUrl, 'comfy-audio', true);
  }

  /**
   * Converts the voice in a video to match a target voice file.
   * @param videoPath The path to the source video with dialog.
   * @param targetVoicePath The path to the target voice audio file.
   * @returns A promise that resolves to the path of the converted audio file.
   */
  async convertVoice(videoPath: string, targetVoicePath: string): Promise<string> {
    await this.prepareVramForAudioWorkflow();
    // 1. Upload the video and target voice to ComfyUI
    const videoFilename = `ref_video_${Date.now()}${path.extname(videoPath)}`;
    const voiceFilename = `target_voice_${Date.now()}${path.extname(targetVoicePath)}`;

    console.log(`📤 Uploading source video: ${videoPath} -> ${videoFilename}`);
    const videoBuffer = await fs.readFile(videoPath);
    await this.client.uploadFile(videoBuffer, videoFilename);

    console.log(`📤 Uploading target voice: ${targetVoicePath} -> ${voiceFilename}`);
    const voiceBuffer = await fs.readFile(targetVoicePath);
    await this.client.uploadFile(voiceBuffer, voiceFilename);

    // 2. Load Workflow
    const workflowPath = path.resolve('comfy/video_to_audio_vc.json');
    const workflow = JSON.parse(await fs.readFile(workflowPath, 'utf-8'));

    // 3. Inject Parameters
    // Node 9: LoadVideo (source video)
    this.client.setNodeParameter(workflow, '9', 'file', videoFilename);

    // Node 1: LoadAudio (target voice)
    this.client.setNodeParameter(workflow, '1', 'audio', voiceFilename);

    // 4. Queue Prompt
    console.log(`🎙 Queueing voice conversion (Chatterbox)...`);
    const promptId = await this.client.queuePrompt(workflow);

    // 5. Wait for Completion
    await this.client.waitForCompletion(promptId);

    // 6. Get Filename from History
    const history = await this.client.getHistory(promptId);
    const outputs = history.outputs;

    let audioFilename: string | undefined;
    for (const id of Object.keys(outputs).reverse()) {
      if (outputs[id].audio && outputs[id].audio.length > 0) {
        audioFilename = outputs[id].audio[0].filename;
        break;
      }
    }

    if (!audioFilename) {
      console.error('❌ ComfyUI History Outputs:', JSON.stringify(outputs, null, 2));
      throw new Error('No audio output found in ComfyUI history');
    }

    // 7. Download the audio from ComfyUI
    console.log(`📥 Downloading converted audio: ${audioFilename}`);
    const audioBuffer = await this.client.getFile(audioFilename);

    // 8. Save to local output directory
    const localAudioPath = path.join(this.outputPath, audioFilename);
    await fs.mkdir(this.outputPath, { recursive: true });
    await fs.writeFile(localAudioPath, audioBuffer);

    return localAudioPath;
  }

  /**
   * Converts the voice in an audio file (e.g. TTS output) to match a target voice file
   * using Chatterbox VC (bypassing video loading).
   * @param sourceAudioPath The path to the source speech audio file.
   * @param targetVoicePath The path to the target voice reference audio file.
   * @returns A promise that resolves to the path of the converted audio file.
   */
  async convertAudioVoice(sourceAudioPath: string, targetVoicePath: string): Promise<string> {
    await this.prepareVramForAudioWorkflow();
    const sourceAudioFilename = `ref_audio_${Date.now()}${path.extname(sourceAudioPath) || '.wav'}`;
    const voiceFilename = `target_voice_${Date.now()}${path.extname(targetVoicePath) || '.wav'}`;

    console.log(`📤 Uploading source speech audio: ${sourceAudioPath} -> ${sourceAudioFilename}`);
    const sourceAudioBuffer = await fs.readFile(sourceAudioPath);
    await this.client.uploadFile(sourceAudioBuffer, sourceAudioFilename);

    console.log(`📤 Uploading target voice: ${targetVoicePath} -> ${voiceFilename}`);
    const voiceBuffer = await fs.readFile(targetVoicePath);
    await this.client.uploadFile(voiceBuffer, voiceFilename);

    const workflowPath = path.resolve('comfy/video_to_audio_vc.json');
    const workflow = JSON.parse(await fs.readFile(workflowPath, 'utf-8'));

    // Node 2: LoadAudio (reference speech audio)
    this.client.setNodeParameter(workflow, '2', 'audio', sourceAudioFilename);
    // Node 1: LoadAudio (target voice identity)
    this.client.setNodeParameter(workflow, '1', 'audio', voiceFilename);

    // Wire Node 3 (Chatterbox_VC) directly to Node 2 (LoadAudio) instead of Node 8 (GetVideoComponents)
    if (workflow['3']?.inputs) {
      workflow['3'].inputs.reference_voice = ['2', 0];
      workflow['3'].inputs.target_voice = ['1', 0];
    }
    delete workflow['8'];
    delete workflow['9'];

    console.log(`🎙 Queueing audio-to-audio voice conversion (Chatterbox)...`);
    const promptId = await this.client.queuePrompt(workflow);
    await this.client.waitForCompletion(promptId);

    const history = await this.client.getHistory(promptId);
    const outputs = history.outputs;

    let audioFilename: string | undefined;
    for (const id of Object.keys(outputs).reverse()) {
      if (outputs[id].audio && outputs[id].audio.length > 0) {
        audioFilename = outputs[id].audio[0].filename;
        break;
      }
    }

    if (!audioFilename) {
      console.error('❌ ComfyUI History Outputs:', JSON.stringify(outputs, null, 2));
      throw new Error('No audio output found in ComfyUI history');
    }

    console.log(`📥 Downloading converted audio: ${audioFilename}`);
    const audioBuffer = await this.client.getFile(audioFilename);

    const localAudioPath = path.join(this.outputPath, audioFilename);
    await fs.mkdir(this.outputPath, { recursive: true });
    await fs.writeFile(localAudioPath, audioBuffer);

    return localAudioPath;
  }

  /**
   * Generates audio from text using the Kokoro TTS workflow and returns a Buffer.
   */
  async generateTTS(text: string, voiceRefWav: string): Promise<Buffer> {
    const audioPath = await this.generateSpeech(text, voiceRefWav);
    return await fs.readFile(audioPath);
  }

  /**
   * Generates audio from text using the Kokoro TTS workflow.
   * If the full text fails (e.g., too long), splits into sentences
   * and concatenates the individual audio files.
   */
  async generateSpeech(text: string, voiceRefWav: string): Promise<string> {
    try {
      return await this.generateSpeechSingle(text, voiceRefWav);
    } catch (error) {
      const sentences = this.splitIntoSentences(text);
      if (sentences.length <= 1) {
        // Can't split further — re-throw the original error
        throw error;
      }

      console.warn(`    ⚠️ TTS failed for full text (${text.length} chars). Splitting into ${sentences.length} sentences...`);

      const sentencePaths: string[] = [];
      for (let i = 0; i < sentences.length; i++) {
        const sentence = sentences[i];
        console.log(`    🎙 TTS sentence ${i + 1}/${sentences.length}: "${sentence}..."`);
        const sentencePath = await this.generateSpeechSingle(sentence, voiceRefWav);
        sentencePaths.push(sentencePath);
      }

      return await this.concatenateAudioFiles(sentencePaths);
    }
  }

  /**
   * Generates audio for a single text string via the Kokoro TTS ComfyUI workflow.
   */
  private async generateSpeechSingle(text: string, voiceRefWav: string): Promise<string> {
    await this.prepareVramForAudioWorkflow();
    // 1. Load Workflow
    const workflowPath = path.resolve('comfy/text_to_speech.json');
    const workflow = JSON.parse(await fs.readFile(workflowPath, 'utf-8'));

    // 2. Inject Parameters
    // Node 4: KokoroGenerator
    this.client.setNodeParameter(workflow, '4', 'text', text);
    //this.client.setNodeParameter(workflow, '4', 'speed', 0.85);

    // Determine the Kokoro speaker name based on the voiceRefWav metadata
    let speakerName = 'am_puck'; // Default to male

    if (!voiceRefWav || typeof voiceRefWav !== 'string') {
      speakerName = 'am_puck';
    } else if (!voiceRefWav.includes('/') && !voiceRefWav.includes('\\')) {
      // Legacy simple name
      speakerName = voiceRefWav.replace('.wav', '');
    } else {
      // Look up the gender in voices.json
      try {
        const voicesData = await fs.readFile(path.resolve('voices/voices.json'), 'utf-8');
        const voices = JSON.parse(voicesData);
        // voiceRefWav looks like "voices/common_voice_en_X.mp3"
        const filename = path.basename(voiceRefWav);
        const voiceEntry = voices.find((v: any) => v.path === filename);

        if (voiceEntry && voiceEntry.gender === 'female_feminine') {
          // You could randomize between available female Kokoro voices like af_bella, af_sky, af_sarah
          speakerName = 'af_sky';
        } else {
          speakerName = 'am_puck';
        }
      } catch (e) {
        console.warn(`    ⚠️ Failed to read voice metadata for ${voiceRefWav}, defaulting to am_puck`);
      }
    }

    this.client.setNodeParameter(workflow, '1', 'speaker_name', speakerName);

    // 3. Queue Prompt
    console.log(`🎙 Queueing TTS generation: "${text}..."`);
    const promptId = await this.client.queuePrompt(workflow);

    // 4. Wait for Completion
    await this.client.waitForCompletion(promptId);

    // 5. Get Filename from History
    const history = await this.client.getHistory(promptId);
    const outputs = history.outputs;

    let audioFilename: string | undefined;
    for (const id of Object.keys(outputs).reverse()) {
      if (outputs[id].audio && outputs[id].audio.length > 0) {
        audioFilename = outputs[id].audio[0].filename;
        break;
      }
    }

    if (!audioFilename) {
      throw new Error('No audio output found in ComfyUI history for TTS');
    }

    // 6. Download and Save
    const audioBuffer = await this.client.getFile(audioFilename);
    const localAudioPath = path.join(this.outputPath, audioFilename);
    await fs.mkdir(this.outputPath, { recursive: true });
    await fs.writeFile(localAudioPath, audioBuffer);

    return localAudioPath;
  }

  /**
   * Splits text into sentences using common sentence-ending punctuation.
   * Preserves the punctuation at the end of each sentence.
   */
  private splitIntoSentences(text: string): string[] {
    // Split on sentence-ending punctuation followed by whitespace or end-of-string
    const raw = text.match(/[^.!?]+[.!?]+[\s]*/g);
    if (!raw) return [text];

    const sentences = raw.map(s => s.trim()).filter(s => s.length > 0);
    return sentences.length > 0 ? sentences : [text];
  }

  /**
   * Concatenates multiple audio files into a single file using ffmpeg.
   * Adds a tiny silence gap (100ms) between sentences for natural pacing.
   */
  private async concatenateAudioFiles(audioPaths: string[]): Promise<string> {
    if (audioPaths.length === 1) return audioPaths[0];

    const { exec } = await import('node:child_process');
    const { promisify } = await import('node:util');
    const execAsync = promisify(exec);

    const outputPath = audioPaths[0].replace(/(\.\w+)$/, `_combined$1`);
    const silencePath = path.join(path.dirname(outputPath), `silence_${Date.now()}.mp3`);

    // Create a 150ms silence MP3 file matching the generated Kokoro TTS format (24000Hz mono)
    await execAsync(`ffmpeg -f lavfi -i anullsrc=r=24000:cl=mono -t 0.15 -c:a libmp3lame -q:a 2 -y "${silencePath}"`);

    // Build ffmpeg concat demuxer file
    const concatListPath = outputPath + '.concat.txt';
    const listLines: string[] = [];
    for (let i = 0; i < audioPaths.length; i++) {
      listLines.push(`file '${audioPaths[i]}'`);
      if (i < audioPaths.length - 1) {
        listLines.push(`file '${silencePath}'`);
      }
    }
    await fs.writeFile(concatListPath, listLines.join('\n'));

    try {
      await execAsync(`ffmpeg -f concat -safe 0 -i "${concatListPath}" -c:a libmp3lame -q:a 2 -y "${outputPath}"`);
    } finally {
      // Clean up concat list, silence file, and individual sentence files
      await fs.unlink(concatListPath).catch(() => { });
      await fs.unlink(silencePath).catch(() => { });
      for (const p of audioPaths) {
        await fs.unlink(p).catch(() => { });
      }
    }

    return outputPath;
  }

  /**
   * Generates synchronized ambient/background/foley sounds for a video.
   */
  async generateAmbientAudio(videoPath: string, prompt: string, negativePrompt?: string): Promise<string> {
    if (!this.mmaudioProvider) {
      throw new Error('MMAudio is not configured in ComfyAudioProvider.');
    }

    // Default duration to 5s if not specified elsewhere
    return await this.mmaudioProvider.generateAmbientAudio(videoPath, prompt, 5, negativePrompt);
  }

  /**
   * Generates music from a score_cue prompt using the AceStep 1.5 workflow.
   *
   * @param options Music generation options including tags (the score_cue text),
   *   duration, BPM, key/scale, and output directory.
   * @returns Path to the generated music MP3 file.
   */
  async generateMusic(options: MusicGenerationOptions): Promise<string> {
    const { tags, duration_seconds, seed, bpm, key_scale, output_dir } = options;

    // 1. Load Workflow
    const workflowPath = path.resolve('comfy/text_to_music.json');
    const workflow = JSON.parse(await fs.readFile(workflowPath, 'utf-8'));

    // 2. Inject Parameters
    // Node 94: TextEncodeAceStepAudio1.5 — tags, seed, bpm, keyscale, duration
    this.client.setNodeParameter(workflow, '94', 'tags', tags);
    if (seed !== undefined) {
      this.client.setNodeParameter(workflow, '94', 'seed', seed);
      // KSampler also uses a seed
      this.client.setNodeParameter(workflow, '3', 'seed', seed);
    }
    if (bpm !== undefined) {
      this.client.setNodeParameter(workflow, '94', 'bpm', bpm);
    }
    if (key_scale) {
      this.client.setNodeParameter(workflow, '94', 'keyscale', key_scale);
    }
    this.client.setNodeParameter(workflow, '94', 'duration', duration_seconds);

    // Node 98: EmptyAceStep1.5LatentAudio — seconds
    this.client.setNodeParameter(workflow, '98', 'seconds', duration_seconds);

    // 3. Queue Prompt
    console.log(`🎵 Queueing music generation (AceStep 1.5): "${tags.slice(0, 80)}..."`);
    const promptId = await this.client.queuePrompt(workflow);

    // 4. Wait for Completion
    await this.client.waitForCompletion(promptId);

    // 5. Get Filename from History
    const history = await this.client.getHistory(promptId);
    const outputs = history.outputs;

    let audioFilename: string | undefined;
    for (const id of Object.keys(outputs).reverse()) {
      if (outputs[id].audio && outputs[id].audio.length > 0) {
        audioFilename = outputs[id].audio[0].filename;
        break;
      }
    }

    if (!audioFilename) {
      console.error('❌ ComfyUI History Outputs:', JSON.stringify(outputs, null, 2));
      throw new Error('No audio output found in ComfyUI history for music generation');
    }

    // 6. Download the audio from ComfyUI
    console.log(`📥 Downloading generated music: ${audioFilename}`);
    const audioBuffer = await this.client.getFile(audioFilename);

    // 7. Save to output directory
    const outputPath = output_dir || this.outputPath;
    const localAudioPath = path.join(outputPath, audioFilename);
    await fs.mkdir(outputPath, { recursive: true });
    await fs.writeFile(localAudioPath, audioBuffer);

    return localAudioPath;
  }

  async close(): Promise<void> {
    await this.client.close();
  }
}

export interface MusicGenerationOptions {
  /** Score cue text — the prompt describing the desired music. */
  tags: string;
  /** Duration in seconds. */
  duration_seconds: number;
  /** Random seed for reproducibility. */
  seed?: number;
  /** Beats per minute. */
  bpm?: number;
  /** Musical key and scale (e.g. "E minor"). */
  key_scale?: string;
  /** Output directory for the generated file. */
  output_dir?: string;
}

