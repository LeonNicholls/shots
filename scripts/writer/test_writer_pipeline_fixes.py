"""Regression tests for the 'Second Bell' run findings (header zone casing, lint gating,
critic reporting, coverage block, window-wall consistency).

Run: ./scripts/writer/.venv/bin/python -m unittest scripts/writer/test_writer_pipeline_fixes.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

WRITER_DIR = os.path.dirname(os.path.abspath(__file__))
WORKSPACE_DIR = os.path.abspath(os.path.join(WRITER_DIR, "..", ".."))
if WRITER_DIR not in sys.path:
    sys.path.insert(0, WRITER_DIR)

from pydantic import ValidationError

from schemas import (
    StoryOutline,
    AuditItem,
    LogicAudit,
    CoverageSpec,
    SetSpec,
    CausalAudit,
    Contradiction,
    LightingStateSpec,
    ComparableBenchmark,
    AntagonistPlan,
    ProtagonistArc,
    PlausibilityItem,
    EndingPayoff,
)
from nss_compiler import (
    compile_nss_header,
    find_window_wall_issue,
    canonicalize_zone_refs,
    align_new_set_spec_with_archetypes,
    split_prompt_and_test_focus,
    resolve_automatic_capability_constraints,
    find_production_story_conflicts,
    resolve_production_story_conflicts,
    render_clean_screenplay,
    _sanitize_voice_filename,
    _resolve_catalog_zone_posture,
    normalize_entity_name,
)
from verify_script import (
    LintDiagnostic,
    VerificationResult,
    count_compiled_header_lines,
    split_lint_diagnostics,
    run_nss_linter,
    verify_coverage_compliance,
    lint_exposition_and_prose,
    _collect_issue_sections,
    _format_issues_for_agent,
    _format_verification_report,
)

FIXTURE_OUTLINE = os.path.join(WRITER_DIR, "fixtures", "second_bell_outline.json")
CATALOG_PATH = os.path.join(WORKSPACE_DIR, "blender", "standing_sets_catalog.json")


def load_fixture_outline() -> StoryOutline:
    with open(FIXTURE_OUTLINE, "r", encoding="utf-8") as f:
        return StoryOutline.model_validate(json.load(f))


def load_catalog_sets() -> dict:
    with open(CATALOG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["sets"]


def run_linter_json(script_text: str) -> dict:
    """Lints NSS text with the TypeScript linter and returns its JSON result."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "script.nss.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(script_text)
        res = subprocess.run(
            ["npx", "tsx", "scripts/generator/cli.ts", "lint", path, "--draft", "--json"],
            cwd=WORKSPACE_DIR, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60,
        )
    return json.loads(res.stdout)


MINIMAL_BODY = """>> opening | part: 1
  blocking:
    @DANA: {actor_a_office_desk_2p_zone} seated, listening

@DANA listens at {actor_a_office_desk_2p_zone} beside the $SPEAKERPHONE.

FADE OUT.
"""


class TestHeaderPlacementZoneCasing(unittest.TestCase):
    """Fix 1: prop placement zone refs must match the declared (lowercase) set zones."""

    def test_placement_zone_refs_are_normalized_to_declared_zones(self):
        header = compile_nss_header(load_fixture_outline(), {"genre_id": "open_line"}, load_catalog_sets())
        self.assertNotIn("{ACTOR_A_office_desk_2p_zone}", header)
        self.assertIn("placement: surface({actor_a_office_desk_2p_zone}, center)", header)

    def test_swapped_wall_and_surface_placement_args_are_canonicalized(self):
        zones = ["corkboard_zone", "threshold_zone", "console_zone"]
        self.assertEqual(
            canonicalize_zone_refs("wall(west, {corkboard_zone})", zones),
            "wall({corkboard_zone}, west)",
        )
        self.assertEqual(
            canonicalize_zone_refs("wall(south, {THRESHOLD_ZONE})", zones),
            "wall({threshold_zone}, south)",
        )
        self.assertEqual(
            canonicalize_zone_refs("surface(center, {console_zone})", zones),
            "surface({console_zone}, center)",
        )

    @unittest.skipUnless(shutil.which("npx"), "npx not available")
    def test_compiled_header_has_no_lint_errors(self):
        header = compile_nss_header(load_fixture_outline(), {"genre_id": "open_line"}, load_catalog_sets())
        result = run_linter_json(f"{header.strip()}\n\n{MINIMAL_BODY}")
        errors = [d for d in result["diagnostics"] if d["severity"] == "error"]
        self.assertEqual(errors, [], f"Header lint errors: {errors}")


def make_audit_item(status: str, details: str = "details") -> AuditItem:
    return AuditItem(category="c", status=status, details=details)


class TestLintGatingAndReporting(unittest.TestCase):
    """Fixes 2 & 3: header-only lint errors are not writer-fixable; critic findings are reported."""

    @unittest.skipUnless(shutil.which("npx"), "npx not available")
    def test_second_bell_lint_errors_are_all_in_compiled_header(self):
        with open(os.path.join(WRITER_DIR, "fixtures", "second_bell_header.nss.snippet"), encoding="utf-8") as f:
            header = f.read()
        script_path = os.path.join(WRITER_DIR, "fixtures", "second_bell_lint_blocked.nss.md")
        with open(script_path, encoding="utf-8") as f:
            script_text = f.read()

        render_ready, diagnostics, lint_error = run_nss_linter(script_path, WORKSPACE_DIR, "draft")
        self.assertEqual(lint_error, "")
        self.assertFalse(render_ready)

        header_diags, body_diags = split_lint_diagnostics(
            diagnostics, count_compiled_header_lines(script_text, header)
        )
        self.assertEqual(len([d for d in header_diags if d.severity == "error"]), 5)
        self.assertEqual([d for d in body_diags if d.severity == "error"], [])

    def test_header_line_count_is_zero_when_writer_replaced_header(self):
        self.assertEqual(count_compiled_header_lines("Title: OTHER\n\nbody", "Title: X\nAuthor: Y\n"), 0)
        self.assertEqual(count_compiled_header_lines("Title: X\nAuthor: Y\n\nbody", "Title: X\nAuthor: Y\n"), 2)

    def test_header_only_lint_failure_is_not_writer_fixable(self):
        header_error = LintDiagnostic("E004", "error", "{ZONE}", 34, "zone is not listed")
        result = VerificationResult(passed=False, lint_passed=False, header_lint_diagnostics=[header_error])
        self.assertFalse(result.has_writer_fixable_failures)

    def test_body_lint_error_or_failed_critic_is_writer_fixable(self):
        body_error = LintDiagnostic("E001", "error", "@NOBODY", 120, "character is referenced but never declared")
        self.assertTrue(VerificationResult(passed=False, lint_passed=False, body_lint_diagnostics=[body_error]).has_writer_fixable_failures)

        failed_logic = LogicAudit(
            fair_play=make_audit_item("PASS"), plausibility=make_audit_item("FAIL", "pipe conduction is invented"),
            summary="s", passed=False,
        )
        self.assertTrue(VerificationResult(passed=False, logic_audit=failed_logic).has_writer_fixable_failures)

    def test_report_lists_header_errors_and_critic_details(self):
        failed_logic = LogicAudit(
            fair_play=make_audit_item("PASS"), plausibility=make_audit_item("FAIL", "pipe conduction is invented"),
            summary="s", passed=False,
        )
        sections = _collect_issue_sections(failed_logic, None, None, "", lint_passed=True)
        header_error = LintDiagnostic("E004", "error", "{ZONE}", 34, "zone is not listed", "zone")
        report = _format_verification_report(sections, [header_error], "")

        self.assertIn("COMPILED HEADER LINT ERRORS", report)
        self.assertIn("E004 line 34", report)
        self.assertIn("pipe conduction is invented", report)
        # The writer-facing text must not contain the header error.
        self.assertNotIn("E004", _format_issues_for_agent(sections))


class TestCoverageBlock(unittest.TestCase):
    """Fix 4: user-stated coverage requirements compile into a lint-clean `== COVERAGE ==` block."""

    def _outline_with_coverage(self) -> StoryOutline:
        outline = load_fixture_outline()
        outline.coverage = CoverageSpec(
            subject="DANA", min_shots=24,
            shot_sizes=["WS", "MS", "MCU", "CU", "ECU"],
            heights=["eye_level", "low", "high"],
            orientations=["profile", "three_quarter_back"],
        )
        return outline

    def test_coverage_block_is_emitted(self):
        header = compile_nss_header(self._outline_with_coverage(), {"genre_id": "open_line"}, load_catalog_sets())
        self.assertIn(
            "== COVERAGE ==\nsubject: @DANA\nmin_shots: 24\nshot_sizes: WS, MS, MCU, CU, ECU\n"
            "heights: eye_level, low, high\norientations: profile, three_quarter_back\n",
            header,
        )

    def test_no_coverage_block_without_requirements(self):
        header = compile_nss_header(load_fixture_outline(), {"genre_id": "open_line"}, load_catalog_sets())
        self.assertNotIn("== COVERAGE ==", header)

    def test_invalid_shot_size_is_rejected_by_schema(self):
        with self.assertRaises(ValidationError):
            CoverageSpec(shot_sizes=["GIANT"])

    @unittest.skipUnless(shutil.which("npx"), "npx not available")
    def test_coverage_header_is_lint_clean(self):
        header = compile_nss_header(self._outline_with_coverage(), {"genre_id": "open_line"}, load_catalog_sets())
        result = run_linter_json(f"{header.strip()}\n\n{MINIMAL_BODY}")
        self.assertEqual([d for d in result["diagnostics"] if d["severity"] == "error"], [])


class TestWindowWallCheck(unittest.TestCase):
    """Fix 5: a story that relies on window light must use a wall that has a window."""

    def test_catalog_set_without_window_on_declared_wall_is_flagged(self):
        outline = load_fixture_outline()  # fbi_listening_post: no wall mentions a window
        outline.setting.window_wall = "west"
        issue = find_window_wall_issue(outline, load_catalog_sets())
        self.assertIsNotNone(issue)
        self.assertIn("no window on any wall", issue)

    def test_no_issue_when_story_does_not_depend_on_window(self):
        outline = load_fixture_outline()
        outline.setting.window_wall = None
        self.assertIsNone(find_window_wall_issue(outline, load_catalog_sets()))

    def test_new_set_with_window_on_declared_wall_passes(self):
        outline = load_fixture_outline()
        outline.setting.exists_in_catalog = False
        outline.setting.set_id = "loft_listening_post"
        outline.setting.window_wall = "west"
        outline.setting.missing_set_spec = SetSpec(
            set_id="loft_listening_post", dimensions_m=[6.0, 7.0, 3.0],
            walls={"north": "steel door", "south": "corkboard", "east": "server racks",
                   "west": "tall window with aluminium venetian blinds facing the cathedral"},
            zones=[], hero_props=[], lighting={}, compatible_archetypes=[],
        )
        self.assertIsNone(find_window_wall_issue(outline, load_catalog_sets()))

    def test_issue_names_the_walls_that_do_have_a_window(self):
        catalog = {"glass_office": {"wall_features": {
            "north": "plain wall", "south": "door", "east": "floor-to-ceiling window", "west": "shelves"}}}
        outline = load_fixture_outline()
        outline.setting.set_id = "glass_office"
        outline.setting.window_wall = "north"
        self.assertIn("window on: east", find_window_wall_issue(outline, catalog))

    def test_repair_prompt_respects_fixed_set_id(self):
        import main as writer_main
        outline = load_fixture_outline()
        prompt = writer_main.build_window_repair_prompt("premise", outline, "ISSUE", "fbi_listening_post", load_catalog_sets())
        self.assertIn("fixed to 'fbi_listening_post'", prompt)
        self.assertNotIn("switch to a catalog set", prompt)
        self.assertIn('"set_id": "fbi_listening_post"', prompt)


def zones_block(header: str) -> list[str]:
    """Zone IDs declared in the compiled `== ZONES ==` block, in order."""
    block = header.split("== ZONES ==", 1)[1].split("== SETS ==", 1)[0]
    return [line.strip()[1:-1] for line in block.splitlines() if line.strip().startswith("{")]


class TestZonesBlockMatchesOutlineZones(unittest.TestCase):
    """Follow-up: ZONES must declare the outline's chosen zones, not the catalog's first 8."""

    def test_zones_block_lists_exactly_the_outline_zones(self):
        header = compile_nss_header(load_fixture_outline(), {"genre_id": "open_line"}, load_catalog_sets())
        self.assertEqual(zones_block(header), [
            "actor_a_office_desk_2p_zone", "actor_a_monologue_zone", "actor_a_threshold_2p_zone",
            "acoustic_baffle_west_anchor_zone", "acoustic_baffle_south_anchor_zone",
        ])

    def test_catalog_posture_is_kept_for_selected_zones(self):
        header = compile_nss_header(load_fixture_outline(), {"genre_id": "open_line"}, load_catalog_sets())
        self.assertIn("{actor_a_office_desk_2p_zone}\nposture: seated", header)
        self.assertIn("{actor_a_threshold_2p_zone}\nposture: standing", header)

    def test_falls_back_to_first_catalog_zones_when_outline_zones_are_unknown(self):
        outline = load_fixture_outline()
        outline.setting.zones = ["made_up_zone"]
        header = compile_nss_header(outline, {"genre_id": "open_line"}, load_catalog_sets())
        self.assertEqual(len(zones_block(header)), 8)

    @unittest.skipUnless(shutil.which("npx"), "npx not available")
    def test_no_unused_zone_warnings_for_second_bell_body(self):
        header = compile_nss_header(load_fixture_outline(), {"genre_id": "open_line"}, load_catalog_sets())
        with open(os.path.join(WRITER_DIR, "fixtures", "second_bell_lint_blocked.nss.md"), encoding="utf-8") as f:
            body = f.read().split("==*/", 1)[1]
        result = run_linter_json(f"{header.strip().rsplit('==*/', 1)[0]}==*/{body}")
        self.assertEqual([d for d in result["diagnostics"] if d["code"] == "W006"], [])
        self.assertEqual([d for d in result["diagnostics"] if d["severity"] == "error"], [])


