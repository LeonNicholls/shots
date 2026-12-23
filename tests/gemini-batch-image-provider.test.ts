import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {
  GeminiBatchImageProvider,
  AsyncSemaphore,
} from '../src/pipeline/providers/gemini-batch-image-provider';

const PNG_HEADER = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
function makePngBuffer(tag: string): Buffer {
  return Buffer.concat([PNG_HEADER, Buffer.from(tag)]);
}

function makeInlinePart(data: Buffer | string, mimeType = 'image/png', thought = false) {
  const b64 = Buffer.isBuffer(data) ? data.toString('base64') : Buffer.from(data).toString('base64');
  const part: any = {
    inlineData: {
      mimeType,
      data: b64,
    },
  };
  if (thought) {
    part.thought = true;
  }
  return part;
}

describe('AsyncSemaphore', () => {
  it('caps concurrent executions at maxConcurrency and preserves FIFO progress', async () => {
    const sem = new AsyncSemaphore(2);
    let active = 0;
    let maxActive = 0;
    const order: number[] = [];

    await Promise.all(
      [0, 1, 2, 3, 4].map((i) =>
        sem.run(async () => {
          active++;
          maxActive = Math.max(maxActive, active);
          await new Promise((r) => setTimeout(r, 5));
          order.push(i);
          active--;
        })
      )
    );

    expect(maxActive).toBe(2);
    expect(order).toHaveLength(5);
  });

  it('rejects invalid maxConcurrency', () => {
    expect(() => new AsyncSemaphore(0)).toThrow();
    expect(() => new AsyncSemaphore(-1)).toThrow();
  });
});

