import { describe, it, expect, vi, beforeEach } from 'vitest';
import { DirectorSequenceSchema } from '../src/schemas/director-sequence';
import { RenderManifestSchema } from '../src/schemas/render-manifest';
import fs from 'node:fs/promises';
import fsSync from 'node:fs';

vi.mock('node:fs/promises');
vi.mock('node:fs', async () => {
  const actual = await vi.importActual<typeof import('node:fs')>('node:fs');
  const existsSync = vi.fn();
  const statSync = vi.fn(() => ({ mtimeMs: 1000, size: 100 }));
  const mkdirSync = vi.fn();
  const readFileSync = vi.fn((p: any, enc?: any) => {
    if (String(p).endsWith('audio_control_tags.json')) {
      return actual.readFileSync(p, enc || 'utf-8');
    }
    return '';
  });
  const writeFileSync = vi.fn();
  const appendFileSync = vi.fn();
  const copyFileSync = vi.fn();
  return {
    default: { existsSync, statSync, mkdirSync, readFileSync, writeFileSync, appendFileSync, copyFileSync },
    existsSync,
    statSync,
    mkdirSync,
    readFileSync,
    writeFileSync,
    appendFileSync,
    copyFileSync,
  };
});
vi.mock('node:child_process', () => ({
  exec: vi.fn((cmd, cb) => {
    if (cb) cb(null, { stdout: '', stderr: '' });
  }),
}));
vi.mock('execa', () => ({
  execa: vi.fn().mockResolvedValue({ stdout: '', stderr: '' }),
}));

describe('Director Workflow Schemas', () => {
  it('should validate a valid minimal DirectorSequence JSON', () => {
    const sampleSequence = {
      movie_id: 'test-movie-123',
      metadata: {
        title: 'Test Movie',
        global_style: 'Cinematic Neo-Noir',
      },
      characters: [
        {
          id: 'LIEUTENANT',
          dna_prompt: 'Rumpled tan trench coat',
          voice_ref_wav: 'voices/columbo.wav',
        },
      ],
      locations: [
        {
          id: 'INT. APARTMENT LOFT - NIGHT',
          location_prompt: 'Luxurious industrial apartment loft',
        },
      ],
      props: [
        {
          id: 'CRYSTAL_DECANTER',
          prompt: 'Heavy lead crystal decanter',
        },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. APARTMENT LOFT - NIGHT',
          synopsis: 'Detective questions suspect.',
          beats: [
            {
              beat_id: 'beat_1',
              description: 'Detective steps into room.',
            },
          ],
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'beat_1',
              shot_type: 'WS',
              camera_movement: 'slow_dolly_in',
              visual_details: 'Lieutenant pacing towards sofa.',
              dramatic_intent: 'Establish spatial tension.',
              subject: 'LIEUTENANT',
              dialogue: {
                speaker_id: 'LIEUTENANT',
                text: 'Pardon me, Doctor.',
                emotion: 'humble',
              },
              target_duration_seconds: 4.5,
              director_priority: 'must',
            },
          ],
        },
      ],
    };

    const parsed = DirectorSequenceSchema.parse(sampleSequence);
    expect(parsed.movie_id).toBe('test-movie-123');
    expect(parsed.scenes[0].shots[0].shot_id).toBe('shot_001');
    expect(parsed.scenes[0].shots[0].dialogue?.speaker_id).toBe('LIEUTENANT');
  });

  it('should validate a valid RenderManifest JSON', () => {
    const sampleManifest = {
      movie_id: 'test-movie-123',
      scene_id: 'scene_01',
      blend_file: 'blender/sets/apartment_loft.blend',
      render_engine: 'EEVEE',
      resolution: [1920, 1080],
      location_ref_path: 'location_ref.png',
      shots: [
        {
          shot_id: 'shot_001',
          marker_name: 'F_01',
          marker_frame: 1,
          camera_name: 'Camera',
          beauty_path: 'shots/shot_001/beauty.png',
          depth_path: 'shots/shot_001/depth.png',
          metadata_path: 'shots/shot_001/metadata.json',
        },
      ],
    };

    const parsed = RenderManifestSchema.parse(sampleManifest);
    expect(parsed.movie_id).toBe('test-movie-123');
    expect(parsed.shots[0].marker_frame).toBe(1);
    expect(parsed.shots[0].camera_name).toBe('Camera');
  });

  it('should validate a RenderManifest JSON containing null values from static shots', () => {
    const sampleManifestWithNulls = {
      movie_id: 'test-movie-123',
      scene_id: 'scene_01',
      blend_file: 'blender/sets/apartment_loft.blend',
      render_engine: 'EEVEE',
      resolution: [1920, 1080],
      location_ref_path: null,
      shots: [
        {
          shot_id: 'shot_001',
          marker_name: 'F_01',
          marker_frame: 1,
          end_frame: null,
          camera_name: 'Camera',
          beauty_path: 'shots/shot_001/beauty.png',
          depth_path: 'shots/shot_001/depth.png',
          metadata_path: 'shots/shot_001/metadata.json',
          beauty_end_path: null,
          depth_end_path: null,
          metadata_end_path: null,
          id_pass_path: null,
          id_pass_end_path: null,
        },
      ],
    };

    const parsed = RenderManifestSchema.parse(sampleManifestWithNulls);
    expect(parsed.movie_id).toBe('test-movie-123');
    expect(parsed.shots[0].end_frame).toBeNull();
    expect(parsed.shots[0].beauty_end_path).toBeNull();
  });
});

describe('DirectorOrchestrator Media Optimization for Static Shots', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('should only use the first frame for static shots in storyboard assembly', async () => {
    const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
    const { ShotAssembler } = await import('../src/utils/shot-assembler');

    const mockLLM = {
      apiKey: 'test-key',
      generateText: vi.fn(),
      generateObject: vi.fn(),
    };

    const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, undefined, {
      outputDir: '/tmp/test_director_static',
      movieId: 'movie-static-test',
    });

    const assembleSpy = vi.spyOn((orchestrator as any).shotAssembler, 'assembleStoryboardShot')
      .mockResolvedValue('/tmp/test_director_static/movie-static-test/director/shots/shot_001/storyboard_shot.mp4');

    const mockSequence = {
      movie_id: 'movie-static-test',
      metadata: { title: 'Test', global_style: 'Noir' },
      characters: [],
      locations: [],
      props: [],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'LOC_1',
          synopsis: 'Test scene',
          shots: [
            {
              shot_id: 'shot_001',
              camera_movement: 'static',
              target_duration_seconds: 3.0,
            },
            {
              shot_id: 'shot_002',
              camera_movement: 'dolly_in',
              target_duration_seconds: 4.0,
            },
          ],
        },
      ],
    };

    const mockManifest = {
      movie_id: 'movie-static-test',
      scene_id: 'scene_01',
      blend_file: 'test.blend',
      shots: [
        {
          shot_id: 'shot_001',
          marker_name: 'F_01',
          marker_frame: 1,
          camera_name: 'Camera1',
          beauty_path: 'shots/shot_001/beauty.png',
          depth_path: 'shots/shot_001/depth.png',
          metadata_path: 'shots/shot_001/metadata.json',
          beauty_end_path: 'shots/shot_001/beauty_end.png', // Even if manifest had an end path, static shot must ignore it
        },
        {
          shot_id: 'shot_002',
          marker_name: 'F_11',
          marker_frame: 11,
          camera_name: 'Camera2',
          beauty_path: 'shots/shot_002/beauty.png',
          depth_path: 'shots/shot_002/depth.png',
          metadata_path: 'shots/shot_002/metadata.json',
          beauty_end_path: 'shots/shot_002/beauty_end.png',
        },
      ],
    };

    // Mock fs methods
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    await orchestrator.generateStoryboard(mockSequence as any, mockManifest as any);

    expect(assembleSpy).toHaveBeenCalledTimes(2);
    // shot_001 (static) -> endFramePath must be undefined (no transition)
    expect(assembleSpy.mock.calls[0][1].endFramePath).toBeUndefined();
    // shot_002 (dolly_in) -> endFramePath must be defined
    expect(assembleSpy.mock.calls[1][1].endFramePath).toBeDefined();
  });

  it('should only style start frame for static shots in generateStyle', async () => {
    const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
    const { MannequinEditor } = await import('../src/pipeline/mannequin-editor');

    const mockLLM = {
      apiKey: 'test-key',
      generateText: vi.fn(),
      generateObject: vi.fn(),
    };
    const mockImageProvider = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from('styled')),
      editMannequin: vi.fn().mockResolvedValue(Buffer.from('edited')),
    };

    const orchestrator = new DirectorOrchestrator(mockLLM as any, mockImageProvider as any, undefined, undefined, {
      outputDir: '/tmp/test_director_static',
      movieId: 'movie-static-style',
    });

    const editSpy = vi.spyOn(MannequinEditor.prototype, 'editShot')
      .mockResolvedValue(Buffer.from('styled_image'));

    const mockSequence = {
      movie_id: 'movie-static-style',
      metadata: { title: 'Test', global_style: 'Noir' },
      characters: [],
      locations: [],
      props: [],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'LOC_1',
          synopsis: 'Test scene',
          shots: [
            {
              shot_id: 'shot_001',
              camera_movement: 'static',
              target_duration_seconds: 3.0,
            },
          ],
        },
      ],
    };

    const mockManifest = {
      movie_id: 'movie-static-style',
      scene_id: 'scene_01',
      blend_file: 'test.blend',
      shots: [
        {
          shot_id: 'shot_001',
          marker_name: 'F_01',
          marker_frame: 1,
          camera_name: 'Camera1',
          beauty_path: 'shots/shot_001/beauty.png',
          depth_path: 'shots/shot_001/depth.png',
          metadata_path: 'shots/shot_001/metadata.json',
          beauty_end_path: 'shots/shot_001/beauty_end.png',
        },
      ],
    };

    (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_beauty'));
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    await orchestrator.generateStyle(mockSequence as any, mockManifest as any);

    // Only start frame was styled, end frame was skipped
    expect(editSpy).toHaveBeenCalledTimes(1);
    expect(mockManifest.shots[0].styled_end_path).toBeUndefined();
  });

  it('should upscale styled images when upscale option is provided in generateStyle', async () => {
    const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
    const { MannequinEditor } = await import('../src/pipeline/mannequin-editor');
    const { ComfyImageProvider } = await import('../src/pipeline/providers/comfy-image-provider');

    const mockLLM = {
      apiKey: 'test-key',
      generateText: vi.fn(),
      generateObject: vi.fn(),
    };
    const mockImageProvider = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from('styled')),
      editMannequin: vi.fn().mockResolvedValue(Buffer.from('edited')),
    };

    const orchestrator = new DirectorOrchestrator(mockLLM as any, mockImageProvider as any, undefined, undefined, {
      outputDir: '/tmp/test_director_upscale',
      movieId: 'movie-upscale-style',
      upscale: 2,
    });

    vi.spyOn(MannequinEditor.prototype, 'editShot')
      .mockResolvedValue(Buffer.from('styled_image_1k'));

    const upscaleSpy = vi.spyOn(ComfyImageProvider.prototype, 'upscaleImage')
      .mockResolvedValue(Buffer.from('upscaled_image_2k'));

    const mockSequence = {
      movie_id: 'movie-upscale-style',
      metadata: { title: 'Test', global_style: 'Noir' },
      characters: [],
      locations: [],
      props: [],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'LOC_1',
          synopsis: 'Test scene',
          shots: [
            {
              shot_id: 'shot_001',
              camera_movement: 'static',
              target_duration_seconds: 3.0,
            },
          ],
        },
      ],
    };

    const mockManifest = {
      movie_id: 'movie-upscale-style',
      scene_id: 'scene_01',
      blend_file: 'test.blend',
      shots: [
        {
          shot_id: 'shot_001',
          marker_name: 'F_01',
          marker_frame: 1,
          camera_name: 'Camera1',
          beauty_path: 'shots/shot_001/beauty.png',
          depth_path: 'shots/shot_001/depth.png',
          metadata_path: 'shots/shot_001/metadata.json',
        },
      ],
    };

    (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_beauty'));
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    await orchestrator.generateStyle(mockSequence as any, mockManifest as any);

    expect(upscaleSpy).toHaveBeenCalledWith(Buffer.from('styled_image_1k'), 2);
    expect(fs.writeFile).toHaveBeenCalledWith(
      expect.stringContaining('styled_base.png'),
      Buffer.from('upscaled_image_2k')
    );
  });

  it('should only use start frame for static shots in generateMotion', async () => {
    const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');

    const mockLLM = {
      apiKey: 'test-key',
      generateText: vi.fn().mockResolvedValue('optimized motion prompt'),
      generateObject: vi.fn(),
    };
    const mockVideoProvider = {
      generateVideo: vi.fn().mockResolvedValue('/tmp/video.mp4'),
    };

    const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, mockVideoProvider as any, {
      outputDir: '/tmp/test_director_static',
      movieId: 'movie-static-motion',
    });

    const mockSequence = {
      movie_id: 'movie-static-motion',
      metadata: { title: 'Test', global_style: 'Noir' },
      characters: [],
      locations: [],
      props: [],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'LOC_1',
          synopsis: 'Test scene',
          shots: [
            {
              shot_id: 'shot_001',
              camera_movement: 'static',
              target_duration_seconds: 3.0,
            },
          ],
        },
      ],
    };

    const mockManifest = {
      movie_id: 'movie-static-motion',
      scene_id: 'scene_01',
      blend_file: 'test.blend',
      shots: [
        {
          shot_id: 'shot_001',
          marker_name: 'F_01',
          marker_frame: 1,
          camera_name: 'Camera1',
          beauty_path: 'shots/shot_001/beauty.png',
          depth_path: 'shots/shot_001/depth.png',
          metadata_path: 'shots/shot_001/metadata.json',
          styled_path: 'shots/shot_001/styled_base.png',
          styled_end_path: 'shots/shot_001/styled_end.png', // Should be ignored because shot is static
        },
      ],
    };

    (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_styled'));
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    const shotAssemblerSpy = vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot')
      .mockResolvedValue('/tmp/assembled.mp4');

    await orchestrator.generateMotion(mockSequence as any, mockManifest as any);

    expect(mockVideoProvider.generateVideo).toHaveBeenCalledTimes(1);
    const videoCallArgs = mockVideoProvider.generateVideo.mock.calls[0];
    // lastFrame should be undefined for static shots
    expect(videoCallArgs[2].lastFrame).toBeUndefined();
  });
});

describe('DirectorShotlistGenerator Character Postures', () => {
  it('should support character_postures in DirectorShotSchema', () => {
    const shotWithPostures = {
      shot_id: 'shot_001',
      shot_type: 'MCU',
      visual_details: 'Dr. Valentine seated in armchair.',
      character_postures: {
        DR_VALENTINE: 'seated',
        LIEUTENANT: 'standing',
      },
    };

    const parsed = DirectorSequenceSchema.shape.scenes.element.shape.shots.element.parse(shotWithPostures);
    expect(parsed.character_postures).toEqual({
        DR_VALENTINE: 'seated',
        LIEUTENANT: 'standing',
    });
  });

  it('should include POSTURE & STANCE PROTECTION in buildDirectorVideoPrompt when character_postures is defined', async () => {
    const { buildDirectorVideoPrompt } = await import('../src/pipeline/director-orchestrator');

    const shot = {
      shot_id: 'shot_001',
      shot_type: 'OTS',
      camera_movement: 'static',
      visual_details: 'OTS shot behind Lieutenant framing Valentine',
      target_duration_seconds: 3.0,
      character_postures: {
        DR_VALENTINE: 'seated',
        LIEUTENANT: 'standing',
      },
    };

    const scene = {
      scene_id: 'scene_01',
      location_id: 'APARTMENT',
      synopsis: 'Investigation',
      shots: [shot],
    };

    const sequence = {
      movie_id: 'movie_posture_test',
      metadata: { title: 'Test' },
      characters: [
        { id: 'DR_VALENTINE', dna_prompt: 'Sharp jawline' },
        { id: 'LIEUTENANT', dna_prompt: 'Trench coat' },
      ],
      scenes: [scene],
    };

    const prompt = buildDirectorVideoPrompt(shot as any, scene as any, sequence as any);
    expect(prompt).toContain('[POSTURE & STANCE PROTECTION]');
    expect(prompt).toContain('DR_VALENTINE: Seated in chair/seat. MUST REMAIN SEATED throughout the entire shot without standing up.');
    expect(prompt).toContain('LIEUTENANT: Standing. Maintains this stance throughout the shot.');
    expect(prompt).toContain('STRICT REQUIREMENT: Character postures from the reference frame must be preserved.');
  });

  it('should filter CAST_FIXED and POSTURE & STANCE PROTECTION strictly by charactersInFrame', async () => {
    const { buildDirectorVideoPrompt } = await import('../src/pipeline/director-orchestrator');

    const shot = {
      shot_id: 'shot_001',
      shot_type: 'OTS',
      camera_movement: 'static',
      visual_details: 'OTS shot behind Lieutenant framing Valentine',
      target_duration_seconds: 3.0,
      character_postures: {
        DR_VALENTINE: 'seated',
        LIEUTENANT: 'standing',
        CHLOE: 'standing',
      },
    };

    const scene = {
      scene_id: 'scene_01',
      location_id: 'APARTMENT',
      synopsis: 'Investigation',
      shots: [shot],
    };

    const sequence = {
      movie_id: 'movie_posture_test',
      metadata: { title: 'Test' },
      characters: [
        { id: 'DR_VALENTINE', dna_prompt: 'Sharp jawline' },
        { id: 'LIEUTENANT', dna_prompt: 'Trench coat' },
        { id: 'CHLOE', dna_prompt: 'Wide fearful eyes' },
      ],
      scenes: [scene],
    };

    // Only DR_VALENTINE and LIEUTENANT are in frame; CHLOE is off-screen
    const prompt = buildDirectorVideoPrompt(shot as any, scene as any, sequence as any, {
      charactersInFrame: [
        { character_id: 'DR_VALENTINE' },
        { character_id: 'LIEUTENANT' },
      ],
    });

    expect(prompt).toContain('- DR_VALENTINE:');
    expect(prompt).toContain('- LIEUTENANT:');
    expect(prompt).not.toContain('CHLOE');
    expect(prompt).toContain('DR_VALENTINE: Seated in chair/seat. MUST REMAIN SEATED throughout the entire shot without standing up.');
    expect(prompt).toContain('LIEUTENANT: Standing. Maintains this stance throughout the shot.');
    expect(prompt).not.toContain('CHLOE: Standing');
  });

  it('should output 0 HUMANS IN FRAME when charactersInFrame is empty', async () => {
    const { buildDirectorVideoPrompt } = await import('../src/pipeline/director-orchestrator');

    const shot = {
      shot_id: 'shot_006',
      shot_type: 'INSERT',
      camera_movement: 'static',
      visual_details: 'Close-up of packed luggage on the floor',
      target_duration_seconds: 3.0,
      character_postures: {
        DR_VALENTINE: 'seated',
        LIEUTENANT: 'standing',
      },
    };

    const scene = {
      scene_id: 'scene_01',
      location_id: 'APARTMENT',
      synopsis: 'Investigation',
      shots: [shot],
    };

    const sequence = {
      movie_id: 'movie_posture_test',
      metadata: { title: 'Test' },
      characters: [
        { id: 'DR_VALENTINE', dna_prompt: 'Sharp jawline' },
        { id: 'LIEUTENANT', dna_prompt: 'Trench coat' },
      ],
      scenes: [scene],
    };

    const prompt = buildDirectorVideoPrompt(shot as any, scene as any, sequence as any, {
      charactersInFrame: [],
    });

    expect(prompt).toContain('[CHARACTER INVENTORY: 0 HUMANS IN FRAME]');
    expect(prompt).not.toContain('[CAST_FIXED]');
    expect(prompt).not.toContain('[POSTURE & STANCE PROTECTION]');
    expect(prompt).not.toContain('DR_VALENTINE');
    expect(prompt).not.toContain('LIEUTENANT');
  });

  it('should format [AUDIO & ON-SCREEN SPEECH] when speaker is in frame', async () => {
    const { buildDirectorVideoPrompt } = await import('../src/pipeline/director-orchestrator');

    const shot = {
      shot_id: 'shot_020',
      shot_type: 'MCU',
      camera_movement: 'static',
      visual_details: 'Lieutenant turns to face the camera',
      target_duration_seconds: 4.5,
      dialogue: {
        speaker_id: 'LIEUTENANT',
        text: 'Oh... Doctor. Just one more thing.',
      },
    };

    const scene = { scene_id: 'scene_01', location_id: 'APARTMENT', synopsis: 'Scene', shots: [shot] };
    const sequence = {
      movie_id: 'movie_speech_test',
      metadata: { title: 'Test' },
      characters: [{ id: 'LIEUTENANT', dna_prompt: 'Trench coat' }],
      scenes: [scene],
    };

    const prompt = buildDirectorVideoPrompt(shot as any, scene as any, sequence as any, {
      charactersInFrame: [{ character_id: 'LIEUTENANT' }],
    });

    expect(prompt).toContain('[AUDIO & ON-SCREEN SPEECH]');
    expect(prompt).toContain('The on-screen character LIEUTENANT is the SOLE active speaker on-camera');
    expect(prompt).toContain('speaking directly with visible, natural mouth, lip, and jaw movement');
    expect(prompt).toContain('STRICT REQUIREMENT: LIEUTENANT must visibly articulate the words on-camera with natural mouth movement and living eye catch-lights.');
  });

  it('should format [AUDIO & OFF-SCREEN DIALOGUE] when speaker is off screen', async () => {
    const { buildDirectorVideoPrompt } = await import('../src/pipeline/director-orchestrator');

    const shot = {
      shot_id: 'shot_021',
      shot_type: 'CU',
      camera_movement: 'static',
      visual_details: 'Reaction of Dr. Valentine',
      target_duration_seconds: 3.0,
      dialogue: {
        speaker_id: 'LIEUTENANT',
        text: 'Just one more thing.',
      },
    };

    const scene = { scene_id: 'scene_01', location_id: 'APARTMENT', synopsis: 'Scene', shots: [shot] };
    const sequence = {
      movie_id: 'movie_speech_test',
      metadata: { title: 'Test' },
      characters: [
        { id: 'DR_VALENTINE', dna_prompt: 'Sharp jawline' },
        { id: 'LIEUTENANT', dna_prompt: 'Trench coat' },
      ],
      scenes: [scene],
    };

    // Only DR_VALENTINE is in frame; LIEUTENANT is off-screen (VO handled outside video model)
    const prompt = buildDirectorVideoPrompt(shot as any, scene as any, sequence as any, {
      charactersInFrame: [{ character_id: 'DR_VALENTINE' }],
    });

    expect(prompt).toContain('SILENT LISTENER LOCK: DR_VALENTINE listens silently with mouth, jaw, and lips completely closed');
    expect(prompt).not.toContain('Just one more thing.');
    expect(prompt).toContain('No dialogue. There is no spoken audio in this shot. Ambient room tone only.');
  });
});

