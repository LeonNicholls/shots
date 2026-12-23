"""
asset_builders_dressing.py
==========================

Builders for the convenience store dressing assets.
Conventions follow `asset_builders_added.py`:
  - origin at floor-contact point (or anchor point)
  - geometry built from primitives in `asset_dsl`
  - objects marked with Wants Texture custom properties when they use AI generated billboards
"""

import bpy
import bmesh
import os
from asset_dsl import (
    AssetCollection,
    box, cylinder, cone, sphere, torus, plane,
    origin_empty,
)
from registry import register_dressing

# ===========================================================================
# Tier 1: Billboard Overlays / Facades
# ===========================================================================

# side shelf facades (3.0m wide for gondolas)
@register_dressing("shelf_snacks")
def build_shelf_snacks():
    with AssetCollection("shelf_snacks") as ac:
        ac.root = origin_empty()
        obj = box("facade", (3.0, 0.02, 1.5), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_snacks"
        obj["fallback_color"] = (0.62, 0.48, 0.32, 1.0)

@register_dressing("shelf_candy")
def build_shelf_candy():
    with AssetCollection("shelf_candy") as ac:
        ac.root = origin_empty()
        obj = box("facade", (3.0, 0.02, 1.5), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_candy"
        obj["fallback_color"] = (0.5, 0.25, 0.15, 1.0)

@register_dressing("shelf_cans")
def build_shelf_cans():
    with AssetCollection("shelf_cans") as ac:
        ac.root = origin_empty()
        obj = box("facade", (3.0, 0.02, 1.5), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_cans"
        obj["fallback_color"] = (0.4, 0.4, 0.4, 1.0)

@register_dressing("shelf_medicine")
def build_shelf_medicine():
    with AssetCollection("shelf_medicine") as ac:
        ac.root = origin_empty()
        obj = box("facade", (3.0, 0.02, 1.5), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_medicine"
        obj["fallback_color"] = (0.7, 0.8, 0.9, 1.0)

@register_dressing("shelf_toiletries")
def build_shelf_toiletries():
    with AssetCollection("shelf_toiletries") as ac:
        ac.root = origin_empty()
        obj = box("facade", (3.0, 0.02, 1.5), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_toiletries"
        obj["fallback_color"] = (0.7, 0.9, 0.8, 1.0)

@register_dressing("shelf_auto")
def build_shelf_auto():
    with AssetCollection("shelf_auto") as ac:
        ac.root = origin_empty()
        obj = box("facade", (3.0, 0.02, 1.5), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_auto"
        obj["fallback_color"] = (0.3, 0.3, 0.3, 1.0)

@register_dressing("shelf_bread")
def build_shelf_bread():
    with AssetCollection("shelf_bread") as ac:
        ac.root = origin_empty()
        obj = box("facade", (3.0, 0.02, 1.5), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_bread"
        obj["fallback_color"] = (0.8, 0.7, 0.5, 1.0)

# Endcap facades (0.8m wide for gondola ends)
@register_dressing("shelf_endcap_snacks")
def build_shelf_endcap_snacks():
    with AssetCollection("shelf_endcap_snacks") as ac:
        ac.root = origin_empty()
        obj = box("facade", (0.8, 0.02, 1.5), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_snacks"
        obj["fallback_color"] = (0.62, 0.48, 0.32, 1.0)

@register_dressing("shelf_endcap_candy")
def build_shelf_endcap_candy():
    with AssetCollection("shelf_endcap_candy") as ac:
        ac.root = origin_empty()
        obj = box("facade", (0.8, 0.02, 1.5), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_candy"
        obj["fallback_color"] = (0.5, 0.25, 0.15, 1.0)

@register_dressing("shelf_endcap_cans")
def build_shelf_endcap_cans():
    with AssetCollection("shelf_endcap_cans") as ac:
        ac.root = origin_empty()
        obj = box("facade", (0.8, 0.02, 1.5), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_cans"
        obj["fallback_color"] = (0.4, 0.4, 0.4, 1.0)

# Wall shelves facades
@register_dressing("shelf_wall_W_snacks")
def build_shelf_wall_W_snacks():
    with AssetCollection("shelf_wall_W_snacks") as ac:
        ac.root = origin_empty()
        obj = box("facade", (4.7, 0.02, 1.7), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_snacks"
        obj["fallback_color"] = (0.62, 0.48, 0.32, 1.0)

@register_dressing("shelf_wall_E_S_candy")
def build_shelf_wall_E_S_candy():
    with AssetCollection("shelf_wall_E_S_candy") as ac:
        ac.root = origin_empty()
        obj = box("facade", (1.25, 0.02, 1.7), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_candy"
        obj["fallback_color"] = (0.5, 0.25, 0.15, 1.0)

@register_dressing("shelf_wall_E_N_household")
def build_shelf_wall_E_N_household():
    with AssetCollection("shelf_wall_E_N_household") as ac:
        ac.root = origin_empty()
        obj = box("facade", (3.75, 0.02, 1.7), (0, 0.01, 0), material="WOOD_PALE")
        obj["wants_texture"] = True
        obj["texture_id"] = "shelf_toiletries"
        obj["fallback_color"] = (0.7, 0.9, 0.8, 1.0)


# Fridges
@register_dressing("fridge_drinks")
def build_fridge_drinks():
    with AssetCollection("fridge_drinks") as ac:
        ac.root = origin_empty()
        box("back", (0.74, 0.04, 1.6), (0, 0.38, 0.0), material="STEEL_GREY_DARK")
        for idx, z in enumerate([-0.6, -0.3, 0.0, 0.3, 0.6]):
            box(f"shelf_{idx}", (0.74, 0.38, 0.02), (0, 0.20, z), material="METAL_BRUSHED_STEEL")
        obj = box("facade", (0.74, 0.01, 1.6), (0, 0.0, 0.0), material="PLASTIC_BLACK")
        obj["wants_texture"] = True
        obj["texture_id"] = "fridge_drinks"
        obj["fallback_color"] = (0.1, 0.2, 0.4, 1.0)

@register_dressing("fridge_milk")
def build_fridge_milk():
    with AssetCollection("fridge_milk") as ac:
        ac.root = origin_empty()
        box("back", (0.74, 0.04, 1.6), (0, 0.38, 0.0), material="STEEL_GREY_DARK")
        for idx, z in enumerate([-0.6, -0.3, 0.0, 0.3, 0.6]):
            box(f"shelf_{idx}", (0.74, 0.38, 0.02), (0, 0.20, z), material="METAL_BRUSHED_STEEL")
        obj = box("facade", (0.74, 0.01, 1.6), (0, 0.0, 0.0), material="PLASTIC_BLACK")
        obj["wants_texture"] = True
        obj["texture_id"] = "fridge_milk"
        obj["fallback_color"] = (0.9, 0.9, 0.9, 1.0)

@register_dressing("fridge_beer")
def build_fridge_beer():
    with AssetCollection("fridge_beer") as ac:
        ac.root = origin_empty()
        box("back", (0.74, 0.04, 1.6), (0, 0.38, 0.0), material="STEEL_GREY_DARK")
        for idx, z in enumerate([-0.6, -0.3, 0.0, 0.3, 0.6]):
            box(f"shelf_{idx}", (0.74, 0.38, 0.02), (0, 0.20, z), material="METAL_BRUSHED_STEEL")
        obj = box("facade", (0.74, 0.01, 1.6), (0, 0.0, 0.0), material="PLASTIC_BLACK")
        obj["wants_texture"] = True
        obj["texture_id"] = "fridge_beer"
        obj["fallback_color"] = (0.1, 0.4, 0.2, 1.0)

# Cigarette cabinet
@register_dressing("cig_cabinet_facade")
def build_cig_cabinet_facade():
    with AssetCollection("cig_cabinet_facade") as ac:
        ac.root = origin_empty()
        panel_w = 3.46 / 3.0  # ~1.153m per panel
        for idx, label in enumerate(("left", "center", "right")):
            x_offset = (idx - 1) * panel_w
            obj = box(f"facade_{label}", (panel_w, 0.01, 1.2), (x_offset, 0, 0), material="PLASTIC_BLACK")
            obj["wants_texture"] = True
            obj["texture_id"] = f"cig_cabinet_facade_{label}"
            obj["fallback_color"] = (0.2, 0.2, 0.2, 1.0)

# Posters
@register_dressing("poster_ad_soda")
def build_poster_ad_soda():
    with AssetCollection("poster_ad_soda") as ac:
        ac.root = origin_empty()
        obj = box("poster", (0.5, 0.005, 0.7), (0, 0, 0.35), material="PAPER_WHITE")
        obj["wants_texture"] = True
        obj["texture_id"] = "poster_ad_soda"
        obj["fallback_color"] = (0.8, 0.1, 0.1, 1.0)

@register_dressing("poster_ad_ice")
def build_poster_ad_ice():
    with AssetCollection("poster_ad_ice") as ac:
        ac.root = origin_empty()
        obj = box("poster", (0.5, 0.005, 0.7), (0, 0, 0.35), material="PAPER_WHITE")
        obj["wants_texture"] = True
        obj["texture_id"] = "poster_ad_ice"
        obj["fallback_color"] = (0.2, 0.6, 0.8, 1.0)

@register_dressing("poster_ad_deals")
def build_poster_ad_deals():
    with AssetCollection("poster_ad_deals") as ac:
        ac.root = origin_empty()
        obj = box("poster", (0.5, 0.005, 0.7), (0, 0, 0.35), material="PAPER_WHITE")
        obj["wants_texture"] = True
        obj["texture_id"] = "poster_ad_deals"
        obj["fallback_color"] = (0.9, 0.9, 0.1, 1.0)

@register_dressing("lottery_display_board")
def build_lottery_display_board():
    with AssetCollection("lottery_display_board") as ac:
        ac.root = origin_empty()
        box("stand_base", (0.4, 0.2, 0.02), (0, 0, 0.01), material="PLASTIC_BLACK")
        box("stand_neck", (0.05, 0.05, 0.2), (0, 0, 0.1), material="PLASTIC_BLACK")
        obj = box("display", (0.6, 0.02, 0.4), (0, 0, 0.4), material="PAPER_WHITE")
        obj["wants_texture"] = True
        obj["texture_id"] = "lottery_display_board"
        obj["fallback_color"] = (0.5, 0.1, 0.6, 1.0)

@register_dressing("hanging_aisle_sign")
def build_hanging_aisle_sign():
    with AssetCollection("hanging_aisle_sign") as ac:
        ac.root = origin_empty()
        cylinder("rod_L", 0.01, 1.0, (-0.2, 0, 0.5), material="STEEL_GREY_DARK")
        cylinder("rod_R", 0.01, 1.0, (0.2, 0, 0.5), material="STEEL_GREY_DARK")
        obj = box("sign", (0.8, 0.02, 0.4), (0, 0, 0), material="PLASTIC_BLACK")
        obj["wants_texture"] = True
        obj["texture_id"] = "hanging_aisle_sign"
        obj["fallback_color"] = (0.1, 0.1, 0.1, 1.0)

# ===========================================================================
# Tier 2: 3D Proxy Objects
# ===========================================================================

@register_dressing("counter_wire_rack")
def build_counter_wire_rack():
    with AssetCollection("counter_wire_rack") as ac:
        ac.root = origin_empty()
        cylinder("frame_L", 0.005, 0.5, (-0.2, 0, 0.25), material="STEEL_GREY_DARK")
        cylinder("frame_R", 0.005, 0.5, (0.2, 0, 0.25), material="STEEL_GREY_DARK")
        box("base_bar", (0.4, 0.2, 0.01), (0, 0, 0.005), material="STEEL_GREY_DARK")
        for z in [0.15, 0.35]:
            box(f"shelf_{int(z*100)}", (0.38, 0.18, 0.01), (0, 0, z), material="STEEL_GREY_DARK")
        obj = box("facade", (0.36, 0.01, 0.4), (0, 0.08, 0.3), material="PAPER_WHITE")
        obj["wants_texture"] = True
        obj["texture_id"] = "counter_wire_rack"
        obj["fallback_color"] = (0.9, 0.5, 0.1, 1.0)

@register_dressing("card_display_rack")
def build_card_display_rack():
    with AssetCollection("card_display_rack") as ac:
        ac.root = origin_empty()
        cylinder("base", 0.2, 0.02, (0, 0, 0.01), material="STEEL_GREY_DARK")
        cylinder("pole", 0.02, 1.5, (0, 0, 0.75), material="STEEL_GREY_DARK")
        spinner = box("spinner", (0.3, 0.3, 1.0), (0, 0, 0.9), material="PLASTIC_BLACK")
        spinner["wants_texture"] = True
        spinner["texture_id"] = "card_display_rack"
        spinner["fallback_color"] = (0.8, 0.8, 0.8, 1.0)

@register_dressing("slushie_machine")
def build_slushie_machine():
    with AssetCollection("slushie_machine") as ac:
        ac.root = origin_empty()
        box("base", (0.5, 0.4, 0.2), (0, 0, 0.1), material="METAL_BRUSHED_STEEL")
        cylinder("tank_L", 0.1, 0.4, (-0.12, 0, 0.4), material="GLASS_CLEAR")
        cylinder("tank_R", 0.1, 0.4, (0.12, 0, 0.4), material="GLASS_CLEAR")
        core_L = box("slush_core_L", (0.16, 0.16, 0.36), (-0.12, 0, 0.4))
        core_L["custom_color"] = (0.1, 0.3, 0.8, 1.0)
        core_R = box("slush_core_R", (0.16, 0.16, 0.36), (0.12, 0, 0.4))
        core_R["custom_color"] = (0.8, 0.05, 0.05, 1.0)
        box("lever_L", (0.02, 0.1, 0.02), (-0.12, 0.2, 0.22), material="PLASTIC_BLACK")
        box("lever_R", (0.02, 0.1, 0.02), (0.12, 0.2, 0.22), material="PLASTIC_BLACK")
        box("drip_tray", (0.45, 0.15, 0.02), (0, 0.2, 0.21), material="METAL_BRUSHED_STEEL")

@register_dressing("coffee_brewer")
def build_coffee_brewer():
    with AssetCollection("coffee_brewer") as ac:
        ac.root = origin_empty()
        box("body", (0.3, 0.35, 0.6), (0, 0, 0.3), material="METAL_BRUSHED_STEEL")
        box("top_panel", (0.32, 0.37, 0.05), (0, 0, 0.575), material="PLASTIC_BLACK")
        box("basket", (0.2, 0.2, 0.15), (0, 0.05, 0.45), material="PLASTIC_BLACK")
        cylinder("warmer_bottom", 0.1, 0.01, (0, 0.05, 0.01), material="STEEL_GREY_DARK")
        cylinder("warmer_top", 0.1, 0.01, (0, 0.05, 0.55), material="STEEL_GREY_DARK")

@register_dressing("coffee_pot")
def build_coffee_pot():
    with AssetCollection("coffee_pot") as ac:
        ac.root = origin_empty()
        cylinder("carafe", 0.09, 0.18, (0, 0, 0.09), material="GLASS_CLEAR")
        liquid = cylinder("liquid", 0.088, 0.1, (0, 0, 0.05))
        liquid["custom_color"] = (0.2, 0.1, 0.05, 1.0)
        box("handle", (0.02, 0.08, 0.12), (0, -0.11, 0.12), material="PLASTIC_BLACK")
        cylinder("lid", 0.095, 0.01, (0, 0, 0.185), material="PLASTIC_BLACK")

@register_dressing("donut_display_case")
def build_donut_display_case():
    with AssetCollection("donut_display_case") as ac:
        ac.root = origin_empty()
        box("base", (0.6, 0.4, 0.05), (0, 0, 0.025), material="METAL_BRUSHED_STEEL")
        box("top_glass", (0.6, 0.3, 0.01), (0, -0.05, 0.5), material="GLASS_CLEAR")
        box("back_glass", (0.6, 0.01, 0.45), (0, -0.2, 0.275), material="GLASS_CLEAR")
        box("front_glass", (0.6, 0.01, 0.5), (0, 0.1, 0.275), rotation=(20, 0, 0), material="GLASS_CLEAR")
        for z in [0.2, 0.35]:
            box(f"shelf_{int(z*100)}", (0.58, 0.32, 0.01), (0, -0.02, z), material="GLASS_CLEAR")
        # Two shelves with donuts (lower and upper)
        obj_lo = box("donut_facade_lower", (0.56, 0.18, 0.01), (0, -0.10, 0.125), material="PAPER_WHITE")
        obj_lo["wants_texture"] = True
        obj_lo["texture_id"] = "donut_display_case"
        obj_lo["fallback_color"] = (0.8, 0.6, 0.4, 1.0)

        obj_hi = box("donut_facade_upper", (0.56, 0.18, 0.01), (0, -0.10, 0.275), material="PAPER_WHITE")
        obj_hi["wants_texture"] = True
        obj_hi["texture_id"] = "donut_display_case"
        obj_hi["fallback_color"] = (0.8, 0.6, 0.4, 1.0)

@register_dressing("ice_bag_bin_outdoor")
def build_ice_bag_bin_outdoor():
    with AssetCollection("ice_bag_bin_outdoor") as ac:
        ac.root = origin_empty()
        box("body", (1.2, 0.8, 0.8), (0, 0, 0.4), material="METAL_BRUSHED_STEEL")
        box("slanted_lid", (1.1, 0.6, 0.05), (0, -0.05, 0.85), rotation=(-25, 0, 0), material="METAL_BRUSHED_STEEL")
        obj = box("sign", (0.9, 0.01, 0.4), (0, 0.405, 0.4), material="PAPER_WHITE")
        obj["wants_texture"] = True
        obj["texture_id"] = "ice_bag_bin_outdoor"
        obj["fallback_color"] = (0.9, 0.9, 1.0, 1.0)

@register_dressing("checkout_divider_bar")
def build_checkout_divider_bar():
    with AssetCollection("checkout_divider_bar") as ac:
        ac.root = origin_empty()
        box("bar", (0.03, 0.3, 0.03), (0, 0, 0.015), material="PLASTIC_BLACK")

@register_dressing("atm_machine")
def build_atm_machine():
    with AssetCollection("atm_machine") as ac:
        ac.root = origin_empty()
        box("body", (0.6, 0.6, 1.8), (0, 0, 0.9), material="STEEL_GREY_DARK")
        facade = box("front_facade", (0.6, 0.01, 1.8), (0, -0.301, 0.9), material="PAPER_WHITE")
        facade["wants_texture"] = True
        facade["texture_id"] = "atm_machine"
        facade["fallback_color"] = (0.1, 0.6, 0.3, 1.0)

@register_dressing("gumball_machine")
def build_gumball_machine():
    with AssetCollection("gumball_machine") as ac:
        ac.root = origin_empty()
        cylinder("base", 0.18, 0.04, (0, 0, 0.02), material="STEEL_GREY_DARK")
        pole = cylinder("pole", 0.03, 0.6, (0, 0, 0.34))
        pole["custom_color"] = (0.8, 0.05, 0.05, 1.0)
        mech = box("mech", (0.2, 0.2, 0.2), (0, 0, 0.74))
        mech["custom_color"] = (0.8, 0.05, 0.05, 1.0)
        sphere("globe", 0.16, (0, 0, 0.96), material="GLASS_CLEAR")
        balls = cylinder("gumballs", 0.14, 0.2, (0, 0, 0.94))
        balls["custom_color"] = (0.9, 0.7, 0.1, 1.0)

# ===========================================================================
# Tier 3: Hero Props
# ===========================================================================

@register_dressing("cash_register_modern")
def build_cash_register_modern():
    with AssetCollection("cash_register_modern") as ac:
        ac.root = origin_empty()
        box("drawer", (0.45, 0.45, 0.12), (0, 0, 0.06), material="STEEL_GREY_DARK")
        cylinder("neck", 0.02, 0.15, (0, 0.05, 0.195), material="PLASTIC_BLACK")
        box("screen", (0.35, 0.03, 0.25), (0, 0.02, 0.28), rotation=(-25, 0, 0), material="PLASTIC_BLACK")
        obj = box("screen_display", (0.33, 0.01, 0.23), (0, 0.0, 0.28), rotation=(-25, 0, 0), material="PAPER_WHITE")
        obj["wants_texture"] = True
        obj["texture_id"] = "cash_register_screen"
        obj["fallback_color"] = (0.1, 0.4, 0.7, 1.0)
        box("cust_display", (0.18, 0.04, 0.06), (0, -0.1, 0.18), material="PLASTIC_BLACK")

@register_dressing("cctv_camera")
def build_cctv_camera():
    with AssetCollection("cctv_camera") as ac:
        ac.root = origin_empty()
        cylinder("mount", 0.08, 0.02, (0, 0, -0.01), material="PLASTIC_BLACK")
        sphere("dome", 0.06, (0, 0, -0.05), material="GLASS_CLEAR")
        cylinder("lens", 0.03, 0.05, (0, 0, -0.04), material="PLASTIC_BLACK")

@register_dressing("shopping_basket")
def build_shopping_basket():
    with AssetCollection("shopping_basket") as ac:
        ac.root = origin_empty()
        box("base", (0.45, 0.3, 0.02), (0, 0, 0.01), material="PLASTIC_BLACK")
        for sx in (-1, +1):
            box(f"side_X_{'L' if sx<0 else 'R'}", (0.02, 0.3, 0.22), (sx * 0.215, 0, 0.12), material="PLASTIC_BLACK")
        for sy in (-1, +1):
            box(f"side_Y_{'S' if sy<0 else 'N'}", (0.45, 0.02, 0.22), (0, sy * 0.14, 0.12), material="PLASTIC_BLACK")
        handle = box("handle", (0.43, 0.02, 0.02), (0, 0, 0.24))
        handle["custom_color"] = (0.8, 0.05, 0.05, 1.0)

@register_dressing("shopping_basket_stack")
def build_shopping_basket_stack():
    with AssetCollection("shopping_basket_stack") as ac:
        ac.root = origin_empty()
        box("stand_base", (0.5, 0.35, 0.05), (0, 0, 0.025), material="STEEL_GREY_DARK")
        for sx in (-1, +1):
            cylinder(f"guide_{'L' if sx<0 else 'R'}", 0.01, 0.8, (sx * 0.23, 0, 0.425), material="STEEL_GREY_DARK")
        for i in range(6):
            z = 0.08 + i * 0.08
            basket_block = box(f"basket_block_{i}", (0.45, 0.3, 0.12), (0, 0, z))
            basket_block["custom_color"] = (0.8, 0.05, 0.05, 1.0)
            facade = box(f"basket_facade_{i}", (0.45, 0.01, 0.12), (0, 0.151, z), material="PAPER_WHITE")
            facade["wants_texture"] = True
            facade["texture_id"] = "shopping_basket_front"
            facade["fallback_color"] = (0.8, 0.05, 0.05, 1.0)

@register_dressing("trash_can_indoor")
def build_trash_can_indoor():
    with AssetCollection("trash_can_indoor") as ac:
        ac.root = origin_empty()
        cylinder("bin", 0.22, 0.75, (0, 0, 0.375), material="PLASTIC_BLACK")
        cylinder("lid_ring", 0.23, 0.05, (0, 0, 0.775), material="PLASTIC_BLACK")
        cylinder("lid_cover", 0.15, 0.01, (0, 0, 0.80), material="PLASTIC_BLACK")

@register_dressing("wet_floor_sign")
def build_wet_floor_sign():
    with AssetCollection("wet_floor_sign") as ac:
        ac.root = origin_empty()
        sign_L = box("board_L", (0.3, 0.02, 0.65), (-0.1, 0, 0.32), rotation=(0, 15, 0))
        sign_R = box("board_R", (0.3, 0.02, 0.65), (0.1, 0, 0.32), rotation=(0, -15, 0))
        sign_L["custom_color"] = (0.9, 0.85, 0.05, 1.0)
        sign_R["custom_color"] = (0.9, 0.85, 0.05, 1.0)
        obj = box("label_facade", (0.24, 0.01, 0.4), (-0.11, 0.01, 0.32), rotation=(0, 15, 0), material="PAPER_WHITE")
        obj["wants_texture"] = True
        obj["texture_id"] = "wet_floor_sign"
        obj["fallback_color"] = (0.9, 0.85, 0.05, 1.0)

@register_dressing("security_mirror_convex")
def build_security_mirror_convex():
    with AssetCollection("security_mirror_convex") as ac:
        ac.root = origin_empty()
        box("mount", (0.05, 0.15, 0.05), (0, -0.1, 0), material="STEEL_GREY_DARK")
        cylinder("casing", 0.3, 0.05, (0, 0, 0), rotation=(90, 20, 0), material="PLASTIC_BLACK")
        mirror = cylinder("mirror", 0.28, 0.01, (0, 0.025, 0), rotation=(90, 20, 0), material="METAL_BRUSHED_STEEL")
        mirror["custom_color"] = (0.8, 0.8, 0.85, 1.0)

# ===========================================================================
# Registry
# ===========================================================================


# Re-export for backward compatibility
from registry import DRESSING_BUILDERS  # noqa: E402, F811
