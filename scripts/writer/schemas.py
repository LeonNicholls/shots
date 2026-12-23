"""Pydantic schemas for structured agent outputs in the micro-video script writer."""

from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field, model_validator


CardinalWall = Literal["north", "south", "east", "west"]

# Vocabularies mirror CoverageSchema in scripts/generator/schema.ts (NSS `== COVERAGE ==`).
CoverageShotSize = Literal["EWS", "WS", "MWS", "MS", "MCU", "CU", "ECU", "OTS", "POV", "INSERT"]
CoverageHeight = Literal["eye_level", "low", "high", "overhead", "dutch"]
CoverageOrientation = Literal["frontal", "three_quarter_front", "profile", "three_quarter_back", "back"]


# --- Narrative Architect Schemas ---------------------------------------------

class DialogueVoiceConstraints(BaseModel):
    """Syntactic and subtextual speech constraints keeping each character's dialogue distinct."""
    max_words_per_turn: int = Field(
        default=32,
        ge=4,
        le=80,
        description="Comfortable spoken word ceiling for an ordinary turn (typically 24-38 words; NEVER set below 20 unless the character is genuinely mute/taciturn, and never use this to force subjectless telegraphese)",
    )
    syntax_habit: str = Field(
        description="Distinctive natural spoken sentence rhythm using complete human syntax, contractions, and comma/period punctuation (e.g. 'unhurried plainspoken questions mixed with dry two-word follow-ups', 'courteous run-on excuses joined with commas' — NEVER 'clipped fragments', catalog lists, or em-dash '—' splices)"
    )
    lexical_register: Optional[str] = Field(
        default=None,
        description="Everyday spoken vocabulary, contractions, and conversational fillers/crutches — strictly plain human words rather than 3D prop specs or textbook/lab taxonomy",
    )
    cadence_variety: Optional[str] = Field(
        default=None,
        description="How turn length varies naturally across beats (e.g. mixing 2-5 word human reactions with complete 20-32 word thoughts, rather than uniform clipped shorthand)",
    )
    code_switching: Optional[str] = Field(
        default=None,
        description="How speech formality and politeness shift under rising pressure or toward this scene partner (e.g. dropping 'ma'am'/'Detective' once cornered)",
    )
    evasion_tactic: str = Field(
        description="How this character dodges direct emotional or factual pressure (e.g. 'pivots to a physical task', 'answers an accusation with procedure')"
    )
    forbidden_tics: List[str] = Field(
        default_factory=list,
        description="Phrases, exposition habits, or stock clichés this character would never speak aloud",
    )


class CharacterSpec(BaseModel):
    name: str = Field(description="Character name in ALL_CAPS (e.g., @MILLER)")
    sex: str = Field(description="Biological sex ('male', 'female')")
    age: str = Field(description="Age bracket (e.g., '50s')")
    role: str = Field(description="Role in story (e.g., 'Investigator', 'Suspect', 'Caller', 'Host')")
    dna: str = Field(description="Physical visual traits, facial features, posture, expression, attire (at least 10 chars)")
    voice: Optional[str] = Field(default=None, description="Voice file path or description")
    wardrobe_default: str = Field(description="Default wardrobe description")
    engine: Optional[str] = Field(default=None, description="Core acting engine / drive under pressure (e.g., 'Desperation to maintain status through rigid superiority')")
    tics: Optional[List[str]] = Field(default=None, description="Physical behavioural tics under pressure")
    mask_crack: Optional[str] = Field(default=None, description="Telltale break in composure under pressure")
    gait: Optional[str] = Field(default=None, description="Physical movement signature & weight distribution")
    business_default: Optional[str] = Field(default=None, description="Default physical prop/spatial activity")
    softening_target: Optional[str] = Field(default=None, description="Disarming trait or vulnerability")
    voice_profile: Optional[str] = Field(default=None, description="Vocal delivery texture and cadence")
    voice_constraints: Optional[DialogueVoiceConstraints] = Field(
        default=None,
        description="Distinctive spoken syntax, word-ceiling, and evasion habits so characters never sound interchangeable",
    )
    presence: Optional[str] = Field(default=None, description="Presence mode ('in_frame', 'voice_only', 'flashback_only', 'host')")
    scope: Optional[Literal["series", "episode"]] = Field(
        default=None,
        description="For anthology/series genres ('twist_tales', 'cursed_pawn_shop'): 'series' for recurring host/shopkeeper, 'episode' for episode-only characters",
    )
    audio_bed: Optional[Dict[str, str]] = Field(default=None, description="For voice_only characters: ambient sound layers { claimed: '...', actual: '...' }")
    render_fidelity: Optional[str] = Field(default=None, description="e.g. 'below_noise_floor' for silhouette or low-res surveillance entities")


