"""
standing_sets/wooden_pallet.py
==============================
Standing set builder for wooden_pallet.
"""

from math import radians
from mathutils import Vector
import bpy

from asset_dsl import (
    AssetCollection,
    box, cylinder, cone, sphere, torus, plane,
    origin_empty,
)
from registry import register_set
from ._common import *


@register_set("wooden_pallet")
def build_wooden_pallet():
    """Standard 1.20 × 1.00 m wooden pallet, lying flat. Origin at
    floor center; deck surface at z = 0.14 m.

    To lean a pallet against a wall, set rotation_euler at spawn time
    (e.g. rotate 80° about X to lean against a north wall).

    Snaps:
      top    — deck surface
      bottom — floor
    """
    with AssetCollection("wooden_pallet") as ac:
        ac.root = origin_empty()
        W, D, H = 1.20, 1.00, 0.14

        # Three bottom stringers running along Y (the load-bearing axis)
        stringer_w = 0.10
        stringer_h = 0.10
        for i, x in enumerate(
                [-W / 2 + stringer_w / 2, 0, +W / 2 - stringer_w / 2]):
            box(f"stringer_{i}", (stringer_w, D, stringer_h),
                (x, 0, stringer_h / 2),
                material="WOOD_PALE")

        # Top deck boards — 5 boards across D
        deck_t = 0.02
        deck_z = stringer_h + deck_t / 2
        n_boards = 5
        board_d = (D - 0.10) / n_boards
        for i in range(n_boards):
            y = -D / 2 + 0.05 + (i + 0.5) * board_d
            box(f"deck_{i}", (W, board_d - 0.02, deck_t),
                (0, y, deck_z),
                material="WOOD_PALE")

        # Bottom deck — 3 sparse boards
        bot_t = 0.02
        for i, y in enumerate([-D / 2 + 0.10, 0, +D / 2 - 0.10]):
            box(f"bot_{i}", (W, 0.12, bot_t),
                (0, y, bot_t / 2),
                material="WOOD_PALE")

        ac.snap("top", (0, 0, H))
        ac.snap("bottom", (0, 0, 0))
