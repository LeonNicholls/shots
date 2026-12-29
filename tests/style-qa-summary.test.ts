import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  buildStyleRetryCommand,
  collectStyleQaSummary,
  formatStyleQaSummaryLines,
} from "../src/pipeline/director/style-stage";

describe("style QA summary & recommended retry command", () => {
  it("collects passed, flagged (start/end), and skipped counts and builds a deduplicated retry command", () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "shots_style_qa_"));
    try {
      const mkShot = (
        id: string,
        qa?: { frame?: "start" | "mid" | "end"; data: Record<string, unknown> }[],
        styled = true,
      ) => {
        const sDir = path.join(tmpDir, "shots", id);
        fs.mkdirSync(sDir, { recursive: true });
        if (styled) {
          fs.writeFileSync(path.join(sDir, "styled_base.png"), "png");
        }
        for (const item of qa || []) {
          const turnsName =
            item.frame === "mid"
              ? "turns_mid"
              : item.frame === "end"
                ? "turns_end"
                : "turns";
          const turnsDir = path.join(sDir, turnsName);
          fs.mkdirSync(turnsDir, { recursive: true });
          fs.writeFileSync(
            path.join(turnsDir, "qa_report.json"),
            JSON.stringify(item.data),
          );
          if (item.frame === "end") {
            fs.writeFileSync(path.join(sDir, "styled_end.png"), "png");
          }
        }
      };

      mkShot("shot_001", [{ data: { passed: true, score: 92, defects: [] } }]);
      mkShot("shot_002", undefined); // pure insert or exact cache reuse
      mkShot("shot_003", [
        {
          frame: "start",
          data: {
            passed: false,
            score: 56,
            defects: ["Framing slightly wider than previs MCU."],
            warnings: ["Undershirt darkened."],
            repairPromptDelta: "Tighten crop.",
          },
        },
        {
          frame: "end",
          data: {
            passed: false,
            score: 60,
            defects: ["Lighting flatter than prior shot."],
          },
        },
      ]);

      const sequence = {
        movie_id: "ep_test",
        metadata: { title: "T", global_style: "Cinematic" },
        characters: [],
        locations: [],
        props: [],
        scenes: [
          {
            scene_id: "scene_01",
            location_id: "loc",
            shots: [
              { shot_id: "shot_001", shot_type: "MCU", visual_details: "", target_duration_seconds: 2 },
              { shot_id: "shot_002", shot_type: "INSERT", visual_details: "", target_duration_seconds: 2 },
              { shot_id: "shot_003", shot_type: "MCU", visual_details: "", target_duration_seconds: 3 },
            ],
          },
        ],
      } as any;

      const manifest = {
        movie_id: "ep_test",
        scene_id: "scene_01",
        blend_file: "test.blend",
        render_engine: "CYCLES",
        resolution: [1920, 1080],
        shots: [
          { shot_id: "shot_001", marker_name: "shot_001", marker_frame: 1, camera_name: "C1", beauty_path: "a", depth_path: "b", metadata_path: "c", styled_path: "shots/shot_001/styled_base.png" },
          { shot_id: "shot_002", marker_name: "shot_002", marker_frame: 10, camera_name: "C2", beauty_path: "a", depth_path: "b", metadata_path: "c", styled_path: "shots/shot_002/styled_base.png" },
          { shot_id: "shot_003", marker_name: "shot_003", marker_frame: 20, camera_name: "C3", beauty_path: "a", depth_path: "b", metadata_path: "c", styled_path: "shots/shot_003/styled_base.png", styled_end_path: "shots/shot_003/styled_end.png" },
        ],
      } as any;

      const summary = collectStyleQaSummary(tmpDir, sequence, manifest, {
        imageModel: "qwen-image-2.1",
        resolution: "1K",
        stylePasses: 2,
      });

      expect(summary.total_shots).toBe(3);
      expect(summary.styled_shots).toBe(3);
      expect(summary.qa_passed).toBe(1);
      expect(summary.qa_failed).toBe(2);
      expect(summary.qa_skipped).toBe(1);
      expect(summary.flagged_shots).toHaveLength(2);
      expect(summary.flagged_shots[0].shot_id).toBe("shot_003");
      expect(summary.flagged_shots[0].frame).toBe("start");
      expect(summary.flagged_shots[1].frame).toBe("end");
      expect(summary.recommended_retry_command).toBe(
        "npx tsx src/cli.ts director style --movie-id ep_test --skip-assets --skip-location-ref --image-model qwen-image-2.1 --resolution 1K --style-passes 2 --force-render --shots shot_003",
      );

      const lines = formatStyleQaSummaryLines(
        summary,
        "ep_test",
        path.join(tmpDir, "render_preview.html"),
      );
      const text = lines.join("\n");
      expect(text).toContain("1/3 QA-evaluated frame(s) passed, 2 flagged");
      expect(text).toContain("shot_003 [start] (score=56): Framing slightly wider than previs MCU.");
      expect(text).toContain(summary.recommended_retry_command!);
    } finally {
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it("points to director motion when all QA-evaluated frames pass", () => {
    const cmd = buildStyleRetryCommand({
      movieId: "ep_ok",
      shotIds: ["shot_009", "shot_009", "shot_012"],
      resolution: "1K",
      outputDir: "./custom_out",
      imageModel: "nano-banana-3",
    });
    expect(cmd).toBe(
      "npx tsx src/cli.ts director style --movie-id ep_ok --skip-assets --skip-location-ref -o ./custom_out --resolution 1K --force-render --shots shot_009,shot_012",
    );

    const lines = formatStyleQaSummaryLines(
      {
        total_shots: 2,
        styled_shots: 2,
        qa_passed: 2,
        qa_failed: 0,
        qa_skipped: 0,
        flagged_shots: [],
        recommended_retry_command: null,
      },
      "ep_ok",
      "output/ep_ok/director/render_preview.html",
    );
    expect(lines.join("\n")).toContain("director motion --movie-id ep_ok");
  });

  it("detects the 4 QA-flagged shots on quiet_title_ep01 if present on disk", () => {
    const outDir = path.join("output", "quiet_title_ep01", "director");
    const seqPath = path.join(outDir, "director_sequence.json");
    const manPath = path.join(outDir, "render_manifest.json");
    if (!fs.existsSync(seqPath) || !fs.existsSync(manPath)) return;

    const seq = JSON.parse(fs.readFileSync(seqPath, "utf-8"));
    const man = JSON.parse(fs.readFileSync(manPath, "utf-8"));
    const summary = collectStyleQaSummary(outDir, seq, man, {
      resolution: "1K",
    });

    expect(summary.flagged_shots.map((f) => f.shot_id)).toEqual([
      "shot_067",
      "shot_091",
      "shot_094",
      "shot_129",
    ]);
    expect(summary.recommended_retry_command).toBe(
      "npx tsx src/cli.ts director style --movie-id quiet_title_ep01 --skip-assets --skip-location-ref --resolution 1K --force-render --shots shot_067,shot_091,shot_094,shot_129",
    );
  });
});
