import fs from 'node:fs';
import path from 'node:path';
import { MovieSequence, MovieShot } from '../schemas/movie-document';
import { GateResult } from './governance-schemas';
import { getThresholds, GateThresholds } from './gate-config';
import { analyzeIdPass, mapColorsToSlots } from './id-pass-analyzer';
import { loadImage, createCanvas } from 'canvas';
import { exec } from 'node:child_process';
import { promisify } from 'node:util';

const execAsync = promisify(exec);

export class GateEngine {
  constructor(private projectRootDir: string = '.') {}

  /**
   * Helper to write a single gate result to decisions trail
   */
  private recordGateResult(
    resultsList: GateResult[],
    gateId: string,
    status: 'pass' | 'warn' | 'fail',
    measuredValue: any,
    threshold: any,
    message: string,
    phase: string,
    sceneId?: string,
    shotId?: string
  ): void {
    resultsList.push({
      ts: new Date().toISOString(),
      phase,
      scene_id: sceneId,
      shot_id: shotId,
      gate_id: gateId,
      status,
      measured_value: measuredValue,
      threshold,
      message
    });
  }

  /**
   * Evaluates all pre-phase gates before styling and motion.
   */
  async runPrePhaseGates(
    sequence: MovieSequence,
    sceneId: string,
    binding: any,
    options: { videoType?: string } = {}
  ): Promise<GateResult[]> {
    const results: GateResult[] = [];
    const promises = sequence.promises || {};
    const thresholds = getThresholds(promises);
    const isMicroDrama = options.videoType === 'micro-drama' || promises.aspect === '9:16';

    const scene = sequence.scenes.find(s => s.scene_id === sceneId);
    if (!scene) {
      this.recordGateResult(results, 'scene_exists', 'fail', false, true, `Scene ${sceneId} not found in sequence`, 'block', sceneId);
      return results;
    }

    // 1. Slot resolution check
    let slotResolutionPass = true;
    for (const [slotId, slotVal] of Object.entries(binding.slots || {})) {
      const sv = slotVal as { character_id?: string; asset?: string };
      if (slotId.startsWith('ACTOR_') && !sv.character_id) {
        slotResolutionPass = false;
        this.recordGateResult(
          results,
          'slot_resolution',
          'fail',
          slotId,
          'resolved',
          `Actor slot ${slotId} is unbound to any character`,
          'block',
          sceneId
        );
      }
    }
    if (slotResolutionPass) {
      this.recordGateResult(results, 'slot_resolution', 'pass', true, true, 'All template slots resolved successfully', 'block', sceneId);
    }

    // 2. Aspect / Video type check
    if (promises.aspect) {
      const expectedAspect = promises.aspect;
      const actualAspect = isMicroDrama ? '9:16' : '16:9';
      if (expectedAspect !== actualAspect) {
        this.recordGateResult(
          results,
          'aspect_promise',
          'fail',
          actualAspect,
          expectedAspect,
          `Video layout aspect ratio (${actualAspect}) does not match promised aspect (${expectedAspect})`,
          'block',
          sceneId
        );
      } else {
        this.recordGateResult(results, 'aspect_promise', 'pass', actualAspect, expectedAspect, 'Aspect ratio match promise', 'block', sceneId);
      }
    }

    // 3. no_ots promise check
    if (promises.no_ots === true) {
      let hasOts = false;
      for (const shot of binding.shots || []) {
        if (shot.camera && shot.camera.toLowerCase().includes('ots')) {
          hasOts = true;
          this.recordGateResult(
            results,
            'no_ots_promise',
            'fail',
            shot.camera,
            'no_ots',
            `Shot ${shot.shot_id} uses OTS camera ${shot.camera} in violation of no_ots promise`,
            'block',
            sceneId,
            shot.shot_id
          );
        }
      }
      if (!hasOts) {
        this.recordGateResult(results, 'no_ots_promise', 'pass', 'none', 'no_ots', 'Verified no OTS cameras used in scene', 'block', sceneId);
      }
    }

    // 4. Axis of Action check
    const axisMatch = scene.scene_bible?.axis_of_action?.side_for_coverage;
    if (axisMatch) {
      this.recordGateResult(results, 'axis_of_action', 'pass', axisMatch, axisMatch, `Axis of Action defined as ${axisMatch}`, 'block', sceneId);
    }

    return results;
  }

