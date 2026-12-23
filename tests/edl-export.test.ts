import { describe, it, expect } from 'vitest';
import { buildEDL, exportOTIO, exportFCPXML } from '../src/utils/edl-builder';
import { DirectorSequence } from '../src/schemas/director-sequence';
import { RenderManifest } from '../src/schemas/render-manifest';

describe('EDL, OTIO & FCPXML Export Engine', () => {
  const sampleSequence: DirectorSequence = {
    movie_id: 'test_movie_edl_01',
    metadata: {
      title: 'The Standoff',
      global_style: 'Cinematic Noir',
    },
    characters: [
      { id: 'LIEUTENANT', dna_prompt: 'A tired detective.', sex: 'male', age: 48 },
      { id: 'VALENTINE', dna_prompt: 'A wealthy suspect.', sex: 'male', age: 52 },
    ],
    locations: [
      { id: 'loft_main', location_prompt: 'An upscale penthouse loft at night.' },
    ],
    props: [
      { id: 'CRYSTAL_DECANTER', prompt: 'A crystal whiskey decanter.' },
    ],
    scenes: [
      {
        scene_id: 'scene_01',
        location_id: 'loft_main',
        synopsis: 'The Lieutenant questions Valentine.',
        standing_set_id: 'penthouse_loft',
        shots: [
          {
            shot_id: 'shot_001',
            beat: 'part1_entrance',
            shot_type: 'WS',
            camera_movement: 'slow_dolly_in',
            visual_details: 'Lieutenant enters through the double doors.',
            target_duration_seconds: 4.0,
            handle_pre_seconds: 0.5,
            handle_post_seconds: 0.5,
            transition_out: 'cut',
            audio: {
              room_tone_profile: 'penthouse_loft_acoustic',
              foley_cues: [
                { description: 'Heavy door click', offset_s: 0.2 },
              ],
            },
          },
          {
            shot_id: 'shot_002',
            beat: 'part2_confrontation',
            shot_type: 'MCU',
            camera_movement: 'static',
            visual_details: 'Lieutenant stares across the table.',
            dialogue: {
              speaker_id: 'LIEUTENANT',
              text: 'Where were you at eight oclock, Doctor?',
              emotion: 'calm',
            },
            target_duration_seconds: 3.5,
            handle_pre_seconds: 0.4,
            handle_post_seconds: 0.6,
            transition_out: 'dissolve',
            audio: {
              dialogue_timing: {
                start_offset_s: 0.4,
                estimated_duration_s: 3.1,
              },
              room_tone_profile: 'penthouse_loft_acoustic',
              score_cue: 'subtle_low_tension_drone',
            },
          },
        ],
      },
    ],
  };

  const sampleManifest: RenderManifest = {
    movie_id: 'test_movie_edl_01',
    scene_id: 'scene_01',
    created_at: new Date().toISOString(),
    shots: [
      {
        shot_id: 'shot_001',
        frame_count: 96,
        camera_name: 'CAM_Master_Wide',
        beauty_path: 'shots/shot_001/beauty.png',
        assembled_path: 'shots/shot_001/final_shot.mp4',
        ambient_audio_path: 'shots/shot_001/ambient.mp3',
      },
      {
        shot_id: 'shot_002',
        frame_count: 84,
        camera_name: 'CAM_mcu_a_clean',
        beauty_path: 'shots/shot_002/beauty.png',
        assembled_path: 'shots/shot_002/final_shot.mp4',
        voice_audio_path: 'shots/shot_002/speech.mp3',
        ambient_audio_path: 'shots/shot_002/ambient.mp3',
      },
    ],
  };

  it('should build an EDL with accurate multi-track audio assignments and timeline positions', () => {
    const edl = buildEDL(sampleSequence, [sampleManifest]);

    expect(edl.movie_id).toBe('test_movie_edl_01');
    expect(edl.frame_rate).toBe(24);
    expect(edl.decisions.length).toBe(2);

    // Shot 1 check
    const d1 = edl.decisions[0];
    expect(d1.shot_id).toBe('shot_001');
    expect(d1.record_in_s).toBe(0);
    expect(d1.record_out_s).toBe(4.0);
    expect(d1.source_in_s).toBe(0.5); // handle_pre_seconds
    expect(d1.source_out_s).toBe(4.5); // 0.5 handlePre + 4.0 duration
    expect(d1.media_duration_s).toBe(5.0); // 4.0 + 0.5 + 0.5 handles
    expect(d1.audio_tracks.some(a => a.type === 'ambient')).toBe(true);
    expect(d1.audio_tracks.some(a => a.type === 'foley')).toBe(true);

    // Shot 2 check
    const d2 = edl.decisions[1];
    expect(d2.shot_id).toBe('shot_002');
    expect(d2.record_in_s).toBe(4.0);
    expect(d2.record_out_s).toBe(7.5);
    expect(d2.source_in_s).toBe(0.4); // handle_pre_seconds
    expect(d2.source_out_s).toBe(3.9); // 0.4 handlePre + 3.5 duration
    expect(d2.media_duration_s).toBe(4.5); // 3.5 + 0.4 + 0.6 handles
    expect(d2.transition_out).toBe('dissolve');
    const diagTrack = d2.audio_tracks.find(a => a.type === 'dialogue');
    expect(diagTrack).toBeDefined();
    expect(diagTrack?.offset_s).toBe(0.4);
    expect(d2.audio_tracks.some(a => a.type === 'music')).toBe(true);

    expect(edl.total_duration_s).toBe(7.5);
  });

  it('should export valid multi-track OTIO schema JSON', () => {
    const edl = buildEDL(sampleSequence, [sampleManifest]);
    const otioJson = exportOTIO(edl);
    const otio = JSON.parse(otioJson);

    expect(otio.OTIO_SCHEMA).toBe('Timeline.1');
    expect(otio.name).toBe('test_movie_edl_01');
    expect(otio.tracks.OTIO_SCHEMA).toBe('Stack.1');
    expect(otio.tracks.children.length).toBe(5); // V1, A1, A2, A3, A4

    const v1 = otio.tracks.children.find((t: any) => t.name === 'V1');
    expect(v1).toBeDefined();
    expect(v1.children.length).toBe(2);
    expect(v1.children[0].name).toBe('shot_001');
    expect(v1.children[0].source_range.start_time.value).toBe(12); // 0.5s * 24
    expect(v1.children[0].source_range.duration.value).toBe(96); // 4.0s * 24 (timeline record duration)
    expect(v1.children[0].media_reference.available_range.duration.value).toBe(120); // 5.0s * 24 (media with handles)

    const a1 = otio.tracks.children.find((t: any) => t.name.includes('Dialogue'));
    expect(a1).toBeDefined();
    expect(a1.children[1].name).toBe('shot_002_dialogue');
  });

  it('should export valid FCPXML v1.10 XML for DaVinci Resolve', () => {
    const edl = buildEDL(sampleSequence, [sampleManifest]);
    const fcpxml = exportFCPXML(edl);

    expect(fcpxml).toContain('<?xml version="1.0" encoding="UTF-8"?>');
    expect(fcpxml).toContain('<fcpxml version="1.10">');
    expect(fcpxml).toContain('<resources>');
    expect(fcpxml).toContain('<format id="r1"');
    expect(fcpxml).toContain('<project name="test_movie_edl_01">');
    expect(fcpxml).toContain('<spine>');
    expect(fcpxml).toContain('<clip name="shot_001"');
    expect(fcpxml).toContain('<clip name="shot_002"');
    expect(fcpxml).toContain('<audio ref="');
    expect(fcpxml).toContain('</fcpxml>');
  });

  it('should export Track V2 cutaways in OTIO (V2 (Cutaways)) and FCPXML (lane="1") when cutaways are present', () => {
    const edl = buildEDL(sampleSequence, [sampleManifest]);
    edl.decisions[1].cutaways = [
      {
        shot_id: 'shot_015',
        scene_id: 'scene_01',
        kind: 'reaction',
        placement: 'l_cut',
        source_path: 'shots/shot_015/final_shot.mp4',
        source_in_s: 0,
        source_out_s: 1.5,
        media_duration_s: 3.0,
        offset_s: 1.2,
        record_in_s: 5.2,
        record_out_s: 6.7,
      },
    ];

    const otio = JSON.parse(exportOTIO(edl));
    expect(otio.tracks.children.length).toBe(6); // V1, V2 (Cutaways), A1, A2, A3, A4
    const v2 = otio.tracks.children.find((t: any) => t.name === 'V2 (Cutaways)');
    expect(v2).toBeDefined();
    expect(v2.kind).toBe('Video');
    const cutawayClip = v2.children.find((item: any) => item.OTIO_SCHEMA === 'Clip.2' && item.name === 'shot_015');
    expect(cutawayClip).toBeDefined();
    expect(cutawayClip.source_range.duration.value).toBe(36); // 1.5s * 24fps

    const fcpxml = exportFCPXML(edl);
    expect(fcpxml).toContain('name="shot_015"');
    expect(fcpxml).toContain('lane="1"');
    expect(fcpxml).toContain('lane="-1"');
  });
});

