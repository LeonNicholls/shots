import { MovieSequence } from '../../schemas/movie-document';
import { SceneSpec } from './schemas/SceneSpec';

/**
 * Transforms a MovieSequence scene into a SceneSpec for the Blender compiler.
 */
export function json2spec(sequence: MovieSequence, sceneId: string): SceneSpec {
  const scene = sequence.scenes.find(s => s.scene_id === sceneId);
  if (!scene) {
    throw new Error(`Scene with ID ${sceneId} not found in sequence.`);
  }

  // Relational blocking path (modern)
  if (scene.relational_blocking) {
    return {
      scene_id: sceneId,
      scene_bible: scene.scene_bible,
      relational_blocking: scene.relational_blocking,
      render_config: {
        resolution: [1920, 1080],
        samples: 32
      }
    };
  }

  // Legacy fallback path (if bible exists but no relational blocking)
  const bible = scene.scene_bible;
  if (!bible) {
    throw new Error(`Relational blocking or Scene Bible is required for 3D Mode in scene ${sceneId}.`);
  }

  const roomDimensions = bible.room_size_m;
  const walls = bible.wall_anchors;

  return {
    scene_id: sceneId,
    scene_bible: bible,
    room: {
      dimensions: roomDimensions,
      walls: {
        north: walls.back || walls.north || [],
        east: walls.right || walls.east || [],
        south: walls.front || walls.south || [],
        west: walls.left || walls.west || []
      }
    },
    // Minimal placeholders for legacy compatibility
    actors: [],
    props: [],
    shots: scene.shots.map(shot => ({
      shot_id: shot.shot_id,
      camera: {
        position: [0, 0, 1.6],
        yaw: 0,
        pitch: 0,
        roll: 0,
        fov: 45,
        focal_length: shot.camera.focal_length_mm,
        aperture: parseAperture(shot.camera.aperture)
      }
    })),
    render_config: {
      resolution: [1920, 1080],
      samples: 32
    }
  };
}



function parseAperture(ap: string): number {
  return parseFloat(ap.replace('f/', '')) || 4.0;
}
