# Condition-Based Waiting

## Overview

Flaky tests and race conditions happen when code guesses at timing with arbitrary delays (`setTimeout`, `sleep`) while waiting for ComfyUI WebSocket jobs, FFmpeg streams, SSE events, or background Blender processes.

**Core principle:** Wait for the explicit condition or state transition you care about, never a guess about how long it takes.

## When to Use

- Tests or providers contain arbitrary delays (`setTimeout`, `sleep`) waiting for async work
- Tests are flaky when run in parallel via `npx vitest run`
- Waiting for ComfyUI prompt completion, Video Village SSE updates, or file creation on disk

## Core Pattern

```typescript
// ❌ BEFORE: Guessing at timing
await new Promise(r => setTimeout(r, 200));
expect(jobRegistry.getStatus(jobId)).toBe('completed');

// ✅ AFTER: Polling for the explicit condition with a clear timeout error
await waitFor(
  () => jobRegistry.getStatus(jobId) === 'completed',
  `job ${jobId} to complete`,
  5000
);
```

## Generic Polling Helper

```typescript
async function waitFor<T>(
  condition: () => T | undefined | null | false,
  description: string,
  timeoutMs = 5000
): Promise<T> {
  const startTime = Date.now();
  while (true) {
    const result = condition();
    if (result) return result;
    if (Date.now() - startTime > timeoutMs) {
      throw new Error(`Timeout waiting for ${description} after ${timeoutMs}ms`);
    }
    await new Promise(r => setTimeout(r, 10));
  }
}
```

## Common Mistakes

- **Stale state capture:** Reading a variable or `fs.statSync` once before the loop instead of calling the getter inside `condition()`.
- **Missing timeout:** Polling forever when a background process crashes; always include `timeoutMs` and surface the underlying job `.log` error.
- **UI cache staleness:** In Video Village (`src/village/`), trigger media reloads only when server `media_mtime` (`fs.statSync().mtimeMs`) changes rather than using fixed timers after job launch.

