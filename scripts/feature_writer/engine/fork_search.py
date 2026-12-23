"""S2 Explicit Diversity Sampling + Negative Early Exit Fork Search."""

from __future__ import annotations

import json
import logging
import math
from typing import Any

from ..runtime.router import ModelRouter, ModelTier, PromptPacket
from .schemas import ForkCandidate

logger = logging.getLogger("feature_writer.fork_search")

AUTHORIAL_PRIORS = (
    "ironic_tragedian",
    "moral_realist",
    "thriller_clockmaker",
    "character_psychologist",
    "subversive_satirist",
)


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class ForkSearchEngine:
    """Runs S2 diversity-conditioned rollouts with negative early exit at major story forks."""

    def __init__(self, router: ModelRouter) -> None:
        self.router = router

    def explore_fork(
        self,
        fork_name: str,
        stable_prefix: str,
        fork_context: str,
        *,
        num_rollouts: int = 5,
        top_k: int = 3,
        similarity_penalty: float = 0.65,
    ) -> dict[str, Any]:
        rollout_packets: list[PromptPacket] = []
        rollout_priors: list[str] = []
        for idx in range(num_rollouts):
            prior = AUTHORIAL_PRIORS[idx % len(AUTHORIAL_PRIORS)]
            rollout_priors.append(prior)
            rollout_packets.append(
                PromptPacket(
                    stable_prefix=stable_prefix,
                    dynamic_suffix=(
                        f"Creative Fork: {fork_name}\n"
                        f"Authorial Prior: {prior}\n"
                        f"Context:\n{fork_context}\n\n"
                        "Return JSON: {candidate_id, authorial_prior, title, logline, twist_mechanism, quality_score (float 0.0-1.0)}."
                    ),
                    purpose="fork_rollout",
                    tier=ModelTier.FRONTIER.value,
                    response_json=True,
                    temperature=0.95,
                    metadata={"fork_name": fork_name, "prior": prior, "rollout_idx": idx},
                )
            )

        logger.info("[ForkSearch '%s'] Generating %d diversity rollouts...", fork_name, num_rollouts)
        rollout_resps = self.router.call_batch(rollout_packets)
        candidates: list[ForkCandidate] = []
        for idx, (prior, resp) in enumerate(zip(rollout_priors, rollout_resps)):
            raw_j = resp.raw_json
            if isinstance(raw_j, dict):
                data = dict(raw_j)
            elif isinstance(raw_j, list) and raw_j and isinstance(raw_j[0], dict):
                data = dict(raw_j[0])
            else:
                data = {}
            data.setdefault("candidate_id", f"{fork_name}_{idx}")
            data.setdefault("authorial_prior", prior)
            candidates.append(ForkCandidate.from_dict(data))

        logger.info("[ForkSearch '%s'] Screening %d candidate(s) for cliché/predictability...", fork_name, len(candidates))

        # Negative early exit check via native Decision model or batched Tier.FAST fallback
        if self.router.supports_native_decision(ModelTier.DECISION.value):
            for cand in candidates:
                dec = self.router.decide(
                    state={
                        "fork_name": fork_name,
                        "authorial_prior": cand.authorial_prior,
                        "title": cand.title,
                        "logline": cand.logline,
                        "twist_mechanism": cand.twist_mechanism,
                    },
                    questions={
                        "predictable": {
                            "type": "noul",
                            "instructions": (
                                "Is this story fork candidate predictable, cliché, or didactically moralizing?"
                            ),
                            "criteria": {
                                "false": "Original, surprising, morally complex story turn",
                                "true": "Predictable, cliché, or didactically moralizing story turn",
                            },
                        }
                    },
                    purpose="fork_predictability",
                    tier=ModelTier.DECISION.value,
                )
                prob = float((dec.answers.get("predictable") or {}).get("noul", 0.0))
                if prob >= 0.5:
                    cand.predictable_rejected = True
                    cand.rejection_reason = f"Pruned by System One decision gate (p_predictable={prob:.3f})"
        elif candidates:
            gate_packets = [
                PromptPacket(
                    stable_prefix="Screenplay cliche & predictability detector.",
                    dynamic_suffix=(
                        f"Candidate ({cand.authorial_prior}): {cand.title} — {cand.logline} "
                        f"[mechanism={cand.twist_mechanism}]\n"
                        "Return JSON: {predictable: bool, reason: str}."
                    ),
                    purpose="fork_predictability",
                    tier=ModelTier.FAST.value,
                    response_json=True,
                    temperature=0.0,
                    metadata={"candidate_id": cand.candidate_id},
                )
                for cand in candidates
            ]
            gate_resps = self.router.call_batch(gate_packets)
            for cand, gate in zip(candidates, gate_resps):
                gate_json = gate.raw_json if isinstance(gate.raw_json, dict) else {}
                if bool(gate_json.get("predictable", False)):
                    cand.predictable_rejected = True
                    cand.rejection_reason = str(gate_json.get("reason") or "Pruned by negative early exit")

        survivors = [c for c in candidates if not c.predictable_rejected]
        pruned = [c for c in candidates if c.predictable_rejected]
        logger.info(
            "[ForkSearch '%s'] Pruning done: %d survived, %d pruned; embedding & selecting top %d...",
            fork_name,
            len(survivors),
            len(pruned),
            top_k,
        )
        if not survivors and candidates:
            survivors = [max(candidates, key=lambda c: c.quality_score)]

        texts = [f"{c.title} {c.logline} {c.twist_mechanism}" for c in survivors]
        embeddings = self.router.embed(texts) if survivors else []

        selected_indices: list[int] = []
        remaining = list(range(len(survivors)))
        while remaining and len(selected_indices) < top_k:
            best_idx = None
            best_utility = -1e9
            for idx in remaining:
                cand = survivors[idx]
                max_sim = 0.0
                if selected_indices and embeddings:
                    max_sim = max(_cosine_similarity(embeddings[idx], embeddings[s]) for s in selected_indices)
                utility = cand.quality_score - similarity_penalty * max_sim
                if utility > best_utility:
                    best_utility = utility
                    best_idx = idx
            assert best_idx is not None
            selected_indices.append(best_idx)
            remaining.remove(best_idx)

        selected = [survivors[i] for i in selected_indices]
        return {
            "fork_name": fork_name,
            "selected": [c.to_dict() for c in selected],
            "pruned": [c.to_dict() for c in pruned],
            "all_candidates": [c.to_dict() for c in candidates],
        }
