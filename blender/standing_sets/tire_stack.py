"""
standing_sets/tire_stack.py
===========================
Standing set builder for tire_stack.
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


@register_set("tire_stack")
def build_tire_stack():
    """Stack of three rubber tires lying flat. Origin at floor center;
    top of stack at z ≈ 0.66 m.

    Built from torus primitives — see asset_dsl notes about torus
    relying on bpy.ops, which can be sensitive to scene context. If
    multiple tire_stacks build cleanly in the props library run, this
    is fine; if not, the fix is a guard inside asset_dsl.torus that
    re-asserts the active scene context before the operator call.

    Snaps:
      top    — top of the stack (for sitting on, or stacking more)
      bottom — floor
    """
    with AssetCollection("tire_stack") as ac:
        ac.root = origin_empty()
        R_outer = 0.34
        R_inner = 0.20
        torus_major = (R_outer + R_inner) / 2
        torus_minor = (R_outer - R_inner) / 2
        # Spacing between tire centers must equal the cross-section
        # diameter (2 * torus_minor) so they touch without gaps.
        T = 2 * torus_minor
        for i in range(3):
            z = torus_minor + i * T
            torus(f"tire_{i}", torus_major, torus_minor,
                  (0, 0, z), rotation=(0, 0, 0),
                  smooth=True,
                  material="RUBBER_BLACK")
        ac.snap("top", (0, 0, 3 * T))
        ac.snap("bottom", (0, 0, 0))