class PropSpec(BaseModel):
    name: str = Field(description="Prop ID in ALL_CAPS with $ prefix (e.g., $TITANIUM_FLASK)")
    prompt: str = Field(description="Visual description of the prop (at least 5 chars)")
    spoken_referent: Optional[str] = Field(
        default=None,
        description="Plain, everyday phrase characters use when referring to this item out loud (e.g. 'that bag', 'these watches', 'drywall on the buckle', 'my tools' — NEVER 3D/catalog asset copy from prompt)",
    )
    narrative_role: str = Field(description="How this prop functions in the plot/clue")
    initial_placement: Optional[str] = Field(
        default=None,
        description=(
            "Explicit initial placement syntax: 'held(@COLBY)', 'surface({table}, center)', "
            "'wall({corkboard_zone}, west)', or 'floor({entrance})'"
        ),
    )
    held_by: Optional[str] = Field(default=None, description="Character name holding this prop initially if held (e.g. '@COLBY')")
    persists: Optional[bool] = Field(default=None, description="True if prop persists across loops or series episodes")
    series_persists: Optional[bool] = Field(default=None, description="True if prop persists across anthology/series episodes (e.g. host pocket watch or pawn shop ledger)")
    cycle_states: Optional[Dict[str, str]] = Field(default=None, description="Per-cycle states e.g. {'1': '...', '2': '...'} for time loops")


class ZoneSpec(BaseModel):
    id: str = Field(description="Zone anchor ID (e.g., 'sofa_zone')")
    posture: str = Field(description="Actor posture ('standing', 'seated', 'leaning', 'lying', 'crouching')")
    furniture: str = Field(description="Associated furniture or architectural fixture")
    facing: Optional[str] = Field(default=None, description="Facing direction ('north', 'south', 'east', 'west')")
    wall: Optional[str] = Field(default=None, description="Wall placement ('north', 'south', 'east', 'west')")
    role: Optional[str] = Field(default=None, description="Role hint (e.g. 'entrance', 'primary_seating')")


class PropPlacementSpec(BaseModel):
    id: str = Field(description="Prop ID with $ sigil (e.g., $CRYSTAL_DECANTER)")
    placement_type: str = Field(description="Placement classification ('surface', 'floor', 'held', 'wall')")
    zone: Optional[str] = Field(default=None, description="Target zone ID")
    surface: Optional[str] = Field(default=None, description="Target surface or furniture piece")
    character: Optional[str] = Field(default=None, description="Character holding prop if held")
    prompt: Optional[str] = Field(default=None, description="Visual description of the prop")
    role: Optional[str] = Field(default=None, description="Narrative role (e.g. 'solving_clue', 'hero')")


LightingExterior = Literal["day", "dusk", "night"]


class LightingStateSpec(BaseModel):
    """One time-of-day lighting state the set must support (e.g. dusk -> blue hour -> streetlight)."""
    id: str = Field(
        description="lower_snake_case state ID (e.g. 'dusk_amber', 'blue_hour', 'sodium_night')",
    )
    window_kelvin: int = Field(
        ge=1000, le=12000,
        description="Colour temperature in Kelvin of the light entering through the window in this state (e.g. 3200 amber dusk, 6500 blue hour, 2100 sodium streetlight)",
    )
    exterior: LightingExterior = Field(
        description="Exterior brightness class driving the window backdrop and world light: 'day', 'dusk', or 'night'",
    )


class SetSpec(BaseModel):
    set_id: str = Field(description="Unique lower_snake_case set identifier")
    slug: Optional[str] = Field(default=None, description="Scene heading (e.g. 'INT. ROOM - NIGHT')")
    description: Optional[str] = Field(default=None, description="Visual description of the set environment")
    dimensions_m: List[float] = Field(description="Room dimensions [width, depth, height] in meters")
    walls: dict = Field(description="Features per wall direction (north, south, east, west)")
    zones: List[ZoneSpec] = Field(description="Declared physical zones in the set")
    hero_props: List[PropPlacementSpec] = Field(description="Prop placements")
    lighting: dict = Field(description="Lighting setup (key, fill, contrast, palette)")
    compatible_archetypes: List[str] = Field(description="Compatible archetype classes (e.g. ['interior_standing_2p'])")
    cinematic_trope: Optional[str] = Field(default=None, description="Iconic movie trope archetype (e.g. 'fbi_wiretap_listening_post', 'emergency_911_dispatch_bunker', 'windowless_interrogation_box', 'corporate_legal_war_room')")
    lighting_preset: Optional[str] = Field(default=None, description="Cinematic lighting preset name (e.g. 'fbi_listening_post', 'emergency_dispatch', 'interrogation_box', 'noir_diner')")
    dressing_kits: Optional[List[str]] = Field(default=None, description="Dressing kit tags for compound prop clusters (e.g. ['listening_post_suite', 'venetian_blinds', 'surveillance_corkboard'])")
    lighting_states: Optional[List[LightingStateSpec]] = Field(
        default=None,
        description=(
            "Ordered time-of-day lighting states when the story's window light changes over time "
            "(e.g. dusk_amber 3200K dusk -> blue_hour 6500K dusk -> sodium_night 2100K night). null for a single lighting state."
        ),
    )


