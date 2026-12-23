"""ideate.py — multi-engine dramatic story idea generator for the NSS script writer.

Pipeline: seed sampler → persona pitches (GEMINI_THINKING_MODEL) → card conversion →
novelty filter → pass/fail triage (1 repair attempt) → batch slate diversity pass → human selection.
Picked short ideas are written to scripts/writer/ideas/selected/<genre>_<slug>.txt and
fed to the writer with:  main.py --genre <genre> [--set-id <set>] --prompt-file <file>
Picked feature spines (--scale feature) export both the full spine JSON and standalone
per-sequence prompt files playable directly by main.py.

Usage:
  python3 scripts/writer/ideation/ideate.py --genre dinner --count 10
  python3 scripts/writer/ideation/ideate.py --genre interrogation --engine moral_dilemma --story-genre scifi
  python3 scripts/writer/ideation/ideate.py --genre family_ensemble --scale feature --count 6
  python3 scripts/writer/ideation/ideate.py --genre one_room_mystery --dry-run --seed 7
"""

import argparse
import asyncio
import concurrent.futures
import datetime
import os
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Callable

import critic
import llm
import room
from idea_schemas import (
    AnyDraft,
    DramaticEngine,
    FeatureSpineDraft,
    IdeaCard,
    IdeaCardDraft,
    ScaleMode,
    SeedTuple,
    TriageVerdict,
)
from novelty import EmbeddingCache, NoveltyFilter, default_cache_path
from personas import PERSONAS
from seeds import NEW_SET, format_seed, load_axis_values, sample_seeds
from storage import (
    IDEAS_DIR,
    PROJECT_ROOT,
    SEED_LIBRARY_PATH,
    STANDING_SETS_CATALOG_PATH,
    STORY_MATRIX_PATH,
    append_jsonl,
    atomic_write_json,
    genre_brief,
    list_genre_ids,
    load_genre_config,
    read_json,
)

LLM_WORKERS = 4


@dataclass
class Dependencies:
    """Injectable LLM calls so tests run offline."""
    generate_prose: Callable = llm.generate_prose
    structured: Callable = llm.generate_structured
    embed: Callable = llm.embed_texts


@dataclass
class RoundResult:
    survivors: list[IdeaCard] = field(default_factory=list)
    dropped: list[dict] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Pool
# ---------------------------------------------------------------------------

class IdeaPool:
    """pool.json keyed by structural fingerprint; writes are atomic, adds are idempotent."""

    def __init__(self, ideas_dir: str):
        self.path = os.path.join(ideas_dir, "pool.json")
        raw = read_json(self.path, {"ideas": {}})
        self.ideas: dict[str, IdeaCard] = {fp: IdeaCard.model_validate(c) for fp, c in raw["ideas"].items()}

    def save(self) -> None:
        atomic_write_json(self.path, {"ideas": {fp: c.model_dump(mode="json") for fp, c in self.ideas.items()}})

    def add(self, card: IdeaCard) -> bool:
        if card.fingerprint in self.ideas:
            return False
        self.ideas[card.fingerprint] = card
        return True

    def set_status(self, fingerprint: str, status: str) -> IdeaCard:
        card = self.ideas[fingerprint].model_copy(update={"status": status})
        self.ideas[fingerprint] = card
        return card

    def for_genre(self, genre_id: str, scale: ScaleMode | None = None) -> list[IdeaCard]:
        return [
            c for c in self.ideas.values()
            if c.genre_id == genre_id and (scale is None or c.scale == scale)
        ]


# ---------------------------------------------------------------------------
# Round
# ---------------------------------------------------------------------------

def _parallel(fn: Callable, items: list) -> list:
    workers = 1 if llm.is_local_ollama_active() else LLM_WORKERS
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, items))


def _safe(fn: Callable) -> Callable:
    """Wrap an LLM step so one failure drops one idea (with logged reason) instead of the whole round."""
    def wrapper(item):
        try:
            return fn(item), None
        except Exception as error:
            return None, f"{type(error).__name__}: {error}"
    return wrapper


