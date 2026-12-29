import { exec } from "node:child_process";
import fsSync from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import { promisify } from "node:util";
import { DirectorSequence } from "../../schemas/director-sequence";
import { withFileLock, writeJsonAtomic } from "../../utils/atomic-json";
import { selectVoiceFromCatalogSync } from "../../utils/voice-selector";

const execAsync = promisify(exec);

function getSeriesVoiceCastPath(vaultDir: string): string {
  return path.join(vaultDir, "voices", "voice_cast.json");
}

function getSeriesGeminiVoiceCastPath(vaultDir: string): string {
  return path.join(vaultDir, "voices", "gemini_voice_cast.json");
}

export function normalizeSpeakerKey(raw: string): string {
  return String(raw || "")
    .replace(/\s*\([^)]*\)/g, "")
    .toUpperCase()
    .replace(/[^A-Z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

export function loadSeriesGeminiVoiceCastSync(vaultDir?: string): Record<string, string> {
  if (!vaultDir) return {};
  const castPath = getSeriesGeminiVoiceCastPath(vaultDir);
  try {
    if (!fsSync.existsSync(castPath)) return {};
    const raw = JSON.parse(fsSync.readFileSync(castPath, "utf-8"));
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(raw)) {
      const key = normalizeSpeakerKey(k);
      if (key && typeof v === "string" && v.trim()) {
        out[key] = v.trim();
      }
    }
    return out;
  } catch {
    return {};
  }
}

export async function saveSeriesGeminiVoiceCast(
  vaultDir: string | undefined,
  updates: Record<string, string>,
  options?: { overwrite?: boolean },
): Promise<void> {
  if (!vaultDir) return;
  const cleanEntries = Object.entries(updates)
    .map(([k, v]) => [normalizeSpeakerKey(k), String(v || "").trim()] as const)
    .filter(([k, v]) => Boolean(k) && Boolean(v));
  if (cleanEntries.length === 0) return;
  const castPath = getSeriesGeminiVoiceCastPath(vaultDir);
  await fs.mkdir(path.dirname(castPath), { recursive: true });
  await withFileLock(castPath, async () => {
    const existing = loadSeriesGeminiVoiceCastSync(vaultDir);
    let changed = false;
    for (const [key, val] of cleanEntries) {
      if (options?.overwrite || !existing[key]) {
        if (existing[key] !== val) {
          existing[key] = val;
          changed = true;
        }
      }
    }
    if (changed || !fsSync.existsSync(castPath)) {
      await writeJsonAtomic(castPath, existing);
    }
  });
}

function isUsableVoicePath(voicePath?: string): string | null {
  const raw = String(voicePath || "").trim();
  if (!raw) return null;
  try {
    if (fsSync.existsSync(raw)) return raw;
    const inVoicesDir = path.join("voices", path.basename(raw));
    if (fsSync.existsSync(inVoicesDir)) return inVoicesDir;
  } catch {
    // ignore fs errors
  }
  return null;
}

export function loadSeriesVoiceCastSync(vaultDir?: string): Record<string, string> {
  if (!vaultDir) return {};
  const castPath = getSeriesVoiceCastPath(vaultDir);
  try {
    if (!fsSync.existsSync(castPath)) return {};
    const raw = JSON.parse(fsSync.readFileSync(castPath, "utf-8"));
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(raw)) {
      if (typeof v === "string" && v.trim()) {
        out[k.trim().toUpperCase()] = v.trim();
      }
    }
    return out;
  } catch {
    return {};
  }
}

export async function saveSeriesVoiceCast(
  vaultDir: string | undefined,
  updates: Record<string, string>,
): Promise<void> {
  if (!vaultDir) return;
  const cleanEntries = Object.entries(updates).filter(
    ([k, v]) => Boolean(k.trim()) && Boolean(String(v || "").trim()),
  );
  if (cleanEntries.length === 0) return;
  const castPath = getSeriesVoiceCastPath(vaultDir);
  await fs.mkdir(path.dirname(castPath), { recursive: true });
  await withFileLock(castPath, async () => {
    const existing = loadSeriesVoiceCastSync(vaultDir);
    for (const [k, v] of cleanEntries) {
      const key = k.trim().toUpperCase();
      if (!existing[key] || !isUsableVoicePath(existing[key])) {
        existing[key] = String(v).trim();
      }
    }
    await writeJsonAtomic(castPath, existing);
  });
}

export async function hasAudioStream(filePath: string): Promise<boolean> {
  try {
    const { stdout } = await execAsync(
      `ffprobe -v error -select_streams a -show_entries stream=codec_type -of csv=p=0 "${filePath}"`,
    );
    return stdout.trim().length > 0;
  } catch {
    return false;
  }
}

export async function resolveVoiceRef(
  voiceRef?: string,
  char?: DirectorSequence["characters"][number],
  sequence?: DirectorSequence,
  vaultDir?: string,
): Promise<string> {
  const usableExplicit = isUsableVoicePath(voiceRef);
  if (usableExplicit) {
    if (char) char.voice_ref_wav = usableExplicit;
    if (vaultDir && char?.id) {
      await saveSeriesVoiceCast(vaultDir, { [char.id]: usableExplicit });
    }
    return usableExplicit;
  }

  const charKey = char?.id?.trim().toUpperCase();
  if (vaultDir && charKey) {
    const lockedCast = loadSeriesVoiceCastSync(vaultDir);
    const usableLocked = isUsableVoicePath(lockedCast[charKey]);
    if (usableLocked) {
      if (char) char.voice_ref_wav = usableLocked;
      return usableLocked;
    }
  }

  const usedVoicePaths = (sequence?.characters || [])
    .filter((c) => c.id !== char?.id && c.voice_ref_wav)
    .map((c) => c.voice_ref_wav!)
    .filter((p) => {
      try {
        return (
          fsSync.existsSync(p) ||
          fsSync.existsSync(path.join("voices", path.basename(p)))
        );
      } catch {
        return false;
      }
    });

  const fallbackVoice = selectVoiceFromCatalogSync(char, usedVoicePaths);
  if (voiceRef) {
    console.warn(
      `  ⚠️ Voice reference '${voiceRef}' not found on disk. Using fallback voice '${fallbackVoice}'.`,
    );
  }
  if (char) {
    char.voice_ref_wav = fallbackVoice;
  }
  if (vaultDir && charKey && fallbackVoice) {
    await saveSeriesVoiceCast(vaultDir, { [charKey]: fallbackVoice });
  }
  return fallbackVoice;
}
