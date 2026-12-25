import fs from "node:fs";
import path from "node:path";
import { parse, ParsedDoc } from "./parser";
import {
  CharacterSchema,
  PropSchema,
  SetSchema,
  ZoneSchema,
  CameraSchema,
  LoopSchema,
  GraphicSchema,
  MotifSchema,
  SeriesSchema,
  CoverageSchema,
  REQUIRED_FIELDS,
  BeatDirectiveKeys,
  A_SIDE_VALUES,
} from "./schema";
import {
  LintDiagnostic,
  LintResult,
  makeResult,
  ERROR_MESSAGES,
  nearest,
} from "./errors";
import { ZodError } from "zod";

export interface LintOptions {
  mode?: "render" | "draft";
  registry?: string[]; // standing-set ids; injected so tests don't import the real one
}

interface LintPoseCatalogEntry {
  pose_id: string;
  layer: string;
  base_posture: string;
  qa_status?: string;
}

let cachedLintPoseCatalog: Map<string, LintPoseCatalogEntry> | null | undefined;
function loadCatalogForLint(): Map<string, LintPoseCatalogEntry> | null {
  if (cachedLintPoseCatalog !== undefined) return cachedLintPoseCatalog;
  try {
    const catPath = path.resolve(__dirname, "../../blender/pose_library/pose_catalog.json");
    if (!fs.existsSync(catPath)) {
      cachedLintPoseCatalog = null;
      return null;
    }
    const parsed = JSON.parse(fs.readFileSync(catPath, "utf8"));
    if (!parsed || !Array.isArray(parsed.poses)) {
      cachedLintPoseCatalog = null;
      return null;
    }
    const map = new Map<string, LintPoseCatalogEntry>();
    for (const p of parsed.poses) {
      if (p?.pose_id && p.qa_status !== "rejected") {
        map.set(String(p.pose_id), {
          pose_id: String(p.pose_id),
          layer: String(p.layer || "full_body"),
          base_posture: String(p.base_posture || "standing"),
          qa_status: p.qa_status,
        });
      }
    }
    cachedLintPoseCatalog = map;
    return map;
  } catch {
    cachedLintPoseCatalog = null;
    return null;
  }
}

function isLintPoseCompatible(entry: LintPoseCatalogEntry, posture: string): boolean {
  const p = String(posture || "standing").toLowerCase();
  if (entry.layer === "upper_body") {
    return p === "standing" || p === "seated" || p === "leaning";
  }
  if (p === "seated") return entry.base_posture === "sitting";
  if (p === "crouching") return entry.base_posture === "kneeling";
  if (p === "lying") return entry.base_posture === "lying";
  return entry.base_posture === "standing";
}

export function lintSource(src: string, opts: LintOptions = {}): LintResult {
  return lint(parse(src), opts);
}

