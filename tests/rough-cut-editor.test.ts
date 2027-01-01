import { describe, it, expect, vi } from 'vitest';
import { RoughCutEditor } from '../src/pipeline/rough-cut-editor';
import { ShotAssembler, SpeechBounds } from '../src/utils/shot-assembler';
import { DirectorSequence } from '../src/schemas/director-sequence';
import { RenderManifest } from '../src/schemas/render-manifest';
import { exportOTIO, exportFCPXML } from '../src/utils/edl-builder';

describe('RoughCutEditor (director edit)', () => {
  const sampleSequence: DirectorSequence = {
    movie_id: 'test_rough_cut_01',
    metadata: {
      title: 'Dinner Table Confession',
      global_style: 'Cinematic Realism',
    },
    characters: [
      { id: 'DAVID', dna_prompt: 'Middle-aged man in dark suit.', sex: 'male', age: 45 },
      { id: 'MILLER', dna_prompt: 'Older gentleman in tweed jacket.', sex: 'male', age: 60 },
      { id: 'CLAIRE', dna_prompt: 'Woman in emerald evening dress.', sex: 'female', age: 38 },
    ],
    locations: [
      { id: 'dining_room', location_prompt: 'Candlelit mahogany dining room.' },
    ],
    props: [
      { id: 'WINE_GLASS', prompt: 'Crystal Bordeaux wine glass.' },
      { id: 'CANDLE_HOLDER', prompt: 'Silver candlestick with flickering taper.' },
    ],
    scenes: [
      {
        scene_id: 'scene_01',
        location_id: 'dining_room',
        synopsis: 'David delivers a tense monologue while Miller reacts at the table.',
        standing_set_id: 'dining_room_set',
        shots: [
          {
            shot_id: 'shot_001',
            beat: 'beat_1_establishing',
            shot_type: 'WS',
            camera_movement: 'slow_dolly_in',
            visual_details: 'Wide establishing shot of the candlelit dining room.',
            target_duration_seconds: 3.0,
            handle_pre_seconds: 1.0,
            handle_post_seconds: 1.0,
            transition_out: 'cut',
          },
          {
            // Consecutive duplicate static WS on same camera -> should be pruned
            shot_id: 'shot_002',
            beat: 'beat_1_establishing',
            shot_type: 'WS',
            camera_movement: 'static',
            visual_details: 'Static wide shot of the dining table.',
            target_duration_seconds: 2.5,
            handle_pre_seconds: 1.0,
            handle_post_seconds: 1.0,
            transition_out: 'cut',
          },
          {
            shot_id: 'shot_004',
            beat: 'beat_2_opening_line',
            shot_type: 'MCU',
            camera_movement: 'static',
            visual_details: 'Claire asks David what happened.',
            dialogue: {
              speaker_id: 'CLAIRE',
              text: 'Tell us what really happened in Vienna, David.',
              emotion: 'tense',
            },
            target_duration_seconds: 4.5,
            handle_pre_seconds: 1.0,
            handle_post_seconds: 1.0,
            transition_out: 'cut',
          },
          {
            // Silent camera transition -> should be pruned
            shot_id: 'shot_009',
            beat: 'beat_2_transition',
            shot_type: 'MS',
            camera_movement: 'pan_right',
            visual_details: 'Camera pans across the table toward David.',
            target_duration_seconds: 2.5,
            handle_pre_seconds: 1.0,
            handle_post_seconds: 1.0,
            transition_out: 'cut',
          },
          {
            // Long 23.5s monologue on V1 spine
            shot_id: 'shot_014',
            beat: 'beat_3_monologue',
            shot_type: 'MCU',
            camera_movement: 'static',
            visual_details: 'David speaks at length about the night of the auction.',
            dialogue: {
              speaker_id: 'DAVID',
              text: 'I arrived at the gallery before midnight. The ledger was already open on the desk, and the seal had been broken hours before I walked through that door.',
              emotion: 'grave',
            },
            target_duration_seconds: 23.5,
            handle_pre_seconds: 1.0,
            handle_post_seconds: 1.0,
            transition_out: 'cut',
          },
          {
            // Silent reaction shot immediately after shot_014 -> should become V2 cutaway over shot_014
            shot_id: 'shot_015',
            beat: 'beat_3_monologue',
            shot_type: 'CU',
            subject: 'MILLER',
            camera_movement: 'static',
            visual_details: 'Miller narrows his eyes in silent reaction as he listens.',
            target_duration_seconds: 3.0,
            handle_pre_seconds: 1.0,
            handle_post_seconds: 1.0,
            transition_out: 'cut',
          },
          {
            // Dialogue shot with multiple trailing prop inserts
            shot_id: 'shot_016',
            beat: 'beat_4_accusation',
            shot_type: 'MCU',
            camera_movement: 'static',
            visual_details: 'Miller replies coldly.',
            dialogue: {
              speaker_id: 'MILLER',
              text: 'You expect us to believe that?',
              emotion: 'skeptical',
            },
            target_duration_seconds: 3.6,
            handle_pre_seconds: 1.0,
            handle_post_seconds: 1.0,
            transition_out: 'cut',
          },
          {
            // Silent reaction after shot_016
            shot_id: 'shot_017',
            beat: 'beat_4_accusation',
            shot_type: 'CU',
            subject: 'CLAIRE',
            dramatic_role: 'reaction',
            camera_movement: 'static',
            visual_details: 'Claire glances nervously between them.',
            target_duration_seconds: 2.5,
            handle_pre_seconds: 1.0,
            handle_post_seconds: 1.0,
            transition_out: 'cut',
          },
          {
            // Prop insert: wine glass -> should become V2 cutaway (rebalanced onto shot_014 monologue)
            shot_id: 'shot_018',
            beat: 'beat_4_accusation',
            shot_type: 'INSERT',
            subject: 'WINE_GLASS',
            camera_movement: 'static',
            visual_details: 'Macro insert of the crystal wine glass trembling slightly on the tablecloth.',
            target_duration_seconds: 2.0,
            handle_pre_seconds: 1.0,
            handle_post_seconds: 1.0,
            transition_out: 'cut',
          },
          {
            // Prop insert: candle -> should become V2 cutaway (rebalanced onto shot_014 monologue)
            shot_id: 'shot_019',
            beat: 'beat_4_accusation',
            shot_type: 'INSERT',
            subject: 'CANDLE_HOLDER',
            camera_movement: 'static',
            visual_details: 'Close-up insert of the flickering candle flame.',
            target_duration_seconds: 2.5,
            handle_pre_seconds: 1.0,
            handle_post_seconds: 1.0,
            transition_out: 'cut',
          },
          {
            // Closing resolution bookend
            shot_id: 'shot_053',
            beat: 'beat_9_resolution',
            shot_type: 'WS',
            camera_movement: 'static',
            visual_details: 'Final wide tableau of the silent dining room.',
            target_duration_seconds: 3.5,
            handle_pre_seconds: 1.0,
            handle_post_seconds: 1.0,
            transition_out: 'fade_to_black',
          },
        ],
      },
    ],
  };

  const sampleManifest: RenderManifest = {
    movie_id: 'test_rough_cut_01',
    scene_id: 'scene_01',
    created_at: new Date().toISOString(),
    shots: [
      { shot_id: 'shot_001', frame_count: 72, camera_name: 'CAM_Master_Wide', beauty_path: 'shots/shot_001/beauty.png', assembled_path: 'shots/shot_001/final_shot.mp4' },
      { shot_id: 'shot_002', frame_count: 60, camera_name: 'CAM_Master_Wide', beauty_path: 'shots/shot_002/beauty.png', assembled_path: 'shots/shot_002/final_shot.mp4' },
      { shot_id: 'shot_004', frame_count: 108, camera_name: 'CAM_MCU_Claire', beauty_path: 'shots/shot_004/beauty.png', assembled_path: 'shots/shot_004/final_shot.mp4', voice_audio_path: 'shots/shot_004/voice_vc.wav' },
      { shot_id: 'shot_009', frame_count: 60, camera_name: 'CAM_Mid_Pan', beauty_path: 'shots/shot_009/beauty.png', assembled_path: 'shots/shot_009/final_shot.mp4' },
      { shot_id: 'shot_014', frame_count: 564, camera_name: 'CAM_MCU_David', beauty_path: 'shots/shot_014/beauty.png', assembled_path: 'shots/shot_014/final_shot.mp4', voice_audio_path: 'shots/shot_014/voice_vc.wav' },
      { shot_id: 'shot_015', frame_count: 72, camera_name: 'CAM_CU_Miller', beauty_path: 'shots/shot_015/beauty.png', assembled_path: 'shots/shot_015/final_shot.mp4' },
      { shot_id: 'shot_016', frame_count: 86, camera_name: 'CAM_MCU_Miller', beauty_path: 'shots/shot_016/beauty.png', assembled_path: 'shots/shot_016/final_shot.mp4', voice_audio_path: 'shots/shot_016/voice_vc.wav' },
      { shot_id: 'shot_017', frame_count: 60, camera_name: 'CAM_CU_Claire', beauty_path: 'shots/shot_017/beauty.png', assembled_path: 'shots/shot_017/final_shot.mp4' },
      { shot_id: 'shot_018', frame_count: 48, camera_name: 'CAM_Insert_Glass', beauty_path: 'shots/shot_018/beauty.png', assembled_path: 'shots/shot_018/final_shot.mp4' },
      { shot_id: 'shot_019', frame_count: 60, camera_name: 'CAM_Insert_Candle', beauty_path: 'shots/shot_019/beauty.png', assembled_path: 'shots/shot_019/final_shot.mp4' },
      { shot_id: 'shot_053', frame_count: 84, camera_name: 'CAM_Master_Wide', beauty_path: 'shots/shot_053/beauty.png', assembled_path: 'shots/shot_053/final_shot.mp4' },
    ],
  };

  it('1. Locks the Dialogue Spine on V1 and classifies reactions/inserts as V2 cutaways while pruning duplicates/transitions', () => {
    const editor = new RoughCutEditor();
    const classified = editor.classifyShots(sampleSequence, sampleManifest);

    // Every single dialogue shot + opening/closing bookend is on the V1 spine
    const spineIds = classified
      .filter(s => s.role === 'spine_dialogue' || s.role === 'spine_bookend' || s.role === 'spine_transition')
      .map(s => s.shot.shot_id);
    expect(spineIds).toEqual(['shot_001', 'shot_004', 'shot_014', 'shot_016', 'shot_053']);

    // Reactions and prop inserts are classified for Track V2
    const reactionIds = classified.filter(s => s.role === 'cutaway_v2' && s.cutawayKind === 'reaction').map(s => s.shot.shot_id);
    const insertIds = classified.filter(s => s.role === 'cutaway_v2' && s.cutawayKind === 'insert').map(s => s.shot.shot_id);
    expect(reactionIds).toEqual(['shot_015', 'shot_017']);
    expect(insertIds).toEqual(['shot_018', 'shot_019']);

    // Duplicate static WS (shot_002) and silent camera transition (shot_009) are pruned
    const droppedIds = classified.filter(s => s.role === 'dropped').map(s => s.shot.shot_id);
    expect(droppedIds).toEqual(['shot_002', 'shot_009']);
  });

  it('2 & 3. Auto-trims silence handles to [t_start - 0.25s, t_end + 0.35s] and schedules V2 cutaways over continuous monologue audio', async () => {
    const mockAssembler = new ShotAssembler();

    const speechBoundsByShot: Record<string, SpeechBounds> = {
      shot_004: {
        speechStartSec: 0.9,
        speechEndSec: 3.7,
        totalDurationSec: 4.8,
        pauses: [{ start: 2.1, end: 2.35 }],
      },
      shot_014: {
        speechStartSec: 0.8,
        speechEndSec: 22.4,
        totalDurationSec: 23.5,
        pauses: [
          { start: 6.2, end: 6.65 },
          { start: 12.8, end: 13.3 },
          { start: 18.0, end: 18.4 },
        ],
      },
      shot_016: {
        speechStartSec: 0.6,
        speechEndSec: 2.9,
        totalDurationSec: 3.6,
        pauses: [],
      },
    };

    const durationsByShot: Record<string, number> = {
      shot_001: 3.0,
      shot_004: 4.8,
      shot_014: 23.5,
      shot_015: 3.0,
      shot_016: 3.6,
      shot_017: 2.5,
      shot_018: 2.0,
      shot_019: 2.5,
      shot_053: 3.5,
    };

    vi.spyOn(mockAssembler, 'detectSpeechBounds').mockImplementation(async (filePath: string) => {
      for (const [shotId, bounds] of Object.entries(speechBoundsByShot)) {
        if (filePath.includes(shotId)) return bounds;
      }
      return null;
    });

    vi.spyOn(mockAssembler, 'probeMediaDuration').mockImplementation(async (filePath: string) => {
      for (const [shotId, dur] of Object.entries(durationsByShot)) {
        if (filePath.includes(shotId)) return dur;
      }
      return null;
    });

    const editor = new RoughCutEditor(mockAssembler);
    const result = await editor.editMovie(sampleSequence, sampleManifest, '/tmp/mock_director_out', {
      preHandleSec: 0.25,
      postHandleSec: 0.35,
      dryRun: true,
    });

    // Verify all 3 dialogue clips remain on V1 spine (zero dialogue lost)
    const spineIds = result.edl.decisions.map(d => d.shot_id);
    expect(spineIds).toEqual(['shot_001', 'shot_004', 'shot_014', 'shot_016', 'shot_053']);

    // Verify auto-trimmed silence handles [t_start - 0.25s, t_end + 0.35s] (quantized to 24fps frame boundaries)
    const quantize24 = (s: number) => Number((Math.round(s * 24) / 24).toFixed(4));
    const d004 = result.edl.decisions.find(d => d.shot_id === 'shot_004')!;
    expect(d004.source_in_s).toBeCloseTo(quantize24(0.9 - 0.25), 3); // 0.65s -> 16/24s
    expect(d004.source_out_s).toBeCloseTo(quantize24(3.7 + 0.35), 3); // 4.05s -> 97/24s

    const d014 = result.edl.decisions.find(d => d.shot_id === 'shot_014')!;
    expect(d014.source_in_s).toBeCloseTo(quantize24(0.8 - 0.25), 3); // 0.55s -> 13/24s
    expect(d014.source_out_s).toBeCloseTo(quantize24(22.4 + 0.35), 3); // 22.75s -> 546/24s

    // Verify shot_015 (Miller reaction) and overflow prop inserts (shot_018/shot_019) are laid OVER shot_014 on V2
    expect(d014.cutaways.length).toBeGreaterThanOrEqual(2);
    const d014CutawayIds = d014.cutaways.map(c => c.shot_id);
    expect(d014CutawayIds).toContain('shot_015');
    expect(d014CutawayIds).toContain('shot_018');

    // Every cutaway on shot_014 is strictly within shot_014's timeline record bounds and respects lip-sync head margin
    for (const c of d014.cutaways) {
      expect(c.offset_s).toBeGreaterThanOrEqual(1.2);
      expect(c.record_in_s).toBeGreaterThanOrEqual(d014.record_in_s + 1.2);
      expect(c.record_out_s).toBeLessThanOrEqual(d014.record_out_s);
      expect(c.source_out_s - c.source_in_s).toBeGreaterThanOrEqual(1.2);
    }

    // Verify shot_016 also receives an L-cut cutaway (shot_017 reaction)
    const d016 = result.edl.decisions.find(d => d.shot_id === 'shot_016')!;
    expect(d016.cutaways.length).toBe(1);
    expect(d016.cutaways[0].shot_id).toBe('shot_017');
    expect(d016.cutaways[0].placement).toBe('l_cut');

    // 4. Verify multi-track OTIO and FCPXML exports contain V2 cutaways
    const otio = JSON.parse(exportOTIO(result.edl));
    const v2Track = otio.tracks.children.find((t: any) => t.name === 'V2 (Cutaways)');
    expect(v2Track).toBeDefined();
    const v2ClipNames = v2Track.children.filter((c: any) => c.OTIO_SCHEMA === 'Clip.2').map((c: any) => c.name);
    expect(v2ClipNames).toContain('shot_015');
    expect(v2ClipNames).toContain('shot_018');

    const fcpxml = exportFCPXML(result.edl);
    expect(fcpxml).toContain('name="shot_015" lane="1"');
    expect(fcpxml).toContain('name="shot_018" lane="1"');
  });

  it('trims repeated trailing dialogue utterances in LTX-2.5 takes (shot_009 profile) while preserving normal multi-sentence takes', async () => {
    const { trimRepeatedSpeechTail } = await import('../src/utils/shot-assembler');

    // shot_009 profile: 21 words spoken completely by 6.87s, followed by a 0.35s pause (6.87..7.22s),
    // and then LTX-2.5 repeats the second sentence from 7.22..10.80s
    const shot009Text =
      "Four-thirty. While I was still in my downtown office. As I told your sergeant, Lieutenant, I didn't arrive here until nine-thirty.";
    const shot009Bounds = {
      speechStartSec: 0.0,
      speechEndSec: 10.8,
      totalDurationSec: 11.04,
      pauses: [
        { start: 0.65, end: 0.98 },
        { start: 4.58, end: 5.0 },
        { start: 6.87, end: 7.22 },
        { start: 8.9, end: 9.19 },
      ],
    };

    const trimmed009 = trimRepeatedSpeechTail(shot009Bounds, shot009Text);
    expect(trimmed009.speechEndSec).toBeCloseTo(6.87, 2);
    expect(trimmed009.pauses?.length).toBe(2);

    // Normal 3-sentence take (shot_026 profile: 30 words over 13.40s, wpsFull = 2.48 >= 2.35) must NOT be truncated
    const shot026Text =
      'A single grain of disturbed sediment turns a priceless vintage into bitter sludge. Look at that decanter—brilliantly clear ruby-garnet. Even in my grief at ten o-clock, my hand never wavered.';
    const shot026Bounds = {
      speechStartSec: 0.0,
      speechEndSec: 13.4,
      totalDurationSec: 14.04,
      pauses: [
        { start: 4.38, end: 5.09 },
        { start: 10.05, end: 10.66 },
      ],
    };

    const trimmed026 = trimRepeatedSpeechTail(shot026Bounds, shot026Text);
    expect(trimmed026.speechEndSec).toBeCloseTo(13.4, 2);

    // 3-clause 15-word take with 2 mid-sentence pauses (shot_004 profile) must NOT be cut at the final pause
    const shot004Text =
      "Liver temperature and rigor mortis put Arthur's fall down those cellar stairs right at four-thirty this afternoon.";
    const shot004Bounds = {
      speechStartSec: 0.0,
      speechEndSec: 10.02,
      totalDurationSec: 10.02,
      pauses: [
        { start: 2.491, end: 3.813 },
        { start: 6.294, end: 6.84 },
      ],
    };

    const trimmed004 = trimRepeatedSpeechTail(shot004Bounds, shot004Text);
    expect(trimmed004.speechEndSec).toBeCloseTo(10.02, 2);
  });

  it('enforces Beat 1 insert suppression, posture-shift bridge promotion, speaker self-cutaway prevention, early pivot reaction, flush tail J-cuts, and closing silent realization hold', async () => {
    const fs = await import('fs');
    const os = await import('os');
    const path = await import('path');

    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'rough-cut-gotcha-'));
    try {
      // Create a mock unstyled mannequin shot_003 where styled_base.png is byte-identical to beauty.png
      const shot003Dir = path.join(tmpDir, 'shots', 'shot_003');
      fs.mkdirSync(shot003Dir, { recursive: true });
      const rawMannequinBytes = Buffer.from('RAW_GREEN_MANNEQUIN_PNG_BYTES');
      fs.writeFileSync(path.join(shot003Dir, 'beauty.png'), rawMannequinBytes);
      fs.writeFileSync(path.join(shot003Dir, 'styled_base.png'), rawMannequinBytes);

      const gotchaSequence: DirectorSequence = {
        movie_id: 'test_gotcha_finale',
        metadata: {
          title: 'The Alibi Trap',
          global_style: 'Neo-noir mystery',
        },
        characters: [
          { id: 'DETECTIVE', dna_prompt: 'Detective in trench coat.', sex: 'male', age: 50 },
          { id: 'SUSPECT', dna_prompt: 'Wealthy suspect in silk robe.', sex: 'male', age: 55 },
        ],
        locations: [{ id: 'study', location_prompt: 'Mahogany study.' }],
        props: [{ id: 'DECANTER', prompt: 'Crystal decanter.' }],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'study',
            synopsis: 'The detective dismantles the suspect alibi.',
            world_states: [
              {
                beat_id: 'beat_1_setup',
                actor_Zones: { DETECTIVE: 'door_zone', SUSPECT: 'chair_zone' },
                props_held: { SUSPECT: ['DECANTER'] },
              },
              {
                beat_id: 'beat_2_invade',
                actor_Zones: { DETECTIVE: 'desk_zone', SUSPECT: 'desk_zone' },
                props_held: { SUSPECT: ['DECANTER'] },
              },
              {
                beat_id: 'beat_3_pivot',
                actor_Zones: { DETECTIVE: 'door_zone', SUSPECT: 'desk_zone' },
              },
              {
                beat_id: 'beat_4_climax',
                actor_Zones: { DETECTIVE: 'desk_zone', SUSPECT: 'desk_zone' },
              },
            ],
            shots: [
              {
                shot_id: 'shot_001',
                beat: 'beat_1_setup',
                shot_type: 'WS',
                subject: 'DETECTIVE, SUSPECT',
                dramatic_role: 'setup',
                camera_movement: 'static',
                visual_details: 'Wide master shot of the study.',
                posture_constraints: { DETECTIVE: 'standing', SUSPECT: 'sitting' },
                target_duration_seconds: 4.0,
                handle_pre_seconds: 0.0,
                handle_post_seconds: 0.0,
                transition_out: 'cut',
              },
              {
                shot_id: 'shot_002',
                beat: 'beat_1_setup',
                shot_type: 'MCU',
                subject: 'SUSPECT',
                dramatic_role: 'escalation',
                camera_movement: 'static',
                visual_details: 'Suspect explains his alibi calmly.',
                posture_constraints: { SUSPECT: 'sitting' },
                dialogue: {
                  speaker_id: 'SUSPECT',
                  text: 'I was across town until ten o-clock, Detective, and I never touched the safe.',
                  emotion: 'smug',
                },
                target_duration_seconds: 8.0,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                transition_out: 'cut',
              },
              {
                // Unstyled mannequin shot -> must be quarantined & dropped
                shot_id: 'shot_003',
                beat: 'beat_1_setup',
                shot_type: 'INSERT',
                subject: 'DECANTER',
                dramatic_role: 'accent',
                camera_movement: 'static',
                visual_details: 'Insert of the decanter.',
                target_duration_seconds: 2.0,
                handle_pre_seconds: 0.0,
                handle_post_seconds: 0.0,
                transition_out: 'cut',
              },
              {
                // Styled prop insert in Beat 1 (early setup beat before posture shift) -> must be suppressed
                shot_id: 'shot_004',
                beat: 'beat_1_setup',
                shot_type: 'INSERT',
                subject: 'DECANTER',
                dramatic_role: 'accent',
                camera_movement: 'static',
                visual_details: 'Macro insert of the decanter stopper.',
                target_duration_seconds: 2.0,
                handle_pre_seconds: 0.0,
                handle_post_seconds: 0.0,
                transition_out: 'cut',
              },
              {
                // Silent transition shot in beat_2_invade where SUSPECT shifts sitting -> standing
                shot_id: 'shot_005',
                beat: 'beat_2_invade',
                shot_type: 'WS',
                subject: 'DETECTIVE, SUSPECT',
                dramatic_role: 'transition',
                camera_movement: 'pan_right',
                visual_details: 'Suspect rises from his chair and crosses to the desk.',
                posture_constraints: { DETECTIVE: 'standing', SUSPECT: 'standing' },
                target_duration_seconds: 3.5,
                handle_pre_seconds: 0.0,
                handle_post_seconds: 0.0,
                transition_out: 'cut',
              },
              {
                // Pivot line ("Just one more thing...")
                shot_id: 'shot_006',
                beat: 'beat_3_pivot',
                shot_type: 'MCU',
                subject: 'DETECTIVE',
                dramatic_role: 'pivot',
                camera_movement: 'static',
                visual_details: 'Detective pauses at the doorway and turns back.',
                dialogue: {
                  speaker_id: 'DETECTIVE',
                  text: 'Oh, just one more thing, sir. It has been bothering me all evening.',
                  emotion: 'polite',
                },
                target_duration_seconds: 5.5,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                transition_out: 'cut',
              },
              {
                // Reaction to pivot line -> should cut in early (~1.25s) on shot_006
                shot_id: 'shot_007',
                beat: 'beat_3_pivot',
                shot_type: 'CU',
                subject: 'SUSPECT',
                dramatic_role: 'reaction',
                reaction_stakes: 'stakes=8 (contradicts_prior_claim)',
                camera_movement: 'static',
                visual_details: 'Suspect freezes, his smug smile vanishing.',
                target_duration_seconds: 2.5,
                handle_pre_seconds: 0.0,
                handle_post_seconds: 0.0,
                transition_out: 'cut',
              },
              {
                // Climax final dialogue in a tight 2S
                shot_id: 'shot_008',
                beat: 'beat_4_climax',
                shot_type: '2S',
                subject: 'DETECTIVE, SUSPECT',
                dramatic_role: 'climax',
                camera_movement: 'static',
                visual_details: 'Nose-to-nose profile two-shot as the detective delivers the trap.',
                dialogue: {
                  speaker_id: 'DETECTIVE',
                  text: 'That clock stopped at four-thirty when you pulled the trigger.',
                  emotion: 'quietly_grave',
                },
                target_duration_seconds: 6.0,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                transition_out: 'cut',
              },
              {
                // Reaction cutaway of DETECTIVE (same as speaker of shot_008) -> must NOT cut over shot_008
                shot_id: 'shot_009',
                beat: 'beat_4_climax',
                shot_type: 'MCU',
                subject: 'DETECTIVE',
                dramatic_role: 'reaction',
                camera_movement: 'static',
                visual_details: 'Detective standing alone looking down.',
                target_duration_seconds: 2.5,
                handle_pre_seconds: 0.0,
                handle_post_seconds: 0.0,
                transition_out: 'cut',
              },
              {
                // High-stakes reaction of SUSPECT -> should be promoted to closing silent realization hold on V1
                shot_id: 'shot_010',
                beat: 'beat_4_climax',
                shot_type: 'CU',
                subject: 'SUSPECT',
                dramatic_role: 'reaction',
                director_priority: 'must',
                reaction_stakes: 'stakes=10 (listener_implicated, climax)',
                camera_movement: 'static',
                visual_details: 'Tight choker close-up of Suspect staring in silent defeat.',
                target_duration_seconds: 3.0,
                handle_pre_seconds: 0.0,
                handle_post_seconds: 0.0,
                transition_out: 'cut',
              },
            ],
          },
        ],
      };

      const gotchaManifest: RenderManifest = {
        movie_id: 'test_gotcha_finale',
        scene_id: 'scene_01',
        created_at: new Date().toISOString(),
        shots: gotchaSequence.scenes[0].shots.map((s) => ({
          shot_id: s.shot_id,
          frame_count: Math.round(s.target_duration_seconds * 24),
          camera_name: `CAM_${s.shot_id}`,
          beauty_path: `shots/${s.shot_id}/beauty.png`,
          assembled_path: `shots/${s.shot_id}/final_shot.mp4`,
        })),
      };

      const mockAssembler = new ShotAssembler();
      vi.spyOn(mockAssembler, 'detectSpeechBounds').mockResolvedValue(null);
      vi.spyOn(mockAssembler, 'probeMediaDuration').mockImplementation(async (filePath: string) => {
        const match = gotchaSequence.scenes[0].shots.find((s) => filePath.includes(s.shot_id));
        return match ? match.target_duration_seconds : null;
      });

      const editor = new RoughCutEditor(mockAssembler);
      const result = await editor.editMovie(gotchaSequence, gotchaManifest, tmpDir, {
        dryRun: true,
        keepTransitions: false,
      });

      // 1. Unstyled mannequin shot_003 and Beat 1 prop insert shot_004 are both dropped
      const droppedIds = result.summary.shots.filter((s) => s.role === 'dropped').map((s) => s.shot_id);
      expect(droppedIds).toContain('shot_003');
      expect(droppedIds).toContain('shot_004');

      // 2. Posture-shift transition shot_005 is promoted to V1 spine_transition even with keepTransitions=false
      const spineIds = result.edl.decisions.map((d) => d.shot_id);
      expect(spineIds).toContain('shot_005');

      // 3. Pivot reaction shot_007 on shot_006 cuts in early at 1.25s
      const d006 = result.edl.decisions.find((d) => d.shot_id === 'shot_006')!;
      expect(d006.cutaways).toHaveLength(1);
      expect(d006.cutaways[0].shot_id).toBe('shot_007');
      expect(d006.cutaways[0].offset_s).toBeCloseTo(1.25, 2);

      // 4. Speaker self-cutaway shot_009 (DETECTIVE) is NOT placed over shot_008 (spoken by DETECTIVE)
      const d008 = result.edl.decisions.find((d) => d.shot_id === 'shot_008')!;
      expect(d008.cutaways.map((c) => c.shot_id)).not.toContain('shot_009');

      // 5. High-stakes listener reaction shot_010 is promoted to a 3.5s closing silent realization hold on V1
      const lastDecision = result.edl.decisions[result.edl.decisions.length - 1];
      expect(lastDecision.shot_id).toBe('shot_010');
      expect(lastDecision.source_out_s - lastDecision.source_in_s).toBeCloseTo(3.5, 2);
      expect(lastDecision.transition_out).toBe('fade_to_black');
    } finally {
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('prevents same-subject axial jump cuts, keeps dialogue intact before spine_transition bridges, promotes cross-zone beat_transition bridges, and snaps tail J-cuts to pre-punchline pauses', async () => {
    const sequence: DirectorSequence = {
      movie_id: 'test_pacing_polish',
      metadata: {
        title: 'The Bitter Dregs Polish',
        global_style: 'Cinematic',
      },
      characters: [
        { id: 'MILLER', dna_prompt: 'Detective.', sex: 'male', age: 55 },
        { id: 'JULIAN', dna_prompt: 'Collector.', sex: 'male', age: 48 },
      ],
      locations: [{ id: 'dining', location_prompt: 'Dining room.' }],
      props: [{ id: 'DECANTER', prompt: 'Crystal decanter.' }],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'dining',
          synopsis: 'Pacing and continuity polish test.',
          world_states: [
            {
              beat_id: 'beat_1_table',
              actor_Zones: { JULIAN: 'head_seat_zone', MILLER: 'sideboard_zone' },
              props_held: {},
            },
            {
              beat_id: 'beat_2_departure',
              actor_Zones: { JULIAN: 'sideboard_zone', MILLER: 'archway_zone' },
              props_held: {},
            },
            {
              beat_id: 'beat_3_return',
              actor_Zones: { JULIAN: 'sideboard_zone', MILLER: 'sideboard_zone' },
              props_held: {},
            },
          ],
          shots: [
            {
              // Monologue by JULIAN (8.2s) followed by a MILLER CU reaction (shot_011) and then a MILLER MCU spine shot (shot_013)
              shot_id: 'shot_010',
              beat: 'beat_1_table',
              shot_type: 'MCU',
              subject: 'JULIAN',
              camera_movement: 'static',
              visual_details: 'Julian speaks at the dining table.',
              dialogue: {
                speaker_id: 'JULIAN',
                text: 'When I arrived at nine-thirty and found him on the cellar stairs, I poured a glass to steady my nerves.',
                emotion: 'calm',
              },
              target_duration_seconds: 8.2,
              handle_pre_seconds: 0.25,
              handle_post_seconds: 0.35,
              transition_out: 'cut',
            },
            {
              // Reaction CU of MILLER -> should NOT be placed flush at the tail of shot_010 because shot_013 is also MILLER
              shot_id: 'shot_011',
              beat: 'beat_1_table',
              shot_type: 'CU',
              subject: 'MILLER',
              dramatic_role: 'reaction',
              camera_movement: 'static',
              visual_details: 'Miller looks up thoughtfully.',
              target_duration_seconds: 2.5,
              handle_pre_seconds: 0,
              handle_post_seconds: 0,
              transition_out: 'cut',
            },
            {
              // Next spine shot is MILLER MCU -> cutting directly from MILLER CU (shot_011) to MILLER MCU (shot_013) would be an axial jump cut
              shot_id: 'shot_013',
              beat: 'beat_1_table',
              shot_type: 'MCU',
              subject: 'MILLER',
              camera_movement: 'static',
              visual_details: 'Miller speaks while holding his notepad.',
              dialogue: {
                speaker_id: 'MILLER',
                text: 'Nine-thirty. Right. And the bottle was in your trunk?',
                emotion: 'humble',
              },
              target_duration_seconds: 5.5,
              handle_pre_seconds: 0.25,
              handle_post_seconds: 0.35,
              transition_out: 'cut',
            },
            {
              // Long pivot monologue before a cross-zone beat_transition bridge
              shot_id: 'shot_028',
              beat: 'beat_2_departure',
              shot_type: 'MCU',
              subject: 'MILLER',
              dramatic_role: 'pivot',
              camera_movement: 'static',
              visual_details: 'Miller pauses at the archway.',
              dialogue: {
                speaker_id: 'MILLER',
                text: 'Oh, just one more thing, Mr. Vance. It is that sixty-minute drive in your car trunk that is giving me a headache.',
                emotion: 'insistent',
              },
              target_duration_seconds: 8.0,
              handle_pre_seconds: 0.25,
              handle_post_seconds: 0.35,
              transition_out: 'cut',
            },
            {
              // Silent cross-zone beat_transition bridge (MILLER moves from archway_zone -> sideboard_zone in beat_3_return)
              shot_id: 'shot_030',
              beat: 'beat_2_departure',
              end_beat: 'beat_3_return',
              shot_type: 'MS',
              subject: 'MILLER',
              dramatic_role: 'beat_transition',
              camera_movement: 'tracking',
              visual_details: 'Miller crosses from the archway back to the sideboard.',
              target_duration_seconds: 3.0,
              handle_pre_seconds: 0.2,
              handle_post_seconds: 0.2,
              transition_out: 'cut',
            },
            {
              // Long scientific question monologue with a pre-punchline pause at 11.10s..11.45s
              shot_id: 'shot_033',
              beat: 'beat_3_return',
              shot_type: 'MCU',
              subject: 'MILLER',
              dramatic_role: 'pivot',
              camera_movement: 'static',
              visual_details: 'Isolated MCU of Miller with empty hands.',
              dialogue: {
                speaker_id: 'MILLER',
                text: 'See, fine phenolic and tartrate sediment in a forty-year-old Bordeaux settles by gravity at only three to four centimeters an hour. You drove through potholes for an hour until nine-thirty, and poured this at ten... so how come this wine is not mud?',
                emotion: 'sharp',
              },
              target_duration_seconds: 14.2,
              handle_pre_seconds: 0.25,
              handle_post_seconds: 0.35,
              transition_out: 'cut',
            },
            {
              // Tail reaction of JULIAN -> should snap J-cut to the 11.10s..11.45s pause before "...so how come this wine is not mud?"
              shot_id: 'shot_034',
              beat: 'beat_3_return',
              shot_type: 'CU',
              subject: 'JULIAN',
              dramatic_role: 'reaction',
              reaction_stakes: 'stakes=9 (contradicts_prior_claim)',
              camera_movement: 'static',
              visual_details: 'Julian jaw clenches as the question lands.',
              target_duration_seconds: 2.5,
              handle_pre_seconds: 0,
              handle_post_seconds: 0,
              transition_out: 'cut',
            },
            {
              shot_id: 'shot_035',
              beat: 'beat_3_return',
              shot_type: 'MCU',
              subject: 'JULIAN',
              camera_movement: 'static',
              visual_details: 'Julian stammers a defensive reply.',
              dialogue: {
                speaker_id: 'JULIAN',
                text: 'I used a silver decanting cradle, Lieutenant!',
                emotion: 'defensive',
              },
              target_duration_seconds: 4.5,
              handle_pre_seconds: 0.25,
              handle_post_seconds: 0.35,
              transition_out: 'cut',
            },
          ],
        },
      ],
    };

    const manifest: RenderManifest = {
      movie_id: 'test_pacing_polish',
      scene_id: 'scene_01',
      created_at: new Date().toISOString(),
      shots: sequence.scenes[0].shots.map((s) => ({
        shot_id: s.shot_id,
        frame_count: Math.round(s.target_duration_seconds * 24),
        camera_name: `CAM_${s.shot_id}`,
        beauty_path: `shots/${s.shot_id}/beauty.png`,
        assembled_path: `shots/${s.shot_id}/final_shot.mp4`,
      })),
    };

    const mockAssembler = new ShotAssembler();
    vi.spyOn(mockAssembler, 'detectSpeechBounds').mockImplementation(async (filePath: string) => {
      if (filePath.includes('shot_010')) {
        return { speechStartSec: 0.25, speechEndSec: 7.85, totalDurationSec: 8.2, pauses: [{ start: 3.8, end: 4.1 }] };
      }
      if (filePath.includes('shot_028')) {
        return { speechStartSec: 0.25, speechEndSec: 7.65, totalDurationSec: 8.0, pauses: [] };
      }
      if (filePath.includes('shot_033')) {
        return {
          speechStartSec: 0.1,
          speechEndSec: 13.85,
          totalDurationSec: 14.2,
          pauses: [
            { start: 5.5, end: 5.9 },
            { start: 11.1, end: 11.45 },
          ],
        };
      }
      return null;
    });
    vi.spyOn(mockAssembler, 'probeMediaDuration').mockImplementation(async (filePath: string) => {
      const match = sequence.scenes[0].shots.find((s) => filePath.includes(s.shot_id));
      return match ? match.target_duration_seconds : null;
    });

    const editor = new RoughCutEditor(mockAssembler);
    const result = await editor.editMovie(sequence, manifest, '/tmp/mock_polish_out', {
      dryRun: true,
      keepTransitions: false,
    });

    // 1. Same-subject axial jump cut avoided: shot_011 (MILLER CU) ends at least 1.5s before shot_010 (JULIAN MCU) cuts to shot_013 (MILLER MCU)
    const d010 = result.edl.decisions.find((d) => d.shot_id === 'shot_010')!;
    expect(d010.cutaways).toHaveLength(1);
    expect(d010.cutaways[0].shot_id).toBe('shot_011');
    expect(d010.cutaways[0].placement).toBe('cutaway');
    expect(d010.record_out_s - d010.cutaways[0].record_out_s).toBeGreaterThanOrEqual(1.5);

    // 2. Cross-zone beat_transition shot_030 is promoted to spine_transition without stealing dialogue audio from shot_028
    const d030 = result.edl.decisions.find((d) => d.shot_id === 'shot_030')!;
    expect(d030).toBeDefined();
    expect(d030.audio_tracks.filter((t) => t.type === 'dialogue')).toHaveLength(0);

    // 3. Preceding dialogue shot_028 preserves its full spoken duration (no L-cut onto silent spine_transition)
    const d028 = result.edl.decisions.find((d) => d.shot_id === 'shot_028')!;
    expect(d028.source_out_s).toBeCloseTo(8.0, 2);

    // 4. Tail reaction shot_034 on question-ending shot_033 snaps J-cut to the 11.10..11.45s pre-punchline pause
    const d033 = result.edl.decisions.find((d) => d.shot_id === 'shot_033')!;
    const c034 = d033.cutaways.find((c) => c.shot_id === 'shot_034')!;
    expect(c034).toBeDefined();
    expect(c034.offset_s).toBeGreaterThanOrEqual(11.0);
    expect(c034.offset_s).toBeLessThanOrEqual(11.6);
    expect(c034.record_out_s).toBeCloseTo(d033.record_out_s, 3);

    // 5. When shot_030 has a >90° camera flip between metadata.json and metadata_end.json on disk,
    // it is dropped (preventing flf2v cross-fades) and a listener reaction on shot_028 bridges flush to the tail (L-cut) before shot_033
    const fs = await import('fs');
    const os = await import('os');
    const path = await import('path');
    const tmpFlipDir = fs.mkdtempSync(path.join(os.tmpdir(), 'rough-cut-flip-'));
    try {
      const shot030Dir = path.join(tmpFlipDir, 'shots', 'shot_030');
      fs.mkdirSync(shot030Dir, { recursive: true });
      fs.writeFileSync(
        path.join(shot030Dir, 'metadata.json'),
        JSON.stringify({ camera: { rotation_euler_rad: [1.47, 0, -1.88] } }),
      );
      fs.writeFileSync(
        path.join(shot030Dir, 'metadata_end.json'),
        JSON.stringify({ camera: { rotation_euler_rad: [1.47, 0, 1.18] } }),
      );

      const seqWithPivotReaction: DirectorSequence = JSON.parse(JSON.stringify(sequence));
      seqWithPivotReaction.scenes[0].shots.splice(4, 0, {
        shot_id: 'shot_029',
        beat: 'beat_2_departure',
        shot_type: 'CU',
        subject: 'JULIAN',
        dramatic_role: 'reaction',
        reaction_stakes: 'stakes=9',
        camera_movement: 'static',
        visual_details: 'Julian stiffens in reaction.',
        target_duration_seconds: 2.5,
        handle_pre_seconds: 0,
        handle_post_seconds: 0,
        transition_out: 'cut',
      });

      const resFlip = await editor.editMovie(seqWithPivotReaction, manifest, tmpFlipDir, {
        dryRun: true,
        keepTransitions: false,
      });

      expect(resFlip.edl.decisions.find((d) => d.shot_id === 'shot_030')).toBeUndefined();
      const d028Flip = resFlip.edl.decisions.find((d) => d.shot_id === 'shot_028')!;
      expect(d028Flip.cutaways).toHaveLength(1);
      expect(d028Flip.cutaways[0].shot_id).toBe('shot_029');
      expect(d028Flip.cutaways[0].placement).toBe('j_cut');
      expect(d028Flip.cutaways[0].record_out_s).toBeCloseTo(d028Flip.record_out_s, 3);
    } finally {
      fs.rmSync(tmpFlipDir, { recursive: true, force: true });
    }
  });

  it('cuts repeated/hallucinated trailing speech at exact Whisper word-timestamp boundary and anchors V2 prop inserts to trigger nouns', async () => {
    const { trimRepeatedSpeechTail } = await import('../src/utils/shot-assembler');
    const { resolveTriggerWordOffsetSec } = await import('../src/pipeline/rough-cut-editor');

    // 1. Whisper word-timestamp tail trimming on LTX-2.5 repeated speech
    const bounds = {
      speechStartSec: 0.2,
      speechEndSec: 8.9,
      totalDurationSec: 9.2,
      pauses: [{ start: 4.1, end: 4.3 }],
    };
    const whisperWords = [
      { word: 'Look', start: 0.25, end: 0.5 },
      { word: 'at', start: 0.52, end: 0.65 },
      { word: 'that', start: 0.68, end: 0.9 },
      { word: 'decanter', start: 0.95, end: 1.55 },
      { word: 'right', start: 1.6, end: 1.9 },
      { word: 'now.', start: 1.95, end: 2.4 },
      // Hallucinated repeat at 5.2s
      { word: 'right', start: 5.2, end: 5.5 },
      { word: 'now.', start: 5.55, end: 6.1 },
    ];
    const trimmed = trimRepeatedSpeechTail(bounds, 'Look at that decanter right now.', whisperWords);
    expect(trimmed.speechEndSec).toBeCloseTo(2.48, 2);

    // 1b. Non-Whisper fallback must NOT chop 1-pause medium-length lines (e.g. shot_043) in half at a mid-sentence comma pause
    const shot043Bounds = {
      speechStartSec: 0.0,
      speechEndSec: 7.024,
      totalDurationSec: 7.024,
      pauses: [{ start: 3.638, end: 3.914 }],
    };
    const shot043Trimmed = trimRepeatedSpeechTail(
      shot043Bounds,
      'You stood this bottle up at three-thirty so it could settle for dinner...',
      null
    );
    expect(shot043Trimmed.speechEndSec).toBeCloseTo(7.024, 2);

    // 2. Trigger-word cutaway anchoring (both Whisper word timestamps and word-index interpolation)
    const cutawayShot: any = {
      shot_id: 'shot_013',
      shot_type: 'INSERT',
      subject: 'PROP_DECANTER',
      visual_details: 'Macro close-up of the crystal decanter on the mahogany sideboard.',
      target_duration_seconds: 2.0,
    };
    const hostWithWhisper: any = {
      classified: {
        shot: {
          shot_id: 'shot_012',
          dialogue: {
            speaker_id: 'JULIAN',
            text: 'A single grain turns a vintage into sludge, yet look at that decanter gleaming on the sideboard.',
          },
        },
      },
      sourceInSec: 0.2,
      trimmedDurationSec: 9.5,
      speechBounds: {
        speechStartSec: 0.4,
        speechEndSec: 9.1,
        totalDurationSec: 9.8,
        whisperWords: [
          { word: 'A', start: 0.4, end: 0.5 },
          { word: 'decanter', start: 5.65, end: 6.2 },
        ],
      },
    };
    const offsetWithWhisper = resolveTriggerWordOffsetSec(cutawayShot, hostWithWhisper);
    // 5.65 - 0.2 (sourceInSec) - 0.15 (lead) = 5.30s
    expect(offsetWithWhisper).toBeCloseTo(5.3, 2);

    const hostFallback: any = {
      ...hostWithWhisper,
      speechBounds: {
        speechStartSec: 0.4,
        speechEndSec: 8.4,
        totalDurationSec: 9.0,
      },
    };
    const offsetFallback = resolveTriggerWordOffsetSec(cutawayShot, hostFallback);
    expect(offsetFallback).not.toBeNull();
    expect(offsetFallback!).toBeGreaterThan(4.5);
    expect(offsetFallback!).toBeLessThan(7.5);
  });

  it('prevents cutting away to a silent face shot (CU or ECU) of the same character who is speaking or on-screen on V1', async () => {
    const fs = await import('fs');
    const os = await import('os');
    const path = await import('path');

    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'rough-cut-self-cutaway-'));
    try {
      // Simulate shot_033 metadata where CAM_ECU_DANA frames DANA's full face (facing_camera: true, box_2d: [0,0,1,1])
      const shot033Dir = path.join(tmpDir, 'shots', 'shot_033');
      fs.mkdirSync(shot033Dir, { recursive: true });
      fs.writeFileSync(
        path.join(shot033Dir, 'metadata.json'),
        JSON.stringify({
          shot_id: 'shot_033',
          camera: { name: 'CAM_ECU_DANA', focal_length_mm: 100 },
          characters_in_frame: [
            {
              character_id: 'DANA',
              facing_camera: true,
              box_2d: [0.0, 0.0, 1.0, 1.0],
            },
          ],
        }),
      );

      const monologueSeq: DirectorSequence = {
        movie_id: 'test_monologue_self_cutaway',
        metadata: {
          title: 'Second Bell',
          global_style: 'Thriller',
        },
        characters: [
          { id: 'DANA', dna_prompt: 'Negotiator in blazer and headset.', sex: 'female', age: 38 },
          { id: 'VANCE', dna_prompt: 'Unseen caller on speakerphone.', sex: 'male', age: 45 },
        ],
        locations: [{ id: 'listening_post', location_prompt: 'Listening post.' }],
        props: [{ id: 'WAVEFORM_MONITOR', prompt: 'Oscilloscope monitor.' }],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'listening_post',
            synopsis: 'Dana tracks Vance across town.',
            shots: [
              {
                shot_id: 'shot_002',
                beat: 'beat_1_setup',
                shot_type: 'WS',
                subject: 'DANA',
                dramatic_role: 'master',
                camera_movement: 'static',
                visual_details: 'Wide master shot of Dana at the console.',
                target_duration_seconds: 4.0,
                handle_pre_seconds: 0.2,
                handle_post_seconds: 0.2,
                transition_out: 'cut',
              },
              {
                shot_id: 'shot_017',
                beat: 'beat_2_vector',
                shot_type: 'CU',
                subject: 'DANA',
                dramatic_role: 'reaction',
                camera_movement: 'static',
                visual_details: 'Close-up on Dana seated at the console as Vance speaks through the speakerphone.',
                dialogue: {
                  speaker_id: 'VANCE',
                  text: "Tide's coming in, Dana. Where's my wire confirmation?",
                  emotion: 'evasive',
                },
                target_duration_seconds: 8.5,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                transition_out: 'cut',
              },
              {
                // Silent CU of DANA at the corkboard -> must NOT be overlaid as a cutaway on shot_017 (which also shows DANA)
                shot_id: 'shot_020',
                beat: 'beat_2_vector',
                shot_type: 'CU',
                subject: 'DANA',
                dramatic_role: 'accent',
                director_priority: 'must',
                camera_movement: 'static',
                visual_details: 'Eye-level profile close-up on DANA standing at the corkboard listening.',
                target_duration_seconds: 4.0,
                handle_pre_seconds: 0.2,
                handle_post_seconds: 0.2,
                transition_out: 'cut',
              },
              {
                // Silent ECU of DANA's eyes/face -> must NOT be classified as a prop insert or overlaid over shot_034 where DANA speaks
                shot_id: 'shot_033',
                beat: 'beat_4_strike',
                shot_type: 'ECU',
                subject: 'DANA',
                dramatic_role: 'accent',
                director_priority: 'must',
                camera_movement: 'static',
                visual_details: "Extreme close-up on DANA's intense eyes reflected in the monitor.",
                target_duration_seconds: 3.5,
                handle_pre_seconds: 0,
                handle_post_seconds: 0,
                transition_out: 'cut',
              },
              {
                // DANA speaking at the window (2:14 in movie)
                shot_id: 'shot_034',
                beat: 'beat_4_strike',
                shot_type: 'CU',
                subject: 'DANA',
                dramatic_role: 'climax',
                director_priority: 'must',
                camera_movement: 'static',
                visual_details: 'Low angle profile close-up on DANA speaking at the north window.',
                dialogue: {
                  speaker_id: 'DANA',
                  text: 'Sound travels at three hundred and forty meters per second, Vance, and my network meter locks your latency at thirty milliseconds.',
                  emotion: 'commanding',
                },
                target_duration_seconds: 10.5,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                transition_out: 'cut',
              },
              {
                // True prop INSERT on WAVEFORM_MONITOR -> SHOULD still be allowed as a V2 cutaway over shot_034
                shot_id: 'shot_035_insert',
                beat: 'beat_4_strike',
                shot_type: 'INSERT',
                subject: 'WAVEFORM_MONITOR',
                dramatic_role: 'accent',
                director_priority: 'must',
                camera_movement: 'static',
                visual_details: 'Macro insert of the oscilloscope monitor showing 030ms latency.',
                target_duration_seconds: 2.5,
                handle_pre_seconds: 0,
                handle_post_seconds: 0,
                transition_out: 'cut',
              },
            ],
          },
        ],
      };

      const manifest: RenderManifest = {
        movie_id: 'test_monologue_self_cutaway',
        scene_id: 'scene_01',
        created_at: new Date().toISOString(),
        shots: monologueSeq.scenes[0].shots.map((s) => ({
          shot_id: s.shot_id,
          frame_count: Math.round(s.target_duration_seconds * 24),
          camera_name: s.shot_type === 'INSERT' ? `CAM_INSERT_${s.subject}` : `CAM_${s.shot_type}_DANA`,
          beauty_path: `shots/${s.shot_id}/beauty.png`,
          assembled_path: `shots/${s.shot_id}/final_shot.mp4`,
        })),
      };

      const mockAssembler = new ShotAssembler();
      vi.spyOn(mockAssembler, 'detectSpeechBounds').mockResolvedValue(null);
      vi.spyOn(mockAssembler, 'probeMediaDuration').mockImplementation(async (filePath: string) => {
        const match = monologueSeq.scenes[0].shots.find((s) => filePath.includes(s.shot_id));
        return match ? match.target_duration_seconds : null;
      });

      const editor = new RoughCutEditor(mockAssembler);
      const result = await editor.editMovie(monologueSeq, manifest, tmpDir, {
        dryRun: true,
      });

      const d017 = result.edl.decisions.find((d) => d.shot_id === 'shot_017')!;
      expect(d017.cutaways.map((c) => c.shot_id)).not.toContain('shot_020');

      const d034 = result.edl.decisions.find((d) => d.shot_id === 'shot_034')!;
      expect(d034.cutaways.map((c) => c.shot_id)).not.toContain('shot_033');
      expect(d034.cutaways.map((c) => c.shot_id)).toContain('shot_035_insert');
    } finally {
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('rebalances a cutaway onto the tail of the first shot in consecutive same-speaker dialogue spine pairs (shot_007 -> shot_008)', async () => {
    const fs = await import('fs');
    const os = await import('os');
    const path = await import('path');
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'shots-same-speaker-bridge-'));
    try {
      const seq: DirectorSequence = {
        metadata: {
          title: 'Same Speaker Bridge Test',
          aspect_ratio: '16:9',
          global_style: 'noir',
          total_duration_seconds: 22,
          video_type: 'movie',
        },
        characters: [
          { id: 'JULIAN', dna_prompt: 'Julian', sex: 'male', age: '40s', voice_ref_wav: '', reference_images: [] },
          { id: 'VANCE', dna_prompt: 'Vance', sex: 'male', age: '50s', voice_ref_wav: '', reference_images: [] },
        ],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'house_kitchen',
            situational_setup: 'Kitchen',
            shots: [
              {
                shot_id: 'shot_007',
                beat: 'part1_sympathy_trap',
                shot_type: 'MCU',
                subject: 'JULIAN',
                dramatic_role: 'dialogue_core',
                director_priority: 'must',
                camera_movement: 'static',
                visual_details: 'Julian speaks part 1 of monologue.',
                dialogue: {
                  speaker_id: 'JULIAN',
                  text: 'She insisted on pouring our chamomile herself at eight-oh-five, Detective.',
                  emotion: 'measured',
                },
                target_duration_seconds: 7.5,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                transition_out: 'cut',
              },
              {
                shot_id: 'shot_008',
                beat: 'part1_sympathy_trap',
                shot_type: 'CU',
                subject: 'JULIAN',
                dramatic_role: 'dialogue_core',
                director_priority: 'must',
                camera_movement: 'static',
                visual_details: 'Julian speaks part 2 of monologue while touching the trust folder.',
                dialogue: {
                  speaker_id: 'JULIAN',
                  text: 'Right before her heart gave out, she was reviewing the Sterling Foundation codicil.',
                  emotion: 'solemn',
                },
                target_duration_seconds: 8.5,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                transition_out: 'cut',
              },
              {
                shot_id: 'shot_009',
                beat: 'part1_sympathy_trap',
                shot_type: 'CU',
                subject: 'VANCE',
                dramatic_role: 'reaction',
                director_priority: 'must',
                camera_movement: 'static',
                visual_details: 'Tight reaction close-up on VANCE listening intently.',
                target_duration_seconds: 2.5,
                handle_pre_seconds: 0,
                handle_post_seconds: 0,
                transition_out: 'cut',
              },
              {
                shot_id: 'shot_010',
                beat: 'part1_sympathy_trap',
                shot_type: 'INSERT',
                subject: 'TRUST_FOLDER',
                dramatic_role: 'accent',
                director_priority: 'should',
                camera_movement: 'static',
                visual_details: 'Insert close-up of the burgundy leather trust folder.',
                target_duration_seconds: 2.0,
                handle_pre_seconds: 0,
                handle_post_seconds: 0,
                transition_out: 'cut',
              },
            ],
          },
        ],
      };

      const manifest: RenderManifest = {
        movie_id: 'test_same_speaker_bridge',
        scene_id: 'scene_01',
        created_at: new Date().toISOString(),
        shots: seq.scenes[0].shots.map((s) => ({
          shot_id: s.shot_id,
          frame_count: Math.round(s.target_duration_seconds * 24),
          camera_name: `CAM_${s.shot_type}_${s.subject}`,
          beauty_path: `shots/${s.shot_id}/beauty.png`,
          assembled_path: `shots/${s.shot_id}/final_shot.mp4`,
        })),
      };

      const mockAssembler = new ShotAssembler();
      vi.spyOn(mockAssembler, 'detectSpeechBounds').mockResolvedValue(null);
      vi.spyOn(mockAssembler, 'probeMediaDuration').mockImplementation(async (filePath: string) => {
        const match = seq.scenes[0].shots.find((s) => filePath.includes(s.shot_id));
        return match ? match.target_duration_seconds : null;
      });

      const editor = new RoughCutEditor(mockAssembler);
      const result = await editor.editMovie(seq, manifest, tmpDir, {
        dryRun: true,
      });

      const d007 = result.edl.decisions.find((d) => d.shot_id === 'shot_007')!;
      expect(d007.cutaways.length).toBeGreaterThanOrEqual(1);
    } finally {
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('prefers animated re-establishing shot whose end frame reaches the target posture over a static beat_transition bridge', async () => {
    const fs = await import('node:fs');
    const os = await import('node:os');
    const path = await import('node:path');
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'roughcut-reest-end-'));

    try {
      const writeMeta = (shotId: string, file: 'metadata.json' | 'metadata_end.json', posture: string) => {
        const dir = path.join(tmpDir, 'shots', shotId);
        fs.mkdirSync(dir, { recursive: true });
        fs.writeFileSync(
          path.join(dir, file),
          JSON.stringify({ characters_in_frame: [{ character_id: 'MIRIAM', posture }] }),
        );
      };

      writeMeta('shot_004', 'metadata.json', 'standing');
      writeMeta('shot_005', 'metadata.json', 'standing');
      writeMeta('shot_005', 'metadata_end.json', 'sitting');

      const seq: DirectorSequence = {
        movie_id: 'reest_end_posture_test',
        metadata: { title: 'Test', global_style: 'Realism' },
        characters: [{ id: 'MIRIAM', dna_prompt: 'Miriam', sex: 'female', age: 35 }],
        locations: [{ id: 'booth', location_prompt: 'Korean BBQ booth' }],
        props: [],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'booth',
            synopsis: 'Miriam walks to booth and sits.',
            world_states: [
              {
                beat_id: 'service_prep',
                actors: { MIRIAM: { character_id: 'MIRIAM', zone: 'service_station_zone', posture: 'standing' } },
              },
              {
                beat_id: 'aperitif_toast',
                actors: { MIRIAM: { character_id: 'MIRIAM', zone: 'booth_seat_north', posture: 'seated' } },
              },
            ],
            shots: [
              {
                shot_id: 'shot_001',
                beat: 'service_prep',
                shot_type: 'WS',
                dramatic_role: 'establishing',
                camera_movement: 'static',
                visual_details: 'Establishing shot.',
                character_postures: { MIRIAM: 'standing' },
                target_duration_seconds: 3,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                transition_out: 'cut',
              },
              {
                shot_id: 'shot_004',
                beat: 'service_prep',
                shot_type: 'MS',
                subject: 'MIRIAM',
                dramatic_role: 'beat_transition',
                camera_movement: 'static',
                visual_details: 'Static shot at service station.',
                character_postures: { MIRIAM: 'standing' },
                target_duration_seconds: 3,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                transition_out: 'cut',
              },
              {
                shot_id: 'shot_005',
                beat: 'aperitif_toast',
                shot_type: 'MWS',
                subject: 'room.center',
                camera_movement: 'pan_right',
                visual_details: 'Re-establishing wide shot as Miriam walks and sits.',
                character_postures: { MIRIAM: 'standing' },
                target_duration_seconds: 5,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                transition_out: 'cut',
              },
              {
                shot_id: 'shot_007',
                beat: 'aperitif_toast',
                shot_type: 'CU',
                subject: 'MIRIAM',
                dramatic_role: 'dialogue_core',
                camera_movement: 'static',
                visual_details: 'Miriam seated at booth.',
                character_postures: { MIRIAM: 'seated' },
                dialogue: { speaker_id: 'MIRIAM', text: 'Here we go.', emotion: 'dry' },
                target_duration_seconds: 4,
                handle_pre_seconds: 0.25,
                handle_post_seconds: 0.35,
                transition_out: 'cut',
              },
            ],
          },
        ],
      };

      const editor = new RoughCutEditor();
      const classified = editor.classifyShots(seq, undefined, {}, tmpDir);
      const roleOf = (id: string) => classified.find((c) => c.shot.shot_id === id)?.role;

      expect(roleOf('shot_005')).toBe('spine_transition');
      expect(roleOf('shot_004')).toBe('dropped');
    } finally {
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it('keeps opening establishing and closing resolution bookends per scene in multi-scene episodes', () => {
    const multiSeq: DirectorSequence = {
      movie_id: 'test_multi_scene_bookends',
      metadata: { title: 'Multi Scene', global_style: 'Neo-noir' },
      characters: [
        { id: 'CLAIRE', dna_prompt: 'Woman in blazer.', sex: 'female', age: 45 },
        { id: 'HASSAN', dna_prompt: 'Officer in uniform.', sex: 'male', age: 38 },
      ],
      locations: [{ id: 'loc', location_prompt: 'Room.' }],
      props: [],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'loc',
          synopsis: 'Scene 1',
          shots: [
            { shot_id: 's1_open', beat: 's1_b1', shot_type: 'WS', dramatic_role: 'master', director_priority: 'must', camera_movement: 'static', visual_details: 'Wide master.', target_duration_seconds: 4 },
            { shot_id: 's1_dlg', beat: 's1_b1', shot_type: 'MCU', subject: 'CLAIRE', camera_movement: 'static', visual_details: 'Claire speaks.', dialogue: { speaker_id: 'CLAIRE', text: 'First line.' }, target_duration_seconds: 4 },
            { shot_id: 's1_close', beat: 's1_b1', shot_type: 'CU', subject: 'CLAIRE', dramatic_role: 'resolution', director_priority: 'must', camera_movement: 'static', visual_details: 'Silent hold.', target_duration_seconds: 3 },
          ],
        },
        {
          scene_id: 'scene_02',
          location_id: 'loc',
          synopsis: 'Scene 2',
          shots: [
            { shot_id: 's2_open', beat: 's2_b1', shot_type: 'WS', dramatic_role: 'establishing', director_priority: 'must', camera_movement: 'static', visual_details: 'Tavern establishing.', target_duration_seconds: 4 },
            { shot_id: 's2_trans', beat: 's2_b1', end_beat: 's2_b2', shot_type: 'MWS', dramatic_role: 'beat_transition', director_priority: 'must', camera_movement: 'static', visual_details: 'Hassan crosses.', target_duration_seconds: 3 },
            { shot_id: 's2_dlg', beat: 's2_b2', shot_type: 'MCU', subject: 'HASSAN', camera_movement: 'static', visual_details: 'Hassan speaks.', dialogue: { speaker_id: 'HASSAN', text: 'Second line.' }, target_duration_seconds: 4 },
            { shot_id: 's2_pad', beat: 's2_b2', shot_type: 'MS', subject: 'HASSAN', dramatic_role: 'setup', director_priority: 'should', camera_movement: 'static', visual_details: 'Static padding.', target_duration_seconds: 3 },
            { shot_id: 's2_dlg2', beat: 's2_b2', shot_type: 'MCU', subject: 'CLAIRE', camera_movement: 'static', visual_details: 'Claire answers.', dialogue: { speaker_id: 'CLAIRE', text: 'Noted.' }, target_duration_seconds: 3 },
            { shot_id: 's2_close', beat: 's2_b2', shot_type: 'CU', subject: 'HASSAN', dramatic_role: 'resolution', director_priority: 'must', camera_movement: 'static', visual_details: 'Scene 2 hold.', target_duration_seconds: 3 },
          ],
        },
        {
          scene_id: 'scene_03',
          location_id: 'loc',
          synopsis: 'Scene 3',
          shots: [
            { shot_id: 's3_open', beat: 's3_b1', shot_type: 'WS', dramatic_role: 'establishing', director_priority: 'must', camera_movement: 'static', visual_details: 'Final room wide.', target_duration_seconds: 4 },
            { shot_id: 's3_dlg', beat: 's3_b1', shot_type: 'MCU', subject: 'CLAIRE', camera_movement: 'static', visual_details: 'Claire replies.', dialogue: { speaker_id: 'CLAIRE', text: 'Third line.' }, target_duration_seconds: 4 },
            { shot_id: 's3_close', beat: 's3_b1', shot_type: 'CU', subject: 'CLAIRE', dramatic_role: 'resolution', director_priority: 'must', camera_movement: 'static', visual_details: 'Final hold.', target_duration_seconds: 3 },
          ],
        },
      ],
    };

    const editor = new RoughCutEditor();
    const classified = editor.classifyShots(multiSeq);
    const roleOf = (id: string) => classified.find((c) => c.shot.shot_id === id)?.role;

    expect(roleOf('s1_open')).toBe('spine_bookend');
    expect(roleOf('s1_close')).toBe('spine_bookend');
    expect(roleOf('s2_open')).toBe('spine_bookend');
    expect(roleOf('s2_pad')).toBe('dropped');
    expect(roleOf('s2_close')).toBe('spine_bookend');
    expect(roleOf('s3_open')).toBe('spine_bookend');
    expect(roleOf('s3_close')).toBe('spine_bookend');
  });

  it('preserves early-beat bespoke pivot inserts while still suppressing cosmetic accent inserts', () => {
    const seq: DirectorSequence = {
      movie_id: 'test_pivot_insert',
      metadata: { title: 'Pivot Test', global_style: 'Neo-noir' },
      characters: [{ id: 'CLAIRE', dna_prompt: 'Woman in blazer.', sex: 'female', age: 45 }],
      locations: [{ id: 'loc', location_prompt: 'Boardroom.' }],
      props: [
        { id: 'RX_404_VIAL', prompt: 'Amber pill vial.' },
        { id: 'BRASS_STAMP', prompt: 'Brass receipt stamp.' },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'loc',
          synopsis: 'Opening clue',
          shots: [
            { shot_id: 'shot_001', beat: 'b1', shot_type: 'WS', dramatic_role: 'master', camera_movement: 'static', visual_details: 'Wide master.', target_duration_seconds: 4 },
            { shot_id: 'shot_002', beat: 'b1', shot_type: 'INSERT', subject: 'BRASS_STAMP', dramatic_role: 'accent', camera_movement: 'static', visual_details: 'Macro insert of brass stamp.', target_duration_seconds: 2 },
            { shot_id: 'shot_003', beat: 'b1', shot_type: 'MCU', subject: 'CLAIRE', camera_movement: 'static', visual_details: 'Claire speaks.', dialogue: { speaker_id: 'CLAIRE', text: 'Look at the dosage on that prescription vial.' }, target_duration_seconds: 6 },
            { shot_id: 'shot_004', beat: 'b1', shot_type: 'INSERT', subject: 'RX_404_VIAL', dramatic_role: 'pivot', camera_movement: 'static', visual_details: 'Macro insert of the amber Rx-404 vial.', target_duration_seconds: 2.5 },
            { shot_id: 'shot_005', beat: 'b2', shot_type: 'MCU', subject: 'CLAIRE', camera_movement: 'static', visual_details: 'Claire continues.', dialogue: { speaker_id: 'CLAIRE', text: 'Two capsules short.' }, target_duration_seconds: 4 },
            { shot_id: 'shot_006', beat: 'b3', shot_type: 'MCU', subject: 'CLAIRE', camera_movement: 'static', visual_details: 'Claire concludes.', dialogue: { speaker_id: 'CLAIRE', text: 'Lock the room.' }, target_duration_seconds: 4 },
          ],
        },
      ],
    };

    const editor = new RoughCutEditor();
    const classified = editor.classifyShots(seq);
    const roleOf = (id: string) => classified.find((c) => c.shot.shot_id === id)?.role;

    expect(roleOf('shot_002')).toBe('dropped');
    expect(roleOf('shot_004')).toBe('cutaway_v2');
  });

  it('hydrates ambient, foley, and music tracks from sound_manifest.json and audio_meta.json while respecting skip flags', async () => {
    const fs = await import('fs');
    const os = await import('os');
    const path = await import('path');
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'rough-cut-stems-'));
    try {
      const audioDir = path.join(tmpDir, 'audio');
      const shot1Dir = path.join(tmpDir, 'shots', 'shot_001');
      fs.mkdirSync(audioDir, { recursive: true });
      fs.mkdirSync(shot1Dir, { recursive: true });

      fs.writeFileSync(
        path.join(audioDir, 'sound_manifest.json'),
        JSON.stringify({
          movie_id: 'test_stems',
          sfx_model: 'moss-sfx-2',
          music_model: 'minimax-music-3',
          scenes: {
            scene_01: {
              scene_id: 'scene_01',
              shot_ids: ['shot_001'],
              duration_sec: 5,
              room_tone_path: 'audio/room_tone_scene_01.mp3',
              score_path: 'audio/score_scene_01.mp3',
            },
          },
        }),
      );
      fs.writeFileSync(
        path.join(shot1Dir, 'audio_meta.json'),
        JSON.stringify({
          foleyAudioPaths: [
            { path: 'shots/shot_001/sfx_0.mp3', offsetSec: 1.5, volume: 0.6 },
          ],
        }),
      );

      const seq: DirectorSequence = {
        movie_id: 'test_stems',
        metadata: { title: 'Stem Test', global_style: 'Noir' },
        characters: [{ id: 'ALICE', dna_prompt: 'Woman.', sex: 'female', age: '30s', voice_ref_wav: 'v.wav' }],
        locations: [{ id: 'loc', location_prompt: 'Office.' }],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'loc',
            shots: [
              {
                shot_id: 'shot_001',
                shot_type: 'MCU',
                asset_mode: 'generate',
                subject: 'ALICE',
                visual_details: 'Alice speaks.',
                dialogue: { speaker_id: 'ALICE', text: 'Check the ledger.', emotion: 'calm' },
                target_duration_seconds: 5,
              },
            ],
          },
        ],
      };
      const manifest: RenderManifest = {
        movie_id: 'test_stems',
        scene_id: 'scene_01',
        blend_file: 's.blend',
        render_engine: 'EEVEE',
        resolution: [1280, 720],
        shots: [
          {
            shot_id: 'shot_001',
            marker_name: 'M1',
            marker_frame: 1,
            camera_name: 'CAM_1',
            beauty_path: 'b.png',
            depth_path: 'd.png',
            metadata_path: 'm.json',
            voice_audio_path: 'shots/shot_001/speech.mp3',
            assembled_path: 'shots/shot_001/final_shot.mp4',
          },
        ],
      };

      const editor = new RoughCutEditor();
      const fullRes = await editor.editMovie(seq, manifest, tmpDir, { dryRun: true });
      const tracks = fullRes.edl.decisions[0].audio_tracks;
      expect(tracks.find((t) => t.type === 'dialogue')?.path).toBe('shots/shot_001/speech.mp3');
      expect(tracks.find((t) => t.type === 'ambient')?.path).toBe('audio/room_tone_scene_01.mp3');
      expect(tracks.find((t) => t.type === 'foley')?.path).toBe('shots/shot_001/sfx_0.mp3');
      expect(tracks.find((t) => t.type === 'foley')?.volume).toBe(0.6);
      expect(tracks.find((t) => t.type === 'music')?.path).toBe('audio/score_scene_01.mp3');

      const skippedRes = await editor.editMovie(seq, manifest, tmpDir, {
        dryRun: true,
        skipMusic: true,
        skipRoomTone: true,
      });
      const skippedTracks = skippedRes.edl.decisions[0].audio_tracks;
      expect(skippedTracks.find((t) => t.type === 'ambient')).toBeUndefined();
      expect(skippedTracks.find((t) => t.type === 'music')).toBeUndefined();
      expect(skippedTracks.find((t) => t.type === 'foley')?.path).toBe('shots/shot_001/sfx_0.mp3');
    } finally {
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});



