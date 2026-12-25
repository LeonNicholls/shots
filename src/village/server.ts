import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn } from 'node:child_process';
import { loadPoseCatalog, PoseCatalog } from '../pipeline/pose-selector';
import { patchDirectorShot } from '../pipeline/director/shot-patcher';

const PORT = 3000;
const OUTPUT_DIR = path.resolve('output');

interface Job {
  id: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
  log: string[];
  exitCode?: number;
  movieId?: string;
}
const jobs = new Map<string, Job>();

const JOBS_DIR = path.join(OUTPUT_DIR, 'jobs');
const JOBS_FILE = path.join(OUTPUT_DIR, 'server_jobs.json');

// Ensure jobs directory exists
if (!fs.existsSync(JOBS_DIR)) {
  fs.mkdirSync(JOBS_DIR, { recursive: true });
}

function getJobLogPath(jobId: string) {
  return path.join(JOBS_DIR, `${jobId}.log`);
}

function saveJobs() {
  try {
    const list = Array.from(jobs.entries()).map(([id, job]) => ({
      id: job.id,
      status: job.status,
      exitCode: job.exitCode,
      log_file: getJobLogPath(job.id)
    }));
    fs.writeFileSync(JOBS_FILE, JSON.stringify(list, null, 2));
  } catch (e) {
    console.error('Failed to save jobs state:', e);
  }
}

function loadJobs() {
  try {
    if (fs.existsSync(JOBS_FILE)) {
      const raw = fs.readFileSync(JOBS_FILE, 'utf8');
      const list = JSON.parse(raw);
      for (const item of list) {
        let status = item.status;
        const logPath = item.log_file;
        let logLines: string[] = [];
        
        if (fs.existsSync(logPath)) {
          try {
            logLines = [fs.readFileSync(logPath, 'utf8')];
          } catch {}
        }

        if (status === 'running' || status === 'pending') {
          status = 'failed';
          const msg = '\n⚠️ Server restarted while job was running. Process status unknown.\n';
          logLines.push(msg);
          try {
            fs.appendFileSync(logPath, msg);
          } catch {}
        }

        jobs.set(item.id, {
          id: item.id,
          status,
          log: logLines,
          exitCode: item.exitCode
        });
      }
    }
  } catch (e) {
    console.error('Failed to load jobs state:', e);
  }
}

let clients: { res: http.ServerResponse; movieId?: string | null }[] = [];

// Helper to send SSE update
function broadcast(data: any) {
  const payload = `data: ${JSON.stringify(data)}\n\n`;
  clients.forEach(c => {
    try {
      c.res.write(payload);
    } catch {}
  });
}

function broadcastState(targetMovieId?: string | null) {
  clients.forEach(c => {
    try {
      const mid = targetMovieId || c.movieId || (getLatestMovieDir() ? path.basename(getLatestMovieDir()!) : null);
      const state = buildState(mid);
      c.res.write(`data: ${JSON.stringify({ type: 'state_update', state })}\n\n`);
    } catch {}
  });
}

function spawnJob(args: string[], targetMovieId?: string | null) {
  const jobId = `job_${Date.now()}`;
  const job: Job = {
    id: jobId,
    status: 'pending',
    log: [],
    movieId: targetMovieId || undefined
  };
  jobs.set(jobId, job);

  const logPath = getJobLogPath(jobId);
  const initMsg = `Starting job ${jobId}...\nCommand: npx ${args.join(' ')}\n\n`;
  job.log.push(initMsg);
  fs.writeFileSync(logPath, initMsg);
  saveJobs();

  console.log(`🚀 Spawning: npx ${args.join(' ')}`);
  
  job.status = 'running';
  saveJobs();
  
  const child = spawn('npx', args, {
    cwd: path.resolve('.'),
    env: { ...process.env, PAGER: 'cat' }
  });

  const checkMovieIdInChunk = (chunk: string) => {
    const match = chunk.match(/output\/([f0-9a-f]{8}-[f0-9a-f]{4}-[f0-9a-f]{4}-[f0-9a-f]{4}-[f0-9a-f]{12})/i);
    if (match && match[1] && !job.movieId) {
      job.movieId = match[1];
      console.log(`🎯 Active job associated with movie ID: ${job.movieId}`);
      broadcastState(job.movieId);
    }
  };

  child.stdout.on('data', data => {
    const chunk = data.toString();
    job.log.push(chunk);
    try {
      fs.appendFileSync(logPath, chunk);
    } catch {}
    checkMovieIdInChunk(chunk);
    broadcast({ type: 'job_progress', jobId, status: 'running', chunk });
  });

  child.stderr.on('data', data => {
    const chunk = data.toString();
    job.log.push(chunk);
    try {
      fs.appendFileSync(logPath, chunk);
    } catch {}
    checkMovieIdInChunk(chunk);
    broadcast({ type: 'job_progress', jobId, status: 'running', chunk });
  });

  child.on('close', code => {
    job.exitCode = code ?? 0;
    job.status = code === 0 ? 'completed' : 'failed';
    const finishMsg = `\nJob finished with exit code ${code}\n`;
    job.log.push(finishMsg);
    try {
      fs.appendFileSync(logPath, finishMsg);
    } catch {}
    console.log(`Job ${jobId} finished with code ${code}`);
    saveJobs();
    broadcast({ type: 'job_progress', jobId, status: job.status, log: job.log.join('') });
    broadcastState(job.movieId || targetMovieId);
  });

  return jobId;
}

function getMovieMtime(dirPath: string): number {
  let maxT = 0;
  try {
    const st = fs.statSync(dirPath);
    maxT = Math.max(maxT, st.mtimeMs, st.ctimeMs);
    
    const checkPaths = [
      path.join(dirPath, 'blocking_3d'),
      path.join(dirPath, 'scenes'),
      path.join(dirPath, 'vault'),
      path.join(dirPath, 'governance'),
      path.join(dirPath, 'movie_sequence.json'),
      path.join(dirPath, 'director', 'director_sequence.json')
    ];
    for (const cp of checkPaths) {
      if (fs.existsSync(cp)) {
        const s = fs.statSync(cp);
        maxT = Math.max(maxT, s.mtimeMs, s.ctimeMs);
      }
    }
  } catch {}
  return maxT;
}

// Find most recently modified movie directory
function getLatestMovieDir(): string | null {
  if (!fs.existsSync(OUTPUT_DIR)) return null;
  
  let latestDir: string | null = null;
  let latestMtime = 0;

  const isMovieRunDir = (dirPath: string) => {
    return Boolean(resolveVillageSequenceFile(dirPath)) ||
           fs.existsSync(path.join(dirPath, 'governance'));
  };

  const scanDir = (baseDir: string) => {
    try {
      const files = fs.readdirSync(baseDir);
      for (const f of files) {
        if (f === 'comfy_assets' || f === 'fal_assets') continue;
        const fullPath = path.join(baseDir, f);
        const stats = fs.statSync(fullPath);
        if (stats.isDirectory()) {
          if (f === 'storyboards') {
            scanDir(fullPath);
          } else if (isMovieRunDir(fullPath)) {
            const mtime = getMovieMtime(fullPath);
            if (mtime > latestMtime) {
              latestMtime = mtime;
              latestDir = fullPath;
            }
          }
        }
      }
    } catch {}
  };

  scanDir(OUTPUT_DIR);
  return latestDir;
}


function getMoviePath(movieId: string): string | null {
  if (!movieId || !fs.existsSync(OUTPUT_DIR)) return null;
  const directPath = path.join(OUTPUT_DIR, movieId);
  if (fs.existsSync(directPath)) return directPath;
  const sbPath = path.join(OUTPUT_DIR, 'storyboards', movieId);
  if (fs.existsSync(sbPath)) return sbPath;

  const scanForDir = (base: string): string | null => {
    try {
      const entries = fs.readdirSync(base);
      for (const entry of entries) {
        if (entry === 'comfy_assets' || entry === 'fal_assets' || entry === 'jobs') continue;
        const full = path.join(base, entry);
        if (fs.statSync(full).isDirectory()) {
          if (entry === movieId || entry.startsWith(movieId) || movieId.startsWith(entry)) return full;
          if (entry === 'storyboards') {
            const res = scanForDir(full);
            if (res) return res;
          }
        }
      }
    } catch {}
    return null;
  };
  return scanForDir(OUTPUT_DIR);
}

