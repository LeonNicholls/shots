"""Stage 3 (card conversion), Stage 5 (pass/fail triage critic), and Stage 5.5 (slate diversity pass).

The critic never scores or ranks entertainment quality: TTCW found LLM judges don't correlate
with experts on creativity, so creative selection stays with the human.
"""

import json
from typing import Callable

import llm
from idea_schemas import (
    AnyDraft,
    DramaticEngine,
    FeatureSpineDraft,
    IdeaCardDraft,
    SeedTuple,
    SlateDiversityVerdict,
    TriageVerdict,
)
from seeds import NEW_SET

StructuredGenerator = Callable[[str, str, type], object]

CONVERTER_SYSTEM = (
    "You convert a freeform short-drama pitch into a structured IdeaCardDraft. Preserve the pitch's human specifics; "
    "do not add extra plot twists or rename characters. Fill reasoning fields (dramatic_engine, suspense_mode, engine, central_conflict, "
    "visual_externalization, turning_point, turn_type, why_not_just, resolved_set_id, setting, cast_size) BEFORE "
    "title, logline and prompt. `resolved_set_id` MUST equal the provided LOCATION SET ID (and `setting` + `prompt` "
    "must take place in that exact standing set unless LOCATION SET ID is 'new_set'). "
    "The 'prompt' field is a 60-140 word premise in plain, specific prose (who, where, the human conflict/stakes, "
    "visible behavior/props, and the turning point) — handed verbatim to a screenplay writer."
)

FEATURE_CONVERTER_SYSTEM = (
    "You convert a freeform feature-film pitch into a structured FeatureSpineDraft (6 to 8 ~10-minute sequences). "
    "Fill character/thematic reasoning fields and `recurring_cast` (with canonical `@CHAR_ID`, `dna_summary`, `voice_hint`, and `arc_summary`) "
    "BEFORE sequences, title, logline and prompt. "
    "Every sequence MUST reference a valid `arena_genre_id` from VALID ARENA GENRE IDS and a valid `set_id` from "
    "CATALOG SET IDS (or 'new_set'), include `entering_state`, `exiting_state_delta`, and `carryover_props` for chapter-to-chapter continuity, "
    "and carry an 80-140 word standalone `sequence_prompt` playable directly by the short-form NSS writer."
)

CRITIC_SYSTEM = (
    "You are a strict development executive doing PASS/FAIL triage of drama idea cards for a studio "
    "that films contained 3D sets with small casts. You do NOT compute numeric ratings — only whether a card clears each boolean gate:\n"
    "- genre_fit: fits the arena's parts/cast constraints AND honors its assigned `dramatic_engine` "
    "(FAIL if a non-mystery engine like `moral_dilemma`, `relationship_faultline`, `pressure_escalation`, or "
    "`worldview_collision` was turned into a Columbo-style detective/alibi forensic-clue 'gotcha').\n"
    "- producible: cast size fits the capability profile, the physical staging/subtext can be SEEN on camera "
    "in a 16:9 widescreen frame (no off-screen lab results, databases or crowds), AND when ASSIGNED SET ID is not 'new_set', "
    "both `resolved_set_id` and the story's actual location match that exact standing set.\n"
    "- earned_turn: for general dramas, the climax's choice or relational shift grows organically from earlier character "
    "stakes without melodramatic deus ex machina; for `epistemic_reversal`, the decisive clue is visible before the reveal.\n"
    "- cliche_free: uses none of the banned tropes and the logline does not over-explain its subtext.\n"
    "- anti_formula: clears the anti-tedium check — FAIL if the premise relies on an artificial '4 minutes until relief shift / door lock' countdown, "
    "two stiff bureaucrats sliding a hidden manila folder or numbered form across a desk in Part 3, or violates an assigned "
    "`dramatic_irony_open_cards` suspense mode by hiding the whole conflict until a late paper reveal.\n"
    "Give a one-sentence reason before each verdict. If any gate fails, write concrete repair_instructions."
)

