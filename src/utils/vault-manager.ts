import fs from 'node:fs/promises';
import path from 'node:path';

/**
 * Resolves the active vault directory for a Director run.
 * Precedence:
 *   1. ``disableSeriesVault`` -> ``<outputBaseDir>/<movieId>/vault``
 *   2. Explicit ``seriesVaultDir`` -> ``path.resolve(seriesVaultDir)``
 *   3. Detected ``seriesId`` -> ``<outputBaseDir>/series/<series_id>/vault``
 *   4. Default single-movie vault -> ``<outputBaseDir>/<movieId>/vault``
 */
export function resolveSeriesVaultPath(
  outputBaseDir: string,
  movieId: string,
  options?: {
    seriesVaultDir?: string;
    disableSeriesVault?: boolean;
    seriesId?: string;
  },
): string {
  const baseDir = outputBaseDir || './output';
  if (options?.disableSeriesVault) {
    return path.join(baseDir, movieId, 'vault');
  }
  const explicit = options?.seriesVaultDir?.trim();
  if (explicit) {
    return path.resolve(explicit);
  }
  const cleanSeries = options?.seriesId?.trim().replace(/[^a-zA-Z0-9_-]+/g, '_');
  if (cleanSeries) {
    return path.join(baseDir, 'series', cleanSeries, 'vault');
  }
  return path.join(baseDir, movieId, 'vault');
}

/**
 * Manages the storage and organization of pre-production assets in the vault.
 */
export class VaultManager {
  private vaultPath: string;

  /**
   * @param outputBaseDir The root output directory.
   * @param movieId The unique ID of the movie project.
   * @param explicitVaultPath Optional shared vault path (e.g. from resolveSeriesVaultPath).
   */
  constructor(private outputBaseDir: string, private movieId: string, explicitVaultPath?: string) {
    const trimmed = explicitVaultPath?.trim();
    this.vaultPath = trimmed ? path.resolve(trimmed) : path.join(outputBaseDir, movieId, 'vault');
  }

  /**
   * Initializes the vault directory structure.
   */
  async initialize(): Promise<void> {
    const subdirs = [
      'characters',
      'locations',
      'blocking',
      'props',
      'voices'
    ];

    for (const dir of subdirs) {
      await fs.mkdir(path.join(this.vaultPath, dir), { recursive: true });
    }
  }

  /**
   * Saves a character-related asset.
   */
  async saveCharacterAsset(characterId: string, filename: string, data: Buffer): Promise<string> {
    const charDir = path.join(this.vaultPath, 'characters', characterId);
    await fs.mkdir(charDir, { recursive: true });
    const filePath = path.join(charDir, filename);
    await fs.writeFile(filePath, data);
    return filePath;
  }

  /**
   * Saves a location-related asset.
   */
  async saveLocationAsset(locationId: string, filename: string, data: Buffer): Promise<string> {
    const locDir = path.join(this.vaultPath, 'locations', locationId);
    await fs.mkdir(locDir, { recursive: true });
    const filePath = path.join(locDir, filename);
    await fs.writeFile(filePath, data);
    return filePath;
  }

  /**
   * Saves a visual blocking map for a scene.
   */
  async saveBlockingMap(sceneId: string, data: Buffer): Promise<string> {
    const blockingDir = path.join(this.vaultPath, 'blocking');
    await fs.mkdir(blockingDir, { recursive: true });
    const filePath = path.join(blockingDir, `${sceneId}.png`);
    await fs.writeFile(filePath, data);
    return filePath;
  }

  /**
   * Saves a prop-related asset.
   */
  async savePropAsset(propId: string, filename: string, data: Buffer): Promise<string> {
    const propDir = path.join(this.vaultPath, 'props', propId);
    await fs.mkdir(propDir, { recursive: true });
    const filePath = path.join(propDir, filename);
    await fs.writeFile(filePath, data);
    return filePath;
  }

  /**
   * Saves a shot-related asset.
   */
  async saveShotAsset(sceneId: string, shotId: string, filename: string, data: Buffer): Promise<string> {
    const shotDir = path.join(this.vaultPath, 'shots', sceneId, shotId);
    await fs.mkdir(shotDir, { recursive: true });
    const filePath = path.join(shotDir, filename);
    await fs.writeFile(filePath, data);
    return filePath;
  }

  /**
   * Returns the absolute path to the vault.
   */
  getVaultPath(): string {
    return this.vaultPath;
  }
}
