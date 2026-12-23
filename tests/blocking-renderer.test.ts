import { describe, it, expect } from 'vitest';
import { BlockingRenderer } from '../src/utils/blocking-renderer';
import fs from 'node:fs/promises';
import path from 'node:path';

describe('BlockingRenderer', () => {
  const renderer = new BlockingRenderer();

  it('should render a minimalist blocking diagram from JSON data', async () => {
    const data = {
      room_dimensions: [10, 10],
      actors: [
        { id: 'DETECTIVE', position: [0, 0], orientation: 0 },
        { id: 'ASSISTANT', position: [2, 2], orientation: 180 }
      ],
      props: [
        { id: 'Table', position: [0, 2], dimensions: [2, 1] }
      ],
      camera: {
        position: [0, -3],
        yaw: 0,
        fov: 60
      }
    };

    const buffer = await renderer.render(data);
    
    expect(buffer).toBeDefined();
    expect(buffer.length).toBeGreaterThan(1000); // PNG header + some data

    // Optional: Save to file for manual inspection if needed during dev
    const outputPath = path.join(process.cwd(), 'output', 'test-blocking.png');
    await fs.mkdir(path.dirname(outputPath), { recursive: true });
    await fs.writeFile(outputPath, buffer);
  });

  it('should handle partial data gracefully', async () => {
    const data = {
      actors: [{ id: 'SOLO', position: [0, 0], orientation: 45 }]
    };
    const buffer = await renderer.render(data);
    expect(buffer).toBeDefined();
  });
});
