import { describe, it, expect } from 'vitest';
import { SceneBibleSchema } from '../src/schemas/movie-document';

describe('SceneBibleSchema', () => {
  const validSceneBible = {
    set_id: 'diner_night_int_v1',
    loc_tag: '1970s chrome diner, red vinyl booths, amber pendant lights, rain on windows, neon EATS sign camera-left',
    axes: { x: 'east', y: 'north', z: 'up' },
    room_size_m: [8.0, 5.0, 3.2],
    axis_of_action: {
      actor_a: 'Maya',
      actor_b: 'Eli',
      side_for_coverage: 'south'
    },
    wall_anchors: {
      north: ['red_vinyl_booths', 'chrome_pendant_lights'],
      east: ['rain_streaked_window', 'blue_neon_open_sign'],
      south: ['glass_entrance_door', 'pie_case'],
      west: ['stainless_counter', 'coffee_machine', 'jukebox']
    },
    cast: [
      {
        id: 'Maya',
        position_m: [3.2, 2.5, 0.0],
        facing: 'east',
        wardrobe: 'charcoal_coat',
        prop: 'white_mug_right_hand'
      },
      {
        id: 'Eli',
        position_m: [4.8, 2.5, 0.0],
        facing: 'west',
        wardrobe: 'tan_jacket',
        prop: 'notebook_on_table'
      }
    ]
  };

  it('should validate a correct SceneBible JSON object', () => {
    const result = SceneBibleSchema.safeParse(validSceneBible);
    expect(result.success).toBe(true);
  });

  it('should fail if set_id is missing', () => {
    const invalid = { ...validSceneBible };
    delete (invalid as any).set_id;
    const result = SceneBibleSchema.safeParse(invalid);
    expect(result.success).toBe(false);
  });
});
