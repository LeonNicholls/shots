"""Pure-Python asset catalog index, SetSpec shortlister, and fuzzy resolver."""

from __future__ import annotations

from dataclasses import dataclass, field
import difflib
import json
import os
import re
from typing import Any

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CATALOG_PATH = os.path.abspath(
    os.path.join(_HERE, "..", "..", "assets", "asset_catalog.json")
)

_CORE_CATEGORIES = ("seating", "table", "storage", "lighting", "electronics", "decor", "prop")

LOW_QUALITY_ASSETS = frozenset({"ikea_sofa.glb"})
_BUNDLED_CHAIR_TABLES = frozenset({"restaurant_table.glb", "restaurant_table2.glb"})
_BUNDLED_BOOTH_TABLES = frozenset({"restaurant_table3.glb"})
_BUNDLED_RESTAURANT_TABLES = _BUNDLED_CHAIR_TABLES | _BUNDLED_BOOTH_TABLES
_RESTAURANT_SPEC_TOKENS = ("restaurant", "diner", "pizzeria", "cafe", "bistro", "trattoria")
_DESK_FILENAMES = frozenset({
    "dark_wood_desk.glb",
    "office_desk.glb",
    "executive_desk.glb",
    "white_desk.glb",
    "computer_desk.glb",
    "wooden_computer_desk.glb",
})
_BOOKCASE_FILENAMES = frozenset({"book_case.glb", "dark_bookshelf.glb", "shelves.glb"})
_CREDENZA_LABEL_TOKENS = ("credenza", "sideboard", "buffet", "dresser", "console", "wet bar", "bar credenza")
_SINGLE_SEAT_CHAIR_FILENAMES = frozenset({"leather_armchair.glb", "armchair.glb", "dark_wood_chair.glb", "ikea_chair.glb", "office_chair.glb"})
_FLOOR_ONLY_FURNITURE_FILENAMES = (
    _DESK_FILENAMES
    | _BOOKCASE_FILENAMES
    | _SINGLE_SEAT_CHAIR_FILENAMES
    | _BUNDLED_RESTAURANT_TABLES
    | frozenset({
        "fridge.glb",
        "range_gas_oven.glb",
        "server_rack.glb",
        "car1.glb",
        "car2.glb",
        "car4.glb",
        "car8.glb",
        "kitchen_cabinets.glb",
        "white_couch.glb",
        "blue_sofa.glb",
        "white_dresser.glb",
        "white_dresser2.glb",
        "tv_stand.glb",
        "tv_stand2.glb",
        "bed.glb",
        "single_bed.glb",
        "toilet.glb",
        "washbasin_pedestal.glb",
        "bathroom_sink.glb",
        "ikea_table.glb",
        "wooden_table.glb",
        "coffee_table.glb",
        "office_table.glb",
        "wood_side_table.glb",
    })
)
_TABLETOP_PROP_EXCLUSIONS = (
    "books", "book", "clock", "phone", "telephone", "documents", "paper",
    "pad", "pen", "mug", "cup", "frame", "photo", "decanter", "bottle",
    "tray", "carafe",
)
_SOFA_LABEL_TOKENS = ("sofa", "couch", "settee", "loveseat")
_PREP_TAIL_RE = re.compile(
    r"\b(?:between|near|beside|next\s+to|facing|in\s+front\s+of|behind|under|above|around|north\s+of|south\s+of|east\s+of|west\s+of|at|by|on)\b.*$",
    re.IGNORECASE,
)


def _strip_prepositional_tail(label: str) -> str:
    head = _PREP_TAIL_RE.sub("", (label or "").strip()).strip(" ,.-")
    return head.lower() if head else (label or "").strip().lower()


def _is_anomalous_scale(asset: CatalogAsset) -> bool:
    raw_max = max(asset.dimensions_m)
    if raw_max > 9.0:
        return True
    if asset.category in ("seating", "table", "storage", "bed") and raw_max < 0.15:
        return True
    return False