describe('GeminiBatchImageProvider', () => {
  let workDir: string;

  beforeEach(async () => {
    workDir = await fs.mkdtemp(path.join(os.tmpdir(), 'shots-batch-test-'));
  });

  afterEach(async () => {
    await fs.rm(workDir, { recursive: true, force: true });
  });

  it('deduplicates identical reference buffers via SHA-256 Files API cache and formats JSONL with text/plain MIME fallback', async () => {
    const uploadedPayloads: Array<{ file: string; mimeType: string; content: string }> = [];
    let fileSeq = 0;
    let jsonlAttempt = 0;

    const mockAiClient = {
      files: {
        upload: vi.fn(async ({ file, config }: { file: string; config: { mimeType: string } }) => {
          const content = await fs.readFile(file, 'utf8');
          if (config.mimeType === 'application/jsonl' && jsonlAttempt === 0) {
            jsonlAttempt++;
            throw new Error('Unsupported MIME type: application/jsonl');
          }
          fileSeq++;
          uploadedPayloads.push({ file, mimeType: config.mimeType, content });
          return {
            name: `files/ref-${fileSeq}`,
            uri: `https://generativelanguage.googleapis.com/v1beta/files/ref-${fileSeq}`,
            mimeType: config.mimeType,
          };
        }),
        download: vi.fn(async ({ downloadPath }: { file: string; downloadPath: string }) => {
          const inputUpload = uploadedPayloads.find((u) => u.file.endsWith('.jsonl'))!;
          const reqLines = inputUpload.content.trim().split('\n').map((l) => JSON.parse(l));
          const resultLines = reqLines.map((req: any) =>
            JSON.stringify({
              key: req.key,
              response: {
                candidates: [
                  {
                    content: {
                      parts: [makeInlinePart(`styled_${req.key}`)],
                    },
                  },
                ],
              },
            })
          );
          await fs.writeFile(downloadPath, resultLines.join('\n') + '\n', 'utf8');
        }),
      },
      batches: {
        create: vi.fn(async () => ({
          name: 'batches/job-dedup-1',
          state: 'JOB_STATE_PENDING',
        })),
        get: vi.fn(async () => ({
          name: 'batches/job-dedup-1',
          state: 'JOB_STATE_SUCCEEDED',
          dest: { fileName: 'files/results-dedup-1' },
        })),
      },
    };

    const realTimeStub = {
      generateImage: vi.fn(),
      editMannequin: vi.fn(),
      generateSceneShots: vi.fn(),
    } as any;

    const provider = new GeminiBatchImageProvider('test-key', 'gemini-nano-banana-2.1', {
      workDir,
      batchMinSize: 2,
      pollIntervalMs: 1,
      realTimeProvider: realTimeStub,
      aiClient: mockAiClient,
    });

    const sharedSheet = makePngBuffer('SHARED_CHARACTER_SHEET_BYTES');
    const sharedScene = makePngBuffer('SHARED_SCENE_BEAUTY');

    const results = await provider.runWave('dedup_test', [0, 1, 2], async (idx) => {
      return provider.editMannequin(
        sharedScene,
        [sharedSheet],
        `Edit frame ${idx}`,
        { imageSize: '2k' as any, aspectRatio: '16:9' }
      );
    });

    expect(results.every((r) => r.status === 'fulfilled')).toBe(true);
    expect(realTimeStub.editMannequin).not.toHaveBeenCalled();

    // 2 unique image buffers (sharedScene + sharedSheet) + 1 successful JSONL upload
    // plus the 1 rejected application/jsonl attempt before text/plain retry
    expect(mockAiClient.files.upload).toHaveBeenCalledTimes(4);
    expect(uploadedPayloads.filter((u) => !u.file.endsWith('.jsonl'))).toHaveLength(2);
    const jsonlUpload = uploadedPayloads.find((u) => u.file.endsWith('.jsonl'))!;
    expect(jsonlUpload.mimeType).toBe('text/plain');

    const parsedRequests = jsonlUpload.content.trim().split('\n').map((l) => JSON.parse(l));
    expect(parsedRequests).toHaveLength(3);

    // Every line should reuse the same two uploaded file_uri values
    const firstFileUris = parsedRequests[0].request.contents[0].parts
      .filter((p: any) => p.file_data)
      .map((p: any) => p.file_data.file_uri);
    expect(firstFileUris).toHaveLength(2);

    for (const req of parsedRequests) {
      expect(req.request.system_instruction.parts[0].text.length).toBeGreaterThan(0);
      expect(req.request.generation_config.response_modalities).toEqual(['IMAGE']);
      expect(req.request.generation_config.thinking_config).toEqual({ thinking_level: 'MINIMAL' });
      expect(req.request.generation_config.image_config).toEqual({
        aspect_ratio: '16:9',
        image_size: '2K', // uppercase K enforced
      });
      const fileUris = req.request.contents[0].parts
        .filter((p: any) => p.file_data)
        .map((p: any) => p.file_data.file_uri);
      expect(fileUris).toEqual(firstFileUris);
    }
  });

  it('filters part.thought interim images, supports inline_data snake_case, and isolates per-item errors', async () => {
    let lastJsonl = '';
    const mockAiClient = {
      files: {
        upload: vi.fn(async ({ file, config }: { file: string; config: { mimeType: string } }) => {
          if (file.endsWith('.jsonl')) {
            lastJsonl = await fs.readFile(file, 'utf8');
          }
          return {
            name: 'files/upload-1',
            uri: 'https://generativelanguage.googleapis.com/v1beta/files/upload-1',
            mimeType: config.mimeType,
          };
        }),
        download: vi.fn(async ({ downloadPath }: { file: string; downloadPath: string }) => {
          const reqs = lastJsonl.trim().split('\n').map((l) => JSON.parse(l));
          const lines = [
            JSON.stringify({
              key: reqs[0].key,
              response: {
                candidates: [
                  {
                    content: {
                      parts: [
                        makeInlinePart('INTERIM_THOUGHT_IMAGE', 'image/png', true),
                        { thought: true, text: 'Drafting composition...' },
                        makeInlinePart('FINAL_IMAGE_0', 'image/png', false),
                      ],
                    },
                  },
                ],
              },
            }),
            JSON.stringify({
              key: reqs[1].key,
              response: {
                candidates: [
                  {
                    content: {
                      parts: [
                        {
                          inline_data: {
                            mime_type: 'image/jpeg',
                            data: Buffer.from('FINAL_IMAGE_1_SNAKE').toString('base64'),
                          },
                        },
                      ],
                    },
                  },
                ],
              },
            }),
            JSON.stringify({
              key: reqs[2].key,
              error: { code: 400, message: 'Safety block on frame 2' },
            }),
          ];
          await fs.writeFile(downloadPath, lines.join('\n') + '\n', 'utf8');
        }),
      },
      batches: {
        create: vi.fn(async () => ({ name: 'batches/filter-1', state: 'JOB_STATE_PENDING' })),
        get: vi.fn(async () => ({
          name: 'batches/filter-1',
          state: 'JOB_STATE_SUCCEEDED',
          dest: { fileName: 'files/filter-results-1' },
        })),
      },
    };

    const provider = new GeminiBatchImageProvider('test-key', 'gemini-nano-banana-2.1', {
      workDir,
      batchMinSize: 2,
      pollIntervalMs: 1,
      realTimeProvider: {} as any,
      aiClient: mockAiClient,
    });

    const settled = await provider.runWave('filter_test', [0, 1, 2], async (idx) => {
      return provider.generateImage(`Prompt ${idx}`, { resolution: '1K' });
    });

    expect(settled[0].status).toBe('fulfilled');
    expect((settled[0] as PromiseFulfilledResult<Buffer>).value.toString()).toBe('FINAL_IMAGE_0');

    expect(settled[1].status).toBe('fulfilled');
    expect((settled[1] as PromiseFulfilledResult<Buffer>).value.toString()).toBe('FINAL_IMAGE_1_SNAKE');

    expect(settled[2].status).toBe('rejected');
    expect(String((settled[2] as PromiseRejectedResult).reason)).toContain('Safety block on frame 2');
  });

  it('coalesces multi-pass workers across barriers and falls back to real-time when pending < batchMinSize', async () => {
    const submittedBatches: string[][] = [];
    const uploadedJsonlBySrc = new Map<string, string>();
    let seq = 0;

    const makeMockAi = () => ({
      files: {
        upload: vi.fn(async ({ file, config }: { file: string; config: { mimeType: string } }) => {
          seq++;
          const name = `files/u-${seq}`;
          if (file.endsWith('.jsonl')) {
            uploadedJsonlBySrc.set(name, await fs.readFile(file, 'utf8'));
          }
          return { name, uri: `uri://${name}`, mimeType: config.mimeType };
        }),
        download: vi.fn(async ({ file, downloadPath }: { file: string; downloadPath: string }) => {
          const jsonl = uploadedJsonlBySrc.get(file.replace('results/', '')) || '';
          const reqs = jsonl.trim().split('\n').map((l) => JSON.parse(l));
          const out = reqs.map((r: any) =>
            JSON.stringify({
              key: r.key,
              response: {
                candidates: [{ content: { parts: [makeInlinePart(`batch_${r.key}`)] } }],
              },
            })
          );
          await fs.writeFile(downloadPath, out.join('\n') + '\n', 'utf8');
        }),
      },
      batches: {
        create: vi.fn(async ({ src }: { src: string }) => {
          const reqs = (uploadedJsonlBySrc.get(src) || '').trim().split('\n').map((l) => JSON.parse(l));
          submittedBatches.push(reqs.map((r: any) => r.key));
          return { name: `batches/${src}`, state: 'JOB_STATE_PENDING' };
        }),
        get: vi.fn(async ({ name }: { name: string }) => {
          const src = name.replace('batches/', '');
          return {
            name,
            state: 'JOB_STATE_SUCCEEDED',
            dest: { fileName: `results/${src}` },
          };
        }),
      },
    });

    const realTimeFallback = {
      generateImage: vi.fn(async (prompt: string) => Buffer.from(`realtime_${prompt}`)),
      editMannequin: vi.fn(),
      generateSceneShots: vi.fn(),
    } as any;

    const providerMin2 = new GeminiBatchImageProvider('test-key', 'gemini-nano-banana-2.1', {
      workDir: path.join(workDir, 'min2'),
      batchMinSize: 2,
      pollIntervalMs: 1,
      realTimeProvider: realTimeFallback,
      aiClient: makeMockAi(),
    });

    // Worker 0: 2 passes; Worker 1: 3 passes; Worker 2: 1 pass then throws
    const settled = await providerMin2.runWave('multi_pass', [0, 1, 2], async (idx) => {
      if (idx === 0) {
        const b1 = await providerMin2.generateImage('w0_p1');
        const b2 = await providerMin2.generateImage('w0_p2');
        return [b1.toString(), b2.toString()];
      }
      if (idx === 1) {
        const b1 = await providerMin2.generateImage('w1_p1');
        const b2 = await providerMin2.generateImage('w1_p2');
        const b3 = await providerMin2.generateImage('w1_p3');
        return [b1.toString(), b2.toString(), b3.toString()];
      }
      await providerMin2.generateImage('w2_p1');
      throw new Error('Worker 2 aborted after pass 1');
    });

    // Pass 1 had 3 requests, Pass 2 had 2 requests, Pass 3 had 1 request (< batchMinSize 2 -> real-time)
    expect(submittedBatches).toHaveLength(2);
    expect(submittedBatches[0]).toEqual(['w0000_s01', 'w0001_s01', 'w0002_s01']);
    expect(submittedBatches[1]).toEqual(['w0000_s02', 'w0001_s02']);
    expect(realTimeFallback.generateImage).toHaveBeenCalledTimes(1);
    expect(realTimeFallback.generateImage).toHaveBeenCalledWith('w1_p3', undefined);

    expect(settled[0].status).toBe('fulfilled');
    expect((settled[0] as PromiseFulfilledResult<string[]>).value).toEqual([
      'batch_w0000_s01',
      'batch_w0000_s02',
    ]);
    expect(settled[1].status).toBe('fulfilled');
    expect((settled[1] as PromiseFulfilledResult<string[]>).value).toEqual([
      'batch_w0001_s01',
      'batch_w0001_s02',
      'realtime_w1_p3',
    ]);
    expect(settled[2].status).toBe('rejected');

    // Now verify batchMinSize: 1 sends Pass 3 as a 3rd batch job
    submittedBatches.length = 0;
    realTimeFallback.generateImage.mockClear();

    const providerMin1 = new GeminiBatchImageProvider('test-key', 'gemini-nano-banana-2.1', {
      workDir: path.join(workDir, 'min1'),
      batchMinSize: 1,
      pollIntervalMs: 1,
      realTimeProvider: realTimeFallback,
      aiClient: makeMockAi(),
    });

    const settledMin1 = await providerMin1.runWave('multi_pass_min1', [0, 1], async (idx) => {
      if (idx === 0) {
        return (await providerMin1.generateImage('p1')).toString();
      }
      await providerMin1.generateImage('p1_b');
      return (await providerMin1.generateImage('p2_solo')).toString();
    });

    expect(submittedBatches).toHaveLength(2);
    expect(submittedBatches[0]).toEqual(['w0000_s01', 'w0001_s01']);
    expect(submittedBatches[1]).toEqual(['w0001_s02']);
    expect(realTimeFallback.generateImage).not.toHaveBeenCalled();
    expect(settledMin1.every((r) => r.status === 'fulfilled')).toBe(true);
  });

  it('resumes interrupted JOB_STATE_RUNNING jobs without calling batches.create and replays cached JOB_STATE_SUCCEEDED results', async () => {
    let uploadedJsonl = '';
    let pollAttempt = 0;

    // Run 1: batches.create succeeds, first poll returns RUNNING, second poll crashes
    const crashAiClient = {
      files: {
        upload: vi.fn(async ({ file, config }: { file: string; config: { mimeType: string } }) => {
          if (file.endsWith('.jsonl')) {
            uploadedJsonl = await fs.readFile(file, 'utf8');
          }
          return { name: 'files/up-1', uri: 'uri://files/up-1', mimeType: config.mimeType };
        }),
        download: vi.fn(),
      },
      batches: {
        create: vi.fn(async () => ({
          name: 'batches/resume-job-42',
          state: 'JOB_STATE_PENDING',
        })),
        get: vi.fn(async () => {
          pollAttempt++;
          if (pollAttempt === 1) {
            return { name: 'batches/resume-job-42', state: 'JOB_STATE_RUNNING' };
          }
          throw new Error('Simulated SIGKILL during polling');
        }),
      },
    };

    const provider1 = new GeminiBatchImageProvider('test-key', 'gemini-nano-banana-2.1', {
      workDir,
      batchMinSize: 2,
      pollIntervalMs: 1,
      realTimeProvider: {} as any,
      aiClient: crashAiClient,
    });

    const run1Results = await provider1.runWave('resume_wave', ['shot_01', 'shot_02'], async (id) =>
      provider1.generateImage(`Render ${id}`)
    );
    expect(run1Results.every((r) => r.status === 'rejected')).toBe(true);
    expect(crashAiClient.batches.create).toHaveBeenCalledTimes(1);

    // Run 2: Fresh instance with same workDir must poll existing job and NEVER call batches.create or files.upload
    const resumeAiClient = {
      files: {
        upload: vi.fn(async () => {
          throw new Error('Should not upload JSONL when resuming existing job');
        }),
        download: vi.fn(async ({ downloadPath }: { file: string; downloadPath: string }) => {
          const reqs = uploadedJsonl.trim().split('\n').map((l) => JSON.parse(l));
          const lines = reqs.map((r: any) =>
            JSON.stringify({
              key: r.key,
              response: {
                candidates: [{ content: { parts: [makeInlinePart(`resumed_${r.key}`)] } }],
              },
            })
          );
          await fs.writeFile(downloadPath, lines.join('\n') + '\n', 'utf8');
        }),
      },
      batches: {
        create: vi.fn(async () => {
          throw new Error('Must NOT call batches.create on resume');
        }),
        get: vi.fn(async ({ name }: { name: string }) => {
          expect(name).toBe('batches/resume-job-42');
          return {
            name,
            state: 'JOB_STATE_SUCCEEDED',
            dest: { fileName: 'files/resume-results-42' },
          };
        }),
      },
    };

    const provider2 = new GeminiBatchImageProvider('test-key', 'gemini-nano-banana-2.1', {
      workDir,
      batchMinSize: 2,
      pollIntervalMs: 1,
      realTimeProvider: {} as any,
      aiClient: resumeAiClient,
    });

    const run2Results = await provider2.runWave('resume_wave', ['shot_01', 'shot_02'], async (id) =>
      provider2.generateImage(`Render ${id}`)
    );
    expect(resumeAiClient.batches.create).not.toHaveBeenCalled();
    expect(resumeAiClient.files.upload).not.toHaveBeenCalled();
    expect(resumeAiClient.batches.get).toHaveBeenCalledWith({ name: 'batches/resume-job-42' });
    expect(run2Results[0].status).toBe('fulfilled');
    expect((run2Results[0] as PromiseFulfilledResult<Buffer>).value.toString()).toBe('resumed_w0000_s01');
    expect((run2Results[1] as PromiseFulfilledResult<Buffer>).value.toString()).toBe('resumed_w0001_s01');

    // Run 3: Cached JOB_STATE_SUCCEEDED manifest replays locally with ZERO API calls
    const replayAiClient = {
      files: {
        upload: vi.fn(async () => { throw new Error('Should not upload on replay'); }),
        download: vi.fn(async () => { throw new Error('Should not download on replay'); }),
      },
      batches: {
        create: vi.fn(async () => { throw new Error('Should not create on replay'); }),
        get: vi.fn(async () => { throw new Error('Should not poll on replay'); }),
      },
    };

    const provider3 = new GeminiBatchImageProvider('test-key', 'gemini-nano-banana-2.1', {
      workDir,
      batchMinSize: 2,
      pollIntervalMs: 1,
      realTimeProvider: {} as any,
      aiClient: replayAiClient,
    });

    const run3Results = await provider3.runWave('resume_wave', ['shot_01', 'shot_02'], async (id) =>
      provider3.generateImage(`Render ${id}`)
    );
    expect(replayAiClient.batches.get).not.toHaveBeenCalled();
    expect(replayAiClient.batches.create).not.toHaveBeenCalled();
    expect((run3Results[0] as PromiseFulfilledResult<Buffer>).value.toString()).toBe('resumed_w0000_s01');
  });

  it('defaults modelName to gemini-nano-banana-3 when omitted and submits it to batches.create', async () => {
    const outResults = [
      JSON.stringify({
        key: 'w0000_s01',
        response: { candidates: [{ content: { parts: [{ inlineData: { mimeType: 'image/png', data: Buffer.from('nb3_0').toString('base64') } }] } }] },
      }),
      JSON.stringify({
        key: 'w0001_s01',
        response: { candidates: [{ content: { parts: [{ inlineData: { mimeType: 'image/png', data: Buffer.from('nb3_1').toString('base64') } }] } }] },
      }),
    ].join('\n');

    const mockAi = {
      files: {
        upload: vi.fn(async () => ({ name: 'files/nb3-jsonl', uri: 'https://files/nb3-jsonl' })),
        download: vi.fn(async ({ downloadPath }: { downloadPath: string }) => {
          await fs.writeFile(downloadPath, outResults, 'utf8');
        }),
      },
      batches: {
        create: vi.fn(async () => ({
          name: 'batches/nb3-default-job',
          state: 'JOB_STATE_SUCCEEDED',
          dest: { fileName: 'files/nb3-results' },
        })),
        get: vi.fn(),
      },
    };

    const provider = new GeminiBatchImageProvider('test-key', undefined, {
      workDir,
      batchMinSize: 2,
      pollIntervalMs: 1,
      realTimeProvider: {} as any,
      aiClient: mockAi,
    });

    const res = await provider.runWave('nb3_default_wave', ['shot_01', 'shot_02'], async (id) =>
      provider.generateImage(`Render ${id}`)
    );

    expect(mockAi.batches.create).toHaveBeenCalledWith(
      expect.objectContaining({
        model: 'gemini-nano-banana-3',
      })
    );
    expect(res.every((r) => r.status === 'fulfilled')).toBe(true);
  });
});