export interface VillageSequenceFile {
  seqPath: string;
  format: 'movie' | 'director';
}

export function resolveVillageSequenceFile(moviePath: string): VillageSequenceFile | null {
  const movieSeqPath = path.join(moviePath, 'movie_sequence.json');
  if (fs.existsSync(movieSeqPath)) {
    return { seqPath: movieSeqPath, format: 'movie' };
  }
  const directorSeqPath = path.join(moviePath, 'director', 'director_sequence.json');
  if (fs.existsSync(directorSeqPath)) {
    return { seqPath: directorSeqPath, format: 'director' };
  }
  return null;
}

export function getAvailablePosesPayload(catalog?: PoseCatalog | null) {
  const activeCatalog = catalog === undefined ? loadPoseCatalog() : catalog;
  const poses = (activeCatalog?.poses || [])
    .filter((p) => p && p.qa_status !== 'rejected')
    .map((p) => ({
      pose_id: p.pose_id,
      title: p.title || p.pose_id,
      category: p.category || 'GENERAL',
      layer: p.layer,
      base_posture: p.base_posture,
      qa_status: p.qa_status,
    }));
  return { total: poses.length, poses };
}

export async function applyVillagePosePatch(params: {
  outputDir: string;
  movieId: string;
  sceneId?: string;
  shotId: string;
  characterPoses: Record<string, string | null>;
  catalog?: PoseCatalog | null;
}): Promise<{ success: true; shot_id: string; character_poses: Record<string, string> | null }> {
  const { outputDir, movieId, sceneId, shotId, characterPoses } = params;
  if (!movieId || !shotId || !characterPoses || typeof characterPoses !== 'object') {
    throw new Error('Missing movieId, shotId, or characterPoses');
  }
  const activeCatalog = params.catalog === undefined ? loadPoseCatalog() : params.catalog;
  const validPoseIds = new Set(
    (activeCatalog?.poses || [])
      .filter((p) => p && p.qa_status !== 'rejected')
      .map((p) => p.pose_id)
  );
  for (const [, rawPoseId] of Object.entries(characterPoses)) {
    if (rawPoseId === null || rawPoseId === undefined || String(rawPoseId).trim() === '') {
      continue;
    }
    const cleanPoseId = String(rawPoseId).trim();
    if (activeCatalog && !validPoseIds.has(cleanPoseId)) {
      throw new Error(`Unknown or rejected pose_id: ${cleanPoseId}`);
    }
  }

  const moviePath = path.join(outputDir, movieId);
  const directorSeqPath = path.join(moviePath, 'director', 'director_sequence.json');
  if (fs.existsSync(directorSeqPath)) {
    const res = await patchDirectorShot({
      outputDir,
      movieId,
      shotId,
      patch: { characterPoses },
    });
    const nextSeq = JSON.parse(fs.readFileSync(res.sequence_path, 'utf8'));
    let savedPoses: Record<string, string> | null = null;
    for (const sc of nextSeq.scenes || []) {
      const sh = (sc.shots || []).find((s: any) => s.shot_id === shotId);
      if (sh) {
        savedPoses = sh.character_poses || null;
        break;
      }
    }
    return { success: true, shot_id: shotId, character_poses: savedPoses };
  }

  const movieSeqPath = path.join(moviePath, 'movie_sequence.json');
  if (!fs.existsSync(movieSeqPath)) {
    throw new Error(`No sequence file found for movie ${movieId}`);
  }
  const sequence = JSON.parse(fs.readFileSync(movieSeqPath, 'utf8'));
  let targetScene: any = null;
  let targetShot: any = null;
  for (const sc of sequence.scenes || []) {
    if (sceneId && sc.scene_id !== sceneId) continue;
    const found = (sc.shots || []).find((s: any) => s.shot_id === shotId);
    if (found) {
      targetScene = sc;
      targetShot = found;
      break;
    }
  }
  if (!targetShot || !targetScene) {
    throw new Error(`Shot ${shotId} not found in movie_sequence.json`);
  }

  const nextPoses: Record<string, string> = { ...(targetShot.character_poses || {}) };
  for (const [charId, rawPoseId] of Object.entries(characterPoses)) {
    const cleanChar = charId.trim();
    if (!cleanChar) continue;
    if (rawPoseId === null || rawPoseId === undefined || String(rawPoseId).trim() === '') {
      delete nextPoses[cleanChar];
    } else {
      nextPoses[cleanChar] = String(rawPoseId).trim();
    }
  }
  if (Object.keys(nextPoses).length > 0) {
    targetShot.character_poses = nextPoses;
  } else {
    delete targetShot.character_poses;
  }
  fs.writeFileSync(movieSeqPath, JSON.stringify(sequence, null, 2));

  const bindingPath = path.join(moviePath, 'blocking_3d', targetScene.scene_id, 'binding.json');
  if (fs.existsSync(bindingPath)) {
    try {
      const binding = JSON.parse(fs.readFileSync(bindingPath, 'utf8'));
      const bShot = (binding.shots || []).find((bs: any) => bs.shot_id === shotId);
      if (bShot) {
        if (targetShot.character_poses) {
          bShot.character_poses = { ...targetShot.character_poses };
        } else {
          delete bShot.character_poses;
        }
        fs.writeFileSync(bindingPath, JSON.stringify(binding, null, 2));
      }
    } catch (bindErr) {
      console.warn(`  ⚠️ Failed to sync binding.json for pose patch: ${bindErr}`);
    }
  }

  const govDir = path.join(moviePath, 'governance');
  fs.mkdirSync(govDir, { recursive: true });
  const decisionsPath = path.join(govDir, 'decisions.jsonl');
  const decRecord = {
    ts: new Date().toISOString(),
    run_id: 'manual_edit',
    phase: 'block',
    decision_type: 'pose_override',
    subject: { scene: targetScene.scene_id, shot: shotId },
    chosen: targetShot.character_poses || null,
    rule: 'human_edit',
  };
  fs.appendFileSync(decisionsPath, JSON.stringify(decRecord) + '\n');

  return {
    success: true,
    shot_id: shotId,
    character_poses: targetShot.character_poses || null,
  };
}