class SettingSpec(BaseModel):
    set_id: str = Field(description="Matching set_id from standing set catalog, or lower_snake_case ID if new")
    exists_in_catalog: bool = Field(description="True if set_id was found in standing sets catalog")
    slug: str = Field(description="Fountain scene heading (e.g., INT. GLASS CONFERENCE ROOM - NIGHT)")
    desc: str = Field(description="Visual description of the set environment")
    zones: List[str] = Field(description="Named zones in the set (e.g., ['table', 'glass_door', 'window'])")
    window_wall: Optional[CardinalWall] = Field(
        default=None,
        description=(
            "Wall ('north', 'south', 'east', 'west') holding the exterior window whose light the story depends on "
            "(e.g. time-of-day light changes, streetlight through blinds, a view outside). "
            "null if the story does not depend on window light."
        )
    )
    missing_set_description: Optional[str] = Field(
        default=None,
        description="If exists_in_catalog is False, provide a highly detailed 3D set design specification for Project Overlord."
    )
    missing_set_spec: Optional[SetSpec] = Field(
        default=None,
        description="If exists_in_catalog is False, provide a structured SetSpec object that can be passed directly to Project Overlord."
    )


PartTurnType = Literal[
    "inciting_hook",
    "complication_or_mistake",
    "reversal_or_betrayal",
    "costly_choice",
    "climactic_payoff",
]


class PartOutline(BaseModel):
    part_number: int = Field(description="Part number (1-4)")
    title: str = Field(description="Part title (e.g., 'Part 1: The Disarming Entrance')")
    dramatic_goal: str = Field(description="What occurs in this part")
    key_props_used: List[str] = Field(description="Props referenced in this part")
    part_cliffhanger: str = Field(description="Ending hook for video retention")
    turn_type: Optional[PartTurnType] = Field(
        default=None,
        description="Qualitative dramatic turn type at the end of this part (never repeat the same measurement beat across consecutive parts)",
    )
    value_shift: Optional[str] = Field(
        default=None,
        description="How the dramatic situation qualitatively shifts from start to end of this part (e.g. '+Control -> -Control when her trap exposes her own position') — purely quantitative updates of a number are forbidden",
    )
    free_variable_progression: Optional[str] = Field(
        default=None,
        description="When wardrobe/face are locked by test constraints, how unlocked variables (prop accumulation, physical fatigue, vocal strain, lighting & soundscape) visibly evolve in this part",
    )
    unspoken_truth: Optional[str] = Field(
        default=None,
        description="The underlying emotional or moral truth of this part that characters MUST NOT state literally aloud in dialogue",
    )
    surface_proxy: Optional[str] = Field(
        default=None,
        description="The concrete mundane task, object, or operational detail characters argue over instead of stating unspoken_truth",
    )


class ComparableBenchmark(BaseModel):
    reference_title: str = Field(description="Comparable feature film or prestige TV benchmark (e.g., 'The Guilty (2018)', 'Locke (2013)', 'Phone Booth (2002)', 'Buried (2010)')")
    protagonist_secret_or_personal_stake: str = Field(description="Personal history, flaw, or secret connecting the protagonist to the crisis so stakes are deeply personal rather than routine procedural duty")
    antagonist_inner_life_and_subtext: str = Field(description="How the antagonist sounds like a real human with an inner life, dark humor, evasion, and subtext—talking about one thing while meaning another")
    structural_misdirection: str = Field(description="How the story misdirects both protagonist and audience before the final reversal")


class AntagonistPlan(BaseModel):
    true_objective: str = Field(description="What the antagonist actually wants and why they chose this specific method")
    smartest_move: str = Field(description="What the smartest version of this antagonist does (avoiding clumsy volunteered alibi details)")
    gimmick_reversal: str = Field(description="How the antagonist exploits or inverts the core premise mechanic against the protagonist (e.g. hearing bells through the protagonist's open mic)")


