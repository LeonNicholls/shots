import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { VaultManager } from '../src/utils/vault-manager';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';

describe('VaultManager', () => {
  let tempDir: string;
  let vaultManager: VaultManager;
  const movieId = 'test-movie-123';

  beforeEach(async () => {
    tempDir = await fs.mkdtemp(path.join(os.tmpdir(), 'vault-test-'));
    vaultManager = new VaultManager(tempDir, movieId);
  });

  afterEach(async () => {
    await fs.rm(tempDir, { recursive: true, force: true });
  });

  it('should initialize the vault directory structure', async () => {
    await vaultManager.initialize();
    
    const vaultPath = path.join(tempDir, movieId, 'vault');
    const stats = await fs.stat(vaultPath);
    expect(stats.isDirectory()).toBe(true);

    const subdirs = ['characters', 'locations', 'blocking'];
    for (const dir of subdirs) {
      const subPath = path.join(vaultPath, dir);
      const subStats = await fs.stat(subPath);
      expect(subStats.isDirectory()).toBe(true);
    }
  });

  it('should save a character reference asset', async () => {
    await vaultManager.initialize();
    const data = Buffer.from('fake-image-data');
    const filePath = await vaultManager.saveCharacterAsset('HERO', 'reference_sheet.png', data);

    expect(filePath).toContain(path.join('vault', 'characters', 'HERO', 'reference_sheet.png'));
    const savedData = await fs.readFile(filePath);
    expect(savedData.toString()).toBe('fake-image-data');
  });

  it('should save a location bible asset', async () => {
    await vaultManager.initialize();
    const data = Buffer.from('fake-pano-data');
    const filePath = await vaultManager.saveLocationAsset('CAVE', 'panorama.png', data);

    expect(filePath).toContain(path.join('vault', 'locations', 'CAVE', 'panorama.png'));
    const savedData = await fs.readFile(filePath);
    expect(savedData.toString()).toBe('fake-pano-data');
  });

  it('should save a blocking map asset', async () => {
    await vaultManager.initialize();
    const data = Buffer.from('fake-diagram-data');
    const filePath = await vaultManager.saveBlockingMap('scene_1', data);

    expect(filePath).toContain(path.join('vault', 'blocking', 'scene_1.png'));
    const savedData = await fs.readFile(filePath);
    expect(savedData.toString()).toBe('fake-diagram-data');
  });
});
