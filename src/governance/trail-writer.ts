import fs from 'node:fs';
import path from 'node:path';
import { DecisionRecord, DecisionRecordSchema } from './governance-schemas';

export class TrailWriter {
  private decisionsPath: string;

  constructor(private governanceDir: string) {
    this.decisionsPath = path.join(governanceDir, 'decisions.jsonl');
  }

  /**
   * Appends a record to decisions.jsonl in a best-effort, safe manner.
   */
  record(entry: Omit<DecisionRecord, 'ts'> & { ts?: string }): void {
    try {
      // Ensure governance directory exists
      if (!fs.existsSync(this.governanceDir)) {
        fs.mkdirSync(this.governanceDir, { recursive: true });
      }

      const fullRecord: DecisionRecord = {
        ts: entry.ts || new Date().toISOString(),
        ...entry
      };

      // Safely validate against schema
      const result = DecisionRecordSchema.safeParse(fullRecord);
      if (!result.success) {
        console.warn(`[TrailWriter] Validation warning for entry: ${JSON.stringify(result.error.format())}`);
      }

      const line = JSON.stringify(fullRecord) + '\n';
      // Use synchronous append with O_APPEND to ensure atomic single-line writes across multiple processes/processes
      fs.appendFileSync(this.decisionsPath, line, { flag: 'a' });
    } catch (error) {
      console.warn(`[TrailWriter] Best-effort append failed: ${(error as Error).message}`);
    }
  }

  /**
   * Helper to append a gate result as a decision record
   */
  recordGate(gate: { phase: string; gate_id: string; status: 'pass' | 'warn' | 'fail'; message: string; scene_id?: string; shot_id?: string; run_id: string }): void {
    this.record({
      run_id: gate.run_id,
      phase: gate.phase,
      decision_type: 'gate',
      subject: {
        scene: gate.scene_id ? parseInt(gate.scene_id.replace('scene_', ''), 10) : undefined,
        shot: gate.shot_id
      },
      chosen: gate.status.toUpperCase(),
      rule: gate.gate_id,
      confidence: 1.0,
      alternatives: [
        { id: 'gate_message', rejected_because: gate.message }
      ]
    });
  }

  /**
   * Queries and returns matching decision records
   */
  query(filter: { scene?: number; shot?: string; type?: string; run_id?: string } = {}): DecisionRecord[] {
    try {
      if (!fs.existsSync(this.decisionsPath)) {
        return [];
      }
      const fileContent = fs.readFileSync(this.decisionsPath, 'utf8');
      const lines = fileContent.split('\n');
      const records: DecisionRecord[] = [];

      for (const line of lines) {
        if (!line.trim()) continue;
        try {
          const rec = JSON.parse(line) as DecisionRecord;
          if (filter.run_id && rec.run_id !== filter.run_id) continue;
          if (filter.type && rec.decision_type !== filter.type) continue;
          if (filter.scene !== undefined && rec.subject?.scene !== filter.scene) continue;
          if (filter.shot !== undefined && rec.subject?.shot !== filter.shot) continue;
          records.push(rec);
        } catch (e) {
          // Ignore parse errors from corrupted lines/interleaving (tolerate unknown fields / corruptions)
        }
      }
      return records;
    } catch (error) {
      console.error(`[TrailWriter] Failed to query trail: ${(error as Error).message}`);
      return [];
    }
  }
}