def run_round(
    genre_id: str,
    count: int,
    seed: int,
    ideas_dir: str = IDEAS_DIR,
    persona_ids: list[str] | None = None,
    use_embeddings: bool = True,
    scale: ScaleMode = "short",
    engine_override: DramaticEngine | None = None,
    story_genre_override: str | None = None,
    punch_up: bool = True,
    prefer_history: bool = False,
    deps: Dependencies | None = None,
) -> RoundResult:
    deps = deps or Dependencies()
    genre_config = load_genre_config(genre_id)
    library = read_json(SEED_LIBRARY_PATH, {})
    banned = library["banned_tropes"].get("_universal", []) + library["banned_tropes"].get(genre_id, [])
    story_matrix = read_json(STORY_MATRIX_PATH, [])
    catalog_sets = read_json(STANDING_SETS_CATALOG_PATH, {}).get("sets", {})
    valid_arena_ids = list_genre_ids()
    catalog_set_ids = sorted(catalog_sets)

    pool = IdeaPool(ideas_dir)
    genre_cards = pool.for_genre(genre_id)
    used_names = {name for c in pool.ideas.values() for name in c.seed.character_names}
    selection_log_path = os.path.join(ideas_dir, "selection_log.jsonl") if prefer_history else None
    seeds = sample_seeds(
        genre_id,
        count,
        seed,
        load_axis_values(genre_id),
        used_partial_keys={c.seed.partial_key() for c in genre_cards},
        used_spark_ids={c.seed.premise_spark_id for c in genre_cards},
        used_full_names=used_names,
        scale=scale,
        engine_override=engine_override,
        story_genre_override=story_genre_override,
        selection_log_path=selection_log_path,
    )
    result = RoundResult()
    dropped_log = os.path.join(ideas_dir, "dropped.jsonl")

    def drop(seed_tuple: SeedTuple, stage: str, reason: str, persona: str = "", title: str = "") -> None:
        record = {
            "at": datetime.datetime.now().isoformat(timespec="seconds"), "genre_id": genre_id, "scale": scale,
            "stage": stage, "reason": reason, "persona": persona, "title": title, "seed": seed_tuple.model_dump(),
        }
        result.dropped.append(record)
        append_jsonl(dropped_log, record)
        print(f"    ✗ [{stage}] {title or seed_tuple.premise_spark_text[:50]} — {reason}")

    # Stage 2 — pitches
    punch_label = " + Showrunner punch-up" if punch_up else ""
    punch_model_note = (
        f" (+ {llm.workhorse_model()} punch-up)"
        if punch_up and llm.workhorse_model() != llm.thinking_model()
        else ""
    )
    print(f"\n[Stage 2: Writers' Room ({scale}{punch_label})] {len(seeds)} pitches via {llm.thinking_model()}{punch_model_note}...")
    pitches, declined = asyncio.run(room.generate_pitches(
        seeds,
        genre_config,
        room.existing_ideas_negative_space(story_matrix, genre_id),
        banned,
        catalog_sets,
        persona_ids=persona_ids,
        arena_ids=valid_arena_ids,
        punch_up=punch_up,
        generate=deps.generate_prose,
    ))
    for seed_tuple, persona, reason in declined:
        drop(seed_tuple, "pitch", reason, persona)

    # Stage 3 — conversion
    print(f"[Stage 3: Card Converter] {len(pitches)} pitches via {llm.fast_model()}...")
    converted = _parallel(
        _safe(lambda p: critic.convert_pitch(
            p.text, p.seed, valid_arena_ids=valid_arena_ids, catalog_set_ids=catalog_set_ids,
            structured=deps.structured,
        )),
        pitches,
    )

    novelty = NoveltyFilter(
        EmbeddingCache(default_cache_path(ideas_dir), embed=deps.embed),
        corpus_texts=[s["prompt"] for s in story_matrix] + [c.prompt for c in pool.ideas.values()],
        known_fingerprints=set(pool.ideas),
        use_embeddings=use_embeddings,
    )

    def novelty_pass(candidates: list[tuple[room.Pitch, AnyDraft]]) -> list[tuple[room.Pitch, AnyDraft, str]]:
        kept = []
        for pitch, draft in candidates:
            verdict = novelty.check(draft, pitch.seed)
            if verdict.accepted:
                kept.append((pitch, draft, verdict.fingerprint))
            else:
                drop(pitch.seed, "novelty", verdict.reason, pitch.persona, draft.title)
        return kept

    def triage_one(item: tuple[room.Pitch, AnyDraft, str]) -> TriageVerdict:
        pitch, draft, _ = item
        context = genre_brief(genre_config, pitch.seed.dramatic_engine)
        return critic.triage(
            draft,
            context,
            genre_config.get("capability_profile", {}),
            banned,
            seed=pitch.seed,
            catalog_sets=catalog_sets,
            valid_arena_ids=valid_arena_ids,
            structured=deps.structured,
        )

    candidates = []
    for pitch, (draft, error) in zip(pitches, converted):
        if error:
            drop(pitch.seed, "convert", error, pitch.persona)
        else:
            candidates.append((pitch, draft))

    # Stage 4 + 5 with one repair attempt
    print("[Stage 4/5: Novelty Filter + Triage Critic]")
    survivors: list[tuple[room.Pitch, AnyDraft, str]] = []
    to_review = novelty_pass(candidates)
    for attempt in (1, 2):
        verdicts = _parallel(_safe(triage_one), to_review)
        failed: list[tuple[room.Pitch, AnyDraft, str, TriageVerdict]] = []
        for item, (verdict, error) in zip(to_review, verdicts):
            pitch, draft, fingerprint = item
            if error:
                novelty.release(fingerprint)
                drop(pitch.seed, "triage", error, pitch.persona, draft.title)
            elif verdict.passed():
                survivors.append(item)
            elif attempt == 1:
                failed.append((pitch, draft, fingerprint, verdict))
            else:
                novelty.release(fingerprint)
                drop(pitch.seed, "triage", verdict.failure_summary(), pitch.persona, draft.title)
        if attempt == 2 or not failed:
            break
        print(f"    ↻ repairing {len(failed)} card(s) that failed triage")
        for _, _, fingerprint, _ in failed:
            novelty.release(fingerprint)
        repaired = _parallel(
            _safe(lambda f: critic.convert_pitch(
                f[0].text,
                f[0].seed,
                repair_notes=f"{f[3].failure_summary()}\nFIX: {f[3].repair_instructions}",
                valid_arena_ids=valid_arena_ids,
                catalog_set_ids=catalog_set_ids,
                structured=deps.structured,
            )),
            failed,
        )
        retry = []
        for (pitch, draft, _, _), (new_draft, error) in zip(failed, repaired):
            if error:
                drop(pitch.seed, "repair", error, pitch.persona, draft.title)
            else:
                retry.append((pitch, new_draft))
        to_review = novelty_pass(retry)

    # Stage 5.5 — Batch-level Slate Diversity Pass (eliminates structural plot-skeleton clones)
    if len(survivors) >= 2:
        print("[Stage 5.5: Slate Diversity Critic]")
        slate_verdict, slate_err = _safe(
            lambda ds: critic.audit_slate_diversity(ds, locked_engine=engine_override, structured=deps.structured)
        )([d for _, d, _ in survivors])
        if slate_err is None and slate_verdict.clone_groups:
            dup_map: dict[int, tuple[str, str]] = {}
            for group in slate_verdict.clone_groups:
                for dup_num in group.duplicate_card_numbers:
                    idx = dup_num - 1
                    if dup_num != group.keep_card_number and 0 <= idx < len(survivors) and idx not in dup_map:
                        dup_map[idx] = (group.plot_skeleton_reason, group.pivot_instructions)
            if dup_map:
                print(f"    ↻ pivoting {len(dup_map)} intra-batch structural clone(s)")
                kept_survivors = [item for idx, item in enumerate(survivors) if idx not in dup_map]
                clone_items = [(survivors[idx], reason, pivot) for idx, (reason, pivot) in sorted(dup_map.items())]
                for (_, _, fp), _, _ in clone_items:
                    novelty.release(fp)
                lock_note = (
                    f"\nIMPORTANT: Keep dramatic_engine='{engine_override.value}' unchanged while pivoting the plot skeleton."
                    if engine_override is not None
                    else ""
                )
                pivoted = _parallel(
                    _safe(lambda entry: critic.convert_pitch(
                        entry[0][0].text,
                        entry[0][0].seed,
                        repair_notes=f"slate_clone: {entry[1]}\nPIVOT PLOT SKELETON: {entry[2]}{lock_note}",
                        valid_arena_ids=valid_arena_ids,
                        catalog_set_ids=catalog_set_ids,
                        structured=deps.structured,
                    )),
                    clone_items,
                )
                pivot_candidates = []
                for ((pitch, old_draft, _), reason, _), (new_draft, err) in zip(clone_items, pivoted):
                    if err:
                        drop(pitch.seed, "slate_diversity", err, pitch.persona, old_draft.title)
                    else:
                        if (
                            engine_override is None
                            and new_draft.dramatic_engine != pitch.seed.dramatic_engine
                            and new_draft.dramatic_engine != DramaticEngine.EPISTEMIC_REVERSAL
                        ):
                            pitch = room.Pitch(
                                seed=pitch.seed.model_copy(update={"dramatic_engine": new_draft.dramatic_engine}),
                                persona=pitch.persona,
                                text=pitch.text,
                            )
                        pivot_candidates.append((pitch, new_draft))
                pivot_novel = novelty_pass(pivot_candidates)
                pivot_verdicts = _parallel(_safe(triage_one), pivot_novel)
                repaired_clones: list[tuple[room.Pitch, AnyDraft, str]] = []
                for item, (verdict, err) in zip(pivot_novel, pivot_verdicts):
                    pitch, draft, fp = item
                    if err:
                        novelty.release(fp)
                        drop(pitch.seed, "slate_diversity", err, pitch.persona, draft.title)
                    elif verdict.passed():
                        repaired_clones.append(item)
                    else:
                        novelty.release(fp)
                        drop(pitch.seed, "slate_diversity", verdict.failure_summary(), pitch.persona, draft.title)
                combined = kept_survivors + repaired_clones
                if repaired_clones and len(combined) >= 2:
                    second_check, err2 = _safe(
                        lambda ds: critic.audit_slate_diversity(
                            ds, locked_engine=engine_override, structured=deps.structured
                        )
                    )([d for _, d, _ in combined])
                    if err2 is None and second_check.clone_groups:
                        still_dup = {
                            dup_num - 1
                            for g in second_check.clone_groups
                            for dup_num in g.duplicate_card_numbers
                            if dup_num != g.keep_card_number and 0 <= dup_num - 1 < len(combined)
                        }
                        final_survivors = []
                        for idx, item in enumerate(combined):
                            if idx in still_dup:
                                pitch, draft, fp = item
                                novelty.release(fp)
                                drop(pitch.seed, "slate_diversity", "persistent_plot_skeleton_clone", pitch.persona, draft.title)
                            else:
                                final_survivors.append(item)
                        combined = final_survivors
                survivors = combined

    now = datetime.datetime.now().isoformat(timespec="seconds")
    for pitch, draft, fingerprint in survivors:
        card = IdeaCard(
            fingerprint=fingerprint,
            genre_id=genre_id,
            scale=scale,
            title=draft.title,
            prompt=draft.prompt,
            category_tag=pitch.seed.primary_axis(),
            draft=draft,
            seed=pitch.seed,
            persona=pitch.persona,
            pitch=pitch.text,
            created_at=now,
        )
        if pool.add(card):
            result.survivors.append(card)
    pool.save()
    print(f"\n  {len(result.survivors)} survivor(s), {len(result.dropped)} dropped (see {dropped_log})")
    return result


