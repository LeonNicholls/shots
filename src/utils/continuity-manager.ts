import { SceneBible, MovieShot } from '../schemas/movie-document';

export interface ScreenPosition {
  id: string;
  side: 'screen-left' | 'screen-right' | 'center';
  depth: number;
  facing: 'toward camera' | 'away from camera' | 'screen-left' | 'screen-right' | 'profile-left' | 'profile-right';
  looking: 'screen-left' | 'screen-right' | 'center';
}

/**
 * Manages spatial continuity and 180-degree rule validation.
 */
export class ContinuityManager {
  /**
   * Derives screen side for an object based on camera pose.
   */
  calculateScreenPositions(bible: SceneBible, cameraPos: number[], cameraYawDegrees: number): ScreenPosition[] {
    const positions: ScreenPosition[] = [];
    
    // Normalize yaw to radians and adjust to world axes (0 is North/Up)
    const yawRad = (cameraYawDegrees * Math.PI) / 180;
    
    // View vector from camera (World Space)
    const viewX = Math.sin(yawRad);
    const viewY = Math.cos(yawRad);
    
    // Right vector (perpendicular to view)
    const rightX = Math.cos(yawRad);
    const rightY = -Math.sin(yawRad);

    const cardinalToVec = (facing: string) => {
      const f = facing.toLowerCase();
      if (f === 'north' || f === 'up') return [0, 1];
      if (f === 'south' || f === 'down') return [0, -1];
      if (f === 'east' || f === 'right') return [1, 0];
      if (f === 'west' || f === 'left') return [-1, 0];
      return [0, 0];
    };

    for (const character of bible.cast) {
      // Vector from camera to character
      const dx = character.position_m[0] - cameraPos[0];
      const dy = character.position_m[1] - cameraPos[1];
      
      // Project onto right vector
      const horizontalProj = dx * rightX + dy * rightY;
      
      // Project onto view vector for depth
      const depth = dx * viewX + dy * viewY;

      // Screen Side
      let side: 'screen-left' | 'screen-right' | 'center' = 'center';
      if (horizontalProj < -0.05) side = 'screen-left';
      else if (horizontalProj > 0.05) side = 'screen-right';

      // Facing logic
      const faceVec = cardinalToVec(character.facing);
      // Dot product with view vector (facing toward/away)
      const dotToward = faceVec[0] * (-viewX) + faceVec[1] * (-viewY);
      // Dot product with right vector (facing left/right)
      const dotRight = faceVec[0] * rightX + faceVec[1] * rightY;

      let facing: any = 'toward camera';
      if (dotToward > 0.7) facing = 'toward camera';
      else if (dotToward < -0.7) facing = 'away from camera';
      else if (dotRight > 0.7) facing = 'profile-right';
      else if (dotRight < -0.7) facing = 'profile-left';
      else if (dotRight > 0) facing = 'screen-right';
      else facing = 'screen-left';

      // Eyeline logic (where are they looking on screen)
      // Usually characters look at each other. For now, derive from facing or target.
      let looking: any = dotRight > 0.1 ? 'screen-right' : (dotRight < -0.1 ? 'screen-left' : 'center');

      positions.push({
        id: character.id,
        side,
        depth,
        facing,
        looking
      });
    }

    return positions;
  }

  /**
   * Validates if the camera is on the correct side of the axis of action.
   */
  validate180Rule(bible: SceneBible, cameraPos: number[]): boolean {
    const actorA = bible.cast.find(c => c.id === bible.axis_of_action.actor_a);
    const actorB = bible.cast.find(c => c.id === bible.axis_of_action.actor_b);

    if (!actorA || !actorB) return true; // Can't validate

    // Axis vector from A to B
    const ax = actorB.position_m[0] - actorA.position_m[0];
    const ay = actorB.position_m[1] - actorA.position_m[1];

    // Vector from A to Camera
    const cx = cameraPos[0] - actorA.position_m[0];
    const cy = cameraPos[1] - actorA.position_m[1];

    // 2D Cross product (Z-component)
    const crossProduct = ax * cy - ay * cx;

    // Determine target side from Scene Bible
    const side = bible.axis_of_action.side_for_coverage.toLowerCase();
    
    // For simple horizontal/vertical axes:
    // If axis is mostly horizontal (X-major), cross product sign tells us if it's North or South.
    // If axis is mostly vertical (Y-major), cross product sign tells us if it's East or West.
    
    if (Math.abs(ax) > Math.abs(ay)) {
      // Horizontal-ish axis. 
      // If A is Left of B (ax > 0), + cross product is North (+Y), - is South (-Y).
      if (ax > 0) {
        if (side === 'north') return crossProduct > 0;
        if (side === 'south') return crossProduct < 0;
      } else {
        // A is Right of B (ax < 0).
        if (side === 'north') return crossProduct < 0;
        if (side === 'south') return crossProduct > 0;
      }
    } else {
      // Vertical-ish axis.
      // If A is Below B (ay > 0), + cross product is West (-X), - is East (+X).
      if (ay > 0) {
        if (side === 'west') return crossProduct > 0;
        if (side === 'east') return crossProduct < 0;
      } else {
        // A is Above B (ay < 0).
        if (side === 'west') return crossProduct < 0;
        if (side === 'east') return crossProduct > 0;
      }
    }
    
    return true; // Default pass if side is not North/South/East/West or axis is ambiguous
  }

