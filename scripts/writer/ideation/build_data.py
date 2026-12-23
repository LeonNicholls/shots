"""Stage 0 — one-time data build for the ideation tool.

Reads the external concept/archetype sources ONCE and writes small filtered,
versioned subsets into scripts/writer/ideation/data/. The runtime tool never
reads the source directory.

  sparks/<genre_id>.json   up to 300 filtered premise sparks per genre
  sparks/MANIFEST.json     source hashes, thresholds, counts (provenance)
  archetypes.json          45 story archetypes + compatible_genres (hand-editable)

Steps (all resumable; intermediate results cached in data/.build_cache/):
  1. Deterministic pre-filter of concepts.json["unique"]: >= 4 words, normalized exact dedupe.
  2. Embed every spark once; per genre keep the nearest sparks to the centroid of the genre's
     example premises in STORY_IDEAS.md (600, widened to 2000 if < 100 survive tagging).
  3. LLM-tag only the shortlist: is_writing_exercise / references_existing_ip / fits_micro_format /
     requires_mass_spectacle. Keep story situations with no IP, micro-format fit, no spectacle.
  4. Archetype compatibility: one structured call per genre.

Usage:
  python3 scripts/writer/ideation/build_data.py --source-dir /path/to/writer/data [--dry-run] [--force]
"""

import argparse
import array
import concurrent.futures
import datetime
import hashlib
import heapq
import json
import os
import sys
from typing import Callable

from pydantic import BaseModel

import llm
from storage import (
    ARCHETYPES_PATH,
    BUILD_CACHE_DIR,
    PROJECT_ROOT,
    SPARKS_DIR,
    STORY_MATRIX_PATH,
    atomic_write_json,
    genre_brief,
    list_genre_ids,
    load_genre_config,
    read_json,
)

MIN_WORDS = 4
SHORTLIST_SIZES = (600, 2000)
MIN_SPARKS_PER_GENRE = 100
MAX_SPARKS_PER_GENRE = 300
EMBED_BATCH = 100
TAG_BATCH = 100
WORKERS = 8
# Embedding quota is counted per text (20k/min on the current tier); stay under it client-side.
EMBED_BATCHES_PER_MINUTE = 150
# Bump when SparkTag fields change so stale tags are not reused.
TAGS_CACHE_FILE = "tags_v2.json"


class RateLimiter:
    """Thread-safe pacing: at most `calls_per_minute` acquisitions, evenly spaced."""

    def __init__(self, calls_per_minute: int):
        import threading
        self._interval_s = 60.0 / calls_per_minute
        self._next_slot = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        import time
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next_slot)
            self._next_slot = slot + self._interval_s
        delay = slot - now
        if delay > 0:
            time.sleep(delay)


# ---------------------------------------------------------------------------
# Schemas for build-time LLM calls
# ---------------------------------------------------------------------------

class SparkTag(BaseModel):
    spark_number: int
    is_writing_exercise: bool
    references_existing_ip: bool
    fits_micro_format: bool
    requires_mass_spectacle: bool


class SparkTagBatch(BaseModel):
    tags: list[SparkTag]


class ArchetypeCompatibility(BaseModel):
    archetype_name: str
    reason: str
    compatible: bool


class ArchetypeCompatibilityBatch(BaseModel):
    verdicts: list[ArchetypeCompatibility]


TAG_SYSTEM = (
    "You classify one-line story premises for a micro-drama studio that films 2-5 person, "
    "single-location (or 2-3 connected rooms), roughly 4-minute vertical videos with no crowds, "
    "no large VFX set pieces and no existing franchises.\n"
    "For each numbered premise return:\n"
    "- is_writing_exercise: true if it describes a writing FORM or constraint rather than a story situation "
    "(word/sentence limits, 'narrate using only...', 'story told entirely through...', meta commentary about "
    "storytelling, prompts, subreddits or genres in general). A real premise has a who and a predicament.\n"
    "- references_existing_ip: true if it names or clearly depends on a real celebrity, real public figure, "
    "or an existing fictional franchise/character/brand (e.g. Neo, Sherlock, Pokemon, Sean Bean).\n"
    "- fits_micro_format: true if some version of the premise could plausibly play out as a small-cast, "
    "contained-location drama.\n"
    "- requires_mass_spectacle: true if the premise is unworkable without armies, cities being destroyed, "
    "space battles, kaiju or similar large-scale spectacle.\n"
    "Return exactly one tag per premise, using the same spark_number."
)