# ---------------------------------------------------------------------------
# Human selection
# ---------------------------------------------------------------------------

def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
    return slug[:60] or "untitled"


def _atomic_write_text(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp_path, path)


def format_writer_prompt(
    dramatic_engine: DramaticEngine,
    story_genre: str,
    tone_register: str,
    prompt_text: str,
    sequence_header: str = "",
    feature_bible_path: str = "",
) -> str:
    """Emit metadata tag when using a non-mystery engine so the downstream writer skips forensic alibi mandates."""
    tags: list[str] = []
    if dramatic_engine != DramaticEngine.EPISTEMIC_REVERSAL:
        tags.append(f"STORY ENGINE: {dramatic_engine.value}")
        if story_genre:
            tags.append(f"MOVIE GENRE: {story_genre}")
        if tone_register:
            tags.append(f"TONE: {tone_register}")
    if sequence_header:
        tags.append(sequence_header)
    header = f"[{' | '.join(tags)}]\n" if tags else ""
    if feature_bible_path:
        header += f"[FEATURE BIBLE: {feature_bible_path}]\n"
    if not header:
        return prompt_text.strip() + "\n"
    return f"{header}\n{prompt_text.strip()}\n"


def _build_feature_bible_payload(card: IdeaCard) -> dict:
    """Constructs a canonical feature continuity bible JSON locking recurring cast `@ID`, DNA, voice, and chapter handoffs."""
    assert isinstance(card.draft, FeatureSpineDraft)
    cast_entries = []
    if card.draft.recurring_cast:
        for m in card.draft.recurring_cast:
            cid = m.char_id or ("@" + re.sub(r"[^A-Z0-9_]", "_", m.name.upper()).strip("_"))
            cast_entries.append({
                "char_id": cid if cid.startswith("@") else f"@{cid}",
                "name": m.name,
                "role": m.role,
                "dna_summary": m.dna_summary,
                "voice_hint": m.voice_hint,
                "arc_summary": m.arc_summary,
            })
    else:
        for idx, nm in enumerate(card.seed.character_names[: card.draft.cast_size]):
            cid = "@" + re.sub(r"[^A-Z0-9_]", "_", nm.upper()).strip("_")
            cast_entries.append({
                "char_id": cid,
                "name": nm,
                "role": "protagonist" if idx == 0 else "supporting",
                "dna_summary": "",
                "voice_hint": "",
                "arc_summary": "",
            })
    return {
        "title": card.title,
        "logline": card.draft.logline,
        "dramatic_engine": card.draft.dramatic_engine.value,
        "protagonist_want": card.draft.protagonist_want,
        "protagonist_need": card.draft.protagonist_need,
        "central_lie": card.draft.central_lie,
        "thematic_question": card.draft.thematic_question,
        "recurring_cast": cast_entries,
        "sequences": [s.model_dump(mode="json") for s in card.draft.sequences],
    }


