"""Unit tests for scripts/director_agent (zero live LLM calls)."""

import http.server
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, patch

_AGENT_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _AGENT_DIR.parents[1]
if str(_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(_AGENT_DIR))

from tools import (  # noqa: E402
    ALLOWED_DIRECTOR_STAGES,
    create_director_tools,
    validate_extra_flags,
    validate_stage_name,
)

try:
    from google.antigravity import LocalAgentConfig, LocalOpenAIAgentConfig  # noqa: E402
    from agent_config import (  # noqa: E402
        OllamaCloudAuthProxy,
        create_director_agent_config,
        load_director_skill_instructions,
        log_director_agent_usage,
        parse_model_spec,
        resolve_ollama_endpoint,
        strip_yaml_frontmatter,
    )
    HAS_AGY = True
except ImportError:
    HAS_AGY = False


class TestDirectorAgentTools(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.out_dir = Path(self.tmp_dir.name) / "output"
        self.movie_id = "test_movie"
        self.director_dir = self.out_dir / self.movie_id / "director"
        self.director_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_stage_allowlist_and_flag_validation(self):
        for stage in ALLOWED_DIRECTOR_STAGES:
            self.assertEqual(validate_stage_name(stage), stage)
        with self.assertRaises(ValueError):
            validate_stage_name("rm -rf /")
        with self.assertRaises(ValueError):
            validate_extra_flags(["--shot", "shot_001;rm -rf /"])
        self.assertEqual(validate_extra_flags(["--skip-assets", "--force"]), ["--skip-assets", "--force"])

    def test_dry_run_returns_commands_without_subprocess(self):
        tools = {
            fn.__name__: fn
            for fn in create_director_tools(
                movie_id=self.movie_id,
                output_dir=str(self.out_dir),
                workspace_dir=_REPO_ROOT,
                dry_run=True,
            )
        }
        patch_res = json.loads(tools["director_patch_shot"]("shot_001", shot_type="CU", lens_mm=85))
        self.assertTrue(patch_res["dry_run"])
        self.assertIn("patch-shot", patch_res["command"])
        self.assertIn("--lens-mm", patch_res["command"])

        adj_res = json.loads(tools["director_adjust_camera"]("shot_001", offset_local="0.1,0,0.2", aim_actor="LIEUTENANT"))
        self.assertTrue(adj_res["dry_run"])
        self.assertIn("adjust-camera", adj_res["command"])
        self.assertIn("--re-render", adj_res["command"])

        stage_res = json.loads(tools["director_run_stage"]("style", shot_ids="shot_001", extra_flags=["--skip-assets"]))
        self.assertTrue(stage_res["dry_run"])
        self.assertIn("style", stage_res["command"])
        self.assertIn("--skip-assets", stage_res["command"])

    def test_read_shot_artifact_json_blocks_traversal(self):
        tools = {
            fn.__name__: fn
            for fn in create_director_tools(
                movie_id=self.movie_id,
                output_dir=str(self.out_dir),
                workspace_dir=_REPO_ROOT,
                dry_run=False,
            )
        }
        qa_dir = self.director_dir / "shots" / "shot_001" / "turns"
        qa_dir.mkdir(parents=True, exist_ok=True)
        (qa_dir / "qa_report.json").write_text(json.dumps({"passed": True}), encoding="utf-8")

        loaded = json.loads(tools["read_shot_artifact_json"]("shots/shot_001/turns/qa_report.json"))
        self.assertTrue(loaded["passed"])

        with self.assertRaises(ValueError):
            tools["read_shot_artifact_json"]("../../../../etc/passwd")
        with self.assertRaises(ValueError):
            tools["read_shot_artifact_json"]("/etc/passwd")

    def test_tools_forward_provider_flag_on_llm_stages_only(self):
        tools = {
            fn.__name__: fn
            for fn in create_director_tools(
                movie_id=self.movie_id,
                output_dir=str(self.out_dir),
                workspace_dir=_REPO_ROOT,
                dry_run=True,
                provider="ollama-cloud",
            )
        }
        style_res = json.loads(tools["director_run_stage"]("style", shot_ids="shot_001"))
        self.assertIn("--provider", style_res["command"])
        self.assertIn("ollama-cloud", style_res["command"])

        render_res = json.loads(tools["director_run_stage"]("render", shot_ids="shot_001"))
        self.assertNotIn("--provider", render_res["command"])

    @patch("tools.subprocess.run")
    def test_director_status_parses_json_stdout(self, mock_run):
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = json.dumps({"ok": True, "command": "status", "movie_id": self.movie_id, "data": {"summary": {"total_shots": 2}}})
        mock_proc.stderr = ""
        mock_run.return_value = mock_proc

        tools = {
            fn.__name__: fn
            for fn in create_director_tools(
                movie_id=self.movie_id,
                output_dir=str(self.out_dir),
                workspace_dir=_REPO_ROOT,
                dry_run=False,
            )
        }
        res = json.loads(tools["director_status"]("shot_001"))
        self.assertTrue(res["ok"])
        self.assertEqual(res["data"]["summary"]["total_shots"], 2)

    @unittest.skipUnless(HAS_AGY, "google-antigravity SDK not installed in this Python interpreter")
    def test_loads_skill_instructions_without_frontmatter(self):
        text = load_director_skill_instructions(mode="triage", workspace_dir=_REPO_ROOT)
        self.assertIn("Director Producer", text)
        self.assertIn("Director Stage & Coverage", text)
        self.assertIn("Director Lookdev & Repair", text)
        self.assertNotIn("name: director-producer", text)
        self.assertEqual(strip_yaml_frontmatter("---\nname: x\n---\n# Body"), "# Body")

    @unittest.skipUnless(HAS_AGY, "google-antigravity SDK not installed in this Python interpreter")
    def test_multi_provider_spec_and_agent_config(self):
        self.assertEqual(parse_model_spec("ollama:qwen4:35b-a3b-q4_K_M"), ("ollama", "qwen4:35b-a3b-q4_K_M", False))
        self.assertEqual(
            parse_model_spec("ollama:kimi-k3.1-pro:cloud"),
            ("ollama", "kimi-k3.1-pro:cloud", True),
        )
        self.assertEqual(
            parse_model_spec("ollama-cloud:mistral-large-4"),
            ("ollama", "mistral-large-4:cloud", True),
        )
        self.assertEqual(
            parse_model_spec("muse-glimmer-1.5", default_provider="gemini"),
            ("ollama", "muse-glimmer-1.5", False),
        )

        cloud_ep = resolve_ollama_endpoint("kimi-k3.1-pro:cloud", ollama_api_key="ok-secret")
        self.assertTrue(cloud_ep["is_direct_cloud"])
        self.assertEqual(cloud_ep["wire_model"], "kimi-k3.1-pro")
        self.assertEqual(cloud_ep["base_url"], "https://ollama.com")

        signin_ep = resolve_ollama_endpoint("kimi-k3.1-pro:cloud", ollama_api_key="")
        self.assertFalse(signin_ep["is_direct_cloud"])
        self.assertEqual(signin_ep["wire_model"], "kimi-k3.1-pro:cloud")

        gemini_cfg = create_director_agent_config(
            tools=[],
            api_key="gem-key",
            provider="gemini",
            workspace_dir=_REPO_ROOT,
        )
        self.assertIsInstance(gemini_cfg, LocalAgentConfig)

        local_cfg = create_director_agent_config(
            tools=[],
            provider="ollama",
            model_name="ollama:qwen4:35b-a3b-q4_K_M",
            ollama_host="http://127.0.0.1:11434",
            workspace_dir=_REPO_ROOT,
        )
        self.assertIsInstance(local_cfg, LocalOpenAIAgentConfig)
        self.assertEqual(local_cfg.model, "qwen4:35b-a3b-q4_K_M")
        self.assertEqual(local_cfg.base_url, "http://127.0.0.1:11434/v1")

    @unittest.skipUnless(HAS_AGY, "google-antigravity SDK not installed in this Python interpreter")
    def test_ollama_cloud_auth_proxy_and_usage_ledger(self):
        captured: dict = {}

        class _MockUpstream(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or "0")
                captured["path"] = self.path
                captured["auth"] = self.headers.get("Authorization")
                captured["body"] = json.loads(self.rfile.read(length).decode("utf-8"))
                out = json.dumps({"ok": True}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        upstream = http.server.HTTPServer(("127.0.0.1", 0), _MockUpstream)
        port = upstream.server_address[1]
        t = threading.Thread(target=upstream.serve_forever, daemon=True)
        t.start()
        try:
            with OllamaCloudAuthProxy(
                cloud_host=f"http://127.0.0.1:{port}",
                api_key="test-bearer-token",
            ) as proxy_v1:
                req = urllib.request.Request(
                    f"{proxy_v1}/chat/completions",
                    data=json.dumps({"model": "kimi-k3.1-pro:cloud", "messages": []}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(json.loads(resp.read().decode("utf-8")), {"ok": True})

            self.assertEqual(captured["path"], "/v1/chat/completions")
            self.assertEqual(captured["auth"], "Bearer test-bearer-token")
            self.assertEqual(captured["body"]["model"], "kimi-k3.1-pro")
        finally:
            upstream.shutdown()
            upstream.server_close()
            t.join(timeout=2.0)

        ledger_file = Path(self.tmp_dir.name) / "usage_ledger.jsonl"
        with patch.dict(os.environ, {"SHOTS_USAGE_LEDGER_PATH": str(ledger_file)}):
            log_director_agent_usage(
                "local_test", "qwen4:35b-a3b-q4_K_M", provider="ollama", input_tokens=1000, output_tokens=200
            )
            log_director_agent_usage(
                "cloud_test", "kimi-k3.1-pro:cloud", provider="ollama-cloud", input_tokens=1_000_000, output_tokens=0
            )
        events = [json.loads(line) for line in ledger_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[0]["estimated_cost"], 0.0)
        self.assertEqual(events[0]["provider"], "ollama")
        self.assertGreater(events[1]["estimated_cost"], 0.0)
        self.assertEqual(events[1]["provider"], "ollama-cloud")


if __name__ == "__main__":
    unittest.main()
