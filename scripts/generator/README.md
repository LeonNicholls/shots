# scripts/generator — Screenplay Linter & Compiler (v0.2)

Strict linter and compiler for Noosphere Screenplay Syntax (`.nss.md`) source. Resolves every
`@character`, `$prop`, `#set`, and `{zone}` against an explicit declaration
block and blocks render until the script is fully defined.

### Documentation

- [screenplay_v0.2_spec.md](file:///home/leon/Downloads/shots/scripts/generator/screenplay_v0.2_spec.md) — NSS v0.2 Grammar Specification.
- [screenplay_v0.2_schema.md](file:///home/leon/Downloads/shots/scripts/generator/screenplay_v0.2_schema.md) — NSS v0.2 Declaration Field Schema.

## Install

The linter uses deps already in the project: `zod`, `commander`, `tsx`,
`vitest`. Nothing new to install.

## Run

```bash
# lint (render mode — stubs block)
tsx scripts/generator/cli.ts lint path/to/script.nss.md --registry scripts/generator/registry.example.json

# draft mode — `?` stubs pass so half-written scripts still rough out
tsx scripts/generator/cli.ts lint path/to/script.nss.md --draft

# compile Project Overlord 3D set specification (includes set description, walls, action zones, hero props with prompts, lighting, compatible archetypes)
tsx scripts/generator/cli.ts compile-set-spec path/to/script.nss.md -o set_spec.json

# generate 3D set in Project Overlord directly using set_spec.json
./blender/sets/generator/.venv/bin/python blender/sets/generator/main.py \
  --set-spec set_spec.json \
  --auto-complete
```

Exit code is `0` when render-ready, `1` when blocked — wire it into CI or a
pre-render gate.

## Test

```bash
npx vitest run scripts/generator/__tests__/   # 43 test cases
```

The suite mutates golden fixtures per error code (see
`__tests__/linter.test.ts` and `__tests__/compile.test.ts`) and asserts the exact error-code set, line number,
and render_ready flag.

## Files

| File         | Role                                                                                                       |
| ------------ | ---------------------------------------------------------------------------------------------------------- |
| `schema.ts`  | Zod field schema — the single source of truth (`.strict()` enforces closed-world).                         |
| `parser.ts`  | Splits source into title page / declaration block / body; extracts sigil refs and beats with line numbers. |
| `linter.ts`  | Runs E001–E011 + W001–W007 against the parsed doc.                                                         |
| `errors.ts`  | Diagnostic types, codes, Levenshtein did-you-mean.                                                         |
| `compile.ts` | Compiles AST to `metadata.json` and `set_spec.json`.                                                       |
| `cli.ts`     | Commander CLI.                                                                                             |
| `__tests__/` | Vitest suite + golden fixtures.                                                                            |

## Error codes

E001 undefined-character · E002 undefined-prop · E003 undefined-set ·
E004 undefined-zone · E005 missing-required-field · E006 duplicate-definition ·
E007 unresolved-stub · E008 axis-actor-undefined · E009 unknown-field ·
E010 unknown-set-id · E011 invalid-value.
W001 unused-entity · W002 incomplete-walls · W003 axis-without-side ·
W004 missing-voice · W005 prop-in-dialogue · W006 unused-zone · W007 axis-without-blocking.

## Registry injection

`E010` validates `set_id` against your standing-set registry. The CLI loads it
from `--registry <file>` (shape: `{ "standing_sets": string[] }`). In code,
pass `lintSource(src, { registry: Object.keys(STANDING_SET_BUILDERS) })` to wire
the live registry. Tests inject a stub so they don't import the Blender stack.

## Next integration step

The linter only _validates_. The compiler that turns a valid `.nss.md` into your
existing `store_metadata.json` shape reuses `parse()` from `parser.ts` — the
ParsedDoc already holds cast/props/sets/beats. That's the next module:
`compile.ts`, parse → emit metadata, with a round-trip test asserting the store
script reproduces the original `store_metadata.json`.

## Compile (authored layer → metadata.json)

```bash
# lint, then emit metadata to stdout
tsx scripts/generator/cli.ts compile script.nss.md --registry registry.example.json

# write to a file
tsx scripts/generator/cli.ts compile script.nss.md -o store_metadata.json
```

`compile.ts` emits **only the authored layer** — `characters`, `locations`,
`props` — matching `store_metadata.json` exactly (verified by a byte-for-byte
round-trip test against the real file). It deliberately does **not** emit the
derived layer (`scene_bible`, `relational_blocking`, `position_m`, wall geometry,
`reference_path`, shot lists). Those are produced downstream by the
content-parser / archetype matcher from blocking _intent_ (axis, zones) plus the
standing-set registry. The screenplay says "LEO faces SARAH on the east axis";
the compiler downstream decides LEO stands at `[5, 8, 0]`.

`compile()` runs the strict lint gate first and throws `CompileError` if the
script isn't render-ready — a malformed script can never silently produce
partial metadata.

Wire it in by replacing the LLM metadata-inference step:

```ts
import { compileSource } from "./scripts/generator/compile";
const metadata = compileSource(nssSource, {
  registry: Object.keys(STANDING_SET_BUILDERS),
});
// deterministic — no inference, no drift
```

Source: https://claude.ai/chat/9733b8a1-8c39-48d4-910f-c345b028e919