def write_selected(card: IdeaCard, ideas_dir: str) -> list[tuple[str, str, str]]:
    """Write selected card prompt file(s). Returns list of `(genre_id, set_id, path)`."""
    slug = slugify(card.title)
    selected_dir = os.path.join(ideas_dir, "selected")
    if isinstance(card.draft, FeatureSpineDraft):
        spine_path = os.path.join(selected_dir, f"feature_{card.genre_id}_{slug}.json")
        bible_path = os.path.join(selected_dir, f"{slug}_feature_bible.json")
        atomic_write_json(spine_path, card.model_dump(mode="json"))
        atomic_write_json(bible_path, _build_feature_bible_payload(card))
        try:
            rel_bible = os.path.relpath(bible_path, PROJECT_ROOT)
            bible_ref = bible_path if rel_bible.startswith("..") else rel_bible
        except ValueError:
            bible_ref = bible_path
        total = len(card.draft.sequences)
        written: list[tuple[str, str, str]] = []
        prior_delta = ""
        for seq in card.draft.sequences:
            seq_path = os.path.join(
                selected_dir,
                f"feature_{slug}_seq{seq.sequence_number:02d}_{seq.arena_genre_id}.txt",
            )
            continuity_lines: list[str] = []
            if prior_delta:
                continuity_lines.append(f"PRIOR SEQUENCE HANDOFF: {prior_delta}")
            if seq.entering_state:
                continuity_lines.append(f"ENTERING STATE: {seq.entering_state}")
            if seq.exiting_state_delta:
                continuity_lines.append(f"TARGET EXIT STATE: {seq.exiting_state_delta}")
            if seq.carryover_props:
                continuity_lines.append(f"CARRYOVER PROPS: {', '.join(seq.carryover_props)}")
            seq_body = seq.sequence_prompt.strip()
            if continuity_lines:
                seq_body = seq_body + "\n\n" + "\n".join(continuity_lines)
            payload = format_writer_prompt(
                seq.dramatic_engine,
                card.seed.story_genre,
                card.seed.tone_register,
                seq_body,
                sequence_header=f"FEATURE SEQUENCE {seq.sequence_number}/{total}: {seq.sequence_title}",
                feature_bible_path=bible_ref,
            )
            _atomic_write_text(seq_path, payload)
            written.append((seq.arena_genre_id, seq.set_id, seq_path))
            prior_delta = seq.exiting_state_delta or seq.value_shift
        return written

    path = os.path.join(selected_dir, f"{card.genre_id}_{slug}.txt")
    payload = format_writer_prompt(
        card.draft.dramatic_engine,
        card.seed.story_genre,
        card.seed.tone_register,
        card.prompt,
    )
    _atomic_write_text(path, payload)
    return [(card.genre_id, card.draft.resolved_set_id, path)]