class FakeArchitectAgent:
    """Records prompts and context exit; returns queued structured outputs (None by default)."""

    def __init__(self, prompts: list[str], responses: list | None = None, stop_reasons: list | None = None):
        self.prompts = prompts
        self.responses = list(responses) if responses is not None else []
        self.stop_reasons = list(stop_reasons) if stop_reasons is not None else []
        self.exited = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self.exited = True
        return False

    async def chat(self, prompt: str):
        idx = len(self.prompts)
        self.prompts.append(prompt)
        payload = self.responses[idx] if idx < len(self.responses) else None
        stop_reason = self.stop_reasons[idx] if idx < len(self.stop_reasons) else None

        class _Response:
            async def structured_output(self_inner):
                return payload

            def __aiter__(self_inner):
                async def gen():
                    if isinstance(payload, str):
                        yield payload
                return gen()

        resp = _Response()
        if stop_reason is not None:
            resp.stop_reason = stop_reason
        return resp


class TestArchitectPrompting(unittest.TestCase):
    """Follow-ups: architect session reuse across Stage 1 repairs; repair prompt carries premise + outline."""

    def test_architect_is_called_once_with_the_set_constraint(self):
        import asyncio
        import main as writer_main

        prompts: list[str] = []
        created_agents: list[FakeArchitectAgent] = []

        def make_agent(cfg):
            agent = FakeArchitectAgent(prompts)
            created_agents.append(agent)
            return agent

        sessions_dir = os.path.join(WRITER_DIR, "sessions")
        before = set(os.listdir(sessions_dir)) if os.path.isdir(sessions_dir) else set()
        try:
            with mock.patch.object(writer_main, "create_agent", make_agent), \
                 mock.patch.object(writer_main, "create_agent_config", lambda **kw: None), \
                 mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
                 mock.patch("builtins.print"):
                with self.assertRaises(SystemExit):
                    asyncio.run(writer_main.run_pipeline("open_line", "PREMISE", auto_complete=True, set_id="fbi_listening_post"))
        finally:
            for name in set(os.listdir(sessions_dir)) - before:
                shutil.rmtree(os.path.join(sessions_dir, name))

        self.assertEqual(len(created_agents), 1)
        self.assertTrue(created_agents[0].exited)
        self.assertEqual(len(prompts), 1)
        self.assertIn("PREMISE", prompts[0])
        self.assertIn("MANDATORY LOCATION CONSTRAINT", prompts[0])

    def test_architect_agent_session_reused_across_stage1_causal_and_window_repairs(self):
        import asyncio
        import main as writer_main

        class _StopBeforeStage2(Exception):
            pass

        outline_initial = load_fixture_outline().model_copy(deep=True)
        outline_initial.setting.window_wall = "west"
        outline_causal_repaired = load_fixture_outline().model_copy(deep=True)
        outline_causal_repaired.setting.window_wall = "west"
        outline_window_repaired = load_fixture_outline().model_copy(deep=True)
        outline_window_repaired.setting.window_wall = None

        failing_audit = CausalAudit(
            fair_play_clue_placement=make_audit_item("PASS"),
            physical_plausibility=make_audit_item("FAIL", "pipe conduction is invented"),
            alibi_contradiction_integrity=make_audit_item("PASS"),
            character_agency_and_motivation=make_audit_item("PASS"),
            contradictions=[Contradiction(description="-30ms vs -50ms", severity="MINOR")],
            summary="needs work",
            passed=False,
        )
        passing_audit = CausalAudit(
            fair_play_clue_placement=make_audit_item("PASS"),
            physical_plausibility=make_audit_item("PASS"),
            alibi_contradiction_integrity=make_audit_item("PASS"),
            character_agency_and_motivation=make_audit_item("PASS"),
            contradictions=[],
            summary="all checks passed",
            passed=True,
        )

        arch_agents: list[FakeArchitectAgent] = []
        causal_agents: list[FakeArchitectAgent] = []
        arch_exited_before_stage2: list[bool] = []

        def fake_create_agent_config(**kwargs):
            schema = kwargs.get("response_schema")
            if schema is StoryOutline:
                return "architect"
            if schema is CausalAudit:
                return "causal"
            return f"unexpected:{schema}"

        def fake_create_agent(cfg):
            if cfg == "architect":
                agent = FakeArchitectAgent(
                    [],
                    responses=[outline_initial, outline_causal_repaired, outline_window_repaired],
                )
                arch_agents.append(agent)
                return agent
            if cfg == "causal":
                audit_resp = failing_audit if len(causal_agents) == 0 else passing_audit
                agent = FakeArchitectAgent([], responses=[audit_resp])
                causal_agents.append(agent)
                return agent
            raise AssertionError(f"Unexpected agent config in Stage 1 test: {cfg}")

        def fake_compile_nss_header(*args, **kwargs):
            arch_exited_before_stage2.append(arch_agents[0].exited)
            raise _StopBeforeStage2()

        sessions_dir = os.path.join(WRITER_DIR, "sessions")
        before = set(os.listdir(sessions_dir)) if os.path.isdir(sessions_dir) else set()
        try:
            with mock.patch.object(writer_main, "create_agent_config", fake_create_agent_config), \
                 mock.patch.object(writer_main, "create_agent", fake_create_agent), \
                 mock.patch.object(writer_main, "compile_nss_header", fake_compile_nss_header), \
                 mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
                 mock.patch("builtins.print"):
                with self.assertRaises(_StopBeforeStage2):
                    asyncio.run(
                        writer_main.run_pipeline(
                            "open_line",
                            "PREMISE",
                            auto_complete=True,
                            set_id="fbi_listening_post",
                        )
                    )
        finally:
            for name in set(os.listdir(sessions_dir)) - before:
                shutil.rmtree(os.path.join(sessions_dir, name))

        self.assertEqual(len(arch_agents), 1)
        self.assertEqual(len(arch_agents[0].prompts), 3)
        self.assertIn("PREMISE", arch_agents[0].prompts[0])
        self.assertIn("pipe conduction is invented", arch_agents[0].prompts[1])
        self.assertIn("no window on any wall", arch_agents[0].prompts[2])
        self.assertEqual(len(causal_agents), 2)
        self.assertTrue(all(agent.exited for agent in causal_agents))
        self.assertEqual(arch_exited_before_stage2, [True])

    def test_causal_repair_prompt_includes_premise_outline_and_findings(self):
        import main as writer_main
        audit = CausalAudit(
            fair_play_clue_placement=make_audit_item("PASS"),
            physical_plausibility=make_audit_item("FAIL", "pipe conduction is invented"),
            alibi_contradiction_integrity=make_audit_item("PASS"),
            character_agency_and_motivation=make_audit_item("PASS"),
            contradictions=[Contradiction(description="-30ms vs -50ms", severity="MINOR")],
            summary="needs work", passed=False,
        )
        outline = load_fixture_outline()
        prompt = writer_main.build_causal_repair_prompt("PREMISE", outline, audit)
        self.assertIn("pipe conduction is invented", prompt)
        self.assertIn("-30ms vs -50ms", prompt)
        self.assertIn("PREMISE", prompt)
        self.assertIn('"title": "Second Bell"', prompt)


