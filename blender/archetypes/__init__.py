"""
archetypes
==========

Registry of all archetype seed builders. Each archetype is a module with:
  - META: metadata dict (archetype_id, version, description, num_actors, ...)
  - build(props_lib): function that constructs the seed scene in the
    currently-active Blender scene and returns a template.json-shaped dict.

To add a new archetype:
  1. Create archetypes/<archetype_id>.py with META and build()
  2. Add the import below
  3. Register it in BUILDERS

The registry is keyed by archetype_id. archetype_generator.py dispatches
on the CLI --archetype-id flag.
"""

# --- Tier 1 (8 archetypes) ---
from . import restaurant_2p_table
from . import office_desk_2p
from . import living_room_2p_seated_facing
from . import kitchen_counter_2p
from . import car_2p_front_seats
from . import monologue_solo
from . import bedside_visitor
from . import bar_counter_2p

# --- Tier 2 (10 archetypes) ---
from . import living_room_couch_2p_adjacent
from . import table_seated_3_to_6p
from . import threshold_2p
from . import vertical_separation_2p
from . import bench_park_2p
from . import intercut_phone_2p
from . import hospital_room_3p
from . import interview_table_2p
from . import monologue_solo_outdoor
from . import bedside_intimate
from . import interior_standing_2p
from . import interior_standing_3p

# --- Tier 3 ---
from . import group_around_object
from . import walking_corridor_2p
from . import lecture_hall_speaker
from . import courtroom_witness_stand
from . import crowd_protagonist
from . import elevator_confined_tension
from . import rooftop_edge_confrontation
from . import public_transport_row_seating
from . import mexican_standoff_triangular
from . import bathroom_mirror_psychological
from . import backseat_passengers
from . import couple_in_bed
from . import stairwell_encounter
from . import office_executive_desk
from . import interrogation_room_2p
from . import across_a_counter_2p
from . import therapy_session_2p
from . import car_2p_one_outside_at_window
from . import waiting_room_2p
from . import graveyard_funeral_2p
from . import park_or_field_walking_2p
from . import exterior_parking_lot_2p
from . import alley_or_back_door_2p
from . import building_exterior


BUILDERS = {
    # Tier 1
    restaurant_2p_table.META["archetype_id"]:           restaurant_2p_table,
    office_desk_2p.META["archetype_id"]:                office_desk_2p,
    living_room_2p_seated_facing.META["archetype_id"]:  living_room_2p_seated_facing,
    kitchen_counter_2p.META["archetype_id"]:            kitchen_counter_2p,
    car_2p_front_seats.META["archetype_id"]:            car_2p_front_seats,
    monologue_solo.META["archetype_id"]:                monologue_solo,
    bedside_visitor.META["archetype_id"]:               bedside_visitor,
    bar_counter_2p.META["archetype_id"]:                bar_counter_2p,

    # Tier 2
    living_room_couch_2p_adjacent.META["archetype_id"]: living_room_couch_2p_adjacent,
    table_seated_3_to_6p.META["archetype_id"]:          table_seated_3_to_6p,
    threshold_2p.META["archetype_id"]:                  threshold_2p,
    vertical_separation_2p.META["archetype_id"]:        vertical_separation_2p,
    bench_park_2p.META["archetype_id"]:                 bench_park_2p,
    intercut_phone_2p.META["archetype_id"]:             intercut_phone_2p,
    hospital_room_3p.META["archetype_id"]:              hospital_room_3p,
    interview_table_2p.META["archetype_id"]:            interview_table_2p,
    monologue_solo_outdoor.META["archetype_id"]:        monologue_solo_outdoor,
    bedside_intimate.META["archetype_id"]:              bedside_intimate,
    interior_standing_2p.META["archetype_id"]:          interior_standing_2p,
    interior_standing_3p.META["archetype_id"]:          interior_standing_3p,

    # Tier 3
    group_around_object.META["archetype_id"]:           group_around_object,
    walking_corridor_2p.META["archetype_id"]:           walking_corridor_2p,
    lecture_hall_speaker.META["archetype_id"]:          lecture_hall_speaker,
    courtroom_witness_stand.META["archetype_id"]:       courtroom_witness_stand,
    crowd_protagonist.META["archetype_id"]:             crowd_protagonist,
    elevator_confined_tension.META["archetype_id"]:     elevator_confined_tension,
    rooftop_edge_confrontation.META["archetype_id"]:    rooftop_edge_confrontation,
    public_transport_row_seating.META["archetype_id"]:  public_transport_row_seating,
    mexican_standoff_triangular.META["archetype_id"]:   mexican_standoff_triangular,
    bathroom_mirror_psychological.META["archetype_id"]: bathroom_mirror_psychological,
    backseat_passengers.META["archetype_id"]:           backseat_passengers,
    couple_in_bed.META["archetype_id"]:                 couple_in_bed,
    stairwell_encounter.META["archetype_id"]:           stairwell_encounter,
    office_executive_desk.META["archetype_id"]:         office_executive_desk,
    interrogation_room_2p.META["archetype_id"]:         interrogation_room_2p,
    across_a_counter_2p.META["archetype_id"]:           across_a_counter_2p,
    therapy_session_2p.META["archetype_id"]:            therapy_session_2p,
    car_2p_one_outside_at_window.META["archetype_id"]:  car_2p_one_outside_at_window,
    waiting_room_2p.META["archetype_id"]:               waiting_room_2p,
    graveyard_funeral_2p.META["archetype_id"]:          graveyard_funeral_2p,
    park_or_field_walking_2p.META["archetype_id"]:      park_or_field_walking_2p,
    exterior_parking_lot_2p.META["archetype_id"]:       exterior_parking_lot_2p,
    alley_or_back_door_2p.META["archetype_id"]:         alley_or_back_door_2p,
    building_exterior.META["archetype_id"]:             building_exterior,
}
