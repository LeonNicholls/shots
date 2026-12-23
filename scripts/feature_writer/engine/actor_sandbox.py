"""Phase B Character-Actor Sandbox: knowledge-masked improv + Director + Stall Counter."""

from __future__ import annotations

import json
import logging
from typing import Any

from ..runtime.router import ModelRouter, ModelTier, PromptPacket
from ..state.schemas import WorldState, format_voice_fingerprint
from .schemas import BeatCard, ImprovBeat, ImprovTranscript

logger = logging.getLogger(__name__)


class StallCounter:
    """Monitors consecutive improv beats for stalled dramatic goals and triggers interventions."""

    def __init__(self, limit: int = 2) -> None:
        self.limit = max(1, limit)
        self.consecutive_stalls = 0
        self.recent_tactics: list[str] = []

    def observe(self, *, value_shifted: bool, internal_tactic: str) -> tuple[bool, str]:
        tactic_norm = internal_tactic.strip().lower()
        repeated_tactic = bool(tactic_norm and tactic_norm in self.recent_tactics)
        if tactic_norm:
            self.recent_tactics.append(tactic_norm)

        if not value_shifted or repeated_tactic:
            self.consecutive_stalls += 1
        else:
            self.consecutive_stalls = 0

        if self.consecutive_stalls >= self.limit:
            self.consecutive_stalls = 0
            reason = "repeated tactic" if repeated_tactic else "no value shift"
            directive = (
                f"STALL INTERVENTION ({reason}): Introduce an immediate concrete obstacle "
                "or irreversible physical reveal; abandon the stalled tactic."
            )
            return True, directive
        return False, ""


def _partition_participants(chars: list[str], world_state: WorldState) -> tuple[list[str], list[str]]:
    """Split scene participants into (on_camera_chars, voice_only_chars) using WorldState presence."""
    on_cam: list[str] = []
    voice_only: list[str] = []
    for cid in chars:
        resolved = world_state.entities.resolve_alias(cid)
        rec = world_state.entities.characters.get(resolved) or world_state.entities.characters.get(cid)
        pres = rec.presence if rec is not None else "on_camera"
        if pres in {"voice_only", "voiceover"}:
            voice_only.append(cid)
        else:
            on_cam.append(cid)
    return on_cam, voice_only