class TestBudgetAndStopReason(unittest.TestCase):
    """Calibrated BudgetConfig wiring and StopReason halt handling in scripts/writer."""

    def test_create_agent_config_forwards_budget_config_and_defaults_none(self):
        import agent_config

        default_cfg = agent_config.create_agent_config(api_key="test-key")
        self.assertIsNone(default_cfg.budget_config)

        budget_cfg = agent_config.create_agent_config(
            api_key="test-key",
            budget_config=agent_config.ARCHITECT_BUDGET,
        )
        self.assertEqual(budget_cfg.budget_config, agent_config.ARCHITECT_BUDGET)

    def test_inspect_turn_outcome_handles_stop_reasons_usage_and_plain_mocks(self):
        import io
        from contextlib import redirect_stdout
        from types import SimpleNamespace
        from google.antigravity.types import StopReason
        import agent_config

        agent_with_usage = SimpleNamespace(
            conversation=SimpleNamespace(
                total_usage=SimpleNamespace(total_token_count=12_345, thoughts_token_count=4_000)
            )
        )

        buf = io.StringIO()
        with redirect_stdout(buf):
            res_ok = agent_config.inspect_turn_outcome(
                "Stage 1 Architect",
                agent_with_usage,
                SimpleNamespace(stop_reason=StopReason.UNSPECIFIED),
                agent_config.ARCHITECT_BUDGET,
            )
        self.assertIsNone(res_ok)
        self.assertIn("12,345 / 350,000 tokens (thoughts: 4,000)", buf.getvalue())
        self.assertNotIn("Budget Halt", buf.getvalue())

        for halt in (
            StopReason.MAX_MODEL_CALLS_EXCEEDED,
            StopReason.MAX_TOTAL_TOKENS_EXCEEDED,
            StopReason.QUOTA_EXHAUSTED,
        ):
            buf = io.StringIO()
            with redirect_stdout(buf):
                res = agent_config.inspect_turn_outcome(
                    "Stage 1 Architect",
                    agent_with_usage,
                    SimpleNamespace(stop_reason=halt),
                    agent_config.ARCHITECT_BUDGET,
                )
            self.assertEqual(res, halt)
            self.assertIn(halt.value, buf.getvalue())

        # Defensive behavior on mocks lacking .stop_reason or .conversation
        self.assertIsNone(agent_config.inspect_turn_outcome("Plain Mock", SimpleNamespace(), SimpleNamespace()))

    def test_arch_budget_halt_stops_stage1_5_and_skips_stage1_6_repairs(self):
        import asyncio
        from google.antigravity.types import StopReason
        import agent_config
        import main as writer_main

        class _StopBeforeStage2(Exception):
            pass

        outline_initial = load_fixture_outline().model_copy(deep=True)
        outline_initial.setting.window_wall = "west"
        outline_partial = load_fixture_outline().model_copy(deep=True)
        outline_partial.setting.window_wall = "west"

        failing_audit = CausalAudit(
            fair_play_clue_placement=make_audit_item("PASS"),
            physical_plausibility=make_audit_item("FAIL", "pipe conduction is invented"),
            alibi_contradiction_integrity=make_audit_item("PASS"),
            character_agency_and_motivation=make_audit_item("PASS"),
            contradictions=[],
            summary="needs work",
            passed=False,
        )

        recorded_budgets: dict[str, object] = {}
        arch_agents: list[FakeArchitectAgent] = []

        def fake_create_agent_config(**kwargs):
            schema = kwargs.get("response_schema")
            if schema is StoryOutline:
                recorded_budgets["architect"] = kwargs.get("budget_config")
                return "architect"
            if schema is CausalAudit:
                recorded_budgets["causal"] = kwargs.get("budget_config")
                return "causal"
            return f"unexpected:{schema}"

        def fake_create_agent(cfg):
            if cfg == "architect":
                agent = FakeArchitectAgent(
                    [],
                    responses=[outline_initial, outline_partial],
                    stop_reasons=[StopReason.UNSPECIFIED, StopReason.MAX_TOTAL_TOKENS_EXCEEDED],
                )
                arch_agents.append(agent)
                return agent
            if cfg == "causal":
                return FakeArchitectAgent([], responses=[failing_audit], stop_reasons=[StopReason.UNSPECIFIED])
            raise AssertionError(f"Unexpected config: {cfg}")

        def fake_compile_nss_header(*args, **kwargs):
            raise _StopBeforeStage2()

        sessions_dir = os.path.join(WRITER_DIR, "sessions")
        before = set(os.listdir(sessions_dir)) if os.path.isdir(sessions_dir) else set()
        try:
            with mock.patch.object(writer_main, "create_agent_config", fake_create_agent_config), \
                 mock.patch.object(writer_main, "create_agent", fake_create_agent), \
                 mock.patch.object(writer_main, "compile_nss_header", fake_compile_nss_header), \
                 mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
                 mock.patch("builtins.print"):
                with self.assertRaises(_StopBeforeStage2):
                    asyncio.run(
                        writer_main.run_pipeline(
                            "open_line",
                            "PREMISE",
                            auto_complete=True,
                            set_id="fbi_listening_post",
                        )
                    )
        finally:
            for name in set(os.listdir(sessions_dir)) - before:
                shutil.rmtree(os.path.join(sessions_dir, name))

        self.assertEqual(recorded_budgets["architect"], agent_config.ARCHITECT_BUDGET)
        self.assertEqual(recorded_budgets["causal"], agent_config.SINGLE_TURN_BUDGET)
        self.assertEqual(len(arch_agents), 1)
        # Only Stage 1 initial + Stage 1.5 repair (Stage 1.6 window repair skipped after halt)
        self.assertEqual(len(arch_agents[0].prompts), 2)

    def test_writer_budget_halt_stops_stage3_retries_and_skips_save_nudge(self):
        import asyncio
        from google.antigravity.types import StopReason
        import agent_config
        import main as writer_main

        outline_clean = load_fixture_outline().model_copy(deep=True)
        outline_clean.setting.window_wall = None
        outline_clean.coverage = None

        passing_audit = CausalAudit(
            fair_play_clue_placement=make_audit_item("PASS"),
            physical_plausibility=make_audit_item("PASS"),
            alibi_contradiction_integrity=make_audit_item("PASS"),
            character_agency_and_motivation=make_audit_item("PASS"),
            contradictions=[],
            summary="ok",
            passed=True,
        )

        # 1. Interactive mode (auto_complete=False) leaves writer_config budget_config=None
        interactive_writer_budgets: list[object] = []

        class _StopInteractiveWriter(Exception):
            pass

        def interactive_cfg(**kwargs):
            if "tools" in kwargs:
                interactive_writer_budgets.append(kwargs.get("budget_config"))
                return "writer"
            if kwargs.get("response_schema") is StoryOutline:
                return "architect"
            if kwargs.get("response_schema") is CausalAudit:
                return "causal"
            return "other"

        def interactive_agent(cfg):
            if cfg == "architect":
                return FakeArchitectAgent([], responses=[outline_clean])
            if cfg == "causal":
                return FakeArchitectAgent([], responses=[passing_audit])
            if cfg == "writer":
                raise _StopInteractiveWriter()
            raise AssertionError(cfg)

        sessions_dir = os.path.join(WRITER_DIR, "sessions")
        before = set(os.listdir(sessions_dir)) if os.path.isdir(sessions_dir) else set()
        try:
            with mock.patch.object(writer_main, "create_agent_config", interactive_cfg), \
                 mock.patch.object(writer_main, "create_agent", interactive_agent), \
                 mock.patch.object(writer_main, "create_tools", lambda sdir, gid: []), \
                 mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
                 mock.patch("builtins.print"):
                with self.assertRaises(_StopInteractiveWriter):
                    asyncio.run(
                        writer_main.run_pipeline(
                            "open_line",
                            "PREMISE",
                            auto_complete=False,
                            set_id="fbi_listening_post",
                            skip_dialogue_polish=True,
                        )
                    )
        finally:
            for name in set(os.listdir(sessions_dir)) - before:
                shutil.rmtree(os.path.join(sessions_dir, name))

        self.assertEqual(interactive_writer_budgets, [None])

        # 2. Auto-complete mode wires WRITER_AUTO_BUDGET and halts Stage 3 retry without write_screenplay nudge
        auto_writer_budgets: list[object] = []
        writer_agents: list[FakeArchitectAgent] = []
        captured_session_dirs: list[str] = []

        class _WriterTestAgent(FakeArchitectAgent):
            async def chat(self, prompt: str):
                idx = len(self.prompts)
                resp = await super().chat(prompt)
                if idx == 0 and captured_session_dirs:
                    with open(os.path.join(captured_session_dirs[-1], "draft.nss.md"), "w", encoding="utf-8") as df:
                        df.write(MINIMAL_BODY)
                return resp

        def auto_cfg(**kwargs):
            if "tools" in kwargs:
                auto_writer_budgets.append(kwargs.get("budget_config"))
                return "writer"
            if kwargs.get("response_schema") is StoryOutline:
                return "architect"
            if kwargs.get("response_schema") is CausalAudit:
                return "causal"
            return "other"

        def auto_agent(cfg):
            if cfg == "architect":
                return FakeArchitectAgent([], responses=[outline_clean])
            if cfg == "causal":
                return FakeArchitectAgent([], responses=[passing_audit])
            if cfg == "writer":
                agent = _WriterTestAgent(
                    [],
                    responses=["Draft written.", "Partial fix..."],
                    stop_reasons=[StopReason.UNSPECIFIED, StopReason.MAX_MODEL_CALLS_EXCEEDED],
                )
                writer_agents.append(agent)
                return agent
            raise AssertionError(cfg)

        def fake_create_tools(sdir, gid):
            captured_session_dirs.append(sdir)
            return []

        async def fake_verify_script(*args, **kwargs):
            return VerificationResult(
                passed=False,
                lint_passed=False,
                body_lint_diagnostics=[LintDiagnostic("E001", "error", "@NOBODY", 1, "undeclared")],
            )

        before = set(os.listdir(sessions_dir)) if os.path.isdir(sessions_dir) else set()
        try:
            with mock.patch.object(writer_main, "create_agent_config", auto_cfg), \
                 mock.patch.object(writer_main, "create_agent", auto_agent), \
                 mock.patch.object(writer_main, "create_tools", fake_create_tools), \
                 mock.patch.object(writer_main, "verify_script", fake_verify_script), \
                 mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
                 mock.patch("builtins.print"):
                result = asyncio.run(
                    writer_main.run_pipeline(
                        "open_line",
                        "PREMISE",
                        auto_complete=True,
                        set_id="fbi_listening_post",
                        skip_dialogue_polish=True,
                    )
                )
        finally:
            for name in set(os.listdir(sessions_dir)) - before:
                shutil.rmtree(os.path.join(sessions_dir, name))

        self.assertEqual(auto_writer_budgets, [agent_config.WRITER_AUTO_BUDGET])
        self.assertEqual(len(writer_agents), 1)
        # Stage 2A draft + Stage 3 retry #1 only (no write_screenplay save nudge, no retry #2)
        self.assertEqual(len(writer_agents[0].prompts), 2)
        self.assertIsNone(result["final_script_path"])


def load_new_set_outline() -> StoryOutline:
    """Second Bell rerun outline: a NEW set (missing_set_spec) with trope, preset, kits and prop roles."""
    with open(os.path.join(WRITER_DIR, "fixtures", "second_bell_new_set_outline.json"), encoding="utf-8") as f:
        return StoryOutline.model_validate(json.load(f))


NEW_SET_BODY = """>> opening | part: 1
  blocking:
    @DANA: {console_desk_zone} seated, listening

@DANA listens at {console_desk_zone} beside the $SPEAKERPHONE.

FADE OUT.
"""


class TestSetSpecRoundTrip(unittest.TestCase):
    """Follow-up: Overlord fields and prop roles from missing_set_spec survive into the NSS header,
    so `cli.ts compile-set-spec` reproduces them."""

    def test_header_declares_set_spec_fields(self):
        header = compile_nss_header(load_new_set_outline(), {"genre_id": "open_line"}, load_catalog_sets())
        self.assertIn("cinematic_trope: fbi_wiretap_listening_post\n", header)
        self.assertIn("lighting_preset: fbi_listening_post\n", header)
        self.assertIn("dressing_kits: listening_post_suite, venetian_blinds, surveillance_corkboard, cable_run_bundle\n", header)
        self.assertIn("compatible_archetypes: monologue_solo, office_desk_2p, threshold_2p\n", header)

    def test_catalog_set_header_has_no_set_spec_fields(self):
        header = compile_nss_header(load_fixture_outline(), {"genre_id": "open_line"}, load_catalog_sets())
        self.assertNotIn("cinematic_trope:", header)
        self.assertNotIn("dressing_kits:", header)

    @unittest.skipUnless(shutil.which("npx"), "npx not available")
    def test_compile_set_spec_reproduces_architect_spec(self):
        outline = load_new_set_outline()
        header = compile_nss_header(outline, {"genre_id": "open_line"}, load_catalog_sets())
        with tempfile.TemporaryDirectory() as tmp:
            script_path = os.path.join(tmp, "script.nss.md")
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(f"{header.strip()}\n\n{NEW_SET_BODY}")
            res = subprocess.run(
                ["npx", "tsx", "scripts/generator/cli.ts", "compile-set-spec", script_path],
                cwd=WORKSPACE_DIR, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60,
            )
        self.assertEqual(res.returncode, 0, res.stderr)
        spec = json.loads(res.stdout)
        architect = outline.setting.missing_set_spec
        self.assertEqual(spec["cinematic_trope"], architect.cinematic_trope)
        self.assertEqual(spec["lighting_preset"], architect.lighting_preset)
        self.assertEqual(spec["dressing_kits"], architect.dressing_kits)
        self.assertEqual(spec["compatible_archetypes"], architect.compatible_archetypes)
        expected_roles = {hp.id.lstrip("$"): hp.role for hp in architect.hero_props}
        self.assertEqual({hp["id"]: hp.get("role") for hp in spec["hero_props"]}, expected_roles)


class TestAutoCompleteExitCode(unittest.TestCase):
    """Fix 2: --auto-complete exits non-zero when no final script was exported."""

    def _run_main_with_result(self, result):
        import main as writer_main

        async def fake_pipeline(**kwargs):
            return result

        argv = ["main.py", "--genre", "open_line", "--prompt", "x", "--auto-complete"]
        with mock.patch.object(writer_main, "run_pipeline", fake_pipeline), mock.patch.object(sys, "argv", argv):
            writer_main.main()

    def test_exits_1_when_auto_approval_was_blocked(self):
        with self.assertRaises(SystemExit) as ctx:
            self._run_main_with_result({"final_script_path": None})
        self.assertEqual(ctx.exception.code, 1)

    def test_returns_normally_when_script_was_exported(self):
        self._run_main_with_result({"final_script_path": "/tmp/x.nss.md"})


ARCHETYPE_MANIFEST_PATH = os.path.join(WORKSPACE_DIR, "blender", "archetype_manifest.json")
SOLO_WINDOW_BODY = """>> opening | part: 1
  blocking:
    @DANA: {console_zone} seated, listening

@DANA listens at {console_zone} beside the $SPEAKERPHONE.

FADE OUT.
"""


def load_solo_window_outline() -> StoryOutline:
    """Second Bell 12:54 outline: a 1-on-camera story whose new set listed two 2-actor archetypes in a 4.5x5m room."""
    with open(os.path.join(WRITER_DIR, "fixtures", "second_bell_solo_window_set_outline.json"), encoding="utf-8") as f:
        return StoryOutline.model_validate(json.load(f))


