import { describe, it, expect, vi } from 'vitest';
import { ShotValidator, ShotForValidation } from '../src/pipeline/shot-validator';
import { ContinuityStateMachine } from '../src/pipeline/continuity-state';
import { CoverageValidator } from '../src/pipeline/coverage-validator';
import { MannequinEditor } from '../src/pipeline/mannequin-editor';
import { buildDirectorVideoPrompt, extractLimbOnlyDnaSummary } from '../src/pipeline/director-orchestrator';
import { sanitizeZeroCharacterStillLifePrompt } from '../src/pipeline/prompt-optimizer';
import { sanitizeZeroHumanPromptForDistilledCFG1 } from '../src/pipeline/providers/comfy-video-provider';
import { VideoModel } from '../src/types/video-model';
import { LLMProvider } from '../src/types/providers';

function buildInterrogationStateMachine() {
  return new ContinuityStateMachine(
    [
      {
        beat_id: 'beat_1',
        blocking: [
          { character: 'PRIYA', start_zone: 'detective_seat_zone', posture: 'seated' },
          { character: 'BEN', start_zone: 'suspect_seat_zone', posture: 'seated', action: '$SIGNING_PEN' },
        ],
      },
    ] as any,
    [
      { id: 'detective_seat_zone', posture: 'seated', furniture: 'Metal chair' },
      { id: 'suspect_seat_zone', posture: 'seated', furniture: 'Metal chair' },
    ] as any,
    [
      { id: 'CONFESSION_SHEET', prompt: 'Typed confession sheet on table', placement: { zone: 'suspect_seat_zone' } },
      { id: 'LEATHER_SATCHEL', prompt: 'Weathered brown leather satchel beside chair', placement: { zone: 'suspect_seat_zone' } },
      { id: 'TOURBILLON_POUCH', prompt: 'Black velvet watch pouch on tabletop', placement: { zone: 'suspect_seat_zone' } },
      { id: 'SIGNING_PEN', prompt: 'Matte black ballpoint signing pen', placement: { character: 'BEN' } },
    ] as any,
  );
}

