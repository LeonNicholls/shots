import { VaultManager } from '../src/utils/vault-manager';
import fs from 'node:fs/promises';
import path from 'node:path';

async function run() {
  const outputBase = './output';
  const movieId = 'manual-test-movie';
  const vault = new VaultManager(outputBase, movieId);

  console.log(`🚀 Starting Vault Manual Verification...`);
  console.log(`📁 Project ID: ${movieId}`);

  try {
    // 1. Initialize
    await vault.initialize();
    console.log('📦 Vault structure initialized.');

    // 2. Save test asset (1x1 black PNG)
    const pngData = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64');
    const savedPath = await vault.saveCharacterAsset('HERO', 'test.png', pngData);
    
    // 3. Verify
    const exists = await fs.access(savedPath).then(() => true).catch(() => false);
    if (exists) {
      console.log(`✅ Success! Asset saved to: ${savedPath}`);
      const content = await fs.readFile(savedPath);
      if (content.equals(pngData)) {
        console.log('🖼 Binary content verified correctly (Valid PNG).');
      } else {
        throw new Error('Content mismatch!');
      }
    } else {
      throw new Error('File not found after save!');
    }

    console.log('✨ Verification complete. Files remain at output/manual-test-movie/ for inspection.');

  } catch (error) {
    console.error('❌ Verification failed:', error);
    process.exit(1);
  }
}

run();
