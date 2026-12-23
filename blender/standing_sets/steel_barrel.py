"""
standing_sets/steel_barrel.py
=============================
Standing set builder for steel_barrel.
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


@register_set("steel_barrel")
def build_steel_barrel():
    """55-gallon steel drum. Origin at floor center, lid at z = 0.88 m.

    Snaps:
      top    — lid surface (for placing things on)
      bottom — floor (for stacking another barrel under it)
    """
    with AssetCollection("steel_barrel") as ac:
        ac.root = origin_empty()
        R = 0.30        # ~595 mm diameter (standard 55-gal drum)
        H = 0.88        # standard 55-gal drum height
        # Body and rolling hoops in the iconic industrial blue.
        cylinder("body", R, H, (0, 0, H / 2), segments=24,
                 smooth=True,
                 material="STEEL_BLUE_DRUM")
        cylinder("hoop_top", R + 0.015, 0.04,
                 (0, 0, H - 0.04), segments=24,
                 smooth=True,
                 material="STEEL_GREY_DARK")
        cylinder("hoop_bot", R + 0.015, 0.04,
                 (0, 0, 0.02), segments=24,
                 smooth=True,
                 material="STEEL_GREY_DARK")
        # Two filler caps on top — large bung and small vent
        cylinder("cap_large", 0.04, 0.02,
                 (+0.12, 0, H + 0.005), segments=12,
                 material="STEEL_GREY_DARK")
        cylinder("cap_small", 0.025, 0.02,
                 (-0.12, 0, H + 0.005), segments=12,
                 material="STEEL_GREY_DARK")
        ac.snap("top", (0, 0, H + 0.02))
        ac.snap("bottom", (0, 0, 0))
