import fs from 'node:fs';
import path from 'node:path';
import { LedgerEvent, Estimate } from './governance-schemas';

export interface CostRollup {
  movie_id: string;
  total_spend: number;
  spend_by_phase: Record<string, number>;
  spend_by_scene: Record<string, number>;
  spend_by_shot: Record<string, number>;
  spend_by_provider: Record<string, number>;
  dollars_spent_on_failed_shots: number;
  finished_seconds: number;
  cost_per_finished_second: number;
  estimate_vs_actual: {
    estimated: number;
    actual: number;
    difference_pct: number;
    tripwire_triggered: boolean;
  };
}

export function generateRollup(governanceDir: string, movieId: string): CostRollup {
  const ledgerPath = path.join(governanceDir, 'ledger.jsonl');
  const estimatePath = path.join(governanceDir, 'estimate.json');
  const gatesPath = path.join(governanceDir, 'gates.json');

  const spend_by_phase: Record<string, number> = {};
  const spend_by_scene: Record<string, number> = {};
  const spend_by_shot: Record<string, number> = {};
  const spend_by_provider: Record<string, number> = {};
  let total_spend = 0;

  const events: LedgerEvent[] = [];

  if (fs.existsSync(ledgerPath)) {
    const fileContent = fs.readFileSync(ledgerPath, 'utf8');
    const lines = fileContent.split('\n');
    for (const line of lines) {
      if (!line.trim()) continue;
      try {
        const ev = JSON.parse(line) as LedgerEvent;
        if (ev.event_type === 'reconcile') {
          events.push(ev);
          const cost = ev.actual_cost || 0;
          total_spend += cost;

          // Rollups
          spend_by_phase[ev.phase] = (spend_by_phase[ev.phase] || 0) + cost;
          if (ev.scene !== undefined) {
            const scKey = `scene_${ev.scene}`;
            spend_by_scene[scKey] = (spend_by_scene[scKey] || 0) + cost;
          }
          if (ev.shot) {
            spend_by_shot[ev.shot] = (spend_by_shot[ev.shot] || 0) + cost;
          }
          spend_by_provider[ev.provider] = (spend_by_provider[ev.provider] || 0) + cost;
        }
      } catch (e) {
        // Tolerate corrupted lines
      }
    }
  }

  // Calculate finished seconds from sequence shots (or fallback to ledger motion events)
  // Let's read movie_sequence.json to find true target durations if available
  let finished_seconds = 0;
  try {
    const seqPath = path.join(path.dirname(governanceDir), 'movie_sequence.json');
    if (fs.existsSync(seqPath)) {
      const seq = JSON.parse(fs.readFileSync(seqPath, 'utf8'));
      for (const scene of seq.scenes || []) {
        for (const shot of scene.shots || []) {
          if (shot.target_duration_seconds) {
            finished_seconds += shot.target_duration_seconds;
          }
        }
      }
    }
  } catch (e) {
    // Fallback to summing up durations from motion events
    let motionDuration = 0;
    for (const ev of events) {
      if (ev.phase === 'motion' && ev.duration_ms) {
        motionDuration += ev.duration_ms / 1000;
      }
    }
    finished_seconds = motionDuration || 1; // avoid divide by zero
  }

  if (finished_seconds <= 0) {
    finished_seconds = 1;
  }

  const cost_per_finished_second = total_spend / finished_seconds;

  // Calculate wasted spend on shots that failed gates
  let dollars_spent_on_failed_shots = 0;
  const failedShots = new Set<string>();

  if (fs.existsSync(gatesPath)) {
    try {
      const gates = JSON.parse(fs.readFileSync(gatesPath, 'utf8'));
      // gates.json format: Record<string, GateResult> or similar keyed by shot/phase
      // Let's support both an array or a record keyed by phase_scene_shot
      if (typeof gates === 'object') {
        for (const key of Object.keys(gates)) {
          const gate = gates[key];
          if (gate.status === 'fail' && gate.shot_id) {
            failedShots.add(gate.shot_id);
          }
        }
      }
    } catch (e) {
      // Ignore reading issues
    }
  }

  for (const ev of events) {
    if (ev.shot && failedShots.has(ev.shot)) {
      dollars_spent_on_failed_shots += ev.actual_cost || 0;
    }
  }

  // Estimate vs Actual
  let estimated = 0;
  if (fs.existsSync(estimatePath)) {
    try {
      const est = JSON.parse(fs.readFileSync(estimatePath, 'utf8')) as Estimate;
      estimated = est.totals?.estimated_cost || 0;
    } catch (e) {}
  }

  const difference_pct = estimated > 0 ? ((total_spend - estimated) / estimated) * 100 : 0;
  // Tripwire: actual exceeds estimate by >25% (BL-5)
  const tripwire_triggered = estimated > 0 && difference_pct > 25;

  return {
    movie_id: movieId,
    total_spend: Number(total_spend.toFixed(3)),
    spend_by_phase: Object.fromEntries(Object.entries(spend_by_phase).map(([k, v]) => [k, Number(v.toFixed(3))])),
    spend_by_scene: Object.fromEntries(Object.entries(spend_by_scene).map(([k, v]) => [k, Number(v.toFixed(3))])),
    spend_by_shot: Object.fromEntries(Object.entries(spend_by_shot).map(([k, v]) => [k, Number(v.toFixed(3))])),
    spend_by_provider: Object.fromEntries(Object.entries(spend_by_provider).map(([k, v]) => [k, Number(v.toFixed(3))])),
    dollars_spent_on_failed_shots: Number(dollars_spent_on_failed_shots.toFixed(3)),
    finished_seconds: Number(finished_seconds.toFixed(1)),
    cost_per_finished_second: Number(cost_per_finished_second.toFixed(4)),
    estimate_vs_actual: {
      estimated: Number(estimated.toFixed(3)),
      actual: Number(total_spend.toFixed(3)),
      difference_pct: Number(difference_pct.toFixed(1)),
      tripwire_triggered
    }
  };
}