class ProtagonistArc(BaseModel):
    mistake_or_false_assumption: str = Field(description="Where the protagonist is wrong at least once or falls for a feint (competence without friction is a procedure, not a drama)")
    costly_choice: str = Field(description="A concrete dilemma where the protagonist must risk something personal, break protocol, or pay a real cost")


class PlausibilityItem(BaseModel):
    question: str = Field(description="Audience 'Why doesn't the protagonist just...?' question (e.g. 'Why not call SWAT/backup?', 'Why not trace the call?', 'Why is she alone?')")
    on_page_answer: str = Field(description="How this question is answered organically in a single line or action beat on the page")


class EndingPayoff(BaseModel):
    part_1_plant: str = Field(description="Specific prop, detail, or line planted in Part 1 that pays off in the finale")
    final_turn: str = Field(description="The climactic reversal or sting that pays off part_1_plant without recapping prior numbers or having the antagonist admit the twist early")
    final_image: str = Field(description="The decisive closing visual shot")
    emotional_wound_resolution: Optional[str] = Field(
        default=None,
        description="How the climax resolves the core human/emotional wound of the occasion (e.g. exonerating a sibling from guilt over a parent's death, rather than only proving a paper/financial technicality)",
    )
    stated_scene_rule_payoff: Optional[str] = Field(
        default=None,
        description="If a character states a binding scene rule or condition (e.g. 'anyone who leaves the table forfeits'), how that rule is strictly respected throughout and either paid off or deliberately broken on screen",
    )


class CausalLedger(BaseModel):
    incident_time: str = Field(description="When the central crime/incident/anomaly occurred (e.g., '5:00 PM')")
    discovery_time: str = Field(description="When incident was discovered, reported, or police entered (e.g., '10:15 PM')")
    claimed_timeline: str = Field(description="Suspect/speaker's claimed sequence of events with exact timestamps")
    actual_timeline: str = Field(description="True chronological sequence of events with exact timestamps")
    physical_rate_or_duration: str = Field(description="Scientifically grounded rate/duration of physical processes (e.g. sedimentation, cooling, drying, transit, signal latency)")
    causal_exclusivity: str = Field(description="Why the physical evidence uniquely attributes to the subject and explicitly rules out third parties, the victim/homeowner, or ambient defaults")


# --- Genre-Specific Declaration Specs ----------------------------------------

class LoopSpec(BaseModel):
    trigger: str = Field(description="Action/event that resets the loop (e.g. 'opening the {door}')")
    reset_state: Dict[str, str] = Field(description="State of entities upon reset (e.g. {'@IRIS': '{bed} lying, waking', '$BRASS_CLOCK': 'surface({desk}), hands at 3:33'})")
    persists: List[str] = Field(default_factory=list, description="Props that persist across loops (e.g. ['$NOTEBOOK'])")
    anchors: List[str] = Field(default_factory=list, description="Sensory anchors that stay identical (e.g. ['hands at 3:33', 'neon blink rhythm'])")


class CameraSpec(BaseModel):
    id: str = Field(description="Camera identifier with % prefix (e.g. '%CAM_01_OFFICE' or '%STUDIO_A')")
    mount: str = Field(description="Mount position, e.g. 'wall(south, {office_desk}), height_m: 2.5'")
    lens: str = Field(description="Lens description, e.g. '2.8mm wide, tilt: -25'")
    mode: str = Field(description="Camera mode, e.g. 'color_lowlight', 'ir_nightvision', 'broadcast_clean'")
    degradation: Optional[str] = Field(default=None, description="Visual degradation e.g. '720p, 12fps, h264_macroblocking'")
    osd: Optional[str] = Field(default=None, description="OSD timestamp format e.g. 'CAM 01 | %H:%M:%S'")


class GraphicSpec(BaseModel):
    id: str = Field(description="Graphic identifier with ^ prefix (e.g. '^BUG', '^TICKER', '^LOWER_THIRD')")
    kind: str = Field(description="Graphic type ('bug', 'ticker', 'lower_third', 'pip')")
    position: str = Field(description="Screen position ('top_left', 'bottom', 'lower_third')")
    style: str = Field(description="Visual style and label text")


