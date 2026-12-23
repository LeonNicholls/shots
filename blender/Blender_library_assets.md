# Blender library assets

https://claude.ai/chat/6aad3b35-2a43-4f81-8caf-ce5fad517842

A few hundred carefully chosen meshes give you 80% of dramatic scene coverage without ever asking Gemini or yourself to model anything. The trick is keeping the library _small and orthogonal_ rather than chasing completeness; every additional asset is a name your pipeline has to know about, a posture/scale/anchor convention to enforce, and a slot in your prompts.

Some principles before the list, because they shape _what makes the cut_:

**Drama lives in interiors and faces.** Action films need vehicles, weapons, set extensions; dramas need rooms, furniture, and the props characters touch with their hands. Skewing the library toward interior dressing pays off disproportionately.

**One asset, multiple readings.** A "wooden chair" placeholder reads convincingly as a kitchen chair, a dining chair, or an interrogation-room chair depending on context — Nano Banana 2 handles the surfacing. So one well-modeled placeholder per _silhouette class_ beats five variants.

**Snap points matter more than detail.** A table needs a clear "top surface" plane; a chair needs a "seat" point where a character lands; a doorway needs a defined threshold. Bake these as named Empties inside each .blend. The scene builder reads them by name and can place a character "in" a chair without you computing offsets.

**Generic > branded.** A "sedan" beats a 1967 Mustang. Specificity comes from the prompt, not the proxy. The proxy's only job is silhouette and footprint.

**Realistic dimensions, always.** Every asset modeled at real-world scale in meters. A doorway is 0.9 × 2.05 m. A dining chair seat is 0.45 m off the floor. This is non-negotiable — wrong scale anywhere in the library propagates into wrong eyelines everywhere downstream.

Here's the list I'd build. I'm grouping by category and noting what the asset is _for_ in dramatic terms — the situations it unlocks — rather than just describing the geometry.

### Furniture (the structural backbone)

This is where most drama happens. You want a small set that covers seated, standing, and reclining staging.

- **Dining table** (rectangular, 1.6 × 0.9 × 0.75 m) — kitchen scenes, restaurants, formal dinners, family arguments. The single highest-leverage asset.
- **Round café table** (0.7 m diameter) — two-shots, intimate restaurants, coffee shops, surveillance scenes.
- **Desk** (1.4 × 0.7 × 0.75 m, with a kneehole cavity) — offices, studies, interrogations, writing scenes. Different silhouette from a dining table; worth a separate asset.
- **Dining chair** (0.45 m seat height, with backrest)
- **Office chair** (0.45 m seat, 5-spoke base, taller back) — distinct silhouette, very common in dramas.
- **Armchair / reading chair** (0.42 m seat, deep)
- **Sofa, 3-seat** (2.0 × 0.9 × 0.85 m)
- **Loveseat, 2-seat** (1.5 × 0.9 × 0.85 m)
- **Bar stool** (0.75 m seat, no back) — bars, kitchen islands, surveillance from windows.
- **Bench** (1.5 × 0.4 × 0.45 m) — parks, transit, churches, lockers, hospital corridors.
- **Bed, queen** (1.6 × 2.0 × 0.55 m, mattress separate so you can put characters on top)
- **Coffee table** (1.0 × 0.5 × 0.45 m)
- **Side table / nightstand** (0.4 × 0.4 × 0.6 m)
- **Bookshelf** (0.8 × 0.3 × 1.8 m, with shelves) — silhouette only; the books are NB2's job.
- **Wardrobe / dresser** (1.0 × 0.5 × 1.7 m)
- **Filing cabinet** (0.4 × 0.6 × 1.3 m) — distinct silhouette from a wardrobe; office scenes.
- **Counter / kitchen island** (a parametric box of correct height — 0.9 m — that doubles as a check-in counter, kitchen island, bar, reception desk)

### Architectural elements

These let you build interiors beyond just the four walls of the room shell.

