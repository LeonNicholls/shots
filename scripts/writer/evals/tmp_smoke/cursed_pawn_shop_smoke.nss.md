Title: TEST_CURSED_PAWN_SHOP
Author: Screenwriter Agent
Draft date: 2026-11-26
Format: NoosphereScreenplay v0.2
Genre: cursed_pawn_shop
Global Style: Cinematic

/*== CAST ==
@LEAD
dna: Sharp eyes, dark hair, focused expression
scope: episode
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

== SERIES ==
series_id: cursed_pawn_shop_anthology
episode: 1
standing_set: test_room
recurring_cast: @LEAD
series_persists: $NOTEBOOK
series_anchors: room architecture, entry door bell, counter fixture

==*/

#TEST_ROOM


#TEST_ROOM

>> intro | part: 1

Action begins here.

FADE OUT.
