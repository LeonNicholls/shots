import { GoogleGenAI } from '@google/genai';
import { AsyncLocalStorage } from 'node:async_hooks';
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';
import { ImageProvider, ImageProviderOptions, SceneShot } from '../../types/providers';
import {
  GeminiImageProvider,
  GeminiImageRequestSpec,
  buildEditMannequinSpec,
  buildGenerateImageSpec,
  detectMimeType,
} from './gemini-image-provider';

/**
 * Simple FIFO async semaphore to cap concurrency for local GPU work (ComfyUI/Ollama)
 * or cloud LLM helper requests inside parallel batch waves.
 */
export class AsyncSemaphore {
  private active = 0;
  private waiters: Array<() => void> = [];

  constructor(private readonly maxConcurrency: number) {
    if (!Number.isInteger(maxConcurrency) || maxConcurrency < 1) {
      throw new Error(`AsyncSemaphore maxConcurrency must be >= 1, got ${maxConcurrency}`);
    }
  }

  async run<T>(fn: () => Promise<T>): Promise<T> {
    await this.acquire();
    try {
      return await fn();
    } finally {
      this.release();
    }
  }

  private acquire(): Promise<void> {
    if (this.active < this.maxConcurrency) {
      this.active++;
      return Promise.resolve();
    }
    return new Promise<void>((resolve) => {
      this.waiters.push(() => {
        this.active++;
        resolve();
      });
    });
  }

  private release(): void {
    this.active--;
    const next = this.waiters.shift();
    if (next) next();
  }
}

export interface GeminiBatchImageProviderOptions {
  workDir: string;
  batchMinSize?: number;
  pollIntervalMs?: number;
  realTimeProvider?: GeminiImageProvider;
  aiClient?: any;
}

interface UploadedFileRef {
  uri: string;
  name: string;
  mimeType: string;
  uploadedAt: number;
}

interface BatchJobManifest {
  jobName: string;
  inputHash: string;
  model: string;
  displayName: string;
  state: string;
  createdAt: string;
  updatedAt: string;
  inputJsonlPath: string;
  resultFilePath?: string;
  requestCount: number;
}

interface PendingBatchRequest {
  key: string;
  spec: GeminiImageRequestSpec;
  realTimeFallbackFn: () => Promise<Buffer>;
  resolve: (buffer: Buffer) => void;
  reject: (err: unknown) => void;
}

interface WorkerContext {
  workerId: number;
  callSeq: number;
}

const FILES_TTL_SAFE_MS = 36 * 60 * 60 * 1000; // Re-upload after 36h (Files API expires at 48h)
const TERMINAL_JOB_STATES = new Set([
  'JOB_STATE_SUCCEEDED',
  'JOB_STATE_FAILED',
  'JOB_STATE_CANCELLED',
  'JOB_STATE_EXPIRED',
]);

function extForMimeType(mimeType: string): string {
  if (mimeType === 'image/jpeg') return 'jpg';
  if (mimeType === 'image/webp') return 'webp';
  return 'png';
}

function sha256Hex(data: Buffer | string): string {
  return crypto.createHash('sha256').update(data).digest('hex');
}

function extractImageFromParts(parts: any[] | undefined): Buffer | null {
  if (!Array.isArray(parts)) return null;
  for (const part of parts) {
    if (!part || part.thought) continue;
    const inline = part.inlineData || part.inline_data;
    if (inline?.data) {
      return Buffer.from(inline.data, 'base64');
    }
  }
  return null;
}

/**
 * Gemini Batch API image provider with barrier-coalescing wave scheduling,
 * Files API reference image deduplication, and crash-resilient job resumption.
 */
export class GeminiBatchImageProvider implements ImageProvider {
  private ai: any;
  private realTimeProvider: GeminiImageProvider;
  private workDir: string;
  private batchMinSize: number;
  private pollIntervalMs: number;

  private workerStorage = new AsyncLocalStorage<WorkerContext>();
  private inWave = false;
  private currentWaveLabel = 'wave';
  private workingCount = 0;
  private flushing = false;
  private flushSeq = 0;
  private pending: PendingBatchRequest[] = [];
  private standaloneCounter = 0;

