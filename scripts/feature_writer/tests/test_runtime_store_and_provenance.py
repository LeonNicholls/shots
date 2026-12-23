"""Tests for isolated Git + SQLite ProjectStore and direct Final Draft export."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.feature_writer.cli import main as cli_main
from scripts.feature_writer.runtime.store import ProjectStore


class TestRuntimeStoreAndExport(unittest.TestCase):
    def test_git_sqlite_branch_pause_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "thriller_proj"
            store = ProjectStore.init_project(proj, slug="night_shift", genre="thriller", budget_tier="low_indie")
            run_id = store.default_run_id()
            init_sha = store.head_commit()

            scene_file = proj / "script" / "scenes" / "S001.fountain"
            scene_file.write_text("INT. LAB - NIGHT\n\nDraft v1.\n", encoding="utf-8")
            sha_v1 = store.commit_step(run_id, "draft_s001", "phase_2", "Draft S001 v1")

            store.pause_for_human(run_id, "gate_spine", "plan/04_plot_spine.json", "Approve plot spine?")
            status_paused = store.get_status()
            self.assertEqual(status_paused["run"]["status"], "paused_for_human")
            self.assertEqual(len(status_paused["pending_gates"]), 1)

            store.approve_gate("gate_spine", notes="Approved with minor tweak")
            self.assertEqual(store.get_status()["run"]["status"], "active")

            store.create_branch("alt-midpoint")
            scene_file.write_text("INT. LAB - NIGHT\n\nExperimental branch v2.\n", encoding="utf-8")
            store.commit_step(run_id, "alt_s001", "phase_2", "Alt branch S001")
            self.assertIn("Experimental branch", scene_file.read_text(encoding="utf-8"))

            rb = store.rollback_to_commit(sha_v1, backup_branch="backup-alt")
            self.assertEqual(rb["current_head"], sha_v1)
            self.assertIn("Draft v1", scene_file.read_text(encoding="utf-8"))
            self.assertNotEqual(store.head_commit(), init_sha)
            # SQLite checkpoint history survives Git hard reset
            self.assertEqual(store.get_status()["latest_checkpoint"]["status"], "rolled_back")

    def test_export_fdx_cli_direct_without_polish_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "export_proj"
            ProjectStore.init_project(proj, slug="export_test", genre="drama", budget_tier="low_indie")
            (proj / "script" / "full_script.fountain").write_text(
                "Title: EXPORT TEST\n\nINT. CAFE - DAY\n\nALICE\nHello there.\n",
                encoding="utf-8",
            )
            out_fdx = Path(tmp) / "direct.fdx"
            rc = cli_main(["export-fdx", str(proj), "-o", str(out_fdx)])
            self.assertEqual(rc, 0)
            self.assertTrue(out_fdx.exists())
            xml_text = out_fdx.read_text(encoding="utf-8")
            self.assertIn("<FinalDraft", xml_text)
            self.assertIn("Hello there.", xml_text)


if __name__ == "__main__":
    unittest.main()