def writer_command(
    genre_id: str,
    prompt_file: str,
    set_id: str | None = None,
    provider_args: str = "",
) -> str:
    rel = os.path.relpath(prompt_file, PROJECT_ROOT)
    set_flag = f" --set-id {set_id}" if set_id and set_id != NEW_SET else ""
    extra = f" {provider_args.strip()}" if provider_args and provider_args.strip() else ""
    return f"./scripts/writer/.venv/bin/python scripts/writer/main.py --genre {genre_id}{set_flag} --prompt-file {rel}{extra}"


def print_slate(cards: list[IdeaCard]) -> None:
    for number, card in enumerate(cards, start=1):
        d = card.draft
        print("\n" + "─" * 80)
        print(
            f" [{number}] {card.title}   ({card.persona}, {d.dramatic_engine.value}, "
            f"{card.seed.story_genre}/{card.seed.tone_register}, status: {card.status})"
        )
        print(f"     Logline  : {d.logline}")
        if isinstance(d, FeatureSpineDraft):
            print(f"     Want/Need: Want: {d.protagonist_want} | Need: {d.protagonist_need}")
            print(f"     Choice   : {d.turn_type.value} — {d.climactic_choice}")
            print(f"     Sequences: {len(d.sequences)} chapters (Cast: {d.cast_size}, Anchor Set: {d.resolved_set_id})")
            for seq in d.sequences:
                print(
                    f"       - Seq {seq.sequence_number} [{seq.arena_genre_id} @ {seq.set_id}] "
                    f"{seq.sequence_title} ({seq.value_shift})"
                )
        else:
            print(f"     Hook     : {d.engine}")
            print(f"     Conflict : {d.central_conflict}")
            print(f"     Turn     : {d.turn_type.value} — {d.turning_point}")
            print(f"     Set      : {d.resolved_set_id}   Cast: {d.cast_size}   Axis: {card.seed.primary_axis()}")
        print(f"     Spark    : \"{card.seed.premise_spark_text}\"")
    print("─" * 80)


