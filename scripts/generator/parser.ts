/**
 * parser.ts — turns raw .nss.md text into a structured, line-tracked document.
 *
 * Independent of fountain-js: that library doesn't understand our boneyard
 * declaration block, sigils, or beats. We only need a light structural pass.
 */

import { DIRECTIVE_REGISTRY, LIGHTING_STATE_VALUE_RE, SetSchema } from "./schema";

const SET_TOP_LEVEL_KEYS = new Set(Object.keys(SetSchema.shape));

export interface ParsedEntityRef {
  sigil: "@" | "$" | "#" | "{" | "%" | "^" | "&";
  name: string; // normalized (no sigil, no trailing ?)
  raw: string; // as written, e.g. "@SARAH" or "@DETECTIVE?"
  stub: boolean; // trailing ? present
  line: number;
  context: "action" | "cue" | "scene_heading" | "zone" | "inline_def" | "camera" | "graphic" | "motif";
  inlineDesc?: string; // for $X{...}
  offScreen?: boolean; // true for V.O. / O.S. / O.C. dialogue cues
}

export interface ParsedDialogue {
  speaker: string;
  cueExtension?: string;
  offScreen?: boolean;
  parenthetical?: string;
  text: string;
  line: number;
}

export interface ParsedBeatBlockingItem {
  character: string;
  start_zone: string;
  end_zone?: string;
  posture: string;
  pose?: string;
  action?: string;
  wardrobe?: string;
  condition?: string;
  line: number;
}

export interface ParsedBeat {
  label?: string;
  directives: Record<string, string>;
  unknownDirectives: { key: string; line: number }[];
  blocking?: ParsedBeatBlockingItem[];
  line: number;
  dialogue: ParsedDialogue[];
  actionBlocks: string[];
}

export interface ParsedScene {
  setRef: string;
  line: number;
  beats: ParsedBeat[];
}

export interface ParsedTransitionDirective {
  type: string;
  body?: string;
  compiles_to: string;
  line: number;
  beat?: string;
}

export interface ParsedDoc {
  titlePage: Record<string, string>;
  hasFormatKey: boolean;
  cast: Record<string, { fields: Record<string, unknown>; line: number }>;
  props: Record<string, { prompt: string; line: number; source: "block" | "inline"; persists?: boolean; series_persists?: boolean; states?: Record<string, string>; series_states?: Record<string, string>; placement?: any; role?: string; hero?: boolean; clue?: boolean }>;
  sets: Record<string, { fields: Record<string, unknown>; line: number }>;
  zones: Record<string, { fields: Record<string, unknown>; line: number }>;
  cameras: Record<string, { fields: Record<string, unknown>; line: number }>;
  graphics: Record<string, { fields: Record<string, unknown>; line: number }>;
  motifs: Record<string, { fields: Record<string, unknown>; line: number }>;
  series?: { fields: Record<string, unknown>; line: number };
  loop?: { fields: Record<string, unknown>; line: number };
  coverage?: { fields: Record<string, unknown>; line: number };
  transitionDirectives: ParsedTransitionDirective[];
  refs: ParsedEntityRef[];
  beats: ParsedBeat[];
  scenes: ParsedScene[];
  // duplicate inline prop defs tracked for E006
  propDefSites: Record<string, { line: number; body: string }[]>;
}

const TITLE_KEY_RE = /^([A-Za-z][A-Za-z ]*):\s*(.*)$/;