def load_archetype_manifest() -> dict:
    with open(ARCHETYPE_MANIFEST_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


class TestNewSetArchetypeAlignment(unittest.TestCase):
    """Set-build fix 1: unfillable archetypes are dropped and the room is sized for the kept ones,
    so Project Overlord no longer silently grows a 'cramped' 4.5x5m room to 6x7m."""

    def test_two_actor_archetypes_dropped_and_room_sized_for_monologue(self):
        outline = load_solo_window_outline()
        manifest = load_archetype_manifest()
        notes = align_new_set_spec_with_archetypes(outline, manifest)
        spec = outline.setting.missing_set_spec
        self.assertEqual(spec.compatible_archetypes, ["monologue_solo"])
        self.assertEqual(spec.dimensions_m, [float(d) for d in manifest["monologue_solo"]["room_size_m"][:2]] + [3.0])
        self.assertEqual(len(notes), 2)
        self.assertIn("office_desk_2p", notes[0])
        self.assertIn("[4.5, 5.0, 3.0]", notes[1])

    def test_alignment_is_idempotent(self):
        outline = load_solo_window_outline()
        manifest = load_archetype_manifest()
        align_new_set_spec_with_archetypes(outline, manifest)
        self.assertEqual(align_new_set_spec_with_archetypes(outline, manifest), [])

    def test_catalog_set_is_untouched(self):
        outline = load_fixture_outline()
        self.assertEqual(align_new_set_spec_with_archetypes(outline, load_archetype_manifest()), [])

    def test_missing_manifest_is_a_no_op(self):
        outline = load_solo_window_outline()
        self.assertEqual(align_new_set_spec_with_archetypes(outline, {}), [])
        self.assertEqual(outline.setting.missing_set_spec.dimensions_m, [4.5, 5.0, 3.0])


class TestLightingStatesHeader(unittest.TestCase):
    """Set-build fix 3: time-of-day lighting states travel from the outline through NSS into set_spec.json."""

    STATES = [
        LightingStateSpec(id="dusk_amber", window_kelvin=3200, exterior="dusk"),
        LightingStateSpec(id="Blue Hour", window_kelvin=6500, exterior="dusk"),
        LightingStateSpec(id="sodium_night", window_kelvin=2100, exterior="night"),
    ]

    def _outline(self) -> StoryOutline:
        outline = load_solo_window_outline()
        outline.setting.missing_set_spec.lighting_states = list(self.STATES)
        return outline

    def test_header_declares_lighting_states_and_plain_palette(self):
        header = compile_nss_header(self._outline(), {"genre_id": "open_line"}, load_catalog_sets())
        self.assertIn(
            "lighting_states:\n  dusk_amber: 3200K, dusk\n  blue_hour: 6500K, dusk\n  sodium_night: 2100K, night\n", header
        )
        self.assertIn("  palette: warm_amber_dusk, cobalt_blue_hour, sodium_vapor_orange, oscilloscope_cyan_green\n", header)

    def test_invalid_exterior_is_rejected_by_schema(self):
        with self.assertRaises(ValidationError):
            LightingStateSpec(id="x", window_kelvin=3200, exterior="twilight")

    @unittest.skipUnless(shutil.which("npx"), "npx not available")
    def test_lighting_states_lint_and_round_trip(self):
        header = compile_nss_header(self._outline(), {"genre_id": "open_line"}, load_catalog_sets())
        script_text = f"{header.strip()}\n\n{SOLO_WINDOW_BODY}"
        result = run_linter_json(script_text)
        self.assertEqual([d for d in result["diagnostics"] if d["severity"] == "error"], [])
        with tempfile.TemporaryDirectory() as tmp:
            script_path = os.path.join(tmp, "script.nss.md")
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(script_text)
            res = subprocess.run(
                ["npx", "tsx", "scripts/generator/cli.ts", "compile-set-spec", script_path],
                cwd=WORKSPACE_DIR, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60,
            )
        self.assertEqual(res.returncode, 0, res.stderr)
        spec = json.loads(res.stdout)
        self.assertEqual(spec["lighting_states"], [
            {"id": "dusk_amber", "window_kelvin": 3200, "exterior": "dusk"},
            {"id": "blue_hour", "window_kelvin": 6500, "exterior": "dusk"},
            {"id": "sodium_night", "window_kelvin": 2100, "exterior": "night"},
        ])
        self.assertIsInstance(spec["lighting"]["palette"], str)
        self.assertNotIn("[", spec["lighting"]["palette"])


SECOND_BELL_SCRIPT_PATH = os.path.join(
    WRITER_DIR, "output", "open_line_20261103_154819", "second_bell.nss.md"
)
SECOND_BELL_OUTLINE_PATH = os.path.join(
    WRITER_DIR, "output", "open_line_20261103_154819", "outline.json"
)


class TestBodyCoverageCompliance(unittest.TestCase):
    """Deterministic body-level shot coverage verification against == COVERAGE ==."""

    def test_catches_missing_shot_count_and_missing_subject_ecu_in_second_bell(self):
        with open(SECOND_BELL_SCRIPT_PATH, "r", encoding="utf-8") as f:
            script_text = f.read()
        issues = verify_coverage_compliance(script_text)
        joined = "\n".join(issues)
        self.assertEqual(len(issues), 2, f"Expected 2 coverage issues, got: {issues}")
        self.assertIn("[COVERAGE_MIN_SHOTS]", joined)
        self.assertIn("found only 14 shot(s) on @DANA (19 total explicit shots including 5 prop insert(s))", joined)
        self.assertIn("[COVERAGE_SHOT_SIZES]", joined)
        self.assertIn("Missing required shot size(s) on @DANA: ECU", joined)
        self.assertIn("ECU was only used on props", joined)

    def test_passes_when_all_24_shots_and_sizes_heights_orientations_target_subject(self):
        cov = CoverageSpec(
            subject="@DANA",
            min_shots=6,
            shot_sizes=["WS", "MS", "MCU", "CU", "ECU"],
            heights=["eye_level", "low", "high"],
            orientations=["frontal", "profile", "three_quarter_back"],
        )
        body = "\n\n".join([
            "WS, high angle, frontal on @DANA seated at the {console_zone}.",
            "MS, eye_level, profile on @DANA turning toward the {window_zone}.",
            "MCU, low angle, three_quarter_back on @DANA rising from the {console_zone}.",
            "CU, eye_level, frontal on @DANA listening to the $SPEAKERPHONE.",
            "ECU, low angle, profile on @DANA as the pale scar through her left eyebrow tightens.",
            "CU, high angle, three_quarter_back on @DANA reaching for the $MUTE_SWITCH_BOX.",
            "INSERT SHOT — ECU on the $WAVEFORM_MONITOR: twin spikes align.",
        ])
        self.assertEqual(verify_coverage_compliance(body, cov), [])


class TestExpositionAndProseLinter(unittest.TestCase):
    """Deterministic exposition, unit-consistency, and prose-hygiene linter."""

    def test_catches_second_bell_exposition_and_prose_issues(self):
        with open(SECOND_BELL_SCRIPT_PATH, "r", encoding="utf-8") as f:
            script_text = f.read()
        issues = lint_exposition_and_prose(script_text)
        joined = "\n".join(issues)
        self.assertIn("[PRODUCTION_STORY_CONFLICT]", joined)
        self.assertIn("[EXPOSITION_MUTED_NARRATION]", joined)
        self.assertIn("[EXPOSITION_NUMBER_RECAP]", joined)
        self.assertIn("[PROSE_MIXED_UNITS]", joined)
        self.assertIn("[PROSE_META_JARGON]", joined)
        self.assertIn("Z-axis", joined)
        self.assertIn("Kelvin", joined)

    def test_clean_dramatic_prose_passes_with_zero_issues(self):
        clean_script = """Title: TEST
Format: NoosphereScreenplay v0.2
Genre: open_line

/*== CAST ==
@DANA
dna: 35-year-old negotiator in a charcoal blazer and a silver single-ear headset leaving her left ear uncovered.
voice: dana.wav
== SETS ==
#ROOM
slug: INT. ROOM - NIGHT
set_id: room
desc: Alistening post with slatted venetian blinds that never reflect the room.
==*/

#ROOM

Warm amber dusk filters through the angled slats of the {window_zone}.

>> beat_1 | part: 1 | axis: DANA<->$SPEAKERPHONE | a_side: east
  blocking:
    @DANA: {console_zone} seated, listening

WS, high angle, frontal on @DANA seated at the {console_zone}. Outside, the cathedral bells toll six times.

VANCE
(through speaker)
Two blocks south, Dana. Count the seconds like thunder.

@DANA flips the $MUTE_SWITCH_BOX and steadies her breathing, her thumb brushing the scar on her eyebrow.

DANA
(into secondary earpiece)
Keep the trace running. He wants me on this line.

FADE OUT.
"""
        self.assertEqual(lint_exposition_and_prose(clean_script), [])

    def test_catches_magic_waveform_hash_stamp_and_skipped_eight_oclock_bell(self):
        flawed = """Title: TEST
Format: NoosphereScreenplay v0.2
Genre: open_line

/*== CAST ==
@DANA
dna: Negotiator with single-ear headset.
voice: dana.wav
== SETS ==
#ROOM
slug: INT. ROOM - NIGHT
set_id: room
desc: Listening post.
==*/

#ROOM

St. Jude's Cathedral tolls six o'clock.
The seven o'clock bell tolls outside.
INSERT SHOT: The $WAVEFORM_MONITOR flags the incoming voice clip with an archive hash stamp from forty-eight hours ago.
St. Jude's Cathedral begins to toll nine o'clock.
FADE OUT.
"""
        issues = lint_exposition_and_prose(flawed)
        joined = "\n".join(issues)
        self.assertIn("[PROSE_MAGIC_FORENSICS]", joined)
        self.assertIn("[TIMELINE_MISSING_BELL]", joined)


class TestPromptSplittingAndProductionConflicts(unittest.TestCase):
    """Prompt premise vs TEST FOCUS splitting and production-story conflict resolution."""

    def test_splits_premise_and_test_focus(self):
        raw = "Second Bell: cathedral bells ring on the hour. TEST FOCUS: one on-screen character across 24 shots."
        premise, focus = split_prompt_and_test_focus(raw)
        self.assertEqual(premise, "Second Bell: cathedral bells ring on the hour.")
        self.assertEqual(focus, "one on-screen character across 24 shots.")

    def test_detects_and_repairs_dual_ear_headset_and_open_blinds(self):
        with open(SECOND_BELL_OUTLINE_PATH, "r", encoding="utf-8") as f:
            outline = StoryOutline.model_validate(json.load(f))
        outline.characters[0].dna = "Negotiator wearing a sleek silver dual-ear over-ear broadcast headset with silver earcups covering both ears."
        outline.parts[3].dramatic_goal += " The blinds are open at night in the lit room."

        conflicts = find_production_story_conflicts(
            outline, "The negotiator hears bells through her window. No reflections showing another person."
        )
        self.assertEqual(len(conflicts), 2)
        self.assertTrue(any("covering both ears" in c for c in conflicts))
        self.assertTrue(any("no reflections" in c for c in conflicts))

        notes = resolve_production_story_conflicts(outline, "The negotiator hears bells through her window.")
        self.assertEqual(len(notes), 1)
        self.assertNotIn("covering both ears", outline.characters[0].dna)
        self.assertIn("single", outline.characters[0].dna.lower())


class TestCleanScreenplayLayer(unittest.TestCase):
    """Stripped human-readable screenplay view (.clean.md)."""

    def test_renders_clean_screenplay_without_boneyard_sigils_or_telemetry(self):
        with open(SECOND_BELL_SCRIPT_PATH, "r", encoding="utf-8") as f:
            script_text = f.read()
        clean = render_clean_screenplay(script_text)
        self.assertIn("INT. COVERT NEGOTIATION LISTENING POST - DUSK TO NIGHT", clean)
        self.assertNotIn("/*==", clean)
        self.assertNotIn("> >", clean)
        self.assertNotIn("blocking:", clean)
        self.assertNotIn("@DANA", clean)
        self.assertNotIn("$WAVEFORM_MONITOR", clean)
        self.assertNotIn("{console_zone}", clean)
        self.assertNotIn("along the Z-axis", clean)
        self.assertNotIn("3200K", clean)
        self.assertIn("DANA", clean)
        self.assertIn("VANCE", clean)

    def test_converts_shot_callouts_and_numbered_props_into_grammatical_sentences(self):
        sample = """Title: SECOND BELL
/*== SETS ==
#POST
slug: INT. LISTENING POST - NIGHT
set_id: post
desc: Covert post.
==*/
#POST

#POST

On the {console_desk_zone}, the stained rim of $COFFEE_CUP_2 sits beside $COFFEE_CUP_1. An empty, dented $COFFEE_CUP_3 lies on its side.
CU, low angle, profile on @DANA as she steadies her breathing at the {console_desk_zone}.
ECU, eye_level, frontal on @DANA — the pale vertical scar bisecting her left eyebrow catches the warm amber dusk.
ECU, eye_level, frontal on @DANA in the darkened {console_desk_zone}—razor-thin sodium-orange slashes cut across her scarred eyes.
"""
        clean = render_clean_screenplay(sample)
        self.assertEqual(clean.count("INT. LISTENING POST - NIGHT"), 1)
        self.assertIn("the stained rim of the second coffee cup sits beside the first coffee cup.", clean)
        self.assertIn("An empty, dented coffee cup lies on its side.", clean)
        self.assertIn("Dana steadies her breathing at the console desk.", clean)
        self.assertIn("The pale vertical scar bisecting Dana's left eyebrow catches the warm amber dusk.", clean)
        self.assertIn("In the darkened console desk, razor-thin sodium-orange slashes cut across Dana's scarred eyes.", clean)

    def test_left_handed_coffee_fixes_coverage_posture_voice_and_clean_prose(self):
        # 1. INSERT in == COVERAGE == is satisfied by INSERT SHOT lines without inflating subject shot counts
        nss_cov = """/*== COVERAGE ==
min_shots: 2
shot_sizes: MS, OTS, INSERT
heights: eye_level
orientations: three_quarter_front, profile
==*/
#KITCHEN
MS, eye_level angle, three_quarter_front two-shot on @FINCH and @JULIAN: @FINCH and @JULIAN face off.
OTS, eye_level angle, profile on @FINCH: @FINCH points at the mug.
INSERT SHOT: $MUG_CLARA sits on the counter.
"""
        self.assertEqual(verify_coverage_compliance(nss_cov), [])

        # 2. Catalog zone posture does not misclassify standing_over_seated as seated
        self.assertEqual(
            _resolve_catalog_zone_posture(
                "island_prep_side",
                ["working_at_counter", "face_to_face_OTS_2P", "standing_over_seated", "single_close"],
            ),
            "standing",
        )
        self.assertEqual(
            _resolve_catalog_zone_posture(
                "island_seating_side",
                ["seated", "face_to_face_OTS_2P", "single_close"],
            ),
            "seated",
        )

        # 3. Voice filename sanitization prevents prose..wav
        slug, vp = _sanitize_voice_filename(
            "Raspy, warm, unhurried working-class baritone with a hesitant upward inflection on questions.",
            "@FINCH",
            "male",
            "50s",
        )
        self.assertEqual(slug, "male_50s_baritone_finch.wav")
        self.assertNotIn("..wav", slug)
        self.assertIn("Raspy, warm", vp)

        # 4. Clean screenplay strips eye_level angle / two-shot prefixes, formats $MUG_CLARA, strips at_, and deduplicates @CHAR
        sample_lhc = """Title: LEFT-HANDED COFFEE
/*== CAST ==
@JULIAN
sex: male
== SETS ==
#KITCHEN
slug: INT. VANCE HOUSE KITCHEN - MORNING
==*/
#KITCHEN
MS, eye_level angle, three_quarter_front two-shot on @FINCH and @JULIAN: @FINCH stands at the {at_stove_zone} while @JULIAN guards $MUG_CLARA and $MUG_JULIAN.
OTS, eye_level angle, profile on @JULIAN: @JULIAN's jaw clenches as @JULIAN raises his right arm.
"""
        clean_lhc = render_clean_screenplay(sample_lhc)
        self.assertNotIn("Angle,", clean_lhc)
        self.assertNotIn("two-shot", clean_lhc)
        self.assertNotIn("at stove", clean_lhc)
        self.assertIn("Finch stands at the stove while Julian guards Clara's mug and Julian's mug.", clean_lhc)
        self.assertIn("Julian's jaw clenches as he raises his right arm.", clean_lhc)

    def test_oral_history_fixes_contradiction_gate_backticks_graphics_and_motifs(self):
        # 1. LogicAudit sets passed=False on MAJOR contradictions, while MINOR contradictions stay non-blocking warnings
        audit_with_major = LogicAudit(
            fair_play=make_audit_item("PASS"),
            plausibility=make_audit_item("PASS"),
            contradictions=[Contradiction(description="Bank stub surprise contradicts having stamped it", severity="MAJOR")],
            summary="Major contradiction found",
            passed=True,
        )
        self.assertFalse(audit_with_major.passed)

        audit_with_minor = LogicAudit(
            fair_play=make_audit_item("PASS"),
            plausibility=make_audit_item("PASS"),
            contradictions=[Contradiction(description="Slight pause before lifting folder", severity="MINOR")],
            summary="Minor note only",
            passed=True,
        )
        self.assertTrue(audit_with_minor.passed)

        # 2. normalize_entity_name strips trailing underscores caused by closing parentheses
        self.assertEqual(
            normalize_entity_name("DOCUMENTARY INTERVIEW SETUPS (MAINE / SAN DIEGO)", prefix="#"),
            "#DOCUMENTARY_INTERVIEW_SETUPS_MAINE_SAN_DIEGO",
        )

        # 3. render_clean_screenplay unwraps backticked sigils, converts ^GRAPHICS / &MOTIFS / >RECALL, and keeps determiners after prepositions
        sample_oh = """Title: FINISH EACH OTHER'S
/*== SETS ==
#STUDIO
slug: INT. DOCUMENTARY INTERVIEW SETUPS - DAY
==*/
#STUDIO
Cold daylight filters into the Maine loft around `{net_loft_bench_zone}`, where `$WINCH_LOGBOOK` sits closed.
`^LOWER_THIRD_CAL` appears as `@INTERVIEWER` speaks and `@CAL` grips `$TARRED_LANYARD`.
>RECALL: `&BRONZE_PAWL` cuts to `&TIMESTAMP_PUNCH` slamming down as `^CLOSING_CARD` fades in.
"""
        clean_oh = render_clean_screenplay(sample_oh)
        self.assertNotIn("`", clean_oh)
        self.assertNotIn("^LOWER_THIRD", clean_oh)
        self.assertNotIn("&BRONZE_PAWL", clean_oh)
        self.assertNotIn(">RECALL:", clean_oh)
        self.assertIn("around the net loft bench, where the winch logbook sits closed.", clean_oh)
        self.assertIn("An on-screen lower third appears as the interviewer speaks and Cal grips the tarred lanyard.", clean_oh)
        self.assertIn("Flashback montage: the bronze pawl cuts to the timestamp punch slamming down as a closing title card fades in.", clean_oh)

    def test_standing_toast_fixes_person_object_props_zones_and_stacked_inserts(self):
        sample_toast = """Title: THE STANDING TOAST
/*== CAST ==
@JULIAN
sex: male
@MARA
sex: female
== SETS ==
#DINING
slug: INT. UPSCALE INTIMATE RESTAURANT - NIGHT
==*/
#DINING
WS, eye_level, profile two-shot on @JULIAN and @MARA: @JULIAN sits at the {table_seat_n_zone} across from @MARA at the {table_seat_s_zone}, lifting the $WINE_BOTTLE while empty {bar_stool_1_zone} and the {maitred_zone} sit in the background.
INSERT: ECU on the rim of $MARA_GOBLET. The silver filigree band gleams.
INSERT: ECU on $MARA_PHONE screen displaying an incoming calendar alert.
@MARA sets $MARA_PHONE on her $LINEN_NAPKIN and raises her $MARA_GOBLET toward $JULIAN_GOBLET.
"""
        clean_toast = render_clean_screenplay(sample_toast)
        self.assertNotIn("the the", clean_toast.lower())
        self.assertNotIn("her the", clean_toast.lower())
        self.assertNotIn("table seat n", clean_toast.lower())
        self.assertNotIn("bar stool 1", clean_toast.lower())
        self.assertNotIn("ECU on", clean_toast)
        self.assertIn("Julian sits at the north table chair across from Mara at the south table chair, lifting the wine bottle while the empty bar stool and the maître d' stand sit in the background.", clean_toast)
        self.assertIn("On the rim of Mara's goblet, the silver filigree band gleams.", clean_toast)
        self.assertIn("Mara's phone screen displays an incoming calendar alert.", clean_toast)
        self.assertIn("Mara sets her phone on her linen napkin and raises her goblet toward Julian's goblet.", clean_toast)

    def test_hard_water_fixes_entity_slug_letter_props_postfix_modifiers_and_close_on(self):
        # 1. normalize_entity_name strips possessive 's and compile_nss_header does not truncate hyphenated slug words
        self.assertEqual(
            normalize_entity_name("CLARA VANCE'S OPEN-PLAN APARTMENT", prefix="#"),
            "#CLARA_VANCE_OPEN_PLAN_APARTMENT",
        )

        # 2. Clean screenplay formats _A/_B props, postfix modifiers ($KETTLE_LID_ORIGINAL), hyphenated adjectives, CLOSE ON fragments, and door_zone
        sample_hw = """Title: HARD WATER
/*== CAST ==
@COLSON
sex: female
@JULIAN
sex: male
== SETS ==
#CLARA_VANCE_OPEN_PLAN_APARTMENT
slug: INT. CLARA VANCE'S OPEN-PLAN APARTMENT - NIGHT
==*/
#CLARA_VANCE_OPEN_PLAN_APARTMENT
@JULIAN sits beside a porcelain $TEA_MUG_B while @COLSON squints at $TEA_MUG_B.
INSERT SHOT: Beside the $ELECTRIC_KETTLE sits the $KETTLE_LID_ORIGINAL next to a clean glass-and-steel $SPARE_INFUSER_LID.
CLOSE ON: The underside of the $SPARE_INFUSER_LID after normal tea-making—beaded with clear liquid droplets.
CLOSE ON: The underside of the $SPARE_INFUSER_LID—where the dry radiant heat has flash-baked the droplets into a ring identical to the $KETTLE_LID_ORIGINAL.
@COLSON pulls open the heavy door at the {door_zone}.
"""
        clean_hw = render_clean_screenplay(sample_hw)
        self.assertNotIn("tea mug b", clean_hw.lower())
        self.assertNotIn("kettle lid original", clean_hw.lower())
        self.assertNotIn("glass-and-steel the", clean_hw.lower())
        self.assertNotIn("door at the door", clean_hw.lower())
        self.assertIn("Julian sits beside a porcelain tea mug while Colson squints at the tea mug.", clean_hw)
        self.assertIn("Beside the electric kettle sits the original kettle lid next to a clean glass-and-steel spare infuser lid.", clean_hw)
        self.assertIn("The underside of the spare infuser lid after normal tea-making is beaded with clear liquid droplets.", clean_hw)
        self.assertIn("On the underside of the spare infuser lid, the dry radiant heat has flash-baked the droplets into a ring identical to the original kettle lid.", clean_hw)
        self.assertIn("Colson pulls open the heavy front door.", clean_hw)

    def test_seating_chart_fixes_deus_ex_machina_prop_duplicates_ensemble_and_clean_layer(self):
        # 1. CausalAudit forces passed=False whenever any audit item has status='FAIL'
        causal_with_fail = CausalAudit(
            fair_play_clue_placement=make_audit_item("PASS"),
            physical_plausibility=make_audit_item("PASS"),
            alibi_contradiction_integrity=make_audit_item("FAIL", "Hospital timeline contradicts morning-after claim"),
            character_agency_and_motivation=make_audit_item("PASS"),
            dramatic_turn_progression=make_audit_item("PASS"),
            production_story_compatibility=make_audit_item("PASS"),
            summary="Timeline contradiction found",
            passed=True,
        )
        self.assertFalse(causal_with_fail.passed)

        # 2. lint_exposition_and_prose catches deus-ex-machina margin notes, ambiguous prop duplicates ($PEN vs $FOUNTAIN_PEN),
        #    missing per-part speakers, and insufficient multi-character group framing
        flawed_ensemble = """Title: THE SEATING CHART
/*== CAST ==
@ARTHUR
sex: male
@HELEN
sex: female
@NEIL
sex: male
@CLAIRE
sex: female
== PROPS ==
$FOUNTAIN_PEN: Vintage brass fountain pen.
$PEN: Silver signing pen.
== SETS ==
#HOUSE_DINING_ROOM
slug: INT. HOUSE DINING ROOM - DAY
==*/
#HOUSE_DINING_ROOM
>> b1 | part: 1
MCU, eye_level, frontal on @ARTHUR: @ARTHUR holds the $PEN.
ARTHUR
Sign the waiver.
>> b2 | part: 2
MCU, eye_level, frontal on @HELEN: @HELEN points at Dad's margin note: "If Arthur sits at the head of my table, check the deed."
HELEN
Look at Dad's margin note: "If Arthur sits at the head of my table, check the deed."
"""
        tf = "at least half the shots hold three or four of them in frame at once. Every character speaks in every part."
        issues = lint_exposition_and_prose(flawed_ensemble, test_focus=tf)
        joined = "\n".join(issues)
        self.assertIn("[DEUS_EX_MACHINA_NOTE]", joined)
        self.assertIn("[PROP_AMBIGUOUS_DUPLICATE]", joined)
        self.assertIn("[CAST_SPEAKING_COVERAGE]", joined)
        self.assertIn("[ENSEMBLE_GROUP_FRAMING]", joined)

        # 3. Clean screenplay handles coordinated material modifiers, person-card props, card_box, seat zones,
        #    stationary zone suppression, collective $PLACE_CARDS, bare plural adjectives, and locative INSERT SHOT 'On ...'
        sample_sc = """Title: THE SEATING CHART
/*== CAST ==
@ARTHUR
sex: male
@HELEN
sex: female
@NEIL
sex: male
@CLAIRE
sex: female
== SETS ==
#HOUSE_DINING_ROOM
slug: INT. HOUSE DINING ROOM - DAY
==*/
#HOUSE_DINING_ROOM
WS, eye_level, frontal four-shot on @ARTHUR, @HELEN, @NEIL, and @CLAIRE: Where untouched $WATER_GLASSES gleam, @ARTHUR presides in {head_seat_zone} while @HELEN sits at the {table_seat_w_zone}, @NEIL sits at the {table_seat_e_zone}, and @CLAIRE sits in {foot_seat_zone}.
INSERT, eye_level, frontal on @ARTHUR: Inside the $CARD_BOX, the brass $FOUNTAIN_PEN and glass $INK_BOTTLE rest side by side.
MS, eye_level, three_quarter_front three-shot on @HELEN, @NEIL, and @CLAIRE: @HELEN picks up her card from $PLACE_CARDS and the $EXECUTOR_WAIVER from the {table_seat_w_zone}.
OTS, eye_level, three_quarter_front on @CLAIRE with @HELEN and @NEIL in background: @ARTHUR's hand pulls a forged $ARTHUR_CARD from his pocket while @CLAIRE's thumb flips $CLAIRE_CARD over.
@NEIL sits at the {table_seat_e_zone}, pushing the forged power of attorney away.
@CLAIRE rises from {foot_seat_zone} carrying $FOUNTAIN_PEN while @ARTHUR slumps into {foot_seat_zone}.
INSERT SHOT: On the white margin of $EXECUTOR_WAIVER, the split gold nib of $FOUNTAIN_PEN leaves a line of blue contrasting against every card of the $PLACE_CARDS.
"""
        clean_sc = render_clean_screenplay(sample_sc)
        self.assertNotIn("four-shot", clean_sc)
        self.assertNotIn("three-shot", clean_sc)
        self.assertNotIn("in background:", clean_sc)
        self.assertNotIn("and glass the ink bottle", clean_sc)
        self.assertNotIn("untouched the water glasses", clean_sc)
        self.assertNotIn("in the head of the table", clean_sc)
        self.assertNotIn("into the foot of the table", clean_sc)
        self.assertNotIn("carrying fountain pen", clean_sc)
        self.assertNotIn("from the place cards", clean_sc)
        self.assertNotIn("Box's card", clean_sc)
        self.assertNotIn("head seat", clean_sc)
        self.assertNotIn("foot seat", clean_sc)
        self.assertNotIn("from the west table chair", clean_sc)
        self.assertIn("Where untouched water glasses gleam, Arthur presides at the head of the table", clean_sc)
        self.assertIn("the brass fountain pen and glass ink bottle rest side by side.", clean_sc)
        self.assertIn("Helen picks up her place card and the executor waiver from the table.", clean_sc)
        self.assertIn("Arthur's hand pulls a forged Arthur card from his pocket while Claire's thumb flips her card over.", clean_sc)
        self.assertIn("Neil pushes the forged power of attorney away.", clean_sc)
        self.assertIn("Claire rises from the foot of the table carrying the fountain pen while Arthur slumps into the chair at the foot of the table.", clean_sc)
        self.assertIn("On the white margin of the executor waiver, the split gold nib of the fountain pen leaves a line of blue contrasting against every place card.", clean_sc)

    def test_transit_ride_fixes_filename_slug_reverse_angle_mirroring_and_clean_layer(self):
        from main import sanitize_filename_slug

        # 1. sanitize_filename_slug strips colons and punctuation from output filenames
        self.assertEqual(sanitize_filename_slug("Next Stop: Clause 9B"), "next_stop_clause_9b")

        # 2. resolve_production_story_conflicts auto-populates coverage when reverse-angle mirroring is requested
        outline = load_fixture_outline()
        outline.coverage = None
        notes = resolve_production_story_conflicts(
            outline,
            "The direction of travel stays consistent: the tunnel streams the same way in each window, and reverse angles mirror it correctly.",
        )
        self.assertIsNotNone(outline.coverage)
        self.assertEqual(outline.coverage.min_shots, 8)
        self.assertIn("OTS", outline.coverage.shot_sizes)
        self.assertTrue(any("reverse-angle" in n for n in notes))

        # 3. lint_exposition_and_prose catches missing direction-of-travel mirroring and stationary axis a_side flips
        flawed_transit = """Title: NEXT STOP
/*== CAST ==
@MARA
sex: female
@JULIAN
sex: male
== SETS ==
#SUBWAY_CAR
slug: INT. SUBWAY CAR - NIGHT
==*/
#SUBWAY_CAR
>> b1 | part: 1 | axis: MARA<->JULIAN | a_side: north
  blocking:
    @MARA: {seated_w_mid_zone} seated
    @JULIAN: {holding_pole_s_zone} standing
@MARA sits on the bench.
>> b2 | part: 1 | axis: MARA<->JULIAN | a_side: west
  blocking:
    @MARA: {seated_w_mid_zone} seated
    @JULIAN: {holding_pole_s_zone} standing
@JULIAN stands at the pole.
>> b3 | part: 2 | axis: MARA<->JULIAN | a_side: east
  blocking:
    @MARA: {seated_w_mid_zone} seated
    @JULIAN: {holding_pole_s_zone} standing
@MARA looks up.
"""
        tf_transit = "The direction of travel stays consistent: the tunnel streams the same way in each window, and reverse angles mirror it correctly."
        issues = lint_exposition_and_prose(flawed_transit, test_focus=tf_transit)
        joined = "\n".join(issues)
        self.assertIn("[DIRECTION_MIRRORING_MISSING]", joined)
        self.assertIn("[AXIS_SIDE_FLIP]", joined)

        # 4. render_clean_screenplay humanizes transit bench/pole zones, multi-token character props ($MARA_HALF_SHEET),
        #    preposition 'off', comma boundaries, and INSERT SHOT / CLOSE ON fragments
        sample_tr = """Title: NEXT STOP: CLAUSE 9B
/*== CAST ==
@MARA
sex: female
@JULIAN
sex: male
== SETS ==
#SUBWAY_CAR
slug: INT. SUBWAY CAR - NIGHT
==*/
#SUBWAY_CAR
WS, eye_level, three_quarter_front two-shot on @MARA and @JULIAN: The benches at {seated_w_s_zone}, {seated_w_n_zone}, {seated_e_s_zone}, {seated_e_mid_zone}, and {seated_e_n_zone} sit completely empty, and no one stands at the far pole at {holding_pole_n_zone}.
MCU, eye_level, three_quarter_front on @MARA: @MARA sits upright on the west bench at {seated_w_mid_zone}. She grips $MARA_ENVELOPE in both hands on her lap. Across the aisle at {holding_pole_s_zone}, @JULIAN stands tall beside the vertical steel pole while his other hand holds $JULIAN_ENVELOPE.
INSERT SHOT: $MARA_ENVELOPE on @MARA's lap. Black serif print reads "FORM A-1".
CLOSE ON: $JULIAN_ENVELOPE held against @JULIAN's coat at {holding_pole_s_zone}, its crimson wax seal gleaming.
INSERT SHOT: $MARA_HALF_SHEET in @MARA's hands. It is only the bottom half of a legal bond sheet.
@JULIAN rips the crimson wax seal off $JULIAN_ENVELOPE and pulls out $JULIAN_HALF_SHEET.
MS, eye_level, profile two-shot on @MARA and @JULIAN: Remaining seated at {seated_w_mid_zone} just beside @JULIAN at {holding_pole_s_zone}, @MARA extends $MARA_HALF_SHEET until it meets $JULIAN_HALF_SHEET held low in @JULIAN's hand.
INSERT SHOT: $MARA_HALF_SHEET and $JULIAN_HALF_SHEET held inches apart across the narrow aisle.
At {holding_pole_s_zone}, @JULIAN stands frozen beside the vertical steel pole, $JULIAN_HALF_SHEET trembling in his grip, while @MARA sits steady at {seated_w_mid_zone} holding $MARA_HALF_SHEET.
"""
        clean_tr = render_clean_screenplay(sample_tr)
        self.assertNotIn("seated w", clean_tr.lower())
        self.assertNotIn("holding pole s", clean_tr.lower())
        self.assertNotIn("mara envelope", clean_tr.lower())
        self.assertNotIn("julian half sheet", clean_tr.lower())
        self.assertIn("The remaining side benches sit completely empty, and no one stands at the far north grab pole.", clean_tr)
        self.assertIn("Mara sits upright on the west bench. She grips her envelope in both hands on her lap. Across the aisle at the south grab pole, Julian stands tall beside the vertical steel pole while his other hand holds his envelope.", clean_tr)
        self.assertIn('On Mara\'s envelope in her lap, black serif print reads "FORM A-1".', clean_tr)
        self.assertIn("Julian's envelope is held against his coat, its crimson wax seal gleaming.", clean_tr)
        self.assertIn("Mara's half-sheet in her hands is only the bottom half of a legal bond sheet.", clean_tr)
        self.assertIn("Julian rips the crimson wax seal off his envelope and pulls out his half-sheet.", clean_tr)
        self.assertIn("Remaining seated just beside Julian, Mara extends her half-sheet until it meets Julian's half-sheet held low in his hand.", clean_tr)
        self.assertIn("Mara's half-sheet and Julian's half-sheet are held inches apart across the narrow aisle.", clean_tr)
        self.assertIn("Julian stands frozen beside the vertical steel pole, his half-sheet trembling in his grip, while Mara sits steady holding her half-sheet.", clean_tr)

    def test_twist_tales_multi_set_scope_linter_and_clean_layer(self):
        # 1. Verify multi-set StoryOutline compiles all 3 sets (#TWILIGHT_LIMBO_VOID, #VOSS_TAVERN_FRONT_BAR, #VOSS_TAVERN_BACK_OFFICE),
        #    character scopes (scope: series | episode), series_persists, and omits dead == MOTIFS ==
        tt_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", "twist_tales_20261105_213921")
        with open(os.path.join(tt_dir, "outline.json"), encoding="utf-8") as f:
            tt_outline = StoryOutline.model_validate_json(f.read())
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "genres", "twist_tales", "genre.json"), encoding="utf-8") as gf:
            tt_genre = json.load(gf)

        header = compile_nss_header(tt_outline, tt_genre, {})
        self.assertIn("#TWILIGHT_LIMBO_VOID", header)
        self.assertIn("#VOSS_TAVERN_FRONT_BAR", header)
        self.assertIn("#VOSS_TAVERN_BACK_OFFICE", header)
        self.assertIn("scope: series", header)
        self.assertIn("scope: episode", header)
        self.assertIn("series_persists: true", header)
        self.assertNotIn("== MOTIFS ==", header)

        # 2. lint_exposition_and_prose catches missing multi-sets, missing per-part set switches, unused motifs, and contrived blindness
        flawed_tt = """Title: CLOSING TIME
/*== CAST ==
@CURATOR
sex: male
@CLARA
sex: female
@JUDE
sex: male
== SETS ==
#VOSS_TAVERN
slug: INT. VOSS TAVERN - NIGHT
== MOTIFS ==
&FOUR_SEVENTY_FIVE
dna: Four dollars and seventy-five cents in coins.
==*/
#VOSS_TAVERN
>> p1 | part: 1
@CLARA never looks up at the $FRAMED_2016_MENU_PHOTO mounted plainly on the wall.
>> p2 | part: 2
@CLARA stands at the bar.
"""
        tf_tt = "three distinct sets with clearly different palettes. Every part visits at least two sets."
        issues_tt = lint_exposition_and_prose(flawed_tt, test_focus=tf_tt)
        joined_tt = "\n".join(issues_tt)
        self.assertIn("[MULTI_SET_MISSING]", joined_tt)
        self.assertIn("[MULTI_SET_PER_PART]", joined_tt)
        self.assertIn("[UNUSED_DECLARED_MOTIF]", joined_tt)
        self.assertIn("[CONTRIVED_BLINDNESS_EXCUSE]", joined_tt)

        # 3. Verify updated twist_tales output passes lint_exposition_and_prose with 0 issues and renders clean prose
        with open(os.path.join(tt_dir, "last_call_at_the_threshold.nss.md"), encoding="utf-8") as nf:
            tt_nss = nf.read()
        self.assertEqual(lint_exposition_and_prose(tt_nss, test_focus=tf_tt), [])

        clean_tt = render_clean_screenplay(tt_nss)
        self.assertNotIn("Pen's ledger", clean_tt)
        self.assertNotIn("At the bartender", clean_tt)
        self.assertNotIn("from the bartender", clean_tt)
        self.assertNotIn("single seated", clean_tt.lower())
        self.assertIn("holding her cash ledger and the ledger pen", clean_tt)
        self.assertIn("Behind the bar, Clara", clean_tt)
        self.assertIn("At the bar stool, Jude sits", clean_tt)
        self.assertIn("The exact change coins and the cash ledger rest on the office desk.", clean_tt)
        self.assertIn("The framed 2016 menu photo hangs on the wall above the office desk, its dark walnut double-frame catching", clean_tt)
        self.assertIn("The shot glass and pint rest at the bar counter.", clean_tt)
        self.assertIn("The framed 2016 menu photo hangs on the office desk wall.", clean_tt)


