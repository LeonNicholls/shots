import { CinematicCamera } from '../schemas/movie-document';

/**
 * Derives the cinematic look string from structured camera fields.
 * Replaces the stored `cinematic_look` field to avoid prose/structured duplication.
 */
export function deriveCinematicLook(camera: CinematicCamera): string {
  return `Cinematic, ${camera.focal_length_mm}mm Anamorphic, ${camera.aperture}`;
}
