import { MovieShot, MovieScene, MovieSequence } from '../../schemas/movie-document';
import { DirectorShot, DirectorScene, DirectorSequence } from '../../schemas/director-sequence';
import { VeoProvider } from './providers/veo-provider';
import { PromptOptimizer } from '../../pipeline/prompt-optimizer';
import path from 'node:path';
import fs from 'node:fs/promises';

export class Motion {
  private veoProvider: VeoProvider;

  constructor(apiKey: string, private promptOptimizer?: PromptOptimizer) {
    this.veoProvider = new VeoProvider(apiKey, 'veo-3.1-fast-generate-preview');
  }

  async generateMotion(
    styledImageBuffer: Buffer,
    shot: MovieShot | DirectorShot,
    scene: MovieScene | DirectorScene,
    sequence: MovieSequence | DirectorSequence,
    lastFrame?: Buffer
  ): Promise<string> {
    let prompt = this.constructMotionPrompt(shot, scene, sequence);
    const cameraMovement = (shot as any).camera?.camera_movement || (shot as any).camera_movement || 'static';
    if (this.promptOptimizer) {
      prompt = await this.promptOptimizer.optimizeVideoPrompt(prompt, 'veo-3.1-fast', {
        aspectRatio: sequence.promises?.aspect || '16:9',
        durationSeconds: shot.target_duration_seconds,
        hasStartFrame: true,
        hasEndFrame: !!lastFrame,
        hasDialogue: !!shot.dialogue?.text,
        speakerId: shot.dialogue?.speaker_id,
        dialogueText: shot.dialogue?.text,
        cameraMovement,
      });
    }
    const frames = Math.min(Math.round(shot.target_duration_seconds * 24), 480);
    
    return await this.veoProvider.generateVideo(styledImageBuffer, prompt, { frames, lastFrame });
  }

  private constructMotionPrompt(
    shot: MovieShot | DirectorShot,
    scene: MovieScene | DirectorScene,
    sequence: MovieSequence | DirectorSequence
  ): string {
    const motion = (shot as any).camera?.camera_movement || (shot as any).camera_movement || 'static';
    const dialogue = shot.dialogue?.text ? ` ${shot.dialogue.speaker_id} says: "${shot.dialogue.text}"` : ' No dialogue. There is no spoken audio in this shot.';
    
    return `
Cinematic motion: ${motion}.
Action: ${shot.visual_details}.
${dialogue}
Style: cinematic, match the start frame exactly.
    `.trim();
  }
}
