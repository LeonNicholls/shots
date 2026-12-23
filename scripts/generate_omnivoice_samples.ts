import 'dotenv/config';
import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import path from 'node:path';
import { ComfyClient } from '../src/utils/comfy-client';
import { VoiceEntry } from '../src/utils/voice-selector';

const ACCENTS = [
  'american accent',
  'australian accent',
  'british accent',
  'canadian accent',
  'chinese accent',
  'indian accent',
  'japanese accent',
  'korean accent',
  'portuguese accent',
  'russian accent',
] as const;

const GENDERS = ['female', 'male'] as const;

const AGES = [
  'child',
  'elderly',
  'middle-aged',
  'teenager',
  'young adult',
] as const;

const AGE_MAP: Record<(typeof AGES)[number], string> = {
  'child': 'child',
  'teenager': 'teens',
  'young adult': 'twenties',
  'middle-aged': 'forties',
  'elderly': 'seventies',
};

const GENDER_MAP: Record<(typeof GENDERS)[number], string> = {
  'female': 'female_feminine',
  'male': 'male_masculine',
};

function slugify(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
}

async function main() {
  const comfyUrl = process.env.COMFY_URL || process.env.COMFYUI_URL || 'http://localhost:8188';
  const workflowPath = path.resolve('comfy/text_to_voice_omnivoice.json');
  const voicesDir = path.resolve('voices');
  const voicesJsonPath = path.join(voicesDir, 'voices.json');

  const baseWorkflow = JSON.parse(await fs.readFile(workflowPath, 'utf-8'));
  const defaultSentence: string =
    baseWorkflow['3']?.inputs?.value ||
    'The lighthouse at the end of the world had not been lit for thirty years, but every evening, Mara climbed its two hundred and twelve steps anyway.';
  const baseSeed = Number(baseWorkflow['12']?.inputs?.seed || 366354064623771);

  await fs.mkdir(voicesDir, { recursive: true });

  let voicesCatalog: VoiceEntry[] = [];
  if (fsSync.existsSync(voicesJsonPath)) {
    voicesCatalog = JSON.parse(await fs.readFile(voicesJsonPath, 'utf-8'));
  }

  const client = new ComfyClient({ baseUrl: comfyUrl });
  const total = ACCENTS.length * GENDERS.length * AGES.length;
  let index = 0;

  console.log(`🎙 Starting OmniVoice batch generation (${total} combinations) against ${comfyUrl}...`);

  try {
    for (const accent of ACCENTS) {
      for (const gender of GENDERS) {
        for (const age of AGES) {
          index++;
          const filename = `omnivoice_${slugify(accent)}_${slugify(gender)}_${slugify(age)}.mp3`;
          const targetFilePath = path.join(voicesDir, filename);

          const entry: VoiceEntry = {
            path: filename,
            sentence: defaultSentence,
            age: AGE_MAP[age],
            gender: GENDER_MAP[gender],
            accents: accent,
            locale: 'en',
          };

          if (fsSync.existsSync(targetFilePath)) {
            console.log(`[${index}/${total}] ⏭️  Skipping existing ${filename}`);
            const existingIdx = voicesCatalog.findIndex(v => v.path === filename);
            if (existingIdx === -1) {
              voicesCatalog.push(entry);
              await fs.writeFile(voicesJsonPath, JSON.stringify(voicesCatalog, null, 2) + '\n', 'utf-8');
            }
            continue;
          }

          console.log(`[${index}/${total}] 🔊 Generating ${filename} (accent="${accent}", gender="${gender}", age="${age}")...`);

          const workflow = JSON.parse(JSON.stringify(baseWorkflow));
          client.setNodeParameter(workflow, '3', 'value', defaultSentence);
          client.setNodeParameter(workflow, '12', 'seed', baseSeed + index);
          client.setNodeParameter(workflow, '16', 'gender', gender);
          client.setNodeParameter(workflow, '16', 'age', age);
          client.setNodeParameter(workflow, '16', 'accent', accent);
          client.setNodeParameter(workflow, '22', 'filename_prefix', filename.replace(/\.mp3$/, ''));

          const promptId = await client.queuePrompt(workflow);
          await client.waitForCompletion(promptId);

          const history = await client.getHistory(promptId);
          const outputs = history?.outputs || {};

          let audioOutput: { filename: string; subfolder?: string; type?: string } | undefined;
          for (const nodeId of Object.keys(outputs).reverse()) {
            if (outputs[nodeId].audio && outputs[nodeId].audio.length > 0) {
              audioOutput = outputs[nodeId].audio[0];
              break;
            }
          }

          if (!audioOutput || !audioOutput.filename) {
            throw new Error(`No audio output found in ComfyUI history for prompt ${promptId}`);
          }

          const audioBuffer = await client.getFile(
            audioOutput.filename,
            audioOutput.subfolder || '',
            audioOutput.type || 'output'
          );

          await fs.writeFile(targetFilePath, audioBuffer);

          const existingIdx = voicesCatalog.findIndex(v => v.path === filename);
          if (existingIdx >= 0) {
            voicesCatalog[existingIdx] = entry;
          } else {
            voicesCatalog.push(entry);
          }

          await fs.writeFile(voicesJsonPath, JSON.stringify(voicesCatalog, null, 2) + '\n', 'utf-8');
          console.log(`[${index}/${total}] ✅ Saved ${filename}`);
        }
      }
    }
  } finally {
    await client.close();
  }

  console.log(`🎉 Completed OmniVoice generation. Total voices in catalog: ${voicesCatalog.length}`);
}

main().catch((err) => {
  console.error('❌ Batch generation failed:', err);
  process.exit(1);
});