- **Doorway frame** (0.9 × 2.05 m opening, with a thin frame) — including a "threshold" empty
- **Door, hinged** (a separate plane on hinges so you can open it for a shot)
- **Window** (1.2 × 1.4 m, with a frame and a glass plane, with sill at 1.0 m)
- **Staircase** (a parametric one — N steps × rise × run) — landings, dramatic descents, last-shot exits
- **Railing / banister** (a 1 m segment you can repeat)
- **Interior wall, partial** (1 m × room-height segment for half-walls, kitchen pass-throughs, hospital partitions)
- **Pillar / column** (round, 0.3 m diameter) — restaurants, lobbies, churches; useful for OTS framing where you want a foreground object
- **Fireplace** (1.2 × 0.4 × 1.2 m mantel with a recessed firebox) — surprisingly common in dramas, anchors a room

### Hand props (the things characters touch)

These are small and high-yield. The key question for inclusion: does the character's _interaction_ with the prop drive a shot? If yes, it needs a placeholder so the OpenPose hand position registers correctly.

- **Drinking glass** (cylinder, 0.07 × 0.10 m)
- **Wine glass** (with stem)
- **Coffee mug** (cylinder with handle simplified as a torus)
- **Bottle** (wine bottle silhouette, 0.075 × 0.30 m)
- **Plate** (flat disk, 0.25 m diameter)
- **Cake** (cylinder, 0.16 × 0.10 m) — already in your library
- **Book / closed novel** (rectangular, 0.15 × 0.22 × 0.03 m)
- **Newspaper** (folded plane, 0.3 × 0.4 m)
- **Letter / envelope** (plane, 0.16 × 0.11 m) — already in your library
- **Document stack** (a thin box of papers, 0.21 × 0.297 × 0.02 m)
- **Phone, mobile** (rectangular slab, 0.07 × 0.15 × 0.01 m)
- **Phone, landline** (handset on a base) — period dramas, offices
- **Laptop, open** (two planes hinged at 110°, 0.32 × 0.22 m)
- **Camera / SLR** (rectangular body with a cylindrical lens) — characters as observers
- **Briefcase / handbag** (closed rectangular, two sizes)
- **Backpack** (rounded box with strap suggestion)
- **Cigarette** + **lighter** — small, but their hand positions are extremely diagnostic for character
- **Gun, handgun** (silhouette only) — even dramas have guns; one neutral pistol shape is enough
- **Knife, kitchen** — domestic-violence and dinner-prep scenes both
- **Pen** + **notepad**
- **Keys on ring**
- **Photograph / framed picture** (5×7 plane in a frame) — flashback triggers, "the dead spouse on the mantel"
- **Suitcase, wheeled** — leaving and arriving, two of drama's most common beats

### Vehicles (lean inventory)

You don't need a fleet. Three meshes cover most drama.

- **Sedan** (4.7 × 1.8 × 1.5 m, generic 4-door silhouette) — getting in/out, parked, driving
- **SUV / van** (5.0 × 2.0 × 1.9 m) — distinct silhouette, family scenes
- **Bicycle** (1.7 × 0.6 × 1.0 m)

A "vehicle interior" mesh is _much_ more valuable than the exterior — for in-car dialogue scenes, model just the dashboard + two front seats + steering wheel as a single asset. Characters slot into the seats; cameras frame from outside the windshield, over the shoulder, or from the back seat.

- **Car interior, front** (dashboard + 2 seats + steering wheel + windshield frame, real-scale)

### Outdoor / urban

Smaller set; dramas are mostly indoors.

- **Park bench** (already covered above)
- **Streetlamp / lamppost** (round, 0.15 × 4.5 m with a lamp head)
- **Trash can, public** (cylinder, 0.5 × 1.0 m)
- **Tree, generic deciduous** (a low-poly silhouette — trunk + sphere canopy)
- **Tree, evergreen** (cone canopy)
- **Bush / hedge** (a 1 m cube of suggestion)
- **Mailbox, US-style** (silhouette)
- **Fire hydrant** (silhouette)
- **Bus stop shelter** (frame + bench + roof) — surprisingly useful, distinct silhouette
- **Phone booth / outdoor cabinet** — period and contemporary uses
- **Picnic table**

### Lighting / ambient

These are placeholders for _visible_ light sources — the lamp shows up in frame, but the real lighting is NB2's job.