export function parse(src: string): ParsedDoc {
  const lines = src.split(/\r?\n/);
  const doc: ParsedDoc = {
    titlePage: {},
    hasFormatKey: false,
    cast: {},
    props: {},
    sets: {},
    zones: {},
    cameras: {},
    graphics: {},
    motifs: {},
    transitionDirectives: [],
    refs: [],
    beats: [],
    scenes: [],
    propDefSites: {},
  };

  // --- locate boneyard declaration block -------------------------------
  let declStart = -1;
  let declEnd = -1;
  for (let i = 0; i < lines.length; i++) {
    const trimmedLine = lines[i].trim();
    if (declStart === -1 && /^(\/\\?\*|\/\*)\s*==/.test(trimmedLine)) declStart = i;
    else if (declStart !== -1 && /==\s*(\\?\*\/|\*\/)$/.test(trimmedLine)) {
      declEnd = i;
      break;
    }
  }

  // --- title page: lines before declaration block (or before first scene)
  const titleEnd = declStart === -1 ? lines.length : declStart;
  for (let i = 0; i < titleEnd; i++) {
    const m = lines[i].match(TITLE_KEY_RE);
    if (m) {
      doc.titlePage[m[1].trim()] = m[2].trim();
      if (m[1].trim() === "Format") doc.hasFormatKey = true;
    }
  }

  // --- declaration block ------------------------------------------------
  if (declStart !== -1 && declEnd !== -1) {
    parseDeclarations(lines, declStart, declEnd, doc);
  }

  // --- body (everything after declaration block) ------------------------
  const bodyStart = declEnd === -1 ? 0 : declEnd + 1;
  parseBody(lines, bodyStart, doc);

  return doc;
}