  private uploadedFilesMap = new Map<string, UploadedFileRef>();
  private uploadCacheLoaded = false;
  private uploadCacheLoadPromise: Promise<void> | null = null;
  private inFlightUploads = new Map<string, Promise<UploadedFileRef>>();
  private uploadCacheWriteChain: Promise<void> = Promise.resolve();

  constructor(
    apiKey: string,
    private modelName: string = 'gemini-nano-banana-3',
    options: GeminiBatchImageProviderOptions
  ) {
    this.ai = options.aiClient || new GoogleGenAI({ apiKey });
    this.realTimeProvider = options.realTimeProvider || new GeminiImageProvider(apiKey, modelName);
    this.workDir = options.workDir;
    const rawMin = options.batchMinSize ?? 2;
    this.batchMinSize = Number.isInteger(rawMin) && rawMin >= 1 ? rawMin : 2;
    this.pollIntervalMs = options.pollIntervalMs ?? 15_000;
  }

  getRealTimeProvider(): ImageProvider {
    return this.realTimeProvider;
  }

  /**
   * Executes `workerFn` across all `items` concurrently and automatically coalesces
   * all `generateImage()` / `editMannequin()` calls at each synchronous step boundary
   * into one Batch API job per pass.
   */
  async runWave<T, R>(
    waveLabel: string,
    items: T[],
    workerFn: (item: T, index: number) => Promise<R>
  ): Promise<PromiseSettledResult<R>[]> {
    if (this.inWave) {
      throw new Error('Nested GeminiBatchImageProvider.runWave() calls are not supported.');
    }
    if (items.length === 0) {
      return [];
    }

    this.inWave = true;
    this.currentWaveLabel = waveLabel;
    this.workingCount = items.length;
    this.flushing = false;
    this.flushSeq = 0;
    this.pending = [];

    try {
      return await Promise.allSettled(
        items.map((item, index) => {
          const ctx: WorkerContext = { workerId: index, callSeq: 0 };
          return this.workerStorage.run(ctx, async () => {
            try {
              return await workerFn(item, index);
            } finally {
              this.workingCount--;
              void this.maybeFlush();
            }
          });
        })
      );
    } finally {
      this.inWave = false;
      this.workingCount = 0;
      this.flushing = false;
      this.pending = [];
    }
  }

  async generateImage(prompt: string, options?: ImageProviderOptions): Promise<Buffer> {
    const hasMultiTurnRefinement = Boolean(options?.variations && options.variations > 1 && options?.scorer);
    if (!this.inWave || hasMultiTurnRefinement) {
      return this.realTimeProvider.generateImage(prompt, options);
    }

    const spec = buildGenerateImageSpec(prompt, this.modelName, options);
    return this.enqueueInWave(spec, () => this.realTimeProvider.generateImage(prompt, options));
  }

  async editMannequin(
    sceneImage: Buffer,
    characterSheets: Buffer[],
    editPrompt: string,
    options?: ImageProviderOptions
  ): Promise<Buffer> {
    if (!this.inWave) {
      return this.realTimeProvider.editMannequin(sceneImage, characterSheets, editPrompt, options);
    }

    const spec = buildEditMannequinSpec(sceneImage, characterSheets, editPrompt, this.modelName, options);
    return this.enqueueInWave(spec, () =>
      this.realTimeProvider.editMannequin(sceneImage, characterSheets, editPrompt, options)
    );
  }

  async generateSceneShots(
    fixedContinuityBlock: string,
    shots: SceneShot[],
    options?: ImageProviderOptions
  ): Promise<Buffer[]> {
    console.warn(
      '⚠️ [Batch] Contextual generateSceneShots chains sequentially per shot and is not batchable; delegating to real-time GeminiImageProvider.'
    );
    return this.realTimeProvider.generateSceneShots(fixedContinuityBlock, shots, options);
  }

  private nextRequestKey(): string {
    const ctx = this.workerStorage.getStore();
    if (ctx) {
      ctx.callSeq++;
      return `w${String(ctx.workerId).padStart(4, '0')}_s${String(ctx.callSeq).padStart(2, '0')}`;
    }
    this.standaloneCounter++;
    return `ext_${String(this.standaloneCounter).padStart(4, '0')}`;
  }

