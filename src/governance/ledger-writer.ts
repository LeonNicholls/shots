import fs from 'node:fs';
import path from 'node:path';
import { LedgerEvent, LedgerEventSchema } from './governance-schemas';
import { loadPricing, calculateActionCost, PricingRecord } from './pricing';

export class LedgerWriter {
  private ledgerPath: string;
  private pricing: PricingRecord;

  constructor(
    private governanceDir: string,
    private projectRootDir: string = '.',
    private budgetMode: 'observe' | 'warn' | 'cap' = 'observe',
    private budgetCap?: number
  ) {
    this.ledgerPath = path.join(governanceDir, 'ledger.jsonl');
    this.pricing = loadPricing(projectRootDir);
  }

  getPricing(): PricingRecord {
    return this.pricing;
  }

  private resolveNonTokenCostArgs(entry: {
    provider: string;
    phase: string;
    duration_ms?: number;
  }): { metric: number; type: 'image' | 'video' } {
    const normalizedProvider = entry.provider.toLowerCase();
    const isImageAction =
      normalizedProvider.includes('image') ||
      entry.phase.toLowerCase() === 'style';
    if (isImageAction) {
      // Image actions bill per generated image regardless of wall-clock latency (duration_ms).
      return { metric: 1, type: 'image' };
    }
    return {
      metric: entry.duration_ms ? entry.duration_ms / 1000 : 1,
      type: 'video',
    };
  }

  /**
   * Calculates the total spend recorded so far from reconcile and local events.
   */
  calculateTotalSpend(): number {
    try {
      if (!fs.existsSync(this.ledgerPath)) {
        return 0;
      }
      const fileContent = fs.readFileSync(this.ledgerPath, 'utf8');
      const lines = fileContent.split('\n');
      let total = 0;

      for (const line of lines) {
        if (!line.trim()) continue;
        try {
          const event = JSON.parse(line) as LedgerEvent;
          // Reconcile has actual cost, reserve has estimated cost. We only sum actual cost for spend.
          if (event.event_type === 'reconcile' && event.actual_cost !== undefined) {
            total += event.actual_cost;
          }
        } catch (e) {
          // Ignore parse errors from concurrent writes / corruptions
        }
      }
      return total;
    } catch (e) {
      return 0;
    }
  }

  /**
   * Log reserve event and verify against cap.
   * Returns { allowed: true } or { allowed: false, reason: string }
   */
  reserve(entry: Omit<LedgerEvent, 'ts' | 'event_type'> & { ts?: string }): { allowed: boolean; reason?: string } {
    try {
      if (!fs.existsSync(this.governanceDir)) {
        fs.mkdirSync(this.governanceDir, { recursive: true });
      }

      // Calculate estimated cost
      let estCost = entry.estimated_cost;
      if (estCost === undefined) {
        if (entry.tokens) {
          estCost = calculateActionCost(this.pricing, entry.provider, entry.model, entry.tokens.input || 0, 'llm_input');
        } else {
          const { metric, type } = this.resolveNonTokenCostArgs(entry);
          estCost = calculateActionCost(this.pricing, entry.provider, entry.model, metric, type);
        }
      }

      // Verify budget cap
      if (this.budgetMode === 'cap' && this.budgetCap !== undefined) {
        const currentSpend = this.calculateTotalSpend();
        if (currentSpend + estCost > this.budgetCap) {
          const reason = `Reserve event would exceed budget cap. Current spend: $${currentSpend.toFixed(3)}, Action estimate: $${estCost.toFixed(3)}, Cap: $${this.budgetCap.toFixed(3)}`;
          return { allowed: false, reason };
        }
      }

      const event: LedgerEvent = {
        ts: entry.ts || new Date().toISOString(),
        event_type: 'reserve',
        ...entry,
        estimated_cost: estCost
      };

      const result = LedgerEventSchema.safeParse(event);
      if (!result.success) {
        console.warn(`[LedgerWriter] Validation warning for event: ${JSON.stringify(result.error.format())}`);
      }

      fs.appendFileSync(this.ledgerPath, JSON.stringify(event) + '\n', { flag: 'a' });
      return { allowed: true };
    } catch (error) {
      console.warn(`[LedgerWriter] Reserve failed: ${(error as Error).message}`);
      return { allowed: true }; // Best-effort default: do not block execution on write failure
    }
  }

  /**
   * Log actual cost reconcile event.
   */
  reconcile(entry: Omit<LedgerEvent, 'ts' | 'event_type'> & { ts?: string }): void {
    try {
      if (!fs.existsSync(this.governanceDir)) {
        fs.mkdirSync(this.governanceDir, { recursive: true });
      }

      // Calculate actual cost if not provided
      let actCost = entry.actual_cost;
      if (actCost === undefined) {
        if (entry.tokens) {
          const inCost = calculateActionCost(
            this.pricing,
            entry.provider,
            entry.model,
            entry.tokens.input || 0,
            'llm_input',
            entry.tokens.cached ? { cachedTokens: entry.tokens.cached } : undefined,
          );
          const outCost = calculateActionCost(this.pricing, entry.provider, entry.model, entry.tokens.output || 0, 'llm_output');
          actCost = inCost + outCost;
        } else {
          const { metric, type } = this.resolveNonTokenCostArgs(entry);
          actCost = calculateActionCost(this.pricing, entry.provider, entry.model, metric, type);
        }
      }

      const event: LedgerEvent = {
        ts: entry.ts || new Date().toISOString(),
        event_type: 'reconcile',
        ...entry,
        actual_cost: actCost
      };

      const result = LedgerEventSchema.safeParse(event);
      if (!result.success) {
        console.warn(`[LedgerWriter] Validation warning for event: ${JSON.stringify(result.error.format())}`);
      }

      fs.appendFileSync(this.ledgerPath, JSON.stringify(event) + '\n', { flag: 'a' });

      // Warnings check
      if (this.budgetMode === 'warn' && this.budgetCap !== undefined) {
        const currentSpend = this.calculateTotalSpend();
        if (currentSpend > this.budgetCap) {
          console.warn(`⚠️ BUDGET WARNING: Spend limit exceeded. Total spent: $${currentSpend.toFixed(3)}, Cap: $${this.budgetCap.toFixed(3)}`);
        }
      }
    } catch (error) {
      console.warn(`[LedgerWriter] Reconcile failed: ${(error as Error).message}`);
    }
  }

  /**
   * Log zero-cost local profiling event.
   */
  logLocal(entry: Omit<LedgerEvent, 'ts' | 'event_type' | 'estimated_cost' | 'actual_cost'> & { ts?: string }): void {
    try {
      if (!fs.existsSync(this.governanceDir)) {
        fs.mkdirSync(this.governanceDir, { recursive: true });
      }

      const event: LedgerEvent = {
        ts: entry.ts || new Date().toISOString(),
        event_type: 'local',
        ...entry,
        estimated_cost: 0,
        actual_cost: 0
      };

      fs.appendFileSync(this.ledgerPath, JSON.stringify(event) + '\n', { flag: 'a' });
    } catch (error) {
      console.warn(`[LedgerWriter] Local event logging failed: ${(error as Error).message}`);
    }
  }
}