export function lint(doc: ParsedDoc, opts: LintOptions = {}): LintResult {
  const mode = opts.mode ?? "render";
  const registry = opts.registry ?? [];
  const d: LintDiagnostic[] = [];

  const declaredChars = new Set(Object.keys(doc.cast));
  const declaredProps = new Set(Object.keys(doc.props));
  const declaredSets = new Set(Object.keys(doc.sets));
  const declaredCameras = new Set(Object.keys(doc.cameras));
  const declaredGraphics = new Set(Object.keys(doc.graphics));
  const declaredMotifs = new Set(Object.keys(doc.motifs));
  const genre = doc.titlePage["Genre"] || "";
  const isV2 = doc.titlePage["Format"]?.includes("v0.2") || doc.titlePage["Format"]?.includes("Noosphere");

  // zone availability is per-set; for v0.1 we union all declared set zones plus == ZONES ==
  const declaredZones = new Set<string>();
  for (const s of Object.values(doc.sets)) {
    const z = (s.fields.zones as string[] | undefined) ?? [];
    z.forEach((zone) => declaredZones.add(zone));
  }
  for (const z of Object.keys(doc.zones)) {
    declaredZones.add(z);
  }

  // track usage for W001 / W006 unused-entity
  const usedChars = new Set<string>();
  const usedProps = new Set<string>();
  const usedZones = new Set<string>();
  const usedCameras = new Set<string>();
  const usedGraphics = new Set<string>();
  const usedMotifs = new Set<string>();

  if (doc.loop) {
    if (doc.loop.fields.persists && Array.isArray(doc.loop.fields.persists)) {
      for (const p of doc.loop.fields.persists) {
        usedProps.add(String(p).replace(/^\$/, ""));
      }
    }
    if (doc.loop.fields.reset_state && typeof doc.loop.fields.reset_state === "object") {
      for (const p of Object.keys(doc.loop.fields.reset_state)) {
        usedProps.add(p.replace(/^\$/, ""));
      }
    }
  }

  // --- reference resolution (E001-E004, E007 stubs, E012 cameras, E017 motifs, E019 graphics) -----
  for (const ref of doc.refs) {
    // stub handling first
    if (ref.stub) {
      if (mode === "render") {
        d.push(diag("E007", ref.raw.replace(/\?$/, ""), ref.line, "error"));
      }
      // in draft mode, stubs auto-pass; still count as "used"
      if (ref.sigil === "@") usedChars.add(ref.name);
      if (ref.sigil === "$") usedProps.add(ref.name);
      if (ref.sigil === "%") usedCameras.add(ref.name);
      if (ref.sigil === "^") usedGraphics.add(ref.name);
      if (ref.sigil === "&") usedMotifs.add(ref.name);
      continue;
    }

    switch (ref.sigil) {
      case "@":
        if (!declaredChars.has(ref.name)) {
          d.push(
            diag("E001", `@${ref.name}`, ref.line, "error", suggest(ref.name, declaredChars))
          );
        } else usedChars.add(ref.name);
        break;
      case "$":
        if (!declaredProps.has(ref.name)) {
          d.push(
            diag("E002", `$${ref.name}`, ref.line, "error", suggest(ref.name, declaredProps))
          );
        } else usedProps.add(ref.name);
        break;
      case "#":
        if (!declaredSets.has(ref.name)) {
          d.push(
            diag("E003", `#${ref.name}`, ref.line, "error", suggest(ref.name, declaredSets))
          );
        }
        break;
      case "{":
        if (!declaredZones.has(ref.name)) {
          d.push(diag("E004", `{${ref.name}}`, ref.line, "error", suggest(ref.name, declaredZones)));
        } else usedZones.add(ref.name);
        break;
      case "%":
        if (!declaredCameras.has(ref.name)) {
          d.push(diag("E012", `%${ref.name}`, ref.line, "error", suggest(ref.name, declaredCameras)));
        } else usedCameras.add(ref.name);
        break;
      case "^":
        if (!declaredGraphics.has(ref.name)) {
          d.push(diag("E019", `^${ref.name}`, ref.line, "error", suggest(ref.name, declaredGraphics)));
        } else usedGraphics.add(ref.name);
        break;
      case "&":
        if (!declaredMotifs.has(ref.name)) {
          d.push(diag("E017", `&${ref.name}`, ref.line, "error", suggest(ref.name, declaredMotifs)));
        } else usedMotifs.add(ref.name);
        break;
    }
  }

  // --- E006 duplicate prop definition with conflicting bodies ----------
  for (const [name, sites] of Object.entries(doc.propDefSites)) {
    if (sites.length > 1) {
      const bodies = new Set(sites.map((s) => s.body));
      if (bodies.size > 1) {
        d.push(
          diag(
            "E006",
            `$${name}`,
            sites[sites.length - 1].line,
            "error",
            undefined,
            `conflicting definitions at lines ${sites.map((s) => s.line).join(", ")}`
          )
        );
      }
    }
  }

  // --- field schema validation (E005, E009, E011) ----------------------
  for (const [name, entry] of Object.entries(doc.cast)) {
    validateEntity("character", `@${name}`, entry.fields, entry.line, CharacterSchema, d);
  }
  for (const [name, entry] of Object.entries(doc.props)) {
    const propFields: Record<string, unknown> = { prompt: entry.prompt };
    if (entry.placement) propFields.placement = entry.placement;
    if (entry.persists !== undefined) propFields.persists = entry.persists;
    if (entry.series_persists !== undefined) propFields.series_persists = entry.series_persists;
    if (entry.states) propFields.states = entry.states;
    if (entry.series_states) propFields.series_states = entry.series_states;
    if (entry.role) propFields.role = entry.role;
    if (entry.hero !== undefined) propFields.hero = entry.hero;
    if (entry.clue !== undefined) propFields.clue = entry.clue;
    validateEntity("prop", `$${name}`, propFields, entry.line, PropSchema, d);
    if (entry.placement && typeof entry.placement === "object") {
      if (entry.placement.zone && !declaredZones.has(entry.placement.zone)) {
        d.push(diag("E004", `{${entry.placement.zone}}`, entry.line, "error", suggest(entry.placement.zone, declaredZones)));
      }
      if (entry.placement.character && !declaredChars.has(entry.placement.character)) {
        d.push(diag("E001", `@${entry.placement.character}`, entry.line, "error", suggest(entry.placement.character, declaredChars)));
      }
    }
  }
  for (const [name, entry] of Object.entries(doc.sets)) {
    validateEntity("set", `#${name}`, entry.fields, entry.line, SetSchema, d);
    // E010 registry lookup for set_id
    const setId = entry.fields.set_id as string | undefined;
    if (setId && registry.length && !registry.includes(setId)) {
      d.push(diag("E010", setId, entry.line, "error", nearest(setId, registry)));
    }
  }
  for (const [name, entry] of Object.entries(doc.zones)) {
    validateEntity("zone", `{${name}}`, entry.fields, entry.line, ZoneSchema, d);
  }
  for (const [name, entry] of Object.entries(doc.cameras)) {
    validateEntity("camera", `%${name}`, entry.fields, entry.line, CameraSchema, d);
  }
  for (const [name, entry] of Object.entries(doc.graphics)) {
    validateEntity("graphic", `^${name}`, entry.fields, entry.line, GraphicSchema, d);
  }
  for (const [name, entry] of Object.entries(doc.motifs)) {
    validateEntity("motif", `&${name}`, entry.fields, entry.line, MotifSchema, d);
  }
  if (doc.series) {
    validateEntity("series", "SERIES", doc.series.fields, doc.series.line, SeriesSchema, d);
  }
  if (doc.loop) {
    validateEntity("loop", "LOOP", doc.loop.fields, doc.loop.line, LoopSchema, d);
  }
  if (doc.coverage) {
    validateEntity("coverage", "COVERAGE", doc.coverage.fields, doc.coverage.line, CoverageSchema, d);
    const subject = doc.coverage.fields.subject;
    if (typeof subject === "string") {
      const subjectName = subject.replace(/^@/, "");
      if (!declaredChars.has(subjectName)) {
        d.push(diag("E001", `@${subjectName}`, doc.coverage.line, "error", suggest(subjectName, declaredChars)));
      }
    }
  }

  // --- E013 Surveillance Camera Coverage & E012 Camera Validation ---
  if (declaredCameras.size > 0) {
    const requiresCam = doc.titlePage["Genre"] === "security_cam" || !doc.titlePage["Genre"];
    for (const beat of doc.beats) {
      const cam = beat.directives.cam;
      if (!cam) {
        if (requiresCam) {
          d.push(diag("E013", beat.label ?? "(beat)", beat.line, "error"));
        }
      } else {
        const cleanCam = cam.replace(/^%/, "");
        if (!declaredCameras.has(cleanCam)) {
          d.push(diag("E012", `%${cleanCam}`, beat.line, "error", suggest(cleanCam, declaredCameras)));
        } else {
          usedCameras.add(cleanCam);
        }
      }
    }
  }

  // --- E014 Timestamp Monotonicity ------------------------------------
  const lastTimestampPerCam = new Map<string, { seconds: number; line: number }>();
  for (const beat of doc.beats) {
    if (beat.directives.timestamp) {
      const tsSec = parseTimestampSeconds(beat.directives.timestamp);
      if (tsSec === null) {
        d.push(diag("E011", `timestamp:${beat.directives.timestamp}`, beat.line, "error", undefined, "timestamp must be in HH:MM:SS or MM:SS format"));
      } else {
        const camKey = beat.directives.cam ? beat.directives.cam.replace(/^%/, "") : "__global__";
        const last = lastTimestampPerCam.get(camKey);
        if (last && tsSec < last.seconds) {
          d.push(diag("E014", `timestamp:${beat.directives.timestamp}`, beat.line, "error", undefined, `timestamp moved backward from earlier beat at line ${last.line}`));
        } else {
          lastTimestampPerCam.set(camKey, { seconds: tsSec, line: beat.line });
        }
      }
    }
  }

  // --- E015 Loop State Consistency ------------------------------------
  const declaredLoopCycles = new Set<string>();
  for (const beat of doc.beats) {
    if (beat.directives.loop) {
      declaredLoopCycles.add(beat.directives.loop.trim());
    }
  }
  for (const [name, entry] of Object.entries(doc.props)) {
    if (entry.states) {
      for (const loopNum of Object.keys(entry.states)) {
        if (!declaredLoopCycles.has(loopNum)) {
          d.push(diag("E015", `$${name} state(${loopNum})`, entry.line, "error", undefined, `state(${loopNum}) references loop cycle ${loopNum} which is never declared in a loop: directive`));
        }
      }
    }
  }

  // --- E016 Loop Reset State Completeness -----------------------------
  if (doc.loop) {
    const resetState = (doc.loop.fields.reset_state as Record<string, unknown> | undefined) || {};
    const resetStateKeys = new Set(Object.keys(resetState).map(k => k.replace(/^[\$@]/, "")));
    for (const [name, entry] of Object.entries(doc.props)) {
      if (!entry.persists) {
        if (!resetStateKeys.has(name)) {
          d.push(diag("E016", `$${name}`, doc.loop.line, "error", undefined, `non-persistent prop $${name} is missing from loop reset_state`));
        }
      }
    }
  }

  // --- E017 Loop Anchors Referential Validity ------------------------
  if (doc.loop && doc.loop.fields.anchors && typeof doc.loop.fields.anchors === "string") {
    const re = /([@$])([A-Z][A-Z0-9_]*)|(\{([a-z][a-z0-9_]*)\})/g;
    let m: RegExpExecArray | null;
    while ((m = re.exec(doc.loop.fields.anchors)) !== null) {
      if (m[1] === "$") {
        const prop = m[2];
        if (!declaredProps.has(prop)) {
          d.push(diag("E017", `$${prop}`, doc.loop.line, "error", suggest(prop, declaredProps)));
        } else {
          usedProps.add(prop);
        }
      } else if (m[1] === "@") {
        const char = m[2];
        if (!declaredChars.has(char)) {
          d.push(diag("E017", `@${char}`, doc.loop.line, "error", suggest(char, declaredChars)));
        } else {
          usedChars.add(char);
        }
      } else if (m[4]) {
        const zone = m[4];
        if (!declaredZones.has(zone)) {
          d.push(diag("E017", `{${zone}}`, doc.loop.line, "error", suggest(zone, declaredZones)));
        } else {
          usedZones.add(zone);
        }
      }
    }
  }

  // --- beat directive validation (E008, E009, E011, E019, E020, E021) -
  for (const beat of doc.beats) {
    for (const u of beat.unknownDirectives) {
      d.push(diag("E009", u.key, u.line, "error"));
    }
    for (const [k, v] of Object.entries(beat.directives)) {
      if (!BeatDirectiveKeys.has(k)) {
        d.push(diag("E009", k, beat.line, "error"));
        continue;
      }
      if (k === "axis") {
        const m = v.match(/^([@$%{]?[A-Za-z0-9_]+[}]?)<->([@$%{]?[A-Za-z0-9_]+[}]?)$/);
        if (!m) {
          d.push(diag("E011", `axis:${v}`, beat.line, "error"));
        } else {
          for (const endpoint of [m[1], m[2]]) {
            if (endpoint.startsWith("$")) {
              const propName = endpoint.slice(1);
              if (!declaredProps.has(propName)) {
                d.push(diag("E002", `$${propName}`, beat.line, "error", suggest(propName, declaredProps)));
              } else {
                usedProps.add(propName);
              }
            } else if (endpoint.startsWith("{") && endpoint.endsWith("}")) {
              const zoneName = endpoint.slice(1, -1);
              if (!declaredZones.has(zoneName)) {
                d.push(diag("E004", `{${zoneName}}`, beat.line, "error", suggest(zoneName, declaredZones)));
              } else {
                usedZones.add(zoneName);
              }
            } else {
              const charName = endpoint.replace(/^@/, "");
              if (!declaredChars.has(charName)) {
                d.push(diag("E008", charName, beat.line, "error", suggest(charName, declaredChars)));
              } else {
                usedChars.add(charName);
              }
            }
          }
        }
      }
      if (k === "a_side" && !A_SIDE_VALUES.has(v)) {
        d.push(diag("E011", `a_side:${v}`, beat.line, "error"));
      }
      if (k === "part") {
        const pNum = parseInt(v, 10);
        if (isNaN(pNum) || pNum < 1) {
          d.push(diag("E011", `part:${v}`, beat.line, "error", undefined, "part must be a positive integer"));
        }
      }
      if (k === "on_air" && v !== "true" && v !== "false") {
        d.push(diag("E011", `on_air:${v}`, beat.line, "error", undefined, "on_air must be true or false"));
      }
      if (k === "mode" && v !== "scene" && v !== "montage" && v !== "live") {
        d.push(diag("E011", `mode:${v}`, beat.line, "error", undefined, "mode must be scene, montage, or live"));
      }
      if (k === "veracity" && v !== "true" && v !== "false" && v !== "embellished") {
        d.push(diag("E011", `veracity:${v}`, beat.line, "error", undefined, "veracity must be true, false, or embellished"));
      }
      if (k === "pov" && v !== "true" && v !== "false") {
        d.push(diag("E011", `pov:${v}`, beat.line, "error", undefined, "pov must be true or false"));
      }
      if (k === "gfx") {
        if (beat.directives.on_air === "false" && v !== "none") {
          d.push(diag("E021", `gfx:${v}`, beat.line, "error", undefined, "graphics cannot be active during off-air beats (must be gfx: none)"));
        }
        const matches = v.match(/\^([A-Z0-9_]+)/g);
        if (matches) {
          for (const m of matches) {
            const gName = m.slice(1);
            if (!declaredGraphics.has(gName)) {
              d.push(diag("E019", m, beat.line, "error", suggest(gName, declaredGraphics)));
            } else {
              usedGraphics.add(gName);
            }
          }
        }
      }
    }
    // W003 axis without side
    if (beat.directives.axis && !beat.directives.a_side) {
      d.push(diag("W003", beat.label ?? "(beat)", beat.line, "warning"));
    }
    // W007 axis without blocking annotation (in v0.2+)
    const isMontageOrPOV = beat.directives.mode === "montage" || beat.directives.pov === "true" ||
      ["epistolary_drama", "faux_nature_doc", "impossible_places", "analog_horror"].includes(genre);
    if (isV2 && beat.directives.axis && (!beat.blocking || beat.blocking.length === 0) && !isMontageOrPOV) {
      d.push(diag("W007", beat.label ?? "(beat)", beat.line, "warning"));
    }
    if (beat.blocking) {
      const validPostures = new Set(["standing", "seated", "leaning", "lying", "crouching"]);
      for (const item of beat.blocking) {
        if (!declaredChars.has(item.character)) {
          d.push(diag("E008", item.character, item.line, "error", suggest(item.character, declaredChars)));
        }
        if (!declaredZones.has(item.start_zone)) {
          d.push(diag("E004", `{${item.start_zone}}`, item.line, "error", suggest(item.start_zone, declaredZones)));
        }
        if (item.end_zone && !declaredZones.has(item.end_zone)) {
          d.push(diag("E004", `{${item.end_zone}}`, item.line, "error", suggest(item.end_zone, declaredZones)));
        }
        if (!validPostures.has(item.posture)) {
          d.push(diag("E011", `posture:${item.posture}`, item.line, "error"));
        }
        if (item.pose) {
          const poseCatalog = loadCatalogForLint();
          if (poseCatalog) {
            const poseEntry = poseCatalog.get(item.pose);
            if (!poseEntry) {
              d.push(diag("W012", `pose:${item.pose}`, item.line, "warning", suggest(item.pose, poseCatalog.keys())));
            } else if (!isLintPoseCompatible(poseEntry, item.posture)) {
              d.push(
                diag(
                  "W012",
                  `pose:${item.pose}`,
                  item.line,
                  "warning",
                  undefined,
                  `pose '${item.pose}' (${poseEntry.layer}/${poseEntry.base_posture}) is incompatible with posture '${item.posture}'`,
                ),
              );
            }
          }
        }
        if (item.action?.includes("addressing_lens")) {
          if (genre === "emergency_broadcast" && beat.directives.on_air === "false") {
            d.push(diag("E020", item.action, item.line, "error", undefined, "addressing_lens is only permitted on on-air beats in emergency_broadcast"));
          } else if (genre === "oral_history") {
            d.push(diag("E020", item.action, item.line, "error", undefined, "addressing_lens is forbidden in oral_history (use addressing_interviewer)"));
          }
        }
      }
    }
  }

  // --- warnings W001/W002/W004/W006 ------------------------------------
  for (const name of declaredChars) {
    if (!usedChars.has(name)) d.push(diag("W001", `@${name}`, doc.cast[name].line, "warning"));
    const charFields = doc.cast[name].fields as any;
    const isSuppressedVoice = charFields.presence === "flashback_only" ||
      charFields.presence === "voiceover" ||
      charFields.identity === "species" ||
      charFields.render_fidelity === "below_noise_floor";
    if (!charFields.voice && !isSuppressedVoice) {
      d.push(diag("W004", `@${name}`, doc.cast[name].line, "warning"));
    }
  }
  for (const name of declaredProps) {
    if (!usedProps.has(name)) d.push(diag("W001", `$${name}`, doc.props[name].line, "warning"));
  }
  for (const name of Object.keys(doc.zones)) {
    if (!usedZones.has(name)) d.push(diag("W006", `{${name}}`, doc.zones[name].line, "warning"));
  }
  for (const name of declaredCameras) {
    if (!usedCameras.has(name)) d.push(diag("W001", `%${name}`, doc.cameras[name].line, "warning"));
  }
  for (const [name, entry] of Object.entries(doc.sets)) {
    const walls = entry.fields.walls as Record<string, string> | undefined;
    if (walls) {
      for (const dir of ["north", "south", "east", "west"]) {
        if (!walls[dir]) d.push(diag("W002", `#${name} ${dir}`, entry.line, "warning"));
      }
    }
  }
  for (const beat of doc.beats) {
    for (const dial of beat.dialogue) {
      const matches = dial.text.match(/\$([A-Z][A-Z0-9_]*)/g);
      if (matches) {
        for (const m of matches) {
          d.push(diag("W005", m, dial.line, "warning"));
        }
      }
    }
  }

  // --- E018 Part Directive Integrity & W009 / W010 / W011 -------------
  // Implicit beats (without >> headers) inherit part from surrounding context
  let currentPartContext: string | undefined = undefined;
  for (let i = 0; i < doc.beats.length; i++) {
    const b = doc.beats[i];
    if (b.directives.part !== undefined) {
      currentPartContext = b.directives.part;
    } else if (b.label === undefined) {
      if (currentPartContext !== undefined) {
        b.directives.part = currentPartContext;
      } else if (i + 1 < doc.beats.length && doc.beats[i + 1].directives.part) {
        b.directives.part = doc.beats[i + 1].directives.part;
      }
    }
  }

  const beatsWithPart = doc.beats.filter((b) => b.directives.part !== undefined);
  if (beatsWithPart.length > 0) {
    // Check if some beats are missing part:
    if (beatsWithPart.length < doc.beats.length) {
      for (const beat of doc.beats) {
        if (beat.directives.part === undefined) {
          d.push(diag("E018", beat.label ?? "(beat)", beat.line, "error", undefined, "part directive missing — all beats must declare a part once part tagging is used"));
        }
      }
    }

    // Check sequence contiguity and monotonicity
    let lastPart = 0;
    for (let i = 0; i < beatsWithPart.length; i++) {
      const beat = beatsWithPart[i];
      const pNum = parseInt(beat.directives.part!, 10);
      if (!isNaN(pNum)) {
        if (i === 0 && pNum !== 1) {
          d.push(diag("E018", `part:${pNum}`, beat.line, "error", undefined, `part sequence must start at part 1 (found part ${pNum})`));
        } else if (i > 0) {
          if (pNum < lastPart) {
            d.push(diag("E018", `part:${pNum}`, beat.line, "error", undefined, `part sequence moved backward from part ${lastPart} to part ${pNum}`));
          } else if (pNum > lastPart + 1) {
            d.push(diag("E018", `part:${pNum}`, beat.line, "error", undefined, `part sequence skipped from part ${lastPart} to part ${pNum} (must be contiguous)`));
          }
        }
        lastPart = pNum;
      }
    }
  } else if (isV2) {
    // No part directives in v0.2+ screenplay
    d.push(diag("W009", "screenplay", 1, "warning", undefined, "no part directives declared — act-level Fair Play and pacing audits were skipped"));
  }

  // --- W008 Fair Play Clue Audit & W010 / W011 ------------------------
  let maxPart = 0;
  const partBeats = new Map<number, typeof doc.beats>();
  for (const beat of doc.beats) {
    if (beat.directives.part) {
      const pNum = parseInt(beat.directives.part, 10);
      if (!isNaN(pNum)) {
        if (pNum > maxPart) maxPart = pNum;
        if (!partBeats.has(pNum)) partBeats.set(pNum, []);
        partBeats.get(pNum)!.push(beat);
      }
    }
  }

  if (maxPart >= 2) {
    const earlierBeats = [];
    for (let p = 1; p < maxPart; p++) {
      earlierBeats.push(...(partBeats.get(p) || []));
    }
    const earlierText = earlierBeats.flatMap(b => b.actionBlocks.concat(b.dialogue.map(dial => dial.text))).join(" ");
    const finalPartBeats = partBeats.get(maxPart) || [];
    const finalPartText = finalPartBeats.flatMap(b => b.actionBlocks.concat(b.dialogue.map(dial => dial.text))).join(" ");

    // Target specifically props flagged as solving_clue / hero / clue / object_of_week / exhibit / persists
    const heroProps = Object.entries(doc.props).filter(([_, entry]) => {
      const f = entry as any;
      return f.role === "solving_clue" || f.role === "hero" || f.role === "clue" || f.role === "object_of_week" || f.role === "exhibit" || f.hero === true || f.clue === true || f.persists === true || f.series_persists === true;
    }).map(([name]) => name);

    const propsToAudit = heroProps.length > 0 ? heroProps : Array.from(declaredProps);

    for (const propName of propsToAudit) {
      if (finalPartText.includes(`$${propName}`) && !earlierText.includes(`$${propName}`)) {
        d.push(diag("W008", `$${propName}`, doc.props[propName].line, "warning", undefined, `clue/hero prop is introduced only in part ${maxPart} without earlier setup`));
      }
    }

    // --- W010 Dialogue Word Count Budget per Part ----------------------
    for (const [pNum, beats] of partBeats.entries()) {
      let dialogueWordCount = 0;
      for (const beat of beats) {
        for (const dial of beat.dialogue) {
          const words = dial.text.trim().split(/\s+/).filter(Boolean);
          dialogueWordCount += words.length;
        }
      }
      const budget = (pNum === maxPart && maxPart >= 4) ? 100 : 140;
      if (dialogueWordCount > budget) {
        const firstBeat = beats[0];
        d.push(diag("W010", `part:${pNum}`, firstBeat?.line || 1, "warning", undefined, `part ${pNum} dialogue word count (${dialogueWordCount} words) exceeds recommended ${budget}-word micro-video budget`));
      }
    }
  }

  // --- W011 Emergency Broadcast Dual-Mode Audit ----------------------
  if (genre === "emergency_broadcast") {
    for (const [pNum, beats] of partBeats.entries()) {
      if (beats.length >= 2) {
        const hasOnAir = beats.some((b) => b.directives.on_air === "true");
        const hasOffAir = beats.some((b) => b.directives.on_air === "false");
        if (!hasOnAir || !hasOffAir) {
          const firstBeat = beats[0];
          d.push(diag("W011", `part:${pNum}`, firstBeat?.line || 1, "warning", undefined, `emergency broadcast part ${pNum} should contain both on-air and off-air beats`));
        }
      }
    }
  }

  return makeResult(d);
}