class SeriesSpec(BaseModel):
    series_id: str = Field(description="Series identifier")
    episode: int = Field(default=1, description="Episode number")
    standing_set: str = Field(description="Recurring standing set ID")
    recurring_cast: List[str] = Field(default_factory=list, description="Recurring characters")
    series_persists: List[str] = Field(default_factory=list, description="Props persisting across episodes")
    series_anchors: List[str] = Field(default_factory=list, description="Sensory anchors for the series")


class MotifSpec(BaseModel):
    name: str = Field(description="Motif name with & prefix (e.g. '&RED_SCARF', '&BLUE_FLAME')")
    dna: str = Field(description="Visual description of the motif symbol")


class CoverageSpec(BaseModel):
    """Explicit or genre-derived camera-coverage requirements (compiled to NSS `== COVERAGE ==`)."""
    subject: Optional[str] = Field(default=None, description="Character the requirements apply to (e.g. '@DANA'); null = all shots")
    min_shots: Optional[int] = Field(default=None, ge=1, description="Minimum number of shots featuring the subject")
    shot_sizes: List[CoverageShotSize] = Field(default_factory=list, description="Shot sizes that must each appear at least once (wide = 'WS', medium = 'MS')")
    heights: List[CoverageHeight] = Field(default_factory=list, description="Camera heights that must each appear at least once")
    orientations: List[CoverageOrientation] = Field(default_factory=list, description="Subject orientations to camera that must each appear at least once")
    min_two_shots: Optional[int] = Field(default=None, description="Minimum number of two-shots (WS/MS/OTS holding 2 characters in frame)")
    min_group_shot_ratio: Optional[float] = Field(default=None, description="Minimum fraction (0.0-1.0) of shots holding 3 or more characters in frame simultaneously")
    min_inserts_per_part: Optional[int] = Field(default=None, description="Minimum number of INSERT/ECU prop shots per part")
    hands_only_framing: Optional[bool] = Field(default=None, description="True when camera must only frame hands/tabletop props and never show faces/heads")
    mirror_direction_of_travel: Optional[bool] = Field(default=None, description="True when reverse-angle shots must mirror screen orientation across a consistent travel axis")


class ProductionConstraintsSpec(BaseModel):
    """Structured production & capability boundary conditions derived from the genre's capability_profile and story premise."""
    active_axes: List[str] = Field(default_factory=list, description="Active capability test axes (e.g. ['C2', 'MV'])")
    min_on_camera: Optional[int] = Field(default=None, description="Minimum number of on-camera characters")
    max_on_camera: Optional[int] = Field(default=None, description="Maximum number of on-camera characters")
    all_on_camera_speak_per_part: bool = Field(default=False, description="True when every on-camera character must speak in every part")
    visual_contrast_dna: bool = Field(default=False, description="True when characters must have sharply distinct height, silhouette, hair, and wardrobe colors")
    hands_only_on_camera: bool = Field(default=False, description="True when zero faces/full bodies appear on camera (hands & tabletop props only)")
    posture_lock: Optional[Literal["seated", "standing"]] = Field(default=None, description="Locked posture when the character must remain seated or standing throughout")
    min_zones: Optional[int] = Field(default=None, description="Minimum number of distinct spatial zones inside the set")
    require_zone_shift_per_beat: bool = Field(default=False, description="True when characters must move between spatial zones across beats")
    min_posture_transitions: Optional[int] = Field(default=None, description="Minimum number of seated<->standing/kneeling posture transitions")
    mirror_direction_of_travel: bool = Field(default=False, description="True when direction of travel must stay consistent with mirrored reverse angles")
    min_sets: Optional[int] = Field(default=None, description="Minimum number of distinct sets/locations")
    min_sets_per_part: Optional[int] = Field(default=None, description="Minimum number of distinct sets visited in each part")
    no_night_window_reflections: bool = Field(default=False, description="True when night window glass reflections must be avoided (e.g. via blinds/shades)")
    exterior_daylight: bool = Field(default=False, description="True when the set is an open-air daylight/golden-hour exterior")
    motivated_lighting_only: bool = Field(default=False, description="True when the set has no ambient daylight and relies strictly on practical light sources")
    require_lighting_evolution: bool = Field(default=False, description="True when room/exterior lighting evolves across parts via lighting_states")
    sustained_physical_contact: bool = Field(default=False, description="True when characters share a continuous hands-on physical task")
    connected_rooms_walk: bool = Field(default=False, description="True when characters walk and talk continuously through connected rooms")
    constraint_directives: List[str] = Field(default_factory=list, description="Human-readable production boundary directives for downstream prompts")



