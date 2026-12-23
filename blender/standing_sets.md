https://claude.ai/chat/fb8cd235-ca39-4511-a907-55c4a4824051

Here's the consolidated list with the additions, the residential/procedural rebalance, and the wave sequencing. Total comes out to about 35 sets — but only the first wave needs to ship before you start shooting.

## Wave 1 — Micro-drama core (6 sets)

The highest-leverage beats. Six sets that unlock a large fraction of micro-drama scripts.

- **House Living Room** — couch, armchair, coffee table, TV; the standard family / couples confrontation space
- **House Kitchen** — island or table; meal-prep beats, late-night confrontations
- **House Bedroom** — bed, nightstand, dresser; intimate and vulnerable scenes
- **Restaurant Booth** — booth, table, candlelight palette; the date / breakup / clandestine-meeting standard
- **Front Porch & Driveway** — door, porch, small front yard; the unexpected-visit beat
- **Hotel Room** — king bed, heavy curtains, bedside lamp; rendezvous and reveals (intentionally distinct from House Bedroom)

## Wave 2 — Residential fill + procedural workhorses (8 sets)

Finishes the house and unlocks procedural-drama coverage.

**House (continued)**

- Bathroom — vulnerability beats, mirror confrontations
- Hallway + Foyer — combined as one set; transitional and arrival beats
- Dining Room — formal-meal scenes, family-dinner tension

**Police**

- Detective's Bullpen — desks, evidence boards, fluorescent overheads
- Interrogation Room — table, two chairs, one-way mirror wall
- Viewing Room — observation side of the one-way mirror

**Hospital**

- Single Patient Room — bed, IV stand, monitor, visitor chair
- Nurses' Station + Corridor — combined; the workhorse hospital location

## Wave 3 — Specialized sets (~23 sets)

Everything else, grouped by genre cluster. Build only what your scripts call for.

**Police (cont.)**

- Captain's Office
- Holding Cell
- Jail Cells block?
- Waiting Room

**Hospital (cont.)**

- Double Patient Room
- ER Waiting Room

**Courtroom**

- Main Courtroom — judge's bench, witness stand, jury box, counsel tables, gallery
- Judge's Chambers

**Office**

- Open Floor + Cubicles (4 cubicles, enclosed walls)
- Executive Office
- Conference Room
- Break Room / Kitchenette
- Reception / Waiting room

**Hospitality**

- Tavern — bar, back-bar alcohol display, barstools, two cafe tables with chairs
- Diner — counter with stools, vinyl booths

**Confined-space confrontation**

- Elevator
- Parking Lot / Garage

**Carceral** (split for clarity)

- Prison Solitary Cell
- Prison Cell (with bars)
- Prison Visitation Room — real prison telephones, multiple entrance doors for prisoner / visitor, glass-divided phone booth conversations
- Psych Ward Observation Room — padded room, observation window, institutional-medical palette

**Bespoke / heavy**

- Apartment — single urban-loft set; exposed brick, fire escape, open plan with bedroom alcove
- Warehouse — rusted corrugated metal punctured by light shafts, steel barrels, tires, drivable interior
- Airplane Cabin — passenger rows, overhead window lighting

## Notes on the changes

A few things worth flagging that aren't obvious from the list alone.

The **Apartment is one set, not four**. The House already covers residential rooms; the Apartment's job is to look like a different _kind_ of dwelling — urban, single-occupant, loft architecture — not to replicate domestic life at smaller scale. Building it as one open-plan loft saves you four set-builds and gives you a visually distinct location.

**Hallway + Foyer is combined** because they typically appear in the same shot, and the "step inside" transition is one of the more useful free beats you can get from a combined build.

**Carceral is now two visual languages.** Prison (concrete, bars, fluorescent harshness, blue-grey palette) and Psych Ward (institutional pale green, padded surfaces, observation windows). Same dramatic function but distinguishable on screen within a beat — important because viewers shouldn't have to guess which one they're in.

The **new additions** vs. your original list are: Restaurant Booth, Front Porch & Driveway, Hotel Room, Diner, Elevator, Parking Lot / Garage, Hospital ER Waiting Room, Office Break Room, House Foyer. Each earns its place by covering a beat the original list couldn't reach with substitutions.

