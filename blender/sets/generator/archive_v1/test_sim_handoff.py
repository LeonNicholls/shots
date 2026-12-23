"""Offline unit tests for Overlord SIM handoff, SessionMetricsTracker, isolated finalize_set, and batch eval aggregation."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_GEN_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _GEN_DIR.parents[2]
if str(_GEN_DIR) not in sys.path:
    sys.path.insert(0, str(_GEN_DIR))
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import agent_config  # noqa: E402
import batch_runner  # noqa: E402
import finalize  # noqa: E402
from sim_metrics import SessionMetricsTracker, extract_warning_codes_from_vr  # noqa: E402
from scripts.sim.compare import diff_eval_reports  # noqa: E402


class TestOverlordSimHandoff(unittest.TestCase):
    def test_robust_agent_sim_log_persistence_cap_and_injection(self):
        with tempfile.TemporaryDirectory() as tmp:
            session_dir = Path(tmp) / "session"
            session_dir.mkdir()
            (session_dir / "scene_builder.py").write_text("import bpy\n", encoding="utf-8")

            cfg = agent_config.create_agent_config(tools=[], api_key="fake-key", role="planner")
            ra = agent_config.RobustAgent(cfg, str(session_dir))

            ev = ra.record_sim_event(
                phase="1a",
                event_type="auto_correct_attempt_1",
                summary="Aligned desk and chair.",
                warnings_before=["DESK_CHAIR_FACING_WARNING", "FLOATING_PROP_WARNING"],
                warnings_after=["FLOATING_PROP_WARNING"],
                failed_checks=["FURNITURE_COMPLETE_OK"],
                passed=False,
            )
            self.assertEqual(ev["resolved_warnings"], ["DESK_CHAIR_FACING_WARNING"])
            self.assertEqual(ev["remaining_warnings"], ["FLOATING_PROP_WARNING"])

            # Normal turn should NOT inject handoff block
            self.assertEqual(ra._prepare_contents("hello", is_retry=False), "hello")

            # Planner -> builder switch_config sets _seed_script_once
            ra._seed_script_once = True
            injected = ra._prepare_contents("continue to phase 1b", is_retry=False)
            self.assertIn("PRIOR PHASE EDIT & VERIFICATION MEMORY", injected)
            self.assertIn("DESK_CHAIR_FACING_WARNING", injected)

            # Network reconnect (is_retry=True) also injects handoff block
            ra._seed_script_once = False
            reconnected = ra._prepare_contents(["retry"], is_retry=True)
            self.assertIn("PRIOR PHASE EDIT & VERIFICATION MEMORY", reconnected[0])

            # Reloading on a new RobustAgent restores log and enforces MAX_SESSION_SIM_ENTRIES cap
            for i in range(agent_config.MAX_SESSION_SIM_ENTRIES + 5):
                ra.record_sim_event(phase="2", event_type="tick", summary=f"step {i}", passed=True)
            ra2 = agent_config.RobustAgent(cfg, str(session_dir))
            self.assertEqual(len(ra2.session_sim_log), agent_config.MAX_SESSION_SIM_ENTRIES)

    def test_session_metrics_tracker_and_warning_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            vr = SimpleNamespace(
                passed=False,
                summary="Phase 3 failed: LIGHT_PROXIMITY_BLOWOUT_WARNING",
                issues_for_agent="FLOATING_PROP_WARNING on desk",
                checks=[
                    {"category": "PALETTE_MOOD", "status": "FAIL", "details": "too bright"},
                    {"name": "ROOM_STRUCTURE_OK", "status": "PASS", "details": "ok"},
                ],
            )
            w_codes, f_checks = extract_warning_codes_from_vr(vr)
            self.assertIn("LIGHT_PROXIMITY_BLOWOUT_WARNING", w_codes)
            self.assertIn("FLOATING_PROP_WARNING", w_codes)
            self.assertEqual(f_checks, ["PALETTE_MOOD"])

            tracker = SessionMetricsTracker("diner", str(_REPO_ROOT), session_id="diner_eval")
            tracker.record_phase("1a", first_pass=True, retries=0, passed=True)
            tracker.record_phase(
                "3",
                first_pass=False,
                retries=1,
                passed=True,
                warning_codes=w_codes,
                failed_checks=f_checks,
            )
            tracker.passed = True
            saved = tracker.save(tmp)
            data = json.loads(saved.read_text(encoding="utf-8"))
            self.assertEqual(data["total_retries"], 1)
            self.assertFalse(data["first_pass_succeeded"])
            self.assertEqual(data["warning_counts"]["FLOATING_PROP_WARNING"], 1)

    def test_finalize_set_output_dir_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            session_dir = tmp_path / "sess"
            session_dir.mkdir()
            (session_dir / "session_scene.blend").write_bytes(b"BLENDER" * 100)
            out_dir = tmp_path / "isolated_sets"

            fake_phys = {
                "dimensions_m": [5.0, 5.0, 3.0],
                "compatible_archetypes": ["office_desk_2p"],
                "action_zones": [],
                "hero_props": [],
                "cameras": [],
            }
            fake_cin = {
                "name": "Test Set",
                "summary": "Summary",
                "description": "Desc",
                "keywords": ["office"],
                "wall_features": {"north": "wall", "south": "wall", "east": "door", "west": "wall"},
            }
            with mock.patch.object(finalize, "finalize_blend_in_single_pass", return_value=fake_phys), \
                 mock.patch.object(finalize, "generate_cinematic_metadata", return_value=fake_cin):
                json_path = finalize.finalize_set(
                    "test_isolated_set",
                    str(session_dir),
                    "desc",
                    api_key=None,
                    output_dir=str(out_dir),
                )
            self.assertTrue(Path(json_path).exists())
            self.assertEqual(Path(json_path).parent, out_dir)
            self.assertTrue((out_dir / "test_isolated_set.blend").exists())
            self.assertFalse((_REPO_ROOT / "blender" / "sets" / "test_isolated_set.blend").exists())

    def test_aggregate_overlord_eval_report_and_sim_compare(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            base_dir = tmp_path / "base_eval"
            cand_dir = tmp_path / "cand_eval"
            (base_dir / "sessions" / "diner").mkdir(parents=True)
            (cand_dir / "sessions" / "diner").mkdir(parents=True)

            (base_dir / "sessions" / "diner" / "session_metrics.json").write_text(
                json.dumps({
                    "set_id": "diner",
                    "passed": False,
                    "first_pass_succeeded": False,
                    "total_retries": 2,
                    "warning_counts": {"FLOATING_PROP_WARNING": 1},
                    "failed_check_counts": {},
                    "est_cost_usd": 0.25,
                }),
                encoding="utf-8",
            )
            (cand_dir / "sessions" / "diner" / "session_metrics.json").write_text(
                json.dumps({
                    "set_id": "diner",
                    "passed": True,
                    "first_pass_succeeded": True,
                    "total_retries": 0,
                    "warning_counts": {},
                    "failed_check_counts": {},
                    "est_cost_usd": 0.20,
                }),
                encoding="utf-8",
            )

            prov = {"git_sha": "abc1234", "models": {"builder": "gemini-helium"}, "tier": "golden", "paired_runs": 1}
            batch_runner.aggregate_overlord_eval_report(str(base_dir), [{"set_id": "diner", "passed": False, "duration_s": 12.0}], prov)
            batch_runner.aggregate_overlord_eval_report(str(cand_dir), [{"set_id": "diner", "passed": True, "duration_s": 10.0}], prov)

            diff = diff_eval_reports(
                base_dir / "eval_report.json",
                cand_dir / "eval_report.json",
                target_codes=["FLOATING_PROP_WARNING"],
            )
            self.assertEqual(diff["verdict"], "improved")
            self.assertEqual(diff["regressions"], [])
            self.assertEqual(diff["metric_deltas"]["target_code_count"], "1 -> 0")


if __name__ == "__main__":
    unittest.main()
