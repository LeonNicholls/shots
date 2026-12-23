import { describe, test, expect, beforeEach, afterEach } from 'vitest';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import { exportPrompts } from '../src/commands/export-prompts';
import { importManual } from '../src/commands/import-manual';
import { MovieSequence } from '../src/schemas/movie-document';
import { VideoType } from '../src/types/video-type';
import { exec } from 'node:child_process';
import { promisify } from 'node:util';

const execAsync = promisify(exec);

describe('export-prompts and import-manual CLI commands', () => {
  let tmpDir: string;
  const movieId = 'test_movie_123';

  const mockSequence: MovieSequence = {
    movie_id: movieId,
    metadata: {
      title: 'Test Movie Title',
      global_style: 'Dark Noir'
    },
    characters: [
      { id: 'HERO', dna_prompt: 'Detective with a coat', voice_ref_wav: 'voices/hero.wav' }
    ],
    scenes: [
      {
        scene_id: 'scene_01',
        location_id: 'office',
        shots: [
          {
            shot_id: 'shot_01',
            visual_details: 'Hero sitting at a wooden desk',
            camera: {
              shot_type: 'Medium Close-up',
              focal_length_mm: 50,
              aperture: 'f/1.8',
              camera_movement: 'Static',
              angle: 'Eye Level'
            },
            blocking_anchor: 'desk',
            target_duration_seconds: 5
          }
        ]
      }
    ]
  };

  beforeEach(async () => {
    tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-test-'));
    const movieDir = path.join(tmpDir, movieId);
    await fs.mkdir(movieDir, { recursive: true });
    await fs.writeFile(
      path.join(movieDir, 'movie_sequence.json'),
      JSON.stringify(mockSequence, null, 2),
      'utf-8'
    );
  });

  afterEach(async () => {
    await fs.rm(tmpDir, { recursive: true, force: true });
  });

  test('exportPrompts exports prompt kit files correctly', async () => {
    const exportedDirs = await exportPrompts({
      outputBaseDir: tmpDir,
      movieId: movieId,
      scene: '1',
      shot: '1'
    });

    expect(exportedDirs.length).toBe(1);
    const shotDir = exportedDirs[0];

    const imagePromptExists = await fs.access(path.join(shotDir, 'image_prompt.txt')).then(() => true).catch(() => false);
    const videoPromptExists = await fs.access(path.join(shotDir, 'video_prompt.txt')).then(() => true).catch(() => false);
    const readmeExists = await fs.access(path.join(shotDir, 'README.md')).then(() => true).catch(() => false);

    expect(imagePromptExists).toBe(true);
    expect(videoPromptExists).toBe(true);
    expect(readmeExists).toBe(true);

    const videoPromptContent = await fs.readFile(path.join(shotDir, 'video_prompt.txt'), 'utf-8');
    expect(videoPromptContent).toContain('16x9');

    const readmeContent = await fs.readFile(path.join(shotDir, 'README.md'), 'utf-8');
    expect(readmeContent).toContain('Gemini App Manual Generation Kit');
    expect(readmeContent).toContain('--movie-id test_movie_123');
    expect(readmeContent).toContain('(16:9)');
  });

  test('exportPrompts exports 9:16 prompts for micro-drama videoType', async () => {
    const exportedDirs = await exportPrompts({
      outputBaseDir: tmpDir,
      movieId: movieId,
      scene: '1',
      shot: '1',
      videoType: VideoType.MICRO_DRAMA
    });

    expect(exportedDirs.length).toBe(1);
    const shotDir = exportedDirs[0];

    const videoPromptContent = await fs.readFile(path.join(shotDir, 'video_prompt.txt'), 'utf-8');
    expect(videoPromptContent).toContain('9x16');

    const readmeContent = await fs.readFile(path.join(shotDir, 'README.md'), 'utf-8');
    expect(readmeContent).toContain('(9:16)');
  });

  test('importManual ingests manual image and video and updates movie_sequence.json', async () => {
    // Create dummy image and video files to import
    const dummyImgPath = path.join(tmpDir, 'test_input.png');
    const dummyVidPath = path.join(tmpDir, 'test_input.mp4');
    await fs.writeFile(dummyImgPath, Buffer.from('dummy image content'));
    await fs.writeFile(dummyVidPath, Buffer.from('dummy video content'));

    const result = await importManual({
      outputBaseDir: tmpDir,
      movieId: movieId,
      scene: '1',
      shot: '1',
      image: dummyImgPath,
      video: dummyVidPath
    });

    expect(result.importedImagePath).toBeDefined();
    expect(result.importedVideoPath).toBeDefined();

    // Verify sequence updated
    const updatedSeqRaw = await fs.readFile(result.movieSequencePath, 'utf-8');
    const updatedSeq: MovieSequence = JSON.parse(updatedSeqRaw);
    const updatedShot = updatedSeq.scenes[0].shots[0];

    expect(updatedShot.base_frame_path).toContain('base_frame.png');
    expect(updatedShot.raw_video_path).toContain('manual_');
    expect(updatedShot.generation?.model).toBe('manual-gemini-app');
  });

  test('importManual ingests start and end frame images and updates movie_sequence.json', async () => {
    const dummyStartImgPath = path.join(tmpDir, 'test_start.png');
    const dummyEndImgPath = path.join(tmpDir, 'test_end.png');

    await execAsync(`ffmpeg -y -f lavfi -i color=c=red:s=100x100:d=1 -frames:v 1 "${dummyStartImgPath}"`);
    await execAsync(`ffmpeg -y -f lavfi -i color=c=blue:s=100x100:d=1 -frames:v 1 "${dummyEndImgPath}"`);

    const result = await importManual({
      outputBaseDir: tmpDir,
      movieId: movieId,
      scene: '1',
      shot: '1',
      image: dummyStartImgPath,
      endImage: dummyEndImgPath,
      resume: true
    });

    expect(result.importedImagePath).toBeDefined();

    const updatedSeqRaw = await fs.readFile(result.movieSequencePath, 'utf-8');
    const updatedSeq: MovieSequence = JSON.parse(updatedSeqRaw);
    const updatedShot = updatedSeq.scenes[0].shots[0];

    expect(updatedShot.base_frame_path).toContain('base_frame.png');
    expect(updatedShot.end_frame_path).toContain('end_frame.png');
    expect(result.assembledShotPath).toBeDefined();
  }, 15000);
});
