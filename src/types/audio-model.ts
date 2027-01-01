export type SfxModel = "moss-sfx-2" | "stable-audio";

export const VALID_SFX_MODELS: readonly SfxModel[] = [
  "moss-sfx-2",
  "stable-audio",
];

export const DEFAULT_SFX_MODEL: SfxModel = "moss-sfx-2";

export function isValidSfxModel(val: string): val is SfxModel {
  return (VALID_SFX_MODELS as readonly string[]).includes(val);
}

export type MusicModel = "minimax-music-3" | "acestep-1.5";

export const VALID_MUSIC_MODELS: readonly MusicModel[] = [
  "minimax-music-3",
  "acestep-1.5",
];

export const DEFAULT_MUSIC_MODEL: MusicModel = "minimax-music-3";

export function isValidMusicModel(val: string): val is MusicModel {
  return (VALID_MUSIC_MODELS as readonly string[]).includes(val);
}

export interface SfxGenerationOptions {
  /** Text description of the sound effect or environmental ambience. */
  prompt: string;
  /** Optional negative prompt (defaults to "music, voice" for MOSS-SoundEffect v2.0). */
  negative_prompt?: string;
  /** Target duration in seconds (clamped to [1, 30] for MOSS v2.0, [1, 47] for Stable Audio). */
  duration_seconds?: number;
  /** SFX generation model (defaults to "moss-sfx-2"). */
  model?: SfxModel;
  /** Random seed for reproducibility. */
  seed?: number;
  /** Optional sampling steps override. */
  steps?: number;
  /** Optional CFG scale override. */
  cfg_scale?: number;
  /** Optional sigma shift override (MOSS-SoundEffect v2.0). */
  sigma_shift?: number;
  /** Optional output filename prefix for ComfyUI SaveAudio nodes. */
  filename_prefix?: string;
  /** Output directory for the generated file. */
  output_dir?: string;
}

export interface MusicGenerationOptions {
  /** Short cue / tags (used directly by AceStep 1.5, or as fallback caption for MiniMax Music 3). */
  tags: string;
  /** Structured 3-section MiniMax Music 3 caption (Global Metadata / Vocal Details / Arrangement). */
  caption?: string;
  /** Explicit lyrics or bracketed structural tags (e.g. "[Intro]\n\n[Instrumental]\n\n[Outro]"). */
  lyrics?: string;
  /** When true (default when lyrics omitted), builds instrumental structural tags for MiniMax Music 3. */
  instrumental?: boolean;
  /** Target/max duration in seconds (clamped to [10, 300] for MiniMax Music 3). */
  duration_seconds: number;
  /** Music generation model (defaults to "minimax-music-3"). */
  model?: MusicModel;
  /** Random seed for reproducibility. */
  seed?: number;
  /** Beats per minute (used by AceStep 1.5). */
  bpm?: number;
  /** Musical key and scale (e.g. "E minor", used by AceStep 1.5). */
  key_scale?: string;
  /** Optional sampling steps override. */
  steps?: number;
  /** Optional CFG scale override. */
  cfg_scale?: number;
  /** Optional top_k override (MiniMax Music 3). */
  top_k?: number;
  /** Optional output filename prefix for ComfyUI SaveAudio nodes. */
  filename_prefix?: string;
  /** Output directory for the generated file. */
  output_dir?: string;
}
