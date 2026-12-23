import { describe, it, expect, beforeAll } from 'vitest';
import { execa } from 'execa';
import fs from 'fs';
import path from 'path';

const BLENDER_PATH = '/home/leon/blender-5.2.0-linux-x64/blender';
const ARCHETYPE_GEN_SCRIPT = 'blender/archetype_generator.py';
const OUTPUT_DIR = 'output/restaurant_2p_table_test';

describe('Archetype Generator', () => {
  beforeAll(() => {
    if (fs.existsSync(OUTPUT_DIR)) {
      fs.rmSync(OUTPUT_DIR, { recursive: true });
    }
  });

  it('should generate a seed archetype directory with expected files', async () => {
    const { stdout, stderr } = await execa(BLENDER_PATH, [
      '--background',
      '--factory-startup',
      '--python', ARCHETYPE_GEN_SCRIPT,
      '--',
      '--archetype-id', 'restaurant_2p_table',
      '--props-lib', 'blender/props_library.blend',
      '--out', OUTPUT_DIR
    ]);

    console.log(stdout);
    if (stderr) console.error(stderr);

    expect(fs.existsSync(OUTPUT_DIR)).toBe(true);
    expect(fs.existsSync(path.join(OUTPUT_DIR, 'scene.blend'))).toBe(true);
    const sourcePyPath = path.join(OUTPUT_DIR, 'source.py');
    expect(fs.existsSync(sourcePyPath)).toBe(true);
    expect(fs.existsSync(path.join(OUTPUT_DIR, 'template.json'))).toBe(true);

    const sourcePyContent = fs.readFileSync(sourcePyPath, 'utf-8');
    const generatorContent = fs.readFileSync(ARCHETYPE_GEN_SCRIPT, 'utf-8');

    // Verify standalone script
    expect(sourcePyContent).not.toBe(generatorContent);
    expect(sourcePyContent).toMatch(/bpy\.data\.objects\.remove/); // New clearing logic
    expect(sourcePyContent).not.toContain('bpy.ops.wm.read_homefile'); // Should NOT reset IDE
    expect(sourcePyContent).toContain('bpy.context.active_object'); // Robust access
    expect(sourcePyContent).not.toContain('import shutil');
    expect(sourcePyContent).not.toContain('sys.path.insert');
    expect(sourcePyContent).toContain('restaurant_2p_table');

    // Verify asset spawning logic is present in source.py
    expect(sourcePyContent).toContain('def append_asset');
    expect(sourcePyContent).toContain('character_seated_at_table');

    const templateJson = JSON.parse(fs.readFileSync(path.join(OUTPUT_DIR, 'template.json'), 'utf-8'));
    expect(templateJson.archetype_id).toBe('restaurant_2p_table');
    expect(templateJson.slots.actors.length).toBe(2);
    expect(templateJson.slots.actors[0].asset_id).toBe('character_seated_at_table');
    expect(templateJson.slots.hero_props.length).toBe(5);
    expect(templateJson.slots.fixed_props.length).toBeGreaterThan(0);
  });
});
