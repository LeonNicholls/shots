# Specification: car_2p_one_outside_at_window Archetype

## Overview
Create a new Blender scene archetype named `car_2p_one_outside_at_window`. This archetype models a two-person interaction where one character is seated inside a vehicle (driver) and the other is standing outside, leaning down to talk through the window (e.g., traffic stop, drive-by chat).

## Functional Requirements
1.  **Archetype Implementation:** Create the archetype generator script in `blender/archetypes/` (e.g., `car_2p_one_outside_at_window.py`).
2.  **Asset Addition:**
    *   Create and add a specific new car/vehicle proxy asset in `blender/asset_builders_added.py`.
    *   Ensure the asset is incorporated into `blender/props_library.manifest.json` by running `blender/props_library_builder.py`.
3.  **Character Placement & Posture:**
    *   Place Actor A inside the vehicle (seated).
    *   Place Actor B outside the vehicle (standing).
    *   Implement **Custom Pose Logic** within the script to physically pose Actor B so they are leaning down toward the driver's window.
4.  **Camera Array:** Implement the following smart camera setups:
    *   **Heavily Asymmetric OTS:** One looking down at the seated driver, one looking up at the standing actor.
    *   **True POV Shots:** Exact line-of-sight from each actor.
    *   **Profile / 2-Shot:** A perpendicular wide or medium shot showing the spatial relationship and the window barrier.
    *   **Establishing Wide:** Capturing the whole vehicle and the standing actor.
5.  **Registry Integration:** Update `blender/archetypes/__init__.py` to export the new archetype.

## Non-Functional Requirements
*   Adhere to existing smart helper patterns (`seat_actor`, `stand_actor`, `add_ots_pair_smart`) and adjust them for the steep vertical angle.
*   Ensure the generated `source.py` output passes structural integrity tests.