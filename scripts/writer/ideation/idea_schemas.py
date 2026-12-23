"""Pydantic models for the ideation pipeline.

Field order matters for schema-constrained Gemini calls: the model emits keys in
schema order, so reasoning fields come BEFORE the answer fields they justify.
"""

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DramaticEngine(str, Enum):
    """Pluggable dramatic engines so ideation spans human drama, suspense, and mystery — not only 'gotcha' puzzles."""
    MORAL_DILEMMA = "moral_dilemma"
    RELATIONSHIP_FAULTLINE = "relationship_faultline"
    PRESSURE_ESCALATION = "pressure_escalation"
    WORLDVIEW_COLLISION = "worldview_collision"
    EPISTEMIC_REVERSAL = "epistemic_reversal"


class SuspenseMode(str, Enum):
    """How moment-to-moment entertainment tension operates on camera (breaks monotonous Part-3 secret withholding)."""
    DRAMATIC_IRONY_OPEN_CARDS = "dramatic_irony_open_cards"
    ACTIVE_IMPROVISATION = "active_improvisation"
    ESCALATING_SNOWBALL = "escalating_snowball"
    CAT_AND_MOUSE = "cat_and_mouse"
    SLOW_BURN_REVEAL = "slow_burn_reveal"


class TurnType(str, Enum):
    """Closed vocabulary of dramatic and epistemic turns so the fingerprint compares structure, not prose."""
    # Human drama & character turns
    COSTLY_SACRIFICE = "costly_sacrifice"
    ALLEGIANCE_SHIFT = "allegiance_shift"
    CONFESSION_OR_SURRENDER = "confession_or_surrender"
    MUTUAL_COMPROMISE = "mutual_compromise"
    ROLE_REVERSAL = "role_reversal"
    ESCALATION_BACKFIRE = "escalation_backfire"
    UNSPOKEN_TRUTH_SURFACED = "unspoken_truth_surfaced"
    MORAL_INVERSION = "moral_inversion"
    # Epistemic / mystery turns
    EXPERTISE_TRAP = "expertise_trap"
    SELF_INCRIMINATION = "self_incrimination"
    HIDDEN_IDENTITY = "hidden_identity"
    FALSE_VICTIM = "false_victim"
    TIME_DISPLACEMENT = "time_displacement"
    UNRELIABLE_RECORD = "unreliable_record"
    HIDDEN_WITNESS = "hidden_witness"
    OTHER = "other"


ScaleMode = Literal["short", "feature"]


class SeedTuple(BaseModel):
    """One deterministic combination of structural ingredients (Stage 1)."""
    model_config = ConfigDict(frozen=True)

    genre_id: str
    scale: ScaleMode = "short"
    dramatic_engine: DramaticEngine = DramaticEngine.MORAL_DILEMMA
    story_genre: str = "drama"
    # Human-centered axes (used when dramatic_engine != EPISTEMIC_REVERSAL)
    relational_dynamic: str = ""
    human_stake: str = ""
    # Epistemic axes (used when dramatic_engine == EPISTEMIC_REVERSAL)
    mechanism_family: str = ""
    irony_type: str = ""
    collision_domain: str = ""
    suspense_mode: str = ""
    tone_register: str = "raw_naturalism"
    set_id: str = "new_set"
    premise_spark_id: str
    premise_spark_text: str
    archetype_graft: str
    # Sampled names counter the LLM habit of reusing the same few names ("Arthur", "Vance", "Miller").
    # Not part of the fingerprint: names are surface, not structure.
    character_names: tuple[str, ...] = ()

    def primary_axis(self) -> str:
        if self.dramatic_engine == DramaticEngine.EPISTEMIC_REVERSAL:
            return self.mechanism_family
        return self.relational_dynamic

    def secondary_axis(self) -> str:
        if self.dramatic_engine == DramaticEngine.EPISTEMIC_REVERSAL:
            return self.irony_type
        return self.human_stake

    def partial_key(self) -> tuple[str, str, str, str, str, str]:
        """The fingerprint components known before generation (turn_type is not)."""
        return (
            self.scale,
            self.dramatic_engine.value,
            self.primary_axis(),
            self.secondary_axis(),
            self.set_id,
            self.archetype_graft,
        )