// Build UI state from files in movie directory
function buildState(selectedMovieId?: string | null): any {
  let moviePath: string | null = null;
  if (selectedMovieId) {
    moviePath = getMoviePath(selectedMovieId);
    if (!moviePath) {
      return {
        movieId: selectedMovieId,
        shots: [],
        spent: 0,
        budgetCap: 10.0,
        halted: false,
        approvalRequired: false,
        decisions: [],
        gates: []
      };
    }
  }
  if (!moviePath) {
    moviePath = getLatestMovieDir();
  }
  if (!moviePath) return { status: 'idle', message: 'No production run folder found.' };

  const movieId = path.basename(moviePath);
  const govDir = path.join(moviePath, 'governance');

  let sequence: any = {};
  try {
    const seqFile = resolveVillageSequenceFile(moviePath);
    if (seqFile) {
      sequence = JSON.parse(fs.readFileSync(seqFile.seqPath, 'utf8'));
    }
  } catch {}

  let decisions: any[] = [];
  try {
    const decPath = path.join(govDir, 'decisions.jsonl');
    if (fs.existsSync(decPath)) {
      const lines = fs.readFileSync(decPath, 'utf8').split('\n').filter(Boolean);
      decisions = lines.map(line => JSON.parse(line));
    }
  } catch {}

  let ledger: any[] = [];
  try {
    const ledgerPath = path.join(govDir, 'ledger.jsonl');
    if (fs.existsSync(ledgerPath)) {
      const lines = fs.readFileSync(ledgerPath, 'utf8').split('\n').filter(Boolean);
      ledger = lines.map(line => JSON.parse(line));
    }
  } catch {}

  let gates: any[] = [];
  try {
    const gatesPath = path.join(govDir, 'gates.json');
    if (fs.existsSync(gatesPath)) {
      gates = Object.values(JSON.parse(fs.readFileSync(gatesPath, 'utf8')));
    }
  } catch {}

  let approvals: any = {};
  try {
    const appPath = path.join(govDir, 'approvals.json');
    if (fs.existsSync(appPath)) {
      approvals = JSON.parse(fs.readFileSync(appPath, 'utf8'));
    }
  } catch {}

  let resumeState: any = null;
  try {
    const resPath = path.join(govDir, 'resume_state.json');
    if (fs.existsSync(resPath)) {
      resumeState = JSON.parse(fs.readFileSync(resPath, 'utf8'));
    }
  } catch {}

  // Determine current active scene ID
  let activeSceneId = sequence.scenes?.[0]?.scene_id || '';
  if (decisions.length > 0) {
    const lastDec = decisions[decisions.length - 1];
    if (lastDec.subject?.scene) {
      const rawScene = lastDec.subject.scene;
      activeSceneId = typeof rawScene === 'number' ? `scene_${String(rawScene).padStart(2, '0')}` : String(rawScene);
    }
  }

  // Calculate spent total
  let spent = 0;
  for (const event of ledger) {
    if (event.action === 'reconcile') {
      spent += event.cost || 0;
    }
  }

  // Load camera overrides if exists
  let cameraOverrides: any[] = [];
  try {
    const overridesPath = path.join(govDir, 'camera_overrides.json');
    if (fs.existsSync(overridesPath)) {
      cameraOverrides = JSON.parse(fs.readFileSync(overridesPath, 'utf8')).overrides || [];
    }
  } catch {}

  // Collect shots preview paths
  const uiShots: any[] = [];
  if (sequence.scenes) {
    for (const scene of sequence.scenes) {
      if (scene.shots) {
        for (const shot of scene.shots) {
          const expectedFinal = path.join(moviePath, 'scenes', scene.scene_id, `final_${shot.shot_id}.mp4`);
          const expectedStyled = path.join(moviePath, 'vault', 'shots', scene.scene_id, shot.shot_id, 'base_frame.png');
          const expectedBeauty = path.join(moviePath, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'beauty.png');

          const hasOverride = cameraOverrides.some((o: any) => o.scene_id === scene.scene_id && o.shot_id === shot.shot_id);

          let coverageCount = 0;
          const manifestPath = path.join(moviePath, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'coverage', 'coverage_manifest.json');
          if (fs.existsSync(manifestPath)) {
            try {
              const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
              coverageCount = manifest.cameras?.length || 0;
            } catch {}
          }

          // Load camera selection from binding.json if available
          let bindingCamera: string | undefined = undefined;
          const bindingPath = path.join(moviePath, 'blocking_3d', scene.scene_id, 'binding.json');
          if (fs.existsSync(bindingPath)) {
            try {
              const binding = JSON.parse(fs.readFileSync(bindingPath, 'utf8'));
              const bShot = binding.shots?.find((s: any) => s.shot_id === shot.shot_id);
              if (bShot && bShot.camera) {
                bindingCamera = bShot.camera;
              }
            } catch {}
          }

          const override = cameraOverrides.find((o: any) => o.scene_id === scene.scene_id && o.shot_id === shot.shot_id);
          let currentCameraName = 'None';
          if (override) {
            currentCameraName = override.override_camera;
          } else if (bindingCamera) {
            currentCameraName = bindingCamera;
          } else if (shot.camera) {
            if (typeof shot.camera === 'string') {
              currentCameraName = shot.camera;
            } else if (typeof shot.camera === 'object') {
              const parts = [];
              if (shot.camera.shot_type) parts.push(shot.camera.shot_type);
              if (shot.camera.angle) parts.push(`(${shot.camera.angle})`);
              currentCameraName = parts.join(' ') || 'Configured';
            }
          }

          const finalVideoExists = fs.existsSync(expectedFinal);
          const baseFrameExists = fs.existsSync(expectedStyled);
          const beautyExists = fs.existsSync(expectedBeauty);

          const expectedEndFrame = path.join(moviePath, 'vault', 'shots', scene.scene_id, shot.shot_id, 'end_frame.png');
          const expectedBeautyEnd = path.join(moviePath, 'blocking_3d', scene.scene_id, 'shots', shot.shot_id, 'beauty_end.png');
          const endFrameExists = fs.existsSync(expectedEndFrame) || fs.existsSync(expectedBeautyEnd);
          const endFramePath = fs.existsSync(expectedEndFrame) ? expectedEndFrame : (fs.existsSync(expectedBeautyEnd) ? expectedBeautyEnd : undefined);
          const beautyEndExists = fs.existsSync(expectedBeautyEnd);

          let mediaMtime = 0;
          try {
            const activePath = finalVideoExists ? expectedFinal : (baseFrameExists ? expectedStyled : (beautyExists ? expectedBeauty : ''));
            if (activePath) {
              mediaMtime = fs.statSync(activePath).mtimeMs;
            }
          } catch {}

          uiShots.push({
            shot_id: shot.shot_id,
            scene_id: scene.scene_id,
            final_video_path: finalVideoExists ? expectedFinal : undefined,
            base_frame_path: baseFrameExists ? expectedStyled : undefined,
            end_frame_path: endFrameExists ? endFramePath : undefined,
            blocking_render_path: beautyExists ? expectedBeauty : undefined,
            blocking_render_end_path: beautyEndExists ? expectedBeautyEnd : undefined,
            dialogue_speaker: shot.dialogue?.speaker_id || shot.dialogue?.speaker || undefined,
            dialogue_text: shot.dialogue?.text,
            dialogue_emotion: shot.dialogue?.emotion,
            visual_details: shot.visual_details,
            shot_delta: shot.visual_details ? `${shot.camera?.camera_movement ? shot.camera.camera_movement + '. ' : ''}${shot.visual_details}` : undefined,
            lens: shot.camera?.technical_lens || '50mm Anamorphic',
            duration: shot.target_duration_seconds || 4,
            camera_movement: shot.camera?.camera_movement || 'Static',
            coverage_cameras_count: coverageCount,
            has_camera_override: hasOverride,
            current_camera: currentCameraName,
            character_poses: shot.character_poses || {},
            character_postures: shot.character_postures || {},
            media_mtime: mediaMtime
          });
        }
      }
    }
  }

  // Check if active scene is awaiting approval
  const sceneApp = approvals[activeSceneId];
  const approvalRequired = sceneApp?.status === 'pending';

  let scriptPath = getScriptPath(moviePath);
  if (scriptPath) {
    scriptPath = path.relative(path.resolve('.'), scriptPath);
  }

  // Build scene-level data with full shot details for the Shot List Editor
  const uiScenes: any[] = [];
  if (sequence.scenes) {
    for (const scene of sequence.scenes) {
      const sceneShots = (scene.shots || []).map((shot: any) => ({
        shot_id: shot.shot_id,
        visual_details: shot.visual_details || '',
        camera: shot.camera || {},
        blocking_anchor: shot.blocking_anchor || '',
        subject: shot.subject || '',
        dialogue: shot.dialogue || null,
        target_duration_seconds: shot.target_duration_seconds || 4,
        director_priority: shot.director_priority || null,
        dramatic_intent: shot.dramatic_intent || '',
        beat: shot.beat || null,
        blender_camera_type: shot.blender_camera_type || null,
        character_poses: shot.character_poses || {},
        character_postures: shot.character_postures || {}
      }));
      uiScenes.push({
        scene_id: scene.scene_id,
        location_id: scene.location_id || '',
        situational_setup: scene.situational_setup || '',
        shot_count: sceneShots.length,
        shots: sceneShots
      });
    }
  }

  // Extract character IDs for editor autocomplete
  const characterIds: string[] = (sequence.characters || []).map((c: any) => c.id);

  return {
    movieId,
    activeSceneId,
    budgetCap: sequence.budget_cap || 10.0,
    spent,
    halted: !!resumeState,
    approvalRequired,
    shots: uiShots,
    scenes: uiScenes,
    characterIds,
    gates,
    decisions: decisions.slice(-50), // last 50 decisions
    scriptPath: scriptPath || undefined
  };
}

function getScriptPath(moviePath: string): string | null {
  const txtPath = path.join(moviePath, 'script_path.txt');
  if (fs.existsSync(txtPath)) {
    return fs.readFileSync(txtPath, 'utf8').trim();
  }
  // Search scripts directory recursively
  const scriptsDir = path.resolve('scripts');
  if (fs.existsSync(scriptsDir)) {
    let found: string | null = null;
    const walk = (d: string) => {
      if (found) return;
      const entries = fs.readdirSync(d, { withFileTypes: true });
      for (const e of entries) {
        if (found) break;
        const full = path.join(d, e.name);
        if (e.isDirectory()) {
          walk(full);
        } else if (e.isFile() && e.name.endsWith('.nss.md')) {
          found = full;
        }
      }
    };
    walk(scriptsDir);
    if (found) return found;
  }
  return null;
}