def is_curated_asset(asset: CatalogAsset) -> bool:
    """Returns False for known low-quality or broken-unit catalog GLBs."""
    if asset.filename.lower() in LOW_QUALITY_ASSETS:
        return False
    return not _is_anomalous_scale(asset)


def _is_floor_furniture_asset(asset: CatalogAsset) -> bool:
    """Returns True for large floor-standing furniture GLBs unsuitable for on_surface placement."""
    return (
        asset.category in ("seating", "table", "storage", "bed")
        or asset.filename.lower() in _FLOOR_ONLY_FURNITURE_FILENAMES
    )


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) >= 2}


@dataclass(frozen=True)
class CatalogAsset:
    filename: str
    description: str
    category: str
    tags: tuple[str, ...] = ()
    dimensions_m: tuple[float, float, float] = (0.5, 0.5, 0.5)
    front_axis: str = "-Y"
    directional: bool = False
    bottom_z_offset: float = 0.0
    top_surface_z: float = 0.5
    pivot_xy_offset: tuple[float, float] = (0.0, 0.0)
    recommended_scale: float = 1.0
    search_tokens: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> CatalogAsset:
        fn = str(raw.get("filename") or "").strip()
        desc = str(raw.get("description") or "").strip()
        cat = str(raw.get("category") or "prop").strip().lower()
        tags = tuple(str(t).strip().lower() for t in (raw.get("tags") or []) if str(t).strip())
        dims_raw = raw.get("dimensions_m") or [0.5, 0.5, 0.5]
        dims = (
            float(dims_raw[0]) if len(dims_raw) > 0 else 0.5,
            float(dims_raw[1]) if len(dims_raw) > 1 else 0.5,
            float(dims_raw[2]) if len(dims_raw) > 2 else 0.5,
        )
        piv_raw = raw.get("pivot_xy_offset") or [0.0, 0.0]
        piv = (
            float(piv_raw[0]) if len(piv_raw) > 0 else 0.0,
            float(piv_raw[1]) if len(piv_raw) > 1 else 0.0,
        )
        tokens = _tokenize(f"{fn} {desc} {cat} {' '.join(tags)}")
        return cls(
            filename=fn,
            description=desc,
            category=cat,
            tags=tags,
            dimensions_m=dims,
            front_axis=str(raw.get("front_axis") or "-Y"),
            directional=bool(raw.get("directional", False)),
            bottom_z_offset=float(raw.get("bottom_z_offset", 0.0) or 0.0),
            top_surface_z=float(raw.get("top_surface_z", dims[2]) or dims[2]),
            pivot_xy_offset=piv,
            recommended_scale=float(raw.get("recommended_scale", 1.0) or 1.0),
            search_tokens=frozenset(tokens),
        )


