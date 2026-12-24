"""Offline unit tests for catalog_index.py and enriched asset_catalog.json."""

import os
import sys
import unittest

_GEN_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _GEN_DIR not in sys.path:
    sys.path.insert(0, _GEN_DIR)

from catalog_index import CatalogIndex, DEFAULT_CATALOG_PATH  # noqa: E402


class TestCatalogIndex(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.idx = CatalogIndex.from_file(DEFAULT_CATALOG_PATH)

    def test_enriched_catalog_loaded_all_entries(self) -> None:
        self.assertEqual(len(self.idx.assets), 312)
        for asset in self.idx.assets:
            self.assertTrue(asset.front_axis)
            self.assertEqual(len(asset.dimensions_m), 3)
            self.assertIsInstance(asset.bottom_z_offset, float)
            self.assertIsInstance(asset.top_surface_z, float)

    def test_shortlist_relevance_and_category_balance(self) -> None:
        spec = {
            "set_id": "executive_office",
            "slug": "INT. EXECUTIVE OFFICE - DAY",
            "description": "Luxury office with mahogany desk, leather chair, sofa, coffee table, lamp, monitor.",
            "zones": [{"id": "exec_at_desk_zone", "posture": "seated"}],
            "hero_props": [{"id": "briefcase", "name": "briefcase"}],
        }
        shortlist = self.idx.shortlist_for_spec(spec, max_items=55)
        self.assertGreater(len(shortlist), 20)
        self.assertLessEqual(len(shortlist), 55)
        cats = {a.category for a in shortlist}
        self.assertTrue({"seating", "table", "lighting"}.issubset(cats))
        prompt_table = self.idx.format_shortlist_for_prompt(shortlist)
        self.assertIn("executive_desk.glb", prompt_table)

    def test_resolve_asset_exact_stem_fuzzy_and_proxy(self) -> None:
        a1, m1 = self.idx.resolve_asset("executive_desk.glb")
        self.assertIsNotNone(a1)
        self.assertEqual(m1, "exact")

        a2, m2 = self.idx.resolve_asset("executive_desk")
        self.assertIsNotNone(a2)
        self.assertEqual(m2, "stem_match")

        a3, m3 = self.idx.resolve_asset("executve_desk.glb")
        self.assertIsNotNone(a3)
        self.assertEqual(m3, "fuzzy_match")

        a4, m4 = self.idx.resolve_asset("nonexistent_victorian_tea_trolley_999.glb")
        self.assertIsNone(a4)
        self.assertEqual(m4, "primitive_proxy")

        a5, m5 = self.idx.resolve_asset(None)
        self.assertIsNone(a5)
        self.assertEqual(m5, "primitive_proxy")

    def test_label_auto_match_for_furniture(self) -> None:
        chair, mode_c = self.idx.resolve_asset(None, label="Dining chair, south side of table", role="furniture")
        self.assertIsNotNone(chair)
        self.assertEqual(mode_c, "label_match")
        self.assertEqual(chair.filename, "dark_wood_chair.glb")
        self.assertEqual(chair.front_axis, "-Y")

        table, mode_t = self.idx.resolve_asset(None, label="Penthouse dining table, dark lacquered wood", role="furniture")
        self.assertIsNotNone(table)
        self.assertEqual(mode_t, "label_match")
        self.assertEqual(table.filename, "ikea_table.glb")

        # Non-furniture props still stay primitive_proxy when asset_id is None
        prop, mode_p = self.idx.resolve_asset(None, label="Silver soup tureen", role="dynamic_prop")
        self.assertIsNone(prop)
        self.assertEqual(mode_p, "primitive_proxy")

    def test_curated_exclusion_and_remapping(self) -> None:
        spec = {
            "set_id": "curated_test",
            "description": "Luxury suite with sofa, coffee table, bed, TV, dining table.",
            "zones": [],
        }
        shortlist_names = {a.filename for a in self.idx.shortlist_for_spec(spec, max_items=55)}
        for banned in ("ikea_sofa.glb", "white_dining_table.glb", "dark_coffee_table.glb", "bed_pillow.glb", "retro_tv.glb"):
            self.assertNotIn(banned, shortlist_names)

        sofa, m_sofa = self.idx.resolve_asset("ikea_sofa.glb", label="Emerald salon sofa", role="furniture")
        self.assertIsNotNone(sofa)
        self.assertEqual(m_sofa, "curated_remap")
        self.assertEqual(sofa.filename, "white_couch.glb")

        cred, m_cred = self.idx.resolve_asset("dark_wood_desk.glb", label="Built-in wet bar credenza sideboard", role="furniture")
        self.assertIsNotNone(cred)
        self.assertEqual(m_cred, "curated_remap")
        self.assertEqual(cred.filename, "white_dresser2.glb")

    def test_noun_first_matching_practical_wall_roles_and_restaurant_table_hygiene(self) -> None:
        # "Wood side table between armchairs" must match wood_side_table.glb, NOT leather_armchair.glb
        side_t, m_st = self.idx.resolve_asset(None, label="Wood side table between armchairs", role="furniture")
        self.assertIsNotNone(side_t)
        self.assertEqual(m_st, "label_match")
        self.assertEqual(side_t.filename, "wood_side_table.glb")

        # Practical lights & wall fixtures auto-match catalog GLBs
        tl, m_tl = self.idx.resolve_asset(None, label="Small brass table lamp on dining table", role="practical_light")
        self.assertIsNotNone(tl)
        self.assertEqual(tl.filename, "table_lamp.glb")
        sl, m_sl = self.idx.resolve_asset(None, label="Standing lamp near balcony windows", role="practical_light")
        self.assertIsNotNone(sl)
        self.assertEqual(sl.filename, "standing_lamp.glb")
        cs, m_cs = self.idx.resolve_asset(None, label="Ornate copper candlestick on dining table", role="practical_light")
        self.assertIsNotNone(cs)
        self.assertEqual(cs.filename, "candlestick.glb")
        mir, m_mir = self.idx.resolve_asset(None, label="Gilt-framed wall mirror at entry foyer", role="wall_fixture")
        self.assertIsNotNone(mir)
        self.assertEqual(mir.filename, "mirror.glb")

        # restaurant_table.glb / restaurant_table2.glb are ALWAYS excluded from shortlists and remapped (bundled miniature chairs)
        salon_spec = {"set_id": "penthouse_salon", "description": "Luxury salon with supper table", "zones": []}
        salon_shortlist = {a.filename for a in self.idx.shortlist_for_spec(salon_spec, max_items=55)}
        self.assertNotIn("restaurant_table.glb", salon_shortlist)
        self.assertNotIn("restaurant_table2.glb", salon_shortlist)
        diner_spec = {"set_id": "diner_check", "description": "Classic diner with booths and tables", "zones": []}
        diner_shortlist = {a.filename for a in self.idx.shortlist_for_spec(diner_spec, max_items=55)}
        self.assertNotIn("restaurant_table.glb", diner_shortlist)
        self.assertNotIn("restaurant_table2.glb", diner_shortlist)

        for bundled in ("restaurant_table.glb", "restaurant_table2.glb"):
            for allow_flag in (False, True):
                tbl, m_tbl = self.idx.resolve_asset(bundled, label="Dining table", role="furniture", allow_restaurant_table=allow_flag)
                self.assertIsNotNone(tbl)
                self.assertEqual(m_tbl, "curated_remap")
                self.assertEqual(tbl.filename, "ikea_table.glb")

        # Restaurant rooms still permit restaurant_table3.glb (booth table)
        diner_tbl, m_diner = self.idx.resolve_asset("restaurant_table3.glb", label="Diner booth table", role="furniture", allow_restaurant_table=True)
        self.assertIsNotNone(diner_tbl)
        self.assertEqual(m_diner, "exact")
        self.assertEqual(diner_tbl.filename, "restaurant_table3.glb")

    def test_hallucinated_furniture_asset_falls_back_to_label_match(self) -> None:
        tbl, mode = self.idx.resolve_asset(
            "large_dining_table.glb",
            label="Dining table with white linen",
            role="furniture",
        )
        self.assertIsNotNone(tbl)
        self.assertEqual(mode, "label_match")
        self.assertEqual(tbl.filename, "ikea_table.glb")

        # Without label/role, unknown asset still stays primitive_proxy
        miss, mode_miss = self.idx.resolve_asset("nonexistent_victorian_tea_trolley_999.glb")
        self.assertIsNone(miss)
        self.assertEqual(mode_miss, "primitive_proxy")

    def test_desk_lamp_with_furniture_role_does_not_match_executive_desk(self) -> None:
        lamp, mode = self.idx.resolve_asset(None, label="Brass Dome Desk Lamp", role="furniture")
        self.assertIsNotNone(lamp)
        self.assertEqual(mode, "label_match")
        self.assertNotEqual(lamp.filename, "executive_desk.glb")
        self.assertIn(lamp.filename, ("table_lamp.glb", "black_desk_lamp.glb", "lamp.glb"))

    def test_bookcase_remapped_to_dresser_when_labeled_credenza(self) -> None:
        cred, mode = self.idx.resolve_asset(
            "book_case.glb",
            label="Built-in East Credenza",
            role="furniture",
        )
        self.assertIsNotNone(cred)
        self.assertEqual(mode, "curated_remap")
        self.assertEqual(cred.filename, "white_dresser2.glb")

        # Actual bookcase keeps book_case.glb
        bk, mode_bk = self.idx.resolve_asset(
            "book_case.glb",
            label="Tall Walnut Bookcase",
            role="furniture",
        )
        self.assertIsNotNone(bk)
        self.assertEqual(mode_bk, "exact")
        self.assertEqual(bk.filename, "book_case.glb")

    def test_wood_side_table_remapped_to_oak_table_when_labeled_dining_supper(self) -> None:
        tbl, mode = self.idx.resolve_asset(
            "wood_side_table.glb",
            label="Formal Supper Dining Table",
            role="furniture",
        )
        self.assertIsNotNone(tbl)
        self.assertEqual(mode, "curated_remap")
        self.assertEqual(tbl.filename, "ikea_table.glb")

        # True side table keeps wood_side_table.glb
        side_t, mode_s = self.idx.resolve_asset(
            "wood_side_table.glb",
            label="Hearth Side Table",
            role="furniture",
        )
        self.assertIsNotNone(side_t)
        self.assertEqual(mode_s, "exact")
        self.assertEqual(side_t.filename, "wood_side_table.glb")

    def test_dark_wood_desk_remapped_to_ikea_table_when_labeled_dining_supper(self) -> None:
        tbl, mode = self.idx.resolve_asset(
            "dark_wood_desk.glb",
            label="Oval Dark Wood Supper Table",
            role="furniture",
        )
        self.assertIsNotNone(tbl)
        self.assertEqual(mode, "curated_remap")
        self.assertEqual(tbl.filename, "ikea_table.glb")

        desk, mode_d = self.idx.resolve_asset(
            "dark_wood_desk.glb",
            label="Executive Study Desk",
            role="furniture",
        )
        self.assertIsNotNone(desk)
        self.assertEqual(mode_d, "exact")
        self.assertEqual(desk.filename, "dark_wood_desk.glb")

    def test_word_boundary_matching_and_broadened_prop_wall_roles(self) -> None:
        # "Bedroom" must never match "bed.glb"
        hw, hw_mode = self.idx.resolve_asset(None, label="Bedroom Half-Wall", role="furniture")
        self.assertIsNone(hw)
        self.assertEqual(hw_mode, "primitive_proxy")

        expected = [
            ("evidence_bag", "hero_prop", "evidence_bag.glb"),
            ("water_cup", "hero_prop", "glass_cup.glb"),
            ("cash_register", "hero_prop", "cash_register.glb"),
            ("Case File Dossier", "dynamic_prop", "document_file_folder.glb"),
            ("cctv_camera", "wall_fixture", "cctv.glb"),
            ("Vitals Telemetry Monitor", "wall_fixture", "desktop_monitor.glb"),
            ("Green Banker Lamp", "wall_fixture", "table_lamp.glb"),
            ("Office Telephone", "wall_fixture", "office_phone2.glb"),
            ("Refrigerator", "furniture", "fridge.glb"),
            ("waste_bin", "furniture", "waste_bin.glb"),
            ("Ceiling Fluorescent Panel 1", "practical_light", "ceiling_fluorescent_tubes.glb"),
        ]
        for label, role, expected_fn in expected:
            asset, mode = self.idx.resolve_asset(None, label=label, role=role)
            self.assertIsNotNone(asset, f"Expected catalog match for {(label, role)}")
            self.assertEqual(mode, "label_match")
            self.assertEqual(asset.filename, expected_fn, f"Mismatch for {(label, role)}")

    def test_decor_wall_art_plant_and_staple_shortlist(self) -> None:
        decor_cases = [
            ("Framed Law Diploma", "wall_fixture", "diploma_frame.glb"),
            ("Framed Landscape Painting", "wall_fixture", "picture_frame.glb"),
            ("Potted Ficus Plant", "furniture", "pot_plant1.glb"),
            ("Leather Bound Book Stack", "hero_prop", "book_stack.glb"),
            ("Whiskey Decanter Set", "hero_prop", "whiskey_decanter.glb"),
            ("Espresso Coffee Machine", "hero_prop", "coffee_machine.glb"),
            ("Venetian Window Blinds", "wall_fixture", "window_blinds.glb"),
            ("Wall Clock", "wall_fixture", "black_clock.glb"),
        ]
        for label, role, expected_fn in decor_cases:
            asset, mode = self.idx.resolve_asset(None, label=label, role=role)
            self.assertIsNotNone(asset, f"Expected decor match for {(label, role)}")
            self.assertEqual(mode, "label_match")
            self.assertEqual(asset.filename, expected_fn)

        sl = {a.filename for a in self.idx.shortlist_for_spec({"set_id": "basic", "description": "Simple room"}, max_items=55)}
        for staple in ("picture_frame.glb", "diploma_frame.glb", "pot_plant1.glb", "book_stack.glb", "window_blinds.glb", "black_clock.glb"):
            self.assertIn(staple, sl)
        self.assertNotIn("restaurant_table3.glb", sl)

        ct, ct_mode = self.idx.resolve_asset(
            "restaurant_table3.glb",
            label="Coffee Table",
            role="furniture",
            allow_restaurant_table=False,
        )
        self.assertIsNotNone(ct)
        self.assertEqual(ct_mode, "curated_remap")
        self.assertEqual(ct.filename, "coffee_table.glb")

    def test_sofa_never_keeps_single_seat_armchair_asset(self) -> None:
        sofa, mode = self.idx.resolve_asset(
            "leather_armchair.glb",
            label="sofa Modern Neutral Sofa",
            role="furniture",
        )
        self.assertIsNotNone(sofa)
        self.assertEqual(mode, "curated_remap")
        self.assertEqual(sofa.filename, "white_couch.glb")

        navy_sofa, n_mode = self.idx.resolve_asset(
            "armchair.glb",
            label="south_sofa Deep Blue Fabric Lounge",
            role="furniture",
        )
        self.assertIsNotNone(navy_sofa)
        self.assertEqual(n_mode, "curated_remap")
        self.assertEqual(navy_sofa.filename, "blue_sofa.glb")

        chair, c_mode = self.idx.resolve_asset(
            "leather_armchair.glb",
            label="Leather Armchair",
            role="furniture",
        )
        self.assertIsNotNone(chair)
        self.assertEqual(c_mode, "exact")
        self.assertEqual(chair.filename, "leather_armchair.glb")

    def test_recategorized_tables_lights_and_luxury_salon_shortlist(self) -> None:
        table_names = {a.filename for a in self.idx.assets if a.category == "table"}
        for misplaced in (
            "black_desk_lamp.glb",
            "wood_desk_lamp.glb",
            "table_spoon.glb",
            "carafe.glb",
            "desk_clock.glb",
            "metal_ruler.glb",
            "paperweight.glb",
            "office_phone.glb",
        ):
            self.assertNotIn(misplaced, table_names)
        chandelier = self.idx.get("chandelier.glb")
        self.assertIsNotNone(chandelier)
        self.assertEqual(chandelier.category, "lighting")

        wd_remap, wd_mode = self.idx.resolve_asset(
            "white_desk.glb",
            label="Anniversary Supper Table",
            role="furniture",
        )
        self.assertIsNotNone(wd_remap)
        self.assertEqual(wd_mode, "curated_remap")
        self.assertEqual(wd_remap.filename, "ikea_table.glb")

        ch_match, ch_mode = self.idx.resolve_asset(
            None,
            label="chandelier_main",
            role="practical_light",
        )
        self.assertIsNotNone(ch_match)
        self.assertEqual(ch_mode, "label_match")
        self.assertEqual(ch_match.filename, "chandelier.glb")

        salon_spec = {
            "set_id": "penthouse_suite_1010_anniversary_salon",
            "slug": "INT. PENTHOUSE SUITE - NIGHT",
            "description": "Luxury penthouse dining salon with formal supper table and brass chandelier.",
            "zones": [{"id": "supper_table_zone", "posture": "seated"}],
        }
        shortlist_names = {a.filename for a in self.idx.shortlist_for_spec(salon_spec, max_items=55)}
        self.assertIn("wooden_table.glb", shortlist_names)
        self.assertIn("chandelier.glb", shortlist_names)

    def test_on_surface_blocks_floor_furniture_and_routes_mislabeled_props(self) -> None:
        cases = [
            ("Desk Phone", "office_phone2.glb"),
            ("Desk Clock", "desk_clock.glb"),
            ("Desk Book Stack", "book_stack.glb"),
            ("Coffee Table Books", "book_stack.glb"),
        ]
        for label, expected_fn in cases:
            asset, mode = self.idx.resolve_asset(None, label=label, role="furniture", on_surface=True)
            self.assertIsNotNone(asset, f"Expected prop match for on_surface '{label}'")
            self.assertEqual(mode, "label_match")
            self.assertEqual(asset.filename, expected_fn)

        # Explicit floor-furniture asset_id on a surface must be rejected / rerouted
        phone_a, phone_m = self.idx.resolve_asset("executive_desk.glb", label="Desk Phone", role="furniture", on_surface=True)
        self.assertIsNotNone(phone_a)
        self.assertEqual(phone_m, "label_match")
        self.assertEqual(phone_a.filename, "office_phone2.glb")

        unk_a, unk_m = self.idx.resolve_asset("coffee_table.glb", label="Mystery Brass Sculpture", role="furniture", on_surface=True)
        self.assertIsNone(unk_a)
        self.assertEqual(unk_m, "primitive_proxy")

    def test_kitchen_security_and_broadcast_auto_match(self) -> None:
        cases = [
            ("Double-Door Stainless Reach-In Refrigerators", "furniture", "", "fridge.glb"),
            ("Commercial Gas Range", "furniture", "", "range_gas_oven.glb"),
            ("Sloped Brushed-Stainless Exhaust Hood Vent", "wall_fixture", "", "range_hood.glb"),
            ("Tall matte-black steel server and DVR equipment rack", "furniture", "", "server_rack.glb"),
            ("Wall-Mounted Live-Feed TV Monitor", "hero_prop", "", "tv.glb"),
            ("Wall-Mounted Live-Feed TV Monitor", "wall_fixture", "", "tv.glb"),
            ("Equipment Tower", "furniture", "server_rack_north", "server_rack.glb"),
        ]
        for label, role, placement_id, expected_fn in cases:
            asset, mode = self.idx.resolve_asset(None, label=label, placement_id=placement_id, role=role)
            self.assertIsNotNone(asset, f"Expected match for '{label}' ({role}, {placement_id})")
            self.assertEqual(mode, "label_match")
            self.assertEqual(asset.filename, expected_fn)

        for spec_tokens_kw, required in [
            ("commercial kitchen cookline restaurant chef", {"range_gas_oven.glb", "range_hood.glb", "fridge.glb", "kitchen_cabinets.glb", "kitchen_sink.glb"}),
            ("security control cctv server surveillance", {"server_rack.glb", "tv.glb", "cctv.glb"}),
            ("backstage broadcast green room vanity studio", {"tv.glb", "mirror.glb", "on_air_sign.glb", "blue_sofa.glb"}),
            ("underground concrete parking garage sedans vehicles", {"car2.glb", "car4.glb"}),
        ]:
            names = {a.filename for a in self.idx.shortlist_for_spec({"set_id": "t", "description": spec_tokens_kw}, max_items=55)}
            self.assertTrue(required.issubset(names), f"Missing {required - names} for '{spec_tokens_kw}'")

    def test_vehicle_auto_match_and_subway_exclusion(self) -> None:
        sedan, m1 = self.idx.resolve_asset(None, label="Parked Sedan", role="furniture")
        self.assertIsNotNone(sedan)
        self.assertEqual(m1, "label_match")
        self.assertEqual(sedan.filename, "car2.glb")

        suv, m2 = self.idx.resolve_asset(None, label="Black SUV", role="furniture")
        self.assertIsNotNone(suv)
        self.assertEqual(m2, "label_match")
        self.assertEqual(suv.filename, "car4.glb")

        bench, _m3 = self.idx.resolve_asset(None, label="Subway Car Bench", role="furniture")
        if bench is not None:
            self.assertNotEqual(bench.category, "vehicle")

    def test_prison_and_bathroom_auto_match(self) -> None:
        bunk, m_bunk = self.idx.resolve_asset(None, label="Steel Double Bunk Bed Frame", role="furniture")
        self.assertIsNone(bunk)
        self.assertEqual(m_bunk, "primitive_proxy")

        cot, m_cot = self.idx.resolve_asset(None, label="Single Steel Cot", role="furniture")
        self.assertIsNotNone(cot)
        self.assertEqual(m_cot, "label_match")
        self.assertEqual(cot.filename, "single_bed.glb")

        toilet, m_toilet = self.idx.resolve_asset(None, label="Stainless Steel Toilet-Sink Combo Unit", role="furniture")
        self.assertIsNotNone(toilet)
        self.assertEqual(m_toilet, "label_match")
        self.assertEqual(toilet.filename, "toilet.glb")

        sink, m_sink = self.idx.resolve_asset(None, label="Bathroom Pedestal Sink", role="furniture")
        self.assertIsNotNone(sink)
        self.assertEqual(m_sink, "label_match")
        self.assertEqual(sink.filename, "washbasin_pedestal.glb")

        sl = {a.filename for a in self.idx.shortlist_for_spec({"set_id": "prison_cell", "description": "prison cell toilet"}, max_items=55)}
        self.assertTrue({"toilet.glb", "washbasin_pedestal.glb", "mirror.glb"}.issubset(sl))


if __name__ == "__main__":
    unittest.main()
