"""Consistency tests ensuring structure.rules, vertical_format, and capability_profile agree across all 27 genres."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

_GENRES_DIR = Path(__file__).resolve().parent / "genres"


class TestGenreConsistency(unittest.TestCase):
    def test_all_genres_rules_match_capability_profile(self):
        genre_paths = sorted(_GENRES_DIR.glob("*/genre.json"))
        self.assertEqual(len(genre_paths), 27)

        for path in genre_paths:
            with open(path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            gid = cfg["genre_id"]
            cp = cfg.get("capability_profile") or {}
            cast = cp.get("cast_constraints") or {}
            sets = cp.get("set_and_lighting_constraints") or {}

            min_cast = cast.get("min_on_camera")
            max_cast = cast.get("max_on_camera")
            if min_cast is not None and max_cast is not None:
                self.assertLessEqual(min_cast, max_cast, f"{gid}: min_on_camera > max_on_camera")

            min_sets = sets.get("min_sets")
            max_sets = sets.get("max_sets")
            per_part = sets.get("min_sets_per_part")
            if min_sets is not None and max_sets is not None:
                self.assertLessEqual(min_sets, max_sets, f"{gid}: min_sets > max_sets")
            if per_part is not None and max_sets is not None:
                self.assertLessEqual(per_part, max_sets, f"{gid}: min_sets_per_part > max_sets")

            raw_rules = (cfg.get("structure") or {}).get("rules") or cfg.get("rules") or []
            if isinstance(raw_rules, dict):
                rules_list = [f"{k}: {v}" for k, v in raw_rules.items()]
            else:
                rules_list = [str(r) for r in raw_rules]
            rules_text = "\n".join(rules_list)

            if "ZERO on-camera" in rules_text:
                self.assertEqual(min_cast, 0, f"{gid}: ZERO on-camera rule requires min_on_camera == 0")
                self.assertEqual(max_cast, 0, f"{gid}: ZERO on-camera rule requires max_on_camera == 0")
                self.assertFalse(cast.get("all_on_camera_speak_per_part", False), f"{gid}: ZERO on-camera cannot require all_on_camera_speak_per_part")

            if re.search(r"Exactly ONE on-(?:camera|screen)", rules_text):
                self.assertEqual(min_cast, 1, f"{gid}: solo cast rule requires min_on_camera == 1")
                self.assertEqual(max_cast, 1, f"{gid}: solo cast rule requires max_on_camera == 1")

            if "Exactly TWO on-camera" in rules_text:
                self.assertEqual(min_cast, 2, f"{gid}: two-hander rule requires min_on_camera == 2")
                self.assertGreaterEqual(max_cast, 2, f"{gid}: two-hander rule requires max_on_camera >= 2")

            if re.search(r"(?:Exactly ONE (?:frame )?set|Single location only)", rules_text) and "Single set" not in rules_text or re.search(r"(?:Exactly ONE (?:frame )?set|Single location only)", rules_text):
                self.assertIsNotNone(max_sets, f"{gid}: single-set rule requires max_sets")
                self.assertLessEqual(max_sets, 1, f"{gid}: single-set rule conflicts with max_sets={max_sets}")
                self.assertLessEqual(per_part or 1, 1, f"{gid}: single-set rule conflicts with min_sets_per_part={per_part}")

            if re.search(r"(?:2–4\)|2–3 biomes|FRESH set|Multi-set intercutting)", rules_text):
                self.assertIsNotNone(max_sets, f"{gid}: multi-set rule requires max_sets >= 2")
                self.assertGreaterEqual(max_sets, 2, f"{gid}: multi-set rule conflicts with max_sets={max_sets}")
                self.assertFalse(sets.get("single_room_lock", False), f"{gid}: multi-set rule conflicts with single_room_lock=True")

    def test_heist_reconstruction_aligned_for_two_hander_multiset(self):
        with open(_GENRES_DIR / "heist_reconstruction" / "genre.json", "r", encoding="utf-8") as f:
            cfg = json.load(f)
        cp = cfg["capability_profile"]
        self.assertGreaterEqual(cp["cast_constraints"]["min_on_camera"], 2)
        self.assertGreaterEqual(cp["set_and_lighting_constraints"]["min_sets"], 2)
        forbidden = [s.lower() for s in (cfg.get("vertical_format") or {}).get("forbidden_shots") or []]
        self.assertNotIn("the listener", forbidden)


if __name__ == "__main__":
    unittest.main()
