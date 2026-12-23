"""Stage 4 — novelty filter.

1. Structural fingerprint must be new (pool + this batch).
2. Spark-restatement: an idea whose logline is too close to its own source spark is dropped.
3. Semantic similarity of the idea's premise text vs story_matrix.json, the pool and this batch.

Embeddings are cached on disk keyed by (model, dim, text) so reruns cost nothing.
"""

import hashlib
import os
from dataclasses import dataclass
from typing import Callable

import llm
from idea_schemas import AnyDraft, SeedTuple, fingerprint_for
from storage import atomic_write_json, read_json

# Tuned on the 296 distinct STORY_IDEAS.md premises (43,660 pairs) with gemini-embedding-001 @ 256 dims:
# median 0.825, p99.9 0.903, max 0.933 — so only >= 0.94 indicates a true near-duplicate.
SEMANTIC_DUPLICATE_THRESHOLD = 0.94
# Tuned on 20 hand-labelled (spark, logline) pairs with gemini-embedding-001 @ 256 dims:
# restatements scored 0.941–0.996, genuine transformations 0.768–0.897.
SPARK_RESTATEMENT_THRESHOLD = 0.92

Embedder = Callable[[list[str]], list[list[float]]]


class EmbeddingCache:
    def __init__(self, path: str, embed: Embedder = llm.embed_texts):
        self.path = path
        self._embed = embed
        self._store: dict[str, list[float]] = read_json(path, {})

    @staticmethod
    def key(text: str) -> str:
        raw = f"{llm.active_embedding_cache_id()}|{text}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def get_many(self, texts: list[str]) -> list[list[float]]:
        missing = sorted({t for t in texts if self.key(t) not in self._store})
        for start in range(0, len(missing), 100):
            chunk = missing[start:start + 100]
            for text, vector in zip(chunk, self._embed(chunk)):
                self._store[self.key(text)] = vector
        if missing:
            atomic_write_json(self.path, self._store)
        return [self._store[self.key(t)] for t in texts]


@dataclass(frozen=True)
class NoveltyVerdict:
    accepted: bool
    reason: str
    fingerprint: str


class NoveltyFilter:
    """Stateful per run: accepted ideas join the comparison set for later ideas in the batch."""

    def __init__(
        self,
        cache: EmbeddingCache,
        corpus_texts: list[str],
        known_fingerprints: set[str],
        use_embeddings: bool = True,
        semantic_threshold: float = SEMANTIC_DUPLICATE_THRESHOLD,
        restatement_threshold: float = SPARK_RESTATEMENT_THRESHOLD,
    ):
        self.cache = cache
        self.use_embeddings = use_embeddings
        self.semantic_threshold = semantic_threshold
        self.restatement_threshold = restatement_threshold
        self.known_fingerprints = set(known_fingerprints)
        self.comparison_vectors: list[tuple[str, list[float]]] = []
        # Vectors of ideas accepted in THIS run, keyed by fingerprint, so release() can withdraw them.
        self.batch_vectors: dict[str, tuple[str, list[float]]] = {}
        if use_embeddings and corpus_texts:
            self.comparison_vectors = list(zip(corpus_texts, cache.get_many(corpus_texts)))

    def release(self, fingerprint: str) -> None:
        """Withdraw an accepted idea (e.g. it failed triage) so it no longer blocks later ideas or its own repair."""
        self.known_fingerprints.discard(fingerprint)
        self.batch_vectors.pop(fingerprint, None)

    def check(self, draft: AnyDraft, seed: SeedTuple) -> NoveltyVerdict:
        fingerprint = fingerprint_for(seed, draft.turn_type)
        if fingerprint in self.known_fingerprints:
            return NoveltyVerdict(False, "duplicate_fingerprint", fingerprint)

        if self.use_embeddings:
            logline_vec, spark_vec, prompt_vec = self.cache.get_many(
                [draft.logline, seed.premise_spark_text, draft.prompt]
            )
            restatement = llm.cosine(logline_vec, spark_vec)
            if restatement >= self.restatement_threshold:
                return NoveltyVerdict(False, f"restates_spark (cosine {restatement:.3f})", fingerprint)
            for text, vector in self.comparison_vectors + list(self.batch_vectors.values()):
                similarity = llm.cosine(prompt_vec, vector)
                if similarity >= self.semantic_threshold:
                    return NoveltyVerdict(
                        False, f"semantic_duplicate (cosine {similarity:.3f}) of: {text[:80]}", fingerprint
                    )
            self.batch_vectors[fingerprint] = (draft.prompt, prompt_vec)

        self.known_fingerprints.add(fingerprint)
        return NoveltyVerdict(True, "", fingerprint)


def default_cache_path(ideas_dir: str) -> str:
    return os.path.join(ideas_dir, "embeddings_cache.json")