  private enqueueInWave(
    spec: GeminiImageRequestSpec,
    realTimeFallbackFn: () => Promise<Buffer>
  ): Promise<Buffer> {
    const key = this.nextRequestKey();
    return new Promise<Buffer>((resolve, reject) => {
      this.workingCount--;
      this.pending.push({
        key,
        spec,
        realTimeFallbackFn,
        resolve,
        reject,
      });
      void this.maybeFlush();
    });
  }

  private async maybeFlush(): Promise<void> {
    if (this.flushing || this.workingCount !== 0 || this.pending.length === 0) {
      return;
    }

    this.flushing = true;
    const batch = this.pending.splice(0);
    this.flushSeq++;
    const passLabel = `${this.currentWaveLabel}_pass${this.flushSeq}`;

    let outcomes: Array<{ status: 'fulfilled'; value: Buffer } | { status: 'rejected'; reason: unknown }> = [];

    try {
      if (batch.length < this.batchMinSize) {
        console.log(
          `  ⚡ [Batch] ${passLabel}: ${batch.length} request(s) < batchMinSize (${this.batchMinSize}); executing via real-time API.`
        );
        const settled = await Promise.allSettled(batch.map((item) => item.realTimeFallbackFn()));
        outcomes = settled;
      } else {
        const resultMap = await this.submitAndCollectBatch(passLabel, batch);
        outcomes = batch.map((item) => {
          const outcome = resultMap.get(item.key);
          if (!outcome) {
            return {
              status: 'rejected' as const,
              reason: new Error(`Batch job completed without a response for key "${item.key}".`),
            };
          }
          if (outcome.error) {
            return { status: 'rejected' as const, reason: outcome.error };
          }
          return { status: 'fulfilled' as const, value: outcome.buffer! };
        });
      }
    } catch (batchErr) {
      outcomes = batch.map(() => ({ status: 'rejected' as const, reason: batchErr }));
    }

    // CRITICAL: restore workingCount and clear flushing synchronously BEFORE resuming workers
    // so microtasks woken by resolve/reject are properly accounted for before the next flush check.
    this.workingCount += batch.length;
    this.flushing = false;

    for (let i = 0; i < batch.length; i++) {
      const item = batch[i];
      const outcome = outcomes[i];
      if (outcome.status === 'fulfilled') {
        item.resolve(outcome.value);
      } else {
        item.reject(outcome.reason);
      }
    }
  }

  private async ensureUploadCacheLoaded(): Promise<void> {
    if (this.uploadCacheLoaded) return;
    if (this.uploadCacheLoadPromise) return this.uploadCacheLoadPromise;

    this.uploadCacheLoadPromise = (async () => {
      await fs.mkdir(this.workDir, { recursive: true });
      const cachePath = path.join(this.workDir, 'uploaded_files.json');
      try {
        const raw = await fs.readFile(cachePath, 'utf8');
        const parsed = JSON.parse(raw) as Record<string, UploadedFileRef>;
        for (const [k, v] of Object.entries(parsed)) {
          if (v && v.uri && v.uploadedAt) {
            this.uploadedFilesMap.set(k, v);
          }
        }
      } catch {
        // No existing cache on disk
      }
      this.uploadCacheLoaded = true;
    })();

    return this.uploadCacheLoadPromise;
  }

  private persistUploadCache(): Promise<void> {
    const cachePath = path.join(this.workDir, 'uploaded_files.json');
    const obj: Record<string, UploadedFileRef> = {};
    for (const [k, v] of this.uploadedFilesMap.entries()) {
      obj[k] = v;
    }
    this.uploadCacheWriteChain = this.uploadCacheWriteChain
      .then(() => fs.writeFile(cachePath, JSON.stringify(obj, null, 2), 'utf8'))
      .catch((err) => {
        console.warn(`⚠️ [Batch] Failed to persist upload cache:`, err);
      });
    return this.uploadCacheWriteChain;
  }

