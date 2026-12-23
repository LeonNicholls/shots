import { describe, it, expect, beforeAll } from 'vitest';
import { execa } from 'execa';
import fs from 'fs';
import path from 'path';

const BLENDER_PATH = process.env.BLENDER_PATH || '/home/leon/blender-5.2.0-linux-x64/blender';
const RENDER_SCRIPT = 'blender/render_scene.py';
const ARCHETYPE_DIR = 'templates/restaurant_2p_table';
const OUTPUT_DIR = 'output/test_render';

describe('Reference Renderer', () => {
  const bindingJson = {
    "scene_id": "scene_test",
    "archetype_id": "restaurant_2p_table",
    "archetype_version": "1.0.0",
    "slots": {
      "ACTOR_A": {
        "character_id": "SARAH",
        "wardrobe": "elegant dress"
      },
      "ACTOR_B": {
        "character_id": "MARK",
        "wardrobe": "suit"
      },
      "HERO_PROP": {
        "asset": "cake",
        "description_override": "delicious red velvet cake"
      }
    },
    "perturbation_seed": 12345,
    "shots": [
      {
        "shot_id": "shot_1",
        "camera": "CAM_mcu_a_clean",
        "dialogue": { "speaker_id": "SARAH", "text": "Hello" }
      },
      {
        "shot_id": "shot_2",
        "camera": "CAM_cu_a_clean",
        "dialogue": { "speaker_id": "SARAH", "text": "Who are you?" }
      }
    ]
  };

  const bindingPath = 'output/test_binding.json';

  beforeAll(() => {
    if (fs.existsSync(OUTPUT_DIR)) {
      fs.rmSync(OUTPUT_DIR, { recursive: true });
    }
    fs.mkdirSync(OUTPUT_DIR, { recursive: true });
    fs.writeFileSync(bindingPath, JSON.stringify(bindingJson, null, 2));
  });

  it('should render reference images from binding JSON', async () => {
    const { stdout, stderr } = await execa(BLENDER_PATH, [
      '--background',
      '--factory-startup',
      '--python', RENDER_SCRIPT,
      '--',
      '--binding', bindingPath,
      '--templates-dir', 'templates',
      '--props-library', 'blender/props_library.blend',
      '--out-dir', OUTPUT_DIR,
      '--force-render'
    ]);

    console.log(stdout);
    if (stderr) console.error(stderr);

    // Verify output files
    const shot1Dir = path.join(OUTPUT_DIR, 'shots', 'shot_1');
    const shot2Dir = path.join(OUTPUT_DIR, 'shots', 'shot_2');
    
    expect(fs.existsSync(path.join(shot1Dir, 'beauty.png'))).toBe(true);
    expect(fs.existsSync(path.join(shot1Dir, 'depth.png'))).toBe(true);
    expect(fs.existsSync(path.join(shot1Dir, 'metadata.json'))).toBe(true);
    
    expect(fs.existsSync(path.join(shot2Dir, 'beauty.png'))).toBe(true);
    expect(fs.existsSync(path.join(shot2Dir, 'depth.png'))).toBe(true);
    expect(fs.existsSync(path.join(shot2Dir, 'metadata.json'))).toBe(true);

    const metadata = JSON.parse(fs.readFileSync(path.join(shot1Dir, 'metadata.json'), 'utf-8'));
    expect(metadata.scene_id).toBe('scene_test');
    expect(metadata.shot_id).toBe('shot_1');
    expect(metadata.dialogue.speaker_id).toBe('SARAH');
  }, 30000); // 30 second timeout
});
