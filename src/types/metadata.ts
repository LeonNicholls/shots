/**
 * Represents the pre-production metadata for a movie project.
 */
export interface ProjectMetadata {
  /** The overall visual style description or color palette for the movie. */
  global_style?: string;
  /** List of characters with their DNA prompts and voice references. */
  characters?: Array<{
    id: string;
    dna_prompt: string;
    voice_ref_wav: string;
  }>;
  /** List of locations with their visual identity prompts. */
  locations?: Array<{
    id: string;
    location_prompt: string;
  }>;
  /** List of important props with their visual identity prompts. */
  props?: Array<{
    id: string;
    prompt: string;
  }>;
}
