import { describe, it, expect, vi, beforeEach } from 'vitest';
import { ContentParser } from '../src/pipeline/content-parser';
import { LLMProvider } from '../src/types/providers';
import { MovieSequenceSchema } from '../src/schemas/movie-document';

describe('ContentParser', () => {
  let mockProvider: LLMProvider;
  let parser: ContentParser;

  beforeEach(() => {
    mockProvider = {
      generateObject: vi.fn(),
    };
    parser = new ContentParser(mockProvider);
  });

  const sampleMarkdown = `
Title: The Midnight Code
Author: Gemini
Draft date: 2026-03-27

EXT. ALLEYWAY - NIGHT

A rain-slicked alleyway at midnight. DETECTIVE (50s), a grizzled veteran in a worn trench coat, discovers a mysterious glowing data pad.

ASSISTANT (20s), a young, eager tech specialist, watches from the shadows.

DETECTIVE
(Relieved but cautious)
Finally... I found it.

[Shot 1: Close-up on the data pad glowing in the rain. Low angle. 50mm. f/1.4. Static. Anchor: The data pad. SFX: electric_hum.wav at 0.5s]
  `;

  const sampleMetadata = {
    characters: [
      { id: 'DETECTIVE', dna_prompt: 'A grizzled veteran in a worn trench coat.', voice_ref_wav: 'voices/detective.wav' },
      { id: 'ASSISTANT', dna_prompt: 'A young, eager tech specialist.', voice_ref_wav: 'voices/assistant.wav' },
    ],
    locations: [
      { id: 'ALLEYWAY', location_prompt: 'A rain-slicked alleyway at midnight. INT./EXT. ALLEYWAY - NIGHT.' },
    ],
  };

  it('should parse a Fountain screenplay and metadata into a validated MovieSequence using chunking', async () => {
    const batchOutput = {
      scenes: [
        {
          scene_id: 'scene_1',
          location_id: 'ALLEYWAY',
          situational_setup: 'The detective discovers a mysterious glowing data pad.',
          shots: [
            {
              shot_id: 'shot_1',
              visual_details: 'Close-up on the data pad glowing in the rain.',
              camera: {
                shot_type: 'Close-up',
                focal_length_mm: 50,
                aperture: 'f/1.4',
                camera_movement: 'Static',
                angle: 'Low angle',
              },
              blocking_anchor: 'The data pad',
              dialogue: {
                speaker_id: 'DETECTIVE',
                text: 'Finally... I found it.',
                emotion: 'Relieved but cautious',
              },
              target_duration_seconds: -5, // Negative duration triggers validation failure/refinement
              sound_effects: [{ filename: 'electric_hum.wav', offset_seconds: 0.5 }],
            },
          ],
        },
      ],
    };

    const finalOutput = {
      movie_id: 'test-id',
      metadata: {
        title: 'The Midnight Code',
        global_style: 'Cinematic',
      },
      characters: sampleMetadata.characters,
      locations: sampleMetadata.locations,
      scenes: [
        {
          scene_id: 'scene_1',
          location_id: 'ALLEYWAY',
          situational_setup: 'The detective discovers a mysterious glowing data pad.',
          shots: [
            {
              shot_id: 'shot_1',
              visual_details: 'Close-up on the data pad glowing in the rain.',
              camera: {
                shot_type: 'Close-up',
                focal_length_mm: 50,
                aperture: 'f/1.4',
                camera_movement: 'Static',
                angle: 'Low angle',
              },
              blocking_anchor: 'The data pad',
              dialogue: {
                speaker_id: 'DETECTIVE',
                text: 'Finally... I found it.',
                emotion: 'Relieved but cautious',
              },
              target_duration_seconds: 5,
              sound_effects: [{ filename: 'electric_hum.wav', offset_seconds: 0.5 }],
              cinematic_look: 'Cinematic, high contrast',
            },
          ],
        },
      ],
    };

    // Use smart mock implementation to handle location matcher calls separately
    (mockProvider.generateObject as any).mockImplementation((prompt: string, schema: any, sysInst: string) => {
      if (sysInst && sysInst.includes('location matcher')) {
        return Promise.resolve({ standing_set_id: 'none' });
      }
      if (sysInst && sysInst.includes('script supervisor') && sysInst.includes('aggregated MovieSequence JSON')) {
        return Promise.resolve(finalOutput);
      }
      return Promise.resolve(batchOutput);
    });


    const result = await parser.parse(sampleMarkdown, sampleMetadata);

    expect(result.movie_id).toBeDefined();
    expect(result.metadata.title).toBe('The Midnight Code');
    expect(result.scenes).toEqual(finalOutput.scenes);

    // Verify batch call
    expect(mockProvider.generateObject).toHaveBeenCalledWith(
      expect.stringContaining('SCENES:'),
      expect.anything(), // BatchSchema
      expect.stringContaining('relational scene description'),
      expect.anything()
    );

    // Verify refinement call was performed even for single batch to ensure structural integrity
    const parsingCalls = (mockProvider.generateObject as any).mock.calls.filter(
      (c: any) => !c[2] || !c[2].includes('location matcher')
    );
    expect(parsingCalls.length).toBe(2);
  });

  describe('Dialogue Deduplication', () => {
    it('should programmatically remove duplicate consecutive dialogues', () => {
      const sequence: any = {
        movie_id: 'test-movie',
        metadata: { title: 'Deduplication Test', global_style: 'Cinematic' },
        characters: [],
        locations: [],
        scenes: [
          {
            scene_id: 'scene_1',
            location_id: 'ALLEYWAY',
            situational_setup: 'Test setup',
            shots: [
              {
                shot_id: 'shot_1',
                visual_details: 'Shot 1 details',
                cinematic_look: 'Cinematic',
                camera: { shot_type: 'WS', focal_length: '35mm', aperture: 'f/4.0', camera_movement: 'Static', angle: 'frontal' },
                blocking_anchor: 'anchor',
                dialogue: { speaker_id: 'DETECTIVE', text: 'You haven\'t touched your cake.', emotion: 'curious' },
                target_duration_seconds: 3
              },
              {
                shot_id: 'shot_2',
                visual_details: 'Shot 2 details',
                cinematic_look: 'Cinematic',
                camera: { shot_type: 'MCU', focal_length: '50mm', aperture: 'f/2.8', camera_movement: 'Static', angle: 'frontal' },
                blocking_anchor: 'anchor',
                dialogue: { speaker_id: 'DETECTIVE', text: 'You haven\'t touched your cake.', emotion: 'curious' },
                target_duration_seconds: 3
              }
            ]
          }
        ]
      };

      // Since expectedDialoguesCache is empty, it will fall back to local duplicate check
      const result = (parser as any).deduplicateSequence(sequence);
      
      expect(result.scenes[0].shots[0].dialogue).toBeDefined();
      expect(result.scenes[0].shots[0].dialogue.text).toBe('You haven\'t touched your cake.');
      expect(result.scenes[0].shots[1].dialogue).toBeUndefined(); // Deduplicated!
    });

    it('should use screenplay sequence alignment to remove duplicate dialogues', () => {
      // Seed expected dialogues cache
      (parser as any).expectedDialoguesCache.set('scene_1', [
        { speaker: 'DETECTIVE', text: 'You haven\'t touched your cake.' },
        { speaker: 'ASSISTANT', text: 'I\'m not hungry.' }
      ]);

      const sequence: any = {
        movie_id: 'test-movie',
        metadata: { title: 'Deduplication Test', global_style: 'Cinematic' },
        characters: [],
        locations: [],
        scenes: [
          {
            scene_id: 'scene_1',
            location_id: 'ALLEYWAY',
            situational_setup: 'Test setup',
            shots: [
              {
                shot_id: 'shot_1',
                visual_details: 'Shot 1',
                cinematic_look: 'Cinematic',
                camera: { shot_type: 'WS', focal_length: '35mm', aperture: 'f/4.0', camera_movement: 'Static', angle: 'frontal' },
                blocking_anchor: 'anchor',
                dialogue: { speaker_id: 'DETECTIVE', text: 'You haven\'t touched your cake.', emotion: 'curious' },
                target_duration_seconds: 3
              },
              {
                shot_id: 'shot_2',
                visual_details: 'Shot 2',
                cinematic_look: 'Cinematic',
                camera: { shot_type: 'MCU', focal_length: '50mm', aperture: 'f/2.8', camera_movement: 'Static', angle: 'frontal' },
                blocking_anchor: 'anchor',
                dialogue: { speaker_id: 'DETECTIVE', text: 'You haven\'t touched your cake.', emotion: 'curious' }, // DUPLICATE
                target_duration_seconds: 3
              },
              {
                shot_id: 'shot_3',
                visual_details: 'Shot 3',
                cinematic_look: 'Cinematic',
                camera: { shot_type: 'CU', focal_length: '50mm', aperture: 'f/1.4', camera_movement: 'Static', angle: 'frontal' },
                blocking_anchor: 'anchor',
                dialogue: { speaker_id: 'ASSISTANT', text: 'I\'m not hungry.', emotion: 'sad' }, // VALID
                target_duration_seconds: 3
              }
            ]
          }
        ]
      };

      const result = (parser as any).deduplicateSequence(sequence);
      
      expect(result.scenes[0].shots[0].dialogue).toBeDefined();
      expect(result.scenes[0].shots[1].dialogue).toBeUndefined(); // Deduplicated!
      expect(result.scenes[0].shots[2].dialogue).toBeDefined();
      expect(result.scenes[0].shots[2].dialogue.text).toBe('I\'m not hungry.');
    });

    it('should propagate dialogue removal to relational_blocking.shots if present', () => {
      const sequence: any = {
        movie_id: 'test-movie',
        metadata: { title: 'Deduplication Test', global_style: 'Cinematic' },
        characters: [],
        locations: [],
        scenes: [
          {
            scene_id: 'scene_1',
            location_id: 'ALLEYWAY',
            situational_setup: 'Test setup',
            relational_blocking: {
              shots: [
                {
                  shot_id: 'shot_1',
                  shot_type: 'WS',
                  subject: 'DETECTIVE',
                  framing: 'full_body',
                  angle: 'frontal',
                  height: 'eye_level',
                  dialogue: { speaker_id: 'DETECTIVE', text: 'You haven\'t touched your cake.', emotion: 'curious' }
                },
                {
                  shot_id: 'shot_2',
                  shot_type: 'MCU',
                  subject: 'DETECTIVE',
                  framing: 'head_and_shoulders',
                  angle: 'frontal',
                  height: 'eye_level',
                  dialogue: { speaker_id: 'DETECTIVE', text: 'You haven\'t touched your cake.', emotion: 'curious' }
                }
              ]
            },
            shots: [
              {
                shot_id: 'shot_1',
                visual_details: 'Shot 1',
                cinematic_look: 'Cinematic',
                camera: { shot_type: 'WS', focal_length: '35mm', aperture: 'f/4.0', camera_movement: 'Static', angle: 'frontal' },
                blocking_anchor: 'anchor',
                dialogue: { speaker_id: 'DETECTIVE', text: 'You haven\'t touched your cake.', emotion: 'curious' },
                target_duration_seconds: 3
              },
              {
                shot_id: 'shot_2',
                visual_details: 'Shot 2',
                cinematic_look: 'Cinematic',
                camera: { shot_type: 'MCU', focal_length: '50mm', aperture: 'f/2.8', camera_movement: 'Static', angle: 'frontal' },
                blocking_anchor: 'anchor',
                dialogue: { speaker_id: 'DETECTIVE', text: 'You haven\'t touched your cake.', emotion: 'curious' },
                target_duration_seconds: 3
              }
            ]
          }
        ]
      };

      const result = (parser as any).deduplicateSequence(sequence);
      
      // Check main shots
      expect(result.scenes[0].shots[0].dialogue).toBeDefined();
      expect(result.scenes[0].shots[1].dialogue).toBeUndefined(); // Main shot duplicate deleted
      
      // Check relational blocking shots
      expect(result.scenes[0].relational_blocking.shots[0].dialogue).toBeDefined();
      expect(result.scenes[0].relational_blocking.shots[1].dialogue).toBeUndefined(); // Propagated delete!
    });
  });
});
