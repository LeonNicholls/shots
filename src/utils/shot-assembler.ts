import { execa } from 'execa';
import path from 'node:path';
import fs from 'node:fs/promises';
import {
  BT709_SETPARAMS_FILTER,
  buildH264DeliveryArgs,
  withAtomicMediaOutput,
  type H264EncodingProfile,
} from './media-io';

export type LensPassPreset = 'none' | '35mm_subtle' | '35mm_gritty' | 'anamorphic_warm';

export const VALID_LENS_PASS_PRESETS: readonly LensPassPreset[] = [
  'none',
  '35mm_subtle',
  '35mm_gritty',
  'anamorphic_warm',
];

export function isValidLensPassPreset(value: string): value is LensPassPreset {
  return (VALID_LENS_PASS_PRESETS as readonly string[]).includes(value);
}

/**
 * Builds a deterministic, self-contained FFmpeg `-filter_complex` video filtergraph
 * taking `[0:v]` and producing `[vout]` to unify heterogeneous AI video cuts
 * (e.g., Gemini Omni + LTX 2.5) under one shared optical grain, highlight halation,
 * vignette, and scale treatment. Returns `null` when `preset === 'none'`.
 */
export function buildLensPassFilterChain(
  preset: LensPassPreset,
  targetSize: { width: number; height: number } = { width: 1920, height: 1080 },
): string | null {
  if (!preset || preset === 'none') {
    return null;
  }
  const { width, height } = targetSize;
  const presets: Record<
    Exclude<LensPassPreset, 'none'>,
    {
      sigma: number;
      halationOpacity: number;
      vignetteAngle: string;
      grainStrength: number;
      colorGrade: string;
    }
  > = {
    '35mm_subtle': {
      sigma: 10,
      halationOpacity: 0.12,
      vignetteAngle: 'PI/6',
      grainStrength: 4,
      colorGrade: '',
    },
    '35mm_gritty': {
      sigma: 14,
      halationOpacity: 0.16,
      vignetteAngle: 'PI/4.5',
      grainStrength: 9,
      colorGrade: ',eq=contrast=1.06:saturation=0.92',
    },
    anamorphic_warm: {
      sigma: 16,
      halationOpacity: 0.2,
      vignetteAngle: 'PI/5',
      grainStrength: 5,
      colorGrade: ',colorbalance=rs=0.04:gs=0.01:bs=-0.04',
    },
  };
  const cfg = presets[preset];
  return [
    `[0:v]scale=${width}:${height}:flags=lanczos,setsar=1,split[base][hi]`,
    `[hi]eq=brightness=-0.35:contrast=1.8,gblur=sigma=${cfg.sigma}[glow]`,
    `[base][glow]blend=all_mode=screen:all_opacity=${cfg.halationOpacity}${cfg.colorGrade},vignette=${cfg.vignetteAngle},noise=alls=${cfg.grainStrength}:allf=t+u,${BT709_SETPARAMS_FILTER},format=yuv420p[vout]`,
  ].join(';');
}

export interface FoleyCueOption {
  path: string;
  offsetSec?: number;
  volume?: number;
}

export type VoiceFilterMode = 'none' | 'speakerphone' | 'radio' | 'telephone' | 'off_room';

export interface ShotAssemblyOptions {
  outputPath: string;
  voiceAudioPath?: string;
  voiceFilter?: VoiceFilterMode;
  dialogueOffsetSec?: number;
  ambientAudioPath?: string;
  foleyAudioPaths?: FoleyCueOption[];
  scoreAudioPath?: string;
  durationSeconds?: number;
  trimStartSec?: number;
  trimEndSec?: number;
  skipAmbient?: boolean;
  midFramePath?: string;
  endFramePath?: string;
  keepVideoAudio?: boolean;
  /** Optional static gain (dB) applied to voice track before diegetic filters for active-RMS leveling. */
  voiceGainDb?: number;
  /** When true (and no diegetic voiceFilter is active), use unity 1.0 multiplier instead of legacy 1.5 boost. */
  normalizeVoiceUnity?: boolean;
  /** Apply cut-aware FFmpeg temporal deflicker (`deflicker=mode=pm:size=5`) to this shot. */
  videoDeflicker?: boolean;
  /** Optional FFmpeg exposure/WB color-match filter string chained onto this shot's video stream. */
  videoColorFilter?: string;
  /** Optional explicit BT.709 H.264 encoding profile (`intermediate` or `print`). */
  encodingProfile?: H264EncodingProfile;
  /** When true, stages FFmpeg output to a sibling temp file, probes it, and renames atomically. */
  atomicOutput?: boolean;
}

