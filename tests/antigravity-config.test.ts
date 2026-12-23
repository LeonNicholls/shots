import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const REPO_ROOT = path.resolve(__dirname, "..");
const AGENTS_DIR = path.join(REPO_ROOT, ".agents");
const RULES_DIR = path.join(AGENTS_DIR, "rules");
const SKILLS_DIR = path.join(AGENTS_DIR, "skills");
const HOOKS_JSON = path.join(AGENTS_DIR, "hooks.json");

function parseFrontmatter(markdown: string): Record<string, string> {
  const match = markdown.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!match) {
    return {};
  }
  const fields: Record<string, string> = {};
  for (const line of match[1].split(/\r?\n/)) {
    const kv = line.match(/^([a-zA-Z0-9_-]+):\s*(.*)$/);
    if (kv) {
      fields[kv[1]] = kv[2].trim();
    }
  }
  return fields;
}

function runHook(scriptRelPath: string, payload: unknown): Record<string, unknown> {
  const scriptPath = path.join(AGENTS_DIR, scriptRelPath);
  const stdout = execFileSync("python3", [scriptPath], {
    cwd: AGENTS_DIR,
    input: JSON.stringify(payload),
    encoding: "utf-8",
  });
  return JSON.parse(stdout);
}

describe("Antigravity workspace configuration", () => {
  it("keeps root GEMINI.md well under the 24,000-byte per-file cap with no @ includes", () => {
    const geminiPath = path.join(REPO_ROOT, "GEMINI.md");
    const content = fs.readFileSync(geminiPath, "utf-8");
    const byteLength = Buffer.byteLength(content, "utf-8");
    expect(byteLength).toBeLessThan(15_000);
    expect(content).not.toMatch(/@[^\s]+\([^)]+\)/);
    expect(content).not.toMatch(/@\.agents\/rules\//);
  });

  it("keeps all .agents/rules/*.md files 1 level deep, under 24,000 bytes, with valid frontmatter", () => {
    const entries = fs.readdirSync(RULES_DIR, { withFileTypes: true });
    const ruleFiles = entries.filter((e) => e.isFile() && e.name.endsWith(".md")).map((e) => e.name);
    const subdirs = entries.filter((e) => e.isDirectory());

    expect(subdirs).toEqual([]);
    expect(ruleFiles.length).toBeGreaterThanOrEqual(9);

    const validTriggers = new Set(["always_on", "model_decision", "glob", "manual"]);
    for (const file of ruleFiles) {
      const fullPath = path.join(RULES_DIR, file);
      const content = fs.readFileSync(fullPath, "utf-8");
      expect(Buffer.byteLength(content, "utf-8"), file).toBeLessThan(24_000);

      const fm = parseFrontmatter(content);
      expect(validTriggers.has(fm.trigger), `${file} trigger=${fm.trigger}`).toBe(true);
      if (fm.trigger === "glob") {
        expect(fm.globs, `${file} missing globs`).toBeTruthy();
      }
      if (fm.trigger === "model_decision") {
        expect(fm.description, `${file} missing description`).toBeTruthy();
      }
    }
  });

  it("consolidates only the 4 Shots-specific skills under .agents/skills and removes legacy .agent/.gemini", () => {
    expect(fs.existsSync(path.join(REPO_ROOT, ".agent"))).toBe(false);
    expect(fs.existsSync(path.join(REPO_ROOT, ".gemini", "settings.json"))).toBe(false);

    const skillDirs = fs
      .readdirSync(SKILLS_DIR, { withFileTypes: true })
      .filter((e) => e.isDirectory())
      .map((e) => e.name)
      .sort();

    expect(skillDirs).toEqual([
      "director-lookdev-and-repair",
      "director-producer",
      "director-stage-and-coverage",
      "shots-debugging",
    ]);

    for (const skill of skillDirs) {
      const skillMd = path.join(SKILLS_DIR, skill, "SKILL.md");
      expect(fs.existsSync(skillMd), skillMd).toBe(true);
      const fm = parseFrontmatter(fs.readFileSync(skillMd, "utf-8"));
      expect(fm.name, `${skill} name`).toBe(skill);
      expect(fm.description, `${skill} description`).toBeTruthy();
    }
  });

  it("defines valid .agents/hooks.json with existing hook scripts", () => {
    const raw = fs.readFileSync(HOOKS_JSON, "utf-8");
    const parsed = JSON.parse(raw) as Record<
      string,
      Record<string, Array<{ hooks?: Array<{ command?: string }> }>>
    >;

    const commands: string[] = [];
    for (const hookSpec of Object.values(parsed)) {
      for (const groups of Object.values(hookSpec)) {
        if (!Array.isArray(groups)) continue;
        for (const group of groups) {
          for (const h of group.hooks ?? []) {
            if (h.command) commands.push(h.command);
          }
        }
      }
    }

    expect(commands.length).toBeGreaterThanOrEqual(2);
    for (const cmd of commands) {
      const match = cmd.match(/\.\/(hooks\/[^\s"']+)/);
      expect(match, cmd).toBeTruthy();
      expect(fs.existsSync(path.join(AGENTS_DIR, match![1])), match![1]).toBe(true);
    }
  });

  describe("cost_and_safety_guard.py PreToolUse hook", () => {
    const runGuard = (commandLine: string, bypassSandbox?: boolean) =>
      runHook("hooks/cost_and_safety_guard.py", {
        hookEventName: "PreToolUse",
        toolCall: {
          id: "t1",
          name: "run_command",
          args: {
            CommandLine: commandLine,
            ...(bypassSandbox !== undefined ? { BypassSandbox: bypassSandbox } : {}),
          },
        },
      });

    it.each([
      "npx tsx src/cli.ts director style --movie-id m1 --json",
      "npx tsx src/cli.ts director motion --movie-id m1 --json",
      "npx tsx src/cli.ts generate -i scripts/demo.txt",
      "cp /tmp/test.blend blender/sets/warehouse.blend",
      "rm output/m1/director/base_scene.blend",
      "git reset --hard HEAD~1",
      "git push origin main --force",
      "rm -rf ./output",
      'python3 -m scripts.feature_writer.cli run /tmp/proj --premise "test"',
      "python3 scripts/feature_writer/cli.py pitch /tmp/slate --preset cine-mas",
      "python3 scripts/feature_writer/cli.py revise /tmp/proj --provider ollama-cloud",
      "python3 blender/sets/generator/batch_runner.py --all",
      "python3 blender/sets/generator/batch_runner.py --sets bar_lounge",
      "python3 blender/sets/generator/main.py --set-spec specs/bar.json",
      "python3 blender/sets/generator/finalize.py --re-finalize bar_lounge",
    ])("requires confirmation (force_ask) for risky command: %s", (cmd) => {
      const res = runGuard(cmd);
      expect(res.decision).toBe("force_ask");
      expect(typeof res.reason).toBe("string");

      const unsandboxedRes = runGuard(cmd, true);
      expect(unsandboxedRes.decision).toBe("force_ask");
    });

    it.each([
      "npx tsx src/cli.ts director style --movie-id m1 --shot shot_001 --json",
      "npx tsx src/cli.ts director motion --movie-id m1 --mode storyboard --json",
      "npx tsx src/cli.ts director style --movie-id m1 --estimate",
      "npx tsx src/cli.ts director status --movie-id m1 --json",
      "npm test",
      "npx vitest run tests/director-workflow.test.ts",
      "python3 -m scripts.feature_writer.cli run /tmp/proj --mock",
      "python3 scripts/feature_writer/cli.py revise /tmp/proj --dry-run",
      "python3 scripts/feature_writer/cli.py draft /tmp/proj --provider ollama",
      "python3 scripts/feature_writer/cli.py status /tmp/proj",
      "python3 -m pytest scripts/feature_writer/tests/",
      "python3 blender/sets/generator/batch_runner.py --all --dry-run",
      "python3 blender/sets/generator/batch_runner.py --tier golden --eval-dir /tmp/eval --provider ollama",
      "python3 blender/sets/generator/main.py --set-spec specs/bar.json --output-dir /tmp/out",
      "python3 blender/sets/generator/finalize.py --re-finalize bar_lounge --dry-run",
      "python3 blender/sets/generator/finalize.py --re-finalize bar_lounge --sets-dir /tmp/test_sets",
    ])("returns allow when sandboxed and ask when BypassSandbox=true for safe/scoped command: %s", (cmd) => {
      expect(runGuard(cmd)).toEqual({ decision: "allow" });
      expect(runGuard(cmd, false)).toEqual({ decision: "allow" });
      expect(runGuard(cmd, true)).toEqual({ decision: "ask" });
    });

    it("falls back to ask on empty or malformed stdin", () => {
      const scriptPath = path.join(AGENTS_DIR, "hooks/cost_and_safety_guard.py");
      const emptyOut = execFileSync("python3", [scriptPath], {
        cwd: AGENTS_DIR,
        input: "",
        encoding: "utf-8",
      });
      expect(JSON.parse(emptyOut)).toEqual({ decision: "ask" });

      const badOut = execFileSync("python3", [scriptPath], {
        cwd: AGENTS_DIR,
        input: "{not-json",
        encoding: "utf-8",
      });
      expect(JSON.parse(badOut)).toEqual({ decision: "ask" });
    });
  });

  describe("blender_post_edit_check.py PostToolUse hook", () => {
    const runBlenderCheck = (payload: Record<string, unknown>) =>
      runHook("hooks/blender_post_edit_check.py", payload);

    it("returns {} for non-blender files", () => {
      const res = runBlenderCheck({
        hookEventName: "PostToolUse",
        toolCall: {
          id: "t1",
          name: "edit_file",
          args: { Path: path.join(REPO_ROOT, "src/cli.ts") },
        },
      });
      expect(res).toEqual({});
    });

    it("returns {} for valid blender python files", () => {
      const res = runBlenderCheck({
        hookEventName: "PostToolUse",
        toolCall: {
          id: "t2",
          name: "edit_file",
          args: { Path: path.join(REPO_ROOT, "blender/doctor.py") },
        },
      });
      expect(res).toEqual({});
    });

    it("returns {} when the edit tool itself reported an error", () => {
      const res = runBlenderCheck({
        hookEventName: "PostToolUse",
        error: "edit failed",
        toolCall: {
          id: "t3",
          name: "edit_file",
          args: { Path: path.join(REPO_ROOT, "blender/doctor.py") },
        },
      });
      expect(res).toEqual({});
    });
  });
});