function parseDeclarations(
  lines: string[],
  start: number,
  end: number,
  doc: ParsedDoc
): void {
  type Section = "none" | "cast" | "props" | "sets" | "zones" | "cameras" | "loop" | "graphics" | "motifs" | "series" | "coverage";
  let section: Section = "none";
  let curEntity: string | null = null;
  let curProp: string | null = null;
  let curObj: Record<string, unknown> | null = null;
  let lastKey: string | null = null;
  let lastKeyIndent: number | null = null;

  const flush = () => {
    curEntity = null;
    curProp = null;
    curObj = null;
    lastKey = null;
    lastKeyIndent = null;
  };

  const NESTED_KEYS: Record<string, Set<string>> = {
    walls: new Set(["north", "south", "east", "west"]),
    lighting: new Set(["key", "fill", "contrast", "palette", "film"]),
    audio_bed: new Set(["claimed", "actual"]),
    reset_state: new Set(),
    lighting_states: new Set(), // arbitrary state IDs; membership is decided by indentation
  };

  for (let i = start; i <= end; i++) {
    const lineNo = i + 1;
    let line = lines[i];
    // strip the boneyard fences themselves.
    line = line.replace(/^(\/\\?\*|\/\*)\s*==/, "==").replace(/==\s*(\\?\*\/|\*\/)\s*$/, "");
    const trimmed = line.trim();
    if (!trimmed) continue;

    const sec = trimmed.match(/^==\s*(CAST|PROPS|SETS|ZONES|CAMERAS|LOOP|GRAPHICS|GFX|MOTIFS|SERIES|COVERAGE)\s*==$/i);
    if (sec) {
      if (curEntity && curObj) commitEntity(section, curEntity, curObj, doc);
      flush();
      const secName = sec[1].toLowerCase();
      section = (secName === "gfx" ? "graphics" : secName) as Section;
      if (section === "loop") {
        curEntity = "LOOP";
        curObj = { __line: lineNo };
      } else if (section === "series") {
        curEntity = "SERIES";
        curObj = { __line: lineNo };
      } else if (section === "coverage") {
        curEntity = "COVERAGE";
        curObj = { __line: lineNo };
      }
      continue;
    }

    if (section === "props") {
      const head = trimmed.match(/^\$([A-Z][A-Z0-9_]*)(?::\s*(.+))?$/);
      if (head) {
        curProp = head[1];
        const promptText = head[2] ? head[2].trim() : "";
        doc.props[curProp] = { prompt: promptText, line: lineNo, source: "block" };
        if (promptText) {
          (doc.propDefSites[curProp] ||= []).push({ line: lineNo, body: promptText });
        }
        continue;
      }

      const kv = trimmed.match(/^([a-z0-9_()]+):\s*(.*)$/);
      if (kv && curProp && doc.props[curProp]) {
        const key = kv[1];
        const val = kv[2].trim();
        const stateMatch = key.match(/^state\((\d+)\)$/);
        const seriesStateMatch = key.match(/^series_state\((\d+)\)$/);
        if (stateMatch) {
          (doc.props[curProp].states ||= {})[stateMatch[1]] = val;
        } else if (seriesStateMatch) {
          (doc.props[curProp].series_states ||= {})[seriesStateMatch[1]] = val;
        } else if (key === "prompt") {
          doc.props[curProp].prompt = val;
          (doc.propDefSites[curProp] ||= []).push({ line: lineNo, body: val });
        } else if (key === "placement") {
          doc.props[curProp].placement = parsePlacementString(val);
        } else if (key === "persists") {
          doc.props[curProp].persists = val === "true" || val === "yes";
        } else if (key === "series_persists") {
          doc.props[curProp].series_persists = val === "true" || val === "yes";
        } else if (key === "role") {
          doc.props[curProp].role = val;
        } else if (key === "hero") {
          doc.props[curProp].hero = val === "true" || val === "yes";
        } else if (key === "clue") {
          doc.props[curProp].clue = val === "true" || val === "yes";
        }
        continue;
      }
      continue;
    }

    // cast / sets / zones / cameras / loop / graphics / motifs: entity header
    const indent = line.match(/^(\s*)/)?.[1].length ?? 0;
    let head: RegExpMatchArray | null = null;
    if (section === "cast" || section === "sets") {
      head = trimmed.match(/^([@#])([A-Z][A-Z0-9_]*)$/);
    } else if (section === "zones") {
      head = trimmed.match(/^\{?([a-z][a-z0-9_]*)\}?$/);
    } else if (section === "cameras") {
      head = trimmed.match(/^%([A-Z0-9_]+)$/);
    } else if (section === "graphics") {
      head = trimmed.match(/^\^?([A-Z0-9_]+)$/);
    } else if (section === "motifs") {
      head = trimmed.match(/^&?([A-Z0-9_]+)$/);
    }

    const isEntityHeader = head && (
      trimmed.startsWith("@") ||
      trimmed.startsWith("#") ||
      trimmed.startsWith("{") ||
      trimmed.startsWith("%") ||
      trimmed.startsWith("^") ||
      trimmed.startsWith("&") ||
      (section === "zones" && !trimmed.includes(":"))
    );

    if (isEntityHeader) {
      if (curEntity && curObj) commitEntity(section, curEntity, curObj, doc);
      curEntity = section === "zones" ? head![1] : (section === "cameras" || section === "graphics" || section === "motifs" ? head![1] : head![2]);
      curObj = { __line: lineNo };
      lastKey = null;
      lastKeyIndent = null;
      continue;
    }

    // key: value (possibly a nested block like walls:/lighting:/audio_bed:/reset_state:)
    const kv = trimmed.match(/^([@$]?[a-zA-Z0-9_]+):\s*(.*)$/);
    if (kv && curObj) {
      const key = kv[1];
      const val = kv[2];
      if (lastKey) {
        if (lastKey === "reset_state") {
          if (key === "persists" || key === "anchors" || key === "trigger") {
            lastKey = null;
            lastKeyIndent = null;
          }
        } else if (lastKey === "lighting_states") {
          const isIndentedChild = lastKeyIndent !== null && indent > lastKeyIndent && !SET_TOP_LEVEL_KEYS.has(key);
          const isUnindentedLightingState = !SET_TOP_LEVEL_KEYS.has(key) && LIGHTING_STATE_VALUE_RE.test(val.trim());
          if (!isIndentedChild && !isUnindentedLightingState) {
            lastKey = null;
            lastKeyIndent = null;
          }
        } else {
          const allowedChildren = NESTED_KEYS[lastKey];
          if (allowedChildren && !allowedChildren.has(key)) {
            lastKey = null;
            lastKeyIndent = null;
          }
        }
      }
      if (val === "" && (key === "walls" || key === "lighting" || key === "audio_bed" || key === "reset_state" || key === "lighting_states")) {
        curObj[key] = { __line: lineNo };
        lastKey = key;
        lastKeyIndent = indent;
      } else {
        assignField(curObj, lastKey, key, coerce(key, val), lineNo);
      }
      continue;
    }

    // continuation line (indented, belongs to lastKey's value as text)
    if (curObj && lastKey && indent >= 4) {
      appendContinuation(curObj, lastKey, trimmed);
    }
  }
  if (curEntity && curObj) commitEntity(section, curEntity, curObj, doc);
}

function assignField(
  obj: Record<string, unknown>,
  parentBlock: string | null,
  key: string,
  value: unknown,
  line: number
): void {
  if (parentBlock && (parentBlock === "walls" || parentBlock === "lighting" || parentBlock === "audio_bed" || parentBlock === "reset_state" || parentBlock === "lighting_states")) {
    const block = obj[parentBlock] as Record<string, unknown>;
    block[key] = value;
  } else {
    obj[key] = value;
  }
}

function appendContinuation(
  obj: Record<string, unknown>,
  key: string,
  text: string
): void {
  // continuation only applies to top-level text fields (dna/desc)
  if (typeof obj[key] === "string") {
    obj[key] = `${obj[key] as string} ${text}`.trim();
  }
}

function coerce(key: string, val: string): unknown {
  if (key === "size_m") {
    const m = val.match(/^\[\s*([^\]]*)\]$/);
    if (m) return m[1].split(",").map((x) => Number(x.trim()));
    return val; // leave malformed for E011 to catch
  }
  if (key === "zones" || key === "persists" || key === "recurring_cast" || key === "series_persists") {
    if (key === "zones") {
      return val
        .split(",")
        .map((z) => z.trim().replace(/^\{|\}$/g, ""))
        .filter(Boolean);
    }
    if (key === "persists" || key === "series_persists") {
      if (val.startsWith("[")) {
        const m = val.match(/^\[\s*([^\]]*)\]$/);
        if (m) return m[1].split(",").map((x) => x.trim().replace(/^[\$]/, "")).filter(Boolean);
      } else {
        return [val.trim().replace(/^[\$]/, "")];
      }
    }
    if (key === "recurring_cast") {
      if (val.startsWith("[")) {
        const m = val.match(/^\[\s*([^\]]*)\]$/);
        if (m) return m[1].split(",").map((x) => x.trim().replace(/^[@]/, "")).filter(Boolean);
      } else {
        return [val.trim().replace(/^[@]/, "")];
      }
    }
  }
  if (key === "min_shots") {
    return /^\d+$/.test(val.trim()) ? Number(val.trim()) : val; // leave malformed for E011
  }
  if (key === "shot_sizes" || key === "heights" || key === "orientations") {
    return val.split(",").map((x) => x.trim()).filter(Boolean);
  }
  if (key === "dressing_kits") {
    if (val.startsWith("[")) {
      const m = val.match(/^\[\s*([^\]]*)\]$/);
      if (m) return m[1].split(",").map((x) => x.trim()).filter(Boolean);
    } else if (val.includes(",")) {
      return val.split(",").map((x) => x.trim()).filter(Boolean);
    } else if (val) {
      return [val.trim()];
    }
  }
  return val;
}

