/**
 * errors.ts — diagnostic types and codes for the linter.
 * One LintDiagnostic per problem; the runner asserts on { code, line, entity }.
 */

export type Severity = "error" | "warning";

export interface LintDiagnostic {
  code: string; // e.g. "E002"
  severity: Severity;
  entity: string; // the offending token, e.g. "$PENNY_JAR"
  line: number; // 1-based, relative to source file
  message: string;
  suggestion?: string; // did-you-mean, when applicable
}

export interface LintResult {
  diagnostics: LintDiagnostic[];
  render_ready: boolean;
  get errors(): LintDiagnostic[];
  get warnings(): LintDiagnostic[];
  error_codes: string[];
}

export const ERROR_MESSAGES: Record<string, string> = {
  E001: "character is referenced but never declared in CAST",
  E002: "prop is used but never defined in PROPS or inline",
  E003: "set is referenced but never declared in SETS",
  E004: "zone is not listed in the current set's zones",
  E005: "declared entity is missing a required field",
  E006: "entity is defined twice with conflicting bodies",
  E007: "unresolved stub remains at render time",
  E008: "axis references a character not declared in CAST",
  E009: "unknown field or directive key",
  E010: "set_id not found in the standing-set registry",
  E011: "field value failed type validation",
  E012: "camera is referenced but never declared in CAMERAS",
  E013: "surveillance script requires every beat to declare a valid cam: directive",
  E014: "timestamp monotonicity violation — time must not flow backward on camera feed",
  E015: "loop state or persistent prop inconsistency",
  E016: "non-persistent prop is missing from reset_state in loop declaration",
  E017: "anchor or motif references an undeclared prop, character, zone, or motif",
  E018: "part directive sequence must be contiguous, monotonic, and complete across beats",
  E019: "graphic overlay is referenced (^NAME) but never declared in GRAPHICS",
  E020: "addressing_lens is only permitted on on-air beats in broadcast contexts or host bookends",
  E021: "graphics cannot be active during off-air beats (must be gfx: none)",
  W001: "entity is declared in block but never referenced in screenplay body",
  W002: "set declaration does not define all four wall directions",
  W003: "beat establishes an axis of action but does not specify a coverage a_side",
  W004: "character is declared without a voice filepath",
  W005: "prop sigil ($NAME) used inside spoken dialogue text",
  W006: "zone is declared in ZONES block but never referenced in screenplay body",
  W007: "beat has axis of action but no blocking annotation",
  W008: "solving clue or key prop is not established prior to the final reveal",
  W009: "missing part directive structure — act-level Fair Play and pacing audits were skipped",
  W010: "part dialogue word count exceeds micro-video pacing budget",
  W011: "emergency broadcast part should contain both on-air and off-air beats",
  W012: "blocking pose_id is unknown or incompatible with declared posture",
};

export function makeResult(diagnostics: LintDiagnostic[]): LintResult {
  const errors = diagnostics.filter((d) => d.severity === "error");
  return {
    diagnostics,
    render_ready: errors.length === 0,
    get errors() {
      return diagnostics.filter((d) => d.severity === "error");
    },
    get warnings() {
      return diagnostics.filter((d) => d.severity === "warning");
    },
    error_codes: errors.map((e) => e.code),
  };
}

/** Levenshtein for did-you-mean suggestions (E003/E010/etc). */
export function nearest(target: string, candidates: string[]): string | undefined {
  let best: string | undefined;
  let bestD = Infinity;
  for (const c of candidates) {
    const d = lev(target, c);
    if (d < bestD) {
      bestD = d;
      best = c;
    }
  }
  // only suggest if it's a near-miss, not a wild guess
  return bestD <= Math.max(2, Math.floor(target.length / 3)) ? best : undefined;
}

function lev(a: string, b: string): number {
  const m = a.length;
  const n = b.length;
  const dp = Array.from({ length: m + 1 }, (_, i) => [i, ...Array(n).fill(0)]);
  for (let j = 0; j <= n; j++) dp[0][j] = j;
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      dp[i][j] = Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost);
    }
  }
  return dp[m][n];
}
