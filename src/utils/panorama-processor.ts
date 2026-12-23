import { exec } from 'node:child_process';
import { promisify } from 'node:util';
import path from 'node:path';
import fs from 'node:fs/promises';

const execAsync = promisify(exec);

/**
 * Utility for processing 360-degree equirectangular images.
 */
export class PanoramaProcessor {
  /**
   * Extracts 8 directional views (every 45 degrees) from a 360 image.
   * @param inputPath Path to the equirectangular image.
   * @param outputDir Directory to save the extracted views.
   * @returns A promise that resolves to a map of angle to file path.
   */
  async extractDirectionalViews(inputPath: string, outputDir: string): Promise<Map<number, string>> {
    const absoluteInputPath = path.resolve(inputPath);
    await fs.mkdir(outputDir, { recursive: true });

    const angles = Array.from({ length: 8 }, (_, i) => i * 45);
    const viewMap = new Map<number, string>();

    console.log(`🚀 Extracting 8 views from panorama: ${inputPath}`);

    for (const yaw of angles) {
      // Map 0-360 to FFmpeg's preferred -180 to 180 range
      const normalizedYaw = yaw > 180 ? yaw - 360 : yaw;
      const fileName = `view_${yaw.toString().padStart(3, '0')}.png`;
      const outputPath = path.join(outputDir, fileName);
      const absoluteOutputPath = path.resolve(outputPath);

      // v360 filter options:
      // input=e (equirectangular)
      // output=rectilinear (standard perspective)
      // h_fov=90, v_fov=60 (approximate 16:9 feel)
      const command = `ffmpeg -hide_banner -i "${absoluteInputPath}" -vf "v360=input=e:output=rectilinear:yaw=${normalizedYaw}:pitch=0:h_fov=90:v_fov=60:w=1920:h=1080" -frames:v 1 -y "${absoluteOutputPath}"`;

      try {
        await execAsync(command);
        viewMap.set(yaw, absoluteOutputPath);
      } catch (error) {
        console.error(`❌ Failed to extract view for ${yaw}°:`, error);
        throw error;
      }
    }

    return viewMap;
  }
}