def apply_selection(
    pool: IdeaPool,
    cards: list[IdeaCard],
    numbers: list[int],
    status: str,
    ideas_dir: str,
    provider_args: str = "",
) -> list[str]:
    """Mark cards picked/rejected, log to selection_log.jsonl; return written prompt files for picks."""
    written_paths: list[str] = []
    for number in numbers:
        if not 1 <= number <= len(cards):
            print(f"  (ignoring #{number}: out of range)")
            continue
        card = pool.set_status(cards[number - 1].fingerprint, status)
        cards[number - 1] = card
        append_jsonl(os.path.join(ideas_dir, "selection_log.jsonl"), {
            "at": datetime.datetime.now().isoformat(timespec="seconds"), "action": status,
            "fingerprint": card.fingerprint, "genre_id": card.genre_id, "scale": card.scale,
            "dramatic_engine": card.draft.dramatic_engine.value, "title": card.title,
            "persona": card.persona, "seed": card.seed.model_dump(),
        })
        if status == "selected":
            exported = write_selected(card, ideas_dir)
            for seq_genre, seq_set, path in exported:
                written_paths.append(path)
                print(f"  ✓ {card.title} → {path}\n    {writer_command(seq_genre, path, seq_set, provider_args=provider_args)}")
        else:
            print(f"  ✗ rejected {card.title}")
    pool.save()
    return written_paths


