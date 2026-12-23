import { describe, it, expect, vi } from 'vitest';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { parse as parseNss } from '../scripts/generator/parser';
import { compileFull } from '../scripts/generator/compile';
import {
  normalizeMontageMetadataInSequence,
} from '../src/pipeline/director-shotlist-generator';
import { ContinuityStateMachine } from '../src/pipeline/continuity-state';
import { CoverageValidator } from '../src/pipeline/coverage-validator';
import { DramaticDirector } from '../src/pipeline/dramatic-director';
import { DirectorOrchestrator } from '../src/pipeline/director-orchestrator';
import { MannequinEditor } from '../src/pipeline/mannequin-editor';
import { StandingSetCatalog } from '../src/pipelines/blender3d/StandingSetCatalog';
import { LLMProvider } from '../src/types/providers';

describe('Set-Free Montage and == MOTIFS == Pipeline Support', () => {
  const sampleNss = `Title: TEST NOIR CONFESSION
Format: NoosphereScreenplay v0.2
Genre: noir_confession

/*== CAST ==
@COLE
dna: Lean 38-year-old art restorer in a charcoal wool jacket
presence: on_camera
sex: male
age: 38

@HANNAH
presence: voice_only
voice: female_64_alto_hannah.wav

@MARCUS_BELL
dna: Heavy-set 58-year-old guard with silver mustache in a navy blazer
presence: flashback_only
sex: male
age: 58

== PROPS ==
$PROVENANCE_LEDGER: Heavy dark-green buckram conservation ledger.
  placement: surface({suspect_seat_zone}, center)
  role: hero
  hero: true

$PAPER_WATER_CUP: Pleated paper water cup.
  placement: surface({suspect_seat_zone}, south)

== ZONES ==
{suspect_seat_zone}
posture: seated
furniture: metal chair at interrogation table
facing: north

{standing_over_table_zone}
posture: standing
furniture: standing over table space
facing: south

== SETS ==
#POLICE_INTERROGATION_ROOM
slug: INT. POLICE INTERROGATION ROOM - NIGHT
set_id: police_interrogation_room
desc: Sparse cinderblock interrogation room
zones: {suspect_seat_zone}, {standing_over_table_zone}

== MOTIFS ==
&DUTCH_OAK_PANEL
dna: Jewel-like 12x16-inch Dutch Golden Age scholar portrait on Baltic oak

&GILDED_RIPPLE_FRAME
dna: Heavy seventeenth-century black-ebony and gold-leaf Dutch ripple-molded frame

&AMBER_SIZE_POT
dna: Small chipped stoneware pot filled with honey-amber oil gilding size
==*/

#POLICE_INTERROGATION_ROOM

>> workshop_excuse | part: 1 | axis: @COLE<->{standing_over_table_zone} | a_side: east
>> blocking:

    @COLE: {suspect_seat_zone} -> {standing_over_table_zone} standing

MS, frontal on @COLE: @COLE rises and inspects $PROVENANCE_LEDGER beside $PAPER_WATER_CUP.

>> rear_pegs | part: 2 | mode: montage | veracity: embellished
>> shots:

    - High-angle centered shot: &GILDED_RIPPLE_FRAME clamped face-down beside &AMBER_SIZE_POT
    - Surreal memory bleed: @MARCUS_BELL still snoring beside &DUTCH_OAK_PANEL

COLE (V.O.)
Those old Dutch frames go brittle as piecrust.
`;

  it('compiles beat motifs from == MOTIFS == and annotates set-free montage shots via normalizeMontageMetadataInSequence', () => {
    const parsed = parseNss(sampleNss);
    const fullMeta = compileFull(parsed, { registry: ['police_interrogation_room'] });

    const rearPegsBeat = fullMeta.scenes[0].beats.find(b => b.beat_id === 'rear_pegs');
    expect(rearPegsBeat).toBeDefined();
    expect((rearPegsBeat as any).motifs).toEqual(
      expect.arrayContaining(['GILDED_RIPPLE_FRAME', 'AMBER_SIZE_POT', 'DUTCH_OAK_PANEL'])
    );

    const sequence: any = {
      movie_id: 'test-noir-montage',
      metadata: { title: 'Test Noir', global_style: 'Cinematic' },
      characters: [
        { id: 'COLE', dna_prompt: 'Cole DNA', voice_ref_wav: 'voices/cole.wav', presence: 'on_camera' },
        { id: 'HANNAH', dna_prompt: 'Hannah voice', voice_ref_wav: 'voices/hannah.wav', presence: 'voice_only' },
        { id: 'MARCUS_BELL', dna_prompt: 'Marcus DNA', voice_ref_wav: 'voices/marcus.wav', presence: 'flashback_only' },
      ],
      locations: [{ id: 'INT. POLICE INTERROGATION ROOM - NIGHT', location_prompt: 'Interrogation room' }],
      props: [
        { id: 'PROVENANCE_LEDGER', prompt: 'Heavy dark-green buckram conservation ledger.' },
        { id: 'PAPER_WATER_CUP', prompt: 'Pleated paper water cup.' },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. POLICE INTERROGATION ROOM - NIGHT',
          standing_set_id: 'police_interrogation_room',
          beats: [
            { beat_id: 'opening_ledger', description: 'Opening ledger.' },
            { beat_id: 'workshop_excuse', description: 'Cole rises at table.' },
            { beat_id: 'rear_pegs', description: 'Montage of frame and workshop.' },
          ],
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'workshop_excuse',
              shot_type: 'INSERT',
              camera_movement: 'static',
              subject: 'PROVENANCE_LEDGER',
              visual_details: 'Macro tabletop insert on PROVENANCE_LEDGER open on the dark laminate table.',
              target_duration_seconds: 3.0,
            },
            {
              shot_id: 'shot_002',
              beat: 'workshop_excuse',
              shot_type: 'INSERT',
              camera_movement: 'dolly_in',
              subject: 'GILDED_RIPPLE_FRAME',
              visual_details:
                "Clean macro tabletop insert on Heavy seventeenth-century black-ebony and gold-leaf Dutch ripple-molded frame beside chipped stoneware pot while COLE's voice continues.",
              target_duration_seconds: 4.5,
            },
            {
              shot_id: 'shot_003',
              beat: 'rear_pegs',
              shot_type: 'MS',
              camera_movement: 'static',
              subject: 'COLE',
              visual_details:
                "Surreal memory bleed: MARCUS_BELL dozing upright in a leather wingback chair inside a dust-moted conservation studio as COLE's voiceover narrates.",
              target_duration_seconds: 4.0,
            },
            {
              shot_id: 'shot_004',
              beat: 'rear_pegs',
              shot_type: 'WS',
              camera_movement: 'static',
              subject: 'COLE',
              visual_details:
                'Recall wide stripped of Marcus Bell, MARCUS_BELL gone: bare-knuckled COLE standing in his freezing studio holding DUTCH_OAK_PANEL.',
              target_duration_seconds: 4.0,
            },
            {
              shot_id: 'shot_005',
              beat: 'opening_ledger',
              shot_type: 'INSERT',
              camera_movement: 'static',
              subject: 'PROVENANCE_LEDGER',
              visual_details:
                "Clean macro tabletop prop insert on the open provenance ledger; printed header 'STERN & BENNETT — ITEM 409: DUTCH OAK PANEL (1654)'.",
              target_duration_seconds: 4.0,
            },
            {
              shot_id: 'shot_006',
              beat: 'rear_pegs',
              shot_type: 'CU',
              camera_movement: 'static',
              subject: 'COLE',
              visual_details:
                "Tight reaction close-up on COLE standing bowed over the interrogation table on the dark laminate edge as Marcus Bell's fantasy evaporates.",
              target_duration_seconds: 2.0,
            },
            {
              shot_id: 'shot_007',
              beat: 'rear_pegs',
              shot_type: 'MS',
              camera_movement: 'static',
              subject: 'COLE',
              visual_details:
                "Surreal memory-bleed: MARCUS_BELL dozing upright amidst Cole's cramped conservation studio as COLE narrates.",
              target_duration_seconds: 4.0,
            },
          ],
        },
      ],
    };

    normalizeMontageMetadataInSequence(sequence, fullMeta);

    const propById = new Map(sequence.props.map((p: any) => [p.id, p]));
    expect((propById.get('PROVENANCE_LEDGER') as any).is_motif).toBeUndefined();
    expect((propById.get('GILDED_RIPPLE_FRAME') as any).is_motif).toBe(true);
    expect((propById.get('DUTCH_OAK_PANEL') as any).is_motif).toBe(true);
    expect((propById.get('AMBER_SIZE_POT') as any).is_motif).toBe(true);

    const shots = sequence.scenes[0].shots;
    // Standing set insert stays non-montage
    expect(shots[0].is_montage).toBeUndefined();

    // Motif insert shot is marked set-free montage with 0 characters and normalized static camera
    expect(shots[1].is_montage).toBe(true);
    expect(shots[1].camera_movement).toBe('static');
    expect(shots[1].motifs).toEqual(expect.arrayContaining(['GILDED_RIPPLE_FRAME']));
    expect(shots[1].montage_characters).toEqual([]);

    // Memory bleed shot featuring MARCUS_BELL while COLE only narrates in voiceover
    expect(shots[2].is_montage).toBe(true);
    expect(shots[2].montage_veracity).toBe('embellished');
    expect(shots[2].montage_characters).toEqual(['MARCUS_BELL']);

    // Recall shot with negated "stripped of Marcus Bell, MARCUS_BELL gone" includes COLE and excludes MARCUS_BELL
    expect(shots[3].is_montage).toBe(true);
    expect(shots[3].motifs).toEqual(expect.arrayContaining(['DUTCH_OAK_PANEL']));
    expect(shots[3].montage_characters).toEqual(['COLE']);

    // Placed standing-set prop INSERT quoting motif name in printed ledger text stays non-montage
    expect(shots[4].is_montage).toBeUndefined();

    // Standing-set CU mentioning figurative "Marcus Bell's fantasy" stays non-montage
    expect(shots[5].is_montage).toBeUndefined();

    // Location ownership "Cole's cramped conservation studio" does not add COLE to montage_characters
    expect(shots[6].is_montage).toBe(true);
    expect(shots[6].montage_characters).toEqual(['MARCUS_BELL']);
  });

  it('infers motifs and montage shots on legacy DirectorSequence via world_states + flashback_only fallback when fullMeta is absent', () => {
    const legacySeq: any = {
      movie_id: 'legacy-noir',
      metadata: { title: 'Legacy', global_style: 'Cinematic' },
      characters: [
        { id: 'COLE', dna_prompt: 'Cole', voice_ref_wav: 'voices/cole.wav', presence: 'on_camera' },
        { id: 'MARCUS_BELL', dna_prompt: 'Marcus', voice_ref_wav: 'voices/marcus.wav', presence: 'flashback_only' },
      ],
      locations: [{ id: 'POLICE_INTERROGATION_ROOM', location_prompt: 'Interrogation room' }],
      props: [
        { id: 'PROVENANCE_LEDGER', prompt: 'Dark-green ledger' },
        { id: 'GILDED_RIPPLE_FRAME', prompt: 'Seventeenth-century black-ebony and gold-leaf Dutch ripple-molded frame' },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'POLICE_INTERROGATION_ROOM',
          standing_set_id: 'police_interrogation_room',
          beats: [
            { beat_id: 'workshop_excuse', description: 'Cole stands.' },
            { beat_id: 'rear_pegs', description: 'Montage of frame battens.' },
          ],
          world_states: [
            {
              beat_id: 'workshop_excuse',
              actors: {
                COLE: { character_id: 'COLE', zone: 'standing_over_table_zone', posture: 'standing', props_held: [] },
              },
              props: {
                PROVENANCE_LEDGER: { prop_id: 'PROVENANCE_LEDGER', location: 'suspect_seat_zone' },
              },
              blocking_changed: false,
            },
          ],
          shots: [
            {
              shot_id: 'shot_023',
              beat: 'workshop_excuse',
              shot_type: 'INSERT',
              camera_movement: 'static',
              subject: 'GILDED_RIPPLE_FRAME',
              visual_details: 'Macro insert of black-ebony and gold-leaf Dutch ripple-molded frame.',
              target_duration_seconds: 4.0,
            },
          ],
        },
      ],
    };

    normalizeMontageMetadataInSequence(legacySeq);

    expect(legacySeq.props[0].is_motif).toBeUndefined();
    expect(legacySeq.props[1].is_motif).toBe(true);
    expect(legacySeq.scenes[0].shots[0].is_montage).toBe(true);
    expect(legacySeq.scenes[0].shots[0].motifs).toEqual(['GILDED_RIPPLE_FRAME']);
  });

  it('CoverageValidator does not inject motif prop INSERTs or standing-set singles for mode: montage beats', async () => {
    const parsed = parseNss(sampleNss);
    const fullMeta = compileFull(parsed, { registry: ['police_interrogation_room'] });

    const validator = new CoverageValidator(undefined, undefined, undefined, fullMeta);
    const sequence: any = {
      movie_id: 'cov-montage-test',
      metadata: { title: 'Test', global_style: 'Cinematic' },
      characters: [
        { id: 'COLE', dna_prompt: 'Cole DNA', voice_ref_wav: 'voices/cole.wav', presence: 'on_camera' },
        { id: 'MARCUS_BELL', dna_prompt: 'Marcus DNA', voice_ref_wav: 'voices/marcus.wav', presence: 'flashback_only' },
      ],
      locations: [{ id: 'INT. POLICE INTERROGATION ROOM - NIGHT', location_prompt: 'Room' }],
      props: [
        { id: 'PROVENANCE_LEDGER', prompt: 'Heavy green ledger' },
        { id: 'DUTCH_OAK_PANEL', prompt: 'Jewel-like Dutch portrait', is_motif: true },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. POLICE INTERROGATION ROOM - NIGHT',
          beats: [
            { beat_id: 'workshop_excuse', description: 'Cole stands at table.' },
            { beat_id: 'rear_pegs', description: 'Montage.', mode: 'montage', veracity: 'embellished' },
          ],
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'workshop_excuse',
              camera: {
                shot_type: 'WS',
                focal_length_mm: 24,
                aperture: 'f/4.0',
                camera_movement: 'static',
                angle: 'frontal',
              },
              subject: 'COLE',
              blocking_anchor: 'standing_over_table_zone',
              visual_details: 'Wide shot of COLE standing beside PROVENANCE_LEDGER, touching DUTCH_OAK_PANEL in his mind.',
              target_duration_seconds: 4.0,
            },
            {
              shot_id: 'shot_002',
              beat: 'rear_pegs',
              is_montage: true,
              camera: {
                shot_type: 'INSERT',
                focal_length_mm: 85,
                aperture: 'f/2.8',
                camera_movement: 'static',
                angle: 'overhead',
              },
              subject: 'GILDED_RIPPLE_FRAME',
              blocking_anchor: 'GILDED_RIPPLE_FRAME',
              visual_details: 'Overhead shot of GILDED_RIPPLE_FRAME on workbench.',
              dialogue: { speaker_id: 'COLE', text: 'Those old Dutch frames go brittle as piecrust.', emotion: 'calm' },
              target_duration_seconds: 3.5,
            },
          ],
        },
      ],
    };

    const { sequence: validated } = await validator.validate(sequence);
    const outShots = validated.scenes[0].shots;

    expect(
      outShots.some((s: any) => s.subject === 'DUTCH_OAK_PANEL' || String(s.visual_details).includes('dutch oak panel resting in position'))
    ).toBe(false);
    expect(outShots.some((s: any) => s.beat === 'rear_pegs' && String(s.visual_details).includes('Medium single shot of COLE'))).toBe(false);
  });

  it('DramaticDirector preserves is_montage, montage_veracity, motifs, and montage_characters', async () => {
    const mockLlm: LLMProvider = {
      generateText: vi.fn(),
      generateObject: vi.fn().mockResolvedValue({
        scene_id: 'scene_01',
        location_id: 'ROOM',
        situational_setup: 'Interrogation with memory montage',
        shots: [
          {
            shot_id: 'shot_001',
            beat: 'rear_pegs',
            visual_details: 'Overhead motif shot of GILDED_RIPPLE_FRAME.',
            camera: {
              shot_type: 'INSERT',
              focal_length_mm: 85,
              aperture: 'f/2.8',
              camera_movement: 'static',
              angle: 'frontal',
            },
            blocking_anchor: 'GILDED_RIPPLE_FRAME',
            target_duration_seconds: 3.0,
          },
        ],
      }),
    };
    const catalog = new StandingSetCatalog('/dev/null');
    catalog.getAllSets = vi.fn().mockReturnValue([]);
    const director = new DramaticDirector(mockLlm, catalog, '', '');

    const inputSeq: any = {
      movie_id: 'dir-montage-preserve',
      metadata: { title: 'Test', global_style: 'Cinematic' },
      characters: [{ id: 'COLE', dna_prompt: 'Cole', voice_ref_wav: 'voices/cole.wav' }],
      locations: [{ id: 'ROOM', location_prompt: 'Room' }],
      props: [{ id: 'GILDED_RIPPLE_FRAME', prompt: 'Ripple frame', is_motif: true }],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'ROOM',
          beats: [{ beat_id: 'rear_pegs', description: 'Montage', mode: 'montage', veracity: 'true' }],
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'rear_pegs',
              shot_type: 'INSERT',
              subject: 'GILDED_RIPPLE_FRAME',
              is_montage: true,
              montage_veracity: 'true',
              motifs: ['GILDED_RIPPLE_FRAME'],
              montage_characters: [],
              visual_details: 'Overhead motif shot.',
              target_duration_seconds: 3.0,
            },
          ],
        },
      ],
    };

    const directed = await director.direct(inputSeq);
    const outShot: any = directed.scenes[0].shots[0];
    expect(outShot.is_montage).toBe(true);
    expect(outShot.montage_veracity).toBe('true');
    expect(outShot.motifs).toEqual(['GILDED_RIPPLE_FRAME']);
    expect(outShot.montage_characters).toEqual([]);
  });

  it('DirectorOrchestrator ignores motif/montage entries in collectExisting3DSetPropIds and renders montage shots directly via imageProvider without MannequinEditor', async () => {
    const tmpBase = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-montage-test-'));
    try {
      const movieId = 'montage_orch_test';
      const dirPath = path.join(tmpBase, movieId, 'director');
      const shotDir = path.join(dirPath, 'shots', 'shot_023');
      const vaultPropDir = path.join(tmpBase, movieId, 'vault', 'props', 'GILDED_RIPPLE_FRAME');
      const vaultCharDir = path.join(tmpBase, movieId, 'vault', 'characters', 'MARCUS_BELL');
      await fs.mkdir(shotDir, { recursive: true });
      await fs.mkdir(vaultPropDir, { recursive: true });
      await fs.mkdir(vaultCharDir, { recursive: true });

      const dummyPng = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64');
      await fs.writeFile(path.join(shotDir, 'beauty.png'), dummyPng);
      await fs.writeFile(path.join(shotDir, 'depth.png'), dummyPng);
      await fs.writeFile(path.join(vaultPropDir, 'reference.png'), Buffer.from('motif_ref_buf'));
      await fs.writeFile(path.join(vaultCharDir, 'dna_sheet.png'), Buffer.from('marcus_dna_buf'));
      await fs.writeFile(
        path.join(shotDir, 'metadata.json'),
        JSON.stringify({
          shot_id: 'shot_023',
          is_montage: true,
          camera_backdrop: null,
          characters_in_frame: [{ character_id: 'MARCUS_BELL', screen_side: 'center' }],
          props_in_frame: [
            { prop_id: 'GILDED_RIPPLE_FRAME', object_name: 'Motif_GILDED_RIPPLE_FRAME' },
            { prop_id: 'GILDED_RIPPLE_FRAME', object_name: 'Door_East_Frame_Head' },
          ],
        })
      );

      const sequence: any = {
        movie_id: movieId,
        metadata: { title: 'Montage Orch Test', global_style: 'Cinematic Noir' },
        characters: [
          { id: 'MARCUS_BELL', dna_prompt: 'Security guard in navy blazer', voice_ref_wav: 'voices/marcus.wav', presence: 'flashback_only' },
        ],
        locations: [{ id: 'POLICE_INTERROGATION_ROOM', location_prompt: 'Room' }],
        props: [
          { id: 'GILDED_RIPPLE_FRAME', prompt: 'Black-ebony and gold-leaf Dutch ripple-molded frame', is_motif: true },
        ],
        scenes: [
          {
            scene_id: 'scene_01',
            location_id: 'POLICE_INTERROGATION_ROOM',
            standing_set_id: 'police_interrogation_room',
            shots: [
              {
                shot_id: 'shot_023',
                beat: 'rear_pegs',
                shot_type: 'INSERT',
                camera_movement: 'static',
                subject: 'GILDED_RIPPLE_FRAME',
                is_montage: true,
                montage_veracity: 'embellished',
                motifs: ['GILDED_RIPPLE_FRAME'],
                montage_characters: ['MARCUS_BELL'],
                visual_details: 'Set-free flashback close-up of ripple frame in gilder workshop beside Marcus Bell.',
                target_duration_seconds: 4.0,
              },
            ],
          },
        ],
      };

      const manifest: any = {
        movie_id: movieId,
        scene_id: 'scene_01',
        blend_file: 'test.blend',
        shots: [
          {
            shot_id: 'shot_023',
            marker_name: 'shot_023',
            marker_frame: 221,
            camera_name: 'MONTAGE_SET_FREE',
            beauty_path: 'shots/shot_023/beauty.png',
            depth_path: 'shots/shot_023/depth.png',
            metadata_path: 'shots/shot_023/metadata.json',
          },
        ],
      };
      await fs.writeFile(path.join(dirPath, 'render_manifest.json'), JSON.stringify(manifest));

      const mockLlm: LLMProvider = {
        generateText: vi.fn(),
        generateObject: vi.fn(),
      };
      const mockImageProvider = {
        generateImage: vi.fn().mockResolvedValue(Buffer.from('montage_generated_frame')),
        editMannequin: vi.fn().mockResolvedValue(Buffer.from('should_not_be_used')),
      };

      const orchestrator = new DirectorOrchestrator(mockLlm, mockImageProvider as any, undefined, undefined, {
        outputDir: tmpBase,
        movieId,
        optimizePrompts: false,
        qaEnabled: false,
      });

      const editShotSpy = vi.spyOn(MannequinEditor.prototype, 'editShot');

      const existing3D = await (orchestrator as any).collectExisting3DSetPropIds(sequence, manifest);
      expect(existing3D.has('GILDED_RIPPLE_FRAME')).toBe(false);

      await orchestrator.generateStyle(sequence, manifest, { forceRender: true });

      expect(editShotSpy).not.toHaveBeenCalled();
      expect(mockImageProvider.generateImage).toHaveBeenCalledTimes(1);
      const genOpts = mockImageProvider.generateImage.mock.calls[0][1];
      expect(genOpts.aspectRatio).toBe('16:9');
      expect(Object.keys(genOpts.labeledImages || {})).toEqual(
        expect.arrayContaining(['CHARACTER_MARCUS_BELL', 'PROP_GILDED_RIPPLE_FRAME'])
      );
      expect(manifest.shots[0].styled_path).toBe('shots/shot_023/styled_base.png');
    } finally {
      await fs.rm(tmpBase, { recursive: true, force: true });
    }
  });

  it('stages dedicated 3D flashback sets in 3D, keeps &MOTIF inserts as montage, stamps V.O. off_screen, and prevents frame-set false positives', () => {
    const fullMeta: any = {
      characters: [
        { id: 'TARIQ', dna_prompt: 'Tariq DNA', presence: 'on_camera' },
        { id: 'NADIA', dna_prompt: 'Nadia DNA', presence: 'on_camera' },
        { id: 'MARCUS', dna_prompt: 'Marcus DNA', presence: 'flashback_only' },
      ],
      locations: [],
      props: [
        { id: 'ARCHIVE_BOX', prompt: 'Banker box', placement: { zone: 'reading_desk_zone' } },
      ],
      motifs: [
        { id: 'RED_TAMPER_SEAL', dna: 'Split crimson tamper seal' },
      ],
      zones: [
        { id: 'presenter_zone', posture: 'standing', furniture: 'podium', facing: 'south' },
        { id: 'detective_desk_1_zone', posture: 'seated', furniture: 'desk chair', facing: 'south' },
        { id: 'reading_desk_zone', posture: 'seated', furniture: 'desk chair', facing: 'north' },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. BRIEFING ROOM - DAY',
          standing_set_id: 'municipal_police_briefing_room',
          beats: [
            {
              beat_id: 'tariq_moral_misstep',
              blocking: [
                { character: 'TARIQ', start_zone: 'presenter_zone', posture: 'standing' },
                { character: 'NADIA', start_zone: 'detective_desk_1_zone', posture: 'seated' },
              ],
              characters: ['TARIQ', 'NADIA'],
              props: [],
              dialogue: [{ speaker_id: 'TARIQ', text: 'He pulled that box on his own.', line: 10 }],
              action_blocks: ['Tariq grips the podium.'],
            },
          ],
        },
        {
          scene_id: 'scene_02',
          location_id: 'INT. RECORDS ARCHIVE - NIGHT (FLASHBACK)',
          standing_set_id: 'municipal_records_archive',
          beats: [
            {
              beat_id: 'plan_step_one_archive',
              directives: { mode: 'montage', veracity: 'embellished' },
              blocking: [
                { character: 'MARCUS', start_zone: 'reading_desk_zone', posture: 'seated' },
              ],
              characters: ['MARCUS'],
              props: ['ARCHIVE_BOX'],
              dialogue: [{ speaker_id: 'TARIQ', cue_extension: 'V.O.', off_screen: true, text: 'First, a clean pull.', line: 20 }],
              action_blocks: ['@MARCUS sits at {reading_desk_zone}.'],
            },
          ],
        },
      ],
    };

    const beatSetMap = new Map<string, string>([
      ['tariq_moral_misstep', 'municipal_police_briefing_room'],
      ['plan_step_one_archive', 'municipal_records_archive'],
    ]);
    const sm = new ContinuityStateMachine(
      fullMeta.scenes.flatMap((s: any) => s.beats),
      fullMeta.zones,
      fullMeta.props,
      fullMeta.characters,
      beatSetMap,
    );
    const frameState = sm.getState('tariq_moral_misstep')!;
    const flashbackState = sm.getState('plan_step_one_archive')!;
    expect(Array.from(frameState.actors.keys())).toEqual(['TARIQ', 'NADIA']);
    expect(Array.from(flashbackState.actors.keys())).toEqual(['MARCUS']);

    const sequence: any = {
      movie_id: 'ten-minute-tape-test',
      metadata: { title: 'Test', global_style: 'Cinematic' },
      characters: fullMeta.characters,
      locations: [],
      props: fullMeta.props,
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'INT. BRIEFING ROOM - DAY',
          standing_set_id: 'municipal_police_briefing_room',
          beats: [{ beat_id: 'tariq_moral_misstep', description: 'Tariq tries to scapegoat Marcus.' }],
          world_states: [
            {
              beat_id: 'tariq_moral_misstep',
              actors: {
                TARIQ: { character_id: 'TARIQ', zone: 'presenter_zone', posture: 'standing', props_held: [] },
                NADIA: { character_id: 'NADIA', zone: 'detective_desk_1_zone', posture: 'seated', props_held: [] },
              },
              props: {},
            },
          ],
          shots: [
            {
              shot_id: 'shot_052',
              beat: 'tariq_moral_misstep',
              shot_type: 'WS',
              subject: 'room.center',
              visual_details: 'Wide master shot: Tariq attempts to sacrifice his loyal investigator Marcus before press enters.',
            },
          ],
        },
        {
          scene_id: 'scene_02',
          location_id: 'INT. RECORDS ARCHIVE - NIGHT (FLASHBACK)',
          standing_set_id: 'municipal_records_archive',
          beats: [{ beat_id: 'plan_step_one_archive', description: 'Marcus pulls archive box.' }],
          world_states: [
            {
              beat_id: 'plan_step_one_archive',
              actors: {
                MARCUS: { character_id: 'MARCUS', zone: 'reading_desk_zone', posture: 'seated', props_held: [] },
              },
              props: {},
            },
          ],
          shots: [
            {
              shot_id: 'shot_027',
              beat: 'plan_step_one_archive',
              shot_type: 'WS',
              subject: 'MARCUS',
              is_montage: true,
              montage_characters: ['MARCUS'],
              visual_details: 'Wide shot of Marcus seated at reading desk.',
              dialogue: { speaker_id: 'TARIQ', text: 'First, a clean pull.', emotion: 'brisk' },
            },
            {
              shot_id: 'shot_028',
              beat: 'plan_step_one_archive',
              shot_type: 'INSERT',
              subject: 'RED_TAMPER_SEAL',
              visual_details: 'Close insert on split crimson seal.',
            },
          ],
        },
      ],
    };

    normalizeMontageMetadataInSequence(sequence, fullMeta);

    // 1. Present-day briefing room WS mentioning "Marcus" in prose stays non-montage
    expect(sequence.scenes[0].shots[0].is_montage).toBeUndefined();
    // 2. Dedicated 3D flashback character shot clears is_montage and stamps dialogue.off_screen
    expect(sequence.scenes[1].shots[0].is_montage).toBeUndefined();
    expect(sequence.scenes[1].shots[0].montage_characters).toBeUndefined();
    expect(sequence.scenes[1].shots[0].dialogue.off_screen).toBe(true);
    // 3. Pure &MOTIF insert inside flashback scene remains set-free is_montage
    expect(sequence.scenes[1].shots[1].is_montage).toBe(true);
    expect(sequence.scenes[1].shots[1].motifs).toEqual(['RED_TAMPER_SEAL']);

    // 4. Re-running without fullMeta (director-orchestrator path) preserves identical classification
    normalizeMontageMetadataInSequence(sequence);
    expect(sequence.scenes[0].shots[0].is_montage).toBeUndefined();
    expect(sequence.scenes[1].shots[0].is_montage).toBeUndefined();
    expect(sequence.scenes[1].shots[1].is_montage).toBe(true);
  });
});