describe('Insert & Character Hand Shot Pipeline (Approach 1 + Light Approach 2)', () => {
  it('ShotValidator enforces Approach 1 + interacting_characters triage across loose_like_gravel patterns', async () => {
    const stateMachine = buildInterrogationStateMachine();
    const characterIds = ['PRIYA', 'BEN'];
    const propIds = ['CONFESSION_SHEET', 'LEATHER_SATCHEL', 'TOURBILLON_POUCH', 'SIGNING_PEN'];
    const setPropIds = ['CONFESSION_SHEET', 'LEATHER_SATCHEL', 'TOURBILLON_POUCH'];
    const propPrompts = [
      { id: 'CONFESSION_SHEET', prompt: 'Typed confession sheet on table', placement: { zone: 'suspect_seat_zone' } },
      { id: 'LEATHER_SATCHEL', prompt: 'Weathered brown leather satchel beside chair', placement: { zone: 'suspect_seat_zone' } },
      { id: 'TOURBILLON_POUCH', prompt: 'Black velvet watch pouch on tabletop', placement: { zone: 'suspect_seat_zone' } },
      { id: 'SIGNING_PEN', prompt: 'Matte black ballpoint signing pen', placement: { character: 'BEN' } },
    ];
    const validator = new ShotValidator(
      characterIds,
      propIds,
      stateMachine,
      undefined,
      new Set(['beat_1']),
      propPrompts,
      ['interrogation_room'],
      ['detective_seat_zone', 'suspect_seat_zone'],
      setPropIds,
    );

    const shots: ShotForValidation[] = [
      // shot_055: character-subject INSERT -> MCU (50mm) on PRIYA
      {
        shot_id: 'shot_055',
        beat: 'beat_1',
        shot_type: 'INSERT',
        camera_movement: 'static',
        visual_details: "Tight tabletop insert: PRIYA's knuckles rest motionless against the dark steel tabletop.",
        dramatic_intent: 'Measure Priya’s restrained tension.',
        subject: 'PRIYA',
        target_duration_seconds: 2.5,
        director_priority: 'should',
      },
      // shot_035: held_by:BEN prop with incidental "beside confession sheet" -> MCU (50mm) on BEN
      {
        shot_id: 'shot_035',
        beat: 'beat_1',
        shot_type: 'INSERT',
        camera_movement: 'static',
        visual_details: "Macro tabletop insert beside confession sheet: BEN's thumb rubs over matte-black barrel.",
        dramatic_intent: 'Reveal Ben’s tic.',
        subject: 'SIGNING_PEN',
        target_duration_seconds: 2.5,
        director_priority: 'should',
      },
      // shot_059: held_by:BEN prop manipulated on placed CONFESSION_SHEET by PRIYA + BEN -> re-anchor CONFESSION_SHEET + interacting_characters
      {
        shot_id: 'shot_059',
        beat: 'beat_1',
        shot_type: 'INSERT',
        camera_movement: 'static',
        visual_details: "Macro tabletop insert across confession sheet: PRIYA's gypsum-smudged fingers close over BEN's fingers on the signing pen clear of the signature block.",
        dramatic_intent: 'Shared refusal.',
        subject: 'SIGNING_PEN',
        target_duration_seconds: 3.5,
        director_priority: 'must',
      },
      // shot_006: placed prop INSERT with single character limb contact
      {
        shot_id: 'shot_006',
        beat: 'beat_1',
        shot_type: 'INSERT',
        camera_movement: 'static',
        visual_details: "High-angle tabletop insert: BEN's splayed fingertips press into the upper margin of confession sheet.",
        dramatic_intent: 'Tactile grounding.',
        subject: 'CONFESSION_SHEET',
        target_duration_seconds: 2.0,
        director_priority: 'should',
      },
      // shot_016: pure 0-human prop still life
      {
        shot_id: 'shot_016',
        beat: 'beat_1',
        shot_type: 'INSERT',
        camera_movement: 'static',
        visual_details: 'Tight macro tabletop insert under institutional overhead light: dark tourbillon pouch rests centered beside stainless tray.',
        dramatic_intent: 'Present the evidence.',
        subject: 'TOURBILLON_POUCH',
        target_duration_seconds: 2.5,
        director_priority: 'should',
      },
      // shot_027: legacy synthetic CoverageValidator boilerplate cleanup -> 0-human cutaway
      {
        shot_id: 'shot_027',
        beat: 'beat_1',
        shot_type: 'INSERT',
        camera_movement: 'static',
        visual_details: 'Insert close-up shot of clear zipper pocket with tweezers as PRIYA interacts with, touches, or points towards it.',
        dramatic_intent: 'Evidence cutaway.',
        subject: 'LEATHER_SATCHEL',
        target_duration_seconds: 2.0,
        director_priority: 'could',
      },
    ];

    const res = await validator.validate(shots);
    const byId = new Map(res.shots.map(s => [s.shot_id, s]));

    expect(byId.get('shot_055')?.shot_type).toBe('MCU');
    expect(byId.get('shot_055')?.subject).toBe('PRIYA');
    expect(byId.get('shot_055')?.lens_mm).toBe(50);
    expect((byId.get('shot_055') as any)?.interacting_characters).toBeUndefined();

    expect(byId.get('shot_035')?.shot_type).toBe('MCU');
    expect(byId.get('shot_035')?.subject).toBe('BEN');
    expect(byId.get('shot_035')?.lens_mm).toBe(50);
    expect((byId.get('shot_035') as any)?.interacting_characters).toBeUndefined();

    expect(byId.get('shot_059')?.shot_type).toBe('INSERT');
    expect(byId.get('shot_059')?.subject).toBe('CONFESSION_SHEET');
    expect((byId.get('shot_059') as any)?.interacting_characters).toEqual(['PRIYA', 'BEN']);

    expect(byId.get('shot_006')?.shot_type).toBe('INSERT');
    expect((byId.get('shot_006') as any)?.interacting_characters).toEqual(['BEN']);

    expect(byId.get('shot_016')?.shot_type).toBe('INSERT');
    expect((byId.get('shot_016') as any)?.interacting_characters).toBeUndefined();

    expect(byId.get('shot_027')?.shot_type).toBe('INSERT');
    expect(byId.get('shot_027')?.visual_details).not.toMatch(/interacts with,\s*touches/i);
    expect((byId.get('shot_027') as any)?.interacting_characters).toBeUndefined();
  });

  it('CoverageValidator Area 10 skips held_by props and emits clean 0-human cutaways for placed props', async () => {
    const llm: LLMProvider = {
      generateText: vi.fn().mockResolvedValue('Mock'),
      generateObject: vi.fn().mockResolvedValue({
        evaluations: [
          {
            beat_id: 'beat_01',
            backup_shot_id: 'shot_001',
            cutaway_shot_id: 'shot_002',
            subjective_notes: 'Covered',
          },
        ],
      }),
    };
    const stateMachine = new ContinuityStateMachine(
      [
        {
          beat_id: 'beat_01',
          blocking: [
            { character: 'SARAH', start_zone: 'desk_zone', posture: 'seated', props_held: ['SIGNING_PEN'] },
            { character: 'MARK', start_zone: 'desk_zone', posture: 'seated' },
          ],
        },
      ] as any,
      [{ id: 'desk_zone', posture: 'seated', furniture: 'Mahogany desk' }] as any,
      [
        { id: 'CONTRACT_FILE', prompt: 'Legal contract folder', placement: { zone: 'desk_zone' } },
        { id: 'SIGNING_PEN', prompt: 'Silver fountain pen', placement: { held_by: 'SARAH' } },
      ] as any,
    );
    const sequence: any = {
      movie_id: 'cov_insert_test',
      metadata: { title: 'Test', global_style: 'Noir' },
      characters: [
        { id: 'SARAH', dna_prompt: 'Sarah DNA', voice_ref_wav: 'sarah.wav' },
        { id: 'MARK', dna_prompt: 'Mark DNA', voice_ref_wav: 'mark.wav' },
      ],
      locations: [{ id: 'office', location_prompt: 'Office' }],
      props: [
        { id: 'CONTRACT_FILE', prompt: 'Legal contract folder' },
        { id: 'SIGNING_PEN', prompt: 'Silver fountain pen' },
      ],
      scenes: [
        {
          scene_id: 'scene_01',
          location_id: 'office',
          situational_setup: 'Desk confrontation.',
          relational_blocking: {
            scene_id: 'scene_01',
            room: { size_m: [5, 5, 3], wall_anchors: { north: [], south: [], east: [], west: [] }, loc_tag: 'office' },
            beats: [
              {
                beat_id: 'beat_01',
                blocking: [
                  { character: 'SARAH', start_zone: 'desk_zone', posture: 'seated', props_held: ['SIGNING_PEN'] },
                  { character: 'MARK', start_zone: 'desk_zone', posture: 'seated' },
                ],
              },
            ],
          },
          shots: [
            {
              shot_id: 'shot_001',
              beat: 'beat_01',
              shot_type: 'MCU',
              camera_movement: 'static',
              subject: 'SARAH',
              target_duration_seconds: 3.5,
              visual_details: 'SARAH slides CONTRACT_FILE across the desk while holding SIGNING_PEN.',
              dramatic_intent: 'Confrontation.',
              dialogue: { speaker_id: 'SARAH', text: 'Look closely.', emotion: 'calm' },
              director_priority: 'must',
            },
            {
              shot_id: 'shot_002',
              beat: 'beat_01',
              shot_type: 'MS',
              camera_movement: 'static',
              subject: 'MARK',
              target_duration_seconds: 3.0,
              visual_details: 'MARK looks down toward the desk.',
              dramatic_intent: 'Reaction.',
              director_priority: 'should',
            },
          ],
        },
      ],
    };

    const validator = new CoverageValidator(llm, undefined, stateMachine);
    const result = await validator.validate(sequence);
    const allShots = result.sequence.scenes[0].shots;
    expect(allShots.some(s => s.subject === 'SIGNING_PEN')).toBe(false);
    const contractInsert = allShots.find(s => s.subject === 'CONTRACT_FILE' && s.shot_type === 'INSERT');
    expect(contractInsert).toBeDefined();
    expect(contractInsert!.visual_details).toBe('Close-up insert detail shot of contract file resting in position.');
    expect(contractInsert!.visual_details).not.toMatch(/interacts with, touches, or points towards it/i);
  });

  it('MannequinEditor.editShot runs Step 0 plate then sequential limb composites without character QA', async () => {
    const editCalls: Array<{ inputRefsCount: number; prompt: string }> = [];
    const mockImageProvider: any = {
      editMannequin: vi.fn().mockImplementation(async (_img: Buffer, refs: Buffer[], prompt: string) => {
        editCalls.push({ inputRefsCount: refs.length, prompt });
        return Buffer.from(`step_${editCalls.length}`);
      }),
    };
    const mockQaGate: any = {
      inspectCharacterReplacement: vi.fn().mockResolvedValue({ passed: true, defects: [] }),
    };
    const editor = new MannequinEditor(mockImageProvider, undefined, undefined, mockQaGate);

    const sequence: any = {
      characters: [
        { id: 'PRIYA', dna_prompt: '38yo detective, charcoal wool blazer, warm olive skin' },
        { id: 'BEN', dna_prompt: '42yo horologist, beige corduroy overshirt, brass-stained fingers' },
      ],
      props: [{ id: 'CONFESSION_SHEET', prompt: 'Typed confession sheet on metal table' }],
    };
    const scene: any = { scene_id: 'scene_01', location_id: 'interrogation_room' };
    const shot: any = {
      shot_id: 'shot_059',
      shot_type: 'INSERT',
      subject: 'CONFESSION_SHEET',
      visual_details: "Macro tabletop insert across confession sheet: PRIYA's fingers close over BEN's fingers on the pen clear of the signature block.",
      interacting_characters: ['PRIYA', 'BEN'],
    };
    const blenderMeta: any = {
      camera: { name: 'CAM_INSERT_CONFESSION_SHEET', focal_length_mm: 85 },
      characters_in_frame: [],
      props_in_frame: [{ prop_id: 'CONFESSION_SHEET', screen_side: 'center' }],
      offscreen_character_directions: {
        PRIYA: { screen_edge: 'top_left', posture: 'standing' },
        BEN: { screen_edge: 'bottom_right', posture: 'seated' },
      },
    };
    const sheets = new Map<string, Buffer>([
      ['PRIYA', Buffer.from('priya-sheet')],
      ['BEN', Buffer.from('ben-sheet')],
    ]);

    const output = await editor.editShot(Buffer.from('raw-beauty'), blenderMeta, scene, sequence, shot, sheets);
    expect(output.toString()).toBe('step_3');
    expect(editCalls).toHaveLength(3);
    // QA runs ONLY on Step 0 environment plate, NEVER on limb-composite passes (no id_pass mask exists for limbs)
    expect(mockQaGate.inspectCharacterReplacement).toHaveBeenCalledTimes(1);
    expect(mockQaGate.inspectCharacterReplacement.mock.calls[0][1].stepIndex).toBe(0);

    // Call 2 = PRIYA limb composite, Call 3 = BEN limb composite
    expect(editCalls[1].inputRefsCount).toBe(1);
    expect(editCalls[1].prompt).toContain('PRIYA');
    expect(editCalls[1].prompt).toContain('top-left edge');
    expect(editCalls[1].prompt).toMatch(/NEVER paint PRIYA's head, face/i);

    expect(editCalls[2].inputRefsCount).toBe(1);
    expect(editCalls[2].prompt).toContain('BEN');
    expect(editCalls[2].prompt).toContain('bottom-right edge');
    expect(editCalls[2].prompt).toContain('already-composited character limb');
  });

  it('buildDirectorVideoPrompt + optimizers preserve interacting limbs while pure 0-human INSERT stays stripped', () => {
    const sequence: any = {
      characters: [
        { id: 'PRIYA', dna_prompt: 'Olive-skinned detective wearing charcoal blazer' },
        { id: 'BEN', dna_prompt: 'Male horologist wearing beige corduroy shirt with brass-stained fingers' },
      ],
      props: [
        { id: 'CONFESSION_SHEET', prompt: 'Typed confession sheet' },
        { id: 'TOURBILLON_POUCH', prompt: 'Black velvet watch pouch' },
      ],
      scenes: [],
    };
    const scene: any = {
      scene_id: 'scene_01',
      location_id: 'police_interrogation_room',
      shots: [],
    };
    const limbShot: any = {
      shot_id: 'shot_059',
      beat: 'part4_voided_confession',
      shot_type: 'INSERT',
      camera_movement: 'static',
      target_duration_seconds: 3.5,
      subject: 'CONFESSION_SHEET',
      interacting_characters: ['PRIYA', 'BEN'],
      visual_details:
        "Macro tabletop insert across confession sheet: PRIYA's gypsum-smudged olive fingers close gently over BEN's brass-stained fingers clear of the signature block.",
    };

    const limbPrompt = buildDirectorVideoPrompt(limbShot, scene, sequence, {
      videoModel: VideoModel.LTX_2_5,
      charactersInFrame: [],
      propsInFrame: [{ prop_id: 'CONFESSION_SHEET', screen_side: 'center' }],
      offscreenCharacterDirections: {
        PRIYA: { screen_edge: 'top_left', posture: 'standing' },
        BEN: { screen_edge: 'bottom_right', posture: 'seated' },
      },
    });

    expect(limbPrompt).toContain('[MACRO PROP & LIMB INSERT');
    expect(limbPrompt).toContain('[CHARACTER LIMB INVENTORY]');
    expect(limbPrompt).toContain('[PROP INTERACTION & LIMB RESTRICTION]');
    expect(limbPrompt).toContain('top-left edge');
    expect(limbPrompt).toContain('bottom-right edge');
    expect(limbPrompt).toContain("PRIYA's gypsum-smudged olive fingers");
    expect(limbPrompt).not.toMatch(/\b0 HUMANS IN FRAME\b/i);
    expect(limbPrompt).not.toContain('[PROP INSERT MACRO FRAMING]');

    const afterStillLifeSanitizer = sanitizeZeroCharacterStillLifePrompt(limbPrompt, {
      shotType: 'INSERT',
      charactersInFrame: [],
      interactingCharacters: ['PRIYA', 'BEN'],
    });
    expect(afterStillLifeSanitizer).toBe(limbPrompt);

    const afterCfg1Sanitizer = sanitizeZeroHumanPromptForDistilledCFG1(limbPrompt);
    expect(afterCfg1Sanitizer).toContain("PRIYA's gypsum-smudged olive fingers");

    const pureStillShot: any = {
      shot_id: 'shot_016',
      beat: 'beat_1',
      shot_type: 'INSERT',
      camera_movement: 'static',
      target_duration_seconds: 2.5,
      subject: 'TOURBILLON_POUCH',
      visual_details: 'Tight macro tabletop insert: black velvet pouch sits centered beside coffee cup.',
    };
    const stillPrompt = buildDirectorVideoPrompt(pureStillShot, scene, sequence, {
      videoModel: VideoModel.LTX_2_5,
      charactersInFrame: [],
    });
    expect(stillPrompt).toContain('EXACT 0 HUMANS IN FRAME');
    expect(stillPrompt).toContain('[PROP INSERT MACRO FRAMING]');
  });

  it('prunes passive bystanders (DANIEL on shot_037 & shot_054) across ShotValidator, MannequinEditor limb compositing, and buildDirectorVideoPrompt, and separates colliding entry edges + shirtless phrasing for genuine 2-actor interactions', async () => {
    // 1. ShotValidator filters passive DANIEL out of explicit & inferred interacting_characters on shot_037 and shot_054
    const sm = new ContinuityStateMachine(
      [
        {
          beat_id: 'frozen_palm',
          blocking: [
            { character: 'ELENA', start_zone: 'bed_east_side', posture: 'seated' },
            { character: 'DANIEL', start_zone: 'bed_main', posture: 'seated' },
          ],
        },
        {
          beat_id: 'zero_slack',
          blocking: [
            { character: 'ELENA', start_zone: 'bed_east_side', posture: 'standing' },
            { character: 'DANIEL', start_zone: 'bed_main', posture: 'seated' },
          ],
        },
      ] as any,
      [
        { id: 'bed_main', posture: 'seated', furniture: 'Bed' },
        { id: 'bed_east_side', posture: 'standing', furniture: 'Bedside' },
      ] as any,
      [
        { id: 'GAUZE_PAD', prompt: 'White sterile 4x4 gauze pad', placement: { zone: 'bed_main' } },
        { id: 'ELASTIC_WRAP', prompt: 'Tan woven elastic bandage', placement: { zone: 'bed_main' } },
      ] as any
    );

    const validator = new ShotValidator(
      ['ELENA', 'DANIEL'],
      ['GAUZE_PAD', 'ELASTIC_WRAP'],
      sm,
      undefined,
      new Set(['frozen_palm', 'zero_slack']),
      [
        { id: 'GAUZE_PAD', prompt: 'White sterile 4x4 gauze pad', placement: { zone: 'bed_main' } },
        { id: 'ELASTIC_WRAP', prompt: 'Tan woven elastic bandage', placement: { zone: 'bed_main' } },
      ],
      ['suburban_primary_bedroom'],
      ['bed_main', 'bed_east_side'],
      ['GAUZE_PAD', 'ELASTIC_WRAP']
    );

    const valRes = await validator.validate([
      {
        shot_id: 'shot_037',
        beat: 'frozen_palm',
        shot_type: 'INSERT',
        camera_movement: 'static',
        subject: 'GAUZE_PAD',
        interacting_characters: ['ELENA', 'DANIEL'],
        visual_details:
          "Macro prop close-up on the crisp white gauze pad held flat against DANIEL's bruised bare sternum: ELENA's fingers and silver-ringed hand stay dead-still on the woven cotton, knuckles pale and rigid as Daniel's chest rises shallowly beneath her frozen palm.",
        dramatic_intent: 'Elena freezes in shock.',
        target_duration_seconds: 2.8,
        director_priority: 'must',
      } as any,
      {
        shot_id: 'shot_054',
        beat: 'zero_slack',
        shot_type: 'INSERT',
        camera_movement: 'static',
        subject: 'ELASTIC_WRAP',
        interacting_characters: ['ELENA', 'DANIEL'],
        visual_details:
          "Eye-level macro insert on the tan woven elastic wrap stretched drum-tight over gauze pad and purple-yellow rib bruising with zero slack as ELENA's thumbs forcefully snap both brushed-aluminum prong fastener clips into the taut weave.",
        dramatic_intent: 'Elena locks the bandage tight.',
        target_duration_seconds: 2.5,
        director_priority: 'must',
      } as any,
    ]);

    expect((valRes.shots[0] as any).interacting_characters).toEqual(['ELENA']);
    expect((valRes.shots[1] as any).interacting_characters).toEqual(['ELENA']);

    // 2. MannequinEditor skips passive DANIEL even when stale sequence JSON still lists ['ELENA', 'DANIEL']
    const editCalls: Array<{ prompt: string }> = [];
    const mockProvider: any = {
      editMannequin: vi.fn(async (_img: Buffer, _refs: Buffer[], prompt: string) => {
        editCalls.push({ prompt });
        return Buffer.from(`img_${editCalls.length}`);
      }),
    };
    const editor = new MannequinEditor(mockProvider);
    const seq: any = {
      characters: [
        { id: 'ELENA', dna_prompt: '37yo woman, forest-green knit cardigan' },
        { id: 'DANIEL', dna_prompt: '38yo man, shirtless from the waist up, warm olive-tan skin' },
      ],
      props: [
        { id: 'GAUZE_PAD', prompt: 'White sterile 4x4 gauze pad' },
        { id: 'CONFESSION_SHEET', prompt: 'Typed sheet' },
      ],
    };
    const scene: any = { scene_id: 's1', location_id: 'suburban_primary_bedroom' };
    const sheets = new Map<string, Buffer>([
      ['ELENA', Buffer.from('elena-sheet')],
      ['DANIEL', Buffer.from('daniel-sheet')],
    ]);

    await editor.editShot(
      Buffer.from('raw-plate'),
      {
        camera: { name: 'CAM_INSERT_GAUZE_PAD', focal_length_mm: 85 },
        characters_in_frame: [],
        props_in_frame: [{ prop_id: 'GAUZE_PAD', screen_side: 'center' }],
        offscreen_character_directions: {
          ELENA: { screen_edge: 'bottom_left', posture: 'sitting' },
          DANIEL: { screen_edge: 'bottom_left', posture: 'sitting' },
        },
      },
      scene,
      seq,
      {
        shot_id: 'shot_037',
        shot_type: 'INSERT',
        subject: 'GAUZE_PAD',
        interacting_characters: ['ELENA', 'DANIEL'],
        visual_details:
          "Macro prop close-up on the crisp white gauze pad held flat against DANIEL's bruised bare sternum: ELENA's fingers and silver-ringed hand stay dead-still on the woven cotton, knuckles pale and rigid as Daniel's chest rises shallowly beneath her frozen palm.",
      } as any,
      sheets
    );

    // Step 0 plate + ONLY Step 1 ELENA limb composite (never DANIEL)
    expect(editCalls).toHaveLength(2);
    expect(editCalls[1].prompt).toContain('ELENA');
    expect(editCalls[1].prompt).not.toContain('add ONLY DANIEL');

    // 3. Genuine 2-character interaction with colliding bottom_left edges gets distinct edges + shirtless bare forearm wording
    editCalls.length = 0;
    await editor.editShot(
      Buffer.from('raw-plate-2p'),
      {
        camera: { name: 'CAM_INSERT_GAUZE_PAD', focal_length_mm: 85 },
        characters_in_frame: [],
        props_in_frame: [{ prop_id: 'GAUZE_PAD', screen_side: 'center' }],
        offscreen_character_directions: {
          ELENA: { screen_edge: 'bottom_left', posture: 'sitting' },
          DANIEL: { screen_edge: 'bottom_left', posture: 'sitting' },
        },
      },
      scene,
      seq,
      {
        shot_id: 'shot_2p_real',
        shot_type: 'INSERT',
        subject: 'GAUZE_PAD',
        interacting_characters: ['ELENA', 'DANIEL'],
        visual_details:
          "Macro close-up: ELENA's fingers press the gauze pad while DANIEL's bare fingers steady the far corner.",
      } as any,
      sheets
    );

    expect(editCalls).toHaveLength(3);
    expect(editCalls[1].prompt).toContain('bottom-left edge');
    expect(editCalls[2].prompt).toContain('bottom-right edge');
    expect(editCalls[2].prompt).toContain('without severing, overlapping, or replacing the existing wrist/forearm or stacking a duplicate hand of the same handedness');
    expect(editCalls[2].prompt).toContain('bare wrist/forearm (shirtless — NO shirt sleeve or cuff)');

    // 4. buildDirectorVideoPrompt also drops passive DANIEL on shot_037
    const vidPrompt = buildDirectorVideoPrompt(
      {
        shot_id: 'shot_037',
        beat: 'frozen_palm',
        shot_type: 'INSERT',
        camera_movement: 'static',
        target_duration_seconds: 2.8,
        subject: 'GAUZE_PAD',
        interacting_characters: ['ELENA', 'DANIEL'],
        visual_details:
          "Macro prop close-up on the crisp white gauze pad held flat against DANIEL's bruised bare sternum: ELENA's fingers and silver-ringed hand stay dead-still on the woven cotton, knuckles pale and rigid as Daniel's chest rises shallowly beneath her frozen palm.",
      } as any,
      scene,
      seq,
      {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: [],
        propsInFrame: [{ prop_id: 'GAUZE_PAD', screen_side: 'center' }],
        offscreenCharacterDirections: {
          ELENA: { screen_edge: 'bottom_left', posture: 'sitting' },
          DANIEL: { screen_edge: 'bottom_left', posture: 'sitting' },
        },
      }
    );

    const invMatch = vidPrompt.match(/\[CHARACTER LIMB INVENTORY\][^\n]*(?:\n-\s*[^\n]+)*/);
    expect(invMatch?.[0]).toContain('ELENA');
    expect(invMatch?.[0]).not.toMatch(/^\s*-\s*DANIEL\b/m);
  });

  it('extractLimbOnlyDnaSummary and buildDirectorVideoPrompt strip face/hair/eye DNA and legacy dining boilerplate on shot_037', () => {
    const elenaDna =
      "37-year-old Caucasian woman, 5'6\", lean sharp-shouldered build, pale freckled skin, auburn-copper hair pulled back in a loose low clip with stray strands framing observant hazel eyes, composed posture, wearing a deep forest-green knit cardigan with sleeves pushed to the forearms over a cream ribbed tank top, dark charcoal tailored slacks, dark socks, and a thin silver wedding band.";
    const danielDna =
      "38-year-old Korean-American man, 5'11\", broad-shouldered stocky commercial driver's build, warm olive-tan skin, cropped jet-black hair, faint dark stubble, tired dark brown eyes, shirtless from the waist up with deep purple-yellow seatbelt bruising and raw adhesive marks along his lower left ribcage, wearing heather-gray drawstring cotton sweatpants, bare feet, and a plain gold wedding band.";

    const elenaLimb = extractLimbOnlyDnaSummary(elenaDna);
    expect(elenaLimb).toContain('pale freckled skin');
    expect(elenaLimb).toContain('forest-green knit cardigan with sleeves pushed to the forearms');
    expect(elenaLimb).toContain('thin silver wedding band');
    expect(elenaLimb).not.toMatch(/auburn-copper|hair|hazel eyes|observant|37-year-old|Caucasian|woman|posture/i);

    const danielLimb = extractLimbOnlyDnaSummary(danielDna);
    expect(danielLimb).toContain('bare hand and bare forearm (shirtless, no shirt sleeve)');
    expect(danielLimb).toContain('warm olive-tan skin');
    expect(danielLimb).toContain('plain gold wedding band');
    expect(danielLimb).not.toMatch(/cropped jet-black hair|stubble|brown eyes|ribcage|Korean-American/i);

    const seq: any = {
      characters: [
        { id: 'ELENA', dna_prompt: elenaDna },
        { id: 'DANIEL', dna_prompt: danielDna },
      ],
      props: [{ id: 'GAUZE_PAD', prompt: 'White sterile 4x4 gauze pad' }],
      locations: [{ id: 'SUBURBAN_PRIMARY_BEDROOM', location_prompt: 'Suburban bedroom at night.' }],
    };
    const scene: any = { scene_id: 'scene_01', location_id: 'SUBURBAN_PRIMARY_BEDROOM' };
    const vidPrompt = buildDirectorVideoPrompt(
      {
        shot_id: 'shot_037',
        beat: 'frozen_palm',
        shot_type: 'INSERT',
        camera_movement: 'static',
        target_duration_seconds: 2.8,
        subject: 'GAUZE_PAD',
        interacting_characters: ['ELENA'],
        visual_details:
          "Macro prop close-up on the crisp white gauze pad: ELENA's fingers and silver-ringed hand stay dead-still on the woven cotton.",
      } as any,
      scene,
      seq,
      {
        videoModel: VideoModel.LTX_2_5,
        charactersInFrame: [],
        propsInFrame: [{ prop_id: 'GAUZE_PAD', screen_side: 'center' }],
        offscreenCharacterDirections: {
          ELENA: { screen_edge: 'bottom_left', posture: 'sitting' },
        },
      }
    );

    expect(vidPrompt).toContain('pale freckled skin');
    expect(vidPrompt).toContain('thin silver wedding band');
    expect(vidPrompt).not.toMatch(/auburn-copper|hazel eyes|observant/i);
    expect(vidPrompt).toContain("ONLY ELENA's single interacting limb (bottom-left edge)");
    expect(vidPrompt).not.toMatch(/chair armrests|dining furniture|sideboard surfaces|silver tray|at the table/i);
  });
});