  /**
   * Evaluates post-phase gates after rendering, styling, or motion generation.
   */
  async runPostPhaseGates(
    phase: 'render' | 'style' | 'motion',
    sequence: MovieSequence,
    sceneId: string,
    shotId: string,
    shotDir: string
  ): Promise<GateResult[]> {
    const results: GateResult[] = [];
    const promises = sequence.promises || {};
    const thresholds = getThresholds(promises);

    const scene = sequence.scenes.find(s => s.scene_id === sceneId);
    const shot = scene?.shots.find(s => s.shot_id === shotId);
    const relShots = (scene as any)?.relational_blocking?.shots || [];
    const relShot = relShots.find((s: any) => s.shot_id === shotId);

    if (phase === 'render') {
      const idPassPath = path.join(shotDir, 'id_pass.png');
      const beautyPath = path.join(shotDir, 'beauty.png');
      const depthPath = path.join(shotDir, 'depth.png');
      const metaPath = path.join(shotDir, 'metadata.json');

      // 1. Check file existence
      if (!fs.existsSync(idPassPath) || !fs.existsSync(beautyPath) || !fs.existsSync(depthPath)) {
        this.recordGateResult(results, 'render_output_exists', 'fail', false, true, 'One or more Blender render outputs (beauty, depth, id_pass) are missing', 'render', sceneId, shotId);
        return results;
      }
      this.recordGateResult(results, 'render_output_exists', 'pass', true, true, 'All Blender render files generated', 'render', sceneId, shotId);

      // 2. Pixel Count gate
      if (fs.existsSync(metaPath)) {
        try {
          const meta = JSON.parse(fs.readFileSync(metaPath, 'utf8'));
          const counts = await analyzeIdPass(idPassPath);
          const mapped = mapColorsToSlots(counts, meta.characters_in_frame || []);
          
          let actorPixelsPass = true;
          const minPixels = promises.min_actor_pixels !== undefined ? promises.min_actor_pixels : thresholds.min_actor_pixels;

          for (const [role, pixels] of Object.entries(mapped)) {
            // Check if actor is visible and has dialogue
            const isSpeaker = shot?.dialogue?.speaker_id && role.includes(shot.dialogue.speaker_id);
            if (isSpeaker && pixels < minPixels) {
              actorPixelsPass = false;
              this.recordGateResult(
                results,
                'actor_pixel_count',
                'fail',
                pixels,
                minPixels,
                `Speaking actor (${role}) has only ${pixels} pixels in frame, failing the visibility promise of ${minPixels} pixels`,
                'render',
                sceneId,
                shotId
              );
            }
          }

          if (actorPixelsPass) {
            this.recordGateResult(results, 'actor_pixel_count', 'pass', mapped, minPixels, 'Speaking actor visible in frame', 'render', sceneId, shotId);
          }
        } catch (e) {
          this.recordGateResult(results, 'actor_pixel_count', 'warn', 0, 1200, `Failed to analyze ID pass pixels: ${(e as Error).message}`, 'render', sceneId, shotId);
        }
      }

      // 3. Subject Framing Quality gate
      if (fs.existsSync(metaPath)) {
        try {
          const meta = JSON.parse(fs.readFileSync(metaPath, 'utf8'));
          const charactersInFrame: Array<{
            character_id: string;
            actor_role: string;
            facing_camera: boolean;
            box_2d?: [number, number, number, number];
          }> = meta.characters_in_frame || [];
          const shotBlocking: Array<{
            id: string;
            visible?: boolean;
          }> = meta.shot_blocking || [];
          const cameraType: string = (meta.camera_type || '').toUpperCase();
          const dialogue = meta.dialogue;

          // Build lookup: actor_role -> character entry
          const charByRole = new Map<string, (typeof charactersInFrame)[0]>();
          const charById = new Map<string, (typeof charactersInFrame)[0]>();
          for (const c of charactersInFrame) {
            charByRole.set(c.actor_role, c);
            charById.set(c.character_id?.toUpperCase(), c);
          }

          // Helper to check if a slotId or characterId matches the shot's subject
          const isTargetSubject = (slotId: string, characterId: string): boolean => {
            const slot = slotId.toUpperCase();
            const char = characterId.toUpperCase();
            const speaker = dialogue?.speaker_id || dialogue?.speaker;

            // In dialogue shots, the speaking actor is the primary target subject
            if (speaker) {
              const spk = speaker.toUpperCase();
              if (spk === slot || spk === char || spk.includes(slot) || spk.includes(char)) {
                return true;
              }
              const genericMulti = ['TWO_SHOT', 'TWOSHOT', 'ESTABLISHING', 'GROUP', 'ENSEMBLE', 'MASTER', 'SCENE_MASTER', 'WS', 'EWS'];
              const camType = cameraType.toUpperCase();
              if (!genericMulti.some(term => camType.includes(term))) {
                return false;
              }
            }

            const subj = relShot?.subject || shot?.subject || shot?.blocking_anchor;
            if (!subj) {
              const singleTypes = ['CU', 'MCU', 'ECU', 'INSERT'];
              if (singleTypes.includes(cameraType.toUpperCase())) {
                return false;
              }
              return true;
            }

            const s = subj.toUpperCase();
            
            // If the subject matches this actor explicitly (e.g. subject is ARTHUR or ACTOR_A)
            if (s === slot || s === char || s.includes(slot) || s.includes(char)) {
              return true;
            }
            
            // If the subject is a generic multi-character term (like two_shot, establishing, group, ensemble)
            const genericTerms = ['TWO_SHOT', 'TWOSHOT', 'ESTABLISHING', 'GROUP', 'ENSEMBLE', 'MASTER', 'SCENE_MASTER', 'WS', 'EWS'];
            if (genericTerms.some(term => s.includes(term))) {
              return true;
            }
            
            return false;
          };

          // Check each declared-visible subject
          for (const block of shotBlocking) {
            if (block.visible === false) continue;
            const blockId = (block.id || '').toUpperCase();
            const charId = meta.slots?.[block.id]?.character_id || '';

            // Find in characters_in_frame by role or character ID
            const entry = charByRole.get(block.id) || charById.get(blockId);

            if (!entry) {
              if (isTargetSubject(block.id, charId)) {
                this.recordGateResult(
                  results, 'subject_framing_quality', 'fail',
                  block.id, 'in frame',
                  `Subject '${block.id}' declared visible but not in camera frustum`,
                  'render', sceneId, shotId
                );
              }
              continue;
            }

            // If actor is in frame but is NOT the target subject of the shot, skip further framing checks
            if (!isTargetSubject(block.id, charId)) {
              continue;
            }

            // Check bounding box area
            if (entry.box_2d && entry.box_2d.length === 4) {
              const [x1, y1, x2, y2] = entry.box_2d;
              const area = (x2 - x1) * (y2 - y1);
              if (area < thresholds.min_subject_frame_area) {
                this.recordGateResult(
                  results, 'subject_framing_quality', 'fail',
                  Number(area.toFixed(4)), thresholds.min_subject_frame_area,
                  `Subject '${block.id}' in frame but occupies only ${(area * 100).toFixed(1)}% — likely edge-clipped`,
                  'render', sceneId, shotId
                );
                continue;
              }
            }

            // Check facing direction for close-ups
            if (['CU', 'MCU', 'ECU'].includes(cameraType) && entry.facing_camera === false) {
              this.recordGateResult(
                results, 'subject_framing_quality', 'warn',
                'facing_away', 'facing_camera',
                `Subject '${block.id}' is facing away from camera in a ${cameraType} shot`,
                'render', sceneId, shotId
              );
              continue;
            }

            this.recordGateResult(
              results, 'subject_framing_quality', 'pass',
              block.id, 'in frame',
              `Subject '${block.id}' properly framed`,
              'render', sceneId, shotId
            );
          }

          // Check dialogue speaker visibility
          const speakerId = dialogue?.speaker_id || dialogue?.speaker;
          if (speakerId) {
            const cameraUseFor: string[] = (meta.camera_use_for || []).map((u: string) => u.toLowerCase());
            const isReactionOrOTS = cameraUseFor.includes('reaction') || cameraUseFor.includes('isolation') || cameraType.includes('OTS');

            const speakerUpper = speakerId.toUpperCase();
            const speakerEntry = charById.get(speakerUpper) ||
              charactersInFrame.find(c => c.character_id?.toUpperCase() === speakerUpper);

            if (!speakerEntry) {
              if (isReactionOrOTS) {
                this.recordGateResult(
                  results, 'subject_framing_quality', 'pass',
                  speakerId, 'off-screen speaker',
                  `Speaker '${speakerId}' is intentionally off-screen in a ${cameraType} reaction/OTS shot`,
                  'render', sceneId, shotId
                );
              } else {
                this.recordGateResult(
                  results, 'subject_framing_quality', 'fail',
                  speakerId, 'visible',
                  `Speaker '${speakerId}' not visible in dialogue shot`,
                  'render', sceneId, shotId
                );
              }
            } else if (speakerEntry.box_2d && speakerEntry.box_2d.length === 4) {
              const [x1, y1, x2, y2] = speakerEntry.box_2d;
              const area = (x2 - x1) * (y2 - y1);
              if (area < thresholds.min_speaker_frame_area) {
                this.recordGateResult(
                  results, 'subject_framing_quality', 'warn',
                  Number(area.toFixed(4)), thresholds.min_speaker_frame_area,
                  `Speaker '${speakerId}' occupies only ${(area * 100).toFixed(1)}% of frame — weak screen presence`,
                  'render', sceneId, shotId
                );
              }
            }
          }
        } catch (e) {
          this.recordGateResult(results, 'subject_framing_quality', 'warn', 'error', 'n/a', `Subject framing check skipped: ${(e as Error).message}`, 'render', sceneId, shotId);
        }
      }
    }

    if (phase === 'style') {
      const baseFramePath = path.join(shotDir, 'base_frame.png');
      if (!fs.existsSync(baseFramePath)) {
        this.recordGateResult(results, 'styled_frame_exists', 'fail', false, true, 'Styled base frame is missing', 'style', sceneId, shotId);
        return results;
      }
      this.recordGateResult(results, 'styled_frame_exists', 'pass', true, true, 'Styled base frame exists', 'style', sceneId, shotId);

      // Average luminance sanity check
      try {
        const img = await loadImage(baseFramePath);
        const canvas = createCanvas(img.width, img.height);
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0);
        const data = ctx.getImageData(0, 0, img.width, img.height).data;

        let totalLuminance = 0;
        const totalPixels = data.length / 4;

        for (let i = 0; i < data.length; i += 4) {
          const r = data[i] / 255;
          const g = data[i + 1] / 255;
          const b = data[i + 2] / 255;
          const L = 0.299 * r + 0.587 * g + 0.114 * b;
          totalLuminance += L;
        }

        const avgL = totalLuminance / totalPixels;
        if (avgL < thresholds.luminance_min || avgL > thresholds.luminance_max) {
          this.recordGateResult(
            results,
            'luminance_sanity',
            'fail',
            Number(avgL.toFixed(3)),
            `[${thresholds.luminance_min}, ${thresholds.luminance_max}]`,
            `Luminance is out of sanity bands: ${avgL.toFixed(3)} (catches all-black or blown-out frames)`,
            'style',
            sceneId,
            shotId
          );
        } else {
          this.recordGateResult(results, 'luminance_sanity', 'pass', Number(avgL.toFixed(3)), `[${thresholds.luminance_min}, ${thresholds.luminance_max}]`, 'Luminance passes sanity checks', 'style', sceneId, shotId);
        }
      } catch (e) {
        this.recordGateResult(results, 'luminance_sanity', 'warn', 0.5, 0.05, `Luminance evaluation skipped: ${(e as Error).message}`, 'style', sceneId, shotId);
      }
    }