def build_actor_context(
    char_id: str,
    beat_card: BeatCard,
    world_state: WorldState,
    transcript_so_far: list[ImprovBeat],
    *,
    extra_constraints: list[str] | None = None,
    is_solo: bool | None = None,
    is_voice_only: bool | None = None,
    has_remote_channel: bool = False,
) -> tuple[str, str]:
    """Build strictly knowledge-isolated (stable_prefix, dynamic_suffix) for one actor."""
    resolved_cid = world_state.entities.resolve_alias(char_id)
    char_rec = world_state.entities.characters.get(resolved_cid) or world_state.entities.characters.get(char_id)
    dossier = world_state.personas.get(resolved_cid) or world_state.personas.get(char_id)
    if is_solo is None:
        on_cam, vo_chars = _partition_participants(list(beat_card.participating_chars), world_state)
        solo_mode = len(on_cam) <= 1 and len(vo_chars) == 0
    else:
        solo_mode = bool(is_solo)
    if is_voice_only is None:
        voice_only_mode = bool(char_rec and char_rec.presence in {"voice_only", "voiceover"})
    else:
        voice_only_mode = bool(is_voice_only)

    known_facts: list[str] = []
    self_fact_set: set[str] = set()
    if char_rec:
        for fid in char_rec.known_fact_ids:
            self_fact_set.add(fid)
            f_rec = world_state.entities.facts.get(fid)
            if f_rec:
                known_facts.append(f"- [{fid}] {f_rec.summary}")

    # Pairwise Shared Common Ground (Beneath the Surface, ICML 2026):
    # Explicitly surface facts mutually known by this actor and a scene partner so neither explains them literally.
    common_ground_lines: list[str] = [
        f"- {cg}" for cg in (beat_card.shared_common_ground or []) if str(cg).strip()
    ]
    if self_fact_set:
        for other_raw in beat_card.participating_chars:
            other_cid = world_state.entities.resolve_alias(other_raw)
            if other_cid == resolved_cid or other_raw == char_id:
                continue
            other_rec = world_state.entities.characters.get(other_cid) or world_state.entities.characters.get(other_raw)
            if not other_rec:
                continue
            shared_fids = [fid for fid in char_rec.known_fact_ids if fid in set(other_rec.known_fact_ids)] if char_rec else []
            for sfid in shared_fids[:3]:
                sf_rec = world_state.entities.facts.get(sfid)
                if sf_rec:
                    partner_label = other_rec.name or other_raw
                    common_ground_lines.append(
                        f"- Shared with {partner_label} [{sfid}]: {sf_rec.summary} "
                        "(BOTH of you already know this — NEVER explain it literally; allude obliquely or use it as unspoken pressure)"
                    )

    prohibitions = dossier.hard_prohibitions if dossier else []
    exemplars = dossier.lexical_exemplars if dossier else []
    fp = dossier.voice_fingerprint if (dossier and isinstance(dossier.voice_fingerprint, dict)) else {}
    fp_txt = format_voice_fingerprint(fp)
    contraction_pol = str(fp.get("contraction_policy") or "").strip().lower()
    sent_len_desc = str(fp.get("target_words_per_sentence") or "").strip().lower()
    forbidden_vocab = [str(w).strip() for w in (fp.get("forbidden_vocabulary") or []) if str(w).strip()]
    domain_lex = [str(w).strip() for w in (fp.get("domain_lexicon") or []) if str(w).strip()]

    losing_raw = (beat_card.actor_losing_leverage or "").strip()
    losing_resolved = world_state.entities.resolve_alias(losing_raw) if losing_raw else ""
    mask_cracking = bool(
        losing_raw
        and (
            losing_resolved == resolved_cid
            or losing_raw.upper() in {char_id.upper(), (char_rec.name.upper() if char_rec else "")}
        )
        and int(beat_card.episode_num or beat_card.sequence_num or 1) >= 3
    )

    if contraction_pol == "low":
        contraction_rule = (
            "- Speak in natural first person WITHOUT contractions (use 'do not', 'cannot', 'will not' — formal cadence); "
            "NEVER refer to yourself in the third person."
        )
    elif contraction_pol == "high":
        contraction_rule = (
            "- Speak in natural first person with frequent contractions ('don't', 'can't', 'won't', 'it's'); "
            "NEVER refer to yourself in the third person."
        )
    else:
        contraction_rule = (
            "- Speak in natural first person matching your syntactic rhythm and contraction policy; "
            "NEVER refer to yourself in the third person."
        )
    max_utt_words = 45 if any(tok in sent_len_desc for tok in ("long", "compound", "14", "15", "16", "18", "20")) else 30

    dialogue_rules = [
        "DIALOGUE & SUBTEXT RULES:",
        contraction_rule,
        "- NEVER narrate your own actions, technical steps, or private objective aloud.",
        "- Treat speech as a tactic, not a transcript of thoughts. Prefer oblique moves: "
        "`deflect` (answer a question with a different question), `ignore` (reply to tone or a minor detail), "
        "`lie` (say the opposite of what is true), `weaponize_fact` (use known facts only as ammunition to win, deflect, or intimidate), "
        "or `physical_beat_silence` (set `utterance` to \"\" and act through physical behavior).",
        f"- Keep `utterance` within 1-2 spoken sentences (<= {max_utt_words} words) matching your sentence-length fingerprint. "
        "Setting `utterance` to \"\" is encouraged whenever action carries the beat.",
    ]
    if domain_lex:
        if mask_cracking:
            arc_shift_note = (
                dossier.arc_voice_shift
                if (dossier and dossier.arc_voice_shift)
                else "drop professional jargon and speak in plain, raw, cornered human sentences"
            )
            dialogue_rules.append(
                f"- MASK-CRACK VOICE SHIFT: Your facade is cracking under pressure — {arc_shift_note}. "
                f"AVOID leaning on your defensive buzzwords ({', '.join(domain_lex[:5])}) in this scene."
            )
        else:
            dialogue_rules.append(
                f"- ANTI-FLANDERIZATION LEXICON CAP: Use AT MOST ONE domain register word ({', '.join(domain_lex[:5])}) "
                "across the entire scene — never stack buzzwords as verbal crutches."
            )
    if forbidden_vocab:
        dialogue_rules.append(
            f"- FORBIDDEN VOCABULARY (NEVER use these words/phrases): {', '.join(forbidden_vocab)}."
        )
    if solo_mode:
        dialogue_rules.append(
            "SOLO SCENE (SILENT PASS MODE): You are alone in the room. Do NOT talk aloud to yourself or narrate screens/documents. "
            "Set `utterance` to \"\" and communicate strictly through physical discovery, props, and silent reactions "
            "(speak ONLY if an explicit off-screen listener such as a live phone call or intercom is active)."
        )
    elif voice_only_mode:
        dialogue_rules.append(
            "REMOTE AUDIO-ONLY SPEAKER: You are NOT physically in the room (speaking via intercepted phone, "
            "speakerphone, intercom, or dispatch line). Set `action` strictly to vocal delivery or line texture "
            "(e.g. 'static crackles; flat tone'), NEVER physical movement inside the room."
        )
    elif has_remote_channel:
        dialogue_rules.append(
            "REMOTE AUDIO CHANNEL ACTIVE: A remote speaker is on the line (phone/wiretap/intercom). "
            "Hold physical tension in silent listening reactions, console checks, and tabletop props."
        )

    prefix_lines = [
        f"ACTOR IDENTITY: {char_id} ({char_rec.name if char_rec else char_id})",
        f"SYNTACTIC RHYTHM: {dossier.syntactic_rhythm if dossier else ''}",
    ]
    if fp_txt:
        prefix_lines.append(f"VOICE FINGERPRINT: {fp_txt}")
    prefix_lines.extend(
        [
            f"CADENCE EXAMPLES (tone/rhythm reference ONLY — NEVER quote these verbatim as catchphrases): {' | '.join(exemplars)}",
            f"HIDDEN WOUND: {dossier.hidden_wound if dossier else ''}",
            f"CONSCIOUS OBJECTIVE: {dossier.conscious_objective if dossier else ''}",
            f"HARD PROHIBITIONS: {' ; '.join(prohibitions)}",
            *dialogue_rules,
        ]
    )
    stable_prefix = "\n".join(prefix_lines)

    private_obj = beat_card.private_objectives.get(resolved_cid) or beat_card.private_objectives.get(char_id, "")
    suppressed = (
        beat_card.suppressed_pressures.get(resolved_cid)
        or beat_card.suppressed_pressures.get(char_id)
        or (dossier.hidden_wound if dossier else "")
    )
    # Epistemic Firewall: peers see ONLY public [action] and spoken "utterance", NEVER `subtext_thought`.
    public_history = "\n".join(
        f"Beat {b.beat_num} - {b.speaker}: [{b.action}] \"{b.utterance}\""
        for b in transcript_so_far
    )
    constraint_txt = "\n".join(f"- {c}" for c in (extra_constraints or []))
    third_thing_txt = (
        f"THIRD THING (surface physical task / distraction): {beat_card.third_thing}"
        if beat_card.third_thing
        else ""
    )
    c_plot_txt = (
        f"C-PLOT HUMAN RUNNER (petty/behavioral texture to weave in naturally): {beat_card.c_plot_beat}"
        if beat_card.c_plot_beat
        else ""
    )
    suppressed_txt = (
        f"SUPPRESSED PRESSURE (FORBIDDEN TO STATE LITERALLY ALOUD — encode strictly in subtext_thought & oblique behavior): {suppressed}"
        if suppressed
        else ""
    )
    common_ground_txt = (
        "SHARED PRIVATE COMMON GROUND WITH SCENE PARTNER(S):\n" + "\n".join(common_ground_lines)
        if common_ground_lines
        else ""
    )

    dynamic_suffix = "\n".join(
        part
        for part in [
            f"SCENE: {beat_card.scene_id} | {beat_card.slugline}"
            + (f" | Strand={beat_card.plot_strand}" if beat_card.plot_strand else ""),
            third_thing_txt,
            c_plot_txt,
            f"YOUR PRIVATE SCENE OBJECTIVE: {private_obj}",
            suppressed_txt,
            common_ground_txt,
            "FACTS YOU KNOW (background truth — never recite neutrally; weaponize or conceal):\n"
            + ("\n".join(known_facts) if known_facts else "(none)"),
            f"CONSTRAINTS:\n{constraint_txt}" if constraint_txt else "",
            f"PUBLIC SCENE TRANSCRIPT SO FAR:\n{public_history}" if public_history else "SCENE OPENING.",
            (
                "Respond strictly in character as JSON: "
                "{subtext_thought (1 private sentence hidden from other actors: what you fear/calculate right now), "
                "action (concrete playable physical behavior/station movement), "
                "utterance (\"\" for silent beat, or <= 30 words concealing subtext_thought), "
                "internal_tactic (deflect|ignore|lie|weaponize_fact|physical_beat_silence|press|concede), value_charge}."
            ),
        ]
        if part
    ).strip()
    return stable_prefix, dynamic_suffix


