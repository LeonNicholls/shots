#!/usr/bin/env tsx
/**
 * cli.ts — lint an .nss.md file from the command line.
 *
 *   tsx scripts/generator/cli.ts lint path/to/script.nss.md
 *   tsx scripts/generator/cli.ts lint script.nss.md --draft
 *   tsx scripts/generator/cli.ts lint script.nss.md --registry sets.json
 *   tsx scripts/generator/cli.ts lint script.nss.md --json
 */
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, basename, extname, join } from "node:path";
import { Command } from "commander";
import { lintSource } from "./linter";
import { compileSource, compileSetSpecSource, mergeCompiledSetSpecs, CompileError } from "./compile";

const program = new Command();

program
  .name("nss-lint")
  .description("Linter for Screenplay v0.1/v0.2 (.nss.md)")
  .version("0.2.0");

program
  .command("lint")
  .argument("<file>", "path to .nss.md source")
  .option("--draft", "draft mode: stubs (?) pass instead of blocking", false)
  .option("--registry <file>", "JSON file with { standing_sets: string[] }")
  .option("--json", "emit { render_ready, diagnostics } as JSON instead of text", false)
  .action((file: string, opts: { draft: boolean; registry?: string; json: boolean }) => {
    const src = readFileSync(file, "utf8");
    let registry: string[] = [];
    if (opts.registry) {
      const raw = JSON.parse(readFileSync(opts.registry, "utf8"));
      registry = raw.standing_sets ?? [];
    }
    const result = lintSource(src, {
      mode: opts.draft ? "draft" : "render",
      registry,
    });

    if (opts.json) {
      process.stdout.write(
        JSON.stringify({ render_ready: result.render_ready, diagnostics: result.diagnostics }) + "\n"
      );
      process.exit(result.render_ready ? 0 : 1);
    }

    for (const diag of result.diagnostics) {
      const tag = diag.severity === "error" ? "✗" : "⚠";
      const sug = diag.suggestion ? `  (did you mean ${diag.suggestion}?)` : "";
      process.stdout.write(
        `${tag} ${diag.code} ${file}:${diag.line}  ${diag.entity} — ${diag.message}${sug}\n`
      );
    }

    if (result.render_ready) {
      process.stdout.write(
        `\n✓ render-ready (${result.warnings.length} warning(s))\n`
      );
      process.exit(0);
    } else {
      process.stdout.write(
        `\n✗ blocked: ${result.errors.length} error(s), ${result.warnings.length} warning(s)\n`
      );
      process.exit(1);
    }
  });

program
  .command("compile")
  .description("lint then emit metadata.json (authored layer only)")
  .argument("<file>", "path to .nss.md source")
  .option("--registry <file>", "JSON file with { standing_sets: string[] }")
  .option("-o, --out <file>", "write metadata JSON here instead of stdout")
  .action((file: string, opts: { registry?: string; out?: string }) => {
    const src = readFileSync(file, "utf8");
    let registry: string[] = [];
    if (opts.registry) {
      registry = JSON.parse(readFileSync(opts.registry, "utf8")).standing_sets ?? [];
    }
    try {
      const meta = compileSource(src, { registry });
      const json = JSON.stringify(meta, null, 2);
      if (opts.out) {
        writeFileSync(opts.out, json);
        process.stdout.write(`✓ wrote ${opts.out}\n`);
      } else {
        process.stdout.write(json + "\n");
      }
    } catch (e) {
      if (e instanceof CompileError) {
        process.stderr.write(`✗ ${e.message}\n`);
        process.exit(1);
      }
      throw e;
    }
  });

program
  .command("compile-set-spec")
  .description("lint then emit set_spec.json for Project Overlord set generator")
  .argument("<files...>", "path(s) to .nss.md source file(s)")
  .option("--registry <file>", "JSON file with { standing_sets: string[] }")
  .option("--set <id>", "target set (#SET_NAME or set_id) when compiling a multi-set screenplay")
  .option("--canonical-set-id", "keep canonical standing-set ID instead of scoping set_id to #SET_NAME", false)
  .option("-o, --out <file>", "write set spec JSON here instead of stdout")
  .action((files: string[], opts: { registry?: string; set?: string; canonicalSetId?: boolean; out?: string }) => {
    let registry: string[] = [];
    if (opts.registry) {
      registry = JSON.parse(readFileSync(opts.registry, "utf8")).standing_sets ?? [];
    }
    try {
      const compiledList = files.map((file) => {
        const src = readFileSync(file, "utf8");
        return compileSetSpecSource(src, {
          registry,
          set: opts.set,
          canonicalSetId: Boolean(opts.canonicalSetId),
        });
      });
      const spec = compiledList.length === 1 ? compiledList[0] : mergeCompiledSetSpecs(compiledList);
      const json = JSON.stringify(spec, null, 2);
      if (opts.out) {
        writeFileSync(opts.out, json);
        process.stdout.write(`✓ wrote ${opts.out}\n`);
        if (spec.sets && spec.sets.length > 1) {
          const outDir = dirname(opts.out);
          const ext = extname(opts.out) || ".json";
          const base = basename(opts.out, ext);
          const setIds = spec.sets.map((s) => s.set_id);
          process.stdout.write(
            `\n📦 Multiple sets detected (${spec.sets.length} sets): ${setIds.join(", ")}\n`
          );
          for (const s of spec.sets) {
            const perSetPath = join(outDir, `${base}_${s.set_id}${ext}`);
            writeFileSync(perSetPath, JSON.stringify(s, null, 2));
            process.stdout.write(
              `   • ${s.set_id}${s.slug ? ` (${s.slug})` : ""} -> ${perSetPath}\n`
            );
          }
          process.stdout.write(
            `\n👉 Next step (generate all ${spec.sets.length} Blender sets: ${setIds.join(", ")}):\n` +
              `   ./blender/sets/generator/.venv/bin/python blender/sets/generator/main.py --set-spec ${opts.out} --generate-reference --auto-complete\n` +
              `   (Or generate a single set with: --set-id <set_id>)\n`
          );
        } else {
          process.stdout.write(`   • Set ID: ${spec.set_id}\n`);
        }
      } else {
        process.stdout.write(json + "\n");
        if (spec.sets && spec.sets.length > 1) {
          const setIds = spec.sets.map((s) => s.set_id);
          process.stderr.write(
            `\n📦 Multiple sets detected (${spec.sets.length} sets): ${setIds.join(", ")}\n`
          );
        }
      }
    } catch (e) {
      if (e instanceof CompileError) {
        process.stderr.write(`✗ ${e.message}\n`);
        process.exit(1);
      }
      throw e;
    }
  });

program.parse();
