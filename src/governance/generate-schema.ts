import { zodToJsonSchema } from 'zod-to-json-schema';
import fs from 'node:fs/promises';
import path from 'node:path';
import {
  DecisionRecordSchema,
  LedgerEventSchema,
  GateResultSchema,
  ApprovalSchema
} from './governance-schemas';

async function generate() {
  const combinedSchema = {
    $schema: 'http://json-schema.org/draft-07/schema#',
    title: 'Shots Governance Schema',
    description: 'Schemas for governance JSON/JSONL artifacts (decisions, ledger, gates, approvals)',
    definitions: {
      DecisionRecord: zodToJsonSchema(DecisionRecordSchema),
      LedgerEvent: zodToJsonSchema(LedgerEventSchema),
      GateResult: zodToJsonSchema(GateResultSchema),
      Approval: zodToJsonSchema(ApprovalSchema)
    }
  };

  const outputPath = path.join(__dirname, 'governance-schemas.json');
  const checkOnly = process.argv.includes('--check');

  const content = JSON.stringify(combinedSchema, null, 2);

  if (checkOnly) {
    try {
      const existingContent = await fs.readFile(outputPath, 'utf8');
      if (existingContent.trim() !== content.trim()) {
        console.error('❌ Schema drift detected! Please run "npm run governance:schema" to update.');
        process.exit(1);
      }
      console.log('✅ Schema check passed.');
      process.exit(0);
    } catch (e) {
      console.error('❌ Schema file not found. Please run "npm run governance:schema" to generate.');
      process.exit(1);
    }
  } else {
    await fs.writeFile(outputPath, content);
    console.log(`✅ Schema successfully written to ${outputPath}`);
  }
}

generate().catch(err => {
  console.error(err);
  process.exit(1);
});