export interface SpeechPause {
  start: number;
  end: number;
}

export interface WhisperWordTimestamp {
  word: string;
  start: number;
  end: number;
}

export interface SpeechBounds {
  speechStartSec: number;
  speechEndSec: number;
  totalDurationSec: number;
  pauses?: SpeechPause[];
  whisperWords?: WhisperWordTimestamp[];
}

/**
 * Detects and truncates a repeated trailing utterance in a dialogue clip.
 * When Whisper word timestamps (`whisperWords`) are available, locates the exact completion
 * of the final scripted words and trims any repeated or hallucinated trailing clause.
 * Otherwise falls back to silence-pause / speaking-rate (words/sec) analysis.
 */
export function trimRepeatedSpeechTail(
  bounds: SpeechBounds,
  dialogueText?: string,
  whisperWords?: WhisperWordTimestamp[] | null,
): SpeechBounds {
  const activeWhisper = whisperWords || bounds.whisperWords;
  if (dialogueText && activeWhisper && activeWhisper.length >= 3) {
    const cleanToken = (w: string) => w.toLowerCase().replace(/[^a-z0-9']+/g, '');
    const scriptTokens = dialogueText
      .replace(/\(.*?\)/g, '')
      .split(/\s+/)
      .map(cleanToken)
      .filter(Boolean);
    const spoken = activeWhisper
      .map((w) => ({ ...w, norm: cleanToken(w.word) }))
      .filter((w) => w.norm.length > 0);

    if (scriptTokens.length >= 4 && spoken.length > scriptTokens.length) {
      const tailLen = Math.min(3, scriptTokens.length);
      const tailTarget = scriptTokens.slice(-tailLen);
      let cutWordEndSec: number | null = null;

      // Find the first occurrence of the final scripted words near the expected script length
      const minEndIdx = Math.max(tailLen - 1, Math.floor(scriptTokens.length * 0.65) - 1);
      for (let i = minEndIdx; i < spoken.length - 1; i++) {
        let matchesTail = true;
        for (let k = 0; k < tailLen; k++) {
          const spkWord = spoken[i - (tailLen - 1 - k)]?.norm || '';
          const tgtWord = tailTarget[k];
          if (spkWord !== tgtWord && !spkWord.startsWith(tgtWord) && !tgtWord.startsWith(spkWord)) {
            matchesTail = false;
            break;
          }
        }
        if (matchesTail) {
          const remainingWords = spoken.slice(i + 1);
          // Confirm trailing words are a repeated clause or hallucinated tail (>= 1 word after final scripted word)
          if (remainingWords.length >= 1) {
            cutWordEndSec = spoken[i].end;
            break;
          }
        }
      }

      if (cutWordEndSec !== null && cutWordEndSec > bounds.speechStartSec + 0.5 && cutWordEndSec < bounds.speechEndSec) {
        const paddedCut = Math.min(bounds.speechEndSec, Number((cutWordEndSec + 0.08).toFixed(3)));
        return {
          speechStartSec: bounds.speechStartSec,
          speechEndSec: paddedCut,
          totalDurationSec: bounds.totalDurationSec,
          pauses: (bounds.pauses || []).filter((p) => p.end <= paddedCut),
          whisperWords: activeWhisper.filter((w) => w.end <= paddedCut + 0.05),
        };
      }
    }
  }

  if (!dialogueText || !bounds.pauses || bounds.pauses.length < 3) {
    return bounds;
  }

  const words = dialogueText
    .replace(/\(.*?\)/g, '')
    .trim()
    .split(/\s+/)
    .filter(Boolean).length;

  // Require at least 18 words and 3+ pauses before using the pause-based speaking-rate heuristic
  // so 2-pause or medium-length dramatic lines (e.g. shot_004's 15-word 3-clause sentence)
  // are never chopped before their final clause when Whisper word timestamps are unavailable.
  if (words < 18) {
    return bounds;
  }

  const totalPauseSec = bounds.pauses.reduce((acc, p) => acc + Math.max(0, p.end - p.start), 0);
  const activeFullSec = (bounds.speechEndSec - bounds.speechStartSec) - totalPauseSec;
  if (activeFullSec <= 0) {
    return bounds;
  }

  const wpsFull = words / activeFullSec;
  if (wpsFull >= 2.35) {
    return bounds;
  }

  let bestPause: SpeechPause | null = null;
  let bestDist = Infinity;

  for (const pause of bounds.pauses) {
    // A pause can only mark the boundary before a repeated trailing sentence if there is at least
    // one subsequent pause after it; never cut at the final pause of a normal multi-clause delivery.
    const pausesAfter = bounds.pauses.filter((p) => p.start >= pause.end);
    if (pausesAfter.length < 1) {
      continue;
    }

    const priorPauseSec = bounds.pauses
      .filter((p) => p.end <= pause.start)
      .reduce((acc, p) => acc + Math.max(0, p.end - p.start), 0);
    const activeBeforeSec = (pause.start - bounds.speechStartSec) - priorPauseSec;
    const activeAfterSec = activeFullSec - activeBeforeSec;

    if (activeBeforeSec <= 1.0 || activeAfterSec < 2.0) {
      continue;
    }

    const wpsBefore = words / activeBeforeSec;
    if (wpsBefore >= 2.8 && wpsBefore <= 4.0) {
      const dist = Math.abs(wpsBefore - 3.35);
      if (dist < bestDist) {
        bestDist = dist;
        bestPause = pause;
      }
    }
  }

  if (!bestPause) {
    return bounds;
  }

  return {
    speechStartSec: bounds.speechStartSec,
    speechEndSec: bestPause.start,
    totalDurationSec: bounds.totalDurationSec,
    pauses: bounds.pauses.filter((p) => p.end <= bestPause!.start - 0.05),
  };
}

/**
 * Utility for assembling the final shot by mixing video and audio layers.
 *
 * All FFmpeg invocations use execa with argument arrays instead of shell
 * string interpolation, eliminating path-injection and whitespace breakage.
 */
export class ShotAssembler {
  /**
   * Assembles a final video shot by combining visual and multiple audio layers.
   */
  async assembleShot(videoPath: string, options: ShotAssemblyOptions): Promise<string> {
    return this.runFfmpegAssembly(
      ['-i', path.resolve(videoPath)],
      options,
    );
  }

  /**
   * Probes the total duration of a media file in seconds using ffprobe.
   */
  async probeMediaDuration(filePath: string): Promise<number | null> {
    const absPath = path.resolve(filePath);
    try {
      const { stdout } = await execa('ffprobe', [
        '-v', 'error',
        '-show_entries', 'format=duration',
        '-of', 'default=noprint_wrappers=1:nokey=1',
        absPath,
      ]);
      const val = parseFloat(stdout.trim());
      if (Number.isFinite(val) && val > 0) {
        return val;
      }
      return null;
    } catch {
      return null;
    }
  }

  /**
   * Detects the first and last non-silent speech timestamps in an audio file
   * using FFmpeg's `silencedetect` filter. Returns null if the file cannot be
   * probed or contains no detectable speech.
   */
  async detectSpeechBounds(
    audioPath: string,
    options?: { noiseDb?: number; minSilenceSec?: number },
  ): Promise<SpeechBounds | null> {
    const absPath = path.resolve(audioPath);
    const noiseDb = options?.noiseDb ?? -38;
    const minSilenceSec = options?.minSilenceSec ?? 0.25;

    try {
      const { stderr } = await execa('ffmpeg', [
        '-hide_banner',
        '-i', absPath,
        '-af', `silencedetect=noise=${noiseDb}dB:d=${minSilenceSec}`,
        '-f', 'null',
        '-',
      ]);

      // Parse total duration from "Duration: HH:MM:SS.xx"
      const durMatch = stderr.match(/Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)/);
      if (!durMatch) return null;
      const totalDurationSec =
        parseInt(durMatch[1], 10) * 3600 +
        parseInt(durMatch[2], 10) * 60 +
        parseFloat(durMatch[3]);
      if (!Number.isFinite(totalDurationSec) || totalDurationSec <= 0) return null;

      const rawIntervals: Array<{ start: number; end: number }> = [];
      let pendingStart: number | null = null;
      for (const line of stderr.split('\n')) {
        const startMatch = line.match(/silence_start:\s*(-?\d+(?:\.\d+)?)/);
        if (startMatch) {
          pendingStart = Math.max(0, parseFloat(startMatch[1]));
          continue;
        }
        const endMatch = line.match(/silence_end:\s*(-?\d+(?:\.\d+)?)/);
        if (endMatch && pendingStart !== null) {
          const endVal = Math.min(totalDurationSec, Math.max(pendingStart, parseFloat(endMatch[1])));
          rawIntervals.push({ start: pendingStart, end: endVal });
          pendingStart = null;
        }
      }
      if (pendingStart !== null && pendingStart < totalDurationSec) {
        rawIntervals.push({ start: pendingStart, end: totalDurationSec });
      }

      // Coalesce adjacent silence intervals separated by < 0.08s micro-blips
      const intervals: Array<{ start: number; end: number }> = [];
      for (const iv of rawIntervals) {
        if (intervals.length > 0 && iv.start - intervals[intervals.length - 1].end < 0.08) {
          intervals[intervals.length - 1].end = Math.max(intervals[intervals.length - 1].end, iv.end);
        } else {
          intervals.push({ ...iv });
        }
      }

      let speechStartSec = 0;
      let speechEndSec = totalDurationSec;

      if (intervals.length > 0) {
        const first = intervals[0];
        if (first.start <= 0.05) {
          speechStartSec = first.end;
        }
        const last = intervals[intervals.length - 1];
        if (last.end >= totalDurationSec - 0.15) {
          speechEndSec = last.start;
        }
      }

      if (speechStartSec >= speechEndSec) {
        return null;
      }

      const pauses = intervals.filter(
        (iv) => iv.start > speechStartSec + 0.05 && iv.end < speechEndSec - 0.05,
      );

      // When using default noise threshold (-38dB), if voice conversion left a -33..-37dB room hum
      // that prevented detecting leading or trailing silence on a multi-second clip, probe at -32dB
      // and tighten trailing/leading bounds so trailing hum does not skew speech bounds.
      if (
        options?.noiseDb === undefined &&
        totalDurationSec > 2.5 &&
        (speechStartSec <= 0.05 || speechEndSec >= totalDurationSec - 0.15)
      ) {
        const tighter = await this.detectSpeechBounds(audioPath, {
          noiseDb: -32,
          minSilenceSec,
        });
        if (tighter && tighter.speechEndSec - tighter.speechStartSec >= 0.8) {
          const mergedStart =
            speechStartSec <= 0.05 && tighter.speechStartSec - speechStartSec >= 1.5
              ? tighter.speechStartSec
              : speechStartSec;
          const mergedEnd =
            speechEndSec >= totalDurationSec - 0.15 && speechEndSec - tighter.speechEndSec >= 1.5
              ? tighter.speechEndSec
              : speechEndSec;
          if (mergedEnd - mergedStart >= 0.8 && (mergedStart !== speechStartSec || mergedEnd !== speechEndSec)) {
            speechStartSec = mergedStart;
            speechEndSec = mergedEnd;
            const mergedPauses = (tighter.pauses && tighter.pauses.length > 0 ? tighter.pauses : pauses).filter(
              (iv) => iv.start > speechStartSec + 0.05 && iv.end < speechEndSec - 0.05,
            );
            return { speechStartSec, speechEndSec, totalDurationSec, pauses: mergedPauses };
          }
        }
      }

      return { speechStartSec, speechEndSec, totalDurationSec, pauses };
    } catch {
      return null;
    }
  }

  /**
   * Runs local Whisper word-timestamp extraction on a media file (or loads cached whisper_words.json
   * from saveDir/mediaPath directory). Returns word-level timestamps or null if unavailable.
   */
  async detectWhisperWordTimestamps(
    mediaPath: string,
    saveDir?: string,
  ): Promise<WhisperWordTimestamp[] | null> {
    const absPath = path.resolve(mediaPath);
    const cacheDir = saveDir ? path.resolve(saveDir) : path.dirname(absPath);
    const cacheFile = path.join(cacheDir, 'whisper_words.json');

    try {
      const existing = await fs.readFile(cacheFile, 'utf-8');
      const parsed = JSON.parse(existing);
      if (Array.isArray(parsed) && parsed.length > 0) {
        return parsed;
      }
    } catch {
      // Proceed to run local whisper extraction
    }

    const pyScript = [
      'import sys, json',
      'audio_path = sys.argv[1]',
      'words = []',
      'try:',
      '    from faster_whisper import WhisperModel',
      '    model = WhisperModel("base.en", device="auto", compute_type="int8")',
      '    segments, _ = model.transcribe(audio_path, word_timestamps=True)',
      '    for seg in segments:',
      '        for w in (seg.words or []):',
      '            words.append({"word": w.word.strip(), "start": round(float(w.start), 3), "end": round(float(w.end), 3)})',
      'except Exception:',
      '    try:',
      '        import whisper',
      '        model = whisper.load_model("base.en")',
      '        res = model.transcribe(audio_path, word_timestamps=True)',
      '        for seg in res.get("segments", []):',
      '            for w in seg.get("words", []):',
      '                words.append({"word": str(w.get("word", "")).strip(), "start": round(float(w.get("start", 0.0)), 3), "end": round(float(w.get("end", 0.0)), 3)})',
      '    except Exception:',
      '        sys.exit(1)',
      'print(json.dumps(words))',
    ].join('\n');

    try {
      const { stdout } = await execa('python3', ['-c', pyScript, absPath], { timeout: 25000 });
      const parsed = JSON.parse(stdout.trim());
      if (Array.isArray(parsed) && parsed.length > 0) {
        await fs.mkdir(cacheDir, { recursive: true }).catch(() => {});
        await fs.writeFile(cacheFile, JSON.stringify(parsed, null, 2)).catch(() => {});
        return parsed;
      }
      return null;
    } catch {
      return null;
    }
  }

  /**
   * Probes an audio or media file and returns its duration in seconds, or null if probing fails.
   */
  async getAudioDurationSeconds(audioPath: string): Promise<number | null> {
    try {
      const { stdout } = await execa('ffprobe', [
        '-v', 'error',
        '-show_entries', 'format=duration',
        '-of', 'default=noprint_wrappers=1:nokey=1',
        path.resolve(audioPath),
      ]);
      const parsed = parseFloat(stdout.trim());
      return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
    } catch {
      return null;
    }
  }

  /**
   * Assembles a storyboard shot from a static image and audio layers.
   */
  async assembleStoryboardShot(imagePath: string, options: ShotAssemblyOptions): Promise<string> {
    let effectiveDuration = options.durationSeconds || 5;
    if (options.voiceAudioPath) {
      const voiceDur = await this.getAudioDurationSeconds(options.voiceAudioPath);
      if (voiceDur !== null) {
        const minVoiceSpan = Number(((options.dialogueOffsetSec || 0) + voiceDur + 0.35).toFixed(2));
        if (minVoiceSpan > effectiveDuration) {
          effectiveDuration = minVoiceSpan;
        }
      }
    }
    const resolvedOptions: ShotAssemblyOptions = {
      ...options,
      durationSeconds: effectiveDuration,
    };

    if (resolvedOptions.midFramePath && resolvedOptions.endFramePath) {
      const startPath = path.resolve(imagePath);
      const midPath = path.resolve(resolvedOptions.midFramePath);
      const endPath = path.resolve(resolvedOptions.endFramePath);
      const dur = effectiveDuration;
      const fadeDuration = Number(Math.min(Math.max(0.3, dur * 0.18), 0.8).toFixed(2));
      const fadeOffset1 = Number((dur * 0.3).toFixed(2));
      const fadeOffset2 = Number((dur * 0.65).toFixed(2));

      const videoInputArgs = [
        '-loop', '1', '-t', String(dur), '-i', startPath,
        '-loop', '1', '-t', String(dur), '-i', midPath,
        '-loop', '1', '-t', String(dur), '-i', endPath,
      ];

      return this.runFfmpegAssembly(videoInputArgs, {
        ...resolvedOptions,
        _isStillImage: true,
        _xfadeFilter: `[0:v][1:v]xfade=transition=fade:duration=${fadeDuration}:offset=${fadeOffset1}[v01];[v01][2:v]xfade=transition=fade:duration=${fadeDuration}:offset=${fadeOffset2}[vout]`,
        _videoMapOverride: ['[vout]'],
      } as ShotAssemblyOptions & InternalOptions);
    }
    if (resolvedOptions.endFramePath) {
      // When we have both start and end frames, cross-fade between them.
      const startPath = path.resolve(imagePath);
      const endPath = path.resolve(resolvedOptions.endFramePath);
      const dur = effectiveDuration;
      const fadeOffset = dur * 0.5;
      const fadeDuration = Math.min(Math.max(0.5, dur * 0.4), 1.5);

      const videoInputArgs = ['-loop', '1', '-t', String(dur), '-i', startPath,
                              '-loop', '1', '-t', String(dur), '-i', endPath];

      return this.runFfmpegAssembly(videoInputArgs, {
        ...resolvedOptions,
        _isStillImage: true,
        _xfadeFilter: `[0:v][1:v]xfade=transition=fade:duration=${fadeDuration}:offset=${fadeOffset}[vout]`,
        _videoMapOverride: ['[vout]'],
      } as ShotAssemblyOptions & InternalOptions);
    }
    // Single frame: hold static for the duration
    return this.runFfmpegAssembly(
      ['-loop', '1', '-i', path.resolve(imagePath)],
      { ...resolvedOptions, _isStillImage: true } as ShotAssemblyOptions & InternalOptions,
    );
  }

  /**
   * Internal helper to run FFmpeg with mixed audio layers.
   * All arguments are built as arrays — no shell string interpolation.
   */
  private async runFfmpegAssembly(
    videoInputArgs: string[],
    options: ShotAssemblyOptions & Partial<InternalOptions>,
  ): Promise<string> {
    const absoluteOutputPath = path.resolve(options.outputPath);
    await fs.mkdir(path.dirname(absoluteOutputPath), { recursive: true });

    const inputArgs = [...videoInputArgs];
    // Count how many -i inputs are in the video input args
    let currentInputIdx = inputArgs.filter(a => a === '-i').length;

    const hasFoley = Boolean(options.foleyAudioPaths && options.foleyAudioPaths.length > 0);
    const filters: string[] = [];
    const amixInputs: string[] = [];

    // 1. Add Voice Input (with optional start offset delay and diegetic acoustic filter)
    if (options.voiceAudioPath) {
      const voiceIdx = currentInputIdx;
      inputArgs.push('-i', path.resolve(options.voiceAudioPath));
      currentInputIdx++;
      const delayMs = options.dialogueOffsetSec && options.dialogueOffsetSec > 0
        ? Math.round(options.dialogueOffsetSec * 1000)
        : 0;
      const delayFilter = delayMs > 0 ? `,adelay=${delayMs}|${delayMs}` : '';
      const voiceGainFilter =
        options.voiceGainDb !== undefined &&
        Number.isFinite(options.voiceGainDb) &&
        Math.abs(options.voiceGainDb) >= 0.1
          ? `,volume=${options.voiceGainDb.toFixed(2)}dB`
          : '';

      if (options.voiceFilter === 'radio') {
        const hissIdx = currentInputIdx;
        inputArgs.push('-f', 'lavfi', '-i', 'anoisesrc=color=pink:sample_rate=48000:amplitude=0.012');
        currentInputIdx++;
        const pttIdx = currentInputIdx;
        inputArgs.push('-f', 'lavfi', '-i', 'anoisesrc=color=white:d=0.07:sample_rate=48000:amplitude=0.18');
        currentInputIdx++;

        filters.push(
          `[${voiceIdx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo${voiceGainFilter},highpass=f=480:poles=2,lowpass=f=2500:poles=2,equalizer=f=1600:width_type=o:width=1.1:g=5,acompressor=threshold=-20dB:ratio=4:attack=3:release=40:makeup=3,asoftclip=type=tanh:threshold=0.75${delayFilter},volume=0.95[voice_core]`
        );
        filters.push(
          `[${hissIdx}:a]aformat=sample_fmts=fltp:channel_layouts=stereo,highpass=f=600:poles=2,lowpass=f=2400:poles=2,volume=0.35[radio_hiss]`
        );
        filters.push(
          `[${pttIdx}:a]aformat=sample_fmts=fltp:channel_layouts=stereo,highpass=f=900:poles=2,lowpass=f=2800:poles=2,afade=t=out:st=0.02:d=0.05${delayFilter},volume=0.35[radio_ptt]`
        );
        filters.push('[voice_core][radio_hiss][radio_ptt]amix=inputs=3:duration=first:normalize=0[voice]');
      } else {
        let acousticFilter = '';
        let voiceVol = options.normalizeVoiceUnity ? 1.0 : 1.5;
        if (options.voiceFilter === 'speakerphone') {
          acousticFilter = ',highpass=f=300:poles=2,lowpass=f=3400:poles=2,acompressor=threshold=-18dB:ratio=3:attack=5:release=50:makeup=2';
          voiceVol = 1.1;
        } else if (options.voiceFilter === 'telephone') {
          acousticFilter = ',highpass=f=420:poles=2,lowpass=f=2900:poles=2,equalizer=f=1450:width_type=o:width=1.2:g=4,acompressor=threshold=-18dB:ratio=3.5:attack=4:release=45:makeup=2';
          voiceVol = 0.95;
        } else if (options.voiceFilter === 'off_room') {
          acousticFilter = ',highpass=f=120:poles=1,lowpass=f=1350:poles=2,aecho=0.8:0.7:28|52:0.28|0.16';
          voiceVol = 0.85;
        }
        filters.push(`[${voiceIdx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo${voiceGainFilter}${acousticFilter}${delayFilter},volume=${voiceVol}[voice]`);
      }
      amixInputs.push('[voice]');
    }

    // 2. Add Ambient / Room Tone Input
    if (options.ambientAudioPath) {
      inputArgs.push('-i', path.resolve(options.ambientAudioPath));
      filters.push(`[${currentInputIdx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume=0.20[ambient]`);
      amixInputs.push('[ambient]');
      currentInputIdx++;
    }

    // 3. Add Foley / SFX Inputs
    if (options.foleyAudioPaths && options.foleyAudioPaths.length > 0) {
      for (let i = 0; i < options.foleyAudioPaths.length; i++) {
        const cue = options.foleyAudioPaths[i];
        inputArgs.push('-i', path.resolve(cue.path));
        const cueDelayMs = cue.offsetSec && cue.offsetSec > 0 ? Math.round(cue.offsetSec * 1000) : 0;
        const cueDelayFilter = cueDelayMs > 0 ? `,adelay=${cueDelayMs}|${cueDelayMs}` : '';
        const cueVol = cue.volume !== undefined ? cue.volume : 1.0;
        filters.push(`[${currentInputIdx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo${cueDelayFilter},volume=${cueVol}[foley_${i}]`);
        amixInputs.push(`[foley_${i}]`);
        currentInputIdx++;
      }
    }

    // 4. Add Score / Music Input
    if (options.scoreAudioPath) {
      inputArgs.push('-i', path.resolve(options.scoreAudioPath));
      filters.push(`[${currentInputIdx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume=0.40[score]`);
      amixInputs.push('[score]');
      currentInputIdx++;
    }

    let audioMapArgs: string[] = [];
    let filterComplex = '';

    if (amixInputs.length > 1) {
      filterComplex = hasFoley
        ? `${filters.join(';')};${amixInputs.join('')}amix=inputs=${amixInputs.length}:duration=longest:dropout_transition=0:normalize=0,alimiter=limit=0.95,apad[a]`
        : `${filters.join(';')};${amixInputs.join('')}amix=inputs=${amixInputs.length}:duration=longest:dropout_transition=2,volume=1.8,apad[a]`;
      audioMapArgs = ['-map', '[a]', '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-b:a', '192k'];
    } else if (amixInputs.length === 1) {
      filterComplex = `${filters.join(';')};${amixInputs[0]}aresample=async=1,apad[a]`;
      audioMapArgs = ['-map', '[a]', '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-b:a', '192k'];
    } else {
      // No external audio tracks
      if (options.keepVideoAudio && !options._isStillImage) {
        const hasAudio = await this.hasAudioStream(videoInputArgs);
        if (hasAudio) {
          filterComplex = `[0:a]aresample=48000,aresample=async=1[a]`;
          audioMapArgs = ['-map', '[a]', '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-b:a', '192k'];
        } else {
          inputArgs.push('-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=48000');
          filterComplex = `[${currentInputIdx}:a]aresample=48000,apad[a]`;
          audioMapArgs = ['-map', '[a]', '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-b:a', '192k'];
        }
      } else {
        inputArgs.push('-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=48000');
        filterComplex = `[${currentInputIdx}:a]aresample=48000,apad[a]`;
        audioMapArgs = ['-map', '[a]', '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-b:a', '192k'];
      }
    }

    // Handle xfade filter for start→end frame storyboards or per-shot finishing filters
    const xfadeFilter = (options as any)?._xfadeFilter as string | undefined;
    const videoMapOverride = (options as any)?._videoMapOverride as string[] | undefined;
    let videoMapArgs = videoMapOverride
      ? ['-map', ...videoMapOverride]
      : ['-map', '0:v'];

    if (xfadeFilter) {
      filterComplex = filterComplex
        ? `${xfadeFilter};${filterComplex}`
        : xfadeFilter;
    } else if (
      !options._isStillImage &&
      (options.videoDeflicker || options.videoColorFilter)
    ) {
      const vChainParts: string[] = [];
      if (options.videoDeflicker) {
        vChainParts.push('deflicker=mode=pm:size=5');
      }
      if (options.videoColorFilter && options.videoColorFilter.trim()) {
        vChainParts.push(options.videoColorFilter.trim());
      }
      vChainParts.push(BT709_SETPARAMS_FILTER, 'format=yuv420p');
      const vGraph = `[0:v]${vChainParts.join(',')}[vout]`;
      filterComplex = filterComplex ? `${vGraph};${filterComplex}` : vGraph;
      videoMapArgs = ['-map', '[vout]'];
    }

    // Determine duration / trim flags
    let durationArgs: string[];
    const trimStart = !options._isStillImage && options.trimStartSec && options.trimStartSec > 0
      ? options.trimStartSec
      : 0;
    const hasTrimEnd = !options._isStillImage && options.trimEndSec !== undefined && options.trimEndSec > trimStart;

    if (trimStart > 0 || hasTrimEnd) {
      durationArgs = [];
      if (trimStart > 0) {
        durationArgs.push('-ss', trimStart.toFixed(3));
      }
      if (hasTrimEnd && options.trimEndSec !== undefined) {
        const trimmedSpan = options.trimEndSec - trimStart;
        durationArgs.push('-t', trimmedSpan.toFixed(3));
      } else {
        durationArgs.push('-shortest');
      }
    } else if (options._isStillImage && options.durationSeconds) {
      durationArgs = ['-t', String(options.durationSeconds)];
    } else if (options.durationSeconds) {
      durationArgs = ['-t', String(options.durationSeconds)];
    } else {
      durationArgs = ['-shortest'];
    }

    const videoCodecArgs = options.encodingProfile
      ? buildH264DeliveryArgs(options.encodingProfile, {
          stillImage: options._isStillImage,
        })
      : [
          '-c:v',
          'libx264',
          ...(options._isStillImage ? ['-tune', 'stillimage'] : []),
          '-pix_fmt',
          'yuv420p',
        ];

    const runWithTarget = async (targetPath: string) => {
      // Build the complete argument array
      const args: string[] = [
        '-hide_banner',
        ...inputArgs,
        ...(filterComplex ? ['-filter_complex', filterComplex] : []),
        ...videoMapArgs,
        ...audioMapArgs,
        ...videoCodecArgs,
        ...durationArgs,
        '-y',
        targetPath,
      ];

      console.log(`🎬 FFmpeg Command: ffmpeg ${args.join(' ')}`);
      await execa('ffmpeg', args);
    };

    try {
      if (options.atomicOutput) {
        await withAtomicMediaOutput(absoluteOutputPath, runWithTarget, {
          requireVideo: true,
          requireAudio: true,
        });
      } else {
        await runWithTarget(absoluteOutputPath);
      }
      return absoluteOutputPath;
    } catch (error) {
      console.error('❌ Shot assembly failed:', error);
      throw error;
    }
  }

  /**
   * Probes a video file to check if it contains an audio stream.
   */
  private async hasAudioStream(videoInputArgs: string[]): Promise<boolean> {
    // Extract the file path from the video input args (find the argument after -i)
    const iIdx = videoInputArgs.indexOf('-i');
    if (iIdx === -1 || iIdx + 1 >= videoInputArgs.length) return false;
    const filePath = videoInputArgs[iIdx + 1];

    try {
      const { stdout } = await execa('ffprobe', [
        '-v', 'error',
        '-select_streams', 'a',
        '-show_entries', 'stream=codec_type',
        '-of', 'csv=p=0',
        filePath,
      ]);
      return stdout.trim().length > 0;
    } catch {
      return false;
    }
  }
}

/** Internal-only options passed between assembleStoryboardShot and runFfmpegAssembly. */
interface InternalOptions {
  _isStillImage: boolean;
  _xfadeFilter: string;
  _videoMapOverride: string[];
}
