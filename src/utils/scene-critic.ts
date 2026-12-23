import path from 'node:path';
import fs from 'node:fs/promises';
import { VisionProvider } from '../types/providers';
import { MovieScene } from '../schemas/movie-document';

/**
 * Uses Vision AI to analyze Blender orthographic renders and identify spatial errors.
 */
export class SceneCritic {
  constructor(private visionProvider: VisionProvider) {}

  /**
   * Analyzes debug renders and returns a description of identified issues.
   * @returns Concatenated error descriptions, or null if scene is valid.
   */
  async critique(outDir: string, scene: MovieScene): Promise<string | null> {
    console.log(`  🕵️ [critic] Analyzing Blender spatial validity for ${scene.scene_id}...`);
    
    const debugImages: Record<string, Buffer> = {};
    const views = ['Top', 'Front', 'Right', 'Left'];
    
    for (const view of views) {
        const p = path.join(outDir, 'shots', `DEBUG_${view}`, 'beauty.png');
        try {
            debugImages[view] = await fs.readFile(p);
        } catch (e) {
            console.warn(`    ⚠️ [critic] Could not load debug view: ${view}`);
        }
    }

    if (Object.keys(debugImages).length === 0) {
        console.warn(`    ⚠️ [critic] No debug images found to analyze.`);
        return null;
    }

    const prompt = `You are a film set supervisor. Analyze these four orthographic views (Top, Front, Right, Left) of a 3D blocking scene for the situational setup: "${scene.situational_setup}".
    
    Identify ANY spatial errors, specifically:
    1. Floating characters (feet or butt not touching furniture or floor).
    2. Character/prop collisions (intersections that don't make sense).
    3. Incorrect facing (characters facing away from each other when they should be interacting).
    4. Floating props (objects like glasses or candles not resting flat on a surface).
    5. Overlapping entities (characters standing in the same spot).
    
    CRITICAL: If characters are sitting in mid-air above chairs, report it as "Characters are floating".
    
    If the scene is physically valid and matches the setup, respond with 'OK'. 
    Otherwise, list the specific issues concisely as feedback for an LLM to fix the scene blocking JSON.`;

    try {
        const result = await this.visionProvider.validateImage(debugImages['Top'], prompt, { labeledImages: debugImages });
        
        if (result.success || result.reason.toUpperCase().includes('OK')) {
            console.log(`    ✅ [critic] Scene passed visual validation.`);
            return null;
        }

        console.warn(`    ❌ [critic] Visual validation failed: ${result.reason}`);
        return result.reason;
    } catch (error) {
        console.error(`    ❌ [critic] Vision analysis failed:`, error);
        return null;
    }
  }
}