    if (phase === 'motion') {
      const finalVideoPath = path.join(shotDir, 'final_video.mp4');
      if (!fs.existsSync(finalVideoPath)) {
        this.recordGateResult(results, 'motion_video_exists', 'fail', false, true, 'Final video output file not found', 'motion', sceneId, shotId);
        return results;
      }
      this.recordGateResult(results, 'motion_video_exists', 'pass', true, true, 'Final video exists', 'motion', sceneId, shotId);

      // Use ffprobe to query duration and audio properties
      try {
        const ffprobeCmd = `ffprobe -v error -show_entries format=duration:stream=codec_type -of json "${finalVideoPath}"`;
        const { stdout } = await execAsync(ffprobeCmd);
        const probe = JSON.parse(stdout);
        const duration = parseFloat(probe.format?.duration || '0');
        const hasAudio = (probe.streams || []).some((s: any) => s.codec_type === 'audio');

        const targetDuration = shot?.target_duration_seconds || 4;
        const diff = Math.abs(duration - targetDuration);
        const tolerance = targetDuration * thresholds.duration_tolerance;

        // 1. Duration check
        if (diff > tolerance) {
          this.recordGateResult(
            results,
            'duration_match',
            'warn', // warning only for motion drift
            Number(duration.toFixed(2)),
            targetDuration,
            `Video duration (${duration.toFixed(2)}s) drifted from target (${targetDuration}s) by >${thresholds.duration_tolerance * 100}%`,
            'motion',
            sceneId,
            shotId
          );
        } else {
          this.recordGateResult(results, 'duration_match', 'pass', Number(duration.toFixed(2)), targetDuration, 'Duration check passed', 'motion', sceneId, shotId);
        }

        // 2. Audio presence check (if dialogue exists)
        if (shot?.dialogue?.text && !hasAudio) {
          this.recordGateResult(
            results,
            'audio_stream',
            'fail',
            'missing',
            'present',
            `Dialogue track exists but audio stream is missing in generated video`,
            'motion',
            sceneId,
            shotId
          );
        } else if (shot?.dialogue?.text) {
          this.recordGateResult(results, 'audio_stream', 'pass', 'present', 'present', 'Audio track verified', 'motion', sceneId, shotId);
        }
      } catch (e) {
        this.recordGateResult(results, 'duration_match', 'warn', 4.0, 4.0, `Video ffprobe checks skipped: ${(e as Error).message}`, 'motion', sceneId, shotId);
      }
    }