SLATE_CRITIC_SYSTEM = (
    "You audit a batch of story cards ONLY for structural plot-skeleton redundancy across the batch. "
    "You NEVER score, rank, or judge which idea is 'better' or 'more entertaining'.\n"
    "Two cards are structural clones if, after stripping away surface professions, character names, and specific props, "
    "they execute the SAME underlying plot formula (for example: 'a specialist fabricates a technical alibi, unaware "
    "a physical property of their own tool disproves their timeline', or 'estranged relatives argue over an heirloom "
    "until a hidden compartment reveals the deceased's true message').\n"
    "For each group of 2+ clones, keep the lowest-numbered card (`keep_card_number`), list the rest in "
    "`duplicate_card_numbers`, name the shared skeleton in `plot_skeleton_reason`, and give concrete `pivot_instructions` "
    "telling the writer how to fundamentally change the plot skeleton and conflict dynamic while keeping the card's "
    "assigned `dramatic_engine` (unless LOCKED DRAMATIC ENGINE is absent and multiple `epistemic_reversal` mysteries "
    "repeat the same trap, in which case shifting the duplicate to `moral_dilemma`, `relationship_faultline`, "
    "`pressure_escalation`, or `worldview_collision` is allowed). Never pivot a human-drama card into an alibi-busting "
    "gotcha. If all cards have distinct plot skeletons, return an empty `clone_groups` list."
)


def convert_pitch(
    pitch_text: str,
    seed: SeedTuple,
    repair_notes: str = "",
    valid_arena_ids: list[str] | None = None,
    catalog_set_ids: list[str] | None = None,
    structured: StructuredGenerator = llm.generate_structured,
) -> AnyDraft:
    prompt = (
        f"PITCH:\n{pitch_text}\n\n"
        f"DRAMATIC ENGINE: {seed.dramatic_engine.value}\n"
        f"MOVIE GENRE / TONE: {seed.story_genre} / {seed.tone_register}\n"
        f"LOCATION SET ID: {seed.set_id}\n"
    )
    if seed.suspense_mode:
        prompt += f"SUSPENSE MODE: {seed.suspense_mode}\n"
    if seed.scale == "feature":
        prompt += (
            f"VALID ARENA GENRE IDS: {', '.join(valid_arena_ids or [seed.genre_id])}\n"
            f"CATALOG SET IDS: {', '.join((catalog_set_ids or []) + [NEW_SET])}\n"
        )
    if repair_notes:
        prompt += (
            "\nA reviewer flagged issues with the previous card. Revise the card to fix them while keeping "
            f"its human core:\n{repair_notes}\n"
        )
    system = FEATURE_CONVERTER_SYSTEM if seed.scale == "feature" else CONVERTER_SYSTEM
    schema = FeatureSpineDraft if seed.scale == "feature" else IdeaCardDraft
    return structured(system, prompt, schema)


def _deterministic_constraints_failure(
    draft: AnyDraft,
    seed: SeedTuple | None,
    catalog_sets: dict | None,
    valid_arena_ids: list[str] | None,
) -> tuple[str, str] | None:
    """Catch hard set/arena ID mismatches deterministically so `resolved_set_id` never drifts from `seed.set_id`."""
    if seed is not None and isinstance(draft, IdeaCardDraft):
        if seed.set_id != NEW_SET and draft.resolved_set_id != seed.set_id:
            spec = (catalog_sets or {}).get(seed.set_id, {})
            return (
                f"resolved_set_id '{draft.resolved_set_id}' does not match assigned standing set '{seed.set_id}'.",
                f"Set resolved_set_id to '{seed.set_id}' and stage `setting` and `prompt` inside '{seed.set_id}' ({spec.get('summary', '')}).",
            )
    if isinstance(draft, FeatureSpineDraft):
        valid_arenas = set(valid_arena_ids or ())
        valid_sets = set((catalog_sets or {}).keys()) | {NEW_SET}
        bad_arenas = [s.arena_genre_id for s in draft.sequences if valid_arenas and s.arena_genre_id not in valid_arenas]
        bad_sets = [s.set_id for s in draft.sequences if catalog_sets is not None and s.set_id not in valid_sets]
        if bad_arenas or bad_sets:
            problems = []
            fixes = []
            if bad_arenas:
                problems.append(f"unknown sequence arena_genre_id(s): {', '.join(bad_arenas)}")
                fixes.append(f"use only valid arena_genre_id values: {', '.join(sorted(valid_arenas))}")
            if bad_sets:
                problems.append(f"unknown sequence set_id(s): {', '.join(bad_sets)}")
                fixes.append("use only catalog set_ids or 'new_set'")
            return ("; ".join(problems), "; ".join(fixes))
    return None


