"""Stage 2 — writers' room: persona agents turn seed tuples into freeform prose pitches."""

import asyncio
from dataclasses import dataclass
import inspect
from typing import Awaitable, Callable

import llm
from idea_schemas import DramaticEngine, SeedTuple
from personas import PERSONAS, SHOWRUNNER_PUNCHUP_SYSTEM, SUSPENSE_MODE_RULES, persona_system_prompt
from seeds import NEW_SET
from storage import genre_brief

NO_PITCH = "NO_PITCH"
# Keep thinking-model concurrency to 4 to avoid burst 503 UNAVAILABLE spikes.
MAX_CONCURRENT_PITCHES = 4

ProseGenerator = Callable[[str, str], Awaitable[str]]


@dataclass(frozen=True)
class Pitch:
    seed: SeedTuple
    persona: str
    text: str


def existing_ideas_negative_space(story_matrix: list[dict], genre_id: str) -> str:
    """Existing ideas as titles + category tags ONLY — full prompts would act as homogenizing few-shot examples."""
    rows = [f"- {s['title']} [{s.get('category_tag', 'General')}]" for s in story_matrix if s["genre_id"] == genre_id]
    return "\n".join(rows) if rows else "(none)"


def set_description(set_id: str, catalog_sets: dict) -> str:
    if set_id == NEW_SET:
        return "A NEW location of your choosing that fits the arena rules (it will be built later)."
    spec = catalog_sets.get(set_id, {})
    return (
        f"Existing standing set '{set_id}' (you MUST stage the story in this exact location): "
        f"{spec.get('summary', '')}"
    )


def build_pitch_prompt(
    seed: SeedTuple,
    genre_context_or_config: str | dict,
    negative_space: str,
    banned_tropes: list[str],
    catalog_sets: dict,
    arena_ids: list[str] | None = None,
) -> str:
    context = (
        genre_brief(genre_context_or_config, seed.dramatic_engine)
        if isinstance(genre_context_or_config, dict)
        else genre_context_or_config
    )
    banned = "\n".join(f"- {t}" for t in banned_tropes)

    if seed.dramatic_engine == DramaticEngine.EPISTEMIC_REVERSAL:
        domain_hint = (
            f" (optional world/character texture if natural, NEVER force a contrived specialist-tool alibi: {seed.collision_domain})"
            if seed.collision_domain
            else ""
        )
        core_ingredients = (
            f"- Dramatic engine: {seed.dramatic_engine.value}\n"
            f"- Movie genre & tone: {seed.story_genre} / {seed.tone_register}\n"
            f"- Core mechanism & irony: {seed.mechanism_family} — {seed.irony_type}{domain_hint}\n"
            f"- Location: {set_description(seed.set_id, catalog_sets)}\n"
        )
    else:
        core_ingredients = (
            f"- Dramatic engine: {seed.dramatic_engine.value} (NO detective/alibi 'gotcha' clue puzzles)\n"
            f"- Movie genre & tone: {seed.story_genre} / {seed.tone_register}\n"
            f"- Relationship & human stake: {seed.relational_dynamic} — {seed.human_stake}\n"
            f"- Location: {set_description(seed.set_id, catalog_sets)}\n"
        )
    if seed.suspense_mode:
        mode_rule = SUSPENSE_MODE_RULES.get(seed.suspense_mode, "")
        core_ingredients += f"- Suspense mechanic: {seed.suspense_mode}" + (f" — {mode_rule}\n" if mode_rule else "\n")

    scale_block = ""
    if seed.scale == "feature":
        arenas = ", ".join(arena_ids or [seed.genre_id])
        scale_block = (
            f"\nFEATURE SCALE (~90 mins across 6-8 sequences):\n"
            f"- Anchor sequence / arena: '{seed.genre_id}'\n"
            f"- Available NSS staging arenas for individual ~10-minute sequences: {arenas}\n"
        )

    return (
        f"{context}{scale_block}\n\n"
        f"ALREADY IN THE CATALOG — do NOT reuse these premises or plot skeletons:\n{negative_space}\n\n"
        f"BANNED TROPES:\n{banned}\n\n"
        "YOUR CORE DRAMATIC SEEDS:\n"
        f"{core_ingredients}"
        f"- Premise spark (loose provocation): \"{seed.premise_spark_text}\"\n"
        f"- Optional structural echo (use lightly if it deepens the human story): {seed.archetype_graft}\n"
        f"- Character names (use ONLY these for named characters; assign roles freely; use as few as the story needs): "
        f"{', '.join(seed.character_names)}\n\n"
        "The spark is a PROVOCATION, not a premise. Borrow ONE emotional truth, tension, or image from it and "
        "build an organic human drama inside the assigned location and relationship. Do NOT retell the spark."
    )