// Start HTTP Server
const server = http.createServer((req, res) => {
  const url = new URL(req.url || '', `http://${req.headers.host}`);

  // Scripts endpoint
  if (req.method === 'GET' && url.pathname === '/api/scripts') {
    try {
      const scriptsDir = path.resolve('scripts');
      const list: Array<{ script_path: string; script_name: string; metadata_path: string | null; has_metadata: boolean }> = [];

      const walkScripts = (dir: string) => {
        if (!fs.existsSync(dir)) return;
        const entries = fs.readdirSync(dir, { withFileTypes: true });
        for (const entry of entries) {
          const fullPath = path.join(dir, entry.name);
          if (entry.isDirectory()) {
            walkScripts(fullPath);
          } else if (entry.isFile() && entry.name.endsWith('.nss.md')) {
            const relPath = path.relative('.', fullPath);
            const baseName = entry.name.replace(/\.nss\.md$/, '');
            const metaName = `${baseName}_metadata.json`;
            const metaPathSameDir = path.join(dir, metaName);
            let metadataPath: string | null = null;
            if (fs.existsSync(metaPathSameDir)) {
              metadataPath = path.relative('.', metaPathSameDir);
            } else {
              const rootMetaPath = path.join(scriptsDir, metaName);
              if (fs.existsSync(rootMetaPath)) {
                metadataPath = path.relative('.', rootMetaPath);
              }
            }
            list.push({
              script_path: relPath,
              script_name: path.relative(scriptsDir, fullPath).replace(/\.nss\.md$/, ''),
              metadata_path: metadataPath,
              has_metadata: !!metadataPath
            });
          }
        }
      };

      walkScripts(scriptsDir);
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(list));
    } catch (err) {
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: (err as Error).message }));
    }
    return;
  }

  if (req.method === 'GET' && url.pathname === '/api/movies') {
    try {
      const list: any[] = [];
      const scanForMovies = (baseDir: string) => {
        if (!fs.existsSync(baseDir)) return;
        const dirs = fs.readdirSync(baseDir);
        for (const dir of dirs) {
          if (dir === 'comfy_assets' || dir === 'fal_assets' || dir === 'jobs') continue;
          const fullPath = path.join(baseDir, dir);
          const stats = fs.statSync(fullPath);
          if (stats.isDirectory()) {
            if (dir === 'storyboards') {
              scanForMovies(fullPath);
              continue;
            }
            const seqFile = resolveVillageSequenceFile(fullPath);
            if (seqFile) {
              try {
                const sequence = JSON.parse(fs.readFileSync(seqFile.seqPath, 'utf8'));
                let shotCount = 0;
                if (sequence.scenes) {
                  for (const scene of sequence.scenes) {
                    if (scene.shots) {
                      shotCount += scene.shots.length;
                    }
                  }
                }
                const mtimeMs = getMovieMtime(fullPath);
                list.push({
                  movie_id: dir,
                  title: sequence.metadata?.title || dir,
                  created_at: new Date(mtimeMs).toISOString(),
                  mtimeMs,
                  scene_count: sequence.scenes?.length || 0,
                  shot_count: shotCount
                });
              } catch {}
            }
          }
        }
      };

      scanForMovies(OUTPUT_DIR);
      list.sort((a, b) => b.mtimeMs - a.mtimeMs);
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(list));
    } catch (err) {
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: (err as Error).message }));
    }
    return;
  }

  // GET /api/defaults
  if (req.method === 'GET' && url.pathname === '/api/defaults') {
    try {
      const defaultsFile = path.join(OUTPUT_DIR, 'village_defaults.json');
      let defaults = {
        image_model: 'nano-banana-3',
        video_model: 'ltx-2.3',
        resolution: '1K',
        video_resolution: '720p',
        render_engine: 'EEVEE',
        mannequin_edit: true,
        skip_ambient: false,
        palette: 'Cinematic'
      };
      if (fs.existsSync(defaultsFile)) {
        try {
          defaults = { ...defaults, ...JSON.parse(fs.readFileSync(defaultsFile, 'utf8')) };
        } catch {}
      }
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(defaults));
    } catch (err) {
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: (err as Error).message }));
    }
    return;
  }

  // POST /api/defaults
  if (req.method === 'POST' && url.pathname === '/api/defaults') {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      try {
        const payload = JSON.parse(body);
        const defaultsFile = path.join(OUTPUT_DIR, 'village_defaults.json');
        fs.writeFileSync(defaultsFile, JSON.stringify(payload, null, 2));
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ success: true }));
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: (err as Error).message }));
      }
    });
    return;
  }

  // GET /api/jobs
  if (req.method === 'GET' && url.pathname === '/api/jobs') {
    try {
      const list = Array.from(jobs.values()).map(job => ({
        id: job.id,
        status: job.status,
        exitCode: job.exitCode,
        log: job.log.join('')
      }));
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(list));
    } catch (err) {
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: (err as Error).message }));
    }
    return;
  }

  // GET /api/state
  if (req.method === 'GET' && url.pathname === '/api/state') {
    try {
      const movieId = url.searchParams.get('movieId');
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(buildState(movieId)));
    } catch (err) {
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: (err as Error).message }));
    }
    return;
  }

  // POST /api/generate
  if (req.method === 'POST' && url.pathname === '/api/generate') {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      try {
        const runningJob = Array.from(jobs.values()).find(j => j.status === 'running');
        if (runningJob) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: `A pipeline job is already running: ${runningJob.id}` }));
          return;
        }

        const payload = JSON.parse(body);
        const {
          script_path,
          metadata_path,
          movie_id,
          phases,
          image_model,
          video_model,
          resolution,
          video_resolution,
          mannequin_edit,
          skip_ambient,
          render_engine,
          palette
        } = payload;

        if (!script_path) {
          throw new Error('Missing script_path');
        }

        const targetMovieId = movie_id || crypto.randomUUID();

        const args = ['tsx', 'src/cli.ts', 'generate', '-i', script_path];
        if (metadata_path) {
          args.push('-m', metadata_path);
        }
        args.push('--movie-id', targetMovieId);
        if (phases) {
          args.push('--phases', phases);
        }
        if (image_model) {
          args.push('--image-model', image_model);
        }
        if (video_model) {
          args.push('--video-model', video_model);
        }
        if (resolution) {
          args.push('--resolution', resolution);
        }
        if (video_resolution) {
          args.push('--video-resolution', video_resolution);
        }
        if (mannequin_edit) {
          args.push('--mannequin-edit');
        }
        if (skip_ambient) {
          args.push('--skip-ambient');
        }
        if (render_engine) {
          args.push('--render-engine', render_engine);
        }
        if (palette) {
          args.push('--palette', palette);
        }
        args.push('--unattended');

        const jobId = spawnJob(args, targetMovieId);

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ jobId, movieId: targetMovieId, success: true }));
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: (err as Error).message }));
      }
    });
    return;
  }

  // POST /api/regenerate
  if (req.method === 'POST' && url.pathname === '/api/regenerate') {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      try {
        const runningJob = Array.from(jobs.values()).find(j => j.status === 'running');
        if (runningJob) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: `A pipeline job is already running: ${runningJob.id}` }));
          return;
        }

        const payload = JSON.parse(body);
        const {
          script_path,
          metadata_path,
          movie_id,
          scene,
          shot,
          phases,
          image_model,
          video_model,
          resolution,
          video_resolution,
          mannequin_edit,
          skip_ambient,
          render_engine,
          palette
        } = payload;

        if (!script_path) {
          throw new Error('Missing script_path');
        }
        if (scene === undefined || scene === null) {
          throw new Error('Missing scene number');
        }

        const args = ['tsx', 'src/cli.ts', 'regenerate', '-i', script_path, '--scene', String(scene)];
        if (shot !== undefined && shot !== null && shot !== '') {
          args.push('--shot', String(shot));
        }
        if (metadata_path) {
          args.push('-m', metadata_path);
        }
        if (movie_id) {
          args.push('--movie-id', movie_id);
        }
        if (phases) {
          args.push('--phases', phases);
        }
        if (image_model) {
          args.push('--image-model', image_model);
        }
        if (video_model) {
          args.push('--video-model', video_model);
        }
        if (resolution) {
          args.push('--resolution', resolution);
        }
        if (video_resolution) {
          args.push('--video-resolution', video_resolution);
        }
        if (mannequin_edit) {
          args.push('--mannequin-edit');
        }
        if (skip_ambient) {
          args.push('--skip-ambient');
        }
        if (render_engine) {
          args.push('--render-engine', render_engine);
        }
        if (palette) {
          args.push('--palette', palette);
        }
        args.push('--unattended');

        const jobId = spawnJob(args, movie_id);

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ jobId, success: true }));
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: (err as Error).message }));
      }
    });
    return;
  }