class StoryOutline(BaseModel):
    title: str = Field(description="Screenplay title")
    genre_id: str = Field(description="Genre identifier (e.g., 'one_room_mystery', 'open_line')")
    dramatic_engine: Optional[str] = Field(
        default=None,
        description="Active dramatic engine ('epistemic_reversal', 'moral_dilemma', 'relationship_faultline', 'pressure_escalation', 'worldview_collision')",
    )
    logline: str = Field(description="1-2 sentence dramatic logline")
    setting: SettingSpec
    additional_settings: Optional[List[SettingSpec]] = Field(
        default=None,
        description="Additional distinct standing sets or locations when the episode/story spans multiple sets (e.g. twist_tales host limbo set + front bar + back office)",
    )
    characters: List[CharacterSpec]
    props: List[PropSpec]

    # Universal dramatic pillars (works across all genres)
    incident_or_premise: Optional[str] = Field(default=None, description="The inciting event, central crisis, or dramatic premise")
    status_quo_baseline: Optional[str] = Field(default=None, description="The surface operational state, claimed narrative, or baseline routine")
    anomaly_or_flaw: Optional[str] = Field(default=None, description="The physical, sensory, digital, or biological contradiction/tell")
    dramatic_reversal: Optional[str] = Field(default=None, description="The decisive action, revelation, or climax that shatters the baseline")

    # Mystery-specific legacy aliases (backward compatibility)
    crime: Optional[str] = Field(default=None, description="The alleged crime or incident (for mysteries)")
    alibi: Optional[str] = Field(default=None, description="The suspect's claimed alibi (for mysteries)")
    flaw: Optional[str] = Field(default=None, description="The physical contradiction/flaw in the alibi (for mysteries)")
    columbo_turn: Optional[str] = Field(default=None, description="The 'just one more thing' reversal moment (for mysteries)")

    # Genre-specific boneyard specifications
    loop_spec: Optional[LoopSpec] = Field(default=None, description="Time loop mechanics for time_loop_room")
    cameras: Optional[List[CameraSpec]] = Field(default=None, description="Surveillance/broadcast cameras for security_cam or emergency_broadcast")
    graphics: Optional[List[GraphicSpec]] = Field(default=None, description="Graphic overlays for emergency_broadcast or oral_history")
    series_spec: Optional[SeriesSpec] = Field(default=None, description="Series persistence for cursed_pawn_shop or twist_tales")
    motifs: Optional[List[MotifSpec]] = Field(default=None, description="Recurring visual motifs for noir_confession or heist_reconstruction")
    coverage: Optional[CoverageSpec] = Field(
        default=None,
        description="Camera coverage requirements (shot counts, shot sizes, camera heights, subject angles) derived from capability constraints or user prompt"
    )
    production_constraints: Optional[ProductionConstraintsSpec] = Field(
        default=None,
        description="Structured capability and production constraints derived from the genre capability_profile and story premise",
    )

    causal_ledger: Optional[CausalLedger] = Field(default=None, description="Detailed chronological timeline ledger and causal exclusivity proof")
    comparable_benchmark: Optional[ComparableBenchmark] = Field(
        default=None,
        description="Comparable film/TV benchmark analysis (protagonist personal stake/secret, antagonist inner life & subtext, structural misdirection)",
    )
    antagonist_plan: Optional[AntagonistPlan] = Field(
        default=None,
        description="Antagonist point-of-view simulation (true objective, smartest move, and inverse/reversal of the core mechanic)",
    )
    protagonist_arc: Optional[ProtagonistArc] = Field(
        default=None,
        description="Protagonist fallibility and stakes (at least one mistake/false assumption and one costly choice)",
    )
    why_not_just_defenses: Optional[List[PlausibilityItem]] = Field(
        default=None,
        description="Answers to 'Why doesn't the protagonist just...?' procedural/logical questions, each dramatized in a line or action on the page",
    )
    ending_payoff: Optional[EndingPayoff] = Field(
        default=None,
        description="Ending-first design: Part 1 plant, final reversal/sting, and final visual image",
    )
    parts: List[PartOutline]

    @model_validator(mode="after")
    def sync_dramatic_fields(self):
        """Ensures bidirectional synchronization between universal dramatic fields and legacy mystery fields."""
        is_non_mystery = (self.dramatic_engine or "").lower() in {
            "moral_dilemma",
            "relationship_faultline",
            "pressure_escalation",
            "worldview_collision",
        }
        if not self.incident_or_premise and self.crime:
            self.incident_or_premise = self.crime
        elif not self.crime and self.incident_or_premise and not is_non_mystery:
            self.crime = self.incident_or_premise
        elif not self.incident_or_premise and not self.crime:
            self.incident_or_premise = "High-stakes dramatic situation"
            if not is_non_mystery:
                self.crime = self.incident_or_premise

        if not self.status_quo_baseline and self.alibi:
            self.status_quo_baseline = self.alibi
        elif not self.alibi and self.status_quo_baseline and not is_non_mystery:
            self.alibi = self.status_quo_baseline
        elif not self.status_quo_baseline and not self.alibi:
            self.status_quo_baseline = "Baseline operational reality"
            if not is_non_mystery:
                self.alibi = self.status_quo_baseline

        if not self.anomaly_or_flaw and self.flaw:
            self.anomaly_or_flaw = self.flaw
        elif not self.flaw and self.anomaly_or_flaw and not is_non_mystery:
            self.flaw = self.anomaly_or_flaw
        elif not self.anomaly_or_flaw and not self.flaw:
            self.anomaly_or_flaw = "Decisive physical or behavioral pressure point"
            if not is_non_mystery:
                self.flaw = self.anomaly_or_flaw

        if not self.dramatic_reversal and self.columbo_turn:
            self.dramatic_reversal = self.columbo_turn
        elif not self.columbo_turn and self.dramatic_reversal and not is_non_mystery:
            self.columbo_turn = self.dramatic_reversal
        elif not self.dramatic_reversal and not self.columbo_turn:
            self.dramatic_reversal = "Climactic dramatic reversal"
            if not is_non_mystery:
                self.columbo_turn = self.dramatic_reversal

        return self