describe('DirectorOrchestrator Location Reference Continuity', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('should apply realism refinement to location_ref.png and use it as continuity reference across shots', async () => {
    const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
    const { MannequinEditor } = await import('../src/pipeline/mannequin-editor');

    const mockLLM = {
      apiKey: 'test-key',
      generateText: vi.fn(),
      generateObject: vi.fn(),
    };
    const mockImageProvider = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from('styled')),
      editMannequin: vi.fn().mockResolvedValue(Buffer.from('edited')),
    };

    const orchestrator = new DirectorOrchestrator(mockLLM as any, mockImageProvider as any, undefined, undefined, {
      outputDir: '/tmp/test_director_loc_ref',
      movieId: 'movie-loc-ref-test',
    });

    const refineSpy = vi.spyOn(MannequinEditor.prototype, 'refineRealism')
      .mockResolvedValue(Buffer.from('realistic_location_ref_buf'));
    const editSpy = vi.spyOn(MannequinEditor.prototype, 'editShot')
      .mockResolvedValue(Buffer.from('styled_shot_buf'));

    const mockSequence = {
      movie_id: 'movie-loc-ref-test',
      metadata: { title: 'Test', global_style: 'Noir' },
      characters: [],
      locations: [],
      props: [],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'LOC_1',
          synopsis: 'Test scene',
          shots: [
            {
              shot_id: 'shot_001',
              camera_movement: 'static',
              target_duration_seconds: 3.0,
            },
            {
              shot_id: 'shot_002',
              camera_movement: 'static',
              target_duration_seconds: 3.0,
            },
          ],
        },
      ],
    };

    const mockManifest: any = {
      movie_id: 'movie-loc-ref-test',
      scene_id: 'scene_01',
      blend_file: 'test.blend',
      location_ref_path: 'location_ref.png',
      shots: [
        {
          shot_id: 'shot_001',
          marker_name: 'F_01',
          marker_frame: 1,
          camera_name: 'Camera1',
          beauty_path: 'shots/shot_001/beauty.png',
          depth_path: 'shots/shot_001/depth.png',
          metadata_path: 'shots/shot_001/metadata.json',
        },
        {
          shot_id: 'shot_002',
          marker_name: 'F_11',
          marker_frame: 11,
          camera_name: 'Camera2',
          beauty_path: 'shots/shot_002/beauty.png',
          depth_path: 'shots/shot_002/depth.png',
          metadata_path: 'shots/shot_002/metadata.json',
        },
      ],
    };

    (fs.readFile as any).mockImplementation((filePath: string) => {
      if (String(filePath).endsWith('location_ref_realistic.png')) {
        return Promise.reject(new Error('ENOENT: no such file'));
      }
      if (String(filePath).endsWith('location_ref.png')) {
        return Promise.resolve(Buffer.from('raw_location_ref'));
      }
      return Promise.resolve(Buffer.from('dummy_beauty'));
    });
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    await orchestrator.generateStyle(mockSequence as any, mockManifest as any);

    // 1. Verify refineRealism was called on location_ref.png
    expect(refineSpy).toHaveBeenCalledWith(
      Buffer.from('raw_location_ref'),
      expect.objectContaining({ aspectRatio: '16:9' }),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({ scene_id: 'scene_01' })
    );

    // 2. Verify manifest has location_ref_realistic_path updated
    expect(mockManifest.location_ref_realistic_path).toBe('location_ref_realistic.png');

    // 3. Verify editShot was called for both shots with continuityReference = realistic location ref
    expect(editSpy).toHaveBeenCalledTimes(2);
    expect(editSpy.mock.calls[0][6]).toEqual(
      expect.objectContaining({ continuityReference: Buffer.from('realistic_location_ref_buf') })
    );
    expect(editSpy.mock.calls[1][6]).toEqual(
      expect.objectContaining({ continuityReference: Buffer.from('realistic_location_ref_buf') })
    );
  });

  it('should propagate interactive flag to refineRealism and editShot', async () => {
    const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
    const { MannequinEditor } = await import('../src/pipeline/mannequin-editor');

    const mockLLM = {
      apiKey: 'test-key',
      generateText: vi.fn(),
      generateObject: vi.fn(),
    };
    const mockImageProvider = {
      generateImage: vi.fn().mockResolvedValue(Buffer.from('styled')),
      editMannequin: vi.fn().mockResolvedValue(Buffer.from('edited')),
    };

    const orchestrator = new DirectorOrchestrator(mockLLM as any, mockImageProvider as any, undefined, undefined, {
      outputDir: '/tmp/test_director_interactive',
      movieId: 'movie-interactive-test',
      interactive: true,
    });

    const refineSpy = vi.spyOn(MannequinEditor.prototype, 'refineRealism')
      .mockResolvedValue(Buffer.from('realistic_location_ref_buf'));
    const editSpy = vi.spyOn(MannequinEditor.prototype, 'editShot')
      .mockResolvedValue(Buffer.from('styled_shot_buf'));

    const mockSequence = {
      movie_id: 'movie-interactive-test',
      metadata: { title: 'Test', global_style: 'Noir' },
      characters: [],
      locations: [],
      props: [],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'LOC_1',
          synopsis: 'Test scene',
          shots: [
            {
              shot_id: 'shot_001',
              camera_movement: 'static',
              target_duration_seconds: 3.0,
            },
          ],
        },
      ],
    };

    const mockManifest: any = {
      movie_id: 'movie-interactive-test',
      scene_id: 'scene_01',
      blend_file: 'test.blend',
      location_ref_path: 'location_ref.png',
      shots: [
        {
          shot_id: 'shot_001',
          marker_name: 'F_01',
          marker_frame: 1,
          camera_name: 'Camera1',
          beauty_path: 'shots/shot_001/beauty.png',
          depth_path: 'shots/shot_001/depth.png',
          metadata_path: 'shots/shot_001/metadata.json',
        },
      ],
    };

    (fs.readFile as any).mockImplementation((filePath: string) => {
      if (String(filePath).endsWith('location_ref_realistic.png')) {
        return Promise.reject(new Error('ENOENT: no such file'));
      }
      if (String(filePath).endsWith('location_ref.png')) {
        return Promise.resolve(Buffer.from('raw_location_ref'));
      }
      return Promise.resolve(Buffer.from('dummy_beauty'));
    });
    (fs.mkdir as any).mockResolvedValue(undefined);
    (fs.writeFile as any).mockResolvedValue(undefined);

    await orchestrator.generateStyle(mockSequence as any, mockManifest as any, { interactive: true });

    expect(refineSpy).toHaveBeenCalledWith(
      Buffer.from('raw_location_ref'),
      expect.objectContaining({ interactive: true }),
      undefined,
      undefined,
      undefined,
      expect.objectContaining({ scene_id: 'scene_01' })
    );

    expect(editSpy.mock.calls[0][6]).toEqual(
      expect.objectContaining({ interactive: true })
    );
  });

  describe('matchShotId and DirectorOrchestrator Motion Filtering', () => {
    it('should correctly normalize and match various shot ID formats', async () => {
      const { matchShotId } = await import('../src/pipeline/director-orchestrator');

      expect(matchShotId(undefined, 'shot_001')).toBe(true);
      expect(matchShotId('shot_001', 'shot_001')).toBe(true);
      expect(matchShotId('shot_1', 'shot_001')).toBe(true);
      expect(matchShotId('1', 'shot_001')).toBe(true);
      expect(matchShotId('001', 'shot_001')).toBe(true);
      expect(matchShotId('shot_002', 'shot_001')).toBe(false);
      expect(matchShotId('2', 'shot_001')).toBe(false);
    });

    it('should execute generateMotion with shotId option without scoping errors', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { Motion } = await import('../src/pipelines/blender3d/motion');

      const mockLLM = {
        apiKey: 'test-key',
        generateText: vi.fn(),
        generateObject: vi.fn(),
      };

      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, undefined, {
        outputDir: '/tmp/test_director_motion',
        movieId: 'movie-motion-test',
      });

      const mockSequence = {
        movie_id: 'movie-motion-test',
        metadata: { title: 'Test', global_style: 'Noir' },
        characters: [],
        locations: [],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'LOC_1',
            synopsis: 'Test scene',
            shots: [
              {
                shot_id: 'shot_001',
                camera_movement: 'static',
                target_duration_seconds: 3.0,
              },
              {
                shot_id: 'shot_002',
                camera_movement: 'static',
                target_duration_seconds: 3.0,
              },
            ],
          },
        ],
      };

      const mockManifest = {
        movie_id: 'movie-motion-test',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          {
            shot_id: 'shot_001',
            styled_path: 'shots/shot_001/styled_base.png',
          },
          {
            shot_id: 'shot_002',
            styled_path: 'shots/shot_002/styled_base.png',
          },
        ],
      };

      (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_styled'));
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);

      const motionSpy = vi.spyOn(Motion.prototype, 'generateMotion')
        .mockResolvedValue('/tmp/test_director_motion/movie-motion-test/director/shots/shot_001/raw_video.mp4');
      const assembleSpy = vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot')
        .mockResolvedValue(undefined);

      await expect(
        orchestrator.generateMotion(mockSequence as any, mockManifest as any, { shotId: 'shot_001' })
      ).resolves.toBeDefined();

      expect(motionSpy).toHaveBeenCalledTimes(1);
    });

    it('should upscale video when videoUpscale option is provided in generateMotion', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { Motion } = await import('../src/pipelines/blender3d/motion');
      const { ComfyVideoProvider } = await import('../src/pipeline/providers/comfy-video-provider');

      const mockLLM = {
        apiKey: 'test-key',
        generateText: vi.fn(),
        generateObject: vi.fn(),
      };

      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, undefined, {
        outputDir: '/tmp/test_director_motion',
        movieId: 'movie-motion-test',
      });

      const mockSequence = {
        movie_id: 'movie-motion-test',
        metadata: { title: 'Test', global_style: 'Noir' },
        characters: [],
        locations: [],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'LOC_1',
            synopsis: 'Test scene',
            shots: [
              {
                shot_id: 'shot_001',
                camera_movement: 'static',
                target_duration_seconds: 3.0,
              },
            ],
          },
        ],
      };

      const mockManifest = {
        movie_id: 'movie-motion-test',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          {
            shot_id: 'shot_001',
            styled_path: 'shots/shot_001/styled_base.png',
          },
        ],
      };

      (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_styled'));
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);

      vi.spyOn(Motion.prototype, 'generateMotion')
        .mockResolvedValue('/tmp/test_director_motion/movie-motion-test/director/shots/shot_001/raw_video.mp4');
      const upscaleSpy = vi.spyOn(ComfyVideoProvider.prototype, 'upscaleVideo')
        .mockResolvedValue('/tmp/test_director_motion/movie-motion-test/director/shots/shot_001/upscaled_video.mp4');
      const assembleSpy = vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot')
        .mockResolvedValue(undefined);

      await orchestrator.generateMotion(mockSequence as any, mockManifest as any, { shotId: 'shot_001', videoUpscale: 2 });

      expect(upscaleSpy).toHaveBeenCalledWith(
        '/tmp/test_director_motion/movie-motion-test/director/shots/shot_001/raw_video.mp4',
        2
      );
      expect(assembleSpy).toHaveBeenCalledWith(
        '/tmp/test_director_motion/movie-motion-test/director/shots/shot_001/upscaled_video.mp4',
        expect.anything()
      );
      expect(mockManifest.shots[0].video_path).toContain('upscaled_video.mp4');
    });

    it('should auto-resolve RelayVSR 4x in generateMotion when videoUpscaler is relayvsr without videoUpscale', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { Motion } = await import('../src/pipelines/blender3d/motion');
      const { ComfyVideoProvider } = await import('../src/pipeline/providers/comfy-video-provider');

      const mockLLM = {
        apiKey: 'test-key',
        generateText: vi.fn(),
        generateObject: vi.fn(),
      };

      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, undefined, {
        outputDir: '/tmp/test_director_motion',
        movieId: 'movie-relay-test',
        videoUpscaler: 'relayvsr',
      });

      const mockSequence = {
        movie_id: 'movie-relay-test',
        metadata: { title: 'Test', global_style: 'Noir' },
        characters: [],
        locations: [],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'LOC_1',
            synopsis: 'Test scene',
            shots: [
              {
                shot_id: 'shot_001',
                camera_movement: 'static',
                target_duration_seconds: 4.0,
              },
            ],
          },
        ],
      };

      const mockManifest = {
        movie_id: 'movie-relay-test',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          {
            shot_id: 'shot_001',
            styled_path: 'shots/shot_001/styled_base.png',
          },
        ],
      };

      (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_styled'));
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);

      vi.spyOn(Motion.prototype, 'generateMotion')
        .mockResolvedValue('/tmp/test_director_motion/movie-relay-test/director/shots/shot_001/raw_video.mp4');
      const upscaleSpy = vi.spyOn(ComfyVideoProvider.prototype, 'upscaleVideo')
        .mockResolvedValue('/tmp/test_director_motion/movie-relay-test/director/shots/shot_001/RelayVSR_00001_.mp4');
      vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot')
        .mockResolvedValue(undefined);

      await orchestrator.generateMotion(mockSequence as any, mockManifest as any, {
        shotId: 'shot_001',
        videoUpscaler: 'relayvsr',
      });

      expect(upscaleSpy).toHaveBeenCalledWith(
        '/tmp/test_director_motion/movie-relay-test/director/shots/shot_001/raw_video.mp4',
        4,
        { upscaler: 'relayvsr' }
      );
      expect(mockManifest.shots[0].video_path).toContain('RelayVSR_00001_.mp4');
    });

    it('should batch final-stage RelayVSR upscaling along shot boundaries and fall back cleanly on batch error', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { ComfyVideoProvider } = await import('../src/pipeline/providers/comfy-video-provider');
      const { execa } = await import('execa');
      const mockedExeca = execa as any;

      const orchestrator = new DirectorOrchestrator({ apiKey: 'test-key' } as any, undefined, undefined, undefined, {
        outputDir: '/tmp/test_director_relay_batch',
        movieId: 'movie-relay-batch',
        videoUpscaler: 'relayvsr',
        upscaleStage: 'final',
      });

      const mockSequence = {
        movie_id: 'movie-relay-batch',
        metadata: { title: 'Test', global_style: 'Noir' },
        characters: [],
        locations: [],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'LOC_1',
            synopsis: 'Test scene',
            shots: [
              { shot_id: 'shot_001', camera_movement: 'static', target_duration_seconds: 8.0 },
              { shot_id: 'shot_002', camera_movement: 'static', target_duration_seconds: 8.0 },
            ],
          },
        ],
      };

      const mockManifest = {
        movie_id: 'movie-relay-batch',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          { shot_id: 'shot_001', video_path: 'shots/shot_001/motion.mp4' },
          { shot_id: 'shot_002', video_path: 'shots/shot_002/motion.mp4' },
        ],
      };

      (fsSync.existsSync as any).mockImplementation((p: string) =>
        !String(p).includes('audio_meta.json') && !String(p).includes('speech.mp3')
      );
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.rm as any).mockResolvedValue(undefined);
      (fs.readFile as any).mockResolvedValue('{}');
      vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot').mockResolvedValue(undefined);

      mockedExeca.mockImplementation(async (cmd: string) => {
        if (cmd === 'ffprobe') {
          return {
            stdout: JSON.stringify({
              streams: [{ codec_type: 'video', duration: '8.0', avg_frame_rate: '24/1', nb_frames: '192' }],
              format: { duration: '8.0' },
            }),
            stderr: '',
          };
        }
        return { stdout: '', stderr: '' };
      });

      const upscaleSpy = vi.spyOn(ComfyVideoProvider.prototype, 'upscaleVideo')
        .mockResolvedValueOnce('/tmp/upscaled_batch_0.mp4')
        .mockResolvedValueOnce('/tmp/upscaled_batch_1.mp4');

      try {
        await orchestrator.assembleOutputs(mockSequence as any, mockManifest as any, {
          upscaleStage: 'final',
          videoUpscaler: 'relayvsr',
        });

        expect(upscaleSpy).toHaveBeenCalledTimes(2);
        expect(upscaleSpy).toHaveBeenNthCalledWith(1, expect.stringContaining('batch_000.mp4'), 4, { upscaler: 'relayvsr' });
        expect(upscaleSpy).toHaveBeenNthCalledWith(2, expect.stringContaining('batch_001.mp4'), 4, { upscaler: 'relayvsr' });

        // Fallback path when a batch fails: runs un-upscaled full concat rather than mixing 4x and 1x
        upscaleSpy.mockReset();
        upscaleSpy
          .mockResolvedValueOnce('/tmp/upscaled_batch_0.mp4')
          .mockRejectedValueOnce(new Error('ComfyUI crashed'));
        mockedExeca.mockClear();

        await orchestrator.assembleOutputs(mockSequence as any, mockManifest as any, {
          upscaleStage: 'final',
          videoUpscaler: 'relayvsr',
        });

        const finalFallbackCall = mockedExeca.mock.calls.find(
          (args: any[]) => args[0] === 'ffmpeg' && Array.isArray(args[1]) && args[1].some((a: string) => a.includes('concat_list_final.txt'))
        );
        expect(finalFallbackCall).toBeDefined();
      } finally {
        mockedExeca.mockReset();
        mockedExeca.mockResolvedValue({ stdout: '', stderr: '' });
      }
    });

    it('should recover styled_path from disk in generateMotion if missing from manifestShot', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { Motion } = await import('../src/pipelines/blender3d/motion');
      const fsSync = await import('node:fs');

      const mockLLM = {
        apiKey: 'test-key',
        generateText: vi.fn(),
        generateObject: vi.fn(),
      };

      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, undefined, {
        outputDir: '/tmp/test_director_motion_fallback',
        movieId: 'movie-motion-fallback',
      });

      const mockSequence = {
        movie_id: 'movie-motion-fallback',
        metadata: { title: 'Test', global_style: 'Noir' },
        characters: [],
        locations: [],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'LOC_1',
            synopsis: 'Test scene',
            shots: [
              {
                shot_id: 'shot_001',
                camera_movement: 'static',
                target_duration_seconds: 3.0,
              },
            ],
          },
        ],
      };

      const mockManifest: any = {
        movie_id: 'movie-motion-fallback',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          {
            shot_id: 'shot_001',
            // styled_path intentionally missing in manifest
          },
        ],
      };

      (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_styled'));
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);

      const existsSyncMock = vi.mocked(fsSync.existsSync);
      existsSyncMock.mockImplementation((p: any) => {
        if (String(p).includes('styled_base.png')) return true;
        if (String(p).includes('voices/')) return true;
        return false;
      });

      const motionSpy = vi.spyOn(Motion.prototype, 'generateMotion')
        .mockResolvedValue('/tmp/test_director_motion_fallback/movie-motion-fallback/director/shots/shot_001/raw_video.mp4');
      vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot')
        .mockResolvedValue(undefined);

      await expect(
        orchestrator.generateMotion(mockSequence as any, mockManifest as any, { shotId: 'shot_001' })
      ).resolves.toBeDefined();

      expect(mockManifest.shots[0].styled_path).toBe('shots/shot_001/styled_base.png');
      expect(motionSpy).toHaveBeenCalledTimes(1);
    });

    it('should use convertVoice by default when video has an audio stream', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { Motion } = await import('../src/pipelines/blender3d/motion');

      const mockAudioProvider = {
        convertVoice: vi.fn().mockResolvedValue('/tmp/converted_voice.wav'),
        generateTTS: vi.fn().mockResolvedValue(Buffer.from('tts_audio')),
        generateSpeech: vi.fn().mockResolvedValue('/tmp/speech.mp3'),
      };

      const mockLLM = {
        apiKey: 'test-key',
        generateText: vi.fn(),
        generateObject: vi.fn(),
      };

      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, mockAudioProvider as any, undefined, {
        outputDir: '/tmp/test_director_vc',
        movieId: 'movie-vc-test',
      });

      // Mock hasAudioStream to return true
      (orchestrator as any).hasAudioStream = vi.fn().mockResolvedValue(true);

      const mockSequence = {
        movie_id: 'movie-vc-test',
        metadata: { title: 'Test' },
        characters: [{ id: 'LIEUTENANT', voice_ref_wav: 'voices/lieutenant.wav' }],
        scenes: [
          {
            scene_id: 'scene_01',
            shots: [
              {
                shot_id: 'shot_001',
                camera_movement: 'static',
                target_duration_seconds: 3.0,
                handle_pre_seconds: 1,
                audio: {
                  dialogue_timing: {
                    start_offset_s: 1,
                  },
                },
                dialogue: {
                  speaker_id: 'LIEUTENANT',
                  text: 'Just one more thing.',
                },
              },
            ],
          },
        ],
      };

      const mockManifest = {
        movie_id: 'movie-vc-test',
        scene_id: 'scene_01',
        shots: [{ shot_id: 'shot_001', styled_path: 'shots/shot_001/styled_base.png' }],
      };

      (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_styled'));
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.copyFile as any).mockResolvedValue(undefined);

      vi.spyOn(Motion.prototype, 'generateMotion')
        .mockResolvedValue('/tmp/test_director_vc/movie-vc-test/director/shots/shot_001/raw_video.mp4');
      const assembleSpy = vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot')
        .mockResolvedValue(undefined);

      await orchestrator.generateMotion(mockSequence as any, mockManifest as any, { shotId: 'shot_001' });

      expect(mockAudioProvider.convertVoice).toHaveBeenCalledWith(
        expect.stringContaining('raw_video.mp4'),
        'voices/lieutenant.wav'
      );
      expect(mockAudioProvider.generateTTS).not.toHaveBeenCalled();
      // Ensure durationSeconds is NOT passed for real video clips, and dialogueOffsetSec is 0 for Voice Conversion
      expect(assembleSpy).toHaveBeenCalledWith(
        expect.any(String),
        expect.not.objectContaining({ durationSeconds: expect.anything() })
      );
      expect(assembleSpy).toHaveBeenCalledWith(
        expect.any(String),
        expect.objectContaining({ dialogueOffsetSec: 0 })
      );
    });

    it('should fallback to TTS when useTts is true or video has no audio stream', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { Motion } = await import('../src/pipelines/blender3d/motion');

      const mockAudioProvider = {
        convertVoice: vi.fn().mockResolvedValue('/tmp/converted_voice.wav'),
        generateTTS: vi.fn().mockResolvedValue(Buffer.from('tts_audio')),
        generateSpeech: vi.fn().mockResolvedValue('/tmp/speech.mp3'),
      };

      const mockLLM = {
        apiKey: 'test-key',
        generateText: vi.fn(),
        generateObject: vi.fn(),
      };

      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, mockAudioProvider as any, undefined, {
        outputDir: '/tmp/test_director_tts',
        movieId: 'movie-tts-test',
        useTts: true,
      });

      // Even if video has audio, useTts: true should force TTS
      (orchestrator as any).hasAudioStream = vi.fn().mockResolvedValue(true);

      const mockSequence = {
        movie_id: 'movie-tts-test',
        metadata: { title: 'Test' },
        characters: [{ id: 'LIEUTENANT', voice_ref_wav: 'voices/lieutenant.wav' }],
        scenes: [
          {
            scene_id: 'scene_01',
            shots: [
              {
                shot_id: 'shot_001',
                camera_movement: 'static',
                target_duration_seconds: 3.0,
                handle_pre_seconds: 1,
                audio: {
                  dialogue_timing: {
                    start_offset_s: 1,
                  },
                },
                dialogue: {
                  speaker_id: 'LIEUTENANT',
                  text: 'Just one more thing.',
                },
              },
            ],
          },
        ],
      };

      const mockManifest = {
        movie_id: 'movie-tts-test',
        scene_id: 'scene_01',
        shots: [{ shot_id: 'shot_001', styled_path: 'shots/shot_001/styled_base.png' }],
      };

      (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_styled'));
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.copyFile as any).mockResolvedValue(undefined);

      vi.spyOn(Motion.prototype, 'generateMotion')
        .mockResolvedValue('/tmp/test_director_tts/movie-tts-test/director/shots/shot_001/raw_video.mp4');
      const assembleSpy = vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot')
        .mockResolvedValue(undefined);

      await orchestrator.generateMotion(mockSequence as any, mockManifest as any, { shotId: 'shot_001' });

      expect(mockAudioProvider.convertVoice).not.toHaveBeenCalled();
      expect(mockAudioProvider.generateTTS).toHaveBeenCalledWith('Just one more thing.', 'voices/lieutenant.wav');
      expect(assembleSpy).toHaveBeenCalledWith(
        expect.any(String),
        expect.objectContaining({ dialogueOffsetSec: 1 })
      );
    });

    it('should filter out edge slivers in filterVisibleCharactersInFrame and buildDirectorVideoPrompt', async () => {
      const { filterVisibleCharactersInFrame, buildDirectorVideoPrompt } = await import('../src/pipeline/director-orchestrator');

      const mockCharsInFrame = [
        {
          character_id: 'LIEUTENANT',
          box_2d: [0.0, 0.0, 1.0, 1.0],
        },
        {
          character_id: 'CHLOE',
          box_2d: [0.9748, 0.0, 1.0, 1.0], // Right edge sliver (2.5% width)
        },
      ];

      const filtered = filterVisibleCharactersInFrame(mockCharsInFrame, 'CU');
      expect(filtered.map(c => c.character_id)).toEqual(['LIEUTENANT']);

      const shot = {
        shot_id: 'shot_028',
        shot_type: 'CU',
        subject: 'LIEUTENANT',
        camera_movement: 'static',
        visual_details: 'Lieutenant close-up',
      };
      const scene = { scene_id: 'scene_01', shots: [shot] };
      const sequence = {
        movie_id: 'test_movie',
        characters: [
          { id: 'LIEUTENANT', dna_prompt: 'Trench coat' },
          { id: 'CHLOE', dna_prompt: 'Anxious expression' },
        ],
        scenes: [scene],
      };

      const prompt = buildDirectorVideoPrompt(shot as any, scene as any, sequence as any, {
        charactersInFrame: mockCharsInFrame,
      });

      expect(prompt).toContain('[CAST_FIXED]\n- LIEUTENANT: Trench coat.');
      expect(prompt).not.toContain('CHLOE');
    });

    it('should inject 3D viewport screen_side, posture, depth, and lensMm into buildDirectorVideoPrompt', async () => {
      const { buildDirectorVideoPrompt } = await import('../src/pipeline/director-orchestrator');

      const mockCharsInFrame = [
        {
          character_id: 'MILLER',
          screen_side: 'left',
          posture: 'standing',
          facing_direction: 'three-quarter back-right',
          camera_local: { x_local: -0.68, y_local: -0.63, z_local: -1.82 },
          box_2d: [0.05, 0.34, 0.36, 0.99],
        },
        {
          character_id: 'JULIAN',
          screen_side: 'right',
          posture: 'sitting',
          facing_direction: 'facing forward towards camera',
          camera_local: { x_local: 0.72, y_local: -0.62, z_local: -3.42 },
          box_2d: [0.58, 0.56, 0.75, 0.87],
        },
      ];

      const shot = {
        shot_id: 'shot_014',
        shot_type: 'OTS',
        lens_mm: 50,
        subject: 'JULIAN',
        camera_movement: 'static',
        visual_details: 'Wide room shot past Miller on screen left looking toward Julian seated on screen right.',
      };
      const scene = { scene_id: 'scene_01', shots: [shot] };
      const sequence = {
        movie_id: 'test_movie',
        characters: [
          { id: 'MILLER', dna_prompt: 'Trench coat' },
          { id: 'JULIAN', dna_prompt: 'Tweed jacket' },
        ],
        scenes: [scene],
      };

      const prompt = buildDirectorVideoPrompt(shot as any, scene as any, sequence as any, {
        charactersInFrame: mockCharsInFrame,
        lensMm: 15,
      });

      expect(prompt).toContain('— MILLER: on screen left, standing, three-quarter back-right, (1.8m from camera).');
      expect(prompt).toContain('— JULIAN: on screen right, sitting, frontal torso view (gaze directed off-axis — NOT looking into the camera lens), (3.4m from camera — distant background figure at their small Frame-1 scale; keep the closer foreground on screen right completely empty and unobstructed with no additional foreground figure)');
      expect(prompt).toContain('STRICT SPATIAL LOCK');
      expect(prompt).toContain('107° diagonal field of view');
    });

    it('should reconcile lens_mm, character_postures, and reversed screen left/right in visual_details from 3D metadata', async () => {
      const { DirectorOrchestrator, reconcileVisualDetailsScreenSides } = await import('../src/pipeline/director-orchestrator');

      const fixedText = reconcileVisualDetailsScreenSides(
        'Over-the-shoulder from behind MILLER on screen right, looking across the table at JULIAN on screen left.',
        [
          { character_id: 'MILLER', screen_side: 'left', posture: 'standing' },
          { character_id: 'JULIAN', screen_side: 'right', posture: 'seated' },
        ]
      );
      expect(fixedText).toBe(
        'Over-the-shoulder from behind MILLER on screen left, looking across the table at JULIAN on screen right.'
      );

      const mockLLM = { apiKey: 'test-key', generateText: vi.fn(), generateObject: vi.fn() };
      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, undefined, {
        outputDir: '/tmp/test_reconcile',
        movieId: 'movie-reconcile',
      });

      const sequence: any = {
        movie_id: 'movie-reconcile',
        characters: [{ id: 'MILLER' }, { id: 'JULIAN' }],
        scenes: [
          {
            scene_id: 'scene_01',
            shots: [
              {
                shot_id: 'shot_014',
                shot_type: 'OTS',
                lens_mm: 50,
                camera: { shot_type: 'OTS', focal_length_mm: 50, camera_movement: 'static' },
                visual_details: 'MILLER stands in the right foreground while JULIAN sits on screen left.',
              },
            ],
          },
        ],
      };

      const manifest: any = {
        movie_id: 'movie-reconcile',
        scene_id: 'scene_01',
        shots: [
          {
            shot_id: 'shot_014',
            metadata_path: 'shots/shot_014/metadata.json',
          },
        ],
      };

      (fs.readFile as any).mockResolvedValue(
        JSON.stringify({
          camera: { focal_length_mm: 15 },
          characters_in_frame: [
            { character_id: 'MILLER', screen_side: 'left', posture: 'standing' },
            { character_id: 'JULIAN', screen_side: 'right', posture: 'seated' },
          ],
        })
      );

      const updatedCount = await orchestrator.reconcileSequenceWithRenderMetadata(sequence, manifest, '/tmp/test_reconcile');
      expect(updatedCount).toBe(1);
      expect(sequence.scenes[0].shots[0].lens_mm).toBe(15);
      expect(sequence.scenes[0].shots[0].camera.focal_length_mm).toBe(15);
      expect(sequence.scenes[0].shots[0].character_postures).toEqual({
        MILLER: 'standing',
        JULIAN: 'seated',
      });
      expect(sequence.scenes[0].shots[0].visual_details).toBe(
        'MILLER stands in the left foreground while JULIAN sits on screen right.'
      );
    });

    it('should prune duplicate prop INSERT shots and optional should/could coverage while keeping all dialogue shots', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const mockLLM = { apiKey: 'test-key', generateText: vi.fn(), generateObject: vi.fn() };
      const orchestrator = new DirectorOrchestrator(mockLLM as any);

      const sequence: any = {
        movie_id: 'movie-prune',
        props: [{ id: 'BORDEAUX_BOTTLE', prompt: 'Wine bottle' }],
        scenes: [
          {
            scene_id: 'scene_01',
            shots: [
              { shot_id: 'shot_001', shot_type: 'WS', director_priority: 'should', visual_details: 'Opening wide' },
              { shot_id: 'shot_014', shot_type: 'OTS', director_priority: 'should', dialogue: { speaker_id: 'MILLER', text: 'Spoken line' } },
              { shot_id: 'shot_018', shot_type: 'INSERT', subject: 'BORDEAUX_BOTTLE', director_priority: 'must' },
              { shot_id: 'shot_022', shot_type: 'INSERT', subject: 'BORDEAUX_BOTTLE', director_priority: 'must' },
              { shot_id: 'shot_025', shot_type: 'CU', subject: 'JULIAN', director_priority: 'should', visual_details: 'Silent reaction' },
            ],
            relational_blocking: {
              shots: [
                { shot_id: 'shot_001' },
                { shot_id: 'shot_014' },
                { shot_id: 'shot_018' },
                { shot_id: 'shot_022' },
                { shot_id: 'shot_025' },
              ],
            },
          },
        ],
      };

      const manifest: any = {
        movie_id: 'movie-prune',
        scene_id: 'scene_01',
        shots: [
          { shot_id: 'shot_001' },
          { shot_id: 'shot_014' },
          { shot_id: 'shot_018' },
          { shot_id: 'shot_022' },
          { shot_id: 'shot_025' },
        ],
      };

      const result = orchestrator.pruneSequence(sequence, manifest, { minPriority: 'must' });
      expect(result.removedShotIds).toEqual(['shot_022', 'shot_025']);
      expect(sequence.scenes[0].shots.map((s: any) => s.shot_id)).toEqual(['shot_001', 'shot_014', 'shot_018']);
      expect(manifest.shots.map((s: any) => s.shot_id)).toEqual(['shot_001', 'shot_014', 'shot_018']);
    });

    it('should pass trimStartSec and trimEndSec to assembleShot when detectSpeechBounds finds dead air on voice-converted clip', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { Motion } = await import('../src/pipelines/blender3d/motion');

      const mockAudioProvider = {
        convertVoice: vi.fn().mockResolvedValue('/tmp/converted_voice.wav'),
        generateTTS: vi.fn(),
        generateSpeech: vi.fn(),
      };
      const mockLLM = { apiKey: 'test-key', generateText: vi.fn(), generateObject: vi.fn() };

      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, mockAudioProvider as any, undefined, {
        outputDir: '/tmp/test_director_autotrim',
        movieId: 'movie-autotrim-test',
      });
      (orchestrator as any).hasAudioStream = vi.fn().mockResolvedValue(true);

      const mockSequence = {
        movie_id: 'movie-autotrim-test',
        metadata: { title: 'Test' },
        characters: [{ id: 'MILLER', voice_ref_wav: 'voices/miller.wav' }],
        scenes: [
          {
            scene_id: 'scene_01',
            shots: [
              {
                shot_id: 'shot_014',
                camera_movement: 'static',
                target_duration_seconds: 18.5,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                dialogue: {
                  speaker_id: 'MILLER',
                  text: 'You decanted it at four.',
                },
              },
            ],
          },
        ],
      };

      const mockManifest = {
        movie_id: 'movie-autotrim-test',
        scene_id: 'scene_01',
        shots: [{ shot_id: 'shot_014', styled_path: 'shots/shot_014/styled_base.png' }],
      };

      (fs.readFile as any).mockResolvedValue(Buffer.from('dummy_styled'));
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.copyFile as any).mockResolvedValue(undefined);

      vi.spyOn(Motion.prototype, 'generateMotion').mockResolvedValue('/tmp/raw_video.mp4');
      vi.spyOn((orchestrator as any).shotAssembler, 'detectSpeechBounds').mockResolvedValue({
        speechStartSec: 0.85,
        speechEndSec: 14.15,
        totalDurationSec: 18.5,
      });
      const assembleSpy = vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot').mockResolvedValue('/tmp/final_shot.mp4');

      await orchestrator.generateMotion(mockSequence as any, mockManifest as any, { shotId: 'shot_014' });

      expect(assembleSpy).toHaveBeenCalledWith(
        '/tmp/raw_video.mp4',
        expect.objectContaining({
          trimStartSec: 0.6,
          trimEndSec: 14.5,
        })
      );
    });

    it('reconciles reversed left/right in visual_details and binds speaker vs silent listener screen sides in multi-character shots (shot_052)', async () => {
      const { buildDirectorVideoPrompt } = await import('../src/pipeline/director-orchestrator');
      const { sanitizeOptimizedVideoPrompt } = await import('../src/pipeline/prompt-optimizer');

      const shot052: any = {
        shot_id: 'shot_052',
        shot_type: '2S',
        camera_movement: 'static',
        target_duration_seconds: 11.0,
        // Raw visual_details has Miller on right and Julian on left (contradicting 3D metadata)
        visual_details:
          'Tight two-shot at the sideboard: Miller stands tall on screen right, towering over Julian on screen left.',
        dialogue: {
          speaker_id: 'MILLER',
          text: 'You stood this bottle up at three-thirty so it could settle for dinner.',
        },
      };

      const scene: any = {
        scene_id: 'scene_01',
        location_id: 'DINING_ROOM',
        synopsis: 'Miller confronts Julian.',
        geo_spatial_layout:
          '— 180° AXIS: JULIAN anchored on screen left, MILLER anchored on screen right.',
      };

      const sequence: any = {
        movie_id: 'test-movie',
        metadata: { title: 'Test' },
        characters: [
          {
            id: 'MILLER',
            sex: 'male',
            age: '50s',
            dna_prompt: 'Detective wearing a damp beige trench coat over a brown suit.',
            voice_profile: 'Gravelly baritone',
          },
          {
            id: 'JULIAN',
            sex: 'male',
            age: '40s',
            dna_prompt: 'Collector wearing a bespoke charcoal cashmere turtleneck under a tweed blazer.',
            voice_profile: 'Clipped baritone',
          },
        ],
        locations: [{ id: 'DINING_ROOM', location_prompt: 'Formal dining room' }],
      };

      const charactersInFrame = [
        { character_id: 'MILLER', screen_side: 'left', posture: 'standing', facing_direction: 'facing right' },
        { character_id: 'JULIAN', screen_side: 'right', posture: 'standing', facing_direction: 'facing left' },
      ];

      const prompt = buildDirectorVideoPrompt(shot052, scene, sequence, {
        videoModel: 'ltx-2.5',
        charactersInFrame,
      });

      // Reconciled visual_details and geo_spatial_layout must place MILLER on screen left and JULIAN on screen right
      expect(prompt).toContain('Miller stands tall on screen left');
      expect(prompt).toContain('Julian on screen right');
      expect(prompt).toContain('JULIAN anchored on screen right, MILLER anchored on screen left');
      expect(prompt).toContain('ONLY MILLER (on screen left, standing, wearing a damp beige trench coat over a brown suit) moves their mouth and articulates speech');
      expect(prompt).toContain('JULIAN (on screen right, standing, wearing a bespoke charcoal cashmere turtleneck under a tweed blazer) is listening silently and MUST keep their mouth and lips completely closed');

      // Also verify deterministic post-processor fixes any LLM-swapped screen sides and strips duplicate quotes from ACTION TIMING
      const llmOutputWithSwappedSidesAndDupQuotes = `SCENE CONTEXT
EXACT 2 CHARACTERS: MILLER, JULIAN.

FIRST FRAME AND SPATIAL BLOCKING
— JULIAN: Standing on screen left in 3/4 profile.
— MILLER: Standing on screen right facing Julian.

ACTION TIMING
0.0–1.2s — Static hold.
1.2–5.4s — On screen right, Miller actively articulates dialogue on-camera, vocalizing: "You stood this bottle up at three-thirty".
5.4–10.5s — Simultaneously on screen left, Julian listens while Miller continues: "so it could settle for dinner."

AUDIO
Miller speaks on-camera: "You stood this bottle up at three-thirty so it could settle for dinner."

CHARACTER ACTING & EYE LIFE
— MILLER: Visible articulation of jaw and lips. Remains standing tall and immovable on screen right.
— JULIAN: Remains standing on screen left. Lips stay completely closed.

POSITIVE CONSTRAINTS
Photoreal.`;

      const sanitized = sanitizeOptimizedVideoPrompt(llmOutputWithSwappedSidesAndDupQuotes, {
        charactersInFrame,
        dialogueText: shot052.dialogue.text,
      });

      const actionSection = sanitized.split('ACTION TIMING')[1].split('AUDIO')[0];
      expect(actionSection).not.toContain('"You stood this bottle up');
      expect(actionSection).not.toContain('"so it could settle for dinner."');
      expect(actionSection).toContain('On screen left, Miller');
      expect(actionSection).toContain('on screen right, Julian');
      expect(sanitized).toContain('— JULIAN: Standing on screen right');
      expect(sanitized).toContain('— MILLER: Standing on screen left');
      expect(sanitized).toContain('Remains standing tall and immovable on screen left.');
      expect(sanitized).toContain('— JULIAN: Remains standing on screen right.');
      // Full quote remains intact in AUDIO
      expect(sanitized.split('AUDIO')[1]).toContain(
        '"You stood this bottle up at three-thirty so it could settle for dinner."'
      );
    });

    it('normalizes mid-sentence ellipses and strips silent-listener vocal/throat acting in multi-character shots (shot_039)', async () => {
      const { buildDirectorVideoPrompt } = await import('../src/pipeline/director-orchestrator');
      const { sanitizeOptimizedVideoPrompt } = await import('../src/pipeline/prompt-optimizer');

      const shot039: any = {
        shot_id: 'shot_039',
        shot_type: '2S',
        camera_movement: 'static',
        target_duration_seconds: 11.0,
        visual_details:
          'Tight symmetrical two-shot at the sideboard: MILLER stands tall on screen left, while JULIAN stands rigid on screen right.',
        dialogue: {
          speaker_id: 'MILLER',
          text: 'You stood this bottle up at three-thirty so it could settle for dinner... an hour before Arthur caught you embezzling and you pushed him down the cellar stairs at four-thirty.',
        },
      };

      const scene: any = {
        scene_id: 'scene_01',
        location_id: 'DINING_ROOM',
        synopsis: 'Miller confronts Julian.',
      };

      const sequence: any = {
        movie_id: 'test-movie',
        metadata: { title: 'Test' },
        characters: [
          {
            id: 'MILLER',
            sex: 'male',
            age: '50s',
            dna_prompt: 'Detective wearing a damp beige trench coat.',
            voice_profile: 'Gravelly baritone',
          },
          {
            id: 'JULIAN',
            sex: 'male',
            age: '40s',
            dna_prompt: 'Collector wearing a charcoal cashmere turtleneck.',
            voice_profile: 'Clipped baritone',
            acting_profile: {
              gestures_and_tics: 'Sniffs the bouquet of his glass before speaking; vocal profile: Crisp baritone',
              tension_expressions: 'Jaw clenches; micro-flinches in the lower eyelids as his throat constricts',
            },
          },
        ],
        locations: [{ id: 'DINING_ROOM', location_prompt: 'Formal dining room' }],
      };

      const charactersInFrame = [
        { character_id: 'MILLER', screen_side: 'left', posture: 'standing', facing_direction: 'facing right' },
        { character_id: 'JULIAN', screen_side: 'right', posture: 'standing', facing_direction: 'facing left' },
      ];

      const prompt = buildDirectorVideoPrompt(shot039, scene, sequence, {
        videoModel: 'ltx-2.5',
        charactersInFrame,
      });

      // Mid-sentence "..." must be replaced with ", " so LTX 2.5 does not treat it as a turn-taking handoff
      expect(prompt).toContain(
        '"You stood this bottle up at three-thirty so it could settle for dinner, an hour before Arthur caught you embezzling and you pushed him down the cellar stairs at four-thirty."'
      );
      expect(prompt).not.toContain('settle for dinner...');
      // Silent listener JULIAN must not have "before speaking", "vocal profile", or "throat constricts"
      expect(prompt).not.toContain('before speaking');
      expect(prompt).not.toContain('vocal profile:');
      expect(prompt).not.toContain('throat constricts');

      // Also verify sanitizeOptimizedVideoPrompt strips any LLM-hallucinated "..." and silent listener throat/jaw movements
      const rawOptimized = `AUDIO
Miller speaks on-camera: "You stood this bottle up at three-thirty so it could settle for dinner... an hour before Arthur caught you embezzling."

CHARACTER ACTING & EYE LIFE
— JULIAN: Micro-flinches in his lower eyelids as his throat swallows once with visible larynx movement, and his jaw clenches.`;

      const cleaned = sanitizeOptimizedVideoPrompt(rawOptimized, {
        charactersInFrame,
        speakerId: 'MILLER',
      });
      expect(cleaned).toContain(
        '"You stood this bottle up at three-thirty so it could settle for dinner, an hour before Arthur caught you embezzling."'
      );
      expect(cleaned).not.toContain('throat swallows');
      expect(cleaned).not.toContain('visible larynx movement');
      expect(cleaned).not.toContain('jaw clenches');
    });

    it('stages compound seated->standing + cross-zone transitions as an in-place rise in Stage 1 (shot_016) when next shot opens end_beat (shot_017)', async () => {
      const { buildDirectorVideoPrompt } = await import('../src/pipeline/director-orchestrator');

      const shot016: any = {
        shot_id: 'shot_016',
        beat: 'lock_in_transit',
        end_beat: 'sommelier_pride',
        shot_type: 'MS',
        camera_movement: 'dolly_in',
        target_duration_seconds: 14.6,
        visual_details:
          'Medium shot as JULIAN begins seated at the head seat zone, then rises smoothly to a standing posture beside his chair at the head seat zone as he finishes his explanation.',
        character_postures: {
          JULIAN: 'seated',
          MILLER: 'standing',
        },
        dialogue: {
          speaker_id: 'JULIAN',
          text: 'It is an unfiltered 1982 first-growth Bordeaux, Lieutenant.',
        },
      };

      const shot017: any = {
        shot_id: 'shot_017',
        beat: 'sommelier_pride',
        shot_type: 'MWS',
        camera_movement: 'pan_left',
        target_duration_seconds: 3.5,
        visual_details:
          'Re-establishing wide shot as JULIAN walks from the dining table into his standing position beside MILLER at the sideboard_zone.',
      };

      const scene: any = {
        scene_id: 'scene_01',
        location_id: 'DINING_ROOM',
        shots: [shot016, shot017],
        world_states: [
          {
            beat_id: 'lock_in_transit',
            actors: {
              JULIAN: { character_id: 'JULIAN', zone: 'head_seat_zone', posture: 'seated', props_held: ['WINE_GLASS'] },
              MILLER: { character_id: 'MILLER', zone: 'sideboard_zone', posture: 'standing', props_held: [] },
            },
          },
          {
            beat_id: 'sommelier_pride',
            actors: {
              JULIAN: {
                character_id: 'JULIAN',
                start_zone: 'head_seat_zone',
                zone: 'sideboard_zone',
                posture: 'standing',
                props_held: ['WINE_GLASS'],
              },
              MILLER: { character_id: 'MILLER', zone: 'sideboard_zone', posture: 'standing', props_held: [] },
            },
          },
        ],
      };

      const sequence: any = {
        movie_id: 'test-movie',
        metadata: { title: 'Test' },
        characters: [
          { id: 'JULIAN', sex: 'male', age: '40s', dna_prompt: 'Charcoal cashmere turtleneck.' },
          { id: 'MILLER', sex: 'male', age: '50s', dna_prompt: 'Beige trench coat.' },
        ],
        props: [{ id: 'WINE_GLASS', prompt: 'stemmed crystal Bordeaux wine glass' }],
        locations: [{ id: 'DINING_ROOM', location_prompt: 'Formal dining room' }],
      };

      const prompt016 = buildDirectorVideoPrompt(shot016, scene, sequence, {
        videoModel: 'ltx-2.5',
        charactersInFrame: [{ character_id: 'JULIAN', screen_side: 'center', posture: 'seated' }],
      });

      expect(prompt016).toContain(
        'JULIAN: Starts seated in Frame 1 at head seat zone and rises to standing in place beside his chair by the final frame (remains at head seat zone without walking across the room in this shot).'
      );
      expect(prompt016).toContain('JULIAN has EMPTY HANDS');

      // Also verify screen-space exit direction lock (shot_026 profile: MILLER starts on screen left and exits off the left edge)
      const shot026: any = {
        shot_id: 'shot_026',
        beat: 'barcode_check',
        shot_type: 'WS',
        camera_movement: 'static',
        target_duration_seconds: 6.6,
        visual_details: 'Static wide shot across the dining room as MILLER exits toward the archway.',
      };
      const sceneExit: any = {
        scene_id: 'scene_01',
        location_id: 'DINING_ROOM',
        shots: [shot026],
        world_states: [
          {
            beat_id: 'barcode_check',
            actors: {
              MILLER: {
                character_id: 'MILLER',
                start_zone: 'sideboard_zone',
                zone: 'archway_zone',
                posture: 'walking',
                props_held: [],
              },
              JULIAN: {
                character_id: 'JULIAN',
                zone: 'sideboard_zone',
                posture: 'standing',
                props_held: [],
              },
            },
          },
        ],
      };

      const prompt026 = buildDirectorVideoPrompt(shot026, sceneExit, sequence, {
        videoModel: 'ltx-2.5',
        charactersInFrame: [
          { character_id: 'MILLER', screen_side: 'left', posture: 'walking', camera_orientation: 'profile_left' },
          { character_id: 'JULIAN', screen_side: 'right', posture: 'standing', camera_orientation: '3/4_front_right' },
        ],
        endCharactersInFrame: ['JULIAN'],
      });

      expect(prompt026).toContain(
        'walks forward to the left and exits completely off the left edge of the frame toward the archway zone (do NOT turn or walk to the right across the frame)'
      );

      // Verify that a subsequent shot in the same beat (e.g. shot_010 following shot_009 in lock_in_transit)
      // does NOT inherit the opening shot's start_zone -> zone walk transition
      const shot009: any = {
        shot_id: 'shot_009',
        beat: 'lock_in_transit',
        shot_type: 'MWS',
        camera_movement: 'pan_left',
        target_duration_seconds: 6.0,
        visual_details: 'Re-establishing wide shot with MILLER standing at sideboard_zone.',
      };
      const shot010: any = {
        shot_id: 'shot_010',
        beat: 'lock_in_transit',
        shot_type: 'MS',
        camera_movement: 'static',
        target_duration_seconds: 4.6,
        visual_details: 'MILLER stands at the wooden sideboard squinting down at his notepad.',
        dialogue: {
          speaker_id: 'MILLER',
          text: 'Right, nine-thirty. And you brought this wine straight from the city in your car?',
        },
      };
      const sceneLockIn: any = {
        scene_id: 'scene_01',
        location_id: 'DINING_ROOM',
        shots: [shot009, shot010],
        world_states: [
          {
            beat_id: 'lock_in_transit',
            actors: {
              MILLER: {
                character_id: 'MILLER',
                start_zone: 'archway_zone',
                zone: 'sideboard_zone',
                posture: 'standing',
                props_held: ['NOTEPAD', 'PENCIL'],
              },
            },
          },
        ],
      };

      const prompt009 = buildDirectorVideoPrompt(shot009, sceneLockIn, sequence, {
        videoModel: 'ltx-2.5',
        charactersInFrame: [{ character_id: 'MILLER', screen_side: 'right', posture: 'standing' }],
      });
      const prompt010 = buildDirectorVideoPrompt(shot010, sceneLockIn, sequence, {
        videoModel: 'ltx-2.5',
        charactersInFrame: [{ character_id: 'MILLER', screen_side: 'center', posture: 'standing' }],
      });

      expect(prompt009).toContain('walks smoothly from the archway zone to the sideboard zone');
      expect(prompt010).not.toContain('walks smoothly from the archway zone to the sideboard zone');
      expect(prompt010).not.toContain('walks smoothly across to sideboard zone');
      expect(prompt010).not.toContain('Continuous unbroken walk');
      expect(prompt010).toContain('STANDING PLACE-LOCK');

      // Verify phonetic normalization of spoken dialogue (years -> words, diacritics -> ASCII, trailing comma -> period)
      // and removal of "NO subtitles" from positive prompt (shot_012 anti-subtitle fix)
      const shot012: any = {
        shot_id: 'shot_012',
        beat: 'lock_in_transit',
        shot_type: 'MCU',
        camera_movement: 'static',
        target_duration_seconds: 8.97,
        visual_details: 'JULIAN sits at the head of the table.',
        dialogue: {
          speaker_id: 'JULIAN',
          text: 'I pulled that 1982 Château Margaux from horizontal storage in my city vault at eight-thirty, put it in my car trunk,',
        },
      };
      const prompt012 = buildDirectorVideoPrompt(shot012, sceneLockIn, sequence, {
        videoModel: 'ltx-2.5',
        charactersInFrame: [{ character_id: 'JULIAN', screen_side: 'center', posture: 'seated' }],
      });
      expect(prompt012).toContain(
        '"I pulled that nineteen eighty-two Chateau Margaux from horizontal storage in my city vault at eight-thirty, put it in my car trunk."'
      );
      expect(prompt012).not.toContain('NO subtitles');

      // Verify continuation clause starting with lowercase "and" and ending with trailing comma is capitalized and terminated with a period
      const shot013: any = {
        shot_id: 'shot_013',
        beat: 'lock_in_transit',
        shot_type: 'CU',
        camera_movement: 'static',
        target_duration_seconds: 7.14,
        visual_details: 'JULIAN sits at the head of the table.',
        dialogue: {
          speaker_id: 'JULIAN',
          text: 'and drove sixty minutes through the rain. I arrived at nine-thirty, found Arthur dead below the cellar stairs,',
        },
      };
      const prompt013 = buildDirectorVideoPrompt(shot013, sceneLockIn, sequence, {
        videoModel: 'ltx-2.5',
        charactersInFrame: [{ character_id: 'JULIAN', screen_side: 'center', posture: 'seated' }],
      });
      expect(prompt013).toContain(
        '"And drove sixty minutes through the rain. I arrived at nine-thirty, found Arthur dead below the cellar stairs."'
      );
    });

    it('syncs shot.look_direction from 3D partner_screen_direction in reconcileSequenceWithRenderMetadata', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const mockLLM = { apiKey: 'test', generateText: vi.fn(), generateObject: vi.fn() };
      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, undefined, {
        outputDir: '/tmp/test_reconcile_look',
        movieId: 'movie-look',
      });

      const sequence: any = {
        movie_id: 'movie-look',
        characters: [{ id: 'MILLER' }, { id: 'JULIAN' }],
        locations: [],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'LOC',
            shots: [
              {
                shot_id: 'shot_005',
                shot_type: 'MS',
                camera_movement: 'static',
                subject: 'MILLER',
                look_direction: 'frame_right', // Zone-rank heuristic guessed wrong
                target_duration_seconds: 5.0,
              },
            ],
          },
        ],
      };
      const manifest: any = {
        movie_id: 'movie-look',
        scene_id: 'scene_01',
        shots: [
          {
            shot_id: 'shot_005',
            marker_name: 'shot_005',
            marker_frame: 41,
            camera_name: 'CAM_MS_MILLER',
            beauty_path: 'shots/shot_005/beauty.png',
            depth_path: 'shots/shot_005/depth.png',
            metadata_path: 'shots/shot_005/metadata.json',
          },
        ],
      };

      (fs.readFile as any).mockImplementation(async (p: string) => {
        if (String(p).endsWith('metadata.json')) {
          return JSON.stringify({
            characters_in_frame: [
              {
                character_id: 'MILLER',
                screen_side: 'center',
                posture: 'standing',
                partner_screen_direction: 'frame_left',
                yaw_deg: -34.5,
              },
            ],
          });
        }
        return '';
      });
      (fs.writeFile as any).mockResolvedValue(undefined);

      await (orchestrator as any).reconcileSequenceWithRenderMetadata(
        sequence,
        manifest,
        '/tmp/test_reconcile_look/movie-look/director'
      );

      expect(sequence.scenes[0].shots[0].look_direction).toBe('frame_left');
    });

    it('deduplicates styled_base.png for identical static camera+pose shots and passes intraShotStyleReference on camera cutbacks', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { MannequinEditor } = await import('../src/pipeline/mannequin-editor');

      const mockLLM = { apiKey: 'test', generateText: vi.fn(), generateObject: vi.fn() };
      const mockImageProvider = {
        generateImage: vi.fn().mockResolvedValue(Buffer.from('styled')),
        editMannequin: vi.fn().mockResolvedValue(Buffer.from('edited')),
      };

      const orchestrator = new DirectorOrchestrator(mockLLM as any, mockImageProvider as any, undefined, undefined, {
        outputDir: '/tmp/test_style_cache',
        movieId: 'movie-style-cache',
      });

      const editSpy = vi
        .spyOn(MannequinEditor.prototype, 'editShot')
        .mockResolvedValueOnce(Buffer.from('styled_shot_005'))
        .mockResolvedValueOnce(Buffer.from('styled_shot_009'));

      const sequence: any = {
        movie_id: 'movie-style-cache',
        metadata: { title: 'Test', global_style: 'Noir' },
        characters: [{ id: 'MILLER', dna_prompt: 'Beige trench coat' }],
        locations: [],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'LOC_1',
            synopsis: 'Test scene',
            shots: [
              {
                shot_id: 'shot_005',
                shot_type: 'MS',
                subject: 'MILLER',
                look_direction: 'frame_left',
                camera_movement: 'static',
                target_duration_seconds: 4.0,
              },
              {
                shot_id: 'shot_007',
                shot_type: 'MS',
                subject: 'MILLER',
                look_direction: 'frame_left',
                camera_movement: 'static',
                target_duration_seconds: 5.0,
              },
              {
                shot_id: 'shot_009',
                shot_type: 'MS',
                subject: 'MILLER',
                look_direction: 'frame_right', // Different look direction on same camera -> cutback plate reuse
                camera_movement: 'static',
                target_duration_seconds: 4.0,
              },
            ],
          },
        ],
      };

      const manifest: any = {
        movie_id: 'movie-style-cache',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          {
            shot_id: 'shot_005',
            marker_name: 'F_05',
            marker_frame: 41,
            camera_name: 'CAM_MS_MILLER',
            beauty_path: 'shots/shot_005/beauty.png',
            depth_path: 'shots/shot_005/depth.png',
            metadata_path: 'shots/shot_005/metadata.json',
          },
          {
            shot_id: 'shot_007',
            marker_name: 'F_07',
            marker_frame: 61,
            camera_name: 'CAM_MS_MILLER',
            beauty_path: 'shots/shot_007/beauty.png',
            depth_path: 'shots/shot_007/depth.png',
            metadata_path: 'shots/shot_007/metadata.json',
          },
          {
            shot_id: 'shot_009',
            marker_name: 'F_09',
            marker_frame: 81,
            camera_name: 'CAM_MS_MILLER',
            beauty_path: 'shots/shot_009/beauty.png',
            depth_path: 'shots/shot_009/depth.png',
            metadata_path: 'shots/shot_009/metadata.json',
          },
        ],
      };

      const identicalMeta = JSON.stringify({
        characters_in_frame: [
          {
            character_id: 'MILLER',
            posture: 'standing',
            screen_side: 'center',
            facing_direction: 'three-quarter front-left',
            box_2d: [0.32, 0.12, 0.68, 0.95],
          },
        ],
      });

      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.readFile as any).mockImplementation(async (p: string) => {
        if (String(p).endsWith('metadata.json')) return identicalMeta;
        return Buffer.from('raw_beauty_mannequin');
      });

      await orchestrator.generateStyle(sequence, manifest);

      // shot_005 styles from scratch; shot_007 reuses shot_005's exact cached styled_base.png; shot_009 styles with intraShotStyleReference
      expect(editSpy).toHaveBeenCalledTimes(2);
      expect((editSpy.mock.calls[1][6] as any)?.intraShotStyleReference?.toString()).toBe('styled_shot_005');
      editSpy.mockRestore();
    });

    it('runs post-video mid-frame QA check in generateMotion and retries once with repairPromptDelta when QA fails', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { VisualQAGate } = await import('../src/pipeline/visual-qa-gate');

      const mockLLM = {
        apiKey: 'test',
        generateText: vi.fn().mockResolvedValue('Optimized motion prompt'),
        generateObject: vi.fn(),
      };
      const mockVideoProvider = {
        generateVideo: vi
          .fn()
          .mockResolvedValueOnce('/tmp/raw_attempt_1.mp4')
          .mockResolvedValueOnce('/tmp/raw_attempt_2.mp4'),
      };

      const orchestrator = new DirectorOrchestrator(
        mockLLM as any,
        undefined,
        undefined,
        mockVideoProvider as any,
        {
          outputDir: '/tmp/test_video_qa',
          movieId: 'movie-video-qa',
          qaEnabled: true,
        }
      );

      vi.spyOn(orchestrator as any, 'extractVideoMidFrames').mockResolvedValue([
        Buffer.from('frame_25'),
        Buffer.from('frame_50'),
        Buffer.from('frame_75'),
      ]);
      vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot').mockResolvedValue(
        '/tmp/test_video_qa/movie-video-qa/director/shots/shot_005/final_shot.mp4'
      );

      const qaSpy = vi
        .spyOn(VisualQAGate.prototype, 'inspectVideoClipFrames')
        .mockResolvedValueOnce({
          passed: false,
          noFourthWallBreak: false,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          defects: ['MILLER turns eyes directly into camera lens at 50% duration'],
          repairPromptDelta: 'Keep MILLER head and eyes locked 3/4 toward frame_left; NEVER look into the camera lens.',
          score: 35,
          confidence: 0.95,
        })
        .mockResolvedValueOnce({
          passed: true,
          noFourthWallBreak: true,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          defects: [],
          repairPromptDelta: null,
          score: 96,
          confidence: 0.98,
        });

      const sequence: any = {
        movie_id: 'movie-video-qa',
        metadata: { title: 'Test', global_style: 'Noir' },
        characters: [{ id: 'MILLER', dna_prompt: 'Beige trench coat' }],
        locations: [],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'LOC_1',
            synopsis: 'Test scene',
            shots: [
              {
                shot_id: 'shot_005',
                shot_type: 'MS',
                subject: 'MILLER',
                look_direction: 'frame_left',
                camera_movement: 'static',
                target_duration_seconds: 4.0,
              },
            ],
          },
        ],
      };

      const manifest: any = {
        movie_id: 'movie-video-qa',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          {
            shot_id: 'shot_005',
            marker_name: 'F_05',
            marker_frame: 41,
            camera_name: 'CAM_MS_MILLER',
            beauty_path: 'shots/shot_005/beauty.png',
            depth_path: 'shots/shot_005/depth.png',
            metadata_path: 'shots/shot_005/metadata.json',
            styled_path: 'shots/shot_005/styled_base.png',
          },
        ],
      };

      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.readFile as any).mockImplementation(async (p: string) => {
        if (String(p).endsWith('metadata.json')) {
          return JSON.stringify({
            characters_in_frame: [{ character_id: 'MILLER', screen_side: 'center', posture: 'standing' }],
          });
        }
        return Buffer.from('styled_image');
      });

      await orchestrator.generateMotion(sequence, manifest);

      expect(qaSpy).toHaveBeenCalledTimes(2);
      expect(mockVideoProvider.generateVideo).toHaveBeenCalledTimes(2);
      const retryPrompt = mockVideoProvider.generateVideo.mock.calls[1][1];
      expect(retryPrompt).toContain('[VIDEO QA REPAIR LOCK]');
      expect(retryPrompt).toContain('Keep MILLER head and eyes locked 3/4 toward frame_left');
      qaSpy.mockRestore();
    });

    it('computeDialogueAutoTrimWindow trims >=1.0s dead air with 0.25s/0.35s pads and leaves short tight takes untouched', async () => {
      const { computeDialogueAutoTrimWindow } = await import('../src/pipeline/director-orchestrator');

      // shot_039-like trailing dead air (1.83s saved tail)
      expect(
        computeDialogueAutoTrimWindow({ speechStartSec: 0.2, speechEndSec: 7.86, totalDurationSec: 10.04 })
      ).toEqual({ trimEndSec: 8.21 });

      // shot_015-like leading + trailing dead air (0.77s savedLead + 1.02s savedTail)
      expect(
        computeDialogueAutoTrimWindow({ speechStartSec: 1.02, speechEndSec: 8.67, totalDurationSec: 10.04 })
      ).toEqual({ trimStartSec: 0.77, trimEndSec: 9.02 });

      // Tight take with <1.0s total dead air stays untrimmed
      expect(
        computeDialogueAutoTrimWindow({ speechStartSec: 0.2, speechEndSec: 3.5, totalDurationSec: 4.04 })
      ).toEqual({});
    });

    it('allows up to 2 retries on single-char MCU fourth-wall failures, caps non-eyeline failures at 1 retry, and passes interactingCharacters to VideoQAGate', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { VisualQAGate } = await import('../src/pipeline/visual-qa-gate');

      const mockLLM = {
        apiKey: 'test',
        generateText: vi.fn().mockResolvedValue('Optimized motion prompt'),
        generateObject: vi.fn(),
      };
      const mockVideoProvider = {
        generateVideo: vi
          .fn()
          .mockResolvedValueOnce('/tmp/mcu_1.mp4')
          .mockResolvedValueOnce('/tmp/mcu_2.mp4')
          .mockResolvedValueOnce('/tmp/mcu_3.mp4')
          .mockResolvedValueOnce('/tmp/sub_1.mp4')
          .mockResolvedValueOnce('/tmp/sub_2.mp4')
          .mockResolvedValueOnce('/tmp/insert_1.mp4'),
      };
      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, mockVideoProvider as any, {
        outputDir: '/tmp/test_video_qa_retry',
        movieId: 'movie-video-qa-retry',
        qaEnabled: true,
      });

      vi.spyOn(orchestrator as any, 'extractVideoMidFrames').mockResolvedValue([Buffer.from('mid_frame')]);
      vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot').mockResolvedValue('/tmp/final.mp4');

      const qaSpy = vi
        .spyOn(VisualQAGate.prototype, 'inspectVideoClipFrames')
        // Shot 1 (MCU single-char fourth-wall break): fails attempt 1 + retry 1, passes retry 2 (3 calls total)
        .mockResolvedValueOnce({
          passed: false,
          noFourthWallBreak: false,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          noSubtitlesOrTextOverlays: true,
          stationaryPostureAndPositionPreserved: true,
          defects: ['DANIEL looks into lens in attempt 1'],
          repairPromptDelta: 'Look off-axis toward ELENA',
          score: 75,
          confidence: 0.9,
        })
        .mockResolvedValueOnce({
          passed: false,
          noFourthWallBreak: false,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          noSubtitlesOrTextOverlays: true,
          stationaryPostureAndPositionPreserved: true,
          defects: ['DANIEL glances into lens in attempt 2'],
          repairPromptDelta: 'Keep gaze off-axis toward frame right',
          score: 75,
          confidence: 0.9,
        })
        .mockResolvedValueOnce({
          passed: true,
          noFourthWallBreak: true,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          noSubtitlesOrTextOverlays: true,
          stationaryPostureAndPositionPreserved: true,
          defects: [],
          repairPromptDelta: null,
          score: 94,
          confidence: 0.95,
        })
        // Shot 2 (MS subtitle failure, noFourthWallBreak=true): capped at 1 retry (2 calls total)
        .mockResolvedValueOnce({
          passed: false,
          noFourthWallBreak: true,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          noSubtitlesOrTextOverlays: false,
          stationaryPostureAndPositionPreserved: true,
          defects: ['Burned-in subtitle text'],
          repairPromptDelta: 'Keep clean frame',
          score: 75,
          confidence: 0.9,
        })
        .mockResolvedValueOnce({
          passed: false,
          noFourthWallBreak: true,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          noSubtitlesOrTextOverlays: false,
          stationaryPostureAndPositionPreserved: true,
          defects: ['Subtitle still present'],
          repairPromptDelta: 'Keep clean frame',
          score: 75,
          confidence: 0.9,
        })
        // Shot 3 (INSERT with interacting_characters): receives filtered interactingCharacters
        .mockResolvedValueOnce({
          passed: true,
          noFourthWallBreak: true,
          silentListenerMouthClosed: true,
          noDuplicateHumans: true,
          noSubtitlesOrTextOverlays: true,
          stationaryPostureAndPositionPreserved: true,
          defects: [],
          repairPromptDelta: null,
          score: 96,
          confidence: 0.97,
        });

      const sequence: any = {
        movie_id: 'movie-video-qa-retry',
        metadata: { title: 'Test', global_style: 'Natural' },
        characters: [
          { id: 'DANIEL', dna_prompt: 'Olive-tan skin, sweatpants' },
          { id: 'ELENA', dna_prompt: 'Forest-green cardigan' },
        ],
        locations: [],
        props: [{ id: 'GAUZE_PAD', prompt: 'White sterile gauze pad' }],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'BEDROOM',
            synopsis: 'Scene',
            shots: [
              { shot_id: 'shot_055', shot_type: 'MCU', subject: 'DANIEL', look_direction: 'frame_right', camera_movement: 'static', target_duration_seconds: 4 },
              { shot_id: 'shot_056', shot_type: 'MS', subject: 'DANIEL', look_direction: 'frame_right', camera_movement: 'static', target_duration_seconds: 4 },
              {
                shot_id: 'shot_037',
                shot_type: 'INSERT',
                subject: 'GAUZE_PAD',
                interacting_characters: ['ELENA', 'DANIEL'],
                visual_details: "Close-up on gauze pad: ELENA's fingers press the cotton.",
                camera_movement: 'static',
                target_duration_seconds: 3,
              },
            ],
          },
        ],
      };
      const manifest: any = {
        movie_id: 'movie-video-qa-retry',
        scene_id: 'scene_01',
        shots: [
          { shot_id: 'shot_055', beauty_path: 'shots/shot_055/beauty.png', depth_path: 'd', metadata_path: 'shots/shot_055/metadata.json', styled_path: 'shots/shot_055/styled_base.png' },
          { shot_id: 'shot_056', beauty_path: 'shots/shot_056/beauty.png', depth_path: 'd', metadata_path: 'shots/shot_056/metadata.json', styled_path: 'shots/shot_056/styled_base.png' },
          { shot_id: 'shot_037', beauty_path: 'shots/shot_037/beauty.png', depth_path: 'd', metadata_path: 'shots/shot_037/metadata.json', styled_path: 'shots/shot_037/styled_base.png' },
        ],
      };

      vi.mocked(fsSync.existsSync).mockReturnValue(true);
      vi.mocked((fsSync as any).statSync).mockReturnValue({ mtimeMs: 1000, size: 100 });
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.readFile as any).mockImplementation(async (p: string) => {
        const s = String(p);
        if (s.endsWith('shot_037/metadata.json')) {
          return JSON.stringify({ characters_in_frame: [], props_in_frame: [{ prop_id: 'GAUZE_PAD', screen_side: 'center' }] });
        }
        if (s.endsWith('metadata.json')) {
          return JSON.stringify({ characters_in_frame: [{ character_id: 'DANIEL', screen_side: 'left', posture: 'sitting' }] });
        }
        return Buffer.from('styled_img');
      });

      await orchestrator.generateMotion(sequence, manifest);

      expect(mockVideoProvider.generateVideo).toHaveBeenCalledTimes(6); // 3 (MCU fourth-wall) + 2 (MS subtitle) + 1 (INSERT)
      expect(qaSpy).toHaveBeenCalledTimes(6);
      expect(mockVideoProvider.generateVideo.mock.calls[2][1]).toContain('angled ~25 degrees off-axis toward frame right');
      expect(qaSpy.mock.calls[5][1].interactingCharacters).toEqual(['ELENA']);
      qaSpy.mockRestore();
    });

    it('splits long monologues (>10s / >28 words) at sentence boundaries and re-indexes shot_ids sequentially', async () => {
      const { splitLongMonologueShots } = await import('../src/pipeline/director-shotlist-generator');

      const rawShots: any[] = [
        {
          shot_id: 'shot_001',
          beat: 'beat_1_arrival',
          shot_type: 'WS',
          camera_movement: 'static',
          target_duration_seconds: 3.5,
          handle_pre_seconds: 0.5,
          handle_post_seconds: 0.5,
          transition_out: 'cut',
        },
        {
          shot_id: 'shot_002',
          beat: 'beat_1_arrival',
          shot_type: 'MCU',
          subject: 'MILLER',
          camera_movement: 'static',
          dialogue: {
            speaker_id: 'MILLER',
            text: 'See, fine phenolic and tartrate sediment in a forty-year-old Bordeaux settles by gravity at only three to four centimeters an hour. You drove through potholes for an hour until nine-thirty, and poured this at ten, so how come this wine is not mud?',
            emotion: 'sharp',
          },
          target_duration_seconds: 18.8,
          handle_pre_seconds: 0.25,
          handle_post_seconds: 0.35,
          transition_out: 'cut',
        },
      ];

      const split = splitLongMonologueShots(rawShots, 10.0, 28);
      expect(split.length).toBe(3);
      expect(split.map((s) => s.shot_id)).toEqual(['shot_001', 'shot_002', 'shot_003']);
      expect(split[1].shot_type).toBe('MCU');
      expect(split[2].shot_type).toBe('CU');
      expect(split[1].dialogue?.text).toContain('three to four centimeters an hour.');
      expect(split[2].dialogue?.text).toContain('You drove through potholes');
      expect(split[1].target_duration_seconds).toBeLessThanOrEqual(10.0);
      expect(split[2].target_duration_seconds).toBeLessThanOrEqual(10.0);
    });

    it('validates and fuzzy-corrects nonexistent ActionZone and prop IDs in ShotValidator when set inventory is provided', async () => {
      const { ShotValidator } = await import('../src/pipeline/shot-validator');
      const validator = new ShotValidator(
        ['MILLER'],
        ['PROP_DECANTER', 'PROP_NOTEPAD'],
        undefined,
        undefined,
        undefined,
        undefined,
        undefined,
        ['sideboard_zone', { id: 'archway_zone', furniture: 'archway' } as any, 'head_seat_zone'],
        ['PROP_DECANTER', 'PROP_NOTEPAD']
      );

      const shot: any = {
        shot_id: 'shot_005',
        beat: 'beat_1',
        shot_type: 'MCU',
        subject: 'MILLER',
        blocking_anchor: 'sideboard_zon', // typo for sideboard_zone
        camera_movement: 'static',
        visual_details: 'Miller stands by the sideboard.',
        target_duration_seconds: 4.0,
      };

      const res = await validator.validate([shot]);

      expect(shot.blocking_anchor).toBe('sideboard_zone');
      expect(res.issues.some((i) => i.field === 'blocking_anchor' && i.auto_fixed)).toBe(true);
    });

    it('collapses MannequinEditor 3-pass style chain to 1 pass for single-character coverage when stylePasses="auto" and attaches intraShotStyleReference in Pass 1', async () => {
      const { MannequinEditor } = await import('../src/pipeline/mannequin-editor');
      const mockImageProvider = {
        editMannequin: vi.fn().mockResolvedValue(Buffer.from('pass1_styled_img')),
      };
      const editor = new MannequinEditor(mockImageProvider as any);

      const cutbackPlate = Buffer.from('prior_same_camera_plate');
      const blenderMeta = {
        characters_in_frame: [
          {
            character_id: 'MILLER',
            mannequin_color: 'green',
            screen_side: 'center',
            facing_direction: 'three-quarter front-left',
            box_2d: [0.25, 0.1, 0.75, 0.95],
            posture: 'standing',
          },
        ],
      };
      const scene: any = { scene_id: 'scene_01', location_id: 'LOC_1', shots: [] };
      const sequence: any = {
        movie_id: 'm1',
        characters: [{ id: 'MILLER', dna_prompt: 'Rumpled trench coat' }],
        props: [],
        locations: [],
        scenes: [scene],
      };
      const shot: any = {
        shot_id: 'shot_031',
        shot_type: 'MCU',
        subject: 'MILLER',
        visual_details: 'Medium close-up of Miller',
      };

      const result = await editor.editShot(
        Buffer.from('raw_beauty'),
        blenderMeta,
        scene,
        sequence,
        shot,
        new Map([['MILLER', Buffer.from('miller_sheet')]]),
        {
          stylePasses: 'auto',
          intraShotStyleReference: cutbackPlate,
          qaEnabled: false,
        } as any
      );

      expect(result.toString()).toBe('pass1_styled_img');
      // Only Pass 1 ran (Passes 2 and 3 collapsed because single-char coverage with cutback plate)
      expect(mockImageProvider.editMannequin).toHaveBeenCalledTimes(1);
      const [, inputRefs, promptArg] = mockImageProvider.editMannequin.mock.calls[0];
      expect(inputRefs.map((b: Buffer) => b.toString())).toContain('prior_same_camera_plate');
      expect(promptArg).toContain('[CAMERA CUTBACK & PLATE CONTINUITY LOCK]');
    });

    it('rebuilds final_movie.mp4 by default during single-shot generateMotion unless assembleMovie is false', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const mockLLM = {
        apiKey: 'test',
        generateText: vi.fn().mockResolvedValue('Optimized motion prompt'),
        generateObject: vi.fn(),
      };
      const mockVideoProvider = {
        generateVideo: vi.fn().mockResolvedValue('/tmp/raw_single_shot.mp4'),
      };

      const orchestrator = new DirectorOrchestrator(
        mockLLM as any,
        undefined,
        undefined,
        mockVideoProvider as any,
        {
          outputDir: '/tmp/test_single_shot_motion',
          movieId: 'movie-single-shot',
          qaEnabled: false,
        }
      );

      const assembleShotSpy = vi
        .spyOn((orchestrator as any).shotAssembler, 'assembleShot')
        .mockResolvedValue('/tmp/test_single_shot_motion/movie-single-shot/director/shots/shot_005/final_shot.mp4');

      const sequence: any = {
        movie_id: 'movie-single-shot',
        metadata: { title: 'Test', global_style: 'Noir' },
        characters: [{ id: 'MILLER', dna_prompt: 'Beige trench coat' }],
        locations: [],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'LOC_1',
            synopsis: 'Test scene',
            shots: [
              {
                shot_id: 'shot_005',
                shot_type: 'MS',
                subject: 'MILLER',
                camera_movement: 'static',
                target_duration_seconds: 4.0,
              },
            ],
          },
        ],
      };

      const manifest: any = {
        movie_id: 'movie-single-shot',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          {
            shot_id: 'shot_005',
            marker_name: 'F_05',
            marker_frame: 41,
            camera_name: 'CAM_MS_MILLER',
            beauty_path: 'shots/shot_005/beauty.png',
            depth_path: 'shots/shot_005/depth.png',
            metadata_path: 'shots/shot_005/metadata.json',
            styled_path: 'shots/shot_005/styled_base.png',
          },
        ],
      };

      const writtenPaths: string[] = [];
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockImplementation(async (p: string) => {
        writtenPaths.push(String(p));
      });
      (fs.readFile as any).mockImplementation(async (p: string) => {
        if (String(p).endsWith('metadata.json')) {
          return JSON.stringify({
            characters_in_frame: [{ character_id: 'MILLER', screen_side: 'center', posture: 'standing' }],
          });
        }
        return Buffer.from('styled_image');
      });

      const returnedPath = await orchestrator.generateMotion(sequence, manifest, { shotId: 'shot_005' });
      expect(assembleShotSpy).toHaveBeenCalledTimes(1);
      expect(writtenPaths.some((p) => p.endsWith('concat_list_final.txt'))).toBe(true);
      expect(returnedPath).toContain('final_movie.mp4');

      writtenPaths.length = 0;
      const skippedMoviePath = await orchestrator.generateMotion(sequence, manifest, {
        shotId: 'shot_005',
        assembleMovie: false,
      });
      expect(writtenPaths.some((p) => p.endsWith('concat_list_final.txt'))).toBe(false);
      expect(skippedMoviePath).toContain('shots/shot_005/final_shot.mp4');
    });

    it('normalizes stationary-actor shots with minor camera creep (e.g. shot_015 dolly_in) to single-frame static so flf2v never receives mismatched edge-prop end frames', async () => {
      const { DirectorOrchestrator, hasSignificantShotTransition } = await import(
        '../src/pipeline/director-orchestrator'
      );
      const mockLLM = {
        apiKey: 'test',
        generateText: vi.fn().mockResolvedValue('Optimized motion prompt'),
        generateObject: vi.fn(),
      };
      const mockVideoProvider = {
        generateVideo: vi.fn().mockResolvedValue('/tmp/raw_shot_015.mp4'),
      };

      const orchestrator = new DirectorOrchestrator(
        mockLLM as any,
        undefined,
        undefined,
        mockVideoProvider as any,
        {
          outputDir: '/tmp/test_stationary_creep',
          movieId: 'movie-stationary',
          qaEnabled: false,
        }
      );

      vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot').mockResolvedValue(
        '/tmp/test_stationary_creep/movie-stationary/director/shots/shot_015/final_shot.mp4'
      );

      const startMeta = {
        characters_in_frame: [
          {
            character_id: 'JULIAN',
            screen_side: 'center',
            posture: 'sitting',
            box_2d: [0.2664, 0.2016, 0.6617, 1.0],
          },
        ],
      };
      const endMetaStationary = {
        characters_in_frame: [
          {
            character_id: 'JULIAN',
            screen_side: 'center',
            posture: 'sitting',
            box_2d: [0.2146, 0.1172, 0.6948, 1.0],
          },
        ],
      };
      const endMetaWalking = {
        characters_in_frame: [
          {
            character_id: 'JULIAN',
            screen_side: 'right',
            posture: 'standing',
            box_2d: [0.65, 0.15, 0.85, 0.98],
          },
        ],
      };

      const shot015: any = {
        shot_id: 'shot_015',
        beat: 'lock_in_transit',
        shot_type: 'MS',
        subject: 'JULIAN',
        camera_movement: 'dolly_in',
        camera: { shot_type: 'MS', camera_movement: 'dolly_in' },
        target_duration_seconds: 10.28,
      };
      const scene: any = {
        scene_id: 'scene_01',
        location_id: 'LOC_1',
        synopsis: 'Test scene',
        world_states: [
          {
            beat_id: 'lock_in_transit',
            actors: { JULIAN: { zone: 'table_head_zone', posture: 'sitting' } },
          },
        ],
        shots: [shot015],
      };

      expect(hasSignificantShotTransition(shot015, scene, startMeta, undefined, endMetaStationary)).toBe(false);
      expect(hasSignificantShotTransition(shot015, scene, startMeta, undefined, endMetaWalking)).toBe(true);

      const sequence: any = {
        movie_id: 'movie-stationary',
        metadata: { title: 'Test', global_style: 'Noir' },
        characters: [{ id: 'JULIAN', dna_prompt: 'Charcoal blazer' }],
        locations: [],
        props: [],
        scenes: [scene],
      };
      const manifest: any = {
        movie_id: 'movie-stationary',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          {
            shot_id: 'shot_015',
            marker_name: 'shot_015',
            marker_frame: 141,
            end_frame: 150,
            camera_name: 'CAM_MS_JULIAN',
            beauty_path: 'shots/shot_015/beauty.png',
            depth_path: 'shots/shot_015/depth.png',
            metadata_path: 'shots/shot_015/metadata.json',
            beauty_end_path: 'shots/shot_015/beauty_end.png',
            depth_end_path: 'shots/shot_015/depth_end.png',
            metadata_end_path: 'shots/shot_015/metadata_end.json',
            styled_path: 'shots/shot_015/styled_base.png',
            styled_end_path: 'shots/shot_015/styled_end.png',
          },
        ],
      };

      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.unlink as any).mockResolvedValue(undefined);
      (fs.readFile as any).mockImplementation(async (p: string) => {
        if (String(p).endsWith('metadata.json')) return JSON.stringify(startMeta);
        if (String(p).endsWith('metadata_end.json')) return JSON.stringify(endMetaStationary);
        return Buffer.from('styled_frame_buf');
      });

      await orchestrator.generateMotion(sequence, manifest, { shotId: 'shot_015', assembleMovie: false });
      expect(shot015.camera_movement).toBe('static');
      expect(manifest.shots[0].styled_end_path).toBeUndefined();
      // Video provider must NOT receive a second (end) frame buffer
      const videoCall = mockVideoProvider.generateVideo.mock.calls[0];
      expect(videoCall[3]).toBeUndefined();

      // Single-frame render in manifest (end_frame: null, beauty_end_path: null) with non-static camera_movement (e.g. shot_016 tracking_left)
      // must also be normalized to static so LTX 2.5 never synthesizes an artificial arc/orbit shot.
      const shot016SingleFrame: any = {
        shot_id: 'shot_016',
        beat: 'lock_in_transit',
        shot_type: 'MWS',
        subject: 'JULIAN',
        camera_movement: 'tracking_left',
        camera: { shot_type: 'MWS', camera_movement: 'tracking_left' },
        target_duration_seconds: 10.28,
      };
      scene.shots = [shot015, shot016SingleFrame];
      manifest.shots.push({
        shot_id: 'shot_016',
        marker_name: 'shot_016',
        marker_frame: 151,
        mid_frame: null,
        end_frame: null,
        camera_name: 'CAM_MWS_JULIAN',
        beauty_path: 'shots/shot_016/beauty.png',
        depth_path: 'shots/shot_016/depth.png',
        metadata_path: 'shots/shot_016/metadata.json',
        beauty_mid_path: null,
        beauty_end_path: null,
        metadata_mid_path: null,
        metadata_end_path: null,
        styled_path: 'shots/shot_016/styled_base.png',
      });

      await orchestrator.generateMotion(sequence, manifest, { shotId: 'shot_016', assembleMovie: false });
      expect(shot016SingleFrame.camera_movement).toBe('static');
      expect(shot016SingleFrame.camera.camera_movement).toBe('static');
    });

    it('routes silent inserts and reaction cutaways to silentVideoModel while keeping speaking shots on primary videoModel', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const mockLlm: any = {
        generateText: vi.fn().mockResolvedValue('Optimized motion prompt'),
        generateObject: vi.fn(),
      };
      const primaryOmniProvider: any = {
        generateVideo: vi.fn().mockResolvedValue('/tmp/test_silent_routing/omni_video.mp4'),
      };
      const localLtxSilentProvider: any = {
        generateVideo: vi.fn().mockResolvedValue('/tmp/test_silent_routing/ltx_silent_video.mp4'),
      };

      const orchestrator = new DirectorOrchestrator(mockLlm, undefined, undefined, primaryOmniProvider, {
        outputDir: '/tmp/test_silent_routing',
        movieId: 'movie-hybrid-video',
        videoModel: 'gemini-omni-1.2-flash' as any,
        silentVideoModel: 'ltx-2.5' as any,
        silentVideoProvider: localLtxSilentProvider,
        qaEnabled: false,
      });
      (orchestrator as any).shotAssembler = {
        assembleShot: vi.fn().mockResolvedValue(undefined),
      };

      const speakingShot: any = {
        shot_id: 'shot_003',
        beat: 'beat_1',
        shot_type: 'MCU',
        subject: 'MILLER',
        camera_movement: 'static',
        target_duration_seconds: 8.0,
        dialogue: {
          speaker_id: 'MILLER',
          text: 'Awful storm out there, Mr. Vance. The Medical Examiner just finished downstairs.',
        },
      };
      const silentReactionShot: any = {
        shot_id: 'shot_008',
        beat: 'beat_1',
        shot_type: 'MCU',
        subject: 'MILLER',
        camera_movement: 'static',
        target_duration_seconds: 3.0,
      };
      const silentMovingWalkShot: any = {
        shot_id: 'shot_009',
        beat: 'beat_1',
        end_beat: 'beat_2',
        shot_type: 'MWS',
        subject: 'MILLER',
        camera_movement: 'pan_left',
        target_duration_seconds: 5.0,
      };
      const silentPropInsertShot: any = {
        shot_id: 'shot_035',
        beat: 'beat_2',
        shot_type: 'CU',
        subject: 'CRYSTAL_DECANTER',
        camera_movement: 'static',
        target_duration_seconds: 2.5,
      };

      const sequence: any = {
        movie_id: 'movie-hybrid-video',
        metadata: { title: 'Test', global_style: 'Noir' },
        characters: [{ id: 'MILLER', dna_prompt: 'Tan trench coat' }],
        locations: [{ id: 'ARTHUR_S_DINING_ROOM', location_prompt: 'Formal dining room' }],
        props: [{ id: 'CRYSTAL_DECANTER', prompt: 'Crystal decanter' }],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'ARTHUR_S_DINING_ROOM',
            shots: [speakingShot, silentReactionShot, silentMovingWalkShot, silentPropInsertShot],
          },
        ],
      };

      const manifest: any = {
        movie_id: 'movie-hybrid-video',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [speakingShot, silentReactionShot, silentMovingWalkShot, silentPropInsertShot].map((s, idx) => ({
          shot_id: s.shot_id,
          marker_name: s.shot_id,
          marker_frame: idx * 10 + 1,
          end_frame: s.shot_id === 'shot_009' ? idx * 10 + 10 : null,
          camera_name: `CAM_${s.shot_id}`,
          beauty_path: `shots/${s.shot_id}/beauty.png`,
          depth_path: `shots/${s.shot_id}/depth.png`,
          metadata_path: `shots/${s.shot_id}/metadata.json`,
          beauty_end_path: s.shot_id === 'shot_009' ? `shots/${s.shot_id}/beauty_end.png` : null,
          metadata_end_path: s.shot_id === 'shot_009' ? `shots/${s.shot_id}/metadata_end.json` : null,
          styled_path: `shots/${s.shot_id}/styled_base.png`,
          styled_end_path: s.shot_id === 'shot_009' ? `shots/${s.shot_id}/styled_end.png` : undefined,
        })),
      };

      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.readFile as any).mockImplementation(async (p: string) => {
        if (String(p).endsWith('metadata.json')) {
          return JSON.stringify({
            characters_in_frame: String(p).includes('shot_035')
              ? []
              : [{ character_id: 'MILLER', screen_side: 'right', posture: 'standing', camera_local: { x_local: 1.5, z_local: -3.5 } }],
          });
        }
        if (String(p).endsWith('metadata_end.json')) {
          return JSON.stringify({
            characters_in_frame: [
              { character_id: 'MILLER', screen_side: 'left', posture: 'standing', camera_local: { x_local: -1.2, z_local: -2.4 } },
            ],
          });
        }
        return Buffer.from('styled_frame_buf');
      });

      await orchestrator.generateMotion(sequence, manifest, {
        shotId: 'shot_003,shot_008,shot_009,shot_035',
        assembleMovie: false,
      });

      // Speaking shot (shot_003) AND silent moving-character transition (shot_009) use primary Omni provider;
      // only static silent shots (shot_008, shot_035) route to local LTX provider
      expect(primaryOmniProvider.generateVideo).toHaveBeenCalledTimes(2);
      expect(localLtxSilentProvider.generateVideo).toHaveBeenCalledTimes(2);
      expect(primaryOmniProvider.generateVideo.mock.calls[0][2].hasDialogue).toBe(true);
      expect(primaryOmniProvider.generateVideo.mock.calls[1][2].hasDialogue).toBe(false);
      expect(primaryOmniProvider.generateVideo.mock.calls[1][2].lastFrame).toBeDefined();
      expect(localLtxSilentProvider.generateVideo.mock.calls[0][2].hasDialogue).toBe(false);
      expect(localLtxSilentProvider.generateVideo.mock.calls[1][2].hasDialogue).toBe(false);
    });

    it('excludes voice_only characters from ContinuityStateMachine actors and prevents CoverageValidator from injecting reaction close-ups for voice_only callers', async () => {
      const { ContinuityStateMachine } = await import('../src/pipeline/continuity-state');
      const { CoverageValidator } = await import('../src/pipeline/coverage-validator');

      const characters = [
        { id: 'DANA', dna_prompt: 'FBI analyst', presence: 'on_camera' as const },
        { id: 'VANCE', dna_prompt: 'Off-screen character (voice only)', presence: 'voice_only' as const },
      ];
      const beats: any[] = [
        {
          beat_id: 'part1_open_line',
          characters: ['DANA', 'VANCE'],
          blocking: [
            { character: 'DANA', start_zone: 'actor_a_office_desk_2p_zone', end_zone: 'actor_a_office_desk_2p_zone', posture: 'seated' },
          ],
          action_blocks: ['@DANA sits at {actor_a_office_desk_2p_zone}.'],
          props: ['SPEAKERPHONE'],
        },
      ];
      const zones: any[] = [
        { id: 'actor_a_office_desk_2p_zone', posture: 'seated', furniture: 'console desk' },
      ];
      const props: any[] = [
        { id: 'SPEAKERPHONE', prompt: 'Tactical speakerphone', placement: 'surface({actor_a_office_desk_2p_zone}, left)' },
      ];

      const sm = new ContinuityStateMachine(beats, zones, props, characters);
      const state = sm.getState('part1_open_line')!;
      expect(state.actors.has('DANA')).toBe(true);
      expect(state.actors.has('VANCE')).toBe(false);

      const validator = new CoverageValidator(undefined, undefined, sm);
      const sequence: any = {
        movie_id: 'voice-only-test',
        metadata: { title: 'Sixty Cycles Down', global_style: 'Cinematic' },
        characters,
        locations: [{ id: 'FBI_LISTENING_POST', location_prompt: 'Subterranean listening post' }],
        props,
        scenes: [
          {
            scene_id: 'scene_1',
            location_id: 'FBI_LISTENING_POST',
            beats: [{ beat_id: 'part1_open_line', description: 'Dana negotiates with Vance over speakerphone' }],
            shots: [
              {
                shot_id: 'shot_001',
                beat: 'part1_open_line',
                shot_type: 'WS',
                camera: { shot_type: 'WS', focal_length_mm: 24, aperture: 'f/4.0', camera_movement: 'Static', angle: 'frontal' },
                subject: 'room.center',
                visual_details: 'Wide establishing shot of the listening post with Dana at the desk.',
                target_duration_seconds: 4,
              },
              {
                shot_id: 'shot_002',
                beat: 'part1_open_line',
                shot_type: 'MCU',
                camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.0', camera_movement: 'Static', angle: 'frontal' },
                subject: 'SPEAKERPHONE',
                visual_details: 'Medium close-up on the encrypted speakerphone.',
                dialogue: { speaker_id: 'VANCE', text: 'Four million euros by twelve-thirty, or the boy suffocates in this cellar.' },
                target_duration_seconds: 5,
              },
              {
                shot_id: 'shot_003',
                beat: 'part1_open_line',
                shot_type: 'MCU',
                camera: { shot_type: 'MCU', focal_length_mm: 50, aperture: 'f/2.0', camera_movement: 'Static', angle: 'frontal' },
                subject: 'DANA',
                visual_details: 'Medium close-up of Dana seated at the console desk.',
                dialogue: { speaker_id: 'DANA', text: 'Your signal is bouncing through Lyon, Vance, but your mains hum says 60 Hertz—you are inside this building.' },
                target_duration_seconds: 6,
              },
              {
                shot_id: 'shot_004',
                beat: 'part1_open_line',
                shot_type: 'CU',
                camera: { shot_type: 'CU', focal_length_mm: 85, aperture: 'f/2.0', camera_movement: 'Static', angle: '3q_frontal_left' },
                subject: 'VANCE',
                dramatic_role: 'reaction',
                visual_details: "Tight reaction close-up on VANCE: their casual composure stiffens and freezes mid-motion as DANA's words land.",
                target_duration_seconds: 2.5,
              },
            ],
          },
        ],
      };

      const { sequence: validated } = await validator.validate(sequence);
      const outShots = validated.scenes[0].shots;
      const vanceSubjectShots = outShots.filter((s: any) => s.subject === 'VANCE');
      expect(vanceSubjectShots).toHaveLength(0);
    });
  });

  describe('Off-Screen Voice-Over Dialogue Decoupling & Speakerphone Filter', () => {
    it('strips off-screen dialogue from buildDirectorVideoPrompt and locks on-screen listener lips in shot_004 and shot_007', async () => {
      const {
        buildDirectorVideoPrompt,
        isDialogueSpeakerVisibleInShot,
        shouldApplySpeakerphoneFilter,
      } = await import('../src/pipeline/director-orchestrator.js');

      const sequence: any = {
        movie_id: 'sixty-cycles-vo-test',
        metadata: { title: 'Sixty Cycles Down', global_style: 'Cinematic thriller' },
        characters: [
          {
            id: 'DANA',
            sex: 'female',
            age: '40s',
            dna_prompt: 'Seated FBI acoustic analyst wearing charcoal cardigan',
            presence: 'on_screen',
          },
          {
            id: 'VANCE',
            sex: 'male',
            age: '40s',
            dna_prompt: 'Off-screen kidnapper speaking over encrypted speakerphone',
            voice_profile: 'Filtered baritone over speakerphone',
            presence: 'voice_only',
          },
        ],
        locations: [
          {
            id: 'FBI_LISTENING_POST',
            name: 'FBI Listening Post',
            location_prompt: 'Subterranean acoustic bunker',
          },
        ],
        props: [
          {
            id: 'SPEAKERPHONE',
            prompt: 'Matte-black encrypted tactical speakerphone unit on desk',
          },
        ],
        scenes: [],
      };

      const scene: any = {
        scene_id: 'scene_1',
        location_id: 'FBI_LISTENING_POST',
        world_states: [
          {
            beat_id: 'part1_open_line',
            actors: { DANA: { zone: 'desk_chair_zone', posture: 'seated' } },
          },
        ],
        shots: [],
      };

      const shot004: any = {
        shot_id: 'shot_004',
        beat: 'part1_open_line',
        shot_type: 'MCU',
        subject: 'DANA',
        camera_movement: 'static',
        lens_mm: 50,
        target_duration_seconds: 9.0,
        visual_details: 'Medium close-up of Dana seated at the console desk listening intently.',
        dialogue: {
          speaker_id: 'VANCE',
          text: 'Four million euros in Monero by twelve-thirty, or the boy suffocates in this cellar.',
          emotion: 'cold, impatient',
        },
      };

      const shot004CharsInFrame = [
        {
          character_id: 'DANA',
          screen_side: 'center',
          posture: 'sitting',
          facing_direction: 'facing front-left towards camera',
        },
      ];

      expect(isDialogueSpeakerVisibleInShot(shot004, sequence, shot004CharsInFrame)).toBe(false);
      expect(
        shouldApplySpeakerphoneFilter(
          shot004,
          scene,
          sequence,
          sequence.characters.find((c: any) => c.id === 'VANCE')
        )
      ).toBe(true);

      const prompt004 = buildDirectorVideoPrompt(shot004, scene, sequence, {
        videoModel: 'ltx-2.5',
        charactersInFrame: shot004CharsInFrame,
      });

      expect(prompt004).not.toContain('Immediate dialogue delivery from Frame 1');
      expect(prompt004).not.toContain('visibly articulating the spoken line');
      expect(prompt004).not.toContain('Four million euros in Monero');
      expect(prompt004).toContain('SILENT LISTENER LOCK: DANA');
      expect(prompt004).toContain('No dialogue. There is no spoken audio in this shot. Ambient room tone only.');

      const shot007: any = {
        shot_id: 'shot_007',
        beat: 'part1_open_line',
        shot_type: 'MCU',
        subject: 'SPEAKERPHONE',
        camera_movement: 'static',
        lens_mm: 50,
        target_duration_seconds: 8.5,
        visual_details: 'Close-up of the encrypted speakerphone unit on the desk.',
        dialogue: {
          speaker_id: 'VANCE',
          text: 'You have eight minutes left, Agent Cole.',
          emotion: 'menacing',
        },
      };

      const prompt007 = buildDirectorVideoPrompt(shot007, scene, sequence, {
        videoModel: 'ltx-2.5',
        charactersInFrame: [],
      });

      expect(prompt007).toContain('[CHARACTER INVENTORY: 0 HUMANS IN FRAME]');
      expect(prompt007).not.toContain('Immediate dialogue delivery from Frame 1');
      expect(prompt007).not.toContain('You have eight minutes left');
      expect(prompt007).toContain('No dialogue. There is no spoken audio in this shot. Ambient room tone only.');
    });

    it('generates expressive VO via LTX 2.5 vocal-booth pass (360p) + Chatterbox convertVoice, discards booth video, and routes visual shot to silent video model', async () => {
      const { DirectorOrchestrator, buildVocalPerformanceVideoPrompt } = await import(
        '../src/pipeline/director-orchestrator.js'
      );

      const mockSeq = {
        movie_id: 'vo-motion-test',
        metadata: { title: 'VO Motion Test', global_style: 'Noir' },
        characters: [
          {
            id: 'DANA',
            dna_prompt: 'Seated FBI analyst',
            voice_ref_wav: 'voices/dana.wav',
            presence: 'on_screen',
          },
          {
            id: 'VANCE',
            sex: 'male',
            age: '40s',
            dna_prompt: 'Off-screen character (voice only)',
            voice_profile: 'Compressed metallic baritone',
            engine: 'Arrogant mercenary control',
            voice_ref_wav: 'voices/vance.wav',
            presence: 'voice_only',
          },
        ],
        locations: [{ id: 'FBI_LISTENING_POST', location_prompt: 'Listening post' }],
        props: [{ id: 'SPEAKERPHONE', prompt: 'Encrypted speakerphone' }],
        scenes: [
          {
            scene_id: 's1',
            location_id: 'FBI_LISTENING_POST',
            shots: [
              {
                shot_id: 'shot_004',
                beat: 'part1_open_line',
                shot_type: 'MCU',
                subject: 'DANA',
                camera_movement: 'static',
                visual_details: 'Dana listens to the speakerphone.',
                target_duration_seconds: 4.0,
                dialogue: {
                  speaker_id: 'VANCE',
                  text: 'Four million euros in Monero by twelve-thirty, or the boy suffocates in this cellar.',
                  emotion: 'cold, condescending',
                },
              },
            ],
          },
        ],
      };

      const voPromptPreview = buildVocalPerformanceVideoPrompt(
        mockSeq.scenes[0].shots[0] as any,
        mockSeq.characters[1] as any,
        7.5
      );
      expect(voPromptPreview).toContain('[AUDIO & ON-SCREEN SPEECH]');
      expect(voPromptPreview).toContain('Four million euros in Monero by twelve-thirty, or the boy suffocates in this cellar.');
      expect(voPromptPreview).toContain('cold, condescending');
      expect(voPromptPreview).toContain('Compressed metallic baritone');

      const mockManifest = {
        movie_id: 'vo-motion-test',
        scene_id: 's1',
        shots: [
          {
            shot_id: 'shot_004',
            beauty_path: 'renders/s1/shot_004/beauty.png',
            depth_path: 'renders/s1/shot_004/depth.png',
            styled_path: 'shots/shot_004/styled_base.png',
            metadata_path: 'renders/s1/shot_004/metadata.json',
          },
        ],
      };

      vi.mocked(fsSync.existsSync).mockReturnValue(true);
      vi.mocked(fs.readFile).mockImplementation(async (p: any) => {
        const s = p.toString();
        if (s.includes('director_sequence.json')) return JSON.stringify(mockSeq);
        if (s.includes('render_manifest.json')) return JSON.stringify(mockManifest);
        if (s.includes('metadata.json')) {
          return JSON.stringify({
            characters_in_frame: [{ character_id: 'DANA', screen_side: 'center', posture: 'sitting' }],
          });
        }
        return Buffer.from('fake-img-buf');
      });
      vi.mocked(fs.writeFile).mockResolvedValue(undefined);
      vi.mocked(fs.copyFile).mockResolvedValue(undefined);
      vi.mocked(fs.mkdir).mockResolvedValue(undefined as any);
      const unlinkSpy = vi.mocked(fs.unlink).mockResolvedValue(undefined);

      const mockMainVideoProvider = {
        generateVideo: vi.fn().mockResolvedValue('output/comfy_assets/ltx2.5_flf2v_00299_.mp4'),
        close: vi.fn(),
      };
      const mockSilentVideoProvider = {
        generateVideo: vi.fn().mockResolvedValue('output/comfy_assets/ltx2.5_flf3v_00074_.mp4'),
        close: vi.fn(),
      };
      const mockAudioProvider = {
        convertVoice: vi.fn().mockResolvedValue('/tmp/video_vc.mp3'),
        convertAudioVoice: vi.fn().mockResolvedValue('/tmp/audio_vc.flac'),
        generateTTS: vi.fn().mockResolvedValue(Buffer.from('raw-tts-bytes')),
        generateSpeech: vi.fn().mockResolvedValue('/tmp/tts.mp3'),
        generateAmbientAudio: vi.fn(),
        close: vi.fn(),
      };

      const mockLLM = {
        apiKey: 'test-key',
        generateText: vi.fn(),
        generateObject: vi.fn(),
      };

      const orchestrator = new DirectorOrchestrator(
        mockLLM as any,
        undefined,
        mockAudioProvider as any,
        mockMainVideoProvider as any,
        {
          outputDir: '/tmp/out',
          movieId: 'vo-motion-test',
          videoModel: 'ltx-2.5' as any,
          silentVideoProvider: mockSilentVideoProvider as any,
          silentVideoModel: 'ltx-2.5' as any,
          qaEnabled: false,
        }
      );

      vi.spyOn(orchestrator as any, 'hasAudioStream').mockResolvedValue(true);
      vi.spyOn((orchestrator as any).shotAssembler, 'getAudioDurationSeconds').mockResolvedValue(8.0);
      const assembleSpy = vi
        .spyOn((orchestrator as any).shotAssembler, 'assembleShot')
        .mockResolvedValue('/tmp/out/shots/shot_004/final_shot.mp4');
      const optSpy = vi
        .spyOn((orchestrator as any).promptOptimizer, 'optimizeVideoPrompt')
        .mockImplementation(async (prompt: any) => prompt);

      await orchestrator.generateMotion(mockSeq as any, mockManifest as any, { shotId: 'shot_004' });

      // 1. Runs LTX 2.5 vocal-booth pass at 360p with hasDialogue: true
      expect(mockMainVideoProvider.generateVideo).toHaveBeenCalledTimes(1);
      expect(mockMainVideoProvider.generateVideo).toHaveBeenCalledWith(
        expect.any(Buffer),
        expect.stringContaining('[AUDIO & ON-SCREEN SPEECH]'),
        expect.objectContaining({
          hasDialogue: true,
          lockToStartFrame: true,
          resolution: '360p',
        })
      );

      // 2. Extracts and converts voice from the vocal-booth video via Chatterbox convertVoice, then deletes the throwaway video
      expect(mockAudioProvider.convertVoice).toHaveBeenCalledWith(
        expect.stringMatching(/\/output\/comfy_assets\/ltx2\.5_flf2v_00299_\.mp4$/),
        expect.stringContaining('vance.wav')
      );
      expect(mockAudioProvider.convertVoice.mock.calls[0][0]).not.toContain(
        '/tmp/out/vo-motion-test/director/output/comfy_assets'
      );
      expect(unlinkSpy).toHaveBeenCalledWith(
        expect.stringMatching(/\/output\/comfy_assets\/ltx2\.5_flf2v_00299_\.mp4$/)
      );
      expect(mockAudioProvider.generateTTS).not.toHaveBeenCalled();

      // 3. Routes the actual visual shot (shot_004 of DANA listening) to silentVideoProvider with hasDialogue: false
      expect(mockSilentVideoProvider.generateVideo).toHaveBeenCalledTimes(1);
      expect(mockSilentVideoProvider.generateVideo).toHaveBeenCalledWith(
        expect.any(Buffer),
        expect.stringContaining('No dialogue. There is no spoken audio in this shot.'),
        expect.objectContaining({
          hasDialogue: false,
          lockToStartFrame: true,
          durationSeconds: 8.0,
        })
      );

      // 4. Visual shot PromptOptimizer call receives hasDialogue: false and no quoted off-screen dialogue
      expect(optSpy).toHaveBeenLastCalledWith(
        expect.stringContaining('Seated characters keep both hands completely empty and resting naturally in their lap or on the nearest support surface (never floating in mid-air) throughout this shot.'),
        expect.any(String),
        expect.objectContaining({
          hasDialogue: false,
          isSpeakerInFrame: false,
          dialogueText: undefined,
        })
      );

      // 5. ShotAssembler muxes the silent visual shot with the vocal-booth speech track and speakerphone filter at offset 0
      expect(assembleSpy).toHaveBeenCalledWith(
        'output/comfy_assets/ltx2.5_flf3v_00074_.mp4',
        expect.objectContaining({
          voiceAudioPath: expect.stringContaining('speech.mp3'),
          voiceFilter: 'speakerphone',
          dialogueOffsetSec: 0,
        })
      );
    });

    it('runs wide-shot speakers (shot_029: WS, 15mm) as direct on-screen dialogue with room-scale speaking articulation and no close-up macro anatomy terms', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const mockSeq = {
        movie_id: 'wide-speaker-test',
        metadata: { title: 'Wide Speaker Test', global_style: 'Noir' },
        characters: [
          {
            id: 'DANA',
            sex: 'female',
            age: '30s',
            dna_prompt: 'Dark hair in a low bun, charcoal merino turtleneck, studio headphones worn on head over ears.',
            voice_profile: 'Velvet-dry alto',
            voice_ref_wav: 'voices/dana.wav',
            presence: 'on_screen',
          },
        ],
        locations: [{ id: 'FBI_LISTENING_POST', location_prompt: 'Windowless acoustic bunker' }],
        props: [],
        scenes: [
          {
            scene_id: 's1',
            location_id: 'FBI_LISTENING_POST',
            shots: [
              {
                shot_id: 'shot_029',
                beat: 'part3_threshold_trap',
                shot_type: 'WS',
                lens_mm: 15,
                subject: 'DANA',
                camera_movement: 'static',
                visual_details:
                  'Medium wide shot across the depth of the bunker: Dana stands poised at the rear threshold right beside the heavy steel door.',
                dramatic_intent:
                  'This shot exists because staging Dana standing at the background elevator threshold while addressing the foreground speakerphone visually connects the two ends of her acoustic trap.',
                target_duration_seconds: 10.0,
                character_postures: { DANA: 'standing' },
                dialogue: {
                  speaker_id: 'DANA',
                  text: 'Just one small thing. Take your thumb off the switch and hold your mic to the stone floor for five seconds so I can hear Julien breathing.',
                  emotion: 'velvet-dry alto, persuasive',
                },
              },
            ],
          },
        ],
      };

      const mockManifest = {
        movie_id: 'wide-speaker-test',
        scene_id: 's1',
        shots: [
          {
            shot_id: 'shot_029',
            beauty_path: 'renders/s1/shot_029/beauty.png',
            depth_path: 'renders/s1/shot_029/depth.png',
            styled_path: 'shots/shot_029/styled_base.png',
            metadata_path: 'renders/s1/shot_029/metadata.json',
          },
        ],
      };

      vi.mocked(fsSync.existsSync).mockReturnValue(true);
      vi.mocked(fs.readFile).mockImplementation(async (p: any) => {
        const s = p.toString();
        if (s.includes('director_sequence.json')) return JSON.stringify(mockSeq);
        if (s.includes('render_manifest.json')) return JSON.stringify(mockManifest);
        if (s.includes('metadata.json')) {
          return JSON.stringify({
            camera: { focal_length_mm: 15.0 },
            characters_in_frame: [
              {
                character_id: 'DANA',
                screen_side: 'center',
                posture: 'standing',
                box_2d: [0.3811, 0.3625, 0.4674, 0.8395],
                camera_local: { z_local: -2.652 },
              },
            ],
          });
        }
        return Buffer.from('fake-img-buf');
      });
      vi.mocked(fs.writeFile).mockResolvedValue(undefined);
      vi.mocked(fs.copyFile).mockResolvedValue(undefined);
      vi.mocked(fs.mkdir).mockResolvedValue(undefined as any);
      vi.mocked(fs.unlink).mockResolvedValue(undefined);

      const mockMainVideoProvider = {
        generateVideo: vi.fn().mockResolvedValue('output/comfy_assets/ltx2.5_flf3v_00301_.mp4'),
        close: vi.fn(),
      };
      const mockSilentVideoProvider = {
        generateVideo: vi.fn().mockResolvedValue('output/comfy_assets/ltx2.5_flf3v_00080_.mp4'),
        close: vi.fn(),
      };
      const mockAudioProvider = {
        convertVoice: vi.fn().mockResolvedValue('/tmp/dana_vc.mp3'),
        convertAudioVoice: vi.fn(),
        generateTTS: vi.fn(),
        generateSpeech: vi.fn(),
        generateAmbientAudio: vi.fn(),
        close: vi.fn(),
      };
      const mockLLM = {
        apiKey: 'test-key',
        generateText: vi.fn(),
        generateObject: vi.fn(),
      };

      const orchestrator = new DirectorOrchestrator(
        mockLLM as any,
        undefined,
        mockAudioProvider as any,
        mockMainVideoProvider as any,
        {
          outputDir: '/tmp/out',
          movieId: 'wide-speaker-test',
          videoModel: 'ltx-2.5' as any,
          silentVideoProvider: mockSilentVideoProvider as any,
          silentVideoModel: 'ltx-2.5' as any,
          qaEnabled: false,
        }
      );

      vi.spyOn(orchestrator as any, 'hasAudioStream').mockResolvedValue(true);
      vi.spyOn((orchestrator as any).shotAssembler, 'getAudioDurationSeconds').mockResolvedValue(9.5);
      const assembleSpy = vi
        .spyOn((orchestrator as any).shotAssembler, 'assembleShot')
        .mockResolvedValue('/tmp/out/shots/shot_029/final_shot.mp4');
      const optSpy = vi
        .spyOn((orchestrator as any).promptOptimizer, 'optimizeVideoPrompt')
        .mockImplementation(async (prompt: any) => prompt);

      await orchestrator.generateMotion(mockSeq as any, mockManifest as any, { shotId: 'shot_029' });

      // 1. Wide room shot (shot_029) runs directly via mainVideoProvider with hasDialogue: true and lockToStartFrame: true
      expect(mockMainVideoProvider.generateVideo).toHaveBeenCalledTimes(1);
      expect(mockSilentVideoProvider.generateVideo).not.toHaveBeenCalled();
      expect(mockMainVideoProvider.generateVideo).toHaveBeenCalledWith(
        expect.any(Buffer),
        expect.stringContaining('ACTIVE ON-SCREEN SPEAKER'),
        expect.objectContaining({
          hasDialogue: true,
          lockToStartFrame: true,
          durationSeconds: 10.0,
        })
      );
      const roomPromptPassed = mockMainVideoProvider.generateVideo.mock.calls[0][1] as string;
      expect(roomPromptPassed).toContain('Take your thumb off the switch');
      expect(roomPromptPassed).toContain('ACTIVE ON-SCREEN SPEAKER (in full-room medium-wide scale at their fixed position — maintain Frame 1 body scale at consistent full-room proportions)');
      expect(roomPromptPassed).not.toMatch(/tongue|facial planes|micro-saccades|close-up zoom or overlay/i);

      // 2. Optimizer receives hasDialogue: true and isSpeakerInFrame: true
      expect(optSpy).toHaveBeenLastCalledWith(
        expect.any(String),
        expect.any(String),
        expect.objectContaining({
          hasDialogue: true,
          isSpeakerInFrame: true,
          dialogueText: expect.stringContaining('Take your thumb off the switch'),
        })
      );

      // 3. Assembles wide room video with Dana's converted speech track
      expect(assembleSpy).toHaveBeenCalledWith(
        'output/comfy_assets/ltx2.5_flf3v_00301_.mp4',
        expect.objectContaining({
          voiceAudioPath: expect.stringContaining('speech.mp3'),
          voiceFilter: undefined,
          dialogueOffsetSec: 0,
        })
      );
    });

    it('emits 3-stage sitting-to-standing and standing-to-sitting transition prompts without stationary seated lock', async () => {
      const { buildDirectorVideoPrompt } = await import('../src/pipeline/director-orchestrator');
      const { PromptOptimizer } = await import('../src/pipeline/prompt-optimizer');

      const sequence: any = {
        movie_id: 'posture-transition-test',
        metadata: { title: 'Posture Transition Test' },
        characters: [
          {
            id: 'DANA',
            sex: 'female',
            age: '30s',
            dna_prompt: 'Dark hair in a low bun, wearing a charcoal turtleneck and matte-black studio headphones.',
            voice_profile: 'Measured alto',
          },
        ],
        locations: [{ id: 'fbi_listening_post', location_prompt: 'Windowless acoustic bunker' }],
        scenes: [],
      };

      const scene: any = {
        scene_id: 'scene_1',
        location_id: 'fbi_listening_post',
        standing_set_id: 'fbi_listening_post',
        synopsis: 'Dana transitions between her console desk and the center floor.',
        world_states: [
          {
            beat_id: 'part1_open_line',
            actors: [{ character_id: 'DANA', zone: 'actor_a_office_desk_2p_zone', posture: 'sitting', facing: 'S' }],
          },
          {
            beat_id: 'part2_phantom_breath',
            actors: [
              {
                character_id: 'DANA',
                start_zone: 'actor_a_office_desk_2p_zone',
                zone: 'actor_a_monologue_zone',
                posture: 'standing',
                facing: 'S',
              },
            ],
          },
          {
            beat_id: 'part3_setup',
            actors: [
              {
                character_id: 'DANA',
                start_zone: 'actor_a_monologue_zone',
                zone: 'actor_a_office_desk_2p_zone',
                posture: 'sitting',
                facing: 'S',
              },
            ],
          },
        ],
      };

      // Case 1: Sitting -> Standing + Walk (shot_017)
      const shotSitToStand: any = {
        shot_id: 'shot_017',
        beat: 'part2_phantom_breath',
        shot_type: 'MWS',
        subject: 'room.center',
        camera_movement: 'pan_left',
        target_duration_seconds: 4.0,
        visual_details: 'Dana pushes her chair back, rises from the console desk, and steps out to the center floor.',
        character_postures: { DANA: 'standing' },
      };

      const sitToStandPrompt = buildDirectorVideoPrompt(shotSitToStand, scene, sequence, {
        videoModel: 'ltx-2.5',
        hasMidFrame: true,
        hasEndFrame: true,
        charactersInFrame: [
          { character_id: 'DANA', posture: 'seated', screen_side: 'left', facing_direction: '3/4 front' },
        ],
        midCharactersInFrame: [
          { character_id: 'DANA', posture: 'standing', screen_side: 'center', facing_direction: '3/4 front' },
        ],
        endCharactersInFrame: [
          { character_id: 'DANA', posture: 'standing', screen_side: 'center', facing_direction: 'front' },
        ],
      });

      expect(sitToStandPrompt).toContain(
        '— DANA: Frame 1 (0.0s): on screen left, seated, 3/4 front -> Midpoint Keyframe (2.0s): rising from the chair and stepping out into the open floor on screen center, 3/4 front -> Final Frame (4.00s): standing upright'
      );
      expect(sitToStandPrompt).toContain(
        'Continuous sit-to-stand transition (NO initial static hold, NO abrupt posture pop)'
      );
      expect(sitToStandPrompt).toContain(
        'DANA: Starts seated in Frame 1, rises smoothly from the chair through the midpoint keyframe, and steps out to finish standing upright'
      );
      expect(sitToStandPrompt).not.toContain('must remain seated in their chair');

      // Case 2: Standing -> Sitting (shot_022)
      const shotStandToSit: any = {
        shot_id: 'shot_022',
        beat: 'part3_setup',
        shot_type: 'MS',
        subject: 'DANA',
        camera_movement: 'pan_right',
        target_duration_seconds: 4.0,
        visual_details: 'Dana walks back to the console desk and lowers herself into the operator chair.',
        character_postures: { DANA: 'seated' },
      };

      const standToSitPrompt = buildDirectorVideoPrompt(shotStandToSit, scene, sequence, {
        videoModel: 'ltx-2.5',
        hasMidFrame: true,
        hasEndFrame: true,
        charactersInFrame: [
          { character_id: 'DANA', posture: 'standing', screen_side: 'center', facing_direction: 'front' },
        ],
        midCharactersInFrame: [
          { character_id: 'DANA', posture: 'standing', screen_side: 'left', facing_direction: '3/4 front' },
        ],
        endCharactersInFrame: [
          { character_id: 'DANA', posture: 'seated', screen_side: 'left', facing_direction: '3/4 front' },
        ],
      });

      expect(standToSitPrompt).toContain(
        '— DANA: Frame 1 (0.0s): on screen center, standing, front -> Midpoint Keyframe (2.0s): stepping up beside the chair and bending knees to lower into the seat on screen left, 3/4 front -> Final Frame (4.00s): seated comfortably in the chair'
      );
      expect(standToSitPrompt).toContain(
        'Continuous walk and stand-to-sit transition (NO initial static hold, NO abrupt posture pop)'
      );
      expect(standToSitPrompt).toContain(
        'DANA: Starts standing in Frame 1, walks to the side of the chair and bends knees at the midpoint keyframe, and lowers smoothly to finish seated'
      );
      expect(standToSitPrompt).not.toContain('must remain seated in their chair');

      // Verify PromptOptimizer does not treat transitioning characters as stationary seated
      const mockLLM = {
        apiKey: 'test-key',
        generateText: vi.fn().mockImplementation(async (sys: string, usr: string) => `${sys}\n${usr}`),
        generateObject: vi.fn(),
      };
      const optimizer = new PromptOptimizer(mockLLM as any, { enabled: true });
      await optimizer.optimizeVideoPrompt(sitToStandPrompt, 'ltx-2.5' as any, {
        characterPostures: { DANA: 'sitting -> standing' },
        charactersInFrame: [{ character_id: 'DANA', posture: 'seated', screen_side: 'left' }],
        midCharactersInFrame: [{ character_id: 'DANA', posture: 'standing', screen_side: 'center' }],
        endCharactersInFrame: [{ character_id: 'DANA', posture: 'standing', screen_side: 'center' }],
      });
      const optimizerUserInput = mockLLM.generateText.mock.calls[0]?.[0] || '';
      expect(optimizerUserInput).not.toContain('DANA are seated and MUST remain seated');
    });

    it('renders per-set Master Location References in generateRenderPreviewHtml and does not overwrite primary location_ref_realistic.png in generateStyle', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { MannequinEditor } = await import('../src/pipeline/mannequin-editor');

      const mockLLM = {
        apiKey: 'test-key',
        generateText: vi.fn(),
        generateObject: vi.fn(),
      };
      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, undefined, {
        outputDir: '/tmp/test_multi_set_preview',
        movieId: 'finish_each_others',
        forceRender: true,
      });

      const sequence: any = {
        movie_id: 'finish_each_others',
        metadata: { title: 'Finish Each Other\'s', global_style: 'Documentary' },
        characters: [],
        locations: [],
        props: [],
        scenes: [
          { scene_id: 'scene_01', standing_set_id: 'maine_boatshed_interview', shots: [] },
          { scene_id: 'scene_02', standing_set_id: 'seattle_law_office_interview', shots: [] },
          { scene_id: 'scene_03', standing_set_id: 'maine_cottage_sunroom_interview', shots: [] },
        ],
      };

      const manifest: any = {
        movie_id: 'finish_each_others',
        scene_id: 'scene_03',
        blend_file: 'maine_cottage_sunroom_interview_staged.blend',
        render_engine: 'EEVEE',
        resolution: [1920, 1080],
        location_ref_path: 'location_ref.png',
        location_ref_paths: {
          maine_boatshed_interview: 'location_ref_maine_boatshed_interview.png',
          seattle_law_office_interview: 'location_ref_seattle_law_office_interview.png',
          maine_cottage_sunroom_interview: 'location_ref_maine_cottage_sunroom_interview.png',
        },
        shots: [],
      };

      const writtenFiles = new Map<string, string | Buffer>();
      (fs.writeFile as any).mockImplementation(async (p: string, data: string | Buffer) => {
        writtenFiles.set(p, data);
      });
      (fs.readFile as any).mockImplementation(async (p: string) => {
        if (p.endsWith('location_ref_maine_boatshed_interview.png')) return Buffer.from('raw_boatshed');
        if (p.endsWith('location_ref_seattle_law_office_interview.png')) return Buffer.from('raw_seattle');
        if (p.endsWith('location_ref_maine_cottage_sunroom_interview.png')) return Buffer.from('raw_cottage');
        throw new Error(`Unexpected read: ${p}`);
      });
      (fsSync.existsSync as any).mockReturnValue(true);

      const refineSpy = vi.spyOn(MannequinEditor.prototype, 'refineRealism').mockImplementation(
        async (buf: Buffer, opts: any) => {
          return Buffer.from(`styled_${buf.toString('utf8')}_${opts?.outputFilename || 'default'}`);
        }
      );

      await orchestrator.generateStyle(sequence, manifest);

      // Should refine each of the 3 sets exactly once (3 calls total, no duplicate 4th call on location_ref.png)
      expect(refineSpy).toHaveBeenCalledTimes(3);
      expect((refineSpy.mock.calls[0][1] as any)?.outputFilename).toBe('location_ref_realistic_maine_boatshed_interview.png');
      expect((refineSpy.mock.calls[1][1] as any)?.outputFilename).toBe('location_ref_realistic_seattle_law_office_interview.png');
      expect((refineSpy.mock.calls[2][1] as any)?.outputFilename).toBe('location_ref_realistic_maine_cottage_sunroom_interview.png');

      // Primary location_ref_realistic.png must match Set 1 (maine_boatshed_interview), NOT Set 3
      const primaryRealistic = writtenFiles.get('/tmp/test_multi_set_preview/finish_each_others/director/location_ref_realistic.png');
      expect(primaryRealistic?.toString('utf8')).toContain('styled_raw_boatshed');

      // Preview HTML must include all 3 sets' Master Location References and Styled Master Location References
      const htmlContent = String(writtenFiles.get('/tmp/test_multi_set_preview/finish_each_others/director/render_preview.html') || '');
      expect(htmlContent).toContain('Master Location Reference — maine_boatshed_interview');
      expect(htmlContent).toContain('Styled Master Location Reference — maine_boatshed_interview');
      expect(htmlContent).toContain('location_ref_realistic_maine_boatshed_interview.png');
      expect(htmlContent).toContain('Master Location Reference — seattle_law_office_interview');
      expect(htmlContent).toContain('Styled Master Location Reference — seattle_law_office_interview');
      expect(htmlContent).toContain('location_ref_realistic_seattle_law_office_interview.png');
      expect(htmlContent).toContain('Master Location Reference — maine_cottage_sunroom_interview');
      expect(htmlContent).toContain('Styled Master Location Reference — maine_cottage_sunroom_interview');
      expect(htmlContent).toContain('location_ref_realistic_maine_cottage_sunroom_interview.png');

      refineSpy.mockRestore();
    });

    it('separates cameraPlateCache by 3D wall/camera pose and passes characterLightingReference across MCU and CU shots', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { MannequinEditor } = await import('../src/pipeline/mannequin-editor');

      const mockLLM = { apiKey: 'test', generateText: vi.fn(), generateObject: vi.fn() };
      const mockImageProvider = {
        generateImage: vi.fn().mockResolvedValue(Buffer.from('styled')),
        editMannequin: vi.fn().mockResolvedValue(Buffer.from('edited')),
      };

      const orchestrator = new DirectorOrchestrator(mockLLM as any, mockImageProvider as any, undefined, undefined, {
        outputDir: '/tmp/test_3d_pose_cache',
        movieId: 'sole-authorship-pose',
      });

      const editSpy = vi
        .spyOn(MannequinEditor.prototype, 'editShot')
        .mockResolvedValueOnce(Buffer.from('styled_shot_008_mcu_south'))
        .mockResolvedValueOnce(Buffer.from('styled_shot_009_cu_west'))
        .mockResolvedValueOnce(Buffer.from('styled_shot_015_cu_south'));

      const sequence: any = {
        movie_id: 'sole-authorship-pose',
        metadata: { title: 'Sole Authorship', global_style: 'Cinematic', time_of_day: 'NIGHT' },
        characters: [{ id: 'COLE', dna_prompt: 'Charcoal wool chore jacket' }],
        locations: [{ id: 'LOC_1', location_prompt: 'Cold institutional fluorescent key light, 4000K fill.' }],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'LOC_1',
            standing_set_id: 'police_interrogation_room',
            world_states: [
              {
                beat_id: 'the_heist',
                actors: { COLE: { character_id: 'COLE', zone: 'suspect_seat_zone', posture: 'seated', props_held: [] } },
                props: {},
                blocking_changed: false,
              },
            ],
            shots: [
              {
                shot_id: 'shot_008',
                beat: 'the_heist',
                shot_type: 'MCU',
                subject: 'COLE',
                look_direction: 'frame_right',
                camera_movement: 'static',
                target_duration_seconds: 3.0,
              },
              {
                shot_id: 'shot_009',
                beat: 'the_heist',
                shot_type: 'CU',
                subject: 'COLE',
                look_direction: 'frame_right',
                camera_movement: 'static',
                target_duration_seconds: 3.0,
              },
              {
                shot_id: 'shot_015',
                beat: 'the_heist',
                shot_type: 'CU',
                subject: 'COLE',
                look_direction: 'frame_right',
                camera_movement: 'static',
                target_duration_seconds: 4.0,
              },
            ],
          },
        ],
      };

      const manifest: any = {
        movie_id: 'sole-authorship-pose',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          {
            shot_id: 'shot_008',
            marker_name: 'shot_008',
            marker_frame: 71,
            camera_name: 'CAM_MCU_COLE',
            beauty_path: 'shots/shot_008/beauty.png',
            depth_path: 'shots/shot_008/depth.png',
            metadata_path: 'shots/shot_008/metadata.json',
          },
          {
            shot_id: 'shot_009',
            marker_name: 'shot_009',
            marker_frame: 81,
            camera_name: 'CAM_CU_COLE',
            beauty_path: 'shots/shot_009/beauty.png',
            depth_path: 'shots/shot_009/depth.png',
            metadata_path: 'shots/shot_009/metadata.json',
          },
          {
            shot_id: 'shot_015',
            marker_name: 'shot_015',
            marker_frame: 141,
            camera_name: 'CAM_CU_COLE',
            beauty_path: 'shots/shot_015/beauty.png',
            depth_path: 'shots/shot_015/depth.png',
            metadata_path: 'shots/shot_015/metadata.json',
          },
        ],
      };

      const metaByShot: Record<string, string> = {
        'shots/shot_008/metadata.json': JSON.stringify({
          camera: { name: 'CAM_MCU_COLE', location: [0.72, 0.86, 1.13], rotation_euler_rad: [1.52, 0, 2.7] },
          camera_backdrop: { background_wall: 'South', primary_lighting: 'cool_fluorescent' },
          characters_in_frame: [{ character_id: 'COLE', posture: 'sitting', screen_side: 'center', box_2d: [0.27, 0.05, 0.88, 1.0] }],
        }),
        'shots/shot_009/metadata.json': JSON.stringify({
          camera: { name: 'CAM_CU_COLE', location: [1.16, 0.01, 0.97], rotation_euler_rad: [1.62, 0, 2.09] },
          camera_backdrop: { background_wall: 'West', primary_lighting: 'cool_fluorescent' },
          characters_in_frame: [{ character_id: 'COLE', posture: 'sitting', screen_side: 'center', box_2d: [0.0, 0.0, 1.0, 1.0] }],
        }),
        'shots/shot_015/metadata.json': JSON.stringify({
          camera: { name: 'CAM_CU_COLE', location: [0.51, 0.57, 1.13], rotation_euler_rad: [1.56, 0, 2.76] },
          camera_backdrop: { background_wall: 'South', primary_lighting: 'cool_fluorescent' },
          characters_in_frame: [{ character_id: 'COLE', posture: 'sitting', screen_side: 'center', box_2d: [0.04, 0.0, 1.0, 1.0] }],
        }),
      };

      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.readFile as any).mockImplementation(async (p: string) => {
        for (const [suffix, content] of Object.entries(metaByShot)) {
          if (String(p).endsWith(suffix)) return content;
        }
        return Buffer.from('raw_beauty_mannequin');
      });

      await orchestrator.generateStyle(sequence, manifest);

      expect(editSpy).toHaveBeenCalledTimes(3);
      // shot_009 (West wall) and shot_015 (South wall) both use CAM_CU_COLE, so shot_015 MUST NOT reuse shot_009 as intraShotStyleReference
      expect((editSpy.mock.calls[2][6] as any)?.intraShotStyleReference).toBeUndefined();
      // Both shot_009 and shot_015 MUST receive canonical characterLightingReference from shot_008
      expect((editSpy.mock.calls[1][6] as any)?.characterLightingReference?.toString()).toBe('styled_shot_008_mcu_south');
      expect((editSpy.mock.calls[2][6] as any)?.characterLightingReference?.toString()).toBe('styled_shot_008_mcu_south');
      editSpy.mockRestore();
    });

    it('excludes wide shots from seeding charLightingAnchorBySet and prevents skipped shots from overwriting batch anchors under --shots', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { MannequinEditor } = await import('../src/pipeline/mannequin-editor');

      const mockLLM = {
        apiKey: 'test-key',
        generateText: vi.fn(),
        generateObject: vi.fn(),
      };
      const mockImgProvider = {
        generateImage: vi.fn().mockResolvedValue(Buffer.from('img')),
        editMannequin: vi.fn().mockResolvedValue(Buffer.from('img')),
      };
      const orchestrator = new DirectorOrchestrator(
        mockLLM as any,
        mockImgProvider as any,
        undefined,
        undefined,
        {
          outputDir: '/tmp/test_director_anchor_batch',
          forceRender: true,
          qaEnabled: false,
        } as any
      );
      (orchestrator as any).promptOptimizer = { optimizeImagePrompt: vi.fn().mockImplementation(async (p: string) => p) };
      (orchestrator as any).characterBuffers = new Map([['COLE', Buffer.from('cole_sheet')]]);

      const editSpy = vi
        .spyOn(MannequinEditor.prototype, 'editShot')
        .mockImplementation(async (_beauty, _meta, _sc, _seq, shot) => {
          return Buffer.from(`fresh_${shot.shot_id}`);
        });

      const sequence: any = {
        movie_id: 'batch-anchor-test',
        metadata: { title: 'Test', global_style: 'Cinematic' },
        characters: [{ id: 'COLE', dna_prompt: 'Charcoal coat' }],
        locations: [{ id: 'ROOM', location_prompt: 'Cool 4000K fluorescent chiaroscuro' }],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'ROOM',
            standing_set_id: 'interrogation_room',
            shots: [
              { shot_id: 'shot_001', beat: 'b1', shot_type: 'WS', subject: 'COLE', camera_movement: 'static', target_duration_seconds: 3 },
              { shot_id: 'shot_003', beat: 'b1', shot_type: 'MS', subject: 'COLE', camera_movement: 'static', target_duration_seconds: 3 },
              { shot_id: 'shot_008', beat: 'b1', shot_type: 'MCU', subject: 'COLE', camera_movement: 'static', target_duration_seconds: 3 },
              { shot_id: 'shot_009', beat: 'b1', shot_type: 'CU', subject: 'COLE', camera_movement: 'static', target_duration_seconds: 3 },
              { shot_id: 'shot_015', beat: 'b2', shot_type: 'CU', subject: 'COLE', camera_movement: 'static', target_duration_seconds: 3 },
            ],
          },
        ],
      };

      const manifest: any = {
        movie_id: 'batch-anchor-test',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          { shot_id: 'shot_001', camera_name: 'CAM_WS', beauty_path: 'shots/shot_001/beauty.png', styled_path: 'shots/shot_001/styled_base.png', metadata_path: 'shots/shot_001/metadata.json' },
          { shot_id: 'shot_003', camera_name: 'CAM_MS', beauty_path: 'shots/shot_003/beauty.png', styled_path: 'shots/shot_003/styled_base.png', metadata_path: 'shots/shot_003/metadata.json' },
          { shot_id: 'shot_008', camera_name: 'CAM_MCU', beauty_path: 'shots/shot_008/beauty.png', metadata_path: 'shots/shot_008/metadata.json' },
          { shot_id: 'shot_009', camera_name: 'CAM_CU_WEST', beauty_path: 'shots/shot_009/beauty.png', styled_path: 'shots/shot_009/styled_base.png', metadata_path: 'shots/shot_009/metadata.json' },
          { shot_id: 'shot_015', camera_name: 'CAM_CU_SOUTH', beauty_path: 'shots/shot_015/beauty.png', metadata_path: 'shots/shot_015/metadata.json' },
        ],
      };

      const metaBySuffix: Record<string, string> = {
        'shots/shot_001/metadata.json': JSON.stringify({
          camera: { location: [2.0, 2.0, 1.5], rotation_euler_rad: [1.5, 0, 2.5] },
          characters_in_frame: [{ character_id: 'COLE', mannequin_color: 'red', facing_camera: true, box_2d: [0.76, 0.33, 0.95, 1.0] }],
        }),
        'shots/shot_003/metadata.json': JSON.stringify({
          camera: { location: [1.0, 1.0, 1.2], rotation_euler_rad: [1.5, 0, 2.6] },
          characters_in_frame: [{ character_id: 'COLE', mannequin_color: 'red', facing_camera: true, box_2d: [0.37, 0.15, 0.71, 1.0] }],
        }),
        'shots/shot_008/metadata.json': JSON.stringify({
          camera: { location: [0.72, 0.86, 1.13], rotation_euler_rad: [1.52, 0, 2.7] },
          camera_backdrop: { background_wall: 'South', primary_lighting: 'cool_fluorescent' },
          characters_in_frame: [{ character_id: 'COLE', mannequin_color: 'red', facing_camera: true, box_2d: [0.27, 0.05, 0.88, 1.0] }],
        }),
        'shots/shot_009/metadata.json': JSON.stringify({
          camera: { location: [1.16, 0.01, 0.97], rotation_euler_rad: [1.62, 0, 2.09] },
          camera_backdrop: { background_wall: 'West', primary_lighting: 'cool_fluorescent' },
          characters_in_frame: [{ character_id: 'COLE', mannequin_color: 'red', facing_camera: true, box_2d: [0.0, 0.0, 1.0, 1.0] }],
        }),
        'shots/shot_015/metadata.json': JSON.stringify({
          camera: { location: [0.51, 0.57, 1.13], rotation_euler_rad: [1.56, 0, 2.76] },
          camera_backdrop: { background_wall: 'South', primary_lighting: 'cool_fluorescent' },
          characters_in_frame: [{ character_id: 'COLE', mannequin_color: 'red', facing_camera: true, box_2d: [0.04, 0.0, 1.0, 1.0] }],
        }),
      };

      (fsSync.existsSync as any).mockImplementation((p: string) =>
        !String(p).endsWith('location_ref.png')
      );
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.readFile as any).mockImplementation(async (p: string) => {
        const s = String(p);
        for (const [suffix, content] of Object.entries(metaBySuffix)) {
          if (s.endsWith(suffix)) return content;
        }
        if (s.endsWith('shots/shot_001/styled_base.png')) return Buffer.from('stale_ws_001');
        if (s.endsWith('shots/shot_003/styled_base.png')) return Buffer.from('stale_ms_003');
        if (s.endsWith('shots/shot_009/styled_base.png')) return Buffer.from('stale_cu_009');
        return Buffer.from('raw_beauty_mannequin');
      });

      // Part A: Full run without shotId — shot_001 (WS) must NOT seed charLightingAnchorBySet; shot_003 (MS) first eligible portrait
      await orchestrator.generateStyle(sequence, manifest);
      expect((editSpy.mock.calls[1][6] as any)?.characterLightingReference).toBeUndefined(); // shot_003 doesn't get stale WS 001
      expect((editSpy.mock.calls[2][6] as any)?.characterLightingReference?.toString()).toBe('fresh_shot_003');

      editSpy.mockClear();
      // Need fsSync.statSync available on mock for freshness check in skipped shots
      (fsSync as any).statSync = vi.fn(() => ({ mtimeMs: 1000 }));
      try {
        // Part B: --shots batch (shot_008,shot_015) with --force-render:
        // shot_008 establishes fresh batch anchor (ignoring stale_ws_001 and stale_ms_003), and skipped stale_cu_009 must NOT overwrite priorStyledShotReference
        await orchestrator.generateStyle(sequence, manifest, { shotId: 'shot_008,shot_015' });
        expect(editSpy).toHaveBeenCalledTimes(2);
        expect((editSpy.mock.calls[0][6] as any)?.characterLightingReference).toBeUndefined();
        expect((editSpy.mock.calls[1][6] as any)?.characterLightingReference?.toString()).toBe('fresh_shot_008');
        expect((editSpy.mock.calls[1][6] as any)?.priorStyledShotReference?.toString()).toBe('fresh_shot_008');
      } finally {
        delete (fsSync as any).statSync;
        editSpy.mockRestore();
      }
    });
  });

  describe('DirectorOrchestrator Batch API workflow', () => {
    function makeMockBatchProvider(waveCalls: Array<{ label: string; count: number }>) {
      const realTimeProvider = {
        generateImage: vi.fn(async (prompt: string) => Buffer.from(`realtime:${prompt.slice(0, 24)}`)),
        editMannequin: vi.fn(async () => Buffer.from('realtime_edit')),
      };
      const batchProvider = {
        generateImage: vi.fn(async (prompt: string) => Buffer.from(`batch:${prompt.slice(0, 24)}`)),
        editMannequin: vi.fn(async () => Buffer.from('batch_edit')),
        getRealTimeProvider: () => realTimeProvider,
        runWave: vi.fn(async (waveLabel: string, items: any[], workerFn: (item: any, idx: number) => Promise<any>) => {
          waveCalls.push({ label: waveLabel, count: items.length });
          return Promise.allSettled(items.map((item, idx) => workerFn(item, idx)));
        }),
      };
      return { batchProvider, realTimeProvider };
    }

    it('rejects combining batch: true with interactive: true in generateStyle and generateAssets', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const mockLLM = { apiKey: 'test-key', generateText: vi.fn(), generateObject: vi.fn() };
      const orchStyle = new DirectorOrchestrator(mockLLM as any, undefined, undefined, undefined, {
        outputDir: '/tmp/test_batch_interactive_reject',
        batch: true,
        interactive: false,
      });

      const dummySeq: any = {
        movie_id: 'batch-interactive-test',
        metadata: { title: 'Test', global_style: 'Cinematic' },
        characters: [],
        locations: [{ id: 'ROOM', location_prompt: 'Room' }],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'ROOM',
            shots: [],
          },
        ],
      };
      const dummyManifest: any = {
        movie_id: 'batch-interactive-test',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [],
      };

      await expect(
        orchStyle.generateStyle(dummySeq, dummyManifest, { batch: true, interactive: true })
      ).rejects.toThrow(/interactive/i);

      const orchAssets = new DirectorOrchestrator(mockLLM as any, undefined, undefined, undefined, {
        outputDir: '/tmp/test_batch_interactive_reject',
        batch: true,
        interactive: true,
      });
      await expect(orchAssets.generateAssets(dummySeq)).rejects.toThrow(/interactive/i);
    });

    it('runs <4 Wave 0 anchors real-time, reuses exactStyleCache in Wave 1 with 0 calls, and batches Wave 1/2/3 frames', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { MannequinEditor } = await import('../src/pipeline/mannequin-editor');

      const waveCalls: Array<{ label: string; count: number }> = [];
      const { batchProvider } = makeMockBatchProvider(waveCalls);
      const mockLLM = { apiKey: 'test-key', generateText: vi.fn(), generateObject: vi.fn() };

      const orchestrator = new DirectorOrchestrator(
        mockLLM as any,
        batchProvider as any,
        undefined,
        undefined,
        {
          outputDir: '/tmp/test_batch_waves_flow',
          forceRender: true,
          qaEnabled: false,
          batch: true,
          batchMinSize: 1,
          imageModel: 'nano-banana-2.1',
        }
      );
      (orchestrator as any).promptOptimizer = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (p: string) => p),
      };
      (orchestrator as any).characterBuffers = new Map([['COLE', Buffer.from('cole_sheet')]]);

      const editSpy = vi
        .spyOn(MannequinEditor.prototype, 'editShot')
        .mockImplementation(async (_beauty, _meta, _sc, _seq, shot, _chars, opts: any) => {
          const role = opts?.frameRole || 'start';
          return Buffer.from(`styled_${shot.shot_id}_${role}`);
        });

      const sequence: any = {
        movie_id: 'batch-waves-flow',
        metadata: { title: 'Batch Test', global_style: 'Cinematic' },
        characters: [{ id: 'COLE', dna_prompt: 'Charcoal coat' }],
        locations: [{ id: 'ROOM', location_prompt: 'Interrogation room' }],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'ROOM',
            standing_set_id: 'interrogation_room',
            shots: [
              { shot_id: 'shot_001', beat: 'b1', shot_type: 'WS', subject: 'COLE', camera_movement: 'static', target_duration_seconds: 3 },
              { shot_id: 'shot_002', beat: 'b1', shot_type: 'MS', subject: 'COLE', camera_movement: 'static', target_duration_seconds: 3 },
              { shot_id: 'shot_003', beat: 'b1', shot_type: 'MS', subject: 'COLE', camera_movement: 'static', target_duration_seconds: 3 },
              { shot_id: 'shot_004', beat: 'b2', shot_type: 'MCU', subject: 'COLE', camera_movement: 'dolly_in', target_duration_seconds: 4 },
            ],
          },
        ],
      };

      const manifest: any = {
        movie_id: 'batch-waves-flow',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          {
            shot_id: 'shot_001',
            camera_name: 'CAM_WS',
            beauty_path: 'shots/shot_001/beauty.png',
            metadata_path: 'shots/shot_001/metadata.json',
          },
          {
            shot_id: 'shot_002',
            camera_name: 'CAM_MS',
            beauty_path: 'shots/shot_002/beauty.png',
            metadata_path: 'shots/shot_002/metadata.json',
          },
          {
            shot_id: 'shot_003',
            camera_name: 'CAM_MS',
            beauty_path: 'shots/shot_003/beauty.png',
            metadata_path: 'shots/shot_003/metadata.json',
          },
          {
            shot_id: 'shot_004',
            camera_name: 'CAM_MCU',
            beauty_path: 'shots/shot_004/beauty.png',
            metadata_path: 'shots/shot_004/metadata.json',
            mid_frame: 105,
            beauty_mid_path: 'shots/shot_004/beauty_mid.png',
            metadata_mid_path: 'shots/shot_004/metadata_mid.png',
            end_frame: 110,
            beauty_end_path: 'shots/shot_004/beauty_end.png',
            metadata_end_path: 'shots/shot_004/metadata_end.png',
          },
        ],
      };

      const identicalMsMeta = JSON.stringify({
        camera: { name: 'CAM_MS', location: [1.0, 1.0, 1.2], rotation_euler_rad: [1.5, 0, 2.6] },
        camera_backdrop: { background_wall: 'South', primary_lighting: 'cool_fluorescent' },
        characters_in_frame: [{
          character_id: 'COLE',
          mannequin_color: 'red',
          facing_camera: true,
          posture: 'standing',
          screen_side: 'center',
          facing_direction: 'camera',
          box_2d: [0.35, 0.15, 0.75, 1.0],
        }],
      });

      const metaBySuffix: Record<string, string> = {
        'shots/shot_001/metadata.json': JSON.stringify({
          camera: { name: 'CAM_WS', location: [2.0, 2.0, 1.5], rotation_euler_rad: [1.5, 0, 2.5] },
          characters_in_frame: [{ character_id: 'COLE', mannequin_color: 'red', facing_camera: true, box_2d: [0.70, 0.30, 0.96, 1.0] }],
        }),
        'shots/shot_002/metadata.json': identicalMsMeta,
        'shots/shot_003/metadata.json': identicalMsMeta,
        'shots/shot_004/metadata.json': JSON.stringify({
          camera: { name: 'CAM_MCU', location: [0.7, 0.8, 1.15], rotation_euler_rad: [1.52, 0, 2.7] },
          camera_backdrop: { background_wall: 'West', primary_lighting: 'cool_fluorescent' },
          characters_in_frame: [{ character_id: 'COLE', mannequin_color: 'red', facing_camera: true, screen_side: 'left', box_2d: [0.15, 0.10, 0.40, 0.85] }],
        }),
        'shots/shot_004/metadata_mid.json': JSON.stringify({
          camera: { name: 'CAM_MCU', location: [0.6, 0.7, 1.15], rotation_euler_rad: [1.52, 0, 2.7] },
          camera_backdrop: { background_wall: 'West', primary_lighting: 'cool_fluorescent' },
          characters_in_frame: [{ character_id: 'COLE', mannequin_color: 'red', facing_camera: true, screen_side: 'center', box_2d: [0.40, 0.10, 0.65, 0.85] }],
        }),
        'shots/shot_004/metadata_end.json': JSON.stringify({
          camera: { name: 'CAM_MCU', location: [0.5, 0.6, 1.15], rotation_euler_rad: [1.52, 0, 2.7] },
          camera_backdrop: { background_wall: 'West', primary_lighting: 'cool_fluorescent' },
          characters_in_frame: [{ character_id: 'COLE', mannequin_color: 'red', facing_camera: true, screen_side: 'right', box_2d: [0.65, 0.10, 0.90, 0.85] }],
        }),
      };

      const writtenFiles = new Map<string, string | Buffer>();
      (fsSync.existsSync as any).mockImplementation((p: string) =>
        !String(p).includes('location_ref') && !String(p).includes('id_pass')
      );
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.readdir as any).mockResolvedValue([]);
      (fs.writeFile as any).mockImplementation(async (p: string, data: any) => {
        writtenFiles.set(String(p), data);
      });
      (fs.readFile as any).mockImplementation(async (p: string) => {
        const s = String(p);
        for (const [suffix, content] of Object.entries(metaBySuffix)) {
          if (s.endsWith(suffix)) return content;
        }
        return Buffer.from('raw_beauty_mannequin');
      });

      try {
        await orchestrator.generateStyle(sequence, manifest, { batch: true });

        // Wave 0 had 2 anchors (< 4), so it must run real-time rather than via runWave('wave0_anchors')
        expect(waveCalls.some((w) => w.label === 'wave0_anchors')).toBe(false);
        expect(waveCalls).toContainEqual({ label: 'wave1_start_frames', count: 1 });
        expect(waveCalls).toContainEqual({ label: 'wave2_mid_frames', count: 1 });
        expect(waveCalls).toContainEqual({ label: 'wave3_end_frames', count: 1 });

        // 5 editShot calls: shot_001 start, shot_002 start, shot_004 start/mid/end (shot_003 hits exactStyleCache)
        expect(editSpy).toHaveBeenCalledTimes(5);
        expect(editSpy.mock.calls.map((c) => c[4].shot_id)).toEqual([
          'shot_001',
          'shot_002',
          'shot_004',
          'shot_004',
          'shot_004',
        ]);

        const shot2Write = [...writtenFiles.entries()].find(([k]) => k.endsWith('shots/shot_002/styled_base.png'))?.[1];
        const shot3Write = [...writtenFiles.entries()].find(([k]) => k.endsWith('shots/shot_003/styled_base.png'))?.[1];
        const shot4MidWrite = [...writtenFiles.entries()].find(([k]) => k.endsWith('shots/shot_004/styled_mid.png'))?.[1];
        const shot4EndWrite = [...writtenFiles.entries()].find(([k]) => k.endsWith('shots/shot_004/styled_end.png'))?.[1];

        expect(Buffer.isBuffer(shot2Write) ? shot2Write.toString() : '').toBe('styled_shot_002_start');
        expect(Buffer.isBuffer(shot3Write) ? shot3Write.toString() : '').toBe('styled_shot_002_start');
        expect(Buffer.isBuffer(shot4MidWrite) ? shot4MidWrite.toString() : '').toBe('styled_shot_004_mid');
        expect(Buffer.isBuffer(shot4EndWrite) ? shot4EndWrite.toString() : '').toBe('styled_shot_004_end');
      } finally {
        editSpy.mockRestore();
      }
    });

    it('submits Wave 0 anchors via Batch API when Wave 0 has >= 4 anchor shots', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { MannequinEditor } = await import('../src/pipeline/mannequin-editor');

      const waveCalls: Array<{ label: string; count: number }> = [];
      const { batchProvider } = makeMockBatchProvider(waveCalls);
      const mockLLM = { apiKey: 'test-key', generateText: vi.fn(), generateObject: vi.fn() };

      const orchestrator = new DirectorOrchestrator(
        mockLLM as any,
        batchProvider as any,
        undefined,
        undefined,
        {
          outputDir: '/tmp/test_batch_wave0_threshold',
          forceRender: true,
          qaEnabled: false,
          batch: true,
          batchMinSize: 2,
          imageModel: 'nano-banana-2.1',
        }
      );
      (orchestrator as any).promptOptimizer = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (p: string) => p),
      };
      (orchestrator as any).characterBuffers = new Map([
        ['CHAR_A', Buffer.from('a')],
        ['CHAR_B', Buffer.from('b')],
        ['CHAR_C', Buffer.from('c')],
        ['CHAR_D', Buffer.from('d')],
      ]);

      const editSpy = vi
        .spyOn(MannequinEditor.prototype, 'editShot')
        .mockImplementation(async (_b, _m, _sc, _seq, shot) => Buffer.from(`styled_${shot.shot_id}`));

      const chars = ['CHAR_A', 'CHAR_B', 'CHAR_C', 'CHAR_D'];
      const sequence: any = {
        movie_id: 'batch-wave0-4plus',
        metadata: { title: 'Test', global_style: 'Cinematic' },
        characters: chars.map((id) => ({ id, dna_prompt: `Costume for ${id}` })),
        locations: [{ id: 'ROOM', location_prompt: 'Hall' }],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'ROOM',
            standing_set_id: 'hall',
            shots: chars.map((cid, i) => ({
              shot_id: `shot_00${i + 1}`,
              beat: `b${i + 1}`,
              shot_type: 'MCU',
              subject: cid,
              camera_movement: 'static',
              target_duration_seconds: 3,
            })),
          },
        ],
      };

      const manifest: any = {
        movie_id: 'batch-wave0-4plus',
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: chars.map((_, i) => ({
          shot_id: `shot_00${i + 1}`,
          camera_name: `CAM_${i + 1}`,
          beauty_path: `shots/shot_00${i + 1}/beauty.png`,
          metadata_path: `shots/shot_00${i + 1}/metadata.json`,
        })),
      };

      (fsSync.existsSync as any).mockImplementation((p: string) =>
        !String(p).includes('location_ref') && !String(p).includes('id_pass')
      );
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.readdir as any).mockResolvedValue([]);
      (fs.writeFile as any).mockResolvedValue(undefined);
      (fs.readFile as any).mockImplementation(async (p: string) => {
        const s = String(p);
        for (let i = 0; i < chars.length; i++) {
          if (s.endsWith(`shots/shot_00${i + 1}/metadata.json`)) {
            return JSON.stringify({
              camera: { name: `CAM_${i + 1}`, location: [i, 1, 1.2], rotation_euler_rad: [1.5, 0, 2.5] },
              characters_in_frame: [{
                character_id: chars[i],
                mannequin_color: 'red',
                facing_camera: true,
                box_2d: [0.25, 0.1, 0.75, 0.9],
              }],
            });
          }
        }
        return Buffer.from('raw_beauty_mannequin');
      });

      try {
        await orchestrator.generateStyle(sequence, manifest, { batch: true });

        expect(waveCalls).toEqual([{ label: 'wave0_anchors', count: 4 }]);
        expect(editSpy).toHaveBeenCalledTimes(4);
      } finally {
        editSpy.mockRestore();
      }
    });

    it('batches missing pre-production character DNA sheets and prop references in generateAssets via preprod_assets wave', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');

      const waveCalls: Array<{ label: string; count: number }> = [];
      const { batchProvider } = makeMockBatchProvider(waveCalls);
      const mockLLM = { apiKey: 'test-key', generateText: vi.fn(), generateObject: vi.fn() };

      const orchestrator = new DirectorOrchestrator(
        mockLLM as any,
        batchProvider as any,
        undefined,
        undefined,
        {
          outputDir: '/tmp/test_batch_preprod',
          batch: true,
          imageModel: 'nano-banana-2.1',
          resolution: '1K',
        }
      );
      (orchestrator as any).promptOptimizer = {
        optimizeImagePrompt: vi.fn().mockImplementation(async (p: string) => `OPT:${p.slice(0, 24)}`),
      };

      const writtenAssets: string[] = [];
      (fs.mkdir as any).mockResolvedValue(undefined);
      (fs.readFile as any).mockRejectedValue(new Error('ENOENT'));
      (fs.writeFile as any).mockImplementation(async (p: string) => {
        writtenAssets.push(String(p));
      });

      const sequence: any = {
        movie_id: 'batch-preprod-test',
        metadata: { title: 'Test', global_style: 'Cinematic' },
        characters: [
          { id: 'ALICE', dna_prompt: 'Woman in navy blazer' },
          { id: 'BOB', dna_prompt: 'Man in charcoal coat' },
        ],
        locations: [],
        props: [{ id: 'KEYCARD', prompt: 'Scratched silver security keycard' }],
        scenes: [],
      };

      await orchestrator.generateAssets(sequence);

      expect(waveCalls).toEqual([
        { label: 'preprod_assets', count: 3 },
        { label: 'preprod_profiles', count: 2 },
      ]);
      expect(batchProvider.generateImage).toHaveBeenCalledTimes(5);
      expect(writtenAssets.some((p) => p.includes('ALICE') && p.endsWith('dna_sheet.png'))).toBe(true);
      expect(writtenAssets.some((p) => p.includes('ALICE') && p.endsWith('side_profile.png'))).toBe(true);
      expect(writtenAssets.some((p) => p.includes('BOB') && p.endsWith('dna_sheet.png'))).toBe(true);
      expect(writtenAssets.some((p) => p.includes('BOB') && p.endsWith('side_profile.png'))).toBe(true);
      expect(writtenAssets.some((p) => p.includes('KEYCARD') && p.endsWith('reference.png'))).toBe(true);
    });
  });

  describe('Gemini TTS Inline Dialogue Tags in director motion & video', () => {
    const baseSceneAndManifest = (movieId: string, shots: any[]) => ({
      sequence: {
        movie_id: movieId,
        metadata: { title: 'Inline Tag Test', global_style: 'Noir' },
        characters: [
          {
            id: 'ALICE',
            dna_prompt: 'Woman in navy coat',
            voice_ref_wav: 'voices/alice.wav',
            voice_profile: 'Low, crisp alto',
            presence: 'on_camera',
          },
          {
            id: 'VANCE',
            dna_prompt: 'Man on phone',
            voice_ref_wav: 'voices/vance.wav',
            voice_profile: 'Gravelly baritone',
            presence: 'voice_only',
          },
        ],
        locations: [{ id: 'ROOM', location_prompt: 'Dim office' }],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'ROOM',
            synopsis: 'Tense exchange.',
            shots,
          },
        ],
      },
      manifest: {
        movie_id: movieId,
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: shots.map((s) => ({
          shot_id: s.shot_id,
          beauty_path: `shots/${s.shot_id}/beauty.png`,
          styled_path: `shots/${s.shot_id}/styled_base.png`,
          metadata_path: `shots/${s.shot_id}/metadata.json`,
        })),
      },
    });

    const wireBasicFs = (metadataChars: Array<{ character_id: string; screen_side: string; posture: string }>, extraReadFileSync?: (p: string) => string) => {
      vi.mocked(fsSync.existsSync).mockReturnValue(true);
      (fsSync as any).statSync = vi.fn(() => ({
        mtimeMs: 1000,
        size: 100,
        isFile: () => true,
        isDirectory: () => false,
      }));
      if (extraReadFileSync) {
        vi.mocked(fsSync.readFileSync).mockImplementation((p: any) => extraReadFileSync(String(p)));
      }
      vi.mocked(fs.readFile).mockImplementation(async (p: any) => {
        const s = String(p);
        if (s.endsWith('metadata.json')) {
          return JSON.stringify({ characters_in_frame: metadataChars });
        }
        return Buffer.from('fake-img');
      });
      vi.mocked(fs.mkdir).mockResolvedValue(undefined as any);
      vi.mocked(fs.writeFile).mockResolvedValue(undefined);
      vi.mocked(fs.copyFile).mockResolvedValue(undefined);
      vi.mocked(fs.unlink).mockResolvedValue(undefined);
    };

    it('auto mode reuses pre-tagged gemini_text at $0 without calling LLM tagging', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { sequence, manifest } = baseSceneAndManifest('inline-reuse', [
        {
          shot_id: 'shot_001',
          shot_type: 'MCU',
          camera_movement: 'static',
          target_duration_seconds: 5.0,
          visual_details: 'Alice looks up.',
          dialogue: {
            speaker_id: 'ALICE',
            text: 'Wait... you knew all along.',
            emotion: 'cold',
            gemini_text: 'Wait... <short pause> you knew <sigh> all along.',
            gemini_style: 'cold, restrained',
          },
        },
      ]);
      wireBasicFs([{ character_id: 'ALICE', screen_side: 'center', posture: 'standing' }]);

      const mockLLM = { apiKey: 'k', generateText: vi.fn(), generateObject: vi.fn() };
      const mockVideo = { generateVideo: vi.fn().mockResolvedValue('/tmp/out/raw.mp4'), close: vi.fn() };
      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, mockVideo as any, {
        outputDir: '/tmp/out',
        movieId: 'inline-reuse',
        videoModel: 'gemini-omni-1.2-flash' as any,
        qaEnabled: false,
        optimizePrompts: false,
      });
      vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot').mockResolvedValue('/tmp/out/final.mp4');

      const res = await orchestrator.generateMotionDetailed(sequence as any, manifest as any);
      expect(res.tagMode).toBe('auto');
      expect(mockLLM.generateObject).not.toHaveBeenCalled();
      expect(mockVideo.generateVideo).toHaveBeenCalledWith(
        expect.any(Buffer),
        expect.stringContaining('"Wait... <short pause> you knew <sigh> all along."'),
        expect.anything(),
      );
    });

    it('auto mode batch-tags untagged shots scoped to --shot and persists them to director_sequence.json', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { sequence, manifest } = baseSceneAndManifest('inline-batch-tag', [
        {
          shot_id: 'shot_001',
          shot_type: 'MCU',
          camera_movement: 'static',
          target_duration_seconds: 4.0,
          visual_details: 'Alice exhales.',
          dialogue: { speaker_id: 'ALICE', text: 'Leave the key on the desk.', emotion: 'weary' },
        },
        {
          shot_id: 'shot_002',
          shot_type: 'MCU',
          camera_movement: 'static',
          target_duration_seconds: 4.0,
          visual_details: 'Alice turns away.',
          dialogue: { speaker_id: 'ALICE', text: 'Do not follow me.', emotion: 'sharp' },
        },
      ]);
      wireBasicFs([{ character_id: 'ALICE', screen_side: 'center', posture: 'standing' }]);

      const mockLLM = {
        apiKey: 'k',
        generateText: vi.fn(),
        generateObject: vi.fn().mockResolvedValue({
          lines: [
            {
              shot_id: 'shot_001',
              gemini_text: '<sigh> Leave the key on the desk.',
              gemini_style: 'weary, quiet',
            },
          ],
        }),
      };
      const mockVideo = { generateVideo: vi.fn().mockResolvedValue('/tmp/out/raw.mp4'), close: vi.fn() };
      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, mockVideo as any, {
        outputDir: '/tmp/out',
        movieId: 'inline-batch-tag',
        videoModel: 'ltx-2.5' as any,
        qaEnabled: false,
        optimizePrompts: false,
      });
      vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot').mockResolvedValue('/tmp/out/final.mp4');

      await orchestrator.generateMotionDetailed(sequence as any, manifest as any, {
        shotId: 'shot_001',
        assembleMovie: false,
      });

      expect(mockLLM.generateObject).toHaveBeenCalledTimes(1);
      const tagPrompt = mockLLM.generateObject.mock.calls[0][0] as string;
      expect(tagPrompt).toContain('shot_001');
      expect(tagPrompt).not.toContain('shot_002');
      expect((sequence.scenes[0].shots[0].dialogue as any).gemini_text).toBe('<sigh> Leave the key on the desk.');
      expect((sequence.scenes[0].shots[1].dialogue as any).gemini_text).toBeUndefined();
      expect(mockVideo.generateVideo).toHaveBeenCalledWith(
        expect.any(Buffer),
        expect.stringContaining('"<sigh> Leave the key on the desk."'),
        expect.anything(),
      );
      const seqWrites = vi.mocked(fs.writeFile).mock.calls.filter(([p]) =>
        String(p).includes('director_sequence.json'),
      );
      expect(seqWrites.length).toBeGreaterThan(0);
      expect(String(seqWrites[seqWrites.length - 1][1])).toContain('<sigh> Leave the key on the desk.');
    });

    it('imports --table-read metadata without changing voice conversion or fallback TTS', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { sequence, manifest } = baseSceneAndManifest('inline-tr', [
        {
          shot_id: 'shot_001',
          shot_type: 'MCU',
          camera_movement: 'static',
          target_duration_seconds: 4.0,
          visual_details: 'Alice speaks.',
          dialogue: { speaker_id: 'ALICE', text: 'I found the ledger.', emotion: 'calm' },
        },
      ]);
      wireBasicFs(
        [{ character_id: 'ALICE', screen_side: 'center', posture: 'standing' }],
        (p) => {
          if (p.endsWith('ep01_table_read.json')) {
            return JSON.stringify({
              engine: 'gemini',
              episode_num: 1,
              cue_sheet: [
                {
                  line_id: 'L0001',
                  segment_type: 'dialogue',
                  speaker: 'ALICE',
                  text: 'I found the ledger.',
                  gemini_text: '<breath> I found <short pause> the ledger.',
                  gemini_style: 'hushed, tense',
                },
              ],
            });
          }
          return '';
        },
      );

      const mockLLM = { apiKey: 'k', generateText: vi.fn(), generateObject: vi.fn() };
      const mockVideo = { generateVideo: vi.fn().mockResolvedValue('/tmp/out/raw.mp4'), close: vi.fn() };
      const mockAudio = {
        convertVoice: vi.fn().mockRejectedValue(new Error('vc unavailable')),
        generateTTS: vi.fn().mockResolvedValue(Buffer.from('tts')),
        generateSpeech: vi.fn().mockResolvedValue('/tmp/tts.mp3'),
        close: vi.fn(),
      };
      const orchestrator = new DirectorOrchestrator(
        mockLLM as any,
        undefined,
        mockAudio as any,
        mockVideo as any,
        {
          outputDir: '/tmp/out',
          movieId: 'inline-tr',
          videoModel: 'gemini-omni-1.2-flash' as any,
          qaEnabled: false,
          optimizePrompts: false,
        },
      );
      vi.spyOn(orchestrator as any, 'hasAudioStream').mockResolvedValue(true);
      vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot').mockResolvedValue('/tmp/out/final.mp4');

      await orchestrator.generateMotionDetailed(sequence as any, manifest as any, {
        tableReadPath: '/tmp/ep01_table_read.json',
      });

      expect(mockLLM.generateObject).not.toHaveBeenCalled();
      expect(mockVideo.generateVideo).toHaveBeenCalledWith(
        expect.any(Buffer),
        expect.stringContaining('"<breath> I found <short pause> the ledger."'),
        expect.anything(),
      );
      // Fallback TTS must still receive plain untagged dialogue.text
      expect(mockAudio.generateTTS).toHaveBeenCalledWith(
        'I found the ledger.',
        expect.anything(),
      );
    });

    it('supports --tag-mode none without wiping persisted gemini_text and skips tagging on unsupported models', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { sequence, manifest } = baseSceneAndManifest('inline-none-veo', [
        {
          shot_id: 'shot_001',
          shot_type: 'MCU',
          camera_movement: 'static',
          target_duration_seconds: 4.0,
          visual_details: 'Alice speaks.',
          dialogue: {
            speaker_id: 'ALICE',
            text: 'No tags here.',
            emotion: 'calm',
            gemini_text: '<sigh> No tags here.',
            gemini_style: 'weary',
          },
        },
      ]);
      wireBasicFs([{ character_id: 'ALICE', screen_side: 'center', posture: 'standing' }]);

      const mockLLM = { apiKey: 'k', generateText: vi.fn(), generateObject: vi.fn() };
      const mockVideo = { generateVideo: vi.fn().mockResolvedValue('/tmp/out/raw.mp4'), close: vi.fn() };
      const orchestratorNone = new DirectorOrchestrator(mockLLM as any, undefined, undefined, mockVideo as any, {
        outputDir: '/tmp/out',
        movieId: 'inline-none-veo',
        videoModel: 'gemini-omni-1.2-flash' as any,
        qaEnabled: false,
        optimizePrompts: false,
      });
      vi.spyOn((orchestratorNone as any).shotAssembler, 'assembleShot').mockResolvedValue('/tmp/out/final.mp4');

      await orchestratorNone.generateMotionDetailed(sequence as any, manifest as any, {
        tagMode: 'none',
      });
      expect(mockLLM.generateObject).not.toHaveBeenCalled();
      expect(mockVideo.generateVideo.mock.calls[0][1]).not.toContain('<sigh>');
      expect(mockVideo.generateVideo.mock.calls[0][1]).toContain('"No tags here."');
      // Persisted gemini_text remains intact
      expect((sequence.scenes[0].shots[0].dialogue as any).gemini_text).toBe('<sigh> No tags here.');

      // Unsupported model (veo-3.1-fast) skips tagging and sends plain text even in default auto mode
      mockVideo.generateVideo.mockClear();
      const { sequence: seqVeo, manifest: manVeo } = baseSceneAndManifest('inline-veo', [
        {
          shot_id: 'shot_001',
          shot_type: 'MCU',
          camera_movement: 'static',
          target_duration_seconds: 4.0,
          visual_details: 'Alice speaks.',
          dialogue: { speaker_id: 'ALICE', text: 'Plain veo line.', emotion: 'calm' },
        },
      ]);
      const orchestratorVeo = new DirectorOrchestrator(mockLLM as any, undefined, undefined, mockVideo as any, {
        outputDir: '/tmp/out',
        movieId: 'inline-veo',
        videoModel: 'veo-3.1-fast' as any,
        qaEnabled: false,
        optimizePrompts: false,
      });
      vi.spyOn((orchestratorVeo as any).shotAssembler, 'assembleShot').mockResolvedValue('/tmp/out/final.mp4');
      await orchestratorVeo.generateMotionDetailed(seqVeo as any, manVeo as any);
      expect(mockLLM.generateObject).not.toHaveBeenCalled();
      expect(mockVideo.generateVideo.mock.calls[0][1]).toContain('"Plain veo line."');
    });

    it('tags off-screen VO vocal-booth pass on LTX 2.5 while keeping Chatterbox convertVoice and fallback TTS untouched', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { sequence, manifest } = baseSceneAndManifest('inline-vo', [
        {
          shot_id: 'shot_001',
          shot_type: 'MCU',
          camera_movement: 'static',
          target_duration_seconds: 4.0,
          visual_details: 'Alice listens.',
          dialogue: {
            speaker_id: 'VANCE',
            text: 'Check the trunk.',
            emotion: 'cold',
            gemini_text: '<chuckle> Check <short pause> the trunk.',
            gemini_style: 'cold, amused',
          },
        },
      ]);
      wireBasicFs([{ character_id: 'ALICE', screen_side: 'center', posture: 'sitting' }]);

      const mockLLM = { apiKey: 'k', generateText: vi.fn(), generateObject: vi.fn() };
      const mockMainVideo = { generateVideo: vi.fn().mockResolvedValue('/tmp/vo_booth.mp4'), close: vi.fn() };
      const mockSilentVideo = { generateVideo: vi.fn().mockResolvedValue('/tmp/alice_silent.mp4'), close: vi.fn() };
      const mockAudio = {
        convertVoice: vi.fn().mockResolvedValue('/tmp/vo_vc.mp3'),
        convertAudioVoice: vi.fn(),
        generateTTS: vi.fn(),
        generateSpeech: vi.fn(),
        close: vi.fn(),
      };
      const orchestrator = new DirectorOrchestrator(
        mockLLM as any,
        undefined,
        mockAudio as any,
        mockMainVideo as any,
        {
          outputDir: '/tmp/out',
          movieId: 'inline-vo',
          videoModel: 'ltx-2.5' as any,
          silentVideoProvider: mockSilentVideo as any,
          silentVideoModel: 'ltx-2.5' as any,
          qaEnabled: false,
          optimizePrompts: false,
        },
      );
      vi.spyOn(orchestrator as any, 'hasAudioStream').mockResolvedValue(true);
      vi.spyOn((orchestrator as any).shotAssembler, 'getAudioDurationSeconds').mockResolvedValue(4.0);
      vi.spyOn((orchestrator as any).shotAssembler, 'assembleShot').mockResolvedValue('/tmp/out/final.mp4');

      await orchestrator.generateMotionDetailed(sequence as any, manifest as any);
      expect(mockMainVideo.generateVideo).toHaveBeenCalledWith(
        expect.any(Buffer),
        expect.stringContaining('"<chuckle> Check... the trunk."'),
        expect.objectContaining({ hasDialogue: true, resolution: '360p' }),
      );
      expect(mockAudio.convertVoice).toHaveBeenCalledWith('/tmp/vo_booth.mp4', expect.stringContaining('vance.wav'));
      expect(mockSilentVideo.generateVideo).toHaveBeenCalledWith(
        expect.any(Buffer),
        expect.stringContaining('No dialogue.'),
        expect.objectContaining({ hasDialogue: false }),
      );
    });

    it('supports inline tags in generateVideoOnly (director video)', async () => {
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');
      const { sequence, manifest } = baseSceneAndManifest('inline-video-only', [
        {
          shot_id: 'shot_001',
          shot_type: 'MCU',
          camera_movement: 'static',
          target_duration_seconds: 4.0,
          visual_details: 'Alice speaks.',
          dialogue: {
            speaker_id: 'ALICE',
            text: 'Look behind you.',
            emotion: 'tense',
            gemini_text: '<gasp> Look behind you.',
            gemini_style: 'whispered, urgent',
          },
        },
      ]);
      wireBasicFs([{ character_id: 'ALICE', screen_side: 'center', posture: 'standing' }]);

      const mockLLM = { apiKey: 'k', generateText: vi.fn(), generateObject: vi.fn() };
      const mockVideo = { generateVideo: vi.fn().mockResolvedValue('/tmp/out/raw.mp4'), close: vi.fn() };
      const orchestrator = new DirectorOrchestrator(mockLLM as any, undefined, undefined, mockVideo as any, {
        outputDir: '/tmp/out',
        movieId: 'inline-video-only',
        videoModel: 'gemini-omni-1.2-flash' as any,
        qaEnabled: false,
        optimizePrompts: false,
      });

      const res = await orchestrator.generateVideoOnly(sequence as any, manifest as any);
      expect(res.generated_shots).toEqual(['shot_001']);
      expect(mockVideo.generateVideo).toHaveBeenCalledWith(
        expect.any(Buffer),
        expect.stringContaining('"<gasp> Look behind you."'),
        expect.anything(),
      );
    });

    it('forwards TrackedLLMProvider.unload and unloads local Ollama before LTX 2.5 generateVideo (skipping on cloud Gemini Omni)', async () => {
      const { TrackedLLMProvider } = await import('../src/governance/tracked-provider');
      const { DirectorOrchestrator } = await import('../src/pipeline/director-orchestrator');

      const innerUnload = vi.fn().mockResolvedValue(undefined);
      const mockRunContext = {
        runId: 'run-unload-test',
        ledger: {
          reserve: vi.fn().mockReturnValue({ allowed: true }),
          reconcile: vi.fn(),
          getPricing: vi.fn().mockReturnValue({}),
        },
      };
      const tracked = new TrackedLLMProvider(
        { generateObject: vi.fn(), generateText: vi.fn(), unload: innerUnload } as any,
        mockRunContext as any,
        'ollama-llm',
        'qwen4:35b-a3b-q4_K_M',
      );
      await tracked.unload();
      expect(innerUnload).toHaveBeenCalledTimes(1);

      const events: string[] = [];
      const fastUnload = vi.fn().mockImplementation(async () => {
        events.push('ollama_unload');
      });
      const mockFastLlm = {
        generateText: vi.fn().mockResolvedValue('Optimized LTX prompt'),
        generateObject: vi.fn(),
        getModel: () => 'qwen4:35b-a3b-q4_K_M',
        getProviderName: () => 'ollama-llm',
        unload: fastUnload,
      };
      const mockLtxVideo = {
        generateVideo: vi.fn().mockImplementation(async () => {
          events.push('video_generate');
          return '/tmp/out/raw.mp4';
        }),
        close: vi.fn(),
      };
      const { sequence, manifest } = baseSceneAndManifest('vram-handoff-ltx', [
        {
          shot_id: 'shot_001',
          shot_type: 'MCU',
          camera_movement: 'static',
          target_duration_seconds: 4.0,
          visual_details: 'Alice listens.',
        },
      ]);
      wireBasicFs([{ character_id: 'ALICE', screen_side: 'center', posture: 'standing' }]);

      const ltxOrchestrator = new DirectorOrchestrator(
        { apiKey: 'k', generateText: vi.fn(), generateObject: vi.fn() } as any,
        undefined,
        undefined,
        mockLtxVideo as any,
        {
          outputDir: '/tmp/out',
          movieId: 'vram-handoff-ltx',
          videoModel: 'ltx-2.5' as any,
          fastLlmProvider: mockFastLlm as any,
          fastProviderName: 'ollama-llm',
          qaEnabled: false,
          optimizePrompts: true,
        },
      );
      vi.spyOn((ltxOrchestrator as any).promptOptimizer, 'loadGuide').mockResolvedValue('LTX Guide');
      vi.spyOn((ltxOrchestrator as any).promptOptimizer, 'loadFromDiskCache').mockResolvedValue(null);
      vi.spyOn((ltxOrchestrator as any).promptOptimizer, 'saveToDiskCache').mockResolvedValue(undefined);
      vi.spyOn((ltxOrchestrator as any).shotAssembler, 'assembleShot').mockResolvedValue('/tmp/out/final.mp4');

      await ltxOrchestrator.generateMotionDetailed(sequence as any, manifest as any);
      expect(events).toEqual(['ollama_unload', 'video_generate']);

      // Cloud video model (Gemini Omni): skip unloading local Ollama before generateVideo
      events.length = 0;
      fastUnload.mockClear();
      mockFastLlm.generateText.mockClear();
      const mockOmniVideo = {
        generateVideo: vi.fn().mockImplementation(async () => {
          events.push('omni_generate');
          return '/tmp/out/omni.mp4';
        }),
        close: vi.fn(),
      };
      const omniOrchestrator = new DirectorOrchestrator(
        { apiKey: 'k', generateText: vi.fn(), generateObject: vi.fn() } as any,
        undefined,
        undefined,
        mockOmniVideo as any,
        {
          outputDir: '/tmp/out',
          movieId: 'vram-handoff-omni',
          videoModel: 'gemini-omni-1.2-flash' as any,
          fastLlmProvider: mockFastLlm as any,
          fastProviderName: 'ollama-llm',
          qaEnabled: false,
          optimizePrompts: true,
        },
      );
      vi.spyOn((omniOrchestrator as any).promptOptimizer, 'loadGuide').mockResolvedValue('Omni Guide');
      vi.spyOn((omniOrchestrator as any).promptOptimizer, 'loadFromDiskCache').mockResolvedValue(null);
      vi.spyOn((omniOrchestrator as any).promptOptimizer, 'saveToDiskCache').mockResolvedValue(undefined);
      vi.spyOn((omniOrchestrator as any).shotAssembler, 'assembleShot').mockResolvedValue('/tmp/out/final.mp4');

      await omniOrchestrator.generateMotionDetailed(sequence as any, manifest as any);
      expect(fastUnload).not.toHaveBeenCalled();
      expect(events).toEqual(['omni_generate']);
    });
  });
});