function commitEntity(
  section: string,
  name: string,
  obj: Record<string, unknown>,
  doc: ParsedDoc
): void {
  const line = (obj.__line as number) ?? 0;
  delete obj.__line;
  // strip __line from nested blocks
  for (const k of ["walls", "lighting", "audio_bed", "reset_state", "lighting_states"]) {
    if (obj[k] && typeof obj[k] === "object") delete (obj[k] as any).__line;
  }
  if (section === "cast") doc.cast[name] = { fields: obj, line };
  else if (section === "sets") doc.sets[name] = { fields: obj, line };
  else if (section === "zones") doc.zones[name] = { fields: obj, line };
  else if (section === "cameras") doc.cameras[name] = { fields: obj, line };
  else if (section === "graphics") doc.graphics[name] = { fields: obj, line };
  else if (section === "motifs") doc.motifs[name] = { fields: obj, line };
  else if (section === "series") {
    doc.series = { fields: obj, line };
    if (typeof obj.series_anchors === "string") {
      extractInlineRefs(obj.series_anchors, line, doc);
    }
  }
  else if (section === "loop") {
    doc.loop = { fields: obj, line };
    if (typeof obj.anchors === "string") {
      extractInlineRefs(obj.anchors, line, doc);
    }
  }
  else if (section === "coverage") doc.coverage = { fields: obj, line };
}

function createImplicitBeat(scene: ParsedScene, line: number, doc: ParsedDoc): ParsedBeat {
  const beat: ParsedBeat = {
    directives: {},
    unknownDirectives: [],
    line,
    dialogue: [],
    actionBlocks: [],
  };
  scene.beats.push(beat);
  doc.beats.push(beat);
  return beat;
}