class CatalogIndex:
    """In-memory query index over blender/assets/asset_catalog.json."""

    def __init__(self, assets: list[CatalogAsset]) -> None:
        self.assets = [a for a in assets if a.filename]
        self._by_lower: dict[str, CatalogAsset] = {}
        self._by_stem: dict[str, CatalogAsset] = {}
        for asset in self.assets:
            low = asset.filename.lower()
            self._by_lower[low] = asset
            stem = os.path.splitext(low)[0]
            self._by_stem[stem] = asset

    @classmethod
    def from_file(cls, catalog_path: str = DEFAULT_CATALOG_PATH) -> CatalogIndex:
        if not os.path.isfile(catalog_path):
            return cls([])
        with open(catalog_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        entries = raw.get("assets", raw if isinstance(raw, list) else [])
        return cls([CatalogAsset.from_dict(e) for e in entries if isinstance(e, dict)])

    def get(self, filename: str) -> CatalogAsset | None:
        if not filename:
            return None
        key = str(filename).strip().lower()
        return self._by_lower.get(key) or self._by_stem.get(os.path.splitext(key)[0])

    def auto_match_by_label(self, label: str, role: str = "", *, on_surface: bool = False) -> CatalogAsset | None:
        """Maps common furniture, lighting, wall-fixture, and prop labels to curated catalog GLBs."""
        role_l = (role or "").strip().lower()
        if role_l not in ("furniture", "practical_light", "wall_fixture", "hero_prop", "dynamic_prop", "decor"):
            return None
        lbl = (label or "").replace("_", " ").replace("-", " ").strip().lower()
        if not lbl:
            return None
        if any(
            re.search(rf"\b{re.escape(k)}\b", lbl) is not None
            for k in ("half wall", "partition", "divider", "booth", "banquette", "bar counter", "main counter")
        ):
            return None
        lbl_head = _strip_prepositional_tail(lbl)

        def _kw_in(kw: str, text: str) -> bool:
            return re.search(rf"\b{re.escape(kw)}\b", text) is not None

        furniture_rules: list[tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = [
            (("suv", "pickup", "pickup truck", "truck", "van"), ("firetruck", "vending", "vanity"), ("car4.glb", "car1.glb")),
            (("sedan", "parked car", "compact car", "automobile", "car", "vehicle"), ("card", "cart", "carpet", "carafe", "scar", "care", "cardboard", "subway car", "train car", "boxcar", "caregiver", "caravan"), ("car2.glb", "car8.glb", "car4.glb")),
            (("refrigerator", "refrigerators", "fridge", "fridges", "reach-in", "reach in", "freezer"), (), ("fridge.glb",)),
            (("commercial range", "gas range", "stove", "stoves", "cookline", "oven", "ovens"), ("microwave", "hood"), ("range_gas_oven.glb",)),
            (("server rack", "server racks", "dvr rack", "equipment rack", "data rack", "network rack"), (), ("server_rack.glb",)),
            (("kitchen counter", "kitchen cabinet", "kitchen cabinets", "prep counter", "work cabinet", "service counter", "pass-through counter", "pass through counter"), (), ("kitchen_cabinets.glb",)),
            (("potted plant", "floor plant", "plant", "ficus", "fern", "eucalyptus", "succulent"), ("power plant", "implant"), ("pot_plant1.glb", "eucalyptus_pot_plant.glb", "succulent_pot_plant.glb")),
            (("coffee machine", "espresso", "coffee maker"), (), ("coffee_machine.glb", "coffee_machine2.glb")),
            (("waste bin", "trash bin", "trash can", "garbage can", "wastebasket", "trashcan"), (), ("waste_bin.glb", "trash_bin.glb", "bin.glb")),
            (("coffee table",), ("lamp", "sconce", "chandelier", "candlestick", "candelabra", "lantern") + _TABLETOP_PROP_EXCLUSIONS, ("coffee_table.glb",)),
            (("side table", "end table", "nightstand", "bedside"), ("lamp", "sconce", "chandelier", "candlestick", "candelabra", "lantern") + _TABLETOP_PROP_EXCLUSIONS, ("wood_side_table.glb",)),
            (("dining table", "supper table", "banquet table", "conference table", "table"), ("coffee", "side", "end", "bedside", "lamp", "sconce", "chandelier", "candlestick", "candelabra", "lantern") + _TABLETOP_PROP_EXCLUSIONS, ("ikea_table.glb",)),
            (("executive desk", "desk"), ("lamp", "sconce", "chandelier", "candlestick", "candelabra", "lantern") + _TABLETOP_PROP_EXCLUSIONS, ("executive_desk.glb", "dark_wood_desk.glb", "office_desk.glb")),
            (("bookshelf", "bookcase", "shelving"), (), ("dark_bookshelf.glb", "book_case.glb", "shelves.glb")),
            (("credenza", "sideboard", "buffet", "dresser", "cabinet", "tv stand"), ("file", "filing", "kitchen"), ("white_dresser2.glb", "tv_stand2.glb", "white_dresser.glb")),
            (("filing cabinet",), (), ("filing_cabinet.glb", "filing_cabinet2.glb")),
            (("office chair", "desk chair", "swivel chair", "executive chair"), (), ("office_chair.glb",)),
            (("armchair", "club chair", "wingback", "lounge chair"), (), ("leather_armchair.glb", "armchair.glb")),
            (("stool", "barstool"), (), ("brown_stool.glb",)),
            (("sofa", "couch", "settee", "loveseat"), (), ("white_couch.glb", "blue_sofa.glb")),
            (("chair",), ("armchair", "office", "wheelchair"), ("dark_wood_chair.glb", "ikea_chair.glb")),
            (("toilet", "commode", "wc"), (), ("toilet.glb",)),
            (("washbasin", "pedestal sink", "bathroom sink", "hand sink", "sink"), ("kitchen", "toilet", "combo"), ("washbasin_pedestal.glb", "bathroom_sink.glb")),
            (("single bed", "cot", "hospital bed"), ("bunk",), ("single_bed.glb",)),
            (("bed",), ("bedside", "bedroom", "bunk"), ("bed.glb", "single_bed.glb")),
        ]
        light_rules: list[tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = [
            (("chandelier", "pendant chandelier", "brass chandelier", "crystal chandelier"), (), ("chandelier.glb",)),
            (("fluorescent", "troffer", "ceiling light", "ceiling fixture", "flut light", "ceiling fluorescent"), (), ("ceiling_fluorescent_tubes.glb",)),
            (("standing lamp", "floor lamp"), (), ("standing_lamp.glb",)),
            (("candelabra", "candlestick"), (), ("candlestick.glb",)),
            (("sconce", "wall lamp", "wall light"), ("switch", "outlet", "socket", "thermostat", "dimmer", "breaker", "keypad"), ("sconce_light.glb",)),
            (("table lamp", "desk lamp", "banker lamp", "lamp"), ("standing", "floor", "sconce", "pendant", "chandelier", "fluorescent", "ceiling"), ("table_lamp.glb", "black_desk_lamp.glb", "lamp.glb")),
        ]
        wall_rules: list[tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = [
            (("exhaust hood", "range hood", "vent hood", "hood vent"), (), ("range_hood.glb",)),
            (("mirror",), (), ("mirror.glb",)),
            (("sconce", "wall lamp", "wall light"), ("switch", "outlet", "socket", "thermostat", "dimmer", "breaker", "keypad"), ("sconce_light.glb",)),
            (("cctv", "security camera", "surveillance camera"), (), ("cctv.glb",)),
            (("television", "tv monitor", "tv screen", "live-feed tv", "live feed tv", "flat screen tv", "tv"), ("stand", "console", "cabinet", "remote"), ("tv.glb",)),
            (("vitals monitor", "telemetry monitor", "monitor"), ("cabinet",), ("desktop_monitor.glb",)),
            (("telephone", "phone", "speakerphone"), (), ("office_phone2.glb", "office_phone.glb")),
            (("table lamp", "desk lamp", "banker lamp"), (), ("table_lamp.glb", "black_desk_lamp.glb", "wood_desk_lamp.glb")),
            (("diploma", "certificate", "degree"), (), ("diploma_frame.glb", "picture_frame.glb")),
            (("world map", "map"), (), ("framed_world_map.glb", "picture_frame.glb")),
            (("painting", "framed art", "artwork", "picture frame", "wall art", "poster", "portrait"), (), ("picture_frame.glb", "wooden_frame.glb")),
            (("blinds", "venetian blinds", "window blinds"), (), ("window_blinds.glb",)),
            (("clock", "wall clock"), (), ("black_clock.glb", "desk_clock.glb")),
        ]
        prop_rules: list[tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = [
            (("evidence bag",), (), ("evidence_bag.glb",)),
            (("cash register", "register"), (), ("cash_register.glb",)),
            (("dossier", "case file", "file folder", "folder", "folio"), (), ("document_file_folder.glb", "file_folder.glb", "documents.glb")),
            (("document", "paper", "report", "contract", "letter", "sheet"), (), ("documents.glb",)),
            (("water cup", "glass cup", "drinking glass", "tumbler", "cup"), ("trophy", "teacup", "cupboard"), ("glass_cup.glb", "ceramic_mug.glb")),
            (("coffee mug", "mug"), (), ("ceramic_mug.glb", "white_mug.glb", "black_mug.glb")),
            (("telephone", "phone", "speakerphone"), (), ("office_phone2.glb", "office_phone.glb")),
            (("laptop", "notebook computer"), (), ("laptop_computer.glb",)),
            (("television", "tv monitor", "tv screen", "live-feed tv", "live feed tv", "flat screen tv"), ("stand", "console", "cabinet", "remote"), ("tv.glb",)),
            (("monitor", "vitals", "telemetry"), (), ("desktop_monitor.glb",)),
            (("cctv", "security camera"), (), ("cctv.glb",)),
            (("wall clock",), (), ("black_clock.glb", "desk_clock.glb")),
            (("clock",), (), ("desk_clock.glb", "black_clock.glb")),
            (("napkin", "napkins"), (), ("cloth_napkins.glb",)),
            (("call bell", "service bell"), (), ("service_call_bell.glb",)),
            (("desk lamp", "banker lamp", "table lamp"), (), ("table_lamp.glb", "black_desk_lamp.glb", "wood_desk_lamp.glb")),
            (("waste bin", "trash bin", "trash can"), (), ("waste_bin.glb", "trash_bin.glb", "bin.glb")),
            (("potted plant", "floor plant", "plant", "ficus", "fern", "eucalyptus", "succulent"), ("power plant", "implant"), ("pot_plant1.glb", "eucalyptus_pot_plant.glb", "succulent_pot_plant.glb")),
            (("books", "book stack", "book row", "textbooks"), (), ("book_stack.glb", "book_row.glb")),
            (("pill bottle", "medicine", "prescription"), (), ("pill_bottle.glb",)),
            (("decanter", "whiskey", "liquor bottle", "bottle", "bottles"), ("pill", "medicine", "prescription"), ("whiskey_decanter.glb", "decanter.glb", "wine_bottle.glb")),
            (("wine glass", "champagne flute", "goblet"), (), ("wine_glass.glb",)),
            (("coffee machine", "espresso", "coffee maker"), (), ("coffee_machine.glb", "coffee_machine2.glb")),
            (("diploma", "certificate", "degree"), (), ("diploma_frame.glb", "picture_frame.glb")),
            (("world map", "map"), (), ("framed_world_map.glb", "picture_frame.glb")),
            (("painting", "framed art", "artwork", "picture frame", "wall art", "poster", "portrait"), (), ("picture_frame.glb", "wooden_frame.glb")),
            (("blinds", "venetian blinds", "window blinds"), (), ("window_blinds.glb",)),
        ]

        if on_surface:
            if role_l == "practical_light" or (
                role_l == "furniture"
                and any(_kw_in(k, lbl_head) for k in ("lamp", "sconce", "candlestick", "candelabra"))
                and not _kw_in("lamp table", lbl_head)
            ):
                rules = light_rules
            else:
                rules = prop_rules
        elif role_l == "furniture" and any(_kw_in(k, lbl_head) for k in ("lamp", "sconce", "candlestick", "candelabra")) and not _kw_in("lamp table", lbl_head):
            rules = light_rules
        elif role_l == "furniture":
            rules = furniture_rules
        elif role_l == "practical_light":
            rules = light_rules
        elif role_l == "wall_fixture":
            rules = wall_rules
        else:
            rules = prop_rules

        for text in (lbl_head, lbl):
            for inc_kws, exc_kws, candidates in rules:
                if any(_kw_in(k, text) for k in inc_kws) and not any(_kw_in(ek, text) for ek in exc_kws):
                    for fn in candidates:
                        found = self.get(fn)
                        if found is not None:
                            return found
        return None

    def _apply_curated_remap(
        self,
        asset: CatalogAsset,
        label: str = "",
        *,
        placement_id: str = "",
        allow_restaurant_table: bool = False,
    ) -> tuple[CatalogAsset, bool]:
        fn_low = asset.filename.lower()
        lbl_low = f"{placement_id} {label}".strip().lower()
        if fn_low == "ikea_sofa.glb":
            target_fn = "blue_sofa.glb" if any(k in lbl_low for k in ("blue", "navy", "dark")) else "white_couch.glb"
            repl = self.get(target_fn) or self.get("white_couch.glb") or self.get("blue_sofa.glb")
            if repl is not None:
                return repl, True
        if fn_low in _BUNDLED_CHAIR_TABLES:
            target_tbl = "coffee_table.glb" if "coffee" in lbl_low else "ikea_table.glb"
            repl = self.get(target_tbl) or self.get("ikea_table.glb")
            if repl is not None:
                return repl, True
        if (
            fn_low in _BUNDLED_BOOTH_TABLES
            and (
                (not allow_restaurant_table and not any(k in lbl_low for k in _RESTAURANT_SPEC_TOKENS))
                or ("coffee" in lbl_low and "booth" not in lbl_low)
            )
        ):
            target_tbl = "coffee_table.glb" if "coffee" in lbl_low else "ikea_table.glb"
            repl = self.get(target_tbl) or self.get("ikea_table.glb")
            if repl is not None:
                return repl, True
        if (
            fn_low == "wood_side_table.glb"
            and any(k in lbl_low for k in ("dining", "supper", "banquet", "conference", "meeting", "feast"))
            and not any(k in lbl_low for k in ("side", "end", "nightstand", "bedside"))
        ):
            repl = self.get("ikea_table.glb")
            if repl is not None:
                return repl, True
        if (
            fn_low in _DESK_FILENAMES
            and any(k in lbl_low for k in ("dining", "supper", "banquet", "feast"))
            and not any(k in lbl_low for k in ("desk", "workstation", "office"))
        ):
            repl = self.get("ikea_table.glb")
            if repl is not None:
                return repl, True
        if (fn_low in _DESK_FILENAMES or fn_low in _BOOKCASE_FILENAMES) and any(
            k in lbl_low for k in _CREDENZA_LABEL_TOKENS
        ) and not any(k in lbl_low for k in ("desk", "workstation", "bookcase", "bookshelf", "shelving")):
            target_fn = "tv_stand2.glb" if "low" in lbl_low else "white_dresser2.glb"
            repl = self.get(target_fn) or self.get("white_dresser2.glb") or self.get("tv_stand2.glb")
            if repl is not None:
                return repl, True
        if (
            fn_low in _SINGLE_SEAT_CHAIR_FILENAMES
            and any(re.search(rf"(?:^|[^a-z0-9]){re.escape(k)}(?:$|[^a-z0-9])", lbl_low) for k in _SOFA_LABEL_TOKENS)
            and not any(k in lbl_low for k in ("armchair", "club chair", "wingback", "lounge chair", "table"))
        ):
            target_fn = "blue_sofa.glb" if any(k in lbl_low for k in ("blue", "navy", "dark")) else "white_couch.glb"
            repl = self.get(target_fn) or self.get("white_couch.glb") or self.get("blue_sofa.glb")
            if repl is not None:
                return repl, True
        return asset, False

    def resolve_asset(
        self,
        asset_id: str | None,
        *,
        label: str = "",
        placement_id: str = "",
        category_hint: str = "",
        role: str = "",
        allow_restaurant_table: bool = False,
        on_surface: bool = False,
    ) -> tuple[CatalogAsset | None, str]:
        """Resolves an asset_id to (CatalogAsset | None, resolution_mode).

        Modes: 'exact', 'stem_match', 'fuzzy_match', 'label_match', 'curated_remap', 'primitive_proxy'.
        """
        raw = str(asset_id or "").strip()
        if not raw or raw.lower() in ("primitive_proxy", "proxy", "none", "null"):
            matched = self.auto_match_by_label(label, role, on_surface=on_surface)
            if matched is None and placement_id and placement_id != label:
                matched = self.auto_match_by_label(placement_id, role, on_surface=on_surface)
            if matched is not None:
                return matched, "label_match"
            return None, "primitive_proxy"

        def _finish(cand: CatalogAsset, mode: str) -> tuple[CatalogAsset | None, str]:
            remapped, changed = self._apply_curated_remap(
                cand,
                label=label,
                placement_id=placement_id,
                allow_restaurant_table=allow_restaurant_table,
            )
            if on_surface and _is_floor_furniture_asset(remapped):
                matched = self.auto_match_by_label(label, role="hero_prop", on_surface=True)
                if matched is not None and not _is_floor_furniture_asset(matched):
                    return matched, "label_match"
                return None, "primitive_proxy"
            return remapped, ("curated_remap" if changed else mode)

        low = os.path.basename(raw).lower()
        if low in self._by_lower:
            return _finish(self._by_lower[low], "exact")

        stem = os.path.splitext(low)[0].replace(" ", "_")
        if stem in self._by_stem:
            return _finish(self._by_stem[stem], "stem_match")

        # Fuzzy filename stem match (with optional category tie-break)
        cat_hint = (category_hint or "").strip().lower()
        candidates = difflib.get_close_matches(stem, list(self._by_stem.keys()), n=5, cutoff=0.78)
        if candidates:
            if cat_hint:
                for c in candidates:
                    if self._by_stem[c].category == cat_hint:
                        return _finish(self._by_stem[c], "fuzzy_match")
            return _finish(self._by_stem[candidates[0]], "fuzzy_match")

        # Token overlap only when high specificity on both asset_id and label
        query_tokens = _tokenize(f"{stem} {label}")
        if query_tokens:
            best_asset: CatalogAsset | None = None
            best_score = 0.0
            for a in self.assets:
                if not is_curated_asset(a):
                    continue
                overlap = len(query_tokens & a.search_tokens)
                if overlap == 0:
                    continue
                score = overlap / max(1.0, float(len(query_tokens)))
                if cat_hint and a.category == cat_hint:
                    score += 0.25
                if score > best_score:
                    best_score = score
                    best_asset = a
            if best_asset is not None and best_score >= 0.9:
                return _finish(best_asset, "fuzzy_match")

        matched = self.auto_match_by_label(label, role, on_surface=on_surface)
        if matched is not None:
            return matched, "label_match"

        return None, "primitive_proxy"

    def shortlist_for_spec(self, set_spec: dict[str, Any], max_items: int = 55) -> list[CatalogAsset]:
        """Selects a compact, diverse catalog subset tailored to the given SetSpec."""
        if not self.assets:
            return []

        parts = [
            str(set_spec.get("set_id") or ""),
            str(set_spec.get("slug") or ""),
            str(set_spec.get("description") or ""),
            json.dumps(set_spec.get("walls") or {}),
            json.dumps(set_spec.get("zones") or []),
            json.dumps(set_spec.get("hero_props") or []),
            json.dumps(set_spec.get("dynamic_props") or []),
        ]
        spec_tokens = _tokenize(" ".join(parts))
        allow_restaurant_table = bool(spec_tokens & set(_RESTAURANT_SPEC_TOKENS))

        scored: list[tuple[float, CatalogAsset]] = []
        for asset in self.assets:
            if not is_curated_asset(asset):
                continue
            if asset.filename.lower() in _BUNDLED_CHAIR_TABLES:
                continue
            if not allow_restaurant_table and asset.filename.lower() in _BUNDLED_BOOTH_TABLES:
                continue
            overlap = len(spec_tokens & asset.search_tokens)
            # Slight boost for core architectural furniture categories so basic rooms always have chairs/tables/lamps
            cat_bonus = 0.6 if asset.category in ("seating", "table", "storage", "lighting") else 0.0
            score = float(overlap) * 2.0 + cat_bonus
            if any(t in spec_tokens for t in asset.tags):
                score += 1.0
            scored.append((score, asset))

        scored.sort(key=lambda pair: (-pair[0], pair[1].category, pair[1].filename))

        selected: list[CatalogAsset] = []
        seen: set[str] = set()

        # First guarantee core category representation (at least top 5 per core category if available)
        for cat in _CORE_CATEGORIES:
            cat_items = [a for _s, a in scored if a.category == cat]
            for a in cat_items[:5]:
                if a.filename not in seen and len(selected) < max_items:
                    selected.append(a)
                    seen.add(a.filename)

        # Ensure staple secondary-dressing assets remain visible to the planner
        staple_dressing = (
            "picture_frame.glb",
            "diploma_frame.glb",
            "pot_plant1.glb",
            "book_stack.glb",
            "window_blinds.glb",
            "black_clock.glb",
        )
        for s_fn in staple_dressing:
            if len(selected) >= max_items:
                break
            if s_fn not in seen:
                asset_obj = self.get(s_fn)
                if asset_obj is not None and is_curated_asset(asset_obj):
                    selected.append(asset_obj)
                    seen.add(asset_obj.filename)

        # Ensure contextual dining table and chandelier remain visible to the planner
        contextual_staples: list[str] = []
        if spec_tokens & {"dining", "supper", "banquet", "table", "salon", "kitchen"}:
            contextual_staples.append("wooden_table.glb")
        if spec_tokens & {"luxury", "penthouse", "salon", "dining", "chandelier", "ballroom", "mansion", "manor", "hotel", "foyer", "lobby"}:
            contextual_staples.append("chandelier.glb")
        if spec_tokens & {"kitchen", "cookline", "restaurant", "chef", "range", "fridge"}:
            contextual_staples.extend(["range_gas_oven.glb", "range_hood.glb", "fridge.glb", "kitchen_cabinets.glb", "kitchen_sink.glb"])
        if spec_tokens & {"security", "cctv", "server", "surveillance", "control"}:
            contextual_staples.extend(["server_rack.glb", "tv.glb", "cctv.glb"])
        if spec_tokens & {"backstage", "broadcast", "green", "vanity", "studio"}:
            contextual_staples.extend(["tv.glb", "mirror.glb", "on_air_sign.glb", "blue_sofa.glb"])
        if spec_tokens & {"garage", "parking", "driveway", "car", "sedan", "vehicle"}:
            contextual_staples.extend(["car2.glb", "car4.glb", "car8.glb", "car1.glb"])
        if spec_tokens & {"prison", "cell", "jail", "detention", "holding", "bathroom", "restroom", "toilet"}:
            contextual_staples.extend(["toilet.glb", "washbasin_pedestal.glb", "mirror.glb"])
        for c_fn in contextual_staples:
            if len(selected) >= max_items:
                break
            if c_fn not in seen:
                asset_obj = self.get(c_fn)
                if asset_obj is not None and is_curated_asset(asset_obj):
                    selected.append(asset_obj)
                    seen.add(asset_obj.filename)

        # Fill remaining budget with highest-scoring spec matches
        for _s, a in scored:
            if len(selected) >= max_items:
                break
            if a.filename not in seen:
                selected.append(a)
                seen.add(a.filename)

        return selected

    def format_shortlist_for_prompt(self, assets: list[CatalogAsset]) -> str:
        """Formats shortlisted assets as a compact reference table for LLM prompts."""
        lines = ["filename | category | dims_m (W,D,H) | front | description"]
        for a in assets:
            w, d, h = a.dimensions_m
            desc = a.description[:64] if a.description else ", ".join(a.tags[:5])
            lines.append(
                f"{a.filename} | {a.category} | {w:.2f}x{d:.2f}x{h:.2f} | {a.front_axis} | {desc}"
            )
        return "\n".join(lines)