class TestAutomaticCapabilityResolution(unittest.TestCase):
    """Automatic capability constraint resolution without TEST FOCUS in --prompt."""

    def _load_genre(self, genre_id: str) -> dict:
        p = os.path.join(WRITER_DIR, "genres", genre_id, "genre.json")
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)

    def test_all_27_genres_have_capability_profile(self):
        genres_root = os.path.join(WRITER_DIR, "genres")
        genre_dirs = sorted(
            d for d in os.listdir(genres_root)
            if os.path.isdir(os.path.join(genres_root, d))
        )
        self.assertEqual(len(genre_dirs), 27)
        for gid in genre_dirs:
            cfg = self._load_genre(gid)
            self.assertEqual(cfg.get("genre_id"), gid)
            profile = cfg.get("capability_profile")
            self.assertIsInstance(profile, dict, f"{gid} missing capability_profile")
            self.assertTrue(profile.get("primary_axes"), f"{gid} missing primary_axes")
            self.assertTrue(profile.get("constraint_directives"), f"{gid} missing constraint_directives")

    def test_disambiguates_multi_axis_genres_and_enforces_constraints_without_test_focus(self):
        # 1. one_room_mystery: C2 default vs MV when kettle/boiling/crossing is in premise
        orm_cfg = self._load_genre("one_room_mystery")
        _, prod_c2, cov_c2 = resolve_automatic_capability_constraints(
            orm_cfg, premise="Left-Handed Coffee: two mugs on the table."
        )
        self.assertTrue(prod_c2.all_on_camera_speak_per_part)
        self.assertFalse(prod_c2.require_zone_shift_per_beat)
        self.assertEqual(cov_c2.min_two_shots, 4)

        _, prod_mv, _ = resolve_automatic_capability_constraints(
            orm_cfg, premise="Hard Water: the detective boils the kettle twice at the stove and crosses to the front door."
        )
        self.assertTrue(prod_mv.require_zone_shift_per_beat)
        self.assertIn("MV", prod_mv.active_axes)

        # 2. open_line: Second Bell premise triggers 24-shot full-matrix CV_LT variant without TEST FOCUS
        ol_cfg = self._load_genre("open_line")
        _, prod_ol, cov_ol = resolve_automatic_capability_constraints(
            ol_cfg, premise="Second Bell: cathedral bells ring on the hour from dusk to deep night outside her window."
        )
        self.assertIn("CV", prod_ol.active_axes)
        self.assertTrue(prod_ol.no_night_window_reflections)
        self.assertEqual(cov_ol.min_shots, 24)
        self.assertIn("ECU", cov_ol.shot_sizes)
        self.assertIn("three_quarter_back", cov_ol.orientations)

        # 3. family_ensemble & walk_and_talk & transit_ride enforce linter checks via structured specs (test_focus="")
        fe_cfg = self._load_genre("family_ensemble")
        _, prod_fe, cov_fe = resolve_automatic_capability_constraints(
            fe_cfg, premise="The Seating Chart: four siblings at the dining table."
        )
        flawed_fe = """Title: THE SEATING CHART
/*== CAST ==
@ARTHUR
sex: male
@HELEN
sex: female
@NEIL
sex: male
@CLAIRE
sex: female
== SETS ==
#HOUSE_DINING_ROOM
slug: INT. HOUSE DINING ROOM - DAY
==*/
#HOUSE_DINING_ROOM
>> b1 | part: 1
MCU, eye_level, frontal on @ARTHUR: @ARTHUR holds the card.
ARTHUR
Sit down.
"""
        fe_issues = "\n".join(
            lint_exposition_and_prose(flawed_fe, test_focus="", production_constraints=prod_fe, coverage=cov_fe)
        )
        self.assertIn("[CAST_SPEAKING_COVERAGE]", fe_issues)
        self.assertIn("[ENSEMBLE_GROUP_FRAMING]", fe_issues)

        wt_cfg = self._load_genre("walk_and_talk")
        _, prod_wt, cov_wt = resolve_automatic_capability_constraints(
            wt_cfg, premise="The Walkthrough: a realtor and buyer walk through three rooms."
        )
        wt_issues = "\n".join(
            lint_exposition_and_prose(flawed_fe, test_focus="", production_constraints=prod_wt, coverage=cov_wt)
        )
        self.assertIn("[MULTI_SET_MISSING]", wt_issues)
        self.assertIn("[MULTI_SET_PER_PART]", wt_issues)

        tr_cfg = self._load_genre("transit_ride")
        _, prod_tr, cov_tr = resolve_automatic_capability_constraints(
            tr_cfg, premise="Next Stop: two strangers on an evening subway train."
        )
        tr_issues = "\n".join(
            lint_exposition_and_prose(flawed_fe, test_focus="", production_constraints=prod_tr, coverage=cov_tr)
        )
        self.assertIn("[DIRECTION_MIRRORING_MISSING]", tr_issues)

        # 4. epistolary_drama hands-only coverage check
        ed_cfg = self._load_genre("epistolary_drama")
        _, _, cov_ed = resolve_automatic_capability_constraints(
            ed_cfg, premise="Care Instructions: letters tucked among greenhouse pots."
        )
        hands_violation_script = """/*== CAST ==\n==*/\n#GREENHOUSE\nWS, eye_level, frontal on @BOTANIST: @BOTANIST's face smiles in the doorway.\n"""
        cov_issues = "\n".join(verify_coverage_compliance(hands_violation_script, coverage=cov_ed))
        self.assertIn("[COVERAGE_HANDS_ONLY]", cov_issues)

        # 5. Clean screenplay layer polish for Left-Handed Coffee run (coordinated adjectives, island zones, INSERT SHOT fragments)
        lhc_run_nss = """Title: LEFT-HANDED COFFEE
/*== CAST ==
@COLBY
sex: female
@GRAHAM
sex: male
== SETS ==
#CLAIRE_SUBURBAN_KITCHEN
slug: INT. CLAIRE'S SUBURBAN KITCHEN - NIGHT
==*/
#CLAIRE_SUBURBAN_KITCHEN
WS, eye_level, frontal two-shot on @GRAHAM and @COLBY: Tall @GRAHAM stands at the {island_prep_side}, squaring $SUSPECT_MUG, while @COLBY shuffles in clutching her battered $NOTEPAD and stubby $PENCIL under her left arm.
INSERT SHOT: $LEFTY_SHEARS in @COLBY's right hand. The reversed stainless blades twist and bind against $NOTEPAD.
INSERT SHOT: $VICTIM_MUG on the marble island. A sharp carmine-red lipstick smudge sits on the near rim.
INSERT SHOT: $PHARMACY_RECEIPT lying flat on the marble island next to $SUSPECT_MUG. The black thermal print reads: "07:54 PM."
INSERT SHOT: @GRAHAM's dominant right hand holding $CONTROL_MUG by the handle angled at three o'clock.
INSERT SHOT: Extreme close-up of @GRAHAM's frozen right hand still gripping $CONTROL_MUG at three o'clock as they step to the {doorway_zone}.
"""
        clean_lhc_run = render_clean_screenplay(lhc_run_nss)
        self.assertNotIn("stubby the pencil", clean_lhc_run)
        self.assertNotIn("island prep side", clean_lhc_run)
        self.assertIn("clutching her battered notepad and stubby pencil under her left arm.", clean_lhc_run)
        self.assertIn("With the left-handed shears in Colby's right hand, the reversed stainless blades twist and bind against the notepad.", clean_lhc_run)
        self.assertIn("On the victim's mug on the marble island, a sharp carmine-red lipstick smudge sits on the near rim.", clean_lhc_run)
        self.assertIn("The pharmacy receipt lies flat on the marble island next to the suspect's mug.", clean_lhc_run)
        self.assertIn("Graham's dominant right hand holds the control mug by the handle angled at three o'clock.", clean_lhc_run)
        self.assertIn("Graham's frozen right hand still grips the control mug at three o'clock as they step to the doorway.", clean_lhc_run)


