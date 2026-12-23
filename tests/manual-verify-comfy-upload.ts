import 'dotenv/config';
import { ComfyClient } from '../src/utils/comfy-client';
import fs from 'node:fs/promises';

async function run() {
  const comfyUrl = process.env.COMFYUI_URL || 'http://localhost:8188';

  console.log(`🚀 Starting ComfyUI Upload/Download Verification...`);
  console.log(`🔗 ComfyUI URL: ${comfyUrl}`);

  const client = new ComfyClient({ baseUrl: comfyUrl });

  try {
    // 1. Prepare a test file
    const testContent = Buffer.from('test-content-' + Date.now());
    const testFilename = 'test-upload-' + Date.now() + '.txt';

    // 2. Upload the file
    console.log(`📤 Uploading test file: ${testFilename}...`);
    const uploadResult = await client.uploadFile(testContent, testFilename);
    console.log('✅ Upload response:', JSON.stringify(uploadResult));

    // 3. Download the file
    console.log(`📥 Downloading test file: ${testFilename}...`);
    // Note: ComfyUI usually stores uploaded images in 'input' type
    const downloadedContent = await client.getFile(testFilename, '', 'input');
    
    if (downloadedContent.equals(testContent)) {
      console.log('✅ Success! Downloaded content matches uploaded content.');
    } else {
      console.error('❌ Error: Downloaded content does not match!');
      console.log('Original:', testContent.toString());
      console.log('Downloaded:', downloadedContent.toString());
    }
  } catch (error) {
    console.error('❌ Verification failed:', error);
  } finally {
    await client.close();
  }
}

run();