function parseBody(lines: string[], start: number, doc: ParsedDoc): void {
  let currentScene: ParsedScene | null = null;
  let currentBeat: ParsedBeat | null = null;
  let prevLineEmpty = true;

  for (let i = start; i < lines.length; i++) {
    const lineNo = i + 1;
    let trimmed = lines[i].trim();
    if (trimmed.startsWith("> >")) {
      trimmed = ">>" + trimmed.slice(3);
    }

    if (!trimmed) {
      prevLineEmpty = true;
      continue;
    }

    // scene heading: #SET_NAME or INT./EXT. (we key off # for standing-set references)
    if (trimmed.startsWith("#")) {
      const setRef = trimmed.slice(1).trim().split(/\s+/)[0];
      doc.refs.push({
        sigil: "#",
        name: setRef,
        raw: `#${setRef}`,
        stub: false,
        line: lineNo,
        context: "scene_heading",
      });

      if (!currentScene || currentScene.setRef !== setRef || currentScene.beats.length > 0) {
        currentScene = {
          setRef,
          line: lineNo,
          beats: [],
        };
        doc.scenes.push(currentScene);
      }
      currentBeat = null;
      prevLineEmpty = true;
      continue;
    }

    // transition directive: >DIRECTIVE (e.g. >CARD: ..., >SIGNAL LOST., >RESET., >FADE OUT.)
    if (trimmed.startsWith(">") && !trimmed.startsWith(">>")) {
      const transLine = lineNo;
      const rawBody = trimmed.replace(/^>\s*/, "").trim();
      let matchedKey: string | undefined;
      let directiveBody: string | undefined;

      for (const [key, def] of Object.entries(DIRECTIVE_REGISTRY)) {
        const escapedKey = key.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        const keyRe = new RegExp(`^${escapedKey}(?:\\.|\\:?\\s*(.*))?$`, "i");
        const m = rawBody.match(keyRe);
        if (m) {
          matchedKey = key;
          directiveBody = m[1] ? m[1].trim().replace(/\.$/, "") : undefined;
          break;
        }
      }

      if (matchedKey) {
        const def = DIRECTIVE_REGISTRY[matchedKey];
        doc.transitionDirectives.push({
          type: matchedKey,
          body: directiveBody,
          compiles_to: def.compiles_to,
          line: transLine,
          beat: currentBeat?.label || (currentScene ? `beat_${currentScene.beats.length}` : undefined),
        });
        prevLineEmpty = true;
        continue;
      }
    }

    // beat marker
    if (trimmed.startsWith(">>")) {
      const beat = parseBeat(trimmed, lineNo);
      currentBeat = beat;
      if (currentScene) {
        currentScene.beats.push(beat);
      }
      doc.beats.push(beat);

      // Check subsequent indented or blockquote-prefixed lines for blocking: or shots: sub-block
      let nextIdx = i + 1;
      let inBlockingBlock = false;
      let inShotsBlock = false;
      while (nextIdx < lines.length) {
        const nextLine = lines[nextIdx];
        const nextTrimmed = nextLine.trim();
        const nextIndent = nextLine.match(/^(\s*)/)?.[1].length ?? 0;

        // Allow blank lines between `>> blocking:` / `>> shots:` and indented items (e.g. Prettier markdown formatting)
        if (!nextTrimmed) {
          if (inBlockingBlock || inShotsBlock) {
            let lookahead = nextIdx + 1;
            while (lookahead < lines.length && !lines[lookahead].trim()) {
              lookahead++;
            }
            if (lookahead < lines.length) {
              const laLine = lines[lookahead];
              const laTrimmed = laLine.trim();
              const laIndent = laLine.match(/^(\s*)/)?.[1].length ?? 0;
              const laStripped = laTrimmed.replace(/^(?:>\s*)+/, "").trim();
              const isContinuation =
                (inBlockingBlock && (laStripped === "(empty)" || /^@[A-Z][A-Z0-9_]*:/i.test(laStripped))) ||
                (inShotsBlock && (laStripped.startsWith("-") || laStripped.startsWith("*"))) ||
                (laIndent > 0 && (laStripped.startsWith("@") || laStripped.startsWith("-") || laStripped.startsWith("*")));
              if (isContinuation) {
                nextIdx = lookahead;
                continue;
              }
            }
          }
          break;
        }
        if (nextIndent === 0 && !nextTrimmed.startsWith(">")) break;

        const strippedBlockquote = nextTrimmed.replace(/^(?:>\s*)+/, "").trim();
        const normalizedHeader = strippedBlockquote.toLowerCase();
        if (normalizedHeader === "blocking:") {
          inBlockingBlock = true;
          inShotsBlock = false;
          nextIdx++;
          continue;
        }
        if (normalizedHeader === "shots:") {
          inShotsBlock = true;
          inBlockingBlock = false;
          nextIdx++;
          continue;
        }

        if (inShotsBlock) {
          if (strippedBlockquote.startsWith("-") || strippedBlockquote.startsWith("*")) {
            const shotText = strippedBlockquote.replace(/^[-*]\s*/, "");
            beat.actionBlocks.push(shotText);
            extractInlineRefs(shotText, nextIdx + 1, doc);
            nextIdx++;
            continue;
          }
        }

        if (inBlockingBlock) {
          if (strippedBlockquote === "(empty)") {
            nextIdx++;
            continue;
          }
          const itemMatch = strippedBlockquote.match(/^@([A-Z][A-Z0-9_]*):\s*\{([a-z0-9_]+)\}(?:\s*->\s*\{([a-z0-9_]+)\})?\s+([a-z_]+)(?:,\s*(.+))?$/i);
          if (itemMatch) {
            const charName = itemMatch[1];
            const startZone = itemMatch[2];
            const endZone = itemMatch[3];
            const posture = itemMatch[4].toLowerCase();
            const action = itemMatch[5]?.trim();

            beat.blocking ||= [];

            // Extract pose:, wardrobe:, and condition: directives in any order
            let cleanAction = action;
            let pose: string | undefined;
            let wardrobe: string | undefined;
            let condition: string | undefined;
            if (cleanAction) {
              const dirRe = /(?:^|,\s*)(pose|wardrobe|condition):\s*/gi;
              const matches: Array<{ key: string; matchStart: number; valueStart: number }> = [];
              let dm: RegExpExecArray | null;
              while ((dm = dirRe.exec(cleanAction)) !== null) {
                matches.push({
                  key: dm[1].toLowerCase(),
                  matchStart: dm.index,
                  valueStart: dirRe.lastIndex,
                });
              }
              if (matches.length > 0) {
                const prefix = cleanAction.slice(0, matches[0].matchStart).replace(/,\s*$/, "").trim();
                for (let mi = 0; mi < matches.length; mi++) {
                  const valEnd = mi + 1 < matches.length ? matches[mi + 1].matchStart : cleanAction.length;
                  const val = cleanAction.slice(matches[mi].valueStart, valEnd).replace(/,\s*$/, "").trim();
                  if (!val) continue;
                  if (matches[mi].key === "pose") pose = val.replace(/^["']|["']$/g, "").trim();
                  else if (matches[mi].key === "wardrobe") wardrobe = val;
                  else if (matches[mi].key === "condition") condition = val;
                }
                cleanAction = prefix || undefined;
              }
            }

            beat.blocking.push({
              character: charName,
              start_zone: startZone,
              end_zone: endZone,
              posture,
              ...(pose ? { pose } : {}),
              action: cleanAction,
              wardrobe,
              condition,
              line: nextIdx + 1,
            });

            doc.refs.push({
              sigil: "@",
              name: charName,
              raw: `@${charName}`,
              stub: false,
              line: nextIdx + 1,
              context: "action",
            });
            doc.refs.push({
              sigil: "{",
              name: startZone,
              raw: `{${startZone}}`,
              stub: false,
              line: nextIdx + 1,
              context: "zone",
            });
            if (endZone) {
              doc.refs.push({
                sigil: "{",
                name: endZone,
                raw: `{${endZone}}`,
                stub: false,
                line: nextIdx + 1,
                context: "zone",
              });
            }
            nextIdx++;
            continue;
          }
        }

        break;
      }

      i = nextIdx - 1;
      prevLineEmpty = true;
      continue;
    }

    // dialogue cue: bare UPPERCASE name on its own line (must follow empty line)
    const cue = trimmed.match(/^([A-Z][A-Z0-9_ ]*)(\s*\(.*\))?$/);
    const isCue = cue &&
                  !trimmed.startsWith("$") &&
                  !trimmed.startsWith("@") &&
                  !trimmed.startsWith("#") &&
                  trimmed === trimmed.toUpperCase() &&
                  cue[1].trim().length > 1 &&
                  prevLineEmpty;

    if (isCue) {
      const speaker = cue[1].trim().replace(/\s+/g, "_");
      const cueExtension = cue[2] ? cue[2].trim().replace(/^\(|\)$/g, "").trim() : undefined;
      const isOffScreen = Boolean(
        cueExtension && /\b(?:V\.?O\.?|O\.?S\.?|O\.?C\.?|VOICE[- ]?OVER|OFF[- ]?SCREEN)\b/i.test(cueExtension)
      );
      let parenthetical: string | undefined = undefined;
      const dialogueLines: string[] = [];
      const dialogueStartLine = lineNo;

      let nextIdx = i + 1;
      // skip empty lines
      while (nextIdx < lines.length && !lines[nextIdx].trim()) {
        nextIdx++;
      }

      // check if next line is parenthetical
      if (nextIdx < lines.length) {
        const nextTrimmed = lines[nextIdx].trim();
        if (nextTrimmed.startsWith("(") && nextTrimmed.endsWith(")")) {
          parenthetical = nextTrimmed.slice(1, -1).trim();
          nextIdx++;
          // skip empty lines
          while (nextIdx < lines.length && !lines[nextIdx].trim()) {
            nextIdx++;
          }
        }
      }

      // read dialogue text lines until we hit an empty line or a beat marker or a scene heading
      while (nextIdx < lines.length) {
        const nextLine = lines[nextIdx];
        const nextTrimmed = nextLine.trim();
        if (!nextTrimmed) {
          break;
        }
        if (nextTrimmed.startsWith(">>") || nextTrimmed.startsWith("#")) {
          break;
        }
        dialogueLines.push(nextTrimmed);
        nextIdx++;
      }

      i = nextIdx - 1;
      const dialogueText = dialogueLines.join(" ");

      doc.refs.push({
        sigil: "@",
        name: speaker,
        raw: speaker,
        stub: false,
        line: dialogueStartLine,
        context: "cue",
        ...(isOffScreen ? { offScreen: true } : {}),
      });

      if (currentScene) {
        if (!currentBeat) {
          currentBeat = createImplicitBeat(currentScene, dialogueStartLine, doc);
        }
        currentBeat.dialogue.push({
          speaker: speaker,
          ...(cueExtension ? { cueExtension } : {}),
          ...(isOffScreen ? { offScreen: true } : {}),
          parenthetical,
          text: dialogueText,
          line: dialogueStartLine,
        });
      }

      extractInlineRefs(dialogueText, dialogueStartLine, doc);
      if (parenthetical) {
        extractInlineRefs(parenthetical, dialogueStartLine, doc);
      }

      prevLineEmpty = true;
      continue;
    }

    // action text: group consecutive non-empty lines (excluding cues, beats, scenes)
    const actionLines: string[] = [trimmed];
    const actionStartLine = lineNo;
    let nextIdx = i + 1;

    while (nextIdx < lines.length) {
      const nextLine = lines[nextIdx];
      const nextTrimmed = nextLine.trim();
      if (!nextTrimmed) break;
      if (nextTrimmed.startsWith(">>") || nextTrimmed.startsWith("#")) break;

      const nextCue = nextTrimmed.match(/^([A-Z][A-Z0-9_]*)(\s*\(.*\))?$/);
      const nextIsCue = nextCue &&
                        !nextTrimmed.startsWith("$") &&
                        !nextTrimmed.startsWith("@") &&
                        !nextTrimmed.startsWith("#") &&
                        nextTrimmed === nextTrimmed.toUpperCase() &&
                        nextCue[1].length > 1;
      if (nextIsCue) {
        break;
      }

      actionLines.push(nextTrimmed);
      nextIdx++;
    }

    i = nextIdx - 1;
    const actionBlockText = actionLines.join(" ");

    if (currentScene) {
      if (!currentBeat) {
        currentBeat = createImplicitBeat(currentScene, actionStartLine, doc);
      }
      currentBeat.actionBlocks.push(actionBlockText);
    }

    extractInlineRefs(actionBlockText, actionStartLine, doc);
    prevLineEmpty = true;
  }
}

function parseBeat(trimmed: string, line: number): ParsedBeat {
  const body = trimmed.replace(/^>>\s*/, "");
  const parts = body.split("|").map((p) => p.trim());
  const beat: ParsedBeat = {
    directives: {},
    unknownDirectives: [],
    line,
    dialogue: [],
    actionBlocks: [],
  };
  // first segment may be a label (no colon)
  if (parts[0] && !parts[0].includes(":")) {
    beat.label = parts[0];
    parts.shift();
  }
  for (const p of parts) {
    if (!p) continue;
    const m = p.match(/^([a-z_]+):\s*(.+)$/);
    if (m) beat.directives[m[1]] = m[2].trim();
    else beat.unknownDirectives.push({ key: p, line });
  }
  return beat;
}

function extractInlineRefs(text: string, line: number, doc: ParsedDoc): void {
  // $PROP{inline def} | $PROP | @CHAR | %CAM | ^GRAPHIC | &MOTIF | {zone}  (trailing ? = stub)
  const re = /([@$])([A-Z][A-Z0-9_]*)(\?)?(\{([^}]*)\})?|([%^&])([A-Z0-9_]+)(\?)?|\{([a-z][a-z0-9_]*)\}/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text)) !== null) {
    if (m[1]) {
      const sigil = m[1] as "@" | "$";
      const name = m[2];
      const stub = !!m[3];
      const inlineDesc = m[5];
      doc.refs.push({
        sigil,
        name,
        raw: m[0],
        stub,
        line,
        context: inlineDesc !== undefined ? "inline_def" : "action",
        inlineDesc,
      });
      if (sigil === "$" && inlineDesc !== undefined) {
        (doc.propDefSites[name] ||= []).push({ line, body: inlineDesc.trim() });
        if (!doc.props[name]) {
          doc.props[name] = { prompt: inlineDesc.trim(), line, source: "inline" };
        }
      }
    } else if (m[6]) {
      const sigil = m[6] as "%" | "^" | "&";
      const name = m[7];
      const stub = !!m[8];
      const context = sigil === "%" ? "camera" : (sigil === "^" ? "graphic" : "motif");
      doc.refs.push({
        sigil,
        name,
        raw: m[0],
        stub,
        line,
        context,
      });
    } else if (m[9]) {
      doc.refs.push({
        sigil: "{",
        name: m[9],
        raw: m[0],
        stub: false,
        line,
        context: "zone",
      });
    }
  }
}