def selection_loop(
    genre_id: str,
    cards: list[IdeaCard],
    ideas_dir: str,
    more: Callable[[], list[IdeaCard]] | None,
    provider_args: str = "",
) -> None:
    pool = IdeaPool(ideas_dir)
    cards = [pool.ideas[c.fingerprint] for c in cards if c.fingerprint in pool.ideas]
    print_slate(cards)
    help_text = "Commands: pick <n> [n...] | reject <n> [n...] | more | show | done"
    print(help_text)
    while True:
        try:
            raw = input("ideate> ").strip()
        except EOFError:
            break
        if not raw:
            continue
        command, *args = raw.split()
        if command in ("pick", "reject"):
            try:
                numbers = [int(a) for a in args]
            except ValueError:
                print("  Numbers only, e.g. 'pick 2 5'")
                continue
            apply_selection(
                pool,
                cards,
                numbers,
                "selected" if command == "pick" else "rejected",
                ideas_dir,
                provider_args=provider_args,
            )
        elif command == "more" and more is not None:
            cards.extend(more())
            pool = IdeaPool(ideas_dir)
            cards = [pool.ideas[c.fingerprint] for c in cards]
            print_slate(cards)
        elif command == "show":
            print_slate(cards)
        elif command in ("done", "quit", "exit"):
            break
        else:
            print(help_text)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    engines = [e.value for e in DramaticEngine]
    parser = argparse.ArgumentParser(description="Generate original dramatic story ideas for the NSS script writer.")
    parser.add_argument("--genre", required=True, help="NSS arena/format id (e.g. dinner, interrogation, golden_hour_exterior)")
    parser.add_argument("--count", type=int, default=12, help="Seed tuples / pitches per round (default 12)")
    parser.add_argument("--seed", type=int, default=None, help="Sampler seed for reproducible tuples (default: time-based, printed)")
    parser.add_argument("--scale", choices=["short", "feature"], default="short", help="Story scale: 'short' (<10m, default) or 'feature' (6-8 sequence spine)")
    parser.add_argument("--engine", choices=engines, default=None, help=f"Lock dramatic engine (default: balanced per-genre mix from {', '.join(engines)})")
    parser.add_argument("--story-genre", default=None, help="Optional movie genre overlay (e.g. drama, thriller, dark_comedy, scifi, romance, crime, horror)")
    parser.add_argument("--personas", default=",".join(PERSONAS), help=f"Comma-separated personas (default: all: {','.join(PERSONAS)})")
    parser.add_argument("--no-interactive", action="store_true", help="Add survivors to the pool without picking")
    parser.add_argument("--review", action="store_true", help="Pick from existing candidates in the pool (no generation)")
    parser.add_argument("--dry-run", action="store_true", help="Print sampled seed tuples only; no LLM calls")
    parser.add_argument("--no-embeddings", action="store_true", help="Disable semantic + spark-restatement checks (fingerprint only)")
    parser.add_argument("--no-punchup", action="store_true", help="Disable the 2nd-turn Showrunner entertainment punch-up pass (enabled by default)")
    parser.add_argument("--prefer-history", action="store_true", help="Upweight dramatic engines favored in selection_log.jsonl")
    parser.add_argument("--provider", default=None, help="Default LLM provider: gemini (default), ollama (local RTX 4090), or ollama-cloud")
    parser.add_argument("--thinking-model", default=None, help="Turn 1 pitch model or provider:model spec (e.g. gemini:gemini-4-neon, ollama:qwen4:35b-a3b-q4_K_M, ollama:kimi-k3.1-pro:cloud)")
    parser.add_argument("--model", default=None, help="Workhorse model for Showrunner punch-up and structured cards (or provider:model spec)")
    parser.add_argument("--fast-model", default=None, help="Optional fast structured model override for converter/triage/diversity")
    parser.add_argument("--embedding-model", default=None, help="Novelty filter embedding model (e.g. ollama:embeddinggemma-2 or gemini:gemini-embedding-001)")
    parser.add_argument("--ideas-dir", default=IDEAS_DIR, help=argparse.SUPPRESS)
    return parser


