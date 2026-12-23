import { describe, test, expect, beforeEach, afterEach } from 'vitest';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import { directorExportPrompts } from '../src/commands/director-export-prompts';
import { directorImportManual } from '../src/commands/director-import-manual';
import { DirectorSequence } from '../src/schemas/director-sequence';
import { RenderManifest } from '../src/schemas/render-manifest';
import { exec } from 'node:child_process';
import { promisify } from 'node:util';

const execAsync = promisify(exec);

describe('director export-prompts and import-manual CLI commands', () => {
  let tmpDir: string;
  const movieId = 'test_director_movie_456';

  const mockSequence: DirectorSequence = {
    movie_id: movieId,
    metadata: {
      title: 'Director Test Film',
      global_style: 'Cinematic Noir',
    },
    characters: [
      {
        id: 'DETECTIVE',
        dna_prompt: 'Detective in vintage trenchcoat and fedora',
        voice_ref_wav: 'voices/detective.wav',
      },
    ],
    locations: [
      {
        id: 'OFFICE',
        location_prompt: 'Dimly lit detective office with rain on windows',
      },
    ],
    props: [
      {
        id: 'TYPEWRITER',
        prompt: 'Vintage mechanical typewriter',
      },
    ],
    scenes: [
      {
        scene_id: 'scene_01',
        location_id: 'OFFICE',
        synopsis: 'Detective waits for a client',
        shots: [
          {
            shot_id: 'shot_001',
            shot_type: 'MCU',
            camera_movement: 'static',
            visual_details: 'Detective sitting at desk smoking',
            subject: 'DETECTIVE',
            target_duration_seconds: 4.0,
            dialogue: {
              speaker_id: 'DETECTIVE',
              text: 'Rain never stops in this city.',
              emotion: 'somber',
            },
          },
          {
            shot_id: 'shot_002',
            shot_type: 'WS',
            camera_movement: 'dolly_in',
            visual_details: 'Camera pushes in across the desk',
            subject: 'DETECTIVE',
            target_duration_seconds: 5.0,
          },
        ],
      },
    ],
  };

  const mockManifest: RenderManifest = {
    movie_id: movieId,
    scene_id: 'scene_01',
    blend_file: 'blender/sets/office.blend',
    render_engine: 'EEVEE',
    resolution: [1920, 1080],
    shots: [
      {
        shot_id: 'shot_001',
        marker_name: 'F_01',
        marker_frame: 1,
        camera_name: 'Cam_01',
        beauty_path: 'shots/shot_001/beauty.png',
        depth_path: 'shots/shot_001/depth.png',
        metadata_path: 'shots/shot_001/metadata.json',
        id_pass_path: 'shots/shot_001/id_pass.png',
      },
      {
        shot_id: 'shot_002',
        marker_name: 'F_11',
        marker_frame: 11,
        camera_name: 'Cam_02',
        beauty_path: 'shots/shot_002/beauty.png',
        depth_path: 'shots/shot_002/depth.png',
        metadata_path: 'shots/shot_002/metadata.json',
        beauty_end_path: 'shots/shot_002/beauty_end.png',
        depth_end_path: 'shots/shot_002/depth_end.png',
        metadata_end_path: 'shots/shot_002/metadata_end.json',
      },
    ],
  };

  beforeEach(async () => {
    tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'director-test-'));
    const dirPath = path.join(tmpDir, movieId, 'director');
    await fs.mkdir(dirPath, { recursive: true });

    await fs.writeFile(
      path.join(dirPath, 'director_sequence.json'),
      JSON.stringify(mockSequence, null, 2),
      'utf-8'
    );
    await fs.writeFile(
      path.join(dirPath, 'render_manifest.json'),
      JSON.stringify(mockManifest, null, 2),
      'utf-8'
    );

    // Create dummy renders and metadata for shot_001
    const shot1Dir = path.join(dirPath, 'shots', 'shot_001');
    await fs.mkdir(shot1Dir, { recursive: true });
    await fs.writeFile(path.join(shot1Dir, 'beauty.png'), Buffer.from('beauty_001'));
    await fs.writeFile(path.join(shot1Dir, 'depth.png'), Buffer.from('depth_001'));
    await fs.writeFile(path.join(shot1Dir, 'id_pass.png'), Buffer.from('id_pass_001'));
    await fs.writeFile(
      path.join(shot1Dir, 'metadata.json'),
      JSON.stringify({
        characters_in_frame: [
          {
            character_id: 'DETECTIVE',
            mannequin_color: 'green',
            posture: 'seated',
            role_in_shot: 'subject, in focus',
          },
        ],
      }),
      'utf-8'
    );

    // Create dummy renders and metadata for shot_002 (moving shot)
    const shot2Dir = path.join(dirPath, 'shots', 'shot_002');
    await fs.mkdir(shot2Dir, { recursive: true });
    await fs.writeFile(path.join(shot2Dir, 'beauty.png'), Buffer.from('beauty_002'));
    await fs.writeFile(path.join(shot2Dir, 'depth.png'), Buffer.from('depth_002'));
    await fs.writeFile(path.join(shot2Dir, 'metadata.json'), JSON.stringify({}), 'utf-8');
    await fs.writeFile(path.join(shot2Dir, 'beauty_end.png'), Buffer.from('beauty_end_002'));
    await fs.writeFile(path.join(shot2Dir, 'depth_end.png'), Buffer.from('depth_end_002'));
    await fs.writeFile(path.join(shot2Dir, 'metadata_end.json'), JSON.stringify({}), 'utf-8');

    // Create character DNA sheet and prop reference in vault
    const charVaultDir = path.join(tmpDir, movieId, 'vault', 'characters', 'DETECTIVE');
    await fs.mkdir(charVaultDir, { recursive: true });
    await fs.writeFile(path.join(charVaultDir, 'dna_sheet.png'), Buffer.from('dna_sheet_data'));

    const propVaultDir = path.join(tmpDir, movieId, 'vault', 'props', 'TYPEWRITER');
    await fs.mkdir(propVaultDir, { recursive: true });
    await fs.writeFile(path.join(propVaultDir, 'reference.png'), Buffer.from('prop_ref_data'));
  });

  afterEach(async () => {
    await fs.rm(tmpDir, { recursive: true, force: true });
  });

  test('directorExportPrompts exports static shot prompt kit correctly', async () => {
    const exportedDirs = await directorExportPrompts({
      outputBaseDir: tmpDir,
      movieId: movieId,
      shot: '1',
      optimizePrompts: false,
    });

    expect(exportedDirs.length).toBe(1);
    const shotDir = exportedDirs[0];

    const imagePromptExists = await fs.access(path.join(shotDir, 'image_prompt.txt')).then(() => true).catch(() => false);
    const directImagePromptExists = await fs.access(path.join(shotDir, 'image_prompt_direct.txt')).then(() => true).catch(() => false);
    const step1PromptExists = await fs.access(path.join(shotDir, 'image_prompt_step_1_GREEN_DETECTIVE.txt')).then(() => true).catch(() => false);
    const videoPromptExists = await fs.access(path.join(shotDir, 'video_prompt.txt')).then(() => true).catch(() => false);
    const readmeExists = await fs.access(path.join(shotDir, 'README.md')).then(() => true).catch(() => false);
    const beautyExists = await fs.access(path.join(shotDir, 'beauty.png')).then(() => true).catch(() => false);
    const depthExists = await fs.access(path.join(shotDir, 'depth.png')).then(() => true).catch(() => false);
    const charRefExists = await fs.access(path.join(shotDir, 'character_DETECTIVE_dna_sheet.png')).then(() => true).catch(() => false);

    expect(imagePromptExists).toBe(false);
    expect(directImagePromptExists).toBe(false);
    expect(step1PromptExists).toBe(true);
    expect(videoPromptExists).toBe(true);
    expect(readmeExists).toBe(true);
    expect(beautyExists).toBe(true);
    expect(depthExists).toBe(true);
    expect(charRefExists).toBe(true);

    const step1Content = await fs.readFile(path.join(shotDir, 'image_prompt_step_1_GREEN_DETECTIVE.txt'), 'utf-8');
    expect(step1Content).toContain('GREEN');
    expect(step1Content).toContain('DETECTIVE');
    expect(step1Content).toContain('Maintain the camera depth of field from image_1 (determine which characters are blurred and maintain that in the generated image).');

    const videoPromptContent = await fs.readFile(path.join(shotDir, 'video_prompt.txt'), 'utf-8');
    expect(videoPromptContent).toContain('16x9');
    expect(videoPromptContent).toContain('Rain never stops in this city');

    const readmeContent = await fs.readFile(path.join(shotDir, 'README.md'), 'utf-8');
    expect(readmeContent).toContain('Director Pipeline Manual Generation Kit');
    expect(readmeContent).toContain('director import-manual');
    expect(readmeContent).toContain('--shot shot_001');
  });

  test('directorExportPrompts exports moving shot with start and end frames', async () => {
    const exportedDirs = await directorExportPrompts({
      outputBaseDir: tmpDir,
      movieId: movieId,
      shot: 'shot_002',
      optimizePrompts: false,
    });

    expect(exportedDirs.length).toBe(1);
    const shotDir = exportedDirs[0];

    const beautyEndExists = await fs.access(path.join(shotDir, 'beauty_end.png')).then(() => true).catch(() => false);
    const depthEndExists = await fs.access(path.join(shotDir, 'depth_end.png')).then(() => true).catch(() => false);
    const imagePromptEndExists = await fs.access(path.join(shotDir, 'image_prompt_end.txt')).then(() => true).catch(() => false);

    expect(beautyEndExists).toBe(true);
    expect(depthEndExists).toBe(true);
    expect(imagePromptEndExists).toBe(false);

    const readmeContent = await fs.readFile(path.join(shotDir, 'README.md'), 'utf-8');
    expect(readmeContent).toContain('--end-image');
  });

  test('directorImportManual ingests manual start and end images and updates manifest', async () => {
    const dummyStartImg = path.join(tmpDir, 'test_styled_start.png');
    const dummyEndImg = path.join(tmpDir, 'test_styled_end.png');

    await execAsync(`ffmpeg -y -f lavfi -i color=c=green:s=100x100:d=1 -frames:v 1 "${dummyStartImg}"`);
    await execAsync(`ffmpeg -y -f lavfi -i color=c=yellow:s=100x100:d=1 -frames:v 1 "${dummyEndImg}"`);

    const result = await directorImportManual({
      outputBaseDir: tmpDir,
      movieId: movieId,
      shot: 'shot_002',
      image: dummyStartImg,
      endImage: dummyEndImg,
      resume: true,
    });

    expect(result.importedImagePath).toBeDefined();
    expect(result.importedEndImagePath).toBeDefined();
    expect(result.assembledShotPath).toBeDefined();

    const manifestRaw = await fs.readFile(result.renderManifestPath, 'utf-8');
    const manifest: RenderManifest = JSON.parse(manifestRaw);
    const shot2 = manifest.shots.find(s => s.shot_id === 'shot_002')!;

    expect(shot2.styled_path).toBe('shots/shot_002/styled_base.png');
    expect(shot2.styled_end_path).toBe('shots/shot_002/styled_end.png');
    expect(shot2.assembled_path).toBe('shots/shot_002/storyboard_shot.mp4');
  });

  test('directorImportManual ingests manual video and updates manifest', async () => {
    const dummyVid = path.join(tmpDir, 'test_video.mp4');
    await execAsync(`ffmpeg -y -f lavfi -i color=c=blue:s=100x100:d=2 -c:v libx264 -pix_fmt yuv420p "${dummyVid}"`);

    const result = await directorImportManual({
      outputBaseDir: tmpDir,
      movieId: movieId,
      shot: '1',
      video: dummyVid,
      resume: true,
      skipAmbient: true,
    });

    expect(result.importedVideoPath).toBeDefined();
    expect(result.assembledShotPath).toBeDefined();

    const manifestRaw = await fs.readFile(result.renderManifestPath, 'utf-8');
    const manifest: RenderManifest = JSON.parse(manifestRaw);
    const shot1 = manifest.shots.find(s => s.shot_id === 'shot_001')!;

    expect(shot1.video_path).toBe('shots/shot_001/video.mp4');
    expect(shot1.assembled_path).toBe('shots/shot_001/final_shot.mp4');
  });
});