    return results;
  }

  /**
   * Scene-level framing gate: aggregates per-shot metadata to detect systemic
   * camera failures (e.g. archetype cameras miscalibrated for posture).
   */
  async runSceneFramingGate(
    sequence: MovieSequence,
    sceneId: string,
    sceneShotDir: string
  ): Promise<GateResult[]> {
    const results: GateResult[] = [];

    if (!fs.existsSync(sceneShotDir)) {
      this.recordGateResult(results, 'scene_framing_summary', 'warn', 0, 0, 'Scene shot directory not found', 'render', sceneId);
      return results;
    }

    const shotDirs = fs.readdirSync(sceneShotDir).filter(d =>
      fs.statSync(path.join(sceneShotDir, d)).isDirectory()
    );

    let totalShots = 0;
    let emptyShots = 0;
    let fallbackShots = 0;
    let dialogueSpeakerMissing = 0;

    for (const shotDirName of shotDirs) {
      const metaPath = path.join(sceneShotDir, shotDirName, 'metadata.json');
      if (!fs.existsSync(metaPath)) continue;

      try {
        const meta = JSON.parse(fs.readFileSync(metaPath, 'utf8'));
        totalShots++;

        const charactersInFrame = meta.characters_in_frame || [];
        const shotBlocking = meta.shot_blocking || [];
        const expectedVisible = shotBlocking.filter((b: any) => b.visible !== false);

        // Check for empty shots (expected actors but none visible)
        if (expectedVisible.length > 0 && charactersInFrame.length === 0) {
          emptyShots++;
        }

        // Check for fallback cameras
        if (meta.camera_fallback) {
          fallbackShots++;
        }

        // Check dialogue speaker presence
        const dialogue = meta.dialogue;
        const speakerId = dialogue?.speaker_id || dialogue?.speaker;
        if (speakerId) {
          const speakerUpper = speakerId.toUpperCase();
          const speakerVisible = charactersInFrame.some(
            (c: any) => c.character_id?.toUpperCase() === speakerUpper
          );
          if (!speakerVisible) {
            dialogueSpeakerMissing++;
          }
        }
      } catch {
        // Skip unparseable metadata
      }
    }

    if (totalShots === 0) {
      this.recordGateResult(results, 'scene_framing_summary', 'warn', 0, 0, 'No shot metadata found in scene', 'render', sceneId);
      return results;
    }

    const emptyRatio = emptyShots / totalShots;
    const fallbackRatio = fallbackShots / totalShots;

    if (emptyRatio > 0.50) {
      this.recordGateResult(
        results, 'scene_framing_summary', 'fail',
        `${emptyShots}/${totalShots}`, '<=50%',
        `Over half the shots (${emptyShots}/${totalShots}) have zero visible characters — archetype cameras may be miscalibrated`,
        'render', sceneId
      );
    } else if (emptyShots > 0) {
      this.recordGateResult(
        results, 'scene_framing_summary', 'warn',
        `${emptyShots}/${totalShots}`, '<=50%',
        `${emptyShots} shot(s) have zero visible characters`,
        'render', sceneId
      );
    } else {
      this.recordGateResult(
        results, 'scene_framing_summary', 'pass',
        `${emptyShots}/${totalShots}`, '<=50%',
        'All shots frame at least one expected character',
        'render', sceneId
      );
    }

    if (fallbackRatio > 0.25) {
      this.recordGateResult(
        results, 'scene_camera_fallback_rate', 'warn',
        `${fallbackShots}/${totalShots}`, '<=25%',
        `${fallbackShots} shots fell back to alternate cameras — original camera selections may be poorly matched`,
        'render', sceneId
      );
    }

    if (dialogueSpeakerMissing > 0) {
      this.recordGateResult(
        results, 'scene_dialogue_visibility', 'warn',
        dialogueSpeakerMissing, 0,
        `${dialogueSpeakerMissing} dialogue shot(s) have their speaker absent from the frame`,
        'render', sceneId
      );
    }

    return results;
  }
}