  private async uploadBufferOnce(buffer: Buffer, explicitMimeType?: string): Promise<UploadedFileRef> {
    await this.ensureUploadCacheLoaded();
    const mimeType = explicitMimeType || detectMimeType(buffer);
    const hash = sha256Hex(buffer);

    const cached = this.uploadedFilesMap.get(hash);
    if (cached && Date.now() - cached.uploadedAt < FILES_TTL_SAFE_MS) {
      return cached;
    }

    const inFlight = this.inFlightUploads.get(hash);
    if (inFlight) {
      return inFlight;
    }

    const uploadPromise = (async () => {
      const uploadsDir = path.join(this.workDir, 'uploads');
      await fs.mkdir(uploadsDir, { recursive: true });
      const ext = extForMimeType(mimeType);
      const filePath = path.join(uploadsDir, `${hash.slice(0, 16)}.${ext}`);
      try {
        await fs.access(filePath);
      } catch {
        await fs.writeFile(filePath, buffer);
      }

      const uploaded = await this.ai.files.upload({
        file: filePath,
        config: { mimeType },
      });

      const ref: UploadedFileRef = {
        uri: uploaded.uri || uploaded.name,
        name: uploaded.name,
        mimeType: uploaded.mimeType || mimeType,
        uploadedAt: Date.now(),
      };
      this.uploadedFilesMap.set(hash, ref);
      await this.persistUploadCache();
      return ref;
    })();

    this.inFlightUploads.set(hash, uploadPromise);
    try {
      return await uploadPromise;
    } finally {
      this.inFlightUploads.delete(hash);
    }
  }

  private computeBatchInputHash(sortedBatch: PendingBatchRequest[]): string {
    const canonical = sortedBatch.map((item) => ({
      key: item.key,
      model: this.modelName,
      systemInstruction: item.spec.systemInstruction,
      aspectRatio: item.spec.aspectRatio,
      imageSize: item.spec.imageSize,
      safetySettings: item.spec.safetySettings,
      parts: item.spec.parts.map((p) =>
        p.buffer
          ? { sha256: sha256Hex(p.buffer), mimeType: p.mimeType || detectMimeType(p.buffer) }
          : { text: p.text }
      ),
    }));
    return sha256Hex(JSON.stringify(canonical));
  }

  private async uploadJsonlFile(jsonlPath: string): Promise<any> {
    try {
      return await this.ai.files.upload({
        file: jsonlPath,
        config: { mimeType: 'application/jsonl' },
      });
    } catch (err) {
      const msg = String((err as Error)?.message || err);
      if (/mime|jsonl|unsupported|invalid/i.test(msg)) {
        console.warn(`  ⚠️ [Batch] Upload with mimeType "application/jsonl" rejected (${msg}); retrying with "text/plain"...`);
        return await this.ai.files.upload({
          file: jsonlPath,
          config: { mimeType: 'text/plain' },
        });
      }
      throw err;
    }
  }

