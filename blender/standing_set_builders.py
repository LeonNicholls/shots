"""
standing_set_builders.py
========================
Backwards-compatibility shim for standing set builders.
All standing sets are now modularized in blender/standing_sets/.
"""

from registry import STANDING_SET_BUILDERS, register_set
from standing_sets import *
from standing_sets._common import (
    point_light, spot_light, area_light, action_zone,
)

__all__ = ["STANDING_SET_BUILDERS", "register_set"]
