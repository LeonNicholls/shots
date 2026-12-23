Title: TEST_TIME_LOOP_ROOM
Author: Screenwriter Agent
Draft date: 2026-11-26
Format: NoosphereScreenplay v0.2
Genre: time_loop_room
Global Style: Cinematic

/*== CAST ==
@LEAD
dna: Sharp eyes, dark hair, focused expression
sex: female
age: 30s
voice: voices/LEAD.wav
wardrobe_default: Practical work attire

== PROPS ==
$NOTEBOOK: A leather notebook
  placement: surface({desk}, center)
  role: solving_clue
  clue: true

== ZONES ==
{desk}
posture: standing
furniture: standard desk fixture
facing: south

{door}
posture: standing
furniture: standard door fixture
facing: north

== SETS ==
#TEST_ROOM
slug: INT. TEST ROOM - NIGHT
set_id: test_room
desc: A test room.
size_m: [6.0, 5.0, 2.8]
zones: {desk}, {door}
walls:
  north: solid acoustic wall
  south: glass doorway and entryway
  east: floor-to-ceiling city window
  west: interior partition wall
lighting:
  key: overhead_soft_tungsten 3200K
  fill: 4000K
  contrast: 3:1
  palette: cool charcoal, mahogany brown, muted blue
  film: Fujifilm Superia 400

== LOOP ==
trigger: opening the {door}
reset_state:
  @LEAD: {door} standing, waking
  $NOTEBOOK: surface({door}), default
persists: $NOTEBOOK
anchors: neon blink rhythm, clock hands, room tone

==*/

#TEST_ROOM


#TEST_ROOM

>> intro | part: 1

Action begins here.

FADE OUT.