// --- helpers ---------------------------------------------------------------

function parseTimestampSeconds(ts: string): number | null {
  const parts = ts.split(":").map(Number);
  if (parts.some(isNaN)) return null;
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  return null;
}

function validateEntity(
  kind: string,
  entity: string,
  fields: Record<string, unknown>,
  line: number,
  schema: { safeParse: (v: unknown) => any },
  out: LintDiagnostic[]
): void {
  // Check required fields
  const reqs = REQUIRED_FIELDS[kind] || [];
  let missingRequired = false;
  for (const req of reqs) {
    if (kind === "character" && req === "dna" && (fields.presence === "voice_only" || fields.presence === "voiceover")) {
      continue;
    }
    if (fields[req] === undefined || fields[req] === "") {
      out.push(diag("E005", `${entity} ${req}`, line, "error"));
      missingRequired = true;
    }
  }

  const res = schema.safeParse(fields);
  if (res.success) return;
  processZodErrors(kind, entity, fields, line, res.error as ZodError, out, missingRequired);
}

function processZodErrors(
  kind: string,
  entity: string,
  fields: Record<string, unknown>,
  line: number,
  err: ZodError,
  out: LintDiagnostic[],
  missingRequired?: boolean
): void {
  for (const issue of err.issues) {
    const field = issue.path.join(".") || "(root)";
    if (issue.code === "unrecognized_keys") {
      const keys = (issue as any).keys as string[];
      for (const k of keys) out.push(diag("E009", `${entity} ${k}`, line, "error"));
    } else if (
      REQUIRED_FIELDS[kind]?.includes(field) &&
      (fields[field] === undefined || fields[field] === "")
    ) {
      if (!missingRequired) {
        out.push(diag("E005", `${entity} ${field}`, line, "error"));
      }
    } else {
      out.push(diag("E011", `${entity} ${field}`, line, "error", undefined, issue.message));
    }
  }
}

function suggest(name: string, pool: Set<string>): string | undefined {
  return nearest(name, [...pool]);
}

function diag(
  code: string,
  entity: string,
  line: number,
  severity: "error" | "warning",
  suggestion?: string,
  extra?: string
): LintDiagnostic {
  return {
    code,
    severity,
    entity,
    line,
    message: extra ? `${ERROR_MESSAGES[code] ?? code}: ${extra}` : ERROR_MESSAGES[code] ?? code,
    suggestion,
  };
}

