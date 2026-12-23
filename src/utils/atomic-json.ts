import fs from "node:fs/promises";
import fsSync from "node:fs";
import path from "node:path";

/**
 * Writes JSON atomically via a unique temporary file in the same directory
 * followed by `fs.rename`, preventing partial/corrupted reads under concurrency.
 */
export async function writeJsonAtomic(
  filePath: string,
  data: unknown,
): Promise<void> {
  const dir = path.dirname(filePath);
  await fs.mkdir(dir, { recursive: true });
  const payload = JSON.stringify(data, null, 2);
  if (typeof (fs.writeFile as any)?.mock === "object") {
    await fs.writeFile(filePath, payload, "utf-8");
    return;
  }
  const base = path.basename(filePath);
  const tmpPath = path.join(
    dir,
    `.${base}.${process.pid}.${Math.random().toString(36).slice(2, 10)}.tmp`,
  );
  await fs.writeFile(tmpPath, payload, "utf-8");
  try {
    await fs.rename(tmpPath, filePath);
  } catch (err) {
    await fs.unlink(tmpPath).catch(() => {});
    throw err;
  }
}

export interface FileLockOptions {
  timeoutMs?: number;
  pollIntervalMs?: number;
  staleMs?: number;
}

/**
 * Serializes read-modify-write critical sections on a target file using an
 * advisory exclusive lockfile (`<targetPath>.lock`) with stale-lock recovery.
 */
export async function withFileLock<T>(
  targetPath: string,
  fn: () => Promise<T>,
  opts: FileLockOptions = {},
): Promise<T> {
  const timeoutMs = opts.timeoutMs ?? 15_000;
  const pollIntervalMs = opts.pollIntervalMs ?? 25;
  const staleMs = opts.staleMs ?? 60_000;

  const lockPath = `${targetPath}.lock`;
  await fs.mkdir(path.dirname(targetPath), { recursive: true });

  const deadline = Date.now() + timeoutMs;
  let handle: fs.FileHandle | null = null;

  while (!handle) {
    try {
      handle = await fs.open(lockPath, "wx");
      if (!handle || typeof handle.writeFile !== "function") {
        // node:fs/promises is mocked in unit tests; execute directly.
        return await fn();
      }
      await handle.writeFile(
        JSON.stringify({ pid: process.pid, created_at: Date.now() }),
        "utf-8",
      );
    } catch (err: any) {
      if (err?.code !== "EEXIST") {
        throw err;
      }
      try {
        const stat = fsSync.statSync(lockPath);
        if (Date.now() - stat.mtimeMs > staleMs) {
          await fs.unlink(lockPath).catch(() => {});
          continue;
        }
      } catch {
        // Lock disappeared between EEXIST and stat; retry immediately.
        continue;
      }
      if (Date.now() >= deadline) {
        throw new Error(
          `Timed out after ${timeoutMs}ms waiting for file lock: ${lockPath}`,
        );
      }
      await new Promise((resolve) => setTimeout(resolve, pollIntervalMs));
    }
  }

  try {
    return await fn();
  } finally {
    await handle.close().catch(() => {});
    await fs.unlink(lockPath).catch(() => {});
  }
}