def triage(
    draft: AnyDraft,
    genre_context: str,
    capability_profile: dict,
    banned_tropes: list[str],
    seed: SeedTuple | None = None,
    catalog_sets: dict | None = None,
    valid_arena_ids: list[str] | None = None,
    structured: StructuredGenerator = llm.generate_structured,
) -> TriageVerdict:
    capability = {
        key: capability_profile.get(key)
        for key in ("cast_constraints", "blocking_constraints", "set_and_lighting_constraints")
        if key in capability_profile
    }
    set_note = ""
    if seed is not None:
        spec = (catalog_sets or {}).get(seed.set_id, {})
        suspense_line = f"ASSIGNED SUSPENSE MODE: {seed.suspense_mode}\n" if seed.suspense_mode else ""
        set_note = (
            f"\nASSIGNED DRAMATIC ENGINE: {seed.dramatic_engine.value}\n"
            f"{suspense_line}"
            f"ASSIGNED SET ID: {seed.set_id}"
            + (f" ({spec.get('summary', '')})" if spec.get("summary") else "")
            + "\n"
        )
    prompt = (
        f"{genre_context}{set_note}\n"
        f"CAPABILITY PROFILE:\n{json.dumps(capability, indent=1)}\n\n"
        "BANNED TROPES:\n" + "\n".join(f"- {t}" for t in banned_tropes) + "\n\n"
        f"IDEA CARD:\n{draft.model_dump_json(indent=1)}"
    )
    verdict: TriageVerdict = structured(CRITIC_SYSTEM, prompt, TriageVerdict)
    det_failure = _deterministic_constraints_failure(draft, seed, catalog_sets, valid_arena_ids)
    if det_failure is not None:
        reason, fix = det_failure
        combined_fix = f"{verdict.repair_instructions} {fix}".strip()
        verdict = verdict.model_copy(
            update={"producible": False, "producible_reason": reason, "repair_instructions": combined_fix}
        )
    if seed is not None and draft.dramatic_engine != seed.dramatic_engine:
        fix = f"Keep dramatic_engine='{seed.dramatic_engine.value}' and structure the story around that engine."
        verdict = verdict.model_copy(
            update={
                "genre_fit": False,
                "genre_fit_reason": f"Card changed dramatic_engine from '{seed.dramatic_engine.value}' to '{draft.dramatic_engine.value}'.",
                "repair_instructions": f"{verdict.repair_instructions} {fix}".strip(),
            }
        )
    return verdict


def audit_slate_diversity(
    drafts: list[AnyDraft],
    locked_engine: DramaticEngine | None = None,
    structured: StructuredGenerator = llm.generate_structured,
) -> SlateDiversityVerdict:
    """Identify intra-batch plot-skeleton clones without judging entertainment quality."""
    if len(drafts) < 2:
        return SlateDiversityVerdict(structural_summary="fewer than 2 cards", clone_groups=[])

    rows = []
    for idx, d in enumerate(drafts, start=1):
        if isinstance(d, IdeaCardDraft):
            detail = f"conflict={d.central_conflict} | turn={d.turning_point}"
        else:
            detail = f"want={d.protagonist_want} | choice={d.climactic_choice}"
        rows.append(
            f"{idx}. [{d.dramatic_engine.value} / {d.turn_type.value}] {d.title}: {d.logline} ({detail})"
        )
    lock_header = (
        f"LOCKED DRAMATIC ENGINE: {locked_engine.value} (pivot_instructions MUST stay within `{locked_engine.value}`)\n"
        if locked_engine is not None
        else ""
    )
    prompt = f"{lock_header}BATCH SLATE:\n" + "\n".join(rows)
    return structured(SLATE_CRITIC_SYSTEM, prompt, SlateDiversityVerdict)
