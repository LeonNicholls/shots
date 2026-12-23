"""Deterministic Screenplay Physics Linter (12pt Courier, Follows 2026 runtime, density, agency)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..fountain.ast_types import ActionBlock, DialogueBlock, FountainDocument
from ..fountain.paginator import PaginationReport, paginate_document
from ..state.kg_ops import CausalPlotDAG
from ..state.schemas import BudgetCharter

# Stephen Follows 2026 empirical pages-per-minute ratios across 2,520 produced films
FOLLOWS_2026_PPM: dict[str, float] = {
    "comedy": 1.15,
    "romcom": 1.15,
    "dark_comedy": 1.15,
    "thriller": 1.12,
    "horror": 1.12,
    "crime": 1.11,
    "drama": 1.08,
    "courtroom_drama": 1.10,
    "historical_drama": 1.05,
    "action": 1.05,
    "scifi": 1.08,
    "war": 0.95,
    "musical": 0.95,
}
DEFAULT_FOLLOWS_PPM = 1.10


def resolve_follows_ppm(genre: str) -> float:
    return FOLLOWS_2026_PPM.get(genre.strip().lower(), DEFAULT_FOLLOWS_PPM)


@dataclass
class PhysicsLintReport:
    passed: bool
    total_pages: int
    total_scenes: int
    total_eighths: int
    avg_scene_pages: float
    empirical_runtime_min: float
    naive_runtime_min: float
    follows_ppm_used: float
    dialogue_word_count: int
    dialogue_to_action_ratio: float
    top_speaker: str | None
    top_speaker_share: float
    dense_action_count: int
    flashback_count: int
    act2_active_choice_ratio: float | None
    issues: list[dict[str, Any]] = field(default_factory=list)
    episode_stats: list[dict[str, Any]] = field(default_factory=list)
    spoken_button_ratio: float = 0.0
    spoken_button_scenes: list[str] = field(default_factory=list)
    talky_scenes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out = {
            "passed": self.passed,
            "total_pages": self.total_pages,
            "total_scenes": self.total_scenes,
            "total_eighths": self.total_eighths,
            "avg_scene_pages": round(self.avg_scene_pages, 2),
            "empirical_runtime_min": round(self.empirical_runtime_min, 1),
            "naive_runtime_min": round(self.naive_runtime_min, 1),
            "follows_ppm_used": self.follows_ppm_used,
            "dialogue_word_count": self.dialogue_word_count,
            "dialogue_to_action_ratio": round(self.dialogue_to_action_ratio, 3),
            "spoken_button_ratio": round(self.spoken_button_ratio, 3),
            "spoken_button_scenes": list(self.spoken_button_scenes),
            "talky_scenes": list(self.talky_scenes),
            "top_speaker": self.top_speaker,
            "top_speaker_share": round(self.top_speaker_share, 3),
            "dense_action_count": self.dense_action_count,
            "flashback_count": self.flashback_count,
            "act2_active_choice_ratio": (
                round(self.act2_active_choice_ratio, 3)
                if self.act2_active_choice_ratio is not None
                else None
            ),
            "issues": list(self.issues),
        }
        if self.episode_stats:
            out["episode_stats"] = list(self.episode_stats)
        return out


def lint_screenplay_physics(
    doc: FountainDocument,
    pagination: PaginationReport | None = None,
    charter: BudgetCharter | None = None,
    plot_dag: CausalPlotDAG | None = None,
    beat_cards: list[Any] | None = None,
) -> PhysicsLintReport:
    """Run deterministic screenplay-physics checks over the Fountain AST."""
    pag = pagination or paginate_document(doc)
    ch = charter or BudgetCharter()
    issues: list[dict[str, Any]] = []

    slug_scenes = [s for s in doc.scenes if s.slugline is not None]
    total_scenes = len(slug_scenes) if slug_scenes else len(doc.scenes)
    total_pages = pag.total_pages
    ppm = resolve_follows_ppm(ch.genre)
    empirical_runtime = (total_pages / ppm) if total_pages else 0.0
    naive_runtime = float(total_pages)

    tol = 10 if ch.is_limited_series else 15
    floor = max(1, ch.target_pages_min - tol) if ch.is_limited_series else max(60, ch.target_pages_min - tol)
    if total_pages < ch.target_pages_min:
        severity = "error" if total_pages < floor else "warn"
        issues.append(
            {
                "code": "PHYS_PAGE_UNDER",
                "severity": severity,
                "message": f"Page count {total_pages} is below {ch.genre} target minimum {ch.target_pages_min}.",
            }
        )
    elif total_pages > ch.target_pages_max:
        severity = "error" if total_pages > ch.target_pages_max + tol else "warn"
        issues.append(
            {
                "code": "PHYS_PAGE_OVER",
                "severity": severity,
                "message": f"Page count {total_pages} exceeds {ch.genre} target maximum {ch.target_pages_max}.",
            }
        )

    avg_scene_pages = (pag.total_eighths / 8.0 / max(1, len(pag.scene_stats))) if pag.scene_stats else 0.0
    if pag.scene_stats and (avg_scene_pages < 0.75 or avg_scene_pages > 3.5):
        issues.append(
            {
                "code": "PHYS_AVG_SCENE_LEN",
                "severity": "warn",
                "message": f"Average scene length {avg_scene_pages:.2f} pages is outside the 1.5-2.5 pg pacing sweet spot.",
            }
        )

    for st in pag.scene_stats:
        if st.page_weight > 6.0:
            issues.append(
                {
                    "code": "PHYS_BLOATED_SCENE",
                    "severity": "warn",
                    "scene_id": st.scene_id,
                    "message": f"Scene {st.scene_id} runs {st.page_weight:.2f} pages (>6.0).",
                }
            )

    flashback_count = sum(1 for s in doc.scenes if s.slugline and s.slugline.is_flashback)
    if flashback_count > ch.max_flashbacks:
        issues.append(
            {
                "code": "PHYS_FLASHBACK_CAP",
                "severity": "error",
                "message": f"Flashback scene count {flashback_count} exceeds Stephen Follows cap of {ch.max_flashbacks}.",
            }
        )

    act2_ratio: float | None = None
    if plot_dag and plot_dag.nodes:
        act2_lo, act2_hi = ch.act2_sequence_range()
        act2_nodes = [n for n in plot_dag.nodes.values() if act2_lo <= n.sequence_num <= act2_hi]
        if act2_nodes:
            active = sum(1 for n in act2_nodes if n.protagonist_active_choice)
            act2_ratio = active / len(act2_nodes)
            if act2_ratio < 0.60:
                issues.append(
                    {
                        "code": "PHYS_ACT2_AGENCY",
                        "severity": "error",
                        "message": f"Act II protagonist active-choice ratio {act2_ratio:.0%} is below 60% (guideline ~70%).",
                    }
                )

    episode_stats: list[dict[str, Any]] = []
    if ch.is_limited_series and pag.scene_stats:
        from ..fountain.parser import map_scenes_to_episodes

        ep_min = float(ch.episode_pages_min or 10)
        ep_max = float(ch.episode_pages_max or 12)
        ch_per_ep = max(1, int(ch.chapters_per_episode or 5))
        st_by_sid = {st.scene_id: st for st in pag.scene_stats}
        mapped = map_scenes_to_episodes(doc, beat_cards=beat_cards, chapters_per_episode=ch_per_ep)
        ep_buckets: dict[int, list[tuple[str, Any]]] = {}
        for idx, (ep_num, ch_key, sc, _card) in enumerate(mapped):
            st = st_by_sid.get(sc.scene_id) or (pag.scene_stats[idx] if idx < len(pag.scene_stats) else None)
            if st is not None:
                ep_buckets.setdefault(ep_num, []).append((ch_key, st))

        for ep_num in sorted(ep_buckets.keys()):
            items = ep_buckets[ep_num]
            sts = [st for _, st in items]
            ch_groups: dict[str, list[Any]] = {}
            for ch_key, st in items:
                ch_groups.setdefault(ch_key, []).append(st)
            ep_pages = sum(st.page_weight for st in sts)
            ep_runtime = ep_pages / ppm if ppm > 0 else ep_pages
            episode_stats.append(
                {
                    "episode_num": ep_num,
                    "chapter_count": len(ch_groups),
                    "pages": round(ep_pages, 2),
                    "empirical_runtime_min": round(ep_runtime, 1),
                    "clears_youtube_midroll_8min": ep_runtime >= 8.0,
                }
            )
            if (ep_runtime < 8.0 and ep_pages < (ep_min - 2.0)) or ep_pages > (ep_max + 3.0):
                issues.append(
                    {
                        "code": "PHYS_EPISODE_PAGE_RANGE",
                        "severity": "error",
                        "episode_num": ep_num,
                        "message": (
                            f"Episode {ep_num} ({ep_pages:.2f} pages, ~{ep_runtime:.1f} min) falls outside "
                            f"target {ep_min:.0f}-{ep_max:.0f} pages / >=8 min mid-roll floor."
                        ),
                    }
                )
            elif ep_pages < (ep_min - 1.5) or ep_pages > (ep_max + 2.0):
                issues.append(
                    {
                        "code": "PHYS_EPISODE_PAGE_RANGE",
                        "severity": "warn",
                        "episode_num": ep_num,
                        "message": (
                            f"Episode {ep_num} ({ep_pages:.2f} pages, ~{ep_runtime:.1f} min) sits outside "
                            f"ideal {ep_min:.0f}-{ep_max:.0f} page band."
                        ),
                    }
                )
            for ch_key, ch_sts in ch_groups.items():
                ch_pages = sum(st.page_weight for st in ch_sts)
                if ch_pages < 1.0 or ch_pages > 3.25:
                    issues.append(
                        {
                            "code": "PHYS_CHAPTER_LENGTH",
                            "severity": "warn",
                            "scene_id": ch_key or ch_sts[0].scene_id,
                            "episode_num": ep_num,
                            "message": f"Chapter {ch_key or ch_sts[0].scene_id} runs {ch_pages:.2f} pages (target ~2.0 pages / 2 min).",
                        }
                    )

    if pag.dense_action_count > 0:
        issues.append(
            {
                "code": "PHYS_DENSE_ACTION",
                "severity": "warn",
                "message": f"{pag.dense_action_count} action paragraph(s) exceed 4 Courier lines.",
            }
        )

    total_d_words = pag.total_dialogue_words
    top_speaker: str | None = None
    top_share = 0.0
    if pag.character_word_shares and total_d_words > 0:
        top_speaker, top_words = next(iter(pag.character_word_shares.items()))
        top_share = top_words / total_d_words

    d_to_a = pag.total_dialogue_lines / max(1, pag.total_action_lines)

    spoken_button_scenes: list[str] = []
    talky_scenes: list[str] = []
    scenes_with_content = 0
    for idx, sc in enumerate(doc.scenes, start=1):
        sid = sc.scene_id or f"S{idx:03d}"
        non_trans = [
            el for el in sc.elements
            if (isinstance(el, DialogueBlock) and el.spoken_text.strip())
            or (isinstance(el, ActionBlock) and el.text.strip())
        ]
        if non_trans:
            scenes_with_content += 1
            if isinstance(non_trans[-1], DialogueBlock):
                spoken_button_scenes.append(sid)
        sc_d_lines = sum(
            max(1, len([ln for ln in el.lines if not ln.is_parenthetical and ln.text.strip()]))
            for el in sc.elements
            if isinstance(el, DialogueBlock) and el.spoken_text.strip()
        )
        sc_a_lines = sum(
            max(1, len([ln for ln in el.text.splitlines() if ln.strip()]))
            for el in sc.elements
            if isinstance(el, ActionBlock) and el.text.strip()
        )
        if sc_d_lines >= 8 and (sc_d_lines / max(1, sc_a_lines)) > 1.80:
            talky_scenes.append(sid)

    spoken_btn_ratio = (len(spoken_button_scenes) / scenes_with_content) if scenes_with_content else 0.0
    d_to_a_limit = 1.55 if ch.is_limited_series else 1.75
    if pag.total_dialogue_lines >= 20 and d_to_a > d_to_a_limit:
        issues.append(
            {
                "code": "PHYS_TALKY_SCRIPT",
                "severity": "warn",
                "message": (
                    f"dialogue_to_action_ratio={d_to_a:.2f} exceeds visual target <= {d_to_a_limit:.2f}; "
                    "run `shoot-silence` to convert explanatory dialogue into visual/prop beats."
                ),
            }
        )
    if scenes_with_content >= 3 and spoken_btn_ratio > 0.65:
        issues.append(
            {
                "code": "PHYS_SPOKEN_BUTTON_HEAVY",
                "severity": "warn",
                "message": (
                    f"{len(spoken_button_scenes)}/{scenes_with_content} scenes ({spoken_btn_ratio:.0%}) end on spoken "
                    "dialogue buttons; target <= 50% with silent visual/prop/sound buttons."
                ),
            }
        )

    passed = not any(item["severity"] == "error" for item in issues)

    return PhysicsLintReport(
        passed=passed,
        total_pages=total_pages,
        total_scenes=total_scenes,
        total_eighths=pag.total_eighths,
        avg_scene_pages=avg_scene_pages,
        empirical_runtime_min=empirical_runtime,
        naive_runtime_min=naive_runtime,
        follows_ppm_used=ppm,
        dialogue_word_count=total_d_words,
        dialogue_to_action_ratio=d_to_a,
        top_speaker=top_speaker,
        top_speaker_share=top_share,
        dense_action_count=pag.dense_action_count,
        flashback_count=flashback_count,
        act2_active_choice_ratio=act2_ratio,
        issues=issues,
        episode_stats=episode_stats,
        spoken_button_ratio=spoken_btn_ratio,
        spoken_button_scenes=spoken_button_scenes,
        talky_scenes=talky_scenes,
    )