ARCHETYPE_SYSTEM = (
    "You judge whether a classic story archetype can be GRAFTED onto a micro-drama genre's fixed structure "
    "(its parts, cast limits and location rules) and still make sense. Graftable means the archetype's shape "
    "can drive the genre's dramatic engine without breaking its rules, even if transformed. "
    "Return one verdict per archetype, with a one-sentence reason before the verdict."
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def spark_id_for(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def normalize_text(text: str) -> str:
    return " ".join(text.strip().split())


def prefilter_sparks(raw: list[str]) -> list[str]:
    """Deterministic: drop < MIN_WORDS, dedupe on lowercase-normalized text, keep first spelling, sort."""
    seen: dict[str, str] = {}
    for item in raw:
        if not isinstance(item, str):
            continue
        text = normalize_text(item)
        if len(text.split()) < MIN_WORDS:
            continue
        key = text.lower()
        if key not in seen:
            seen[key] = text
    return sorted(seen.values())


def genre_relevance_vectors(
    genre_ids: list[str],
    story_matrix: list[dict],
    embed: Callable[[list[str]], list[list[float]]],
) -> dict[str, list[float]]:
    """Per genre: normalized centroid of its example premises in STORY_IDEAS.md.

    Ranking against the genre *description* pulls in writing-form exercises (it talks about
    parts, length and structure); example premises describe story situations instead.
    Genres without example premises fall back to the genre brief.
    """
    texts_by_genre = {
        genre_id: [s["prompt"] for s in story_matrix if s["genre_id"] == genre_id] or [genre_brief(load_genre_config(genre_id))]
        for genre_id in genre_ids
    }
    vectors: dict[str, list[float]] = {}
    for genre_id, texts in texts_by_genre.items():
        embedded = [v for i in range(0, len(texts), EMBED_BATCH) for v in embed(texts[i:i + EMBED_BATCH])]
        centroid = [sum(values) / len(embedded) for values in zip(*embedded)]
        vectors[genre_id] = llm.normalize(centroid)
    return vectors


def run_parallel(jobs: list[Callable[[], None]], label: str) -> None:
    if not jobs:
        return
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = [pool.submit(job) for job in jobs]
        for future in concurrent.futures.as_completed(futures):
            future.result()
            done += 1
            if done % 25 == 0 or done == len(jobs):
                print(f"    {label}: {done}/{len(jobs)}")


# ---------------------------------------------------------------------------
# Step 2: embeddings + relevance shortlist
# ---------------------------------------------------------------------------

def embedding_batch_path(cache_dir: str, batch_index: int) -> str:
    return os.path.join(cache_dir, "embeddings", f"batch_{batch_index:05d}.f32")


def embed_all_sparks(sparks: list[str], cache_dir: str, embed: Callable[[list[str]], list[list[float]]]) -> int:
    """Embed in fixed batches; each batch is one atomically written float32 file, so reruns resume."""
    os.makedirs(os.path.join(cache_dir, "embeddings"), exist_ok=True)
    batch_count = (len(sparks) + EMBED_BATCH - 1) // EMBED_BATCH
    limiter = RateLimiter(EMBED_BATCHES_PER_MINUTE)

    def make_job(batch_index: int) -> Callable[[], None]:
        def job() -> None:
            texts = sparks[batch_index * EMBED_BATCH:(batch_index + 1) * EMBED_BATCH]
            limiter.acquire()
            vectors = embed(texts)
            if len(vectors) != len(texts):
                raise RuntimeError(f"Embedding batch {batch_index}: got {len(vectors)} vectors for {len(texts)} texts")
            buffer = array.array("f", [value for vector in vectors for value in vector])
            path = embedding_batch_path(cache_dir, batch_index)
            tmp_path = path + ".tmp"
            with open(tmp_path, "wb") as f:
                buffer.tofile(f)
            os.replace(tmp_path, path)
        return job

    pending = [make_job(i) for i in range(batch_count) if not os.path.exists(embedding_batch_path(cache_dir, i))]
    print(f"  Embedding {len(sparks)} sparks: {batch_count - len(pending)}/{batch_count} batches cached, {len(pending)} to go")
    run_parallel(pending, "embedding batches")
    return batch_count


def shortlist_by_relevance(
    sparks: list[str],
    batch_count: int,
    cache_dir: str,
    genre_vectors: dict[str, list[float]],
    top_k: int,
) -> dict[str, list[tuple[float, int]]]:
    """Return per-genre [(cosine, spark_index)] sorted by descending relevance, top_k each."""
    heaps: dict[str, list[tuple[float, int]]] = {genre_id: [] for genre_id in genre_vectors}
    dim = llm.EMBEDDING_DIM
    for batch_index in range(batch_count):
        buffer = array.array("f")
        path = embedding_batch_path(cache_dir, batch_index)
        with open(path, "rb") as f:
            buffer.frombytes(f.read())
        rows = len(buffer) // dim
        for row in range(rows):
            vector = buffer[row * dim:(row + 1) * dim]
            spark_index = batch_index * EMBED_BATCH + row
            for genre_id, genre_vector in genre_vectors.items():
                score = llm.cosine(vector, genre_vector)
                heap = heaps[genre_id]
                if len(heap) < top_k:
                    heapq.heappush(heap, (score, spark_index))
                elif score > heap[0][0]:
                    heapq.heapreplace(heap, (score, spark_index))
    return {genre_id: sorted(heap, reverse=True) for genre_id, heap in heaps.items()}


# ---------------------------------------------------------------------------
# Step 3: tagging
# ---------------------------------------------------------------------------

def tag_sparks(spark_texts: list[str], tags_path: str, structured: Callable) -> dict[str, dict]:
    """Tag sparks not yet in the tag cache; cache is rewritten atomically after each batch."""
    cache: dict[str, dict] = read_json(tags_path, {})
    todo = sorted({text for text in spark_texts if spark_id_for(text) not in cache})
    print(f"  Tagging: {len(spark_texts) - len(todo)} cached, {len(todo)} to tag")
    batches = [todo[i:i + TAG_BATCH] for i in range(0, len(todo), TAG_BATCH)]

    import threading
    lock = threading.Lock()

    def make_job(batch: list[str]) -> Callable[[], None]:
        def job() -> None:
            numbered = "\n".join(f"{n}. {text}" for n, text in enumerate(batch, start=1))
            result: SparkTagBatch = structured(TAG_SYSTEM, f"PREMISES:\n{numbered}", SparkTagBatch)
            by_number = {tag.spark_number: tag for tag in result.tags}
            with lock:
                for n, text in enumerate(batch, start=1):
                    tag = by_number.get(n)
                    if tag is None:
                        continue  # untagged sparks are retried on the next build run
                    cache[spark_id_for(text)] = tag.model_dump(exclude={"spark_number"})
                atomic_write_json(tags_path, cache)
        return job

    run_parallel([make_job(b) for b in batches], "tag batches")
    return cache


def spark_is_usable(tag: dict | None) -> bool:
    return (
        bool(tag)
        and not tag["is_writing_exercise"]
        and not tag["references_existing_ip"]
        and tag["fits_micro_format"]
        and not tag["requires_mass_spectacle"]
    )


# ---------------------------------------------------------------------------
# Step 4: archetypes
# ---------------------------------------------------------------------------

def build_archetypes(source_path: str, genre_ids: list[str], structured: Callable, force: bool) -> list[dict]:
    with open(source_path, "r", encoding="utf-8") as f:
        source = json.load(f)
    existing = {a["name"]: a for a in read_json(ARCHETYPES_PATH, [])}
    archetypes = []
    for entry in source:
        name = entry["Name"].strip()
        previous = existing.get(name)
        archetypes.append({
            "name": name,
            "description": entry.get("Description", ""),
            "examples": entry.get("Examples", []),
            # Preserve hand edits unless --force
            "compatible_genres": list(previous["compatible_genres"]) if previous and not force else None,
        })
    if all(a["compatible_genres"] is not None for a in archetypes):
        print("  Archetypes: keeping existing compatible_genres (use --force to regenerate)")
        return archetypes

    compat: dict[str, list[str]] = {a["name"]: [] for a in archetypes}
    archetype_list = "\n".join(f"- {a['name']}: {a['description']}" for a in archetypes)
    verdicts_by_genre: dict[str, ArchetypeCompatibilityBatch] = {}

    def make_job(genre_id: str) -> Callable[[], None]:
        def job() -> None:
            brief = genre_brief(load_genre_config(genre_id))
            verdicts_by_genre[genre_id] = structured(
                ARCHETYPE_SYSTEM, f"{brief}\n\nARCHETYPES:\n{archetype_list}", ArchetypeCompatibilityBatch
            )
        return job

    run_parallel([make_job(g) for g in genre_ids], "archetype compatibility genres")
    for genre_id in genre_ids:
        for verdict in verdicts_by_genre[genre_id].verdicts:
            if verdict.compatible and verdict.archetype_name.strip() in compat:
                compat[verdict.archetype_name.strip()].append(genre_id)
    for archetype in archetypes:
        if archetype["compatible_genres"] is None:
            archetype["compatible_genres"] = sorted(compat[archetype["name"]])
    return archetypes


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def build(
    source_dir: str,
    dry_run: bool = False,
    force: bool = False,
    genre_ids: list[str] | None = None,
    cache_dir: str = BUILD_CACHE_DIR,
    sparks_dir: str = SPARKS_DIR,
    embed: Callable[[list[str]], list[list[float]]] = llm.embed_texts,
    structured: Callable = llm.generate_structured,
) -> dict:
    concepts_path = os.path.join(source_dir, "concepts.json")
    archetypes_source = os.path.join(source_dir, "45_story_archetypes.json")
    for path in (concepts_path, archetypes_source):
        if not os.path.exists(path):
            raise FileNotFoundError(f"Required source file missing: {path}")

    genre_ids = genre_ids or list_genre_ids()
    with open(concepts_path, "r", encoding="utf-8") as f:
        raw = json.load(f)["unique"]
    sparks = prefilter_sparks(raw)
    print(f"  Pre-filter: {len(raw)} unique → {len(sparks)} sparks (>= {MIN_WORDS} words, normalized dedupe)")
    if dry_run:
        return {"raw": len(raw), "prefiltered": len(sparks), "genres": genre_ids}

    concepts_sha = sha256_file(concepts_path)
    cache_dir = os.path.join(cache_dir, concepts_sha[:12])
    batch_count = embed_all_sparks(sparks, cache_dir, embed)

    genre_vectors = genre_relevance_vectors(genre_ids, read_json(STORY_MATRIX_PATH, []), embed)
    print("  Ranking sparks per genre by relevance...")
    ranked = shortlist_by_relevance(sparks, batch_count, cache_dir, genre_vectors, max(SHORTLIST_SIZES))

    tags_path = os.path.join(cache_dir, TAGS_CACHE_FILE)
    counts: dict[str, int] = {}
    widened: list[str] = []
    outputs: dict[str, list[dict]] = {}
    for shortlist_size in SHORTLIST_SIZES:
        pending_genres = [g for g in genre_ids if g not in outputs]
        if not pending_genres:
            break
        texts = {sparks[i] for g in pending_genres for _, i in ranked[g][:shortlist_size]}
        tags = tag_sparks(sorted(texts), tags_path, structured)
        for genre_id in pending_genres:
            kept = [
                {"spark_id": spark_id_for(sparks[i]), "text": sparks[i], "genre_relevance": round(score, 4)}
                for score, i in ranked[genre_id][:shortlist_size]
                if spark_is_usable(tags.get(spark_id_for(sparks[i])))
            ][:MAX_SPARKS_PER_GENRE]
            if len(kept) >= MIN_SPARKS_PER_GENRE or shortlist_size == SHORTLIST_SIZES[-1]:
                outputs[genre_id] = kept
                if shortlist_size != SHORTLIST_SIZES[0]:
                    widened.append(genre_id)
            else:
                print(f"    {genre_id}: only {len(kept)} usable sparks in top {shortlist_size}; widening")

    for genre_id, kept in outputs.items():
        atomic_write_json(os.path.join(sparks_dir, f"{genre_id}.json"), kept)
        counts[genre_id] = len(kept)

    archetypes = build_archetypes(archetypes_source, genre_ids, structured, force)
    atomic_write_json(ARCHETYPES_PATH, archetypes)

    manifest = {
        "built_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "sources": {
            "concepts": {"path": concepts_path, "sha256": concepts_sha, "unique_count": len(raw)},
            "archetypes": {"path": archetypes_source, "sha256": sha256_file(archetypes_source)},
            "provenance_note": "concepts.json is condensed from r/WritingPrompts posts; sparks are inspiration inputs only.",
        },
        "models": {"embedding": llm.EMBEDDING_MODEL, "embedding_dim": llm.EMBEDDING_DIM, "tagging": llm.workhorse_model()},
        "thresholds": {
            "min_words": MIN_WORDS,
            "shortlist_sizes": list(SHORTLIST_SIZES),
            "min_sparks_per_genre": MIN_SPARKS_PER_GENRE,
            "max_sparks_per_genre": MAX_SPARKS_PER_GENRE,
        },
        "prefiltered_count": len(sparks),
        "counts": counts,
        "widened_genres": widened,
    }
    atomic_write_json(os.path.join(sparks_dir, "MANIFEST.json"), manifest)
    print(f"  Wrote sparks for {len(counts)} genres ({sum(counts.values())} total) and {len(archetypes)} archetypes")
    return manifest


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

    parser = argparse.ArgumentParser(description="One-time build of the ideation spark and archetype data.")
    parser.add_argument("--source-dir", required=True, help="Directory containing concepts.json and 45_story_archetypes.json")
    parser.add_argument("--genre", action="append", default=None, help="Limit to genre id(s); repeatable")
    parser.add_argument("--dry-run", action="store_true", help="Report pre-filter counts only; no LLM calls")
    parser.add_argument("--force", action="store_true", help="Regenerate archetype compatibility, discarding hand edits")
    args = parser.parse_args()
    try:
        build(args.source_dir, dry_run=args.dry_run, force=args.force, genre_ids=args.genre)
    except (FileNotFoundError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
