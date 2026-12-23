Title: TEST_EMERGENCY_BROADCAST
Author: Screenwriter Agent
Draft date: 2026-11-26
Format: NoosphereScreenplay v0.2
Genre: emergency_broadcast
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

== CAMERAS ==
%STUDIO_A
mount: wall(south, {desk}), height_m: 1.6
lens: 35mm portrait, tilt: 0
mode: broadcast_clean
degradation: none, 4K, 30fps
osd: none — graphics composited separately

%FEED_REMOTE
mount: remote_handheld, height_m: 1.5
lens: phone_wide portrait, tilt: variable
mode: color_night_phone
degradation: 1080p, 24fps, sensor_noise, stabilizer_warp
osd: none

== GRAPHICS ==
^BUG
kind: bug
position: top_left
style: LIVE BROADCAST, red indicator, local clock

^TICKER
kind: ticker
position: bottom
style: dark red banner, white bold text, streaming alerts

^LOWER_THIRD
kind: lower_third
position: bottom_third
style: two-tone charcoal and scarlet name card

==*/

#TEST_ROOM


#TEST_ROOM

>> intro | part: 1 | on_air: true | cam: %STUDIO_A

Action begins here.

FADE OUT.
