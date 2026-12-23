"""100-Endings Narrative Tension Probe: measures forecast entropy across sequence boundaries."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any

from ..fountain.ast_types import FountainDocument
from ..fountain.parser import serialize_scene
from ..runtime.router import ModelRouter, ModelTier, PromptPacket

logger = logging.getLogger("feature_writer.tension_probe")


def _cosine_sim(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


@dataclass
class SequenceEntropyPoint:
    sequence_num: int
    up_to_scene_id: str
    num_rollouts: int
    num_clusters: int
    shannon_entropy_bits: float
    normalized_entropy: float
    dominant_cluster_share: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "sequence_num": self.sequence_num,
            "up_to_scene_id": self.up_to_scene_id,
            "num_rollouts": self.num_rollouts,
            "num_clusters": self.num_clusters,
            "shannon_entropy_bits": round(self.shannon_entropy_bits, 4),
            "normalized_entropy": round(self.normalized_entropy, 4),
            "dominant_cluster_share": round(self.dominant_cluster_share, 4),
        }


@dataclass
class TensionCurveReport:
    passed: bool
    boundary_points: list[SequenceEntropyPoint] = field(default_factory=list)
    premature_collapse_at_seq: int | None = None
    issues: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "boundary_points": [p.to_dict() for p in self.boundary_points],
            "premature_collapse_at_seq": self.premature_collapse_at_seq,
            "issues": list(self.issues),
        }


def _unit_vec(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n > 0.0 else list(v)


def _cluster_embeddings(vectors: list[list[float]], threshold: float) -> list[list[int]]:
    if not vectors:
        return []
    if len(vectors) == 1:
        return [[0]]

    dim = len(vectors[0])
    unit_vecs = [_unit_vec(v) for v in vectors]
    mean_vec = _unit_vec([sum(u[d] for u in unit_vecs) / len(unit_vecs) for d in range(dim)])
    sims_to_mean = [_cosine_sim(u, mean_vec) for u in unit_vecs]

    # True outcome collapse: every vector sits within raw cos >= ~0.96 around one single ending.
    if min(sims_to_mean) >= 0.98:
        return [list(range(len(vectors)))]

    # Mean-center vectors to remove shared topical anisotropy across dense embeddings
    # (e.g., gemini-embedding-001 sharing character/location baseline similarity ~0.85).
    residuals = [[u[d] - mean_vec[d] for d in range(dim)] for u in unit_vecs]
    residual_threshold = min(threshold, 0.55)

    clusters: list[list[int]] = []
    raw_centroids: list[list[float]] = []
    res_centroids: list[list[float]] = []
    for idx, (u_vec, r_vec) in enumerate(zip(unit_vecs, residuals)):
        placed = False
        for c_idx, (raw_c, res_c) in enumerate(zip(raw_centroids, res_centroids)):
            if _cosine_sim(u_vec, raw_c) >= 0.95 or _cosine_sim(r_vec, res_c) >= residual_threshold:
                clusters[c_idx].append(idx)
                n = len(clusters[c_idx])
                raw_centroids[c_idx] = [((raw_c[d] * (n - 1)) + u_vec[d]) / n for d in range(dim)]
                res_centroids[c_idx] = [((res_c[d] * (n - 1)) + r_vec[d]) / n for d in range(dim)]
                placed = True
                break
        if not placed:
            clusters.append([idx])
            raw_centroids.append(list(u_vec))
            res_centroids.append(list(r_vec))
    return clusters


def run_tension_probe(
    doc: FountainDocument,
    router: ModelRouter,
    *,
    num_sequences: int = 8,
    num_rollouts: int = 20,
    cluster_sim_threshold: float = 0.78,
    min_midscript_entropy_bits: float = 1.2,
) -> TensionCurveReport:
    """Sample outcome forecasts at cumulative sequence boundaries and measure ending entropy."""
    scenes = [s for s in doc.scenes if s.slugline is not None] or list(doc.scenes)
    if not scenes:
        return TensionCurveReport(passed=True)

    n_seq = max(1, min(num_sequences, len(scenes)))
    boundaries: list[int] = []
    for s_idx in range(1, n_seq + 1):
        end_idx = max(1, round((s_idx / n_seq) * len(scenes)))
        if not boundaries or boundaries[-1] != end_idx:
            boundaries.append(end_idx)

    # Boundaries strictly before the final two sequences test premature climax predictability.
    midscript_cutoff = max(1, len(boundaries) - 2) if len(boundaries) >= 4 else max(1, len(boundaries) - 1)

    _ROLLOUT_LENSES = (
        "Focus on the protagonist's next escalation or sacrifice.",
        "Focus on the antagonist's counter-move or trap.",
        "Focus on a hidden complication, betrayal, or reversal.",
        "Focus on the external institutional or public fallout.",
    )
    boundary_specs: list[tuple[int, str, str]] = []
    all_packets: list[PromptPacket] = []
    for seq_i, end_count in enumerate(boundaries, start=1):
        prefix_scenes = scenes[:end_count]
        prefix_text = "\n\n".join(serialize_scene(sc).strip() for sc in prefix_scenes)
        # Keep suffix compact while conditioning strictly on 1..end_count
        excerpt = prefix_text[-6000:]
        up_to_id = prefix_scenes[-1].scene_id
        boundary_specs.append((seq_i, up_to_id, excerpt))
        for r_idx in range(num_rollouts):
            lens = _ROLLOUT_LENSES[r_idx % len(_ROLLOUT_LENSES)]
            all_packets.append(
                PromptPacket(
                    stable_prefix=(
                        "TENSION PROBE: Given a screenplay prefix, predict one concise, concrete outcome "
                        "in 1-2 sentences without hedging."
                    ),
                    dynamic_suffix=f"Sequence Boundary {seq_i}/{len(boundaries)} (up to {up_to_id}):\n{lens}\n{excerpt}",
                    purpose="tension_forecast",
                    tier=ModelTier.FAST.value,
                    response_json=False,
                    temperature=1.0,
                    max_output_tokens=256,
                    thinking_budget=0,
                    metadata={"seq_num": seq_i, "up_to_scene_id": up_to_id, "rollout_idx": r_idx},
                )
            )

    logger.info(
        "[TensionProbe] Evaluating %d sequence boundaries x %d rollouts (%d total forecasts)...",
        len(boundary_specs),
        num_rollouts,
        len(all_packets),
    )
    all_resps = router.call_batch(all_packets)

    points: list[SequenceEntropyPoint] = []
    issues: list[dict[str, Any]] = []
    premature_seq: int | None = None

    for b_idx, (seq_i, up_to_id, _) in enumerate(boundary_specs):
        offset = b_idx * num_rollouts
        raw_forecasts = [r.text.strip() for r in all_resps[offset : offset + num_rollouts]]
        forecasts = [f for f in raw_forecasts if f]
        dropped = len(raw_forecasts) - len(forecasts)
        if dropped > 0:
            logger.warning(
                "[TensionProbe] Seq %d (%s): dropped %d empty forecast(s) before embedding.",
                seq_i,
                up_to_id,
                dropped,
            )

        if forecasts:
            embeddings = router.embed(forecasts)
            clusters = _cluster_embeddings(embeddings, threshold=cluster_sim_threshold)
            total = len(forecasts)
            entropy = 0.0
            max_share = 0.0
            for cl in clusters:
                p = len(cl) / total
                max_share = max(max_share, p)
                if p > 0:
                    entropy -= p * math.log2(p)
            norm_entropy = entropy / math.log2(max(2, total)) if total > 1 else 0.0
        else:
            clusters = []
            total = 0
            entropy = 0.0
            max_share = 0.0
            norm_entropy = 0.0

        logger.info(
            "[TensionProbe] Seq %d (%s): entropy=%.2f bits, clusters=%d",
            seq_i,
            up_to_id,
            entropy,
            len(clusters),
        )

        pt = SequenceEntropyPoint(
            sequence_num=seq_i,
            up_to_scene_id=up_to_id,
            num_rollouts=total,
            num_clusters=len(clusters),
            shannon_entropy_bits=entropy,
            normalized_entropy=norm_entropy,
            dominant_cluster_share=max_share,
        )
        points.append(pt)

        if seq_i <= midscript_cutoff and entropy < min_midscript_entropy_bits:
            if premature_seq is None:
                premature_seq = seq_i
            issues.append(
                {
                    "code": "PROBE_PREMATURE_TENSION_COLLAPSE",
                    "severity": "error",
                    "sequence_num": seq_i,
                    "up_to_scene_id": up_to_id,
                    "shannon_entropy_bits": round(entropy, 4),
                    "message": (
                        f"Forecast entropy collapsed to {entropy:.2f} bits at sequence {seq_i} "
                        f"({up_to_id}), below {min_midscript_entropy_bits:.2f} bits."
                    ),
                }
            )

    return TensionCurveReport(
        passed=(len(issues) == 0),
        boundary_points=points,
        premature_collapse_at_seq=premature_seq,
        issues=issues,
    )