# --- Verification Critic Schemas ---------------------------------------------

class AuditItem(BaseModel):
    category: str = Field(description="Category being evaluated")
    status: str = Field(description="'PASS', 'WARN', or 'FAIL'")
    details: str = Field(description="Brief explanation of evaluation result")


class Contradiction(BaseModel):
    description: str = Field(description="Unintended plot hole or contradiction description")
    severity: str = Field(description="'MINOR' or 'MAJOR'")


class LogicAudit(BaseModel):
    fair_play: AuditItem = Field(description="Was solving clue/evidence introduced visually before the climax?")
    plausibility: AuditItem = Field(description="Does physical clue/tell hold up to real-world physics, geometry, and material behavior without invented pseudo-science?")
    timeline_integrity: AuditItem = Field(default_factory=lambda: AuditItem(category="timeline_integrity", status="PASS", details="Timestamps and durations consistent."), description="Are timestamps, durations, and physical rates mathematically sound without time paradoxes?")
    causal_exclusivity: AuditItem = Field(default_factory=lambda: AuditItem(category="causal_exclusivity", status="PASS", details="Evidence uniquely attributes to target."), description="Does the deduction uniquely attribute to the subject, ruling out alternative causes via visual INSERT/ECU shots and plain everyday dialogue (without reciting forensic or material taxonomy aloud)?")
    escalation_and_turns: AuditItem = Field(
        default_factory=lambda: AuditItem(category="escalation_and_turns", status="PASS", details="Parts escalate qualitatively with protagonist mistake and costly choice."),
        description="Does each part end with a qualitative reversal, mistake, or costly choice rather than repeating one measurement beat 4 times?",
    )
    dialogue_subtext_and_exposition: AuditItem = Field(
        default_factory=lambda: AuditItem(category="dialogue_subtext_and_exposition", status="PASS", details="Dialogue uses subtext without muted math narration or climactic recaps."),
        description="Is dialogue natural and subtextual with an action-dialogue subtext gap (no captioning adjacent action/insert lines, no 3D prop-spec fact dumping, no Part 4 forced checklist recaps, no repetitive intent-declaring or clipped telegraphese, no em-dash '—' splicing in spoken dialogue where commas belong, and no muted math narration)?",
    )
    contradictions: List[Contradiction] = Field(default_factory=list)
    summary: str = Field(description="Overall logic verification summary")
    passed: bool = Field(description="True if no FAIL items")

    @model_validator(mode="after")
    def enforce_pass_consistency(self):
        items = (
            self.fair_play,
            self.plausibility,
            self.timeline_integrity,
            self.causal_exclusivity,
            self.escalation_and_turns,
            self.dialogue_subtext_and_exposition,
        )
        has_major_contradiction = any((c.severity or "").upper() == "MAJOR" for c in self.contradictions)
        if any(i.status == "FAIL" for i in items) or has_major_contradiction:
            self.passed = False
        return self