async def generate_pitches(
    seeds: list[SeedTuple],
    genre_context_or_config: str | dict,
    negative_space: str,
    banned_tropes: list[str],
    catalog_sets: dict,
    persona_ids: list[str] | None = None,
    arena_ids: list[str] | None = None,
    punch_up: bool = True,
    generate: ProseGenerator = llm.generate_prose,
) -> tuple[list[Pitch], list[tuple[SeedTuple, str, str]]]:
    """Deal seeds round-robin to personas (plus optional 2nd-turn Showrunner punch-up); returns (pitches, declined)."""
    persona_ids = persona_ids or list(PERSONAS)
    unknown = [p for p in persona_ids if p not in PERSONAS]
    if unknown:
        raise ValueError(f"Unknown persona(s): {', '.join(unknown)}. Available: {', '.join(PERSONAS)}")

    max_workers = 1 if llm.is_local_ollama_active() else MAX_CONCURRENT_PITCHES
    semaphore = asyncio.Semaphore(max_workers)
    try:
        params = inspect.signature(generate).parameters
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        accepts_thinking_level = has_var_kw or "thinking_level" in params
        accepts_model = has_var_kw or "model" in params
    except (TypeError, ValueError):
        accepts_thinking_level = False
        accepts_model = False

    async def call_prose(sys_prompt: str, user_prompt: str, level: str, model_name: str) -> str:
        kwargs: dict = {}
        if accepts_thinking_level:
            kwargs["thinking_level"] = level
        if accepts_model:
            kwargs["model"] = model_name
        return await generate(sys_prompt, user_prompt, **kwargs)

    async def one(index: int, seed: SeedTuple) -> tuple[SeedTuple, str, str | None, str | None]:
        persona = persona_ids[index % len(persona_ids)]
        system = persona_system_prompt(persona, seed.dramatic_engine, seed.scale)
        prompt = build_pitch_prompt(
            seed, genre_context_or_config, negative_space, banned_tropes, catalog_sets, arena_ids=arena_ids
        )
        async with semaphore:
            try:
                text = await call_prose(system, prompt, "low", llm.thinking_model())
            except BaseException as error:
                if llm.is_interrupt_error(error):
                    raise asyncio.CancelledError(str(error)) from error
                if not isinstance(error, Exception):
                    raise
                return seed, persona, None, f"pitch_error: {error}"
            if not text or text.strip().startswith(NO_PITCH):
                return seed, persona, None, "persona declined (NO_PITCH)"
            final_text = text.strip()
            if punch_up:
                punchup_prompt = (
                    f"{prompt}\n\n"
                    f"FIRST-DRAFT PITCH TO PUNCH UP (keep exact location, character names, dramatic engine, and suspense mechanic; "
                    f"sharpen entertainment value, active physical business, and human specificity):\n{final_text}"
                )
                try:
                    punched = await call_prose(SHOWRUNNER_PUNCHUP_SYSTEM, punchup_prompt, "low", llm.workhorse_model())
                    if punched and not punched.strip().startswith(NO_PITCH):
                        final_text = punched.strip()
                except BaseException as error:
                    if llm.is_interrupt_error(error):
                        raise asyncio.CancelledError(str(error)) from error
                    if not isinstance(error, Exception):
                        raise
        return seed, persona, final_text, None

    tasks = [asyncio.create_task(one(i, s)) for i, s in enumerate(seeds)]
    try:
        results = await asyncio.gather(*tasks)
    except BaseException:
        for t in tasks:
            if not t.done():
                t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
    pitches = [Pitch(seed=s, persona=p, text=t) for s, p, t, _ in results if t]
    declined = [(s, p, reason) for s, p, t, reason in results if reason]
    return pitches, declined
