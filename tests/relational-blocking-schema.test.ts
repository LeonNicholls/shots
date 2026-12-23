import { describe, it, expect } from 'vitest';
import { RelationalBlockingSchema } from '../src/schemas/relational-blocking';

describe('RelationalBlockingSchema', () => {
  const validRelationalBlocking = {
    scene_id: 'SCENE_01',
    beats: [],
    room: {
      size_m: [10, 10, 4],
      wall_anchors: {
        north: ['velvet booth seating', 'abstract paintings'],
        south: ['floor-to-ceiling window'],
        east: ['wood-paneled service door', 'wine rack'],
        west: ['framed mirrors', 'bronze sconces']
      },
      loc_tag: 'upscale dimly-lit restaurant, white linen tablecloths...'
    },
    furniture: [
      {
        id: 'table_1',
        asset: 'dining_table',
        anchor: 'room.center',
        yaw_deg: 0
      },
      {
        id: 'chair_S',
        asset: 'dining_chair',
        anchor: 'table_1.seat_S1',
        face: 'table_1'
      }
    ],
    actors: [
      {
        id: 'SARAH',
        posture: 'seated_at_table',
        seated_on: 'chair_S',
        table: 'table_1',
        gaze: 'table_1.surface',
        acting_note: 'shoulders hunched, devastated, simmering anger'
      }
    ],
    hand_props: [
      {
        id: 'cake_1',
        asset: 'cake',
        on: 'table_1.surface',
        offset_local: [0, 0, 0]
      }
    ],
    lighting: [
      {
        id: 'pendant_1',
        asset: 'pendant_anchor',
        anchor: 'room.ceiling_center'
      }
    ],
    shots: [
      {
        shot_id: 'SHOT_001',
        shot_type: 'WS',
        subject: 'table_1',
        framing: 'full_body',
        angle: '3q_frontal_left',
        height: 'eye_level',
        lens_mm: 35
      }
    ]
  };

  it('should validate a correct relational blocking JSON', () => {
    const result = RelationalBlockingSchema.safeParse(validRelationalBlocking);
    expect(result.success).toBe(true);
  });

  it('should fail on invalid posture', () => {
    const invalid = JSON.parse(JSON.stringify(validRelationalBlocking));
    invalid.actors[0].posture = 'dancing';
    const result = RelationalBlockingSchema.safeParse(invalid);
    expect(result.success).toBe(false);
  });

  it('should fail on invalid shot_type', () => {
    const invalid = JSON.parse(JSON.stringify(validRelationalBlocking));
    invalid.shots[0].shot_type = 'EXTREME_ZOOM';
    const result = RelationalBlockingSchema.safeParse(invalid);
    expect(result.success).toBe(false);
  });

  it('should fail on missing required fields for seated_at_table', () => {
    const invalid = JSON.parse(JSON.stringify(validRelationalBlocking));
    delete invalid.actors[0].table;
    const result = RelationalBlockingSchema.safeParse(invalid);
    expect(result.success).toBe(false);
  });

  it('should validate anchor reference string format', () => {
    const invalid = JSON.parse(JSON.stringify(validRelationalBlocking));
    invalid.furniture[1].anchor = 'invalid_anchor_format'; 
    // This might be hard to catch with pure Zod without custom refinement, 
    // but the spec says <entity_id>.<snap_name> or room.<reserved>
    const result = RelationalBlockingSchema.safeParse(invalid);
    // Assuming we implement a regex check
    expect(result.success).toBe(false);
  });

  it('should fail on circular dependency in furniture anchors', () => {
    const invalid = JSON.parse(JSON.stringify(validRelationalBlocking));
    invalid.furniture = [
      {
        id: 'A',
        asset: 'dining_table',
        anchor: 'B.seat_N1'
      },
      {
        id: 'B',
        asset: 'dining_chair',
        anchor: 'A.seat_S1'
      }
    ];
    const result = RelationalBlockingSchema.safeParse(invalid);
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.error.issues[0].message).toContain('Circular dependency detected');
    }
  });

  it('should validate correctly when beats are defined and shots reference them', () => {
    const validWithBeats = JSON.parse(JSON.stringify(validRelationalBlocking));
    validWithBeats.beats = [
      {
        beat_id: 'beat_01',
        description: 'Sarah at the table',
        actors: [
          { id: 'SARAH', posture: 'seated_at_table', zone: 'chair_S', face: 'MARK' }
        ]
      }
    ];
    validWithBeats.shots[0].beat = 'beat_01';
    const result = RelationalBlockingSchema.safeParse(validWithBeats);
    expect(result.success).toBe(true);
  });

  it('should fail if a shot references a beat but the global beats array is missing or empty', () => {
    const invalid = JSON.parse(JSON.stringify(validRelationalBlocking));
    invalid.shots[0].beat = 'beat_01';
    // global beats is missing
    const resultMissing = RelationalBlockingSchema.safeParse(invalid);
    expect(resultMissing.success).toBe(false);
    expect(resultMissing.error?.issues[0].message).toContain('At least one shot references a \'beat\'');

    // global beats is empty
    invalid.beats = [];
    const resultEmpty = RelationalBlockingSchema.safeParse(invalid);
    expect(resultEmpty.success).toBe(false);
    expect(resultEmpty.error?.issues[0].message).toContain('At least one shot references a \'beat\'');
  });

  it('should fail if a shot references a beat that does not exist in the global beats array', () => {
    const invalid = JSON.parse(JSON.stringify(validRelationalBlocking));
    invalid.beats = [
      {
        beat_id: 'beat_01',
        description: 'First beat',
        actors: []
      }
    ];
    invalid.shots[0].beat = 'beat_02'; // Doesn't exist
    const result = RelationalBlockingSchema.safeParse(invalid);
    expect(result.success).toBe(false);
    expect(result.error?.issues[0].message).toContain("references beat 'beat_02' which does not exist in the global 'beats' array");
  });

  it('should fail if a shot references a beat and contains shot-specific actors overrides', () => {
    const invalid = JSON.parse(JSON.stringify(validRelationalBlocking));
    invalid.beats = [
      {
        beat_id: 'beat_01',
        description: 'First beat',
        actors: []
      }
    ];
    invalid.shots[0].beat = 'beat_01';
    invalid.shots[0].actors = [
      {
        id: 'SARAH',
        posture: 'standing'
      }
    ];
    const result = RelationalBlockingSchema.safeParse(invalid);
    expect(result.success).toBe(false);
    expect(result.error?.issues[0].message).toContain("must not define shot-specific 'actors' overrides");
  });

  it('should fail if there are duplicate beat IDs in the global beats array', () => {
    const invalid = JSON.parse(JSON.stringify(validRelationalBlocking));
    invalid.beats = [
      {
        beat_id: 'beat_01',
        description: 'First beat',
        actors: []
      },
      {
        beat_id: 'beat_01', // Duplicate ID
        description: 'Second beat',
        actors: []
      }
    ];
    const result = RelationalBlockingSchema.safeParse(invalid);
    expect(result.success).toBe(false);
    expect(result.error?.issues[0].message).toContain("Duplicate beat_id 'beat_01' found in beats");
  });
});