class CharacterActorSandbox:
    """Runs Phase B first-person improvisational dialogue with isolated character contexts."""

    def __init__(
        self,
        router: ModelRouter,
        *,
        stall_limit: int = 2,
        fallback_router: ModelRouter | None = None,
        fallback_switch_threshold: int = 2,
        antagonist_router: ModelRouter | None = None,
    ) -> None:
        self.router = router
        self.stall_limit = stall_limit
        self.fallback_router = fallback_router if (fallback_router is not None and fallback_router is not router) else None
        self.fallback_switch_threshold = max(1, int(fallback_switch_threshold))
        self.antagonist_router = (
            antagonist_router if (antagonist_router is not None and antagonist_router is not router) else None
        )
        self._primary_json_failures = 0
        self._use_fallback = False

    def _select_actor_router(self, char_id: str, world_state: WorldState) -> tuple[ModelRouter, bool]:
        """Select uncensored antagonist_router for egoists/antagonists when configured."""
        if self.antagonist_router is not None:
            resolved = world_state.entities.resolve_alias(char_id)
            dossier = world_state.personas.get(resolved) or world_state.personas.get(char_id)
            if dossier is not None and dossier.is_transgressive_role:
                return self.antagonist_router, True
        active = self.fallback_router if (self._use_fallback and self.fallback_router is not None) else self.router
        return active, False

    def _call_sandbox_json(
        self,
        packet: PromptPacket,
        *,
        scene_id: str,
        beat_num: int,
        preferred_router: ModelRouter | None = None,
    ) -> dict[str, Any]:
        """Execute a JSON sandbox turn with fallback + sticky failover if primary JSON fails."""
        if preferred_router is not None:
            active_router = preferred_router
        else:
            active_router = self.fallback_router if (self._use_fallback and self.fallback_router is not None) else self.router
        try:
            resp = active_router.call(packet)
            return resp.raw_json or {}
        except ValueError as primary_exc:
            fallback_target = (
                self.router
                if (preferred_router is not None and preferred_router is not self.router)
                else self.fallback_router
            )
            if fallback_target is not None and active_router is not fallback_target:
                if active_router is self.router:
                    self._primary_json_failures += 1
                logger.warning(
                    "[sandbox] %s JSON failed on %s beat %d (%s); retrying via fallback router",
                    packet.purpose,
                    scene_id,
                    beat_num,
                    primary_exc,
                )
                fb_resp = fallback_target.call(packet)
                if (
                    active_router is self.router
                    and self._primary_json_failures >= self.fallback_switch_threshold
                    and not self._use_fallback
                ):
                    self._use_fallback = True
                    logger.warning(
                        "[sandbox] Switching remaining sandbox JSON turns to fallback router after %d JSON failure(s)",
                        self._primary_json_failures,
                    )
                return fb_resp.raw_json or {}
            raise

    def improvise_scene(
        self,
        beat_card: BeatCard,
        world_state: WorldState,
        *,
        min_beats: int | None = None,
        max_beats: int | None = None,
        extra_constraints: list[str] | None = None,
    ) -> ImprovTranscript:
        chars = list(beat_card.participating_chars) or list(world_state.entities.characters.keys())[:2]
        if not chars:
            chars = ["PROTAGONIST"]
        on_cam_chars, voice_only_chars = _partition_participants(chars, world_state)
        is_solo = len(on_cam_chars) <= 1 and len(voice_only_chars) == 0
        has_remote = len(voice_only_chars) > 0
        voice_only_set = set(voice_only_chars)

        target_eighths = max(4, int(beat_card.target_eighths or 12))
        if min_beats is not None:
            eff_min = max(1, int(min_beats))
        elif is_solo:
            eff_min = 3
        elif world_state.charter.is_limited_series:
            eff_min = max(6, min(9, round(target_eighths / 2.4)))
        else:
            eff_min = max(4, min(10, round(target_eighths / 2.2)))

        if max_beats is not None:
            eff_max = max(eff_min, int(max_beats))
        elif is_solo:
            eff_max = min(5, max(eff_min, 5))
        elif world_state.charter.is_limited_series:
            eff_max = max(eff_min + 2, 9)
        else:
            eff_max = max(eff_min + 2, 8)

        actor_tier = ModelTier.FRONTIER.value if beat_card.is_high_stakes else ModelTier.WORKHORSE.value
        stall = StallCounter(limit=self.stall_limit)
        beats: list[ImprovBeat] = []
        interventions: list[dict[str, Any]] = []
        active_constraints = list(extra_constraints or [])
        value_shifted_ever = False

        if is_solo:
            director_tactic_rule = (
                "SOLO SILENT SCENE: Stage visual/physical discovery beats using props, screens, and movement — do NOT prompt spoken self-narration."
            )
        elif has_remote:
            director_tactic_rule = (
                f"REMOTE AUDIO CHANNEL: {', '.join(voice_only_chars)} are off-screen audio-only speakers (never physically in the room). "
                "Contrast their crisp remote lines with the on-camera listener's silent reactions, console checks, and tabletop props."
            )
        else:
            director_tactic_rule = (
                "Break Q&A ping-pong: push characters onto the Third Thing, physical business, interruptions, deflections, or silent beats."
            )
        third_thing_line = f"THIRD THING: {beat_card.third_thing}\n" if beat_card.third_thing else ""
        reversal_line = (
            f"EPISTEMIC REVERSAL TARGET: {beat_card.epistemic_reversal}\n"
            if beat_card.epistemic_reversal
            else ""
        )
        prop_line = f"HERO PROP FOCUS: {beat_card.hero_prop_focus}\n" if beat_card.hero_prop_focus else ""
        c_plot_line = f"C-PLOT HUMAN RUNNER: {beat_card.c_plot_beat}\n" if beat_card.c_plot_beat else ""

        for beat_num in range(1, eff_max + 1):
            fallback_speaker = chars[(beat_num - 1) % len(chars)]
            last_beat_summary = (
                f'Last beat ({beats[-1].speaker}): [{beats[-1].action}] "{beats[-1].utterance[:140]}" (charge: {beats[-1].value_charge})\n'
                if beats
                else ""
            )
            try:
                dir_json = self._call_sandbox_json(
                    PromptPacket(
                        stable_prefix=(
                            "DIRECTOR AGENT: Coordinate physical blocking and turn-taking across beats. "
                            f"Participants: {', '.join(chars)}. {director_tactic_rule}"
                        ),
                        dynamic_suffix=(
                            f"Scene {beat_card.scene_id} ({beat_card.entering_value} -> {beat_card.exiting_value})\n"
                            f"{third_thing_line}"
                            f"{prop_line}"
                            f"{c_plot_line}"
                            f"{reversal_line}"
                            f"Beat {beat_num}/{eff_max} (target length {target_eighths}/8 pages). Previous beats: {len(beats)}.\n"
                            f"{last_beat_summary}"
                            'Return a single JSON object with exactly 3 keys: {"speaker": "<char_id>", "blocking_cue": "<one concise physical action>", "value_shifted": false}.'
                        ),
                        purpose="director_turn",
                        tier=ModelTier.WORKHORSE.value,
                        response_json=True,
                        max_output_tokens=1024,
                        thinking_budget=256,
                        metadata={
                            "chars": chars,
                            "beat_num": beat_num,
                            "scene_id": beat_card.scene_id,
                            "is_solo": is_solo,
                            "has_remote_channel": has_remote,
                        },
                    ),
                    scene_id=beat_card.scene_id,
                    beat_num=beat_num,
                )
            except ValueError as exc:
                logger.warning(
                    "[sandbox] director_turn returned invalid JSON on %s beat %d (%s); falling back to deterministic blocking cue",
                    beat_card.scene_id,
                    beat_num,
                    exc,
                )
                fallback_cue = (
                    f"Advance beat {beat_num}/{eff_max} toward {beat_card.exiting_value}"
                    + (f": {beat_card.summary}" if beat_card.summary else "")
                )
                dir_json = {
                    "speaker": fallback_speaker,
                    "blocking_cue": fallback_cue,
                    "value_shifted": False,
                }
            speaker = str(dir_json.get("speaker") or fallback_speaker)
            if speaker not in chars:
                speaker = fallback_speaker
            blocking_cue = str(dir_json.get("blocking_cue") or "")
            value_shifted = bool(dir_json.get("value_shifted", False))
            if value_shifted:
                value_shifted_ever = True

            speaker_is_vo = speaker in voice_only_set
            actor_prefix, actor_suffix = build_actor_context(
                speaker,
                beat_card,
                world_state,
                beats,
                extra_constraints=active_constraints + ([f"Blocking cue: {blocking_cue}"] if blocking_cue else []),
                is_solo=is_solo,
                is_voice_only=speaker_is_vo,
                has_remote_channel=has_remote,
            )
            actor_router, used_antagonist_router = self._select_actor_router(speaker, world_state)
            try:
                a_json = self._call_sandbox_json(
                    PromptPacket(
                        stable_prefix=actor_prefix,
                        dynamic_suffix=actor_suffix,
                        purpose="actor_turn",
                        tier=actor_tier,
                        response_json=True,
                        temperature=0.90,
                        min_p=0.05,
                        max_output_tokens=1536,
                        thinking_budget=0,
                        metadata={
                            "char_id": speaker,
                            "beat_num": beat_num,
                            "scene_id": beat_card.scene_id,
                            "is_solo": is_solo,
                            "antagonist_routed": used_antagonist_router,
                            "repeat_penalty": 1.08,
                        },
                    ),
                    scene_id=beat_card.scene_id,
                    beat_num=beat_num,
                    preferred_router=actor_router,
                )
            except ValueError as exc:
                if len(beats) >= max(2, eff_min - 1):
                    logger.warning(
                        "[sandbox] actor_turn returned invalid JSON on %s beat %d (%s); ending improv early with %d completed beats",
                        beat_card.scene_id,
                        beat_num,
                        exc,
                        len(beats),
                    )
                    break
                logger.warning(
                    "[sandbox] actor_turn returned invalid JSON on %s beat %d (%s); using silent physical beat fallback",
                    beat_card.scene_id,
                    beat_num,
                    exc,
                )
                a_json = {
                    "subtext_thought": "",
                    "action": blocking_cue or f"Holds silence as tension shifts toward {beat_card.exiting_value}.",
                    "utterance": "",
                    "internal_tactic": "regroup",
                    "value_charge": beat_card.entering_value,
                }
            beat = ImprovBeat(
                beat_num=beat_num,
                speaker=speaker,
                action=str(a_json.get("action") or blocking_cue),
                utterance=str(a_json.get("utterance") or ""),
                internal_tactic=str(a_json.get("internal_tactic") or ""),
                value_charge=str(a_json.get("value_charge") or ""),
                subtext_thought=str(a_json.get("subtext_thought") or ""),
            )
            beats.append(beat)

            should_intervene, directive = stall.observe(
                value_shifted=value_shifted,
                internal_tactic=beat.internal_tactic,
            )
            if should_intervene:
                interventions.append({"beat_num": beat_num, "directive": directive})
                if directive not in active_constraints:
                    active_constraints.append(directive)

            if beat_num >= eff_min and value_shifted_ever and beat_num >= min(eff_max, eff_min + 1):
                break

        return ImprovTranscript(
            scene_id=beat_card.scene_id,
            beats=beats,
            stall_interventions=interventions,
            value_shift_achieved=value_shifted_ever,
        )
