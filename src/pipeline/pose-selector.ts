import fsSync from 'node:fs';
import path from 'node:path';

export interface PoseCatalogEntry {
  pose_id: string;
  stem?: string;
  category?: string;
  title?: string;
  description?: string;
  layer: 'full_body' | 'upper_body' | string;
  base_posture: 'standing' | 'sitting' | 'lying' | 'kneeling' | 'any' | string;
  tags?: string[];
  qa_status: 'verified' | 'needs_review' | 'rejected' | string;
  preset_path?: string;
  metrics?: Record<string, unknown>;
}

export interface PoseCatalog {
  schema_version: number;
  total_poses: number;
  counts?: Record<string, number>;
  poses: PoseCatalogEntry[];
}

export interface SelectPoseParams {
  characterId: string;
  posture: string;
  shotType?: string;
  isMontage?: boolean;
  explicitPoseId?: string;
  actionText?: string;
  shotVisualDetails?: string;
  beatDescription?: string;
  allCharacterIds?: string[];
  isSubject?: boolean;
  catalog?: PoseCatalog | null;
}

const DEFAULT_CATALOG_PATH = path.resolve(
  process.cwd(),
  'blender',
  'pose_library',
  'pose_catalog.json',
);

const catalogCache = new Map<string, PoseCatalog | null>();

export function loadPoseCatalog(catalogPath?: string): PoseCatalog | null {
  const resolved = path.resolve(catalogPath || DEFAULT_CATALOG_PATH);
  if (catalogCache.has(resolved)) {
    return catalogCache.get(resolved) ?? null;
  }
  if (!fsSync.existsSync(resolved)) {
    catalogCache.set(resolved, null);
    return null;
  }
  try {
    const parsed = JSON.parse(fsSync.readFileSync(resolved, 'utf-8')) as PoseCatalog;
    if (!parsed || !Array.isArray(parsed.poses)) {
      catalogCache.set(resolved, null);
      return null;
    }
    catalogCache.set(resolved, parsed);
    return parsed;
  } catch {
    catalogCache.set(resolved, null);
    return null;
  }
}

export function clearPoseCatalogCache(): void {
  catalogCache.clear();
}

function normalizePostureBucket(rawPosture: string): 'sitting' | 'standing' | 'lying' | 'kneeling' {
  const p = String(rawPosture || 'standing').trim().toLowerCase();
  if (p === 'sitting' || p === 'seated' || p === 'seated_at_table' || p === 'sit' || p === 'seat') {
    return 'sitting';
  }
  if (p === 'lying' || p === 'lie' || p === 'lay' || p === 'lying_propped') {
    return 'lying';
  }
  if (p === 'kneeling' || p === 'kneel' || p === 'crouching' || p === 'crouch') {
    return 'kneeling';
  }
  return 'standing';
}

