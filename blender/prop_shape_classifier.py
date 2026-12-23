"""
prop_shape_classifier.py
========================

Keyword-based shape classifier to map prop IDs and text prompts to geometric
primitive shapes. This provides deterministic, fast, and local proxy geometry
generation without relying on external LLM calls.
"""

import re
from typing import Tuple, Dict, Any

# Shape definitions with generator types and default dimensions (width, depth, height)
SHAPES = {
    "cylinder":     {"generator": "cylinder",  "default_dims": (0.04, 0.04, 0.12)},  # cups, jars, bottles, cans (radius=0.04, depth=0.12)
    "flat_rect":    {"generator": "box",       "default_dims": (0.15, 0.10, 0.005)}, # bills, papers, cards, photos
    "thin_box":     {"generator": "box",       "default_dims": (0.22, 0.15, 0.03)},  # books, folders, clipboards
    "disk":         {"generator": "cylinder",  "default_dims": (0.02, 0.02, 0.005)}, # coins, coasters, medals (radius=0.02, depth=0.005)
    "sphere":       {"generator": "uv_sphere", "default_dims": (0.05, 0.05, 0.05)},  # balls, fruit, grenades (radius=0.05)
    "tall_box":     {"generator": "box",       "default_dims": (0.08, 0.08, 0.20)},  # phones, remotes, radios
    "wide_box":     {"generator": "box",       "default_dims": (0.30, 0.20, 0.08)},  # boxes, crates, bags
    "vessel":       {"generator": "cylinder",  "default_dims": (0.04, 0.04, 0.10)},  # mugs, glasses, cups (legacy)
    "small_object": {"generator": "box",       "default_dims": (0.07, 0.07, 0.04)},  # generic catch-all
}

# Keyword rules ordered to prioritize more specific structures over generic materials
KEYWORD_RULES = [
    # Books, folders, clipboards first
    (["book", "folder", "clipboard", "binder", "notebook", "magazine", "menu", "tablet"], "thin_box"),
    # Large boxes, bags
    (["box", "crate", "bag", "briefcase", "suitcase", "purse", "backpack", "toolbox"], "wide_box"),
    # Phones, remotes, devices
    (["phone", "smartphone", "remote", "radio", "walkie", "flashlight", "knife", "gun", "pistol"], "tall_box"),
    # Containers (jars, cups, bottles)
    (["jar", "bottle", "can", "cup", "mug", "glass", "vase", "cylinder", "tube", "thermos"], "cylinder"),
    # Paper-thin items
    (["bill", "dollar", "money", "cash", "note", "receipt", "ticket", "letter", "paper", "certificate"], "flat_rect"),
    # Flat circular items
    (["coin", "penny", "nickel", "dime", "quarter", "change", "medal", "token", "coaster", "plate", "dish", "tray", "platter", "saucer", "frisbee"], "disk"),
    # Spherical items
    (["ball", "baseball", "basketball", "apple", "orange", "globe", "grenade", "sphere", "orb"], "sphere"),
]

def classify_prop_shape(prop_id: str, prop_prompt: str = "") -> str:
    """Return the shape key for a prop based on keyword matching of the ID and prompt.
    
    Defaults to 'small_object' if no keywords match.
    """
    text = f"{prop_id} {prop_prompt}".lower().replace("_", " ").replace("-", " ")
    
    for keywords, shape in KEYWORD_RULES:
        for kw in keywords:
            # Use regex to match the keyword as a whole word, optionally ending with 's' or 'es'
            pattern = rf"\b{re.escape(kw)}(?:s|es)?\b"
            if re.search(pattern, text):
                return shape
                
    return "small_object"