def _format_provider_cli_args(args: argparse.Namespace) -> str:
    parts: list[str] = []
    if getattr(args, "provider", None):
        parts.append(f"--provider {args.provider}")
    if getattr(args, "thinking_model", None):
        parts.append(f"--thinking-model {args.thinking_model}")
    if getattr(args, "model", None):
        parts.append(f"--model {args.model}")
    if getattr(args, "fast_model", None):
        parts.append(f"--fast-model {args.fast_model}")
    return " ".join(parts)


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
    args = build_parser().parse_args(argv)
    llm.configure_models(
        provider=args.provider,
        thinking_model=args.thinking_model,
        workhorse_model=args.model,
        fast_model=args.fast_model,
        embedding_model=args.embedding_model,
    )
    provider_args = _format_provider_cli_args(args)
    persona_ids = [p.strip() for p in args.personas.split(",") if p.strip()]
    engine_override = DramaticEngine(args.engine) if args.engine else None

    try:
        load_genre_config(args.genre)
        if args.review:
            candidates = [
                c for c in IdeaPool(args.ideas_dir).for_genre(args.genre, scale=args.scale)
                if c.status == "candidate"
            ]
            if not candidates:
                print(f"No {args.scale} candidate ideas for '{args.genre}' in the pool.")
                return 0
            selection_loop(args.genre, candidates, args.ideas_dir, more=None, provider_args=provider_args)
            return 0

        seed = args.seed if args.seed is not None else int(time.time())
        print(f"Sampler seed: {seed}  (re-run with --seed {seed} to reproduce the tuples)")
        if args.dry_run:
            pool_obj = IdeaPool(args.ideas_dir)
            genre_pool = pool_obj.for_genre(args.genre)
            used_names = {name for c in pool_obj.ideas.values() for name in c.seed.character_names}
            for seed_tuple in sample_seeds(
                args.genre,
                args.count,
                seed,
                load_axis_values(args.genre),
                used_partial_keys={c.seed.partial_key() for c in genre_pool},
                used_spark_ids={c.seed.premise_spark_id for c in genre_pool},
                used_full_names=used_names,
                scale=args.scale,
                engine_override=engine_override,
                story_genre_override=args.story_genre,
                selection_log_path=os.path.join(args.ideas_dir, "selection_log.jsonl") if args.prefer_history else None,
            ):
                print(format_seed(seed_tuple))
            return 0

        state = {"seed": seed}

        def next_round() -> list[IdeaCard]:
            survivors = run_round(
                args.genre,
                args.count,
                state["seed"],
                args.ideas_dir,
                persona_ids,
                use_embeddings=not args.no_embeddings,
                scale=args.scale,
                engine_override=engine_override,
                story_genre_override=args.story_genre,
                punch_up=not args.no_punchup,
                prefer_history=args.prefer_history,
            ).survivors
            state["seed"] += 1
            return survivors

        survivors = next_round()
        if args.no_interactive:
            print(f"Added {len(survivors)} candidate(s) to the pool. Pick later with --review.")
            return 0
        if not survivors:
            print("No survivors this round. Try again with a different --seed or --count.")
            return 0
        selection_loop(args.genre, survivors, args.ideas_dir, more=next_round, provider_args=provider_args)
        return 0
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\nInterrupted.", file=sys.stderr)
        return 130
    except (FileNotFoundError, ValueError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