class TestHumanDramaSubtextRuntimeAndPolish(unittest.TestCase):
    """Tests for non-Columbo drama compilation, runtime estimator v0.2 parts, dialogue polish splicer, and subtext linter."""

    def test_non_mystery_outline_emits_hero_role_instead_of_solving_clue(self):
        outline = load_fixture_outline()
        outline.dramatic_engine = "worldview_collision"
        for p in outline.props:
            p.narrative_role = "Central dramatic leverage clue prop"
        header = compile_nss_header(outline, {"genre_id": "interrogation"}, load_catalog_sets())
        self.assertIn("role: hero", header)
        self.assertIn("hero: true", header)
        self.assertNotIn("role: solving_clue", header)
        self.assertNotIn("clue: true", header)

    def test_clean_screenplay_humanizes_archetype_actor_zone_names(self):
        nss = """Title: DEAD TAPE
/*== SETS ==
#POST
slug: INT. FBI LISTENING POST - NIGHT
set_id: fbi_listening_post
desc: Subterranean post.
==*/
#POST
@RAMONA sits at the {actor_b_office_desk_2p_zone} across from @PASCAL at the {actor_a_office_desk_2p_zone}.
"""
        clean = render_clean_screenplay(nss)
        self.assertNotIn("actor b", clean.lower())
        self.assertNotIn("2p", clean.lower())
        self.assertIn("office desk", clean.lower())

    def test_runtime_estimator_splits_v2_beat_part_directives(self):
        from runtime_estimator import estimate_script_runtime

        nss = """Title: TEST
/*== CAST ==
@PASCAL
sex: male
==*/
#POST
>> b1 | part: 1 | axis: PASCAL<->RAMONA | a_side: south
@PASCAL sits at the desk.
PASCAL
Four minutes until the relief shift unlocks the door.

>> b2 | part: 2 | axis: PASCAL<->RAMONA | a_side: south
@RAMONA slides the folder forward.
RAMONA
Then stop watching the clock and listen.
"""
        est = estimate_script_runtime(nss)
        self.assertEqual([p.part_id for p in est.part_estimates], ["part_1", "part_2"])
        self.assertGreater(est.part_estimates[0].dialogue_words, 0)
        self.assertGreater(est.part_estimates[1].dialogue_words, 0)

    def test_merge_dialogue_polish_replaces_dialogue_without_touching_staging_or_sigils(self):
        from nss_compiler import merge_dialogue_polish

        original = """Title: DEAD TAPE
/*== CAST ==
@PASCAL
dna: 50s technician.
voice: pascal.wav
==*/

#POST

>> beat_1 | part: 1 | axis: PASCAL<->RAMONA | a_side: south
  blocking:
    @PASCAL: {console_desk_zone} seated
    @RAMONA: {visitor_chair_w_zone} seated

MCU, eye_level, frontal on @PASCAL: @PASCAL rests his thumb on the $REEL_DECK at {console_desk_zone}.

PASCAL
(stiffly)
As you know under Bureau protocol Form FD-412, I erased the tape out of plain cowardice.

RAMONA
Let the dead tape speak for itself.

FADE OUT.
"""
        # Polished text deliberately corrupts a zone and prop in action lines to prove merge_dialogue_polish ignores staging mutations
        polished = """#POST

>> beat_1 | part: 1 | axis: PASCAL<->RAMONA | a_side: north
  blocking:
    @PASCAL: {wrong_zone} standing

@PASCAL smashes the $WRONG_PROP at {wrong_zone}.

PASCAL
(eyes on the capstan)
The oxide shed on Trunk 14. Happens on old stock.

RAMONA
Don't give me the maintenance log, Pascal. Grab the $REEL_DECK.

FADE OUT.
"""
        merged, count = merge_dialogue_polish(original, polished)
        self.assertEqual(count, 2)
        # Staging, header, beat directives, and action lines stay 100% identical to original
        self.assertIn("/*== CAST ==", merged)
        self.assertIn(">> beat_1 | part: 1 | axis: PASCAL<->RAMONA | a_side: south", merged)
        self.assertIn("@PASCAL: {console_desk_zone} seated", merged)
        self.assertIn("@PASCAL rests his thumb on the $REEL_DECK at {console_desk_zone}.", merged)
        self.assertNotIn("wrong_zone", merged)
        self.assertNotIn("$WRONG_PROP", merged)
        # Spoken dialogue is updated AND accidental $REEL_DECK sigil in dialogue is stripped cleanly
        self.assertIn("(eyes on the capstan)", merged)
        self.assertIn("The oxide shed on Trunk 14. Happens on old stock.", merged)
        self.assertIn("Don't give me the maintenance log, Pascal. Grab the reel deck.", merged)
        self.assertNotIn("$REEL_DECK.\n\nFADE OUT", merged)

    def test_dialogue_subtext_and_runtime_linter_flags_leaks_exposition_and_overrun(self):
        outline = load_fixture_outline()
        outline.parts[0].unspoken_truth = "Pascal erased the trunk line out of plain cowardice"
        flawed = """Title: DEAD TAPE
/*== CAST ==
@PASCAL
sex: male
@RAMONA
sex: female
== SETS ==
#POST
slug: INT. POST - NIGHT
==*/
#POST
>> b1 | part: 1
PASCAL
As you both know under Bureau protocol, Pascal erased the trunk line out of plain cowardice.
RAMONA
 Mate, declined to retain me so I'd stay conflict-free for you under Form FD-412.
""" + ("\n@PASCAL paces across the room in silence.\n" * 180)
        genre_cfg = {"structure": {"parts": [{"target_seconds": 60}, {"target_seconds": 60}, {"target_seconds": 45}]}}
        issues = "\n".join(lint_exposition_and_prose(flawed, outline=outline, genre_config=genre_cfg))
        self.assertIn("[DIALOGUE_THESIS_LEAK]", issues)
        self.assertIn("[DIALOGUE_INSIDER_EXPOSITION]", issues)
        self.assertIn("[RUNTIME_BUDGET_OVERRUN]", issues)

    def test_cli_defaults_voice_caps_clock_mismatch_and_minor_contradiction_warn_tag(self):
        import main as writer_main
        from schemas import AuditItem, Contradiction, DialogueVoiceConstraints, LogicAudit
        from verify_script import _collect_issue_sections

        args = writer_main.build_parser().parse_args([])
        self.assertEqual(args.aspect_ratio, "16:9")
        self.assertFalse(args.skip_dialogue_polish)

        outline = load_fixture_outline()
        outline.characters[0].name = "@PASCAL"
        outline.characters[0].voice_constraints = DialogueVoiceConstraints(
            max_words_per_turn=18,
            syntax_habit="clipped hardware fragments",
            evasion_tactic="talks about tape stock instead of feelings",
            forbidden_tics=["let the dead tape speak"],
        )
        long_speech = " ".join(["word"] * 60)
        clock_script = f"""Title: CLOCK
/*== CAST ==
@PASCAL
sex: male
==*/
#POST
>> b1 | part: 1
PASCAL
Four minutes until the relief shift opens the door. Let the dead tape speak {long_speech}
""" + ("\n@PASCAL stares at the capstan.\n" * 190)
        genre_cfg = {"structure": {"parts": [{"target_seconds": 60}, {"target_seconds": 60}]}}
        issues = "\n".join(lint_exposition_and_prose(clock_script, outline=outline, genre_config=genre_cfg))
        self.assertIn("[DIALOGUE_MONOLOGUE_BLOAT]", issues)
        self.assertIn("[DIALOGUE_FORBIDDEN_PHRASE]", issues)
        self.assertIn("[DIEGETIC_CLOCK_MISMATCH]", issues)

        ok = AuditItem(category="c", status="PASS", details="ok")
        minor_audit = LogicAudit(
            passed=True,
            summary="ok",
            fair_play=ok,
            plausibility=ok,
            timeline_integrity=ok,
            causal_exclusivity=ok,
            contradictions=[Contradiction(severity="MINOR", description="Small nit")],
        )
        self.assertTrue(minor_audit.passed)
        sec_text = "\n".join(_collect_issue_sections(minor_audit, None, None, "", True))
        self.assertIn("- [WARN] Contradiction (MINOR): Small nit", sec_text)

    def test_dead_carrier_live_run_fixes_clean_props_zones_polish_lock_and_stage3_sync(self):
        import main as writer_main
        from system_prompts import DIALOGUE_POLISH_SYSTEM_PROMPT

        # 1. Clean screenplay: $DESK_PHONE is "the desk phone" (not "Phone's desk"), while $MUG_CLARA stays "Clara's mug";
        #    office/bunker zones humanize naturally and mixed-case {visitor_chair_E_zone} unwraps cleanly.
        sample_dc = """Title: DEAD CARRIER
/*== CAST ==
@TESSA
sex: female
@OWEN
sex: male
== SETS ==
#FBI_LISTENING_POST
slug: INT. FBI LISTENING POST - NIGHT
==*/
#FBI_LISTENING_POST
@TESSA stands rigid at {captain_standing_zone} across from @OWEN at {visitor_chair_w_zone} beside the empty {visitor_chair_E_zone}.
@OWEN rises into {before_desk_standing_zone} while $MUG_CLARA sits near the edge.
At {captain_at_desk_zone}, @TESSA reaches to $DESK_PHONE and lifts the handset.
"""
        clean_dc = render_clean_screenplay(sample_dc)
        self.assertNotIn("Phone's desk", clean_dc)
        self.assertIn("Tessa reaches to the desk phone and lifts the handset.", clean_dc)
        self.assertIn("Clara's mug", clean_dc)
        self.assertNotIn("captain standing", clean_dc)
        self.assertNotIn("captain at desk", clean_dc)
        self.assertNotIn("{visitor_chair_E_zone}", clean_dc)
        self.assertIn("east visitor chair", clean_dc)
        self.assertIn("At the desk chair, Tessa reaches to the desk phone", clean_dc)

        # 2. Stage 2A.5 prompt includes CausalLedger & strict timestamp/number lock so polish never invents timestamps
        self.assertIn("timestamp", DIALOGUE_POLISH_SYSTEM_PROMPT.lower())
        outline = load_fixture_outline()
        polish_prompt = writer_main.build_dialogue_polish_prompt(outline, "#POST\nTESSA\nForty minutes ago.\n")
        self.assertIn("LOCKED CAUSAL LEDGER", polish_prompt)
        self.assertIn(outline.causal_ledger.incident_time, polish_prompt)

        # 3. Stage 3 retry prompt injects the current on-disk polished screenplay so writer_agent never reverts to Stage 2B memory
        polished_on_disk = "#POST\nTESSA\nSign the bottom line, Mr. Webb—garage tunnel's clear.\n"
        retry_prompt = writer_main.build_stage3_retry_prompt("Fix timestamp contradiction.", polished_on_disk)
        self.assertIn("Fix timestamp contradiction.", retry_prompt)
        self.assertIn("Sign the bottom line, Mr. Webb—garage tunnel's clear.", retry_prompt)
        self.assertIn("CURRENT ON-DISK SCREENPLAY", retry_prompt)

    def test_noosphere_writer_dialogue_craft_rules_schema_prompts_and_polish_brief(self):
        import main as writer_main
        from schemas import DialogueVoiceConstraints, PropSpec
        from genre_prompts import UNIVERSAL_BASE_ARCHITECT_PROMPT, UNIVERSAL_LOGIC_CRITIC_BASE
        from system_prompts import WRITER_SYSTEM_PROMPT, DIALOGUE_POLISH_SYSTEM_PROMPT, LOGIC_CRITIC_PROMPT
        from verify_script import _format_issues_for_agent

        # 1. DialogueVoiceConstraints: higher word ceiling default + optional 3-axis fields
        vc_minimal = DialogueVoiceConstraints(
            syntax_habit="unhurried plainspoken questions",
            evasion_tactic="pivots to procedure",
        )
        self.assertGreaterEqual(vc_minimal.max_words_per_turn, 30)
        self.assertIsNone(vc_minimal.lexical_register)
        self.assertIsNone(vc_minimal.cadence_variety)
        self.assertIsNone(vc_minimal.code_switching)

        vc_full = DialogueVoiceConstraints(
            max_words_per_turn=32,
            syntax_habit="complete human sentences with contractions",
            lexical_register="plain everyday speech with natural fillers",
            cadence_variety="mixes 2-word reactions with 25-word turns",
            code_switching="drops formal titles once cornered",
            evasion_tactic="answers quickly and shifts blame",
        )
        self.assertEqual(vc_full.lexical_register, "plain everyday speech with natural fillers")
        self.assertEqual(vc_full.cadence_variety, "mixes 2-word reactions with 25-word turns")
        self.assertEqual(vc_full.code_switching, "drops formal titles once cornered")

        # 2. PropSpec: optional spoken_referent keeps 3D asset prompt out of spoken lines
        prop_minimal = PropSpec(
            name="$COFFEE_CUP",
            prompt="Worn 12-ounce paper diner coffee cup",
            narrative_role="Signals shift fatigue",
        )
        self.assertIsNone(prop_minimal.spoken_referent)

        prop_spoken = PropSpec(
            name="$TOURBILLON_POUCH",
            prompt="Clear zip-pouch with six 18k rose-gold open-heart tourbillon wristwatches",
            spoken_referent="those watches",
            narrative_role="Exposes horologist reflex",
        )
        self.assertEqual(prop_spoken.spoken_referent, "those watches")

        # 3. Architect prompt removes clipped-fragment telegraphese prescription and adds 3-axis voice + spoken_referent
        self.assertNotIn("clipped 8–12 word fragments", UNIVERSAL_BASE_ARCHITECT_PROMPT)
        for token in ("lexical_register", "cadence_variety", "code_switching", "spoken_referent"):
            self.assertIn(token, UNIVERSAL_BASE_ARCHITECT_PROMPT)

        # 4. Writer and Dialogue Polish prompts enforce subtext gap, human vocabulary, natural cadence, and comma-punctuated dialogue (no em-dashes)
        for prompt_txt in (WRITER_SYSTEM_PROMPT, DIALOGUE_POLISH_SYSTEM_PROMPT):
            self.assertIn("Subtext Gap", prompt_txt)
            self.assertIn("spoken_referent", prompt_txt)
            self.assertIn("telegraphese", prompt_txt.lower())
            self.assertIn("em-dash", prompt_txt.lower())
            self.assertIn("commas", prompt_txt.lower())
        self.assertIn("em-dash", UNIVERSAL_BASE_ARCHITECT_PROMPT.lower())
        self.assertIn("em-dash", UNIVERSAL_LOGIC_CRITIC_BASE.lower())
        self.assertIn("em-dash", LOGIC_CRITIC_PROMPT.lower())
        self.assertIn("timestamp", DIALOGUE_POLISH_SYSTEM_PROMPT.lower())

        # 5. Logic Critics credit visual INSERT shots rather than demanding EXPLICITLY SPOKEN ALOUD taxonomy
        for critic_txt in (UNIVERSAL_LOGIC_CRITIC_BASE, LOGIC_CRITIC_PROMPT):
            self.assertNotIn("EXPLICITLY SPOKEN ALOUD", critic_txt)
            self.assertIn("INSERT", critic_txt)

        # 6. build_dialogue_polish_prompt passes spoken_referent, strips raw 3D PropSpec.prompt copy, and bans dialogue em-dashes;
        #    Stage 3 retry formatter preserves the comma/no-em-dash rule
        outline = load_fixture_outline()
        outline.props.append(prop_spoken)
        polish_prompt = writer_main.build_dialogue_polish_prompt(outline, "#POST\nTESSA\nLook at those watches.\n")
        self.assertIn("SPOKEN PROP VOCABULARY", polish_prompt)
        self.assertIn("those watches", polish_prompt)
        self.assertNotIn("18k rose-gold", polish_prompt)
        self.assertIn("LOCKED CAUSAL LEDGER", polish_prompt)
        self.assertIn("EM-DASHES WITH COMMAS", polish_prompt)
        retry_report = _format_issues_for_agent(["- [FAIL] test"])
        self.assertIn("em-dashes", retry_report.lower())
        self.assertIn("commas", retry_report.lower())

    def test_compact_genre_schema_integer_parts_and_name_fallback(self):
        from genre_prompts import get_continuity_critic_prompt

        compact_genres = (
            "contact_drama",
            "family_ensemble",
            "golden_hour_exterior",
            "transit_ride",
            "walk_and_talk",
        )
        short_script = """Title: COMPACT SHORT
/*== CAST ==
@ELENA
sex: female
@DANIEL
sex: male
== SETS ==
#BEDROOM
slug: INT. BEDROOM - NIGHT
==*/
#BEDROOM
>> b1 | part: 1
ELENA
Hold still a second.
"""
        padded_script = short_script + ("\n@ELENA paces across the room in silence.\n" * 400)

        contact_cfg = None
        for gid in compact_genres:
            cfg_path = os.path.join(WRITER_DIR, "genres", gid, "genre.json")
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if gid == "contact_drama":
                contact_cfg = cfg

            # Short script runs cleanly without TypeError
            short_issues = lint_exposition_and_prose(short_script, genre_config=cfg)
            self.assertNotIn("[RUNTIME_BUDGET_OVERRUN]", "\n".join(short_issues))

            # Padded script exceeds runtime budget ceiling and flags overrun
            padded_issues = "\n".join(lint_exposition_and_prose(padded_script, genre_config=cfg))
            self.assertIn("[RUNTIME_BUDGET_OVERRUN]", padded_issues)

        self.assertIsNotNone(contact_cfg)
        cont_prompt = get_continuity_critic_prompt("contact_drama", contact_cfg)
        self.assertIn("The Care & The Hold", cont_prompt)

    def test_writer_role_routing_and_service_tier(self):
        from google.antigravity.types import ServiceTier, ThinkingLevel
        import agent_config

        with mock.patch.dict(os.environ, {
            "GEMINI_MODEL": "gemini-helium",
            "GEMINI_THINKING_MODEL": "gemini-4-neon",
            "GEMINI_FAST_MODEL": "gemini-helium",
            "GEMINI_SERVICE_TIER": "flex",
        }):
            think_cfg = agent_config.create_agent_config(api_key="k", role="thinking", thinking_level=ThinkingLevel.HIGH)
            work_cfg = agent_config.create_agent_config(api_key="k", role="workhorse")
            fast_cfg = agent_config.create_agent_config(api_key="k", role="fast")

            self.assertEqual(think_cfg.model.name, "gemini-4-neon")
            self.assertEqual(think_cfg.model.endpoint.options.thinking_level, ThinkingLevel.HIGH)
            self.assertEqual(think_cfg.model.endpoint.options.service_tier, ServiceTier.FLEX)

            self.assertEqual(work_cfg.model.name, "gemini-helium")
            self.assertEqual(work_cfg.model.endpoint.options.thinking_level, ThinkingLevel.MEDIUM)
            self.assertEqual(work_cfg.model.endpoint.options.service_tier, ServiceTier.FLEX)

            self.assertEqual(fast_cfg.model.name, "gemini-helium")
            self.assertEqual(fast_cfg.model.endpoint.options.thinking_level, ThinkingLevel.MINIMAL)
            self.assertEqual(fast_cfg.model.endpoint.options.service_tier, ServiceTier.FLEX)

    def test_inspect_turn_outcome_logs_real_model_and_input_tokens(self):
        import tempfile
        from types import SimpleNamespace
        from google.antigravity.types import StopReason
        import agent_config

        with tempfile.TemporaryDirectory() as temp_dir:
            ledger_path = os.path.join(temp_dir, "usage_ledger.jsonl")
            cfg = agent_config.create_agent_config(api_key="test-key", role="workhorse")
            wrapped_agent = agent_config.create_agent(cfg)

            class FakeAgentObj:
                conversation = SimpleNamespace(
                    total_usage=SimpleNamespace(
                        total_token_count=20_000,
                        thoughts_token_count=4_000,
                    )
                )

            fake_agent = FakeAgentObj()
            fake_agent._shots_config = wrapped_agent._shots_config

            with mock.patch.dict(os.environ, {"SHOTS_USAGE_LEDGER_PATH": ledger_path}):
                agent_config.inspect_turn_outcome(
                    "Stage 2A Writer",
                    fake_agent,
                    SimpleNamespace(stop_reason=StopReason.UNSPECIFIED),
                )

            with open(ledger_path, "r", encoding="utf-8") as f:
                events = [json.loads(line) for line in f if line.strip()]
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["model"], cfg.model.name)
            self.assertNotEqual(events[0]["model"], "unknown")
            self.assertEqual(events[0]["tokens"]["input"], 16_000)
            self.assertEqual(events[0]["tokens"]["thoughts"], 4_000)
            self.assertGreater(events[0]["estimated_cost"], 0.04)


if __name__ == "__main__":
    unittest.main()
