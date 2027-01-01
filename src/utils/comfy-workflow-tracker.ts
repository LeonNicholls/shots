export interface ComfyWorkflowState {
  tag: string;
  consecutiveCount: number;
}

const workflowStateByUrl = new Map<string, ComfyWorkflowState>();

function normalizeComfyUrl(url: string): string {
  return String(url || '').trim().replace(/\/+$/, '').toLowerCase();
}

/**
 * Returns the last tracked ComfyUI workflow tag and consecutive count for a given server URL.
 */
export function getComfyWorkflowState(url: string): ComfyWorkflowState | undefined {
  return workflowStateByUrl.get(normalizeComfyUrl(url));
}

/**
 * Records execution of a ComfyUI workflow tag for a server URL so callers can skip redundant full model unloads
 * across consecutive identical workflows while forcing a full reboot on workflow switches or periodic intervals.
 */
export function recordComfyWorkflow(url: string, tag: string, resetCount = false): ComfyWorkflowState {
  const key = normalizeComfyUrl(url);
  const prev = workflowStateByUrl.get(key);
  const nextCount = !resetCount && prev && prev.tag === tag ? prev.consecutiveCount + 1 : 1;
  const state: ComfyWorkflowState = { tag, consecutiveCount: nextCount };
  workflowStateByUrl.set(key, state);
  return state;
}

/**
 * Removes tracked ComfyUI workflow state for a given server URL (e.g. after unloading models).
 */
export function clearComfyWorkflowState(url: string): void {
  workflowStateByUrl.delete(normalizeComfyUrl(url));
}

/**
 * Clears all tracked ComfyUI workflow state (primarily for unit test isolation).
 */
export function resetComfyWorkflowTracker(): void {
  workflowStateByUrl.clear();
}