class IdeaCardDraft(BaseModel):
    """Schema-constrained conversion target for a short-form (<10m) pitch (Stage 3). Reasoning first."""
    dramatic_engine: DramaticEngine
    suspense_mode: SuspenseMode = Field(
        default=SuspenseMode.DRAMATIC_IRONY_OPEN_CARDS,
        description="Moment-to-moment suspense mechanic (e.g. open-card dramatic irony vs. active improvisation vs. cat-and-mouse).",
    )
    engine: str = Field(description="What makes this watchable in <10 minutes: the immediate human hook and dramatic pull.")
    central_conflict: str = Field(description="The core human dilemma, incompatible desires, or central irony in one sentence.")
    visual_externalization: str = Field(description="How subtext, power shifts, or stakes play visibly on camera via physical behavior, blocking, or props.")
    turning_point: str = Field(description="The earned irreversible choice, relational shift, or fair-play reveal at the climax.")
    turn_type: TurnType
    why_not_just: str = Field(description="Why neither character can simply walk out or take the obvious shortcut.")
    resolved_set_id: str = Field(description="Exact standing set_id used (matching LOCATION SET ID, or 'new_set' if a new location was requested).")
    setting: str = Field(description="Where it happens, in one sentence, consistent with resolved_set_id.")
    cast_size: int = Field(ge=1, le=6, description="On-camera speaking characters.")
    title: str
    logline: str = Field(description="One sentence, under 35 words.")
    prompt: str = Field(description="60-140 word premise in plain, specific prose, given verbatim to the script writer.")


class FeatureCastMember(BaseModel):
    """Recurring character whose name, @ID, visual DNA, and vocal cadence stay locked across all feature sequences."""
    char_id: str = Field(default="", description="Canonical NSS handle such as '@MARA_CHEN'.")
    name: str = Field(description="Full character name used across sequence prompts.")
    role: str = Field(description="Dramatic role across the feature (e.g. 'protagonist', 'antagonist', 'ally').")
    dna_summary: str = Field(description="Consistent age, physical traits, baseline wardrobe, and unique visual identifier.")
    voice_hint: str = Field(default="", description="Consistent vocal cadence, register, and speech habit across sequences.")
    arc_summary: str = Field(default="", description="How this character shifts from Sequence 1 to the climax.")


class FeatureSequenceBeat(BaseModel):
    """One ~10-minute sequence of a feature film, playable directly by the NSS short-form writer."""
    sequence_number: int = Field(ge=1, le=8)
    arena_genre_id: str = Field(description="Existing NSS arena genre_id for staging this sequence (e.g. 'dinner', 'transit_ride', 'interrogation', 'walk_and_talk', 'family_ensemble', 'golden_hour_exterior', 'contact_drama').")
    set_id: str = Field(description="Catalog standing set_id for this sequence, or 'new_set'.")
    dramatic_engine: DramaticEngine
    value_shift: str = Field(description="Irreversible shift across this sequence (e.g. 'Tentative Trust -> Mutual Suspicion').")
    entering_state: str = Field(default="", description="Emotional, relational, and plot state entering this sequence from the prior chapter.")
    exiting_state_delta: str = Field(default="", description="Concrete irreversible state change handed off to the next sequence.")
    carryover_props: list[str] = Field(default_factory=list, description="Recurring physical props carried into or out of this sequence.")
    sequence_title: str
    sequence_prompt: str = Field(description="80-140 word standalone premise for this ~10-minute sequence, playable directly by main.py --genre <arena_genre_id>.")