function resolveSceneAndShotDir(moviePath: string, reqSceneId: string, reqShotId: string): { sceneId: string; shotId: string; shotDir: string } | null {
  const blockingDir = path.join(moviePath, 'blocking_3d');
  if (!fs.existsSync(blockingDir)) return null;

  // 1. Find matching scene directory
  let actualScene = reqSceneId;
  if (!fs.existsSync(path.join(blockingDir, actualScene))) {
    const scenes = fs.readdirSync(blockingDir);
    const normReq = reqSceneId.replace(/^scene_0*/, 'scene_');
    const match = scenes.find(s => s === reqSceneId || s.replace(/^scene_0*/, 'scene_') === normReq);
    if (match) actualScene = match;
    else return null;
  }

  const shotsDir = path.join(blockingDir, actualScene, 'shots');
  if (!fs.existsSync(shotsDir)) return null;

  // 2. Find matching shot directory
  let actualShot = reqShotId;
  if (!fs.existsSync(path.join(shotsDir, actualShot))) {
    const shots = fs.readdirSync(shotsDir);
    const normReqShot = reqShotId.replace(/^shot_0*/, 'shot_');
    const match = shots.find(s => s === reqShotId || s.replace(/^shot_0*/, 'shot_') === normReqShot);
    if (match) actualShot = match;
    else return null;
  }

  return {
    sceneId: actualScene,
    shotId: actualShot,
    shotDir: path.join(shotsDir, actualShot)
  };
}

  // Coverage manifest endpoint
  if (req.method === 'GET' && url.pathname === '/api/coverage') {
    const movieId = url.searchParams.get('movieId') || path.basename(getLatestMovieDir() || '');
    const sceneId = url.searchParams.get('sceneId');
    const shotId = url.searchParams.get('shotId');

    if (!sceneId || !shotId) {
      res.writeHead(400, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'Missing sceneId or shotId parameter' }));
      return;
    }

    const moviePath = getMoviePath(movieId) || path.join(OUTPUT_DIR, movieId);
    const resolved = resolveSceneAndShotDir(moviePath, sceneId, shotId);
    if (!resolved) {
      res.writeHead(404, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: `Coverage directory for ${sceneId}/${shotId} not found` }));
      return;
    }

    const manifestPath = path.join(resolved.shotDir, 'coverage', 'coverage_manifest.json');
    if (!fs.existsSync(manifestPath)) {
      res.writeHead(404, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'Coverage manifest not found' }));
      return;
    }

    try {
      const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));

      // Try to load binding.json to get the active camera override/selection
      let currentCam: string | undefined = undefined;
      const bindingPath = path.join(moviePath, 'blocking_3d', resolved.sceneId, 'binding.json');
      if (fs.existsSync(bindingPath)) {
        try {
          const binding = JSON.parse(fs.readFileSync(bindingPath, 'utf8'));
          const bShot = binding.shots?.find((s: any) => s.shot_id === resolved.shotId || s.shot_id.replace(/^shot_0*/, 'shot_') === resolved.shotId.replace(/^shot_0*/, 'shot_'));
          if (bShot && bShot.camera) {
            currentCam = bShot.camera;
          }
        } catch {}
      }

      // We will resolve render paths in manifest to full paths for serving
      manifest.cameras = manifest.cameras.map((c: any) => ({
        ...c,
        resolved_render_path: path.join(resolved.shotDir, c.render_path),
        is_selected: currentCam ? (c.name === currentCam) : c.is_selected
      }));

      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(manifest));
    } catch (err) {
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: (err as Error).message }));
    }
    return;
  }

  // Camera override endpoint
  if (req.method === 'POST' && url.pathname === '/api/override-camera') {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      try {
        const payload = JSON.parse(body);
        const movieId = payload.movieId || path.basename(getLatestMovieDir() || '');
        const sceneId = payload.sceneId;
        const shotId = payload.shotId;
        const newCamera = payload.newCamera;

        if (!sceneId || !shotId || !newCamera) {
          throw new Error('Missing sceneId, shotId, or newCamera');
        }

        const moviePath = getMoviePath(movieId) || path.join(OUTPUT_DIR, movieId);
        const resolved = resolveSceneAndShotDir(moviePath, sceneId, shotId);
        if (!resolved) {
          throw new Error(`Directory for ${sceneId}/${shotId} not found`);
        }

        const bindingPath = path.join(moviePath, 'blocking_3d', resolved.sceneId, 'binding.json');

        if (!fs.existsSync(bindingPath)) {
          throw new Error(`binding.json not found at ${bindingPath}`);
        }

        const binding = JSON.parse(fs.readFileSync(bindingPath, 'utf8'));
        const shot = binding.shots.find((s: any) => s.shot_id === resolved.shotId || s.shot_id.replace(/^shot_0*/, 'shot_') === resolved.shotId.replace(/^shot_0*/, 'shot_'));
        if (!shot) {
          throw new Error(`Shot ${shotId} not found in binding.json`);
        }

        const oldCamera = shot.camera;
        shot.camera = newCamera;
        shot.is_manual_override = true;

        console.log(`👤 [override] Camera for shot ${resolved.shotId} (scene: ${resolved.sceneId}) switched from "${oldCamera}" to "${newCamera}"`);

        // Write binding.json back
        fs.writeFileSync(bindingPath, JSON.stringify(binding, null, 2));

        // Copy coverage image to beauty.png and ID pass to id_pass.png
        const shotDir = resolved.shotDir;
        let srcImage = '';
        let srcIdPass = '';
        if (newCamera === oldCamera) {
          srcImage = path.join(shotDir, 'beauty.png');
          srcIdPass = path.join(shotDir, 'id_pass.png');
        } else {
          srcImage = path.join(shotDir, 'coverage', `${newCamera}.png`);
          srcIdPass = path.join(shotDir, 'coverage', `${newCamera}_id.png`);
        }

        const destImage = path.join(shotDir, 'beauty.png');
        if (fs.existsSync(srcImage) && srcImage !== destImage) {
          fs.copyFileSync(srcImage, destImage);
          console.log(`  📷 [override] Copied ${srcImage} to ${destImage}`);
        }

        const destIdPass = path.join(shotDir, 'id_pass.png');
        if (fs.existsSync(srcIdPass) && srcIdPass !== destIdPass) {
          fs.copyFileSync(srcIdPass, destIdPass);
          console.log(`  📷 [override] Copied ID pass ${srcIdPass} to ${destIdPass}`);
        }

        // Update metadata.json in blocking_3d directory
        const metaPath = path.join(shotDir, 'metadata.json');
        if (fs.existsSync(metaPath)) {
          try {
            const meta = JSON.parse(fs.readFileSync(metaPath, 'utf8'));
            meta.camera = newCamera;
            if (fs.existsSync(destIdPass)) {
              meta.id_pass_path = path.resolve(destIdPass);
            }
            fs.writeFileSync(metaPath, JSON.stringify(meta, null, 2));
          } catch (metaErr) {
            console.warn(`  ⚠️ Failed to update metadata.json for camera override: ${metaErr}`);
          }
        }

        // Log override to governance/camera_overrides.json
        const govDir = path.join(moviePath, 'governance');
        fs.mkdirSync(govDir, { recursive: true });
        const overridesPath = path.join(govDir, 'camera_overrides.json');
        let overridesData: any = { overrides: [] };
        if (fs.existsSync(overridesPath)) {
          try {
            overridesData = JSON.parse(fs.readFileSync(overridesPath, 'utf8'));
          } catch {}
        }
        overridesData.overrides.push({
          ts: new Date().toISOString(),
          scene_id: sceneId,
          shot_id: shotId,
          original_camera: oldCamera,
          override_camera: newCamera,
          source: 'village_ui'
        });
        fs.writeFileSync(overridesPath, JSON.stringify(overridesData, null, 2));

        // Also add a decision log record to decisions.jsonl so it shows up in Greenlight
        const decisionsPath = path.join(govDir, 'decisions.jsonl');
        const decRecord = {
          ts: new Date().toISOString(),
          run_id: 'manual_override',
          phase: 'block',
          decision_type: 'camera_override',
          subject: { scene: parseInt(sceneId.replace('scene_', '')), shot: shotId },
          chosen: newCamera,
          rule: 'human_override',
          alternatives: [{ id: oldCamera, rejected_because: 'Human selected alternate' }]
        };
        fs.appendFileSync(decisionsPath, JSON.stringify(decRecord) + '\n');

        // Broadcast UI update
        broadcast({ type: 'state_update', state: buildState() });

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ success: true }));
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: (err as Error).message }));
      }
    });
    return;
  }

  // Shot regeneration endpoint
  // POST /api/previs/setup
  if (req.method === 'POST' && url.pathname === '/api/previs/setup') {
    let body = '';
    req.on('data', chunk => { body += chunk.toString(); });
    req.on('end', async () => {
      try {
        const { movieId, sceneId } = JSON.parse(body);
        const moviePath = getMoviePath(movieId);
        if (!moviePath) {
          res.writeHead(404, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: 'Movie not found' }));
          return;
        }

        const outDir = path.join(moviePath, 'blocking_3d', sceneId || 'scene_01');
        const bindingPath = path.join(outDir, 'binding.json');
        if (!fs.existsSync(bindingPath)) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: 'binding.json not found for scene' }));
          return;
        }

        const blenderPath = process.env.BLENDER_PATH || '/usr/bin/blender';
        const builderScript = path.resolve('blender/previs_scene_builder.py');
        const propsLib = path.resolve('blender/props_library.blend');
        const setCatalogPath = path.resolve('blender/standing_sets_catalog.json');

        let cmd = `"${blenderPath}" --background --python "${builderScript}" -- --binding "${bindingPath}" --out-dir "${outDir}" --props-library "${propsLib}"`;
        const setCatalog = path.resolve('blender/standing_sets_catalog.json');
        if (fs.existsSync(setCatalog)) {
          cmd += ` --standing-set-catalog "${setCatalogPath}"`;
        }

        console.log(`🎬 [previs-api] Setting up previs scene for ${sceneId}...`);
        const { exec } = require('child_process');
        exec(cmd, (err: any, stdout: string, stderr: string) => {
          if (err) {
            console.error(`❌ Previs setup failed: ${err.message}`);
            res.writeHead(500, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ error: err.message }));
            return;
          }

          const blendPath = path.join(outDir, 'previs_scene.blend');
          const manifestPath = path.join(outDir, 'previs_manifest.json');
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({
            success: true,
            blend_file: blendPath,
            manifest_file: manifestPath
          }));
        });
      } catch (err: any) {
        res.writeHead(400, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: err.message }));
      }
    });
    return;
  }

  // POST /api/previs/export
  if (req.method === 'POST' && url.pathname === '/api/previs/export') {
    let body = '';
    req.on('data', chunk => { body += chunk.toString(); });
    req.on('end', async () => {
      try {
        const { movieId, sceneId, shotId } = JSON.parse(body);
        const moviePath = getMoviePath(movieId);
        if (!moviePath) {
          res.writeHead(404, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: 'Movie not found' }));
          return;
        }

        const outDir = path.join(moviePath, 'blocking_3d', sceneId || 'scene_01');
        const manifestPath = path.join(outDir, 'previs_manifest.json');
        const bindingPath = path.join(outDir, 'binding.json');

        if (!fs.existsSync(manifestPath)) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: 'previs_manifest.json not found for scene. Run setup first.' }));
          return;
        }

        const blenderPath = process.env.BLENDER_PATH || '/usr/bin/blender';
        const exporterScript = path.resolve('blender/previs_exporter.py');

        let cmd = `"${blenderPath}" --background --python "${exporterScript}" -- --manifest "${manifestPath}" --binding "${bindingPath}" --out-dir "${outDir}"`;
        if (shotId) {
          cmd += ` --shot "${shotId}"`;
        }

        console.log(`📸 [previs-api] Exporting previs renders for ${sceneId}...`);
        const { exec } = require('child_process');
        exec(cmd, (err: any, stdout: string, stderr: string) => {
          if (err) {
            console.error(`❌ Previs export failed: ${err.message}`);
            res.writeHead(500, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ error: err.message }));
            return;
          }

          broadcastState(movieId);
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ success: true }));
        });
      } catch (err: any) {
        res.writeHead(400, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: err.message }));
      }
    });
    return;
  }

  if (req.method === 'POST' && url.pathname === '/api/regenerate-shot') {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      try {
        const runningJob = Array.from(jobs.values()).find(j => j.status === 'running');
        if (runningJob) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: `A pipeline job is already running: ${runningJob.id}` }));
          return;
        }

        const payload = JSON.parse(body);
        const movieId = payload.movieId || path.basename(getLatestMovieDir() || '');
        const sceneId = payload.sceneId;
        const shotId = payload.shotId;
        const phases = payload.phases || 'style,motion';
        const imageModel = payload.imageModel;
        const videoModel = payload.videoModel;
        const resolution = payload.resolution;
        const videoResolution = payload.videoResolution;
        const skipAmbient = payload.skipAmbient;
        const renderEngine = payload.renderEngine;
        const palette = payload.palette;

        if (!sceneId || !shotId) {
          throw new Error('Missing sceneId or shotId');
        }

        const moviePath = getMoviePath(movieId) || path.join(OUTPUT_DIR, movieId);
        const scriptPath = getScriptPath(moviePath);
        if (!scriptPath) {
          throw new Error(`Screenplay script file not found for movie ${movieId}.`);
        }

        const sceneNum = String(sceneId);
        const shotNum = String(shotId);

        const args = [
          'tsx', 'src/cli.ts', 'regenerate',
          '-i', scriptPath,
          '--movie-id', movieId,
          '--scene', sceneNum,
          '--shot', shotNum,
          '--phases', phases
        ];
        if (payload.mannequinEdit !== false) {
          args.push('--mannequin-edit');
        }
        if (imageModel) args.push('--image-model', imageModel);
        if (videoModel) args.push('--video-model', videoModel);
        if (resolution) args.push('--resolution', resolution);
        if (videoResolution) args.push('--video-resolution', videoResolution);
        if (skipAmbient) args.push('--skip-ambient');
        if (renderEngine) args.push('--render-engine', renderEngine);
        if (palette) args.push('--palette', palette);
        args.push('--unattended');

        const jobId = spawnJob(args, movieId);

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ jobId, success: true }));
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: (err as Error).message }));
      }
    });
    return;
  }

  // Job status endpoint
  if (req.method === 'GET' && url.pathname === '/api/regenerate-status') {
    const jobId = url.searchParams.get('jobId');
    if (!jobId || !jobs.has(jobId)) {
      res.writeHead(404, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'Job not found' }));
      return;
    }
    const job = jobs.get(jobId)!;
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({
      id: job.id,
      status: job.status,
      log: job.log.join(''),
      exitCode: job.exitCode
    }));
    return;
  }

  // --- Shot List Editor Endpoints ---

  // GET /api/poses
  if (req.method === 'GET' && url.pathname === '/api/poses') {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify(getAvailablePosesPayload()));
    return;
  }

  // POST /api/patch-pose
  if (req.method === 'POST' && url.pathname === '/api/patch-pose') {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', async () => {
      try {
        const payload = JSON.parse(body || '{}');
        const movieId = payload.movieId || path.basename(getLatestMovieDir() || '');
        const sceneId = payload.sceneId;
        const shotId = payload.shotId;
        const characterPoses = payload.characterPoses || payload.character_poses;
        const moviePath = getMoviePath(movieId);
        const outputDir = moviePath ? path.dirname(moviePath) : OUTPUT_DIR;
        const effectiveMovieId = moviePath ? path.basename(moviePath) : movieId;
        const result = await applyVillagePosePatch({
          outputDir,
          movieId: effectiveMovieId,
          sceneId,
          shotId,
          characterPoses,
        });
        broadcastState(effectiveMovieId);
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify(result));
      } catch (err) {
        res.writeHead(400, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: (err as Error).message }));
      }
    });
    return;
  }

  // PUT /api/shots — Bulk update all shots for a scene
  if (req.method === 'PUT' && url.pathname === '/api/shots') {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      try {
        const payload = JSON.parse(body);
        const movieId = payload.movieId || path.basename(getLatestMovieDir() || '');
        const sceneId = payload.sceneId;
        const updatedShots = payload.shots;

        if (!sceneId || !Array.isArray(updatedShots)) {
          throw new Error('Missing sceneId or shots array');
        }

        const moviePath = getMoviePath(movieId) || path.join(OUTPUT_DIR, movieId);
        const seqFile = resolveVillageSequenceFile(moviePath);
        if (!seqFile) {
          throw new Error(`No sequence file found for movie ${movieId}`);
        }
        const seqPath = seqFile.seqPath;

        const sequence = JSON.parse(fs.readFileSync(seqPath, 'utf8'));
        const scene = sequence.scenes?.find((s: any) => s.scene_id === sceneId);
        if (!scene) {
          throw new Error(`Scene ${sceneId} not found in movie_sequence.json`);
        }

        const oldShotIds = new Set((scene.shots || []).map((s: any) => s.shot_id));
        const newShotIds = new Set(updatedShots.map((s: any) => s.shot_id));

        // Replace the shots array
        scene.shots = updatedShots;

        // Sync relational_blocking.shots — remove entries for deleted shots
        if (scene.relational_blocking?.shots) {
          scene.relational_blocking.shots = scene.relational_blocking.shots.filter(
            (rs: any) => newShotIds.has(rs.shot_id)
          );
        }

        fs.writeFileSync(seqPath, JSON.stringify(sequence, null, 2));

        // Sync binding.json — remove entries for deleted shots, add skeletons for new ones
        const bindingPath = path.join(moviePath, 'blocking_3d', sceneId, 'binding.json');
        if (fs.existsSync(bindingPath)) {
          try {
            const binding = JSON.parse(fs.readFileSync(bindingPath, 'utf8'));
            if (binding.shots) {
              // Remove deleted shots from binding
              binding.shots = binding.shots.filter((bs: any) => newShotIds.has(bs.shot_id));

              // Add skeleton entries for shots that exist in updatedShots but not in binding
              const bindingShotIds = new Set(binding.shots.map((bs: any) => bs.shot_id));
              for (const shot of updatedShots) {
                if (!bindingShotIds.has(shot.shot_id)) {
                  binding.shots.push({
                    shot_id: shot.shot_id,
                    camera: 'CAM_master',
                    subject: shot.subject || '',
                    shot_type: shot.camera?.shot_type || 'MS',
                    angle: shot.camera?.angle || 'frontal',
                    height: 'eye_level',
                    visual_details: shot.visual_details || '',
                    ...(shot.character_poses && Object.keys(shot.character_poses).length > 0
                      ? { character_poses: { ...shot.character_poses } }
                      : {})
                  });
                }
              }

              // Keep existing binding entries' character_poses in sync with updatedShots
              const updatedById = new Map(updatedShots.map((s: any) => [s.shot_id, s]));
              for (const bs of binding.shots) {
                const us = updatedById.get(bs.shot_id);
                if (!us) continue;
                if (us.character_poses && Object.keys(us.character_poses).length > 0) {
                  bs.character_poses = { ...us.character_poses };
                } else {
                  delete bs.character_poses;
                }
              }

              // Reorder binding.shots to match updatedShots order
              const orderMap = new Map(updatedShots.map((s: any, i: number) => [s.shot_id, i]));
              binding.shots.sort((a: any, b: any) => (orderMap.get(a.shot_id) ?? 999) - (orderMap.get(b.shot_id) ?? 999));

              fs.writeFileSync(bindingPath, JSON.stringify(binding, null, 2));
            }
          } catch (bindErr) {
            console.warn(`  ⚠️ Failed to sync binding.json for shot edit: ${bindErr}`);
          }
        }

        // Log governance decision
        const govDir = path.join(moviePath, 'governance');
        fs.mkdirSync(govDir, { recursive: true });
        const decisionsPath = path.join(govDir, 'decisions.jsonl');
        const removedIds = [...oldShotIds].filter(id => !newShotIds.has(id));
        const addedIds = [...newShotIds].filter(id => !oldShotIds.has(id));
        const decRecord = {
          ts: new Date().toISOString(),
          run_id: 'manual_edit',
          phase: 'block',
          decision_type: 'shot_list_edit',
          subject: { scene: sceneId },
          chosen: `${updatedShots.length} shots`,
          rule: 'human_edit',
          details: {
            added: addedIds,
            removed: removedIds,
            total: updatedShots.length
          }
        };
        fs.appendFileSync(decisionsPath, JSON.stringify(decRecord) + '\n');

        console.log(`✏️ [shot-edit] Scene ${sceneId}: updated to ${updatedShots.length} shots (added: ${addedIds.length}, removed: ${removedIds.length})`);

        broadcastState(movieId);

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ success: true }));
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: (err as Error).message }));
      }
    });
    return;
  }

  // POST /api/shots/add — Add a new shot to a scene
  if (req.method === 'POST' && url.pathname === '/api/shots/add') {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      try {
        const payload = JSON.parse(body);
        const movieId = payload.movieId || path.basename(getLatestMovieDir() || '');
        const sceneId = payload.sceneId;
        const insertAfter = payload.insertAfter; // shot_id or null
        const shotData = payload.shot || {};

        if (!sceneId) {
          throw new Error('Missing sceneId');
        }

        const moviePath = getMoviePath(movieId) || path.join(OUTPUT_DIR, movieId);
        const seqFile = resolveVillageSequenceFile(moviePath);
        if (!seqFile) {
          throw new Error(`No sequence file found for movie ${movieId}`);
        }
        const seqPath = seqFile.seqPath;

        const sequence = JSON.parse(fs.readFileSync(seqPath, 'utf8'));
        const scene = sequence.scenes?.find((s: any) => s.scene_id === sceneId);
        if (!scene) {
          throw new Error(`Scene ${sceneId} not found`);
        }

        if (!scene.shots) scene.shots = [];

        // Generate next shot ID
        const existingNums = scene.shots.map((s: any) => {
          const m = s.shot_id.match(/(\d+)$/);
          return m ? parseInt(m[1], 10) : 0;
        });
        const nextNum = (existingNums.length > 0 ? Math.max(...existingNums) : 0) + 1;
        const newShotId = `shot_${String(nextNum).padStart(2, '0')}`;

        const newShot = {
          shot_id: newShotId,
          visual_details: shotData.visual_details || '',
          camera: shotData.camera || { shot_type: 'MS', focal_length_mm: 50, aperture: 'f/2.8', camera_movement: 'Static', angle: 'frontal' },
          blocking_anchor: shotData.blocking_anchor || '',
          subject: shotData.subject || '',
          dialogue: shotData.dialogue || null,
          target_duration_seconds: shotData.target_duration_seconds || 4,
          director_priority: shotData.director_priority || 'should',
          dramatic_intent: shotData.dramatic_intent || ''
        };

        // Insert at the right position
        if (insertAfter) {
          const idx = scene.shots.findIndex((s: any) => s.shot_id === insertAfter);
          if (idx !== -1) {
            scene.shots.splice(idx + 1, 0, newShot);
          } else {
            scene.shots.push(newShot);
          }
        } else {
          scene.shots.push(newShot);
        }

        fs.writeFileSync(seqPath, JSON.stringify(sequence, null, 2));

        // Add skeleton to binding.json
        const bindingPath = path.join(moviePath, 'blocking_3d', sceneId, 'binding.json');
        if (fs.existsSync(bindingPath)) {
          try {
            const binding = JSON.parse(fs.readFileSync(bindingPath, 'utf8'));
            if (binding.shots) {
              binding.shots.push({
                shot_id: newShotId,
                camera: 'CAM_master',
                subject: newShot.subject,
                shot_type: newShot.camera?.shot_type || 'MS',
                angle: newShot.camera?.angle || 'frontal',
                height: 'eye_level',
                visual_details: newShot.visual_details
              });
              fs.writeFileSync(bindingPath, JSON.stringify(binding, null, 2));
            }
          } catch {}
        }

        // Log governance
        const govDir = path.join(moviePath, 'governance');
        fs.mkdirSync(govDir, { recursive: true });
        fs.appendFileSync(path.join(govDir, 'decisions.jsonl'), JSON.stringify({
          ts: new Date().toISOString(),
          run_id: 'manual_edit',
          phase: 'block',
          decision_type: 'shot_added',
          subject: { scene: sceneId, shot: newShotId },
          chosen: newShotId,
          rule: 'human_edit'
        }) + '\n');

        console.log(`➕ [shot-add] Added ${newShotId} to ${sceneId}`);
        broadcastState(movieId);

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ success: true, shot_id: newShotId }));
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: (err as Error).message }));
      }
    });
    return;
  }

  // DELETE /api/shots — Remove a shot from a scene
  if (req.method === 'DELETE' && url.pathname === '/api/shots') {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      try {
        const payload = JSON.parse(body);
        const movieId = payload.movieId || path.basename(getLatestMovieDir() || '');
        const sceneId = payload.sceneId;
        const shotId = payload.shotId;

        if (!sceneId || !shotId) {
          throw new Error('Missing sceneId or shotId');
        }

        const moviePath = getMoviePath(movieId) || path.join(OUTPUT_DIR, movieId);
        const seqFile = resolveVillageSequenceFile(moviePath);
        if (!seqFile) {
          throw new Error(`No sequence file found for movie ${movieId}`);
        }
        const seqPath = seqFile.seqPath;

        const sequence = JSON.parse(fs.readFileSync(seqPath, 'utf8'));
        const scene = sequence.scenes?.find((s: any) => s.scene_id === sceneId);
        if (!scene) {
          throw new Error(`Scene ${sceneId} not found`);
        }

        const shotIdx = (scene.shots || []).findIndex((s: any) => s.shot_id === shotId);
        if (shotIdx === -1) {
          throw new Error(`Shot ${shotId} not found in scene ${sceneId}`);
        }

        scene.shots.splice(shotIdx, 1);

        // Also remove from relational_blocking.shots
        if (scene.relational_blocking?.shots) {
          scene.relational_blocking.shots = scene.relational_blocking.shots.filter(
            (rs: any) => rs.shot_id !== shotId
          );
        }

        fs.writeFileSync(seqPath, JSON.stringify(sequence, null, 2));

        // Remove from binding.json
        const bindingPath = path.join(moviePath, 'blocking_3d', sceneId, 'binding.json');
        if (fs.existsSync(bindingPath)) {
          try {
            const binding = JSON.parse(fs.readFileSync(bindingPath, 'utf8'));
            if (binding.shots) {
              binding.shots = binding.shots.filter((bs: any) => bs.shot_id !== shotId);
              fs.writeFileSync(bindingPath, JSON.stringify(binding, null, 2));
            }
          } catch {}
        }

        // Log governance
        const govDir = path.join(moviePath, 'governance');
        fs.mkdirSync(govDir, { recursive: true });
        fs.appendFileSync(path.join(govDir, 'decisions.jsonl'), JSON.stringify({
          ts: new Date().toISOString(),
          run_id: 'manual_edit',
          phase: 'block',
          decision_type: 'shot_deleted',
          subject: { scene: sceneId, shot: shotId },
          chosen: `deleted ${shotId}`,
          rule: 'human_edit'
        }) + '\n');

        console.log(`🗑️ [shot-delete] Removed ${shotId} from ${sceneId}`);
        broadcastState(movieId);

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ success: true }));
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: (err as Error).message }));
      }
    });
    return;
  }

  // Serve static HTML page
  if (req.method === 'GET' && url.pathname === '/') {
    const htmlPath = path.join(__dirname, 'public', 'index.html');
    res.writeHead(200, { 'Content-Type': 'text/html' });
    res.end(fs.readFileSync(htmlPath));
    return;
  }

  // SSE event stream
  if (req.method === 'GET' && url.pathname === '/api/events') {
    res.writeHead(200, {
      'Content-Type': 'text/event-stream',
      'Cache-Control': 'no-cache',
      'Connection': 'keep-alive'
    });
    res.write('\n');
    const clientMovieId = url.searchParams.get('movieId') || null;
    const client = { res, movieId: clientMovieId };
    clients.push(client);

    // Send initial state immediately
    res.write(`data: ${JSON.stringify({ type: 'state_update', state: buildState(clientMovieId) })}\n\n`);

    req.on('close', () => {
      clients = clients.filter(c => c !== client);
    });
    return;
  }

  // Media serving proxy
  if (req.method === 'GET' && url.pathname === '/api/media') {
    const filePath = url.searchParams.get('path');
    if (!filePath) {
      res.writeHead(400, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'Missing path parameter' }));
      return;
    }

    const resolved = path.resolve(filePath);
    // Security check: must reside inside OUTPUT_DIR
    if (!resolved.startsWith(OUTPUT_DIR)) {
      res.writeHead(403, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'Forbidden' }));
      return;
    }

    if (!fs.existsSync(resolved)) {
      res.writeHead(404, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'File not found' }));
      return;
    }

    const ext = path.extname(resolved).toLowerCase();
    let contentType = 'application/octet-stream';
    if (ext === '.png') contentType = 'image/png';
    else if (ext === '.jpg' || ext === '.jpeg') contentType = 'image/jpeg';
    else if (ext === '.mp4') contentType = 'video/mp4';

    res.writeHead(200, { 'Content-Type': contentType });
    fs.createReadStream(resolved).pipe(res);
    return;
  }

  // Storyboard approval endpoint
  if (req.method === 'POST' && url.pathname === '/api/approve') {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      try {
        const payload = JSON.parse(body);
        const movieId = payload.movieId || path.basename(getLatestMovieDir() || '');
        if (!movieId) throw new Error('No active movie run directory');
        const moviePath = getMoviePath(movieId) || path.join(OUTPUT_DIR, movieId);

        const appPath = path.join(moviePath, 'governance', 'approvals.json');
        fs.mkdirSync(path.dirname(appPath), { recursive: true });
        let approvals: any = {};
        if (fs.existsSync(appPath)) {
          approvals = JSON.parse(fs.readFileSync(appPath, 'utf8'));
        }

        approvals[payload.sceneId] = {
          status: 'approved',
          approved_at: new Date().toISOString(),
          shots_to_refine: []
        };

        fs.writeFileSync(appPath, JSON.stringify(approvals, null, 2));
        
        // Broadcast the update
        broadcastState(movieId);

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ success: true }));
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: (err as Error).message }));
      }
    });
    return;
  }

  // Refinement endpoint
  if (req.method === 'POST' && url.pathname === '/api/refine') {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      try {
        const payload = JSON.parse(body);
        const movieId = payload.movieId || path.basename(getLatestMovieDir() || '');
        if (!movieId) throw new Error('No active movie run directory');
        const moviePath = getMoviePath(movieId) || path.join(OUTPUT_DIR, movieId);

        const appPath = path.join(moviePath, 'governance', 'approvals.json');
        fs.mkdirSync(path.dirname(appPath), { recursive: true });
        let approvals: any = {};
        if (fs.existsSync(appPath)) {
          approvals = JSON.parse(fs.readFileSync(appPath, 'utf8'));
        }

        approvals[payload.sceneId] = {
          status: 'refine',
          approved_at: new Date().toISOString(),
          shots_to_refine: payload.shots || []
        };

        fs.writeFileSync(appPath, JSON.stringify(approvals, null, 2));

        // Broadcast the update
        broadcastState(movieId);

        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ success: true }));
      } catch (err) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: (err as Error).message }));
      }
    });
    return;
  }

  res.writeHead(404, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify({ error: 'Endpoint not found' }));
});

if (require.main === module) {
  // Watch output directory for modifications and broadcast state changes
  setInterval(() => {
    if (clients.length > 0) {
      try {
        broadcastState();
      } catch {}
    }
  }, 1000);

  // Load job logs registry from disk on startup
  loadJobs();

  server.listen(PORT, () => {
    console.log(`📡 Video Village backend server listening at http://localhost:${PORT}`);
  });
}
export { server };
