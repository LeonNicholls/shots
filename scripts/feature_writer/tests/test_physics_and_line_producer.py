"""Tests for Screenplay Physics Linter and Line-Producer Producibility Engine."""

from __future__ import annotations

import unittest
from pathlib import Path

from scripts.feature_writer.fountain.parser import parse_fountain
from scripts.feature_writer.state.kg_ops import CausalPlotDAG
from scripts.feature_writer.state.schemas import BudgetCharter, PlotEventNode
from scripts.feature_writer.verify.line_producer import analyze_producibility
from scripts.feature_writer.verify.physics_linter import lint_screenplay_physics

REPO_ROOT = Path(__file__).resolve().parents[3]


class TestPhysicsAndLineProducer(unittest.TestCase):
    def test_follows_runtime_flashback_cap_and_agency(self) -> None:
        scenes_txt = []
        for i in range(1, 18):
            scenes_txt.append(f"INT. ROOM {i} - NIGHT [[FLASHBACK]]\n\nAction happens here.\n")
        long_para = " ".join(["Detail"] * 75)
        scenes_txt.append(f"INT. COURTROOM - DAY\n\n{long_para}\n\nPROTAGONIST\nHello.\n")
        doc = parse_fountain("\n".join(scenes_txt))

        dag = CausalPlotDAG()
        for seq in (3, 4, 5, 6):
            dag.add_node(PlotEventNode(f"E{seq}", f"S00{seq}", seq, "beat", protagonist_active_choice=(seq == 3)))

        comedy = lint_screenplay_physics(doc, charter=BudgetCharter.for_preset("comedy", "low_indie"), plot_dag=dag)
        war = lint_screenplay_physics(doc, charter=BudgetCharter.for_preset("war", "low_indie"), plot_dag=dag)
        codes = {i["code"] for i in comedy.issues}
        self.assertIn("PHYS_FLASHBACK_CAP", codes)
        self.assertIn("PHYS_DENSE_ACTION", codes)
        self.assertIn("PHYS_ACT2_AGENCY", codes)
        self.assertAlmostEqual(comedy.follows_ppm_used, 1.15)
        self.assertAlmostEqual(war.follows_ppm_used, 0.95)
        self.assertGreater(war.empirical_runtime_min, comedy.empirical_runtime_min)

    def test_line_producer_derating_budget_block_and_catalog(self) -> None:
        blocks = []
        for i in range(1, 13):
            blocks.append(
                f"EXT. RIVER BRIDGE {i} - NIGHT\n\n"
                "A car crashes into the raging river in a stunt explosion as a crowd watches.\n\n"
                "HERO\nHold on!\n"
            )
        blocks.append("INT. COURTROOM - DAY\n\nHERO\nI rest my case.\n")
        blocks.append("INT. WAREHOUSE - NIGHT\n\nHERO\nCheck the crates.\n")
        doc = parse_fountain("\n".join(blocks))

        micro_charter = BudgetCharter.for_preset("action", "micro")  # max_unique_locations=8, max_shoot_days=16
        lp = analyze_producibility(
            doc,
            charter=micro_charter,
            standing_sets_catalog_path=REPO_ROOT / "blender" / "standing_sets_catalog.json",
        )
        self.assertFalse(lp.producible)
        issue_codes = {i["code"] for i in lp.issues}
        self.assertIn("LP_LOCATION_CAP_EXCEEDED", issue_codes)
        self.assertGreater(lp.effective_pages_total, lp.total_pages_weighted)
        self.assertIn("COURTROOM", lp.standing_set_coverage.get("matched_locations", {}))
        self.assertIn("WAREHOUSE", lp.standing_set_coverage.get("matched_locations", {}))
        matched_tiers = lp.standing_set_coverage.get("matched_set_tiers", {})
        self.assertEqual(matched_tiers["COURTROOM"]["readiness_tier"], "early_overlord")
        self.assertEqual(matched_tiers["WAREHOUSE"]["readiness_tier"], "legacy_procedural")
        self.assertIn("warehouse", lp.standing_set_coverage.get("legacy_sets_needing_upgrade", []))
        self.assertIn("courtroom_main", lp.standing_set_coverage.get("early_overlord_sets_needing_refinalize", []))
        self.assertGreaterEqual(len(lp.recommendations), 1)


if __name__ == "__main__":
    unittest.main()
