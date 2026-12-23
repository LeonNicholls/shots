import 'dotenv/config';

export class GovernanceConfig {
  public trailEnabled: boolean;
  public budgetMode: 'observe' | 'warn' | 'cap';
  public budgetCap?: number;
  public perActionThreshold?: number;
  public gatesPreMode: 'observe' | 'warn' | 'block';
  public gatesPostMode: 'observe' | 'warn' | 'block';
  public requireStoryboardApproval: boolean;

  constructor(options: Record<string, any> = {}) {
    // Read from environment first, then CLI option overrides if present
    this.trailEnabled = options.governanceTrail !== undefined
      ? !!options.governanceTrail
      : (process.env.GOVERNANCE_TRAIL_MODE !== 'off');

    const rawBudgetMode = options.budgetMode || process.env.GOVERNANCE_BUDGET_MODE || 'observe';
    this.budgetMode = (['observe', 'warn', 'cap'].includes(rawBudgetMode) ? rawBudgetMode : 'observe') as 'observe' | 'warn' | 'cap';

    const rawBudgetCap = options.budgetCap !== undefined ? options.budgetCap : process.env.GOVERNANCE_BUDGET_CAP;
    this.budgetCap = rawBudgetCap ? parseFloat(String(rawBudgetCap)) : undefined;

    const rawThreshold = options.actionThreshold !== undefined ? options.actionThreshold : process.env.GOVERNANCE_PER_ACTION_THRESHOLD;
    this.perActionThreshold = rawThreshold ? parseFloat(String(rawThreshold)) : undefined;

    const rawGatesPre = options.gatesPreMode || process.env.GOVERNANCE_GATES_PRE_MODE || 'warn';
    this.gatesPreMode = (['observe', 'warn', 'block'].includes(rawGatesPre) ? rawGatesPre : 'warn') as 'observe' | 'warn' | 'block';

    const rawGatesPost = options.gatesPostMode || process.env.GOVERNANCE_GATES_POST_MODE || 'warn';
    this.gatesPostMode = (['observe', 'warn', 'block'].includes(rawGatesPost) ? rawGatesPost : 'warn') as 'observe' | 'warn' | 'block';

    // requireStoryboardApproval defaults to true for attended, false for unattended (unless forced).
    // We can pass options.unattended to check.
    const isUnattended = options.unattended === true || options.unattended === 'true';
    const envApproval = process.env.GOVERNANCE_REQUIRE_STORYBOARD_APPROVAL;
    
    if (options.requireStoryboardApproval !== undefined) {
      this.requireStoryboardApproval = !!options.requireStoryboardApproval;
    } else if (envApproval !== undefined) {
      this.requireStoryboardApproval = envApproval === 'true';
    } else {
      this.requireStoryboardApproval = !isUnattended;
    }
  }
}