class FeatureSpineDraft(BaseModel):
    """Schema-constrained conversion target for a feature film spine (Stage 3, --scale feature). Reasoning first."""
    dramatic_engine: DramaticEngine
    protagonist_want: str = Field(description="Concrete external goal driving the protagonist across the film.")
    protagonist_need: str = Field(description="Deeper internal truth or transformation the protagonist resists.")
    central_lie: str = Field(description="Flawed belief the protagonist clings to in Act I.")
    thematic_question: str = Field(description="Core human or moral question tested across every sequence.")
    antagonistic_force: str = Field(description="Person, relationship, or institution opposing the protagonist, with defensible human motives.")
    midpoint_shift: str = Field(description="Irreversible midpoint turn that raises the personal cost of the external goal.")
    climactic_choice: str = Field(description="Final irreversible choice between external want and internal need.")
    turn_type: TurnType
    why_not_just: str = Field(description="Why the protagonist cannot walk away from this conflict.")
    resolved_set_id: str = Field(description="Primary anchor standing set_id (or 'new_set').")
    cast_size: int = Field(ge=2, le=8, description="Core recurring speaking cast across the feature.")
    recurring_cast: list[FeatureCastMember] = Field(
        default_factory=list,
        description="Core recurring cast members locked across all sequences for visual and vocal continuity.",
    )
    sequences: list[FeatureSequenceBeat] = Field(min_length=6, max_length=8, description="6 to 8 ~10-minute sequences composing the feature film.")
    title: str
    logline: str = Field(description="One sentence, under 40 words.")
    prompt: str = Field(description="120-200 word feature treatment overview.")


AnyDraft = IdeaCardDraft | FeatureSpineDraft


class TriageVerdict(BaseModel):
    """Pass/fail gates only — deliberately no numeric rating field (Stage 5). Reasoning before each verdict."""
    genre_fit_reason: str
    genre_fit: bool
    producible_reason: str
    producible: bool
    earned_turn_reason: str
    earned_turn: bool
    cliche_reason: str
    cliche_free: bool
    anti_formula_reason: str = ""
    anti_formula: bool = True
    repair_instructions: str = Field(description="Concrete fixes for every failed gate; empty if all pass.")

    def passed(self) -> bool:
        return self.genre_fit and self.producible and self.earned_turn and self.cliche_free and self.anti_formula

    def failure_summary(self) -> str:
        failures = []
        if not self.genre_fit:
            failures.append(f"genre_fit: {self.genre_fit_reason}")
        if not self.producible:
            failures.append(f"producible: {self.producible_reason}")
        if not self.earned_turn:
            failures.append(f"earned_turn: {self.earned_turn_reason}")
        if not self.cliche_free:
            failures.append(f"cliche: {self.cliche_reason}")
        if not self.anti_formula:
            failures.append(f"anti_formula: {self.anti_formula_reason}")
        return "; ".join(failures)


class SlateCloneGroup(BaseModel):
    """One group of structurally redundant cards within a batch (Stage 5.5). Reasoning before indices."""
    plot_skeleton_reason: str = Field(description="One sentence naming the shared underlying plot formula, ignoring surface professions or props.")
    pivot_instructions: str = Field(description="Concrete structural change required so duplicates no longer repeat this plot formula.")
    keep_card_number: int = Field(ge=1, description="1-based card number to keep as structural representative (do NOT judge entertainment quality).")
    duplicate_card_numbers: list[int] = Field(default_factory=list, description="1-based card numbers that repeat the same plot skeleton.")


class SlateDiversityVerdict(BaseModel):
    """Batch-level structural deduplication — deliberately no quality/entertainment score."""
    structural_summary: str = Field(description="Brief map of plot skeletons present across the batch.")
    clone_groups: list[SlateCloneGroup] = Field(default_factory=list)


IdeaStatus = Literal["candidate", "selected", "rejected"]


class IdeaCard(BaseModel):
    """A stored idea. Keys genre_id/title/prompt/category_tag mirror fixtures/story_matrix.json.

    Provenance fields (seed, persona) are copied by code from the SeedTuple, never generated.
    """
    fingerprint: str
    genre_id: str
    scale: ScaleMode = "short"
    title: str
    prompt: str
    category_tag: str
    draft: AnyDraft
    seed: SeedTuple
    persona: str
    pitch: str
    status: IdeaStatus = "candidate"
    created_at: str


def fingerprint_for(seed: SeedTuple, turn_type: TurnType) -> str:
    """Structural fingerprint: StoryScope shows AI homogenization is structural, so dedupe on structure."""
    parts = (seed.genre_id, *seed.partial_key(), turn_type.value)
    return "|".join(parts)