## On where to start

If you want a Wave 0 — a single benchmark set to validate the full pipeline before committing to 35 — build the **Warehouse** first despite its Wave 3 placement. The corrugated-metal-with-light-shafts geometry gives the structural conditioning pass strong directional information, which is the best stress-test of how NB2 styles your output. If the warehouse renders well end-to-end, the simpler interior sets will too. If it doesn't, you'll know early what your pipeline can and can't carry — before you've sunk authoring time into a dozen sets that might need rework.

====
https://www.filmstudiola.com/

-Grocery Store / Convenience Store - Gray color modern style. It features units of double side gondola shelves and end units. There is another units of single side shelves on the wall. Single door commercial refrigerators. There is also an ice cream display freezer and a reception desk with cigarette cabinet walls.

-Office: Reception/Waiting room; elevators lead to glass door to enter reception.

-Elevator and hallway: hallway at each end your can turn left and right (this gives characters a way to walk to the elevators and a way to get out of sight when leaving the elevators). few doors along the hallway.

-Coffee shop - starbucks layout. features an open layout designed to guide customers smoothly from the entrance to the main ordering counter and pastry display. Adjacent to the register is the hand-off plane, a designated pick-up area positioned near the espresso machines where baristas craft the beverages. The rest of the floor plan is dedicated to a mix of seating options, including long communal tables, smaller two-seater setups, and comfortable armchairs, often accented by retail shelving for coffee beans and merchandise.

Nursing station: add double doors at one end of hallway; add corridors at the end of the other end of the hallway to allow characters to turn the corners and go out of view.

Classroom

Family home: https://www.capitalarts.com/family-home

Private Executive Jet: https://www.thevillaserena.com/executive-jet-standing-set-for-filming.asp

Subway train car: https://www.thevillaserena.com/subway-car-standing-set.asp

Cashier in store

=====

Strong remaining candidates (~11 sets):

-diner — booth + counter + grill, classic Americana
-apartment_loft — modern young-urban dwelling
-prison_cell — bunk + toilet + bars
-hospital_or — surgical theater
-tavern — bar + tables, English/colonial vibe
-elevator — small enclosed trapped-conversation set
-records_room — long shelves, archival/investigation
-briefing_room — long table + projector, team-meeting set
-prison_visiting — glass-divided phone booth conversations
-locker_room — sports/police/military informal space
-psych_ward_observation — medical/horror dual-purpose

Library

Night club

Court Hallways

-Morgue

====
Nano Banana image prompt guidance:

```
PRESERVE INPUT IMAGE GEOMETRY EXACTLY. Do not move, rotate, scale, or remove any objects. Apply materials, lighting, reflections, and small dressing items only.
```

Full restaurant (restaurant_main):
- back: floor to ceiling_windows.
- right: mahogany bar.
- left: framed oil paintings and door to kitchen
- front: entrance and maitre'd
- center: rows of square tables and chairs

---

## Action Zone Tags & Blocking Pattern Integration

Each `action_zone()` in `standing_set_builders.py` has an `archetype_tags`
list that describes what kind of blocking the zone supports. These tags
are extracted into `standing_sets_catalog.json` and used to match
archetypes to zones.

### How Tags Enable Matching

When the render pipeline receives a standing set + archetype combination,
the `BlockingPatternMatcher` (LLM-based on the TypeScript side, or
deterministic tag intersection on the Python side) assigns each actor
slot to a zone where the tag overlap is highest:

```
ACTOR_A.zone_tags = ["seated", "two_shot_seated", "dining_conversation"]
table_seat_N_zone.archetype_tags = ["single_close", "two_shot_seated", "dining_conversation"]
→ overlap = {"two_shot_seated", "dining_conversation"} → score = 2 ✓
```

### Tag Naming Conventions

- Describe **what an actor can do** at the zone, not what furniture is there
- Use the patterns: `single_seated`, `two_shot_seated`, `single_standing`
- Add interaction tags: `dining_conversation`, `face_to_face_OTS_2P`
- Add dramatic tags: `the_bourbon_alone_pose`, `backlit_silhouette`