  private async submitAndCollectBatch(
    passLabel: string,
    batch: PendingBatchRequest[]
  ): Promise<Map<string, { buffer?: Buffer; error?: Error }>> {
    await fs.mkdir(this.workDir, { recursive: true });
    const sortedBatch = [...batch].sort((a, b) => a.key.localeCompare(b.key));
    const inputHash = this.computeBatchInputHash(sortedBatch);
    const shortHash = inputHash.slice(0, 16);
    const safeLabel = passLabel.replace(/[^a-zA-Z0-9_-]/g, '_');

    const manifestPath = path.join(this.workDir, `job_${safeLabel}_${shortHash}.json`);
    const inputJsonlPath = path.join(this.workDir, `input_${safeLabel}_${shortHash}.jsonl`);
    const resultsJsonlPath = path.join(this.workDir, `results_${safeLabel}_${shortHash}.jsonl`);

    let existingManifest: BatchJobManifest | undefined;
    try {
      existingManifest = JSON.parse(await fs.readFile(manifestPath, 'utf8')) as BatchJobManifest;
    } catch {
      // No existing manifest
    }

    // Replay cached results immediately if a prior run already succeeded and saved results
    if (
      existingManifest?.state === 'JOB_STATE_SUCCEEDED' &&
      existingManifest.resultFilePath
    ) {
      try {
        const cachedRaw = await fs.readFile(existingManifest.resultFilePath, 'utf8');
        console.log(
          `  ♻️ [Batch] Replaying cached succeeded results for ${passLabel} (${existingManifest.jobName})`
        );
        return this.parseResultsJsonl(cachedRaw, sortedBatch);
      } catch {
        // Fall through to check job on server or re-submit
      }
    }

    let batchJob: any;
    const resumablePriorJob =
      existingManifest?.jobName &&
      existingManifest.state !== 'JOB_STATE_FAILED' &&
      existingManifest.state !== 'JOB_STATE_CANCELLED' &&
      existingManifest.state !== 'JOB_STATE_EXPIRED';

    if (resumablePriorJob && existingManifest) {
      console.log(
        `  🔄 [Batch] Resuming existing batch job for ${passLabel}: ${existingManifest.jobName} (last state: ${existingManifest.state})`
      );
      batchJob = await this.ai.batches.get({ name: existingManifest.jobName });
    } else {
      console.log(
        `  📦 [Batch] Preparing ${passLabel} (${sortedBatch.length} requests, model: ${this.modelName})...`
      );

      // Deduplicate and upload all referenced image buffers via Files API
      const jsonlLines: string[] = [];
      for (const item of sortedBatch) {
        const serializedParts: any[] = [];
        for (const p of item.spec.parts) {
          if (p.buffer) {
            const uploadedRef = await this.uploadBufferOnce(p.buffer, p.mimeType);
            serializedParts.push({
              file_data: {
                file_uri: uploadedRef.uri,
                mime_type: uploadedRef.mimeType,
              },
            });
          } else if (p.text !== undefined) {
            serializedParts.push({ text: p.text });
          }
        }

        const lineObj = {
          key: item.key,
          request: {
            contents: [
              {
                role: 'user',
                parts: serializedParts,
              },
            ],
            system_instruction: {
              parts: [{ text: item.spec.systemInstruction }],
            },
            generation_config: {
              response_modalities: ['IMAGE'],
              thinking_config: {
                thinking_level: 'MINIMAL',
              },
              image_config: {
                aspect_ratio: item.spec.aspectRatio,
                image_size: item.spec.imageSize,
              },
            },
            safety_settings: item.spec.safetySettings,
          },
        };
        jsonlLines.push(JSON.stringify(lineObj));
      }

      await fs.writeFile(inputJsonlPath, jsonlLines.join('\n') + '\n', 'utf8');
      const uploadedJsonl = await this.uploadJsonlFile(inputJsonlPath);
      const displayName = `shots_${safeLabel}_${shortHash}`;

      batchJob = await this.ai.batches.create({
        model: this.modelName,
        src: uploadedJsonl.name,
        config: { displayName },
      });

      const newManifest: BatchJobManifest = {
        jobName: batchJob.name,
        inputHash,
        model: this.modelName,
        displayName,
        state: batchJob.state || 'JOB_STATE_PENDING',
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
        inputJsonlPath,
        requestCount: sortedBatch.length,
      };
      await fs.writeFile(manifestPath, JSON.stringify(newManifest, null, 2), 'utf8');
      existingManifest = newManifest;
      console.log(`  🚀 [Batch] Created batch job: ${batchJob.name} (state: ${newManifest.state})`);
    }

    const activeJobName = batchJob.name || existingManifest!.jobName;
    const onSigInt = () => {
      console.warn(
        `\n⚠️ [Batch] Interrupted while waiting for job ${activeJobName}. Re-run the same command to resume polling without re-submitting.`
      );
    };
    process.once('SIGINT', onSigInt);

    try {
      let currentInterval = this.pollIntervalMs;
      while (!TERMINAL_JOB_STATES.has(batchJob.state || '')) {
        console.log(`  ⏳ [Batch] ${activeJobName} state: ${batchJob.state}. Polling again in ${(currentInterval / 1000).toFixed(1)}s...`);
        await new Promise((resolve) => setTimeout(resolve, currentInterval));
        currentInterval = Math.min(30_000, Math.round(currentInterval * 1.25));
        batchJob = await this.ai.batches.get({ name: activeJobName });
        if (existingManifest) {
          existingManifest.state = batchJob.state || existingManifest.state;
          existingManifest.updatedAt = new Date().toISOString();
          await fs.writeFile(manifestPath, JSON.stringify(existingManifest, null, 2), 'utf8');
        }
      }
    } finally {
      process.removeListener('SIGINT', onSigInt);
    }

    if (batchJob.state !== 'JOB_STATE_SUCCEEDED') {
      const errDetail =
        typeof batchJob.error === 'string'
          ? batchJob.error
          : batchJob.error?.message || JSON.stringify(batchJob.error || '');
      throw new Error(`Batch job ${activeJobName} ended with state ${batchJob.state}${errDetail ? `: ${errDetail}` : ''}`);
    }

    // Handle file output (primary) or inlinedResponses (defensive fallback)
    if (batchJob.dest?.fileName) {
      const downloaded = await this.ai.files.download({
        file: batchJob.dest.fileName,
        downloadPath: resultsJsonlPath,
      });

      let jsonlContent: string;
      try {
        jsonlContent = await fs.readFile(resultsJsonlPath, 'utf8');
      } catch {
        if (Buffer.isBuffer(downloaded)) {
          jsonlContent = downloaded.toString('utf8');
          await fs.writeFile(resultsJsonlPath, jsonlContent, 'utf8');
        } else if (typeof downloaded === 'string') {
          jsonlContent = downloaded;
          await fs.writeFile(resultsJsonlPath, jsonlContent, 'utf8');
        } else {
          throw new Error(`Downloaded batch results file was not written to ${resultsJsonlPath}`);
        }
      }

      if (existingManifest) {
        existingManifest.state = 'JOB_STATE_SUCCEEDED';
        existingManifest.resultFilePath = resultsJsonlPath;
        existingManifest.updatedAt = new Date().toISOString();
        await fs.writeFile(manifestPath, JSON.stringify(existingManifest, null, 2), 'utf8');
      }

      console.log(`  ✅ [Batch] Job ${activeJobName} succeeded; parsed ${sortedBatch.length} response(s).`);
      return this.parseResultsJsonl(jsonlContent, sortedBatch);
    }

    if (Array.isArray(batchJob.dest?.inlinedResponses)) {
      const map = new Map<string, { buffer?: Buffer; error?: Error }>();
      batchJob.dest.inlinedResponses.forEach((resp: any, idx: number) => {
        const key = resp?.metadata?.key || sortedBatch[idx]?.key;
        if (!key) return;
        if (resp?.error) {
          map.set(key, { error: new Error(resp.error.message || JSON.stringify(resp.error)) });
          return;
        }
        const imgBuf = extractImageFromParts(resp?.response?.candidates?.[0]?.content?.parts);
        if (imgBuf) {
          map.set(key, { buffer: imgBuf });
        } else {
          map.set(key, { error: new Error(`Batch inline response for "${key}" contained no image part.`) });
        }
      });
      return map;
    }

    throw new Error(`Batch job ${activeJobName} succeeded but returned neither dest.fileName nor dest.inlinedResponses.`);
  }

  private parseResultsJsonl(
    jsonlContent: string,
    sortedBatch: PendingBatchRequest[]
  ): Map<string, { buffer?: Buffer; error?: Error }> {
    const results = new Map<string, { buffer?: Buffer; error?: Error }>();
    const lines = jsonlContent.split('\n').filter((l) => l.trim().length > 0);

    lines.forEach((line, idx) => {
      const entry = JSON.parse(line);
      const key: string | undefined = entry.key || entry.metadata?.key || sortedBatch[idx]?.key;
      if (!key) return;

      if (entry.error) {
        const msg = typeof entry.error === 'string' ? entry.error : entry.error.message || JSON.stringify(entry.error);
        results.set(key, { error: new Error(`Batch item ${key} failed: ${msg}`) });
        return;
      }

      const parts = entry.response?.candidates?.[0]?.content?.parts;
      const imgBuf = extractImageFromParts(parts);
      if (imgBuf) {
        results.set(key, { buffer: imgBuf });
      } else {
        results.set(key, { error: new Error(`Batch item ${key} returned no non-thought image part.`) });
      }
    });

    return results;
  }
}