- **Floor lamp** (cylinder base + thin rod + cone shade, 0.4 × 0.4 × 1.6 m)
- **Table lamp** (smaller version for nightstands and desks)
- **Pendant / chandelier hanging point** (ceiling-anchored, marks where light comes from)
- **Wall sconce** (small wall-mounted box)
- **Candle** + **votive** (already in your library)
- **TV, flatscreen** (flat box, 1.2 × 0.7 × 0.05 m) — also a light-source surrogate
- **Computer monitor** (smaller TV, on a stand)

### Bathroom / kitchen specifics

These come up often enough to justify dedicated assets.

- **Toilet** — bathrooms are a surprisingly common drama setting (vulnerability, illness, hiding)
- **Sink, pedestal**
- **Sink, kitchen** (with a counter and faucet suggestion)
- **Bathtub / shower stall**
- **Refrigerator** (0.7 × 0.7 × 1.8 m)
- **Stove / range** (0.75 × 0.6 × 0.9 m)

### Hospital / clinical (one of drama's most-used environments)

- **Hospital bed** — distinct from a regular bed, head can be raised
- **IV stand**
- **Wheelchair** — mobility states, accessibility
- **Gurney**
- **Exam stool** (small, wheeled)

### Bar / restaurant specifics

- **Bar / counter** (long version of the kitchen island)
- **Booth seat** (L-shaped or paired — the dinner-scene staple)
- **Round restaurant table** (already covered)

### Office / work specifics

- **Conference table, long** (3.0 × 1.2 × 0.75 m)
- **Whiteboard / corkboard** (wall-mounted plane)
- **Cubicle partition** (1.2 × 0.05 × 1.6 m segment)

---

That's roughly 85 assets. If I had to compress to a **starter 30** that covers the genre's most common situations, I'd pick:

dining table, dining chair, office chair, sofa, armchair, bed, nightstand, coffee table, desk, bookshelf, doorway frame, window, bar stool, kitchen counter — _and_ — drinking glass, wine glass, mug, bottle, plate, book, letter, phone (mobile), laptop, gun, keys, framed photo — _and_ — sedan, car interior front, streetlamp, tree.

With those alone you can stage: any kitchen scene, any dinner scene, any office confrontation, any bedroom scene, any car dialogue, any "leaving home" beat, any phone-call scene, any reading-the-letter beat. That's the engine of dramatic cinema.

Two implementation notes that matter when you actually build the library:

**Naming and snap-point conventions live in `asset_registry.json`**, in the same file your characters already register through. Each entry says _what slots the asset has_ (a chair has a `seat` point, a table has `surface` and `corner_NW/NE/SW/SE`, a bed has a `pillow` and `foot`). Then your scene builder grows a small `place_on(asset, "surface", x_offset=0.3, y_offset=0)` helper, and the JSON-to-Blender pipeline can say "put the cake on the table's surface" without computing absolute z.

**Ship them as a single `props_library.blend`** with one collection per asset, rather than 85 separate files. `bpy.data.libraries.load()` against a single library is faster than reopening files, and you can reload a hot-fixed asset without breaking the registry. The asset id is the collection name; the registry says which library file to look in.

The library itself is a project that probably runs alongside the pipeline indefinitely — you'll add 5–10 assets every time you hit a scene that needs something missing, and it'll stabilize at 150–200 over a few seasons of work. Worth treating it as its own repo with its own CI that just opens the .blend in headless Blender and validates that every asset has the expected snap-point empties.

The architecture for this is worth getting right _once_ because you'll be adding to the library forever. Three pieces, each tiny:

1. **A small DSL** — one Python module of helpers (`box`, `cylinder`, `composite`, `snap_point`) that every asset builder uses. Asset functions stay short and read like specifications, not modeling code.
2. **One asset function per asset** — pure functions that build geometry into a fresh Collection and return it. No globals, no side effects beyond their own collection.
3. **One driver script** — iterates the registered builders, builds each into its own collection, drops snap-point Empties, and saves them all into a single `props_library.blend` ready for `bpy.data.libraries.load()`.

