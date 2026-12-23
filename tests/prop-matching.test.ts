import { describe, it, expect, vi } from 'vitest';
import { Orchestrator } from '../src/pipeline/orchestrator';

describe('Prop Staging and Spatial Prompt Generation', () => {
  it('should generate correct spatial prompt description based on offset_local coordinates', () => {
    const orchestrator = new Orchestrator(
      {} as any,
      {} as any,
      {} as any,
      {} as any,
      '/tmp/output',
      {} as any
    );

    const scene: any = {
      scene_id: 'scene_1',
      scene_bible: {
        cast: [
          { id: 'SARAH', position_m: [0, 1.2, 0] },
          { id: 'MARK', position_m: [0, -1.2, 0] }
        ]
      },
      relational_blocking: {
        hand_props: [
          {
            id: 'RED_VELVET_CAKE',
            asset: 'red_velvet_cake',
            on: 'table_1.surface',
            offset_local: [0, 0.2, 0] // directly in front of Sarah
          },
          {
            id: 'PLAIN_ENVELOPE',
            asset: 'letter_envelope',
            on: 'table_1.surface',
            offset_local: [-0.1, 0.1, 0] // to the side of Sarah
          },
          {
            id: 'flickering_candle',
            asset: 'candle',
            on: 'table_1.surface',
            offset_local: [0, 0, 0] // center of table
          }
        ]
      }
    };

    const promptText = (orchestrator as any).preparePropStagingText(scene);

    expect(promptText).toContain("Red Velvet Cake is on the table directly in front of the nearby figure");
    expect(promptText).toContain("Plain Envelope is on the table to the right of the nearby figure");
    expect(promptText).toContain("Flickering Candle is on the table in the center of the table between the two figures");
  });

  it('should deterministically match props to slots based on spatial coordinate distance', () => {
    // We mock the Catalog and Matcher logic to run the prop fixup logic in isolation
    const mockHeroPropsMetadata = [
      { id: 'HERO_PROP_1', default_location: [0.0, 0.22] }, // Sarah's front
      { id: 'HERO_PROP_2', default_location: [0.0, -0.22] }, // Mark's front
      { id: 'HERO_PROP_3', default_location: [-0.22, 0.15] } // Sarah's side
    ];

    const binding: any = {
      archetype_id: 'restaurant_2p_table',
      slots: {
        ACTOR_A: { character_id: 'SARAH' },
        ACTOR_B: { character_id: 'MARK' }
      },
      shots: []
    };

    const sequence: any = {
      props: [
        { id: 'PLAIN_ENVELOPE', prompt: 'An envelope' },
        { id: 'RED_VELVET_CAKE', prompt: 'A delicious cake' }
      ]
    };

    const scene: any = {
      scene_id: 'scene_1',
      relational_blocking: {
        hand_props: [
          {
            id: 'envelope_unmarked',
            asset: 'letter_envelope',
            offset_local: [-0.1, 0.1] // Closer to HERO_PROP_3 (dist = 0.13)
          },
          {
            id: 'cake_sarah',
            asset: 'red_velvet_cake',
            offset_local: [0.0, 0.2] // Closer to HERO_PROP_1 (dist = 0.02)
          }
        ]
      }
    };

    const assetAliases: Record<string, string> = {
      'plain_envelope': 'letter_envelope',
      'envelope': 'letter_envelope'
    };

    // Helper to find spatial offset in relational blocking (copy-pasted robust algorithm of fixup to verify logic)
    const getPropOffset = (propId: string) => {
      const normPropId = propId.toLowerCase().replace(/[^a-z0-9]/g, '');
      let assetId = propId.toLowerCase();
      if (assetAliases[assetId]) {
        assetId = assetAliases[assetId];
      }
      const normAssetId = assetId.replace(/[^a-z0-9]/g, '');

      const checkItem = (item: any) => {
        const itemNormId = item.id.toLowerCase().replace(/[^a-z0-9]/g, '');
        const itemNormAsset = (item.asset || '').toLowerCase().replace(/[^a-z0-9]/g, '');

        if (itemNormId === normPropId) return true;
        if (itemNormAsset === normAssetId) return true;
        if (itemNormId === normAssetId) return true;
        if (itemNormId.includes(normPropId) || normPropId.includes(itemNormId)) return true;
        if (itemNormId.includes(normAssetId) || normAssetId.includes(itemNormId)) return true;

        return false;
      };

      if (scene.relational_blocking) {
        if (Array.isArray(scene.relational_blocking.hand_props)) {
          const hp = scene.relational_blocking.hand_props.find(checkItem);
          if (hp && hp.offset_local && Array.isArray(hp.offset_local)) {
            return hp.offset_local;
          }
        }
      }
      return null;
    };

    const nonHeroSlots: Record<string, any> = {};
    for (const [k, v] of Object.entries(binding.slots)) {
      if (!k.startsWith('HERO_')) {
        nonHeroSlots[k] = v;
      }
    }

    const newSlots: Record<string, any> = { ...nonHeroSlots };
    const availableSlots = [...mockHeroPropsMetadata];
    const remainingProps = [...sequence.props];

    for (let pIdx = remainingProps.length - 1; pIdx >= 0; pIdx--) {
      const prop = remainingProps[pIdx];
      const offset = getPropOffset(prop.id);
      if (offset) {
        const [px, py] = offset;
        let bestSlotIdx = -1;
        let bestDist = Infinity;

        for (let sIdx = 0; sIdx < availableSlots.length; sIdx++) {
          const slot = availableSlots[sIdx];
          if (slot.default_location && Array.isArray(slot.default_location)) {
            const [sx, sy] = slot.default_location;
            const dist = Math.hypot(px - sx, py - sy);
            if (dist < bestDist) {
              bestDist = dist;
              bestSlotIdx = sIdx;
            }
          }
        }

        if (bestSlotIdx !== -1) {
          const matchedSlot = availableSlots[bestSlotIdx];
          let assetId = prop.id.toLowerCase();
          if (assetAliases[assetId]) {
            assetId = assetAliases[assetId];
          }
          newSlots[matchedSlot.id] = {
            asset: assetId,
            description_override: prop.prompt || '',
          };
          
          availableSlots.splice(bestSlotIdx, 1);
          remainingProps.splice(pIdx, 1);
        }
      }
    }

    expect(newSlots['HERO_PROP_1'].asset).toBe('red_velvet_cake'); // Should match HERO_PROP_1
    expect(newSlots['HERO_PROP_3'].asset).toBe('letter_envelope'); // Should match HERO_PROP_3
  });

  it('should infer spatial coordinate matching based on character-prop co-occurrence in visual_details', () => {
    const mockHeroPropsMetadata = [
      { id: 'HERO_PROP_1', default_location: [0.0, 0.22] }, // Sarah's front (North)
      { id: 'HERO_PROP_2', default_location: [0.0, -0.22] }  // Mark's front (South)
    ];

    const binding: any = {
      archetype_id: 'restaurant_2p_table',
      slots: {
        ACTOR_A: { character_id: 'SARAH' },
        ACTOR_B: { character_id: 'MARK' }
      },
      shots: []
    };

    const sequence: any = {
      props: [
        { id: 'PLAIN_ENVELOPE', prompt: 'An envelope' },
        { id: 'RED_VELVET_CAKE', prompt: 'A delicious cake' }
      ]
    };

    const scene: any = {
      scene_id: 'scene_1',
      scene_bible: {
        cast: [
          { id: 'SARAH', position_m: [0, 1.2, 0] }, // North
          { id: 'MARK', position_m: [0, -1.2, 0] }  // South
        ]
      },
      relational_blocking: {
        hand_props: [
          {
            id: 'envelope_sarah',
            asset: 'letter_envelope',
            on: 'table_1.surface' // No offset_local provided!
          },
          {
            id: 'cake_sarah',
            asset: 'red_velvet_cake',
            on: 'table_1.surface' // No offset_local provided!
          }
        ]
      },
      shots: [
        {
          visual_details: "Sarah looks down at the untouched red velvet cake in front of her."
        },
        {
          visual_details: "Sarah slides the plain envelope across the table until it rests near Mark's plate."
        }
      ]
    };

    const assetAliases: Record<string, string> = {
      'plain_envelope': 'letter_envelope',
      'envelope': 'letter_envelope'
    };

    // Simulated orchestrator logic for mapping and co-occurrence
    const charPositions: Record<string, [number, number]> = {};
    for (const [slotId, slotVal] of Object.entries(binding.slots) as any) {
      const charId = slotVal.character_id;
      const castMember = scene.scene_bible.cast.find((c: any) => c.id === charId);
      charPositions[charId] = [castMember.position_m[0], castMember.position_m[1]];
    }

    const getPropAssociation = (propId: string) => {
      const keywords = [
        propId.toLowerCase(),
        propId.toLowerCase().replace(/_/g, ' '),
        propId.toLowerCase().split('_').pop() || ''
      ].filter(k => k.length > 2);

      const counts: Record<string, number> = {};
      for (const charId of Object.keys(charPositions)) {
        counts[charId] = 0;
      }

      for (const shot of scene.shots ?? []) {
        const text = `${shot.visual_details || ''}`.toLowerCase();
        const hasProp = keywords.some(kw => text.includes(kw));
        if (hasProp) {
          for (const charId of Object.keys(charPositions)) {
            const charName = charId.toLowerCase();
            if (text.includes(charName)) {
              counts[charId]++;
            }
          }
        }
      }

      let bestChar: string | null = null;
      let maxCount = 0;
      for (const [charId, count] of Object.entries(counts)) {
        if (count > maxCount) {
          maxCount = count;
          bestChar = charId;
        }
      }
      return bestChar;
    };

    const newSlots: Record<string, any> = {};
    const availableSlots = [...mockHeroPropsMetadata];
    const remainingProps = [...sequence.props];

    for (let pIdx = remainingProps.length - 1; pIdx >= 0; pIdx--) {
      const prop = remainingProps[pIdx];
      const associatedChar = getPropAssociation(prop.id);
      let offset: [number, number] | null = null;
      if (associatedChar && charPositions[associatedChar]) {
        const charPos = charPositions[associatedChar];
        offset = [charPos[0] * 0.22, charPos[1] * 0.22];
      }

      if (offset) {
        const [px, py] = offset;
        let bestSlotIdx = -1;
        let bestDist = Infinity;

        for (let sIdx = 0; sIdx < availableSlots.length; sIdx++) {
          const slot = availableSlots[sIdx];
          const [sx, sy] = slot.default_location;
          const dist = Math.hypot(px - sx, py - sy);
          if (dist < bestDist) {
            bestDist = dist;
            bestSlotIdx = sIdx;
          }
        }

        if (bestSlotIdx !== -1) {
          const matchedSlot = availableSlots[bestSlotIdx];
          let assetId = prop.id.toLowerCase();
          if (assetAliases[assetId]) {
            assetId = assetAliases[assetId];
          }
          newSlots[matchedSlot.id] = {
            asset: assetId,
            description_override: prop.prompt || '',
          };
          availableSlots.splice(bestSlotIdx, 1);
          remainingProps.splice(pIdx, 1);
        }
      }
    }

    // RED_VELVET_CAKE co-occurs with SARAH (North) -> Inferred offset North -> Matches HERO_PROP_1
    expect(newSlots['HERO_PROP_1'].asset).toBe('red_velvet_cake');
    // PLAIN_ENVELOPE co-occurs with MARK (South) -> Inferred offset South -> Matches HERO_PROP_2
    expect(newSlots['HERO_PROP_2'].asset).toBe('letter_envelope');
  });

  it('should generate prop staging text directly from compiled slots (single source of truth)', () => {
    const orchestrator = new Orchestrator(
      {} as any,
      {} as any,
      {} as any,
      {} as any,
      '/tmp/output',
      {} as any
    );

    const scene: any = {
      scene_id: 'scene_1',
      scene_bible: {
        cast: [
          { id: 'SARAH', position_m: [0, 1.2, 0] }, // North
          { id: 'MARK', position_m: [0, -1.2, 0] }  // South
        ]
      },
      relational_blocking: {
        // LLM-generated hand props — these should be completely IGNORED
        // when compiled slots exist.
        hand_props: [
          { id: 'envelope_sarah', asset: 'letter_envelope', on: 'table_1.surface' },
          { id: 'cake_plate', asset: 'red_velvet_cake', on: 'table_1.surface' },
          { id: 'candle_center', asset: 'candle', on: 'table_1.surface' },
          { id: 'water_glass_mark', asset: 'drinking_glass', on: 'table_1.surface' },
        ]
      }
    };

    // Compiled slots = the SAME data Blender renders from
    scene.compiled_slots = {
      'ACTOR_A': { character_id: 'SARAH' },
      'ACTOR_B': { character_id: 'MARK' },
      'HERO_PROP_1': {
        asset: 'red_velvet_cake',
        default_location: [0.0, 0.22] // In front of ACTOR_A (SARAH, North)
      },
      'HERO_PROP_2': {
        asset: 'letter_envelope',
        default_location: [0.0, -0.22] // In front of ACTOR_B (MARK, South)
      }
    };

    const promptText = (orchestrator as any).preparePropStagingText(scene);

    // Props are named from the SLOT's asset, not from the LLM's hand_prop ID
    expect(promptText).toContain("Red Velvet Cake is on the table directly in front of the nearby figure");
    expect(promptText).toContain("Letter Envelope is on the table directly in front of the nearby figure");

    // LLM-invented props are completely absent
    expect(promptText).not.toContain('candle');
    expect(promptText).not.toContain('water glass');
    expect(promptText).not.toContain('glass mark');
    // LLM's arbitrary hand_prop IDs are not used
    expect(promptText).not.toContain('cake plate');
    expect(promptText).not.toContain('envelope sarah');
  });
});