export function parsePlacementString(val: string): { type: string; zone?: string; surface?: string; character?: string } | string {
  const surfaceM = val.match(/^surface\(\s*\{([^}]+)\}\s*(?:,\s*(.+))?\)$/i);
  if (surfaceM) {
    const res: any = { type: "surface", zone: surfaceM[1].trim() };
    if (surfaceM[2]) res.surface = surfaceM[2].trim();
    return res;
  }
  const surfaceSwappedM = val.match(/^surface\(\s*([^,{}]+?)\s*,\s*\{([^}]+)\}\s*\)$/i);
  if (surfaceSwappedM) {
    return { type: "surface", zone: surfaceSwappedM[2].trim(), surface: surfaceSwappedM[1].trim() };
  }
  const floorM = val.match(/^floor\(\s*\{([^}]+)\}\s*\)$/i);
  if (floorM) {
    return { type: "floor", zone: floorM[1].trim() };
  }
  const heldM = val.match(/^held\(\s*@?([A-Z0-9_]+)\s*\)$/i);
  if (heldM) {
    return { type: "held", character: heldM[1].trim() };
  }
  const wallM = val.match(/^wall\(\s*\{([^}]+)\}\s*(?:,\s*(.+))?\)$/i);
  if (wallM) {
    const res: any = { type: "wall", zone: wallM[1].trim() };
    if (wallM[2]) res.surface = wallM[2].trim();
    return res;
  }
  const wallSwappedM = val.match(/^wall\(\s*([^,{}]+?)\s*,\s*\{([^}]+)\}\s*\)$/i);
  if (wallSwappedM) {
    return { type: "wall", zone: wallSwappedM[2].trim(), surface: wallSwappedM[1].trim() };
  }
  return val;
}