The convention I'd commit to for snap points: every snap point is a child Empty under the asset's root, named `snap_<name>`, with its location in _asset-local space_. Empties are 5cm `PLAIN_AXES` so they're visible but unobtrusive. The runtime side gets one helper:

```python
def get_snap(asset_collection, name) -> Vector:  # in world space
```

That's the entire contract. Asset functions don't need to know what the runtime does with the snap points; the runtime doesn't need to know how the asset is built.

Here's the implementation. I'm shipping the full **Starter 30** plus a handful from the broader list that exercise every snap-point pattern (multi-seat sofa, parametric staircase, hinged door, vehicle interior). The remaining ~55 are then mechanical to add — same patterns, half a screen of code each.And one last piece — the runtime helper the scene builder will use to consume the library. Small enough to live in the same file as `pose_retarget` later, but worth seeing on its own:Build the library with:

```
/home/leon/blender-5.2.0-linux-x64/blender --background --factory-startup --python props_library_builder.py -- \
    --out props_library.blend \
    --manifest props_library.manifest.json
```

You'll get one `.blend` containing 39 collections (one per asset) and a manifest JSON listing every asset and its snap points. The library is the only file that needs to ship with your pipeline; individual asset Python is build-time only.

A few engineering points worth being deliberate about:

**Adding an asset is a four-line operation.** Write the function, add the entry to `BUILDERS`, run the driver. The `AssetCollection` context manager handles all the bookkeeping — fresh collection, object routing, parenting, snap-point empties — so a new asset like `build_toilet()` is genuinely 8–12 lines of geometry plus one or two snap calls. The friction is low enough that you'll actually keep adding to the library instead of letting it stagnate.

**Snap points are first-class.** Every asset declares its anchor inventory through `ac.snap()`, and the driver emits them into the manifest so downstream tools (especially the Gemini-driven scene planner from the PRD) can read the manifest and _know_ that a `dining_table` has `seat_N1, seat_N2, seat_S1, seat_S2, seat_E, seat_W, surface, corner_NE, corner_NW, corner_SE, corner_SW`. That manifest is what lets you say "place SARAH at `dining_table_01.seat_N2`" instead of computing offsets by hand — and it's what lets Gemini's structured-output mode emit valid scene specs without making up coordinates.

**The DSL stops just short of being clever.** No constraints, no parametric drivers, no modifiers — just primitives and parenting. This is deliberate. Blender's higher-level features (Geometry Nodes, drivers, addon-dependent operators) are version-fragile and break headless builds in subtle ways. Boring primitives at known meter dimensions will still build correctly five Blender versions from now.

**The `torus()` helper uses `bpy.ops.mesh.primitive_torus_add`** rather than a pure-bmesh path because bmesh has no torus operator. That's the only `bpy.ops` call in the whole DSL — it works headlessly because the operator has no context dependency in this mode. If you ever do start hitting headless context errors on torus creation, swap it for a hand-built ring of vertices via `bmesh.ops.spin`.

**The manifest doubles as a contract test.** Because the manifest captures snap-point names and counts, you can diff it across library rebuilds and detect accidental schema drift — "the dining table used to have a `seat_W` snap point and now it doesn't" shows up as a one-line PR diff. Worth wiring into CI once the pipeline matures.

Two assets I'd flag as needing iteration once you actually use them:

- **`door_leaf` and `doorway`** are designed to compose: spawn a doorway, spawn a door leaf, parent the leaf to the doorway's `hinge_L` snap point, set the leaf's z-rotation between 0° (closed) and 90° (open). Worth verifying with a test scene before you commit to the convention.
- **`laptop`'s lid rotation** uses Euler degrees in `box(rotation=...)`, which is a pre-rotation applied during construction. That's fine for a static placeholder but if you ever want an animated open-close, refactor the lid into its own sub-asset hinged at the back edge (same pattern as `door_leaf`).

The remaining ~50 items from the previous list (toilet, sink, refrigerator, hospital bed, conference table, briefcase, etc.) follow the exact same pattern. I'd add them in batches as you hit scenes that need them — that way you discover the right snap-point inventory empirically rather than guessing it up front.

