import fs from 'node:fs/promises';
import path from 'node:path';
import { exec, spawn } from 'node:child_process';
import { promisify } from 'node:util';

const execAsync = promisify(exec);

/**
 * Provider for generating ambient/background/foley sounds using MMAudio.
 */
export class MMAudioProvider {
  /**
   * @param mmaudioPath Path to the MMAudio directory.
   * @param venvPath Path to the MMAudio virtual environment.
   * @param outputPath Path to save final outputs.
   */
  constructor(
    private mmaudioPath: string = '/home/leon/MMAudio',
    private venvPath: string = '/home/leon/mmaudioenv',
    private outputPath: string = './output'
  ) {}

  /**
   * Generates synchronized ambient/background/foley sounds for a video.
   * @param videoPath The path to the source video.
   * @param prompt The prompt for the sound generation.
   * @param duration Duration in seconds.
   * @param negativePrompt The negative prompt to exclude sounds.
   * @returns A promise that resolves to the path of the generated ambient audio file.
   */
  async generateAmbientAudio(
    videoPath: string,
    prompt: string,
    duration: number = 5,
    negativePrompt: string = 'talking, speaking, voices, voice, speech, narration, monologue, whispering, vocal, singing'
  ): Promise<string> {
    const tempDir = path.resolve(path.join(this.outputPath, 'tmp_mmaudio'));
    await fs.mkdir(tempDir, { recursive: true });

    const framePath = path.join(tempDir, `frame_${Date.now()}.png`);
    const staticVideoPath = path.join(tempDir, `static_video_${Date.now()}.mp4`);
    const absoluteSourceVideoPath = path.resolve(videoPath);

    try {
      // 1. Extract a single frame from the video
      console.log(`🖼 Extracting frame for MMAudio: ${videoPath}`);
      // Use -ss 0 to be safe for short videos
      const extractCmd = `ffmpeg -ss 0 -i "${absoluteSourceVideoPath}" -frames:v 1 -y "${framePath}"`;
      await execAsync(extractCmd);

      // Verify frame exists
      await fs.access(framePath);

      // 2. Create a static video from that frame
      console.log(`🎥 Creating static video for MMAudio (${duration}s)`);
      const staticVideoCmd = `ffmpeg -loop 1 -i "${framePath}" -c:v libx264 -t ${duration} -pix_fmt yuv420p -vf "fps=24,format=yuv420p" -y "${staticVideoPath}"`;
      await execAsync(staticVideoCmd);

      // Verify static video exists
      await fs.access(staticVideoPath);

      // 3. Run MMAudio via Python script
      console.log(`🔊 Running MMAudio with prompt: "${prompt}"`);
      if (negativePrompt) {
        console.log(`🔇 Negative prompt: "${negativePrompt}"`);
      }
      const pythonPath = path.join(this.venvPath, 'bin/python');
      
      await new Promise((resolve, reject) => {
        const args = [
          'demo.py',
          `--duration=${duration}`,
          `--video=${staticVideoPath}`,
          `--prompt=${prompt}`
        ];
        if (negativePrompt) {
          args.push(`--negative_prompt=${negativePrompt}`);
        }

        const child = spawn(pythonPath, args, {
          cwd: this.mmaudioPath,
          env: {
            ...process.env,
            PATH: `${path.join(this.venvPath, 'bin')}:${process.env.PATH}`
          }
        });

        let stderr = '';
        child.stderr?.on('data', (data) => {
          stderr += data.toString();
        });

        child.on('close', (code) => {
          if (code !== 0) {
            console.warn('MMAudio stderr:', stderr);
            reject(new Error(`MMAudio failed with code ${code}`));
          } else {
            resolve(true);
          }
        });

        child.on('error', reject);
      });

      // 4. Locate the generated audio
      const videoStem = path.basename(staticVideoPath, '.mp4');
      const sourceAudioPath = path.join(this.mmaudioPath, 'output', `${videoStem}.flac`);
      const targetAudioPath = path.join(this.outputPath, `ambient_${Date.now()}.flac`);

      await fs.copyFile(sourceAudioPath, targetAudioPath);
      console.log(`✅ Ambient audio generated: ${targetAudioPath}`);

      return targetAudioPath;
    } catch (error) {
      console.error('❌ MMAudio generation failed:', error);
      throw error;
    } finally {
      // Cleanup temp files
      try {
        await fs.unlink(framePath).catch(() => {});
        await fs.unlink(staticVideoPath).catch(() => {});
        if (staticVideoPath) {
          const videoStem = path.basename(staticVideoPath, '.mp4');
          const generatedFlac = path.join(this.mmaudioPath, 'output', `${videoStem}.flac`);
          await fs.unlink(generatedFlac).catch(() => {});
        }
      } catch (e) {
        // Ignore cleanup errors
      }
    }
  }
}
