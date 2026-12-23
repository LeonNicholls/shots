"""Tests for durable FeatureWorkflow pause/resume, transactional state commits, and 3-scope revision."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.feature_writer.engine.actor_sandbox import CharacterActorSandbox
from scripts.feature_writer.engine.schemas import BeatCard
from scripts.feature_writer.engine.state_updater import StateUpdaterAgent
from scripts.feature_writer.engine.writer_agent import ScreenplayWriterAgent
from scripts.feature_writer.learning.fast_revision import FastRevisionEngine
from scripts.feature_writer.runtime.router import MockProvider, ModelRouter
from scripts.feature_writer.runtime.store import ProjectStore
from scripts.feature_writer.runtime.workflow import FeatureWorkflow
from scripts.feature_writer.state.kg_ops import CausalPlotDAG, StoryKG
from scripts.feature_writer.state.schemas import CausalEdge, CharacterRecord, PlotEventNode, WorldState
from scripts.feature_writer.verify.continuity_audit import ContinuityAuditor


class TestWorkflowContinuityAndRevision(unittest.TestCase):
    def test_human_gates_and_crash_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "wf_proj"
            ProjectStore.init_project(proj, slug="wf_test", genre="thriller", budget_tier="low_indie")
            prov = MockProvider()
            router = ModelRouter(provider=prov, usage_ledger_path=Path(tmp) / "u.jsonl")
            wf = FeatureWorkflow(proj, router)

            r1 = wf.run_phase_a("A clerk finds a forged subpoena.", auto_approve=False)
            self.assertEqual(r1["status"], "paused_for_human")
            self.assertEqual(r1["pending_gates"][0]["gate_id"], "gate_01_charter")

            # Resuming while gate is pending remains paused
            self.assertEqual(wf.resume()["status"], "paused_for_human")

            wf.store.approve_gate("gate_01_charter")
            r2 = wf.run_phase_a("A clerk finds a forged subpoena.", auto_approve=False)
            self.assertEqual(r2["pending_gates"][0]["gate_id"], "gate_04_spine")
            wf.store.approve_gate("gate_04_spine")

            r3 = wf.run_phase_a("A clerk finds a forged subpoena.", auto_approve=False)
            self.assertEqual(r3["pending_gates"][0]["gate_id"], "gate_06_beats")
            wf.store.approve_gate("gate_06_beats")

            # Draft first two scenes only (simulating crash after S002)
            p_b1 = wf.run_phase_b(scene_ids=["S001", "S002"])
            self.assertEqual(p_b1["drafted_scenes"], ["S001", "S002"])

            # Fresh workflow instance resumes and skips S001/S002 while drafting S003..S008
            wf2 = FeatureWorkflow(proj, ModelRouter(provider=MockProvider(), usage_ledger_path=Path(tmp) / "u2.jsonl"))
            p_b2 = wf2.resume()
            self.assertEqual(p_b2["status"], "phase_b_complete")
            self.assertEqual(p_b2["skipped_scenes"], ["S001", "S002"])
            self.assertEqual(p_b2["drafted_scenes"], ["S003", "S004", "S005", "S006", "S007", "S008"])
            self.assertIn("INT. COURTROOM - DAY", (proj / "script" / "full_script.fountain").read_text(encoding="utf-8"))

    def test_transactional_commit_blocks_dead_character_contradiction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "tx_proj"
            store = ProjectStore.init_project(proj, slug="tx", genre="drama", budget_tier="low_indie")
            ws = WorldState.load(proj)
            ws.entities.characters["VICTOR"] = CharacterRecord("VICTOR", "Victor", status="dead")
            ws.save(proj)
            before_entities = (proj / "state" / "entities.json").read_text(encoding="utf-8")

            router = ModelRouter(provider=MockProvider(), usage_ledger_path=Path(tmp) / "u.jsonl")
            updater = StateUpdaterAgent(router)
            auditor = ContinuityAuditor(router)
            kg = StoryKG()
            bad_scene = "INT. CAFE - DAY\n\nVICTOR\nI am ordering coffee.\n"
            diff = {"facts": {"F_BAD": {"summary": "Should not commit", "established_scene": "S002"}}}

            ok, report, commit_sha = updater.commit_transactional_diff(
                proj, store, store.default_run_id(), "S002", bad_scene, diff, ws, kg, auditor
            )
            self.assertFalse(ok)
            self.assertIsNone(commit_sha)
            self.assertEqual(report.defects[0].code, "CONT_DEAD_CHARACTER_ACTIVE")
            self.assertEqual(report.defects[0].recommended_scope, 3)
            # On-disk entities.json remains completely untouched
            self.assertEqual((proj / "state" / "entities.json").read_text(encoding="utf-8"), before_entities)
            self.assertNotIn("F_BAD", ws.entities.facts)

    def test_three_scope_revision_line_polish_and_git_dag_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "rev_proj"
            store = ProjectStore.init_project(proj, slug="rev", genre="thriller", budget_tier="low_indie")
            run_id = store.default_run_id()

            def clean_polish(_model, _pkt):
                return {
                    "text": "INT. HALL - NIGHT\n\nMara grips the brass doorknob until her knuckles whiten.\n",
                    "input_tokens": 30,
                    "output_tokens": 20,
                }

            prov = MockProvider(handlers={"line_polish": clean_polish})
            router = ModelRouter(provider=prov, usage_ledger_path=Path(tmp) / "u.jsonl")
            auditor = ContinuityAuditor(router)
            ws = WorldState.load(proj)
            kg = StoryKG()

            cliche_scene = "INT. HALL - NIGHT\n\nWith a racing heart, Mara opens the door.\n"
            audit1 = auditor.audit_scene("S001", cliche_scene, ws, kg)
            self.assertFalse(audit1.passed)
            self.assertEqual(FastRevisionEngine.select_scope(audit1.defects), 1)

            reviser = FastRevisionEngine(router, store, CharacterActorSandbox(router), ScreenplayWriterAgent(router))
            polished = reviser.revise_scope_1_line_polish("S001", cliche_scene, audit1.defects, "Frozen Bible")
            audit2 = auditor.audit_scene("S001", polished, ws, kg)
            self.assertTrue(audit2.passed)

            # Scope 3 Git + CausalPlotDAG rollback
            (proj / "script" / "scenes" / "S001.fountain").write_text("INT. HALL - NIGHT\n\nGood parent.\n", encoding="utf-8")
            parent_sha = store.commit_step(run_id, "scene_S001", "phase_b", "Good S001")
            (proj / "script" / "scenes" / "S002.fountain").write_text("INT. HALL - NIGHT\n\nBad downstream.\n", encoding="utf-8")
            store.commit_step(run_id, "scene_S002", "phase_b", "Bad S002")

            dag = CausalPlotDAG()
            dag.add_node(PlotEventNode("EV_S001", "S001", 1, "Setup"))
            dag.add_node(PlotEventNode("EV_S002", "S002", 2, "Flawed twist"))
            dag.add_node(PlotEventNode("EV_S003", "S003", 3, "Fallout"))
            dag.add_edge(CausalEdge("EV_S001", "EV_S002"))
            dag.add_edge(CausalEdge("EV_S002", "EV_S003"))

            bt = reviser.revise_scope_3_git_dag_backtrack(
                run_id, parent_sha, "EV_S002", "Patched twist preserving alibi", dag, backup_branch="bad-branch"
            )
            self.assertEqual(bt["rollback"]["current_head"], parent_sha)
            self.assertEqual(bt["affected_scenes"], ["S002", "S003"])
            self.assertFalse((proj / "script" / "scenes" / "S002.fountain").exists())
            saved_dag = json.loads((proj / "state" / "plot_dag.json").read_text(encoding="utf-8"))
            self.assertEqual(saved_dag["nodes"]["EV_S002"]["summary"], "Patched twist preserving alibi")

    def test_state_diff_coerces_list_payloads_and_enums(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "list_diff_proj"
            store = ProjectStore.init_project(proj, slug="list_diff", genre="thriller", budget_tier="low_indie")
            ws = WorldState.load(proj)
            ws.entities.characters["MARA"] = CharacterRecord(char_id="MARA", name="Mara", status="alive")
            ws.save(proj)

            router = ModelRouter(provider=MockProvider(), usage_ledger_path=Path(tmp) / "u.jsonl")
            updater = StateUpdaterAgent(router)
            auditor = ContinuityAuditor(router)
            kg = StoryKG()
            scene = "INT. VAULT - NIGHT\n\nMARA opens the silver ledger.\n"
            list_diff = {
                "characters": [{"char_id": "MARA", "status": "active", "current_location_id": "VAULT"}],
                "locations": [{"loc_id": "VAULT", "canonical_name": "Archive Vault"}],
                "props": [{"prop_id": "LEDGER", "name": "Silver Ledger", "state": "open"}],
                "facts": [{"fact_id": "F_VAULT", "summary": "Mara entered the vault."}],
                "kg_edges": [{"source": "MARA", "target": "VAULT", "family": "spatial", "relation": "entered"}],
            }

            ok, report, commit_sha = updater.commit_transactional_diff(
                proj, store, store.default_run_id(), "S001", scene, list_diff, ws, kg, auditor
            )
            self.assertTrue(ok, msg=report.to_dict())
            self.assertIsNotNone(commit_sha)
            self.assertEqual(ws.entities.characters["MARA"].status, "alive")
            self.assertEqual(ws.entities.characters["MARA"].current_location_id, "VAULT")
            self.assertIn("VAULT", ws.entities.locations)
            self.assertIn("LEDGER", ws.entities.props)
            self.assertIn("F_VAULT", ws.entities.facts)
            self.assertEqual(kg.edges[0].family, "Spatiotemporal")

    def test_character_death_in_current_scene_does_not_retroactively_fail_earlier_scenes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "death_proj"
            store = ProjectStore.init_project(proj, slug="death_order", genre="thriller", budget_tier="low_indie")
            ws = WorldState.load(proj)
            ws.entities.characters["C_01"] = CharacterRecord("C_01", "ELARA", aliases=["ELARA", "C_01"], status="alive")
            ws.entities.characters["C_02"] = CharacterRecord("C_02", "MARCUS", aliases=["MARCUS", "C_02"], status="alive")
            ws.save(proj)

            scenes_dir = proj / "script" / "scenes"
            scenes_dir.mkdir(parents=True, exist_ok=True)
            s1 = "INT. LAB - DAY\n\nELARA\nChecking the logs.\n"
            s2 = "INT. SERVER CORE - NIGHT\n\nELARA\nInitiating purge.\n\nElara drops.\n"
            (scenes_dir / "SCN_01_01.fountain").write_text(s1, encoding="utf-8")
            (scenes_dir / "SCN_01_02.fountain").write_text(s2, encoding="utf-8")
            ScreenplayWriterAgent.assemble_full_script(proj)

            router = ModelRouter(provider=MockProvider(), usage_ledger_path=Path(tmp) / "u.jsonl")
            updater = StateUpdaterAgent(router)
            auditor = ContinuityAuditor(router)
            kg = StoryKG()

            # SCN_01_02 marks C_01 as dead with NO explicit kg_edges
            diff_death = {"characters": {"C_01": {"status": "dead"}}}
            ok, report, commit_sha = updater.commit_transactional_diff(
                proj, store, store.default_run_id(), "SCN_01_02", s2, diff_death, ws, kg, auditor
            )
            self.assertTrue(ok, msg=report.to_dict())
            self.assertIsNotNone(commit_sha)
            self.assertEqual(ws.entities.characters["C_01"].status, "dead")
            self.assertTrue(
                any(
                    e.source_id == "C_01" and e.relation == "dies_in" and e.scene_id == "SCN_01_02"
                    for e in kg.edges
                )
            )

            # Subsequent scene where ELARA speaks MUST fail ONLY on SCN_01_03 (S003), not S001/S002
            s3_bad = "INT. LOBBY - DAY\n\nELARA\nWait up.\n"
            (scenes_dir / "SCN_01_03.fountain").write_text(s3_bad, encoding="utf-8")
            ScreenplayWriterAgent.assemble_full_script(proj)
            ok_bad, rep_bad, sha_bad = updater.commit_transactional_diff(
                proj, store, store.default_run_id(), "SCN_01_03", s3_bad, {}, ws, kg, auditor
            )
            self.assertFalse(ok_bad)
            self.assertIsNone(sha_bad)
            dead_codes = [d for d in rep_bad.defects if d.code == "CONT_DEAD_CHARACTER_ACTIVE"]
            self.assertTrue(dead_codes)
            self.assertTrue(all(d.scene_id in {"SCN_01_03", "S003"} for d in dead_codes), msg=dead_codes)

            # Subsequent scene where only MARCUS speaks succeeds cleanly
            s3_ok = "INT. LOBBY - DAY\n\nMARCUS\nShe's gone.\n"
            (scenes_dir / "SCN_01_03.fountain").write_text(s3_ok, encoding="utf-8")
            ScreenplayWriterAgent.assemble_full_script(proj)
            ok_good, rep_good, sha_good = updater.commit_transactional_diff(
                proj, store, store.default_run_id(), "SCN_01_03", s3_ok, {}, ws, kg, auditor
            )
            self.assertTrue(ok_good, msg=rep_good.to_dict())
            self.assertIsNotNone(sha_good)


if __name__ == "__main__":
    unittest.main()