export function isPoseCompatibleWithPosture(entry: PoseCatalogEntry, posture: string): boolean {
  if (!entry || entry.qa_status === 'rejected') {
    return false;
  }
  const bucket = normalizePostureBucket(posture);
  if (entry.layer === 'upper_body') {
    return bucket === 'standing' || bucket === 'sitting';
  }
  if (bucket === 'sitting') {
    return entry.base_posture === 'sitting';
  }
  if (bucket === 'lying') {
    return entry.base_posture === 'lying';
  }
  if (bucket === 'kneeling') {
    return entry.base_posture === 'kneeling';
  }
  return entry.base_posture === 'standing';
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function mentionsCharacter(text: string, characterId: string): boolean {
  const clean = String(characterId || '').trim().replace(/^@/, '');
  if (!clean || !text) return false;
  const re = new RegExp(`(?:^|[^a-zA-Z0-9_])${escapeRegExp(clean)}(?:$|[^a-zA-Z0-9_])`, 'i');
  return re.test(text);
}

export function extractCharacterScopedText(
  fullText: string,
  characterId: string,
  allCharacterIds: string[] = [],
  isSubject = false,
): string {
  const text = String(fullText || '').trim();
  if (!text) return '';
  if (allCharacterIds.length <= 1) {
    return text;
  }

  const others = allCharacterIds.filter(
    (id) => id.trim().replace(/^@/, '').toUpperCase() !== characterId.trim().replace(/^@/, '').toUpperCase(),
  );
  const clauses = text
    .split(/(?<=[.!?;])\s+|\s*[,—–]\s+(?=(?:while|whereas|as|meanwhile)\b)/i)
    .map((s) => s.trim())
    .filter(Boolean);

  const matched: string[] = [];
  for (const clause of clauses) {
    const namesSelf = mentionsCharacter(clause, characterId);
    const namesOther = others.some((oid) => mentionsCharacter(clause, oid));
    if (namesSelf) {
      matched.push(clause);
    } else if (isSubject && !namesOther) {
      matched.push(clause);
    }
  }
  return matched.join(' ');
}

function isTightShot(shotType?: string): boolean {
  const st = String(shotType || '').trim().toUpperCase();
  return st === 'CU' || st === 'MCU' || st === 'ECU' || st === 'OTS';
}

function resolveCandidateCue(
  text: string,
  postureBucket: 'sitting' | 'standing' | 'lying' | 'kneeling',
  shotType?: string,
): string | undefined {
  const t = text.toLowerCase();
  if (!t) return undefined;
  const tight = isTightShot(shotType);

  if (postureBucket === 'sitting' && /\b(typing|keyboard|types?\s+(?:at|on)\s+(?:a\s+|the\s+)?(?:keyboard|laptop|desk))\b/.test(t)) {
    return 'sitting_typing_at_desk';
  }
  if (postureBucket === 'sitting' && /\bankle\s+(?:on|over|rests?\s+on)\s+(?:the\s+|his\s+|her\s+|their\s+|left\s+|other\s+)?knee\b|\bcrosses?\s+(?:an\s+|his\s+|her\s+|right\s+)?ankle\s+over\b/.test(t)) {
    return 'sitting_ankle_on_knee';
  }
  if (postureBucket === 'sitting' && /\belbows?\s+(?:on|resting\s+on|planted\s+on)\s+(?:the\s+|his\s+|her\s+)?knees\b|\bleans?\s+forward.{0,24}\belbows?\b/.test(t)) {
    return 'sitting_elbows_on_knees';
  }
  if (/\b(?:chin\s+(?:on|in|resting\s+on)\s+(?:the\s+|his\s+|her\s+|right\s+)?hand|props?\s+(?:the\s+|his\s+|her\s+)?chin|hand\s+(?:on|under)\s+(?:the\s+|his\s+|her\s+)?chin|strokes?\s+(?:the\s+|his\s+|her\s+)?chin)\b/.test(t)) {
    return postureBucket === 'sitting' ? 'sitting_chin_on_hand' : 'standing_hand_on_chin';
  }
  if (/\b(?:arms?\s+(?:crossed|folded)|cross(?:es|ed|ing)?\s+(?:his|her|their|both)?\s*arms?|folds?\s+(?:his|her|their|both)?\s*arms?|folded\s+arms?)\b/.test(t)) {
    if (tight) return 'upper_arms_folded';
    return postureBucket === 'sitting' ? 'sitting_seated_with_arms_crossed' : 'standing_arms_crossed';
  }
  if (/\b(?:phone\s+(?:to|at|against)\s+(?:the\s+|his\s+|her\s+|right\s+)?ear|holds?\s+(?:a\s+|the\s+)?phone\s+to\s+(?:the\s+|his\s+|her\s+|right\s+)?ear)\b/.test(t)) {
    return 'upper_phone_to_ear';
  }
  if (/\b(?:adjusts?|pushes?\s+up|touches?)\s+(?:his|her|their|the)?\s*glasses\b/.test(t)) {
    return 'upper_adjusting_glasses';
  }
  if (/\b(?:hand\s+over\s+(?:the\s+|his\s+|her\s+)?mouth|covers?\s+(?:the\s+|his\s+|her\s+)?mouth|stifles?\s+(?:a\s+)?(?:gasp|laugh|sob))\b/.test(t)) {
    return 'upper_hand_over_mouth';
  }
  if (/\b(?:finger\s+(?:on|to|at)\s+(?:the\s+|his\s+|her\s+)?temple|touches?\s+(?:the\s+|his\s+|her\s+)?temple)\b/.test(t)) {
    return 'upper_thinking_finger_on_temple';
  }
  if (/\b(?:shrugs?|palms?\s+(?:turned\s+|facing\s+)?up)\b/.test(t)) {
    return tight || postureBucket === 'sitting' ? 'upper_shrug_palms_up' : 'standing_shrugging_shoulders';
  }
  if (postureBucket === 'sitting' && /\bhands?\s+clasped\s+in\s+(?:the\s+|his\s+|her\s+)?lap\b/.test(t)) {
    return 'sitting_hands_clasped_in_lap';
  }
  if (postureBucket === 'standing' && /\bhands?\s+clasped\s+in\s+front\b/.test(t)) {
    return 'standing_hands_clasped_in_front';
  }
  if (postureBucket === 'standing' && /\bhands?\s+behind\s+(?:the\s+|his\s+|her\s+)?back\b/.test(t)) {
    return 'standing_hands_behind_back';
  }
  if (/\b(?:hands?|arms?)\s+behind\s+(?:the\s+|his\s+|her\s+|their\s+)?head\b/.test(t)) {
    if (postureBucket === 'lying') return 'lying_arms_behind_head';
    if (postureBucket === 'sitting') return 'sitting_seated_hands_behind_head';
    return 'standing_hands_behind_head';
  }
  if (postureBucket === 'standing' && /\bhands?\s+on\s+(?:the\s+|his\s+|her\s+)?hips\b/.test(t)) {
    return 'standing_hands_on_hips';
  }
  if (postureBucket === 'standing' && /\bhands?\s+in\s+(?:the\s+|his\s+|her\s+)?pockets?\b/.test(t)) {
    return 'standing_hand_in_pocket';
  }
  if (postureBucket === 'standing' && /\bpoints?\s+(?:forward|straight\s+ahead|directly\s+at|at\s+(?:the\s+|him|her|them))\b/.test(t)) {
    return 'standing_pointing_forward';
  }
  if (postureBucket === 'standing' && /\bleans?\s+(?:against|on)\s+(?:the\s+|a\s+)?wall\b/.test(t)) {
    return 'standing_leaning_on_wall';
  }
  if (postureBucket === 'standing' && /\blooks?\s+back\s+over\s+(?:the\s+|his\s+|her\s+)?shoulder\b/.test(t)) {
    return 'standing_looking_back_over_shoulder';
  }
  if (postureBucket === 'sitting' && /\b(?:slouch(?:es|ed|ing)?|slump(?:s|ed|ing)?\s+back)\b/.test(t)) {
    return 'sitting_slouched_back';
  }
  if (postureBucket === 'kneeling' && /\b(?:kneels?|kneeling|on\s+one\s+knee|drops?\s+to\s+one\s+knee)\b/.test(t)) {
    return 'kneeling_one_knee_down';
  }
  if (postureBucket === 'lying' && /\b(?:lies?\s+flat|lying\s+flat|lying\s+on\s+(?:his|her|its|their)?\s*back|supine)\b/.test(t)) {
    return 'lying_flat_and_still';
  }
  return undefined;
}

export function selectPoseForActor(params: SelectPoseParams): string | undefined {
  if (params.isMontage) return undefined;
  const stUpper = String(params.shotType || '').trim().toUpperCase();
  if (stUpper === 'INSERT') return undefined;

  const catalog = params.catalog === undefined ? loadPoseCatalog() : params.catalog;
  if (!catalog) return undefined;

  const byId = new Map<string, PoseCatalogEntry>();
  for (const entry of catalog.poses) {
    byId.set(entry.pose_id, entry);
  }

  if (params.explicitPoseId) {
    const entry = byId.get(params.explicitPoseId);
    if (entry && isPoseCompatibleWithPosture(entry, params.posture)) {
      return entry.pose_id;
    }
    return undefined;
  }

  const bucket = normalizePostureBucket(params.posture);
  const allIds = params.allCharacterIds || [];
  const candidateTexts = [
    params.actionText || '',
    extractCharacterScopedText(params.shotVisualDetails || '', params.characterId, allIds, Boolean(params.isSubject)),
    extractCharacterScopedText(params.beatDescription || '', params.characterId, allIds, Boolean(params.isSubject)),
  ];

  for (const text of candidateTexts) {
    const matchedId = resolveCandidateCue(text, bucket, params.shotType);
    if (matchedId) {
      const entry = byId.get(matchedId);
      if (entry && isPoseCompatibleWithPosture(entry, params.posture)) {
        return entry.pose_id;
      }
    }
    const scoredId = scoreCatalogCandidates(text, bucket, params.shotType, catalog);
    if (scoredId) {
      const entry = byId.get(scoredId);
      if (entry && isPoseCompatibleWithPosture(entry, params.posture)) {
        return entry.pose_id;
      }
    }
  }
  return undefined;
}

const NEUTRAL_POSE_IDS = new Set([
  'standing_neutral_stance',
  'sitting_upright_neutral',
]);

const POSE_MATCH_STOPWORDS = new Set([
  'standing', 'sitting', 'seated', 'upright', 'neutral', 'figure', 'pose', 'body',
  'arms', 'arm', 'hands', 'hand', 'legs', 'leg', 'feet', 'foot', 'head', 'face',
  'front', 'side', 'back', 'left', 'right', 'both', 'one', 'two', 'wide', 'open',
  'close', 'closed', 'flat', 'still', 'down', 'up', 'over', 'under', 'into', 'onto',
  'with', 'from', 'the', 'and', 'for', 'his', 'her', 'their', 'its', 'out', 'off',
  'slightly', 'toward', 'towards', 'camera', 'chair', 'floor', 'ground', 'while',
  'looking', 'look', 'watches', 'watching', 'listens', 'listening', 'delivers',
  'line', 'steadily', 'quietly',
  'behind', 'against', 'across', 'around', 'beside', 'near', 'above', 'below',
  'between', 'through', 'before', 'after',
]);

const GENERIC_SINGLE_TOKEN_STEMS = new Set([
  'lean', 'turn', 'step', 'hold', 'reach', 'bend', 'walk', 'rest', 'sit',
  'stand', 'kneel', 'lie', 'cross', 'raise', 'point', 'push', 'pull', 'touch',
  'look', 'wait', 'move', 'stay', 'keep', 'take', 'put', 'drop', 'lift',
]);

function stemPoseToken(raw: string): string {
  const w = raw.toLowerCase().replace(/[^a-z0-9]/g, '');
  if (w.length <= 3) return w;
  if (w.endsWith('ies') && w.length >= 5) return `${w.slice(0, -3)}y`;
  if (w.endsWith('ing') && w.length >= 6) return w.slice(0, -3);
  if (w.endsWith('ed') && w.length >= 5) return w.slice(0, -2);
  if (w.endsWith('es') && w.length >= 5) return w.slice(0, -2);
  if (w.endsWith('s') && !w.endsWith('ss') && w.length >= 4) return w.slice(0, -1);
  return w;
}

function tokenizePoseText(text: string, preserveHyphenAdjectives = false): string[] {
  let normalized = String(text || '').toLowerCase();
  if (preserveHyphenAdjectives) {
    normalized = normalized.replace(/\b([a-z]{2,})-([a-z]{3,}ed)\b/gi, '$1$2');
  }
  return normalized
    .replace(/[_-]+/g, ' ')
    .split(/[^a-z0-9]+/)
    .filter((t) => t.length >= 3);
}

function scoreCatalogCandidates(
  text: string,
  postureBucket: 'sitting' | 'standing' | 'lying' | 'kneeling',
  shotType: string | undefined,
  catalog: PoseCatalog,
): string | undefined {
  const rawLower = String(text || '').toLowerCase().replace(/[_-]+/g, ' ');
  const textTokens = tokenizePoseText(text, true);
  if (textTokens.length === 0) return undefined;

  const textStems = new Set(
    textTokens.filter((t) => !POSE_MATCH_STOPWORDS.has(t)).map(stemPoseToken),
  );
  // Also keep exact unstemmed words for exact phrase matching & 3-char words
  const tight = isTightShot(shotType);

  let bestId: string | undefined;
  let bestScore = 0;

  for (const entry of catalog.poses) {
    if (NEUTRAL_POSE_IDS.has(entry.pose_id)) continue;
    if (!isPoseCompatibleWithPosture(entry, postureBucket)) continue;

    const titleText = String(entry.title || '')
      .toLowerCase()
      .replace(/[_-]+/g, ' ')
      .trim();
    const idSuffix = entry.pose_id
      .replace(/^(?:standing|sitting|upper|everyday|lying|kneeling)_/i, '')
      .replace(/_/g, ' ')
      .trim();

    const titleWords = tokenizePoseText(titleText);
    const titleContentStems = Array.from(
      new Set(
        tokenizePoseText(`${titleText} ${idSuffix}`)
          .filter((t) => !POSE_MATCH_STOPWORDS.has(t))
          .map(stemPoseToken),
      ),
    );
    const titleStemSet = new Set(titleContentStems);

    const exactPhraseMatch =
      titleWords.length >= 2 &&
      new RegExp(`(?:^|[^a-z0-9])${escapeRegExp(titleText)}(?:$|[^a-z0-9])`, 'i').test(rawLower);

    let matchedTitleTokens = 0;
    for (const stem of titleContentStems) {
      if (textStems.has(stem)) {
        matchedTitleTokens += 1;
      } else if (
        stem.length >= 4 &&
        Array.from(textStems).some((ts) => ts.length >= 4 && (ts.startsWith(stem) || stem.startsWith(ts)))
      ) {
        matchedTitleTokens += 1;
      }
    }

    const extraTagStems = Array.from(
      new Set(
        (entry.tags || [])
          .flatMap((tg) => tokenizePoseText(tg))
          .filter((t) => !POSE_MATCH_STOPWORDS.has(t))
          .map(stemPoseToken)
          .filter((st) => !titleStemSet.has(st)),
      ),
    );
    let matchedTagExtras = 0;
    for (const stem of extraTagStems) {
      if (textStems.has(stem)) {
        matchedTagExtras += 1;
      }
    }

    const meetsTokenGate =
      exactPhraseMatch ||
      (matchedTitleTokens >= 2 && matchedTitleTokens / Math.max(1, titleContentStems.length) >= 0.5) ||
      (titleContentStems.length === 1 &&
        matchedTitleTokens === 1 &&
        !GENERIC_SINGLE_TOKEN_STEMS.has(titleContentStems[0]));

    if (!meetsTokenGate) continue;

    let score = matchedTitleTokens * 3.0 + matchedTagExtras * 0.75;
    if (exactPhraseMatch) score += 10.0;
    if ((tight && entry.layer === 'upper_body') || (!tight && entry.layer === 'full_body')) {
      score += 0.5;
    }
    if (entry.qa_status === 'verified') {
      score += 0.3;
    }

    if (score > bestScore) {
      bestScore = score;
      bestId = entry.pose_id;
    }
  }

  return bestScore >= 4.0 ? bestId : undefined;
}

export function populateSequenceCharacterPoses(
  sequence: {
    characters?: Array<{ id: string }>;
    scenes?: Array<{
      beats?: Array<{ beat_id: string; description?: string }>;
      world_states?: Array<{
        beat_id: string;
        actors?: Record<string, { character_id?: string; posture?: string; action?: string; pose_id?: string }>;
      }>;
      shots?: Array<{
        shot_id?: string;
        beat?: string;
        shot_type?: string;
        is_montage?: boolean;
        subject?: string;
        visual_details?: string;
        character_postures?: Record<string, string>;
        character_poses?: Record<string, string>;
      }>;
    }>;
  },
  catalog?: PoseCatalog | null,
): void {
  const activeCatalog = catalog === undefined ? loadPoseCatalog() : catalog;
  if (!activeCatalog) return;

  const byId = new Map<string, PoseCatalogEntry>();
  for (const entry of activeCatalog.poses) {
    byId.set(entry.pose_id, entry);
  }

  const allCharIds = (sequence.characters || []).map((c) => c.id).filter(Boolean);

  for (const scene of sequence.scenes || []) {
    const beatDescById = new Map<string, string>();
    for (const b of scene.beats || []) {
      if (b?.beat_id) beatDescById.set(b.beat_id, b.description || '');
    }

    const wsByBeat = new Map<string, Record<string, { character_id?: string; posture?: string; action?: string; pose_id?: string }>>();
    for (const ws of scene.world_states || []) {
      if (!ws?.beat_id || !ws.actors) continue;
      wsByBeat.set(ws.beat_id, ws.actors);
      const beatDesc = beatDescById.get(ws.beat_id) || '';
      const beatActorIds = Object.keys(ws.actors);
      const charList = beatActorIds.length > 0 ? beatActorIds : allCharIds;
      for (const [cid, actor] of Object.entries(ws.actors)) {
        const posture = actor.posture || 'standing';
        const picked = selectPoseForActor({
          characterId: cid,
          posture,
          explicitPoseId: actor.pose_id,
          actionText: actor.action,
          beatDescription: beatDesc,
          allCharacterIds: charList,
          isSubject: charList.length <= 1,
          catalog: activeCatalog,
        });
        if (picked) {
          actor.pose_id = picked;
        }
      }
    }

    for (const shot of scene.shots || []) {
      if (shot.is_montage || String(shot.shot_type || '').toUpperCase() === 'INSERT') {
        continue;
      }
      const wsActors = shot.beat ? wsByBeat.get(shot.beat) : undefined;
      const beatDesc = shot.beat ? beatDescById.get(shot.beat) || '' : '';
      const candidateCids = new Set<string>([
        ...Object.keys(shot.character_postures || {}),
        ...Object.keys(wsActors || {}),
        ...Object.keys(shot.character_poses || {}),
      ]);
      if (candidateCids.size === 0) continue;

      const charList = Array.from(candidateCids);
      const nextPoses: Record<string, string> = {};
      for (const cid of charList) {
        const actor = wsActors?.[cid];
        const posture = shot.character_postures?.[cid] || actor?.posture || 'standing';
        const explicitRaw = shot.character_poses?.[cid];
        let picked = selectPoseForActor({
          characterId: cid,
          posture,
          shotType: shot.shot_type,
          isMontage: shot.is_montage,
          explicitPoseId: explicitRaw,
          actionText: actor?.action,
          shotVisualDetails: shot.visual_details,
          beatDescription: beatDesc,
          allCharacterIds: charList,
          isSubject: String(shot.subject || '').toUpperCase() === cid.toUpperCase(),
          catalog: activeCatalog,
        });
        if (!picked && actor?.pose_id) {
          const entry = byId.get(actor.pose_id);
          if (entry && isPoseCompatibleWithPosture(entry, posture)) {
            picked = entry.pose_id;
          }
        }
        if (picked) {
          nextPoses[cid] = picked;
        }
      }
      if (Object.keys(nextPoses).length > 0) {
        shot.character_poses = nextPoses;
      }
    }
  }
}

export interface PosePromptMetadata {
  poseId: string;
  label: string;
  description?: string;
  basePosture?: string;
  layer?: string;
}

function lookupCaseInsensitive(
  map: Record<string, string> | null | undefined,
  charId: string,
): string | undefined {
  if (!map || !charId) return undefined;
  if (typeof map[charId] === 'string' && map[charId].trim()) {
    return map[charId].trim();
  }
  const target = charId.trim().toUpperCase();
  for (const [k, v] of Object.entries(map)) {
    if (k.trim().toUpperCase() === target && typeof v === 'string' && v.trim()) {
      return v.trim();
    }
  }
  return undefined;
}

export function resolveCharacterPoseId(
  charId: string,
  shot?: { character_poses?: Record<string, string> | null } | null,
  metaEntry?: { pose_id?: string | null; [key: string]: any } | null,
  beatActor?: { pose_id?: string | null; [key: string]: any } | null,
): string | undefined {
  if (typeof metaEntry?.pose_id === 'string' && metaEntry.pose_id.trim()) {
    return metaEntry.pose_id.trim();
  }
  const shotPose = lookupCaseInsensitive(shot?.character_poses, charId);
  if (shotPose) {
    return shotPose;
  }
  if (typeof beatActor?.pose_id === 'string' && beatActor.pose_id.trim()) {
    return beatActor.pose_id.trim();
  }
  return undefined;
}

function humanizePoseId(poseId: string): string {
  const stripped = poseId
    .trim()
    .replace(/^(?:standing|sitting|upper|lying|kneeling)_/i, '')
    .replace(/_/g, ' ')
    .trim();
  if (!stripped) return poseId.trim();
  return stripped.charAt(0).toUpperCase() + stripped.slice(1);
}

export function sanitizePosePromptDescription(rawDesc?: string | null): string | undefined {
  const trimmed = rawDesc?.trim();
  if (!trimmed) return undefined;
  const cameraBoilerplateRe = /\b(?:camera|lens|viewer)\b|^Framed\s+from\b/i;
  const sentences = trimmed.match(/[^.!?]+[.!?]?/g)?.map((s) => s.trim()).filter(Boolean) || [];
  if (sentences.length === 0) return undefined;

  let candidate = sentences[0];
  if (cameraBoilerplateRe.test(sentences[0]) && sentences.length >= 2 && !cameraBoilerplateRe.test(sentences[1])) {
    candidate = sentences[1];
  } else {
    candidate = sentences[0]
      .replace(/^Framed\s+from\s+[^,]+,\s*/i, '')
      .replace(/,?\s*with\s+(?:the\s+|their\s+)?head\s+turned\s+(?:back\s+)?(?:toward|towards|to)\s+(?:the\s+)?camera(?:\s+lens)?\b/gi, '')
      .replace(/,?\s*angled\s+(?:slightly\s+)?to\s+the\s+(?:left|right)\s+of\s+the\s+camera\b/gi, '')
      .replace(/,?\s*with\s+(?:the\s+|their\s+)?back\s+to\s+(?:the\s+)?camera\b/gi, '')
      .replace(/,?\s*(?:facing|looking)\s+(?:directly\s+)?(?:at|into|toward|towards)?\s*(?:the\s+)?camera(?:\s+lens)?\b/gi, '')
      .replace(/,?\s*(?:turned|turning)\s+(?:back\s+)?(?:toward|towards|to)\s+(?:the\s+)?camera(?:\s+lens)?\b/gi, '')
      .replace(/\s+(?:toward|towards)\s+(?:the\s+)?camera\b/gi, '');
  }

  let normalized = candidate
    .replace(/\s+,/g, ',')
    .replace(/\s+([.!?])/g, '$1')
    .replace(/,\s*([.!?])/g, '$1')
    .replace(/^[\s,;:.!?-]+/, '')
    .replace(/\s{2,}/g, ' ')
    .trim();

  if (normalized.length < 8) return undefined;
  normalized = normalized.charAt(0).toUpperCase() + normalized.slice(1);
  if (normalized.length > 180) {
    normalized = `${normalized.slice(0, 177).trimEnd()}...`;
  }
  return normalized;
}

export function resolvePosePromptMetadata(
  poseId?: string | null,
  catalog?: PoseCatalog | null,
): PosePromptMetadata | null {
  const cleanId = typeof poseId === 'string' ? poseId.trim() : '';
  if (!cleanId) return null;
  const activeCatalog = catalog === undefined ? loadPoseCatalog() : catalog;
  const entry = activeCatalog?.poses.find((p) => p.pose_id === cleanId);
  const label = entry?.title?.trim() || humanizePoseId(cleanId);
  const description = sanitizePosePromptDescription(entry?.description);
  return {
    poseId: cleanId,
    label,
    ...(description ? { description } : {}),
    ...(entry?.base_posture ? { basePosture: entry.base_posture } : {}),
    ...(entry?.layer ? { layer: entry.layer } : {}),
  };
}