class ContinuityAudit(BaseModel):
    prop_lifecycle: AuditItem = Field(description="Are all props retrieved/drawn before use, and do boneyard placements match action line usage?")
    environment_consistency: AuditItem = Field(description="Are room surfaces, furnishings, and architectural features strictly consistent with set specifications (no phantom tablecloths or unestablished items)?")
    zone_posture_compatibility: AuditItem = Field(description="Do actor postures match zone definitions (no standing in dining chairs or seated zones) to prevent 3D mesh clipping?")
    blocking_prose_synchrony: AuditItem = Field(description="Do action descriptions match the >> blocking directives 1-to-1 without spatial divergence?")
    contradictions: List[Contradiction] = Field(default_factory=list, description="Specific continuity violations or spatial conflicts")
    summary: str = Field(description="Overall physical and spatial continuity verification summary")
    passed: bool = Field(description="True if no FAIL items")

    @model_validator(mode="after")
    def enforce_pass_consistency(self):
        items = (
            self.prop_lifecycle,
            self.environment_consistency,
            self.zone_posture_compatibility,
            self.blocking_prose_synchrony,
        )
        has_major_contradiction = any((c.severity or "").upper() == "MAJOR" for c in self.contradictions)
        if any(i.status == "FAIL" for i in items) or has_major_contradiction:
            self.passed = False
        return self


class FormatAudit(BaseModel):
    word_count: AuditItem = Field(description="Word count per part within 60s/45s micro-video limits?")
    z_axis_staging: AuditItem = Field(description="Uses Z-axis staging without forbidden horizontal wide shots?")
    visual_anchors: AuditItem = Field(description="Contains insert/ECU prop shots in each part?")
    pacing_hooks: AuditItem = Field(description="Each part ends on a cliffhanger/hook?")
    summary: str = Field(description="Overall format verification summary")
    passed: bool = Field(description="True if no FAIL items")

    @model_validator(mode="after")
    def enforce_pass_consistency(self):
        items = (self.word_count, self.z_axis_staging, self.visual_anchors, self.pacing_hooks)
        if any(i.status == "FAIL" for i in items):
            self.passed = False
        return self


class CausalAudit(BaseModel):
    fair_play_clue_placement: AuditItem = Field(description="Audit of physical clue/evidence planting in Parts 1-2")
    physical_plausibility: AuditItem = Field(description="Adherence to real-world physics, thermodynamics, materials, and spatial geometry (no invented pseudo-science)")
    alibi_contradiction_integrity: AuditItem = Field(description="Direct, unambiguous mutual exclusivity between claim/baseline and physical flaw")
    character_agency_and_motivation: AuditItem = Field(description="Grounding in character psychological engines, protagonist personal stake, and intelligent antagonist plan")
    dramatic_turn_progression: AuditItem = Field(
        default_factory=lambda: AuditItem(category="dramatic_turn_progression", status="PASS", details="Each part has a distinct qualitative turn, protagonist mistake, and costly choice."),
        description="Do Parts 1-4 progress through distinct qualitative turns (including a protagonist mistake, a costly choice, and an answered 'why doesn't she just...' defense) rather than repeating one measurement beat?",
    )
    mechanic_geometry_and_premise_fidelity: AuditItem = Field(
        default_factory=lambda: AuditItem(category="mechanic_geometry_and_premise_fidelity", status="PASS", details="Mechanic geometry and prompt baseline numbers are sound."),
        description="Is the spatial geometry of the core mechanic sound (e.g. single-source radius vs collinear vector), free of pseudo-science, and faithful to explicit baseline numbers in the user prompt?",
    )
    production_story_compatibility: AuditItem = Field(
        default_factory=lambda: AuditItem(category="production_story_compatibility", status="PASS", details="Wardrobe and set specs do not contradict story logic."),
        description="Are CAST/SETS production specs compatible with story logic (e.g. no closed dual-ear headset blocking room sound, no open night blinds violating no-reflection constraints)?",
    )
    contradictions: List[Contradiction] = Field(default_factory=list, description="Specific causal plot holes, repetitive beats, or production-story conflicts")
    summary: str = Field(description="Summary of causal validity evaluation")
    passed: bool = Field(description="True only if zero FAIL statuses")

    @model_validator(mode="after")
    def enforce_pass_consistency(self):
        items = (
            self.fair_play_clue_placement,
            self.physical_plausibility,
            self.alibi_contradiction_integrity,
            self.character_agency_and_motivation,
            self.dramatic_turn_progression,
            self.mechanic_geometry_and_premise_fidelity,
            self.production_story_compatibility,
        )
        has_major_contradiction = any((c.severity or "").upper() == "MAJOR" for c in self.contradictions)
        if any(i.status == "FAIL" for i in items) or has_major_contradiction:
            self.passed = False
        return self