```
$ /home/leon/Downloads/blender-5.1.1-linux-x64/blender --background --factory-startup --python props_library_builder.py -- \
    --out props_library.blend \
    --manifest props_library.manifest.json
Blender 5.1.1 (hash b70da489d7f4 built 2026-04-14 01:31:31)
Building props library — 112 assets
  [ok] dining_table: 6 objects, 11 snap points
  [ok] square_table: 6 objects, 9 snap points
  [ok] round_cafe_table: 4 objects, 3 snap points
  [ok] desk: 4 objects, 5 snap points
  [ok] dining_chair: 7 objects, 2 snap points
  [ok] office_chair: 11 objects, 2 snap points
  [ok] armchair: 6 objects, 2 snap points
  [ok] sofa_3seat: 6 objects, 6 snap points
  [ok] loveseat: 6 objects, 2 snap points
  [ok] bar_stool: 5 objects, 1 snap points
  [ok] bench: 4 objects, 3 snap points
  [ok] bed_queen: 5 objects, 5 snap points
  [ok] coffee_table: 6 objects, 1 snap points
  [ok] nightstand: 2 objects, 1 snap points
  [ok] bookshelf: 10 objects, 4 snap points
  [ok] wardrobe: 6 objects, 2 snap points
  [ok] filing_cabinet: 10 objects, 2 snap points
  [ok] kitchen_counter: 3 objects, 3 snap points
  [ok] doorway: 6 objects, 3 snap points
  [ok] door_leaf: 3 objects, 2 snap points
  [ok] window: 6 objects, 2 snap points
  [ok] staircase: 15 objects, 3 snap points
  [ok] railing: 8 objects, 2 snap points
  [ok] wall_partial: 3 objects, 3 snap points
  [ok] pillar: 4 objects, 1 snap points
  [ok] fireplace: 4 objects, 3 snap points
  [ok] drinking_glass: 2 objects, 3 snap points
  [ok] wine_glass: 4 objects, 3 snap points
  [ok] coffee_mug: 3 objects, 3 snap points
  [ok] bottle: 5 objects, 3 snap points
  [ok] plate: 2 objects, 1 snap points
  [ok] cake: 2 objects, 2 snap points
  [ok] book: 2 objects, 3 snap points
  [ok] newspaper: 3 objects, 3 snap points
  [ok] letter_envelope: 2 objects, 3 snap points
  [ok] document_stack: 2 objects, 3 snap points
  [ok] phone_mobile: 2 objects, 3 snap points
  [ok] phone_landline: 7 objects, 3 snap points
  [ok] laptop: 3 objects, 3 snap points
  [ok] camera_slr: 5 objects, 4 snap points
  [ok] handgun: 4 objects, 2 snap points
  [ok] knife_kitchen: 4 objects, 3 snap points
  [ok] briefcase: 7 objects, 3 snap points
  [ok] handbag: 4 objects, 3 snap points
  [ok] backpack: 6 objects, 3 snap points
  [ok] cigarette: 3 objects, 3 snap points
  [ok] lighter: 4 objects, 3 snap points
  [ok] pen: 4 objects, 3 snap points
  [ok] notepad: 3 objects, 3 snap points
  [ok] keys_on_ring: 4 objects, 2 snap points
  [ok] framed_photo: 3 objects, 2 snap points
  [ok] suitcase_wheeled: 8 objects, 3 snap points
  [ok] sedan: 7 objects, 4 snap points
  [ok] suv_van: 7 objects, 6 snap points
  [ok] bicycle: 11 objects, 3 snap points
  [ok] car_interior_front: 9 objects, 2 snap points
  [ok] streetlamp: 4 objects, 1 snap points
  [ok] trash_can: 3 objects, 2 snap points
  [ok] tree_deciduous: 3 objects, 1 snap points
  [ok] tree_evergreen: 3 objects, 1 snap points
  [ok] bush: 2 objects, 2 snap points
  [ok] mailbox: 6 objects, 2 snap points
  [ok] fire_hydrant: 7 objects, 2 snap points
  [ok] bus_stop_shelter: 8 objects, 4 snap points
  [ok] phone_booth: 12 objects, 3 snap points
  [ok] picnic_table: 10 objects, 7 snap points
  [ok] floor_lamp: 4 objects, 2 snap points
  [ok] table_lamp: 4 objects, 2 snap points
  [ok] pendant_anchor: 4 objects, 2 snap points
  [ok] wall_sconce: 3 objects, 2 snap points
  [ok] candle: 3 objects, 2 snap points
  [ok] votive: 3 objects, 2 snap points
  [ok] tv_flatscreen: 4 objects, 2 snap points
  [ok] computer_monitor: 4 objects, 2 snap points
  [ok] toilet: 5 objects, 3 snap points
  [ok] sink_pedestal: 5 objects, 3 snap points
  [ok] sink_kitchen: 6 objects, 3 snap points
  [ok] bathtub: 5 objects, 3 snap points
  [ok] refrigerator: 6 objects, 3 snap points
  [ok] stove: 10 objects, 2 snap points
  [ok] hospital_bed: 11 objects, 5 snap points
  [ok] iv_stand: 11 objects, 3 snap points
  [ok] wheelchair: 13 objects, 3 snap points
  [ok] gurney: 10 objects, 3 snap points
  [ok] exam_stool: 8 objects, 2 snap points
  [ok] bar_counter: 4 objects, 4 snap points
  [ok] booth_seat: 4 objects, 6 snap points
  [ok] conference_table: 4 objects, 11 snap points
  [ok] whiteboard: 3 objects, 3 snap points
  [ok] cubicle_partition: 4 objects, 3 snap points
  [ok] character_seated_at_table: 18 objects, 6 snap points
  [ok] character_seated: 18 objects, 6 snap points
  [ok] character_standing: 18 objects, 8 snap points
  [ok] couch: 6 objects, 2 snap points
  [ok] park_bench: 8 objects, 2 snap points
  [ok] bed: 5 objects, 6 snap points
  [ok] dining_table_long: 6 objects, 9 snap points
  [ok] small_table: 6 objects, 1 snap points
  [ok] overbed_table: 5 objects, 2 snap points
  [ok] coat_rack: 10 objects, 2 snap points
  [ok] throw_pillow: 2 objects, 2 snap points
  [ok] centerpiece_platter: 4 objects, 2 snap points
  [ok] door_frame: 7 objects, 4 snap points
  [ok] door: 4 objects, 2 snap points
  [ok] tree: 3 objects, 2 snap points
  [ok] lamp_post: 6 objects, 2 snap points
  [ok] small_envelope: 2 objects, 3 snap points
  [ok] small_package: 5 objects, 3 snap points
  [ok] clipboard: 4 objects, 3 snap points
  [ok] audio_recorder: 5 objects, 3 snap points
  [ok] tv_screen: 5 objects, 3 snap points
  [ok] medical_monitor: 10 objects, 2 snap points
Info: Saved as "props_library.blend"

Saved /media/leon/oldlarge/Downloads/shots/blender/props_library.blend
Saved /media/leon/oldlarge/Downloads/shots/blender/props_library.manifest.json

=== ASSET SUMMARY ===
  armchair                  (6 objs)  snap_points: back_rest, seat
  audio_recorder            (5 objs)  snap_points: bottom, grip, top
  backpack                  (6 objs)  snap_points: bottom, grip, top
  bar_counter               (4 objs)  snap_points: stool_C, stool_L, stool_R, surface
  bar_stool                 (5 objs)  snap_points: seat
  bathtub                   (5 objs)  snap_points: base, entry, rim
  bed                       (5 objs)  snap_points: bedside_L, bedside_R, center, foot, pillow, seat
  bed_queen                 (5 objs)  snap_points: bedside_L, bedside_R, center, foot, pillow
  bench                     (4 objs)  snap_points: seat_1, seat_2, seat_3
  bicycle                   (11 objs)  snap_points: base, handlebars, seat
  book                      (2 objs)  snap_points: bottom, grip, top
  bookshelf                 (10 objs)  snap_points: shelf_1, shelf_2, shelf_3, shelf_4
  booth_seat                (4 objs)  snap_points: back_rest_C, back_rest_L, back_rest_R, seat_C, seat_L, seat_R
  bottle                    (5 objs)  snap_points: bottom, grip, top
  briefcase                 (7 objs)  snap_points: bottom, grip, top
  bus_stop_shelter          (8 objs)  snap_points: entrance, seat_C, seat_L, seat_R
  bush                      (2 objs)  snap_points: base, top
  cake                      (2 objs)  snap_points: bottom, top
  camera_slr                (5 objs)  snap_points: bottom, grip, grip_lens, top
  candle                    (3 objs)  snap_points: base, flame
  car_interior_front        (9 objs)  snap_points: seat_driver, seat_passenger
  centerpiece_platter       (4 objs)  snap_points: bottom, top
  character_seated          (18 objs)  snap_points: eye, hand_l, hand_r, head, hips, mouth
  character_seated_at_table  (18 objs)  snap_points: eye, hand_l, hand_r, head, hips, mouth
  character_standing        (18 objs)  snap_points: eye, foot_l, foot_r, hand_l, hand_r, head, hips, mouth
  cigarette                 (3 objs)  snap_points: filter_end, grip, tip
  clipboard                 (4 objs)  snap_points: bottom, grip, top
  coat_rack                 (10 objs)  snap_points: base, top
  coffee_mug                (3 objs)  snap_points: bottom, grip, top
  coffee_table              (6 objs)  snap_points: surface
  computer_monitor          (4 objs)  snap_points: base, screen_center
  conference_table          (4 objs)  snap_points: seat_E, seat_N1, seat_N2, seat_N3, seat_N4, seat_S1, seat_S2, seat_S3, seat_S4, seat_W, surface
  couch                     (6 objs)  snap_points: seat_left, seat_right
  cubicle_partition         (4 objs)  snap_points: end, start, top
  desk                      (4 objs)  snap_points: seat_user, seat_visitor, surface, surface_left, surface_right
  dining_chair              (7 objs)  snap_points: back_rest, seat
  dining_table              (6 objs)  snap_points: corner_NE, corner_NW, corner_SE, corner_SW, seat_E, seat_N1, seat_N2, seat_S1, seat_S2, seat_W, surface
  dining_table_long         (6 objs)  snap_points: seat_E1, seat_E2, seat_E3, seat_N, seat_S, seat_W1, seat_W2, seat_W3, surface
  document_stack            (2 objs)  snap_points: bottom, grip, top
  door                      (4 objs)  snap_points: hinge, knob
  door_frame                (7 objs)  snap_points: center, hinge_L, hinge_R, threshold
  door_leaf                 (3 objs)  snap_points: hinge, knob
  doorway                   (6 objs)  snap_points: hinge_L, hinge_R, threshold
  drinking_glass            (2 objs)  snap_points: bottom, grip, top
  exam_stool                (8 objs)  snap_points: base, seat
  filing_cabinet            (10 objs)  snap_points: front, top
  fire_hydrant              (7 objs)  snap_points: base, top
  fireplace                 (4 objs)  snap_points: hearth, mantel, mantel_center
  floor_lamp                (4 objs)  snap_points: base, light_source
  framed_photo              (3 objs)  snap_points: bottom, center
  gurney                    (10 objs)  snap_points: center, foot, pillow
  handbag                   (4 objs)  snap_points: bottom, grip, top
  handgun                   (4 objs)  snap_points: grip, muzzle
  hospital_bed              (11 objs)  snap_points: bedside_L, bedside_R, center, foot, pillow
  iv_stand                  (11 objs)  snap_points: base, hook_L, hook_R
  keys_on_ring              (4 objs)  snap_points: grip, top
  kitchen_counter           (3 objs)  snap_points: stool_L, stool_R, surface
  knife_kitchen             (4 objs)  snap_points: bottom, grip, tip
  lamp_post                 (6 objs)  snap_points: base, light_source
  laptop                    (3 objs)  snap_points: hinge, keyboard, screen_center
  letter_envelope           (2 objs)  snap_points: bottom, grip, top
  lighter                   (4 objs)  snap_points: bottom, grip, top
  loveseat                  (6 objs)  snap_points: seat_L, seat_R
  mailbox                   (6 objs)  snap_points: base, top
  medical_monitor           (10 objs)  snap_points: base, screen_center
  newspaper                 (3 objs)  snap_points: bottom, grip, top
  nightstand                (2 objs)  snap_points: surface
  notepad                   (3 objs)  snap_points: bottom, grip, top
  office_chair              (11 objs)  snap_points: back_rest, seat
  overbed_table             (5 objs)  snap_points: base, surface
  park_bench                (8 objs)  snap_points: seat_left, seat_right
  pen                       (4 objs)  snap_points: grip, tip, top
  pendant_anchor            (4 objs)  snap_points: ceiling_anchor, light_source
  phone_booth               (12 objs)  snap_points: center, entrance, phone
  phone_landline            (7 objs)  snap_points: bottom, grip, top
  phone_mobile              (2 objs)  snap_points: bottom, grip, top
  picnic_table              (10 objs)  snap_points: seat_N_C, seat_N_L, seat_N_R, seat_S_C, seat_S_L, seat_S_R, surface
  pillar                    (4 objs)  snap_points: base
  plate                     (2 objs)  snap_points: top
  railing                   (8 objs)  snap_points: end, start
  refrigerator              (6 objs)  snap_points: door, front, top
  round_cafe_table          (4 objs)  snap_points: seat_A, seat_B, surface
  sedan                     (7 objs)  snap_points: door_driver, door_passenger, seat_driver, seat_passenger
  sink_kitchen              (6 objs)  snap_points: basin, front, surface
  sink_pedestal             (5 objs)  snap_points: base, basin_top, front
  small_envelope            (2 objs)  snap_points: bottom, grip, top
  small_package             (5 objs)  snap_points: bottom, grip, top
  small_table               (6 objs)  snap_points: surface
  sofa_3seat                (6 objs)  snap_points: back_rest_C, back_rest_L, back_rest_R, seat_C, seat_L, seat_R
  square_table              (6 objs)  snap_points: corner_NE, corner_NW, corner_SE, corner_SW, seat_E, seat_N1, seat_S1, seat_W, surface
  staircase                 (15 objs)  snap_points: bottom_step, midpoint, top_step
  stove                     (10 objs)  snap_points: cooktop, front
  streetlamp                (4 objs)  snap_points: light_source
  suitcase_wheeled          (8 objs)  snap_points: bottom, grip, top
  suv_van                   (7 objs)  snap_points: door_driver, door_passenger, door_rear_L, door_rear_R, seat_driver, seat_passenger
  table_lamp                (4 objs)  snap_points: base, light_source
  throw_pillow              (2 objs)  snap_points: bottom, top
  toilet                    (5 objs)  snap_points: base, front, seat
  trash_can                 (3 objs)  snap_points: base, top
  tree                      (3 objs)  snap_points: base, top
  tree_deciduous            (3 objs)  snap_points: base
  tree_evergreen            (3 objs)  snap_points: base
  tv_flatscreen             (4 objs)  snap_points: base, screen_center
  tv_screen                 (5 objs)  snap_points: base, screen_center, wall_anchor
  votive                    (3 objs)  snap_points: base, flame
  wall_partial              (3 objs)  snap_points: end, start, top
  wall_sconce               (3 objs)  snap_points: light_source, wall_anchor
  wardrobe                  (6 objs)  snap_points: front, top
  wheelchair                (13 objs)  snap_points: back_rest, handles, seat
  whiteboard                (3 objs)  snap_points: center, tray, wall_anchor
  window                    (6 objs)  snap_points: center, sill
  wine_glass                (4 objs)  snap_points: bottom, grip, top

Blender quit

```

/home/leon/blender-5.2.0-linux-x64/blender --background --factory-startup --python props_library_builder.py -- \
 --out props_library.blend \
 --manifest props_library.manifest.json

/home/leon/blender-5.2.0-linux-x64/blender --background --factory-startup --python scene_builder.py -- \
 --json /media/leon/oldlarge/Downloads/shots/output/final_production/dcfca63f-e1fb-4cbc-bc68-b50d18b85ca8/movie_sequence.json \
 --props-library props_library.blend \
 --out scene_01.blend
