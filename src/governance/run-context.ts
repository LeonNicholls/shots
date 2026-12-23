import path from 'node:path';
import fs from 'node:fs';
import { TrailWriter } from './trail-writer';
import { LedgerWriter } from './ledger-writer';
import { GovernanceConfig } from './governance-config';
import { snapshotPricing } from './pricing';

export class RunContext {
  public runId: string;
  public config: GovernanceConfig;
  public trail: TrailWriter;
  public ledger: LedgerWriter;
  public governanceDir: string;

  constructor(
    public movieDir: string,
    public projectRootDir: string = '.',
    options: Record<string, any> = {}
  ) {
    this.governanceDir = path.join(movieDir, 'governance');
    this.config = new GovernanceConfig(options);
    
    // Generate unique run_id: gen_YYYYMMDD_HHMM
    const now = new Date();
    const pad = (n: number) => String(n).padStart(2, '0');
    const yyyymmdd = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}`;
    const hhmm = `${pad(now.getHours())}${pad(now.getMinutes())}`;
    this.runId = `gen_${yyyymmdd}_${hhmm}`;

    this.trail = new TrailWriter(this.governanceDir);
    this.ledger = new LedgerWriter(
      this.governanceDir,
      projectRootDir,
      this.config.budgetMode,
      this.config.budgetCap
    );
  }

  /**
   * Initializes the governance directory and snapshots pricing.json.
   */
  initialize(): void {
    if (!fs.existsSync(this.governanceDir)) {
      fs.mkdirSync(this.governanceDir, { recursive: true });
    }
    // Copy/snapshot the pricing table
    snapshotPricing(this.projectRootDir, this.governanceDir);
    
    // Log starting run event in the decision trail
    this.trail.record({
      run_id: this.runId,
      phase: 'init',
      decision_type: 'run_start',
      subject: {},
      chosen: this.runId,
      rule: 'init_governance',
      confidence: 1.0,
      alternatives: [
        { id: 'budget_mode', rejected_because: this.config.budgetMode }
      ]
    });
  }
}
