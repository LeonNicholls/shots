Title: TEST_SECURITY_CAM
Author: Screenwriter Agent
Draft date: 2026-11-26
Format: NoosphereScreenplay v0.2
Genre: security_cam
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
%CAM_01_DESK
mount: wall(south, {desk}), height_m: 2.8
lens: 3.6mm wide, tilt: -20
mode: color_lowlight
degradation: 720p, 12fps, h264_macroblocking
osd: "CAM 01 DESK | %H:%M:%S"

%CAM_02_DOOR
mount: wall(south, {door}), height_m: 2.8
lens: 3.6mm wide, tilt: -20
ir_nightvision
480p, 8fps, ir_bloom
osd: "CAM 02 DOOR | %H:%M:%S"

==*/

#TEST_ROOM


#TEST_ROOM

>> intro | part: 1 | cam: %CAM_01_DESK | timestamp: 00:01:00

Action begins here.

FADE OUT.