  /**
   * Performs a comprehensive validation of the entire movie sequence.
   * Throws an error if any strict cinematic rules are violated.
   */
  validateSequence(sequence: any): void {
    if (!sequence || !Array.isArray(sequence.scenes)) return;

    let totalShots = 0;
    let checkedShots = 0;

    for (const scene of sequence.scenes) {
      for (const shot of scene.shots) {
        totalShots++;
      }
    }

    for (const scene of sequence.scenes) {
      if (!scene.scene_bible || !scene.scene_bible.axis_of_action) continue;

      for (const shot of scene.shots) {
        if (!shot.blocking_data || !shot.blocking_data.camera) continue;

        checkedShots++;

        // 1. Validate 180-degree rule
        const is180Valid = this.validate180Rule(scene.scene_bible, shot.blocking_data.camera.position);
        if (!is180Valid) {
          throw new Error(`Cinematic Violation: 180-degree rule broken in shot ${shot.shot_id} of scene ${scene.scene_id}. Camera position ${JSON.stringify(shot.blocking_data.camera.position)} is on the wrong side of the axis.`);
        }

        // 2. Validate FOV / Focal Length consistency (approximate)
        if (shot.camera.focal_length_mm && shot.blocking_data.camera.fov) {
          const fl = shot.camera.focal_length_mm;
          // Horizontal FOV for 36mm sensor width
          const expectedFov = 2 * Math.atan(36 / (2 * fl)) * (180 / Math.PI);
          const actualFov = shot.blocking_data.camera.fov;
          const tolerance = 5.0; // Allow 5 degrees tolerance
          if (Math.abs(expectedFov - actualFov) > tolerance) {
            console.warn(`  ⚠️ Shot ${shot.shot_id}: Focal length ${fl}mm suggests FOV ~${expectedFov.toFixed(1)}°, but found ${actualFov}°.`);
          }
        }

        // 3. Validate Derived Geometry (if present)
        if (shot.derived) {
          const screenPositions = this.calculateScreenPositions(
            scene.scene_bible,
            shot.blocking_data.camera.position,
            shot.blocking_data.camera.yaw
          );

          // Find the main subject (blocking_anchor)
          const subject = screenPositions.find(p => p.id === shot.blocking_anchor);
          if (subject) {
            if (shot.derived.subject_framing) {
              const expectedFraming = subject.side; // 'screen-left', 'screen-right', 'center'
              if (shot.derived.subject_framing.includes('left') && expectedFraming === 'screen-right') {
                console.warn(`  ⚠️ Shot ${shot.shot_id}: derived.subject_framing is ${shot.derived.subject_framing} but geometry says ${expectedFraming}.`);
              }
              if (shot.derived.subject_framing.includes('right') && expectedFraming === 'screen-left') {
                console.warn(`  ⚠️ Shot ${shot.shot_id}: derived.subject_framing is ${shot.derived.subject_framing} but geometry says ${expectedFraming}.`);
              }
            }

            if (shot.derived.subject_facing) {
              // Fuzzy validation of facing
              const expectedFacing = subject.facing; // 'toward camera', 'screen-left', etc.
              if (shot.derived.subject_facing.includes('left') && expectedFacing.includes('right')) {
                console.warn(`  ⚠️ Shot ${shot.shot_id}: derived.subject_facing is ${shot.derived.subject_facing} but geometry says ${expectedFacing}.`);
              }
              if (shot.derived.subject_facing.includes('right') && expectedFacing.includes('left')) {
                console.warn(`  ⚠️ Shot ${shot.shot_id}: derived.subject_facing is ${shot.derived.subject_facing} but geometry says ${expectedFacing}.`);
              }
            }
          }
        }
      }
    }

    console.log(`  ⚖️ Geometric validation: checked ${checkedShots}/${totalShots} shots (only shots with absolute blocking_data are validated)`);
  }
}
