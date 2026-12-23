"""Unit tests for decoupled screenplay writer improvements:
- Deterministic NSS compilation (nss_compiler.py)
- Causal Validation Gate schema & logic (schemas.py)
"""

import os
import sys
import unittest
import tempfile
import subprocess
import json

# Add scripts/writer to path
writer_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "writer"))
if writer_dir not in sys.path:
    sys.path.insert(0, writer_dir)

from schemas import (
    StoryOutline,
    SettingSpec,
    CharacterSpec,
    PropSpec,
    PartOutline,
    CausalAudit,
    AuditItem,
    Contradiction,
)
from nss_compiler import compile_nss_header, resolve_zone_facing
from system_prompts import (
    ARCHITECT_SYSTEM_PROMPT,
    LOGIC_CRITIC_PROMPT,
    WRITER_SYSTEM_PROMPT,
    CONTINUITY_CRITIC_PROMPT,
    CAUSAL_GATE_SYSTEM_PROMPT,
    FORMAT_CRITIC_PROMPT,
)


class TestWriterImprovements(unittest.TestCase):

    def setUp(self):
        self.workspace_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        self.sample_outline = StoryOutline(
            title="THE THERMAL SIGNATURE",
            genre_id="one_room_mystery",
            logline="A detective disproves an alibi using condensation on a glass door.",
            setting=SettingSpec(
                set_id="office_conference",
                exists_in_catalog=True,
                slug="INT. GLASS CONFERENCE ROOM - NIGHT",
                desc="Sleek glass conference room with dark mahogany table and rainy city views.",
                zones=["table", "glass_door", "window"],
            ),
            characters=[
                CharacterSpec(
                    name="@JULIAN",
                    sex="male",
                    age="30s",
                    role="Suspect",
                    dna="Sharp features, tailored charcoal suit, slicked dark hair, icy posture.",
                    voice="voices/JULIAN.wav",
                    wardrobe_default="Tailored charcoal suit with white shirt and silk tie",
                    engine="Desperation to maintain status through rigid superiority",
                    tics=["Adjusts platinum watch strap", "Holds eye contact too long"],
                    mask_crack="Micro-swallow and jaw clench when thermal physics mentioned",
                    gait="Measured, predatory posture, perfectly still shoulders",
                    business_default="Polishing watch face",
                    softening_target="Patrician dismissive smile",
                    voice_profile="Clipped, aristocratic cadence",
                ),
                CharacterSpec(
                    name="@MILLER",
                    sex="male",
                    age="50s",
                    role="Investigator",
                    dna="Rumpled beige trench coat, tired eyes, disarming self-effacing posture.",
                    voice="voices/MILLER.wav",
                    wardrobe_default="Rumpled beige trench coat over wrinkled shirt",
                    engine="Disarming self-deprecation masking surgical deductive observation",
                    tics=["Fumbles with paper cup", "Scratches back of neck"],
                    mask_crack="Eyes sharpen into steel gaze at the moment of reveal",
                    gait="Shuffling, slightly stooped posture",
                    business_default="Sipping from disposable paper cup",
                    softening_target="Apologetic chuckle",
                    voice_profile="Gravelly conversational cadence",
                ),
            ],
            props=[
                PropSpec(
                    name="$TITANIUM_FLASK",
                    prompt="Sleek dark matte-finish vacuum-insulated titanium tumbler",
                    narrative_role="solving_clue",
                ),
                PropSpec(
                    name="$COFFEE_CUP",
                    prompt="Generic disposable paper coffee cup with cardboard sleeve",
                    narrative_role="dressing",
                ),
            ],
            crime="Sabotage of the main server room on the 4th floor",
            alibi="Julian claimed he was drinking hot tea at the conference table from 8pm to 11pm",
            flaw="The condensation on the titanium flask proved it contained iced vodka, not hot tea",
            columbo_turn="Miller turns at the glass door: 'Just one detail, Doctor...'",
            parts=[
                PartOutline(
                    part_number=1,
                    title="Part 1: The Disarming Entrance",
                    dramatic_goal="Miller enters and observes Julian with the titanium flask",
                    key_props_used=["$TITANIUM_FLASK", "$COFFEE_CUP"],
                    part_cliffhanger="Julian asserts his airtight 3-hour tea alibi",
                ),
                PartOutline(
                    part_number=2,
                    title="Part 2: The Physical Anomaly",
                    dramatic_goal="Miller questions the timeline and examines the table",
                    key_props_used=["$TITANIUM_FLASK"],
                    part_cliffhanger="Miller pretends to be satisfied and walks toward the exit",
                ),
                PartOutline(
                    part_number=3,
                    title="Part 3: The Columbo Turn",
                    dramatic_goal="Miller turns back at the door and reveals the thermodynamic contradiction",
                    key_props_used=["$TITANIUM_FLASK"],
                    part_cliffhanger="Julian realizes his condensation pattern broke his alibi",
                ),
            ],
        )

    def test_compile_nss_header_contains_required_blocks(self):
        header = compile_nss_header(self.sample_outline)
        self.assertIn("Title: THE THERMAL SIGNATURE", header)
        self.assertIn("Format: NoosphereScreenplay v0.2", header)
        self.assertIn("/*== CAST ==", header)
        self.assertIn("@JULIAN", header)
        self.assertIn("@MILLER", header)
        self.assertIn("== PROPS ==", header)
        self.assertIn("$TITANIUM_FLASK:", header)
        self.assertIn("role: solving_clue", header)
        self.assertIn("== ZONES ==", header)
        self.assertIn("{table}", header)
        self.assertIn("== SETS ==", header)
        self.assertIn("==*/", header)
        self.assertIn("#GLASS_CONFERENCE_ROOM", header)

    def test_compiled_header_passes_nss_linter(self):
        header = compile_nss_header(self.sample_outline)
        # Append minimal valid scene body
        scene_body = (
            "@JULIAN sits at the {table}. @MILLER enters through the {glass_door}.\n\n"
            ">> intro | part: 1 | axis: JULIAN<->MILLER | a_side: east\n"
            "  blocking:\n"
            "    @JULIAN: {table} seated\n"
            "    @MILLER: {glass_door} standing\n\n"
            "JULIAN\n"
            "Detective, you're wasting both our time.\n\n"
            "MILLER\n"
            "Just doing the rounds, sir. Just looking at that $TITANIUM_FLASK.\n\n"
            ">> reveal | part: 2 | axis: JULIAN<->MILLER | a_side: east\n"
            "  blocking:\n"
            "    @JULIAN: {table} seated\n"
            "    @MILLER: {table} standing\n\n"
            "MILLER\n"
            "One more thing. Hot tea doesn't leave ice condensation.\n"
        )
        full_script = f"{header}\n{scene_body}"

        with tempfile.NamedTemporaryFile("w", suffix=".nss.md", delete=False) as tf:
            tf.write(full_script)
            tmp_path = tf.name

        try:
            cmd = ["npx", "tsx", "scripts/generator/cli.ts", "lint", tmp_path, "--draft"]
            res = subprocess.run(
                cmd,
                cwd=self.workspace_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertEqual(res.returncode, 0, f"NSS Linter failed on compiled script:\n{res.stdout}\n{res.stderr}")
            self.assertIn("render-ready", res.stdout)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_causal_audit_validation(self):
        audit = CausalAudit(
            fair_play_clue_placement=AuditItem(category="fair_play", status="PASS", details="Clue in Part 1"),
            physical_plausibility=AuditItem(category="plausibility", status="PASS", details="Condensation follows physics"),
            alibi_contradiction_integrity=AuditItem(category="alibi", status="PASS", details="Direct contradiction"),
            character_agency_and_motivation=AuditItem(category="agency", status="PASS", details="Motivations align"),
            summary="All causal validations passed.",
            passed=True,
        )
        self.assertTrue(audit.passed)
        self.assertEqual(audit.fair_play_clue_placement.status, "PASS")

    def test_causal_ledger_and_continuity_audit_schemas(self):
        from schemas import CausalLedger, ContinuityAudit, LogicAudit

        ledger = CausalLedger(
            incident_time="5:00 PM",
            discovery_time="10:15 PM",
            claimed_timeline="Suspect claimed arrival at 9:30 PM",
            actual_timeline="Suspect arrived at 4:00 PM, crime at 5:00 PM",
            physical_rate_or_duration="Settling takes 5-6 hours",
            causal_exclusivity="Victim was a teetotaler, eliminating homeowner setup",
        )
        self.assertEqual(ledger.incident_time, "5:00 PM")
        self.assertEqual(ledger.causal_exclusivity, "Victim was a teetotaler, eliminating homeowner setup")

        logic = LogicAudit(
            fair_play=AuditItem(category="fair_play", status="PASS", details="Clue planted early"),
            plausibility=AuditItem(category="plausibility", status="PASS", details="Sediment settles flat"),
            timeline_integrity=AuditItem(category="timeline_integrity", status="PASS", details="Timestamps coherent"),
            causal_exclusivity=AuditItem(category="causal_exclusivity", status="PASS", details="Only suspect had access"),
            summary="Logic verified.",
            passed=True,
        )
        self.assertTrue(logic.passed)

        continuity = ContinuityAudit(
            prop_lifecycle=AuditItem(category="prop_lifecycle", status="PASS", details="Props retrieved before use"),
            environment_consistency=AuditItem(category="environment_consistency", status="PASS", details="Bare wood table consistent"),
            zone_posture_compatibility=AuditItem(category="zone_posture_compatibility", status="PASS", details="Postures match"),
            blocking_prose_synchrony=AuditItem(category="blocking_prose_synchrony", status="PASS", details="Beats match prose"),
            summary="Continuity clean.",
            passed=True,
        )
        self.assertTrue(continuity.passed)

    def test_prop_placement_heuristics_in_compiler(self):
        outline_with_props = StoryOutline(
            title="THE NOTEBOOK TEST",
            genre_id="one_room_mystery",
            logline="Test prop placement heuristics",
            setting=SettingSpec(
                set_id="office_conference",
                exists_in_catalog=True,
                slug="INT. OFFICE - NIGHT",
                desc="A test office",
                zones=["table", "door"],
            ),
            characters=[
                CharacterSpec(
                    name="@VANCE",
                    sex="male",
                    age="40s",
                    role="Suspect",
                    dna="Sharp features, suit.",
                    wardrobe_default="Charcoal suit",
                ),
                CharacterSpec(
                    name="@COLBY",
                    sex="male",
                    age="50s",
                    role="Investigator",
                    dna="Rumpled detective in trench coat.",
                    wardrobe_default="Raincoat",
                ),
            ],
            props=[
                PropSpec(
                    name="$POCKET_NOTEBOOK",
                    prompt="Spiral notebook with handwritten case notes",
                    narrative_role="Used by investigator Colby to record timeline",
                    initial_placement="held(@COLBY)",
                    held_by="@COLBY",
                ),
                PropSpec(
                    name="$DECANTER",
                    prompt="Glass decanter sitting on table",
                    narrative_role="solving_clue",
                ),
            ],
            crime="Theft of files",
            alibi="Out of building",
            flaw="Fingerprints",
            columbo_turn="One more thing",
            parts=[],
        )

        header = compile_nss_header(outline_with_props)
        # Notebook must be held by Colby, NOT on the table or held by Vance
        self.assertIn("placement: held(@COLBY)", header)
        self.assertNotIn("placement: held(@VANCE)", header)
        # Decanter must be surface placement
        self.assertIn("$DECANTER:", header)
        self.assertIn("placement: surface({table}, center)", header)

    def test_rewritten_sommelier_script_passes_linter(self):
        script_path = os.path.join(
            self.workspace_dir,
            "scripts", "writer", "output", "one_room_mystery_20260904_172116", "the_sommelier's_throw.nss.md"
        )
        self.assertTrue(os.path.exists(script_path), f"Script not found at {script_path}")

        with open(script_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Check that white tablecloth is gone
        self.assertNotIn("white tablecloth", content.lower())
        # Check that bare mahogany is used
        self.assertIn("bare mahogany", content.lower())
        # Check that pocket notebook is held by Colby
        self.assertIn("$POCKET_NOTEBOOK: A battered, dog-eared small spiral notebook", content)
        self.assertIn("placement: held(@COLBY)", content)
        # Check that teetotaler explanation rules out Arthur
        self.assertIn("teetotaler", content.lower())
        # Check that chilling the study explains post-mortem interval
        self.assertIn("chill", content.lower())

        cmd = ["npx", "tsx", "scripts/generator/cli.ts", "lint", script_path, "--draft"]
        res = subprocess.run(
            cmd,
            cwd=self.workspace_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"Linter failed:\n{res.stdout}\n{res.stderr}")
        self.assertIn("render-ready", res.stdout)

    def test_sommelier_script_20260907_passes_linter_and_invariants(self):
        """Verify that the latest generated screenplay incorporates all 4 remedies:
        1. 2.17m seated reach eliminated (standing approach to head_seat_zone)
        2. Spoken causal exclusivity (Arthur's sobriety/cirrhosis voiced in dialogue)
        3. Missing wine glasses declared ($CRYSTAL_WINE_GLASS)
        4. Handcuff arrest physically grounded (officers enter, handcuffs applied)
        """
        script_path = os.path.join(
            self.workspace_dir,
            "scripts", "writer", "output", "one_room_mystery_20260907_112304", "the_sommelier's_throw.nss.md"
        )
        self.assertTrue(os.path.exists(script_path), f"Script not found at {script_path}")

        with open(script_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Remedy 1: Standing approach to head_seat_zone
        self.assertIn("{table_seat_e_zone} -> {head_seat_zone} standing, approaching", content)
        self.assertIn("@COLBY: {head_seat_zone} standing, confronting", content)
        self.assertIn("@COLBY: {head_seat_zone} standing, commanding", content)

        # Remedy 2: Spoken causal exclusivity in dialogue
        self.assertIn("end-stage cirrhosis", content)
        self.assertIn("Twelve years sober", content)

        # Remedy 3: Wine glass declared and tracked
        self.assertIn("$CRYSTAL_WINE_GLASS", content)
        self.assertIn("surface({head_seat_zone}, center)", content)

        # Remedy 4: Physical arrest grounded
        self.assertIn("Two uniformed officers step in through the {archway_zone}", content)
        self.assertIn("produces steel handcuffs from his raincoat pocket and clicks them firmly", content)

        # Linter verification: must be 0 warnings and render-ready
        cmd = ["npx", "tsx", "scripts/generator/cli.ts", "lint", script_path, "--draft"]
        res = subprocess.run(
            cmd,
            cwd=self.workspace_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"Linter failed:\n{res.stdout}\n{res.stderr}")
        self.assertIn("0 warning(s)", res.stdout)
        self.assertIn("render-ready", res.stdout)

    def test_resolve_zone_facing(self):
        """Test that resolve_zone_facing correctly maps seated table zones and entrances."""
        # Seated positions facing toward table/center
        self.assertEqual(resolve_zone_facing("foot_seat_zone", "seated"), "north")
        self.assertEqual(resolve_zone_facing("head_seat_zone", "seated"), "south")
        self.assertEqual(resolve_zone_facing("table_seat_w_zone", "seated"), "east")
        self.assertEqual(resolve_zone_facing("table_seat_e_zone", "seated"), "west")
        # Entrances facing into room
        self.assertEqual(resolve_zone_facing("archway_zone", "standing"), "west")
        self.assertEqual(resolve_zone_facing("door_zone", "standing"), "north")
        # Explicit facing_deg in dict
        self.assertEqual(resolve_zone_facing({"name": "zone_1", "facing_deg": 0}), "north")
        self.assertEqual(resolve_zone_facing({"name": "zone_2", "facing_deg": 90}), "east")
        self.assertEqual(resolve_zone_facing({"name": "zone_3", "facing_deg": 180}), "south")
        self.assertEqual(resolve_zone_facing({"name": "zone_4", "facing_deg": 270}), "west")

        # Test compilation output has facing: north for foot seat and south for head seat
        dining_outline = self.sample_outline.model_copy(deep=True)
        dining_outline.setting.zones = ["head_seat_zone", "foot_seat_zone", "table_seat_w_zone", "table_seat_e_zone"]
        header = compile_nss_header(dining_outline)
        self.assertIn("{foot_seat_zone}", header)
        self.assertIn("facing: north", header)
        self.assertIn("{head_seat_zone}", header)
        self.assertIn("facing: south", header)

    def test_action_plan_rules_in_system_prompts(self):
        """Test that system prompts contain the action plan rules."""
        # Item 1: Crime Scene Presence & Forensic Grounding
        self.assertIn("Crime Scene Presence Plausibility", ARCHITECT_SYSTEM_PROMPT)
        self.assertIn("Forensic Grounding", ARCHITECT_SYSTEM_PROMPT)
        self.assertIn("Crime Scene Presence Plausibility", LOGIC_CRITIC_PROMPT)
        self.assertIn("Forensic Grounding", LOGIC_CRITIC_PROMPT)
        self.assertIn("Crime Scene Presence & Plausibility", CAUSAL_GATE_SYSTEM_PROMPT)

        # Item 2: Physical Reach Constraint & Claimed Prop Manifestation
        self.assertIn("Physical Reach Constraint Invariant", WRITER_SYSTEM_PROMPT)
        self.assertIn("Claimed Prop Manifestation Invariant", WRITER_SYSTEM_PROMPT)
        self.assertIn("Physical Reach Audit", CONTINUITY_CRITIC_PROMPT)
        self.assertIn("Claimed Prop Manifestation", CONTINUITY_CRITIC_PROMPT)

        # Item 3: Spoken Causal Exclusivity & Action Physicality
        self.assertIn("Spoken Causal Exclusivity Invariant", WRITER_SYSTEM_PROMPT)
        self.assertIn("Action Physicality & Arrest Staging Invariant", WRITER_SYSTEM_PROMPT)
        self.assertIn("Causal Exclusivity & Spoken Deductive Closure", LOGIC_CRITIC_PROMPT)
        self.assertIn("Action Physicality Audit", CONTINUITY_CRITIC_PROMPT)

        # Item 4: Timeline Lock-In & Scene Resolution
        self.assertIn("Timeline & Transportation Lock-In Invariant", WRITER_SYSTEM_PROMPT)
        self.assertIn("Scene Resolution & Closing Transition Invariant", WRITER_SYSTEM_PROMPT)
        self.assertIn("Timeline & Transportation Lock-In", LOGIC_CRITIC_PROMPT)
        self.assertIn("Scene Resolution & Transition", FORMAT_CRITIC_PROMPT)

    def test_vintage_tell_script_passes_linter_and_invariants(self):
        """Verify that 'The Vintage Tell' script incorporates:
        1. Clean PENCIL prop declaration in PROPS (replacing inline stub)
        2. Spoken timeline trap lock-in ('trunk of my car tonight')
        3. Grounded physical arrest and FADE OUT transition
        4. TypeScript linter passes with 0 warnings and render-ready status
        """
        script_path = os.path.join(
            self.workspace_dir,
            "scripts", "writer", "output", "one_room_mystery_20260907_122102", "the_vintage_tell.nss.md"
        )
        self.assertTrue(os.path.exists(script_path), f"Script not found at {script_path}")

        with open(script_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Item 1: PENCIL prop declaration
        self.assertIn("$PENCIL: A worn, stubby yellow graphite pencil", content)
        self.assertIn("placement: held(@COLBY)", content)
        self.assertNotIn("$PENCIL{", content)  # No inline stubs

        # Item 2: Spoken timeline trap lock-in
        self.assertIn("trunk of my car tonight", content)

        # Item 3: Grounded arrest and closing transition
        self.assertIn("Two uniformed officers step in through the {archway_zone}", content)
        self.assertIn("FADE OUT.", content)

        # Linter verification
        cmd = ["npx", "tsx", "scripts/generator/cli.ts", "lint", script_path, "--draft"]
        res = subprocess.run(
            cmd,
            cwd=self.workspace_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"Linter failed:\n{res.stdout}\n{res.stderr}")
        self.assertIn("0 warning(s)", res.stdout)
        self.assertIn("render-ready", res.stdout)

    def test_story_extractor_retrieval(self):
        """Verify story extractor retrieves accurate full prompts across titles and indices."""
        from story_extractor import get_story_prompt, format_script_writer_command

        # 1. Test Sixty Hertz in open_line by title
        story_sixty = get_story_prompt("open_line", "Sixty Hertz")
        self.assertIsNotNone(story_sixty)
        self.assertEqual(story_sixty["title"], "Sixty Hertz")
        self.assertEqual(story_sixty["idea_index"], 1)
        self.assertIn("A ransom caller claims he's holding a diplomat's son", story_sixty["prompt"])
        self.assertIn("mains hum under his voice is 60Hz", story_sixty["prompt"])

        # 2. Test Sediment in one_room_mystery by index
        story_sediment = get_story_prompt("one_room_mystery", 2)
        self.assertIsNotNone(story_sediment)
        self.assertEqual(story_sediment["title"], "Sediment")
        self.assertIn("A wine bottle standing upright on the table", story_sediment["prompt"])

        # 3. Test format_script_writer_command
        cmd = format_script_writer_command("open_line", story_sixty["prompt"])
        self.assertIn("--genre open_line", cmd)
        self.assertIn("--prompt", cmd)
        self.assertIn("A ransom caller claims", cmd)

    def test_generic_fallback_prompt_generation(self):
        """Verify dynamic generic fallback behavior for unlisted or custom genres."""
        from genre_prompts import (
            get_genre_architect_prompt,
            get_causal_gate_prompt,
            get_logic_critic_prompt,
            get_continuity_critic_prompt,
        )

        mock_genre_cfg = {
            "genre_id": "custom_cyberpunk_heist",
            "display_name": "Custom Cyberpunk Heist",
            "description": "An experimental custom bottle thriller.",
            "parts_count": 4,
            "target_seconds": 120,
            "max_words_per_part": 110,
        }

        # 1. Architect prompt should use universal high-stakes drama fallback
        arch_prompt = get_genre_architect_prompt("custom_cyberpunk_heist", mock_genre_cfg, "")
        self.assertIn("Dramatic Structure (Universal High-Stakes Conflict)", arch_prompt)
        self.assertIn("Inciting Premise / Crisis", arch_prompt)
        self.assertIn("Surface Status Quo", arch_prompt)
        self.assertIn("The Tell / Physical Contradiction", arch_prompt)
        self.assertIn("The Dramatic Reversal", arch_prompt)

        # 2. Causal gate prompt
        gate_prompt = get_causal_gate_prompt("custom_cyberpunk_heist", mock_genre_cfg)
        self.assertIn("Causal Validation Gatekeeper", gate_prompt)
        self.assertNotIn("suspects casually socializing or drinking at an active homicide scene", gate_prompt)

        # 3. Logic critic prompt
        logic_prompt = get_logic_critic_prompt("custom_cyberpunk_heist", mock_genre_cfg)
        self.assertIn("Dramatic Logic & Narrative Verification Critic", logic_prompt)

        # 4. Continuity critic prompt
        cont_prompt = get_continuity_critic_prompt("custom_cyberpunk_heist", mock_genre_cfg)
        self.assertIn("Scene Continuity & Spatial Staging Critic", cont_prompt)

        # 5. Compiler should compile without error for custom genre
        custom_outline = StoryOutline(
            title="NEON PROTOCOL",
            genre_id="custom_cyberpunk_heist",
            logline="A hacker discovers their partner bypassed security from inside the safehouse.",
            setting=SettingSpec(
                set_id="safehouse",
                exists_in_catalog=False,
                slug="INT. SAFEHOUSE - NIGHT",
                desc="A cramped neon-lit room.",
                zones=["server_rack", "workbench"],
            ),
            characters=[
                CharacterSpec(
                    name="@VAL",
                    sex="female",
                    age="20s",
                    role="Hacker",
                    dna="Asymmetrical cut, silver wireframe glasses, leather jacket.",
                    wardrobe_default="Worn black leather bomber jacket over dark grey tee.",
                )
            ],
            props=[
                PropSpec(
                    name="$DECK",
                    prompt="A cracked cyberdeck with fiber optic cable.",
                    narrative_role="solving_clue",
                    held_by="@VAL",
                )
            ],
            parts=[
                PartOutline(
                    part_number=1,
                    title="The Breach",
                    dramatic_goal="Discover internal IP ping anomaly",
                    key_props_used=["$DECK"],
                    part_cliffhanger="IP is internal",
                )
            ],
            incident_or_premise="Internal breach detected",
            status_quo_baseline="Safehouse perimeter is secure",
            anomaly_or_flaw="Local fiber loop ping is 0.2ms",
            dramatic_reversal="The intruder is sitting across the table",
        )
        header = compile_nss_header(custom_outline)
        self.assertIn("Genre: custom_cyberpunk_heist", header)
        self.assertIn("@VAL", header)
        self.assertIn("$DECK", header)
        self.assertIn("placement: held(@VAL)", header)


if __name__ == "__main__":
    unittest.main()
